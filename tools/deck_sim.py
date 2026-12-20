"""Decks played by the real bot in the simulator: which cards and decks does THIS bot win with? Offline only.

    python tools/deck_sim.py draft --n 2000 --seed0 0 --out state/rl/draft/random.jsonl      # random draft decks on both sides, equal levels
    python tools/deck_sim.py fit state/rl/draft/random.jsonl                                  # card strengths -> data/draft_sim.json
    python tools/deck_sim.py drafts --n 600 --seed0 0 --out F.jsonl                           # whole Triple Drafts: picker with vs without them
    python tools/deck_sim.py own                                                              # best deck from the owned cards -> data/deck_sim.json
    python tools/deck_sim.py models NEW.npz --seeds 60 --seed0 0 --out F.jsonl                # candidate weights (or an engine name of selfplay.py: live = hybrid) vs the live weights
    python tools/deck_sim.py decks FILE.json --seeds 10 --seed0 0 --out F.jsonl               # constructed decks vs the 17 opponent decks

draft / drafts: both sides at LEVEL with the tower health seen on the draft screens (that the CARDS are level 11 too is an ASSUMPTION).
decks: FILE.json = {"name": [8 cards], ...}; levels from data/account_levels.json through tools/selfplay.py.
Every mode runs at idle priority, with few workers while the recorder runs, and continues from its output file.
The opponent is selfplay's scripted Bot. It plays every deck with one generic logic, so a card's strength here mixes the card with how
well our engine uses it; that is the number a picker for this bot needs, but it is not the card's strength for a human.
"""
from __future__ import annotations

import argparse
import json
import multiprocessing as mp
import os
import random
import sys
import time
from pathlib import Path

import numpy as np

sys.path[:0] = [str(Path(__file__).resolve().parent.parent), str(Path(__file__).resolve().parent)]
import selfplay as sp  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "draft_sim.json"
LIVE = "data/brain/q.npz"
LEVEL = 11                      # read on the Triple Draft screens of 2026-11-27 / 12-06: towers show 3052 and 4824, the level 11 values
TOWER_HP = {"princess_hp": (3052.0, 3052.0), "king_hp": (4824.0, 4824.0)}
# Opponents this many levels above the real ones (not for draft matches). The scripted opponent plays worse than people: at the real levels the
# bot wins ~85 % in the simulator and ~50 % live, and a test where nearly everything wins cannot tell two decks or engines apart.
LEVELS_UP = int(os.environ.get("DECK_SIM_LEVELS_UP") or 0)
MATCH_GAP_S = 120.0             # the farm starts its next match well within this
PROCS_LIVE = 4                  # workers while the recorder runs: the live bot needs the CPU
PRIOR_MATCHES = 40.0            # ridge strength: a card seen this often keeps half of its raw effect
POINTS_PER_WIN = 12.0           # checklist points per 1.0 of win probability (the checklist's scale: a missing win condition is -6)


class _EvenArena(sp.Arena):
    """Both sides at LEVEL whatever selfplay sets."""

    @property
    def default_level(self):
        return [LEVEL, LEVEL]

    @default_level.setter
    def default_level(self, _):
        pass


def play(job) -> dict:
    ours, theirs, name, seed, even, weights = job
    sp.DECKS["_us"], sp.ARCHETYPES[name] = list(ours), list(theirs)
    keep = sp.Arena, sp.TRUE_LEVELS, sp.TOWER_HP, sp.ENEMY_LEVEL
    sp.ENEMY_LEVEL += LEVELS_UP
    if even:
        sp.Arena, sp.TRUE_LEVELS, sp.TOWER_HP = _EvenArena, {}, TOWER_HP
    try:
        r = sp.play_match(("ai@" + str(ROOT / weights) if weights.endswith(".npz") and "@" not in weights else weights, name, seed, True, "_us"))
    finally:
        sp.Arena, sp.TRUE_LEVELS, sp.TOWER_HP, sp.ENEMY_LEVEL = keep
    return {"ours": list(ours), "theirs": list(theirs), "vs": name, "seed": seed, "result": r["result"], "lost": r["our_tower_lost"],
            "dealt": r["their_tower_lost"], "crowns": r["crowns"], "weights": weights, "leaked": r.get("leaked")}


_SEEN = {"match": time.time()}      # when a running match was last seen (a fresh process assumes one)


def bot_is_playing() -> bool:
    """A match is running, or one ended less than MATCH_GAP_S ago, by state/latest.json (the recorder writes it several times a second)."""
    p = ROOT / "state" / "latest.json"
    try:
        if time.time() - p.stat().st_mtime >= 30.0:
            return False
        if json.loads(p.read_text(encoding="utf-8")).get("in_match"):
            _SEEN["match"] = time.time()
    except (OSError, ValueError):
        pass
    return time.time() - _SEEN["match"] < MATCH_GAP_S


def _worker_init() -> None:
    try:
        import psutil
        psutil.Process().nice(psutil.IDLE_PRIORITY_CLASS)       # Windows gives these processes only what nothing else wants
    except Exception:       # noqa: BLE001
        pass


def pmap(fn, jobs: list, procs: int, on_result=None) -> list:
    """fn over jobs in order, at idle priority; only PROCS_LIVE workers while the recorder runs."""
    rows: list = []
    while len(rows) < len(jobs):
        live = bot_is_playing()
        with mp.Pool(min(procs, PROCS_LIVE) if live else procs, initializer=_worker_init) as pool:
            it = pool.imap(fn, jobs[len(rows):])
            while len(rows) < len(jobs) and bot_is_playing() == live:
                try:
                    r = it.next(timeout=5)
                except mp.TimeoutError:
                    continue
                rows.append(r)
                if on_result:
                    on_result(r)
                if len(rows) % 50 == 0:
                    print(time.strftime("%H:%M"), len(rows), "of", len(jobs), flush=True)
            pool.terminate()
    return rows


def run(jobs: list, out: Path, procs: int) -> list:
    """Play the jobs and return their results in order. Results are kept in `out`: a second call with the same jobs continues where the first
    stopped."""
    out.parent.mkdir(parents=True, exist_ok=True)
    rows = [json.loads(x) for x in open(out, encoding="utf-8")] if out.exists() else []
    for j, r in zip(jobs, rows):
        assert (list(j[0]), j[2], j[3]) == (r["ours"], r["vs"], r["seed"]), f"{out} holds other matches: use a new file"
    with open(out, "a", encoding="utf-8") as f:
        def keep(r):
            f.write(json.dumps(r) + "\n")
            f.flush()
        return (rows + pmap(play, jobs[len(rows):], procs, keep))[:len(jobs)]


def live_opponents() -> list:
    """(name, deck) of the opponents in the recorded matches (tools/live_opponents.py), shuffled once so that any first n are a fair sample."""
    ds = json.loads((ROOT / "data" / "live_opponents.json").read_text(encoding="utf-8"))["decks"]
    out = [("live:" + d["match"], d["deck"]) for d in ds]
    random.Random("live opponents").shuffle(out)
    return out


def compare(pairs: list) -> str:
    """pairs of (new result, old result) on the same match."""
    g = sum(a["result"] > 0 and b["result"] <= 0 for a, b in pairs)
    lo = sum(b["result"] > 0 and a["result"] <= 0 for a, b in pairs)
    n = len(pairs)
    return "new %.1f%%, old %.1f%% of %d; gained %d, lost %d; %s" % (
        100 * sum(a["result"] > 0 for a, _ in pairs) / n, 100 * sum(b["result"] > 0 for _, b in pairs) / n, n, g, lo,
        "BETTER" if g - lo >= max(1.0, 1.64 * (g + lo) ** .5) else "not proven better")


def playable() -> list:
    from clash_recorder import draftscore as ds
    return [c for c in ds.pool() if sp.C.known(c)]


def plausible(rng: random.Random, pool: list) -> list:
    """A random deck with the shape a draft usually ends in: a win condition, 1-2 spells, 2+ cards that hit air."""
    from clash_recorder import draftscore as ds
    while True:
        d = rng.sample(pool, 8)
        cs = [ds.card(c) for c in d]
        if any(c["wc"] for c in cs) and 1 <= sum(c["spell"] for c in cs) <= 2 and sum(c["air"] for c in cs) >= 2 \
                and 2.8 <= sum(c["cost"] for c in cs) / 8 <= 4.3:
            return d


def fit(path: Path, out: Path = OUT, real_levels: bool = False) -> dict:
    rows = [json.loads(x) for x in open(path, encoding="utf-8")]
    cards = sorted({c for r in rows for c in r["ours"] + r["theirs"]})
    ix, n = {c: i for i, c in enumerate(cards)}, len(cards)
    X, y = np.zeros((len(rows), 2 * n)), np.zeros(len(rows))
    for k, r in enumerate(rows):
        X[k, [ix[c] for c in r["ours"]]] = 1
        X[k, [n + ix[c] for c in r["theirs"]]] = 1
        # result plus the tower margin: far less noisy than the bare result, and both end up in the same 0..1 scale
        y[k] = .5 * (r["result"] + 1) / 2 + .5 * float(np.clip(.5 + (r["dealt"] - r["lost"]) / 12000.0, 0, 1))

    def solve(tr):
        m, c = X[tr].mean(0), y[tr].mean()
        A = X[tr] - m
        return np.linalg.solve(A.T @ A + PRIOR_MATCHES * .93 * np.eye(2 * n), A.T @ (y[tr] - c)), m, c
    fold, pred = np.arange(len(rows)) % 5, np.zeros(len(rows))
    for k in range(5):
        w, m, c = solve(fold != k)
        pred[fold == k] = (X[fold == k] - m) @ w + c
    win = np.array([r["result"] > 0 for r in rows])
    top, low = pred >= np.quantile(pred, .75), pred <= np.quantile(pred, .25)
    print("matches %d, cards %d | held-out: correlation with the outcome %.2f, win rate of the best-rated quarter %.0f%%, worst-rated %.0f%%"
          % (len(rows), n, np.corrcoef(pred, y)[0, 1], 100 * win[top].mean(), 100 * win[low].mean()))
    w, _, _ = solve(np.ones(len(rows), bool))
    doc = {"_note": "tools/deck_sim.py fit: effect of one card on the simulated outcome (0..1) when our bot holds it / when the opponent does",
           "matches": len(rows), "real_levels": real_levels, "points_per_win": POINTS_PER_WIN,
           "own": {c: round(float(w[ix[c]]), 4) for c in cards}, "opp": {c: round(float(-w[n + ix[c]]), 4) for c in cards}}
    rank = sorted(cards, key=lambda c: -doc["own"][c])
    print("best for the bot:", [(c, doc["own"][c]) for c in rank[:14]])
    print("worst for the bot:", [(c, doc["own"][c]) for c in rank[-14:]])
    out.write_text(json.dumps(doc, indent=1), encoding="utf-8")
    return doc


def draft_pair(job) -> tuple:
    """One Triple Draft offer sequence picked twice: with the simulated card strengths, and without them."""
    seed, pool, table = job
    from clash_recorder import draftscore as ds
    ds.SIM_PATH = Path(table)
    rng = random.Random(f"draft-{seed}")
    p = list(pool)
    rng.shuffle(p)
    offers, decks = [p[3 * k:3 * k + 3] for k in range(8)], []
    for on in (True, False):
        ds.SIM_ON = on
        ds._C.clear()
        d: list = []
        for off in offers:
            d.append(ds.choose_pick(off, d, rollouts=20)["pick"])
        decks.append(d)
    return decks[0], decks[1], plausible(random.Random(f"opp-{seed}"), pool)


def deck_key(deck) -> str:
    return "|".join(sorted(deck))


def candidates(owned: list, current: list, levels: dict, n: int, table: Path = OUT) -> list:
    """The current deck, its best one- to three-card swaps by simulated card strength (data/draft_sim.json), and the two old choosers' picks."""
    import itertools
    import brain_deck as bd
    from clash_recorder import deckbuilder as db
    doc = json.loads(table.read_text(encoding="utf-8"))
    own, real = doc["own"], bool(doc.get("real_levels"))       # strengths measured at the account's own levels need no level term
    med = float(np.median(list(levels.values())))
    # + 0.02 per level: ASSUMPTION used only to choose what gets simulated; the matches decide
    val = {c: own.get(c, 0.0) + (0.0 if real else .02 * (levels[c] - med)) for c in owned}
    lo, hi = 2.8, 4.4
    sw = []
    for k in (1, 2, 3):
        for out in itertools.combinations(current, k):
            for new in itertools.combinations([c for c in owned if c not in current], k):
                d = [c for c in current if c not in out] + list(new)
                if bd.legal(d, lo, hi):
                    sw.append((sum(val[c] for c in d), k, d))
    sw.sort(key=lambda r: -r[0])
    one, two = [d for _, k, d in sw if k == 1], [d for _, k, d in sw if k >= 2]
    old = [r["deck"] for r in bd.DeckBrain().search(owned, levels, top=2)]
    old += [[p["name"] for p in r["cards"]] for r in db.best_decks({c: levels[c] for c in owned if c in db.kb()}, sp.ENEMY_LEVEL, None, top=2)]
    out, seen = [], set()
    for d in [current] + old + one[:(n - 5) // 2] + two:
        if deck_key(d) not in seen and len(out) < n:
            seen.add(deck_key(d))
            out.append(list(d))
    return out


def own_decks(procs: int, seed0: int, n: int, out: Path, table: Path, work: Path) -> dict:
    """Three rounds on fresh seeds each; every deck of a round plays the same opponents and seeds. Only the last round is reported."""
    import build_deck
    from clash_recorder import collection as col
    account = build_deck.scanned_only(col.load_account())
    levels = account.levels()
    current = build_deck.current_deck()
    decks = candidates(sorted(c for c in levels if sp.C.known(c)), current, levels, n, table)
    res, wins = [], {}
    for rnd, (seeds, keep) in enumerate(((1, 8), (4, 2), (30, 0))):
        js = [(d, sp.ARCHETYPES[vs], vs, seed0 + 1000 * rnd + s, False, LIVE) for s in range(seeds) for vs in list(sp.ARCHETYPES) for d in decks]
        res = run(js, work / ("own_round%d.jsonl" % (rnd + 1)), procs)
        wins = {deck_key(d): [0, 0, 0.0] for d in decks}
        for r in res:
            w = wins[deck_key(r["ours"])]
            w[0] += r["result"] > 0
            w[1] += 1
            w[2] += r["dealt"] - r["lost"]
        rank = sorted(decks, key=lambda d: (-wins[deck_key(d)][0], -wins[deck_key(d)][2]))
        print("round", rnd + 1, *["\n  %3d/%d  %s" % (*wins[deck_key(d)][:2], ", ".join(d)) for d in rank], flush=True)
        if keep:
            decks = [current] + [d for d in rank if d != current][:keep]
    won = {}
    for r in res:
        won.setdefault(deck_key(r["ours"]), {})[(r["vs"], r["seed"])] = r["result"] > 0
    base, rows = won[deck_key(current)], []
    for d in decks:
        m = won[deck_key(d)]
        rows.append({"deck": d, "wins": sum(m.values()), "n": len(m), "gained": sum(m[k] and not base[k] for k in m),
                     "lost": sum(base[k] and not m[k] for k in m)})
    doc = {"_note": "tools/deck_sim.py own: last round, all decks on the same fresh seeds; gained / lost = matches won / lost that the current deck lost / won",
           "current": current, "levels": {c: levels[c] for d in decks for c in d}, "decks": rows}
    out.write_text(json.dumps(doc, indent=1), encoding="utf-8")
    return doc


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("mode", choices=("draft", "fit", "drafts", "decks", "mutants", "own", "models"))
    ap.add_argument("file", nargs="?", type=Path)
    ap.add_argument("--n", type=int, default=0)
    ap.add_argument("--table", type=Path, default=OUT, help="card strengths file (fit writes it, drafts / own read it)")
    ap.add_argument("--seeds", type=int, default=10)
    ap.add_argument("--seed0", type=int, default=0)
    ap.add_argument("--procs", type=int, default=10)
    ap.add_argument("--out", type=Path)
    ap.add_argument("--deck", default="today", help="models: our deck, a name in tools/selfplay.py DECKS")
    ap.add_argument("--opponents", default="archetypes", help="models: archetypes (every deck of selfplay.py on every seed) or live")
    a = ap.parse_args()
    work, table = Path(os.environ.get("DECK_SIM_WORK") or ROOT / "state" / "rl" / "draft"), a.table
    if a.mode == "fit":
        fit(a.file, table, real_levels="mutants" in a.file.name)
    elif a.mode == "own":
        own_decks(a.procs, a.seed0 or 120000, a.n or 24, a.out or ROOT / "data" / "deck_sim.json", table, work)
    elif a.mode == "draft":
        pool, js = playable(), []
        for s in range(a.seed0, a.seed0 + (a.n or 1500)):
            rng = random.Random(f"decks-{s}")
            js.append((plausible(rng, pool), plausible(rng, pool), "draft", s, True, LIVE))
        run(js, a.out, a.procs)
    elif a.mode == "mutants":            # the current deck with 1-5 owned cards changed at random, at the real levels: fit -> --table of `own`
        import brain_deck as bd
        import build_deck
        from clash_recorder import collection as col
        owned = [c for c in build_deck.scanned_only(col.load_account()).levels() if sp.C.known(c)]
        cur, js, arch = build_deck.current_deck(), [], list(sp.ARCHETYPES)
        for s in range(a.seed0, a.seed0 + (a.n or 1500)):
            rng = random.Random(f"mutant-{s}")
            while True:
                k = rng.randint(1, 5)
                d = rng.sample(cur, 8 - k) + rng.sample([c for c in owned if c not in cur], k)
                if bd.legal(d, 2.6, 4.4):
                    break
            vs = arch[s % len(arch)]
            js.append((d, sp.ARCHETYPES[vs], vs, s, False, LIVE))
        run(js, a.out, a.procs)
    elif a.mode == "drafts":
        pool, js = playable(), []
        for s in range(a.seed0, a.seed0 + (a.n or 200)):
            new, old, opp = draft_pair((s, pool, str(table)))
            js += [(new, opp, "draft", s, True, LIVE), (old, opp, "draft", s, True, LIVE)]
        res = run(js, a.out, a.procs)
        print("draft picker with the simulated strengths:", compare(list(zip(res[::2], res[1::2]))))
    elif a.mode == "models":
        deck = sp.DECKS[a.deck]
        if a.opponents == "live":           # one recorded ladder opponent per seed (data/live_opponents.json), --seeds = number of pairs
            opp = live_opponents()
            vss = [(n, d, s) for s in range(a.seed0, a.seed0 + a.seeds) for n, d in [opp[s % len(opp)]]]
        else:
            vss = [(vs, sp.ARCHETYPES[vs], s) for s in range(a.seed0, a.seed0 + a.seeds) for vs in list(sp.ARCHETYPES)]
        js = [(deck, d, vs, s, False, w) for vs, d, s in vss for w in (str(a.file), LIVE)]
        res = run(js, a.out, a.procs)
        print(a.file, compare(list(zip(res[::2], res[1::2]))))
    else:
        decks = json.loads(a.file.read_text(encoding="utf-8"))
        js = [(d, sp.ARCHETYPES[vs], vs, s, False, LIVE) for s in range(a.seed0, a.seed0 + a.seeds) for vs in list(sp.ARCHETYPES)
              for d in decks.values()]
        res = run(js, a.out, a.procs)
        for i, name in enumerate(decks):
            print(name, sum(r["result"] > 0 for r in res[i::len(decks)]), "of", len(res) // len(decks))
