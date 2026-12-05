"""Round 14 (improver cycle 8): live check of the round 13 soak holds.

Live 20261126-235921_m1 10-21 s (state/matches/unknown/20261126-235921_m1/units.jsonl, timeline.jsonl, state/exec_log.jsonl): Skeletons (1 elixir) went at the
left-lane Archers at 10.1 s; from 11.2 to 14.9 s round 13 held 'a defender went in, the tower soaks it' six times at 6.1-7.1 elixir instead of the planned
Archers against 5 Minions + Goblins, and each hold left a phantom 'Archers was played 0.0 s ago' note that blocked the lane for 2.5 s more. The left tower
went 1890 -> 0 by 21.4 s. 235921_m3 14.5 s and 235921_m1 217.7 s: the same hold right before 1834 / 785 hp went in 6 s. Each test also runs the frozen
advisor of the start of this cycle (advise_round14_baseline.py) to show the recorded hold is reproduced there."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
import advise  # noqa: E402
import advise_round14_baseline as base  # noqa: E402
from test_play import KB  # noqa: E402
from test_round9 import st  # noqa: E402

# 235921_m1 11.78 s, enemy units of the left lane as archived (the stale untyped blip dropped)
M1 = [(159.6, 312.9, "Minions", 0.5), (181.5, 312.9, "Minions", 0.5), (171.0, 327.6, "Minions", 0.1), (201.7, 396.0, "Goblins", 6.4),
      (151.3, 403.6, "Goblins", 5.0), (162.0, 450.2, "Minions", 6.6), (211.1, 452.5, "Minions", 7.5), (155.4, 496.0, "Goblins", 5.3),
      (193.7, 425.2, "Archers", 6.7)]
HAND = ["Archers", "Knight", "Mini P.E.K.K.A", "Giant"]       # Musketeer (6.1 s) and Skeletons (10.1 s) were just played, no Arrows in hand


def m1_state(t=11.8, elixir=6.1, units=M1, left=1.0):
    en = [{"x": x, "y": y, "type": ty, "age_s": a, "track_id": i} for i, (x, y, ty, a) in enumerate(units)]
    return st(elixir, HAND, enemies=en, t=t, towers={"enemy_left": 1.0, "enemy_right": 1.0, "your_left": left, "your_right": 1.0})


def soak_mem(def_t=10.1, def_cost=1.0, t=11.8):
    """Memory as left by the live Skeletons play into that lane at 10.1 s (the round 13 soak window)."""
    return {"r13": {"match": 1, "t": t - 0.2, "def": {"left": def_t}, "def_cost": {"left": def_cost}, "wc_t": None, "counter_t": -1e9}}


def test_recorded_soak_hold_is_reproduced_on_the_baseline():
    b = base.advise(m1_state(), KB, 1.0, soak_mem())
    assert b["action"] == "hold" and b.get("rule") == "round13_soak", b.get("why")


def test_archers_go_into_a_minion_swarm_after_only_skeletons_went_in():
    a = advise.advise(m1_state(), KB, 1.0, soak_mem())
    assert a["action"] == "play", a.get("why")
    assert a.get("rule") != "round13_soak"


def test_a_skeletons_defender_is_not_a_soak_even_against_a_ground_swarm():
    ground = [(x, y, "Goblins" if ty == "Minions" else ty, age) for x, y, ty, age in M1]
    s = m1_state(units=ground)
    assert base.advise(s, KB, 1.0, soak_mem()).get("rule") == "round13_soak"
    assert advise.advise(s, KB, 1.0, soak_mem()).get("rule") != "round13_soak"
    assert advise.advise(s, KB, 1.0, soak_mem(def_cost=3.0)).get("rule") == "round13_soak"     # a Knight / Archers in it still soaks


def test_no_soak_hold_while_the_tower_is_dropping():
    ground = [(x, y, "Goblins" if ty == "Minions" else ty, age) for x, y, ty, age in M1]
    mem = soak_mem(def_cost=3.0, t=12.0)
    advise.advise(m1_state(t=12.0, units=ground, left=1.0), KB, 1.0, mem)          # 1890 hp
    a = advise.advise(m1_state(t=14.0, units=ground, left=0.88), KB, 1.0, mem)      # 2 s later 1663 (12 % gone; recorder hp_loss_rate unset)
    assert a.get("rule") != "round13_soak", a.get("why")


def test_a_hold_leaves_no_phantom_answer_note():
    """After a soak hold nothing was played: the next tick must not wait 2.5 s for 'Archers was played 0.0 s ago'."""
    ground = [(x, y, "Goblins" if ty == "Minions" else ty, age) for x, y, ty, age in M1]
    mem = soak_mem(def_cost=3.0)
    a = advise.advise(m1_state(units=ground), KB, 1.0, mem)
    assert a.get("rule") == "round13_soak"
    assert not any("Archers" in (n.get("cards") or []) for n in mem.get("answers") or [])
    mb = soak_mem(def_cost=3.0)
    base.advise(m1_state(units=ground), KB, 1.0, mb)
    assert any("Archers" in (n.get("cards") or []) for n in mb.get("answers") or [])    # the baseline kept the phantom


def test_counter_push_support_keeps_a_reserve():
    """Sim 220241_m3 78.8 s: a round 13 counter-push Archers at ~5 elixir left ~2; the big hit at 85.1 s was answered 1.7 s late (0.0 s before round 13)."""
    s = st(5.1, ["Archers", "Mini P.E.K.K.A", "Skeletons", "Arrows"], enemies=[], t=100.0)
    s["opponent"] = {"elixir_est": 7.0, "elixir_high": 8.0, "elixir_low": 6.0, "deploys_seen": 8, "last_deploy_t": 95.0, "last_deploy_x": 420, "last_deploy_cost": 3}
    s["friendly_units"] = [{"team": "friendly", "x": 170, "y": 400, "hp": 0.8, "type": "Knight", "stale": False}]
    assert base.advise(s, KB, 1.0, {}).get("rule") == "round13_counter"
    assert advise.advise(s, KB, 1.0, {}).get("rule") != "round13_counter"
    s["elixir"] = 5.6
    assert advise.advise(s, KB, 1.0, {}).get("rule") == "round13_counter"
