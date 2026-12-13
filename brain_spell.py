"""Learned cast / hold evaluator for Arrows and Fireball: should the spell go NOW at this aim?

    score(state, kb, spell, aim) -> {"removed", "taken_cast", "taken_hold", "saved", "benefit", "cast", ...} or None

Trained by tools/train_brain_spell.py on rows from tools/brain_spell_data.py (weights: data/brain/spell.npz).
  * removed     elixir value of enemy units the cast kills (learned on the 1,400+ archived casts; label = spell_value.measure_cast 'removed')
  * taken_cast  our princess tower hit points lost in the next 10 s if we cast now
  * taken_hold  the same if we hold (learned from no-cast moments where the bot had the spell in hand and the elixir for it)
  * benefit     removed + (taken_hold - taken_cast) / HP_PER_ELIXIR - cost; cast = benefit >= THRESHOLD
Features look at the units inside the radius at the PREDICTED LANDING (advise.predict_ground, lead = advise.spell_travel_s + drag), hit points
with hp_conf (an unsure bar reads as full health), typed vs untyped units counted apart. Model = brain_defense.fit (ridge + boosted stumps).
Off by default in advise.py (BRAIN_SPELL_GATE); see tools/train_brain_spell.py for the held-out numbers.
"""
from __future__ import annotations

import math
from pathlib import Path

import numpy as np

import brain_defense as bdf

ROOT = Path(__file__).resolve().parent
WEIGHTS = ROOT / "data" / "brain" / "spell.npz"
VERSION = 1
SPELLS = ("Arrows", "Fireball")
RADIUS_T = {"Arrows": 3.5, "Fireball": 2.5}
COST = {"Arrows": 3.0, "Fireball": 4.0}
TILE_W, ROW_PITCH = 22.0, 18.0
RIVER_Y = 380.0
OUR_TOWER_XY = {"left": (169.3, 545.0), "right": (412.2, 545.0)}
DRAG_S = 0.4
HP_CONF_MIN = 0.5            # an hp reading below this confidence counts as full health
HP_PER_ELIXIR = 200.0        # tower hit points worth one elixir in the benefit sum
THRESHOLD = 0.0              # cast when benefit >= THRESHOLD (elixir)
SWARM = {"Skeletons", "Goblins", "Spear Goblins", "Minions", "Skeleton Army", "Goblin Gang", "Minion Horde", "Bats", "Archers", "Barbarians"}

try:
    from clash_recorder import tiles as _tiles
    TILE_W, ROW_PITCH = float(_tiles.TILE_W), float(_tiles.ROW_PITCH)
except Exception:  # noqa: BLE001
    pass

_CS = None


def _cs():
    """cardstats (hp / spell damage), loaded once; None when unavailable."""
    global _CS
    if _CS is None:
        try:
            import json
            from clash_recorder import cardstats as cs
            cs.load()
            acct = json.loads((ROOT / "data" / "account_levels.json").read_text(encoding="utf-8"))
            _CS = (cs, acct["levels"], int(acct.get("enemy_level_default", 4)))
        except Exception:  # noqa: BLE001
            _CS = False
    return _CS or None


def unit_hp(t) -> float | None:
    c = _cs()
    if not c or not t:
        return None
    try:
        return float(c[0].hp(t, c[2]))
    except Exception:  # noqa: BLE001
        return None


def spell_damage(spell: str) -> float | None:
    c = _cs()
    if not c:
        return None
    try:
        d = c[0].card(spell)["spell"]["damage"].get(str(c[1].get(spell, 1)))
        return None if d is None else float(d) * (3 if spell == "Arrows" else 1)
    except Exception:  # noqa: BLE001
        return None


def unit_share(t, kb=None) -> float:
    """Elixir share of one unit (card cost / units per card)."""
    c = _cs()
    if c and t:
        try:
            cost, n = c[0].cost(t), max(1, int(c[0].count(t) or 1))
            if cost is not None:
                return float(cost) / n
        except Exception:  # noqa: BLE001
            pass
    return float(bdf.prof(t, kb)["cost"]) if t else 1.0


def tdist(a, b) -> float:
    return math.hypot((a[0] - b[0]) / TILE_W, (a[1] - b[1]) / ROW_PITCH)


def hp_frac(u: dict) -> float:
    h = u.get("hp")
    if not isinstance(h, (int, float)):
        return 1.0
    c = u.get("hp_conf")
    if isinstance(c, (int, float)) and c < HP_CONF_MIN:
        return 1.0
    return float(min(1.0, max(0.05, h)))


def lead_s(spell: str, x: float, y: float) -> float:
    try:
        import advise
        return float(advise.spell_travel_s(spell, x, y)) + DRAG_S
    except Exception:  # noqa: BLE001
        return {"Arrows": 1.3, "Fireball": 1.5}.get(spell, 1.2) + DRAG_S


def _default_predict(u: dict, s: float):
    try:
        import advise
        return advise.predict_ground(u, s)
    except Exception:  # noqa: BLE001
        vx, vy = u.get("vx") or 0.0, u.get("vy") or 0.0
        return float(u["x"]) + vx * s, float(u.get("gy", u["y"])) + vy * s


def _enemies(state: dict) -> list:
    return [u for u in state.get("enemy_units") or [] if isinstance(u, dict) and not u.get("stale")
            and isinstance(u.get("x"), (int, float)) and isinstance(u.get("y"), (int, float))]


FEAT_NAMES = ("bias", "fireball", "n_land", "n_typed", "n_untyped", "v_typed", "v_kill", "v_chip", "n_swarm", "mean_hp", "n_press",
              "n_ring", "aim_their_half", "aim_dist_tower", "tower_frac", "elixir", "double", "lane_n", "lane_value", "friends_near",
              "hp_conf_mean")
N_FEATS = len(FEAT_NAMES)
BOARD_IDX = (0, 1, 14, 15, 16, 17, 18)          # board-only baseline: no landing / aim information


def features(state: dict, spell: str, aim: tuple, kb: dict | None = None, predict=None) -> np.ndarray:
    x, y = float(aim[0]), float(aim[1])
    r = RADIUS_T.get(spell, 2.5)
    pr = predict or _default_predict
    ld = lead_s(spell, x, y)
    dmg = spell_damage(spell)
    en = _enemies(state)
    land, press, ring = [], 0, 0
    for u in en:
        try:
            px, py = pr(u, ld)
        except Exception:  # noqa: BLE001
            px, py = u["x"], u["y"]
        d = tdist((px, py), (x, y))
        if d <= r:
            land.append(u)
        elif d <= 2 * r:
            ring += 1
        if tdist((u["x"], u["y"]), (x, y)) <= r:
            press += 1
    n_t = sum(1 for u in land if u.get("type"))
    v_t = v_k = v_c = 0.0
    hps, confs = [], []
    for u in land:
        t = u.get("type")
        if not t:
            continue
        sh = unit_share(t, kb)
        v_t += sh
        f = hp_frac(u)
        hps.append(f)
        if isinstance(u.get("hp_conf"), (int, float)):
            confs.append(float(u["hp_conf"]))
        h = unit_hp(t)
        if h and dmg and h * f <= dmg:
            v_k += sh
        elif h and dmg:
            v_c += sh * min(1.0, dmg / (h * f))
    ln = bdf.lane_of(x)
    lane = [u for u in en if bdf.lane_of(u["x"]) == ln and u["y"] >= RIVER_Y - 60]
    towers = state.get("towers") or {}
    tf = towers.get("your_" + ln)
    fr = [u for u in state.get("friendly_units") or [] if isinstance(u, dict) and isinstance(u.get("x"), (int, float))
          and isinstance(u.get("y"), (int, float)) and tdist((u["x"], u["y"]), (x, y)) <= r * 1.5]
    t_game = float(state.get("game_t", state.get("t")) or 0.0)
    el = state.get("elixir")
    return np.array([
        1.0, 1.0 if spell == "Fireball" else 0.0, len(land), n_t, len(land) - n_t, v_t, v_k, v_c,
        sum(1 for u in land if u.get("type") in SWARM), float(np.mean(hps)) if hps else 1.0, press, ring,
        1.0 if y < RIVER_Y else 0.0, min(tdist((x, y), xy) for xy in OUR_TOWER_XY.values()),
        float(tf) if isinstance(tf, (int, float)) else 1.0, float(el) if isinstance(el, (int, float)) else 5.0,
        1.0 if t_game >= 120 else 0.0, len(lane), sum(unit_share(u.get("type"), kb) if u.get("type") else 1.0 for u in lane), len(fr),
        float(np.mean(confs)) if confs else 0.0], dtype=float)


def best_aim(state: dict, spell: str, kb=None, predict=None):
    """The aim (on a predicted unit position, our half or the bridge) that puts the most units inside the radius at landing."""
    pr = predict or _default_predict
    en = [u for u in _enemies(state) if u["y"] >= RIVER_Y - 80]
    r = RADIUS_T.get(spell, 2.5)
    best = None
    for c in en:
        ld = lead_s(spell, c["x"], c["y"])
        try:
            cx, cy = pr(c, ld)
        except Exception:  # noqa: BLE001
            cx, cy = c["x"], c["y"]
        n = 0
        for u in en:
            try:
                px, py = pr(u, ld)
            except Exception:  # noqa: BLE001
                px, py = u["x"], u["y"]
            n += tdist((px, py), (cx, cy)) <= r
        if best is None or n > best[0]:
            best = (n, (float(cx), float(cy)))
    return best[1] if best else None


# ---- model ------------------------------------------------------------------------------------------------------------------------------------
class Model:
    def __init__(self, rem: dict, tak: dict):
        self.rem, self.tak = bdf.Model(rem), bdf.Model(tak)

    def removed(self, X):
        return np.maximum(0.0, self.rem.predict(X)[:, 0])

    def taken(self, X, cast: float):
        return np.maximum(0.0, self.tak.predict(tak_x(X, cast))[:, 0]) * 1000.0


def tak_x(X: np.ndarray, cast) -> np.ndarray:
    """Damage-head features: the board + a cast flag and its interactions with the landing value (what a cast changes)."""
    X = np.atleast_2d(X)
    c = np.full((len(X), 1), float(cast)) if np.isscalar(cast) else np.asarray(cast, float).reshape(-1, 1)
    return np.hstack([X, c, c * X[:, 2:3], c * X[:, 6:7], c * X[:, 5:6], c * X[:, 17:18]])


KEYS = ("mu", "sd", "w", "b", "st_f", "st_t", "st_l", "st_r", "lr")
_MODEL = None


def save(path: Path, rem: dict, tak: dict, meta: dict | None = None) -> None:
    d = {"version": np.int32(VERSION), "n_feats": np.int32(N_FEATS)}
    for k in KEYS:
        d["r_" + k], d["t_" + k] = rem[k], tak[k]
    for k, v in (meta or {}).items():
        d["meta_" + k] = np.float64(v)
    path.parent.mkdir(parents=True, exist_ok=True)
    np.savez(path, **d)


def load(path: Path = WEIGHTS) -> Model | None:
    global _MODEL
    if _MODEL is not None and getattr(_MODEL, "_path", None) == str(path):
        return _MODEL
    try:
        z = np.load(path, allow_pickle=False)
        if int(z["version"]) != VERSION or int(z["n_feats"]) != N_FEATS:
            return None
        m = Model({k: z["r_" + k] for k in KEYS}, {k: z["t_" + k] for k in KEYS})
        m.threshold = float(z["meta_threshold"]) if "meta_threshold" in z.files else THRESHOLD
    except (OSError, KeyError, ValueError):
        return None
    m._path = str(path)
    _MODEL = m
    return m


def score(state: dict, kb: dict | None, spell: str, aim, model: Model | None = None, predict=None) -> dict | None:
    """aim: (x, y) reference px, or None for the best aim on the board. None without weights, for another spell, or with no target."""
    if spell not in SPELLS:
        return None
    m = model or load()
    if m is None:
        return None
    if aim is None:
        aim = best_aim(state, spell, kb, predict)
        if aim is None:
            return None
    X = features(state, spell, aim, kb, predict)[None, :]
    rem = float(m.removed(X)[0])
    tc, th = float(m.taken(X, 1.0)[0]), float(m.taken(X, 0.0)[0])
    cost = COST.get(spell, 3.0)
    ben = rem + (th - tc) / HP_PER_ELIXIR - cost
    return {"spell": spell, "aim": (round(float(aim[0]), 1), round(float(aim[1]), 1)), "n_land": int(X[0, 2]),
            "removed": round(rem, 2), "taken_cast": round(tc, 0), "taken_hold": round(th, 0), "saved": round(th - tc, 0),
            "benefit": round(ben, 2), "cast": bool(ben >= getattr(m, "threshold", THRESHOLD) and X[0, 2] > 0)}
