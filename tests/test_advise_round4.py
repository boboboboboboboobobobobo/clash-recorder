"""advise.py round 4: data-driven placements and counter-attack rules, our own cycle (bait, reserve), Valkyrie and the deck swap."""
import itertools
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
import advise  # noqa: E402
from clash_recorder import cycle, tiles  # noqa: E402
import test_counterattacks_data as REF  # noqa: E402
from test_advise_rules import KB, RIGHT_X, LEFT_X, state, typed  # noqa: E402

DECK_NOW = ["Giant", "Mini P.E.K.K.A", "Musketeer", "Knight", "Archers", "Arrows", "Minions", "Spear Goblins"]
DECK_RESEARCHED = ["Giant", "Mini P.E.K.K.A", "Musketeer", "Archers", "Goblin Cage", "Fireball", "Skeletons", "Knight"]


def xy(col, row):
    x, y = tiles.tile_to_ref(col, row)
    return [round(x), round(y)]


# ------------------------------------------------------------------------------------------------ loaders
def test_loaders_read_the_data_files():
    assert len(advise.PLACEMENTS) >= 80 and len(advise.COUNTER_RULES) >= 35
    assert advise._load_json("does_not_exist.json") is None


def test_every_data_rule_still_works_when_the_files_are_missing(monkeypatch):
    monkeypatch.setattr(advise, "PLACEMENTS", [])
    monkeypatch.setattr(advise, "COUNTER_RULES", [])
    a = advise.advise(state(9, ["Mini P.E.K.K.A", "Knight", "Archers", "Arrows"], typed("Giant", (RIGHT_X, 420))), KB, 1.0)
    assert a["action"] == "play" and "tile (" not in a["why"]
    b = advise.advise(state(10, ["Giant", "Archers", "Musketeer", "Knight"]), KB, 1.0)
    assert b["card"] == "Giant"


# ------------------------------------------------------------------------------------------------ placements
def test_defence_tile_per_enemy_type_and_lane():
    a = advise.advise(state(9, ["Mini P.E.K.K.A", "Archers", "Knight", "Arrows"], typed("Giant", (RIGHT_X, 420))), KB, 1.0)
    assert a["card"] == "Mini P.E.K.K.A" and a["to_ref"] == xy(13, 21) and "def_mini_pekka_vs_giant_R" in a["why"]
    b = advise.advise(state(9, ["Mini P.E.K.K.A", "Archers", "Knight", "Arrows"], typed("Giant", (LEFT_X, 420))), KB, 1.0)
    assert b["to_ref"] == xy(4, 21)                                           # the mirror tile in the left lane


def test_cage_vs_giant_is_the_4_3_plant_in_both_lanes():
    for ex, tile in ((RIGHT_X, (10, 20)), (LEFT_X, (7, 20))):
        a = advise.advise(state(9, ["Goblin Cage", "Archers", "Knight", "Arrows"], typed("Giant", (ex, 390))), KB, 1.0)     # at the bridge (round 18: from y 420 it is late)
        assert a["card"] == "Goblin Cage" and a["to_ref"] == xy(*tile)


def test_placement_rule_prefers_higher_confidence_and_the_lane_specific_rule():
    r = advise.placement_rule("Goblin Cage", "Hog Rider", "left")
    assert r["id"] == "pull_hog_cage_inline_L" and r["confidence"] == "medium"
    assert advise.placement_rule("Mini P.E.K.K.A", "Giant", "right")["tile"] == {"col": 13, "row": 21}
    assert advise.placement_rule("Knight", "Giant", "left") is None            # the data has nothing: callers keep their own tile
    assert advise.placement_rule("Goblin Cage", None, "left") is None


def test_avoid_tiles_are_never_used():
    bad = advise.avoided("Goblin Cage", "Hog Rider", *advise.placement_xy({"tile": {"col": 8, "row": 20}}))
    assert bad is not None and bad["kind"] == "avoid"
    x, y, note = advise.place_card("Goblin Cage", "Royal Giant", "left", *advise.placement_xy({"tile": {"col": 3, "row": 20}}))
    assert "avoid" in note and advise.avoided("Goblin Cage", "Royal Giant", x, y) is None
    # and no 'avoid' rule is ever the answer to "where do I put it"
    assert all(advise.placement_rule(c, e, ln) is None or advise.placement_rule(c, e, ln)["kind"] != "avoid"
               for c in ("Goblin Cage", "Skeletons") for e in ("Hog Rider", "Giant", "Royal Giant") for ln in ("left", "right"))


def test_hog_cage_is_in_line_with_the_tower_and_not_in_the_centre():
    a = advise.advise(state(6, ["Goblin Cage", "Knight", "Musketeer", "Arrows"], typed("Hog Rider", (RIGHT_X, 420))), KB, 1.0)
    assert a["to_ref"] == xy(14, 20) and abs(a["to_ref"][0] - advise.CENTER_X) > 80


@pytest.mark.parametrize("seen,tiles_apart", [(["Arrows"], 7.0), (["Fireball"], 5.0), (["Zap", "Arrows"], 7.0), (["Log"], 4.0), (None, 5.0)])
def test_stagger_follows_the_spells_they_have_shown(seen, tiles_apart):
    opp = {"deck": {"seen": seen}} if seen is not None else {"elixir_high": 8}
    assert advise.stagger_tiles(opp) == tiles_apart


def test_no_spell_among_four_seen_cards_keeps_the_old_small_offset():
    assert advise.stagger_tiles({"deck": {"seen": ["Giant", "Knight", "Archers", "Goblins"]}}) == pytest.approx(advise.STAGGER_PX / tiles.TILE_W)


def test_support_goes_a_spell_radius_away_from_the_answer():
    opp = {"elixir_high": 8, "deck": {"seen": ["Fireball", "Giant"], "last_plays": []}}
    a = advise.advise(state(10, ["Mini P.E.K.K.A", "Archers", "Musketeer", "Knight"],
                            typed("Giant", (RIGHT_X, 420)), opponent=opp), KB, 1.0)
    assert len(a["plan"]) == 2
    d = abs(a["plan"][0]["to_ref"][0] - a["plan"][1]["to_ref"][0]) / tiles.TILE_W
    assert d >= 4.9                                           # Fireball radius 2.5: two troops closer than 5 tiles die together


def test_staggered_x_stays_on_the_field():
    for lane in ("left", "right"):
        for ax in (100, 200, 300, 400, 480):
            for t in (4.0, 5.0, 7.0):
                x = advise.staggered_x(ax, lane, t)
                assert tiles.FIELD_LEFT_X <= x <= tiles.FIELD_RIGHT_X
                assert abs(x - ax) >= min(t * tiles.TILE_W, 0.9 * (tiles.FIELD_RIGHT_X - tiles.FIELD_LEFT_X) / 2) - 1e-6


# ------------------------------------------------------------------------------------------------ counter-attack rules
def S(**kw):
    return REF.S(**kw)


def test_matcher_agrees_with_the_reference_matcher_on_the_research_scenarios():
    doc = REF.load_rules()
    scenarios = [
        S(survivor="Knight", survivor_hp=0.8, survivor_near_bridge=True, hand=["Musketeer", "Arrows"], opp_building_in_lane=False, opp_counter_in_cycle=False),
        S(survivor="Knight", survivor_hp=0.9, survivor_near_bridge=True, opp_elixir=7, hand=["Musketeer"], opp_building_in_lane=False),
        S(survivor="Knight", survivor_hp=0.2, survivor_near_bridge=True, opp_elixir=3, hand=["Musketeer"]),
        S(stage="idle", our_elixir=9, opp_elixir=2, opp_last_cost=8, opp_last_lane="back", opp_play_age_s=3, hand=["Giant", "Knight", "Arrows"],
          opp_building_in_lane=False, match_time_s=100),
        S(stage="idle", our_elixir=10, opp_elixir=4, hand=["Giant", "Skeletons"], opp_counter_in_cycle=True, match_time_s=100),
        S(stage="idle", match_time_s=12, our_elixir=10, opp_elixir=8, opp_plays_seen=0, hand=["Giant"]),
        S(stage="push_in_progress", our_elixir=4, hand=["Arrows"], enemy_swarm_near_our_tank=True),
        S(stage="idle", phase="double", our_elixir=9.8, opp_elixir=9, hand=["Knight"], match_time_s=150),
        {},
    ]
    for r, st in itertools.product(doc["rules"], scenarios):
        assert advise.ca_rule_matches(r, st) == REF.rule_matches(r, st), (r["id"], st)


def test_matcher_extension_reads_the_suffix_keys_and_fails_on_missing_inputs():
    r = {"when": {"enemy_tower_hp_max": 0.08}}
    assert advise.ca_rule_matches(r, {"enemy_tower_hp": 0.05}) and not advise.ca_rule_matches(r, {"enemy_tower_hp": 0.2})
    assert not advise.ca_rule_matches(r, {})                                  # unknown is never a yes
    assert not advise.ca_rule_matches({"when": {"opp_counter_in_cycle": False}}, {"opp_counter_in_cycle": None})


def counter_opp(**kw):
    o = {"elixir_est": 3.0, "elixir_high": 4.0, "elixir_low": 2.0, "deploys_seen": 6, "last_deploy_t": 80.0, "last_deploy_x": 420,
         "last_deploy_cost": 3}
    o.update(kw)
    return o


def survivor_state(elixir=7.5, hand=("Musketeer", "Archers", "Giant", "Arrows"), opp=None):
    s = state(elixir, list(hand), opponent=opp or counter_opp())
    s["t"] = 100.0
    s["friendly_units"] = [{"team": "friendly", "x": 175, "y": 380, "hp": 0.8, "stale": False}]
    mem = {"answers": [{"t": 92.0, "lane": "left", "x": 170, "y": 400, "n": 2, "types": [], "cards": ["Knight"]}]}
    return s, mem


def test_knight_survivor_gets_a_musketeer_behind_it_in_its_lane():
    s, mem = survivor_state()
    a = advise.advise(s, KB, 1.0, mem)
    assert a["card"] == "Musketeer" and a["rule"] == "survivor_knight_add_musketeer" and a["lane"] == "left"
    assert a["to_ref"][1] > 380                                                # behind the survivor (further down our half)
    assert abs(a["to_ref"][0] - 175) / tiles.TILE_W >= 1.6                      # offset from it (spell spacing)


def test_the_same_rule_does_not_fire_twice_in_a_row():
    s, mem = survivor_state()
    advise.advise(s, KB, 1.0, mem)
    s["t"] = 102.0
    b = advise.advise(s, KB, 1.0, mem)
    assert b.get("rule") != "survivor_knight_add_musketeer"


def test_an_opponent_with_elixir_vetoes_the_survivor_push():
    s, mem = survivor_state(opp=counter_opp(elixir_est=7.0, elixir_high=8.0))
    a = advise.advise(s, KB, 1.0, mem)
    assert a["action"] == "hold" and "survivor_but_opp_has_elixir_hold" in a["why"]


def test_unknown_opponent_elixir_never_fires_an_elixir_rule():
    s, mem = survivor_state(opp={"elixir_high": 8})                            # no estimate: opp_elixir missing, the clause fails
    a = advise.advise(s, KB, 1.0, mem)
    assert a.get("rule") is None


def test_an_estimate_that_overspent_is_not_trusted_for_the_rules():
    opp = counter_opp(deploys_seen=40, over_budget=20, elixir_est=3.0)
    assert advise.opponent_estimate_trusted(opp, 100.0) is False
    s, mem = survivor_state(opp=opp)
    assert advise.advise(s, KB, 1.0, mem).get("rule") is None


def test_giant_waits_while_their_counter_is_probably_in_hand_and_the_cheap_card_cycles():
    opp = counter_opp(elixir_est=5.0, elixir_high=6.0, cycle={"verdict": "risky"},
                      deck={"seen": ["Knight"], "last_plays": ["Knight", None, None, None], "certainly_out": ["Knight"]})
    s = state(10, ["Giant", "Archers", "Musketeer", "Knight"], opponent=opp)
    s["t"] = 100.0
    a = advise.advise(s, KB, 1.0, {})
    assert a["card"] == "Knight" and len(a["plan"]) == 1 and "Giant waits" in a["why"]
    s["opponent"] = counter_opp(elixir_est=5.0, elixir_high=6.0)               # same state without the verdict: the Giant goes
    assert advise.advise(s, KB, 1.0, {})["card"] == "Giant"


def test_no_giant_in_the_first_45_seconds_is_a_veto_from_the_data():
    s = state(10, ["Giant", "Archers", "Musketeer", "Knight"], opponent=counter_opp(deploys_seen=0, elixir_est=8.0, last_deploy_t=None,
                                                                                       last_deploy_x=None, last_deploy_cost=None))
    s["t"] = 20.0
    assert advise.advise(s, KB, 1.0, {})["card"] != "Giant"


def test_counter_state_values():
    s, mem = survivor_state()
    cst = advise.counter_state(now_t=100.0, elixir=7.5, hand_names=["Musketeer"], opp=counter_opp(cycle={"verdict": "unknown"}), towers={},
                               friendly=s["friendly_units"], enemies=[], memory=mem, tr=None, kb=KB)
    assert cst["stage"] == "after_defence" and cst["phase"] == "single" and cst["survivor"] == "Knight" and cst["survivor_near_bridge"] is True
    assert cst["opp_counter_in_cycle"] is None and cst["opp_elixir"] == 3.0
    cst = advise.counter_state(now_t=150.0, elixir=7.5, hand_names=[], opp=counter_opp(cycle={"verdict": "safe"}), towers={}, friendly=[],
                               enemies=[], memory={}, tr={"t": 140.0, "lane": "left", "n": 0}, kb=KB)
    assert cst["stage"] == "push_in_progress" and cst["phase"] == "double" and cst["opp_counter_in_cycle"] is False
    assert cst["our_tank_placed_age_s"] == 10.0 and cst["survivor"] is None


def test_a_cheap_punish_is_not_used_when_a_real_giant_push_is_affordable():
    opp = counter_opp(elixir_est=2.0, elixir_high=3.0, last_deploy_cost=5, last_deploy_t=99.0, last_deploy_x=420)
    s = state(9.5, ["Giant", "Archers", "Spear Goblins", "Knight"], opponent=opp)
    s["t"] = 100.0
    assert advise.advise(s, KB, 1.0, {})["card"] == "Giant"


# ------------------------------------------------------------------------------------------------ our cycle, bait, reserve
def test_our_cycle_follows_the_hand_and_learns_the_queue():
    mem: dict = {}
    s = state(6, ["Giant", "Archers", "Musketeer", "Knight"])
    s["match"] = 1
    oc = advise.sync_our_cycle(s, mem, KB, ["Giant", "Archers", "Musketeer", "Knight"])
    assert oc is not None and oc.hand() == ["Giant", "Archers", "Musketeer", "Knight"]
    oc = advise.sync_our_cycle(s, mem, KB, ["Giant", "Arrows", "Musketeer", "Knight"])       # Archers was played, Arrows came in
    assert oc.order[-1] == "Archers" and oc.plays_until("Archers") == (4, 4)
    s["match"] = 2                                                                            # a new match starts over
    oc2 = advise.sync_our_cycle(s, mem, KB, ["Giant", "Archers", "Musketeer", "Knight"])
    assert oc2 is not oc and oc2.order[-1] is None or oc2.order[-1] != "Archers"


def test_the_deck_is_built_from_the_cards_seen_when_it_is_not_the_inferred_one():
    mem: dict = {}
    s = {"match": 1}
    hands = [["Giant", "Mini P.E.K.K.A", "Musketeer", "Archers"], ["Goblin Cage", "Mini P.E.K.K.A", "Musketeer", "Archers"],
             ["Goblin Cage", "Fireball", "Musketeer", "Archers"], ["Goblin Cage", "Fireball", "Skeletons", "Knight"]]
    oc = None
    for h in hands:
        oc = advise.sync_our_cycle(s, mem, KB, h)
    assert oc is not None and set(oc.deck) == set(DECK_RESEARCHED)


def bait_state(p=0.8):
    opp = counter_opp(elixir_est=5.0, elixir_high=6.0, deck={"seen": ["Fireball", "Knight", "Giant", "Arrows"], "p_in_hand": {"Fireball": p},
                                                                "certainly_out": [], "last_plays": ["Knight", "Arrows", None, None]})
    s = state(10, ["Giant", "Archers", "Musketeer", "Knight"], opponent=opp)
    s["t"] = 100.0
    s["match"] = 3
    return s


def test_bait_before_the_giant_when_their_spell_is_probably_in_hand():
    mem: dict = {}
    s = bait_state()
    a = advise.advise(s, KB, 1.0, mem)
    assert a["card"] == "Archers" and "before the Giant" in a["why"] and "Fireball" in a["why"] and mem["bait"]["card"] == "Archers"
    s["t"] = 101.0
    assert advise.advise(s, KB, 1.0, mem)["card"] == "Giant"                  # the Giant follows; the bait is not repeated


def test_no_bait_when_the_spell_is_unlikely_to_be_in_hand():
    assert advise.advise(bait_state(p=0.1), KB, 1.0, {})["card"] == "Giant"


def test_reserve_is_smaller_in_double_elixir_than_in_single():
    """A Giant at 9.5 elixir keeps the reserve (single); in double the reserve is 1, so a bridge card is allowed with 3 elixir left."""
    cst = cycle.elixir_reserve(9.0, ["Giant", "Knight", "Archers", "Arrows"], {"Giant": 5, "Knight": 3, "Archers": 3, "Arrows": 3}, 60.0)
    dbl = cycle.elixir_reserve(9.0, ["Giant", "Knight", "Archers", "Arrows"], {"Giant": 5, "Knight": 3, "Archers": 3, "Arrows": 3}, 150.0)
    assert cst["reserve"] == 3 and dbl["reserve"] == 1.0


# ------------------------------------------------------------------------------------------------ Valkyrie and the deck swap
def test_valkyrie_answers_a_ground_swarm_next_to_the_tower():
    a = advise.advise(state(8, ["Valkyrie", "Knight", "Archers", "Musketeer"],
                            typed("Goblins", *[(RIGHT_X + 8 * i, 420 + 4 * i) for i in range(5)])), KB, 1.0)
    assert a["card"] == "Valkyrie" and a["to_ref"][1] > 500 and "next to the tower" in a["why"]
    kp = tiles.KEY_PLACEMENTS["front_of_right_princess"]
    assert abs(a["to_ref"][0] - kp["x"]) < 40


def test_valkyrie_is_not_thrown_at_one_small_unit_or_at_air():
    a = advise.advise(state(8, ["Valkyrie", "Knight", "Archers", "Musketeer"], typed("Minions", (RIGHT_X, 420), (RIGHT_X + 8, 424),
                                                                                       (RIGHT_X - 8, 424), (RIGHT_X, 430))), KB, 1.0)
    assert a.get("card") != "Valkyrie"                                          # she cannot hit air
    b = advise.advise(state(8, ["Valkyrie", "Knight", "Archers", "Musketeer"], typed("Skeletons", (RIGHT_X, 420))), KB, 1.0)
    assert b.get("card") != "Valkyrie"                                          # one small unit: a cheaper card (or the tower), not a 4 elixir surround


def test_a_tank_with_escorts_gets_a_surround_card_near_the_tower_besides_the_tank_killer():
    enemies = typed("Giant", (RIGHT_X, 380)) + typed("Skeletons", (RIGHT_X + 20, 390), (RIGHT_X - 20, 390), (RIGHT_X, 400), (RIGHT_X + 5, 395))
    a = advise.advise(state(10, ["Valkyrie", "Mini P.E.K.K.A", "Archers", "Musketeer"], enemies), KB, 1.0)
    assert [p["card"] for p in a["plan"]][:2] == ["Mini P.E.K.K.A", "Valkyrie"]
    assert a["plan"][1]["to_ref"][1] > 500


def test_valkyrie_follows_the_giant_and_supports_a_survivor():
    assert "Valkyrie" in advise.FOLLOW_ORDER and "Valkyrie" in advise.SURVIVOR_SUPPORT


def test_every_card_in_cards_json_has_a_role():
    roles = {n: advise.card_role(n) for n in KB["cards"]}
    assert all(r and r != "unknown" for r in roles.values()), roles
    assert roles["Valkyrie"] == "surround_melee" and roles["Giant"] == "tank" and roles["Fireball"] == "spell_splash"
    assert roles["Goblin Cage"] == "building_pull" and roles["Skeletons"] == "swarm" and advise.card_role("Nope Card") == "melee"
    assert advise.card_role(None) == "unknown"


NAMED = (set(advise.SWARM_ANSWERS_BIG) | set(advise.SINGLE_ANSWERS) | set(advise.FOLLOW_ORDER) | set(advise.SPREADERS) | set(advise.PRESSURE_CARDS)
         | set(advise.PUSH_ORDER) | set(advise.SURVIVOR_SUPPORT) | set(advise.SUPPORT_ORDER) | set(advise.KITERS) | set(advise.SPELLS)
         | {"Giant", "Goblin Cage", "Skeletons"} | set(advise.WALL_BREAKER_ANSWERS) | set(advise.RAM_ANSWERS))


@pytest.mark.parametrize("deck", [DECK_NOW, DECK_RESEARCHED], ids=["current", "researched"])
def test_every_card_of_both_decks_has_a_rule(deck):
    for c in deck:
        assert c in KB["cards"] and (c in NAMED), c
        assert advise.card_role(c) != "unknown"


def drive(deck, hand, enemies, elixir=10.0):
    return advise.advise(state(elixir, hand, enemies), KB, 1.0, {})


@pytest.mark.parametrize("deck", [DECK_NOW, DECK_RESEARCHED], ids=["current", "researched"])
def test_each_card_of_a_deck_is_played_in_some_situation(deck):
    """A deck swap must not leave a card the advisor never plays. Situations: a Giant at the bridge, a ground swarm, a lone Mini P.E.K.K.A,
    a lone Musketeer, a Hog Rider, a quiet board at the cap, and a quiet board with only the card and fillers (the cap spends the cheapest)."""
    situations = [
        typed("Giant", (RIGHT_X, 420)),
        typed("Goblins", *[(RIGHT_X + 8 * i, 420 + 4 * i) for i in range(5)]),
        typed("Mini P.E.K.K.A", (RIGHT_X, 420)),
        typed("Musketeer", (RIGHT_X, 420)),
        typed("Hog Rider", (RIGHT_X, 420)),
        typed("Archers", (RIGHT_X, 420), (RIGHT_X + 10, 422)),
        typed("Goblins", *[(RIGHT_X + 10 * i, 300 + 6 * i) for i in range(6)]),
        [],
    ]
    played = set()
    cheap = [c for c in deck if advise.card_role(c) not in advise.SPELL_ROLES]
    for hand in itertools.combinations(deck, 4):
        for enemies in situations:
            for elixir in (10.0, 6.0):
                a = advise.advise(state(elixir, list(hand), enemies), KB, 1.0, {})
                for p in a.get("plan") or []:
                    played.add(p["card"])
    assert set(deck) - played == set() or set(deck) - played <= {c for c in deck if advise.is_spell_card(c)}, set(deck) - played
    assert cheap


def test_spells_are_not_spent_to_avoid_sitting_at_the_cap():
    a = advise.advise(state(10, ["Arrows", "Fireball", "Giant", "Knight"]), KB, 1.0, {})
    assert a["action"] == "play" and all(p["card"] not in ("Arrows", "Fireball") for p in a["plan"])
    b = advise.advise(state(10, ["Arrows", "Fireball", "Goblin Cage", "Mini P.E.K.K.A"]), KB, 1.0, {})
    assert all(p["card"] not in ("Arrows", "Fireball", "Goblin Cage") for p in b.get("plan", []))


def test_an_unknown_card_defends_by_role():
    kb = json.loads(json.dumps(KB))
    kb["cards"]["Dark Prince"] = dict(kb["cards"].get("Dark Prince") or {"cost": 4, "answered_by": []})
    a = advise.advise(state(10, ["Dark Prince", "Giant", "Arrows", "Fireball"], typed("Skeletons", *[(RIGHT_X + 5 * i, 420) for i in range(2)])),
                      kb, 1.0, {})
    assert a["action"] in ("play", "hold")                                      # must not crash on a card without an explicit rule
