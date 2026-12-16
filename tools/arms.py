"""Several models on the same simulated matches, each against the live weights. Offline only.

    DECK_SIM_LEVELS_UP=2 python tools/arms.py --live state/rl/spot/h2h_s1.jsonl --seeds 12 --seed0 142000 --dir state/rl/spot/arms A.npz B.npz live

An arm is a weights file or a tools/selfplay.py engine name. --live is a tools/deck_sim.py models file holding the live model's matches on the
same seeds. This is a screen: the best of many arms is partly luck, so a winner is confirmed on fresh seeds with deck_sim.py models.
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import selfplay as sp  # noqa: E402
from deck_sim import run  # noqa: E402

if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("arms", nargs="+")
    p.add_argument("--live", type=Path, required=True)
    p.add_argument("--seeds", type=int, default=12)
    p.add_argument("--seed0", type=int, required=True)
    p.add_argument("--dir", type=Path, required=True)
    p.add_argument("--procs", type=int, default=10)
    p.add_argument("--deck", default="today", help="our deck: a name in tools/selfplay.py DECKS, or 8 cards in the order the --live file has them")
    a = p.parse_args()
    deck = sp.DECKS.get(a.deck) or a.deck.split(",")
    live = {(r["vs"], r["seed"]): r for r in map(json.loads, open(a.live, encoding="utf-8")) if r["weights"] == "data/brain/q.npz" and r["ours"] == deck}
    for arm in a.arms:
        jobs = [(deck, sp.ARCHETYPES[vs], vs, s, False, arm) for s in range(a.seed0, a.seed0 + a.seeds) for vs in list(sp.ARCHETYPES)]
        res = run(jobs, a.dir / (arm.partition("@")[0] + ".jsonl" if "@" in arm else Path(arm).stem + ".jsonl"), a.procs)
        base = [live[(r["vs"], r["seed"])] for r in res]
        won = [(x["result"] > 0, y["result"] > 0) for x, y in zip(res, base)]
        g, l = sum(x and not y for x, y in won), sum(y and not x for x, y in won)
        print("ARM %-34s wins %d, live %d of %d | only it won %d, only live won %d, z %+.2f | damage taken %+.0f, dealt %+.0f" % (
            arm, sum(x for x, _ in won), sum(y for _, y in won), len(won), g, l, (g - l) / max(1, g + l) ** .5,
            sum(x["lost"] - y["lost"] for x, y in zip(res, base)) / len(res), sum(x["dealt"] - y["dealt"] for x, y in zip(res, base)) / len(res)), flush=True)
