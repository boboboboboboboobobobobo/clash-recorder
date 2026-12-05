"""Detect troops on the arena by their level badges (red square = opponent, blue = yours).

Every unit carries a small square badge with its level digit. The detector finds squares of
the right size and colour that contain white digit pixels, so wide tower HP bars and crown
icons are rejected. Output positions are in reference-window pixels (524x868) and in
arena-normalised coordinates. It does not say WHAT a unit is; see crops_for_unknown().
"""
from __future__ import annotations

from typing import Any

import cv2
import numpy as np



def _mask(img: np.ndarray, lo, hi, lo2=None, hi2=None) -> np.ndarray:
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    m = cv2.inRange(hsv, np.array(lo, np.uint8), np.array(hi, np.uint8))
    if lo2 is not None:
        m |= cv2.inRange(hsv, np.array(lo2, np.uint8), np.array(hi2, np.uint8))
    return m


def _mask_hsv(hsv: np.ndarray, lo, hi, lo2=None, hi2=None) -> np.ndarray:
    """Same as `_mask` on an image that is already HSV (the arena is converted once per frame, not once per colour profile)."""
    m = cv2.inRange(hsv, np.array(lo, np.uint8), np.array(hi, np.uint8))
    if lo2 is not None:
        m |= cv2.inRange(hsv, np.array(lo2, np.uint8), np.array(hi2, np.uint8))
    return m


def _runs(mask: np.ndarray) -> list[tuple[int, int]]:
    """(start, length) of each run of True values."""
    out, i = [], 0
    while i < len(mask):
        if mask[i]:
            j = i
            while j < len(mask) and mask[j]:
                j += 1
            out.append((i, j - i))
            i = j
        else:
            i += 1
    return out


def _unit_hp(img: np.ndarray, cx_ref: float, cy_ref: float, sx: float, sy: float, u: dict[str, Any]) -> tuple[float, bool]:
    """Health fraction from the small bar to the right of a unit's badge.

    The bar appears only once the unit is damaged: a bright fill (white for your units, assumed
    white or pink for the opponent's) directly followed by a dark navy or maroon remainder, about
    18 px long. The structure is checked strictly, because sprites and ground next to a badge
    otherwise read as bars. Returns (fraction, bar_seen); no bar seen means full health.
    """
    x0, x1 = int((cx_ref + u["bar_dx"]) * sx), int((cx_ref + u["bar_dx"] + u["bar_len"]) * sx)
    y0, y1 = int((cy_ref - 3) * sy), int((cy_ref + 3) * sy)
    if x0 < 0 or y0 < 0 or x1 > img.shape[1] or y1 > img.shape[0] or x1 - x0 < 8:
        return 1.0, False
    hsv = cv2.cvtColor(img[y0:y1, x0:x1], cv2.COLOR_BGR2HSV)
    h, s, v = hsv[:, :, 0], hsv[:, :, 1], hsv[:, :, 2]
    navy = (h >= 100) & (h <= 128) & (s > 55) & (v >= 85) & (v <= 150)
    maroon = ((h >= 160) | (h <= 12)) & (s > 40) & (v >= 60) & (v <= 150)
    dark = (navy | maroon).mean(axis=0) >= 0.6
    white = ((v > 180) & (s < 70)).mean(axis=0) >= 0.6
    pink = (((h >= 165) | (h <= 6)) & (s > 80) & (v > 150)).mean(axis=0) >= 0.6
    cyan = ((h >= 85) & (h <= 105) & (s > 40) & (v > 170)).mean(axis=0) >= 0.6   # your units' bars can fill light blue
    bright = white | pink | cyan
    dark_runs = [r for r in _runs(dark) if r[1] >= 5 * sx]
    if not dark_runs:
        return 1.0, False
    ds, dl = max(dark_runs, key=lambda r: r[1])
    fill_runs = [r for r in _runs(bright[:ds + 1]) if r[0] + r[1] >= ds - 1]
    fill = fill_runs[-1][1] if fill_runs else 0
    total = (fill + dl) / sx
    if not (u["bar_min_len"] <= total <= u["bar_max_len"]):
        return 1.0, False
    return round(fill / (fill + dl), 2), True


def _split_badge_from_bar(comp: np.ndarray, sx: float, sy: float, u: dict[str, Any]):
    """The badge part of a component where a damaged enemy unit's HP bar (pink fill / maroon remainder, drawn right of the badge)
    touches its badge, or None. Measured on state/audit_snaps 20261126-211623 #45/#46/#75/#76 (a Giant hitting our right tower, damaged
    by the tower): the badge (13 ref px square) and the bar merged into one 24-29 x 13-15 ref px blob, which failed the size and
    aspect tests, so the attacker was never published while it took 130 HP/s off the tower. The bar sits in the middle rows of the
    blob; only the badge reaches its top and bottom quarters (the badge is a ring around its white digit, so column heights alone do
    not work). Returns (x0, width, area, centre y) in component pixels."""
    h = comp.shape[0]
    q = max(1, int(round(h * 0.25)))
    edge = comp[:q].any(axis=0) | comp[h - q:].any(axis=0)
    edge = edge | (np.r_[False, edge[:-1]] & np.r_[edge[1:], False])     # bridge one-column gaps
    runs = _runs(edge)
    if not runs:
        return None
    s, ln = runs[0]                                        # the leftmost tall run: the badge sits left of its bar
    if not (u["min_px"] <= ln / sx <= u["max_px"]) or not (0.75 <= (ln / sx) / (h / sy) <= 1.35):
        return None
    if s > 0.25 * comp.shape[1]:                           # something wide on the left first: not a badge with a bar to its right
        return None
    part = comp[:, s:s + ln]
    ys = np.nonzero(part)[0]
    return s, ln, int(part.sum()), float(ys.mean()) if ys.size else (h - 1) / 2.0


_K3 = np.ones((3, 3), np.uint8)


def _components(m: np.ndarray, sx: float, sy: float, u: dict[str, Any]):
    """The 8-connected components of mask `m` whose bounding box could be a badge (or a badge with its HP bar attached), in the order
    (raster order of their top-left-most pixel; connectedComponentsWithStats' own numbering is not exactly that, but within one profile
    the order only matters for two detections < 5 px apart, and the result is sorted afterwards), as (bx, by, bw, bh, component mask).

    Recorder cycle 3: the badge masks are sparse (~2 % of the arena), and connectedComponentsWithStats over the whole arena was the
    detector's largest cost (~3 ms per colour profile, three profiles a frame; the stats pass is what is slow: plain labelling ~1 ms).
    findContours(RETR_CCOMP, top level) gives every component's outer boundary (8-connected), hence its exact bounding box, for ~1 ms; only the
    few boxes of badge size are labelled again, inside their box, to get the component's own pixels (area, centroid, split). Identical
    components to the full-arena labelling (tests/test_recorder_cycle3.py; 0 of 246 saved battle frames differ in detect_units output): a
    component lies wholly inside its bounding box, and the contour's first point is one of its pixels."""
    lo, hi = u["min_px"], u["max_px"]
    contours, hier = cv2.findContours(m, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_SIMPLE)
    if not contours:
        return
    cands = []
    for c, h in zip(contours, hier[0]):
        if h[3] != -1:
            continue                     # a hole's boundary (CCOMP puts components inside holes at the top level too)
        bx, by, bw, bh = cv2.boundingRect(c)
        rw, rh = bw / sx, bh / sy
        if not (lo <= rh <= hi) or rw < lo or rw > 4 * hi:
            continue                     # the detector rejects these sizes (a too-wide box is only kept when a badge splits off it)
        x0, y0 = (int(v) for v in c[0][0])
        cands.append((y0, x0, bx, by, bw, bh))
    cands.sort()
    for y0, x0, bx, by, bw, bh in cands:
        box = m[by:by + bh, bx:bx + bw]
        n, lab = cv2.connectedComponents(box, connectivity=8)
        k = lab[y0 - by, x0 - bx]
        yield bx, by, bw, bh, (lab == k) if n > 2 else (box > 0)


def _profile_units(img: np.ndarray, arena_hsv: np.ndarray, team: str, spec: dict[str, Any], u: dict[str, Any],
                   geo: tuple) -> list[dict[str, Any]]:
    """Badges of one colour profile. `geo` = (sx, sy, x0, y0, ax0, ay0, ax1, ay1). Independent of the other
    profiles, so the profiles can run on different threads (every call below releases the GIL)."""
    sx, sy, x0, y0, ax0, ay0, ax1, ay1 = geo
    lo2 = tuple(spec["hsv_lo2"]) if "hsv_lo2" in spec else None
    hi2 = tuple(spec["hsv_hi2"]) if "hsv_hi2" in spec else None
    m = _mask_hsv(arena_hsv, tuple(spec["hsv_lo"]), tuple(spec["hsv_hi"]), lo2, hi2)
    m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, _K3)
    out: list[dict[str, Any]] = []
    for bx, by, bw, bh, comp in _components(m, sx, sy, u):
        rw, rh = bw / sx, bh / sy  # in reference pixels
        area = int(np.count_nonzero(comp))
        ys, xs = np.nonzero(comp)
        ccx, ccy = (int(xs.sum()) + bx * area) / area, (int(ys.sum()) + by * area) / area   # = the CC centroid (absolute sums / area)
        if rw > u["max_px"] and u["min_px"] <= rh <= u["max_px"] and rw <= 4 * u["max_px"]:
            split = _split_badge_from_bar(comp, sx, sy, u)
            if split is not None:                 # a damaged unit: its red HP bar touches the badge (see _split_badge_from_bar)
                cx0, cw, area, ly = split
                bx, bw = bx + cx0, cw
                rw = bw / sx
                ccx, ccy = bx + (bw - 1) / 2.0, by + ly
        if not (u["min_px"] <= rw <= u["max_px"] and u["min_px"] <= rh <= u["max_px"]):
            continue
        if not (0.75 <= rw / rh <= 1.35):
            continue
        if area / float(bw * bh) < u["min_fill"]:
            continue
        # white-digit share inside the box only (per-pixel test, so identical to masking the whole arena)
        wf = float((cv2.inRange(arena_hsv[by:by + bh, bx:bx + bw], (0, 0, 200), (180, 60, 255)) > 0).mean())
        if not (u["min_white"] <= wf <= u["max_white"]):
            continue
        cx = float((x0 + ccx) / sx)
        cy = float((y0 + ccy) / sy)
        if any(zx0 <= cx <= zx1 and zy0 <= cy <= zy1 for zx0, zy0, zx1, zy1 in u.get("exclude_zones", [])):
            continue
        hp, bar_seen = _unit_hp(img, cx, cy, sx, sy, u) if "bar_dx" in u else (1.0, False)
        out.append({
            "team": team,
            "x": round(cx, 1), "y": round(cy, 1),
            "hp": hp, "hp_bar_seen": bar_seen,
            "u": round((cx - ax0) / (ax1 - ax0), 3),
            "v": round((cy - ay0) / (ay1 - ay0), 3),
            "side": "opponent_half" if cy < u["river_y"] else "your_half",
        })
    return out


def begin_detect_units(img: np.ndarray, cfg: dict[str, Any], pool=None):
    """Start the badge detection and return a function that finishes it. With a thread pool the colour profiles
    run side by side while the caller does other work; without one they run inside the returned function."""
    u = cfg["units"]
    ref = tuple(cfg["ref_size"])
    h, w = img.shape[:2]
    sx, sy = w / ref[0], h / ref[1]
    ax0, ay0, ax1, ay1 = u["arena_roi"]
    x0, y0, x1, y1 = int(ax0 * sx), int(ay0 * sy), int(ax1 * sx), int(ay1 * sy)
    arena_hsv = cv2.cvtColor(img[y0:y1, x0:x1], cv2.COLOR_BGR2HSV)
    geo = (sx, sy, x0, y0, ax0, ay0, ax1, ay1)
    profiles = []
    for team, key in (("enemy", "enemy_badge"), ("friendly", "friendly_badge")):
        specs = u[key] if isinstance(u[key], list) else [u[key]]
        profiles += [(team, spec) for spec in specs]
    jobs = [pool.submit(_profile_units, img, arena_hsv, team, spec, u, geo) for team, spec in profiles] if pool is not None else None

    def finish() -> list[dict[str, Any]]:
        if jobs is not None:
            found = [j.result() for j in jobs]
        else:
            found = [_profile_units(img, arena_hsv, team, spec, u, geo) for team, spec in profiles]
        out = [d for part in found for d in part]            # profile order, as the sequential version
        # the same badge can be found by more than one colour profile: keep one per spot
        deduped: list[dict[str, Any]] = []
        for d in out:
            if not any(e["team"] == d["team"] and abs(e["x"] - d["x"]) <= 5 and abs(e["y"] - d["y"]) <= 5 for e in deduped):
                deduped.append(d)
        deduped.sort(key=lambda d: (d["team"], d["y"], d["x"]))
        return deduped
    return finish


def detect_units(img: np.ndarray, cfg: dict[str, Any], pool=None) -> list[dict[str, Any]]:
    """`img` is the BGR capture of the whole game window."""
    return begin_detect_units(img, cfg, pool)()


CROP_WINDOW = (24, 4, 40)        # half width, rows above the badge centre, rows below (reference px): the 67 x 61 px crop every stored feature uses
WIDE_WINDOW = (36, 8, 52)        # for large units (Giant, Golem) that the standard window cuts off; labelling / future use only


def unit_crop(img: np.ndarray, unit: dict[str, Any], cfg: dict[str, Any], wide: bool = False) -> np.ndarray:
    """A crop around the unit body (below its badge), for labeling or sprite matching.

    The default window (48 x 44 reference px) is part of the recognisers' feature geometry: the 511 labelled crops, the fitted
    model and the colour exemplars were all made with it, and a wider window measurably lowers naming (50 real units from saved
    frames, window 68 x 56: top-1 agrees with the standard window for 60 %, named 26 -> 17). `wide=True` gives the larger window
    (72 x 60) so large units can be labelled whole; do not feed it to the typers until crops of it are labelled."""
    ref = tuple(cfg["ref_size"])
    h, w = img.shape[:2]
    sx, sy = w / ref[0], h / ref[1]
    cx, cy = unit["x"] * sx, unit["y"] * sy
    half_w, up, down = (v * s for v, s in zip(WIDE_WINDOW if wide else CROP_WINDOW, (sx, sy, sy)))
    x0, x1 = int(max(0, cx - half_w)), int(min(w, cx + half_w))
    y0, y1 = int(max(0, cy - up)), int(min(h, cy + down))
    return img[y0:y1, x0:x1]


def clock_disk_in_crop(img_shape: tuple, unit: dict[str, Any], clock: dict[str, Any], cfg: dict[str, Any]) -> tuple:
    """(cx, cy, r) in pixels of `unit_crop(img, unit, cfg)` for a deploy clock detected in the same frame."""
    ref = tuple(cfg["ref_size"])
    h, w = img_shape[:2]
    sx, sy = w / ref[0], h / ref[1]
    x0 = max(0.0, unit["x"] * sx - 24 * sx)
    y0 = max(0.0, unit["y"] * sy - 4 * sy)
    return clock["x"] * sx - x0, clock["y"] * sy - y0, clock.get("r", 14.0) * sx


def clock_on_unit(unit: dict[str, Any], clocks: list[dict[str, Any]]):
    """The deploy clock drawn on this unit, if any: it sits centred below the badge (measured: about 10 to 40 px)."""
    for c in clocks:
        if abs(c["x"] - unit["x"]) <= 28 and -10 <= c["y"] - unit["y"] <= 50:
            return c
    return None


def overlay(img: np.ndarray, units: list[dict[str, Any]], cfg: dict[str, Any]) -> np.ndarray:
    ref = tuple(cfg["ref_size"])
    h, w = img.shape[:2]
    sx, sy = w / ref[0], h / ref[1]
    out = img.copy()
    for d in units:
        c = (0, 0, 255) if d["team"] == "enemy" else (255, 128, 0)
        cv2.circle(out, (int(d["x"] * sx), int(d["y"] * sy)), int(10 * sx), c, 2)
    return out


def filter_static(units: list[dict[str, Any]], static: list[tuple[float, float]], tol: float = 4.0) -> list[dict[str, Any]]:
    """Drop detections that sit on a position learned as static decoration.

    Troops cannot exist in the first seconds of a battle, so anything that looks like a badge
    then is tower art (banners, red roofs, crowns). Those positions are ignored afterwards.
    """
    return [u for u in units if not any(abs(u["x"] - x) <= tol and abs(u["y"] - y) <= tol for x, y in static)]


# Unit HP bar read: median of the last HP_SMOOTH_N reads of one smoothed unit within HP_SMOOTH_S. Farm run 20261126-220241 (13 matches,
# units.jsonl): 68 of 1149 low reads (< 0.1) of a tracked unit were single-frame blips between two reads > 0.3 (the improver's cycle 3
# found 45 of 78 low-hp tracks reading healthy later). Costs one read (~0.1-0.25 s) of lag on a real drop. `hp_raw` keeps the read.
HP_SMOOTH_N, HP_SMOOTH_S = 3, 1.0
# Recorder cycle 2 (improver cycle 5): (a) a walking attacker was published `stale` for single frames (231530_m1 track 14 at 55.56 / 56.35 s;
# the advisor then sent the Giant into that lane): one missed badge frame at ~20 fps is not a lost unit, so `stale` is set only after the
# unit has been missing STALE_AFTER_S. (b) live attackers read hp 0.0-0.07 for seconds (231530_m1 22.7-25.2 s, 224313_m2 Mini P.E.K.K.A
# 0.03): a death silhouette lasts 1-1.5 s and then the badge is gone, so a unit still detected after HP_LOW_HOLD_S of near-empty reads is
# alive and its bar is misread: the last healthy value is published again (`hp_src` "held", `hp_raw` keeps the read).
STALE_AFTER_S = 0.2
HP_LOW = 0.05
HP_LOW_HOLD_S = 1.5


class UnitSmoother:
    """Keep a unit visible for a short time after its badge stops being detected.

    Badges disappear for a frame or two (sprites overlap them, spell effects cover them), which made
    one unit look like several arrivals. A detection near a remembered unit refreshes it; a remembered
    unit with no detection survives `ttl` seconds and is marked stale.
    """

    def __init__(self, ttl: float = 0.8, match_px: float = 22.0) -> None:
        self.ttl, self.match_px = ttl, match_px
        self.tracks: list[dict[str, Any]] = []

    def reset(self) -> None:
        self.tracks = []

    def update(self, t: float, units: list[dict[str, Any]]) -> list[dict[str, Any]]:
        taken: set[int] = set()
        fresh: list[dict[str, Any]] = []
        for u in units:
            best, best_d = None, self.match_px
            for i, tr in enumerate(self.tracks):
                if i in taken or tr["team"] != u["team"]:
                    continue
                d = max(abs(tr["x"] - u["x"]), abs(tr["y"] - u["y"]))
                if d <= best_d:
                    best, best_d = i, d
            hist = []
            low_since, good = None, None
            if best is not None:
                taken.add(best)
                old = self.tracks[best]
                hist = [p for p in old.get("_hp_hist", []) if t - p[0] <= HP_SMOOTH_S][-(HP_SMOOTH_N - 1):]
                low_since, good = old.get("_low_since"), old.get("_good_hp")
            new = {**u, "seen_t": t, "stale": False}
            if u.get("hp") is not None:
                hist = hist + [(t, float(u["hp"]))]
                new["hp_raw"] = u["hp"]
                hp = round(float(np.median([p[1] for p in hist])), 3)
                if hp <= HP_LOW:
                    low_since = t if low_since is None else low_since
                    if good is not None and t - low_since >= HP_LOW_HOLD_S:
                        hp = good
                        new["hp_src"] = "held"
                else:
                    low_since, good = None, hp
                new["hp"] = hp
            new["_hp_hist"], new["_low_since"], new["_good_hp"] = hist, low_since, good
            fresh.append(new)
        kept = [{**tr, "stale": t - tr["seen_t"] > STALE_AFTER_S} for i, tr in enumerate(self.tracks)
                if i not in taken and t - tr["seen_t"] <= self.ttl]
        self.tracks = fresh + kept
        return [{k: v for k, v in tr.items() if not k.startswith("_")} for tr in self.tracks]


# ---------------------------------------------------------------------------------------------------------------------
# Round 9: ghost detections on tower art. A red/blue square on a tower's plate or banner (the crown level badge, the red decoration of an
# enemy princess tower, the king plate) reads like a unit badge and stays there for the rest of the match. filter_static() only learns
# positions seen in the first 1.5 s, but these appear later (when the plate is first drawn or the tower is hit). Measured on 7 recent
# matches (tools/audit_perception.py): untyped detections that never moved for 5-35 s at (148,188), (172,208), (304,104..108), (160,160)
# were 4-15 % of all enemy detections of a match and made `mean enemy units per row` 5.75 in 20261126-210146 m2 (a typed "Giant" that sat for
# 11 s at (160,160) in 172930 m9 was charged as four 5-elixir deployments).

# Enemy tower plates and sprites in reference px: tiles.TOWER_SPRITES widened upwards to include the HP plate. A troop never stands still
# inside its OWN tower sprite for seconds: it walks away after its 1-2 s deploy delay.
ENEMY_TOWER_GHOST_BOXES = ((133, 136, 198, 232), (385, 136, 444, 232), (245, 60, 339, 194))   # lower 20 px left out: troops are deployed there
GHOST_STILL_S = 2.0           # stationary this long inside such a box = decoration (3.0 until 2026-12-05)
# 2026-12-05 (overnight run, 38 sampled matches): 2502 enemy detections sat inside the enemy tower boxes, 235 of them named "Musketeer" (the
# tower princess). They flicker: a track lasted 1.4 s (median), vanished for more than GHOST_GAP_S and came back at the same pixel, so the
# 3 s clock restarted every time and almost none was dropped. A spot that was dropped once, or that shows up a second time after a gap,
# is now remembered for the rest of the match and dropped at once.
GHOST_SPOT_PX = 5.0           # a detection this close to a remembered spot is the same decoration
GHOST_RETURN_S = 90.0         # a second appearance at the same pixel within this long confirms the spot
GHOST_MOVE_PX = 3.5
GHOST_GAP_S = 1.0             # the same spot may be missing this long (badge covered) without restarting the clock
GHOST_BUILDINGS = {"Tombstone", "Cannon", "Goblin Cage", "Goblin Hut", "Barbarian Hut", "Furnace", "Tesla", "Inferno Tower", "Bomb Tower",
                   "Mortar", "X-Bow", "Elixir Collector", "Goblin Drill", "Party Hut"}


# Friendly ghosts on OUR tower art (blue level badges / plates read as friendly badges). Farm runs 220241-224910 (units.jsonl, 8206 friendly
# detections): 1800 sat on the cells (432,528), (156,528), (174,534), (420,534), (186..192,528) and (318,588..594), i.e. 22 % of all friendly
# detections. Boxes are tight around those cells (troops deployed behind a tower stand at y >= 560 only for their 1 s deploy).
OUR_TOWER_GHOST_BOXES = ((138, 515, 200, 545), (405, 515, 450, 545), (300, 576, 340, 604))


class GhostFilter:
    """Drop detections of `team` (enemy by default) that stay put inside a tower box (see above). One per match (`reset()` at match start).

    `update(t, units)` returns the units without the ghosts. It keeps `dropped` (count) and `ghosts` ([(x, y, first_t)]) for the
    perception block of latest.json. A typed building (Tombstone, Cage ...) is never dropped: a card can be placed next to a tower."""

    def __init__(self, boxes=ENEMY_TOWER_GHOST_BOXES, still_s: float = GHOST_STILL_S, team: str = "enemy") -> None:
        self.boxes, self.still_s, self.team = boxes, still_s, team
        self.cands: list[dict[str, Any]] = []
        self.past: list[dict[str, Any]] = []         # spots whose candidate expired (seen once, briefly)
        self.spots: list[tuple] = []                 # confirmed decoration spots, kept for the match
        self.dropped = 0
        self.seen = 0

    def reset(self) -> None:
        self.cands = []
        self.past = []
        self.spots = []
        self.dropped = 0
        self.seen = 0

    def _near(self, u: dict[str, Any], x: float, y: float) -> bool:
        return abs(x - u["x"]) <= GHOST_SPOT_PX and abs(y - u["y"]) <= GHOST_SPOT_PX

    def _in_box(self, u: dict[str, Any]) -> bool:
        return any(x0 <= u["x"] <= x1 and y0 <= u["y"] <= y1 for x0, y0, x1, y1 in self.boxes)

    def update(self, t: float, units: list[dict[str, Any]]) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        touched: set[int] = set()
        for u in units:
            if u.get("team") != self.team:
                out.append(u)
                continue
            self.seen += 1
            if not self._in_box(u) or u.get("type") in GHOST_BUILDINGS:
                out.append(u)
                continue
            u["tower_box"] = True                    # the recorder publishes no troop name for it while it is in there
            if any(self._near(u, x, y) for x, y in self.spots):
                self.dropped += 1
                continue
            c = next((c for c in self.cands if abs(c["x"] - u["x"]) <= GHOST_MOVE_PX and abs(c["y"] - u["y"]) <= GHOST_MOVE_PX
                      and t - c["last_t"] <= GHOST_GAP_S), None)
            if c is None:
                back = next((q for q in self.past if self._near(u, q["x"], q["y"]) and t - q["last_t"] <= GHOST_RETURN_S), None)
                if back is not None:                 # the same pixel again after a gap: a troop does not do that
                    self.spots.append((back["x"], back["y"]))
                    self.dropped += 1
                    continue
                c = {"x": u["x"], "y": u["y"], "first_t": t, "last_t": t}
                self.cands.append(c)
            c["last_t"] = t
            touched.add(id(c))
            if t - c["first_t"] >= self.still_s:
                if not any(abs(c["x"] - x) <= GHOST_SPOT_PX and abs(c["y"] - y) <= GHOST_SPOT_PX for x, y in self.spots):
                    self.spots.append((c["x"], c["y"]))
                self.dropped += 1
                continue
            out.append(u)
        gone = [c for c in self.cands if t - c["last_t"] > GHOST_GAP_S]
        # only a candidate that stood still for a moment is remembered (a troop walking through leaves one frame per pixel)
        self.past = [q for q in self.past if t - q["last_t"] <= GHOST_RETURN_S] + [c for c in gone if c["last_t"] - c["first_t"] >= 0.4]
        self.cands = [c for c in self.cands if t - c["last_t"] <= GHOST_GAP_S]
        return out

    @property
    def ghosts(self) -> list[tuple]:
        live = [(round(c["x"]), round(c["y"]), round(c["first_t"], 1)) for c in self.cands if c["last_t"] - c["first_t"] >= self.still_s]
        return live + [(round(x), round(y), 0.0) for x, y in self.spots if not any(abs(x - g[0]) <= 6 and abs(y - g[1]) <= 6 for g in live)]


# ---------------------------------------------------------------------------------------------------------------------
# Ground position (perception round 2026-11-27). x / y of a unit are its LEVEL BADGE centre, which the game draws above the sprite, so every
# consumer that needs where the unit stands (spell aim, range checks, which tile it is on) was off by 0.5-2.4 tiles. The spell agent measured the
# badge height above the drop point on our own deploys (exec_log drop point vs the first badge of the new track 1.4 s later): Spear Goblins ~8 px,
# Archers ~19, Musketeer ~26, Mini P.E.K.K.A ~39, Knight ~42, Giant ~43 (reference px; a few px of it is walking). Those six are used as measured;
# the rest follow advise.BODY_DY (the spell agent's table, by eye) scaled to the measured ones, then the coarse hp class, then a default.
# Published as gx / gy beside x / y (x / y unchanged), with g_src = "type" | "class" | "default". UNVERIFIED for air units (their ground point
# under the sprite is a guess) and for enemy units (measured on friendly deploys; the badge is drawn above the sprite for both teams).
BADGE_DY_MEASURED = {"Spear Goblins": 8, "Archers": 19, "Musketeer": 26, "Mini P.E.K.K.A": 39, "Knight": 42, "Giant": 43}
BADGE_DY = {"Skeletons": 10, "Goblins": 14, "Bats": 18, "Minions": 18, "Minion Horde": 18, "Fire Spirit": 10, "Ice Spirit": 10,
            "Electro Spirit": 10, "Heal Spirit": 10, "Wall Breakers": 12, "Skeleton Army": 10, "Goblin Gang": 12, "Bomber": 20,
            "Wizard": 26, "Ice Wizard": 26, "Electro Wizard": 26, "Witch": 28, "Night Witch": 30, "Mother Witch": 28, "Princess": 22,
            "Dart Goblin": 14, "Firecracker": 20, "Magic Archer": 22, "Hunter": 30, "Executioner": 34, "Royal Ghost": 30, "Fisherman": 32,
            "Valkyrie": 34, "Hog Rider": 40, "Prince": 42, "Dark Prince": 40, "Bandit": 30, "Lumberjack": 32, "Miner": 30, "Guards": 26,
            "Royal Recruits": 32, "Barbarians": 34, "Elite Barbarians": 36, "Rascals": 30, "Goblin Demolisher": 30, "Battle Healer": 36,
            "Mega Minion": 22, "Baby Dragon": 34, "Inferno Dragon": 34, "Skeleton Dragons": 26, "Electro Dragon": 36, "Flying Machine": 30,
            "Golem": 48, "P.E.K.K.A": 48, "Royal Giant": 46, "Giant Skeleton": 48, "Mega Knight": 48, "Electro Giant": 48, "Goblin Giant": 46,
            "Balloon": 44, "Lava Hound": 44, "Royal Hogs": 24, "Battle Ram": 36, "Ram Rider": 40, "Cannon Cart": 30, "Zappies": 24,
            "Bowler": 40, "Ice Golem": 34, "Elixir Golem": 40, "Skeleton Barrel": 30, "Goblin Machine": 40, "Phoenix": 36,
            "Tombstone": 20, "Cannon": 20, "Goblin Cage": 26, "Goblin Hut": 30, "Barbarian Hut": 30, "Furnace": 30, "Tesla": 20,
            "Inferno Tower": 30, "Bomb Tower": 30, "Mortar": 24, "X-Bow": 26, "Elixir Collector": 26, "Goblin Drill": 20}
BADGE_DY.update(BADGE_DY_MEASURED)
BADGE_DY_CLASS = {"light": 14, "medium": 26, "heavy": 42}
BADGE_DY_DEFAULT = 20


def ground_point(u: dict[str, Any]) -> tuple[float, float, str]:
    """(gx, gy, source) for one published unit: its badge centre moved down to where the unit stands."""
    t = u.get("type")
    if t in BADGE_DY:
        dy, src = BADGE_DY[t], "type"
    else:
        c = u.get("coarse") if isinstance(u.get("coarse"), dict) else {}
        hc = c.get("hp_class") or c.get("hp")
        if hc in BADGE_DY_CLASS:
            dy, src = BADGE_DY_CLASS[hc], "class"
        else:
            dy, src = BADGE_DY_DEFAULT, "default"
    return round(float(u["x"]), 1), round(float(u["y"]) + dy, 1), src
