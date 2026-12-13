"""Train brain_q's value network from self-play decision logs (tools/selfplay.py engines aix0 / aix@weights).

    python tools/train_q.py state/rl/q0.jsonl [more ...] --out data/brain/q_g1.npz [--epochs 30] [--hidden 96,48]

Target of every logged decision (WAIT ones too): (their tower damage - ours) over the next 20 s / 1000 + 0.5 x match result.
A match-level 10 % holdout reports R^2, so an empty signal is visible."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT)]
import brain_q as BQ  # noqa: E402


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("logs", nargs="+")
    ap.add_argument("--out", required=True)
    ap.add_argument("--epochs", type=int, default=30)
    ap.add_argument("--hidden", default="96,48")
    ap.add_argument("--lr", type=float, default=1e-3)
    ap.add_argument("--l2", type=float, default=1e-4)
    ap.add_argument("--baseline", action="store_true")
    ap.add_argument("--target", default="r2")
    ap.add_argument("--wait-bias", type=float, default=0.0)
    ap.add_argument("--v1", action="store_true", help="train on the first N_V1 features only (old layout; reads both log layouts)")
    ap.add_argument("--base", default=None, help="weights of a trained model: this net learns only the correction on top of it")
    ap.add_argument("--recent", type=float, default=1.0, help="weight of the last log relative to the others")
    a = ap.parse_args(argv)
    X, Y, G, Wt = [], [], [], []
    m = 0
    for li, f in enumerate(a.logs):
        for line in open(f, encoding="utf-8"):
            d = json.loads(line)
            m += 1
            for q in d.get("decisions") or []:
                if a.v1 and len(q["phi"]) >= BQ.N_V1:
                    q["phi"] = q["phi"][:BQ.N_V1]
                elif len(q["phi"]) != BQ.N_PSI:
                    continue
                X.append(q["phi"]); Y.append(q.get(a.target, q["r"])); G.append(m); Wt.append(a.recent if li == len(a.logs) - 1 else 1.0)
    X, Y, G, Wt = np.array(X, np.float32), np.array(Y, np.float32), np.array(G), np.array(Wt, np.float32)
    te = (G * 2654435761 % 10) == 0
    print("decisions %d (wait %.0f %%), matches %d, reward mean %.3f sd %.3f" % (len(Y), 100 * X[:, BQ.N_S].mean(), m, Y.mean(), Y.std()))
    if a.baseline:
        # advantage target: reward minus the value of the situation itself (ridge on the state features and their squares), so the
        # network's capacity goes to what the ACTION changes; the argmax over actions is unaffected by a state-only baseline
        Xs = X[:, :BQ.N_S] if a.v1 else X[:, BQ.STATE_COLS]
        S = np.concatenate([Xs, Xs ** 2, np.ones((len(X), 1), np.float32)], axis=1).astype(np.float64)
        wv = np.linalg.solve(S[~te].T @ S[~te] + 1.0 * np.eye(S.shape[1]), S[~te].T @ Y[~te])
        v = (S @ wv).astype(np.float32)
        print("state baseline R2 (holdout) %.4f" % (1 - ((Y[te] - v[te]) ** 2).sum() / ((Y[te] - Y[~te].mean()) ** 2).sum()))
        Y = Y - v
    base = None
    if a.base:
        d = np.load(a.base)
        base = {k: d[k] for k in d.files if not k.startswith("B_")}
        qb = BQ.forward(base, X)
        print("base R2 (holdout) %.4f" % (1 - ((Y[te] - qb[te]) ** 2).sum() / ((Y[te] - Y[~te].mean()) ** 2).sum()))
        Y = Y - qb
    mu, sd = X[~te].mean(0), X[~te].std(0) + 1e-3
    rng = np.random.default_rng(0)
    sizes = [X.shape[1]] + [int(h) for h in a.hidden.split(",")] + [1]
    P = {}
    for i in range(len(sizes) - 1):
        P["W%d" % i] = (rng.standard_normal((sizes[i], sizes[i + 1])) * np.sqrt(2.0 / sizes[i])).astype(np.float32)
        P["b%d" % i] = np.zeros(sizes[i + 1], np.float32)
    L = len(sizes) - 1
    M = {k: np.zeros_like(v) for k, v in P.items()}
    V = {k: np.zeros_like(v) for k, v in P.items()}
    Xn = (X - mu) / sd
    tr = np.where(~te)[0]
    step = 0
    ybar = float(Y[tr].mean())

    def fwd(xb):
        hs = [xb]
        for i in range(L):
            z = hs[-1] @ P["W%d" % i] + P["b%d" % i]
            hs.append(np.maximum(0.0, z) if i < L - 1 else z)
        return hs

    def r2(idx):
        p = fwd(Xn[idx])[-1][:, 0]
        return 1 - ((Y[idx] - p) ** 2).sum() / ((Y[idx] - ybar) ** 2).sum()
    best, bestP = -9.0, None
    tei = np.where(te)[0]
    for ep in range(a.epochs):
        rng.shuffle(tr)
        lr = a.lr * (0.5 ** (ep // 10))
        for b0 in range(0, len(tr), 256):
            idx = tr[b0:b0 + 256]
            hs = fwd(Xn[idx])
            err = hs[-1][:, 0] - Y[idx]
            g = (np.clip(err, -2.0, 2.0) * Wt[idx] / len(idx))[:, None]         # Huber
            step += 1
            for i in range(L - 1, -1, -1):
                gW = hs[i].T @ g + a.l2 * P["W%d" % i]
                gb = g.sum(0)
                if i > 0:
                    g = (g @ P["W%d" % i].T) * (hs[i] > 0)
                for k, gr in (("W%d" % i, gW), ("b%d" % i, gb)):
                    M[k] = 0.9 * M[k] + 0.1 * gr
                    V[k] = 0.999 * V[k] + 0.001 * gr * gr
                    P[k] -= lr * (M[k] / (1 - 0.9 ** step)) / (np.sqrt(V[k] / (1 - 0.999 ** step)) + 1e-8)
        h = r2(tei)
        if h > best:
            best, bestP = h, {k: v.copy() for k, v in P.items()}
        if ep % 5 == 4 or ep == a.epochs - 1:
            print("epoch %d  train R2 %.4f  holdout R2 %.4f" % (ep + 1, r2(tr[:50000]), r2(np.where(te)[0])))
    P = bestP                                   # the epoch that validated best on the held-out matches
    print("kept holdout R2 %.4f" % best)
    extra = {"B_" + k: v for k, v in (base or {}).items() if k != "wait_bias"}
    np.savez(a.out, **extra, mu=mu, sd=sd, wait_bias=np.float32(a.wait_bias), **P)
    Path(a.out).with_suffix(".json").write_text(json.dumps({"logs": a.logs, "decisions": int(len(Y)), "matches": m,
                                                              "holdout_r2": round(float(r2(np.where(te)[0])), 4)}), encoding="utf-8")
    print("wrote", a.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
