"""Autopilot: keeps Clash Royale going between matches by tapping the few buttons that start the next one.

    python autopilot.py --dry-run            # classify the live window and log what it WOULD tap, never clicks
    python autopilot.py                      # live: taps Battle on home, OK on the result page, ...
    python autopilot.py --image FILE.png     # classify one saved screenshot and print (no window, no input)
    python autopilot.py --once               # classify the live window once and print (no input)
    python autopilot.py --farm --upgrade-every 5     # farm, and every 5 finished matches run the gold-only upgrade tool

What it taps (reference px 524x868 mapped through the window rectangle, like menu.py), and nothing else:
  home           the orange Battle button                              (verified on saved frames)
  connection_lost  RETRY LOGIN on the "Connection lost" dialog, after 30 s, then 1, 3 and every 10 min   (seen on real frames; the tap NOT tried live)
  menu_other     the Battle tab in the bottom bar (back to home)       (verified on saved frames)
  result_play_again  the orange Play Again button (with --farm, the default of the dashboard); without --farm the
                 blue OK next to it. If Play Again did nothing after 3 taps / 20 s (a friendly rematch needs the
                 friend to accept) it falls back to OK, and home's Battle tap does the rest   (verified on a real frame)
  result_ok      the blue OK button of the result page when there is no Play Again          (verified: same blue button)
  chest_reveal   the chest / mystery-box opening page (orange background, checkered floor): one tap on a bare
                 spot of the floor every 1.5 s until the page goes away, at most 60 taps in a row. These taps
                 have their own budget (30 per minute) next to --max-per-min        (page verified on 3 real frames;
                 that a tap on the floor advances the reveal is the game's usual behaviour, NOT measured live)
  reward_screen  one tap low on a full-screen purple reward page (a card or gold after a chest)   (real frame, 2026-12-04)
  unknown screen, after 5 s, at most 3 taps 4 s apart (reset by the home page or a battle), then the usual stop:
                 the Battle tab when the bottom tab bar is visible     (tab bar verified on the saved menu frames)
                 a red close "X" button of a dialog                    (UNVERIFIED: needs --allow-unverified)
It waits (no input) on in_battle, battle_transition, banner_overlay (VS page / result page animation) and
matchmaking ("Searching for opponent": the Cancel button is never tapped, up to 300 s) and draft_pick (the Triple Draft
"Choose Your Card" screen, clash_recorder.modes.screen_mode: recognised only, never tapped, up to 180 s; picks are
tools/draft_mode.py's job).
--upgrade-every N (off by default): on the home page, once N matches have finished since the last run, it runs
tools/auto_upgrade.py (--go unless --dry-run; --upgrade-max-gold, --upgrade-max-upgrades) as a child process and
waits for it. That tool is the only upgrade flow: gold only, coin-priced buttons, its own lock, gate and F9 check,
and it returns to the home page. If it refuses (a match is on, lock busy) the run is retried after the next
match, three times at most. A finished match = the battle HUD seen on 3 consecutive ticks, then home or the result page.
It never touches the shop, never taps the home page's "Claim" (Pass Royale) button or a speed-up / skip button,
never taps a target whose box holds a green gem icon, and has no code path that confirms a purchase. Any screen
it does not recognise with confidence is "unknown": after --unknown-timeout seconds it stops, saves the frame
to state/autopilot_unknown/ and says so.

Safety, all enforced in `Autopilot.tick`: F9 kills it; it acts only when the classifier confidence is at least
--min-conf and the same screen was seen on --confirm consecutive ticks; the game window must be uncovered and
in the foreground right before a click (it brings the window forward itself and skips that tick); the window
rectangle must not have moved since the screenshot; at most --max-per-min taps per minute; a per-screen
cooldown; and it stops if it taps the same screen 4 times (chest_reveal: 60) without the game moving on. Every decision that
matters is appended to state/autopilot_log.jsonl.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from typing import Any, Callable, Optional

ROOT = Path(__file__).resolve().parent


def game_locked(root: Path, stale_s: float = 600.0) -> bool:
    """True while a game tool (deck/upgrade/draft) holds state/game_lock and it is not stale: farm taps must wait."""
    try:
        import time as _t
        return _t.time() - (root / "state" / "game_lock").stat().st_mtime < stale_s
    except OSError:
        return False


def home_held(root: Path, stale_s: float = 30.0) -> bool:
    """True while the panel keeps state/hold_home fresh: a game tool waits for the home page, so no new match is started."""
    try:
        return time.time() - (root / "state" / "hold_home").stat().st_mtime < stale_s
    except OSError:
        return False


sys.path.insert(0, str(ROOT))
from clash_recorder import modes, screens  # noqa: E402
from clash_recorder.inputs import VK_F9, inside  # noqa: E402
from menu import ref_to_screen  # noqa: E402

ACT_SCREENS = {"home": 8.0, "menu_other": 4.0, "result_play_again": 4.0, "result_ok": 4.0, "reward_screen": 1.5,
               "chest_reveal": 1.5, "connection_lost": 30.0}   # name -> cooldown after a tap (s)
WAIT_LIMIT_S = {"in_battle": 1200.0, "battle_transition": 45.0, "banner_overlay": 60.0, "matchmaking": 300.0,
                "draft_pick": 180.0}   # stuck on a wait screen -> stop
UNVERIFIED: set = set()      # reward_screen left this set on 2026-12-04: real frame tests/fixtures/reward_card_fireball_20261204.png
PLAY_AGAIN_TRIES, PLAY_AGAIN_PATIENCE_S = 3, 20.0   # then fall back to OK
TAP_BOX = (45, 30)             # half-size (ref px) of the box checked for gem icons around a tap point
MAX_SAME_TAPS = 4
FARM_UNKNOWN_S = 180.0       # farm mode: an unrecognised screen stops the run only after this long
# waits before the next RETRY LOGIN tap; starts over once a battle runs. The gaps grow so that the bot does not fight a person who logged in
# on another device, and does not hammer a server that is down.
RETRY_LOGIN_GAPS_S = (30.0, 60.0, 180.0, 600.0)
MAX_SAME = {"chest_reveal": 60, "reward_screen": 40, "connection_lost": 10 ** 6, "stuck_fallback": 10 ** 6}            # a chest needs many taps: its own "did not move on" limit
OWN_RATE = {"chest_reveal": 30, "reward_screen": 30}     # 2026-12-04: several rewards in a row hit "rate limit 6/min" after six taps and sat there            # taps per minute, counted apart from --max-per-min
RECOVER_AFTER_S, RECOVER_GAP_S, RECOVER_MAX = 5.0, 4.0, 3    # unknown screen: first recovery tap after, gap between, most taps
# 2026-12-19: a blue chest page read as a menu ended the run after 4 taps, again and again. In farm mode a stuck screen no longer ends
# the run: the frame is saved to state/autopilot_unknown, then one tap on a bare point (screens.fallback_taps: no gem, no button near)
# every STUCK_GAP_S, walking through the candidates, while the normal taps keep trying in between.
STUCK_GAP_S = 15.0
BATTLE_STREAK = 3                          # consecutive in_battle ticks before a match counts as started
MATCH_END = ("home", "result_play_again", "result_ok")
RESULT_PAGES = ("result_play_again", "result_ok")
# The gold "WINNER!" word of the result page sits above the opponent's (pink) banner after a loss and above ours (blue) after a win.
# Reference px boxes and gold pixel counts measured on the 26 result pages among state/ends/*_after_grace.jpg (2026-12-05): the box
# with the word holds 647-1182 px, the other one 0-115; it agreed with the archived result on all 21 pages that had one.
WINNER_GOLD = ((18, 120, 200), (32, 255, 255))
WINNER_BOXES = {"loss": (225, 108, 360, 145), "win": (225, 352, 360, 390)}
WINNER_MIN_PX, WINNER_MAX_OTHER_PX = 400, 200
# ... and it must look like the word, not like confetti or a gold unit behind the page: on the 23 pages with the word it measured
# 647-1182 px, 4-7 blobs of 25+ px, 105-123 px from its first to its last column, gold in 57-76 % of the box's columns.
WINNER_PX, WINNER_BLOBS, WINNER_SPAN, WINNER_COLS = (500, 1500), (4, 8), (100, 128), (0.50, 0.85)
RESULT_WAIT_S = 2.5          # a result page without the word yet: hold the tap this long at most
RESULT_MATCH_BACK_S = 30.0   # the recorder's match_end may be this much older than the moment the page was first read (measured -2.2 .. +21 s)
RESULT_SETTLE_S = 6.0        # the recorder archives the match on a thread right after its match_end: let that finish first
RESULT_GIVE_UP_S = 90.0
BLOCKED = ("the game window was not found", "the game window is covered by another window", "could not capture the window")


def winner_label(img: Any) -> Optional[str]:
    """"win" / "loss" from the position of the result page's "WINNER!" word, None when it is not clearly there. Only meaningful on a
    frame screens.classify calls a result page: on battle frames gold confetti and units pass the same test now and then."""
    if img is None or getattr(img, "size", 0) == 0:
        return None
    import cv2
    import numpy as np
    hsv = cv2.cvtColor(screens._ref(img), cv2.COLOR_BGR2HSV)
    gold = cv2.inRange(hsv, *WINNER_GOLD) > 0
    crop = {k: gold[y0:y1, x0:x1] for k, (x0, y0, x1, y1) in WINNER_BOXES.items()}
    n = {k: int(m.sum()) for k, m in crop.items()}
    for k, other in (("win", "loss"), ("loss", "win")):
        if n[k] < WINNER_MIN_PX or n[other] > WINNER_MAX_OTHER_PX or not WINNER_PX[0] <= n[k] <= WINNER_PX[1]:
            continue
        m = crop[k]
        cols = np.where(m.any(axis=0))[0]
        span = int(cols[-1] - cols[0] + 1)
        _n, _lab, st, _c = cv2.connectedComponentsWithStats(m.astype(np.uint8), connectivity=8)
        blobs = int((st[1:, 4] >= 25).sum())
        if (WINNER_BLOBS[0] <= blobs <= WINNER_BLOBS[1] and WINNER_SPAN[0] <= span <= WINNER_SPAN[1]
                and WINNER_COLS[0] <= len(cols) / float(m.shape[1]) <= WINNER_COLS[1]):
            return k
    return None


def result_from_page(img: Any, cfg: dict) -> Optional[str]:
    """winner_label, unless the crowns of the same page (clash_recorder.result.end_screen, when it can read them) say the opposite."""
    label = winner_label(img)
    if label is None:
        return None
    try:
        from clash_recorder.result import end_screen
        end = end_screen(img, cfg)
    except Exception:       # noqa: BLE001
        end = None
    if end and end["you"] != end["enemy"] and (end["you"] > end["enemy"]) != (label == "win"):
        return None
    return label


def last_match_end(events_path: Path, tail_bytes: int = 400_000) -> Optional[dict]:
    """The newest match_end record of the recorder's events.jsonl (read from the end of the file), or None."""
    try:
        with open(events_path, "rb") as f:
            f.seek(0, 2)
            size = f.tell()
            f.seek(max(0, size - tail_bytes))
            lines = f.read().decode("utf-8", "replace").splitlines()
    except OSError:
        return None
    for line in reversed(lines):
        if '"match_end"' not in line:
            continue
        try:
            e = json.loads(line)
        except ValueError:
            continue
        if isinstance(e, dict) and e.get("type") == "match_end":
            return e
    return None


def make_upgrader(max_gold: int = 1500, max_upgrades: int = 5, timeout_s: float = 600.0) -> Callable[[bool], dict]:
    """The farm routine's upgrade step: tools/auto_upgrade.py as a child process (--go unless `dry`), so the upgrade
    flow, its gold cap, lock, match gate and F9 check are that tool's and nothing is duplicated here."""
    def run(dry: bool) -> dict:
        import subprocess
        cmd = [sys.executable, str(ROOT / "tools" / "auto_upgrade.py"), "--max-gold", str(int(max_gold)),
               "--max-upgrades", str(int(max_upgrades))] + ([] if dry else ["--go"])
        try:
            p = subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True, timeout=timeout_s)
        except subprocess.TimeoutExpired:
            return {"rc": -2, "tail": "tools/auto_upgrade.py timed out after %.0f s" % timeout_s}
        return {"rc": p.returncode, "tail": ((p.stdout or "")[-600:] + (p.stderr or "")[-300:]).strip()}
    return run


class Autopilot:
    def __init__(self, cfg: dict, backend: Any, grab: Callable[[], Optional[tuple]], game_root: Callable[[], Optional[int]],
                 covered: Callable[[], bool], log: Callable[[dict], None], dry_run: bool = False,
                 allow_unverified: bool = False, unknown_timeout_s: float = 20.0, max_per_min: int = 6,
                 min_conf: float = 0.8, confirm_ticks: int = 2, focus: bool = True,
                 save_unknown: Optional[Callable[[Any, str], None]] = None, farm: bool = False,
                 upgrade_every: int = 0, upgrader: Optional[Callable[[bool], dict]] = None,
                 state_dir: Optional[Path] = None, wall: Callable[[], float] = time.time,
                 archiver: Optional[Callable[[str, int], Any]] = None) -> None:
        self.cfg, self.backend, self.grab, self.game_root, self.covered, self.log = cfg, backend, grab, game_root, covered, log
        self.dry_run, self.allow_unverified = dry_run, allow_unverified
        self.unknown_timeout_s, self.max_per_min = unknown_timeout_s, max_per_min
        self.min_conf, self.confirm_ticks, self.focus = min_conf, confirm_ticks, focus
        self.save_unknown = save_unknown
        self.farm = farm
        self.login_taps = 0
        self.login_since: Optional[float] = None       # when the connection dialog was first seen / last tapped
        self.pa_taps = 0
        self.pa_first: Optional[float] = None
        self.pa_failed = False
        self.stopped = False
        self.stuck_since, self.stuck_last, self.stuck_n = None, -1e9, 0
        self.stop_reason = ""
        self.actions = 0
        self.tap_times: list[float] = []
        self.last_tap: dict[str, float] = {}
        self.same_taps = 0
        self.last_tapped = ""
        self.prev = ""
        self.streak = 0
        self.unknown_since: Optional[float] = None
        self.wait_since: Optional[float] = None
        self.last_focus_t = -1e9
        self.saved_unknown = False
        self.upgrade_every, self.upgrader = int(upgrade_every or 0), upgrader
        self.own_times: dict[str, list[float]] = {}
        self.in_match = False
        self.matches = 0
        self.since_upgrade = 0
        self.upgrade_blocked = False        # the tool refused: wait for the next match before trying again
        self.upgrade_refusals = 0
        self.upgrades_run = 0
        self.recover_taps = 0
        self.last_recover = -1e9
        # result reading (2026-12-05): state_dir None = off (tests, --no-record-results)
        self.state_dir, self.wall, self.archiver = state_dir, wall, archiver
        self.page_since: Optional[float] = None     # when the current result page was first seen
        self.page_read = False                      # its WINNER word was read (or given up on)
        self.page_label: Optional[str] = None       # the reading of the previous tick: two in a row must agree
        self.result_pending: Optional[dict] = None  # {"result", "seen_wall"}: read, not yet attached to the recorder's match
        self.result_checked = -1e9
        self.result_done: Any = None                # (run, match) the last result went to
        self.blocked_why = ""

    def _read_result(self, now: float, name: str, img: Any) -> Optional[dict]:
        """On a result page: read who won before the page is tapped away. Returns a skip while the word is awaited, else None.
        Why: the recorder's last end frame is taken 5 s after the HUD went, which is before this page settles (of the 78 unread
        matches of the 2026-12-04/05 runs, 76 had a last frame that was not this page), so the result was lost with the tap."""
        if name not in RESULT_PAGES:
            self.page_since, self.page_read, self.page_label = None, False, None
            return None
        if self.state_dir is None or self.page_read:
            return None
        if self.page_since is None:
            self.page_since = now
        label = result_from_page(img, self.cfg)
        prev, self.page_label = self.page_label, label
        if label is None or label != prev:          # the word fades in grey first, and confetti drifts: two equal readings in a row
            if now - self.page_since < RESULT_WAIT_S:
                return {"result": "skip", "screen": name, "why": "reading the result (WINNER word)"}
            self.page_read = True
            self.log({"event": "result_unread", "why": "no WINNER word on the result page after %.1f s" % (now - self.page_since)})
            return None
        self.page_read = True
        self.result_pending = {"result": label, "seen_wall": self.wall()}
        self.log({"event": "result_read", "result": label})
        return None

    def _deliver_result(self, now: float) -> None:
        """Attach a read result to the recorder's match: once the recorder's match_end for it exists and has settled, append the same
        record with result_hint = win / loss (rule 1 of clash_recorder/archive.py) and archive that match again. Never in a dry run."""
        rp = self.result_pending
        if rp is None or self.state_dir is None or now - self.result_checked < 1.0:
            return
        self.result_checked = now
        w = self.wall()
        if w - rp["seen_wall"] > RESULT_GIVE_UP_S:
            self.result_pending = None
            self.log({"event": "result_unmatched", "result": rp["result"], "why": "no match_end of the recorder for this result page"})
            return
        e = last_match_end(Path(self.state_dir) / "events.jsonl")
        if e is None or not isinstance(e.get("wall"), (int, float)) or e["wall"] < rp["seen_wall"] - RESULT_MATCH_BACK_S:
            return                                  # the recorder has not closed this match yet
        if w - e["wall"] < RESULT_SETTLE_S:
            return
        key = (e.get("run"), e.get("match"))
        self.result_pending = None
        if key == self.result_done:
            return
        self.result_done = key
        rec = {"event": "result_recorded", "result": rp["result"], "run": key[0], "match": key[1], "dry_run": self.dry_run}
        if e.get("result_hint"):
            rec["kept_hint"] = e["result_hint"]     # the recorder read the crowns itself
        elif not self.dry_run:
            try:
                with open(Path(self.state_dir) / "events.jsonl", "a", encoding="utf-8") as f:
                    f.write(json.dumps({**e, "result_hint": rp["result"], "hint_source": "autopilot_winner_label", "hint_wall": w}) + "\n")
                if self.archiver is not None:
                    s = self.archiver(key[0], key[1])
                    rec["pile"] = (s or {}).get("pile") if isinstance(s, dict) else None
            except Exception as ex:                 # noqa: BLE001  the farm must survive this
                rec["error"] = repr(ex)
        self.log(rec)

    def _stop(self, why: str, img: Any = None) -> dict:
        self.stopped, self.stop_reason = True, why
        if img is not None and self.save_unknown and not self.saved_unknown:
            self.save_unknown(img, why)
        self.log({"event": "stop", "why": why})
        return {"result": "stopped", "why": why}

    def _stuck(self, now: float, why: str, img: Any, rect: tuple, root: int) -> dict:
        """Farm mode's answer to a screen that does not move on: keep the run alive and try a bare-point tap."""
        if self.stuck_since is None:
            self.stuck_since = now
            self.log({"event": "stuck", "why": why})
            if self.save_unknown:
                self.save_unknown(img, "stuck: " + why)
        if now - self.stuck_last < STUCK_GAP_S:
            return {"result": "skip", "screen": "stuck", "why": "stuck (" + why + "): waiting for the next fallback tap"}
        pts = screens.fallback_taps(img, unverified=self.allow_unverified)
        if not pts or not self._rate_ok(now, "unknown")[0]:
            return {"result": "skip", "screen": "stuck", "why": "stuck (" + why + "): no safe fallback tap right now"}
        out = self._tap(now, "stuck", "stuck_fallback", pts[self.stuck_n % len(pts)], f"fallback {self.stuck_n + 1}: {why}", 0.0, img, rect, root)
        if out["result"] in ("tapped", "would_tap"):
            self.stuck_n += 1
            self.stuck_last = now
        return out

    def tick(self, now: float) -> dict:
        if self.stopped:                                   # a stopped autopilot never acts again
            return {"result": "stopped", "why": self.stop_reason}
        if self.backend.key_down(VK_F9):
            return self._stop("kill key (F9) pressed")
        if game_locked(ROOT):
            return {"result": "skip", "why": "a game tool holds state/game_lock"}
        self._deliver_result(now)
        root = self.game_root()
        if root is None:
            return self._unknown_tick(now, BLOCKED[0], None)
        if self.covered():
            return self._unknown_tick(now, BLOCKED[1], None)
        try:
            got = self.grab()
        except Exception as ex:        # noqa: BLE001  mss raises ScreenShotError when BitBlt fails (the one traceback in autopilot_stdout.log)
            if self.blocked_why != BLOCKED[2]:
                self.blocked_why = BLOCKED[2]
                self.log({"event": "grab_error", "error": repr(ex)})
            got = None
        if got is None:
            return self._unknown_tick(now, BLOCKED[2], None)
        self.blocked_why = ""
        img, rect = got
        res = screens.classify(img, self.cfg)
        name = res.name if res.confidence >= self.min_conf else "unknown"
        if name == "unknown" and modes.screen_mode(img) == "draft_pick":    # mode screen: a wait screen, never a tap target
            res = screens.ScreenResult("draft_pick", 0.9, None, "Triple Draft pick screen ('Choose Your Card' title)", True, res.details)
            name = "draft_pick"
        self.streak = self.streak + 1 if name == self.prev else 1
        if name != self.prev:
            self.log({"event": "screen", "screen": name, "raw": res.name, "conf": round(res.confidence, 2), "why": res.why})
            self.wait_since = None
        self.prev = name
        if name == "in_battle" and self.streak >= BATTLE_STREAK:
            self.in_match = True
        elif self.in_match and name in MATCH_END and self.streak >= self.confirm_ticks:
            self.in_match, self.upgrade_blocked = False, False
            self.matches += 1
            self.since_upgrade += 1
            self.log({"event": "match_end", "matches": self.matches, "since_upgrade": self.since_upgrade})
        if name in ("home", "in_battle"):
            self.recover_taps = 0
        if name == "in_battle":                           # home itself can be the stuck screen, so only a battle ends the episode
            self.stuck_since, self.stuck_n = None, 0

        if name == "unknown":
            out = self._unknown_tick(now, f"unrecognised screen (best guess {res.name} {res.confidence:.2f}: {res.why})", img)
            if out["result"] in ("skip", "stuck"):
                rec = self._recover(now, img, rect, root)
                if rec is not None:
                    return rec
            return self._stuck(now, out["why"], img, rect, root) if out["result"] == "stuck" else out
        self.unknown_since = None
        held = self._read_result(now, name, img) if self.streak >= self.confirm_ticks or name not in RESULT_PAGES else None
        if held is not None:
            return held
        if name not in ACT_SCREENS:                       # in_battle, battle_transition, banner_overlay: wait
            if name == "in_battle":
                self.same_taps, self.last_tapped = 0, ""
                self.login_taps, self.login_since = 0, None
                self.pa_taps, self.pa_first, self.pa_failed = 0, None, False
            self.wait_since = self.wait_since if self.wait_since is not None else now
            if now - self.wait_since > WAIT_LIMIT_S.get(name, 60.0) and self.farm:
                if name == "in_battle":                   # nothing safe to tap inside a battle: keep waiting
                    self.wait_since = now
                    self.log({"event": "stuck", "why": "in_battle for more than 1200s, still waiting"})
                    return {"result": "wait", "screen": name}
                return self._stuck(now, f"stuck on {name} for more than {WAIT_LIMIT_S.get(name, 60.0):.0f}s", img, rect, root)
            if now - self.wait_since > WAIT_LIMIT_S.get(name, 60.0):
                return self._stop(f"stuck on {name} for more than {WAIT_LIMIT_S.get(name, 60.0):.0f}s", img)
            return {"result": "wait", "screen": name}
        return self._act(now, res, name, img, rect, root)

    def _unknown_tick(self, now: float, why: str, img: Any) -> dict:
        if self.unknown_since is None:
            self.unknown_since = now
            if img is not None and self.save_unknown:
                self.save_unknown(img, why)
                self.saved_unknown = True
        # 2026-12-05 (overnight run): nine stops on "unrecognised screen ... for 20s" right after a Play Again tap (a slow matchmaking / loading
        # page); each one idled the farm until something restarted it. Nothing is tapped on an unknown screen apart from the safe recovery,
        # so the farm waits FARM_UNKNOWN_S for it to resolve. A covered window keeps the short limit.
        limit = self.unknown_timeout_s
        if self.farm and why.startswith("unrecognised"):
            limit = max(limit, FARM_UNKNOWN_S)
        if self.farm and why in BLOCKED:
            # 2026-12-05: since 12-03 the farm autopilot ended 176 times on "covered" / "not found" after 20 s; the panel restarted it
            # 5-15 s later with its tap budgets, same-screen counter and match count gone, only to wait again. Nothing is tapped while
            # the window is away, so in farm mode it simply keeps waiting (one log line per episode).
            if self.blocked_why != why:
                self.blocked_why = why
                self.log({"event": "blocked", "why": why})
            self.unknown_since = now
            return {"result": "skip", "why": why}
        if now - self.unknown_since >= limit and self.farm and img is not None:
            return {"result": "stuck", "why": f"{why.split(' (')[0]} for more than {limit:.0f}s"}
        if now - self.unknown_since >= limit:
            return self._stop(f"{why} for {now - self.unknown_since:.0f}s", img)
        return {"result": "skip", "why": why}

    def _rate_ok(self, now: float, key: str) -> tuple:
        """(allowed, limit): chest taps have their own per-minute budget, everything else shares --max-per-min."""
        own = OWN_RATE.get(key)
        if own:
            self.own_times[key] = [t for t in self.own_times.get(key, []) if now - t < 60.0]
            return len(self.own_times[key]) < own, own
        self.tap_times = [t for t in self.tap_times if now - t < 60.0]
        return len(self.tap_times) < self.max_per_min, self.max_per_min

    def _recover(self, now: float, img: Any, rect: tuple, root: int) -> Optional[dict]:
        """On an unknown screen that has lasted RECOVER_AFTER_S: tap the Battle tab (tab bar visible) or a dialog's close X,
        at most RECOVER_MAX times; None when there is nothing safe to try (the unknown timeout then stops the run)."""
        if self.unknown_since is None or now - self.unknown_since < RECOVER_AFTER_S or self.recover_taps >= RECOVER_MAX \
                or now - self.last_recover < RECOVER_GAP_S:
            return None
        t = screens.recovery_target(img, self.recover_taps, unverified=self.allow_unverified)
        if t is None:
            return None
        if not self._rate_ok(now, "unknown")[0]:
            return {"result": "skip", "screen": "unknown", "why": f"rate limit {self.max_per_min}/min"}
        out = self._tap(now, "unknown", "recover_" + t["kind"], t["tap"], t["why"], 0.0, img, rect, root)
        if out["result"] in ("tapped", "would_tap"):
            self.recover_taps += 1
            self.last_recover = now
        return out

    def _upgrade(self, now: float) -> dict:
        """Run the gold-only upgrade tool from the home page and look at the screen afresh afterwards."""
        self.log({"event": "upgrade_start", "after_matches": self.since_upgrade, "dry_run": self.dry_run})
        try:
            res = self.upgrader(self.dry_run) or {}
        except Exception as ex:                                # the farm must survive a broken tool
            res = {"rc": -1, "tail": repr(ex)}
        rc, tail = res.get("rc"), str(res.get("tail", ""))[-600:]
        self.upgrades_run += 1
        self.log({"event": "upgrade_end", "rc": rc, "tail": tail})
        self.prev, self.streak = "", 0
        if rc == 3 and self.upgrade_refusals < 2:              # refused (match on / lock busy): again after the next match
            self.upgrade_refusals += 1
            self.upgrade_blocked = True
        else:
            self.since_upgrade, self.upgrade_refusals = 0, 0
        if "kill key" in tail:
            return self._stop("kill key (F9) pressed during the upgrade run")
        return {"result": "upgrade", "screen": "home", "why": f"tools/auto_upgrade.py exit code {rc}"}

    def _act(self, now: float, res: "screens.ScreenResult", name: str, img: Any, rect: tuple, root: int) -> dict:
        if name in UNVERIFIED and not self.allow_unverified:
            return {"result": "skip", "screen": name, "why": f"{name} is an unverified screen: run with --allow-unverified"}
        if self.streak < self.confirm_ticks:
            return {"result": "skip", "screen": name, "why": f"waiting for {self.confirm_ticks} consistent frames"}
        if name == "connection_lost":
            self.login_since = now if self.login_since is None else self.login_since
            if now - self.login_since < RETRY_LOGIN_GAPS_S[min(self.login_taps, len(RETRY_LOGIN_GAPS_S) - 1)]:
                return {"result": "skip", "screen": name, "why": "connection lost: waiting before the next login try"}
        elif now - self.last_tap.get(name, -1e9) < ACT_SCREENS[name]:
            return {"result": "skip", "screen": name, "why": "cooldown"}
        held = home_held(ROOT)
        if held and name == "home":
            (ROOT / "state" / "home_ready").touch()         # dashboard.py starts the waiting tool on this
            return {"result": "skip", "screen": name, "why": "a game tool waits for the home page"}
        if name == "home" and self.upgrade_every > 0 and self.upgrader is not None and not self.upgrade_blocked \
                and self.since_upgrade >= self.upgrade_every:
            return self._upgrade(now)
        allowed, limit = self._rate_ok(now, name)
        if not allowed:
            return {"result": "skip", "screen": name, "why": f"rate limit {limit}/min"}
        key, tap, why = name, res.tap, res.why
        if name == "result_play_again":
            if self.farm and not self.pa_failed and self.pa_taps >= PLAY_AGAIN_TRIES and                     self.pa_first is not None and now - self.pa_first >= PLAY_AGAIN_PATIENCE_S:
                self.pa_failed = True
                self.log({"event": "play_again_failed", "taps": self.pa_taps, "after_s": round(now - self.pa_first, 1)})
            if self.farm and not held and not self.pa_failed and self.pa_taps >= PLAY_AGAIN_TRIES:
                return {"result": "skip", "screen": name, "why": "waiting to see if the Play Again rematch starts"}
            if not self.farm or self.pa_failed or held:
                key, tap = "result_ok", res.details.get("ok_tap")
                why = "OK next to Play Again" + (" (Play Again did nothing)" if self.pa_failed else " (a game tool waits)" if held else " (no --farm)")
        return self._tap(now, name, key, tap, why, res.confidence, img, rect, root)

    def _tap(self, now: float, name: str, key: str, tap: Optional[tuple], why: str, conf: float, img: Any, rect: tuple,
             root: int) -> dict:
        """The one place that clicks: stuck limit, gem refusal, foreground and window checks, then the tap and its log."""
        if tap is None:
            return {"result": "skip", "screen": name, "why": "no tap target"}
        if self.last_tapped == key and self.same_taps >= MAX_SAME.get(key, MAX_SAME_TAPS):
            why_stuck = f"tapped {key} {self.same_taps} times and the game did not move on"
            return self._stuck(now, why_stuck, img, rect, root) if self.farm else self._stop(why_stuck, img)
        tx, ty = tap
        ref_img = screens._ref(img)
        if screens.has_gem(ref_img, (tx - TAP_BOX[0], ty - TAP_BOX[1], tx + TAP_BOX[0], ty + TAP_BOX[1])):
            self.log({"event": "refused", "screen": name, "why": "a gem icon is inside the tap box (price button)"})
            return {"result": "skip", "screen": name, "why": "gem icon at target: refused"}
        if not self.dry_run:
            if self.backend.foreground_root() != root:
                if self.focus and now - self.last_focus_t >= 2.0:
                    self.last_focus_t = now
                    self.backend.bring_to_front(root)
                    return {"result": "skip", "screen": name, "why": "bringing the game window to the front"}
                return {"result": "skip", "screen": name, "why": "the game window is not in front"}
            cur = self.grab_rect()
            if cur is None or tuple(cur) != tuple(rect):
                return {"result": "skip", "screen": name, "why": "the window moved since the screenshot"}
        pt = ref_to_screen(rect, tx, ty)
        if not inside(rect, pt):
            return {"result": "skip", "screen": name, "why": "tap point outside the window"}
        if not self.dry_run:
            self.backend.click(pt)
        if key in OWN_RATE:
            self.own_times.setdefault(key, []).append(now)
        else:
            self.tap_times.append(now)
        self.last_tap[name] = now
        self.same_taps = self.same_taps + 1 if self.last_tapped == key else 1
        self.last_tapped = key
        if key == "result_play_again":
            self.pa_taps += 1
            self.pa_first = self.pa_first if self.pa_first is not None else now
        if key == "connection_lost":
            self.login_taps, self.login_since = self.login_taps + 1, now
        self.actions += 1
        rec = {"result": "tapped" if not self.dry_run else "would_tap", "screen": name, "target": key, "conf": round(conf, 2),
               "ref": (round(tx), round(ty)), "screen_px": pt, "why": why, "dry_run": self.dry_run}
        self.log({"event": "action", **rec})
        return rec

    def grab_rect(self) -> Optional[tuple]:
        try:
            got = self.grab()
        except Exception:       # noqa: BLE001  a failed capture right before a click: no click this tick
            return None
        return got[1] if got else None


def main() -> int:
    import cv2
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dry-run", action="store_true", help="log what would be tapped, never click")
    ap.add_argument("--allow-unverified", action="store_true", help="also act on screens with no saved frame behind them")
    ap.add_argument("--farm", action=argparse.BooleanOptionalAction, default=False,
                    help="on the result page tap Play Again instead of OK (falls back to OK if it does nothing)")
    ap.add_argument("--upgrade-every", type=int, default=0, metavar="N",
                    help="on the home page, after every N finished matches, run tools/auto_upgrade.py (gold only); 0 = off")
    ap.add_argument("--upgrade-max-gold", type=int, default=1500, help="gold cap of one upgrade run (default 1500)")
    ap.add_argument("--upgrade-max-upgrades", type=int, default=5, help="most upgrades in one run (default 5)")
    ap.add_argument("--image", type=Path, help="classify a saved screenshot and exit")
    ap.add_argument("--once", action="store_true", help="classify the live window once and exit (no input)")
    ap.add_argument("--unknown-timeout", type=float, default=20.0)
    ap.add_argument("--max-per-min", type=int, default=6)
    ap.add_argument("--min-conf", type=float, default=0.8)
    ap.add_argument("--confirm", type=int, default=2, help="consecutive identical classifications before a tap")
    ap.add_argument("--interval", type=float, default=0.6)
    ap.add_argument("--max-actions", type=int, default=200)
    ap.add_argument("--no-focus", action="store_true")
    ap.add_argument("--record-results", action=argparse.BooleanOptionalAction, default=True,
                    help="read win / loss from the result page before tapping it and hand it to the match archive")
    ap.add_argument("--log", type=Path, default=ROOT / "state" / "autopilot_log.jsonl")
    a = ap.parse_args()
    cfg = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))

    if a.image:
        r = screens.classify(cv2.imread(str(a.image)), cfg)
        print(f"{r.name} conf={r.confidence:.2f} tap={r.tap} verified={r.verified} :: {r.why}")
        return 0

    from clash_recorder import window as win
    from clash_recorder.inputs import WinInput
    win.enable_dpi_awareness()
    sct = win.new_capturer()

    def find() -> Optional[int]:
        return win.find_window(cfg["window_title_contains"], cfg["window_title_excludes"], restore=True)

    def game_root() -> Optional[int]:
        h = find()
        return win.user32.GetAncestor(h, win.GA_ROOT) if h else None

    def grab() -> Optional[tuple]:
        h = find()
        r = win.get_rect(h) if h else None
        if r is None:
            return None
        return win.grab(r, sct), (r.left, r.top, r.right, r.bottom)

    def covered() -> bool:
        h = find()
        r = win.get_rect(h) if h else None
        return bool(h and r and win.is_covered(h, r))

    a.log.parent.mkdir(parents=True, exist_ok=True)

    def log(rec: dict) -> None:
        with a.log.open("a", encoding="utf-8") as f:
            f.write(json.dumps({"wall": time.time(), **rec}) + "\n")

    def save_unknown(img: Any, why: str) -> None:
        d = ROOT / "state" / "autopilot_unknown"
        d.mkdir(parents=True, exist_ok=True)
        old = sorted(d.glob("*.png"))
        for f in old[:max(0, len(old) - 39)]:       # keep the newest 40 (the folder filled up on 2026-11-26 and nothing was saved after)
            try:
                f.unlink()
            except OSError:
                pass
        cv2.imwrite(str(d / f"{time.strftime('%Y%m%d-%H%M%S')}.png"), img)
        log({"event": "saved_unknown", "why": why})

    if a.once:
        if covered():
            print("the game window is covered by another window; nothing classified")
            return 1
        got = grab()
        if got is None:
            print("game window not found")
            return 2
        r = screens.classify(got[0], cfg)
        print(f"{r.name} conf={r.confidence:.2f} tap={r.tap} verified={r.verified} :: {r.why}")
        return 0

    def archiver(run: str, match: int) -> Any:
        from clash_recorder.archive import archive_after_match
        try:
            from clash_recorder.analyze import load_config
            acfg = load_config(ROOT / "config.json")
        except Exception:       # noqa: BLE001
            acfg = cfg
        return archive_after_match(ROOT / "state", run, match, acfg)

    be = WinInput()
    ap_ = Autopilot(cfg, be, grab, game_root, covered, log, a.dry_run, a.allow_unverified, a.unknown_timeout,
                    a.max_per_min, a.min_conf, a.confirm, not a.no_focus, save_unknown, a.farm,
                    upgrade_every=a.upgrade_every,
                    upgrader=make_upgrader(a.upgrade_max_gold, a.upgrade_max_upgrades) if a.upgrade_every > 0 else None,
                    state_dir=(ROOT / "state") if a.record_results else None, archiver=archiver)
    print(f"autopilot on: dry_run={a.dry_run} farm={a.farm} allow_unverified={a.allow_unverified} "
          f"upgrade_every={a.upgrade_every}; F9 stops it.", flush=True)
    log({"event": "start", "dry_run": a.dry_run, "farm": a.farm, "allow_unverified": a.allow_unverified,
         "upgrade_every": a.upgrade_every})
    last = ""
    tick_errors = 0
    try:
        while not ap_.stopped and ap_.actions < a.max_actions:
            try:
                out = ap_.tick(time.monotonic())
                tick_errors = 0
            except Exception as ex:        # noqa: BLE001  one bad tick must not end an unattended run; nothing is tapped on this path
                tick_errors += 1
                if tick_errors in (1, 20):
                    log({"event": "tick_error", "error": repr(ex), "streak": tick_errors})
                if tick_errors >= 20:
                    ap_._stop(f"the tick keeps failing: {ex!r}")
                out = {"result": "skip", "why": f"tick error {ex!r}"}
            msg = f"{out.get('result')}: {out.get('screen', '')} {out.get('why', '')}".strip()
            if msg != last:
                print(time.strftime("%H:%M:%S"), msg, flush=True)
                last = msg
            time.sleep(a.interval)
    except KeyboardInterrupt:
        pass
    finally:
        be.release()
        log({"event": "end", "actions": ap_.actions, "reason": ap_.stop_reason})
        print(f"autopilot stopped ({ap_.stop_reason or 'done'}), {ap_.actions} action(s)", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
