"""Screen classifier for the Clash Royale window: which screen is showing, and where to tap.

    classify(img, cfg) -> ScreenResult(name, confidence, tap, why, verified)

`img` is a BGR screenshot of the game window (any size with the portrait aspect; it is resized to the
524x868 reference size, the same space as config.json and menu.py). Pure and read-only: no input, no capture.

Screens and how each is recognised (all colour/geometry tests on the reference image; provenance below):
  connection_lost  the dark 'Connection lost' dialog over any page; tap = its RETRY LOGIN link.
  reward_screen   purple full-screen reward page ("Gold x1200"): >=60 % of the arena area purple.
  in_battle       the magenta elixir icon in config "battle_hud_icon" (same test the recorder uses).
  chest_reveal    the chest / mystery-box opening page: a full-screen saturated orange-yellow gradient with a
                  checkered floor. Recognised by the BACKGROUND only (the chest art, the stars and the reward
                  card in the middle change): warm pixels (hue 5-33, sat >= 150) fill >= 60 % of the frame,
                  >= 85 % of the top band and >= 60 % of the floor band. The pale gold "?" coins of the bottom
                  row are counted into details["coins"] but are not required (the row is hidden while a reward
                  card is shown). Tap = a spot of bare floor under the chest, never on a coin; any tap advances
                  the reveal. Checked after the battle HUD, so a battle always wins.
  home            the big orange "Battle" button (about 155x80 px, y 560-760) with a dark orange rim.
                  Narrower orange buttons ("Use", "Upgrade" in the card popup) are rejected on width.
  result_play_again  the end-of-battle page's bottom row: an ORANGE "Play Again" button (left) and a BLUE "OK" button
                  (right), side by side, both ~115x48 px, centred on the window. Tap = Play Again centre;
                  details["ok_tap"] = OK centre. Button colours/proportions measured on the user's real frame
                  (data/screens/result_play_again_crop.png); the row's window position (y ~790) comes from the same
                  two buttons seen mid-animation in result_page.png.
  result_ok       the blue "OK" button alone in the bottom band (ladder result page, no Play Again). Same blue.
  banner_overlay  a wide pink banner over the arena: the "VS" page at match start (banner y > 300) or the
                  end-of-battle result page with trophies and rewards (banner y < 300). Only waited on.
  battle_transition  no HUD but the arena floor (green grass or sand) fills the screen: "Match Over!",
                  the crown banner, the "You" screen right after a battle. Only waited on.
  menu_other      a menu page (cards/collection/decks, shop, clan...) with the blue UI background and no
                  Battle button; recovery is the Battle tab at the bottom (menu.py TABS, y 825).
  matchmaking     the "Searching for opponent" page: the red Cancel button (about 150x85 px) in the middle, on a
                  frame nothing above matched. Only waited on; Cancel is never a tap target.
  unknown         anything else, including popups and tutorial hints. `recovery_target` (below) tells the
                  autopilot whether a safe way back is visible; otherwise it stops and reports.

    recovery_target(img, attempt=0, unverified=True) -> {"kind", "tap", "verified", "why"} or None
For a frame `classify` calls unknown: "battle_tab" when the bottom tab bar is visible (its slate-blue strip fills
at least 40 % of y 798-858; tap = the Battle tab, same target as menu_other), or "close_x" when exactly one red square
button with a white X is seen in the upper part of the screen (UNVERIFIED: no saved frame shows one).

Provenance: thresholds measured on the saved frames in state/ends/ (39 old 1200x730 window captures),
tests/fixtures/*.png and state/menu*.png, 2026-11-26. chest_reveal, matchmaking and the tab bar were measured on
2026-12-04 on three real chest frames (tests/fixtures/chest_reveal_20261204.png = the user's snip without the
title bar, and state/autopilot_unknown/20261126-161421.png / -161424.png = whole-window captures with the
Google Play Games title bar and sidebar: the glowing chest and a "Valkyrie x2" reward card), the eight
"Searching for opponent" frames and the menu frames; see notes/improvement_log.md for the numbers.
Verified only on those frames. NOT verified: other
window sizes and themes, popups (chest ready, daily offers, level-up, trophy road, tutorial hand), the
full-window photo of the final Play Again row (the saved composite pastes the real buttons at the position seen
mid-animation), OK alone at its final position.
`tap` is a reference-pixel point to click for the screen, or None if the screen is only waited on.
`verified` is False for classes whose tap target has no saved frame behind it.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Optional

import cv2
import numpy as np

REF_W, REF_H = 524, 868
ARENA = (60, 100, 520, 700)          # x0, y0, x1, y1: the part of the reference frame the game draws full-screen
TAB_BATTLE = (325, 825)              # menu.py TABS["battle"], TAB_Y
GEM_HSV = ((45, 150, 120), (80, 255, 255))   # the green gem icon on price buttons: a tap target must not contain it

NAMES = ("connection_lost", "in_battle", "home", "result_play_again", "result_ok", "reward_screen", "chest_reveal", "banner_overlay",
         "battle_transition", "menu_other", "matchmaking", "unknown")

# ---- chest / mystery-box reveal page (measured 2026-12-04, see the module docstring)
CHEST_WARM = ((5, 150, 110), (33, 255, 255))      # the orange-yellow background and floor
CHEST_COIN = ((14, 60, 215), (30, 175, 255))      # the pale gold "?" coins of the bottom row (the floor is more saturated)
CHEST_MIN = (0.60, 0.85, 0.60)                    # warm share of: the whole frame, the top band, the floor band
# 2026-12-10: a second chest-reveal palette, pink sky over a teal floor (tests/fixtures/chest_reveal_pink_20261210.png, measured on 40
# saved frames: top band median HSV (173, 130, 239), floor band (86, 187, 161)); autopilot sat on it from 13:32 to 15:20 unrecognised
TAP_THROUGH = (283, 700)                          # recovery tap on an unknown page with no tab bar (bare lower middle, like CHEST_TAPS[1])
CHEST_PINK = ((160, 60, 180), (180, 210, 255))     # the pink top band
CHEST_TEAL = ((75, 110, 100), (100, 255, 230))     # the teal checkered floor
CHEST_PINK_MIN = (0.80, 0.60)                      # pink share of the top band, teal share of the floor band
# 2026-12-19: a third palette, deep blue sky and blue checkered floor ("Tap to open", then "?" coins): measured on one live frame, top band
# HSV 5-95 % (109-111, 214-237, 82-97), floor band (107-112, 201-226, 115-137), tab bar slate 0.003. It was read as menu_other, whose
# Battle-tab tap stops after 4 taps. Only tried where the page would otherwise be menu_other, and only without the tab bar.
CHEST_BLUE = ((102, 170, 60), (116, 255, 190))
CHEST_BLUE_MIN = (0.85, 0.80)                      # blue share of the top band, of the floor band
CHEST_TAPS = ((283, 655), (283, 700), (160, 690), (410, 690), (283, 780), (283, 820), (130, 790), (445, 800), (190, 760))   # bare-floor candidates, first clean one wins
# 2026-12-11: on the pink/teal card page the green "Upgrade Available" bar put gem-hue pixels in every upper candidate's
# autopilot gem box (TAP_BOX 45x30) and autopilot refused for 33 min; a candidate must now also pass that gem test
GEM_BOX = (45, 30)
NAV_SLATE = ((98, 50, 60), (116, 140, 215))       # the bottom tab bar's slate blue (the battle HUD is far more saturated)
NAV_BOX = (70, 798, 510, 858)
NAV_MIN = 0.4                                     # menu frames measure 0.49-0.85, everything else <= 0.23
# "Connection lost / Please try logging in again! / RETRY LOGIN": a dark Android dialog over whatever page was showing. 2026-12-16: home with
# this dialog was read as "home" and the Battle button behind it was tapped from 02:00 to 06:28. Measured on two window layouts of that
# night: box 347-349 x 164-165, its only text below 70 % of the height is the link, x 25-97 and y 134-142 inside the box.
DIALOG_BOX = ((320, 375), (145, 185), (300, 420))     # width, height, top
DIALOG_LINK = ((18, 34), (85, 108))                   # first and last column of the link text
BATTLE_TAB_XS = (325, 295, 262)                   # Battle tab x by attempt (sidebar layout, selected tab, no sidebar)


@dataclass
class ScreenResult:
    name: str
    confidence: float
    tap: Optional[tuple]              # reference px, or None
    why: str
    verified: bool = True
    details: dict = field(default_factory=dict)


def _ref(img: np.ndarray) -> np.ndarray:
    if img.shape[1] == REF_W and img.shape[0] == REF_H:
        return img
    return cv2.resize(img, (REF_W, REF_H), interpolation=cv2.INTER_AREA)


def _mask(hsv: np.ndarray, lo: tuple, hi: tuple) -> np.ndarray:
    return cv2.inRange(hsv, lo, hi) > 0


def _frac(m: np.ndarray, box: tuple) -> float:
    x0, y0, x1, y1 = box
    return float(m[y0:y1, x0:x1].mean())


def _blobs(m: np.ndarray, min_area: int) -> list[tuple]:
    """Connected components of a boolean mask as (x, y, w, h, area), largest first."""
    n, _lab, st, _c = cv2.connectedComponentsWithStats(m.astype(np.uint8), connectivity=8)
    out = [tuple(int(v) for v in st[k]) for k in range(1, n) if st[k][4] >= min_area]
    return sorted(out, key=lambda b: -b[4])


def has_gem(img_ref: np.ndarray, box: tuple, max_px: int = 12) -> bool:
    """True when a reference-px box holds a green gem icon: a price button. Taps must avoid these."""
    x0, y0, x1, y1 = (int(v) for v in box)
    hsv = cv2.cvtColor(img_ref[max(0, y0):y1, max(0, x0):x1], cv2.COLOR_BGR2HSV)
    return int(_mask(hsv, *GEM_HSV).sum()) > max_px


def _home_button(hsv: np.ndarray) -> Optional[tuple]:
    """Bounding box (x, y, w, h) of the orange Battle button, or None."""
    org = _mask(hsv, (10, 170, 190), (28, 255, 255))
    org[:560] = False
    org[770:] = False
    best = None
    for x, y, w, h, area in _blobs(org, 2500):
        fill = area / float(w * h)
        if 130 <= w <= 230 and 55 <= h <= 110 and 1.5 <= w / h <= 2.8 and fill >= 0.6:
            score = min(1.0, fill) * min(1.0, area / 8000.0)
            if best is None or score > best[0]:
                best = (score, (x, y, w, h), fill, area)
    return best[1:] if best else None


def _button_blobs(hsv: np.ndarray, bgr: np.ndarray, lo: tuple, hi: tuple) -> list[tuple]:
    """Button-sized solid blobs of one colour in the bottom band: (x, y, w, h, fill, white) with white = share of
    near-white text pixels. Sizes are in reference px (the real buttons are about 115x48)."""
    m = _mask(hsv, lo, hi)
    m[:725] = False
    m[860:] = False
    out = []
    for x, y, w, h, area in _blobs(m, 2500):
        fill = area / float(w * h)
        if 90 <= w <= 150 and 34 <= h <= 70 and fill >= 0.6:
            white = float((bgr[y:y + h, x:x + w].min(axis=2) > 200).mean())
            if white >= 0.03:
                out.append((x, y, w, h, fill, white))
    return out


ORANGE_BTN = ((10, 150, 190), (30, 255, 255))
BLUE_BTN = ((100, 150, 190), (112, 255, 255))


def _connection_dialog(bgr: np.ndarray) -> Optional[tuple]:
    """(box, centre of its RETRY LOGIN link) of the dark connection dialog, or None. Another number or place of links is not this dialog."""
    hi, lo = bgr.max(2), bgr.min(2)
    for x, y, w, h, area in _blobs((hi < 48) & (lo > 14) & (hi - lo < 16), 30000):
        if not all(a <= v <= b for v, (a, b) in zip((w, h, y), DIALOG_BOX)) or area < 0.65 * w * h:
            continue
        top = int(h * .7)
        ys, xs = np.nonzero(hi[y + top:y + h - 12, x + 12:x + w - 12] > 110)
        if len(xs) < 60:
            continue
        x0, x1 = int(xs.min()) + 12, int(xs.max()) + 12
        if DIALOG_LINK[0][0] <= x0 <= DIALOG_LINK[0][1] and DIALOG_LINK[1][0] <= x1 <= DIALOG_LINK[1][1] and ys.max() - ys.min() <= 14:
            return (x, y, w, h), (x + (x0 + x1) / 2, y + top + float(ys.mean()))
    return None


def _result_buttons(hsv: np.ndarray, bgr: np.ndarray) -> dict:
    """Find the end-of-battle buttons: {"pair": (orange, blue) or None, "ok": blue or None}; boxes are (x, y, w, h, fill, white)."""
    oranges = _button_blobs(hsv, bgr, *ORANGE_BTN)
    blues = _button_blobs(hsv, bgr, *BLUE_BTN)
    out: dict = {"pair": None, "ok": None}
    for o in oranges:
        for b in blues:
            gap = b[0] - (o[0] + o[2])
            if 5 <= gap <= 70 and abs((o[1] + o[3] / 2) - (b[1] + b[3] / 2)) <= 12 and                     abs((o[0] + b[0] + b[2]) / 2 - REF_W / 2) <= 45:
                out["pair"] = (o, b)
    if out["pair"] is None and not oranges:
        for b in blues:
            if 150 <= b[0] + b[2] / 2 <= 380 and b[1] + b[3] / 2 >= 735:
                out["ok"] = b
    return out


def _chest_reveal(hsv: np.ndarray, blue: bool = False) -> dict:
    """Features of the chest reveal page: {"warm": (frame, top, floor), "is": bool, "coins": [boxes], "tap": point or None}."""
    warm = _mask(hsv, *CHEST_WARM)
    f = (_frac(warm, (70, 40, 510, 850)), _frac(warm, (70, 40, 510, 150)), _frac(warm, (70, 690, 510, 850)))
    out: dict = {"warm": tuple(round(v, 3) for v in f), "is": all(v >= m for v, m in zip(f, CHEST_MIN)), "coins": [], "tap": None,
                 "palette": "orange"}
    if not out["is"]:
        pink, teal = _frac(_mask(hsv, *CHEST_PINK), (70, 40, 510, 150)), _frac(_mask(hsv, *CHEST_TEAL), (70, 690, 510, 850))
        out["pink"] = (round(pink, 3), round(teal, 3))
        if pink >= CHEST_PINK_MIN[0] and teal >= CHEST_PINK_MIN[1]:
            out["is"], out["palette"] = True, "pink"
            warm = _mask(hsv, *CHEST_TEAL)                # the bare-floor test below runs on the teal floor
            out["warm"] = (round((pink + teal) / 2, 3), round(pink, 3), round(teal, 3))
    if not out["is"] and blue and _frac(_mask(hsv, *NAV_SLATE), NAV_BOX) < NAV_MIN:
        bm = _mask(hsv, *CHEST_BLUE)
        top, fl = _frac(bm, (70, 40, 510, 150)), _frac(bm, (70, 690, 510, 850))
        out["blue"] = (round(top, 3), round(fl, 3))
        if top >= CHEST_BLUE_MIN[0] and fl >= CHEST_BLUE_MIN[1]:
            out["is"], out["palette"], warm = True, "blue", bm
            out["warm"] = (round((top + fl) / 2, 3), round(top, 3), round(fl, 3))
    if not out["is"]:
        return out
    coin = _mask(hsv, *CHEST_COIN)
    coin[:740] = False
    out["coins"] = [(x, y, w, h) for x, y, w, h, area in _blobs(coin, 500)
                    if 30 <= w <= 66 and 30 <= h <= 66 and 0.7 <= w / h <= 1.45 and area / float(w * h) >= 0.45]
    for tx, ty in CHEST_TAPS:
        box = (tx - 22, ty - 22, tx + 22, ty + 22)
        on_coin = any(x - 10 < box[2] and box[0] < x + w + 10 and y - 10 < box[3] and box[1] < y + h + 10 for x, y, w, h in out["coins"])
        gem_box = _mask(hsv[max(0, ty - GEM_BOX[1]):ty + GEM_BOX[1], max(0, tx - GEM_BOX[0]):tx + GEM_BOX[0]], *GEM_HSV)
        if not on_coin and _frac(warm, box) >= 0.9 and int(gem_box.sum()) <= 12:
            out["tap"] = (tx, ty)
            break
    return out


def nav_bar(bgr: np.ndarray) -> float:
    """Share of the bottom tab bar's slate blue in its strip (reference image): >= NAV_MIN means the tab bar is showing."""
    hsv = cv2.cvtColor(_ref(bgr), cv2.COLOR_BGR2HSV)
    return _frac(_mask(hsv, *NAV_SLATE), NAV_BOX)


def find_close_x(bgr: np.ndarray) -> Optional[tuple]:
    """Centre of a dialog's red close button (a red square about 30-50 px with a white X) in the upper part of the screen,
    or None. Returned only when exactly one candidate exists. UNVERIFIED: built from the game's usual look, no saved frame."""
    ref = _ref(bgr)
    hsv = cv2.cvtColor(ref, cv2.COLOR_BGR2HSV)
    red = _mask(hsv, (172, 150, 140), (180, 255, 255)) | _mask(hsv, (0, 150, 140), (6, 255, 255))
    red[:50] = False
    red[600:] = False
    cands = []
    for x, y, w, h, area in _blobs(red, 350):
        if 28 <= w <= 54 and 28 <= h <= 54 and 0.75 <= w / h <= 1.33 and x + w / 2 >= 150:
            white = float((ref[y:y + h, x:x + w].min(axis=2) > 200).mean())
            if 0.08 <= white <= 0.45 and (area / float(w * h) + white) >= 0.75:
                cands.append((x + w / 2, y + h / 2))
    return cands[0] if len(cands) == 1 else None


def _cancel_button(hsv: np.ndarray, bgr: np.ndarray) -> Optional[tuple]:
    """(x, y, w, h) of the red Cancel button of the "Searching for opponent" page, or None."""
    red = _mask(hsv, (172, 150, 150), (180, 255, 255)) | _mask(hsv, (0, 150, 150), (6, 255, 255))
    red[:540] = False
    red[760:] = False
    for x, y, w, h, area in _blobs(red, 4000):
        if 110 <= w <= 200 and 45 <= h <= 110 and area / float(w * h) >= 0.6 and abs(x + w / 2 - 290) <= 60:
            if float((bgr[y:y + h, x:x + w].min(axis=2) > 200).mean()) >= 0.03:
                return (x, y, w, h)
    return None


def reveal_like(hsv: np.ndarray) -> bool:
    """A chest / reward reveal look in any palette: the top band and the floor band are each almost all one bright, saturated hue
    (both chest palettes measured: >= 0.79 of each band bright and saturated, >= 0.9 of that within 12 hue steps of its median). Dialogs, menus, black or covered frames fail."""
    for x0, y0, x1, y1 in ((70, 40, 510, 150), (70, 690, 510, 850)):
        b = hsv[y0:y1, x0:x1].reshape(-1, 3).astype(np.int32)
        ok = (b[:, 1] >= 70) & (b[:, 2] >= 140)
        if ok.mean() < 0.75:
            return False
        h = b[ok, 0]
        med = int(np.median(h))
        d = np.minimum(np.abs(h - med), 180 - np.abs(h - med))
        if (d <= 12).mean() < 0.9:
            return False
    return True


def fallback_taps(img: np.ndarray, unverified: bool = True) -> list:
    """Points worth one tap on a page that does not move on, safest first: the Battle tab candidates when the tab bar shows; otherwise a
    dialog's close X (only with `unverified`) and then the bare CHEST_TAPS points that have no gem icon in autopilot's tap box and no
    button-like blob (orange, green, bright blue or red, at least 90 px wide) within 110 x 60 px."""
    if img is None or img.size == 0:
        return []
    bgr = _ref(img)
    if nav_bar(bgr) >= NAV_MIN:
        return [(x, TAB_BATTLE[1]) for x in BATTLE_TAB_XS]
    hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)
    out = []
    x = find_close_x(bgr) if unverified else None
    if x is not None:
        out.append(x)
    btn = (_mask(hsv, (5, 170, 170), (30, 255, 255)) | _mask(hsv, (40, 150, 150), (75, 255, 255)) | _mask(hsv, (95, 170, 170), (115, 255, 255))
           | _mask(hsv, (172, 150, 150), (180, 255, 255)) | _mask(hsv, (0, 150, 150), (4, 255, 255)))
    for tx, ty in CHEST_TAPS:
        near = btn[ty - 60:ty + 60, tx - 110:tx + 110]
        if any(w >= 90 and 35 <= h <= 110 and area / float(w * h) >= 0.6 for _x, _y, w, h, area in _blobs(near, 2500)):
            continue
        if has_gem(bgr, (tx - GEM_BOX[0], ty - GEM_BOX[1], tx + GEM_BOX[0], ty + GEM_BOX[1])):
            continue
        out.append((tx, ty))
    return out


def recovery_target(img: np.ndarray, attempt: int = 0, unverified: bool = True) -> Optional[dict]:
    """A safe way off a screen `classify` does not know, or None: see the module docstring. `attempt` (0, 1, 2...) walks
    the Battle tab's x candidates, because the tab sits further left when the window has no sidebar. With
    `unverified` False the close X (no saved frame behind it) is not offered."""
    if img is None or img.size == 0:
        return None
    bgr = _ref(img)
    x = find_close_x(bgr) if unverified else None
    if x is not None:
        return {"kind": "close_x", "tap": x, "verified": False, "why": "red close button with a white X at (%d,%d)" % x}
    nav = nav_bar(bgr)
    if nav >= NAV_MIN:
        tx = BATTLE_TAB_XS[min(attempt, len(BATTLE_TAB_XS) - 1)]
        return {"kind": "battle_tab", "tap": (tx, TAB_BATTLE[1]), "verified": True, "why": "tab bar visible (%.0f%% slate): Battle tab" % (nav * 100)}
    # 2026-12-10: no tab bar and no close X: a full-screen tap-through page the classifier does not know yet (a new chest / reward palette
    # sat unrecognised for 108 min). Those pages advance on a tap anywhere; tap the bare lower middle, unless a button-like saturated blob
    # (orange / green / blue: buy, upgrade, use gems) is near that point. autopilot's own gem check around the tap point still applies.
    hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)
    if not reveal_like(hsv):
        return None
    tx, ty = TAP_THROUGH
    btn = _mask(hsv, (5, 170, 170), (30, 255, 255)) | _mask(hsv, (40, 150, 150), (75, 255, 255)) | _mask(hsv, (95, 170, 170), (115, 255, 255))
    near = btn[ty - 60:ty + 60, tx - 110:tx + 110]
    if any(w >= 90 and 35 <= h <= 110 and area / float(w * h) >= 0.6 for _x, _y, w, h, area in _blobs(near, 2500)):
        return None
    return {"kind": "tap_through", "tap": (tx, ty), "verified": True, "why": "unknown full-screen page, no tab bar or button near (%d,%d): tap through" % (tx, ty)}


def classify(img: np.ndarray, cfg: dict[str, Any]) -> ScreenResult:
    if img is None or img.size == 0:
        return ScreenResult("unknown", 0.0, None, "empty image")
    bgr = _ref(img)
    hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)
    ax0, ay0, ax1, ay1 = ARENA
    d: dict[str, Any] = {}

    dialog = _connection_dialog(bgr)
    if dialog:                                  # it covers the page: nothing behind it can be tapped
        d["dialog"] = dialog[0]
        return ScreenResult("connection_lost", 1.0, dialog[1], "'Connection lost' dialog, RETRY LOGIN link", True, d)

    purple = _frac(_mask(hsv, (130, 80, 60), (165, 255, 255)), (ax0, 40, ax1, 820))
    d["purple"] = round(purple, 3)
    if purple >= 0.6:
        return ScreenResult("reward_screen", min(1.0, purple + 0.2), (262, 760),
                            f"{purple:.0%} purple screen (reward page); tap anywhere continues", True, d)

    hx0, hy0, hx1, hy1 = cfg["battle_hud_icon"]["roi"]
    el = cfg["elixir_bar"]
    hud = float((_mask(hsv[hy0:hy1, hx0:hx1], tuple(el["hsv_lo"]), tuple(el["hsv_hi"]))).mean())
    d["hud"] = round(hud, 3)
    if hud >= cfg["battle_hud_icon"]["min_magenta_fraction"]:
        return ScreenResult("in_battle", min(1.0, 0.7 + hud / 3), None, f"elixir icon magenta {hud:.0%}", True, d)

    chest = _chest_reveal(hsv)
    d["warm"] = chest["warm"]
    if chest["is"]:
        d["coins"] = chest["coins"]
        f = chest["warm"]
        return ScreenResult("chest_reveal", round(min(1.0, 0.5 + f[0] / 2 + 0.02 * len(chest["coins"])), 2), chest["tap"],
                            f"{chest['palette']} chest-reveal background {f[0]:.0%} (top {f[1]:.0%}, floor {f[2]:.0%}), "
                            f"{len(chest['coins'])} '?' coin(s); tap the floor to open", True, d)

    rb = _result_buttons(hsv, bgr)
    if rb["pair"]:
        o, b = rb["pair"]
        d["play_again"], d["ok_button"] = o[:4], b[:4]
        d["ok_tap"] = (b[0] + b[2] / 2, b[1] + b[3] / 2)
        conf = round(min(1.0, 0.6 + (o[4] + b[4]) / 6 + min(o[5], b[5])), 2)
        return ScreenResult("result_play_again", conf, (o[0] + o[2] / 2, o[1] + o[3] / 2),
                            f"orange Play Again {o[2]}x{o[3]} at ({o[0]},{o[1]}) + blue OK at ({b[0]},{b[1]})", True, d)

    home = _home_button(hsv)
    if home:
        (x, y, w, h), fill, area = home
        d["button"] = (x, y, w, h)
        conf = min(1.0, 0.6 + 0.4 * min(1.0, area / 8000.0)) * (1.0 if fill >= 0.7 else 0.9)
        return ScreenResult("home", round(conf, 2), (x + w / 2, y + h / 2),
                            f"orange Battle button {w}x{h} at ({x},{y})", True, d)

    if rb["ok"]:
        x, y, w, h, fill, white = rb["ok"]
        d["ok_button"] = (x, y, w, h)
        return ScreenResult("result_ok", round(min(1.0, 0.6 + fill / 3 + white), 2), (x + w / 2, y + h / 2),
                            f"blue OK button {w}x{h} with white text at ({x},{y})", True, d)

    pink = _mask(hsv, (165, 110, 120), (180, 255, 255)) | _mask(hsv, (0, 110, 120), (4, 255, 255))
    pink[:150] = False
    pink[480:] = False
    for x, y, w, h, area in _blobs(pink, 4000):
        if w >= 280 and h >= 35:
            d["banner"] = (x, y, w, h)
            what = "result page" if y < 300 else "VS page"
            return ScreenResult("banner_overlay", 0.9, None, f"pink banner {w}x{h} at y {y}: {what}", True, d)

    floor = (_mask(hsv, (30, 50, 90), (55, 255, 255)) | _mask(hsv, (10, 45, 150), (24, 170, 255)))
    arena_frac = _frac(floor, (ax0, ay0, ax1, ay1))
    d["arena"] = round(arena_frac, 3)
    if arena_frac >= 0.45:
        return ScreenResult("battle_transition", round(min(1.0, 0.5 + arena_frac / 2), 2), None,
                            f"arena floor {arena_frac:.0%} without the battle HUD", True, d)

    blue = _frac(_mask(hsv, (100, 110, 60), (125, 255, 255)), (ax0, ay0, ax1, 780))
    d["blue"] = round(blue, 3)
    if blue >= 0.3:
        chest = _chest_reveal(hsv, blue=True)
        if chest["is"]:
            d["coins"], f = chest["coins"], chest["warm"]
            return ScreenResult("chest_reveal", round(min(1.0, 0.5 + f[0] / 2), 2), chest["tap"],
                                f"blue chest-reveal background {f[0]:.0%} (top {f[1]:.0%}, floor {f[2]:.0%}), "
                                f"{len(chest['coins'])} '?' coin(s); tap the floor to open", True, d)
        return ScreenResult("menu_other", round(min(1.0, 0.5 + blue), 2), TAB_BATTLE,
                            f"blue menu background {blue:.0%}, no Battle button", True, d)
    cancel = _cancel_button(hsv, bgr)
    if cancel is not None:
        d["cancel"] = cancel
        return ScreenResult("matchmaking", 0.9, None, "red Cancel button %dx%d at (%d,%d): searching for an opponent" % (
            cancel[2], cancel[3], cancel[0], cancel[1]), True, d)
    return ScreenResult("unknown", 0.0, None, "no screen matched", True, d)
