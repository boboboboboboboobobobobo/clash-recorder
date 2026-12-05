"""Round 17 (2026-11-27): loss analysis of the overnight + today matches (tools/sim_round17.py, notes/improvement_log.md 'Round 17').

Recorded shapes behind each test:
- Swarm value: the recorder shows ~1 badge per swarm card (archive 26-27 Nov: Skeleton Army median 1 track of 15 units, Minion Horde 1 of 6,
  Minions 1 of 3). Valued per unit (cost / units) a whole Skeleton Army was 0.2 elixir: 'let the tower tank it' (113245_m2 36-41 s, Minion Horde x2 +
  Minions + Goblins: right tower 1890 -> 0 with let-tower holds), R13 capped the answer at ~1 elixir, Arrows failed its value check.
- cardlogic gate: 120013_m1 (Triple Draft) 25-36 s 'nothing affordable' at 8-9 elixir with Witch / Night Witch / Guards in hand vs an untyped unit:
  every 3+ elixir card without data bonuses scored under MIN_DEFENDER_SCORE because of the flat cost term; the cap rule then sent the Hog Rider.
- Phantom tower: 220241_m13 103-116 s our left tower 'destroyed' while the recorder's digits read 1890 (also 224910_m1, 230241_m1, 220241_m2 ...).
- Under fire: the R1 reserve / R13 cost cap / let-the-tower-tank holds while the lane tower was losing hit points (sim_round17 hold reasons).
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
import advise  # noqa: E402
import advise_round17_baseline as base  # noqa: E402
from test_play import KB  # noqa: E402
from test_round9 import st  # noqa: E402

TW = {"your_left": 1.0, "your_right": 1.0, "enemy_left": 1.0, "enemy_right": 1.0}


def cards(out):
    return [p.get("card") for p in (out.get("plan") or [])] if out.get("action") == "play" else []


def g(*units):
    return [dict({"team": "enemy", "hp": 1.0, "stale": False}, **u) for u in units]


# ------------------------------------------------------------------------------------------------ swarm value
def test_one_visible_track_of_a_swarm_card_is_worth_the_card():
    c = KB["cards"]
    assert advise.group_value(g({"x": 420, "y": 440, "type": "Skeleton Army"}, {"x": 400, "y": 440, "type": "Goblins"}), c) >= 3.0 + 2.0 - 1e-6
    assert base.group_value(g({"x": 420, "y": 440, "type": "Skeleton Army"}, {"x": 400, "y": 440, "type": "Goblins"}), c) < 1.5
    two_horde = g({"x": 420, "y": 440, "type": "Minion Horde"}, {"x": 400, "y": 450, "type": "Minion Horde"})
    assert advise.group_value(two_horde, c) >= 5.0 - 1e-6          # two tracks of one 6-unit card: one card, not 2 x 5/6
    archers3 = g(*({"x": 400 + 10 * i, "y": 440, "type": "Archers"} for i in range(3)))
    assert abs(advise.group_value(archers3, c) - 6.0) < 1e-6         # 3 tracks of a 2-unit card = 2 cards


def test_lone_skeleton_army_is_answered_not_tanked():
    en = [{"x": 420, "y": 440, "type": "Skeleton Army", "track_id": 1}]
    hand = ["Knight", "Archers", "Musketeer", "Giant"]
    b = base.advise(st(6.0, hand, enemies=en, t=40.0, towers=TW), KB, 1.0, {})
    assert b["action"] == "hold" and "let the tower tank" in b["why"], b.get("why")
    a = advise.advise(st(6.0, hand, enemies=en, t=40.0, towers=TW), KB, 1.0, {})
    assert a["action"] == "play" and a["lane"] == "right", a.get("why")


def test_skeleton_army_and_goblins_clump_gets_the_arrows():
    en = [{"x": 420, "y": 430, "type": "Skeleton Army", "track_id": 1}, {"x": 405, "y": 440, "type": "Goblins", "track_id": 2},
          {"x": 430, "y": 445, "track_id": 3}]
    hand = ["Knight", "Archers", "Arrows", "Giant"]
    b = base.advise(st(6.0, hand, enemies=en, t=40.0, towers=TW), KB, 1.0, {})
    assert "Arrows" not in cards(b), b.get("why")
    a = advise.advise(st(6.0, hand, enemies=en, t=40.0, towers=TW), KB, 1.0, {})
    assert cards(a)[:1] == ["Arrows"], a.get("why")


def test_swarm_type_is_read_from_the_data():
    assert advise.is_swarm_type("Skeleton Army") and advise.is_swarm_type("Minion Horde") and advise.is_swarm_type("Goblins")
    assert not advise.is_swarm_type("Knight") and not advise.is_swarm_type(None) and not advise.is_swarm_type("Archers")


# ------------------------------------------------------------------------------------------------ cardlogic gate (foreign / draft hands)
def test_draft_hand_defends_an_untyped_attacker_instead_of_holding():
    hand = ["Witch", "Night Witch", "Guards", "Hog Rider"]
    en = [{"x": 426, "y": 420, "track_id": 3}]
    b = base.advise(st(8.9, hand, enemies=en, t=25.3), KB, 1.0, {})
    assert b["action"] == "hold" and "nothing affordable" in b["why"], b.get("why")
    a = advise.advise(st(8.9, hand, enemies=en, t=25.3), KB, 1.0, {})
    assert a["action"] == "play" and a["lane"] == "right" and a["card"] in ("Guards", "Night Witch", "Witch"), a.get("why")


def test_sensible_gate_ignores_only_the_flat_cost_term():
    class P:
        cost = 5.0

    class C:
        prof = P()
        score = -2.1            # Witch vs one untyped unit: -0.35 x 5 and a small overpay penalty, no data bonus
    assert advise.cl_sensible(C())
    C.score = -3.0             # a real negative (hard-countered) stays out
    assert not advise.cl_sensible(C())


def test_buildings_only_troop_is_never_a_generic_or_big_hit_defender():
    hand = ["Hog Rider", "Zap", "Mortar", "Rocket"]
    en = [{"x": 412, "y": 480, "track_id": 1}, {"x": 420, "y": 470, "track_id": 2}]
    for rate in (None, {"your_right": 500.0}):
        a = advise.advise(st(10.0, hand, enemies=en, t=60.0, rate=rate, towers={**TW, "your_right": 0.6}), KB, 1.0, {})
        assert "Hog Rider" not in cards(a), a.get("why")


# ------------------------------------------------------------------------------------------------ phantom 'destroyed' tower
def test_phantom_destroyed_tower_with_digits_is_restored():
    s = st(5.0, ["Knight", "Archers", "Musketeer", "Giant"], t=104.0, towers={**TW, "your_left": None},
           abs_={"your_left": 0, "your_right": 1890}, src={"your_left": "destroyed", "your_right": "digits+bar"})
    s["towers_raw"] = {"your_left": [1890, 0.986, 0.53], "your_right": [1890, 1.0, 0.5]}
    out = advise.round9_inputs(s, KB, {})
    assert abs(out["towers"]["your_left"] - 0.986) < 1e-6 and out["towers_abs"]["your_left"] == 1890
    assert s["towers"]["your_left"] is None                       # the caller's state is not changed
    s2 = dict(s, towers_raw={"your_left": [None, 0.0, 0.0]})      # a real kill: no digits
    assert advise.round9_inputs(s2, KB, {})["towers"]["your_left"] is None


# ------------------------------------------------------------------------------------------------ under fire: patience holds lifted
def test_r1_reserve_hold_is_lifted_while_the_lane_tower_is_losing_hp():
    en = [{"x": 420, "y": 400, "track_id": 1, "type": "Archers"}, {"x": 440, "y": 400, "track_id": 2, "type": "Archers"}]
    hand = ["Musketeer", "Giant", "Goblin Cage", "Arrows"]
    calm = advise.advise(st(5.0, hand, enemies=en, t=60.0), KB, 1.0, {})
    assert calm["action"] == "hold" and "R1" in calm["why"], calm.get("why")
    b = base.advise(st(5.0, hand, enemies=en, t=60.0, rate={"your_right": 120.0}), KB, 1.0, {})
    assert b["action"] == "hold", b.get("why")
    a = advise.advise(st(5.0, hand, enemies=en, t=60.0, rate={"your_right": 120.0}), KB, 1.0, {})
    assert a["action"] == "play" and a["lane"] == "right" and a["card"] == "Musketeer", a.get("why")


def test_let_the_tower_tank_is_lifted_while_the_tower_is_losing_hp():
    en = [{"x": 420, "y": 440, "type": "Spear Goblins", "track_id": 1}]
    hand = ["Knight", "Archers", "Musketeer", "Giant"]
    calm = advise.advise(st(6.0, hand, enemies=en, t=40.0, towers=TW), KB, 1.0, {})
    hot = advise.advise(st(6.0, hand, enemies=en, t=40.0, towers=TW, rate={"your_right": 100.0}), KB, 1.0, {})
    assert calm["action"] == "hold" and "let the tower" in calm["why"], calm.get("why")
    assert hot["action"] == "play" and hot["lane"] == "right", hot.get("why")
