"""Unit health: the v2 bar reader (units.read_hp_bar) and the per-track filter in units.UnitSmoother (2026-12-07)."""
from pathlib import Path

import cv2
import numpy as np

from clash_recorder.analyze import load_config
from clash_recorder.layout import LayoutCache
from clash_recorder.units import HP_TRUST, UnitSmoother, detect_units, read_hp_bar

ROOT = Path(__file__).resolve().parent.parent
FIX = Path(__file__).resolve().parent / "fixtures"
CFG = load_config(ROOT / "config.json")
SX, SY = 730 / 524, 1200 / 868


def _frame(name):
    img, _ = LayoutCache(enabled=True).rectify(cv2.imread(str(FIX / name)))
    return detect_units(img, CFG)


def _at(units, x, y, tol=4):
    return next(u for u in units if abs(u["x"] - x) <= tol and abs(u["y"] - y) <= tol)


# ---- reader on recorded frames (values measured on the pixels) -------------------------------------------------------------------

def test_long_enemy_bars_are_read_not_taken_for_full_health():
    # v1 read all three as 1.0 (its window capped the bar at 24 ref px); the bars are 35-37 ref px long
    b = _at(_frame("enemy_buildings_211623_008.jpg"), 152.2, 272.2)
    assert abs(b["hp"] - 0.86) <= 0.08 and b["hp_conf"] >= HP_TRUST and b["hp_bar_seen"]
    us = _frame("attacker_at_our_tower_211623_046.jpg")
    assert abs(_at(us, 175.1, 253.6)["hp"] - 0.81) <= 0.08
    giant = _at(us, 391.9, 452.8)
    assert abs(giant["hp"] - 0.31) <= 0.08 and giant["hp_conf"] >= HP_TRUST


def test_an_empty_bar_is_reported_but_not_trusted():
    hut = _at(_frame("attacker_at_our_tower_211623_076.jpg"), 158.6, 299.0)     # a decayed building, bar all dark
    assert hut["hp"] <= 0.05 and hut["hp_conf"] < HP_TRUST


def test_units_without_a_bar_are_full_and_a_badge_on_the_bar_spot_lowers_the_confidence():
    us = _frame("units_7_enemies.png")
    assert all(u["hp"] == 1.0 and not u["hp_bar_seen"] for u in us)
    assert {u["hp_why"] for u in us} <= {"nobar", "nobar_occluded"}
    assert all(u["hp_conf"] < HP_TRUST for u in us if u["hp_why"] == "nobar_occluded")


# ---- reader on drawn bars -------------------------------------------------------------------------------------------------------

def _hsv(h, s, v):
    return [int(c) for c in cv2.cvtColor(np.uint8([[[h, s, v]]]), cv2.COLOR_HSV2BGR)[0, 0]]


SAND, BADGE, FILL, REM, EDGE = _hsv(15, 120, 230), _hsv(172, 210, 190), _hsv(175, 220, 225), _hsv(165, 120, 100), _hsv(170, 200, 60)


def _draw(img, x, y, frac, length=30):
    """An enemy badge centred at (x, y) reference px with a bar `length` ref px long filled to `frac`. Returns the badge box (image px)."""
    bx0, by0, bx1, by1 = int((x - 7) * SX), int((y - 7) * SY), int((x + 7) * SX), int((y + 7) * SY)
    img[by0:by1, bx0:bx1] = BADGE
    img[by0 + 6:by1 - 6, bx0 + 7:bx1 - 7] = (255, 255, 255)                      # the level digit
    ly0, ly1 = int((y - 3) * SY), int((y + 3) * SY)
    x0, x1 = bx1, bx1 + int(length * SX)
    img[ly0:ly1, x0:x1 + 2] = EDGE
    xf = x0 + int(round(frac * (x1 - x0)))
    img[ly0 + 1:ly1 - 1, x0:xf] = FILL
    img[ly0 + 1:ly1 - 1, xf:x1] = REM
    return (bx0, by0, bx1, by1)


def _canvas():
    img = np.zeros((1200, 730, 3), np.uint8)
    img[:] = SAND
    return img


def test_drawn_bars_read_their_fill_fraction():
    for frac in (0.1, 0.35, 0.6, 0.9):
        for length in (18, 30, 50):
            img = _canvas()
            r = read_hp_bar(img, "enemy", _draw(img, 200, 300, frac, length), SX, SY)
            assert r["seen"] and abs(r["hp"] - frac) <= 0.06 and r["conf"] >= HP_TRUST, (frac, length, r)


def test_a_badge_box_that_took_in_part_of_the_fill_still_reads_the_whole_fill():
    img = _canvas()
    bx0, by0, bx1, by1 = _draw(img, 200, 300, 0.3, 30)
    r = read_hp_bar(img, "enemy", (bx0, by0, bx1 + int(5 * SX), by1), SX, SY)     # the detector's box ran 5 ref px into the red fill
    assert abs(r["hp"] - 0.3) <= 0.07


def test_another_badge_on_the_bar_or_a_tall_red_blob_makes_the_read_doubtful():
    img = _canvas()
    box = _draw(img, 200, 300, 0.8, 40)
    other = _draw(img, 230, 302, 1.0, 1)
    assert read_hp_bar(img, "enemy", box, SX, SY, (other,))["conf"] < HP_TRUST
    img = _canvas()
    box = _draw(img, 200, 300, 0.5, 30)
    img[int(285 * SY):int(318 * SY), box[2]:box[2] + int(30 * SX)] = FILL             # a red sprite / spell over the bar
    assert read_hp_bar(img, "enemy", box, SX, SY)["conf"] < HP_TRUST


def test_no_bar_reads_full_health():
    img = _canvas()
    bx0, by0, bx1, by1 = _draw(img, 200, 300, 0.5, 30)
    img[int(290 * SY):int(310 * SY), bx1:] = SAND                                   # erase the bar
    r = read_hp_bar(img, "enemy", (bx0, by0, bx1, by1), SX, SY)
    assert r["hp"] == 1.0 and not r["seen"]


# ---- per-track filter ----------------------------------------------------------------------------------------------------------

def _u(hp, conf=0.9, seen=None, x=200.0, y=300.0, team="enemy"):
    return {"team": team, "x": x, "y": y, "hp": hp, "hp_conf": conf, "hp_bar_seen": hp < 0.995 if seen is None else seen}


def _run(reads, dt=0.05, sm=None):
    sm = sm or UnitSmoother()
    return [sm.update(i * dt, [r])[0] for i, r in enumerate(reads)]


def test_fresh_unit_without_a_bar_is_full_and_a_first_low_read_waits_for_confirmation():
    out = _run([_u(1.0, 0.7)])
    assert out[0]["hp"] == 1.0 and out[0]["hp_src"] == "nobar"
    out = _run([_u(0.03), _u(1.0, 0.7), _u(1.0, 0.7)])               # Barbarian at full health, one misread of a neighbour's bar
    assert [o["hp"] for o in out] == [1.0, 1.0, 1.0] and out[0]["hp_src"] == "unconfirmed" and out[0]["hp_conf"] < HP_TRUST
    out = _run([_u(0.03), _u(0.04)])                                   # two agreeing reads: a real near-dead unit
    assert out[1]["hp"] <= 0.05 and out[1]["hp_conf"] >= HP_TRUST


def test_doubtful_reads_never_reach_hp():
    out = _run([_u(0.9)] + [_u(0.02, conf=0.3)] * 40)                  # occluded bar read near empty for 2 s
    assert all(o["hp"] == 0.9 for o in out) and all(o["hp_conf"] < HP_TRUST for o in out[1:])
    assert all(o["hp_raw"] == 0.02 for o in out[1:])


def test_health_does_not_rise_without_a_second_read():
    out = _run([_u(0.4), _u(0.4), _u(0.9), _u(0.42), _u(0.38)])
    assert [o["hp"] for o in out] == [1.0, 0.4, 0.4, 0.4, 0.38]
    out = _run([_u(0.4), _u(0.4), _u(0.9), _u(0.88)])                 # healer / a track that had another unit's value: confirmed
    assert out[2]["hp"] == 0.4 and out[3]["hp"] >= 0.85


def test_a_hidden_bar_holds_the_value_then_resets_after_a_second():
    out = _run([_u(0.5), _u(0.5)] + [_u(1.0, 0.7)] * 30)
    assert out[2]["hp"] == 0.5 and out[2]["hp_src"] == "held"
    reset = [i for i, o in enumerate(out) if o["hp_src"] == "reset"]
    assert len(reset) == 1 and 0.95 <= (reset[0] - 2) * 0.05 <= 1.1 and out[reset[0]]["hp_conf"] < HP_TRUST
    assert all(o["hp"] == 0.5 for o in out[2:reset[0]]) and out[-1]["hp"] == 1.0 and out[-1]["hp_src"] == "nobar"


def test_swarm_units_keep_their_own_health_when_the_list_order_changes():
    sm = UnitSmoother()
    a, b = dict(x=200.0, y=300.0), dict(x=214.0, y=300.0)
    sm.update(0.0, [_u(0.3, **a), _u(1.0, 0.7, **b)])
    sm.update(0.05, [_u(0.3, **a), _u(1.0, 0.7, **b)])
    # next frame: b listed first, and b moved towards a's old spot (closer to a than to its own track by list-order matching)
    out = sm.update(0.1, [_u(1.0, 0.7, x=207.0, y=300.0), _u(0.3, x=196.0, y=300.0)])
    hp = {o["x"]: o["hp"] for o in out if not o["stale"]}
    assert hp[207.0] == 1.0 and hp[196.0] == 0.3


def test_output_keeps_hp_a_float_and_hides_the_filter_state():
    out = _run([_u(0.7), _u(0.6)])
    assert isinstance(out[-1]["hp"], float) and not any(k.startswith("_") for k in out[-1])
    plain = UnitSmoother().update(0.0, [{"team": "enemy", "x": 1.0, "y": 2.0, "hp": 0.5}])[0]   # older callers: no hp_conf
    assert plain["hp"] == 1.0 and plain["hp_src"] == "unconfirmed"
