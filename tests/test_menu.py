import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import menu  # noqa: E402


def test_reference_to_screen_follows_the_window_rectangle():
    rect = (555, 0, 1285, 1200)               # the live window: 730 x 1200 physical px
    assert menu.ref_to_screen(rect, 0, 0) == (555, 0)
    assert menu.ref_to_screen(rect, 524, 868) == (1285, 1200)
    x, y = menu.ref_to_screen(rect, 262, 434)
    assert (x, y) == (920, 600)


def test_grid_cells_and_popup():
    assert menu.cell_ref(0, 0) == (120, 267) and menu.cell_ref(2, 3) == (458, 658)
    assert menu.popup_upgrade_ref(1, 1) == (233, 563)
    for bad in ((3, 0), (0, 4), (-1, 0)):
        with pytest.raises(ValueError):
            menu.cell_ref(*bad)


def test_all_tabs_are_inside_the_window_and_ordered():
    xs = [menu.TABS[k] for k in ("shop", "cards", "battle", "clan", "events")]
    assert xs == sorted(xs) and 0 < xs[0] and xs[-1] < menu.REF_W
