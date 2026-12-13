"""Archive windows for calibration / validation of the sim (saved data only; never touches the game).

extract(...) walks the archived matches once (tools/validate_arena.matches) and returns compact window records that any model can replay
(sim.model.replay_window). Records are plain dicts, so a run can pickle them and refit without re-reading 450 matches.

Held-out split: split_of(match_name) puts a match in "fit" or "test" by a stable hash (30 % test). Every calibration step fits on "fit"
matches only; the report numbers are on "test" matches.

Ground-truth cleaning (2026-12-06):
- a tower series that goes UP by more than TOWER_UP_TOL hp inside [t0 - 1, t0 + H + 1] is a misread (towers never heal): the lane row
  is dropped. This is what removes the 7,500-9,750 hp 'king losses' of misread end-of-match king values;
- a king row whose 10 s loss exceeds KING_MAX_FRAC of the king's max is dropped as well.
- tower max hp per match: the largest princess reading in the first 20 s (towers_max when logged), snapped to the level table
  (sim.model.snap_princess); king max = the largest king reading seen, else the princess level's king value.
"""
from __future__ import annotations

import bisect
import hashlib
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT / "tools") not in sys.path:
    sys.path.append(str(ROOT / "tools"))

from crsim import fromstate as FS  # noqa: E402
from crsim.arena import TOWER_POS  # noqa: E402

TOWER_UP_TOL = 60.0
KING_MAX_FRAC = 0.6
TEST_SHARE = 0.30
HZ = (5.0, 10.0)


def split_of(name: str) -> str:
    h = int(hashlib.sha1(name.encode("utf-8")).hexdigest()[:8], 16)
    return "test" if (h % 1000) / 1000.0 < TEST_SHARE else "fit"


def _va():
    import validate_arena as VA     # read-only reuse of its archive helpers
    return VA


def series_ok(series: list, t0: float, t1: float) -> bool:
    """False when the cleaned tower series rises (a misread) inside [t0 - 1, t1 + 1]."""
    lo = None
    for t, v in series:
        if t < t0 - 1.0:
            continue
        if t > t1 + 1.0:
            break
        if lo is not None and v > lo + TOWER_UP_TOL:
            return False
        lo = v if lo is None else min(lo, v)
    return True


def match_tower_max(rows: list) -> dict:
    """{'princess': {team: hp}, 'king': {team: hp or None}} from the logged readings of one match."""
    from . import model as M
    out = {"princess": {}, "king": {}}
    for team, side in ((0, "your"), (1, "enemy")):
        best = 0.0
        for r in rows:
            if r.get("t", 0) > 20.0:
                break
            mx = (r.get("towers_max") or {}).get(f"{side}_princess")
            if isinstance(mx, (int, float)):
                best = max(best, float(mx))
            for k in ("left", "right"):
                v = (r.get("towers_abs") or {}).get(f"{side}_{k}")
                if isinstance(v, (int, float)) and v < 5000:
                    best = max(best, float(v))
        out["princess"][team] = M.snap_princess(best) if best > 0 else None
        kings = sorted(float(v) for r in rows for v in [(r.get("towers_abs") or {}).get(f"{side}_king")] if isinstance(v, (int, float)) and v > 0)
        kmax = None
        if kings:
            # the 90th percentile, not the max: single misread digits inflate the max
            kmax = kings[int(0.9 * (len(kings) - 1))]
        exp = M.king_for_princess(out["princess"][team]) if out["princess"][team] else None
        if kmax is not None and exp is not None and not (0.8 * exp <= kmax <= 1.15 * exp):
            kmax = exp
        out["king"][team] = kmax or exp
    return out


def extract(limit: int = 0, step: float = 3.0, only: str = "", progress: bool = True) -> list:
    """Window records of every archived match (see the module doc). only = 'fit' | 'test' | '' (both)."""
    VA = _va()
    KEYS = VA.KEYS
    out = []
    nm = 0
    for name, rows, urows, events in VA.matches(ROOT / "state"):
        sp = split_of(name)
        if only and sp != only:
            continue
        nm += 1
        if limit and nm > limit:
            break
        urows = [u for u in urows if "t" in u and "units" in u]
        if not urows:
            continue
        ut = [u["t"] for u in urows]
        rts = [x["t"] for x in rows]
        tmax_info = match_tower_max(rows)
        series = {(team, k): VA.clean_series(rows, KEYS[team][VA.TK[k]]) for team in (0, 1) for k in ("left", "right", "king")}
        spells_t = [e["t"] for e in events if e.get("type") == "card_played" and e.get("card") in VA.SPELLS]
        opp_seen = set()
        t_end_match = rows[-1]["t"]
        t0 = 6.0
        if progress:
            print(f"[{nm}] {name} ({sp}) windows {len(out)}", file=sys.stderr, flush=True)
        while t0 + max(HZ) <= t_end_match:
            i = bisect.bisect_right(ut, t0) - 1
            if i < 0:
                t0 += step
                continue
            r = rows[max(0, bisect.bisect_right(rts, t0) - 1)]
            for u in urows[i]["units"]:
                if u.get("team") == "enemy" and u.get("type"):
                    opp_seen.add(u["type"])
            if not r.get("towers_abs") or any(t0 - 1.0 <= t <= t0 + max(HZ) for t in spells_t):
                t0 += step
                continue
            us = urows[i]["units"]
            trig = {0: VA.near_tower(us, "enemy", TOWER_POS[0], None), 1: VA.near_tower(us, "friendly", TOWER_POS[1], None)}
            if not (trig[0] or trig[1]):
                t0 += step
                continue
            st = {"t": t0, "elixir": r.get("elixir") or 5, "towers": r.get("towers"), "towers_abs": r.get("towers_abs"),
                  "towers_src": r.get("towers_src"), "towers_raw": r.get("towers_raw"), "towers_max": r.get("towers_max"),
                  "opponent": {"seen": sorted(opp_seen)},
                  "enemy_units": [u for u in us if u.get("team") == "enemy"],
                  "friendly_units": [u for u in us if u.get("team") == "friendly"]}
            # later tracks to inject (first logged position), within the longest horizon
            seen = {(u.get("team"), u.get("track_id")) for u in us}
            inject = []
            j = i + 1
            while j < len(urows) and urows[j]["t"] <= t0 + max(HZ) + 1e-9:
                for u in urows[j]["units"]:
                    k = (u.get("team"), u.get("track_id"))
                    if k in seen or u.get("stale") or not isinstance(u.get("x"), (int, float)):
                        continue
                    seen.add(k)
                    inject.append((urows[j]["t"] - t0, u))
                j += 1
            lanes = []
            for H in HZ:
                for team in (0, 1):
                    if not trig[team]:
                        continue
                    for k in ("left", "right", "king"):
                        s = series[(team, k)]
                        real = VA.loss_between(s, t0, t0 + H)
                        prev = VA.loss_between(s, t0 - 5.0, t0) * H / 5.0
                        ok = series_ok(s, t0 - 5.0, t0 + H)
                        if k == "king" and tmax_info["king"].get(team) and real > KING_MAX_FRAC * tmax_info["king"][team]:
                            ok = False
                        lanes.append({"H": H, "team": team, "lane": k, "real": real, "prev": prev, "ok": ok})
            # survival: real last-seen time of every track present at t0
            last = {}
            j = i
            while j < len(urows) and urows[j]["t"] <= t0 + max(HZ) + 0.6:
                for u in urows[j]["units"]:
                    if not u.get("stale"):
                        last[(u.get("team"), u.get("track_id"))] = urows[j]["t"] - t0
                j += 1
            half = []
            for u in us:
                if u.get("team") == "enemy" and FS._valid(u):
                    try:
                        x, y = FS.ground_tile(u)
                    except Exception:   # noqa: BLE001
                        continue
                    if y >= 16.5:
                        half.append(u.get("track_id"))
            att = {0: sorted(_attackers(us, "enemy", 0)), 1: sorted(_attackers(us, "friendly", 1))}
            out.append({"m": name, "split": sp, "t0": t0, "st": st, "inject": inject, "lanes": lanes, "last": last,
                        "half": half, "att": att, "tmax": tmax_info})
            t0 += step
    return out


def _attackers(units, team_units, side):
    s = set()
    for u in units:
        if u.get("team") != team_units or not FS._valid(u) or not u.get("type"):
            continue
        try:
            x, y = FS.ground_tile(u)
        except Exception:       # noqa: BLE001
            continue
        if any(math.hypot(x - tx, y - ty) <= 10.0 for tx, ty in TOWER_POS[side].values()):
            s.add(u["type"])
    return s


def tracks(limit: int = 0, only: str = ""):
    """Per match: {(team, track_id): [(t, unit dict)]} of every typed valid track, plus the match name and split (for speed fits,
    travel times and the opponent answer model)."""
    VA = _va()
    nm = 0
    for name, rows, urows, events in VA.matches(ROOT / "state"):
        sp = split_of(name)
        if only and sp != only:
            continue
        nm += 1
        if limit and nm > limit:
            break
        tr: dict = {}
        for ur in urows:
            if "t" not in ur or "units" not in ur:
                continue
            for u in ur["units"]:
                if FS._valid(u):
                    tr.setdefault((u.get("team"), u.get("track_id")), []).append((ur["t"], u))
        yield name, sp, rows, tr, events
