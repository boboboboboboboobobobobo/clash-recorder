"""Loader/validator for data/placements.json (placement and kiting rules). Stdlib only."""
import json
from pathlib import Path

import pytest

from clash_recorder import tiles

PATH = Path(__file__).resolve().parent.parent / "data" / "placements.json"
KINDS = {"pull", "defence", "kite", "spell", "stagger", "offence", "king_activation", "avoid", "note"}
CONF = {"high", "medium", "low"}
LANES = {"left", "right", "any"}
ZONES = {"own_half", "any"}
DYNAMIC = {"enemy_centroid", "on_enemy_unit", "enemy_graveyard_centre", "opposite_bridge", "none",
           "min_separation", "away_from_enemy", "enemy_troop_before_leaving_radius"}
DECK = {"giant", "mini_pekka", "musketeer", "knight", "archers", "arrows", "minions", "spear_goblins",
        "skeletons", "fireball", "goblin_cage"}
WIN_CONDITIONS = ["giant", "hog_rider", "ram_rider", "battle_ram", "balloon", "golem", "royal_giant", "mega_knight",
                  "pekka", "miner", "goblin_barrel", "wall_breakers", "skeleton_army", "graveyard", "xbow",
                  "mortar", "lava_hound", "cannon_cart"]


@pytest.fixture(scope="module")
def data():
    return json.loads(PATH.read_text(encoding="utf-8"))


def test_top_level(data):
    for k in ("meta", "spell_radii_tiles", "sources", "rules"):
        assert k in data
    assert len(data["rules"]) >= 80
    assert data["spell_radii_tiles"]["arrows"]["value"] == 3.5


def test_rule_schema(data):
    ids = set()
    for r in data["rules"]:
        assert r["id"] not in ids
        ids.add(r["id"])
        assert set(r["situation"]) >= {"enemy", "lane"}
        assert r["situation"]["lane"] in LANES
        assert isinstance(r["situation"]["enemy"], str) and r["situation"]["enemy"]
        assert isinstance(r["card"], str) and r["card"]
        assert r["kind"] in KINDS
        assert r["zone"] in ZONES
        assert r["confidence"] in CONF
        assert isinstance(r["reason"], str) and len(r["reason"]) > 20
        assert isinstance(r["card_in_deck"], bool)
        assert r["source"] and all(s in data["sources"] for s in r["source"]), r["id"]


def test_tiles_inside_zone(data):
    for r in data["rules"]:
        t = r["tile"]
        spots = []
        if "dynamic" in t:
            assert t["dynamic"] in DYNAMIC, r["id"]
            continue
        spots.append((t["col"], t["row"]))
        spots += [(a["col"], a["row"]) for a in r.get("alt_tiles", [])]
        for col, row in spots:
            assert isinstance(col, int) and isinstance(row, int)
            if r["zone"] == "own_half":
                assert tiles.deploy_zone_ok(col, row), (r["id"], col, row)
                # a card cannot be placed on our own tower footprint
                for name, (c0, c1, r0, r1) in tiles.TOWERS.items():
                    if name.startswith("own"):
                        assert not (c0 <= col <= c1 and r0 <= row <= r1), (r["id"], name)
            else:
                assert 0 <= col < tiles.COLS and 0 <= row < tiles.ROWS, r["id"]


def test_from_river_consistent(data):
    for r in data["rules"]:
        t = r["tile"]
        if "from_river" in t:
            assert t["row"] == 16 + t["from_river"], r["id"]
            # cross-check with tiles.py: the tile's upper edge is from_river-1 tiles below the lower bank
            top_y = tiles.tile_to_ref(t["col"], t["row"])[1] - tiles.ROW_PITCH / 2
            assert tiles.tiles_from_river(top_y) == pytest.approx(t["from_river"] - 1, abs=0.02)


def test_lane_and_mirror(data):
    by_id = {r["id"]: r for r in data["rules"]}
    n_pairs = 0
    for rid, r in by_id.items():
        if rid.endswith("_L"):
            other = by_id[rid[:-2] + "_R"]
            assert r["situation"]["lane"] == "left" and other["situation"]["lane"] == "right"
            assert other["tile"]["col"] == tiles.COLS - 1 - r["tile"]["col"]
            assert other["tile"]["row"] == r["tile"]["row"]
            assert r["card"] == other["card"] and r["kind"] == other["kind"]
            n_pairs += 1
    assert n_pairs >= 40


def test_lane_local_defences_on_their_side(data):
    # a defence against a unit in lane L is placed in the same half unless it is an explicit opposite-lane rule
    for r in data["rules"]:
        if r["kind"] in ("defence", "pull") and "opposite" not in r["id"] and r["situation"]["lane"] != "any":
            col = r["tile"]["col"]
            assert tiles.lane_of_col(col) == r["situation"]["lane"] or col in (7, 8, 9, 10), r["id"]


def test_coverage_win_conditions(data):
    enemies = {r["situation"]["enemy"] for r in data["rules"]}
    missing = [w for w in WIN_CONDITIONS if w not in enemies]
    assert not missing, missing


def test_our_deck_cards_used(data):
    cards = {r["card"] for r in data["rules"] if r["card_in_deck"]}
    assert cards - {"any_two_troops", "none"} <= DECK, cards - DECK
    assert {"goblin_cage", "skeletons", "knight", "mini_pekka", "musketeer", "arrows", "fireball"} <= cards


def test_no_high_confidence_without_official(data):
    # tiles are interpretations: no tile rule may claim 'high'
    for r in data["rules"]:
        assert r["confidence"] != "high", r["id"]


def test_stagger_values_match_radii(data):
    radii = data["spell_radii_tiles"]
    by = {r["id"]: r for r in data["rules"]}
    assert by["stagger_vs_fireball"]["tile"]["min_tiles"] >= 2 * radii["fireball"]["value"]
    assert by["stagger_vs_arrows"]["tile"]["min_tiles"] >= 2 * radii["arrows"]["value"]


def test_key_numbers(data):
    by = {r["id"]: r for r in data["rules"]}
    # 4-3 plant: left lane col 7, right lane col 10, row 20 (4 tiles below the river)
    assert (by["pull_giant_cage_43_L"]["tile"]["col"], by["pull_giant_cage_43_L"]["tile"]["row"]) == (7, 20)
    assert by["pull_giant_cage_43_R"]["tile"]["col"] == 10
    assert tiles.lane_of_col(by["pull_giant_cage_43_L"]["tile"]["col"]) == "left"
