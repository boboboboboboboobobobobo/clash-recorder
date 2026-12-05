"""Measure the arena tile grid from saved frames and compare it with clash_recorder/tiles.py (workstream B).

    python tools/measure_tiles.py [frame ...]        (default: 6 frames, 2 arenas)

Method. The field is a checkerboard of light and dark tiles. A frame is resized to the 524x868 reference window
(INTER_AREA, only for the 730x1200 end captures), converted to Lab lightness and high-passed (minus a Gaussian,
sigma 14). Inside masks that avoid towers, bridges, river and lane paths:
  * columns: matched filter. The model is sign(column parity) * sign(row parity) with the rows taken from tiles.py;
    (x0, w) is searched on a grid and the best |correlation| wins (the global sign is the unknown light/dark
    phase). Reports the fitted x0 and w.
  * rows and columns, residuals: multiply the high-passed image by the other axis' parity sign and average over the
    mask; the result flips sign at every boundary, and its sub-pixel zero crossings are measured boundaries. Each
    crossing is compared with the nearest boundary predicted by tiles.py. Crossings further than 3 px from any
    predicted boundary are discarded as texture (units, shadows); the rest give rms residual and mean offset.
Only numpy and cv2 are used. The slow full six-parameter search was used once to choose the constants in tiles.py
(see notes/tiles.md); this script reproduces the column fit and all residuals quickly.
"""
from __future__ import annotations

import sys
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from clash_recorder import tiles as T  # noqa: E402

REF_W, REF_H = 524, 868

ENEMY_BOXES = [(195, 118, 385, 365), (96, 118, 136, 365), (452, 118, 490, 365)]
OWN_BOXES = [(195, 425, 385, 545), (96, 425, 136, 655), (452, 425, 490, 655)]

DEFAULT_FRAMES = [
    "tests/fixtures/units_none_battle.png",          # green, 524x868
    "state/ends/20261125-180623_m1_after_grace.jpg",  # green, end capture
    "state/ends/20261125-182209_m1_after_grace.jpg",  # green, end capture
    "tests/fixtures/sand_arena_battle.png",           # sand, 524x868
    "state/ends/20261125-183625_m1_after_first.jpg",  # sand, end capture
    "state/ends/20261125-213922_m1_after_first.jpg",  # sand, end capture
]


def load_ref(path) -> np.ndarray:
    im = cv2.imread(str(path))
    if im is None:
        raise FileNotFoundError(path)
    if im.shape[1] != REF_W or im.shape[0] != REF_H:
        im = cv2.resize(im, (REF_W, REF_H), interpolation=cv2.INTER_AREA)
    return im


def highpass(im: np.ndarray, sigma: float = 14.0) -> np.ndarray:
    lab = cv2.cvtColor(im, cv2.COLOR_BGR2LAB)[:, :, 0].astype(np.float32)
    return lab - cv2.GaussianBlur(lab, (0, 0), sigma)


def mask_of(boxes) -> np.ndarray:
    m = np.zeros((REF_H, REF_W), bool)
    for x0, y0, x1, y1 in boxes:
        m[y0:y1, x0:x1] = True
    return m


def crossings(p: np.ndarray, lo: int, hi: int) -> list:
    """Sub-pixel zero crossings of a 1-D signal."""
    out = []
    for i in range(lo, hi - 1):
        if p[i] * p[i + 1] < 0:
            out.append(i + 0.5 + abs(p[i]) / (abs(p[i]) + abs(p[i + 1])))
    return out


def col_sign(x0: float, w: float) -> np.ndarray:
    idx = np.floor((np.arange(REF_W) + 0.5 - x0) / w).astype(int)
    return np.where(idx % 2 == 0, 1.0, -1.0).astype(np.float32)


def row_sign() -> np.ndarray:
    """Row parity from tiles.py (row index = floor of the continuous row + 0.5)."""
    ys = np.arange(REF_H) + 0.5
    r = np.floor((ys - T.RIVER_CENTRE_Y) / T.ROW_PITCH + 16.0).astype(int)
    return np.where(r % 2 == 0, 1.0, -1.0).astype(np.float32)


def fit_columns(path) -> dict:
    """Matched-filter fit of x0 and w with the rows fixed to tiles.py."""
    G = highpass(load_ref(path)) * (mask_of(ENEMY_BOXES) | mask_of(OWN_BOXES))
    v = row_sign() @ G
    best = max(((abs(float(v @ col_sign(a, b))), a, b)
                for a in np.arange(88, 96.01, 0.1) for b in np.arange(21.9, 22.31, 0.01)))
    return {"x0": round(best[1], 2), "w": round(best[2], 2)}


def _signal(h, mask, other_sign, axis):
    if axis == "rows":
        num = (h * other_sign[None, :] * mask).sum(1)
        den = mask.sum(1)
    else:
        num = (h * other_sign[:, None] * mask).sum(0)
        den = mask.sum(0)
    return np.convolve(np.where(den > 0, num / np.maximum(den, 1), 0), np.ones(3) / 3, "same")


def residuals(path, tol: float = 3.0) -> dict:
    """Residuals (px) of measured checker boundaries against the tiles.py grid."""
    h = highpass(load_ref(path))
    cs, rs = col_sign(T.X0, T.TILE_W), row_sign()
    out = {}
    pred_rows = np.array([T.RIVER_CENTRE_Y + (k - 16) * T.ROW_PITCH for k in range(0, 33)])
    pred_cols = np.array([T.X0 + i * T.TILE_W for i in range(19)])
    for name, boxes, lo, hi in (("enemy_rows", ENEMY_BOXES, 118, 366), ("own_rows", OWN_BOXES, 406, 655)):
        c = crossings(_signal(h, mask_of(boxes), cs, "rows"), lo, hi)
        r = np.array([x - pred_rows[np.argmin(abs(pred_rows - x))] for x in c])
        r = r[abs(r) < tol]
        out[name] = (len(r), float(np.sqrt((r ** 2).mean())), float(r.mean())) if len(r) else (0, np.nan, np.nan)
    m = mask_of(ENEMY_BOXES) | mask_of(OWN_BOXES)
    c = crossings(_signal(h, m, rs, "cols"), 92, 490)
    r = np.array([x - pred_cols[np.argmin(abs(pred_cols - x))] for x in c])
    r = r[abs(r) < tol]
    out["cols"] = (len(r), float(np.sqrt((r ** 2).mean())), float(r.mean())) if len(r) else (0, np.nan, np.nan)
    return out


def main(argv) -> int:
    paths = argv[1:] or [str(ROOT / p) for p in DEFAULT_FRAMES]
    print(f"tiles.py grid: X0={T.X0} TILE_W={T.TILE_W} ROW_PITCH={T.ROW_PITCH} river centre y={T.RIVER_CENTRE_Y}")
    for p in paths:
        fit = fit_columns(p)
        res = residuals(p)
        txt = "  ".join(f"{k}: n={v[0]} rms={v[1]:.2f} mean={v[2]:+.2f}" for k, v in res.items())
        print(f"{Path(p).name}: x0={fit['x0']} w={fit['w']}  {txt}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
