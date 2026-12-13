"""Validate the sim package (crsim arena + sim.lookahead) against the archived matches. Reads saved data only; never touches the game.

    python tools/sim_validate.py [--limit 0] [--step 3] [--rows 1500] [--md notes/sim_report_numbers.md]
    python tools/sim_validate.py --params calibrated --split test --clean --opp answer   # the calibrated model, held-out matches
    (tools/sim_calibrate.py fits the parameters and prints the before / after table on held-out matches)

Sections (all printed as markdown):
 A. Tower damage per lane, horizons 5 s and 10 s: sim vs naive baseline 'same loss rate as the last 5 s' (and 'zero'), per side, per lane,
    per card type on the attacking side (window counted under every typed attacker card within 10 tiles of a target tower).
 B. Survival: every single-body typed unit on the board at t0, alive after H in the sim vs its track still logged at t0+H (+-0.6 s).
 C. Win-condition travel time: Hog Rider / Giant / Ram ... fresh deploys (age < 1.5 s), time until the ground point is within reach of a
    crown tower; real (track) vs sim (same unit alone on the board, same criterion). Baseline: the card's median real time (leave-one-out).
 D. Defence kill time: enemy troops on our half at t0; time until all of them are gone, real (last logged sighting) vs sim, within 10 s.
 E. Speed: ms per 10 s rollout and x real time.
 F. Look-ahead vs reality on our logged plays (state/brain/rows.jsonl.gz, kinds 0 our play / 2 explore): sim net tower damage of the
    actual play vs the logged 12 s net damage; pairwise on similar boards: does the sim prefer the play that really did better?
Window replay (A, B, D) injects tracks that appear later in the units log at their first logged position (as tools/validate_arena.py);
spells are not injected (their landing point is not logged): windows with one of our spells are excluded.
"""
from __future__ import annotations

import argparse
import bisect
import gzip
import json
import math
import statistics
import sys
import time
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.append(str(ROOT / "tools"))  # after ROOT: tools/sim.py must not shadow the sim package

import sim  # noqa: E402
from sim import archive as SA  # noqa: E402
from sim import model as SM  # noqa: E402
from crsim import cards as C  # noqa: E402
from crsim import fromstate as FS  # noqa: E402
from crsim.arena import Arena, TOWER_POS, TOWER_HALF  # noqa: E402
import validate_arena as VA  # noqa: E402  (read-only reuse of its archive helpers)

KEYS = VA.KEYS
WINCON = {"Hog Rider", "Giant", "Battle Ram", "Ram Rider", "Royal Giant", "Golem", "Balloon", "Goblin Giant", "Elixir Golem",
          "Electro Giant", "Royal Hogs", "Wall Breakers", "Lava Hound", "Skeleton Barrel", "P.E.K.K.A", "Prince", "Mini P.E.K.K.A"}
HZ = (5.0, 10.0)
# 2026-12-06 calibration: the model used by every section (None = plain crsim), set from --params in main()
PARAMS = None
ANSWERS = None


def fmean(xs):
    return statistics.fmean(xs) if xs else float("nan")


def pearson(xs, ys):
    return VA.pearson(xs, ys)


# ---------------------------------------------------------------------------------------------------------------------------------------
def state_at(rows, urows, ut, rts, t0, opp_seen):
    i = bisect.bisect_right(ut, t0) - 1
    if i < 0:
        return None, None, None
    r = rows[max(0, bisect.bisect_right(rts, t0) - 1)]
    urow = urows[i]
    st = {"t": t0, "elixir": r.get("elixir") or 5, "towers": r.get("towers"), "towers_abs": r.get("towers_abs"),
          "towers_src": r.get("towers_src"), "towers_raw": r.get("towers_raw"), "towers_max": r.get("towers_max"),
          "opponent": {"seen": sorted(opp_seen)},
          "enemy_units": [u for u in urow["units"] if u.get("team") == "enemy"],
          "friendly_units": [u for u in urow["units"] if u.get("team") == "friendly"]}
    return st, r, i


def replay(st, urows, i, horizon, dt, opp_seen, tmax=None):
    """Arena from st, stepped `horizon` s with later tracks injected. Returns (arena, start tower hps, death time per tagged track)."""
    a = SM.build_arena(st, PARAMS, tmax)
    h0 = a.tower_hps()
    tagged = {e.tag[1]: e for e in a.units() if isinstance(e.tag, tuple) and e.tag[0] == "seen"}
    died: dict = {}
    seen = {(u.get("team"), u.get("track_id")) for u in urows[i]["units"]}
    deck = sorted(opp_seen)
    j = i + 1
    t0 = a.t
    t_end = t0 + horizon
    while a.t < t_end - 1e-9 and not a.over:
        while j < len(urows) and urows[j]["t"] <= a.t + 1e-9:
            for u in urows[j]["units"]:
                k = (u.get("team"), u.get("track_id"))
                if k in seen or u.get("stale") or not isinstance(u.get("x"), (int, float)):
                    continue
                seen.add(k)
                team = 1 if u.get("team") == "enemy" else 0
                name, _ = FS.resolve_type(u, deck if team == 1 else list(C.our_levels()), 4)
                x, y = FS.ground_tile(u)
                if name and any(e.card == name and e.team == team and math.hypot(e.x - x, e.y - y) < 2.0 for e in a.units(team)):
                    continue
                if name:
                    cs = C.card_spec(name, a.level_of(team, name))
                    if cs is None or cs.kind == "spell":
                        continue
                    for spec, n in cs.units:
                        a.add_unit(team, spec, x, y, n, deploy=max(0.0, spec.deploy_s - float(u.get("age_s") or 0.0)))
                else:
                    a.add_unit(team, C.generic_unit(u.get("coarse") if isinstance(u.get("coarse"), dict) else None), x, y, 1, deploy=0.0)
            j += 1
        a.step(dt)
        for tid, e in tagged.items():
            if tid not in died and not e.hps:
                died[tid] = a.t - t0
    return a, h0, died


def last_seen(urows, ut, i0, tid, team, t_end):
    """Last time (relative to urows[i0].t) a track is logged non-stale up to t_end."""
    t0 = urows[i0]["t"]
    last = 0.0
    j = i0
    while j < len(urows) and urows[j]["t"] <= t_end + 0.6:
        for u in urows[j]["units"]:
            if u.get("track_id") == tid and u.get("team") == team and not u.get("stale"):
                last = urows[j]["t"] - t0
        j += 1
    return last


def attackers_near(units, team_units, side):
    out = set()
    for u in units:
        if u.get("team") != team_units or not FS._valid(u) or not u.get("type"):
            continue
        try:
            x, y = FS.ground_tile(u)
        except Exception:       # noqa: BLE001
            continue
        if any(math.hypot(x - tx, y - ty) <= 10.0 for tx, ty in TOWER_POS[side].values()):
            out.add(u["type"])
    return out


# ---------------------------------------------------------------------------------------------------------------------------------------
def section_windows(args, recs_out, surv_out, kill_out):
    nm = 0
    for name, rows, urows, events in VA.matches(ROOT / "state"):
        if args.split != "all" and SA.split_of(name) != args.split:
            continue
        nm += 1
        if args.limit and nm > args.limit:
            break
        urows = [u for u in urows if "t" in u and "units" in u]
        ut = [u["t"] for u in urows]
        rts = [x["t"] for x in rows]
        tmax = SA.match_tower_max(rows)
        series ={(team, k): VA.clean_series(rows, KEYS[team][VA.TK[k]]) for team in (0, 1) for k in ("left", "right", "king")}
        spells_t = [e["t"] for e in events if e.get("type") == "card_played" and e.get("card") in VA.SPELLS]
        opp_seen = set()
        tmax = rows[-1]["t"]
        t0 = 6.0
        print(f"[{nm}] {name} windows {len(recs_out)}", file=sys.stderr, flush=True)
        while t0 + max(HZ) <= tmax:
            st, r, i = state_at(rows, urows, ut, rts, t0, opp_seen)
            if st is None:
                t0 += args.step
                continue
            for u in urows[i]["units"]:
                if u.get("team") == "enemy" and u.get("type"):
                    opp_seen.add(u["type"])
            if not r.get("towers_abs") or any(t0 - 1.0 <= t <= t0 + max(HZ) for t in spells_t):
                t0 += args.step
                continue
            us = urows[i]["units"]
            trig = {0: VA.near_tower(us, "enemy", TOWER_POS[0], None), 1: VA.near_tower(us, "friendly", TOWER_POS[1], None)}
            if not (trig[0] or trig[1]):
                t0 += args.step
                continue
            att = {0: attackers_near(us, "enemy", 0), 1: attackers_near(us, "friendly", 1)}
            for H in HZ:
                a, h0, died = replay(st, urows, i, H, args.dt, opp_seen, tmax)
                h1 = a.tower_hps()
                for team in (0, 1):
                    if not trig[team]:
                        continue
                    for k in ("left", "right", "king"):
                        if h0[(team, k)] <= 0:
                            continue
                        pred = max(0.0, h0[(team, k)] - h1[(team, k)])
                        real = VA.loss_between(series[(team, k)], t0, t0 + H)
                        if args.clean:
                            # misread rows (a tower series that rises; a king 'losing' > 60 % of its max): see sim/archive.py
                            if not SA.series_ok(series[(team, k)], t0 - 5.0, t0 + H):
                                continue
                            if k == "king" and tmax["king"].get(team) and real > SA.KING_MAX_FRAC * tmax["king"][team]:
                                continue
                        prev = VA.loss_between(series[(team, k)], t0 - 5.0, t0) * H / 5.0
                        recs_out.append({"m": name, "t0": t0, "H": H, "team": team, "lane": k, "pred": pred, "real": real,
                                         "base": min(prev, h0[(team, k)]), "att": sorted(att[team])})
                if H == HZ[0] or H == HZ[1]:
                    # survival of single-body typed units present at t0
                    for e in [x for x in SM.build_arena(st, PARAMS, tmax).units() if isinstance(x.tag, tuple) and x.tag[0] == "seen"]:
                        if e.n != 1 or not e.card or e.is_building:
                            continue
                        tid = e.tag[1]
                        team = "enemy" if e.team == 1 else "friendly"
                        ls = last_seen(urows, ut, i, tid, team, t0 + H)
                        surv_out.append({"H": H, "card": e.card, "team": e.team, "sim_alive": tid not in died,
                                         "real_alive": ls >= H - 0.6})
                if H == 10.0:
                    # defence: enemy troops on our half at t0
                    ids = []
                    for u in us:
                        if u.get("team") == "enemy" and FS._valid(u):
                            try:
                                x, y = FS.ground_tile(u)
                            except Exception:   # noqa: BLE001
                                continue
                            if y >= 16.5:
                                ids.append(u.get("track_id"))
                    tags = {e.tag[1] for e in SM.build_arena(st, PARAMS, tmax).units(1) if isinstance(e.tag, tuple)}
                    ids = [x for x in ids if x in tags]
                    if ids:
                        real_t = max(last_seen(urows, ut, i, tid, "enemy", t0 + H) for tid in ids)
                        sim_t = max(died.get(tid, 99.0) for tid in ids)
                        kill_out.append({"real": real_t if real_t < H - 0.6 else None, "sim": sim_t if sim_t <= H else None,
                                         "n": len(ids), "m": name, "t0": t0})
            t0 += args.step
    return nm


def section_travel(args):
    out = []
    for name, rows, urows, events in VA.matches(ROOT / "state"):
        if args.split != "all" and SA.split_of(name) != args.split:
            continue
        urows = [u for u in urows if "t" in u and "units" in u]
        rts = [x["t"] for x in rows]
        tmax = SA.match_tower_max(rows)
        tracks: dict = {}
        for ur in urows:
            for u in ur["units"]:
                if u.get("type") in WINCON and FS._valid(u):
                    tracks.setdefault((u.get("team"), u.get("track_id")), []).append((ur["t"], u))
        for (team_s, tid), obs in tracks.items():
            t_first, u0 = obs[0]
            if float(u0.get("age_s") or 0.0) > 1.5 or len(obs) < 3:
                continue
            team = 1 if team_s == "enemy" else 0
            card = u0["type"]
            cs = C.card_spec(card, 4)
            if cs is None or not cs.units:
                continue
            spec = cs.units[0][0]
            x0, y0 = FS.ground_tile(u0)
            if (team == 0 and y0 < 16.5) or (team == 1 and y0 > 14.5):
                continue
            foe = 1 - team
            reach = {k: TOWER_HALF[k] + spec.rng + spec.radius + 0.6 for k in TOWER_POS[foe]}

            def at_tower(x, y):
                return any(math.hypot(x - tx, y - ty) <= reach[k] for k, (tx, ty) in TOWER_POS[foe].items())
            real = None
            for t, u in obs:
                x, y = FS.ground_tile(u)
                if at_tower(x, y):
                    real = t - t_first
                    break
            if real is None:
                continue
            r = rows[max(0, bisect.bisect_right(rts, t_first) - 1)]
            st = {"t": t_first, "towers": r.get("towers"), "towers_abs": r.get("towers_abs"), "towers_src": r.get("towers_src"),
                  "towers_raw": r.get("towers_raw"), "towers_max": r.get("towers_max")}
            a = SM.build_arena(st, PARAMS, tmax)
            e = a.add_unit(team, spec, x0, y0, cs.units[0][1], deploy=max(0.0, spec.deploy_s - float(u0.get("age_s") or 0.0)))
            # 2026-12-06 measurement fix: travel is a MOVEMENT measure, so the walker is invulnerable here. Before, a unit the tower killed
            # on its last tile never counted as 'reached' (Battle Ram: 501 hp at the assumed level 4 dies ~0.1 tile short; 2 of 74 reached).
            e.hps = [1e9] * len(e.hps)
            e.body_hp = 1e9
            simt = None
            while a.t - t_first < 30.0:
                # check BEFORE the step as well: a kamikaze (Battle Ram) is spent on the step it arrives
                if at_tower(e.x, e.y) or (e.attacking and e.target is not None and e.target.kind == "tower"):
                    simt = a.t - t_first
                    break
                a.step(0.1)
                if at_tower(e.x, e.y) or (e.attacking and e.target is not None and e.target.kind == "tower"):
                    simt = a.t - t_first
                    break
                if not e.hps:
                    break
            out.append({"card": card, "real": real, "sim": simt, "m": name})
    return out


def section_speed():
    a = Arena(t=60.0)
    for card, x, y in (("Hog Rider", 14, 19), ("Musketeer", 13, 24), ("Skeleton Army", 4, 22), ("Valkyrie", 3, 20)):
        a.deploy_card(0, card, x, y, pay=False)
    for card, x, y in (("Giant", 14, 12), ("Minions", 13, 13), ("Knight", 3, 12), ("Archers", 4, 9), ("Fireball", 13, 24)):
        a.deploy_card(1, card, x, y, pay=False)
    res = {}
    for dt in (0.1, 0.2):
        n = 40
        t0 = time.perf_counter()
        for _ in range(n):
            a.clone().run(10.0, dt)
        ms = (time.perf_counter() - t0) * 1000.0 / n
        res[dt] = ms
    return res


# ---------------------------------------------------------------------------------------------------------------------------------------
def load_rows(limit, path=None, split="all"):
    out = []
    try:
        with gzip.open(path or (ROOT / "state" / "brain" / "rows.jsonl.gz"), "rt", encoding="utf-8") as f:
            for line in f:
                try:
                    r = json.loads(line)
                except ValueError:
                    continue
                if r.get("kind") in (0, 2) and r.get("play") and r.get("frame") and r.get("lab"):
                    if split != "all" and SA.split_of(r.get("name") or "") != split:
                        continue
                    out.append(r)
    except (OSError, EOFError):
        pass                    # the file may be mid-rewrite by tools/brain_data.py: use what decodes
    explore = [r for r in out if r["kind"] == 2]
    rest = [r for r in out if r["kind"] == 0]
    if limit and len(rest) > limit:
        stride = len(rest) / limit
        rest = [rest[int(k * stride)] for k in range(limit)]
    return rest + explore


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


def section_lookahead(args):
    rows = load_rows(args.rows, args.rows_file, args.split)
    recs = []
    t_all = time.perf_counter()
    nopt = 0
    ans = ANSWERS if args.opp == "answer" else None
    for r in rows:
        fr = r["frame"]
        try:
            base = sim.arena_from(fr, params=PARAMS)
        except Exception:       # noqa: BLE001
            continue
        import brain_options as BO
        try:
            opts = BO.options_frame(fr, None)
        except Exception:       # noqa: BLE001
            opts = [None]
        play = dict(r["play"])
        play.setdefault("cost", None)
        res = sim.lookahead(fr, None, [None, play] + opts[1:], horizon=12.0, dt=args.dt_la, arena=base, answers=ans)
        nopt += len(res)
        act, hold = res[1], res[0]
        scores = [o["score"] for o in res[2:]] or [act["score"]]
        rank = sum(1 for s in scores if s > act["score"]) / max(1, len(scores))
        best = max(res[2:], key=lambda o: o["score"])["option"] if len(res) > 2 else None
        recs.append({"kind": r["kind"], "explore": r.get("explore"), "card": play.get("card"), "m": r.get("name"), "t": r.get("t"),
                     "real": real_net(r["lab"]), "sim_act": act["net_tower"], "sim_hold": hold["net_tower"], "score_act": act["score"],
                     "score_hold": hold["score"], "rank_pct": rank, "best": (best or {}).get("card") if best else "hold",
                     "best_spot": (best or {}).get("spot") if best else None, "sig": signature(fr), "fr": fr, "play": play,
                     "ms_per_opt": None})
    el = time.perf_counter() - t_all
    # pairwise on similar boards
    by = defaultdict(list)
    for x in recs:
        if x["kind"] == 0:
            by[x["sig"]].append(x)
    pairs = []
    for sig, xs in by.items():
        xs = xs[: args.pair_cap]
        for p in range(len(xs)):
            for q in range(p + 1, len(xs)):
                A, B = xs[p], xs[q]
                if A["card"] == B["card"] and abs(A["play"]["x"] - B["play"]["x"]) < 60:
                    continue
                if abs(A["real"] - B["real"]) < args.pair_min:
                    continue
                pairs.append((A, B))
    if len(pairs) > args.pair_max:
        stride = len(pairs) / args.pair_max
        pairs = [pairs[int(k * stride)] for k in range(args.pair_max)]
    agree = n_pairs = agree_s = 0
    for A, B in pairs:
        d = 0.0
        ds = 0.0
        for board in (A["fr"], B["fr"]):
            a = sim.arena_from(board, params=PARAMS)
            deck = sim.core.enemy_deck(board)

            def opp(pl):
                return ans.answer(pl, deck, a.elixir[1], sim.play_tile(pl)) if ans is not None else None
            oa = sim.rollout(a, 12.0, args.dt_la, A["play"], opp=opp(A["play"]))
            ob = sim.rollout(a, 12.0, args.dt_la, B["play"], opp=opp(B["play"]))
            d += oa["net_tower"] - ob["net_tower"]
            ds += oa["score"] - ob["score"]
        if abs(d) < 1.0 and abs(ds) < 1.0:
            continue
        n_pairs += 1
        real_d = A["real"] - B["real"]
        agree += (d > 0) == (real_d > 0) if abs(d) >= 1.0 else 0.5
        agree_s += (ds > 0) == (real_d > 0)
    return recs, el, nopt, (n_pairs, agree, agree_s, len(pairs))


# ---------------------------------------------------------------------------------------------------------------------------------------
def mae(xs, key):
    return fmean([abs(x[key] - x["real"]) for x in xs])


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--step", type=float, default=3.0)
    ap.add_argument("--dt", type=float, default=0.1)
    ap.add_argument("--dt-la", type=float, default=0.2)
    ap.add_argument("--rows", type=int, default=1500)
    ap.add_argument("--rows-file", type=Path, default=None, help="a snapshot of state/brain/rows.jsonl.gz (default: the live file)")
    ap.add_argument("--pair-cap", type=int, default=60)
    ap.add_argument("--pair-min", type=float, default=200.0)
    ap.add_argument("--pair-max", type=int, default=1500)
    ap.add_argument("--skip", default="", help="comma list of sections to skip: A,C,F")
    ap.add_argument("--md", type=Path, default=None)
    ap.add_argument("--dump", type=Path, default=None)
    ap.add_argument("--params", default="", help="'calibrated' (sim/calibrated.json) or a Params json path; default the plain crsim model")
    ap.add_argument("--split", default="all", choices=("all", "fit", "test"), help="held-out split of sim/archive.split_of")
    ap.add_argument("--clean", action="store_true", help="drop misread tower rows (rising series, king losing > 60 %% of its max)")
    ap.add_argument("--opp", default="idle", choices=("idle", "answer"), help="enemy during the look-ahead: idle or sim/answers.json")
    a = ap.parse_args()
    global PARAMS, ANSWERS
    if a.params:
        PARAMS = SM.load_default() if a.params == "calibrated" else SM.Params.load(Path(a.params))
    if a.opp == "answer":
        from sim import policy as SP
        ANSWERS = SP.AnswerModel.load()
    skip = set(a.skip.upper().split(",")) if a.skip else set()
    L = [f"# sim validation ({time.strftime('%Y-%m-%d %H:%M')})", ""]
    dump = {}
    t_start = time.time()

    sp = section_speed()
    L += ["## E. Speed (10 s rollout, 4 v 5 cards, one core, pure Python)", "",
          "| dt | ms per 10 s rollout | x real time |", "|---|---|---|"]
    for dt, ms in sp.items():
        L.append(f"| {dt} | {ms:.1f} | {10000.0 / ms:.0f}x |")
    dump["speed"] = sp

    if "A" not in skip:
        recs, surv, kills = [], [], []
        nm = section_windows(a, recs, surv, kills)
        dump.update(windows=recs, surv=surv, kills=kills)
        L += ["", f"## A. Tower hp lost per lane ({nm} matches, windows every {a.step} s with a push near a tower, no spell of ours)", "",
              "| H | side | lane | n | sim MAE | baseline 'last 5 s' MAE | zero MAE | sim bias | r sim | r base | mean real |",
              "|---|---|---|---|---|---|---|---|---|---|---|"]
        for H in HZ:
            for team, side in ((0, "ours"), (1, "enemy")):
                for lane in ("left", "right", "king", "all"):
                    xs = [x for x in recs if x["H"] == H and x["team"] == team and (lane == "all" or x["lane"] == lane)]
                    if not xs:
                        continue
                    L.append(f"| {H:.0f} | {side} | {lane} | {len(xs)} | {mae(xs, 'pred'):.0f} | {mae(xs, 'base'):.0f} | "
                             f"{fmean([x['real'] for x in xs]):.0f} | {fmean([x['pred'] - x['real'] for x in xs]):+.0f} | "
                             f"{pearson([x['pred'] for x in xs], [x['real'] for x in xs]):.2f} | "
                             f"{pearson([x['base'] for x in xs], [x['real'] for x in xs]):.2f} | {fmean([x['real'] for x in xs]):.0f} |")
        L += ["", "Per attacking card type (H 10 s, princess lanes of the attacked side, windows where the card was within 10 tiles):", "",
              "| card | n | sim MAE | base MAE | sim bias | mean real | mean sim |", "|---|---|---|---|---|---|---|"]
        byc = defaultdict(list)
        for x in recs:
            if x["H"] == 10.0 and x["lane"] != "king":
                for c in x["att"]:
                    byc[c].append(x)
        rows_c = sorted(byc.items(), key=lambda kv: -len(kv[1]))
        for c, xs in rows_c:
            if len(xs) >= 20:
                L.append(f"| {c} | {len(xs)} | {mae(xs, 'pred'):.0f} | {mae(xs, 'base'):.0f} | {fmean([x['pred'] - x['real'] for x in xs]):+.0f} | "
                         f"{fmean([x['real'] for x in xs]):.0f} | {fmean([x['pred'] for x in xs]):.0f} |")
        big = sorted([x for x in recs if x["H"] == 10.0], key=lambda x: -abs(x["pred"] - x["real"]))[:10]
        L += ["", "Worst 10 s lane errors:", "", "| match | t0 | side | lane | sim | real | attackers |", "|---|---|---|---|---|---|---|"]
        for x in big:
            L.append(f"| {x['m']} | {x['t0']:.0f} | {'ours' if x['team'] == 0 else 'enemy'} | {x['lane']} | {x['pred']:.0f} | {x['real']:.0f} | "
                     f"{', '.join(x['att']) or '(untyped)'} |")
        # survival
        L += ["", "## B. Survival of single-body typed units present at t0", "",
              "| H | n | sim accuracy | baseline 'all survive' | baseline 'all die' | real survival rate | sim survival rate |",
              "|---|---|---|---|---|---|---|"]
        for H in HZ:
            xs = [x for x in surv if x["H"] == H]
            if xs:
                acc = fmean([float(x["sim_alive"] == x["real_alive"]) for x in xs])
                ra = fmean([float(x["real_alive"]) for x in xs])
                L.append(f"| {H:.0f} | {len(xs)} | {acc:.2f} | {ra:.2f} | {1 - ra:.2f} | {ra:.2f} | {fmean([float(x['sim_alive']) for x in xs]):.2f} |")
        L += ["", "Per card (H 10 s, n >= 25):", "", "| card | n | sim acc | majority baseline | real alive | sim alive |", "|---|---|---|---|---|---|"]
        bys = defaultdict(list)
        for x in surv:
            if x["H"] == 10.0:
                bys[x["card"]].append(x)
        for c, xs in sorted(bys.items(), key=lambda kv: -len(kv[1])):
            if len(xs) >= 25:
                ra = fmean([float(x["real_alive"]) for x in xs])
                L.append(f"| {c} | {len(xs)} | {fmean([float(x['sim_alive'] == x['real_alive']) for x in xs]):.2f} | {max(ra, 1 - ra):.2f} | "
                         f"{ra:.2f} | {fmean([float(x['sim_alive']) for x in xs]):.2f} |")
        # defence kill time
        both = [x for x in kills if x["real"] is not None and x["sim"] is not None]
        agree = fmean([float((x["real"] is None) == (x["sim"] is None)) for x in kills])
        L += ["", "## D. Defence: enemy troops on our half at t0, time until all gone (10 s window)", "",
              f"windows {len(kills)}; cleared within 10 s: real {sum(1 for x in kills if x['real'] is not None)}, "
              f"sim {sum(1 for x in kills if x['sim'] is not None)}; agreement on 'cleared within 10 s' {agree:.2f} "
              f"(majority baseline {max(fmean([float(x['real'] is None) for x in kills]), 1 - fmean([float(x['real'] is None) for x in kills])):.2f}).",
              f"Both cleared (n={len(both)}): kill-time MAE {fmean([abs(x['sim'] - x['real']) for x in both]):.2f} s, bias "
              f"{fmean([x['sim'] - x['real'] for x in both]):+.2f} s; baseline 'mean real time' MAE "
              f"{fmean([abs(fmean([y['real'] for y in both]) - x['real']) for x in both]):.2f} s."]

    if "C" not in skip:
        tr = section_travel(a)
        dump["travel"] = tr
        L += ["", "## C. Win-condition travel time, fresh deploy -> in reach of a crown tower (only tracks that really got there)", "",
              "| card | n | sim reached | sim MAE s | sim bias s | baseline (card median, LOO) MAE s | mean real s |", "|---|---|---|---|---|---|---|"]
        byt = defaultdict(list)
        for x in tr:
            byt[x["card"]].append(x)
        allx, allb = [], []
        for c, xs in sorted(byt.items(), key=lambda kv: -len(kv[1])):
            ok = [x for x in xs if x["sim"] is not None]
            if len(xs) < 3:
                continue
            base = []
            for k, x in enumerate(xs):
                others = [y["real"] for m, y in enumerate(xs) if m != k]
                base.append(abs(statistics.median(others) - x["real"]))
            allx += [abs(x["sim"] - x["real"]) for x in ok]
            allb += base
            L.append(f"| {c} | {len(xs)} | {len(ok)} | {fmean([abs(x['sim'] - x['real']) for x in ok]):.2f} | "
                     f"{fmean([x['sim'] - x['real'] for x in ok]):+.2f} | {fmean(base):.2f} | {fmean([x['real'] for x in xs]):.2f} |")
        L.append(f"| all | {len(tr)} | | {fmean(allx):.2f} | | {fmean(allb):.2f} | |")

    if "F" not in skip:
        recs, el, nopt, (n_pairs, agree, agree_s, n_cand) = section_lookahead(a)
        dump["lookahead"] = [{k: v for k, v in x.items() if k not in ("fr",)} for x in recs]
        ours = [x for x in recs if x["kind"] == 0]
        L += ["", f"## F. Look-ahead vs reality on logged plays ({len(ours)} plays + {len(recs) - len(ours)} explore, 12 s horizon, dt {a.dt_la})", "",
              f"Speed: {nopt} option rollouts in {el:.1f} s = {1000 * el / max(1, nopt):.1f} ms per option (12 s each, incl. arena build).", "",
              f"- Pearson r, sim net tower damage of the ACTUAL play vs logged 12 s net damage: {pearson([x['sim_act'] for x in ours], [x['real'] for x in ours]):.2f}",
              f"- same for the sim HOLD prediction on the same boards (board-only information): {pearson([x['sim_hold'] for x in ours], [x['real'] for x in ours]):.2f}",
              f"- r of the sim's play effect (play - hold) vs logged net: {pearson([x['sim_act'] - x['sim_hold'] for x in ours], [x['real'] for x in ours]):.2f}",
              f"- MAE sim net vs logged net: {fmean([abs(x['sim_act'] - x['real']) for x in ours]):.0f} hp (logged net mean {fmean([x['real'] for x in ours]):+.0f}, "
              f"MAE of predicting the mean {fmean([abs(x['real'] - fmean([y['real'] for y in ours])) for x in ours]):.0f})",
              f"- Pairwise on similar boards (same enemy-on-our-half count / lane / elixir bucket / towers down; different play; logged nets differ "
              f">= {a.pair_min:.0f} hp; both plays simulated on both boards): {n_pairs} pairs (of {n_cand}); sim net-damage preference agrees "
              f"with reality {agree / max(1, n_pairs):.2f}, sim score preference {agree_s / max(1, n_pairs):.2f} (coin flip 0.50).",
              f"- Where the actual play ranked in the sim's option list (share of options scored higher; 0 = sim's top): mean "
              f"{fmean([x['rank_pct'] for x in ours]):.2f}. Real net when the actual play was in the sim's top quarter: "
              f"{fmean([x['real'] for x in ours if x['rank_pct'] <= 0.25]):+.0f} (n={sum(1 for x in ours if x['rank_pct'] <= 0.25)}), "
              f"bottom quarter: {fmean([x['real'] for x in ours if x['rank_pct'] >= 0.75]):+.0f} (n={sum(1 for x in ours if x['rank_pct'] >= 0.75)})."]
        ex = [x for x in recs if x["kind"] == 2]
        if ex:
            L += ["", "Explore plays (executor tried something other than the plan):", "",
                  "| match | t | explore | card | logged net 12 s | sim net | sim rank pct | sim best |", "|---|---|---|---|---|---|---|---|"]
            for x in ex:
                L.append(f"| {x['m']} | {x['t']:.0f} | {x['explore']} | {x['card']} | {x['real']:+.0f} | {x['sim_act']:+.0f} | {x['rank_pct']:.2f} | "
                         f"{x['best']} {x['best_spot'] or ''} |")
    L += ["", f"Total run time {time.time() - t_start:.0f} s."]
    txt = "\n".join(L)
    print(txt)
    if a.md:
        a.md.write_text(txt + "\n", encoding="utf-8")
    try:
        if a.dump:
            a.dump.write_text(json.dumps(dump, default=str), encoding="utf-8")
    except OSError:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
