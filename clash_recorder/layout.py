"""Window layout detection: map the reference layout (config `ref_size`, 524x868; slots, elixir bar, towers, units, tiles,
advisor and executor coordinates) onto a game window of ANY shape, and back.

What the game does (measured 2026-11-26 by resizing the live window on a battle-free screen, frames in tests/fixtures/shapes,
and on saved battle frames of 730x1200, 701x1154 and 624x1154):
  * The window frame has a 46 px title bar and thin borders (2 px left, 5 px right, 5 px bottom of the capture).
  * Inside the remaining "content area" the game draws ONE rectangle, the viewport, centred. Its aspect is held between
    A_LO = 0.555 and A_HI = 0.563: a window wider than that gets black bars (or, with the Google Play Games sidebar open, the
    sidebar) left and right; a window narrower gets black bars above and below; in between the viewport fills the area and is
    stretched by under 2 %. The UI inside scales with the viewport: on the home screen 11 shapes lined up to 0.1 px after
    rectification (3 px at the two most extreme shapes).
  * The old assumption "frame = reference window scaled linearly" was wrong whenever the window had a title bar, sidebar or
    bars of another size, so everything read at the wrong place (elixir 3 vs 10, hand unnamed, towers null).
  * In battle two layers can sit off the viewport map: the hand strip (seen 0, 12 and 17 standard px lower than normal, also
    at the standard window shape) and the arena (one frame: 11 px to the left). Both are measured per frame from anchors (the
    strip's blue top edge, the two bridges) and corrected.

Model: reference px -> standard-frame px (the 730x1200 frame the reference was measured on: x * 730/524, y * 1200/868) ->
viewport fractions (V0 = the viewport of that standard frame) -> this window's viewport, per axis scale and offset, with an extra
x map for the arena band and a y offset for the hand strip. `rectify` warps the frame back onto a standard 730x1200 canvas, so
every reader keeps working in reference coordinates unchanged; `ref_to_screen` is the inverse for clicks. A window that already
has the standard layout is not warped at all (identity).

Cost: detection is a few column and row means on a thin sample (2 to 5 ms) and is cached: it runs when the frame size changes,
every `recheck_s`, or after `fail_limit` frames in a row where a reader found nothing. Per frame only the strip measure runs
(about 0.1 ms) plus, when the layout is not native, two warpAffine calls (about 2 ms).
"""
from __future__ import annotations

import dataclasses
import time
from dataclasses import dataclass
from typing import Optional

import cv2
import numpy as np

REF_SIZE = (524, 868)
STD_SIZE = (730, 1200)                       # frame the reference coordinates were measured on (sx 1.393, sy 1.382 to 524x868)
STD_VIEWPORT = (84.0, 46.0, 730.0, 1195.0)   # its game rectangle: 646 x 1149 behind the 46 px title bar, sidebar on the left
TITLE_H = 46
BORDER = (2, 5, 5)                           # left, right, bottom of the capture
A_LO, A_HI = 0.555, 0.563                    # viewport aspect range the game keeps (measured 0.5546..0.5639)
MIN_JUMP = 18.0                              # brightness step (0..255) that counts as the edge of the viewport
NATIVE_TOL = 3.5                             # px: a layout this close to the standard one in a 730x1200 frame is used as is
STRIP_TOP_STD = 980.0                        # top edge of the blue hand strip in the standard frame
BRIDGES_STD = (236.8, 574.3)                 # x centres of the two bridges in the standard frame (20 standard battle frames)
BRIDGE_W_STD = 69.0
ARENA_DEADBAND = 5.0                         # std px: a smaller arena offset is natural variation, not a shift
BRIDGE_ROWS_STD = (505, 560)


@dataclass(frozen=True)
class Layout:
    """Reference -> frame mapping of one window shape. Three layers, all per-axis affine: the viewport (uniform UI), the arena
    band (x scale/offset from the two bridges) and the hand strip (a vertical offset from the strip's top edge)."""
    frame_size: tuple          # (w, h) of the captured window image
    viewport: tuple            # (x0, y0, x1, y1) of the game rectangle inside the frame
    name: str                  # "standard" or "WxH@aspect"
    confidence: float          # 0..1; below 0.5 the edges were guessed from the window shape only
    native: bool               # True: frame is already the standard layout, nothing is warped
    arena: tuple = (1.0, 0.0)  # std-px x map of the arena band: observed = a * expected + b (from the bridges)
    strip_dy: float = 0.0      # std px the hand strip sits below its normal place
    arena_seen: bool = False   # the bridges were found (False in menus: the arena correction stays neutral)

    # --- coordinates ---------------------------------------------------------------------------------------------
    def _affine(self, strip: bool) -> tuple:
        """std px -> frame px as (ax, bx, ay, by) for the arena band or the hand strip."""
        x0, y0, x1, y1 = self.viewport
        v0 = STD_VIEWPORT
        kx, ky = (x1 - x0) / (v0[2] - v0[0]), (y1 - y0) / (v0[3] - v0[1])
        a, b = (1.0, 0.0) if strip else self.arena
        dy = self.strip_dy if strip else 0.0
        return a * kx, x0 + (b - v0[0]) * kx, ky, y0 + (dy - v0[1]) * ky

    def ref_to_frame(self, x: float, y: float) -> tuple:
        """Reference px (524x868 space) -> pixel in the captured window image."""
        sx, sy = x * STD_SIZE[0] / REF_SIZE[0], y * STD_SIZE[1] / REF_SIZE[1]
        ax, bx, ay, by = self._affine(sy >= STRIP_TOP_STD)
        return ax * sx + bx, ay * sy + by

    def frame_to_ref(self, fx: float, fy: float) -> tuple:
        ax, bx, ay, by = self._affine(False)
        strip = fy >= ay * STRIP_TOP_STD + by
        ax, bx, ay, by = self._affine(strip)
        return ((fx - bx) / ax) * REF_SIZE[0] / STD_SIZE[0], ((fy - by) / ay) * REF_SIZE[1] / STD_SIZE[1]

    def ref_to_screen(self, rect, x: float, y: float) -> tuple:
        """Reference px -> screen pixel; `rect` has .left/.top (the window rectangle the frame was grabbed from)."""
        fx, fy = self.ref_to_frame(x, y)
        return round(rect.left + fx), round(rect.top + fy)

    def screen_to_ref(self, rect, sx: float, sy: float) -> tuple:
        return self.frame_to_ref(sx - rect.left, sy - rect.top)

    # --- image ---------------------------------------------------------------------------------------------------
    def rectify(self, img: np.ndarray) -> np.ndarray:
        """The frame as the standard 730x1200 layout (identity when `native`). Black outside the viewport; the arena band and
        the hand strip are warped separately. All reference-coordinate readers then work unchanged."""
        if self.native:
            return img
        out = np.zeros((STD_SIZE[1], STD_SIZE[0], 3), np.uint8)
        top, mid, bot = int(STD_VIEWPORT[1]), int(STRIP_TOP_STD), int(STD_VIEWPORT[3])
        for strip, r0, r1 in ((False, top, mid), (True, mid, bot)):
            ax, bx, ay, by = self._affine(strip)
            m = np.array([[ax, 0.0, bx], [0.0, ay, by + ay * r0]], np.float64)
            # rows below the viewport (a strip that sits lower is cut off by the window) repeat the last game row, so a half
            # visible elixir bar still reads; the window border below the viewport must not leak in
            src = img[:max(2, min(img.shape[0], int(self.viewport[3])))]
            out[r0:r1] = cv2.warpAffine(src, m, (STD_SIZE[0], r1 - r0), flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP,
                                        borderMode=cv2.BORDER_REPLICATE if strip else cv2.BORDER_CONSTANT, borderValue=(0, 0, 0))
        out[:, :int(round(STD_VIEWPORT[0]))] = 0            # the sidebar / bar is not game; nothing reads it
        return out

    def as_dict(self) -> dict:
        return {"name": self.name, "confidence": round(self.confidence, 2), "native": self.native,
                "frame": list(self.frame_size), "viewport": [round(v, 1) for v in self.viewport],
                "arena": [round(self.arena[0], 4), round(self.arena[1], 1)], "strip_dy": round(self.strip_dy, 1),
                "arena_seen": self.arena_seen}

    @staticmethod
    def from_dict(d: dict) -> "Layout":
        """Rebuild from `as_dict` (latest.json["layout"]) so the executor can map reference px to screen px."""
        return Layout(tuple(d["frame"]), tuple(d["viewport"]), d.get("name", "?"), float(d.get("confidence", 0.0)),
                      bool(d.get("native", False)), tuple(d.get("arena", (1.0, 0.0))), float(d.get("strip_dy", 0.0)),
                      bool(d.get("arena_seen", False)))


def finalize(lay: Layout) -> Layout:
    """Set `native` (and snap the viewport to V0) when every layer is within tolerance of the standard layout."""
    w, h = lay.frame_size
    std = ((w, h) == STD_SIZE and all(abs(a - b) <= NATIVE_TOL for a, b in zip(lay.viewport, STD_VIEWPORT))
           and abs(lay.arena[1]) <= NATIVE_TOL and abs(lay.arena[0] - 1.0) <= 0.006 and abs(lay.strip_dy) <= NATIVE_TOL)
    vp = STD_VIEWPORT if std else lay.viewport
    return dataclasses.replace(lay, viewport=vp, native=std,
                               name="standard" if std else f"{w}x{h}@{(vp[2] - vp[0]) / max(1.0, vp[3] - vp[1]):.3f}")


# --- anchors ----------------------------------------------------------------------------------------------------------
def _model_viewport(w: int, h: int) -> tuple:
    """Centred viewport from the window shape alone: (x0, y0, x1, y1, slack_x, slack_y)."""
    cx0, cx1, cy0, cy1 = BORDER[0], w - BORDER[1], TITLE_H, h - BORDER[2]
    cw, ch = cx1 - cx0, cy1 - cy0
    asp = cw / max(1, ch)
    if asp > A_HI:
        vh, vw = ch, A_HI * ch
    elif asp < A_LO:
        vw, vh = cw, cw / A_LO
    else:
        vw, vh = cw, ch
    x0, y0 = cx0 + (cw - vw) / 2, cy0 + (ch - vh) / 2
    return x0, y0, x0 + vw, y0 + vh, cw - vw, ch - vh


def _jump_up(prof: np.ndarray, lo: int, hi: int) -> tuple:
    """First bright position e in [lo, hi] with the biggest rise from a DARK side (the 3 values before e average under 35)
    to the 6 values from e on. Returns (e, rise), e = -1 when there is none."""
    best, be = 0.0, -1
    n = len(prof)
    for e in range(max(3, lo), min(hi, n - 6) + 1):
        if float(prof[e - 3:e].mean()) >= 35.0:
            continue
        j = float(prof[e:e + 6].mean() - prof[max(0, e - 6):e].mean())
        if j > best:
            best, be = j, e
    return be, best


def has_title_bar(img: np.ndarray) -> bool:
    """True for a capture of the whole window (dark title bar on top). Crops of the game alone (the 524x868 fixtures) and
    other screens return False and are left untouched."""
    if img.shape[0] < TITLE_H + 20:
        return False
    g = img[:TITLE_H, ::6].max(axis=2).mean(axis=1)
    return bool(g[0] > 35 and g[TITLE_H - 10:TITLE_H - 4].max() < 30)          # bright frame line, then the dark title bar


def detect_viewport(img: np.ndarray) -> Optional[Layout]:
    """Find the game viewport (edges only, no battle anchors) in a captured window image. None for a collapsed window."""
    if img is None or img.ndim != 3 or img.shape[0] < 250 or img.shape[1] < 150:
        return None
    if not has_title_bar(img):
        return None
    h, w = img.shape[:2]
    mx0, my0, mx1, my1, slack_x, slack_y = _model_viewport(w, h)
    conf = 0.0
    y0, y1 = my0, my1
    if slack_y >= 6:                               # letterboxed: black bars above and below the viewport
        rm = img[:, int(w * 0.3):int(w * 0.7):8].max(axis=2).mean(axis=1).astype(np.float32)
        a, ja = _jump_up(rm, int(my0 - 10), int(my0 + 10))
        b, jb = _jump_up(rm[::-1], int(h - my1 - 10), int(h - my1 + 10))
        if ja >= MIN_JUMP and a >= 0:
            y0, conf = float(a), conf + 0.25
        if jb >= MIN_JUMP and b >= 0:
            y1, conf = float(h - b), conf + 0.25
        else:
            y1 = y0 + (my1 - my0)
    else:
        y0, y1, conf = float(TITLE_H), float(h - BORDER[2]), conf + 0.5
    vh = y1 - y0
    x0, x1 = mx0, mx1
    if slack_x >= 6:                               # pillarboxed: bars (or the sidebar) at the sides
        band = img[int(y0 + 0.2 * vh):int(y1 - 0.2 * vh):8]
        cm = band.max(axis=2).mean(axis=0).astype(np.float32)
        vw = min(A_HI * vh, w - BORDER[0] - BORDER[1])
        sl = (w - BORDER[0] - BORDER[1]) - vw
        a, ja = _jump_up(cm, BORDER[0], int(BORDER[0] + sl + 6))
        if ja >= MIN_JUMP and a >= 0:
            x0, conf = float(a), conf + 0.5
            # the right edge: a drop right after x0 + vw (flush against the frame edge with a sidebar: nothing to find)
            b, jb = _jump_up(cm[::-1], int(w - (x0 + vw) - 8), int(w - (x0 + vw) + 8))
            ok = jb >= MIN_JUMP and b >= 0 and A_LO - 0.01 <= (w - b - x0) / vh <= A_HI + 0.01
            x1 = float(w - b) if ok else x0 + vw
        else:
            x0 = mx0
            x1 = x0 + vw
    else:
        x0, x1, conf = float(BORDER[0]), float(w - BORDER[1]), conf + 0.5
    return finalize(Layout((w, h), (x0, y0, x1, y1), "", min(1.0, conf), False))


def measure_strip(img: np.ndarray, vp: tuple) -> Optional[float]:
    """How many standard px the blue hand strip sits below its normal place (None: no strip found, e.g. a menu). Looks at the
    two narrow columns at the strip's ends, where nothing but the blue band is."""
    x0, y0, x1, y1 = vp
    vw, vh = x1 - x0, y1 - y0
    ky = vh / (STD_VIEWPORT[3] - STD_VIEWPORT[1])
    exp = y0 + (STRIP_TOP_STD - STD_VIEWPORT[1]) * ky
    ya, yb = max(0, int(exp - 40 * ky)), min(img.shape[0], int(exp + 60 * ky))
    if yb - ya < 40:
        return None
    fr = 0.0
    for a, b in ((int(x0 + 0.012 * vw), int(x0 + 0.035 * vw)), (int(x1 - 0.04 * vw), int(x1 - 0.01 * vw))):
        hsv = cv2.cvtColor(img[ya:yb, a:b], cv2.COLOR_BGR2HSV)
        fr = fr + cv2.inRange(hsv, (100, 140, 90), (118, 255, 255)).mean(axis=1) / 255.0 / 2
    ok = fr > 0.7
    # battle only: the elixir drop (magenta) must sit under the strip's top edge, else a blue menu panel reads as a strip
    ma, mb = int(exp + 120 * ky), min(img.shape[0], int(exp + 260 * ky))
    if mb - ma < 10:
        return None
    hsv = cv2.cvtColor(img[ma:mb, int(x0 + 0.18 * vw):int(x0 + 0.34 * vw)], cv2.COLOR_BGR2HSV)
    if float((cv2.inRange(hsv, (135, 90, 130), (170, 255, 255)) > 0).mean()) < 0.05:
        return None
    n = max(5, int(25 * ky))
    edge = None
    for i in range(1, len(ok) - n):              # i >= 1: blue from the very first row means "not an edge"
        if ok[i] and not ok[i - 1] and ok[i:i + n].all():
            edge = float((ya + i - exp) / ky)
            break
    # 2026-12-19 (run 20261218-221507, matches 19-22): an arena with a blue wall right above the strip gave a blue edge 17-33 px too high,
    # the elixir bar was then read 20 px off as 0 and the bot made no play for whole matches. The elixir drop's top edge is the second
    # anchor: magenta exists nowhere else in that column. Over 193 saved battle frames it sits DROP_BELOW_STRIP_STD (173-176) px below the
    # strip's top. The blue edge is kept only when the drop agrees with it.
    drop = _drop_top(img, vp, exp, ky)
    if drop is None:
        return edge
    dy = drop - DROP_BELOW_STRIP_STD
    if edge is not None and abs(edge - dy) <= 12.0:
        return edge                              # the drop turns pale while it flashes and then reads 7-10 px low: the blue edge is the finer one
    i0 = int(exp + (dy + 4) * ky) - ya
    if i0 < 0 or i0 + n > len(ok) or not ok[i0:i0 + n].all():
        return edge                              # no blue strip where the drop puts it (the purple draft screen has magenta there too)
    return float(dy)


DROP_BELOW_STRIP_STD = 175.0


def _drop_top(img: np.ndarray, vp: tuple, exp: float, ky: float) -> Optional[float]:
    """Std px from the strip's expected top down to the first row of the magenta elixir drop, or None."""
    x0, _y0, x1, _y1 = vp
    vw = x1 - x0
    ya, yb = max(0, int(exp + 100 * ky)), min(img.shape[0], int(exp + 245 * ky))
    if yb - ya < 20:
        return None
    hsv = cv2.cvtColor(img[ya:yb, int(x0 + 0.20 * vw):int(x0 + 0.26 * vw)], cv2.COLOR_BGR2HSV)
    m = (cv2.inRange(hsv, (135, 90, 130), (170, 255, 255)) > 0).mean(axis=1) > 0.5
    n = max(4, int(10 * ky))
    for i in range(1, len(m) - n):
        if m[i] and not m[i - 1] and m[i:i + n].all():
            return float((ya + i - exp) / ky)
    return None


def measure_arena(img: np.ndarray, vp: tuple) -> Optional[tuple]:
    """(a, b, strength) of the arena band's x map from the two bridges' white planks on the river row, or None."""
    x0, y0, x1, y1 = vp
    kx, ky = (x1 - x0) / (STD_VIEWPORT[2] - STD_VIEWPORT[0]), (y1 - y0) / (STD_VIEWPORT[3] - STD_VIEWPORT[1])
    ra, rb = int(y0 + (BRIDGE_ROWS_STD[0] - STD_VIEWPORT[1]) * ky), int(y0 + (BRIDGE_ROWS_STD[1] - STD_VIEWPORT[1]) * ky)
    xa, xb = int(x0), int(x1)
    if rb - ra < 10 or xb - xa < 100 or rb > img.shape[0]:
        return None
    hsv = cv2.cvtColor(img[ra:rb, xa:xb], cv2.COLOR_BGR2HSV)
    plank = ((hsv[..., 1] < 90) & (hsv[..., 2] > 170)).mean(axis=0).astype(np.float32)
    ww = max(5, int(BRIDGE_W_STD * kx))
    score = np.convolve(plank, np.ones(ww, np.float32) / ww, "valid")          # plank fraction of a bridge-wide window
    found = []
    for e in BRIDGES_STD:
        c = x0 + (e - STD_VIEWPORT[0]) * kx - xa                               # expected centre, in this crop
        lo, hi = max(0, int(c - 40 * kx - ww / 2)), min(len(score), int(c + 40 * kx - ww / 2))
        if hi <= lo:
            found.append(None)
            continue
        i = lo + int(score[lo:hi].argmax())
        found.append(((xa + i + ww / 2 - x0) / kx + STD_VIEWPORT[0], float(score[i])) if score[i] >= 0.5 else None)
    a, b, strength = 1.0, 0.0, 0.0
    if found[0] and found[1]:                    # both bridges: mean offset; a scale only when the two clearly disagree
        (ol, sl), (orr, sr) = found
        dl, dr = ol - BRIDGES_STD[0], orr - BRIDGES_STD[1]
        b, strength = (dl + dr) / 2, min(sl, sr)
        if abs(dl - dr) > 8.0:
            a = (orr - ol) / (BRIDGES_STD[1] - BRIDGES_STD[0])
            if min(sl, sr) < 0.7 or abs(a - 1.0) > 0.03:
                return None                       # one bridge is probably hidden by units: no reliable answer
            b = ol - a * BRIDGES_STD[0]
    else:                                        # one bridge (units hide the other): offset only, and only if it is clear
        one = found[0] or found[1]
        if not one or one[1] < 0.7:
            return None
        b, strength = one[0] - (BRIDGES_STD[0] if found[0] else BRIDGES_STD[1]), one[1] * 0.8
    if abs(b) < ARENA_DEADBAND and abs(a - 1.0) < 0.012:     # the bridges move by up to 5 px between arena skins
        a, b = 1.0, 0.0
    return a, b, strength


def detect_layout(img: np.ndarray, anchors: bool = True) -> Optional[Layout]:
    """Viewport edges plus (with `anchors`) the battle anchors: bridges for the arena, the strip's top edge."""
    lay = detect_viewport(img)
    if lay is None or not anchors:
        return lay
    arena = measure_arena(img, lay.viewport)
    strip = measure_strip(img, lay.viewport)
    kw = {}
    if arena is not None and abs(arena[1]) <= 40:
        kw.update(arena=(arena[0], arena[1]), arena_seen=True)
    if strip is not None and abs(strip) <= 40:
        kw.update(strip_dy=strip)
    return finalize(dataclasses.replace(lay, **kw)) if kw else lay


class LayoutCache:
    """Per-window cache: detect once, keep while the frame size is unchanged, re-check every `recheck_s` and when readers
    report failures. A re-check within 2 px of the cached viewport keeps the cached viewport (no jitter). The strip offset is
    measured every frame (about 0.1 ms) because it changes within a match; it is adopted when it moved 3 std px or more."""

    def __init__(self, recheck_s: float = 4.0, fail_limit: int = 20, enabled: bool = True) -> None:
        self.recheck_s, self.fail_limit, self.enabled = recheck_s, fail_limit, enabled
        self.layout: Optional[Layout] = None
        self.t = 0.0
        self.fails = 0
        self.detections = 0

    def report_failure(self, ok: bool) -> None:
        """Readers call this each battle frame (ok = elixir read); `fail_limit` misses in a row force a new detection."""
        self.fails = 0 if ok else self.fails + 1

    def get(self, img: np.ndarray, now: Optional[float] = None) -> Optional[Layout]:
        now = time.monotonic() if now is None else now
        lay = self.layout
        if (lay is None or lay.frame_size != (img.shape[1], img.shape[0]) or now - self.t >= self.recheck_s
                or self.fails >= self.fail_limit):
            new = detect_layout(img)
            self.detections += 1
            self.t, self.fails = now, 0
            if new is not None and lay is not None and new.frame_size == lay.frame_size:
                if all(abs(a - b) <= 2.0 for a, b in zip(new.viewport, lay.viewport)) or new.confidence < lay.confidence:
                    new = finalize(dataclasses.replace(new, viewport=lay.viewport, confidence=max(new.confidence, lay.confidence)))
            self.layout = new if new is not None else lay
            return self.layout
        if lay is not None:
            sd = measure_strip(img, lay.viewport)
            if sd is not None and abs(sd) <= 40 and abs(sd - lay.strip_dy) >= 3.0:
                lay = finalize(dataclasses.replace(lay, strip_dy=sd))
                self.layout = lay
        return lay

    def rectify(self, img: np.ndarray) -> tuple:
        """(image in the standard layout, layout). With the cache disabled the frame passes through unchanged."""
        if not self.enabled:
            return img, None
        lay = self.get(img)
        return (lay.rectify(img) if lay is not None else img), lay


def reshape_like_game(img: np.ndarray, w: int, h: int) -> np.ndarray:
    """SYNTHETIC frame: what a standard-layout window capture would look like at window size (w, h), following the measured
    behaviour (viewport kept between A_LO and A_HI of aspect, centred, black bars, title bar across the top). For tests and
    calibration only; it re-scales the pixels, so it checks geometry and resampling, not any game re-layout."""
    lay = detect_viewport(img)
    x0, y0, x1, y1 = (int(round(v)) for v in (lay.viewport if lay is not None else STD_VIEWPORT))
    crop = img[y0:y1, x0:x1]
    mx0, my0, mx1, my1, _, _ = _model_viewport(w, h)
    out = np.zeros((h, w, 3), np.uint8)
    dx0, dy0, dx1, dy1 = int(round(mx0)), int(round(my0)), int(round(mx1)), int(round(my1))
    out[dy0:dy1, dx0:dx1] = cv2.resize(crop, (dx1 - dx0, dy1 - dy0), interpolation=cv2.INTER_AREA)
    out[0] = 150                                   # the window frame line, then the dark title bar
    return out
