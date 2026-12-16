"""Propose corrected results for the matches archived as "unknown" (offline, read-only unless --apply).

    python tools/fix_results.py                       # report only: writes state/fix_results_report.{json,txt}
    python tools/fix_results.py --validate            # also: how often do the rules agree with trusted piles
    python tools/fix_results.py --min-confidence low  # include weak proposals in what --apply would move
    python tools/fix_results.py --apply               # MOVE matches whose proposal reaches --min-confidence (default medium)

Evidence, strongest first (a proposal carries the source of the first rule that decided it):
  banner  result_hint / crown banners re-read from the saved end frames (archive.decide_result)       confidence high
  tower   princess towers destroyed vs the most the other side can hold, with the king-risk limit
          tightened from 0.15 to KING_RISK (0.06)                                                     confidence medium
  king    one king bar at or under KING_RISK at the end while the other king is healthy (> KING_OK) or never read:
          that king died, the other side has three crowns. Not used when the other side already holds 2+ crowns
          (a timer end could still decide it).                                                        confidence medium
  clock   the game clock passed regulation (>= REGULATION_S) and the destroyed-princess counts differ     confidence low
Never decided: matches shorter than MIN_PLAYED_S, matches without tower readings, equal crowns, both kings low,
conflicting rules. They stay "unknown" with the reason in the report.

Why the king limit changed: among the trusted piles (result hint / crown banner) the 4 losses with a king reading
all ended with our king bar at <= 0.041, and the lowest king bar of any trusted win was 0.05 (its enemy king was at 0.0).
So 0.15 (archive.KING_RISK_HP) leaves matches unknown that 0.06 can decide. The sample is small: --validate prints
how often the timeline-only rules agree with the archive on win/loss piles; "inferred" rows are not independent.

--apply: for each moved match the old summary.json is copied to state/backups/<stamp>-fix_results/<name>_summary.json,
summary.json gets result / pile / result_source "fix_results:<rule>" / result_confidence, the old values under
"result_before", and the folder moves from matches/unknown to matches/<result>. Then the index is rebuilt.
Nothing is written to matches/ without --apply.
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
import time
from pathlib import Path
from typing import Any, Optional

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from clash_recorder import archive  # noqa: E402

KING_RISK = 0.06
KING_OK = 0.30
REGULATION_S = 175.0
RANK = {"none": 0, "low": 1, "medium": 2, "high": 3}
TRUSTED_SOURCES = {"match_end.result_hint", "crown_banner_3", "crown_banner_end", "crown_banner_enemy_3", "confetti"}
FRAMES = ("last_hud", "after_first", "after_2s", "after_grace")


def _read_jsonl(path: Path) -> list[dict]:
    out: list[dict] = []
    try:
        with path.open("r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line:
                    try:
                        out.append(json.loads(line))
                    except ValueError:
                        pass
    except OSError:
        pass
    return out


def last_king(timeline: list[dict], key: str) -> Optional[float]:
    vals = [r["towers"][key] for r in timeline
            if isinstance(r.get("towers"), dict) and isinstance(r["towers"].get(key), (int, float))]
    return vals[-1] if vals else None


def tower_bounds(timeline: list[dict], king_risk: float = KING_RISK) -> dict[str, Any]:
    """archive.tower_crowns with the king-risk limit swapped for this call only."""
    old = archive.KING_RISK_HP
    archive.KING_RISK_HP = king_risk
    try:
        return archive.tower_crowns(timeline)
    finally:
        archive.KING_RISK_HP = old


def propose(summary: dict, timeline: list[dict], end: dict, seen: Optional[dict] = None,
            use_banner: bool = True) -> dict[str, Any]:
    """{"result", "confidence", "rule", "evidence": [str], "notes": [str]} for one match. Pure function."""
    ev: list[str] = []
    out: dict[str, Any] = {"result": "unknown", "confidence": "none", "rule": None, "evidence": ev, "notes": []}
    dur = summary.get("duration_s")
    if isinstance(dur, (int, float)) and dur < archive.MIN_PLAYED_S:
        out["notes"].append(f"lasted {dur}s: too short")
        return out
    if not timeline or not any(isinstance(r.get("towers"), dict) for r in timeline):
        out["notes"].append("no tower readings")
        # the banner may still say something
    seen = seen if use_banner else None
    end = end if use_banner else {k: v for k, v in end.items() if k not in ("result_hint", "you_crowns")}

    # 1. banners / hint, then towers with the tighter king limit
    old = archive.KING_RISK_HP
    archive.KING_RISK_HP = KING_RISK
    try:
        dec = archive.decide_result(end, timeline, (seen or {}).get("you_popup"), dur, seen)
    finally:
        archive.KING_RISK_HP = old
    if dec["result"] in ("win", "loss", "draw"):
        banner = dec["source"] != "tower_hp_inferred"
        out.update(result=dec["result"], confidence="high" if banner else "medium",
                   rule="banner" if banner else "tower")
        ev.append(f"{dec['source']}: crowns {dec['crowns']}")
        return out
    out["notes"].extend(n for n in dec["notes"] if "king last seen" not in n)

    if not any(isinstance(r.get("towers"), dict) for r in timeline):
        return out
    t = tower_bounds(timeline)
    yk, ek = last_king(timeline, "your_king"), last_king(timeline, "enemy_king")
    you_low = yk is not None and yk <= KING_RISK
    en_low = ek is not None and ek <= KING_RISK
    you_ok = yk is None or yk > KING_OK
    en_ok = ek is None or ek > KING_OK

    # 2. a king bar that ran out
    if you_low and en_ok and t["you_lo"] <= 1:
        out.update(result="loss", confidence="medium", rule="king")
        ev.append(f"our king bar ended at {yk}, enemy king {ek}")
        return out
    if en_low and you_ok and t["opp_lo"] <= 1:
        out.update(result="win", confidence="medium", rule="king")
        ev.append(f"enemy king bar ended at {ek}, our king {yk}")
        return out
    if you_low and en_low:
        out["notes"].append(f"both kings low (yours {yk}, theirs {ek})")
        return out

    # 3. timer end with unequal destroyed princess towers
    gt = [r["game_t"] for r in timeline if isinstance(r.get("game_t"), (int, float))]
    clock = gt[-1] if gt else None
    if clock is not None and clock >= REGULATION_S and t["you_lo"] != t["opp_lo"] and not (you_low or en_low):
        res = "win" if t["you_lo"] > t["opp_lo"] else "loss"
        out.update(result=res, confidence="low", rule="clock")
        ev.append(f"game clock {clock:.0f}s, princess towers destroyed: ours-took {t['opp_lo']} theirs-took {t['you_lo']}")
        return out
    out["notes"].append(f"crowns {t['you_lo']}-{t['opp_lo']} at clock {clock}, kings {yk}/{ek}: not decisive")
    return out


def load_match(mdir: Path, cfg: Optional[dict]) -> tuple[dict, list[dict], dict, dict]:
    summary = json.loads((mdir / "summary.json").read_text(encoding="utf-8"))
    timeline = _read_jsonl(mdir / "timeline.jsonl")
    events = _read_jsonl(mdir / "events.jsonl")
    end = next((e for e in reversed(events) if e.get("type") == "match_end"), {})
    frames = [(s, mdir / f"{s}.jpg") for s in archive.FRAME_ORDER if (mdir / f"{s}.jpg").exists()]
    seen = archive._read_frames(frames, cfg) if cfg else {"you_popup": None, "enemy_popup": None,
                                                           "enemy_score_3": False, "end": None}
    return summary, timeline, end, seen


def run(matches_dir: Path, cfg: Optional[dict]) -> list[dict]:
    rows = []
    for mdir in sorted((matches_dir / "unknown").glob("*/")):
        if not (mdir / "summary.json").exists():
            continue
        summary, timeline, end, seen = load_match(mdir, cfg)
        p = propose(summary, timeline, end, seen)
        rows.append({"name": summary.get("name", mdir.name), "duration_s": summary.get("duration_s"),
                     "proposal": p["result"], "confidence": p["confidence"], "rule": p["rule"],
                     "evidence": p["evidence"], "notes": p["notes"]})
    # win / loss matches that were only inferred from the tower bars and whose end screen shows the other side's confetti
    for pile in ("win", "loss") if cfg else ():
        for mdir in sorted((matches_dir / pile).glob("*/")):
            try:
                s = json.loads((mdir / "summary.json").read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if str(s.get("result_source")) not in ("tower_hp_inferred", "fix_results:tower", "fix_results:king", "fix_results:clock"):
                continue
            c = load_match(mdir, cfg)[3].get("confetti")
            if c and c != pile:
                rows.append({"name": s.get("name", mdir.name), "duration_s": s.get("duration_s"), "pile": pile, "proposal": c,
                             "confidence": "high", "rule": "confetti", "evidence": [f"confetti: {c}, filed as {pile}"], "notes": []})
    return rows


def validate(matches_dir: Path) -> dict[str, Any]:
    """Run the timeline-only rules (no banner, no hint) on archived win/loss matches and count agreement.
    "trusted" = the archive result came from a hint or a crown banner; "inferred" = from tower bars (not independent)."""
    stats: dict[str, dict[str, int]] = {}
    for pile in ("win", "loss"):
        for mdir in sorted((matches_dir / pile).glob("*/")):
            if not (mdir / "summary.json").exists():
                continue
            summary = json.loads((mdir / "summary.json").read_text(encoding="utf-8"))
            timeline = _read_jsonl(mdir / "timeline.jsonl")
            p = propose(summary, timeline, {}, None, use_banner=False)
            grp = "trusted" if summary.get("result_source") in TRUSTED_SOURCES else "inferred"
            key = f"{grp}/{p['rule'] or 'undecided'}"
            s = stats.setdefault(key, {"agree": 0, "disagree": 0, "n": 0})
            s["n"] += 1
            if p["result"] != "unknown":
                s["agree" if p["result"] == pile else "disagree"] += 1
    return stats


def report_text(rows: list[dict]) -> str:
    n = len(rows)
    by: dict[str, int] = {}
    for r in rows:
        k = f"{r['proposal']}/{r['confidence']}"
        by[k] = by.get(k, 0) + 1
    lines = [f"unknown matches: {n}", "proposals: " + ", ".join(f"{k} {v}" for k, v in sorted(by.items())), ""]
    for r in rows:
        why = "; ".join(r["evidence"] or r["notes"])
        lines.append(f"{r['name']:28} {r['duration_s'] or 0:7.1f}s  {r['proposal']:7} {r['confidence']:6} {r['rule'] or '-':6} {why}")
    return "\n".join(lines) + "\n"


def apply(rows: list[dict], matches_dir: Path, state_dir: Path, min_conf: str) -> list[str]:
    stamp = time.strftime("%Y%m%d-%H%M%S")
    bdir = state_dir / "backups" / f"{stamp}-fix_results"
    moved: list[str] = []
    for r in rows:
        if r["proposal"] not in ("win", "loss") or RANK[r["confidence"]] < RANK[min_conf]:
            continue
        src = matches_dir / r.get("pile", "unknown") / r["name"]
        if not (src / "summary.json").exists():
            continue
        bdir.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src / "summary.json", bdir / f"{r['name']}_summary.json")
        s = json.loads((src / "summary.json").read_text(encoding="utf-8"))
        s["result_before"] = {"result": s.get("result"), "pile": s.get("pile"), "source": s.get("result_source"),
                              "confidence": s.get("result_confidence")}
        s.update(result=r["proposal"], pile=r["proposal"], result_source=f"fix_results:{r['rule']}",
                 result_confidence=r["confidence"])
        s["result_notes"] = list(s.get("result_notes") or []) + r["evidence"]
        (src / "summary.json").write_text(json.dumps(s, indent=2), encoding="utf-8")
        dest = matches_dir / r["proposal"] / r["name"]
        dest.parent.mkdir(parents=True, exist_ok=True)
        if dest.exists():
            continue
        shutil.move(str(src), str(dest))
        moved.append(r["name"])
    if moved:
        archive.rebuild_index(state_dir)
    return moved


def main(argv: Optional[list[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--state", type=Path, default=ROOT / "state")
    ap.add_argument("--report", type=Path, default=None, help="report path stem (default state/fix_results_report)")
    ap.add_argument("--validate", action="store_true")
    ap.add_argument("--apply", action="store_true", help="move/edit archives (default: report only)")
    ap.add_argument("--min-confidence", choices=("low", "medium", "high"), default="medium")
    ap.add_argument("--no-frames", action="store_true", help="skip re-reading the saved end frames (faster)")
    a = ap.parse_args(argv)
    matches_dir = a.state / "matches"
    cfg = None
    if not a.no_frames:
        from clash_recorder.analyze import load_config
        cfg = load_config(ROOT / "config.json")
    rows = run(matches_dir, cfg)
    stem = a.report or (a.state / "fix_results_report")
    result: dict[str, Any] = {"rows": rows}
    if a.validate:
        result["validation"] = validate(matches_dir)
    stem.with_suffix(".json").write_text(json.dumps(result, indent=1), encoding="utf-8")
    text = report_text(rows)
    if a.validate:
        text += "\nvalidation (timeline-only rules on archived piles; agree = same result as the archive):\n"
        for k, s in sorted(result["validation"].items()):
            text += f"  {k:22} n={s['n']:4} agree={s['agree']:4} disagree={s['disagree']:3}\n"
    stem.with_suffix(".txt").write_text(text, encoding="utf-8")
    print(text.split("\n\n")[0])
    print(f"report: {stem.with_suffix('.txt')}")
    if a.apply:
        moved = apply(rows, matches_dir, a.state, a.min_confidence)
        print(f"applied: moved {len(moved)} matches")
    else:
        print("dry run: nothing under matches/ was changed (use --apply to move)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
