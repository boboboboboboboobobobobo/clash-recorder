"""Card identity by nearest labeled example crop (normalized correlation).

Cards you cannot afford are drawn greyed out and a sheen sweeps across them, which defeats a
single hash per card. Matching against several labeled examples per card (colored and grey
states) handles both. Unknown or ambiguous crops return None.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import cv2
import numpy as np

from . import vision as v

SIZE = (40, 50)  # width, height of the comparison image
SHIFT = 3


def _feat(slot_bgr: np.ndarray, margin: float) -> np.ndarray:
    g = cv2.cvtColor(v.inner(slot_bgr, margin), cv2.COLOR_BGR2GRAY)
    g = cv2.GaussianBlur(g, (3, 3), 0)
    return cv2.resize(g, SIZE, interpolation=cv2.INTER_AREA).astype(np.float32)


def _badge(slot_bgr: np.ndarray) -> np.ndarray:
    """The elixir-cost badge at the bottom centre. Its digit separates cards that look alike when greyed."""
    h, w = slot_bgr.shape[:2]
    c = slot_bgr[int(h * 0.66):int(h * 0.98), int(w * 0.30):int(w * 0.70)]
    g = cv2.GaussianBlur(cv2.cvtColor(c, cv2.COLOR_BGR2GRAY), (3, 3), 0)
    return cv2.resize(g, (24, 24), interpolation=cv2.INTER_AREA).astype(np.float32)


def _ncc(sample: np.ndarray, example: np.ndarray, shift: int = SHIFT) -> float:
    t = example[shift:-shift, shift:-shift]
    return float(cv2.matchTemplate(sample, t, cv2.TM_CCOEFF_NORMED).max())


@dataclass
class _Example:
    name: str
    key: str
    feat: np.ndarray
    badge: np.ndarray


class Identifier:
    # min_score 0.6 -> 0.8 (2026-12-04, tools/hand_eval_labelled.py): at 0.6 a card that has NO exemplar of its own was given another card's
    # name on 28 of 331 labelled crops (a greyed Hog Rider, Battle Ram, Electro Wizard ... named Mini P.E.K.K.A: same cost digit, art score
    # 0.61-0.77), and the art matcher was then never asked. At 0.8: 0 of 331; the crops the exemplars no longer name go to handart (0 wrong).
    def __init__(self, root: Path, margin: float, min_score: float = 0.8, min_margin: float = 0.05):
        self.margin, self.min_score, self.min_margin = margin, min_score, min_margin
        self.examples: list[_Example] = []
        if root.exists():
            for d in sorted(p for p in root.iterdir() if p.is_dir()):
                for f in sorted(d.glob("*.png")):
                    img = cv2.imread(str(f))
                    if img is not None:
                        self.examples.append(_Example(d.name, f.name, _feat(img, margin), _badge(img)))

    def add_example(self, name: str, key: str, slot_bgr: np.ndarray) -> None:
        """Add one labelled crop at run time (the recorder's self-learning); build a new FastIdentifier afterwards."""
        self.examples.append(_Example(name, key, _feat(slot_bgr, self.margin), _badge(slot_bgr)))

    def rank(self, slot_bgr: np.ndarray, top: int = 3) -> list[tuple[str, float]]:
        """Best score per card class, for diagnostics."""
        sample = _feat(slot_bgr, self.margin)
        sample_badge = _badge(slot_bgr)
        best: dict[str, float] = {}
        for ex in self.examples:
            s = min(_ncc(sample, ex.feat), _ncc(sample_badge, ex.badge, 2))
            if s > best.get(ex.name, -1.0):
                best[ex.name] = s
        return [(n, round(v, 2)) for n, v in sorted(best.items(), key=lambda kv: kv[1], reverse=True)[:top]]

    def identify(self, slot_bgr: np.ndarray, exclude_key: Optional[str] = None) -> tuple[Optional[str], float]:
        """(card name or None, best score)."""
        sample = _feat(slot_bgr, self.margin)
        sample_badge = _badge(slot_bgr)
        best: dict[str, float] = {}
        for ex in self.examples:
            if ex.key == exclude_key:
                continue
            # both the art and the cost badge must agree; a mismatch on either gives "unknown"
            s = min(_ncc(sample, ex.feat), _ncc(sample_badge, ex.badge, 2))
            if s > best.get(ex.name, -1.0):
                best[ex.name] = s
        if not best:
            return None, 0.0
        ranked = sorted(best.items(), key=lambda kv: kv[1], reverse=True)
        top_name, top = ranked[0]
        second = ranked[1][1] if len(ranked) > 1 else -1.0
        if top < self.min_score or top - second < self.min_margin:
            return None, top
        return top_name, top
