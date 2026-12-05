"""Render one recorded match as a readable text timeline (and optionally a contact sheet).

Usage (run from the clash_recorder folder):
    python tools/replay_view.py 20261126-172930_m2              # table to stdout
    python tools/replay_view.py loss/20261126-172930_m2 --from 30 --to 90
    python tools/replay_view.py <name> --sheet out.jpg          # contact sheet of the saved frames
    python tools/replay_view.py <name> --summary                # one-line stats only

Sources (all read-only): state/matches/<pile>/<name>/{events,timeline,units}.jsonl, summary.json,
the saved end frames (*.jpg) and state/exec_log.jsonl (matched by wall clock = wall_start + t).

Rows, in time order:
  PLAY   a recorder `card_played` (card, elixir before->after, and the executor `why` if one was logged
         for that card within 5 s before it)
  FAIL   an executor drag with no `card_played` of that card within 4 s (the drag did not register)
  ENEMY  a recorder `enemy_deploy` (types, count, lane, assumed cost, whether it is over the elixir budget)
  TOWER  a tower bar that dropped >= 0.08 (smoothed over 3 samples) or vanished
  SEE    first time an enemy unit of a type is seen on our half of the arena (type, lane)
  ELX    elixir snapshot every --every seconds (default 10), with the hand-less cap flag
Lane = left if x < LANE_X (centre line, reference px) else right. Nothing here invents data: if a field is
missing in the logs it is printed as '?'.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MATCHES = ROOT / "state" / "matches"
EXEC_LOG = ROOT / "state" / "exec_log.jsonl"
LANE_X = 290.7
RIVER_Y = 386.0
CARD_COST = {"Giant": 5, "Mini P.E.K.K.A": 4, "Musketeer": 4, "Knight": 3, "Archers": 3, "Arrows": 3,
             "Minions": 3, "Spear Goblins": 2, "Fireball": 4, "Skeletons": 1}


def lane_of(x):
    return "L" if x < LANE_X else "R"


def read_jsonl(path):
    out = []
    if not Path(path).exists():
        return out
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                out.append(json.loads(line))
            except ValueError:
                continue
    return out


def find_match(name):
    p = Path(name)
    if p.is_dir():
        return p
    for pile in ("loss", "win", "unknown"):
        c = MATCHES / pile / name
        if c.is_dir():
            return c
    for c in MATCHES.glob("*/" + name.split("/")[-1]):
        return c
    raise SystemExit("match not found: %s" % name)


def load_match(path):
    path = Path(path)
    m = {"dir": path, "name": path.name}
    sp = path / "summary.json"
    m["summary"] = json.loads(sp.read_text(encoding="utf-8")) if sp.exists() else {}
    m["events"] = read_jsonl(path / "events.jsonl")
    m["timeline"] = read_jsonl(path / "timeline.jsonl")
    m["units"] = read_jsonl(path / "units.jsonl")
    start = next((e for e in m["events"] if e.get("type") == "match_start"), None)
    m["wall0"] = (start or {}).get("wall") or m["summary"].get("wall_start")
    m["wall1"] = m["summary"].get("wall_end")
    if m["wall1"] is None and m["wall0"] and m["timeline"]:
        m["wall1"] = m["wall0"] + m["timeline"][-1]["t"]
    return m


def exec_in_window(m, pad=6.0):
    """Executor events inside this match's wall window; duplicates (same card within 0.2 s) collapsed."""
    if not m["wall0"]:
        return []
    lo, hi = m["wall0"] - 1, (m["wall1"] or m["wall0"] + 400) + pad
    rows = []
    for e in read_jsonl(EXEC_LOG):
        w = e.get("wall")
        if w is None or not (lo <= w <= hi):
            continue
        rows.append(e)
    return rows


def attempts(m):
    """List of dict(t, card, slot, why, to, elixir, landed, landed_t) for each distinct drag attempt."""
    res = []
    plays = [e for e in m["events"] if e.get("type") == "card_played"]
    ex = exec_in_window(m)
    confs = [e for e in ex if e.get("event") == "confirmed"]
    unconfs = [e for e in ex if e.get("event") == "unconfirmed"]
    for e in ex:
        if e.get("event") != "batch" or e.get("dry_run"):
            continue
        t = e["wall"] - m["wall0"]
        for p in e.get("plays", []):
            card = p.get("card")
            dup = [a for a in res if a["card"] == card and abs(a["t"] - t) < 0.3]
            if dup:
                continue
            landed = next((q for q in plays if q.get("card") == card and -0.3 <= q["t"] - t <= 4.0), None)
            conf = next((c for c in confs if c.get("card") == card and 0 <= c["wall"] - e["wall"] <= 4.0), None)
            unconf = next((c for c in unconfs if c.get("card") == card and 0 <= c["wall"] - e["wall"] <= 5.0), None)
            # executor confirmation is the better truth when it exists (the recorder misses some plays)
            ok = landed is not None or conf is not None
            res.append({"t": t, "card": card, "slot": p.get("slot"), "why": p.get("why", ""), "to": p.get("to"),
                        "elixir": e.get("elixir"), "landed": ok, "seen_by_recorder": landed is not None,
                        "confirmed": conf is not None, "unconfirmed": unconf is not None,
                        "landed_t": landed["t"] if landed else None})
    return res


def tower_changes(m, thr=0.08):
    rows = []
    last = {}
    tl = m["timeline"]
    keys = ("enemy_left", "enemy_right", "your_left", "your_right", "enemy_king")
    for i, s in enumerate(tl):
        tw = s.get("towers") or {}
        for k in keys:
            v = tw.get(k)
            window = [(tl[j].get("towers") or {}).get(k) for j in range(max(0, i - 1), min(len(tl), i + 2))]
            window = [w for w in window if w is not None]
            sm = sorted(window)[len(window) // 2] if window else None
            prev = last.get(k)
            if prev is None and sm is not None:
                last[k] = sm
                continue
            if sm is None and v is None and prev is not None and prev > 0.05:
                # vanished for 3 samples
                nxt = [(tl[j].get("towers") or {}).get(k) for j in range(i, min(len(tl), i + 4))]
                if all(x is None for x in nxt):
                    rows.append((s["t"], k, prev, None))
                    last[k] = 0.0
                continue
            if sm is not None and prev is not None and prev - sm >= thr:
                rows.append((s["t"], k, prev, sm))
                last[k] = sm
            elif sm is not None and prev is not None and sm > prev:
                last[k] = sm
    return rows


def first_seen(m):
    seen = {}
    for s in m["units"]:
        for u in s.get("units", []):
            if u.get("team") != "enemy" or u.get("stale"):
                continue
            ty = u.get("type") or "?"
            key = (ty, lane_of(u["x"]))
            if u["y"] > RIVER_Y - 10 and key not in seen:
                seen[key] = (s["t"], u["x"], u["y"])
    return seen


def build_rows(m, t_from=0, t_to=1e9, every=10.0):
    rows = []

    def elixir_at(t):
        best = None
        for s in m["timeline"]:
            if s["t"] <= t:
                best = s.get("elixir")
            else:
                break
        return best

    att = attempts(m)
    for a in att:
        if not a["landed"] or a["unconfirmed"]:
            rows.append((a["t"], 1, "FAIL", "%s slot %s drag NOT registered (elixir %s) | %s" % (
                a["card"], a["slot"], _f(a["elixir"]), a["why"][:110])))
    for e in m["events"]:
        t = e.get("t", 0)
        ty = e.get("type")
        if ty == "card_played":
            why = ""
            for a in att:
                if a["card"] == e.get("card") and a["landed_t"] == e["t"]:
                    why = a["why"]
            tgt = ""
            for a in att:
                if a["card"] == e.get("card") and a["landed_t"] == e["t"] and a.get("to"):
                    tgt = " to=%s" % (a["to"],)
            rows.append((t, 2, "PLAY", "%-14s elx %s->%s%s | %s" % (e.get("card") or "?", _f(e.get("elixir_before")),
                                                                    _f(e.get("elixir_after")), tgt, why[:130])))
        elif ty == "enemy_deploy":
            rows.append((t, 3, "ENEMY", "%s x%s lane %s at (%d,%d) cost~%s%s" % (
                "+".join(e.get("types") or ["?"]), e.get("units"), lane_of(e.get("x", 0)), e.get("x", 0), e.get("y", 0),
                e.get("assumed_cost"), " OVER-BUDGET" if e.get("over_budget") else "")))
    for t, k, a, b in tower_changes(m):
        rows.append((t, 0, "TOWER", "%s %s -> %s" % (k, _f(a, 2), "GONE" if b is None else _f(b, 2))))
    for (ty, ln), (t, x, y) in first_seen(m).items():
        rows.append((t, 4, "SEE", "enemy %s past river, lane %s at (%d,%d)" % (ty, ln, x, y)))
    tmax = m["timeline"][-1]["t"] if m["timeline"] else 0
    tt = 0.0
    while tt <= tmax:
        rows.append((tt, 5, "ELX", "elixir %s" % _f(elixir_at(tt))))
        tt += every
    rows = [r for r in rows if t_from <= r[0] <= t_to]
    rows.sort(key=lambda r: (r[0], r[1]))
    return rows


def _f(v, n=1):
    return "?" if v is None else ("%.*f" % (n, v))


def summary_line(m):
    s = m["summary"]
    att = attempts(m)
    landed = sum(1 for a in att if a["landed"])
    cards = s.get("cards_played") or {}
    return "%s result=%s dur=%ss plays=%s attempts=%d landed=%d mean_elx=%s towers_end=%s cards=%s" % (
        m["name"], s.get("result"), s.get("duration_s"), s.get("cards_played_total"), len(att), landed,
        (s.get("our_elixir") or {}).get("mean"), s.get("towers_at_end"), cards)


def contact_sheet(m, out, width=360):
    import cv2
    import numpy as np
    files = sorted(m["dir"].glob("*.jpg"))
    ends = ROOT / "state" / "ends"
    files += [f for f in sorted(ends.glob(m["name"] + "_*.jpg")) if f.name not in {x.name for x in files}]
    tiles = []
    for f in files:
        img = cv2.imread(str(f))
        if img is None:
            continue
        h = int(img.shape[0] * width / img.shape[1])
        img = cv2.resize(img, (width, h))
        cv2.putText(img, f.stem[-14:], (4, 18), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 255, 255), 1)
        tiles.append(img)
    if not tiles:
        raise SystemExit("no frames in %s" % m["dir"])
    hmax = max(t.shape[0] for t in tiles)
    tiles = [cv2.copyMakeBorder(t, 0, hmax - t.shape[0], 0, 0, cv2.BORDER_CONSTANT) for t in tiles]
    cv2.imwrite(str(out), np.hstack(tiles))
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("match", help="match name (e.g. 20261126-172930_m2), pile/name or a directory")
    ap.add_argument("--from", dest="t_from", type=float, default=0)
    ap.add_argument("--to", dest="t_to", type=float, default=1e9)
    ap.add_argument("--every", type=float, default=10.0, help="elixir snapshot spacing in s")
    ap.add_argument("--sheet", help="write a contact sheet of the saved frames to this .jpg")
    ap.add_argument("--summary", action="store_true")
    ap.add_argument("--no-elx", action="store_true")
    a = ap.parse_args(argv)
    m = load_match(find_match(a.match))
    print(summary_line(m))
    if a.sheet:
        print("contact sheet:", contact_sheet(m, a.sheet))
    if a.summary:
        return 0
    for t, _, kind, text in build_rows(m, a.t_from, a.t_to, a.every):
        if kind == "ELX" and a.no_elx:
            continue
        print("%6.1f  %-5s %s" % (t, kind, text))
    return 0


if __name__ == "__main__":
    sys.exit(main())
