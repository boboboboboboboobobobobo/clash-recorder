"""Per-frame analysis of a window image using the ROI config. Pure and testable."""
from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

import cv2
import numpy as np

from . import vision as v
from .tracker import SlotObs
from .deploy import detect_deploy_clocks
from .towers import TowerReader, read_all
from .units import begin_detect_units, detect_units


def load_config(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


@dataclass(frozen=True)
class FrameReading:
    in_battle_hud: bool
    hud_magenta: float
    elixir: Optional[float]
    slots: list[SlotObs]
    units: list[dict] = field(default_factory=list)
    towers: dict = field(default_factory=dict)      # bar fraction per tower (None = no bar)
    tower_reads: dict = field(default_factory=dict)  # towers.BarRead per tower: fraction, printed HP digits, box
    clocks: Optional[list] = None      # deploy-clock detections, only when analyze_window_image was asked for them
    next_card: Optional[str] = None    # the 'Next' card (art matcher), None when unread
    next_cost: Optional[int] = None
    elixir_frac: Optional[float] = None       # with the charging segment (vision.read_elixir_frac); `elixir` stays the whole-elixir read


class SlotCache:
    """Remember which card each hand slot showed, so the 8 to 20 template matches of `Identifier.identify` run only
    when the slot's picture changed. A slot is compared with the picture it was last identified from on a 20x25
    grey thumbnail; a mean difference under `max_diff` grey levels (a different card, the grey-out when elixir is
    short and a card sliding in all differ by far more) reuses the result, and every `refresh_every`-th reuse is
    identified afresh anyway so a slow drift cannot stick."""

    # Lag round (2026-11-26 23:10): live sample of 1959 in-match states, stage `hand` median 2.9 ms but p90 68.9 ms / max 253 ms (the slowest
    # tail of the loop). A refresh every 12 reuses at ~25-30 Hz re-identified each slot ~2.5 times a second (10 template matches a second for
    # 4 slots, 3-200 ms each on the loaded machine), and several slots could refresh in the same frame. Now a refresh waits 30 reuses (~1 s)
    # and at most `refresh_per_frame` slots refresh in one frame (`new_frame()`); a changed picture is still identified at once.
    # Recorder cycle 2 (2026-11-26 23:25): live sample of 1860 in-match frames AFTER the 30-reuse change: `hand` > 20 ms on 37 % of the frames
    # (median 43 ms when it spiked), loop 42 ms mean vs 32 ms without those frames, fps 18.5 at --hz 30. Two causes: (1) a card sliding into a
    # slot (and a grey-out fading) gives a new picture on every frame for ~0.3 s, and each one was identified (10-40 ms) and its digit read;
    # (2) the periodic refresh, ~2.7 a second for 4 slots at 20 fps. With `settle` (the recorder turns it on) a picture that still differs
    # from the slot's picture in the PREVIOUS frame is not identified yet (`settling()`: the slot reads unnamed for that frame, the name
    # votes and StickyNames hold the published name); the refresh waits 150 reuses (~7 s).
    # Recorder cycle 3: `keep` > 0 also remembers the last `keep` OTHER pictures each slot was identified from (with their name and drop
    # digit). A card in hand flips between its coloured and its greyed picture whenever the elixir crosses its cost, and each flip was a
    # cache miss (identify 10-40 ms + digit read on the loaded machine, the live `hand` p90 of 57 ms). A picture within `max_diff` of one
    # identified before in this slot is the same card in the same state, so its stored result is exactly what identifying it again gives.
    def __init__(self, n: int, max_diff: float = 3.0, refresh_every: int = 150, settle: bool = False, keep: int = 0) -> None:
        self.max_diff, self.refresh_every, self.settle, self.keep = max_diff, refresh_every, settle, keep
        self.alts: list[list[tuple]] = [[] for _ in range(n)]
        self.alt_hits = 0
        self.thumb: list[Optional[np.ndarray]] = [None] * n
        self.name: list[Optional[str]] = [None] * n
        self.cost: list[Optional[int]] = [None] * n       # drop digit read from the same picture (round 9)
        self.reuse: list[int] = [0] * n
        self.last_seen: list[Optional[np.ndarray]] = [None] * n   # the slot's thumbnail in the previous frame (settle rule)
        self.moving: list[bool] = [False] * n
        self.cost_tried: list[bool] = [False] * n         # the drop digit was read (maybe unreadably) for the stored picture
        self.hits = 0
        self.misses = 0
        self.settled_skips = 0
        self.refresh_per_frame = 1
        self.budget: Optional[int] = None                 # None = no per-frame limit (direct use, tests)

    def new_frame(self) -> None:
        self.budget = self.refresh_per_frame

    def reset(self) -> None:
        n = len(self.thumb)
        self.thumb, self.name, self.reuse = [None] * n, [None] * n, [0] * n
        self.cost = [None] * n
        self.last_seen, self.moving = [None] * n, [False] * n
        self.cost_tried = [False] * n
        self.alts = [[] for _ in range(n)]

    def settling(self, i: int) -> bool:
        """True (settle mode only) when slot i missed the cache and its picture also changed since the previous frame: still sliding in or
        fading, so identifying it now is wasted work. Call after `lookup` returned a miss."""
        if self.settle and self.moving[i]:
            self.settled_skips += 1
            return True
        return False

    def lookup(self, i: int, thumb: np.ndarray) -> tuple[bool, Optional[str]]:
        """(True, name) when the slot still shows what it showed when last identified; the name may be None (an
        unrecognised card stays unrecognised for the same picture, and matching it again each frame is the costly case)."""
        prev = self.last_seen[i]
        self.last_seen[i] = thumb
        self.moving[i] = prev is None or float(cv2.absdiff(thumb, prev).mean()) > self.max_diff
        old = self.thumb[i]
        if old is not None and float(cv2.absdiff(thumb, old).mean()) <= self.max_diff:
            if self.reuse[i] < self.refresh_every or (self.budget is not None and self.budget <= 0):
                self.reuse[i] += 1
                self.hits += 1
                return True, self.name[i]
            if self.budget is not None:
                self.budget -= 1                          # this slot's periodic refresh uses the frame's allowance
        elif self.keep:
            for k, (a_thumb, a_name, a_cost, a_tried) in enumerate(self.alts[i]):
                if float(cv2.absdiff(thumb, a_thumb).mean()) <= self.max_diff:
                    del self.alts[i][k]
                    if old is not None:
                        self.alts[i].append((old, self.name[i], self.cost[i], self.cost_tried[i]))
                    self.thumb[i], self.name[i], self.cost[i], self.cost_tried[i] = a_thumb, a_name, a_cost, a_tried
                    self.reuse[i] += 1
                    self.hits += 1
                    self.alt_hits += 1
                    return True, a_name
        self.misses += 1
        return False, None

    def store(self, i: int, thumb: Optional[np.ndarray], name: Optional[str], cost: Optional[int] = None) -> None:
        if self.keep and self.thumb[i] is not None:
            alts = [a for a in self.alts[i] if thumb is None or float(cv2.absdiff(thumb, a[0]).mean()) > self.max_diff]
            if thumb is None or float(cv2.absdiff(thumb, self.thumb[i]).mean()) > self.max_diff:
                alts.append((self.thumb[i], self.name[i], self.cost[i], self.cost_tried[i]))
            self.alts[i] = alts[-self.keep:]
        self.thumb[i], self.name[i], self.reuse[i], self.cost[i] = thumb, name, 0, cost
        self.cost_tried[i] = cost is not None
        if thumb is None:
            self.last_seen[i] = None                      # an empty slot: the next card's first frame is "moving"


# Perception round 2026-11-27 (speed): the whole hand strip is compared with the previous frame first. When neither the four slots nor the
# 'Next' card changed (most frames: a hand changes when a card is played, dealt, or crosses its cost) and every card of the previous reading was
# named, that reading is reused as it is: no per-slot crop, thumbnail, cache lookup, hash or art request. Regions in reference px; the elixir bar
# (y 838-858, x >= 184) is left out so its fill does not count as a change.
HAND_STRIP_REF = (160, 726, 510, 830)
NEXT_STRIP_REF = (80, 810, 125, 862)
STRIP_MAX_DIFF = 1.2            # mean grey difference of the half-size strip (a dealt card, a grey-out or the sheen give 5-40)
STRIP_MAX_REUSE = 45            # read the hand afresh at least every this many frames anyway


class HandStrip:
    def __init__(self) -> None:
        self.prev: Optional[np.ndarray] = None
        self.obs: Optional[list] = None
        self.next: tuple = (None, None)
        self.reuse = 0
        self.hits = 0

    def reset(self) -> None:
        self.prev, self.obs, self.next, self.reuse = None, None, (None, None), 0


def _strip_thumb(img: np.ndarray, ref: tuple, size: tuple) -> np.ndarray:
    parts = []
    for box in (HAND_STRIP_REF, NEXT_STRIP_REF):
        c = v.crop(img, v.scale_box(box, ref, size))
        g = cv2.cvtColor(c, cv2.COLOR_BGR2GRAY)
        parts.append(cv2.resize(g, (max(1, g.shape[1] // 2), max(1, g.shape[0] // 2)), interpolation=cv2.INTER_AREA).ravel())
    return np.concatenate(parts)


def _timed(timings: Optional[dict], key: str, fn, *args):
    """Run fn(*args); store its own run time under `key` (the work time, which a pool hides behind other stages)."""
    t = time.perf_counter()
    try:
        return fn(*args)
    finally:
        if timings is not None:
            timings[key] = (time.perf_counter() - t) * 1000.0


def _thumb(slot_crop: np.ndarray) -> np.ndarray:
    return cv2.resize(cv2.cvtColor(slot_crop, cv2.COLOR_BGR2GRAY), (20, 25), interpolation=cv2.INTER_AREA)


def analyze_window_image(img: np.ndarray, cfg: dict[str, Any], identifier=None,
                         timings: Optional[dict[str, float]] = None,
                         slot_cache: Optional[SlotCache] = None,
                         pool=None, want_clocks: bool = False,
                         tower_reader: Optional[TowerReader] = None, hand_namer=None, async_jobs: Optional[dict] = None,
                         hand_strip: Optional[HandStrip] = None, units_first: bool = False) -> FrameReading:
    """`img` is the BGR capture of the whole game window. `timings`, when given, receives milliseconds per stage
    (hud, towers, elixir, hand, units, clocks; with a pool the units and clocks figures are the time spent waiting for
    them after the hand was done, so the stages sum to the wall time). `slot_cache` skips re-identifying a hand slot
    whose picture did not change. `pool` (a ThreadPoolExecutor) runs the unit detector and the deploy-clock detector
    on other threads while this one reads the hand: OpenCV releases the GIL, and none of the stages needs another's output.
    `hand_namer` (handart.HandNamer) names the slots the exemplar identifier left unnamed from the card-art library (any card, one
    match per new slot picture, off this thread when it was built threaded), supplies each slot's elixir cost and names the
    'Next' card."""
    pc = time.perf_counter
    t0 = pc()

    def lap(key: str) -> None:
        nonlocal t0
        t1 = pc()
        if timings is not None:
            timings[key] = timings.get(key, 0.0) + (t1 - t0) * 1000.0
        t0 = t1

    if img is None or img.shape[0] < 200 or img.shape[1] < 120:
        return FrameReading(False, 0.0, None, [])  # a collapsed or minimized window
    ref = tuple(cfg["ref_size"])
    size = (img.shape[1], img.shape[0])
    bar_cfg = cfg["elixir_bar"]
    hsv_lo, hsv_hi = tuple(bar_cfg["hsv_lo"]), tuple(bar_cfg["hsv_hi"])

    icon = v.crop(img, v.scale_box(tuple(cfg["battle_hud_icon"]["roi"]), ref, size))
    mag = v.magenta_fraction(icon, hsv_lo, hsv_hi)
    icon_ok = mag >= cfg["battle_hud_icon"]["min_magenta_fraction"]
    in_hud = icon_ok
    lap("hud")
    units_job = None
    # recorder cycle 2 tried starting the badge detector before the tower read: live, the tower stage then took 34 ms median instead of 5
    # (GIL contention with the detector's Python loop) and the loop got slower (52 vs 39 ms median); reverted to start after the towers.
    # Perception round: with the tower plates cached (TowerReader reuses an unchanged plate) the tower stage is mostly a few image diffs, so
    # `units_first` starts the detector right after the HUD test when the icon is seen.
    if units_first and pool is not None and icon_ok and "units" in cfg:
        units_job = begin_detect_units(img, cfg, pool)
    towers: dict = {}
    tower_reads: dict = {}
    if "towers" in cfg:
        tower_reads = tower_reader.read(img) if tower_reader is not None else read_all(img, cfg)
        towers = {n: (r.frac if r.present else None) for n, r in tower_reads.items()}
        princess = [towers.get(k) for k in ("enemy_left", "enemy_right", "your_left", "your_right")]
        # a taskbar or popup over the bottom of the window hides the elixir icon but not the tower bars;
        # three readable princess bars mean the battle is still on (menus and result screens show none)
        if not icon_ok and sum(x is not None for x in princess) >= 3:
            in_hud = True

    lap("towers")
    clocks_job = None
    run_units = in_hud and "units" in cfg
    if pool is not None and in_hud:
        if run_units and units_job is None:
            units_job = begin_detect_units(img, cfg, pool)       # the colour profiles run on the pool, finished below
        if want_clocks:
            if async_jobs is None:
                clocks_job = pool.submit(_timed, timings, "clocks_work", detect_deploy_clocks, img, cfg)
            elif async_jobs.get("clocks") is None:
                # perception round (speed): the clock detector (~10 ms) runs beside the next frames and its result is picked up by the first
                # frame that finds it done, instead of every 3rd frame waiting for it
                async_jobs["clocks"] = pool.submit(_timed, None, "clocks_work", detect_deploy_clocks, img, cfg)
        lap("units")                       # the set-up of the detectors (HSV of the arena, job hand-off) counts as units
    elixir = None
    elixir_frac = None
    obs: list[SlotObs] = []
    next_card = next_cost = None
    if in_hud and icon_ok:
        bar = v.crop(img, v.scale_box(tuple(bar_cfg["roi"]), ref, size))
        ex = v.read_elixir_exact(bar, hsv_lo, hsv_hi, bar_cfg["gap_px"], bar_cfg["lead_gap_fraction"], bar_cfg["max_elixir"])
        elixir, elixir_frac = ex if ex is not None else (None, None)     # whole elixir snapped to a separator + charging fraction (vision.read_elixir_exact)
        lap("elixir")
        if slot_cache is not None:
            slot_cache.new_frame()
        strip = None
        if hand_strip is not None:
            strip = _strip_thumb(img, ref, size)
            hs = hand_strip
            if (hs.prev is not None and hs.obs is not None and hs.prev.shape == strip.shape and hs.reuse < STRIP_MAX_REUSE
                    and float(cv2.absdiff(strip, hs.prev).mean()) <= STRIP_MAX_DIFF):
                hs.reuse += 1
                hs.hits += 1
                obs = list(hs.obs)
                next_card, next_cost = hs.next
        if not obs:
          for i, box in enumerate(cfg["slots"]):
              full = v.crop(img, v.scale_box(tuple(box), ref, size))
              crop = v.inner(full, cfg["slot_inner_margin"])
              if v.slot_is_empty(crop, cfg["empty_slot_max_gray_std"]):
                  obs.append(SlotObs(True, None))
                  if slot_cache is not None:
                      slot_cache.store(i, None, None)
                  if hand_namer is not None:
                      hand_namer.clear_slot(i)
              else:
                  name = cost = None
                  thumb = None
                  rcost = None                      # the digit printed in the card's elixir drop (round 9: a name must agree with it)
                  moving = False
                  if identifier is not None:
                      thumb = _thumb(crop) if slot_cache is not None else None
                      hit, name = slot_cache.lookup(i, thumb) if slot_cache is not None else (False, None)
                      if hit:
                          rcost = slot_cache.cost[i]
                      elif slot_cache is not None and slot_cache.settling(i):
                          moving = True             # still sliding in / fading: identify it once the picture holds still (next frame)
                      else:
                          name = identifier.identify(full)[0]
                          if hand_namer is not None:
                              rcost = read_drop_cost(hand_namer.art, full)
                              name = cost_checked(hand_namer.art, name, rcost)
                          if slot_cache is not None:
                              slot_cache.store(i, thumb, name, rcost)
                              slot_cache.cost_tried[i] = hand_namer is not None
                  if hand_namer is not None and not moving:
                      if name is None:
                          name, cost = hand_namer.name_for(i, full, thumb)
                          if (rcost is None and thumb is not None and slot_cache is not None and slot_cache.cost[i] is None
                                  and not slot_cache.cost_tried[i]):
                              # recorder cycle 2: once per picture; an unreadable (greyed) digit was re-read on every frame
                              rcost = read_drop_cost(hand_namer.art, full)
                              slot_cache.cost[i] = rcost
                              slot_cache.cost_tried[i] = True
                          name = cost_checked(hand_namer.art, name, rcost if rcost is not None else cost)
                      cost = rcost if rcost is not None else (cost if cost is not None else (hand_namer.art.cost_of(name) if name else None))
                  obs.append(SlotObs(False, v.dhash(crop), name, cost))
          if hand_namer is not None:
              next_card, next_cost = hand_namer.next_for(img)
          if hand_strip is not None:
              hand_strip.reuse = 0
              done = all(o.empty or o.name is not None for o in obs) and len(obs) == len(cfg["slots"])
              hand_strip.prev = strip if done else None
              hand_strip.obs = list(obs) if done else None
              hand_strip.next = (next_card, next_cost)
        lap("hand")
    if units_job is not None:
        units = units_job()
    else:
        units = detect_units(img, cfg) if run_units else []
    lap("units")
    clocks = None
    if async_jobs is not None and async_jobs.get("clocks") is not None and async_jobs["clocks"].done():
        job = async_jobs.pop("clocks")
        try:
            clocks = job.result()
        except Exception:
            clocks = []
    if clocks_job is not None:
        clocks = clocks_job.result()
    elif want_clocks and in_hud:
        clocks = detect_deploy_clocks(img, cfg)
    if clocks is not None:
        lap("clocks")
    if not in_hud:
        towers, tower_reads = {}, {}
    return FrameReading(in_hud, mag, elixir, obs, units, towers, tower_reads, clocks, next_card, next_cost, elixir_frac=elixir_frac)


def read_drop_cost(art, full: np.ndarray) -> Optional[int]:
    """The elixir cost printed in the card's drop (coloured or greyed) when the digit is read with confidence, else None."""
    try:
        from .cardart import DIGIT_CONF
        c, conf = art.read_cost(full)
        return int(c) if c is not None and conf >= DIGIT_CONF else None
    except Exception:
        return None


def cost_checked(art, name: Optional[str], read_cost: Optional[int]) -> Optional[str]:
    """Drop a name whose library cost differs from a confidently read drop digit: 20261126-210146 m1 slot 3 held the 6-elixir Goblin Giant and was
    named Minions (3), Lightning (6, but another picture) and Giant (5) in turn; a 6-cost drop can never be Minions."""
    if name is None or read_cost is None:
        return name
    lib = art.cost_of(name)
    return name if lib is None or int(lib) == int(read_cost) else None


def slot_crops(img: np.ndarray, cfg: dict[str, Any]) -> list[np.ndarray]:
    ref = tuple(cfg["ref_size"])
    size = (img.shape[1], img.shape[0])
    return [v.crop(img, v.scale_box(tuple(b), ref, size)) for b in cfg["slots"]]
