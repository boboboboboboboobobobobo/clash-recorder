"""Win-probability model: P(we win the match | brain_q.state_vec of a board). Offline only; a training target, never used by the bot.

    python tools/train_vwin.py --logs state/rl/n0.jsonl,state/rl/n1.jsonl,... --out data/brain/vwin.npz

tools/rollout_probes.py stores the perceived state at the end of every rollout; this model turns it into one number (how likely the
match is won from there), so tools/train_rollout_q.py can compare options by what decides matches instead of by a hand-weighted sum
of tower damage and elixir. Fitted on self-play logs (tools/selfplay.py --out): every third decision of every match, labelled with the
match result (win 1, draw 0.5, loss 0). One match in ten is held out; the epoch with the best held-out log loss is kept.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np

sys.path[:0] = [str(Path(__file__).resolve().parent.parent), str(Path(__file__).resolve().parent)]
import brain_q as q  # noqa: E402

OUT = q.ROOT / "data" / "brain" / "vwin.npz"
HIDDEN = (48, 24)


def load(path: Path = OUT) -> dict:
    with np.load(path) as f:
        return {k: f[k] for k in f.files}


def predict(net: dict, s: np.ndarray) -> np.ndarray:
    """P(win) for rows of brain_q.state_vec."""
    h = (s - net["mu"]) / net["sd"]
    i = 0
    while "W%d" % (i + 1) in net:
        h = np.maximum(0.0, h @ net["W%d" % i] + net["b%d" % i])
        i += 1
    return 1.0 / (1.0 + np.exp(-(h @ net["W%d" % i] + net["b%d" % i])[:, 0]))


def read(logs) -> tuple:
    X, Y, G = [], [], []
    m = 0
    for path in logs:
        with open(path, encoding="utf-8") as f:
            for line in f:
                d = json.loads(line)
                m += 1
                y = 1.0 if d["result"] > 0 else 0.5 if d["result"] == 0 else 0.0
                for dec in (d.get("decisions") or [])[::3]:
                    X.append(dec["phi"][:q.N_S])
                    Y.append(y)
                    G.append(m)
    return np.array(X, np.float32), np.array(Y, np.float32), np.array(G)


def auc(p, y) -> float:
    y = y > 0.5
    order = np.argsort(p)
    rank = np.empty(len(p))
    rank[order] = np.arange(1, len(p) + 1)
    n1 = y.sum()
    return float((rank[y].sum() - n1 * (n1 + 1) / 2) / (n1 * (len(y) - n1)))


def logloss(p, y) -> float:
    p = np.clip(p, 1e-6, 1 - 1e-6)
    return float(-(y * np.log(p) + (1 - y) * np.log(1 - p)).mean())


def fit(X, Y, held, epochs=12, lr=2e-3, l2=1e-4, seed=0) -> tuple:
    mu, sd = X[~held].mean(0), X[~held].std(0) + 1e-3
    Z = (X - mu) / sd
    rng = np.random.default_rng(seed)
    sizes = [Z.shape[1], *HIDDEN, 1]
    W = [(rng.standard_normal((a, b)) * np.sqrt(2 / a)).astype(np.float32) for a, b in zip(sizes[:-1], sizes[1:])]
    B = [np.zeros(b, np.float32) for b in sizes[1:]]
    P = W + B
    M, V = [np.zeros_like(p) for p in P], [np.zeros_like(p) for p in P]
    n, step = len(W), 0
    train = np.where(~held)[0]

    def forward(x):
        hs = [x]
        for i in range(n):
            z = hs[-1] @ W[i] + B[i]
            hs.append(np.maximum(0, z) if i < n - 1 else z)
        return hs
    best = (9.0, None, 0)
    for ep in range(epochs):
        rng.shuffle(train)
        for b0 in range(0, len(train), 512):
            idx = train[b0:b0 + 512]
            hs = forward(Z[idx])
            g = ((1 / (1 + np.exp(-hs[-1][:, 0])) - Y[idx]) / len(idx))[:, None]
            grads = []
            for i in range(n - 1, -1, -1):
                grads.append((i, hs[i].T @ g + l2 * W[i], g.sum(0)))
                if i > 0:
                    g = (g @ W[i].T) * (hs[i] > 0)
            step += 1
            for i, gw, gb in grads:
                for k, gr in ((i, gw), (n + i, gb)):
                    M[k] = .9 * M[k] + .1 * gr
                    V[k] = .999 * V[k] + .001 * gr * gr
                    P[k] -= lr * (.5 ** (ep // 5)) * (M[k] / (1 - .9 ** step)) / (np.sqrt(V[k] / (1 - .999 ** step)) + 1e-8)
        loss = logloss(1 / (1 + np.exp(-forward(Z[held])[-1][:, 0])), Y[held])
        if loss < best[0]:
            best = (loss, [p.copy() for p in P], ep + 1)
    P = best[1]
    net = {"mu": mu, "sd": sd}
    net.update({"W%d" % i: w for i, w in enumerate(P[:n])})
    net.update({"b%d" % i: b for i, b in enumerate(P[n:])})
    return net, best[0], best[2]


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--logs", required=True, help="comma list of tools/selfplay.py --out files")
    p.add_argument("--out", type=Path, default=OUT)
    args = p.parse_args()
    X, Y, G = read([Path(f) for f in args.logs.split(",")])
    held = (G * 2654435761 % 10) == 0
    net, loss, epoch = fit(X, Y, held)
    pr, t = predict(net, X[held]), X[held][:, 20] * 180.0
    print("matches", int(G.max()), "states", len(X), "win share %.3f" % Y.mean(), "| held-out states", int(held.sum()))
    print("held-out log loss %.4f (always the win share: %.4f), epoch %d, AUC %.3f" % (
        loss, logloss(np.full(held.sum(), Y[~held].mean()), Y[held]), epoch, auc(pr, Y[held])))
    print("AUC by match time: first minute %.3f, second %.3f, third %.3f, overtime %.3f" % (
        auc(pr[t < 60], Y[held][t < 60]), auc(pr[(t >= 60) & (t < 120)], Y[held][(t >= 60) & (t < 120)]),
        auc(pr[(t >= 120) & (t < 179.9)], Y[held][(t >= 120) & (t < 179.9)]), auc(pr[X[held][:, 22] > .5], Y[held][X[held][:, 22] > .5])))
    edges = np.linspace(0, 1, 6)
    print("calibration (predicted, actual, states):", [(round(float(pr[(pr >= a) & (pr < b)].mean()), 2), round(float(Y[held][(pr >= a) & (pr < b)].mean()), 2),
                                                        int(((pr >= a) & (pr < b)).sum())) for a, b in zip(edges[:-1], edges[1:]) if ((pr >= a) & (pr < b)).sum() > 50])
    args.out.parent.mkdir(parents=True, exist_ok=True)
    np.savez(args.out, **net)
    print("wrote", args.out)
