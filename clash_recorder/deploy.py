"""Deploy clocks (the stopwatch circle shown on a troop that was just placed) and data capture.

Provenance: clock appearance measured by eye and by pixel statistics on the 688 enemy-unit crops saved in
state/unit_crops (2026-11-25, 730x1200 captures, crops scaled 1.39x from the 524x868 reference window): a gold ring
(OpenCV hue 14-30, saturation > 140), a white/cream face, a red (hue 0 or 175+) pie sector and a thin dark
hand; diameter about 28 reference px; the face fades to pale pink on every other flash. All sizes below are in
reference px. Not verified: the clock colours for YOUR troops (only enemy clocks appear in the saved data), other
arenas besides grass and sand, evolved units. The team is therefore reported as None and only `side` is given.

Config: these defaults live here and may be overridden by a top-level "deploy" key in config.json:
  clock_detect      bool  default True   run the detector, log "deploy_clock" events, keep clocks out of troop typing
  use_clocks        bool  default False  also feed clocks to the opponent model as deployments (loses the troop type
                                         of that deployment, and "clock before badge" is not yet shown live)
  clock_every_n     int   default 3      detector runs on every n-th battle frame
  clock_hold_s      float default 1.5
  clock_min_px / clock_max_px  ring diameter limits (ref px)
  capture_dataset   bool  default False  opt-in training-data capture
  dataset_max_files int   default 400    hard cap on PNG files written per run
  dataset_max_mb    float default 40     hard cap on bytes written per run (whichever limit hits first)
  dataset_later_s   float default 3.0    delay of the second crop after the first badge
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Optional

import cv2
import numpy as np

DEFAULTS: dict[str, Any] = {
    "clock_detect": True,            # detect clocks: log deploy_clock events, guard troop typing, tag enemy_deploy
    "use_clocks": False,             # ALSO feed clocks to the opponent model as early deployments (see module doc)
    "clock_every_n": 3,              # run the detector on every n-th battle frame (a clock lasts about 1 s)
    "clock_hold_s": 1.5,             # keep a clock as a current deployment this long after it was last seen
    "clock_min_px": 18.0, "clock_max_px": 38.0,
    "gold_lo": [14, 140, 150], "gold_hi": [30, 255, 255],       # strong gold: gate and region finder
    "loose_lo": [12, 100, 110], "loose_hi": [32, 255, 255],     # ring test (shaded bevel)
    "clock_roi": [58, 40, 524, 640],      # reference px; stops above the card hand (its gold-rimmed cards gave false hits)
    "hough_param2": 16,
    "hand_v_max": 95, "hand_min_px": 3,
    "min_ring_fraction": 0.70,       # share of ring sample points that are gold
    "min_face_fraction": 0.60,       # share of interior that is red or white/cream
    "min_red_fraction": 0.12,        # red share of the interior (pie sector)
    "capture_dataset": False,
    "dataset_max_files": 400, "dataset_max_mb": 40.0, "dataset_later_s": 3.0,
}


def deploy_cfg(cfg: dict[str, Any]) -> dict[str, Any]:
    return {**DEFAULTS, **cfg.get("deploy", {})}


def detect_deploy_clocks(img: np.ndarray, cfg: dict[str, Any], roi: Optional[tuple] = None,
                         scale: Optional[tuple] = None) -> list[dict[str, Any]]:
    """Find deploy clocks. Returns dicts with x, y (reference px of the clock centre), r (radius, ref px), side,
    team (always None, see module doc). `roi` (x0, y0, x1, y1, reference px) defaults to the arena; `scale`
    (sx, sy) defaults to the image size over cfg["ref_size"]; both exist so a small crop can be tested."""
    d = deploy_cfg(cfg)
    ref = tuple(cfg["ref_size"])
    h, w = img.shape[:2]
    sx, sy = scale if scale else (w / ref[0], h / ref[1])
    if roi is None:
        roi = tuple(d["clock_roi"])
    rx0, ry0, rx1, ry1 = roi
    x0, y0, x1, y1 = max(0, int(rx0 * sx)), max(0, int(ry0 * sy)), min(w, int(rx1 * sx)), min(h, int(ry1 * sy))
    if x1 - x0 < 10 or y1 - y0 < 10:
        return []
    arena = img[y0:y1, x0:x1]
    if sx > 1.15 or sy > 1.15:                      # work at reference scale: about 2x faster on a 730x1200 capture
        arena = cv2.resize(arena, (max(1, round((x1 - x0) / sx)), max(1, round((y1 - y0) / sy))), interpolation=cv2.INTER_AREA)
        x0r, y0r, sx, sy = x0 / sx, y0 / sy, 1.0, 1.0
    else:
        x0r, y0r = float(x0), float(y0)
    hsv = cv2.cvtColor(arena, cv2.COLOR_BGR2HSV)
    strict = cv2.inRange(hsv, np.array(d["gold_lo"], np.uint8), np.array(d["gold_hi"], np.uint8))
    if int(cv2.countNonZero(strict)) < 40 * sx * sy:
        return []                                    # cheap exit: no ring-sized amount of gold anywhere
    # regions around clusters of strong gold; everything else runs only inside them
    blobs = cv2.dilate(strict, np.ones((int(9 * sx) | 1, int(9 * sx) | 1), np.uint8))
    n, _, stats, _ = cv2.connectedComponentsWithStats(blobs, connectivity=8)
    r_lo, r_hi = int(d["clock_min_px"] / 2 * sx), int(d["clock_max_px"] / 2 * sx) + 1
    out: list[dict[str, Any]] = []
    ang = np.linspace(0, 2 * np.pi, 36, endpoint=False)
    cos_a, sin_a = np.cos(ang), np.sin(ang)
    ks = np.arange(-6, 4)
    H, W = strict.shape
    for i in range(1, n):
        bx, by, bw, bh, area = stats[i]
        if bw < d["clock_min_px"] * sx + 6 or bh < d["clock_min_px"] * sy + 6:     # blob = ring dilated by ~8 px
            continue
        if cv2.countNonZero(strict[by:by + bh, bx:bx + bw]) < 60 * sx * sy:       # a ring has ~200 gold pixels
            continue
        pad = 4
        ax0, ay0, ax1, ay1 = max(0, bx - pad), max(0, by - pad), min(W, bx + bw + pad), min(H, by + bh + pad)
        sub = hsv[ay0:ay1, ax0:ax1]
        hh, ss, vv = sub[:, :, 0], sub[:, :, 1], sub[:, :, 2]
        red = ((hh <= 5) | (hh >= 172)) & (ss > 150) & (vv > 150)
        if int(red.sum()) < 60 * sx * sy:            # the clock face is a big red area (the pale flash phase is skipped)
            continue
        face_ok = red | ((ss < 70) & (vv > 190)) | (((hh <= 8) | (hh >= 165)) & (ss >= 25) & (ss <= 110) & (vv > 200))
        loose = cv2.inRange(sub, np.array(d["loose_lo"], np.uint8), np.array(d["loose_hi"], np.uint8))
        sh, sw = hh.shape
        gray = cv2.GaussianBlur(cv2.cvtColor(arena[ay0:ay1, ax0:ax1], cv2.COLOR_BGR2GRAY), (5, 5), 1.2)
        circles = cv2.HoughCircles(gray, cv2.HOUGH_GRADIENT, 1, r_lo, param1=90, param2=d["hough_param2"],
                                   minRadius=r_lo, maxRadius=r_hi)
        if circles is None:
            continue
        for cx, cy, r in circles[0][:8]:
            # ring: any loose-gold pixel in a radial window around the radius (Hough may lock on the face edge)
            rr = r - ks[:, None]
            px = np.round(cx + rr * cos_a).astype(int)
            py = np.round(cy + rr * sin_a).astype(int)
            inside = (px >= 0) & (px < sw) & (py >= 0) & (py < sh)
            hit = np.where(inside, loose[np.clip(py, 0, sh - 1), np.clip(px, 0, sw - 1)] > 0, False).any(axis=0)
            vis = inside[ks.tolist().index(0)]
            if vis.sum() < 20:
                continue
            ring = float(hit[vis].mean())
            if ring < d["min_ring_fraction"]:
                continue
            ri = max(2, int(r * 0.55))
            ya, yb = max(0, int(cy - ri)), min(sh, int(cy + ri) + 1)
            xa, xb = max(0, int(cx - ri)), min(sw, int(cx + ri) + 1)
            yy, xx = np.ogrid[ya:yb, xa:xb]
            disk = ((yy - cy) ** 2 + (xx - cx) ** 2) <= ri * ri
            if disk.sum() < 20:
                continue
            face = float(face_ok[ya:yb, xa:xb][disk].mean())
            redf = float(red[ya:yb, xa:xb][disk].mean())
            if face < d["min_face_fraction"] or redf < d["min_red_fraction"]:
                continue
            # the black clock hand starts at the centre: a small dark patch within the middle third
            rc = max(2, int(r * 0.4))
            cyy, cxx = int(round(cy)), int(round(cx))
            core = vv[max(0, cyy - rc):cyy + rc + 1, max(0, cxx - rc):cxx + rc + 1]
            if int((core < d["hand_v_max"]).sum()) < d["hand_min_px"]:
                continue
            gx, gy = (x0r + ax0 + cx) / sx, (y0r + ay0 + cy) / sy
            if any(abs(o["x"] - gx) < 8 and abs(o["y"] - gy) < 8 for o in out):
                continue
            out.append({"x": round(float(gx), 1), "y": round(float(gy), 1), "r": round(float(r) / sx, 1), "team": None,
                        "side": "opponent_half" if "units" in cfg and gy < cfg["units"]["river_y"] else "your_half",
                        "ring": round(ring, 2), "face": round(face, 2)})
    out.sort(key=lambda c: (c["y"], c["x"]))
    return out


class DatasetWriter:
    """Opt-in capture of enemy deployments for later labeling, in state/dataset/<run>/.

    For every deployment: a crop at the first sighting and one `later_s` seconds afterwards, plus a JSON line with
    position and time. Hard caps (max_files, max_mb) stop writing when either is reached; a crop is ~8-12 KB,
    so the default caps (400 files, 40 MB) bound a run to 40 MB at most.
    """

    def __init__(self, root: Path, run_id: str, cfg: dict[str, Any]) -> None:
        d = deploy_cfg(cfg)
        self.dir = Path(root) / run_id
        self.max_files, self.max_bytes = int(d["dataset_max_files"]), int(d["dataset_max_mb"] * 1024 * 1024)
        self.later_s = float(d["dataset_later_s"])
        self.files = 0
        self.bytes = 0
        self.n = 0
        self.pending: list[dict[str, Any]] = []
        self.prev: list = []
        self.recent: list = []

    def full(self) -> bool:
        return self.files >= self.max_files or self.bytes >= self.max_bytes

    def _write(self, name: str, crop: Optional[np.ndarray]) -> Optional[str]:
        if self.full() or crop is None or crop.size == 0:
            return None
        ok, buf = cv2.imencode(".png", crop)
        if not ok:
            return None
        self.dir.mkdir(parents=True, exist_ok=True)
        (self.dir / name).write_bytes(buf.tobytes())
        self.files += 1
        self.bytes += len(buf)
        return name

    def reset(self) -> None:
        self.prev = []
        self.pending = []
        self.recent = []

    def observe(self, match: int, t: float, sightings: list, crop_at) -> None:
        """`sightings`: [(x, y, source)] of the enemy units/clocks currently visible (source "badge" or "clock").
        A sighting more than 40 px from every earlier one is a new deployment; the units of one card are merged
        (within 45 px and 0.9 s). Writes the first crop now; the later one when `tick` finds it due."""
        cur = [(x, y) for x, y, _ in sightings]
        for x, y, src in sightings:
            if any(abs(x - px) <= 40 and abs(y - py) <= 40 for px, py in self.prev):
                continue
            if any(t - rt <= 0.9 and abs(x - rx) <= 45 and abs(y - ry) <= 45 for rt, rx, ry in self.recent):
                continue
            self.recent.append((t, x, y))
            self._new(match, t, x, y, crop_at(x, y), src)
        self.recent = [r for r in self.recent if t - r[0] <= 0.9]
        self.prev = cur

    def _new(self, match: int, t: float, x: float, y: float, crop: np.ndarray, first_seen: str) -> None:
        if self.full():
            return
        self.n += 1
        rec = {"id": self.n, "match": match, "t": round(t, 2), "x": round(x, 1), "y": round(y, 1),
               "first_seen": first_seen, "crop_first": self._write(f"m{match}_d{self.n:03d}_first.png", crop),
               "crop_later": None, "due_t": t + self.later_s}
        self.pending.append(rec)
        self._log(rec)

    def tick(self, t: float, crop_at, positions: Optional[list] = None) -> None:
        """Write the delayed crops that are due. `positions` = current enemy unit (x, y): the later crop follows the
        nearest one within 80 px of the original spot (troops walk), else uses the original spot."""
        for rec in list(self.pending):
            if t >= rec["due_t"]:
                self.pending.remove(rec)
                x, y = rec["x"], rec["y"]
                near = sorted(((abs(px - x) + abs(py - y), px, py) for px, py in (positions or [])
                               if abs(px - x) <= 80 and abs(py - y) <= 80))
                if near:
                    x, y = near[0][1], near[0][2]
                rec["crop_later"] = self._write(f"m{rec['match']}_d{rec['id']:03d}_later.png", crop_at(x, y))
                self._log(rec, update=True)

    def _log(self, rec: dict[str, Any], update: bool = False) -> None:
        self.dir.mkdir(parents=True, exist_ok=True)
        with (self.dir / "deployments.jsonl").open("a", encoding="utf-8") as f:
            f.write(json.dumps({**{k: v for k, v in rec.items() if k != "due_t"}, "update": update}) + "\n")
