"""Decks of the opponents in the recorded matches -> data/live_opponents.json, for tools/deck_sim.py --opponents.

    python tools/live_opponents.py [--since 20261205] [--min-seen 5]

The recorder names only the cards an opponent played and it could identify, so most decks are incomplete. The missing cards are drawn from the
cards seen beside the known ones in the other matches (more shared cards = more weight); `seen` says how many of the 8 were really seen.
Opponent spells are never named in the recordings (0 of 479 decks), so the first missing card is a spell, and with three or more missing the
first two are. Which spell is an ASSUMPTION (SPELLS). A deck with 8 other cards seen has none.
"""
import argparse
import collections
import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tools")]
import selfplay as sp  # noqa: E402

SPELLS = {"Arrows": 5, "Fireball": 4, "Zap": 1}
OUT = ROOT / "data" / "live_opponents.json"


def seen_cards(events: Path) -> list:
    """Cards of one opponent, most often played first. A card named once at a doubtful moment still counts."""
    c = collections.Counter()
    for line in open(events, encoding="utf-8"):
        e = json.loads(line)
        if e.get("type") == "enemy_deploy" and e.get("card") and not e.get("mirror") and sp.C.known(e["card"]):
            c[e["card"]] += 1
    return [k for k, _ in c.most_common(8)]


def complete(deck: list, others: list, rng: random.Random) -> list:
    deck = list(deck)
    for _ in range(min(2, (9 - len(deck)) // 2 if len(deck) < 8 else 0)):
        cs = [c for c in SPELLS if c not in deck]
        deck.append(rng.choices(cs, [SPELLS[c] for c in cs])[0])
    while len(deck) < 8:
        w = collections.Counter()
        for o in others:
            k = len(set(o) & set(deck))
            for c in o:
                if c not in deck:
                    w[c] += (1 + k) ** 2
        cs = sorted(w)
        deck.append(rng.choices(cs, [w[c] for c in cs])[0])
    return deck


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--since", default="20261205")
    ap.add_argument("--min-seen", type=int, default=5)
    a = ap.parse_args()
    ms = []
    for d in sorted((ROOT / "state" / "matches").glob("*/*_m*"), key=lambda p: p.name):
        if d.name[:8] >= a.since and d.parent.name in ("win", "loss") and (d / "events.jsonl").exists():
            ms.append((d.name, d.parent.name, seen_cards(d / "events.jsonl")))
    full = [m for m in ms if len(m[2]) >= a.min_seen]
    out = [{"match": n, "result": r, "seen": len(c), "deck": complete(c, [o for k, _, o in full if k != n], random.Random(n))} for n, r, c in full]
    OUT.write_text(json.dumps({"_note": __doc__.splitlines()[0], "since": a.since, "decks": out}, indent=0), encoding="utf-8")
    print("matches", len(ms), "decks kept", len(out), "| seen cards", collections.Counter(o["seen"] for o in out),
          "| our record in them", collections.Counter(o["result"] for o in out))
