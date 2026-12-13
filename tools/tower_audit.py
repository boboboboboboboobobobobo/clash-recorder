"""Tower hp audit over archived timelines (offline, read-only).

    python tools/tower_audit.py [--replay] [--per-match] [--limit N]

Counts, per tower and match, physically impossible values in the published `towers_abs` series:
  rise       hp goes up by more than max(15, 1 % of max) between two frames (no heal card in these decks is assumed)
  over_max   hp above the tower's level maximum (the most common full-bar read of that match)
  dip        a single frame that falls >= 12 % of max below BOTH neighbours while the neighbours agree (within 4 %)
  bounce     a fall of >= 12 % of max that is undone (back within 4 % of the old level) within 6 s: a misread, not damage
  digit_drop a value that is the printed prefix of the previous one with fewer digits (2185 -> 218, 811 vs 2185 is a misread
             of a different kind and shows as a dip/rise) or a fall to 1/10 of it
  revive     a tower that was published at 0 and later above 0 again
  raw_*      the same counts on the recorder's raw digit reads (`towers_raw`, princess/king value column)

--replay runs the CURRENT TowerTracker over the saved raw reads (value, fraction, confidence per frame) and reports the same
counts, so before/after comparisons use the same data. The saved raw reads are what the reader returned at record time;
a reader change cannot be seen this way (see tests/test_towers_filter.py and the frame check in notes).
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from clash_recorder.towers import ALL, KING_HP, PRINCESS_HP, BarRead, TowerTracker   # noqa: E402

TABLE = set(KING_HP) | set(PRINCESS_HP)

KINDS = ("rise", "over_max", "dip", "bounce", "digit_drop", "revive")


def load(path: Path) -> list[dict]:
    rows = []
    for ln in path.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            rows.append(json.loads(ln))
        except ValueError:
            pass
    return rows


def timelines(limit: int = 0):
    out = sorted(ROOT.glob("state/matches/*/*/timeline.jsonl"))
    return out[-limit:] if limit else out


def level_max(series: list[tuple[float, int]], group: str = "") -> float:
    """The tower's level maximum: the most common value among the reads of the top of the series, snapped to the level table.
    The highest value read at least 3 times counts as full (one-off high misreads do not)."""
    from clash_recorder.towers import snap_max
    vals = [v for _, v in series if v and v > 0]
    if not vals:
        return 0.0
    cnt = Counter(vals)
    seen = [v for v in cnt if cnt[v] >= 3] or list(cnt)       # the highest value read at least 3 times is the full-bar number
    top = max(seen)
    near = [v for v in vals if 0.97 * top <= v <= top]
    top = Counter(near).most_common(1)[0][0]
    return snap_max(group or "princess", float(top))


def count_issues(series: list[tuple[float, int]], mx: float) -> dict[str, int]:
    """series: [(t, hp)] with hp None skipped. Returns counts per KINDS."""
    out = dict.fromkeys(KINDS, 0)
    s = [(t, v) for t, v in series if v is not None]
    if not s:
        return out
    tol = max(15.0, 0.01 * mx)
    zero_seen = False
    for i, (t, v) in enumerate(s):
        if mx and v > mx * 1.03 + 8:
            out["over_max"] += 1
        if v == 0:
            zero_seen = True
        elif zero_seen:
            out["revive"] += 1
            zero_seen = False
        if i:
            p = s[i - 1][1]
            if v > p + tol:
                out["rise"] += 1
            if 0 < v < p and (str(p).startswith(str(v)) and len(str(v)) < len(str(p)) or v * 8 <= p <= v * 12) and p >= 100:
                out["digit_drop"] += 1
        if 0 < i < len(s) - 1 and mx:
            a, b = s[i - 1][1], s[i + 1][1]
            if abs(a - b) <= 0.04 * mx and v <= min(a, b) - 0.12 * mx and v > 0:
                out["dip"] += 1
    i = 1
    while mx and i < len(s):             # bounce episodes (counted once each)
        base = s[i - 1][1]
        if base > 0 and s[i][1] <= base - 0.12 * mx:
            j = i
            while j < len(s) and s[j][0] - s[i][0] <= 6.0 and s[j][1] < base - 0.04 * mx:
                j += 1
            if j < len(s) and s[j][0] - s[i][0] <= 6.0 and s[j][1] >= base - 0.04 * mx and s[j][1] > 0:
                out["bounce"] += 1
                i = j
        i += 1
    return out


def series_of(rows: list[dict], key: str, raw: bool = False) -> dict[str, list]:
    out: dict[str, list] = {n: [] for n in ALL}
    for r in rows:
        t = r.get("t", 0.0)
        if raw:
            for n, v in (r.get("towers_raw") or {}).items():
                if v and v[0] is not None:
                    out[n].append((t, int(v[0])))
        else:
            for n, v in (r.get(key) or {}).items():
                if v is not None and n in out:
                    out[n].append((t, int(v)))
    return out


TRACKER_CLS = TowerTracker


def load_tracker(path: str):
    """TowerTracker (and BarRead) from another copy of towers.py, e.g. state/backups/<date>/towers.py, for before/after runs."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("clash_recorder.towers_alt", path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod.TowerTracker


def replay(rows: list[dict]) -> list[dict]:
    """Rows with towers_abs rebuilt by the current tracker from the saved raw reads."""
    tr = TRACKER_CLS()
    out = []
    for r in rows:
        raw = r.get("towers_raw") or {}
        reads = {}
        for n in ALL:
            v = raw.get(n)
            if v is None:
                reads[n] = BarRead(False)
            else:
                reads[n] = BarRead(True, v[1], None if v[0] is None else str(v[0]), v[0], float(v[2] or 0.0))
        tr.update(reads, float(r.get("t", 0.0)))
        out.append({"t": r.get("t", 0.0), "towers_abs": tr.publish()["towers_abs"], "towers_raw": raw})
    return out


def audit(args) -> dict:
    tot: dict[str, Counter] = defaultdict(Counter)
    per_match = []
    n_frames = n_matches = 0
    for p in timelines(args.limit):
        rows = load(p)
        if len(rows) < 20:
            continue
        n_matches += 1
        n_frames += len(rows)
        use = replay(rows) if args.replay else rows
        pub = series_of(use, "towers_abs")
        raw = series_of(rows, "", raw=True)
        for n in ALL:
            g = "king" if n.endswith("king") else "princess"
            mx = level_max(raw[n], g) if len(raw[n]) >= 5 else level_max(pub[n], g)
            rec = max((((r.get("towers_max") or {}).get(n if n.endswith("king") else n.split("_")[0] + "_princess")) or 0) for r in rows[-3:])
            if rec in TABLE:                 # the recorder's own learned maximum counts when it is a level-table value
                mx = max(mx, float(rec))
            for label, ser in (("pub", pub[n]), ("raw", raw[n])):
                c = count_issues(ser, mx)
                for k, v in c.items():
                    if v:
                        tot[label + "." + k][n] += v
                        tot[label + "." + k]["_all"] += v
                if label == "pub" and any(c.values()) and args.per_match:
                    per_match.append((p.parent.name, n, dict(c)))
    return {"matches": n_matches, "frames": n_frames, "totals": {k: dict(v) for k, v in sorted(tot.items())}, "per_match": per_match}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--replay", action="store_true")
    ap.add_argument("--per-match", action="store_true")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--tracker", help="towers.py copy to replay with (default: the current one)")
    ap.add_argument("--top", type=int, default=25)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()
    if args.tracker:
        global TRACKER_CLS
        TRACKER_CLS = load_tracker(args.tracker)
    res = audit(args)
    if args.json:
        print(json.dumps(res))
        return
    print(f"matches {res['matches']}  frames {res['frames']}  ({'replayed with the current tracker' if args.replay else 'as recorded'})")
    for k, v in res["totals"].items():
        print(f"  {k:16s} {v.get('_all', 0):6d}   " + " ".join(f"{n}={c}" for n, c in v.items() if n != "_all"))
    worst = sorted(res["per_match"], key=lambda x: -sum(x[2].values()))[:args.top]
    for m, n, c in worst:
        print(f"  {m} {n} " + " ".join(f"{k}={v}" for k, v in c.items() if v))


if __name__ == "__main__":
    main()
