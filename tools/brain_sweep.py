"""Architecture / training sweep for the play scorer (brain.py), held out by match over several splits. Saved data only.

    python tools/brain_sweep.py            # prints one line per config, best "adds" last; writes state/brain/sweep.json

adds = corr(model - board-only baseline, real - baseline) on held-out rows: how much knowing the PLAY tells about the outcome,
beyond what the board alone says. That is the part a decision maker can use (choosing between plays on the same board).
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

import train_brain as tb  # noqa: E402

CONFIGS = [
    {"hidden": (64, 32), "epochs": 80, "decay": 1e-4},          # shipped
    {"hidden": (128, 64), "epochs": 80, "decay": 1e-4},
    {"hidden": (256, 128), "epochs": 80, "decay": 3e-4},
    {"hidden": (128, 64, 32), "epochs": 80, "decay": 1e-4},
    {"hidden": (64, 32), "epochs": 160, "decay": 1e-4},
    {"hidden": (128, 64), "epochs": 120, "decay": 1e-3},
    {"hidden": (256, 128, 64), "epochs": 100, "decay": 1e-3},
]
SPLITS = (7, 11, 13)


def run(cfg: dict, X, Y, W, M) -> dict:
    tb.HIDDEN = tuple(cfg["hidden"])
    tb.DECAY = cfg["decay"]
    nets, adds, cors = [], [], []
    for s in SPLITS:
        te = tb.split(M, s)
        tr = ~te
        mu, sd = X[tr].mean(0), X[tr].std(0) + 1e-6
        Xn = ((X - mu) / sd).astype(np.float32)
        Xb = Xn.copy()
        Xb[:, tb.N_STATE:] = 0.0
        net = tb.train(Xn[tr], Y[tr], W[tr], seed=s, epochs=cfg["epochs"])
        base = tb.train(Xb[tr], Y[tr], W[tr], seed=s + 50, epochs=cfg["epochs"])
        p, pb = tb.forward(net, Xn[te])[0], tb.forward(base, Xb[te])[0]
        y = Y[te]
        ny, npd, npb = y[:, 0] - y[:, 1], p[:, 0] - p[:, 1], pb[:, 0] - pb[:, 1]
        cors.append(tb.corr(npd, ny))
        adds.append(tb.corr(npd - npb, ny - npb))
    return {**cfg, "hidden": list(cfg["hidden"]), "corr": round(float(np.mean(cors)), 4), "adds": round(float(np.mean(adds)), 4),
            "adds_min": round(float(np.min(adds)), 4)}


def main() -> int:
    d = np.load(tb.SRC, allow_pickle=False)
    X, Y, W, H, M = d["X"], d["Y"], d["W"], d["H"], d["M"]
    if "named" in d.files:
        keep = (H != 3) | (d["named"] > 0)
        X, Y, W, H, M = X[keep], Y[keep], W[keep], H[keep], M[keep]
    res = []
    for cfg in CONFIGS:
        r = run(cfg, X, Y, W, M)
        print(json.dumps(r), flush=True)
        res.append(r)
    res.sort(key=lambda r: r["adds"])
    (ROOT / "state" / "brain" / "sweep.json").write_text(json.dumps(res, indent=1), encoding="utf-8")
    print("best:", json.dumps(res[-1]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
