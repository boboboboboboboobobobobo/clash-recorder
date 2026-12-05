"""Recorder cycle 3: contour-based badge components (identical to full-arena labelling), slot cache alternates."""
import glob
from pathlib import Path

import cv2
import numpy as np
import pytest

from clash_recorder import units as U
from clash_recorder.analyze import SlotCache, load_config

ROOT = Path(__file__).resolve().parent.parent
CFG = load_config(ROOT / "config.json")
FRAMES = sorted(glob.glob(str(ROOT / "tests" / "fixtures" / "*.jpg")))


def _reference(m, sx, sy, u):
    """The pre-cycle-3 candidate set: connectedComponentsWithStats over the whole mask, same size gate."""
    n, labels, stats, cents = cv2.connectedComponentsWithStats(m, connectivity=8)
    out = []
    for i in range(1, n):
        bx, by, bw, bh, area = (int(v) for v in stats[i])
        rw, rh = bw / sx, bh / sy
        if u["min_px"] <= rh <= u["max_px"] and u["min_px"] <= rw <= 4 * u["max_px"]:
            out.append((bx, by, bw, bh, area, float(cents[i][0]), float(cents[i][1])))
    return out


@pytest.mark.parametrize("path", FRAMES[:12])
def test_contour_components_equal_full_labelling(path):
    img = cv2.imread(path)
    if img is None:
        pytest.skip("unreadable")
    u = CFG["units"]
    h, w = img.shape[:2]
    sx, sy = w / CFG["ref_size"][0], h / CFG["ref_size"][1]
    ax0, ay0, ax1, ay1 = u["arena_roi"]
    hsv = cv2.cvtColor(img[int(ay0 * sy):int(ay1 * sy), int(ax0 * sx):int(ax1 * sx)], cv2.COLOR_BGR2HSV)
    for spec in u["enemy_badge"] + [u["friendly_badge"]]:
        m = U._mask_hsv(hsv, tuple(spec["hsv_lo"]), tuple(spec["hsv_hi"]),
                        tuple(spec["hsv_lo2"]) if "hsv_lo2" in spec else None, tuple(spec["hsv_hi2"]) if "hsv_hi2" in spec else None)
        m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, U._K3)
        got = []
        for bx, by, bw, bh, comp in U._components(m, sx, sy, u):
            area = int(np.count_nonzero(comp))
            ys, xs = np.nonzero(comp)
            got.append((bx, by, bw, bh, area, (int(xs.sum()) + bx * area) / area, (int(ys.sum()) + by * area) / area))
        assert sorted(got) == sorted(_reference(m, sx, sy, u))      # same components; order only matters for same-spot dedupe (sorted after)


def test_components_inside_a_hole_are_found():
    m = np.zeros((80, 80), np.uint8)
    cv2.rectangle(m, (5, 5), (74, 74), 255, 3)          # a big ring (too big to be a badge)
    m[30:45, 30:45] = 255                                 # a badge-sized blob inside its hole
    u = CFG["units"]
    got = [(bx, by, bw, bh) for bx, by, bw, bh, _ in U._components(m, 1.0, 1.0, u)]
    assert got == [(30, 30, 15, 15)]


def test_slot_cache_keeps_the_grey_picture_of_the_same_card():
    rng = np.random.default_rng(1)
    colour = rng.integers(0, 255, (25, 20), dtype=np.uint8)
    grey = (colour // 3).astype(np.uint8)
    c = SlotCache(1, keep=4)
    assert c.lookup(0, colour) == (False, None)
    c.store(0, colour, "Knight", 3)
    assert c.lookup(0, grey) == (False, None)            # first time greyed: identified
    c.store(0, grey, "Knight", 3)
    assert c.lookup(0, colour) == (True, "Knight")       # back to colour: no new identification
    assert c.cost[0] == 3 and c.alt_hits == 1
    assert c.lookup(0, grey) == (True, "Knight")
    c.reset()
    assert c.lookup(0, colour) == (False, None)
    plain = SlotCache(1)                                  # default: no alternates (old behaviour)
    plain.store(0, colour, "Knight", 3)
    plain.lookup(0, grey)
    plain.store(0, grey, "Knight", 3)
    assert plain.lookup(0, colour) == (False, None)


def test_ranged_flag_when_a_track_stops_short_and_not_after_contact():
    from clash_recorder import track_typing as TT
    st = {}
    for i in range(10):                                   # walks down the right lane past the river
        TT.stop_update(st, i * 0.1, 410.0, 330.0 + i * 15.0, [])
    y = 330.0 + 9 * 15.0                                  # 465: ~2.4 rows above our right tower box (y 508) -> ~2.4 tiles
    for i in range(15):
        TT.stop_update(st, 1.0 + i * 0.1, 410.0, y, [(410.0, y + 90.0)])
    assert not st.get("ranged") and not st.get("contact")   # 2.4 tiles: neither melee contact nor range 3.5+
    st2 = {}
    for i in range(8):
        TT.stop_update(st2, i * 0.1, 410.0, 300.0 + i * 15.0, [])
    for i in range(15):                                   # stops at y 405: ~5.7 rows short of the tower, nothing closer
        TT.stop_update(st2, 0.8 + i * 0.1, 410.0, 405.0, [])
    assert st2.get("ranged")
    st3 = {"contact": True}
    for i in range(8):
        TT.stop_update(st3, i * 0.1, 410.0, 300.0 + i * 15.0, [])
    for i in range(15):
        TT.stop_update(st3, 0.8 + i * 0.1, 410.0, 405.0, [])
    assert not st3.get("ranged")


def test_public_offers_spear_goblins_for_a_ranged_goblins_track():
    from clash_recorder import track_typing as TT

    class _T:
        model = None
        examples = []
    tt = TT.TrackTyper(_T(), warm=False)
    tt.builders["enemy"].tracks[1] = {"id": 1, "points": [(0.0, 410.0, 405.0)], "first_t": 0.0}
    tt.state[("enemy", 1)] = {"guess": {"type": "Goblins", "type_p": 0.6, "candidates": [], "coarse": {}, "group": None},
                              "ranged": True}
    out = tt.public({"team": "enemy", "track_id": 1}, 1.0)
    assert out["ranged"] and out["type_behaviour"] == "Spear Goblins"
    assert out["type"] == ("Spear Goblins" if TT.RELABEL_BY_BEHAVIOUR else "Goblins")


def _king_run(seq, t0=10.0, princess=1890):
    from clash_recorder.towers import BarRead, TowerTracker
    tt = TowerTracker()
    for i in range(3):
        tt.update({"your_left": BarRead(True, 1.0, str(princess), princess, 0.9)}, 0.1 * i)
    pubs = []
    for i, r in enumerate(seq):
        tt.update({"your_king": r}, t0 + 0.05 * i)
        pubs.append(tt.publish()["towers_abs"].get("your_king"))
    return pubs


def test_king_max_is_not_learned_from_a_filling_bar():
    from clash_recorder.towers import BarRead
    pubs = _king_run([BarRead(True, 0.418, "3096", 3096, 0.52), BarRead(True, 1.0), BarRead(True, 1.0, "3056", 3056, 0.51),
                      BarRead(True, 1.0)])          # 235921_m2 74.05 s
    assert all(p is None or p <= 3100 for p in pubs), pubs


def test_king_bar_misread_does_not_beat_confident_digits():
    from clash_recorder.towers import BarRead
    full = BarRead(True, 1.0, "3056", 3056, 0.9)
    bad_dig = BarRead(True, 0.222, "3050", 3050, 0.67)
    bad_bar = BarRead(True, 0.222)
    pubs = _king_run([full] * 40 + [bad_dig, bad_bar, bad_bar, bad_bar, bad_bar, bad_bar, BarRead(True, 0.97)])   # 235921_m3 27.5 s
    assert min(p for p in pubs if p is not None) >= 2900, pubs[-8:]
