"""Train the spot net (where a chosen troop or building goes) on the rollouts of tools/spot_rollouts.py. Numpy only, offline.

    python tools/train_spot.py [--folder state/rl/spot/labels] [--out state/rl/spot/spot.npz]

Value of a spot = win probability after each rollout horizon (a win model fitted here on the main matches' own states and results; the real
result once the rollout ended the match), averaged. Target = value - mean value of the board's spots. The net is an ensemble; every number
called held-out is K-fold cross-validated over match seeds. Gain = value of the chosen spot - value of the spot the live placement chose.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np

sys.path[:0] = [str(Path(__file__).resolve().parent.parent), str(Path(__file__).resolve().parent)]
import brain_q as q  # noqa: E402
import train_vwin as vw  # noqa: E402
from train_place2 import MLP  # noqa: E402

N_OUT = 5


def read(folder) -> dict:
    X, Y, own, board, seed, VS, VR, VG, card, res = [], [], [], [], [], [], [], [], [], []
    nb = 0
    for path in sorted(Path(folder).glob("[0-9]*_*.npz")):
        if path.name.endswith(".tmp.npz"):
            continue
        with np.load(path) as f:
            s = int(path.stem.split("_")[0])
            X.append(f["x"])
            Y.append(f["y"])
            own.append(f["own"])
            board.append(f["board"] + nb)
            nb += len(f["card"])
            seed.append(np.full(len(f["board"]), s))
            card.extend(f["card"][f["board"]])
            VS.append(f["vs"])
            r = (float(f["result"]) + 1) / 2
            VR.append(np.full(len(f["vs"]), r, np.float32))
            VG.append(np.full(len(f["vs"]), s))
            res.append((int(f["up"]), r))
    return {"x": np.concatenate(X), "y": np.concatenate(Y), "own": np.concatenate(own) > 0, "b": np.concatenate(board), "seed": np.concatenate(seed),
            "card": np.array(card), "vs": np.concatenate(VS), "vr": np.concatenate(VR), "vg": np.concatenate(VG), "res": np.array(res)}


def values(net, y) -> np.ndarray:
    k = N_OUT + q.N_S
    n = (y.shape[1] - 2) // k
    v = np.stack([vw.predict(net, y[:, h * k + N_OUT:(h + 1) * k]) for h in range(n)], 1)
    e = y[:, -2] > .5
    v[e, -1] = (y[e, -1] + 1) / 2
    return v.mean(1)


def centred(v, b) -> np.ndarray:
    n = np.bincount(b)
    return v - (np.bincount(b, v) / np.maximum(n, 1))[b]


def train(x, t, b, hidden, epochs, wd, seed, lr=1e-3) -> dict:
    rng = np.random.default_rng(seed)
    mu, sd = x.mean(0), x.std(0) + 1e-3
    z = ((x - mu) / sd).astype(np.float32).clip(-6, 6)
    scale = t.std()
    net = MLP(x.shape[1], hidden, rng)
    ids = np.unique(b)
    rows = {i: r for i, r in zip(*_groups(b))}
    for ep in range(epochs):
        rng.shuffle(ids)
        for k in range(0, len(ids), 64):
            r = np.concatenate([rows[i] for i in ids[k:k + 64]])
            zz = z[r] * (rng.random(z[r].shape) > .1) if hidden else z[r]
            p, hs = net.fwd(zz)
            bb = np.unique(b[r], return_inverse=True)[1]
            e = centred(p, bb) - t[r] / scale
            net.step(hs, (centred(e, bb) / len(r)).astype(np.float32), lr * .5 ** (2 * ep / epochs), wd)
    return {"W": net.W, "b": net.b, "mu": mu, "sd": sd}


def _groups(b):
    o = np.argsort(b, kind="stable")
    u, i = np.unique(b[o], return_index=True)
    return u, np.split(o, i[1:])


def score(nets, x) -> np.ndarray:
    out = 0
    for n in nets:
        h = ((x - n["mu"]) / n["sd"]).clip(-6, 6)
        for i, (w, bb) in enumerate(zip(n["W"], n["b"])):
            h = h @ w + bb
            if i < len(n["W"]) - 1:
                h = np.maximum(h, 0)
        out = out + h[:, 0] / len(nets)
    return out


def pack(nets, n_feats: int, pre: str) -> dict:
    out = {pre + "n_nets": len(nets), pre + "n_layers": len(nets[0]["W"]), pre + "n_feats": n_feats}
    for k, n in enumerate(nets):
        out.update({f"{pre}{k}_mu": n["mu"], f"{pre}{k}_sd": n["sd"]})
        for i, (w, bb) in enumerate(zip(n["W"], n["b"])):
            out.update({f"{pre}{k}_W{i}": w, f"{pre}{k}_b{i}": bb})
    return out


def gain(d, v, s, margin=0.0) -> np.ndarray:
    """Per board: value of the highest-scored spot minus value of the live spot; the live spot stays unless beaten by `margin`."""
    g = []
    for r in _groups(d["b"])[1]:
        o = r[d["own"][r]][0]
        j = r[np.argmax(s[r])]
        g.append(v[j] - v[o] if s[j] > s[o] + margin else 0.0)
    return np.array(g)


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--folder", default="state/rl/spot/labels")
    p.add_argument("--out", type=Path, default=Path("state/rl/spot/spot.npz"))
    p.add_argument("--base", type=Path, default=q.WEIGHTS, help="brain_q weights the spot net is added to")
    p.add_argument("--only", help="train this recipe instead of the best held-out one")
    p.add_argument("--target", default="outcome", choices=("outcome", "win"), help="outcome: tools/train_decide.py outcome(), the target checked against full matches")
    p.add_argument("--folds", type=int, default=5)
    p.add_argument("--fast", action="store_true", help="report only")
    args = p.parse_args()
    d = read(args.folder)
    for up in range(4):
        r = d["res"][d["res"][:, 0] == up, 1]
        print("opponents +%d levels: live model wins %.1f %% of %d matches" % (up, 100 * r.mean() if len(r) else 0, len(r)))
    held = d["vg"] % 10 == 0
    vnet, loss, _ = vw.fit(d["vs"], d["vr"], held)
    print("win model: held-out log loss %.3f, AUC %.3f" % (loss, vw.auc(vw.predict(vnet, d["vs"][held]), d["vr"][held])))
    if args.target == "outcome":
        from train_decide import outcome
        v = outcome(d["y"])
    else:
        v = values(vnet, d["y"])
    t = centred(v, d["b"])
    nb = d["b"].max() + 1
    print("boards", nb, "rows", len(v), "| spread of a spot's value %.3f" % t.std(), "| live spot vs the board's average %+.4f" % t[d["own"]].mean())
    sim = d["x"][:, -q_extra()]
    se = lambda g: g.std() / len(g) ** .5  # noqa: E731
    g = gain(d, v, sim)
    print("highest short-simulation margin among the sampled spots: gain %+.4f +- %.4f" % (g.mean(), se(g)))
    fold = d["seed"] % args.folds
    best = None
    for name, hidden, epochs, wd in (("linear", (), 30, 1e-3), ("net 32", (32,), 15, 1e-3), ("net 64-32", (64, 32), 15, 3e-3), ("net 64-32 long", (64, 32), 30, 1e-2)):
        if args.only and name != args.only:
            continue
        s = np.zeros(len(v))
        for k in range(args.folds):
            tr = fold != k
            nets = [train(d["x"][tr], t[tr], d["b"][tr], hidden, epochs, wd, i) for i in range(3)]
            s[~tr] = score(nets, d["x"][~tr])
        c = np.corrcoef(centred(s, d["b"]), t)[0, 1]
        for margin in (0.0, .1, .2):
            g = gain(d, v, s, margin)
            print("held-out %-15s margin %.1f: gain %+.4f +- %.4f | moves %2.0f %% | correlation %.3f" % (name, margin, g.mean(), se(g), 100 * (g != 0).mean(), c), flush=True)
            if margin == 0.0 and (best is None or g.mean() > best[0]):
                best = (g.mean(), name, hidden, epochs, wd)
    if args.fast:
        return
    _, name, hidden, epochs, wd = best
    nets = [train(d["x"], t, d["b"], hidden, epochs, wd, i) for i in range(5)]
    out = pack(nets, d["x"].shape[1], "S_")
    with np.load(args.base) as f:            # one file: the decision model with this spot net
        out.update({k: f[k] for k in f.files if not k.startswith("S_")})
    np.savez(args.out, **out)
    print("wrote", args.out, name)


def q_extra() -> int:
    import brain_policy
    return brain_policy.N_SPOT_X


if __name__ == "__main__":
    main()
