"""tools/eval_bot.py on a tiny synthetic archive (two matches, one exec log): state rebuild, evidence, scoring, determinism, overlay."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import eval_bot as E  # noqa: E402

W0 = 1_800_000_000.0
SLOT_X, SLOT_Y = E._slot_geometry()
# a game window at (100, 50), scale 1.5: screen = ref * 1.5 + offset
OX, OY, SC = 100.0, 50.0, 1.5


def scr(x, y):
    return [x * SC + OX, y * SC + OY]


def make_match(root: Path, name: str, wall0: float, result: str, plays: list) -> None:
    d = root / "matches" / result / name
    d.mkdir(parents=True)
    tl, un, ev = [], [], []
    hp = 2352.0
    for i in range(240):                 # 60 s at 4 Hz
        t = round(i * 0.25, 2)
        if 20.0 <= t <= 30.0:
            hp -= 10.0                   # our left tower is hit while the Knight push is on it
        tl.append({"t": t, "elixir": min(10.0, 5.0 + t / 2.8) if t < 40 else 10.0, "game_t": t + 5.0,
                   "towers": {"your_left": hp / 2352, "your_right": 1.0, "enemy_left": 1.0, "enemy_right": 1.0},
                   "towers_abs": {"your_left": hp, "your_right": 2352, "enemy_left": 2352, "enemy_right": 2352},
                   "towers_src": {}, "hp_loss_rate": {}})
        units = []
        if 18.0 <= t <= 32.0:            # an enemy Knight walks down the left lane, crossing the river at ~t 20
            y = 300 + (t - 18.0) * 30.0
            units.append({"team": "enemy", "x": 150.0, "y": y, "type": "Knight", "hp": 1.0, "track_id": 7, "stale": False})
        if 44.0 <= t <= 46.0:            # four Minions hover at the right bridge
            for k in range(4):
                units.append({"team": "enemy", "x": 400.0 + 8 * k, "y": 470.0, "type": "Minions", "hp": 1.0, "track_id": 20 + k, "stale": False})
        un.append({"t": t, "units": units})
    hand = ["Knight", "Arrows", "Cannon", "Musketeer"]
    for s, c in enumerate(hand):
        ev.append({"type": "card_drawn", "slot": s, "t": 0.2, "card": c})
    for t, slot, card, _x, _y in plays:
        ev.append({"type": "card_played", "slot": slot, "t": t, "card": card})
        ev.append({"type": "card_drawn", "slot": slot, "t": t + 0.5, "card": card})
    ev.append({"type": "enemy_deploy", "t": 17.0, "x": 150, "y": 250, "types": ["Knight"], "assumed_cost": 3})
    for fn, rows in (("timeline.jsonl", tl), ("units.jsonl", un), ("events.jsonl", ev)):
        (d / fn).write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
    (d / "summary.json").write_text(json.dumps({"run": name, "match": 1, "result": result, "wall_start": wall0, "wall_end": wall0 + 60.0}),
                                    encoding="utf-8")


def exec_rows(wall0: float, plays: list) -> list:
    return [{"wall": wall0 + t, "event": "batch", "result": "played", "dry_run": False,
             "plays": [{"slot": slot, "card": card, "from": scr(SLOT_X[slot], SLOT_Y), "to": scr(x, y)}]} for t, slot, card, x, y in plays]


PLAYS_A = [(5.0, 2, "Cannon", 150, 600), (10.0, 3, "Musketeer", 400, 650), (20.5, 0, "Knight", 150, 560), (35.0, 2, "Cannon", 400, 600),
           (45.0, 1, "Arrows", 408, 470)]
PLAYS_B = [(5.0, 0, "Knight", 400, 600), (10.0, 3, "Musketeer", 150, 650), (20.5, 2, "Cannon", 150, 560), (35.0, 0, "Knight", 400, 600),
           (50.0, 1, "Arrows", 150, 300)]


@pytest.fixture(scope="module")
def archive(tmp_path_factory) -> Path:
    root = tmp_path_factory.mktemp("arch")
    make_match(root, "20990101-000000_m1", W0, "win", PLAYS_A)
    make_match(root, "20990101-000000_m2", W0 + 1000, "loss", PLAYS_B)
    rows = exec_rows(W0, PLAYS_A) + exec_rows(W0 + 1000, PLAYS_B)
    (root / "exec_log.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
    return root


def test_window_fit_recovers_geometry():
    plays = [{"slot": s, "from": scr(SLOT_X[s], SLOT_Y)} for s in range(4)]
    left, top, s = E.window_fit(plays, SLOT_X, SLOT_Y)
    assert abs(s - SC) < 1e-6 and abs(left - OX) < 1e-6 and abs(top - OY) < 1e-6


def test_states_and_evidence(archive):
    stats = E.Stats(E.ROOT)
    ctx, ev = E.load_context(archive, 0, 1.0, stats, lambda *a: None, procs=2)
    assert len(ctx) == 2
    m, states = ctx[0]
    assert [q["lane"] for q in m.our_plays][:2] == ["left", "right"]
    st = states[0]
    assert st["draft_deck"] is None and st["wall"] == pytest.approx(W0 + st["t"], abs=1e-3)
    assert {h.get("card") for h in st["hand"]} == {"Knight", "Arrows", "Cannon", "Musketeer"}
    # one Knight push per match on the left lane, answered by Knight (match 1) and Cannon (match 2)
    pushes = [p for mm, _ in ctx for p in mm.push_list]
    assert len(pushes) == 2 and all(p["attacker"] == "Knight" and p["lane"] == "left" and p["dmg"] > 0 for p in pushes)
    assert ev["pushes"] == 2
    assert ev["spell_casts"] >= 1


def test_score_rules(archive):
    stats = E.Stats(E.ROOT)
    ctx, _ = E.load_context(archive, 0, 1.0, stats, lambda *a: None, procs=2)
    evidence = {"matchups": {"Knight": {"Knight": [100.0, 9], "Cannon": [500.0, 9], "(none)": [800.0, 9]}}, "pushes": 2,
                "spell_rates": {"Arrows": {"Minions": [1.0, 9]}}}
    lib = E.build_outcome_library(ctx)

    def decide(rule):
        return {m.name: [rule(st) for st in s] for m, s in ctx}

    hold = decide(lambda st: {"a": "hold", "c": None, "s": None, "x": None, "y": None, "plan": [], "r": None})

    def smart(st):
        t = st["t"]
        if 19.0 <= t <= 22.0:
            return {"a": "play", "c": "Knight", "s": 0, "x": 150, "y": 560, "plan": ["Knight"], "r": "t"}
        if 44.0 <= t <= 46.0:
            return {"a": "play", "c": "Arrows", "s": 1, "x": 408, "y": 470, "plan": ["Arrows"], "r": "t"}
        if st["elixir"] >= 9.8 or 22.0 < t <= 30.0:
            return {"a": "play", "c": "Musketeer", "s": 3, "x": 150, "y": 650, "plan": ["Musketeer", "Cannon"], "r": "t"}
        return {"a": "hold", "c": None, "s": None, "x": None, "y": None, "plan": [], "r": None}
    a = E.score(ctx, hold, stats, evidence, lib)
    b = E.score(ctx, decide(smart), stats, evidence, lib)
    assert a["sub"]["defence"] == 0.0 and b["sub"]["defence"] == 100.0
    assert a["sub"]["cap"] == 0.0 and b["sub"]["cap"] == 100.0
    assert b["sub"]["hold_hit"] > a["sub"]["hold_hit"]
    assert b["sub"]["dead"] > a["sub"]["dead"]
    assert b["detail"]["spell_good"] >= 1 and a["detail"]["spell_missed"] >= 1
    assert b["summary"] > a["summary"]


def test_advisor_run_is_deterministic(archive, tmp_path):
    stats = E.Stats(E.ROOT)
    ctx, _ = E.load_context(archive, 0, 2.0, stats, lambda *a: None, procs=2)
    chunks = [[{"name": m.name, "states": s} for m, s in ctx]]
    d1 = E.run_advisor(E.ROOT, chunks, tmp_path, "a")
    d2 = E.run_advisor(E.ROOT, chunks, tmp_path, "b")
    assert E.diff_count(d1, d2) == 0 and E.digest(d1) == E.digest(d2)
    assert all(len(d1[m.name]) == len(s) for m, s in ctx)


def test_overlay_applies_partial_backup(tmp_path):
    base = tmp_path / "bk"
    base.mkdir()
    (base / "adv_place.py").write_text("# backup copy\n", encoding="utf-8")
    (base / "synergy.json").write_text("{}", encoding="utf-8")
    (base / "towers.py").write_text("# recorder file, not an advisor file\n", encoding="utf-8")
    ov = E.prepare_overlay(base, tmp_path / "work")
    assert (ov / "adv_place.py").read_text(encoding="utf-8") == "# backup copy\n"
    assert (ov / "data" / "synergy.json").read_text(encoding="utf-8") == "{}"
    assert (ov / "advise.py").exists() and not (ov / "data" / "screens_draft").exists()
    info = json.loads((tmp_path / "work" / "overlay.json").read_text(encoding="utf-8"))
    assert "towers.py" in info["skipped"]
