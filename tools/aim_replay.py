"""Replay state/units.jsonl to measure spell aim: would the aimed point have covered the units where they were later?

    python tools/aim_replay.py [--lead 0.7] [--units state/units.jsonl]

For every recorded frame with an enemy clump (3 or more units within advise.CLUMP_PX, below advise.ARROW_Y, one lane) it builds
the velocity estimate from the frames BEFORE it (play.MotionTracker, no peeking ahead), then compares, against the real positions
of the same tracked units `lead` seconds later (nearest recorded frame): UNAIMED = the old aim (mean of the clump at its current
positions) vs AIMED = advise.plan_spell (velocity prediction and minimum-enclosing-circle cover). Coverage uses the true spell
radius without the aim margin, on the units' GROUND positions (badge + advise.body_dy; 2026-11-27 spell audit). Units that died or were lost before `lead` are dropped. Frames are about 0.3 s apart, so
consecutive events overlap; the numbers are per event, not independent samples.
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import advise  # noqa: E402
import play  # noqa: E402


def load_matches(path: Path) -> list[list[dict]]:
    out: dict[tuple, list[dict]] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            try:
                r = json.loads(line)
            except ValueError:
                continue                     # a torn line (two writers, 2026-11-26) is skipped
            out.setdefault((r["run"], r["match"]), []).append(r)
    return list(out.values())


def covered(aim: tuple[float, float], units: list[dict], radius_t: float) -> int:
    """Units whose GROUND position (badge + advise.body_dy, 2026-11-27 spell audit) is inside the circle."""
    a = advise._tp(*aim)
    return sum(1 for u in units if math.dist(a, advise._tp(u["x"], u["y"] + advise.body_dy(u))) <= radius_t)


def events(rows: list[dict], lead: float):
    """Yield (current group with velocities, the same units `lead` s later) for every frame with a clump."""
    trk = play.MotionTracker()
    ann = [trk.update([u for u in r["units"] if u["team"] == "enemy" and not u.get("stale")], r["t"]) for r in rows]
    for i, r in enumerate(rows):
        j = next((k for k in range(i + 1, len(rows)) if rows[k]["t"] - r["t"] >= lead - 0.05), None)
        if j is None or rows[j]["t"] - r["t"] > lead + 0.25:
            continue
        later = {u["tid"]: u for u in ann[j]}
        for lane in ("left", "right"):
            g = [u for u in ann[i] if u["y"] >= advise.ARROW_Y and advise.lane_of(u["x"]) == lane and u["tid"] in later]
            if len(g) >= 3 and advise.best_clump(g)[0] >= 3:
                yield g, [later[u["tid"]] for u in g]


def run(path: Path, lead: float) -> dict:
    cards = json.loads((ROOT / "cards.json").read_text(encoding="utf-8"))["cards"]
    res = {}
    for name, sp in advise.SPELLS.items():
        R = advise.spell_radius_t(name)
        acc = {"events": 0, "units": 0, "old_hit": 0, "new_hit": 0, "nomotion_hit": 0, "old_all": 0, "new_all": 0,
               "moving_events": 0, "moving_old": 0, "moving_new": 0, "moving_units": 0}
        for rows in load_matches(path):
            for g, later in events(rows, lead):
                _, ox, oy = advise.best_clump(g)
                still = [{k: v for k, v in u.items() if k not in ("vx", "vy")} for u in g]
                lat = max(0.0, lead - advise.spell_travel_s(name, ox, oy))     # the replay looks `lead` s ahead: latency = lead - flight
                new = advise.plan_spell(name, g, cards, lat)
                nom = advise.plan_spell(name, still, cards, lat)
                if new is None or nom is None:
                    continue
                n = len(later)
                co, cn, cm = covered((ox, oy), later, R), covered((new["x"], new["y"]), later, R), covered((nom["x"], nom["y"]), later, R)
                acc["events"] += 1
                acc["units"] += n
                acc["old_hit"] += co
                acc["new_hit"] += cn
                acc["nomotion_hit"] += cm
                acc["old_all"] += co == n
                acc["new_all"] += cn == n
                if any(math.hypot(u.get("vx", 0), u.get("vy", 0)) > 10 for u in g):
                    acc["moving_events"] += 1
                    acc["moving_units"] += n
                    acc["moving_old"] += co
                    acc["moving_new"] += cn
        res[name] = acc
    return res


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--lead", type=float, default=0.7)
    ap.add_argument("--units", type=Path, default=ROOT / "state" / "units.jsonl")
    a = ap.parse_args()
    for name, r in run(a.units, a.lead).items():
        if not r["events"]:
            print(name, "no events")
            continue
        pct = lambda x, y: f"{100.0 * x / y:.1f}%" if y else "n/a"
        print(f"{name} (radius {advise.spell_radius_t(name)} tiles, lead {a.lead}s): {r['events']} clump events, {r['units']} unit-positions")
        print(f"  units covered: unaimed {pct(r['old_hit'], r['units'])} | centred cover, no motion {pct(r['nomotion_hit'], r['units'])} | aimed {pct(r['new_hit'], r['units'])}")
        print(f"  whole group covered: unaimed {pct(r['old_all'], r['events'])} | aimed {pct(r['new_all'], r['events'])}")
        print(f"  moving clumps only ({r['moving_events']} events): unaimed {pct(r['moving_old'], r['moving_units'])} | aimed {pct(r['moving_new'], r['moving_units'])}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
