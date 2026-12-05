"""Upgrade the cards of the battle deck with GOLD only, in the order of clash_recorder.deckbuilder.rank_upgrades.

    python tools/auto_upgrade.py                    # DRY RUN (default): prints the ranked upgrade list, clicks nothing
    python tools/auto_upgrade.py --go               # live (takes state/game_lock; F9 aborts)
    python tools/auto_upgrade.py --go --max-gold 400 --max-upgrades 2
    python tools/auto_upgrade.py --deck "Archers,Arrows,Giant,Goblin Cage,Mini P.E.K.K.A,Musketeer,Skeletons,Spear Goblins"
    python tools/auto_upgrade.py --image FRAME.png  # also show which deck tiles of a saved Collection screenshot have a green bar

The deck is --deck, else state/deck_applied.json (written by apply_deck.py), else notes/deck_proposal.json.  Levels and card
counts come from data/account_levels.json and data/account_counts.json, which can be stale: the ranking only decides the
ORDER; what is actually done is decided on the screen, card by card:
  1. the tile's progress bar must be green (enough cards);
  2. the card popup's Upgrade button must be green AND carry a yellow COIN icon (a gem price has no coin: never tapped);
  3. its price (digits read from the button, else the table price when the digit count matches) must fit what is left of
     --max-gold (default 1500); at most --max-upgrades upgrades per run (default 5);
  4. the flow measured live on 2026-11-26 (Goblin Hut L3 to L4 for 50 gold): popup Upgrade > card detail page with a green
     coin "Upgrade" (beside it a purple gem-cards button that is never tapped) > tooltip with a green coin "Confirm" > the
     full-screen level-up page (tap a blank spot) > back on the collection.  Every step must show the SAME price on a coin
     button; anything else (gem, unknown dialog, a missing page) stops the run at once and leaves the screen as it is.
Never taps the shop, a gem, a price in real money, or a card popup's Info/Use.  Logs to state/upgrade_log.jsonl (every tap,
every attempt with the screenshots taken before the tap, after the Upgrade tap and after the confirmation, saved under
state/deck_flow/upgrade-<time>/).
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import cv2  # noqa: E402

from clash_recorder import deckbuilder as db  # noqa: E402
from clash_recorder import deckops as d  # noqa: E402

LEVELS = ROOT / "data" / "account_levels.json"
COUNTS = ROOT / "data" / "account_counts.json"
LOG = d.STATE / "upgrade_log.jsonl"


def current_deck(arg: str | None) -> tuple:
    if arg:
        return [x.strip() for x in arg.split(",")], "--deck"
    applied = d.STATE / "deck_applied.json"
    if applied.exists():
        try:
            return json.loads(applied.read_text(encoding="utf-8"))["deck"], "state/deck_applied.json"
        except (OSError, ValueError, KeyError):
            pass
    return d.load_proposal(), "notes/deck_proposal.json"


def ranked_rows(deck: list) -> tuple:
    """(rows from rank_upgrades, notes) for the deck, from the (possibly stale) account files."""
    acct = json.loads(LEVELS.read_text(encoding="utf-8"))
    levels = acct["levels"]
    notes = []
    try:
        counts = json.loads(COUNTS.read_text(encoding="utf-8")).get("have")
    except (OSError, ValueError):
        counts = None
    known = [n for n in deck if n in levels]
    for n in deck:
        if n not in levels:
            notes.append("%s has no level in data/account_levels.json: not ranked" % n)
    ref = int(acct.get("enemy_level_default", 4))
    rows = db.rank_upgrades(known, levels, counts, None, ref, db.advisor_knowledge()) if len(known) == len(deck) else _rank_partial(deck, known, levels, counts, ref)
    notes.append("levels/counts are read from data/account_*.json (not live): the screen decides each upgrade")
    return rows, notes


def _rank_partial(deck: list, known: list, levels: dict, counts: dict, ref: int) -> list:
    """rank_upgrades needs all 8 cards; with missing levels fall back to the table order of the cards we do know."""
    rows = []
    for i, n in enumerate(known, 1):
        st = d.col.upgrade_step(n, levels[n])
        if st:
            rows.append({"card": n, "from": levels[n], "to": levels[n] + 1, "gold": st["gold"], "need": st["need"],
                         "have": (counts or {}).get(n), "gain": 0.0, "value_per_1000_gold": 1000.0 / max(1, st["gold"]),
                         "status": "unknown_cards", "rank": i})
    rows.sort(key=lambda r: r["gold"])
    return rows


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--go", action="store_true", help="click for real (default is a dry run)")
    ap.add_argument("--deck", help="comma separated 8 card names")
    ap.add_argument("--max-gold", type=int, default=1500, help="most gold to spend in this run (default 1500)")
    ap.add_argument("--max-upgrades", type=int, default=5, help="most upgrades in this run (default 5)")
    ap.add_argument("--image", type=Path, help="a saved Collection screenshot: show which deck tiles have a green bar")
    ap.add_argument("--stay", action="store_true", help="do not return to the home screen at the end")
    args = ap.parse_args()
    cfg = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
    deck, src = current_deck(args.deck)
    print("deck (%s): %s" % (src, ", ".join(deck)))
    rows, notes = ranked_rows(deck)
    print("rank_upgrades order (table gold, cards needed, status from the stale data files):")
    for r in rows:
        print("  %d. %-14s L%d -> L%d  gold %-5d cards %-3d have %-4s %s" % (
            r["rank"], r["card"], r["from"], r["to"], r["gold"], r["need"], r["have"], r["status"]))
    for n in notes:
        print("note:", n)
    print("caps: max gold %d, max upgrades %d" % (args.max_gold, args.max_upgrades))

    if args.image:
        im = cv2.imread(str(args.image))
        if im is None:
            print("cannot read", args.image)
            return 2
        print("saved frame %s: page %s" % (args.image, d.classify_page(im, cfg).name))
        for t in d.read_collection(im):
            if t["name"] in deck or t["upgradable"]:
                print("  tile %-14s upgradable(green bar)=%s" % (t["name"], t["upgradable"]))

    if not args.go:
        print("dry run: nothing was clicked (use --go)")
        return 0

    ok, why = d.match_gate()
    print("gate:", why)
    if not ok:
        print("refused: a match is on")
        return 3
    stamp = time.strftime("%Y%m%d-%H%M%S")
    try:
        with d.GameLock("auto_upgrade"):
            game = d.LiveGame(cfg)
            try:
                game.prepare()
                s = d.Session(game, cfg, shot_dir=d.STATE / "deck_flow" / f"upgrade-{stamp}", log_path=LOG, lock_path=d.LOCK_PATH,
                              gate=lambda: None if d.match_gate()[0] else "a match started (state/latest.json in_match)")
                s.log("start", deck=deck, max_gold=args.max_gold, max_upgrades=args.max_upgrades, rows=[r["card"] for r in rows])
                res = d.upgrade_run(s, rows, args.max_gold, args.max_upgrades)
                s.log("end", gold_spent=res["gold_spent"], upgrades=len(res["done"]))
                print("done: %d upgrade(s), %d gold" % (len(res["done"]), res["gold_spent"]))
                for r in res["done"]:
                    print("  upgraded %s for %s gold (%s)" % (r["card"], r["price"], r["why"]))
                for r in res["skipped"]:
                    print("  skipped  %s: %s" % (r["card"], r["why"]))
                if not args.stay:
                    d.go_home(s)
            finally:
                game.close()
    except d.LockBusy as e:
        print("refused:", e)
        return 3
    except d.Stop as e:
        print("STOPPED:", e)
        d.log_jsonl(LOG, {"event": "stopped", "why": str(e)})
        return 4
    return 0


if __name__ == "__main__":
    sys.exit(main())
