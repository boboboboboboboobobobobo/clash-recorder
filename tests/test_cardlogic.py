"""cardlogic.py (round 6): the role-based engine that lets advise.py play ANY card. Profiles from the data files, defence against groups, spells, offence,
buildings, champions, dead slot, deck model, the 2026 tower damage values, and a full-matrix smoke test over every card of the knowledge files."""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
import advise  # noqa: E402
import cardlogic as cl  # noqa: E402
from clash_recorder import tiles  # noqa: E402
from test_advise_rules import KB, LEFT_X, RIGHT_X, SCALE, state, typed  # noqa: E402

RIVER = advise.RIVER_Y


def run(s, mem=None):
    return advise.advise(s, KB, SCALE, mem if mem is not None else {})


def check_plan(a, elixir, names=None):
    """The invariants every play must keep: affordable in total, a stated reason, and a legal target (our half, off our towers) for units / buildings."""
    if a["action"] != "play":
        return
    total = 0.0
    for p in a["plan"]:
        total += p["cost"]
        assert p["why"], p
        pr = cl.profile(p["card"], KB)
        assert p["cost"] <= elixir + 1e-9, p
        if pr.kind != "spell" and not pr.anywhere and p["card"] not in advise.SPELLS:
            col, row = tiles.ref_to_tile(*p["to_ref"])
            assert tiles.deploy_zone_ok(col, row), (p["card"], p["to_ref"], col, row)
            if p["card"] not in cl.LEGACY_CARDS:           # the original twelve keep their old tiles (Archers at the tower line, y 535)
                assert not cl._in_footprint(col, row), (p["card"], "on our own tower", col, row)
    assert total <= elixir + 1e-9, (total, elixir)


def grp(units, value=None, tank=None):
    return cl.analyse_group(units, value, tank, 0, KB)


def avail_of(*names):
    return {n: {"cost": cl.cost_of(n, KB), "name": n} for n in names}


def top(hand, units, lane="right", value=None):
    g = grp(units, value)
    return cl.rank_defenders(avail_of(*hand), g, lane, None, KB)


def U(kind, x, y, hp=1.0):
    return {"team": "enemy", "x": x, "y": y, "hp": hp, "type": kind}


# ---- profiles --------------------------------------------------------------------------------------------------------------------------
def test_witch_is_a_splash_ranged_support_that_hits_air_and_ground():
    p = cl.profile("Witch", KB)
    assert p.kind == "troop" and p.cost == 5 and p.hits_air and p.hits_ground and "splash" in p.roles and "ranged_dps" in p.roles
    assert p.source == "knowledge" and p.range == pytest.approx(5.5)


def test_hog_rider_is_a_fast_building_targeting_win_condition_and_cannot_defend():
    p = cl.profile("Hog Rider", KB)
    assert p.is_wincon and p.fast and p.buildings_only and not p.can_defend and p.role == "win_condition"


def test_zap_is_a_small_area_spell_with_the_2026_tower_damage():
    p = cl.profile("Zap", KB)
    assert p.kind == "spell" and p.role == "spell_small" and p.radius == pytest.approx(2.5) and p.tower_dmg == 48
    assert "Skeletons" in p.kills and p.hits_air


def test_cannon_is_a_ground_only_defensive_building():
    p = cl.profile("Cannon", KB)
    assert p.kind == "building" and p.building_kind == "defensive" and p.hits_ground and not p.hits_air


def test_baby_dragon_is_a_flying_splash_unit():
    p = cl.profile("Baby Dragon", KB)
    assert p.flying and p.hits_air and p.role == "air_splash" and "splash" in p.roles


def test_poison_tornado_and_champion_profiles():
    assert cl.profile("Poison", KB).role == "spell_area" and cl.profile("Poison", KB).tower_dmg == 168
    assert cl.profile("Tornado", KB).role == "spell_util" and cl.profile("Tornado", KB).radius == pytest.approx(5.5)
    aq = cl.profile("Archer Queen", KB)
    assert aq.kind == "champion" and aq.ability and aq.ability["name"] == "Cloaking Cape"
    assert cl.champion_ability(aq)["needs_executor_action"] is True


def test_an_unknown_card_is_a_generic_troop_with_an_assumed_cost():
    p = cl.profile("Zzz Unknown Card", {"cards": {}})
    assert p.source == "generic" and p.kind == "troop" and p.cost == cl.DEFAULT_COST and p.cost_source == "assumed" and p.can_defend


def test_the_observed_cost_in_cards_json_wins_over_the_data():
    kb = {"cards": {"Witch": {"cost": 6}}}
    assert cl.cost_of("Witch", kb) == 6
    assert cl.cost_of("Witch") == 5
    assert cl.cost_of("Log") == 2                              # alias of "The Log"


def test_every_knowledge_card_has_a_profile_without_a_crash():
    names = cl.all_card_names()
    assert len(names) >= 120
    for n in names:
        p = cl.profile(n, KB)
        assert p.cost >= 0 and p.kind in ("troop", "champion", "spell", "building") and p.role
    cov = cl.coverage()
    assert cov["total"] == len(names) and len(cov["explicit"]) > 60 and len(cov["generic"]) > 10


# ---- tower damage (2026 values) ----------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("name,dmg", [("Arrows", 75), ("Fireball", 159), ("Zap", 48), ("The Log", 35), ("Poison", 168), ("Rocket", 342), ("Lightning", 265),
                                      ("Freeze", 37)])
def test_tower_damage_values_come_from_the_2026_data_with_a_source(name, dmg):
    d, src = cl.tower_damage_info(name)
    assert d == dmg and "spells_buildings.json" in src and name in src
    assert advise.tower_spell_damage(name) == dmg


def test_spells_without_a_tower_value_have_none():
    assert cl.tower_damage_info("Tornado") is None and cl.tower_damage_info("Knight") is None and cl.tower_damage_info("Clone") is None


def test_override_finishes_a_tower_with_zap_poison_or_rocket_and_prints_the_source():
    for hand, card in ((["Zap", "Knight", "Cannon", "Wizard"], "Zap"), (["Poison", "Knight", "Cannon", "Wizard"], "Poison"), (["Rocket", "Knight", "Cannon", "Wizard"], "Rocket")):
        a = run(state(9.0, hand, towers={"enemy_left": 0.01, "enemy_right": 1.0}, towers_abs={"enemy_left": 20}))
        assert a["card"] == card and a["rule"] == "tower_finish_override" and a["lane"] == "left"
        assert "spells_buildings.json" in a["why"] and f"{card}" in a["why"]


def test_override_uses_the_strong_spell_when_the_cheap_one_cannot_finish():
    # 120 hp left: Arrows (75 + margin x1.5 = 112) cannot, Fireball (159) can: the Fireball goes even though Arrows are cheaper
    a = run(state(8.0, ["Arrows", "Fireball", "Knight", "Archers"], towers={"enemy_left": 0.2, "enemy_right": 1.0}, towers_abs={"enemy_left": 120}))
    assert a["card"] == "Fireball" and a["rule"] == "tower_finish_override"
    b = run(state(8.0, ["Arrows", "Fireball", "Knight", "Archers"], towers={"enemy_left": 0.2, "enemy_right": 1.0}, towers_abs={"enemy_left": 60}))
    assert b["card"] == "Arrows"                                # 60 hp: the cheaper spell is enough


# ---- defence: the right card against a group ----------------------------------------------------------------------------------------------
def test_cannon_pulls_a_hog_rider_and_stands_in_line_near_the_tower():
    r = top(["Witch", "Cannon", "Wizard", "Knight"], [U("Hog Rider", RIGHT_X, 420)])
    assert r[0].card == "Cannon"
    assert r[0].kind == "pull" and r[0].col in (13.0, 14.0, 11.0, 10.0) or r[0].row >= 17


def test_a_defensive_building_is_the_answer_to_a_giant_at_the_4_3_tile():
    r = top(["Witch", "Cannon", "Wizard", "Baby Dragon"], [U("Giant", RIGHT_X, 420)])
    assert r[0].card == "Cannon" and (r[0].col, r[0].row) == (10.0, 20.0)


def test_only_cards_that_hit_air_answer_minions():
    r = top(["Cannon", "Knight", "Wizard", "Baby Dragon", "Archers"], [U("Minions", LEFT_X, 420), U("Minions", LEFT_X + 20, 425), U("Minions", LEFT_X - 20, 430)],
            lane="left", value=3.0)
    names = [c.card for c in r]
    assert "Cannon" not in names and "Knight" not in names and names[0] in ("Wizard", "Archers")


def test_balloon_is_answered_by_an_anti_air_building_or_ranged_card_not_a_cannon():
    r = top(["Cannon", "Tesla", "Knight", "Musketeer"], [U("Balloon", RIGHT_X, 430)])
    names = [c.card for c in r]
    assert names[0] in ("Tesla", "Musketeer") and "Cannon" not in names and "Knight" not in names


def test_splash_cards_answer_a_swarm_and_win_cards_are_not_defenders():
    r = top(["Hog Rider", "Baby Dragon", "Wizard", "Golem"], [U("Skeleton Army", LEFT_X, 430)] * 6, lane="left", value=3.0)
    names = [c.card for c in r]
    assert "Hog Rider" not in names and "Golem" not in names
    assert names[0] in ("Baby Dragon", "Wizard")


def test_a_five_elixir_card_is_not_thrown_at_a_one_elixir_group():
    r = top(["Witch", "Wizard", "Knight"], [U("Skeletons", LEFT_X, 430)] * 3, lane="left", value=1.0)
    assert all(c.card not in ("Witch", "Wizard") for c in r)


# ---- advise(): the named hands against several enemy groups -------------------------------------------------------------------------------
HANDS = {
    "witch": ["Witch", "Knight", "Archers", "Zap"],
    "wizard": ["Wizard", "Knight", "Arrows", "Cannon"],
    "hog": ["Hog Rider", "Cannon", "Zap", "Baby Dragon"],
    "dragon": ["Baby Dragon", "Tornado", "Poison", "Cannon"],
}
GROUPS = {
    "skeletons": lambda: typed("Skeletons", (LEFT_X, 430), (LEFT_X + 20, 435), (LEFT_X - 20, 440)),
    "giant": lambda: typed("Giant", (RIGHT_X, 400)),
    "hog": lambda: typed("Hog Rider", (RIGHT_X, 420)),
    "minions": lambda: typed("Minions", (LEFT_X, 420), (LEFT_X + 20, 425), (LEFT_X - 20, 430)),
    "witch": lambda: typed("Witch", (LEFT_X, 500)) + typed("Skeletons", (LEFT_X + 15, 505), (LEFT_X - 15, 510)),
    "untyped": lambda: [{"team": "enemy", "x": RIGHT_X, "y": 480, "hp": 1.0}, {"team": "enemy", "x": RIGHT_X + 15, "y": 490, "hp": 1.0}],
}


@pytest.mark.parametrize("hand", sorted(HANDS))
@pytest.mark.parametrize("group", sorted(GROUPS))
@pytest.mark.parametrize("elixir", [3.0, 6.0, 9.5])
def test_named_hands_never_crash_and_every_play_is_legal(hand, group, elixir):
    s = state(elixir, HANDS[hand], GROUPS[group](), towers={"enemy_left": 1, "enemy_right": 1, "your_left": 0.6, "your_right": 0.6})
    a = run(s)
    check_plan(a, elixir)
    assert a["action"] in ("play", "hold")


def test_hog_hand_answers_a_hog_with_the_cannon_in_the_hogs_lane():
    a = run(state(8.0, HANDS["hog"], GROUPS["hog"]()))
    assert a["card"] == "Cannon" and a["lane"] == "right" and "Hog Rider" in a["why"]


def test_hog_hand_does_not_cannon_minions_but_zaps_or_answers_with_air_capable_cards():
    a = run(state(8.0, HANDS["hog"], GROUPS["minions"]()))
    assert a["card"] in ("Zap", "Baby Dragon") and a["lane"] == "left"


def test_dragon_hand_answers_a_witch_group_with_poison_or_the_dragon():
    a = run(state(9.0, HANDS["dragon"], GROUPS["witch"]()))
    assert a["card"] in ("Poison", "Baby Dragon") and a["lane"] == "left"


def test_witch_hand_answers_skeletons_without_overspending_five_elixir():
    a = run(state(9.0, HANDS["witch"], GROUPS["skeletons"](), towers={"enemy_left": 1, "enemy_right": 1, "your_left": 0.4, "your_right": 0.9}))
    assert a["action"] == "play" and a["card"] != "Witch"
    assert a["cost"] <= 3


def test_giant_gets_the_cannon_of_a_wizard_hand():
    # the Knight (a listed soft counter, old rules) would also do: without it the Cannon is the clear data answer (hard counter, 4-3 pull)
    a = run(state(9.0, ["Wizard", "Arrows", "Cannon", "Archers"], GROUPS["giant"]()))
    assert a["card"] == "Cannon" and (a["to_ref"][0] == round(tiles.tile_to_ref(10, 20)[0]) or a.get("rule") == "r19_building")   # round 19 tile judge


def test_the_old_twelve_cards_still_answer_with_the_old_rules():
    """No foreign card in hand: the old advisor decides (the cardlogic merge never runs)."""
    a = run(state(8.0, ["Mini P.E.K.K.A", "Knight", "Archers", "Arrows"], typed("Giant", (RIGHT_X, 420))))
    assert a["card"] == "Mini P.E.K.K.A" and a.get("rule") not in ("cardlogic_defence", "cardlogic_offence")


# ---- spells -------------------------------------------------------------------------------------------------------------------------------
def test_zap_kills_a_skeleton_army_clump_and_arrows_style_values_are_checked():
    units = [U("Skeleton Army", LEFT_X + dx, 430 + dy) for dx, dy in ((0, 0), (10, 4), (-10, 5), (6, -6), (-6, -5), (4, 8), (-4, 9), (8, 2), (-8, -2), (2, -9), (-2, 6), (0, 4))]
    a = run(state(6.0, ["Zap", "Knight", "Cannon", "Wizard"], units))
    assert a["card"] == "Zap" and a["rule"] == "cardlogic_defence_spell" and "kills table" in a["why"]


def test_zap_is_not_wasted_on_one_cheap_unit_and_arrows_value_rule_still_holds():
    a = run(state(6.0, ["Zap", "Cannon", "Wizard", "Tesla"], typed("Skeletons", (LEFT_X, 430), (LEFT_X + 20, 435), (LEFT_X - 20, 440)),
                  towers={"enemy_left": 1, "enemy_right": 1, "your_left": 0.9, "your_right": 0.9}))
    assert a["action"] == "hold" or a["card"] != "Zap"


def test_log_hits_ground_only_so_it_ignores_minions():
    pl = cl.plan_spell("The Log", [U("Minions", LEFT_X, 420), U("Minions", LEFT_X + 10, 425), U("Minions", LEFT_X - 10, 430)], 0.0, None, KB)
    assert pl is None
    pl2 = cl.plan_spell("The Log", [U("Goblins", LEFT_X, 420), U("Goblins", LEFT_X + 10, 425), U("Goblins", LEFT_X - 10, 430)], 0.0, None, KB)
    assert pl2 is not None and pl2["n"] == 3


def test_poison_on_a_witch_wizard_archer_group_and_lightning_on_three_expensive_units():
    group = typed("Witch", (LEFT_X, 460)) + typed("Wizard", (LEFT_X + 15, 470)) + typed("Archers", (LEFT_X - 15, 465))
    a = run(state(7.0, ["Poison", "Cannon", "Knight", "Zap"], group))
    assert a["card"] == "Poison" and "Poison" in a["why"]
    b = run(state(8.0, ["Lightning", "Knight", "Archers", "Cannon"], typed("Witch", (LEFT_X, 430)) + typed("Wizard", (LEFT_X + 15, 440)) + typed("Musketeer", (LEFT_X - 15, 445))))
    assert b["card"] == "Lightning" and b["rule"] == "cardlogic_defence_spell"


def test_rocket_needs_a_big_group_not_a_single_unit():
    a = run(state(8.0, ["Rocket", "Knight", "Archers", "Cannon"], typed("Wizard", (LEFT_X, 430))))
    assert a["action"] == "hold" or a["card"] != "Rocket"


def test_tornado_needs_a_follow_up_spell_and_a_ranged_unit():
    group = typed("Witch", (LEFT_X, 460)) + typed("Wizard", (LEFT_X + 180, 470))      # 8 tiles apart: no single Poison circle holds both, Tornado's radius does
    with_poison = cl.defence_spell(avail_of("Tornado", "Poison"), group, 0.0, None, KB, advise.MY_TOWER_Y, g=grp(group), hand=["Tornado", "Poison"])
    assert with_poison is not None and with_poison["card"] == "Tornado" and "Poison" in with_poison["why"]
    close = typed("Witch", (LEFT_X, 460)) + typed("Wizard", (LEFT_X + 40, 470))
    direct = cl.defence_spell(avail_of("Tornado", "Poison"), close, 0.0, None, KB, advise.MY_TOWER_Y, g=grp(close), hand=["Tornado", "Poison"])
    assert direct["card"] == "Poison"                                                # a direct spell beats the set-up
    assert cl.defence_spell(avail_of("Tornado"), group, 0.0, None, KB, advise.MY_TOWER_Y, g=grp(group), hand=["Tornado"]) is None


def test_zap_resets_a_hog_only_close_to_the_tower():
    far = cl.defence_spell(avail_of("Zap"), [U("Hog Rider", RIGHT_X, 420)], 0.0, None, KB, advise.MY_TOWER_Y, g=grp([U("Hog Rider", RIGHT_X, 420)]), hand=["Zap"])
    near = cl.defence_spell(avail_of("Zap"), [U("Hog Rider", RIGHT_X, 500)], 0.0, None, KB, advise.MY_TOWER_Y, g=grp([U("Hog Rider", RIGHT_X, 500)]), hand=["Zap"])
    assert far is None and near is not None and "resets" in near["why"]


def test_freeze_defence_needs_a_big_group_at_the_tower():
    big = [U("Golem", RIGHT_X, 520), U("Witch", RIGHT_X + 10, 530), U("Wizard", RIGHT_X - 10, 535)]
    r = cl.defence_spell(avail_of("Freeze"), big, 0.0, None, KB, advise.MY_TOWER_Y, g=grp(big), hand=["Freeze"])
    assert r is not None and r["card"] == "Freeze"
    small = [U("Knight", RIGHT_X, 520)]
    assert cl.defence_spell(avail_of("Freeze"), small, 0.0, None, KB, advise.MY_TOWER_Y, g=grp(small), hand=["Freeze"]) is None


# ---- offence ------------------------------------------------------------------------------------------------------------------------------
OPP_SPENT_LEFT = {"elixir_high": 8, "last_deploy_t": 98.0, "last_deploy_x": LEFT_X, "last_deploy_cost": 5, "last_deploy_types": ["Golem"]}


def test_hog_rider_punishes_a_big_spend_in_the_opposite_lane():
    a = run(state(7.0, ["Hog Rider", "Wizard", "Zap", "Cannon"], opponent=OPP_SPENT_LEFT))
    assert a["card"] == "Hog Rider" and a["lane"] == "right" and a["rule"] == "cardlogic_offence" and "punish" in a["why"]
    col, row = tiles.ref_to_tile(*a["to_ref"])
    assert (round(col), round(row)) == (14, 17)


def test_hog_rider_waits_at_six_elixir_with_nothing_to_punish_and_goes_at_the_cap():
    assert run(state(6.0, ["Hog Rider", "Wizard", "Zap", "Cannon"], t=100.0))["action"] == "hold"
    a = run(state(9.6, ["Hog Rider", "Wizard", "Zap", "Cannon"], t=100.0))
    assert a["card"] == "Hog Rider" and "cap" in a["why"]


def test_no_win_condition_in_the_first_45_seconds_below_the_cap():
    assert run(state(8.0, ["Hog Rider", "Wizard", "Zap", "Cannon"], t=20.0))["action"] == "hold"


def test_a_win_condition_avoids_a_lane_with_an_enemy_building():
    s = state(9.6, ["Hog Rider", "Wizard", "Zap", "Knight"], typed("Cannon", (RIGHT_X, 200)), towers={"enemy_left": 0.9, "enemy_right": 0.5})
    a = run(s)
    hog = [p for p in a["plan"] if p["card"] == "Hog Rider"]      # 2026-12-06: an escort (Knight) may lead it; the lane choice is what is tested
    assert hog and hog[0]["lane"] == "left" and a["lane"] == "left"


def test_golem_needs_a_high_elixir_estimate_and_goes_in_the_back():
    assert run(state(7.0, ["Golem", "Wizard", "Zap", "Cannon"], t=100.0))["action"] == "hold"
    a = run(state(9.6, ["Golem", "Wizard", "Zap", "Cannon"], t=100.0))
    assert a["card"] == "Golem" and a["rule"] == "cardlogic_offence"
    col, row = tiles.ref_to_tile(*a["to_ref"])
    assert row >= 26                                           # behind the princess tower


def test_golem_waits_while_an_enemy_tank_was_in_our_half():
    mem = {}
    run(state(5.0, ["Knight", "Wizard", "Zap", "Cannon"], typed("Giant", (RIGHT_X, RIVER + 30)), t=95.0), mem)
    a = run(state(9.8, ["Golem", "Wizard", "Zap", "Cannon"], t=100.0), mem)
    assert a["action"] == "hold" or a["card"] != "Golem"


def test_support_goes_behind_a_golem_once_it_has_crossed_the_river_using_synergies():
    mem = {}
    a = run(state(9.8, ["Golem", "Witch", "Baby Dragon", "Zap"], t=100.0), mem)
    assert a["card"] == "Golem" and mem["tank"]["card"] == "Golem"
    lane = a["lane"]
    gx = advise.LANE_X[lane]
    friendly = [{"team": "friendly", "x": gx, "y": RIVER - 10, "hp": 1.0, "type": "Golem"}]
    s2 = state(6.0, ["Witch", "Baby Dragon", "Zap", "Knight"], t=106.0, friendly_units=friendly)
    b = run(s2, mem)
    assert b["action"] == "play" and b["card"] in ("Witch", "Baby Dragon", "Knight") and b["lane"] == lane
    check_plan(b, 6.0)


def test_rage_goes_on_our_push_and_freeze_on_their_defenders_at_their_tower():
    pushers = [{"team": "friendly", "x": LEFT_X, "y": 330, "hp": 1.0, "type": "Golem"}, {"team": "friendly", "x": LEFT_X + 12, "y": 340, "hp": 1.0, "type": "Witch"}]
    a = run(state(5.0, ["Rage", "Knight", "Cannon", "Zap"], t=100.0, friendly_units=pushers))
    assert a["card"] == "Rage" and a["rule"] == "cardlogic_offence" and "Rage" in a["why"]
    near = [{"team": "friendly", "x": LEFT_X, "y": 230, "hp": 1.0, "type": "Golem"}]
    defenders = typed("Musketeer", (LEFT_X, 190), (LEFT_X + 15, 200))
    b = run(state(6.0, ["Freeze", "Knight", "Cannon", "Zap"], defenders, t=100.0, friendly_units=near))
    assert b["card"] == "Freeze" and b["lane"] == "left"


def test_graveyard_goes_on_the_tower_behind_our_tank_and_goblin_barrel_needs_a_safe_moment():
    tank = [{"team": "friendly", "x": RIGHT_X, "y": 230, "hp": 1.0, "type": "Golem"}]
    a = run(state(7.0, ["Graveyard", "Knight", "Cannon", "Zap"], t=100.0, friendly_units=tank))
    assert a["card"] == "Graveyard" and a["to_ref"] == list(map(round, advise.ENEMY_TOWER_XY["right"]))
    b = run(state(5.0, ["Goblin Barrel", "Knight", "Cannon", "Zap"], t=100.0, opponent={"elixir_high": 8, "cycle": {"verdict": "risky"}}))
    assert b["action"] == "hold" or b["card"] != "Goblin Barrel"
    c = run(state(9.7, ["Goblin Barrel", "Knight", "Cannon", "Tesla"], t=130.0, towers={"enemy_left": 0.5, "enemy_right": 0.9}))
    assert c["card"] in ("Goblin Barrel", "Knight") and c["action"] == "play"


def test_damaging_spell_is_cast_on_a_clump_on_their_side_when_the_trade_wins():
    clump = typed("Musketeer", (LEFT_X, 250), (LEFT_X + 25, 255)) + typed("Wizard", (LEFT_X + 12, 262))
    a = run(state(9.0, ["Poison", "Knight", "Cannon", "Tesla"], clump, t=100.0))
    assert a["card"] == "Poison" and a["lane"] == "left"
    assert a["to_ref"][1] < RIVER                              # on their half


# ---- buildings -----------------------------------------------------------------------------------------------------------------------------
def test_elixir_collector_only_when_safe_and_ahead():
    ahead = {"elixir_high": 2, "elixir_est": 1.0, "deploys_seen": 3}
    a = run(state(9.5, ["Elixir Collector", "Zap", "Tesla", "Cannon"], t=60.0, opponent=ahead))
    assert a["card"] == "Elixir Collector" and "behind the king" in a["why"]
    assert run(state(9.5, ["Elixir Collector", "Zap", "Tesla", "Cannon"], t=60.0, opponent={"elixir_high": 9}))["action"] == "hold"
    assert run(state(9.5, ["Elixir Collector", "Zap", "Tesla", "Cannon"], t=160.0, opponent=ahead))["action"] == "hold"


def test_siege_and_spawner_buildings_need_a_safe_board_and_spare_elixir():
    a = run(state(9.0, ["X-Bow", "Zap", "Knight", "Cannon"], t=100.0))
    assert a["card"] == "X-Bow" and a["rule"] == "cardlogic_offence"
    assert run(state(5.0, ["X-Bow", "Zap", "Knight", "Cannon"], t=100.0))["action"] == "hold"
    b = run(state(9.0, ["Goblin Hut", "Zap", "Knight", "Tesla"], t=100.0, opponent={"elixir_high": 2, "elixir_est": 1.0, "deploys_seen": 3}))
    assert b["action"] == "play"


def test_a_pull_building_never_lands_on_our_tower_or_their_side():
    for card in ("Cannon", "Tesla", "Inferno Tower", "Bomb Tower", "Tombstone", "Furnace", "Goblin Cage"):
        for enemy in ("Hog Rider", "Giant", "Golem", "Battle Ram", "Balloon"):
            a = run(state(10.0, [card, "Zap", "Knight", "Archers"], typed(enemy, (RIGHT_X, 410))))
            check_plan(a, 10.0)


# ---- champions ---------------------------------------------------------------------------------------------------------------------------
def test_a_champion_is_deployed_with_its_ability_noted_for_the_executor():
    a = run(state(8.0, ["Archer Queen", "Knight", "Zap", "Cannon"], t=100.0))
    assert a["card"] == "Archer Queen" and a["ability"]["name"] == "Cloaking Cape" and a["ability"]["needs_executor_action"]
    b = run(state(9.0, ["Skeleton King", "Knight", "Zap", "Cannon"], typed("Giant", (LEFT_X, 420))))
    assert b["action"] == "play"
    check_plan(b, 9.0)


# ---- dead slot (R7) -----------------------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("card", ["Witch", "Wizard", "Hog Rider", "Cannon", "Baby Dragon", "Poison", "Zap", "Tesla", "Archer Queen", "Elixir Collector", "Zzz Unknown Card"])
def test_a_card_unplayed_45_seconds_is_played_with_a_reason(card):
    mem = {}
    hand = [card, card, card, card]
    run(state(9.5, hand, t=50.0), mem)
    early = run(state(9.5, hand, t=70.0), mem)
    a = run(state(9.9, hand, t=100.0), mem)
    assert a["action"] == "play" and a["card"] == card, (card, a)
    check_plan(a, 9.9)
    assert early["action"] == "hold" or "dead slot" not in early["why"] or card in ("Hog Rider",)     # a win condition may go earlier at the cap


def test_dead_slot_spell_chips_the_weaker_tower_when_nothing_else_is_there():
    mem = {}
    run(state(9.5, ["Poison"] * 4, t=50.0, towers={"enemy_left": 0.9, "enemy_right": 0.4}), mem)
    a = run(state(9.9, ["Poison"] * 4, t=100.0, towers={"enemy_left": 0.9, "enemy_right": 0.4}), mem)
    assert a["card"] == "Poison" and a["lane"] == "right"


def test_unknown_card_is_played_generically_behind_the_tower():
    mem = {}
    kb = KB
    run(state(9.5, ["Zzz Unknown Card"] * 4, t=50.0), mem)
    a = advise.advise(state(9.9, ["Zzz Unknown Card"] * 4, t=100.0), kb, SCALE, mem)
    assert a["action"] == "play" and "no data" in a["why"]
    col, row = tiles.ref_to_tile(*a["to_ref"])
    assert row >= 26


def test_unknown_card_defends_a_threat_with_the_generic_role():
    a = run(state(6.0, ["Zzz Unknown Card", "Cannon", "Zap", "Tesla"], typed("Knight", (LEFT_X, 470))))
    check_plan(a, 6.0)
    assert a["action"] in ("play", "hold")


# ---- deck model ---------------------------------------------------------------------------------------------------------------------------
def test_deck_model_is_the_cards_seen_when_the_state_has_no_deck():
    dm = cl.DeckModel(None, KB)
    dm.update(["Hog Rider", "Zap", "Cannon", "Witch"]).update(["Hog Rider", "Baby Dragon", "Poison", "Tesla"])
    assert len(dm.names) == 7 and not dm.complete
    assert dm.wincons() == ["Hog Rider"] and dm.air_answers() >= 3 and set(dm.spells()) == {"Zap", "Poison"}
    dm.update(["Knight", "Wizard", "Archers"])
    assert dm.complete and len(dm.names) == 8 and dm.names[-1] == "Knight"


def test_deck_model_prefers_a_given_deck_and_lives_in_the_advisor_memory():
    deck = ["Golem", "Witch", "Baby Dragon", "Zap", "Poison", "Cannon", "Wizard", "Knight"]
    mem = {}
    s = state(5.0, ["Golem", "Witch", "Zap", "Cannon"], deck=deck)
    run(s, mem)
    assert mem["cl_deck"].names == deck and mem["cl_deck"].describe()
    mem2 = {}
    run(state(5.0, ["Golem", "Witch", "Zap", "Cannon"]), mem2)
    assert set(mem2["cl_deck"].names) == {"Golem", "Witch", "Zap", "Cannon"}


def test_the_cycle_helper_costs_an_arbitrary_deck_from_the_data():
    deck = ["Golem", "Witch", "Baby Dragon", "Zap", "Poison", "Cannon", "Wizard", "Hog Rider"]
    mem = {}
    run(state(5.0, deck[:4]), mem)
    run(state(5.0, deck[4:]), mem)
    assert mem.get("our_cycle") is not None and mem["our_cycle"].costs["Golem"] == 8


# ---- full matrix: every card of the knowledge files as a hand card in 11 situations -------------------------------------------------------------
def _matrix_situations():
    sk = typed("Skeletons", (LEFT_X, 420), (LEFT_X + 20, 425), (LEFT_X - 20, 430))
    return {
        "idle_low": lambda c: state(4.0, [c] * 4, t=60.0),
        "idle_mid": lambda c: state(6.5, [c] * 4, t=60.0),
        "idle_cap": lambda c: state(9.7, [c] * 4, t=130.0),
        "skeletons": lambda c: state(8.0, [c] * 4, sk, towers={"enemy_left": 1, "enemy_right": 1, "your_left": 0.5, "your_right": 0.9}),
        "giant": lambda c: state(8.0, [c] * 4, typed("Giant", (RIGHT_X, 400)) + typed("Archers", (RIGHT_X + 10, 380))),
        "hog": lambda c: state(8.0, [c] * 4, typed("Hog Rider", (RIGHT_X, 420))),
        "minions": lambda c: state(8.0, [c] * 4, typed("Minions", (LEFT_X, 420), (LEFT_X + 20, 425), (LEFT_X - 20, 430))),
        "witch_group": lambda c: state(9.0, [c] * 4, typed("Witch", (LEFT_X, 500)) + typed("Skeletons", (LEFT_X + 15, 505), (LEFT_X - 15, 510))),
        "untyped": lambda c: state(7.0, [c] * 4, [{"team": "enemy", "x": RIGHT_X, "y": 480, "hp": 1.0}, {"team": "enemy", "x": RIGHT_X + 20, "y": 490, "hp": 1.0}]),
        "their_clump": lambda c: state(9.0, [c] * 4, typed("Musketeer", (LEFT_X, 250), (LEFT_X + 30, 255)) + typed("Archers", (LEFT_X + 15, 262)),
                                       friendly_units=[{"team": "friendly", "x": LEFT_X, "y": 420, "hp": 1.0, "type": "Giant"}]),
    }


UTILITY_NO_PLAY_OK = {"Clone", "Mirror"}          # copy cards: nothing to copy without a target; every other card plays somewhere (utility spells after 90 s dead)


def test_full_matrix_every_card_in_eleven_situations_never_crashes_or_misplays():
    names = cl.all_card_names()
    sits = _matrix_situations()
    played: dict = {}
    for c in names:
        for sn, f in sits.items():
            s = f(c)
            a = run(s)
            assert a["action"] in ("play", "hold", "wait"), (c, sn, a)
            check_plan(a, s["elixir"])
            if a["action"] == "play":
                played.setdefault(c, []).append(sn)
        mem = {}
        run(state(9.9, [c] * 4, t=50.0), mem)
        a = run(state(9.9, [c] * 4, t=100.0), mem)
        check_plan(a, 9.9)
        if a["action"] == "play":
            played.setdefault(c, []).append("dead_slot")
        a2 = run(state(9.9, [c] * 4, t=150.0), mem)                 # 100 s in hand: even utility spells are cycled
        check_plan(a2, 9.9)
        if a2["action"] == "play":
            played.setdefault(c, []).append("dead_slot_90")
    silent = sorted(c for c in names if c not in played and c not in UTILITY_NO_PLAY_OK)
    assert not silent, f"cards that never produced a play: {silent}"
    # the cards that are sensible in some situation must play in at least one
    for c in ("Witch", "Wizard", "Hog Rider", "Zap", "Cannon", "Baby Dragon", "Poison", "Golem", "Balloon", "Miner", "Tesla", "Rocket", "Lightning", "Archer Queen"):
        assert c in played, c


def test_matrix_with_a_mixed_hand_of_old_and_new_cards():
    names = ["Witch", "Hog Rider", "Zap", "Cannon", "Tornado", "Knight", "Giant", "Arrows"]
    sits = _matrix_situations()
    for i in range(0, len(names)):
        hand = [names[(i + k) % len(names)] for k in range(4)]
        for sn, f in sits.items():
            s = f(hand[0])
            s["hand"] = [{"slot": j, "state": "card", "card": n} for j, n in enumerate(hand)]
            a = run(s)
            check_plan(a, s["elixir"])


# ---- regression: the original twelve cards behave exactly as in the round-5 advisor ---------------------------------------------------------------
def _load_baseline():
    import importlib.util
    spec = importlib.util.spec_from_file_location("advise_round5_baseline", ROOT / "advise_round5_baseline.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_a_hand_of_the_original_cards_plays_exactly_like_the_round_5_advisor():
    import random
    base = _load_baseline()
    rnd = random.Random(61)
    legacy = sorted(cl.LEGACY_CARDS)
    enemy_types = ["Skeletons", "Goblins", "Bomber", "Archers", "Minions", "Tombstone", "Mini P.E.K.K.A", "Giant", None]
    n_diff = n_play = 0
    for i in range(400):
        hand = rnd.sample(legacy, 4)
        els = round(rnd.uniform(1, 10), 1)
        units = []
        for _ in range(rnd.choice([0, 0, 1, 2, 3, 5])):
            x = rnd.choice([LEFT_X, RIGHT_X]) + rnd.randint(-25, 25)
            u = {"team": "enemy", "x": x, "y": rnd.randint(250, 520), "hp": rnd.choice([1.0, 1.0, 0.6])}
            t = rnd.choice(enemy_types)
            if t:
                u["type"] = t
            units.append(u)
        s = state(els, hand, units, t=rnd.choice([20.0, 60.0, 100.0, 150.0, 250.0]),
                  towers={"enemy_left": rnd.choice([1.0, 0.7, 0.4]), "enemy_right": rnd.choice([1.0, 0.7, 0.4]), "your_left": rnd.choice([1.0, 0.6, 0.3]),
                          "your_right": rnd.choice([1.0, 0.6, 0.3])})
        a = advise.advise(s, KB, SCALE, {})
        b = base.advise(s, KB, SCALE, {})
        # 2026-11-27 spell audit: Arrows / Fireball now aim at the units' ground positions (badge + body_dy) with a distance-based flight time, so a
        # spell's target point moved on purpose; the card, the lane and every troop target must still match
        key = lambda d: (d["action"], [(p["card"], p["lane"], None if p["card"] in advise.SPELLS else tuple(p["to_ref"])) for p in d.get("plan", [])])  # noqa: E731
        n_play += a["action"] == "play"
        lanes_ = {}
        for u in units:
            if u["y"] >= advise.THREAT_Y:
                lanes_.setdefault(advise.lane_of(u["x"]), []).append(u)
        lone_untyped = any(len(g) == 1 and not g[0].get("type") for g in lanes_.values())   # round 10: a lone untyped unit is valued at 3, not 1
        lone_untyped = lone_untyped or any(len(g) == 2 and not any(u.get("type") for u in g) for g in lanes_.values())   # round 11: two untyped units (r11_two_cards / late placement)
        # round 17: a typed swarm / multi-unit card is valued as one card per visible type (advise.visible_share_fix), not cost / units per badge, on
        # purpose (tests/test_round17.py): states whose lane value changed are not compared
        swarm_value = False
        if getattr(advise, "R17_VALUE_FIX", False):
            new_v = {ln: advise.group_value(g_, KB["cards"]) for ln, g_ in lanes_.items()}
            advise.R17_VALUE_FIX = False
            try:
                old_v = {ln: advise.group_value(g_, KB["cards"]) for ln, g_ in lanes_.items()}
            finally:
                advise.R17_VALUE_FIX = True
            swarm_value = any(abs(new_v[k] - old_v[k]) > 1e-6 for k in new_v)
        if (key(a) != key(b) and "round 8 late decoy" not in (a.get("why") or "") and not any(u.get("type") in advise.LOCK_TANKS for u in units)
                and not lone_untyped and not swarm_value and a.get("rule") != "round10_cap_spread"
                and not a.get("r24") and not any(p.get("r25") for p in a.get("plan", []))   # rounds 24 / 25: learned matchup swap, meet-the-push drop point
                and not any(p.get("rule") == "r12_late_front" for p in a.get("plan", []))   # round 12: a melee answer to a deep named attacker goes in front of it
                and not str(a.get("rule") or "").startswith("round13")       # round 13: swarm soak / tempo win condition / counter-push / double-elixir pair
                and not any(str(p.get("rule") or "").startswith("r18") or "round 18" in (p.get("why") or "") or p["card"] == "Arrows"
                            for p in a.get("plan", []) + b.get("plan", []))   # round 18: trade / kite tile / per-card Arrows / support (tests/test_round18.py)
                and "so it turns toward the centre" not in (b.get("why") or "")   # round 18: the fixed centre decoy is gone (kite_point; None = too late)
                and not (s["t"] >= advise.DOUBLE_ELIXIR_S and any(p["card"] == "Arrows" for p in b.get("plan", [])))):   # round 13: Arrows kept for >= 4 kills in double elixir
            # round 8 deliberately (a) re-places a decoy for a Mini P.E.K.K.A already deep in the lane, (b) answers a Giant / Hog by lock-on state (tests/test_round8.py)
            n_diff += 1
    assert n_play > 50, "the battery must exercise plays"
    assert n_diff == 0, f"{n_diff} of 400 states differ from the round-5 advisor"


def test_counter_push_sends_the_win_condition_with_a_survivor_in_its_lane():
    survivor = [{"team": "friendly", "x": LEFT_X, "y": RIVER + 20, "hp": 0.8, "type": "Knight"}]
    a = run(state(8.0, ["Hog Rider", "Wizard", "Zap", "Cannon"], t=100.0, friendly_units=survivor))
    assert a["action"] == "play" and a["card"] in ("Hog Rider", "Wizard") and a["lane"] == "left"


def test_the_same_siege_building_is_not_stacked_while_it_stands():
    mem = {}
    s = state(10.0, ["Mortar", "Zap", "Knight", "Cannon"], t=100.0)
    assert run(s, mem)["card"] == "Mortar"
    s2 = state(10.0, ["Mortar", "Zap", "Knight", "Cannon"], t=110.0)
    b = run(s2, mem)
    assert b["action"] == "hold" or b["card"] != "Mortar"


def test_the_non_override_tower_rule_also_prints_its_source():
    near = [{"team": "friendly", "x": 180, "y": 215, "hp": 0.8, "type": "Knight"}]
    a = run(state(6.0, ["Zap", "Fireball", "Cannon", "Archers"], towers={"enemy_left": 0.15, "enemy_right": 1.0}, friendly_units=near))
    assert a["card"] in ("Zap", "Fireball") and "spells_buildings.json" in a["why"]


def test_a_giant_push_of_the_old_rules_still_wins_over_new_cards_in_hand():
    a = run(state(9.6, ["Giant", "Witch", "Cannon", "Zap"], t=100.0))
    assert a["card"] == "Giant" and "Giant" in a["why"] and a.get("rule") != "cardlogic_offence"
