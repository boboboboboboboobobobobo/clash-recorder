from pathlib import Path

import cv2

from clash_recorder.analyze import analyze_window_image, load_config
from clash_recorder.units import detect_units

ROOT = Path(__file__).resolve().parent.parent
FIX = Path(__file__).resolve().parent / "fixtures"
CFG = load_config(ROOT / "config.json")


def load(name):
    img = cv2.imread(str(FIX / name))
    assert img is not None
    return img


def teams(units):
    return (sum(u["team"] == "enemy" for u in units), sum(u["team"] == "friendly" for u in units))


def test_counts_enemy_badges_on_real_frames():
    # counted by eye on the source frames: 4 goblins + 3 skeletons, and 4 goblins
    assert teams(detect_units(load("units_7_enemies.png"), CFG)) == (7, 0)
    assert teams(detect_units(load("units_4_enemies.png"), CFG)) == (4, 0)


def test_empty_field_has_no_units():
    assert detect_units(load("units_none_battle.png"), CFG) == []


def test_positions_are_on_the_opponent_half_when_above_the_river():
    for u in detect_units(load("units_7_enemies.png"), CFG):
        assert u["side"] == "opponent_half"
        assert 0.0 <= u["u"] <= 1.0 and 0.0 <= u["v"] <= 1.0


def test_tower_banner_is_not_a_unit():
    xs = [(u["x"], u["y"]) for u in detect_units(load("units_7_enemies.png"), CFG)]
    assert not any(abs(x - 185) < 6 and abs(y - 187) < 6 for x, y in xs)


def test_menu_is_gated_by_the_battle_hud():
    assert detect_units(load("menu_full_no_hud.png"), CFG) != []  # raw detector alone is fooled by blue menu squares
    rd = analyze_window_image(load("menu_full_no_hud.png"), CFG)
    assert not rd.in_battle_hud and rd.units == []


def test_damaged_friendly_units_health_bars_are_read():
    # recorded frame: two of your units beside the enemy king. Measured on the pixels (2026-12-07): the "3" bar fills white
    # 50 of 215 px (0.23; the v1 reader's short window read about a third), the "4" bar light blue 60 of 140 px (0.43)
    us = detect_units(load("king_109hp.png"), CFG)
    mine = sorted((u for u in us if u["team"] == "friendly"), key=lambda u: u["y"])
    assert len(mine) == 2 and all(u["hp_bar_seen"] for u in mine)
    assert 0.36 <= mine[0]["hp"] <= 0.52 and 0.17 <= mine[1]["hp"] <= 0.30
    assert all(u["hp_conf"] >= 0.8 for u in mine)


def test_undamaged_enemy_units_read_full_health_without_a_bar():
    for name in ("units_7_enemies.png", "units_4_enemies.png"):
        for u in detect_units(load(name), CFG):
            assert u["hp"] == 1.0 and not u["hp_bar_seen"]


def test_static_positions_learned_early_are_ignored_later():
    from clash_recorder.units import filter_static
    units = [{"x": 149.2, "y": 183.1, "team": "enemy"}, {"x": 300.0, "y": 250.0, "team": "enemy"}]
    kept = filter_static(units, [(150.0, 184.0)])
    assert [u["x"] for u in kept] == [300.0]
    assert filter_static(units, []) == units


def test_sand_arena_swarm_is_mostly_found():
    # Builder's Workshop arena: darker crimson badges. By eye the frame has about a dozen enemy badges;
    # the looser colour profile finds 8 and 9 of them (the first profile alone found 1 and 0).
    assert 7 <= teams(detect_units(load("sand_swarm_left_lane.png"), CFG))[0] <= 14
    assert 7 <= teams(detect_units(load("sand_swarm_after_first.png"), CFG))[0] <= 14


def test_unit_smoother_bridges_a_missed_badge_but_not_forever():
    from clash_recorder.units import UnitSmoother
    sm = UnitSmoother(ttl=0.8)
    u = {"team": "enemy", "x": 200.0, "y": 300.0}
    assert len(sm.update(0.0, [u])) == 1
    gap = sm.update(0.3, [])                      # badge hidden for one sample
    assert len(gap) == 1 and gap[0]["stale"]
    moved = sm.update(0.5, [{"team": "enemy", "x": 208.0, "y": 304.0}])
    assert len(moved) == 1 and not moved[0]["stale"]   # same unit, refreshed, not a second one
    assert sm.update(2.0, []) == []                    # gone for longer than the ttl
    assert len(sm.update(2.1, [u, {"team": "friendly", "x": 200.0, "y": 300.0}])) == 2


def test_clock_helpers_pair_a_clock_with_its_unit_and_locate_it_in_the_crop():
    from clash_recorder.units import clock_disk_in_crop, clock_on_unit, unit_crop
    import numpy as np
    unit = {"x": 200.0, "y": 150.0}
    near = {"x": 205.0, "y": 176.0, "r": 14.0}
    far = {"x": 300.0, "y": 176.0, "r": 14.0}
    above = {"x": 200.0, "y": 100.0, "r": 14.0}
    assert clock_on_unit(unit, [far, above, near]) is near and clock_on_unit(unit, [far, above]) is None
    img = np.zeros((1200, 730, 3), np.uint8)
    cfg = {"ref_size": [524, 868]}
    cx, cy, r = clock_disk_in_crop(img.shape, unit, near, cfg)
    crop = unit_crop(img, unit, cfg)
    assert 0 <= cx <= crop.shape[1] and 0 <= cy <= crop.shape[0] and abs(r - 14 * 730 / 524) < 1e-6
