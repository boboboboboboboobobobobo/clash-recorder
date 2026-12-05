"""Arena tile grid in reference pixels (the 524x868 game window). Pure functions, no I/O.

Conventions
-----------
* Tile (col, row): col 0..17 left to right, row 0..31 top (enemy edge) to bottom (your edge). Row 0 is the enemy's
  top edge, rows increase downwards.
* Continuous tile coordinates are CENTRE-based: tile (c, r) is centred on the integer point (c, r) and spans
  c +/- 0.5, r +/- 0.5. So ``tile_to_ref(*ref_to_tile(x, y)) == (x, y)`` exactly and ``round()`` gives the tile.
* The tiles are not square on screen: about 22.08 px wide and 18.05 px tall (see below). All distances are
  therefore computed in tile units, never in pixels.

Measured (MEASURED) vs assumed (ASSUMED)
----------------------------------------
Measured by ``tools/measure_tiles.py`` on saved frames (details and residuals in notes/tiles.md):
* 18 columns: x_i = X0 + TILE_W * i, X0 = 92.0, TILE_W = 22.08 (left grass edge 92, right edge 489.4).
  Matched-filter checkerboard fits on 3 clean frames (green training camp tests/fixtures/units_none_battle.png,
  sand Builder's Workshop tests/fixtures/sand_arena_battle.png and state/ends/20261125-183625_m1_after_first.jpg)
  gave x0 91.8-93.1, w 21.9-22.1. Bridge sprite centres x 169.5 and 411.5 = tile columns 3 and 14 (mirror
  symmetric about x = 290.7, the centre line between columns 8 and 9).
* Row pitch ROW_PITCH = 18.05 px, measured from checker-row zero crossings (own half 404 to 657 px: 14 rows, 14.0
  x 18.1; enemy half 116 to 368 px: 14 rows, 14.0 x 18.0). No measurable tilt: the pitch is constant down the field
  (per-boundary residual rms about 1.2 px, no trend).
* River: water plus banks span y 368.0 to 404.1 px (sand frames: 368 and 404; green: 376 water top with a dark
  bank lip above it), i.e. 2.0 rows. River centre y = 386.0 = RIVER_CENTRE_Y.
* Grass is visible from row 1 (y 115) to row 30 (y 657): 14 visible rows on each side of the river.
ASSUMED (not seen on screen, taken from the 18 x 32 grid of the real game and the 0/1/30/31 geometry):
* The river is rows 15 and 16, so rows 0 and 31 (one row at each end) are hidden behind the walls. Row numbers
  therefore rely on the game's 32-row total. Distances measured from the river do not depend on this assumption.
* Tower footprints (3x3 princess, 4x4 king) and their rows: see TOWERS. Columns are measured (sprite centre
  columns 3, 14 for princess towers, 8.5 for the king); rows are an interpretation: the sprite stone bases end
  at y about 582 (own princess), 657 (own king), 242 (enemy princess), 187 (enemy king), which are the bottom edges
  of rows 26, 30, 7 and 4. The two sides mirror about the river (row r <-> 31 - r), as in the real game.

Tower rule (extension, not implemented): in the real game a card can also be placed in the enemy half on the side
where one of their princess towers has fallen. ``deploy_zone_ok`` implements only the base rule (your half). How far
into their half the pocket reaches has not been measured here.
"""
from __future__ import annotations

import math
from typing import Tuple

# ---- measured grid --------------------------------------------------------------------------------------------
COLS = 18
ROWS = 32
X0 = 92.0                  # x of the left edge of column 0
TILE_W = 22.08             # px per column
ROW_PITCH = 18.05          # px per row
RIVER_CENTRE_Y = 386.0     # y of the middle of the river (between rows 15 and 16)
RIVER_ROWS = (15, 16)      # ASSUMED row numbering (see docstring)
RIVER_TOP_Y = RIVER_CENTRE_Y - ROW_PITCH      # 367.95
RIVER_BOTTOM_Y = RIVER_CENTRE_Y + ROW_PITCH   # 404.05
CENTRE_X = X0 + TILE_W * COLS / 2.0           # 290.72, between columns 8 and 9
FIELD_LEFT_X = X0
FIELD_RIGHT_X = X0 + TILE_W * COLS            # 489.44
FIRST_VISIBLE_ROW = 1
LAST_VISIBLE_ROW = 30

BRIDGE_COLS = (3, 14)      # MEASURED sprite centres, x 169.5 and 411.5 px; sprite ~2 tiles wide, y 353-411 px
FIRST_OWN_ROW = 17         # first row below the river

# Tower footprints as (col_min, col_max, row_min, row_max) inclusive. Cols MEASURED, rows INTERPRETATION.
TOWERS = {
    "own_left": (2, 4, 24, 26), "own_right": (13, 15, 24, 26), "own_king": (7, 10, 27, 30),
    "enemy_left": (2, 4, 5, 7), "enemy_right": (13, 15, 5, 7), "enemy_king": (7, 10, 1, 4),
}

# Sprite bounding boxes (x0, y0, x1, y1) in reference px, measured on tests/fixtures/units_none_battle.png as the
# non-grass blob around each tower (includes shadow and the health-bar plate, +/-3 px).
TOWER_SPRITES = {
    "own_left": (135, 508, 199, 592), "own_right": (385, 508, 444, 592), "own_king": (249, 565, 323, 657),
    "enemy_left": (133, 165, 198, 253), "enemy_right": (385, 165, 444, 253), "enemy_king": (245, 80, 339, 194),
}

Tile = Tuple[float, float]


# ---- conversions ----------------------------------------------------------------------------------------------
def ref_to_tile(x: float, y: float) -> Tile:
    """Reference px -> continuous tile coordinates (col, row); tile (c, r) is centred on (c, r)."""
    return ((x - X0) / TILE_W - 0.5, (y - RIVER_CENTRE_Y) / ROW_PITCH + 15.5)


def tile_to_ref(col: float, row: float) -> Tuple[float, float]:
    """Tile coordinates -> reference px. For integer (col, row) this is the centre of that tile."""
    return (X0 + (col + 0.5) * TILE_W, RIVER_CENTRE_Y + (row - 15.5) * ROW_PITCH)


def tile_of(x: float, y: float) -> Tuple[int, int]:
    """The integer tile containing the reference point (may lie outside 0..17 / 0..31 off the field)."""
    c, r = ref_to_tile(x, y)
    return (int(round(c)), int(round(r)))


def distance_tiles(a: Tile, b: Tile) -> float:
    """Euclidean distance in tile units between two tile coordinates (the game's distance, not pixel distance)."""
    return math.hypot(a[0] - b[0], a[1] - b[1])


def lane_of_col(col: float) -> str:
    """'left' for columns 0..8, 'right' for 9..17 (the centre line is col 8.5). Works for continuous values."""
    return "left" if col < (COLS - 1) / 2.0 else "right"


def tiles_from_river(y: float) -> float:
    """Tiles between y (reference px) and the nearest river bank. Positive on your side, negative on the enemy
    side, 0 inside the river. 'Four tiles below the river' is tiles_from_river(y) == 4.0, y = 476.25."""
    if y >= RIVER_BOTTOM_Y:
        return (y - RIVER_BOTTOM_Y) / ROW_PITCH
    if y <= RIVER_TOP_Y:
        return (y - RIVER_TOP_Y) / ROW_PITCH
    return 0.0


def river_bank_y(tiles_below: float) -> float:
    """Inverse of tiles_from_river on your side: the y that is `tiles_below` tiles below the river's lower bank."""
    return RIVER_BOTTOM_Y + tiles_below * ROW_PITCH


def deploy_zone_ok(col: float, row: float) -> bool:
    """Base rule: you may place a card on any tile of your half (rows 17..31, columns 0..17). Takes tile
    coordinates (a continuous value is accepted and rounded to its tile). The tower-footprint exclusion and the
    pocket opened by a fallen enemy tower are NOT implemented (see module docstring)."""
    c, r = int(round(col)), int(round(row))
    return 0 <= c < COLS and FIRST_OWN_ROW <= r < ROWS


# ---- key placements used by the advisor (INTERPRETATIONS built on the measured grid) -----------------------------
def _pt(col: float, row: float) -> dict:
    x, y = tile_to_ref(col, row)
    return {"col": col, "row": row, "x": round(x, 1), "y": round(y, 1)}


KEY_PLACEMENTS = {
    # centre line is the boundary between col 8 and 9 -> col 8.5; 4.0 tiles below the lower bank = row 20.5
    "centre_pull": _pt(8.5, FIRST_OWN_ROW - 0.5 + 4.0),
    "front_of_left_princess": _pt(3, 23), "front_of_right_princess": _pt(14, 23),
    "behind_left_princess": _pt(3, 27), "behind_right_princess": _pt(14, 27),
    "corner_behind_left_princess": _pt(1, 27), "corner_behind_right_princess": _pt(16, 27),
    "bridge_entrance_left_own_side": _pt(3, FIRST_OWN_ROW), "bridge_entrance_right_own_side": _pt(14, FIRST_OWN_ROW),
    "bridge_exit_left_enemy_side": _pt(3, 14), "bridge_exit_right_enemy_side": _pt(14, 14),
    "skeleton_pull_left": _pt(7, 19), "skeleton_pull_right": _pt(10, 19),
}
