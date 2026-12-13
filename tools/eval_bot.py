"""Offline, reproducible benchmark of the advisor (advise.advise) on archived matches.

    python tools/eval_bot.py                         # score the current advisor
    python tools/eval_bot.py --compare state/backups/20261208-i   # backup copy (partial file set) vs current code
    python tools/eval_bot.py --check-determinism     # run the current advisor twice and count differing decisions
    options: --until NAME (pin the archive: ignore newer match folders), --matches N (most recent N bot matches, default 150), --every S (decision spacing, default 1.0 s),
             --workers K (default 8), --json OUT (write the full result), --archive DIR (default state/), --quiet

How it works
  1. Decision states are rebuilt from the archive (state/matches/<pile>/<match>/{summary,timeline,units,events}.jsonl): every --every s of
     each match the recorder state is re-assembled (elixir, towers, hp loss rate, units, hand rebuilt from card_drawn / card_played,
     opponent elixir estimate from enemy_deploy). Our real plays (with lane) come from state/exec_log.jsonl(.old), mapped onto the match clock
     the way tools/brain_data.py does it.
  2. Each advisor version runs in its own subprocess (open loop, memory kept over a match, fresh per match) with every runtime input pinned:
     PYTHONHASHSEED=0 (set iteration order of card names), random / numpy seeds, time.time() returns the state's own wall clock,
     state['wall'] is set, and state['draft_deck'] = None so advise.load_draft_deck never reads state/draft_deck.json (its binding used the
     wall clock at replay time and the file's mtime, and its module cache stays bound to the first match key it saw). Measured 2026-12: two
     pinned runs differ in 0 of 27.6k decisions, and so does a run with another hash seed. Advisor code and data files edited between two runs
     (other agents work on them) also change decisions: each run prints an "advisor inputs digest" of everything the advisor reads.
     The archive grows while the bot plays: --until pins the match set.
  3. Evidence is measured from the same archive, independent of the advisor under test:
       matchup table   tower damage per push (enemy tracks crossing the river, per lane within 4 s, <= 3 units) by attacker x our first
                       card in that lane within -1..+3 s ('(none)' = no card), as in adv_defense.py D5
       spell values    expected kill value: per unit type in the blast, the measured kill rate of that spell in our archived casts (track gone 0.3-2.5 s after, net of the control rate of enemy units outside the blast) x the unit's elixir share; cardstats damage vs hp where unmeasured
       outcomes        net tower damage (dealt - taken) in the next 12 s after each real decision, per board key
  Sub-scores (0-100, higher is better):
       defence   per push with a measured row: (worst - chosen) / (worst - best) among affordable measured options
       spell     casts whose expected kill value reaches the median of the bot's archived casts of that spell (good) vs missed casts (an
                 affordable spell could reach the 75th percentile and none is cast): F1 x 100 (no archived bar: cost / cost + 1)
       hold_hit  share of 'our tower is losing hp, a card is affordable' states where the advisor plays
       cap       share of elixir >= 9.8 states where the advisor plays
       dead      100 x (1 - mean share of the hand cards a match showed that the advisor never put in a plan)
       outcome   where the advisor's choice differs from the bot's real choice and both have >= 3 similar logged boards: share where the
                 advisor's choice had the better or equal mean measured outcome
  summary = mean of the sub-scores that have data.
"""
from __future__ import annotations

import argparse
import bisect
import hashlib
import json
import math
import os
import shutil
import subprocess
import sys
import tempfile
import time
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
THIS = Path(__file__).resolve()

TOWERS = ("your_left", "your_right", "enemy_left", "enemy_right")
CAP_EL = 9.8
RIVER_ROW = 16.0                 # tile row: an enemy at or past it is on our half
OUR_HALF_MAX_ROW = 30.0
LANE_COL = 9.0                   # tile col: < 9 left lane
PUSH_GROUP_S = 4.0
PUSH_MAX_UNITS = 3
PUSH_AFTER_S = 20.0
ANSWER_WINDOW = (-1.0, 3.0)
MIN_ROW_N = 4
OUTCOME_H = 12.0
OUTCOME_MIN_N = 3
HIT_LOSS_HP = 120.0              # 'tower being hit': at least this many hp lost in the next 3 s
SPELL_RADIUS_FALLBACK = {"Arrows": 4.0, "Zap": 2.5, "Fireball": 2.5, "Poison": 3.5, "Rocket": 2.0, "Giant Snowball": 2.5,
                         "Earthquake": 3.5, "Lightning": 3.5, "Tornado": 5.5, "Freeze": 3.0, "Royal Delivery": 3.0}
LINE_SPELLS = {"The Log": (3.9, 11.1), "Barbarian Barrel": (2.6, 6.5)}   # (width tiles, length tiles)
EXCLUDE_DATA_DIRS = {"card_art", "raw", "screens", "screens_deck", "screens_draft", "unit_sprites", "unit_svm", "collection_templates",
                     "audit", "research", "result_digits"}
WIN = {"left": 0, "top": 0, "width": 524, "height": 868, "screen_w": 524, "screen_h": 868}


# ----------------------------------------------------------------------------------------------------------------------------- io helpers
def read_jsonl(p: Path) -> list:
    rows = []
    try:
        with open(p, encoding="utf-8", errors="ignore") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    rows.append(json.loads(line))
                except ValueError:
                    pass
    except OSError:
        pass
    return rows


def num(v):
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) else None


# ----------------------------------------------------------------------------------------------------------------------- geometry / data
_T = []


def ref_tile(x: float, y: float) -> tuple:
    if not _T:
        if str(ROOT) not in sys.path:
            sys.path.append(str(ROOT))
        from clash_recorder import tiles as T
        _T.append(T.ref_to_tile)
    return _T[0](float(x), float(y))


def lane_of_ref(x: float, y: float) -> str:
    return "left" if ref_tile(x, y)[0] < LANE_COL else "right"


class Stats:
    """Card costs, hp, damage from clash_recorder.cardstats (+ cards.json costs); our levels from data/account_levels.json, enemy level 4."""

    def __init__(self, root: Path):
        sys.path.insert(0, str(root))
        self.kb = json.loads((root / "cards.json").read_text(encoding="utf-8"))
        try:
            from clash_recorder import cardstats as cs
            cs.load()
            self.cs = cs
        except Exception:       # noqa: BLE001
            self.cs = None
        try:
            acct = json.loads((root / "data" / "account_levels.json").read_text(encoding="utf-8"))
            self.levels, self.enemy_level = acct.get("levels") or {}, int(acct.get("enemy_level_default", 4))
        except (OSError, ValueError):
            self.levels, self.enemy_level = {}, 4

    def cost(self, name):
        if not name:
            return None
        c = (self.kb.get("cards", {}).get(name) or {}).get("cost")
        if c is None and self.cs is not None:
            try:
                c = self.cs.cost(name)
            except Exception:   # noqa: BLE001
                c = None
        return float(c) if isinstance(c, (int, float)) else None

    def is_spell(self, name) -> bool:
        if not name:
            return False
        if (self.kb.get("cards", {}).get(name) or {}).get("kind") == "spell":
            return True
        rec = self._card(name)
        return bool(rec and rec.get("type") == "spell")

    def _card(self, name):
        if self.cs is None:
            return None
        try:
            return self.cs.card(name)
        except Exception:       # noqa: BLE001
            return None

    def spell_damage(self, name):
        lvl = int(self.levels.get(name) or 4)
        if self.cs is not None:
            try:
                d = self.cs.damage(name, lvl)
                if d:
                    return float(d)
            except Exception:   # noqa: BLE001
                pass
        return None

    def spell_radius(self, name):
        rec = self._card(name) or {}
        r = num(((rec.get("spell") or {}).get("radius_tiles")))
        fb = SPELL_RADIUS_FALLBACK.get(name)
        if fb is not None and (r is None or r < fb):
            return fb
        return r or 2.5

    def unit_hp(self, name):
        if self.cs is None or not name:
            return None
        try:
            h = self.cs.hp(name, self.enemy_level)
            return float(h) if h else None
        except Exception:       # noqa: BLE001
            return None

    def unit_value(self, name):
        """Elixir one unit of this card is worth (card cost / number of units)."""
        c = self.cost(name)
        if c is None:
            return 1.0
        n = 1
        if self.cs is not None:
            try:
                n = int(self.cs.count(name) or 1)
            except Exception:   # noqa: BLE001
                n = 1
        return c / max(1, n)


# --------------------------------------------------------------------------------------------------------------- exec log (our real plays)
def load_exec_plays(state_dir: Path) -> tuple:
    plays = []
    for name in ("exec_log.jsonl.old", "exec_log.jsonl"):
        for e in read_jsonl(state_dir / name):
            if e.get("event") == "batch" and e.get("result") == "played" and not e.get("dry_run") and isinstance(e.get("wall"), (int, float)):
                for p in e.get("plays") or []:
                    if isinstance(p.get("from"), list) and isinstance(p.get("to"), list) and len(p["from"]) == 2 and len(p["to"]) == 2:
                        plays.append((float(e["wall"]), p))
    plays.sort(key=lambda r: r[0])
    return [w for w, _ in plays], [p for _, p in plays]


def _slot_geometry():
    """Hand slot centres / y in reference px, read from advise.py's source text (no import: the advisor under test is never loaded here)."""
    import re
    src = (ROOT / "advise.py").read_text(encoding="utf-8", errors="ignore")
    xs = re.search(r"^SLOT_CENTERS_X\s*=\s*[\[(]([^\])]*)[\])]", src, re.M)
    y = re.search(r"^SLOT_Y\s*=\s*([0-9.]+)", src, re.M)
    if xs and y:
        try:
            return [float(v) for v in xs.group(1).split(",") if v.strip()], float(y.group(1))
        except ValueError:
            pass
    return [151.0, 242.0, 333.0, 424.0], 790.0


def window_fit(plays: list, slot_x: list, slot_y: float):
    xs = [(slot_x[p["slot"]], p["from"][0], p["from"][1]) for p in plays if isinstance(p.get("slot"), int) and 0 <= p["slot"] < len(slot_x)]
    if len({r[0] for r in xs}) < 2:
        return None
    n = len(xs)
    mx = sum(r[0] for r in xs) / n
    my = sum(r[1] for r in xs) / n
    sxx = sum((r[0] - mx) ** 2 for r in xs)
    if sxx <= 0:
        return None
    s = sum((r[0] - mx) * (r[1] - my) for r in xs) / sxx
    left = my - s * mx
    if not 0.5 <= s <= 4.0:
        return None
    ys = sorted(r[2] for r in xs)
    top = ys[len(ys) // 2] - s * slot_y
    return left, top, s


# --------------------------------------------------------------------------------------------------------------------- archive -> matches
def tower_series(rows: list, key: str) -> list:
    vals = []
    for r in rows:
        v = (r.get("towers_abs") or {}).get(key)
        src = (r.get("towers_src") or {}).get(key)
        if src == "destroyed":
            v = 0.0
        if not isinstance(v, (int, float)):
            continue
        vals.append((float(r["t"]), float(v)))
    out = []
    for i in range(len(vals)):
        w = sorted(x[1] for x in vals[max(0, i - 2): i + 3])
        out.append((vals[i][0], w[len(w) // 2]))
    return out


def series_loss(series: list, ts: list, t0: float, t1: float) -> float:
    """hp lost between t0 and t1: value at t0 minus the lowest smoothed value in (t0, t1]."""
    if not series:
        return 0.0
    i0 = bisect.bisect_right(ts, t0) - 1
    i1 = bisect.bisect_right(ts, t1)
    if i0 < 0:
        i0 = 0
    seg = [v for _, v in series[i0 + 1:i1]]
    if not seg:
        return 0.0
    return max(0.0, series[i0][1] - min(seg))


class Match:
    def __init__(self, mdir: Path, stats: Stats, walls: list, plays: list, slot_geo: tuple):
        self.dir = mdir
        self.name = mdir.name
        self.ok = False
        try:
            self.summ = json.loads((mdir / "summary.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        self.tl = [r for r in read_jsonl(mdir / "timeline.jsonl") if isinstance(r.get("t"), (int, float))]
        self.un = [r for r in read_jsonl(mdir / "units.jsonl") if isinstance(r.get("t"), (int, float)) and isinstance(r.get("units"), list)]
        self.ev = read_jsonl(mdir / "events.jsonl")
        if len(self.tl) < 40 or len(self.un) < 40 or not any(r.get("towers_abs") for r in self.tl):
            return
        self.tt = [float(r["t"]) for r in self.tl]
        self.ut = [float(r["t"]) for r in self.un]
        self.series = {k: tower_series(self.tl, k) for k in TOWERS}
        self.sts = {k: [t for t, _ in self.series[k]] for k in TOWERS}
        self.t_end = self.tt[-1]
        w0, w1 = num(self.summ.get("wall_start")), num(self.summ.get("wall_end"))
        self.w0 = w0 or 0.0
        self.our_plays = self._our_plays(stats, walls, plays, slot_geo, w0, w1)
        self.ev_plays = sorted((float(e["t"]), e.get("card") or "", e.get("slot") if isinstance(e.get("slot"), int) else -1) for e in self.ev
                               if e.get("type") == "card_played" and isinstance(e.get("t"), (int, float)))
        self.ev_t = [p[0] for p in self.ev_plays]
        self.deploys = sorted((e for e in self.ev if e.get("type") == "enemy_deploy" and isinstance(e.get("t"), (int, float))), key=lambda e: e["t"])
        self.hand_seq = sorted((float(e["t"]), e["type"], e["slot"], e.get("card") or "") for e in self.ev
                               if e.get("type") in ("card_drawn", "card_played", "card_replaced") and isinstance(e.get("t"), (int, float))
                               and isinstance(e.get("slot"), int))
        self.ok = True

    # our plays with lane, on the match clock
    def _our_plays(self, stats, walls, plays, slot_geo, w0, w1) -> list:
        if w0 is None or w1 is None:
            return []
        a0, a1 = bisect.bisect_left(walls, w0), bisect.bisect_right(walls, w1)
        mine, mine_w = plays[a0:a1], walls[a0:a1]
        fit = window_fit(mine, *slot_geo) if len(mine) >= 4 else None
        if fit is None:
            return []
        left, top, s = fit
        ev_plays = [(float(e["t"]), e.get("card")) for e in self.ev if e.get("type") == "card_played" and isinstance(e.get("t"), (int, float))]
        offs = []
        for w, p in zip(mine_w, mine):
            cand = [t for t, c in ev_plays if c == p.get("card") and abs(t - (w - w0)) <= 6.0]
            if cand:
                offs.append(min(cand, key=lambda t: abs(t - (w - w0))) - (w - w0))
        offs.sort()
        off = offs[len(offs) // 2] if offs else 0.0
        out = []
        for w, p in zip(mine_w, mine):
            x, y = (p["to"][0] - left) / s, (p["to"][1] - top) / s
            if not (-20 <= x <= 544 and 0 <= y <= 868):
                continue
            out.append({"t": round(w - w0 + off, 2), "card": p.get("card"), "lane": lane_of_ref(x, y), "x": round(x, 1), "y": round(y, 1)})
        return out

    def hand(self, t: float, stats: Stats) -> list:
        out = []
        for slot in range(4):
            last, drawn_name, nxt = None, None, None
            for te, typ, s_, c in self.hand_seq:
                if s_ != slot:
                    continue
                if te <= t:
                    last = typ
                    drawn_name = c if typ != "card_played" else None
                elif typ == "card_played":
                    nxt = c
                    break
            if last == "card_played":
                out.append({"slot": slot, "state": "empty"})
                continue
            name = nxt or drawn_name
            if last is None and not name:
                out.append({"slot": slot, "state": "empty"})
                continue
            h = {"slot": slot, "state": "card"}
            if name:
                h.update({"card": name, "cost": stats.cost(name), "name_conf": 1.0})
            out.append(h)
        return out

    def opponent(self, t: float) -> dict:
        mid, last = 5.0, 0.0
        seen = []
        n = 0
        for d in self.deploys:
            if d["t"] > t:
                break
            rate = 1 / 1.4 if d["t"] >= 120 else 1 / 2.8
            mid = min(10.0, mid + (d["t"] - last) * rate)
            last = d["t"]
            mid = max(0.0, mid - float(d.get("assumed_cost") or 4.0))
            n += 1
            for ty in d.get("types") or []:
                if ty and ty not in seen:
                    seen.append(ty)
        rate = 1 / 1.4 if t >= 120 else 1 / 2.8
        mid = min(10.0, mid + (t - last) * rate)
        return {"elixir_est": round(mid, 2), "deploys_seen": n, "seen": sorted(seen), "deck": {"order": sorted(seen), "plays_until": {}}}

    def state(self, t: float, stats: Stats):
        i, j = bisect.bisect_right(self.tt, t) - 1, bisect.bisect_right(self.ut, t) - 1
        if i < 0 or j < 0 or t - self.tt[i] > 1.5 or t - self.ut[j] > 1.5:
            return None
        r, u = self.tl[i], self.un[j]
        el = num(r.get("elixir"))
        if el is None or not r.get("towers_abs"):
            return None
        units = u.get("units") or []
        gt = num(r.get("game_t"))
        st = {"status": "ok", "in_match": True, "run": self.summ.get("run"), "match": self.summ.get("match"), "t": round(t, 2),
              "wall": round(self.w0 + t, 3), "elixir": round(el, 3), "elixir_whole": round(el, 3), "window": dict(WIN),
              "hand": self.hand(t, stats), "towers": r.get("towers") or {}, "towers_abs": r.get("towers_abs") or {},
              "tower_hp_abs": r.get("towers_abs") or {}, "towers_src": r.get("towers_src") or {}, "towers_raw": r.get("towers_raw") or {},
              "towers_max": r.get("towers_max") or {}, "hp_loss_rate": r.get("hp_loss_rate") or {}, "towers_hidden": r.get("towers_hidden") or {},
              "enemy_units": [x for x in units if x.get("team") == "enemy"], "friendly_units": [x for x in units if x.get("team") == "friendly"],
              "opponent": self.opponent(t), "age_s": 0.1, "drag_s": 0.4, "hud_covered": False, "draft_deck": None}
        if gt is not None:
            st["game_t"] = gt
            st["clock"] = {"game_t": gt, "src": "replay"}
        return st

    def loss(self, key: str, t0: float, t1: float) -> float:
        return series_loss(self.series[key], self.sts[key], t0, t1)

    def actual_choice(self, t: float, every: float) -> str:
        """What the bot really did right after t: the card of the first card_played in (t, t + every], else HOLD."""
        k = bisect.bisect_right(self.ev_plays, (t, "￿", 99))
        if k < len(self.ev_plays) and self.ev_plays[k][0] <= t + every:
            return self.ev_plays[k][1] or "?"
        return "HOLD"

    def net_outcome(self, t: float, h: float = OUTCOME_H) -> float | None:
        if t + h > self.t_end:
            return None
        dealt = self.loss("enemy_left", t, t + h) + self.loss("enemy_right", t, t + h)
        taken = self.loss("your_left", t, t + h) + self.loss("your_right", t, t + h)
        return dealt - taken

    def spell_observations(self, stats: Stats) -> list:
        """Our real spell casts: (spell, [(unit type or ?, killed)]) for the enemy units in the blast at the cast."""
        out = []
        for q in self.our_plays:
            if not stats.is_spell(q["card"]):
                continue
            j = bisect.bisect_right(self.ut, q["t"]) - 1
            if j < 0 or q["t"] - self.ut[j] > 1.0:
                continue
            hits = units_in_spell(stats, q["card"], q["x"], q["y"], [u for u in self.un[j]["units"] if u.get("team") == "enemy"])
            k0, k1 = bisect.bisect_left(self.ut, q["t"] + SPELL_DEATH_S[0]), bisect.bisect_right(self.ut, q["t"] + SPELL_DEATH_S[1])
            if k1 >= len(self.ut):
                continue
            later = {u.get("track_id") for r in self.un[k1 - 1:k1 + 1] for u in r["units"] if not u.get("stale")}
            ids = {id(u) for u in hits}
            ctrl = [u for u in self.un[j]["units"] if u.get("team") == "enemy" and not u.get("stale") and id(u) not in ids]
            out.append((q["card"], [(u.get("type") or "?", u.get("track_id") not in later, True) for u in hits if u.get("track_id") is not None]
                        + [(u.get("type") or "?", u.get("track_id") not in later, False) for u in ctrl if u.get("track_id") is not None]))
        return out

    # pushes: enemy tracks crossing the river, grouped per lane
    def pushes(self) -> list:
        first = {}
        for r in self.un:
            for x in r["units"]:
                if x.get("team") != "enemy" or x.get("stale") or not isinstance(x.get("x"), (int, float)) or not isinstance(x.get("y"), (int, float)):
                    continue
                tid = x.get("track_id")
                if tid is None or tid in first:
                    continue
                col, row = ref_tile(x["x"], x["y"])
                if RIVER_ROW <= row <= OUR_HALF_MAX_ROW:
                    first[tid] = (float(r["t"]), "left" if col < LANE_COL else "right", x.get("type") or "")
        out = []
        for lane in ("left", "right"):
            cr = sorted(v for v in first.values() if v[1] == lane)
            grp = []
            for c in cr + [None]:
                if c is not None and grp and c[0] - grp[0][0] <= PUSH_GROUP_S:
                    grp.append(c)
                    continue
                if grp:
                    out.append(self._push(grp, lane))
                grp = [c] if c is not None else []
        return [p for p in out if p]

    def _push(self, grp, lane):
        if len(grp) > PUSH_MAX_UNITS:
            return None
        types = Counter(g[2] for g in grp if g[2])
        if not types:
            return None
        attacker = sorted(types.items(), key=lambda kv: (-kv[1], kv[0]))[0][0]
        t0, t1 = grp[0][0], grp[-1][0]
        if t1 + PUSH_AFTER_S > self.t_end + 0.5:
            return None
        key = "your_" + lane
        return {"t0": t0, "t1": t1, "lane": lane, "attacker": attacker, "dmg": self.loss(key, t0, t1 + PUSH_AFTER_S)}


def list_matches(archive: Path) -> list:
    return sorted((d for d in archive.glob("matches/*/*") if d.is_dir()), key=lambda d: (d.name, d.parent.name))


# ------------------------------------------------------------------------------------------------------------------------------ evidence
def build_evidence(matches: list, stats: Stats) -> dict:
    """Matchup table from every usable match: attacker -> card -> [mean tower damage, n]; '(none)' when no card of ours answered."""
    acc = defaultdict(lambda: defaultdict(list))
    n_push = 0
    for m in matches:
        for p in m.push_list:
            lo, hi = p["t0"] + ANSWER_WINDOW[0], p["t0"] + ANSWER_WINDOW[1]
            ans = [q for q in m.our_plays if q["lane"] == p["lane"] and lo <= q["t"] <= hi]
            if not m.our_plays:
                continue                       # no lane data for this match: an answer cannot be told from none
            card = min(ans, key=lambda q: q["t"])["card"] if ans else "(none)"
            if not card:
                continue
            acc[p["attacker"]][card].append(p["dmg"])
            n_push += 1
    table = {}
    for att in sorted(acc):
        row = {c: [round(sum(v) / len(v), 1), len(v)] for c, v in sorted(acc[att].items()) if len(v) >= MIN_ROW_N}
        if len(row) >= 2:
            table[att] = row
    # kill rate per (spell, unit type): share of blast units whose track is gone soon after, net of the same-moment control rate (enemy units
    # outside the blast; tracks also end by occlusion / re-identification): (p_in - p_out) / (1 - p_out)
    rates = defaultdict(lambda: defaultdict(lambda: [0, 0]))
    ctrl = defaultdict(lambda: [0, 0])
    n_casts = 0
    for m in matches:
        for spell, hits in getattr(m, "spell_obs", []):
            n_casts += 1
            for ty, died, inside in hits:
                r = rates[spell][ty] if inside else ctrl[ty]
                r[0] += 1 if died else 0
                r[1] += 1
    k_all, n_all = sum(v[0] for v in ctrl.values()), sum(v[1] for v in ctrl.values())
    p_all = k_all / n_all if n_all else 0.0

    def net(k, n, ty):
        c = ctrl.get(ty)
        p_out = c[0] / c[1] if c and c[1] >= SPELL_MIN_N else p_all
        return round(max(0.0, min(1.0, (k / n - p_out) / max(1e-6, 1.0 - p_out))), 3)
    spell_rates = {s: {ty: [net(k, n, ty), n] for ty, (k, n) in sorted(row.items()) if n >= SPELL_MIN_N} for s, row in sorted(rates.items())}
    # the bar a cast must clear: the expected kill value (under these rates) of the bot's own archived casts, per spell: median = a good
    # cast, 75th percentile = a cast that should not have been missed
    vals = defaultdict(list)
    for m in matches:
        for spell, hits in getattr(m, "spell_obs", []):
            row = spell_rates.get(spell) or {}
            vals[spell].append(sum((row.get(ty) or [0.0])[0] * (stats.unit_value(ty) if ty != "?" else 0.5) for ty, _, inside in hits if inside))
    bars = {}
    for spell, v in sorted(vals.items()):
        v.sort()
        if len(v) >= SPELL_MIN_N:
            bars[spell] = {"good": round(v[len(v) // 2], 3), "miss": round(v[(3 * len(v)) // 4], 3), "n": len(v)}
    return {"matchups": table, "pushes": n_push, "spell_rates": spell_rates, "spell_casts": n_casts, "spell_bars": bars}


SPELL_MIN_N = 5
SPELL_DEATH_S = (0.3, 2.5)       # a unit in the blast whose track is gone in this window after the cast counts as killed by it


def units_in_spell(stats: Stats, spell: str, tx: float, ty: float, enemies: list) -> list:
    cx, cy = ref_tile(tx, ty)
    line = LINE_SPELLS.get(spell)
    rad = stats.spell_radius(spell)
    out = []
    for u in enemies:
        if u.get("stale") or not isinstance(u.get("x"), (int, float)) or not isinstance(u.get("y"), (int, float)):
            continue
        ux, uy = ref_tile(u["x"], u["y"])
        if line:
            if abs(ux - cx) > line[0] / 2 or not (cy - line[1] <= uy <= cy):
                continue
        elif math.hypot(ux - cx, uy - cy) > rad:
            continue
        out.append(u)
    return out


def kill_value(stats: Stats, spell: str, tx: float, ty: float, enemies: list, rates: dict | None = None) -> float:
    """Expected elixir killed: per unit in the blast, the measured kill rate of this spell on that unit type (archived casts, n >= 5;
    '?' = untyped units) times the unit's elixir share; without a measured rate, 1 when cardstats damage >= the unit's current hp, else 0."""
    row = (rates or {}).get(spell) or {}
    dmg = stats.spell_damage(spell) or 0.0
    val = 0.0
    for u in units_in_spell(stats, spell, tx, ty, enemies):
        ty_ = u.get("type") or "?"
        v = stats.unit_value(ty_) if ty_ != "?" else 0.5
        if ty_ in row:
            p = row[ty_][0]
        else:
            hpmax = stats.unit_hp(ty_) if ty_ != "?" else None
            frac = num(u.get("hp"))
            frac = 1.0 if frac is None else max(0.05, min(1.0, frac))
            p = 1.0 if hpmax is not None and hpmax * frac <= dmg else 0.0
        val += p * v
    return val


def best_spell_value(stats: Stats, spell: str, enemies: list, rates: dict | None = None) -> float:
    best = 0.0
    for u in enemies:
        if isinstance(u.get("x"), (int, float)) and isinstance(u.get("y"), (int, float)) and not u.get("stale"):
            best = max(best, kill_value(stats, spell, u["x"], u["y"], enemies, rates))
    return best


# ----------------------------------------------------------------------------------------------------------------------- advisor worker
def prepare_overlay(base: Path, tmp: Path) -> Path:
    """A runnable copy of the advisor with a (partial) backup's files over the current ones: top-level *.py and data/ (minus large art
    folders) are copied, then every backup file replaces its namesake (*.py at the top level, data files matched by relative path or by
    a unique file name inside data/)."""
    ov = tmp / "advisor"
    ov.mkdir(parents=True)
    for p in ROOT.glob("*.py"):
        shutil.copy2(p, ov / p.name)
    shutil.copy2(ROOT / "cards.json", ov / "cards.json")
    shutil.copytree(ROOT / "data", ov / "data", ignore=lambda d, names: [n for n in names if Path(d) == ROOT / "data" and n in EXCLUDE_DATA_DIRS])
    by_name = defaultdict(list)
    for p in (ov / "data").rglob("*"):
        if p.is_file():
            by_name[p.name].append(p)
    applied, skipped = [], []
    for f in sorted(base.rglob("*")):
        if not f.is_file() or "__pycache__" in f.parts:
            continue
        rel = f.relative_to(base)
        if f.suffix == ".py":
            if len(rel.parts) == 1 and (ov / f.name).exists():
                shutil.copy2(f, ov / f.name)
                applied.append(str(rel))
            else:
                skipped.append(str(rel))
            continue
        if rel.parts[0] == "data" and (ov / rel).exists():
            shutil.copy2(f, ov / rel)
            applied.append(str(rel))
        elif len(by_name.get(f.name, [])) == 1:
            shutil.copy2(f, by_name[f.name][0])
            applied.append(str(rel))
        else:
            skipped.append(str(rel))
    (tmp / "overlay.json").write_text(json.dumps({"applied": applied, "skipped": skipped}), encoding="utf-8")
    return ov


def worker_main(adv_root: str, states_path: str, out_path: str) -> int:
    """Runs inside a subprocess with PYTHONHASHSEED=0. Every runtime input the advisor reads is pinned here."""
    import random
    random.seed(0)
    sys.path[:0] = [adv_root] if adv_root == str(ROOT) else [adv_root, str(ROOT)]
    try:
        import numpy as np
        np.random.seed(0)
    except Exception:           # noqa: BLE001
        pass
    clock = [0.0]
    time.time = lambda: clock[0]            # noqa: E731  wall clock = the state's own wall
    import advise
    kb = json.loads((Path(adv_root) / "cards.json").read_text(encoding="utf-8"))
    out = []
    with open(states_path, encoding="utf-8") as f:
        matches = json.load(f)
    for m in matches:
        memory: dict = {}
        res = []
        for st in m["states"]:
            clock[0] = float(st.get("wall") or 0.0)
            try:
                o = advise.advise(json.loads(json.dumps(st)), kb, 1.0, memory)
            except Exception as exc:        # noqa: BLE001
                o = {"action": "error", "why": repr(exc)}
            plan = o.get("plan") or ([o] if o.get("action") == "play" and o.get("card") else [])
            first = plan[0] if plan and o.get("action") == "play" else None
            to = (first or {}).get("to_ref") or [None, None]
            res.append({"a": o.get("action"), "c": (first or {}).get("card"), "s": (first or {}).get("slot"),
                        "x": to[0], "y": to[1], "plan": [p.get("card") for p in plan if isinstance(p, dict)] if first else [],
                        "r": (first or {}).get("rule") or o.get("rule")})
        out.append({"name": m["name"], "d": res})
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(out, f)
    return 0


def run_advisor(adv_root: Path, chunks: list, tmp: Path, tag: str, hashseed: str = "0") -> dict:
    procs = []
    env = dict(os.environ, PYTHONHASHSEED=hashseed, PYTHONDONTWRITEBYTECODE="1")
    for k, ch in enumerate(chunks):
        sp, op = tmp / f"{tag}_states_{k}.json", tmp / f"{tag}_out_{k}.json"
        sp.write_text(json.dumps(ch), encoding="utf-8")
        procs.append((subprocess.Popen([sys.executable, str(THIS), "--_worker", str(adv_root), str(sp), str(op)], env=env, cwd=str(tmp)), op))
    res = {}
    for p, op in procs:
        if p.wait() != 0:
            raise RuntimeError(f"advisor worker failed ({adv_root})")
        for m in json.loads(op.read_text(encoding="utf-8")):
            res[m["name"]] = m["d"]
    return res


# ------------------------------------------------------------------------------------------------------------------------------- scoring
def board_key(st: dict) -> tuple:
    en = []
    for u in st["enemy_units"]:
        if u.get("stale") or not u.get("type") or not isinstance(u.get("x"), (int, float)) or not isinstance(u.get("y"), (int, float)):
            continue
        col, row = ref_tile(u["x"], u["y"])
        if row >= RIVER_ROW - 2:
            en.append((u["type"], "L" if col < LANE_COL else "R"))
    return (tuple(sorted(set(en))), int(min(st["elixir"], 9.99) // 3.34))


def build_outcome_library(ctx: list) -> dict:
    lib = defaultdict(list)
    for m, states in ctx:
        for st in states:
            o = m.net_outcome(st["t"])
            if o is None:
                continue
            lib[(board_key(st), m.actual_choice(st["t"], 1.0))].append(o)
    return lib


def score(ctx: list, decisions: dict, stats: Stats, evidence: dict, outcome_lib: dict) -> dict:
    table = evidence["matchups"]
    rates = evidence.get("spell_rates") or {}
    bars = evidence.get("spell_bars") or {}
    d_ratios, spell_good, spell_bad, spell_missed = [], 0, 0, 0
    hit_n = hit_ok = cap_n = cap_ok = 0
    dead = []
    oc_n = oc_ok = 0
    for m, states in ctx:
        dec = decisions.get(m.name) or []
        if len(dec) != len(states):
            continue
        ts = [s["t"] for s in states]
        # (1) defence per push
        if m.our_plays:
            for p in m.push_list:
                row = table.get(p["attacker"])
                if not row:
                    continue
                k0, k1 = bisect.bisect_left(ts, p["t0"] + ANSWER_WINDOW[0]), bisect.bisect_right(ts, p["t0"] + ANSWER_WINDOW[1])
                if k0 >= k1:
                    continue
                chosen = "(none)"
                for k in range(k0, k1):
                    d = dec[k]
                    if d["a"] == "play" and d["c"] and d["x"] is not None and lane_of_ref(d["x"], d["y"]) == p["lane"]:
                        chosen = d["c"]
                        break
                st = states[k0]
                hand = {h["card"] for h in st["hand"] if h.get("card") and (stats.cost(h["card"]) or 99) <= st["elixir"] + 1.0}
                opts = {c: v[0] for c, v in row.items() if c in hand or c == "(none)"}
                if chosen not in opts or len(opts) < 2:
                    continue
                best, worst = min(opts.values()), max(opts.values())
                if worst - best < 1.0:
                    continue
                d_ratios.append((worst - opts[chosen]) / (worst - best))
        played_cards = set()
        shown = set()
        missed_now = False
        for st, d in zip(states, dec):
            el = st["elixir"]
            hand = [h for h in st["hand"] if h.get("card")]
            shown |= {h["card"] for h in hand}
            played_cards |= set(d["plan"] or [])
            plays = d["a"] == "play" and d["c"]
            enemies = st["enemy_units"]
            # (2) spells
            if plays and stats.is_spell(d["c"]) and d["x"] is not None:
                kv = kill_value(stats, d["c"], d["x"], d["y"], enemies, rates)
                bar = (bars.get(d["c"]) or {}).get("good", stats.cost(d["c"]) or 3.0)
                if kv >= bar and kv > 0:
                    spell_good += 1
                else:
                    spell_bad += 1
            elif not (plays and stats.is_spell(d["c"])):
                was_missed, missed_now = missed_now, False
                for h in hand:
                    c = stats.cost(h["card"])
                    if stats.is_spell(h["card"]) and c is not None and c <= el:
                        bar = (bars.get(h["card"]) or {}).get("miss", c + 1.0)
                        if best_spell_value(stats, h["card"], enemies, rates) >= max(bar, 1e-6):
                            missed_now = True
                            spell_missed += 0 if was_missed else 1          # one miss per episode, not per second
                            break
            # (3) holds while a tower is being hit
            cheapest = min([stats.cost(h["card"]) or 99 for h in hand] or [99])
            hit = any(m.loss(k, st["t"], st["t"] + 3.0) >= HIT_LOSS_HP for k in ("your_left", "your_right"))
            if hit and cheapest <= el and st["t"] + 3.0 <= m.t_end:
                hit_n += 1
                hit_ok += 1 if plays else 0
            # (4) elixir at the cap
            if el >= CAP_EL and hand:
                cap_n += 1
                cap_ok += 1 if plays else 0
            # (6) outcome agreement
            mine = d["c"] if plays else "HOLD"
            real = m.actual_choice(st["t"], 1.0)
            if mine != real and real != "?":
                key = board_key(st)
                a, b = outcome_lib.get((key, mine)) or [], outcome_lib.get((key, real)) or []
                if len(a) >= OUTCOME_MIN_N and len(b) >= OUTCOME_MIN_N:
                    oc_n += 1
                    oc_ok += 1 if sum(a) / len(a) >= sum(b) / len(b) else 0
        if shown:
            dead.append(len(shown - played_cards) / len(shown))
    sub = {}
    detail = {}
    if d_ratios:
        sub["defence"] = 100.0 * sum(d_ratios) / len(d_ratios)
    detail["defence_pushes"] = len(d_ratios)
    prec = spell_good / (spell_good + spell_bad) if spell_good + spell_bad else None
    rec = spell_good / (spell_good + spell_missed) if spell_good + spell_missed else None
    if prec is not None and rec is not None and prec + rec > 0:
        sub["spell"] = 100.0 * 2 * prec * rec / (prec + rec)
    elif spell_good + spell_bad + spell_missed:
        sub["spell"] = 0.0
    detail.update({"spell_good": spell_good, "spell_bad": spell_bad, "spell_missed": spell_missed})
    if hit_n:
        sub["hold_hit"] = 100.0 * hit_ok / hit_n
    detail.update({"hit_states": hit_n, "hit_played": hit_ok})
    if cap_n:
        sub["cap"] = 100.0 * cap_ok / cap_n
    detail.update({"cap_states": cap_n, "cap_played": cap_ok})
    if dead:
        sub["dead"] = 100.0 * (1.0 - sum(dead) / len(dead))
    if oc_n:
        sub["outcome"] = 100.0 * oc_ok / oc_n
    detail.update({"outcome_compared": oc_n, "outcome_better_or_equal": oc_ok})
    summary = sum(sub.values()) / len(sub) if sub else 0.0
    return {"summary": round(summary, 2), "sub": {k: round(v, 2) for k, v in sub.items()}, "detail": detail}


def inputs_digest(adv_root: Path) -> str:
    """Fingerprint of everything the advisor reads: top-level *.py, cards.json, data/ (minus the art folders). Two runs with the same
    fingerprint and archive give the same decisions; a changed fingerprint explains a changed result (e.g. another agent edited a file)."""
    h = hashlib.sha256()
    files = sorted(adv_root.glob("*.py")) + [adv_root / "cards.json"]
    files += sorted(p for p in (adv_root / "data").rglob("*") if p.is_file() and p.relative_to(adv_root / "data").parts[0] not in EXCLUDE_DATA_DIRS)
    for p in files:
        try:
            h.update(str(p.relative_to(adv_root)).replace("\\", "/").encode() + b"\0" + p.read_bytes())
        except OSError:
            pass
    return h.hexdigest()[:16]


def digest(decisions: dict) -> str:
    return hashlib.sha256(json.dumps(decisions, sort_keys=True).encode()).hexdigest()[:16]


def diff_count(a: dict, b: dict) -> int:
    n = 0
    for k in a:
        for x, y in zip(a[k], b.get(k) or []):
            n += 0 if x == y else 1
    return n


# ---------------------------------------------------------------------------------------------------------------------------------- main
_G: dict = {}


def _pool_init(archive: str) -> None:
    _G["stats"] = Stats(ROOT)
    _G["walls"], _G["plays"] = load_exec_plays(Path(archive))
    _G["geo"] = _slot_geometry()


def _load_one(job: tuple):
    """One match parsed in a pool process: a light Match (raw logs dropped) and, when asked, its decision states."""
    d, every = job
    m = Match(Path(d), _G["stats"], _G["walls"], _G["plays"], _G["geo"])
    if not m.ok:
        return None
    m.push_list = m.pushes()
    m.spell_obs = m.spell_observations(_G["stats"])
    states = None
    if every:
        states, t = [], 3.0
        while t < m.t_end - 2.0:
            st = m.state(round(t, 2), _G["stats"])
            if st is not None:
                states.append(st)
            t += every
    for k in ("tl", "un", "ev", "hand_seq", "deploys", "summ"):
        m.__dict__.pop(k, None)
    return m, states


def load_context(archive: Path, n_matches: int, every: float, stats: Stats, log, procs: int = 0, until: str | None = None) -> tuple:
    import multiprocessing as mp
    dirs = [str(d) for d in list_matches(archive) if until is None or d.name <= until]
    procs = procs or max(1, min(12, os.cpu_count() or 1))
    with mp.Pool(procs, initializer=_pool_init, initargs=(str(archive),)) as pool:
        light = [r for r in pool.map(_load_one, [(d, 0) for d in dirs], chunksize=4) if r]
        all_m = [m for m, _ in light]
        log(f"usable matches: {len(all_m)}")
        evidence = build_evidence(all_m, stats)
        evidence["newest_match"] = max((Path(d).name for d in dirs), default=None)
        bot = sorted((m for m in all_m if m.our_plays), key=lambda m: m.name)
        sel = bot[-n_matches:] if n_matches > 0 else bot
        full = pool.map(_load_one, [(str(m.dir), every) for m in sel], chunksize=2)
    ctx = [(m, s) for m, s in (r for r in full if r) if s]
    return ctx, evidence


def main(argv=None) -> int:
    if argv is None:
        argv = sys.argv[1:]
    if argv[:1] == ["--_worker"]:
        return worker_main(*argv[1:4])
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--archive", type=Path, default=ROOT / "state")
    ap.add_argument("--matches", type=int, default=150)
    ap.add_argument("--every", type=float, default=1.0)
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--compare", type=Path, default=None, help="backup dir (partial copy of advisor files) run against the current code")
    ap.add_argument("--until", default=None, help="ignore matches whose folder name sorts after this one (the archive grows while the bot plays; "
                    "pass the 'newest match' a run printed to reproduce it exactly)")
    ap.add_argument("--check-determinism", action="store_true")
    ap.add_argument("--json", type=Path, default=None)
    ap.add_argument("--quiet", action="store_true")
    a = ap.parse_args(argv)
    log = (lambda *x: None) if a.quiet else (lambda *x: print(*x, file=sys.stderr, flush=True))
    t0 = time.perf_counter()
    stats = Stats(ROOT)
    ctx, evidence = load_context(a.archive, a.matches, a.every, stats, log, until=a.until)
    n_states = sum(len(s) for _, s in ctx)
    log(f"evaluating {len(ctx)} matches, {n_states} decision states; matchup rows {len(evidence['matchups'])} from {evidence['pushes']} pushes "
        f"({time.perf_counter() - t0:.1f} s)")
    k = max(1, min(a.workers, len(ctx)))
    chunks = [[{"name": m.name, "states": s} for i, (m, s) in enumerate(ctx) if i % k == j] for j in range(k)]
    lib = build_outcome_library(ctx)
    result = {"matches": len(ctx), "states": n_states, "every_s": a.every, "evidence": evidence,
              "newest_match": evidence.get("newest_match")}
    tmp = Path(tempfile.mkdtemp(prefix="eval_bot_"))
    try:
        cur = run_advisor(ROOT, chunks, tmp, "cur")
        result["current"] = score(ctx, cur, stats, evidence, lib)
        result["current"]["digest"] = digest(cur)
        result["current"]["inputs"] = inputs_digest(ROOT)
        if a.check_determinism:
            again = run_advisor(ROOT, chunks, tmp, "again")
            result["determinism"] = {"differing_decisions": diff_count(cur, again), "digest_again": digest(again)}
            unpinned = run_advisor(ROOT, chunks, tmp, "seed1", hashseed="1")
            result["determinism"]["differing_with_other_hashseed"] = diff_count(cur, unpinned)
        if a.compare is not None:
            ov = prepare_overlay(a.compare.resolve(), tmp)
            base = run_advisor(ov, chunks, tmp, "base")
            result["base"] = score(ctx, base, stats, evidence, lib)
            result["base"]["digest"] = digest(base)
            result["base"]["inputs"] = inputs_digest(ov)
            result["base"]["dir"] = a.compare.name
            result["base"]["overlay"] = json.loads((tmp / "overlay.json").read_text(encoding="utf-8"))
            result["differing_decisions"] = diff_count(cur, base)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    result["runtime_s"] = round(time.perf_counter() - t0, 1)
    print_result(result)
    if a.json:
        a.json.write_text(json.dumps(result, indent=1), encoding="utf-8")
    return 0


def print_result(r: dict) -> None:
    print(f"eval_bot: {r['matches']} matches, {r['states']} states (every {r['every_s']} s), runtime {r['runtime_s']} s; "
          f"newest match {r['newest_match']} (reproduce with --until {r['newest_match']})")
    cols = [("current", r["current"])] + ([("base " + r["base"]["dir"], r["base"])] if "base" in r else [])
    keys = ["defence", "spell", "hold_hit", "cap", "dead", "outcome"]
    print("%-22s %8s " % ("", "SUMMARY") + " ".join("%9s" % k for k in keys))
    for name, s in cols:
        print("%-22s %8.2f " % (name[:22], s["summary"]) + " ".join("%9s" % (("%.2f" % s["sub"][k]) if k in s["sub"] else "-") for k in keys))
    for name, s in cols:
        print(f"  {name}: decisions digest {s['digest']}, advisor inputs digest {s['inputs']} {json.dumps(s['detail'])}")
    if "base" in r:
        print(f"  decisions that differ current vs base: {r['differing_decisions']}; overlay applied {r['base']['overlay']['applied']}"
              + (f", skipped (not advisor files) {r['base']['overlay']['skipped']}" if r['base']['overlay']['skipped'] else ""))
    if "determinism" in r:
        d = r["determinism"]
        print(f"  determinism: second pinned run differs in {d['differing_decisions']} decisions; "
              f"with PYTHONHASHSEED=1 instead of 0: {d['differing_with_other_hashseed']}")


if __name__ == "__main__":
    sys.exit(main())
