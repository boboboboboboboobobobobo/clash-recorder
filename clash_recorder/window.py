"""Win32 window lookup and screen-region capture. Read-only: never sends input."""
from __future__ import annotations

import ctypes
from ctypes import wintypes
from dataclasses import dataclass
from typing import Optional

import cv2
import numpy as np

user32 = ctypes.windll.user32  # type: ignore[attr-defined]

GA_ROOT = 2


def enable_dpi_awareness() -> None:
    """Must run before any window/screen query so coordinates are physical pixels."""
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)  # type: ignore[attr-defined]
    except Exception:
        try:
            user32.SetProcessDPIAware()
        except Exception:
            pass


@dataclass(frozen=True)
class Rect:
    left: int
    top: int
    right: int
    bottom: int
    inner: Optional[tuple] = None    # emulator only: (left, top, right, bottom) of the game picture on screen; the rest of the rect is padding

    @property
    def width(self) -> int:
        return self.right - self.left

    @property
    def height(self) -> int:
        return self.bottom - self.top


def _title(hwnd: int) -> str:
    n = user32.GetWindowTextLengthW(hwnd)
    buf = ctypes.create_unicode_buffer(n + 1)
    user32.GetWindowTextW(hwnd, buf, n + 1)
    return buf.value


def _raw_rect(hwnd: int) -> Optional[Rect]:
    r = wintypes.RECT()
    if not user32.GetWindowRect(hwnd, ctypes.byref(r)):
        return None
    return Rect(r.left, r.top, r.right, r.bottom)


# --- BlueStacks -------------------------------------------------------------------------------------------------------
# Measured 2026-12-17 on BlueStacks App Player 5.22.297.1001 (Pie64), maximized on a 1920x1200 screen, Clash Royale 17.456.261206:
# the top-level window "BlueStacks App Player" holds a child window titled "HD-Player" that shows ONLY the Android picture; in a
# portrait game it was 650x1157 (aspect 0.562, the game viewport's own). PrintWindow on that child returned the game while another
# window covered it (83 ms). NOT measured: other BlueStacks versions, a landscape app, a non-maximized window, input.
# The rest of the code expects a Google Play Games window: a 46 px title bar and thin borders around the game (layout.TITLE_H,
# layout.BORDER). So the emulator's game picture is presented as such a window: `get_rect` returns the child's rect padded by
# those margins (Rect.inner = the real picture) and the grabs paste the picture into a frame of that size.
EMULATOR_TITLES = ("BlueStacks App Player",)
EMULATOR_CHILD_TITLE = "HD-Player"
_PAD = (2, 46, 5, 5)                 # left, top, right, bottom: layout.BORDER and layout.TITLE_H
_emulator: dict = {}                 # top-level hwnd -> child hwnd with the Android picture
GAME_WINDOWS = ("auto", "gpg", "bluestacks")


def game_window_mode() -> str:
    """Which program's window to play in: env CLASH_GAME_WINDOW, else config.json "game_window", else "auto".
    "gpg": only the game's own Google Play Games window (the behaviour before BlueStacks support); "bluestacks": only BlueStacks;
    "auto": Google Play Games when its window is open, else BlueStacks."""
    import json
    import os
    from pathlib import Path
    mode = os.environ.get("CLASH_GAME_WINDOW", "")
    if not mode:
        try:
            mode = json.loads((Path(__file__).resolve().parent.parent / "config.json").read_text(encoding="utf-8")).get("game_window", "")
        except (OSError, ValueError):
            mode = ""
    mode = str(mode).strip().lower()
    return mode if mode in GAME_WINDOWS else "auto"


def _emulator_child(top: int) -> Optional[int]:
    """The visible portrait child of a BlueStacks window that shows the Android picture, or None."""
    found: list[tuple[int, int]] = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def cb(hwnd, _lparam):
        if user32.IsWindowVisible(hwnd) and _title(hwnd) == EMULATOR_CHILD_TITLE:
            r = _raw_rect(hwnd)
            if r and r.width > 150 and r.height > 250 and r.height >= r.width * 1.2:
                found.append((r.width * r.height, hwnd))
        return True

    user32.EnumChildWindows(top, cb, 0)
    return max(found)[1] if found else None


def is_emulator(hwnd: int) -> bool:
    return hwnd in _emulator


def _is_game_title(title: str, contains: str, excludes: list[str]) -> bool:
    t, mode = title.lower(), game_window_mode()
    own = mode != "bluestacks" and t.startswith(contains.lower()) and not any(x.lower() in t for x in excludes)
    return own or (mode != "gpg" and any(t.startswith(e.lower()) for e in EMULATOR_TITLES))


def get_rect(hwnd: int) -> Optional[Rect]:
    child = _emulator.get(hwnd)
    if child is None:
        return _raw_rect(hwnd)
    g = _raw_rect(child) if user32.IsWindowVisible(child) else None
    if g is None or g.height < g.width * 1.2:
        return None                   # the picture is gone or landscape (no portrait game on screen)
    return Rect(g.left - _PAD[0], g.top - _PAD[1], g.right + _PAD[2], g.bottom + _PAD[3], (g.left, g.top, g.right, g.bottom))


def _framed(picture: np.ndarray, rect: Rect) -> np.ndarray:
    """The emulator's game picture inside a frame shaped like the game's own window: bright top line, dark title bar, borders."""
    out = np.zeros((rect.height, rect.width, 3), np.uint8)
    out[0] = 96
    h, w = min(picture.shape[0], rect.height - _PAD[1]), min(picture.shape[1], rect.width - _PAD[0])
    out[_PAD[1]:_PAD[1] + h, _PAD[0]:_PAD[0] + w] = picture[:h, :w]
    return out


def restore_minimized(contains: str, excludes: list[str]) -> bool:
    """Un-minimize the game window (title starts with `contains`) if it is minimized; True when one was restored."""
    hits: list[int] = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def cb(hwnd, _lparam):
        if user32.IsWindowVisible(hwnd) and user32.IsIconic(hwnd):
            if _is_game_title(_title(hwnd), contains, excludes):
                hits.append(hwnd)
        return True

    user32.EnumWindows(cb, 0)
    for h in hits:
        user32.ShowWindow(h, 9)          # SW_RESTORE
    return bool(hits)


def find_window(contains: str, excludes: list[str], restore: bool = False) -> Optional[int]:
    """Largest visible, non-minimized top-level window whose title contains `contains`.
    With restore=True a minimized game window is un-minimized first (hands-free farming)."""
    if restore and restore_minimized(contains, excludes):
        import time as _t
        _t.sleep(0.4)
    found: list[tuple[int, int]] = []
    mode = game_window_mode()

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def cb(hwnd, _lparam):
        if not user32.IsWindowVisible(hwnd) or user32.IsIconic(hwnd):
            return True
        title = _title(hwnd)
        # the game window is titled "Clash Royale - <account>"; a browser tab or a video named
        # "Clash Royale ..." must not match, so require the title to START with it and be portrait
        if mode != "bluestacks" and title.lower().startswith(contains.lower()) and not any(x.lower() in title.lower() for x in excludes):
            r = get_rect(hwnd)
            if r and r.width > 150 and r.height > 250 and r.height >= r.width * 1.2:
                found.append((r.width * r.height, hwnd))
        return True

    user32.EnumWindows(cb, 0)
    if found:
        return max(found)[1]
    return None if mode == "gpg" else _find_emulator()


def _find_emulator() -> Optional[int]:
    """A visible BlueStacks window that shows a portrait Android picture (used only when the game has no window of its own)."""
    tops: list[int] = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def cb(hwnd, _lparam):
        if user32.IsWindowVisible(hwnd) and not user32.IsIconic(hwnd) and any(_title(hwnd).startswith(e) for e in EMULATOR_TITLES):
            tops.append(hwnd)
        return True

    user32.EnumWindows(cb, 0)
    for top in tops:
        child = _emulator_child(top)
        if child:
            _emulator[top] = child
            return top
    return None


def window_title(hwnd: int) -> str:
    return _title(hwnd)


def root_at_point(x: int, y: int) -> Optional[int]:
    """Top-level window that owns the pixel at screen point (x, y)."""
    h = user32.WindowFromPoint(wintypes.POINT(x, y))
    if not h:
        return None
    return user32.GetAncestor(h, GA_ROOT) or h


COVER_POINTS = ((0.25, 0.25), (0.75, 0.25), (0.5, 0.5), (0.25, 0.75), (0.75, 0.75), (0.5, 0.9),
                (0.2, 0.985), (0.5, 0.985), (0.8, 0.985))


def cover_points(hwnd: int, rect: Rect) -> list[dict]:
    """The sample pixels of `hwnd` (nine, spread over it) that another top-level window owns: fx, fy, and that window's
    title and class, so the log can say WHAT covers the game."""
    mine = user32.GetAncestor(hwnd, GA_ROOT)
    out: list[dict] = []
    # the last three points sit on the bottom edge, where an auto-hide taskbar pops up over the elixir bar
    for fx, fy in COVER_POINTS:
        px, py = rect.left + int(rect.width * fx), rect.top + int(rect.height * fy)
        if py >= user32.GetSystemMetrics(1) or px >= user32.GetSystemMetrics(0):
            continue                      # this part of the window hangs off the screen: nothing can be read or covered there
        owner = root_at_point(px, py)
        if owner != mine and not _is_overlay(owner) and not (fy > 0.95 and _is_taskbar(owner)):
            out.append({"fx": fx, "fy": fy, "title": _safe_title(owner), "class": _class_name(owner)})
    return out


def is_covered(hwnd: int, rect: Rect) -> bool:
    """True when another top-level window owns any of nine sample pixels spread over `hwnd`."""
    return bool(cover_points(hwnd, rect))


def _safe_title(hwnd) -> str:
    try:
        return _title(hwnd)[:60] if hwnd else ""
    except Exception:
        return ""


def _class_name(hwnd) -> str:
    try:
        buf = ctypes.create_unicode_buffer(64)
        user32.GetClassNameW(hwnd, buf, 64)
        return buf.value
    except Exception:
        return ""


class _BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [("biSize", wintypes.DWORD), ("biWidth", wintypes.LONG), ("biHeight", wintypes.LONG), ("biPlanes", wintypes.WORD),
                ("biBitCount", wintypes.WORD), ("biCompression", wintypes.DWORD), ("biSizeImage", wintypes.DWORD),
                ("biXPelsPerMeter", wintypes.LONG), ("biYPelsPerMeter", wintypes.LONG), ("biClrUsed", wintypes.DWORD),
                ("biClrImportant", wintypes.DWORD)]


_pw: dict = {}
BLANK_STD = 4.0        # a PrintWindow image whose middle half varies less than this is a black / empty render, not the game


def _pw_libs():
    """Own DLL instances with pointer-sized handle types (the shared `user32` is called with plain ints elsewhere)."""
    if not _pw:
        u, g = ctypes.WinDLL("user32"), ctypes.WinDLL("gdi32")
        vp = ctypes.c_void_p
        u.GetWindowDC.restype, u.GetWindowDC.argtypes = vp, [vp]
        u.ReleaseDC.argtypes = [vp, vp]
        u.PrintWindow.restype, u.PrintWindow.argtypes = wintypes.BOOL, [vp, vp, wintypes.UINT]
        u.IsWindow.argtypes = [vp]
        g.CreateCompatibleDC.restype, g.CreateCompatibleDC.argtypes = vp, [vp]
        g.CreateCompatibleBitmap.restype, g.CreateCompatibleBitmap.argtypes = vp, [vp, ctypes.c_int, ctypes.c_int]
        g.SelectObject.restype, g.SelectObject.argtypes = vp, [vp, vp]
        g.GetDIBits.argtypes = [vp, vp, wintypes.UINT, wintypes.UINT, vp, vp, wintypes.UINT]
        g.DeleteObject.argtypes = [vp]
        g.DeleteDC.argtypes = [vp]
        _pw["u"], _pw["g"] = u, g
    return _pw["u"], _pw["g"]


def grab_window(hwnd: int, rect: Rect) -> Optional[np.ndarray]:
    """BGR image of the window's OWN content (PrintWindow with PW_RENDERFULLCONTENT), the same size and origin as a screen
    grab of `rect`. It does not depend on what is in front of the window, so it still reads the game while another window
    covers it. None when the call fails or the render is blank (some renderers give a black image)."""
    child = _emulator.get(hwnd)
    if child is not None:
        if rect.inner is None:
            return None
        pic = grab_window(child, Rect(*rect.inner))
        return None if pic is None else _framed(pic, rect)
    try:
        u, g = _pw_libs()
        w, h = rect.width, rect.height
        if w <= 0 or h <= 0 or not u.IsWindow(hwnd):
            return None
        wdc = u.GetWindowDC(hwnd)
        if not wdc:
            return None
        mdc = bmp = old = None
        try:
            mdc = g.CreateCompatibleDC(wdc)
            bmp = g.CreateCompatibleBitmap(wdc, w, h)
            if not mdc or not bmp:
                return None
            old = g.SelectObject(mdc, bmp)
            ok = u.PrintWindow(hwnd, mdc, 2)             # PW_RENDERFULLCONTENT
            g.SelectObject(mdc, old)
            old = None
            if not ok:
                return None
            bi = _BITMAPINFOHEADER()
            bi.biSize, bi.biWidth, bi.biHeight, bi.biPlanes, bi.biBitCount = ctypes.sizeof(bi), w, -h, 1, 32   # top-down
            buf = ctypes.create_string_buffer(w * h * 4)
            if g.GetDIBits(mdc, bmp, 0, h, buf, ctypes.byref(bi), 0) != h:
                return None
        finally:
            if old:
                g.SelectObject(mdc, old)
            if bmp:
                g.DeleteObject(bmp)
            if mdc:
                g.DeleteDC(mdc)
            u.ReleaseDC(hwnd, wdc)
        img = np.frombuffer(buf, dtype=np.uint8).reshape(h, w, 4)[..., :3].copy()
        if float(img[h // 4: 3 * h // 4: 4, w // 4: 3 * w // 4: 4].std()) < BLANK_STD:
            return None
        return img
    except Exception:
        return None


def grab_covered(hwnd: int, rect: Rect, sct, partial_max: int = 2, use_printwindow: bool = True):
    """A frame of the game while another window covers part of it: (image or None, info).
    1. the window's own render (grab_window), which ignores whatever is in front;
    2. failing that, a plain screen grab when at most `partial_max` of the nine sample points are covered (a toast, a tooltip,
       a window edge): most of the picture is still the game, and the readers that land on the covered part return nothing;
    3. otherwise None: the frame is 'occluded' as before.
    info = {"src": "printwindow" | "screen_partial" | None, "points": n covered, "by": [window titles / classes]}."""
    try:
        pts = cover_points(hwnd, rect)
    except Exception:
        return None, {"src": None, "points": None, "by": []}
    by = sorted({(p["title"] or p["class"] or "?") for p in pts})
    info = {"src": None, "points": len(pts), "by": by}
    if use_printwindow:
        img = grab_window(hwnd, rect)
        if img is not None:
            info["src"] = "printwindow"
            return img, info
    if 1 <= len(pts) <= partial_max:
        try:
            info["src"] = "screen_partial"
            return grab(rect, sct), info
        except Exception:
            info["src"] = None
    return None, info


# full-screen system overlays that own pixels without hiding the game from the user (Windows "Click to Do", input panel)
OVERLAY_TITLES = ("click to do", "windows input experience", "program manager", "task switching", "nvidia geforce overlay",
                  "bluestacks keymap overlay")


def _is_taskbar(hwnd) -> bool:
    """The Windows taskbar (also when it is auto-hidden: it still owns a strip at the screen edge but draws nothing over the game)."""
    try:
        buf = ctypes.create_unicode_buffer(64)
        user32.GetClassNameW(hwnd, buf, 64)
        return buf.value in ("Shell_TrayWnd", "Shell_SecondaryTrayWnd")
    except Exception:
        return False


def _is_overlay(hwnd) -> bool:
    try:
        return bool(hwnd) and _title(hwnd).strip().lower() in OVERLAY_TITLES
    except Exception:
        return False


def new_capturer():
    import mss
    return getattr(mss, "MSS", None) and mss.MSS() or mss.mss()


def grab(rect: Rect, sct) -> np.ndarray:
    """BGR image of a screen region using an mss instance."""
    if rect.inner is not None:
        return _framed(grab(Rect(*rect.inner), sct), rect)
    shot = sct.grab({"left": rect.left, "top": rect.top, "width": rect.width, "height": rect.height})
    # cvtColor drops the alpha byte into a new contiguous buffer in about 1 ms; slicing and .copy() took about 2.5 ms
    return cv2.cvtColor(np.asarray(shot), cv2.COLOR_BGRA2BGR)


STANDARD_ASPECT = 730 / 1200      # width / height of the window the reference layout (config ref_size) was measured on
_last_fix = {"t": 0.0}


def work_area() -> Optional[tuple]:
    """(left, top, right, bottom) of the desktop minus the taskbar, in the process's DPI units."""
    try:
        r = wintypes.RECT()
        if user32.SystemParametersInfoW(48, 0, ctypes.byref(r), 0):      # SPI_GETWORKAREA
            return r.left, r.top, r.right, r.bottom
    except Exception:
        pass
    return None


def ensure_aspect(hwnd: int, rect: Optional[Rect] = None, tol: float = 0.025) -> bool:
    """The game lays its UI out by window shape, so a window with another aspect makes every region (hand, elixir, towers)
    misaligned. Resize to the standard aspect, keeping the height. Returns True when it resized. Throttled to once per 3 s."""
    import time as _t
    if is_emulator(hwnd) or _t.time() - _last_fix["t"] < 3.0:      # an emulator sizes its own picture; never resize its window
        return False
    r = rect if rect is not None else get_rect(hwnd)
    if r is None or r.height < 300:
        return False
    wa = work_area()
    if wa and wa[3] >= user32.GetSystemMetrics(1):     # auto-hiding taskbar: it pops over the bottom ~60 px, keep clear of it
        wa = (wa[0], wa[1], wa[2], wa[3] - 60)
    too_low = bool(wa) and r.bottom > wa[3]          # the taskbar covers the bottom edge (and the elixir bar): that reads as 'occluded'
    if abs(r.width / r.height - STANDARD_ASPECT) / STANDARD_ASPECT <= tol and not too_low:
        return False
    _last_fix["t"] = _t.time()
    try:
        h = r.height
        top = r.top
        if wa:
            top = max(wa[1], min(top, wa[3] - 200))
            h = min(h, wa[3] - top - 2)
        w = int(round(h * STANDARD_ASPECT))
        screen_w = user32.GetSystemMetrics(0)
        left = min(r.left, max(0, screen_w - w))
        return bool(user32.SetWindowPos(hwnd, 0, left, top, w, h, 0x0014))   # NOZORDER | NOACTIVATE
    except Exception:
        return False
