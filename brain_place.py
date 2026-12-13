"""brain_place: WHERE to drop a chosen defender. A learned model of the tower damage a push does (and how many of our units are left
for a counter-push) given the defender card and the tile it is dropped on, relative to the attacker.

Pattern follows brain_defense.py: board features (reused from brain_defense) + placement features, ridge + boosted stumps (brain_defense.fit),
trained by tools/train_brain_place.py on pushes extracted by tools/brain_defense_data.py (state/brain/defense_pushes.jsonl.gz).

    score(state, kb, card, col, row) -> {"dmg": hp, "surv": units} or None (no weights / no push)
    best_spot(state, kb, card, candidates=None) -> (col, row, info) or None

Tiles are (col, row) in clash_recorder.tiles coordinates: row grows toward our king tower; our half is rows 17..31.
Off by default in the bot: see the hook proposed in the training report (adv_place.place is not edited).
"""
from __future__ import annotations

import math
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
import brain_defense as bd  # noqa: E402
from clash_recorder import tiles as T  # noqa: E402

WEIGHTS = ROOT / "data" / "brain" / "place.npz"
VERSION = 1

TOWER_COL = {"left": 3.5, "right": 14.5}       # princess tower column centres (tiles), lane side
CENTRE_COL = (T.COLS - 1) / 2.0

N_PLACE = 30
PLACE_NAMES = (
    "melee", "ranged", "building", "splash", "air_card",
    "att_bld_only", "att_melee", "att_ranged", "att_air", "att_none",
    "dist", "ahead", "abs_dx", "inward_dx", "row_from_river", "dist_tower_col", "dist_centre",
    "m_level_front", "m_behind_1_3", "m_far_behind", "m_beside",
    "r_close", "r_mid", "r_far",
    "b_centre", "b_offcentre", "b_row",
    "n_push", "n_friends", "dist_to_king",
)
assert len(PLACE_NAMES) == N_PLACE
N_FEATS = bd.N_BOARD + N_PLACE
FEAT_NAMES = bd.FEAT_NAMES[:bd.N_BOARD] + PLACE_NAMES


def kind(card: str | None, kb: dict | None = None) -> str:
    """melee / ranged / building / spell (cardlogic profile through brain_defense.prof)."""
    p = bd.prof(card, kb)
    if p["spell"]:
        return "spell"
    if p["building"]:
        return "building"
    return "ranged" if p["range"] >= 2.5 else "melee"


def _tile(u: dict) -> tuple:
    gy = u.get("gy")
    return T.ref_to_tile(float(u["x"]), float(gy if isinstance(gy, (int, float)) else u["y"]))


def attacker(push: list, col: float, row: float, card: str | None = None, kb: dict | None = None):
    """The push unit the defender will meet: the nearest ground unit (any unit for air-hitting / ranged defenders when no ground unit)."""
    best = None
    for u in push:
        c, r = _tile(u)
        d = math.hypot(c - col, r - row)
        ground = not (u.get("air") or bd.prof(u.get("type"), kb)["air"])
        k = (0 if ground else 1, d)
        if best is None or k < best[0]:
            best = (k, u, c, r, d)
    return None if best is None else best[1:]


def place_features(push: list, friends: list, lane: str, card: str, col: float, row: float, kb: dict | None = None) -> np.ndarray:
    v = np.zeros(N_PLACE, np.float64)
    k = kind(card, kb)
    p = bd.prof(card, kb)
    v[0], v[1], v[2] = float(k == "melee"), float(k == "ranged"), float(k == "building")
    v[3], v[4] = p["splash"], p["air"]
    a = attacker(push, col, row, card, kb)
    if a is None:
        v[9] = 1.0
        d, ahead, dx = 6.0, 3.0, 0.0
    else:
        u, ac, ar, d = a
        ap = bd.prof(u.get("type"), kb)
        air = bool(u.get("air") or ap["air"])
        v[5] = ap["bld_only"]
        v[8] = float(air)
        v[6] = float(not air and not ap["bld_only"] and ap["range"] < 2.5)
        v[7] = float(not air and ap["range"] >= 2.5)
        ahead = row - ar                     # > 0: on our side of the attacker (in its path)
        dx = col - ac
    d = min(d, 12.0)
    v[10] = d / 6.0
    v[11] = max(-6.0, min(8.0, ahead)) / 4.0
    v[12] = min(abs(dx), 8.0) / 4.0
    inward = (dx if lane == "left" else -dx)
    v[13] = max(-6.0, min(6.0, inward)) / 4.0
    v[14] = (row - T.FIRST_OWN_ROW + 1) / 8.0
    v[15] = abs(col - TOWER_COL.get(lane, CENTRE_COL)) / 6.0
    v[16] = abs(col - CENTRE_COL) / 6.0
    near = d < 4.5
    if k == "melee":
        v[17] = float(near and ahead <= 0.5)                 # level with / in front of the attacker
        v[18] = float(near and 0.5 < ahead <= 3.5)           # 1-3 rows on our side
        v[19] = float(ahead > 3.5)
        v[20] = float(abs(dx) >= 2.0 and abs(ahead) < 1.5)
    elif k == "ranged":
        v[21] = float(d < 2.5)
        v[22] = float(2.5 <= d < 4.0)
        v[23] = float(d >= 4.0)
    elif k == "building":
        v[24] = float(abs(col - CENTRE_COL) <= 1.5)
        v[25] = float(abs(col - CENTRE_COL) > 3.0)
        v[26] = (row - T.FIRST_OWN_ROW + 1) / 8.0
    v[27] = min(len(push), 10) / 5.0
    v[28] = min(len(friends), 8) / 4.0
    v[29] = math.hypot(col - CENTRE_COL, row - (T.ROWS - 3)) / 15.0
    return v


def features(row_or_push, friends, towers, lane, t_game, elixir, opp_elixir, opp_spent, card, col, row, kb=None) -> np.ndarray:
    b = bd.board_features(row_or_push, friends, towers, lane, t_game, elixir, opp_elixir, opp_spent, kb)
    return np.concatenate([b, place_features(row_or_push, friends, lane, card, col, row, kb)])


def features_from_push(r: dict, card: str, col: float, row: float, kb=None) -> np.ndarray:
    """r: a defense_pushes.jsonl.gz row."""
    return features(r["push"], r["friends"], r["towers"], r["lane"], r["t_game"], r["elixir"], r["opp_elixir"], r["opp_spent"],
                    card, col, row, kb)


# ---- model ----------------------------------------------------------------------------------------------------------------------------------
Model = bd.Model
fit = bd.fit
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


def save(d: dict, path: Path = WEIGHTS) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    np.savez(path, version=np.int32(VERSION), n_feats=np.int32(N_FEATS), **d)


# ---- runtime --------------------------------------------------------------------------------------------------------------------------------
def _ctx(state: dict, kb, lane: str):
    push = bd.push_units(state, lane, kb)
    friends = [u for u in bd._units(state, "friendly_units") if bd.lane_of(u["x"]) == lane and float(u["y"]) >= bd.RIVER_Y - 60.0]
    t = state.get("game_t", state.get("t"))
    return push, friends, (state.get("towers") or {}, lane, float(t or 0.0), state.get("elixir"), state.get("opp_elixir"),
                           float(state.get("opp_spent") or 0.0))


def score(state: dict, kb: dict | None, card: str, col: float, row: float, lane: str | None = None, model=None) -> dict | None:
    m = model or load()
    lane = lane or bd.threatened_lane(state, kb) or T.lane_of_col(col)
    if m is None or not card or kind(card, kb) == "spell":
        return None
    push, friends, rest = _ctx(state, kb, lane)
    if not push:
        return None
    x = np.concatenate([bd.board_features(push, friends, *rest, kb=kb), place_features(push, friends, lane, card, col, row, kb)])
    p = m.predict(x)[0]
    return {"dmg": round(float(max(0.0, p[0]) * 1000.0), 1), "surv": round(float(max(0.0, p[1]) * 3.0), 2)}


def default_candidates(lane: str, down=()) -> list:
    """Legal tiles on our half of the lane's side plus the centre strip (adv_place.legal)."""
    import adv_place as ap
    cols = range(0, 11) if lane == "left" else range(7, T.COLS)
    return [(float(c), float(r)) for c in cols for r in range(T.FIRST_OWN_ROW, T.ROWS - 4) if ap.legal((c, r), down)]


SURV_W = 0.0      # hp of tower damage one surviving unit is worth (counter-push); 0 = damage only


def best_spot(state: dict, kb: dict | None, card: str, candidates=None, lane: str | None = None, model=None, down=()):
    """The candidate tile with the least predicted damage (minus SURV_W * survivors). Returns (col, row, info) or None."""
    m = model or load()
    lane = lane or bd.threatened_lane(state, kb)
    if m is None or lane is None or not card or kind(card, kb) == "spell":
        return None
    push, friends, rest = _ctx(state, kb, lane)
    if not push:
        return None
    cands = list(candidates) if candidates else default_candidates(lane, down)
    if not cands:
        return None
    b = bd.board_features(push, friends, *rest, kb=kb)
    X = np.array([np.concatenate([b, place_features(push, friends, lane, card, c, r, kb)]) for c, r in cands])
    P = m.predict(X)
    s = P[:, 0] * 1000.0 - SURV_W * P[:, 1] * 3.0
    i = int(np.argmin(s))
    return cands[i][0], cands[i][1], {"dmg": round(float(max(0.0, P[i, 0]) * 1000.0), 1), "surv": round(float(P[i, 1] * 3.0), 2),
                                      "spread": round(float(s.max() - s.min()), 1), "n": len(cands)}
