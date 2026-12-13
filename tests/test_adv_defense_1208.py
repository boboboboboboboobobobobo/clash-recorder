"""2026-12-08-o: adv_defense D7 (learned answer), D8 (fast answer to a 3+ unit push), D9 (king-front), D10 (spend cap / reserve), the
interactions.json veto, and the off switches. Synthetic states, like test_adv_matchup_1207.py."""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
import adv_defense as D  # noqa: E402
import brain_defense as B  # noqa: E402
from test_adv_defense import HOLD, KB, _play, _ram, _st  # noqa: E402

T = 30.0


@pytest.fixture(autouse=True)
def _gates(monkeypatch):
    for g in ("D7_GATE", "D8_GATE", "D9_GATE", "D10_GATE"):
        monkeypatch.setattr(D, g, False)


def _u(typ, y=420.0, x=170.0, tid=1, **kw):
    return _ram(y=y, x=x, age=3.0, tid=tid, typ=typ, **kw)


def _defend(card, cost, enemies, hand, elixir=6.0, lane="left", mem=None, plan=None, t=T, towers=None, extra=()):
    mem = {} if mem is None else mem
    mem.setdefault("answers", []).append({"t": t, "lane": lane, "x": 170, "y": 420, "n": len(enemies), "cards": [card] + [e[0] for e in extra],
                                          "cost": cost + sum(e[1] for e in extra)})
    plan = plan or _play(card, lane, 470, cost, why="1 enemy unit(s) in the left lane; x", slot=hand.index(card))
    for name, c in extra:
        plan["plan"].append({"action": "play", "slot": hand.index(name), "card": name, "cost": c, "lane": lane, "to_ref": [170, 480], "why": "x"})
    return D.apply(_st(t, hand, enemies, elixir=elixir, towers=towers), KB, 1.0, mem, plan), plan, mem


# ---- all new switches off: nothing changes ----
def test_new_rules_off_leave_plans_alone():
    out, plan, _ = _defend("Bomber", 2, [_u("Knight")], ["Bomber", "Knight", "Valkyrie", "Musketeer"])
    assert out["card"] == "Bomber" or out.get("advdef") == "matchup"         # only D5 may act
    assert D.apply(_st(T, ["Knight", "Valkyrie", "Musketeer", "Archers"], [_u("Goblins", tid=i) for i in range(4)]), KB, 1.0, {}, dict(HOLD)) == HOLD


# ---- veto ----
def test_veto_air_and_ground():
    assert D.veto("Knight", [_u("Minions")]) is not None
    assert D.veto("Musketeer", [_u("Minions")]) is None
    assert D.veto("Knight", [_u(None, air=True)]) == "cannot hit air"
    assert D.veto("Knight", [_u("Mini P.E.K.K.A")]) is None


# ---- D7 learned answer ----
def _fake_brain(monkeypatch, planned_dmg, table):
    monkeypatch.setattr(B, "score", lambda st, kb, cand, lane=None, model=None: {"lane": lane, "dmg": planned_dmg, "trade": 0.0, "placement": "front"})
    monkeypatch.setattr(B, "rank_answers", lambda st, kb, hand=None, lane=None, model=None, **k:
                        [{"slot": h["slot"], "card": h["card"], "x": 180.0, "y": 490.0, "dmg": table.get(h["card"], 999.0), "trade": 0.0,
                          "placement": "front", "value": 0.0} for h in hand] + [{"slot": None, "card": None, "dmg": 0.0, "placement": "none"}])


def test_d7_swaps_to_the_predicted_better_troop_on_a_knight(monkeypatch):
    monkeypatch.setattr(D, "D7_GATE", True)
    _fake_brain(monkeypatch, 500.0, {"Valkyrie": 300.0, "Musketeer": 420.0})
    out, _, mem = _defend("Knight", 3, [_u("Knight")], ["Knight", "Valkyrie", "Musketeer", "Arrows"])
    assert out["advdef"] == "learned" and out["card"] == "Valkyrie" and out["plan"][0]["to_ref"] == [180, 490]
    assert mem["answers"][-1]["cards"] == ["Valkyrie"]


def test_d7_needs_the_margin_and_never_holds(monkeypatch):
    monkeypatch.setattr(D, "D7_GATE", True)
    _fake_brain(monkeypatch, 400.0, {"Valkyrie": 300.0})                     # only 100 hp better; 'no answer' (0 hp) is never taken
    out, plan, _ = _defend("Knight", 3, [_u("Knight")], ["Knight", "Valkyrie", "Musketeer", "Arrows"])
    assert out is plan


def test_d7_stays_out_of_air_building_targeters_and_the_measured_table(monkeypatch):
    monkeypatch.setattr(D, "D7_GATE", True)
    _fake_brain(monkeypatch, 900.0, {"Valkyrie": 100.0, "Musketeer": 100.0, "Knight": 100.0})
    hand = ["Bomber", "Valkyrie", "Musketeer", "Knight"]
    for enemies in ([_u("Minions")], [_u("Giant")], [_u("Knight"), _u("Minions", tid=2)], [_u("Hog Rider")]):
        out, plan, _ = _defend("Bomber", 2, enemies, hand)
        assert out.get("advdef") != "learned", enemies
    out, plan, _ = _defend("Cannon", 3, [_u("Barbarians", tid=i) for i in range(3)], ["Cannon", "Knight", "Valkyrie", "Arrows"])
    assert out is plan                                                       # Cannon is the table's best on Barbarians (167 hp)


def test_d7_with_the_real_model_runs_or_abstains():
    D.D7_GATE = True
    try:
        out, plan, _ = _defend("Knight", 3, [_u("Mini P.E.K.K.A")], ["Knight", "Valkyrie", "Musketeer", "Arrows"])
        assert out is plan or (out["advdef"] == "learned" and out["card"] in ("Valkyrie", "Musketeer"))
    finally:
        D.D7_GATE = False


# ---- D8 fast answer ----
def test_d8_answers_an_unanswered_three_unit_push_after_its_wait(monkeypatch):
    monkeypatch.setattr(D, "D8_GATE", True)
    hand = ["Knight", "Valkyrie", "Musketeer", "Arrows"]
    push = [_u("Goblins", y=400.0, tid=i) for i in range(3)]
    mem = {}
    assert D.apply(_st(20.0, hand, push), KB, 1.0, mem, dict(HOLD)) == HOLD     # first seen: the chain gets D8_MIN_S
    out = D.apply(_st(22.0, hand, push), KB, 1.0, mem, dict(HOLD))
    assert out["action"] == "play" and out["advdef"] == "d8" and out["card"] == "Valkyrie" and out["lane"] == "left"
    assert mem["answers"][-1]["cards"] == ["Valkyrie"]


def test_d8_leaves_answered_pushes_air_without_a_hitter_and_early_time(monkeypatch):
    monkeypatch.setattr(D, "D8_GATE", True)
    push = [_u("Goblins", y=400.0, tid=i) for i in range(3)]
    mem = {"answers": [{"t": 20.5, "lane": "left", "cards": ["Knight"], "cost": 3}]}
    D.apply(_st(20.0, ["Knight", "Valkyrie", "Musketeer", "Arrows"], push), KB, 1.0, mem, dict(HOLD))
    assert D.apply(_st(22.0, ["Knight", "Valkyrie", "Musketeer", "Arrows"], push), KB, 1.0, mem, dict(HOLD)) == HOLD
    bats = [_u("Minions", y=400.0, tid=i) for i in range(3)]
    mem = {}
    D.apply(_st(20.0, ["Knight", "Valkyrie", "Mini P.E.K.K.A", "Arrows"], bats), KB, 1.0, mem, dict(HOLD))
    assert D.apply(_st(22.0, ["Knight", "Valkyrie", "Mini P.E.K.K.A", "Arrows"], bats), KB, 1.0, mem, dict(HOLD)) == HOLD
    mem = {}
    D.apply(_st(0.5, ["Knight", "Valkyrie", "Musketeer", "Arrows"], push), KB, 1.0, mem, dict(HOLD))
    assert D.apply(_st(2.5, ["Knight", "Valkyrie", "Musketeer", "Arrows"], push), KB, 1.0, mem, dict(HOLD)) == HOLD   # before 3 s


# ---- D9 king-front ----
def test_d9_moves_a_troop_in_front_of_the_king_when_the_attacker_reached_the_tower(monkeypatch):
    monkeypatch.setattr(D, "D9_GATE", True)
    out, _, _ = _defend("Knight", 3, [_u("Valkyrie", y=480.0)], ["Knight", "Archers", "Musketeer", "Arrows"])
    x, y = out["plan"][0]["to_ref"]
    assert out["card"] == "Knight" and abs(x - 290.7) <= 65 and y == 575
    out, plan, _ = _defend("Knight", 3, [_u("Valkyrie", y=420.0)], ["Knight", "Archers", "Musketeer", "Arrows"])
    assert out is plan                                                       # not at the tower yet
    out, plan, _ = _defend("Knight", 3, [_u("Valkyrie", y=480.0)], ["Knight", "Archers", "Musketeer", "Arrows"],
                           towers={"your_left": 0.5, "your_right": 0.0})
    assert out is plan                                                       # a princess tower is down


# ---- D10 spend cap ----
def test_d10_holds_a_second_card_on_a_small_group_and_keeps_the_reserve(monkeypatch):
    monkeypatch.setattr(D, "D10_GATE", True)
    hand = ["Knight", "Valkyrie", "Musketeer", "Arrows"]
    mem = {"answers": [{"t": T - 3, "lane": "left", "cards": ["Archers"], "cost": 3}]}
    out, _, mem = _defend("Knight", 3, [_u("Knight")], hand, mem=mem)
    assert out["action"] == "hold" and out["advdef"] == "cap" and not any(a.get("t") == T for a in mem["answers"])
    out, _, _ = _defend("Knight", 3, [_u("Knight")], hand, extra=[("Valkyrie", 4)], elixir=8.0)
    assert out["action"] == "play" and [p["card"] for p in out["plan"]] == ["Knight"]       # first card stays, second is over 3 + 1


def test_d10_exits(monkeypatch):
    monkeypatch.setattr(D, "D10_GATE", True)
    hand = ["Knight", "Valkyrie", "Musketeer", "Arrows"]
    out, plan, _ = _defend("Knight", 3, [_u("Knight")], hand)
    assert out is plan                                                       # the first card the lane gets
    mem = {"answers": [{"t": T - 3, "lane": "left", "cards": ["Archers"], "cost": 3}]}
    out, plan, _ = _defend("Knight", 3, [_u("Knight")], hand, mem=mem, towers={"your_left": 0.3, "your_right": 1.0})
    assert out is plan                                                       # the tower is low
    mem = {"answers": [{"t": T - 3, "lane": "left", "cards": ["Archers"], "cost": 3}]}
    out, plan, _ = _defend("Knight", 3, [_u("Giant"), _u("Musketeer", tid=2)], hand, mem=mem)
    assert out is plan                                                       # a group worth R29_BIG
