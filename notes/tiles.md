# Arena tile grid (measured 2026-11-25, workstream B)

Code: `clash_recorder/tiles.py` (constants and pure functions), `tools/measure_tiles.py` (reproduces the numbers),
`tests/test_tiles.py`. Reference px = the 524x868 window. Tile (col, row): col 0..17 left to right, row 0 = enemy's top
edge, rows increase downward. Continuous tile coordinates are centre-based: tile (c, r) is centred on the integer point.

## Measured grid
| Item | Value | Status |
|---|---|---|
| Columns | 18, x edge i = 92.0 + 22.08 i (left grass edge 92, right 489.4, centre line x 290.7 between cols 8 and 9) | MEASURED, 3 clean frames x0 92.1-92.3, w 22.03-22.26 |
| Row pitch | 18.05 px, constant down the field (no tilt found; per-boundary residual shows no trend) | MEASURED |
| Tile shape | 22.08 x 18.05 px, i.e. not square on screen; use tile units for distance | MEASURED |
| River | y 368.0 to 404.1 (2.0 rows), centre y 386.0. Sand frames: bank edges at 368 and 404. Green: water 376-404 under a dark bank lip | MEASURED |
| Visible grass | rows 1..30 (y 115 to 657): 14 visible rows each side of the river | MEASURED |
| 18 x 32 | 14 + 2 river + 14 = 30 visible rows. The 32 comes from the real game; rows 0 and 31 are hidden behind the walls | ASSUMED (consistent: row 1 top = 115.3 = measured grass top) |
| River rows | 15 and 16 (follows from the 32-row assumption) | ASSUMED numbering |
| Bridges | sprite centres x 169.5 and 411.5 = tile columns 3 and 14 (mirror symmetric); sprite about 2 tiles wide (x 148-191 and 391-432), y 353-411 | MEASURED |
| Bridge footprint | the lane path strip is 1 tile wide (col 3 / col 14); real footprint maybe 3 tiles | INTERPRETATION |
| Tower columns | princess sprite centre cols 3 and 14 (3x3: cols 2-4 and 13-15); king centre col 8.5 (4x4: cols 7-10) | MEASURED (sprite boxes) |
| Tower rows | own princess rows 24-26, own king 27-30; enemy princess rows 5-7, enemy king 1-4 (mirror r <-> 31 - r) | INTERPRETATION: stone-base bottoms at y 582, 657, 242, 187 match the bottom edges of rows 26, 30, 7, 4 |

Sprite pixel boxes (measured, includes shadow and health-bar plate, +/-3 px): own princess L (135,508)-(199,592), R (385,508)-(444,592);
own king (249,565)-(323,657); enemy princess L (133,165)-(198,253), R (385,165)-(444,253); enemy king (245,80)-(339,194).

## Consistency and residuals
Per-boundary residuals of the zero-crossings of the checker signal against the `tiles.py` grid (px; `python tools/measure_tiles.py`):

| Frame | Arena | enemy rows rms | own rows rms | cols rms | column fit x0, w |
|---|---|---|---|---|---|
| tests/fixtures/units_none_battle.png | green | 1.16 | 0.88 | 1.74 | 92.1, 22.26 |
| tests/fixtures/sand_arena_battle.png | sand | 1.44 | 1.66 | 0.85 | 92.3, 22.03 |
| state/ends/20261125-183625_m1_after_first.jpg | sand | 1.17 | 1.59 | 0.81 | 92.3, 22.03 |

All under 2.0 px (the test threshold). Mean offsets are within +/-0.9 px. Weaker frames (checker faint or covered by units,
only 2-8 boundaries found): state/ends/20261125-180623_m1_after_grace.jpg (column fit hit its search bound, x0 88),
20261125-182209_m1_after_grace.jpg, 20261125-213922_m1_after_first.jpg (rms up to 2.3 px, n as low as 2). I read those as
low evidence rather than a different grid. The green frame's width fit (22.26) is 0.2 px/column above the sand frames: 4 px across
the field, inside the 1.7 px residual noise per boundary. Not checked: other window sizes, other arenas, any frame from a live match run after this.
A first, wider search (fitting row pitch and offsets freely per frame) was ill-conditioned on the enemy half; the final constants come from the
sand frames' river edges and the grass top and bottom edges, then confirmed by the residuals above.

## Key placements (tiles.py `KEY_PLACEMENTS`; all are INTERPRETATIONS on the measured grid)
| Placement | col, row | x, y (ref px) | Basis |
|---|---|---|---|
| Centre pull, 4.0 tiles below the lower river bank | 8.5, 20.5 | 290.7, 476.2 | centre line is a tile boundary; row 20.5 is 4.0 tiles from y 404.05 (`tiles_from_river` = 4.0) |
| Tile in front of left / right princess tower | 3, 23 and 14, 23 | 169.3, 521.4 and 412.2, 521.4 | the tile just river-side of rows 24-26 on the tower column |
| Tile behind left / right princess tower | 3, 27 and 14, 27 | 169.3, 593.6 and 412.2, 593.6 | row after the footprint |
| Corner behind each tower (outer side) | 1, 27 and 16, 27 | 125.1, 593.6 and 456.3, 593.6 | outside-and-behind the footprint |
| Bridge entrance, your side | 3, 17 and 14, 17 | 169.3, 413.1 and 412.2, 413.1 | first row below the river, on the bridge column |
| Bridge exit, enemy side | 3, 14 and 14, 14 | 169.3, 358.9 and 412.2, 358.9 | last row above the river |
| Skeleton pull / kite point | 7, 19 (left) and 10, 19 (right) | 257.6, 449.2 and 323.8, 449.2 | one or two tiles to the side of the centre line (cols 8/9) and 1.5 tiles nearer the river than the pull point; whether it makes a ground attacker turn is NOT tested, it is a geometry guess |

## Rules and extension
`deploy_zone_ok(col, row)` implements only the base rule (any tile of rows 17..31 in cols 0..17). Not implemented: exclusion of
tower footprints, and the enemy-half pocket opened where one of their princess towers has fallen (how deep it reaches is not measured here).
Distances: use `distance_tiles` in tile units; pixel distances are skewed because a tile is 22.08 wide and 18.05 tall.

## Integration hints for advise.py
Replace guessed y constants with `tiles.tile_to_ref(...)` or `tiles.KEY_PLACEMENTS[...]` (for example the pull point y is 476.2, not a guess), and
use `tiles.tiles_from_river(y)` for "N tiles from the river" and `tiles.lane_of_col`/`tile_of` for lane decisions.
