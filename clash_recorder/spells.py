"""Infer spells from recorded frames (tower hp + tracked units). Offline / pure: nothing here touches the recorder.

A spell leaves no unit behind, so the recorder never logs an enemy spell. This module looks for the marks a spell leaves:

  (a) TOWER: a tower of the target team loses hp in one short burst whose size matches a spell's crown-tower damage
      (level-adjusted from the caster team's princess max hp), while no caster unit stands near that tower.
  (b) AREA:  two or more target units, inside one spell radius, take damage (a new hp bar / hp drop) or vanish for good on
      the same frame step.
  (c) PUSH:  a target ground unit jumps backwards (toward its own side) by >= PUSH_TILES in one frame step
      (The Log / Giant Snowball / Barbarian Barrel / Fireball knockback). NOT validated: we never cast a pushing spell.
  (d) CYCLE: a card seen in the caster's last CYCLE_GAP plays is unlikely to be played again (conf penalty), and a known
      opponent deck restricts the candidates.

Sides. side="enemy": the ENEMY casts, the targets are OUR units ("friendly") and OUR towers (your_*). side="own": the mirror,
used to validate against our own card_played Arrows / Fireball / Zap (see tools/spell_scan.py).

Frames are dicts merged from one timeline.jsonl row and the units.jsonl row of the same time:
    {"t": float, "towers_abs": {...}, "towers_max": {...}, "units": [{"team","x","y","gx","gy","hp","hp_src","track_id",...}]}

Usage (online or offline):
    hist = new_history(side="enemy", deck=None)
    for frame in frames:
        for d in detect(prev, frame, hist): ...     # d = {"t","card","x","y","conf","signal","cost","candidates"}
        prev = frame
A vanish only counts once the track stayed gone for CONFIRM_S, so detections come out CONFIRM_S late; "t" is the time of the hit.
"""
from __future__ import annotations

import json
import math
from collections import deque
from pathlib import Path
from typing import Any, Optional

TILE_W, ROW_PITCH = 22.08, 18.05            # px per tile (clash_recorder/tiles.py)
CONFIRM_S = 0.8                             # a track must stay gone this long to count as killed
DROP_MIN = 0.12                             # hp-fraction drop that counts as "took damage"
AREA_MIN_UNITS = 2
AREA_CLEAR_TILES = 0.0                      # >0: drop area hits with a caster unit this close to the centre (melee kills)
TOWER_WINDOW_S = 0.6                        # tower drops inside this window are one burst
TOWER_TOL = 0.35                            # |burst / expected - 1| allowed
TOWER_CLEAR_TILES = 7.0                     # no caster unit this close to the tower (ranged units reach ~6.5)
PUSH_TILES = 0.9
CYCLE_GAP = 3
DEDUP_S = 1.5                               # one spell -> one detection
PRINCESS_L11 = 2352.0
LEVEL_STEP = 1.077                          # princess 2030 -> 2184 -> 2352 per level (measured ratios in the archives)

# crown-tower fraction of the area damage; data/card_facts.json gives it for some spells, the rest are the usual ~0.25-0.3
_TOWER_FRAC_DEFAULT = {"Arrows": 0.25, "Fireball": 0.3, "Zap": 0.3, "The Log": 0.2, "Giant Snowball": 0.3, "Rocket": 0.25,
                       "Barbarian Barrel": 0.25}
_PUSH = {"The Log", "Giant Snowball", "Barbarian Barrel", "Fireball", "Tornado"}
_SKIP = {"Clone", "Rage", "Mirror", "Goblin Barrel", "Graveyard", "Royal Delivery", "Party Rocket", "Freeze"}
_FALLBACK = {  # name: cost, dmg, radius (tiles), hits_air
    "Arrows": (3, 366, 3.5, True), "Fireball": (4, 689, 2.5, True), "Zap": (2, 192, 2.5, True), "The Log": (2, 290, 1.95, False),
    "Rocket": (6, 1484, 2.0, True), "Poison": (4, 728, 3.5, True), "Earthquake": (3, 248, 3.5, False),
    "Lightning": (6, 1056, 3.5, True), "Giant Snowball": (2, 192, 2.5, True), "Tornado": (3, 177, 5.5, True),
}
# prior when nothing else separates candidates: how common each spell is (rough ladder popularity, an assumption)
_PRIOR = {"Arrows": 1.0, "Zap": 0.9, "The Log": 0.9, "Fireball": 0.9, "Giant Snowball": 0.5, "Poison": 0.5, "Rocket": 0.4,
          "Earthquake": 0.3, "Lightning": 0.3, "Tornado": 0.4, "Barbarian Barrel": 0.4}


def load_spells(path: Optional[Path] = None) -> dict[str, dict[str, Any]]:
    """Spell table {name: {cost, dmg, radius, tower_frac, hits_air, push}} from data/card_facts.json (fallback built in)."""
    path = path or Path(__file__).resolve().parent.parent / "data" / "card_facts.json"
    out: dict[str, dict[str, Any]] = {}
    try:
        cards = json.loads(Path(path).read_text(encoding="utf-8"))["cards"]
    except Exception:
        cards = {}
    for n, v in cards.items():
        if v.get("type") != "spell" or n in _SKIP:
            continue
        sim = (v.get("sim") or {}).get("spell", {})
        dmg = float(v.get("dmg") or sim.get("dmg") or 0)
        if dmg <= 0 or not v.get("radius"):
            continue
        out[n] = {"cost": float(v.get("cost") or 3), "dmg": dmg, "radius": float(v["radius"]),
                  "tower_frac": float(sim.get("tower_frac", _TOWER_FRAC_DEFAULT.get(n, 0.3))),
                  "hits_air": bool(sim.get("hits_air", v.get("targets") != "ground")), "push": n in _PUSH}
    for n, (c, d, r, air) in _FALLBACK.items():
        out.setdefault(n, {"cost": float(c), "dmg": float(d), "radius": r, "tower_frac": _TOWER_FRAC_DEFAULT.get(n, 0.3),
                           "hits_air": air, "push": n in _PUSH})
    return out


SPELLS = load_spells()


def level_mult(princess_max: Optional[float]) -> float:
    """Damage multiplier vs level 11 for the team whose princess max hp is given (1.0 when unknown)."""
    if not princess_max:
        return 1.0
    return float(princess_max) / PRINCESS_L11       # princess hp and card damage both grow ~7.7 % per level


def tower_damage(card: str, princess_max: Optional[float] = None, spells: Optional[dict] = None) -> float:
    s = (spells or SPELLS)[card]
    return s["dmg"] * s["tower_frac"] * level_mult(princess_max)


def new_history(side: str = "enemy", deck: Optional[list[str]] = None) -> dict[str, Any]:
    """Mutable state detect() keeps between calls. deck: the caster's known cards (restricts candidates), if any."""
    assert side in ("enemy", "own")
    return {"side": side, "deck": set(deck) if deck else None, "frames": deque(), "tower_drops": {}, "recent": [],
            "plays": deque(maxlen=8), "last_seen": {}}


def note_play(hist: dict[str, Any], card: str) -> None:
    """Tell the history about a caster play seen elsewhere (enemy_deploy card), for the cycle rule (d)."""
    hist["plays"].append(card)


# ---- helpers ---------------------------------------------------------------------------------------------------
def _teams(side: str) -> tuple[str, str]:
    """(caster unit team, target unit team), (target tower prefix, caster tower prefix)."""
    return ("enemy", "friendly") if side == "enemy" else ("friendly", "enemy")


def _tower_prefix(side: str) -> tuple[str, str]:
    return ("your", "enemy") if side == "enemy" else ("enemy", "your")


_TOWER_XY = {  # ground centre of each tower in reference px (tiles.TOWER_SPRITES centres)
    "enemy_left": (165.5, 209.0), "enemy_right": (414.5, 209.0), "enemy_king": (292.0, 137.0),
    "your_left": (167.0, 550.0), "your_right": (414.5, 550.0), "your_king": (286.0, 611.0),
}


def _pos(u: dict) -> tuple[float, float]:
    return float(u.get("gx", u["x"])), float(u.get("gy", u["y"]))


def _dist_t(a: tuple[float, float], b: tuple[float, float]) -> float:
    return math.hypot((a[0] - b[0]) / TILE_W, (a[1] - b[1]) / ROW_PITCH)


def _units(frame: dict, team: str) -> dict:
    out = {}
    for i, u in enumerate(frame.get("units") or []):
        if u.get("team") == team:
            out[u.get("track_id", ("i", i))] = u
    return out


def _candidates(hist: dict, need_tower: bool = False, need_push: bool = False) -> list[str]:
    deck = hist.get("deck")
    names = [n for n in SPELLS if (deck is None or n in deck)]
    if need_tower:
        names = [n for n in names if SPELLS[n]["tower_frac"] > 0]
    if need_push:
        names = [n for n in names if SPELLS[n]["push"]]
    return names


def _cycle_factor(hist: dict, card: str) -> float:
    recent = list(hist["plays"])[-CYCLE_GAP:]
    return 0.4 if card in recent else 1.0


def _rank(hist: dict, scores: dict[str, float]) -> list[tuple[str, float]]:
    ranked = {c: s * _PRIOR.get(c, 0.3) * _cycle_factor(hist, c) for c, s in scores.items() if s > 0}
    tot = sum(ranked.values()) or 1.0
    return sorted(((c, v / tot) for c, v in ranked.items()), key=lambda kv: -kv[1])


# ---- the three physical signals --------------------------------------------------------------------------------
def tower_signal(hist: dict, prev: dict, frame: dict) -> list[dict]:
    """(a) burst on a target tower that matches a spell's crown-tower damage, no caster unit near the tower."""
    side = hist["side"]
    tgt, cst = _tower_prefix(side)
    caster_team, _ = _teams(side)
    pmax = (frame.get("towers_max") or {}).get(cst + "_princess")
    pa, pb = prev.get("towers_abs") or {}, frame.get("towers_abs") or {}
    out = []
    t = float(frame["t"])
    for name in ("left", "right", "king"):
        k = f"{tgt}_{name}"
        a, b = pa.get(k), pb.get(k)
        drops = hist["tower_drops"].setdefault(k, [])
        if a and b is not None and 0 < b < a:
            drops.append((t, a - b))
        while drops and t - drops[0][0] > TOWER_WINDOW_S:
            drops.pop(0)
        if not (a and b is not None and 0 < b < a):
            continue
        burst = sum(d for _, d in drops)
        txy = _TOWER_XY[k]
        if any(_dist_t(_pos(u), txy) < TOWER_CLEAR_TILES for u in _units(frame, caster_team).values()) or \
           any(_dist_t(_pos(u), txy) < TOWER_CLEAR_TILES for u in _units(prev, caster_team).values()):
            continue
        scores = {}
        for c in _candidates(hist, need_tower=True):
            exp = tower_damage(c, pmax)
            err = abs(burst / exp - 1.0)
            if err <= TOWER_TOL:
                scores[c] = 1.0 - err / TOWER_TOL * 0.7
        if scores:
            ranked = _rank(hist, scores)
            out.append({"t": t, "card": ranked[0][0], "x": txy[0], "y": txy[1], "conf": round(0.5 * ranked[0][1] + 0.2, 3),
                        "signal": "tower", "burst": round(burst, 1), "candidates": ranked[:4]})
            drops.clear()
    return out


def area_signal(hist: dict, prev: dict, frame: dict, later: list[dict]) -> list[dict]:
    """(b) >= AREA_MIN_UNITS target units hit (hp drop or vanished for good) inside one spell radius on one frame step."""
    _, tgt_team = _teams(hist["side"])
    a, b = _units(prev, tgt_team), _units(frame, tgt_team)
    seen_later = set()
    for f in later:
        seen_later.update(_units(f, tgt_team).keys())
    hits = []   # (pos, frac lost, killed)
    for k, u in a.items():
        if k in b:
            v = b[k]
            if v.get("hp_src") == "bar" and float(u.get("hp", 1)) - float(v.get("hp", 1)) >= DROP_MIN:
                hits.append((_pos(v), float(u["hp"]) - float(v["hp"]), False))
        elif k not in seen_later and not (isinstance(k, tuple)):
            hits.append((_pos(u), float(u.get("hp", 1)), True))
    if len(hits) < AREA_MIN_UNITS:
        return []
    best = None
    for c in _candidates(hist):
        r = SPELLS[c]["radius"]
        for p, _, _ in hits:
            inside = [h for h in hits if _dist_t(h[0], p) <= r]
            if len(inside) >= AREA_MIN_UNITS and (best is None or len(inside) > len(best[1])):
                best = (p, inside)
    if best is None:
        return []
    inside = best[1]
    cx = sum(h[0][0] for h in inside) / len(inside)
    cy = sum(h[0][1] for h in inside) / len(inside)
    if AREA_CLEAR_TILES:
        caster_team, _ = _teams(hist["side"])
        if any(_dist_t(_pos(u), (cx, cy)) < AREA_CLEAR_TILES for u in _units(prev, caster_team).values()):
            return []
    spread = max(_dist_t(h[0], (cx, cy)) for h in inside)
    kills = sum(1 for h in inside if h[2])
    mean_drop = sum(h[1] for h in inside if not h[2]) / max(1, len(inside) - kills)
    scores = {}
    for c in _candidates(hist):
        s = SPELLS[c]
        if s["radius"] + 0.5 < spread:
            continue
        # big spells kill / take big chunks, small spells chip; a weak preference only
        big = s["dmg"] >= 600
        heavy = kills >= 2 or mean_drop >= 0.45
        scores[c] = 1.0 if big == heavy else 0.5
    if not scores:
        return []
    ranked = _rank(hist, scores)
    conf = min(0.9, 0.25 + 0.15 * len(inside))
    return [{"t": float(frame["t"]), "card": ranked[0][0], "x": round(cx, 1), "y": round(cy, 1), "conf": round(conf, 3),
             "signal": "area", "n_hit": len(inside), "kills": kills, "candidates": ranked[:4]}]


def push_signal(hist: dict, prev: dict, frame: dict) -> list[dict]:
    """(c) a target unit thrown back toward its own side by >= PUSH_TILES in one step (UNVALIDATED)."""
    side = hist["side"]
    _, tgt_team = _teams(side)
    back = 1.0 if tgt_team == "friendly" else -1.0       # our side is at the bottom (larger y)
    a, b = _units(prev, tgt_team), _units(frame, tgt_team)
    pushed = []
    for k, u in a.items():
        if k in b and not isinstance(k, tuple):
            dy = (_pos(b[k])[1] - _pos(u)[1]) * back / ROW_PITCH
            dx = abs(_pos(b[k])[0] - _pos(u)[0]) / TILE_W
            dt = max(0.05, float(frame["t"]) - float(prev["t"]))
            if dy >= PUSH_TILES and dx < 1.0 and dt < 0.45:
                pushed.append(_pos(b[k]))
    if not pushed:
        return []
    cands = _candidates(hist, need_push=True)
    if not cands:
        return []
    ranked = _rank(hist, {c: 1.0 for c in cands})
    x = sum(p[0] for p in pushed) / len(pushed)
    y = sum(p[1] for p in pushed) / len(pushed)
    return [{"t": float(frame["t"]), "card": ranked[0][0], "x": round(x, 1), "y": round(y, 1),
             "conf": round(min(0.6, 0.2 + 0.15 * len(pushed)), 3), "signal": "push", "n_hit": len(pushed), "candidates": ranked[:4]}]


# ---- entry point ----------------------------------------------------------------------------------------------
def detect(prev_frame: Optional[dict], frame: dict, history: dict, signals: tuple = ("area",)) -> list[dict]:
    """Feed one frame; returns spells confirmed by this call: [{t, card, x, y, conf, signal, cost, candidates, ...}].

    history: from new_history(); detect() appends the frame to it and evaluates the step that is CONFIRM_S old (so vanished
    tracks can be told from flicker). prev_frame is accepted for symmetry with the recorder loop and used only when the
    history is empty. signals: which of "tower", "area", "push" to run (push is off by default: unvalidated)."""
    fr = history["frames"]
    if not fr and prev_frame is not None:
        fr.append(prev_frame)
    fr.append(frame)
    t_now = float(frame["t"])
    out: list[dict] = []
    if "tower" in signals and len(fr) >= 2:
        out += tower_signal(history, fr[-2], fr[-1])
    # the delayed step: frames i-1 -> i where frame i is at least CONFIRM_S old
    while len(fr) >= 3 and t_now - float(fr[1]["t"]) >= CONFIRM_S:
        p, f = fr[0], fr[1]
        later = [x for x in list(fr)[2:]]
        if "area" in signals:
            out += area_signal(history, p, f, later)
        if "push" in signals:
            out += push_signal(history, p, f)
        fr.popleft()
    res = []
    for d in sorted(out, key=lambda d: d["t"]):
        if any(abs(d["t"] - r["t"]) < DEDUP_S for r in history["recent"]):
            continue
        d["cost"] = SPELLS[d["card"]]["cost"]
        history["recent"].append(d)
        history["recent"] = [r for r in history["recent"] if t_now - r["t"] < 10]
        history["plays"].append(d["card"])
        res.append(d)
    return res


def merge_frames(timeline: list[dict], units: list[dict]) -> list[dict]:
    """Join timeline rows and units rows (same recorder tick -> same t) into detect() frames."""
    by_t = {round(float(u["t"]), 2): u.get("units") or [] for u in units}
    out = []
    for r in timeline:
        t = round(float(r["t"]), 2)
        out.append({"t": t, "towers_abs": r.get("towers_abs") or {}, "towers_max": r.get("towers_max") or {},
                    "units": by_t.get(t, [])})
    return out


def scan(frames: list[dict], side: str = "enemy", deck: Optional[list[str]] = None, plays: Optional[list[tuple]] = None,
         signals: tuple = ("area",)) -> list[dict]:
    """Run detect() over a whole match. plays: [(t, card)] caster plays known from elsewhere (cycle rule)."""
    hist = new_history(side, deck)
    plays = sorted(plays or [])
    out, prev, j = [], None, 0
    for f in frames:
        while j < len(plays) and plays[j][0] <= f["t"]:
            note_play(hist, plays[j][1])
            j += 1
        out += detect(prev, f, hist, signals)
        prev = f
    return out
