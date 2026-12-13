"""Scan archived matches: archetypes faced, our win rate per archetype, how early the archetype is identified.
Saved data only (state/matches/*/*/events.jsonl + summary.json). Usage: python tools/archetype_scan.py [--min-conf 0.5]"""
from __future__ import annotations

import argparse
import json
import math
import statistics
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from clash_recorder import archetype  # noqa: E402


def wilson(w: int, n: int, z: float = 1.96):
    if n == 0:
        return (0.0, 0.0)
    p = w / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (max(0.0, c - h), min(1.0, c + h))


def load_match(d: Path):
    ev = []
    try:
        for line in open(d / "events.jsonl", encoding="utf8"):
            try:
                e = json.loads(line)
            except ValueError:
                continue
            if e.get("type") == "enemy_deploy" and e.get("card"):
                ev.append((float(e.get("t", 0.0)), e["card"]))
    except OSError:
        return None
    result = "unknown"
    try:
        result = json.load(open(d / "summary.json", encoding="utf8")).get("result", "unknown")
    except (OSError, ValueError):
        result = d.parent.name
    ev.sort(key=lambda x: x[0])
    return ev, result


def first_stable(ev, final, min_conf):
    """(t, n_cards) of the first moment from which the verdict is `final` with conf >= min_conf to the end."""
    seen, hist = [], []
    for t, c in ev:
        if c in seen:
            continue
        seen.append(c)
        r = archetype.classify(seen)
        hist.append((t, len(seen), r["archetype"], r["conf"]))
    idx = None
    for i in range(len(hist) - 1, -1, -1):
        if hist[i][2] == final and hist[i][3] >= min_conf:
            idx = i
        else:
            break
    return (hist[idx][0], hist[idx][1]) if idx is not None else None


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--min-conf", type=float, default=0.5)
    ap.add_argument("--root", default=str(ROOT / "state" / "matches"))
    a = ap.parse_args(argv)
    rows = []
    for d in sorted(Path(a.root).glob("*/*")):
        if not d.is_dir():
            continue
        m = load_match(d)
        if not m or not m[0]:
            continue
        ev, res = m
        cards = []
        for _, c in ev:
            if c not in cards:
                cards.append(c)
        r = archetype.classify(cards)
        rows.append((d.name, res, r, first_stable(ev, r["archetype"], a.min_conf) if r["archetype"] != "unknown" else None, cards))
    print(f"matches with named opponent cards: {len(rows)}")
    by = defaultdict(list)
    for row in rows:
        by[row[2]["archetype"]].append(row)
    print(f"\n{'archetype':20s} {'n':>3s} {'W':>3s} {'L':>3s} {'?':>3s} {'win%':>6s}  {'95% CI':>13s}  {'mean conf':>9s}  ident (median t s / cards, conf>={a.min_conf})")
    for arch, rs in sorted(by.items(), key=lambda kv: -len(kv[1])):
        w = sum(1 for r in rs if r[1] == "win")
        l = sum(1 for r in rs if r[1] == "loss")
        u = len(rs) - w - l
        wr = f"{100 * w / (w + l):5.0f}%" if w + l else "   n/a"
        lo, hi = wilson(w, w + l)
        ci = f"{100 * lo:3.0f}-{100 * hi:3.0f}%" if w + l else "n/a"
        ts = [r[3][0] for r in rs if r[3]]
        ns = [r[3][1] for r in rs if r[3]]
        ident = f"{statistics.median(ts):5.0f}s / {statistics.median(ns):.0f} cards ({len(ts)}/{len(rs)} reach it)" if ts else "never"
        mc = statistics.mean(r[2]["conf"] for r in rs)
        print(f"{arch:20s} {len(rs):3d} {w:3d} {l:3d} {u:3d} {wr:>6s}  {ci:>13s}  {mc:9.2f}  {ident}")
    known = [r for r in rows if r[1] in ("win", "loss")]
    w = sum(1 for r in known if r[1] == "win")
    print(f"\noverall (known results): {w}/{len(known)} wins")
    print("\nper match:")
    for name, res, r, st, cards in rows:
        print(f"  {name:24s} {res:7s} {r['archetype']:18s} conf {r['conf']:.2f}  stable@{('%ds/%dc' % st) if st else '-':>9s}  {', '.join(cards)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
