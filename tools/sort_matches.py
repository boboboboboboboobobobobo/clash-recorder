"""Back-fill state/matches/{win,loss,draw,unknown}/ from the recorder's logs (idempotent) and print a table.

    python tools/sort_matches.py [--state state]

Reads state/events.jsonl, timeline.jsonl, units.jsonl, exec_log.jsonl and state/ends/. Re-running rewrites each
match folder in place (a match whose result changes moves to the right pile). See clash_recorder/archive.py for how
a result is decided; "unknown" means it could not be determined.
"""
from __future__ import annotations

import argparse
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from clash_recorder.analyze import load_config  # noqa: E402
from clash_recorder.archive import archive_all  # noqa: E402


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--state", default=str(ROOT / "state"))
    args = ap.parse_args(argv)
    cfg_path = ROOT / "config.json"
    cfg = load_config(cfg_path) if cfg_path.exists() else None
    summaries, incomplete = archive_all(Path(args.state), cfg)
    print(f"{'match':<28}{'result':<9}{'source':<22}{'dur_s':>7}  crowns(you/opp)  cards  deploys")
    for s in summaries:
        c = s["crowns"]
        you = f"{c['you_min']}" if c["you_min"] == c["you_max"] else f"{c['you_min']}-{c['you_max']}"
        opp = f"{c['opponent_min']}" if c["opponent_min"] == c["opponent_max"] else f"{c['opponent_min']}-{c['opponent_max']}"
        print(f"{s['name']:<28}{s['result']:<9}{(s['result_source'] or '-'):<22}{s['duration_s']!s:>7}  "
              f"{you + '/' + opp:<16} {s['cards_played_total']:>5}  {s['opponent_deploys']['count']:>7}")
    tally = Counter(s["result"] for s in summaries)
    print(f"\n{len(summaries)} matches: " + ", ".join(f"{k} {tally.get(k, 0)}" for k in ("win", "loss", "draw", "unknown"))
          + (f"; {incomplete} without match_end skipped" if incomplete else ""))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
