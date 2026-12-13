"""Train brain_place2 (learned placement over the legal grid) on the crsim tile labels of tools/place2_data.py. Numpy only.

    python tools/train_place2.py [--epochs 30] [--hidden 96] [--tau 0.5] [--out data/brain/place2.npz]

Split by match: the last HOLDOUT share of match names (time order) is held out; state/brain/place2_labels_recent70.pkl (matches the bot
played after the defense round) is a second held-out set. Per sample the net sees TILES_PER tiles (the TOP_K best by the label and random
others) and is trained listwise: cross-entropy between softmax(score) and softmax(margin / tau), plus REG x squared error to the centred
margin. Held-out report on ALL legal tiles of each sample, regret = best margin - margin of the chosen tile (elixir, lower is better):
  learned   the net's argmax
  menu      the best of the fixed menu spots (brain_options TROOP_SPOTS that the card may use), chosen WITH the true label: an upper bound
            of any chooser restricted to the menu
  random    a uniformly random legal tile (mean)
"""
from __future__ import annotations

import argparse
import json
import math
import pickle
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tools")]

import brain_feats as bf  # noqa: E402
import brain_options as bo  # noqa: E402
import brain_place2 as P2  # noqa: E402
from clash_recorder import tiles as T  # noqa: E402

HOLDOUT = 0.15
import os
TILES_PER, TOP_K = int(os.environ.get("P2_TILES", 48)), int(os.environ.get("P2_TOPK", 12))
REG = 0.05


def load_set(labels_path: Path, cache_path: Path) -> list:
    labels = pickle.load(open(labels_path, "rb"))
    cache = pickle.load(open(cache_path, "rb"))
    out = []
    for m in cache["matches"]:
        for i, card, tiles, mg in labels.get(m["name"], []):
            ok = np.isfinite(mg)
            if ok.sum() < 20:
                continue
            out.append({"match": m["name"], "state": m["states"][i], "card": card, "tiles": tiles, "m": mg})
    return out


def menu_idx(sample: dict, kb: dict) -> list:
    """Indices (into sample tiles) of the fixed menu spots this card may use."""
    fr = bf.frame_from_state(sample["state"])
    opts = [o for o in bo.options_frame(fr, kb, [{"card": sample["card"], "cost": 0.01, "slot": 0}]) if o is not None]
    idx = {t: k for k, t in enumerate(sample["tiles"])}
    out = []
    for o in opts:
        c, r = T.ref_to_tile(o["x"], o["y"])
        k = idx.get((int(round(c)), int(round(r))))
        if k is not None:
            out.append(k)
    return sorted(set(out))


def build_train(samples: list, kb: dict, rng) -> tuple:
    X, Y, G = [], [], []
    for g, s in enumerate(samples):
        m = s["m"]
        ok = np.where(np.isfinite(m))[0]
        top = ok[np.argsort(-m[ok])[:TOP_K]]
        rest = np.setdiff1d(ok, top)
        pick = np.concatenate([top, rng.choice(rest, size=min(len(rest), TILES_PER - len(top)), replace=False)])
        fr = bf.frame_from_state(s["state"])
        X.append(P2.features(fr, s["card"], [s["tiles"][k] for k in pick], kb))
        Y.append(m[pick])
        G.append(np.full(len(pick), g))
    return X, Y


class MLP:
    def __init__(self, n_in, hidden, rng):
        sizes = [n_in] + list(hidden) + [1]
        self.W = [rng.normal(0, math.sqrt(2.0 / a), (a, b)).astype(np.float32) for a, b in zip(sizes[:-1], sizes[1:])]
        self.b = [np.zeros(b, np.float32) for b in sizes[1:]]
        self.m = [np.zeros_like(p) for p in self.W + self.b]
        self.v = [np.zeros_like(p) for p in self.W + self.b]
        self.t = 0

    def fwd(self, X):
        hs = [X]
        h = X
        for i, (w, b) in enumerate(zip(self.W, self.b)):
            h = h @ w + b
            if i < len(self.W) - 1:
                h = np.maximum(h, 0.0)
            hs.append(h)
        return h[:, 0], hs

    def step(self, hs, dout, lr, wd=1e-5):
        grads_W, grads_b = [], []
        d = dout[:, None]
        for i in range(len(self.W) - 1, -1, -1):
            grads_W.append(hs[i].T @ d + wd * self.W[i])
            grads_b.append(d.sum(0))
            if i > 0:
                d = (d @ self.W[i].T) * (hs[i] > 0)
        grads = list(reversed(grads_W)) + list(reversed(grads_b))
        self.t += 1
        params = self.W + self.b
        for k, (p, g) in enumerate(zip(params, grads)):
            self.m[k] = 0.9 * self.m[k] + 0.1 * g
            self.v[k] = 0.999 * self.v[k] + 0.001 * g * g
            mh = self.m[k] / (1 - 0.9 ** self.t)
            vh = self.v[k] / (1 - 0.999 ** self.t)
            p -= lr * mh / (np.sqrt(vh) + 1e-8)


def evaluate(net_d: dict, samples: list, kb: dict, with_menu: bool = True) -> dict:
    reg_l, reg_m, reg_r, top1 = [], [], [], []
    for s in samples:
        m = s["m"]
        ok = np.isfinite(m)
        fr = bf.frame_from_state(s["state"])
        sc = P2.forward(net_d, P2.features(fr, s["card"], s["tiles"], kb))
        sc[~ok] = -1e9
        best = np.nanmax(m)
        j = int(sc.argmax())
        reg_l.append(best - m[j])
        reg_r.append(best - np.nanmean(m))
        top1.append(m[j] >= best - 0.25)
        if with_menu:
            mi = [k for k in menu_idx(s, kb) if ok[k]]
            if mi:
                reg_m.append(best - max(m[k] for k in mi))
    r = {"n": len(samples), "learned": round(float(np.mean(reg_l)), 3), "random": round(float(np.mean(reg_r)), 3),
         "learned_within_0.25": round(float(np.mean(top1)), 3)}
    if reg_m:
        r["menu_oracle"] = round(float(np.mean(reg_m)), 3)
        r["menu_n"] = len(reg_m)
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--epochs", type=int, default=30)
    ap.add_argument("--hidden", default="96,96")
    ap.add_argument("--tau", type=float, default=0.5)
    ap.add_argument("--lr", type=float, default=1e-3)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--all", action="store_true", help="train on every match (no holdout; the recent70 set stays held out)")
    ap.add_argument("--no-alt", action="store_true", help="ignore state/brain/place2_labels_alt.pkl (alternate-card samples)")
    ap.add_argument("--out", default=str(ROOT / "data" / "brain" / "place2.npz"))
    a = ap.parse_args(argv)
    kb = json.loads((ROOT / "cards.json").read_text(encoding="utf-8"))
    rng = np.random.default_rng(a.seed)
    t0 = time.time()
    data = load_set(ROOT / "state" / "brain" / "place2_labels.pkl", ROOT / "state" / "brain" / "policy_cache.pkl")
    recent = load_set(ROOT / "state" / "brain" / "place2_labels_recent70.pkl", ROOT / "state" / "brain" / "policy_cache_recent70.pkl")
    names = sorted({s["match"] for s in data})
    cut = names[int(len(names) * (1 - HOLDOUT))]
    recent_names = {s["match"] for s in recent}
    alt_p = ROOT / "state" / "brain" / "place2_labels_alt.pkl"
    alt = load_set(alt_p, ROOT / "state" / "brain" / "policy_cache.pkl") if (alt_p.exists() and not a.no_alt) else []
    train = [s for s in data + alt if (a.all or s["match"] < cut) and s["match"] not in recent_names]
    hold = [s for s in data if s["match"] >= cut and s["match"] not in recent_names] if not a.all else []
    print("samples train %d  holdout %d  recent %d  (%.0fs)" % (len(train), len(hold), len(recent), time.time() - t0), flush=True)
    Xs, Ys = build_train(train, kb, rng)
    Xall = np.concatenate(Xs)
    mu, sd = Xall.mean(0), Xall.std(0) + 1e-3
    Xs = [((x - mu) / sd).astype(np.float32) for x in Xs]
    print("features built (%.0fs) %s" % (time.time() - t0, Xall.shape), flush=True)
    hidden = [int(h) for h in a.hidden.split(",")]
    net = MLP(P2.N_FEATS, hidden, rng)
    G = len(Xs)
    for ep in range(a.epochs):
        order = rng.permutation(G)
        tot = 0.0
        for k0 in range(0, G, 32):
            idx = order[k0:k0 + 32]
            X = np.concatenate([Xs[i] for i in idx])
            sizes = [len(Xs[i]) for i in idx]
            s, hs = net.fwd(X)
            d = np.zeros_like(s)
            p0 = 0
            for i, n in zip(idx, sizes):
                y = Ys[i]
                ss = s[p0:p0 + n]
                q = np.exp((ss - ss.max()))
                q /= q.sum()
                t = np.exp((y - y.max()) / a.tau)
                t /= t.sum()
                d[p0:p0 + n] = (q - t) + REG * 2.0 * ((ss - ss.mean()) - (y - y.mean())) / n
                tot += float(-(t * np.log(q + 1e-12)).sum())
                p0 += n
            net.step(hs, d / len(idx), a.lr)
        lr_note = ""
        if ep in (a.epochs // 2, (3 * a.epochs) // 4):
            a.lr *= 0.3
            lr_note = " lr -> %.1e" % a.lr
        if (ep + 1) % 5 == 0 or ep == 0:
            nd = {"W": net.W, "b": net.b, "mu": mu, "sd": sd}
            msg = "ep %d loss %.4f" % (ep + 1, tot / G)
            if hold:
                msg += "  holdout %s" % evaluate(nd, hold[::4], kb, with_menu=False)
            print(msg + lr_note + "  (%.0fs)" % (time.time() - t0), flush=True)
    nd = {"W": net.W, "b": net.b, "mu": mu, "sd": sd}
    P2.save(Path(a.out), net.W, net.b, mu, sd)
    res = {"recent": evaluate(nd, recent, kb)}
    if hold:
        res["holdout"] = evaluate(nd, hold, kb)
    print(json.dumps(res, indent=1))
    Path(a.out).with_suffix(".eval.json").write_text(json.dumps(res, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
