"""Batch version of `Identifier.identify`: all template matches of one slot as two matrix products.

`Identifier.identify` runs two `cv2.matchTemplate(TM_CCOEFF_NORMED)` calls per labeled example (about 240 calls
for 119 examples, roughly 6 ms per slot). The same score is a normalised dot product between each shifted window
of the sample and the zero-mean unit-norm template, so the examples are stacked once at start-up and each slot costs
two small matrix multiplications. Scores equal the OpenCV ones to float32 rounding (about 1e-6); the decision rule
(best score per card name, minimum score, minimum margin to the runner-up) is copied unchanged from identify.py.
tests/test_fastident.py checks it against the original on every saved slot crop.
"""
from __future__ import annotations

from typing import Optional

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view

from . import identify as ident


def _unit_rows(a: np.ndarray) -> np.ndarray:
    a = a - a.mean(axis=1, keepdims=True)
    n = np.sqrt((a * a).sum(axis=1, keepdims=True))
    return a / np.maximum(n, 1e-6)


def _shifted(sample: np.ndarray, shift: int) -> np.ndarray:
    """Every placement of the (h-2s, w-2s) template window on `sample`, one flattened row each, normalised."""
    h, w = sample.shape
    win = sliding_window_view(sample, (h - 2 * shift, w - 2 * shift))
    return _unit_rows(win.reshape(-1, (h - 2 * shift) * (w - 2 * shift)).astype(np.float32))


class FastIdentifier:
    def __init__(self, base: "ident.Identifier") -> None:
        self.base = base
        self.margin, self.min_score, self.min_margin = base.margin, base.min_score, base.min_margin
        # examples grouped by card class so one `reduceat` gives the best score per class
        order: dict[str, int] = {}
        for e in base.examples:
            order.setdefault(e.name, len(order))
        ex = sorted(base.examples, key=lambda e: order[e.name])
        self.names = [e.name for e in ex]
        self.keys = [e.key for e in ex]
        s = ident.SHIFT
        self.art_t = _unit_rows(np.stack([e.feat[s:-s, s:-s].ravel() for e in ex]).astype(np.float32)).T.copy() if ex else None
        self.badge_t = _unit_rows(np.stack([e.badge[2:-2, 2:-2].ravel() for e in ex]).astype(np.float32)).T.copy() if ex else None
        self.class_names = list(order)
        self.starts = np.array([self.names.index(n) for n in self.class_names], dtype=np.intp)
        self.key_arr = np.array(self.keys)
        self.allowed: Optional[set] = None       # perception round 2026-11-27: card classes this battle's hand can hold (None = all)

    @property
    def examples(self):
        return self.base.examples

    def scores(self, slot_bgr: np.ndarray, exclude_key: Optional[str] = None) -> np.ndarray:
        """Best min(art, badge) score per card class, -1 for a class with no example."""
        from .handart import single_thread_blas        # multi-threaded BLAS spin-waits on a busy machine: 47 ms vs 3 ms (handart.py)
        with single_thread_blas():
            art = (_shifted(ident._feat(slot_bgr, self.margin), ident.SHIFT) @ self.art_t).max(axis=0)
            bad = (_shifted(ident._badge(slot_bgr), 2) @ self.badge_t).max(axis=0)
        s = np.minimum(art, bad)
        if exclude_key is not None:
            s = np.where(self.key_arr == exclude_key, -np.inf, s)
        return np.maximum.reduceat(s, self.starts)

    def identify(self, slot_bgr: np.ndarray, exclude_key: Optional[str] = None) -> tuple[Optional[str], float]:
        if not self.names:
            return None, 0.0
        best = self.scores(slot_bgr, exclude_key)
        best = np.where(np.isfinite(best), best, -1.0)       # a class whose only examples were excluded
        if self.allowed:
            # a drafted deck: exemplars of other cards (the ladder deck, picks learned in earlier drafts: 'Hog Rider' in 120013_m1,
            # 'Skeleton Army' / 'Goblin Barrel' in 203539_m1) cannot name a slot; the art matcher still sees every card
            best = np.where(np.array([c in self.allowed for c in self.class_names]), best, -1.0)
        if best.max() <= -1.0:
            return None, 0.0
        order = np.argsort(-best, kind="stable")
        top = float(best[order[0]])
        second = float(best[order[1]]) if len(order) > 1 and best[order[1]] > -1.0 else -1.0
        if top < self.min_score or top - second < self.min_margin:
            return None, top
        return self.class_names[int(order[0])], top

    def rank(self, slot_bgr: np.ndarray, top: int = 3) -> list[tuple[str, float]]:
        return self.base.rank(slot_bgr, top)
