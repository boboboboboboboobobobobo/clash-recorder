"""Paired full-policy rollouts: training labels where BOTH sides keep playing after the option under test. Offline only.

    python tools/rollout_probes.py --seed0 80000 --seeds 20 --teacher data/brain/q.npz [--procs 11] [--folder state/rl/rollout/labels]
    python tools/rollout_probes.py --check            # Match reproduces selfplay.play_match, and forks do not disturb the main match

tools/tower_probes.py / tools/offense_probes.py compare the options of one board from a cloned arena, but our side deploys nothing more
during the probe: WAIT means "nothing for 13-19 s" and a tank is never supported, so those labels overstate playing now and understate a
push built from two cards. Here every option is continued by the teacher policy itself:

    play X now, then the teacher decides as usual      vs      hold for HOLD_S seconds, then the teacher decides as usual

from the same forked match (arena, both hands, the scripted opponent, the perceiver, the engine's memory and every random stream) for
HORIZONS seconds, through the end of the match when it comes first. The difference is the teacher's own advantage of playing X now, so
acting greedily on it is one step of policy improvement.

Match is selfplay.play_match's honest loop as a steppable, forkable object: the same order of operations and the same random streams.

Boards are probed (a) every GAP seconds and (b) at a share of the moments the teacher itself is about to play, so its own plays are
tested against holding as well.

With --spots K every card is tested at up to K spots of different lane / depth (brain_q.candidates): the ranker's best spot, placed as
the live path places it, and the best spots of other classes exactly where the ranker put them.

Label file <seed>_<arch>.npz: x (rows of brain_q.psi; the first row of a board is WAIT), t (board time), card (name per row, "" = WAIT),
pick (1 on the row the teacher chose at that board), alt (1 on an alternative spot), spot (the ranker's name of the spot), yd (one
row per board: the label of the teacher's own, undisturbed continuation; on a board where it plays that is its picked row), y = for each horizon N_OUT values [damage to our towers / 1000, damage to enemy
towers / 1000, material potential, enemy crowns gained, our crowns gained] followed by the brain_q.state_vec of the perceived board at
that moment (N_S values, the input of the win-probability model of tools/train_rollout_q.py), then [match ended inside the rollout
(0/1), its result (-1/0/1, 0 when not ended)].
"""
from __future__ import annotations

import argparse
import copy
import multiprocessing as mp
import os
import random
import sys
import time
from pathlib import Path

import numpy as np

sys.path[:0] = [str(Path(__file__).resolve().parent.parent), str(Path(__file__).resolve().parent)]
import selfplay as sp  # noqa: E402
import brain_q as q  # noqa: E402
import brain_policy as policy  # noqa: E402

FOLDER = Path("state/rl/rollout")
HORIZONS = (6.0, 12.0, 20.0)
HOLD_S = 3.0
N_OUT = 5
BASE_LEVEL = sp.ENEMY_LEVEL
LEVELS_BY_SEED = os.environ.get("PROBE_LEVELS_BY_SEED") == "1"        # opponents 0-3 levels above the real ones, by seed


CROWD = int(os.environ.get("PROBE_CROWD") or 0)

def fork_arena(a):
    """Arena.clone() shares the Variant (lazily randomised card stats + its random stream): a fork gets its own copy."""
    b = a.clone()
    if a.variant is not None:
        b.variant = copy.copy(a.variant)
        b.variant.rng = random.Random(0)
        b.variant.rng.setstate(a.variant.rng.getstate())
        b.variant._cache = a.variant._cache.copy()
    return b


def opponent_deck(arch: str) -> list:
    """A tools/selfplay.py archetype, or "live<k>": the k-th opponent of the recorded matches."""
    if arch not in sp.ARCHETYPES and arch.startswith("live"):
        from deck_sim import live_opponents
        sp.ARCHETYPES.update({f"live{k}": d for k, (_, d) in enumerate(live_opponents())})
    return sp.ARCHETYPES[arch]


def match_list(arch: str, seed0: int, seeds: int) -> list:
    """(opponent, seed): every archetype on every seed, or with "live" one recorded opponent per seed."""
    if arch == "live":
        from deck_sim import live_opponents
        n = len(live_opponents())
        return [(f"live{s % n}", s) for s in range(seed0, seed0 + seeds)]
    return [(k, s) for s in range(seed0, seed0 + seeds) for k in (list(sp.ARCHETYPES) if arch == "every" else arch.split(","))]


class Match:
    """One honest self-play match of `engine` (our side) against the scripted deck `arch`."""

    def __init__(self, engine: str, arch: str, seed: int, deck: str = ""):
        from crsim.variant import REAL, HonestPerceiver, Variant
        from crsim.arena import REAL_PACE
        self.engine, self.arch, self.seed = engine, arch, seed
        rng = random.Random(f"{arch}-{seed}")
        self.lvl = sp.ENEMY_LEVEL + rng.choice((-1, -1, 0, 0))
        a = sp.Arena(levels=[dict(sp.TRUE_LEVELS), {}], record=True, **sp.TOWER_HP)
        a.default_level = [4, self.lvl]
        a.variant = Variant(seed)
        if REAL:
            a.pace, a.charge_run = REAL_PACE, True
        self.a = a
        names = os.environ.get("PROBE_DECKS", "today").split(",")        # several names: one after the other by seed
        self.ours = sp.Hand(sp.DECKS[deck or names[seed % len(names)]], random.Random(f"us-{seed}"))
        self.theirs = sp.Hand(opponent_deck(arch), random.Random(f"them-{arch}-{seed}"))
        self.per = HonestPerceiver(typing_rate=0.6, swarm_badges=1, seed=seed, jitter_px=6.0, elixir_noise=1.0)
        self.hist: list = []
        self.exec_rng = random.Random(f"exec-{seed}")
        self.bot = sp.make_bot(seed, arch, random.Random(f"bot-{arch}-{seed}"), self.lvl, punish=True)
        self.memory: dict = {}
        self.next_dec, self.next_bot, self.last_batch = 0.3, 0.55, -9.0
        self.end = sp.REGULATION_S
        self.nid = 0
        self.plays = 0
        self.done = False
        self.hold_until = -1.0          # rollouts: our plays are suppressed until then (the WAIT option)

    def _shared(self) -> dict:
        """deepcopy memo: read-only card knowledge is shared, not copied."""
        memo = {id(sp.kb()): sp.kb()}
        lo = getattr(self.per, "_live_opp", None)
        for name in ("kb", "table"):
            v = getattr(lo, name, None)
            if v is not None:
                memo[id(v)] = v
        return memo

    def state_now(self) -> dict:
        """The recorder-like state the engine would be given now, read through a COPY of the perceiver (the match is not disturbed)."""
        k = max(0, len(self.hist) - 1 - int(round(sp.HONEST_DELAY_S / sp.DT)))
        st = copy.deepcopy(self.per, self._shared()).state(self.hist[k], self.ours.hand, self.ours.queue[0])
        st["elixir"] = round(self.a.elixir[0], 2)
        st["t"] = round(self.a.t, 2)
        return st

    def fork(self) -> "Match":
        m = Match.__new__(Match)
        memo = self._shared()
        m.engine, m.arch, m.seed, m.lvl = self.engine, self.arch, self.seed, self.lvl
        m.a = fork_arena(self.a)
        m.ours, m.theirs, m.bot, m.per, m.memory = copy.deepcopy((self.ours, self.theirs, self.bot, self.per, self.memory), memo)
        m.hist = list(self.hist)                       # snapshots are only read
        m.exec_rng = random.Random(0)
        m.exec_rng.setstate(self.exec_rng.getstate())
        m.next_dec, m.next_bot, m.last_batch = self.next_dec, self.next_bot, self.last_batch
        m.end, m.nid, m.plays, m.done, m.hold_until = self.end, self.nid, self.plays, self.done, self.hold_until
        return m

    def tick(self, hook=None) -> bool:
        """One DT of the match; False once it is over. hook(match, state, out) runs at each of our decision points, after the engine
        decided `out` and before its plays are executed."""
        a = self.a
        if a.over or self.done:
            return False
        a.step(sp.DT)
        self.hist.append(a.clone())
        if len(self.hist) > 8:
            self.hist.pop(0)
        if a.t >= self.end - 1e-9:
            if a.t < sp.REGULATION_S + sp.OVERTIME_S and a.crowns[0] == a.crowns[1] and self.end == sp.REGULATION_S:
                self.end = sp.REGULATION_S + sp.OVERTIME_S
            else:
                self.done = True
                return False
        if self.end > sp.REGULATION_S and a.crowns[0] != a.crowns[1]:
            self.done = True
            return False
        if a.t >= self.next_bot:
            self.next_bot += sp.DECISION_S
            d = self.bot.decide(a, self.theirs)
            if d is not None:
                c, x, y = d
                slot = self.theirs.slot_of(c)
                self.nid += 1
                if slot is not None and a.deploy_card(1, c, x, y, delay=0.3, tag=("card", c, -self.nid)):
                    self.theirs.play(slot)
                    self.per.note_enemy_play(c, a.t, is_spell=sp.C.is_spell(c))
        if a.t >= self.next_dec:
            self.next_dec += sp.HONEST_DECISION_S
            if a.t - self.last_batch < sp.COOLDOWN_S:
                return True
            k = max(0, len(self.hist) - 1 - int(round(sp.HONEST_DELAY_S / sp.DT)))
            st = self.per.state(self.hist[k], self.ours.hand, self.ours.queue[0])
            st["elixir"] = round(a.elixir[0], 2)
            st["t"] = round(a.t, 2)
            try:
                out = sp.engine_call(self.engine, st, self.memory)
            except Exception as exc:        # noqa: BLE001
                out = {"action": "wait", "why": repr(exc)}
            if hook is not None:
                hook(self, st, out)
            if out.get("action") != "play" or a.t < self.hold_until:
                return True
            done = 0
            for p in (out.get("plan") or [out])[:2]:
                slot = p.get("slot")
                if slot is None or not (0 <= slot < 4):
                    continue
                card = self.ours.hand[slot]
                if p.get("card") and p["card"] != card:
                    continue
                x, y = sp.T.ref_to_tile(*p["to_ref"])
                if self.exec_rng.random() < 0.05:
                    continue
                x, y = x + self.exec_rng.gauss(0, 0.35), y + self.exec_rng.gauss(0, 0.35)
                if a.deploy_card(0, card, x, y, delay=sp.EXEC_LATENCY_S):
                    self.ours.play(slot)
                    done += 1
                    self.plays += 1
            if done:
                self.last_batch = a.t
        return True

    def force_play(self, play: dict, jitter=(0.0, 0.0)) -> bool:
        """Deploy `play` (a placed brain_policy play) now, in place of this tick's decision."""
        slot = self.ours.slot_of(play["card"])
        if slot is None:
            return False
        c, r = sp.T.ref_to_tile(round(play["x"]), round(play["y"]))
        if not self.a.deploy_card(0, play["card"], c + jitter[0], r + jitter[1], delay=sp.EXEC_LATENCY_S):
            return False
        self.ours.play(slot)
        self.plays += 1
        self.last_batch = self.a.t
        return True

    def result(self) -> int:
        a = self.a
        hp = a.tower_hps()

        def ratio(team):
            mx = sum((a.towers[team][k].max_hp if a.towers[team].get(k) is not None else 1.0) for k in ("left", "right", "king"))
            return sum(hp[(team, k)] for k in ("left", "right", "king")) / max(1.0, mx)
        if a.crowns[0] != a.crowns[1]:
            return 1 if a.crowns[0] > a.crowns[1] else -1
        r0, r1 = ratio(0), ratio(1)
        return 0 if abs(r0 - r1) < 1e-3 else (1 if r0 > r1 else -1)

    def summary(self) -> dict:
        a = self.a
        return {"result": self.result(), "crowns": list(a.crowns), "t": round(a.t, 1), "our_tower_lost": round(a.tower_dmg[0]),
                "their_tower_lost": round(a.tower_dmg[1]), "plays": self.plays}

    def rollout(self, horizons=HORIZONS) -> np.ndarray:
        """Continue with both policies; the label vector of the module docstring."""
        a = self.a
        t0, d0, c0 = a.t, list(a.tower_dmg), list(a.crowns)
        out = []
        for h in horizons:
            while a.t < t0 + h - 1e-9 and self.tick():
                pass
            out.extend(((a.tower_dmg[0] - d0[0]) / 1000.0, (a.tower_dmg[1] - d0[1]) / 1000.0, sp._potential(a),
                        a.crowns[1] - c0[1], a.crowns[0] - c0[0]))
            out.extend(q.state_vec(self.state_now(), sp.kb()).tolist())
        ended = a.over or self.done
        out.extend((1.0 if ended else 0.0, float(self.result()) if ended else 0.0))
        return np.asarray(out, np.float32)


def collect(job):
    arch, seed, folder, teacher, lo, hi, hold_s, horizons, p_play, spots = job
    path = folder / f"{seed}_{arch}.npz"
    if path.exists():
        return 0, 0
    sp.ENEMY_LEVEL = BASE_LEVEL + (seed % 4 if LEVELS_BY_SEED else 0)
    rng = random.Random(f"rollout-{arch}-{seed}")
    m = Match("ai@" + teacher.as_posix(), arch, seed)
    xs, ys, ts, names, picks, alts, where, yds = [], [], [], [], [], [], [], []
    next_t = rng.uniform(1.0, hi)
    crowd_t = [0.0]

    def hook(match, st, out):
        nonlocal next_t
        a = match.a
        playing = out.get("action") == "play"
        # CROWD (env PROBE_CROWD=N): also probe when N or more enemy bodies are on our half, at most every 4 s. Periodic boards alone
        # hold 3+ enemy bodies in front of a candidate card on 5 % of the boards (2026-12-19, 8,268 boards).
        crowd = CROWD and a.t >= crowd_t[0] and sum(1 for u in st.get("enemy_units") or [] if isinstance(u.get("y"), (int, float))
                                                     and u["y"] >= q.OWN_HALF_Y - 20) >= CROWD
        if not ((playing and rng.random() < p_play) or a.t >= next_t or crowd):
            return
        if not any(h.get("card") and (h.get("cost") or 99) <= st["elixir"] for h in st["hand"]):
            return
        mem = copy.deepcopy(match.memory.get("_policy_mem", {}), match._shared())
        opts = q.candidates(st, sp.kb(), mem, spots)
        if len(opts) < 2:
            return
        if a.t >= next_t:
            next_t = a.t + rng.uniform(lo, hi)
        crowd_t[0] = a.t + 4.0
        x = q.psi3(st, opts, sp.kb(), mem)
        chosen = out.get("card") if playing else ""
        jitter = (rng.gauss(0, .35), rng.gauss(0, .35))
        rows = []
        for i, opt in enumerate(opts):
            f = match.fork()
            if opt is None:
                f.hold_until = a.t + hold_s
            else:
                play = dict(opt["play"])
                if not opt.get("alt"):
                    net = q.load(teacher)                 # placed the way the teacher places its own plays
                    pm = copy.deepcopy(mem, match._shared())
                    play = policy.place_learned(st, play, sp.kb(), pm, net) if net is not None and "S_n_nets" in net else policy.place(st, play, sp.kb(), pm)
                if not f.force_play(play, jitter):
                    continue
            name = "" if opt is None else opt["play"]["card"]
            alt = bool(opt and opt.get("alt"))
            rows.append((x[i], f.rollout(horizons), name, float(name == chosen and not alt), float(alt),
                         "" if opt is None else str(opt["play"].get("spot") or "")))
        if len(rows) < 2 or rows[0][2] != "":
            return
        own = [r for r in rows if r[3]]
        if playing and not own:
            return                     # the teacher's own play could not be forced: no reference for this board
        # the teacher's undisturbed continuation: its picked play, or (it waits) a fork nobody touches
        yds.append(own[0][1] if playing else match.fork().rollout(horizons))
        for xi, yi, name, pk, alt, spot in rows:
            xs.append(xi)
            ys.append(yi)
            ts.append(round(a.t, 2))
            names.append(name)
            picks.append(pk)
            alts.append(alt)
            where.append(spot)

    while m.tick(hook):
        pass
    s = m.summary()
    if not xs or not s["plays"]:
        return 0, 0
    tmp = path.with_suffix(".tmp.npz")
    np.savez_compressed(tmp, x=np.stack(xs), y=np.stack(ys), t=np.array(ts), card=np.array(names, dtype="U24"),
                        pick=np.array(picks, np.float32), alt=np.array(alts, np.float32), spot=np.array(where, dtype="U24"),
                        yd=np.stack(yds),
                        horizons=np.array(horizons, np.float32), hold=np.float32(hold_s),
                        result=s["result"], lost=s["our_tower_lost"], dealt=s["their_tower_lost"])
    os.replace(tmp, path)
    return len(set(ts)), len(ts)


def check(teacher: Path, cases) -> int:
    """Match reproduces selfplay.play_match, and probing a match does not change it."""
    bad = 0
    keys = ("result", "crowns", "t", "our_tower_lost", "their_tower_lost", "plays")
    for arch, seed in cases:
        eng = "ai@" + teacher.as_posix()
        ref = sp.play_match((eng, arch, seed, True, "today"))
        t0 = time.perf_counter()
        m = Match(eng, arch, seed)
        while m.tick():
            pass
        plain_s = time.perf_counter() - t0
        got = m.summary()
        same = all(ref[k] == got[k] for k in keys)
        m2 = Match(eng, arch, seed)
        rng = random.Random(3)
        nxt, n, spent = [10.0], [0], [0.0]

        def hook(match, st, out, nxt=nxt, n=n, spent=spent, rng=rng):
            if match.a.t < nxt[0]:
                return
            nxt[0] = match.a.t + 25.0
            t1 = time.perf_counter()
            for hold in (3.0, -1.0):
                f = match.fork()
                f.hold_until = match.a.t + hold
                y = f.rollout((8.0,))
                assert y.shape == (N_OUT + q.N_S + 2,), y.shape
                n[0] += 1
            spent[0] += time.perf_counter() - t1
        while m2.tick(hook):
            pass
        undisturbed = all(m2.summary()[k] == got[k] for k in keys)
        print(arch, seed, "reproduces play_match:", same, "| forks leave the match unchanged:", undisturbed,
              "| match %.1f s, %d rollouts of 8 s: %.2f s each" % (plain_s, n[0], spent[0] / max(1, n[0])), flush=True)
        if not same:
            print("   play_match", {k: ref[k] for k in keys}, "\n   Match     ", got)
        bad += (not same) + (not undisturbed)
    return bad


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--seed0", type=int)
    p.add_argument("--seeds", type=int)
    p.add_argument("--procs", type=int, default=10)
    p.add_argument("--folder", type=Path, default=FOLDER / "labels")
    p.add_argument("--teacher", type=Path, default=q.WEIGHTS, help="policy that plays the match and continues every rollout")
    p.add_argument("--arch", default="every", help="every, a comma list of opponent decks, or live: one recorded opponent per seed")
    p.add_argument("--gap", default="14,24", help="seconds between the periodic boards, uniform in lo,hi")
    p.add_argument("--p-play", type=float, default=0.5, help="share of the teacher's own plays that are probed too")
    p.add_argument("--hold", type=float, default=HOLD_S)
    p.add_argument("--spots", type=int, default=1, help="spots tested per card (1 = the candidates of the live model)")
    p.add_argument("--check", action="store_true")
    args = p.parse_args()
    if q.load(args.teacher) is None:
        p.error("Missing or incompatible teacher")
    if args.check:
        raise SystemExit(check(args.teacher, [("mkbait", 91001), ("hogcycle", 91002), ("balloon", 91003)]))
    if args.seed0 is None or args.seeds is None:
        p.error("--seed0 and --seeds are required")
    lo, hi = (float(v) for v in args.gap.split(","))
    args.folder.mkdir(parents=True, exist_ok=True)
    jobs = [(k, s, args.folder, args.teacher, lo, hi, args.hold, HORIZONS, args.p_play, args.spots)
            for k, s in match_list(args.arch, args.seed0, args.seeds)]
    from deck_sim import pmap          # idle priority, few workers while the recorder runs
    jobs = [j for j in jobs if not (args.folder / f"{j[1]}_{j[0]}.npz").exists()]
    done = pmap(collect, jobs, args.procs)
    print("boards", sum(g for g, _ in done), "rows", sum(n for _, n in done), "matches", len(jobs))
