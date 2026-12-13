"""Train and evaluate brain_place (where to drop a chosen defender). Saved data only.

Evaluation: 5 folds split by match, seeds 0/1/2. Compared against
  board   - board features + defender kind (no placement information),
  adv     - the current adv_place.place correction of the actual drop.
Metrics: pair accuracy on similar pushes (same card, same main attacker, same size bucket) answered at spots >= 1.5 tiles apart
(relative to the attacker) whose damage differs by >= 100 hp; residual damage (actual - board OOF prediction) when the actual drop agreed
with the model's / the rule's choice vs not; counterfactual checks against the measured placement findings.

    python tools/train_brain_place.py            # writes data/brain/place.npz and state/brain/place_eval.json
"""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
for p in (ROOT, ROOT / "tools"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))
import brain_defense as bd  # noqa: E402
import brain_place as bp  # noqa: E402
import brain_place_data as data  # noqa: E402

SEEDS = (0, 1, 2)
FOLDS = 5
PAIR_MIN_HP = 100.0
PAIR_MIN_TILES = 1.5
AGREE_TILES = 1.5
LAM, N_STUMPS = 30.0, 60
N_BOARD_ONLY = bd.N_BOARD + 5          # board + defender kind columns


def rel(r, kb):
    a = bp.attacker(r["push"], r["col"], r["row"], r["card"], kb)
    if a is None:
        return None
    return r["row"] - a[2], r["col"] - a[1], a[3]


def build(R, kb):
    X = np.array([bp.features_from_push(r, r["card"], r["col"], r["row"], kb) for r in R])
    Y = np.array([[r["dmg"] / 1000.0, min(r.get("survivors") or 0, 6) / 3.0] for r in R])
    return X, Y


def pairs(R, kb):
    rels = [rel(r, kb) for r in R]
    key = {}
    for i, r in enumerate(R):
        if rels[i] is None:
            continue
        n = len(r["push"])
        key.setdefault((r["card"], r.get("main"), 0 if n <= 1 else 1 if n <= 3 else 2), []).append(i)
    out = []
    for idx in key.values():
        for a in range(len(idx)):
            for b in range(a + 1, len(idx)):
                i, j = idx[a], idx[b]
                if abs(R[i]["dmg"] - R[j]["dmg"]) < PAIR_MIN_HP:
                    continue
                if math.hypot(rels[i][0] - rels[j][0], rels[i][1] - rels[j][1]) < PAIR_MIN_TILES:
                    continue
                out.append((i, j))
    return out


def pair_acc(P, R, prs, groups_ok=None):
    ok = n = 0
    for i, j in prs:
        if groups_ok is not None and not groups_ok(i, j):
            continue
        n += 1
        ok += (P[i] - P[j]) * (R[i]["dmg"] - R[j]["dmg"]) > 0
    return (ok / n if n else None), n


def folds(R, seed):
    names = sorted({r["name"] for r in R})
    rng = np.random.default_rng(seed)
    rng.shuffle(names)
    f = {nm: k % FOLDS for k, nm in enumerate(names)}
    return np.array([f[r["name"]] for r in R])


def adv_choice(r, kb):
    import adv_place as ap
    st = {"enemy_units": [dict(u) for u in r["push"]], "friendly_units": [dict(u) for u in r["friends"]], "towers": r["towers"]}
    try:
        c, w, _ = ap.place(r["card"], r["col"], r["row"], r["lane"], st, kb)
    except Exception:
        return r["col"], r["row"]
    return c, w


def model_choice(m, r, kb, cands):
    b = bd.board_features(r["push"], r["friends"], r["towers"], r["lane"], r["t_game"], r["elixir"], r["opp_elixir"], r["opp_spent"], kb)
    X = np.array([np.concatenate([b, bp.place_features(r["push"], r["friends"], r["lane"], r["card"], c, w, kb)]) for c, w in cands])
    k = int(np.argmin(m.predict(X)[:, 0]))
    return cands[k]


def counterfactuals(m, R, kb):
    """Mean predicted dmg difference (hp) between the measured-bad and measured-good spot, over rows of that defender kind."""
    out = {"melee level_vs_1to3_behind": [], "ranged under2.5_vs_2.5to4": [], "building offcentre_vs_centre": []}
    for r in R:
        a = bp.attacker(r["push"], r["col"], r["row"], r["card"], kb)
        if a is None:
            continue
        _, ac, ar, _ = a
        k = bp.kind(r["card"], kb)
        f = lambda c, w: bp.features_from_push(r, r["card"], c, min(max(w, 17.0), 31.0), kb)  # noqa: E731
        if k == "melee" and ar >= 15.0:
            P = m.predict(np.array([f(ac, ar), f(ac, ar + 2.0)]))[:, 0]
            out["melee level_vs_1to3_behind"].append(P[0] - P[1])
        elif k == "ranged" and ar >= 15.0:
            P = m.predict(np.array([f(ac, ar + 1.5), f(ac, ar + 3.2)]))[:, 0]
            out["ranged under2.5_vs_2.5to4"].append(P[0] - P[1])
        elif k == "building":
            side = 4.5 if r["lane"] == "left" else 12.5
            P = m.predict(np.array([f(side, r["row"]), f(bp.CENTRE_COL, r["row"])]))[:, 0]
            out["building offcentre_vs_centre"].append(P[0] - P[1])
    return {k: {"n": len(v), "mean_hp": round(float(np.mean(v)) * 1000.0, 1) if v else None,
                "frac_agree": round(float(np.mean(np.array(v) > 0)), 3) if v else None} for k, v in out.items()}


def main() -> int:
    kb = data.load_kb()
    R = [r for r in data.load_rows(kb) if not bd.prof(r["card"], kb)["bld_only"]]
    X, Y = build(R, kb)
    Xb = X[:, :N_BOARD_ONLY]
    prs = pairs(R, kb)
    cand_cache = {ln: bp.default_candidates(ln) for ln in ("left", "right")}
    advc = [adv_choice(r, kb) for r in R]
    adv_moved = np.array([math.hypot(a[0] - r["col"], a[1] - r["row"]) >= 1.0 for a, r in zip(advc, R)])
    print(f"{len(R)} rows, {len({r['name'] for r in R})} matches, {len(prs)} pairs; adv_place would move {adv_moved.mean():.1%} of drops")
    res = {"seeds": {}}
    for seed in SEEDS:
        fo = folds(R, seed)
        P = np.zeros(len(R)); Pb = np.zeros(len(R)); agree_m = np.zeros(len(R), bool)
        for k in range(FOLDS):
            tr, te = fo != k, fo == k
            m = bp.Model(bp.fit(X[tr], Y[tr], LAM, N_STUMPS))
            mb = bp.Model(bp.fit(Xb[tr], Y[tr], LAM, N_STUMPS))
            P[te] = m.predict(X[te])[:, 0]
            Pb[te] = mb.predict(Xb[te])[:, 0]
            for i in np.where(te)[0]:
                c = model_choice(m, R[i], kb, cand_cache[R[i]["lane"]])
                agree_m[i] = math.hypot(c[0] - R[i]["col"], c[1] - R[i]["row"]) < AGREE_TILES
        same_fold = lambda i, j: True  # noqa: E731  (each prediction is out-of-fold already)
        acc, n = pair_acc(P, R, prs, same_fold)
        accb, _ = pair_acc(Pb, R, prs, same_fold)
        dmg = np.array([r["dmg"] for r in R]) / 1000.0
        resid = dmg - Pb
        okp = sum(((P[i] - Pb[i]) - (P[j] - Pb[j])) * (resid[i] - resid[j]) > 0 for i, j in prs)
        s = {"pair_acc_placement_part": round(okp / max(1, len(prs)), 3), "corr": round(float(np.corrcoef(P, dmg)[0, 1]), 3), "corr_board": round(float(np.corrcoef(Pb, dmg)[0, 1]), 3),
             "mae": round(float(np.abs(P - dmg).mean() * 1000), 1), "mae_board": round(float(np.abs(Pb - dmg).mean() * 1000), 1),
             "pair_acc": round(acc, 3), "pair_acc_board": round(accb, 3), "pairs": n,
             "model_agree_n": int(agree_m.sum()),
             "resid_model_agree": round(float(resid[agree_m].mean() * 1000), 1),
             "resid_model_disagree": round(float(resid[~agree_m].mean() * 1000), 1),
             "resid_adv_kept": round(float(resid[~adv_moved].mean() * 1000), 1),
             "resid_adv_moved": round(float(resid[adv_moved].mean() * 1000), 1)}
        res["seeds"][seed] = s
        print(seed, s)
    m = bp.fit(X, Y, LAM, N_STUMPS)
    bp.save(m)
    full = bp.Model(m)
    res["counterfactual_full_model"] = counterfactuals(full, R, kb)
    res["n_rows"], res["n_pairs"], res["adv_moved_frac"] = len(R), len(prs), round(float(adv_moved.mean()), 3)
    print(json.dumps(res["counterfactual_full_model"], indent=1))
    (ROOT / "state" / "brain" / "place_eval.json").write_text(json.dumps(res, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
