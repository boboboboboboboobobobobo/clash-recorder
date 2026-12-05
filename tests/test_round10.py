"""Round 10 (improver cycle 4): tonight's losses of the farm runs 20261126-220241 (m12, m13), 224313 (m1, m2) and 224910 (m1).

Every situation is rebuilt from recorded rows (state/matches/loss/<match>/{timeline,units,events}.jsonl and state/exec_log.jsonl; times quoted).
Each test also runs the frozen advisor of the start of this cycle (advise_round10_baseline.py) to prove the recorded mistake is reproduced there."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
import advise  # noqa: E402
import advise_round10_baseline as base  # noqa: E402
from test_play import KB  # noqa: E402
from test_round9 import st  # noqa: E402


def run(s, mem=None, mod=advise):
    return mod.advise(s, KB, 1.0, {} if mem is None else mem)


def lanes(out):
    return [p["lane"] for p in out.get("plan") or []]


# ------------------------------------------------------------------------------------------------ lone untyped attacker
def test_lone_untyped_unit_walking_to_a_healthy_tower_is_answered():
    """224313_m1 71-85 s: one untyped unit (later typed Valkyrie at 80.5 s) walked down the left lane (y 343 -> 477) while we held 'threat in the left lane
    but nothing affordable' at 5.1-8.1 elixir with Arrows / Goblin Cage / Mini P.E.K.K.A / Knight (events), the tower at 1399/1890 (74 %) being above
    HOLD_TOWER_HP; then 'worth 1.0 elixir, let the tower tank it'; the left tower fell 1399 -> 2 (85.9 s). State at 77.0 s."""
    hand = ["Arrows", "Goblin Cage", "Mini P.E.K.K.A", "Knight"]
    towers = {"enemy_left": 1.0, "enemy_right": 1.0, "your_left": 0.74, "your_right": 1.0}
    s = st(7.1, hand, enemies=[{"x": 143, "y": 427}], t=77.0, towers=towers)
    assert run(s, mod=base)["action"] == "hold"                                     # the recorded hold
    out = run(s)
    assert out["action"] == "play" and out["card"] in ("Knight", "Mini P.E.K.K.A") and lanes(out) == ["left"]


def test_late_lone_untyped_attacker_gets_the_melee_answer_in_front_of_it():
    """224313_m1 78.8 s: the attacker at (143, 456). The middle tile (230, 476) is ~4 tiles away from its path; it reaches the tower in ~3 s.
    The melee answer goes one row in front of it (between it and the tower)."""
    s = st(8.1, ["Arrows", "Goblin Cage", "Mini P.E.K.K.A", "Knight"], enemies=[{"x": 143, "y": 456}], t=78.8,
           towers={"enemy_left": 1.0, "enemy_right": 1.0, "your_left": 0.74, "your_right": 1.0})
    out = run(s)
    tx, ty = out["plan"][0]["to_ref"]
    assert out["action"] == "play" and abs(tx - 143) <= 25 and 456 < ty <= advise.MY_TOWER_Y


def test_lone_untyped_unit_on_a_hurt_tower_gets_a_real_defender_not_skeletons():
    """220241_m12 75.9-79.9 s: an untyped attacker at (164, 471-480) took the left tower 1593 -> 811 (rate 221-229 hp/s) while we held 'nothing affordable'
    / 'worth 1.0 elixir, let the tower tank it' at 3.1-4.1 elixir, then R13 sent Skeletons 'instead of Musketeer' at 79.9 s. Hand (events): Musketeer,
    Skeletons (drawn 74.27 s), Archers, Goblin Cage. State at 77.6 s."""
    hand = ["Musketeer", "Skeletons", "Archers", "Goblin Cage"]
    towers = {"enemy_left": 1.0, "enemy_right": 1.0, "your_left": 0.63, "your_right": 1.0}
    abs_ = {"your_left": 1191, "your_right": 1890, "enemy_left": 1750, "enemy_right": 1750}
    s = st(3.1, hand, enemies=[{"x": 164, "y": 480, "hp": 0.5}], t=77.6, towers=towers, abs_=abs_, rate={"your_left": 225.7})
    b = run(s, mod=base)
    assert b["action"] == "hold" or b["card"] == "Skeletons"
    out = run(s)
    assert out["action"] == "play" and out["card"] == "Archers" and lanes(out) == ["left"]


def test_lone_typed_skeleton_is_still_left_to_a_healthy_tower():
    s = st(6.0, ["Knight", "Archers", "Mini P.E.K.K.A", "Musketeer"], enemies=[{"x": 415, "y": 420, "type": "Skeletons"}], t=60.0,
           towers={"enemy_left": 1.0, "enemy_right": 1.0, "your_left": 1.0, "your_right": 0.95})
    assert run(s)["action"] == "hold"


def test_group_value_of_a_lone_untyped_unit():
    assert advise.group_value([{"type": None}], KB["cards"]) == advise.R10_LONE_UNTYPED_VALUE
    assert advise.group_value([{"type": None}, {"type": None}], KB["cards"]) == 2.0      # swarm pieces keep 1 each


# ------------------------------------------------------------------------------------------------ cap spread into an incoming push
def test_cap_spread_is_one_card_in_the_lane_of_an_incoming_push():
    """220241_m13 18.3 s: elixir 10, Archers left + Musketeer right ('pressure both lanes') while a Minion Horde (deploy 17.28 s at (418, 275)) was at
    (398-428, 302-306) in the right lane; a Mini P.E.K.K.A followed at 21.1 s; 3.1 elixir left, the right tower fell 1890 -> 0 in 26.5-31.6 s."""
    hand = ["Archers", "Musketeer", "Skeletons", "Arrows"]
    en = [{"x": 398, "y": 306}, {"x": 428, "y": 306}, {"x": 405, "y": 302, "type": "Minion Horde"}]
    s = st(10.0, hand, enemies=en, t=20.3)          # at 18.3 s the round 8 opening hold now holds it (test below); from 20 s the spread rule applies
    s["opponent"]["deploys_seen"] = 3
    b = run(s, mod=base)
    assert b["action"] == "play" and len(b["plan"]) == 2                             # the recorded two-lane spread
    out = run(s)
    # round 17: the Minion Horde badge is now worth its card (5) instead of 5/6, so Arrows on that clump (value 7 for 3) answers it before the cap
    # rule; either way ONE card in the right lane, no two-lane spread
    assert out["action"] == "play" and len(out["plan"]) == 1 and lanes(out) == ["right"]
    assert out.get("rule") == "round10_cap_spread" or out["card"] == "Arrows", out.get("why")


def test_cap_spread_with_an_empty_board_is_unchanged():
    s = st(10.0, ["Archers", "Musketeer", "Skeletons", "Arrows"], t=40.0)
    assert run(s)["plan"] == run(s, mod=base)["plan"]


def test_opening_cap_spread_is_held_until_first_info():
    """224313_m1 5.7 s: Musketeer left ('at the cap') + Knight right ('double-lane pressure'), 7 elixir before any enemy crossed; the round 8 opening hold
    only matched 'at the cap', so the second card let the pair through."""
    s = st(10.0, ["Musketeer", "Skeletons", "Arrows", "Knight"], enemies=[{"x": 282, "y": 120, "type": "Archers"}], t=5.7)   # deploy 2.65 s at (282, 81)
    s["opponent"]["deploys_seen"] = 2
    assert run(s, mod=base)["action"] == "play"
    out = run(s)
    assert (out["action"] == "hold" and "opening hold" in out["why"]) or (out.get("rule") == "draft_cap_back" and out["to_ref"][1] > advise.MY_TOWER_Y
            and not advise.is_spell_card(out["card"]))   # round 19: the opening at the cap plays a light troop behind the tower


# ------------------------------------------------------------------------------------------------ ranged attacker short of the at-tower line
def test_ranged_attackers_at_y407_count_as_at_the_tower_in_the_safety_net():
    """220241_m4 47.9-56.5 s: 'Goblins' (probably Spear Goblins) stood at y 407 while the right tower 140 px away fell 1890 -> 508; the round 7 safety net
    needs y >= 435. With an unnamed hand (cost read 3) and the tower losing 150 hp/s (below the round 9 big-hit rate), the net now answers."""
    s = st(6.1, ["Goblin Cage", "Mini P.E.K.K.A", "Skeletons", "Giant"], enemies=[{"x": 389, "y": 407}, {"x": 421, "y": 408, "type": "Goblins"}, {"x": 448, "y": 410}], t=50.0,
           towers={"enemy_left": 1.0, "enemy_right": 1.0, "your_left": 1.0, "your_right": 0.75}, rate={"your_right": 150.0})
    for h in s["hand"]:
        h["card"], h["state"], h["cost"] = None, "card", 3
    b = run(s, mod=base)
    out = run(s)
    assert b["action"] == "hold"
    assert out["action"] == "play" and lanes(out) == ["right"]
