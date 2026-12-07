"""Offline evaluation of the Triple Draft pickers (no game, no clicks).

  python tools/draft_eval.py                 # replay the last saved draft + 200 random drafts from the real card pool
  python tools/draft_eval.py --random 500 --seed 7
  python tools/draft_eval.py --log state/draft_log.jsonl

Replay: the offers of the last draft in state/draft_log.jsonl (pick events up to 4 min before its draft_complete, consecutive repeats of
the same offer dropped, last 8) are fed to the old picker (draft.choose_pick) and the new one (draftscore.choose_pick). The later offers
did not depend on our pick in the game, so this is a fair replay of what each picker would have built.
Random: 8 offers of 3 distinct cards drawn from draftscore.pool(); both pickers see the same offers.
Every deck is scored with draftscore.checklist (the same checklist the new picker optimises, so also look at the hard-rule fail counts).
"""
from __future__ import annotations

import argparse
import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from clash_recorder import draft, draftscore as ds  # noqa: E402

HARD = ("win_condition", "air_defence", "big_spell", "small_spell", "spell_count", "avg_elixir", "splash", "buildings")


def last_draft_offers(log: Path) -> tuple:
    recs = [json.loads(x) for x in log.read_text(encoding="utf-8").splitlines() if x.strip()]
    ends = [r for r in recs if r.get("event") == "draft_complete"]
    if not ends:
        return [], []
    t_end = ends[-1]["wall"]
    picks = [r for r in recs if r.get("event") == "pick" and t_end - 240 <= r["wall"] <= t_end]
    offers, opp = [], []
    for p in picks:
        o = p.get("offered") or []
        if offers and o == offers[-1]:
            continue
        offers.append(o)
        opp.append([c for c in (p.get("opponent_offered") or []) if c])
    return offers[-8:], opp[-8:]


def run_old(offers) -> list:
    deck = []
    for o in offers:
        known = [c for c in o if c]
        deck.append(draft.choose_pick(known, picked=list(deck))["pick"] if known else (o[1] if len(o) > 1 else None))
    return deck


def run_new(offers, opp_rows=None) -> list:
    deck, seen_opp = [], []
    for k, o in enumerate(offers):
        known = [c for c in o if c]
        if opp_rows and k < len(opp_rows) and opp_rows[k]:
            seen_opp.append(opp_rows[k])
        deck.append(ds.choose_pick(known, picked=list(deck), opponent_offered=list(seen_opp))["pick"] if known else None)
    return deck


def fails(deck) -> list:
    return [i[0] for i in ds.checklist(deck)["items"] if i[0] in HARD and not i[1]]


def show(tag: str, deck) -> None:
    ch = ds.checklist(deck)
    print(f"  {tag:<7} score {ch['score']:6.2f}  avg {ch['avg_elixir']:.2f}  {deck}")
    print(f"          fails: {fails(deck) or 'none'}; advisor has no rule for: {ds.advisor_gaps(deck) or 'none'}")


def random_offers(rng: random.Random, n: int = 8) -> list:
    p = list(ds.pool())
    rng.shuffle(p)
    return [p[3 * i:3 * i + 3] for i in range(n)]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--log", type=Path, default=ROOT / "state" / "draft_log.jsonl")
    ap.add_argument("--random", type=int, default=200)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--show", type=int, default=3, help="print this many random drafts in full")
    a = ap.parse_args(argv)
    offers, opp = last_draft_offers(a.log) if a.log.exists() else ([], [])
    if offers:
        print(f"Replay of the last saved draft ({len(offers)} offers):")
        for i, o in enumerate(offers, 1):
            print(f"  pick {i}: {o}   opponent row: {opp[i - 1] if i - 1 < len(opp) else []}")
        show("old", run_old(offers))
        show("new", run_new(offers, opp))
    rng = random.Random(a.seed)
    tot = {"old": [], "new": []}
    fc = {"old": {}, "new": {}}
    for k in range(a.random):
        offs = random_offers(rng)
        for tag, fn in (("old", run_old), ("new", run_new)):
            d = fn(offs)
            tot[tag].append(ds.checklist(d)["score"])
            for f in fails(d):
                fc[tag][f] = fc[tag].get(f, 0) + 1
            if k < a.show:
                if tag == "old":
                    print(f"Random draft {k + 1}: offers {offs}")
                show(tag, d)
    if a.random:
        print(f"\n{a.random} random drafts (same offers for both pickers):")
        for tag in ("old", "new"):
            s = tot[tag]
            print(f"  {tag}: mean checklist {sum(s) / len(s):.2f}; hard-rule fails: "
                  + ", ".join(f"{k} {v}" for k, v in sorted(fc[tag].items())) if fc[tag] else
                  f"  {tag}: mean checklist {sum(s) / len(s):.2f}; hard-rule fails: none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
