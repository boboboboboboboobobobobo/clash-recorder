"""Simulated value of every policy option: the AI's 'reasoning' signal.

    python tools/sim_label.py [--procs 10] [--horizon 9] [--limit N]

For every cached decision state (state/brain/policy_cache.pkl, the same states train_policy uses) and every option brain_options gives there
(HOLD first), the state is rebuilt in the arena simulator (crsim.fromstate.build_arena), the option is deployed and the next HORIZON seconds are
simulated (planner.Planner.rollout: our card pays its elixir, the enemy troops on the board keep walking). Each option gets its margin over
HOLD in elixir units (planner.evaluate: tower hp, material, leak, reserve). The net then gets that margin as an input and as a teacher.

So the AI is not only copying what the rule bot did: for every card it can see what the simulated game says that card does there -- who
wins the fight, whether the tower is saved, whether elixir is wasted.

Output: state/brain/sim_labels.pkl  {match name: {k: [margin per option] }}.
"""
from __future__ import annotations

import argparse
import json
import math
import multiprocessing as mp
import pickle
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

OUT = ROOT / "state" / "brain" / "sim_labels.pkl"
CACHE = ROOT / "state" / "brain" / "policy_cache.pkl"
HORIZON = 9.0
DT = 0.4
CLIP = 15.0

_KB = None


def _kb():
    global _KB
    if _KB is None:
        _KB = json.loads((ROOT / "cards.json").read_text(encoding="utf-8"))
    return _KB


def option_margins(st: dict, opts: list, kb: dict, horizon: float = HORIZON, dt: float = DT, memory=None) -> list:
    """Margin over HOLD (elixir units) of each option on this recorder state; HOLD is 0. None where the sim cannot place it."""
    import planner as P
    import brain_feats as bf
    from clash_recorder import tiles as T
    from crsim import fromstate as FS
    pl = P.Planner(st, kb, memory if memory is not None else {}, budget_ms=1e9)
    base = FS.build_arena(st, memory=pl.memory, info=pl.info)
    base.troop_tower_soft = list(P.TOWER_SOFT)
    ctx = {"reserve_pen": 0.0, "res_k": P.RES_K}
    w = P.evaluate(pl.rollout(base, None, dt, horizon=horizon), base, ctx)[0]
    out = []
    for o in opts:
        if o is None:
            out.append(0.0)
            continue
        try:
            c, r = T.ref_to_tile(float(o["x"]), float(o["y"]))
            spell = bf.card_info(o.get("card"), kb)["kind"] == "spell"
            cand = P.Cand(o.get("card"), o.get("slot"), float(o.get("cost") or 0.0), c, r, "brain", spell=spell)
            s = P.evaluate(pl.rollout(base, cand, dt, horizon=horizon), base, ctx)[0]
            out.append(max(-CLIP, min(CLIP, float(s - w))))
        except Exception:  # noqa: BLE001
            out.append(None)
    return out


def _job(args):
    name, states, step, horizon = args
    import brain_feats as bf
    import brain_options as bo
    import brain_policy as bp
    kb = _kb()
    res = {}
    for k in range(0, len(states), step):
        st = states[k]
        try:
            frame = bf.frame_from_state(st)
            opts = bo.options_frame(frame, kb, bp._hand(st))
            if len(opts) <= 1:
                continue
            res[k] = option_margins(st, opts, kb, horizon)
        except Exception:  # noqa: BLE001
            continue
    return name, res


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--procs", type=int, default=10)
    ap.add_argument("--step", type=int, default=1)
    ap.add_argument("--horizon", type=float, default=HORIZON)
    ap.add_argument("--limit", type=int, default=0)
    a = ap.parse_args(argv)
    cache = pickle.load(open(CACHE, "rb"))
    ms = cache["matches"][: a.limit or None]
    done = pickle.load(open(OUT, "rb")) if OUT.exists() else {}
    jobs = [(m["name"], m["states"], a.step, a.horizon) for m in ms if m["name"] not in done]
    print("matches to label:", len(jobs), "already:", len(done), flush=True)
    t0 = time.time()
    with mp.Pool(a.procs) as pool:
        for i, (name, res) in enumerate(pool.imap_unordered(_job, jobs, chunksize=1)):
            done[name] = res
            if (i + 1) % 20 == 0 or i + 1 == len(jobs):
                pickle.dump(done, open(OUT, "wb"))
                print("%d/%d  %.0fs" % (i + 1, len(jobs), time.time() - t0), flush=True)
    pickle.dump(done, open(OUT, "wb"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
