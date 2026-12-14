"""Offline training data for tower protection. No live input or outputs.

Compare all playable cards to doing nothing from one identical simulator state.
Only the deployed card changes. No further deployments during these short probes.
Actual arena state is used only in the teacher. Inputs come from noisy observation.
"""
import argparse
import copy
import multiprocessing as mp
import os
from pathlib import Path
import random
import time

import numpy as np
import selfplay as sp
import brain_q as q
import brain_policy as policy

FOLDER = Path("state/rl/tower")


def fork_arena(a):
    b = a.clone()
    # clone() shares the lazily randomized stats cache. A probe must not change
    # future random draws or the specs seen by the original simulated game.
    if a.variant is not None:
        b.variant = copy.copy(a.variant)
        b.variant.rng = random.Random(0)
        b.variant.rng.setstate(a.variant.rng.getstate())
        b.variant._cache = a.variant._cache.copy()
    return b


def probe(a, play, jitter):
    b = fork_arena(a)
    if play:
        c, r = sp.T.ref_to_tile(round(play["x"]), round(play["y"]))
        if not b.deploy_card(0, play["card"], c+jitter[0], r+jitter[1], delay=sp.EXEC_LATENCY_S):
            return None
    out = []
    for _ in range(2):
        for _ in range(65):
            if b.over:
                break
            b.step(sp.DT)
        out.extend(((b.tower_dmg[0]-a.tower_dmg[0])/1000., (b.tower_dmg[1]-a.tower_dmg[1])/1000.,
                    sp._potential(b), b.crowns[1]-a.crowns[1], b.crowns[0]-a.crowns[0]))
    return np.asarray(out, np.float32)


def collect(job):
    arch, seed, folder, teacher = job
    path = folder / f"{seed}_{arch}.npz"
    if path.exists():
        return 0,0
    rows, outcomes, groups = [], [], []
    rng = random.Random(f"tower-{arch}-{seed}")
    next_t = 0.

    def observe(a, st, memory):
        nonlocal next_t
        if a.t < next_t or not any(h.get("card") and (h.get("cost") or 99) <= st["elixir"] for h in st["hand"]):
            return
        next_t = a.t + 1.8
        mem = copy.deepcopy(memory.get("_policy_mem", {}))
        opts = q.candidates(st, sp.kb(), mem)
        if len(opts) < 2:
            return
        x = q.psi(st, opts, sp.kb(), mem)
        jitter = (rng.gauss(0, .35), rng.gauss(0, .35))
        for i, opt in enumerate(opts):
            play = None if opt is None else policy.place(st, dict(opt["play"]), sp.kb(), copy.deepcopy(mem))
            y = probe(a, play, jitter)
            if y is not None:
                groups.append(round(a.t, 2))
                rows.append(x[i])
                outcomes.append(y)

    result = sp.play_match(("ai@" + teacher.as_posix(), arch, seed, True, "today"), observe=observe)
    if not rows or not result["plays"]:
        raise ValueError(f"empty match {seed} {arch}")
    tmp = path.with_suffix(".tmp.npz")
    np.savez_compressed(tmp, x=np.stack(rows), y=np.stack(outcomes), t=np.array(groups),
                        result=result["result"], lost=result["our_tower_lost"], dealt=result["their_tower_lost"])
    os.replace(tmp, path)
    return len(set(groups)),len(groups)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--seed0", type=int, required=True)
    p.add_argument("--seeds", type=int, required=True)
    p.add_argument("--procs", type=int, default=10)
    p.add_argument("--folder", type=Path, default=FOLDER/"labels")
    p.add_argument("--teacher", type=Path, default=q.WEIGHTS, help="Policy to play the main match")
    a = p.parse_args()
    if q.load(a.teacher) is None:
        p.error("Missing or incompatible teacher")
    a.folder.mkdir(parents=True, exist_ok=True)
    jobs = [(k, s, a.folder, a.teacher) for s in range(a.seed0,a.seed0+a.seeds) for k in sp.BASE5 + list(sp.META)]
    t0 = time.time()
    ng = nx = 0
    with mp.Pool(a.procs) as pool:
        for i,(g,x) in enumerate(pool.imap_unordered(collect, jobs),1):
            ng += g
            nx += x
            if i == 1 or i%17==0:
                print(i,len(jobs),"new boards",ng,"actions",nx,"seconds",round(time.time()-t0),flush=True)
