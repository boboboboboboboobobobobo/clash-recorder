"""Training rows for the play scorer from the archived matches and the executor log.

    python tools/brain_data.py            # writes state/brain/rows.jsonl.gz (frames + plays + labels) and state/brain/train.npz

One row per logged play (state just before it + the play) and one per quiet moment (a hold). Every row keeps its frame, so a new feature
version or a new label can be tried without re-reading the archives (tools/brain_experiments.py does that). Labels, all from the archived
timeline / events (recorder clock):
  * dmg[h][tower]: tower damage in the next h seconds (h = 3, 6, 9, 12, 15, 20, 25, 30), hit points, from a 5-frame median so one misread
    frame does not count; "rev" marks towers whose low reading came back up later (a misread, not damage)
  * elixir: our elixir now / in 6, 12, 25 s; the opponent estimate now / then; elixir each side spent in those windows (opponent: the
    recorder's enemy_deploy assumed_cost; ours: the logged card costs)
  * win: the match result (1 / 0, None when unknown)
Row kinds: 0 our play, 1 a quiet moment (hold), 2 our explore play, 3 an OPPONENT play mirrored into our seat (brain_feats.mirror_frame:
board flipped about the river, teams / towers / elixir swapped, hand unknown; its labels swapped the same way, so "dealt" is what the
opponent dealt; win is the opponent's result; "named" says whether the card is known, from the event's card or its only unit type).
Opponent rows come from every archived match with a timeline, also those with no executor log of ours (no holds there).
Reads only; nothing here touches the game.
"""
from __future__ import annotations

import bisect
import gzip
import json
import math
import os
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import advise  # noqa: E402
import brain_feats as bf  # noqa: E402

HORIZON_S = float(os.environ.get("BRAIN_H", "12"))
HORIZONS = (3, 6, 9, 12, 15, 20, 25, 30)
EL_HORIZONS = (6, 12, 25)
HOLD_EVERY_S = 5.0
HOLD_CLEAR_S = 2.5            # a hold sample has no play of ours this close
DMG_CAP = 1500.0
REVERT_HP = 150.0             # a "damage" that the reading later gains back by this much was a misread
OUT = ROOT / "state" / "brain" / os.environ.get("BRAIN_SET", "train.npz")
ROWS = ROOT / "state" / "brain" / os.environ.get("BRAIN_ROWS", "rows.jsonl.gz")
TOWERS = ("your_left", "your_right", "enemy_left", "enemy_right")
CAP = 10.0


def read_jsonl(p: Path) -> list:
    rows = []
    try:
        with open(p, encoding="utf-8", errors="ignore") as f:
            for line in f:
                try:
                    rows.append(json.loads(line))
                except ValueError:
                    pass
    except OSError:
        pass
    return rows


def load_batches() -> tuple:
    """Every real play of the executor log: (sorted walls, plays)."""
    plays = []
    for name in ("exec_log.jsonl.old", "exec_log.jsonl"):
        for e in read_jsonl(ROOT / "state" / name):
            if e.get("event") == "batch" and e.get("result") == "played" and not e.get("dry_run") and isinstance(e.get("wall"), (int, float)):
                for p in e.get("plays") or []:
                    if isinstance(p.get("from"), list) and isinstance(p.get("to"), list):
                        plays.append((float(e["wall"]), p))
    plays.sort(key=lambda r: r[0])
    return [w for w, _ in plays], [p for _, p in plays]


def window_fit(plays: list) -> tuple | None:
    """(left, top, scale) of the game window from the hand-slot start points of the drags (slot centres are known in reference px)."""
    xs = [(advise.SLOT_CENTERS_X[p["slot"]], p["from"][0], p["from"][1]) for p in plays
          if isinstance(p.get("slot"), int) and 0 <= p["slot"] < len(advise.SLOT_CENTERS_X)]
    if len({r[0] for r in xs}) < 2:
        return None
    a = np.array([[r[0], 1.0] for r in xs])
    s, left = np.linalg.lstsq(a, np.array([r[1] for r in xs]), rcond=None)[0]
    if not 0.5 <= s <= 4.0:
        return None
    top = float(np.median([r[2] for r in xs])) - s * advise.SLOT_Y
    return float(left), float(top), float(s)


def smooth_min(series: list, i0: int, i1: int) -> float | None:
    """Lowest 5-frame median inside [i0, i1): one misread frame does not count as damage."""
    vals = [v for v in series[i0:i1] if v is not None]
    if len(vals) < 3:
        return min(vals) if vals else None
    return min(float(np.median(vals[k:k + 5])) for k in range(0, max(1, len(vals) - 4)))


class Smooth:
    """smooth_min over one tower series, fast: the 5-frame medians are computed once per match (a missing reading is skipped)."""

    def __init__(self, series: list):
        self.v = np.array([np.nan if x is None else float(x) for x in series], dtype=float)
        pad = np.concatenate([self.v, np.full(4, np.nan)])
        import warnings
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)
            self.m5 = np.nanmedian(np.lib.stride_tricks.sliding_window_view(pad, 5), axis=1)

    def min(self, i0: int, i1: int) -> float | None:
        if i1 - i0 < 3:
            seg = self.v[i0:i1]
        else:
            seg = self.m5[i0:max(i0 + 1, i1 - 4)]
        seg = seg[~np.isnan(seg)]
        return float(seg.min()) if seg.size else None


def phase_regen(kb: dict) -> list:
    ph = ((kb.get("elixir") or {}).get("phases")) or [{"from_s": 0, "s_per_elixir": 2.8}]
    return sorted((float(p["from_s"]), float(p["s_per_elixir"])) for p in ph)


def regen(g0: float, g1: float, phases: list) -> float:
    """Elixir gained between game times g0 and g1 under the phase table."""
    if g1 <= g0:
        return 0.0
    out = 0.0
    for i, (a, spe) in enumerate(phases):
        b = phases[i + 1][0] if i + 1 < len(phases) else 1e9
        lo, hi = max(g0, a), min(g1, b)
        if hi > lo:
            out += (hi - lo) / spe
    return out


def hand_at(ev: list, kb: dict) -> callable:
    """hand(t) -> [{"card", "cost", "slot"}] from the recorder's card_drawn / card_played events. The drawn card's own hash is often unnamed
    and the perceptual hash drifts a little, so a slot's card is named by the NEXT card_played event of that slot; a slot played and not yet
    refilled is empty. Cards never played before the match ended stay unknown (left out)."""
    seq = sorted(((float(e["t"]), e["type"], e["slot"], e.get("card")) for e in ev
                  if e.get("type") in ("card_drawn", "card_played") and isinstance(e.get("t"), (int, float)) and isinstance(e.get("slot"), int)))

    def hand(t: float) -> list:
        out = []
        for slot in range(4):
            last = None
            nxt = None
            for te, typ, s_, c in seq:
                if s_ != slot:
                    continue
                if te <= t:
                    last = typ
                elif typ == "card_played":
                    nxt = c
                    break
            if last == "card_played" or not nxt:
                continue
            out.append({"card": nxt, "cost": bf.card_info(nxt, kb)["cost"], "slot": slot})
        return out
    return hand


def match_rows(mdir: Path, walls: list, plays: list, kb: dict) -> list:
    try:
        summ = json.loads((mdir / "summary.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    w0, w1 = summ.get("wall_start"), summ.get("wall_end")
    tl = read_jsonl(mdir / "timeline.jsonl")
    un = read_jsonl(mdir / "units.jsonl")
    if not isinstance(w0, (int, float)) or not isinstance(w1, (int, float)) or len(tl) < 40 or len(un) < 40:
        return []
    a0, a1 = bisect.bisect_left(walls, w0), bisect.bisect_right(walls, w1)
    mine, mine_w = plays[a0:a1], walls[a0:a1]
    fit = window_fit(mine)
    if fit is None or len(mine) < 4:
        mine, mine_w, fit = [], [], None          # no plays of ours to place: only the opponent's rows
    left, top, s = fit or (0.0, 0.0, 1.0)
    tt = [float(r.get("t") or 0.0) for r in tl]
    ut = [float(r.get("t") or 0.0) for r in un]
    series = {k: [(r.get("towers_abs") or {}).get(k) if (r.get("towers_src") or {}).get(k) != "destroyed" else 0.0 for r in tl] for k in TOWERS}
    sm = {k: Smooth(series[k]) for k in TOWERS}
    elx = [r.get("elixir") if isinstance(r.get("elixir"), (int, float)) else None for r in tl]
    goff = float(np.median([float(r["game_t"]) - t for r, t in zip(tl, tt) if isinstance(r.get("game_t"), (int, float))] or [0.0]))
    ev = read_jsonl(mdir / "events.jsonl")
    opp_ev = sorted((e for e in ev if e.get("type") == "enemy_deploy" and isinstance(e.get("t"), (int, float))), key=lambda e: float(e["t"]))
    opp = [(float(e["t"]), float(e.get("assumed_cost") or 3.0), _num(e.get("had")), _num(e.get("x"))) for e in opp_ev]
    opp_t = [o[0] for o in opp]
    ours = sorted((float(e["t"]), bf.card_info(e.get("card"), kb)["cost"] or 0.0) for e in ev
                  if e.get("type") == "card_played" and isinstance(e.get("t"), (int, float)))
    ours_t = [o[0] for o in ours]
    phases = phase_regen(kb)
    hand = hand_at(ev, kb)
    # the executor's wall clock against the recorder's match clock: the logged card_played events give the offset
    ev_plays = [(float(e["t"]), e.get("card")) for e in ev if e.get("type") == "card_played" and isinstance(e.get("t"), (int, float))]
    offs = []
    for w, p in zip(mine_w, mine):
        cand = [t for t, c in ev_plays if c == p.get("card") and abs(t - (w - w0)) <= 6.0]
        if cand:
            offs.append(min(cand, key=lambda t: abs(t - (w - w0))) - (w - w0))
    off = float(np.median(offs)) if offs else 0.0
    res = summ.get("result")
    win = 1.0 if res == "win" else 0.0 if res == "loss" else None
    t_end = tt[-1]

    def opp_elixir(t: float) -> float:
        """The opponent estimate at t: the recorder's 'had' at their last deploy minus its cost, plus regeneration since (start 5)."""
        k = bisect.bisect_right(opp_t, t) - 1
        if k < 0:
            return min(CAP, 5.0 + regen(0.0, t + goff, phases))
        t0, cost, had, _ = opp[k]
        base = max(0.0, (had if had is not None else 5.0) - cost)
        return min(CAP, base + regen(t0 + goff, t + goff, phases))

    def our_elixir(t: float) -> float | None:
        i = bisect.bisect_right(tt, t) - 1
        vals = [v for v in elx[max(0, i - 1):i + 2] if v is not None]
        return float(np.median(vals)) if vals else None

    def frame_at(t: float) -> dict | None:
        i = bisect.bisect_right(tt, t) - 1
        j = bisect.bisect_right(ut, t) - 1
        if i < 0 or j < 0 or t - tt[i] > 1.5 or t - ut[j] > 1.5:
            return None
        r = tl[i]
        units = [{"team": u.get("team"), "x": round(float(u["x"]), 1), "y": round(float(u["y"]), 1), "hp": u.get("hp"), "type": u.get("type"),
                  "air": ((u.get("coarse") or {}).get("air_ground") == "air")}
                 for u in un[j].get("units") or [] if not u.get("stale") and isinstance(u.get("x"), (int, float)) and isinstance(u.get("y"), (int, float))]
        gt = r.get("game_t")
        ko = bisect.bisect_right(ours_t, t) - 1
        kt = bisect.bisect_right(opp_t, t) - 1
        return {"elixir": r.get("elixir"), "t": gt if isinstance(gt, (int, float)) else r.get("t"), "towers": r.get("towers") or {},
                "loss": r.get("hp_loss_rate") or {}, "units": units, "opp_spent": sum(c for (ot, c, _, _) in opp if t - 8.0 <= ot <= t),
                "opp_elixir": round(opp_elixir(t), 2), "since_ours": round(t - ours_t[ko], 2) if ko >= 0 else 20.0,
                "since_theirs": round(t - opp_t[kt], 2) if kt >= 0 else 20.0, "hand": hand(t),
                "towers_abs": r.get("towers_abs") or {}, "towers_max": r.get("towers_max") or {}, "towers_src": r.get("towers_src") or {}}

    def label(t: float) -> dict | None:
        i0 = bisect.bisect_right(tt, t) - 1
        if i0 < 2 or bisect.bisect_right(tt, t + HORIZONS[0]) - i0 < 3:
            return None
        dmg, rev = {}, {}
        for k in TOWERS:
            before = [v for v in series[k][max(0, i0 - 4):i0 + 1] if v is not None]
            b = float(np.median(before)) if before else None
            row = []
            for h in HORIZONS:
                if t + h > t_end + 0.5:
                    row.append(None)
                    continue
                low = sm[k].min(i0 + 1, bisect.bisect_right(tt, t + h))
                row.append(None if b is None or low is None else round(float(min(max(b - low, 0.0), DMG_CAP)), 1))
            dmg[k] = row
            # a misread: the lowest 12 s reading is followed (within 20 s) by a 5-frame median well above it
            low12 = sm[k].min(i0 + 1, bisect.bisect_right(tt, t + 12))
            after = [v for v in series[k][bisect.bisect_right(tt, t + 12):bisect.bisect_right(tt, t + 20)] if v is not None]
            rev[k] = bool(low12 is not None and len(after) >= 5 and float(np.median(after[-5:])) > low12 + REVERT_HP)
        e0 = our_elixir(t)
        el = {"ours0": e0, "opp0": round(opp_elixir(t), 2)}
        for h in EL_HORIZONS:
            ok = t + h <= t_end
            el["ours%d" % h] = our_elixir(t + h) if ok else None
            el["opp%d" % h] = round(opp_elixir(t + h), 2) if ok else None
            el["spent_ours%d" % h] = round(sum(c for (ot, c) in ours if t - 0.3 <= ot < t + h), 2) if ok else None
            el["spent_opp%d" % h] = round(sum(c for (ot, c, _, _) in opp if t < ot <= t + h), 2) if ok else None
            el["spent_opp_left%d" % h] = round(sum(c for (ot, c, _, x) in opp if t < ot <= t + h and x is not None and bf.lane_of(x) == "left"), 2) if ok else None
        return {"dmg": dmg, "rev": rev, "el": el}

    rows, play_ts = [], []
    for w, p in zip(mine_w, mine):
        t = w - w0 + off
        if t < 0.5 or t > t_end - 4.0:
            continue
        fr, lab = frame_at(t - 0.25), label(t)
        if fr is None or lab is None or not isinstance(fr.get("elixir"), (int, float)):
            continue
        x, y = (p["to"][0] - left) / s, (p["to"][1] - top) / s
        if not (-20 <= x <= bf.REF_W + 20 and 0 <= y <= bf.REF_H):
            continue
        cost = bf.card_info(p.get("card"), kb)["cost"]
        row = {"t": round(t, 2), "kind": 2 if p.get("explore") else 0, "explore": p.get("explore"),
               "play": {"card": p.get("card"), "cost": cost, "x": round(x, 1), "y": round(y, 1), "slot": p.get("slot")},
               "frame": fr, "lab": lab, "win": win}
        if p.get("explore"):
            o = explore_orig(p, row["play"], kb)
            if o:
                row["orig"] = o
        rows.append(row)
        play_ts.append(t)
    t = 4.0
    while t < t_end - 4.0:
        if all(abs(t - pt) > HOLD_CLEAR_S for pt in play_ts):
            fr, lab = frame_at(t), label(t)
            if fr is not None and lab is not None and isinstance(fr.get("elixir"), (int, float)):
                rows.append({"t": round(t, 2), "kind": 1, "play": None, "frame": fr, "lab": lab, "win": win})
        t += HOLD_EVERY_S
    if not play_ts:
        rows = []                                  # no holds without our plays: a hold could not be told from an unlogged play
    for e in opp_ev:                               # the opponent's plays, mirrored into our seat
        t = float(e["t"])
        x, y = _num(e.get("x")), _num(e.get("y"))
        if t < 0.5 or t > t_end - 4.0 or x is None or y is None:
            continue
        fr, lab = frame_at(t - 0.5), label(t)
        if fr is None or lab is None:
            continue
        card = opp_card(e)
        cost = (bf.card_info(card, kb)["cost"] if card else None) or float(e.get("assumed_cost") or 3.0)
        mf = bf.mirror_frame(fr, sum(c for (ot, c) in ours if t - 8.5 <= ot <= t - 0.5))
        rows.append({"t": round(t, 2), "kind": 3, "named": bool(card), "named_late": bool(e.get("named_late")),
                     "play": {"card": card, "cost": cost, "x": round(x, 1), "y": round(bf.mirror_y(y), 1)},
                     "frame": mf, "lab": mirror_label(lab), "win": None if win is None else 1.0 - win})
    return rows


def explore_orig(p: dict, play: dict, kb: dict) -> dict | None:
    """The advisor's ORIGINAL play behind an explore play, in reference px: logged as p["orig"] since 2026-12-08 (paired logging); for older
    logs rebuilt from the explore kind: "card" kept the spot (the card is in the why text), "lane" mirrored x about the arena centre."""
    o = p.get("orig")
    if isinstance(o, dict) and o.get("card") and isinstance(o.get("to_ref"), (list, tuple)):
        return {"card": o["card"], "cost": bf.card_info(o["card"], kb)["cost"], "x": round(float(o["to_ref"][0]), 1),
                "y": round(float(o["to_ref"][1]), 1), "slot": o.get("slot"), "src": "logged"}
    if p.get("explore") == "card":
        why = str(p.get("why") or "")
        if "where the plan had " in why:
            c = why.split("where the plan had ", 1)[1].strip()
            return {"card": c, "cost": bf.card_info(c, kb)["cost"], "x": play["x"], "y": play["y"], "src": "rebuilt"}
    if p.get("explore") == "lane":
        return {"card": play["card"], "cost": play["cost"], "x": round(2.0 * bf.CENTRE_X - play["x"], 1), "y": play["y"], "src": "rebuilt"}
    return None


def opp_card(e: dict):
    """The opponent card of an enemy_deploy event: its name, else its only unit type, else None (unknown)."""
    if e.get("card"):
        return e["card"]
    ty = {x for x in e.get("types") or [] if x}
    return ty.pop() if len(ty) == 1 else None


def _swap_el_key(k: str) -> str:
    for a, b in (("ours", "opp"), ("opp", "ours")):
        if k.startswith(a) or k.startswith("spent_" + a):
            return k.replace(a, b, 1)
    return k


def mirror_label(lab: dict) -> dict:
    """Labels seen from the opponent's seat: tower series swapped (their towers become 'your_'), elixir ours <-> theirs."""
    sw = {"your_left": "enemy_left", "your_right": "enemy_right", "enemy_left": "your_left", "enemy_right": "your_right"}
    el = {_swap_el_key(k): v for k, v in lab["el"].items() if not k.startswith("spent_opp_left")}
    return {"dmg": {sw[k]: v for k, v in lab["dmg"].items()}, "rev": {sw[k]: v for k, v in lab["rev"].items()}, "el": el}


def _num(v):
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) else None


def label_vec(lab: dict, h: float = HORIZON_S) -> tuple:
    """(dealt, taken) in thousands of hp over the h-second horizon (the shipped model's target); misread towers count 0."""
    k = HORIZONS.index(int(h))
    d = {tw: (0.0 if lab["rev"].get(tw) else (lab["dmg"][tw][k] or 0.0)) for tw in TOWERS}
    return (d["enemy_left"] + d["enemy_right"]) / 1000.0, (d["your_left"] + d["your_right"]) / 1000.0


def iter_rows(path: Path = ROWS):
    with gzip.open(path, "rt", encoding="utf-8") as f:
        for line in f:
            yield json.loads(line)


def main() -> int:
    kb = json.loads((ROOT / "cards.json").read_text(encoding="utf-8"))
    walls, plays = load_batches()
    print("logged plays:", len(plays))
    X, Y, W, H, M, NM = [], [], [], [], [], []
    names = []
    ROWS.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(ROWS, "wt", encoding="utf-8") as out:
        for pile in ("win", "loss", "unknown"):
            for mdir in sorted((ROOT / "state" / "matches" / pile).iterdir()):
                rows = match_rows(mdir, walls, plays, kb) if mdir.is_dir() else []
                if not rows:
                    continue
                names.append(mdir.name)
                for r in rows:
                    r["m"] = len(names) - 1
                    r["name"] = mdir.name
                    out.write(json.dumps(r, separators=(",", ":")) + "\n")
                    if any(r["lab"]["dmg"][tw][HORIZONS.index(int(HORIZON_S))] is None for tw in TOWERS):
                        continue
                    X.append(bf.features(r["frame"], r["play"], kb))
                    Y.append(label_vec(r["lab"]))
                    W.append(np.nan if r["win"] is None else r["win"])
                    H.append(r["kind"])
                    M.append(r["m"])
                    NM.append(1 if r.get("named", True) else 0)
    if not X:
        print("no rows")
        return 1
    np.savez_compressed(OUT, X=np.stack(X), Y=np.asarray(Y, np.float32), W=np.asarray(W, np.float32), H=np.asarray(H, np.int8),
                        M=np.asarray(M, np.int32), named=np.asarray(NM, np.int8), names=np.asarray(names), n_feats=np.int32(bf.N_FEATS))
    y, h = np.asarray(Y), np.asarray(H)
    print("matches used: %d, rows: %d (our plays %d, holds %d, tried-another-play %d, opponent plays %d)" % (
        len(names), len(X), int((h == 0).sum()), int((h == 1).sum()), int((h == 2).sum()), int((h == 3).sum())))
    print("mean damage dealt %.3f, taken %.3f (thousands of hp per %d s)" % (y[:, 0].mean(), y[:, 1].mean(), HORIZON_S))
    print("wrote", ROWS.relative_to(ROOT), "and", OUT.relative_to(ROOT))
    return 0


if __name__ == "__main__":
    sys.exit(main())
