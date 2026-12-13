"""Learned defence evaluator: predicted tower damage taken from an enemy push (and the elixir trade) for a candidate first answer.

    score(state, kb, candidate)      -> {"dmg": hp the lane's princess tower is predicted to lose, "trade": their spent - ours (elixir), ...}
    rank_answers(state, kb, hand)    -> candidates (card x placement, plus "hold") sorted best first

Trained by tools/train_brain_defense.py on pushes extracted by tools/brain_defense_data.py (weights: data/brain/defense.npz).
Units and cards are described by what they are (cardlogic.profile: hp, dps, range, air / ground / buildings, splash, count, speed), never by
name, so a card or attacker the archives never saw still gets a score. Reads only; nothing here touches the game.
Not wired into the advisor: see the report of the task that made it for how adv_defense could call it behind an off-by-default gate.
"""
from __future__ import annotations

import math
from pathlib import Path

import numpy as np

try:
    import cardlogic as _cl
except Exception:                                      # pragma: no cover - cardlogic is part of the project
    _cl = None

ROOT = Path(__file__).resolve().parent
WEIGHTS = ROOT / "data" / "brain" / "defense.npz"
VERSION = 2                 # 2026-12-07 night: + card-knowledge / timing / level inputs; version-1 weights still load

RIVER_Y, TOWER_Y, CENTER_X, TILE_PX = 386.0, 545.0, 290.7, 18.05
LANE_X = {"left": 170.0, "right": 412.0}
PLACEMENTS = ("front", "centre", "bridge", "spell", "none")

_GENERIC = {"cost": 3.5, "hp": 700.0, "dps": 110.0, "range": 1.0, "air": 0.0, "ground": 1.0, "hits_air": 0.0, "bld_only": 0.0,
            "splash": 0.0, "speed": 1.0, "count": 1.0, "spell": 0.0, "building": 0.0, "radius": 0.0, "dmg": 150.0, "known": 0.0}
_PCACHE: dict = {}


def lane_of(x: float) -> str:
    return "left" if float(x) < CENTER_X else "right"


def prof(name, kb: dict | None = None) -> dict:
    """Numbers describing a card / unit type (one unit's hp; dps and hp_total for the whole card)."""
    if not name:
        return dict(_GENERIC)
    if name in _PCACHE:
        return _PCACHE[name]
    d = dict(_GENERIC)
    p = None
    if _cl is not None:
        try:
            p = _cl.profile(name, kb)
        except Exception:
            p = None
    if p is not None:
        hs = p.hit_speed or 1.2
        d.update({"cost": float(p.cost or 3.5), "range": float(p.range or (1.0 if p.kind != "spell" else 0.0)),
                  "air": 1.0 if p.flying else 0.0, "ground": 0.0 if p.flying else 1.0, "hits_air": 1.0 if p.hits_air else 0.0,
                  "bld_only": 1.0 if p.buildings_only else 0.0, "splash": 1.0 if p.splash else 0.0, "speed": float(p.speed or 1.0),
                  "count": float(max(1, p.count or 1)), "spell": 1.0 if p.kind == "spell" else 0.0, "building": 1.0 if p.kind == "building" else 0.0,
                  "radius": float(p.radius or 0.0), "known": 1.0})
        d["hp"] = float(p.hp) if p.hp else (0.0 if p.kind == "spell" else 700.0)
        d["dmg"] = float(p.dmg) if p.dmg else 150.0
        d["dps"] = 0.0 if p.kind == "spell" else d["count"] * d["dmg"] / max(0.3, hs)
        if p.kind == "building" and not p.dmg:
            d["dps"] = 60.0                             # Goblin Cage and friends: the unit inside fights
    _PCACHE[name] = d
    return d


def placement_of(card: str | None, x, y, kb: dict | None = None) -> str:
    if not card:
        return "none"
    if prof(card, kb)["spell"]:
        return "spell"
    if y is None or x is None:
        return "front"
    if float(y) < 440.0:
        return "bridge"
    if abs(float(x) - CENTER_X) < 62.0:
        return "centre"
    return "front"


N_BOARD = 20
N_ANS = 26
N_FEATS = N_BOARD + N_ANS
FEAT_NAMES = (
    # board / push
    "bias", "n_units", "n_untyped", "push_hp_k", "push_dps_c", "max_range", "frac_air", "bld_only", "splash_units", "max_speed",
    "deepest_tiles", "tower_frac", "other_tower_frac", "elixir", "opp_elixir", "late", "friend_n", "friend_hp_k", "opp_spent", "log_hp",
    # answer
    "none", "cost", "spell", "building", "ans_hp_k", "ans_dps_c", "ans_range", "hits_frac", "kill_s_log", "survive_s_log",
    "splash_x_n", "spell_kill_frac", "bldg_vs_bldonly", "air_ok", "dist_tiles", "front", "centre", "bridge", "unit_dist_tower",
    "elixir_left", "dt", "ans_hp_vs_dps", "ranged_vs_melee", "ans_speed", "count_x_splash_enemy", "cheap_vs_push",
)
assert len(FEAT_NAMES) == N_FEATS
N_FEATS_V1 = N_FEATS
# version 2 (appended after the 46 version-1 inputs, so version-1 weights read the first 46)
N_BOARD2 = 10
N_ANS2 = 10
FEAT_NAMES_V2 = (
    "n_swarm", "n_air", "tank_hp", "n_melee", "bridge_tiles", "eta_tower_s", "n_bld_only", "frac_ranged", "elixir_vs_push", "log_n",
    "ans_level", "splash_x_swarm", "air_x_air", "kill_tank_s", "air_miss", "king_adj", "late", "reach_s_minus_eta", "splash_kills_swarm",
    "bldg_x_ground",
)
N_FEATS = N_FEATS_V1 + N_BOARD2 + N_ANS2
FEAT_NAMES = FEAT_NAMES + FEAT_NAMES_V2
assert len(FEAT_NAMES) == N_FEATS
SWARM_HP = 350.0
_LEVELS = None


def account_levels() -> dict:
    """Our card levels (data/account_levels.json "levels"); {} when missing. Read once."""
    global _LEVELS
    if _LEVELS is None:
        try:
            import json
            _LEVELS = {k: float(v) for k, v in (json.loads((ROOT / "data" / "account_levels.json").read_text(encoding="utf-8")).get("levels") or {}).items()
                       if isinstance(v, (int, float))}
        except (OSError, ValueError):
            _LEVELS = {}
    return _LEVELS


def level_dev(card) -> float:
    lv = account_levels()
    if not lv or card not in lv:
        return 0.0
    return lv[card] - float(np.median(list(lv.values())))


def extra_features(push: list, answer: dict | None, elixir, kb: dict | None = None) -> np.ndarray:
    """Version-2 inputs: push composition (swarm / air / tank / melee counts), timing (distance to the bridge, seconds until the deepest
    unit reaches the tower), our card level, and answer-vs-composition interactions (splash vs swarm, air coverage, tank kill time,
    king-adjacent pull spot, late answer, can it get there in time)."""
    v = np.zeros(N_BOARD2 + N_ANS2, np.float64)
    ps = [prof(u.get("type"), kb) for u in push]
    airs = [bool(u.get("air") or p["air"]) for u, p in zip(push, ps)]
    n = len(push)
    n_swarm = sum(1 for p in ps if p["known"] and p["hp"] <= SWARM_HP)
    n_air = sum(airs)
    tank = max([p["hp"] for p in ps] or [0.0])
    v[0] = n_swarm / 5.0
    v[1] = n_air / 5.0
    v[2] = tank / 2000.0
    v[3] = sum(1 for p in ps if p["range"] < 2.0) / 5.0
    deep = max(push, key=lambda u: float(u["y"])) if push else None
    dy = (float(deep["y"]) if deep else RIVER_Y)
    v[4] = (dy - RIVER_Y) / TILE_PX / 10.0
    spd = max(0.5, prof(deep.get("type"), kb)["speed"]) if deep else 1.0
    eta = max(0.0, TOWER_Y - dy) / TILE_PX / spd
    v[5] = min(eta, 15.0) / 5.0
    v[6] = sum(p["bld_only"] for p in ps) / 3.0
    v[7] = (sum(1 for p in ps if p["range"] >= 3.0) / n) if n else 0.0
    el = elixir if isinstance(elixir, (int, float)) else 5.0
    v[8] = (el - sum(p["cost"] / p["count"] for p in ps)) / 10.0
    v[9] = math.log1p(n)
    if not answer or not answer.get("card"):
        return v
    a = prof(answer["card"], kb)
    j = N_BOARD2
    v[j + 0] = level_dev(answer["card"]) / 2.0
    v[j + 1] = a["splash"] * n_swarm / 3.0
    v[j + 2] = (1.0 if (a["hits_air"] or a["spell"]) else 0.0) * n_air / 3.0
    v[j + 3] = math.log1p(tank / max(20.0, a["dps"])) if not a["spell"] else 0.0
    v[j + 4] = 1.0 if (n_air and not a["hits_air"] and not a["spell"]) else 0.0
    x, y = answer.get("x"), answer.get("y")
    if isinstance(x, (int, float)) and isinstance(y, (int, float)) and not a["spell"]:
        v[j + 5] = 1.0 if (abs(float(x) - CENTER_X) < 62.0 and float(y) >= 490.0) else 0.0
        if deep is not None:
            d = math.hypot(float(x) - float(deep["x"]), float(y) - float(deep["y"])) / TILE_PX
            reach = 1.0 + max(0.0, d - max(a["range"], 1.0)) / max(0.5, a["speed"] + spd)     # deploy 1 s + closing time
            v[j + 7] = max(-5.0, min(5.0, reach - eta)) / 3.0
    v[j + 6] = 1.0 if eta < 3.0 else 0.0
    if a["splash"] and n_swarm:
        v[j + 8] = 1.0 if a["dmg"] >= min(p["hp"] for p in ps if p["known"] and p["hp"] <= SWARM_HP) else 0.5
    v[j + 9] = a["building"] * ((n - n_air) / n if n else 0.0)
    return v


def _f(u, k, d=None):
    v = u.get(k)
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else d


def board_features(push: list, friends: list, towers: dict, lane: str, t_game: float, elixir, opp_elixir, opp_spent: float,
                   kb: dict | None = None) -> np.ndarray:
    """push: enemy units of the lane in our half / at the bridge ({x, y, type, air}); friends: our units in that lane."""
    v = np.zeros(N_BOARD, np.float64)
    ps = [prof(u.get("type"), kb) for u in push]
    n = len(push)
    v[0] = 1.0
    v[1] = min(n, 10) / 5.0
    v[2] = sum(1 for u in push if not u.get("type")) / 5.0
    hp = sum(p["hp"] for p in ps)
    v[3] = hp / 1000.0
    v[4] = sum(p["dps"] / p["count"] for p in ps) / 300.0          # per visible unit
    v[5] = max([p["range"] for p in ps] or [0.0]) / 6.0
    v[6] = (sum(1.0 for u, p in zip(push, ps) if u.get("air") or p["air"]) / n) if n else 0.0
    v[7] = 1.0 if any(p["bld_only"] for p in ps) else 0.0
    v[8] = sum(p["splash"] for p in ps) / 2.0
    v[9] = max([p["speed"] for p in ps] or [0.0]) / 2.0
    deep = max([float(u["y"]) for u in push] or [RIVER_Y])
    v[10] = max(0.0, TOWER_Y - deep) / TILE_PX / 10.0
    other = "right" if lane == "left" else "left"
    tf = _f(towers or {}, "your_" + lane, 1.0)
    v[11] = 1.0 if tf is None else tf
    of = _f(towers or {}, "your_" + other, 1.0)
    v[12] = 1.0 if of is None else of
    v[13] = (elixir if isinstance(elixir, (int, float)) else 5.0) / 10.0
    v[14] = (opp_elixir if isinstance(opp_elixir, (int, float)) else 5.0) / 10.0
    v[15] = 1.0 if (t_game or 0.0) >= 120.0 else 0.0
    v[16] = min(len(friends), 8) / 4.0
    v[17] = sum(prof(u.get("type"), kb)["hp"] * (_f(u, "hp", 1.0) or 1.0) for u in friends) / 1000.0
    v[18] = min(opp_spent or 0.0, 15.0) / 10.0
    v[19] = math.log1p(hp / 300.0)
    return v


def answer_features(push: list, answer: dict | None, lane: str, elixir, kb: dict | None = None) -> np.ndarray:
    """answer: {"card", "x", "y", "dt"} (dt: seconds after the push started; the push units as they were when it was played) or None."""
    v = np.zeros(N_ANS, np.float64)
    if not answer or not answer.get("card"):
        v[0] = 1.0
        return v
    a = prof(answer["card"], kb)
    ps = [prof(u.get("type"), kb) for u in push]
    airs = [bool(u.get("air") or p["air"]) for u, p in zip(push, ps)]
    hp_tot = sum(p["hp"] for p in ps) or 1.0
    hit_hp = sum(p["hp"] for p, air in zip(ps, airs) if (a["hits_air"] if air else True))
    if a["spell"]:
        hit_hp = hp_tot
    push_dps = sum(p["dps"] / p["count"] for p, air in zip(ps, airs) if not p["bld_only"]) or 1.0
    ans_hp = a["hp"] * a["count"]
    v[1] = a["cost"] / 5.0
    v[2] = a["spell"]
    v[3] = a["building"]
    v[4] = ans_hp / 1000.0
    v[5] = a["dps"] / 300.0
    v[6] = a["range"] / 6.0
    v[7] = hit_hp / hp_tot
    v[8] = math.log1p(hp_tot / max(1.0, a["dps"] * hit_hp / hp_tot)) if not a["spell"] else 0.0   # seconds to kill what it can hit
    v[9] = math.log1p(ans_hp / push_dps) if not a["spell"] else 0.0                                # seconds it survives the push
    v[10] = a["splash"] * math.log1p(len(push))
    if a["spell"]:
        dmg = a["dmg"]
        v[11] = sum(1.0 for p in ps if p["hp"] <= dmg) / max(1, len(ps))
    v[12] = a["building"] * (1.0 if any(p["bld_only"] for p in ps) else 0.0)
    v[13] = 1.0 if (not any(airs) or a["hits_air"] or a["spell"]) else 0.0
    x, y = answer.get("x"), answer.get("y")
    deep = max(push, key=lambda u: float(u["y"])) if push else None
    if deep is not None and isinstance(x, (int, float)) and isinstance(y, (int, float)):
        v[14] = min(math.hypot(float(x) - float(deep["x"]), float(y) - float(deep["y"])) / TILE_PX, 20.0) / 10.0
    pl = placement_of(answer["card"], x, y, kb)
    v[15], v[16], v[17] = float(pl == "front"), float(pl == "centre"), float(pl == "bridge")
    if deep is not None:
        v[18] = max(0.0, TOWER_Y - float(deep["y"])) / TILE_PX / 10.0
    el = elixir if isinstance(elixir, (int, float)) else 5.0
    v[19] = (el - a["cost"]) / 10.0
    v[20] = max(-3.0, min(5.0, float(answer.get("dt") or 0.0))) / 3.0
    v[21] = math.log1p(ans_hp / 300.0) - math.log1p(push_dps / 100.0)
    v[22] = (1.0 if a["range"] >= 3.0 else 0.0) * (1.0 if max([p["range"] for p in ps] or [0.0]) < 2.0 else 0.0)
    v[23] = a["speed"] / 2.0
    v[24] = a["count"] / 5.0 * (1.0 if any(p["splash"] for p in ps) else 0.0)
    cost_push = sum(p["cost"] / p["count"] for p in ps)
    v[25] = (cost_push - a["cost"]) / 5.0
    return v


def features(push, friends, towers, lane, t_game, elixir, opp_elixir, opp_spent, answer, kb=None) -> np.ndarray:
    """All N_FEATS inputs (the first N_FEATS_V1 are the version-1 ones; the first N_BOARD do not depend on the answer)."""
    return np.concatenate([board_features(push, friends, towers, lane, t_game, elixir, opp_elixir, opp_spent, kb),
                           answer_features(push, answer, lane, elixir, kb), extra_features(push, answer, elixir, kb)])


# ---- model ----------------------------------------------------------------------------------------------------------------------------------
class Model:
    """Ridge on standardised features + boosted stumps on the residual (both numpy). Two targets: damage (hp) and trade (elixir)."""

    def __init__(self, d: dict):
        self.mu, self.sd = d["mu"], d["sd"]
        self.w = d["w"]                       # (N_FEATS, 2)
        self.b = d["b"]                       # (2,)
        self.st_f, self.st_t = d["st_f"], d["st_t"]            # stumps for the damage target
        self.st_l, self.st_r = d["st_l"], d["st_r"]
        self.lr = float(d["lr"])
        self.n_in = int(np.size(self.mu))

    def predict(self, X: np.ndarray) -> np.ndarray:
        X = np.atleast_2d(X)
        X = X[:, :self.n_in]                  # version-1 weights read the first N_FEATS_V1 inputs
        Z = (X - self.mu) / self.sd
        out = Z @ self.w + self.b
        for f, t, l, r in zip(self.st_f, self.st_t, self.st_l, self.st_r):
            out[:, 0] += self.lr * np.where(X[:, int(f)] <= t, l, r)
        return out


def fit(X: np.ndarray, Y: np.ndarray, lam: float = 30.0, n_stumps: int = 60, lr: float = 0.1, min_leaf: int = 40, w=None) -> dict:
    """Y[:, 0] damage (thousands of hp), Y[:, 1] trade (elixir / 10)."""
    mu = X.mean(0)
    sd = X.std(0)
    sd[sd < 1e-6] = 1.0
    mu[0], sd[0] = 0.0, 1.0
    Z = (X - mu) / sd
    sw = np.ones(len(X)) if w is None else np.asarray(w, float)
    b = (Y * sw[:, None]).sum(0) / sw.sum()
    A = Z.T @ (Z * sw[:, None]) + lam * np.eye(Z.shape[1])
    A[0, 0] = 1e-6 + lam * 0.0 + A[0, 0]
    W = np.linalg.solve(A, Z.T @ ((Y - b) * sw[:, None]))
    res = Y[:, 0] - (Z @ W[:, 0] + b[0])
    sf, stt, sl, sr = [], [], [], []
    qs = np.linspace(0.1, 0.9, 9)
    cand = [(j, np.unique(np.quantile(X[:, j], qs))) for j in range(1, X.shape[1])]
    for _ in range(n_stumps):
        best = None
        for j, ths in cand:
            xj = X[:, j]
            for th in ths:
                m = xj <= th
                nl = m.sum()
                if nl < min_leaf or len(m) - nl < min_leaf:
                    continue
                ml, mr = res[m].mean(), res[~m].mean()
                gain = nl * ml * ml + (len(m) - nl) * mr * mr
                if best is None or gain > best[0]:
                    best = (gain, j, th, ml, mr)
        if best is None:
            break
        _, j, th, ml, mr = best
        sf.append(j); stt.append(th); sl.append(ml); sr.append(mr)
        res = res - lr * np.where(X[:, j] <= th, ml, mr)
    return {"mu": mu, "sd": sd, "w": W, "b": b, "st_f": np.array(sf, np.int32), "st_t": np.array(stt), "st_l": np.array(sl),
            "st_r": np.array(sr), "lr": np.float64(lr)}


_MODEL = None


def load(path: Path = WEIGHTS) -> Model | None:
    global _MODEL
    if _MODEL is not None and getattr(_MODEL, "_path", None) == str(path):
        return _MODEL
    try:
        z = np.load(path, allow_pickle=False)
        if (int(z["version"]), int(z["n_feats"])) not in ((1, N_FEATS_V1), (VERSION, N_FEATS)):
            return None
        m = Model({k: z[k] for k in ("mu", "sd", "w", "b", "st_f", "st_t", "st_l", "st_r", "lr")})
    except (OSError, KeyError, ValueError):
        return None
    m._path = str(path)
    _MODEL = m
    return m


# ---- runtime --------------------------------------------------------------------------------------------------------------------------------
def _units(state: dict, key: str) -> list:
    return [u for u in state.get(key) or [] if isinstance(u, dict) and not u.get("stale") and isinstance(u.get("x"), (int, float))
            and isinstance(u.get("y"), (int, float))]


def threatened_lane(state: dict, kb: dict | None = None) -> str | None:
    """The lane whose enemy group (our half / at the bridge, no buildings) carries the most hit points."""
    best, lane = 0.0, None
    for ln in ("left", "right"):
        hp = sum(prof(u.get("type"), kb)["hp"] for u in push_units(state, ln, kb))
        if hp > best:
            best, lane = hp, ln
    return lane


def push_units(state: dict, lane: str, kb: dict | None = None) -> list:
    out = []
    for u in _units(state, "enemy_units"):
        if lane_of(u["x"]) != lane or float(u["y"]) < RIVER_Y - 30.0:
            continue
        if u.get("type") and prof(u["type"], kb)["building"]:
            continue
        air = u.get("air")
        if air is None:
            air = ((u.get("coarse") or {}).get("air_ground") == "air")
        out.append({"x": float(u["x"]), "y": float(u["y"]), "type": u.get("type"), "air": bool(air)})
    return out


def _state_feats(state: dict, kb, lane: str, candidate: dict | None) -> np.ndarray:
    push = push_units(state, lane, kb)
    friends = [u for u in _units(state, "friendly_units") if lane_of(u["x"]) == lane and float(u["y"]) >= RIVER_Y - 60.0]
    t = state.get("game_t", state.get("t"))
    return features(push, friends, state.get("towers") or {}, lane, float(t or 0.0), state.get("elixir"), state.get("opp_elixir"),
                    float(state.get("opp_spent") or 0.0), candidate, kb)


def score(state: dict, kb: dict | None, candidate_answer: dict | None, lane: str | None = None, model: Model | None = None) -> dict | None:
    """candidate_answer: {"card", "x", "y"} (reference px) or None for holding. Returns None without weights or without a push."""
    m = model or load()
    lane = lane or (lane_of(candidate_answer["x"]) if candidate_answer and isinstance(candidate_answer.get("x"), (int, float)) else None) \
        or threatened_lane(state, kb)
    if m is None or lane is None or not push_units(state, lane, kb):
        return None
    cand = dict(candidate_answer or {})
    cand.setdefault("dt", 0.5)
    x = _state_feats(state, kb, lane, cand if cand.get("card") else None)
    p = m.predict(x)[0]
    return {"lane": lane, "dmg": round(float(max(0.0, p[0]) * 1000.0), 1), "trade": round(float(p[1] * 10.0), 2),
            "placement": placement_of(cand.get("card"), cand.get("x"), cand.get("y"), kb)}


def candidate_spots(card: str, lane: str, push: list, kb: dict | None = None) -> list:
    """Three reference-px spots per card: in front of the lane tower, the centre kite tile, at the bridge (spells: on the deepest unit)."""
    sign = 1.0 if lane == "left" else -1.0
    if prof(card, kb)["spell"]:
        if not push:
            return []
        d = max(push, key=lambda u: u["y"])
        return [("spell", d["x"], d["y"])]
    deep = max([u["y"] for u in push] or [RIVER_Y])
    front_y = min(max(deep + 2 * TILE_PX, 470.0), 515.0)
    out = [("front", LANE_X[lane] + sign * 1.0 * TILE_PX, front_y), ("centre", CENTER_X - sign * 1.5 * 22.0, 467.0)]
    if KING_SPOT:                                       # king-adjacent pull tile (placement_of calls it "centre")
        out.append(("centre", CENTER_X - sign * 2.0 * TILE_PX, 505.0))
    if BRIDGE_SPOT:                                     # only 46 bridge answers in training: off by default (extrapolation)
        out.append(("bridge", LANE_X[lane], 420.0))
    return out


BRIDGE_SPOT = False
KING_SPOT = True


def rank_answers(state: dict, kb: dict | None, hand: list | None = None, lane: str | None = None, model: Model | None = None,
                 w_trade_hp: float = 60.0) -> list:
    """Every affordable named card of the hand at each candidate spot, plus holding, sorted by predicted damage minus w_trade_hp hp per
    elixir of predicted trade (best first). hand: state["hand"] entries ({slot, card[, state]}); default state["hand"]."""
    m = model or load()
    lane = lane or threatened_lane(state, kb)
    if m is None or lane is None:
        return []
    push = push_units(state, lane, kb)
    if not push:
        return []
    el = state.get("elixir")
    out = []
    hold = score(state, kb, None, lane, m)
    if hold:
        out.append({"slot": None, "card": None, "x": None, "y": None, **hold})
    for h in (state.get("hand") if hand is None else hand) or []:
        if not isinstance(h, dict) or not h.get("card") or h.get("state", "card") != "card":
            continue
        cost = prof(h["card"], kb)["cost"]
        if isinstance(el, (int, float)) and cost > el + 1e-6:
            continue
        for pl, x, y in candidate_spots(h["card"], lane, push, kb):
            s = score(state, kb, {"card": h["card"], "x": x, "y": y}, lane, m)
            if s:
                out.append({"slot": h.get("slot"), "card": h["card"], "x": round(x, 1), "y": round(y, 1), **s})
    for o in out:
        o["value"] = round(o["dmg"] - w_trade_hp * o["trade"], 1)
    out.sort(key=lambda o: o["value"])
    return out
