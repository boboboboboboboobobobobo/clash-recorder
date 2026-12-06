"""Training rows for the play scorer from the archived matches and the executor log.

    python tools/brain_data.py            # writes state/brain/train.npz

One row per logged play (state just before it + the play) and one per quiet moment (a hold). Label: tower damage dealt and taken in the
next HORIZON_S seconds, in thousands of hit points, plus the match result. Reads only; nothing here touches the game.
"""
from __future__ import annotations

import bisect
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import advise  # noqa: E402
import brain_feats as bf  # noqa: E402

import os
HORIZON_S = float(os.environ.get("BRAIN_H", "12"))
HOLD_EVERY_S = 5.0
HOLD_CLEAR_S = 2.5            # a hold sample has no play of ours this close
DMG_CAP = 1500.0
OUT = ROOT / "state" / "brain" / os.environ.get("BRAIN_SET", "train.npz")
TOWERS = ("your_left", "your_right", "enemy_left", "enemy_right")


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
    mine = [p for w, p in zip(walls[bisect.bisect_left(walls, w0):bisect.bisect_right(walls, w1)],
                              plays[bisect.bisect_left(walls, w0):bisect.bisect_right(walls, w1)])]
    mine_w = walls[bisect.bisect_left(walls, w0):bisect.bisect_right(walls, w1)]
    fit = window_fit(mine)
    if fit is None or len(mine) < 4:
        return []
    left, top, s = fit
    tt = [float(r.get("t") or 0.0) for r in tl]
    ut = [float(r.get("t") or 0.0) for r in un]
    series = {k: [(r.get("towers_abs") or {}).get(k) if (r.get("towers_src") or {}).get(k) != "destroyed" else 0.0 for r in tl] for k in TOWERS}
    ev = read_jsonl(mdir / "events.jsonl")
    opp = sorted((float(e["t"]), float(e.get("assumed_cost") or 3.0)) for e in ev if e.get("type") == "enemy_deploy" and isinstance(e.get("t"), (int, float)))
    # the executor's wall clock against the recorder's match clock: the logged card_played events give the offset
    ev_plays = [(float(e["t"]), e.get("card")) for e in ev if e.get("type") == "card_played" and isinstance(e.get("t"), (int, float))]
    offs = []
    for w, p in zip(mine_w, mine):
        cand = [t for t, c in ev_plays if c == p.get("card") and abs(t - (w - w0)) <= 6.0]
        if cand:
            offs.append(min(cand, key=lambda t: abs(t - (w - w0))) - (w - w0))
    off = float(np.median(offs)) if offs else 0.0
    res = summ.get("result")
    win = 1.0 if res == "win" else 0.0 if res == "loss" else float("nan")
    t_end = tt[-1]

    def frame_at(t: float) -> dict | None:
        i = bisect.bisect_right(tt, t) - 1
        j = bisect.bisect_right(ut, t) - 1
        if i < 0 or j < 0 or t - tt[i] > 1.5 or t - ut[j] > 1.5:
            return None
        r = tl[i]
        units = [{"team": u.get("team"), "x": float(u["x"]), "y": float(u["y"]), "hp": u.get("hp"), "type": u.get("type"),
                  "air": ((u.get("coarse") or {}).get("air_ground") == "air")}
                 for u in un[j].get("units") or [] if not u.get("stale") and isinstance(u.get("x"), (int, float)) and isinstance(u.get("y"), (int, float))]
        gt = r.get("game_t")
        return {"elixir": r.get("elixir"), "t": gt if isinstance(gt, (int, float)) else r.get("t"), "towers": r.get("towers") or {},
                "loss": r.get("hp_loss_rate") or {}, "units": units, "opp_spent": sum(c for (ot, c) in opp if t - 8.0 <= ot <= t)}

    def label(t: float) -> tuple | None:
        i0 = bisect.bisect_right(tt, t) - 1
        i1 = bisect.bisect_right(tt, t + HORIZON_S)
        if i0 < 2 or i1 - i0 < 8:
            return None
        d = {}
        for k in TOWERS:
            before = [v for v in series[k][max(0, i0 - 4):i0 + 1] if v is not None]
            low = smooth_min(series[k], i0 + 1, i1)
            d[k] = 0.0 if not before or low is None else float(min(max(float(np.median(before)) - low, 0.0), DMG_CAP))
        return (d["enemy_left"] + d["enemy_right"]) / 1000.0, (d["your_left"] + d["your_right"]) / 1000.0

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
        cost = ((kb.get("cards") or {}).get(p.get("card")) or {}).get("cost")
        rows.append((bf.features(fr, {"card": p.get("card"), "cost": cost, "x": x, "y": y}, kb), lab, win, 2 if p.get("explore") else 0))
        play_ts.append(t)
    t = 4.0
    while t < t_end - 4.0:
        if all(abs(t - pt) > HOLD_CLEAR_S for pt in play_ts):
            fr, lab = frame_at(t), label(t)
            if fr is not None and lab is not None and isinstance(fr.get("elixir"), (int, float)):
                rows.append((bf.features(fr, None, kb), lab, win, 1))
        t += HOLD_EVERY_S
    return rows


def main() -> int:
    kb = json.loads((ROOT / "cards.json").read_text(encoding="utf-8"))
    walls, plays = load_batches()
    print("logged plays:", len(plays))
    X, Y, W, H, M = [], [], [], [], []
    names = []
    for pile in ("win", "loss", "unknown"):
        for mdir in sorted((ROOT / "state" / "matches" / pile).iterdir()):
            rows = match_rows(mdir, walls, plays, kb) if mdir.is_dir() else []
            if not rows:
                continue
            names.append(mdir.name)
            for x, lab, win, hold in rows:
                X.append(x)
                Y.append(lab)
                W.append(win)
                H.append(hold)
                M.append(len(names) - 1)
    if not X:
        print("no rows")
        return 1
    OUT.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(OUT, X=np.stack(X), Y=np.asarray(Y, np.float32), W=np.asarray(W, np.float32), H=np.asarray(H, np.int8),
                        M=np.asarray(M, np.int32), names=np.asarray(names))
    y = np.asarray(Y)
    print("matches used: %d, rows: %d (plays %d, holds %d)" % (len(names), len(X), int((np.asarray(H) != 1).sum()), int((np.asarray(H) == 1).sum()))
          + ", tried-another-play rows: %d" % int((np.asarray(H) == 2).sum()))
    print("mean damage dealt %.3f, taken %.3f (thousands of hp per %d s)" % (y[:, 0].mean(), y[:, 1].mean(), HORIZON_S))
    return 0


if __name__ == "__main__":
    sys.exit(main())
