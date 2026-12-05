"""Validate crsim/arena.py against logged matches: does the simulator predict the tower damage a recorded push really did?

    python tools/validate_arena.py [--horizon 6] [--step 3] [--md notes/arena_validation.md] [--limit 0]

Method (open-loop replay with simulated fights):
- For every archived match (state/matches/*/*/timeline.jsonl + units.jsonl) and every `--step` seconds, a window starts when an enemy unit is
  within 10 tiles of one of our live towers or a friendly unit within 10 tiles of an enemy tower.
- The Arena is built from the logged state at t0 (crsim/fromstate.build_arena: typed units, swarm rebuild, untyped fallbacks, towers_abs).
- During the window, every track that APPEARS later in the units log (a new deploy, a spawn) is injected at its first logged ground position
  and time, unless the sim already has a squad of the same card within 2 tiles (a re-identified track). Spells are NOT injected (the log does
  not record where ours landed, and enemy spells are invisible): windows with one of our spell plays are reported separately.
- Prediction = hit points each tower loses in the sim over the horizon; truth = the logged loss over the same horizon (towers_abs, phantom
  'destroyed' removed, median of 3, as tools/sim_round17.clean_series).
- Baselines: 'zero' (always 0) and 'rate' (recorder hp_loss_rate at t0 x horizon, capped at the tower's hp).
Reported per side (our towers / enemy towers): MAE, bias, Pearson r, and the same on the 'push' subset (logged or predicted loss >= 150).
"""
from __future__ import annotations

import argparse
import bisect
import json
import math
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from crsim import cards as C  # noqa: E402
from crsim import fromstate as FS  # noqa: E402

KEYS = {0: ("your_left", "your_right", "your_king"), 1: ("enemy_left", "enemy_right", "enemy_king")}
TK = {"left": 0, "right": 1, "king": 2}
SPELLS = {"Arrows", "Fireball", "Zap", "Rocket", "The Log", "Poison", "Lightning", "Earthquake", "Giant Snowball", "Barbarian Barrel", "Goblin Barrel"}


def read_jsonl(p: Path) -> list:
    out = []
    try:
        with p.open(encoding="utf-8") as f:
            for line in f:
                try:
                    out.append(json.loads(line))
                except ValueError:
                    pass
    except OSError:
        pass
    return out


def clean_series(rows: list, key: str) -> list:
    vals = []
    for r in rows:
        v = (r.get("towers_abs") or {}).get(key)
        raw = (r.get("towers_raw") or {}).get(key)
        if (r.get("towers_src") or {}).get(key) == "destroyed" and raw and isinstance(raw[0], (int, float)) and raw[0] > 0:
            v = raw[0]
        if (r.get("towers_src") or {}).get(key) == "destroyed" and v is None:
            v = 0
        if v is None:
            continue
        vals.append((r["t"], float(v)))
    out = []
    for i in range(len(vals)):
        w = sorted(x[1] for x in vals[max(0, i - 1): i + 2])
        out.append((vals[i][0], w[len(w) // 2]))
    return out


def value_at(series: list, t: float):
    if not series:
        return None
    ts = [x[0] for x in series]
    i = bisect.bisect_right(ts, t) - 1
    return series[max(0, i)][1]


def loss_between(series: list, t0: float, t1: float) -> float:
    a, b = value_at(series, t0), value_at(series, t1)
    if a is None or b is None:
        return 0.0
    return max(0.0, a - b)


def matches(root: Path):
    for d in sorted(root.glob("matches/*/*")):
        if not (d / "timeline.jsonl").exists() or not (d / "units.jsonl").exists():
            continue
        rows = [r for r in read_jsonl(d / "timeline.jsonl") if "t" in r]
        units = read_jsonl(d / "units.jsonl")
        if len(rows) < 40 or len(units) < 40:
            continue
        yield d.name, rows, units, read_jsonl(d / "events.jsonl")


def near_tower(units: list, team_units: str, towers: dict, side_keys) -> bool:
    for u in units:
        if u.get("team") != team_units or u.get("stale"):
            continue
        try:
            x, y = FS.ground_tile(u)
        except Exception:       # noqa: BLE001
            continue
        for k, (tx, ty) in towers.items():
            if math.hypot(x - tx, y - ty) <= 10.0:
                return True
    return False


def composition(units: list, opp_seen) -> list:
    """Resolved names ('?air' / '?ground' when untyped) of the enemy troops on our half in one units row (2026-12-03)."""
    out = []
    deck = sorted(opp_seen)
    for u in units:
        if u.get("team") != "enemy" or not FS._valid(u):
            continue
        try:
            x, y = FS.ground_tile(u)
        except Exception:       # noqa: BLE001
            continue
        if y < 16.5:
            continue
        name, _ = FS.resolve_type(u, deck, 4)
        if name is None:
            name = "?air" if (u.get("coarse") or {}).get("air_ground") == "air" else "?ground"
        out.append(name)
    return sorted(out)


def run_window(rows, units_rows, ut, t0, horizon, dt, opp_seen, mult=None, soft=None):
    i = bisect.bisect_right(ut, t0) - 1
    if i < 0:
        return None
    r = rows[bisect.bisect_right([x["t"] for x in rows], t0) - 1]
    urow = units_rows[i]
    st = {"t": t0, "elixir": r.get("elixir") or 5, "towers": r.get("towers"), "towers_abs": r.get("towers_abs"), "towers_src": r.get("towers_src"),
          "towers_raw": r.get("towers_raw"), "towers_max": r.get("towers_max"), "opponent": {"seen": sorted(opp_seen)},
          "enemy_units": [u for u in urow["units"] if u.get("team") == "enemy"],
          "friendly_units": [u for u in urow["units"] if u.get("team") == "friendly"]}
    a = FS.build_arena(st)
    if mult is not None:
        a.troop_tower_mult = list(mult)
    if soft is not None:
        a.troop_tower_soft = list(soft)
    seen = {(u.get("team"), u.get("track_id")) for u in urow["units"]}
    j = i + 1
    t_end = t0 + horizon
    deck = sorted(opp_seen)
    while a.t < t_end - 1e-9 and not a.over:
        while j < len(units_rows) and units_rows[j]["t"] <= a.t + 1e-9:
            for u in units_rows[j]["units"]:
                k = (u.get("team"), u.get("track_id"))
                if k in seen or u.get("stale") or not isinstance(u.get("x"), (int, float)):
                    continue
                seen.add(k)
                team = 1 if u.get("team") == "enemy" else 0
                name, _ = FS.resolve_type(u, deck if team == 1 else list(C.our_levels()), 4)
                x, y = FS.ground_tile(u)
                if name and any(e.card == name and e.team == team and math.hypot(e.x - x, e.y - y) < 2.0 for e in a.units(team)):
                    continue
                if name:
                    cs = C.card_spec(name, a.level_of(team, name))
                    if cs is None or cs.kind == "spell":
                        continue
                    for spec, n in cs.units:
                        a.add_unit(team, spec, x, y, n, deploy=max(0.0, spec.deploy_s - float(u.get("age_s") or 0.0)))
                else:
                    a.add_unit(team, C.generic_unit(u.get("coarse") if isinstance(u.get("coarse"), dict) else None), x, y, 1, deploy=0.0)
            j += 1
        a.step(dt)
    out = {}
    for team in (0, 1):
        for k in ("left", "right", "king"):
            e0 = st_tower(st, team, k)
            out[(team, k)] = (e0, a.tower_hp(team, k))
    return out, r


def st_tower(st, team, k):
    hp, _ = FS._tower_hp(st, "your" if team == 0 else "enemy", k)
    return hp


def pearson(xs, ys):
    if len(xs) < 3:
        return float("nan")
    mx, my = statistics.fmean(xs), statistics.fmean(ys)
    sx = math.sqrt(sum((x - mx) ** 2 for x in xs))
    sy = math.sqrt(sum((y - my) ** 2 for y in ys))
    if sx == 0 or sy == 0:
        return float("nan")
    return sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / (sx * sy)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--horizon", type=float, default=6.0)
    ap.add_argument("--step", type=float, default=3.0)
    ap.add_argument("--dt", type=float, default=0.1)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--md", type=Path, default=None)
    ap.add_argument("--out", type=Path, default=ROOT / "state" / "arena_validation.jsonl")
    ap.add_argument("--soft", default="", help="free_hp,tail: Arena.troop_tower_soft for both sides (overrides --cal's)")
    ap.add_argument("--cal", action="store_true", help="the planner's calibrated model (planner.TOWER_CAL on troop damage to crown towers)")
    a = ap.parse_args()
    mult = soft = None
    if a.cal:
        import planner
        soft = getattr(planner, "TOWER_SOFT", None)
        mult = None if soft else planner.TOWER_CAL
    if a.soft:
        f, tl = (float(x) for x in a.soft.split(","))
        soft = ((f, tl), (f, tl))
    from crsim.arena import TOWER_POS
    recs = []
    t_start = time.time()
    nm = 0
    for name, rows, urows, events in matches(ROOT / "state"):
        nm += 1
        if a.limit and nm > a.limit:
            break
        urows = [u for u in urows if "t" in u and "units" in u]
        print(f"[{nm}] {name} rows {len(rows)} windows so far {len(recs)} {time.time() - t_start:.0f}s", file=sys.stderr, flush=True)
        ut = [u["t"] for u in urows]
        series = {(team, k): clean_series(rows, KEYS[team][TK[k]]) for team in (0, 1) for k in ("left", "right", "king")}
        spells_t = [e["t"] for e in events if e.get("type") == "card_played" and e.get("card") in SPELLS]
        opp_seen = set()
        tmax = rows[-1]["t"]
        t0 = 5.0
        while t0 + a.horizon <= tmax:
            i = bisect.bisect_right(ut, t0) - 1
            if i >= 0:
                for u in urows[i]["units"]:
                    if u.get("team") == "enemy" and u.get("type"):
                        opp_seen.add(u["type"])
                us = urows[i]["units"]
                rr = rows[max(0, bisect.bisect_right([x["t"] for x in rows], t0) - 1)]
                if not rr.get("towers_abs") or not rr.get("towers_src"):
                    t0 += a.step
                    continue
                trig0 = near_tower(us, "enemy", TOWER_POS[0], None)
                trig1 = near_tower(us, "friendly", TOWER_POS[1], None)
                if trig0 or trig1:
                    res = run_window(rows, urows, ut, t0, a.horizon, a.dt, opp_seen, mult, soft)
                    comp = composition(us, opp_seen)
                    if res is not None:
                        pred, r = res
                        spell = any(t0 - 1.0 <= t <= t0 + a.horizon for t in spells_t)
                        for team in (0, 1):
                            if (team == 0 and not trig0) or (team == 1 and not trig1):
                                continue
                            p = l = rb = 0.0
                            for k in ("left", "right", "king"):
                                h0, h1 = pred[(team, k)]
                                if h0 is None:
                                    continue
                                p += max(0.0, h0 - h1)
                                l += loss_between(series[(team, k)], t0, t0 + a.horizon)
                                rate = (r.get("hp_loss_rate") or {}).get(KEYS[team][TK[k]]) or 0.0
                                rb += min(h0, float(rate) * a.horizon)
                            recs.append({"match": name, "t0": t0, "team": team, "pred": p, "logged": l, "rate": rb, "spell": spell,
                                         "comp": comp if team == 0 else None})
            t0 += a.step
    el = time.time() - t_start

    def stats(rs, key):
        if not rs:
            return "n=0"
        err = [r[key] - r["logged"] for r in rs]
        mae = statistics.fmean(abs(e) for e in err)
        bias = statistics.fmean(err)
        rr = pearson([r[key] for r in rs], [r["logged"] for r in rs])
        return f"n={len(rs)} MAE {mae:.0f} hp, bias {bias:+.0f}, r {rr:.2f}"

    lines = [f"# Arena validation against logged pushes ({time.strftime('%Y-%m-%d %H:%M')})", "",
             f"{nm} matches, {len(recs)} windows, horizon {a.horizon} s, start every {a.step} s, dt {a.dt}; run time {el:.0f} s.", "",
             "| side | subset | sim | baseline zero | baseline hp_loss_rate x horizon |", "|---|---|---|---|---|"]
    for team, side in ((0, "our towers (enemy pushes)"), (1, "enemy towers (our pushes)")):
        rs = [r for r in recs if r["team"] == team]
        clean = [r for r in rs if not r["spell"]]
        push = [r for r in clean if r["logged"] >= 150 or r["pred"] >= 150]
        for sub, xs in (("all windows", rs), ("no spell of ours in window", clean), ("push (>=150 logged or predicted), no spell", push)):
            z = [{**r, "zero": 0.0} for r in xs]
            lines.append(f"| {side} | {sub} | {stats(xs, 'pred')} | {stats(z, 'zero')} | {stats(xs, 'rate')} |")
    big = sorted([r for r in recs if not r["spell"]], key=lambda r: -abs(r["pred"] - r["logged"]))[:12]
    lines += ["", "Largest errors (no spell of ours in the window):", "", "| match | t0 | side | sim | logged |", "|---|---|---|---|---|"]
    for r in big:
        lines.append(f"| {r['match']} | {r['t0']:.0f} | {'ours' if r['team'] == 0 else 'enemy'} | {r['pred']:.0f} | {r['logged']:.0f} |")
    # calibration buckets
    lines += ["", "Calibration (no spell): logged loss by predicted-loss bucket", "", "| predicted | n | mean logged | mean predicted |", "|---|---|---|---|"]
    for lo, hi in ((0, 1), (1, 150), (150, 400), (400, 800), (800, 1e9)):
        b = [r for r in recs if not r["spell"] and lo <= r["pred"] < hi]
        if b:
            lines.append(f"| {lo:.0f}-{hi if hi < 1e8 else 'inf'} | {len(b)} | {statistics.fmean(r['logged'] for r in b):.0f} | "
                         f"{statistics.fmean(r['pred'] for r in b):.0f} |")
    # 2026-12-03: by what was on our half at the window start (one enemy card type only): where the model is blind
    lines += ["", "Our towers, exactly one enemy troop type on our half at the window start (no spell of ours): logged vs predicted hp lost", "",
              "| enemy on our half | n | mean logged | mean predicted | predicted 0 while logged >= 100 |", "|---|---|---|---|---|"]
    by: dict = {}
    for r in recs:
        if r["team"] != 0 or r["spell"] or not r.get("comp") or len(set(r["comp"])) != 1:
            continue
        by.setdefault(r["comp"][0], []).append(r)
    for k, b in sorted(by.items(), key=lambda kv: -len(kv[1])):
        if len(b) >= 6:
            lines.append(f"| {k} | {len(b)} | {statistics.fmean(r['logged'] for r in b):.0f} | {statistics.fmean(r['pred'] for r in b):.0f} | "
                         f"{sum(1 for r in b if r['pred'] < 1 and r['logged'] >= 100)} |")
    txt = "\n".join(lines)
    print(txt)
    if a.md:
        a.md.write_text(txt + "\n", encoding="utf-8")
    out = a.out
    with out.open("w", encoding="utf-8") as f:
        for r in recs:
            f.write(json.dumps(r) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
