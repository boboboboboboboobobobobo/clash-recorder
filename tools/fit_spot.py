"""Spot net on the realistic placement labels (tools/spot_rollouts.py with SP_REAL=1), judged on held-out matches of those labels only.

    python tools/fit_spot.py --main state/rl/spot/labelsX --extra state/rl/spot/labels --base data/brain/q.npz --out state/rl/spot/s4.npz

--extra labels (older simulator) only ever join the training side, with weight --w. Target: tools/train_decide.py outcome().
"""
import argparse
import sys
from pathlib import Path

import numpy as np

sys.path[:0] = [str(Path(__file__).resolve().parent.parent), str(Path(__file__).resolve().parent)]
import brain_q as q  # noqa: E402
import train_spot as ts  # noqa: E402
from train_decide import outcome  # noqa: E402

RECIPES = {"linear": ((), 30, 1e-3), "net 32": ((32,), 15, 1e-3), "net 64-32": ((64, 32), 15, 3e-3), "net 64-32 wd": ((64, 32), 25, 2e-2),
           "net 128-64": ((128, 64), 15, 1e-2)}


def read(folders, real: bool) -> dict:
    X, V, B, O, S, C, n = [], [], [], [], [], [], 0
    for folder in folders:
        for p in sorted(Path(folder).glob("[0-9]*_*.npz")):
            if p.name.endswith(".tmp.npz"):
                continue
            with np.load(p) as f:
                x = f["x"]
                if real:
                    if "sim_real" not in f.files:
                        continue
                    r, b = f["sim_real"], f["board"]
                    top = np.array([r[b == k].max() if (b == k).any() else 0 for k in range(b.max() + 1)])[b]
                    x = np.concatenate([x, np.stack([r / 5, r - top], 1)], 1)
                X.append(x)
                V.append(outcome(f["y"]))
                B.append(f["board"] + n)
                O.append(f["own"] > 0)
                S.append(np.full(len(x), int(p.stem.split("_")[0])))
                C.append(f["card"][f["board"]])
                n += len(f["card"])
    X, V, B, O, S, C = map(np.concatenate, (X, V, B, O, S, C))
    return {"x": X.astype(np.float32), "v": V, "b": B, "own": O, "seed": S, "card": C, "t": ts.centred(V, B)}


def join(a, b, w):
    """Training rows of a plus those of b, whose targets shrink by w (the ranking loss has no row weights)."""
    if b is None:
        return a["x"], a["t"], a["b"]
    return np.concatenate([a["x"], b["x"]]), np.concatenate([a["t"], b["t"] * w]), np.concatenate([a["b"], b["b"] + a["b"].max() + 1])


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--main", required=True)
    p.add_argument("--extra")
    p.add_argument("--w", type=float, default=0.7)
    p.add_argument("--real", action="store_true", help="add the short simulation at the measured troop speed as two inputs")
    p.add_argument("--only")
    p.add_argument("--base", type=Path, default=q.WEIGHTS)
    p.add_argument("--out", type=Path)
    a = p.parse_args()
    d = read(a.main.split(","), a.real)
    e = read(a.extra.split(","), a.real) if a.extra else None
    G = ts._groups(d["b"])[1]
    print("placements", len(G), "+", 0 if e is None else e["b"].max() + 1, "extra", flush=True)
    fold, best = d["seed"] % 5, None
    for name, (h, ep, wd) in RECIPES.items():
        if a.only and name != a.only:
            continue
        s = np.zeros(len(d["t"]))
        for k in range(5):
            tr = fold != k
            x, t, b = join({key: d[key][tr] for key in ("x", "t", "b")}, e, a.w)
            s[~tr] = ts.score([ts.train(x, t, b, h, ep, wd, i) for i in range(3)], d["x"][~tr])
        g = np.array([d["v"][r][np.argmax(s[r])] - d["v"][r][d["own"][r]][0] for r in G])
        print("held-out %-13s gain %+.4f +- %.4f | corr %.3f" % (name, g.mean(), g.std() / len(g) ** .5, np.corrcoef(ts.centred(s, d["b"]), d["t"])[0, 1]), flush=True)
        if best is None or g.mean() > best[0]:
            best = (g.mean(), name, g)
    c = np.array([d["card"][r[0]] for r in G])
    print("by card (%s):" % best[1], "; ".join("%s %+.3f (%d)" % (k, best[2][c == k].mean(), (c == k).sum()) for k in sorted(set(c))))
    if a.out:
        h, ep, wd = RECIPES[best[1]]
        x, t, b = join(d, e, a.w)
        nets = [ts.train(x, t, b, h, ep, wd, i) for i in range(5)]
        out = ts.pack(nets, x.shape[1], "S_")
        out["S_real"] = int(a.real)
        with np.load(a.base) as f:
            out.update({k: f[k] for k in f.files if not k.startswith("S_")})
        np.savez(a.out, **out)
        print("wrote", a.out, best[1])
