"""tools/eval_bot.py sub-scores for the learned policy (brain_policy) in place of advise.advise, on the same archived decision states.

    python tools/eval_policy.py [--seeds 0,1,2]        # needs state/brain/policy_cache.pkl (tools/policy_cache.py) and data/brain/policy_s*.npz

Per seed: only that seed's held-out test matches (the policy never saw them in training); the rules' decisions on the same states come
from the cache (eval_bot's pinned replay of the current advisor). Scored with eval_bot.score (defence, spell, hold_hit, cap, dead,
outcome); the outcome library is built from every cached match as eval_bot does. Saved data only.
"""
from __future__ import annotations

import argparse
import json
import multiprocessing as mp
import pickle
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

import eval_bot as eb  # noqa: E402

CACHE = ROOT / "state" / "brain" / "policy_cache.pkl"
OUT = ROOT / "state" / "brain" / "policy_eval_bot.json"
_KB = {}


def _decide_match(job):
    name, states, path = job[:3]
    budget = len(job) > 3 and job[3]
    block = -1e9                       # --budget: after a play, wait the elixir regeneration time of its cost (replays never spend elixir)
    import brain_policy as bp
    if "kb" not in _KB:
        _KB["kb"] = json.loads((ROOT / "cards.json").read_text(encoding="utf-8"))
    res = []
    memory: dict = {}
    for st in states:
        try:
            p = bp.pick(st, _KB["kb"], Path(path), memory)
        except Exception as exc:     # noqa: BLE001
            res.append({"a": "error", "c": None, "s": None, "x": None, "y": None, "plan": [], "r": repr(exc)[:80]})
            continue
        t = float(st.get("game_t") or st.get("t") or 0.0)
        if p is not None and budget:
            if t < block:
                p = None
            else:
                rate = 1.0 / 2.8 if t < 120 else 2.0 / 2.8 if t < 240 else 3.0 / 2.8
                block = t + float(p.get("cost") or 3.0) / rate
        if p is None:
            res.append({"a": "hold", "c": None, "s": None, "x": None, "y": None, "plan": [], "r": "policy"})
        else:
            res.append({"a": "play", "c": p["card"], "s": p["slot"], "x": p["x"], "y": p["y"], "plan": [p["card"]], "r": "policy"})
    return name, res


def agree(a: list, b: list) -> tuple:
    same = n = 0
    for x, y in zip(a, b):
        n += 1
        xp, yp = x["a"] == "play" and x["c"], y["a"] == "play" and y["c"]
        same += 1 if (not xp and not yp) or (xp and yp and x["c"] == y["c"]) else 0
    return same, n


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seeds", default="0,1,2")
    ap.add_argument("--procs", type=int, default=12)
    ap.add_argument("--models", default="policy,policy_imit")
    ap.add_argument("--dir", default="data/brain", help="folder holding <model>_s<seed>.npz (e.g. a candidate folder)")
    ap.add_argument("--out", default=str(OUT))
    ap.add_argument("--budget", action="store_true", help="charge elixir: after a play, no play until its cost has regenerated")
    a = ap.parse_args(argv)
    a.procs = min(a.procs, 4)
    with open(CACHE, "rb") as f:
        cache = pickle.load(f)
    ctx, evidence = cache["ctx"], cache["evidence"]
    rules = {m["name"]: m["rules"] for m in cache["matches"]}
    stats = eb.Stats(ROOT)
    lib = eb.build_outcome_library(ctx)
    out = {}
    keys = ["defence", "spell", "hold_hit", "cap", "dead", "outcome"]
    print("%-22s %8s " % ("", "SUMMARY") + " ".join("%9s" % k for k in keys) + "  card-agree  play-rate")
    for s in [int(x) for x in a.seeds.split(",")]:
        for model in a.models.split(","):
            path = ROOT / a.dir / ("%s_s%d.npz" % (model, s))
            if not path.exists():
                continue
            test = set(np.load(path)["test_names"].tolist())
            sub = [(m, st) for m, st in ctx if m.name in test and m.name in rules]
            with mp.Pool(a.procs) as pool:
                dec = dict(pool.map(_decide_match, [(m.name, st, str(path), a.budget) for m, st in sub], chunksize=1))
            rdec = {m.name: rules[m.name] for m, _ in sub}
            if a.budget:   # the same elixir charge for the rules, so both are judged on equal terms
                def _charge(states, ds):
                    out, block = [], -1e9
                    for st, d in zip(states, ds):
                        t = float(st.get("game_t") or st.get("t") or 0.0)
                        if d["a"] == "play" and d["c"]:
                            if t < block:
                                d = {"a": "hold", "c": None, "s": None, "x": None, "y": None, "plan": [], "r": "budget"}
                            else:
                                rate = 1.0 / 2.8 if t < 120 else 2.0 / 2.8 if t < 240 else 3.0 / 2.8
                                block = t + float(stats.cost(d["c"]) or 3.0) / rate
                        out.append(d)
                    return out
                rdec = {m.name: _charge(st, rules[m.name]) for m, st in sub}
            rows = {}
            for tag, d in (("rules", rdec), (model, dec)):
                if tag == "rules" and ("rules", s) in out and not a.budget:
                    rows[tag] = out[("rules", s)]
                    continue
                r = eb.score(sub, d, stats, evidence, lib)
                sm, n = agree(sum((d[k] for k in d), []), sum((rdec[k] for k in d), []))
                r["card_agree"] = round(sm / max(n, 1), 4)
                allp = sum((d[k] for k in d), [])
                r["play_rate"] = round(sum(1 for x in allp if x["a"] == "play") / max(len(allp), 1), 4)
                r["errors"] = sum(1 for x in allp if x["a"] == "error")
                rows[tag] = r
                out[(tag, s)] = r
            for tag, r in rows.items():
                print("%-22s %8.2f " % ("s%d %s" % (s, tag), r["summary"]) + " ".join(
                    "%9s" % (("%.2f" % r["sub"][k]) if k in r["sub"] else "-") for k in keys) + "  %9.3f  %9.3f" % (r["card_agree"], r["play_rate"]))
            print("   matches %d, states %d, detail %s" % (len(sub), sum(len(x) for _, x in sub), json.dumps(rows[model]["detail"])), flush=True)
    Path(a.out).write_text(json.dumps({"%s_s%d" % k: v for k, v in out.items()}, indent=1), encoding="utf-8")
    print("wrote", a.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
