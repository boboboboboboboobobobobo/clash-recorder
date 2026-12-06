"""Train the play scorer on state/brain/train.npz and test it on matches it never saw.

    python tools/train_brain.py            # writes data/brain/weights.npz and prints the held-out numbers

Small numpy network: features -> 64 -> 32 -> (damage dealt, damage taken, win logit). One match in five is held out whole.
The same network trained with the play blanked out is the baseline: the gap between the two is what knowing the play adds.
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import brain_feats as bf  # noqa: E402

import os
TRIAL = os.environ.get("BRAIN_SET")
SRC = ROOT / "state" / "brain" / (TRIAL or "train.npz")
OUT = ROOT / "data" / "brain" / "weights.npz"
N_STATE = 2 * bf.N_LANE + bf.N_GLOBAL
HIDDEN = (64, 32)
EPOCHS, BATCH, LR, DECAY = 80, 256, 2e-3, 1e-4


def init(n_in: int, rng) -> list:
    sizes = (n_in,) + HIDDEN + (3,)
    return [[rng.normal(0, np.sqrt(2.0 / a), (a, b)).astype(np.float32), np.zeros(b, np.float32)] for a, b in zip(sizes[:-1], sizes[1:])]


def forward(net: list, x: np.ndarray) -> tuple:
    acts = [x]
    for i, (w, b) in enumerate(net):
        x = x @ w + b
        if i < len(net) - 1:
            x = np.maximum(x, 0.0)
        acts.append(x)
    return x, acts


def train(X, Y, W, seed: int = 0) -> list:
    rng = np.random.default_rng(seed)
    net = init(X.shape[1], rng)
    m = [[np.zeros_like(w), np.zeros_like(b)] for w, b in net]
    v = [[np.zeros_like(w), np.zeros_like(b)] for w, b in net]
    has_w = ~np.isnan(W)
    step = 0
    for ep in range(EPOCHS):
        lr = LR * (0.5 ** (ep // 30))
        for idx in np.array_split(rng.permutation(len(X)), max(1, len(X) // BATCH)):
            out, acts = forward(net, X[idx])
            g = np.zeros_like(out)
            g[:, :2] = np.clip(out[:, :2] - Y[idx], -1.0, 1.0)                    # Huber
            hw = has_w[idx]
            g[hw, 2] = 0.5 * (1.0 / (1.0 + np.exp(-out[hw, 2])) - W[idx][hw])     # cross-entropy, half weight
            g /= len(idx)
            step += 1
            for i in range(len(net) - 1, -1, -1):
                gw, gb = acts[i].T @ g + DECAY * net[i][0], g.sum(0)
                if i:
                    g = (g @ net[i][0].T) * (acts[i] > 0)
                for k, grad in enumerate((gw, gb)):
                    m[i][k] = 0.9 * m[i][k] + 0.1 * grad
                    v[i][k] = 0.999 * v[i][k] + 0.001 * grad * grad
                    net[i][k] -= lr * (m[i][k] / (1 - 0.9 ** step)) / (np.sqrt(v[i][k] / (1 - 0.999 ** step)) + 1e-8)
    return net


def corr(a, b) -> float:
    return float(np.corrcoef(a, b)[0, 1]) if a.std() > 0 and b.std() > 0 else 0.0


def main() -> int:
    d = np.load(SRC, allow_pickle=False)
    X, Y, W, H, M = d["X"], d["Y"], d["W"], d["H"], d["M"]
    rng = np.random.default_rng(7)
    test_m = set(rng.permutation(int(M.max()) + 1)[: (int(M.max()) + 1) // 5].tolist())
    te = np.array([m in test_m for m in M])
    tr = ~te
    mu, sd = X[tr].mean(0), X[tr].std(0) + 1e-6
    Xn = ((X - mu) / sd).astype(np.float32)
    Xb = Xn.copy()
    Xb[:, N_STATE:] = 0.0
    net = train(Xn[tr], Y[tr], W[tr])
    base = train(Xb[tr], Y[tr], W[tr])
    p, pb = forward(net, Xn[te])[0], forward(base, Xb[te])[0]
    y = Y[te]
    net_y, net_p, net_pb = y[:, 0] - y[:, 1], p[:, 0] - p[:, 1], pb[:, 0] - pb[:, 1]
    print("train rows %d, held-out rows %d from %d matches" % (tr.sum(), te.sum(), len(test_m)))
    print("held-out correlation, model vs board-only baseline:")
    print("  damage dealt   %.3f  vs %.3f" % (corr(p[:, 0], y[:, 0]), corr(pb[:, 0], y[:, 0])))
    print("  damage taken   %.3f  vs %.3f" % (corr(p[:, 1], y[:, 1]), corr(pb[:, 1], y[:, 1])))
    print("  net            %.3f  vs %.3f" % (corr(net_p, net_y), corr(net_pb, net_y)))
    hw = ~np.isnan(W[te])
    if hw.sum():
        print("  win call right %.1f%%  vs %.1f%%  (always-majority %.1f%%)" % (
            100 * ((p[hw, 2] > 0) == (W[te][hw] > 0.5)).mean(), 100 * ((pb[hw, 2] > 0) == (W[te][hw] > 0.5)).mean(),
            100 * max(W[te][hw].mean(), 1 - W[te][hw].mean())))
    plays = H[te] != 1
    # what the play itself adds: the model's score minus the board-only score, on real plays
    adv = net_p[plays] - net_pb[plays]
    q = np.quantile(adv, [0.25, 0.75])
    print("plays the model rates worst (bottom quarter): real net %+.0f hp;  best quarter: %+.0f hp" % (
        1000 * net_y[plays][adv <= q[0]].mean(), 1000 * net_y[plays][adv >= q[1]].mean()))
    if TRIAL:
        return 0                                 # a trial set never replaces the shipped weights
    final = train(Xn, Y, W)                      # the shipped weights use every match
    OUT.parent.mkdir(parents=True, exist_ok=True)
    arrs = {"mu": mu.astype(np.float32), "sd": sd.astype(np.float32), "n_feats": np.int32(X.shape[1])}
    for i, (w, b) in enumerate(final):
        arrs["w%d" % i], arrs["b%d" % i] = w, b
    np.savez_compressed(OUT, **arrs)
    print("saved", OUT.relative_to(ROOT), "(%d KB)" % (OUT.stat().st_size // 1024))
    return 0


if __name__ == "__main__":
    sys.exit(main())
