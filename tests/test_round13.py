"""Round 13 (improver cycle 7): swarm discipline, tempo win condition, counter-push, double-elixir Arrows, group labels.

Situations rebuilt from recorded rows (state/matches/loss/20261126-231530_m2/{units,timeline,events}.jsonl, state/exec_log.jsonl). Each behaviour test also runs
the frozen advisor of the start of this cycle (advise_round13_baseline.py) to show the recorded mistake is reproduced there."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
import advise  # noqa: E402
import advise_round13_baseline as base  # noqa: E402
from test_play import KB  # noqa: E402
from test_round9 import st  # noqa: E402


def run(s, mem=None, mod=advise):
    return mod.advise(s, KB, 1.0, {} if mem is None else mem)


# 231530_m2 133.6 s: 11+ enemy units in the right lane (Minion Horde / Skeleton Army / Skeletons / untyped), right tower 0.585, elixir 4.1.
# Live: 'Musketeer is the cheapest sensible answer ... swarm-like' (exec 133.7 s), then Arrows / Archers / Skeletons / Knight one every 3-4 s at 1-4 elixir
# while the right tower fell (1491 hp lost in the 130-174 s episode) and later the king.
SWARM = [(400, 347, None), (430, 366, "Minion Horde"), (404, 369, None), (434, 395, None), (413, 398, None), (408, 418, "Skeleton Army"),
         (409, 436, None), (396, 483, None), (433, 493, None), (436, 509, "Skeletons")]
TW = {"enemy_left": 0.874, "enemy_right": 1.0, "your_left": 0.6, "your_right": 0.585}


def swarm_state(elixir, hand, t=133.6, towers=None):
    en = [{"x": x, "y": y, "type": ty, "age_s": 2.0, "track_id": i} for i, (x, y, ty) in enumerate(SWARM)]
    return st(elixir, hand, enemies=en, t=t, towers=towers or TW)


def test_no_four_elixir_single_target_card_into_a_swarm_without_splash():
    hand = ["Musketeer", "Mini P.E.K.K.A", "Goblin Cage", "Giant"]
    s = swarm_state(4.1, hand)
    b = run(s, mod=base)
    assert b["action"] == "play" and b["card"] == "Musketeer"                  # the recorded play
    # round 14 (cycle 8, live 235921_m1/m3 soak holds before whole-tower losses): pure holds only while the tower is >= 70 %; at 58 % the card goes
    assert run(s)["action"] == "play"
    a = run(swarm_state(4.1, hand, towers=dict(TW, your_right=0.75)))
    assert a["action"] == "hold" and a.get("rule") == "round13_soak"


def test_a_cheap_soaker_replaces_the_musketeer_against_a_swarm():
    hand = ["Musketeer", "Knight", "Goblin Cage", "Giant"]
    s = swarm_state(4.1, hand)
    a = run(s)
    assert a["action"] == "play" and a["card"] in ("Knight",), a.get("why")


def test_second_single_target_card_into_the_same_swarm_waits_for_the_soak_window():
    hand = ["Knight", "Archers", "Goblin Cage", "Giant"]
    mem = {}
    tw = dict(TW, your_right=0.75)                                               # round 14: soak holds need a healthy (>= 70 %) tower
    a1 = run(swarm_state(6.1, hand, towers=tw), mem)
    assert a1["action"] == "play" and a1["card"] in ("Knight", "Archers")
    hand2 = ["Archers", "Musketeer", "Goblin Cage", "Giant"] if a1["card"] == "Knight" else ["Knight", "Musketeer", "Goblin Cage", "Giant"]
    a2 = run(swarm_state(4.0, hand2, t=136.6, towers=tw), mem)                   # 3 s later, the same swarm, tower unchanged
    assert a2["action"] == "hold" and "soak" in a2["why"]


def test_splash_first_when_the_arrows_are_in_hand_but_not_yet_affordable():
    """Overlay unit test: a single-target play into the swarm while the Arrows wait for elixir becomes a hold (splash first)."""
    s = swarm_state(2.6, ["Arrows", "Knight", "Goblin Cage", "Giant"])
    s["elixir"] = 2.6
    out = {"action": "play", "card": "Spear Goblins", "plan": [{"slot": 1, "card": "Spear Goblins", "cost": 2, "lane": "right", "why": "cheapest sensible answer"}]}
    a = advise.round13_overlay(s, KB, 1.0, {}, out)
    assert a["action"] == "hold" and a.get("rule") == "round13_splash_first"


def test_a_low_tower_lifts_the_soak_rule():
    hand = ["Musketeer", "Mini P.E.K.K.A", "Goblin Cage", "Giant"]
    s = swarm_state(4.1, hand, towers=dict(TW, your_right=0.3))
    a = run(s)
    assert a["action"] == "play"


# ------------------------------------------------------------------------------------------------ tempo win condition
def _quiet(elixir, t=80.0, opp=None):
    s = st(elixir, ["Giant", "Archers", "Musketeer", "Knight"], enemies=[], t=t)
    s["opponent"] = opp or {"elixir_est": 7.5, "elixir_high": 8.5, "elixir_low": 6.5, "deploys_seen": 8, "last_deploy_t": t - 6, "last_deploy_x": 420,
                            "last_deploy_cost": 3}
    return s


def test_giant_instead_of_a_no_threat_hold_on_the_opponent_full_veto():
    """Sim (cycle 7): with the Giant in hand and >= 6.5 elixir the advisor held 'no threat' 1.2k ticks on no_push_opp_full_no_survivor alone."""
    s = _quiet(8.2)
    b = run(s, mod=base)
    assert b["action"] == "hold"
    a = run(s)
    assert a["action"] == "play" and a["card"] == "Giant" and a.get("rule") == "round13_tempo_wc"
    assert a["lane"] == "left"                                                   # their last play was in the right lane: the quiet lane


def test_no_tempo_giant_with_an_attacker_on_our_half_or_too_little_elixir():
    s = _quiet(7.6)                                                              # single elixir: Giant 5 + 3
    assert run(s).get("card") != "Giant"
    s = _quiet(9.0)
    s["enemy_units"] = [{"team": "enemy", "x": 170, "y": 420, "hp": 1.0, "type": None, "stale": True}]
    assert run(s).get("rule") != "round13_tempo_wc"


def test_tempo_giant_waits_twenty_seconds_after_the_last_one():
    mem = {}
    a = run(_quiet(8.5), mem)
    assert a["card"] == "Giant"
    s = _quiet(8.5, t=90.0)
    assert run(s, mem).get("rule") != "round13_tempo_wc"


def test_counter_push_support_behind_a_surviving_knight():
    s = st(5.6, ["Musketeer", "Archers", "Skeletons", "Arrows"], enemies=[], t=100.0)
    s["opponent"] = {"elixir_est": 7.0, "elixir_high": 8.0, "elixir_low": 6.0, "deploys_seen": 8, "last_deploy_t": 95.0, "last_deploy_x": 420, "last_deploy_cost": 3}
    s["friendly_units"] = [{"team": "friendly", "x": 170, "y": 400, "hp": 0.8, "type": "Knight", "stale": False}]
    a = run(s)
    assert a["action"] == "play" and a.get("rule") == "round13_counter" and a["lane"] == "left" and a["card"] == "Archers"   # round 14: Musketeer would leave 1.6 < 2.5
    assert a["to_ref"][1] > 400                                                  # behind the survivor (toward our side)


def test_double_elixir_arrows_are_kept_for_more_than_three_units():
    en = [{"x": 410 + dx, "y": 330 + dy, "type": "Goblins", "age_s": 1.0, "track_id": i} for i, (dx, dy) in enumerate(((0, 0), (12, 6), (-12, 6)))]
    hand = ["Arrows", "Knight", "Archers", "Giant"]
    s = st(6.0, hand, enemies=en, t=140.0)
    b = run(s, mod=base)
    a = run(s)
    if b.get("card") == "Arrows":
        assert a.get("card") != "Arrows"
    s1 = st(6.0, hand, enemies=en, t=60.0)                                       # single elixir: unchanged
    assert run(s1).get("card") == run(s1, mod=base).get("card")


def test_group_label_names_the_composition_not_n_times_the_tank():
    """231530/220241_m13: '4 x Mini P.E.K.K.A' was one Mini P.E.K.K.A with Goblins / untyped units (recorder cycle 2 report)."""
    en = [{"x": 410, "y": 430, "type": "Mini P.E.K.K.A", "age_s": 3.0, "track_id": 1},
          {"x": 425, "y": 425, "type": "Goblins", "age_s": 3.0, "track_id": 2},
          {"x": 395, "y": 435, "type": None, "age_s": 3.0, "track_id": 3}]
    s = st(7.0, ["Knight", "Musketeer", "Archers", "Giant"], enemies=en, t=60.0)
    a = run(s)
    assert "x Mini P.E.K.K.A" not in (a.get("why") or "")
