"""Where the play scorer stands: data collected, staleness of the weights, the latest held-out numbers, and the go / no-go for a live trial.

    python tools/brain_status.py

Reads state/exec_log.jsonl(.old), state/matches/*, data/brain/weights.npz and state/brain/eval.json (written by
tools/brain_explore_eval.py). Reads only; nothing here touches the game, and it never switches BRAIN_PICK on.

Go / no-go for a LIVE trial of brain.pick (all must hold, on the latest eval.json):
  * at least GO_MIN_PAIRS explore pairs (explore play + the advisor's original, held-out)
  * explore-pair sign accuracy above GO_ACC, with the Wilson 95% lower bound above 50%
  * corr(predicted advantage, real) with its 95% lower bound above 0
  * on our held-out plays the model adds more than the board-only seed control ("adds" > "adds_control")
"""
from __future__ import annotations

import json
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WEIGHTS = ROOT / "data" / "brain" / "weights.npz"
EVAL = ROOT / "state" / "brain" / "eval.json"
GO_MIN_PAIRS = 200
GO_ACC = 0.60
TARGET_PAIRS = 300


def explore_counts(root: Path = ROOT) -> dict:
    n = {"explore": 0, "paired": 0, "card": 0, "lane": 0, "uncertain": 0}
    for name in ("exec_log.jsonl.old", "exec_log.jsonl"):
        try:
            f = open(root / "state" / name, encoding="utf-8", errors="ignore")
        except OSError:
            continue
        with f:
            for line in f:
                if '"explore"' not in line:
                    continue
                try:
                    e = json.loads(line)
                except ValueError:
                    continue
                if e.get("event") != "batch" or e.get("result") != "played" or e.get("dry_run"):
                    continue
                for p in e.get("plays") or []:
                    if p.get("explore"):
                        n["explore"] += 1
                        n[p["explore"]] = n.get(p["explore"], 0) + 1
                        n["paired"] += 1 if p.get("orig") else 0
                        n["uncertain"] += 1 if (p.get("explore_pick") or {}).get("how") == "uncertain" else 0
    return n


def match_time(name: str):
    try:
        return datetime.strptime(name[:15], "%Y%m%d-%H%M%S").timestamp()
    except ValueError:
        return None


def matches_since(t: float, root: Path = ROOT) -> tuple:
    total, since = 0, 0
    for pile in ("win", "loss", "unknown"):
        d = root / "state" / "matches" / pile
        if not d.is_dir():
            continue
        for m in d.iterdir():
            if m.is_dir():
                total += 1
                mt = match_time(m.name)
                since += 1 if mt is not None and mt > t else 0
    return total, since


def go_no_go(ev: dict) -> tuple:
    """(go, reasons) from an eval.json dict."""
    ex = ev.get("explore") or {}
    gen = (ev.get("general") or {}).get("ours") or {}
    checks = [
        (ex.get("n", 0) >= GO_MIN_PAIRS, "pairs %d >= %d" % (ex.get("n", 0), GO_MIN_PAIRS)),
        ((ex.get("acc") or 0) > GO_ACC, "pair accuracy %.0f%% > %.0f%%" % (100 * (ex.get("acc") or 0), 100 * GO_ACC)),
        (((ex.get("acc_ci") or [0, 0])[0] or 0) > 0.5, "accuracy 95%% lower bound %.0f%% > 50%%" % (100 * ((ex.get("acc_ci") or [0, 0])[0] or 0))),
        (((ex.get("corr_ci") or [-1, 0])[0] or -1) > 0, "corr 95%% lower bound %+.2f > 0" % ((ex.get("corr_ci") or [-1, 0])[0] or -1)),
        ((gen.get("adds") or 0) > (gen.get("adds_control") or 0), "adds %+.3f > control %+.3f" % (gen.get("adds") or 0, gen.get("adds_control") or 0)),
    ]
    return all(ok for ok, _ in checks), checks


def main() -> int:
    n = explore_counts()
    print("explore plays collected: %d (card %d, lane %d); with the advisor's original logged (paired): %d; picked by uncertainty: %d" % (
        n["explore"], n["card"], n["lane"], n["paired"], n["uncertain"]))
    print("  target %d pairs: %d to go" % (TARGET_PAIRS, max(0, TARGET_PAIRS - n["explore"])))
    if WEIGHTS.exists():
        wt = WEIGHTS.stat().st_mtime
        total, since = matches_since(wt)
        print("weights trained %s; archived matches %d, since then %d" % (time.strftime("%Y-%m-%d %H:%M", time.localtime(wt)), total, since))
    else:
        print("no weights (run tools/brain_data.py then tools/train_brain.py)")
    if not EVAL.exists():
        print("no held-out evaluation yet: run tools/brain_explore_eval.py")
        return 0
    ev = json.loads(EVAL.read_text(encoding="utf-8"))
    g = (ev.get("general") or {}).get("ours") or {}
    print("latest held-out (%s, %d matches, %d seeds):" % (ev.get("time"), ev.get("matches", 0), ev.get("seeds", 0)))
    print("  our plays n=%s: corr full %.3f, board-only %.3f, control %.3f; adds %+.3f vs control %+.3f" % (
        g.get("n"), g.get("full", 0), g.get("base", 0), g.get("control", 0), g.get("adds", 0), g.get("adds_control", 0)))
    ex = ev.get("explore") or {}
    if ex.get("n"):
        print("  explore pairs n=%d: accuracy %.0f%% [95%% %.0f-%.0f%%], corr %+.2f [95%% %+.2f, %+.2f]" % (
            ex["n"], 100 * ex["acc"], 100 * ex["acc_ci"][0], 100 * ex["acc_ci"][1], ex["corr"], ex["corr_ci"][0], ex["corr_ci"][1]))
    go, checks = go_no_go(ev)
    print("live trial go/no-go: %s" % ("GO" if go else "NO-GO"))
    for ok, why in checks:
        print("  [%s] %s" % ("x" if ok else " ", why))
    return 0


if __name__ == "__main__":
    sys.exit(main())
