"""Before/after comparison of two advise.py versions on the recorded matches (extends the spending simulator tools/sim.py).

    python tools/sim_compare.py --before path/to/old_advise.py [--matches loss,win,unknown] [--md notes/sim_compare.md]

APPROXIMATION, read before trusting any number (same limits as tools/sim.py, plus):
  * our elixir and hand are simulated (sim.Cycle, regeneration 2.8 s / 1.4 s from 120 s, cap 10); the enemy, the towers and our
    friendly units are replayed from the log exactly as recorded and never react to the plays being tested;
  * the opponent state of the BEFORE version is rebuilt the way the round-3 recorder built it: mid spends assumed_cost per recorded deploy,
    hi spends 2, both regenerate; this includes its over-counting, which is the point. The AFTER version (`--opp-after model`, the default)
    gets what the round-4 clash_recorder/opponent.py OpponentModel computes when the logged enemy units are replayed through it, so the
    table compares the whole system (advisor + estimator); `--opp-after recorded` gives both the recorded estimate (advisor change only);
  * a spell is "on empty ground" when no recorded enemy unit is inside its radius 0.8 s after the cast (the units were never hit by
    the simulated spell, so this counts only plays at nobody);
  * nothing says whether a play would have WON a fight. Nothing here was verified in a live match.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))
import sim  # noqa: E402
from clash_recorder import tiles  # noqa: E402
from clash_recorder.summary import read_jsonl  # noqa: E402

RADIUS_T = {"Arrows": 4.0, "Fireball": 2.5}


def load_advise(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)          # the old copy sits outside the repo; it inserts ROOT of ITS folder into sys.path, so pass a copy in tools/ or ROOT
    return mod


def model_snapshots(m: dict, kb: dict) -> list[tuple[float, dict]]:
    """The round-4 OpponentModel run over the match's logged enemy units: [(t, snapshot)], one per logged unit row."""
    from clash_recorder import opponent as new_opp
    off = max(0.0, float(m["rows"][0]["elixir"]) - 5.0) * 2.8
    model = new_opp.OpponentModel(kb, clock_offset_s=off)
    out = []
    for t in sorted(m["units"]):
        model.update(t, [u for u in m["units"][t] if u.get("team") == "enemy"])
        out.append((t, model.snapshot()))
    return out


def category(why: str) -> str:
    w = why.lower()
    if w.startswith("before the giant"):
        return "bait"
    if w.startswith("counter-attack rule"):
        return "counter rule"
    if "at the cap" in w:
        return "cap"
    if "bridge spam" in w:
        return "bridge spam"
    if "support only after the tank" in w or "support follows" in w:
        return "support behind tank"
    if "tower is at" in w and ("finish" in w or "follow-up" in w or "chip" in w):
        return "tower spell"
    if "clumped on their side" in w:
        return "offence fireball"
    if "surviving unit" in w:
        return "survivor"
    if "giant" in w and ("elixir near cap" in w or "opponent elixir is low" in w or "surviving unit" in w):
        return "giant push"
    if "pressure" in w or "they just spent" in w or "building a push" in w:
        return "pressure"
    if "drained" in w:
        return "drained push"
    return "defence"


def opponent_snapshots(deploys: list[dict], t: float, state: dict) -> dict:
    """The recorder's own flawed estimate (opponent.py): hi spends 2 per deploy, mid spends assumed_cost, 2.8 s then 1.4 s per elixir."""
    hi = mid = 5.0
    last = 0.0
    for d in deploys:
        if d["t"] > t:
            break
        for step_t in (d["t"],):
            gain = (step_t - last) * sim.regen_rate(step_t)
            hi, mid = min(10.0, hi + gain), min(10.0, mid + gain)
            last = step_t
        hi, mid = max(0.0, hi - 2), max(0.0, mid - (d.get("assumed_cost") or 4))
    gain = (t - last) * sim.regen_rate(t)
    hi, mid = min(10.0, hi + gain), min(10.0, mid + gain)
    seen = [d for d in deploys if d["t"] <= t]
    opp = {"elixir_high": hi, "elixir_est": mid, "deploys_seen": len(seen)}
    if seen:
        d = seen[-1]
        opp.update(last_deploy_t=d["t"], last_deploy_x=d.get("x"), last_deploy_cost=d.get("assumed_cost"))
    return opp


def run(adv, m: dict, kb: dict, snaps: list | None = None) -> dict:
    """snaps: precomputed model_snapshots (the AFTER version); None = the recorded round-3 estimate (the BEFORE version)."""
    rows, units, deploys = m["rows"], m["units"], m["deploys"]
    snap_t = [x[0] for x in snaps] if snaps else []
    cyc = sim.Cycle(*(lambda d: (d[:4], d[4:8]))(sim.deck_from_events(m["events"])))
    elixir = float(rows[0]["elixir"])
    memory: dict = {}
    last_batch, slot_t = -1e9, {}
    plays, prev_t, cap_s = [], rows[0]["t"], 0.0
    ut = sorted(units)
    for r in rows:
        t = r["t"]
        dt = max(0.0, t - prev_t)
        prev_t = t
        if elixir >= sim.LEAK_AT:
            cap_s += dt
        elixir = min(sim.MAX_ELIXIR, elixir + dt * sim.regen_rate(t))
        if t - last_batch < sim.COOLDOWN_S:
            continue
        us = units.get(round(t, 1), [])
        state = {"status": "ok", "in_match": True, "t": t, "elixir": elixir, "window": sim.WIN,
                 "hand": [{"slot": i, "state": "card", "card": c} for i, c in enumerate(cyc.hand)],
                 "towers": r.get("towers") or {}, "enemy_units": [u for u in us if u["team"] == "enemy"],
                 "friendly_units": [u for u in us if u["team"] == "friendly"], "opponent": opponent_snapshots(deploys, t, {})}
        if snaps:
            import bisect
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
            if p["card"] in RADIUS_T:
                k = min(ut, key=lambda x: abs(x - (t + 0.8))) if ut else None
                near = [u for u in units.get(k, []) if u["team"] == "enemy" and not u.get("stale")
                        and ((u["x"] - p["to_ref"][0]) / tiles.TILE_W) ** 2 + ((u["y"] - p["to_ref"][1]) / tiles.ROW_PITCH) ** 2
                        <= RADIUS_T[p["card"]] ** 2]
                empty = not near
            plays.append({"t": t, "card": cyc.play(p["slot"]), "elixir_before": elixir, "cost": cost, "cat": category(p["why"]),
                          "empty_spell": empty})
            elixir -= cost
            slot_t[p["slot"]] = t
    dur = rows[-1]["t"] - rows[0]["t"]
    giants = [p for p in plays if p["card"] == "Giant"]
    spells = [p for p in plays if p["empty_spell"] is not None]
    return {"dur": dur, "plays": plays, "n": len(plays), "spent": sum(p["cost"] for p in plays), "cap_s": cap_s,
            "mean_e": sum(p["elixir_before"] for p in plays) / len(plays) if plays else 0.0,
            "giants": len(giants), "giants_low": sum(1 for p in giants if p["elixir_before"] < 6.5),
            "spells": len(spells), "spells_empty": sum(1 for p in spells if p["empty_spell"]),
            "cats": Counter(p["cat"] for p in plays), "cat_cost": Counter({c: sum(p["cost"] for p in plays if p["cat"] == c)
                                                                           for c in {p["cat"] for p in plays}})}


def pick_matches(state_dir: Path, piles: list[str]) -> list[tuple[str, dict]]:
    out, seen = [], set()
    for pile in piles:
        for d in sorted((state_dir / "matches" / pile).glob("*")):
            s = json.loads((d / "summary.json").read_text(encoding="utf-8"))
            ex = s.get("executor") or {}
            if not ex.get("plays") or ex["plays"] == ex.get("dry_run_batches"):
                continue                                   # only matches the bot played
            key = round(s["wall_start"])
            if key in seen:
                continue                                   # a second recorder wrote the same match under another run id
            seen.add(key)
            ev = read_jsonl(d / "events.jsonl")
            tl = read_jsonl(d / "timeline.jsonl")
            un = read_jsonl(d / "units.jsonl")
            out.append((s["name"] + " " + pile, {
                "events": ev, "rows": [r for r in tl if r.get("elixir") is not None],
                "units": {round(r["t"], 1): r["units"] for r in un},
                "deploys": sorted((e for e in ev if e["type"] == "enemy_deploy"), key=lambda e: e["t"])}))
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--before", type=Path, required=True)
    ap.add_argument("--state", type=Path, default=ROOT / "state")
    ap.add_argument("--matches", default="loss,unknown,win")
    ap.add_argument("--md", type=Path, default=None)
    ap.add_argument("--opp-after", choices=["model", "recorded"], default="model")
    a = ap.parse_args()
    kb = json.loads((ROOT / "cards.json").read_text(encoding="utf-8"))
    old, new = load_advise(a.before, "advise_before"), load_advise(ROOT / "advise.py", "advise_after")
    lines = ["| match | version | plays | /min | mean elixir at play | s at 10 | Giants (<6.5 elixir) | spells (on nothing) | defence plays | pushes+support+bridge+tower spell+offence Fireball |",
             "|---|---|---|---|---|---|---|---|---|---|"]
    tot = {"old": Counter(), "new": Counter()}
    for name, m in pick_matches(a.state, a.matches.split(",")):
        if len(m["rows"]) < 20:
            continue
        snaps = model_snapshots(m, kb) if a.opp_after == "model" else None
        for tag, adv in (("before", old), ("after", new)):
            r = run(adv, m, kb, snaps if tag == "after" else None)
            c = r["cats"]
            off = sum(c[k] for k in ("giant push", "survivor", "support behind tank", "bridge spam", "tower spell", "offence fireball", "drained push",
                                     "counter rule", "bait"))
            lines.append(f"| {name} | {tag} | {r['n']} | {r['n'] / max(r['dur'], 1) * 60:.1f} | {r['mean_e']:.1f} | {r['cap_s']:.0f} | "
                         f"{r['giants']} ({r['giants_low']}) | {r['spells']} ({r['spells_empty']}) | {c['defence']} | {off} |")
            t = tot["old" if tag == "before" else "new"]
            t.update(n=r["n"], dur=r["dur"], spent=r["spent"], giants=r["giants"], giants_low=r["giants_low"], spells=r["spells"],
                     spells_empty=r["spells_empty"], defence=c["defence"], off=off, def_cost=r["cat_cost"]["defence"])
    lines += ["", "Totals over the matches above:", "", "| version | plays | elixir spent | on defence | Giants (<6.5 elixir) | spells (on nothing) | offence plays |",
              "|---|---|---|---|---|---|---|"]
    for k, lab in (("old", "before"), ("new", "after")):
        t = tot[k]
        lines.append(f"| {lab} | {t['n']} | {t['spent']} | {t['def_cost']} ({t['def_cost'] / max(t['spent'], 1):.0%}) | {t['giants']} ({t['giants_low']}) | "
                     f"{t['spells']} ({t['spells_empty']}) | {t['off']} |")
    text = "\n".join(lines) + "\n"
    print(text)
    if a.md:
        a.md.write_text(text, encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
