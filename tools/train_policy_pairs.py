"""Contrastive outcome pairs ("learn from every bad play") + brain_policy training with a pairwise ranking loss. Saved data only.

    python tools/train_policy_pairs.py [--seeds 0,1,2] [--procs 4] [--stats]

Pairs: every enemy push the defence agent logged (state/brain/defense_pushes_v2.jsonl.gz) is joined to the logged decision row of our answer
(same match, same card, |t - (t0 + dt)| <= 1.5 s). Comparable class = (main enemy card, enemy unit count bucket, phase, our elixir bucket);
lane is ignored (mirror). Outcome o = -(own tower hp lost, mean of 20/30 s) + 0.5 x enemy tower hp dealt at 20 s + elixir trade of the push
(spent_opp - spent_ours) x ELX. A bad answer b is paired with card C when, in the same class, C's answers average clearly better (>= MARGIN
over b's outcome and >= MARGIN/2 over b's card mean, C seen >= 2 times) and C was a legal option in b's own state. The good option is C's
option nearest to b's placement. Pairs are trained (fit matches only) through train_policy_longh.PAIRS; pair accuracy on held-out matches.
Output: data/brain/candidate/pairs/ (POLICY_OUT), never the live policy.
"""
from __future__ import annotations

import gzip
import json
import os
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))
os.environ.setdefault("POLICY_CARDS", "1")
os.environ.setdefault("POLICY_OUT", "data/brain/candidate/pairs")

import brain_data as bd  # noqa: E402
import brain_feats as bf  # noqa: E402
import brain_options as bo  # noqa: E402
import train_policy_longh as base  # noqa: E402

PUSHES = ROOT / "state" / "brain" / "defense_pushes_v2.jsonl.gz"
MARGIN = float(os.environ.get("PAIR_MARGIN", "0.15"))
ELX = float(os.environ.get("PAIR_ELX", "0.04"))
OUT = ROOT / "state" / "brain" / "candidate" / "pairs_stats.json"


def _cls(p, el):
    n = int(float(p.get("n") or 0))
    t = bf._f(p.get("t_game"), 0.0)
    return (p.get("main"), 1 if n <= 1 else (2 if n <= 3 else 3), 0 if t < 120 else (1 if t < 180 else 2), 0 if el < 4 else (1 if el < 7 else 2))


def build_pairs(D) -> tuple:
    rows = [r for r in bd.iter_rows(base.ROWS) if r["kind"] in (0, 1, 2) or (r["kind"] == 3 and r.get("named"))]
    assert len(rows) == len(D.lr) and all(a["name"] == b["name"] for a, b in zip(rows[::997], D.lr[::997]))
    idx = defaultdict(list)
    for i, r in enumerate(rows):
        if r["kind"] in (0, 1, 2) and r.get("play") and D.lr[i].get("t") is not None and len(D.lr[i]["X"]) > 1:
            idx[(r["name"], r["play"]["card"])].append(i)
    with gzip.open(PUSHES, "rt", encoding="utf-8") as f:
        pushes = [json.loads(l) for l in f]
    ans = []
    for p in pushes:
        a = p.get("answer")
        if not a or not p.get("main") or not a.get("card"):
            continue
        ta = bf._f(p.get("t0"), 0.0) + bf._f(a.get("dt"), 0.0)
        c = [i for i in idx.get((p["name"], a["card"]), []) if abs(rows[i]["t"] - ta) <= 1.5]
        if not c:
            continue
        i = min(c, key=lambda i: abs(rows[i]["t"] - ta))
        dt, tk = D.lr[i]["dt"], D.lr[i]["tk"]
        if np.isnan(tk[1]) or np.isnan(tk[3]) or np.isnan(dt[1]):
            continue
        o = -0.5 * (tk[1] + tk[3]) + 0.5 * dt[1] + ELX * (bf._f(p.get("spent_opp"), 0) - bf._f(p.get("spent_ours"), 0))
        el = bf._f(rows[i]["frame"].get("elixir"), 5.0)
        ans.append({"i": i, "card": a["card"], "o": float(o), "cls": _cls(p, el), "name": p["name"]})
    by = defaultdict(lambda: defaultdict(list))
    for a in ans:
        by[a["cls"]][a["card"]].append(a["o"])
    pairs, kinds = [], defaultdict(int)
    for a in ans:
        cm = by[a["cls"]]
        mine = float(np.mean(cm[a["card"]]))
        i = a["i"]
        opts = None
        for card, os_ in cm.items():
            if card == a["card"] or len(os_) < 2:
                continue
            m = float(np.mean(os_))
            if m - a["o"] < MARGIN or m - mine < MARGIN / 2:
                continue
            if opts is None:
                opts = bo.options_frame(rows[i]["frame"], base.KB)
                b = D.lr[i]["t"]
                bx, by_ = opts[b]["x"], opts[b]["y"]
            cand = [k for k, op in enumerate(opts) if op and op["card"] == card]
            if not cand:
                continue
            g = min(cand, key=lambda k: (opts[k]["x"] - bx) ** 2 + (opts[k]["y"] - by_) ** 2)
            w = min(3.0, (m - a["o"]) / MARGIN)
            pairs.append({"name": a["name"], "X": D.lr[i]["X"], "g": g, "b": b, "w": w})
            kinds["%s: %s > %s" % (a["cls"][0], card, a["card"])] += 1
    stats = {"pushes": len(pushes), "answers_joined": len(ans), "pairs": len(pairs), "bad_rows": len({id(p["X"]) for p in pairs}),
             "top": sorted(kinds.items(), key=lambda kv: -kv[1])[:25],
             "o_pct": np.percentile([a["o"] for a in ans], [10, 50, 90]).round(3).tolist() if ans else None}
    return pairs, stats


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    only_stats = "--stats" in argv
    argv = [x for x in argv if x != "--stats"]
    D = base.build(4, 4, ROOT / "state" / "brain" / "candidate" / "data_card_step4.pkl")
    pairs, stats = build_pairs(D)
    print(json.dumps(stats, indent=1), flush=True)
    OUT.write_text(json.dumps(stats, indent=1), encoding="utf-8")
    if only_stats:
        return 0
    base.CAND.mkdir(parents=True, exist_ok=True)
    base.PAIRS = pairs
    base.build = lambda *a, **k: D
    return base.main(argv)


if __name__ == "__main__":
    sys.exit(main())
