"""Name an enemy troop from the colours of its body (the area under its level badge).

A unit crop is ~67x61 px with the badge at the top centre. The body region is described by a small
HSV colour histogram with the arena floor (sampled from the crop's outer ring) subtracted; the
nearest labeled example wins if it is close enough and clearly ahead of the next class, otherwise
the unit stays unnamed. Colour only: it separates units that look different (green goblins, white
skeletons, blue flyers, a dark Mini P.E.K.K.A, an orange-haired Giant) and cannot tell apart ones
that look alike, so treat it as a coarse type, not a certainty.

Two layers live here (details and recorder call recipe: notes/unit_recognition.md):
* `UnitTyper.classify(crop, exclude_disk=...)`: the original colour-histogram nearest-example typer over exemplars_units/
  (unchanged behaviour, still what recorder.py calls).
* `UnitModel` / `UnitTyper.classify_track(track)` / `classify_crop(crop)`: a calibrated naive-Bayes model over appearance
  (colour histogram + HOG against hand-labelled real crops, card art as a weak fallback), speed from the track, ground-vs-air
  from where the track crosses the river, unit count of the cluster and the elixir cost context. It returns top-k cards with
  probabilities, a coarse class (air/ground, speed, range, HP class, archetype) and abstains below a probability floor.
"""
from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any, Iterable, Optional

import cv2
import numpy as np

H_BINS, S_BINS, V_BINS = 12, 3, 3
BODY = (0.30, 1.0, 0.12, 0.88)       # y0, y1, x0, x1 as fractions of the crop (below the badge)
# Floor removal for the model's colour feature (crop_features): every colour bin holding more than this share of the crop's
# outer ring (= the arena floor around the unit) is removed from the body histogram outright, instead of subtracting 0.9 x the
# ring's share. Measured 2026-11-26 on the 226 labelled real crops (tools/audit_units.py protocol, leave-one-MATCH-out):
# top-1 37.2 -> 44.7 %, precision when named 73 -> 76 %, non-unit crops named 16.4 -> 11.0 %; leave-one-30s-group-out top-1
# 43.8 -> 50.9 %. On the pink/white tiled (draft) arena the true-class colour similarity was 0.39 vs 0.61-0.67 on grass:
# its floor straddles hue bins 10/11 and V bins 1/2, so the proportional subtraction left most of it in the body.
FLOOR_BIN_SHARE = 0.12
FEATURE_VERSION = 2                  # bump when crop_features changes: GoldLibrary drops a gold_features.npz of another version


def _hist(bgr: np.ndarray, mask: Optional[np.ndarray] = None) -> np.ndarray:
    hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)
    h = np.minimum(hsv[:, :, 0].astype(int) * H_BINS // 180, H_BINS - 1)
    s = np.minimum(hsv[:, :, 1].astype(int) * S_BINS // 256, S_BINS - 1)
    v = np.minimum(hsv[:, :, 2].astype(int) * V_BINS // 256, V_BINS - 1)
    idx = (h * S_BINS + s) * V_BINS + v
    if mask is not None:
        idx = idx[mask]
    return np.bincount(idx.ravel(), minlength=H_BINS * S_BINS * V_BINS).astype(np.float64)


def feature(crop_bgr: np.ndarray, exclude_disk: Optional[tuple] = None,
            floor_bins: Optional[float] = None) -> Optional[np.ndarray]:
    """`exclude_disk` = (cx, cy, r) in crop pixels: a deploy clock sitting on the unit, left out of the histogram
    (its red/white face otherwise reads as an Archer). `floor_bins` = share: drop the ring's dominant bins outright
    (see FLOOR_BIN_SHARE) instead of the proportional subtraction (legacy typer and card art keep the old feature)."""
    h, w = crop_bgr.shape[:2]
    if h < 20 or w < 20:
        return None
    y0, y1, x0, x1 = BODY
    by0, by1, bx0, bx1 = int(h * y0), int(h * y1), int(w * x0), int(w * x1)
    body = crop_bgr[by0:by1, bx0:bx1]
    keep = None
    if exclude_disk is not None:
        cx, cy, r = exclude_disk
        yy, xx = np.ogrid[by0:by1, bx0:bx1]
        keep = ((yy - cy) ** 2 + (xx - cx) ** 2) > (r * 1.1) ** 2
    ring = np.ones(crop_bgr.shape[:2], bool)
    ring[int(h * 0.25):int(h * 0.95), int(w * 0.2):int(w * 0.8)] = False
    floor = _hist(crop_bgr, ring)
    floor = floor / max(1.0, floor.sum())
    body_h = _hist(body, keep)
    if floor_bins is not None:
        body_h[floor > floor_bins] = 0.0
    else:
        body_h = np.maximum(0.0, body_h - floor * body_h.sum() * 0.9)
    total = body_h.sum()
    return None if total < 15 else body_h / total


def _sim(a: np.ndarray, b: np.ndarray) -> float:
    return float(np.minimum(a, b).sum())          # histogram intersection, 0..1


class UnitTyper:
    def __init__(self, root: Path, min_score: float = 0.45, min_margin: float = 0.05):
        self.root = Path(root)
        self.min_score, self.min_margin = min_score, min_margin
        self.examples: list[tuple[str, str, np.ndarray]] = []
        if root.exists():
            for d in sorted(p for p in root.iterdir() if p.is_dir()):
                for f in sorted(d.glob("*.png")):
                    img = cv2.imread(str(f))
                    ft = feature(img) if img is not None else None
                    if ft is not None:
                        self.examples.append((d.name, f.name, ft))

    def classify(self, crop_bgr: np.ndarray, exclude_key: Optional[str] = None,
                 exclude_disk: Optional[tuple] = None) -> tuple[Optional[str], float]:
        ft = feature(crop_bgr, exclude_disk)
        if ft is None or not self.examples:
            return None, 0.0
        best: dict[str, float] = {}
        for name, key, ex in self.examples:
            if key == exclude_key:
                continue
            s = _sim(ft, ex)
            if s > best.get(name, -1.0):
                best[name] = s
        ranked = sorted(best.items(), key=lambda kv: kv[1], reverse=True)
        if not ranked:
            return None, 0.0
        top_name, top = ranked[0]
        second = ranked[1][1] if len(ranked) > 1 else 0.0
        if top < self.min_score or top - second < self.min_margin:
            return None, top
        return top_name, top

    # ---- new API (see notes/unit_recognition.md) ---------------------------------------------------------------
    @property
    def model(self) -> Optional["UnitModel"]:
        """The calibrated model, built on first use from data/unit_sprites next to exemplars_units/ (None if absent)."""
        if not hasattr(self, "_model"):
            d = self.root.parent / "data" / "unit_sprites"
            try:
                self._model = UnitModel(d, self.root.parent) if (d / "labels.json").exists() else None
            except Exception:
                self._model = None
        return self._model

    def classify_crop(self, crop_bgr: np.ndarray, exclude_disk: Optional[tuple] = None, **ctx: Any) -> dict[str, Any]:
        """One crop, no motion: same result dict as `classify_track` (`ctx` = allowed, deploy_cost, max_cost, cluster_n)."""
        return self.classify_track({"points": [], "crops": [crop_bgr], "disks": [exclude_disk]}, **ctx)

    def classify_track(self, track: dict[str, Any], **kw: Any) -> dict[str, Any]:
        """Name a unit from everything known about it. `track` keys (all optional except one of points/crops):
        points [(t, x, y)] reference px, crops [BGR arrays], disks [(cx, cy, r) | None], cluster_n (units seen together
        at birth), deploy_cost / max_cost (elixir context). Returns `UnitModel.posterior`'s dict: best (name or None),
        p, candidates [(name, p)], coarse {field: {value: p}}, group, p_not_unit, evidence. Without a model: unknown."""
        m = self.model
        if m is None:
            return {"type": None, "type_p": 0.0, "best": None, "p": 0.0, "candidates": [], "coarse": {}, "group": None,
                "p_not_unit": 0.0, "evidence": {}}
        return m.posterior(track, **kw)

    def candidates(self, track: dict[str, Any], k: int = 5, **kw: Any) -> list[tuple[str, float]]:
        return self.classify_track(track, **kw)["candidates"][:k]


# =====================================================================================================================
# Features
# =====================================================================================================================
CANON = (64, 60)            # crops are resized to this (w, h) before shape features: they are 66-67 x 60-61 px as saved


def _hog(g: np.ndarray, cell: int = 8, nb: int = 9) -> np.ndarray:
    """Plain numpy HOG (unsigned gradients, 2x2 block L2 norm). cv2.HOGDescriptor is absent from the headless build."""
    g = g.astype(np.float32)
    gx = np.zeros_like(g)
    gy = np.zeros_like(g)
    gx[:, 1:-1] = g[:, 2:] - g[:, :-2]
    gy[1:-1] = g[2:] - g[:-2]
    mag = np.hypot(gx, gy)
    ang = (np.arctan2(gy, gx) % np.pi) / np.pi * nb
    b0 = np.floor(ang).astype(int) % nb
    fr = ang - np.floor(ang)
    b1 = (b0 + 1) % nb
    ch, cw = g.shape[0] // cell, g.shape[1] // cell
    hist = np.zeros((ch, cw, nb), np.float32)
    for i in range(ch):
        for j in range(cw):
            sl = (slice(i * cell, (i + 1) * cell), slice(j * cell, (j + 1) * cell))
            m, a0, a1, f = mag[sl].ravel(), b0[sl].ravel(), b1[sl].ravel(), fr[sl].ravel()
            hist[i, j] = np.bincount(a0, m * (1 - f), nb) + np.bincount(a1, m * f, nb)
    out = []
    for i in range(ch - 1):
        for j in range(cw - 1):
            v = hist[i:i + 2, j:j + 2].ravel()
            out.append(v / (np.linalg.norm(v) + 1e-3))
    v = np.concatenate(out)
    return v / (np.linalg.norm(v) + 1e-6)


def hog_feature(crop_bgr: np.ndarray, exclude_disk: Optional[tuple] = None) -> np.ndarray:
    """Shape descriptor of the body area (below the badge), contrast-equalised grey, 40 x 40."""
    h, w = crop_bgr.shape[:2]
    b = cv2.resize(crop_bgr, CANON, interpolation=cv2.INTER_AREA)
    if exclude_disk is not None:                          # grey out a deploy clock sitting on the unit
        cx, cy, r = exclude_disk
        sx, sy = CANON[0] / w, CANON[1] / h
        b = b.copy()
        cv2.circle(b, (int(cx * sx), int(cy * sy)), int(r * 1.1 * sx), (128, 128, 128), -1)
    body = b[int(CANON[1] * 0.28):int(CANON[1] * 0.98), int(CANON[0] * 0.1):int(CANON[0] * 0.9)]
    g = cv2.cvtColor(cv2.resize(body, (40, 40), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY)
    return _hog(cv2.equalizeHist(g))


def crop_features(crop_bgr: np.ndarray, exclude_disk: Optional[tuple] = None) -> Optional[dict[str, np.ndarray]]:
    hist = feature(crop_bgr, exclude_disk, floor_bins=FLOOR_BIN_SHARE)
    if hist is None:
        return None
    return {"hist": hist.astype(np.float32), "hog": hog_feature(crop_bgr, exclude_disk)}


# =====================================================================================================================
# Tracks and motion
# =====================================================================================================================
TILE_W, TILE_H = 22.08, 18.05                      # reference px per tile column / row (tiles.py, measured)
RIVER_Y = 386.0
BRIDGE_X = (92.0 + TILE_W * 3.5, 92.0 + TILE_W * 14.5)  # tiles.py: bridge columns 3 and 14 (x 169.5 and 411.5)
STILL_SPEED = 0.35                                  # tiles/s below which a 1 s window counts as standing still


def _tile_dist(a: tuple, b: tuple) -> float:
    return math.hypot((a[0] - b[0]) / TILE_W, (a[1] - b[1]) / TILE_H)


def track_motion(points: list, win: float = 1.0, upto: Optional[float] = None) -> dict[str, Any]:
    """Speed features of a track [(t, x, y)]: `cruise` = 75th percentile of the tiles/s over 1 s windows (units stop to
    attack, so the upper part of the distribution is the walking speed), `moving_frac`, `n_windows`, `duration`, and the
    river `crossing` ({"x", "off_bridge_tiles"} or None). `upto` ignores points after that time (online use)."""
    pts = sorted((p for p in points if upto is None or p[0] <= upto), key=lambda p: p[0])
    out: dict[str, Any] = {"n_windows": 0, "cruise": None, "moving_frac": None, "duration": 0.0, "crossing": None,
                           "n_points": len(pts)}
    if len(pts) < 2:
        return out
    out["duration"] = round(pts[-1][0] - pts[0][0], 2)
    speeds = []
    k = 0
    for i in range(len(pts)):
        k = max(k, i)
        while k + 1 < len(pts) and pts[k][0] - pts[i][0] < win:
            k += 1
        dt = pts[k][0] - pts[i][0]
        if dt >= 0.9 * win:
            speeds.append(_tile_dist(pts[i][1:3], pts[k][1:3]) / dt)
    if speeds:
        out["n_windows"] = len(speeds)
        out["cruise"] = float(np.percentile(speeds, 75))
        out["moving_frac"] = float(np.mean(np.array(speeds) > STILL_SPEED))
    for a, b in zip(pts, pts[1:]):
        if (a[2] - RIVER_Y) * (b[2] - RIVER_Y) < 0 and b[0] - a[0] <= 1.5:
            x = a[1] + (b[1] - a[1]) * (RIVER_Y - a[2]) / (b[2] - a[2])
            out["crossing"] = {"x": round(x, 1), "off_bridge_tiles": round(min(abs(x - bx) for bx in BRIDGE_X) / TILE_W, 2)}
            break
    return out


def track_velocity(points: list, window_s: float = 1.2) -> Optional[tuple]:
    """(vx, vy) in reference px/s over the last `window_s` seconds of a track (first to last point), None when it spans under 0.3 s or
    the unit was not moving (under 8 px/s: a stationary unit has no direction to carry through a gap)."""
    if len(points) < 3:
        return None
    t1, x1, y1 = points[-1]
    old = [p for p in points if t1 - p[0] <= window_s]
    t0, x0, y0 = old[0]
    if t1 - t0 < 0.3:
        return None
    vx, vy = (x1 - x0) / (t1 - t0), (y1 - y0) / (t1 - t0)
    return (vx, vy) if math.hypot(vx, vy) >= 8.0 else None


class UnitTrackBuilder:
    """Turn per-frame badge detections into tracks (one per physical unit, greedy nearest match, gated by a speed cap).

    update(t, units) -> the same unit dicts with "track_id" added; `track(id)` -> the dict `classify_track` takes.
    `add_crop(id, crop, disk)` stores up to `max_crops` crops spread over the track's life. Only the detections' team given
    at construction is tracked (default enemy); stale detections (smoother echoes) are ignored.
    """

    def __init__(self, team: str = "enemy", max_speed_tiles: float = 4.5, max_gap_s: float = 1.2, birth_radius_px: float = 70.0,
                 max_crops: int = 6, forget_s: float = 30.0, occlusion_gap_s: float = 7.0):
        self.forget_s = forget_s
        self.occ_gap = occlusion_gap_s
        self.team, self.vmax, self.max_gap, self.birth_r, self.max_crops = team, max_speed_tiles, max_gap_s, birth_radius_px, max_crops
        self.tracks: dict[int, dict[str, Any]] = {}
        self._next = 1

    def _near(self, u: dict, dets: list) -> int:
        return sum(1 for o in dets if math.hypot(o["x"] - u["x"], o["y"] - u["y"]) <= self.birth_r)

    def update(self, t: float, units: list[dict[str, Any]]) -> list[dict[str, Any]]:
        dets = [u for u in units if u.get("team") == self.team and not u.get("stale")]
        live = [(i, tr) for i, tr in self.tracks.items() if t - tr["points"][-1][0] <= max(self.max_gap, self.occ_gap)]
        pairs = []
        for i, tr in live:
            lt, lx, ly = tr["points"][-1]
            dt = max(t - lt, 1e-3)
            if dt > self.max_gap:
                # Round 9: a badge hidden for longer than max_gap (a unit in melee under another sprite, a spell cloud) came back as a NEW track
                # with age 0 (20261126-211008 m1: a Mini P.E.K.K.A hidden 3.6 s at the bridge returned 63 px past the river with no earlier track).
                # A track that was moving keeps its identity when the detection is near where its last velocity puts it.
                v = track_velocity(tr["points"])
                sgn = 1.0 if self.team == "enemy" else -1.0            # enemy units advance to larger y, ours to smaller
                for j, u in enumerate(dets):
                    dpred = _tile_dist((lx + v[0] * dt, ly + v[1] * dt), (u["x"], u["y"])) if v is not None else 1e9
                    if dpred <= 1.8 + 0.45 * dt:
                        pairs.append((dpred + 0.5, i, j))
                    elif sgn * (u["y"] - ly) >= -12.0 and _tile_dist((lx, ly), (u["x"], u["y"])) <= 1.2 + 1.6 * dt:
                        pairs.append((_tile_dist((lx, ly), (u["x"], u["y"])) + 1.5, i, j))   # not moving yet (deploying): anything ahead within reach
                continue
            for j, u in enumerate(dets):
                d = _tile_dist((lx, ly), (u["x"], u["y"]))
                if d <= max(0.9, self.vmax * dt) + 0.4:
                    pairs.append((d, i, j))
        pairs.sort()
        used_t: set[int] = set()
        used_d: dict[int, int] = {}
        for d, i, j in pairs:
            if i in used_t or j in used_d:
                continue
            used_t.add(i)
            used_d[j] = i
        for j, u in enumerate(dets):
            if j in used_d:
                tr = self.tracks[used_d[j]]
                tr["points"].append((t, u["x"], u["y"]))
                tr["hp"] = u.get("hp", tr.get("hp"))
            else:
                tid = self._next
                self._next += 1
                self.tracks[tid] = {"id": tid, "team": self.team, "points": [(t, u["x"], u["y"])], "crops": [], "disks": [],
                                    "cluster_n": self._near(u, dets), "first_t": t, "hp": u.get("hp")}
                used_d[j] = tid
            u["track_id"] = used_d[j]
            tr = self.tracks[used_d[j]]
            if t - tr["first_t"] <= 2.0:             # units of one card appear together: count the cluster over the first 2 s
                tr["cluster_n"] = max(tr["cluster_n"], self._near(u, dets))
        for tid in [i for i, tr in self.tracks.items() if t - tr["points"][-1][0] > self.forget_s]:
            del self.tracks[tid]                      # forget old tracks (memory)
        return units

    def track(self, tid: int) -> Optional[dict[str, Any]]:
        return self.tracks.get(tid)

    def add_crop(self, tid: int, crop: np.ndarray, disk: Optional[tuple] = None) -> None:
        tr = self.tracks.get(tid)
        if tr is None:
            return
        if len(tr["crops"]) >= self.max_crops:        # replace round-robin so crops stay spread over the life
            k = len(tr["points"]) % self.max_crops
            tr["crops"][k], tr["disks"][k] = crop, disk
        else:
            tr["crops"].append(crop)
            tr["disks"].append(disk)


# =====================================================================================================================
# The model
# =====================================================================================================================
DEFAULT_PARAMS: dict[str, float] = {
    "beta": 22.0,            # appearance temperature: p ~ exp(beta * score), score in 0..1
    "w_hog": 0.5,            # weight of the HOG similarity next to the colour similarity
    "gamma_art": 1.0,        # how much a card-art colour similarity moves the score of a card with no real crops
    "art_cap": 0.1,          # the art fallback may move an art-only card's score by at most this much
    "a_unseen": 0.5,         # appearance score given to a card with no real crops when its art is an average match
    "speed_bias": 1.15,      # measured cruise speed / nominal speed
    "speed_sigma": 0.35,     # sigma of ln(speed)
    "p_still": 0.3,          # share of troop windows that look stationary (attacking, blocked, deploying)
    "q_detect": 0.5,         # chance that a unit of a group has its badge detected (fitted)
    "g_extra": 0.5,          # geometric ratio of the number of strangers' units counted into the cluster (fitted)
    "p_off_fly": 0.25,       # a flying unit crosses the river away from a bridge (measured 5/23 on Minions, smoothed)
    "p_off_ground": 0.03,    # a ground unit does (measured 0/37, smoothed)
    "tau": 1.0,              # temperature on the sum of the non-appearance evidence (1 = trust the likelihoods)
    "prior_mix": 0.5,        # weight of the seen-class frequencies in the card prior (rest is uniform)
    "p_not_unit_prior": 0.1,
    "abstain_p": 0.5,        # best card is reported only at or above this probability
    "cost_sigma": 1.0,
    "ceiling_slack": 1.0,
}
JUNK = "not_a_unit"


def count_likelihood(n: int, k: int, q: float, g: float) -> float:
    ke = min(k, 9)
    qq = q if ke <= 5 else min(q, 0.4)
    pm = [math.comb(ke, j) * qq ** j * (1 - qq) ** (ke - j) for j in range(ke + 1)]
    z = 1.0 - pm[0]
    if z <= 0:
        return 0.0
    return sum(pm[j] / z * (1 - g) * g ** (n - j) for j in range(1, min(ke, n) + 1))


class UnitModel:
    def __init__(self, sprites_dir: Optional[Path] = None, root: Optional[Path] = None, params: Optional[dict] = None):
        from .unit_sprites import GoldLibrary, SPRITES, ROOT, art_signature, load_catalog
        self.root = Path(root) if root else ROOT
        self.dir = Path(sprites_dir) if sprites_dir else SPRITES
        self.params = dict(DEFAULT_PARAMS)
        p = self.dir / "model.json"
        if p.exists():
            self.params.update(json.loads(p.read_text(encoding="utf-8")).get("params", {}))
        if params:
            self.params.update(params)
        self.gold = GoldLibrary(self.dir)
        self.catalog = load_catalog(self.root)
        self.cards = [c["name"] for c in self.catalog]
        self.by_name = {c["name"]: c for c in self.catalog}
        labs = set(self.gold.labels) - {"?"}
        self.real_labels = sorted(labs - {JUNK})
        self.art: dict[str, Optional[np.ndarray]] = {c["name"]: art_signature(c["slug"], self.root) for c in self.catalog}
        # card -> real label standing for its sprite (None: art only)
        self.label_of: dict[str, Optional[str]] = {
            c["name"]: (c["family"] if c["family"] in self.real_labels else None) for c in self.catalog}
        self._lab_arr = np.array(self.gold.labels)

    # ---- appearance ----------------------------------------------------------------------------------------------
    def label_scores(self, feats: list[dict], exclude: Optional[set] = None) -> dict[str, float]:
        """Mean over crops of (colour + w_hog * HOG similarity) / (1 + w_hog) against the best example of each label.
        `exclude` = set of group keys whose gold examples are left out (leave-one-group-out evaluation)."""
        keep = np.array([g not in exclude for g in self.gold.groups]) if exclude else np.ones(len(self.gold.groups), bool)
        w = self.params["w_hog"]
        out: dict[str, list[float]] = {}
        for f in feats:
            col = np.minimum(self.gold.hist, f["hist"][None, :]).sum(1)
            hog = self.gold.hog @ f["hog"]
            sc = (col + w * hog) / (1 + w)
            for lab in set(self.gold.labels) - {"?"}:
                m = (self._lab_arr == lab) & keep
                if m.any():
                    out.setdefault(lab, []).append(float(sc[m].max()))
        return {k: float(np.mean(v)) for k, v in out.items()}

    def appearance(self, feats: list[dict], exclude: Optional[set] = None,
                   hide_labels: Optional[set] = None) -> tuple[np.ndarray, float]:
        """(score per card, score of the not-a-unit class). `hide_labels`: pretend these labels have no real crops (their cards
        fall back to card art): used to measure how good the art fallback is."""
        P = self.params
        ls = self.label_scores(feats, exclude)
        if hide_labels:
            ls = {k: v for k, v in ls.items() if k not in hide_labels}
        sc = np.zeros(len(self.cards))
        art_idx, art_s = [], []
        for i, name in enumerate(self.cards):
            lab = self.label_of[name]
            if lab is not None and lab in ls:
                sc[i] = ls[lab]
            else:
                a = self.art.get(name)
                s = float(np.mean([float(np.minimum(f["hist"], a).sum()) for f in feats])) if a is not None else None
                art_idx.append(i)
                art_s.append(s)
        known = [s for s in art_s if s is not None]
        mu = float(np.mean(known)) if known else 0.0
        for i, s in zip(art_idx, art_s):
            d = float(np.clip(P["gamma_art"] * (s - mu), -P["art_cap"], P["art_cap"])) if s is not None else 0.0
            sc[i] = P["a_unseen"] + d
        return sc, ls.get(JUNK, 0.0)

    # ---- the other evidence --------------------------------------------------------------------------------------
    def motion_loglik(self, mo: dict) -> np.ndarray:
        P = self.params
        ll = np.zeros(len(self.cards))
        if mo["n_windows"] >= 2 and mo["cruise"] is not None:
            still = mo["cruise"] < STILL_SPEED
            for i, name in enumerate(self.cards):
                c = self.by_name[name]
                if c["kind"] == "building":
                    p = 0.97 if still else 0.03 * 0.3
                elif c["speed"] is None:
                    continue
                elif still:
                    p = P["p_still"]
                else:
                    z = (math.log(mo["cruise"]) - math.log(P["speed_bias"] * c["speed"])) / P["speed_sigma"]
                    p = (1 - P["p_still"]) * max(math.exp(-0.5 * z * z) * 0.35 / (P["speed_sigma"] * 2.5066), 1e-3)
                ll[i] = math.log(p)
        cr = mo.get("crossing")
        if cr is not None:
            off = cr["off_bridge_tiles"] > 2.0
            for i, name in enumerate(self.cards):
                c = self.by_name[name]
                if c["flying"] is None:
                    continue
                fly = bool(c["flying"]) and c["kind"] == "troop"
                pf = P["p_off_fly"] if fly else P["p_off_ground"]
                ll[i] += math.log(pf if off else 1 - pf)
        return ll

    def count_loglik(self, n: Optional[int]) -> np.ndarray:
        """P(n units seen together | card has k units): j of the k are detected (binomial, at least this one) and a
        geometric number of strangers (other cards' units) stand nearby."""
        P = self.params
        ll = np.zeros(len(self.cards))
        if not n:
            return ll
        for i, name in enumerate(self.cards):
            k = self.by_name[name]["count"]
            if not k:
                continue
            ll[i] = math.log(max(count_likelihood(n, k, P["q_detect"], P["g_extra"]), 1e-4))
        return ll

    def cost_loglik(self, deploy_cost: Optional[float], max_cost: Optional[float]) -> np.ndarray:
        P = self.params
        ll = np.zeros(len(self.cards))
        for i, name in enumerate(self.cards):
            e = self.by_name[name]["elixir"]
            if e is None:
                continue
            if deploy_cost is not None:
                z = (deploy_cost - e) / P["cost_sigma"]
                ll[i] += max(-0.5 * z * z, -4.5)
            if max_cost is not None and e > max_cost + P["ceiling_slack"]:
                ll[i] += math.log(0.1)
        return ll

    def prior(self, exclude: Optional[set] = None) -> np.ndarray:
        P = self.params
        n = len(self.cards)
        cnt = {lab: 0 for lab in self.real_labels}
        for lab, g in zip(self.gold.labels, self.gold.groups):
            if lab in cnt and not (exclude and g in exclude):
                cnt[lab] += 1
        fam: dict[str, list[int]] = {}
        for i, name in enumerate(self.cards):
            lab = self.label_of[name]
            if lab is not None:
                fam.setdefault(lab, []).append(i)
        seen = np.zeros(n)
        tot = sum(cnt.values()) or 1
        for lab, idx in fam.items():
            for i in idx:
                seen[i] = cnt.get(lab, 0) / tot / len(idx)
        return (1 - P["prior_mix"]) / n + P["prior_mix"] * seen

    # ---- the result ----------------------------------------------------------------------------------------------
    def posterior(self, track: dict[str, Any], allowed: Optional[Iterable[str]] = None, deploy_cost: Optional[float] = None,
                  max_cost: Optional[float] = None, cluster_n: Optional[int] = None, upto: Optional[float] = None,
                  top_k: int = 8, exclude: Optional[set] = None, hide_labels: Optional[set] = None,
                  uniform_prior: bool = False, prior_boost: Optional[dict] = None) -> dict[str, Any]:
        P = self.params
        deploy_cost = deploy_cost if deploy_cost is not None else track.get("deploy_cost")
        max_cost = max_cost if max_cost is not None else track.get("max_cost")
        cluster_n = cluster_n if cluster_n is not None else track.get("cluster_n")
        crops, disks = list(track.get("crops") or []), list(track.get("disks") or [])
        feats = []
        for k, c in enumerate(crops):
            f = crop_features(c, disks[k] if k < len(disks) else None)
            if f is not None:
                feats.append(f)
        n = len(self.cards)
        la = np.zeros(n)
        p_not = 0.0
        ev: dict[str, Any] = {"n_crops": len(feats)}
        if feats:
            sc, junk = self.appearance(feats, exclude, hide_labels)
            la = P["beta"] * sc
            # the not-a-unit class competes on appearance only, against the average card
            best = la.max()
            pj = P["p_not_unit_prior"] * math.exp(P["beta"] * junk - best)
            pc = (1 - P["p_not_unit_prior"]) * float(np.exp(la - best).mean())
            p_not = pj / (pj + pc) if (pj + pc) > 0 else 0.0
        mo = track_motion(track.get("points") or [], upto=upto)
        ev["motion"] = {k: mo[k] for k in ("n_windows", "cruise", "moving_frac", "duration", "crossing")}
        ev["cluster_n"], ev["deploy_cost"], ev["max_cost"] = cluster_n, deploy_cost, max_cost
        other = self.motion_loglik(mo) + self.count_loglik(cluster_n) + self.cost_loglik(deploy_cost, max_cost)
        nost = np.array([not self.by_name[c]["stats"] for c in self.cards])
        if nost.any() and (~nost).any():              # a card without stats gets the average evidence, not a free pass
            ok = other[~nost]
            other = np.where(nost, math.log(float(np.exp(ok - ok.max()).mean())) + ok.max(), other)
        lp = np.log(self.prior(exclude) if not uniform_prior else np.full(n, 1.0 / n)) + la + P["tau"] * other
        if prior_boost:
            # perception round 2026-11-27: cards the opponent can hold (draft pool) or was seen playing get a log-prior boost (draftctx.opp_boost)
            lp = lp + np.array([float(prior_boost.get(nm, 0.0)) for nm in self.cards])
        if allowed is not None:
            al = set(allowed)
            lp = np.where([nm in al for nm in self.cards], lp, -np.inf)
        if not np.isfinite(lp).any():
            return {"type": None, "type_p": 0.0, "best": None, "p": 0.0, "candidates": [], "coarse": {}, "group": None,
                    "p_not_unit": round(p_not, 3), "evidence": ev}
        p = np.exp(lp - lp[np.isfinite(lp)].max())
        p /= p.sum()
        order = np.argsort(-p)
        cands = [(self.cards[i], float(round(p[i], 4))) for i in order[:top_k] if p[i] > 1e-4]
        best, bp = cands[0]
        coarse: dict[str, dict[str, float]] = {}
        groups: dict[str, float] = {}
        for i in order:
            if p[i] < 1e-4:
                break
            c = self.by_name[self.cards[i]]["coarse"]
            for fld, v in c.items():
                if fld in ("group", "kind") or v is None:
                    continue
                coarse.setdefault(fld, {})
                coarse[fld][v] = round(coarse[fld].get(v, 0.0) + float(p[i]), 4)
            groups[c["group"]] = groups.get(c["group"], 0.0) + float(p[i])
        gbest = max(groups, key=groups.get)
        fam_name = self.by_name[best]["family"]
        fam_p = float(sum(p[i] for i, c in enumerate(self.cards) if self.by_name[c]["family"] == fam_name))
        abstain = bp < P["abstain_p"] or p_not > 0.5
        # "type": what the recorder should store: the card if sure, else the sprite family (Goblins for Goblins / Spear
        # Goblins / Goblin Gang, Skeletons for Skeletons / Skeleton Army) if the family is sure, else None
        typ = None if p_not > 0.5 else (best if bp >= P["abstain_p"] else (fam_name if fam_p >= P["abstain_p"] else None))
        return {"type": typ, "type_p": round(max(bp, fam_p), 4), "family": fam_name, "family_p": round(fam_p, 4),
                "best": None if abstain else best, "p": bp, "top1": best, "candidates": cands, "coarse": coarse,
                "group": gbest, "group_p": round(groups[gbest], 4), "p_not_unit": round(p_not, 3), "evidence": ev}
