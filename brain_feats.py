"""Features for the trained play scorer ("brain"): one vector per (board, candidate play).

The same function builds the training rows (tools/brain_data.py, from archived matches) and the live rows (brain.py, from the recorder
state), so the model always sees what it was trained on. Everything is lane-relative: "lane A" is the lane of the candidate play (for a
hold: the lane with more enemy presence on our half), "lane B" the other one, so left and right share what is learned.

A frame is a plain dict: {"elixir", "t", "towers": {your_left, your_right, enemy_left, enemy_right, your_king}, "loss": {your_left,
your_right}, "units": [{"team": "enemy"|"friendly", "x", "y", "hp", "type", "air"}], "opp_spent": elixir the opponent played in the last 8 s,
and (version 2, all optional) "opp_elixir": the opponent elixir estimate, "since_ours" / "since_theirs": seconds since our last card / their
last deploy, "hand": [{"card", "cost"}] the cards we hold}. A play is {"card": name|None, "cost": float|None, "x", "y"} in reference pixels
(524 x 868), or None for a hold.

Version 2 (2026-12-07): lanes split at the measured arena centre (290.7 px, clash_recorder.tiles), not at half the window (262 px: units in
the 29 px between were counted in the wrong lane); elixir value per lane and side; opponent elixir and our lead; time since the last plays;
what else was in hand; for the play: elixir left, counter-push value ahead of it, whether the card can hit the nearest enemy, the elixir it
can reach, and the trade that implies.

Version 3 (2026-12-07, later): one more global, "hand_known" (1 for our own plays; 0 for the opponent's plays, mirrored into our seat by
mirror_frame(), whose hand nobody sees: the hand block is then all zeros). Training also uses the OPPONENT's archived deploys this way
(tools/brain_data.py, kind 3), which brings human plays and many more cards into the set.
"""
from __future__ import annotations

import math
from typing import Optional

import numpy as np

try:
    from clash_recorder import tiles as _T
    CENTRE_X = float(_T.CENTRE_X)                   # 290.7: the arena is offset in the window
    TILE_PX = float(_T.ROW_PITCH)
    KING_BACK_Y = float(_T.tile_to_ref(0, _T.TOWERS["own_king"][3])[1])     # our king tower's last row
    OWN_TOWER_XY = {ln: _T.tile_to_ref((_T.TOWERS["own_" + ln][0] + _T.TOWERS["own_" + ln][1]) / 2.0,
                                       (_T.TOWERS["own_" + ln][2] + _T.TOWERS["own_" + ln][3]) / 2.0) for ln in ("left", "right")}
    HALF_W = float(_T.TILE_W * _T.COLS / 2.0)
except Exception:          # noqa: BLE001  (the tests always have it; keep the module importable on its own)
    CENTRE_X, TILE_PX, KING_BACK_Y, HALF_W = 290.72, 18.05, 621.0, 198.7
    OWN_TOWER_XY = {"left": (169.3, 545.0), "right": (412.2, 545.0)}

REF_W, REF_H = 524.0, 868.0
RIVER_Y, TOWER_Y = 386.0, 545.0
ZONES = (240.0, RIVER_Y, 480.0)                    # their back | their side | our side near the river | our tower zone
NEAR_PX = 80.0                                      # about 2.7 tiles
REACH_TILES = 3.0                                   # a troop's "reach" for the trade feature (a spell uses its own radius)
VERSION = 4
N_LANE, N_GLOBAL, N_ACTION = 26, 17, 44
N_FEATS = 2 * N_LANE + N_GLOBAL + N_ACTION
N_STATE = 2 * N_LANE + N_GLOBAL                     # board-only part (the action block follows)
NOT_ALONE_ROLES = ("support_behind_tank", "counter_push_only", "defence_only", "cycle_filler")

_PROFILE: dict = {}
_INFO: dict = {}
_VALUE: dict = {}


_CS = None
_MATCH: dict = {}


def _cs():
    """Version 4: clash_recorder.cardstats with our card levels and the enemy default level, loaded once; None when unavailable."""
    global _CS
    if _CS is None:
        try:
            import json
            from pathlib import Path as _P
            from clash_recorder import cardstats as cs
            cs.load()
            acct = json.loads((_P(__file__).resolve().parent / "data" / "account_levels.json").read_text(encoding="utf-8"))
            _CS = (cs, acct.get("levels") or {}, int(acct.get("enemy_level_default", 11)))
        except Exception:  # noqa: BLE001
            _CS = False
    return _CS or None


def _spell_dmg(card: str) -> Optional[float]:
    c = _cs()
    if not c:
        return None
    key = ("spell", card)
    if key not in _MATCH:
        try:
            d = c[0].card(card)["spell"]["damage"].get(str(c[1].get(card, c[2])))
            _MATCH[key] = None if d is None else float(d) * (3.0 if card == "Arrows" else 1.0)
        except Exception:  # noqa: BLE001
            _MATCH[key] = None
    return _MATCH[key]


def _unit_hp(t: Optional[str]) -> Optional[float]:
    c = _cs()
    if not c or not t:
        return None
    key = ("hp", t)
    if key not in _MATCH:
        try:
            _MATCH[key] = float(c[0].hp(t, c[2]))
        except Exception:  # noqa: BLE001
            _MATCH[key] = None
    return _MATCH[key]


def _duel(card: str, foe: Optional[str]) -> tuple:
    """(seconds for our card to kill the foe card, seconds for the foe card to kill ours), None where it cannot or is unknown."""
    c = _cs()
    if not c or not card or not foe:
        return None, None
    key = ("duel", card, foe)
    if key not in _MATCH:
        try:
            lv_us, lv_them = int(c[1].get(card, c[2])), c[2]
            _MATCH[key] = (c[0].time_to_kill(card, foe, lv_us, lv_them), c[0].time_to_kill(foe, card, lv_them, lv_us))
        except Exception:  # noqa: BLE001
            _MATCH[key] = (None, None)
    return _MATCH[key]


def _card_power(card: str) -> tuple:
    c = _cs()
    if not c or not card:
        return 0.0, 0.0
    key = ("pow", card)
    if key not in _MATCH:
        try:
            lv = int(c[1].get(card, c[2]))
            _MATCH[key] = (float(c[0].group_dps(card, lv) or 0.0), float(c[0].group_hp(card, lv) or 0.0))
        except Exception:  # noqa: BLE001
            _MATCH[key] = (0.0, 0.0)
    return _MATCH[key]


def lane_of(x: float) -> str:
    return "left" if x < CENTRE_X else "right"


def zone_of(y: float) -> int:
    return sum(1 for z in ZONES if y >= z)


def _f(v, default=0.0) -> float:
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) else default


def _profile(card):
    if not card:
        return None
    try:
        import cardlogic
        return cardlogic.profile(card, None)
    except Exception:      # noqa: BLE001
        return None


def card_info(card: Optional[str], kb: Optional[dict] = None) -> dict:
    """What the scorer and the option generator need to know of a card (cached): kind, cost, air, radius, attack role."""
    if card in _INFO:
        return _INFO[card]
    p = _profile(card)
    row = ((kb or {}).get("cards") or {}).get(card) or {}
    info = {"kind": getattr(p, "kind", None) or (row.get("kind") if row else None) or "troop",
            "cost": _f(row.get("cost"), _f(getattr(p, "cost", None), 0.0)) or None,
            "hits_air": bool(getattr(p, "hits_air", False)), "hits_ground": bool(getattr(p, "hits_ground", True)),
            "buildings_only": bool(getattr(p, "buildings_only", False)), "radius": _f(getattr(p, "radius", None), 0.0),
            "tower_dmg": _f(getattr(p, "tower_dmg", None), 0.0), "wincon": bool(p is not None and p.is_wincon),
            "role": getattr(p, "attack_role", None), "known": p is not None and getattr(p, "source", "generic") != "generic"}
    if card:
        _INFO[card] = info
    return info


def unit_value(typ: Optional[str], kb: Optional[dict] = None) -> float:
    """Elixir worth of ONE unit of a card (cost / count); 1.5 for an unnamed unit."""
    if not typ:
        return 1.5
    if typ in _VALUE:
        return _VALUE[typ]
    row = ((kb or {}).get("cards") or {}).get(typ) or {}
    p = _profile(typ)
    cost = _f(row.get("cost"), _f(getattr(p, "cost", None), 3.0))
    cnt = max(1.0, _f(getattr(p, "count", None), _f(row.get("count"), 1.0)))
    _VALUE[typ] = v = cost / cnt
    return v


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
    value, air, big, incoming, ours, ours_far = 0.0, 0.0, 0.0, 0.0, 0.0, 0.0
    for u in frame.get("units") or []:
        if lane_of(u["x"]) != lane or u.get("team") not in ("enemy", "friendly"):
            continue
        c = cnt[(u["team"], zone_of(u["y"]))]
        hp = _f(u.get("hp"), 1.0)
        c[0] += 1.0
        c[1] += hp
        val = unit_value(u.get("type"), kb) * min(max(hp, 0.1), 1.0)
        if u["team"] == "enemy":
            if u["y"] >= RIVER_Y:
                value += val
                air += 1.0 if u.get("air") else 0.0
                big += 1.0 if unit_value(u.get("type"), kb) >= 5 else 0.0
            else:
                incoming += val
        else:
            ours += val
            if u["y"] < RIVER_Y:
                ours_far += val
    for tm in ("enemy", "friendly"):
        for z in range(4):
            v += [min(cnt[(tm, z)][0], 8.0) / 4.0, min(cnt[(tm, z)][1], 8.0) / 4.0]
    v += [min(value, 15.0) / 5.0, min(air, 4.0) / 2.0, min(big, 2.0), 1.0 if _f(tw.get("your_" + lane), 1.0) <= 0.0 else 0.0,
          min(incoming, 15.0) / 5.0, min(ours, 15.0) / 5.0, min(ours_far, 15.0) / 5.0]
    return v                                           # 3 + 16 + 7 = 26


def presence(frame: dict, lane: str) -> float:
    return sum(1.0 for u in frame.get("units") or [] if u.get("team") == "enemy" and lane_of(u["x"]) == lane and u["y"] >= RIVER_Y - 60)


def _hand_vec(frame: dict, elixir: float, kb: Optional[dict]) -> list:
    n, spell, bld, wc, air, cheapest = 0.0, 0.0, 0.0, 0.0, 0.0, 10.0
    for h in frame.get("hand") or []:
        if not isinstance(h, dict):
            continue
        info = card_info(h.get("card"), kb)
        cost = _f(h.get("cost"), _f(info["cost"], 0.0))
        if cost <= 0:
            continue
        cheapest = min(cheapest, cost)
        if cost > elixir:
            continue
        n += 1.0
        spell = max(spell, 1.0 if info["kind"] == "spell" else 0.0)
        bld = max(bld, 1.0 if info["kind"] == "building" else 0.0)
        wc = max(wc, 1.0 if info["wincon"] else 0.0)
        air = max(air, 1.0 if info["hits_air"] and info["kind"] != "spell" else 0.0)
    return [n / 4.0, spell, bld, wc, air, cheapest / 10.0]


def board(frame: dict, kb: Optional[dict] = None) -> dict:
    """The play-independent part, computed once per frame: both lane blocks and the globals (rank() scores many plays on one board)."""
    t = _f(frame.get("t"))
    el = _f(frame.get("elixir"), 5.0)
    opp = _f(frame.get("opp_elixir"), el)
    g = [el / 10.0, min(t, 300.0) / 180.0, 1.0 if t >= 120.0 else 0.0, 1.0 if t >= 150.0 else 0.0,
         _f((frame.get("towers") or {}).get("your_king"), 1.0), min(_f(frame.get("opp_spent")), 15.0) / 10.0,
         opp / 10.0, (el - opp) / 10.0, min(_f(frame.get("since_ours"), 20.0), 20.0) / 20.0, min(_f(frame.get("since_theirs"), 20.0), 20.0) / 20.0]
    known = frame.get("hand_known", True) is not False
    g += _hand_vec(frame, el, kb) if known else [0.0] * 6
    g.append(1.0 if known else 0.0)
    foes = [u for u in frame.get("units") or [] if u.get("team") == "enemy"]
    return {"lane": {ln: _lane_vec(frame, ln, kb) for ln in ("left", "right")}, "g": g, "el": el, "opp": opp, "foes": foes,
            "foe_val": [unit_value(u.get("type"), kb) * min(max(_f(u.get("hp"), 1.0), 0.1), 1.0) for u in foes],
            "mine": [u for u in frame.get("units") or [] if u.get("team") == "friendly"],
            "hold_lane": "left" if presence(frame, "left") >= presence(frame, "right") else "right",
            "attacked": {ln: any(lane_of(u["x"]) == ln and u["y"] >= RIVER_Y for u in foes) for ln in ("left", "right")}}


def action_vec(bd: dict, play: Optional[dict], kb: Optional[dict] = None) -> list:
    act = [0.0] * N_ACTION
    if play is None:
        act[0] = 1.0
        act[24] = bd["el"] / 10.0
        act[25] = (bd["el"] - bd["opp"]) / 10.0
        return act
    x, y = _f(play.get("x"), CENTRE_X), _f(play.get("y"), TOWER_Y)
    a = lane_of(x)
    card = play.get("card")
    info = card_info(card, kb)
    cost = _f(play.get("cost"), _f(info["cost"], 3.5))
    act[1 + zone_of(y)] = 1.0                                              # 1..4
    foes = bd["foes"]
    mine = [u for u in bd["mine"] if lane_of(u["x"]) == a]
    d = [math.hypot(u["x"] - x, u["y"] - y) for u in foes]
    act[5] = min(sum(1.0 for v in d if v <= NEAR_PX), 6.0) / 3.0
    act[6] = min(min(d), 400.0) / 300.0 if d else 1.5
    ahead = [u for u in mine if u["y"] < y]
    act[7] = min(len(ahead), 4.0) / 2.0                                    # ours ahead of the drop
    act[8] = min(sum(1.0 for u in mine if u["y"] >= y), 4.0) / 2.0
    act[9] = min(abs(x - CENTRE_X) / HALF_W, 1.5)                          # 0 centre .. 1 edge
    act[10:24] = card_vec(card, play.get("cost"), kb)
    act[24] = (bd["el"] - cost) / 10.0
    act[25] = (bd["el"] - cost - bd["opp"]) / 10.0
    act[26] = min(sum(unit_value(u.get("type"), kb) * min(max(_f(u.get("hp"), 1.0), 0.1), 1.0) for u in ahead
                      if u["y"] < RIVER_Y + 4 * TILE_PX), 15.0) / 5.0       # counter-push: our units at / past the bridge in front of it
    if d:
        k = int(np.argmin(d))
        near_air = bool(foes[k].get("air"))
        act[28] = 1.0 if near_air else 0.0
        if info["kind"] == "spell":
            act[27] = 1.0
        elif info["buildings_only"]:
            act[27] = 0.0
        else:
            act[27] = 1.0 if (info["hits_air"] if near_air else info["hits_ground"]) else 0.0
    else:
        act[27] = 0.5
    reach = (info["radius"] if info["kind"] == "spell" and info["radius"] > 0 else REACH_TILES) * TILE_PX
    val = sum(v for v, dd in zip(bd["foe_val"], d) if dd <= reach)
    act[29] = min(val, 15.0) / 5.0
    act[30] = max(min(val - cost, 10.0), -10.0) / 5.0
    act[31] = 1.0 if y > KING_BACK_Y else 0.0
    act[32] = 1.0 if y < RIVER_Y else 0.0
    tx, ty = OWN_TOWER_XY[a]
    act[33] = min(math.hypot(x - tx, y - ty) / TILE_PX, 20.0) / 10.0
    act[34] = 1.0 if bd["attacked"][a] else 0.0
    act[35] = 1.0 if info["role"] in NOT_ALONE_ROLES and not ahead else 0.0
    # ---- version 4: card-vs-card knowledge from the stats table (clash_recorder.cardstats) ----
    if info["kind"] == "spell" and card:
        dmg = _spell_dmg(card)
        killed, swarm = 0.0, 0
        for u, v, dd in zip(foes, bd["foe_val"], d):
            if dd > reach:
                continue
            h = _unit_hp(u.get("type"))
            hp_now = None if h is None else h * min(max(_f(u.get("hp"), 1.0), 0.05), 1.0)
            if dmg is not None and hp_now is not None and hp_now <= dmg:
                killed += v
            if h is not None and h <= 300.0:
                swarm += 1
        act[36] = min(killed, 15.0) / 5.0                                  # elixir value the spell KILLS (not just touches)
        act[37] = killed / val if val > 1e-6 else 0.0                       # share of the touched value that dies
        act[38] = min(swarm, 8) / 4.0                                       # small units in the radius
    elif d and card:
        k = int(np.argmin(d))
        ttk, ttd = _duel(card, foes[k].get("type"))
        act[39] = (min(ttk, 20.0) / 10.0) if ttk is not None else 2.5     # our card kills the nearest enemy in ... s
        act[40] = (min(ttd, 20.0) / 10.0) if ttd is not None else 2.5     # the nearest enemy kills our card in ... s
        act[41] = 1.0 if (ttk is not None and (ttd is None or ttk < ttd)) else 0.0
    if card and info["kind"] != "spell":
        g_dps, g_hp = _card_power(card)
        act[42] = min(g_dps, 1500.0) / 500.0
        act[43] = min(g_hp, 6000.0) / 2000.0
    return act


def features(frame: dict, play: Optional[dict], kb: Optional[dict] = None, bd: Optional[dict] = None) -> np.ndarray:
    bd = bd if bd is not None else board(frame, kb)
    a = lane_of(_f(play.get("x"), CENTRE_X)) if play is not None else bd["hold_lane"]
    b = "right" if a == "left" else "left"
    return np.asarray(bd["lane"][a] + bd["lane"][b] + bd["g"] + action_vec(bd, play, kb), dtype=np.float32)


_SWAP = {"your_left": "enemy_left", "your_right": "enemy_right", "your_king": "enemy_king"}
_SWAP.update({v: k for k, v in list(_SWAP.items())})


def mirror_y(y: float) -> float:
    """The arena mirrors about the river (tiles: row r <-> 31 - r, towers at 214.5 / 557.5 px = 2 x 386). Left stays left: the opponent's
    left from their seat is our right, but every feature is lane-relative and their screen-left tower faces our screen-left one."""
    return 2.0 * RIVER_Y - float(y)


def mirror_frame(frame: dict, our_spent: Optional[float] = None) -> dict:
    """The board seen from the opponent's seat, written as if it were ours: y mirrored about the river, teams swapped, towers and loss
    rates swapped, elixir <-> opponent estimate, the 'since' clocks swapped, hand unknown. our_spent: what WE played in the last 8 s,
    which becomes their 'opp_spent'."""
    units = [dict(u, y=round(mirror_y(u["y"]), 1), team={"enemy": "friendly", "friendly": "enemy"}.get(u.get("team"), u.get("team")))
             for u in frame.get("units") or []]
    sw = lambda d: {_SWAP.get(k, k): v for k, v in (d or {}).items()}
    return {"elixir": frame.get("opp_elixir"), "opp_elixir": frame.get("elixir"), "t": frame.get("t"), "towers": sw(frame.get("towers")),
            "loss": sw(frame.get("loss")), "units": units, "opp_spent": _f(our_spent), "since_ours": frame.get("since_theirs"),
            "since_theirs": frame.get("since_ours"), "hand": [], "hand_known": False}


def frame_from_state(state: dict, opp_spent: Optional[float] = None) -> dict:
    """The live recorder state (state/latest.json) as a frame."""
    units = []
    for team, key in (("enemy", "enemy_units"), ("friendly", "friendly_units")):
        for u in state.get(key) or []:
            if isinstance(u, dict) and not u.get("stale") and isinstance(u.get("x"), (int, float)) and isinstance(u.get("y"), (int, float)):
                units.append({"team": team, "x": float(u["x"]), "y": float(u["y"]), "hp": u.get("hp"), "type": u.get("type"),
                              "air": ((u.get("coarse") or {}).get("air_ground") == "air")})
    now = _f(state.get("t"), float("nan"))
    opp = state.get("opponent") if isinstance(state.get("opponent"), dict) else {}
    if opp_spent is None:      # the opponent model's recent deploys (recorder clock), as the archives' enemy_deploy events give it
        opp_spent = sum(_f(r.get("cost")) for r in opp.get("recent") or [] if isinstance(r, dict) and 0.0 <= now - _f(r.get("t"), -99.0) <= 8.0)
    last = state.get("last_spend") if isinstance(state.get("last_spend"), dict) else {}
    hand = [{"card": h.get("card"), "cost": h.get("cost")} for h in state.get("hand") or [] if isinstance(h, dict) and h.get("state", "card") == "card"]
    return {"elixir": state.get("elixir"), "t": state.get("game_t") if isinstance(state.get("game_t"), (int, float)) else state.get("t"),
            "towers": state.get("towers") or {}, "towers_src": state.get("towers_src") or {}, "towers_abs": state.get("towers_abs") or {},
            "loss": state.get("hp_loss_rate") or {}, "units": units, "opp_spent": opp_spent,
            "opp_elixir": opp.get("elixir_est"), "since_ours": now - _f(last.get("t"), now - 20.0),
            "since_theirs": now - _f(opp.get("last_deploy_t"), now - 20.0), "hand": hand}
