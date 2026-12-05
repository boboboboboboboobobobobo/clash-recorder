"""On-screen overlay: draws what the recorder sees on top of the Clash Royale window.

    python overlay.py                      # over the game window, reading state/latest.json
    python overlay.py --demo --title Notepad            # synthetic moving units over any window (no game needed)
    python overlay.py --demo state/some_saved_latest.json --title Notepad

A box around each detected troop (enemy red, friendly blue) with its name or "?", tower HP numbers, the elixir reading and the
hand card names, and a loud NO DATA marker when state/latest.json is older than 1.5 s or the recorder's status is not "ok".

Read-only and inert: the window is borderless, topmost, layered with a colour key, and carries WS_EX_TRANSPARENT |
WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE, so it never takes focus and every click falls through to the game. It is excluded from
screen capture (SetWindowDisplayAffinity WDA_EXCLUDEFROMCAPTURE), so the recorder's mss grab does not see the drawings; when
that call fails the overlay says so and draws only a status line in the title bar, outside everything the recorder reads.
It sends no input, and imports neither numpy nor OpenCV (standard library only).
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys
import time
from pathlib import Path
from typing import Callable, Optional

ROOT = Path(__file__).resolve().parent
STATE_PATH = ROOT / "state" / "latest.json"
PLAN_PATH = ROOT / "state" / "plan.json"         # written by play.py right before it plays: where each card goes
PLAN_SHOW_S = 2.5                                # how long a placement line stays up
SLOT_CENTERS_X, SLOT_Y = [204, 292, 380, 467], 778     # advise.SLOT_CENTERS_X / SLOT_Y (reference px)
CONFIG_PATH = ROOT / "config.json"

STALE_S = 1.5
REF_SIZE = (524, 868)
# the layout model of clash_recorder/layout.py (reference px -> standard 730x1200 frame -> this window's viewport)
STD_SIZE = (730, 1200)
STD_VIEWPORT = (84.0, 46.0, 730.0, 1195.0)
STRIP_TOP_STD = 980.0
# clash_recorder/units.py CROP_WINDOW: the unit body is 24 px either side of the badge centre, 4 px above to 40 px below
UNIT_BOX = (-24.0, -4.0, 24.0, 40.0)
DEFAULT_SLOTS = [[165, 728, 244, 828], [253, 728, 332, 828], [340, 728, 419, 828], [428, 728, 507, 828]]
DEFAULT_ELIXIR_ROI = [184, 838, 508, 858]
# where each tower's HP number is written (reference px), beside the tower so the game's own plate stays readable
TOWER_LABEL_XY = {"enemy_left": (172, 138), "enemy_right": (409, 138), "enemy_king": (362, 95),
                  "your_left": (172, 500), "your_right": (409, 500), "your_king": (362, 600)}

RED, BLUE, YELLOW, WHITE, GREEN, GREY = "#ff3b30", "#3aa0ff", "#ffd60a", "#ffffff", "#34e06a", "#c0c0c0"
KEY_COLOUR = "#010203"          # the colour that is fully transparent (and click-through even without WS_EX_TRANSPARENT)


# ------------------------------------------------------------------------------------------------ pure parts (tested)
def parse_state(text) -> Optional[dict]:
    """latest.json text -> dict, or None for an empty / truncated / non-object file (the caller keeps its last state)."""
    if isinstance(text, bytes):
        try:
            text = text.decode("utf-8")
        except UnicodeDecodeError:
            return None
    if not text or not text.strip():
        return None
    try:
        d = json.loads(text)
    except ValueError:
        return None
    return d if isinstance(d, dict) else None


def state_age(state: Optional[dict], now: float, mtime: Optional[float] = None) -> Optional[float]:
    """Seconds since the frame behind `state` was grabbed (its "wall"), else since the file was written; None when unknown."""
    wall = None
    if state:
        wall = state.get("wall") or state.get("capture_wall")
    if not isinstance(wall, (int, float)):
        wall = mtime
    if wall is None:
        return None
    return max(0.0, now - float(wall))


def health(state: Optional[dict], now: float, mtime: Optional[float] = None, stale_s: float = STALE_S) -> tuple:
    """(kind, detail). kind: "ok" (fresh and the recorder reads the game), "stale" (file missing or older than stale_s),
    "blind" (fresh, but the recorder's status is not ok: occluded, window_not_found, error ...)."""
    age = state_age(state, now, mtime)
    if state is None or age is None:
        return "stale", "no state file" if age is None else fmt_age(age)
    if age > stale_s:
        return "stale", fmt_age(age)
    status = state.get("status")
    if status != "ok":
        by = (state.get("cover") or {}).get("by") or []
        return "blind", str(status) + (f" by {', '.join(map(str, by))[:40]}" if by else "")
    return "ok", ""


def fmt_age(age: float) -> str:
    """Coarse on purpose: the text changes (and the overlay redraws) twice a second at most."""
    if age < 10:
        return f"{math.floor(age * 2) / 2:.1f} s"
    if age < 120:
        return f"{int(age)} s"
    if age < 7200:
        return f"{int(age // 60)} min"
    return f"{int(age // 3600)} h"


def make_mapper(layout: Optional[dict], w: int, h: int, ref_size=REF_SIZE) -> Callable[[float, float], tuple]:
    """Reference px -> pixel inside a window of w x h.

    Without a layout this is menu.ref_to_screen minus the window origin (x * w / 524, y * h / 868). With the recorder's
    latest.json["layout"] it is clash_recorder.layout.Layout.ref_to_frame (the game letterboxes its picture inside the
    window), scaled if the window has been resized since the recorder measured it."""
    rw, rh = ref_size
    try:
        fw, fh = layout["frame"]
        x0, y0, x1, y1 = layout["viewport"]
        a, b = layout.get("arena") or (1.0, 0.0)
        strip_dy = float(layout.get("strip_dy") or 0.0)
        if fw <= 0 or fh <= 0 or x1 <= x0 or y1 <= y0:
            raise ValueError
    except (TypeError, KeyError, ValueError):
        return lambda x, y: (x * w / rw, y * h / rh)
    v0 = STD_VIEWPORT
    kx, ky = (x1 - x0) / (v0[2] - v0[0]), (y1 - y0) / (v0[3] - v0[1])
    qx, qy = w / fw, h / fh

    def f(x: float, y: float) -> tuple:
        sx, sy = x * STD_SIZE[0] / rw, y * STD_SIZE[1] / rh
        if sy >= STRIP_TOP_STD:                                   # the hand strip: no arena correction, its own y offset
            fx, fy = kx * sx + x0 - v0[0] * kx, ky * sy + y0 + (strip_dy - v0[1]) * ky
        else:
            fx, fy = a * kx * sx + x0 + (b - v0[0]) * kx, ky * sy + y0 - v0[1] * ky
        return fx * qx, fy * qy
    return f


def unit_label(u: dict) -> str:
    name = u.get("type") or "?"
    hp = u.get("hp")
    if isinstance(hp, (int, float)) and hp < 0.995:
        name += f" {round(hp * 100)}%"
    return name


def tower_label(state: dict, key: str) -> Optional[str]:
    v = (state.get("towers_abs") or {}).get(key)
    if isinstance(v, (int, float)):
        return "dead" if v <= 0 else str(int(v))
    frac = (state.get("towers") or {}).get(key)
    if isinstance(frac, (int, float)):
        return f"{round(frac * 100)}%"
    return None


def hand_label(slot: dict) -> str:
    st = slot.get("state")
    if st == "card":
        return str(slot.get("card") or "?")
    return "-" if st == "empty" else "?"


def plan_items(plan: Optional[dict], now: float, R: Callable, px: int, show_s: float = PLAN_SHOW_S) -> list:
    """The placement line: hand slot -> target for each play in state/plan.json, while the plan is younger than show_s.
    ("line", x0, y0, x1, y1, colour, width), a square on the target and the card name beside it."""
    out: list = []
    try:
        if not plan or not 0 <= now - float(plan["wall"]) <= show_s:
            return out
        col = YELLOW if plan.get("dry_run") else GREEN
        for p in plan.get("plays") or []:
            slot, (tx, ty) = int(p["slot"]), p["to_ref"]
            if not 0 <= slot < len(SLOT_CENTERS_X):
                continue
            x0, y0 = R(SLOT_CENTERS_X[slot], SLOT_Y - 40)
            x1, y1 = R(float(tx), float(ty))
            r = max(8, px)
            out.append(("line", x0, y0, x1, y1, col, 3))
            out.append(("rect", x1 - r, y1 - r, x1 + r, y1 + r, col, 3, False))
            out.append(("text", x1, y1 - r - 2, str(p.get("card") or "?"), col, "s", px))
    except (KeyError, TypeError, ValueError):
        return []
    return out


def build_items(state: Optional[dict], w: int, h: int, now: float, mtime: Optional[float] = None, *, cfg: Optional[dict] = None,
                safe: bool = False, stale_s: float = STALE_S, plan: Optional[dict] = None) -> list:
    """Everything to draw, in window-local pixels, as plain tuples (so two frames compare with ==):
    ("rect", x0, y0, x1, y1, colour, width, dashed) and ("text", x, y, string, colour, anchor, px).
    `safe` (the window could not be excluded from capture): only the status line in the title bar."""
    cfg = cfg or {}
    ref = tuple(cfg.get("ref_size") or REF_SIZE)
    m = make_mapper((state or {}).get("layout"), w, h, ref)
    px = max(10, round(15 * w / STD_SIZE[0]))
    items: list = []

    def R(x: float, y: float) -> tuple:
        fx, fy = m(x, y)
        return round(fx), round(fy)

    title_xy = (w // 2, max(8, round(23 * h / STD_SIZE[1])))
    kind, detail = health(state, now, mtime, stale_s)
    if kind != "ok":
        msg = ("NO DATA  " + detail) if kind == "stale" else ("RECORDER BLIND: " + detail)
        items.append(("text", title_xy[0], title_xy[1], msg, RED, "center", px))
        if not safe:
            items.append(("rect", 2, 2, w - 3, h - 3, RED, 4, False))
            cx, cy = R(ref[0] * 0.55, ref[1] * 0.42)
            items.append(("text", cx, cy, msg, RED, "center", px * 2))
            if kind == "stale":
                items.append(("text", cx, cy + px * 3, "recorder not running or stalled", RED, "center", px))
        return items

    units = [(u, RED) for u in state.get("enemy_units") or []] + [(u, BLUE) for u in state.get("friendly_units") or []]
    untyped = sum(1 for u, _ in units if not u.get("type"))
    parts = ["REC ok"]
    if state.get("in_match") and "enemy_units" in state:
        el = state.get("elixir")
        parts.append("elixir " + ("?" if el is None else f"{el:.1f}"))
        parts.append(f"units {len(state.get('enemy_units') or [])}E {len(state.get('friendly_units') or [])}F"
                     + (f" ({untyped} ?)" if untyped else ""))
        poor = (state.get("perception") or {}).get("poor") or []
        if poor:
            parts.append("POOR: " + ",".join(map(str, poor))[:50])
    else:
        poor = []
        parts.append("no battle on screen")
    poor_flag = bool(poor)
    items.append(("text", title_xy[0], title_xy[1], "   ".join(parts), YELLOW if poor_flag else GREEN, "center", px))
    if safe or not state.get("in_match") or "enemy_units" not in state:
        return items

    for u, col in units:
        try:
            x, y = float(u["x"]), float(u["y"])
        except (KeyError, TypeError, ValueError):
            continue
        x0, y0 = R(x + UNIT_BOX[0], y + UNIT_BOX[1])
        x1, y1 = R(x + UNIT_BOX[2], y + UNIT_BOX[3])
        items.append(("rect", x0, y0, x1, y1, col, 2, bool(u.get("stale"))))
        items.append(("text", (x0 + x1) // 2, y1 + 2, unit_label(u), col if u.get("type") else YELLOW, "n", px))

    for key, (tx, ty) in TOWER_LABEL_XY.items():
        lab = tower_label(state, key)
        if lab is not None:
            x, y = R(tx, ty)
            items.append(("text", x, y, lab, RED if key.startswith("enemy") else BLUE, "center", px))

    slots = cfg.get("slots") or DEFAULT_SLOTS
    for s in state.get("hand") or []:
        i = s.get("slot")
        if not isinstance(i, int) or not 0 <= i < len(slots):
            continue
        sx0, sy0, sx1, _ = slots[i]
        x, y = R((sx0 + sx1) / 2, sy0 + 2)
        items.append(("text", x, y, hand_label(s), WHITE if s.get("state") == "card" else YELLOW, "n", max(9, px - 3)))
    roi = (cfg.get("elixir_bar") or {}).get("roi") or DEFAULT_ELIXIR_ROI
    el = state.get("elixir")
    x, y = R(roi[0] - 34, (roi[1] + roi[3]) / 2 - 22)
    items.append(("text", x, y, "?" if el is None else f"{el:.1f}", WHITE if el is not None else YELLOW, "center", px + 2))
    items.extend(plan_items(plan, now, R, px))
    return items


def demo_state(now: float, phase: Optional[float] = None) -> dict:
    """A synthetic battle frame: two enemy units and two friendly ones on slow circles, towers, hand, elixir."""
    p = now * 0.8 if phase is None else phase
    c, s = math.cos(p), math.sin(p)
    return {"status": "ok", "in_match": True, "match": 0, "t": round(now % 300, 2), "wall": now, "elixir": round(5 + 4 * s, 1),
            "hand": [{"slot": 0, "state": "card", "card": "Knight"}, {"slot": 1, "state": "card", "card": "Arrows"},
                     {"slot": 2, "state": "unknown"}, {"slot": 3, "state": "empty"}],
            "towers": {"enemy_left": 1.0, "enemy_right": 0.49, "your_left": 0.8, "your_right": None, "enemy_king": 1.0, "your_king": 1.0},
            "towers_abs": {"enemy_left": 2534, "enemy_right": 932, "your_left": 2010, "your_right": 0, "enemy_king": None,
                           "your_king": 4008},
            "perception": {"poor": []},
            "enemy_units": [{"team": "enemy", "x": round(180 + 40 * c, 1), "y": round(300 + 40 * s, 1), "hp": 1.0, "type": None,
                             "stale": False},
                            {"team": "enemy", "x": round(400 - 30 * c, 1), "y": round(250 + 50 * s, 1), "hp": 0.63, "type": "Giant",
                             "stale": False}],
            "friendly_units": [{"team": "friendly", "x": round(290 + 60 * s, 1), "y": round(480 + 20 * c, 1), "hp": 1.0,
                                "type": "Musketeer", "stale": False},
                               {"team": "friendly", "x": 380.0, "y": 560.0, "hp": 0.4, "type": None, "stale": True}]}


def read_state_file(path: Path) -> Optional[dict]:
    """One short read (the recorder replaces the file atomically and retries while a reader holds it open, so the handle
    is held only for the read itself). None when the file is missing, locked, or not a JSON object."""
    try:
        with open(path, "rb") as f:
            raw = f.read()
    except OSError:
        return None
    return parse_state(raw)


def title_matches(title: str, contains: str, excludes, loose: bool) -> bool:
    """The recorder's rule (window.find_window): the title STARTS with `contains` and has none of `excludes`.
    `loose` (--title): a plain case-insensitive substring match."""
    t, c = title.lower(), contains.lower()
    if not c:
        return False
    if loose:
        return c in t
    return t.startswith(c) and not any(x.lower() in t for x in excludes)


# ------------------------------------------------------------------------------------------------ Win32 (not unit-tested)
GWL_EXSTYLE = -20
WS_EX_LAYERED, WS_EX_TRANSPARENT, WS_EX_TOOLWINDOW, WS_EX_NOACTIVATE, WS_EX_TOPMOST = 0x80000, 0x20, 0x80, 0x08000000, 0x8
WANTED_EX = WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE
WDA_EXCLUDEFROMCAPTURE = 0x11
SWP_NOSIZE, SWP_NOMOVE, SWP_NOACTIVATE, SWP_SHOWWINDOW, SWP_HIDEWINDOW = 0x1, 0x2, 0x10, 0x40, 0x80
HWND_TOPMOST = -1
OVERLAY_TITLE = "clash overlay"


class Win:
    """The few user32 calls the overlay needs, with pointer-sized handle types."""

    def __init__(self) -> None:
        import ctypes
        from ctypes import wintypes
        self.ct, self.wt = ctypes, wintypes
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)        # physical pixels, like the recorder
        except Exception:
            try:
                ctypes.windll.user32.SetProcessDPIAware()
            except Exception:
                pass
        u = ctypes.WinDLL("user32", use_last_error=True)
        vp = ctypes.c_void_p
        self.EnumProc = ctypes.WINFUNCTYPE(wintypes.BOOL, vp, wintypes.LPARAM)
        u.EnumWindows.argtypes = [self.EnumProc, wintypes.LPARAM]
        for name in ("IsWindow", "IsWindowVisible", "IsIconic", "GetWindowTextLengthW"):
            getattr(u, name).argtypes = [vp]
        u.GetWindowTextW.argtypes = [vp, wintypes.LPWSTR, ctypes.c_int]
        u.GetWindowRect.argtypes = [vp, ctypes.POINTER(wintypes.RECT)]
        get = getattr(u, "GetWindowLongPtrW", None) or u.GetWindowLongW
        put = getattr(u, "SetWindowLongPtrW", None) or u.SetWindowLongW
        get.restype, get.argtypes = ctypes.c_ssize_t, [vp, ctypes.c_int]
        put.restype, put.argtypes = ctypes.c_ssize_t, [vp, ctypes.c_int, ctypes.c_ssize_t]
        self._get, self._put = get, put
        u.SetWindowPos.argtypes = [vp, vp, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.UINT]
        u.SetWindowDisplayAffinity.restype, u.SetWindowDisplayAffinity.argtypes = wintypes.BOOL, [vp, wintypes.DWORD]
        u.GetForegroundWindow.restype = vp
        u.SetForegroundWindow.argtypes = [vp]
        u.GetShellWindow.restype = vp
        self.u = u

    def title(self, hwnd) -> str:
        n = self.u.GetWindowTextLengthW(hwnd)
        buf = self.ct.create_unicode_buffer(n + 1)
        self.u.GetWindowTextW(hwnd, buf, n + 1)
        return buf.value

    def rect(self, hwnd) -> Optional[tuple]:
        r = self.wt.RECT()
        if not self.u.GetWindowRect(hwnd, self.ct.byref(r)):
            return None
        return r.left, r.top, r.right, r.bottom

    def usable(self, hwnd) -> bool:
        return bool(hwnd and self.u.IsWindow(hwnd) and self.u.IsWindowVisible(hwnd) and not self.u.IsIconic(hwnd))

    def find(self, contains: str, excludes, loose: bool, skip=None) -> Optional[int]:
        """Largest visible, non-minimised top-level window matching the title rule (portrait only for the game rule)."""
        found: list = []

        def cb(hwnd, _l):
            if hwnd == skip or not self.usable(hwnd):
                return True
            t = self.title(hwnd)
            if t != OVERLAY_TITLE and title_matches(t, contains, excludes, loose):
                r = self.rect(hwnd)
                if r:
                    w, h = r[2] - r[0], r[3] - r[1]
                    if loose and w > 50 and h > 50 or (w > 150 and h > 250 and h >= w * 1.2):
                        found.append((w * h, hwnd))
            return True

        self.u.EnumWindows(self.EnumProc(cb), 0)
        return max(found)[1] if found else None

    def make_inert(self, hwnd) -> int:
        ex = self._get(hwnd, GWL_EXSTYLE)
        if ex & WANTED_EX != WANTED_EX:
            self._put(hwnd, GWL_EXSTYLE, ex | WANTED_EX)
            ex = self._get(hwnd, GWL_EXSTYLE)
        return ex

    def exclude_from_capture(self, hwnd) -> tuple:
        ok = bool(self.u.SetWindowDisplayAffinity(hwnd, WDA_EXCLUDEFROMCAPTURE))
        return ok, 0 if ok else self.ct.get_last_error()

    def give_back_focus(self, mine, to) -> bool:
        """Tk makes its first window the foreground window when it is created. Hand the foreground back (to the window that
        had it, else the desktop) so the overlay never holds it; True when it had to."""
        if self.u.GetForegroundWindow() != mine:
            return False
        self.u.SetForegroundWindow(to if to and to != mine and self.u.IsWindow(to) else self.u.GetShellWindow())
        return True

    def place(self, hwnd, x, y, w, h) -> None:
        self.u.SetWindowPos(hwnd, HWND_TOPMOST, x, y, w, h, SWP_NOACTIVATE | SWP_SHOWWINDOW)

    def hide(self, hwnd) -> None:
        self.u.SetWindowPos(hwnd, 0, 0, 0, 0, 0, SWP_NOACTIVATE | SWP_NOMOVE | SWP_NOSIZE | SWP_HIDEWINDOW | 0x4)


class Overlay:
    def __init__(self, args, cfg: dict) -> None:
        import tkinter as tk
        self.args, self.cfg, self.tk = args, cfg, tk
        self.win = Win()                                  # before Tk: DPI awareness must be set first
        self.loose = bool(args.title)
        self.contains = args.title or cfg.get("window_title_contains", "Clash Royale")
        self.excludes = [] if args.title else list(cfg.get("window_title_excludes", []))
        fg_before = self.win.u.GetForegroundWindow()
        root = self.root = tk.Tk()
        root.title(OVERLAY_TITLE)
        root.overrideredirect(True)
        root.geometry("1x1+-32000+-32000")                # off screen until placed
        root.configure(bg=KEY_COLOUR)
        root.attributes("-transparentcolor", KEY_COLOUR)
        root.attributes("-topmost", True)
        self.canvas = tk.Canvas(root, bg=KEY_COLOUR, highlightthickness=0, bd=0)
        self.canvas.pack(fill="both", expand=True)
        root.update()
        self.hwnd = int(root.frame(), 16)
        self.ex = self.win.make_inert(self.hwnd)
        self.win.hide(self.hwnd)
        took = self.win.give_back_focus(self.hwnd, fg_before)
        fg_now = self.win.u.GetForegroundWindow()
        self.shown = False
        self.safe = False
        if args.no_exclude:
            print("overlay: --no-exclude: the window is NOT hidden from screen capture (testing only; do not run the recorder)",
                  flush=True)
        else:
            ok, err = self.win.exclude_from_capture(self.hwnd)
            if not ok:
                self.safe = True
                print("=" * 78 + f"\noverlay: SetWindowDisplayAffinity(WDA_EXCLUDEFROMCAPTURE) FAILED (error {err}).\n"
                      "The recorder's screen grab would see the drawings, so NO boxes are drawn:\n"
                      "only a status line in the title bar (outside everything the recorder reads).\n" + "=" * 78, flush=True)
        print(f"overlay: hwnd {self.hwnd:#x} exstyle {self.ex:#x} "
              f"(layered|transparent|toolwindow|noactivate {'set' if self.ex & WANTED_EX == WANTED_EX else 'MISSING'}), "
              f"capture exclusion {'off' if args.no_exclude else ('FAILED' if self.safe else 'on')}, "
              f"focus {'taken by Tk at start-up and handed back' if took else 'never taken'}: foreground is "
              f"{'the same window as before' if fg_now == fg_before else ('STILL THE OVERLAY' if fg_now == self.hwnd else 'another window')}",
              flush=True)
        self.target = None
        self.rect = None
        self.next_find = 0.0
        self.state, self.mtime, self.next_read = None, None, 0.0
        self.plan, self.plan_mtime = None, None
        self.demo_file_state = None
        if args.demo and args.demo != "synthetic":
            self.demo_file_state = read_state_file(Path(args.demo))
            if self.demo_file_state is None:
                raise SystemExit(f"overlay: cannot read demo state {args.demo}")
        self.last_items = None
        self.pool: list = []                       # [(item tuple, canvas ids)] in drawing order
        self.fonts: dict = {}
        self.redraws = self.ticks = self.checks = 0
        self.t0, self.cpu0 = time.time(), time.process_time()
        self.read_period = 1.0 / max(1.0, args.hz)
        self.tick_ms = max(20, int(args.follow_ms))
        self.said = None

    # ---- one step -------------------------------------------------------------------------------------------------
    def follow(self, now: float) -> bool:
        w = self.win
        if not w.usable(self.target):
            self.target = None
            if now >= self.next_find:
                self.next_find = now + 1.0
                self.target = w.find(self.contains, self.excludes, self.loose, skip=self.hwnd)
        r = w.rect(self.target) if self.target else None
        if not r or r[2] - r[0] < 20 or r[3] - r[1] < 20:
            if self.shown:
                w.hide(self.hwnd)
                self.shown, self.rect = False, None
            self.say("target window not found or minimised: overlay hidden")
            return False
        if r != self.rect or not self.shown:
            self.rect = r
            w.place(self.hwnd, r[0], r[1], r[2] - r[0], r[3] - r[1])
            self.shown = True
            self.last_items = None
            self.say(f"over '{w.title(self.target)[:40]}' at {r}")
        return True

    def say(self, msg: str) -> None:
        if msg != self.said:
            self.said = msg
            print(time.strftime("%H:%M:%S"), "overlay:", msg, flush=True)

    def load(self, now: float) -> None:
        if self.args.demo:
            if self.demo_file_state is not None:
                self.state = dict(self.demo_file_state, wall=now, capture_wall=now)
            else:
                self.state = demo_state(now)
            self.mtime = now
            self.plan = {"wall": now - (now % 4.0), "dry_run": False, "plays": [{"card": "Knight", "slot": 0, "to_ref": [290, 520]}]}
            return
        try:
            mt = os.stat(self.args.state).st_mtime
        except OSError:
            self.state, self.mtime = None, None
            return
        try:
            pm = os.stat(PLAN_PATH).st_mtime
            if pm != self.plan_mtime:
                pl = read_state_file(PLAN_PATH)
                if pl is not None:
                    self.plan, self.plan_mtime = pl, pm
        except OSError:
            self.plan = None
        if mt != self.mtime:
            st = read_state_file(Path(self.args.state))
            if st is not None:                       # a failed read keeps the previous state; its age then shows it
                self.state, self.mtime = st, mt

    def tick(self) -> None:
        now = time.time()
        self.ticks += 1
        try:
            if self.follow(now):
                if now >= self.next_read:
                    self.next_read = now + self.read_period
                    self.load(now)
                    self.checks += 1
                    if self.checks % 8 == 0:
                        self.win.make_inert(self.hwnd)      # Tk can rebuild the wrapper's styles; keep the window inert
                        if self.win.give_back_focus(self.hwnd, self.target):
                            self.say("the overlay had the keyboard focus: handed it to the window underneath")
                    w, h = self.rect[2] - self.rect[0], self.rect[3] - self.rect[1]
                    items = build_items(self.state, w, h, now, self.mtime, cfg=self.cfg, safe=self.safe, plan=self.plan)
                    if items != self.last_items:
                        self.last_items = items
                        self.draw(items)
        except Exception as exc:                            # never die on a bad frame
            self.say(f"error {exc!r}")
        if self.args.seconds and now - self.t0 >= self.args.seconds:
            self.root.destroy()
            return
        self.root.after(self.tick_ms, self.tick)

    def font(self, px: int):
        f = self.fonts.get(px)
        if f is None:
            from tkinter import font as tkfont
            f = self.fonts[px] = tkfont.Font(family="Segoe UI", size=-px, weight="bold")
        return f

    def draw(self, items: list) -> None:
        """Bring the canvas to `items`, touching only what changed: an item that keeps its place in the list and its kind is
        moved / recoloured in place (one Tk call for a moved box, two for a moved label) and left alone when identical."""
        c, pool = self.canvas, self.pool
        self.redraws += 1
        for i, it in enumerate(items):
            old = pool[i] if i < len(pool) else None
            if old is not None and old[0] == it:
                continue
            if old is not None and old[0][0] != it[0]:
                for _, ids in pool[i:]:
                    c.delete(*ids)
                del pool[i:]
                old = None
            if it[0] == "rect":
                _, x0, y0, x1, y1, col, width, dashed = it
                if old is None:
                    ids = (c.create_rectangle(x0, y0, x1, y1, outline=col, width=width, dash=(5, 4) if dashed else ()),)
                else:
                    ids, o = old[1], old[0]
                    if o[1:5] != it[1:5]:
                        c.coords(ids[0], x0, y0, x1, y1)
                    if o[5:] != it[5:]:
                        c.itemconfigure(ids[0], outline=col, width=width, dash=(5, 4) if dashed else ())
            elif it[0] == "line":
                _, x0, y0, x1, y1, col, width = it
                if old is None:
                    ids = (c.create_line(x0, y0, x1, y1, fill=col, width=width, arrow="last", arrowshape=(14, 16, 6)),)
                else:
                    ids = old[1]
                    c.coords(ids[0], x0, y0, x1, y1)
                    c.itemconfigure(ids[0], fill=col, width=width)
            else:
                _, x, y, s, col, anchor, px = it
                if old is None:
                    f = self.font(px)
                    ids = (c.create_text(x + 1, y + 1, text=s, fill="#000000", anchor=anchor, font=f),     # shadow for contrast
                           c.create_text(x, y, text=s, fill=col, anchor=anchor, font=f))
                else:
                    ids, o = old[1], old[0]
                    if o[1:3] != it[1:3]:
                        c.coords(ids[0], x + 1, y + 1)
                        c.coords(ids[1], x, y)
                    if o[3:] != it[3:]:
                        f = self.font(px)
                        c.itemconfigure(ids[0], text=s, anchor=anchor, font=f)
                        c.itemconfigure(ids[1], text=s, fill=col, anchor=anchor, font=f)
            if old is None:
                pool.append((it, ids))
            else:
                pool[i] = (it, ids)
        for _, ids in pool[len(items):]:
            c.delete(*ids)
        del pool[len(items):]

    def run(self) -> None:
        self.root.after(10, self.tick)
        try:
            self.root.mainloop()
        except KeyboardInterrupt:
            pass
        finally:
            el = max(1e-6, time.time() - self.t0)
            cpu = time.process_time() - self.cpu0
            print(f"overlay: ran {el:.1f} s, {self.ticks} ticks, {self.redraws} redraws, "
                  f"CPU {cpu:.2f} s = {100 * cpu / el:.2f} % of one core", flush=True)
            try:
                self.root.destroy()
            except Exception:
                pass


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--state", default=str(STATE_PATH), help="state file to follow (default state/latest.json)")
    ap.add_argument("--title", default="", help="draw over the window whose title contains this (default: the game window)")
    ap.add_argument("--demo", nargs="?", const="synthetic", default="",
                    help="no recorder needed: synthetic moving units, or a saved state file given after --demo")
    ap.add_argument("--hz", type=float, default=6.0, help="how often the state is read and drawn (default 6)")
    ap.add_argument("--follow-ms", type=int, default=60, help="how often the window position is checked (default 60 ms)")
    ap.add_argument("--seconds", type=float, default=0.0, help="exit after this many seconds (testing)")
    ap.add_argument("--no-exclude", action="store_true",
                    help="testing only: leave the overlay visible to screen capture (never with the recorder running)")
    args = ap.parse_args(argv)
    if sys.platform != "win32":
        print("overlay: Windows only")
        return 2
    try:
        cfg = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        cfg = {}
    Overlay(args, cfg).run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
