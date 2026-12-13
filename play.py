"""Fast executor: read the recorder's state, ask advise.py for a plan, and drag the cards itself.

    python play.py --mode training|friendly|bots [--dry-run] [--hz 50]

Run it next to `python -m clash_recorder run`. Intended for the Training Camp, friendly battles, and low-trophy
matches that you know are against Supercell's matchmaking bots (`--mode bots`).
`--mode` is required and is a statement by YOU, not a check: the screen does not reliably show whether a
battle is ladder, friendly or training (measured: the trophy icon is not a discriminator), so this program
cannot tell. Stop it with F9, or Ctrl+C. It also pauses while the game window is not in front.

Per tick it checks, in order: kill key, state freshness, recorder status, battle on, game window in front,
cooldowns. Only then does it act, and only inside the game window's rectangle. Every action is logged with
its latency to state/exec_log.jsonl.
"""
from __future__ import annotations

import argparse
import json
import math
import random
import re
import sys
import time
import types
from collections import deque
from pathlib import Path
from typing import Any, Callable, Optional

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import advise  # noqa: E402
import engine_hook  # noqa: E402  (config.json "engine": advise | planner | shadow; planner.py)
from clash_recorder.inputs import VK_F9, inside  # noqa: E402

MAX_STATE_AGE_S = 0.6        # a state older than this is not acted on
SPEND_VISIBLE_S = 1.8        # until this long after a batch the elixir bar may still show the pre-spend value
MIN_LOCKOUT_S = 0.35         # least wait after a batch even when its drags are already confirmed (round 8: was 0.6; the full lockout still applies while a drag is unconfirmed)
PLAY_LOCKOUT_S = 1.8         # after a batch of plays: the elixir bar takes up to ~1.8 s to show the spend. Round 4: on 428 unique drags of 13 recorded
                             # matches, a play on ANOTHER slot less than 2 s after a landed one registered 73 % of the time (n=45) against 93 % at 4 s or more
                             # (n=86); same slot 95 %. A hypothesis (the card UI is still animating), not a proven cause; it was 1.0 s
SLOT_LOCKOUT_S = 2.0         # a slot that was just played shows the old card for a moment
GAP_BETWEEN_PLAYS_S = 0.10
MAX_PLAYS_PER_BATCH = 3
EXPLORE_P = 0.8              # share of quiet-board plays that try another troop or the other lane (data for the trained scorer); a file state/explore_off turns it off.
                             # 2026-12-08: at 0.35 it fired 25 times in ~32 matches (0.78 / match, so ~2.2 eligible quiet plays a match); 0.8 should give
                             # ~1.8-2 / match, i.e. ~300 pairs in ~150 matches (estimate from those logs, not yet measured at 0.8)
EXPLORE_MAX_PER_MATCH = 4    # never more than this many explore plays in one match
EXPLORE_GREEDY = 0.75        # share of explore plays that take the alternative the scorer is least sure of / disagrees with most; the rest uniform
EXPLORE_FROM_S = 30.0        # not in the opening
EXPLORE_UNTIL_S = 150.0      # not in the last stretch of a match
EXPLORE_CLEAR_Y = 300.0      # no enemy unit at or below this line (reference px; the river is 386)


VEL_WINDOW_S = 1.0           # velocity is fitted over the last second of a unit's track
VEL_MIN_SPAN_S = 0.4         # ... and only when the track covers at least this long (else the unit counts as still)
VEL_NOISE_PX_S = 5.0         # slower than this is detection jitter (stationary units wobble by 1-3 px), not motion
VEL_MAX_PX_S = 120.0         # about 6.5 tiles/s sideways: a faster fit is a mismatch (a swarm mislink); also the link gate between two ticks
LINK_SLACK_PX = 14.0
TRACK_FORGET_S = 1.0
STILL_PX = 14.0              # a unit that stays within this of its anchor point is standing still (a moving unit leaves it within a second)
CONFIRM_TIMEOUT_S = 2.2      # a drag whose card slot and elixir have not changed by now did not register (SPEND_VISIBLE_S is 1.8)
CONFIRM_ELIXIR_SLACK = 1.2   # the elixir bar reads in whole steps and regenerates: "dropped by the cost" means within this much of it
SPEND_CONFIRM_SLACK = 0.5    # round 9: the recorder's spends log (drops after the click) must add up to the cost within this much
MAX_TRIES = 2                # a card whose drag did not register is tried once more (never more: two failures in a row mean something else is wrong)
STALE_ELIXIR_S = 5.6         # the bar changes every 2.8 s (1.4 s in double elixir): the SAME value for at least two elixir ticks (5.6 s; 2.8 s in double elixir),
STALE_ELIXIR_DOUBLE_S = 2.8  # below 10, with no play in the last SPEND_SHOWN_S and none unconfirmed, means the read is frozen (172930_m1: 8.1 for 24 s while
                             # the executor kept planning on it). Round 7: 3.2 s fired right after plays (a read flat after a spend is normal: 203539_m1 twice)
                             # and a stale read no longer stops play: the executor plans on the frozen value minus EVERY play made since it froze
SPEND_SHOWN_S = 4.0          # a confirmed drag's cost is subtracted from the read until the bar shows it, but for 4 s at most
RECOVER_AFTER = 2            # consecutive unconfirmed drags with an unchanged elixir read that trigger the recovery (round 5, R12)
RECOVER_PAUSE_S = 1.0        # no plays this long after a recovery
FOCUS_RETRY_S = 2.0          # first re-focus interval; doubles on each failure up to FOCUS_RETRY_MAX_S
FOCUS_RETRY_MAX_S = 8.0
DEAD_SLOT_S = 45.0           # a hand slot unplayed this long (and affordable, advisor holding) is played by the fallback (R7)
FALLBACK_SPARE = 4.0         # the fallback leaves this much elixir (2.0 until 2026-12-04: 23 of 25 timer plays went out at 5.5-6.6 elixir and left 2-3)
LONG_DEAD_S, LONG_DEAD_SPARE, LONG_DEAD_COST = 60.0, 2.0, 6   # 2026-12-06 (draft loss 110059_m1: Wizard and a fourth card never left the hand in 152 s):
#                                                                  a slot unplayed this long may hold a dearer card (5-6 elixir, which then leaves 2) or a building
FALLBACK_GAP_S = 20.0        # one fallback per this long (was 10 s: 183209_m3 45-67 s, three in a row = 12 elixir on idle cards)
RETRY_COOLOFF_S = 5.0        # after MAX_TRIES failures that slot/card is left alone this long so the other cards can be played
FAST_POLL_S = 0.004          # during a match the loop looks for a new recorder frame this often (a stat of two files) instead of sleeping 1/hz blind
TICK_ERROR_LIMIT = 50        # consecutive ticks that raised before the executor gives up (the panel's watchdog then restarts it)


def acquire_single_instance(path: Path):
    """Hold an exclusive lock on `path` for the life of the process; return the open handle, or None when another executor holds it.
    state/exec_log.jsonl shows why: in the 10:46 session two executors ran at once and 168 of the 545 logged batches were the same
    play twice, 20-40 ms apart (two programs moving one mouse). The lock dies with the process, so a crash never leaves it stuck."""
    path.parent.mkdir(parents=True, exist_ok=True)
    f = open(path, "a+")
    try:
        if sys.platform == "win32":
            import msvcrt
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        f.close()
        return None
    return f


class MotionTracker:
    """Short history of enemy units, linked tick to tick by nearest neighbour, giving each unit a velocity in reference px/s.

    update(units, t) returns copies of the units with `vx`, `vy` added (0 when the track is too short). Stale ghosts are passed
    through untouched, and a unit whose type differs from its track's (both known) is never linked to it."""

    def __init__(self) -> None:
        self.tracks: list[dict] = []
        self._next_id = 0

    def update(self, units: list[dict], t: float) -> list[dict]:
        live = [i for i, u in enumerate(units) if not u.get("stale") and isinstance(u.get("x"), (int, float))
                and isinstance(u.get("y"), (int, float))]
        self.tracks = [k for k in self.tracks if 0 <= t - k["pts"][-1][0] <= TRACK_FORGET_S]
        pairs = []
        for ti, k in enumerate(self.tracks):
            lt, lx, ly = k["pts"][-1]
            gate = VEL_MAX_PX_S * max(t - lt, 0.0) + LINK_SLACK_PX
            for i in live:
                u = units[i]
                if k["type"] and u.get("type") and k["type"] != u["type"]:
                    continue
                d = math.hypot(u["x"] - lx, u["y"] - ly)
                if d <= gate:
                    pairs.append((d, ti, i))
        used_t: set[int] = set()
        link: dict[int, dict] = {}
        for d, ti, i in sorted(pairs):
            if ti in used_t or i in link:
                continue
            used_t.add(ti)
            link[i] = self.tracks[ti]
        out = [dict(u) for u in units]
        for i in live:
            u = units[i]
            k = link.get(i)
            if k is None:
                self._next_id += 1
                k = {"id": self._next_id, "type": u.get("type"), "pts": deque(maxlen=12), "anchor": (t, float(u["x"]), float(u["y"]))}
                self.tracks.append(k)
            if u.get("type"):
                k["type"] = u["type"]
            if not k["pts"] or t > k["pts"][-1][0]:
                k["pts"].append((t, float(u["x"]), float(u["y"])))
            out[i]["vx"], out[i]["vy"] = self._velocity(k["pts"], t)
            out[i]["tid"] = k["id"]                         # track id, so a replay can follow one unit across ticks
            at, ax, ay = k["anchor"]
            if math.hypot(u["x"] - ax, u["y"] - ay) > STILL_PX:
                k["anchor"] = (t, float(u["x"]), float(u["y"]))
                at = t
            out[i]["still_s"] = round(t - at, 1)            # how long it has stood on one spot: advise.py drops typed units that never move (ghosts)
        return out

    @staticmethod
    def _velocity(pts, t: float) -> tuple[float, float]:
        recent = [p for p in pts if t - p[0] <= VEL_WINDOW_S]
        if len(recent) < 2 or recent[-1][0] - recent[0][0] < VEL_MIN_SPAN_S:
            return 0.0, 0.0
        n = len(recent)
        mt = sum(p[0] for p in recent) / n
        den = sum((p[0] - mt) ** 2 for p in recent)
        if den <= 0:
            return 0.0, 0.0
        vx = sum((p[0] - mt) * p[1] for p in recent) / den
        vy = sum((p[0] - mt) * p[2] for p in recent) / den
        sp = math.hypot(vx, vy)
        if sp < VEL_NOISE_PX_S or sp > VEL_MAX_PX_S:
            return 0.0, 0.0
        return round(vx, 1), round(vy, 1)


class Executor:
    def __init__(self, kb: dict, backend: Any, mode: str, dry_run: bool, log: Callable[[dict], None],
                 game_root: Callable[[], Optional[int]]) -> None:
        self.kb, self.backend, self.mode, self.dry_run, self.log = kb, backend, mode, dry_run, log
        self.game_root = game_root
        self.last_batch_t = -1e9
        self.slot_t: dict[int, float] = {}
        self.last_spent = 0.0       # elixir the last batch spent; subtracted while the bar may not show it yet
        self.stopped = False
        self.plays_done = 0
        self.explore_p = 0.0            # main() sets EXPLORE_P; 0 keeps every play the advisor's own
        self.rng = random.Random()
        self.focus = True
        self.last_focus_t = -1e9
        self.skips: dict[str, int] = {}
        self.memory: dict = {}          # advise.py's memory between calls (last push lane, answered groups, last Arrows)
        self.motion = MotionTracker()
        self.drag_s = advise.DRAG_LATENCY_S
        self.last_wall = None
        self.last_enemies: list[dict] = []
        self.pending: list[dict] = []   # drags not yet seen to register: slot, card, cost, t, elixir_before, hand_card
        self.confirmed = 0
        self.unconfirmed = 0
        self.retries = 0                # drags repeated because the first did not register
        self.gave_up = 0                # slot/card pairs left alone after MAX_TRIES failures
        self.fail_streak: dict[tuple, int] = {}      # (slot, card) -> consecutive drags that did not register
        self.retry_slots: set[int] = set()          # slots whose last drag failed while the card was still there and affordable
        self.cooloff: dict[int, float] = {}          # slot -> time before which it is not played again
        self.spends: list[dict] = []                 # plays whose cost the bar may not show yet: slot, t, cost, before, cum, status
        self.elx_val: Optional[float] = None         # stale-read detector: last elixir value and when it last changed
        self.elx_t = 0.0
        self.stale = False
        self.stale_spent = 0.0                       # elixir spent by our own plays since the read froze
        self.unconf_elixir: list[float] = []         # elixir read at each consecutive unconfirmed drag (cleared by a confirmed one)
        self.pause_until = -1e9
        self.focus_fails = 0                         # consecutive failed focus attempts (backoff)
        self.deck_path: Optional[Path] = ROOT / "state" / "deck_applied.json"
        self.match_key: Any = None
        self.match_t0 = 0.0
        self.ended_at: Optional[float] = None
        self.names_seen: set = set()
        self.slot_played: dict[int, float] = {}
        self.last_fallback_t = -1e9
        self.unfocused_logged = False
        self.cross: dict = {}            # round 8: track_id -> executor time the track was first seen at or past the river (reaction_ms)
        self.last_hold_key, self.last_hold_t = "", -1e9
        self.m = self._new_match_counters()
        self.in_match_seen = False
        self.err_seen: set = set()       # (memory key, text) of advisor errors already logged this match

    def _log_advisor_errors(self) -> None:
        """advise.py catches the exception of each rule round and leaves only memory["rNN_error"] = repr(exc); the memory is wiped at
        the end of the match and was never written anywhere, so a rule that raised on every tick was invisible (2026-12-05: no such
        entry exists in any log under state/). Each distinct error is logged once per match and counted in the match summary."""
        mem = self.memory
        if not isinstance(mem, dict):
            return
        for k in [k for k in mem if isinstance(k, str) and k.endswith("_error")]:
            key = (k, str(mem.get(k))[:300])
            if key in self.err_seen:
                continue
            self.err_seen.add(key)
            self.m["advisor_errors"] = self.m.get("advisor_errors", 0) + 1
            self.log({"event": "advisor_error", "key": k, "error": key[1], "match": self.match_key})

    @staticmethod
    def _new_match_counters() -> dict:
        return {"plays": 0, "confirmed": 0, "unconfirmed": 0, "stale_skips": 0, "focus_failures": 0, "recoveries": 0,
                "retries": 0, "gave_up": 0, "fallback_plays": 0, "named_guesses": 0}

    def _end_match(self, now: float) -> None:
        """Per-match executor health into the log (the dashboard reads it), then a clean slate for the next match."""
        if not self.in_match_seen:
            return
        c = self.m
        tot = c["confirmed"] + c["unconfirmed"]
        self.log({"event": "match_summary", "match": self.match_key, **c, "confirm_rate": round(c["confirmed"] / tot, 3) if tot else None,
                  "duration_s": round(max(0.0, now - self.match_t0), 1)})
        self.m = self._new_match_counters()
        self.in_match_seen = False
        self.spends, self.pending = [], []
        self.elx_val, self.stale, self.stale_spent = None, False, 0.0
        self.unconf_elixir = []
        self.names_seen, self.slot_played = set(), {}
        self.fail_streak.clear()
        self.retry_slots.clear()
        self.cooloff.clear()
        self.memory = {}
        self.err_seen = set()

    def _check_pending(self, state: dict, now: float) -> None:
        """Did each drag register? Yes when its slot no longer shows the card we dragged (empty or a new card) or the elixir bar dropped
        by about the cost. No when CONFIRM_TIMEOUT_S passes with neither. Measured on state/exec_log.jsonl against the recorder's
        card_played events: 20 % of the unique drags in 10 bot matches never registered, 45 % of them in the two losses."""
        if not self.pending:
            return
        hand = state.get("hand") or []
        elixir = state.get("elixir")
        keep = []
        for pd in self.pending:
            slot = pd["slot"]
            h = hand[slot] if slot < len(hand) else {}
            changed = (h.get("state") != "card") or (h.get("card") != pd["hand_card"])
            dropped = (isinstance(elixir, (int, float)) and isinstance(pd["elixir_before"], (int, float))
                       and elixir <= pd["elixir_before"] - pd["cost"] + CONFIRM_ELIXIR_SLACK)
            dropped = dropped or self._spend_seen(state, pd)
            if now - pd["t"] > 0.25 and (changed or dropped):
                self.confirmed += 1
                self.m["confirmed"] += 1
                self.unconf_elixir = []
                for sp in self.spends:
                    if sp["slot"] == slot and sp["status"] == "pending":
                        sp["status"] = "confirmed"
                        break
                self.fail_streak.pop((slot, pd["card"]), None)
                self.retry_slots.discard(slot)
                self.log({"event": "confirmed", "card": pd["card"], "slot": slot, "after_s": round(now - pd["t"], 2),
                          "retry": bool(pd.get("retry"))})
            elif now - pd["t"] >= CONFIRM_TIMEOUT_S:
                self.unconfirmed += 1
                self.m["unconfirmed"] += 1
                self.spends = [sp for sp in self.spends if not (sp["slot"] == slot and sp["status"] == "pending")]
                if isinstance(elixir, (int, float)):
                    self.unconf_elixir.append(float(elixir))
                self.slot_t.pop(slot, None)          # the slot is free to be tried again; advise.py decides whether to
                self.memory["play_failures"] = self.memory.get("play_failures", 0) + 1
                key = (slot, pd["card"])
                self.fail_streak[key] = streak = self.fail_streak.get(key, 0) + 1
                # SAFE to repeat only when the slot STILL shows the card we dragged (so it cannot have been played and replaced: nothing is
                # spent twice) and the bar has not dropped; the advisor then decides again on the fresh state, so a stale plan is never repeated
                still_there = (h.get("state") == "card" and h.get("card") == pd["hand_card"] and not dropped)
                if still_there and streak < MAX_TRIES:
                    self.retry_slots.add(slot)
                else:
                    self.retry_slots.discard(slot)
                    if streak >= MAX_TRIES:
                        self.gave_up += 1
                        self.m["gave_up"] += 1
                        self.cooloff[slot] = now + RETRY_COOLOFF_S
                        self.fail_streak.pop(key, None)
                        self.log({"event": "gave_up", "card": pd["card"], "slot": slot, "cooloff_s": RETRY_COOLOFF_S})
                self._forget_play(pd["card"])
                self._release(False)                 # a button the game still thinks is down would swallow the next drag
                self.log({"event": "unconfirmed", "card": pd["card"], "slot": slot, "cost": pd["cost"],
                          "elixir_before": pd["elixir_before"], "elixir_now": elixir, "streak": streak,
                          "retry_next": slot in self.retry_slots, "still_in_slot": still_there, "retry": bool(pd.get("retry"))})
            else:
                keep.append(pd)
        self.pending = keep

    @staticmethod
    def _spend_seen(state: dict, pd: dict) -> bool:
        """Round 9: the recorder's own elixir-drop log (state['spends'] / state['last_spend'], {wall, drop}) shows this drag: the drops recorded after the
        click add up to the batch's cumulative cost so far (a 3-cost card often shows as 1.0 + 1.9 because the bar regenerates meanwhile)."""
        w0 = pd.get("wall")
        if not isinstance(w0, (int, float)) or not pd.get("cost"):
            return False
        sp = list(state.get("spends") or [])
        ls = state.get("last_spend")
        if isinstance(ls, dict) and ls not in sp:
            sp.append(ls)
        got = sum(float(s.get("drop") or 0.0) for s in sp if isinstance(s, dict) and isinstance(s.get("wall"), (int, float)) and s["wall"] >= w0 - 0.05)
        return got > 0.5 and got >= float(pd.get("cum") or pd["cost"]) - SPEND_CONFIRM_SLACK

    def _release(self, force: bool) -> None:
        rel = getattr(self.backend, "release", None)
        if callable(rel):
            try:
                rel(force=True) if force else rel()
            except TypeError:
                rel()

    def _recover(self, now: float, gr: Optional[int]) -> None:
        """R12: two drags in a row did not register and the elixir read has not moved: something is stuck (window moved, button held, focus
        lost, frozen recorder). Re-find the window, force a mouse-up, re-focus, pause briefly, then carry on with fresh reads."""
        self.m["recoveries"] += 1
        root = self.game_root() or gr
        self._release(True)
        focused = None
        if root is not None and not self.dry_run:
            try:
                focused = bool(self.backend.bring_to_front(root))
            except Exception:
                focused = False
        self.pending = []
        self.spends = []
        self.unconf_elixir = []
        self.retry_slots.clear()
        self.pause_until = now + RECOVER_PAUSE_S
        self.log({"event": "recovery", "window_found": root is not None, "focused": focused})

    def _name_unnamed(self, state: dict) -> dict:
        """A card the recorder cannot name (the Goblin Cage had no exemplar: `card` null in 262 of 266 draws) is still a card in its slot.
        When exactly one card of the deck has never been named in any hand this match, the one unnamed ready slot is that card."""
        hand = state.get("hand") or []
        for h in hand:
            if h.get("state") == "card" and h.get("card"):
                self.names_seen.add(h["card"])
        unnamed = [h for h in hand if h.get("state") == "card" and not h.get("card")]
        if len(unnamed) != 1:
            return state
        deck: list = []
        try:
            deck = list(advise.load_draft_deck(state) or [])      # a Triple Draft match: the drafted deck, never the ladder deck (draft agent 2026-11-27)
        except Exception:
            deck = []
        try:
            if not deck and self.deck_path is not None and self.deck_path.exists():
                deck = list(json.loads(self.deck_path.read_text(encoding="utf-8")).get("deck") or [])
        except (OSError, ValueError):
            deck = []
        deck = deck or list(self.kb.get("your_deck_inferred") or [])
        if any(n not in deck for n in self.names_seen):
            # round 18 (150658_m2 135.8 s): the deck file was stale (Spear Goblins listed, Knight in the real deck), so 'Spear Goblins' was the one
            # card never named and every lone unnamed slot became Spear Goblins: the real Arrows was dragged behind our left tower as a troop.
            # A hand name outside the file means the file is not this deck: no guess.
            self.m["stale_deck_guards"] = self.m.get("stale_deck_guards", 0) + 1
            return state
        missing = [c for c in dict.fromkeys(deck) if c not in self.names_seen]
        if len(missing) != 1:
            return state
        rc = unnamed[0].get("cost")
        mc = (self.kb.get("cards", {}).get(missing[0]) or {}).get("cost")
        if isinstance(rc, (int, float)) and not isinstance(rc, bool) and isinstance(mc, (int, float)) and int(rc) != int(mc):
            return state                    # round 18: the slot's read cost is not the guessed card's cost
        new_hand = [dict(h, card=missing[0], guessed=True) if h is unnamed[0] else h for h in hand]
        self.m["named_guesses"] += 1
        return {**state, "hand": new_hand}

    def _note_crossings(self, state: dict, now: float) -> None:
        """Round 8: remember when each enemy track was first seen at or past the river, so a play can log its reaction time."""
        seen = set()
        for u in state.get("enemy_units") or []:
            tid, y = u.get("track_id"), u.get("y")
            if tid is None or not isinstance(y, (int, float)) or u.get("stale"):
                continue
            seen.add(tid)
            if y >= advise.RIVER_Y and tid not in self.cross:
                self.cross[tid] = now      # first time WE saw it past the river
        for tid in [k for k in self.cross if k not in seen and now - self.cross[k] > 12.0]:
            self.cross.pop(tid, None)

    def _reaction(self, state: dict, lane: Optional[str], now: float) -> dict:
        """Time from the enemy's river crossing (and from its first sighting) to this drag, for the unit in `lane` that crossed earliest."""
        best = None
        for u in state.get("enemy_units") or []:
            tid, x = u.get("track_id"), u.get("x")
            if tid is None or tid not in self.cross or not isinstance(x, (int, float)) or u.get("stale"):
                continue
            if lane in ("left", "right") and ("left" if x < advise.CENTER_X else "right") != lane:
                continue
            if best is None or self.cross[tid] < best[0]:
                best = (self.cross[tid], float(u.get("age_s") or 0.0))
        if best is None:
            return {}
        return {"reaction_ms": round((now - best[0]) * 1000), "track_age_s": round(best[1] + (now - best[0]), 2)}

    def _log_hold(self, state: dict, why: str, now: float) -> None:
        """Round 8: holds with enemies on the board were never logged, so a slow reaction could not be explained afterwards."""
        if not any(isinstance(u.get("y"), (int, float)) and u["y"] >= advise.ARROW_Y and not u.get("stale") for u in state.get("enemy_units") or []):
            return
        key = re.sub(r"[\d.]+", "#", why)
        if key == self.last_hold_key and now - self.last_hold_t < 2.0:
            return
        self.last_hold_key, self.last_hold_t = key, now
        self.log({"event": "hold", "t": state.get("t"), "elixir": state.get("elixir"), "why": why[:300]})

    def _fallback_plan(self, state: dict, elixir: float, now: float) -> list[dict]:
        """R7: the advisor held, yet a slot has not been played for DEAD_SLOT_S and its card is affordable with a spare: play it in the
        lane of the nearest enemy (default left) at the usual defensive spot. Never two fallbacks within 10 s."""
        if now - self.match_t0 < DEAD_SLOT_S or now - self.last_fallback_t < FALLBACK_GAP_S:
            return []
        win = state["window"]
        best = None
        for h in state.get("hand") or []:
            if h.get("state") != "card" or not h.get("card"):
                continue
            slot, name = h["slot"], h["card"]
            cost = (self.kb["cards"].get(name) or {}).get("cost")
            if cost is None:
                try:
                    import cardlogic
                    cost = cardlogic.cost_of(name, self.kb)      # any card in the research data, not only cards.json
                except Exception:
                    cost = None
            long = now - max(self.slot_played.get(slot, self.match_t0), self.match_t0) >= LONG_DEAD_S
            if cost is None or cost > (LONG_DEAD_COST if long else 4) or elixir - cost < (LONG_DEAD_SPARE if long and cost >= 5 else FALLBACK_SPARE):
                continue
            if advise.is_spell_card(name) or advise.card_role(name) == "building_siege":
                continue            # round 8: a spell is never "cycled" blindly
            if advise.card_role(name) == "building_pull" and not long:
                continue            # (211008: Goblin Cage into the lane without enemies); after LONG_DEAD_S it goes to the central tile
            try:
                import cardlogic as _cl
                kind = _cl.profile(name, self.kb).kind
                if kind == "spell" or (kind == "building" and not long):
                    continue
            except Exception:
                pass
            if self.slot_t.get(slot, -1e9) + SLOT_LOCKOUT_S > now or self.cooloff.get(slot, -1e9) > now:
                continue
            if name in advise.R28_WC:
                continue        # 2026-12-06: the win condition is the advisor's to send (escort, guarded-lane and pocket rules); the timer never plays it
            idle = now - max(self.slot_played.get(slot, self.match_t0), self.match_t0)
            if idle >= DEAD_SLOT_S and (best is None or idle > best[0]):
                best = (idle, slot, name, cost)
        if best is None:
            return []
        idle, slot, name, cost = best
        lane = self._fallback_lane(state)
        tx, ty = advise.LANE_X[lane], advise.MY_TOWER_Y - 70
        try:
            import adv_place as _ap
            if _ap.is_building(name):
                from clash_recorder import tiles as _T
                tx, ty = _T.tile_to_ref(_ap.BUILDING_COL[lane], _ap.BUILDING_ROW)      # the central pull tile, 4 from the river
        except Exception:
            pass
        try:
            import cardlogic as _cl
            d = _cl.dead_slot_play(name, {"elixir": elixir, "reserve": 0.0, "lane": lane, "kb": self.kb, "enemies": [], "safe": True, "waited_s": idle})
            if d is not None:
                tx, ty, lane = d["x"], d["y"], d["lane"]
        except Exception:
            pass
        return [{"action": "play", "slot": slot, "card": name, "cost": cost, "lane": lane,
                 "from_frame": advise.to_frame(advise.SLOT_CENTERS_X[slot], advise.SLOT_Y, win, 1.0),
                 "to_frame": advise.to_frame(tx, ty, win, 1.0), "to_ref": [round(tx), round(ty)],
                 "why": f"fallback: slot {slot} ({name}) unplayed for {idle:.0f}s, {lane} lane (the lane the opponent attacks)", "fallback": True}]

    def _fallback_lane(self, state: dict) -> str:
        """The lane the opponent attacks: (round 16) the only lane whose princess tower still stands, else the lane of the deepest live enemy past
        THREAT_Y, else the majority of its recent deploys (advise memory), else the lane of its last deploy, else the lane of the enemy
        unit furthest down, else the right lane. Round 8: it used to default to LEFT (211008: Goblin Cage left while every push came right)."""
        # round 16 (live 235921_m2 90.2 s / 131.6 s: Musketeer / Mini P.E.K.K.A went LEFT, the 60 s deploy majority, where our tower was already gone,
        # while Archers crossed on the right (-1369 / -432 in the next 10 s)): first the lane with enemies past the bridge, and never the lane whose
        # princess tower is gone while the other one stands
        towers = state.get("towers") or {}
        gone = {ln for ln in ("left", "right") if (towers.get("your_" + ln) is not None and towers.get("your_" + ln) <= 0.0)}
        if len(gone) == 1:
            return "left" if "right" in gone else "right"
        deep = [u for u in (state.get("enemy_units") or []) if isinstance(u.get("x"), (int, float)) and isinstance(u.get("y"), (int, float))
                and not u.get("stale") and u["y"] >= advise.THREAT_Y and not advise.is_ghost(u) and not advise.is_building_type(u.get("type"))]
        if deep:
            return "left" if max(deep, key=lambda u: u["y"])["x"] < advise.CENTER_X else "right"
        r5 = self.memory.get("r5") or {}
        now_t = float(state.get("t") or 0.0)
        recent = [d["lane"] for d in r5.get("deploys", []) if d.get("lane") and 0 <= now_t - d["t"] <= 60.0]
        if recent:
            left, right = recent.count("left"), recent.count("right")
            if left != right:
                return "left" if left > right else "right"
        lx = (state.get("opponent") or {}).get("last_deploy_x")
        if isinstance(lx, (int, float)):
            return "left" if lx < advise.CENTER_X else "right"
        en = [u for u in (state.get("enemy_units") or []) if isinstance(u.get("x"), (int, float)) and isinstance(u.get("y"), (int, float)) and not u.get("stale")]
        if en:
            return "left" if max(en, key=lambda u: u["y"])["x"] < advise.CENTER_X else "right"
        return "right"

    def _unshown_spend(self, elixir: float, now: float) -> float:
        """Cost of the executor's own plays that the bar has not shown yet (R11). Entries expire; a play counts as shown once the read
        is down by its cumulative batch cost."""
        total = 0.0
        keep = []
        for sp in self.spends:
            limit = SPEND_SHOWN_S if sp["status"] == "confirmed" else SPEND_VISIBLE_S
            if now - sp["t"] > limit or elixir <= sp["before"] - sp["cum"] + CONFIRM_ELIXIR_SLACK:
                continue
            keep.append(sp)
            total += sp["cost"]
        self.spends = keep
        return total

    def _forget_play(self, card: str) -> None:
        """A drag that never registered did not answer anything: take it out of the advisor's memory, or its "this group was answered
        2.5 s ago, wait" rule (and the Giant's "support goes behind the tank" / the Arrows echo guard) would block the retry."""
        answers = self.memory.get("answers") or []
        for i in range(len(answers) - 1, -1, -1):
            if card in (answers[i].get("cards") or []):
                del answers[i]
                break
        if card == "Giant":
            self.memory.pop("tank", None)
        if card == "Arrows":
            self.memory.pop("last_arrows", None)

    def _explore(self, state: dict, batch: list, win: dict, now: float) -> list:
        """Now and then, on a quiet board, play a different troop or the other lane than the advisor chose. The log marks the play, so the
        trained scorer gets to see what the other choice leads to (every logged play used to be the rule's own, so it could not learn that).
        2026-12-08: the advisor's original play rides along as q["orig"] (logged by _brain_note), so each explore row is a paired comparison;
        the alternative is the one the seed ensemble (brain.compare) is least sure of or disagrees most with the advisor on (EXPLORE_GREEDY
        of the time, else uniform); at most EXPLORE_MAX_PER_MATCH a match. Safety conditions unchanged: troops only, after EXPLORE_FROM_S,
        before EXPLORE_UNTIL_S, no enemy unit on the board, none past EXPLORE_CLEAR_Y, no tower of ours losing hp."""
        try:
            if getattr(self, "_explore_m", None) is not self.m:            # self.m is replaced at every match start
                self._explore_m, self._explore_n = self.m, 0
            if self.explore_p <= 0 or len(batch) != 1 or self.stale or self._explore_n >= EXPLORE_MAX_PER_MATCH:
                return batch
            if self.rng.random() >= self.explore_p:
                return batch
            p = batch[0]
            ref = p.get("to_ref")
            if p.get("fallback") or not ref or float(state.get("t") or 0.0) >= EXPLORE_UNTIL_S:
                return batch
            if float(state.get("t") or 0.0) < EXPLORE_FROM_S or any(not u.get("stale") for u in state.get("enemy_units") or []):
                # 2026-12-07 (165557_m1/m2): an opening Mini P.E.K.K.A sent to the other lane while Barbarians were still at their back,
                # tower down at 0:27. Only with no enemy unit anywhere on the board, and not in the opening.
                return batch
            if any(isinstance(u.get("y"), (int, float)) and u["y"] >= EXPLORE_CLEAR_Y for u in state.get("enemy_units") or []):
                return batch                                   # something of theirs is on the way: the advisor's answer stands
            if any((v or 0) > 0 for k, v in (state.get("hp_loss_rate") or {}).items() if str(k).startswith("your")):
                return batch
            import cardlogic

            def troop(card) -> bool:
                return bool(card) and getattr(cardlogic.profile(card, self.kb), "kind", None) in ("troop", "champion")
            if not troop(p.get("card")):
                return batch
            sx = float(win["width"]) / 524.0
            elx = float(state.get("elixir") or 0.0)
            swaps = []
            for j, h in enumerate(state.get("hand") or []):
                c = (h or {}).get("card")
                cost = (h or {}).get("cost") or ((self.kb.get("cards") or {}).get(c) or {}).get("cost")
                if (j != p["slot"] and j < len(advise.SLOT_CENTERS_X) and troop(c) and isinstance(cost, (int, float)) and cost <= elx
                        and self.slot_t.get(j, -1e9) + SLOT_LOCKOUT_S <= now and self.cooloff.get(j, -1e9) <= now):
                    swaps.append((j, c, cost))
            from clash_recorder import tiles
            mirror_x = 2.0 * float(tiles.CENTRE_X) - float(ref[0])        # the arena centre is not the window centre
            cands = [("card", j, c, cost) for j, c, cost in swaps]
            if ref[1] >= advise.RIVER_Y:
                cands.append(("lane", p["slot"], p.get("card"), p.get("cost")))
            # 2026-12-07: once an enemy princess tower is down, also try the troop in that tower's pocket (past the bridge), so the brain
            # gets real outcomes for playing up / going for the other tower (it had no pocket data at all: 0 of 35k logged plays).
            pocket_xy = None
            try:
                import brain_feats, brain_options
                down = sorted(brain_options.down_lanes(brain_feats.frame_from_state(state)))
                if down:
                    pocket_xy = brain_options.POCKET_SPOTS[self.rng.choice(down)][0]
                    cands.append(("pocket", p["slot"], p.get("card"), p.get("cost")))
            except Exception:        # noqa: BLE001
                pocket_xy = None
            if not cands:
                return batch
            orig = {"card": p.get("card"), "cost": p.get("cost"), "x": float(ref[0]), "y": float(ref[1])}
            alts = [{"card": c[2], "cost": c[3], "x": float(ref[0]), "y": float(ref[1])} if c[0] == "card"
                    else dict(orig, x=float(pocket_xy[0]), y=float(pocket_xy[1])) if c[0] == "pocket" else dict(orig, x=mirror_x)
                    for c in cands]
            sc = []
            try:
                import brain
                sc = brain.compare(state, self.kb, orig, alts)
            except Exception:        # noqa: BLE001  no weights / scorer broken: uniform choice, as before
                sc = []
            if pocket_xy is not None and self.rng.random() < 0.5:
                k = len(cands) - 1                                # the pocket try is the rarest data: half the explore plays take it
                how = "pocket"
            elif sc and self.rng.random() < EXPLORE_GREEDY:
                # most informative pair: the nets disagree among themselves (unc) or the mean says the advisor is far off (|adv|)
                k = max(range(len(cands)), key=lambda i: sc[i]["unc"] + abs(sc[i]["adv"]))
                how = "uncertain"
            else:
                k = self.rng.randrange(len(cands))
                how = "uniform"
            kind, j, c, cost = cands[k]
            q = dict(p)
            q["orig"] = {"card": p.get("card"), "slot": p.get("slot"), "cost": p.get("cost"), "to_ref": [float(ref[0]), float(ref[1])],
                         "lane": p.get("lane")}
            q["explore_pick"] = {"how": how, "n_alt": len(cands), **({"adv": sc[k]["adv"], "unc": sc[k]["unc"]} if sc else {})}
            if kind == "card":
                dx = (advise.SLOT_CENTERS_X[j] - advise.SLOT_CENTERS_X[p["slot"]]) * sx
                q.update(slot=j, card=c, cost=cost, explore="card", why="trying %s where the plan had %s" % (c, p.get("card")),
                         from_frame=(p["from_frame"][0] + dx, p["from_frame"][1]))
            elif kind == "pocket":
                px, py = float(pocket_xy[0]), float(pocket_xy[1])
                q.update(to_ref=[px, py], explore="pocket", why="trying the pocket past the bridge: " + str(p.get("why", ""))[:60],
                         to_frame=(p["to_frame"][0] + (px - float(ref[0])) * sx,
                                   p["to_frame"][1] + (py - float(ref[1])) * float(win["height"]) / float(advise.REF_H)))
            else:
                q.update(to_ref=[mirror_x, ref[1]], explore="lane", why="trying the other lane: " + str(p.get("why", ""))[:80],
                         to_frame=(p["to_frame"][0] + (mirror_x - float(ref[0])) * sx, p["to_frame"][1]))
                if p.get("lane") in ("left", "right"):
                    q["lane"] = "right" if p["lane"] == "left" else "left"
            self._explore_n += 1
            return [q]
        except Exception as e:       # noqa: BLE001  never allowed to cost a play
            self.log({"event": "explore_error", "error": repr(e)})
            return batch

    def _brain_note(self, state: dict, p: dict) -> dict:
        """Shadow scores of the trained model for this play and for holding; logged only, they decide nothing."""
        out = {"explore": p["explore"]} if p.get("explore") else {}
        for k in ("orig", "explore_pick"):          # 2026-12-08 paired logging: the advisor's original play behind an explore play
            if p.get("explore") and p.get(k):
                out[k] = p[k]
        try:
            import brain
            if p.get("to_ref"):
                mine = {"card": p.get("card"), "cost": p.get("cost"), "x": float(p["to_ref"][0]), "y": float(p["to_ref"][1])}
                ranked = brain.rank(state, self.kb, extra=[mine])       # 2026-12-07: every option scored on this board, plus the advisor's play
                a = next((r for r in ranked if r.get("extra")), None)
                h = next((r for r in ranked if r["play"] is None and not r.get("extra")), None)
                if a and h:
                    note = {"play": {k: a[k] for k in ("dealt", "taken", "win")}, "hold": {k: h[k] for k in ("dealt", "taken", "win")},
                            "rank": 1 + sum(1 for r in ranked if not r.get("extra") and r["value"] > a["value"]),
                            "n_options": sum(1 for r in ranked if not r.get("extra")),
                            "top": [{"card": (r["play"] or {}).get("card"), "spot": (r["play"] or {}).get("spot", "hold"),
                                     "x": (r["play"] or {}).get("x"), "y": (r["play"] or {}).get("y"), "value": r["value"]}
                                    for r in [r for r in ranked if not r.get("extra")][:3]]}
                    w = brain.pick(state, self.kb, mine, ranked, force=True)       # what the off-by-default override WOULD do; never played
                    if w:
                        note["would_pick"] = {"card": w.get("card"), "spot": w.get("spot"), "margin": w.get("margin"), "on": brain.pick_enabled()}
                    out["brain"] = note
        except Exception:       # noqa: BLE001
            pass
        return out

    def _layout(self, state: dict, win: dict):
        """clash_recorder.layout.Layout rebuilt from state['layout'], or None (old recorder / standard mapping)."""
        d = state.get("layout")
        if not d or not d.get("viewport"):
            return None
        try:
            from clash_recorder.layout import Layout
            return Layout.from_dict(d)
        except Exception:
            return None

    def tick(self, state: Optional[dict], now: float, wall: float) -> dict:
        """One decision step. Returns what happened, for logging and tests."""
        out = self._tick(state, now, wall)
        engine_hook.after_tick(self)            # shadow mode: the planner's choice is logged after the drags (state/planner_shadow.jsonl)
        if out.get("result") == "skip":
            key = re.sub(r"[\d.]+", "#", out.get("why", ""))
            self.skips[key] = self.skips.get(key, 0) + 1
        return out

    def _tick(self, state: Optional[dict], now: float, wall: float) -> dict:
        if self.backend.key_down(VK_F9):
            self.stopped = True
            return {"result": "stopped", "why": "kill key pressed"}
        if not state:
            return {"result": "skip", "why": "no state"}
        age = wall - float(state.get("wall", 0.0))
        if age > MAX_STATE_AGE_S:
            if age > 3.0:
                return {"result": "skip", "why": f"the recorder is not updating state/latest.json (last update {age:.0f}s ago): start or restart it"}
            return {"result": "skip", "why": f"state is {age:.2f}s old"}
        if (state.get("in_match") and self.in_match_seen and state.get("match") is not None
                and self.match_key is not None and state.get("match") != self.match_key):
            self._end_match(now)                            # a new match id with no gap between
        if state.get("in_match"):
            self.ended_at = None
        elif self.in_match_seen:
            if self.ended_at is None:
                self.ended_at = now
            if now - self.ended_at >= 2.0:                  # not a one-frame flap
                self._end_match(now)
        if state.get("status") != "ok" or not state.get("in_match"):
            self.motion = MotionTracker()                   # a new battle must not inherit tracks
            self.last_wall = None
            return {"result": "skip", "why": f"status {state.get('status')}, in_match {state.get('in_match')}"}
        if state.get("wall") != self.last_wall:             # a new recorder frame: extend the tracks once per frame, not once per tick
            self.last_wall = state.get("wall")
            self.last_enemies = self.motion.update(list(state.get("enemy_units") or []), float(state.get("wall") or 0.0))
        if not self.in_match_seen:
            self.in_match_seen = True
            self.match_key, self.match_t0 = state.get("match"), now
            self.elx_val, self.elx_t = None, now
        state = self._name_unnamed(state)
        self._note_crossings(state, now)
        self._check_pending(state, now)
        last = self.unconf_elixir[-RECOVER_AFTER:]
        if len(last) >= RECOVER_AFTER and max(last) - min(last) < 0.05:
            self._recover(now, self.game_root())
        win = state.get("window")
        if not win:
            return {"result": "skip", "why": "no window rectangle in state"}
        gr = self.game_root()
        if gr is None:
            return {"result": "skip", "why": "the game window was not found"}
        if self.backend.foreground_root() != gr:
            if getattr(self, "focus_lost_t", None) is None:
                self.focus_lost_t = now
            # can drags reach the game anyway? (a drag goes to the window under the cursor, not to the foreground one.) Checked every tick
            # (cached 0.2 s) so a toast over a corner never stops play; only a window over the cards or most of the arena does.
            free = getattr(self.backend, "play_clear", None) or getattr(self.backend, "game_uncovered", None)
            clear = None
            if callable(free):
                cache = getattr(self, "_clear_cache", None)
                if cache is not None and now - cache[0] < 0.2:
                    clear = cache[1]
                else:
                    try:
                        clear = bool(free(gr))
                    except Exception:       # noqa: BLE001
                        clear = False
                    self._clear_cache = (now, clear)
            # when play is blocked the bank sits idle, so retry focus sooner (0.5, 1, 2 s); when play goes on, 2, 4, 8 s as before
            retry_s = (min(2.0, 0.5 * (2 ** min(self.focus_fails, 2))) if clear is False
                       else min(FOCUS_RETRY_MAX_S, FOCUS_RETRY_S * (2 ** min(self.focus_fails, 2))))
            if self.focus and now - self.last_focus_t >= retry_s:
                self.last_focus_t = now
                try:
                    self.backend.bring_to_front(gr)
                except Exception as e:
                    self.log({"event": "focus_error", "error": repr(e)})
                if self.backend.foreground_root() == gr:
                    self.focus_fails = 0
                else:
                    self.focus_fails += 1
                    self.m["focus_failures"] += 1
                    who = getattr(self.backend, "foreground_info", None)
                    self.log({"event": "focus_failed", "streak": self.focus_fails, "holder": who() if callable(who) else None,
                              "detail": getattr(self.backend, "last_focus", None) or None, "play_clear": clear})
                self._clear_cache = None
                return {"result": "skip", "why": "bringing the game window to the front"}
            # 2026-12-04 (191820_m1 29-78 s) and 2026-12-06 (153302_m2): a Windows toast held the foreground, every attempt to take it back
            # failed and the bank sat full while the left tower fell. Play unfocused whenever the game is visible and the cards are reachable;
            # also when focus was never tried yet (--no-focus) or the first attempt has failed.
            if not (self.focus_fails >= 1 or not self.focus) or not clear:
                if clear is False and not getattr(self, "blocked_logged", False):
                    self.blocked_logged = True
                    self.log({"event": "play_blocked", "streak": self.focus_fails,
                              "cover": getattr(self.backend, "last_cover", None), "holder": (getattr(self.backend, "foreground_info", None) or (lambda: None))()})
                return {"result": "skip", "why": "the game window is not in front"}
            self.blocked_logged = False
            if not self.unfocused_logged:
                self.unfocused_logged = True
                self.log({"event": "play_unfocused", "streak": self.focus_fails, "cover": getattr(self.backend, "last_cover", None)})
        else:
            if getattr(self, "focus_lost_t", None) is not None:
                self.log({"event": "focus_regained", "lost_s": round(now - self.focus_lost_t, 2), "streak": self.focus_fails,
                          "played_unfocused": bool(self.unfocused_logged)})
                self.focus_lost_t = None
            self.focus_fails = 0
            self.unfocused_logged = False
            self.blocked_logged = False
        since = now - self.last_batch_t
        # wait only as long as needed: a batch is released as soon as its drags are seen to register (card left the slot or
        # elixir dropped), after MIN_LOCKOUT_S at the earliest; the full PLAY_LOCKOUT_S applies only while one is unconfirmed
        if since < MIN_LOCKOUT_S or (since < PLAY_LOCKOUT_S and self.pending):
            return {"result": "skip", "why": "cooldown"}
        if now < self.pause_until:
            return {"result": "skip", "why": "paused after a recovery"}
        from autopilot import game_locked
        if game_locked(ROOT):
            return {"result": "skip", "why": "a game tool holds state/game_lock"}
        # never plan on a frozen elixir read (R11): the same value for STALE_ELIXIR_S below the cap, with no spend since
        elx_raw = state.get("elixir")
        if isinstance(elx_raw, (int, float)):
            if self.elx_val is None or abs(elx_raw - self.elx_val) > 0.05 or elx_raw >= 9.9:
                if self.stale:
                    self.log({"event": "stale_elixir_cleared", "elixir": elx_raw, "plays_while_frozen": round(self.stale_spent, 1)})
                self.elx_val, self.elx_t, self.stale, self.stale_spent = float(elx_raw), now, False, 0.0
            else:
                self.elx_t = max(self.elx_t, self.last_batch_t)       # a spend restarts the clock
                double = float(state.get("t") or 0.0) >= advise.DOUBLE_ELIXIR_S
                limit = STALE_ELIXIR_DOUBLE_S if double else STALE_ELIXIR_S
                if (now - self.elx_t >= limit and not self.stale and not self.pending
                        and now - self.last_batch_t >= SPEND_SHOWN_S):   # never inside the window in which the bar is still catching up with a play
                    self.stale, self.stale_spent = True, 0.0
                    self.log({"event": "stale_elixir", "elixir": elx_raw, "frozen_s": round(now - self.elx_t, 1)})
        if self.stale:
            self.m["stale_skips"] += 1          # ticks planned on a frozen read (kept under the old counter name)

        # spells land where units WILL be: give the advisor the velocities, the state's age, and the drag latency
        state = {**state, "enemy_units": self.last_enemies, "age_s": age, "drag_s": self.drag_s}
        t0 = time.perf_counter()
        if isinstance(state.get("elixir"), (int, float)):
            if self.stale:
                # frozen read: a LOWER bound of the truth (regeneration is ignored), minus every play made since it froze, so a play that is
                # affordable even at that value still goes out and nothing is planned on elixir the bar has not shown
                state = {**state, "elixir": max(0.0, state["elixir"] - self.stale_spent), "elixir_stale": True}
            else:
                owed = self._unshown_spend(state["elixir"], now)
                if owed:
                    state = {**state, "elixir": max(0.0, state["elixir"] - owed)}          # the bar can lag the spend by 1.5-4 s
        try:
            import brain_drive                              # 2026-12-07: learned policy drives when state/brain_drive exists (or BRAIN_DRIVE=1)
            if brain_drive.enabled():
                decision = brain_drive.decide(state, self.kb, 1.0, self.memory)
            else:
                decision = engine_hook.decide(self, state)  # advise.advise unless config.json "engine" says planner (frame scale 1.0: physical px)
        except Exception as e:                                           # malformed state must never kill the loop
            key = ("advise_error", repr(e)[:300])
            if key not in self.err_seen:                                 # once per match per distinct error, not 50 lines a second
                self.err_seen.add(key)
                self.log({"event": "advise_error", "error": repr(e)})
            return {"result": "hold", "why": f"advisor error {e!r}"}
        self._log_advisor_errors()
        decide_ms = (time.perf_counter() - t0) * 1000
        plan = list(decision.get("plan") or [])
        if plan and self.slot_t.get(plan[0]["slot"], -1e9) + SLOT_LOCKOUT_S > now:
            plan = []        # the answer's slot is still locked: do not play support alone behind a card we cannot play
        if not plan and isinstance(state.get("elixir"), (int, float)):
            plan = self._fallback_plan(state, float(state["elixir"]), now)
            try:        # round 20: the dead-slot fallback is an optional play; never into enemy units on the way with nothing left to answer them
                if plan and not advise.r20_allows(state, self.kb, plan, float(state["elixir"])):
                    plan = []
            except Exception:       # noqa: BLE001
                pass
        plan = [p for p in plan if self.slot_t.get(p["slot"], -1e9) + SLOT_LOCKOUT_S <= now and self.cooloff.get(p["slot"], -1e9) <= now]
        if not plan:
            self._log_hold(state, decision.get("why", "no plan"), now)
            return {"result": "hold", "why": decision.get("why", "no plan"), "decide_ms": round(decide_ms, 1)}

        try:        # overlay.py draws a line from the hand slot to each target (state/plan.json); never allowed to break a play
            import os
            pj = ROOT / "state" / "plan.json"
            tmp = pj.with_suffix(".json.tmp")
            tmp.write_text(json.dumps({"wall": wall, "dry_run": bool(self.dry_run), "why": str(decision.get("why", ""))[:160],
                                       "plays": [{"card": p.get("card"), "slot": p.get("slot"), "to_ref": list(p["to_ref"])}
                                                 for p in plan[:MAX_PLAYS_PER_BATCH] if p.get("to_ref")]}), encoding="utf-8")
            os.replace(tmp, pj)
        except Exception:       # noqa: BLE001
            pass
        rect = (win["left"], win["top"], win["left"] + win["width"], win["top"] + win["height"])
        rect_ns = types.SimpleNamespace(left=win["left"], top=win["top"])
        done = []
        spent = 0.0
        lay = self._layout(state, win)
        batch = self._explore(state, plan[:MAX_PLAYS_PER_BATCH], win, now)
        for bi, p in enumerate(batch):
            a, b = tuple(p["from_frame"]), tuple(p["to_frame"])
            if lay is not None:
                # the game letterboxes its UI: map reference px through the recorder's measured layout, not left+x*w/524
                a = lay.ref_to_screen(rect_ns, advise.SLOT_CENTERS_X[p["slot"]], advise.SLOT_Y)
                b = lay.ref_to_screen(rect_ns, p["to_ref"][0], p["to_ref"][1])
            if not (inside(rect, a) and inside(rect, b)):
                self.log({"event": "refused", "why": "target outside the game window", "from": a, "to": b})
                continue
            if self.slot_t.get(p["slot"], -1e9) + SLOT_LOCKOUT_S > now:
                continue
            if not self.dry_run:
                td = time.perf_counter()
                self.backend.drag(a, b)
                self.drag_s = min(0.6, max(0.05, 0.7 * self.drag_s + 0.3 * (time.perf_counter() - td)))   # measured drag time keeps the aim lead honest
            self.slot_t[p["slot"]] = now
            self.slot_played[p["slot"]] = now
            if p.get("fallback"):
                self.last_fallback_t = now
                self.m["fallback_plays"] += 1
            hand = state.get("hand") or []
            is_retry = p["slot"] in self.retry_slots
            if is_retry:
                self.retries += 1
                self.m["retries"] += 1
                self.retry_slots.discard(p["slot"])
                self.log({"event": "retry", "card": p["card"], "slot": p["slot"]})
            self.pending.append({"slot": p["slot"], "card": p["card"], "cost": p.get("cost", 0) or 0, "t": now,
                                 "elixir_before": state.get("elixir"), "retry": is_retry, "wall": wall, "cum": spent + (p.get("cost", 0) or 0),
                                 "hand_card": (hand[p["slot"]].get("card") if p["slot"] < len(hand) else None)})
            spent += p.get("cost", 0) or 0
            if self.stale:
                self.stale_spent += p.get("cost", 0) or 0
            el0 = state.get("elixir")
            self.spends.append({"slot": p["slot"], "t": now, "cost": p.get("cost", 0) or 0, "cum": spent,
                                "before": el0 if isinstance(el0, (int, float)) else 99.0, "status": "pending"})
            self.plays_done += 1
            self.m["plays"] += 1
            done.append({"slot": p["slot"], "card": p["card"], "from": a, "to": b, "why": p["why"], **self._reaction(state, p.get("lane"), now),
                         **self._brain_note(state, p)})
            if not self.dry_run and bi + 1 < len(batch):
                time.sleep(GAP_BETWEEN_PLAYS_S)          # between two drags only: after the last one it just kept the loop blind for 0.1 s
        if done:
            self.last_batch_t = now
            self.last_spent = spent
        act_ms = (time.perf_counter() - t0) * 1000 - decide_ms
        rec = {"result": "played" if done else "hold", "plays": done, "state_age_ms": round(age * 1000),
               "decide_ms": round(decide_ms, 1), "act_ms": round(act_ms, 1), "elixir": state.get("elixir"),
               "dry_run": self.dry_run}
        if done:
            self.log({"event": "batch", "mode": self.mode, **rec})
        return rec


def read_state(latest: Path) -> Optional[dict]:
    """Round 8: the recorder writes the compact state/fast.json BEFORE latest.json; use it when it is newer (merged over latest.json so the bulky keys such as
    the deck stay). Either file may be mid-replace: a failed read falls back to the other, then to None."""
    def load(p: Path) -> Optional[dict]:
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
            return d if isinstance(d, dict) else None
        except (OSError, ValueError):
            return None
    full = load(latest)
    fast = load(latest.with_name("fast.json"))
    if fast is None or not fast.get("wall"):
        return full
    if full is None or float(fast.get("wall") or 0.0) > float(full.get("wall") or 0.0):
        if full is not None and full.get("match") == fast.get("match"):
            return {**full, **fast}
        return fast
    return full


def state_stamp(latest: Path) -> tuple:
    """Cheap change marker of the recorder's two state files (their mtimes): differs as soon as a new frame is published."""
    out = []
    for p in (latest, latest.with_name("fast.json")):
        try:
            out.append(p.stat().st_mtime_ns)
        except OSError:
            out.append(0)
    return tuple(out)


def wait_next_tick(latest: Path, last_stamp: tuple, period_s: float, fast: bool, poll_s: float = FAST_POLL_S,
                   clock: Callable[[], float] = time.monotonic, sleep: Callable[[float], None] = time.sleep) -> None:
    """Wait for the next tick: `period_s` (1/hz) at most, but with `fast` (a match is on) return as soon as the recorder has published
    a new frame. The old loop slept 1/hz blind, so a frame waited up to 20 ms (10 ms on average) before the executor even read it."""
    if not fast:
        sleep(period_s)
        return
    end = clock() + period_s
    while True:
        left = end - clock()
        if left <= 0 or state_stamp(latest) != last_stamp:
            return
        sleep(min(poll_s, left))


def limit_reached(plays_done: int, max_plays: int, in_match: bool) -> bool:
    """--max-plays: 0 means no limit; a limit never stops the executor in the middle of a match. 2026-12-04/05: 17 runs ended on the
    400th play mid-match, the restart took 0.9-616 s, 235 s of running matches had no executor and 21 matches began without one."""
    return max_plays > 0 and plays_done >= max_plays and not in_match


def main() -> int:
    try:
        from clash_recorder.logrot import rotate_if_big
        rotate_if_big(ROOT / "state" / "exec_log.jsonl", 64)
        rotate_if_big(ROOT / "state" / "planner_shadow.jsonl", 32)
    except Exception:       # noqa: BLE001
        pass
    ap = argparse.ArgumentParser(description="Fast executor for Training Camp and friendly battles.")
    ap.add_argument("--mode", choices=["training", "friendly", "bots"], required=True,
                    help="your statement of what kind of battle this is (training camp, a friendly, or low-trophy "
                         "matches against matchmaking bots); it is not verified")
    ap.add_argument("--dry-run", action="store_true", help="decide and log, but never click")
    ap.add_argument("--hz", type=float, default=50.0)
    ap.add_argument("--state", type=Path, default=ROOT / "state" / "latest.json")
    ap.add_argument("--cards", type=Path, default=ROOT / "cards.json")
    ap.add_argument("--log", type=Path, default=ROOT / "state" / "exec_log.jsonl")
    ap.add_argument("--max-plays", type=int, default=400,
                    help="stop after this many plays, at the end of the match in progress; 0 = no limit (the panel uses 0)")
    ap.add_argument("--no-focus", action="store_true", help="do not bring the game window to the front by itself")
    a = ap.parse_args()
    if a.hz <= 0:
        ap.error("--hz must be greater than 0")

    lock = acquire_single_instance(a.state.parent / "play.lock") if not a.dry_run else True
    if lock is None:
        print("another play.py is already running (state/play.lock is held): stop it first. Two executors move the one mouse "
              "and double every play.", flush=True)
        return 2
    from clash_recorder import window as win
    from clash_recorder.inputs import WinInput
    win.enable_dpi_awareness()
    kb = json.loads(a.cards.read_text(encoding="utf-8"))
    backend = WinInput()
    cfg = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
    a.log.parent.mkdir(parents=True, exist_ok=True)

    def log(rec: dict) -> None:
        with a.log.open("a", encoding="utf-8") as f:
            f.write(json.dumps({"wall": time.time(), **rec}) + "\n")

    def game_root() -> Optional[int]:
        h = win.find_window(cfg["window_title_contains"], cfg["window_title_excludes"], restore=True)
        return win.user32.GetAncestor(h, win.GA_ROOT) if h else None

    ex = Executor(kb, backend, a.mode, a.dry_run, log, game_root)
    ex.explore_p = 0.0 if (ROOT / "state" / "explore_off").exists() else EXPLORE_P
    ex.focus = not a.no_focus
    print(f"executor on: mode={a.mode} dry_run={a.dry_run}; F9 stops it. Keep the game window in front.", flush=True)
    log({"event": "start", "mode": a.mode, "dry_run": a.dry_run})
    last_key, last_print, last_idle = "", 0.0, time.monotonic()
    tick_errors = 0
    try:
        while not ex.stopped and not limit_reached(ex.plays_done, a.max_plays, ex.in_match_seen):
            stamp = state_stamp(a.state)
            state = read_state(a.state)
            try:
                out = ex.tick(state, time.monotonic(), time.time())
                tick_errors = 0
            except Exception as e:      # noqa: BLE001  a bug outside the advisor must not end the executor in the middle of a match
                tick_errors += 1
                try:
                    backend.release()
                except Exception:       # noqa: BLE001
                    pass
                if tick_errors in (1, TICK_ERROR_LIMIT):
                    import traceback
                    log({"event": "tick_error", "error": repr(e), "streak": tick_errors, "trace": traceback.format_exc()[-1500:]})
                if tick_errors >= TICK_ERROR_LIMIT:
                    print("executor: the tick keeps failing:", repr(e), flush=True)
                    break
                out = {"result": "skip", "why": f"tick error {e!r}"}
            msg = out.get("result", "") + ": " + (out.get("why") or ", ".join(p["card"] or "?" for p in out.get("plays", [])))
            key = re.sub(r"[\d.]+", "#", msg)            # the same message with different numbers is the same message
            if key != last_key or time.monotonic() - last_print > 10:
                last_key, last_print = key, time.monotonic()
                print(time.strftime("%H:%M:%S"), msg, flush=True)
            if time.monotonic() - last_idle > 5 and ex.skips:
                log({"event": "skips", "counts": dict(ex.skips)})      # so a quiet run can be explained afterwards
                ex.skips.clear()
                last_idle = time.monotonic()
            wait_next_tick(a.state, stamp, 1.0 / a.hz, fast=ex.in_match_seen)
    except KeyboardInterrupt:
        pass
    finally:
        backend.release()
        ex._end_match(time.monotonic())
        tot = ex.confirmed + ex.unconfirmed
        log({"event": "stop", "plays": ex.plays_done, "confirmed": ex.confirmed, "unconfirmed": ex.unconfirmed, "retries": ex.retries,
             "gave_up": ex.gave_up, "confirm_rate": round(ex.confirmed / tot, 3) if tot else None})
        print("executor stopped", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
