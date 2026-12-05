"""Round 5 before/after comparison: extends tools/sim_compare.py with elixir by lane, time under 4 elixir, Giant timing and spells on nothing.

    python tools/sim_round5.py --before advise_round4_baseline.py [--matches loss,unknown,win] [--md notes/sim_round5.md]

Same APPROXIMATION as tools/sim_compare.py (read its docstring): our elixir and hand are simulated, the enemy / towers / our friendly units are
replayed from the log and never react to the plays under test, the AFTER version gets the round-4 OpponentModel snapshots, the BEFORE version the
recorder's old estimate. The recorded enemy tower HP is frozen/wrong (notes/mistakes_round5.md mistake 3), so tower-finish rules mostly cannot fire
here; the recorded `towers` of our side feed the round-5 crown counter. Nothing says a play would have WON a fight. Not a live test.
"""
from __future__ import annotations

import argparse
import bisect
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))
import json  # noqa: E402
import sim  # noqa: E402
import sim_compare as sc  # noqa: E402
from clash_recorder import tiles  # noqa: E402


def run(adv, m: dict, kb: dict, snaps: list | None) -> dict:
    rows, units, deploys = m["rows"], m["units"], m["deploys"]
    snap_t = [x[0] for x in snaps] if snaps else []
    cyc = sim.Cycle(*(lambda d: (d[:4], d[4:8]))(sim.deck_from_events(m["events"])))
    elixir = float(rows[0]["elixir"])
    memory: dict = {}
    last_batch, slot_t = -1e9, {}
    plays, prev_t, low_s, cap_s = [], rows[0]["t"], 0.0, 0.0
    lane_cost: Counter = Counter()
    ut = sorted(units)
    for r in rows:
        t = r["t"]
        dt = max(0.0, t - prev_t)
        prev_t = t
        if elixir < 4.0:
            low_s += dt
        if elixir >= sim.LEAK_AT:
            cap_s += dt
        elixir = min(sim.MAX_ELIXIR, elixir + dt * sim.regen_rate(t))
        if t - last_batch < sim.COOLDOWN_S:
            continue
        us = units.get(round(t, 1), [])
        state = {"status": "ok", "in_match": True, "t": t, "elixir": elixir, "window": sim.WIN,
                 "hand": [{"slot": i, "state": "card", "card": c} for i, c in enumerate(cyc.hand)],
                 "towers": r.get("towers") or {}, "enemy_units": [u for u in us if u["team"] == "enemy"],
                 "friendly_units": [u for u in us if u["team"] == "friendly"], "opponent": sc.opponent_snapshots(deploys, t, {})}
        if snaps:
            i = bisect.bisect_right(snap_t, t) - 1
            if i >= 0:
                state["opponent"] = dict(snaps[i][1])
        out = adv.advise(state, kb, 1.0, memory)
        if out["action"] != "play":
            continue
        fresh = [p for p in out["plan"] if slot_t.get(p["slot"], -1e9) + sim.SLOT_LOCK_S <= t]
        if not fresh:
            continue
        last_batch = t
        for p in fresh:
            cost = kb["cards"][p["card"]]["cost"]
            if cost > elixir + 1e-9:
                continue
            empty = None
            tower_cast = p["card"] in sc.RADIUS_T and any(k in p["why"] for k in ("OVERRIDE", "tiebreak", "tower is at"))
            if p["card"] in sc.RADIUS_T and not tower_cast:   # a cast AT an enemy tower is a tower chip, not a spell at nobody
                k = min(ut, key=lambda x: abs(x - (t + 0.8))) if ut else None
                near = [u for u in units.get(k, []) if u["team"] == "enemy" and not u.get("stale")
                        and ((u["x"] - p["to_ref"][0]) / tiles.TILE_W) ** 2 + ((u["y"] - p["to_ref"][1]) / tiles.ROW_PITCH) ** 2
                        <= sc.RADIUS_T[p["card"]] ** 2]
                empty = not near
            lane = p.get("lane")
            plays.append({"t": t, "card": cyc.play(p["slot"]), "elixir_before": elixir, "cost": cost, "lane": lane, "empty_spell": empty, "tower_cast": tower_cast})
            lane_cost[lane] += cost
            elixir -= cost
            slot_t[p["slot"]] = t
    dur = rows[-1]["t"] - rows[0]["t"]
    giants = [p for p in plays if p["card"] == "Giant"]
    spells = [p for p in plays if p["empty_spell"] is not None]
    slots_used = len({p["card"] for p in plays})
    tot = sum(lane_cost.values()) or 1
    main_lane = max(lane_cost.values()) / tot if lane_cost else 0.0
    return {"dur": dur, "n": len(plays), "spent": sum(p["cost"] for p in plays), "low_s": low_s, "cap_s": cap_s, "lane": dict(lane_cost),
            "main_lane": main_lane, "giants": [(round(p["t"]), round(p["elixir_before"], 1), p["lane"]) for p in giants],
            "spells": len(spells), "spells_empty": sum(1 for p in spells if p["empty_spell"]), "tower_casts": sum(1 for p in plays if p["tower_cast"]), "cards": slots_used}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--before", type=Path, required=True)
    ap.add_argument("--state", type=Path, default=ROOT / "state")
    ap.add_argument("--matches", default="loss,unknown,win")
    ap.add_argument("--md", type=Path, default=None)
    a = ap.parse_args()
    kb = json.loads((ROOT / "cards.json").read_text(encoding="utf-8"))
    old, new = sc.load_advise(a.before, "advise_before"), sc.load_advise(ROOT / "advise.py", "advise_after")
    lines = ["| match | version | plays | elixir spent | L/R elixir | share in one lane | s under 4 elixir (% of match) | Giants (t s, elixir, lane) | spells (on nothing) | distinct cards |",
             "|---|---|---|---|---|---|---|---|---|---|"]
    tot = {"before": Counter(), "after": Counter()}
    for name, m in sc.pick_matches(a.state, a.matches.split(",")):
        if len(m["rows"]) < 20:
            continue
        snaps = sc.model_snapshots(m, kb)
        for tag, adv in (("before", old), ("after", new)):
            r = run(adv, m, kb, snaps if tag == "after" else None)
            lr = f"{r['lane'].get('left', 0)}/{r['lane'].get('right', 0)}"
            gs = ", ".join(f"{t}s e{e} {ln[:1] if ln else '?'}" for t, e, ln in r["giants"]) or "-"
            lines.append(f"| {name} | {tag} | {r['n']} | {r['spent']} | {lr} | {r['main_lane']:.0%} | {r['low_s']:.0f} ({r['low_s'] / max(r['dur'], 1):.0%}) | "
                         f"{gs} | {r['spells']} ({r['spells_empty']}) | {r['cards']} |")
            t = tot[tag]
            t.update(n=r["n"], dur=r["dur"], spent=r["spent"], low=r["low_s"], giants=len(r["giants"]), giants_low=sum(1 for _, e, _ in r["giants"] if e < 7.5),
                     spells=r["spells"], empty=r["spells_empty"], tcasts=r["tower_casts"], matches=1)
            t["main_lane_sum"] += r["main_lane"]
    lines += ["", "Totals:", "", "| version | matches | plays | elixir spent | mean share in one lane | s under 4 elixir (%) | Giants (under 7.5 elixir) | spells (on nothing) | spells cast at an enemy tower |",
              "|---|---|---|---|---|---|---|---|---|"]
    for k in ("before", "after"):
        t = tot[k]
        lines.append(f"| {k} | {t['matches']} | {t['n']} | {t['spent']} | {t['main_lane_sum'] / max(t['matches'], 1):.0%} | {t['low']:.0f} ({t['low'] / max(t['dur'], 1):.0%}) | "
                     f"{t['giants']} ({t['giants_low']}) | {t['spells']} ({t['empty']}) | {t['tcasts']} |")
    text = "\n".join(lines) + "\n"
    print(text)
    if a.md:
        a.md.write_text(text, encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
