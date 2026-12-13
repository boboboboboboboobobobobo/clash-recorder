"""Metrics of a sim.model.Params on sim.archive windows (A tower damage, B survival, D defence) and on logged plays (F look-ahead).

window_metrics(wins, p)  -> dict with per-side 10 s / 5 s MAE, zero MAE, bias, r, survival accuracy, defence agreement, per-card bias
lookahead_metrics(rows, p, policy) -> pairwise agreement, play-effect r, ... (see sim.policy for the opponent modes)
All on saved data; deterministic.
"""
from __future__ import annotations

import math
import statistics
from collections import defaultdict

from . import model as M

HZ = (5.0, 10.0)


def fmean(xs):
    return statistics.fmean(xs) if xs else float("nan")


def pearson(xs, ys):
    n = len(xs)
    if n < 3:
        return float("nan")
    mx, my = fmean(xs), fmean(ys)
    sx = math.sqrt(sum((x - mx) ** 2 for x in xs))
    sy = math.sqrt(sum((y - my) ** 2 for y in ys))
    if sx == 0 or sy == 0:
        return float("nan")
    return sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / (sx * sy)


def window_records(wins: list, p, dt: float = 0.1, clean: bool = True) -> dict:
    """Replay every window once (10 s, snapshot at 5 s). clean=False keeps the misread tower rows (the old report's filter)."""
    lanes, surv, kills = [], [], []
    for w in wins:
        a, h0, died = M.replay_window(w, max(HZ), p, dt=dt, snaps=HZ)
        for L in w["lanes"]:
            if clean and not L["ok"]:
                continue
            team, k, H = L["team"], L["lane"], L["H"]
            if h0[(team, k)] <= 0:
                continue
            pred = max(0.0, h0[(team, k)] - a.snaps[H][(team, k)])
            lanes.append({"m": w["m"], "H": H, "team": team, "lane": k, "pred": pred, "real": L["real"],
                          "base": min(L["prev"], h0[(team, k)]), "att": w["att"][team]})
        a0 = M.build_arena(w["st"], p, w.get("tmax"))
        for e in a0.units():
            if not (isinstance(e.tag, tuple) and e.tag[0] == "seen") or e.n != 1 or not e.card or e.is_building:
                continue
            tid = e.tag[1]
            team = "enemy" if e.team == 1 else "friendly"
            ls = w["last"].get((team, tid), 0.0)
            for H in HZ:
                surv.append({"H": H, "card": e.card, "team": e.team, "sim_alive": not (tid in died and died[tid] <= H + 1e-9),
                             "real_alive": ls >= H - 0.6})
        tags = {e.tag[1] for e in a0.units(1) if isinstance(e.tag, tuple)}
        ids = [x for x in w["half"] if x in tags]
        if ids:
            H = max(HZ)
            real_t = max(w["last"].get(("enemy", tid), 0.0) for tid in ids)
            sim_t = max(died.get(tid, 99.0) for tid in ids)
            kills.append({"real": real_t if real_t < H - 0.6 else None, "sim": sim_t if sim_t <= H else None})
    return {"lanes": lanes, "surv": surv, "kills": kills}


def summarize(rec: dict) -> dict:
    out = {}
    lanes = rec["lanes"]
    for H in HZ:
        for team, side in ((0, "ours"), (1, "enemy")):
            xs = [x for x in lanes if x["H"] == H and x["team"] == team]
            if not xs:
                continue
            out[f"A{H:.0f}_{side}"] = {
                "n": len(xs), "mae": fmean([abs(x["pred"] - x["real"]) for x in xs]), "zero": fmean([x["real"] for x in xs]),
                "base": fmean([abs(x["base"] - x["real"]) for x in xs]), "bias": fmean([x["pred"] - x["real"] for x in xs]),
                "r": pearson([x["pred"] for x in xs], [x["real"] for x in xs])}
    byc = defaultdict(list)
    for x in lanes:
        if x["H"] == 10.0 and x["lane"] != "king":
            for c in x["att"]:
                byc[c].append(x)
    out["card_bias"] = {c: (len(xs), fmean([x["pred"] - x["real"] for x in xs])) for c, xs in byc.items() if len(xs) >= 20}
    for H in HZ:
        xs = [x for x in rec["surv"] if x["H"] == H]
        if xs:
            ra = fmean([float(x["real_alive"]) for x in xs])
            out[f"B{H:.0f}"] = {"n": len(xs), "acc": fmean([float(x["sim_alive"] == x["real_alive"]) for x in xs]), "majority": max(ra, 1 - ra),
                                "real_alive": ra, "sim_alive": fmean([float(x["sim_alive"]) for x in xs])}
    bys = defaultdict(list)
    for x in rec["surv"]:
        if x["H"] == 10.0:
            bys[x["card"]].append(x)
    out["card_surv"] = {c: (len(xs), fmean([float(x["real_alive"]) for x in xs]), fmean([float(x["sim_alive"]) for x in xs]))
                        for c, xs in bys.items() if len(xs) >= 25}
    ks = rec["kills"]
    if ks:
        both = [x for x in ks if x["real"] is not None and x["sim"] is not None]
        rn = fmean([float(x["real"] is None) for x in ks])
        out["D"] = {"n": len(ks), "agree": fmean([float((x["real"] is None) == (x["sim"] is None)) for x in ks]), "majority": max(rn, 1 - rn),
                    "kt_mae": fmean([abs(x["sim"] - x["real"]) for x in both]), "kt_bias": fmean([x["sim"] - x["real"] for x in both])}
    return out


def window_metrics(wins: list, p, dt: float = 0.1, clean: bool = True) -> dict:
    return summarize(window_records(wins, p, dt, clean))


def loss(summary: dict, w_surv: float = 400.0) -> float:
    """The fitting objective: 10 s tower-damage MAE of both sides + |bias| + survival error at 10 s (scaled to hp)."""
    v = 0.0
    for side in ("ours", "enemy"):
        s = summary.get(f"A10_{side}")
        if s:
            v += s["mae"] + 0.5 * abs(s["bias"])
    b = summary.get("B10")
    if b:
        v += w_surv * (1.0 - b["acc"])
    return v


def real_net(lab, idx=3):
    d = lab.get("dmg") or {}
    rev = lab.get("rev") or {}
    g = lambda k: 0.0 if rev.get(k) else float((d.get(k) or [0] * 8)[idx] or 0.0)  # noqa: E731
    return g("enemy_left") + g("enemy_right") - g("your_left") - g("your_right")


def signature(fr):
    foes = [u for u in fr.get("units") or [] if u.get("team") == "enemy" and float(u.get("y") or 0) > 450]
    lane = "-" if not foes else ("L" if sum(1 for u in foes if u["x"] < 290.7) * 2 >= len(foes) else "R")
    el = float(fr.get("elixir") or 0)
    tw = fr.get("towers") or {}
    down = tuple(int((tw.get(k) or 0) <= 0) for k in ("your_left", "your_right", "enemy_left", "enemy_right"))
    return (min(len(foes), 2), lane, 0 if el < 4 else (1 if el < 7 else 2), down)


def _opp_for(mode, answers, row, play, arena, horizon):
    from . import core
    from . import policy as P
    if mode == "oracle":
        return P.oracle_deploys(row.get("name"), float(row.get("t") or 0.0), horizon)
    if mode == "answer" and answers is not None and play:
        return answers.answer(play, core.enemy_deck(row["frame"]), arena.elixir[1], core.play_tile(play))
    return None


def lookahead_metrics(rows: list, p, mode: str = "idle", answers=None, tmax_by_name: dict = None, horizon: float = 12.0,
                      dt: float = 0.2, pair_cap: int = 60, pair_min: float = 200.0, pair_max: int = 1500) -> dict:
    """Section F on logged plays (kind 0 rows of state/brain/rows.jsonl.gz). mode: 'idle' (enemy plays nothing), 'answer'
    (sim.policy.AnswerModel), 'oracle' (the enemy's real next deploys from the units log)."""
    from . import core
    recs = []
    tmax_by_name = tmax_by_name or {}
    for r in rows:
        if r.get("kind") != 0:
            continue
        fr = r["frame"]
        try:
            base = core.arena_from(fr, params=p, tmax=tmax_by_name.get(r.get("name")))
        except Exception:       # noqa: BLE001
            continue
        play = dict(r["play"])
        oa = core.rollout(base, horizon, dt, play, opp=_opp_for(mode, answers, r, play, base, horizon))
        oh = core.rollout(base, horizon, dt, None, opp=_opp_for(mode, answers, r, None, base, horizon))
        recs.append({"r": r, "real": real_net(r["lab"]), "act": oa["net_tower"], "hold": oh["net_tower"], "sig": signature(fr),
                     "play": play})
    by = defaultdict(list)
    for x in recs:
        by[x["sig"]].append(x)
    pairs = []
    for xs in by.values():
        xs = xs[:pair_cap]
        for i in range(len(xs)):
            for j in range(i + 1, len(xs)):
                A_, B_ = xs[i], xs[j]
                if A_["play"]["card"] == B_["play"]["card"] and abs(A_["play"]["x"] - B_["play"]["x"]) < 60:
                    continue
                if abs(A_["real"] - B_["real"]) < pair_min:
                    continue
                pairs.append((A_, B_))
    if len(pairs) > pair_max:
        stride = len(pairs) / pair_max
        pairs = [pairs[int(k * stride)] for k in range(pair_max)]
    agree = n = 0
    for A_, B_ in pairs:
        d = 0.0
        for X in (A_, B_):
            board = X["r"]
            a = core.arena_from(board["frame"], params=p, tmax=tmax_by_name.get(board.get("name")))
            for play, sgn in ((A_["play"], 1.0), (B_["play"], -1.0)):
                o = core.rollout(a, horizon, dt, play, opp=_opp_for(mode, answers, board, play, a, horizon))
                d += sgn * o["net_tower"]
        if abs(d) < 1.0:
            continue
        n += 1
        agree += (d > 0) == (A_["real"] - B_["real"] > 0)
    reals = [x["real"] for x in recs]
    return {"plays": len(recs), "pairs": n, "pair_cand": len(pairs), "pair_acc": agree / max(1, n),
            "r_act": pearson([x["act"] for x in recs], reals), "r_hold": pearson([x["hold"] for x in recs], reals),
            "r_effect": pearson([x["act"] - x["hold"] for x in recs], reals),
            "mae": fmean([abs(x["act"] - x["real"]) for x in recs]), "mae_mean": fmean([abs(v - fmean(reals)) for v in reals])}


__all__ = ["lookahead_metrics", "real_net", "window_records", "summarize", "window_metrics", "loss", "pearson", "fmean"]
