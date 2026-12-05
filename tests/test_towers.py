from pathlib import Path

import cv2
import pytest

from clash_recorder.analyze import analyze_window_image, load_config
from clash_recorder.towers import tower_health

ROOT = Path(__file__).resolve().parent.parent
FIX = Path(__file__).resolve().parent / "fixtures"
CFG = load_config(ROOT / "config.json")


def load(name):
    img = cv2.imread(str(FIX / name))
    assert img is not None
    return img


def test_all_full():
    t = tower_health(load("towers_all_full.png"), CFG)
    princess = {k: v for k, v in t.items() if "king" not in k}
    assert len(princess) == 4 and all(v == pytest.approx(1.0, abs=0.04) for v in princess.values())
    assert t["enemy_king"] is None  # a king tower shows no bar until it is hit


def test_damaged_enemy_tower_matches_the_printed_number():
    # the frame shows 107 on a 420 tower: 0.255
    t = tower_health(load("towers_enemy_left_damaged.png"), CFG)
    assert t["enemy_left"] == pytest.approx(107 / 420, abs=0.04)
    assert t["enemy_right"] == pytest.approx(1.0, abs=0.04)


def test_destroyed_tower_reads_none_and_damaged_own_tower_reads_low():
    t = tower_health(load("towers_enemy_right_destroyed.png"), CFG)
    assert t["enemy_right"] is None
    assert t["enemy_left"] == pytest.approx(1.0, abs=0.04)
    assert t["your_right"] == pytest.approx(1281 / 1400, abs=0.04)  # the frame shows 1281 of 1400


def test_not_read_outside_a_battle():
    rd = analyze_window_image(load("menu_full_no_hud.png"), CFG)
    assert rd.towers == {}


def test_enemy_king_bar_after_it_is_hit():
    # recorded frame: the enemy King Tower shows 109 HP; max is 2400 in that arena, so about 0.045
    t = tower_health(load("king_109hp.png"), CFG)
    assert t["enemy_king"] is not None and 0.01 <= t["enemy_king"] <= 0.08


def test_enemy_king_in_another_match_with_the_plate_at_another_height():
    # last battle frame of a different match, plate at y 56-70 instead of 41-55; the king was almost dead
    t = tower_health(load("king_match2_nearly_dead.png"), CFG)["enemy_king"]
    assert t is not None and t <= 0.05


def test_enemy_king_nearly_dead_still_reads_as_hit():
    # 28 HP of 2400: the fill is under a pixel, but the gold frame shows the king has been hit
    t = tower_health(load("king_28hp.png"), CFG)["enemy_king"]
    assert t is not None and t <= 0.03


def test_taskbar_over_the_elixir_icon_does_not_end_the_battle():
    # real frame: the auto-hide taskbar covered the bottom of the window, so the elixir icon was hidden;
    # the tower bars still show the battle is on. Elixir and hand are unknown for that frame.
    rd = analyze_window_image(load("taskbar_over_hud.png"), CFG)
    assert rd.in_battle_hud and rd.elixir is None and rd.slots == []
