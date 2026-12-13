"""Live A/B result of the defense round (engine "policy_ab", engine_hook.ab_arm): win rate per arm, from state/ab_arms.jsonl and the
archived matches (results inferred the way tools/match_report.py does for 'unknown' ones). Read-only.

    python tools/ab_report.py
"""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tools")]

import match_report as mr  # noqa: E402


def main() -> int:
    arms = {}
    p = ROOT / "state" / "ab_arms.jsonl"
    if not p.exists():
        print("no A/B matches yet (state/ab_arms.jsonl missing)")
        return 0
    for line in p.read_text(encoding="utf-8").splitlines():
        try:
            r = json.loads(line)
        except ValueError:
            continue
        arms[f"{r['run']}_m{r['match']}"] = r["arm"]
    costs = mr.load_costs()
    tally = {"new": [0, 0, 0], "old": [0, 0, 0]}          # wins, losses, unknown / not 'ok'
    for name, arm in sorted(arms.items()):
        for pile in ("win", "loss", "draw", "unknown"):
            d = ROOT / "state" / "matches" / pile / name
            if d.is_dir():
                row = mr.analyse(d, pile, costs, None, [])
                res = row["result"] if row and row.get("flag") == "ok" else "?"
                tally[arm][0 if res == "win" else 1 if res == "loss" else 2] += 1
                print(f"{name:<24} {arm:<4} {res}")
                break
    for arm, (w, l, u) in tally.items():
        n = w + l
        se = math.sqrt(w / n * (1 - w / n) / n) * 100 if n else 0.0
        print(f"{arm}: {w} W / {l} L = {100.0 * w / n if n else 0:.0f}% +- {se:.0f} (n {n}, {u} without a result)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
