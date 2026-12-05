import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import advise  # noqa: E402

KB = json.loads((ROOT / "cards.json").read_text(encoding="utf-8"))
WIN = {"left": 555, "top": 0, "width": 730, "height": 1200, "screen_w": 1920, "screen_h": 1200}
SCALE = 868 / 1200


def hand(*names):
    return [{"slot": i, "state": "card", "card": n} for i, n in enumerate(names)]


def state(elixir, names, enemies=(), **kw):
    s = {"status": "ok", "in_match": True, "elixir": elixir, "hand": hand(*names), "window": WIN,
         "towers": {"enemy_left": 1.0, "enemy_right": 1.0}, "enemy_units": list(enemies), "opponent": {"elixir_high": 8}}
    s.update(kw)
    return s


def units(*xy):
    return [{"team": "enemy", "x": x, "y": y, "side": "your_half", "hp": 1.0} for x, y in xy]


def test_waits_when_the_recorder_is_not_ok_or_not_in_a_battle():
    assert advise.advise({"status": "occluded"}, KB, SCALE)["action"] == "wait"
    assert advise.advise({"status": "ok", "in_match": False}, KB, SCALE)["action"] == "wait"
    s = state(5, ["Knight", "Archers", "Giant", "Arrows"])
    s["elixir"] = None
    assert advise.advise(s, KB, SCALE)["action"] == "wait"


def test_swarm_in_a_lane_gets_arrows_on_the_swarm():
    a = advise.advise(state(6, ["Knight", "Archers", "Giant", "Arrows"], units((150, 380), (170, 390), (160, 400))), KB, SCALE)
    assert a["action"] == "play" and a["card"] == "Arrows" and a["slot"] == 3 and a["lane"] == "left"
    # 2026-11-27 spell audit: aimed at the units' ground position, BODY_DY_UNKNOWN px below their (untyped) badges
    assert a["to_ref"][1] == pytest.approx(390 + advise.BODY_DY_UNKNOWN, abs=3)


def test_single_threat_gets_the_cheapest_sensible_answer_in_that_lane():
    # an unknown single unit gets the cheaper Knight first; Mini P.E.K.K.A is kept for a typed tank (Innvader: save the counter)
    a = advise.advise(state(5, ["Knight", "Archers", "Mini P.E.K.K.A", "Arrows"], units((415, 420))), KB, SCALE)
    assert a["action"] == "play" and a["card"] == "Knight" and a["lane"] == "right"
    a = advise.advise(state(3, ["Knight", "Archers", "Mini P.E.K.K.A", "Arrows"], units((415, 420))), KB, SCALE)
    assert a["card"] == "Knight"          # affordable at 3
    a = advise.advise(state(5, ["Archers", "Mini P.E.K.K.A", "Arrows", "Musketeer"], units((415, 420))), KB, SCALE)
    assert a["card"] == "Musketeer"       # no Knight in hand: still not Mini P.E.K.K.A while others fit


def test_threat_with_nothing_affordable_holds():
    a = advise.advise(state(1, ["Knight", "Archers", "Mini P.E.K.K.A", "Arrows"], units((415, 420))), KB, SCALE)
    assert a["action"] == "hold" and a["threat_lane"] == "right"


def test_card_slot_maps_to_the_screenshot_frame():
    a = advise.advise(state(5, ["Knight", "Archers", "Mini P.E.K.K.A", "Arrows"], units((415, 420))), KB, SCALE)
    # the drag starts at the played card's slot centre in screenshot-frame px (window at x 555..1285 of a 1920x1200 screen)
    assert a["from_frame"] == advise.to_frame(advise.SLOT_CENTERS_X[a["slot"]], advise.SLOT_Y, WIN, SCALE)
    assert a["from_frame"][1] == pytest.approx(775, abs=5)
    assert a["from_frame"][0] == pytest.approx([607, 694, 781, 868][a["slot"]], abs=4)


def test_at_the_cap_with_a_giant_pushes_the_weaker_tower_lane():
    s = state(9.9, ["Knight", "Archers", "Giant", "Arrows"])
    s["t"] = 100.0                                                              # mid-game, not the first seconds
    s["towers"] = {"enemy_left": 0.4, "enemy_right": 1.0}
    a = advise.advise(s, KB, SCALE)
    assert a["action"] == "play" and a["card"] == "Giant" and a["lane"] == "left"


def test_a_drained_opponent_is_punished_with_the_giant_below_the_cap():
    # round 5 (R4, deliberate): a Giant needs about 8 elixir even against a drained opponent (was 6): the test now has 8
    s = state(8, ["Knight", "Archers", "Giant", "Arrows"])
    s["opponent"] = {"elixir_high": 2.0, "elixir_est": 1.0}
    a = advise.advise(s, KB, SCALE)
    assert a["action"] == "play" and a["card"] == "Giant"


def test_nothing_to_do_holds_and_unnamed_cards_are_played_only_as_generic_units():
    assert advise.advise(state(5, ["Knight", "Archers", "Giant", "Arrows"]), KB, SCALE)["action"] == "hold"
    assert advise.advise(state(5, [None, None, None, None]), KB, SCALE)["action"] == "hold"          # not at the cap, not idle: nothing to do
    s = state(9.9, [None, None, None, None])
    s["t"] = 20.0                             # round 8: before 8 s with nothing seen from the opponent the cap spend is held (opening hold)
    a = advise.advise(s, KB, SCALE)           # round 7 (run 20261126-203539): an unnamed hand at the cap is played, never left at 10 elixir
    assert a["action"] == "play" and a["card"] is None and a["rule"] == "generic_unnamed"


def typed(kind, *xy, stale=False):
    return [{"team": "enemy", "x": x, "y": y, "side": "your_half", "hp": 1.0, "type": kind, "stale": stale} for x, y in xy]


def test_known_giant_gets_a_listed_answer_with_ranged_support_behind():
    a = advise.advise(state(9.0, ["Knight", "Archers", "Mini P.E.K.K.A", "Musketeer"], typed("Giant", (415, 420))), KB, SCALE)
    assert a["card"] == "Knight" or a["card"] == "Mini P.E.K.K.A"
    assert a["card"] in KB["cards"]["Giant"]["answered_by"]
    plan = a["plan"]
    assert 1 <= len(plan) <= 3 and len({p["slot"] for p in plan}) == len(plan)
    assert sum(p["cost"] for p in plan) <= 9.0
    if len(plan) > 1:
        assert plan[1]["card"] in ("Archers", "Musketeer", "Spear Goblins")


def test_typed_minions_are_not_answered_with_the_knight():
    # ground-only Knight cannot hit air: a listed answer (Musketeer, Archers, Arrows) must be chosen
    a = advise.advise(state(9.0, ["Knight", "Archers", "Mini P.E.K.K.A", "Musketeer"], typed("Minions", (415, 420))), KB, SCALE)
    assert a["card"] in ("Archers", "Musketeer")


def test_typed_skeleton_swarm_gets_arrows():
    a = advise.advise(state(5.0, ["Knight", "Archers", "Mini P.E.K.K.A", "Arrows"], typed("Skeletons", (160, 400), (170, 405), (150, 410))), KB, SCALE)
    assert a["card"] == "Arrows"


def test_plan_never_spends_more_elixir_than_available_and_never_reuses_a_slot():
    for e in (1.0, 3.0, 4.0, 6.0, 8.0, 10.0):
        a = advise.advise(state(e, ["Knight", "Archers", "Mini P.E.K.K.A", "Musketeer"], typed("Giant", (415, 420), (170, 410))), KB, SCALE)
        plan = a.get("plan") or []
        assert sum(p["cost"] for p in plan) <= e
        assert len({p["slot"] for p in plan}) == len(plan)


def test_a_push_is_tank_first_and_support_follows_only_after_the_giant_reaches_the_river():
    mem: dict = {}
    s = state(10.0, ["Giant", "Archers", "Mini P.E.K.K.A", "Spear Goblins"])
    s["t"] = 100.0
    s["towers"] = {"enemy_left": 1.0, "enemy_right": 0.5}
    a = advise.advise(s, KB, SCALE, mem)
    assert a["card"] == "Giant" and a["lane"] == "right"
    assert [p["card"] for p in a["plan"]] == ["Giant"]                          # round 3: not a dump, the Giant alone
    assert mem["tank"]["lane"] == "right"
    # round 18 (live 150658: nothing followed our Giant for 7-11 s or ever): 1 s later a ranged card goes behind it in ITS lane, one card per call
    s2 = state(6.0, ["Spear Goblins", "Archers", "Mini P.E.K.K.A", "Knight"])
    s2["t"] = 101.0
    s2["friendly_units"] = [{"team": "friendly", "x": 412, "y": 470, "hp": 1.0, "stale": False}]
    b = advise.advise(s2, KB, SCALE, mem)
    assert b["action"] == "play" and len(b["plan"]) == 1 and b["lane"] == "right" and b["card"] in ("Archers", "Spear Goblins")
    assert b["to_ref"][1] > 400 and b.get("rule") == "r18_support"
    n_sup = 1
    for t in (103.5, 105.0, 107.5, 110.0):
        s2["t"] = t
        s2["friendly_units"] = [{"team": "friendly", "x": 412, "y": 400, "hp": 1.0, "stale": False}]
        d = advise.advise(s2, KB, SCALE, mem)
        n_sup += int(d["action"] == "play" and d["lane"] == "right")
    assert n_sup <= 3                                                           # two r18 supports at most (plus at most one rule-1e card)


def test_a_lone_mini_pekka_is_kited_to_the_centre_with_a_cheap_decoy():
    a = advise.advise(state(5.0, ["Knight", "Archers", "Spear Goblins", "Arrows"], typed("Mini P.E.K.K.A", (415, 420))), KB, SCALE)
    assert a["card"] == "Spear Goblins"                      # cheapest decoy
    # round 18: the tile comes from the attacker's predicted position (kite_point), not one fixed centre tile; it must pull it
    u = typed("Mini P.E.K.K.A", (415, 420))[0]
    assert not advise.kite_judge(u, "right", tuple(a["to_ref"]), 0.65, None)["late"]
    assert a["to_ref"][0] < 415                               # toward the centre


def test_kite_falls_back_when_no_decoy_is_affordable():
    a = advise.advise(state(1.0, ["Knight", "Archers", "Spear Goblins", "Arrows"], typed("Mini P.E.K.K.A", (415, 420))), KB, SCALE)
    assert a["action"] == "hold"


def test_a_drained_opponent_is_pushed_on_the_opposite_lane_of_their_last_play():
    # round 5 (R4, deliberate): a Giant needs about 8 elixir even against a drained opponent (was 6): the test now has 8
    s = state(8.0, ["Giant", "Archers", "Spear Goblins", "Knight"])
    s["opponent"] = {"elixir_high": 2.0, "elixir_est": 1.0, "last_deploy_x": 420}     # they just played on the right
    a = advise.advise(s, KB, SCALE)
    assert a["card"] == "Giant" and a["lane"] == "left"


# ---- v2 rules from the first executor match (won, but reactive and late with Arrows)

def test_arrows_on_a_clump_before_it_crosses_the_bridge():
    # y 300 is on their side of the bridge (river 395): the old rule waited until y >= 330 and 3 units past it
    # round 5 (R1, deliberate): 6 elixir, not 5: Arrows on a group that is not at the tower yet keeps the 3-elixir reserve
    a = advise.advise(state(6.0, ["Knight", "Archers", "Mini P.E.K.K.A", "Arrows"],
                            typed("Goblins", (150, 300), (165, 305), (158, 312))), KB, SCALE)
    assert a["action"] == "play" and a["card"] == "Arrows"
    assert a["to_ref"][1] == pytest.approx(305 + advise.BODY_DY["Goblins"], abs=8)     # ground position under the badges (2026-11-27)


def test_a_spread_out_group_is_not_arrowed():
    a = advise.advise(state(5.0, ["Knight", "Archers", "Mini P.E.K.K.A", "Arrows"],
                            typed("Goblins", (60, 300), (200, 330), (120, 360))), KB, SCALE)
    assert a.get("card") != "Arrows"


def test_mini_pekka_is_never_the_answer_to_a_swarm():
    hand = ["Knight", "Archers", "Mini P.E.K.K.A", "Musketeer"]           # no Arrows in hand
    for enemies in (typed("Goblins", (150, 380), (160, 385), (155, 390)),
                    typed("Skeletons", (150, 380), (160, 385), (155, 390), (152, 395)),
                    [{"team": "enemy", "x": 150, "y": 380, "type": None}, {"team": "enemy", "x": 160, "y": 385, "type": None}]):
        a = advise.advise(state(9.0, hand, enemies), KB, SCALE)
        assert a["action"] == "play"
        assert all(p["card"] != "Mini P.E.K.K.A" for p in a["plan"]), [p["card"] for p in a["plan"]]


def test_a_lone_giant_still_gets_mini_pekka():
    a = advise.advise(state(9.0, ["Knight", "Archers", "Mini P.E.K.K.A", "Musketeer"], typed("Giant", (415, 420))), KB, SCALE)
    assert a["plan"][0]["card"] in ("Mini P.E.K.K.A", "Knight")


def test_one_small_unit_is_left_to_a_healthy_tower_but_not_a_damaged_one():
    # round 10: a lone UNTYPED unit is no longer assumed to be a Skeleton (tests/test_round10.py); the typed small unit keeps the old rule
    lone = [{"team": "enemy", "x": 415, "y": 420, "type": "Skeletons"}]
    s = state(6.0, ["Knight", "Archers", "Mini P.E.K.K.A", "Musketeer"], lone)
    s["towers"]["your_right"] = 0.95
    assert advise.advise(s, KB, SCALE)["action"] == "hold"                 # saves the elixir
    s["towers"]["your_right"] = 0.4
    assert advise.advise(s, KB, SCALE)["action"] == "play"
    s2 = state(6.0, ["Knight", "Archers", "Mini P.E.K.K.A", "Musketeer"], typed("Mini P.E.K.K.A", (415, 420)))
    s2["towers"]["your_right"] = 0.95
    assert advise.advise(s2, KB, SCALE)["action"] == "play"                # a typed Mini P.E.K.K.A is never ignored


def test_at_the_cap_with_nothing_to_answer_it_pressures_both_lanes():
    s = state(9.9, ["Knight", "Archers", "Spear Goblins", "Musketeer"])
    s["t"] = 90.0
    a = advise.advise(s, KB, SCALE)
    plan = a["plan"]
    assert len(plan) == 2 and {p["lane"] for p in plan} == {"left", "right"}
    assert len({p["card"] for p in plan}) == 2 and sum(p["cost"] for p in plan) <= 9.9


# ---- v3 rules from Not Satoshi's "24 proven rules" (Sep 2026)

def test_support_is_staggered_off_the_answer_column():
    a = advise.advise(state(9.0, ["Knight", "Archers", "Mini P.E.K.K.A", "Musketeer"], typed("Giant", (415, 420))), KB, SCALE)
    plan = a["plan"]
    assert len(plan) >= 2
    assert plan[1]["to_ref"][0] != plan[0]["to_ref"][0]                      # not stacked in one column
    assert abs(plan[1]["to_ref"][0] - plan[0]["to_ref"][0]) >= advise.STAGGER_PX - 15


def test_no_support_is_added_for_one_small_unit():
    s = state(9.0, ["Knight", "Archers", "Mini P.E.K.K.A", "Musketeer"], [{"team": "enemy", "x": 415, "y": 420, "type": None}])
    s["towers"]["your_right"] = 0.3                 # damaged tower: we do answer
    a = advise.advise(s, KB, SCALE)
    assert a["action"] == "play" and len(a["plan"]) == 1                        # one answer, no extra elixir


def test_a_nearly_dead_enemy_tower_is_finished_with_arrows():
    s = state(6.0, ["Knight", "Archers", "Mini P.E.K.K.A", "Arrows"])
    s["towers"] = {"enemy_left": 0.03, "enemy_right": 1.0}
    a = advise.advise(s, KB, SCALE)
    assert a["card"] == "Arrows" and a["lane"] == "left" and "finish" in a["why"]
    s["towers"]["enemy_left"] = 0.5
    assert advise.advise(s, KB, SCALE).get("card") != "Arrows"
    # round 5 (deliberate change): a bar below 12 % with unknown hit points is chipped with a spell (coordinator rule after 172930_m6, lost with the
    # tower at 13 HP); the old expectation "5 % is not worth a card" no longer holds. A bar at 20 % is still left alone.
    s["towers"]["enemy_left"] = 0.05
    assert advise.advise(s, KB, SCALE).get("card") == "Arrows"
    s["towers"]["enemy_left"] = 0.2
    assert advise.advise(s, KB, SCALE).get("card") != "Arrows"


def test_an_enemy_giant_building_up_is_met_with_cheap_pressure_in_the_other_lane():
    giant_back = [{"team": "enemy", "x": 150, "y": 200, "type": "Giant", "hp": 1.0, "side": "opponent_half"}]
    s = state(7.0, ["Knight", "Archers", "Spear Goblins", "Musketeer"], giant_back)
    s["t"] = 90.0
    a = advise.advise(s, KB, SCALE)
    assert a["action"] == "play" and a["lane"] == "right" and a["card"] == "Spear Goblins"     # opposite of the Giant's left lane
    assert len(a["plan"]) == 1 and a["cost"] <= 3                                              # pressure, not a dump
    s["elixir"] = 3.0
    assert advise.advise(s, KB, SCALE)["action"] == "hold"                                     # no elixir to spare


def test_melee_answers_go_toward_the_middle_so_both_towers_engage():
    a = advise.advise(state(9.0, ["Knight", "Archers", "Mini P.E.K.K.A", "Musketeer"], typed("Giant", (415, 420))), KB, SCALE)
    first = a["plan"][0]
    assert first["card"] in ("Mini P.E.K.K.A", "Knight")
    assert first["to_ref"][0] < advise.LANE_X["right"] and first["to_ref"][0] > advise.CENTER_X     # between the lane and the centre
    # Mini P.E.K.K.A vs a Giant has a data tile (4,21) / (13,21) (placements.json, medium); a Knight keeps the hand-written middle row
    assert first["to_ref"][1] in (round(advise.KITE_Y), round(advise._tiles.tile_to_ref(13, 21)[1]))


# ---- v4 rules: defence efficiency, counter-push, lane alternation, cheap punish (Ian77 Nov 2026, Not Satoshi Dec 2025, Miyagi Oct 2026)

HAND4 = ["Knight", "Archers", "Mini P.E.K.K.A", "Musketeer"]


def test_a_defence_never_costs_much_more_than_their_push():
    cheap = state(10.0, HAND4, typed("Giant", (415, 420)))
    cheap["opponent"] = {"elixir_high": 8, "last_deploy_cost": 3}              # they spent 3: answer allowed, big support not
    a = advise.advise(cheap, KB, SCALE)
    assert a["plan"][0]["card"] in ("Mini P.E.K.K.A", "Knight")
    assert sum(p["cost"] for p in a["plan"]) <= 3 + advise.DEFENSE_SLACK + a["plan"][0]["cost"]
    rich = state(10.0, HAND4, typed("Giant", (415, 420)))
    rich["opponent"] = {"elixir_high": 8, "last_deploy_cost": 7}
    assert len(advise.advise(rich, KB, SCALE)["plan"]) >= 2                    # a big push is met with support


def test_no_support_for_a_weakened_attacker():
    hurt = typed("Giant", (415, 420))
    hurt[0]["hp"] = 0.45
    a = advise.advise(state(10.0, HAND4, hurt), KB, SCALE)
    assert a["action"] == "play" and len(a["plan"]) == 1                       # the tower and the first card finish it


def test_an_attacker_that_is_nearly_dead_is_left_to_the_tower():
    dying = typed("Giant", (415, 420))
    dying[0]["hp"] = 0.2
    s = state(10.0, HAND4, dying)
    s["towers"]["your_right"] = 0.9
    assert advise.advise(s, KB, SCALE)["action"] == "hold"                      # a late card would be wasted elixir
    s["towers"]["your_right"] = 0.3                                              # but a damaged tower still gets help
    assert advise.advise(s, KB, SCALE)["action"] == "play"


def test_ranged_and_support_cards_go_low_next_to_the_tower():
    a = advise.advise(state(10.0, ["Musketeer", "Archers", "Arrows", "Spear Goblins"], typed("Minions", (415, 420))), KB, SCALE)
    first = a["plan"][0]
    assert first["card"] in ("Musketeer", "Archers", "Arrows", "Spear Goblins")   # round 5 (R13): one Minions unit is worth 1 elixir, so the 2-elixir ranged card
    if first["card"] != "Arrows":
        assert first["to_ref"][1] >= advise.MY_TOWER_Y - 15


def test_a_survivor_at_the_bridge_gets_support_first_and_a_giant_only_with_elixir_to_spare():
    s = state(6.5, ["Giant", "Archers", "Spear Goblins", "Knight"])
    s["friendly_units"] = [{"team": "friendly", "x": 160, "y": 430, "hp": 0.8, "stale": False}]
    a = advise.advise(s, KB, SCALE)
    assert a["card"] == "Archers" and a["lane"] == "left" and "behind it" in a["why"]     # round 3: the 6.5 elixir Giant counter is gone
    s["elixir"] = 9.9
    g = advise.advise(s, KB, SCALE)
    assert g["card"] == "Giant" and g["lane"] == "left" and "Giant behind it" in g["why"]
    s["elixir"] = 9.9
    s["opponent"] = {"elixir_high": 8, "elixir_est": 9.5}                       # the opponent has the same elixir: no lead, no Giant
    assert advise.advise(s, KB, SCALE)["card"] != "Giant"
    s["friendly_units"] = []
    s["elixir"] = 6.5
    assert advise.advise(s, KB, SCALE)["action"] == "hold"                     # no survivor, elixir not at the cap: wait


def test_pushes_alternate_lanes_when_the_enemy_towers_are_even():
    mem: dict = {}
    s = state(10.0, ["Giant", "Archers", "Spear Goblins", "Knight"])
    s["t"] = 100.0
    s["towers"] = {"enemy_left": 0.9, "enemy_right": 0.95}                    # within the tie band
    first = advise.advise(s, KB, SCALE, mem)["lane"]
    second = advise.advise(s, KB, SCALE, mem)["lane"]
    assert {first, second} == {"left", "right"} and mem["push_lane"] == second


def test_an_uneven_tower_pair_overrides_alternation():
    mem = {"push_lane": "left"}
    s = state(10.0, ["Giant", "Archers", "Spear Goblins", "Knight"])
    s["towers"] = {"enemy_left": 0.3, "enemy_right": 1.0}
    s["t"] = 100.0
    assert advise.advise(s, KB, SCALE, mem)["lane"] == "left"


def test_a_drained_opponent_is_punished_cheaply_when_there_is_no_giant():
    s = state(7.0, ["Knight", "Archers", "Spear Goblins", "Musketeer"])
    s["opponent"] = {"elixir_high": 2.0, "elixir_est": 1.0, "last_deploy_x": 420, "last_deploy_cost": 4}
    a = advise.advise(s, KB, SCALE)
    assert a["action"] == "play" and a["card"] == "Knight" and a["lane"] == "left"
    assert len(a["plan"]) == 1 and a["to_ref"][1] == round(advise.BRIDGE_ROW_Y)  # round 3: bridge spam, one card, not a stack
    assert advise.BRIDGE_ROW_Y < advise.MY_TOWER_Y - 100


# ---- the user's other cards: Skeletons and Goblin Cage

def test_skeletons_are_the_first_choice_decoy_against_a_lone_mini_pekka():
    a = advise.advise(state(5.0, ["Skeletons", "Spear Goblins", "Knight", "Arrows"], typed("Mini P.E.K.K.A", (415, 420))), KB, SCALE)
    assert a["card"] == "Skeletons" and a["cost"] == 1
    assert not advise.kite_judge(typed("Mini P.E.K.K.A", (415, 420))[0], "right", tuple(a["to_ref"]), 0.65, None)["late"]   # round 18 pull tile


def test_a_goblin_cage_pulls_a_giant_through_both_towers():
    a = advise.advise(state(9.0, ["Goblin Cage", "Mini P.E.K.K.A", "Musketeer", "Arrows"], typed("Giant", (415, 390))), KB, SCALE)
    x, y = advise._tiles.tile_to_ref(10, 20)       # the 4-3 plant for a right-lane Giant at the bridge (placements.json pull_giant_cage_43_R)
    assert a["card"] == "Goblin Cage" and a["to_ref"] == [round(x), round(y)]
    deep = advise.advise(state(9.0, ["Goblin Cage", "Mini P.E.K.K.A", "Musketeer", "Arrows"], typed("Giant", (415, 420))), KB, SCALE)
    assert deep["card"] == "Goblin Cage" and deep["to_ref"] != [round(x), round(y)]     # round 18: from y 420 the 4-3 tile is late, a nearer tile pulls
    assert len(a["plan"]) == 1                     # Mini P.E.K.K.A stays in hand for the counter-push


def test_the_cage_is_not_used_against_a_swarm_or_when_not_in_hand():
    a = advise.advise(state(9.0, ["Goblin Cage", "Mini P.E.K.K.A", "Musketeer", "Arrows"],
                            typed("Goblins", (150, 380), (160, 385), (155, 390))), KB, SCALE)
    assert a["card"] == "Arrows"
    b = advise.advise(state(9.0, ["Knight", "Mini P.E.K.K.A", "Musketeer", "Arrows"], typed("Giant", (415, 420))), KB, SCALE)
    assert b["plan"][0]["card"] in ("Mini P.E.K.K.A", "Knight")


def test_in_double_elixir_a_giant_push_starts_at_eight():
    s = state(7.6, ["Giant", "Archers", "Spear Goblins", "Knight"])
    s["t"] = 60.0
    assert advise.advise(s, KB, SCALE)["action"] == "hold"                      # single elixir: wait (round 13 tempo needs Giant 5 + 3 = 8; was 9)
    s["elixir"] = 7.4
    s["t"] = 130.0
    a = advise.advise(s, KB, SCALE)
    assert a["action"] == "play" and a["card"] == "Giant"


def test_a_big_spend_by_the_opponent_is_met_with_cheap_pressure_on_the_other_lane():
    s = state(6.0, ["Knight", "Archers", "Spear Goblins", "Musketeer"])
    s["t"] = 40.0
    s["opponent"] = {"elixir_high": 6, "last_deploy_t": 38.5, "last_deploy_x": 420, "last_deploy_cost": 5}   # 5 elixir on the right
    a = advise.advise(s, KB, SCALE)
    assert a["action"] == "play" and a["lane"] == "left" and a["cost"] <= 3 and len(a["plan"]) == 1
    s["opponent"]["last_deploy_t"] = 20.0                                       # too long ago
    assert advise.advise(s, KB, SCALE)["action"] == "hold"
    s["opponent"] = {"elixir_high": 6, "last_deploy_t": 38.5, "last_deploy_x": 420, "last_deploy_cost": 2}   # a cheap play is not a spend
    assert advise.advise(s, KB, SCALE)["action"] == "hold"


def test_a_giant_class_play_at_seven_elixir_gets_a_cheap_chip_not_a_giant():
    """Round 4: the counter-attack rule punish_giant_class_cheap_only (they spent 5-6, est <= 5): one cheap card in the other lane."""
    s = state(7.0, ["Giant", "Archers", "Spear Goblins", "Knight"])
    s["t"] = 40.0
    s["opponent"] = {"elixir_high": 2.0, "elixir_est": 1.0, "last_deploy_t": 39.0, "last_deploy_x": 420, "last_deploy_cost": 5}
    a = advise.advise(s, KB, SCALE)
    assert a["card"] in ("Spear Goblins", "Knight") and a["lane"] == "left" and a.get("rule") == "punish_giant_class_cheap_only"


def test_the_pressure_rule_does_not_hijack_a_giant_push_when_drained():
    s = state(9.5, ["Giant", "Archers", "Spear Goblins", "Knight"])
    s["t"] = 40.0
    s["opponent"] = {"elixir_high": 2.0, "elixir_est": 1.0, "last_deploy_t": 39.0, "last_deploy_x": 420, "last_deploy_cost": 5}
    a = advise.advise(s, KB, SCALE)
    assert a["card"] == "Giant" and a["lane"] == "left"


def test_no_giant_push_in_the_first_seconds_before_the_opponent_has_shown_anything():
    s = state(9.9, ["Giant", "Archers", "Spear Goblins", "Knight"])
    s["t"] = 20.0
    s["opponent"] = {"elixir_high": 10, "deploys_seen": 0}
    a = advise.advise(s, KB, SCALE)
    assert a.get("card") != "Giant"                                              # cheap cards at the cap instead
    s["opponent"]["deploys_seen"] = 2
    assert advise.advise(s, KB, SCALE)["card"] == "Giant"                        # now it knows something
    s["opponent"]["deploys_seen"] = 0
    s["t"] = 60.0
    assert advise.advise(s, KB, SCALE)["card"] == "Giant"                        # and the window has passed


def test_without_a_giant_a_survivor_gets_support_behind_it():
    s = state(7.0, ["Musketeer", "Archers", "Spear Goblins", "Knight"])
    s["friendly_units"] = [{"team": "friendly", "x": 420, "y": 430, "hp": 0.7, "stale": False}]
    a = advise.advise(s, KB, SCALE)
    assert a["card"] == "Musketeer" and a["lane"] == "right" and "behind it" in a["why"] and len(a["plan"]) == 1


# ---- data-backed answers (clash_recorder/cardstats.py, RoyaleAPI dataset of Oct 2023, our card levels from data/account_levels.json)

def test_a_giant_is_answered_by_the_card_that_kills_it_fastest_not_the_cheapest():
    # in the stats Mini P.E.K.K.A kills a level-4 Giant in about 8 s, Knight needs about 24 s
    a = advise.advise(state(9.0, ["Knight", "Archers", "Mini P.E.K.K.A", "Musketeer"], typed("Giant", (415, 420))), KB, SCALE)
    assert a["plan"][0]["card"] == "Mini P.E.K.K.A" and "kills it fastest" in a["plan"][0]["why"]


def test_a_cheap_card_is_enough_when_it_kills_quickly():
    # a lone Bomber dies to Spear Goblins in about 2 s in the stats, so no need for Mini P.E.K.K.A
    s = state(9.0, ["Knight", "Spear Goblins", "Mini P.E.K.K.A", "Musketeer"], typed("Bomber", (415, 420)))
    s["towers"]["your_right"] = 0.5                                              # damaged tower: we do answer
    a = advise.advise(s, KB, SCALE)
    # round 18: the bomb (splash) kills all three Spear Goblins in the duel (trade_eval: 0.9 elixir destroyed for 2); the Knight (3 <= 2 + COST_SLACK)
    # survives it. Mini P.E.K.K.A stays out (R13 cap).
    assert a["plan"][0]["card"] == "Knight"


def test_the_stats_never_choose_a_card_that_cannot_hit_the_target():
    a = advise.advise(state(9.0, ["Knight", "Mini P.E.K.K.A", "Archers", "Musketeer"], typed("Minions", (415, 420))), KB, SCALE)
    assert a["plan"][0]["card"] in ("Archers", "Musketeer")                      # Knight and Mini P.E.K.K.A cannot target air


def test_without_the_dataset_the_advisor_falls_back_to_its_lists(monkeypatch):
    monkeypatch.setattr(advise, "_STATS", None)
    a = advise.advise(state(9.0, ["Knight", "Archers", "Mini P.E.K.K.A", "Musketeer"], typed("Giant", (415, 420))), KB, SCALE)
    assert a["action"] == "play" and a["plan"][0]["card"] in ("Knight", "Mini P.E.K.K.A")
