"""2026-12-07: adv_defense D5 (measured first-card matchups) and advise R1_NO_WAIT (no reserve hold against a Mini P.E.K.K.A / Wizard / Musketeer).
Synthetic states, like test_adv_defense.py and test_advise_round5.py."""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
import advise  # noqa: E402
import adv_defense as D  # noqa: E402
from test_adv_defense import HOLD, KB, _play, _ram, _st  # noqa: E402
from test_advise_rules import RIGHT_X, SCALE, state, typed  # noqa: E402

T = 30.0


def _u(typ, y=420.0, x=170.0, tid=1, hp=1.0):
    return _ram(y=y, x=x, age=3.0, tid=tid, typ=typ, hp=hp)


def _defend(card, cost, enemies, hand, elixir=6.0, lane="left", why="1 enemy unit(s) in the left lane; x", mem=None, slot=None):
    """A defensive plan from the chain (it recorded the answer in memory['answers'] at this tick) put through adv_defense.apply."""
    mem = {} if mem is None else mem
    slot = hand.index(card) if slot is None else slot
    mem.setdefault("answers", []).append({"t": T, "lane": lane, "x": 170, "y": 420, "n": len(enemies), "cards": [card], "cost": cost})
    plan = _play(card, lane, 470, cost, why=why, slot=slot)
    return D.apply(_st(T, hand, enemies, elixir=elixir), KB, 1.0, mem, plan), plan, mem


# ---- D5: Cannon on a Mini P.E.K.K.A / Battle Ram ----
def test_cannon_on_a_mini_pekka_becomes_the_best_measured_troop_in_hand():
    out, plan, mem = _defend("Cannon", 3, [_u("Mini P.E.K.K.A")], ["Cannon", "Knight", "Valkyrie", "Arrows"])
    assert out["advdef"] == "matchup" and out["card"] == "Valkyrie" and out["lane"] == "left"          # 226 hp per push against Cannon's 714
    assert "measured Mini P.E.K.K.A" in out["why"] and "instead of Cannon" in out["why"]
    assert mem["answers"][-1]["cards"] == ["Valkyrie"] and mem["answers"][-1]["cost"] == 4             # round 29 counts the card that goes
    x, y = out["plan"][0]["to_ref"]
    assert abs(x - advise.LANE_X["left"]) <= 60 and advise.RIVER_Y < y < advise.MY_TOWER_Y              # in the lane, on our half
    out, _, _ = _defend("Cannon", 3, [_u("Mini P.E.K.K.A")], ["Cannon", "Knight", "Bomber", "Arrows"])
    assert out["card"] == "Knight"                                                                       # 334 still beats 714 by 100+


def test_cannon_on_a_ram_goes_to_mini_pekka_or_knight_but_never_valkyrie():
    out, _, _ = _defend("Cannon", 3, [_u("Battle Ram")], ["Cannon", "Valkyrie", "Mini P.E.K.K.A", "Arrows"])
    assert out["card"] == "Mini P.E.K.K.A"
    out, plan, _ = _defend("Cannon", 3, [_u("Battle Ram")], ["Cannon", "Valkyrie", "Bomber", "Arrows"])
    assert out is plan                                                                                   # Valkyrie 691 is not 100 better than 727


def test_cannon_stays_when_no_better_card_is_affordable_or_the_group_is_not_a_plain_mini_pekka_push():
    hand = ["Cannon", "Valkyrie", "Mini P.E.K.K.A", "Arrows"]
    out, plan, _ = _defend("Cannon", 3, [_u("Mini P.E.K.K.A")], hand, elixir=3.5)
    assert out is plan                                                                                   # the 4-elixir troops are not affordable
    for enemies in ([_u("Mini P.E.K.K.A"), _u("Giant", tid=2)],                                         # a Giant: the building is for it
                    [_u("Mini P.E.K.K.A"), _u("Skeletons", tid=2), _u("Skeletons", tid=3)],             # a swarm: the Cannon also shoots it
                    [_u("Mini P.E.K.K.A"), _u(None, tid=2), _u(None, tid=3)],                           # two untyped units
                    [_u("Knight")]):                                                                     # not a matchup in the table
        out, plan, _ = _defend("Cannon", 3, enemies, hand)
        assert out is plan, enemies


# ---- D5: Bomber on a group without a swarm ----
def test_bomber_on_a_musketeer_becomes_mini_pekka_and_stays_against_swarms_or_untyped_units():
    hand = ["Bomber", "Knight", "Mini P.E.K.K.A", "Arrows"]
    out, _, _ = _defend("Bomber", 2, [_u("Musketeer")], hand)
    assert out["card"] == "Mini P.E.K.K.A" and out["advdef"] == "matchup"                              # 46 hp per push against Bomber's 614
    for enemies in ([_u("Musketeer"), _u("Goblins", tid=2)], [_u("Musketeer"), _u(None, tid=2)], [_u("Wizard")]):
        out, plan, _ = _defend("Bomber", 2, enemies, hand)
        assert out is plan, enemies


# ---- D5: Arrows on units they do not kill ----
def test_arrows_that_kill_nothing_become_a_troop_and_arrows_on_a_swarm_stay():
    why = "1 enemy units (Knight) heading down the left lane: Arrows aimed at the predicted spot"
    hand = ["Arrows", "Valkyrie", "Knight", "Bomber"]
    out, _, _ = _defend("Arrows", 3, [_u("Knight")], hand, why=why)
    assert out["card"] == "Valkyrie" and "measured Knight" in out["why"]                               # Arrows 796, Valkyrie 30
    out, _, _ = _defend("Arrows", 3, [_u("Wizard")], ["Arrows", "Valkyrie", "Knight", "Bomber"], why=why)
    assert out["card"] == "Bomber" and "kill none of Wizard" in out["why"]                             # no row: the cheapest troop that hits it
    out, plan, _ = _defend("Arrows", 3, [_u("Goblins", tid=i) for i in range(3)], hand, why=why)
    assert out is plan                                                                                   # they die to it
    out, plan, _ = _defend("Arrows", 3, [_u("Knight", hp=0.05)], hand, why=why)
    assert out is plan                                                                                   # a nearly dead unit: the advisor's own kill check
    out, plan, _ = _defend("Arrows", 3, [_u("Knight")], hand, why="enemy left tower is at 3%: Arrows finishes it")
    assert out is plan                                                                                   # not the defensive spell


# ---- D6: Arrows on Barbarians with untyped bodies (off in the live build) ----
_BARB_WHY = "4 enemy units (Barbarians) heading down the left lane: Arrows aimed at the predicted spot"


def _barbs(typed_n, untyped_n):
    return [_u("Barbarians", tid=i) for i in range(typed_n)] + [_u(None, tid=10 + i) for i in range(untyped_n)]


def test_d6_off_leaves_arrows_on_a_partly_typed_barbarian_group(monkeypatch):
    monkeypatch.setattr(D, "D6_GATE", False)
    out, plan, _ = _defend("Arrows", 3, _barbs(2, 2), ["Arrows", "Cannon", "Knight", "Valkyrie"], why=_BARB_WHY)
    assert out is plan


def test_d6_swaps_arrows_on_partly_typed_barbarians_for_the_measured_cannon(monkeypatch):
    monkeypatch.setattr(D, "D6_GATE", True)
    out, _, mem = _defend("Arrows", 3, _barbs(2, 2), ["Arrows", "Cannon", "Knight", "Valkyrie"], why=_BARB_WHY)
    assert out["advdef"] == "matchup" and out["card"] == "Cannon" and "D6" in out["why"] and mem["advdef_d6"] == 1
    out, _, _ = _defend("Arrows", 3, _barbs(1, 4), ["Arrows", "Cannon", "Knight", "Valkyrie"], why=_BARB_WHY)
    assert out["card"] == "Cannon"                                                               # one card of five bodies, one of them typed


def test_d6_stays_narrow(monkeypatch):
    monkeypatch.setattr(D, "D6_GATE", True)
    hand = ["Arrows", "Cannon", "Knight", "Valkyrie"]
    for enemies in (_barbs(2, 4),                                                                # six bodies: more than one Barbarians card
                    [_u("Barbarians", tid=1), _u("Skeletons", tid=2), _u(None, tid=3)],         # another named unit
                    _barbs(0, 3)):                                                              # nothing named
        out, plan, _ = _defend("Arrows", 3, enemies, hand, why=_BARB_WHY)
        assert out is plan, enemies
    out, plan, _ = _defend("Arrows", 3, _barbs(2, 2), ["Arrows", "Knight", "Valkyrie", "Mini P.E.K.K.A"], why=_BARB_WHY)
    assert out is plan                                                                           # no measured card 100 hp better: no fallback troop
    out, plan, _ = _defend("Arrows", 3, _barbs(2, 2), hand, why="enemy left tower is at 3%: Arrows finishes it")
    assert out is plan                                                                           # not the defensive spell


# ---- D5: scope ----
def test_d5_leaves_non_defensive_plans_overrides_and_its_switch_alone(monkeypatch):
    hand = ["Cannon", "Knight", "Valkyrie", "Arrows"]
    plan = _play("Cannon", "left", 470, 3, slot=0)                                                        # no answer recorded: a cycle / support card
    assert D.apply(_st(T, hand, [_u("Mini P.E.K.K.A")]), KB, 1.0, {}, plan) is plan
    out, plan, _ = _defend("Cannon", 3, [_u("Mini P.E.K.K.A")], hand, why="OVERRIDE: x")
    assert out is plan
    monkeypatch.setattr(D, "D5_GATE", False)
    out, plan, _ = _defend("Cannon", 3, [_u("Mini P.E.K.K.A")], hand)
    assert out is plan


def test_d5_never_skips_the_d2_wait_after_a_fast_charger_answer():
    mem = {}
    first = D.apply(_st(10.0, ["Knight", "Mini P.E.K.K.A", "Cannon", "Arrows"], [_ram()]), KB, 1.0, mem, dict(HOLD))
    assert first["card"] == "Mini P.E.K.K.A"
    st = _st(13.0, ["Knight", None, "Cannon", "Arrows"], [_ram(y=350.0, age=3.5)], elixir=5.0)
    mem["answers"].append({"t": 13.0, "lane": "left", "x": 170, "y": 350, "n": 1, "cards": ["Cannon"], "cost": 3})
    out = D.apply(st, KB, 1.0, mem, _play("Cannon", "left", 470, 3, slot=2))
    assert out["action"] == "hold" and out["advdef"] == "wait"


def test_d1_cannon_on_a_ram_is_swapped_when_a_troop_is_in_hand():
    out = D.apply(_st(10.0, ["Knight", "Valkyrie", "Cannon", "Arrows"], [_ram()]), KB, 1.0, {}, dict(HOLD))
    assert out["action"] == "play" and out["card"] == "Knight" and out["advdef"] == "matchup"            # D1 alone picks the Cannon here


# ---- R1_NO_WAIT ----
@pytest.mark.parametrize("kind", ["Wizard", "Musketeer"])
def test_r1_reserve_no_longer_holds_an_answer_to_a_wizard_or_musketeer(kind, monkeypatch):
    s = state(5.0, ["Knight", "Archers", "Spear Goblins", "Giant"], typed(kind, (RIGHT_X, 345)), towers={"your_right": 0.9})
    a = advise.advise(s, KB, SCALE, {})
    assert a["action"] == "play" and a["lane"] == "right"
    monkeypatch.setattr(advise, "R1_NO_WAIT", False)
    b = advise.advise(s, KB, SCALE, {})
    assert b["action"] == "hold" and "R1" in b["why"]                                                   # the old rule, switch off


def test_r1_reserve_still_holds_for_other_attackers():
    for kind in ("Knight", "Valkyrie"):
        s = state(5.0, ["Knight", "Archers", "Spear Goblins", "Giant"], typed(kind, (RIGHT_X, 345)), towers={"your_right": 0.9})
        a = advise.advise(s, KB, SCALE, {})
        assert a["action"] == "hold" and "R1" in a["why"], kind


def test_r1_no_wait_against_a_mini_pekka_but_not_with_a_measured_bad_pick(monkeypatch):
    mp = typed("Mini P.E.K.K.A", (RIGHT_X, 345))
    s = state(5.0, ["Valkyrie", "Arrows", "Giant", "Battle Ram"], mp, towers={"your_right": 0.9})
    a = advise.advise(s, KB, SCALE, {})
    assert a["action"] == "play" and a["card"] == "Valkyrie"
    bad = state(4.0, ["Cannon", "Valkyrie", "Arrows", "Giant"], mp, towers={"your_right": 0.9})
    b = advise.advise(bad, KB, SCALE, {})
    assert b["action"] == "hold" and "R1 Cannon" in b["why"]                                          # Cannon on a Mini P.E.K.K.A: the old hold stands
    monkeypatch.setattr(advise, "R1_NO_WAIT", False)
    c = advise.advise(s, KB, SCALE, {})
    assert c["action"] == "hold" and "R1" in c["why"]
