"""Features for the trained play scorer ("brain"): one vector per (board, candidate play).

The same function builds the training rows (tools/brain_data.py, from archived matches) and the live rows (brain.py, from the recorder
state), so the model always sees what it was trained on. Everything is lane-relative: "lane A" is the lane of the candidate play (for a
hold: the lane with more enemy presence on our half), "lane B" the other one, so left and right share what is learned.

A frame is a plain dict: {"elixir", "t", "towers": {your_left, your_right, enemy_left, enemy_right, your_king}, "loss": {your_left,
your_right}, "units": [{"team": "enemy"|"friendly", "x", "y", "hp", "type", "air"}], "opp_spent": elixir the opponent played in the last 8 s}.
A play is {"card": name|None, "cost": float|None, "x", "y"} in reference pixels (524 x 868), or None for a hold.
"""
from __future__ import annotations

import math
from typing import Optional

import numpy as np

REF_W, REF_H = 524.0, 868.0
CENTRE_X, RIVER_Y, TOWER_Y = 262.0, 386.0, 545.0
ZONES = (240.0, RIVER_Y, 480.0)                    # their back | their side | our side near the river | our tower zone
NEAR_PX = 80.0                                      # about 2.7 tiles
N_LANE, N_GLOBAL, N_ACTION = 23, 6, 24
N_FEATS = 2 * N_LANE + N_GLOBAL + N_ACTION

_PROFILE: dict = {}


def lane_of(x: float) -> str:
    return "left" if x < CENTRE_X else "right"


def zone_of(y: float) -> int:
    return sum(1 for z in ZONES if y >= z)


def _f(v, default=0.0) -> float:
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) else default


def card_vec(card: Optional[str], cost: Optional[float], kb: Optional[dict]) -> list:
    """14 numbers describing a card by what it is, not by its name, so cards never seen in training still get a sensible row."""
    key = (card, cost)
    if key in _PROFILE:
        return _PROFILE[key]
    v = [0.0] * 14
    p = None
    if card:
        try:
            import cardlogic
            p = cardlogic.profile(card, kb or {"cards": {}})
        except Exception:      # noqa: BLE001
            p = None
    c = _f(cost, _f(getattr(p, "cost", None), 3.5))
    if p is not None:
        kind, uk = getattr(p, "kind", None), str(getattr(p, "unit_kind", None) or "")
        hp, dmg, rng, cnt = _f(getattr(p, "hp", None)), _f(getattr(p, "dmg", None)), _f(getattr(p, "range", None)), _f(getattr(p, "count", None), 1.0)
        troop = kind in ("troop", "champion")
        v[0] = 1.0 if (getattr(p, "is_wincon", False) or uk.startswith("wc")) else 0.0
        v[1] = 1.0 if uk == "pressure" else 0.0
        v[2] = 1.0 if troop and hp >= 1400 else 0.0
        v[3] = 1.0 if cnt >= 3 else 0.0
        v[4] = 1.0 if troop and rng >= 3.0 else 0.0
        v[5] = 1.0 if getattr(p, "splash", False) else 0.0
        v[6] = 1.0 if getattr(p, "flying", False) else 0.0
        v[7] = 1.0 if kind == "spell" else 0.0
        v[8] = 1.0 if kind == "building" else 0.0
        v[9] = 1.0 if getattr(p, "hits_air", False) else 0.0
        v[11] = min(hp, 4000.0) / 3000.0
        v[12] = min(dmg, 800.0) / 500.0
        v[13] = min(cnt, 15.0) / 5.0
    v[10] = c / 10.0
    _PROFILE[key] = v
    return v


def _lane_vec(frame: dict, lane: str, kb: Optional[dict]) -> list:
    tw, loss = frame.get("towers") or {}, frame.get("loss") or {}
    v = [_f(tw.get("your_" + lane), 0.0), _f(tw.get("enemy_" + lane), 0.0), min(_f(loss.get("your_" + lane)), 400.0) / 200.0]
    cnt = {(tm, z): [0.0, 0.0] for tm in ("enemy", "friendly") for z in range(4)}
    value, air, big = 0.0, 0.0, 0.0
    costs = (kb or {}).get("cards") or {}
    for u in frame.get("units") or []:
        if lane_of(u["x"]) != lane or u.get("team") not in ("enemy", "friendly"):
            continue
        c = cnt[(u["team"], zone_of(u["y"]))]
        c[0] += 1.0
        c[1] += _f(u.get("hp"), 1.0)
        if u["team"] == "enemy" and u["y"] >= RIVER_Y:
            row = costs.get(u.get("type")) or {}
            value += _f(row.get("cost"), 3.0) / max(1.0, _f(row.get("count"), 1.0)) if u.get("type") else 1.5
            air += 1.0 if u.get("air") else 0.0
            big += 1.0 if _f(row.get("cost")) >= 5 else 0.0
    for tm in ("enemy", "friendly"):
        for z in range(4):
            v += [min(cnt[(tm, z)][0], 8.0) / 4.0, min(cnt[(tm, z)][1], 8.0) / 4.0]
    v += [min(value, 15.0) / 5.0, min(air, 4.0) / 2.0, min(big, 2.0), 1.0 if _f(tw.get("your_" + lane), 1.0) <= 0.0 else 0.0]
    return v                                           # 3 + 16 + 4 = 23


def presence(frame: dict, lane: str) -> float:
    return sum(1.0 for u in frame.get("units") or [] if u.get("team") == "enemy" and lane_of(u["x"]) == lane and u["y"] >= RIVER_Y - 60)


def features(frame: dict, play: Optional[dict], kb: Optional[dict] = None) -> np.ndarray:
    if play is not None:
        a = lane_of(_f(play.get("x"), CENTRE_X))
    else:
        a = "left" if presence(frame, "left") >= presence(frame, "right") else "right"
    b = "right" if a == "left" else "left"
    t = _f(frame.get("t"))
    g = [_f(frame.get("elixir"), 5.0) / 10.0, min(t, 300.0) / 180.0, 1.0 if t >= 120.0 else 0.0, 1.0 if t >= 150.0 else 0.0,
         _f((frame.get("towers") or {}).get("your_king"), 1.0), min(_f(frame.get("opp_spent")), 15.0) / 10.0]
    act = [0.0] * N_ACTION
    if play is None:
        act[0] = 1.0
    else:
        x, y = _f(play.get("x"), CENTRE_X), _f(play.get("y"), TOWER_Y)
        act[1 + zone_of(y)] = 1.0                                              # 1..4
        foes = [u for u in frame.get("units") or [] if u.get("team") == "enemy"]
        mine = [u for u in frame.get("units") or [] if u.get("team") == "friendly" and lane_of(u["x"]) == a]
        d = [math.hypot(u["x"] - x, u["y"] - y) for u in foes]
        act[5] = min(sum(1.0 for v in d if v <= NEAR_PX), 6.0) / 3.0
        act[6] = min(min(d), 400.0) / 300.0 if d else 1.5
        act[7] = min(sum(1.0 for u in mine if u["y"] < y), 4.0) / 2.0          # ours ahead of the drop
        act[8] = min(sum(1.0 for u in mine if u["y"] >= y), 4.0) / 2.0
        act[9] = abs(x - CENTRE_X) / CENTRE_X                                  # 0 centre .. 1 edge
        act[10:24] = card_vec(play.get("card"), play.get("cost"), kb)
    return np.asarray(_lane_vec(frame, a, kb) + _lane_vec(frame, b, kb) + g + act, dtype=np.float32)


def frame_from_state(state: dict, opp_spent: float = 0.0) -> dict:
    """The live recorder state (state/latest.json) as a frame."""
    units = []
    for team, key in (("enemy", "enemy_units"), ("friendly", "friendly_units")):
        for u in state.get(key) or []:
            if isinstance(u, dict) and not u.get("stale") and isinstance(u.get("x"), (int, float)) and isinstance(u.get("y"), (int, float)):
                units.append({"team": team, "x": float(u["x"]), "y": float(u["y"]), "hp": u.get("hp"), "type": u.get("type"),
                              "air": ((u.get("coarse") or {}).get("air_ground") == "air")})
    return {"elixir": state.get("elixir"), "t": state.get("game_t") if isinstance(state.get("game_t"), (int, float)) else state.get("t"),
            "towers": state.get("towers") or {}, "loss": state.get("hp_loss_rate") or {}, "units": units, "opp_spent": opp_spent}
