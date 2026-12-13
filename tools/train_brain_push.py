"""Train and evaluate the push-timing evaluator (brain_push) on held-out matches.

    python tools/train_brain_push.py      # needs state/brain/push_moments.jsonl.gz (tools/brain_push_data.py)

Out of fold (5 folds split by match, seeds 0-2):
  * learned - brain_push features (board + push action) with ridge + boosted stumps (net target), ridge for taken / win
  * ridge   - same features, ridge only
  * board   - board features only (knows nothing about the decision)
  * flag    - board features + the push flag only (a fixed push bonus, no "when")
  * rules   - the rules' own choice: every push ranked above every hold (constant)
Pair accuracy: a push moment and a hold moment in similar states (elixir bucket, double elixir, threat on our side, crowns sign) whose
20 s net tower damage differs by >= PAIR_MIN_HP: does the method order them the way the towers did? Same for taken and for match result.
Decision split: per held-out moment the model's predicted push-minus-hold gain (for holds: the best lane with the affordable win condition,
no support); actual outcomes of moments where it says push vs hold. Writes data/brain/push.npz (fit on every moment).
"""
from __future__ import annotations

import collections
import gzip
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import brain_push as bp  # noqa: E402

SRC = ROOT / "state" / "brain" / "push_moments.jsonl.gz"
SEEDS = (0, 1, 2)
FOLDS = 5
PAIR_MIN_HP = 100.0
MAX_PAIRS = 40000


def counterfactual(m: dict, kb) -> dict:
    """For a hold: the push the model would consider (affordable win condition in hand, the lane with the weaker enemy tower)."""
    fr = m["frame"]
    el = fr.get("elixir") or 0.0
    c = [h["card"] for h in fr.get("hand") or [] if bp.is_wc(h["card"], kb) and bp.bdf.prof(h["card"], kb)["cost"] <= el + 1e-6][0]
    tw = fr.get("towers") or {}
    ln = "left" if (tw.get("enemy_left") or 1.0) <= (tw.get("enemy_right") or 1.0) else "right"
    x, y = bp.push_spot(c, ln, kb)
    return {"card": c, "x": x, "y": y, "support": None}


def load(kb):
    M = [json.loads(l) for l in gzip.open(SRC, "rt", encoding="utf-8")]
    X = np.stack([bp.features(m["frame"], m["push"], kb) for m in M])
    Xh = np.stack([bp.features(m["frame"], None, kb) for m in M])                       # same moment as a hold
    Xp = np.stack([bp.features(m["frame"], m["push"] or counterfactual(m, kb), kb) for m in M])   # same moment as a push
    win = np.array([np.nan if m["win"] is None else m["win"] for m in M])
    Y = np.column_stack([[m["net"] / 1000.0 for m in M], [m["taken"] / 1000.0 for m in M], np.where(np.isnan(win), 0.5, win)])
    return M, X, Xh, Xp, Y, win


def bucket(m: dict, X: np.ndarray) -> tuple:
    fr = m["frame"]
    return (int((fr.get("elixir") or 0) // 2.5), int(X[5]), int(X[10] > 0.3), int(np.sign(X[9])))


def make_pairs(M, X, key: str, rng) -> list:
    g = collections.defaultdict(lambda: ([], []))
    for i, m in enumerate(M):
        g[bucket(m, X[i])][0 if m["push"] else 1].append(i)
    out = []
    for ps, hs in g.values():
        for i in ps:
            for j in hs:
                if key == "win":
                    if M[i]["win"] is not None and M[j]["win"] is not None and M[i]["win"] != M[j]["win"]:
                        out.append((i, j))
                elif abs(M[i][key] - M[j][key]) >= PAIR_MIN_HP:
                    out.append((i, j))
    if len(out) > MAX_PAIRS:
        out = [out[k] for k in rng.choice(len(out), MAX_PAIRS, replace=False)]
    return out


def pair_acc(P, A, prs) -> float | None:
    if not prs:
        return None
    s = 0.0
    for i, j in prs:
        dp, da = P[i] - P[j], A[i] - A[j]
        s += 0.5 if abs(dp) < 1e-12 else float((dp > 0) == (da > 0))
    return s / len(prs)


def oof(M, X, Xh, Xp, Y, seed: int) -> dict:
    names = sorted({m["name"] for m in M})
    perm = np.random.default_rng(seed).permutation(len(names))
    fold = {names[k]: int(p % FOLDS) for p, k in enumerate(perm)}
    F = np.array([fold[m["name"]] for m in M])
    nb = bp.N_BOARD
    isp = np.array([m["push"] is not None for m in M], float)
    P = {k: np.zeros((len(M), 3)) for k in ("learned", "ridge", "board", "flag")}
    gain = np.zeros((len(M), 3))
    for f in range(FOLDS):
        tr, te = F != f, F == f
        mod = bp.Model(bp.fit(X[tr], Y[tr]))
        P["learned"][te] = mod.predict(X[te])
        gain[te] = mod.predict(Xp[te]) - mod.predict(Xh[te])
        P["ridge"][te] = bp.Model(bp.fit(X[tr], Y[tr], n_stumps=0)).predict(X[te])
        P["board"][te] = bp.Model(bp.fit(X[tr][:, :nb], Y[tr])).predict(X[te][:, :nb])
        Xf = np.column_stack([X[:, :nb], isp])
        P["flag"][te] = bp.Model(bp.fit(Xf[tr], Y[tr])).predict(Xf[te])
    P["rules"] = np.column_stack([isp, -isp, isp])          # rules: push is better (more net, less taken... as chosen), higher win
    return {"P": P, "gain": gain}


def ms(v):
    v = [x for x in v if x is not None and x == x]
    return "%.3f+-%.3f" % (np.mean(v), np.std(v)) if v else "-"


def main() -> int:
    kb = json.loads((ROOT / "cards.json").read_text(encoding="utf-8"))
    M, X, Xh, Xp, Y, win = load(kb)
    isp = np.array([m["push"] is not None for m in M])
    net = np.array([m["net"] for m in M])
    taken = np.array([m["taken"] for m in M])
    print("moments %d from %d matches: push %d (mean net %+.0f, taken %.0f, win %.2f), hold %d (net %+.0f, taken %.0f, win %.2f)" % (
        len(M), len({m["name"] for m in M}), isp.sum(), net[isp].mean(), taken[isp].mean(), np.nanmean(win[isp]),
        (~isp).sum(), net[~isp].mean(), taken[~isp].mean(), np.nanmean(win[~isp])))
    rng = np.random.default_rng(0)
    prs = {k: make_pairs(M, X, k, rng) for k in ("net", "taken", "win")}
    hi = [i for i, m in enumerate(M) if (m["frame"].get("elixir") or 0) >= 7.0]
    hiset = set(hi)
    prs_hi = [(i, j) for i, j in prs["net"] if i in hiset and j in hiset]
    print("pairs: net %d, taken %d, win %d; net pairs at 7+ elixir %d" % (len(prs["net"]), len(prs["taken"]), len(prs["win"]), len(prs_hi)))
    methods = ("learned", "ridge", "board", "flag", "rules")
    res = collections.defaultdict(list)
    dec = collections.defaultdict(list)
    for seed in SEEDS:
        o = oof(M, X, Xh, Xp, Y, seed)
        for mth in methods:
            p = o["P"][mth]
            res[(mth, "net")].append(pair_acc(p[:, 0], net, prs["net"]))
            res[(mth, "net7")].append(pair_acc(p[:, 0], net, prs_hi))
            res[(mth, "taken")].append(pair_acc(p[:, 1], taken, prs["taken"]))
            res[(mth, "win")].append(pair_acc(p[:, 2], np.nan_to_num(win, nan=0.5), prs["win"]))
            if mth != "rules":
                res[(mth, "r")].append(float(np.corrcoef(p[:, 0], net)[0, 1]))
        g = o["gain"][:, 0]
        for lab, sel in (("push & model says push", isp & (g > 0)), ("push & model says hold", isp & (g <= 0)),
                         ("hold & model says push", ~isp & (g > 0)), ("hold & model says hold", ~isp & (g <= 0))):
            dec[(lab, "n")].append(int(sel.sum()))
            dec[(lab, "net")].append(float(net[sel].mean()) if sel.any() else np.nan)
            dec[(lab, "taken")].append(float(taken[sel].mean()) if sel.any() else np.nan)
            dec[(lab, "win")].append(float(np.nanmean(win[sel])) if sel.any() else np.nan)
        # top / bottom third of predicted gain among actual pushes
        gp = g[isp]
        q1, q2 = np.quantile(gp, [1 / 3, 2 / 3])
        dec[("push gain top third", "net")].append(float(net[isp][gp >= q2].mean()))
        dec[("push gain bottom third", "net")].append(float(net[isp][gp <= q1].mean()))
        dec[("push gain top third", "win")].append(float(np.nanmean(win[isp][gp >= q2])))
        dec[("push gain bottom third", "win")].append(float(np.nanmean(win[isp][gp <= q1])))

    print("\nheld-out pair accuracy (5 folds by match, seeds %s)" % (SEEDS,))
    print("%-8s %-14s %-14s %-14s %-14s %-14s" % ("method", "net", "net @7+ el", "taken", "win", "pearson r net"))
    for mth in methods:
        print("%-8s %-14s %-14s %-14s %-14s %-14s" % (mth, ms(res[(mth, "net")]), ms(res[(mth, "net7")]), ms(res[(mth, "taken")]),
                                                     ms(res[(mth, "win")]), ms(res[(mth, "r")])))
    print("\nheld-out decision split (actual 20 s outcomes):")
    for lab in ("push & model says push", "push & model says hold", "hold & model says push", "hold & model says hold"):
        print("  %-24s n %-12s net %-18s taken %-18s win %s" % (lab, ms(dec[(lab, "n")]), ms(dec[(lab, "net")]), ms(dec[(lab, "taken")]),
                                                               ms(dec[(lab, "win")])))
    for lab in ("push gain top third", "push gain bottom third"):
        print("  %-24s net %s win %s" % (lab, ms(dec[(lab, "net")]), ms(dec[(lab, "win")])))

    full = bp.fit(X, Y)
    out = ROOT / "data" / "brain" / "push.npz"
    out.parent.mkdir(parents=True, exist_ok=True)
    summary = {k[0] + "_" + k[1]: float(np.mean([x for x in v if x is not None and x == x])) for k, v in res.items() if v}
    np.savez(out, version=np.int32(bp.VERSION), n_feats=np.int32(bp.N_FEATS), feat_names=np.array(bp.FEAT_NAMES),
             n_moments=np.int32(len(M)), heldout=np.array(json.dumps(summary)), **full)
    zw = full["w"][:, 0]
    top = np.argsort(-np.abs(zw))[:12]
    print("\nlargest standardised ridge weights (net):", ", ".join("%s %+.3f" % (bp.FEAT_NAMES[k], zw[k]) for k in top))
    print("stump features:", collections.Counter(bp.FEAT_NAMES[int(f)] for f in full["st_f"]).most_common(8))
    print("wrote", out.relative_to(ROOT))
    return 0


if __name__ == "__main__":
    sys.exit(main())
