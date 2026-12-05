"""Self-play in the arena: planner.py vs advise.py-driven play, each against scripted bot opponents.

    python tools/selfplay.py [--seeds 40] [--arch all] [--procs 4] [--md notes/selfplay_planner.md] [--engines planner,advise]

Our side: the real deck (state/deck_applied.json swaps + Knight, as the last logged matches play it) at data/account_levels.json levels.
Each engine sees a recorder-format state built by crsim/synth.Perceiver every DECISION_S (perception noise: 75 % typing, one badge per swarm
card, 4 px jitter, opponent elixir estimate +-1.0), and its plays land after EXEC_LATENCY_S (drag + state age). One batch per COOLDOWN_S
(play.py's lockout), at most 2 plays per batch. advise.advise keeps its memory dict across the match exactly as play.py does.
Opponents (sim-side, scripted, deterministic per seed): five low-level archetypes at level ENEMY_LEVEL +-1 (random per match, so the planner's
level-4 assumption is not exact): 'bot' (the deck the recorder logged most: Skeletons/Goblins/Bomber/Archers/Minions/Tombstone/Mini P/Giant),
'swarm' (spam), 'beatdown' (Giant + Witch/Baby Dragon), 'hogcycle', 'bait' (Goblin Barrel / Princess / Gang + Inferno, Rocket). The bot
defends a crossing threat with probability `skill`, punishes clumps with its spells, builds a win-condition push at a sampled elixir threshold
and spams the bridge when near the cap. Match: 180 s regulation (x2 from 120 s), up to 60 s sudden-death overtime, then the lowest tower hp
ratio loses (draw if equal).
CAVEAT (stated in the report): the planner plans with the same simulator the match runs on. Perception noise and enemy-level variance are the
only model mismatch, so self-play overstates its edge relative to the live game.

--honest (2026-11-27, after the first live A/B: planner 1-2 live, 76 % here): the JUDGE is a variant of the planner's simulator
(crsim/variant.Variant: per-card hit points / damage / speed noise, troop damage on towers x 0.55-0.85 as arena validation measured) and
perception is the recorder's (crsim/variant.HonestPerceiver: the board 0.4 s old, 12 % enemy badge dropout, 60 % typing, enemy spells unseen,
opponent elixir estimated from visible deploys, our own units typed 85 %), our drags fail 5 % and land ~0.35 tile off, and the scripted
opponent answers crossings more often (+0.2 skill) and punishes an empty bar (Bot punish: multi-card pushes and counter-pushes). Both engines decide every 0.25 s (live: the planner's PLANNER_EVERY_S; advise runs every
tick), the same 1 s batch lockout and 0.4 s drag. Reported per engine: win %, mean elixir, broke % (elixir <= 3, every 0.25 s), plays.
--deck live (default) is the deck the live A/B ran (Giant, Cannon, Arrows, Bomber, Mini P.E.K.K.A, Knight, Battle Ram, Valkyrie);
--deck old is the deck of the 400-match report in notes/selfplay_planner.md.
"""
from __future__ import annotations

import argparse
import json
import math
import random
import statistics
import sys
import time
from multiprocessing import Pool
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from clash_recorder import tiles as T  # noqa: E402
from crsim import cards as C  # noqa: E402
from crsim.arena import Arena, BRIDGES  # noqa: E402
from crsim.synth import Perceiver  # noqa: E402

OUR_DECK = ["Archers", "Arrows", "Giant", "Goblin Cage", "Knight", "Mini P.E.K.K.A", "Musketeer", "Skeletons"]
LIVE_DECK = ["Giant", "Cannon", "Arrows", "Bomber", "Mini P.E.K.K.A", "Knight", "Battle Ram", "Valkyrie"]
# the deck of the last recorded run (20261127-212224, read from its card_played events): Musketeer where LIVE_DECK has the Giant
CURRENT_DECK = ["Knight", "Bomber", "Valkyrie", "Arrows", "Cannon", "Mini P.E.K.K.A", "Battle Ram", "Musketeer"]
DECKS = {"old": OUR_DECK, "live": LIVE_DECK, "current": CURRENT_DECK}
HONEST_DECISION_S = 0.25
HONEST_DELAY_S = 0.4
ARCHETYPES = {
    "bot": ["Skeletons", "Goblins", "Bomber", "Archers", "Minions", "Tombstone", "Mini P.E.K.K.A", "Giant"],
    "swarm": ["Skeleton Army", "Goblin Gang", "Minion Horde", "Barbarians", "Spear Goblins", "Bats", "Goblins", "Arrows"],
    "beatdown": ["Giant", "Witch", "Baby Dragon", "Musketeer", "Mega Minion", "Fireball", "Zap", "Skeletons"],
    "hogcycle": ["Hog Rider", "Ice Spirit", "Skeletons", "Cannon", "Musketeer", "Knight", "Arrows", "Fireball"],
    "bait": ["Goblin Barrel", "Princess", "Goblin Gang", "Knight", "Inferno Tower", "Rocket", "Arrows", "Ice Spirit"],
}
ENEMY_LEVEL = 4
DT = 0.1
DECISION_S = 0.5
COOLDOWN_S = 1.0
EXEC_LATENCY_S = 0.4
REGULATION_S = 180.0
OVERTIME_S = 60.0


class Hand:
    def __init__(self, deck: list, rng: random.Random):
        d = list(deck)
        rng.shuffle(d)
        self.hand, self.queue = d[:4], d[4:]

    def play(self, slot: int) -> str:
        c = self.hand[slot]
        self.hand[slot] = self.queue.pop(0)
        self.queue.append(c)
        return c

    def slot_of(self, card: str):
        return self.hand.index(card) if card in self.hand else None


# ---- scripted opponent ---------------------------------------------------------------------------------------------------------------------
class Bot:
    def __init__(self, arch: str, rng: random.Random, level: int, punish: bool = False):
        self.arch, self.rng, self.level = arch, rng, level
        self.skill = {"bot": 0.55, "swarm": 0.6, "beatdown": 0.65, "hogcycle": 0.7, "bait": 0.65}[arch]
        self.threshold = self._new_threshold()
        self.lane = rng.choice(("left", "right"))
        self.push_t = None
        self.react_at = None
        # --honest: the opponent plays like the live ones did (20261127-172425 m3 / m5: Musketeer + Goblins + Minions + Heal Spirit together
        # while our bar was empty): it reads our elixir from our plays (+-0.8), and when we are low and it holds 6+ it commits a push in the
        # lane we are weaker in, follows it up, and supports its surviving defenders across the river (counter-push)
        self.punish = punish
        self.follow = 0
        if punish:
            self.skill = min(0.9, self.skill + 0.2)      # ASSUMPTION: live opponents answered our lone bridge plays (only 17 of 41 planner
                                                         # 'offence' plays in 20261127-172425 dealt 100 hp per elixir within 14 s)

    def _new_threshold(self) -> float:
        lo, hi = {"bot": (4, 8), "swarm": (4, 8), "beatdown": (7, 10), "hogcycle": (4, 7), "bait": (5, 8)}[self.arch]
        return self.rng.uniform(lo, hi)

    def decide(self, a: Arena, hand: Hand):
        el = a.elixir[1]
        specs = {c: C.card_spec(c, self.level) for c in hand.hand}
        afford = [c for c in hand.hand if specs[c] is not None and specs[c].cost <= el + 1e-6]
        if not afford:
            return None
        ours = [e for e in a.units(0) if e.y < 18.5 and e.speed > 0]
        if ours:
            if self.react_at is None:
                self.react_at = a.t + self.rng.uniform(0.4, 1.4)
            if a.t >= self.react_at and self.rng.random() < self.skill:
                self.react_at = None
                tgt = max(ours, key=lambda e: e.value * len(e.hps))
                return self._defend(a, hand, afford, specs, tgt, ours)
        else:
            self.react_at = None
        # spells on our clumps / a low tower
        for c in afford:
            s = specs[c]
            if s.kind != "spell" or s.spell.dmg <= 0:
                continue
            for e in a.units(0):
                v = sum(f.value * len(f.hps) for f in a.units(0) if math.hypot(f.x - e.x, f.y - e.y) <= s.spell.radius)
                if v >= s.cost + 1.5:
                    return c, e.x, e.y
            for k in ("left", "right"):
                hp = a.tower_hp(0, k)
                if 0 < hp <= s.spell.dmg * s.spell.tower_frac:
                    tw = a.towers[0][k]
                    return c, tw.x, tw.y
        # follow-up support behind our push
        if self.push_t is not None and a.t - self.push_t < 6.0:
            mine = [e for e in a.units(1) if e.bonly or e.body_hp >= 1200]
            sup = [c for c in afford if specs[c].kind == "troop" and not specs[c].is_wincon]
            if self.punish and self.follow > 0 and sup and el >= 2.0:
                lead = [e for e in a.units(1) if e.speed > 0 and e.y > 6.0]
                if lead:
                    m = max(lead, key=lambda e: e.value * len(e.hps))
                    self.follow -= 1
                    return self.rng.choice(sup), m.x + self.rng.uniform(-1, 1), max(1.0, min(14.0, m.y - 2.0))
            if mine and sup and el >= 3.0 and self.rng.random() < 0.35:
                m = mine[0]
                return self.rng.choice(sup), m.x + self.rng.uniform(-1, 1), max(1.0, min(14.0, m.y - 2.0))
        if self.punish:
            d = self._punish(a, afford, specs, el)
            if d is not None:
                return d
        if el >= self.threshold or el >= 9.6:
            self.threshold = self._new_threshold()
            wc = [c for c in afford if specs[c].kind != "spell" and (specs[c].is_wincon or C.total_hp(specs[c]) >= 1200)]
            if self.rng.random() < 0.25:
                self.lane = "left" if self.lane == "right" else "right"
            bx = BRIDGES[0] if self.lane == "left" else BRIDGES[1]
            if "Goblin Barrel" in afford and self.rng.random() < 0.5:
                tw = a.towers[0].get(self.lane) or a.towers[0].get("king")
                if tw is not None:
                    return "Goblin Barrel", tw.x, tw.y - 0.5
            if wc:
                c = self.rng.choice(wc)
                self.push_t = a.t
                y = 3.5 if (specs[c].units[0][0].speed < 1.0 and self.rng.random() < 0.4) else 13.5
                return c, bx + self.rng.uniform(-0.5, 0.5), y
            troops = [c for c in afford if specs[c].kind in ("troop",) and c != "Goblin Barrel"]
            if troops:
                return self.rng.choice(troops), bx + self.rng.uniform(-1, 1), self.rng.uniform(11.0, 14.0)
        return None

    def _punish(self, a, afford, specs, el):
        our_el = a.elixir[0] + self.rng.gauss(0.0, 0.8)
        troops = [c for c in afford if specs[c].kind == "troop" and c != "Goblin Barrel"]
        if not troops:
            return None
        # counter-push: our defenders that survived and crossed, while we are low
        cross = [e for e in a.units(1) if e.speed > 0 and e.y > 15.5 and e.value * len(e.hps) >= 2.0]
        if cross and our_el <= 3.5 and el >= 3.0 and self.rng.random() < 0.5:
            m = max(cross, key=lambda e: e.value * len(e.hps))
            bx = BRIDGES[0] if m.x < 8.5 else BRIDGES[1]
            return self.rng.choice(troops), bx + self.rng.uniform(-0.6, 0.6), 13.5
        if our_el <= 3.0 and el >= 6.0 and (self.push_t is None or a.t - self.push_t > 6.0):
            lane = min(("left", "right"), key=lambda k: a.tower_hp(0, k) if a.towers[0].get(k) is not None else 1e9)
            bx = BRIDGES[0] if lane == "left" else BRIDGES[1]
            big = max(troops, key=lambda c: C.total_hp(specs[c]) + 400 * specs[c].is_wincon)
            self.push_t = a.t
            self.follow = 2
            return big, bx + self.rng.uniform(-0.5, 0.5), 12.5 if specs[big].units[0][0].speed >= 1.0 else 11.0
        return None

    def _defend(self, a, hand, afford, specs, tgt, ours):
        swarm_v = sum(e.value * len(e.hps) for e in ours if math.hypot(e.x - tgt.x, e.y - tgt.y) <= 3.0)
        for c in afford:
            s = specs[c]
            if s.kind == "spell" and s.spell.dmg > 0 and (tgt.n >= 3 or swarm_v >= s.cost + 1.0) and s.spell.dmg >= tgt.body_hp * 0.8:
                return c, tgt.x, tgt.y
        best, bs = None, -1e9
        for c in afford:
            s = specs[c]
            if s.kind == "spell" or c == "Goblin Barrel":
                continue
            u = s.units[0][0]
            if s.kind == "building":
                sc = 2.0 if tgt.bonly else 0.5
            else:
                if u.bonly or not (u.hits_air if tgt.flying else u.hits_ground):
                    continue
                sc = math.sqrt(C.total_dps(s) * C.total_hp(s)) / max(1.0, s.cost) / 30.0
            sc += self.rng.uniform(-0.4, 0.4)
            if sc > bs:
                best, bs = c, sc
        if best is None:
            return None
        if specs[best].kind == "building":
            return best, 8.5 + (0.8 if tgt.x > 8.5 else -0.8), 10.5
        ty = max(2.0, min(14.0, tgt.y - 2.5)) if tgt.y < 16 else 10.5
        tx = tgt.x if tgt.y < 16 else (BRIDGES[0] if tgt.x < 8.5 else BRIDGES[1])
        return best, tx + self.rng.uniform(-1.0, 1.0), ty + self.rng.uniform(-1.0, 1.0)


# ---- our engines ----------------------------------------------------------------------------------------------------------------------------
_KB = None


def kb():
    global _KB
    if _KB is None:
        _KB = json.loads((ROOT / "cards.json").read_text(encoding="utf-8"))
    return _KB


def engine_call(name: str, state: dict, memory: dict) -> dict:
    if name == "planner":
        import planner
        return planner.plan(state, kb(), 1.0, memory)
    if name.startswith("planner_"):
        import importlib
        return importlib.import_module(name).plan(state, kb(), 1.0, memory)
    import advise
    return advise.advise(state, kb(), 1.0, memory)


def play_match(args) -> dict:
    engine, arch, seed = args[:3]
    honest = len(args) > 3 and bool(args[3])
    deck = DECKS[args[4]] if len(args) > 4 else OUR_DECK
    rng = random.Random(f"{arch}-{seed}")
    lvl = ENEMY_LEVEL + rng.choice((-1, 0, 0, 1))
    a = Arena(levels=[C.our_levels(), {}], record=True)
    a.default_level = [4, lvl]
    ours, theirs = Hand(deck, random.Random(f"us-{seed}")), Hand(ARCHETYPES[arch], random.Random(f"them-{arch}-{seed}"))
    if honest:
        from crsim.variant import HonestPerceiver, Variant
        a.variant = Variant(seed)
        per = HonestPerceiver(typing_rate=0.6, swarm_badges=1, seed=seed, jitter_px=6.0, elixir_noise=1.0)
        dec_s = HONEST_DECISION_S
    else:
        per = Perceiver(typing_rate=0.75, swarm_badges=1, seed=seed, jitter_px=4.0, elixir_noise=1.0)
        dec_s = DECISION_S
    hist: list = []
    elx: list = []
    exec_rng = random.Random(f"exec-{seed}")
    bot = Bot(arch, random.Random(f"bot-{arch}-{seed}"), lvl, punish=honest)
    memory: dict = {}
    next_dec, next_bot, last_batch = 0.3, 0.55, -9.0
    ms = []
    plays = 0
    spent_cards = {}
    end = REGULATION_S
    nid = 0
    while not a.over:
        a.step(DT)
        if honest:
            hist.append(a.clone())
            if len(hist) > 8:
                hist.pop(0)
        if a.t >= end - 1e-9:
            if a.t < REGULATION_S + OVERTIME_S and a.crowns[0] == a.crowns[1] and end == REGULATION_S:
                end = REGULATION_S + OVERTIME_S
            else:
                break
        if end > REGULATION_S and a.crowns[0] != a.crowns[1]:
            break
        if a.t >= next_bot:
            next_bot += DECISION_S
            d = bot.decide(a, theirs)
            if d is not None:
                c, x, y = d
                slot = theirs.slot_of(c)
                nid += 1
                if slot is not None and a.deploy_card(1, c, x, y, delay=0.3, tag=("card", c, -nid)):
                    theirs.play(slot)
                    if honest:
                        per.note_enemy_play(c, a.t, is_spell=C.is_spell(c))
                    else:
                        per.note_enemy_play(c, a.t)
        if a.t >= next_dec:
            next_dec += dec_s
            elx.append(a.elixir[0])
            if a.t - last_batch < COOLDOWN_S:
                continue
            if honest:
                k = max(0, len(hist) - 1 - int(round(HONEST_DELAY_S / DT)))
                st = per.state(hist[k], ours.hand, ours.queue[0])
                st["elixir"] = round(a.elixir[0], 2)          # our own bar is read live (~0.1 s)
                st["t"] = round(a.t, 2)
            else:
                st = per.state(a, ours.hand, ours.queue[0])
            t0 = time.perf_counter()
            try:
                out = engine_call(engine, st, memory)
            except Exception as exc:        # noqa: BLE001
                out = {"action": "wait", "why": repr(exc)}
            ms.append((time.perf_counter() - t0) * 1000)
            if out.get("action") != "play":
                continue
            done = 0
            for p in (out.get("plan") or [out])[:2]:
                slot = p.get("slot")
                if slot is None or not (0 <= slot < 4):
                    continue
                card = ours.hand[slot]
                if p.get("card") and p["card"] != card:
                    continue
                x, y = T.ref_to_tile(*p["to_ref"])
                if honest:
                    # live drags: ~5 % do not register (match_summary confirm_rate 0.95), and they land ~0.35 tile off
                    if exec_rng.random() < 0.05:
                        continue
                    x, y = x + exec_rng.gauss(0, 0.35), y + exec_rng.gauss(0, 0.35)
                if a.deploy_card(0, card, x, y, delay=EXEC_LATENCY_S):
                    ours.play(slot)
                    done += 1
                    plays += 1
                    spent_cards[card] = spent_cards.get(card, 0) + 1
            if done:
                last_batch = a.t
    hp = a.tower_hps()

    def ratio(team):
        mx = sum((a.towers[team][k].max_hp if a.towers[team].get(k) is not None else 1.0) for k in ("left", "right", "king"))
        return sum(hp[(team, k)] for k in ("left", "right", "king")) / max(1.0, mx)
    if a.crowns[0] != a.crowns[1]:
        res = 1 if a.crowns[0] > a.crowns[1] else -1
    else:
        r0, r1 = ratio(0), ratio(1)
        res = 0 if abs(r0 - r1) < 1e-3 else (1 if r0 > r1 else -1)
    return {"engine": engine, "arch": arch, "seed": seed, "level": lvl, "result": res, "crowns": list(a.crowns), "t": round(a.t, 1),
            "our_tower_lost": round(a.tower_dmg[0]), "their_tower_lost": round(a.tower_dmg[1]), "spent": round(a.spent[0], 1),
            "their_spent": round(a.spent[1], 1), "killed": round(a.killed_value[0], 1), "lost": round(a.killed_value[1], 1),
            "leaked": round(a.leaked[0], 1), "plays": plays, "honest": honest,
            "mean_elixir": round(statistics.fmean(elx), 2) if elx else None,
            "broke": round(sum(e <= 3.0 for e in elx) / len(elx), 3) if elx else None, "ms_p50": round(statistics.median(ms), 2) if ms else None,
            "ms_p99": round(sorted(ms)[int(0.99 * (len(ms) - 1))], 2) if ms else None, "ms": [round(x, 2) for x in ms[::7]], "cards": spent_cards,
            "events": a.events}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seeds", type=int, default=40)
    ap.add_argument("--arch", default="all")
    ap.add_argument("--engines", default="planner,advise")
    ap.add_argument("--procs", type=int, default=4)
    ap.add_argument("--md", type=Path, default=None)
    ap.add_argument("--out", type=Path, default=ROOT / "state" / "selfplay_results.jsonl")
    ap.add_argument("--honest", action="store_true", help="judge = a variant sim + recorder-like perception (see the docstring)")
    ap.add_argument("--deck", default="live", choices=sorted(DECKS))
    ap.add_argument("--seed0", type=int, default=0)
    a = ap.parse_args()
    archs = list(ARCHETYPES) if a.arch == "all" else a.arch.split(",")
    jobs = [(e, ar, s, a.honest, a.deck) for ar in archs for s in range(a.seed0, a.seed0 + a.seeds) for e in a.engines.split(",")]
    t0 = time.time()
    if a.procs > 1:
        with Pool(a.procs) as pool:
            res = pool.map(play_match, jobs, chunksize=2)
    else:
        res = [play_match(j) for j in jobs]
    with a.out.open("w", encoding="utf-8") as f:
        for r in res:
            f.write(json.dumps(r) + "\n")
    lines = [f"# Self-play: planner vs advise ({time.strftime('%Y-%m-%d %H:%M')})", "",
             f"{len(res)} matches ({a.seeds} seeds x {len(archs)} archetypes x engines), {time.time() - t0:.0f} s wall.", "",
             f"Judge: {'HONEST (variant sim + recorder-like perception)' if a.honest else 'same sim as the planner'}; deck {a.deck}.", "",
             "| archetype | engine | n | win % | draw % | loss % | crowns for-against | our tower hp lost | enemy tower hp lost | elixir killed / lost | leaked | plays | mean elixir | broke % | ms p50 / p99 |",
             "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for ar in archs + ["ALL"]:
        for e in a.engines.split(","):
            rs = [r for r in res if r["engine"] == e and (ar == "ALL" or r["arch"] == ar)]
            if not rs:
                continue
            n = len(rs)
            w = sum(r["result"] == 1 for r in rs) / n * 100
            d = sum(r["result"] == 0 for r in rs) / n * 100
            allms = sorted(x for r in rs for x in r["ms"])
            p50 = statistics.median(allms) if allms else 0
            p99 = allms[int(0.99 * (len(allms) - 1))] if allms else 0
            m = statistics.fmean
            lines.append(f"| {ar} | {e} | {n} | {w:.0f} | {d:.0f} | {100 - w - d:.0f} | {m(r['crowns'][0] for r in rs):.2f}-{m(r['crowns'][1] for r in rs):.2f} | "
                         f"{m(r['our_tower_lost'] for r in rs):.0f} | {m(r['their_tower_lost'] for r in rs):.0f} | "
                         f"{m(r['killed'] for r in rs):.1f} / {m(r['lost'] for r in rs):.1f} | {m(r['leaked'] for r in rs):.1f} | "
                         f"{m(r['plays'] for r in rs):.0f} | {m(r['mean_elixir'] or 0 for r in rs):.2f} | {100 * m(r['broke'] or 0 for r in rs):.0f} | "
                         f"{p50:.1f} / {p99:.1f} |")
    # paired comparison (same archetype + seed)
    pairs = {}
    for r in res:
        pairs.setdefault((r["arch"], r["seed"]), {})[r["engine"]] = r["result"]
    eng = a.engines.split(",")
    if len(eng) == 2:
        better = sum(1 for v in pairs.values() if len(v) == 2 and v[eng[0]] > v[eng[1]])
        worse = sum(1 for v in pairs.values() if len(v) == 2 and v[eng[0]] < v[eng[1]])
        lines += ["", f"Paired by (archetype, seed): {eng[0]} better in {better}, worse in {worse}, same in {len(pairs) - better - worse}."]
    txt = "\n".join(lines)
    print(txt)
    if a.md:
        a.md.write_text(txt + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
