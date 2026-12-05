"""Post-match summary from events.jsonl + timeline.jsonl. Pure functions.

A real card play is an elixir drop. A card that leaves its slot but is returned without an
elixir drop (picked up, dropped on an illegal tile) is not a play. The bar updates up to
about a second after the card leaves the slot, so each drop is attributed to the latest
card_played/slot-empty event shortly before it.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Optional

CAP = 9.8            # the live bar reads about 9.93 when full
MIN_DROP = 0.8       # smallest card costs 1; regeneration is only ~0.1 per sample
MERGE_S = 0.7        # one play can span several samples while the bar animates
ATTRIBUTE_BACK_S = 3.5
ATTRIBUTE_FWD_S = 0.3


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    out = []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        if not line.strip():
            continue
        try:
            out.append(json.loads(line))
        except json.JSONDecodeError:
            continue  # the recorder may be mid-write on the last line
    return out


def find_drops(tl: list[dict]) -> list[dict[str, float]]:
    """Elixir drops of at least MIN_DROP, merged when they are within MERGE_S of each other."""
    pts = [(r["t"], r["elixir"]) for r in tl if r.get("elixir") is not None]
    drops: list[dict[str, float]] = []
    for (t0, e0), (t1, e1) in zip(pts, pts[1:]):
        d = e0 - e1
        if d < 0.3:
            continue
        if drops and t1 - drops[-1]["t_end"] <= MERGE_S:
            drops[-1]["size"] += d
            drops[-1]["t_end"] = t1
            drops[-1]["after"] = e1
        else:
            drops.append({"t": t1, "t_end": t1, "size": d, "before": e0, "after": e1})
    return [d for d in drops if d["size"] >= MIN_DROP]


DESTROY_MIN_SAMPLES = 5   # a bar missing for ~1.25 s; one or two blank samples are animation flicker
MEDIAN_WINDOW = 5


def smooth_tower_series(series: list[Optional[float]]) -> list[Optional[float]]:
    """Median-filter the readings, then forbid health from rising (towers do not heal).

    Raw readings jitter by up to ~0.1 when a sprite overlaps the bar and go blank for a sample
    or two while hit effects or the crown animation cover it.
    """
    out: list[Optional[float]] = []
    half = MEDIAN_WINDOW // 2
    for i in range(len(series)):
        win = [v for v in series[max(0, i - half): i + half + 1] if v is not None]
        none_count = (min(len(series), i + half + 1) - max(0, i - half)) - len(win)
        if not win or none_count > len(win):
            out.append(None)
        else:
            win.sort()
            out.append(win[len(win) // 2])
    lowest = 1.0
    mono: list[Optional[float]] = []
    for v in out:
        if v is None:
            mono.append(None)
        else:
            lowest = min(lowest, v)
            mono.append(lowest)
    return mono


def tower_events(tl: list[dict]) -> list[dict[str, Any]]:
    """First hit and destruction per princess tower, from the smoothed series.

    A tower is destroyed when its bar has been seen and then stays missing for
    DESTROY_MIN_SAMPLES samples in a row (or until the match ends).
    """
    out: list[dict[str, Any]] = []
    names = sorted({n for r in tl for n in (r.get("towers") or {})})
    for name in names:
        raw = [(r.get("towers") or {}).get(name) for r in tl]
        sm = smooth_tower_series(raw)
        peak = 0.0
        hit = False
        seen = False
        i = 0
        while i < len(sm):
            v = sm[i]
            if v is not None:
                seen = True
                peak = max(peak, v)
                if not hit and v < peak - 0.04:
                    hit = True
                    out.append({"t": tl[i]["t"], "tower": name, "event": "first_hit", "fraction": round(v, 3)})
                i += 1
                continue
            j = i
            while j < len(sm) and sm[j] is None:
                j += 1
            run = j - i
            if seen and (run >= DESTROY_MIN_SAMPLES or (j == len(sm) and run >= 3)):
                out.append({"t": tl[i]["t"], "tower": name, "event": "destroyed"})
                break
            i = j
    out.sort(key=lambda e: e["t"])
    return out


def summarize_match(events: list[dict], timeline: list[dict], match: int, run: str = "") -> dict[str, Any]:
    tl = [r for r in timeline if r["match"] == match and r.get("run", "") == run]
    leaves = [e for e in events if e.get("match") == match and e.get("run", "") == run
              and e["type"] == "card_played"]
    plays = []
    for d in find_drops(tl):
        cands = [e for e in leaves if d["t"] - ATTRIBUTE_BACK_S <= e["t"] <= d["t"] + ATTRIBUTE_FWD_S]
        src = max(cands, key=lambda e: e["t"]) if cands else None
        plays.append({
            "t": round(d["t"], 2),
            "slot": src["slot"] if src else None,
            "card": src.get("card") if src else None,
            "elixir_before": round(d["before"], 1),
            "elixir_after": round(d["after"], 1),
            "elixir_drop": round(d["size"], 1),
        })
    dt = [tl[i + 1]["t"] - tl[i]["t"] for i in range(len(tl) - 1)]
    step = sorted(dt)[len(dt) // 2] if dt else 0.0
    at_cap = sum(step for r in tl if r.get("elixir") is not None and r["elixir"] >= CAP)
    first: Optional[float] = plays[0]["t"] if plays else None
    end = next((e for e in events if e.get("match") == match and e.get("run", "") == run
                and e["type"] == "match_end"), {})
    return {
        "run": run,
        "match": match,
        "duration_s": round(tl[-1]["t"], 1) if tl else 0.0,
        "play_count": len(plays),
        "plays": plays,
        "seconds_at_full_elixir": round(at_cap, 1),
        "first_play_t": first,
        "cancelled_pickups": max(0, len(leaves) - len(plays)),
        "tower_events": tower_events(tl),
        "you_crowns": end.get("you_crowns"),
        "result_hint": end.get("result_hint"),
        "end_frames": end.get("end_frames", []),
    }


def summarize_all(events: list[dict], timeline: list[dict]) -> list[dict[str, Any]]:
    keys = sorted({(r.get("run", ""), r["match"]) for r in timeline})
    return [summarize_match(events, timeline, m, run) for run, m in keys]
