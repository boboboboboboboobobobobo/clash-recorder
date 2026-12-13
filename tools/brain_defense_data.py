"""Enemy pushes into our half, our first answer and the outcome, from the archived matches (saved data only).

    python tools/brain_defense_data.py      # writes state/brain/defense_pushes.jsonl.gz

A push: enemy tracks (no buildings) crossing the river (first frame at y >= RIVER_Y), grouped per lane while crossings come within GROUP_S of
the previous one. Our first answer: the first card_played event of ours placed in that lane in [start - PRE_S, start + ANSWER_S] (position from
the executor log, aligned as tools/brain_data.py does; else the first new friendly track within 2 s; spells without a logged position are
dropped from the answered set). No such play: an unanswered push (answer None) - but only when we did not play in that lane at all in
[start - PRE_S, start + ANSWER_S] with unknown position.
Outcome: hit points the lane's princess tower lost from the push start until END_PAD_S after the push ended (no enemy unit of the lane left
in our half for 2 s, at most MAX_PUSH_S after the last crossing), 5-frame medians, readings that come back up are dropped; elixir spent by
each side in the lane during the push; our units of that lane alive at the end (counter-push).
"""
from __future__ import annotations

import bisect
import collections
import gzip
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

import brain_data as bd  # noqa: E402
import brain_defense as bdf  # noqa: E402

OUT = ROOT / "state" / "brain" / "defense_pushes.jsonl.gz"
GROUP_S = 4.0
PRE_S = 2.0
ANSWER_S = 3.0
MAX_PUSH_S = 20.0
END_PAD_S = 2.0
RIVER_Y = bdf.RIVER_Y


def _tracks(un: list, kb: dict) -> dict:
    tr = collections.defaultdict(list)
    for fr in un:
        t = float(fr.get("t") or 0.0)
        for u in fr.get("units") or []:
            if u.get("team") != "enemy" or u.get("stale") or u.get("track_id") is None:
                continue
            if not isinstance(u.get("x"), (int, float)) or not isinstance(u.get("y"), (int, float)):
                continue
            tr[u["track_id"]].append((t, float(u["x"]), float(u["y"]), u.get("type"), (u.get("coarse") or {}).get("air_ground") == "air"))
    out = {}
    for tid, pts in tr.items():
        types = collections.Counter(p[3] for p in pts if p[3])
        ty = types.most_common(1)[0][0] if types else None
        if ty and (bdf.prof(ty, kb)["building"] or bdf.prof(ty, kb)["spell"]):
            continue
        air = sum(p[4] for p in pts) > len(pts) / 2
        out[tid] = {"pts": pts, "type": ty, "air": air}
    return out


def _friend_tracks(un: list) -> list:
    """(first seen t, x, y, type) of friendly tracks."""
    seen = {}
    for fr in un:
        t = float(fr.get("t") or 0.0)
        for u in fr.get("units") or []:
            if u.get("team") == "friendly" and u.get("track_id") is not None and u["track_id"] not in seen and isinstance(u.get("x"), (int, float)):
                seen[u["track_id"]] = (t, float(u["x"]), float(u["y"]), u.get("type"))
    return sorted(seen.values())


def match_pushes(mdir: Path, walls: list, plays: list, kb: dict) -> list:
    try:
        summ = json.loads((mdir / "summary.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    w0, w1 = summ.get("wall_start"), summ.get("wall_end")
    tl = bd.read_jsonl(mdir / "timeline.jsonl")
    un = bd.read_jsonl(mdir / "units.jsonl")
    if len(tl) < 40 or len(un) < 40:
        return []
    ev = bd.read_jsonl(mdir / "events.jsonl")
    tt = [float(r.get("t") or 0.0) for r in tl]
    ut = [float(r.get("t") or 0.0) for r in un]
    t_end = tt[-1]
    goff = float(np.median([float(r["game_t"]) - t for r, t in zip(tl, tt) if isinstance(r.get("game_t"), (int, float))] or [0.0]))
    series = {k: [(r.get("towers_abs") or {}).get(k) if (r.get("towers_src") or {}).get(k) != "destroyed" else 0.0 for r in tl]
              for k in ("your_left", "your_right")}
    sm = {k: bd.Smooth(v) for k, v in series.items()}
    elx = [r.get("elixir") if isinstance(r.get("elixir"), (int, float)) else None for r in tl]

    # our plays: (t, card, cost, x, y)
    ev_plays = sorted(((float(e["t"]), e.get("card"), e.get("elixir_before")) for e in ev
                       if e.get("type") == "card_played" and isinstance(e.get("t"), (int, float))), key=lambda r: r[0])
    pos = {}
    if isinstance(w0, (int, float)) and isinstance(w1, (int, float)):
        a0, a1 = bisect.bisect_left(walls, w0), bisect.bisect_right(walls, w1)
        mine, mine_w = plays[a0:a1], walls[a0:a1]
        fit = bd.window_fit(mine) if len(mine) >= 4 else None
        if fit:
            left, top, s = fit
            offs = []
            for w, p in zip(mine_w, mine):
                cand = [t for t, c, _ in ev_plays if c == p.get("card") and abs(t - (w - w0)) <= 6.0]
                if cand:
                    offs.append(min(cand, key=lambda t: abs(t - (w - w0))) - (w - w0))
            off = float(np.median(offs)) if offs else 0.0
            for w, p in zip(mine_w, mine):
                t = w - w0 + off
                best = [i for i, (te, c, _) in enumerate(ev_plays) if c == p.get("card") and abs(te - t) <= 1.5 and i not in pos]
                if best:
                    i = min(best, key=lambda i: abs(ev_plays[i][0] - t))
                    pos[i] = ((p["to"][0] - left) / s, (p["to"][1] - top) / s)
    ftr = _friend_tracks(un)
    ftt = [f[0] for f in ftr]
    ours = []
    for i, (t, card, eb) in enumerate(ev_plays):
        if not card:
            continue
        xy = pos.get(i)
        src = "exec"
        if xy is None and not bdf.prof(card, kb)["spell"]:
            k = bisect.bisect_left(ftt, t)
            near = [f for f in ftr[k:k + 6] if f[0] <= t + 2.0 and f[2] >= RIVER_Y - 40 and (f[3] in (None, card))]
            if near:
                xy, src = (near[0][1], near[0][2]), "track"
        ours.append({"t": t, "card": card, "cost": bdf.prof(card, kb)["cost"], "eb": eb, "xy": xy, "src": src})

    opp = [(float(e["t"]), float(e.get("assumed_cost") or 3.0), e.get("x"), e.get("had")) for e in ev
           if e.get("type") == "enemy_deploy" and isinstance(e.get("t"), (int, float))]
    phases = bd.phase_regen(kb)
    opp_sorted = sorted(opp)
    opp_t = [o[0] for o in opp_sorted]

    def opp_elixir(t):
        k = bisect.bisect_right(opp_t, t) - 1
        if k < 0:
            return min(10.0, 5.0 + bd.regen(0.0, t + goff, phases))
        t0, cost, _, had = opp_sorted[k]
        base = max(0.0, (had if isinstance(had, (int, float)) else 5.0) - cost)
        return min(10.0, base + bd.regen(t0 + goff, t + goff, phases))

    def frame_units(t):
        j = bisect.bisect_right(ut, t) - 1
        if j < 0 or t - ut[j] > 1.5:
            return None
        return un[j].get("units") or []

    def tower_frac(t):
        i = max(0, bisect.bisect_right(tt, t) - 1)
        return tl[i].get("towers") or {}

    def our_el(t):
        i = bisect.bisect_right(tt, t) - 1
        vals = [v for v in elx[max(0, i - 1):i + 2] if v is not None]
        return float(np.median(vals)) if vals else None

    tracks = _tracks(un, kb)
    crossings = []
    for tid, tr in tracks.items():
        pts = tr["pts"]
        for k, p in enumerate(pts):
            if p[2] >= RIVER_Y:
                if k == 0 and p[2] > RIVER_Y + 6 * bdf.TILE_PX:
                    break                                # first seen deep in our half (barrel, misread): not a river crossing
                crossings.append((p[0], bdf.lane_of(p[1]), tid))
                break
    crossings.sort()
    pushes = []
    for ln in ("left", "right"):
        cur = None
        for t, l, tid in crossings:
            if l != ln:
                continue
            if cur and t - cur["last"] <= GROUP_S:
                cur["tids"].append(tid)
                cur["last"] = t
            else:
                cur = {"lane": ln, "t0": t, "last": t, "tids": [tid]}
                pushes.append(cur)
    rows = []
    for pu in pushes:
        ln, t0 = pu["lane"], pu["t0"]
        if t0 < 3.0 or t0 > t_end - 8.0:
            continue
        # push end: no enemy unit of the lane in our half for 2 s
        tend = min(pu["last"] + MAX_PUSH_S, t_end)
        clear_since = None
        j = bisect.bisect_left(ut, pu["last"])
        while j < len(un) and ut[j] <= tend:
            here = any(u.get("team") == "enemy" and not u.get("stale") and isinstance(u.get("x"), (int, float)) and bdf.lane_of(u["x"]) == ln
                       and float(u["y"]) >= RIVER_Y - 10 for u in un[j].get("units") or [])
            if here:
                clear_since = None
            elif clear_since is None:
                clear_since = ut[j]
            elif ut[j] - clear_since >= 2.0:
                tend = clear_since
                break
            j += 1
        tend = max(tend, t0 + 4.0)
        tw = "your_" + ln
        i0 = bisect.bisect_right(tt, t0) - 1
        before = [v for v in series[tw][max(0, i0 - 4):i0 + 1] if v is not None]
        if not before or float(np.median(before)) <= 0:
            continue
        b = float(np.median(before))
        i1 = bisect.bisect_right(tt, tend + END_PAD_S)
        low = sm[tw].min(i0 + 1, i1)
        if low is None:
            continue
        after = [v for v in series[tw][i1:bisect.bisect_right(tt, tend + END_PAD_S + 8.0)] if v is not None]
        if len(after) >= 5 and float(np.median(after[-5:])) > low + bd.REVERT_HP:
            continue                                     # a misread low, not damage
        dmg = float(min(max(b - low, 0.0), 2500.0))
        # answer
        cands = [o for o in ours if t0 - PRE_S <= o["t"] <= t0 + ANSWER_S]
        lane_c = [o for o in cands if o["xy"] is not None and bdf.lane_of(o["xy"][0]) == ln]
        unknown = [o for o in cands if o["xy"] is None]
        ans = lane_c[0] if lane_c else None
        if ans is None and unknown:
            continue                                     # we played something of unknown place: cannot tell answered from not
        ta = ans["t"] if ans else t0 + 1.0
        fu = frame_units(ta - 0.2)
        if fu is None:
            continue
        tid_set = set(pu["tids"])
        push = []
        for u in fu:
            if u.get("team") != "enemy" or u.get("stale") or not isinstance(u.get("x"), (int, float)):
                continue
            if bdf.lane_of(u["x"]) != ln or float(u["y"]) < RIVER_Y - 30:
                continue
            tr = tracks.get(u.get("track_id"))
            if tr is None and u.get("track_id") is not None:
                continue                                 # a building / spell track
            ty = (tr or {}).get("type") or u.get("type")
            push.append({"x": float(u["x"]), "y": float(u["y"]), "type": ty, "air": bool((tr or {}).get("air")),
                         "in_push": u.get("track_id") in tid_set})
        if not push:
            push = []
            for tid in pu["tids"]:
                tr = tracks[tid]
                k = min(range(len(tr["pts"])), key=lambda k: abs(tr["pts"][k][0] - ta))
                p = tr["pts"][k]
                push.append({"x": p[1], "y": p[2], "type": tr["type"], "air": tr["air"], "in_push": True})
        friends = [{"x": float(u["x"]), "y": float(u["y"]), "type": u.get("type"), "hp": u.get("hp")} for u in fu
                   if u.get("team") == "friendly" and not u.get("stale") and isinstance(u.get("x"), (int, float))
                   and bdf.lane_of(u["x"]) == ln and float(u["y"]) >= RIVER_Y - 60]
        el_ours = [o for o in ours if t0 - PRE_S <= o["t"] <= tend and (o["xy"] is None or bdf.lane_of(o["xy"][0]) == ln)]
        el_opp = [o for o in opp if t0 - 6.0 <= o[0] <= tend and isinstance(o[2], (int, float)) and bdf.lane_of(o[2]) == ln]
        fe = frame_units(tend + 0.5) or []
        surv = [u for u in fe if u.get("team") == "friendly" and not u.get("stale") and isinstance(u.get("x"), (int, float))
                and bdf.lane_of(u["x"]) == ln]
        types = [tracks[t]["type"] for t in pu["tids"]]
        named = [x for x in types if x]
        main = max(set(named), key=lambda x: (bdf.prof(x, kb)["cost"], x)) if named else None
        rows.append({
            "name": mdir.name, "pile": summ.get("pile"), "lane": ln, "t0": round(t0, 2), "tend": round(tend, 2),
            "t_game": round(t0 + goff, 1), "types": types, "main": main, "n": len(pu["tids"]),
            "push": push, "friends": friends, "towers": tower_frac(t0 - 0.3),
            "elixir": our_el(ta - 0.2) if ans else our_el(t0), "opp_elixir": round(opp_elixir(t0), 2),
            "opp_spent": round(sum(o[1] for o in opp if t0 - 8.0 <= o[0] <= t0), 2),
            "answer": None if ans is None else {"card": ans["card"], "x": round(ans["xy"][0], 1), "y": round(ans["xy"][1], 1),
                                                "dt": round(ans["t"] - t0, 2), "src": ans["src"]},
            "dmg": round(dmg, 1), "spent_ours": round(sum(o["cost"] for o in el_ours), 2), "spent_opp": round(sum(o[1] for o in el_opp), 2),
            "survivors": len(surv),
        })
    return rows


def main() -> int:
    kb = json.loads((ROOT / "cards.json").read_text(encoding="utf-8"))
    walls, plays = bd.load_batches()
    n = na = 0
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(OUT, "wt", encoding="utf-8") as f:
        for pile in ("win", "loss", "unknown"):
            d = ROOT / "state" / "matches" / pile
            if not d.is_dir():
                continue
            for mdir in sorted(d.iterdir()):
                if not mdir.is_dir():
                    continue
                for r in match_pushes(mdir, walls, plays, kb):
                    f.write(json.dumps(r, separators=(",", ":")) + "\n")
                    n += 1
                    na += r["answer"] is not None
    print("pushes: %d (answered %d, unanswered %d) -> %s" % (n, na, n - na, OUT.relative_to(ROOT)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
