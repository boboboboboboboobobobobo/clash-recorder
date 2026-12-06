"""Round 19 (2026-11-27): every card by its data; buildings answer building-targeting win conditions (notes/improvement_log.md 'Round 19').

Recorded shapes: 20261127-150658_m1 the Goblin Cage sat in slot 1 from 11.3 s to 82.2 s while Knight / Archers went at the Giants (11.4, 20.3, 62.5,
70.9 s) at 3 elixir; 113245_m1 10.0 s Arrows on '5 enemy units (Giant)' left 0.1 elixir, then Knight (13.8 s) at the Giant with the Cage in hand.
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

import advise  # noqa: E402
import cardlogic as cl  # noqa: E402
import planner  # noqa: E402
from clash_recorder import tiles as T  # noqa: E402
from crsim import cards as C  # noqa: E402
from crsim.arena import Arena  # noqa: E402
import card_battery as B  # noqa: E402

KB = json.loads((ROOT / "cards.json").read_text(encoding="utf-8"))
FACTS = json.loads((ROOT / "data" / "card_facts.json").read_text(encoding="utf-8"))["cards"]


def cards(out):
    return [p.get("card") for p in (out.get("plan") or [])] if out.get("action") == "play" else []


# ------------------------------------------------------------------------------------------------ the card table
def test_facts_cover_every_playable_card_and_only_those():
    assert len(FACTS) == 125
    for bad in ("Raging Prince", "Rocket Silo", "Santa Hog Rider", "Warmth", "Wizard Trio", "Baby Goblins", "Barbarian Launcher", "Heal",
                "Royal Chef", "Dagger Duchess", "Cannoneer"):
        assert bad not in FACTS
    assert FACTS["Little Prince"]["cost"] == 3
    assert FACTS["Goblin Hut"]["cost"] == 4                      # observed: 5.11 -> 1.13 elixir when played (20261127-161934_m1)
    assert FACTS["Furnace"]["type"] == "troop"                   # a walking troop since Aug 2025
    for n, f in FACTS.items():
        assert f["src"], n
        assert f["tags"], n


def test_role_tags_by_stats():
    t = {n: set(f["tags"]) for n, f in FACTS.items()}
    for wc in ("Giant", "Golem", "Hog Rider", "Royal Giant", "Balloon", "Ram Rider", "Battle Ram", "Goblin Giant", "Electro Giant", "Elixir Golem",
               "Lava Hound"):
        assert "win_condition" in t[wc], wc
    assert {"building_defensive"} <= t["Goblin Cage"] and {"building_spawner"} <= t["Tombstone"]
    assert "anti_air" in t["Tesla"] and "anti_air" not in t["Cannon"]
    assert "small_spell" in t["Zap"] and "big_spell" in t["Fireball"] and "utility_spell" in t["Freeze"]
    assert "swarm" in t["Skeleton Army"] and "cycle" in t["Skeletons"] and "tank" in t["Golem"]


def test_every_consumer_agrees_with_the_table():
    import card_audit
    res = card_audit.check(FACTS)
    bad = {n: v for n, v in res.items() if any(v.values())}
    assert not bad, bad


def test_cardlogic_uses_the_table():
    assert cl.profile("Goblin Hut", KB).cost == 4
    assert cl.profile("Furnace", KB).kind == "troop"
    assert not cl.profile("Goblin Demolisher", KB).buildings_only
    assert cl.profile("Elixir Golem", KB).is_wincon and cl.profile("Rune Giant", KB).buildings_only
    assert not cl.profile("Hog Rider", KB).can_defend


# ------------------------------------------------------------------------------------------------ advise: buildings vs building-targeters
def _walk_until_play(hand, wc, elixir, start_row=13.0, lane="left", secs=9.0):
    sp = B.SPEED.get(wc, 1.0)
    return B.walk("advise", hand, lambda tt: [B.unit(wc, 3.0 if lane == "left" else 14.0, start_row + sp * tt, lane, 7, sp)], elixir, secs=secs)


def test_giant_with_goblin_cage_in_hand_gets_the_cage_on_the_pull_tile_when_it_reaches_the_river():
    r = _walk_until_play(["Goblin Cage", "Knight", "Archers", "Arrows"], "Giant", 7.0)
    assert r["card"] == "Goblin Cage", r
    col, row = T.ref_to_tile(*r["to"])
    assert 5.5 <= col <= 8.5 and 18.5 <= row <= 21.5, (col, row)            # the 4-3 tile (7,20) of the left lane
    u = r["enemies"][0]
    assert T.ref_to_tile(u["x"], u["y"])[1] >= 14.5                          # not before it reaches the river (lifetime wasted)
    assert not advise.kite_judge(u, "left", tuple(r["to"]), 1.25, B.TW)["late"]


def test_short_of_elixir_it_waits_for_the_cage_instead_of_a_knight():
    r = _walk_until_play(["Goblin Cage", "Knight", "Archers", "Arrows"], "Giant", 3.0)
    assert r["card"] == "Goblin Cage", r                                     # 150658_m1: Knight / Archers went in at 3 elixir


def test_every_defensive_building_answers_every_ground_building_targeter():
    for wc in ("Giant", "Golem", "Hog Rider", "Royal Giant", "Ram Rider", "Battle Ram", "Goblin Giant", "Electro Giant"):
        for b in ("Goblin Cage", "Tesla", "Cannon", "Inferno Tower", "Bomb Tower", "Tombstone", "Goblin Hut"):
            if FACTS[b]["cost"] > FACTS[wc]["cost"] + 1.5:
                continue
            if wc == "Battle Ram":
                continue        # 2026-12-06: a ram is answered with a troop as soon as it is named (adv_defense): building-first cost more tower hp
            r = _walk_until_play([b, "Knight", "Archers", "Arrows"], wc, 7.0, start_row=13.0 if B.SPEED[wc] < 1.5 else 11.5)
            assert r["card"] == b, (wc, b, r["card"], r["why"])


def test_air_win_conditions_only_get_air_hitting_buildings():
    for wc in ("Balloon", "Lava Hound"):
        assert _walk_until_play(["Cannon", "Knight", "Archers", "Arrows"], wc, 7.0)["card"] != "Cannon"
        assert _walk_until_play(["Tesla", "Knight", "Archers", "Arrows"], wc, 7.0)["card"] == "Tesla"


def test_battle_ram_and_royal_giant_get_a_building_now_rule_10_replaced():
    # 2026-12-07: with a Knight in hand the ram gets the Knight (adv_defense D5: measured 354 hp per push against the Cannon's 727, n 9 / 27)
    assert _walk_until_play(["Cannon", "Knight", "Archers", "Arrows"], "Battle Ram", 7.0)["card"] == "Knight"
    assert _walk_until_play(["Cannon", "Bomber", "Archers", "Arrows"], "Battle Ram", 7.0)["card"] == "Cannon"
    assert _walk_until_play(["Tombstone", "Knight", "Archers", "Arrows"], "Royal Giant", 7.0)["card"] == "Tombstone"


def test_a_locked_giant_gets_damage_not_a_cage():
    s = B.state(60.0, 7.0, ["Goblin Cage", "Knight", "Mini P.E.K.K.A", "Arrows"], [B.unit("Giant", 3.0, 22.6, "left", 7)])
    assert "Goblin Cage" not in cards(advise.advise(s, KB, 1.0, {}))


def test_guard_keeps_the_buildings_elixir_from_other_plays():
    mem = {"r19_save": {"t": 60.0, "match": 1, "lane": "left", "card": "Goblin Cage", "cost": 4.0, "why": "saving"}}
    st = {"t": 60.5, "match": 1, "elixir": 6.0}
    out = {"action": "play", "card": "Knight", "plan": [{"card": "Knight", "cost": 3.0, "lane": "right"}, {"card": "Archers", "cost": 3.0, "lane": "right"}]}
    assert advise.r19_guard(st, mem, out)["action"] == "hold"
    out = {"action": "play", "card": "Skeletons", "plan": [{"card": "Skeletons", "cost": 1.0, "lane": "right"}, {"card": "Knight", "cost": 3.0}]}
    assert [p["card"] for p in advise.r19_guard(st, mem, out)["plan"]] == ["Skeletons"]
    st2 = {"t": 10.0, "match": 2, "elixir": 6.0}                             # a new match: the old saving does not apply
    assert advise.r19_guard(st2, mem, {"action": "play", "plan": [{"card": "Knight", "cost": 3.0}]})["action"] == "play"


def test_battery_generic_misuse_checks_pass_for_advise():
    rows = []
    for f in (B.scen_bonly_def, B.scen_spell_troop, B.scen_ranged, B.scen_tank_bridge, B.scen_spawner, B.scen_special):
        rows += f("advise")
    bad = [r for r in rows if not r["ok"]]
    assert not bad, bad


# ------------------------------------------------------------------------------------------------ simulator
def _arena_giant_vs(building, at=(7.0, 20.0), secs=16.0):
    a = Arena(elixir=(10, 10))
    a.deploy_card(1, "Giant", 3.0, 14.0, pay=False)
    a.run(3.0, 0.1)
    if building:
        a.deploy_card(0, building, *at, pay=False)
    a.run(secs, 0.1)
    return a


def test_sim_cage_pulls_the_giant_decays_and_releases_a_brawler():
    a = Arena(elixir=(10, 10))
    a.deploy_card(1, "Giant", 3.0, 14.0, pay=False)
    a.run(3.0, 0.1)
    a.deploy_card(0, "Goblin Cage", 7.0, 20.0, pay=False)
    a.run(1.0, 0.1)
    g = [e for e in a.units(1) if e.card == "Giant"][0]
    assert g.target is not None and g.target.kind == "building"
    cage = [e for e in a.units(0) if e.kind == "building"][0]
    hp0 = cage.hps[0]
    a.run(1.0, 0.1)
    assert cage.hps[0] < hp0                                               # decays (and is hit)
    a.run(12.0, 0.1)
    assert any(e.spec.char == "GoblinBrawler" for e in a.units(0)) or not [e for e in a.units(1) if e.card == "Giant"]
    assert _arena_giant_vs("Goblin Cage").tower_dmg[0] < _arena_giant_vs(None).tower_dmg[0]


def test_sim_battle_ram_breaks_on_a_building_and_releases_barbarians():
    a = Arena(elixir=(10, 10))
    a.deploy_card(0, "Cannon", 14.0, 21.0, pay=False)
    a.deploy_card(1, "Battle Ram", 14.0, 15.0, pay=False)
    a.run(8.0, 0.1)
    assert not any(e.card == "Battle Ram" and e.spec.char == "BattleRam" for e in a.units(1))
    assert any(e.spec.char == "Barbarian" for e in a.units(1)) or a.killed_value[0] > 0


def test_sim_spawners_and_death_effects():
    a = Arena(elixir=(10, 10))
    a.deploy_card(0, "Furnace", 8.5, 26.0, pay=False)
    a.run(4.0, 0.1)
    assert any(e.spec.char == "FireSpirits" for e in a.units(0))            # Furnace: a troop that spawns Fire Spirits
    a = Arena(elixir=(10, 10))
    a.deploy_card(1, "Balloon", 3.0, 21.0, pay=False)
    a.run(0.1, 0.1)
    b = [e for e in a.units(1)][0]
    b.x, b.y = 3.0, 22.8                                                   # over our left tower (the drop itself is clamped to their half)
    b.hps = [1.0]
    a._hit_bodies(b, 5.0, 1, 0)
    a.run(4.0, 0.1)
    assert a.tower_dmg[0] > 0                                                # the Balloon's death bomb lands on the tower
    a = Arena(elixir=(10, 10))
    a.deploy_card(0, "Tombstone", 8.5, 20.0, pay=False)
    a.run(5.0, 0.1)
    assert any(e.spec.char == "Skeleton" for e in a.units(0))


def test_sim_spells_with_mechanics():
    for n in ("Lightning", "Freeze", "Tornado", "Graveyard", "Earthquake", "Void", "Vines", "Goblin Curse", "The Log", "Barbarian Barrel"):
        cs = C.card_spec(n, 11)
        assert cs is not None and cs.kind == "spell", n
        sp = cs.spell
        assert sp.dmg > 0 or sp.spawn or sp.stun_s > 0 or sp.pull > 0, n
    a = Arena(elixir=(10, 10))
    a.deploy_card(1, "Knight", 8.5, 12.0, pay=False)
    a.run(1.2, 0.1)
    k0 = [e for e in a.units(1) if e.card == "Knight"][0]
    a.deploy_card(0, "Freeze", k0.x, k0.y + 0.3, pay=False)
    a.run(1.5, 0.1)
    k = [e for e in a.units(1) if e.card == "Knight"][0]
    assert k.stun > 0


def test_every_card_has_a_simulator_spec_but_mirror():
    for n in FACTS:
        if n != "Mirror":
            assert C.card_spec(n, 4) is not None, n


# ------------------------------------------------------------------------------------------------ planner
def test_planner_puts_the_cage_on_a_pull_tile_against_a_crossing_giant():
    # 2026-11-27: the planner times its plays (WAIT includes 'the same play 1.5 / 3 s later'), so the Giant walks while it decides
    r = B.walk("planner", ["Goblin Cage", "Knight", "Archers", "Arrows"],
               lambda tt: [B.unit("Giant", 3.0, 15.8 + 0.75 * tt, "left", 7)], 7.0, secs=4.0, dt=0.25)
    assert r["card"] == "Goblin Cage" and r["t"] <= 3.0, r
    col, row = T.ref_to_tile(*r["to"])
    assert 17.0 <= row <= 22.5 and col <= 9.0, (col, row)


def test_planner_anywhere_cards_and_set_up_spells():
    s = B.state(60.0, 9.8, ["Goblin Barrel", "Skeletons", "Knight", "Archers"], [])
    out = planner.plan(s, KB, 1.0, {}, budget_ms=300)
    if out["action"] == "play" and out["card"] == "Goblin Barrel":
        assert T.ref_to_tile(*out["to_ref"])[1] <= 10.0
    s = B.state(60.0, 6.0, ["Freeze", "Giant", "Golem", "Lava Hound"], [B.unit("Knight", 3.0, 18.0, "left", 4)])
    assert planner.plan(s, KB, 1.0, {}, budget_ms=300).get("card") != "Freeze"      # no 4-elixir Freeze on a lone Knight


# ------------------------------------------------------------------------------------------------ coordinator: opening leak in non-draft matches
def test_non_draft_opening_at_the_cap_plays_a_light_troop_behind_the_tower():
    """Live 20261127-163128_m3 / m4: the round 8 opening hold sat at 10.0 elixir from ~6 s to 20.4 s (about 5 elixir leaked)."""
    mem = {}
    out = None
    for k in range(12):
        s = B.state(4.0 + 0.5 * k, 10.0, ["Giant", "Knight", "Arrows", "Musketeer"], [])
        s["opponent"] = {}
        out = advise.advise(s, KB, 1.0, mem)
        if out.get("action") == "play":
            break
    assert out["action"] == "play" and out["card"] in ("Knight", "Musketeer"), out.get("why")
    assert T.ref_to_tile(*out["to_ref"])[1] >= 24.0                         # behind the princess tower, nothing shown at the bridge
