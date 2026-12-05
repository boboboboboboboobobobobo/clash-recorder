"""Round 18 (2026-11-27): the user's review of the live round-17 matches 20261127-150658 m1-m3 (notes/improvement_log.md 'Round 18').

Recorded shapes behind each test:
- Trade: m1 35.9 s Musketeer answered a lone Mini P.E.K.K.A ('R5 known opponent deck: Musketeer is the planned answer') with Mini P.E.K.K.A and the
  Goblin Cage in hand; a level-4 enemy Mini P.E.K.K.A hits for 374 = a level-4 Musketeer's hit points.
- Kite: the decoy always went to one centre tile; 19 of 27 live kites (70 %) landed after the attacker had the tower as its nearest target.
- Arrows: the swarm gate counted badges (clump >= 3, 3 killed); the recorder shows ~1 badge per swarm card, so a lone Minion Horde badge never qualified,
  and the R1 reserve held a winning spell until the swarm stood at the tower.
- Support: after our Giant nothing followed in its lane for 7-11 s (m2 45.4 s -> 52.5 / 56.6 s) or ever (m1 102.2 s, m2 93.2 s, m3 21.2 s).
- play.py: state/deck_applied.json listed Spear Goblins (not in today's deck), so every lone unnamed slot was 'Spear Goblins'; m2 135.8 s that slot was
  the Arrows, dragged behind our left tower as a troop.

Set ADVISE_UNDER_TEST=<path> to run these against a staging copy (it must sit in the repo root: data paths resolve from the module's folder).
"""
import importlib.util
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
from test_play import KB  # noqa: E402
from test_round9 import st  # noqa: E402

_p = os.environ.get("ADVISE_UNDER_TEST")
if _p:
    _spec = importlib.util.spec_from_file_location("advise_under_test", _p)
    advise = importlib.util.module_from_spec(_spec)
    _spec.loader.exec_module(advise)
else:
    import advise  # noqa: E402
import advise_round18_baseline as base  # noqa: E402

TW = {"your_left": 1.0, "your_right": 1.0, "enemy_left": 1.0, "enemy_right": 1.0}


def cards(out):
    return [p.get("card") for p in (out.get("plan") or [])] if out.get("action") == "play" else []


# ------------------------------------------------------------------------------------------------ trade model
def test_mini_pekka_one_shots_a_musketeer_in_the_duel():
    e = advise.trade_eval("Musketeer", "Mini P.E.K.K.A", 5.0)
    assert e["bad"] and not e["survives"], e
    assert not advise.trade_eval("Mini P.E.K.K.A", "Mini P.E.K.K.A", 1.5)["bad"]      # our level-5 Mini P.E.K.K.A wins the mirror
    assert advise.trade_eval("Knight", "Valkyrie", 1.5)["survives"]
    assert advise.trade_eval("Skeletons", "Valkyrie", 1.5)["bad"]                    # splash kills all three at once
    assert advise.trade_eval("Minions", "Mini P.E.K.K.A", 1.5)["survives"]           # it cannot hit air


def test_epic_attacker_level_is_clamped_into_its_table():
    st_ = advise._r18_stats("P.E.K.K.A", False)
    assert st_ is not None and st_["hp"] >= 2000                                      # enemy level 4 has no epic row: the first level (6)


def test_musketeer_not_sent_at_a_lone_mini_pekka_when_better_cards_are_in_hand():
    en = [{"x": 410, "y": 415, "type": "Mini P.E.K.K.A", "track_id": 11, "vx": 0.0, "vy": 32.0}]
    hand = ["Musketeer", "Goblin Cage", "Giant", "Mini P.E.K.K.A"]
    mem_b = {"r5": None}
    b = base.advise(st(6.4, hand, enemies=en, t=35.6, towers=TW), KB, 1.0, mem_b)
    a = advise.advise(st(6.4, hand, enemies=en, t=35.6, towers=TW), KB, 1.0, {})
    assert "Musketeer" not in cards(a), a.get("why")
    assert a["action"] == "play" and cards(a)[0] in ("Mini P.E.K.K.A", "Goblin Cage"), a.get("why")
    assert b is not None


def test_ranged_card_with_no_partner_goes_behind_the_tower():
    att = {"x": 412, "y": 430, "type": "Mini P.E.K.K.A", "vx": 0.0, "vy": 30.0, "hp": 1.0}
    res = advise.r18_trade_pick("Musketeer", {"Musketeer": {"cost": 4.0}, "Giant": {"cost": 5.0}}, att, "right", TW, KB, False)
    assert res is not None and res[0] == "Musketeer" and res[2] == "shield", res
    x, y = advise.shield_xy("right")
    assert y > advise.MY_TOWER_Y + 40 and abs(x - advise.LANE_X["right"]) < 15


# ------------------------------------------------------------------------------------------------ kite placement
def test_kite_point_follows_the_attacker_and_beats_the_tower():
    early = {"x": 410, "y": 360, "type": "Mini P.E.K.K.A", "vx": 0.0, "vy": 30.0}
    deep = {"x": 410, "y": 430, "type": "Mini P.E.K.K.A", "vx": 0.0, "vy": 30.0}
    k1 = advise.kite_point(early, "right", 0.4, TW)
    k2 = advise.kite_point(deep, "right", 0.4, TW)
    assert k1 is not None and k2 is not None
    assert (k1["col"], k1["row"]) != (k2["col"], k2["row"])                       # not one fixed tile
    for u, k in ((early, k1), (deep, k2)):
        j = advise.kite_judge(u, "right", (k["x"], k["y"]), 0.4 + advise.R18_KITE_LAND_S, TW)
        assert not j["late"], (k, j)
    left = advise.kite_point({"x": 170, "y": 400, "type": "Mini P.E.K.K.A", "vx": 0, "vy": 30}, "left", 0.4, TW)
    assert left is not None and left["col"] > 3                                     # pulled toward the centre, not toward the wall


def test_kite_point_none_once_it_is_on_the_tower():
    locked = {"x": 412, "y": 505, "type": "Mini P.E.K.K.A", "vx": 0.0, "vy": 0.0}
    assert advise.kite_point(locked, "right", 0.4, TW) is None


def test_kite_toward_the_other_tower_when_ours_is_gone():
    u = {"x": 410, "y": 420, "type": "Mini P.E.K.K.A", "vx": 0.0, "vy": 30.0}
    k = advise.kite_point(u, "right", 0.4, {"your_left": 1.0, "your_right": 0.0})
    assert k is not None and k["col"] < 13.5


def test_old_fixed_tile_was_late_for_a_deep_attacker():
    deep = {"x": 410, "y": 430, "type": "Mini P.E.K.K.A", "vx": 0.0, "vy": 30.0}
    old_tile = base.place_card("Skeletons", "Mini P.E.K.K.A", "right", base.CENTER_X, base.KITE_Y)[:2]
    assert advise.kite_judge(deep, "right", old_tile, 0.65, TW)["late"]


# ------------------------------------------------------------------------------------------------ Arrows on swarms
def test_lone_minion_horde_badge_gets_the_arrows_early_even_below_the_reserve():
    en = [{"x": 420, "y": 330, "type": "Minion Horde", "track_id": 5, "vx": 0, "vy": 25}]
    hand = ["Arrows", "Knight", "Giant", "Musketeer"]
    a = advise.advise(st(5.0, hand, enemies=en, t=60.0, towers=TW), KB, 1.0, {})
    b = base.advise(st(5.0, hand, enemies=en, t=60.0, towers=TW), KB, 1.0, {})
    assert cards(a)[:1] == ["Arrows"], a.get("why")
    assert "Arrows" not in cards(b)
    assert a["plan"][0]["to_ref"][1] < 480                                           # before the tower zone


def test_two_goblins_badges_alone_do_not_waste_arrows_on_a_healthy_tower():
    en = [{"x": 420, "y": 420, "type": "Goblins", "track_id": 5}]
    a = advise.advise(st(6.0, ["Arrows", "Knight", "Giant", "Musketeer"], enemies=en, t=60.0, towers=TW), KB, 1.0, {})
    assert "Arrows" not in cards(a)                                                  # 2 elixir for a 3 elixir spell


def test_swarm_eff_counts_units_per_card():
    us = [{"type": "Minion Horde"}, {"type": "Skeleton Army"}, {"type": None}]
    w = advise.swarm_eff(us, KB["cards"])
    assert w[0] >= 5 and w[1] >= 10 and w[2] == 1.0


# ------------------------------------------------------------------------------------------------ support behind the win condition
def test_support_follows_the_giant_in_its_lane_within_six_seconds():
    mem = {}
    giant = {"action": "play", "plan": [{"action": "play", "slot": 0, "card": "Giant", "cost": 5, "lane": "left", "to_ref": [170, 445], "why": "x"}]}
    s0 = st(9.0, ["Giant", "Musketeer", "Archers", "Knight"], t=45.0, towers=TW)
    advise.round18_overlay(s0, KB, 1.0, mem, giant)
    s1 = st(4.6, ["Arrows", "Musketeer", "Archers", "Knight"], t=46.8, towers=TW)
    hold = {"action": "hold", "why": "no threat"}
    out = advise.round18_overlay(s1, KB, 1.0, mem, hold)
    assert out["action"] == "play" and out["plan"][0]["lane"] == "left" and out["plan"][0]["card"] in ("Musketeer", "Archers"), out
    assert out["plan"][0]["rule"] == "r18_support"
    s2 = st(4.6, ["Arrows", "Musketeer", "Archers", "Knight"], t=52.5, towers=TW)
    mem2 = {"r18": dict(mem["r18"], push=dict(mem["r18"]["push"], n=0))}
    late = advise.round18_overlay(s2, KB, 1.0, mem2, hold)
    assert late["action"] == "hold"                                                   # past the 6 s window


def test_optional_other_lane_play_is_replaced_by_support():
    mem = {}
    giant = {"action": "play", "plan": [{"action": "play", "slot": 0, "card": "Giant", "cost": 5, "lane": "right", "to_ref": [412, 445], "why": "x"}]}
    advise.round18_overlay(st(9.0, ["Giant", "Musketeer", "Archers", "Knight"], t=21.0, towers=TW), KB, 1.0, mem, giant)
    other = {"action": "play", "plan": [{"action": "play", "slot": 3, "card": "Knight", "cost": 3, "lane": "left", "to_ref": [170, 470],
                                         "why": "they just spent 5 elixir in the right lane: Knight in the left lane before they rebuild (cheap pressure, not a dump)"}]}
    out = advise.round18_overlay(st(4.2, ["Arrows", "Musketeer", "Archers", "Knight"], t=22.5, towers=TW), KB, 1.0, mem, other)
    assert all(p["lane"] == "right" for p in out.get("plan") or []), out
    assert "Knight" not in cards(out)


def test_defence_in_the_other_lane_is_kept():
    mem = {}
    giant = {"action": "play", "plan": [{"action": "play", "slot": 0, "card": "Giant", "cost": 5, "lane": "right", "to_ref": [412, 445], "why": "x"}]}
    advise.round18_overlay(st(9.0, ["Giant", "Musketeer", "Archers", "Knight"], t=21.0, towers=TW), KB, 1.0, mem, giant)
    en = [{"x": 170, "y": 440, "type": "Minions", "track_id": 3}]
    dfn = {"action": "play", "plan": [{"action": "play", "slot": 1, "card": "Musketeer", "cost": 4, "lane": "left", "to_ref": [170, 535], "why": "1 Minions in the left lane"}]}
    out = advise.round18_overlay(st(4.2, ["Arrows", "Musketeer", "Archers", "Knight"], enemies=en, t=25.4, towers=TW), KB, 1.0, mem, dfn)
    assert "Musketeer" in cards(out)


# ------------------------------------------------------------------------------------------------ play.py: stale deck file
def test_stale_deck_file_does_not_name_an_unnamed_slot():
    import json
    import tempfile
    p_stage = os.environ.get("PLAY_UNDER_TEST")
    if p_stage:
        spec = importlib.util.spec_from_file_location("play_under_test", p_stage)
        play_mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(play_mod)
    else:
        import play as play_mod
    with tempfile.TemporaryDirectory() as d:
        dp = Path(d) / "deck.json"
        dp.write_text(json.dumps({"deck": ["Archers", "Spear Goblins", "Goblin Cage", "Arrows", "Skeletons", "Giant", "Musketeer", "Mini P.E.K.K.A"]}))
        ex = play_mod.Executor.__new__(play_mod.Executor)
        ex.names_seen = {"Knight", "Archers", "Goblin Cage", "Skeletons", "Giant", "Musketeer", "Mini P.E.K.K.A"}
        ex.deck_path = dp
        ex.kb = KB
        ex.m = {"named_guesses": 0}
        hand = [{"slot": 0, "state": "card", "card": "Knight"}, {"slot": 1, "state": "card", "card": None, "cost": 3},
                {"slot": 2, "state": "card", "card": "Giant"}, {"slot": 3, "state": "card", "card": "Musketeer"}]
        out = ex._name_unnamed({"hand": hand, "match": 1})
        assert out["hand"][1].get("card") is None                                     # Knight is not in the file: the file is stale, no guess
        ex.names_seen = {"Archers", "Goblin Cage", "Skeletons", "Giant", "Musketeer", "Mini P.E.K.K.A", "Arrows"}
        hand[0]["card"] = "Archers"
        out = ex._name_unnamed({"hand": hand, "match": 1})
        assert out["hand"][1].get("card") is None                                     # read cost 3 is not Spear Goblins' 2
