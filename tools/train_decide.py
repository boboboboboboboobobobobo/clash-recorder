"""Train a correction of the decision values (when to play, which card) on the paired rollouts of tools/rollout_probes.py. Offline only.

    python tools/train_decide.py --labels state/rl/rollout/labels,state/rl/rollout/labels3 --out state/rl/spot/d1.npz [--alpha 1]

Target (outcome()): tower damage dealt - taken over the rollout in thousands of hp + MATERIAL x the elixir-equivalent lead left on the board.
MATERIAL was chosen by a check against full matches (2026-12-16, 204 paired matches, opponents +2 levels): patience .45 / .69 / 1.0 won 92 / 115 /
73. A win-probability model of the final board rated 1.0 best and plain damage .45; damage + .07 material puts them in the right order.

The net sees brain_q.psi of every option plus the live model's own score relative to WAIT, and predicts the option's outcome relative to the
board's mean. brain_q adds alpha x its output to the live score. Held-out numbers are cross-validated over match seeds.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np

sys.path[:0] = [str(Path(__file__).resolve().parent.parent), str(Path(__file__).resolve().parent)]
import brain_q as q  # noqa: E402
import train_spot as ts  # noqa: E402

N_OUT, MATERIAL = 5, 0.07
RECIPES = {"net 32": ((32,), 15, 1e-2), "net 64-32": ((64, 32), 15, 1e-2)}


def outcome(y: np.ndarray, material: float = MATERIAL) -> np.ndarray:
    """Rows of rollout vectors -> outcome, averaged over the horizons."""
    k = N_OUT + q.N_S
    return np.mean([y[:, h * k + 1] - y[:, h * k] + material * y[:, h * k + 2] for h in range((y.shape[1] - 2) // k)], axis=0)


def read(folders, live: Path, width: int = q.N_PSI) -> dict:
    net = q.load(live)
    X, V, B, own, seed, S = [], [], [], [], [], []
    nb = 0
    for folder in folders:
        for p in sorted(Path(folder).glob("[0-9]*_*.npz")):
            if p.name.endswith(".tmp.npz"):
                continue
            with np.load(p) as f:
                x, y, pk = f["x"], f["y"], f["pick"]
                alt = f["alt"] if "alt" in f.files else np.zeros(len(pk))
                yd = f["yd"] if "yd" in f.files else None
            if x.shape[1] < width:
                continue                          # written before the matchup block existed
            x = x[:, :width]
            first = np.flatnonzero(x[:, q.N_S] == 1)
            v, vd, s = outcome(y), None if yd is None else outcome(yd), q.forward(net, x)
            for j, (lo, hi) in enumerate(zip(first, [*first[1:], len(pk)])):
                r = [i for i in range(lo, hi) if not alt[i]]
                o = [i for i in r if pk[i] > 0]
                if len(r) < 2 or not o:
                    continue
                u = v[r].copy()
                ref = vd[j] if vd is not None else v[o[0]]
                if o[0] == lo:
                    u[0] = ref                    # WAIT where the teacher waits = the teacher's own continuation
                rel = s[r] - s[lo]
                rel[1:] -= float(net["wait_bias"])
                X.append(x[r])
                V.append(u - ref)
                B.append(np.full(len(r), nb))
                own.append(np.array(r) == o[0])
                S.append(rel)
                seed.append(np.full(len(r), int(p.stem.split("_")[0])))
                nb += 1
    X, V, B, own, seed, S = map(np.concatenate, (X, V, B, own, seed, S))
    return {"x": np.concatenate([X, S[:, None]], 1).astype(np.float32), "v": V, "b": B, "own": own, "seed": seed, "s": S}


def chosen(d, s) -> np.ndarray:
    """Outcome, relative to the live model's own decision, of the highest-scored option of every board."""
    return np.array([d["v"][r[np.argmax(s[r])]] for r in ts._groups(d["b"])[1]])


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--labels", required=True)
    p.add_argument("--live", type=Path, default=q.WEIGHTS, help="the model that played the labels; the correction is added to it")
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--recipe", default="net 64-32", choices=RECIPES)
    p.add_argument("--alpha", type=float, default=1.0)
    p.add_argument("--matchup", action="store_true", help="also read the matchup block (brain_q.matchup); label files without it are skipped")
    a = p.parse_args()
    d = read(a.labels.split(","), a.live, q.N_PSI3 if a.matchup else q.N_PSI)
    t = ts.centred(d["v"], d["b"])
    txt = lambda g: "%+.4f +- %.4f" % (g.mean(), g.std() / len(g) ** .5)  # noqa: E731
    print("boards", d["b"].max() + 1, "options", len(t), "| live model, must be ~0:", txt(chosen(d, d["s"])))
    h, ep, wd = RECIPES[a.recipe]
    fold, s = d["seed"] % 5, np.zeros(len(t))
    for k in range(5):
        tr = fold != k
        s[~tr] = ts.score([ts.train(d["x"][tr], t[tr], d["b"][tr], h, ep, wd, i) for i in range(3)], d["x"][~tr])
    for al in (.5, 1.0, 2.0, 3.0, 5.0):
        c = d["s"] + al * s
        moved = np.mean([not d["own"][r[np.argmax(c[r])]] for r in ts._groups(d["b"])[1]])
        waits = np.mean([np.argmax(c[r]) == 0 for r in ts._groups(d["b"])[1]])
        print("held-out %s alpha %.2f: %s | differs from live on %.0f %%, waits on %.0f %%" % (a.recipe, al, txt(chosen(d, c)), 100 * moved, 100 * waits), flush=True)
    nets = [ts.train(d["x"], t, d["b"], h, ep, wd, i) for i in range(5)]
    out = ts.pack(nets, d["x"].shape[1], "C_")
    out["C_alpha"] = np.float32(a.alpha)
    with np.load(a.live) as f:
        out.update({k: f[k] for k in f.files if not k.startswith("C_")})
    np.savez(a.out, **out)
    print("wrote", a.out)


if __name__ == "__main__":
    main()
