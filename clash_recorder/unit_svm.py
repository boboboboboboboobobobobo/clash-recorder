"""Enemy-unit classifier trained on REAL labelled crops (rework 2026-11-27).

The older model (unit_types.UnitModel) compares a crop with ~350 hand-labelled crops and card-art signatures and is right on 42-48 % of real crops
(notes/unit_recognition.md). This one is a plain supervised classifier: HOG + a spatial HSV histogram of the WIDE crop (100 x 83 reference px
around the level badge, the whole unit), a multinomial logistic regression (numpy + OpenCV only, no extra packages), trained by tools/train_unit_svm.py on the by-eye labels in
data/audit/unit_labels_*.json. `UnitSVM.predict(crop)` returns (label, p, top3) with p the softmax probability;
`decide_scores` is the rule that turns a track's crops into a name, 'not a unit' or no answer (the live path: track_typing.apply_svm).

Files: data/unit_svm/weights.npz (W, b), data/unit_svm/meta.json (classes, feature mean / std, validation report)."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Iterable, Optional

import cv2
import numpy as np

W, H = 96, 80                     # canonical crop size (w, h)
FEATURE_VERSION = "v3"            # bump when features() changes (tools cache features under this name; meta.json "features" must match)
# Decision rule (2026-12-03; the figures were measured on the model of 2026-11-27, on runs it never saw, with six groups of classes left
# out of training as "unknown cards"; the end-to-end numbers of the current model are in notes/improvement_log.md):
# * one crop: the name needs p >= MIN_P_ONE. An unknown card (its class left out of training) got a wrong name on 42 % of single crops at
#   0.6 and on 26 % at 0.8, for 4 points fewer right names on known cards.
# * two or more crops inside SPAN_S: the vote (mean log probability) needs p >= MIN_P AND the newest crop on its own must put the same card
#   first with p >= NEWEST_P. Wrong names are mostly inconsistent from crop to crop: known cards wrong 4.2 % -> 1.3 %, unknown cards
#   named 41 % -> 25 %, non-units named 19 % -> 5 %, for 5 points fewer right names.
# No other score separated unknown cards better than this (max logit, margin, nearest-neighbour distance, HOG / colour sub-models agreeing,
# an 'unknown' class trained on the 1,132 crops the labellers marked '?': all on or under the same right-vs-unknown curve).
MIN_P = 0.6                       # vote of >= 2 crops
MIN_P_ONE = 0.8                   # a single crop
NEWEST_P = 0.5                    # the newest crop's own probability of the voted card (>= 2 crops)
NOT_UNIT_P = 0.8                  # decoration (tower, clock, banner, death silhouette) at or above this
SPAN_S = 2.5                      # crops older than this (against the newest) do not vote: a track id often moves to another unit
NO_NAME = ("not_a_unit", "other")
# Cards the opponent was already seen playing this match (confidently, on two tracks: draftctx.OppPool.seen) are more likely than the
# rest of the classes: a deck holds DECK_N cards. Replay of every crop of two held-out recording dates in time order (2026-12-18, model
# that never saw those dates): troops named wrong 7.1 -> 6.1 % and 7.5 -> 7.1 %, named right 84.7 -> 86.0 % and 72.9 -> 72.5 %, decoration
# named as a troop unchanged (the prior only moves probability between troop classes).
DECK_N = 8
SEEN_ALPHA, SEEN_CAP = 1.5, 3.0
CELL, NB = 8, 9

_CELL_BIN = ((np.arange(H) // CELL)[:, None] * (W // CELL) + (np.arange(W) // CELL)[None, :]).astype(np.int64) * NB


def _hog(g: np.ndarray) -> np.ndarray:
    """HOG of a W x H grey image: 8 px cells, 9 unsigned bins (soft-assigned), 2 x 2 cell blocks at stride 1, L2-hys (OpenCV 5 has no HOGDescriptor)."""
    g = g.astype(np.float32)
    gx = cv2.Sobel(g, cv2.CV_32F, 1, 0, ksize=1)
    gy = cv2.Sobel(g, cv2.CV_32F, 0, 1, ksize=1)
    mag = cv2.magnitude(gx, gy)
    ang = (np.arctan2(gy, gx) % np.pi) * (NB / np.pi)
    fl = np.floor(ang)
    lo = fl.astype(np.int64) % NB
    frac = ang - fl
    ch, cw = H // CELL, W // CELL
    n = ch * cw * NB
    hist = (np.bincount((_CELL_BIN + lo).ravel(), (mag * (1 - frac)).ravel(), n)
            + np.bincount((_CELL_BIN + (lo + 1) % NB).ravel(), (mag * frac).ravel(), n)).astype(np.float32).reshape(ch, cw, NB)
    blocks = np.concatenate([hist[:-1, :-1], hist[:-1, 1:], hist[1:, :-1], hist[1:, 1:]], axis=2)
    blocks /= np.sqrt((blocks ** 2).sum(axis=2, keepdims=True) + 1e-3)
    blocks = np.minimum(blocks, 0.2)
    blocks /= np.sqrt((blocks ** 2).sum(axis=2, keepdims=True) + 1e-3)
    return blocks.reshape(-1)


GRID = (3, 3)
# 2026-12-03: 24 x 5 x 5 colour bins per cell instead of 12 x 3 x 3. The colour part carries the classifier (held-out runs: colour alone 84 %,
# HOG alone 58 %); finer bins with a stronger L2 (3e-3) took the whole model from 86.1 % to 89.6 % per crop (tools/eval_unit_svm.py).
HB, SB, VB = 24, 5, 5
NOT_UNIT = ("not_a_unit", "dying")


_RING = np.ones((H, W), bool)
_RING[6:-6, 6:-6] = False
GB = (30, 6, 6)                   # bins of the one whole-crop foreground colour histogram


def fg_weight(im: np.ndarray) -> np.ndarray:
    """0..1 per pixel of a W x H crop: how far its colour (Lab) is from the nearer of the two colours of the crop's 6 px border
    (arena tiles come in two tones). 2026-12-18: the plain colour histogram described mostly the arena floor, so a recording date whose
    arenas were not in the labels scored 72-76 % per crop against 91 % on a known one; see features()."""
    lab = cv2.cvtColor(im, cv2.COLOR_BGR2LAB).astype(np.float32)
    cv2.setRNGSeed(0)
    _c, _l, cen = cv2.kmeans(lab[_RING], 2, None, (cv2.TERM_CRITERIA_MAX_ITER, 6, 0), 1, cv2.KMEANS_PP_CENTERS)
    d = np.minimum(np.linalg.norm(lab - cen[0], axis=2), np.linalg.norm(lab - cen[1], axis=2))
    return np.clip((d - 10.0) / 25.0, 0.0, 1.0)


def _hog_weighted(g: np.ndarray, w: np.ndarray) -> np.ndarray:
    """_hog with every gradient magnitude multiplied by w (H x W)."""
    g = g.astype(np.float32)
    gx = cv2.Sobel(g, cv2.CV_32F, 1, 0, ksize=1)
    gy = cv2.Sobel(g, cv2.CV_32F, 0, 1, ksize=1)
    mag = cv2.magnitude(gx, gy) * w
    ang = (np.arctan2(gy, gx) % np.pi) * (NB / np.pi)
    fl = np.floor(ang)
    lo = fl.astype(np.int64) % NB
    frac = ang - fl
    ch, cw = H // CELL, W // CELL
    n = ch * cw * NB
    hist = (np.bincount((_CELL_BIN + lo).ravel(), (mag * (1 - frac)).ravel(), n)
            + np.bincount((_CELL_BIN + (lo + 1) % NB).ravel(), (mag * frac).ravel(), n)).astype(np.float32).reshape(ch, cw, NB)
    blocks = np.concatenate([hist[:-1, :-1], hist[:-1, 1:], hist[1:, :-1], hist[1:, 1:]], axis=2)
    blocks /= np.sqrt((blocks ** 2).sum(axis=2, keepdims=True) + 1e-3)
    blocks = np.minimum(blocks, 0.2)
    blocks /= np.sqrt((blocks ** 2).sum(axis=2, keepdims=True) + 1e-3)
    return blocks.reshape(-1)


def features(crop_bgr: np.ndarray) -> np.ndarray:
    """v3 (2026-12-18): HOG, the 3 x 3 grid of HSV histograms with every pixel weighted by fg_weight (the floor counts little), the mean
    weight, a second HOG of foreground-weighted gradients and one whole-crop foreground colour histogram. Held-out recording DATES (train on
    the other dates, same training recipe, v2 -> v3): 2026-12-17 72.0 -> 75.4 % per crop, troops named right at p >= 0.8 64.1 -> 73.1 %;
    2026-11-26 76.2 -> 80.9 %, 63.3 -> 72.9 %; 2026-12-05 (arenas also in the other dates) 91.3 -> 91.2 %, 86.9 -> 87.1 %."""
    im = cv2.resize(crop_bgr, (W, H), interpolation=cv2.INTER_AREA)
    g = cv2.cvtColor(im, cv2.COLOR_BGR2GRAY)
    hsv = cv2.cvtColor(im, cv2.COLOR_BGR2HSV)
    w = fg_weight(im)
    h_, s_, v_ = (hsv[..., i].astype(np.int64) for i in range(3))
    code = ((h_ * HB // 180) * SB + s_ * SB // 256) * VB + v_ * VB // 256
    nb = HB * SB * VB
    gh, gw = H // GRID[0], W // GRID[1]
    parts = []
    for r in range(GRID[0]):
        for c in range(GRID[1]):
            sl = (slice(r * gh, (r + 1) * gh), slice(c * gw, (c + 1) * gw))
            parts.append(np.bincount(code[sl].ravel(), w[sl].ravel(), nb) / (gh * gw))
    col = np.concatenate(parts)
    gcode = ((h_ * GB[0] // 180) * GB[1] + s_ * GB[1] // 256) * GB[2] + v_ * GB[2] // 256
    glob = np.bincount(gcode.ravel(), w.ravel(), GB[0] * GB[1] * GB[2])
    glob /= max(1.0, float(glob.sum()))
    wd = cv2.dilate(w, np.ones((5, 5), np.uint8)) * 0.85 + 0.15
    return np.concatenate([_hog(g), 2.0 * np.sqrt(col), [w.mean()], _hog_weighted(g, wd), 3.0 * np.sqrt(glob)]).astype(np.float32)


def augment(crop_bgr: np.ndarray, rng: np.random.Generator, n: int) -> list:
    """n jittered copies: shift up to 6 px, scale 0.9-1.1, brightness, optional mirror (units are near-symmetric from above)."""
    out = []
    h, w = crop_bgr.shape[:2]
    for _ in range(n):
        s = rng.uniform(0.9, 1.1)
        m = np.float32([[s, 0, rng.uniform(-6, 6) + (1 - s) * w / 2], [0, s, rng.uniform(-5, 5) + (1 - s) * h / 2]])
        im = cv2.warpAffine(crop_bgr, m, (w, h), borderMode=cv2.BORDER_REFLECT)
        if rng.random() < 0.5:
            im = im[:, ::-1]
        im = np.clip(im.astype(np.float32) * rng.uniform(0.85, 1.15) + rng.uniform(-10, 10), 0, 255).astype(np.uint8)
        out.append(np.ascontiguousarray(im))
    return out


class UnitSVM:
    def __init__(self, root: Path):
        d = Path(root) / "data" / "unit_svm"
        meta = json.loads((d / "meta.json").read_text(encoding="utf-8"))
        if meta.get("features", "v1") != FEATURE_VERSION:
            raise ValueError(f"data/unit_svm was trained with features {meta.get('features', 'v1')}, this code computes {FEATURE_VERSION}: "
                             "run tools/train_unit_svm.py")
        self.classes: list = meta["classes"]
        self.mean = np.asarray(meta["mean"], np.float32)
        self.std = np.asarray(meta["std"], np.float32)
        self.temp = float(meta.get("temp", 1.0))
        self.configure(meta)
        self.w = np.load(str(d / "weights.npz"))
        self.W, self.b = self.w["W"].astype(np.float32), self.w["b"].astype(np.float32)
        # 2026-12-05: optional second model (one hidden layer, same features); the answer is the geometric mean of the two. Whole runs held out,
        # 8,091 labels, names at p >= 0.8: troops named right 86.2 % -> 90.1 %, precision 96.0 % -> 95.0 % (random sample of new games: 89.6 -> 93.1 %)
        self.mlp = ([self.w[k].astype(np.float32) for k in ("M1", "c1", "M2", "c2")] if "M1" in self.w.files else None)

    def configure(self, meta: dict) -> None:
        """Decision thresholds stored with the model (meta.json "decision": min_p, min_p_one, newest_p, not_unit_p); absent = the constants above."""
        self.decision: dict = dict(meta.get("decision") or {})

    def scores(self, crop_bgr: np.ndarray) -> np.ndarray:
        x = (features(crop_bgr) - self.mean) / self.std
        z = (self.W @ x + self.b) / self.temp
        z -= z.max()
        p = np.exp(z)
        p /= p.sum()
        if self.mlp is None:
            return p
        m1, c1, m2, c2 = self.mlp
        z2 = np.maximum(0.0, x @ m1 + c1) @ m2 + c2
        z2 -= z2.max()
        q = np.exp(z2)
        q /= q.sum()
        g = np.sqrt((p + 1e-9) * (q + 1e-9))
        return g / g.sum()

    def predict(self, crop_bgr: np.ndarray) -> tuple[Optional[str], float, list]:
        p = self.scores(crop_bgr)
        order = np.argsort(-p)[:3]
        return self.classes[int(order[0])], float(p[order[0]]), [(self.classes[int(i)], float(p[i])) for i in order]

    def track_scores(self, crops: list) -> np.ndarray:
        """Class probabilities of a track: mean of the per-crop log probabilities (the deploy-clock and overlap frames get outvoted)."""
        return vote([self.scores(c) for c in crops])

    def predict_track(self, crops: list) -> tuple[Optional[str], float, list]:
        if not crops:
            return None, 0.0, []
        p = self.track_scores(crops)
        order = np.argsort(-p)[:3]
        return self.classes[int(order[0])], float(p[order[0]]), [(self.classes[int(i)], float(p[i])) for i in order]

    def decide(self, crops: list) -> tuple[str, Optional[str], float, list]:
        """What the live code does with a track's crops (oldest first): see `decide_scores`."""
        return decide_scores([self.scores(c) for c in crops], self.classes, self.decision)


def vote(scores: list) -> np.ndarray:
    lp = np.mean([np.log(np.asarray(s, np.float64) + 1e-6) for s in scores], axis=0)
    p = np.exp(lp - lp.max())
    return p / p.sum()


def seen_boost(seen: Iterable[str], classes: list) -> Optional[np.ndarray]:
    """Log boost per class for the cards in `seen`, or None when there is nothing to boost."""
    idx = [classes.index(c) for c in set(seen) if c in classes and c not in NO_NAME]
    if not idx:
        return None
    k = min(len(idx), DECK_N - 1)
    n_troop = sum(c not in NO_NAME for c in classes)
    b = np.zeros(len(classes))
    b[idx] = min(max(SEEN_ALPHA * float(np.log(max(n_troop - k, 1) / (DECK_N - k))), 0.0), SEEN_CAP)
    return b


def with_prior(score, classes: list, boost: Optional[np.ndarray]) -> np.ndarray:
    """One crop's class probabilities re-weighted by `boost` among the troop classes only: 'not a unit' and 'other' keep their mass."""
    q = np.asarray(score, np.float64)
    if boost is None:
        return q
    troop = np.array([c not in NO_NAME for c in classes])
    w = q[troop] * np.exp(boost[troop])
    out = q.copy()
    out[troop] = w * (q[troop].sum() / max(float(w.sum()), 1e-12))
    return out


def decide_scores(scores: list, classes: list, params: Optional[dict] = None) -> tuple[str, Optional[str], float, list]:
    """scores: per-crop class probabilities of ONE track, oldest first, all inside SPAN_S. Returns (kind, label, p, top3) with kind
    "name" (label is the card), "not_unit" (decoration) or "none" (no answer: the track stays unnamed; label is the best guess)."""
    if not scores:
        return "none", None, 0.0, []
    prm = params or {}
    p = vote(scores)
    order = np.argsort(-p)[:3]
    k = int(order[0])
    label, pk = classes[k], float(p[k])
    top = [(classes[int(i)], float(p[i])) for i in order]
    new = np.asarray(scores[-1])
    nk = int(np.argmax(new))
    nu_p = float(prm.get("not_unit_p", NOT_UNIT_P))
    if (label == "not_a_unit" and pk >= nu_p) or (classes[nk] == "not_a_unit" and float(new[nk]) >= nu_p):
        return "not_unit", "not_a_unit", (pk if label == "not_a_unit" else float(new[nk])), top
    if label in NO_NAME:
        return "none", label, pk, top
    if len(scores) == 1:
        ok = pk >= float(prm.get("min_p_one", MIN_P_ONE))
    else:
        ok = pk >= float(prm.get("min_p", MIN_P)) and nk == k and float(new[k]) >= float(prm.get("newest_p", NEWEST_P))
    return ("name" if ok else "none"), label, pk, top
