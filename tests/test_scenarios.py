"""The 18 unit-test scenarios of notes/research_round2.md ('Unit-test scenarios') run against advise.advise(), plus
tests of tools/sim.py. Scenarios already covered by tests/test_advise*.py are cross-referenced, not duplicated:
  3, 4 -> test_advise.py::test_skeletons_are_the_first_choice_decoy..., test_advise_rules.py::test_mini_pekka_kite_skips_skeletons...
  5, 6 -> test_advise_rules.py rule 9 tests;  7, 8 -> ::test_ram_and_royal_giant_get_mini_pekka_and_never_a_pull
  9 -> ::test_wall_breakers_are_answered_early_in_the_middle
Scenarios the advisor currently fails are strict xfails whose reason names the advisor behaviour (advise.py is not ours to edit).
"""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))
import advise  # noqa: E402
import sim  # noqa: E402

KB = json.loads((ROOT / "cards.json").read_text(encoding="utf-8"))
WIN = {"left": 555, "top": 0, "width": 730, "height": 1200, "screen_w": 1920, "screen_h": 1200}
SCALE = 868 / 1200
LEFT_X, RIGHT_X = 170, 412
BACK_Y = 150          # their side, far from the bridge (river is y 386)


def state(elixir, names, enemies=(), opponent=None, t=100.0, friendly=(), towers=None):
    hand = [{"slot": i, "state": "card", "card": n} if n else {"slot": i, "state": "empty", "card": None}
            for i, n in enumerate(list(names) + [None] * (4 - len(names)))]
    return {"status": "ok", "in_match": True, "elixir": elixir, "t": t, "hand": hand, "window": WIN,
            "towers": towers or {"enemy_left": 1.0, "enemy_right": 1.0}, "enemy_units": list(enemies),
            "friendly_units": list(friendly), "opponent": opponent if opponent is not None else {"elixir_high": 8}}


def unit(kind, x, y, team="enemy", hp=1.0):
    return {"team": team, "x": x, "y": y, "hp": hp, "type": kind}


def run(s):
    return advise.advise(s, KB, SCALE)


def plays(a):
    return a.get("plan", []) if a["action"] == "play" else []


# 1
def test_s01_golem_in_back_gets_cheap_pressure_in_the_other_lane_not_giant_or_arrows():
    opp = {"elixir_high": 8, "last_deploy_t": 96.0, "last_deploy_x": RIGHT_X, "last_deploy_cost": 8}
    a = run(state(8, ["Knight", "Giant", "Spear Goblins", "Arrows"], [unit("Golem", RIGHT_X, BACK_Y)], opp))
    assert a["action"] == "play" and a["card"] in ("Knight", "Spear Goblins") and a["lane"] == "left"
    assert all(p["card"] not in ("Giant", "Arrows") for p in a["plan"])


# 2
def test_s02_golem_at_four_elixir_waits_or_cycles_the_cheapest_no_giant():
    opp = {"elixir_high": 8, "last_deploy_t": 96.0, "last_deploy_x": RIGHT_X, "last_deploy_cost": 8}
    a = run(state(4, ["Giant", "Arrows", "Minions", "Archers"], [unit("Golem", RIGHT_X, BACK_Y)], opp))
    assert all(p["card"] != "Giant" for p in plays(a))
    assert a["action"] == "hold" or all(p["cost"] <= 3 for p in plays(a))


# 10
def test_s10_skeleton_barrel_is_killed_early_by_a_ranged_or_air_card_not_skeletons():
    # round 5 (R1, deliberate): with 5 elixir a 3-elixir answer would break the 3-elixir reserve and the barrel is still before the river, so the test has 6
    a = run(state(6, ["Minions", "Archers", "Skeletons"], [unit("Skeleton Barrel", LEFT_X, 330)]))
    assert a["action"] == "play" and a["card"] in ("Archers", "Musketeer", "Minions")


# 11
def test_s11_no_more_cards_into_a_lane_with_a_fresh_enemy_cannon():
    friendly = [unit("Giant", RIGHT_X, 370, "friendly"), unit("Musketeer", RIGHT_X, 395, "friendly")]
    enemies = [unit("Cannon", RIGHT_X, 300)]
    a = run(state(7, ["Knight", "Archers", "Arrows", "Spear Goblins"], enemies, friendly=friendly))
    assert all(p["lane"] != "right" for p in plays(a))


# 12
def test_s12_skeleton_army_on_our_giant_gets_arrows_at_once():
    friendly = [unit("Giant", 175, 330, "friendly")]
    enemies = [unit("Skeletons", 160, 330), unit("Skeletons", 175, 340), unit("Skeletons", 185, 325), unit("Skeletons", 170, 335)]
    a = run(state(6, ["Arrows", "Knight"], enemies, friendly=friendly))
    assert a["action"] == "play" and a["card"] == "Arrows"


# 13
def test_s13_survivor_knight_gets_musketeer_first_giant_only_with_eight_left():
    friendly = [unit("Knight", LEFT_X, 380, "friendly", hp=0.7)]
    opp = {"elixir_high": 5, "elixir_est": 3}
    a = run(state(9, ["Giant", "Musketeer"], friendly=friendly, opponent=opp))
    assert a["action"] == "play" and a["card"] == "Musketeer"
    cards = [p["card"] for p in a["plan"]]
    if "Giant" in cards:
        assert 9 - sum(KB["cards"][c]["cost"] for c in cards[:cards.index("Giant")]) >= 8


# 14
def test_s14_opening_at_ten_elixir_no_giant_no_big_spend():
    opp = {"elixir_high": 10, "deploys_seen": 0}
    a = run(state(10, ["Giant", "Spear Goblins", "Archers", "Knight"], opponent=opp, t=10.0))
    assert all(p["card"] != "Giant" for p in plays(a))
    assert len(plays(a)) <= 1 and all(p["cost"] <= 2 for p in plays(a))


# 15
def test_s15_spell_has_cycled_back_so_archers_not_skeletons_against_spear_goblins():
    seen = ["Zap", "Cannon", "Knight", "Hog Rider", "Giant"]
    opp = {"elixir_high": 8, "deck": {"seen": seen, "last_plays": ["Cannon", "Knight", "Hog Rider", "Giant"]}}
    a = run(state(5, ["Skeletons", "Archers"], [unit("Spear Goblins", RIGHT_X, 420)], opp))
    assert a["action"] == "play" and a["card"] == "Archers"


# 16
@pytest.mark.xfail(strict=True, reason='advise.py: a lone Musketeer past the bridge is always answered in its lane (fastest_killer / listed answers) even when the opponent estimate is under 3 elixir; no rule skips the emergency reply or switches to opposite-lane pressure')
def test_s16_lone_musketeer_with_drained_opponent_is_not_answered_in_its_lane():
    opp = {"elixir_high": 2, "elixir_est": 2}
    a = run(state(6, ["Knight", "Archers", "Spear Goblins", "Arrows"], [unit("Musketeer", RIGHT_X, 345)], opp))
    assert all(p["lane"] != "right" for p in plays(a))


# 17
@pytest.mark.xfail(strict=True, reason='advise.py: at 2:30 with 10 elixir and a Giant in hand the double-elixir push threshold (8) fires and the Giant is played alone; expected the cheapest card (Skeletons) to cycle first')
def test_s17_late_game_at_cap_with_empty_board_cycles_the_cheapest_not_giant_alone():
    a = run(state(10, ["Skeletons", "Giant"], t=150.0))
    assert a["action"] == "play" and "Skeletons" in [p["card"] for p in a["plan"]]
    assert [p["card"] for p in a["plan"]] != ["Giant"]


# 18
def test_s18_drained_after_golem_giant_goes_opposite_and_nothing_else_is_spent():
    opp = {"elixir_high": 0, "elixir_est": 0, "last_deploy_t": 97.0, "last_deploy_x": RIGHT_X, "last_deploy_cost": 8}
    # round 5 (R4, deliberate): a Giant needs about 8 elixir even against a drained opponent (was 6): the test now has 8
    a = run(state(8, ["Giant", "Arrows"], [unit("Golem", RIGHT_X, BACK_Y)], opp))
    assert a["action"] == "play" and a["card"] == "Giant" and a["lane"] == "left"
    assert [p["card"] for p in a["plan"]] == ["Giant"]            # the remaining 1 elixir is held, Arrows is not wasted


# ---- tools/sim.py -----------------------------------------------------------------------------------------------
def test_sim_cycle_rotates_the_hand_through_the_queue():
    c = sim.Cycle(["a", "b", "c", "d"], ["e", "f", "g", "h"])
    assert c.play(1) == "b" and c.hand == ["a", "e", "c", "d"] and c.queue == ["f", "g", "h", "b"]


def test_sim_regen_rates_and_double_elixir():
    assert sim.regen_rate(10) == pytest.approx(1 / 2.8) and sim.regen_rate(130) == pytest.approx(1 / 1.4)


def test_sim_deck_is_read_from_draws_and_padded():
    ev = [{"type": "card_drawn", "t": 1, "slot": i, "card": c} for i, c in enumerate(["Knight", "Giant", "Arrows"])]
    d = sim.deck_from_events(ev)
    assert d[:3] == ["Knight", "Giant", "Arrows"] and len(d) == 8 and len(set(d)) == 8


def test_sim_elixir_caps_at_ten_and_spends_on_plays():
    rows = [{"t": i * 0.5, "elixir": 10.0, "towers": {}} for i in range(41)]       # 20 s, empty board
    deck = ["Spear Goblins", "Archers", "Knight", "Arrows", "Giant", "Musketeer", "Minions", "Mini P.E.K.K.A"]
    r = sim.simulate(rows, {}, [], deck, KB)
    assert r["n_plays"] >= 1 and r["elixir_spent"] > 0
    assert 0 <= r["final_elixir"] <= 10 and r["mean_elixir_at_play"] <= 10
    assert r["elixir_spent"] <= 10 + 20 / 2.8 + 1e-6                                 # cannot spend more than start + regen


def test_sim_runs_on_the_recorded_match_if_present():
    if not (ROOT / "state" / "timeline.jsonl").exists():
        pytest.skip("no recorded state")
    m = sim.load_match(ROOT / "state", None, None)
    r = sim.simulate(m["rows"], m["units"], m["deploys"], sim.deck_from_events(m["events"]), KB)
    assert r["n_plays"] > 0 and "APPROXIMATION" in sim.report(m, r)
