"""Name ANY card in the in-battle hand (and the 'Next' card) from the card-art library (data/card_art/), not only the ~11
cards that have exemplar crops in exemplars/.

Why a separate matcher (measured 2026-11-26 on the saved hand crops of state/unknown_cards and exemplars/): `cardart.CardArt`
searches 5 zooms x 3 aspects per card over a whole crop and costs 0.26 s a crop. In the hand the geometry is FIXED, because
`layout.rectify` hands every reader the standard 730x1200 frame: the hand slot crop is about 110x139 px, and the library art
sits in it zoomed 1.22x (aspect 1.03) around the card centre (fitted on 22 coloured crops of 10 cards: scale 1.1..1.3, the
art's central window at (11, 12) px of a 100 px wide canonical crop). So the library is rendered ONCE per card at that
geometry (three zoom variants, 1.14 / 1.22 / 1.30, to absorb the slot-to-slot spread) and a crop is compared by normalised
cross-correlation against every card and every +-6 px shift as two matrix products (the same trick as fastident.py): a few ms
for 136 cards, no per-card scale search.

Look of a hand card: coloured when affordable; GREYED OUT (grey = 0.88 * gray + 70, saturation near 0) when the elixir is
short, with a diagonal sheen that brightens one triangle of the art; the elixir drop at the bottom centre (magenta, or dark
grey when greyed). Greyed crops are therefore matched on the luminance of the art (library art converted to grey, high-passed
so that the sheen's smooth brightness step and the 0.88 contrast drop do not matter). The art window excludes the frame, the
drop, the name and level bars.

The cost printed in the drop (`read_cost`, works coloured and greyed) is a soft filter: a card whose library cost differs from
a confidently read digit is penalised (never trusted blindly), exactly like cardart.py.

`HandArt.identify(crop)` returns (name | None, score, margin, cost). None means "don't know" (score < min_score or margin <
min_margin). `NextArt` does the same for the small 'Next' card in the strip's left corner (about 0.45 of the hand card's size).
`LazyHandNamer` wraps it for the recorder: one identification per new slot picture, off the analysis thread when asked, and the
self-learning that saves confidently named in-game crops as exemplars (exemplars/<Card>/auto_<hash>.png, capped per card).
"""
from __future__ import annotations

import contextlib
import ctypes
import glob
import json
import os
import queue
import threading
import time
from pathlib import Path
from typing import Optional

import cv2
import numpy as np
from numpy.lib.stride_tricks import sliding_window_view

from . import cardart, vision

CANON_W = 100                      # width the crop is normalised to (a hand slot crop is ~110 wide)
CANON_H = 126
WIN = cardart.WIN                  # central window of the 150x180 library card: (y0, y1, x0, x1) as fractions
ZOOMS = (1.14, 1.22, 1.30)         # library art zoom relative to a card as wide as the canonical crop
ASPECT = 1.03
CENTRE = (48.5, 63.0)              # canonical (x, y) of the card centre
SHIFT = (5, 4)                     # half-resolution px (x, y): +-10 / +-8 canonical px (cards mid-slide or off by a layout error)
MIN_SCORE = 0.80
PREFILTER_K = 10                   # cards that survive the quarter-resolution prefilter
MIN_SCORE_GREY = 0.60              # greyed crops score lower (sheen, lost colour); chosen on the 64 real grey exemplars
MIN_MARGIN = 0.05
COST_PENALTY = 0.25                # round 9: was 0.12; a confidently read drop digit that contradicts the card (a 6-cost drop on "Minions") now outweighs a typical score gap
# 2026-12-04: the Mirror art is a flat blue pane in a frame; on greyed crops cut off-centre (a card sliding in) its high-passed template won
# with 0.71-0.74 and a margin of 0.16-0.24 over the real card, four times (greyed Archers x2, Mini P.E.K.K.A x2, saved as Mirror exemplars by
# the self-learning). No other card was top-1 wrongly on 297 labelled greyed crops. A greyed crop is named one of these only at this score.
GREY_STRICT = {"Mirror": 0.85}
GREY_SAT = 28.0                    # mean saturation (inside the art) below this: the card is greyed out
HP_SIGMA = 3.0                     # high-pass sigma for grey matching
GREY_GRID = (2, 2)                 # grey crops are scored per tile (the sheen spoils some tiles): mean of the best KEEP
GREY_KEEP = 2

# the 'Next' card in the standard 730x1200 frame (measured on 11 saved battle frames): x 116..168, y 1124..1188
NEXT_BOX_STD = (116, 1124, 168, 1188)
NEXT_W, NEXT_H = 52, 64
NEXT_MARGIN = 0.08
NEXT_ZOOMS = (1.10, 1.22, 1.34)
NEXT_CENTRE = (26.0, 31.0)


# 2026-12-08: the template matches are a few small float32 matrix products. numpy's OpenBLAS runs them on every core and, when the machine
# is busy (the game, the capture and the other vision threads), its worker threads spin-wait for each other: the same 49x1496 @ 1496x431
# product took 47-77 ms with 12 BLAS threads and 2.7-3.7 ms with one (measured under 100 % CPU load), so a card entering a slot cost a
# 160 ms spike on the analysis thread. `single_thread_blas()` runs the products on the calling thread only; it changes nothing else.
_BLAS_LOCK = threading.Lock()
_BLAS_USERS = 0
_BLAS_PREV = 1
_BLAS_FN: tuple = ()


def _blas_fns() -> tuple:
    global _BLAS_FN
    if not _BLAS_FN:
        fns = None
        try:
            libs = glob.glob(os.path.join(os.path.dirname(np.__file__), os.pardir, "numpy.libs", "*openblas*"))
            libs = [x for x in libs if x.lower().endswith((".dll", ".so", ".dylib")) or ".so" in x.lower()]
            if libs:
                lib = ctypes.CDLL(libs[0])
                for pre in ("scipy_openblas_", "openblas_"):
                    g, st = getattr(lib, pre + "get_num_threads64_", None), getattr(lib, pre + "set_num_threads64_", None)
                    if g is None or st is None:
                        g, st = getattr(lib, pre + "get_num_threads", None), getattr(lib, pre + "set_num_threads", None)
                    if g is not None and st is not None:
                        fns = (g, st)
                        break
        except Exception:
            fns = None
        _BLAS_FN = fns or (None, None)
    return _BLAS_FN


@contextlib.contextmanager
def single_thread_blas():
    """BLAS on one thread for the duration (re-entrant, safe across our threads; a no-op when the BLAS library cannot be found)."""
    global _BLAS_USERS, _BLAS_PREV
    get, st = _blas_fns()
    if get is None:
        yield
        return
    with _BLAS_LOCK:
        if _BLAS_USERS == 0:
            try:
                _BLAS_PREV = max(1, int(get()))
                st(1)
            except Exception:
                pass
        _BLAS_USERS += 1
    try:
        yield
    finally:
        with _BLAS_LOCK:
            _BLAS_USERS -= 1
            if _BLAS_USERS == 0:
                try:
                    st(_BLAS_PREV)
                except Exception:
                    pass


def _flat(img: np.ndarray) -> np.ndarray:
    return cardart._flat(img)


def _unit_rows(a: np.ndarray) -> np.ndarray:
    a = a - a.mean(axis=1, keepdims=True)
    n = np.sqrt((a * a).sum(axis=1, keepdims=True))
    return a / np.maximum(n, 1e-6)


def _highpass(g: np.ndarray, sigma: float = HP_SIGMA) -> np.ndarray:
    g = g.astype(np.float32)
    return g - cv2.GaussianBlur(g, (0, 0), sigma)


def _tiles(g: np.ndarray, grid: tuple = None) -> np.ndarray:
    """(tiles, dims) of a grey patch cut into a grid (rows x cols) of equal tiles, edge remainder dropped."""
    gy, gx = grid or GREY_GRID
    h, w = g.shape[:2]
    th, tw = h // gy, w // gx
    return np.stack([g[i * th:(i + 1) * th, j * tw:(j + 1) * tw].ravel() for i in range(gy) for j in range(gx)])


def art_saturation(crop_bgr: np.ndarray) -> float:
    """Mean saturation of the art area of a hand crop (the greyed-out look has ~0, coloured art 60 to 150)."""
    h, w = crop_bgr.shape[:2]
    a = crop_bgr[int(h * 0.12):int(h * 0.60), int(w * 0.14):int(w * 0.86)]
    return float(cv2.cvtColor(a, cv2.COLOR_BGR2HSV)[:, :, 1].mean())


def _load_library(art_dir: Path, draftable_only: bool = False) -> tuple[list, list, list]:
    names, costs, imgs = [], [], []
    mf = art_dir / "manifest.json"
    if not mf.exists():
        return names, costs, imgs
    for c in json.loads(mf.read_text(encoding="utf-8"))["cards"]:
        if not c.get("playable", True) or (draftable_only and not c.get("draftable", True)):
            continue
        # "alt_files" (2026-12-04): more pictures of the same card (the game's current art when the library file shows an older one);
        # each is one more template under the same name, `rank` keeps the best per name
        for fn in [c["file"]] + list(c.get("alt_files") or []):
            img = cv2.imread(str(art_dir / fn), cv2.IMREAD_UNCHANGED)
            if img is None:
                continue
            names.append(c["name"])
            costs.append(c.get("elixir"))
            b = _flat(img)
            imgs.append(b if b.shape[:2] == (180, 150) else cv2.resize(b, (150, 180), interpolation=cv2.INTER_AREA))
    return names, costs, imgs


class _Bank:
    """Library templates rendered at one crop geometry, one matrix per zoom variant, for colour and for grey matching."""

    def __init__(self, imgs: list, w: int, h: int, zooms: tuple, centre: tuple, shift: tuple, div: int = 2) -> None:
        self.w, self.h, self.shift, self.div = w, h, shift, div
        self.zooms = zooms
        self.half = (w // div, h // div)
        self.col: list = []                  # per zoom: (dims, n_cards) float32 matrix, unit columns (colour)
        self.grey: list = []                 # per zoom: same for the high-passed grey
        self.pos: list = []                  # per zoom: (x0, y0, tw, th) of the template in half-res query px
        y0f, y1f, x0f, x1f = WIN
        for k in zooms:
            cols, greys = [], []
            tw = th = 0
            for bgr in imgs:
                lh, lw = bgr.shape[:2]
                src = bgr[int(lh * y0f):int(lh * y1f), int(lw * x0f):int(lw * x1f)]
                fx = (w / 150.0) * k
                fy = fx * ASPECT
                t = cv2.resize(src, None, fx=fx / div, fy=fy / div, interpolation=cv2.INTER_AREA)
                tw, th = t.shape[1], t.shape[0]
                cols.append(t.astype(np.float32).ravel())
                g = _highpass(cv2.cvtColor(t, cv2.COLOR_BGR2GRAY))
                greys.append(_tiles(g))
            self.col.append(_unit_rows(np.stack(cols)).T.copy())
            gt = np.stack(greys)                          # (cards, tiles, dt)
            self.grey.append(np.stack([_unit_rows(gt[:, j, :]).T for j in range(gt.shape[1])]).copy())  # (tiles, dt, cards)
            # template top-left: card centre minus the window offset from the library card's centre
            ox = (x0f * 150.0 - 75.0) * (w / 150.0) * k
            oy = (y0f * 180.0 - 90.0) * (w / 150.0) * k * ASPECT
            self.pos.append((int(round((centre[0] + ox) / div)), int(round((centre[1] + oy) / div)), tw, th))

    def _patches(self, plane: np.ndarray, z: int) -> np.ndarray:
        x0, y0, tw, th = self.pos[z]
        sx, sy = self.shift
        H, W = plane.shape[:2]
        xa, ya = max(0, x0 - sx), max(0, y0 - sy)
        xb, yb = min(W, x0 + sx + tw), min(H, y0 + sy + th)
        sub = plane[ya:yb, xa:xb]
        if sub.shape[0] < th or sub.shape[1] < tw:
            return np.zeros((0, 0), np.float32)
        win = sliding_window_view(sub, (th, tw) + ((3,) if plane.ndim == 3 else ()))
        return win.reshape(-1, th * tw * (3 if plane.ndim == 3 else 1))

    def scores(self, q_half_bgr: np.ndarray, grey: bool, only: Optional[np.ndarray] = None) -> np.ndarray:
        """Best NCC per library card over zoom variants and shifts (`only`: card indices to score, the result is then
        aligned with them)."""
        if grey:
            plane = _highpass(cv2.cvtColor(q_half_bgr, cv2.COLOR_BGR2GRAY))
            mats = self.grey
        else:
            plane = q_half_bgr.astype(np.float32)
            mats = self.col
        if only is not None:
            mats = [m[..., only] for m in mats]
        best = None
        for z in range(len(self.zooms)):
            p = self._patches(plane, z)
            if p.size == 0:
                continue
            if grey:
                x0, y0, tw, th = self.pos[z]
                gy, gx = GREY_GRID
                n = p.shape[0]
                pp = p.reshape(n, th, tw)
                t_h, t_w = th // gy, tw // gx
                per = []                                   # per tile: (shifts, cards)
                for i in range(gy):
                    for j in range(gx):
                        tile = pp[:, i * t_h:(i + 1) * t_h, j * t_w:(j + 1) * t_w].reshape(n, -1).astype(np.float32)
                        per.append(_unit_rows(tile) @ mats[z][i * gx + j])
                per = np.sort(np.stack(per), axis=0)        # (tiles, shifts, cards) ascending
                s = per[-GREY_KEEP:].mean(axis=0).max(axis=0)
            else:
                s = (_unit_rows(p.astype(np.float32)) @ mats[z]).max(axis=0)
            best = s if best is None else np.maximum(best, s)
        return best if best is not None else np.full(mats[0].shape[-1], -1.0, np.float32)


class HandArt:
    """Hand-card namer from the art library. Thread-safe for concurrent `identify` calls (read-only after init)."""

    def __init__(self, art_dir: Path = cardart.ART_DIR, min_score: float = MIN_SCORE, min_margin: float = MIN_MARGIN,
                 draftable_only: bool = False, min_score_grey: float = MIN_SCORE_GREY, prefilter: bool = True) -> None:
        self.min_score, self.min_margin, self.min_score_grey = min_score, min_margin, min_score_grey
        self.names, self.costs, imgs = _load_library(art_dir, draftable_only)
        self.cardart = cardart.CardArt(art_dir, draftable_only=draftable_only)   # digit templates (read_cost) only
        if imgs:
            self.bank = _Bank(imgs, CANON_W, CANON_H, ZOOMS, CENTRE, SHIFT)
            self.next_bank = _Bank(imgs, NEXT_W, NEXT_H, NEXT_ZOOMS, NEXT_CENTRE, (2, 2))
            self.coarse = _Bank(imgs, CANON_W, CANON_H, (1.22,), CENTRE, (3, 2), div=4) if prefilter else None
        else:
            self.bank = self.next_bank = self.coarse = None
        self.cost_arr = np.array([-1 if c is None else int(c) for c in self.costs])
        self.warm()

    def warm(self) -> None:
        """Run each matching path once on synthetic crops (coloured, greyed, 'Next') so the first real card entering a slot does not pay the
        one-off costs (BLAS and OpenCV buffers, first-call allocation) inside the play loop. Templates themselves are built in __init__."""
        if self.bank is None:
            return
        try:
            rng = np.random.default_rng(0)
            col = rng.integers(0, 255, (139, 110, 3), dtype=np.uint8)
            for crop in (col, cv2.cvtColor(cv2.cvtColor(col, cv2.COLOR_BGR2GRAY), cv2.COLOR_GRAY2BGR)):
                self.rank(crop, cost=3)
                self.read_cost(crop)
            self.rank(col[:64, :52], cost=None, nxt=True)
        except Exception:
            pass

    def __len__(self) -> int:
        return len(self.names)

    def cost_of(self, name: str) -> Optional[int]:
        """Library elixir cost of a card (None when unknown or a variable-cost card)."""
        try:
            return self.costs[self.names.index(name)]
        except ValueError:
            return None

    # ------------------------------------------------------------ cost
    def read_cost(self, crop_bgr: np.ndarray) -> tuple:
        """(cost, confidence): the digit in the elixir drop, coloured or greyed. (None, conf) when not readable."""
        c, conf = self.cardart.read_cost(crop_bgr)
        if c is not None:
            return c, conf
        return read_grey_cost(crop_bgr, self.cardart._digits)

    # ------------------------------------------------------------ matching
    def _prep(self, crop_bgr: np.ndarray, w: int, h: int) -> tuple:
        """(half-resolution, quarter-resolution) copies of the crop normalised to w x h."""
        c = cv2.resize(crop_bgr, (w, h), interpolation=cv2.INTER_AREA if crop_bgr.shape[1] >= w else cv2.INTER_CUBIC)
        half = cv2.resize(c, (w // 2, h // 2), interpolation=cv2.INTER_AREA)
        return half, cv2.resize(half, (w // 4, h // 4), interpolation=cv2.INTER_AREA)

    def indices(self, names) -> Optional[np.ndarray]:
        """Library indices of `names` (None when none of them is in the library)."""
        idx = [i for i, n in enumerate(self.names) if n in set(names or ())]
        return np.array(idx, dtype=np.intp) if idx else None

    def rank(self, crop_bgr: np.ndarray, cost: Optional[int] = None, nxt: bool = False, only: Optional[np.ndarray] = None) -> list:
        with single_thread_blas():
            return self._rank(crop_bgr, cost, nxt, only)

    def _rank(self, crop_bgr: np.ndarray, cost: Optional[int], nxt: bool, only: Optional[np.ndarray]) -> list:
        """[(name, score)] best first. `cost` overrides the digit read from the drop (None: read it; not done for 'next'). `only`: library
        indices to score (perception round 2026-11-27: a drafted deck; every other card scores -1)."""
        if self.bank is None or crop_bgr is None or crop_bgr.size == 0 or min(crop_bgr.shape[:2]) < 20:
            return []
        bank = self.next_bank if nxt else self.bank
        w, h = (NEXT_W, NEXT_H) if nxt else (CANON_W, CANON_H)
        grey = art_saturation(crop_bgr) < GREY_SAT
        half, quarter = self._prep(crop_bgr, w, h)
        if only is not None:
            s = np.full(len(self.names), -1.0)
            s[only] = bank.scores(half, grey, only)
        elif nxt or self.coarse is None:
            s = bank.scores(half, grey).astype(np.float64)
        else:
            # coarse prefilter: every card at one zoom on the quarter-resolution crop, then the full match on the best few
            keep = np.argsort(-self.coarse.scores(quarter, grey))[:PREFILTER_K]
            s = np.full(len(self.names), -1.0)
            s[keep] = bank.scores(half, grey, keep)
        if cost is None and not nxt:
            c, conf = self.read_cost(crop_bgr)
            cost = c if conf >= cardart.DIGIT_CONF else None
        if cost is not None:
            known = self.cost_arr >= 0
            s = np.where(known & (self.cost_arr != int(cost)), s - COST_PENALTY, s)
        out, seen = [], set()
        for i in np.argsort(-s):
            if self.names[i] not in seen:               # a card with several pictures (alt_files) counts once, at its best
                seen.add(self.names[i])
                out.append((self.names[i], float(s[i])))
                if len(out) == 6:
                    break
        return out

    def identify_next(self, frame_bgr: np.ndarray) -> tuple:
        """(name | None, score, margin, cost) of the 'Next' card in a game-window frame (rectified to the standard layout)."""
        return self.identify_next_crop(next_crop(frame_bgr))

    def identify_next_crop(self, c: np.ndarray) -> tuple:
        """Same as identify_next for an already cut-out 'Next' crop."""
        if not has_next_card(c):
            return None, 0.0, 0.0, None
        big = cv2.resize(c, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)
        cc, conf = self.cardart.read_cost(big)
        cost = cc if conf >= cardart.DIGIT_CONF else None
        r = self.rank(c, cost, nxt=True)
        if not r:
            return None, 0.0, 0.0, cost
        top, margin = r[0][1], r[0][1] - r[1][1]
        if top < self.min_score or margin < NEXT_MARGIN:
            return None, round(top, 3), round(margin, 3), cost
        return r[0][0], round(top, 3), round(margin, 3), cost

    def identify(self, crop_bgr: np.ndarray, cost: Optional[int] = None, nxt: bool = False, only: Optional[np.ndarray] = None) -> tuple:
        """(name or None, score, margin, cost read from the drop or None)."""
        c = cost
        if c is None and not nxt and crop_bgr is not None and crop_bgr.size:
            cc, conf = self.read_cost(crop_bgr)
            c = cc if conf >= cardart.DIGIT_CONF else None
        r = self.rank(crop_bgr, c, nxt, only)
        if only is not None:
            r = [x for x in r if x[1] > -1.0] + [("", -1.0)]
        if not r:
            return None, 0.0, 0.0, c
        top = r[0][1]
        margin = top - r[1][1] if len(r) > 1 else top
        grey = art_saturation(crop_bgr) < GREY_SAT
        floor = max(self.min_score_grey, GREY_STRICT.get(r[0][0], 0.0)) if grey else self.min_score
        if top < floor or margin < self.min_margin:
            return None, round(top, 3), round(margin, 3), c
        return r[0][0], round(top, 3), round(margin, 3), c


# ---------------------------------------------------------------- cost of a greyed card
def read_grey_cost(crop_bgr: np.ndarray, digits: dict) -> tuple:
    """Digit in the dark drop of a greyed-out card: the bright glyph inside the bottom-centre badge, matched to the
    cardart digit templates. (None, conf) when no glyph or no confident match."""
    if not digits or crop_bgr is None or crop_bgr.size == 0:
        return None, 0.0
    h, w = crop_bgr.shape[:2]
    y0, y1, x0, x1 = int(h * 0.66), int(h * 0.99), int(w * 0.28), int(w * 0.72)
    reg = cv2.cvtColor(crop_bgr[y0:y1, x0:x1], cv2.COLOR_BGR2GRAY)
    if reg.shape[0] < 8 or reg.shape[1] < 8:
        return None, 0.0
    reg = cv2.resize(reg, (reg.shape[1] * 3, reg.shape[0] * 3), interpolation=cv2.INTER_CUBIC)
    # the drop is the dark disc; the digit its bright pixels
    _t, m = cv2.threshold(reg, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    n, lab, st, _c = cv2.connectedComponentsWithStats(m, connectivity=8)
    RH, RW = reg.shape
    cands = []
    for k in range(1, n):
        x, y, bw, bh, a = (int(v) for v in st[k])
        if bh < 0.25 * RH or bh > 0.8 * RH or bw > 0.6 * RW or a < 30:
            continue
        if abs((x + bw / 2) - RW / 2) > 0.3 * RW:
            continue
        cands.append((a, x, y, bw, bh, k))
    if not cands:
        return None, 0.0
    best, conf, second = None, -1.0, -1.0
    for a, x, y, bw, bh, k in cands[:3]:
        glyph = (lab[y:y + bh, x:x + bw] == k).astype(np.uint8) * 255
        g = cv2.resize(glyph, cardart.GLYPH, interpolation=cv2.INTER_AREA).astype(np.float32)
        for d, t in digits.items():
            v = float(cv2.matchTemplate(g, t, cv2.TM_CCOEFF_NORMED)[0, 0]) if g.shape == t.shape else -1.0
            if v > conf:
                best, second, conf = d, conf, v
            elif v > second:
                second = v
    if conf < cardart.DIGIT_CONF or conf - second < cardart.DIGIT_MARGIN:
        return None, round(conf, 3)
    return best, round(conf, 3)


# ---------------------------------------------------------------- the 'Next' card
def has_next_card(crop_bgr: np.ndarray) -> bool:
    """True when the 'Next' crop shows a card: the magenta elixir drop sits at its bottom centre (no card, a menu, a popup or the
    pre-battle countdown show none, and the art matcher would otherwise name any picture)."""
    if crop_bgr is None or crop_bgr.size == 0:
        return False
    d = cardart.find_drop(crop_bgr)
    if d is None:
        return False
    h, w = crop_bgr.shape[:2]
    x, y, bw, bh = d
    return 0.3 * w <= x + bw / 2 <= 0.7 * w and y + bh / 2 >= 0.55 * h


def next_crop(img: np.ndarray) -> np.ndarray:
    """The 'Next' card (bottom-left of the hand strip) cut from a (rectified) game-window frame of any size."""
    h, w = img.shape[:2]
    x0, y0, x1, y1 = NEXT_BOX_STD
    sx, sy = w / 730.0, h / 1200.0
    return img[max(0, int(y0 * sy)):int(y1 * sy), max(0, int(x0 * sx)):int(x1 * sx)]


# ---------------------------------------------------------------- lazy, cached, self-learning wrapper for the recorder
PRIOR_KEEP_SCORE, PRIOR_KEEP_MARGIN = 0.88, 0.15   # a name outside the battle's prior (draft) survives only this clear a win
LEARN_SCORE = 0.90                 # coloured crop: art score needed to be saved as an exemplar ...
LEARN_SCORE_GREY = 0.70            # ... greyed crop (scores run lower; 0 wrong at 0.6 on the 64 real grey exemplars)
LEARN_MARGIN = 0.15
LEARN_CAP = 12                     # auto_*.png per card
LEARN_MIN_HAMMING = 6              # a new auto exemplar must differ from the saved ones by this many dhash bits


def _thumb(crop: np.ndarray) -> np.ndarray:
    """Same 20x25 grey thumbnail as analyze.SlotCache uses on the inner part of a slot."""
    return cv2.resize(cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY), (20, 25), interpolation=cv2.INTER_AREA)


RETRY_FIRST_S = 0.4                # a settled slot picture that stayed unnamed is matched again after this long (it may have been caught mid-slide) ...
RETRY_MAX_S = 2.0                  # ... then 0.8 s, 1.6 s, 2 s apart, for as long as the card stays unnamed (rate limit: a card that is not in the library
                                   # costs one few-ms match every 2 s, nothing more)


class _Res:
    __slots__ = ("thumb", "name", "cost", "score", "done", "t_done", "tries")

    def __init__(self, thumb: np.ndarray, tries: int = 0) -> None:
        self.thumb, self.name, self.cost, self.score, self.done = thumb, None, None, 0.0, False
        self.t_done, self.tries = 0.0, tries


class HandNamer:
    """What `analyze_window_image` asks when the exemplar path could not name a hand slot (or for the cost / the 'Next' card).

    * One identification per NEW slot picture: the result is kept per slot together with the 20x25 thumbnail it came from and
      reused while the slot still looks the same (mean grey difference <= `max_diff`, the SlotCache rule).
    * `threaded`: the match runs on a daemon worker (latest job per slot wins); the caller gets (None, None) until the result is
      in, which the recorder's name votes and StickyNames already tolerate. Without it (tests) the match runs inline.
    * Self-learning: a confidently named crop (score >= LEARN_SCORE, margin >= LEARN_MARGIN, printed cost agreeing with the
      library cost when readable) is saved as <learn_dir>/<Card>/auto_<dhash>.png (at most LEARN_CAP per card, each at least
      LEARN_MIN_HAMMING dhash bits away from the saved ones); `drain_learned()` hands the new crops to the recorder, which adds
      them to the live Identifier so the fast exemplar path learns the in-game look.
    """

    def __init__(self, art: HandArt, n_slots: int = 4, threaded: bool = True, learn_dir: Optional[Path] = None,
                 max_diff: float = 3.0, log_path: Optional[Path] = None) -> None:
        self.art, self.threaded, self.max_diff = art, threaded, max_diff
        self.learn_dir, self.log_path = learn_dir, log_path
        self.res: list = [None] * n_slots
        self.next_res: Optional[_Res] = None
        self.stats = {"jobs": 0, "ms": 0.0, "learned": 0}
        self._jobs: dict = {}
        self._cv = threading.Condition()
        self._thread: Optional[threading.Thread] = None
        self._stop = False
        self._learned: queue.SimpleQueue = queue.SimpleQueue()
        self._auto_hashes: dict = {}
        self.clock = time.monotonic
        self.prior: Optional[set] = None          # perception round 2026-11-27: names the hand can hold (a drafted deck), see set_prior
        self._prior_idx: Optional[np.ndarray] = None

    def set_prior(self, names) -> None:
        """Cards this battle's hand can plausibly hold (draftctx.hand_prior), or None. A library name outside it is kept only when it wins
        clearly (PRIOR_KEEP_SCORE / PRIOR_KEEP_MARGIN: the draft reader can misread a pick); otherwise the best card of the prior is taken if it
        passes the normal floor. Names outside the prior are never learned as exemplars."""
        self.prior = set(names) if names else None
        self._prior_idx = self.art.indices(self.prior) if self.prior else None
        self.res = [None] * len(self.res)

    # ------------------------------------------------------------ requests
    def reset(self) -> None:
        with self._cv:
            self._jobs.clear()
        self.res = [None] * len(self.res)
        self.next_res = None

    def _same(self, r: Optional[_Res], thumb: np.ndarray) -> bool:
        return r is not None and r.thumb.shape == thumb.shape and float(cv2.absdiff(thumb, r.thumb).mean()) <= self.max_diff

    def _submit(self, key, res: _Res, crop: np.ndarray, kind: str) -> None:
        if not self.threaded:
            self._run(kind, res, crop)
            return
        with self._cv:
            self._jobs[key] = (kind, res, crop.copy())
            if self._thread is None:
                self._thread = threading.Thread(target=self._loop, name="clash-handart", daemon=True)
                self._thread.start()
            self._cv.notify()

    def name_for(self, i: int, crop: np.ndarray, thumb: Optional[np.ndarray] = None) -> tuple:
        """(name | None, cost | None) for hand slot i whose full crop is `crop`; (None, None) while the match is pending."""
        thumb = _thumb(crop) if thumb is None else thumb
        r = self.res[i]
        if self._same(r, thumb):
            if r.done and r.name is None and self.clock() - r.t_done >= min(RETRY_MAX_S, RETRY_FIRST_S * (2 ** min(r.tries, 3))):
                # an unnamed answer for a picture that has been steady since is retried (rate limited, backing off): the first match may have
                # seen a half-slid card, or the card's art was greyed; "unchanged picture" must not keep a None for the rest of the match
                r = self.res[i] = _Res(thumb.copy(), r.tries + 1)
                self.stats["retries"] = self.stats.get("retries", 0) + 1
                self._submit(("s", i), r, crop, "slot")
            return r.name, r.cost
        r = self.res[i] = _Res(thumb.copy())
        self._submit(("s", i), r, crop, "slot")
        return r.name, r.cost

    def clear_slot(self, i: int) -> None:
        self.res[i] = None

    def next_for(self, frame_bgr: np.ndarray) -> tuple:
        """(name | None, cost | None) of the 'Next' card in the frame; reused while the small picture is unchanged."""
        c = next_crop(frame_bgr)
        if c.size == 0:
            return None, None
        thumb = _thumb(c)
        r = self.next_res
        if self._same(r, thumb):
            return r.name, r.cost
        r = self.next_res = _Res(thumb.copy())
        self._submit(("n", 0), r, c, "next")
        return r.name, r.cost

    # ------------------------------------------------------------ worker
    def _loop(self) -> None:
        while True:
            with self._cv:
                while not self._jobs and not self._stop:
                    self._cv.wait(0.5)
                if self._stop:
                    return
                key = next(iter(self._jobs))
                kind, res, crop = self._jobs.pop(key)
            try:
                self._run(kind, res, crop)
            except Exception:                       # a bad crop must not kill the worker; the slot stays unnamed (and is retried later)
                res.t_done = self.clock()
                res.done = True

    def close(self) -> None:
        with self._cv:
            self._stop = True
            self._cv.notify_all()

    def _run(self, kind: str, res: _Res, crop: np.ndarray) -> None:
        t = time.perf_counter()
        if kind == "next":
            name, score, margin, cost = self.art.identify_next_crop(crop)
        else:
            name, score, margin, cost = self.art.identify(crop)
            if self.prior and self._prior_idx is not None and name not in self.prior:
                if not (name is not None and score >= PRIOR_KEEP_SCORE and margin >= PRIOR_KEEP_MARGIN):
                    n2, s2, m2, c2 = self.art.identify(crop, cost, only=self._prior_idx)
                    name, score, margin = n2, s2, m2
                    self.stats["prior_swaps"] = self.stats.get("prior_swaps", 0) + 1
        if name is not None and cost is None:
            cost = self.art.cost_of(name)
        res.name, res.cost, res.score = name, cost, score
        res.t_done = self.clock()
        res.done = True
        self.stats["jobs"] += 1
        self.stats["ms"] += (time.perf_counter() - t) * 1000.0
        if kind == "slot" and name is not None and self.learn_dir is not None and (self.prior is None or name in self.prior):
            self._learn(name, score, margin, crop)

    # ------------------------------------------------------------ self-learning
    def _learn(self, name: str, score: float, margin: float, crop: np.ndarray) -> bool:
        grey = art_saturation(crop) < GREY_SAT
        if score < (LEARN_SCORE_GREY if grey else LEARN_SCORE) or margin < LEARN_MARGIN:
            return False
        lib = self.art.cost_of(name)
        read = self.art.read_cost(crop)
        if read[0] is not None and lib is not None and read[0] != lib:
            return False                            # the drop disagrees with the library: not confident
        if not (100 <= crop.shape[0] <= 170 and crop.shape[1] >= 80):
            return False                            # not a standard-layout slot crop
        safe = "".join(ch for ch in name if ch not in '<>:"/|?*\\').strip()
        d = self.learn_dir / safe
        if safe not in self._auto_hashes:
            hs = []
            for f in (sorted(d.glob("auto_*.png")) if d.exists() else []):
                try:
                    hs.append(int(f.stem.split("_", 1)[1], 16))
                except ValueError:
                    pass
            self._auto_hashes[safe] = hs
        hs = self._auto_hashes[safe]
        if len(hs) >= LEARN_CAP:
            return False
        h = vision.dhash(vision.inner(crop, 0.12))
        if any(vision.hamming(h, o) < LEARN_MIN_HAMMING for o in hs):
            return False
        d.mkdir(parents=True, exist_ok=True)
        key = f"auto_{vision.hash_hex(h)}.png"
        cv2.imwrite(str(d / key), crop)
        hs.append(h)
        self.stats["learned"] += 1
        self._learned.put((name, key, crop.copy()))
        if self.log_path is not None:
            try:
                with self.log_path.open("a", encoding="utf-8") as f:
                    f.write(json.dumps({"card": name, "file": f"{safe}/{key}", "score": score, "margin": margin,
                                        "cost_read": read[0], "grey": grey}) + "\n")
            except OSError:
                pass
        return True

    def drain_learned(self) -> list:
        """[(card, file name, crop)] saved since the last call (the recorder adds them to its Identifier)."""
        out = []
        while True:
            try:
                out.append(self._learned.get_nowait())
            except queue.Empty:
                return out


_SHARED: dict = {}


def shared_hand_art(art_dir: Path = cardart.ART_DIR) -> HandArt:
    """One HandArt per process and library folder (building it costs about 1.2 s)."""
    key = str(art_dir)
    if key not in _SHARED:
        _SHARED[key] = HandArt(art_dir)
    return _SHARED[key]
