"""The hand strip's vertical anchor (layout.measure_strip). Run 20261218-221507, matches 19-22: an arena with a blue wall right above
the strip gave a blue edge far too high, the elixir bar was read 20 px off as 0 and the bot made no play."""
import sys
from pathlib import Path

import cv2
import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from clash_recorder import layout as L  # noqa: E402

VP = tuple(float(v) for v in L.STD_VIEWPORT)
BLUE = cv2.cvtColor(np.uint8([[[109, 225, 150]]]), cv2.COLOR_HSV2BGR)[0, 0]
MAGENTA = cv2.cvtColor(np.uint8([[[150, 200, 230]]]), cv2.COLOR_HSV2BGR)[0, 0]


def frame(strip_dy: float, blue_from: float):
    """A standard-size frame: grass down to `blue_from` (std px relative to the strip's normal top), blue below it, the elixir drop at its
    place under a strip that sits `strip_dy` px low."""
    im = np.zeros((1200, 730, 3), np.uint8)
    im[:] = (60, 160, 90)
    top = int(L.STRIP_TOP_STD)
    im[top + int(blue_from):] = BLUE
    x0, x1 = VP[0], VP[2]
    d0 = top + int(strip_dy + L.DROP_BELOW_STRIP_STD)
    im[d0:d0 + 22, int(x0 + 0.19 * (x1 - x0)):int(x0 + 0.34 * (x1 - x0))] = MAGENTA
    return im


def test_plain_strip_reads_its_blue_edge():
    assert L.measure_strip(frame(0, 0), VP) == pytest.approx(0.0, abs=1.5)
    assert L.measure_strip(frame(-26, -26), VP) == pytest.approx(-26.0, abs=1.5)


def test_blue_wall_above_the_strip_does_not_move_the_anchor():
    assert L.measure_strip(frame(15, -21), VP) == pytest.approx(15.0, abs=2.0)      # the blue edge alone says -21


def test_no_drop_means_no_strip():
    im = frame(0, 0)
    im[int(L.STRIP_TOP_STD) + 100:] = BLUE                                           # a blue menu panel: no magenta under it
    assert L.measure_strip(im, VP) is None


@pytest.mark.parametrize("name, want", [("20261218-221507_m21", 15.0), ("20261218-221507_m5", 0.0)])
def test_saved_frames_of_the_night_it_broke(name, want):
    p = ROOT / "state" / "ends" / f"{name}_last_hud.jpg"
    if not p.exists():
        pytest.skip("saved frame not on this machine")
    assert L.measure_strip(cv2.imread(str(p)), VP) == pytest.approx(want, abs=2.0)
