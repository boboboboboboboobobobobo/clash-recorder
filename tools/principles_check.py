"""Check strategic principles (data/strategy/principles.json) against saved match archives. Saved data only.

    python tools/principles_check.py                       # table on stdout
    python tools/principles_check.py --report notes/principles_report.md --json state/principles_check.json
    python tools/principles_check.py --state state --only P01,P07

For every principle that has a `measure.detector` the checker walks each archived match
(state/matches/<pile>/<name>/{summary,events,timeline,units}.jsonl) and finds the moments where the principle's situation
holds ("instances"). For each instance it decides whether we FOLLOWED the recommended action, then compares what happened in
the next 15 s (enemy tower damage minus our tower damage, in fractions of one tower, shown as percentage points) and the win
rate of the match. state/exec_log.jsonl marks which matches were played by the bot (real, non-dry-run batches) so the "bot
follows" rate is not mixed with the human games.

Reading the numbers (limits, not hidden):
 * Observational. Followed and ignored situations differ in more than the action (confounding); a positive delta is a lead, not proof.
 * The opponent elixir is RECONSTRUCTED here from enemy_deploy events (assumed costs, regen by game_t); spells and unseen plays are missing, so it runs high.
 * The lane of our play is read from the first new friendly track after the play (spells have no lane).
 * Tower HP uses the HP fractions in timeline.jsonl, smoothed with a running minimum.
No live access: the script only reads files.
"""
from __future__ import annotations

import argparse
import bisect
import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CENTRE_X = 290.72
RIVER_Y = 386.0
OUTCOME_WINDOW_S = 15.0
PRINCESS = ("enemy_left", "enemy_right")
ALL_TOWERS = ("enemy_left", "enemy_right", "enemy_king", "your_left", "your_right", "your_king")
REQUIRED_FIELDS = ("id", "name", "category", "situation", "action", "why", "exceptions", "measure")


# ----------------------------------------------------------------------------------------------- io
def _jsonl(path: Path) -> list:
    out = []
    if not path.exists():
        return out
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            line = line.strip()
            if line:
                try:
                    out.append(json.loads(line))
                except ValueError:
                    pass
    return out


def _card_facts() -> dict:
    p = ROOT / "data" / "card_facts.json"
    try:
        return json.load(open(p, encoding="utf-8")).get("cards", {})
    except (OSError, ValueError):
        return {}


def lane_of(x) -> str | None:
    if x is None:
        return None
    return "L" if x < CENTRE_X else "R"


def other(lane):
    return {"L": "R", "R": "L"}.get(lane)


def phase_of(gt: float) -> str:
    return "single" if gt < 120 else "double" if gt < 180 else "overtime" if gt < 240 else "triple"


def elixir_rate(gt: float) -> float:
    return (1 / 2.8) if gt < 120 else (1 / 1.4) if gt < 240 else (1 / 0.933)


# ----------------------------------------------------------------------------------------------- match model
class Match:
    def __init__(self, name, summary, events, timeline, units, facts):
        self.name = name
        self.result = summary.get("result") or summary.get("pile") or "unknown"
        self.wall = (summary.get("wall_start"), summary.get("wall_end"))
        self.bot = False
        self.facts = facts
        self.ts = [r["t"] for r in timeline if "t" in r]
        self.frames = []
        self._build_frames(timeline, units)
        self.plays = []
        self.deploys = []
        self._build_events(events)
        self._opp_elixir()
        self._play_lanes()

    # -- construction
    def _cost(self, card):
        f = self.facts.get(card) if card else None
        return f.get("cost") if f else None

    def _is_spell(self, card):
        f = self.facts.get(card) if card else None
        return bool(f and f.get("type") == "spell")

    def _build_frames(self, timeline, units):
        urows = sorted((u for u in units if "t" in u), key=lambda r: r["t"])
        uts = [u["t"] for u in urows]
        hp = {k: 1.0 for k in ALL_TOWERS}
        dead = {k: False for k in ALL_TOWERS}
        for r in timeline:
            if "t" not in r:
                continue
            tw, src = r.get("towers") or {}, r.get("towers_src") or {}
            ab = r.get("towers_abs") or {}
            for k in ALL_TOWERS:
                v = tw.get(k)
                if src.get(k) == "destroyed" or (isinstance(ab.get(k), (int, float)) and ab.get(k) == 0 and k != "enemy_king" and k != "your_king"):
                    dead[k] = True
                    hp[k] = 0.0
                elif isinstance(v, (int, float)) and not dead[k]:
                    hp[k] = min(hp[k], float(v))
            fr = {"t": r["t"], "gt": r.get("game_t") if isinstance(r.get("game_t"), (int, float)) else r["t"],
                  "elx": r.get("elixir") if isinstance(r.get("elixir"), (int, float)) else None,
                  "hp": dict(hp), "dead": dict(dead)}
            ur = None
            if uts:
                i = bisect.bisect_left(uts, r["t"])
                cands = [j for j in (i - 1, i) if 0 <= j < len(uts)]
                j = min(cands, key=lambda j: abs(uts[j] - r["t"]))
                if abs(uts[j] - r["t"]) <= 0.6:
                    ur = urows[j]
            en_our = {"L": 0, "R": 0}
            en_all = 0
            fr_opp = {"L": 0, "R": 0}
            fr_our_hp = {"L": 0.0, "R": 0.0}
            ftracks = {}
            for u in (ur or {}).get("units", []):
                if u.get("stale"):
                    continue
                ln = lane_of(u.get("x"))
                if u.get("team") == "enemy":
                    en_all += 1
                    if u.get("side") == "your_half" and ln:
                        en_our[ln] += 1
                elif u.get("team") == "friendly" and ln:
                    if u.get("side") == "opponent_half":
                        fr_opp[ln] += 1
                    h = u.get("hp")
                    fr_our_hp[ln] += float(h) if isinstance(h, (int, float)) else 0.5
                    if u.get("track_id") is not None:
                        ftracks[u["track_id"]] = ln
            fr.update(en_our=en_our, en_all=en_all, fr_opp=fr_opp, fr_hp=fr_our_hp, ftracks=ftracks, has_units=ur is not None)
            self.frames.append(fr)
        self.ts = [f["t"] for f in self.frames]
        self.end_t = self.ts[-1] if self.ts else 0.0

    def _build_events(self, events):
        for e in events:
            if e.get("type") == "card_played" and isinstance(e.get("t"), (int, float)):
                c = e.get("card")
                self.plays.append({"t": e["t"], "card": c, "cost": self._cost(c), "spell": self._is_spell(c), "lane": None})
            elif e.get("type") == "enemy_deploy" and isinstance(e.get("t"), (int, float)):
                c = e.get("assumed_cost")
                self.deploys.append({"t": e["t"], "cost": c if isinstance(c, (int, float)) else (self._cost(e.get("card")) or 3),
                                     "lane": lane_of(e.get("x")), "card": e.get("card")})
        self.plays.sort(key=lambda p: p["t"])
        self.deploys.sort(key=lambda p: p["t"])

    def _opp_elixir(self):
        e, prev, di = 5.0, 0.0, 0
        for fr in self.frames:
            dt = max(0.0, fr["t"] - prev)
            e = min(10.0, e + dt * elixir_rate(fr["gt"]))
            while di < len(self.deploys) and self.deploys[di]["t"] <= fr["t"]:
                e = max(0.0, e - self.deploys[di]["cost"])
                di += 1
            fr["opp"] = e
            prev = fr["t"]

    def _play_lanes(self):
        first = {}
        for fr in self.frames:
            for tid, ln in fr["ftracks"].items():
                first.setdefault(tid, (fr["t"], ln))
        newt = sorted((t, ln, tid) for tid, (t, ln) in first.items())
        used = set()
        for p in self.plays:
            if p["spell"]:
                continue
            for t, ln, tid in newt:
                if tid in used or t < p["t"] - 0.4:
                    continue
                if t > p["t"] + 3.0:
                    break
                p["lane"] = ln
                used.add(tid)
                break

    # -- queries
    def idx(self, t):
        return min(max(bisect.bisect_right(self.ts, t) - 1, 0), len(self.ts) - 1)

    def frame(self, t):
        return self.frames[self.idx(t)] if self.frames else None

    def crowns(self, t):
        f = self.frame(t)
        d = f["dead"]
        return (sum(d[k] for k in ("enemy_left", "enemy_right")) + (1 if d["enemy_king"] else 0),
                sum(d[k] for k in ("your_left", "your_right")) + (1 if d["your_king"] else 0))

    def loss(self, t0, t1):
        a, b = self.frame(t0), self.frame(t1)
        en = sum(a["hp"][k] - b["hp"][k] for k in ("enemy_left", "enemy_right", "enemy_king"))
        us = sum(a["hp"][k] - b["hp"][k] for k in ("your_left", "your_right", "your_king"))
        return en, us

    def plays_in(self, t0, t1):
        return [p for p in self.plays if t0 < p["t"] <= t1]


# ----------------------------------------------------------------------------------------------- detectors
def _gate(m, t, prm):
    f = m.frame(t)
    gt = f["gt"]
    if gt < prm.get("gt_min", 0) or gt >= prm.get("gt_max", 1e9):
        return False
    cs = prm.get("crowns")
    if cs:
        a, b = m.crowns(t)
        st = "ahead" if a > b else "behind" if a < b else "even"
        if st != cs:
            return False
    return True


def _inst(t, followed, lane=None):
    return {"t": t, "followed": bool(followed), "lane": lane}


def d_elixir_leak(m, prm):
    out, last = [], -99.0
    for f in m.frames:
        if f["elx"] is None or f["elx"] < prm.get("min_elixir", 9.5) or not _gate(m, f["t"], prm) or f["t"] - last < 8:
            continue
        last = f["t"]
        out.append(_inst(f["t"], m.plays_in(f["t"], f["t"] + prm.get("window_s", 3.0))))
    return out


def d_opp_drained_punish(m, prm):
    out, last = [], -99.0
    for f in m.frames:
        if f["elx"] is None or f["t"] < 20 or f["t"] - last < 12 or not _gate(m, f["t"], prm):
            continue
        if f["opp"] <= prm.get("opp_max", 3.0) and f["elx"] >= prm.get("our_min", 6.0) and sum(f["en_our"].values()) <= prm.get("max_enemy_on_our_half", 0):
            last = f["t"]
            mc = prm.get("min_cost", 4)
            out.append(_inst(f["t"], [p for p in m.plays_in(f["t"], f["t"] + prm.get("window_s", 6.0)) if (p["cost"] or 0) >= mc]))
    return out


def d_opposite_lane_punish(m, prm):
    out, last = [], -99.0
    for d in m.deploys:
        if d["cost"] < prm.get("min_cost", 4) or d["lane"] is None or d["t"] - last < 10 or d["t"] < 15 or not _gate(m, d["t"], prm):
            continue
        f = m.frame(d["t"])
        if f["elx"] is None or f["elx"] < prm.get("our_min", 5.0):
            continue
        last = d["t"]
        ok = [p for p in m.plays_in(d["t"], d["t"] + prm.get("window_s", 6.0)) if p["lane"] == other(d["lane"])]
        out.append(_inst(d["t"], ok, other(d["lane"])))
    return out


def d_react_to_push(m, prm):
    out, prev, last = [], {"L": 0, "R": 0}, {"L": -99.0, "R": -99.0}
    need = prm.get("min_units", 2)
    for f in m.frames:
        for ln in ("L", "R"):
            if prev[ln] < need <= f["en_our"][ln] and f["t"] - last[ln] > 6 and _gate(m, f["t"], prm):
                last[ln] = f["t"]
                ok = m.plays_in(f["t"] - 1.0, f["t"] + prm.get("window_s", 5.0))
                if prm.get("same_lane"):
                    ok = [p for p in ok if p["lane"] in (ln, None)]
                out.append(_inst(f["t"], ok, ln))
        prev = dict(f["en_our"])
    return out


def d_counter_push(m, prm):
    out, prev, nz_since, last = {"L": 0, "R": 0}, {}, {"L": None, "R": None}, {"L": -99.0, "R": -99.0}
    out = []
    pv = {"L": 0, "R": 0}
    for f in m.frames:
        for ln in ("L", "R"):
            n = f["en_our"][ln]
            if n > 0 and nz_since[ln] is None:
                nz_since[ln] = f["t"]
            if n == 0 and pv[ln] > 0 and nz_since[ln] is not None:
                dur = f["t"] - nz_since[ln]
                nz_since[ln] = None
                if (dur >= 2 and f["fr_hp"][ln] >= prm.get("min_survivor_hp", 0.3) and f["elx"] is not None and f["elx"] >= prm.get("our_min", 4.0)
                        and f["t"] - last[ln] > 8 and _gate(m, f["t"], prm)):
                    last[ln] = f["t"]
                    ok = [p for p in m.plays_in(f["t"], f["t"] + prm.get("window_s", 6.0)) if p["lane"] == ln and (p["cost"] or 3) >= 3]
                    out.append(_inst(f["t"], ok, ln))
            pv[ln] = n
    return out


def d_focus_weak_tower(m, prm):
    out = []
    for p in m.plays:
        if p["lane"] is None or p["t"] < prm.get("gt_min", 30) or not _gate(m, p["t"], prm):
            continue
        f = m.frame(p["t"])
        if f["dead"]["enemy_left"] or f["dead"]["enemy_right"]:
            continue
        a, b = f["hp"]["enemy_left"], f["hp"]["enemy_right"]
        if abs(a - b) < prm.get("gap", 0.2):
            continue
        weak = "L" if a < b else "R"
        out.append(_inst(p["t"], p["lane"] == weak, weak))
    return out


def d_spell_value(m, prm):
    out = []
    for p in m.plays:
        if p["spell"] and _gate(m, p["t"], prm) and (p["card"] in prm["cards"] if prm.get("cards") else True):
            f = m.frame(p["t"])
            out.append(_inst(p["t"], f["en_all"] >= prm.get("min_units", 3)))
    return out


def d_big_play_into_full_opp(m, prm):
    out = []
    for p in m.plays:
        if (p["cost"] or 0) < prm.get("cost_min", 5) or p["t"] < 30 or not _gate(m, p["t"], prm):
            continue
        out.append(_inst(p["t"], m.frame(p["t"])["opp"] <= prm.get("opp_max", 7.0)))
    return out


def d_reserve_floor(m, prm):
    out = []
    for p in m.plays:
        if p["t"] < 20 or not _gate(m, p["t"], prm):
            continue
        a, b = m.frame(p["t"] - 0.2), m.frame(p["t"] + 1.0)
        if b["elx"] is None or a["en_all"] > 0 or not b["has_units"]:
            continue
        out.append(_inst(p["t"], b["elx"] >= prm.get("reserve_min", 2.0)))
    return out


def d_pocket_pressure(m, prm):
    out, seen = [], set()
    for f in m.frames:
        for k, ln in (("enemy_left", "L"), ("enemy_right", "R")):
            if f["dead"][k] and k not in seen and f["t"] >= 20:
                seen.add(k)
                ok = [p for p in m.plays_in(f["t"], f["t"] + prm.get("window_s", 20.0)) if p["lane"] == ln]
                out.append(_inst(f["t"], ok, ln))
    return out


def d_first_play_delay(m, prm):
    if not m.plays:
        return []
    return [_inst(m.plays[0]["t"], m.plays[0]["t"] >= prm.get("min_s", 3.0))]


def d_let_tower_tank(m, prm):
    out, prev, last = [], {"L": 0, "R": 0}, -99.0
    for f in m.frames:
        for ln in ("L", "R"):
            if prev[ln] == 0 and f["en_our"][ln] == 1 and sum(f["en_our"].values()) == 1 and f["t"] - last > 8 and _gate(m, f["t"], prm):
                tw = f["hp"]["your_left" if ln == "L" else "your_right"]
                near = [d for d in m.deploys if f["t"] - 8 <= d["t"] <= f["t"] and d["cost"] <= prm.get("max_enemy_cost", 3)]
                if tw >= prm.get("tower_min", 0.6) and near and f["elx"] is not None and f["elx"] <= prm.get("our_max", 7.0):
                    last = f["t"]
                    spent = [p for p in m.plays_in(f["t"], f["t"] + 4.0) if (p["cost"] or 3) >= 3 and p["lane"] in (ln, None)]
                    out.append(_inst(f["t"], not spent, ln))
        prev = dict(f["en_our"])
    return out


def d_ahead_overcommit(m, prm):
    out = []
    for p in m.plays:
        if p["cost"] is None or not _gate(m, p["t"], prm):
            continue
        out.append(_inst(p["t"], p["cost"] < prm.get("cost_min", 5)))
    return out


DETECTORS = {
    "elixir_leak": d_elixir_leak, "opp_drained_punish": d_opp_drained_punish, "opposite_lane_punish": d_opposite_lane_punish,
    "react_to_push": d_react_to_push, "counter_push": d_counter_push, "focus_weak_tower": d_focus_weak_tower,
    "spell_value": d_spell_value, "big_play_into_full_opp": d_big_play_into_full_opp, "reserve_floor": d_reserve_floor,
    "pocket_pressure": d_pocket_pressure, "first_play_delay": d_first_play_delay, "let_tower_tank": d_let_tower_tank,
    "ahead_overcommit": d_ahead_overcommit,
}


# ----------------------------------------------------------------------------------------------- stats
def _mean(xs):
    return sum(xs) / len(xs) if xs else None


def _var(xs):
    if len(xs) < 2:
        return 0.0
    m = _mean(xs)
    return sum((x - m) ** 2 for x in xs) / (len(xs) - 1)


def welch_t(a, b):
    if len(a) < 2 or len(b) < 2:
        return 0.0
    se = math.sqrt(_var(a) / len(a) + _var(b) / len(b))
    return (_mean(a) - _mean(b)) / se if se > 0 else 0.0


def summarise(rows: list, n_matches: int) -> dict:
    fol = [r for r in rows if r["followed"]]
    ign = [r for r in rows if not r["followed"]]

    def side(rs):
        wins = [r["win"] for r in rs if r["win"] is not None]
        return {"n": len(rs), "net_pp": round(100 * _mean([r["net"] for r in rs]), 2) if rs else None,
                "enemy_dmg_pp": round(100 * _mean([r["en"] for r in rs]), 2) if rs else None,
                "own_loss_pp": round(100 * _mean([r["us"] for r in rs]), 2) if rs else None,
                "win_rate": round(sum(wins) / len(wins), 3) if wins else None, "n_known": len(wins)}
    f, i = side(fol), side(ign)
    out = {"instances": len(rows), "followed": f, "ignored": i,
           "follow_rate": round(len(fol) / len(rows), 3) if rows else None,
           "bot_instances": sum(1 for r in rows if r["bot"]),
           "bot_follow_rate": None}
    bot = [r for r in rows if r["bot"]]
    if bot:
        out["bot_follow_rate"] = round(sum(r["followed"] for r in bot) / len(bot), 3)
    out["delta_net_pp"] = round(f["net_pp"] - i["net_pp"], 2) if f["n"] and i["n"] else None
    out["delta_win_rate"] = round(f["win_rate"] - i["win_rate"], 3) if f["win_rate"] is not None and i["win_rate"] is not None else None
    out["t_stat"] = round(welch_t([r["net"] for r in fol], [r["net"] for r in ign]), 2)
    # value: damage per match left on the table by the ignored instances, if they had gone as well as the followed ones
    if out["delta_net_pp"] is not None and n_matches:
        ign_bot = [r for r in ign if r["bot"]] or ign
        scale = (len(ign_bot) / max(1, len({r["match"] for r in ign_bot})))
        out["value_pp_per_match"] = round(out["delta_net_pp"] * len(ign_bot) / max(1, len({r["match"] for r in rows})), 2)
        out["ignored_per_match"] = round(scale, 2)
    else:
        out["value_pp_per_match"] = None
    if out["delta_net_pp"] is None or f["n"] < 5 or i["n"] < 5:
        out["verdict"] = "too_few"
    elif abs(out["t_stat"]) < 1.5:
        out["verdict"] = "inconclusive"
    elif out["delta_net_pp"] > 0:
        out["verdict"] = "supported"
    else:
        out["verdict"] = "contradicted"
    return out


# ----------------------------------------------------------------------------------------------- driver
def validate_principles(data) -> list:
    errs = []
    ps = data.get("principles") if isinstance(data, dict) else None
    if not isinstance(ps, list):
        return ["top level needs a 'principles' list"]
    ids = set()
    for p in ps:
        pid = p.get("id", "?")
        for k in REQUIRED_FIELDS:
            if k not in p or p[k] in (None, "", [], {}):
                errs.append(f"{pid}: missing {k}")
        if pid in ids:
            errs.append(f"{pid}: duplicate id")
        ids.add(pid)
        for k in ("card_role", "zone", "timing"):
            if k not in (p.get("action") or {}):
                errs.append(f"{pid}: action.{k} missing")
        ms = p.get("measure") or {}
        det = ms.get("detector")
        if det is not None and det not in DETECTORS:
            errs.append(f"{pid}: unknown detector {det}")
        if det is None and not ms.get("missing"):
            errs.append(f"{pid}: measure needs a detector or 'missing'")
        if det is not None and not ms.get("log_fields"):
            errs.append(f"{pid}: measure.log_fields missing")
    return errs


def load_matches(state: Path, limit=None):
    facts = _card_facts()
    out = []
    dirs = sorted(d for d in (state / "matches").glob("*/*") if d.is_dir())
    for d in dirs[:limit] if limit else dirs:
        try:
            summ = json.load(open(d / "summary.json", encoding="utf-8"))
        except (OSError, ValueError):
            summ = {"result": d.parent.name}
        tl = _jsonl(d / "timeline.jsonl")
        if len(tl) < 20:
            continue
        out.append(Match(d.name, summ, _jsonl(d / "events.jsonl"), tl, _jsonl(d / "units.jsonl"), facts))
    return out


def mark_bot(matches, state: Path):
    walls = []
    holds = []
    for r in _jsonl(state / "exec_log.jsonl"):
        if r.get("event") == "batch" and not r.get("dry_run") and r.get("plays"):
            walls.append(r["wall"])
        elif r.get("event") == "hold" and isinstance(r.get("wall"), (int, float)):
            holds.append(r["wall"])
    walls.sort()
    holds.sort()
    for m in matches:
        a, b = m.wall
        if a is None or b is None:
            continue
        n = bisect.bisect_right(walls, b) - bisect.bisect_left(walls, a)
        m.bot = n >= 3
        m.holds = bisect.bisect_right(holds, b) - bisect.bisect_left(holds, a)


def evaluate(matches, principles, only=None):
    results = {}
    for p in principles:
        if only and p["id"] not in only:
            continue
        ms = p.get("measure") or {}
        det = ms.get("detector")
        if not det:
            results[p["id"]] = {"status": "not_measurable", "missing": ms.get("missing")}
            continue
        rows = []
        for m in matches:
            if not m.frames or m.result not in ("win", "loss"):
                continue          # unknown-result piles hold aborted / post-match frames (elixir stuck at 10): not used
            for ins in DETECTORS[det](m, ms.get("params") or {}):
                t = ins["t"]
                if t + OUTCOME_WINDOW_S > m.end_t:
                    continue
                en, us = m.loss(t, t + OUTCOME_WINDOW_S)
                win = 1 if m.result == "win" else 0 if m.result == "loss" else None
                rows.append({"match": m.name, "bot": m.bot, "followed": ins["followed"], "en": en, "us": us, "net": en - us, "win": win})
        res = summarise(rows, len(matches))
        res["status"] = "measured"
        results[p["id"]] = res
    return results


def rank(results):
    order = {"supported": 0, "inconclusive": 1, "too_few": 2, "contradicted": 3}
    ms = [(k, v) for k, v in results.items() if v.get("status") == "measured"]
    ms.sort(key=lambda kv: (order[kv[1]["verdict"]], -(kv[1].get("value_pp_per_match") or -1e9)))
    return ms


def run(state: Path, principles_path: Path, only=None, limit=None):
    data = json.load(open(principles_path, encoding="utf-8"))
    errs = validate_principles(data)
    matches = load_matches(state, limit)
    mark_bot(matches, state)
    res = evaluate(matches, data["principles"], only)
    return {"errors": errs, "matches": len(matches), "bot_matches": sum(m.bot for m in matches),
            "results": res, "principles": {p["id"]: p for p in data["principles"]}}


def render_report(out) -> str:
    ps, res = out["principles"], out["results"]
    L = ["# Principles report", "",
         f"Generated by `tools/principles_check.py` from saved archives only: {out['matches']} matches with a timeline "
         f"({out['bot_matches']} played by the bot according to state/exec_log.jsonl); only matches with a recorded win or loss are used. Outcome = enemy tower damage minus our tower damage in the "
         f"15 s after the situation (percentage points of one tower) and the win rate of the match. Observational data: a lead, not proof.", "",
         "## Ranking (measured principles)", "",
         "| rank | id | principle | situations | followed | bot follows | ignored | delta net pp | delta win | t | value pp/match | verdict |",
         "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    ranked = rank(res)
    for n, (pid, r) in enumerate(ranked, 1):
        bf = "-" if r["bot_follow_rate"] is None else f"{r['bot_follow_rate']:.0%}"
        fr = "-" if r["follow_rate"] is None else f"{r['follow_rate']:.0%}"
        L.append(f"| {n} | {pid} | {ps[pid]['name']} | {r['instances']} | {fr} | {bf} | {r['ignored']['n']} | {r['delta_net_pp']} | "
                 f"{r['delta_win_rate']} | {r['t_stat']} | {r['value_pp_per_match']} | {r['verdict']} |")
    L += ["", "value pp/match = (net damage difference between followed and ignored) x (ignored situations per match). "
          "Supported = |t| >= 1.5 and at least 5 on each side.", "", "## Turn into rules first (supported, bot ignores often)", ""]
    cand = [(pid, r) for pid, r in ranked if r["verdict"] == "supported"]
    cand.sort(key=lambda kv: -(kv[1]["ignored"]["n"] * kv[1]["delta_net_pp"]))
    for pid, r in cand[:8]:
        L.append(f"- **{pid} {ps[pid]['name']}**: followed in {r['follow_rate']:.0%} of {r['instances']} situations; ignoring it cost "
                 f"{r['delta_net_pp']} pp of a tower per situation (win rate delta {r['delta_win_rate']}). Action: {ps[pid]['action']['timing']}")
    if not cand:
        L.append("- none reached significance with this data")
    contra = [(pid, r) for pid, r in ranked if r["verdict"] == "contradicted"]
    if contra:
        L += ["", "## Contradicted by our data (review the wording or the detector)", ""]
        L += [f"- {pid} {ps[pid]['name']}: delta net {r['delta_net_pp']} pp, t {r['t_stat']}" for pid, r in contra]
    L += ["", "## Not measurable yet (log field to add)", ""]
    for pid, r in res.items():
        if r.get("status") == "not_measurable":
            L.append(f"- {pid} {ps[pid]['name']}: {r['missing']}")
    if out["errors"]:
        L += ["", "## File problems", ""] + [f"- {e}" for e in out["errors"]]
    return "\n".join(L) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--state", default=str(ROOT / "state"))
    ap.add_argument("--principles", default=str(ROOT / "data" / "strategy" / "principles.json"))
    ap.add_argument("--only", default="")
    ap.add_argument("--limit", type=int)
    ap.add_argument("--report")
    ap.add_argument("--json")
    a = ap.parse_args(argv)
    out = run(Path(a.state), Path(a.principles), set(filter(None, a.only.split(","))) or None, a.limit)
    text = render_report(out)
    if a.report:
        Path(a.report).write_text(text, encoding="utf-8")
    if a.json:
        slim = {k: out[k] for k in ("errors", "matches", "bot_matches", "results")}
        Path(a.json).write_text(json.dumps(slim, indent=1), encoding="utf-8")
    if not a.report:
        sys.stdout.write(text)
    return 1 if out["errors"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
