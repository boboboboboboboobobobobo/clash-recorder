"""Train and evaluate the defence evaluator (brain_defense) on held-out matches.

    python tools/train_brain_defense.py              # needs state/brain/defense_pushes.jsonl.gz (tools/brain_defense_data.py)

Compares, out of fold (folds split by match, several seeds):
  * learned   - brain_defense.fit on board + answer features (ridge + boosted stumps)
  * ridge     - the same features, ridge only
  * board     - board / push features only (knows nothing about the answer)
  * table     - mean damage per (main attacker, our first card) refit on the training folds (n >= 5), else the board prediction
  * d5        - adv_defense.D5_TABLE as written (fit on these same matches: in-sample, optimistic), else the board prediction
Metrics: RMSE, Pearson r, and pairwise accuracy on pushes of similar composition (same main attacker, same unit-count bucket) that got
different first answers and whose damage differs by >= PAIR_MIN_HP: does the method order the two pushes the way the towers did?
Writes data/brain/defense.npz (fit on every push). Reads saved data only.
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

import brain_defense as bdf  # noqa: E402

PUSHES = ROOT / "state" / "brain" / "defense_pushes.jsonl.gz"
SEEDS = (0, 1, 2)
FOLDS = 5
PAIR_MIN_HP = 100.0
D5_TABLE = {   # copied from adv_defense.D5_TABLE (2026-12-07) so this tool does not import the advisor chain
    "Mini P.E.K.K.A": {"Cannon": 714, "Bomber": 365, "Musketeer": 102, "Valkyrie": 226, "Mini P.E.K.K.A": 297, "Knight": 334},
    "Battle Ram": {"Cannon": 727, "Bomber": 685, "Mini P.E.K.K.A": 328, "Knight": 354},
    "Giant": {"Bomber": 470, "Goblin Cage": 39, "Cannon": 240},
    "Musketeer": {"Bomber": 614, "Mini P.E.K.K.A": 46, "Cannon": 257, "Knight": 364},
    "Knight": {"Bomber": 296, "Arrows": 796, "Valkyrie": 30, "Knight": 85, "Mini P.E.K.K.A": 89, "Cannon": 184},
    "Barbarians": {"Arrows": 292, "Cannon": 167, "Bomber": 205, "Valkyrie": 211},
    "Valkyrie": {"Arrows": 441, "Mini P.E.K.K.A": 284},
}


def load_rows(kb: dict, path=None) -> tuple:
    R = [json.loads(l) for l in gzip.open(path or PUSHES, "rt", encoding="utf-8")]
    X = np.stack([bdf.features(r["push"], r["friends"], r["towers"], r["lane"], r["t_game"], r["elixir"], r["opp_elixir"], r["opp_spent"],
                               r["answer"], kb) for r in R])
    Y = np.array([[r["dmg"] / 1000.0, (r["spent_opp"] - r["spent_ours"]) / 10.0] for r in R])
    return R, X, Y


def nbucket(n: int) -> int:
    return 0 if n <= 1 else 1 if n <= 3 else 2


def pairs(R: list, idx=None) -> list:
    """(i, j) of similar pushes with different answers and clearly different damage."""
    g = collections.defaultdict(list)
    for i, r in enumerate(R):
        if idx is not None and i not in idx:
            continue
        if r["main"] is None:
            continue
        g[(r["main"], nbucket(r["n"]))].append(i)
    out = []
    for ii in g.values():
        for a in range(len(ii)):
            for b in range(a + 1, len(ii)):
                i, j = ii[a], ii[b]
                ci, cj = (R[i]["answer"] or {}).get("card"), (R[j]["answer"] or {}).get("card")
                if ci != cj and abs(R[i]["dmg"] - R[j]["dmg"]) >= PAIR_MIN_HP:
                    out.append((i, j))
    return out


def pair_acc(P: np.ndarray, R: list, prs: list) -> float | None:
    if not prs:
        return None
    s = 0.0
    for i, j in prs:
        dp = P[i] - P[j]
        da = R[i]["dmg"] - R[j]["dmg"]
        s += 0.5 if abs(dp) < 1e-9 else float((dp > 0) == (da > 0))
    return s / len(prs)


def corr(a, b) -> float:
    a, b = np.asarray(a, float), np.asarray(b, float)
    if len(a) < 3 or a.std() < 1e-9 or b.std() < 1e-9:
        return float("nan")
    return float(np.corrcoef(a, b)[0, 1])


def oof(R, X, Y, seed: int, lam=30.0, n_stumps=60) -> dict:
    names = sorted({r["name"] for r in R})
    rng = np.random.default_rng(seed)
    perm = rng.permutation(len(names))
    fold_of = {names[k]: int(p % FOLDS) for p, k in enumerate(perm)}
    F = np.array([fold_of[r["name"]] for r in R])
    nb = bdf.N_BOARD
    P = {k: np.zeros(len(R)) for k in ("learned", "learned_v1", "ridge", "board", "table", "d5")}
    T = {k: np.zeros(len(R)) for k in ("learned", "board")}
    for f in range(FOLDS):
        tr, te = F != f, F == f
        m = bdf.Model(bdf.fit(X[tr], Y[tr], lam=lam, n_stumps=n_stumps))
        pl = m.predict(X[te])
        P["learned"][te], T["learned"][te] = pl[:, 0], pl[:, 1]
        n1 = bdf.N_FEATS_V1
        P["learned_v1"][te] = bdf.Model(bdf.fit(X[tr][:, :n1], Y[tr], lam=lam, n_stumps=n_stumps)).predict(X[te][:, :n1])[:, 0]
        m2 = bdf.Model(bdf.fit(X[tr], Y[tr], lam=lam, n_stumps=0))
        P["ridge"][te] = m2.predict(X[te])[:, 0]
        Xb = X[:, :nb]
        mb = bdf.Model(bdf.fit(Xb[tr], Y[tr], lam=lam, n_stumps=n_stumps))
        pb = mb.predict(Xb[te])
        P["board"][te], T["board"][te] = pb[:, 0], pb[:, 1]
        tab = collections.defaultdict(list)
        for i in np.where(tr)[0]:
            tab[(R[i]["main"], (R[i]["answer"] or {}).get("card"))].append(R[i]["dmg"] / 1000.0)
        for i in np.where(te)[0]:
            k = (R[i]["main"], (R[i]["answer"] or {}).get("card"))
            P["table"][i] = np.mean(tab[k]) if len(tab[k]) >= 5 else P["board"][i]
            d5 = D5_TABLE.get(R[i]["main"], {}).get((R[i]["answer"] or {}).get("card"))
            P["d5"][i] = d5 / 1000.0 if d5 is not None else P["board"][i]
    return {"P": P, "T": T}


def placement(r, kb) -> str:
    a = r["answer"]
    return bdf.placement_of(a["card"], a["x"], a["y"], kb) if a else "none"


def tonight_split(R, X, Y, prefix: str) -> None:
    """Train on matches before `prefix` (name prefix, e.g. 20261207-17), test on that run and later: v1 vs v2 inputs."""
    te = np.array([r["name"] >= prefix for r in R])
    tr = ~te
    if te.sum() < 20 or tr.sum() < 200:
        return
    dmg = np.array([r["dmg"] for r in R])[te]
    Rt = [r for r, t in zip(R, te) if t]
    prs = pairs(Rt)
    print("\nlater-run held-out (train %d pushes before %s, test %d pushes / %d matches, %d pairs):" % (
        tr.sum(), prefix, te.sum(), len({r["name"] for r in Rt}), len(prs)))
    for nm, k in (("v1 (46 inputs)", bdf.N_FEATS_V1), ("v2 (%d inputs)" % bdf.N_FEATS, bdf.N_FEATS)):
        m = bdf.Model(bdf.fit(X[tr][:, :k], Y[tr]))
        p = m.predict(X[te][:, :k])[:, 0] * 1000.0
        print("  %-16s rmse %.1f  r %.3f  pair %s" % (nm, float(np.sqrt(np.mean((p - dmg) ** 2))), corr(p, dmg), pair_acc(p, Rt, prs)))


def main() -> int:
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--pushes", type=Path, default=PUSHES)
    ap.add_argument("--out", type=Path, default=ROOT / "data" / "brain" / "defense.npz")
    ap.add_argument("--later", default="20261207-17", help="name prefix of the later-run held-out split")
    a = ap.parse_args()
    kb = json.loads((ROOT / "cards.json").read_text(encoding="utf-8"))
    R, X, Y = load_rows(kb, a.pushes)
    tonight_split(R, X, Y, a.later)
    n_m = len({r["name"] for r in R})
    print("pushes %d from %d matches; answered %d; mean damage %.0f hp" % (len(R), n_m, sum(r["answer"] is not None for r in R), Y[:, 0].mean() * 1000))
    dmg = np.array([r["dmg"] for r in R])
    prs = pairs(R)
    in_table = [(i, j) for i, j in prs if all((R[k]["answer"] or {}).get("card") in D5_TABLE.get(R[k]["main"], {}) for k in (i, j))]
    in_tab_refit = None
    print("pairs (similar push, different answer, |diff| >= %d hp): %d; both answers in the D5 table: %d" % (PAIR_MIN_HP, len(prs), len(in_table)))
    methods = ("learned", "learned_v1", "ridge", "board", "table", "d5")
    res = collections.defaultdict(list)
    per_type = collections.defaultdict(lambda: collections.defaultdict(list))
    per_pl = collections.defaultdict(lambda: collections.defaultdict(list))
    trade_r = collections.defaultdict(list)
    pls = [placement(r, kb) for r in R]
    for seed in SEEDS:
        o = oof(R, X, Y, seed)
        tab_pairs = [(i, j) for i, j in prs if abs(o["P"]["table"][i] - o["P"]["board"][i]) > 1e-12 and abs(o["P"]["table"][j] - o["P"]["board"][j]) > 1e-12]
        in_tab_refit = len(tab_pairs)
        for mth in methods:
            p = o["P"][mth] * 1000.0
            res[(mth, "rmse")].append(float(np.sqrt(np.mean((p - dmg) ** 2))))
            res[(mth, "r")].append(corr(p, dmg))
            res[(mth, "pair")].append(pair_acc(p, R, prs))
            res[(mth, "pair_d5")].append(pair_acc(p, R, in_table))
            res[(mth, "pair_tab")].append(pair_acc(p, R, tab_pairs))
            by_t = collections.defaultdict(list)
            for i, j in prs:
                by_t[R[i]["main"]].append((i, j))
            for t, pp in by_t.items():
                per_type[t][mth].append(pair_acc(p, R, pp))
            for pl in ("front", "centre", "bridge", "spell", "none"):
                pp = [(i, j) for i, j in prs if pls[i] == pl or pls[j] == pl]
                per_pl[pl][mth].append(pair_acc(p, R, pp))
                sel = [k for k in range(len(R)) if pls[k] == pl]
                per_pl[pl][mth + "_r"].append(corr(p[sel], dmg[sel]))
        tr_act = Y[:, 1]
        trade_r["learned"].append(corr(o["T"]["learned"], tr_act))
        trade_r["board"].append(corr(o["T"]["board"], tr_act))

    def ms(v):
        v = [x for x in v if x is not None and x == x]
        return "%.3f+-%.3f" % (np.mean(v), np.std(v)) if v else "-"

    print("\nheld-out (5 folds by match, seeds %s); pair = pairwise accuracy on similar pushes with different answers" % (SEEDS,))
    print("%-8s %-16s %-16s %-16s %-22s %-22s" % ("method", "rmse hp", "pearson r", "pair (all)", "pair (D5-table pairs)", "pair (refit-table pairs)"))
    for mth in methods:
        print("%-8s %-16s %-16s %-16s %-22s %-22s" % (mth, ms(res[(mth, "rmse")]), ms(res[(mth, "r")]), ms(res[(mth, "pair")]),
                                                     ms(res[(mth, "pair_d5")]), ms(res[(mth, "pair_tab")])))
    print("(pairs: all %d, D5-table %d, refit-table %d)" % (len(prs), len(in_table), in_tab_refit or 0))
    print("\nelixir trade (their spent - ours) r: learned %s, board %s" % (ms(trade_r["learned"]), ms(trade_r["board"])))
    print("\npairwise accuracy per main attacker (pairs):")
    cnt = collections.Counter(R[i]["main"] for i, _ in prs)
    for t, c in cnt.most_common(14):
        print("  %-16s %5d  " % (t, c) + "  ".join("%s %s" % (m, ms(per_type[t][m])) for m in ("learned", "learned_v1", "board", "table")))
    print("\nper placement of the answer (pairs involving it / Pearson r within it):")
    for pl in ("front", "centre", "bridge", "spell", "none"):
        n_pl = sum(1 for x in pls if x == pl)
        print("  %-7s n=%4d  " % (pl, n_pl) + "  ".join("%s pair %s r %s" % (m, ms(per_pl[pl][m]), ms(per_pl[pl][m + "_r"])) for m in ("learned", "board", "table")))

    full = bdf.fit(X, Y)
    out = a.out
    out.parent.mkdir(parents=True, exist_ok=True)
    summary = {k[0] + "_" + k[1]: float(np.mean([x for x in v if x is not None and x == x])) for k, v in res.items() if any(x is not None for x in v)}
    np.savez(out, version=np.int32(bdf.VERSION), n_feats=np.int32(bdf.N_FEATS), feat_names=np.array(bdf.FEAT_NAMES),
             n_pushes=np.int32(len(R)), n_matches=np.int32(n_m), heldout=np.array(json.dumps(summary)), **full)
    m = bdf.Model(full)
    zw = full["w"][:, 0]
    top = np.argsort(-np.abs(zw))[:12]
    print("\nlargest standardised ridge weights (damage):", ", ".join("%s %+.3f" % (bdf.FEAT_NAMES[k], zw[k]) for k in top))
    print("stump features:", collections.Counter(bdf.FEAT_NAMES[int(f)] for f in full["st_f"]).most_common(8))
    print("wrote", out, "; in-sample r %.3f" % corr(m.predict(X)[:, 0], Y[:, 0]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
