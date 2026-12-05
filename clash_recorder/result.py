"""End-of-match crowns read from the screen, for us ("You", blue) and for the enemy ("Enemy", pink).

Two layouts are read:
  popup   the crown pop-up ("You" / "Enemy" with three gold crowns on a tinted plate) that appears over the arena
          when a team earns crowns, and stays for a moment after the battle ends. Which team it is is read from the
          band colour of the crowns (blue = us, pink = enemy). NOTE: the pop-up shows three crowns while the
          animation plays even when the team only has one, so the icon count alone is NOT proof of three crowns.
          Only the small score badge at the right edge (enemy: red digit at the top, you: blue digit at the bottom)
          says how many crowns a team really has; `score_digits` reads it by template matching.
  end     the settled VS screen (pink banner on top with the enemy's crowns, blue banner below with ours). A crown is
          lit (gold) or an empty cushion (pink / blue). Only used when all six slots are clearly one or the other.
Geometry is in the 524x868 reference window and scaled to the frame; defaults below can be overridden from
cfg["result"] (slots / min_gold_px / min_blue_px are the original "You" pop-up settings).
Run on frames taken a moment after the battle HUD disappears. Everything returns None when unsure.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Optional

import cv2
import numpy as np

DIGITS_DIR = Path(__file__).resolve().parent.parent / "data" / "result_digits"
GLYPH = (16, 24)                       # width, height every digit is resized to before matching
MIN_DIGIT_CORR = 0.85
MIN_DIGIT_MARGIN = 0.10
X_CENTERS = (183, 291, 398)            # end screen crown slots (reference px)
DEFAULTS: dict[str, Any] = {
    "enemy_slots": [[208, 258, 252, 306], [261, 258, 305, 306], [313, 258, 357, 306]],
    "min_pink_px": 150,
    "score_enemy": [484, 288, 518, 322],
    "score_you": [484, 457, 518, 490],
    "end_enemy_y": [175, 250], "end_you_y": [405, 470], "end_half_w": 47,
    "end_ribbon_px": 8000, "end_lit_px": 1000, "end_cushion_px": 1000, "end_lit_max_cushion": 600,
    "end_unlit_max_gold": 300,
}
_templates: Optional[list[tuple[int, np.ndarray]]] = None


def _cfg(cfg: dict[str, Any]) -> dict[str, Any]:
    return {**DEFAULTS, **cfg["result"]}


def _masks(img: np.ndarray) -> dict[str, np.ndarray]:
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    return {
        "gold": cv2.inRange(hsv, (15, 140, 170), (30, 255, 255)) > 0,
        "blue": cv2.inRange(hsv, (100, 120, 120), (120, 255, 255)) > 0,
        "pink": (cv2.inRange(hsv, (150, 120, 100), (180, 255, 255)) > 0)
                | (cv2.inRange(hsv, (0, 150, 100), (4, 255, 255)) > 0),
    }


class _Frame:
    def __init__(self, img: np.ndarray, cfg: dict[str, Any]):
        ref = tuple(cfg["ref_size"])
        h, w = img.shape[:2]
        self.img, self.sx, self.sy = img, w / ref[0], h / ref[1]
        self.m = _masks(img)

    def px(self, name: str, box) -> int:
        x0, y0, x1, y1 = box
        m = self.m[name][int(y0 * self.sy):int(y1 * self.sy), int(x0 * self.sx):int(x1 * self.sx)]
        return int(m.sum() / (self.sx * self.sy))

    def crop(self, box) -> np.ndarray:
        x0, y0, x1, y1 = box
        return self.img[int(y0 * self.sy):int(y1 * self.sy), int(x0 * self.sx):int(x1 * self.sx)]


def _popup_count(f: _Frame, slots, band: str, min_gold: int, min_band: int) -> int:
    return sum(f.px("gold", s) >= min_gold and f.px(band, s) >= min_band for s in slots)


def you_crowns(img: np.ndarray, cfg: dict[str, Any]) -> Optional[int]:
    """Gold crowns with a blue band in the "You" pop-up (0-3). None for an empty frame."""
    if img is None or img.size == 0:
        return None
    r = cfg["result"]
    return _popup_count(_Frame(img, cfg), r["slots"], "blue", r["min_gold_px"], r["min_blue_px"])


def enemy_crowns(img: np.ndarray, cfg: dict[str, Any]) -> Optional[int]:
    """Gold crowns with a pink band in the "Enemy" pop-up (0-3). None for an empty frame."""
    if img is None or img.size == 0:
        return None
    r = _cfg(cfg)
    return _popup_count(_Frame(img, cfg), r["enemy_slots"], "pink", r["min_gold_px"], r["min_pink_px"])


def _glyph(mask: np.ndarray) -> Optional[np.ndarray]:
    """Normalised image of the biggest blob in a binary mask (a digit), or None."""
    m = (mask > 0).astype(np.uint8)
    n, _, st, _ = cv2.connectedComponentsWithStats(m)
    if n < 2:
        return None
    i = 1 + int(np.argmax(st[1:, cv2.CC_STAT_AREA]))
    x, y, w, h, area = st[i]
    if area < 40 or h < 12 or not 0.2 <= w / h <= 1.2:
        return None
    return cv2.resize(m[y:y + h, x:x + w].astype(np.float32), GLYPH, interpolation=cv2.INTER_AREA)


def _digit_mask(crop: np.ndarray, side: str) -> np.ndarray:
    hsv = cv2.cvtColor(crop, cv2.COLOR_BGR2HSV)
    if side == "enemy":                                   # red digit
        return cv2.inRange(hsv, (0, 120, 150), (8, 255, 255)) | cv2.inRange(hsv, (170, 120, 150), (180, 255, 255))
    return cv2.inRange(hsv, (90, 80, 130), (112, 255, 255))   # light blue digit (dimmer under the end overlay)


def _load_templates() -> list[tuple[int, np.ndarray]]:
    global _templates
    if _templates is None:
        _templates = []
        for p in sorted(DIGITS_DIR.glob("*.png")):          # file name: <digit>_<anything>.png
            g = cv2.imread(str(p), cv2.IMREAD_GRAYSCALE)
            if g is not None and p.stem[:1].isdigit():
                _templates.append((int(p.stem[0]), g.astype(np.float32) / 255.0))
    return _templates


def match_digit(mask: np.ndarray) -> Optional[int]:
    """Digit whose template matches a binary mask clearly; None when nothing known matches
    (for instance a digit we have no template for)."""
    g = _glyph(mask)
    tpls = _load_templates()
    if g is None or not tpls:
        return None
    best: dict[int, float] = {}
    for d, t in tpls:
        c = float(cv2.matchTemplate(g, t, cv2.TM_CCOEFF_NORMED)[0, 0])
        best[d] = max(best.get(d, -1.0), c)
    ranked = sorted(best.items(), key=lambda kv: -kv[1])
    top = ranked[0]
    second = ranked[1][1] if len(ranked) > 1 else -1.0
    return top[0] if top[1] >= MIN_DIGIT_CORR and top[1] - second >= MIN_DIGIT_MARGIN else None


def score_digits(img: np.ndarray, cfg: dict[str, Any]) -> dict[str, Optional[int]]:
    """Right-hand score badges: {"enemy": digit or None, "you": digit or None}. Unknown digits read as None."""
    out: dict[str, Optional[int]] = {"enemy": None, "you": None}
    if img is None or img.size == 0:
        return out
    r, f = _cfg(cfg), _Frame(img, cfg)
    for side in out:
        out[side] = match_digit(_digit_mask(f.crop(r["score_" + side]), side))
    return out


def end_screen(img: np.ndarray, cfg: dict[str, Any]) -> Optional[dict[str, int]]:
    """Crowns {"you": n, "enemy": n} from the settled VS screen, or None unless both ribbons and all six slots are clear."""
    if img is None or img.size == 0:
        return None
    r, f = _cfg(cfg), _Frame(img, cfg)
    if f.px("pink", (60, 239, 470, 297)) < r["end_ribbon_px"] or f.px("blue", (60, 492, 470, 550)) < r["end_ribbon_px"]:
        return None
    out = {}
    for side, yy, band in (("enemy", r["end_enemy_y"], "pink"), ("you", r["end_you_y"], "blue")):
        lit = 0
        for cx in X_CENTERS:
            box = (cx - r["end_half_w"], yy[0], cx + r["end_half_w"], yy[1])
            gold, cushion = f.px("gold", box), f.px(band, box)
            if gold >= r["end_lit_px"] and cushion <= r["end_lit_max_cushion"]:
                lit += 1
            elif not (cushion >= r["end_cushion_px"] and gold <= r["end_unlit_max_gold"]):
                return None                                # slot neither clearly lit nor clearly empty
        out[side] = lit
    return out


def read_banner(img: np.ndarray, cfg: dict[str, Any]) -> dict[str, Any]:
    """Everything this frame says about the crowns: kind ("end" / "popup" / None), you, enemy (counts or None),
    score_you / score_enemy (digits or None)."""
    res: dict[str, Any] = {"kind": None, "you": None, "enemy": None, "score_you": None, "score_enemy": None}
    if img is None or img.size == 0:
        return res
    end = end_screen(img, cfg)
    if end is not None:
        res.update(kind="end", you=end["you"], enemy=end["enemy"])
        return res
    you, enemy = you_crowns(img, cfg), enemy_crowns(img, cfg)
    s = score_digits(img, cfg)
    res.update(you=you, enemy=enemy, score_you=s["you"], score_enemy=s["enemy"])
    if you or enemy:
        res["kind"] = "popup"
    return res
