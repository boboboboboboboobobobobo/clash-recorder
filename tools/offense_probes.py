"""Label offensive opportunities in self-play with simulated defensive responses.

Opponent hand, policy and arena are teacher-only. Inference sees brain_q.psi
from the delayed noisy board. A counterfactual plays at most one of our cards.
"""
from pathlib import Path
import argparse
import copy
import multiprocessing as mp
import os
import random
import time

import numpy as np
import selfplay as sp
import brain_q as q
import brain_policy as policy
from tower_probes import fork_arena

ROOT = Path("state/rl/offense")


def reply_probe(arena, enemy, hand, next_reply, play, jitter):
    b = fork_arena(arena)
    bot, cards = copy.deepcopy(enemy), copy.deepcopy(hand)
    if play:
        c, r = sp.T.ref_to_tile(round(play["x"]), round(play["y"]))
        if not b.deploy_card(0, play["card"], c+jitter[0], r+jitter[1], delay=sp.EXEC_LATENCY_S):
            return None
    y = []
    for _ in range(2):
        for _ in range(95):
            if b.over:
                break
            b.step(sp.DT)
            if b.t >= next_reply and not b.over:
                next_reply += sp.DECISION_S
                response = bot.decide(b, cards)
                if response is not None:
                    name, x, z = response
                    slot = cards.slot_of(name)
                    if slot is not None and b.deploy_card(1, name, x, z, delay=.3):
                        cards.play(slot)
        y.extend(((b.tower_dmg[0]-arena.tower_dmg[0])/1000.,
                  (b.tower_dmg[1]-arena.tower_dmg[1])/1000.,
                  sp._potential(b), b.crowns[1]-arena.crowns[1], b.crowns[0]-arena.crowns[0]))
    return np.array(y, np.float32)


def collect(job):
    arch, seed, folder, teacher, unlock = job
    path = folder / f"{seed}_{arch}.npz"
    if path.exists():
        return 0, 0
    rng = random.Random(f"reply-{arch}-{seed}")
    xs, ys, times = [], [], []
    next_t = 0.
    affordable = set()

    def observe(a, st, memory, bot, hand, next_reply):
        nonlocal next_t, affordable
        if a.t > sp.REGULATION_S-19:
            return
        ready = {h["card"] for h in st["hand"] if h.get("card") and (h.get("cost") or 99) <= st["elixir"]}
        new = ready - affordable
        affordable = ready
        if unlock:
            if not new:
                return
        else:
            if not ready or a.t < next_t:
                return
            next_t = a.t + rng.uniform(2.3, 3.6)
        mem = copy.deepcopy(memory.get("_policy_mem", {}))
        opts = q.candidates(st, sp.kb(), mem)
        if len(opts) < 2:
            return
        x = q.psi(st, opts, sp.kb(), mem)
        jitter = (rng.gauss(0,.35), rng.gauss(0,.35))
        for i, opt in enumerate(opts):
            play = None if opt is None else policy.place(st, dict(opt["play"]), sp.kb(), copy.deepcopy(mem))
            y = reply_probe(a, bot, hand, next_reply, play, jitter)
            if y is not None:
                times.append(round(a.t,2))
                xs.append(x[i])
                ys.append(y)

    game = sp.play_match(("ai@" + teacher.as_posix(), arch, seed, True, "today"), observe_reply=observe)
    if not xs or not game["plays"]:
        raise ValueError((arch, seed, "missing decisions"))
    tmp = path.with_suffix(".tmp.npz")
    np.savez_compressed(tmp, x=np.stack(xs), y=np.stack(ys), t=np.array(times),
                        result=game["result"], lost=game["our_tower_lost"], dealt=game["their_tower_lost"])
    os.replace(tmp, path)
    return len(set(times)), len(xs)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--seed0", type=int, required=True)
    p.add_argument("--seeds", type=int, required=True)
    p.add_argument("--procs", type=int, default=10)
    p.add_argument("--teacher", type=Path, default=q.WEIGHTS)
    p.add_argument("--folder", type=Path, default=ROOT/"labels")
    p.add_argument("--unlock", action="store_true", help="Sample transitions in affordability instead of periodic boards")
    args = p.parse_args()
    if q.load(args.teacher) is None:
        p.error("Missing model")
    args.folder.mkdir(parents=True,exist_ok=True)
    jobs = [(k,s,args.folder,args.teacher,args.unlock) for s in range(args.seed0,args.seed0+args.seeds) for k in sp.ARCHETYPES]
    t = time.time()
    boards = actions = 0
    with mp.Pool(args.procs) as pool:
        for i, (g,x) in enumerate(pool.imap_unordered(collect,jobs),1):
            boards += g
            actions += x
            if i == 1 or not i % 17:
                print(i,len(jobs),"new boards",boards,"actions",actions,"seconds",round(time.time()-t),flush=True)
