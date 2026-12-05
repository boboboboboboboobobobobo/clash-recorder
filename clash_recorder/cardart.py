"""Name an in-game card crop from the card-art library (data/card_art/, built by tools/build_card_art.py).

Why this works (measured 2026-11-26 on real draft frames): the in-game card shows the same artwork as the library PNG but ZOOMED
about 1.27x around its centre and squeezed vertically (the 524x868 reference space is not the window's aspect), with the frame
thin and an elixir drop over the bottom. So the matcher cuts the CENTRAL part of each library card (clear of frame, drop, name and
level bars) and slides it over the crop at several scales/aspects with colour normalised cross-correlation. Real draft crops score
0.94-0.98 for the right card and under 0.75 for the best wrong one.

Pipeline: the crop is resized to a canonical width; stage 1 scores every card on grey half-size images over a coarse scale/aspect
grid; stage 2 re-scores the best candidates in colour on a finer grid. The elixir cost printed in the drop (read from the crop with
digit templates data/card_art/digits/<d>.png when present) is used only as a soft tie-breaker/filter: a card whose cost differs
from a confidently read digit is penalised, never trusted blindly.

identify() returns (name | None, score, margin); None means "don't know" (score < MIN_SCORE or margin < MIN_MARGIN).
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Optional

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
ART_DIR = ROOT / "data" / "card_art"
DIGIT_DIR = ART_DIR / "digits"

CANON_W = 100                      # query width after normalisation
MIN_SCORE = 0.80                   # best colour NCC needed to name a card
MIN_MARGIN = 0.06                  # best must beat the best other card by this much
COST_PENALTY = 0.15                # score deduction for a card whose cost differs from a confidently read drop digit
DIGIT_CONF = 0.65                  # digit template correlation needed to trust the read cost (right reads 0.7-0.99, unseen digits <= 0.5)
DIGIT_MARGIN = 0.12                # ... and its lead over the second-best digit
# the template is the central window of the 150x180 library card: (y0, y1, x0, x1) as fractions
WIN = (0.16, 0.52, 0.20, 0.80)
SCALES1 = (1.0, 1.15, 1.3, 1.45, 1.6)           # zoom of the library art relative to a card as wide as the crop
ASPECTS1 = (0.85, 0.95, 1.05)
SCALES2 = (-0.06, -0.03, 0.0, 0.03, 0.06)        # refinement offsets (relative) around the stage-1 winner
ASPECTS2 = (-0.05, 0.0, 0.05)
TOP_K = 8
GREY_SAT = 30.0                    # mean saturation below this: the card is drawn greyed out


def _flat(img: np.ndarray) -> np.ndarray:
    """BGR from a PNG that may carry alpha (transparent corners go white)."""
    if img.ndim == 3 and img.shape[2] == 4:
        a = img[:, :, 3:4].astype(np.float32) / 255.0
        return (img[:, :, :3] * a + 255.0 * (1 - a)).astype(np.uint8)
    return img if img.ndim == 3 else cv2.cvtColor(img, cv2.COLOR_GRAY2BGR)


class CardArt:
    def __init__(self, art_dir: Path = ART_DIR, min_score: float = MIN_SCORE, min_margin: float = MIN_MARGIN,
                 draftable_only: bool = True) -> None:
        self.min_score, self.min_margin = min_score, min_margin
        self.names: list = []
        self.costs: list = []
        self._tm: list = []                  # central template (BGR) per card
        mf = art_dir / "manifest.json"
        if mf.exists():
            for c in json.loads(mf.read_text(encoding="utf-8"))["cards"]:
                if not c.get("playable", True) or (draftable_only and not c.get("draftable", True)):
                    continue
                for fn in [c["file"]] + list(c.get("alt_files") or []):      # alt_files: more pictures of the same card (2026-12-04)
                    img = cv2.imread(str(art_dir / fn), cv2.IMREAD_UNCHANGED)
                    if img is None:
                        continue
                    bgr = _flat(img)
                    h, w = bgr.shape[:2]
                    y0, y1, x0, x1 = WIN
                    self._tm.append(bgr[int(h * y0):int(h * y1), int(w * x0):int(w * x1)].copy())
                    self.names.append(c["name"])
                    self.costs.append(c.get("elixir"))
        self._cache: dict = {}
        self._digits: dict = {}
        dd = art_dir / "digits"
        if dd.exists():
            for f in sorted(dd.glob("*.png")):
                g = cv2.imread(str(f), cv2.IMREAD_GRAYSCALE)
                if g is not None and f.stem.isdigit():
                    self._digits[int(f.stem)] = g.astype(np.float32)

    def __len__(self) -> int:
        return len(self.names)

    # ------------------------------------------------------------ templates
    def _scaled(self, i: int, k: float, a: float, gray: bool, half: bool) -> np.ndarray:
        key = (i, round(k, 3), round(a, 3), gray, half)
        t = self._cache.get(key)
        if t is None:
            f = 0.5 if half else 1.0
            src = self._tm[i]
            t = cv2.resize(src, None, fx=k * f, fy=k * a * f, interpolation=cv2.INTER_AREA)
            if gray:
                t = cv2.cvtColor(t, cv2.COLOR_BGR2GRAY)
            self._cache[key] = t
        return t

    @staticmethod
    def _best(q: np.ndarray, t: np.ndarray) -> float:
        if t.shape[0] >= q.shape[0] or t.shape[1] >= q.shape[1] or t.shape[0] < 4 or t.shape[1] < 4:
            return -1.0
        r = cv2.matchTemplate(q, t, cv2.TM_CCOEFF_NORMED)
        v = float(r.max())
        return v if np.isfinite(v) else -1.0

    def _canon(self, crop: np.ndarray) -> np.ndarray:
        h, w = crop.shape[:2]
        f = CANON_W / float(w)
        return cv2.resize(crop, (CANON_W, max(8, int(round(h * f)))), interpolation=cv2.INTER_AREA if f < 1 else cv2.INTER_CUBIC)

    # ------------------------------------------------------------ scoring
    def scores(self, crop_bgr: np.ndarray) -> np.ndarray:
        """Colour NCC score per library card (best over the scale/aspect grid)."""
        q = self._canon(crop_bgr)
        qg1 = cv2.cvtColor(cv2.resize(q, None, fx=0.5, fy=0.5, interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY)
        base = CANON_W / 150.0
        n = len(self.names)
        s1 = np.full(n, -1.0)
        arg1 = [None] * n
        for i in range(n):
            for s in SCALES1:
                for a in ASPECTS1:
                    v = self._best(qg1, self._scaled(i, base * s, a, True, True))
                    if v > s1[i]:
                        s1[i], arg1[i] = v, (s, a)
        out = np.full(n, -1.0)
        sat = float(cv2.cvtColor(q, cv2.COLOR_BGR2HSV)[:, :, 1][4:-int(0.2 * q.shape[0]), 4:-4].mean())
        grey = sat < GREY_SAT                # a greyed-out card (cannot afford): correlate grey on grey
        if grey:
            q = cv2.cvtColor(q, cv2.COLOR_BGR2GRAY)
        for i in np.argsort(-s1)[:TOP_K]:
            s0, a0 = arg1[i]
            best = -1.0
            for ds in SCALES2:
                for da in ASPECTS2:
                    v = self._best(q, self._scaled(i, base * s0 * (1 + ds), a0 + da, grey, False))
                    best = max(best, v)
            out[i] = best
        return out

    # ------------------------------------------------------------ elixir drop
    def read_cost(self, crop_bgr: np.ndarray) -> tuple:
        """(cost, confidence) from the magenta drop in the crop, (None, 0.0) when no drop/no template matches."""
        if not self._digits or crop_bgr is None or crop_bgr.size == 0:
            return None, 0.0
        g = digit_glyph(crop_bgr)
        if g is None:
            return None, 0.0
        best, conf, second = None, -1.0, -1.0
        for d, t in self._digits.items():
            v = float(cv2.matchTemplate(g, t, cv2.TM_CCOEFF_NORMED)[0, 0]) if g.shape == t.shape else -1.0
            if v > conf:
                best, second, conf = d, conf, v
            elif v > second:
                second = v
        if conf < DIGIT_CONF or conf - second < DIGIT_MARGIN:
            return None, round(conf, 3)
        return best, round(conf, 3)

    # ------------------------------------------------------------ public
    def rank(self, crop_bgr: np.ndarray, cost: Optional[int] = None, use_drop: bool = True) -> list:
        """[(name, score)] best first (only cards that reached the colour stage). `cost` overrides the read drop digit."""
        if not self.names or crop_bgr is None or crop_bgr.size == 0 or min(crop_bgr.shape[:2]) < 24:
            return []
        sc = self.scores(crop_bgr)
        if cost is None and use_drop:
            c, conf = self.read_cost(crop_bgr)
            cost = c if conf >= DIGIT_CONF else None
        res = []
        for i, v in enumerate(sc):
            if v < 0:
                continue
            if cost is not None and self.costs[i] is not None and int(self.costs[i]) != int(cost):
                v -= COST_PENALTY
            res.append((self.names[i], float(v)))
        res.sort(key=lambda kv: kv[1], reverse=True)
        seen: set = set()
        return [kv for kv in res if not (kv[0] in seen or seen.add(kv[0]))]      # several pictures of one card: its best only

    def identify(self, crop_bgr: np.ndarray, cost: Optional[int] = None, use_drop: bool = True) -> tuple:
        """(name or None, score, margin)."""
        r = self.rank(crop_bgr, cost, use_drop)
        if not r:
            return None, 0.0, 0.0
        top_n, top = r[0]
        margin = top - r[1][1] if len(r) > 1 else top
        if top < self.min_score or margin < self.min_margin:
            return None, round(top, 3), round(margin, 3)
        return top_n, round(top, 3), round(margin, 3)


# ---------------------------------------------------------------- elixir digit glyph
GLYPH = (16, 24)                    # width, height of a normalised digit


def _drop_mask(crop_bgr: np.ndarray) -> Optional[tuple]:
    """(bbox (x, y, w, h), filled convex-hull mask of the drop) for the largest roundish magenta blob, or None."""
    hsv = cv2.cvtColor(crop_bgr, cv2.COLOR_BGR2HSV)
    m = ((hsv[:, :, 0] >= 135) & (hsv[:, :, 0] <= 168) & (hsv[:, :, 1] >= 110) & (hsv[:, :, 2] >= 120)).astype(np.uint8)
    m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3)))
    n, lab, st, _c = cv2.connectedComponentsWithStats(m, connectivity=8)
    h, w = crop_bgr.shape[:2]
    best = None
    for k in range(1, n):
        x, y, bw, bh, a = (int(v) for v in st[k])
        if a < 0.004 * w * h or not (0.55 <= bw / max(1, bh) <= 1.3) or bw > 0.45 * w:
            continue
        if best is None or a > best[4]:
            best = (x, y, bw, bh, a, k)
    if best is None:
        return None
    ys, xs = np.nonzero(lab == best[5])
    hull = cv2.convexHull(np.stack([xs, ys], axis=1).astype(np.int32))
    fill = np.zeros((h, w), np.uint8)
    cv2.fillConvexPoly(fill, hull, 1)
    return best[:4], fill


def find_drop(crop_bgr: np.ndarray) -> Optional[tuple]:
    """Bounding box (x, y, w, h) of the magenta elixir drop in a card crop (largest roundish magenta blob), or None."""
    r = _drop_mask(crop_bgr)
    return None if r is None else r[0]


def digit_glyph(crop_bgr: np.ndarray) -> Optional[np.ndarray]:
    """The white digit inside the elixir drop as a normalised GLYPH-sized float image, or None."""
    r = _drop_mask(crop_bgr)
    if r is None:
        return None
    (x, y, bw, bh), fill = r
    hsv = cv2.cvtColor(crop_bgr, cv2.COLOR_BGR2HSV)
    inner = cv2.erode(fill, np.ones((3, 3), np.uint8))
    wmask = ((hsv[:, :, 1] < 80) & (hsv[:, :, 2] > 170) & (inner > 0)).astype(np.uint8)
    wmask[:, :max(0, x - 1)] = 0
    wmask[:, x + bw + 1:] = 0
    wmask[:max(0, y - 1)] = 0
    wmask[y + bh + 1:] = 0
    n, lab, st, _c = cv2.connectedComponentsWithStats(wmask, connectivity=8)
    keep = [k for k in range(1, n) if st[k][4] >= 0.02 * bw * bh and st[k][3] >= 0.25 * bh]
    if not keep:
        return None
    m = np.isin(lab, keep).astype(np.uint8) * 255
    ys, xs = np.nonzero(m)
    glyph = m[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
    if glyph.shape[0] < 4 or glyph.shape[1] < 2:
        return None
    return cv2.resize(glyph, GLYPH, interpolation=cv2.INTER_AREA).astype(np.float32)
