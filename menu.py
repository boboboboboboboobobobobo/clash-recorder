"""Menu runner for the Clash Royale window (Google Play Games on PC): screenshot, tap, collection cells, tabs.

    python menu.py shot [--out state/menu.png]
    python menu.py tap X Y                  # X, Y in reference-window pixels (524x868), one left click
    python menu.py cell ROW COL             # a card in the Cards > Collection grid (rows 0-2, cols 0-3)
    python menu.py tab shop|cards|battle|clan|events
    python menu.py popup ROW COL            # tap the Upgrade button of the popup opened from that cell
    python menu.py scroll NOTCHES           # mouse wheel over the window: positive = up, negative = down

Every command brings the game window to the front first, clicks only inside its rectangle, and saves a
screenshot of the window afterwards to state/menu_after.png so the result can be checked by eye. It
never types, never drags, and has no purchase command: it does not know the shop's buttons and you must
not point `tap` at a price button. F9 aborts a run.
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

REF_W, REF_H = 524, 868
# Bottom navigation, centre x in reference px at y 825 (the selected tab is wider, so these are middles of the hit areas)
TABS = {"shop": 105, "cards": 205, "battle": 325, "clan": 403, "events": 482}
TAB_Y = 825
# Collection grid, measured on the 524-px-wide window: 4 columns, rows spaced about 196 px apart
CELL_X = [120, 233, 345, 458]
CELL_Y = [267, 463, 658]
POPUP_UPGRADE_DY = 100        # the card popup puts the Upgrade button about 100 px below the card centre


def ref_to_screen(rect: tuple, x: float, y: float) -> tuple:
    left, top, right, bottom = rect
    return (round(left + x * (right - left) / REF_W), round(top + y * (bottom - top) / REF_H))


def cell_ref(row: int, col: int) -> tuple:
    if not (0 <= row < len(CELL_Y) and 0 <= col < len(CELL_X)):
        raise ValueError("row must be 0-2 and col 0-3")
    return CELL_X[col], CELL_Y[row]


def popup_upgrade_ref(row: int, col: int) -> tuple:
    x, y = cell_ref(row, col)
    return x, y + POPUP_UPGRADE_DY


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("shot"); s.add_argument("--out", type=Path, default=ROOT / "state" / "menu.png")
    t = sub.add_parser("tap"); t.add_argument("x", type=float); t.add_argument("y", type=float)
    c = sub.add_parser("cell"); c.add_argument("row", type=int); c.add_argument("col", type=int)
    b = sub.add_parser("tab"); b.add_argument("name", choices=sorted(TABS))
    u = sub.add_parser("popup"); u.add_argument("row", type=int); u.add_argument("col", type=int)
    w = sub.add_parser("scroll"); w.add_argument("notches", type=int)
    a = ap.parse_args()

    import cv2
    import json
    from clash_recorder import window as win
    from clash_recorder.inputs import VK_F9, WinInput, inside
    win.enable_dpi_awareness()
    cfg = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
    hwnd = win.find_window(cfg["window_title_contains"], cfg["window_title_excludes"])
    if hwnd is None:
        print("game window not found", file=sys.stderr)
        return 2
    be = WinInput()
    if be.key_down(VK_F9):
        print("F9 held: aborting")
        return 3
    root = win.user32.GetAncestor(hwnd, win.GA_ROOT)
    if be.foreground_root() != root:
        be.bring_to_front(root)
        time.sleep(0.4)
    r = win.get_rect(hwnd)
    rect = (r.left, r.top, r.right, r.bottom)

    def shot(path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        with win.new_capturer() as sct:
            cv2.imwrite(str(path), win.grab(r, sct))

    if a.cmd == "shot":
        shot(a.out)
        print(f"window {r.width}x{r.height} at ({r.left},{r.top}); saved {a.out}")
        return 0

    if a.cmd == "scroll":
        be.scroll(ref_to_screen(rect, REF_W / 2, REF_H / 2), a.notches)
        time.sleep(0.7)
        out = ROOT / "state" / "menu_after.png"
        shot(out)
        print(f"scrolled {a.notches}; saved {out}")
        return 0

    if a.cmd in ("cell", "popup"):
        # grid rows depend on the scroll position: go to the bottom, where CELL_Y was measured
        be.scroll(ref_to_screen(rect, REF_W / 2, REF_H / 2), -15)
        time.sleep(0.6)
    if a.cmd == "tap":
        ref = (a.x, a.y)
    elif a.cmd == "cell":
        ref = cell_ref(a.row, a.col)
    elif a.cmd == "tab":
        ref = (TABS[a.name], TAB_Y)
    else:
        ref = popup_upgrade_ref(a.row, a.col)
    pt = ref_to_screen(rect, *ref)
    if not inside(rect, pt):
        print(f"refused: {pt} is outside the game window {rect}", file=sys.stderr)
        return 4
    be.click(pt)
    time.sleep(0.9)
    out = ROOT / "state" / "menu_after.png"
    shot(out)
    print(f"clicked ref {ref} -> screen {pt}; saved {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
