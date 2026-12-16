"""Sort every recorded match into pile folders: state/matches/{win,loss,draw,unknown}/<run>_m<N>/.

Each match folder holds the match's slices of events/timeline/units (jsonl), up to MAX_FRAMES end frames
(last_hud, after_first, after_2s, after_grace, copied from state/ends/), and summary.json. state/matches/index.jsonl
has one line per archived match (rebuilt from the summaries on every call, so it never drifts).

How the result is decided (first rule that applies wins; anything else is "unknown", never a guess):
  1. match_end.result_hint, when it names a result (win / loss / draw / three_crown_win / three_crown_loss).
  2. Crown banner (match_end.you_crowns, plus result.read_banner re-read on every saved end frame when a config is
     given; recorded and re-read values are combined, the larger count of each kind wins):
       - our pop-up showing 3 crowns -> win (crown_banner_3);
       - the "Enemy" pop-up showing 3 pink crowns -> loss (crown_banner_enemy_3), but ONLY when the right-hand score
         badge also reads enemy = 3 on some frame (the pop-up icons appear before the score and have been seen with
         the wrong count while animating, so the icons alone are not trusted for the enemy; a covered/unreadable
         score leaves the match unknown);
       - the settled VS end screen (all six crown slots lit or empty) with more crowns for one side -> win / loss
         (crown_banner_end); equal crowns stay unknown.
     If these contradict each other the match stays unknown. Banner values 0-2 from the pop-up are only a lower bound
     on a team's crowns, never a result by itself.
  3. Tower HP bars from the timeline (INFERRED, unverified in live play): a princess tower that was read at some
     point and is missing from the last TOWER_GONE_SAMPLES samples counts as destroyed. A king bar that is
     missing is NOT read as destroyed (the bar only shows after damage). We call a win only when our crowns
     (lower bound) exceed the most the opponent can have, and a loss symmetrically. Equal crowns are never turned
     into a draw: overtime tie-breaks by tower HP cannot be seen here, so those stay unknown unless rule 1 says draw.
     If a king was last seen below KING_RISK_HP the other side may have 3 crowns, so that bound widens to 3.
Matches shorter than MIN_PLAYED_S are never given a tower-based result.
"""
from __future__ import annotations

import json
import shutil
from collections import Counter
from pathlib import Path
from typing import Any, Optional

PILES = ("win", "loss", "draw", "unknown")
MAX_FRAMES = 6
FRAME_ORDER = ("last_hud", "after_first", "after_2s", "after_grace")
TOWER_GONE_SAMPLES = 3
KING_RISK_HP = 0.15
MIN_PLAYED_S = 20.0
CAP_ELIXIR = 9.5
HINTS = {"win": "win", "three_crown_win": "win", "loss": "loss", "lose": "loss", "three_crown_loss": "loss",
         "draw": "draw"}
OUR_TOWERS = ("your_left", "your_right")
THEIR_TOWERS = ("enemy_left", "enemy_right")


def _read_jsonl(path: Path) -> list[dict]:
    out: list[dict] = []
    if not path.exists():
        return out
    with path.open(encoding="utf-8", errors="replace") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
            except ValueError:
                continue
            if isinstance(obj, dict):
                out.append(obj)
    return out


TAIL_CHUNK = 4 * 1024 * 1024


def _read_match_tail(path: Path, run: str, match: int) -> list[dict]:
    """The records of one match, read from the END of an append-only .jsonl (2026-12-05: the overnight run 213230 had 500 MB of timeline +
    units; reading them whole after every match blocked the recorder 20+ s and the next match was joined 13-23 s late). Reads backwards in
    chunks and stops at the first record of an earlier match or another run."""
    out: list[dict] = []
    if not path.exists():
        return out
    with path.open("rb") as f:
        f.seek(0, 2)
        pos, carry, done = f.tell(), b"", False
        while pos > 0 and not done:
            n = min(TAIL_CHUNK, pos)
            pos -= n
            f.seek(pos)
            buf = f.read(n) + carry
            lines = buf.split(b"\n")
            if pos > 0:
                carry, lines = lines[0], lines[1:]          # the first piece may be half a line: keep it for the next chunk
            else:
                carry = b""
            for raw in reversed(lines):
                raw = raw.strip()
                if not raw:
                    continue
                try:
                    obj = json.loads(raw.decode("utf-8", "replace"))
                except ValueError:
                    continue
                if not isinstance(obj, dict):
                    continue
                if _is_match(obj, run, match):
                    out.append(obj)
                    continue
                r, m = obj.get("run"), obj.get("match")
                # an earlier match of this run always ends the search; another run's line only once ours were found (a restarted
                # recorder appends its own run after them)
                if (r == run and isinstance(m, int) and m < match) or (out and r is not None and r != run):
                    done = True
                    break
    out.reverse()
    return out


def _read_tail_bytes(path: Path, nbytes: int) -> list[dict]:
    """The last `nbytes` of a .jsonl (exec_log: one match is about 80 kB)."""
    out: list[dict] = []
    if not path.exists():
        return out
    with path.open("rb") as f:
        f.seek(0, 2)
        size = f.tell()
        f.seek(max(0, size - nbytes))
        lines = f.read().split(b"\n")
    for raw in lines[1 if size > nbytes else 0:]:
        try:
            obj = json.loads(raw.decode("utf-8", "replace"))
        except ValueError:
            continue
        if isinstance(obj, dict):
            out.append(obj)
    return out


def _is_match(rec: dict, run: str, match: int) -> bool:
    return rec.get("run") == run and rec.get("match") == match


def _alive(v) -> bool:
    return isinstance(v, (int, float)) and v > 0.0


def tower_crowns(timeline: list[dict]) -> dict[str, Any]:
    """Crown bounds from the HP bars (inferred): you_lo/you_hi are crowns we earned, opp_lo/opp_hi theirs."""
    notes: list[str] = []
    samples = [r["towers"] for r in timeline if isinstance(r.get("towers"), dict)]
    if not samples:
        return {"you_lo": 0, "you_hi": 3, "opp_lo": 0, "opp_hi": 3, "notes": ["no tower samples"]}
    tail = samples[-TOWER_GONE_SAMPLES:]

    def lost_by(keys, king_key):
        """(princess towers confirmed destroyed, most crowns the attacker could hold) for one side."""
        destroyed = alive = 0
        for k in keys:
            seen = any(_alive(s.get(k)) for s in samples)
            gone = len(tail) >= TOWER_GONE_SAMPLES and not any(_alive(s.get(k)) for s in tail)
            if seen and gone:
                destroyed += 1
            elif _alive(tail[-1].get(k)):
                alive += 1
        hi = len(keys) - alive
        king = [s[king_key] for s in samples if isinstance(s.get(king_key), (int, float))]
        if king and king[-1] < KING_RISK_HP:
            hi = 3
            notes.append(f"{king_key} last seen at {king[-1]}: three crowns not ruled out")
        return destroyed, hi

    you_lo, you_hi = lost_by(THEIR_TOWERS, "enemy_king")
    opp_lo, opp_hi = lost_by(OUR_TOWERS, "your_king")
    return {"you_lo": you_lo, "you_hi": you_hi, "opp_lo": opp_lo, "opp_hi": opp_hi, "notes": notes}


def decide_result(end: dict, timeline: list[dict], banner_crowns: Optional[int] = None,
                  duration: Optional[float] = None, banner: Optional[dict] = None) -> dict:
    """Result with its source. result is one of win/loss/draw/unknown.
    `banner` (optional, from _read_frames): enemy_popup (max enemy crowns in the pop-up), enemy_score_3 (a frame's
    enemy score badge read 3), end ((you, enemy) crowns from the settled VS screen, or None)."""
    ev = banner or {}
    hint = HINTS.get(str(end.get("result_hint") or "").lower())
    banner = end.get("you_crowns") if isinstance(end.get("you_crowns"), int) else None
    if isinstance(banner_crowns, int):
        banner = max(banner, banner_crowns) if banner is not None else banner_crowns
    t = tower_crowns(timeline)
    you_lo = max(t["you_lo"], banner or 0)
    banner_calls: list[tuple[str, str, dict]] = []
    if banner == 3:
        banner_calls.append(("win", "crown_banner_3", {"you_max": 3}))
    if ev.get("enemy_popup") == 3 and ev.get("enemy_score_3"):
        banner_calls.append(("loss", "crown_banner_enemy_3", {"opponent_min": 3, "opponent_max": 3}))
    if ev.get("end"):
        y, e = ev["end"]
        if y > e:
            banner_calls.append(("win", "crown_banner_end", {"you_min": y, "you_max": y, "opponent_min": e, "opponent_max": e}))
        elif e > y:
            banner_calls.append(("loss", "crown_banner_end", {"you_min": y, "you_max": y, "opponent_min": e, "opponent_max": e}))
    if ev.get("confetti"):
        banner_calls.append((ev["confetti"], "confetti", {}))
    out: dict[str, Any] = {"result": "unknown", "source": None, "confidence": None,
                           "crowns": {"you_banner": banner, "opponent_banner": ev.get("enemy_popup"),
                                      "you_min": you_lo, "you_max": t["you_hi"],
                                      "opponent_min": t["opp_lo"], "opponent_max": t["opp_hi"]},
                           "notes": list(t["notes"])}
    if hint:
        out.update(result=hint, source="match_end.result_hint", confidence="recorded")
    elif banner_calls:
        calls = {c[0] for c in banner_calls}
        if len(calls) > 1:
            out["notes"].append("banner readings conflict: " + ", ".join(f"{r} by {s}" for r, s, _ in banner_calls))
        else:
            r, s, upd = banner_calls[0]
            out.update(result=r, source=s, confidence="read_from_screen")
            out["crowns"].update(upd)
    elif duration is not None and duration < MIN_PLAYED_S:
        out["notes"].append(f"match lasted {duration}s: too short to infer a result")
    elif not timeline:
        out["notes"].append("no timeline for this match")
    elif you_lo > t["opp_hi"]:
        out.update(result="win", source="tower_hp_inferred", confidence="inferred")
    elif t["opp_lo"] > t["you_hi"]:
        out.update(result="loss", source="tower_hp_inferred", confidence="inferred")
    else:
        out["notes"].append("tower bars do not separate the two sides")
    return out


def elixir_stats(timeline: list[dict]) -> dict:
    vals = [r["elixir"] for r in timeline if isinstance(r.get("elixir"), (int, float))]
    if not vals:
        return {"samples": 0}
    return {"samples": len(vals), "mean": round(sum(vals) / len(vals), 2), "min": round(min(vals), 2),
            "max": round(max(vals), 2), "pct_at_cap": round(100 * sum(v >= CAP_ELIXIR for v in vals) / len(vals), 1)}


def executor_plays(exec_log: list[dict], wall0: Optional[float], wall1: Optional[float]) -> dict:
    """Executor batches (state/exec_log.jsonl) whose wall time falls inside the match."""
    if wall0 is None or wall1 is None:
        return {"batches": 0, "plays": 0, "note": "no wall-clock window for this match"}
    cards: Counter = Counter()
    batches = dry = 0
    for r in exec_log:
        w = r.get("wall")
        if r.get("event") != "batch" or not isinstance(w, (int, float)) or not wall0 <= w <= wall1:
            continue
        batches += 1
        dry += bool(r.get("dry_run"))
        for p in r.get("plays") or []:
            cards[p.get("card") or "unknown"] += 1
    return {"batches": batches, "dry_run_batches": dry, "plays": sum(cards.values()), "cards": dict(cards)}


def _pick_frames(ends_dir: Path, run: str, match: int) -> list[tuple[str, Path]]:
    found = [(s, ends_dir / f"{run}_m{match}_{s}.jpg") for s in FRAME_ORDER]
    return [(s, p) for s, p in found if p.exists()][:MAX_FRAMES]


def confetti(bgr) -> Optional[str]:
    """"win" / "loss" from the confetti on the VS screen after a match (blue = we won, red = we lost), None on any other picture or when no
    confetti is in the air. 2026-12-15: agreed with all 41 archived matches whose result the game itself showed and with 126 of the 130
    inferred from the tower bars; on the other 4 the picture proves the bars wrong. The bars cannot see a destroyed king tower, so every
    0-3 loss used to end up "unknown"."""
    import cv2
    hsv = cv2.cvtColor(cv2.resize(bgr, (524, 868), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2HSV)

    def share(box, lo, hi):
        x0, y0, x1, y1 = box
        return float(cv2.inRange(hsv[y0:y1, x0:x1], lo, hi).mean()) / 255.0
    # the red and the blue name ribbon prove the VS screen
    if share((130, 368, 440, 428), (160, 150, 90), (179, 255, 255)) < 0.6 or share((130, 595, 440, 660), (98, 130, 110), (118, 255, 255)) < 0.6:
        return None
    sky = (120, 170, 460, 325)
    blue, red = share(sky, (92, 120, 150), (130, 255, 255)), share(sky, (160, 150, 150), (179, 255, 255))
    if abs(blue - red) < 0.003:
        return None
    return "win" if blue > red else "loss"


def _read_frames(frames: list[tuple[str, Path]], cfg: Optional[dict]) -> dict:
    """Crown readings over the saved end frames: you_popup / enemy_popup (max pop-up crowns), enemy_score_3 (any
    frame's enemy score badge reads 3), end ((you, enemy) from the settled VS screen, last one seen) or None."""
    out: dict[str, Any] = {"you_popup": None, "enemy_popup": None, "enemy_score_3": False, "end": None, "confetti": None}
    if not cfg or "result" not in cfg:
        return out
    try:
        import cv2
        from .result import read_banner
    except Exception:
        return out
    for suffix, p in frames:
        if suffix == "last_hud":
            continue  # still the battle HUD
        img = cv2.imread(str(p))
        if img is None:
            continue
        out["confetti"] = out["confetti"] or confetti(img)
        r = read_banner(img, cfg)
        if r["kind"] == "end":
            out["end"] = (r["you"], r["enemy"])
        elif r["kind"] == "popup":
            for k, v in (("you_popup", r["you"]), ("enemy_popup", r["enemy"])):
                if v is not None:
                    out[k] = max(out[k] or 0, v)
        out["enemy_score_3"] = out["enemy_score_3"] or r["score_enemy"] == 3
    return out


# 2026-12-07: late naming of opponent plays in the archived events. An enemy_deploy is written the moment the opponent model charges
# it, often while the troop is still under its deploy clock and unnamed; opponent._retype names it a few seconds later in memory only,
# so the log kept card None (last 40 matches: 427 of 635 deploys unnamed). Here the troops born at the play (badge first seen within
# LATE_BORN_S of t + BADGE_DELAY_S, within LATE_PX) vote with the names the recorder published for them in the next LATE_WINDOW_S;
# a name with >= LATE_VOTES non-stale sightings fills card / types (the event keeps card_live None and gets named_late True).
# Measured on the last 40 archived matches: 266 of the 427 unnamed deploys named (unnamed 67 % -> 25 %); on deploys that were named
# live the same rule gave a name for 170 and agreed with the live name on 153 (90 %).
LATE_BADGE_DELAY_S = 1.0
LATE_BORN_S = 1.0
LATE_PX = 60.0
LATE_WINDOW_S = 8.0
LATE_VOTES = 2
LATE_DUP_S = 3.0


def backfill_deploy_names(events: list[dict], units: list[dict]) -> int:
    """Fill card / types of unnamed enemy_deploy events (in place) from the names their troops got later in units.jsonl rows.
    Idempotent; returns how many events were named."""
    tracks: dict = {}
    for r in units:
        t = r.get("t")
        if not isinstance(t, (int, float)):
            continue
        for u in r.get("units") or []:
            if u.get("team") != "enemy" or u.get("track_id") is None:
                continue
            tr = tracks.setdefault(u["track_id"], {"t0": t, "x0": u.get("x", 0.0), "y0": u.get("y", 0.0), "obs": []})
            if u.get("type") and not u.get("stale"):
                tr["obs"].append((t, u["type"]))
    deploys = [e for e in events if e.get("type") == "enemy_deploy" and isinstance(e.get("t"), (int, float))
               and isinstance(e.get("x"), (int, float)) and isinstance(e.get("y"), (int, float))]
    named = 0
    for e in deploys:
        if e.get("card") or e.get("named_late"):
            continue
        born = e["t"] + LATE_BADGE_DELAY_S
        votes: Counter = Counter()
        for tr in tracks.values():
            if abs(tr["t0"] - born) <= LATE_BORN_S and abs(tr["x0"] - e["x"]) <= LATE_PX and abs(tr["y0"] - e["y"]) <= LATE_PX:
                votes.update(ty for t, ty in tr["obs"] if t - tr["t0"] <= LATE_WINDOW_S)
        if not votes:
            continue
        name, n = votes.most_common(1)[0]
        if n < LATE_VOTES:
            continue
        if any(d is not e and d.get("card") == name and abs(d["t"] - e["t"]) <= LATE_DUP_S
               and abs(d["x"] - e["x"]) <= LATE_PX and abs(d["y"] - e["y"]) <= LATE_PX for d in deploys):
            continue                      # the units of a play that is already named (one card, two charges)
        e.update(card_live=e.get("card"), card=name, types=[name], named_late=True, late_votes=n)
        named += 1
    return named


def _write_jsonl(path: Path, recs: list[dict]) -> None:
    with path.open("w", encoding="utf-8") as f:
        for r in recs:
            f.write(json.dumps(r) + "\n")


def find_existing(matches_dir: Path, name: str) -> Optional[Path]:
    for pile in PILES:
        p = matches_dir / pile / name
        if p.is_dir():
            return p
    return None


def archive_match(state_dir: Path, run: str, match: int, cfg: Optional[dict] = None,
                  data: Optional[dict] = None) -> Optional[dict]:
    """Archive one match; returns its summary, or None when the match has no match_end yet.
    `data` (optional) holds pre-read lists to avoid re-reading files: events, timeline, units, exec_log."""
    state_dir = Path(state_dir)
    data = data or {}

    def get(key: str) -> list[dict]:
        if key not in data:
            return _read_match_tail(state_dir / f"{key}.jsonl", run, match)
        return [r for r in data[key] if _is_match(r, run, match)]

    events = get("events")
    start = next((r for r in events if r.get("type") == "match_start"), None)
    end = next((r for r in reversed(events) if r.get("type") == "match_end"), None)
    if end is None:
        return None
    timeline, units = get("timeline"), get("units")
    exec_log = data["exec_log"] if "exec_log" in data else _read_tail_bytes(state_dir / "exec_log.jsonl", 16 * 1024 * 1024)
    frames = _pick_frames(state_dir / "ends", run, match)
    seen = _read_frames(frames, cfg)
    res = decide_result(end, timeline, seen["you_popup"], end.get("duration_s"), seen)

    events = [dict(e) for e in events]          # the back-fill below must not change the caller's pre-read lists
    late = backfill_deploy_names(events, units)
    played = [e for e in events if e.get("type") == "card_played"]
    deploys = [e for e in events if e.get("type") == "enemy_deploy"]
    summary = {
        "run": run, "match": match, "name": f"{run}_m{match}", "pile": res["result"],
        "result": res["result"], "result_source": res["source"], "result_confidence": res["confidence"],
        "result_notes": res["notes"], "crowns": res["crowns"],
        "duration_s": end.get("duration_s"),
        "wall_start": (start or {}).get("wall"), "wall_end": end.get("wall"),
        "cards_played": dict(Counter(e["card"] for e in played if e.get("card"))),
        "cards_played_total": len(played),
        "cards_played_unnamed": sum(1 for e in played if not e.get("card")),
        "opponent_deploys": {"count": len(deploys), "units": sum(int(e.get("units") or 0) for e in deploys),
                             "assumed_cost_sum": sum(e.get("assumed_cost") or 0 for e in deploys)},
        "opponent_deploys_naming": {"named_late": late, "unnamed": sum(1 for e in deploys if not e.get("card"))},
        "our_elixir": elixir_stats(timeline),
        "executor": executor_plays(exec_log, (start or {}).get("wall"), end.get("wall")),
        "towers_at_end": end.get("towers_at_end") or (timeline[-1].get("towers") if timeline else None),
        "counts": {"events": len(events), "timeline": len(timeline), "units": len(units)},
        "frames": [f"{s}.jpg" for s, _ in frames],
    }

    matches_dir = state_dir / "matches"
    name = summary["name"]
    tmp = matches_dir / f".tmp_{name}"
    if tmp.exists():
        shutil.rmtree(tmp)
    tmp.mkdir(parents=True)
    _write_jsonl(tmp / "events.jsonl", events)
    _write_jsonl(tmp / "timeline.jsonl", timeline)
    _write_jsonl(tmp / "units.jsonl", units)
    for suffix, p in frames:
        shutil.copyfile(p, tmp / f"{suffix}.jpg")
    (tmp / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    old = find_existing(matches_dir, name)
    if old is not None:
        shutil.rmtree(old)
    dest = matches_dir / res["result"] / name
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp.replace(dest)
    return summary


def rebuild_index(state_dir: Path) -> list[dict]:
    matches_dir = Path(state_dir) / "matches"
    rows = []
    for pile in PILES:
        for s in sorted((matches_dir / pile).glob("*/summary.json")):
            try:
                d = json.loads(s.read_text(encoding="utf-8"))
            except ValueError:
                continue
            rows.append({"name": d["name"], "pile": pile, "result": d["result"], "source": d["result_source"],
                         "duration_s": d["duration_s"], "wall_start": d["wall_start"], "crowns": d["crowns"],
                         "cards_played_total": d["cards_played_total"], "path": f"{pile}/{d['name']}"})
    rows.sort(key=lambda r: (r["wall_start"] or 0, r["name"]))
    matches_dir.mkdir(parents=True, exist_ok=True)
    tmp = matches_dir / "index.jsonl.tmp"
    _write_jsonl(tmp, rows)
    tmp.replace(matches_dir / "index.jsonl")
    return rows


def archive_all(state_dir: Path, cfg: Optional[dict] = None) -> tuple[list[dict], int]:
    """Back-fill every finished match found in state/events.jsonl. Idempotent. Returns (summaries, incomplete)."""
    state_dir = Path(state_dir)
    events = _read_jsonl(state_dir / "events.jsonl")
    data = {"events": events, "timeline": _read_jsonl(state_dir / "timeline.jsonl"),
            "units": _read_jsonl(state_dir / "units.jsonl"), "exec_log": _read_jsonl(state_dir / "exec_log.jsonl")}
    keys: list[tuple] = []
    for e in events:
        if e.get("type") == "match_start" and isinstance(e.get("match"), int):
            k = (e.get("run"), e["match"])
            if k not in keys:
                keys.append(k)
    out, incomplete = [], 0
    for run, m in keys:
        s = archive_match(state_dir, run, m, cfg, data)
        if s is None:
            incomplete += 1
        else:
            out.append(s)
    rebuild_index(state_dir)
    return out, incomplete


def archive_after_match(out_dir: Path, run: str, match: int, cfg: Optional[dict] = None) -> Optional[dict]:
    """Recorder hook: archive the match that just ended and refresh the index."""
    s = archive_match(out_dir, run, match, cfg)
    rebuild_index(out_dir)
    return s


def archive_after_match_async(out_dir: Path, run: str, match: int, cfg: Optional[dict] = None, on_error=None):
    """The recorder's hook: the same work on a background thread, so the capture loop never waits for it."""
    import threading

    def work() -> None:
        try:
            archive_after_match(out_dir, run, match, cfg)
        except Exception as exc:        # noqa: BLE001
            if on_error is not None:
                on_error(exc)

    t = threading.Thread(target=work, name=f"archive-m{match}", daemon=True)
    t.start()
    return t
