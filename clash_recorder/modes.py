"""Game-mode detection: which mode a battle is (ladder 1v1, draft, 2v2, double/triple elixir event, mega deck, sudden death).

Pure and offline: reads recorder output (timeline / units / events rows, or latest.json-shaped states) and saved frames.
Never taps, never captures. Nothing here changes how the bot plays; consumers (advise.py, opponent.py, play.py) can read
`ModeInfo.sec_per_elixir(game_t)` and `ModeInfo.team` once their owners wire it in (notes/game_modes.md).

Signals and what backs them (measured 2026-12-06 on the 461 archived matches in state/matches, all 1v1 ladder/bot/draft):
  elixir rate   our own bar's whole-step rises, grouped by game-clock phase (< 120 s, 120-240 s, >= 240 s). Archive: per-match
                median of the first phase 2.74-2.83 s (deciles), all steps 2.79 s; 120-240 s 1.40 s; >= 240 s 0.88 s. A match whose
                first phase measures ~1.4 s is a double-elixir event, ~0.93 s a triple-elixir event (UNVERIFIED: no such match saved).
  level cap     princess towers start at the same HP on both sides at the tournament-standard value 3052 (the 3 archived draft
                matches; ladder starts at 1890-2534 by level). Means a level-capped mode (Triple/Mega Draft, most challenges).
  draft         a draft that completed just before the battle (state/draft_log.jsonl via draftctx, or latest.json "draft").
  teammate      friendly units that appear with no play of ours: first seen on our half (y >= 440 ref px), not within 70 px of a
                friendly unit of the previous sample (tracker re-IDs, spawns), alive >= 1.5 s, no card_played in [-4, +1] s;
                appearances within 2 s count once. Archive (1v1 only): at most 5 such appearances per match, at most 0.5 per
                play of ours (99th pct 0.23). Verdict "2v2" needs >= 6 appearances and >= 0.4 per play. UNVERIFIED on a real
                2v2 match (none recorded): thresholds only guarantee no false 2v2 on the archive.
  mega deck     more than 8 distinct names among our played/drawn cards (archive: never more than 8). NOTE the recorder names
                hand cards against the deck prior, so an 18-card deck may be squeezed into 8 names: weak signal.
  sudden death  post-hoc HINT only (tag "sudden_death?", never the mode: 11 archived 1v1 matches match it too): the match ended before 180 s of game time with exactly one crown taken (ladder ends early only on
                3 crowns or a king tower). No live signal known.
Screens: `screen_mode(img)` recognises the real Triple Draft pick screen (title template, 109 of the 156 saved draft frames in
data/screens_draft/frames; the rest are battle/transition frames) so the autopilot waits on it instead of treating it as unknown.
"""
from __future__ import annotations

import json
import math
import statistics
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, Optional

ROOT = Path(__file__).resolve().parent.parent

PHASES = ((0.0, 2.8), (120.0, 1.4), (240.0, 0.93))      # cards.json elixir phases (from_s, s per elixir) for a normal battle
PHASE_EDGES = (120.0, 240.0)
MIN_STEPS = 5                 # rises needed in a phase before its rate is trusted
MULTS = (1, 2, 3)             # base-rate multipliers a mode can have (normal, double elixir, triple elixir)
MULT_TOL = 0.22               # measured/expected ratio must be within this fraction of a multiplier
CAP_PRINCESS_HP = 3052        # tournament-standard princess tower HP (archived draft matches)
CAP_TOL = 40
RIVER_Y = 440                 # ref px: friendly appearances above this line are ignored (enemy misreads, our own bridge spawns)
NEAR_PX = 70
MIN_LIFE_S = 1.5
PLAY_WINDOW = (-4.0, 1.0)     # a unit appearing this long after (before) one of our plays is ours
GROUP_S = 2.0
TEAM_MIN = 6
TEAM_RATIO = 0.4
REGULATION_S = 180.0


def _phase(g: float) -> int:
    return 0 if g < PHASE_EDGES[0] else (1 if g < PHASE_EDGES[1] else 2)


def regen_intervals(samples: Iterable[dict]) -> dict:
    """{phase: [seconds per elixir]} from consecutive +1 whole-step rises of our bar with no drop between them.
    `samples`: dicts with t, elixir and optionally game_t (timeline.jsonl rows or latest.json states)."""
    out: dict = {0: [], 1: [], 2: []}
    prev_e: Optional[float] = None
    prev_n: Optional[int] = None
    last: Optional[tuple] = None
    for r in samples:
        e, t = r.get("elixir"), r.get("t")
        if not isinstance(e, (int, float)) or not isinstance(t, (int, float)):
            prev_e = None
            continue
        g = r.get("game_t")
        g = float(g) if isinstance(g, (int, float)) else float(t)
        n = int(round(e))
        if prev_e is None or e < prev_e - 0.3:
            last = None                              # a play (or a gap): the next rise starts a new run
        elif prev_n is not None and n == prev_n + 1 and n <= 10:
            if last is not None and last[1] == n - 1:
                out[_phase(g)].append(float(t) - last[0])
            last = (float(t), n)
        elif n != prev_n:
            last = None
        prev_e, prev_n = float(e), n
    return out


def elixir_multiplier(samples: Iterable[dict]) -> dict:
    """{"mult": 1|2|3|None, "phase": p, "measured": s, "n": steps}: the mode's base elixir rate relative to a normal battle,
    from the earliest phase with enough rises. None when nothing fits."""
    iv = regen_intervals(samples)
    for p in (0, 1, 2):
        v = iv[p]
        if len(v) < MIN_STEPS:
            continue
        med = statistics.median(v)
        ratio = PHASES[p][1] / med if med > 0 else 0.0
        best = min(MULTS, key=lambda m: abs(ratio - m) / m)
        mult = best if abs(ratio - best) / best <= MULT_TOL else None
        return {"mult": mult, "phase": p, "measured": round(med, 3), "n": len(v), "ratio": round(ratio, 2)}
    return {"mult": None, "phase": None, "measured": None, "n": sum(len(v) for v in iv.values()), "ratio": None}


def tower_layout(sample: Optional[dict]) -> dict:
    """Princess towers present at the start and whether both sides start at the level-capped HP."""
    ta = (sample or {}).get("towers_abs") or {}
    pr = {k: ta.get(k) for k in ("your_left", "your_right", "enemy_left", "enemy_right")}
    vals = [v for v in pr.values() if isinstance(v, (int, float)) and v > 0]
    capped = len(vals) >= 2 and all(abs(v - CAP_PRINCESS_HP) <= CAP_TOL for v in vals)
    # a fresh start: all four princess towers read and each side's pair equal (undamaged). A recorder that joined mid-match sees
    # damaged towers and a wrong game clock, so its phase-0 elixir steps may really be double-elixir steps (3 archived late starts
    # measured 0.88-1.5 s "in phase 0").
    fresh = len(vals) == 4 and pr["your_left"] == pr["your_right"] and pr["enemy_left"] == pr["enemy_right"]
    late = bool(((sample or {}).get("clock") or {}).get("late_start"))
    return {"princess_hp": pr, "princesses_seen": len(vals), "level_capped": capped, "fresh_start": fresh and not late}


def teammate_evidence(unit_rows: Iterable[dict], play_times: Iterable[float]) -> dict:
    """Friendly units with no play of ours behind them (see the module docstring). unit_rows: units.jsonl rows
    {"t", "units": [...]} or latest.json states {"t", "friendly_units": [...]}."""
    plays = sorted(float(p) for p in play_times)
    first: dict = {}
    last: dict = {}
    prev_pos: list = []
    for r in unit_rows:
        t = r.get("t")
        if not isinstance(t, (int, float)):
            continue
        units = r.get("units")
        if units is None:
            units = r.get("friendly_units") or []
        fr = [u for u in units if u.get("team", "friendly") == "friendly" and u.get("track_id") is not None
              and isinstance(u.get("x"), (int, float)) and isinstance(u.get("y"), (int, float))]
        for u in fr:
            k = u["track_id"]
            if k not in first:
                near = any(math.hypot(u["x"] - x, u["y"] - y) < NEAR_PX for x, y in prev_pos)
                first[k] = (float(t) - float(u.get("age_s") or 0.0), u["x"], u["y"], near, u.get("type"))
            last[k] = float(t)
        prev_pos = [(u["x"], u["y"]) for u in fr]
    orphans: list = []
    for k, (t0, x, y, near, typ) in sorted(first.items(), key=lambda kv: kv[1][0]):
        if near or last[k] - t0 < MIN_LIFE_S or y < RIVER_Y:
            continue
        if any(t0 + PLAY_WINDOW[0] <= p <= t0 + PLAY_WINDOW[1] for p in plays):
            continue
        if not orphans or t0 - orphans[-1]["t"] > GROUP_S:
            orphans.append({"t": round(t0, 2), "x": round(x), "y": round(y), "type": typ})
    ratio = len(orphans) / max(1, len(plays))
    verdict = len(orphans) >= TEAM_MIN and ratio >= TEAM_RATIO
    return {"orphans": len(orphans), "plays": len(plays), "ratio": round(ratio, 2), "teammate": verdict, "examples": orphans[:5]}


def sudden_death_hint(summary: Optional[dict]) -> bool:
    """Post-hoc: an early end (< 180 s) with exactly one crown taken in total."""
    if not summary:
        return False
    dur = summary.get("duration_s")
    cr = summary.get("crowns") or {}
    you, opp = cr.get("you_banner"), cr.get("opponent_banner")
    if not isinstance(dur, (int, float)) or not isinstance(you, int) or not isinstance(opp, int):
        return False
    return dur < REGULATION_S - 10 and you + opp == 1


@dataclass
class ModeInfo:
    mode: str = "ladder_1v1"           # ladder_1v1 | draft | level_capped | 2v2 | double_elixir | triple_elixir | mega_deck | unknown
    team: bool = False                 # a teammate shares our side
    elixir_mult: Optional[int] = None  # 1, 2, 3 or None (not measured yet)
    level_capped: bool = False
    draft: bool = False
    mega_deck: bool = False
    sudden_death: bool = False
    tags: list = field(default_factory=list)
    evidence: dict = field(default_factory=dict)

    def sec_per_elixir(self, game_t: float) -> float:
        """Seconds per elixir at game time `game_t` in this mode (normal phase table divided by the measured multiplier)."""
        base = PHASES[0][1]
        for frm, s in PHASES:
            if game_t >= frm:
                base = s
        return base / float(self.elixir_mult or 1)

    def as_dict(self) -> dict:
        return {"mode": self.mode, "team": self.team, "elixir_mult": self.elixir_mult, "level_capped": self.level_capped,
                "draft": self.draft, "mega_deck": self.mega_deck, "sudden_death": self.sudden_death, "tags": list(self.tags),
                "evidence": self.evidence}


def combine(elixir: dict, layout: dict, team: dict, draft: bool = False, distinct_cards: int = 0,
            summary: Optional[dict] = None) -> ModeInfo:
    mult = elixir.get("mult")
    if mult not in (None, 1) and not layout.get("fresh_start"):
        mult = None                    # an event-rate reading is trusted only from a battle seen from its start
    info = ModeInfo(elixir_mult=mult, level_capped=bool(layout.get("level_capped")), draft=bool(draft),
                    team=bool(team.get("teammate")), mega_deck=distinct_cards > 8, sudden_death=sudden_death_hint(summary),
                    evidence={"elixir": elixir, "layout": layout, "team": team, "distinct_cards": distinct_cards})
    tags = []
    if info.team:
        tags.append("2v2")
    if info.draft:
        tags.append("draft")
    elif info.level_capped:
        tags.append("level_capped")
    if info.elixir_mult == 2:
        tags.append("double_elixir")
    elif info.elixir_mult == 3:
        tags.append("triple_elixir")
    if info.mega_deck:
        tags.append("mega_deck")
    if info.sudden_death:
        tags.append("sudden_death?")   # hint only: 11 archived 1v1 matches also ended early on one crown (left / split matches)
    if elixir.get("mult") not in (None, 1) and mult is None:
        tags.append("late_start")
    info.tags = tags
    for m in ("2v2", "draft", "triple_elixir", "double_elixir", "mega_deck", "level_capped"):
        if m in tags:
            info.mode = m
            break
    else:
        info.mode = "ladder_1v1" if mult == 1 or (mult is None and layout.get("fresh_start")) else "unknown"
    return info


def _jsonl(path: Path) -> list:
    if not path.exists():
        return []
    out = []
    with path.open(encoding="utf-8") as f:
        for line in f:
            try:
                out.append(json.loads(line))
            except ValueError:
                pass
    return out


def detect_match(match_dir: Path) -> ModeInfo:
    """Mode of an archived match directory (timeline.jsonl, units.jsonl, events.jsonl, summary.json)."""
    match_dir = Path(match_dir)
    tl = _jsonl(match_dir / "timeline.jsonl")
    ev = _jsonl(match_dir / "events.jsonl")
    units = _jsonl(match_dir / "units.jsonl")
    try:
        summary = json.loads((match_dir / "summary.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        summary = None
    plays = [e["t"] for e in ev if e.get("type") == "card_played" and isinstance(e.get("t"), (int, float))]
    names = {e.get("card") for e in ev if e.get("type") in ("card_played", "card_drawn") and e.get("card")}
    draft = any(e.get("type") == "draft_context" and e.get("deck") for e in ev)
    first = next((r for r in tl if r.get("towers_abs")), None)
    return combine(elixir_multiplier(tl), tower_layout(first), teammate_evidence(units, plays), draft, len(names), summary)


class ModeTracker:
    """Live version for latest.json-shaped states (one per recorder tick). Resets on a new match number."""

    def __init__(self) -> None:
        self.reset(None)

    def reset(self, match: Any) -> None:
        self.match = match
        self.samples: list = []
        self.unit_rows: list = []
        self.plays: list = []
        self.names: set = set()
        self.first: Optional[dict] = None
        self.draft = False

    def feed(self, state: dict) -> None:
        if not state or not state.get("in_match"):
            return
        if state.get("match") != self.match:
            self.reset(state.get("match"))
        t = state.get("t")
        if not isinstance(t, (int, float)):
            return
        self.samples.append({"t": t, "game_t": state.get("game_t"), "elixir": state.get("elixir")})
        self.unit_rows.append({"t": t, "friendly_units": state.get("friendly_units") or []})
        for s in state.get("spends") or []:
            st = s.get("t")
            if isinstance(st, (int, float)) and st not in self.plays:
                self.plays.append(st)
        for h in state.get("hand") or []:
            if h.get("state") == "card" and h.get("card") and (h.get("name_conf") or 0) >= 0.8:
                self.names.add(h["card"])
        if self.first is None and state.get("towers_abs"):
            self.first = state
        if state.get("draft"):
            self.draft = True

    def info(self) -> ModeInfo:
        return combine(elixir_multiplier(self.samples), tower_layout(self.first),
                       teammate_evidence(self.unit_rows, self.plays), self.draft, len(self.names))


def screen_mode(img: Any) -> Optional[str]:
    """'draft_pick' for the Triple Draft pick screen (also its between-rounds frame: the title over an empty arena), else None.
    Recognition only: nothing here returns a tap."""
    if img is None or getattr(img, "size", 0) == 0:
        return None
    try:
        from . import draftflow
        if draftflow._find_real_pick_screen(draftflow._ref(img)) is not None:
            return "draft_pick"
    except Exception:                 # noqa: BLE001  a missing template or a bad frame is simply "not recognised"
        return None
    return None


def scan_archive(root: Path = ROOT / "state" / "matches") -> list:
    """(match name, ModeInfo dict) for every archived match: `python -m clash_recorder.modes`."""
    out = []
    for d in sorted(Path(root).glob("*/*/")):
        if (d / "timeline.jsonl").exists():
            out.append((d.name, detect_match(d).as_dict()))
    return out


if __name__ == "__main__":
    from collections import Counter
    rows = scan_archive()
    print(Counter(r[1]["mode"] for r in rows))
    for name, d in rows:
        if d["mode"] not in ("ladder_1v1",):
            print(name, d["mode"], d["tags"], d["evidence"]["elixir"], d["evidence"]["layout"]["level_capped"])
