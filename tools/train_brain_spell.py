"""Train and evaluate the cast / hold evaluator (brain_spell) on held-out matches.

    python tools/train_brain_spell.py               # needs state/brain/spell_rows.jsonl.gz (tools/brain_spell_data.py)
    python tools/train_brain_spell.py --no-save     # evaluation only

Held-out: 5 folds split by match, seeds 0-2. A cast is GOOD when its measured removed elixir >= GOOD_EL. Scorers compared on held-out casts (AUC):
  * learned     - brain_spell removed head (landing features, hp_conf, typed / untyped)
  * benefit     - removed + saved tower hp / HP_PER_ELIXIR (adds the cast-vs-hold damage head)
  * advisor     - the advisor's own value from the why text (casts that carry one)
  * arrows_ok   - cardlogic.arrows_ok at the predicted landing (Arrows)
  * board-only  - the same fit on board features only (no aim / landing)
  * n_land      - raw count of units in the radius at the landing
Threshold: the benefit cut maximising good-vs-bad F1 on the training folds; the final cut (all rows) is stored in data/brain/spell.npz.
"""
from __future__ import annotations

import argparse
import gzip
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import brain_defense as bdf  # noqa: E402
import brain_spell as bs  # noqa: E402

ROWS = ROOT / "state" / "brain" / "spell_rows.jsonl.gz"
GOOD_EL = 1.5
FIT = dict(lam=30.0, n_stumps=60, lr=0.1, min_leaf=30)


def load_rows(p: Path = ROWS) -> list:
    with gzip.open(p, "rt", encoding="utf-8") as f:
        return [json.loads(l) for l in f]


def auc(score, y) -> float | None:
    s, y = np.asarray(score, float), np.asarray(y, bool)
    if y.all() or (~y).all():
        return None
    order = np.argsort(s, kind="mergesort")
    r = np.empty(len(s))
    ss = s[order]
    i = 0
    while i < len(s):                       # average ranks over ties
        j = i
        while j + 1 < len(s) and ss[j + 1] == ss[i]:
            j += 1
        r[order[i:j + 1]] = (i + j) / 2.0 + 1
        i = j + 1
    n1 = y.sum()
    return float((r[y].sum() - n1 * (n1 + 1) / 2) / (n1 * (len(s) - n1)))


def train(rows: list) -> tuple:
    casts = [r for r in rows if r["kind"] == "cast"]
    Xc = np.array([r["f"] for r in casts])
    yr = np.array([r["removed"] for r in casts])
    rem = bdf.fit(Xc, np.c_[yr, yr], **FIT)
    Xa = np.array([r["f"] for r in rows])
    c = np.array([1.0 if r["kind"] == "cast" else 0.0 for r in rows])
    yt = np.array([min(r["taken"], 2500.0) / 1000.0 for r in rows])
    tak = bdf.fit(bs.tak_x(Xa, c), np.c_[yt, yt], **FIT)
    return rem, tak


def board_fit(rows: list):
    casts = [r for r in rows if r["kind"] == "cast"]
    X = np.array([r["f"] for r in casts])[:, bs.BOARD_IDX]
    y = np.array([r["removed"] for r in casts])
    return bdf.Model(bdf.fit(X, np.c_[y, y], **FIT))


def benefit(model: bs.Model, X: np.ndarray, spells: list) -> np.ndarray:
    cost = np.array([bs.COST[s] for s in spells])
    return model.removed(X) + (model.taken(X, 0.0) - model.taken(X, 1.0)) / bs.HP_PER_ELIXIR - cost


def best_cut(b: np.ndarray, good: np.ndarray) -> float:
    best = (-1.0, 0.0)
    for th in np.unique(np.quantile(b, np.linspace(0.02, 0.98, 49))):
        keep = b >= th
        tp, fp, fn = (keep & good).sum(), (keep & ~good).sum(), (~keep & good).sum()
        f1 = 2 * tp / (2 * tp + fp + fn) if tp else 0.0
        if f1 > best[0]:
            best = (f1, float(th))
    return best[1]


def evaluate(rows: list, seeds=(0, 1, 2), k: int = 5) -> dict:
    names = sorted({r["name"] for r in rows})
    res = {key: [] for key in ("learned", "benefit", "advisor", "arrows_ok", "board_only", "n_land", "learned_arrows", "board_arrows",
                               "nland_arrows", "advisor_arrows")}
    gate = {"model_keep": [], "model_good_kept": [], "model_bad_cut": [], "clok_keep": [], "clok_good_kept": [], "clok_bad_cut": [],
            "dmg_corr": [], "saved_mean": []}
    for seed in seeds:
        rng = np.random.default_rng(seed)
        perm = list(rng.permutation(names))
        for fold in range(k):
            test = set(perm[fold::k])
            tr = [r for r in rows if r["name"] not in test]
            te = [r for r in rows if r["name"] in test]
            rem, tak = train(tr)
            m = bs.Model(rem, tak)
            bm = board_fit(tr)
            trc = [r for r in tr if r["kind"] == "cast"]
            cut = best_cut(benefit(m, np.array([r["f"] for r in trc]), [r["spell"] for r in trc]),
                           np.array([r["removed"] >= GOOD_EL for r in trc]))
            tc = [r for r in te if r["kind"] == "cast"]
            X = np.array([r["f"] for r in tc])
            good = np.array([r["removed"] >= GOOD_EL for r in tc])
            arr = np.array([r["spell"] == "Arrows" for r in tc])
            pr = m.removed(X)
            be = benefit(m, X, [r["spell"] for r in tc])
            bo = bm.predict(X[:, bs.BOARD_IDX])[:, 0]
            res["learned"].append(auc(pr, good))
            res["benefit"].append(auc(be, good))
            res["board_only"].append(auc(bo, good))
            res["n_land"].append(auc(X[:, 2], good))
            res["learned_arrows"].append(auc(pr[arr], good[arr]))
            res["board_arrows"].append(auc(bo[arr], good[arr]))
            res["nland_arrows"].append(auc(X[arr, 2], good[arr]))
            av = np.array([r.get("adv_value") is not None for r in tc])
            res["advisor"].append(auc([r["adv_value"] for r in tc if r.get("adv_value") is not None], good[av]))
            res["advisor_arrows"].append(auc([r["adv_value"] for r, a in zip(tc, arr) if a and r.get("adv_value") is not None], good[av & arr]))
            ck = np.array([r.get("clok") is not None for r in tc]) & arr
            res["arrows_ok"].append(auc([1.0 if r["clok"] else 0.0 for r, c in zip(tc, ck) if c], good[ck]))
            keep = be >= cut
            gate["model_keep"].append(keep.mean())
            gate["model_good_kept"].append(keep[good].mean() if good.any() else np.nan)
            gate["model_bad_cut"].append((~keep[~good]).mean())
            cl = np.array([bool(r.get("clok")) for r in tc])
            gate["clok_keep"].append(cl[ck].mean())
            gate["clok_good_kept"].append(cl[ck & good].mean() if (ck & good).any() else np.nan)
            gate["clok_bad_cut"].append((~cl[ck & ~good]).mean())
            Xa = np.array([r["f"] for r in te])
            ca = np.array([1.0 if r["kind"] == "cast" else 0.0 for r in te])
            pt = np.maximum(0, m.tak.predict(bs.tak_x(Xa, ca))[:, 0]) * 1000
            gate["dmg_corr"].append(float(np.corrcoef(pt, [r["taken"] for r in te])[0, 1]))
            gate["saved_mean"].append(float(np.mean(m.taken(X, 0.0) - m.taken(X, 1.0))))
    mean = lambda v: round(float(np.nanmean([x for x in v if x is not None])), 3)   # noqa: E731
    return {"auc": {k: mean(v) for k, v in res.items()}, "gate": {k: mean(v) for k, v in gate.items()}}


def eval_bot_filtered(rows: list, n_matches: int = 60, every: float = 1.0) -> dict:
    """tools/eval_bot.py logic (imported, not edited): the current advisor's decisions on the newest n_matches, scored as they are, with the
    Arrows / Fireball plays the model rejects turned into holds (model fit WITHOUT those matches), and with cardlogic.arrows_ok as the filter.
    Later decisions are not re-run (the advisor's memory would differ after a hold): an estimate."""
    import shutil
    import tempfile
    sys.path.insert(0, str(ROOT / "tools"))
    import eval_bot as eb
    import advise
    import cardlogic as cl
    kb = json.loads((ROOT / "cards.json").read_text(encoding="utf-8"))
    stats = eb.Stats(ROOT)
    ctx, evidence = eb.load_context(ROOT / "state", n_matches, every, stats, lambda *x: print(*x, file=sys.stderr, flush=True))
    held = {m.name for m, _ in ctx}
    fit_rows = [r for r in rows if r["name"] not in held]
    rem, tak = train(fit_rows)
    model = bs.Model(rem, tak)
    fc = [r for r in fit_rows if r["kind"] == "cast"]
    model.threshold = best_cut(benefit(model, np.array([r["f"] for r in fc]), [r["spell"] for r in fc]),
                               np.array([r["removed"] >= GOOD_EL for r in fc]))
    k = max(1, min(8, len(ctx)))
    chunks = [[{"name": m.name, "states": s} for i, (m, s) in enumerate(ctx) if i % k == j] for j in range(k)]
    lib = eb.build_outcome_library(ctx)
    tmp = Path(tempfile.mkdtemp(prefix="brain_spell_eval_"))
    try:
        cur = eb.run_advisor(ROOT, chunks, tmp, "cur")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    hold = {"a": "hold", "c": None, "s": None, "x": None, "y": None, "plan": [], "r": "filtered"}
    out = {"matches": len(ctx), "held_out_names_excluded_from_fit": len(held), "threshold": round(model.threshold, 3)}
    out["current"] = eb.score(ctx, cur, stats, evidence, lib)
    filt_m, filt_c, n_sp, n_m, n_c = {}, {}, 0, 0, 0
    for m, states in ctx:
        dm, dc = [], []
        for st, d in zip(states, cur.get(m.name) or []):
            a = b = d
            if d["a"] == "play" and d["c"] in bs.SPELLS and d["x"] is not None:
                n_sp += 1
                s = bs.score(st, kb, d["c"], (d["x"], d["y"]), model=model)
                if s is not None and not s["cast"]:
                    a, n_m = hold, n_m + 1
                if d["c"] == "Arrows":
                    try:
                        ok, _ = cl.arrows_ok(st["enemy_units"], d["x"], d["y"], predict=advise.predict_ground, kb=kb)
                    except Exception:  # noqa: BLE001
                        ok = True
                    if not ok:
                        b, n_c = hold, n_c + 1
            dm.append(a)
            dc.append(b)
        filt_m[m.name], filt_c[m.name] = dm, dc
    out["model_filter"] = eb.score(ctx, filt_m, stats, evidence, lib)
    out["arrows_ok_filter"] = eb.score(ctx, filt_c, stats, evidence, lib)
    out["spell_plays"], out["model_held"], out["arrows_ok_held"] = n_sp, n_m, n_c
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--eval-bot", type=int, default=0, help="also run the eval_bot estimate on the newest N matches")
    ap.add_argument("--no-save", action="store_true")
    ap.add_argument("--exclude", type=Path, default=None, help="json list of match names to leave out of the final fit (eval_bot held-out)")
    ap.add_argument("--out", type=Path, default=bs.WEIGHTS)
    a = ap.parse_args(argv)
    rows = load_rows()
    casts = [r for r in rows if r["kind"] == "cast"]
    rv = np.array([r["removed"] for r in casts])
    print(f"rows {len(rows)}: casts {len(casts)} ({sum(r['spell'] == 'Arrows' for r in casts)} Arrows), no-cast {len(rows) - len(casts)}; "
          f"matches {len({r['name'] for r in rows})}; good (removed >= {GOOD_EL}) {np.mean(rv >= GOOD_EL):.1%}, removed mean {rv.mean():.2f}, "
          f"empty landing radius {np.mean([r['f'][2] == 0 for r in casts]):.1%}")
    ev = evaluate(rows)
    print("held-out AUC good vs bad cast:", json.dumps(ev["auc"]))
    print("gates on held-out casts:", json.dumps(ev["gate"]))
    if a.eval_bot:
        r = eval_bot_filtered(rows, a.eval_bot)
        for key in ("current", "model_filter", "arrows_ok_filter"):
            print(f"eval_bot {key:16s} summary {r[key]['summary']:6.2f} sub {json.dumps(r[key]['sub'])} "
                  f"spell good/bad/missed {r[key]['detail']['spell_good']}/{r[key]['detail']['spell_bad']}/{r[key]['detail']['spell_missed']}")
        print(f"eval_bot: {r['matches']} matches, spell plays {r['spell_plays']}, held by model {r['model_held']} (threshold {r['threshold']}), "
              f"held by arrows_ok {r['arrows_ok_held']}")
    if not a.no_save:
        fit_rows = rows
        if a.exclude:
            ex = set(json.loads(a.exclude.read_text(encoding="utf-8")))
            fit_rows = [r for r in rows if r["name"] not in ex]
        rem, tak = train(fit_rows)
        m = bs.Model(rem, tak)
        fc = [r for r in fit_rows if r["kind"] == "cast"]
        cut = best_cut(benefit(m, np.array([r["f"] for r in fc]), [r["spell"] for r in fc]), np.array([r["removed"] >= GOOD_EL for r in fc]))
        bs.save(a.out, rem, tak, {"threshold": cut, "good_el": GOOD_EL, "n_rows": len(fit_rows)})
        print(f"saved {a.out.relative_to(ROOT)} (threshold {cut:.2f}, {len(fit_rows)} rows)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
