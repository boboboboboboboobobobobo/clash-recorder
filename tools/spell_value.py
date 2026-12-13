"""Value of every spell the bot cast (Arrows, Fireball, Zap, Rocket, Log ...), measured from the archived matches. Saved data only.

    python tools/spell_value.py            # writes data/strategy/spell_value.json (and prints a summary)

For each spell play of the executor log (state/exec_log.jsonl, aligned to the recorder clock the way tools/brain_data.py does it) it measures,
from state/matches/*/*/{timeline,units,events}.jsonl:
  * units in the radius at the landing moment, which of them VANISHED within 1 s (kill; matched by track_id, else by position + type), and a control
    group (units one to two radii away) that gives the false-vanish rate of the tracker
  * elixir value removed (card cost / units per card, per vanished unit; untyped units counted 1.0 like the advisor) against the spell cost
  * tower damage when the aim covers an enemy princess tower (hit points lost in the next 2.5 s against the baseline of the same tower)
  * the next 15 s: tower hit points dealt and taken, against the baseline of the quiet moments of the same matches
Helpers are pure functions (tests/test_spell_value.py); the archive reading is in measure_match().
"""
from __future__ import annotations

import bisect
import json
import math
import re
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

from clash_recorder import tiles as _tiles  # noqa: E402

SPELL_CARDS = {"Arrows", "Fireball", "Zap", "Rocket", "The Log", "Log", "Poison", "Lightning", "Giant Snowball", "Freeze", "Barbarian Barrel",
               "Tornado", "Earthquake", "Rage", "Royal Delivery"}
# radius in tiles, default flight seconds from the release to the hit, damage to a crown tower (data/cards_knowledge/spells_buildings.json)
SPELL_INFO = {"Arrows": (3.5, 1.3, 75.0), "Fireball": (2.5, 1.5, 159.0), "Zap": (2.5, 0.4, 48.0), "Rocket": (2.0, 3.0, 342.0),
              "The Log": (1.95, 1.2, 35.0), "Log": (1.95, 1.2, 35.0), "Poison": (3.5, 1.5, 168.0), "Lightning": (3.5, 1.5, 265.0),
              "Giant Snowball": (2.5, 1.0, 45.0)}
TOWER_XY = {"left": (169.3, 214.5), "right": (412.2, 214.5)}      # enemy princess tower centres, reference px (advise.ENEMY_TOWER_XY)
OUR_TOWER_XY = {"left": (169.3, 545.0), "right": (412.2, 545.0)}
RIVER_Y = 380.0
SWARM = {"Skeletons", "Goblins", "Spear Goblins", "Minions", "Skeleton Army", "Goblin Gang", "Minion Horde", "Bats", "Archers", "Barbarians"}
RANGED = {"Musketeer", "Archers", "Bomber", "Wizard", "Electro Wizard", "Ice Wizard", "Hunter", "Witch", "Dart Goblin", "Firecracker", "Executioner"}
LOOSE_PX = 90.0           # loose matching radius (sensitivity check: fewer false vanishes from track churn)
MATCH_PX = 50.0            # a unit this close (same type or untyped) after the spell is the same unit
CONTROL_R = 2.0            # control ring: between 1.0 and this many radii
POST_FROM_S, POST_TO_S = 1.0, 2.0
TOWER_MAX = 2352.0
LATE = {"Arrows": 1.3}     # extra seconds between the logged drag and the hit; calibrated in calibrate_delay()


# ---------------------------------------------------------------------------------------------------- pure helpers
def tdist(a: tuple, b: tuple) -> float:
    """Distance in tiles between two reference-px points (a column is 22 px, a row 18 px: distances are circles in tile space)."""
    return math.hypot((a[0] - b[0]) / _tiles.TILE_W, (a[1] - b[1]) / _tiles.ROW_PITCH)


def parse_why(why: str | None) -> dict:
    """What the advisor said about the cast: flight lead ('1.32 s ahead'), units it counted ('3 enemy units'), its value/cost ('value 3.0 for 3'), kind."""
    w = str(why or "")
    out: dict = {"lead_s": None, "n": None, "value": None, "cost": None}
    m = re.search(r"(\d+(?:\.\d+)?) s ahead", w)
    if m:
        out["lead_s"] = float(m.group(1))
    m = re.search(r"(\d+) enemy unit", w)
    if m:
        out["n"] = int(m.group(1))
    m = re.search(r"value (\d+(?:\.\d+)?) for (\d+(?:\.\d+)?)", w)
    if m:
        out["value"], out["cost"] = float(m.group(1)), float(m.group(2))
    out["kind"] = reason_kind(w)
    return out


def reason_kind(why: str | None) -> str:
    w = str(why or "").lower()
    if "round 18 push spell" in w or "meeting our" in w:
        return "push_spell"
    if "heading down" in w:
        return "defence_clump"
    if "clumped on their side" in w:
        return "offence_fireball"
    if "tower" in w and ("finish" in w or "chip" in w or "follow" in w or "low" in w):
        return "tower_spell"
    if "cardlogic" in w:
        return "cardlogic"
    if "cap" in w:
        return "cap_dump"
    return "other"


def card_value(t: str | None, cost_of, count_of) -> tuple[float, bool]:
    """(elixir share of ONE unit of type t, typed). An untyped unit is one 1-elixir unit (the advisor's own assumption)."""
    if not t:
        return 1.0, False
    try:
        c, n = cost_of(t), max(1, int(count_of(t) or 1))
    except Exception:  # noqa: BLE001
        return 1.0, False
    if c is None:
        return 1.0, False
    return float(c) / n, True


def units_in_radius(units: list, x: float, y: float, r_t: float, team: str = "enemy") -> list:
    return [u for u in units if u.get("team") == team and not u.get("stale") and isinstance(u.get("x"), (int, float))
            and tdist((u["x"], u["y"]), (x, y)) <= r_t]


def units_in_ring(units: list, x: float, y: float, r_t: float, outer: float = CONTROL_R) -> list:
    return [u for u in units if u.get("team") == "enemy" and not u.get("stale") and isinstance(u.get("x"), (int, float))
            and r_t < tdist((u["x"], u["y"]), (x, y)) <= r_t * outer]


def unit_survives(u: dict, post_frames: list, px: float = MATCH_PX, id_only: bool = False) -> bool:
    """True when `u` is still on the board in any of the post frames: same track_id, or an enemy unit of the same type (or either untyped) within MATCH_PX."""
    for fr in post_frames:
        for v in fr:
            if v.get("team") != "enemy" or v.get("stale"):
                continue
            if u.get("track_id") is not None and v.get("track_id") == u.get("track_id"):
                return True
            if id_only and u.get("track_id") is not None:
                continue
            if isinstance(v.get("x"), (int, float)) and math.hypot(v["x"] - u["x"], v["y"] - u["y"]) <= px \
                    and (not u.get("type") or not v.get("type") or u.get("type") == v.get("type")):
                return True
    return False


def classify_targets(types: list) -> str:
    """Target class of the units in the radius: none / untyped / swarm / ranged / tank_mixed / mixed."""
    if not types:
        return "none"
    named = [t for t in types if t]
    if not named:
        return "untyped"
    s = sum(1 for t in named if t in SWARM)
    r = sum(1 for t in named if t in RANGED and t not in SWARM)
    if s == len(named):
        return "swarm"
    if r + s == len(named):
        return "ranged"
    return "tank_mixed" if s + r == 0 else "mixed"


def tower_in_reach(x: float, y: float, r_t: float, towers: dict = TOWER_XY, slack: float = 0.5) -> str | None:
    """The enemy princess tower ('left'/'right') a spell aimed at (x, y) hits (centre within radius + slack tiles), else None."""
    best = None
    for lane, xy in towers.items():
        d = tdist((x, y), xy)
        if d <= r_t + slack and (best is None or d < best[0]):
            best = (d, lane)
    return best[1] if best else None


def bucket(v: float | None, edges: list, labels: list) -> str:
    if v is None:
        return "?"
    for e, lab in zip(edges, labels):
        if v <= e:
            return lab
    return labels[-1]


def median_before(series: list, times: list, t: float, k: int = 4):
    i = bisect.bisect_right(times, t)
    vals = [v for v in series[max(0, i - k):i] if v is not None]
    return statistics.median(vals) if vals else None


def drop_after(series: list, times: list, t0: float, t1: float, t_ref: float):
    """Hit points lost between the median just before t_ref and the lowest 3-frame median in [t0, t1]; None when unreadable."""
    base = median_before(series, times, t_ref)
    i0, i1 = bisect.bisect_left(times, t0), bisect.bisect_right(times, t1)
    seg = [v for v in series[i0:i1] if v is not None]
    if base is None or len(seg) < 3:
        return None
    low = min(statistics.median(seg[k:k + 3]) for k in range(0, len(seg) - 2))
    return max(0.0, base - low)


def agg(vals: list) -> dict:
    v = [x for x in vals if x is not None]
    if not v:
        return {"n": 0}
    return {"n": len(v), "mean": round(statistics.fmean(v), 2), "median": round(statistics.median(v), 2),
            "p25": round(sorted(v)[len(v) // 4], 2), "p75": round(sorted(v)[(3 * len(v)) // 4], 2)}


# ---------------------------------------------------------------------------------------------------- archive reading
def read_jsonl(p: Path) -> list:
    rows = []
    try:
        with open(p, encoding="utf-8", errors="ignore") as f:
            for line in f:
                try:
                    rows.append(json.loads(line))
                except ValueError:
                    pass
    except OSError:
        pass
    return rows


def tower_series(tl: list) -> dict:
    """Hit points per tower per timeline frame: the printed digits when read (towers_abs), else bar fraction x 2352; destroyed = 0."""
    out = {}
    for k in ("your_left", "your_right", "enemy_left", "enemy_right"):
        s = []
        for r in tl:
            src = (r.get("towers_src") or {}).get(k)
            ab = (r.get("towers_abs") or {}).get(k)
            fr = (r.get("towers") or {}).get(k)
            if src == "destroyed":
                s.append(0.0)
            elif isinstance(ab, (int, float)):
                s.append(float(ab))
            elif isinstance(fr, (int, float)):
                s.append(float(fr) * TOWER_MAX)
            else:
                s.append(None)
        out[k] = s
    return out


def measure_cast(cast: dict, un: list, ut: list, tl: list, tt: list, ser: dict, cost_of, count_of, hp_of, dmg_of, delay: float) -> dict | None:
    """Measure one spell cast. cast: card, t (recorder s), x, y (reference px), why, cost. un/ut: unit frames and times; tl/tt: timeline and times."""
    name = cast["card"]
    r_t, flight, tower_dmg = SPELL_INFO.get(name, (2.5, 1.2, 100.0))
    info = parse_why(cast.get("why"))
    lead = info["lead_s"] if info["lead_s"] is not None else flight
    t_land = cast["t"] + lead + delay
    j = bisect.bisect_right(ut, t_land) - 1
    if j < 0 or t_land - ut[j] > 1.0 or ut[-1] < t_land + POST_TO_S:
        return None
    pre = un[j].get("units") or []
    k0, k1 = bisect.bisect_left(ut, t_land + POST_FROM_S), bisect.bisect_right(ut, t_land + POST_TO_S)
    post = [un[k].get("units") or [] for k in range(k0, k1)]
    if not post:
        return None
    x, y = cast["x"], cast["y"]
    inside = units_in_radius(pre, x, y, r_t)
    jc = bisect.bisect_right(ut, cast["t"]) - 1
    cast_units = units_in_radius(un[jc].get("units") or [], x, y, r_t) if jc >= 0 and cast["t"] - ut[jc] <= 1.0 else None
    n_in_cast = len(cast_units) if cast_units is not None else None
    n_left = n_gone = 0           # of the units in the radius when the play was made: walked out of it before the landing / gone from the board before it
    inside_ids = {v.get("track_id") for v in inside if v.get("track_id") is not None}
    for u in cast_units or []:
        if not unit_survives(u, [pre], id_only=True):
            n_gone += 1
        elif u.get("track_id") is not None and u["track_id"] not in inside_ids:
            n_left += 1
    ring = units_in_ring(pre, x, y, r_t)
    rows = []
    killed_v = pred_v = tot_v = 0.0
    for u in inside:
        val, typed = card_value(u.get("type"), cost_of, count_of)
        dead = not unit_survives(u, post)
        dead_loose = not unit_survives(u, post, LOOSE_PX)
        dead_id = not unit_survives(u, post, id_only=True)
        hp_abs = hp_of(u.get("type"))
        frac = u.get("hp") if isinstance(u.get("hp"), (int, float)) else 1.0
        d = dmg_of(name)
        pred = bool(hp_abs and d and hp_abs * frac <= d) if u.get("type") else True
        rows.append({"type": u.get("type"), "hp": round(float(frac), 2), "hp_conf": u.get("hp_conf"), "hp_src": u.get("hp_src"),
                     "dead": dead, "dead_loose": dead_loose, "dead_id": dead_id, "pred_dead": pred, "value": round(val, 2), "typed": typed})
        tot_v += val
        killed_v += val if dead else 0.0
        pred_v += val if pred else 0.0
    ring_dead = sum(1 for u in ring if not unit_survives(u, post))
    ring_dead_id = sum(1 for u in ring if not unit_survives(u, post, id_only=True))
    ring_dead_loose = sum(1 for u in ring if not unit_survives(u, post, LOOSE_PX))
    cost = float(cast.get("cost") or 0.0)
    tw = tower_in_reach(x, y, r_t)
    tw_drop = tw_before = tw_min = None
    if tw:
        tw_drop = drop_after(ser["enemy_" + tw], tt, t_land + 0.3, t_land + 2.5, t_land - 0.3)
        tw_before = median_before(ser["enemy_" + tw], tt, t_land - 0.3)
        seg = [v for v in ser["enemy_" + tw][bisect.bisect_left(tt, t_land + 0.3):bisect.bisect_right(tt, t_land + 3.0)] if v is not None]
        tw_min = min(seg) if seg else None
    nxt = {}
    for k in ("enemy_left", "enemy_right", "your_left", "your_right"):
        nxt[k] = drop_after(ser[k], tt, t_land + 0.3, t_land + 15.0, t_land - 0.3)
    dealt = sum(v for k, v in nxt.items() if k.startswith("enemy") and v is not None)
    taken = sum(v for k, v in nxt.items() if k.startswith("your") and v is not None)
    side = "their_half" if y < RIVER_Y else "our_half"
    ref_tw = TOWER_XY if side == "their_half" else OUR_TOWER_XY
    d_tower = min(tdist((x, y), xy) for xy in ref_tw.values())
    types = [u.get("type") for u in inside]
    return {"card": name, "t": round(cast["t"], 1), "t_land": round(t_land, 2), "x": round(x, 1), "y": round(y, 1), "cost": cost,
            "kind": info["kind"], "adv_value": info["value"], "adv_n": info["n"], "side": side, "dist_tower_t": round(d_tower, 1),
            "n_in": len(inside), "n_in_cast": n_in_cast, "cast_left_radius": n_left, "cast_gone_before_landing": n_gone, "n_dead": sum(1 for r in rows if r["dead"]), "n_pred_dead": sum(1 for r in rows if r["pred_dead"]),
            "n_ring": len(ring), "ring_dead": ring_dead, "ring_dead_loose": ring_dead_loose, "ring_dead_id": ring_dead_id, "n_dead_id": sum(1 for r in rows if r["dead_id"]),
            "n_dead_loose": sum(1 for r in rows if r["dead_loose"]), "removed": round(killed_v, 2), "pred_removed": round(pred_v, 2),
            "in_value": round(tot_v, 2), "net": round(killed_v - cost, 2), "klass": classify_targets(types),
            "types": sorted({t or "?" for t in types}), "units": rows, "tower": tw, "tower_drop_2s": tw_drop, "tower_hp_before": tw_before, "tower_hp_min_3s": tw_min, "dealt_15": round(dealt, 0),
            "taken_15": round(taken, 0), "elixir": cast.get("elixir"), "won": cast.get("won")}


def calibrate_delay(casts: list, ctx: dict, delays: list) -> dict:
    """Arrows only: for each landing delay, the share of in-radius units that vanish less the control ring's false-vanish share (the right delay peaks)."""
    out = {}
    for d in delays:
        a = b = c = e = 0
        for cast, m in casts:
            r = measure_cast(cast, m["un"], m["ut"], m["tl"], m["tt"], m["ser"], ctx["cost_of"], ctx["count_of"], ctx["hp_of"], ctx["dmg_of"], d)
            if r:
                a += r["n_dead"]
                b += r["n_in"]
                c += r["ring_dead"]
                e += r["n_ring"]
        out[d] = {"in": b, "dead": a, "share": round(a / b, 3) if b else None, "ring": e, "ring_dead": c,
                  "ring_share": round(c / e, 3) if e else None, "excess": round(a / b - c / e, 3) if b and e else None}
    return out


def make_ctx() -> dict:
    """Cost / count / hit points / spell damage lookups from the card stats table (the advisor's own source), enemy level 4 like the advisor."""
    from clash_recorder import cardstats as cs
    cs.load()
    acct = json.loads((ROOT / "data" / "account_levels.json").read_text(encoding="utf-8"))
    lv, elv = acct["levels"], int(acct.get("enemy_level_default", 4))

    def hp_of(t):
        try:
            return float(cs.hp(t, elv)) if t else None
        except Exception:  # noqa: BLE001
            return None

    waves = {"Arrows": 3}

    def dmg_of(name):
        try:
            d = cs.card(name)["spell"]["damage"].get(str(lv.get(name, 1)))
            return None if d is None else float(d) * waves.get(name, 1)
        except Exception:  # noqa: BLE001
            return None
    return {"cost_of": cs.cost, "count_of": cs.count, "hp_of": hp_of, "dmg_of": dmg_of, "cs": cs, "levels": lv, "enemy_level": elv}


def spell_plays_by_match() -> list:
    """[(match dir, summary, [cast dicts in recorder s with x, y in reference px])] from the executor log aligned like tools/brain_data.py."""
    import numpy as np
    import brain_data as bd
    kb = json.loads((ROOT / "cards.json").read_text(encoding="utf-8"))
    walls, plays = bd.load_batches()
    out = []
    for pile in ("win", "loss", "unknown"):
        for mdir in sorted((ROOT / "state" / "matches" / pile).iterdir()):
            if not mdir.is_dir():
                continue
            try:
                summ = json.loads((mdir / "summary.json").read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            w0, w1 = summ.get("wall_start"), summ.get("wall_end")
            if not isinstance(w0, (int, float)) or not isinstance(w1, (int, float)):
                continue
            a0, a1 = bisect.bisect_left(walls, w0), bisect.bisect_right(walls, w1)
            mine, mine_w = plays[a0:a1], walls[a0:a1]
            fit = bd.window_fit(mine)
            if fit is None or len(mine) < 4:
                continue
            left, top, s = fit
            ev = read_jsonl(mdir / "events.jsonl")
            ev_plays = [(float(e["t"]), e.get("card")) for e in ev if e.get("type") == "card_played" and isinstance(e.get("t"), (int, float))]
            offs = []
            for w, p in zip(mine_w, mine):
                cand = [t for t, c in ev_plays if c == p.get("card") and abs(t - (w - w0)) <= 6.0]
                if cand:
                    offs.append(min(cand, key=lambda t: abs(t - (w - w0))) - (w - w0))
            off = float(np.median(offs)) if offs else 0.0
            casts = []
            for w, p in zip(mine_w, mine):
                if p.get("card") not in SPELL_CARDS:
                    continue
                cost = kb["cards"].get(p["card"], {}).get("cost")
                casts.append({"card": p["card"], "t": w - w0 + off, "x": (p["to"][0] - left) / s, "y": (p["to"][1] - top) / s,
                              "why": p.get("why"), "cost": cost, "slot": p.get("slot"), "won": summ.get("result")})
            if casts:
                out.append((mdir, summ, casts))
    return out


def load_match(mdir: Path) -> dict | None:
    tl, un = read_jsonl(mdir / "timeline.jsonl"), read_jsonl(mdir / "units.jsonl")
    if len(tl) < 40 or len(un) < 40:
        return None
    tt, ut = [float(r.get("t") or 0.0) for r in tl], [float(r.get("t") or 0.0) for r in un]
    return {"tl": tl, "tt": tt, "un": un, "ut": ut, "ser": tower_series(tl)}


def baseline_moments(m: dict, cast_ts: list, every: float = 5.0, clear: float = 6.0) -> list:
    """Tower hit points dealt / taken in the next 15 s at quiet moments (no spell cast of ours within `clear` s before or 15 s after)."""
    out, t, end = [], 10.0, m["tt"][-1] - 16.0
    while t < end:
        if all(not (-15.0 <= (ct - t) <= clear) for ct in cast_ts):
            dealt = taken = 0.0
            ok = True
            two = [drop_after(m["ser"][k], m["tt"], t + 0.3, t + 2.5, t - 0.3) for k in ("enemy_left", "enemy_right")]
            two = [v for v in two if v is not None]
            for k in ("enemy_left", "enemy_right", "your_left", "your_right"):
                d = drop_after(m["ser"][k], m["tt"], t + 0.3, t + 15.0, t - 0.3)
                if d is None:
                    ok = False
                    break
                if k.startswith("enemy"):
                    dealt += d
                else:
                    taken += d
            if ok:
                out.append((dealt, taken, statistics.fmean(two) if two else None))
        t += every
    return out


# ---------------------------------------------------------------------------------------------------- summaries
HEADLINE_DELAY = 0.45      # landing = logged play + the advisor's own lead + this (Arrows: the control-corrected kill excess peaks at 0.3 to 0.6)
DELAYS = (0.3, 0.45, 0.6, 0.9)


def summarize(g: list, ring_rate: float, won_key: str = "won") -> dict:
    """One group of cast measurements. 'corr' numbers subtract what the control ring says vanishes by itself (ring_rate per unit in the radius)."""
    n = len(g)
    if not n:
        return {"n": 0}
    n_in = sum(m["n_in"] for m in g)
    in_val = sum(m["in_value"] for m in g)
    dead = sum(m["n_dead"] for m in g)
    rem = sum(m["removed"] for m in g)
    cost = sum(m["cost"] for m in g)
    rem_corr = max(0.0, rem - ring_rate * in_val)
    id_rem = sum(u["value"] for m in g for u in m["units"] if u["dead_id"])
    dealt = [m["dealt_15"] for m in g]
    taken = [m["taken_15"] for m in g]
    return {"n": n, "units_in_radius_per_cast": round(n_in / n, 2), "units_at_play_time_per_cast": round(statistics.fmean(m["n_in_cast"] or 0 for m in g), 2),
            "of_those_walked_out_before_landing": round(sum(m["cast_left_radius"] for m in g) / n, 2),
            "of_those_gone_before_landing": round(sum(m["cast_gone_before_landing"] for m in g) / n, 2),
            "share_empty_radius": round(sum(1 for m in g if m["n_in"] == 0) / n, 3),
            "share_no_unit_vanished": round(sum(1 for m in g if m["n_dead"] == 0) / n, 3),
            "dead_per_cast": round(dead / n, 2), "dead_per_cast_corr": round(max(0.0, dead - ring_rate * n_in) / n, 2),
            "elixir_removed_per_cast": round(rem / n, 2), "elixir_removed_corr": round(rem_corr / n, 2),
            "elixir_removed_id_only": round(id_rem / n, 2), "spell_cost": round(cost / n, 2),
            "net_corr": round((rem_corr - cost) / n, 2), "net_gross": round((rem - cost) / n, 2),
            "share_removed_ge_cost": round(sum(1 for m in g if m["removed"] >= m["cost"] > 0) / n, 3),
            "next15_tower_dealt": round(statistics.fmean(dealt), 0), "next15_tower_taken": round(statistics.fmean(taken), 0),
            "share_in_won_matches": round(sum(1 for m in g if m.get(won_key) == "win") / n, 3)}


def threshold_table(g: list, key: str, cuts: list, ring_rate: float) -> list:
    """For each cut: the casts whose `key` is at least the cut (key None skipped): count, corrected removal, share that removed >= its cost."""
    out = []
    for c in cuts:
        h = [m for m in g if m.get(key) is not None and m[key] >= c]
        if not h:
            continue
        s_ = summarize(h, ring_rate)
        out.append({"min_" + key: c, "n": s_["n"], "elixir_removed_corr": s_["elixir_removed_corr"], "elixir_removed_gross": round(sum(m["removed"] for m in h) / len(h), 2),
                    "share_removed_ge_cost": s_["share_removed_ge_cost"], "share_no_unit_vanished": s_["share_no_unit_vanished"]})
    return out


def kill_table(ctx: dict) -> dict:
    """What each spell kills outright from full hit points (card stats at the account's spell levels and at level 11), troops of cards.json."""
    cs = ctx["cs"]
    kb = json.loads((ROOT / "cards.json").read_text(encoding="utf-8"))["cards"]
    out: dict = {}
    for sp, waves in (("Arrows", 3), ("Fireball", 1), ("Zap", 1), ("Rocket", 1), ("The Log", 1)):
        row = {}
        for lv_label, lv in (("account", ctx["levels"].get(sp, 1)), ("level11", 11)):
            try:
                d = cs.card(sp)["spell"]["damage"].get(str(lv))
            except Exception:  # noqa: BLE001
                d = None
            row[lv_label] = {"level": lv, "damage": None if d is None else float(d) * waves, "kills": []}
        out[sp] = row
    for name, c in kb.items():
        if c.get("kind") != "troop":
            continue
        try:
            hp4, hp11, cnt, cost = cs.hp(name, ctx["enemy_level"]), cs.hp(name, 11), max(1, int(cs.count(name) or 1)), cs.cost(name)
        except Exception:  # noqa: BLE001
            continue
        for sp, row in out.items():
            for lv_label, hp in (("account", hp4), ("level11", hp11)):
                d = row[lv_label]["damage"]
                if d and hp and hp <= d:
                    row[lv_label]["kills"].append({"card": name, "cost": cost, "units": cnt, "hp": hp})
    return out


def derive(meas: list, bl: list, ctx: dict, calib: dict) -> dict:
    ar = [m for m in meas if m["card"] == "Arrows"]
    rn = sum(m["n_ring"] for m in ar)
    ring = sum(m["ring_dead"] for m in ar) / rn if rn else 0.0
    out: dict = {"control": {"ring_false_vanish_rate": round(ring, 3), "ring_units": rn}}
    out["baseline_next15"] = {"n": len(bl), "tower_dealt": round(statistics.fmean(b[0] for b in bl), 0), "tower_taken": round(statistics.fmean(b[1] for b in bl), 0),
                              "enemy_tower_drop_2s": round(statistics.fmean(b[2] for b in bl if b[2] is not None), 1)}
    out["landing_delay_calibration"] = calib
    out["by_spell"] = {}
    for card in sorted({m["card"] for m in meas}):
        out["by_spell"][card] = summarize([m for m in meas if m["card"] == card], ring)
    for card in ("Rocket", "The Log", "Poison", "Lightning", "Giant Snowball", "Freeze"):
        out["by_spell"].setdefault(card, {"n": 0, "note": "never cast in the archived matches"})

    def grp(g, f, labels=None):
        keys = sorted({f(m) for m in g}, key=str)
        return {str(k): summarize([m for m in g if f(m) == k], ring) for k in keys}
    nb = lambda m: bucket(m["n_in"], [0, 1, 2, 3, 5], ["0", "1", "2", "3", "4-5"]) if m["n_in"] <= 5 else "6+"
    out["arrows"] = {
        "all": summarize(ar, ring),
        "by_reason": grp(ar, lambda m: m["kind"]),
        "by_target_class": grp(ar, lambda m: m["klass"]),
        "by_units_in_radius": grp(ar, nb),
        "by_class_and_units": grp([m for m in ar if m["n_in"] > 0], lambda m: m["klass"] + " / " + ("1-2 units" if m["n_in"] <= 2 else "3+ units")),
        "by_outcome_of_the_cast": grp(ar, lambda m: "a unit vanished" if m["n_dead"] else "nothing vanished"),
        "by_side": grp(ar, lambda m: m["side"]),
        "by_distance_to_nearest_tower_tiles": grp(ar, lambda m: bucket(m["dist_tower_t"], [2, 4, 7], ["0-2", "2-4", "4-7", "7+"])),
        "by_tower_included": grp(ar, lambda m: "tower_in_radius" if m["tower"] else "no_tower"),
        "by_advisor_value": grp([m for m in ar if m["adv_value"] is not None], lambda m: bucket(m["adv_value"], [2, 3, 4, 6], ["<=2", "2-3", "3-4", "4-6", "6+"])),
        "by_match_result": grp(ar, lambda m: m["won"]),
        "threshold_advisor_value": threshold_table(ar, "adv_value", [2, 3, 4, 5, 6, 8], ring),
        "threshold_advisor_n": threshold_table(ar, "adv_n", [1, 2, 3, 4, 5], ring),
        "threshold_units_in_radius": threshold_table(ar, "n_in", [1, 2, 3, 4, 5, 6], ring),
        "threshold_predicted_removed": threshold_table(ar, "pred_removed", [0.5, 1.0, 1.5, 2.0, 3.0, 4.0], ring),
        "threshold_value_in_radius": threshold_table(ar, "in_value", [1, 2, 3, 4, 5, 6], ring),
    }
    # per unit type: observed vanish vs control and vs the advisor-style prediction (hp reading x card hit points against the spell damage)
    tc: dict = {}
    for m in ar:
        for u in m["units"]:
            t = u["type"] or "(untyped)"
            a = tc.setdefault(t, {"units": 0, "vanished": 0, "predicted_dead": 0, "predicted_and_vanished": 0, "vanished_id_only": 0})
            a["units"] += 1
            a["vanished"] += u["dead"]
            a["vanished_id_only"] += u["dead_id"]
            a["predicted_dead"] += u["pred_dead"]
            a["predicted_and_vanished"] += (u["pred_dead"] and u["dead"])
    for t, a in tc.items():
        a["vanish_rate"] = round(a["vanished"] / a["units"], 2)
        a["vanish_rate_corr"] = round(max(0.0, a["vanished"] / a["units"] - ring), 2)
        a["precision_of_prediction"] = round(a["predicted_and_vanished"] / a["predicted_dead"], 2) if a["predicted_dead"] else None
    out["arrows_by_unit_type"] = dict(sorted(tc.items(), key=lambda kv: -kv[1]["units"]))
    allu = [u for m in ar for u in m["units"]]
    pr = [u for u in allu if u["pred_dead"]]
    out["arrows_prediction_check"] = {"units": len(allu), "predicted_to_die": len(pr), "of_those_vanished": sum(u["dead"] for u in pr),
                                      "share_vanished": round(sum(u["dead"] for u in pr) / len(pr), 3) if pr else None,
                                      "not_predicted_but_vanished": sum(u["dead"] for u in allu if not u["pred_dead"]),
                                      "control_ring_rate": round(ring, 3)}
    conf = {}
    for lab, f in (("hp_conf>=0.6", lambda u: (u["hp_conf"] or 0) >= 0.6), ("hp_conf<0.6", lambda u: u["hp_conf"] is not None and u["hp_conf"] < 0.6),
                   ("no hp_conf (older matches)", lambda u: u["hp_conf"] is None)):
        us = [u for u in allu if f(u)]
        p_ = [u for u in us if u["pred_dead"]]
        conf[lab] = {"units": len(us), "predicted_to_die": len(p_), "of_those_vanished": sum(u["dead"] for u in p_)}
    out["arrows_hp_conf_split"] = conf
    zero = [m for m in ar if m["n_dead"] == 0]
    out["arrows_zero_vanish"] = {"casts": len(zero), "of": len(ar), "share": round(len(zero) / len(ar), 3),
                                 "in_losses": sum(1 for m in zero if m["won"] == "loss"), "losses_total": sum(1 for m in ar if m["won"] == "loss")}
    tw = [m for m in ar if m["tower"] and m["tower_drop_2s"] is not None]
    out["arrows_tower"] = {"casts": len(tw), "tower_hp_drop_2s_mean": round(statistics.fmean(m["tower_drop_2s"] for m in tw), 1) if tw else None,
                           "median": round(statistics.median(m["tower_drop_2s"] for m in tw), 1) if tw else None,
                           "share_ge_40": round(sum(m["tower_drop_2s"] >= 40 for m in tw) / len(tw), 3) if tw else None,
                           "nominal_crown_tower_damage": 75, "baseline_drop_2s_same_towers": out["baseline_next15"]["enemy_tower_drop_2s"]}
    tb = [m for m in meas if m["tower"] and m["tower_hp_before"] is not None and m["tower_hp_min_3s"] is not None]
    cuts = [(0, "rubble (reading 0)"), (75, "1-75 hp (Arrows can finish)"), (159, "76-159 (Fireball can finish)"), (342, "160-342 (Rocket can finish)"), (1e9, "above 342")]

    def hp_bucket(h):
        return next(lab for c, lab in cuts if h <= c)
    tower_rows = {}
    for card in sorted({m["card"] for m in tb}):
        for lab in [c[1] for c in cuts]:
            g = [m for m in tb if m["card"] == card and hp_bucket(m["tower_hp_before"]) == lab]
            if g:
                tower_rows[card + " / tower hp before: " + lab] = {
                    "casts": len(g), "mean_drop_2s": round(statistics.fmean(m["tower_drop_2s"] or 0.0 for m in g), 1),
                    "tower_reached_0_within_3s": sum(1 for m in g if m["tower_hp_min_3s"] <= 0 < m["tower_hp_before"]),
                    "units_also_in_radius_per_cast": round(statistics.fmean(m["n_in"] for m in g), 2)}
    out["tower_casts_by_tower_hp"] = tower_rows
    out["fireball_cases"] = [{k: m[k] for k in ("won", "t", "kind", "n_in", "n_in_cast", "n_dead", "types", "tower", "tower_drop_2s", "removed", "adv_value", "side", "dist_tower_t", "dealt_15", "taken_15")}
                             for m in meas if m["card"] == "Fireball"]
    out["zap_cases"] = [{k: m[k] for k in ("won", "t", "kind", "n_in", "n_dead", "types", "removed", "adv_value")} for m in meas if m["card"] == "Zap"]
    out["kill_table"] = kill_table(ctx)
    out["recommended_thresholds"] = recommendations(out)
    out["advisor_rules"] = ADVISOR_RULES
    return out


# The advisor's spell conditions as read from advise.py / adv_defense.py / cardlogic.py (2026-12-06; not edited by this tool) and how they sit against the measurement.
ADVISOR_RULES = [
    {"rule": "defence Arrows (advise.py ~1685-1715, R18_ARROWS on)",
     "condition": "plan_spell aims at the group's predicted spot (lead = state age + drag + flight) with radius 3.5 - 0.4 tiles. ok = badge_ok or card_ok, and not an echo of our own last Arrows. "
                  "badge_ok: clump_n >= 3 and killed >= 3 and (dominant unit untyped / swarm type or killed >= 4). card_ok: eff_killed (units per card) >= 3 and (untyped / swarm or eff_killed >= 4) and "
                  "(value >= cost - 0.5 or lane tower <= 0.4). Vetoes: lane tower > 0.4 and value < cost - 0.5; double elixir and eff_killed < 4 and tower >= 0.4 and nobody at our tower; "
                  "R1 reserve unless a winning swarm spell; a pending troop answer unless a winning swarm spell. 'killed' = unit_stake fraction >= 0.5, Arrows = 48 x 3 = 144 damage (account level 1); "
                  "an untyped unit counts as a 1-elixir unit that always dies; a unit hit but not killed (fraction < 0.9) counts 0.35 of its share (R20_CHIP_SHARE).",
     "measured": "At the logged play the radius holds 2.7 units (advisor counts 3.0); at landing 1.4. 34% of defence casts land on an empty radius, 72% make no unit vanish. Corrected removal 0.15 elixir per cast (3 spent). "
                 "The advisor's claimed value does not predict removal (value >= 5: 0.05, >= 6: 0.0 corrected)."},
    {"rule": "defence Fireball (advise.py ~1716)", "condition": "ok = value >= cost + (1 if one unit) and can_spend_extra; no kill count needed; radius 2.5 - 0.4; best of Arrows / Fireball by value - cost.",
     "measured": "27 casts: 15 land on an empty radius, 2 made units vanish (3.0 and 0.67 elixir), corrected removal 0.0 per cast for 4 spent."},
    {"rule": "offence Fireball (advise.py 2218-2227)", "condition": "elixir - 4 >= 2; units with 100 <= y < 290 (their side); killed >= 2 and value >= cost + OFFENCE_SPELL_MARGIN (1.0).",
     "measured": "No cast with this reason text ('clumped on their side') in the archive: 0 of 27 Fireballs."},
    {"rule": "tower spell (advise.py 638-678, rule 1b at 2188-2216)", "condition": "finish: tower hit points left <= spell crown-tower damage (Arrows 75, Fireball 159, Zap 48, Log 35, Poison 168, Rocket 342, Lightning 265) "
                  "+ one bar pixel (none when the printed digits are read); follow-up: left <= damage + friendly units at the tower x 60 dps x 3 s; chip: damage >= 100, opponent drained, left <= 3 x damage, "
                  "elixir - cost >= reserve. A destroyed tower (towers_src 'destroyed') is skipped; aim on the tower centre, moved toward units within radius - 0.4.",
     "measured": "Arrows at a tower reading 1-75 hp: 59 of 78 casts see it reach 0 within 3 s. 37 of 208 tower-aimed Arrows (18%) were cast at a tower already reading 0 (111 elixir for nothing). "
                 "Fireball: 2 tower casts (a reading of 160-342 and one of 1-75), neither finished."},
    {"rule": "push spell (round 18, advise.py ~4346)", "condition": "a spell aimed at enemy units meeting our win condition in a lane.",
     "measured": "59 Arrows: 1.0 unit in the radius at landing, corrected removal 0.0, 86% make nothing vanish."},
    {"rule": "other spells (cardlogic.defence_spell, SPELL_RULES)", "condition": "small: killed >= 2 and net >= 0; small_area: killed >= 3, net >= -0.5; area: killed >= 2, net >= +1; big: killed >= 1, net >= +1.5; "
                  "big3: value >= cost + 1 and n >= 2; freeze: group worth >= 8 at the tower; at least one NAMED unit in the group.",
     "measured": "Zap: 3 casts (one removed 3 untyped units); Rocket, Log, Poison, Lightning, Snowball: never cast. No measurement possible."},
    {"rule": "R13_DE_ARROWS_MIN = 4 (advise.py 3213)", "condition": "double elixir: Arrows only when they kill >= 4 (per card) while the lane tower is healthy.",
     "measured": "Consistent with the measurement: removal rises with units in radius (1: 0.16, 3: 0.51, 4-5: 0.43 corrected), never reaching the cost."},
]


def recommendations(o: dict) -> dict:
    """Thresholds derived from the tables above. 'break-even' needs the elixir removed to reach the spell cost; no Arrows bucket does on average."""
    a = o["arrows"]
    best = max((r for r in a["threshold_units_in_radius"] if r["n"] >= 30), key=lambda r: r["elixir_removed_corr"], default=None)
    return {
        "arrows_defence": {
            "min_units_in_radius_at_landing": 3,
            "min_value_in_radius_elixir": 5,
            "evidence": {"units_in_radius>=3": next((r for r in a["threshold_units_in_radius"] if r["min_n_in"] == 3), None),
                         "value_in_radius>=5": next((r for r in a["threshold_value_in_radius"] if r["min_in_value"] == 5), None),
                         "best_bucket_with_30_casts": best},
            "target_types_worth_it": "ranged support (Musketeer, Archers, Bomber, Wizard) 3+ units: 2.29 removed gross, 40% of casts reach the cost (15 casts); mixed 3+ units 32% (28 casts); "
                                     "pure swarm 3+ units 12% (178 casts); 1-2 swarm units 0.4% (283 casts): never",
            "never": ["empty radius at the predicted landing", "1-2 units of any kind unless a ranged unit or a mid-hp unit the tower cannot reach",
                      "units the account's Arrows cannot kill (kill_table.Arrows.account), counted as dying", "an Arrows echo / stuck arrows read as units"],
            "note": "No threshold gives a positive average: the best subgroups remove 1.2 to 2.3 elixir for a 3-elixir spell. Arrows pays only through tower damage (75 per cast) or by saving a tower hit, "
                    "which the 15-second tower numbers do not show (casts where a unit vanished: tower damage taken 266, nothing vanished 234)."},
        "arrows_tower_finish": {"cast_only_if_reading_between_hp": [1, 75], "never_when_reading": 0, "reached_zero_within_3s_when_1_to_75": "59 of 78",
                                "rubble_casts": "37 of 208"},
        "fireball": {"data": "27 casts, none with Musketeer + tower; thresholds from the stats table, unverified",
                     "musketeer_plus_tower": "Fireball (account level 3: 325 damage) leaves a level-4 Musketeer (374 hp) with 49 hp and hits the tower for 159; level 11 (689) still does not one-shot a level-11 Musketeer (720). "
                                             "Worth casting only when the Musketeer is within the radius of a tower we are attacking so the tower or a troop finishes it; the advisor's killed >= 0.5 rule already counts it."},
        "rocket": {"data": "never cast", "finish_tower_below": 342, "note": "advisor tower_spell_choice finish rule matches (left <= 342)"},
        "zap": {"data": "3 casts", "finish_tower_below": 48},
    }


def main() -> int:
    ctx = make_ctx()
    pm = spell_plays_by_match()
    meas, bl = [], []
    calib: dict = {d: {"in": 0, "dead": 0, "ring": 0, "ring_dead": 0} for d in DELAYS}
    for mdir, summ, casts in pm:
        m = load_match(mdir)
        if not m:
            continue
        for c in casts:
            for d in DELAYS:
                r = measure_cast(c, m["un"], m["ut"], m["tl"], m["tt"], m["ser"], ctx["cost_of"], ctx["count_of"], ctx["hp_of"], ctx["dmg_of"], d)
                if not r:
                    continue
                if c["card"] == "Arrows":
                    a = calib[d]
                    a["in"] += r["n_in"]
                    a["dead"] += r["n_dead"]
                    a["ring"] += r["n_ring"]
                    a["ring_dead"] += r["ring_dead"]
                if d == HEADLINE_DELAY:
                    r["won"] = summ.get("result")
                    r["match"] = mdir.name
                    meas.append(r)
        bl += baseline_moments(m, [c["t"] for c in casts])
    for d, a in calib.items():
        a["kill_share"] = round(a["dead"] / a["in"], 3) if a["in"] else None
        a["control_share"] = round(a["ring_dead"] / a["ring"], 3) if a["ring"] else None
        a["excess"] = round(a["kill_share"] - a["control_share"], 3) if a["in"] and a["ring"] else None
    res = derive(meas, bl, ctx, {str(k): v for k, v in calib.items()})
    res["meta"] = {"matches_with_spell_casts": len(pm), "casts_measured": len(meas), "headline_landing_delay_s": HEADLINE_DELAY,
                   "method": ("cast time = executor play aligned to the recorder clock (tools/brain_data.py); landing = cast + the advisor's own 'N s ahead' lead + delay; "
                              "units in radius = enemy, non-stale, within the spell radius (tiles) of the aim at the last frame before landing; vanished = no same track id and no "
                              "same-type enemy within 50 px in any frame 1.0-2.0 s after landing; control ring = units 1-2 radii from the aim, their vanish rate is subtracted "
                              "(corr); elixir value = card cost / units per card per unit (untyped = 1.0, the advisor's assumption); next 15 s = tower hit points lost "
                              "(3-frame median) of both sides"),
                   "spell_levels_assumed": ctx["levels"], "enemy_level": ctx["enemy_level"]}
    out = ROOT / "data" / "strategy" / "spell_value.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(res, indent=1, ensure_ascii=False), encoding="utf-8")
    print("wrote", out.relative_to(ROOT), "casts", len(meas))
    return 0


if __name__ == "__main__":
    sys.exit(main())
