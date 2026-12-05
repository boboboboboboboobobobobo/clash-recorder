"""Round 19: replay every logged arrival of an enemy building-targeting win condition with a building injected into our hand.

    python tools/building_replay.py [--advise advise.py] [--engine advise|planner] [--building "Goblin Cage"] [--list]
    CR_ROOT=<repo copy> python tools/building_replay.py ...         # import advise / planner / crsim from another copy (the round-18 code)

For every recorded match (tools/sim_round7.all_matches) and every enemy Giant / Golem / Hog Rider / Royal Giant / Balloon / Ram Rider / Battle Ram /
Goblin Giant / Electro Giant / Elixir Golem / Lava Hound track typed with p >= 0.5 at y 250-420 (one per 12 s): our hand is set to
[building, Knight, Archers, Arrows] (queue Musketeer, Mini P.E.K.K.A, Skeletons, Giant), our elixir starts at max(6, logged) and regenerates, the
engine is ticked like sim_round7 (1 s batch cooldown, 2 s slot lockout) from 1 s before the sighting to 12 s after. Counted: was the building played
in that window. The enemy is replayed from the log and never reacts (same approximation as tools/sim_round7.py): this measures the DECISION
(does the engine use the building), not whether it would have held."""
from __future__ import annotations

import argparse
import bisect
import collections
import json
import os
import pathlib
import sys

ROOT = os.environ.get("CR_ROOT") or str(pathlib.Path(__file__).resolve().parent.parent)
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))
import sim  # noqa: E402
import sim_compare as sc  # noqa: E402
import sim_round7 as s7  # noqa: E402

WCB = {"Giant", "Golem", "Hog Rider", "Royal Giant", "Balloon", "Ram Rider", "Battle Ram", "Goblin Giant", "Electro Giant", "Elixir Golem", "Lava Hound"}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--advise", default=os.path.join(ROOT, "advise.py"))
    ap.add_argument("--engine", default="advise", choices=["advise", "planner"])
    ap.add_argument("--building", default="Goblin Cage")
    ap.add_argument("--state", default=os.path.join(ROOT, "state"))
    ap.add_argument("--list", action="store_true")
    a = ap.parse_args()
    adv = sc.load_advise(pathlib.Path(a.advise), "advise_replay")
    planner = None
    if a.engine == "planner":
        import planner  # noqa: F811
    kb = json.loads(open(os.path.join(ROOT, "cards.json"), encoding="utf-8").read())
    res = collections.Counter()
    out = []
    for name, m in s7.all_matches(pathlib.Path(a.state)):
        seen = {}
        for t in sorted(m["units"]):
            for u in m["units"][t]:
                if (u.get("team") == "enemy" and u.get("type") in WCB and not u.get("stale") and 250 <= u.get("y", 0) <= 420
                        and (u.get("type_p") or 0) >= 0.5 and not any(abs(t - s) < 12 for s in seen.values())):
                    seen[(u["type"], u.get("track_id"))] = t
        if not seen:
            continue
        rows = m["rows"]
        rt = [r["t"] for r in rows]
        snaps = sc.model_snapshots(m, kb)
        st_t = [x[0] for x in snaps]
        for (typ, tid), t0 in seen.items():
            cyc = sim.Cycle([a.building, "Knight", "Archers", "Arrows"], ["Musketeer", "Mini P.E.K.K.A", "Skeletons", "Giant"])
            memory, plays, last_b, slot_t = {}, [], -9.0, {}
            i0 = bisect.bisect_left(rt, t0 - 1.0)
            if i0 >= len(rows):
                continue
            el, prev = max(6.0, float(rows[i0]["elixir"])), rows[i0]["t"]
            for r in rows[i0:]:
                t = r["t"]
                if t > t0 + 12:
                    break
                el = min(10.0, el + (t - prev) * sim.regen_rate(t))
                prev = t
                if t - last_b < 1.0:
                    continue
                st = s7.make_state(m, r, t, el, cyc, snaps, st_t, kb, memory)
                o = planner.plan(st, kb, 1.0, memory) if planner else adv.advise(st, kb, 1.0, memory)
                if o["action"] != "play":
                    continue
                last_b = t
                gu = [u for u in st["enemy_units"] if u.get("track_id") == tid]
                for p in o["plan"]:
                    if slot_t.get(p["slot"], -9) + 2 > t:
                        continue
                    card = cyc.hand[p["slot"]]
                    cost = s7.cost_of(card, kb)
                    if cost > el + 1e-9:
                        continue
                    el -= cost
                    slot_t[p["slot"]] = t
                    cyc.play(p["slot"])
                    plays.append((round(t - t0, 1), card, round(gu[0]["y"]) if gu else None, p.get("to_ref"), (p.get("why") or "")[:110]))
            hit = [p for p in plays if p[1] == a.building]
            res["building" if hit else "no_building"] += 1
            out.append((name, typ, round(t0, 1), hit[:1] if hit else plays[:4]))
    if a.list:
        for o in out:
            print(o)
    print(f"{a.engine} {a.building}: building played in {res['building']} of {res['building'] + res['no_building']} arrivals")
    return 0


if __name__ == "__main__":
    sys.exit(main())
