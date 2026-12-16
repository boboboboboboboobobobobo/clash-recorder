"""Owned-card collection: schema, persistence, and a reader for the Cards > Collection screen.

Persistence is compatible with data/account_levels.json: the file keeps its "levels" map
({card name: level}) and every other key; this module adds an optional "collection" map
({name: {level, have, need, unlocked}}), "arena" and "gold".  Nothing is written unless
save_account() is called.

Reader (read_screen): works on a screenshot of the collection grid (or the Battle Deck grid, same tiles)
of any size with the game's 524x868 aspect (the Google Play Games window captured whole, as in
state/menu.png 730x1200, or the 524x868 reference frame).  Pipeline per tile:
  1. grid: purple elixir badges (HSV) give the tile origin; column pitch 112 px and row pitch 195.5 px
     (reference px, measured on state/menu.png and state/menu_after.png) complete the grid, so tiles whose
     badge is covered by the card popup are still found by their "Level N" text.
  2. identity: the card art (upper part of the frame) is matched by normalized correlation against labeled
     examples, the same technique as identify.py.  Examples = the live hand-slot crops in exemplars/ plus
     tile crops in data/collection_templates/art/ (Skeletons and Goblin Cage had no exemplar).
  3. level: the digit(s) after "Level" are segmented (Otsu) and matched to glyph templates in
     data/collection_templates/level/.  Only the digits seen so far have templates (1, 3, 4, 5).
  4. counts "have/need": white glyphs on the progress bar, templates in data/collection_templates/count/
     (digits 0 1 2 4 5 6 7 and the slash exist; 3 8 9 do not).
  5. cross-check/fallback: the "need" number identifies the level once the rarity is known
     (unlocks.json upgrade table: Rare needs 2 at level 3, 4 at level 4, 10 at level 5...), so a level whose digit
     has no template can still be inferred from the count.  A conflict is reported, never hidden.
Anything that cannot be read is None with a note.  See tests/test_collection.py for measured accuracy.
Not covered: scrolled "Not found" (locked) cards -- no screenshot of that section exists in this folder, so the
"unlocked" flag there is an unverified guess (a tile with a badge but no "Level" text).
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
ACCOUNT_PATH = ROOT / "data" / "account_levels.json"
UNLOCKS_PATH = ROOT / "data" / "unlocks.json"
TEMPLATE_DIR = ROOT / "data" / "collection_templates"
EXEMPLAR_DIR = ROOT / "exemplars"
REF_W, REF_H = 524, 868
COL_PITCH, ROW_PITCH = 112.0, 195.5
COL0_GUESS = 66.0                      # badge x of column 0 on the collection screen
FRAME = (6, 6, 100, 125)               # card frame relative to the badge origin: dx, dy, w, h (reference px)
ART_FRAC = (0.32, 0.08, 0.96, 0.70)    # x0, y0, x1, y1 fractions of the frame used for art matching
ART_MIN_SCORE, ART_MIN_MARGIN = 0.75, 0.15
GLYPH_MIN = 0.62                       # correlation needed to accept a glyph ...
GLYPH_MARGIN = 0.12                    # ... and the lead it must have over the best other glyph
GLYPH_SIZE = (12, 18)

# ----------------------------------------------------------------------------------------------- schema


@dataclass
class OwnedCard:
    name: str
    level: Optional[int] = None
    have: Optional[int] = None      # cards in stock toward the next level
    need: Optional[int] = None      # cards the next level costs
    unlocked: bool = True
    source: str = ""

    def to_json(self) -> dict:
        return {"level": self.level, "have": self.have, "need": self.need, "unlocked": self.unlocked,
                "source": self.source}


@dataclass
class Collection:
    cards: dict = field(default_factory=dict)      # name -> OwnedCard
    arena: Optional[int] = None
    gold: Optional[int] = None
    extra: dict = field(default_factory=dict)      # keys of the account file this module does not own

    def levels(self) -> dict:
        """{name: level} for unlocked cards whose level is known (the account_levels.json "levels" map)."""
        return {n: c.level for n, c in self.cards.items() if c.unlocked and c.level is not None}

    def owned(self) -> list:
        return sorted(n for n, c in self.cards.items() if c.unlocked)

    def set_card(self, name, level=None, have=None, need=None, unlocked=True, source=""):
        old = self.cards.get(name)
        if old is not None:   # keep what a partial update does not know
            level = old.level if level is None else level
            have = old.have if have is None else have
            need = old.need if need is None else need
        self.cards[name] = OwnedCard(name, level, have, need, unlocked, source)

    def merge_readings(self, readings, min_name_score=ART_MIN_SCORE):
        """Fold read_screen() output into the collection (only identified tiles)."""
        n = 0
        for r in readings:
            if r["name"] is None:
                continue
            self.set_card(r["name"], r["level"], r["have"], r["need"], r["unlocked"], "screen")
            n += 1
        return n

    def to_account_json(self) -> dict:
        doc = dict(self.extra)
        doc["levels"] = self.levels()
        doc["collection"] = {n: c.to_json() for n, c in sorted(self.cards.items())}
        if self.arena is not None:
            doc["arena"] = self.arena
        if self.gold is not None:
            doc["gold"] = self.gold
        return doc

    @classmethod
    def from_account_json(cls, doc: dict) -> "Collection":
        col = cls()
        known = {"levels", "collection", "arena", "gold"}
        col.extra = {k: v for k, v in doc.items() if k not in known}
        for n, lv in (doc.get("levels") or {}).items():
            col.cards[n] = OwnedCard(n, int(lv), source="account_levels")
        for n, d in (doc.get("collection") or {}).items():
            c = col.cards.get(n) or OwnedCard(n)
            c.level = d.get("level", c.level)
            c.have, c.need = d.get("have"), d.get("need")
            c.unlocked = bool(d.get("unlocked", True))
            c.source = d.get("source", c.source)
            col.cards[n] = c
        col.arena, col.gold = doc.get("arena"), doc.get("gold")
        return col


def load_account(path=None) -> Collection:
    with open(path or ACCOUNT_PATH, encoding="utf-8") as f:
        return Collection.from_account_json(json.load(f))


def save_account(col: Collection, path=None) -> None:
    with open(path or ACCOUNT_PATH, "w", encoding="utf-8") as f:
        json.dump(col.to_account_json(), f, indent=1)


# ------------------------------------------------------------------------------------- unlock knowledge

_UNLOCKS = {}


def unlocks(path=None) -> dict:
    key = str(path or UNLOCKS_PATH)
    if key not in _UNLOCKS:
        with open(path or UNLOCKS_PATH, encoding="utf-8") as f:
            _UNLOCKS[key] = json.load(f)
    return _UNLOCKS[key]


def arena_for_trophies(trophies: int) -> int:
    """Arena number (1..21 in the 2023 table) whose minimum is the largest one <= trophies."""
    best = 1
    for a in unlocks()["arenas"]:
        if a["arena"] >= 1 and a["trophies_min"] is not None and a["trophies_min"] <= trophies:
            best = a["arena"]
    return best


def unlock_arena(name: str) -> Optional[int]:
    c = unlocks()["cards"].get(name)
    return None if c is None else c["arena"]


def cards_available_in_arena(arena: int) -> list:
    """Cards whose unlock arena is <= arena (2023 data), sorted by (arena, name)."""
    cs = [(c["arena"], n) for n, c in unlocks()["cards"].items() if c["arena"] <= arena]
    return [n for _, n in sorted(cs)]


def upgrade_step(name: str, level: int) -> Optional[dict]:
    """{"need": cards, "gold": gold} to go from `level` to level+1, or None when unknown / past the table."""
    c = unlocks()["cards"].get(name)
    if c is None:
        return None
    t = unlocks()["upgrade_tables"][c["rarity"]]
    i = level - t["first_level"]
    if i < 0 or i >= len(t["cards_to_next"]):
        return None
    return {"need": t["cards_to_next"][i], "gold": t["gold_to_next"][i]}


def level_from_need(name: str, need: int) -> Optional[int]:
    """Level at which the next upgrade costs `need` cards (None when the rarity table has none / not unique)."""
    c = unlocks()["cards"].get(name)
    if c is None:
        return None
    t = unlocks()["upgrade_tables"][c["rarity"]]
    hits = [t["first_level"] + i for i, v in enumerate(t["cards_to_next"]) if v == need]
    return hits[0] if len(hits) == 1 else None


# ------------------------------------------------------------------------------------------- screen reader


def _scale(img):
    H, W = img.shape[:2]
    return W / REF_W, H / REF_H


def _crop(img, x0, y0, x1, y1):
    """Crop in reference px (floats) from an image of any size."""
    sx, sy = _scale(img)
    H, W = img.shape[:2]
    a, b = max(0, int(round(x0 * sx))), max(0, int(round(y0 * sy)))
    c, d = min(W, int(round(x1 * sx))), min(H, int(round(y1 * sy)))
    return img[b:d, a:c]


def find_cells(img) -> list:
    """Tile origins [(row, col, bx, by, badge_area)] on a collection/deck grid; [] if no grid is found.

    badge_area is 0 when no badge was found (tile located from the grid only)."""
    small = cv2.resize(img, (REF_W, REF_H), interpolation=cv2.INTER_AREA)
    m = cv2.inRange(cv2.cvtColor(small, cv2.COLOR_BGR2HSV), (135, 120, 120), (165, 255, 255))
    n, _, st, _ = cv2.connectedComponentsWithStats(m)
    comps = [tuple(int(v) for v in st[i]) for i in range(1, n) if st[i][4] >= 100]
    full = [(x, y) for x, y, w, h, a in comps if 300 <= a <= 700 and 20 <= w <= 30 and 150 < y < 780]
    if len(full) < 2:
        return []
    c0 = float(np.median([x - COL_PITCH * round((x - COL0_GUESS) / COL_PITCH) for x, _ in full]))
    ys = sorted(y for _, y in full)
    r_anchor = ys[0]
    r0 = float(np.median([y - ROW_PITCH * round((y - r_anchor) / ROW_PITCH) for y in ys]))
    cells = []
    row = int(np.floor((175 - r0) / ROW_PITCH))
    while r0 + row * ROW_PITCH + 127 <= 790:
        by = r0 + row * ROW_PITCH
        if by >= 175:
            for col in range(4):
                bx = c0 + col * COL_PITCH
                area = 0
                for x, y, w, h, a in comps:
                    if abs(x - bx) <= 8 and abs(y - by) <= 8:
                        area = max(area, a)
                cells.append([row, col, bx, by, area])
        row += 1
    # rows start at the first row that shows anything; keep rows 0.. relative to the topmost kept row
    return [tuple(c) for c in cells]


def _components(mask, min_area):
    n, _, st, _ = cv2.connectedComponentsWithStats(mask)
    comps = [tuple(int(v) for v in st[i]) for i in range(1, n) if st[i][4] >= min_area]
    return sorted(comps, key=lambda t: t[0])


def _glyph_vec(mask, box):
    x, y, w, h, _ = box
    g = cv2.resize(mask[y:y + h, x:x + w], GLYPH_SIZE, interpolation=cv2.INTER_AREA).astype(np.float32)
    return g


def _level_glyphs(img, bx, by):
    """(mask, boxes of the level digit glyphs) for a tile, or (None, []).

    Only the right-hand end of the "Level N" text is analysed: segmenting the whole word merged letters on
    tiles whose art is bright behind the band (Minions, Skeletons on state/menu.png)."""
    sx, sy = _scale(img)
    wide = _crop(img, bx + 74, by + 106, bx + 100, by + 127)
    tight = _crop(img, bx + 74, by + 110, bx + 100, by + 122)
    if wide.size == 0 or tight.size == 0:
        return None, []
    # the threshold comes from the rows that only hold text and band (Otsu on the wide band merged the dark
    # art above it into the "text" on orange bands); the mask is cut from the wider band so glyphs are whole
    t, _ = cv2.threshold(cv2.cvtColor(tight, cv2.COLOR_BGR2GRAY), 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    b = (cv2.cvtColor(wide, cv2.COLOR_BGR2GRAY) > t).astype(np.uint8) * 255
    min_h = 0.5 * wide.shape[0]
    comps = [c for c in _components(b, max(4, int(6 * sx * sy))) if c[3] >= min_h and c[2] < wide.shape[1] * 0.6]
    return b, (comps if 1 <= len(comps) <= 2 else [])


def _count_glyphs(img, bx, by):
    sx, sy = _scale(img)
    cr = _crop(img, bx + 38, by + 137, bx + 90, by + 160)
    if cr.size == 0:
        return None, []
    mn = cr.min(axis=2)
    thr = float(np.clip(0.82 * np.percentile(mn, 99), 140, 200))   # white text; adapts to blur at smaller scales
    mask = (mn > thr).astype(np.uint8) * 255
    return mask, _components(mask, max(4, int(6 * sx * sy)))


class Glyphs:
    """Digit/slash templates loaded from data/collection_templates/<kind>/<label>__<n>.png."""

    def __init__(self, kind, root=None):
        self.items = []
        d = Path(root or TEMPLATE_DIR) / kind
        if d.exists():
            for f in sorted(d.glob("*.png")):
                im = cv2.imread(str(f), cv2.IMREAD_GRAYSCALE)
                if im is not None:
                    self.items.append((f.name.split("__")[0], im.astype(np.float32), f.stem.split("__")[1]))

    def classify(self, mask, box, exclude=None):
        """(label or None, best score, second-best other label score); `exclude` drops templates cut from
        that source card (leave-one-out accuracy tests)."""
        v = _glyph_vec(mask, box)
        if v.std() < 1e-3:
            return None, 0.0, 0.0
        best = {}
        for lab, t, tag in self.items:
            if exclude is not None and tag == exclude:
                continue
            s = float(cv2.matchTemplate(v, t, cv2.TM_CCOEFF_NORMED)[0, 0])
            if s > best.get(lab, -1.0):
                best[lab] = s
        if not best:
            return None, 0.0, 0.0
        rank = sorted(best.items(), key=lambda kv: -kv[1])
        sec = rank[1][1] if len(rank) > 1 else -1.0
        top = rank[0]
        ok = top[1] >= GLYPH_MIN and top[1] - sec >= GLYPH_MARGIN
        return (top[0] if ok else None), top[1], sec


_LIB = {}


def _lib(kind):
    if kind not in _LIB:
        _LIB[kind] = Glyphs(kind)
    return _LIB[kind]


def read_level(img, bx, by, glyphs=None):
    """(level or None, min score). None when a glyph has no template or the text is not found."""
    glyphs = glyphs or _lib("level")
    mask, comps = _level_glyphs(img, bx, by)
    if not comps:
        return None, 0.0
    digs, worst = "", 1.0
    for box in comps:
        lab, s, _ = glyphs.classify(mask, box)
        worst = min(worst, s)
        if lab is None or not lab.isdigit():
            return None, worst
        digs += lab
    return int(digs), worst


def read_counts(img, bx, by, glyphs=None):
    """((have, need) or None, min score)."""
    glyphs = glyphs or _lib("count")
    mask, comps = _count_glyphs(img, bx, by)
    if not comps or len(comps) > 9:
        return None, 0.0
    text, worst = "", 1.0
    for box in comps:
        lab, s, _ = glyphs.classify(mask, box)
        worst = min(worst, s)
        if lab is None:
            return None, worst
        text += "/" if lab == "slash" else lab
    m = re.fullmatch(r"(\d+)/(\d+)", text)
    return ((int(m.group(1)), int(m.group(2))) if m else None), worst


def _upgradable(img, bx, by) -> bool:
    """Green progress bar = the card can be upgraded now."""
    cr = _crop(img, bx + 30, by + 142, bx + 98, by + 156)
    if cr.size == 0:
        return False
    hsv = cv2.cvtColor(cr, cv2.COLOR_BGR2HSV)
    green = cv2.inRange(hsv, (45, 120, 120), (80, 255, 255))
    return float((green > 0).mean()) > 0.25


def _art_feat(frame):
    h, w = frame.shape[:2]
    c = frame[int(h * ART_FRAC[1]):int(h * ART_FRAC[3]), int(w * ART_FRAC[0]):int(w * ART_FRAC[2])]
    g = cv2.GaussianBlur(cv2.cvtColor(c, cv2.COLOR_BGR2GRAY), (3, 3), 0)
    return cv2.resize(g, (40, 50), interpolation=cv2.INTER_AREA).astype(np.float32)


class ArtLibrary:
    def __init__(self, exemplars=None, templates=None):
        self.items = []
        ex = Path(exemplars or EXEMPLAR_DIR)
        if ex.exists():
            for d in sorted(p for p in ex.iterdir() if p.is_dir() and not p.name.startswith("_")):
                for f in sorted(d.glob("*.png")):
                    im = cv2.imread(str(f))
                    if im is not None:
                        self.items.append((d.name, _art_feat(im)))
        tp = Path(templates or TEMPLATE_DIR) / "art"
        if tp.exists():
            for f in sorted(tp.glob("*.png")):
                im = cv2.imread(str(f))
                if im is not None:
                    self.items.append((f.stem.split("__")[0], _art_feat(im)))

    def identify(self, frame):
        """(name or None, best score, runner-up (name, score))."""
        s = _art_feat(frame)
        best = {}
        for name, f in self.items:
            v = float(cv2.matchTemplate(s, f[3:-3, 3:-3], cv2.TM_CCOEFF_NORMED).max())
            if v > best.get(name, -1.0):
                best[name] = v
        if not best:
            return None, 0.0, (None, 0.0)
        rank = sorted(best.items(), key=lambda kv: -kv[1])
        top = rank[0]
        sec = rank[1] if len(rank) > 1 else (None, -1.0)
        ok = top[1] >= ART_MIN_SCORE and top[1] - sec[1] >= ART_MIN_MARGIN
        return (top[0] if ok else None), top[1], sec


_ART = {}


def tile_frame(img, bx, by):
    """The card frame of a tile resized to 79x100 (the size of exemplars/ crops)."""
    dx, dy, w, h = FRAME
    fr = _crop(img, bx + dx, by + dy, bx + dx + w, by + dy + h)
    return cv2.resize(fr, (79, 100), interpolation=cv2.INTER_AREA)


def read_screen(img, art: Optional[ArtLibrary] = None) -> list:
    """Read every tile on a collection (or Battle Deck) screenshot.

    Returns one dict per tile found: row, col, name (or None), name_score, level, level_source
    ("digit" | "count" | None), have, need, upgradable, unlocked, notes (list of strings)."""
    if art is None:
        if "lib" not in _ART:
            _ART["lib"] = ArtLibrary()
        art = _ART["lib"]
    out = []
    for row, col, bx, by, area in find_cells(img):
        notes = []
        lvl, lscore = read_level(img, bx, by)
        _, comps = _level_glyphs(img, bx, by)
        has_text = bool(comps)
        if area == 0 and not has_text:
            continue                       # empty grid slot
        if 0 < area < 300:
            notes.append("badge partly covered (popup?)")
        counts, cscore = read_counts(img, bx, by)
        name, nscore, second = art.identify(tile_frame(img, bx, by))
        if name is None:
            notes.append("art not identified (best %.2f, runner-up %s %.2f)" % (nscore, second[0], second[1]))
        have = need = None
        if counts:
            have, need = counts
        else:
            notes.append("counts not read")
        source = "digit" if lvl is not None else None
        if lvl is None and has_text:
            notes.append("level digit has no template")
        if name and need is not None:
            lv_c = level_from_need(name, need)
            if lvl is None and lv_c is not None:
                lvl, source = lv_c, "count"
            elif lvl is not None and lv_c is not None and lv_c != lvl:
                notes.append("CONFLICT: digit says level %d, need=%d means level %d" % (lvl, need, lv_c))
        out.append({"row": row, "col": col, "name": name, "name_score": round(nscore, 3), "level": lvl,
                    "level_source": source, "have": have, "need": need, "upgradable": _upgradable(img, bx, by),
                    "unlocked": has_text, "notes": notes})
    return out


# ------------------------------------------------------------------------------------- collection page, 2026-12 layout

# The page now has a "Boosted" and a "Found" section with their own row phase and wider columns (tonight's scan, 2026-12-15): tiles are
# located one by one from their elixir badge instead of from one grid, and named with the official art in data/card_art.
PAGE_COLS = (9, 135, 260, 386)         # badge x of the four columns, reference px
CARD_ART_DIR = ROOT / "data" / "card_art"
PAGE_ART_MIN, PAGE_ART_MARGIN = 0.50, 0.02
_PAGE_ART: dict = {}


def _page_art() -> dict:
    """{card name: [tile-sized art patches at three scales]} for every card the project knows and has art for."""
    if not _PAGE_ART:
        known = {c["key"]: c["name"] for c in json.loads((ROOT / "data" / "cards_all.json").read_text(encoding="utf-8"))["cards"]}
        for f in sorted(CARD_ART_DIR.glob("*.png")):
            name = known.get(f.stem)
            a = cv2.imread(str(f), cv2.IMREAD_UNCHANGED)
            if name is None or a is None or a.ndim != 3:
                continue
            if a.shape[2] == 4:
                a = (a[:, :, :3] * (a[:, :, 3:] / 255.0)).astype(np.uint8)
            out = []
            for w in (100, 106, 112):
                h = int(a.shape[0] * w / a.shape[1])
                r = cv2.resize(a, (w, h), interpolation=cv2.INTER_AREA)
                out.append(r[int(.22 * h):int(.66 * h), int(.22 * w):int(.80 * w)])
            _PAGE_ART[name] = out
    return _PAGE_ART


def name_tile(tile) -> tuple:
    """(card or None, score, runner-up score) of one collection tile (118 x 114 reference px from its badge)."""
    rank = sorted(((max(float(cv2.matchTemplate(tile, t, cv2.TM_CCOEFF_NORMED).max()) for t in ts), n) for n, ts in _page_art().items()),
                  reverse=True)
    (v, n), (v2, _) = rank[0], rank[1]
    return (n if v >= PAGE_ART_MIN and v - v2 >= PAGE_ART_MARGIN else None), v, v2


def _text_glyphs(img, x0, y0, x1, y1, frac) -> tuple:
    """(mask, glyph boxes left to right) of bright text in a box, enlarged 4x so neighbouring digits separate."""
    cr = cv2.resize(img[y0:y1, x0:x1], None, fx=4, fy=4, interpolation=cv2.INTER_CUBIC)
    g = cr.min(axis=2) if frac is None else cv2.cvtColor(cr, cv2.COLOR_BGR2GRAY)
    thr = 170.0 if frac is None else frac * float(np.percentile(g, 98.5))
    mask = (g > thr).astype(np.uint8) * 255
    out = []
    for x, y, w, h, a in _components(mask, 60):
        if not 26 <= h <= 52:
            continue
        # touching digits ("00", "29"): cut at the thinnest columns near the expected digit borders
        n = 1 if w <= 48 else int(round(w / 36.0))
        ink = (mask[y:y + h, x:x + w] > 0).sum(axis=0)
        cuts = [0] + [int(k * w / n) - 6 + int(np.argmin(ink[int(k * w / n) - 6:int(k * w / n) + 7])) for k in range(1, n)] + [w]
        out += [(x + c0, y, c1 - c0, h, a) for c0, c1 in zip(cuts, cuts[1:])]
    return mask, out


def _read_glyphs(mask, comps) -> str:
    text = ""
    for box in comps:
        v, best = _glyph_vec(mask, box), {}
        for lab, t, _ in _lib("page").items:
            # the aspect ratio tells 1 from 7 and / after both were stretched to one glyph size
            k = float(cv2.matchTemplate(v, t, cv2.TM_CCOEFF_NORMED)[0, 0])
            best[lab] = max(best.get(lab, -1.0), k)
        if not best:
            return ""
        lab = max(best, key=best.get)
        if best[lab] < GLYPH_MIN:
            return ""
        text += "/" if lab == "slash" else lab
    return text


def page_level(img, x, y) -> Optional[int]:
    """The number of the "Level N" band; its word is skipped by the gap in front of the number."""
    mask, comps = _text_glyphs(img, x + 22, y + 106, x + 102, y + 126, 0.84)
    if len(comps) < 2:
        return None
    digits = [comps[-1]]
    if len(comps) >= 2 and digits[0][0] - (comps[-2][0] + comps[-2][2]) < 12 and comps[-2][0] > 200:
        digits.insert(0, comps[-2])
    t = _read_glyphs(mask, digits)
    return int(t) if t.isdigit() else None


def page_counts(img, x, y) -> Optional[tuple]:
    mask, comps = _text_glyphs(img, x + 34, y + 139, x + 114, y + 160, None)
    m = re.fullmatch(r"(\d+)/(\d+)", _read_glyphs(mask, comps)) if 3 <= len(comps) <= 10 else None
    return (int(m.group(1)), int(m.group(2))) if m else None


def page_tiles(img) -> list:
    """Badge origins (column, x, y) of the owned tiles wholly visible on a collection page (reference size image)."""
    m = cv2.inRange(cv2.cvtColor(img, cv2.COLOR_BGR2HSV), (135, 120, 120), (165, 255, 255))
    n, _, st, _ = cv2.connectedComponentsWithStats(m)
    hits = [(int(x), int(y)) for x, y, w, h, a in st[1:] if 300 <= a <= 700 and 26 <= w <= 34 and 28 <= h <= 36
            and min(abs(x - c) for c in PAGE_COLS) <= 5]
    rows: list = []
    for _, y in sorted(hits, key=lambda t: t[1]):
        if not rows or y - rows[-1] > 20:
            rows.append(y)
    # a badge can melt into pink art behind it (Electro Spirit): every column of a found row is a tile if its band carries level text
    return [(c, x, y) for y in rows if 75 <= y <= 640 for c, x in enumerate(PAGE_COLS)]


def read_page(img) -> list:
    """Every owned tile of one collection page: [{name, name_score, level, have, need, unlocked, row, col}]."""
    img = cv2.resize(img, (REF_W, REF_H), interpolation=cv2.INTER_AREA) if img.shape[:2] != (REF_H, REF_W) else img
    out = []
    for c, x, y in page_tiles(img):
        level, counts = page_level(img, x, y), page_counts(img, x, y)
        if level is None and counts is None:
            continue                       # empty slot at the end of a section
        name, v, v2 = name_tile(img[max(0, y - 2):y + 112, x:x + 118])
        have, need = counts or (None, None)
        out.append({"row": y, "col": c, "name": name, "name_score": round(v, 3), "level": level, "have": have, "need": need,
                    "unlocked": True})
    return out


# ------------------------------------------------------------------------------------- template building

# Labeled cells of state/menu.png (Collection screen, scrolled to the Found section; the Goblin Cage popup
# covers the cage bar and part of two neighbours).  (row, col): (card, level, "have/need" or None).
MENU_PNG_LABELS = {
    (0, 0): ("Arrows", 1, "1/2"), (0, 1): ("Skeletons", 1, "50/2"), (0, 2): ("Minions", 3, "1/10"),
    (0, 3): ("Fireball", 3, "1/2"), (1, 0): ("Giant", 3, "1/2"), (1, 1): ("Goblin Cage", 3, None),
    (1, 2): ("Musketeer", 4, "1/4"), (1, 3): ("Spear Goblins", 4, "6/20"), (2, 0): ("Knight", 4, "17/20"),
    (2, 1): ("Archers", 5, "10/50"), (2, 2): ("Mini P.E.K.K.A", 5, "6/10"),
}
ART_TEMPLATE_CARDS = ("Skeletons", "Goblin Cage")   # no hand-slot exemplar exists for these


def build_templates(img, labels=None, out_dir=None) -> dict:
    """Write glyph and art templates from a labeled screenshot (default: state/menu.png + MENU_PNG_LABELS)."""
    labels = labels or MENU_PNG_LABELS
    root = Path(out_dir or TEMPLATE_DIR)
    stats = {"level": 0, "count": 0, "art": 0, "skipped": []}
    cells = {(r, c): (bx, by) for r, c, bx, by, _ in find_cells(img)}
    for key, (name, level, counts) in labels.items():
        if key not in cells:
            stats["skipped"].append((key, "no cell"))
            continue
        bx, by = cells[key]
        mask, comps = _level_glyphs(img, bx, by)
        digs = str(level)
        if len(comps) == len(digs):
            for d, box in zip(digs, comps):
                _save_glyph(root / "level", d, mask, box, name)
                stats["level"] += 1
        else:
            stats["skipped"].append((key, "level comps %d != %d" % (len(comps), len(digs))))
        if counts:
            mask, comps = _count_glyphs(img, bx, by)
            labs = ["slash" if ch == "/" else ch for ch in counts]
            if len(comps) == len(labs):
                for lab, box in zip(labs, comps):
                    _save_glyph(root / "count", lab, mask, box, name)
                    stats["count"] += 1
            else:
                stats["skipped"].append((key, "count comps %d != %d" % (len(comps), len(labs))))
        if name in ART_TEMPLATE_CARDS:
            (root / "art").mkdir(parents=True, exist_ok=True)
            cv2.imwrite(str(root / "art" / ("%s__collection.png" % name)), tile_frame(img, bx, by))
            stats["art"] += 1
    _LIB.clear()
    _ART.clear()
    return stats


def _save_glyph(d: Path, label, mask, box, tag):
    d.mkdir(parents=True, exist_ok=True)
    g = np.clip(_glyph_vec(mask, box), 0, 255).astype(np.uint8)
    tag = re.sub(r"[^A-Za-z0-9]", "", tag)
    cv2.imwrite(str(d / ("%s__%s.png" % (label, tag))), g)


def main(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser(description="Read the collection screen / manage the account file")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("read")
    r.add_argument("image")
    b = sub.add_parser("build-templates")
    b.add_argument("--image", default=str(ROOT / "state" / "menu.png"))
    a = ap.parse_args(argv)
    if a.cmd == "build-templates":
        print(build_templates(cv2.imread(a.image)))
        return 0
    img = cv2.imread(a.image)
    if img is None:
        print("cannot read", a.image)
        return 2
    for t in read_screen(img):
        print(json.dumps(t))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
