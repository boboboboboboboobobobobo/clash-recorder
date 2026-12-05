"""Per-match scorecard: is the bot actually getting better?

    python tools/scorecard.py            # table of every recorded match, newest last, plus a trend summary
    python tools/scorecard.py --json     # also writes state/scorecard.json for the dashboard

Everything comes from the recorder's own logs (state/events.jsonl, timeline.jsonl, units.jsonl) and the executor's
state/exec_log.jsonl. Metrics, per match:
  result        win / loss / draw / ? (from match_end crowns and the archive pile when present)
  dur_s         match length
  plays         executor plays in the match window (confirmed drags where the log says so)
  elx_mean      our mean elixir; low means we spend everything, high means we sit on it
  broke_pct     share of time at 3 elixir or less (can't answer a push)
  capped_pct    share of time at 9.8 or more (leaking)
  react_s       median seconds from an enemy track crossing the river to our next play (lower = faster)
  react_ms      median of the executor's own per-play reaction_ms when it logged one (newer runs only)
  our_lost      HP our three towers lost (from the printed tower numbers when present)
  enemy_lost    HP we took from their towers
  typed_pct     share of enemy tracks the recorder could name (perception quality)
Numbers are measurements of what the logs say, not judgements of individual plays.
"""
from __future__ import annotations

import argparse
import json
import statistics as st
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / "state"
RIVER_Y = 368          # reference px: an enemy track at or below this has crossed onto our side


def _jsonl(path: Path) -> list:
    out = []
    if not path.exists():
        return out
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                out.append(json.loads(line))
            except ValueError:
                pass          # a torn line from two writers: skip it
    return out


def _piles() -> dict:
    piles = {}
    idx = STATE / "matches" / "index.jsonl"
    for r in _jsonl(idx):
        if r.get("name"):
            piles[r["name"]] = r.get("result") or r.get("pile")
    return piles


def _tower_loss(rows: list, keys: tuple) -> float:
    """HP lost by the given towers between the first and last reading with numbers (a destroyed tower counts its last HP)."""
    lost = 0.0
    for k in keys:
        vals = [r["towers_abs"][k] for r in rows if (r.get("towers_abs") or {}).get(k) is not None]
        if vals:
            lost += max(0.0, max(vals[:5]) - vals[-1])
    return lost


def scorecard() -> list:
    events = _jsonl(STATE / "events.jsonl")
    timeline = _jsonl(STATE / "timeline.jsonl")
    units = _jsonl(STATE / "units.jsonl")
    execlog = _jsonl(STATE / "exec_log.jsonl")
    piles = _piles()

    starts = {(e["run"], e.get("match")): e for e in events if e.get("type") == "match_start"}
    ends = {(e["run"], e.get("match")): e for e in events if e.get("type") == "match_end"}
    tl = defaultdict(list)
    for r in timeline:
        tl[(r.get("run"), r.get("match"))].append(r)
    un = defaultdict(list)
    for r in units:
        un[(r.get("run"), r.get("match"))].append(r)
    batches = [r for r in execlog if r.get("event") == "batch" and r.get("plays")]
    ab = [r for r in execlog if r.get("event") == "engine_ab" and r.get("wall")]

    out = []
    for key, s in sorted(starts.items(), key=lambda kv: kv[1].get("wall", 0)):
        run, match = key
        e = ends.get(key)
        rows = sorted(tl.get(key, []), key=lambda r: r["t"])
        if not rows:
            continue
        dur = (e or {}).get("duration_s") or rows[-1]["t"]
        if dur < 20:
            continue                                        # aborted or misdetected matches
        name = f"{run}_m{match}"
        t0w = s.get("wall")
        el = [r["elixir"] for r in rows if r.get("elixir") is not None]
        my = [b for b in batches if t0w and t0w - 1 <= b["wall"] <= t0w + dur + 2]
        play_t = sorted(b["wall"] - t0w for b in my)
        plays = sum(len(b["plays"]) for b in my)
        rms = [p["reaction_ms"] for b in my for p in b["plays"] if isinstance(p.get("reaction_ms"), (int, float))]

        crossed, typed, seen = {}, set(), set()
        for r in un.get(key, []):
            for u in r.get("units") or []:
                if u.get("team") != "enemy" or u.get("track_id") is None:
                    continue
                tid = u["track_id"]
                seen.add(tid)
                if u.get("type"):
                    typed.add(tid)
                if u.get("y", 0) >= RIVER_Y and tid not in crossed:
                    crossed[tid] = r["t"]
        reacts = []
        for tc in crossed.values():
            nxt = [x for x in play_t if x >= tc]
            if nxt and nxt[0] - tc < 20:
                reacts.append(nxt[0] - tc)

        result = piles.get(name)
        if result in (None, "unknown") and e:
            yc = e.get("you_crowns")
            result = "loss?" if yc == 0 and dur < 175 else (result or "?")
        eng = [r["engine"] for r in ab if t0w and t0w - 5 <= r["wall"] <= t0w + dur + 2]
        out.append({
            "match": name, "result": result or "?", "engine": eng[-1] if eng else None, "dur_s": round(dur), "plays": plays,
            "elx_mean": round(st.mean(el), 1) if el else None,
            "broke_pct": round(100 * sum(x <= 3.0 for x in el) / len(el)) if el else None,
            "capped_pct": round(100 * sum(x >= 9.8 for x in el) / len(el)) if el else None,
            "react_s": round(st.median(reacts), 2) if reacts else None,
            "react_ms": round(st.median(rms)) if rms else None,
            "our_lost": round(_tower_loss(rows, ("your_left", "your_right", "your_king"))),
            "enemy_lost": round(_tower_loss(rows, ("enemy_left", "enemy_right", "enemy_king"))),
            "typed_pct": round(100 * len(typed) / len(seen)) if seen else None,
        })
    return out


def trend(cards: list, n: int = 5) -> dict:
    """Mean of each metric over the first n and the last n matches, so 'are we improving' has an answer."""
    def mean(rows, k):
        v = [r[k] for r in rows if isinstance(r.get(k), (int, float))]
        return round(st.mean(v), 2) if v else None
    keys = ("react_s", "broke_pct", "capped_pct", "elx_mean", "our_lost", "enemy_lost", "typed_pct")
    first, last = cards[:n], cards[-n:]
    wins = lambda rows: sum(1 for r in rows if str(r["result"]).startswith("win"))
    return {"first": {k: mean(first, k) for k in keys} | {"wins": wins(first), "n": len(first)},
            "last": {k: mean(last, k) for k in keys} | {"wins": wins(last), "n": len(last)}}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    cards = scorecard()
    cols = ["match", "result", "engine", "dur_s", "plays", "elx_mean", "broke_pct", "capped_pct", "react_s", "react_ms",
            "our_lost", "enemy_lost", "typed_pct"]
    print("  ".join(f"{c:>10}" if c != "match" else f"{c:<22}" for c in cols))
    for r in cards:
        print("  ".join(f"{str(r.get(c)):>10}" if c != "match" else f"{r[c]:<22}" for c in cols))
    for eng in ("planner", "advise"):
        rs = [r for r in cards if r.get("engine") == eng]
        if rs:
            w = sum(str(r["result"]).startswith("win") for r in rs)
            lo = sum(str(r["result"]).startswith("loss") for r in rs)
            print(f"A/B {eng:<8} {len(rs)} matches: {w} wins, {lo} losses, {len(rs) - w - lo} unknown")
    t = trend(cards)
    print("\ntrend (first 5 vs last 5 matches):")
    for k in t["first"]:
        print(f"  {k:<11} {t['first'][k]!s:>8} -> {t['last'][k]!s:>8}")
    if a.json:
        (STATE / "scorecard.json").write_text(json.dumps({"matches": cards[-15:], "trend": t}, indent=1), encoding="utf-8")
        print("wrote state/scorecard.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
