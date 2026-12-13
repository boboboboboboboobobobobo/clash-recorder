"""principles.json validates and tools/principles_check.py runs on a synthetic match (no real archives, no live game)."""
import importlib.util
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PFILE = ROOT / "data" / "strategy" / "principles.json"

spec = importlib.util.spec_from_file_location("principles_check", ROOT / "tools" / "principles_check.py")
pc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pc)


def test_principles_file_valid():
    data = json.load(open(PFILE, encoding="utf-8"))
    assert pc.validate_principles(data) == []
    ps = data["principles"]
    assert 40 <= len(ps) <= 80
    measured = [p for p in ps if p["measure"].get("detector")]
    assert len(measured) >= 15
    text = PFILE.read_text(encoding="utf-8")
    assert "@" not in text and not re.search(r"Users[\\/]", text)


def test_validator_rejects_bad_entries():
    bad = {"principles": [{"id": "X", "name": "n", "category": "c", "situation": {"a": 1}, "action": {"card_role": "r"},
                           "why": "w", "exceptions": ["e"], "measure": {"detector": "nope", "log_fields": ["f"]}}]}
    errs = pc.validate_principles(bad)
    assert any("unknown detector" in e for e in errs)
    assert any("action.zone" in e for e in errs)


def _write(path, rows):
    path.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")


def _synthetic(state: Path, result="win"):
    d = state / "matches" / result / "20260101-000000_m1"
    d.mkdir(parents=True)
    tl, un = [], []
    for i in range(1200):                      # 0.25 s steps, 300 s
        t = round(i * 0.25, 2)
        elx = 10.0 if 20 <= t < 30 else 5.0    # a leak at 20 s that we do not follow
        el = 1.0 if t < 100 else max(0.0, 1.0 - (t - 100) * 0.01)     # enemy left tower melts after 100 s
        tw = {"enemy_left": el, "enemy_right": 1.0, "enemy_king": 1.0, "your_left": 1.0, "your_right": 1.0, "your_king": 1.0}
        tl.append({"run": "r", "match": 1, "t": t, "elixir": elx, "towers": tw, "towers_abs": {}, "towers_src": {}, "game_t": t})
        units = []
        if 50 <= t < 56:                        # two enemies cross in the left lane
            units = [{"team": "enemy", "x": 150, "y": 450, "side": "your_half", "hp": 1.0, "stale": False, "track_id": 1},
                     {"team": "enemy", "x": 160, "y": 460, "side": "your_half", "hp": 1.0, "stale": False, "track_id": 2}]
        if t >= 60.3:
            units.append({"team": "friendly", "x": 400, "y": 500, "side": "your_half", "hp": 1.0, "stale": False, "track_id": 9})
        un.append({"run": "r", "match": 1, "t": t, "units": units})
    ev = [{"type": "card_played", "t": 60.0, "card": "Knight", "match": 1},
          {"type": "card_played", "t": 120.0, "card": "Arrows", "match": 1},
          {"type": "enemy_deploy", "t": 49.0, "card": "Giant", "assumed_cost": 5, "x": 150, "y": 300, "match": 1}]
    _write(d / "timeline.jsonl", tl)
    _write(d / "units.jsonl", un)
    _write(d / "events.jsonl", ev)
    (d / "summary.json").write_text(json.dumps({"result": result, "wall_start": 1000.0, "wall_end": 1300.0}), encoding="utf-8")
    _write(state / "exec_log.jsonl", [{"event": "batch", "wall": 1010.0 + k, "dry_run": False, "plays": [{"card": "Knight"}]} for k in range(4)])


def test_checker_on_synthetic_match(tmp_path):
    _synthetic(tmp_path)
    out = pc.run(tmp_path, PFILE)
    assert out["errors"] == []
    assert out["matches"] == 1 and out["bot_matches"] == 1
    r = out["results"]
    leak = r["P01"]
    assert leak["status"] == "measured" and leak["instances"] >= 1
    assert leak["ignored"]["n"] >= 1 and leak["followed"]["n"] == 0        # the 20 s leak was ignored
    push = r["P08"]                                                       # two units crossed at 50 s, first play at 60 s: 10 s late
    assert push["instances"] == 1 and push["ignored"]["n"] == 1
    assert r["P23"]["status"] == "not_measurable" and r["P23"]["missing"]
    delay = r["P19"]
    assert delay["followed"]["n"] == 1                                    # first play at 60 s
    text = pc.render_report(out)
    assert "Ranking" in text and "Not measurable yet" in text


def test_tower_damage_window(tmp_path):
    _synthetic(tmp_path)
    m = pc.load_matches(tmp_path)[0]
    en, us = m.loss(100.0, 115.0)
    assert abs(en - 0.15) < 0.02 and us == 0
    assert m.plays[0]["lane"] == "R"                                      # friendly unit appeared at x 400 after the play
