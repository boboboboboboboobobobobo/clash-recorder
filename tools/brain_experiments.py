"""Held-out experiments for the play scorer: which labels / features / losses let the PLAY (not just the board) predict the outcome.

    python tools/brain_experiments.py [labels] [features] [residual] [pairs] [confound] [imitation] [--v1 PATH_TO_OLD_brain_feats.py]

Reads state/brain/rows.jsonl.gz (tools/brain_data.py). Every number is out-of-fold: 5 folds by MATCH, each match predicted by a model that
never saw it. For each target the full model (board + play) is compared with the same network with the play block blanked:
  full / base   correlation with the target on all held-out rows
  gain          full - base, with a bootstrap standard error over matches, and the same gap between two board-only models with different
                seeds ("control"): a gain no larger than the control is noise
  adds          on held-out PLAYS, corr(full - base, target - base). This is positive even with no information (two noisy models differ
                in a way that tracks the baseline's error), so only adds minus its control (pc - pb) means anything
Nothing here touches the game or the shipped weights.
"""
from __future__ import annotations

import importlib.util
import json
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

import brain_data as bd  # noqa: E402
import brain_feats as bf  # noqa: E402
import train_brain as tb  # noqa: E402

KB = json.loads((ROOT / "cards.json").read_text(encoding="utf-8"))
K = 5
GAMMA = 0.5 ** (1 / 10.0)
ONLY = None                      # labels to run (None: all); "quick" on the command line keeps the main ones        # discounted return: damage 10 s from now counts half


def load(v1_path: str | None):
    rows = list(bd.iter_rows())
    X2 = np.stack([bf.features(r["frame"], r["play"], KB) for r in rows])
    X1 = None
    if v1_path:
        spec = importlib.util.spec_from_file_location("brain_feats_v1", v1_path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        X1 = (np.stack([mod.features(r["frame"], r["play"], KB) for r in rows]), 2 * mod.N_LANE + mod.N_GLOBAL)
    M = np.array([r["m"] for r in rows])
    rng = np.random.default_rng(7)
    perm = rng.permutation(int(M.max()) + 1)
    fold = perm[M] % K
    return rows, X2, X1, M, fold


def dmg(r, h, side, lane=None, zero_rev=True):
    k = bd.HORIZONS.index(h)
    tot = 0.0
    for ln in ("left", "right"):
        if lane is not None and ln != lane:
            continue
        tw = ("enemy_" if side == "dealt" else "your_") + ln
        v = r["lab"]["dmg"][tw][k]
        if v is None:
            return None
        tot += 0.0 if (zero_rev and r["lab"]["rev"].get(tw)) else v
    return tot / 1000.0


def lane_a(r):
    if r["play"] is not None:
        return bf.lane_of(r["play"]["x"])
    return bf.board(r["frame"], KB)["hold_lane"]


def targets(rows) -> dict:
    """name -> (n,) array with nan where the label is unavailable."""
    out = {}

    def col(fn):
        v = []
        for r in rows:
            try:
                x = fn(r)
            except (TypeError, KeyError, IndexError):
                x = None
            v.append(np.nan if x is None else float(x))
        return np.array(v)

    def net(r, h, zr=True, lane=None):
        a, b = dmg(r, h, "dealt", lane, zr), dmg(r, h, "taken", lane, zr)
        return None if a is None or b is None else a - b
    out["net12 (misreads kept)"] = col(lambda r: net(r, 12, False))
    out["net12"] = col(lambda r: net(r, 12))
    out["net6"] = col(lambda r: net(r, 6))
    out["net25"] = col(lambda r: net(r, 25))
    out["dealt12"] = col(lambda r: dmg(r, 12, "dealt"))
    out["taken12"] = col(lambda r: dmg(r, 12, "taken"))
    out["net12 play lane"] = col(lambda r: net(r, 12, True, lane_a(r)))
    out["net12 other lane"] = col(lambda r: net(r, 12, True, "right" if lane_a(r) == "left" else "left"))

    def disc(r):
        prev, s = 0.0, 0.0
        for h in bd.HORIZONS:
            d = net(r, h)
            if d is None:
                return None
            s += GAMMA ** h * (d - prev)
            prev = d
        return s
    out["net discounted 30s"] = col(disc)
    out["elixir trade 12s (opp spent - ours)/10"] = col(lambda r: (r["lab"]["el"]["spent_opp12"] - r["lab"]["el"]["spent_ours12"]) / 10.0)

    def lead(r, h):
        e = r["lab"]["el"]
        if None in (e["ours%d" % h], e["opp%d" % h], e["ours0"], e["opp0"]):
            return None
        return ((e["ours%d" % h] - e["opp%d" % h]) - (e["ours0"] - e["opp0"])) / 10.0
    out["elixir lead change 12s /10"] = col(lambda r: lead(r, 12))
    out["net12 + lead change"] = out["net12"] + out["elixir lead change 12s /10"]
    return out


def cv(X, y, W, fold, n_state, epochs=40, seed=0):
    """Out-of-fold predictions for target y (rows with nan are left out): the full model, the board-only model, and a second board-only
    model with another seed (the control: how much two models differ when neither knows the play)."""
    ok = ~np.isnan(y)
    pf, pb, pc = (np.full(len(y), np.nan) for _ in range(3))
    for f in range(K):
        tr, te = ok & (fold != f), ok & (fold == f)
        mu, sd = X[tr].mean(0), X[tr].std(0) + 1e-6
        Xn = ((X - mu) / sd).astype(np.float32)
        Xb = Xn.copy()
        Xb[:, n_state:] = 0.0
        Wn = np.full(int(tr.sum()), np.nan, np.float32)
        yt = y[tr, None].astype(np.float32)
        pf[te] = tb.forward(tb.train(Xn[tr], yt, Wn, seed, epochs), Xn[te])[0][:, 0]
        pb[te] = tb.forward(tb.train(Xb[tr], yt, Wn, seed, epochs), Xb[te])[0][:, 0]
        pc[te] = tb.forward(tb.train(Xb[tr], yt, Wn, seed + 1, epochs), Xb[te])[0][:, 0]
    return pf, pb, pc


def boot_gain(y, a, b, m, n=300, seed=0):
    """Standard error of corr(a, y) - corr(b, y), resampling whole matches."""
    rng = np.random.default_rng(seed)
    ms = np.unique(m)
    by = {k: np.where(m == k)[0] for k in ms}
    out = []
    for _ in range(n):
        idx = np.concatenate([by[k] for k in rng.choice(ms, len(ms))])
        out.append(tb.corr(a[idx], y[idx]) - tb.corr(b[idx], y[idx]))
    return float(np.std(out))


def report(name, y, pf, pb, pc, plays, M):
    ok = ~np.isnan(y) & ~np.isnan(pf)
    p = ok & plays
    g = tb.corr(pf[ok], y[ok]) - tb.corr(pb[ok], y[ok])
    gc = tb.corr(pc[ok], y[ok]) - tb.corr(pb[ok], y[ok])
    se = boot_gain(y[ok], pf[ok], pb[ok], M[ok])
    gp = tb.corr(pf[p], y[p]) - tb.corr(pb[p], y[p])
    print("  %-40s n=%5d  full %.3f  base %.3f  gain %+.3f (se %.3f, control %+.3f)  plays-only gain %+.3f  adds %+.3f vs control %+.3f" % (
        name, ok.sum(), tb.corr(pf[ok], y[ok]), tb.corr(pb[ok], y[ok]), g, se, gc, gp,
        tb.corr((pf - pb)[p], (y - pb)[p]), tb.corr((pc - pb)[p], (y - pb)[p])))


def exp_labels(rows, X, n_state, fold, plays, tag, M, only=None):
    print("== labels (features %s) ==" % tag)
    for name, y in targets(rows).items():
        if only and name not in only:
            continue
        pf, pb, pc = cv(X, y, None, fold, n_state)
        report(name, y, pf, pb, pc, plays, M)


def exp_residual(rows, X, n_state, fold, plays):
    """Fit the board-only model first (cross-fitted inside the training folds), then train board+play on what it missed."""
    print("== residual over the board-only model (net12) ==")
    y = targets(rows)["net12"]
    ok = ~np.isnan(y)
    pr, pbase, prc = np.full(len(y), np.nan), np.full(len(y), np.nan), np.full(len(y), np.nan)
    for f in range(K):
        tr, te = ok & (fold != f), ok & (fold == f)
        mu, sd = X[tr].mean(0), X[tr].std(0) + 1e-6
        Xn = ((X - mu) / sd).astype(np.float32)
        Xb = Xn.copy()
        Xb[:, n_state:] = 0.0
        tri = np.where(tr)[0]
        half = (fold[tri] + f) % 2 == 0
        base_tr = np.zeros(len(tri))
        for h in (True, False):                       # cross-fit: each half's baseline comes from a model trained on the other half
            nb = tb.train(Xb[tri[half != h]], y[tri[half != h], None].astype(np.float32), np.full(int((half != h).sum()), np.nan, np.float32))
            base_tr[half == h] = tb.forward(nb, Xb[tri[half == h]])[0][:, 0]
        nb = tb.train(Xb[tr], y[tr, None].astype(np.float32), np.full(int(tr.sum()), np.nan, np.float32))
        pbase[te] = tb.forward(nb, Xb[te])[0][:, 0]
        nr = tb.train(Xn[tr], (y[tr] - base_tr)[:, None].astype(np.float32), np.full(int(tr.sum()), np.nan, np.float32))
        pr[te] = tb.forward(nr, Xn[te])[0][:, 0]
        nc = tb.train(Xb[tr], (y[tr] - base_tr)[:, None].astype(np.float32), np.full(int(tr.sum()), np.nan, np.float32), 1)
        prc[te] = tb.forward(nc, Xb[te])[0][:, 0]
    p = ok & plays
    print("  residual model vs real residual, held-out plays: corr %+.3f (n=%d); same with the play blanked (control) %+.3f" % (
        tb.corr(pr[p], (y - pbase)[p]), p.sum(), tb.corr(prc[p], (y - pbase)[p])))
    print("  base + residual vs net12, all held-out: %.3f   base alone: %.3f" % (tb.corr((pbase + pr)[ok], y[ok]), tb.corr(pbase[ok], y[ok])))


def _action_key(r):
    p = r["play"]
    return (p["card"], bf.lane_of(p["x"]), bf.zone_of(p["y"]))


def similar_pairs(S, idx, rows, k=4):
    """Pairs (i, j) of plays on the most similar boards (board part of the features, standardised), from different matches, with a
    different play (card, lane or zone)."""
    Z = S[idx]
    out = []
    for c in range(0, len(idx), 1024):
        d = ((Z[c:c + 1024, None, :] - Z[None, :, :]) ** 2).sum(-1)
        for a in range(d.shape[0]):
            i = idx[c + a]
            order = np.argsort(d[a])
            n = 0
            for b in order[1:60]:
                j = idx[b]
                if rows[i]["m"] == rows[j]["m"] or _action_key(rows[i]) == _action_key(rows[j]):
                    continue
                if i < j:
                    out.append((i, j))
                n += 1
                if n >= k:
                    break
    return out


def exp_pairs(rows, X, n_state, fold, plays, target="net12", margin=0.05):
    print("== pairwise ranking between different plays on similar boards (%s, |difference| >= %.0f hp) ==" % (target, 1000 * margin))
    y = targets(rows)[target]
    ok = ~np.isnan(y) & plays
    pf, pb, _ = cv(X, y, None, fold, n_state)
    acc, acc_full, acc_base, n_all = [], [], [], 0
    for f in range(K):
        tr, te = ok & (fold != f), ok & (fold == f)
        mu, sd = X[tr].mean(0), X[tr].std(0) + 1e-6
        Xn = ((X - mu) / sd).astype(np.float32)
        S = Xn[:, :n_state]
        pairs_tr = [(i, j) for i, j in similar_pairs(S, np.where(tr)[0], rows) if abs(y[i] - y[j]) >= margin]
        pairs_te = [(i, j) for i, j in similar_pairs(S, np.where(te)[0], rows) if abs(y[i] - y[j]) >= margin]
        groups = [np.array([i, j]) for i, j in pairs_tr]
        tg = [np.array([1.0, 0.0]) if y[i] > y[j] else np.array([0.0, 1.0]) for i, j in pairs_tr]
        net = tb.train_listwise(Xn, groups, tg, epochs=20)
        s = tb.forward(net, Xn)[0][:, 0]
        for i, j in pairs_te:
            truth = y[i] > y[j]
            acc.append((s[i] > s[j]) == truth)
            acc_full.append((pf[i] > pf[j]) == truth)
            acc_base.append((pb[i] > pb[j]) == truth)
        n_all += len(pairs_tr)
    print("  train pairs %d, held-out pairs %d" % (n_all, len(acc)))
    print("  held-out pair accuracy: ranking net %.1f%%  regression full %.1f%%  board-only %.1f%%  (coin 50%%)" % (
        100 * np.mean(acc), 100 * np.mean(acc_full), 100 * np.mean(acc_base)))
    se = 100 * np.sqrt(0.25 / max(1, len(acc)))
    print("  (one standard error about %.1f points; pairs share rows, so the real error is larger)" % se)


def exp_confound(rows, X, n_state, fold, plays):
    """How much of the play is already fixed by the board: on the most similar board in OTHER matches, did the bot make the same play?"""
    print("== how far the board decides the play (nearest board in another match) ==")
    idx = np.where(plays)[0]
    mu, sd = X.mean(0), X.std(0) + 1e-6
    S = ((X - mu) / sd)[:, :n_state]
    same_card, same_lane, same_zone, same_all = [], [], [], []
    rng = np.random.default_rng(0)
    sample = rng.choice(idx, size=min(2000, len(idx)), replace=False)
    for i in sample:
        d = ((S[idx] - S[i]) ** 2).sum(1)
        for b in np.argsort(d):
            j = idx[b]
            if rows[j]["m"] != rows[i]["m"]:
                break
        a, c = _action_key(rows[i]), _action_key(rows[j])
        same_card.append(a[0] == c[0])
        same_lane.append(a[1] == c[1])
        same_zone.append(a[2] == c[2])
        same_all.append(a == c)
    keys = [_action_key(rows[i]) for i in idx]
    from collections import Counter
    cc, cl, cz, ca = Counter(k[0] for k in keys), Counter(k[1] for k in keys), Counter(k[2] for k in keys), Counter(keys)
    chance = lambda cnt: sum((v / len(keys)) ** 2 for v in cnt.values())
    print("  same card %.1f%% (chance %.1f%%), same lane %.1f%% (%.1f%%), same zone %.1f%% (%.1f%%), same everything %.1f%% (%.1f%%)" % (
        100 * np.mean(same_card), 100 * chance(cc), 100 * np.mean(same_lane), 100 * chance(cl), 100 * np.mean(same_zone), 100 * chance(cz),
        100 * np.mean(same_all), 100 * chance(ca)))


def exp_imitation(rows, X, n_state, fold, plays):
    """Train a scorer to put the bot's own play above the generated alternatives on the same board (brain_options.options_frame)."""
    import brain_options as bo
    print("== imitation: the bot's play vs the generated options (top-1 / top-3 agreement, held-out matches) ==")
    Xs, groups, tg, gfold, matched = [], [], [], [], 0
    n = 0
    for i in np.where(plays)[0]:
        r = rows[i]
        opts = bo.options_frame(r["frame"], KB)
        p = r["play"]
        tile = bo.nearest_option(opts, p)
        if tile is None:
            continue
        matched += 1
        board = bf.board(r["frame"], KB)
        F = np.stack([bf.features(r["frame"], o, KB, board) for o in opts])
        t = np.zeros(len(opts))
        t[tile] = 1.0
        Xs.append(F)
        groups.append(np.arange(n, n + len(opts)))
        tg.append(t)
        gfold.append(fold[i])
        n += len(opts)
    XA = np.concatenate(Xs)
    gfold = np.array(gfold)
    print("  plays with the bot's choice among the options (same card, within %.0f px): %d of %d; mean options per board %.1f" % (
        bo.MATCH_PX, matched, int(plays.sum()), n / max(1, len(groups))))
    top1, top3, rnd1, rnd3 = [], [], [], []
    for f in range(K):
        trg = [g for g, ff in zip(range(len(groups)), gfold) if ff != f]
        teg = [g for g, ff in zip(range(len(groups)), gfold) if ff == f]
        rows_tr = np.concatenate([groups[g] for g in trg])
        mu, sd = XA[rows_tr].mean(0), XA[rows_tr].std(0) + 1e-6
        Xn = ((XA - mu) / sd).astype(np.float32)
        net = tb.train_listwise(Xn, [groups[g] for g in trg], [tg[g] for g in trg], epochs=15)
        s = tb.forward(net, Xn)[0][:, 0]
        for g in teg:
            sc = s[groups[g]]
            order = np.argsort(-sc)
            rank = int(np.where(order == int(np.argmax(tg[g])))[0][0])
            top1.append(rank == 0)
            top3.append(rank < 3)
            rnd1.append(1.0 / len(sc))
            rnd3.append(min(3, len(sc)) / len(sc))
    print("  top-1 %.1f%% (random %.1f%%), top-3 %.1f%% (random %.1f%%)  on %d held-out plays" % (
        100 * np.mean(top1), 100 * np.mean(rnd1), 100 * np.mean(top3), 100 * np.mean(rnd3), len(top1)))


def main(argv) -> int:
    v1 = None
    if "--v1" in argv:
        v1 = argv[argv.index("--v1") + 1]
    global ONLY
    if "quick" in argv:
        ONLY = {"net12", "dealt12", "taken12", "net12 play lane", "net discounted 30s", "elixir trade 12s (opp spent - ours)/10",
                "elixir lead change 12s /10", "net12 + lead change"}
    what = [a for a in argv if not a.startswith("--") and a != v1] or ["labels", "residual", "pairs", "confound"]
    t0 = time.time()
    rows, X2, X1, M, fold = load(v1)
    plays = np.array([r["kind"] != 1 for r in rows])
    kinds = np.array([r["kind"] for r in rows])
    print("rows %d from %d matches: plays %d, holds %d, explore plays %d" % (len(rows), int(M.max()) + 1, int((kinds == 0).sum()),
                                                                             int((kinds == 1).sum()), int((kinds == 2).sum())))
    revs = sum(1 for r in rows for v in r["lab"]["rev"].values() if v)
    print("tower readings whose 12 s low later came back up by %d+ hp (misreads, counted as 0 damage): %d of %d" % (
        bd.REVERT_HP, revs, 4 * len(rows)))
    if "labels" in what and X1 is not None:
        exp_labels(rows, X1[0], X1[1], fold, plays, "v1, %d" % X1[0].shape[1], M, ONLY)
    if "labels" in what or "features" in what:
        exp_labels(rows, X2, bf.N_STATE, fold, plays, "v2, %d" % X2.shape[1], M, ONLY)
    if "residual" in what:
        exp_residual(rows, X2, bf.N_STATE, fold, plays)
    if "pairs" in what:
        exp_pairs(rows, X2, bf.N_STATE, fold, plays, "net12")
        exp_pairs(rows, X2, bf.N_STATE, fold, plays, "net discounted 30s")
    if "confound" in what:
        exp_confound(rows, X2, bf.N_STATE, fold, plays)
    if "imitation" in what:
        exp_imitation(rows, X2, bf.N_STATE, fold, plays)
    if kinds.max() == 2:
        ex = kinds == 2
        print("explore rows: %d (too few for an off-policy test; need hundreds)" % ex.sum())
    print("(%.0f s)" % (time.time() - t0))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
