"""Round 20 (live run 20261127-183423): the attack gate and the defence floor of advise.round20_overlay."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
import advise  # noqa: E402
from test_play import KB, WIN  # noqa: E402

HAND = ["Bomber", "Battle Ram", "Valkyrie", "Knight"]


def st(elixir, hand=HAND, enemies=(), friends=(), t=100.0, rate=None):
    return {"status": "ok", "in_match": True, "match": 20, "t": t, "elixir": elixir, "window": WIN,
            "hand": [{"slot": i, "state": "card", "card": c} for i, c in enumerate(hand)],
            "towers": {"your_left": 1.0, "your_right": 1.0, "enemy_left": 1.0, "enemy_right": 1.0, "your_king": 1.0, "enemy_king": 1.0},
            "towers_abs": {"your_left": 2030, "your_right": 2030, "enemy_left": 2030, "enemy_right": 2030},
            "hp_loss_rate": rate or {}, "enemy_units": [dict(u) for u in enemies], "friendly_units": [dict(u) for u in friends],
            "opponent": {"elixir_est": 3.0}}


def unit(x, y, typ=None, tid=1, hp=1.0, vy=30.0):
    return {"team": "enemy", "x": x, "y": y, "type": typ, "track_id": tid, "hp": hp, "stale": False, "vx": 0.0, "vy": vy, "age_s": 4.0}


def ram(why="cardlogic offence: the opponent is drained"):
    return advise._r8_mkplay(1, "Battle Ram", 4.0, "right", 412, 300, why, "test", WIN, 1.0)


def test_attack_is_dropped_when_it_leaves_less_than_the_units_on_the_way_are_worth():
    """m8 28.5 s: Battle Ram at 5.0 elixir with Archers + an untyped unit walking down the other lane; the left tower fell at 0-2 elixir."""
    s = st(5.0, enemies=[unit(176, 250, "Archers", 7), unit(203, 250, "Archers", 8), unit(175, 312, None, 9)])
    out = advise.round20_overlay(s, KB, 1.0, {}, advise._finish_r8([ram()], 5.0, 3.0))
    assert out["action"] == "hold" and out.get("rule") == "r20_gate", out.get("why")


def test_attack_goes_through_with_nothing_on_the_way_or_enough_in_the_bank():
    plan = advise._finish_r8([ram()], 5.0, 3.0)
    assert advise.round20_overlay(st(5.0), KB, 1.0, {}, plan)["card"] == "Battle Ram"
    s = st(9.0, enemies=[unit(176, 250, "Archers", 7), unit(203, 250, "Archers", 8)])
    assert advise.round20_overlay(s, KB, 1.0, {}, advise._finish_r8([ram()], 9.0, 3.0))["card"] == "Battle Ram"


def test_attack_is_not_gated_at_the_cap_and_a_tower_finish_never_is():
    en = [unit(176, 250, "Archers", 7), unit(203, 250, "Archers", 8), unit(175, 312, None, 9)]
    assert advise.round20_overlay(st(9.8, enemies=en), KB, 1.0, {}, advise._finish_r8([ram()], 9.8, 3.0))["action"] == "play"
    fin = advise._r8_mkplay(0, "Arrows", 3.0, "left", 170, 215, "OVERRIDE: enemy left tower has 38 hp", "tower_finish_override", WIN, 1.0)
    out = advise.round20_overlay(st(3.2, ["Arrows", "Battle Ram", "Valkyrie", "Knight"], enemies=en), KB, 1.0, {}, advise._finish_r8([fin], 3.2, 3.0))
    assert out["action"] == "play" and out["card"] == "Arrows"


def test_a_defence_in_the_threatened_lane_is_kept_and_the_attack_beside_it_dropped():
    en = [unit(176, 400, "Archers", 7), unit(203, 400, "Archers", 8), unit(175, 420, None, 9)]
    knight = advise._r8_mkplay(3, "Knight", 3.0, "left", 200, 470, "2 Archers in the left lane", "test", WIN, 1.0)
    out = advise.round20_overlay(st(7.0, enemies=en), KB, 1.0, {}, advise._finish_r8([knight, ram()], 7.0, 3.0))
    assert out["action"] == "play" and [p["card"] for p in out["plan"]] == ["Knight"]


def test_a_hold_with_elixir_in_the_bank_and_a_group_across_the_river_becomes_an_answer():
    """m8 34.0-36.3 s: 'R1 Valkyrie would leave 1.2 elixir (reserve 4) and the group is not at the tower yet: hold' at 5.2-6.0 elixir."""
    en = [unit(160, 391, "Archers", 7), unit(163, 440, "Archers", 8), unit(186, 393, None, 9)]
    out = advise.round20_overlay(st(6.0, enemies=en), KB, 1.0, {}, {"action": "hold", "why": "left lane: R1 Valkyrie would leave 2.0 elixir"})
    assert out["action"] == "play" and out.get("rule") == "r20_floor" and out["lane"] == "left", out.get("why")
    assert out["card"] in ("Valkyrie", "Knight", "Bomber") and out["to_ref"][1] >= advise.RIVER_Y


def test_the_floor_needs_an_air_hitter_for_air_and_leaves_dying_units_and_cheap_groups_to_the_tower():
    hold = {"action": "hold", "why": "x"}
    minions = [unit(170, 420, "Minions", 1), unit(180, 425, "Minions", 2), unit(160, 430, "Minions", 3)]
    assert advise.round20_overlay(st(7.0, enemies=minions), KB, 1.0, {}, dict(hold))["action"] == "hold"      # Bomber / Valkyrie / Knight cannot hit them
    dying = [unit(170, 430, "Musketeer", 1, hp=0.1)]
    assert advise.round20_overlay(st(7.0, enemies=dying), KB, 1.0, {}, dict(hold))["action"] == "hold"
    cheap = [unit(170, 430, "Spear Goblins", 1)]
    assert advise.round20_overlay(st(7.0, enemies=cheap), KB, 1.0, {}, dict(hold))["action"] == "hold"
    low = [unit(160, 391, "Archers", 7), unit(163, 440, "Archers", 8), unit(186, 393, None, 9)]
    assert advise.round20_overlay(st(3.5, enemies=low), KB, 1.0, {}, dict(hold))["action"] == "hold"           # under 5 elixir the older rules decide


def test_arrows_on_units_they_do_not_kill_count_as_chip():
    cards = KB["cards"]
    share, frac = advise.unit_stake({"type": "Musketeer", "hp": 1.0}, cards, "Arrows")
    assert frac < 0.5
    _, frac_g = advise.unit_stake({"type": "Goblins", "hp": 1.0}, cards, "Arrows")
    assert frac_g == 1.0


def test_the_dead_slot_fallback_is_refused_into_a_push_on_the_way():
    """212224_m1 52.9 s: play.py's fallback sent a Battle Ram 'unplayed for 52s' at 6.0 elixir with a Giant + Goblins + a third unit at the river."""
    en = [unit(378, 323, "Giant", 19, vy=10.0), unit(346, 268, "Goblins", 20), unit(370, 261, None, 18)]
    fb = [dict(ram("fallback: slot 2 (Battle Ram) unplayed for 52s"), fallback=True)]
    assert advise.r20_allows(st(6.0, enemies=en), KB, fb, 6.0) is False
    assert advise.r20_allows(st(6.0), KB, fb, 6.0) is True
    assert advise.r20_allows(st(9.8, enemies=en), KB, fb, 9.8) is True
