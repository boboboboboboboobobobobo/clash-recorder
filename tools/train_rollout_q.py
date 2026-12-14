"""Learn from paired full-policy rollouts how the blocks of the decision model are combined, and export one brain_q weights file.

    python tools/train_rollout_q.py --labels state/rl/rollout/labels,state/rl/rollout/labels3 --out state/rl/rollout/models/r1.npz
    python tools/train_rollout_q.py --labels state/rl/rollout/labels3 --spots 3 --out state/rl/rollout/models/s3.npz

The blocks (tools/q_components.py): the base value model and the tower / offense heads fitted on short simulator probes. Until now
their weights and the patience (the bonus of WAIT) were set by hand and screened in self-play. Here they are fitted on labels of
tools/rollout_probes.py, where every option of a board is continued by the teacher policy itself on both sides.

Value of an option: the win probability of the board the rollout ends in (tools/train_vwin.py; the result itself when the match ended
inside the rollout), averaged over the rollout horizons.
Gain of picking option c on a board = value(c) - value(the teacher's own continuation): what one changed decision is worth when the
rest of the match is still played by the teacher. Picking WAIT counts as the teacher's continuation where the teacher waited, and as
"hold for the probe's hold time" where the teacher played. The teacher's own picks therefore score exactly 0.

Model:  score(option) = base + heads . w - alt_cost [alternative spot];   score(WAIT) = base + heads . w + patience
w, patience and alt_cost are fitted to maximise the mean gain of the softmax policy over the scores, starting from the installed
recipe. Every number printed as "held-out" comes from K-fold cross-validation over match seeds: the boards were not seen by the fit.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np

sys.path[:0] = [str(Path(__file__).resolve().parent.parent), str(Path(__file__).resolve().parent)]
import brain_q as q  # noqa: E402
import q_components as qc  # noqa: E402
import train_vwin as vw  # noqa: E402

N_OUT = 5
HEADS = qc.NAMES[1:]
# data/brain/q.npz as installed 2026-12-13 ("convert"): tower heads 1.18 x [1.25, .12, .36, .23], offense heads [.46, 1.35, .25, .15]
INSTALLED = {"w": [1.475, .1416, .4248, .2714, .46, 1.35, .25, .15], "patience": .69, "alt_cost": 0.0}
RECIPES = {"installed (convert)": INSTALLED,
           "balanced60 (tower heads only)": {"w": [1.25, .12, .36, .23, 0, 0, 0, 0], "patience": .60, "alt_cost": 0.0},
           "n5 (base model alone)": {"w": [0] * 8, "patience": .50, "alt_cost": 0.0}}
HARD = ("mkbait", "golem", "lavaloon", "balloon", "swarm", "midladder", "bot")


def theta_of(r: dict) -> np.ndarray:
    return np.array([*r["w"], r["patience"], r["alt_cost"]], np.float64)


def recipe_of(theta) -> dict:
    return {"w": [round(float(v), 4) for v in theta[:8]], "patience": round(float(theta[8]), 4), "alt_cost": round(float(theta[9]), 4)}


def values(net: dict, y: np.ndarray) -> np.ndarray:
    """Win probability after each horizon, rows x horizons."""
    k = N_OUT + q.N_S
    n_h = (y.shape[1] - 2) // k
    v = np.stack([vw.predict(net, y[:, h * k + N_OUT:(h + 1) * k]) for h in range(n_h)], axis=1)
    ended = y[:, -2] > .5
    v[ended, -1] = (y[ended, -1] + 1.0) / 2.0
    return v


def read(folders, comps: dict, vnet: dict, spots: int) -> dict:
    """Boards of the label files, padded to the widest board. Column 0 of every board is WAIT.
    F: block outputs minus those of the WAIT row; G: gain over the teacher's continuation; A: alternative spot; ok: the option exists;
    pick: column the teacher chose; meta: (seed, deck, time, teacher played)."""
    per_board = []
    for folder in folders:
        for path in sorted(Path(folder).glob("[0-9]*_*.npz")):
            if path.name.endswith(".tmp.npz"):
                continue
            with np.load(path) as f:
                x, y, t, pk = f["x"], f["y"], f["t"], f["pick"]
                alt = f["alt"] if "alt" in f.files else np.zeros(len(t), np.float32)
                yd = f["yd"] if "yd" in f.files else None
            first = np.flatnonzero(x[:, q.N_S] == 1)
            if x.shape[1] != q.N_PSI or not len(first) or first[0] != 0 or not np.all(np.isfinite(y)) or not np.all(np.isfinite(x)):
                raise ValueError(f"Invalid labels {path}")
            if yd is not None and len(yd) != len(first):
                raise ValueError(f"Boards and teacher continuations differ in {path}")
            seed, arch = path.stem.split("_", 1)
            o = qc.outputs(comps, x)
            v = values(vnet, y).mean(1)
            vd = None if yd is None else values(vnet, yd).mean(1)
            for j, (lo, hi) in enumerate(zip(first, [*first[1:], len(t)])):
                rows = [i for i in range(lo, hi) if spots > 1 or not alt[i]]
                own = [i for i in rows if pk[i] > 0]
                if len(rows) < 2 or not own:
                    continue
                played = own[0] != lo
                ref = float(vd[j]) if vd is not None else float(v[own[0]])
                u = v[rows].astype(np.float64)
                if not played:
                    u[0] = ref                    # WAIT where the teacher waits is the teacher's own continuation
                per_board.append((o[rows] - o[lo], u - ref, alt[rows], rows.index(own[0]), (int(seed), arch, float(t[lo]), bool(played))))
    n, m = len(per_board), max(len(b[0]) for b in per_board)
    F, G = np.zeros((n, m, len(qc.NAMES))), np.zeros((n, m))
    A, ok = np.zeros((n, m)), np.zeros((n, m), bool)
    for i, (f, g, a, _, _) in enumerate(per_board):
        F[i, :len(f)], G[i, :len(g)], A[i, :len(a)], ok[i, :len(g)] = f, g, a, True
    return {"F": F, "G": G, "A": A, "ok": ok, "pick": np.array([b[3] for b in per_board]), "meta": [b[4] for b in per_board]}


def scores(d: dict, theta) -> np.ndarray:
    s = d["F"][..., 0] + d["F"][..., 1:] @ theta[:8] - theta[8] - theta[9] * d["A"]
    s[:, 0] = 0.0
    return np.where(d["ok"], s, -1e9)


def gains(d: dict, theta) -> tuple:
    """Per board: gain of the highest-scored option, and its column."""
    c = scores(d, theta).argmax(1)
    return d["G"][np.arange(len(c)), c], c


def fit(d: dict, idx, start, kappa: float, ridge: float, steps: int = 300, lr: float = .02) -> np.ndarray:
    F, G, A, ok = d["F"][idx], d["G"][idx], d["A"][idx], d["ok"][idx]
    D = np.concatenate([F[..., 1:], -np.ones_like(A)[..., None], -A[..., None]], axis=2)     # d score / d theta
    D[:, 0] = 0.0
    theta, scale = start.copy(), np.maximum(np.abs(start), .3)
    m, v = np.zeros_like(theta), np.zeros_like(theta)
    for it in range(1, steps + 1):
        s = F[..., 0] + D @ theta
        s[:, 0] = 0.0
        z = kappa * np.where(ok, s, -1e9)
        p = np.exp(z - z.max(1, keepdims=True))
        p /= p.sum(1, keepdims=True)
        grad = ((kappa * p * (G - (p * G).sum(1, keepdims=True)))[..., None] * D).sum((0, 1)) / len(F) - 2 * ridge * (theta - start) / scale ** 2
        m, v = .9 * m + .1 * grad, .999 * v + .001 * grad * grad
        theta = theta + lr * scale * (m / (1 - .9 ** it)) / (np.sqrt(v / (1 - .999 ** it)) + 1e-12)
        theta[9] = max(theta[9], 0.0) if A.any() else start[9]
    return theta


def spread(per_board, meta, rounds: int = 2000) -> float:
    """Standard error of the mean gain, matches resampled whole."""
    keys = sorted({(s, a) for s, a, _, _ in meta})
    pos = {k: i for i, k in enumerate(keys)}
    tot, cnt = np.zeros(len(keys)), np.zeros(len(keys))
    for g, (s, a, _, _) in zip(per_board, meta):
        tot[pos[(s, a)]] += g
        cnt[pos[(s, a)]] += 1
    rng = np.random.default_rng(0)
    pick = rng.integers(0, len(keys), (rounds, len(keys)))
    return float((tot[pick].sum(1) / cnt[pick].sum(1)).std())


def describe(name: str, d: dict, g, c) -> None:
    meta = d["meta"]
    played = np.array([m[3] for m in meta])
    hard = np.array([m[1] in HARD for m in meta])
    changed = c != d["pick"]
    part = lambda mask: "%+.4f (%d)" % (g[mask].mean(), mask.sum()) if mask.any() else "-"  # noqa: E731
    print("%-34s gain %+.4f +- %.4f | differs from teacher on %4.1f%% of boards, gain there %+.4f | teacher played %s, waited %s | hard decks %s, others %s"
          % (name, g.mean(), spread(g, meta), 100 * changed.mean(), g[changed].mean() if changed.any() else 0.0, part(played), part(~played),
             part(hard), part(~hard)), flush=True)


def export(comps: dict, theta, spots: int) -> dict:
    """brain_q weights: the head networks as one correction net (each head's input normalisation folded into its first layer) on the base."""
    w0, b0, w2, b2, w1s = [], [], [], 0.0, []
    for name, c in (("tower0", theta[:4] / 2), ("tower1", theta[:4] / 2), ("off0", theta[4:8] / 2), ("off1", theta[4:8] / 2)):
        g = lambda k: comps["%s_%s" % (name, k)].astype(np.float64)  # noqa: E731
        first = g("W0") / g("sd")[:, None]
        w0.append(first)
        b0.append(g("b0") - g("mu") @ first)
        w1s.append((g("W1"), g("b1")))
        w2.append(g("W2") @ c[:, None])
        b2 = b2 + g("b2") @ c
    n1, n2 = sum(w.shape[0] for w, _ in w1s), sum(w.shape[1] for w, _ in w1s)
    w1, i, j = np.zeros((n1, n2)), 0, 0
    for w, _ in w1s:
        w1[i:i + w.shape[0], j:j + w.shape[1]] = w
        i, j = i + w.shape[0], j + w.shape[1]
    out = {"mu": np.zeros(q.N_PSI), "sd": np.ones(q.N_PSI), "W0": np.concatenate(w0, axis=1), "b0": np.concatenate(b0), "W1": w1,
           "b1": np.concatenate([b for _, b in w1s]), "W2": np.concatenate(w2), "b2": np.atleast_1d(b2)}
    out = {k: v.astype(np.float32) for k, v in out.items()}
    out["wait_bias"] = np.float32(theta[8])
    if spots > 1:
        out["spots"], out["alt_cost"] = np.int32(spots), np.float32(theta[9])
    out.update({"B_" + k[5:]: v for k, v in comps.items() if k.startswith("base_")})
    return out


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--labels", required=True, help="comma list of tools/rollout_probes.py label folders")
    p.add_argument("--components", type=Path, default=qc.OUT)
    p.add_argument("--vwin", type=Path, default=vw.OUT)
    p.add_argument("--spots", type=int, default=1, help="1: one spot per card (alternative rows of the labels are ignored)")
    p.add_argument("--folds", type=int, default=5)
    p.add_argument("--out", type=Path)
    args = p.parse_args()
    comps, vnet = qc.load(args.components), vw.load(args.vwin)
    d = read(args.labels.split(","), comps, vnet, args.spots)
    n = len(d["G"])
    seeds = sorted({m[0] for m in d["meta"]})
    fold = np.array([seeds.index(m[0]) % args.folds for m in d["meta"]])
    print("boards", n, "| matches", len({m[:2] for m in d["meta"]}), "| seeds", len(seeds), "| options per board %.1f" % d["ok"].sum(1).mean(),
          "| teacher played on %.0f%%" % (100 * np.mean([m[3] for m in d["meta"]])), "| alternative spots %.0f%% of options"
          % (100 * d["A"].sum() / max(1, d["ok"][:, 1:].sum())))
    best = d["G"].max(1, where=d["ok"], initial=-9)
    print("spread of one option's gain %.3f | best option in hindsight %+.4f a board (not reachable: it also picks lucky rollouts)"
          % (d["G"][:, 1:][d["ok"][:, 1:]].std(), best.mean()))
    for name, r in RECIPES.items():
        g, c = gains(d, theta_of(r))
        describe(name, d, g, c)
    g0, c0 = gains(d, theta_of(INSTALLED))
    print("the installed recipe reproduces the teacher's pick on %.1f%% of boards" % (100 * (c0 == d["pick"]).mean()))
    start = theta_of(INSTALLED)
    results = []
    for kappa in (8.0, 20.0):
        for ridge in (0.0, .002, .02):
            held, cols = np.zeros(n), np.zeros(n, int)
            for k in range(args.folds):
                theta = fit(d, np.flatnonzero(fold != k), start, kappa, ridge)
                sub = {key: (v[fold == k] if isinstance(v, np.ndarray) else v) for key, v in d.items()}
                held[fold == k], cols[fold == k] = gains(sub, theta)
            describe("held-out, sharpness %g, pull %g" % (kappa, ridge), d, held, cols)
            results.append((held.mean(), kappa, ridge))
    mean, kappa, ridge = max(results)
    theta = fit(d, np.arange(n), start, kappa, ridge)
    g, c = gains(d, theta)
    describe("fitted on all boards (not held-out)", d, g, c)
    print("chosen sharpness %g, pull %g | held-out gain %+.4f" % (kappa, ridge, mean))
    print("recipe", json.dumps(dict(zip(HEADS, recipe_of(theta)["w"]))), "patience", round(float(theta[8]), 3), "alt_cost", round(float(theta[9]), 3))
    if args.out:
        net = export(comps, theta, args.spots)
        args.out.parent.mkdir(parents=True, exist_ok=True)
        np.savez(args.out, **net)
        args.out.with_suffix(".json").write_text(json.dumps({
            "made_by": "tools/train_rollout_q.py", "labels": args.labels, "spots": args.spots, "boards": n, "seeds": [seeds[0], seeds[-1]],
            "recipe": recipe_of(theta), "start": INSTALLED, "sharpness": kappa, "pull": ridge, "held_out_gain": round(float(mean), 5),
            "held_out": [{"gain": round(float(m), 5), "sharpness": k, "pull": r} for m, k, r in results]}, indent=1))
        print("wrote", args.out)


if __name__ == "__main__":
    main()
