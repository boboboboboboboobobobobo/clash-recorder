"""Tower health: the bar fill fraction AND the number printed on each tower's bar, for all six towers.

Each tower carries a plate: a gold crown with the tower level, then a bar (team colour fill, dark remainder) and the
current HP printed as big white digits (above the bar for the opponent's towers, over its lower half for ours). The
plate exists for the princess towers from the first second; a king tower shows it only after it was first hit.

Reading (all in reference px, scaled per axis, on the rectified 730x1200 canvas of layout.py or any frame of the same shape):
  * princess towers: the crown (a small gold blob in a search band) marks the bar; the bar is the run of fill/remainder
    coloured columns to its right. The bar length is measured on the bar itself (fill start to remainder end), so the
    fraction does not depend on the exact crown position. No crown or no bar columns = tower destroyed (or covered).
  * king towers: the plate is found by its gold frame (a long gold row), as before, for both teams.
  * digits: white interior pixels (low saturation, high value) in the digit zone are cut into glyphs and matched against
    templates in `exemplars_digits/` (built from real frames by tools/build_digit_templates.py; own and opponent digits
    have different sizes, so they are separate sets). Unreadable digits give None; the bar fraction is still returned.
  * `TowerTracker` fuses both over time: per-tower maximum HP learned from full-health readings (HP = digits, fraction =
    digits / max), HP never rises, a bar that vanishes is "destroyed" only after it stayed gone, digits that disagree with
    the bar are rejected and the bar-fill estimate is used with a low confidence.

Round 9 (perception audit, notes/perception_audit.md): the fusion used to ACCEPT a digit read below 3 % of the maximum whatever the bar said
and then never let HP rise, so one bad read (a "9" on a 1890 tower, a "687" on a 3096 king) pinned the tower there for the rest of the
match while every later honest read was discarded as "held" (20261126-211320 m1: our left tower published 9 for 50 s while the frame
showed 851, our king published 687 / 0.22 while the frame showed 3054). Now: a drop faster than a tower can lose HP must stay low for
3 reads before it is believed (`DROP_*`), an honest higher read repeated 3 times undoes a wrong low value (`RAISE_CONFIRM`), the maximum
HP is the most common full-bar read, and the tracker publishes the HP-loss rate per second (`hp_loss_rate`) and the unconfirmed drops.

Provenance: bar and plate geometry measured on saved 730x1200 frames of runs 20261125-* and 20261126-* (172930 end frames
read by eye). Not verified: other arenas' plate skins, towers above level 5, evolution/champion plates, window zoom other than
the layout.py canvas.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

import cv2
import numpy as np

PRINCESS = ("enemy_left", "enemy_right", "your_left", "your_right")
ALL = PRINCESS + ("enemy_king", "your_king")
DIGIT_DIR = Path(__file__).resolve().parent.parent / "exemplars_digits"

# Drop plausibility (round 9). A tower can lose at most about DROP_BASE of its maximum in one look plus DROP_RATE HP per second since the
# last look that was believed (a Rocket + Fireball + a Mini P.E.K.K.A in the same second is about 1100 HP on a 1890 tower; ASSUMPTION, level 11 tower
# damage from data/cards_all.json ~ 650 for a Rocket at 35 % crown-tower reduction). A faster fall must repeat on DROP_CONFIRM reads.
# Tower maximum HP by level (princess / king). Seen in the archives as full-bar reads: princess 1890 2030 2184 2352 2534 3052, king 3096 3312 3768
# 4824; the others are the game's level table (1750 and 1624 are in tests/fixtures/tower_truth.json). Maxima learned from digits are snapped to the
# nearest entry within MAX_SNAP: a king printed 3566 / 3528 / 3766 on a 3568 / 3768 bar (6 / 8 confusions) used to become the maximum.
PRINCESS_HP = (1400, 1512, 1624, 1750, 1890, 2030, 2184, 2352, 2534, 2786, 3052)
KING_HP = (2400, 2568, 2736, 2904, 3096, 3312, 3568, 3768, 4008, 4392, 4824)
MAX_SNAP = 0.035
DIGIT_TIGHT = 0.05        # a number within this share of the maximum (+ 100 HP/s) of the held value beats a bar that says otherwise
BAR_HIGH_S = 8.0          # window of the bar high-water mark (see TowerTracker.update)
BAR_HIGH_TOL = 0.05
BAR_SHORT_S = 1.5
BAR_STILL = 0.06          # the bar fill moved less than this since the last number: the number still holds when this frame's number is unreadable


def snap_max(group: str, mx: float, frac: Optional[float] = None) -> float:
    """Level maximum for a full-bar read `mx`: when the bar was a little short of full (`frac` < 0.985) the entry whose fill fraction mx / entry
    matches the bar best (2075 on a 0.93 bar is a 2184 tower, not 2030), else the nearest entry within MAX_SNAP; `mx` unchanged when nothing is near."""
    tab = KING_HP if group.endswith("_king") else PRINCESS_HP
    if frac is not None and 0.5 <= frac < 0.985:
        cand = [(abs(mx / v - frac), v) for v in tab if v >= mx * 0.99]
        if cand and min(cand)[0] <= 0.06:
            return float(min(cand)[1])
    best = min(tab, key=lambda v: abs(v - mx))
    return float(best) if abs(best - mx) <= MAX_SNAP * best else float(mx)


def repair_digits(value: Optional[int], frac: Optional[float], group: str, mx: Optional[float]) -> tuple[Optional[int], bool]:
    """(value, repaired). A 3-digit number on a tower whose bar is far fuller than that number allows lost its last digit ('207' for 2070-2079 on
    a 0.93 bar of a 2184 tower, 20261127-112603 m1: the maximum was learned as 207 and every later read was 'over the maximum'). The value is
    replaced by the middle of the range the missing digit leaves (+-0.3 %) when THAT agrees with the bar. Never for a number that agrees already."""
    if value is None or frac is None or not 100 <= value <= 999:
        return value, False
    tab = KING_HP if group.endswith("_king") else PRINCESS_HP
    maxima = [mx] if mx else list(tab)
    if any(abs(value / m - frac) <= 0.1 for m in maxima):
        return value, False
    cand = value * 10 + 5
    if any(cand - 5 <= m * 1.03 and abs(cand / m - frac) <= 0.08 for m in maxima):
        return cand, True
    return value, False


DROP_BASE = 0.08
DROP_RATE = 900.0
DROP_CONFIRM = 3
REVIVE_N, REVIVE_S = 4, 1.5  # confident reads within REVIVE_S that undo a "destroyed" princess tower (see TowerTracker.update)
# Recorder cycle 2 (improver cycle 6): when a king bar first appears its reads jump (232030_m4 58.3 s: 3056 -> 678 -> 2500; 231530_m2 144.6 s
# '2378 lost in 3 s'): the FIRST read was believed at once and the drop / raise rules then worked from a wrong start. A king's first value is
# re-seeded within KING_FIRST_S of its first read when KING_FIRST_N newest reads agree (within KING_FIRST_TOL of the maximum) on another value.
KING_FIRST_N, KING_FIRST_S, KING_FIRST_TOL = 3, 1.5, 0.12
# Recorder cycle 3 (improver cycle 7: the king activation still made a big hit). 20261126-235921_m2 74.05 s: the first king read was 3096 with a
# bar fraction 0.418 (the bar still filling in), so the king maximum was learned as 3096 / 0.418 = 7407 and the next bar-only read published
# 7407, then 3056 (a 4351 'drop'). A king maximum from a partial bar is now used only when it agrees (within KING_PRIOR_TOL) with the same
# team's princess maximum x KING_PER_PRINCESS (1890 -> 3056 measured: 1.617). 235921_m3 27.5-30 s: the bar read 0.222 on frames where the
# digits read 3050 / 3004 / 2674 (conf 0.58-0.68): the digits were dropped as disagreeing and 678 was published as a confirmed fast drop.
# On a king, confident digits that continue the believed value now win over the bar at any fill (DIGIT_WIN_CONF; princess towers keep
# the bar, tests/test_towers_digits.py), and a king fast drop seen on
# bar-only reads is not confirmed while a confident number read within KING_DIGIT_VETO_S is far above it.
KING_PER_PRINCESS, KING_PRIOR_TOL = 1.617, 0.2
DIGIT_WIN_CONF = 0.6
KING_DIGIT_VETO_S = 2.0
RAISE_CONFIRM = 3         # honest reads above a held low value, mutually consistent and agreeing with the bar
RATE_WINDOW_S = 1.0
# Perception round 2026-11-27 (phantom 'destroyed' towers). A princess bar that vanished for hold_s was called destroyed whatever the tower had
# left; the plate is hidden whenever troops stand on it, so 10 towers at 1678-2616 HP were published destroyed (0 HP) while their digits kept
# reading (220241_m13 left, 220241_m5 left, 224313_m2 left, 230241_m1 right, 234249_m1 right, 224910_m1 right, 220241_m10 left, 220241_m2 right,
# 220241_m8 left; 112603_m1 enemy right 2616 -> 'destroyed' 108.2 s). A tower can only lose what damage takes off it, so the evidence required
# for 'destroyed' now depends on what it had when its bar went: at or below DESTROY_LOW_FRAC of its maximum the old hold_s rule stands; above it
# the bar must stay gone for as long as the tower's own recent loss rate needs to empty it (at least hold_s, at most HIDDEN_MAX_S). Until then the
# tower is published as hidden (`towers_hidden`) with its last believed HP. Reviving a destroyed tower needs REVIVE_N confident reads (pre-gap
# value + 6 %: a held 1813 against an honest 1890 blocked the revive in 234249_m1), REVIVE_N_STRONG over REVIVE_S_STRONG when the tower was low.
DESTROY_LOW_FRAC = 0.3
HIDDEN_MAX_S = 6.0
LOSS_RATE_WINDOW_S = 4.0
REVIVE_N_STRONG, REVIVE_S_STRONG = 8, 1.0

# search bands for the crown of each princess plate (reference px: x0, y0, x1, y1) and the team of each tower
_CROWN_BAND = {"enemy_left": (122, 120, 170, 190), "enemy_right": (368, 120, 412, 190),
               "your_left": (122, 528, 170, 596), "your_right": (368, 528, 412, 596)}
_KING_BAND = {"enemy_king": (236, 24, 360, 120), "your_king": (236, 626, 360, 716)}
_BAR_LEN = 52.0           # ref px, princess bar incl. outline (std 72)

GLYPH = (10, 14)          # canvas (w, h) a glyph is normalised to


def _team(name: str) -> str:
    return "enemy" if name.startswith("enemy") else "friendly"


def _fill_mask(win: np.ndarray, team: str) -> np.ndarray:
    """Pixels coloured like a health-bar fill. Per-pixel, so it can run on a crop with the same result."""
    hsv = cv2.cvtColor(win, cv2.COLOR_BGR2HSV)
    if team == "enemy":
        return (cv2.inRange(hsv, (163, 125, 140), (180, 255, 255)) | cv2.inRange(hsv, (0, 125, 140), (4, 255, 255))) > 0
    return cv2.inRange(hsv, (93, 125, 190), (110, 255, 255)) > 0


def _rem_mask(win: np.ndarray, team: str) -> np.ndarray:
    """The dark remainder of the bar (team tinted on princess plates)."""
    hsv = cv2.cvtColor(win, cv2.COLOR_BGR2HSV)
    if team == "enemy":
        return cv2.inRange(hsv, (148, 80, 50), (170, 255, 125)) > 0
    return cv2.inRange(hsv, (93, 70, 40), (112, 255, 165)) > 0


@dataclass
class BarRead:
    present: bool
    frac: Optional[float] = None          # bar fill fraction 0..1 (None when no bar)
    digits: Optional[str] = None
    value: Optional[int] = None           # printed HP
    digit_conf: float = 0.0
    box: Optional[tuple] = None           # x0, y0, x1, y1 of the bar in frame px
    fill_px: int = 0
    bar_px: int = 0
    glyphs: list = field(default_factory=list)   # [digit zone box (frame px), (digit, x, score) peaks...]


# ----------------------------------------------------------------------------------------------------- locating bars

CROWN_LOOSE_V = 120      # a dimmed frame (overlay, spell preview, end-of-match fade) keeps the crown's hue but not its brightness


def _crowns(img: np.ndarray, band: tuple, sx: float, sy: float, loose: bool = False) -> list[tuple]:
    x0, y0, x1, y1 = int(band[0] * sx), int(band[1] * sy), int(band[2] * sx), int(band[3] * sy)
    if y1 <= y0 or x1 <= x0:
        return []
    hsv = cv2.cvtColor(img[y0:y1, x0:x1], cv2.COLOR_BGR2HSV)
    g = cv2.inRange(hsv, (19, 120 if loose else 150, CROWN_LOOSE_V if loose else 170), (33, 255, 255))
    g = cv2.morphologyEx(g, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))
    n, _, st, _ = cv2.connectedComponentsWithStats(g)
    out = []
    for i in range(1, n):
        x, y, w, h, a = (int(v) for v in st[i])
        if 11 * sx <= w <= 19.5 * sx and 10 * sy <= h <= 17.5 * sy and a >= 105 * sx * sy:
            out.append((x + x0, y + y0, w, h, a))
    return out


def _bar_span(img: np.ndarray, team: str, bs: int, cy: int, sx: float, sy: float,
              rows: int, length: float) -> Optional[tuple[int, int, int, int]]:
    """(first column, fill columns, bar columns, 1) of the bar starting right of `bs` at row `cy`; None if there is no bar.

    Only the upper part of the bar (cy-4 .. cy+1) is classified: our digits cover its lower half. A column is 'fill' when
    it holds fill-coloured pixels and no more remainder than fill pixels, 'remainder' when the dark remainder dominates;
    the fill ends where the remainder run that reaches the bar's right end begins."""
    L = int(length * sx)
    h, w = img.shape[:2]
    y0, y1 = max(0, cy - int(4 * sy)), min(h, cy + int(2 * sy))
    x0, x1 = max(0, bs), min(w, bs + L + int(5 * sx))
    if x1 - x0 < L // 2 or y1 <= y0:
        return None
    reg = img[y0:y1, x0:x1]
    fill, rem = _fill_mask(reg, team), _rem_mask(reg, team)
    nf, nr = fill.sum(axis=0), rem.sum(axis=0)
    anyc = (nf + nr) > 0
    skip = max(1, int(1.5 * sx))
    inner = anyc[skip:L - skip]
    if inner.size == 0 or inner.mean() < 0.8:
        return None
    # the bar is the run of coloured columns from the first one (gaps of up to 2 px from digits covering it)
    start = int(np.argmax(anyc[:int(8 * sx)])) if anyc[:int(8 * sx)].any() else skip
    end, gap = start, 0
    for c in range(start, anyc.shape[0]):
        if anyc[c]:
            end, gap = c, 0
        else:
            gap += 1
            if gap > 2:
                break
    is_fill = (nf >= 2) & (nf >= nr)
    cut = end + 1                                  # first column of the closing remainder run (end + 1 = no remainder)
    c = end
    while c >= start and not is_fill[c]:
        c -= 1
    cut = c + 1
    fill_px = max(0, cut - start)
    if cut < end - 1:                              # a partly empty bar: the lit end of the fill reads 1 to 2 px long (measured on 5 towers)
        fill_px = max(0, fill_px - int(round(1 * sx)))
    if fill_px <= 1:
        fill_px = 0
    return x0 + start, fill_px, end - start + 1, 1


STD_SX, STD_SY = 730 / 524, 1200 / 868        # the rectified canvas the templates were cut from


def whiteness(win: np.ndarray) -> np.ndarray:
    """0..1 map: 1 for the white/pale-blue interior of the printed digits, 0 for bar colours, sand, outlines. The
    brightness range adapts to the zone (a tower in shade prints dimmer digits): the top is the 98th percentile of the
    value of low-saturation pixels, the bottom 75 below it (never under 105)."""
    hsv = cv2.cvtColor(win, cv2.COLOR_BGR2HSV).astype(np.float32)
    low_s = hsv[..., 1] <= 110
    if low_s.sum() < 4:
        return np.zeros(win.shape[:2], np.float32)
    vhi = float(np.clip(np.percentile(hsv[..., 2][low_s], 98), 150, 255))
    vlo = max(105.0, vhi - 75.0)
    v = np.clip((hsv[..., 2] - vlo) / (vhi - vlo + 1.0), 0, 1)
    s = np.clip((135.0 - hsv[..., 1]) / 80.0, 0, 1)
    return (v * s).astype(np.float32)


GLYPH = (14, 16)          # canvas (w, h) a digit is normalised to (height scaled to fit, aspect kept)


def segment_digits(W: np.ndarray, lead: Optional[float] = 18.0, thr: Optional[float] = None) -> list[tuple[int, int, int, int]]:
    """Digit boxes (c0, c1, r0, r1) in a whiteness map, left to right.

    Rows holding the digits are those with white content; columns are cut at empty columns. The number is the chain of
    runs (gaps up to 4 px) that starts within `lead` px of the zone's left edge (None: the first run). Wide runs are cut
    into equal pieces (touching digits)."""
    if W.size == 0 or W.max() < 0.3:
        return []
    W = W / W.max()
    B = W > (thr if thr is not None else 0.3)
    # drop what cannot be a digit: lines, bar highlights and the tower sprite (digits are 8-17 px tall in std px)
    n, lab, stt, _ = cv2.connectedComponentsWithStats(B.astype(np.uint8), connectivity=8)
    big = [i for i in range(1, n) if 8 <= stt[i][3] <= 17 and (lead is None or stt[i][0] <= lead + 40)]
    if not big:
        return []
    for i in range(1, n):                       # a component taller than a digit is a bar edge or the tower sprite
        if stt[i][3] > 17:
            B[lab == i] = False
    # the digit row band: from the whole digits found (broken strokes of dim digits are smaller than a digit)
    leadc = [i for i in big if lead is None or stt[i][0] <= lead] or big
    r0 = int(min(stt[i][1] for i in leadc))
    r1 = int(max(stt[i][1] + stt[i][3] for i in leadc))
    r1 = min(r1, r0 + 17)
    col = B[r0:r1].sum(axis=0)
    runs, st = [], None
    for c, v in enumerate(col):
        if v >= 1 and st is None:
            st = c
        elif v < 1 and st is not None:
            runs.append((st, c))
            st = None
    if st is not None:
        runs.append((st, len(col)))
    runs = [r for r in runs if r[1] - r[0] >= 2 and B[r0:r1, r[0]:r[1]].sum() >= 8]      # not a speck
    if not runs:
        return []
    # chains of runs (gaps up to 4 px)
    chains: list[list[tuple[int, int]]] = []
    for r in runs:
        if chains and r[0] - chains[-1][-1][1] <= 4:
            chains[-1].append(r)
        else:
            chains.append([r])
    if lead is not None:                            # the number starts at the left edge of the zone
        cands = [c for c in chains if c[0][0] <= lead]
        if not cands:
            return []
        chain = cands[0]
    else:                                           # centred numbers (kings): the chain with the most white
        chain = max(chains, key=lambda c: sum(int(B[r0:r1, a:b].sum()) for a, b in c))
    h = r1 - r0
    out = []
    for a, b in chain:
        k = int(round((b - a) / (0.8 * h))) if (b - a) > 1.3 * h else 1
        if k >= 2:
            for j in range(k):
                lo = a + int(round((b - a) * j / k))
                hi = a + int(round((b - a) * (j + 1) / k))
                cut = lo
                if j:      # move the cut to the weakest column near the equal split
                    seg = col[max(a, lo - 2):min(b, lo + 3)]
                    cut = max(a, lo - 2) + int(np.argmin(seg))
                out.append([cut, hi, r0, r1])
        else:
            out.append([a, b, r0, r1])
    return [(int(c0), int(c1), int(a), int(b)) for c0, c1, a, b in out]


def glyph_canvas(patch: np.ndarray) -> np.ndarray:
    """A whiteness patch (one digit) on the fixed canvas: height to GLYPH[1], width scaled by the same factor, centred."""
    h, w = patch.shape
    cw, ch = GLYPH
    nw = max(2, min(cw, int(round(w * ch / h))))
    sm = cv2.resize(patch.astype(np.float32), (nw, ch), interpolation=cv2.INTER_AREA)
    out = np.zeros((ch, cw), np.float32)
    x0 = (cw - nw) // 2
    out[:, x0:x0 + nw] = sm
    m = out.max()
    return out / m if m > 0 else out


class DigitReader:
    """Digit reader: the digits are cut out of the whiteness map of the zone (`segment_digits`) and each is matched against
    labelled real digits (exemplars_digits/<set>/<digit>_<name>.png, canvases from tools/build_digit_templates.py).
    Sets: 'enemy' (opponent towers; the digits sit above the bar) and 'friendly' (ours; larger). Score = soft IoU; the
    confidence of a number is the lowest (best - best other digit) margin over its digits, capped at the match score."""

    def __init__(self, root: Optional[Path] = None, min_score: float = 0.5,
                 templates: Optional[dict[str, list[tuple[str, np.ndarray]]]] = None) -> None:
        root = DIGIT_DIR if root is None else root
        self.min_score = min_score
        self.t: dict[str, list[tuple[str, np.ndarray]]] = {"enemy": [], "friendly": []}
        for team in self.t:
            if templates is not None:
                self.t[team] = list(templates.get(team, []))
                continue
            d = root / team
            for f in sorted(d.glob("*.png")) if d.exists() else []:
                im = cv2.imread(str(f), cv2.IMREAD_GRAYSCALE)
                if im is not None and im.shape == (GLYPH[1], GLYPH[0]) and f.name[0].isdigit():
                    self.t[team].append((f.name[0], im.astype(np.float32) / 255.0))
        self._stack: dict[str, tuple[np.ndarray, np.ndarray, list[str]]] = {}
        for team, items in self.t.items():
            if items:
                st = np.stack([tp for _, tp in items])
                labels = np.array([d for d, _ in items])
                self._stack[team] = (st, labels, sorted(set(labels.tolist())))

    def __bool__(self) -> bool:
        return any(self.t.values())

    def classify(self, canvas: np.ndarray, team: str) -> tuple[Optional[str], float, float]:
        """(digit, score, margin to the best other digit); score = soft IoU with the closest labelled example."""
        if team not in self._stack:
            return None, 0.0, 0.0
        st, labels, classes = self._stack[team]
        sc = np.minimum(st, canvas).sum(axis=(1, 2)) / np.maximum(np.maximum(st, canvas).sum(axis=(1, 2)), 1e-6)
        best = sorted(((float(sc[labels == c].max()), c) for c in classes), reverse=True)
        return best[0][1], best[0][0], best[0][0] - (best[1][0] if len(best) > 1 else 0.0)

    def read_zone(self, zone_w: np.ndarray, team: str, lead: Optional[float] = 18.0) -> tuple[Optional[str], float, list]:
        if team not in self._stack or zone_w.shape[0] < 8 or zone_w.shape[1] < 6:
            return None, 0.0, []
        segs = segment_digits(zone_w, lead)
        if not segs or len(segs) > 5:
            return None, 0.0, []
        scored = []
        for c0, c1, r0, r1 in segs:
            d, sc, mg = self.classify(glyph_canvas(zone_w[r0:r1, c0:c1]), team)
            scored.append((d, sc, mg, c0))
        junk = 0
        while len(scored) > 1 and scored[-1][1] < 0.45:        # a smudge of the tower sprite after the number
            scored.pop()
            junk += 1
        out, conf, digits = [], 1.0, ""
        for d, sc, mg, c0 in scored:
            if d is None or sc < self.min_score:
                return None, 0.0, [(None, c0, round(sc, 3))]
            digits += d
            conf = min(conf, sc, 0.5 + mg)
            out.append((d, c0, round(sc, 3)))
        if junk:
            conf = min(conf, 0.6)
        return digits, round(conf, 3), out


_READER: Optional[DigitReader] = None


def digit_reader() -> DigitReader:
    global _READER
    if _READER is None:
        _READER = DigitReader()
    return _READER


# ----------------------------------------------------------------------------------------------------- reading

def _digits_in(img: np.ndarray, team: str, x0: int, x1: int, y0: int, y1: int, sx: float, sy: float,
               reader: Optional[DigitReader], lead: Optional[float] = 18.0) -> tuple[Optional[str], float, list]:
    h, w = img.shape[:2]
    x0, x1, y0, y1 = max(0, x0), min(w, x1), max(0, y0), min(h, y1)
    if x1 <= x0 or y1 <= y0:
        return None, 0.0, []
    zone = img[y0:y1, x0:x1]
    if abs(sx - STD_SX) > 0.02 or abs(sy - STD_SY) > 0.02:       # bring other capture sizes to the template scale
        zone = cv2.resize(zone, None, fx=STD_SX / sx, fy=STD_SY / sy, interpolation=cv2.INTER_CUBIC)
    reader = reader if reader is not None else digit_reader()
    s, conf, peaks = reader.read_zone(whiteness(zone), team, lead)
    return s, conf, [(x0, y0, x1, y1)] + peaks


def read_princess(img: np.ndarray, name: str, sx: float, sy: float, reader: Optional[DigitReader] = None,
                  digits: bool = True) -> BarRead:
    team = _team(name)
    best = None
    for loose in (False, True):          # the dim-crown pass only runs when the normal one found no bar
        for c in sorted(_crowns(img, _CROWN_BAND[name], sx, sy, loose), key=lambda c: -c[4]):
            x, y, w, h, _ = c
            cy, bs = y + h // 2, x + w - int(2 * sx)
            sp = _bar_span(img, team, bs, cy, sx, sy, 3, _BAR_LEN)
            if sp is not None:
                best = (c, sp, cy)
                break
        if best is not None:
            break
    if best is None:
        return BarRead(False)
    (x, y, w, h, _), (first, fill_px, bar_px, _), cy = best
    frac = 0.0 if fill_px <= 1 else min(1.0, (fill_px + 1) / max(bar_px, fill_px + 1, 1))
    if bar_px < int(30 * sx):                                 # a short run is a fragment of something else
        return BarRead(False)
    L = int(_BAR_LEN * sx)
    if team == "enemy":
        dy0, dy1 = cy - int(19 * sy), cy + int(2 * sy)
    else:
        dy0, dy1 = cy - int(2 * sy), cy + int(20 * sy)
    s, conf, gl = (_digits_in(img, team, first - int(3 * sx), first + L + int(4 * sx), dy0, dy1, sx, sy, reader)
                   if digits else (None, 0.0, []))
    val = int(s) if s and 1 <= len(s) <= 4 else None
    return BarRead(True, round(frac, 3), s, val, conf, (first, cy - int(6 * sy), first + bar_px, cy + int(6 * sy)),
                   fill_px, bar_px, gl)


def _hruns(mask: np.ndarray, min_len: int, gap: int = 2) -> list[tuple[int, int, int]]:
    """Per row: the longest run (gaps up to `gap`) as (length, first, last); (0, 0, 0) when shorter than min_len."""
    out = []
    for r in range(mask.shape[0]):
        cols = np.flatnonzero(mask[r])
        best = (0, 0, 0)
        if cols.size >= min_len:
            s0 = p = int(cols[0])
            for c in cols[1:]:
                c = int(c)
                if c - p > gap + 1:
                    if p - s0 + 1 > best[0]:
                        best = (p - s0 + 1, s0, p)
                    s0 = c
                p = c
            if p - s0 + 1 > best[0]:
                best = (p - s0 + 1, s0, p)
        out.append(best if best[0] >= min_len else (0, 0, 0))
    return out


def read_king(img: np.ndarray, name: str, sx: float, sy: float, reader: Optional[DigitReader] = None,
              digits: bool = True) -> BarRead:
    """King plate: a flat bar interior (team colour fill + dark remainder) between two gold frame rows.

    The interior block is found first (rows whose long run is fill or dark; sand and stone have none), then the gold frame
    is checked directly above and below it. Fill is read from the interior's left end."""
    x0, y0, x1, y1 = (int(v * s) for v, s in zip(_KING_BAND[name], (sx, sy, sx, sy)))
    h, w = img.shape[:2]
    x0, y0, x1, y1 = max(0, x0), max(0, y0), min(w, x1), min(h, y1)
    if y1 - y0 < 10 or x1 - x0 < 30:
        return BarRead(False)
    team = _team(name)
    reg = img[y0:y1, x0:x1]
    hsv = cv2.cvtColor(reg, cv2.COLOR_BGR2HSV)
    if team == "enemy":
        fillm = cv2.inRange(hsv, (160, 115, 140), (180, 255, 255)) > 0     # the remainder is red-brown (hue 0-5), not pink
    else:
        fillm = cv2.inRange(hsv, (93, 100, 150), (112, 255, 255)) > 0
    dark = cv2.inRange(hsv, (0, 0, 28), (180, 255, 125)) > 0      # not the black letterbox bars
    if team == "enemy":                          # interior = fill, or the translucent remainder (mauve/brown), or dark
        loose = (cv2.inRange(hsv, (150, 40, 90), (180, 255, 255)) | cv2.inRange(hsv, (0, 40, 90), (25, 255, 215))) > 0
    else:
        loose = cv2.inRange(hsv, (90, 40, 90), (115, 255, 255)) > 0
    inter = fillm | dark | loose
    gold = cv2.inRange(hsv, (15, 100, 150), (33, 255, 255)) > 0
    runs = _hruns(inter, int(45 * sx))
    r = 0
    n = len(runs)
    while r < n:
        if runs[r][0] == 0:
            r += 1
            continue
        r2 = r
        while r2 + 1 < n and runs[r2 + 1][0] and abs(runs[r2 + 1][2] - runs[r][2]) <= 6 * sx:
            r2 += 1
        rows = range(r, r2 + 1)
        a = int(np.min([runs[i][1] for i in rows]))
        b = int(np.median([runs[i][2] for i in rows]))
        height = (r2 - r + 1) / sy
        if 2.5 <= height <= 20 and b - a >= 50 * sx:
            above = gold[max(0, r - 4):r, a:b + 1].mean(axis=1) if r > 0 else np.zeros(1)
            win = gold[r2 + 1:r2 + 1 + int(10 * sy), a:b + 1].mean(axis=1) if r2 + 1 < n else np.zeros(1)
            hit = np.flatnonzero(win >= 0.4)
            # the printed number sits on the top frame row of an enemy plate and hides much of its gold: a firm bottom frame row lets 0.25 do
            if above.size and hit.size and (above.max() >= 0.4 or (above.max() >= 0.25 and win.max() >= 0.7)):
                r2 = r2 + 1 + int(hit[0]) - 1          # the interior runs down to the bottom frame row (digits may cover it)
                break
        r = r2 + 1
    else:
        return BarRead(False)
    top, bottom = r, r2
    frame = np.vstack([gold[max(0, top - 4):top, a:b + 4], gold[bottom + 1:bottom + 5, a:b + 4]])
    gc = np.flatnonzero(frame.any(axis=0))
    if gc.size:                                  # the right gold cap ends the bar; dark scenery beyond it is not bar
        b = min(b, a + int(gc.max()) - int(2 * sx))
    lead_g = gold[top:bottom + 1, a:a + int(45 * sx)].mean(axis=0) >= 0.35 if bottom >= top else np.zeros(1, bool)
    if lead_g.any():                              # the crown and the left cap of the frame are not bar
        a += int(np.flatnonzero(lead_g).max()) + 1
    bar_px = b - a + 1
    if bar_px < 45 * sx:
        return BarRead(False)
    colf = fillm[top:bottom + 1, a:b + 1].any(axis=0)
    fend, gap = -1, 0
    for cc in range(colf.shape[0]):
        if colf[cc]:
            fend, gap = cc, 0
        else:
            gap += 1
            if gap > 3:
                break
    fill_px = fend + 1
    frac = 0.0 if fill_px <= 1 else round(min(1.0, (fill_px + 1) / bar_px), 3)
    fx0, fx1 = x0 + a, x0 + b
    cy = y0 + (top + bottom) // 2
    if team == "enemy":
        dy0, dy1 = y0 + top - int(17 * sy), y0 + top + int(2 * sy)
    else:
        dy0, dy1 = cy - int(2 * sy), cy + int(24 * sy)
    s, conf, gl = _digits_in(img, team, fx0, fx1, dy0, dy1, sx, sy, reader, None) if digits else (None, 0.0, [])
    val = int(s) if s and 1 <= len(s) <= 4 else None
    return BarRead(True, frac, s, val, conf, (fx0, y0 + top, fx1, y0 + bottom), fill_px, bar_px, gl)


def read_all(img: np.ndarray, cfg: dict[str, Any], reader: Optional[DigitReader] = None, digits: bool = True,
             kings: bool = True) -> dict[str, BarRead]:
    ref = tuple(cfg["ref_size"])
    h, w = img.shape[:2]
    sx, sy = w / ref[0], h / ref[1]
    out = {n: read_princess(img, n, sx, sy, reader, digits) for n in PRINCESS}
    if kings:
        for n in ("enemy_king", "your_king"):
            out[n] = read_king(img, n, sx, sy, reader, digits)
    return out


# Perception round 2026-11-27 (speed): a tower plate that looks exactly as it did on the frame it was last read gives the same reading, so
# TowerReader keeps a small grey signature of each plate region and reuses the stored BarRead while the signature holds (PLATE_MAX_DIFF), with a
# fresh read at least every PLATE_MAX_REUSE frames. A changed number, a bar that moves, a unit walking over the plate all change it.
PLATE_MAX_DIFF = 0.6             # mean grey difference over the region (full resolution)
PLATE_MAX_PIX = 0.0015           # share of region pixels that may change by more than 40 grey levels (a changed digit is ~0.3 %)
PLATE_MAX_REUSE = 20


def _region_of(img: np.ndarray, name: str, r: "BarRead", sx: float, sy: float) -> tuple:
    """Frame-px box a reading depends on: the bar and its digit zone (plus the crown left of a princess bar) when the plate was found,
    else the whole search band (a plate may appear anywhere in it)."""
    h, w = img.shape[:2]
    if r.present and r.box is not None:
        x0, y0, x1, y1 = r.box
        if r.glyphs:
            zx0, zy0, zx1, zy1 = r.glyphs[0]
            x0, y0, x1, y1 = min(x0, zx0), min(y0, zy0), max(x1, zx1), max(y1, zy1)
        if name in PRINCESS:
            x0 -= int(20 * sx)
        box = (x0 - 2, y0 - 2, x1 + 2, y1 + 2)
    else:
        bx0, by0, bx1, by1 = (_CROWN_BAND.get(name) or _KING_BAND[name])
        box = (int(bx0 * sx), int(by0 * sy), int((bx1 + (60 if name in PRINCESS else 0)) * sx), int(by1 * sy))
    return max(0, box[0]), max(0, box[1]), min(w, box[2]), min(h, box[3])


def _sig(img: np.ndarray, box: tuple) -> Optional[np.ndarray]:
    a, b, c, d = box
    if c - a < 4 or d - b < 4:
        return None
    return cv2.cvtColor(img[b:d, a:c], cv2.COLOR_BGR2GRAY)


def _same_sig(a: Optional[np.ndarray], b: Optional[np.ndarray]) -> bool:
    if a is None or b is None or a.shape != b.shape:
        return False
    dif = cv2.absdiff(a, b)
    return float(dif.mean()) <= PLATE_MAX_DIFF and float((dif > 40).mean()) <= PLATE_MAX_PIX


class TowerReader:
    """Per-frame reader for the live loop: princess bars every frame, the printed numbers every `digit_every`-th frame (a
    number is carried over while the bar fill stays within 2 points of the frame it was read on), the king plates every
    `king_every`-th frame (the last reading is reused in between). About 4 ms per frame instead of 11. `cache_plates`: an unchanged
    plate reuses its last reading (see _region_of / PLATE_MAX_DIFF)."""

    def __init__(self, cfg: dict[str, Any], digit_every: int = 2, king_every: int = 3, reader: Optional[DigitReader] = None,
                 cache_plates: bool = False) -> None:
        self.cfg, self.digit_every, self.king_every, self.reader = cfg, max(1, digit_every), max(1, king_every), reader
        self.n = 0
        self.last: dict[str, BarRead] = {}
        self.cache_plates = cache_plates
        self.sig: dict[str, tuple] = {}          # tower -> (signature, BarRead read from it with digits, reuses)
        self.plate_hits = 0

    def reset(self) -> None:
        self.n = 0
        self.last = {}
        self.sig = {}

    def read(self, img: np.ndarray) -> dict[str, BarRead]:
        if self.cache_plates:
            return self._read_cached(img)
        return self._read(img)

    def _read_cached(self, img: np.ndarray) -> dict[str, BarRead]:
        ref = tuple(self.cfg["ref_size"])
        h, w = img.shape[:2]
        sx, sy = w / ref[0], h / ref[1]
        do_digits = self.n % self.digit_every == 0
        do_kings = self.n % self.king_every == 0 or not any(k in self.last for k in ("enemy_king", "your_king"))
        self.n += 1
        out: dict[str, BarRead] = {}
        for n in ALL:
            king = n.endswith("king")
            old = self.sig.get(n)
            if old is not None and old[3] < PLATE_MAX_REUSE and _same_sig(_sig(img, old[0]), old[1]):
                self.sig[n] = (old[0], old[1], old[2], old[3] + 1)
                out[n] = old[2]
                self.plate_hits += 1
                continue
            if king and not do_kings and n in self.last:
                out[n] = self.last[n]
                continue
            r = read_king(img, n, sx, sy, self.reader, do_digits) if king else read_princess(img, n, sx, sy, self.reader, do_digits)
            if not do_digits and not king:
                prev = self.last.get(n)
                if (r.present and prev is not None and prev.present and prev.value is not None and r.frac is not None
                        and prev.frac is not None and abs(r.frac - prev.frac) <= 0.02):
                    r.digits, r.value, r.digit_conf, r.glyphs = prev.digits, prev.value, prev.digit_conf, prev.glyphs
            out[n] = r
            if do_digits or not r.present:        # only a reading made WITH the digits (or a plate that is not there) is reused later
                box = _region_of(img, n, r, sx, sy)
                self.sig[n] = (box, _sig(img, box), r, 0)
            else:
                self.sig.pop(n, None)
        self.last = out
        return out

    def _read(self, img: np.ndarray) -> dict[str, BarRead]:
        do_digits = self.n % self.digit_every == 0
        do_kings = self.n % self.king_every == 0 or not any(k in self.last for k in ("enemy_king", "your_king"))
        self.n += 1
        out = read_all(img, self.cfg, self.reader, do_digits, do_kings)
        for k in ("enemy_king", "your_king"):
            if k not in out:
                out[k] = self.last.get(k, BarRead(False))
        if not do_digits:
            for k, r in out.items():
                old = self.last.get(k)
                if (k in PRINCESS and r.present and old is not None and old.present and old.value is not None
                        and r.frac is not None and old.frac is not None and abs(r.frac - old.frac) <= 0.02):
                    r.digits, r.value, r.digit_conf, r.glyphs = old.digits, old.value, old.digit_conf, old.glyphs
        self.last = out
        return out


def tower_health(img: np.ndarray, cfg: dict[str, Any]) -> dict[str, Optional[float]]:
    """Bar fill fractions of the six towers (stateless; `img` is the BGR capture of the whole game window).
    None = no bar: destroyed or covered (princess), or not hit yet (king). A bar with nothing left in it reads 0.0."""
    reads = read_all(img, cfg)
    out: dict[str, Optional[float]] = {}
    for n in ALL:
        r = reads[n]
        out[n] = r.frac if r.present else None
    if not cfg.get("towers", {}).get("read_own_king", True):
        out.pop("your_king", None)
    return out


# ----------------------------------------------------------------------------------------------------- over time

@dataclass
class TowerState:
    hp: Optional[float] = None            # best estimate, absolute
    frac: Optional[float] = None
    conf: float = 0.0
    source: str = "none"
    missing_since: Optional[float] = None
    destroyed: bool = False
    seen: bool = False
    last_t: Optional[float] = None        # time of the last believed read
    pending: Optional[dict] = None        # a drop too fast to believe yet: {"hp", "hp_now", "frac", "t0", "n", "worst", "from"}
    higher: list = field(default_factory=list)   # consecutive honest reads above the held value: [(t, hp, frac)]
    history: list = field(default_factory=list)  # [(t, hp)] believed values of the last seconds
    corrections: int = 0                  # times a held low value was overturned by repeated higher reads
    rejected_drops: int = 0               # fast drops that did not repeat and were discarded
    big_drops: int = 0                    # fast drops that did repeat (real, or a persistent misread)
    revive: list = field(default_factory=list)   # consecutive confident reads of a tower declared destroyed: [(t, hp)]
    pre_destroy: Optional[tuple] = None   # (hp, frac) believed when the bar went missing
    warm: list = field(default_factory=list)     # king only: reads of the first KING_FIRST_S [(t, hp, frac, conf, src)]
    first_t: Optional[float] = None       # time of the first believed read
    last_dig: Optional[tuple] = None      # (t, value) of the last confident printed number (recorder cycle 3, kings)
    strong_destroy: bool = False          # destroyed from a low value (perception round): reviving it needs more reads
    long_hist: list = field(default_factory=list)   # [(t, hp)] believed values of the last LOSS_RATE_WINDOW_S (destroy evidence)
    destroyed_t: Optional[float] = None
    bar_hist: list = field(default_factory=list)  # [(t, bar fraction)] raw bar reads of the last BAR_HIGH_S seconds
    rejected_over: int = 0                # numbers above the highest HP the tower's level allows, dropped
    repaired: int = 0                     # numbers whose lost last digit was restored from the bar (repair_digits)
    dig_hp: Optional[float] = None        # that number (anchor for bar-only frames: hp = dig_hp + (bar - dig_bar) x maximum)
    dig_bar: Optional[float] = None       # bar fill read on the frame the believed value came from a printed number (see BAR_STILL)


class TowerTracker:
    """Fuse the per-frame readings into stable fractions, absolute HP and a confidence per tower.

    * maximum HP per (team, princess/king): learned from readings. A full bar (fraction >= 0.93) with readable digits gives
      the maximum directly (the most common such value of the match: one wrong full read cannot raise it); a partial bar with digits
      gives digits / fraction (median of the estimates).
    * HP of a tower = the digits when they are readable and agree with the bar (|digits/max - fraction| <= 0.1; a number below 3 % of
      the maximum needs a bar below 10 % as well), else fraction * max; HP never rises through noise (a reading above the running
      value + noise is ignored) EXCEPT when RAISE_CONFIRM consecutive digit+bar reads, close to each other, are all above it: then the
      held value was the misread and it is replaced (counted in `corrections`).
    * a fall faster than DROP_BASE * max + DROP_RATE * dt must repeat on DROP_CONFIRM reads (all still below half of the fall) before it
      is believed; until then the old value stays and `pending` describes the candidate.
    * a princess tower whose bar vanishes is held for `hold_s` seconds, then reported destroyed (HP 0.0); a king bar that
      is not there is "not hit yet" (1.0 is NOT assumed: fraction None, source 'no_bar').
    """

    def __init__(self, hold_s: float = 1.5) -> None:
        self.hold_s = hold_s
        self.reset()

    def reset(self) -> None:
        self.state = {n: TowerState() for n in ALL}
        self._last_t: Optional[float] = None
        self._cur_bar: Optional[float] = None
        self._anchored = False
        self.max_hp: dict[str, Optional[float]] = {}
        self._est: dict[str, list[float]] = {}
        self._full: dict[str, list[int]] = {}
        self._full_frac: dict[str, dict[int, list[float]]] = {}

    @staticmethod
    def _grp(name: str) -> str:
        return name.split("_")[0] + ("_king" if name.endswith("king") else "_princess")

    def _cap(self, name: str) -> float:
        """Highest HP this tower can show: its learned maximum, else its level's table entry, else the table's top."""
        g = self._grp(name)
        mx = self.max_hp.get(g)
        if mx:
            return float(mx)
        pm = self.max_hp.get(name.split("_")[0] + "_princess")
        if g.endswith("_king") and pm in PRINCESS_HP:
            return float(KING_HP[PRINCESS_HP.index(pm)])
        return float((KING_HP if g.endswith("_king") else PRINCESS_HP)[-1])

    def _learn(self, name: str, r: BarRead) -> None:
        g = self._grp(name)
        if r.value is None or r.digit_conf < 0.45:
            return
        if r.frac is not None and r.frac >= 0.93:
            self._full.setdefault(g, []).append(r.value)
            self._full[g] = self._full[g][-60:]
            self._full_frac.setdefault(g, {}).setdefault(r.value, []).append(r.frac)
        elif r.frac is not None and r.frac >= 0.15:
            if g.endswith("_king") and not self._full.get(g):
                prior = self.max_hp.get(g.split("_")[0] + "_princess")
                if prior is None or abs((r.value / r.frac) / (prior * KING_PER_PRINCESS) - 1.0) > KING_PRIOR_TOL:
                    return                     # a partial (filling-in or misread) king bar: no maximum from it
            self._est.setdefault(g, []).append(r.value / r.frac)
            self._est[g] = self._est[g][-15:]
        if self._full.get(g):
            vals = self._full[g]
            top = max(set(vals), key=lambda v: (vals.count(v), v))
            fr = self._full_frac.get(g, {}).get(top) or [1.0]
            self.max_hp[g] = snap_max(g, float(top), float(np.median(fr)))
        elif self._est.get(g):
            self.max_hp[g] = snap_max(g, float(np.median(self._est[g])))
        team = g.split("_")[0]
        pm, kg = self.max_hp.get(team + "_princess"), team + "_king"
        if g == kg and pm in PRINCESS_HP and not self._full.get(kg):      # only once THIS king printed a readable number
            # a team's towers share one level: with the princess maximum known, the king's is the table entry of that level. A king bar read
            # off (0.67 for 0.81) made value / fraction swing the learned king maximum between 3568 and 3768 inside one match.
            self.max_hp[kg] = float(KING_HP[PRINCESS_HP.index(pm)])

    @staticmethod
    def _unproven_empty_king(st: "TowerState", r: BarRead) -> bool:
        """A king reading with an EMPTY bar (fraction 0.0, no printed number) is believed only when this king was seen with a real bar earlier
        (a bar that drained to nothing). 20261126-203539 m1: the red strip at the top of the arena passed the plate test and read enemy_king 0.0 from
        t=0, so the advisor and the result code saw a destroyed king. None (unknown) is the honest value for 'no king bar seen'."""
        if r.frac is None or r.frac > 0.0 or r.value is not None:
            return False
        return not (st.seen and st.frac is not None and st.frac > 0.0)

    @staticmethod
    def _candidate(r: BarRead, mx: Optional[float]) -> tuple:
        """(hp, frac, conf, source) of one read before any temporal check."""
        frac, hp, conf, src = r.frac, None, 0.4, "bar"
        if r.value is not None and r.digit_conf >= 0.3:
            small = bool(mx) and r.value < 0.03 * mx
            agrees = bool(mx) and abs(r.value / mx - (r.frac or 0.0)) <= 0.1
            if mx and not agrees and (r.frac or 0.0) <= 0.15 and r.value / mx <= 0.25:
                agrees = True      # the printed number covers the left end of the bar, where a low fill lives: the bar cannot resolve under ~15 % (measured on state/audit_snaps: 145 and 276 HP read fill 0)
            if mx and r.value <= mx * 1.03 and agrees and (not small or (r.frac or 0.0) <= 0.1):
                hp, frac, conf, src = float(r.value), r.value / mx, min(1.0, 0.55 + r.digit_conf), "digits+bar"
            elif mx is None:
                hp, conf, src = float(r.value), 0.5, "digits"
                frac = r.frac
        if hp is None and mx and r.frac is not None:
            hp, conf, src = r.frac * mx, 0.4 if r.frac > 0 else 0.35, "bar"
            if r.frac == 0.0:
                hp = 0.005 * mx            # an empty-looking bar with the plate still shown: a few HP left
        return hp, frac, conf, src

    def _accept(self, st: TowerState, hp: float, frac: Optional[float], conf: float, src: str, t: float) -> None:
        if src.startswith("digits") and src != "digits_held":
            st.dig_bar, st.dig_hp = self._cur_bar, hp
        elif src.startswith("bar") and not self._anchored:
            st.dig_bar = st.dig_hp = None            # an estimate from the bar alone: nothing to anchor on
        st.hp = hp
        if frac is not None:
            st.frac = round(float(frac), 4)
        st.conf, st.source, st.seen = round(float(conf), 2), src, True
        st.last_t = t
        st.pending = None
        st.higher = []
        st.history.append((t, hp))
        st.history = [h for h in st.history if t - h[0] <= 3 * RATE_WINDOW_S]
        st.long_hist.append((t, hp))
        st.long_hist = [h for h in st.long_hist if t - h[0] <= LOSS_RATE_WINDOW_S]

    def _destroy_after(self, name: str, st: "TowerState") -> float:
        """Seconds a princess bar must stay gone before the tower is called destroyed (see DESTROY_LOW_FRAC above)."""
        mx = self.max_hp.get(self._grp(name))
        hp = st.hp
        if hp is None:
            frac = st.frac
            return self.hold_s if (frac is None or frac <= DESTROY_LOW_FRAC) else HIDDEN_MAX_S
        if mx and hp <= DESTROY_LOW_FRAC * mx:
            return self.hold_s
        rate = 0.0
        if len(st.long_hist) >= 2:
            (t0, h0), (t1, h1) = st.long_hist[0], st.long_hist[-1]
            if t1 - t0 >= 0.5:
                rate = max(0.0, h0 - h1) / (t1 - t0)
        if rate <= 1e-6:
            return HIDDEN_MAX_S
        return min(HIDDEN_MAX_S, max(self.hold_s, hp / rate))

    def hidden(self, t: Optional[float] = None) -> dict:
        """{tower: seconds its bar has been missing} for seen, not destroyed princess towers whose plate is hidden right now."""
        out = {}
        for n in PRINCESS:
            st = self.state[n]
            if st.seen and not st.destroyed and st.missing_since is not None:
                out[n] = round(max(0.0, (t if t is not None else (self._last_t or 0.0)) - st.missing_since), 2)
        return out

    def update(self, reads: dict, t: float) -> dict:
        self._last_t = t
        for n, r in reads.items():
            st = self.state[n]
            if r.present and n.endswith("king") and self._unproven_empty_king(st, r):
                r = BarRead(False)            # a plate-shaped strip with an empty bar that was never a king bar: unknown, not "king destroyed"
            if not r.present:
                if st.missing_since is None:
                    st.missing_since = t
                if st.destroyed:
                    st.revive = []                # perception round: revive reads must be consecutive (a destroyed plate shows nothing)
                if n.endswith("king"):
                    if st.seen and t - st.missing_since >= self.hold_s * 2:
                        st.source = "no_bar"      # a bar that was there and went: hidden or the king is gone; keep the number
                    elif not st.seen:
                        st.frac, st.hp, st.conf, st.source = None, None, 0.0, "no_bar"
                elif st.seen and not st.destroyed and t - st.missing_since >= self._destroy_after(n, st):
                    mx = self.max_hp.get(self._grp(n))
                    st.strong_destroy = bool(st.hp is None or (mx and st.hp <= DESTROY_LOW_FRAC * mx))
                    st.pre_destroy = (st.hp, st.frac)
                    st.destroyed, st.frac, st.hp, st.conf, st.source = True, 0.0, 0.0, 0.9, "destroyed"
                    st.pending, st.higher, st.revive = None, [], []
                    st.destroyed_t = t
                    st.history.append((t, 0.0))
                continue
            st.missing_since = None
            if st.destroyed and n in PRINCESS:
                # Towers do not come back, but a covered bar is not a destroyed tower. Improver cycle 4: 224910 m1 right tower 1890 -> 0 at
                # 71.8 s and 224313 m2 left 1678 -> 0 at 124.2 s ("destroyed" after the bar was hidden >= hold_s) and then 1890/1.0 (digit conf
                # 0.5-0.57) and 1678/0.863 were read every frame for the rest of the match and ignored. A destroyed tower shows rubble, no bar
                # and no number: REVIVE_N confident reads in a row that agree with the value before the gap bring it back.
                mx = self.max_hp.get(self._grp(n))
                if mx:
                    ok = (r.value is not None and r.digit_conf >= 0.45 and r.frac is not None and r.frac >= 0.1
                          and 0.1 * mx <= r.value <= mx * 1.03 and abs(r.value / mx - r.frac) <= 0.15)
                else:                             # no maximum learned yet (112603_m1): the number must agree with the bar on its own
                    ok = (r.value is not None and r.digit_conf >= 0.45 and r.frac is not None and r.frac >= 0.1 and r.value >= 50)
                pre = st.pre_destroy[0] if st.pre_destroy else None
                if ok and (pre is None or pre <= 0 or r.value <= pre * 1.06 + 8):
                    keep_s = REVIVE_S_STRONG if st.strong_destroy else REVIVE_S
                    prev = [p for p in st.revive if t - p[0] <= max(keep_s, REVIVE_S)]
                    if prev and abs(prev[-1][1] - r.value) > 0.08 * (mx or r.value / max(r.frac, 0.1)) + 8:
                        prev = []                 # the reads must agree with each other
                    st.revive = prev + [(t, float(r.value))]
                else:
                    st.revive = []
                need_n = REVIVE_N_STRONG if st.strong_destroy else REVIVE_N
                span = st.revive[-1][0] - st.revive[0][0] if st.revive else 0.0
                if len(st.revive) < need_n or (st.strong_destroy and span < 0.5 * REVIVE_S_STRONG):
                    continue
                st.destroyed, st.revive, st.pending, st.higher = False, [], None, []
                st.strong_destroy, st.destroyed_t = False, None
                if not mx:
                    mx = float(r.value) / max(float(r.frac), 0.1)
                st.hp, st.frac = float(r.value), float(r.value) / mx
                st.conf, st.source, st.last_t = round(float(r.digit_conf), 2), "revived", t
                st.corrections += 1
                st.history = [(t, st.hp)]
                st.long_hist = [(t, st.hp)]
                continue
            cap = self._cap(n)
            if r.value is not None and r.value > cap * 1.03:
                # above anything this tower can have (8528 on a king of 3568: misread, and with no maximum known yet it was believed and held for
                # 340 frames of 20261204-213230 m179)
                r = BarRead(r.present, r.frac, None, None, 0.0, r.box, r.fill_px, r.bar_px, r.glyphs)
                st.rejected_over += 1
            rv, fixed = repair_digits(r.value, r.frac, self._grp(n), self.max_hp.get(self._grp(n)))
            if fixed:
                r = BarRead(r.present, r.frac, str(rv), rv, min(r.digit_conf, 0.6), r.box, r.fill_px, r.bar_px, r.glyphs)
                st.repaired += 1
            self._learn(n, r)
            mx = self.max_hp.get(self._grp(n))
            if r.value is not None and r.digit_conf >= 0.45 and (not mx or r.value <= mx * 1.03):
                st.last_dig = (t, float(r.value))
            hp, frac, conf, src = self._candidate(r, mx)
            self._cur_bar, self._anchored = r.frac, False
            if r.frac is not None:
                st.bar_hist = [(tt, f) for tt, f in st.bar_hist if t - tt <= BAR_HIGH_S] + [(t, r.frac)]
            if (src == "bar" and r.value is None and st.hp is not None and st.dig_bar is not None and st.dig_hp is not None and mx
                    and r.frac is not None and r.frac > 0.0):
                # no readable number on this frame: the bar is read RELATIVE to the frame the believed number was read on (fraction x maximum
                # is only good to a few percent, and a king bar can sit 0.15 off for a whole match: 20261204-213230 m91 king 3098 printed for
                # 43 s, 2371 published; m151 king 3138 -> 2947 -> 3138 on every skipped number). A bar that moved less than BAR_STILL is noise.
                fh = max([f for tt, f in st.bar_hist if t - tt <= BAR_SHORT_S] + [r.frac])    # a one-frame dip of the bar is not damage
                d = fh - st.dig_bar
                est = st.dig_hp if d >= -BAR_STILL else max(0.0, st.dig_hp + d * mx)
                if est == st.dig_hp:
                    hp, frac, conf, src = est, est / mx, st.conf, "digits_held"
                else:
                    hp, frac, conf, src = est, est / mx, 0.4, "bar"
                    self._anchored = True
            if hp is None:                        # no maximum known yet and no readable number: the bar fraction alone (never rises)
                if frac is not None:
                    st.frac = round(float(frac if st.frac is None else min(frac, st.frac)), 4)
                    st.conf, st.source, st.seen, st.last_t = 0.4, "bar", True, t
                continue
            if st.hp is not None and mx and src == "bar":
                # digits were rejected because they disagree with the bar. Before round 9 the bar won, and a bar whose fill was not found
                # (frac 0.0 on a healthy tower: 0.005 * 1890 = 9, 0.005 * 3052 = 15) pinned the tower. Digits that continue the believed value win.
                dig = float(r.value) if (r.value is not None and r.digit_conf >= 0.45 and r.value <= mx * 1.03) else None
                allowed0 = DROP_BASE * mx + DROP_RATE * max(0.0, t - (st.last_t if st.last_t is not None else t))
                tight = DIGIT_TIGHT * mx + 100.0 * max(0.0, t - (st.last_t if st.last_t is not None else t))
                if (dig is not None and ((r.frac or 0.0) <= 0.15 or (n.endswith("king") and r.digit_conf >= DIGIT_WIN_CONF))
                        and st.hp - allowed0 <= dig <= st.hp * 1.04 + 8) or (
                        dig is not None and r.digit_conf >= 0.5 and st.hp - min(allowed0, tight) <= dig <= st.hp * 1.04 + 8):
                    # (second clause: a dim frame can make the bar read far too low while the number barely moved: 1267 HP printed, fill read 12 %)
                    hp, frac, conf, src = dig, dig / mx, 0.6, "digits_continuity"
                elif dig is None and (r.frac or 0.0) <= 0.01 and st.hp > 0.12 * mx:
                    st.conf, st.source = round(min(st.conf, 0.3), 2), "bar_empty_ignored"     # an empty bar without a number on a healthy tower: unknown, not 9
                    continue
            if (src == "bar" and r.value is not None and r.digit_conf >= 0.45 and mx and r.value <= mx * 1.03 and len(st.bar_hist) >= 2
                    and abs(r.value / mx - max(f for _, f in st.bar_hist)) <= BAR_HIGH_TOL):
                # the bar reads off on this frame (king bars alternate 0.67 / 0.81 for one printed 3098) but the highest bar read of the last
                # BAR_HIGH_S seconds agrees with the number. A tower's bar only falls, so a transient low read is the bar's fault, a steady one
                # (the high-water mark follows it down) is damage: 20261204-213230 m91 3098 printed for 30 s, 2371 published.
                hp, frac, conf, src = float(r.value), r.value / mx, 0.75, "digits_stable"
            if n.endswith("king") and st.hp is not None and st.first_t is not None and t - st.first_t <= KING_FIRST_S:
                # the first seconds of a king bar: when the newest KING_FIRST_N reads agree on a value far from the believed one, the first read
                # was the misread: re-seed (history too, so hp_loss_rate does not count the jump)
                st.warm = [w for w in st.warm if t - w[0] <= KING_FIRST_S][-(KING_FIRST_N - 1):] + [(t, hp, frac, conf, src)]
                if len(st.warm) >= KING_FIRST_N:
                    hs = sorted(w[1] for w in st.warm)
                    med = hs[len(hs) // 2]
                    tol = KING_FIRST_TOL * (mx or max(med, 1.0))
                    if all(abs(w[1] - med) <= tol for w in st.warm) and abs(med - st.hp) > tol:
                        w = min(st.warm, key=lambda w: abs(w[1] - med))
                        st.history = []
                        self._accept(st, med, w[2], w[3], w[4] + "+first_reseeded", t)
                        st.corrections += 1
                        continue
            if st.hp is None:                     # first believed read of this tower
                self._accept(st, hp, frac, conf, src, t)
                st.first_t, st.warm = t, [(t, hp, frac, conf, src)]
                continue
            dt = max(0.0, t - (st.last_t if st.last_t is not None else t))
            scale = mx or max(st.hp, hp, 1.0)
            allowed = DROP_BASE * scale + DROP_RATE * dt
            if hp > st.hp * 1.04 + 8:             # above what the tower had: noise, or the held value was the misread
                st.pending = None
                good = src in ("digits+bar", "digits_stable") and conf >= 0.75
                if good and st.dig_bar is None and mx and st.last_t is not None:
                    # the held value is only an estimate from the bar (a number could not be read, or an empty-looking bar): a number that
                    # agrees with the bar replaces it at once (20261204-213230 m128 king: 17 held from an empty bar, 62 printed)
                    st.corrections += 1
                    self._accept(st, hp, frac, min(conf, 0.7), src + "+from_bar", t)
                    continue
                if good and st.higher and abs(hp - st.higher[-1][1]) <= 0.05 * scale + 8:
                    st.higher.append((t, hp, frac))
                elif good:
                    st.higher = [(t, hp, frac)]
                else:
                    st.higher = []
                if len(st.higher) >= RAISE_CONFIRM:
                    hs = sorted(h[1] for h in st.higher)
                    st.corrections += 1
                    self._accept(st, float(hs[len(hs) // 2]), st.higher[-1][2], min(conf, 0.7), src + "+corrected", t)
                else:
                    st.conf, st.source = round(min(st.conf, 0.3), 2), src + "+held"
                continue
            if hp >= st.hp - allowed:             # a believable fall (or no fall)
                fr = frac if (frac is None or st.frac is None) else min(frac, st.frac)
                if hp > st.hp + 2 and src in ("digits+bar", "digits_stable") and conf >= 0.75:
                    # a number a little above the held value (inside the noise band): the held value may be the misread or a bar estimate
                    # (20261206-211427 m2 enemy left held 2047 for 8 s while 2122 was printed every frame). Same rule as above: RAISE_CONFIRM
                    # consistent reads replace it, otherwise the held value stays.
                    if st.higher and abs(hp - st.higher[-1][1]) <= 0.05 * scale + 8:
                        st.higher.append((t, hp, frac))
                    else:
                        st.higher = [(t, hp, frac)]
                    if len(st.higher) >= RAISE_CONFIRM:
                        hs = sorted(h[1] for h in st.higher)
                        st.corrections += 1
                        self._accept(st, float(hs[len(hs) // 2]), st.higher[-1][2], min(conf, 0.7), src + "+corrected", t)
                        continue
                    keep = list(st.higher)
                    self._accept(st, min(hp, st.hp), fr, conf, src, t)
                    st.higher = keep
                    continue
                st.higher = []
                self._accept(st, min(hp, st.hp), fr, conf, src, t)
                continue
            st.higher = []
            # a fall faster than a tower can lose HP: believe it only when it stays low
            pend = st.pending
            if pend is not None and hp <= st.hp - 0.5 * (st.hp - pend["hp"]):
                pend["n"] += 1
                pend["worst"] = min(pend["worst"], hp)
                pend["hp_now"], pend["frac"] = hp, frac
            else:
                if pend is not None:
                    st.rejected_drops += 1
                st.pending = pend = {"hp": hp, "hp_now": hp, "frac": frac, "t0": t, "n": 1, "worst": hp, "from": st.hp}
            veto = (n.endswith("king") and src.startswith("bar") and st.last_dig is not None and t - st.last_dig[0] <= KING_DIGIT_VETO_S
                    and st.last_dig[1] > pend["hp_now"] + 0.15 * scale)
            if pend["n"] >= DROP_CONFIRM and t - pend["t0"] >= 0.2 and not veto:
                st.big_drops += 1
                self._accept(st, min(pend["hp_now"], st.hp), pend["frac"], min(conf, 0.7), src + "+fast_drop", t)
            else:
                st.conf = round(min(st.conf, 0.5), 2)
        return self.state

    def hp_loss_rate(self, name: str, window: float = RATE_WINDOW_S) -> float:
        """HP per second lost by one tower over the last `window` seconds of believed values (0.0 with too little history)."""
        st = self.state[name]
        if st.destroyed or len(st.history) < 2:
            return 0.0
        t1, h1 = st.history[-1]
        old = [h for h in st.history if t1 - h[0] <= window]
        t0, h0 = old[0]
        if t1 - t0 < 0.25:
            return 0.0
        return round(max(0.0, h0 - h1) / max(t1 - t0, 0.5 * window), 1)

    def publish(self) -> dict:
        """Dicts for latest.json: 'towers' (fractions), 'towers_abs' (HP numbers), 'towers_conf', 'towers_src', 'hp_loss_rate' (HP/s over the
        last second, believed values), 'towers_pending' (drops not yet believed: {tower: {"from", "to", "n"}}), 'towers_quality'
        (per tower counters: corrections, rejected_drops, big_drops)."""
        fr, ab, cf, sr, rate, pend, qual = {}, {}, {}, {}, {}, {}, {}
        for n in ALL:
            s = self.state[n]
            fr[n] = None if (s.frac is None or s.destroyed) else round(s.frac, 3)     # None = no bar: destroyed / king not hit
            ab[n] = None if s.hp is None else int(round(s.hp))
            cf[n] = s.conf
            sr[n] = s.source
            rate[n] = self.hp_loss_rate(n)
            if s.pending is not None:
                pend[n] = {"from": int(round(s.pending["from"])), "to": int(round(s.pending["hp_now"])), "n": s.pending["n"]}
            qual[n] = {"corrections": s.corrections, "rejected_drops": s.rejected_drops, "big_drops": s.big_drops}
        # recorder cycle 2 (improver cycle 6): the learned maximum HP per team and tower kind (tells the opponent's tower level apart)
        mxo = {g: (None if v is None else int(round(v))) for g, v in self.max_hp.items()}
        return {"towers": fr, "towers_abs": ab, "towers_conf": cf, "towers_src": sr, "hp_loss_rate": rate,
                "towers_pending": pend, "towers_quality": qual, "towers_max": mxo, "towers_hidden": self.hidden()}


# ----------------------------------------------------------------------------------------------------- who attacks what

# our tower centres in reference px (524x868 window), measured by eye on the end frames of run 20261126-172930 (m2, m6):
# the 730x1200 canvas x/y divided by 1.393 / 1.382. Approximate (a few px).
OUR_TOWER_XY = {"your_left": (172.0, 552.0), "your_right": (409.0, 552.0), "your_king": (291.0, 615.0)}
RIVER_Y = 386.0                 # reference px (tiles.py)
ATTACK_RANGE = 150.0            # a unit this close to one of our towers is "at" it, on either half


def enemy_deploy_hint(enemy_units: list[dict], tower_hp: Optional[dict] = None) -> dict[str, dict]:
    """Which enemy units are attacking (or about to attack) which of our towers.

    A unit counts for the nearest of our three towers when it has crossed the river (y > RIVER_Y) or is within
    ATTACK_RANGE of a tower. Returns {tower: {"units": [{type, x, y, d, hp}] nearest first, "n", "nearest_d",
    "tower_hp" (absolute HP when `tower_hp` = towers_abs is given)}} for all three towers (empty lists when quiet).
    `type` is None for an untyped unit. Geometry only: no unit stats, no targeting rules (a Giant really goes for the
    nearest tower, a Hog or a Balloon may cross to the other lane; that is not modelled)."""
    out = {k: {"units": [], "n": 0, "nearest_d": None, "tower_hp": (tower_hp or {}).get(k)} for k in OUR_TOWER_XY}
    for u in enemy_units or []:
        if u.get("team") not in (None, "enemy") or u.get("x") is None or u.get("y") is None:
            continue
        x, y = float(u["x"]), float(u["y"])
        best, bd = None, 1e9
        for k, (tx, ty) in OUR_TOWER_XY.items():
            d = ((x - tx) ** 2 + (y - ty) ** 2) ** 0.5
            if k == "your_king":
                d += 25.0                    # the king is the target only when no princess tower is clearly nearer
            if d < bd:
                best, bd = k, d
        if best is None or not (y > RIVER_Y or bd <= ATTACK_RANGE):
            continue
        out[best]["units"].append({"type": u.get("type"), "x": round(x, 1), "y": round(y, 1), "d": round(bd, 1), "hp": u.get("hp")})
    for k, v in out.items():
        v["units"].sort(key=lambda r: r["d"])
        v["n"] = len(v["units"])
        v["nearest_d"] = v["units"][0]["d"] if v["units"] else None
    return out
