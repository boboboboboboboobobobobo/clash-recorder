"""Full-AI engine (2026-12-13): one learned value model decides WHEN, WHICH card and WHERE. No rules at run time.

Every decision tick the candidates are WAIT plus the best spot of every card in hand (brain_policy.rank: imitation net + 9 s simulator
lookahead; brain_policy.place: learned placement checked in the simulator). A small network Q(state, action) predicts the outcome of
each candidate (tower damage difference over the next REWARD_S seconds + a share of the match result); the highest is done.
Q is trained by tools/train_q.py from self-play (tools/selfplay.py engine 'ai'), generation after generation.

psi(state, action): N_S state features, N_A action features (all zero but the flag for WAIT). Card features are generic (cost, kind,
air, splash, win condition...), not one-hots of a deck, so the model carries over to other decks.
"""
from __future__ import annotations

import random
from pathlib import Path
from typing import Optional

import numpy as np

import brain_feats as bf

ROOT = Path(__file__).resolve().parent
WEIGHTS = ROOT / "data" / "brain" / "q.npz"
CENTRE_X, OWN_HALF_Y = 290.0, 380.0
N_S, N_A = 30, 26
N_S2, N_A2 = 12, 6                 # 2026-12-13 v2: what the opponent has shown, air threats, our anti-air (appended: old weights still load)
N_V1 = N_S + N_A
N_PSI = N_V1 + N_S2 + N_A2
STATE_COLS = list(range(N_S)) + list(range(N_V1, N_V1 + N_S2))
TOP_CARDS = 4
_NET = {"mtime": None, "net": None, "path": None}
_RNG = random.Random(7)


def _xy(u) -> bool:
    return isinstance(u.get("x"), (int, float)) and isinstance(u.get("y"), (int, float))


def _val(u, kb) -> float:
    return float(bf.unit_value(u.get("type"), kb) or 1.5)


def _air(u) -> bool:
    return (u.get("coarse") or {}).get("air_ground") == "air"


def state_vec(state: dict, kb: Optional[dict]) -> np.ndarray:
    s = np.zeros(N_S, np.float32)
    el = float(state.get("elixir") or 0.0)
    opp = (state.get("opponent") or {})
    oe = opp.get("elixir_est")
    oe = float(oe) if isinstance(oe, (int, float)) else 5.0
    en = [u for u in state.get("enemy_units") or [] if _xy(u)]
    fr = [u for u in state.get("friendly_units") or [] if _xy(u)]
    t = float(state.get("t") or 0.0)
    tw = state.get("towers") or {}
    g = lambda k: float(tw[k]) if isinstance(tw.get(k), (int, float)) else 1.0  # noqa: E731
    hand = [h for h in state.get("hand") or [] if h.get("card")]
    costs = [float(h.get("cost") or bf.card_info(h["card"], kb)["cost"] or 0.0) for h in hand]
    s[0], s[1], s[2] = el / 10.0, oe / 10.0, (el - oe) / 10.0
    for i, left in ((0, True), (1, False)):
        side = [u for u in en if (u["x"] < CENTRE_X) == left]
        s[3 + i] = sum(_val(u, kb) for u in side if u["y"] >= OWN_HALF_Y - 20) / 10.0      # on our half
        s[5 + i] = sum(_val(u, kb) for u in side if u["y"] < OWN_HALF_Y - 20) / 10.0       # still on theirs
        s[7 + i] = sum(1 for u in side if _air(u)) / 5.0
        mine = [u for u in fr if (u["x"] < CENTRE_X) == left]
        s[9 + i] = sum(_val(u, kb) for u in mine if u["y"] >= OWN_HALF_Y) / 10.0
        s[11 + i] = sum(_val(u, kb) for u in mine if u["y"] < OWN_HALF_Y) / 10.0
    s[13] = sum(1 for u in en if _val(u, kb) <= 1.0) / 8.0
    s[14], s[15], s[16] = g("your_left"), g("your_right"), g("your_king")
    s[17], s[18], s[19] = g("enemy_left"), g("enemy_right"), g("enemy_king")
    s[20] = min(1.0, t / 180.0)
    s[21] = float(t >= 120.0)
    s[22] = float(t >= 180.0)
    s[23] = (min(costs) if costs else 10.0) / 10.0
    s[24] = (max(costs) if costs else 0.0) / 10.0
    s[25] = sum(1 for c in costs if c <= el) / 4.0
    s[26] = float(any(bf.card_info(h["card"], kb)["kind"] == "spell" for h in hand))
    s[27] = float(any(bf.card_info(h["card"], kb)["kind"] == "building" for h in hand))
    lt = float(opp.get("last_deploy_t") or -30.0)
    s[28] = min(1.0, max(0.0, (t - lt) / 15.0))
    s[29] = float(el >= 9.5)
    return s


def _prof(card):
    p = bf._profile(card)
    return {"flying": bool(getattr(p, "flying", False)), "count": float(getattr(p, "count", 1) or 1),
            "cost": float(getattr(p, "cost", 0) or 0), "bo": bool(getattr(p, "buildings_only", False)),
            "hits_air": bool(getattr(p, "hits_air", False)), "splash": bool(getattr(p, "splash", False))}


def note_seen(state: dict, memory: Optional[dict]) -> dict:
    """Enemy unit types seen so far this match (kept in the engine's per-match memory)."""
    if memory is None:
        return {}
    seen = memory.setdefault("_q_seen", {})
    for u in state.get("enemy_units") or []:
        t = u.get("type")
        if t and t not in seen:
            seen[t] = _prof(t)
    return seen


def state_vec2(state: dict, kb: Optional[dict], memory: Optional[dict]) -> np.ndarray:
    s = np.zeros(N_S2, np.float32)
    en = [u for u in state.get("enemy_units") or [] if _xy(u)]
    fr = [u for u in state.get("friendly_units") or [] if _xy(u)]
    el = float(state.get("elixir") or 0.0)
    for i, left in ((0, True), (1, False)):
        side = [u for u in en if (u["x"] < CENTRE_X) == left]
        s[i] = sum(_val(u, kb) for u in side if _air(u) and u["y"] >= OWN_HALF_Y - 20) / 10.0
        s[2 + i] = sum(_val(u, kb) for u in side if u.get("type") and _prof(u["type"])["bo"]) / 10.0
    seen = list(note_seen(state, memory).values())
    s[4] = min(1.0, sum(1 for p in seen if p["flying"]) / 3.0)
    s[5] = float(any(p["flying"] and p["bo"] for p in seen))
    s[6] = min(1.0, sum(1 for p in seen if p["count"] >= 3) / 3.0)
    s[7] = min(1.0, sum(1 for p in seen if p["cost"] >= 6) / 2.0)
    s[8] = float(any(p["bo"] and not p["flying"] for p in seen))
    hand = [h for h in state.get("hand") or [] if h.get("card")]
    aa = [h for h in hand if bf.card_info(h["card"], kb)["hits_air"]]
    s[9] = len(aa) / 4.0
    s[10] = float(any(float(h.get("cost") or 99.0) <= el for h in aa))
    s[11] = sum(_val(u, kb) for u in fr if u.get("type") and _prof(u["type"])["hits_air"] and u["y"] >= OWN_HALF_Y) / 10.0
    return s


def action_vec2(state: dict, row: Optional[dict], kb: Optional[dict]) -> np.ndarray:
    a = np.zeros(N_A2, np.float32)
    if row is None:
        return a
    p = row["play"]
    card = p.get("card")
    info, pr = bf.card_info(card, kb), _prof(card)
    x, y = float(p.get("x") or 0.0), float(p.get("y") or 0.0)
    left = x < CENTRE_X
    en = [u for u in state.get("enemy_units") or [] if _xy(u)]
    hand = [h for h in state.get("hand") or [] if h.get("card")]
    aa = [h for h in hand if bf.card_info(h["card"], kb)["hits_air"]]
    a[0] = float(info["hits_air"] and len(aa) == 1)                         # spends our last anti-air card
    air_same = sum(_val(u, kb) for u in en if _air(u) and (u["x"] < CENTRE_X) == left and u["y"] >= OWN_HALF_Y - 20)
    a[1] = air_same / 10.0
    a[2] = 0.0 if info["hits_air"] else air_same / 10.0                     # an air threat this card cannot touch
    a[3] = min(1.0, pr["count"] / 15.0)
    near = [u for u in en if ((u["x"] - x) ** 2 + (u["y"] - y) ** 2) ** 0.5 <= 120.0]
    a[4] = (sum(1 for u in near if _val(u, kb) <= 1.5) / 5.0) if (pr["splash"] or (info["radius"] or 0.0) > 0.0) else 0.0
    a[5] = float(pr["flying"])
    return a


def psi(state: dict, cands: list, kb: Optional[dict], memory: Optional[dict]) -> np.ndarray:
    s, s2 = state_vec(state, kb), state_vec2(state, kb, memory)
    return np.stack([np.concatenate([s, action_vec(state, c, kb), s2, action_vec2(state, c, kb)]) for c in cands])


N_M = 16                           # 2026-12-19 matchup block: the candidate card's own numbers against the enemy troops it would meet
N_PSI3 = N_PSI + N_M
TILE_PX = 20.0                     # mean of clash_recorder.tiles TILE_W 22.08 and ROW_PITCH 18.05


def _enemy_spec(u):
    from crsim import cards as C
    cs = C.card_spec(u["type"]) if u.get("type") else None
    if cs is not None and cs.units:
        return cs.units[0][0]
    return C.generic_unit(u.get("coarse"))


def matchup(state: dict, cands: list, kb: Optional[dict]) -> np.ndarray:
    """(len(cands), N_M): card statistics only, no table of counters. Enemy bodies count at the assumed enemy level and at full hit points
    (the recorder reads neither); an unnamed enemy is crsim.cards.generic_unit of its coarse class. Row of WAIT: zeros.
    Troop / building: enemies = the ones on our half of the play's lane or within 120 px of the spot. Spell: enemies inside its radius."""
    from crsim import cards as C
    out = np.zeros((len(cands), N_M), np.float32)
    en = [(u, _enemy_spec(u)) for u in state.get("enemy_units") or [] if _xy(u)]
    lv = C.our_levels()
    for k, row in enumerate(cands):
        if row is None:
            continue
        p = row["play"]
        cs = C.card_spec(p.get("card"), lv.get(p.get("card")))
        if cs is None:
            continue
        x, y = float(p.get("x") or 0.0), float(p.get("y") or 0.0)
        left = x < CENTRE_X
        dist = lambda u: ((u["x"] - x) ** 2 + (u["y"] - y) ** 2) ** 0.5  # noqa: E731
        a = out[k]
        if cs.spell is not None:
            sp = cs.spell
            hit = [(u, e) for u, e in en if dist(u) <= sp.radius * TILE_PX and (sp.hits_air if e.flying else sp.hits_ground)]
            a[0], a[1] = len(hit) / 8.0, sum(e.hp for _, e in hit) / 4000.0
            a[2] = sum(e.dmg / max(e.hit_s, .1) for _, e in hit) / 600.0
            a[3] = max((e.hp for _, e in hit), default=0.0) / 4000.0
            a[14] = sum(min(e.hp, sp.dmg) for _, e in hit) / 2000.0
            a[15] = sum(_val(u, kb) for u, e in hit if e.hp <= sp.dmg) / 10.0
            continue
        if not cs.units:
            continue
        T = [(u, e) for u, e in en if ((u["x"] < CENTRE_X) == left and u["y"] >= OWN_HALF_Y - 20) or dist(u) <= 120.0]
        hp = sum(u.hp * n for u, n in cs.units)
        dps = sum(u.dmg / max(u.hit_s, .1) * n for u, n in cs.units)
        hitd = max(u.dmg for u, _ in cs.units)
        bodies = max(1, cs.bodies)
        splash = any(u.splash > 0 for u, _ in cs.units)
        air_ok, gnd_ok = any(u.hits_air for u, _ in cs.units), any(u.hits_ground for u, _ in cs.units)
        bonly = all(u.bonly for u, _ in cs.units)
        flying = all(u.flying for u, _ in cs.units)
        a[10], a[11], a[12] = hp / 4000.0, dps / 600.0, hitd / 800.0
        if not T:
            continue
        thp = sum(e.hp for _, e in T)
        reach = [] if bonly else [e for _, e in T if (air_ok if e.flying else gnd_ok)]
        a[0], a[1] = len(T) / 8.0, thp / 4000.0
        a[2] = sum(e.dmg / max(e.hit_s, .1) for _, e in T) / 600.0
        a[3] = max(e.hp for _, e in T) / 4000.0
        a[4] = thp / len(T) / 1500.0
        a[5] = sum(e.hp for e in reach) / max(thp, 1.0)
        if reach and dps > 0:
            if splash:
                ttk = max(e.hp for e in reach) / dps
            else:
                hs = max(u.hit_s for u, _ in cs.units)
                ttk = sum(-(-e.hp // max(hitd, 1.0)) for e in reach) * hs / bodies
                a[7] = 1.0 - sum(min(1.0, e.hp / max(hitd, 1.0)) for e in reach) / len(reach)
            a[6] = min(1.0, ttk / 15.0)
        else:
            a[6] = 1.0
        hurts = [e for _, e in T if not e.bonly and (e.hits_air if flying else e.hits_ground)]
        edps = sum(e.dmg / max(e.hit_s, .1) for e in hurts)
        a[8] = min(1.0, hp / edps / 15.0) if edps > 0 else 1.0
        a[9] = edps / max(sum(e.dmg / max(e.hit_s, .1) for _, e in T), 1.0)
        a[13] = sum(e.hp for _, e in T if e.bonly) / max(thp, 1.0)
    return out


def psi3(state: dict, cands: list, kb: Optional[dict], memory: Optional[dict]) -> np.ndarray:
    return np.concatenate([psi(state, cands, kb, memory), matchup(state, cands, kb)], axis=1)


def action_vec(state: dict, row: Optional[dict], kb: Optional[dict]) -> np.ndarray:
    """row: a brain_policy.rank row (play, score, sim, adv); None = WAIT."""
    a = np.zeros(N_A, np.float32)
    if row is None:
        a[0] = 1.0
        return a
    p = row["play"]
    info = bf.card_info(p.get("card"), kb)
    x, y = float(p.get("x") or 0.0), float(p.get("y") or 0.0)
    el = float(state.get("elixir") or 0.0)
    cost = float(p.get("cost") or info["cost"] or 0.0)
    en = [u for u in state.get("enemy_units") or [] if _xy(u)]
    a[1] = cost / 10.0
    a[2] = (el - cost) / 10.0
    a[3], a[4], a[5] = float(info["kind"] == "troop"), float(info["kind"] == "spell"), float(info["kind"] == "building")
    a[6], a[7], a[8] = float(info["hits_air"]), float(info["wincon"]), float((info["radius"] or 0.0) > 0.0)
    a[9] = float(info["buildings_only"])
    z = 0 if y >= 545.0 else 1 if y >= 440.0 else 2 if y >= OWN_HALF_Y else 3
    a[10 + z] = 1.0
    left = x < CENTRE_X
    same = [u for u in en if (u["x"] < CENTRE_X) == left]
    other = [u for u in en if (u["x"] < CENTRE_X) != left]
    thr_same = sum(_val(u, kb) for u in same if u["y"] >= OWN_HALF_Y - 20)
    thr_other = sum(_val(u, kb) for u in other if u["y"] >= OWN_HALF_Y - 20)
    a[14], a[15] = thr_same / 10.0, thr_other / 10.0
    near = [u for u in en if ((u["x"] - x) ** 2 + (u["y"] - y) ** 2) ** 0.5 <= 120.0]
    a[16] = sum(_val(u, kb) for u in near) / 10.0
    a[17] = len(near) / 5.0
    a[18] = sum(1 for u in near if _air(u)) / 5.0
    tw = state.get("towers") or {}
    g = lambda k: float(tw[k]) if isinstance(tw.get(k), (int, float)) else 1.0  # noqa: E731
    a[19] = g("enemy_left" if left else "enemy_right")
    a[20] = g("your_left" if left else "your_right")
    a[21] = float(np.clip(row.get("score") or 0.0, -5, 5)) / 5.0
    a[22] = float(np.clip(row.get("sim") or 0.0, -5, 5)) / 5.0
    a[23] = float(np.clip(row.get("adv") or 0.0, -5, 5)) / 5.0
    fr = [u for u in state.get("friendly_units") or [] if _xy(u) and (u["x"] < CENTRE_X) == left]
    a[24] = sum(_val(u, kb) for u in fr) / 10.0
    a[25] = float(z == 3 and thr_other >= 3.0)          # attacking one side while a push is on the other
    return a


def spot_class(play: dict) -> tuple:
    """(left lane, depth zone) of a play: zone 0 = by the king tower ... 3 = on the enemy half (the zones of action_vec)."""
    x, y = float(play.get("x") or 0.0), float(play.get("y") or 0.0)
    return x < CENTRE_X, 0 if y >= 545.0 else 1 if y >= 440.0 else 2 if y >= OWN_HALF_Y else 3


def candidates(state: dict, kb: Optional[dict], memory: Optional[dict], spots: int = 1) -> list:
    """[None (WAIT)] + the best-scored play of every affordable card, at most TOP_CARDS. With spots > 1 the list continues with,
    per card, its best-scored plays in other spot classes (lane, depth zone), up to `spots` plays a card; those rows carry alt=True."""
    import brain_policy as bp
    el = float(state.get("elixir") or 0.0)
    costs = [float(h.get("cost") or 99.0) for h in state.get("hand") or [] if h.get("card")]
    if not costs or min(costs) > el + 1e-6:
        return [None]                      # nothing affordable: only WAIT
    rows = bp.rank(state, kb, memory=memory)
    best: dict = {}
    for r in rows:
        p = r["play"]
        if p is None or p.get("shadow") or p.get("slot") is None:
            continue
        if float(p.get("cost") or 0.0) > el + 1e-6:
            continue
        got = best.setdefault(p.get("card"), [])
        if len(got) < spots and all(spot_class(p) != spot_class(g["play"]) for g in got):
            got.append(r)
    cards = list(best.values())[:TOP_CARDS]
    return [None] + [dict(g[0]) for g in cards] + [dict(r, alt=True) for g in cards for r in g[1:]]


def load(path: Path = WEIGHTS) -> Optional[dict]:
    path = Path(path)
    try:
        m = path.stat().st_mtime
    except OSError:
        return None
    if _NET["mtime"] != m or _NET["path"] != str(path):
        d = np.load(path)
        if d["W0"].shape[0] not in (N_V1, N_PSI):
            return None
        _NET.update(mtime=m, path=str(path), net={k: d[k] for k in d.files})
    return _NET["net"]


def forward(net: dict, X: np.ndarray) -> np.ndarray:
    h = (X[:, :net["W0"].shape[0]] - net["mu"]) / net["sd"]          # v1 weights read the first N_V1 columns
    i = 0
    while ("W%d" % (i + 1)) in net:
        h = np.maximum(0.0, h @ net["W%d" % i] + net["b%d" % i])
        i += 1
    out = (h @ net["W%d" % i] + net["b%d" % i])[:, 0]
    if "B_W0" in net:                             # correction net on top of a base model (tools/train_q.py --base)
        out = out + forward({k[2:]: v for k, v in net.items() if k.startswith("B_")}, X)
    return out


def game_time(state: dict) -> dict:
    """The state with its times in game seconds. Live, state["t"] counts from the first frame with the battle HUD, about 10 s after the game's
    0:00 (2026-12-15: 65 of 65 matches), so the model saw double elixir and overtime 10 s late; game_t is the recorder's corrected clock.
    In the simulator t is already game time and there is no game_t."""
    t, g = state.get("t"), state.get("game_t")
    if not isinstance(t, (int, float)) or not isinstance(g, (int, float)) or g == t:
        return state
    move = lambda d, k: dict(d, **{k: d[k] + g - t}) if isinstance(d, dict) and isinstance(d.get(k), (int, float)) else d  # noqa: E731
    out = dict(state, t=g)
    if isinstance(state.get("opponent"), dict):
        out["opponent"] = move(state["opponent"], "last_deploy_t")
        if isinstance(out["opponent"].get("recent"), list):
            out["opponent"] = dict(out["opponent"], recent=[move(r, "t") for r in out["opponent"]["recent"]])
    out["last_spend"] = move(state.get("last_spend"), "t")
    return out


def decide(state: dict, kb: Optional[dict], memory: Optional[dict], path: Path = WEIGHTS, eps: float = 0.0,
           prior=None, wait_bias: Optional[float] = None) -> dict:
    """{"play": placed play or None, "psi": features of the chosen action, "q": its value}.
    prior(state, cands) -> index, used when there are no weights yet (generation 0 of training)."""
    net = load(path)
    state = game_time(state)
    # a weights file may ask for several spots per card (lane and depth are then chosen here, not by the ranker alone)
    cands = candidates(state, kb, memory, int(net["spots"]) if net is not None and "spots" in net else 1)
    X = psi(state, cands, kb, memory)
    if net is not None:
        q = forward(net, X)
        # patience: WAIT gets a bonus (the weights file carries the trained value; training matches draw their own)
        wb = wait_bias if wait_bias is not None and wait_bias == wait_bias else float(net["wait_bias"]) if "wait_bias" in net else 0.0
        q = q.copy()
        q[0] += wb
        if "alt_cost" in net:                     # an alternative spot must beat the ranker's own choice by this much
            q[[bool(c and c.get("alt")) for c in cands]] -= float(net["alt_cost"])
        if "C_n_nets" in net and len(cands) > 1:  # learned correction, trained on rollouts in which both sides keep playing
            import brain_policy as bp
            rel = (q - q[0]).astype(np.float32)
            XC = np.concatenate([X, matchup(state, cands, kb)], axis=1) if net["C_0_mu"].shape[-1] == N_PSI3 + 1 else X
            q = rel + float(net["C_alpha"]) * bp.spot_scores(net, np.concatenate([XC, rel[:, None]], axis=1), "C_")
        i = int(np.argmax(q))
    else:
        q = np.zeros(len(cands), np.float32)
        i = prior(state, cands) if prior is not None else 0
    if eps > 0 and len(cands) > 1 and memory is not None:
        # exploration (training only): a play the model would not make (rare per tick), another card, or holding back for 1-4 s
        t = float(state.get("t") or 0.0)
        if t < memory.get("_hold_until", -1.0):
            i = 0
        elif i == 0:
            if _RNG.random() < eps * 0.15:
                i = _RNG.randrange(1, len(cands))
        elif _RNG.random() < eps:
            if _RNG.random() < 0.5:
                i = _RNG.randrange(1, len(cands))
            else:
                i = 0
                memory["_hold_until"] = t + _RNG.uniform(1.0, 4.0)
    c = cands[i]
    if c is not None and not c.get("alt"):
        # WHERE: the learned placement net proposes tiles, the simulator checks them (only for the chosen card: it is the slow part).
        # An alternative spot stays where it is: placement could move it back to the lane it was chosen against.
        import brain_policy as bp
        try:
            if net is not None and "S_n_nets" in net:
                c = dict(c, play=bp.place_learned(state, dict(c["play"]), kb, memory, net))
            else:
                c = dict(c, play=bp.place(state, dict(c["play"]), kb, memory))
        except Exception:  # noqa: BLE001
            pass
    return {"play": None if c is None else c["play"], "psi": X[i].tolist(), "q": float(q[i]), "n": len(cands)}
