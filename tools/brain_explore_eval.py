"""Held-out check on the EXPLORE plays: does the scorer's predicted advantage of the explore play over the advisor's original choice go
with what really happened?

    python tools/brain_explore_eval.py [--seeds 3]     # reads state/brain/rows.jsonl.gz, writes state/brain/eval.json

5 folds by MATCH (fold = permutation(seed 7) as tools/brain_experiments.py / brain_mirror_exp.py); every number is out-of-fold.
Training rows: ours (plays, holds, explore) + the opponent's NAMED plays (the tools/train_brain.py default); target net12 (thousands of hp
dealt - taken in 12 s, misread towers 0).
  pred_adv = full(explore play) - full(original play), same board, mean over --seeds full models (their spread = the model's uncertainty)
  real     = real net12 after the explore play - board-only model's expectation on that board (the original play was never played, so
             "how much better than the board predicted" stands in for "better than the original")
Reports corr(pred_adv, real) with a match-bootstrap 95% interval and a permutation p, and the pair accuracy sign(pred_adv) == sign(real)
with a Wilson 95% interval, plus the general held-out numbers (full vs board-only vs a board-only seed control). Also prints the same
pairs scored by a board-only control model with another seed (its pred_adv is 0 by construction, so the control there is a label shuffle).
Nothing here touches the game or the shipped weights.
"""
from __future__ import annotations

import json
import math
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

import brain_experiments as be  # noqa: E402
import brain_feats as bf  # noqa: E402
import train_brain as tb  # noqa: E402

KB = be.KB
K = be.K
EPOCHS = 40
OUT = ROOT / "state" / "brain" / "eval.json"
MARGIN = 0.05                 # pairs whose real residual is within 50 hp of zero say nothing about the sign


def wilson(k: int, n: int, z: float = 1.96) -> tuple:
    if n == 0:
        return float("nan"), float("nan")
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return c - h, c + h


def boot_corr(a, b, m, n=2000, seed=0) -> tuple:
    rng = np.random.default_rng(seed)
    ms = np.unique(m)
    by = {k: np.where(m == k)[0] for k in ms}
    out = []
    for _ in range(n):
        idx = np.concatenate([by[k] for k in rng.choice(ms, len(ms))])
        if len(idx) > 3:
            out.append(tb.corr(a[idx], b[idx]))
    return float(np.quantile(out, 0.025)), float(np.quantile(out, 0.975))


def perm_p(a, b, n=5000, seed=1) -> float:
    rng = np.random.default_rng(seed)
    c0 = tb.corr(a, b)
    return float(np.mean([tb.corr(a, rng.permutation(b)) >= c0 for _ in range(n)]))


def main(argv) -> int:
    t0 = time.time()
    seeds = int(argv[argv.index("--seeds") + 1]) if "--seeds" in argv else 3
    rows = list(be.bd.iter_rows())
    y = be.targets(rows)["net12"]
    kinds = np.array([r["kind"] for r in rows])
    named = np.array([1.0 if r.get("named", True) else 0.0 for r in rows])
    M = np.array([r["m"] for r in rows])
    fold = np.random.default_rng(7).permutation(int(M.max()) + 1)[M] % K
    X = np.stack([bf.features(r["frame"], r["play"], KB) for r in rows]).astype(np.float32)
    ex = np.where((kinds == 2) & ~np.isnan(y) & np.array([bool(r.get("orig")) for r in rows]))[0]
    XO = np.stack([bf.features(rows[i]["frame"], rows[i]["orig"], KB) for i in ex]).astype(np.float32) if len(ex) else np.zeros((0, X.shape[1]), np.float32)
    sw = (np.isin(kinds, (0, 1, 2)) | ((kinds == 3) & (named > 0))).astype(float)
    ok = ~np.isnan(y)
    pf = np.full((seeds, len(y)), np.nan)
    po = np.full((seeds, len(ex)), np.nan)
    pb, pc = np.full(len(y), np.nan), np.full(len(y), np.nan)
    for f in range(K):
        tr, te = ok & (fold != f) & (sw > 0), ok & (fold == f)
        mu, sd = X[tr].mean(0), X[tr].std(0) + 1e-6
        Xn = ((X - mu) / sd).astype(np.float32)
        Xb = Xn.copy()
        Xb[:, bf.N_STATE:] = 0.0
        XOn = ((XO - mu) / sd).astype(np.float32)
        Wn = np.full(int(tr.sum()), np.nan, np.float32)
        yt = y[tr, None].astype(np.float32)
        ef = fold[ex] == f
        for s in range(seeds):
            net = tb.train(Xn[tr], yt, Wn, s, EPOCHS)
            pf[s, te] = tb.forward(net, Xn[te])[0][:, 0]
            if ef.any():
                po[s, ef] = tb.forward(net, XOn[ef])[0][:, 0]
        pb[te] = tb.forward(tb.train(Xb[tr], yt, Wn, 0, EPOCHS), Xb[te])[0][:, 0]
        pc[te] = tb.forward(tb.train(Xb[tr], yt, Wn, 1, EPOCHS), Xb[te])[0][:, 0]
        print("fold %d done (%.0f s)" % (f, time.time() - t0))
        sys.stdout.flush()
    pfm = pf.mean(0)
    res = {"time": time.strftime("%Y-%m-%d %H:%M"), "seeds": seeds, "rows": int(len(rows)), "matches": int(len(set(M.tolist()))),
           "explore_rows": int((kinds == 2).sum())}
    ours = (kinds == 0) & ok
    gen = {}
    p0 = pf[0]          # ONE seed, like the base and the control: a seed-average would win by averaging alone (2026-12-08 first run)
    for tag, m in (("ours", ours), ("all_ours_kinds", np.isin(kinds, (0, 1, 2)) & ok)):
        gen[tag] = {"n": int(m.sum()), "full": round(tb.corr(p0[m], y[m]), 4), "full_ensemble": round(tb.corr(pfm[m], y[m]), 4),
                    "base": round(tb.corr(pb[m], y[m]), 4), "control": round(tb.corr(pc[m], y[m]), 4),
                    "adds": round(tb.corr((p0 - pb)[m], (y - pb)[m]), 4), "adds_control": round(tb.corr((pc - pb)[m], (y - pb)[m]), 4)}
        print("held-out %-15s n=%5d  corr full %.3f (seed avg %.3f)  board-only %.3f  control %.3f  | adds %+.3f vs control %+.3f" % (
            tag, gen[tag]["n"], gen[tag]["full"], gen[tag]["full_ensemble"], gen[tag]["base"], gen[tag]["control"], gen[tag]["adds"],
            gen[tag]["adds_control"]))
    res["general"] = gen
    res["seed_spread_full"] = round(float(np.nanmean(pf[:, ours].std(0))), 4) if seeds > 1 else None
    if len(ex):
        adv_s = pf[:, ex] - po                       # (seeds, n)
        adv = adv_s.mean(0)
        unc = adv_s.std(0) if seeds > 1 else np.zeros(len(ex))
        real = y[ex] - pb[ex]
        mm = M[ex]
        c = tb.corr(adv, real)
        lo, hi = boot_corr(adv, real, mm) if len(ex) > 4 else (float("nan"), float("nan"))
        p = perm_p(adv, real) if len(ex) > 4 else float("nan")
        hit = np.sign(adv) == np.sign(real)
        big = np.abs(real) >= MARGIN
        k1, n1 = int(hit.sum()), len(ex)
        k2, n2 = int(hit[big].sum()), int(big.sum())
        w1, w2 = wilson(k1, n1), wilson(k2, n2)
        print("explore pairs n=%d (matches %d; card %d, lane %d; original logged %d, rebuilt %d)" % (
            n1, len(set(mm.tolist())), sum(rows[i]["explore"] == "card" for i in ex), sum(rows[i]["explore"] == "lane" for i in ex),
            sum(rows[i]["orig"].get("src") == "logged" for i in ex), sum(rows[i]["orig"].get("src") != "logged" for i in ex)))
        print("  predicted advantage (explore - original): mean %+.0f hp, seed spread %.0f hp" % (1000 * adv.mean(), 1000 * unc.mean()))
        print("  real net12 minus board expectation:       mean %+.0f hp" % (1000 * real.mean()))
        print("  corr(pred_adv, real) %+.3f  95%% CI [%+.3f, %+.3f] (match bootstrap)  permutation p=%.3f" % (c, lo, hi, p))
        print("  sign agreement all pairs %d/%d = %.0f%%  Wilson 95%% [%.0f%%, %.0f%%]" % (k1, n1, 100 * k1 / n1, 100 * w1[0], 100 * w1[1]))
        if n2:
            print("  sign agreement |real| >= %d hp %d/%d = %.0f%%  Wilson 95%% [%.0f%%, %.0f%%]" % (
                1000 * MARGIN, k2, n2, 100 * k2 / n2, 100 * w2[0], 100 * w2[1]))
        res["explore"] = {"n": n1, "corr": round(c, 4), "corr_ci": [round(lo, 4), round(hi, 4)], "perm_p": round(p, 4),
                          "acc": round(k1 / n1, 4), "acc_ci": [round(w1[0], 4), round(w1[1], 4)],
                          "n_big": n2, "acc_big": round(k2 / n2, 4) if n2 else None,
                          "acc_big_ci": [round(w2[0], 4), round(w2[1], 4)] if n2 else None,
                          "mean_pred_adv": round(float(adv.mean()), 4), "mean_real": round(float(real.mean()), 4)}
    else:
        print("no explore pairs with a known original play")
        res["explore"] = {"n": 0}
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(res, indent=1), encoding="utf-8")
    print("wrote", OUT.relative_to(ROOT), "(%.0f s)" % (time.time() - t0))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
