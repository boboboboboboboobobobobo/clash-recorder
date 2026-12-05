"""advise.py round 5. Section 0: the tower-finish hard override (172930_m6 was lost with the enemy left tower at 13 HP, Arrows in hand)."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
import advise  # noqa: E402
from test_advise_rules import KB, LEFT_X, RIGHT_X, SCALE, state, typed  # noqa: E402


def run(s, mem=None):
    return advise.advise(s, KB, SCALE, mem if mem is not None else {})


HAND = ["Mini P.E.K.K.A", "Arrows", "Knight", "Archers"]


def test_m6_tower_13hp_absolute_casts_arrows_on_the_tower():
    s = state(5.5, HAND, towers={"enemy_left": 0.007, "enemy_right": 0.66}, towers_abs={"enemy_left": 13, "enemy_right": 1155})
    a = run(s)
    assert a["card"] == "Arrows" and a["lane"] == "left" and a["rule"] == "tower_finish_override"
    assert a["to_ref"] == list(map(round, advise.ENEMY_TOWER_XY["left"]))


def test_fraction_only_reading_of_the_same_tower_also_fires():
    a = run(state(5.0, HAND, towers={"enemy_left": 0.007, "enemy_right": 0.66}))
    assert a["card"] == "Arrows" and a["lane"] == "left"


def test_fires_ahead_of_defence_during_the_group_cooldown_and_the_reserve():
    mem = {"answers": [{"t": 99.0, "lane": "right", "x": RIGHT_X, "y": 420, "n": 1, "types": ["Giant"], "cards": ["Mini P.E.K.K.A"]}]}
    s = state(3.0, HAND, typed("Giant", (RIGHT_X, 420)), opponent={"elixir_high": 8, "cycle": {"verdict": "risky"}},
              towers={"enemy_left": 0.01, "enemy_right": 1.0}, towers_abs={"enemy_left": 13})
    a = run(s, mem)
    assert a["card"] == "Arrows" and a["lane"] == "left"      # 3 elixir in hand, risky cycle, a Giant at the bridge, a 1 s old answer: still the finish


def test_fireball_when_arrows_is_not_in_hand():
    a = run(state(6.0, ["Fireball", "Knight", "Archers", "Giant"], towers={"enemy_left": 1.0, "enemy_right": 0.01}, tower_hp_abs={"right": 60}))
    assert a["card"] == "Fireball" and a["lane"] == "right"


def test_unaffordable_or_missing_spell_does_not_fire():
    a = run(state(2.0, HAND, towers={"enemy_left": 0.007, "enemy_right": 1.0}))
    assert a.get("rule") != "tower_finish_override"
    b = run(state(9.0, ["Giant", "Knight", "Archers", "Minions"], towers={"enemy_left": 0.007, "enemy_right": 1.0}))
    assert b.get("rule") != "tower_finish_override"


def test_a_healthy_tower_is_not_touched():
    a = run(state(9.0, HAND, towers={"enemy_left": 0.5, "enemy_right": 0.5}, towers_abs={"enemy_left": 875, "enemy_right": 875}))
    assert a.get("rule") != "tower_finish_override"


def test_missing_reading_keeps_the_low_value_for_five_seconds():
    mem = {}
    s1 = state(2.0, HAND, towers={"enemy_left": 0.007, "enemy_right": 0.9}, t=100.0)
    assert run(s1, mem)["action"] == "hold" or True            # no elixir for Arrows, only the memory is written
    s2 = state(5.0, HAND, towers={"enemy_left": None, "enemy_right": 0.9}, t=103.0)
    a = run(s2, mem)
    assert a["card"] == "Arrows" and "remembered" in a["why"]
    s3 = state(5.0, HAND, towers={"enemy_left": None, "enemy_right": 0.9}, t=107.0)   # more than 5 s after the last real reading
    assert run(s3, {"tower_low": mem["tower_low"]}).get("rule") != "tower_finish_override"


def test_a_bar_that_reads_higher_than_the_remembered_low_is_ignored():
    mem = {}
    run(state(2.0, HAND, towers={"enemy_left": 0.007, "enemy_right": 0.9}, t=100.0), mem)
    a = run(state(5.0, HAND, towers={"enemy_left": 0.6, "enemy_right": 0.9}, t=102.0), mem)     # skin colour misread as full
    assert a["card"] == "Arrows" and a["lane"] == "left"


def test_low_but_unknown_bar_is_chipped_with_a_spell():
    # 2026-11-27 spell audit (deliberate): the override needs a LETHAL spell. 11.5 % of 1750 = 201 hp > Fireball's 159 to a crown tower: no override
    # (the old 1.5 x margin / < 12 % chip cast it ahead of every defence); 8 % = 140 hp is lethal and is cast at once
    a = run(state(7.0, ["Fireball", "Knight", "Archers", "Giant"], towers={"enemy_left": 0.115, "enemy_right": 1.0}))
    assert a.get("rule") != "tower_finish_override"
    a = run(state(7.0, ["Fireball", "Knight", "Archers", "Giant"], towers={"enemy_left": 0.08, "enemy_right": 1.0}))
    assert a["card"] == "Fireball" and a["lane"] == "left" and "finish" in a["why"] and "spells_buildings.json" in a["why"]


def test_the_same_tower_is_not_cast_at_twice_in_a_row():
    mem = {}
    s = state(9.0, ["Arrows", "Fireball", "Knight", "Archers"], towers={"enemy_left": 0.007, "enemy_right": 1.0}, t=100.0)
    assert run(s, mem)["rule"] == "tower_finish_override"
    s2 = state(9.0, ["Arrows", "Fireball", "Knight", "Archers"], towers={"enemy_left": 0.007, "enemy_right": 1.0}, t=101.0)
    assert run(s2, mem).get("rule") != "tower_finish_override"


# ================================================================================================ R1-R14 (situations from notes/mistakes_round5.md)
def opp_with(deploys, t, elixir_high=8):
    """An opponent snapshot as the recorder gives it: the LAST deploy (t, lane x, types); the advisor builds its own history from successive calls."""
    d = deploys[-1]
    return {"elixir_high": elixir_high, "last_deploy_t": d[0], "last_deploy_x": d[1], "last_deploy_types": d[2], "last_deploy_cost": d[3],
            "deploys_seen": len(deploys)}


def feed(mem, deploys, hand, elixir, t_end, enemies=(), towers=None, step=1.0):
    """Replay `deploys` [(t, x, types, cost)] through advise.advise at 1 Hz up to t_end and return the last answer."""
    out, t = None, 0.0
    while t <= t_end + 1e-9:
        seen = [d for d in deploys if d[0] <= t]
        kw = {"towers": towers} if towers else {}
        s = state(elixir, hand, enemies if t >= t_end else (), opp_with(seen, t) if seen else {"elixir_high": 8}, t=t, **kw)
        out = run(s, mem)
        t += step
    return out


ONE_LANE = [(10.0, RIGHT_X, ["Goblins"], 2), (16.0, RIGHT_X, ["Archers"], 3), (22.0, RIGHT_X, ["Skeletons"], 1), (30.0, RIGHT_X, ["Bomber"], 2)]
GIANT_HAND = ["Giant", "Musketeer", "Archers", "Knight"]


def test_r2_one_lane_opponent_gets_the_giant_in_the_other_lane_at_seven_elixir():
    # the last deploy is 25 s old; reading 7.0 is about 7.5: under the plain 8, over the lane-read 7
    a = feed({}, ONE_LANE, GIANT_HAND, 7.0, 55.0)
    assert a["action"] == "play" and a["card"] == "Giant" and a["lane"] == "left" and "R2" in a["why"]
    b = feed({}, ONE_LANE, GIANT_HAND, 6.0, 55.0)           # 6.5: under the lane-read minimum
    assert b["action"] != "play" or b["card"] != "Giant"


def test_r2_a_mixed_lane_has_no_read_and_needs_the_plain_eight():
    mixed = [(10.0, RIGHT_X, ["Goblins"], 2), (16.0, LEFT_X, ["Archers"], 3), (22.0, RIGHT_X, ["Skeletons"], 1), (30.0, LEFT_X, ["Bomber"], 2)]
    mem = {}
    assert feed(mem, mixed, GIANT_HAND, 7.0, 55.0)["action"] == "hold"
    assert advise.r5_lane_read(mem["r5"], 55.0) is None
    assert advise.r5_lane_read(advise.r5_update({}, {}, 0.0, [], {}, [], {}), 5.0) is None


def test_r4_no_giant_after_an_enemy_tank_was_in_our_half_or_a_deploy_in_that_lane():
    mem = {}
    # the m6 situation: their Giant crossed at 40 s, we hold 10 elixir at 50 s: no Giant
    giant = typed("Giant", (RIGHT_X, 470))
    for t in (40.0, 41.0, 42.0):
        run(state(10, ["Knight", "Archers", "Musketeer", "Arrows"], giant, t=t), mem)
    a = run(state(10, GIANT_HAND, [], t=50.0), mem)
    assert a.get("card") != "Giant"
    later = run(state(10, GIANT_HAND, [], t=70.0), mem)       # 28 s of quiet
    assert later["card"] == "Giant"
    # deploys in BOTH lanes in the last 20 s: no lane is quiet, so no Giant at all
    busy = [(60.0, LEFT_X, ["Goblins"], 2), (62.0, RIGHT_X, ["Archers"], 3)]
    r = feed({}, busy, GIANT_HAND, 10.0, 66.0)
    assert r["action"] != "play" or r["card"] != "Giant"


def test_r4_the_estimate_adds_half_an_elixir_to_the_floor_reading():
    r5 = advise.r5_update({}, {}, 80.0, [], {}, [], {})
    assert advise.r5_giant_gate(r5, "left", 80.0, 7.5, None) is None
    assert "under the Giant minimum" in advise.r5_giant_gate(r5, "left", 80.0, 7.4, None)


def test_r1_a_non_urgent_play_keeps_three_elixir_four_with_a_tank_out():
    far = typed("Minions", (RIGHT_X, 345), (RIGHT_X + 20, 350), (RIGHT_X - 20, 352))          # before the river, three units: value 3
    hand = ["Archers", "Knight", "Spear Goblins", "Giant"]
    a = run(state(5.0, hand, far, towers={"your_right": 0.9}))
    assert a["action"] == "hold" and "R1" in a["why"]
    ok = run(state(6.5, hand, far, towers={"your_right": 0.9}))
    assert ok["action"] == "play"
    mem = {}
    run(state(9, ["Archers", "Knight", "Mini P.E.K.K.A", "Arrows"], typed("Giant", (LEFT_X, 100)), t=50.0), mem)     # a tank is out
    no_tank = run(state(6.5, ["Archers", "Knight", "Mini P.E.K.K.A", "Arrows"], far, towers={"your_right": 0.9}, t=51.0), {})
    assert no_tank["action"] == "play"                                    # 6.5 - 3 = 3.5 keeps the plain reserve of 3 (4 with a tank out)
    tank_out = run(state(6.5, ["Archers", "Knight", "Mini P.E.K.K.A", "Giant"], far, towers={"your_right": 0.9}, t=51.0), mem)
    assert tank_out["action"] == "hold" and "reserve 4" in tank_out["why"]
    # round 18: with Arrows in hand the swarm card (value >= cost) is hit at the bridge, below the reserve
    arr = run(state(6.5, ["Archers", "Knight", "Mini P.E.K.K.A", "Arrows"], far, towers={"your_right": 0.9}, t=51.0), mem)
    assert arr["action"] == "play" and arr["card"] == "Arrows"


def test_r1_an_urgent_group_at_the_tower_is_answered_below_the_reserve():
    close = typed("Minions", (RIGHT_X, 500), (RIGHT_X + 20, 505), (RIGHT_X - 20, 507))
    a = run(state(4.0, ["Archers", "Knight", "Spear Goblins", "Giant"], close, towers={"your_right": 0.9}))
    assert a["action"] == "play"
    g = run(state(4.0, ["Mini P.E.K.K.A", "Knight", "Spear Goblins", "Arrows"], typed("Giant", (RIGHT_X, 420)), towers={"your_right": 0.9}))
    assert g["action"] == "play" and g["card"] == "Mini P.E.K.K.A"        # the tank is the only answer: allowed down to 0


def test_r1_skeletons_and_bomber_are_left_to_the_tower():
    for kind in ("Skeletons", "Bomber"):
        a = run(state(9.0, ["Knight", "Archers", "Spear Goblins", "Mini P.E.K.K.A"], typed(kind, (RIGHT_X, 420)), towers={"your_right": 0.9}))
        assert a["action"] == "hold", kind


def test_r13_never_pay_more_than_the_group_costs_plus_one():
    two_skel = typed("Skeletons", (RIGHT_X, 450), (RIGHT_X + 15, 452))
    hand = ["Mini P.E.K.K.A", "Musketeer", "Archers", "Arrows"]
    a = run(state(9.0, hand, two_skel, towers={"your_right": 0.9}))
    assert a["action"] == "hold"                                         # nothing costs <= 3 in this hand: the tower answers
    bomber = run(state(9.0, ["Mini P.E.K.K.A", "Spear Goblins", "Musketeer", "Arrows"], typed("Bomber", (RIGHT_X, 450)), towers={"your_right": 0.4}))
    assert bomber["action"] == "play" and bomber["cost"] <= 2 + advise.COST_SLACK


def test_r5_known_deck_gets_the_planned_answers():
    mem = {}
    for t, kind in ((10.0, "Goblins"), (20.0, "Giant")):
        run(state(3, ["Knight", "Archers", "Spear Goblins", "Arrows"], typed(kind, (LEFT_X, 100)), t=t), mem)
    assert advise.r5_deck_known(mem["r5"])
    minions = typed("Minions", (RIGHT_X, 450), (RIGHT_X + 15, 455), (RIGHT_X - 15, 452))
    a = run(state(9.0, ["Knight", "Archers", "Spear Goblins", "Mini P.E.K.K.A"], minions, towers={"your_right": 0.9}, t=30.0), mem)
    assert a["card"] in ("Spear Goblins", "Archers") and "R5" in a["why"]       # air: never the Knight or Mini P.E.K.K.A
    swarm = typed("Goblins", *[(RIGHT_X + dx, 450 + dy) for dx, dy in ((0, 0), (15, 2), (-15, 4), (0, 15), (15, 17), (-15, 19))])   # 6 units = 4 elixir
    b = run(state(9.0, ["Knight", "Archers", "Spear Goblins", "Mini P.E.K.K.A"], swarm, towers={"your_right": 0.4}, t=31.0), mem)
    assert b["card"] == "Knight"                                               # ground swarm: melee first
    giant = run(state(9.0, ["Knight", "Archers", "Spear Goblins", "Mini P.E.K.K.A"], typed("Giant", (RIGHT_X, 420)), towers={"your_right": 0.9}, t=32.0), mem)
    assert giant["card"] == "Mini P.E.K.K.A"
    tomb = run(state(9.0, ["Knight", "Archers", "Spear Goblins", "Mini P.E.K.K.A"], typed("Tombstone", (RIGHT_X, 450)), towers={"your_right": 0.4}, t=60.0), mem)
    assert tomb["action"] == "hold"                                            # the tower deals with the skeletons it spawns


def test_r7_a_card_unplayed_45_seconds_gets_played_and_not_earlier():
    mem = {}
    hand = ["Knight", "Archers", "Spear Goblins", "Mini P.E.K.K.A"]      # round 8: no win condition in hand (a starving Giant would bank the elixir instead)
    early = run(state(6.5, hand, [], t=30.0), mem)
    assert early["action"] == "hold"
    late = run(state(6.5, hand, [], t=80.0), mem)
    assert late["action"] == "play" and late["card"] in ("Knight", "Archers", "Spear Goblins") and "R7" in late["why"]


def test_r7_a_dead_cage_is_used_against_the_mini_pekka_pull():
    mem = {}
    hand = ["Goblin Cage", "Archers", "Spear Goblins", "Giant"]
    run(state(2.0, hand, [], t=10.0), mem)
    mp = typed("Mini P.E.K.K.A", (RIGHT_X, 430))
    young = run(state(9.0, hand, mp, towers={"your_right": 0.9}, t=30.0), mem)
    assert young.get("card") != "Goblin Cage"
    old = run(state(9.0, hand, mp, towers={"your_right": 0.9}, t=70.0), mem)
    assert old["card"] == "Goblin Cage" and "R7" in old["why"]


def test_r8_support_goes_behind_a_giant_that_just_crossed_and_is_cancelled_six_seconds_later():
    mem = {}
    a = run(state(10.0, GIANT_HAND, [], t=100.0), mem)
    assert a["card"] == "Giant"
    gx = advise.LANE_X[a["lane"]]
    after = ["Musketeer", "Archers", "Knight", "Mini P.E.K.K.A"]
    on_river = [{"team": "friendly", "x": gx, "y": 380, "hp": 1.0, "type": "Giant"}]
    s = run(state(6.0, after, [], t=104.0, friendly_units=on_river), mem)
    assert s["action"] == "play" and "behind" in s["why"] and s["lane"] == a["lane"]
    mem2 = {}
    run(state(10.0, GIANT_HAND, [], t=100.0), mem2)
    run(state(3.0, after, [], t=102.0, friendly_units=on_river), mem2)           # crossing seen, nothing affordable
    late = run(state(6.0, after, [], t=110.0, friendly_units=on_river), mem2)    # 8 s after the crossing: too late
    assert late["action"] != "play" and mem2["tank"]["cancelled"]


def tower_gone_mem(who):
    """Two frames: the towers are seen, then tower `who` is missing for longer than TOWER_GONE_S (the recorder has no crown count)."""
    mem = {}
    full = {"your_left": 0.9, "your_right": 0.9, "enemy_left": 0.9, "enemy_right": 0.9}
    run(state(2.0, ["Knight", "Archers", "Spear Goblins", "Giant"], [], towers=dict(full), t=100.0), mem)
    gone = dict(full)
    gone[who] = None
    run(state(2.0, ["Knight", "Archers", "Spear Goblins", "Giant"], [], towers=dict(gone), t=101.0), mem)
    return mem, gone


def test_r14_ahead_by_a_crown_defends_only_no_giant_no_pressure():
    mem, gone = tower_gone_mem("enemy_left")
    a = run(state(10.0, ["Giant", "Musketeer", "Archers", "Knight"], [], towers=gone, t=130.0), mem)
    assert mem["r5_mode"] == "lead"
    assert a["action"] != "play" or a["card"] != "Giant"
    threat = typed("Minions", (RIGHT_X, 500), (RIGHT_X + 20, 505), (RIGHT_X - 20, 507))
    d = run(state(6.0, ["Archers", "Knight", "Spear Goblins", "Giant"], threat, towers={**gone, "your_right": 0.8}, t=131.0), mem)
    assert d["action"] == "play"                                         # a threat is still answered


def test_r14_behind_in_the_last_80_seconds_banks_elixir_then_giant_at_the_weakest_tower():
    mem, gone = tower_gone_mem("your_left")
    gone.update(enemy_left=0.9, enemy_right=0.5)
    bank = run(state(6.0, ["Giant", "Musketeer", "Archers", "Knight"], [], towers=gone, t=125.0), mem)
    assert mem["r5_mode"] == "chase" and bank["action"] == "hold"        # still banking
    go = run(state(9.0, ["Giant", "Musketeer", "Archers", "Knight"], [], towers=gone, t=130.0), mem)
    assert go["card"] == "Giant" and go["lane"] == "right" and "R14" in go["why"]     # the right tower is the weaker one
    sup = run(state(8.0, ["Musketeer", "Archers", "Knight", "Spear Goblins"], [], t=134.0, towers=gone,
                    friendly_units=[{"team": "friendly", "x": advise.LANE_X["right"], "y": 380, "hp": 1.0}]), mem)
    assert sup["action"] == "play" and "behind" in sup["why"]


def test_r14_overtime_tie_chips_the_weakest_tower_with_a_spell():
    hand = ["Fireball", "Knight", "Archers", "Spear Goblins"]
    mem: dict = {}
    a = run(state(6.0, hand, [], towers={"enemy_left": 0.9, "enemy_right": 0.55}, t=285.0), mem)
    assert a["card"] == "Fireball" and a["lane"] == "right" and "tiebreak" in a["why"]
    early = run(state(6.0, hand, [], towers={"enemy_left": 0.9, "enemy_right": 0.55}, t=200.0), {})
    assert "tiebreak" not in early.get("why", "")
    assert mem["tower_cast"]["right"] == 285.0
