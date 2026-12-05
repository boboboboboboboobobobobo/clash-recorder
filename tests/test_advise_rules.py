"""Research round 2 rules in advise.py (notes/research_round2.md): 4, 6, 9, 10, 11, 12, 16 and the Skeleton pull."""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import advise  # noqa: E402
from clash_recorder import tiles  # noqa: E402

KB = json.loads((ROOT / "cards.json").read_text(encoding="utf-8"))
WIN = {"left": 555, "top": 0, "width": 730, "height": 1200, "screen_w": 1920, "screen_h": 1200}
SCALE = 868 / 1200


def state(elixir, names, enemies=(), opponent=None, **kw):
    s = {"status": "ok", "in_match": True, "elixir": elixir, "t": 100.0,
         "hand": [{"slot": i, "state": "card", "card": n} for i, n in enumerate(names)], "window": WIN,
         "towers": {"enemy_left": 1.0, "enemy_right": 1.0}, "enemy_units": list(enemies),
         "opponent": opponent if opponent is not None else {"elixir_high": 8}}
    s.update(kw)
    return s


def typed(kind, *xy, hp=1.0):
    return [{"team": "enemy", "x": x, "y": y, "hp": hp, "type": kind} for x, y in xy]


def run(s):
    return advise.advise(s, KB, SCALE)


LEFT_X, RIGHT_X = 170, 412


# ---- rule 9: Goblin Cage ------------------------------------------------------------------------------------
def test_cage_vs_hog_is_in_the_lane_in_line_with_the_tower_four_tiles_from_the_river():
    a = run(state(6, ["Goblin Cage", "Knight", "Musketeer", "Arrows"], typed("Hog Rider", (RIGHT_X, 420))))
    assert a["card"] == "Goblin Cage" and a["lane"] == "right"
    x, y = tiles.tile_to_ref(14, 20)               # data tile pull_hog_cage_inline_R: row 20 = the 4th row below the river
    assert a["to_ref"] == [round(x), round(y)]
    assert tiles.tiles_from_river(a["to_ref"][1]) == pytest.approx(3.5, abs=0.1)
    assert abs(a["to_ref"][0] - advise.CENTER_X) > 80            # NOT the centre
    assert ("rule 9" in a["why"] and "not the centre" in a["why"]) or "in line with the tower" in a["why"]   # round 19 building answer wording


def test_cage_vs_hog_left_lane_uses_the_left_tower_column():
    a = run(state(6, ["Goblin Cage", "Knight", "Musketeer", "Arrows"], typed("Hog Rider", (LEFT_X, 420))))
    assert a["lane"] == "left" and a["to_ref"][0] == round(tiles.tile_to_ref(3, 20)[0])


def test_cage_vs_giant_goes_to_the_4_3_plant():
    a = run(state(9, ["Goblin Cage", "Mini P.E.K.K.A", "Musketeer", "Arrows"], typed("Giant", (RIGHT_X, 390))))     # round 18: at the bridge
    x, y = tiles.tile_to_ref(10, 20)
    assert a["to_ref"] == [round(x), round(y)] and "pull_giant_cage_43_R" in a["why"]


def test_without_the_placement_data_the_old_hand_written_tiles_apply(monkeypatch):
    monkeypatch.setattr(advise, "PLACEMENTS", [])
    a = run(state(9, ["Goblin Cage", "Mini P.E.K.K.A", "Musketeer", "Arrows"], typed("Giant", (RIGHT_X, 390))))
    # round 18: the hand-written centre tile, unless it no longer pulls from the Giant's predicted spot (then kite_point's tile)
    assert (a["to_ref"] == [round(advise.CENTER_X), round(advise.KITE_Y)] or "round 18 pull tile" in a["why"]
            or a.get("rule") == "r19_building")                       # round 19: the generic 4-3 tile (no placement data needed)


def test_cage_vs_mega_knight_is_in_the_opposite_lane_two_tiles_from_the_river():
    a = run(state(8, ["Goblin Cage", "Knight", "Musketeer", "Arrows"], typed("Mega Knight", (RIGHT_X, 420))))
    assert a["card"] == "Goblin Cage" and a["lane"] == "left"
    x, y = tiles.tile_to_ref(5, 18)                # pull_mk_cage_opposite_R: opposite lane, 2 rows from the river
    assert a["to_ref"] == [round(x), round(y)]
    assert "Sleepy" in a["why"]


# ---- rule 10: Battle Ram / Royal Giant ----------------------------------------------------------------------
# Round 19 (user): a defensive building is THE preferred answer to every building-targeting win condition, Battle Ram and Royal Giant included,
# while it still pulls; rule 10 (Mini P.E.K.K.A walks in, no Skeleton pull) remains the answer once the building is too late or not in hand.
@pytest.mark.parametrize("kind", ["Battle Ram", "Royal Giant"])
def test_ram_and_royal_giant_get_a_building_or_mini_pekka_and_never_a_skeleton_pull(kind):
    a = run(state(9, ["Goblin Cage", "Skeletons", "Mini P.E.K.K.A", "Knight"], typed(kind, (RIGHT_X, 420))))
    assert a["card"] in ("Goblin Cage", "Mini P.E.K.K.A") and a["lane"] == "right"
    assert all(p["card"] != "Skeletons" for p in a["plan"])
    if a["card"] == "Mini P.E.K.K.A":
        assert "rule 10" in a["why"]
    else:
        assert a.get("rule") == "r19_building"


def test_royal_giant_falls_back_to_knight_without_mini_pekka_or_a_pull():
    a = run(state(5, ["Goblin Cage", "Skeletons", "Knight", "Arrows"], typed("Royal Giant", (LEFT_X, 420))))
    assert a["card"] == "Knight"


def test_ram_with_only_pull_cards_in_hand_plays_no_skeleton_pull():
    a = run(state(5, ["Goblin Cage", "Skeletons", "Arrows", "Giant"], typed("Battle Ram", (LEFT_X, 420))))
    assert a["action"] != "play" or a["card"] != "Skeletons"                # round 19: the Cage is allowed (it pulls a Battle Ram)


# ---- rule 6: Giant and enemy buildings ----------------------------------------------------------------------
def push_state(enemies):
    s = state(9.9, ["Giant", "Archers", "Knight", "Arrows"], enemies)
    s["towers"] = {"enemy_left": 0.4, "enemy_right": 1.0}     # the left tower is weaker, so the Giant would go left
    return s


def test_giant_avoids_a_lane_with_a_live_enemy_building():
    base = run(push_state([]))
    assert base["card"] == "Giant" and base["lane"] == "left"
    enemies = [{"team": "enemy", "x": LEFT_X, "y": 200, "hp": 1.0, "type": "Inferno Tower"}]
    a = run(push_state(enemies))
    assert a["card"] == "Giant" and a["lane"] == "right" and "rule 6" in a["why"]


def test_giant_waits_when_both_lanes_have_a_building():
    enemies = [{"team": "enemy", "x": LEFT_X, "y": 200, "hp": 1.0, "type": "Cannon"},
               {"team": "enemy", "x": RIGHT_X, "y": 200, "hp": 1.0, "type": "Tesla"}]
    a = run(push_state(enemies))
    assert a["action"] != "play" or a["card"] != "Giant"


def test_a_stale_or_untyped_building_does_not_block_the_giant():
    enemies = [{"team": "enemy", "x": LEFT_X, "y": 200, "hp": 1.0, "type": "Cannon", "stale": True},
               {"team": "enemy", "x": LEFT_X, "y": 210, "hp": 1.0, "type": None}]
    assert run(push_state(enemies))["lane"] == "left"


def test_building_detection_uses_the_stats_table():
    assert advise.is_building_type("Mortar") and advise.is_building_type("Goblin Cage")
    assert not advise.is_building_type("Giant") and not advise.is_building_type(None)


# ---- rule 4: Skeletons first, unless a small spell may be in their hand ---------------------------------------
def deck_opp(seen, last_plays, **kw):
    d = {"seen": seen, "last_plays": last_plays}
    d.update(kw)
    return {"elixir_high": 8, "deck": d}


@pytest.mark.parametrize("kind", ["Musketeer", "Spear Goblins", "Wizard"])
def test_skeletons_first_against_cheap_ranged_troops(kind):
    a = run(state(5, ["Skeletons", "Knight", "Archers", "Arrows"], typed(kind, (RIGHT_X, 420))))
    assert a["card"] == "Skeletons" and "rule 4" in a["why"]
    k = tiles.KEY_PLACEMENTS["skeleton_pull_right"]
    if kind == "Musketeer":
        k = {"x": tiles.tile_to_ref(14, 22)[0], "y": tiles.tile_to_ref(14, 22)[1]}      # data tile def_skel_vs_musketeer_R (low confidence)
    assert a["to_ref"] == [round(k["x"]), round(k["y"])]


def test_skeletons_are_skipped_when_a_spell_seen_has_had_time_to_cycle_back():
    opp = deck_opp(["Zap", "Giant", "Cannon", "Knight", "Hog Rider"], ["Giant", "Cannon", "Knight", "Hog Rider"])
    a = run(state(5, ["Skeletons", "Knight", "Archers", "Arrows"], typed("Musketeer", (RIGHT_X, 420)), opponent=opp))
    assert a["action"] == "play" and a["card"] != "Skeletons"


def test_skeletons_are_fine_when_the_spell_was_just_played():
    opp = deck_opp(["Zap", "Giant", "Cannon", "Knight"], ["Giant", "Cannon", "Zap", "Knight"])
    a = run(state(5, ["Skeletons", "Knight", "Archers", "Arrows"], typed("Musketeer", (RIGHT_X, 420)), opponent=opp))
    assert a["card"] == "Skeletons" and "out of hand" in a["why"]


def test_certainly_out_from_the_snapshot_is_honoured():
    opp = deck_opp(["Fireball", "Giant"], ["Giant"], certainly_out=["Fireball", "Giant"])
    assert advise.spell_may_be_in_hand(opp) is False


def test_missing_cycle_data_degrades_to_playing_skeletons():
    assert advise.spell_may_be_in_hand({"elixir_high": 8}) is None
    a = run(state(5, ["Skeletons", "Knight", "Archers", "Arrows"], typed("Spear Goblins", (RIGHT_X, 420))))
    assert a["card"] == "Skeletons" and "no cycle data" in a["why"]


def test_mini_pekka_kite_skips_skeletons_when_a_spell_may_be_in_hand():
    opp = deck_opp(["The Log", "Giant", "Cannon", "Knight", "Hog Rider"], ["Giant", "Cannon", "Knight", "Hog Rider"])
    a = run(state(5, ["Skeletons", "Spear Goblins", "Knight", "Arrows"], typed("Mini P.E.K.K.A", (RIGHT_X, 420)), opponent=opp))
    assert a["card"] == "Spear Goblins"                 # the next decoy in KITERS
    a = run(state(5, ["Skeletons", "Spear Goblins", "Knight", "Arrows"], typed("Mini P.E.K.K.A", (RIGHT_X, 420))))
    assert a["card"] == "Skeletons"                     # unchanged without data


def test_skeletons_do_not_get_the_rule_4_play_against_a_group():
    a = run(state(5, ["Skeletons", "Knight", "Archers", "Arrows"], typed("Musketeer", (RIGHT_X, 420), (RIGHT_X + 10, 425), (RIGHT_X, 430))))
    assert a["card"] != "Skeletons" or "rule 4" not in a["why"]


# ---- Skeleton pull of a cart-class unit ---------------------------------------------------------------------
def test_cannon_cart_is_pulled_with_skeletons_at_the_pull_tile():
    a = run(state(4, ["Skeletons", "Knight", "Archers", "Arrows"], typed("Cannon Cart", (LEFT_X, 420))))
    k = tiles.KEY_PLACEMENTS["skeleton_pull_left"]
    assert a["card"] == "Skeletons" and a["to_ref"] == [round(k["x"]), round(k["y"])] and "skeleton_pull_left" in a["why"]


# ---- rule 16: Wall Breakers ---------------------------------------------------------------------------------
def test_wall_breakers_are_answered_early_in_the_middle():
    a = run(state(5, ["Skeletons", "Knight", "Archers", "Musketeer"], typed("Wall Breakers", (RIGHT_X, 300), (RIGHT_X + 15, 305))))
    assert a["action"] == "play" and a["card"] == "Skeletons"        # y 300 is before the bridge: still answered
    x, y = tiles.tile_to_ref(8, 20)                # data tile def_middle_vs_wallbreakers
    assert a["to_ref"] == [round(x), round(y)] and "rule 16" in a["why"]
    a = run(state(5, ["Knight", "Archers", "Musketeer", "Arrows"], typed("Wall Breakers", (RIGHT_X, 300), (RIGHT_X + 15, 305))))
    assert a["card"] == "Archers"


# ---- rule 11: Mortar / X-Bow ---------------------------------------------------------------------------------
def test_giant_goes_opposite_a_mortar_in_their_back_even_below_the_cap():
    enemies = [{"team": "enemy", "x": LEFT_X, "y": 200, "hp": 1.0, "type": "Mortar"}]
    s = state(7.5, ["Giant", "Archers", "Knight", "Arrows"], enemies)
    a = run(s)
    assert a["card"] == "Giant" and a["lane"] == "right" and "rule 11" in a["why"]


def test_no_siege_push_when_elixir_is_too_low():
    enemies = [{"team": "enemy", "x": LEFT_X, "y": 200, "hp": 1.0, "type": "X-Bow"}]
    assert run(state(6.0, ["Giant", "Archers", "Knight", "Arrows"], enemies))["action"] == "hold"


# ---- rule 12: Mega Knight ------------------------------------------------------------------------------------
def test_giant_goes_alone_in_the_opposite_lane_of_a_mega_knight_in_their_back():
    enemies = [{"team": "enemy", "x": RIGHT_X, "y": 200, "hp": 1.0, "type": "Mega Knight"}]
    a = run(state(9.9, ["Giant", "Archers", "Knight", "Musketeer"], enemies))
    assert a["card"] == "Giant" and a["lane"] == "left" and "rule 12" in a["why"]
    assert len(a["plan"]) == 1                                         # no stacked support
