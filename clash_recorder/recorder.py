"""Live loop: watch the game window, keep state/ files current. Read-only, no input."""
from __future__ import annotations

import itertools
import json
import os
import sys
import threading
import time
from collections import Counter, deque
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from time import perf_counter as _pc      # `time` itself is replaced by a fake clock in the loop tests
from typing import Any, Optional

import cv2

from . import window as win
from .layout import LayoutCache
from .analyze import HandStrip, SlotCache, analyze_window_image, slot_crops
from .fastident import FastIdentifier
from .handart import HandNamer, shared_hand_art
from . import cards as cards_kb
from .identify import Identifier
from .towers import TowerReader, TowerTracker, enemy_deploy_hint
from .opponent import GameClock, OpponentModel
from . import draftctx
from .opponent_deck import OpponentTracker
from .result import you_crowns
from .deploy import DatasetWriter, deploy_cfg, detect_deploy_clocks
from .track_typing import TrackTyper
from .unit_types import UnitTyper
from .friendly_crops import FriendlyCropLabeler, sidecar as friendly_sidecar
from .units import GHOST_BUILDINGS, OUR_TOWER_GHOST_BOXES, GhostFilter, UnitSmoother, clock_disk_in_crop, clock_on_unit, filter_static, ground_point, unit_crop
from .tracker import HandTracker, StickyNames, median, vote_name
from . import vision as v


def _opp_snapshot(opp, tracker, t):
    """OpponentModel snapshot plus the cycle/counter verdict from the OpponentTracker (never raises)."""
    if opp is None:
        return None
    snap = opp.snapshot()
    if tracker is not None:
        try:
            tracker.advance(t)
            c = tracker.counters()
            snap["deck"] = tracker.deck.snapshot()
            snap["cycle"] = {"verdict": c.get("verdict"), "plays": tracker.deck.plays,
                             "certainly_out": sorted(tracker.deck.certainly_out())}
        except Exception:
            pass
    return snap



def _draft_prior():
    """The opponent deck prior saved after the draft (draft_intel.load_fresh), or None on any problem."""
    try:
        from . import draft_intel
        return draft_intel.load_fresh()
    except Exception:
        return None


class PerceptionStats:
    """How well the recorder is seeing right now (published as latest.json["perception"]; the advisor and the dashboard read it).

    typing_rate = share of the fresh enemy detections of the last WINDOW_S seconds that carry a type; mean_conf = their mean type_p;
    layout_conf = layout.py confidence of the current frame; stale_frames = unreadable loops in a row (window covered / no HUD) and
    stale_units = smoothed echoes in this frame; ghost_filter = what units.GhostFilter removed; tower_quality = counters of
    towers.TowerTracker. `poor` lists the reasons the numbers should not be trusted (empty list = nothing wrong seen)."""
    WINDOW_S = 10.0

    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self.hist: deque = deque()            # (t, typed, total, sum_p)
        self.unreadable = 0

    def frame(self, ok: bool) -> None:
        self.unreadable = 0 if ok else self.unreadable + 1

    def update(self, t: float, units: list, layout, ghost, tower_pub: dict) -> dict:
        fresh = [u for u in units if u.get("team") == "enemy" and not u.get("stale")]
        typed = [u for u in fresh if u.get("type")]
        self.hist.append((t, len(typed), len(fresh), sum(float(u.get("type_p") or 0.0) for u in typed)))
        while self.hist and t - self.hist[0][0] > self.WINDOW_S:
            self.hist.popleft()
        n_typed = sum(h[1] for h in self.hist)
        n_all = sum(h[2] for h in self.hist)
        rate = round(n_typed / n_all, 3) if n_all else None
        conf = round(sum(h[3] for h in self.hist) / n_typed, 3) if n_typed else None
        lc = None if layout is None else round(float(layout.confidence), 2)
        q = tower_pub.get("towers_quality") or {}
        out = {"typing_rate": rate, "mean_conf": conf, "layout_conf": lc,
               "layout_native": None if layout is None else bool(layout.native),
               "stale_frames": self.unreadable, "stale_units": sum(1 for u in units if u.get("stale")),
               "ghost_filter": {"dropped": ghost.dropped if ghost is not None else 0,
                                "ghosts": [list(g) for g in (ghost.ghosts if ghost is not None else [])][:6]},
               "tower_pending": sorted((tower_pub.get("towers_pending") or {}).keys()),
               "tower_corrections": sum(v.get("corrections", 0) for v in q.values()),
               "enemy_fresh": len(fresh)}
        poor = []
        if rate is not None and n_all >= 6 and rate < 0.3:
            poor.append("typing_rate<0.3")
        if lc is not None and lc < 0.5:
            poor.append("layout_conf<0.5")
        if self.unreadable >= 3:
            poor.append("stale_frames>=3")
        if out["tower_pending"]:
            poor.append("tower_drop_unconfirmed")
        out["poor"] = poor
        return out


class SpendDetector:
    """Elixir drop events from the (median-smoothed) elixir reading, so a drag can be confirmed by what it cost and not only by the slot picture
    changing (the executor counted drags that moved nothing). A spend is a fall of at least MIN_DROP below the highest value of the last
    WINDOW_S seconds (regeneration only adds 0.36 to 0.71 per second); after an event the baseline restarts from the new value.
    `last` / `recent` go into latest.json as "last_spend" / "spends": {t, wall, drop, before, after}."""
    WINDOW_S = 0.9
    MIN_DROP = 0.9

    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self.hist: deque = deque()            # (t, elixir)
        self.recent: list = []
        self.last: Optional[dict] = None

    def update(self, t: float, elixir: Optional[float], wall: float) -> Optional[dict]:
        if elixir is None:
            return None
        self.hist.append((t, float(elixir)))
        while self.hist and t - self.hist[0][0] > self.WINDOW_S:
            self.hist.popleft()
        top = max(e for _, e in self.hist)
        if top - elixir >= self.MIN_DROP:
            ev = {"t": round(t, 2), "wall": round(wall, 3), "drop": round(top - elixir, 2), "before": round(top, 2), "after": round(float(elixir), 2)}
            self.last = ev
            self.recent = (self.recent + [ev])[-6:]
            self.hist.clear()
            self.hist.append((t, float(elixir)))
            return ev
        return None


_real_time = time
_anchor = [time.time(), _pc()]


def _mono() -> float:
    """Monotonic seconds. Python's time.monotonic() ticks every 15.6 ms on Windows, which would put 15 ms of jitter
    on every frame time and latency figure, so the real clock uses perf_counter. The loop tests replace `time` with a
    fake clock and then get its monotonic()."""
    return _pc() if time is _real_time else time.monotonic()


def _wall() -> float:
    """time.time() with perf_counter resolution (the system clock is re-read every 10 s so the two cannot drift apart)."""
    if time is not _real_time:
        return time.time()
    d = _pc() - _anchor[1]
    if d > 10.0:
        _anchor[:] = [time.time(), _pc()]
        d = 0.0
    return _anchor[0] + d


_tmp_ids = itertools.count()


def _atomic_write(path: Path, text: str) -> bool:
    """Replace `path` atomically; True when it landed.

    The temp name is unique per call (process, thread, counter), so two writers or a reader still holding an old temp
    file can never collide on it (the old fixed `latest.json.tmp` raised PermissionError whenever another process
    had it open). On Windows os.replace fails while a reader has the destination open (Python's open() does not
    share delete access), and a read lasts well under a millisecond, so retry up to ~12 times with a growing pause,
    at most about 0.2 s in all. If it still fails the write is skipped (the next frame writes again) and the temp file is removed."""
    tmp = path.with_name(f"{path.name}.{os.getpid()}.{threading.get_ident()}.{next(_tmp_ids)}.tmp")
    try:
        tmp.write_text(text, encoding="utf-8")
        for i in range(12):
            try:
                os.replace(tmp, path)
                return True
            except PermissionError:
                time.sleep(0.002 * (i + 1))
    except OSError:
        pass
    try:
        tmp.unlink()
    except OSError:
        pass
    return False


@dataclass
class Cap:
    """One captured frame (or the reason there is none) with the time it was taken."""
    status: str
    img: Any = None
    rect: Any = None
    wall: float = 0.0          # _wall() when the grab returned
    mono: float = 0.0          # _mono() at the same moment
    grab_ms: float = 0.0       # how long the grab (plus the BGR conversion) took
    check_ms: float = 0.0      # window lookup, minimised and covered checks
    error: Optional[BaseException] = None
    cover: Optional[dict] = None   # set when another window covers the game: how the frame was still read (or that it was not)


class _Grabber:
    """Finds the game window and grabs it. Used inline (sync mode) or from the capture thread."""

    def __init__(self, cfg: dict[str, Any]) -> None:
        self.cfg = cfg
        self.hwnd: Optional[int] = None

    def capture(self, sct) -> Cap:
        cfg = self.cfg
        t0 = _pc()
        if self.hwnd is None or not win.user32.IsWindow(self.hwnd):
            self.hwnd = win.find_window(cfg["window_title_contains"], cfg["window_title_excludes"], restore=True)
        if self.hwnd is None:
            return Cap("window_not_found", wall=_wall(), mono=_mono())
        rect = win.get_rect(self.hwnd)
        if (self.cfg.get("layout", {}).get("auto_resize") is True and rect is not None and not win.user32.IsIconic(self.hwnd)
                and win.ensure_aspect(self.hwnd, rect)):
            _say("game window had the wrong shape for the layout: resized to the standard aspect")
            rect = win.get_rect(self.hwnd)
        if rect is None or win.user32.IsIconic(self.hwnd):
            return Cap("window_minimized", rect=rect, wall=_wall(), mono=_mono())
        if win.is_covered(self.hwnd, rect):
            # a covering window used to blind the recorder completely (198 'occluded' spells in the log, up to 36 s inside
            # a match). Read the window's own render instead, or the screen when only a corner is covered.
            ccfg = cfg.get("covered_capture", {})
            t1 = _pc()
            img, info = (win.grab_covered(self.hwnd, rect, sct, int(ccfg.get("partial_max_points", 2)),
                                          ccfg.get("printwindow", True) is not False)
                         if ccfg.get("enabled", True) is not False else (None, None))
            t2 = _pc()
            if img is None:
                return Cap("occluded", rect=rect, wall=_wall(), mono=_mono(), cover=info)
            return Cap("ok", img, rect, _wall(), _mono(), (t2 - t1) * 1000.0, (t1 - t0) * 1000.0, cover=info)
        t1 = _pc()
        img = win.grab(rect, sct)
        t2 = _pc()
        return Cap("ok", img, rect, _wall(), _mono(), (t2 - t1) * 1000.0, (t1 - t0) * 1000.0)


class _CaptureThread(threading.Thread):
    """Grabs frames back to back and keeps only the newest, so a slow analysis never works through stale ones.

    A GDI screen grab blocks until the desktop compositor has a new frame (about 16.7 ms on a 60 Hz display,
    measured 14 to 17 ms at any region size), so this thread mostly waits and costs little CPU; the analysis
    runs meanwhile on the previous frame. The mss/GDI handles belong to the thread that creates them, so the
    capturer is created here."""

    def __init__(self, grabber: _Grabber, idle_period: float, min_period: float = 1 / 120) -> None:
        super().__init__(name="clash-capture", daemon=True)
        self.grabber, self.idle_period, self.min_period = grabber, idle_period, min_period
        self.cond = threading.Condition()
        self.cap: Optional[Cap] = None
        self.seq = 0
        self.stop_flag = False

    def run(self) -> None:
        try:
            with win.new_capturer() as sct:
                while not self.stop_flag:
                    t = _pc()
                    try:
                        cap = self.grabber.capture(sct)
                    except Exception as exc:
                        cap = Cap("error", wall=_wall(), mono=_mono(), error=exc)
                    with self.cond:
                        self.cap, self.seq = cap, self.seq + 1
                        self.cond.notify_all()
                    spent = _pc() - t
                    pause = self.min_period if cap.status == "ok" else self.idle_period
                    time.sleep(max(0.0, pause - spent))
        except Exception as exc:                      # the capturer itself failed: surface it to the loop
            with self.cond:
                self.cap, self.seq = Cap("error", wall=_wall(), mono=_mono(), error=exc), self.seq + 1
                self.cond.notify_all()

    def wait_newer(self, seq: int, timeout: float = 1.0) -> tuple[Optional[Cap], int]:
        with self.cond:
            self.cond.wait_for(lambda: self.seq > seq, timeout)
            return self.cap, self.seq

    def next_fresh(self, seen: int, max_age: Optional[float], timeout: float = 0.25) -> tuple[Optional[Cap], int]:
        """The frame to analyse next. The newest one when it is at most `max_age` seconds old (or `max_age` is None);
        otherwise wait for the NEXT grab to return, because analysing an old frame at once finishes later, as far as
        the picture is concerned, than waiting up to one refresh for a new one and analysing that."""
        with self.cond:
            if self.cap is not None and self.seq > seen and (max_age is None or _mono() - self.cap.mono <= max_age):
                return self.cap, self.seq
            ready = self.seq
            self.cond.wait_for(lambda: self.seq > ready, timeout)
            return (self.cap, self.seq) if self.seq > seen else (None, seen)


class _BgJobs:
    """Runs file writes that nothing downstream waits for (the debug JPEG) off the analysis thread."""

    def __init__(self, threaded: bool) -> None:
        self.pool = ThreadPoolExecutor(1, thread_name_prefix="clash-io") if threaded else None
        self.busy = False

    def submit(self, fn, *args) -> None:
        if self.pool is None:
            fn(*args)
        elif not self.busy:                            # drop it if the last one is still running: it is only a debug image
            self.busy = True

            def job():
                try:
                    fn(*args)
                finally:
                    self.busy = False
            self.pool.submit(job)


STAGES = ("capture", "hud", "towers", "elixir", "hand", "units", "typing", "clocks", "track", "write")


_errors_logged = 0


def _log_error(out_dir: Path, exc: BaseException) -> None:
    """Append a traceback to errors.log (first 50 only) so a bad frame never kills the recording."""
    global _errors_logged
    _errors_logged += 1
    if _errors_logged > 50:
        return
    import traceback
    with (out_dir / "errors.log").open("a", encoding="utf-8") as f:
        f.write(time.strftime("%H:%M:%S") + " " + "".join(traceback.format_exception(exc)) + "\n")


_last_say = ""


def _say(msg: str) -> None:
    global _last_say
    if msg != _last_say:
        _last_say = msg
        print(time.strftime("%H:%M:%S"), msg, flush=True)


RUN_ID = ""
# per-unit fields published in latest.json besides team/x/y/side/hp/type/stale (all optional: absent when unknown).
# hp_conf (0..1) / hp_src: how far `hp` can be trusted (units.UnitSmoother: "bar" / "nobar" / "held" / "unconfirmed" / "reset");
# below 0.8 `hp` is the last trusted value or full health, never a fresh guess.
# 2026-12-07: "group" (the coarse values joined into one string, e.g. "slow ground melee heavy") is no longer published: it repeated `coarse`
# and no consumer read it (grep of advise*, adv_*, play, brain*, tools/brain_data, overlay*, dashboard, opponent*). Every key: notes/recorder_fields.md
UNIT_EXTRA_KEYS = ("track_id", "age_s", "vx", "vy", "type_p", "type_src", "candidates", "coarse", "p_not_unit", "decor_s", "hp_conf", "hp_src", "ranged", "type_behaviour", "type_model")


def _fast_state(state: dict) -> dict:
    """The part of latest.json a decision needs, without the bulky parts (deck bookkeeping, per-stage timings):
    smaller to write and parse, and written before latest.json so the executor sees a frame sooner."""
    keys = ("status", "in_match", "match", "t", "elixir", "hand", "towers", "towers_abs", "tower_hp_abs", "towers_conf", "hp_loss_rate", "towers_pending", "towers_max", "last_spend", "spends", "perception", "enemy_deploy", "enemy_units", "friendly_units", "window",
            "wall", "capture_wall", "latency_ms", "loop_ms", "next_card", "next_cost",
            "towers_hidden", "tower_threat", "game_t", "clock", "hud_covered", "enemy_cards", "draft", "cover")
    out = {k: state[k] for k in keys if k in state}
    opp = state.get("opponent")
    if opp:
        out["opponent"] = {k: val for k, val in opp.items() if k != "deck"}
    return out


STALL_S = 0.75             # in a match, a gap this long between analysed frames is logged as a 'stall' event
FOREIGN_GREY_FRAC = 0.6    # share of bright grey/white pixels above which a captured frame is another app covering the game
COVER_MAX_S = 60.0         # a match stays paused under a covering window at most this long beyond the grace period
CROPS_PER_MATCH, CROPS_PER_RUN = 200, 3000


def _foreign_frame(img) -> bool:
    """True when the captured game rectangle shows another application (a white/grey desktop window), not the game.
    Measured (S < 30 and V > 170) on the 216 saved end frames (state/ends, 2026-11-26) and tests/fixtures: the covered-window
    frames of 212930 m1 (which split one game into m1 + m2) and 104637 m12 have 0.83-0.87; every game frame (arena, banner,
    results, letterboxed fixtures with black bars, the pink draft arena) <= 0.21."""
    if img is None or getattr(img, "size", 0) == 0:
        return False
    small = img[::8, ::8]
    hsv = cv2.cvtColor(small, cv2.COLOR_BGR2HSV)
    return float(((hsv[..., 1] < 30) & (hsv[..., 2] > 170)).mean()) > FOREIGN_GREY_FRAC


def _append(path: Path, obj: dict) -> None:
    obj = {"run": RUN_ID, **obj}
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(obj) + "\n")


def _write_json(path: Path, obj: dict) -> None:
    path.write_text(json.dumps(obj), encoding="utf-8")


# Recorder cycle 2 (improver cycle 6): enemy-team detections born ON our princess tower plates (232030_m1 tracks 17 and 54 at (382-383, 539),
# age 0.07-0.12 s, then gone) are the plate art, not units: an enemy troop reaches our tower by walking there, so its track is older.
OUR_TOWER_ENEMY_GHOST = ((127.0, 217.0), (364.0, 454.0))     # x bands around our princess towers (OUR_TOWER_XY x 172 / 409)
OUR_TOWER_ENEMY_GHOST_Y = (512.0, 560.0)
OUR_TOWER_ENEMY_GHOST_AGE = 0.5


def enemy_ghost_on_our_tower(d: dict) -> bool:
    if d.get("team") != "enemy" or d.get("age_s") is None:
        return False
    y0, y1 = OUR_TOWER_ENEMY_GHOST_Y
    return (y0 <= d["y"] <= y1 and any(x0 <= d["x"] <= x1 for x0, x1 in OUR_TOWER_ENEMY_GHOST)
            and d["age_s"] <= OUR_TOWER_ENEMY_GHOST_AGE)


def long_decoration(d: dict) -> bool:
    """An enemy track the real-crop classifier has called decoration for DECOR_DROP_S without a break (track_typing.DECOR_DROP_S)."""
    from .track_typing import DECOR_DROP_S
    return d.get("team") == "enemy" and float(d.get("decor_s") or 0.0) >= DECOR_DROP_S


def _log_unit(u: dict) -> dict:
    """A unit as units.jsonl stores it. Recorder cycle 2 (improver cycle 5 asked): the size-class rules read `coarse` / `group` / `candidates`
    from latest.json, so the archive keeps them too, compactly (coarse values without their probabilities, candidates [name, p] top 3)."""
    out = {k: v for k, v in u.items() if k not in ("candidates", "coarse", "p_not_unit")}
    c = u.get("coarse")
    if c:
        out["coarse"] = {k: v for k, v in c.items() if k != "p"}
    if u.get("candidates"):
        out["candidates"] = [[n, round(float(p), 2)] for n, p in u["candidates"][:3]]
    return out


# Perception round 2026-11-27 ------------------------------------------------------------------------------------------------------------
# hud_covered: the battle goes on (three princess bars) but the elixir icon is not found, so hand and elixir are unknown. 001301_m2 was blind for
# its whole 80 s: the game window reached below the screen's work area and the Windows taskbar (it pops up over the bottom edge while the
# executor drags) covered the hand strip (state/ends/20261127-001301_m2_last_hud.jpg). After HUD_COVER_S of that the recorder says so in
# latest.json (`hud_covered`, perception.poor "hud_covered") and, when the window's bottom edge is below the work area, moves / shrinks it to the
# standard aspect inside the work area (window.ensure_aspect, throttled to once per 3 s; config layout.fix_covered_hud = false turns it off).
HUD_COVER_S = 1.5
LOSING_RATE = 40.0           # HP/s over the last second at which a tower counts as being hit (tower_threat)


def tower_threat(tower_pub: dict, hint: dict) -> dict:
    """Per tower of ours: is it losing HP now, how many enemy units are at it (enemy_deploy hint: past the river or within 150 px), and
    `unseen` = losing HP with no enemy unit published near it (a spell, or an attacker the badge detector misses: the planner should
    defend it anyway). Archive: 38 low-visibility tower-loss episodes (18.3 k HP) before the badge/bar split fix of recorder cycle 1,
    8 (3.9 k HP) after it, half of them a long-range attacker at the bridge (112603_m1)."""
    rate = tower_pub.get("hp_loss_rate") or {}
    hidden = tower_pub.get("towers_hidden") or {}
    out = {}
    for k in ("your_left", "your_right", "your_king"):
        r = float(rate.get(k) or 0.0)
        n = int((hint.get(k) or {}).get("n") or 0)
        losing = r >= LOSING_RATE
        out[k] = {"losing": losing, "hp_loss_rate": r, "n_enemies": n, "unseen": bool(losing and n == 0), "hidden": k in hidden}
    return out


def card_groups(cards: list, units: list) -> list:
    """OpponentModel.recent_cards with each member tied to a published enemy track id (nearest badge within 24 px)."""
    out = []
    for c in cards:
        ids = []
        for mx, my in c.get("members_xy") or []:
            best, bd = None, 24.0
            for u in units:
                if u.get("team") != "enemy" or u.get("track_id") is None:
                    continue
                d = max(abs(u["x"] - mx), abs(u["y"] - my))
                if d <= bd:
                    best, bd = u["track_id"], d
            if best is not None and best not in ids:
                ids.append(best)
        e = {k: v for k, v in c.items() if k != "members_xy"}
        e["track_ids"] = ids
        out.append(e)
    return out


# Recorder cycle 2: OpponentModel was tuned for samples at 3-4 Hz (its velocity EMA, CONFIRM_OBS/CONFIRM_SPAN_S, tools/opp_validate.py) but
# was fed every frame (~20 Hz). Replaying tonight's 24 matches from units.jsonl (4 Hz) gives over_budget 16 % of deploys and charged/regen
# 0.80 (median); the live 20 Hz feed of the SAME matches wrote 22-28 % and 0.97-1.06 (> 1 = impossible, an over-count).
OPP_FEED_S = 0.25


def run(cfg: dict[str, Any], out_dir: Path, exemplars_dir: Path, hz: float, threaded: bool = False,
        stop_event: Optional[threading.Event] = None, max_frame_age_s: Optional[float] = 0.004) -> None:
    """Record until interrupted. `threaded` grabs frames on their own thread and analyses the newest one (what the
    command line uses); without it each loop grabs and then analyses, which the tests drive with a fake clock.
    `stop_event`, when set, ends the loop (for tests and tools; the command line stops with Ctrl+C).
    `max_frame_age_s` (threaded mode): take the newest grabbed frame only if it is at most this old, else wait for the
    next one. Measured: analysing a frame that is already 8 ms old (the average when the grab thread runs free) adds
    those 8 ms to every state, so the default favours freshness over rate; None always takes the newest frame at once,
    which gives a higher update rate when the analysis is slower than the grab."""
    win.enable_dpi_awareness()
    out_dir.mkdir(parents=True, exist_ok=True)
    unknown_dir = out_dir / "unknown_cards"
    unknown_dir.mkdir(exist_ok=True)
    events_path = out_dir / "events.jsonl"
    timeline_path = out_dir / "timeline.jsonl"
    units_path = out_dir / "units.jsonl"
    from .logrot import rotate_if_big
    for _p in (events_path, timeline_path, units_path):      # finished matches are already in state/matches/
        if rotate_if_big(_p, 64):
            print(f"{_p.name} was over 64 MB: moved to {_p.name}.old", flush=True)
    last_units_log = 0.0
    ends_dir = out_dir / "ends"
    ends_dir.mkdir(exist_ok=True)
    last_hud_img = None
    after_img = None
    after2_img = None
    hud_lost_t = None
    covered_logged = False
    smoother = UnitSmoother()
    ghost_filter = GhostFilter()
    friendly_ghosts = GhostFilter(OUR_TOWER_GHOST_BOXES, team="friendly")
    spend = SpendDetector()
    percep = PerceptionStats()
    dcfg = deploy_cfg(cfg)
    clock_on = bool(dcfg["clock_detect"] or dcfg["use_clocks"])
    clock_tracks: list[dict] = []     # deploy clocks currently on the field: x, y, r, first_t, last_t
    clock_sightings: list[tuple] = []  # (first_t, x, y) of every clock this match, to tag enemy_deploy events
    clock_frame = 0
    dataset = None                    # DatasetWriter, created at the first battle frame when capture is enabled
    typer = UnitTyper(exemplars_dir.parent / "exemplars_units")
    print(f"{len(typer.examples)} troop examples loaded", flush=True)
    deck_seen: set[str] = set()                # card names seen in our hand: the pool for typing our own units
    ucfg = cfg.get("units", {})
    # live per-unit typing: tracks + probabilistic model on a worker thread (loads the model, ~2 s, here at start-up)
    track_typing = None
    typing_boost: dict = {}                   # perception round: enemy prior boosts (draft pool rows, cards seen this match)
    opp_pool = draftctx.OppPool(None)
    if ucfg.get("track_typing", threaded):
        # perception round (start-up): the troop model takes ~5 s to load; in live use it loads on a thread so the first frames (a restart
        # mid-match: 115906_m1 came in ~20 s late) are read at once; units stay untyped until it is in
        lazy = bool(threaded and ucfg.get("lazy_model", True))
        track_typing = TrackTyper(typer, threaded=threaded, allowed=lambda: sorted(deck_seen) if len(deck_seen) >= 5 else None,
                                  warm=not lazy, boost=lambda: typing_boost, seen=lambda: opp_pool.seen())
        if lazy:
            track_typing.load_in_background()
            print("unit track typing: model loading in the background", flush=True)
        else:
            print(f"unit track typing: {'model loaded' if track_typing.has_model else 'no model, colour typer fallback'}", flush=True)
    static_units: list = []     # badge-like detections in the first seconds of a battle = tower art
    kb = cards_kb.load() if cards_kb.DEFAULT_PATH.exists() else None
    opp = None                  # OpponentModel, created at the first elixir reading of a battle
    opp_tracker = None           # OpponentTracker (cycle + counter verdict), one per match
    opp_fed_t = -1e9             # match time of the last sample fed to the OpponentModel (OPP_FEED_S)
    last_towers: dict = {}
    tcfg = cfg.get("towers", {}).get("digits", {})
    tower_reader = TowerReader(cfg, int(tcfg.get("digit_every", 2)), int(tcfg.get("king_every", 3)),
                               cache_plates=bool(tcfg.get("cache_plates", threaded)))
    tower_tracker = TowerTracker(float(tcfg.get("hold_s", 1.5)))
    tower_pub: dict = {}        # tower_tracker.publish(): towers (fractions), towers_abs (HP), towers_conf, towers_src
    crops_dir = out_dir / "unit_crops"
    crops_dir.mkdir(exist_ok=True)
    wide_dir = out_dir / "unit_crops_wide"       # same units with the larger window (Giant, Golem whole), for labelling
    wide_dir.mkdir(exist_ok=True)
    friendly_dir = out_dir / "unit_crops_friendly"    # our own units, labelled with the card we played (friendly_crops.py)
    friendly_dir.mkdir(exist_ok=True)
    friendly_labeler = FriendlyCropLabeler()
    seen_cells: set[tuple[int, int, int, int]] = set()     # (match, x cell, y cell, 4 s bucket): match time restarts every match
    crops_saved = 0
    crops_match: dict[int, int] = {}                        # per-match cap: a long farm run used to stop saving after ~2 matches
    latest_path = out_dir / "latest.json"
    frame_path = out_dir / "last_frame.jpg"

    identifier = Identifier(exemplars_dir, cfg["slot_inner_margin"])
    print(f"{len(identifier.examples)} card examples loaded from {exemplars_dir}", flush=True)
    fast_ident = FastIdentifier(identifier) if identifier.examples else identifier
    slot_cache = SlotCache(len(cfg["slots"]), settle=threaded, keep=4)     # live: a sliding / fading card is identified once it holds still; grey/colour flips reuse their result
    # every card of the library (not only the ~11 with exemplar crops) is named by the card-art matcher, once per new slot picture,
    # on its own thread; confidently named in-game crops are saved as exemplars/<Card>/auto_<hash>.png (live use only: the
    # tests and tools that call run() with the real exemplars folder must not write into it unless config hand_art.learn says so)
    hcfg = cfg.get("hand_art", {})
    hand_namer = None
    if hcfg.get("enabled", True):
        try:
            learn = hcfg.get("learn", threaded and "PYTEST_CURRENT_TEST" not in os.environ)
            hand_namer = HandNamer(shared_hand_art(), len(cfg["slots"]), threaded=threaded,
                                   learn_dir=exemplars_dir if learn else None, log_path=out_dir / "hand_learn.jsonl")
            print(f"hand art matcher: {len(hand_namer.art)} cards, learning {'on' if learn else 'off'}", flush=True)
        except Exception as exc:                  # no library or a broken file: the exemplar reader still works alone
            print(f"hand art matcher unavailable: {exc!r}", flush=True)
    # The vision stages run side by side on this pool, so OpenCV's own worker threads would only fight over the cores;
    # with its default pool several of our threads sat forever inside morphologyEx/connectedComponents (seen once in
    # a 12 s offline run with 12 cores), a hang that stopped latest.json from updating. One OpenCV thread per call fixes both.
    cv2.setNumThreads(1)
    sys.setswitchinterval(0.0005)      # a thread waiting for the GIL otherwise waits up to 5 ms for the Python-level loops of another
    pool = ThreadPoolExecutor(4, thread_name_prefix="clash-vision")
    bg = _BgJobs(threaded)
    bg_latest = _BgJobs(threaded)              # perception round (speed): latest.json is serialised and written off the loop (fast.json stays inline)
    # measured on saved frames (bench of the threaded loop, interleaved runs): starting the badge detector before the towers and the async
    # clock detector both made the loop slower (GIL contention with the tower / hand reads: towers p90 6 -> 24 ms), so both default off
    async_jobs: Optional[dict] = {} if (threaded and dcfg.get("async_clocks", False)) else None
    hand_strip = HandStrip() if threaded else None
    units_first = bool(threaded and cfg.get("units", {}).get("units_first", False))
    game_clock = GameClock()
    draft_ctx: dict = {}
    hud_missing_since: Optional[float] = None
    hud_covered = False
    fix_hud = bool((cfg.get("layout") or {}).get("fix_covered_hud", True))
    fast_path = out_dir / "fast.json"
    # frame-count windows were tuned at 10 Hz; keep them the same length in seconds at a higher rate
    fs = max(1.0, min(hz, 30.0) / 10.0)
    last_write_ms = 0.0
    loop_ema = 0.0
    max_dist = cfg["hash_match_max_distance"]
    hud_streak = 0
    global RUN_ID
    run_id = RUN_ID = time.strftime("%Y%m%d-%H%M%S")
    vote_n, vote_min = max(5, round(5 * fs)), max(3, round(3 * fs))
    name_hist: list[deque] = [deque(maxlen=vote_n) for _ in cfg["slots"]]
    cost_hist: list[deque] = [deque(maxlen=vote_n) for _ in cfg["slots"]]
    next_hist: deque = deque(maxlen=max(5, round(5 * fs)))
    sticky = StickyNames(len(cfg["slots"]))
    name_conf: list = [None] * len(cfg["slots"])         # share of the recent reads that agree with the published name
    unnamed_since: list = [None] * len(cfg["slots"])
    debug_path = out_dir / "slot_debug.jsonl"
    last_debug = 0.0
    tracker = HandTracker(len(cfg["slots"]), max(1, round(cfg["stable_frames"] * fs)), max_dist)
    elixir_hist: deque[float] = deque(maxlen=max(1, round(cfg["elixir_median_frames"] * fs)))
    hud_need = max(3, round(3 * fs))
    seen_unknown: set[int] = set()

    grabber = _Grabber(cfg)
    lcfg = cfg.get("layout", {})
    lay_cache = LayoutCache(enabled=bool(lcfg.get("enabled", True)), recheck_s=float(lcfg.get("recheck_s", 4.0)))
    layout_now = None
    match_start: Optional[float] = None
    last_hud_t = 0.0
    last_timeline = 0.0
    last_frame_save = 0.0
    match_no = 0
    period = 1.0 / hz

    print(f"recording to {out_dir} at {hz} Hz; Ctrl+C to stop", flush=True)
    capt = None
    if threaded:
        capt = _CaptureThread(grabber, idle_period=period)
        capt.start()
    seen_seq = 0
    last_cover_key = None
    prev_frame_mono, prev_loop_ms, prev_timing = None, None, None
    pick_t = 0.0
    t_pick_pc = _pc()
    last_loop_pc = 0.0
    stage_ema: dict[str, float] = {}
    import contextlib
    with (contextlib.nullcontext() if threaded else win.new_capturer()) as sct:
        while stop_event is None or not stop_event.is_set():
            try:
                status = "ok"
                reading = None
                rect = None
                after_write: list[tuple] = []         # file writes that can wait until latest.json is out
                timings: dict[str, float] = {}
                if capt is not None:
                    # a frame newer than the last one analysed; it was grabbed while the previous one was being analysed
                    gap = period - (_mono() - pick_t) if seen_seq else 0.0
                    if gap > 0:
                        time.sleep(gap)                  # hold the rate at `hz`; the capture thread keeps grabbing meanwhile
                    cap, new_seq = capt.next_fresh(seen_seq, max_frame_age_s)
                    if cap is None or new_seq == seen_seq:
                        continue                         # nothing new yet (window search or a stalled grab): look again
                    seen_seq = new_seq
                    if cap.error is not None:
                        raise cap.error
                    loop_start = cap.mono                # the frame's own time: the match clock follows the picture, not the pick-up
                else:
                    loop_start = _mono()
                    cap = grabber.capture(sct)
                    cap.mono = loop_start                # as before: one clock reading per loop
                pick_t = _mono()
                t_pick_pc = _pc()
                status, img, rect = cap.status, cap.img, cap.rect
                timings["capture"] = cap.grab_ms + cap.check_ms
                if status == "ok":
                    # decide now whether the clock detector is due, so it can run on the pool beside the other stages
                    n_clock = max(1, int(dcfg["clock_every_n"]))
                    img, layout_now = lay_cache.rectify(img)        # any window shape -> the standard 730x1200 layout (identity when it is that)
                    clock_due = (clock_on and match_start is not None and loop_start - match_start >= cfg.get("static_learn_s", 1.5)
                                 and (clock_frame + 1) % n_clock == 0)
                    reading = analyze_window_image(img, cfg, fast_ident, timings, slot_cache, pool, clock_due, tower_reader, hand_namer,
                                                   async_jobs=async_jobs, hand_strip=hand_strip, units_first=units_first)
                    lay_cache.report_failure(not (reading.in_battle_hud and reading.elixir is None))
                    if (lcfg.get("auto_resize") == "auto" and layout_now is not None and layout_now.confidence < 0.5
                            and lay_cache.fails >= 10 and grabber.hwnd and win.ensure_aspect(grabber.hwnd, rect)):
                        _say("layout not detected and the readers fail: resized the window to the standard aspect")

                t_wall = cap.wall
                if reading is not None:
                    hud_streak = hud_streak + 1 if reading.in_battle_hud else 0
                percep.frame(status == "ok" and reading is not None and reading.in_battle_hud)
                if reading is not None and reading.in_battle_hud and (match_start is not None or hud_streak >= hud_need):
                    last_hud_t = loop_start
                    hud_lost_t, after_img, after2_img = None, None, None
                    covered_logged = False
                    if match_start is None:
                        match_start = loop_start
                        match_no += 1
                        tracker.reset()
                        for h in name_hist:
                            h.clear()
                        sticky.reset()
                        unnamed_since[:] = [None] * len(unnamed_since)
                        static_units.clear()
                        smoother.reset()
                        friendly_labeler.reset()
                        ghost_filter.reset()
                        friendly_ghosts.reset()
                        spend.reset()
                        percep.reset()
                        if track_typing is not None:
                            track_typing.reset()
                        tower_reader.reset()
                        tower_tracker.reset()
                        slot_cache.reset()
                        if hand_strip is not None:
                            hand_strip.reset()
                        if hand_namer is not None:
                            hand_namer.reset()
                        game_clock = GameClock()
                        hud_missing_since, hud_covered = None, False
                        # perception round: a Triple Draft that completed just before this battle (state/draft_log.jsonl) gives our deck
                        # (a prior for the hand) and the opponent's pool (a prior for typing its troops)
                        try:
                            draft_ctx = draftctx.load_draft_context(out_dir / "draft_log.jsonl", t_wall)
                        except Exception:
                            draft_ctx = {}
                        hprior = draftctx.hand_prior(draft_ctx)
                        if hand_namer is not None:
                            hand_namer.set_prior(hprior)
                        if hasattr(fast_ident, "allowed"):
                            fast_ident.allowed = hprior
                        opp_pool = draftctx.OppPool(draft_ctx)
                        typing_boost.clear()
                        typing_boost.update(opp_pool.boost())
                        if draft_ctx:
                            _append(events_path, {"type": "draft_context", "match": match_no, "deck": draft_ctx.get("deck"),
                                                  "opp_pool": draft_ctx.get("opp_pool"), "opp_rows": draft_ctx.get("opp_rows")})
                        cost_hist[:] = [deque(maxlen=vote_n) for _ in cost_hist]
                        next_hist.clear()
                        clock_tracks.clear()
                        clock_sightings.clear()
                        if dcfg["capture_dataset"]:
                            if dataset is None:
                                dataset = DatasetWriter(out_dir / "dataset", RUN_ID, cfg)
                            dataset.reset()
                        opp = None
                        opp_fed_t = -1e9
                        elixir_hist.clear()
                        _append(events_path, {"type": "match_start", "match": match_no, "wall": t_wall})
                        _say(f"match {match_no} started")
                    t = loop_start - match_start
                    tower_tracker.update(reading.tower_reads, t)
                    tower_pub = tower_tracker.publish()
                    last_hud_img, last_towers = img, tower_pub["towers"]
                    if reading.elixir is not None:
                        elixir_hist.append(reading.elixir)
                    elixir = median(list(elixir_hist))
                    # the published value includes the charging segment (this frame's read while it agrees with the smoothed whole-elixir value);
                    # the spend detector, the game clock and the trackers keep the whole-elixir steps they were built on
                    elixir_live = elixir
                    if elixir is not None and reading.elixir is not None and reading.elixir_frac is not None and abs(reading.elixir - elixir) < 0.5:
                        elixir_live = max(elixir, min(reading.elixir_frac, elixir + 0.99))
                    spend.update(t, elixir, t_wall)
                    game_clock.update(t, elixir)
                    if opp is not None and game_clock.src == "first_step" and abs(opp.clock_offset_s - game_clock.offset) > 0.05:
                        opp.clock_offset_s = game_clock.offset          # the exact game clock (first whole-elixir step of our bar)
                    if reading.elixir is None:
                        hud_missing_since = loop_start if hud_missing_since is None else hud_missing_since
                        if loop_start - hud_missing_since >= HUD_COVER_S:
                            if not hud_covered:
                                _append(events_path, {"type": "hud_covered", "match": match_no, "t": round(t, 2)})
                            hud_covered = True
                            if fix_hud and capt is not None and grabber.hwnd and rect is not None:
                                try:
                                    if win.ensure_aspect(grabber.hwnd, rect):
                                        _say("hand strip covered (taskbar?): moved the game window into the work area")
                                except Exception:
                                    pass
                    else:
                        hud_missing_since, hud_covered = None, False
                    if opp is None and kb is not None and elixir is not None:
                        # the recorder's clock starts a few seconds into the game; our own first elixir reading
                        # (everyone starts on 5) tells how many
                        offset = max(0.0, elixir - kb["elixir"]["start"]) * cards_kb.regen_seconds_per_elixir(kb, 0)
                        if game_clock.offset is not None:
                            offset = game_clock.offset
                        opp = OpponentModel(kb, clock_offset_s=offset)
                        opp.pool = set(draft_ctx.get("opp_pool") or []) or None
                        opp.prior = _draft_prior()      # likely cards from the saved draft rows (None = old behaviour)
                        opp_tracker = OpponentTracker(kb)
                    smoothed = []
                    for i, o in enumerate(reading.slots):
                        name_hist[i].append(o.name if not o.empty else None)
                        name = vote_name(name_hist[i], vote_min, max(2, round(2 * fs)))
                        votes = Counter(n for n in name_hist[i] if n)
                        if name is not None and sticky.names[i] and name != sticky.names[i] and votes[name] < vote_min:
                            name = None          # round 9: a held name is replaced only by a name with the full vote (no 2-frame flips)
                        name = sticky.update(i, o.empty, name)
                        name_conf[i] = None if (o.empty or name is None) else round(votes.get(name, 0) / max(1, sum(1 for n in name_hist[i] if n)), 2)
                        cost_hist[i].append(o.cost if not o.empty else None)
                        ctop = Counter(c for c in cost_hist[i] if c is not None).most_common(1)
                        cost = ctop[0][0] if ctop and ctop[0][1] >= 2 else None
                        if cost is None and name is not None and hand_namer is not None:
                            cost = hand_namer.art.cost_of(name)
                        smoothed.append(o if o.empty else type(o)(o.empty, o.hash, name, cost))
                    if hand_namer is not None:
                        learned = hand_namer.drain_learned()
                        for lname, lkey, lcrop in learned:
                            identifier.add_example(lname, lkey, lcrop)
                        if learned:
                            fast_ident = FastIdentifier(identifier)      # the exemplar path now knows the new in-game looks
                            fast_ident.allowed = draftctx.hand_prior(draft_ctx)
                            slot_cache.reset()
                            if hand_strip is not None:
                                hand_strip.reset()
                    deck_seen.update(o.name for o in smoothed if not o.empty and o.name)
                    next_hist.append(reading.next_card)
                    ntop = Counter(c for c in next_hist if c).most_common(1)
                    next_card = ntop[0][0] if ntop and ntop[0][1] >= 2 else None
                    for ev in tracker.update(t, smoothed, elixir):
                        ev["match"] = match_no
                        _append(events_path, ev)
                        if ev.get("type") == "card_played":
                            friendly_labeler.on_play(ev["t"], ev.get("card"))
                    for i, (slot_obs, crop) in enumerate(zip(tracker.hand(), slot_crops(img, cfg))):
                        if slot_obs and not slot_obs.empty and slot_obs.name is None and slot_obs.hash is not None:
                            if unnamed_since[i] is None:
                                unnamed_since[i] = loop_start
                            # only a card that stays unnamed for 1.5 s is really unknown (the first frames after a deal are not)
                            if loop_start - unnamed_since[i] >= 1.5:
                                key = slot_obs.hash >> 8
                                if key not in seen_unknown:
                                    seen_unknown.add(key)
                                    cv2.imwrite(str(unknown_dir / f"{v.hash_hex(slot_obs.hash)}.png"), crop)
                                if loop_start - last_debug >= 0.5:
                                    last_debug = loop_start
                                    _append(debug_path, {"match": match_no, "t": round(t, 2), "slot": i,
                                                         "top": identifier.rank(crop)})
                        else:
                            unnamed_since[i] = None
                    if loop_start - last_timeline >= cfg["timeline_interval_s"]:
                        last_timeline = loop_start
                        _append(timeline_path, {"match": match_no, "t": round(t, 2), "elixir": elixir,
                                                "elixir_frac": None if elixir_live is None else round(elixir_live, 2),
                                                "towers": tower_pub.get("towers", reading.towers),     # the tracker's values (an unproven empty king bar is None), as in latest.json
                                                "towers_abs": tower_pub.get("towers_abs"),
                                                "towers_src": tower_pub.get("towers_src"), "hp_loss_rate": tower_pub.get("hp_loss_rate"),
                                                "towers_raw": {k: [r.value, r.frac, round(r.digit_conf, 2)] for k, r in reading.tower_reads.items() if r.present},
                                                "towers_max": tower_pub.get("towers_max"), "towers_hidden": tower_pub.get("towers_hidden"),
                                                "game_t": game_clock.snapshot(t)["game_t"]})
                    if t < cfg.get("static_learn_s", 1.5):
                        static_units.extend((d["x"], d["y"]) for d in reading.units)
                    reading.units[:] = filter_static(reading.units, static_units)
                    reading.units[:] = ghost_filter.update(t, reading.units)      # round 9: stationary detections on tower plates/banners
                    reading.units[:] = friendly_ghosts.update(t, reading.units)   # blue badges/plates of our own towers
                    live_clocks: list[dict] = []
                    if clock_on and t >= cfg.get("static_learn_s", 1.5):
                        clock_frame += 1
                        clocks_now = reading.clocks
                        if clocks_now is None and async_jobs is None and clock_frame % max(1, int(dcfg["clock_every_n"])) == 0:
                            clocks_now = detect_deploy_clocks(img, cfg)
                        if clocks_now is not None:      # threaded: the async detector's latest result, whenever it lands
                            zones = cfg.get("units", {}).get("exclude_zones", [])
                            for c in clocks_now:
                                if c["side"] != "opponent_half" or any(
                                        zx0 <= c["x"] <= zx1 and zy0 <= c["y"] <= zy1 for zx0, zy0, zx1, zy1 in zones):
                                    continue
                                tr = next((k for k in clock_tracks if abs(k["x"] - c["x"]) <= 15 and abs(k["y"] - c["y"]) <= 15), None)
                                if tr is None:
                                    clock_tracks.append({"x": c["x"], "y": c["y"], "r": c["r"], "first_t": t, "last_t": t})
                                    clock_sightings.append((t, c["x"], c["y"]))
                                    _append(events_path, {"type": "deploy_clock", "match": match_no, "t": round(t, 2),
                                                          "x": c["x"], "y": c["y"]})
                                else:
                                    tr.update(x=c["x"], y=c["y"], r=c["r"], last_t=t)
                        clock_tracks[:] = [k for k in clock_tracks if t - k["last_t"] <= dcfg["clock_hold_s"]]
                        live_clocks = [k for k in clock_tracks if t - k["last_t"] <= 0.3]
                    t_typing = _pc()
                    if track_typing is not None:
                        track_typing.update(t, reading.units, img, cfg, live_clocks)
                    else:
                        for d in reading.units:
                            if d["team"] == "enemy" and typer.examples:
                                ck = clock_on_unit(d, live_clocks) if live_clocks else None
                                disk = clock_disk_in_crop(img.shape, d, ck, cfg) if ck else None
                                d["type"] = typer.classify(unit_crop(img, d, cfg), exclude_disk=disk)[0]
                    timings["typing"] = (_pc() - t_typing) * 1000.0
                    reading.units[:] = smoother.update(t, reading.units)
                    if track_typing is not None:
                        for d in reading.units:
                            d.update(track_typing.public(d, t))      # type / type_p / candidates / coarse / track id / age / velocity
                            if d.get("tower_box") and d.get("team") == "enemy" and d.get("type") not in GHOST_BUILDINGS:
                                d["type"], d["type_p"] = None, 0.0   # 2026-12-05: the enemy tower princess was published as "Musketeer"
                        reading.units[:] = [d for d in reading.units if not enemy_ghost_on_our_tower(d) and not long_decoration(d)]
                    if opp is not None and t - opp_fed_t >= OPP_FEED_S:
                        opp_fed_t = t
                        enemy_feed = [u for u in reading.units if u["team"] == "enemy"]
                        if dcfg["use_clocks"]:
                            enemy_feed += [{"team": "enemy", "x": k["x"], "y": k["y"], "type": None, "stale": False,
                                            "source": "clock"} for k in clock_tracks]
                        for dep in opp.update(t, enemy_feed):
                            first_t = dep["t"] + 1.0          # the model back-dates by the badge delay
                            near = [c for c in clock_sightings
                                    if abs(c[1] - dep["x"]) <= 60 and abs(c[2] - dep["y"]) <= 60 and abs(c[0] - first_t) <= 2.5]
                            by_clock = bool(near) and dcfg["use_clocks"] and min(c[0] for c in near) <= first_t + 0.15
                            dep["first_seen"] = "clock" if by_clock else "badge"
                            if by_clock:
                                dep["t"] = round(min(c[0] for c in near), 2)     # no badge delay to back out
                            elif near:
                                dep["clock_lead_s"] = round(first_t - min(c[0] for c in near), 2)
                            _append(events_path, {"type": "enemy_deploy", "match": match_no, **{k: v for k, v in dep.items() if not k.startswith("_")}})
                            if opp_tracker is not None:
                                try:
                                    opp_tracker.observe_deploy(dep["t"], dep.get("types") or (), dep.get("units", 1), dep.get("assumed_cost"))
                                except Exception:
                                    pass
                    units = [{k: d[k] for k in ("team", "x", "y", "side", "hp")} for d in reading.units]
                    boost_changed = False
                    for u_out, d in zip(units, reading.units):
                        u_out["type"] = d.get("type")
                        u_out["stale"] = bool(d.get("stale"))
                        for k in UNIT_EXTRA_KEYS:
                            if d.get(k) is not None:
                                u_out[k] = d[k]
                        u_out["gx"], u_out["gy"], u_out["g_src"] = ground_point(u_out)      # perception round: ground position (badge + offset)
                        if u_out["team"] == "enemy" and not u_out["stale"] and u_out.get("type"):
                            boost_changed |= opp_pool.observe(u_out["type"], float(u_out.get("type_p") or 0.0), u_out.get("track_id"))
                    if boost_changed:
                        typing_boost.clear()
                        typing_boost.update(opp_pool.boost())
                        if opp is not None:
                            opp.pool = (set(draft_ctx.get("opp_pool") or []) | opp_pool.seen()) or None
                    if dataset is not None:
                        def _crop_at(x, y, _img=img):
                            return unit_crop(_img, {"x": x, "y": y}, cfg)
                        enemy_now = [d for d in reading.units if d["team"] == "enemy" and not d.get("stale")]
                        sightings = [(d["x"], d["y"], "badge") for d in enemy_now]
                        sightings += [(k["x"], k["y"] - 24, "clock") for k in clock_tracks]
                        dataset.observe(match_no, t, sightings, _crop_at)
                        dataset.tick(t, _crop_at, [(d["x"], d["y"]) for d in enemy_now])
                    if loop_start - last_units_log >= cfg.get("units_log_interval_s", 0.25):
                        last_units_log = loop_start
                        _append(units_path, {"match": match_no, "t": round(t, 2),
                                             "units": [_log_unit(u) for u in units]})
                        # a few crops of enemy units for naming by eye; coarse grid + time bucket limits the count
                        for d in reading.units:
                            cell = (match_no, int(d["x"] // 30), int(d["y"] // 30), int(t // 4))
                            if (d["team"] == "enemy" and cell not in seen_cells and crops_saved < CROPS_PER_RUN
                                    and crops_match.get(match_no, 0) < CROPS_PER_MATCH):
                                seen_cells.add(cell)
                                crops_saved += 1
                                crops_match[match_no] = crops_match.get(match_no, 0) + 1
                                crop_img = unit_crop(img, d, cfg)
                                if crop_img.size:
                                    after_write.append((cv2.imwrite, str(crops_dir / f"{run_id}_m{match_no}_t{int(t*10):05d}_{crops_saved}.png"),
                                                        crop_img))
                                wide_img = unit_crop(img, d, cfg, wide=True)
                                if wide_img.size:
                                    after_write.append((cv2.imwrite, str(wide_dir / f"{run_id}_m{match_no}_t{int(t*10):05d}_{crops_saved}.png"),
                                                        wide_img))
                    # our own units, labelled with the card just played: every match becomes labelled data (wide window, as the enemy crops)
                    for d, flabel in friendly_labeler.update(t, [{**d, **u} for d, u in zip(reading.units, units)]):
                        fimg = unit_crop(img, d, cfg, wide=True)
                        if fimg.size:
                            stem = f"{run_id}_m{match_no}_t{int(t*10):05d}_f{friendly_labeler.saved_run}"
                            after_write.append((cv2.imwrite, str(friendly_dir / f"{stem}.png"), fimg))
                            after_write.append((_write_json, friendly_dir / f"{stem}.json", friendly_sidecar(flabel, d, match_no, t, run_id)))
                    hand = []
                    for i, s in enumerate(tracker.hand()):
                        if s is None:
                            hand.append({"slot": i, "state": "unknown"})
                        elif s.empty:
                            hand.append({"slot": i, "state": "empty"})
                        else:
                            hand.append({"slot": i, "state": "card", "card": s.name, "cost": s.cost, "name_conf": name_conf[i],
                                         "hash": v.hash_hex(s.hash or 0)})
                    hint = enemy_deploy_hint([u for u in units if u["team"] == "enemy"], tower_pub.get("towers_abs"))
                    clock_snap = game_clock.snapshot(t)
                    perception = percep.update(t, units, layout_now, ghost_filter, tower_pub)
                    if hud_covered:
                        perception["poor"] = perception.get("poor", []) + ["hud_covered"]
                    state = {"status": status, "in_match": True, "match": match_no, "t": round(t, 2),
                             "elixir": None if elixir_live is None else round(elixir_live, 2),
                             "elixir_whole": None if elixir is None else round(elixir, 2), "hand": hand,
                             "next_card": next_card, "next_cost": reading.next_cost if next_card else None,
                             "towers": tower_pub.get("towers", reading.towers),
                             "towers_abs": tower_pub.get("towers_abs", {}), "tower_hp_abs": tower_pub.get("towers_abs", {}),
                             "towers_conf": tower_pub.get("towers_conf", {}), "towers_src": tower_pub.get("towers_src", {}),
                             "hp_loss_rate": tower_pub.get("hp_loss_rate", {}), "towers_pending": tower_pub.get("towers_pending", {}),
                             "towers_max": tower_pub.get("towers_max", {}),
                             "last_spend": spend.last, "spends": spend.recent,
                             "perception": perception,
                             "enemy_deploy": hint,
                             "towers_hidden": tower_pub.get("towers_hidden", {}), "tower_threat": tower_threat(tower_pub, hint),
                             "game_t": clock_snap["game_t"], "clock": clock_snap, "hud_covered": hud_covered,
                             "enemy_cards": card_groups(opp.recent_cards(t), units) if opp is not None else [],
                             "draft": ({"deck": draft_ctx.get("deck"), "opp_pool": draft_ctx.get("opp_pool"), "opp_rows": draft_ctx.get("opp_rows"),
                                        "opp_seen": sorted(opp_pool.seen())} if draft_ctx else None),
                             "opponent": _opp_snapshot(opp, opp_tracker, t),
                             "enemy_units": [u for u in units if u["team"] == "enemy"],
                             "friendly_units": [u for u in units if u["team"] == "friendly"], "wall": t_wall}
                else:
                    foreign = status == "ok" and _foreign_frame(img)
                    if foreign and match_start is not None and not covered_logged:
                        covered_logged = True
                        _append(events_path, {"type": "window_covered", "match": match_no, "wall": t_wall})
                    if reading is not None and match_start is not None and not foreign:
                        if hud_lost_t is None:
                            hud_lost_t = loop_start
                        if after_img is None:
                            after_img = img  # first frame without the battle HUD
                        if after2_img is None and loop_start - hud_lost_t >= 2.0:
                            after2_img = img  # the crown banner is on screen around here
                    # a covered or minimized window pauses the match instead of ending it
                    if (match_start is not None and status in ("ok", "window_not_found")
                            and loop_start - last_hud_t > cfg["match_end_grace_s"] + (COVER_MAX_S if foreign else 0.0)):
                        stem = f"{run_id}_m{match_no}"
                        saved = []
                        for suffix, frame in (("last_hud", last_hud_img), ("after_first", after_img),
                                              ("after_2s", after2_img),
                                              ("after_grace", img if reading is not None else None)):
                            if frame is not None:
                                cv2.imwrite(str(ends_dir / f"{stem}_{suffix}.jpg"), frame, [cv2.IMWRITE_JPEG_QUALITY, 80])
                                saved.append(f"{stem}_{suffix}.jpg")
                        # the banner moves on to a results screen after a few seconds, so read every post-HUD frame
                        counts = [you_crowns(f, cfg) for f in (after_img, after2_img, img if reading is not None else None)
                                  if f is not None and "result" in cfg]
                        counts = [c for c in counts if c is not None]
                        crowns = max(counts) if counts else None
                        _append(events_path, {"type": "match_end", "match": match_no,
                                              "duration_s": round(last_hud_t - match_start, 1), "wall": t_wall,
                                              "towers_at_end": last_towers, "towers_abs_at_end": tower_pub.get("towers_abs"),
                                              "towers_max": tower_pub.get("towers_max"),
                                              "you_crowns": crowns,
                                              "result_hint": "three_crown_win" if crowns == 3 else None,
                                              "end_frames": saved})
                        _say(f"match {match_no} ended after {round(last_hud_t - match_start, 1)} s"
                             f" (crowns read: {crowns})")
                        try:
                            from .archive import archive_after_match_async
                            archive_after_match_async(out_dir, run_id, match_no, cfg, lambda exc: _log_error(out_dir, exc))
                        except Exception as exc:  # sorting must never stop the recorder
                            _log_error(out_dir, exc)
                        match_start = None
                        after_img, after2_img, hud_lost_t = None, None, None
                        if hand_namer is not None:
                            hand_namer.set_prior(None)
                        if hasattr(fast_ident, "allowed"):
                            fast_ident.allowed = None
                        draft_ctx = {}
                    state = {"status": status, "in_match": match_start is not None, "match": match_no,
                             "elixir": None, "hand": [], "wall": t_wall}

                _say(f"status {status}")
                cover = getattr(cap, "cover", None)
                cover_key = (status, cover.get("src"), tuple(cover.get("by") or ())) if cover else None
                if cover_key != last_cover_key:
                    last_cover_key = cover_key
                    if cover:
                        # a covering window's title can hold characters the console code page cannot print (errors.log, 31 tracebacks)
                        msg = (f"covered at {cover.get('points')} of 9 points by {cover.get('by')}: "
                               + (f"still reading ({cover.get('src')})" if status == "ok" else "cannot read (occluded)"))
                        print(time.strftime("%H:%M:%S"), msg.encode("ascii", "replace").decode("ascii"), flush=True)
                if cover:
                    state["cover"] = cover
                if layout_now is not None:
                    state["layout"] = layout_now.as_dict()
                state["loop_ms"] = round((_mono() - pick_t) * 1000)      # pick-up of the frame to here
                if rect is not None:
                    # physical pixels, so a player can map reference-window coordinates onto the screen
                    state["window"] = {"left": rect.left, "top": rect.top, "width": rect.width, "height": rect.height}
                    try:
                        state["window"]["screen_w"] = win.user32.GetSystemMetrics(0)
                        state["window"]["screen_h"] = win.user32.GetSystemMetrics(1)
                    except Exception:
                        pass
                # --- timing: milliseconds per stage of THIS frame (`write` is the previous frame's write) ---
                now_pc = _pc()
                accounted = sum(timings.get(k, 0.0) for k in ("hud", "towers", "elixir", "hand", "units", "typing", "clocks"))
                timings["track"] = max(0.0, (now_pc - t_pick_pc) * 1000.0 - accounted)   # smoothing, opponent model, tracker, logs
                timings["write"] = last_write_ms
                for k, val in timings.items():
                    stage_ema[k] = val if k not in stage_ema else stage_ema[k] * 0.9 + val * 0.1
                state["capture_wall"] = t_wall
                state["timing_ms"] = {k: round(timings[k], 2) for k in STAGES if k in timings}
                # a stall: the recorder analysed nothing for a while although the window could be read. Log it with the stage
                # times of the slow frame, so the cause (a slow stage, or the whole process starved by another program) shows.
                if prev_frame_mono is not None and status == "ok" and match_start is not None:
                    gap_s = loop_start - prev_frame_mono
                    if gap_s >= STALL_S:
                        _append(events_path, {"type": "stall", "match": match_no, "gap_s": round(gap_s, 2),
                                              "prev_loop_ms": prev_loop_ms, "prev_timing_ms": prev_timing,
                                              "loop_ms": state["loop_ms"], "wall": t_wall})
                        print(time.strftime("%H:%M:%S"), f"stall: {gap_s:.1f} s without a frame (previous frame took "
                              f"{prev_loop_ms} ms: {prev_timing})", flush=True)
                prev_frame_mono, prev_loop_ms, prev_timing = loop_start, state["loop_ms"], state["timing_ms"]
                state["frame_age_ms"] = round((pick_t - cap.mono) * 1000.0, 1)      # grabbed -> picked up for analysis
                state["timing_avg_ms"] = {k: round(stage_ema[k], 2) for k in STAGES if k in stage_ema}
                if last_loop_pc:
                    inst = 1.0 / max(1e-3, now_pc - last_loop_pc)
                    loop_ema = inst if not loop_ema else loop_ema * 0.9 + inst * 0.1
                last_loop_pc = now_pc
                state["fps"] = round(loop_ema, 1)
                state["latency_ms"] = round((_wall() - t_wall) * 1000.0, 1)     # frame grabbed -> state serialised
                fast = _fast_state(state)
                tw = _pc()
                _atomic_write(fast_path, json.dumps(fast))    # the advisor's compact view lands first
                if bg_latest.pool is not None:
                    bg_latest.submit(lambda st=state: _atomic_write(latest_path, json.dumps(st)))
                else:
                    _atomic_write(latest_path, json.dumps(state))
                last_write_ms = (_pc() - tw) * 1000.0
                for fn, *a in after_write:
                    fn(*a)
                if reading is not None and loop_start - last_frame_save >= cfg["last_frame_interval_s"]:
                    last_frame_save = loop_start
                    bg.submit(cv2.imwrite, str(frame_path), img, [cv2.IMWRITE_JPEG_QUALITY, 70])

            except Exception as exc:  # keep recording; the traceback goes to errors.log
                _log_error(out_dir, exc)
                _say(f"error: {exc!r} (see errors.log)")
                try:
                    _atomic_write(latest_path, json.dumps({"status": "error", "error": repr(exc),
                                                           "in_match": match_start is not None,
                                                           "match": match_no, "wall": _wall()}))
                except Exception:
                    pass
                time.sleep(0.5)
                continue
            if capt is None:
                time.sleep(max(0.0, period - (_mono() - loop_start)))
    if capt is not None:
        capt.stop_flag = True
    for b in (bg_latest, bg):
        if b.pool is not None:
            b.pool.shutdown(wait=True)        # a latest.json write still in flight lands (and its temp file goes) before run() returns
    if track_typing is not None:
        track_typing.close()
    pool.shutdown(wait=False)
