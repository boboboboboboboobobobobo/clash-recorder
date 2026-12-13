"""Mine smart tactics (both sides) from the archived matches and measure what they are worth.

    python tools/tactics_mine.py              # all archives -> data/strategy/tactics.json + notes/tactics_report.md
    python tools/tactics_mine.py --limit 40   # quick run on the first 40 matches

Reads only saved data (state/matches/*, state/exec_log.jsonl); never touches the game.

Every detector works on a per-side VIEW of a match: the acting side ("own") always defends the lower half (y > RIVER_Y), the other side
("foe") the upper half. For the opponent's view the board is mirrored about the river (left stays left), teams and towers swapped. So a
detector is written once and finds the tactic for us and for the opponent.

A detector returns CANDIDATES: moments where the tactic was possible (the trigger situation), each flagged positive when the tactic was
actually played. The comparison "with vs without" is positives vs the other candidates of the same trigger (same situation, other choice).

Outcome of an instance at time t (recorder clock):
  dealt / taken : princess/king tower hit points lost by the foe / own towers in (t, t + 15 s], from 5-frame medians (one misread frame
                  does not count); destroyed towers read 0
  net           : dealt - taken
  elixir_edge   : elixir the foe spent minus elixir the actor spent in [t - 2, t + 15] (positive = the actor came out cheaper; opponent
                  costs are the recorder's assumed_cost when a card is unnamed)
  win           : the actor's match result (1 / 0; unknown results are left out)
"""
from __future__ import annotations

import argparse
import bisect
import json
import math
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

# geometry (reference px, see advise.py / clash_recorder/tiles.py)
RIVER_Y = 386.0
CENTER_X = 290.7
LANE_X = {"left": 170.0, "right": 412.0}
OWN_TOWER_Y = 557.5            # own princess towers (mirror of 214.5)
FOE_TOWER_Y = 214.5
OWN_KING_Y = 620.65
FOE_KING_Y = 2 * RIVER_Y - OWN_KING_Y
TILE = 20.0                    # ~ one tile (columns 22 px, rows 18 px)

H = 15.0                       # outcome horizon, s
SPELL_R = {"Arrows": 3.5, "Fireball": 2.5, "Zap": 2.5, "The Log": 3.0, "Poison": 3.5, "Lightning": 3.5, "Rocket": 2.0,
           "Earthquake": 3.5, "Giant Snowball": 2.5, "Barbarian Barrel": 2.5, "Tornado": 5.5}
KEY_CARDS = {"Giant", "Hog Rider", "Royal Giant", "Golem", "Balloon", "P.E.K.K.A", "Mega Knight", "Battle Ram", "Miner",
             "Goblin Barrel", "Mortar", "X-Bow", "Prince", "Lava Hound", "Graveyard", "Ram Rider", "Elixir Golem", "Goblin Giant",
             "Electro Giant", "Wall Breakers", "Royal Hogs", "Skeleton Barrel", "Goblin Drill"}

# detector thresholds (also written to tactics.json)
P = {
    "kite_offpath_px": 55, "kite_center_gain_px": 45, "kite_dev_px": 30, "kite_window_s": 4.0, "kite_reach_px": 230,
    "cp_survivor_age_s": 5.0, "cp_defence_window_s": 12.0, "cp_cross_window_s": 8.0,
    "split_debounce_s": 15.0, "split_window_s": 6.0,
    "tank_cheap_cost": 3, "tank_ignore_s": 7.0, "tank_punish_s": 10.0,
    "big_cost": 5, "big_sum": 6, "big_sum_window_s": 4.0, "punish_s": 8.0, "offence_y": RIVER_Y + 90,
    "spell_min_units": 2, "spell_tower_slack_px": 30,
    "cycle_cheap_cost": 2, "cycle_min": 2, "cycle_window_s": 10.0,
    "king_zone_dx": 65, "king_threat_y": OWN_TOWER_Y - 90,
    "pocket_y": RIVER_Y - 30,
}


# ----------------------------------------------------------------------------------------------------------------- data model
class View:
    """One match seen from one side. Units: dicts {id, team ('own'/'foe'), x, y, hp, type, air}. Deploys: dicts {t, side, card, cost, kind,
    x, y}. Towers: own_left/own_right/own_king/foe_left/foe_right/foe_king -> float arrays (nan = no reading) on times tt."""

    def __init__(self, name, side, result, ft, fu, tt, towers, deploys):
        self.name, self.side, self.result = name, side, result
        self.ft, self.fu = list(ft), list(fu)
        self.tt = np.asarray(tt, float)
        self.towers = {k: np.asarray(v, float) for k, v in towers.items()}
        self.deploys = sorted(deploys, key=lambda d: d["t"])
        self.tracks = {}
        for t, us in zip(self.ft, self.fu):
            for u in us:
                if u.get("id") is not None:
                    self.tracks.setdefault((u["team"], u["id"]), []).append((t, u["x"], u["y"]))
        self.first_seen = {k: v[0][0] for k, v in self.tracks.items()}
        self._m5 = {k: _median5(v) for k, v in self.towers.items()}

    def frame_at(self, t, tol=1.5):
        i = bisect.bisect_right(self.ft, t) - 1
        return self.fu[i] if i >= 0 and t - self.ft[i] <= tol else []

    def frames_between(self, t0, t1):
        i0, i1 = bisect.bisect_left(self.ft, t0), bisect.bisect_right(self.ft, t1)
        return list(zip(self.ft[i0:i1], self.fu[i0:i1]))

    def tower_hp(self, key, t):
        """5-frame median reading at time t (nan when unknown)."""
        a = self._m5.get(key)
        if a is None or not len(a):
            return float("nan")
        i = int(np.searchsorted(self.tt, t, side="right")) - 1
        return float(a[max(0, i)]) if i >= 0 else float("nan")

    def tower_down(self, key, t):
        """Time the tower fell (reading <= 1 hp for 3 readings in a row) at or before t, else None."""
        a = self.towers.get(key)
        if a is None:
            return None
        i1 = int(np.searchsorted(self.tt, t, side="right"))
        run = 0
        for i in range(i1):
            run = run + 1 if (not math.isnan(a[i]) and a[i] <= 1.0) else 0
            if run >= 3:
                return float(self.tt[i - 2])
        return None

    def damage(self, prefix, t, h=H):
        """Hit points the towers 'own_*' / 'foe_*' lost in (t, t + h]."""
        tot = 0.0
        i0 = int(np.searchsorted(self.tt, t, side="right"))
        i1 = int(np.searchsorted(self.tt, t + h, side="right"))
        for k, raw in self.towers.items():
            if not k.startswith(prefix):
                continue
            b = raw[max(0, i0 - 5):i0]
            b = b[~np.isnan(b)]
            if not b.size or i1 <= i0:
                continue
            seg = self._m5[k][i0:max(i0 + 1, i1 - 4)] if i1 - i0 >= 3 else raw[i0:i1]
            seg = seg[~np.isnan(seg)]
            if seg.size:
                tot += max(0.0, float(np.median(b)) - float(seg.min()))
        return tot

    def spent(self, side, t0, t1):
        return sum(d["cost"] or 0.0 for d in self.deploys if d["side"] == side and t0 <= d["t"] <= t1)


def _median5(a):
    a = np.asarray(a, float)
    if a.size == 0:
        return a
    pad = np.concatenate([a, np.full(4, np.nan)])
    win = np.lib.stride_tricks.sliding_window_view(pad, 5)
    out = np.full(a.size, np.nan)
    for i in range(a.size):
        w = win[i][~np.isnan(win[i])]
        if w.size:
            out[i] = np.median(w)
    return out


def lane_of(x):
    return "left" if x < CENTER_X else "right"


def other(lane):
    return "right" if lane == "left" else "left"


def ground(u):
    return not u.get("air")


def make_view(m: dict, side: str) -> View:
    """m: a side-neutral match {name, result (ours), ft, fu (team 'us'/'opp'), tt, towers (us_*/opp_*), deploys (side 'us'/'opp')}."""
    mir = side == "opp"
    fy = (lambda y: 2 * RIVER_Y - y) if mir else (lambda y: y)
    own = side

    def tm(team):
        return "own" if team == own else "foe"
    fu = [[dict(u, team=tm(u["team"]), y=fy(u["y"])) for u in us] for us in m["fu"]]
    towers = {}
    for k, v in m["towers"].items():
        who, part = k.split("_", 1)
        towers[("own_" if who == own else "foe_") + part] = v
    deps = [dict(d, side=tm(d["side"]), y=(fy(d["y"]) if d.get("y") is not None else None)) for d in m["deploys"]]
    res = m.get("result")
    if mir and res in ("win", "loss"):
        res = "loss" if res == "win" else "win"
    return View(m["name"], side, res, m["ft"], fu, m["tt"], towers, deps)


# ----------------------------------------------------------------------------------------------------------------- detectors
def _cand(t, positive, **info):
    return {"t": round(float(t), 2), "positive": bool(positive), **info}


def _toward_center(V, team, lane, t, window):
    """Largest movement toward the centre line (px) of foe ground tracks of the lane that are on the own half at t, within window s."""
    d = 1.0 if CENTER_X > LANE_X[lane] else -1.0
    best = 0.0
    seen = False
    for u in V.frame_at(t, 0.8):
        if u["team"] != team or not ground(u) or lane_of(u["x"]) != lane or u["y"] < RIVER_Y - 40:
            continue
        tr = V.tracks.get((team, u.get("id")))
        if not tr:
            continue
        seen = True
        x0 = u["x"]
        for (ts, xs, _ys) in tr:
            if t < ts <= t + window:
                best = max(best, (xs - x0) * d)
    return best if seen else None


def detect_pull(V: View, kind: str):
    """kite (kind 'troop') / building_pull (kind 'building'): an own troop / building dropped OFF the attackers' lane path, toward the centre,
    while foe ground attackers are on the own half; positive when they then deviate toward the centre."""
    out = []
    for d in V.deploys:
        if d["side"] != "own" or d.get("kind") != kind or d.get("x") is None or d["y"] <= RIVER_Y + 20:
            continue
        foes = [u for u in V.frame_at(d["t"], 0.8) if u["team"] == "foe" and ground(u) and u["y"] > RIVER_Y - 40
                and math.dist((u["x"], u["y"]), (d["x"], d["y"])) <= P["kite_reach_px"]]
        if not foes:
            continue
        lane = lane_of(min(foes, key=lambda u: math.dist((u["x"], u["y"]), (d["x"], d["y"])))["x"])
        off = abs(d["x"] - LANE_X[lane]) >= P["kite_offpath_px"] and abs(d["x"] - CENTER_X) <= abs(LANE_X[lane] - CENTER_X) - P["kite_center_gain_px"]
        dev = _toward_center(V, "foe", lane, d["t"], P["kite_window_s"]) or 0.0
        out.append(_cand(d["t"], off and dev >= P["kite_dev_px"], card=d.get("card"), lane=lane, x=round(d["x"]), y=round(d["y"]),
                         deviation_px=round(dev, 1), off_path=off))
    return out


def detect_kite(V):
    return detect_pull(V, "troop")


def detect_building_pull(V):
    return detect_pull(V, "building")


def detect_counter_push(V: View):
    """After a defence in a lane (foe units on the own half there within 12 s), an own troop is added in that lane; positive when own units
    that survived the defence (tracked >= 5 s) are still alive there and the push crosses the river within 8 s."""
    out = []
    for d in V.deploys:
        if d["side"] != "own" or d.get("kind") != "troop" or d.get("x") is None or d["y"] > OWN_TOWER_Y + 30:
            continue
        lane = lane_of(d["x"])
        defended = any(u["team"] == "foe" and lane_of(u["x"]) == lane and u["y"] > RIVER_Y
                       for _, us in V.frames_between(d["t"] - P["cp_defence_window_s"], d["t"] - 1.0) for u in us)
        if not defended:
            continue
        surv = [u for u in V.frame_at(d["t"], 0.8) if u["team"] == "own" and lane_of(u["x"]) == lane
                and d["t"] - V.first_seen.get(("own", u.get("id")), d["t"]) >= P["cp_survivor_age_s"]]
        crossed = any(u["team"] == "own" and lane_of(u["x"]) == lane and u["y"] < RIVER_Y - 20
                      for _, us in V.frames_between(d["t"], d["t"] + P["cp_cross_window_s"]) for u in us)
        out.append(_cand(d["t"], bool(surv) and crossed, card=d.get("card"), lane=lane, survivors=len(surv), crossed=crossed))
    return out


def detect_split_push(V: View):
    """Own units on the foe half in BOTH lanes at once (positive) vs a push in one lane only (candidate); one instance per 15 s."""
    out, last, prev, quiet = [], -1e9, 0, 0
    for t, us in zip(V.ft, V.fu):
        lanes = {lane_of(u["x"]) for u in us if u["team"] == "own" and u["y"] < RIVER_Y - 15}
        n = len(lanes)
        quiet = quiet + 1 if n == 0 else 0
        # an onset: a push starts (after >= 3 empty frames) or a second lane joins; one instance per debounce window
        if n == 2 and prev == 1 and out and not out[-1]["positive"] and t - last < P["split_debounce_s"]:
            out[-1] = _cand(t, True, lanes=sorted(lanes))          # the one-lane push became a split push
            last = t
        elif n > prev and t - last >= P["split_debounce_s"] and (n == 2 or prev == 0):
            out.append(_cand(t, n == 2, lanes=sorted(lanes)))
            last = t
        if n > 0 or quiet >= 3:
            prev = n
    return out


def _own_defends(V, lane, t0, t1):
    return [d for d in V.deploys if d["side"] == "own" and t0 <= d["t"] <= t1 and d.get("x") is not None and d.get("kind") != "spell"
            and lane_of(d["x"]) == lane and d["y"] > RIVER_Y]


def _own_attacks(V, lane, t0, t1):
    return [d for d in V.deploys if d["side"] == "own" and t0 <= d["t"] <= t1 and d.get("x") is not None and d.get("kind") != "spell"
            and lane_of(d["x"]) == lane and d["y"] < P["offence_y"]]


def detect_tower_tank(V: View):
    """A cheap foe troop (<= 3 elixir) comes down lane L. Positive: no own card in lane L on the own half for 7 s (the tower takes it) and an
    own attack in the OTHER lane within 10 s. Candidates without the punish: the cheap troop was answered with a card."""
    out = []
    for d in V.deploys:
        if d["side"] != "foe" or d.get("kind") not in ("troop", None) or d.get("x") is None or (d["cost"] or 9) > P["tank_cheap_cost"]:
            continue
        lane = lane_of(d["x"])
        ignored = not _own_defends(V, lane, d["t"], d["t"] + P["tank_ignore_s"])
        punish = bool(_own_attacks(V, other(lane), d["t"], d["t"] + P["tank_punish_s"]))
        if ignored and not punish:
            continue                                 # did nothing at all: neither the tactic nor its comparable
        out.append(_cand(d["t"], ignored and punish, foe_card=d.get("card"), lane=lane))
    return out


def detect_opposite_punish(V: View):
    """The foe commits big (one card >= 5 elixir, or >= 6 in 4 s) in lane L; positive: an own attack in the other lane within 8 s."""
    out, last = [], -1e9
    foe = [d for d in V.deploys if d["side"] == "foe" and d.get("x") is not None and d.get("kind") != "spell"]
    for i, d in enumerate(foe):
        burst = sum(e["cost"] or 0 for e in foe if d["t"] - P["big_sum_window_s"] <= e["t"] <= d["t"])
        if not ((d["cost"] or 0) >= P["big_cost"] or burst >= P["big_sum"]) or d["t"] - last < 8.0:
            continue
        last = d["t"]
        lane = lane_of(d["x"])
        hit = _own_attacks(V, other(lane), d["t"], d["t"] + P["punish_s"])
        out.append(_cand(d["t"], bool(hit), foe_card=d.get("card"), lane=lane, burst=round(burst, 1),
                         answer=(hit[0].get("card") if hit else None)))
    return out


def detect_spell_value(V: View):
    """An own damage spell: positive when it covers a foe tower AND >= 2 foe units (value spell)."""
    out = []
    towers = [(LANE_X["left"] - 0.7, FOE_TOWER_Y), (LANE_X["right"] + 0.2, FOE_TOWER_Y), (CENTER_X, FOE_KING_Y)]
    for d in V.deploys:
        if d["side"] != "own" or d.get("kind") != "spell" or d.get("x") is None or d.get("card") not in SPELL_R:
            continue
        r = SPELL_R[d["card"]] * TILE
        fr = V.frame_at(d["t"] + 0.3, 1.0)
        n = sum(1 for u in fr if u["team"] == "foe" and math.dist((u["x"], u["y"]), (d["x"], d["y"])) <= r)
        tower = any(math.dist(tw, (d["x"], d["y"])) <= r + P["spell_tower_slack_px"] for tw in towers)
        out.append(_cand(d["t"], tower and n >= P["spell_min_units"], card=d["card"], units_hit=n, tower=tower))
    return out


def detect_cycle(V: View):
    """An own key card (win condition / 5+ elixir troop). Positive: >= 2 cheap cards (<= 2 elixir) in the 10 s before it, played while no foe
    unit was on the own half (cycling, not defending)."""
    out = []
    own = [d for d in V.deploys if d["side"] == "own"]
    for d in own:
        key = d.get("card") in KEY_CARDS or (d.get("kind") == "troop" and (d["cost"] or 0) >= 5)
        if not key:
            continue
        cheap = [e for e in own if d["t"] - P["cycle_window_s"] <= e["t"] < d["t"] and (e["cost"] or 9) <= P["cycle_cheap_cost"]
                 and not any(u["team"] == "foe" and u["y"] > RIVER_Y for u in V.frame_at(e["t"], 0.8))]
        out.append(_cand(d["t"], len(cheap) >= P["cycle_min"], card=d.get("card"), cheap=[e.get("card") for e in cheap]))
    return out


def detect_king_activation(V: View):
    """A foe ground unit is at an own princess tower (both alive). Positive: the answer is placed in front of the king (centre column, between
    the princess-tower row and the king) so the attacker is pulled into king range."""
    out = []
    for d in V.deploys:
        if d["side"] != "own" or d.get("kind") not in ("troop", "building") or d.get("x") is None or d["y"] <= RIVER_Y:
            continue
        if V.tower_down("own_left", d["t"]) is not None or V.tower_down("own_right", d["t"]) is not None:
            continue
        threat = [u for u in V.frame_at(d["t"], 0.8) if u["team"] == "foe" and ground(u) and u["y"] >= P["king_threat_y"]]
        if not threat:
            continue
        front = abs(d["x"] - CENTER_X) <= P["king_zone_dx"] and OWN_TOWER_Y - 10 <= d["y"] <= OWN_KING_Y - 25
        out.append(_cand(d["t"], front, card=d.get("card"), x=round(d["x"]), y=round(d["y"])))
    return out


def detect_pocket(V: View):
    """After a foe princess tower falls, an own troop/building played in that lane on the attack. Positive: placed in the pocket (on the foe
    half, y < river - 30) vs at the bridge / own side."""
    out = []
    for d in V.deploys:
        if d["side"] != "own" or d.get("kind") not in ("troop", "building") or d.get("x") is None:
            continue
        lane = lane_of(d["x"])
        if V.tower_down("foe_" + lane, d["t"]) is None or d["y"] >= P["offence_y"]:
            continue
        out.append(_cand(d["t"], d["y"] < P["pocket_y"], card=d.get("card"), lane=lane, y=round(d["y"])))
    return out


DETECTORS = {
    "kite": (detect_kite, "own troop dropped >= %(kite_offpath_px)s px off the attackers' lane, >= %(kite_center_gain_px)s px nearer the centre, "
             "while foe ground units are on the own half within %(kite_reach_px)s px; attackers then move >= %(kite_dev_px)s px toward the "
             "centre within %(kite_window_s)s s" % P),
    "building_pull": (detect_building_pull, "same as kite but the card is a building"),
    "counter_push": (detect_counter_push, "own troop added in a lane defended in the last %(cp_defence_window_s)s s while own units tracked "
                     ">= %(cp_survivor_age_s)s s are alive there; the push crosses the river within %(cp_cross_window_s)s s" % P),
    "split_push": (detect_split_push, "own units on the foe half in both lanes at the same moment (vs one lane), one instance per %(split_debounce_s)s s" % P),
    "tower_tank_punish": (detect_tower_tank, "foe troop <= %(tank_cheap_cost)s elixir left to the tower (no own card in that lane for "
                          "%(tank_ignore_s)s s) and an own attack in the other lane within %(tank_punish_s)s s (vs answering the cheap troop)" % P),
    "opposite_lane_punish": (detect_opposite_punish, "foe card >= %(big_cost)s elixir or >= %(big_sum)s elixir in %(big_sum_window_s)s s; own "
                             "attack (troop placed at y < bridge+90 px) in the other lane within %(punish_s)s s" % P),
    "spell_value": (detect_spell_value, "own damage spell whose radius covers a foe tower and >= %(spell_min_units)s foe units" % P),
    "cycle_to_key": (detect_cycle, ">= %(cycle_min)s cards of <= %(cycle_cheap_cost)s elixir in the %(cycle_window_s)s s before a key card "
                     "(win condition or 5+ troop), played with no foe unit on the own half" % P),
    "king_activation": (detect_king_activation, "foe ground unit within ~4.5 rows of the own princess towers (both alive); answer placed in "
                        "front of the king (|x - centre| <= %(king_zone_dx)s px, between tower row and king)" % P),
    "pocket_play": (detect_pocket, "after a foe princess tower fell, attack placed in that lane's pocket (y < river - 30 px) vs at the bridge" % P),
}


# ----------------------------------------------------------------------------------------------------------------- outcomes
def outcome(V: View, t: float) -> dict:
    dealt, taken = V.damage("foe_", t), V.damage("own_", t)
    edge = V.spent("foe", t - 2.0, t + H) - V.spent("own", t - 2.0, t + H)
    return {"dealt": round(dealt, 1), "taken": round(taken, 1), "net": round(dealt - taken, 1), "elixir_edge": round(edge, 2)}


def run_view(V: View) -> dict:
    res = {}
    for name, (fn, _) in DETECTORS.items():
        cands = fn(V)
        for c in cands:
            c.update(outcome(V, c["t"]))
        res[name] = cands
    return res


# ----------------------------------------------------------------------------------------------------------------- loading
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


def _num(v):
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) else None


def load_cards() -> dict:
    try:
        return json.loads((ROOT / "cards.json").read_text(encoding="utf-8")).get("cards") or {}
    except (OSError, ValueError):
        return {}


def load_exec():
    """Our real logged plays (wall, play) with screen coordinates; reuses brain_data's reader / window fit when importable."""
    try:
        sys.path.insert(0, str(ROOT / "tools"))
        import brain_data as bd  # noqa: E402
        walls, plays = bd.load_batches()
        return walls, plays, bd.window_fit
    except Exception:                                      # noqa: BLE001  (positions then come from unit tracks only)
        return [], [], None


def load_match(mdir: Path, cards: dict, ex) -> dict | None:
    try:
        summ = json.loads((mdir / "summary.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    tl = read_jsonl(mdir / "timeline.jsonl")
    if len(tl) < 40:
        return None
    ev = read_jsonl(mdir / "events.jsonl")
    ft, fu = [], []
    with open(mdir / "units.jsonl", encoding="utf-8", errors="ignore") as f:
        for line in f:
            try:
                r = json.loads(line)
            except ValueError:
                continue
            us = []
            for u in r.get("units") or []:
                if u.get("stale") or _num(u.get("x")) is None or _num(u.get("y")) is None:
                    continue
                us.append({"id": u.get("track_id"), "team": "us" if u.get("team") == "friendly" else "opp", "x": float(u["x"]),
                           "y": float(u["y"]), "hp": u.get("hp"), "type": u.get("type"),
                           "air": (u.get("coarse") or {}).get("air_ground") == "air"})
            ft.append(float(r.get("t") or 0.0))
            fu.append(us)
    if len(ft) < 40:
        return None
    tt = [float(r.get("t") or 0.0) for r in tl]
    towers = {}
    for k, nk in (("your_left", "us_left"), ("your_right", "us_right"), ("your_king", "us_king"),
                  ("enemy_left", "opp_left"), ("enemy_right", "opp_right"), ("enemy_king", "opp_king")):
        s = []
        for r in tl:
            if (r.get("towers_src") or {}).get(k) == "destroyed":
                s.append(0.0)
            else:
                v = _num((r.get("towers_abs") or {}).get(k))
                s.append(np.nan if v is None else v)
        if any(not math.isnan(v) for v in s):
            towers[nk] = s

    def kind_of(card):
        return (cards.get(card) or {}).get("kind") if card else None

    def cost_of(card, dflt):
        c = (cards.get(card) or {}).get("cost") if card else None
        return float(c) if isinstance(c, (int, float)) else dflt

    deploys = []
    for e in ev:
        if e.get("type") == "enemy_deploy" and _num(e.get("t")) is not None:
            card = e.get("card")
            if not card:
                ty = {x for x in e.get("types") or [] if x}
                card = ty.pop() if len(ty) == 1 else None
            deploys.append({"t": float(e["t"]), "side": "opp", "card": card, "cost": cost_of(card, _num(e.get("assumed_cost")) or 3.0),
                            "kind": kind_of(card) or ("troop" if (e.get("units") or 0) > 0 else None), "x": _num(e.get("x")), "y": _num(e.get("y"))})
    ours = [e for e in ev if e.get("type") == "card_played" and _num(e.get("t")) is not None]
    # positions of our plays: the executor log (window fit as in brain_data), else the first sighting of new friendly tracks
    walls, plays, fit_fn = ex
    w0, w1 = summ.get("wall_start"), summ.get("wall_end")
    pos = {}
    if fit_fn and isinstance(w0, (int, float)) and isinstance(w1, (int, float)):
        a0, a1 = bisect.bisect_left(walls, w0), bisect.bisect_right(walls, w1)
        mine, mine_w = plays[a0:a1], walls[a0:a1]
        fit = fit_fn(mine) if len(mine) >= 4 else None
        if fit:
            left, top, s = fit
            offs = []
            for w, p in zip(mine_w, mine):
                c = [float(e["t"]) for e in ours if e.get("card") == p.get("card") and abs(float(e["t"]) - (w - w0)) <= 6.0]
                if c:
                    offs.append(min(c, key=lambda t: abs(t - (w - w0))) - (w - w0))
            off = float(np.median(offs)) if offs else 0.0
            used = set()
            for w, p in zip(mine_w, mine):
                t = w - w0 + off
                best = None
                for i, e in enumerate(ours):
                    if i in used or abs(float(e["t"]) - t) > 2.0 or (e.get("card") and e.get("card") != p.get("card")):
                        continue
                    if best is None or abs(float(e["t"]) - t) < abs(float(ours[best]["t"]) - t):
                        best = i
                if best is not None:
                    used.add(best)
                    pos[best] = ((p["to"][0] - left) / s, (p["to"][1] - top) / s, p.get("card"))
    first = {}
    for t, us in zip(ft, fu):
        for u in us:
            if u["team"] == "us" and u["id"] is not None and u["id"] not in first:
                first[u["id"]] = (t, u["x"], u["y"])
    claimed = set()
    for i, e in enumerate(ours):
        t = float(e["t"])
        card = e.get("card") or (pos.get(i) or (None, None, None))[2]
        x = y = None
        if i in pos:
            x, y = pos[i][0], pos[i][1]
        elif kind_of(card) != "spell":
            new = [(k, v) for k, v in first.items() if k not in claimed and t - 0.3 <= v[0] <= t + 2.5]
            if new:
                t_first = min(v[0] for _, v in new)
                grp = [(k, v) for k, v in new if v[0] - t_first <= 0.7]
                claimed.update(k for k, _ in grp)
                x, y = float(np.mean([v[1] for _, v in grp])), float(np.mean([v[2] for _, v in grp]))
        eb, ea = _num(e.get("elixir_before")), _num(e.get("elixir_after"))
        dflt = (eb - ea) if (eb is not None and ea is not None and eb - ea >= 0.8) else 3.0
        deploys.append({"t": t, "side": "us", "card": card, "cost": cost_of(card, dflt), "kind": kind_of(card) or "troop", "x": x, "y": y})
    return {"name": mdir.name, "result": summ.get("result") if summ.get("result") in ("win", "loss") else None,
            "ft": ft, "fu": fu, "tt": tt, "towers": towers, "deploys": deploys}


# ----------------------------------------------------------------------------------------------------------------- aggregation
def _stats(xs):
    xs = [x for x in xs if x is not None]
    if not xs:
        return {"n": 0}
    a = np.asarray(xs, float)
    return {"n": int(a.size), "mean": round(float(a.mean()), 2), "se": round(float(a.std(ddof=1) / math.sqrt(a.size)), 2) if a.size > 1 else None}


def _diff(p, c):
    if p.get("n", 0) < 2 or c.get("n", 0) < 2 or p.get("se") is None or c.get("se") is None:
        return None
    d = p["mean"] - c["mean"]
    se = math.sqrt(p["se"] ** 2 + c["se"] ** 2)
    return {"diff": round(d, 2), "se": round(se, 2), "z": round(d / se, 2) if se > 0 else None}


def aggregate(per_match: list) -> dict:
    """per_match: [(name, side, result, {tactic: [cands]})]."""
    out = {}
    n_matches = {s: len({m for m, sd, _, _ in per_match if sd == s}) for s in ("us", "opp")}
    for tac in DETECTORS:
        sides = {}
        for side in ("us", "opp"):
            pos, ctl, ex = [], [], []
            mw_with, mw_without = [], []
            for name, sd, res, r in per_match:
                if sd != side:
                    continue
                cands = r.get(tac) or []
                ps = [c for c in cands if c["positive"]]
                pos += ps
                ctl += [c for c in cands if not c["positive"]]
                ex += [(name, c) for c in ps]
                if cands and res in ("win", "loss"):
                    (mw_with if ps else mw_without).append(1.0 if res == "win" else 0.0)
            st = {}
            for key in ("dealt", "taken", "net", "elixir_edge"):
                sp, sc = _stats([c[key] for c in pos]), _stats([c[key] for c in ctl])
                st[key] = {"with": sp, "without": sc, "diff": _diff(sp, sc)}
            ex.sort(key=lambda r: -r[1]["net"])
            sides[side] = {
                "instances": len(pos), "candidates": len(pos) + len(ctl),
                "adoption_rate": round(len(pos) / (len(pos) + len(ctl)), 3) if (pos or ctl) else None,
                "per_match": round(len(pos) / max(1, n_matches[side]), 3),
                "outcome_15s": st,
                "match_win_rate": {"with": round(float(np.mean(mw_with)), 3) if mw_with else None, "n_with": len(mw_with),
                                   "without": round(float(np.mean(mw_without)), 3) if mw_without else None, "n_without": len(mw_without)},
                "examples": [{"match": n, "t": c["t"], **{k: v for k, v in c.items() if k not in ("t", "positive")}} for n, c in ex[:5]],
            }
        out[tac] = sides
    return out


PROPOSALS = {
    "opposite_lane_punish": "WHEN the opponent plays a card >= 5 elixir (or >= 6 elixir within 4 s) in lane L behind/at their side AND our "
                            "towers are not under attack in lane L right now AND we hold >= 4 elixir with a troop able to attack: play that "
                            "troop at the bridge of the OTHER lane (tile row 16-17, lane x of other(L)) within 8 s; keep >= 3 elixir for the "
                            "defence of L when the big push crosses.",
    "tower_tank_punish": "WHEN a single foe troop <= 3 elixir (no tank behind it) enters lane L AND that princess tower is above 50% AND "
                         "no other foe unit is on our half: do NOT answer it; instead, if elixir >= 5, attack the other lane at the bridge "
                         "within 10 s (the tower kills the cheap unit; their elixir went into the wrong lane).",
    "split_push": "WHEN we have a unit crossing the river in lane L (a survivor or push) AND elixir >= 4 AND the opponent spent >= 4 in the "
                  "last 6 s: add a cheap ground attacker at the bridge of the other lane so both lanes are pressured at once.",
    "counter_push": "WHEN after a defence our defending units in lane L are alive with >= 40% hp and moving up AND elixir >= 3: add "
                    "support (tank in front if they are ranged, ranged behind if they are melee) behind them in lane L within 4 s "
                    "instead of starting a fresh push elsewhere.",
    "kite": "WHEN a foe ground attacker that targets troops is on our half in lane L heading for the tower AND we hold a cheap troop: place "
            "it 2-3 tiles toward the centre from the lane path (x = lane x +- 60-90 px toward centre, 2 tiles in front of the attacker) so "
            "the attacker walks toward the centre and both towers shoot it.",
    "building_pull": "WHEN a foe building-targeter (Giant, Hog, Ram, Royal Giant, Golem, Balloon) crosses the bridge AND we hold a building: "
                     "place the building in the centre (x ~ centre, 3-4 tiles in front of the king) so it is pulled across both towers.",
    "spell_value": "WHEN a damage spell's radius around a foe princess tower holds >= 2 foe units (support behind their push or a "
                   "defending group at the tower): cast it centred so it clips the tower too.",
    "cycle_to_key": "WHEN no foe unit is on our half AND our key card is 1-2 cards away AND we hold a card <= 2 elixir: play the cheap card "
                    "safely (behind the king / at the back) to bring the key card into the hand sooner.",
    "king_activation": "WHEN a foe ground unit reaches a princess tower, both princess towers are alive and the king is idle: place the "
                       "answer in front of the king (centre column, 2-3 tiles above it) so the attacker is pulled into king range.",
    "pocket_play": "WHEN a foe princess tower has fallen in lane L: place attacking troops in that pocket (just inside their half, y < "
                   "river - 30 px) instead of at the bridge, so they reach the king without the walk.",
}


def rank_lessons(agg: dict) -> list:
    """Tactics the opponents profit from that we rarely use: opponent net (positives - comparables) > 0, our adoption < 0.6 x theirs (or
    < 3 instances); ranked by the opponent's net damage difference (hp per 15 s) plus 100 hp per elixir of edge difference."""
    rows = []
    for tac, s in agg.items():
        o, u = s["opp"], s["us"]
        dn = (o["outcome_15s"]["net"]["diff"] or {}).get("diff")
        de = (o["outcome_15s"]["elixir_edge"]["diff"] or {}).get("diff")
        if dn is None:
            continue
        score = dn + 100.0 * (de or 0.0)
        rare = (u["adoption_rate"] or 0.0) < 0.6 * (o["adoption_rate"] or 0.0) or u["instances"] < 3
        rows.append({"tactic": tac, "score": round(score, 1), "opp_net_diff_hp": dn, "opp_elixir_edge_diff": de,
                     "opp_instances": o["instances"], "opp_adoption": o["adoption_rate"], "our_instances": u["instances"],
                     "our_adoption": u["adoption_rate"], "rare_for_us": rare, "profitable_for_opp": score > 0})
    rows.sort(key=lambda r: -r["score"])
    return rows


# ----------------------------------------------------------------------------------------------------------------- report
def _f(v, nd=0):
    return "-" if v is None else (("%." + str(nd) + "f") % v)


def write_report(agg, lessons, meta, path: Path):
    L = ["# Tactics mined from the archived matches", "",
         "Generated by tools/tactics_mine.py from %d matches (%d with a known result). Outcome = next 15 s after the moment: tower hp dealt / "
         "taken (net = dealt - taken), elixir edge = foe spent - actor spent in [t-2, t+15]. 'with' = tactic played, 'without' = same "
         "trigger, other choice. Win rate compares matches with >= 1 instance vs matches with the trigger but no instance (correlation, "
         "not cause)." % (meta["matches"], meta["matches_with_result"]), "",
         "Caveats: our play positions come from the executor log or first unit sightings, opponent positions from the recorder badges; "
         "unnamed cards use the recorder's assumed cost; opponent spells are rarely logged, so opponent spell_value is undercounted.", "",
         "## Frequency and value per side", "",
         "| tactic | side | instances | adoption | per match | net with | net without | net diff (z) | elixir diff | win with / without (n) |",
         "|---|---|---|---|---|---|---|---|---|---|"]
    for tac, s in agg.items():
        for side in ("us", "opp"):
            r = s[side]
            o = r["outcome_15s"]
            nd, ed = o["net"]["diff"] or {}, o["elixir_edge"]["diff"] or {}
            w = r["match_win_rate"]
            L.append("| %s | %s | %d / %d | %s | %s | %s | %s | %s (%s) | %s | %s / %s (%d/%d) |" % (
                tac, "bot" if side == "us" else "opp", r["instances"], r["candidates"], _f(r["adoption_rate"], 2), _f(r["per_match"], 2),
                _f(o["net"]["with"].get("mean")), _f(o["net"]["without"].get("mean")), _f(nd.get("diff")), _f(nd.get("z"), 1),
                _f(ed.get("diff"), 2), _f(w["with"], 2), _f(w["without"], 2), w["n_with"], w["n_without"]))
    L += ["", "## Lessons: tactics opponents profit from and our bot rarely uses", "",
          "Score = opponent net hp difference (with - without) + 100 x elixir-edge difference. Only rows with rare_for_us and score > 0.", "",
          "| rank | tactic | score | opp net diff | opp elixir diff | opp instances (adoption) | our instances (adoption) |", "|---|---|---|---|---|---|---|"]
    top = [r for r in lessons if r["rare_for_us"] and r["profitable_for_opp"]]
    for i, r in enumerate(top, 1):
        L.append("| %d | %s | %s | %s | %s | %d (%s) | %d (%s) |" % (i, r["tactic"], _f(r["score"]), _f(r["opp_net_diff_hp"]),
                                                                   _f(r["opp_elixir_edge_diff"], 2), r["opp_instances"], _f(r["opp_adoption"], 2),
                                                                   r["our_instances"], _f(r["our_adoption"], 2)))
    if not top:
        L.append("(none passed the filter)")
    L += ["", "## Rule proposals for the top lessons", ""]
    for r in top[:4]:
        tac = r["tactic"]
        L += ["### " + tac, "", "Detection: " + DETECTORS[tac][1], "", "Proposal: " + PROPOSALS[tac], ""]
        ex = agg[tac]["opp"]["examples"][:3]
        if ex:
            L.append("Opponent examples: " + "; ".join("%s t=%.1f (net %+.0f)" % (e["match"], e["t"], e["net"]) for e in ex))
            L.append("")
    L += ["## All ranked tactics (opponent side)", ""]
    for r in lessons:
        L.append("- %s: score %s, opp %d instances, ours %d, rare for us: %s" % (r["tactic"], _f(r["score"]), r["opp_instances"],
                                                                                r["our_instances"], "yes" if r["rare_for_us"] else "no"))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(L) + "\n", encoding="utf-8")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=0)
    a = ap.parse_args(argv)
    cards = load_cards()
    ex = load_exec()
    dirs = [d for pile in ("win", "loss", "unknown") if (ROOT / "state" / "matches" / pile).is_dir()
            for d in sorted((ROOT / "state" / "matches" / pile).iterdir()) if d.is_dir()]
    if a.limit:
        dirs = dirs[:a.limit]
    per_match, used, with_res = [], 0, 0
    for i, d in enumerate(dirs):
        m = load_match(d, cards, ex)
        if m is None:
            continue
        used += 1
        with_res += m["result"] is not None
        for side in ("us", "opp"):
            V = make_view(m, side)
            per_match.append((m["name"], side, V.result, run_view(V)))
        if (i + 1) % 25 == 0:
            print("%d / %d matches" % (i + 1, len(dirs)), flush=True)
    agg = aggregate(per_match)
    lessons = rank_lessons(agg)
    meta = {"matches": used, "matches_with_result": with_res, "horizon_s": H, "thresholds": P}
    out = {"meta": meta, "tactics": [], "lessons": lessons}
    for tac, s in agg.items():
        out["tactics"].append({"tactic": tac, "detection_rule": DETECTORS[tac][1], "conditions": "candidates = the trigger situation; "
                               "measured value = positives vs the other candidates", "rule_proposal": PROPOSALS[tac],
                               "bot": s["us"], "opponent": s["opp"]})
    jp = ROOT / "data" / "strategy" / "tactics.json"
    jp.parent.mkdir(parents=True, exist_ok=True)
    jp.write_text(json.dumps(out, indent=1), encoding="utf-8")
    write_report(agg, lessons, meta, ROOT / "notes" / "tactics_report.md")
    print("matches used:", used, "| wrote", jp.relative_to(ROOT), "and notes/tactics_report.md")
    for r in lessons:
        print("  %-22s score %8.1f opp %4d ours %4d rare %s" % (r["tactic"], r["score"], r["opp_instances"], r["our_instances"], r["rare_for_us"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
