"""Placement benchmark: the fixed spot menu (as the live AI uses it) against learned placement, on held-out samples.

    python tools/place2_bench.py [--weights data/brain/place2.npz] [--set holdout|recent|both] [--perturb 4] [--horizon 12]

For each held-out sample (a state and the card played there, tools/place2_data.py) the contenders choose a tile:
  menu      the live AI's choice: brain_policy.rank, best non-shadow option of that card (the fixed spots + the defense round guardrails)
  learned   brain_place2 argmax over the legal grid
  learned+  brain_place2's top LS_K tiles, the best of them by the 9 s crsim rollout (what the live hook does)
  simgrid   the best tile of the whole grid by the 9 s rollout (the teacher itself)
  random    a seeded random legal tile
Judges (margin over HOLD, elixir units, higher is better):
  j9        the 9 s rollout on the recorded state (the teacher: learned+ and simgrid are partly graded on their own exam here)
  robust    mean over --perturb copies of the state with every enemy unit moved (gauss --jitter tiles), its hp scaled by U(0.7, 1.0), rolled
            out --horizon s. Not what the teacher saw; a chooser that only fits the deterministic 9 s rollout loses here.
Paired differences against menu are reported with a 95 % interval (1.96 x standard error).
"""
from __future__ import annotations

import argparse
import copy
import json
import math
import random
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tools")]

import brain_feats as bf  # noqa: E402
import brain_place2 as P2  # noqa: E402
import brain_policy as bp  # noqa: E402
import sim_label as sl  # noqa: E402
import train_place2 as TP  # noqa: E402
from clash_recorder import tiles as T  # noqa: E402

LS_K = 8


def menu_choice(s: dict, kb: dict):
    st = s["state"]
    try:
        r = bp.rank(st, kb, memory={})
    except Exception:  # noqa: BLE001
        return None
    for x in r:
        p = x["play"]
        if p is not None and not p.get("shadow") and p.get("card") == s["card"]:
            return float(p["x"]), float(p["y"])
    return None


def perturbed(st: dict, rng: random.Random, jitter: float) -> dict:
    s2 = copy.deepcopy(st)
    for u in s2.get("enemy_units") or []:
        if isinstance(u.get("x"), (int, float)) and isinstance(u.get("y"), (int, float)):
            u["x"] = float(u["x"]) + rng.gauss(0, jitter) * 21.0
            u["y"] = float(u["y"]) + rng.gauss(0, jitter) * T.ROW_PITCH
            if isinstance(u.get("hp"), (int, float)):
                u["hp"] = float(u["hp"]) * rng.uniform(0.7, 1.0)
    return s2


def margins(st: dict, card: str, xys: list, kb: dict, horizon: float) -> list:
    cost = float(bf.card_info(card, kb)["cost"] or 3.0)
    opts = [None] + [{"card": card, "cost": cost, "slot": 0, "x": x, "y": y} for x, y in xys]
    m = sl.option_margins(st, opts, kb, horizon=horizon)[1:]
    return [np.nan if v is None else v for v in m]


def ci(d: list) -> str:
    d = np.array(d, float)
    d = d[np.isfinite(d)]
    if not len(d):
        return "n/a"
    return "%+.3f +- %.3f (n %d)" % (d.mean(), 1.96 * d.std() / math.sqrt(len(d)), len(d))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--weights", default=str(ROOT / "data" / "brain" / "place2.npz"))
    ap.add_argument("--set", default="both")
    ap.add_argument("--perturb", type=int, default=4)
    ap.add_argument("--jitter", type=float, default=0.6)
    ap.add_argument("--horizon", type=float, default=12.0)
    ap.add_argument("--every", type=int, default=2)
    ap.add_argument("--out", default=str(ROOT / "state" / "brain" / "place2_bench.json"))
    a = ap.parse_args(argv)
    sl.CLIP = 30.0
    kb = json.loads((ROOT / "cards.json").read_text(encoding="utf-8"))
    net = P2.load(Path(a.weights))
    assert net is not None, "no weights at %s" % a.weights
    sets = []
    if a.set in ("holdout", "both"):
        data = TP.load_set(ROOT / "state" / "brain" / "place2_labels.pkl", ROOT / "state" / "brain" / "policy_cache.pkl")
        names = sorted({s["match"] for s in data})
        cut = names[int(len(names) * (1 - TP.HOLDOUT))]
        sets.append(("holdout", [s for s in data if s["match"] >= cut]))
    if a.set in ("recent", "both"):
        sets.append(("recent", TP.load_set(ROOT / "state" / "brain" / "place2_labels_recent70.pkl",
                                           ROOT / "state" / "brain" / "policy_cache_recent70.pkl")))
    names = ("menu", "learned", "learned+", "simgrid", "random")
    report = {}
    for set_name, samples in sets:
        samples = samples[:: a.every]
        j9 = {k: [] for k in names}
        rob = {k: [] for k in names}
        for si, s in enumerate(samples):
            rng = random.Random(si)
            m = s["m"]
            ok = np.isfinite(m)
            tiles = s["tiles"]
            xy = [T.tile_to_ref(c, r) for c, r in tiles]
            fr = bf.frame_from_state(s["state"])
            sc = P2.forward(net, P2.features(fr, s["card"], tiles, kb))
            sc[~ok] = -1e9
            mc = menu_choice(s, kb)
            if mc is None:
                continue
            top = np.argsort(-sc)[:LS_K]
            choice = {
                "menu": mc,
                "learned": xy[int(sc.argmax())],
                "learned+": xy[int(top[np.nanargmax(m[top])])],
                "simgrid": xy[int(np.nanargmax(m))],
                "random": xy[rng.choice(list(np.where(ok)[0]))],
            }
            pts = [choice[k] for k in names]
            base = margins(s["state"], s["card"], pts, kb, 9.0)
            for k, v in zip(names, base):
                j9[k].append(v)
            acc = np.zeros(len(names))
            for p in range(a.perturb):
                acc += np.array(margins(perturbed(s["state"], rng, a.jitter), s["card"], pts, kb, a.horizon), float)
            for k, v in zip(names, acc / a.perturb):
                rob[k].append(v)
            if (si + 1) % 200 == 0:
                print(set_name, si + 1, "/", len(samples), flush=True)
        r = {"n": len(j9["menu"])}
        for judge, d in (("j9", j9), ("robust", rob)):
            r[judge] = {k: round(float(np.nanmean(d[k])), 3) for k in names}
            r[judge + "_vs_menu"] = {k: ci([x - y for x, y in zip(d[k], d["menu"])]) for k in names if k != "menu"}
        report[set_name] = r
        print(set_name, json.dumps(r, indent=1), flush=True)
    Path(a.out).write_text(json.dumps(report, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
