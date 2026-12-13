"""brain_place2: learned placement over the whole legal grid (2026-12-12). Replaces the fixed spot menu (brain_options TROOP_SPOTS) as the
answer to "where" once the policy has chosen a troop or building card.

What it learns from: for ~20k archived decision states, every legal tile was tried in the crsim arena (tools/place2_data.py: the card is
deployed there, the next 9 s are simulated, margin over HOLD in elixir units). The net scores tiles from GENERAL features only, nothing
card- or tactic-specific is written in: where the enemy units are relative to the tile and what they are (value near the tile split by
tank / ranged / swarm / air / building-targeting / splash, at three radii; nearest enemy, nearest one our card can hit, nearest one that can
hit our card), our own units near it (our tank), the tile itself (lane, distance to our towers), and our card's stats (hp, dps, range, speed,
air, splash, bodies, cost, building, targets buildings only). Whether "a tank in front of their wizard" or "a splash unit on their swarm"
is good is for the net to find from the simulated outcomes.

    tiles, xy = legal_tiles(frame)                       # candidate tiles and their reference-px centres
    X = features(frame, card, tiles, kb)                 # (len(tiles), N_FEATS)
    best = pick(frame, card, kb)                         # (x, y, info) or None (no weights / no unit spec)
"""
from __future__ import annotations

import math
from functools import lru_cache
from pathlib import Path
from typing import Optional

import numpy as np

import adv_place as AP
from clash_recorder import tiles as T

ROOT = Path(__file__).resolve().parent
WEIGHTS = ROOT / "data" / "brain" / "place2.npz"
RADII = (2.0, 4.0, 7.0)
TANK_HP, RANGED_RNG, SWARM_V = 1200.0, 3.0, 1.0
KING = ((T.TOWERS["own_king"][0] + T.TOWERS["own_king"][1]) / 2.0, (T.TOWERS["own_king"][2] + T.TOWERS["own_king"][3]) / 2.0)
PRINCESS = {ln: ((T.TOWERS["own_" + ln][0] + T.TOWERS["own_" + ln][1]) / 2.0, (T.TOWERS["own_" + ln][2] + T.TOWERS["own_" + ln][3]) / 2.0)
            for ln in ("left", "right")}
CLASSES = ("all", "ground", "air", "tank", "ranged", "swarm", "bonly", "splash")
N_CARD = 13
N_PATH = 7
N_FEATS = 6 + len(RADII) * len(CLASSES) + 12 + 6 + N_CARD + 5 + N_PATH
BRIDGE_COL = {"left": 3.0, "right": 14.0}
RIVER_ROW = 16.0


@lru_cache(maxsize=512)
def unit_desc(name: Optional[str]) -> Optional[tuple]:
    """(hp, dps, rng, speed, flying, hits_air, hits_ground, splash, bonly, building, value, bodies, cost) of a card's main unit, or None."""
    try:
        from crsim import cards as C
        s = C.card_spec(name) if name else None
    except Exception:  # noqa: BLE001
        s = None
    if s is None or not s.units:
        return None
    u, n = max(s.units, key=lambda un: un[0].hp * un[1])
    bodies = sum(k for _, k in s.units)
    dps = u.dmg / max(u.hit_s, 0.1)
    return (float(u.hp), float(dps), float(u.rng), float(u.speed), float(u.flying), float(u.hits_air), float(u.hits_ground),
            float(u.splash), float(u.bonly), float(u.building or s.kind == "building"), float(u.value), float(bodies), float(s.cost))


GENERIC = (600.0, 100.0, 1.5, 1.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.5, 1.0, 3.0)


def _units(frame: dict, team: str) -> list:
    out = []
    for u in frame.get("units") or []:
        if u.get("team") != team or not isinstance(u.get("x"), (int, float)) or not isinstance(u.get("y"), (int, float)):
            continue
        d = unit_desc(u.get("type")) or GENERIC
        if u.get("air"):
            d = d[:4] + (1.0,) + d[5:]
        c, r = T.ref_to_tile(float(u["x"]), float(u["y"]))
        out.append((c, r, d, float(u.get("hp") or 1.0)))
    return out


def down_lanes(frame: dict) -> set:
    import brain_options as bo
    return bo.down_lanes(frame)


def legal_tiles(frame: dict, building: bool = False) -> tuple:
    down = down_lanes(frame)
    tiles = [(c, r) for c in range(T.COLS) for r in range(T.ROWS) if AP.legal((c, r), down)
             and (not building or r >= T.FIRST_OWN_ROW)]
    xy = [T.tile_to_ref(c, r) for c, r in tiles]
    return tiles, xy


def features(frame: dict, card: str, tiles: list, kb: Optional[dict] = None) -> np.ndarray:
    tc = np.array([t[0] for t in tiles], np.float32)
    tr = np.array([t[1] for t in tiles], np.float32)
    n = len(tiles)
    cols = []
    # tile
    cols += [tc / 17.0, (tr - 17.0) / 14.0, np.abs(tc - 8.5) / 8.5]
    cols += [np.hypot(tc - PRINCESS["left"][0], tr - PRINCESS["left"][1]) / 10.0,
             np.hypot(tc - PRINCESS["right"][0], tr - PRINCESS["right"][1]) / 10.0,
             np.hypot(tc - KING[0], tr - KING[1]) / 10.0]
    me = unit_desc(card) or GENERIC
    foes = _units(frame, "enemy")
    mates = [u for u in _units(frame, "friendly")]
    # enemy value near the tile per class and radius
    if foes:
        fc = np.array([f[0] for f in foes], np.float32)
        fr = np.array([f[1] for f in foes], np.float32)
        D = np.hypot(tc[:, None] - fc[None, :], tr[:, None] - fr[None, :])          # (n, m) tiles
        val = np.array([f[2][10] * max(0.1, min(1.0, f[3])) for f in foes], np.float32)
        cls = {
            "all": np.ones(len(foes), np.float32),
            "ground": np.array([1.0 - f[2][4] for f in foes], np.float32),
            "air": np.array([f[2][4] for f in foes], np.float32),
            "tank": np.array([float(f[2][0] >= TANK_HP) for f in foes], np.float32),
            "ranged": np.array([float(f[2][2] >= RANGED_RNG) for f in foes], np.float32),
            "swarm": np.array([float(f[2][10] <= SWARM_V) for f in foes], np.float32),
            "bonly": np.array([f[2][8] for f in foes], np.float32),
            "splash": np.array([float(f[2][7] > 0) for f in foes], np.float32),
        }
        for rad in RADII:
            K = np.exp(-(D ** 2) / (2 * rad * rad))
            for k in CLASSES:
                cols.append((K * (val * cls[k])[None, :]).sum(1) / 5.0)
        # nearest enemy, nearest one we can hit, nearest one that can hit us
        can_hit = np.array([(f[2][4] and me[5]) or (not f[2][4] and me[6]) for f in foes], bool)
        hits_me = np.array([(me[4] and f[2][5]) or (not me[4] and f[2][6]) for f in foes], bool)

        def nearest(mask):
            if not mask.any():
                return np.full(n, 3.0, np.float32), np.zeros(n, np.float32), np.zeros(n, np.float32), np.zeros(n, np.float32)
            Dm = np.where(mask[None, :], D, 1e9)
            j = Dm.argmin(1)
            return (np.minimum(Dm[np.arange(n), j], 30.0) / 10.0, (fc[j] - tc) / 10.0, (fr[j] - tr) / 10.0,
                    np.array([foes[k][2][2] for k in j], np.float32) / 6.0)
        for m in (np.ones(len(foes), bool), can_hit, hits_me):
            cols += list(nearest(m))
    else:
        cols += [np.zeros(n, np.float32)] * (len(RADII) * len(CLASSES))
        cols += [np.full(n, 3.0, np.float32), np.zeros(n, np.float32), np.zeros(n, np.float32), np.zeros(n, np.float32)] * 3
    # our own units near the tile, our nearest tank
    if mates:
        mc = np.array([f[0] for f in mates], np.float32)
        mr = np.array([f[1] for f in mates], np.float32)
        Dm = np.hypot(tc[:, None] - mc[None, :], tr[:, None] - mr[None, :])
        mval = np.array([f[2][10] for f in mates], np.float32)
        tank = np.array([float(f[2][0] >= TANK_HP) for f in mates], np.float32)
        for rad in (2.0, 5.0):
            K = np.exp(-(Dm ** 2) / (2 * rad * rad))
            cols += [(K * mval[None, :]).sum(1) / 5.0, (K * (mval * tank)[None, :]).sum(1) / 5.0]
        if tank.any():
            Dt = np.where(tank[None, :] > 0, Dm, 1e9)
            j = Dt.argmin(1)
            cols += [(mc[j] - tc) / 10.0, (mr[j] - tr) / 10.0]
        else:
            cols += [np.zeros(n, np.float32), np.zeros(n, np.float32)]
    else:
        cols += [np.zeros(n, np.float32)] * 6
    # our card
    cd = np.array([math.log1p(me[0]) / 8.0, me[1] / 300.0, me[2] / 6.0, me[3] / 2.0, me[4], me[5], me[6], me[7], me[8], me[9],
                   me[10] / 5.0, min(me[11], 15.0) / 15.0, me[12] / 10.0], np.float32)
    cols += [np.full(n, v, np.float32) for v in cd]
    # where the enemy ground walkers are going: their position in 2 s and 4 s along the lane to our tower (bridge first on their half),
    # and how close the tile is to that path
    if foes:
        pts = {2.0: [], 4.0: []}
        seg = []
        for c0, r0, d, hpf in foes:
            v = d[10] * max(0.1, min(1.0, hpf))
            ln = "left" if c0 < 8.5 else "right"
            tgt = PRINCESS[ln] if (frame.get("towers") or {}).get("your_" + ln, 1.0) not in (0, 0.0) else KING
            way = [(BRIDGE_COL[ln], RIVER_ROW + 1.0)] if (r0 < RIVER_ROW and not d[4]) else []
            path = [(c0, r0)] + way + [tgt]
            if d[3] <= 0:
                path = [(c0, r0)]
            for tt in (2.0, 4.0):
                left, (pc, pr) = d[3] * tt, path[0]
                for nx, ny in path[1:]:
                    L = math.hypot(nx - pc, ny - pr)
                    if L >= left:
                        pc, pr = pc + (nx - pc) * left / max(L, 1e-6), pr + (ny - pr) * left / max(L, 1e-6)
                        left = 0.0
                        break
                    left -= L
                    pc, pr = nx, ny
                pts[tt].append((pc, pr, v))
            seg.append((path, v, float(d[0] >= TANK_HP), float(d[2] >= RANGED_RNG)))
        for tt in (2.0, 4.0):
            pc = np.array([q[0] for q in pts[tt]], np.float32)
            pr = np.array([q[1] for q in pts[tt]], np.float32)
            pv = np.array([q[2] for q in pts[tt]], np.float32)
            Dp = np.hypot(tc[:, None] - pc[None, :], tr[:, None] - pr[None, :])
            for rad in (2.0, 4.0):
                if tt == 4.0 and rad == 4.0:
                    continue
                cols.append((np.exp(-(Dp ** 2) / (2 * rad * rad)) * pv[None, :]).sum(1) / 5.0)
        path_all = np.zeros(n, np.float32)
        path_tank = np.zeros(n, np.float32)
        path_rng = np.zeros(n, np.float32)
        for path, v, tk, rg in seg:
            dmin = np.full(n, 1e9, np.float32)
            for (ax, ay), (bx, by) in zip(path[:-1], path[1:]):
                vx, vy = bx - ax, by - ay
                L2 = max(vx * vx + vy * vy, 1e-6)
                tpar = np.clip(((tc - ax) * vx + (tr - ay) * vy) / L2, 0.0, 1.0)
                dmin = np.minimum(dmin, np.hypot(tc - (ax + tpar * vx), tr - (ay + tpar * vy)))
            if len(path) == 1:
                dmin = np.hypot(tc - path[0][0], tr - path[0][1])
            k = np.exp(-(dmin ** 2) / (2 * 1.5 * 1.5)) * v / 5.0
            path_all += k
            path_tank += k * tk
            path_rng += k * rg
        cols += [path_all, path_tank, path_rng, np.minimum(path_all, 1.0)]
    else:
        cols += [np.zeros(n, np.float32)] * N_PATH
    # globals
    el = float(frame.get("elixir") or 0.0)
    tw = frame.get("towers") or {}
    push = sum(f[2][10] * max(0.1, min(1.0, f[3])) for f in foes if f[1] >= T.FIRST_OWN_ROW) if foes else 0.0
    g = [el / 10.0, push / 10.0, float(tw.get("your_left") if isinstance(tw.get("your_left"), (int, float)) else 1.0),
         float(tw.get("your_right") if isinstance(tw.get("your_right"), (int, float)) else 1.0),
         float(frame.get("t") or 0.0) / 180.0]
    cols += [np.full(n, v, np.float32) for v in g]
    X = np.stack(cols, 1).astype(np.float32)
    assert X.shape[1] == N_FEATS, (X.shape, N_FEATS)
    return X


# ---- model ------------------------------------------------------------------------------------------------------------------------------
_NET: dict = {}


def load(path: Path = WEIGHTS) -> Optional[dict]:
    key = str(path)
    try:
        mt = path.stat().st_mtime
    except OSError:
        return None
    if key in _NET and _NET[key]["mtime"] == mt:
        return _NET[key]
    d = np.load(path, allow_pickle=False)
    if int(d["n_feats"]) != N_FEATS:
        return None
    k = int(d["n_layers"])
    net = {"W": [d["W%d" % i] for i in range(k)], "b": [d["b%d" % i] for i in range(k)], "mu": d["mu"], "sd": d["sd"], "mtime": mt}
    _NET[key] = net
    return net


def save(path: Path, W: list, b: list, mu, sd) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    arrs = {"W%d" % i: w for i, w in enumerate(W)}
    arrs.update({"b%d" % i: v for i, v in enumerate(b)})
    np.savez(path, n_layers=len(W), n_feats=N_FEATS, mu=mu, sd=sd, **arrs)


def forward(net: dict, X: np.ndarray) -> np.ndarray:
    h = (X - net["mu"]) / net["sd"]
    for i, (w, bb) in enumerate(zip(net["W"], net["b"])):
        h = h @ w + bb
        if i < len(net["W"]) - 1:
            h = np.maximum(h, 0.0)
    return h[:, 0]


def pick(frame: dict, card: str, kb: Optional[dict] = None, path: Path = WEIGHTS) -> Optional[tuple]:
    """(x, y, info) of the best tile for `card` by the learned scorer, or None without weights / tiles."""
    net = load(path)
    if net is None:
        return None
    building = bool((unit_desc(card) or GENERIC)[9])
    tiles, xy = legal_tiles(frame, building)
    if not tiles:
        return None
    s = forward(net, features(frame, card, tiles, kb))
    j = int(s.argmax())
    return float(xy[j][0]), float(xy[j][1]), {"tile": tiles[j], "score": round(float(s[j]), 3), "n": len(tiles)}
