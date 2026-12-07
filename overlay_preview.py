"""Offline preview of the overlay: draws overlay.build_items() onto a saved screenshot (never captures the screen, never opens
a window) and times the item builder and Overlay.draw (on a counting stub canvas).

    python overlay_preview.py                       # notes/overlay_preview.png (new) and notes/overlay_preview_old.png (classic)
    python overlay_preview.py --bench

Needs numpy + OpenCV (already used by the recorder); text is rasterised with GDI (Segoe UI) like Tk does. The pictures are an
approximation of Tk: rounded corners are true arcs here, shapes are anti-aliased, and dashes are plain on/off pixels.
"""
from __future__ import annotations

import argparse
import copy
import json
import math
import sys
import time
import types
from pathlib import Path

import cv2
import numpy as np

import overlay as ov

ROOT = Path(__file__).resolve().parent
FRAME = ROOT / "state" / "last_frame.jpg"
BLANK = (84, 46, 312, 146)             # the game's profile corner (player name / clan): painted out of every preview
NATIVE_LAYOUT = {"frame": [730, 1200], "viewport": [84.0, 46.0, 730.0, 1195.0], "native": True}


def _rgb(c: str) -> tuple:
    return int(c[5:7], 16), int(c[3:5], 16), int(c[1:3], 16)          # BGR for OpenCV


# ---- text through GDI --------------------------------------------------------------------------------------------------
class Gdi:
    def __init__(self) -> None:
        import ctypes
        from ctypes import wintypes as wt
        self.ct = ctypes
        g = self.g = ctypes.WinDLL("gdi32", use_last_error=True)
        vp = ctypes.c_void_p
        g.CreateCompatibleDC.restype = vp
        g.CreateFontW.restype = vp
        g.CreateDIBSection.restype = vp
        g.SelectObject.restype = vp
        g.SelectObject.argtypes = [vp, vp]
        g.DeleteObject.argtypes = [vp]
        g.GetTextExtentPoint32W.argtypes = [vp, wt.LPCWSTR, ctypes.c_int, ctypes.POINTER(wt.SIZE)]
        g.TextOutW.argtypes = [vp, ctypes.c_int, ctypes.c_int, wt.LPCWSTR, ctypes.c_int]
        g.SetTextColor.argtypes = [vp, wt.DWORD]
        g.SetBkColor.argtypes = [vp, wt.DWORD]
        g.SetBkMode.argtypes = [vp, ctypes.c_int]
        g.CreateDIBSection.argtypes = [vp, vp, wt.UINT, ctypes.POINTER(vp), vp, wt.DWORD]
        g.CreateCompatibleDC.argtypes = [vp]
        self.dc = g.CreateCompatibleDC(None)
        self.fonts: dict = {}
        self.wt = wt

    def font(self, px: int, face: str, weight: int):
        k = (px, face, weight)
        if k not in self.fonts:
            self.fonts[k] = self.g.CreateFontW(-px, 0, 0, 0, weight, 0, 0, 0, 1, 0, 0, 4, 0, face)      # ANTIALIASED_QUALITY
        return self.fonts[k]

    def mask(self, s: str, px: int, semi: bool) -> np.ndarray:
        face, weight = ("Segoe UI Semibold", 400) if semi else ("Segoe UI", 700)
        ct, wt, g = self.ct, self.wt, self.g
        old = g.SelectObject(self.dc, self.font(px, face, weight))
        sz = wt.SIZE()
        g.GetTextExtentPoint32W(self.dc, s, len(s), ct.byref(sz))
        W, H = max(1, sz.cx + 2), max(1, sz.cy + 2)

        class BMI(ct.Structure):
            _fields_ = [("size", wt.DWORD), ("w", wt.LONG), ("h", wt.LONG), ("planes", wt.WORD), ("bpp", wt.WORD),
                        ("comp", wt.DWORD), ("img", wt.DWORD), ("xp", wt.LONG), ("yp", wt.LONG), ("used", wt.DWORD), ("imp", wt.DWORD)]
        bmi = BMI(ct.sizeof(BMI), W, -H, 1, 32, 0, 0, 0, 0, 0, 0)
        bits = ct.c_void_p()
        bmp = g.CreateDIBSection(self.dc, ct.byref(bmi), 0, ct.byref(bits), None, 0)
        prev = g.SelectObject(self.dc, bmp)
        g.SetBkMode(self.dc, 2)
        g.SetBkColor(self.dc, 0)
        g.SetTextColor(self.dc, 0xFFFFFF)
        g.TextOutW(self.dc, 1, 1, s, len(s))
        arr = np.frombuffer(ct.string_at(bits, W * H * 4), np.uint8).reshape(H, W, 4)[:, :, 1].copy()
        g.SelectObject(self.dc, prev)
        g.DeleteObject(bmp)
        g.SelectObject(self.dc, old)
        return arr


_gdi = None


def text_mask(s: str, px: int, semi: bool) -> np.ndarray:
    global _gdi
    if _gdi is None:
        _gdi = Gdi()
    return _gdi.mask(s, px, semi)


def put_text(img, x, y, s, col, anchor, px, semi, shadow):
    m = text_mask(s, px, semi)
    H, W = m.shape
    ax = {"center": x - W / 2, "n": x - W / 2, "e": x - W}.get(anchor, x)
    ay = {"center": y - H / 2, "w": y - H / 2, "e": y - H / 2}.get(anchor, y)
    for dx, c in (((1, "#000000"), (0, col)) if shadow else ((0, col),)):
        x0, y0 = int(round(ax)) + dx, int(round(ay)) + dx
        xa, ya, xb, yb = max(0, x0), max(0, y0), min(img.shape[1], x0 + W), min(img.shape[0], y0 + H)
        if xb <= xa or yb <= ya:
            continue
        a = m[ya - y0:yb - y0, xa - x0:xb - x0, None].astype(np.float32) / 255.0
        roi = img[ya:yb, xa:xb].astype(np.float32)
        img[ya:yb, xa:xb] = (roi * (1 - a) + np.array(_rgb(c), np.float32) * a).astype(np.uint8)


# ---- shapes ------------------------------------------------------------------------------------------------------------
def rounded(img, x0, y0, x1, y1, r, fill, outline):
    x0, y0, x1, y1 = int(x0), int(y0), int(x1), int(y1)
    r = int(min(r, (x1 - x0) // 2, (y1 - y0) // 2))
    pts = []
    for cx, cy, a0 in ((x1 - r, y0 + r, -90), (x1 - r, y1 - r, 0), (x0 + r, y1 - r, 90), (x0 + r, y0 + r, 180)):
        if r:
            for a in range(a0, a0 + 91, 10):
                pts.append((cx + r * math.cos(math.radians(a)), cy + r * math.sin(math.radians(a))))
        else:
            pts.append((cx, cy))
    poly = np.array(pts, np.float32)
    poly = np.round(poly * 16).astype(np.int32)
    if r == 0:
        poly = np.array([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], np.int32) * 16
    cv2.fillPoly(img, [poly], _rgb(fill), cv2.LINE_AA, shift=4)
    if outline:
        cv2.polylines(img, [poly], True, _rgb(outline), 1, cv2.LINE_AA, shift=4)


def dashed_line(img, p0, p1, col, wd, dash) -> None:
    """Tk's dash=(on, off) pattern, in units of line widths in Tk; here simply on/off pixels. Round caps like the overlay."""
    if not dash:
        cv2.line(img, p0, p1, col, wd, cv2.LINE_AA)
        return
    on, off = dash[0], dash[1]
    L = math.hypot(p1[0] - p0[0], p1[1] - p0[1])
    if L < 1:
        return
    ux, uy = (p1[0] - p0[0]) / L, (p1[1] - p0[1]) / L
    d = 0.0
    while d < L:
        e = min(L, d + on)
        a = (int(round(p0[0] + ux * d)), int(round(p0[1] + uy * d)))
        b = (int(round(p0[0] + ux * e)), int(round(p0[1] + uy * e)))
        cv2.line(img, a, b, col, wd, cv2.LINE_AA)
        d += on + off


def draw_items(img: np.ndarray, items: list) -> None:
    for it in items:
        k = it[0]
        if k == "rect":
            _, x0, y0, x1, y1, col, wd, dashed = it
            cv2.rectangle(img, (x0, y0), (x1, y1), _rgb(col), wd, cv2.LINE_AA if not dashed else cv2.LINE_8)
        elif k == "line":
            _, x0, y0, x1, y1, col, wd = it
            cv2.arrowedLine(img, (x0, y0), (x1, y1), _rgb(col), wd, cv2.LINE_AA, tipLength=0.08)
        elif k == "rrect":
            rounded(img, *it[1:5], it[7], it[5], it[6])
        elif k == "oval":
            _, x0, y0, x1, y1, col, wd, fill = it
            c, ax = ((x0 + x1) // 2, (y0 + y1) // 2), ((x1 - x0) // 2, (y1 - y0) // 2)
            if fill:
                cv2.ellipse(img, c, ax, 0, 0, 360, _rgb(fill), -1, cv2.LINE_AA)
            cv2.ellipse(img, c, ax, 0, 0, 360, _rgb(col), wd, cv2.LINE_AA)
        elif k == "poly":
            _, pts, fill, outline = it
            poly = np.array(pts, np.int32).reshape(-1, 2)
            cv2.fillPoly(img, [poly], _rgb(fill), cv2.LINE_AA)
            if outline:
                cv2.polylines(img, [poly], True, _rgb(outline), 1, cv2.LINE_AA)
        elif k == "dline":
            _, x0, y0, x1, y1, col, wd, dash = it
            dashed_line(img, (x0, y0), (x1, y1), _rgb(col), wd, dash)
        elif k == "gtext":
            _, x, y, s, col, anchor, px = it
            put_text(img, x, y, s, col, anchor, px, True, False)
        else:
            _, x, y, s, col, anchor, px = it
            put_text(img, x, y, s, col, anchor, px, False, True)


# ---- the scene ---------------------------------------------------------------------------------------------------------
def scene(now: float = 1000.0) -> tuple:
    """(state, plan, batch): the saved latest.json / plan.json / last exec_log batch, made fresh, with a synthetic board (units)
    because the saved frame is a menu-error screen with no troops. hp_conf is set on the units to show the grey bar."""
    st = json.loads((ROOT / "state" / "latest.json").read_text(encoding="utf-8"))
    st.update(wall=now, capture_wall=now, status="ok", in_match=True, layout=NATIVE_LAYOUT, game_t=44.0, elixir=5.4,
              perception={"poor": []})
    st["opponent"] = dict(st.get("opponent") or {}, elixir_est=6.8)
    def eu(x, y, name, hp, conf=0.9):
        return {"team": "enemy", "x": x, "y": y, "hp": hp, "hp_conf": conf, "type": name, "stale": False}

    def fu(x, y, name, hp, conf=0.9):
        return {"team": "friendly", "x": x, "y": y, "hp": hp, "hp_conf": conf, "type": name, "stale": False}

    st["enemy_units"] = [eu(262, 255, "Giant", 0.63), eu(300, 238, "Musketeer", 0.9), eu(215, 285, "Barbarians", 1.0),
                         eu(238, 292, "Barbarians", 0.45), eu(261, 300, "Barbarians", 0.15, 0.3),
                         {"team": "enemy", "x": 380, "y": 330, "hp": 1.0, "type": None, "stale": False}]
    st["friendly_units"] = [fu(280, 440, "Knight", 0.85), fu(312, 452, "Archers", 0.3),
                            {"team": "friendly", "x": 180, "y": 470, "hp": 0.5, "type": None, "stale": False}]
    plan = json.loads((ROOT / "state" / "plan.json").read_text(encoding="utf-8"))
    plan["wall"] = now - 0.8
    plan["plays"] = [{"card": "Knight", "slot": 1, "to_ref": [215, 400], "cost": 3}]       # synthetic: the saved plan is a stale one
    plan["why"] = "round 7 floor: 5 enemy unit(s) in the left lane; synthetic"
    batch = {"wall": now - 0.8, "card": "Knight", "brain": {"rank": 7, "n_options": 34, "top": [{"card": "Battle Ram", "spot": "x"}]}}
    return st, plan, batch


def base_image() -> np.ndarray:
    img = cv2.imread(str(FRAME))
    if img is None:
        raise SystemExit(f"cannot read {FRAME}")
    x0, y0, x1, y1 = BLANK
    img[y0:y1, x0:x1] = (24, 24, 24)                                    # no player name / clan in the previews
    return img


def render(style: str, compact: bool = True) -> np.ndarray:
    img = base_image()
    now = 1000.0
    st, plan, batch = scene(now)
    h, w = img.shape[:2]
    items = ov.build_items(st, w, h, now, now, plan=plan, batch=batch, style=style, compact=compact)
    draw_items(img, items)
    return img


# ---- timing ------------------------------------------------------------------------------------------------------------
class _Canvas:
    def __init__(self) -> None:
        self.n = self.calls = 0

    def _new(self, *a, **k):
        self.n += 1
        self.calls += 1
        return self.n

    create_polygon = create_oval = create_text = create_rectangle = create_line = _new

    def coords(self, *a):
        self.calls += 1

    def itemconfigure(self, *a, **k):
        self.calls += 1

    def delete(self, *a):
        self.calls += 1


def bench(n: int = 3000) -> dict:
    """Mean ms of build_items, and of Overlay.draw for a moving frame (state changes each call) on a counting canvas."""
    out = {}
    now = 1000.0
    st, plan, batch = scene(now)
    for style in ("classic", "glass"):
        t0 = time.perf_counter()
        for _ in range(n):
            items = ov.build_items(st, 730, 1200, now, now, plan=plan, batch=batch, style=style)
        build_ms = (time.perf_counter() - t0) * 1000 / n
        me = types.SimpleNamespace(canvas=_Canvas(), pool=[], redraws=0, font=lambda px, semi=False: ("f", px, semi))
        ov.Overlay.draw(me, items)
        first_calls = me.canvas.calls
        frames = []
        for i in range(60):
            s2 = copy.deepcopy(st)
            for u in s2["enemy_units"] + s2["friendly_units"]:
                u["x"] += i * 2
                u["y"] += i
            s2["elixir"] = round(3 + (i % 7) * 0.6, 1)
            frames.append(ov.build_items(s2, 730, 1200, now, now, plan=plan, batch=batch, style=style))
        c0 = me.canvas.calls
        t0 = time.perf_counter()
        reps = 20
        for _ in range(reps):
            for f in frames:
                ov.Overlay.draw(me, f)
        draw_ms = (time.perf_counter() - t0) * 1000 / (reps * len(frames))
        out[style] = {"items": len(items), "build_ms": round(build_ms, 3), "draw_ms_stub": round(draw_ms, 3),
                      "tk_calls_first_frame": first_calls, "tk_calls_per_moving_frame": round((me.canvas.calls - c0) / (reps * len(frames)), 1)}
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--bench", action="store_true", help="only print the timings")
    ap.add_argument("--out", default=str(ROOT / "notes"), help="folder for the preview pngs")
    ap.add_argument("--full", action="store_true", help="also write overlay_preview_full.png (the --full look)")
    a = ap.parse_args(argv)
    print(json.dumps(bench(), indent=1))
    if a.bench:
        return 0
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(out / "overlay_preview.png"), render("glass"))
    cv2.imwrite(str(out / "overlay_preview_old.png"), render("classic"))
    if a.full:
        cv2.imwrite(str(out / "overlay_preview_full.png"), render("glass", compact=False))
    print("wrote", out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
