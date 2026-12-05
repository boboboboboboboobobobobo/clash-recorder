"""Spell hit audit: where did (or would) our spells land, and what was inside the spell at the moment it hit?

    python tools/audit_spells.py live                                   # every spell the bot really cast (state/exec_log.jsonl)
    python tools/audit_spells.py moments --before OLD/advise.py [--before-cl OLD/cardlogic.py]   # the same cast moments, re-aimed by two versions
    python tools/audit_spells.py sim --before OLD/advise.py [--before-cl OLD/cardlogic.py]       # full replays (tools/sim_round7.py): which spells each version casts and where
    add --md FILE to save the tables, --badge to score on the raw badge positions (no badge -> ground correction)

TRUTH MODEL (one model for every version, so before / after are scored the same way):
  * Units: the recorder logs each unit at its LEVEL BADGE (state/units.jsonl). The badge is drawn above the unit, so the unit's ground position is
    BODY_DY reference px lower (measured from our own deploys: the first badge of a friendly track vs the drop point; see body_dy()). A unit's
    position at time T is its track (track_id) interpolated at T; a unit counts only while its track spans T (last sample + 0.35 s). Untracked
    rows (old runs) use the logged frame nearest to T (within 0.35 s).
  * Impact time T = release + flight. Release: live = the batch's log time (the recorder's card_played event agrees to -0.02 s median), replays =
    decision time + RELEASE_LAG_S (state age ~0.07 s + drag ~0.3 s). Flight: projectile spells (Arrows, Fireball, Rocket, Giant Snowball) fly from
    our king tower at their data speed (data/micro_rules.json); other spells use cardlogic.TRAVEL_S.
  * Footprint: the data radius in tiles (data/cards_knowledge: Arrows 3.5 since Mar 2025, Fireball 2.5, Zap 2.5, Rocket 2.0, Poison 3.5 ...), no
    unit collision radius added (strict). The Log / Barbarian Barrel: a band of the data half-width rolling LINE_LEN_T tiles toward the enemy.
  * Tower hit: an enemy princess / king tower still standing whose footprint (tiles.TOWERS) the circle touches.
  * Value hit: the unit's share of its card's elixir (cost / count, cardlogic.profile); an untyped unit is 1 elixir (the advisor's assumption).
  * Miss: no unit inside and no tower hit.

Live targets are recovered from the logged drag: x = slot centre + (release x - slot x) / (1.3931 * kx), kx from the run's own slot spacing; y = release
y / 1.3825 (every logged window is 1200 px tall at the top of a 1200 px screen, so the viewport is the standard 46..1195 band; the slot press y of
1074-1093 confirms it). Nothing here says a spell won a fight; spells cast on recorder ghosts score as misses.
"""
from __future__ import annotations

import argparse
import bisect
import importlib.util
import json
import math
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))
import cardlogic as cl  # noqa: E402
from clash_recorder import tiles as T  # noqa: E402

SLOT_X = [204, 292, 380, 467]
STD_SX, STD_SY = 730 / 524, 1200 / 868
RELEASE_LAG_S = 0.4
ALIVE_SLACK_S = 0.35
ARROW_Y = 290
KING_XY = T.tile_to_ref(8.5, 28.5)                      # our king tower centre (footprint cols 7-10, rows 27-30)
PROJECTILE_TPS = {"Arrows": 18.33, "Fireball": 10.0, "Rocket": 5.83, "Giant Snowball": 13.33}   # data/micro_rules.json (raw / 60)
LINE_SPELLS = {"The Log": (1.95, 10.1), "Barbarian Barrel": (1.3, 4.5)}   # (half width, roll length) in tiles; lengths: ASSUMPTION (Log ~10-11)
NO_HIT_SPELLS = {"Goblin Barrel", "Graveyard", "Rage", "Clone", "Mirror", "Royal Delivery"}   # spawn / buff cards: not scored

# badge -> ground offset (reference px), the same table as advise.BODY_DY (tests/test_spell_targeting.py checks they agree)
BODY_DY = {"Skeletons": 10, "Goblins": 14, "Spear Goblins": 8, "Bats": 18, "Minions": 18, "Minion Horde": 18, "Fire Spirit": 10, "Ice Spirit": 10,
           "Electro Spirit": 10, "Heal Spirit": 10, "Wall Breakers": 12, "Skeleton Army": 10, "Goblin Gang": 12, "Archers": 18, "Bomber": 20,
           "Musketeer": 24, "Wizard": 24, "Ice Wizard": 24, "Electro Wizard": 24, "Witch": 26, "Princess": 22, "Dart Goblin": 14, "Firecracker": 20,
           "Valkyrie": 28, "Knight": 34, "Mini P.E.K.K.A": 32, "Hog Rider": 32, "Prince": 34, "Dark Prince": 32, "Bandit": 26, "Lumberjack": 28,
           "Mega Minion": 22, "Baby Dragon": 30, "Inferno Dragon": 30, "Giant": 38, "Golem": 40, "P.E.K.K.A": 40, "Royal Giant": 38, "Giant Skeleton": 40,
           "Mega Knight": 40, "Electro Giant": 40, "Goblin Giant": 38, "Balloon": 36, "Lava Hound": 36, "Royal Hogs": 20, "Battle Ram": 30}
BODY_DY_CLASS = {"light": 12, "medium": 22, "heavy": 34}
BODY_DY_UNKNOWN = 16


def body_dy(u: dict) -> float:
    t = u.get("type")
    if t in BODY_DY:
        return float(BODY_DY[t])
    c = u.get("coarse") if isinstance(u.get("coarse"), dict) else {}
    if c.get("hp_class") in BODY_DY_CLASS:
        return float(BODY_DY_CLASS[c["hp_class"]])
    if t:
        hp = cl.profile(t).hp or 0
        return 12.0 if hp < 400 else (34.0 if hp >= 1400 else 22.0)
    return float(BODY_DY_UNKNOWN)


def read_jsonl(p: Path) -> list:
    out = []
    try:
        with open(p, encoding="utf-8") as f:
            for line in f:
                try:
                    out.append(json.loads(line))
                except ValueError:
                    continue
    except OSError:
        pass
    return out


def tp(x: float, y: float) -> tuple:
    return x / T.TILE_W, y / T.ROW_PITCH


def radius_t(card: str) -> float:
    p = cl.profile(card)
    return float(p.radius or cl.DEFAULT_RADIUS)


def flight_s(card: str, x: float, y: float) -> float:
    if card in PROJECTILE_TPS:
        return math.dist(tp(*KING_XY), tp(x, y)) / PROJECTILE_TPS[card]
    return float(cl.TRAVEL_S.get(card, cl.DEFAULT_TRAVEL_S))


def is_damage_spell(card: str | None) -> bool:
    if not card or card in NO_HIT_SPELLS:
        return False
    p = cl.profile(card)
    return p.kind == "spell" and bool(p.hits_ground or p.hits_air)


# ---- unit tracks ---------------------------------------------------------------------------------------------------------------------------
class Tracks:
    """Enemy units of one match: tracks by track_id (interpolated), plus the raw frames for untracked rows."""

    def __init__(self, frames: list) -> None:
        self.frames = sorted(frames, key=lambda f: f[0])
        self.ft = [f[0] for f in self.frames]
        tr: dict = defaultdict(list)
        for t, us in self.frames:
            for u in us:
                if u.get("team") != "enemy" or not isinstance(u.get("x"), (int, float)):
                    continue
                if u.get("track_id") is not None and not u.get("stale"):
                    tr[u["track_id"]].append((t, u))
        self.tracks = {k: sorted(v, key=lambda a: a[0]) for k, v in tr.items()}
        self.ttype = {}
        for k, v in self.tracks.items():
            types = Counter(u.get("type") for _, u in v if u.get("type"))
            self.ttype[k] = types.most_common(1)[0][0] if types else None

    def frame_at(self, t: float, before: bool = False):
        if not self.frames:
            return []
        i = bisect.bisect_right(self.ft, t) - 1
        if before:
            return self.frames[i][1] if i >= 0 else []
        cands = [j for j in (i, i + 1) if 0 <= j < len(self.frames)]
        j = min(cands, key=lambda j: abs(self.ft[j] - t))
        return self.frames[j][1] if abs(self.ft[j] - t) <= ALIVE_SLACK_S else []

    def at(self, t: float, badge: bool = False) -> list:
        """[(x, y, unit)] ground positions (or badge positions) of the enemy units alive at time t."""
        out = []
        for k, v in self.tracks.items():
            if not (v[0][0] - 0.05 <= t <= v[-1][0] + ALIVE_SLACK_S):
                continue
            ts = [a[0] for a in v]
            i = bisect.bisect_right(ts, t) - 1
            if i < 0:
                u = v[0][1]
                x, y = u["x"], u["y"]
            elif i >= len(v) - 1:
                u = v[-1][1]
                x, y = u["x"], u["y"]
            else:
                (t0, a), (t1, b) = v[i], v[i + 1]
                f = 0.0 if t1 <= t0 else (t - t0) / (t1 - t0)
                x, y, u = a["x"] + f * (b["x"] - a["x"]), a["y"] + f * (b["y"] - a["y"]), b
            u = dict(u, type=u.get("type") or self.ttype.get(k))
            out.append((x, y + (0.0 if badge else body_dy(u)), u))
        for u in self.frame_at(t):
            if u.get("team") == "enemy" and u.get("track_id") is None and not u.get("stale") and isinstance(u.get("x"), (int, float)):
                out.append((u["x"], u["y"] + (0.0 if badge else body_dy(u)), u))
        return out


def unit_value(u: dict) -> float:
    t = u.get("type")
    if not t:
        return 1.0
    p = cl.profile(t)
    return float(p.cost) / max(1, int(p.count or 1))


def unit_flying(u: dict) -> bool | None:
    t = u.get("type")
    if t:
        return bool(cl.profile(t).flying)
    c = u.get("coarse") if isinstance(u.get("coarse"), dict) else {}
    return {"air": True, "ground": False}.get(c.get("air_ground"))


def _rect_dist(p: tuple, rect: tuple) -> float:
    c0, c1, r0, r1 = rect
    dx = max(c0 - 0.5 - p[0], 0.0, p[0] - (c1 + 0.5))
    dy = max(r0 - 0.5 - p[1], 0.0, p[1] - (r1 + 0.5))
    return math.hypot(dx, dy)


def score_cast(card: str, x: float, y: float, release_t: float, tracks: Tracks, towers_alive: dict, badge: bool = False) -> dict:
    """What a spell aimed at (x, y) and released at release_t hits (truth model in the module docstring)."""
    t_hit = release_t + flight_s(card, x, y)
    prof = cl.profile(card)
    units = tracks.at(t_hit, badge)
    hit, val = 0, 0.0
    c = tp(x, y)
    for ux, uy, u in units:
        fl = unit_flying(u)
        if fl is True and not prof.hits_air or fl is False and not prof.hits_ground:
            continue
        p = tp(ux, uy)
        if card in LINE_SPELLS:
            hw, ln = LINE_SPELLS[card]
            inside = abs(p[0] - c[0]) <= hw and c[1] - ln <= p[1] <= c[1] + 0.3
        else:
            inside = math.dist(c, p) <= radius_t(card)
        if inside:
            hit += 1
            val += unit_value(u)
    tower = False
    col, row = T.ref_to_tile(x, y)
    for name in ("enemy_left", "enemy_right", "enemy_king"):
        if not towers_alive.get(name, True):
            continue
        rect = T.TOWERS[name]
        if card in LINE_SPELLS:
            hw, ln = LINE_SPELLS[card]
            tower = tower or (rect[0] - 0.5 <= col + hw and col - hw <= rect[1] + 0.5 and row - ln <= rect[3] + 0.5 and rect[2] - 0.5 <= row + 0.3)
        elif _rect_dist((col, row), rect) <= radius_t(card):
            tower = True
    return {"card": card, "x": x, "y": y, "t_hit": t_hit, "units": hit, "value": val, "tower": tower, "miss": hit == 0 and not tower,
            "alive_n": len(units)}


def towers_alive_at(rows: list, t: float) -> dict:
    """Which enemy towers stand at time t. Destroyed = from the start of the LAST run of 'destroyed' readings (towers_src 'destroyed', or bar None
    with 0 hp) that no later reading contradicts: towers never come back, and the recorder does flag a live tower 'destroyed' for seconds
    (20261127-112603_m1: right tower 'destroyed' 108.2-112.4 s, then read again at 696 hp)."""
    out = {"enemy_left": True, "enemy_right": True, "enemy_king": True}
    for k in ("enemy_left", "enemy_right"):
        dead_from = None
        for r in rows:
            src = (r.get("towers_src") or {}).get(k)
            fr = (r.get("towers") or {}).get(k)
            ab = (r.get("towers_abs") or {}).get(k)
            if src == "destroyed" or (fr is None and ab == 0):
                if dead_from is None:
                    dead_from = r["t"]
            elif fr is not None or (isinstance(ab, (int, float)) and ab > 0):
                dead_from = None
        if dead_from is not None and t >= dead_from:
            out[k] = False
    return out


# ---- data loading --------------------------------------------------------------------------------------------------------------------------
def raw_matches(state_dir: Path) -> dict:
    """(run, match) -> {'frames': [(t, units)], 'rows': timeline rows} from the live state/*.jsonl files (every run, archived or not)."""
    out: dict = defaultdict(lambda: {"frames": [], "rows": []})
    for r in read_jsonl(state_dir / "units.jsonl"):
        out[(r.get("run"), r.get("match"))]["frames"].append((r["t"], r.get("units") or []))
    for r in read_jsonl(state_dir / "timeline.jsonl"):
        out[(r.get("run"), r.get("match"))]["rows"].append(r)
    for v in out.values():
        v["rows"].sort(key=lambda r: r["t"])
    return out


def live_casts(state_dir: Path) -> list:
    """Every non-dry-run spell drag in exec_log.jsonl with its recovered reference target and match time."""
    idx = read_jsonl(state_dir / "matches" / "index.jsonl")
    batches = [d for d in read_jsonl(state_dir / "exec_log.jsonl") if d.get("event") == "batch" and not d.get("dry_run")]

    def match_of(w):
        for i in idx:
            if i["wall_start"] - 1 <= w <= i["wall_start"] + i["duration_s"] + 3:
                return i
        return None
    spacing: dict = defaultdict(lambda: defaultdict(list))
    for d in batches:
        i = match_of(d["wall"])
        if i:
            for p in d["plays"]:
                spacing[i["name"].rsplit("_m", 1)[0]][p["slot"]].append(p["from"][0])
    kx = {}
    for run, by in spacing.items():
        med = {s: statistics.median(v) for s, v in by.items()}
        ss = sorted(med)
        if len(ss) >= 2:
            kx[run] = (med[ss[-1]] - med[ss[0]]) / ((SLOT_X[ss[-1]] - SLOT_X[ss[0]]) * STD_SX)
    out = []
    for d in batches:
        i = match_of(d["wall"])
        if not i:
            continue
        run, mt = i["name"].rsplit("_m", 1)
        n = len(d["plays"])
        for k, p in enumerate(d["plays"]):
            if not is_damage_spell(p.get("card")) or run not in kx or not (1060 <= p["from"][1] <= 1110):
                continue
            x = SLOT_X[p["slot"]] + (p["to"][0] - p["from"][0]) / (STD_SX * kx[run])
            y = p["to"][1] / STD_SY
            rel = d["wall"] - i["wall_start"] - (n - 1 - k) * 0.45
            why = p.get("why") or ""
            out.append({"run": run, "match": int(mt), "t": rel, "card": p["card"], "x": x, "y": y, "why": why, "kind": cast_kind(why)})
    return out


def cast_kind(why: str) -> str:
    w = why.lower()
    if "tower" in w and ("override" in w or "enemy left tower" in w or "enemy right tower" in w or "tiebreak" in w or "chips the weak" in w):
        return "tower"
    if "clumped on their side" in w:
        return "offence"
    return "defence"


def load_module(path: Path, name: str, cl_path: Path | None = None):
    """An advise.py copy as module `name`, importing `cl_path` (a cardlogic.py copy) as its cardlogic when given."""
    saved = sys.modules.get("cardlogic")
    try:
        if cl_path is not None:
            spec = importlib.util.spec_from_file_location(name + "_cl", cl_path)
            clm = importlib.util.module_from_spec(spec)
            sys.modules[name + "_cl"] = clm
            spec.loader.exec_module(clm)
            sys.modules["cardlogic"] = clm
        spec = importlib.util.spec_from_file_location(name, path)
        mod = importlib.util.module_from_spec(spec)
        sys.modules[name] = mod
        spec.loader.exec_module(mod)
        return mod
    finally:
        if saved is not None:
            sys.modules["cardlogic"] = saved


# ---- re-aiming at the live cast moments ----------------------------------------------------------------------------------------------------
def reaim(mod, cast: dict, tracks: Tracks, cards: dict, lead_s: float = RELEASE_LAG_S):
    """Where version `mod` aims the cast's spell at the moment it was decided (frame at release - RELEASE_LAG_S), or None when its planner finds
    no target. Defence: the lane group (y >= ARROW_Y); offence: their half (100 <= y < ARROW_Y); tower: the tower aim of that version."""
    t_dec = cast["t"] - RELEASE_LAG_S
    en = [u for u in tracks.frame_at(t_dec, before=True) if u.get("team") == "enemy" and not u.get("stale") and isinstance(u.get("x"), (int, float))
          and not (hasattr(mod, "is_ghost") and mod.is_ghost(u))]
    lane = "left" if cast["x"] < T.CENTRE_X else "right"
    card = cast["card"]
    if cast["kind"] == "tower":
        if hasattr(mod, "aim_tower_spell"):
            a = mod.aim_tower_spell(card, lane, en, lead_s)
            return (a["x"], a["y"]) if a else None
        return tuple(mod.ENEMY_TOWER_XY[lane])
    if cast["kind"] == "offence":
        units = [u for u in en if 100 <= u["y"] < ARROW_Y]
    else:
        units = [u for u in en if u["y"] >= ARROW_Y and (("left" if u["x"] < T.CENTRE_X else "right") == lane)]
        if hasattr(mod, "spell_pool"):
            units = mod.spell_pool(units, en, card)
    if not units:
        return None
    if card in mod.SPELLS:
        pl = mod.plan_spell(card, units, cards, lead_s)
    else:
        pl = mod.cl.plan_spell(card, units, lead_s, getattr(mod, "predict_ground", mod.predict), None)
    return (pl["x"], pl["y"]) if pl else None


# ---- replays -------------------------------------------------------------------------------------------------------------------------------
class _Capture:
    """Wraps an advise module: records every advise() answer by state time so the replay's plays can be matched to their targets."""

    def __init__(self, mod) -> None:
        self.mod, self.out = mod, {}

    def __getattr__(self, k):
        return getattr(self.mod, k)

    def advise(self, state, kb, scale, memory=None):
        o = self.mod.advise(state, kb, scale, memory)
        self.out[round(float(state.get("t") or 0), 3)] = o
        return o


def sim_casts(mod, kb: dict, state_dir: Path) -> list:
    import sim_round7 as s7
    import sim_compare as sc
    res = []
    for name, m in s7.all_matches(state_dir):
        cap = _Capture(mod)
        r = s7.run(cap, m, kb, sc.model_snapshots(m, kb))
        frames = [(t, us) for t, us in m["units"].items()]
        tracks = Tracks(frames)
        for p in r["plays"]:
            if not is_damage_spell(p["card"]):
                continue
            o = cap.out.get(round(p["t"], 3)) or {}
            q = next((q for q in o.get("plan") or [] if q.get("card") == p["card"]), None)
            if q is None or not q.get("to_ref"):
                continue
            x, y = q["to_ref"]
            res.append({"match": name, "t": p["t"] + RELEASE_LAG_S, "card": p["card"], "x": float(x), "y": float(y), "why": p["why"],
                        "kind": cast_kind(p["why"]), "rule": p.get("rule"), "_tracks": tracks, "_rows": m["rows"]})
    return res


# ---- tables --------------------------------------------------------------------------------------------------------------------------------
def summarise(scored: list) -> dict:
    n = len(scored)
    if not n:
        return {"n": 0}
    return {"n": n, "units": sum(s["units"] for s in scored), "units_mean": sum(s["units"] for s in scored) / n,
            "value": sum(s["value"] for s in scored), "tower": sum(1 for s in scored if s["tower"]),
            "miss": sum(1 for s in scored if s["miss"]), "miss_pct": sum(1 for s in scored if s["miss"]) / n,
            "one_two": sum(1 for s in scored if 1 <= s["units"] <= 2 and not s["tower"])}


def table(rows: list, title: str) -> list:
    lines = [f"### {title}", "", "| version | casts | units hit (mean) | elixir value hit | tower hit | misses (0 units, no tower) | 1-2 units only |",
             "|---|---|---|---|---|---|---|"]
    for name, s in rows:
        if not s.get("n"):
            lines.append(f"| {name} | 0 | - | - | - | - | - |")
            continue
        lines.append(f"| {name} | {s['n']} | {s['units']} ({s['units_mean']:.2f}) | {s['value']:.1f} | {s['tower']} | {s['miss']} ({s['miss_pct']:.0%}) | {s['one_two']} |")
    return lines + [""]


def by_key(scored: list, key) -> dict:
    out: dict = defaultdict(list)
    for s in scored:
        out[key(s)].append(s)
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["live", "moments", "sim"])
    ap.add_argument("--state", type=Path, default=ROOT / "state")
    ap.add_argument("--before", type=Path, default=None, help="advise.py copy for the 'before' column (moments / sim)")
    ap.add_argument("--before-cl", type=Path, default=None, help="cardlogic.py copy the 'before' advise imports")
    ap.add_argument("--after", type=Path, default=ROOT / "advise.py")
    ap.add_argument("--after-cl", type=Path, default=None)
    ap.add_argument("--badge", action="store_true", help="score on badge positions (no badge -> ground offset)")
    ap.add_argument("--md", type=Path, default=None)
    a = ap.parse_args()
    kb = json.loads((ROOT / "cards.json").read_text(encoding="utf-8"))
    lines = [f"Spell audit ({a.mode}); truth on {'badge' if a.badge else 'ground (badge + body_dy)'} positions; see tools/audit_spells.py for the model.", ""]
    if a.mode in ("live", "moments"):
        casts = live_casts(a.state)
        raw = raw_matches(a.state)
        trk = {}
        for c in casts:
            k = (c["run"], c["match"])
            if k not in trk:
                trk[k] = Tracks(raw[k]["frames"]) if k in raw else None
        casts = [c for c in casts if trk.get((c["run"], c["match"])) is not None]
        for c in casts:      # a tower spell at a tower already destroyed (round 9 fixed these: towers_src 'destroyed' is never a target any more)
            lane_ = "left" if c["x"] < T.CENTRE_X else "right"
            c["rubble"] = c["kind"] == "tower" and not towers_alive_at(raw[(c["run"], c["match"])]["rows"], c["t"]).get("enemy_" + lane_, True)
        if a.mode == "live":
            scored = [dict(score_cast(c["card"], c["x"], c["y"], c["t"], trk[(c["run"], c["match"])],
                                      towers_alive_at(raw[(c["run"], c["match"])]["rows"], c["t"]), a.badge), kind=c["kind"]) for c in casts]
            lines += table([("live (as cast)", summarise(scored))], "Every live spell cast")
            for k, v in sorted(by_key(scored, lambda s: (s["card"], s["kind"])).items()):
                lines += table([("live", summarise(v))], f"{k[0]} / {k[1]}")
            ignore = [s for s in scored if s["alive_n"] == 0]
            lines.append(f"Tower spells cast at an already destroyed tower (rubble; fixed in round 9): {sum(1 for c in casts if c['rubble'])}")
            lines.append(f"Casts with no enemy unit alive anywhere at impact (ghost targets or a spell after the push died): {len(ignore)}")
        else:
            vers = []
            if a.before:
                vers.append(("before", load_module(a.before, "advise_before", a.before_cl)))
            vers.append(("after", load_module(a.after, "advise_after", a.after_cl)))
            cols: dict = {"live (as cast)": []}
            for nm, _ in vers:
                cols[nm] = []
            recon = []
            lines.append(f"Excluded: {sum(1 for c in casts if c['rubble'])} tower spells cast into rubble (round 9 already stops those; no version would cast them).")
            casts = [c for c in casts if not c["rubble"]]
            for c in casts:
                k = (c["run"], c["match"])
                ta = towers_alive_at(raw[k]["rows"], c["t"])
                cols["live (as cast)"].append(dict(score_cast(c["card"], c["x"], c["y"], c["t"], trk[k], ta, a.badge), kind=c["kind"]))
                for nm, mod in vers:
                    aim = reaim(mod, c, trk[k], kb["cards"])
                    if aim is None:
                        cols[nm].append({"card": c["card"], "kind": c["kind"], "units": 0, "value": 0.0, "tower": False, "miss": True, "none": True, "alive_n": 0})
                        continue
                    if nm == "before":
                        recon.append(math.dist(aim, (c["x"], c["y"])))
                    cols[nm].append(dict(score_cast(c["card"], aim[0], aim[1], c["t"], trk[k], ta, a.badge), kind=c["kind"]))
            lines += table([(nm, summarise(v)) for nm, v in cols.items()], f"The {len(casts)} live cast moments, re-aimed (same moment, same release time)")
            for kind in ("defence", "offence", "tower"):
                lines += table([(nm, summarise([s for s in v if s["kind"] == kind])) for nm, v in cols.items()], f"kind: {kind}")
            if recon:
                lines.append(f"Reconstruction check: the 'before' re-aim lands {statistics.median(recon):.1f} px (median) from the live drag target "
                             f"(p75 {statistics.quantiles(recon, n=4)[2]:.1f} px, n {len(recon)}); the live velocities came from play.MotionTracker, the replay's from the recorder.")
            nn = {nm: sum(1 for s in v if s.get("none")) for nm, v in cols.items() if nm != "live (as cast)"}
            lines.append(f"Moments where a version's planner found no target (scored as a miss): {nn}")
    else:
        vers = []
        if a.before:
            vers.append(("before", load_module(a.before, "advise_before", a.before_cl)))
        vers.append(("after", load_module(a.after, "advise_after", a.after_cl)))
        rows_ = []
        per = {}
        for nm, mod in vers:
            casts = sim_casts(mod, kb, a.state)
            sc_ = [dict(score_cast(c["card"], c["x"], c["y"], c["t"], c["_tracks"], towers_alive_at(c["_rows"], c["t"]), a.badge), kind=c["kind"])
                   for c in casts]
            per[nm] = sc_
            rows_.append((nm, summarise(sc_)))
        lines += table(rows_, "Full replays (tools/sim_round7.py): every spell each version casts")
        cards_ = sorted({s["card"] for v in per.values() for s in v})
        for cd in cards_:
            for kind in ("defence", "offence", "tower"):
                rr = [(nm, summarise([s for s in v if s["card"] == cd and s["kind"] == kind])) for nm, v in per.items()]
                if any(r[1].get("n") for r in rr):
                    lines += table(rr, f"{cd} / {kind}")
    text = "\n".join(lines) + "\n"
    print(text)
    if a.md:
        a.md.write_text(text, encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
