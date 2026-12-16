"""Recorder state (state/latest.json, timeline + units rows) -> sim.arena.Arena, from OUR point of view (team 0 = us, bottom).

Perception fallbacks (the recorder's typing is 15-60 % on many matches, and it shows about ONE badge per swarm card):
- A typed track is its card. Swarm cards (3+ bodies) are rebuilt from their tracks: tracks of one type within SWARM_JOIN_T tiles are one group,
  ceil(tracks / bodies per card) cards, each with all its bodies while the group is young (< SWARM_YOUNG_S), later SWARM_OLD_FRAC of them
  (ASSUMPTION: the badge outlives part of the swarm; advise.visible_share_fix makes the same one-badge-per-card correction for values).
- An untyped track becomes, in order: the recorder's top type candidate when p >= CAND_MIN_P; else the opponent deck card (seen types) whose
  coarse class (air / ground, speed, hp class, range) matches best; else crsim.cards.generic_unit of its coarse class (size and speed).
- Badge -> ground position with advise.body_dy (the recorder logs the level badge above the unit).
- Towers: towers_abs, with the round 17 phantom-'destroyed' guard (raw digits > 0 restore the tower); maxima from towers_max, else defaults.
"""
from __future__ import annotations

import math
from typing import Optional

from clash_recorder import tiles as T

from . import cards as C
from .arena import Arena, DEFAULT_KING_HP, DEFAULT_PRINCESS_HP

SWARM_JOIN_T = 3.0
SWARM_YOUNG_S = 3.0
SWARM_OLD_FRAC = 0.6
CAND_MIN_P = 0.30
# 2026-12-03 perception fallbacks that need the planner's memory dict (state between decisions):
# - an untyped enemy track on THEIR half that has not moved STILL_MOVE_T tiles since it was first seen STILL_AFTER_S ago is not a walker (a
#   building, a ghost detection on a tower sprite): it gets speed 0 instead of walking to our tower as a 4-elixir threat for the whole match.
# - a tower of ours that keeps losing hp (state hp_loss_rate >= PHANTOM_MIN_RATE for PHANTOM_PERSIST_S) with NO enemy troop visible within
#   PHANTOM_R tiles has an attacker the recorder does not show (hidden behind the tower sprite, never detected). Archive, 70 matches: 172
#   such tower-seconds, 133 hp more lost in the next 6 s on average, 35 % lost >= 100; the planner played in 9 % of them. A small unknown
#   attacker (PHANTOM_HP, PHANTOM_DPS_FRAC x the measured rate, at most PHANTOM_DPS_MAX) is put in front of that tower.
STILL_AFTER_S = 3.0
STILL_MOVE_T = 0.6
PHANTOM_ON = True
PHANTOM_MIN_RATE = 40.0
PHANTOM_PERSIST_S = 0.9
PHANTOM_R = 10.0
PHANTOM_HP = 250.0
PHANTOM_DPS_FRAC = 0.6
PHANTOM_DPS_MAX = 120.0
TKEYS = {"left": "left", "right": "right", "king": "king"}

_adv = None


def _advise():
    global _adv
    if _adv is None:
        try:
            import advise as a
            _adv = a
        except Exception:       # noqa: BLE001
            _adv = False
    return _adv or None


def body_dy(u: dict) -> float:
    a = _advise()
    if a is not None:
        try:
            return float(a.body_dy(u))
        except Exception:       # noqa: BLE001
            pass
    return 16.0


def ground_tile(u: dict) -> tuple[float, float]:
    """Tile coordinates of a unit's ground position (its badge moved down by body_dy)."""
    return T.ref_to_tile(float(u["x"]), float(u["y"]) + body_dy(u))


def is_ghost(u: dict) -> bool:
    a = _advise()
    if a is not None:
        try:
            return bool(a.is_ghost(u))
        except Exception:       # noqa: BLE001
            return False
    return False


def _valid(u: dict) -> bool:
    return isinstance(u.get("x"), (int, float)) and isinstance(u.get("y"), (int, float)) and not u.get("stale") and not is_ghost(u)


_SPEED_CLASS = ((0.01, "stationary"), (0.9, "slow"), (1.2, "medium"), (1.75, "fast"), (99, "very_fast"))


def _speed_class(v: float) -> str:
    for lim, name in _SPEED_CLASS:
        if v <= lim:
            return name
    return "very_fast"


def _hp_class(hp: float) -> str:
    return "light" if hp < 400 else ("heavy" if hp >= 1300 else "medium")


def match_deck_card(coarse: Optional[dict], deck: list, level: int) -> Optional[str]:
    """The opponent-deck card whose class best matches an untyped unit's coarse read (None when nothing scores)."""
    if not coarse or not deck:
        return None
    best, bs = None, 0.0
    for name in deck:
        cs = C.card_spec(name, level)
        if cs is None or cs.kind == "spell":
            continue
        u = cs.units[0][0]
        s = 0.0
        ag = coarse.get("air_ground")
        if ag:
            s += 2.0 if (ag == "air") == u.flying else -3.0
        sp = coarse.get("speed")
        if sp:
            s += 1.0 if _speed_class(u.speed) == sp else -0.5
        hc = coarse.get("hp_class")
        if hc:
            s += 1.0 if _hp_class(u.hp) == hc else -0.5
        rg = coarse.get("range")
        if rg:
            s += 0.5 if (rg == "ranged") == (u.rng >= 3.0) else -0.5
        if coarse.get("archetype") == "building":
            s += 1.5 if u.building else -2.0
        if s > bs:
            best, bs = name, s
    return best if bs >= 2.0 else None


def opponent_deck(opp: dict) -> list:
    """Card names the opponent is known to hold (cycle tracker order / plays_until keys, else the seen types)."""
    d = (opp or {}).get("deck") or {}
    names = []
    for k in ("order",):
        for n in d.get(k) or []:
            if isinstance(n, str) and n not in names:
                names.append(n)
    for n in (d.get("plays_until") or {}):
        if isinstance(n, str) and n not in names:
            names.append(n)
    for n in (opp or {}).get("seen") or []:
        if isinstance(n, str) and n not in names:
            names.append(n)
    return [n for n in names if C.card_record(n) is not None]


def resolve_type(u: dict, deck: list, level: int) -> tuple[Optional[str], str]:
    """(card name or None, how it was resolved: typed | candidate | deck | generic)."""
    t = u.get("type")
    if t and C.card_record(t) is not None:
        return t, "typed"
    for c in u.get("candidates") or []:
        try:
            name, p = c[0], float(c[1])
        except (TypeError, ValueError, IndexError):
            continue
        if p >= CAND_MIN_P and C.card_record(name) is not None and (not deck or name in deck or p >= 0.5):
            return name, "candidate"
        break
    m = match_deck_card(u.get("coarse") if isinstance(u.get("coarse"), dict) else None, deck, level)
    if m:
        return m, "deck"
    return None, "generic"


def _tower_hp(state: dict, side: str, key: str) -> tuple[Optional[float], float]:
    """(current hp or None when destroyed, max hp) of one tower; side 'your' | 'enemy'."""
    name = f"{side}_{key}"
    mx = (state.get("towers_max") or {}).get(f"{side}_{'king' if key == 'king' else 'princess'}")
    dflt = DEFAULT_KING_HP if key == "king" else DEFAULT_PRINCESS_HP
    mx = float(mx) if isinstance(mx, (int, float)) and mx > 0 else dflt
    ab = (state.get("towers_abs") or state.get("tower_hp_abs") or {}).get(name)
    src = (state.get("towers_src") or {}).get(name)
    raw = (state.get("towers_raw") or {}).get(name)
    fr = (state.get("towers") or {}).get(name)
    if src == "destroyed":
        if raw and isinstance(raw[0], (int, float)) and raw[0] > 0:
            return float(raw[0]), max(mx, float(raw[0]))
        return None, mx
    if isinstance(ab, (int, float)):
        if ab <= 0:
            return None, mx
        return float(ab), max(mx, float(ab))
    if isinstance(fr, (int, float)):
        if fr <= 0:
            return None, mx
        return fr * mx, mx
    return mx, mx          # no reading (kings show no bar while full): assume full


def build_arena(state: dict, levels: Optional[dict] = None, enemy_level: Optional[int] = None, memory: Optional[dict] = None,
                info: Optional[dict] = None) -> Arena:
    """The Arena for this recorder state. `info` (optional dict) receives perception counters: typed / candidate / deck / generic."""
    our_lv = levels if levels is not None else C.our_levels()
    elv = int(enemy_level or C.enemy_default_level())
    th = {}
    pmax = [DEFAULT_PRINCESS_HP, DEFAULT_PRINCESS_HP]
    kmax = [DEFAULT_KING_HP, DEFAULT_KING_HP]
    for team, side in ((0, "your"), (1, "enemy")):
        for key in ("left", "right", "king"):
            hp, mx = _tower_hp(state, side, key)
            th[(team, key)] = hp
            if key == "king":
                kmax[team] = mx
            else:
                pmax[team] = max(pmax[team], mx) if hp is not None else pmax[team]
    opp = state.get("opponent") or {}
    eel = opp.get("elixir_est")
    a = Arena(t=float(state.get("t") or 0.0), princess_hp=tuple(pmax), king_hp=tuple(kmax), tower_hp=th,
              elixir=(float(state.get("elixir") or 0.0), float(eel) if isinstance(eel, (int, float)) else 5.0),
              levels=[our_lv, {}])
    a.default_level = [elv, elv]        # a card of ours without a known level (Triple Draft, not scanned): parity, not level 4
    deck = opponent_deck(opp)
    cnt = info if info is not None else {}
    still = _still_tracks(state, memory)
    for team, key in ((1, "enemy_units"), (0, "friendly_units")):
        units = [u for u in (state.get(key) or []) if _valid(u)]
        lv_of = (lambda c: int(our_lv.get(c, 4))) if team == 0 else (lambda c: elv)
        groups: dict = {}
        singles = []
        for u in units:
            name, how = resolve_type(u, deck if team == 1 else list(our_lv), elv if team == 1 else 4)
            cnt[how] = cnt.get(how, 0) + 1
            if name is None:
                singles.append((u, None))
                continue
            cs = C.card_spec(name, lv_of(name))
            if cs is None:
                singles.append((u, None))
                continue
            if cs.kind == "spell":
                continue
            if cs.bodies >= 2 or len(cs.units) > 1:
                # 2026-11-27: 2-body cards too (Archers): live 20261127-172425 showed two Archers tracks within 2 tiles in 19 % of the frames
                # with Archers, which counted as two cards (6 elixir, 4 bodies) and inflated the pushes the planner saw
                groups.setdefault(name, []).append(u)
            else:
                singles.append((u, cs))
        for u, cs in singles:
            x, y = ground_tile(u)
            hpf = float(u.get("hp") or 1.0)
            if cs is None:
                coarse = u.get("coarse") if isinstance(u.get("coarse"), dict) else None
                if team == 1 and u.get("track_id") in still and y < 15.5:
                    coarse = dict(coarse or {}, speed="stationary", archetype="building")
                    cnt["still"] = cnt.get("still", 0) + 1
                spec = C.generic_unit(coarse)
                e = a.add_unit(team, spec, x, y, 1, deploy=0.0, hp_frac=hpf)
            else:
                for spec, n in cs.units:
                    # a 2-body card (Archers) shows ~1-2 badges: one track = the whole card
                    e = a.add_unit(team, spec, x, y, n, deploy=0.0, hp_frac=hpf if n == 1 else 1.0)
                    if spec.building and spec.lifetime:
                        e.life = max(1.0, spec.lifetime - float(u.get("age_s") or 0.0))
            e.tag = ("seen", u.get("track_id"))
        for name, us in groups.items():
            cs = C.card_spec(name, lv_of(name))
            clusters: list[list[dict]] = []
            for u in us:
                p = ground_tile(u)
                for cl in clusters:
                    q = ground_tile(cl[0])
                    if math.hypot(p[0] - q[0], p[1] - q[1]) <= SWARM_JOIN_T:
                        cl.append(u)
                        break
                else:
                    clusters.append([u])
            for cl in clusters:
                pts = [ground_tile(u) for u in cl]
                cx, cy = sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts)
                age = min(float(u.get("age_s") or 0.0) for u in cl)
                for spec, n in cs.units:
                    cards_n = max(1, math.ceil(len(cl) / max(1, cs.bodies)))
                    bodies = n * cards_n
                    if age >= SWARM_YOUNG_S:
                        bodies = max(len(cl), int(math.ceil(bodies * SWARM_OLD_FRAC)))
                    e = a.add_unit(team, spec, cx, cy, bodies, deploy=0.0)
                    e.tag = ("seen", cl[0].get("track_id"))
    _phantoms(a, state, memory, cnt)
    # our own plays the recorder does not show yet (memory['planner_pending']: [(t, card, x, y)] in tiles)
    if memory:
        now = a.t
        for (t0, card, x, y) in memory.get("planner_pending") or []:
            age = now - t0
            if age < 0 or age > 2.0:
                continue
            near = [e for e in a.units(0) if math.hypot(e.x - x, e.y - y) < 2.5]
            if near or C.is_spell(card):
                continue
            cs = C.card_spec(card, int(our_lv.get(card, 4)))
            if cs is None:
                continue
            for spec, n in cs.units:
                a.add_unit(0, spec, x, y, n, deploy=max(0.0, spec.deploy_s - age))
    return a


def _still_tracks(state: dict, memory: Optional[dict]) -> set:
    """Track ids of untyped enemy units that have stood still since they were first seen (see STILL_AFTER_S). Needs `memory`."""
    if memory is None:
        return set()
    now = float(state.get("t") or 0.0)
    seen = memory.setdefault("planner_tracks", {})
    out = set()
    for u in state.get("enemy_units") or []:
        tid = u.get("track_id")
        if tid is None or not _valid(u):
            continue
        x, y = ground_tile(u)
        rec = seen.get(tid)
        if rec is None or now < rec[0]:
            seen[tid] = [now, x, y, now]
            continue
        rec[3] = now
        if math.hypot(x - rec[1], y - rec[2]) > STILL_MOVE_T:
            rec[0], rec[1], rec[2] = now, x, y          # it moved: the clock starts again from here
        elif now - rec[0] >= STILL_AFTER_S and not u.get("type"):
            out.add(tid)
    for tid in [k for k, r in seen.items() if now - r[3] > 4.0 or now < r[3]]:
        del seen[tid]
    return out


def _phantoms(a: Arena, state: dict, memory: Optional[dict], cnt: dict) -> None:
    """An unseen attacker at a tower of ours that keeps losing hp with no enemy troop in sight (see PHANTOM_*). Needs `memory`."""
    if memory is None or not PHANTOM_ON:
        return
    import dataclasses
    now = a.t
    rates = state.get("hp_loss_rate") or {}
    since = memory.setdefault("planner_rate", {})
    for key in ("left", "right", "king"):
        rate = rates.get(f"your_{key}")
        tw = a.towers[0].get(key)
        if tw is None or not isinstance(rate, (int, float)) or rate < PHANTOM_MIN_RATE:
            since.pop(key, None)
            continue
        t0 = since.setdefault(key, now)
        if now < t0:
            since[key] = t0 = now
        if now - t0 < PHANTOM_PERSIST_S:
            continue
        if any(not e.is_building and math.hypot(e.x - tw.x, e.y - tw.y) <= PHANTOM_R for e in a.units(1)):
            continue
        spec = dataclasses.replace(C.generic_unit({"hp_class": "light"}, card="?unseen", value=2.0), hp=PHANTOM_HP, hit_s=1.0,
                                   dmg=min(PHANTOM_DPS_MAX, PHANTOM_DPS_FRAC * float(rate)))
        e = a.add_unit(1, spec, tw.x, tw.y - tw.radius - 1.2, 1, deploy=0.0)
        e.tag = ("phantom", key)
        cnt["phantom"] = cnt.get("phantom", 0) + 1


__all__ = ["build_arena", "ground_tile", "resolve_type", "opponent_deck", "match_deck_card"]
