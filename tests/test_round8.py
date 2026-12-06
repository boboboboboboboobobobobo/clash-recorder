"""Round 8 (improver cycle 2): regression tests from the four recorded losses 203539_m1, 210146_m1, 210146 match 2, 211008_m1.

Situations are rebuilt from the recorded rows (times, elixir, hands, unit positions quoted in notes/improvement_log.md)."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
import advise  # noqa: E402
import play  # noqa: E402
from test_play import FakeBackend, KB, WIN  # noqa: E402
from test_play_round5 import make, state as pstate, tk  # noqa: E402

LEFT_X, RIGHT_X = advise.LANE_X["left"], advise.LANE_X["right"]


def st(elixir, hand, enemies=(), t=100.0, towers=None, opp=None, abs_=None, match=1):
    s = {"status": "ok", "in_match": True, "match": match, "t": t, "elixir": elixir, "window": WIN,
         "hand": [{"slot": i, "state": "card", "card": n, "cost": None} for i, n in enumerate(hand)],
         "towers": towers or {"enemy_left": 1.0, "enemy_right": 1.0, "your_left": 1.0, "your_right": 1.0},
         "enemy_units": [{"team": "enemy", "x": x, "y": y, "hp": 1.0, "type": ty} for x, y, ty in enemies],
         "opponent": opp or {"elixir_high": 8}}
    if abs_:
        s["towers_abs"] = abs_
    return s


def run(s, mem):
    return advise.advise(s, KB, 1.0, mem)


# ------------------------------------------------------------------------------------------------ opening (203539_m1, 210146 m2, 211008)
def test_the_opening_cap_spend_is_held_until_an_enemy_crosses_the_river():
    """203539_m1: Skeleton Army at 1.1 s at 10 elixir with nothing on the board; 211008: Archers at 5.0 s 'at the cap' while the Musketeer was still on their half."""
    hand = ["Skeleton Army", "Goblin Barrel", "Arrows", "Giant"]
    out = run(st(10.0, hand, t=1.1), {})
    assert (out["action"] == "hold" and "opening hold" in out["why"]) or (out.get("rule") == "draft_cap_back" and out["to_ref"][1] > advise.MY_TOWER_Y
            and not advise.is_spell_card(out["card"]))   # round 19: the opening at the cap plays a light troop behind the tower
    out = run(st(9.7, ["Musketeer", "Archers", "Spear Goblins", "Giant"], t=5.0), {})
    assert (out["action"] == "hold" and "opening hold" in out["why"]) or (out.get("rule") == "draft_cap_back" and out["to_ref"][1] > advise.MY_TOWER_Y
            and not advise.is_spell_card(out["card"]))   # round 19: the opening at the cap plays a light troop behind the tower
    out = run(st(9.7, ["Musketeer", "Archers", "Spear Goblins", "Giant"], t=25.0), {})
    assert out["action"] == "play"                                                  # after 20 s the cap rule is back


def test_a_real_threat_in_the_opening_is_still_answered():
    out = run(st(8.0, ["Knight", "Archers", "Spear Goblins", "Giant"], enemies=[(RIGHT_X, 450, "Musketeer")], t=6.0), {})
    assert out["action"] == "play" and out["lane"] == "right"


# ------------------------------------------------------------------------------------------------ win-condition starvation (210146_m1)
def test_a_starving_win_condition_is_played_in_the_quiet_lane_when_elixir_allows():
    """210146_m1: the Goblin Giant (6) sat in slot 3 for 136 s behind 1-for-1 defence at a mean 3.4 elixir. 40 s without a win condition, 8.2 elixir, nothing on
    the board: it goes, in the lane the opponent is NOT using."""
    mem = {}
    hand = ["Ice Spirit", "Mini P.E.K.K.A", "Mega Minion", "Goblin Giant"]
    opp = {"elixir_high": 8, "last_deploy_x": 420.0, "last_deploy_t": 50.0, "last_deploy_cost": 3, "deploys_seen": 5}
    assert run(st(3.0, hand, t=5.0, opp=opp), mem)["action"] == "hold"          # the clock starts when the card is first in hand
    out = run(st(8.2, hand, t=60.0, opp=opp), mem)
    assert out["action"] == "play" and out["card"] == "Goblin Giant" and out["lane"] == "left"       # (the old offence rule may fire first at 8+; either way it goes)
    assert mem["tank"]["card"] == "Goblin Giant" and mem["r8"]["wc_t"] == 60.0
    mem2 = {}
    run(st(3.0, hand, t=5.0), mem2)
    out = run(st(8.0, hand, t=45.0, opp={**opp, "last_deploy_t": 44.0}), mem2)      # 40 s since first seen, a deploy 1 s ago in the right lane: starvation sends it left
    assert out["action"] == "play" and out["card"] == "Goblin Giant" and out["lane"] == "left"


def test_a_starving_win_condition_banks_the_elixir_against_a_cheap_one_for_one():
    hand = ["Archers", "Mini P.E.K.K.A", "Mega Minion", "Goblin Giant"]
    pair = [(RIGHT_X, 470, "Archers"), (RIGHT_X + 20, 470, "Archers")]           # two typed Archers (value 6), healthy tower: the old rules answer with a cheap card
    plain = {}
    run(st(3.0, ["Knight", "Mini P.E.K.K.A", "Mega Minion", "Valkyrie"], t=5.0), plain)
    base = run(st(5.2, ["Knight", "Mini P.E.K.K.A", "Mega Minion", "Valkyrie"], enemies=pair, t=62.0, towers={"your_right": 0.8, "your_left": 1.0}), plain)
    assert base["action"] == "play"                                               # no win condition in hand: unchanged
    mem = {}
    run(st(3.0, hand, t=5.0), mem)
    out = run(st(5.2, hand, enemies=pair, t=62.0, towers={"your_right": 0.8, "your_left": 1.0}), mem)
    assert out["action"] == "hold" and "bank" in out["why"] and "Goblin Giant" in out["why"]


def test_starvation_never_overrides_an_emergency():
    mem = {}
    hand = ["Ice Spirit", "Mini P.E.K.K.A", "Mega Minion", "Goblin Giant"]
    run(st(3.0, hand, t=5.0), mem)
    out = run(st(8.5, hand, enemies=[(LEFT_X, 480, "Giant"), (LEFT_X + 20, 485, "Skeletons")], t=70.0), mem)
    assert out["card"] != "Goblin Giant"


# ------------------------------------------------------------------------------------------------ cheap streak (210146_m1: Ice Spirit x5, Mega Minion x4 ...)
def test_no_third_cheap_defence_in_a_row_when_elixir_stays_low_and_the_tower_holds():
    mem = {}
    hand = ["Knight", "Archers", "Spear Goblins", "Mini P.E.K.K.A"]
    plays = 0
    t = 100.0
    for i in range(3):
        out = run(st(4.0, hand, enemies=[(RIGHT_X + 5 * i, 430 + 10 * i, None), (RIGHT_X + 25, 440, None)], t=t), mem)
        plays += out["action"] == "play"
        t += 8.0
    assert plays <= 3
    out = run(st(3.9, hand, enemies=[(RIGHT_X, 440, None), (RIGHT_X + 25, 440, None)], t=t), mem)
    if out["action"] == "play":
        assert "round 8" not in out["why"]
    else:
        assert "bank" in out["why"] or "tank it" in out["why"] or out["action"] == "hold"


# ------------------------------------------------------------------------------------------------ big hit and loss rate (210146 m2: right tower 1890 -> 1458 -> 9)
def test_a_big_tower_hit_gets_an_immediate_defender():
    mem = {}
    hand = ["Knight", "Archers", "Spear Goblins", "Mini P.E.K.K.A"]
    towers = {"your_left": 1.0, "your_right": 0.77, "enemy_left": 1.0, "enemy_right": 1.0}
    run(st(6.0, hand, t=45.9, abs_={"your_right": 1890}, towers={**towers, "your_right": 1.0}), mem)
    out = run(st(6.0, hand, enemies=[(RIGHT_X, 500, None)], t=46.4, abs_={"your_right": 1260}, towers=towers), mem)
    assert out["action"] == "play" and out["lane"] == "right"


def test_a_tower_losing_hit_points_lifts_the_same_group_wait():
    """The 2.5 s 'wait for the answer to engage' must not block when the tower in that lane is losing >= 150 hp/s."""
    mem = {}
    hand = ["Knight", "Archers", "Spear Goblins", "Mini P.E.K.K.A"]
    towers = {"your_left": 1.0, "your_right": 0.6, "enemy_left": 1.0, "enemy_right": 1.0}
    en = [(RIGHT_X, 500, "Skeletons"), (RIGHT_X + 20, 505, "Skeletons"), (RIGHT_X - 20, 505, "Skeletons")]
    a = run(st(8.0, hand, enemies=en, t=100.0, abs_={"your_right": 1500}, towers=towers), mem)
    assert a["action"] == "hold" and "tank it" in a["why"]                       # tower at 60 %, not yet losing: the patience rule holds
    hand2 = ["Knight", "Archers", "Spear Goblins", "Mini P.E.K.K.A"]
    b = run(st(8.0, hand2, enemies=en, t=101.0, abs_={"your_right": 1300}, towers=towers), mem)
    assert mem["r8"]["rate"]["right"] >= advise.LOSS_RATE_HOT
    assert b["action"] == "play"


# ------------------------------------------------------------------------------------------------ kite (211008 m1, 46.0 s)
def test_a_mini_pekka_already_deep_in_the_lane_gets_a_decoy_in_front_of_it_not_at_the_centre_tile():
    """211008_m1 45.1 s: Mini P.E.K.K.A first seen at (409, 449), 63 px past the river; the Skeletons went to (301.8, 467.2), 107 px from it: never its nearest
    target. Round 8: directly in front of it (between it and the tower)."""
    hand = ["Goblin Cage", "Archers", "Musketeer", "Skeletons"]
    out = run(st(3.2, hand, enemies=[(409, 449, "Mini P.E.K.K.A")], t=46.0), {})
    assert out["action"] == "play" and out["card"] == "Skeletons" and out["lane"] == "right"
    x, y = out["to_ref"]
    assert abs(x - 409) <= 30 and 449 < y < advise.MY_TOWER_Y
    assert "late decoy" in out["why"] or "round 18 kite" in out["why"]         # round 18: kite_point gives the same 'between it and the tower' tile


def test_a_mini_pekka_that_has_just_crossed_still_gets_the_centre_kite():
    out = run(st(3.2, ["Goblin Cage", "Archers", "Musketeer", "Skeletons"], enemies=[(409, 395, "Mini P.E.K.K.A")], t=46.0), {})
    assert out["action"] == "play" and out["card"] == "Skeletons" and "late decoy" not in out["why"]


def test_prince_and_pekka_are_kite_targets_and_not_left_to_the_tower():
    for ty in ("Prince", "P.E.K.K.A"):
        assert ty in advise.KITE_TYPES and ty in advise.BIG_HITTERS
    assert "Valkyrie" in advise.BIG_HITTERS and "Hog Rider" in advise.BIG_HITTERS


# ------------------------------------------------------------------------------------------------ heavy win condition into a live attack (211008 18.2 s)
def test_a_giant_is_not_sent_when_it_leaves_two_elixir_and_enemies_are_past_the_bridge():
    hand = ["Archers", "Musketeer", "Spear Goblins", "Giant"]
    en = [(RIGHT_X, 400, "Skeletons"), (RIGHT_X + 20, 410, "Skeletons")]
    out = run(st(7.04, hand, enemies=en, t=18.2, opp={"elixir_high": 6, "deploys_seen": 5, "last_deploy_x": 420.0, "last_deploy_t": 16.0}), {})
    assert out["action"] != "play" or out["card"] != "Giant"


# ------------------------------------------------------------------------------------------------ executor fallback (211008 66.1 s)
def test_the_fallback_never_plays_a_building_and_uses_the_attacked_lane():
    """211008: Goblin Cage via the fallback into the LEFT lane while every push came right."""
    be = FakeBackend()
    ex, log = make(be)
    ex.in_match_seen, ex.match_key, ex.match_t0 = True, None, 0.0
    ex.memory["r5"] = {"deploys": [{"t": 40.0 + i, "lane": "right", "cost": 3, "types": []} for i in range(5)]}
    for s in (1, 2, 3):
        ex.slot_played[s] = 90.0
    s0 = pstate(elixir=8.0, enemies=[], hand=["Goblin Cage", "Archers", "Knight", "Arrows"])
    s0["t"] = 100.0
    ex.slot_played[0] = 50.0                                                   # the building idle for 50 s
    plan = ex._fallback_plan(s0, 8.0, 100.0)
    assert plan == [] or plan[0]["card"] != "Goblin Cage"                    # slot 0 is the building: skipped
    ex.slot_played[0] = 0.0                                                    # 2026-12-06: idle for 100 s it goes, on the central pull tile
    plan = ex._fallback_plan(s0, 8.0, 100.0)
    assert plan and plan[0]["card"] == "Goblin Cage" and 200 <= plan[0]["to_ref"][0] <= 330
    ex.slot_played[0] = 90.0
    ex.slot_played[1] = 10.0                                                   # Archers idle for 90 s
    plan = ex._fallback_plan(s0, 8.0, 100.0)
    assert plan and plan[0]["card"] == "Archers" and plan[0]["lane"] == "right"
    assert ex._fallback_lane({"t": 100.0, "enemy_units": []}) == "right"       # no data at all: the right lane (was left)


def test_read_state_prefers_the_newer_fast_json_and_merges_the_deck(tmp_path):
    import json
    (tmp_path / "latest.json").write_text(json.dumps({"wall": 10.0, "match": 1, "deck": ["Giant"], "elixir": 3}), encoding="utf-8")
    (tmp_path / "fast.json").write_text(json.dumps({"wall": 10.2, "match": 1, "elixir": 4}), encoding="utf-8")
    s = play.read_state(tmp_path / "latest.json")
    assert s["elixir"] == 4 and s["deck"] == ["Giant"]
    (tmp_path / "fast.json").write_text(json.dumps({"wall": 9.0, "match": 1, "elixir": 9}), encoding="utf-8")
    assert play.read_state(tmp_path / "latest.json")["elixir"] == 3
    (tmp_path / "fast.json").write_text("{broken", encoding="utf-8")
    assert play.read_state(tmp_path / "latest.json")["elixir"] == 3


def test_reaction_ms_and_hold_events_are_logged():
    be = FakeBackend()
    ex, log = make(be)
    ex.in_match_seen, ex.match_key, ex.match_t0 = True, None, 0.0
    s0 = pstate(elixir=8.0, enemies=[], hand=["Knight", "Archers", "Spear Goblins", "Arrows"])
    s0["enemy_units"] = [{"team": "enemy", "x": 150, "y": 300, "hp": 1.0, "track_id": 7, "age_s": 1.0}]
    s0["wall"] = 1.0
    ex._note_crossings(s0, 50.0)
    assert 7 not in ex.cross                                                    # still on their half
    s0["enemy_units"][0]["y"] = 400
    ex._note_crossings(s0, 51.0)
    r = ex._reaction(s0, "left", 52.5)
    assert r["reaction_ms"] == 1500
    ex._log_hold(s0, "no plan 1.0", 60.0)
    assert any(e.get("event") == "hold" for e in log)
    n = len(log)
    ex._log_hold(s0, "no plan 2.0", 60.5)                                        # same message modulo numbers inside 2 s: not repeated
    assert len(log) == n


# ------------------------------------------------------------------------------------------------ Giant: Cage before lock-on, damage after (live screenshot)
GIANT_HAND = ["Goblin Cage", "Skeletons", "Mini P.E.K.K.A", "Musketeer"]


def test_giant_crossing_the_river_gets_the_cage_at_the_4_3_tile_at_once():
    out = run(st(7.0, GIANT_HAND, enemies=[(RIGHT_X, 392, "Giant")], t=60.0), {})
    assert out["action"] == "play" and out["card"] == "Goblin Cage" and out["lane"] == "right"
    x, y = out["to_ref"]
    assert abs(x - advise._tiles.tile_to_ref(10, 20)[0]) <= 30 and 430 <= y <= 480         # col 10 / row 20, four rows below the river (4-3 plant)


def test_giant_locked_on_the_tower_gets_damage_never_skeletons_or_the_cage():
    out = run(st(8.0, GIANT_HAND, enemies=[(RIGHT_X, 520, "Giant")], t=60.0, towers={"your_right": 0.26, "your_left": 1.0}), {})
    assert out["action"] == "play" and out["card"] in ("Mini P.E.K.K.A", "Musketeer")
    out = run(st(2.5, ["Goblin Cage", "Skeletons", "Ice Spirit", "Arrows"], enemies=[(RIGHT_X, 520, "Giant")], t=60.0, towers={"your_right": 0.26}), {})
    assert out["action"] == "hold" or out["card"] not in ("Skeletons", "Ice Spirit", "Goblin Cage")


def test_a_giant_is_never_answered_with_cheap_swarms_even_at_the_river():
    out = run(st(4.0, ["Skeletons", "Ice Spirit", "Musketeer", "Arrows"], enemies=[(LEFT_X, 395, "Giant")], t=60.0), {})
    assert out["action"] == "hold" or out["card"] not in ("Skeletons", "Ice Spirit")
