"""Does training on the OPPONENT's plays (mirrored into our seat, tools/brain_data.py kind 3) make the play matter to the scorer?

    python tools/brain_mirror_exp.py [net12|net25|disc]      # target, default net12

Reads state/brain/rows.jsonl.gz. 5 folds by MATCH (same fold assignment as tools/brain_experiments.py); every number is out-of-fold. For
each training setup (which rows go in, with which weights) the full model (board + play) is compared with the same network with the play
blanked, and a second board-only model with another seed is the control (a gain no larger than the control is noise):
  (a) gain on held-out OUR plays, OPPONENT plays, EXPLORE plays: corr(full) - corr(base), bootstrap se over matches, control; "adds" =
      corr(full - base, real - base) vs the same for the control
  (b) pair accuracy: two different plays on the most similar boards in different held-out matches, real net differs by 50+ hp
  (c) distinct cards among the training plays
  (d) bot's own play among the generated options: mean fraction of options rated above it; and real net of the plays the model rates best
      vs worst (quarters of full - base) on held-out plays
Nothing here touches the game or the shipped weights.
"""
from __future__ import annotations

import sys
import time
from collections import Counter
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

import brain_experiments as be  # noqa: E402
import brain_feats as bf  # noqa: E402
import brain_options as bo  # noqa: E402
import train_brain as tb  # noqa: E402

KB = be.KB
K = be.K
EPOCHS = 40


def setups(kinds, named, win):
    """name -> row weights (0 = left out of training)."""
    own = np.isin(kinds, (0, 1, 2)).astype(float)
    opp = (kinds == 3).astype(float)
    wn = np.nan_to_num(win, nan=0.5)
    play = np.isin(kinds, (0, 2, 3))
    res = np.where(play, 0.5 + wn, 1.0)                       # winners' plays 1.5, losers' 0.5, unknown / holds 1
    return {
        "ours only (before)": own,
        "ours + opponent": own + opp,
        "ours + opponent named only": own + opp * named,
        "ours + opponent winners only": own + opp * (wn > 0.75),
        "ours + opponent, weight by result": (own + opp) * res,
        "opponent only": opp,
    }


def cv(X, y, sw, fold, seed=0):
    ok = ~np.isnan(y)
    pf, pb, pc = (np.full(len(y), np.nan) for _ in range(3))
    nets = []
    for f in range(K):
        tr, te = ok & (fold != f) & (sw > 0), ok & (fold == f)
        mu, sd = X[tr].mean(0), X[tr].std(0) + 1e-6
        Xn = ((X - mu) / sd).astype(np.float32)
        Xb = Xn.copy()
        Xb[:, bf.N_STATE:] = 0.0
        Wn = np.full(int(tr.sum()), np.nan, np.float32)
        yt = y[tr, None].astype(np.float32)
        s = (sw[tr] / sw[tr].mean()).astype(np.float32)
        nf = tb.train(Xn[tr], yt, Wn, seed, EPOCHS, s)
        pf[te] = tb.forward(nf, Xn[te])[0][:, 0]
        pb[te] = tb.forward(tb.train(Xb[tr], yt, Wn, seed, EPOCHS, s), Xb[te])[0][:, 0]
        pc[te] = tb.forward(tb.train(Xb[tr], yt, Wn, seed + 1, EPOCHS, s), Xb[te])[0][:, 0]
        nets.append((nf, mu, sd))
    return pf, pb, pc, nets


def gain_line(tag, y, pf, pb, pc, mask, M):
    ok = mask & ~np.isnan(y) & ~np.isnan(pf)
    if ok.sum() < 5:
        return "    %-9s n=%d (too few)" % (tag, ok.sum())
    g = tb.corr(pf[ok], y[ok]) - tb.corr(pb[ok], y[ok])
    gc = tb.corr(pc[ok], y[ok]) - tb.corr(pb[ok], y[ok])
    se = be.boot_gain(y[ok], pf[ok], pb[ok], M[ok], n=200) if ok.sum() > 50 else float("nan")
    return "    %-9s n=%5d full %.3f base %.3f gain %+.3f (se %.3f, control %+.3f)  adds %+.3f vs control %+.3f" % (
        tag, ok.sum(), tb.corr(pf[ok], y[ok]), tb.corr(pb[ok], y[ok]), g, se, gc,
        tb.corr((pf - pb)[ok], (y - pb)[ok]), tb.corr((pc - pb)[ok], (y - pb)[ok]))


def pair_acc(rows, X, y, pf, pb, fold, mask, margin=0.05):
    """Held-out pairs of different plays on similar boards (other matches, same fold): how often full / base order them right."""
    af, ab = [], []
    for f in range(K):
        idx = np.where(mask & (fold == f) & ~np.isnan(y))[0]
        if len(idx) < 10:
            continue
        mu, sd = X[idx].mean(0), X[idx].std(0) + 1e-6
        S = ((X - mu) / sd)[:, :bf.N_STATE].astype(np.float32)
        for i, j in be.similar_pairs(S, idx, rows):
            if abs(y[i] - y[j]) < margin:
                continue
            t = y[i] > y[j]
            af.append((pf[i] > pf[j]) == t)
            ab.append((pb[i] > pb[j]) == t)
    return (100 * np.mean(af) if af else float("nan")), (100 * np.mean(ab) if ab else float("nan")), len(af)


def own_rank(rows, nets, fold, mask, cache):
    """Mean fraction of generated options the full model rates above the bot's actual play (held-out plays)."""
    out = []
    for i in np.where(mask)[0]:
        if i not in cache:
            r = rows[i]
            opts = [o for o in bo.options_frame(r["frame"], KB, [dict(h, slot=h.get("slot", k)) for k, h in enumerate(r["frame"].get("hand") or [])])]
            board = bf.board(r["frame"], KB)
            cache[i] = np.stack([bf.features(r["frame"], o, KB, board) for o in opts + [r["play"]]])
        F = cache[i]
        net, mu, sd = nets[fold[i]]
        s = tb.forward(net, ((F - mu) / sd).astype(np.float32))[0][:, 0]
        out.append(float((s[:-1] > s[-1]).mean()))
    return float(np.mean(out)) if out else float("nan")


def main(argv) -> int:
    t0 = time.time()
    rows = list(be.bd.iter_rows())
    tname = (argv or ["net12"])[0]
    tg = be.targets(rows)
    y = {"net12": tg["net12"], "net25": tg["net25"], "disc": tg["net discounted 30s"]}[tname]
    X = np.stack([bf.features(r["frame"], r["play"], KB) for r in rows]).astype(np.float32)
    M = np.array([r["m"] for r in rows])
    fold = np.random.default_rng(7).permutation(int(M.max()) + 1)[M] % K
    kinds = np.array([r["kind"] for r in rows])
    named = np.array([1.0 if r.get("named", True) else 0.0 for r in rows])
    win = np.array([np.nan if r.get("win") is None else float(r["win"]) for r in rows])
    print("target %s; rows %d from %d matches: our plays %d, holds %d, explore %d, opponent plays %d (named %d)" % (
        tname, len(rows), len(set(M.tolist())), (kinds == 0).sum(), (kinds == 1).sum(), (kinds == 2).sum(), (kinds == 3).sum(),
        int(((kinds == 3) & (named > 0)).sum())))
    cards_own = Counter(r["play"]["card"] for r, k in zip(rows, kinds) if k in (0, 2) and r["play"]["card"])
    cards_opp = Counter(r["play"]["card"] for r, k in zip(rows, kinds) if k == 3 and r["play"]["card"])
    print("(c) distinct cards in training plays: ours %d, opponent %d, together %d (new from the opponent: %d)" % (
        len(cards_own), len(cards_opp), len(set(cards_own) | set(cards_opp)), len(set(cards_opp) - set(cards_own))))
    print("    opponent cards:", ", ".join("%s %d" % kv for kv in cards_opp.most_common()))
    ours, opp, exp = kinds == 0, kinds == 3, kinds == 2
    cache: dict = {}
    sample = np.zeros(len(rows), bool)
    rng = np.random.default_rng(3)
    sample[rng.choice(np.where(ours)[0], size=min(1500, int(ours.sum())), replace=False)] = True
    for name, sw in setups(kinds, named, win).items():
        pf, pb, pc, nets = cv(X, y, sw, fold)
        print("== %s (train rows %d) ==" % (name, int((sw > 0).sum())))
        print("  (a)")
        for tag, m in (("ours", ours), ("opponent", opp), ("explore", exp)):
            print(gain_line(tag, y, pf, pb, pc, m, M))
        for tag, m in (("ours", ours), ("opponent", opp)):
            a, b, n = pair_acc(rows, X, y, pf, pb, fold, m)
            print("  (b) pairs %-8s n=%4d  full %.1f%%  board-only %.1f%%" % (tag, n, a, b))
        ok = ours & ~np.isnan(y)
        adv = (pf - pb)[ok]
        q = np.quantile(adv, [0.25, 0.75])
        print("  (d) our plays the model rates best quarter: real net %+.0f hp, worst quarter %+.0f hp (spread %+.0f)" % (
            1000 * y[ok][adv >= q[1]].mean(), 1000 * y[ok][adv <= q[0]].mean(),
            1000 * (y[ok][adv >= q[1]].mean() - y[ok][adv <= q[0]].mean())))
        print("      options rated above the bot's own play: %.1f%% (1500 held-out plays)" % (100 * own_rank(rows, nets, fold, sample, cache)))
        sys.stdout.flush()
    print("(%.0f s)" % (time.time() - t0))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
