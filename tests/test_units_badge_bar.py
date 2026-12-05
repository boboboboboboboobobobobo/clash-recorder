"""Damaged enemy units whose HP bar touches their badge (attackers at our tower, buildings). Frames: state/audit_snaps of the live run
20261126-211623 (copied to tests/fixtures/): #76 a Giant hitting our right tower (tower 535 -> 407 -> 276 HP over the next snaps, nothing
was published), #46 the same Giant earlier, #8 the enemy Goblin Hut and Tombstone at full HP (buildings always show a bar)."""
from pathlib import Path

import cv2
import numpy as np

from clash_recorder.analyze import load_config
from clash_recorder.layout import LayoutCache
from clash_recorder.units import _split_badge_from_bar, detect_units

ROOT = Path(__file__).resolve().parent.parent
CFG = load_config(ROOT / "config.json")
FIX = ROOT / "tests" / "fixtures"


def _enemies(name):
    img, _ = LayoutCache(enabled=True).rectify(cv2.imread(str(FIX / name)))
    return [d for d in detect_units(img, CFG) if d["team"] == "enemy"]


def _near(units, x, y, tol=8):
    return [d for d in units if abs(d["x"] - x) <= tol and abs(d["y"] - y) <= tol]


def test_giant_hitting_our_tower_is_detected():
    hits = _near(_enemies("attacker_at_our_tower_211623_076.jpg"), 414, 453)
    assert len(hits) == 1
    assert 0.3 <= hits[0]["hp"] <= 0.75            # damaged by the tower: the bar is read from the split badge
    assert _near(_enemies("attacker_at_our_tower_211623_046.jpg"), 392, 453)


def test_enemy_buildings_with_bars_are_detected():
    found = _enemies("enemy_buildings_211623_008.jpg")
    assert _near(found, 152, 272)                     # Goblin Hut badge "5" with its bar
    assert type(found[0]["x"]) is float              # plain floats in latest.json


def test_friendly_ghost_on_our_tower_is_dropped_but_walkers_and_enemies_stay():
    from clash_recorder.units import OUR_TOWER_GHOST_BOXES, GhostFilter
    g = GhostFilter(OUR_TOWER_GHOST_BOXES, team="friendly")
    out = []
    for k in range(20):                               # 0.25 s apart: the (432,528) cell of run 220241 plus a walking Knight and an enemy
        t = k * 0.25
        out = g.update(t, [{"team": "friendly", "x": 432.0, "y": 528.0}, {"team": "friendly", "x": 420.0, "y": 530.0 - 8 * k},
                           {"team": "enemy", "x": 414.0, "y": 530.0}])
    assert {(u["team"], u["x"]) for u in out} == {("friendly", 420.0), ("enemy", 414.0)}
    assert g.dropped > 0


def test_split_rejects_shapes_without_a_badge():
    sx = sy = 1.39
    bar_only = np.zeros((14, 40), bool)
    bar_only[5:10, :] = True                          # a bar with no badge never reaches the top/bottom quarters
    assert _split_badge_from_bar(bar_only, sx, sy, CFG["units"]) is None
    ring = np.zeros((16, 36), bool)
    ring[:, 0:14] = True
    ring[4:12, 4:10] = False                          # the badge ring around its digit
    ring[5:11, 14:36] = True                          # the bar to its right
    x0, w, area, cy = _split_badge_from_bar(ring, sx, sy, CFG["units"])
    assert x0 == 0 and 13 <= w <= 15 and 6 <= cy <= 9
