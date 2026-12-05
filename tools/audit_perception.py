"""Perception audit from the recorded files (state/timeline.jsonl, units.jsonl, events.jsonl): per match component rates, no ground truth needed.

    python tools/audit_perception.py                        # the five audited matches + the live run
    python tools/audit_perception.py --runs 20261126-211008:1 20261126-210146:2

Per match: tower drops no tower can cause (more than DROP_BASE * max + DROP_RATE * dt between two published samples), values that recur in
different matches (9, 15, 687 ...), ghost detections (units.GhostFilter replay: share of enemy detections), typing rate of fresh enemy
detections, mean enemy units per row, and the deploy over-count (assumed elixir of the enemy_deploy events against the most the
opponent can have regenerated: 5 + t/2.8 s before 2:00, double after; over_budget flags). Ground-truth components (units typing, ghosts
in crops) are in tools/audit_units.py and data/audit/.
"""
from __future__ import annotations

import argparse
import collections
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from clash_recorder.towers import DROP_BASE, DROP_RATE  # noqa: E402
from clash_recorder.units import GhostFilter  # noqa: E402

DEFAULT = ["20261126-172930:9", "20261126-203539:1", "20261126-210146:1", "20261126-210146:2", "20261126-211008:1", "20261126-211320:1"]


def load(path: Path, keys: set) -> dict:
    out: dict = collections.defaultdict(list)
    for line in open(path, encoding="utf-8"):
        try:
            r = json.loads(line)
        except ValueError:
            continue
        k = (r.get("run"), r.get("match"))
        if k in keys:
            out[k].append(r)
    return out


def regen_cap(t: float) -> float:
    return 5 + min(t, 120) / 2.8 + max(0.0, t - 120) / 1.4


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", nargs="*", default=DEFAULT)
    ap.add_argument("--json")
    a = ap.parse_args()
    keys = {(x.split(":")[0], int(x.split(":")[1])) for x in a.runs}
    state = ROOT / "state"
    tl, un, ev = load(state / "timeline.jsonl", keys), load(state / "units.jsonl", keys), load(state / "events.jsonl", keys)
    res = {}
    vals = collections.defaultdict(set)
    for k in sorted(keys):
        row = {"samples": len(tl.get(k, []))}
        last: dict = {}
        mx: dict = {}
        bad = []
        for r in tl.get(k, []):
            for n, v in (r.get("towers_abs") or {}).items():
                if v is None:
                    continue
                grp = n.split("_")[0] + ("_king" if n.endswith("king") else "_p")
                mx[grp] = max(mx.get(grp, 0), v)
                p = last.get(n)
                if p is not None and p[1] - v > DROP_BASE * mx[grp] + DROP_RATE * max(0.0, r["t"] - p[0]) and v > 0:
                    bad.append((r["t"], n, p[1], v))
                    vals[v].add(k)
                last[n] = (r["t"], v)
        row["impossible_drops"] = [(round(t, 1), n, a_, b_) for t, n, a_, b_ in bad]
        g = GhostFilter()
        n_in = typed = fresh = 0
        rows = un.get(k, [])
        for r in rows:
            us = [dict(u) for u in r["units"]]
            out = g.update(r["t"], us)
            n_in += sum(1 for u in us if u["team"] == "enemy")
            for u in out:
                if u["team"] == "enemy" and not u.get("stale"):
                    fresh += 1
                    typed += 1 if u.get("type") else 0
        row["enemy_detections"] = n_in
        row["ghost_share"] = round(g.dropped / max(1, n_in), 3)
        row["typing_rate"] = round(typed / max(1, fresh), 3)
        row["enemy_units_per_row"] = round(n_in / max(1, len(rows)), 2)
        deploys = [e for e in ev.get(k, []) if e.get("type") == "enemy_deploy"]
        dur = max((r["t"] for r in tl.get(k, [])), default=0.0)
        charged = sum(e.get("assumed_cost") or 0 for e in deploys)
        row["deploys"] = len(deploys)
        row["deploys_untyped"] = sum(1 for e in deploys if not e.get("typed"))
        row["elixir_charged"] = round(charged, 1)
        row["elixir_possible"] = round(regen_cap(dur), 1)
        row["overcount_ratio"] = round(charged / max(1.0, regen_cap(dur)), 2)
        row["over_budget_flags"] = sum(1 for e in deploys if e.get("over_budget"))
        res[f"{k[0]}:m{k[1]}"] = row
    res["recurring_bogus_values"] = {str(v): sorted(f"{a_}:m{b_}" for a_, b_ in ks) for v, ks in vals.items() if len(ks) >= 2}
    txt = json.dumps(res, indent=1)
    print(txt)
    if a.json:
        Path(a.json).write_text(txt, encoding="utf-8")


if __name__ == "__main__":
    main()
