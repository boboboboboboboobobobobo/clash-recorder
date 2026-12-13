"""Train the play scorer on state/brain/train.npz and test it on matches it never saw.

    python tools/train_brain.py            # writes data/brain/weights.npz (+ weights_s1/_s2.npz, the seed ensemble) and prints the held-out numbers

Small numpy network: features -> 64 -> 32 -> (damage dealt, damage taken, win logit). One match in five is held out whole.
The same network trained with the play blanked out is the baseline: the gap between the two is what knowing the play adds.
The trainers here (regression + win, and a listwise / pairwise ranking loss) are also used by tools/brain_experiments.py.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import brain_feats as bf  # noqa: E402

TRIAL = os.environ.get("BRAIN_SET")
SRC = ROOT / "state" / "brain" / (TRIAL or "train.npz")
OUT = ROOT / "data" / "brain" / "weights.npz"
N_STATE = bf.N_STATE
HIDDEN = (128, 64)              # 2026-12-08 sweep (tools/brain_sweep.py): adds 0.320 vs 0.280 for 64-32, every split
EPOCHS, BATCH, LR, DECAY = 80, 256, 2e-3, 1e-4
ENSEMBLE = 3                   # shipped net (seed 0) + weights_s1 / weights_s2: their disagreement is the explore mode's uncertainty


def init(n_in: int, rng, n_out: int = 3) -> list:
    sizes = (n_in,) + HIDDEN + (n_out,)
    return [[rng.normal(0, np.sqrt(2.0 / a), (a, b)).astype(np.float32), np.zeros(b, np.float32)] for a, b in zip(sizes[:-1], sizes[1:])]


def forward(net: list, x: np.ndarray) -> tuple:
    acts = [x]
    for i, (w, b) in enumerate(net):
        x = x @ w + b
        if i < len(net) - 1:
            x = np.maximum(x, 0.0)
        acts.append(x)
    return x, acts


class Adam:
    def __init__(self, net: list):
        self.m = [[np.zeros_like(w), np.zeros_like(b)] for w, b in net]
        self.v = [[np.zeros_like(w), np.zeros_like(b)] for w, b in net]
        self.step = 0

    def apply(self, net: list, acts: list, g: np.ndarray, lr: float) -> None:
        """Backpropagate the output gradient g (already divided by the batch size) and take one Adam step."""
        self.step += 1
        for i in range(len(net) - 1, -1, -1):
            gw, gb = acts[i].T @ g + DECAY * net[i][0], g.sum(0)
            if i:
                g = (g @ net[i][0].T) * (acts[i] > 0)
            for k, grad in enumerate((gw, gb)):
                self.m[i][k] = 0.9 * self.m[i][k] + 0.1 * grad
                self.v[i][k] = 0.999 * self.v[i][k] + 0.001 * grad * grad
                net[i][k] -= lr * (self.m[i][k] / (1 - 0.9 ** self.step)) / (np.sqrt(self.v[i][k] / (1 - 0.999 ** self.step)) + 1e-8)


def train(X, Y, W, seed: int = 0, epochs: int = EPOCHS, sw=None) -> list:
    """Y: (n, k) regression targets (Huber); W: (n,) win 1 / 0 / nan; sw: optional (n,) row weights. Output k + 1 columns, the last a win
    logit."""
    Y = Y.reshape(len(Y), -1)
    k = Y.shape[1]
    rng = np.random.default_rng(seed)
    net = init(X.shape[1], rng, k + 1)
    opt = Adam(net)
    has_w = ~np.isnan(W)
    for ep in range(epochs):
        lr = LR * (0.5 ** (ep // 30))
        for idx in np.array_split(rng.permutation(len(X)), max(1, len(X) // BATCH)):
            out, acts = forward(net, X[idx])
            g = np.zeros_like(out)
            g[:, :k] = np.clip(out[:, :k] - Y[idx], -1.0, 1.0)                    # Huber
            hw = has_w[idx]
            g[hw, k] = 0.5 * (1.0 / (1.0 + np.exp(-out[hw, k])) - W[idx][hw])     # cross-entropy, half weight
            if sw is not None:
                g *= sw[idx, None]
            opt.apply(net, acts, g / len(idx), lr)
    return net


def train_listwise(X, groups: list, targets: list, seed: int = 0, epochs: int = 40, net: list | None = None, per_batch: int = 64) -> list:
    """A scalar scorer trained with a softmax over each group of rows (groups: index arrays into X; targets: matching probability arrays).
    A pair with target [1, 0] is the pairwise logistic loss; a group of options with a one-hot target is imitation."""
    rng = np.random.default_rng(seed)
    net = net or init(X.shape[1], rng, 1)
    opt = Adam(net)
    for ep in range(epochs):
        lr = LR * (0.5 ** (ep // 15))
        for chunk in np.array_split(rng.permutation(len(groups)), max(1, len(groups) // per_batch)):
            idx = np.concatenate([groups[c] for c in chunk])
            out, acts = forward(net, X[idx])
            s = out[:, 0]
            g = np.zeros_like(out)
            pos = 0
            for c in chunk:
                n = len(groups[c])
                z = s[pos:pos + n] - s[pos:pos + n].max()
                p = np.exp(z) / np.exp(z).sum()
                g[pos:pos + n, 0] = p - targets[c]
                pos += n
            opt.apply(net, acts, g / len(chunk), lr)
    return net


def corr(a, b) -> float:
    return float(np.corrcoef(a, b)[0, 1]) if len(a) > 2 and a.std() > 0 and b.std() > 0 else 0.0


def split(M, seed: int = 7) -> np.ndarray:
    rng = np.random.default_rng(seed)
    test_m = set(rng.permutation(int(M.max()) + 1)[: (int(M.max()) + 1) // 5].tolist())
    return np.array([m in test_m for m in M])


def save(net: list, mu, sd, n_feats: int, path: Path = OUT, extra: dict | None = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    arrs = {"mu": mu.astype(np.float32), "sd": sd.astype(np.float32), "n_feats": np.int32(n_feats), "version": np.int32(bf.VERSION)}
    for i, (w, b) in enumerate(net):
        arrs["w%d" % i], arrs["b%d" % i] = w, b
    arrs.update(extra or {})
    np.savez_compressed(path, **arrs)


def main() -> int:
    d = np.load(SRC, allow_pickle=False)
    X, Y, W, H, M = d["X"], d["Y"], d["W"], d["H"], d["M"]
    if "named" in d.files and os.environ.get("BRAIN_UNNAMED") != "1":    # unnamed opponent plays left out: best on held-out (2026-12-07)
        keep = (H != 3) | (d["named"] > 0)
        X, Y, W, H, M = X[keep], Y[keep], W[keep], H[keep], M[keep]
    if X.shape[1] != bf.N_FEATS:
        print("train set has %d features, brain_feats has %d: run tools/brain_data.py first" % (X.shape[1], bf.N_FEATS))
        return 1
    te = split(M)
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
    print("train rows %d, held-out rows %d from %d matches" % (tr.sum(), te.sum(), len(set(M[te].tolist()))))
    print("held-out correlation, model vs board-only baseline:")
    print("  damage dealt   %.3f  vs %.3f" % (corr(p[:, 0], y[:, 0]), corr(pb[:, 0], y[:, 0])))
    print("  damage taken   %.3f  vs %.3f" % (corr(p[:, 1], y[:, 1]), corr(pb[:, 1], y[:, 1])))
    print("  net            %.3f  vs %.3f" % (corr(net_p, net_y), corr(net_pb, net_y)))
    hw = ~np.isnan(W[te])
    if hw.sum():
        print("  win call right %.1f%%  vs %.1f%%  (always-majority %.1f%%)" % (
            100 * ((p[hw, 2] > 0) == (W[te][hw] > 0.5)).mean(), 100 * ((pb[hw, 2] > 0) == (W[te][hw] > 0.5)).mean(),
            100 * max(W[te][hw].mean(), 1 - W[te][hw].mean())))
    plays = H[te] == 0                           # our own plays (opponent rows, kind 3, are training data here)
    adv = net_p[plays] - net_pb[plays]
    base2 = forward(train(Xb[tr], Y[tr], W[tr], seed=1), Xb[te])[0]          # control: a second board-only model, another seed
    net_pc = base2[:, 0] - base2[:, 1]
    print("  net, second board-only model (seed control) %.3f: differences smaller than the gap between the two baselines are noise" % corr(net_pc, net_y))
    print("  on plays, corr(model - baseline, real - baseline) %.3f vs control %.3f (this measure is positive even with no information:"
          " only the gap to the control counts)" % (corr(adv, (net_y - net_pb)[plays]), corr((net_pc - net_pb)[plays], (net_y - net_pb)[plays])))
    q = np.quantile(adv, [0.25, 0.75])
    print("plays the model rates worst (bottom quarter): real net %+.0f hp;  best quarter: %+.0f hp" % (
        1000 * net_y[plays][adv <= q[0]].mean(), 1000 * net_y[plays][adv >= q[1]].mean()))
    if TRIAL:
        return 0                                 # a trial set never replaces the shipped weights
    final = train(Xn, Y, W)                      # the shipped weights use every match
    save(final, mu, sd, X.shape[1], extra={"n_rows": np.int32(len(X)), "n_matches": np.int32(int(M.max()) + 1)})
    print("saved", OUT.relative_to(ROOT), "(%d KB)" % (OUT.stat().st_size // 1024))
    for s in range(1, ENSEMBLE):                 # extra seeds: the explore mode's uncertainty (brain.compare); never used to pick a play
        p = OUT.with_name("%s_s%d.npz" % (OUT.stem, s))
        save(train(Xn, Y, W, seed=s), mu, sd, X.shape[1], path=p)
        print("saved", p.relative_to(ROOT))
    return 0


if __name__ == "__main__":
    sys.exit(main())
