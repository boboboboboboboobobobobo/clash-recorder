"""Which enemy troops took our tower hit points, per match and summed (read-only).

    python tools/loss_review.py --since 20261219              # losses of runs named >= 20261219
    python tools/loss_review.py --since 20261219 --pile win   # the same table for wins, to compare
    python tools/loss_review.py --since 20261219 --each       # one line per match as well

Reads state/matches/<pile>/<run>_m<n>/timeline.jsonl (tower hit points per sample) and units.jsonl (tracked troops).
Every drop of one of our princess towers (a new low read in two samples in a row) is shared equally among the enemy troops that are in our
half on that tower's lane at that moment (lane = left or right of the middle of the troops' x range, MID_X). A drop with
no such troop goes to "nothing seen" (a spell, or a troop the recorder missed). Troops the recogniser could not name
count as "unnamed". This is an attribution by presence, not by who actually hit: a tank standing next to the real
damage dealer gets an equal share.
"""
import argparse
import collections
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
JUMP = 600             # one step this large is a gap in the tower reading (or the tower dying), not one hit: kept apart
MID_X = 262.0          # reference frame is 524 px wide; unit x runs over the same frame


def rows(p: Path):
    with p.open(encoding="utf-8") as f:
        for line in f:
            try:
                yield json.loads(line)
            except ValueError:
                continue


def review(d: Path) -> dict:
    units = {round(r["t"], 2): r.get("units", []) for r in rows(d / "units.jsonl")}
    by: collections.Counter = collections.Counter()
    first60 = 0.0
    low: dict = {}                 # lowest reading confirmed by two samples in a row: single misreads must not count as damage
    last: dict = {}
    for r in rows(d / "timeline.jsonl"):
        hp = r.get("towers_abs") or {}
        for key, left in (("your_left", True), ("your_right", False)):
            v = hp.get(key)
            if v is None:
                continue
            seen = max(v, last.get(key, v))
            last[key] = v
            drop = low.setdefault(key, seen) - seen
            if drop <= 0:
                continue
            low[key] = seen
            near = [u.get("type") or "unnamed" for u in units.get(round(r["t"], 2), [])
                    if u.get("team") == "enemy" and u.get("side") == "your_half" and (u.get("x", 0) < MID_X) == left]
            if drop >= JUMP:
                near = ["jump (not read in between)"]
            for name in near or ["nothing seen"]:
                by[name] += drop / max(1, len(near))
            if (r.get("game_t") or r["t"]) <= 60:
                first60 += drop
    return {"by": by, "first60": first60}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--since", default="")
    ap.add_argument("--pile", default="loss")
    ap.add_argument("--each", action="store_true")
    a = ap.parse_args()
    total: collections.Counter = collections.Counter()
    n = 0
    for d in sorted((ROOT / "state" / "matches" / a.pile).glob("*_m*")):
        if d.name < a.since or not (d / "timeline.jsonl").exists() or not (d / "units.jsonl").exists():
            continue
        r = review(d)
        n += 1
        total.update(r["by"])
        if a.each:
            top = ", ".join(f"{k} {v:.0f}" for k, v in r["by"].most_common(4))
            print(f"{d.name}  first minute {r['first60']:.0f}  {top}")
    s = sum(total.values()) or 1.0
    print(f"\n{n} {a.pile} matches, {s:.0f} princess-tower hit points taken, {s / max(1, n):.0f} per match")
    for k, v in total.most_common(25):
        print(f"  {k:<22}{v:>8.0f}  {100 * v / s:5.1f} %")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
