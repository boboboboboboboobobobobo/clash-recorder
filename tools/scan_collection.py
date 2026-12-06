"""Read every card and level from the Cards > Collection page, save them, and build a deck proposal from them.

    python tools/scan_collection.py                 # DRY RUN (default): says what it would do, clicks nothing
    python tools/scan_collection.py --go            # live: opens Cards > Collection, scrolls top to bottom, reads each page
    python tools/scan_collection.py --images DIR    # re-read the screenshots of an earlier scan (no game needed)
    python tools/scan_collection.py --go --no-build # scan only, do not rebuild notes/deck_proposal.json

Live it taps only the Cards tab and the Collection tab and turns the mouse wheel; it never taps a card, Upgrade, the shop
or anything paid.  It refuses during a match, takes state/game_lock, stops on F9 and on any screen it does not know.
Every page is saved to state/deck_flow/scan-<time>/ so a card that was not read can be fixed from the picture.
Writes data/account_levels.json (levels and counts merged into what was there) and then runs tools/build_deck.py.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import cv2  # noqa: E402

from clash_recorder import collection as col  # noqa: E402
from clash_recorder import deckops as d  # noqa: E402

MAX_PAGES = 30


def read_page(img) -> list:
    """One screenshot -> [{name, level, have, need, unlocked}] for the tiles inside the grid band (names may be None)."""
    try:
        return col.read_screen(d.to_ref(img))
    except Exception as exc:        # noqa: BLE001  one unreadable page must not end the scan
        print("  page not read:", repr(exc))
        return []


def merge(found: dict, unknown: list, readings: list, page: int) -> None:
    """Keep the best reading of each named card (a level beats no level); count tiles whose art was not recognised."""
    for r in readings:
        if r.get("name") is None:
            unknown.append({"page": page, "row": r.get("row"), "col": r.get("col"), "level": r.get("level")})
            continue
        old = found.get(r["name"])
        if old is None or (old.get("level") is None and r.get("level") is not None):
            found[r["name"]] = r


def header_score(img) -> float:
    return d._best_match(cv2.cvtColor(d.to_ref(img), cv2.COLOR_BGR2GRAY), "hdr_card_collection")


def scan_live(s: "d.Session") -> list:
    """Scroll the Collection page from the top to the bottom; returns the screenshots (reference size)."""
    img = d.go_cards(s, "collection_page")
    if header_score(img) < d.HDR_MIN:
        # nothing is dragged on a page that is not proven to be the collection (scan-20261206-014613 dragged the Decks page into the shop)
        s.fail("the Card Collection header is not on screen (match %.2f); nothing was scrolled" % header_score(img), img)
    shots, prev = [], None
    for i in range(MAX_PAGES):
        img, page = s.look("scan_%02d" % i)
        # once scrolled, the tab header is off screen and a full grid of tiles reads as the deck page (scan-20261206-012627)
        if (i == 0 and header_score(img) < d.HDR_MIN) or (page.name != "collection_page" and not (i > 0 and page.name == "deck_page")):
            s.fail("scanning the collection but the screen is %s (%s)" % (page.name, page.why), img)
        grid = cv2.cvtColor(img[200:760], cv2.COLOR_BGR2GRAY)
        if prev is not None and prev.shape == grid.shape and float(cv2.absdiff(prev, grid).mean()) < 2.0:
            break                          # the picture did not move: bottom reached
        prev = grid
        if i > 0 and not [b for b in d.find_badges(img) if b[1] >= 150]:
            break                          # no owned card on the page any more: the grey "Not found" section
        shots.append(img)
        s.game.scroll(-d.SCROLL_STEP)
        s.game.sleep(0.6)
    s.game.scroll(d.SCROLL_TOP)
    return shots


def save(found: dict, path: Path = col.ACCOUNT_PATH) -> "col.Collection":
    try:
        acc = col.load_account(path)
    except (OSError, ValueError):
        acc = col.Collection()
    for name, r in found.items():
        acc.set_card(name, r.get("level"), r.get("have"), r.get("need"), True, "scan")
    acc.extra["source"] = "tools/scan_collection.py, " + time.strftime("%Y-%m-%d %H:%M")
    col.save_account(acc, path)
    return acc


def report(found: dict, unknown: list, pages: int) -> None:
    print("pages read: %d, cards named: %d, tiles not recognised: %d" % (pages, len(found), len(unknown)))
    for name in sorted(found):
        r = found[name]
        cnt = "%s/%s" % (r.get("have"), r.get("need")) if r.get("need") is not None else "?"
        print("  %-18s level %-4s cards %s" % (name, r.get("level") if r.get("level") is not None else "?", cnt))
    no_level = sorted(n for n, r in found.items() if r.get("level") is None)
    if no_level:
        print("level not read (old value kept): " + ", ".join(no_level))
    if unknown:
        print("%d tile(s) could not be named; they are left out of the deck choice (see the saved pages)" % len(unknown))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--go", action="store_true", help="click for real (default is a dry run)")
    ap.add_argument("--images", type=Path, help="read saved scan screenshots instead of the game")
    ap.add_argument("--no-build", action="store_true", help="do not run tools/build_deck.py afterwards")
    ap.add_argument("--no-save", action="store_true", help="do not write data/account_levels.json")
    args = ap.parse_args(argv)

    shots = []
    if args.images:
        for p in sorted(Path(args.images).glob("*.png")):
            img = cv2.imread(str(p))
            if img is not None:
                shots.append(img)
        if not shots:
            print("no screenshots in", args.images)
            return 1
    elif not args.go:
        print("dry run: would open Cards > Collection, scroll from top to bottom reading every tile, save the levels to")
        print("data/account_levels.json and rebuild notes/deck_proposal.json. Taps only the two tabs. Use --go.")
        return 0
    else:
        cfg = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
        ok, why = d.match_gate()
        print("gate:", why)
        if not ok:
            print("refused: a match is on")
            return 3
        stamp = time.strftime("%Y%m%d-%H%M%S")
        try:
            with d.GameLock("scan_collection"):
                game = d.LiveGame(cfg)
                try:
                    game.prepare()
                    s = d.Session(game, cfg, shot_dir=d.STATE / "deck_flow" / f"scan-{stamp}",
                                  log_path=d.STATE / "deck_flow" / "apply_log.jsonl", lock_path=d.LOCK_PATH,
                                  gate=lambda: None if d.match_gate()[0] else "a match started (state/latest.json in_match)")
                    shots = scan_live(s)
                    d.go_home(s)
                finally:
                    game.close()
        except d.LockBusy as e:
            print("refused:", e)
            return 3
        except d.Stop as e:
            print("STOPPED:", e)
            return 4

    found, unknown = {}, []
    for i, img in enumerate(shots):
        merge(found, unknown, read_page(img), i)
    report(found, unknown, len(shots))
    if not found:
        print("nothing was read; the old levels are kept")
        return 1
    if not args.no_save:
        acc = save(found)
        print("saved %d cards with a level to %s" % (len(acc.levels()), col.ACCOUNT_PATH.name))
    if len(unknown) > len(found):
        print("most tiles were not recognised, so no deck was built; the pages are saved and the reader has to be taught from them")
    elif not args.no_build and not args.no_save:
        r = subprocess.run([sys.executable, str(ROOT / "tools" / "build_deck.py"), "--assume-cards-ok"], cwd=ROOT, capture_output=True,
                           text=True, timeout=300)
        tail = (r.stdout.strip().splitlines() or [r.stderr.strip()[-300:] or "build_deck gave no output"])[-1]
        print("deck proposal:", tail)
    return 0


if __name__ == "__main__":
    sys.exit(main())
