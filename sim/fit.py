"""Fit sim.model.Params on the 'fit' matches of the archive (saved data only). Test matches are never used here.

    p = fit_all(fit_windows, log=print)       # returns Params; fit_windows from sim.archive.extract(only="fit")

Steps (each kept only if it lowers the objective sim.evaluate.loss on a held-back half of the FIT windows, so the fit itself does not
overfit its own sample):
 1. speed per card from the logged tracks: median of moving-segment speeds (0.8-2.5 s apart, > 0.25 x the data speed) / data speed;
 2. tower levels on; body blocking on/off; retarget pause; troop damage on towers;
 3. hit points / damage per role (tank / swarm / other);
 4. hit points per card (survival + damage), grid, shrunk toward the role value by sample size;
 5. unknown units: hp / dps per coarse class, grid.
"""
from __future__ import annotations

import math
import statistics
from collections import defaultdict

from crsim import cards as C

from . import archive as A
from . import evaluate as E
from . import model as M


def fit_speeds(limit: int = 0, min_tracks: int = 8) -> dict:
    """card -> speed multiplier (logged / data), from fit matches."""
    per = defaultdict(list)
    from crsim import fromstate as FS
    for name, sp, rows, tr, events in A.tracks(limit=limit, only="fit"):
        for (team, tid), obs in tr.items():
            card = obs[0][1].get("type")
            if not card:
                continue
            cs = C.card_spec(card, 4)
            if cs is None or not cs.units or cs.kind != "troop":
                continue
            v0 = cs.units[0][0].speed
            if v0 <= 0:
                continue
            pts = [(t, FS.ground_tile(u)) for t, u in obs]
            segs = []
            k = 0
            for i in range(len(pts)):
                while k < len(pts) and pts[k][0] - pts[i][0] < 0.8:
                    k += 1
                if k >= len(pts) or pts[k][0] - pts[i][0] > 2.5:
                    continue
                (t1, (x1, y1)), (t2, (x2, y2)) = pts[i], pts[k]
                v = math.hypot(x2 - x1, y2 - y1) / (t2 - t1)
                if v > 0.25 * v0:
                    segs.append(v)
            if len(segs) >= 3:
                per[card].append(statistics.median(segs) / v0)
    out = {}
    for c, vs in per.items():
        if len(vs) >= min_tracks:
            m = statistics.median(vs)
            n = len(vs)
            m = 1.0 + (m - 1.0) * n / (n + 20.0)          # shrink toward 1 with few tracks
            out[c] = round(max(0.5, min(1.3, m)), 3)
    return out


def _score(wins, p, dt):
    return E.loss(E.window_metrics(wins, p, dt))


def fit_all(wins: list, log=print, dt: float = 0.2, sample: int = 1600, speeds: dict = None) -> M.Params:
    wins = sorted(wins, key=lambda w: (w["m"], w["t0"]))
    # two halves by match: A to search, B to confirm each step
    ms = sorted({w["m"] for w in wins})
    half = set(ms[::2])
    WA = [w for w in wins if w["m"] in half]
    WB = [w for w in wins if w["m"] not in half]
    if len(WA) > sample:
        WA = WA[:: max(1, len(WA) // sample)]
    if len(WB) > sample:
        WB = WB[:: max(1, len(WB) // sample)]
    p = M.Params()
    cur_a, cur_b = _score(WA, p, dt), _score(WB, p, dt)
    log(f"fit: plain model loss A {cur_a:.1f} B {cur_b:.1f} ({len(WA)} / {len(WB)} windows)")

    def try_(q, label):
        nonlocal p, cur_a, cur_b
        la = _score(WA, q, dt)
        if la < cur_a - 0.5:
            lb = _score(WB, q, dt)
            if lb < cur_b:
                p, cur_a, cur_b = q, la, lb
                log(f"  keep {label}: A {la:.1f} B {lb:.1f}")
                return True
            log(f"  drop {label}: A {la:.1f} better, B {lb:.1f} not")
            return False
        log(f"  drop {label}: A {la:.1f}")
        return False

    if speeds is None:
        speeds = fit_speeds()
    log(f"speeds fitted for {len(speeds)} cards: " + ", ".join(f"{c} {v}" for c, v in sorted(speeds.items())))
    try_(p.copy(speed=dict(speeds)), "per-card speeds from tracks")
    try_(p.copy(tower_levels=True), "tower levels")
    try_(p.copy(collide=True), "body blocking")
    for rs in (0.3, 0.6, 1.0):
        try_(p.copy(retarget_s=rs), f"retarget pause {rs}")
    for tm in (0.85, 0.7, 0.55):
        try_(p.copy(tower_mult=tm), f"troop->tower damage x{tm}")
    for r in ("tank", "swarm", "other"):
        for m in (0.6, 0.8, 1.25):
            try_(p.copy(role_hp={**p.role_hp, r: m}), f"{r} hp x{m}")
        for m in (0.7, 1.3):
            try_(p.copy(role_dmg={**p.role_dmg, r: m}), f"{r} dmg x{m}")
    # per card hp: cards seen in >= 40 windows of the fit sample
    cnt = defaultdict(int)
    for w in WA + WB:
        for u in w["st"]["enemy_units"] + w["st"]["friendly_units"]:
            if u.get("type"):
                cnt[u["type"]] += 1
    for card, n in sorted(cnt.items(), key=lambda kv: -kv[1]):
        if n < 40 or C.card_spec(card, 4) is None:
            continue
        sub_a = [w for w in WA if any(u.get("type") == card for u in w["st"]["enemy_units"] + w["st"]["friendly_units"])]
        sub_b = [w for w in WB if any(u.get("type") == card for u in w["st"]["enemy_units"] + w["st"]["friendly_units"])]
        if len(sub_a) < 15 or len(sub_b) < 15:
            continue
        base_a, base_b = _score(sub_a, p, dt), _score(sub_b, p, dt)
        best = None
        for m in (0.55, 0.75, 1.3):
            q = p.copy(hp={**p.hp, card: m})
            la = _score(sub_a, q, dt)
            if la < base_a - 1.0 and (best is None or la < best[0]):
                best = (la, m, q)
        if best is not None:
            lb = _score(sub_b, best[2], dt)
            if lb < base_b:
                p = best[2]
                log(f"  keep {card} hp x{best[1]} (A {base_a:.0f}->{best[0]:.0f}, B {base_b:.0f}->{lb:.0f}, n {len(sub_a)}/{len(sub_b)})")
    cur_a, cur_b = _score(WA, p, dt), _score(WB, p, dt)
    log(f"after per-card hp: A {cur_a:.1f} B {cur_b:.1f}")
    # unknown units by coarse class
    gen = defaultdict(int)
    for w in WA:
        for u in w["st"]["enemy_units"]:
            if not u.get("type"):
                gs = C.generic_unit(u.get("coarse") if isinstance(u.get("coarse"), dict) else None)
                gen[M.generic_class(gs)] += 1
    for gcls, n in sorted(gen.items(), key=lambda kv: -kv[1])[:5]:
        if n < 40:
            continue
        hpc = gcls.split("/")[0]
        hp0, dps0 = C.GENERIC_HP[hpc], C.GENERIC_DPS[hpc]
        for hm, dm in ((0.6, 1.0), (1.0, 0.6), (0.6, 0.6), (1.4, 1.0), (1.0, 1.4)):
            try_(p.copy(generic={**p.generic, gcls: {"hp": hp0 * hm, "dps": dps0 * dm}}), f"unknown {gcls} hp x{hm} dps x{dm}")
    return p


__all__ = ["fit_speeds", "fit_all"]
