"""Mouse output for the executor: a drag from a card slot to an arena tile, via Win32 SendInput.

Only the pure helpers are unit-tested; `WinInput` needs a real desktop. It never types and only
presses the left mouse button inside the rectangle it is given.
"""
from __future__ import annotations

import ctypes
import time
from ctypes import wintypes
from typing import Optional, Tuple

Point = Tuple[int, int]
Rect4 = Tuple[int, int, int, int]       # left, top, right, bottom

MOUSEEVENTF_MOVE = 0x0001
MOUSEEVENTF_WHEEL = 0x0800
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
MOUSEEVENTF_VIRTUALDESK = 0x4000
MOUSEEVENTF_ABSOLUTE = 0x8000
VK_F8 = 0x77
VK_F9 = 0x78
SM_XVIRTUALSCREEN, SM_YVIRTUALSCREEN, SM_CXVIRTUALSCREEN, SM_CYVIRTUALSCREEN = 76, 77, 78, 79


def inside(rect: Rect4, p: Point, margin: int = 2) -> bool:
    return rect[0] + margin <= p[0] < rect[2] - margin and rect[1] + margin <= p[1] < rect[3] - margin


def to_absolute(p: Point, vx: int, vy: int, vw: int, vh: int) -> Point:
    """Screen pixels -> SendInput's 0..65535 range over the virtual desktop."""
    return (round((p[0] - vx) * 65535 / max(1, vw - 1)), round((p[1] - vy) * 65535 / max(1, vh - 1)))


def drag_path(a: Point, b: Point, steps: int = 6) -> list[Point]:
    """Straight path from a to b including both ends."""
    return [(round(a[0] + (b[0] - a[0]) * i / steps), round(a[1] + (b[1] - a[1]) * i / steps)) for i in range(steps + 1)]


# Robust drag timing (round 4, notes/play_analysis.md finding 1: 15-22 % of drags never registered, and the failures cluster in plays that
# follow another play by under 2 s: 76 % landed against 91-98 % after 2 s or more, measured on 428 unique drags of 13 recorded matches).
# The old drag pressed 12 ms after the pointer was moved onto the card, moved in 6 steps of 12 ms and released 12 ms after the last move.
# The game window is an Android emulator that receives the pointer through a queue, so a press that arrives before the move onto the card
# has been processed starts on the PREVIOUS drop spot (no card picked up), and a release right behind the last move can drop on a
# mid-path tile. Nothing here is verified live; the schedule is the standard remedy: hover, verify, press, hold, walk, settle, release.
# Drag timing. Round 4 used 0.06/0.05/10x0.016/0.08/0.03 = about 0.39 s per drag (0.54 s measured per play with the verify
# loops), which made every reaction half a second late. The round-4 failures were plays on another slot within 2 s of a landed
# one (an in-game card animation), not the drag speed itself, and the executor now confirms every drag and retries once, so the
# drag is cut to about 0.2 s. Override with the CR_DRAG env var: "fast" (about 0.12 s) or "safe" (the old round-4 timing).
import os as _os
_DRAG_PROFILES = {
    "fast": (0.02, 0.02, 0.010, 4, 0.03, 0.01),
    "normal": (0.03, 0.03, 0.012, 6, 0.05, 0.0),     # 2026-12-07: no wait after the release (the executor was blind for it; the next drag is >= 0.1 s away anyway)
    "safe": (0.06, 0.05, 0.016, 10, 0.08, 0.03),
}
HOVER_S, PRESS_S, STEP_S, DRAG_STEPS, SETTLE_S, AFTER_S = _DRAG_PROFILES.get(_os.environ.get("CR_DRAG", "normal"),
                                                                             _DRAG_PROFILES["normal"])
VERIFY_TRIES = 3        # re-send the move when GetCursorPos has not reached the point
VERIFY_PX = 2


def drag_schedule(a: Point, b: Point, steps: int = DRAG_STEPS, hover_s: float = HOVER_S, press_s: float = PRESS_S,
                  step_s: float = STEP_S, settle_s: float = SETTLE_S, after_s: float = AFTER_S) -> list[tuple[str, Optional[Point], float]]:
    """The whole drag as data: (action, point, seconds to wait AFTER the action). Actions: "move", "verify" (wait until the cursor is at the
    point, re-sending the move if not), "down", "up". Pure, so the timing is unit-tested without a desktop."""
    path = drag_path(a, b, steps)
    sched: list[tuple[str, Optional[Point], float]] = [("move", a, hover_s), ("verify", a, 0.0), ("down", None, press_s)]
    for p in path[1:]:
        sched.append(("move", p, step_s))
    sched += [("move", b, settle_s), ("verify", b, 0.0), ("up", None, after_s)]
    return sched


class _MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("mouseData", wintypes.DWORD),
                ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class _INPUT(ctypes.Structure):
    class _U(ctypes.Union):
        _fields_ = [("mi", _MOUSEINPUT)]
    _anonymous_ = ("u",)
    _fields_ = [("type", wintypes.DWORD), ("u", _U)]


class WinInput:
    def __init__(self) -> None:
        self.user32 = ctypes.windll.user32  # type: ignore[attr-defined]
        u = self.user32
        self.v = (u.GetSystemMetrics(SM_XVIRTUALSCREEN), u.GetSystemMetrics(SM_YVIRTUALSCREEN),
                  u.GetSystemMetrics(SM_CXVIRTUALSCREEN), u.GetSystemMetrics(SM_CYVIRTUALSCREEN))
        self.button_down = False
        self.last_focus: dict = {}
        self.last_cover: dict = {}

    def _send(self, flags: int, p: Optional[Point] = None, data: int = 0) -> None:
        dx = dy = 0
        if p is not None:
            dx, dy = to_absolute(p, *self.v)
            flags |= MOUSEEVENTF_ABSOLUTE | MOUSEEVENTF_VIRTUALDESK
        inp = _INPUT(type=0, mi=_MOUSEINPUT(dx, dy, data & 0xFFFFFFFF, flags, 0, 0))
        self.user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(inp))

    def cursor_pos(self) -> Optional[Point]:
        pt = wintypes.POINT()
        try:
            return (pt.x, pt.y) if self.user32.GetCursorPos(ctypes.byref(pt)) else None
        except Exception:
            return None

    def _verify(self, p: Point) -> None:
        """Wait until the pointer really is at p (the emulator queue may lag the SendInput); re-send the move up to VERIFY_TRIES times."""
        for _ in range(VERIFY_TRIES):
            cur = self.cursor_pos()
            if cur is not None and abs(cur[0] - p[0]) <= VERIFY_PX and abs(cur[1] - p[1]) <= VERIFY_PX:
                return
            self._send(MOUSEEVENTF_MOVE, p)
            time.sleep(0.012)

    def drag(self, a: Point, b: Point, **timing) -> None:
        """Hover on a, press, hold, walk to b in steps, rest there, release (see drag_schedule). Always releases, even if interrupted;
        an extra button-up first clears a button the game may still think is down from the previous drag."""
        if self.button_down:
            self.release()
        try:
            for action, p, wait in drag_schedule(a, b, **timing):
                if action == "move":
                    self._send(MOUSEEVENTF_MOVE, p)
                elif action == "verify":
                    self._verify(p)
                elif action == "down":
                    self._send(MOUSEEVENTF_LEFTDOWN)
                    self.button_down = True
                elif action == "up":
                    self.release()
                if wait:
                    time.sleep(wait)
        finally:
            self.release()

    def click(self, p: Point, hold_s: float = 0.05) -> None:
        """One left click at p (screen pixels)."""
        try:
            self._send(MOUSEEVENTF_MOVE, p)
            time.sleep(0.03)
            self._send(MOUSEEVENTF_LEFTDOWN)
            self.button_down = True
            time.sleep(hold_s)
        finally:
            self.release()

    def scroll(self, p: Point, notches: int) -> None:
        """Mouse wheel at p: positive notches scroll up (content moves down), negative scroll down."""
        self._send(MOUSEEVENTF_MOVE, p)
        time.sleep(0.05)
        for _ in range(abs(notches)):
            self._send(MOUSEEVENTF_WHEEL, None, 120 if notches > 0 else -120)
            time.sleep(0.04)

    def release(self, force: bool = False) -> None:
        """Mouse-up. `force` sends it even when we think the button is up (the game may disagree after a failed drag)."""
        if self.button_down or force:
            self._send(MOUSEEVENTF_LEFTUP)
            self.button_down = False

    def key_down(self, vk: int) -> bool:
        return bool(self.user32.GetAsyncKeyState(vk) & 0x8000)

    def bring_to_front(self, hwnd: int) -> bool:
        """Give the game window the foreground (see force_foreground: ALT trick, BringWindowToTop, AttachThreadInput, retries with
        backoff). Returns True when it really is in front afterwards; `self.last_focus` holds the details of the attempt."""
        self.last_focus = force_foreground(_Win32Focus(self.user32), hwnd, tries=3)
        return bool(self.last_focus["ok"])

    def play_clear(self, hwnd: int) -> bool:
        """Can drags reach the game even though it does not hold the foreground? A drag goes to the window under the cursor, so what
        matters is that nothing sits over the card bar or over most of the arena (see judge_cover). Details in `self.last_cover`."""
        samples, total = _sample_cover(hwnd)
        ok, why = judge_cover(samples, total)
        self.last_cover = {"ok": ok, "why": why, "covering": [f"{c['class']}|{c['title']}" for c in samples][:4]}
        return ok

    def game_uncovered(self, hwnd: int) -> bool:
        """True when no other top-level window owns any sample pixel of the game window (a toast in a screen corner holds the
        foreground without covering it)."""
        from . import window as _w
        rect = _w.get_rect(hwnd)
        return rect is not None and not _w.is_covered(hwnd, rect)

    def foreground_info(self) -> str:
        """Which window holds the foreground right now (for the log when focus keeps failing)."""
        return _Win32Focus(self.user32).describe(self.user32.GetForegroundWindow())

    def foreground_root(self) -> int:
        h = self.user32.GetForegroundWindow()
        return self.user32.GetAncestor(h, 2) or h


# Robust foreground (round 5): Windows refuses SetForegroundWindow from a process that did not get the last input; the autopilot log showed
# 20 s of "bringing the game window to the front" / "not in front". The usual remedies, in order: restore/show the window, tap ALT (a synthetic
# key press makes the process eligible), attach to the input queues of the current foreground thread and of the target, BringWindowToTop +
# SetForegroundWindow, detach; verify with GetForegroundWindow and retry with a growing wait. Nothing here is verified live.
VK_MENU = 0x12
KEYEVENTF_KEYUP = 0x0002
SW_SHOW, SW_RESTORE = 5, 9
ASFW_ANY = -1
SPI_GETFOREGROUNDLOCKTIMEOUT, SPI_SETFOREGROUNDLOCKTIMEOUT = 0x2000, 0x2001
SWP_NOSIZE, SWP_NOMOVE, SWP_NOACTIVATE = 0x0001, 0x0002, 0x0010
HWND_TOPMOST, HWND_NOTOPMOST = -1, -2
FOCUS_BACKOFF_S = (0.05, 0.1, 0.2, 0.4)


class _Win32Focus:
    """The Win32 calls force_foreground needs, behind one small interface so a fake can replace it in tests."""

    def __init__(self, user32=None) -> None:
        self.u = user32 or ctypes.windll.user32  # type: ignore[attr-defined]
        self.k = ctypes.windll.kernel32  # type: ignore[attr-defined]

    def foreground(self) -> int:
        return self.u.GetForegroundWindow()

    def root(self, h: int) -> int:
        return (self.u.GetAncestor(h, 2) or h) if h else 0

    def iconic(self, h: int) -> bool:
        return bool(self.u.IsIconic(h))

    def show(self, h: int, cmd: int) -> None:
        self.u.ShowWindow(h, cmd)

    def alt_tap(self) -> None:
        self.u.keybd_event(VK_MENU, 0, 0, 0)
        self.u.keybd_event(VK_MENU, 0, KEYEVENTF_KEYUP, 0)

    def thread_of(self, h: int) -> int:
        return self.u.GetWindowThreadProcessId(h, None) if h else 0

    def current_thread(self) -> int:
        return self.k.GetCurrentThreadId()

    def attach(self, a: int, b: int, on: bool) -> None:
        if a and b and a != b:
            self.u.AttachThreadInput(a, b, bool(on))

    def to_top(self, h: int) -> None:
        self.u.BringWindowToTop(h)

    def set_fg(self, h: int) -> None:
        self.u.SetForegroundWindow(h)

    def allow_any(self) -> None:
        """AllowSetForegroundWindow(ASFW_ANY): lets any process (the game) take the foreground from us."""
        self.u.AllowSetForegroundWindow(ASFW_ANY)

    def lock_timeout(self, ms: Optional[int]) -> Optional[int]:
        """Read (ms=None) or set the foreground-lock timeout (SPI_*FOREGROUNDLOCKTIMEOUT, not persisted); 0 = no lock after input."""
        if ms is None:
            v = wintypes.DWORD(0)
            self.u.SystemParametersInfoW(SPI_GETFOREGROUNDLOCKTIMEOUT, 0, ctypes.byref(v), 0)
            return int(v.value)
        self.u.SystemParametersInfoW(SPI_SETFOREGROUNDLOCKTIMEOUT, 0, ctypes.c_void_p(int(ms)), 0)
        return None

    def topmost_pulse(self, h: int) -> None:
        """Raise above everything (TOPMOST) and drop back to a normal window: covers the game by z-order even when focus is refused."""
        flags = SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE
        self.u.SetWindowPos(h, HWND_TOPMOST, 0, 0, 0, 0, flags)
        self.u.SetWindowPos(h, HWND_NOTOPMOST, 0, 0, 0, 0, flags)

    def switch_to(self, h: int) -> None:
        self.u.SwitchToThisWindow(h, True)

    def describe(self, h: int) -> str:
        if not h:
            return "none"
        buf = ctypes.create_unicode_buffer(128)
        cls = ctypes.create_unicode_buffer(64)
        try:
            self.u.GetWindowTextW(h, buf, 128)
            self.u.GetClassNameW(h, cls, 64)
        except Exception:
            pass
        return f"hwnd {h} class={cls.value!r} title={buf.value[:60]!r}"


def force_foreground(api, hwnd: int, tries: int = 4, backoff=FOCUS_BACKOFF_S, sleep=time.sleep) -> dict:
    """Bring `hwnd` to the foreground, retrying with backoff; verify with GetForegroundWindow. Returns
    {"ok", "tries", "holder"}: `holder` names the window that still holds the foreground after a failure (a Claude/panel window that keeps
    stealing it, say), "" on success. `api` is a _Win32Focus (or a fake)."""
    want = api.root(hwnd)
    holder = ""
    n = 0
    for n in range(1, max(1, tries) + 1):
        fg = api.foreground()
        if api.root(fg) == want:
            return {"ok": True, "tries": n, "holder": ""}
        cur, fgt, tgt = api.current_thread(), api.thread_of(fg), api.thread_of(hwnd)
        # try 1: the standard sequence. From try 2 on (a toast / flyout / lock screen keeps the foreground) add the heavier remedies:
        # AllowSetForegroundWindow(ANY), foreground-lock timeout 0 for the call, and after SetForegroundWindow a TOPMOST pulse +
        # SwitchToThisWindow so at least the z-order is right.
        heavy = n >= 2
        old_lock = None
        try:
            if heavy and hasattr(api, "allow_any"):
                api.allow_any()
            if heavy and hasattr(api, "lock_timeout"):
                old_lock = api.lock_timeout(None)
                api.lock_timeout(0)
            api.show(hwnd, SW_RESTORE if api.iconic(hwnd) else SW_SHOW)
            api.alt_tap()
            api.attach(cur, fgt, True)
            api.attach(cur, tgt, True)
            try:
                api.to_top(hwnd)
                api.set_fg(hwnd)
                if heavy and hasattr(api, "switch_to") and api.root(api.foreground()) != want:
                    api.switch_to(hwnd)
                if heavy and hasattr(api, "topmost_pulse") and api.root(api.foreground()) != want:
                    api.topmost_pulse(hwnd)
            finally:
                api.attach(cur, tgt, False)
                api.attach(cur, fgt, False)
        except Exception as e:                      # a failing call must not stop the retries
            holder = f"error {e!r}"
        finally:
            if old_lock is not None:
                try:
                    api.lock_timeout(old_lock)
                except Exception:                   # noqa: BLE001
                    pass
        if api.root(api.foreground()) == want:
            return {"ok": True, "tries": n, "holder": ""}
        if n < tries:
            sleep(backoff[min(n - 1, len(backoff) - 1)])
    holder = api.describe(api.foreground()) if hasattr(api, "describe") else holder
    return {"ok": False, "tries": n, "holder": holder}


# Playing while the game is visible but not focused (2026-12-06 153302_m2: a "New notification" toast held the foreground, focus failed
# twice, 283 ticks were skipped with the bank full and the left tower lost ~900 hp in ~10 s). A drag goes to the window under the cursor, so
# only a window over the cards or over most of the arena really blocks it. The old test (any of 9 samples covered, anywhere) refused to play
# when a toast merely overlapped a corner.
CARD_BAR_FY = 0.85
MAX_ARENA_COVER = 1 / 3
PLAY_GRID = tuple((fx, fy) for fy in (0.12, 0.28, 0.44, 0.6, 0.76) for fx in (0.15, 0.5, 0.85)) + \
    tuple((fx, fy) for fy in (0.88, 0.94, 0.985) for fx in (0.1, 0.3, 0.5, 0.7, 0.9))


def judge_cover(covered: list, total_arena: Optional[int] = None) -> Tuple[bool, str]:
    """Decide from the covered grid samples (dicts with fx, fy) whether drags can still reach the game. Any covered sample on the card
    bar (fy >= CARD_BAR_FY) blocks play; so does an arena covered over MAX_ARENA_COVER of its samples. Returns (ok, reason)."""
    if total_arena is None:
        total_arena = sum(1 for _, fy in PLAY_GRID if fy < CARD_BAR_FY)
    bar = [c for c in covered if c["fy"] >= CARD_BAR_FY]
    arena = [c for c in covered if c["fy"] < CARD_BAR_FY]
    if bar:
        return False, f"card bar covered at {len(bar)} points"
    if total_arena and len(arena) / total_arena > MAX_ARENA_COVER:
        return False, f"arena covered at {len(arena)}/{total_arena} points"
    return True, "clear" if not arena else f"only {len(arena)}/{total_arena} arena points covered"


def _sample_cover(hwnd: int):
    """(covered samples, number of arena samples that are on screen) over PLAY_GRID; a minimised window counts as fully covered."""
    from . import window as _w
    u = ctypes.windll.user32  # type: ignore[attr-defined]
    if u.IsIconic(hwnd):
        return [{"fx": 0.5, "fy": 0.99, "title": "minimised", "class": ""}], 1
    rect = _w.get_rect(hwnd)
    if rect is None:
        return [{"fx": 0.5, "fy": 0.99, "title": "no rect", "class": ""}], 1
    mine = u.GetAncestor(hwnd, _w.GA_ROOT)
    sw, sh = u.GetSystemMetrics(0), u.GetSystemMetrics(1)
    out, arena = [], 0
    for fx, fy in PLAY_GRID:
        px, py = rect.left + int(rect.width * fx), rect.top + int(rect.height * fy)
        if py >= sh or px >= sw or px < 0 or py < 0:
            continue
        if fy < CARD_BAR_FY:
            arena += 1
        owner = _w.root_at_point(px, py)
        if owner != mine and not _w._is_overlay(owner) and not (fy > 0.95 and _w._is_taskbar(owner)):
            out.append({"fx": fx, "fy": fy, "title": _w._safe_title(owner), "class": _w._class_name(owner)})
    return out, arena
