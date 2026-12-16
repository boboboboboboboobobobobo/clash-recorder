"""Training data for the spot net: the same card at several spots, each continued by the live policy while the opponent keeps playing.

    python tools/spot_rollouts.py --seed0 150000 --seeds 40 [--procs 10] [--folder state/rl/spot/labels]

Offline only. The match, its forks and the rollouts are those of tools/rollout_probes.py. Whenever the teacher plays a troop or a building,
with probability --p-play, its own spot and --spots - 1 others from brain_policy.spot_candidates are played from identical copies of the
match, and all copies run on for HORIZONS seconds. Opponents are 0-3 levels above the real ones (by seed): the scripted opponent plays worse
than people, and boards where everything wins teach nothing.

File <seed>_<arch>.npz: x (brain_policy.spot_candidates features), xy, board (index), own (1 on the teacher's spot), y (the rollout vector of
rollout_probes: per horizon 5 outcomes + brain_q.state_vec, then ended, result), card / t / up per board, and for the win model of
tools/train_vwin.py vs (state_vec every 3 s of the main match) with the match result.
"""
from __future__ import annotations

import argparse
import copy
import os
import random
import sys
from pathlib import Path

import numpy as np

sys.path[:0] = [str(Path(__file__).resolve().parent.parent), str(Path(__file__).resolve().parent)]
import selfplay as sp  # noqa: E402
import brain_policy as policy  # noqa: E402
import brain_q as q  # noqa: E402
import rollout_probes as rp  # noqa: E402
from deck_sim import pmap  # noqa: E402

HORIZONS = (10.0, 20.0)
BASE_LEVEL = sp.ENEMY_LEVEL


def collect(job):
    arch, seed, folder, teacher, p_play, n_spots = job
    path = Path(folder) / f"{seed}_{arch}.npz"
    if path.exists():
        return 0
    up = seed % 4
    sp.ENEMY_LEVEL = BASE_LEVEL + up
    rng = random.Random(f"spot-{arch}-{seed}")
    m = rp.Match("ai@" + teacher, arch, seed)
    rows, boards, vs = [], [], []
    next_v = 3.0

    def hook(match, st, out):
        nonlocal next_v
        a = match.a
        if a.t >= next_v:
            next_v += 3.0
            vs.append(q.state_vec(st, sp.kb()))
        if out.get("action") != "play" or rng.random() >= p_play or match.ours.slot_of(out.get("card")) is None:
            return
        mem = copy.deepcopy(match.memory.get("_policy_mem", {}), match._shared())
        row = next((r for r in q.candidates(st, sp.kb(), mem)[1:] if r["play"]["card"] == out["card"]), None)
        if row is None:
            return
        pts, x = policy.spot_candidates(st, row["play"], sp.kb(), mem)
        if len(pts) < 3:
            return
        from crsim import arena as A          # the same short simulation at the measured troop speed, as a candidate input
        keep, A.PACE = A.PACE, A.REAL_PACE
        try:
            m2 = policy._sim_label().option_margins(st, [None] + [dict(row["play"], x=px, y=py) for px, py in pts], sp.kb(), memory={})[1:]
        finally:
            A.PACE = keep
        ox, oy = (float(v) for v in out["to_ref"])
        own = int(np.argmin([(px - ox) ** 2 + (py - oy) ** 2 for px, py in pts]))
        take = [own] + rng.sample([i for i in range(len(pts)) if i != own], min(n_spots - 1, len(pts) - 1))
        jitter = (rng.gauss(0, .35), rng.gauss(0, .35))
        got = []
        for i in take:
            f = match.fork()
            # the teacher's spot is played exactly where the teacher puts it (it can lie up to SPOT_SEP from the listed one)
            px, py = (ox, oy) if i == own else pts[i]
            if f.force_play(dict(row["play"], x=px, y=py), jitter):
                got.append((x[i], (px, py), float(i == own), f.rollout(HORIZONS), -5.0 if m2[i] is None else m2[i]))
        if len(got) < 3 or not got[0][2]:
            return
        rows.extend((len(boards), *g) for g in got)
        boards.append((out["card"], round(a.t, 2)))

    while m.tick(hook):
        pass
    s = m.summary()
    if not rows:
        return 0
    tmp = path.with_suffix(".tmp.npz")
    np.savez_compressed(tmp, board=np.array([r[0] for r in rows]), x=np.stack([r[1] for r in rows]), xy=np.array([r[2] for r in rows]),
                        own=np.array([r[3] for r in rows], np.float32), y=np.stack([r[4] for r in rows]), sim_real=np.array([r[5] for r in rows], np.float32),
                        card=np.array([b[0] for b in boards], dtype="U24"), t=np.array([b[1] for b in boards]), up=up,
                        horizons=np.array(HORIZONS, np.float32), vs=np.stack(vs), result=s["result"])
    os.replace(tmp, path)
    return len(boards)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--seed0", type=int, required=True)
    p.add_argument("--seeds", type=int, required=True)
    p.add_argument("--procs", type=int, default=10)
    p.add_argument("--folder", default="state/rl/spot/labels")
    p.add_argument("--teacher", default="data/brain/q.npz")
    p.add_argument("--p-play", type=float, default=0.35)
    p.add_argument("--spots", type=int, default=7)
    p.add_argument("--arch", default="every", help="every, a comma list of opponent decks, or live: one recorded opponent per seed")
    args = p.parse_args()
    Path(args.folder).mkdir(parents=True, exist_ok=True)
    jobs = [(k, s, args.folder, args.teacher, args.p_play, args.spots) for k, s in rp.match_list(args.arch, args.seed0, args.seeds)]
    jobs = [j for j in jobs if not (Path(args.folder) / f"{j[1]}_{j[0]}.npz").exists()]
    print("boards", sum(pmap(collect, jobs, args.procs)), "matches", len(jobs))
