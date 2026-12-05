"""Layout detection on real frames of different window shapes (tests/fixtures/shapes: 11 home-screen captures of the live window
resized 2026-11-26, and real battle frames at 730x1200, 701x1154, 683x1123 and 624x1154) plus synthetic re-shapes of standard
battle frames. Reading accuracy is compared with the standard shape."""
import glob
import json
import time
from pathlib import Path

import cv2
import numpy as np
import pytest

from clash_recorder.analyze import analyze_window_image
from clash_recorder.identify import Identifier
from clash_recorder.layout import (Layout, LayoutCache, STD_VIEWPORT, detect_layout, has_title_bar, measure_arena, measure_strip,
                                   reshape_like_game)

ROOT = Path(__file__).resolve().parent.parent
FIX = ROOT / "tests" / "fixtures" / "shapes"
CFG = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
IDENT = Identifier(ROOT / "exemplars", CFG["slot_inner_margin"])


def _img(name):
    im = cv2.imread(str(FIX / name))
    assert im is not None, name
    return im


def _truth_bbox(im):
    """Game rectangle of a home capture with black bars: bounding box of the non-black columns and rows."""
    g = im.max(axis=2)
    h, w = g.shape
    inner = g[46:h - 5, 2:w - 5]
    c = np.where((inner > 10).mean(axis=0) > 0.4)[0]
    r = np.where((inner > 10).mean(axis=1) > 0.4)[0]
    return c.min() + 2, r.min() + 46, c.max() + 3, r.max() + 47


HOME = sorted(glob.glob(str(FIX / "home_*.jpg")))


@pytest.mark.parametrize("path", HOME, ids=[Path(p).stem for p in HOME])
def test_viewport_found_on_every_home_shape(path):
    im = cv2.imread(path)
    lay = detect_layout(im)
    assert lay is not None and lay.confidence >= 0.5
    truth = _truth_bbox(im)
    assert max(abs(a - b) for a, b in zip(lay.viewport, truth)) <= 2.0, (lay.viewport, truth)
    assert lay.strip_dy == 0.0 and not lay.arena_seen          # a menu has neither a hand strip nor bridges


def _drop(im, lay):
    """Centroid of the magenta elixir drop drawn at a fixed place on the Decks screen."""
    x0, y0, x1, y1 = lay.viewport
    vw, vh = x1 - x0, y1 - y0
    hsv = cv2.cvtColor(im, cv2.COLOR_BGR2HSV)
    ya, yb, xa, xb = int(y0 + 0.60 * vh), int(y0 + 0.74 * vh), int(x0), int(x0 + 0.3 * vw)
    ys, xs = np.nonzero(cv2.inRange(hsv[ya:yb, xa:xb], (140, 120, 150), (165, 255, 255)))
    return xs.mean() + xa, ys.mean() + ya


def _ok_button_x(im, lay):
    x0, y0, x1, y1 = lay.viewport
    hsv = cv2.cvtColor(im, cv2.COLOR_BGR2HSV)
    ya = int(y1 - 0.075 * (y1 - y0))
    ys, xs = np.nonzero(cv2.inRange(hsv[ya:int(y1)], (100, 120, 200), (112, 255, 255)))
    return xs.mean()


def test_reference_to_screen_hits_known_buttons_on_every_shape():
    """The elixir drop and the OK button are measured in the 730x1200 capture, converted to reference px, and mapped back with
    each other shape's layout: within 4 px (drop, both axes; OK button, horizontal only, because the menu's own bottom bar
    has no hand strip, so a vertical strip offset is not defined for it)."""
    std = _img("home_730x1200.jpg")
    ls = detect_layout(std)
    drop_ref = ls.frame_to_ref(*_drop(std, ls))
    ok_ref = ls.frame_to_ref(_ok_button_x(std, ls), 1160)
    for path in HOME:
        im = cv2.imread(path)
        lay = detect_layout(im)
        dx, dy = _drop(im, lay)
        fx, fy = lay.ref_to_frame(*drop_ref)
        assert abs(fx - dx) <= 4.0 and abs(fy - dy) <= 4.0, (path, (fx, fy), (dx, dy))
        assert abs(lay.ref_to_frame(*ok_ref)[0] - _ok_button_x(im, lay)) <= 4.0, path


def test_ref_to_screen_roundtrip_and_window_offset():
    lay = detect_layout(_img("battle_w624_strip_lower.jpg"))
    rect = type("R", (), {"left": 1188, "top": 30})()
    for ref in ((100, 100), (262, 434), (330, 780), (480, 845)):
        sx, sy = lay.ref_to_screen(rect, *ref)
        back = lay.screen_to_ref(rect, sx, sy)
        assert abs(back[0] - ref[0]) <= 0.6 and abs(back[1] - ref[1]) <= 0.6
    lay2 = Layout.from_dict(json.loads(json.dumps(lay.as_dict())))
    assert lay2.ref_to_frame(330, 780) == pytest.approx(lay.ref_to_frame(330, 780), abs=0.2)


def test_standard_frame_is_native_and_not_copied():
    im = _img("battle_std730.jpg")
    lay = detect_layout(im)
    assert lay.native and lay.name == "standard" and lay.viewport == STD_VIEWPORT
    assert lay.rectify(im) is im
    # identity: the standard layout keeps the old linear mapping x * window_w / 524
    assert lay.ref_to_frame(262, 434) == pytest.approx((262 * 730 / 524, 434 * 1200 / 868), abs=0.01)


def test_game_only_crops_are_left_alone():
    crop = cv2.imread(str(ROOT / "tests" / "fixtures" / "elixir4_full_hand.png"))
    assert not has_title_bar(crop)
    assert detect_layout(crop) is None
    out, lay = LayoutCache().rectify(crop)
    assert out is crop and lay is None


EXPECTED = {   # read by eye from the frames
    "battle_probe683.jpg": (10.0, ["Spear Goblins", "Musketeer", "Skeletons", "Archers"]),
    "battle_w624.jpg": (10.0, ["Fireball", "Knight", "Mini P.E.K.K.A", "Skeletons"]),
    "battle_w624_strip_lower.jpg": (10.0, ["Skeletons", "Arrows", "Giant", "Fireball"]),
    "battle_w701_strip_lower.jpg": (4.0, ["Fireball", "Mini P.E.K.K.A", "Musketeer", "Giant"]),
    "battle_std730.jpg": (10.0, ["Skeletons", "Knight", "Fireball", "Arrows"]),
}


@pytest.mark.parametrize("name", sorted(EXPECTED))
def test_real_battle_frames_of_other_shapes_read_elixir_and_hand(name):
    im = _img(name)
    r = analyze_window_image(detect_layout(im).rectify(im), CFG, IDENT)
    elixir, hand = EXPECTED[name]
    assert r.in_battle_hud
    assert r.elixir == pytest.approx(elixir, abs=0.6)
    assert [s.name for s in r.slots] == hand


def test_towers_read_on_non_standard_real_frames():
    im = _img("battle_w624.jpg")
    r = analyze_window_image(detect_layout(im).rectify(im), CFG, IDENT)
    assert all(r.towers[k] is not None and r.towers[k] > 0.9 for k in ("enemy_left", "enemy_right", "your_left", "your_right"))
    im = _img("battle_probe683.jpg")
    r = analyze_window_image(detect_layout(im).rectify(im), CFG, IDENT)
    assert r.towers["enemy_left"] > 0.9 and r.towers["enemy_right"] > 0.9


def test_hand_strip_offset_and_arena_shift_are_measured():
    low = detect_layout(_img("battle_w624_strip_lower.jpg"))
    assert low.strip_dy == pytest.approx(17.0, abs=2.0)
    assert low.arena_seen and low.arena[1] == pytest.approx(-10.0, abs=4.0)
    ok = detect_layout(_img("battle_w624.jpg"))
    assert abs(ok.strip_dy) <= 2.0 and abs(ok.arena[1]) < 1e-6
    assert measure_strip(_img("battle_w624.jpg"), ok.viewport) == pytest.approx(0.4, abs=1.5)
    assert measure_arena(_img("battle_w624_strip_lower.jpg"), low.viewport) is not None


SOURCES = sorted(glob.glob(str(FIX / "battle_std730*.jpg")))
SHAPES = [(577, 1154), (624, 1154), (701, 1154), (830, 1154), (900, 1154), (500, 1154), (701, 900)]


@pytest.mark.parametrize("w,h", SHAPES, ids=[f"{w}x{h}" for w, h in SHAPES])
def test_synthetic_reshapes_read_like_the_standard_shape(w, h):
    """Standard battle frames re-shaped to other aspects (0.43 to 0.78, title bar added) read the same elixir, hand and towers
    as the original and find the units at the same reference positions (within 10 px)."""
    el_ok = hand_ok = tw_ok = tw_n = un_ok = un_n = 0
    for f in SOURCES:
        im = cv2.imread(f)
        base = analyze_window_image(im, CFG, IDENT)
        fr = reshape_like_game(im, w, h)
        lay = detect_layout(fr)
        assert lay is not None and not lay.native
        got = analyze_window_image(lay.rectify(fr), CFG, IDENT)
        el_ok += base.elixir is not None and got.elixir is not None and abs(base.elixir - got.elixir) <= 0.3
        hand_ok += [s.name for s in base.slots] == [s.name for s in got.slots]
        for k, v in base.towers.items():
            tw_n += 1
            g = got.towers.get(k)
            tw_ok += (v is None and g is None) or (v is not None and g is not None and abs(v - g) <= 0.05)
        for u in base.units:
            un_n += 1
            un_ok += any(u["team"] == o["team"] and abs(u["x"] - o["x"]) <= 10 and abs(u["y"] - o["y"]) <= 10 for o in got.units)
    assert el_ok >= len(SOURCES) - 1 and hand_ok >= len(SOURCES) - 1
    assert tw_ok >= 0.85 * tw_n
    assert un_ok >= 0.75 * un_n


def test_cache_detects_once_and_again_on_size_change_or_failures():
    cache = LayoutCache(recheck_s=4.0, fail_limit=3)
    im = _img("battle_w624.jpg")
    for i in range(20):
        cache.get(im, now=i * 0.1)
    assert cache.detections == 1
    cache.get(im, now=10.0)                       # recheck period passed
    assert cache.detections == 2
    cache.get(_img("battle_probe683.jpg"), now=10.1)   # another size
    assert cache.detections == 3 and cache.layout.frame_size == (683, 1123)
    for _ in range(3):
        cache.report_failure(False)
    cache.get(_img("battle_probe683.jpg"), now=10.2)
    assert cache.detections == 4
    out, lay = LayoutCache(enabled=False).rectify(im)
    assert out is im and lay is None


def test_detection_and_warp_are_cheap():
    im = _img("battle_w624_strip_lower.jpg")
    lay = detect_layout(im)
    t = time.perf_counter()
    for _ in range(10):
        lay.rectify(im)
    warp_ms = (time.perf_counter() - t) * 100
    t = time.perf_counter()
    for _ in range(10):
        detect_layout(im)
    det_ms = (time.perf_counter() - t) * 100
    assert warp_ms < 25 and det_ms < 40            # generous: measured about 2 ms and 3 ms
