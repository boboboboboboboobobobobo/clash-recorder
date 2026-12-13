"""Triple Draft helper for the dashboard.

    python tools/draft_mode.py                 # LIVE: wait for the draft pick screen, make 8 picks, stop when the battle starts
    python tools/draft_mode.py --dry-run       # same, but never clicks (logs what it would tap)
    python tools/draft_mode.py --image F.png   # read one saved frame: print offered cards and the pick (no window, no input)
    python tools/draft_mode.py name CROP.png "Card Name"      # save a crop as a card exemplar
    python tools/draft_mode.py outcome win|loss|draw          # log the last draft's result (for tier learning)
    python tools/draft_mode.py advise "Hog Rider,Cannon" --picked "Zap,Archers" [--pair] [--opp "Balloon,Minions,Bats"]
                                               # offline: rank offered cards with the deck scorer (no window, no input).
                                               # --pair = 2-card draft: the card you do not take goes to the opponent
    python tools/draft_mode.py learn           # rebuild data/draft_learned.json from state/matches (per-card bot record)

The USER enters Triple Draft by hand; this tool never navigates menus and taps only the 3 offered cards. It takes the shared
lock state/game_lock, refuses if state/latest.json says a match is running or the first screen is a battle, polls every ~0.3 s
for up to --timeout seconds (default 600), logs to state/draft_log.jsonl, and F9 stops it. It taps only the verified 'Choose Your Card'
screen with all three cards showing, re-reads unnamed cards for 3 s before a cost-based pick, finishes 90 s after the 8th pick if no battle is
seen, and writes the deck to state/draft_deck.json (the advisor uses it for the next match). See clash_recorder/draftflow.py.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from clash_recorder import draftflow as df  # noqa: E402


def read_image(path: Path, cfg: dict) -> int:
    import cv2
    from clash_recorder import draft
    img = cv2.imread(str(path))
    if img is None:
        print("cannot read", path)
        return 2
    boxes = df.find_offers(img, cfg)
    if boxes is None:
        print("no draft pick screen found in this image")
        return 1
    m = df.CardMatcher()
    names = []
    for b in boxes:
        nm, sc = m.identify(df.crop(img, b))
        names.append(nm)
        print("card box", b, "->", nm, sc)
    known = [n for n in names if n]
    if known:
        print(draft.explain(draft.choose_pick(known)))
    return 0


def _names(text: str) -> list:
    return [x.strip() for x in (text or "").split(",") if x.strip()]


def advise(offered: str, picked: str = "", opp: str = "", pair: bool = False, total: int = 8) -> int:
    """Offline pick advice: prints the ranking of the offered cards. Never touches the game."""
    from clash_recorder import draftscore
    df.load_draft_extra()
    off = _names(offered)
    if not off:
        print("no offered card given")
        return 2
    r = draftscore.choose_pick(off, picked=_names(picked), opponent_offered=[_names(opp)] if _names(opp) else None,
                               mode="pair" if pair else None, total=total)
    print("pick:", r["pick"])
    for x in r["ranking"]:
        print("  %-18s %7.2f  %s" % (x["card"], x["total"], x["breakdown"]))
        for n in x["notes"][:6]:
            print("      -", n)
    return 0


def learn() -> int:
    from clash_recorder import draftlearn
    return draftlearn.main()


def log_outcome(result: str, log_path: Path = df.LOG_PATH) -> int:
    deck = None
    if log_path.exists():
        for line in log_path.read_text(encoding="utf-8").splitlines():
            try:
                r = json.loads(line)
            except ValueError:
                continue
            if r.get("event") == "draft_complete":
                deck = r.get("deck")
    if deck is None:
        print("no completed draft in", log_path)
        return 1
    df.append_jsonl(log_path, {"event": "outcome", "result": result, "deck": deck})
    print("logged", result, "for", deck)
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", nargs="*", help="name CROP NAME | outcome RESULT")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--image", type=Path)
    ap.add_argument("--timeout", type=float, default=600.0)
    ap.add_argument("--max-actions", type=int, default=24)
    ap.add_argument("--interval", type=float, default=0.3)
    ap.add_argument("--log", type=Path, default=df.LOG_PATH)
    ap.add_argument("--picked", default="", help="advise: cards already drafted, comma separated")
    ap.add_argument("--opp", default="", help="advise: cards the opponent was offered / holds, comma separated")
    ap.add_argument("--pair", action="store_true", help="advise: 2-card draft, the other card goes to the opponent")
    ap.add_argument("--total", type=int, default=8, help="advise: number of cards we draft ourselves")
    a = ap.parse_args(argv)
    cfg = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))

    if a.cmd and a.cmd[0] == "name" and len(a.cmd) == 3:
        print("saved", df.save_exemplar(Path(a.cmd[1]), a.cmd[2]))
        return 0
    if a.cmd and a.cmd[0] == "outcome" and len(a.cmd) == 2 and a.cmd[1] in ("win", "loss", "draw"):
        return log_outcome(a.cmd[1], a.log)
    if a.cmd and a.cmd[0] == "advise" and len(a.cmd) == 2:
        return advise(a.cmd[1], a.picked, a.opp, a.pair, a.total)
    if a.cmd and a.cmd == ["learn"]:
        return learn()
    if a.cmd:
        ap.error("unknown command")
    if a.image:
        return read_image(a.image, cfg)

    if df.latest_in_match():
        print("refused: state/latest.json says a match is running")
        return 3
    try:
        df.acquire_lock("draft_mode")
    except df.LockBusy as e:
        print("refused:", e)
        return 4
    env = df.LiveEnv(cfg)
    runner = df.DraftRunner(env, cfg, df.CardMatcher(), lambda r: df.append_jsonl(a.log, r), a.dry_run, a.max_actions, a.timeout,
                            deck_path=df.DRAFT_DECK_PATH)       # the finished deck goes to state/draft_deck.json for the advisor
    df.append_jsonl(a.log, {"event": "start", "dry_run": a.dry_run, "timeout_s": a.timeout})
    print(f"draft mode on (dry_run={a.dry_run}): enter Triple Draft yourself; F9 stops. Waiting for the pick screen...", flush=True)
    last = ""
    try:
        while not runner.stopped and not runner.done:
            out = runner.tick(time.monotonic())
            msg = f"{out.get('result')}: {out.get('why', '')} {out.get('chosen', '')}".strip()
            if msg != last:
                print(time.strftime("%H:%M:%S"), msg, flush=True)
                last = msg
            df.touch_lock()
            time.sleep(a.interval)
    except KeyboardInterrupt:
        pass
    finally:
        env.release()
        df.release_lock()
        df.append_jsonl(a.log, {"event": "end", "reason": runner.reason, "picked": runner.picked})
    print("done:", runner.reason, runner.picked)
    return 0 if runner.done else 1


if __name__ == "__main__":
    sys.exit(main())
