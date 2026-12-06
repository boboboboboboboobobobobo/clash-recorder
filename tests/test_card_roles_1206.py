"""Card roles (2026-12-06): data/cards_knowledge/attack_roles.json gives every one of the 125 cards an attack role, cardlogic turns it into a play style
(unit_kind) where the hand-set table has none, and bridge-pressure cards are actually sent on attack. Modelled on tests/test_cardlogic.py."""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
import advise  # noqa: E402
import cardlogic as cl  # noqa: E402
from clash_recorder import tiles as T  # noqa: E402
from test_advise_rules import KB, SCALE, state  # noqa: E402

ROLES_FILE = ROOT / "data" / "cards_knowledge" / "attack_roles.json"
FACTS = json.loads((ROOT / "data" / "card_facts.json").read_text(encoding="utf-8"))["cards"]
ROLES = json.loads(ROLES_FILE.read_text(encoding="utf-8"))["cards"]
FIELDS = ("attack_role", "attack_how", "attack_when", "defend_against", "defend_placement", "bad_against", "spawns", "evolution", "confidence", "basis")
BASES = ("existing data", "research", "both agree", "conflict: kept existing", "research, corrected with card_facts tags / stats", "review 2026-12-06: judgement")
LADDER = ["Battle Ram", "Knight", "Valkyrie", "Mini P.E.K.K.A", "Bomber", "Wizard", "Cannon", "Arrows"]
LOST_DRAFT = ["Prince", "Wizard", "Cannon", "Wall Breakers", "Guards", "Zap", "Archers", "Mini P.E.K.K.A"]
ENEMY_TOWERS = {"left": (170.0, 150.0), "right": (410.0, 150.0)}


def ctx(names, el, **kw):
    c = {"avail": {n: {"cost": cl.cost_of(n, KB), "name": n} for n in names}, "elixir": el, "now_t": 100.0, "mode": "normal", "early_info": False,
         "drained": False, "double": False, "lane": "right", "blocked": set(), "reserve": 3.0, "kb": KB, "safe": True, "ahead": False, "elixir_read": el,
         "friendly": [], "enemies": [], "tower_hp": {"left": 1.0, "right": 1.0}, "enemy_tower_xy": ENEMY_TOWERS, "spell_risk": False, "memory": {},
         "tank_gate": None}
    c.update(kw)
    return c


def run(s, mem=None):
    return advise.advise(s, KB, SCALE, mem if mem is not None else {})


# ---- the data file -----------------------------------------------------------------------------------------------------------------------
def test_every_card_has_a_complete_normalised_entry():
    assert set(ROLES) == set(FACTS) and len(ROLES) == 125
    for n, e in ROLES.items():
        for f in FIELDS:
            assert f in e, (n, f)
        assert e["attack_role"] in cl.ROLE_VOCAB, n
        assert e["basis"] in BASES, (n, e["basis"])
        assert e["confidence"] in ("high", "medium", "low"), n
        assert e["attack_how"] and e["attack_when"] and e["defend_against"] and e["defend_placement"], n


def test_the_file_keeps_private_names_out():
    assert Path.home().name.lower() not in ROLES_FILE.read_text(encoding="utf-8").lower()     # the account name, read at run time (never written here)


@pytest.mark.parametrize("name", sorted(FACTS))
def test_every_card_has_a_role_and_a_non_generic_play_style(name):
    p = cl.profile(name, KB)
    assert p.attack_role == ROLES[name]["attack_role"]
    style = cl.play_style(name, KB)
    assert style, f"{name} has no play style"
    if p.kind in ("troop", "champion"):
        assert p.unit_kind, name                       # nothing is left to the generic troop path
        assert cl.facts(name)["type"] in ("troop", "champion")
    # the role and the style agree where the style is derived from the role
    if p.kind in ("troop", "champion") and name not in cl.UNIT_KIND:
        assert p.unit_kind == cl.ROLE_UNIT_KIND[p.attack_role]


def test_hand_set_unit_kinds_are_untouched():
    for n, k in cl.UNIT_KIND.items():
        if cl.profile(n, KB).kind in ("troop", "champion"):
            assert cl.profile(n, KB).unit_kind == k, n


def test_role_sets_match_the_brief():
    for n in ("Prince", "Dark Prince", "Bandit", "Lumberjack", "Elite Barbarians"):
        assert ROLES[n]["attack_role"] == "bridge_pressure", n
    for n in ("Hog Rider", "Battle Ram", "Ram Rider", "Royal Hogs", "Wall Breakers"):
        assert ROLES[n]["attack_role"] == "win_condition_fast", n
    for n in ("Wizard", "Musketeer", "Witch", "Night Witch", "Archer Queen"):
        assert ROLES[n]["attack_role"] == "support_behind_tank", n
    for n in ("Mega Knight", "P.E.K.K.A", "Fisherman"):
        assert ROLES[n]["attack_role"] == "counter_push_only", n
    assert ROLES["Elixir Collector"]["attack_role"] == "eco_building" and ROLES["Mortar"]["attack_role"] == "siege_building"


def test_every_troop_that_can_fight_has_a_defence_use():
    for n in FACTS:
        p = cl.profile(n, KB)
        if p.kind in ("troop", "champion"):
            assert p.can_defend == (not p.buildings_only), n
            if p.can_defend:
                assert cl.dead_slot_play(n, ctx([n], p.cost + 3.5, waited_s=60.0)) is not None, n     # and a placement when it has waited too long


# ---- offence: bridge pressure ----------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("card", ["Prince", "Dark Prince", "Bandit", "Lumberjack", "Elite Barbarians", "Golden Knight", "Boss Bandit", "Mighty Miner"])
def test_a_bridge_pressure_card_is_sent_to_the_bridge_when_the_board_is_quiet(card):
    c = cl.cost_of(card, KB)
    r = cl.offence_play(ctx([card, "Wizard", "Zap"], c + 3.5))
    assert r is not None and r["card"] == card and r["kind"] == "pressure", r
    col, row = T.ref_to_tile(r["x"], r["y"])
    assert abs(row - T.FIRST_OWN_ROW) <= 0.6, row                                  # the bridge row, our side of the river
    assert abs(col - cl.LANE_COL[r["lane"]]) <= 1.0


def test_prince_is_offered_at_eight_elixir_but_not_at_seven():
    assert cl.offence_play(ctx(["Prince", "Wizard", "Zap"], 8.0))["card"] == "Prince"
    assert cl.offence_play(ctx(["Prince", "Wizard", "Zap"], 7.0)) is None


def test_prince_is_not_sent_into_a_threat_inside_the_gap_or_early():
    assert cl.offence_play(ctx(["Prince"], 8.5, safe=False)) is None
    assert cl.offence_play(ctx(["Prince"], 8.5, last_off_t=95.0)) is None                  # one pressure card about every 12 s
    assert cl.offence_play(ctx(["Prince"], 8.5, early_info=True)) is None
    assert cl.offence_play(ctx(["Prince"], 8.5, mode="lead")) is None


def test_pressure_follows_a_survivor_a_punish_and_a_drained_opponent():
    assert "counter-push" in cl.offence_play(ctx(["Prince"], 7.0, survivor_lane="left", last_off_t=99.0))["why"]
    r = cl.offence_play(ctx(["Prince"], 7.0, punish="left", last_off_t=99.0))
    assert r["lane"] == "right" and "punish" in r["why"]
    assert cl.offence_play(ctx(["Prince"], 6.5, drained=True, last_off_t=99.0))["card"] == "Prince"


def test_a_heavy_win_condition_in_hand_keeps_its_elixir_from_a_pressure_card():
    assert cl.offence_play(ctx(["Prince", "Golem"], 8.5)) is None
    assert cl.offence_play(ctx(["Prince", "Golem"], 9.8))["card"] == "Golem"                # the heavy card goes first at the cap


def test_a_win_condition_still_beats_a_pressure_card():
    assert cl.offence_play(ctx(["Prince", "Hog Rider"], 10.0))["card"] == "Hog Rider"


# ---- support / counter-push / defence-only cards are not sent alone ---------------------------------------------------------------------
@pytest.mark.parametrize("card", ["Wizard", "Musketeer", "Witch", "Night Witch", "Electro Wizard", "Baby Dragon", "Valkyrie",       # support_behind_tank
                                  "Mega Knight", "P.E.K.K.A", "Fisherman", "Giant Skeleton", "Royal Recruits",                      # counter_push_only
                                  "Princess", "Bomber", "Skeleton Army", "Three Musketeers", "Executioner",                         # defence_only
                                  "Ice Spirit", "Skeletons",                                                                        # cycle_filler
                                  "Dart Goblin", "Phoenix", "Minion Horde", "Rascals", "Knight"])                                   # review 2026-12-06
def test_a_support_counter_push_or_defence_card_is_not_sent_alone(card):
    assert cl.offence_play(ctx([card, "Zap"], 9.0)) is None


def test_support_cards_follow_a_tank_and_stay_out_of_the_support_list_when_defence_only():
    avail = {n: {"cost": cl.cost_of(n, KB)} for n in ("Wizard", "Night Witch", "Princess", "Mega Knight", "Fisherman")}
    order = cl.support_order(avail, "Golem", KB)
    assert "Wizard" in order and "Night Witch" in order
    for bad in ("Princess", "Mega Knight", "Fisherman"):
        assert bad not in order, bad


def test_defence_only_and_counter_push_cards_are_not_bridge_spam():
    names = cl.pressure_cards({n: {} for n in ("Bomber", "Princess", "Fisherman", "Goblins", "Bandit")}, KB)
    assert "Princess" not in names and "Fisherman" not in names and {"Goblins", "Bandit"} <= set(names)
    assert "Bomber" in names                       # review 2026-12-06: Bomber is support (ladder deck), it stays a cheap pressure card as before the change


def test_a_counter_push_card_defends_a_tank_with_a_small_bonus():
    g = cl.analyse_group([{"type": "Giant", "x": 400, "y": 520, "hp": 1.0}], None, None, 0, KB)
    mk = cl.rank_defenders({"Mega Knight": {"cost": 7}}, g, "right", None, KB)
    assert mk and mk[0].card == "Mega Knight"


# ---- buildings, champions, drill ---------------------------------------------------------------------------------------------------------
def test_a_spawner_goes_into_our_half_behind_the_bridge_when_we_are_ahead():
    r = cl.offence_play(ctx(["Goblin Hut", "Zap"], 9.0, ahead=True))
    assert r is not None and r["card"] == "Goblin Hut" and r["kind"] == "building"
    col, row = T.ref_to_tile(r["x"], r["y"])
    assert row >= T.FIRST_OWN_ROW + 2 and T.deploy_zone_ok(col, row)
    assert cl.offence_play(ctx(["Goblin Hut", "Zap"], 9.0, safe=False)) is None


def test_a_siege_building_needs_a_safe_board_and_spare_elixir():
    assert cl.offence_play(ctx(["Mortar", "Zap"], 8.0))["card"] == "Mortar"
    assert cl.offence_play(ctx(["Mortar", "Zap"], 5.0)) is None
    assert cl.offence_play(ctx(["X-Bow", "Zap"], 9.5))["card"] == "X-Bow"


def test_a_champion_with_a_support_role_is_deployed_behind_with_its_ability_noted():
    r = cl.offence_play(ctx(["Archer Queen", "Zap"], 8.0))
    assert r["card"] == "Archer Queen" and r["kind"] == "champion" and r["ability"]["name"]


def test_goblin_drill_is_a_tunnel_win_condition_offered_only_when_the_placement_layer_allows_it():
    assert cl.profile("Goblin Drill", KB).is_wincon and cl.profile("Goblin Drill", KB).anywhere
    assert cl.offence_play(ctx(["Goblin Drill", "Zap"], 9.8)) is None
    r = cl.offence_play(ctx(["Goblin Drill", "Zap"], 9.8, anywhere_buildings=True))
    assert r is not None and r["card"] == "Goblin Drill" and T.ref_to_tile(r["x"], r["y"])[1] <= 10


def test_a_pressure_card_that_waited_in_hand_goes_to_the_bridge_not_behind_the_tower():
    r = cl.dead_slot_play("Prince", ctx(["Prince"], 8.0, waited_s=60.0))
    assert r is not None and abs(T.ref_to_tile(r["x"], r["y"])[1] - T.FIRST_OWN_ROW) <= 0.6
    r2 = cl.dead_slot_play("Wizard", ctx(["Wizard"], 8.0, waited_s=60.0))
    assert T.ref_to_tile(r2["x"], r2["y"])[1] >= 24                                           # a support card stays behind the tower


# ---- through advise.advise (the real caller) ---------------------------------------------------------------------------------------------
@pytest.mark.parametrize("card", ["Prince", "Dark Prince", "Bandit"])
def test_advise_plays_the_pressure_card_on_attack(card):
    a = run(state(8.0, [card, "Wizard", "Zap", "Cannon"], t=100.0))
    assert a["action"] == "play" and a["card"] == card and "bridge pressure" in a["plan"][0]["why"]


def test_advise_does_not_send_a_support_card_alone():
    a = run(state(8.0, ["Wizard", "Musketeer", "Zap", "Cannon"], t=100.0))
    assert a["action"] == "hold"


# ---- review 2026-12-06 (second pass) -------------------------------------------------------------------------------------------------------
def test_no_card_that_is_weak_alone_is_bridge_pressure():
    for n in ("Dart Goblin", "Little Prince", "Phoenix", "Minion Horde", "Rascals", "Knight", "Bomber", "Wizard", "Royal Recruits", "Furnace"):
        assert ROLES[n]["attack_role"] != "bridge_pressure", n
    for n, e in ROLES.items():
        if e["basis"] == "review 2026-12-06: judgement":
            assert e["confidence"] == "low", n


def test_ladder_deck_has_no_bridge_pressure_card_outside_the_legacy_rules():
    foreign = [n for n in LADDER if n not in cl.LEGACY_CARDS]
    assert all(cl.profile(n, KB).attack_role != "bridge_pressure" for n in foreign)
    for el in (5.0, 7.0, 10.0):
        assert cl.offence_pressure(ctx(foreign, el)) is None


def test_defensive_support_ignores_attack_roles():
    avail = {n: {"cost": cl.cost_of(n, KB)} for n in ("Bomber", "Executioner", "Valkyrie")}
    d = cl.support_order(avail, "Giant", KB, offence=False)
    o = cl.support_order(avail, "Giant", KB)
    assert d[0] == "Executioner"                                   # behind our defender the defence-only splash card ranks first (as before the change)
    assert o.index("Executioner") > o.index("Valkyrie")           # behind our own push it drops back


def test_ladder_defence_keeps_the_bomber_behind_the_knight():
    # the first pass dropped Bomber from the defensive support list (attack role defence_only, -2.5) and sent a 4-elixir Valkyrie instead
    enemies = [{"team": "enemy", "type": "Giant", "x": 170, "y": 380, "hp": 1.0}, {"team": "enemy", "type": "Musketeer", "x": 170, "y": 300, "hp": 1.0}]
    a = run(state(7.0, ["Battle Ram", "Knight", "Valkyrie", "Bomber"], enemies, t=100.0, draft_deck=None))
    assert [p["card"] for p in a["plan"]] == ["Knight", "Bomber"], a["plan"]


def _quiet_draft(el, hand=("Prince", "Wizard", "Guards", "Zap"), **kw):
    s = state(el, list(hand), t=100.0, draft_deck=list(LOST_DRAFT), match="m1")
    s["towers"] = {"enemy_left": 1.0, "enemy_right": 1.0, "your_left": 1.0, "your_right": 1.0}
    s.update(kw)
    return s


def test_lost_draft_hand_sends_prince_at_eight_not_at_seven_and_never_the_wizard_alone():
    a = run(_quiet_draft(8.2))
    assert a["action"] == "play" and a["card"] == "Prince" and a["plan"][0].get("pressure") is True
    col, row = T.ref_to_tile(*a["plan"][0]["to_ref"])
    assert abs(row - T.FIRST_OWN_ROW) <= 1.0
    b = run(_quiet_draft(7.0))
    assert not (b["action"] == "play" and b["card"] in ("Prince", "Wizard")), b


def test_prince_is_held_by_the_win_condition_guards():
    # tower of ours losing hp (adv_plan P6)
    a = run(_quiet_draft(8.2, hp_loss_rate={"your_right": 50.0}))
    assert a["action"] == "hold" and a.get("rule") == "plan_defend_first" and "Prince" in a["why"], a
    # both lanes guarded on their side (adv_attack B)
    guards = [{"team": "enemy", "type": "Knight", "x": 412, "y": 240, "hp": 1.0}, {"team": "enemy", "type": "Archers", "x": 170, "y": 230, "hp": 1.0}]
    b = run(_quiet_draft(8.2, enemy_units=guards))
    assert b["action"] == "hold" and b.get("adv_attack") == "defended" and "Prince" in b["why"], b
    # ahead on crowns in the last 30 s (adv_plan P1)
    c = run(_quiet_draft(8.2, t=165.0, game_t=165.0, towers={"enemy_left": 0.0, "enemy_right": 1.0, "your_left": 1.0, "your_right": 1.0}))
    assert c["action"] == "hold" and c.get("rule") == "plan_lead" and "Prince" in c["why"], c


def test_a_stuck_troop_goes_before_a_quiet_board_pressure_card():
    assert cl.offence_play(ctx(["Prince", "Wizard", "Zap"], 8.5, stale_cards=["Wizard"])) is None
    assert cl.offence_play(ctx(["Prince", "Wizard", "Zap"], 8.5, stale_cards=["Prince"]))["card"] == "Prince"
    assert cl.offence_play(ctx(["Prince", "Wizard", "Zap"], 9.5, stale_cards=["Wizard"]))["card"] == "Prince"      # the cap still beats leaking


def test_dead_slot_pressure_play_has_its_own_kind():
    assert cl.dead_slot_play("Prince", ctx(["Prince"], 8.0, waited_s=60.0))["kind"] == "pressure"


def test_goblin_drill_lands_on_their_half_through_advise():
    a = run(state(9.8, ["Goblin Drill", "Zap", "Wizard", "Guards"], t=100.0, draft_deck=None))
    assert a["action"] == "play" and a["card"] == "Goblin Drill", a
    assert T.ref_to_tile(*a["plan"][0]["to_ref"])[1] <= 10


def test_little_prince_is_a_champion_deployed_behind_not_a_bridge_card():
    r = cl.offence_play(ctx(["Little Prince", "Zap"], 9.0))
    assert r is None or (r["kind"] == "champion" and T.ref_to_tile(r["x"], r["y"])[1] >= 22), r
