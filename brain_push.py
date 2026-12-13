"""Learned push timing evaluator: PUSH NOW (lane, win condition, optional support) vs HOLD.

    score(state, kb)  -> {"hold": {...}, "push": [{lane, card, support, net, taken, win, d_net, d_win}, ...], "best": {...}}

Predictions per option: "net" = tower damage dealt minus taken over the next 20 s (hp), "taken" = our tower damage over 20 s (hp, the
risk of pushing), "win" = match win probability (linear, clipped); d_net / d_win are push minus hold.
Trained by tools/train_brain_push.py on moments extracted by tools/brain_push_data.py (weights: data/brain/push.npz).
Cards and units are described by what they are (brain_defense.prof over cardlogic.profile), never by name. Reads only; nothing here touches
the game. Not wired into the advisor (see the task report for the proposed off-by-default adv_attack gate).
"""
from __future__ import annotations

import math
from pathlib import Path

import numpy as np

import brain_defense as bdf

try:
    import cardlogic as _cl
except Exception:                                      # pragma: no cover
    _cl = None

ROOT = Path(__file__).resolve().parent
WEIGHTS = ROOT / "data" / "brain" / "push.npz"
VERSION = 1
RIVER_Y, CENTER_X, TILE_PX = bdf.RIVER_Y, bdf.CENTER_X, bdf.TILE_PX
SUPPORT_S = 5.0                                         # a support card counts if played in the push lane within this many seconds

_WC: dict = {}


def is_wc(name, kb=None) -> bool:
    """A win condition: cardlogic role win_condition and not a spell."""
    if not name:
        return False
    if name not in _WC:
        ok = False
        if _cl is not None:
            try:
                p = _cl.profile(name, kb)
                ok = bool(p and ("win_condition" in (p.roles or set()) or p.role == "win_condition") and p.kind != "spell")
            except Exception:
                ok = False
        _WC[name] = ok
    return _WC[name]


def lane_of(x) -> str:
    return bdf.lane_of(x)


def _num(v, d=None):
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) else d


N_BOARD = 20
N_ACT = 26
N_FEATS = N_BOARD + N_ACT
FEAT_NAMES = (
    "bias", "elixir", "opp_elixir", "elixir_lead", "game_t", "double", "overtime", "our_min_tower", "enemy_min_tower", "crowns_diff",
    "threat_hp_k", "friends_over_n", "friends_home_hp_k", "enemy_home_n", "enemy_building", "since_ours", "since_theirs", "opp_spent",
    "wc_in_hand", "support_in_hand",
    "push", "wc_hp_k", "wc_cost", "wc_speed", "wc_bld_only", "lane_tower", "lane_guard_n", "lane_building", "lane_guard_hp_k",
    "lane_friend_hp_k", "lane_friend_dps", "elixir_after", "opp_el_x_push", "threat_x_push", "double_x_push", "bridge", "lane_weaker",
    "support_afford_n", "lead_x_push", "since_theirs_x_push", "crowns_x_push", "our_tower_x_push", "sup_played", "sup_hp_k", "sup_dps",
    "sup_hits_air",
)
assert len(FEAT_NAMES) == N_FEATS


def _towers(towers: dict):
    t = towers or {}
    g = lambda k: _num(t.get(k), 1.0)
    return {k: g(k) for k in ("your_left", "your_right", "enemy_left", "enemy_right")}


def board_features(fr: dict, kb=None) -> np.ndarray:
    """fr: {elixir, opp_elixir, t (game s), towers, units [{team, x, y, type, hp}], since_ours, since_theirs, opp_spent, hand}."""
    v = np.zeros(N_BOARD)
    tw = _towers(fr.get("towers"))
    el = _num(fr.get("elixir"), 5.0)
    oe = _num(fr.get("opp_elixir"), 5.0)
    t = _num(fr.get("t"), 0.0)
    units = fr.get("units") or []
    v[0] = 1.0
    v[1], v[2], v[3] = el / 10, oe / 10, (el - oe) / 10
    v[4], v[5], v[6] = min(t, 300.0) / 180.0, float(t >= 120.0), float(t >= 180.0)
    v[7] = min(tw["your_left"], tw["your_right"])
    v[8] = min(tw["enemy_left"], tw["enemy_right"])
    v[9] = (sum(tw[k] <= 0.0 for k in ("enemy_left", "enemy_right")) - sum(tw[k] <= 0.0 for k in ("your_left", "your_right")))
    en = [u for u in units if u.get("team") == "enemy"]
    fd = [u for u in units if u.get("team") == "friendly"]
    v[10] = sum(bdf.prof(u.get("type"), kb)["hp"] for u in en if float(u["y"]) >= RIVER_Y - 30
                and not bdf.prof(u.get("type"), kb)["building"]) / 1000.0
    v[11] = min(sum(1 for u in fd if float(u["y"]) < RIVER_Y), 8) / 4.0
    v[12] = sum(bdf.prof(u.get("type"), kb)["hp"] for u in fd if float(u["y"]) >= RIVER_Y) / 1000.0
    v[13] = min(sum(1 for u in en if float(u["y"]) < RIVER_Y), 8) / 4.0
    v[14] = float(any(bdf.prof(u.get("type"), kb)["building"] for u in en if float(u["y"]) < RIVER_Y))
    v[15] = min(_num(fr.get("since_ours"), 20.0), 20.0) / 10.0
    v[16] = min(_num(fr.get("since_theirs"), 20.0), 20.0) / 10.0
    v[17] = min(_num(fr.get("opp_spent"), 0.0), 15.0) / 10.0
    hand = [h.get("card") for h in fr.get("hand") or [] if isinstance(h, dict)]
    v[18] = sum(is_wc(c, kb) for c in hand)
    v[19] = sum(1 for c in hand if c and not is_wc(c, kb) and not bdf.prof(c, kb)["spell"] and not bdf.prof(c, kb)["building"])
    return v


def action_features(fr: dict, push: dict | None, kb=None) -> np.ndarray:
    """push: {"card", "x", "y", "support": card or None} or None (hold)."""
    a = np.zeros(N_ACT)
    if not push or not push.get("card"):
        return a
    p = bdf.prof(push["card"], kb)
    x, y = _num(push.get("x"), CENTER_X), _num(push.get("y"), 500.0)
    ln = lane_of(x)
    tw = _towers(fr.get("towers"))
    el = _num(fr.get("elixir"), 5.0)
    oe = _num(fr.get("opp_elixir"), 5.0)
    t = _num(fr.get("t"), 0.0)
    units = fr.get("units") or []
    en_lane = [u for u in units if u.get("team") == "enemy" and float(u["y"]) < RIVER_Y and lane_of(u["x"]) == ln]
    fd_lane = [u for u in units if u.get("team") == "friendly" and lane_of(u["x"]) == ln]
    other = "right" if ln == "left" else "left"
    a[0] = 1.0
    a[1] = p["hp"] * p["count"] / 1000.0
    a[2] = p["cost"] / 5.0
    a[3] = p["speed"] / 2.0
    a[4] = p["bld_only"]
    a[5] = tw["enemy_" + ln]
    nb = [u for u in en_lane if not bdf.prof(u.get("type"), kb)["building"]]
    a[6] = min(len(nb), 8) / 4.0
    a[7] = float(any(bdf.prof(u.get("type"), kb)["building"] for u in units if u.get("team") == "enemy" and float(u["y"]) < RIVER_Y))
    a[8] = sum(bdf.prof(u.get("type"), kb)["hp"] for u in nb) / 1000.0
    a[9] = sum(bdf.prof(u.get("type"), kb)["hp"] for u in fd_lane) / 1000.0
    a[10] = sum(bdf.prof(u.get("type"), kb)["dps"] / bdf.prof(u.get("type"), kb)["count"] for u in fd_lane) / 300.0
    a[11] = (el - p["cost"]) / 10.0
    a[12] = oe / 10.0
    a[13] = sum(bdf.prof(u.get("type"), kb)["hp"] for u in units if u.get("team") == "enemy" and float(u["y"]) >= RIVER_Y - 30
                and not bdf.prof(u.get("type"), kb)["building"]) / 1000.0
    a[14] = float(t >= 120.0)
    a[15] = float(y < 440.0)
    a[16] = float(tw["enemy_" + ln] < tw["enemy_" + other] - 0.05)
    hand = [h.get("card") for h in fr.get("hand") or [] if isinstance(h, dict)]
    a[17] = sum(1 for c in hand if c and c != push["card"] and not bdf.prof(c, kb)["spell"] and bdf.prof(c, kb)["cost"] <= el - p["cost"] + 3.0)
    a[18] = (el - oe) / 10.0
    a[19] = min(_num(fr.get("since_theirs"), 20.0), 20.0) / 10.0
    a[20] = (sum(tw[k] <= 0.0 for k in ("enemy_left", "enemy_right")) - sum(tw[k] <= 0.0 for k in ("your_left", "your_right")))
    a[21] = min(tw["your_left"], tw["your_right"])
    s = push.get("support")
    if s:
        sp = bdf.prof(s, kb)
        a[22] = 1.0
        a[23] = sp["hp"] * sp["count"] / 1000.0
        a[24] = sp["dps"] / 300.0
        a[25] = sp["hits_air"]
    return a


def features(fr: dict, push: dict | None, kb=None) -> np.ndarray:
    return np.concatenate([board_features(fr, kb), action_features(fr, push, kb)])


# ---- model: brain_defense's ridge + boosted stumps, three targets (net k-hp, taken k-hp, win) -------------------------------------
fit = bdf.fit
Model = bdf.Model
_MODEL = None


def load(path: Path = WEIGHTS):
    global _MODEL
    if _MODEL is not None and getattr(_MODEL, "_path", None) == str(path):
        return _MODEL
    try:
        z = np.load(path, allow_pickle=False)
        if int(z["version"]) != VERSION or int(z["n_feats"]) != N_FEATS:
            return None
        m = Model({k: z[k] for k in ("mu", "sd", "w", "b", "st_f", "st_t", "st_l", "st_r", "lr")})
    except (OSError, KeyError, ValueError):
        return None
    m._path = str(path)
    _MODEL = m
    return m


def state_frame(state: dict) -> dict:
    """The advisor state (enemy_units / friendly_units lists, elixir, opp_elixir, towers, hand, game_t) as a training frame."""
    units = []
    for key, team in (("enemy_units", "enemy"), ("friendly_units", "friendly")):
        for u in state.get(key) or []:
            if isinstance(u, dict) and not u.get("stale") and isinstance(u.get("x"), (int, float)) and isinstance(u.get("y"), (int, float)):
                units.append({"team": team, "x": float(u["x"]), "y": float(u["y"]), "type": u.get("type"), "hp": u.get("hp")})
    return {"elixir": state.get("elixir"), "opp_elixir": state.get("opp_elixir"), "t": state.get("game_t", state.get("t")),
            "towers": state.get("towers") or {}, "units": units, "since_ours": state.get("since_ours"),
            "since_theirs": state.get("since_theirs"), "opp_spent": state.get("opp_spent"), "hand": state.get("hand") or []}


PUSH_SPOT = {"bld_only_slow": 520.0, "fast": 420.0}


def push_spot(card: str, lane: str, kb=None) -> tuple:
    """Where the win condition goes: slow tanks behind the princess tower, fast ones at the bridge."""
    p = bdf.prof(card, kb)
    y = PUSH_SPOT["fast"] if p["speed"] >= 1.5 else PUSH_SPOT["bld_only_slow"]
    return bdf.LANE_X[lane], y


def _out(p) -> dict:
    return {"net": round(float(p[0]) * 1000.0, 1), "taken": round(max(0.0, float(p[1])) * 1000.0, 1),
            "win": round(float(min(1.0, max(0.0, p[2]))), 3)}


def score(state: dict, kb=None, model=None) -> dict | None:
    """Hold vs every (lane x affordable win condition in hand x {no support, best affordable support}). None without weights."""
    m = model or load()
    if m is None:
        return None
    fr = state_frame(state)
    el = _num(fr.get("elixir"), 0.0)
    hold = _out(m.predict(features(fr, None, kb))[0])
    hand = [h for h in fr["hand"] if isinstance(h, dict) and h.get("card") and h.get("state", "card") == "card"]
    out = []
    for h in hand:
        c = h["card"]
        if not is_wc(c, kb) or bdf.prof(c, kb)["cost"] > el + 1e-6:
            continue
        left = el - bdf.prof(c, kb)["cost"]
        sups = [None] + sorted({s["card"] for s in hand if s["card"] != c and not is_wc(s["card"], kb) and not bdf.prof(s["card"], kb)["spell"]
                                and not bdf.prof(s["card"], kb)["building"] and bdf.prof(s["card"], kb)["cost"] <= left + 2.0})
        for ln in ("left", "right"):
            x, y = push_spot(c, ln, kb)
            for s in sups:
                r = _out(m.predict(features(fr, {"card": c, "x": x, "y": y, "support": s}, kb))[0])
                r.update({"lane": ln, "card": c, "slot": h.get("slot"), "x": x, "y": y, "support": s,
                          "d_net": round(r["net"] - hold["net"], 1), "d_win": round(r["win"] - hold["win"], 3)})
                out.append(r)
    out.sort(key=lambda r: -r["d_net"])
    return {"hold": hold, "push": out, "best": out[0] if out else None}
