"""Set the in-game battle deck to a target deck (default: notes/deck_proposal.json) through the Cards tab.

    python tools/apply_deck.py                 # DRY RUN (default): reads the deck, prints the swaps and the steps, clicks nothing
    python tools/apply_deck.py --plan          # same, only the swap list
    python tools/apply_deck.py --go            # live: really swaps cards (takes state/game_lock; F9 aborts)
    python tools/apply_deck.py --deck "Archers,Arrows,Giant,Goblin Cage,Mini P.E.K.K.A,Musketeer,Skeletons,Spear Goblins"
    python tools/apply_deck.py --image data/screens_deck/live_decks_page.png --plan   # plan from a saved Decks-page frame

Flow (learned live on 2026-11-26): home > Cards tab > Collection tab > scroll to the card > tap it > popup (Info or Upgrade,
and Use) > Use > the Decks page shows "Select card to be replaced" with a blue OK button > tap the deck slot (the swap is
immediate) > OK.  After every swap the 8 slots are read back and compared; the run stops at the first surprise.

Safety: refuses while state/latest.json says in_match; takes the shared lock state/game_lock (stale after 10 min); brings
the game window to the front and refuses when it is still covered or minimized; every tap re-checks F9, the window and
the match gate; never taps anything but tabs, collection tiles, Use, deck slots and OK (no shop, no gem, no Upgrade); stops
on any screen it does not know.  Writes state/deck_applied.json after a verified run, screenshots to
state/deck_flow/apply-<time>/ and a log state/deck_flow/apply_log.jsonl.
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

from clash_recorder import deckops as d  # noqa: E402


def read_current(args: argparse.Namespace, cfg: dict) -> tuple:
    """(deck names or None, source description) without clicking: a saved frame, or the live window when it shows the Decks page."""
    if args.image:
        img = cv2.imread(str(args.image))
        if img is None:
            return None, f"cannot read {args.image}"
        page = d.classify_page(img, cfg)
        got = d.read_deck(img)
        if page.name in ("deck_page", "deck_replace") and len(got) == 8 and all(n for n, _ in got):
            return [n for n, _ in got], f"saved frame {args.image}"
        return None, f"{args.image} is not a readable Decks page ({page.name})"
    try:
        g = d.LiveGame(cfg)
        h = g._find()
        r = g.win.get_rect(h)
        if r is None or g.win.is_covered(h, r):
            raise d.Stop("the game window is covered")
        img = g.win.grab(r, g.sct)
        page = d.classify_page(img, cfg)
        got = d.read_deck(img)
        if page.name in ("deck_page", "deck_replace") and len(got) == 8 and all(n for n, _ in got):
            return [n for n, _ in got], "live window (Decks page showing)"
        why = f"live window shows {page.name}, not the Decks page"
    except d.Stop as e:
        why = str(e)
    applied = d.STATE / "deck_applied.json"
    if applied.exists():
        try:
            return json.loads(applied.read_text(encoding="utf-8"))["deck"], f"state/deck_applied.json ({why})"
        except (OSError, ValueError, KeyError):
            pass
    return None, why


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--deck", help="comma separated 8 card names (default: notes/deck_proposal.json)")
    ap.add_argument("--go", action="store_true", help="click for real (default is a dry run)")
    ap.add_argument("--plan", action="store_true", help="only print the swap list")
    ap.add_argument("--image", type=Path, help="read the current deck from a saved Decks-page screenshot")
    ap.add_argument("--max-swaps", type=int, default=8)
    ap.add_argument("--stay", action="store_true", help="do not return to the home screen at the end")
    args = ap.parse_args()
    cfg = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
    target = [x.strip() for x in args.deck.split(",")] if args.deck else d.load_proposal()
    if len(target) != 8 or len(set(target)) != 8:
        print("the deck must be 8 different cards:", target)
        return 2
    print("target deck:", ", ".join(target))

    if not args.go:
        cur, src = read_current(args, cfg)
        if cur is None:
            print("current deck: unknown (%s); nothing to plan" % src)
            return 1
        print("current deck: %s   [%s]" % (", ".join(cur), src))
        plan = d.plan_swaps(cur, target)
        if not plan:
            print("plan: the deck already matches")
        for slot, out, inn in plan:
            print("plan: slot %d: %s -> %s" % (slot, out, inn))
        if not args.plan:
            for slot, out, inn in plan:
                print("  steps: Cards tab > Collection tab > scroll to %s > tap it > Use > tap slot %d (%s) > OK" % (inn, slot, out))
            print("dry run: nothing was clicked (use --go)")
        return 0

    ok, why = d.match_gate()
    print("gate:", why)
    if not ok:
        print("refused: a match is on")
        return 3
    stamp = time.strftime("%Y%m%d-%H%M%S")
    try:
        with d.GameLock("apply_deck"):
            game = d.LiveGame(cfg)
            try:
                game.prepare()
                s = d.Session(game, cfg, shot_dir=d.STATE / "deck_flow" / f"apply-{stamp}",
                              log_path=d.STATE / "deck_flow" / "apply_log.jsonl", lock_path=d.LOCK_PATH,
                              gate=lambda: None if d.match_gate()[0] else "a match started (state/latest.json in_match)")
                res = d.apply_deck(s, target, args.max_swaps)
                d.write_deck_applied(res)
                print("done: deck is now", ", ".join(res["after"]))
                for sw in res["swaps"]:
                    print("  slot %d: %s -> %s" % (sw["slot"], sw["out"], sw["in"]))
                if not args.stay:
                    d.go_home(s)
            finally:
                game.close()
    except d.LockBusy as e:
        print("refused:", e)
        return 3
    except d.Stop as e:
        print("STOPPED:", e)
        return 4
    return 0


if __name__ == "__main__":
    sys.exit(main())
