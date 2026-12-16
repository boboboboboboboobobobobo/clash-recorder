"""The learned parts of the decision model as separate blocks, so they can be re-combined by training instead of by hand.

    python tools/q_components.py            # refits the probe heads and writes state/rl/rollout/components.npz

Blocks (each maps the 74 brain_q.psi columns to one or more outputs):
  base     data/brain/q_n5.npz: value of a decision from 20 s self-play returns (first 56 columns)            -> 1 output
  tower    tools/train_tower_q.py heads on state/rl/tower/labels (no opponent reply, 13 s), 2 seeds            -> saved, damage, bank, tower kept
  offense  tools/train_offense_q.py heads on state/rl/offense/labels (opponent replies, 19 s), 2 seeds        -> dealt, crowns, material, saved
The fits are the ones tools/train_tower_q.py and tools/train_offense_q.py make (same data split, seeds and epochs); only the hand-set
mixing of the heads is left out.
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

sys.path[:0] = [str(Path(__file__).resolve().parent.parent), str(Path(__file__).resolve().parent)]
import brain_q as q  # noqa: E402

OUT = Path("state/rl/rollout/components.npz")
NAMES = ["base"] + ["tower_" + n for n in ("saved", "damage", "bank", "kept")] + ["off_" + n for n in ("dealt", "crowns", "material", "saved")]


def _mlp(x, mu, sd, W0, b0, W1, b1, W2, b2):
    h = np.maximum(((x - mu) / sd) @ W0 + b0, 0)
    return np.maximum(h @ W1 + b1, 0) @ W2 + b2


def _files(folders) -> list:
    return sorted((f for d in folders for f in Path(d).glob("[0-9]*_*.npz") if not f.name.endswith(".tmp.npz")), key=lambda f: f.name)


def fit_all(tower=("state/rl/tower/labels",), offense=("state/rl/offense/labels",)) -> dict:
    import train_tower_q as tq
    import train_offense_q as to
    import selfplay as sp
    out = {}
    files = _files(tower)
    seeds = sorted({int(f.stem.split("_")[0]) for f in files})
    cut = seeds[int(.8 * len(seeds))]
    splits = []
    for part in (True, False):
        x, y = tq.load([f for f in files if (int(f.stem.split("_")[0]) < cut) == part])
        splits.append((x, tq.targets(x, y)))
    for i, seed in enumerate((15, 61)):
        params, mu, sd = tq.fit(*splits, seed, 28)
        for k, v in zip(("W0", "W1", "W2", "b0", "b1", "b2"), params):
            out["tower%d_%s" % (i, k)] = v
        out["tower%d_mu" % i], out["tower%d_sd" % i] = mu, sd
    files = _files(offense)
    seeds = sorted({int(f.stem.split("_")[0]) for f in files})
    held = set(seeds[4::5])
    splits = []
    for val in (False, True):
        x, y = tq.load([f for f in files if (int(f.stem.split("_")[0]) in held) == val])
        splits.append((x, to.targets(x, y)))
    for i, seed in enumerate((24, 92)):
        params, mu, sd = tq.fit(*splits, seed, 24, validation_weights=(1., .45, .12, .12))
        for k, v in zip(("W0", "W1", "W2", "b0", "b1", "b2"), params):
            out["off%d_%s" % (i, k)] = v
        out["off%d_mu" % i], out["off%d_sd" % i] = mu, sd
    with np.load(q.ROOT / "data/brain/q_n5.npz") as f:
        for k in f.files:
            if k != "wait_bias":
                out["base_" + k] = f[k]
    assert set(sp.ARCHETYPES)          # the label folders above are complete (tq / to check it in their own mains)
    return out


def load(path: Path = OUT) -> dict:
    with np.load(path) as f:
        return {k: f[k] for k in f.files}


def outputs(c: dict, x: np.ndarray) -> np.ndarray:
    """N x 9 block outputs for psi rows x, in the order of NAMES (the two seeds of a head are averaged)."""
    base = q.forward({k[5:]: v for k, v in c.items() if k.startswith("base_")}, x)
    cols = [base[:, None]]
    for name in ("tower", "off"):
        ys = [_mlp(x, *(c["%s%d_%s" % (name, i, k)] for k in ("mu", "sd", "W0", "b0", "W1", "b1", "W2", "b2"))) for i in (0, 1)]
        cols.append((ys[0] + ys[1]) / 2)
    return np.concatenate(cols, axis=1).astype(np.float32)


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--tower", default="state/rl/tower/labels", help="comma list of tools/tower_probes.py label folders")
    ap.add_argument("--offense", default="state/rl/offense/labels", help="comma list of tools/offense_probes.py label folders")
    ap.add_argument("--out", type=Path, default=OUT)
    a = ap.parse_args()
    comps = fit_all(a.tower.split(","), a.offense.split(","))
    a.out.parent.mkdir(parents=True, exist_ok=True)
    np.savez(a.out, **comps)
    print("wrote", a.out, "blocks:", NAMES)
