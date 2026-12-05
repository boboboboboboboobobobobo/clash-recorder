"""Tile grid tests: pure functions plus checks against real frames (tests/fixtures, state/ends)."""
import math
import sys
from pathlib import Path

import cv2
import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))
from clash_recorder import tiles as T  # noqa: E402
import measure_tiles as M  # noqa: E402

GREEN = ROOT / "tests/fixtures/units_none_battle.png"
SAND = ROOT / "tests/fixtures/sand_arena_battle.png"
SAND_END = ROOT / "state/ends/20261125-183625_m1_after_first.jpg"
RMS_LIMIT_PX = 2.0     # stated residual threshold (measured 0.8 to 1.8 px on the clean frames)


def test_round_trip_ref_tile_ref():
    for x, y in [(92, 116), (290.7, 386), (489, 657), (169.5, 480), (412, 233.3)]:
        c, r = T.ref_to_tile(x, y)
        x2, y2 = T.tile_to_ref(c, r)
        assert math.isclose(x, x2, abs_tol=1e-9) and math.isclose(y, y2, abs_tol=1e-9)


def test_tile_centres_and_edges():
    assert T.tile_to_ref(0, 0)[0] == pytest.approx(T.X0 + T.TILE_W / 2)
    assert T.ref_to_tile(*T.tile_to_ref(5, 20)) == pytest.approx((5, 20))
    assert T.tile_of(*T.tile_to_ref(17, 31)) == (17, 31)
    assert T.tile_of(T.FIELD_LEFT_X + 1, T.RIVER_BOTTOM_Y + 1) == (0, 17)
    assert T.ref_to_tile(T.CENTRE_X, T.RIVER_CENTRE_Y) == pytest.approx((8.5, 15.5))
    assert T.ref_to_tile(T.FIELD_RIGHT_X - 0.01, 0)[0] < 17.5


def test_distance_and_lanes():
    assert T.distance_tiles((0, 0), (3, 4)) == 5
    assert T.lane_of_col(3) == "left" and T.lane_of_col(14) == "right"
    assert T.lane_of_col(8) == "left" and T.lane_of_col(9) == "right"
    assert T.lane_of_col(8.5) == "right"  # exactly on the centre line: documented tie goes right


def test_tiles_from_river():
    assert T.tiles_from_river(T.RIVER_CENTRE_Y) == 0
    assert T.tiles_from_river(T.river_bank_y(4)) == pytest.approx(4.0)
    assert T.tiles_from_river(T.RIVER_TOP_Y - 2 * T.ROW_PITCH) == pytest.approx(-2.0)
    assert T.river_bank_y(4) == pytest.approx(476.25, abs=0.1)


def test_deploy_zone_base_rule():
    assert T.deploy_zone_ok(9, 20) and T.deploy_zone_ok(0, 17) and T.deploy_zone_ok(17, 31)
    assert not T.deploy_zone_ok(9, 16) and not T.deploy_zone_ok(3, 14) and not T.deploy_zone_ok(-1, 20)
    assert not T.deploy_zone_ok(18, 20) and not T.deploy_zone_ok(5, 32)


def test_key_placements_on_own_side_and_mirrored():
    kp = T.KEY_PLACEMENTS
    assert T.tiles_from_river(kp["centre_pull"]["y"]) == pytest.approx(4.0, abs=0.01)
    assert kp["centre_pull"]["x"] == pytest.approx(T.CENTRE_X, abs=0.1)
    for k, v in kp.items():
        if "enemy" in k:
            assert not T.deploy_zone_ok(v["col"], v["row"])
        else:
            assert T.deploy_zone_ok(v["col"], v["row"]), k
    for a, b in [("front_of_left_princess", "front_of_right_princess"), ("skeleton_pull_left", "skeleton_pull_right")]:
        assert kp[a]["y"] == kp[b]["y"]
    assert kp["front_of_left_princess"]["x"] + kp["front_of_right_princess"]["x"] == pytest.approx(2 * T.CENTRE_X, abs=0.2)


@pytest.mark.parametrize("frame", [GREEN, SAND, SAND_END])
def test_checkerboard_residual_under_threshold(frame):
    if not frame.exists():
        pytest.skip("frame missing")
    res = M.residuals(frame)
    for name, (n, rms, _mean) in res.items():
        assert n >= 4, (frame.name, name, n)
        assert rms < RMS_LIMIT_PX, (frame.name, name, rms)


@pytest.mark.parametrize("frame", [SAND, SAND_END, GREEN])
def test_column_fit_matches_constants(frame):
    if not frame.exists():
        pytest.skip("frame missing")
    fit = M.fit_columns(frame)
    assert abs(fit["x0"] - T.X0) < 1.0
    assert abs(fit["w"] - T.TILE_W) < 0.25      # 18 columns: 0.25 px/col is under 4.5 px at the right edge


def test_arena_is_18_columns_wide():
    # left and right grass edge of the green frame, from the dark hedge/wood to grass transition at y 300
    im = M.load_ref(GREEN)
    hsv = cv2.cvtColor(im, cv2.COLOR_BGR2HSV)
    grass = (hsv[:, :, 0] >= 33) & (hsv[:, :, 0] <= 42) & (hsv[:, :, 1] > 120) & (hsv[:, :, 2] > 120)
    row = grass[290:300].mean(0) > 0.8
    xs = np.nonzero(row)[0]
    assert abs(xs.min() - T.FIELD_LEFT_X) < 4 and abs(xs.max() + 1 - T.FIELD_RIGHT_X) < 4
    assert abs((xs.max() + 1 - xs.min()) / T.TILE_W - 18) < 0.3


def _water_rows(path):
    im = M.load_ref(path)
    hsv = cv2.cvtColor(im, cv2.COLOR_BGR2HSV)
    water = (hsv[:, :, 0] >= 78) & (hsv[:, :, 0] <= 92) & (hsv[:, :, 1] > 100) & (hsv[:, :, 2] > 130)
    ys = np.nonzero(water[:, 200:245].mean(1) > 0.9)[0]
    return ys.min(), ys.max() + 1


def test_river_where_measured_green():
    top, bottom = _water_rows(GREEN)
    assert abs(bottom - T.RIVER_BOTTOM_Y) <= 2.5          # lower bank
    assert T.RIVER_TOP_Y <= top <= T.RIVER_TOP_Y + 12     # water starts under the dark bank lip
    assert T.RIVER_ROWS == (15, 16) and T.tile_of(200, 380)[1] in T.RIVER_ROWS


@pytest.mark.parametrize("frame", [SAND, SAND_END])
def test_river_where_measured_sand(frame):
    if not frame.exists():
        pytest.skip("frame missing")
    lab = cv2.cvtColor(M.load_ref(frame), cv2.COLOR_BGR2LAB).astype(np.float32)
    prof = lab[:, np.r_[110:136, 200:245, 345:385], :].mean(1)
    d = np.abs(np.diff(prof, axis=0)).sum(1)
    top = 355 + int(np.argmax(d[355:380])) + 1
    bot = 395 + int(np.argmax(d[395:415])) + 1
    assert abs(top - T.RIVER_TOP_Y) <= 2.5 and abs(bot - T.RIVER_BOTTOM_Y) <= 2.5


def test_bridge_columns_green():
    im = M.load_ref(GREEN)
    hsv = cv2.cvtColor(im, cv2.COLOR_BGR2HSV)
    wood = (hsv[:, :, 0] >= 10) & (hsv[:, :, 0] <= 24) & (hsv[:, :, 1] > 60) & (hsv[:, :, 2] > 150)
    for (xa, xb), col in zip([(120, 230), (370, 460)], T.BRIDGE_COLS):
        xs = np.nonzero(wood[345:430, xa:xb].any(0))[0] + xa
        centre = (xs.min() + xs.max() + 1) / 2
        assert abs(T.ref_to_tile(centre, 386)[0] - col) < 0.2
        assert 1.7 < (xs.max() + 1 - xs.min()) / T.TILE_W < 2.1   # sprite about 2 tiles wide


def test_towers_sit_at_measured_columns_green():
    im = M.load_ref(GREEN)
    hsv = cv2.cvtColor(im, cv2.COLOR_BGR2HSV).astype(int)
    grass = (hsv[:, :, 0] >= 30) & (hsv[:, :, 0] <= 45) & (hsv[:, :, 1] > 110) & (hsv[:, :, 2] > 110)
    non = cv2.morphologyEx((~grass).astype(np.uint8), cv2.MORPH_OPEN, np.ones((3, 3), np.uint8)) > 0
    boxes = {"own_left": (125, 215, 475, 600), "own_right": (385, 470, 475, 600), "own_king": (240, 345, 540, 660),
             "enemy_left": (125, 215, 160, 262), "enemy_right": (385, 470, 160, 262), "enemy_king": (240, 345, 80, 200)}
    for name, (x0, x1, y0, y1) in boxes.items():
        ys, xs = np.nonzero(non[y0:y1, x0:x1])
        sx0, sx1 = x0 + np.percentile(xs, 1), x0 + np.percentile(xs, 99)
        sy0, sy1 = y0 + np.percentile(ys, 1), y0 + np.percentile(ys, 99)
        bx0, by0, bx1, by1 = T.TOWER_SPRITES[name]
        assert max(abs(sx0 - bx0), abs(sx1 - bx1), abs(sy0 - by0), abs(sy1 - by1)) <= 4, name
        cmin, cmax, _rmin, _rmax = T.TOWERS[name]
        centre_col = T.ref_to_tile((bx0 + bx1) / 2, 0)[0]
        assert abs(centre_col - (cmin + cmax) / 2) <= 0.6, name   # sprite centre within 0.6 tile of footprint centre
