"""Deck operations on the Cards tab: shared game lock, screen reading, swap planning, upgrade-button reading.

Used by tools/apply_deck.py (set the battle deck) and tools/auto_upgrade.py (spend GOLD on upgrades).  Everything
that decides is a pure function of a screenshot (BGR, any size with the 524x868 aspect) so it can be tested on saved
frames; the live part is the small `Game` backend protocol (grab / tap / scroll / killed) with `LiveGame` for the real
window and a fake in tests/test_deckops.py.

Shared game lock: state/game_lock, taken with os.open(O_CREAT|O_EXCL), JSON {"owner", "pid", "since"}, stale after
600 s of mtime (same file format as clash_recorder/draftflow.py, which uses the same path), removed at exit.
`touch_lock` refreshes the mtime during long sessions.

What is measured where (reference px of the 524x868 window; provenance = the saved frames in data/screens_deck/,
which are copies of the user's own 2026-11-25 screenshots data/screens/menu_decks.png and menu_collection.png):
  Decks page   8 deck cards in 2 rows of 4; purple elixir-badge origins x 69, 181, 293, 405 and y 240, 423 (badge
               component boxes found by HSV on menu_decks.png); card centre = badge origin + (54, 65).
  Collection   badge origins x 66.., y 204, 399, 595 (menu_collection.png); same +(54, 65) centre rule.
  Card popup   an orange "Use" button (about 108x45 at x 181, y 600) with the Upgrade button 59 px above it
               (about 108x49 at y 541).  A gold upgrade shows "Upgrade", the number and a yellow COIN icon (about
               19x22, at the right of the button; measured HSV hue 15-30, S >= 140).  A gem price would show a gem
               (green) instead of the coin: nothing here taps a button without a coin.
LIVE-MEASURED 2026-11-26 (frames data/screens_deck/live*_*.png): the window layout changes with the window size (a sidebar layout,
a full-width layout and a letterboxed layout were all seen in one hour), so nothing here uses fixed coordinates or fixed-scale
templates for decisions: pages are told apart by structure (the 8-badge deck grid + the elixir-average drop = Decks page; the
orange Use button = card popup; a lone green coin button = upgrade confirmation), grids from the purple badges, buttons by colour.
Swap flow: Cards > Collection > tile > popup > Use > Decks page "Select card to be replaced" (blue OK at the bottom) > tap the
deck slot (immediate swap) > OK.  Upgrade flow: see upgrade_card().
NOT verified live: a "not enough gold" or "not enough cards" dialog, another card's level-up page, a deck slot that holds an
unknown card, the Collection "Not found" section beyond the first screen.
"""
from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

import cv2
import numpy as np

from . import collection as col
from . import screens

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / "state"
SCREENS_DIR = ROOT / "data" / "screens_deck"
LOCK_PATH = STATE / "game_lock"
LOCK_STALE_S = 600.0
REF_W, REF_H = 524, 868
# Bottom-bar tap candidates (reference px, y 825).  The selected tab is the wide one, so the x of each icon depends on
# which tab is selected: on the home screen the Cards icon is at about x 130; on a Cards page the Battle swords are at 295.
CARDS_TAP_CANDIDATES = (130, 150, 205)
BATTLE_TAP_CANDIDATES = (295, 325, 262)
TAB_Y = 825
DECKS_TAB, COLLECTION_TAB = (150, 133), (370, 133)       # top tabs of the Cards page (visible when scrolled to the top)
BASE_PITCH = 112.0                   # badge column pitch of the old sidebar layout (scale 1.0)
CARD_CENTRE = (54, 65)               # card centre relative to the badge origin at scale 1.0
USE_W, USE_H = (85, 135), (38, 62)   # orange Use button size range
GRID_TOP, GRID_BOTTOM = 190, 745     # a card whose centre is outside this band is not tapped (tab strip / bottom bar)
MIN_DECK_SCORE = 0.8                 # art-match score to trust a deck-slot identification
HDR_MIN = 0.75
COLLECTION_ROW_PITCH, DECK_ROW_PITCH = 195.5, 183.0   # row pitch at scale 1.0 (old sidebar layout)
SCROLL_TOP = 45                      # wheel notches up that reach the top of the Cards page (one notch moves it about 32 px, measured live)
SCROLL_PX, DRAG_MAX_PX, DRAG_LOW_Y = 32, 300, 640   # drag scrolling: px per notch, longest single drag, where a downward scroll starts
SCROLL_STEP = 10                     # notches per search step: about 320 px, less than the 560 px of visible grid


# ------------------------------------------------------------------------------------------------- lock


class LockBusy(RuntimeError):
    pass


def acquire_lock(owner: str, path: Path = LOCK_PATH, stale_s: float = LOCK_STALE_S, now: Optional[float] = None) -> Path:
    """Take the shared game lock (O_EXCL).  A lock whose mtime is older than `stale_s` is removed and retaken."""
    path.parent.mkdir(parents=True, exist_ok=True)
    now = time.time() if now is None else now
    for _ in range(3):
        try:
            fd = os.open(str(path), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            try:
                age = now - path.stat().st_mtime
                who = path.read_text(encoding="utf-8", errors="replace")[:200]
            except OSError:
                continue                       # vanished between the two calls: retry
            if age <= stale_s:
                raise LockBusy(f"game lock held ({who.strip()}), age {age:.0f}s")
            try:
                path.unlink()
            except OSError:
                pass
            continue
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(json.dumps({"owner": owner, "pid": os.getpid(), "since": now}))
        return path
    raise LockBusy("could not take the game lock")


def touch_lock(path: Path = LOCK_PATH) -> None:
    try:
        os.utime(str(path), None)
    except OSError:
        pass


def release_lock(path: Path = LOCK_PATH) -> None:
    """Remove the lock, but only when this process owns it."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if data.get("pid") not in (None, os.getpid()):
            return
    except (OSError, ValueError):
        pass
    try:
        path.unlink()
    except OSError:
        pass


class GameLock:
    def __init__(self, owner: str, path: Path = LOCK_PATH, stale_s: float = LOCK_STALE_S):
        self.owner, self.path, self.stale_s = owner, path, stale_s

    def __enter__(self) -> "GameLock":
        acquire_lock(self.owner, self.path, self.stale_s)
        return self

    def __exit__(self, *exc: Any) -> None:
        release_lock(self.path)


def recorder_alive() -> bool:
    """Is a recorder process (python -m clash_recorder run) running? Unknown counts as yes."""
    try:
        import psutil
        unreadable = False
        for p in psutil.process_iter(["name", "cmdline"]):
            if not (p.info["name"] or "").lower().startswith("python"):
                continue
            cmd = p.info["cmdline"]
            if not cmd:
                unreadable = True
            elif "clash_recorder" in cmd and "run" in cmd:
                return True
        return unreadable
    except Exception:       # noqa: BLE001
        return True


def match_gate(latest_path: Path = STATE / "latest.json", now: Optional[float] = None, max_age_s: float = 30.0) -> tuple:
    """(ok, reason) from the recorder's state/latest.json: not ok while a match is on.

    A missing or stale file (recorder not running) is not a refusal by itself: the screen check at start still has to
    see the home screen or a menu page."""
    now = time.time() if now is None else now
    try:
        st = json.loads(Path(latest_path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return True, "no recorder state (screen check decides)"
    wall = st.get("wall")
    age = now - wall if isinstance(wall, (int, float)) else None
    # an in_match up to 10 min old still blocks (the recorder pauses while the window is covered); older is a stopped recorder's
    # leftover (2026-12-07: a 72-min-old in_match blocked every deck run) and the screen check decides
    if st.get("in_match") and (age is None or age <= 600.0):
        if age is not None and age > max_age_s and not recorder_alive():
            return True, "recorder is stopped, its last state is %.0fs old (screen check decides)" % age
        return False, "state/latest.json says in_match (status %s)" % st.get("status")
    if age is not None and age > max_age_s:
        return True, "recorder state is %.0fs old (screen check decides)" % age
    return True, "recorder: not in a match (status %s)" % st.get("status")


# ------------------------------------------------------------------------------------------- images


def to_ref(img: np.ndarray) -> np.ndarray:
    return screens._ref(img)


_T: dict = {}


def _templates(prefix: str) -> list:
    if prefix not in _T:
        _T[prefix] = [cv2.imread(str(f), cv2.IMREAD_GRAYSCALE) for f in sorted(SCREENS_DIR.glob(prefix + "*.png"))]
    return _T[prefix]


def _best_match(gray: np.ndarray, prefix: str, y0: int = 90, y1: int = 800) -> float:
    """Best normalized correlation of any template named prefix*.png anywhere in the band y0..y1 of the reference image."""
    roi = gray[y0:y1]
    best = 0.0
    for t in _templates(prefix):
        if t is not None and roi.shape[0] >= t.shape[0] and roi.shape[1] >= t.shape[1]:
            best = max(best, float(cv2.matchTemplate(roi, t, cv2.TM_CCOEFF_NORMED).max()))
    return best


def locate(img: np.ndarray, prefix: str, min_score: float = HDR_MIN) -> Optional[tuple]:
    """Centre (reference px) of the best match of any template prefix*.png in the image, or None below `min_score`.

    The window layout changes with its size (stretch and letterboxing), so each template is tried at several x/y scales."""
    gray = cv2.cvtColor(to_ref(img), cv2.COLOR_BGR2GRAY)[90:800]
    best = None
    for t0 in _templates(prefix):
        if t0 is None:
            continue
        for fx in (1.0, 0.92, 1.08, 0.85, 1.15, 1.25):
            for fy in (1.0, 0.92, 1.08):
                t = t0 if (fx, fy) == (1.0, 1.0) else cv2.resize(t0, None, fx=fx, fy=fy, interpolation=cv2.INTER_AREA)
                if gray.shape[0] < t.shape[0] or gray.shape[1] < t.shape[1]:
                    continue
                r = cv2.matchTemplate(gray, t, cv2.TM_CCOEFF_NORMED)
                _, mx, _, loc = cv2.minMaxLoc(r)
                if mx >= min_score and (best is None or mx > best[0]):
                    best = (mx, (loc[0] + t.shape[1] / 2.0, 90 + loc[1] + t.shape[0] / 2.0))
    return best[1] if best else None


@dataclass
class Page:
    name: str            # home | deck_page | deck_replace | collection_page | card_popup | busy | other
    why: str
    details: dict = field(default_factory=dict)


def find_use_button(img: np.ndarray) -> Optional[tuple]:
    """(x, y, w, h) of the orange "Use" button of a card popup, or None."""
    bgr = to_ref(img)
    hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)
    m = screens._mask(hsv, (10, 170, 190), (28, 255, 255))
    m[:300] = False
    m[790:] = False
    best = None
    for x, y, w, h, area in screens._blobs(m, 2000):
        if USE_W[0] <= w <= USE_W[1] and USE_H[0] <= h <= USE_H[1] and area / float(w * h) >= 0.6:
            if best is None or area > best[4]:
                best = (x, y, w, h, area)
    return best[:4] if best else None


def find_ok_button(img: np.ndarray) -> Optional[tuple]:
    """(x, y, w, h) of the big blue OK button in the bottom band (the Decks page in "select card to be replaced" mode)."""
    bgr = to_ref(img)
    hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)
    blues = screens._button_blobs(hsv, bgr, *screens.BLUE_BTN)
    blues = [b for b in blues if b[1] + b[3] / 2 >= 770]
    return blues[0][:4] if blues else None


def _detail_upgrade(bgr: np.ndarray, use: tuple) -> Optional[tuple]:
    """The green coin Upgrade button on the card detail page: left of the Use button, on the same row (None on a popup)."""
    for box in find_green_buttons(bgr, max(0, use[1] - 25), min(868, use[1] + use[3] + 25)):
        x, y, w, h = box
        if x + w <= use[0] + 6 and use[0] - (x + w) <= 45 and abs((y + h / 2.0) - (use[1] + use[3] / 2.0)) <= 20:
            return box
    return None


def is_levelup(bgr: np.ndarray) -> bool:
    """The full-screen level-up page: the card title in big white letters near the top, no purple badges, no buttons."""
    hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)
    reg = hsv[130:215, 100:430]
    white = float(((reg[..., 2] > 215) & (reg[..., 1] < 50)).mean())
    return white >= 0.10


def classify_page(img: np.ndarray, cfg: dict) -> Page:
    """Which page of the game the screenshot shows (menu pages only; battle and result screens are "busy")."""
    res = screens.classify(img, cfg)
    if res.name == "home":
        return Page("home", res.why, {"tap": res.tap})
    busy = {"screen": res.name, "tap": res.tap, "ok_tap": res.details.get("ok_tap")}
    bgr = to_ref(img)
    if res.name == "banner_overlay":
        # 2026-12-07: the Collection page's new pink "Boosted" heading reads as the VS / result banner; a Card Collection header or a
        # grid of card badges means a Cards page, not a match screen
        g0 = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
        if _best_match(g0, "hdr_card_collection") >= HDR_MIN:          # header only: card badges alone also show on end screens
            res = screens.ScreenResult("menu_other", res.confidence, None, "pink Boosted heading on a Cards page", False, res.details)
    if res.name in ("in_battle", "reward_screen", "chest_reveal", "matchmaking", "banner_overlay", "battle_transition"):
        return Page("busy", f"{res.name}: {res.why}", busy)
    use = find_use_button(bgr)
    if use is not None:
        det = _detail_upgrade(bgr, use)
        if det is not None:
            return Page("card_detail", "card detail page: green coin Upgrade button left of Use", {"use": use, "upgrade": det})
        return Page("card_popup", "orange Use button %dx%d at (%d,%d)" % (use[2], use[3], use[0], use[1]), {"use": use})
    nb = len(find_badges(bgr))
    golds = find_gold_buttons(bgr, 150, 790)
    if nb <= 1 and len(golds) == 1 and res.name != "in_battle":
        return Page("upgrade_confirm", "one green coin-priced button (Confirm) and no card grid", {"confirm": golds[0][0], "price": golds[0][1],
                                                                                                    "digits": golds[0][2]})
    if nb == 0 and not golds and is_levelup(bgr):
        return Page("levelup", "level-up page after an upgrade (dark teal background, no buttons)")
    gray0 = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    if is_deck_grid(bgr) or _best_match(gray0, "hdr_battle_deck", 90, 260) >= HDR_MIN:      # the header alone is enough (evolution glow)
        ok = find_ok_button(bgr)
        if ok is not None:
            return Page("deck_replace", "8-card deck grid with the elixir average and the blue OK button (select a card to replace)", {"ok": ok})
        return Page("deck_page", "8-card deck grid with the elixir average")
    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    coll = _best_match(gray, "hdr_card_collection")
    if coll >= HDR_MIN:
        return Page("collection_page", "Card Collection header (match %.2f)" % coll, {"score": coll})
    if res.name in ("result_play_again", "result_ok"):
        return Page("busy", f"{res.name}: {res.why}", busy)
    if len(find_badges(bgr)) >= 1 and res.name == "menu_other":
        return Page("collection_page", "card grid without the header (scrolled)")
    return Page("other", f"no known page ({res.name}: {res.why})")


# --------------------------------------------------------------------------------------- reading cards


def _art() -> "col.ArtLibrary":
    if "lib" not in col._ART:
        col._ART["lib"] = col.ArtLibrary()
    return col._ART["lib"]


def find_badges(bgr: np.ndarray) -> list:
    """Purple elixir badges of the card tiles: [(x, y)] top-left corners, reference px, top-to-bottom then left-to-right.

    A badge whose purple touches the card art (Archers' pink hair) comes out as one bigger blob; it is accepted when its
    top-left corner lines up with a column of the clean badges (within 8 px) and the 28x28 corner is mostly purple."""
    m = cv2.inRange(cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV), (135, 120, 120), (165, 255, 255))
    n, _, st, _ = cv2.connectedComponentsWithStats(m)
    clean, loose = [], []
    for i in range(1, n):
        x, y, w, h, a = (int(v) for v in st[i])
        if not 100 < y < 790:
            continue
        if 300 <= a <= 800 and 20 <= w <= 34 and 22 <= h <= 34:
            clean.append((x, y))
        elif 800 < a <= 3500 and w <= 120 and h <= 75 and w >= 28 and h >= 28:
            loose.append((x, y))
    if clean:
        cx = _cluster([x for x, _ in clean], 14)
        for x, y in loose:
            corner = m[y:y + 28, x:x + 28]
            if any(abs(x - c) <= 8 for c in cx) and corner.size and float((corner > 0).mean()) >= 0.5:
                clean.append((x, y))
    return sorted(clean, key=lambda p: (round(p[1] / 40), p[0]))


def _cluster(vals: list, tol: float) -> list:
    out: list = []
    for v in sorted(vals):
        if out and v - out[-1][-1] <= tol:
            out[-1].append(v)
        else:
            out.append([v])
    return [float(np.mean(c)) for c in out]


def grid_scale(badges: list, row_base: float = COLLECTION_ROW_PITCH) -> tuple:
    """(sx, sy) of the layout versus the old sidebar layout (badge column pitch 112, row pitch 195.5 on the Collection
    page and 183 on the Decks page).

    sx comes from the badge column spacing (default: the live layout, 126.3).  sy is NOT the same as sx (the window aspect
    changes the stretch: sx 1.134 went with sy 0.957 on 2026-11-26), so it comes from the row spacing when two rows are
    visible, else from a linear guess between the two layouts measured (sx 1.0 -> 1.0, sx 1.134 -> 0.957)."""
    cols = _cluster([x for x, _ in badges], 14)
    sx = 126.3 / BASE_PITCH
    if len(cols) >= 2:
        pitch = float(np.median(np.diff(cols)))
        if 80 <= pitch <= 160:
            sx = pitch / BASE_PITCH
    sy = 1.0 - 0.32 * (sx - 1.0)
    rows = _cluster([y for _, y in badges], 30)
    est = row_base * sy
    steps = []
    for a_, b_ in zip(rows, rows[1:]):
        k = round((b_ - a_) / est)
        if k >= 1 and abs((b_ - a_) / k - est) <= 0.25 * est:
            steps.append((b_ - a_) / k)
    if steps:
        sy = float(np.median(steps)) / row_base
    return sx, sy


def _tile(bgr: np.ndarray, bx: float, by: float, s: tuple) -> np.ndarray:
    sx, sy = s
    x0, y0, w, h = bx + 6 * sx, by + 6 * sy, 100 * sx, 125 * sy
    fr = bgr[max(0, int(round(y0))):int(round(y0 + h)), max(0, int(round(x0))):int(round(x0 + w))]
    if fr.size == 0:
        return np.zeros((100, 79, 3), np.uint8)
    return cv2.resize(fr, (79, 100), interpolation=cv2.INTER_AREA)


def _centre(bx: float, by: float, s: tuple) -> tuple:
    return bx + CARD_CENTRE[0] * s[0], by + CARD_CENTRE[1] * s[1]


def deck_slots(img: np.ndarray) -> list:
    """[(slot, bx, by, scale)] of the 8 deck tiles of a Decks page, slot 0..7 left to right, top row first; [] if the
    page does not show exactly 8 badges in the deck band (y 200-540)."""
    bgr = to_ref(img)
    bs = [b for b in find_badges(bgr) if 200 <= b[1] <= 540]
    if len(bs) == 7:                       # 2026-12-06: the evolution slot's badge sits in a purple glow and is not found: fill the one gap
        xs, ys7 = _cluster([x for x, _ in bs], 30), _cluster([y for _, y in bs], 30)
        if len(xs) == 4 and len(ys7) == 2:
            gaps = [(x, y) for y in ys7 for x in xs if not any(abs(b[0] - x) <= 30 and abs(b[1] - y) <= 30 for b in bs)]
            if len(gaps) == 1:
                bs = bs + [(int(round(gaps[0][0])), int(round(gaps[0][1])))]
        elif len(xs) == 3 and len(ys7) == 2:            # the missing badge is alone in its column (first or last)
            pitch = (max(xs) - min(xs)) / 2.0
            for x in (min(xs) - pitch, max(xs) + pitch):
                if 0 <= x <= REF_W - 60:
                    row_n = {y: sum(1 for b in bs if abs(b[1] - y) <= 30) for y in ys7}
                    y = min(row_n, key=row_n.get)
                    bs = bs + [(int(round(x)), int(round(y)))]
                    break
    if len(bs) != 8:
        return []
    s = grid_scale(bs, DECK_ROW_PITCH)
    ys = _cluster([y for _, y in bs], 30)
    if len(ys) != 2:
        return []
    rows = [sorted(b for b in bs if abs(b[1] - y) <= 30) for y in ys]
    if any(len(r) != 4 for r in rows):
        return []
    return [(r * 4 + c, bx, by, s) for r, row in enumerate(rows) for c, (bx, by) in enumerate(row)]


def is_deck_grid(bgr: np.ndarray) -> bool:
    """True for the Decks page (also in "select card to be replaced" mode): 8 badges in 2 rows of 4 AND the purple
    average-elixir drop icon under the first column.  Needs no template, so it holds at any window size or letterboxing."""
    cells = deck_slots(bgr)
    if not cells:
        return False
    x0, y1 = cells[4][1], cells[4][2]
    m = cv2.inRange(cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV), (135, 120, 120), (165, 255, 255))
    n, _, st, _ = cv2.connectedComponentsWithStats(m)
    for i in range(1, n):
        x, y, w, h, a = (int(v) for v in st[i])
        if 500 <= a <= 1500 and 26 <= w <= 46 and 26 <= h <= 46 and abs(x - x0) <= 40 and y1 + 100 <= y <= y1 + 260:
            return True
    return False


def slot_centre(img: np.ndarray, slot: int) -> tuple:
    cells = deck_slots(img)
    if not cells:
        raise ValueError("no deck grid on this screenshot")
    _, bx, by, s = cells[slot]
    return _centre(bx, by, s)


def read_deck(img: np.ndarray, art: Optional["col.ArtLibrary"] = None) -> list:
    """The 8 battle-deck slots of a Decks page screenshot: [(name or None, score)] by slot ([] when the grid is not found)."""
    art = art or _art()
    bgr = to_ref(img)
    out = []
    for _slot, bx, by, s in deck_slots(bgr):
        name, score, _second = art.identify(_tile(bgr, bx, by, s))
        out.append((name, round(score, 3)))
    return out


def bar_green(bgr: np.ndarray, bx: float, by: float, s: tuple) -> bool:
    """True when the card's progress bar under the tile is green = enough cards to upgrade now (the blue bar means not yet)."""
    x0, y0, x1, y1 = bx + 30 * s[0], by + 142 * s[1], bx + 98 * s[0], by + 156 * s[1]
    cr = bgr[int(round(y0)):int(round(y1)), int(round(x0)):int(round(x1))]
    if cr.size == 0:
        return False
    g = cv2.inRange(cv2.cvtColor(cr, cv2.COLOR_BGR2HSV), (45, 120, 120), (80, 255, 255))
    return float((g > 0).mean()) > 0.25


def read_collection(img: np.ndarray, art: Optional["col.ArtLibrary"] = None) -> list:
    """Visible collection tiles: [{"name", "score", "centre": (x, y) ref px}], unidentified ones with name None."""
    art = art or _art()
    bgr = to_ref(img)
    bs = [b for b in find_badges(bgr) if b[1] >= 150]
    s = grid_scale(bs)
    out = []
    for bx, by in bs:
        name, score, _second = art.identify(_tile(bgr, bx, by, s))
        out.append({"name": name, "score": round(score, 3), "centre": _centre(bx, by, s),
                    "upgradable": bar_green(bgr, bx, by, s)})
    return out


def find_card(img: np.ndarray, name: str, art: Optional["col.ArtLibrary"] = None) -> Optional[tuple]:
    """Reference-px centre of the collection tile showing `name` if it can be tapped (inside the grid band), else None."""
    for t in read_collection(img, art):
        if t["name"] == name and GRID_TOP <= t["centre"][1] <= GRID_BOTTOM:
            return t["centre"]
    return None


# ------------------------------------------------------------------------------------- swap planning


def plan_swaps(current: list, target: list) -> list:
    """Swaps that turn the current 8 slots into `target` (a set of 8): [(slot, out_card, in_card)].

    Cards in both stay where they are.  `current` entries may be None (unreadable): such a slot is treated as one to
    replace (the caller must stop if it cannot trust the reading).  Raises ValueError for a bad target."""
    if len(target) != 8 or len(set(target)) != 8:
        raise ValueError("target must be 8 different cards")
    if len(current) != 8:
        raise ValueError("current deck must have 8 slots")
    want = [t for t in target if t not in current]
    free = [i for i, c in enumerate(current) if c is None or c not in target]
    if len(want) != len(free):
        raise ValueError("duplicate cards in the current deck reading")
    return [(slot, current[slot], card) for slot, card in zip(free, want)]


def load_proposal(path: Path = ROOT / "notes" / "deck_proposal.json") -> list:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return [c["card"] if isinstance(c, dict) else c for c in data["deck"]]


# ----------------------------------------------------------------------------- upgrade button reading

COIN_HSV = ((12, 110, 120), (34, 255, 255))
WHITE_HSV = ((0, 0, 215), (180, 70, 255))
DIGIT_DIR = SCREENS_DIR / "digits"
GLYPH_SIZE = (12, 18)


def find_upgrade_button(img: np.ndarray, use_box: tuple) -> Optional[tuple]:
    """(x, y, w, h) of the green Upgrade button sitting above the Use button of a card popup, or None.

    Searched as a green blob (HSV hue 45-80) as wide as the Use button within 110 px above it, so it does not depend on the
    layout scale.  A popup of a card that cannot be upgraded shows a blue Info button there instead: None."""
    bgr = to_ref(img)
    ux, uy, uw, uh = use_box
    y0 = max(0, uy - 110)
    roi = bgr[y0:uy - 2, max(0, ux - 6):ux + uw + 6]
    if roi.size == 0:
        return None
    m = cv2.inRange(cv2.cvtColor(roi, cv2.COLOR_BGR2HSV), (45, 100, 120), (80, 255, 255)) > 0
    best = None
    for x, y, w, h, area in screens._blobs(m, 1500):
        if w >= 0.8 * uw and 30 <= h <= 70 and area / float(w * h) >= 0.5:
            if best is None or area > best[4]:
                best = (x + max(0, ux - 6), y + y0, w, h, area)
    return best[:4] if best else None


def _digit_mask(hsv: np.ndarray) -> np.ndarray:
    """Digit pixels: white (S < 70, V > 215) or the cream tint they take on the card-detail page (hue 15-40, S < 130, V > 200)."""
    white = cv2.inRange(hsv, *WHITE_HSV) > 0
    cream = cv2.inRange(hsv, (15, 0, 200), (40, 130, 255)) > 0
    return white | cream


def _digit_boxes(img_ref: np.ndarray, box: tuple) -> list:
    """Digit blobs (x, y, w, h) of the price row of an Upgrade/Confirm button, left to right (the coin at the right is excluded)."""
    x, y, w, h = box
    x1 = x + int(w * 0.66)
    sub = img_ref[y + 18:y + h - 2, x + 4:x1]
    hsv = cv2.cvtColor(sub, cv2.COLOR_BGR2HSV)
    m = _digit_mask(hsv)
    n, _, st, _ = cv2.connectedComponentsWithStats(m.astype(np.uint8))
    boxes = [tuple(int(v) for v in st[i][:4]) for i in range(1, n) if st[i][4] >= 8 and 9 <= st[i][3] <= 24 and st[i][2] <= 20]
    return sorted((bx + x + 4, by + y + 18, bw, bh) for bx, by, bw, bh in boxes)


def _glyph(img_ref: np.ndarray, gb: tuple) -> np.ndarray:
    x, y, w, h = gb
    hsv = cv2.cvtColor(img_ref[y:y + h, x:x + w], cv2.COLOR_BGR2HSV)
    m = _digit_mask(hsv).astype(np.uint8) * 255
    return cv2.resize(m, GLYPH_SIZE, interpolation=cv2.INTER_AREA).astype(np.float32)


_G: dict = {}


def _glyph_lib() -> list:
    if "lib" not in _G:
        lib = []
        if DIGIT_DIR.exists():
            for f in sorted(DIGIT_DIR.glob("*.png")):
                im = cv2.imread(str(f), cv2.IMREAD_GRAYSCALE)
                if im is not None:
                    lib.append((f.name.split("__")[0], im.astype(np.float32)))
        _G["lib"] = lib
    return _G["lib"]


def read_price(img_ref: np.ndarray, box: tuple) -> tuple:
    """(value or None, digit_count): the number in the price row.  A digit without a template makes the value None
    but the count is still returned (used to cross-check the expected cost)."""
    boxes = _digit_boxes(img_ref, box)
    lib = _glyph_lib()
    digits = []
    for gb in boxes:
        g = _glyph(img_ref, gb)
        best, bs = None, 0.0
        for lab, t in lib:
            s = float(cv2.matchTemplate(g, t, cv2.TM_CCOEFF_NORMED).max()) if g.std() > 0 and t.std() > 0 else 0.0
            if s > bs:
                best, bs = lab, s
        digits.append(best if bs >= 0.7 else None)
    if not digits or any(d is None for d in digits):
        return None, len(digits)
    return int("".join(digits)), len(digits)


def learn_digits(img_ref: np.ndarray, box: tuple, value: int, tag: str = "") -> int:
    """Save glyph templates for the digits of `value` read from the price row of `box`; returns how many were saved."""
    boxes = _digit_boxes(img_ref, box)
    s = str(value)
    if len(boxes) != len(s):
        return 0
    DIGIT_DIR.mkdir(parents=True, exist_ok=True)
    for ch, gb in zip(s, boxes):
        cv2.imwrite(str(DIGIT_DIR / f"{ch}__{tag or int(time.time())}.png"), np.clip(_glyph(img_ref, gb), 0, 255).astype(np.uint8))
    _G.clear()
    return len(s)


@dataclass
class UpgradeButton:
    state: str                    # "gold" (green + coin) | "grey" | "gem_or_unknown" | "none"
    price: Optional[int] = None
    digits: int = 0
    why: str = ""
    box: Optional[tuple] = None


def read_upgrade_button(img: np.ndarray, use_box: Optional[tuple] = None) -> UpgradeButton:
    """State of the Upgrade button of a card popup.  "gold" only when the button is green AND carries a yellow coin."""
    bgr = to_ref(img)
    use_box = use_box or find_use_button(bgr)
    if use_box is None:
        return UpgradeButton("none", why="no popup (Use button not found)")
    box = find_upgrade_button(bgr, use_box)
    if box is None:
        return UpgradeButton("none", why="no green Upgrade button above Use (Info only: the card cannot be upgraded)")
    x, y, w, h = box
    hsv = cv2.cvtColor(bgr[y:y + h, x:x + w], cv2.COLOR_BGR2HSV)
    coin = cv2.inRange(hsv[:, w // 2:], *COIN_HSV) > 0
    n, _, st, _ = cv2.connectedComponentsWithStats(coin.astype(np.uint8))
    coins = [tuple(int(v) for v in st[i]) for i in range(1, n)
             if 100 <= st[i][4] <= 900 and 11 <= st[i][2] <= 34 and 11 <= st[i][3] <= 34]
    if not coins:
        return UpgradeButton("gem_or_unknown", why="green button without a coin icon")
    price, nd = read_price(bgr, box)
    return UpgradeButton("gold", price, nd, "green button with coin icon, %d digit(s)" % nd, box)


def upgrade_tap(img: np.ndarray, use_box: tuple) -> tuple:
    box = find_upgrade_button(img, use_box)
    if box is None:
        raise ValueError("no upgrade button")
    x, y, w, h = box
    return x + w / 2.0, y + h / 2.0


def use_tap(use_box: tuple) -> tuple:
    x, y, w, h = use_box
    return x + w / 2.0, y + h / 2.0


# ---------------------------------------------------------------------------------------- live backend


class Stop(RuntimeError):
    """Raised by the flow code to stop the whole run at once (unknown screen, kill key, covered window...)."""


class LiveGame:
    """The real window: capture, click, scroll.  Every action re-checks F9, the window and that it is not covered."""

    def __init__(self, cfg: dict, settle_s: float = 0.9) -> None:
        from . import window as win
        from .inputs import VK_F9, WinInput
        win.enable_dpi_awareness()
        self.win, self.cfg, self.VK_F9, self.settle_s = win, cfg, VK_F9, settle_s
        self.be = WinInput()
        self.sct = win.new_capturer()
        self.hwnd: Optional[int] = None
        self.rect: Optional[tuple] = None

    def _find(self, restore: bool = False) -> int:
        h = self.win.find_window(self.cfg["window_title_contains"], self.cfg["window_title_excludes"], restore=restore)
        if h is None:
            raise Stop("game window not found")
        return h

    def prepare(self) -> None:
        """Restore a minimized window, bring it to the front, and refuse when it is still covered."""
        h = self._find(restore=True)
        r = None
        for attempt in range(5):
            h = self._find()
            root = self.win.user32.GetAncestor(h, self.win.GA_ROOT)
            if self.be.foreground_root() != root or attempt:
                self.be.bring_to_front(root)
                time.sleep(0.8)
            r = self.win.get_rect(h)
            if r is not None and not self.win.is_covered(h, r):
                break
        if r is None or self.win.is_covered(h, r):
            raise Stop("the game window is covered by another window")
        self.hwnd, self.rect = h, (r.left, r.top, r.right, r.bottom)

    def killed(self) -> bool:
        return self.be.key_down(self.VK_F9)

    def _check(self) -> None:
        if self.killed():
            raise Stop("kill key (F9) pressed")
        h = self._find()
        r = self.win.get_rect(h)
        for _ in range(3):                  # a toast or another app may cover it for a moment: bring it back, then give up
            if r is not None and not self.win.is_covered(h, r):
                break
            self.be.bring_to_front(self.win.user32.GetAncestor(h, self.win.GA_ROOT))
            time.sleep(0.8)
            h = self._find()
            r = self.win.get_rect(h)
        if r is None or self.win.is_covered(h, r):
            raise Stop("the game window is covered or gone")
        if self.rect is not None and (r.left, r.top, r.right, r.bottom) != self.rect:
            raise Stop("the game window moved or resized")
        self.hwnd = h

    def grab(self) -> np.ndarray:
        self._check()
        r = self.win.get_rect(self.hwnd)
        return self.win.grab(r, self.sct)

    def _pt(self, ref: tuple) -> tuple:
        left, top, right, bottom = self.rect
        return (round(left + ref[0] * (right - left) / REF_W), round(top + ref[1] * (bottom - top) / REF_H))

    def tap(self, ref: tuple) -> None:
        from .inputs import inside
        self._check()
        pt = self._pt(ref)
        if not inside(self.rect, pt):
            raise Stop(f"tap point {ref} is outside the window")
        self.be.click(pt)
        time.sleep(self.settle_s)

    def scroll(self, notches: int) -> None:
        """Scroll the page by dragging it (2026-12-06: in this game client the mouse wheel on the Cards page jumped back to the home
        screen, scan-20261206-012238). One notch is still about 32 px; negative moves down the list. Each drag is slow and rests
        before the release so the list does not coast."""
        total = abs(notches) * SCROLL_PX
        n = max(1, int(round(total / float(DRAG_MAX_PX))))        # equal drags: a short leftover drag can register as a tap or a page swipe
        left, each = total, total / float(n)
        while left > 1:
            self._check()
            step = min(left, each)
            y0, y1 = (DRAG_LOW_Y, DRAG_LOW_Y - step) if notches < 0 else (DRAG_LOW_Y - step, DRAG_LOW_Y)
            self.be.drag(self._pt((REF_W / 2, y0)), self._pt((REF_W / 2, y1)), steps=14, hover_s=0.08, press_s=0.10, step_s=0.03,
                         settle_s=0.30, after_s=0.05)
            left -= step
            time.sleep(0.35)
        time.sleep(0.4)

    def sleep(self, s: float) -> None:
        time.sleep(s)

    def close(self) -> None:
        self.be.release()


def save_shot(img: np.ndarray, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(path), img)


def log_jsonl(path: Path, rec: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps({"wall": time.time(), **rec}) + "\n")


# ------------------------------------------------------------------------------------------ the session


class Session:
    """A driver around a `Game` backend (grab / tap / scroll / sleep / killed): looks, taps, and stops on anything unknown.

    Every tap is logged (state/deck_flow log) and every `fail` saves the screenshot it saw and raises Stop."""

    def __init__(self, game: Any, cfg: dict, shot_dir: Optional[Path] = None, log_path: Optional[Path] = None,
                 art: Optional["col.ArtLibrary"] = None, lock_path: Optional[Path] = None,
                 gate: Optional[Any] = None) -> None:
        self.game, self.cfg, self.shot_dir, self.log_path = game, cfg, shot_dir, log_path
        self.gate = gate                 # callable returning a refusal reason (str) or None; checked before every tap
        self.art = art
        self.lock_path = lock_path
        self.n = 0
        self.taps = 0
        self.last_img: Optional[np.ndarray] = None

    def log(self, event: str, **kw: Any) -> None:
        if self.log_path is not None:
            log_jsonl(self.log_path, {"event": event, **kw})

    def save(self, img: np.ndarray, tag: str) -> Optional[str]:
        if self.shot_dir is None:
            return None
        self.n += 1
        p = Path(self.shot_dir) / ("%s_%03d_%s.png" % (time.strftime("%H%M%S"), self.n, tag))
        save_shot(img, p)
        return str(p)

    def look(self, tag: Optional[str] = None) -> tuple:
        img = to_ref(self.game.grab())
        self.last_img = img
        page = classify_page(img, self.cfg)
        if tag:
            self.save(img, tag)
        return img, page

    def fail(self, why: str, img: Optional[np.ndarray] = None) -> None:
        img = img if img is not None else self.last_img
        path = self.save(img, "STOP") if img is not None else None
        self.log("stop", why=why, shot=path)
        raise Stop(why)

    def tap(self, ref: tuple, why: str) -> None:
        if self.game.killed():
            raise Stop("kill key (F9) pressed")
        if self.gate is not None:
            why_not = self.gate()
            if why_not:
                self.fail(why_not)
        self.taps += 1
        self.log("tap", ref=[round(ref[0]), round(ref[1])], why=why)
        self.game.tap(ref)
        if self.lock_path is not None:
            touch_lock(self.lock_path)

    def wait_page(self, names: set, why: str, tries: int = 5, interval: float = 0.7) -> tuple:
        img, page = None, None
        for _ in range(tries):
            img, page = self.look()
            if page.name in names:
                return img, page
            self.game.sleep(interval)
        self.fail("expected %s after %s, saw %s (%s)" % (sorted(names), why, page.name if page else "?", page.why if page else ""), img)
        raise AssertionError("unreachable")


def _centre_of(box: tuple) -> tuple:
    return box[0] + box[2] / 2.0, box[1] + box[3] / 2.0


def gap_tap_point(img: np.ndarray, use: tuple) -> Optional[tuple]:
    """A point in the empty gutter between two card columns, as far from the open popup as possible (a tap outside the popup
    closes it).  Layout independent: columns come from the visible badges."""
    bgr = to_ref(img)
    bs = find_badges(bgr)
    cols = _cluster([x for x, _ in bs], 14)
    if len(cols) < 2:
        return None
    s = grid_scale(bs)
    pitch = float(np.median(np.diff(cols)))
    gaps = [c + pitch - 6 * s[0] for c in cols[:-1]]               # right edge of a card, in the middle of the 12 px gutter
    gaps = [g for g in gaps if 8 <= g <= 516]
    if not gaps:
        return None
    px = use[0] + use[2] / 2.0
    gx = max(gaps, key=lambda g: abs(g - px))
    ys = [y for _, y in bs if 190 <= y + 65 * s[1] <= 740]
    if not ys:
        return None
    return gx, ys[0] + 65 * s[1]


def dismiss_popup(s: Session, img: np.ndarray) -> None:
    """Close a card popup: tap the (neutral) "Card Collection" title when visible, else the gutter between two card columns."""
    pos = locate(img, "hdr_card_collection")
    if pos is None:
        use = find_use_button(img)
        pos = gap_tap_point(img, use) if use is not None else None
    if pos is None:
        s.fail("a card popup is open and there is no neutral spot to tap to close it", img)
    else:
        s.tap(pos, "close the card popup (tap a neutral spot)")
        s.game.sleep(0.6)


def settle_start(s: Session, max_wait_s: float = 60.0) -> Page:
    """Get from a just-finished battle to a screen the flows know (home or a Cards page).

    Only the OK button of a result page is tapped (never Play Again), the same tap the autopilot does; a battle in
    progress, a reward page or anything unknown is a Stop.  Waits through the result animation."""
    t0 = time.time()
    oks = 0
    while True:
        img, page = s.look()
        if page.name != "busy":
            return page
        kind = page.details.get("screen")
        if kind in ("result_ok", "result_play_again") and oks < 3:
            tap = page.details.get("ok_tap") if kind == "result_play_again" else page.details.get("tap")
            if tap is None:
                s.fail("result page without an OK target", img)
            s.tap(tap, "OK on the result page")
            oks += 1
            s.game.sleep(2.0)
        elif kind in ("banner_overlay", "battle_transition") and time.time() - t0 < max_wait_s:
            s.game.sleep(2.0)
        else:
            s.fail("the game is busy (%s): not touching it" % page.why, img)


def go_cards(s: Session, want: str) -> np.ndarray:
    """Navigate to the Cards page `want` in {"deck_page", "collection_page"} from home, either Cards page, replace mode
    or an open popup.  Returns the screenshot of the page reached."""
    tries_home = 0
    for _ in range(8):
        img, page = s.look()
        n = page.name
        if n == want:
            return img
        if n == "deck_replace":
            s.tap(_centre_of(page.details["ok"]), "OK (leave replace mode)")
        elif n == "card_popup":
            dismiss_popup(s, img)
        elif n == "home":
            x = CARDS_TAP_CANDIDATES[min(tries_home, len(CARDS_TAP_CANDIDATES) - 1)]
            tries_home += 1
            s.tap((x, TAB_Y), "Cards tab")
        elif n == "deck_page" and want == "collection_page":
            s.tap(COLLECTION_TAB, "Collection tab")
        elif n == "collection_page" and want == "deck_page":
            s.game.scroll(SCROLL_TOP)
            img, page = s.look()
            if page.name == "collection_page":
                s.tap(DECKS_TAB, "Decks tab")
        else:
            s.fail("cannot navigate to %s from %s (%s)" % (want, n, page.why), img)
        s.game.sleep(0.5)
    s.fail("could not reach %s" % want)
    raise AssertionError("unreachable")


def go_home(s: Session) -> None:
    tries = 0
    for _ in range(6):
        img, page = s.look()
        if page.name == "home":
            return
        if page.name == "deck_replace":
            s.tap(_centre_of(page.details["ok"]), "OK (leave replace mode)")
        elif page.name == "card_popup":
            dismiss_popup(s, img)
        elif page.name in ("deck_page", "collection_page"):
            s.tap((BATTLE_TAP_CANDIDATES[min(tries, len(BATTLE_TAP_CANDIDATES) - 1)], TAB_Y), "Battle tab")
            tries += 1
        else:
            s.fail("cannot go home from %s (%s)" % (page.name, page.why), img)
        s.game.sleep(0.6)
    s.fail("could not reach the home screen")


def read_deck_checked(s: Session, img: np.ndarray) -> list:
    """The 8 deck names, Stop when a slot is unreadable (an unknown card must not be overwritten blind)."""
    got = read_deck(img, s.art)
    if len(got) != 8:
        s.fail("could not find the 8 deck slots on the screen", img)
    bad = [i for i, (n, sc) in enumerate(got) if n is None or sc < MIN_DECK_SCORE]
    if bad:
        s.fail("deck slots %s are not identified with confidence (%s)" % (bad, got), img)
    return [n for n, _ in got]


def find_in_collection(s: Session, name: str, max_scrolls: int = 14, stop: bool = True) -> Optional[tuple]:
    """Scroll the Collection page from the top until a tappable tile of `name` shows: (screenshot, centre) or Stop."""
    s.game.scroll(SCROLL_TOP)
    prev = None
    for _i in range(max_scrolls + 1):
        img, page = s.look()
        if page.name != "collection_page" and not (_i > 0 and page.name == "deck_page"):   # scrolled: a full grid reads as the deck page
            s.fail("looking for %s but the screen is %s (%s)" % (name, page.name, page.why), img)
        c = find_card(img, name, s.art)
        if c is not None:
            return img, c
        seen = tuple(sorted(str(t["name"]) + "@%d" % t["centre"][1] for t in read_collection(img, s.art)))
        if seen == prev:
            break                          # the page did not move: bottom reached
        prev = seen
        s.game.scroll(-SCROLL_STEP)
    if not stop:
        return None
    s.fail("card %s not found in the collection" % name)
    raise AssertionError("unreachable")


def swap_card(s: Session, slot: int, out_name: str, in_name: str) -> list:
    """Put `in_name` into deck slot `slot` (currently `out_name`) through Collection > card > Use > tap the slot > OK.
    Verifies the deck before and after; returns the 8 deck names after the swap."""
    go_cards(s, "collection_page")
    img, centre = find_in_collection(s, in_name)
    s.tap(centre, "open the popup of %s" % in_name)
    img, page = s.wait_page({"card_popup"}, "tapping the %s tile" % in_name)
    s.save(img, "popup_" + in_name.replace(" ", "_"))
    s.tap(use_tap(page.details["use"]), "Use")
    img, page = s.wait_page({"deck_replace"}, "tapping Use")
    before = read_deck_checked(s, img)
    if before[slot] != out_name:
        s.fail("slot %d shows %s, expected %s: the deck changed under us" % (slot, before[slot], out_name), img)
    if in_name in before:
        s.fail("%s is already in the deck" % in_name, img)
    s.tap(slot_centre(img, slot), "slot %d (replace %s)" % (slot, out_name))
    s.game.sleep(0.5)
    img, page = s.wait_page({"deck_replace"}, "tapping slot %d" % slot)
    after = read_deck_checked(s, img)
    s.save(img, "after_swap_%d" % slot)
    if after[slot] != in_name or after[:slot] + after[slot + 1:] != before[:slot] + before[slot + 1:]:
        s.fail("after the swap the deck reads %s (wanted %s in slot %d, others unchanged from %s)" % (after, in_name, slot, before), img)
    s.tap(_centre_of(page.details["ok"]), "OK (leave replace mode)")
    s.wait_page({"deck_page"}, "OK")
    return after


def apply_deck(s: Session, target: list, max_swaps: int = 8) -> dict:
    """Make the battle deck equal `target` (8 card names).  Returns {"before", "after", "swaps"}; Stop on anything odd."""
    settle_start(s)
    img = go_cards(s, "deck_page")
    before = read_deck_checked(s, img)
    plan = plan_swaps(before, target)
    if len(plan) > max_swaps:
        s.fail("plan needs %d swaps, more than --max-swaps %d" % (len(plan), max_swaps), img)
    s.log("plan", before=before, target=target, swaps=[list(p) for p in plan])
    done = []
    cur = list(before)
    for slot, out_name, in_name in plan:
        swap_card(s, slot, out_name, in_name)
        done.append({"slot": slot, "out": out_name, "in": in_name})
        img = go_cards(s, "deck_page")
        cur = read_deck_checked(s, img)
    if sorted(cur) != sorted(target):
        s.fail("final deck %s differs from the target %s" % (cur, target), img)
    return {"before": before, "after": cur, "swaps": done}


def write_deck_applied(result: dict, path: Path = STATE / "deck_applied.json") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    rec = {"wall": time.time(), "time": time.strftime("%Y-%m-%d %H:%M:%S"), "deck": result["after"],
           "before": result["before"], "swaps": result["swaps"],
           "verified": "read back from the Decks page after the last swap"}
    path.write_text(json.dumps(rec, indent=1), encoding="utf-8")


# --------------------------------------------------------------------------------------------- upgrades


def find_green_buttons(bgr: np.ndarray, y0: int = 200, y1: int = 800) -> list:
    """Button-sized green blobs (x, y, w, h) in the band y0..y1."""
    hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)
    m = screens._mask(hsv, (45, 100, 120), (80, 255, 255))
    m[:y0] = False
    m[y1:] = False
    return [(x, y, w, h) for x, y, w, h, a in screens._blobs(m, 1500)
            if 80 <= w <= 260 and 30 <= h <= 75 and a / float(w * h) >= 0.5]


def find_gold_buttons(img: np.ndarray, y0: int = 200, y1: int = 800) -> list:
    """Green buttons that carry a yellow coin icon anywhere on the screen: [(box, price or None, digits)].

    This is how the upgrade confirmation is recognised: a button with a COIN.  A green button without a coin (a gem price) is
    not returned; `find_green_buttons` lists every green button so the caller can refuse when one has no coin."""
    bgr = to_ref(img)
    out = []
    for box in find_green_buttons(bgr, y0, y1):
        x, y, w, h = box
        hsv = cv2.cvtColor(bgr[y:y + h, x:x + w], cv2.COLOR_BGR2HSV)
        coin = cv2.inRange(hsv[:, w // 2:], *COIN_HSV) > 0
        n, _, st, _ = cv2.connectedComponentsWithStats(coin.astype(np.uint8))
        if any(100 <= st[i][4] <= 900 and 11 <= st[i][2] <= 34 and 11 <= st[i][3] <= 34 for i in range(1, n)):
            price, nd = read_price(bgr, box)
            out.append((box, price, nd))
    return out


def _close_popup(s: Session, img: np.ndarray) -> None:
    dismiss_popup(s, img)
    s.wait_page({"collection_page"}, "closing the popup")


LEVELUP_TAP = (262, 700)        # a blank spot of the full-screen level-up page; any tap continues (measured live 2026-11-26)


def _check_price(s: Session, where: str, price: Optional[int], digits: int, expected: int, img: np.ndarray) -> None:
    if price is not None and price != expected:
        s.fail("%s shows %d gold but the card popup showed %d" % (where, price, expected), img)
    if price is None and digits != len(str(expected)):
        s.fail("%s price has %d digits, expected %d" % (where, digits, len(str(expected))), img)


def upgrade_card(s: Session, name: str, table_gold: int, budget: int) -> dict:
    """Gold upgrade of `name`, the flow measured live on 2026-11-26 (Goblin Hut L3 to L4, 50 gold):

        collection tile > popup (Upgrade 50 coin | Use) > tap Upgrade > card detail page (gem-cards button | Upgrade 50 coin |
        Use) > tap Upgrade > tooltip "Upgrade Also Gives" with a green CONFIRM 50 coin button > tap Confirm > full-screen
        level-up page > tap a blank spot > back on the collection with the card popup open.

    Taps only: the tile, the green coin-priced Upgrade button of the popup, the green coin-priced Upgrade button of the
    detail page (never the purple gem button beside it), the green coin-priced Confirm button, a blank spot of the level-up
    page, and a neutral spot to close the popup.  Each price must agree with the first one.  Raises Stop on anything else."""
    rec: dict = {"card": name, "done": False, "price": None, "why": "", "table_gold": table_gold}
    got = find_in_collection(s, name, stop=False)
    if got is None:
        rec["why"] = "card not found in the collection"
        return rec
    img, centre = got
    tile = next((t for t in read_collection(img, s.art) if t["name"] == name), None)
    if tile is not None and not tile["upgradable"]:
        rec["why"] = "progress bar is not green: not enough cards"
        return rec
    s.tap(centre, "open the popup of %s" % name)
    img, page = s.wait_page({"card_popup"}, "tapping the %s tile" % name)
    tag = name.replace(" ", "_")
    rec["shots"] = {"before": s.save(img, "up_before_" + tag)}
    use = page.details["use"]
    btn = read_upgrade_button(img, use)
    if btn.state != "gold":
        rec["why"] = "popup button is %s (%s)" % (btn.state, btn.why)
        _close_popup(s, img)
        return rec
    price = btn.price
    if price is None:
        if btn.digits != len(str(table_gold)):
            rec["why"] = "price has %d digits, the table says %d gold" % (btn.digits, table_gold)
            _close_popup(s, img)
            return rec
        price = table_gold                 # digits not learned yet: trust the table, the digit count already matches
        rec["price_source"] = "table (digits unreadable)"
    rec["price"] = price
    if price > budget:
        rec["why"] = "costs %d gold, only %d left of the --max-gold budget" % (price, budget)
        _close_popup(s, img)
        return rec
    s.tap(upgrade_tap(img, use), "Upgrade %s (%d gold, coin icon seen)" % (name, price))
    img2, page2 = s.wait_page({"card_detail"}, "tapping the popup Upgrade")
    rec["shots"]["detail"] = s.save(img2, "up_detail_" + tag)
    det = page2.details["upgrade"]
    p2, d2 = read_price(img2, det)
    _check_price(s, "the card detail page", p2, d2, price, img2)
    s.tap(_centre_of(det), "Upgrade on the card detail page (coin button, %d gold)" % price)
    img3, page3 = s.wait_page({"upgrade_confirm"}, "tapping the detail-page Upgrade")
    rec["shots"]["confirm"] = s.save(img3, "up_confirm_" + tag)
    _check_price(s, "the confirmation", page3.details["price"], page3.details["digits"], price, img3)
    s.tap(_centre_of(page3.details["confirm"]), "Confirm upgrade (coin button, %d gold)" % price)
    s.game.sleep(1.0)
    img4, page4 = None, None
    for _ in range(10):
        img4, page4 = s.look()
        if page4.name == "levelup":
            s.tap(LEVELUP_TAP, "continue past the level-up page")
            s.game.sleep(1.2)
        elif page4.name in ("card_popup", "collection_page", "deck_page", "home"):
            break
        else:
            s.game.sleep(0.8)
    else:
        s.fail("after confirming, the screen is %s (%s): not touching it" % (page4.name, page4.why), img4)
    rec["shots"]["after"] = s.save(img4, "up_after_" + tag)
    rec["done"], rec["why"] = True, "confirmed"
    if page4.name == "card_popup":
        _close_popup(s, img4)
    return rec


def upgrade_run(s: Session, rows: list, max_gold: int, max_upgrades: int) -> dict:
    """Walk the ranked upgrade rows (deckbuilder.rank_upgrades order) and upgrade with gold only, within both caps."""
    settle_start(s)
    go_cards(s, "collection_page")
    spent, done, skipped = 0, [], []
    for row in rows:
        if len(done) >= max_upgrades:
            break
        left = max_gold - spent
        if row["gold"] > left:
            skipped.append({"card": row["card"], "why": "table cost %d > budget left %d" % (row["gold"], left)})
            continue
        rec = upgrade_card(s, row["card"], row["gold"], left)
        s.log("upgrade", **rec)
        if rec["done"]:
            spent += rec["price"]
            done.append(rec)
            go_cards(s, "collection_page")
        else:
            skipped.append({"card": row["card"], "why": rec["why"]})
    return {"done": done, "skipped": skipped, "gold_spent": spent}
