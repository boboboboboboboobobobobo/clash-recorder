from pathlib import Path

import cv2
import numpy as np
import pytest

from clash_recorder import vision as v
from clash_recorder.analyze import analyze_window_image, load_config

ROOT = Path(__file__).resolve().parent.parent
FIX = Path(__file__).resolve().parent / "fixtures"
CFG = load_config(ROOT / "config.json")


def load(name: str) -> np.ndarray:
    img = cv2.imread(str(FIX / f"{name}.png"))
    assert img is not None
    return img


# (fixture, on-screen elixir number at capture time, indexes of empty slots)
CASES = [
    ("elixir10_slot0_empty", 10, [0]),
    ("elixir5_full_hand", 5, []),
    ("elixir4_full_hand", 4, []),
    ("elixir7_all_empty", 7, [0, 1, 2, 3]),
]


@pytest.mark.parametrize("name,elixir,empties", CASES)
def test_real_frames(name, elixir, empties):
    rd = analyze_window_image(load(name), CFG)
    assert rd.in_battle_hud
    # the on-screen number is the floor of the true value; the bar may show a partial segment
    assert elixir - 0.15 <= rd.elixir < elixir + 1.0
    assert [i for i, s in enumerate(rd.slots) if s.empty] == empties


@pytest.mark.parametrize("name", ["menu_no_hud", "cards_tab_no_hud"])
def test_menu_is_not_battle(name):
    rd = analyze_window_image(load(name), CFG)
    assert not rd.in_battle_hud
    assert rd.elixir is None and rd.slots == []


def test_same_card_same_hash_different_cards_differ():
    # hands read off the fixtures by eye:
    #   elixir5: Arrows, Fireball, Knight, Archers
    #   elixir4: Mini P.E.K.K.A, Archers, Arrows, Minions
    #   elixir10: (empty), Archers, Giant, Minions
    f5 = analyze_window_image(load("elixir5_full_hand"), CFG).slots
    f4 = analyze_window_image(load("elixir4_full_hand"), CFG).slots
    f10 = analyze_window_image(load("elixir10_slot0_empty"), CFG).slots
    tol = CFG["hash_match_max_distance"]
    same = [(f5[3], f4[1]), (f4[1], f10[1]), (f5[0], f4[2]), (f4[3], f10[3])]  # Archers x2, Arrows, Minions
    for x, y in same:
        assert v.hamming(x.hash, y.hash) <= tol
    distinct = [f5[0], f5[1], f5[2], f5[3], f4[0], f4[3], f10[2]]  # Arrows, Fireball, Knight, Archers, Mini P.E.K.K.A, Minions, Giant
    for i in range(len(distinct)):
        for j in range(i + 1, len(distinct)):
            assert v.hamming(distinct[i].hash, distinct[j].hash) > tol


def test_scale_box_scales_with_window():
    box = v.scale_box((184, 838, 508, 858), (524, 868), (1048, 1736))
    assert box == (368, 1676, 1016, 1716)


def test_read_elixir_synthetic_bar():
    bar = np.zeros((20, 300, 3), np.uint8)
    bar[:] = (60, 20, 20)  # dark empty bar
    bar[:, :150] = (200, 40, 200)  # magenta fill to half
    e = v.read_elixir(bar, (135, 90, 130), (170, 255, 255), 3, 0.2, 10)
    assert e == pytest.approx(5.0, abs=0.1)


def test_read_elixir_ignores_gap_under_number_bubble():
    bar = np.zeros((20, 300, 3), np.uint8)
    bar[:, :200] = (200, 40, 200)
    bar[:, 10:40] = (30, 30, 30)  # digit glyph covering the start of the bar
    e = v.read_elixir(bar, (135, 90, 130), (170, 255, 255), 3, 0.2, 10)
    assert e == pytest.approx(200 / 300 * 10, abs=0.1)


def test_read_elixir_empty_crop():
    assert v.read_elixir(np.zeros((0, 0, 3), np.uint8), (0, 0, 0), (1, 1, 1), 3, 0.2, 10) is None


# ---- read_elixir_exact (2026-12-08): whole elixir snapped to a segment separator, charging fraction from the light fill
MAG = (200, 40, 200)       # BGR, inside config hsv 135..170
LIGHT = (180, 110, 70)     # BGR light-blue charging fill (H ~108, S ~150, V ~180)
DARK = (60, 20, 20)


def _bar(magenta_to: int, light_to: int = 0, w: int = 300) -> np.ndarray:
    bar = np.zeros((20, w, 3), np.uint8)
    bar[:] = DARK
    bar[:, :magenta_to] = MAG
    if light_to > magenta_to:
        bar[:, magenta_to:light_to] = LIGHT
    return bar


def _exact(bar):
    return v.read_elixir_exact(bar, (135, 90, 130), (170, 255, 255), 3, 0.2, 10)


@pytest.mark.parametrize("offset_px", [-8, -3, 0, 4, 7])
def test_exact_whole_ignores_layout_offset(offset_px):
    # the run ends 0.27 .. -0.23 of an elixir (30 px per elixir) off its separator: still the same whole count
    whole, total = _exact(_bar(120 + offset_px))
    assert whole == 4.0 and total == 4.0


def test_exact_fraction_is_measured_from_the_run_end():
    for offset_px in (-6, 0, 5):
        end = 120 + offset_px
        whole, total = _exact(_bar(end, end + 15))
        assert whole == 4.0
        assert total == pytest.approx(4.5, abs=0.04)


def test_exact_full_bar_with_banner_over_the_middle():
    bar = _bar(300)
    bar[2:18, 90:210] = (240, 240, 240)       # 'Elixir bar is full!' text across the middle
    assert _exact(bar) == (10.0, 10.0)


def test_exact_empty_and_small_values():
    assert _exact(np.zeros((0, 0, 3), np.uint8)) is None
    assert _exact(_bar(0)) == (0.0, 0.0)
    whole, total = _exact(_bar(30, 45))
    assert whole == 1.0 and total == pytest.approx(1.5, abs=0.04)


def test_exact_fraction_never_reaches_next_whole():
    whole, total = _exact(_bar(120, 150))
    assert whole == 4.0 and total < 5.0


def test_analyze_publishes_whole_numbers_and_fraction():
    rd = analyze_window_image(load("elixir4_full_hand"), CFG)
    assert rd.elixir == 4.0 and 4.0 <= rd.elixir_frac < 5.0
