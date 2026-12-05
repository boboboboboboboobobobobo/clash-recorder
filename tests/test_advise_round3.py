"""Round 3 of advise.py, built from notes/play_analysis.md (what the recorded matches showed): trusted drained flag, tower spells,
offensive Fireball, tank-aware defence, the tower tanking cheap groups, reserves, ghosts."""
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
LEFT_X, RIGHT_X = 170, 412


def state(elixir, names, enemies=(), opponent=None, t=100.0, friendly=(), towers=None):
    hand = [{"slot": i, "state": "card", "card": n} if n else {"slot": i, "state": "empty", "card": None}
            for i, n in enumerate(list(names) + [None] * (4 - len(names)))]
    tw = {"enemy_left": 1.0, "enemy_right": 1.0}
    tw.update(towers or {})
    return {"status": "ok", "in_match": True, "elixir": elixir, "t": t, "hand": hand, "window": WIN, "towers": tw,
            "enemy_units": list(enemies), "friendly_units": list(friendly),
            "opponent": opponent if opponent is not None else {"elixir_high": 8}}


def unit(kind, x, y, team="enemy", hp=1.0, **kw):
    return {"team": team, "x": x, "y": y, "hp": hp, "type": kind, **kw}


def run(s, mem=None):
    return advise.advise(s, KB, SCALE, mem)


def cards_of(a):
    return [p["card"] for p in a.get("plan", [])] if a["action"] == "play" else []


# ---- the opponent estimate: measured to over-count (notes/play_analysis.md finding 3)
def test_regen_total_matches_the_two_regeneration_phases():
    assert advise.regen_total(0) == 5.0
    assert advise.regen_total(28) == pytest.approx(15.0)                # 5 + 28 / 2.8
    assert advise.regen_total(140) == pytest.approx(5 + advise.DOUBLE_ELIXIR_S / 2.8 + (140 - advise.DOUBLE_ELIXIR_S) / 1.4)


def test_the_estimate_is_distrusted_when_deploys_exceed_what_they_could_afford():
    assert advise.opponent_estimate_trusted({"deploys_seen": 20}, 100.0)        # 40 elixir at 2 each, 40.7 possible
    assert not advise.opponent_estimate_trusted({"deploys_seen": 30}, 100.0)    # recorded matches: 77 deploys by 183 s
    assert advise.opponent_estimate_trusted({}, 100.0)                          # no deploy count: take the estimate as given


def test_drained_needs_a_consistent_estimate_or_a_fresh_big_typed_play():
    low = {"elixir_high": 2.0, "elixir_est": 1.0, "deploys_seen": 40}
    assert not advise.opponent_drained(low, 100.0)                              # over-counted: not drained
    assert advise.opponent_drained({**low, "deploys_seen": 10}, 100.0)
    assert advise.opponent_drained({**low, "last_deploy_cost": 5, "last_deploy_t": 96.0}, 100.0)   # they just paid a Giant
    assert not advise.opponent_drained({**low, "last_deploy_cost": 5, "last_deploy_t": 80.0}, 100.0)
    assert not advise.opponent_drained({"elixir_high": 6, "deploys_seen": 3}, 100.0)


def test_a_giant_is_not_thrown_at_six_elixir_on_an_inconsistent_drained_flag():
    """Finding 3: 21 of the 335 recorded plays were Giants at 5 elixir on `elixir_high <= 3`, a flag that was true 55-94 % of every match."""
    bad = {"elixir_high": 1.0, "elixir_est": 0.0, "deploys_seen": 50, "last_deploy_x": RIGHT_X, "last_deploy_cost": 2, "last_deploy_t": 60.0}
    a = run(state(6.0, ["Giant", "Archers", "Spear Goblins", "Knight"], opponent=bad))
    assert a["action"] == "hold"
    good = {**bad, "deploys_seen": 12}
    # round 5 (R4, deliberate): a Giant needs about 8 elixir even against a drained opponent (was 6): the test now has 8
    b = run(state(8.0, ["Giant", "Archers", "Spear Goblins", "Knight"], opponent=good))
    assert b["card"] == "Giant" and b["lane"] == "left"
    c = run(state(5.0, ["Giant", "Archers", "Spear Goblins", "Knight"], opponent=good))
    assert c["action"] != "play" or c["card"] != "Giant"                        # 5 elixir: the Giant would leave nothing


# ---- tower spells (a): numbers from cardstats with the crown-tower reduction
def test_tower_damage_of_the_spells_uses_the_crown_tower_reduction():
    # round 6 (deliberate): the 2026 per-card crown-tower values of data/cards_knowledge/spells_buildings.json replace the 2023 dataset x 30 % (97.5 / 43.2)
    assert advise.tower_spell_damage("Fireball") == pytest.approx(159.0)
    assert advise.tower_spell_damage("Arrows") == pytest.approx(75.0)


def avail_of(*names):
    return {n: {"cost": KB["cards"][n]["cost"], "name": n} for n in names}


def test_a_spell_finishes_a_tower_only_when_its_damage_is_enough():
    fb = advise.tower_spell_choice(0.07, avail_of("Fireball"), 0, False, 8.0, 3.0)     # 122 hp left, Fireball 159 (2026 data) + one bar pixel
    assert fb and fb["card"] == "Fireball" and fb["kind"] == "finish"
    assert advise.tower_spell_choice(0.12, avail_of("Fireball"), 0, False, 8.0, 3.0) is None       # 210 hp: a Fireball would be a waste
    assert advise.tower_spell_choice(0.09, avail_of("Arrows"), 0, False, 8.0, 3.0) is None          # 157 hp, Arrows do 75 (was 43 and 0.05): no
    ar = advise.tower_spell_choice(0.03, avail_of("Arrows"), 0, False, 8.0, 3.0)
    assert ar and ar["card"] == "Arrows" and ar["kind"] == "finish"


def test_the_cheaper_spell_is_taken_when_both_finish():
    ch = advise.tower_spell_choice(0.02, avail_of("Fireball", "Arrows"), 0, False, 8.0, 3.0)
    assert ch["card"] == "Arrows"                                                # 3 elixir beats 4 when 75 hp is enough


def test_spell_plus_follow_up_needs_units_at_the_tower():
    assert advise.tower_spell_choice(0.15, avail_of("Fireball"), 0, False, 8.0, 3.0) is None
    ch = advise.tower_spell_choice(0.15, avail_of("Fireball"), 1, False, 8.0, 3.0)  # 262 hp <= 159 + 60 dps * 3 s = 339
    assert ch and ch["kind"] == "follow-up"
    assert advise.tower_spell_choice(0.4, avail_of("Fireball"), 1, False, 8.0, 3.0) is None


def test_chip_needs_a_drained_opponent_and_elixir_to_spare():
    assert advise.tower_spell_choice(0.15, avail_of("Fireball"), 0, True, 8.0, 3.0)["kind"] == "chip"
    assert advise.tower_spell_choice(0.15, avail_of("Fireball"), 0, False, 8.0, 3.0) is None
    assert advise.tower_spell_choice(0.15, avail_of("Fireball"), 0, True, 6.0, 3.0) is None      # 6 - 4 < the reserve of 3
    assert advise.tower_spell_choice(0.3, avail_of("Fireball"), 0, True, 9.0, 3.0) is None       # 525 hp is more than 3 spells (3 x 159 = 477; was 0.25 and 292)


def test_advise_throws_the_fireball_at_the_weak_tower():
    s = state(6.0, ["Knight", "Fireball", "Archers", "Arrows"], towers={"enemy_right": 0.07})
    a = run(s)
    assert a["card"] == "Fireball" and a["lane"] == "right" and "finish" in a["why"]
    tx, ty = advise.ENEMY_TOWER_XY["right"]
    assert a["to_ref"] == [round(tx), round(ty)]
    s["towers"]["enemy_right"] = 0.5
    assert run(s)["action"] == "hold"


def test_advise_follow_up_uses_a_friendly_unit_standing_at_their_tower():
    near = unit(None, 180, 215, team="friendly", hp=0.8)
    s = state(6.0, ["Knight", "Fireball", "Archers", "Arrows"], towers={"enemy_left": 0.15}, friendly=[near])
    a = run(s)
    assert a["card"] == "Fireball" and a["lane"] == "left" and "follow-up" in a["why"]
    far = unit(None, 180, 480, team="friendly", hp=0.8)
    s["friendly_units"] = [far]
    assert run(s)["action"] == "hold"


def test_advise_chips_the_tower_only_while_the_drained_flag_is_believable():
    s = state(8.0, ["Knight", "Fireball", "Archers", "Arrows"], towers={"enemy_left": 0.14},
              opponent={"elixir_high": 2.0, "elixir_est": 1.0, "deploys_seen": 8})
    a = run(s)
    assert a["card"] == "Fireball" and "chip" in a["why"]
    s["opponent"]["deploys_seen"] = 60
    assert run(s).get("card") != "Fireball"


# ---- offensive Fireball on a clump (a)
def test_fireball_on_a_musketeer_with_support_behind_a_tank_wins_the_trade():
    clump = [unit("Musketeer", 196, 250), unit("Archers", 170, 262), unit("Archers", 184, 270)]
    a = run(state(7.0, ["Fireball", "Knight", "Archers", "Spear Goblins"], clump))
    assert a["card"] == "Fireball" and "trade" in a["why"] and a["aim"]["killed"] >= 2
    assert a["aim"]["value"] >= 4 + advise.OFFENCE_SPELL_MARGIN
    assert a["to_ref"][1] < advise.ARROW_Y                                       # aimed at their side


def test_fireball_is_not_thrown_at_a_lone_tank_or_a_skeleton_trio():
    giant = [unit("Giant", 200, 250)]
    assert run(state(7.0, ["Fireball", "Knight", "Archers", "Spear Goblins"], giant)).get("card") != "Fireball"
    skel = [unit("Skeletons", 200, 250), unit("Skeletons", 210, 255), unit("Skeletons", 190, 258)]
    assert run(state(7.0, ["Fireball", "Knight", "Archers", "Spear Goblins"], skel)).get("card") != "Fireball"


def test_offensive_fireball_keeps_two_elixir_back():
    clump = [unit("Musketeer", 196, 250), unit("Archers", 170, 262), unit("Archers", 184, 270)]
    assert run(state(5.0, ["Fireball", "Knight", "Archers", "Spear Goblins"], clump)).get("card") != "Fireball"


# ---- defence (b)
def test_a_giant_with_skeletons_around_it_is_answered_as_a_tank_by_the_fastest_killer():
    group = [unit("Giant", RIGHT_X, 395), unit("Skeletons", RIGHT_X - 20, 400), unit("Skeletons", RIGHT_X + 20, 402),
             unit("Skeletons", RIGHT_X, 410)]
    a = run(state(8.0, ["Knight", "Mini P.E.K.K.A", "Spear Goblins", "Fireball"], group))
    assert a["action"] == "play" and a["card"] == "Mini P.E.K.K.A" and "Giant" in a["why"]    # not the Knight for the "swarm"


def test_a_tank_is_met_at_the_river_not_before():
    early = [unit("Giant", RIGHT_X, 345)]
    a = run(state(8.0, ["Knight", "Mini P.E.K.K.A", "Spear Goblins", "Arrows"], early))
    assert a["action"] == "hold" and "river" in a["why"]
    at_river = [unit("Giant", RIGHT_X, 380)]
    b = run(state(8.0, ["Knight", "Mini P.E.K.K.A", "Spear Goblins", "Arrows"], at_river))
    assert b["action"] == "play" and b["card"] == "Mini P.E.K.K.A"


def test_a_cheap_group_is_left_to_a_healthy_tower_then_answered_after_the_patience():
    mem: dict = {}
    skel = [unit("Skeletons", RIGHT_X, 345), unit("Skeletons", RIGHT_X + 15, 350), unit("Skeletons", RIGHT_X - 15, 352)]
    tw = {"your_right": 0.95}
    s = state(6.0, ["Knight", "Archers", "Spear Goblins", "Fireball"], skel, t=100.0, towers=tw)
    a = run(s, mem)
    assert a["action"] == "hold" and "tank it" in a["why"]
    s["t"] = 102.0
    assert run(s, mem)["action"] == "hold"
    s["t"] = 104.5
    assert run(s, mem)["action"] == "play"                                       # still alive after 4 s: answer


def test_the_tower_does_not_tank_when_it_is_hurt_when_we_are_at_the_cap_or_for_a_valuable_group():
    skel = [unit("Skeletons", RIGHT_X, 345), unit("Skeletons", RIGHT_X + 15, 350), unit("Skeletons", RIGHT_X - 15, 352)]
    hurt = state(6.0, ["Knight", "Archers", "Spear Goblins", "Fireball"], skel, towers={"your_right": 0.5})
    assert run(hurt)["action"] == "play"
    cap = state(9.8, ["Knight", "Archers", "Spear Goblins", "Fireball"], skel, towers={"your_right": 0.95})
    assert run(cap)["action"] == "play"
    archers = [unit("Archers", RIGHT_X, 345), unit("Archers", RIGHT_X + 15, 350)]      # worth 3 elixir
    assert run(state(6.0, ["Knight", "Archers", "Spear Goblins", "Fireball"], archers, towers={"your_right": 0.95}))["action"] == "play"


def test_arrows_on_a_skeleton_clump_must_win_the_trade_when_the_tower_is_healthy():
    skel = [unit("Skeletons", RIGHT_X + dx, 350 + dy) for dx, dy in ((0, 0), (10, 4), (-10, 6), (4, 12))]
    healthy = state(5.0, ["Arrows", "Knight", "Archers", "Spear Goblins"], skel, towers={"your_right": 0.9})
    healthy["t"] = 100.0
    mem = {"tower_wait": {"right": 90.0}}                                        # patience already used
    assert run(healthy, mem).get("card") != "Arrows"                             # 4 Skeletons are worth 1.3 elixir
    hurt = state(6.0, ["Arrows", "Knight", "Archers", "Spear Goblins"], skel, towers={"your_right": 0.4})   # round 5 (R1): 6, the spell keeps 3
    assert run(hurt, {}).get("card") == "Arrows"


# ---- ghosts
def test_a_typed_unit_that_has_not_moved_for_20_seconds_on_their_side_is_a_ghost():
    ghost = unit("Giant", 154, 159, still_s=60.0)
    assert advise.is_ghost(ghost)
    assert not advise.is_ghost(unit("Giant", 154, 159, still_s=5.0))
    assert not advise.is_ghost(unit("Cannon", 154, 300, still_s=60.0))          # buildings stand still for a living
    assert not advise.is_ghost(unit("Giant", 200, 400, still_s=60.0))           # past the river: not a ghost (it may be waiting at our tower)
    s = state(7.0, ["Knight", "Archers", "Spear Goblins", "Arrows"], [ghost], t=100.0)
    assert run(s)["action"] == "hold"
    s2 = state(7.0, ["Knight", "Archers", "Spear Goblins", "Arrows"], [unit("Giant", 154, 159, still_s=1.0)], t=100.0)
    assert run(s2)["action"] == "play"                                           # a real Giant building a push is pressured


# ---- reserves (c)
def test_pressure_plays_keep_the_defensive_reserve():
    opp = {"elixir_high": 6, "last_deploy_t": 38.5, "last_deploy_x": 420, "last_deploy_cost": 5}
    s = state(5.0, ["Knight", "Archers", "Musketeer", "Arrows"], opponent=opp, t=40.0)
    assert run(s)["action"] == "hold"                                            # 5 - 3 = 2 < 3 kept back
    s["elixir"] = 6.0
    assert run(s)["action"] == "play"
    s["opponent"] = {**opp, "cycle": {"verdict": "risky"}}
    assert run(s)["action"] == "hold"                                            # risky cycle: 4 kept back


def test_the_patience_window_restarts_for_a_new_group():
    mem = {"tower_wait": {"right": 50.0}}                                       # an old, long gone group
    skel = [unit("Skeletons", RIGHT_X, 345), unit("Skeletons", RIGHT_X + 15, 350), unit("Skeletons", RIGHT_X - 15, 352)]
    s = state(6.0, ["Knight", "Archers", "Spear Goblins", "Fireball"], [], t=100.0, towers={"your_right": 0.95})
    run(s, mem)                                                                  # empty board: the stale entry is dropped
    assert "right" not in mem["tower_wait"]
    s["enemy_units"] = skel
    assert run(s, mem)["action"] == "hold"                                       # a fresh 4 s window, not an instant answer
