"""Triple Draft flow: shared game lock, draft-pick-screen reader and the 8-pick loop.

What is VERIFIED (live, 2026-11-26): nothing about the draft screen itself. This account (564 trophies, below Arena 3) has no
Triple Draft entry: Game Modes lists Trophy Road, Merge Tactics, Ranked (locked), Classic 1v1, Classic 2v2 and three locked
challenges incl. "C.H.A.O.S Mega Draft Challenge" (unlocks at Arena 3). The user enters the mode by hand, so this module only WAITS
for a pick screen. The layout of that screen is therefore an ASSUMPTION (`find_offers`): three offered cards in a row, each with
a magenta elixir drop; boxes are derived from the drop positions and can be overridden by data/screens_draft/layout.json
({"offers": [[x0,y0,x1,y1] x3]} in 524x868 reference px). Every frame that is not a known screen is saved to
data/screens_draft/frames/ so the real layout and exemplars can be added.

Round 7 (2026-11-26, from the two real drafts): between rounds the 'Choose Your Card' title stays over an EMPTY arena for ~2 s;
the runner used to count that as a pick and tap the middle, which picked the NEXT round's middle card blind (half of each deck).
find_offers now needs the three cards' elixir drops. The 'Opponent Chooses From' row (REAL_OPP_BOXES) is read and passed to the
picker; with no card named, blind_choice takes a card by the cost read from its drop (notes/draft_learning.md).

Card names: crops are matched (normalised correlation on the art, identify._ncc) against exemplars in
data/screens_draft/cards/<Card Name>[__variant].png. Unidentified crops are saved to cards/_unknown/ and logged; name one with
`python tools/draft_mode.py name CROP.png "Card Name"`.

Safety: shared lock state/game_lock (O_EXCL, stale after 10 min, shared with the deck/upgrade tools); F9 kills; the only clicks
are on offered cards; a tap whose box holds a gem icon is refused; the window must be in front, uncovered and unmoved right
before each click.
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Any, Callable, Optional

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
LOCK_PATH = ROOT / "state" / "game_lock"
LOCK_STALE_S = 600.0

DRAFT_DIR = ROOT / "data" / "screens_draft"
CARDS_DIR = DRAFT_DIR / "cards"
FRAMES_DIR = DRAFT_DIR / "frames"
LAYOUT_PATH = DRAFT_DIR / "layout.json"
DRAFT_EXTRA_PATH = ROOT / "data" / "draft_extra.json"
LOG_PATH = ROOT / "state" / "draft_log.jsonl"
UNKNOWN_PATH = ROOT / "state" / "draft_unknown_cards.json"
REF_W, REF_H = 524, 868
VK_F9 = 0x78
# Cards the advisor (advise.py) has rules for: our 11 (notes/agent_brief.md). Anything else drafted is logged as unknown.
ADVISOR_CARDS = ("Giant", "Mini P.E.K.K.A", "Musketeer", "Knight", "Archers", "Arrows", "Minions", "Spear Goblins",
                 "Skeletons", "Fireball", "Goblin Cage")
PICKS = 8
DRAFT_DECK_PATH = ROOT / "state" / "draft_deck.json"     # the finished deck for the advisor (advise.draft_inputs reads it)
# 2026-11-27: the runner taps only the VERIFIED real pick screen ('Choose Your Card' title template + the three cards' elixir drops). The older
# drop-row fallback (find_offers without the title) is still used by the synthetic tests and by layout.json setups: pass require_real=False.
REQUIRE_REAL_SCREEN = True
BLIND_WAIT_S = 3.0        # no offered card named: keep re-reading this long (the art may still be sliding in) before the cost fallback
COMPLETE_GRACE_S = 90.0   # 8 picks done and no battle seen for this long: finish cleanly instead of waiting for the 10 min timeout
MATCH_MIN = 0.55          # art correlation needed to name a card
MATCH_MARGIN = 0.04       # best must beat the runner-up by this much
ART_SIZE = (48, 60)


# ---------------------------------------------------------------- lock
class LockBusy(RuntimeError):
    pass


def acquire_lock(owner: str, path: Path = LOCK_PATH, stale_s: float = LOCK_STALE_S, now: Optional[float] = None) -> Path:
    """Exclusive lock file (os.open O_EXCL). A lock older than stale_s (mtime) is taken over. Raises LockBusy."""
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
                continue            # vanished between the two calls: retry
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
    """Refresh the lock's mtime so a long session is not treated as stale."""
    try:
        os.utime(str(path), None)
    except OSError:
        pass


def release_lock(path: Path = LOCK_PATH) -> None:
    try:
        path.unlink()
    except OSError:
        pass


def _norm(s: str) -> str:
    return "".join(ch for ch in str(s).lower() if ch.isalnum())


# ---------------------------------------------------------------- offered-card detection
def _ref(img: np.ndarray) -> np.ndarray:
    if (img.shape[1], img.shape[0]) == (REF_W, REF_H):
        return img
    return cv2.resize(img, (REF_W, REF_H), interpolation=cv2.INTER_AREA)


def _drops(ref: np.ndarray, cfg: dict) -> list:
    """Magenta elixir-drop blobs (x, y, w, h) in the card area of a reference-size frame."""
    el = cfg["elixir_bar"]
    hsv = cv2.cvtColor(ref, cv2.COLOR_BGR2HSV)
    m = (cv2.inRange(hsv, tuple(el["hsv_lo"]), tuple(el["hsv_hi"])) > 0).astype(np.uint8)
    m[:140] = 0
    m[790:] = 0
    n, _l, st, _c = cv2.connectedComponentsWithStats(m, connectivity=8)
    out = []
    for k in range(1, n):
        x, y, w, h, a = (int(v) for v in st[k])
        if 120 <= a <= 2500 and 0.6 <= w / max(1, h) <= 1.4 and a / float(w * h) >= 0.35:
            out.append((x, y, w, h))
    return out


# A REAL Triple Draft pick screen (seen live 2026-11-26): the 'Choose Your Card' title above three big cards whose elixir drops
# sit at the bottom centre of each card. Detected by the title text template; card boxes are fixed in reference px (measured
# on that frame, 650x1200 window mapped to 524x868).
TITLE_TEMPLATE_PATH = DRAFT_DIR / "title_choose.png"
REAL_OFFER_BOXES = [(44, 389, 176, 537), (196, 389, 327, 537), (347, 389, 478, 537)]
# 'Opponent Chooses From' row above the title (measured on the 2026-11-26 21:01 frames: x 190-460, y 268-372 window px of a
# 650x1200 window). cardart names these small cards (Dark Prince / Battle Healer / Prince, Giant / Mortar / Royal Giant read right).
REAL_OPP_BOXES = [(153, 194, 219, 269), (229, 194, 295, 269), (305, 194, 371, 269)]
_title_cache: dict = {}


def _has_card(card_bgr: np.ndarray) -> bool:
    """A real offered card shows its magenta elixir drop. Between rounds the game keeps the 'Choose Your Card' title over an
    EMPTY arena for ~2 s (seen 2026-11-26: the runner tapped the middle of it and the tap picked the next round's middle card
    blind: Electro Wizard, Arrows, Mega Minion, Lightning in 21:01; Arrows, Skeletons, Spear Goblins, Rocket in 20:35)."""
    try:
        from . import cardart
        return cardart.find_drop(card_bgr) is not None
    except Exception:
        return True


def real_screen_has_cards(ref: np.ndarray, boxes: list, need: int = 3) -> bool:
    return sum(1 for b in boxes if _has_card(ref[b[1]:b[3], b[0]:b[2]])) >= need


def _find_real_pick_screen(ref: np.ndarray) -> Optional[list]:
    if "t" not in _title_cache:
        _title_cache["t"] = cv2.imread(str(TITLE_TEMPLATE_PATH)) if TITLE_TEMPLATE_PATH.exists() else None
    t = _title_cache["t"]
    if t is None:
        return None
    res = cv2.matchTemplate(ref, t, cv2.TM_CCOEFF_NORMED)
    _mn, mx, _a, loc = cv2.minMaxLoc(res)
    if mx < 0.72 or abs(loc[0] - 118) > 40 or abs(loc[1] - 330) > 40:
        return None
    dx, dy = loc[0] - 118, loc[1] - 330        # follow a small shift of the whole screen
    return [(x0 + dx, y0 + dy, x1 + dx, y1 + dy) for (x0, y0, x1, y1) in REAL_OFFER_BOXES]



def find_offers(img: np.ndarray, cfg: dict) -> Optional[list]:
    """The 3 offered cards as reference-px boxes [(x0, y0, x1, y1)] x3, left to right, or None.

    layout.json wins when present (its boxes still need a magenta drop inside each to count as a pick screen).
    Otherwise: three similar magenta elixir drops in one row with even spacing >= 90 px are the cards' top-left corners;
    the row with the widest spacing is ours (an opponent preview row, if any, is smaller). UNVERIFIED on a real frame."""
    ref = _ref(img)
    real = _find_real_pick_screen(ref)
    if real is not None:
        # the title also shows over the empty arena between rounds: only a screen with the 3 cards' drops is a pick screen
        return real if real_screen_has_cards(ref, real) else None
    drops = _drops(ref, cfg)
    if LAYOUT_PATH.exists():
        try:
            boxes = [tuple(int(v) for v in b) for b in json.loads(LAYOUT_PATH.read_text(encoding="utf-8"))["offers"]]
        except (OSError, ValueError, KeyError):
            boxes = []
        if len(boxes) == 3:
            ok = all(any(b[0] <= d[0] + d[2] / 2 <= b[2] and b[1] <= d[1] + d[3] / 2 <= b[3] for d in drops) for b in boxes)
            return boxes if ok else None
    best = None
    for a in drops:
        row = sorted((d for d in drops if abs(d[1] - a[1]) <= 14), key=lambda d: d[0])
        if len(row) != 3:             # exactly three: the Decks/Collection screens show rows of four cards with drops
            continue
        d0, d1, d2 = row
        g1, g2 = d1[0] - d0[0], d2[0] - d1[0]
        if g1 >= 90 and g2 >= 90 and abs(g1 - g2) <= 0.15 * max(g1, g2) and abs(d0[2] - d2[2]) <= 8:
            if best is None or g1 > best[0]:
                best = (g1, (d0, d1, d2))
    if best is None:
        return None
    gap, ds = best
    w = int(gap * 0.85)
    h = int(w * 1.3)
    boxes = []
    for d in ds:
        x0 = max(0, d[0] - 8)
        y0 = max(0, d[1] - 8)
        boxes.append((x0, y0, min(REF_W, x0 + w), min(REF_H, y0 + h)))
    return boxes


# 2026-12-07: the 'your deck' strip at the bottom of the real pick screen (8 slots, filled left to right as cards are picked). Measured on the
# 2026-12-06 10:59-11:00 frames (626x1203 window -> 524x868 ref): slot i spans x 15+61.9*i .. +58, y 786-850. It names every slot of those
# frames correctly (Zap, Archers, Prince, Wall Breakers, Rocket, Guards, Mini P.E.K.K.A). It is the source of truth for how many picks the
# GAME has registered: it re-syncs a runner restarted mid-draft (11:00:25 run counted pick 7 as 'pick 1' and wrote a 2-card deck) and shows
# whether a tap registered (pick 6 at 11:00:02-11:00:13: three taps, offer unchanged, the old runner gave up after 2 retries).
REAL_STRIP_BOXES = [(int(15 + 61.9 * i), 786, int(15 + 61.9 * i) + 58, 850) for i in range(PICKS)]
STRIP_REACH = 14        # ref px the strip may sit lower: the 650x1200 window (2026-11-27) shows it 12 px below the 626x1203 one


def strip_boxes(img: np.ndarray) -> Optional[list]:
    """Boxes of the 8 deck-strip slots on the verified real pick screen (follows the title shift), else None."""
    from . import cardart
    ref = _ref(img)
    real = _find_real_pick_screen(ref)
    if real is None:
        return None
    dx, dy = real[0][0] - REAL_OFFER_BOXES[0][0], real[0][1] - REAL_OFFER_BOXES[0][1]
    # the first slot's elixir drop ends 7 px above the box bottom on the measured window: follow it down when it sits lower
    x0, y0, x1, y1 = REAL_STRIP_BOXES[0]
    drop = cardart.find_drop(ref[y0 + dy:min(REF_H, y1 + dy + STRIP_REACH), x0 + dx:x1 + dx])
    if drop is not None:
        dy += min(STRIP_REACH, max(0, drop[1] + drop[3] - (y1 - y0 - 7)))
    return [(x0 + dx, y0 + dy, min(REF_W, x1 + dx), min(REF_H, y1 + dy)) for (x0, y0, x1, y1) in REAL_STRIP_BOXES]


def read_strip(img: np.ndarray, matcher: Any, cache: Optional[dict] = None) -> Optional[list]:
    """The drafted cards shown in the deck strip: a list of the FILLED slots (left to right) with the card name or None when a filled slot
    cannot be named; None when this is not the real pick screen. A slot counts as filled when it shows an elixir drop; filled slots must be
    contiguous from the left (else the read is rejected: None). `cache` ({slot: (signature, name)}) skips re-naming unchanged slots."""
    boxes = strip_boxes(img)
    if boxes is None:
        return None
    ref = _ref(img)
    out: list = []
    empty_seen = False
    for i, b in enumerate(boxes):
        c = ref[b[1]:b[3], b[0]:b[2]]
        if c.size == 0 or not _has_card(c):
            empty_seen = True
            continue
        if empty_seen:
            return None
        sig = cv2.resize(cv2.cvtColor(c, cv2.COLOR_BGR2GRAY), (8, 10), interpolation=cv2.INTER_AREA).astype(np.float32)
        hit = cache.get(i) if cache is not None else None
        if hit is not None and float(np.abs(hit[0] - sig).mean()) < 6.0:
            name = hit[1]
        else:
            try:
                name = matcher.identify(c)[0]
            except Exception:
                name = None
            if cache is not None:
                cache[i] = (sig, name)
        out.append(name)
    return out


def opponent_boxes(img: np.ndarray) -> Optional[list]:
    """Boxes of the 'Opponent Chooses From' row on the verified real pick screen (follows the title shift), else None."""
    ref = _ref(img)
    real = _find_real_pick_screen(ref)
    if real is None:
        return None
    dx, dy = real[0][0] - REAL_OFFER_BOXES[0][0], real[0][1] - REAL_OFFER_BOXES[0][1]
    return [(x0 + dx, y0 + dy, x1 + dx, y1 + dy) for (x0, y0, x1, y1) in REAL_OPP_BOXES]


def read_cost(card_bgr: np.ndarray, art: Any = None) -> Optional[int]:
    """Elixir digit in a card crop's drop (cardart digit templates), or None when not confidently read / no library."""
    if art is None:
        return None
    try:
        from . import cardart
        c, conf = art.read_cost(card_bgr)
    except Exception:
        return None
    return int(c) if c is not None and conf >= getattr(cardart, "DIGIT_CONF", 0.65) else None


def blind_choice(costs: list, picked_costs: list, target: float = 3.4, total: int = PICKS) -> int:
    """Index to take when NO offered card is named. Costs read from the drops (None = unread). Takes the card whose cost
    brings the deck closest to `target` average elixir, ties to the cheaper card (cheap cards keep the bot's deck playable:
    it went broke on 3.9 decks); no cost read at all -> the middle card."""
    if not any(c is not None for c in costs):
        return 1
    have = [c for c in picked_costs if c is not None]
    left = max(1, total - len(picked_costs))
    best, key = 1, None
    for i, c in enumerate(costs):
        if c is None:
            continue
        # projected final average: our cards + this card + the rest at the target
        proj = (sum(have) + c + (left - 1) * target) / (len(have) + left)
        k = (round(abs(proj - target), 3), c, abs(i - 1))
        if key is None or k < key:
            best, key = i, k
    return best


def crop(img: np.ndarray, box: tuple) -> np.ndarray:
    x0, y0, x1, y1 = box
    return _ref(img)[y0:y1, x0:x1].copy()


def box_center(box: tuple) -> tuple:
    return ((box[0] + box[2]) / 2.0, (box[1] + box[3]) / 2.0)


# ---------------------------------------------------------------- card-art matcher
def _art(card_bgr: np.ndarray) -> np.ndarray:
    """Comparison feature of a card crop: grey art area (drop corner and name strip trimmed), blurred, fixed size."""
    h, w = card_bgr.shape[:2]
    c = card_bgr[int(h * 0.12):int(h * 0.80), int(w * 0.10):int(w * 0.92)]
    g = cv2.GaussianBlur(cv2.cvtColor(c, cv2.COLOR_BGR2GRAY), (3, 3), 0)
    return cv2.resize(g, ART_SIZE, interpolation=cv2.INTER_AREA).astype(np.float32)


class CardMatcher:
    """Name a card crop. Order: labelled exemplars (data/screens_draft/cards/<Name>[__v].png) with identify._ncc, the same
    correlation the hand identifier uses; when they cannot name it, the card-art library (cardart.CardArt, every card, zoomed
    in-game art vs library art, elixir drop as a soft filter). Still unsure -> (None, score): unknown stays unknown."""

    def __init__(self, cards_dir: Path = CARDS_DIR, min_score: float = MATCH_MIN, min_margin: float = MATCH_MARGIN,
                 use_cardart: bool = True) -> None:
        from . import identify
        self._ncc = identify._ncc
        self.min_score, self.min_margin = min_score, min_margin
        self.use_cardart = use_cardart
        self._art = None
        self.examples: list = []
        if cards_dir.exists():
            for f in sorted(cards_dir.glob("*.png")):
                img = cv2.imread(str(f))
                if img is not None:
                    self.examples.append((f.stem.split("__")[0], _art(img)))

    def names(self) -> set:
        return {n for n, _ in self.examples}

    def cardart(self):
        """The shared card-art library (loaded on first use)."""
        if self._art is None:
            from . import cardart
            self._art = cardart.CardArt()
        return self._art

    def _exemplar(self, card_bgr: np.ndarray) -> tuple:
        if not self.examples:
            return None, 0.0
        s = _art(card_bgr)
        best: dict = {}
        for name, feat in self.examples:
            sc = self._ncc(s, feat, 3)
            if sc > best.get(name, -1.0):
                best[name] = sc
        ranked = sorted(best.items(), key=lambda kv: kv[1], reverse=True)
        top_n, top = ranked[0]
        second = ranked[1][1] if len(ranked) > 1 else -1.0
        if top < self.min_score or top - second < self.min_margin:
            return None, round(top, 3)
        return top_n, round(top, 3)

    def identify(self, card_bgr: np.ndarray) -> tuple:
        if card_bgr is None or card_bgr.size == 0:
            return None, 0.0
        name, score = self._exemplar(card_bgr)
        if name is not None or not self.use_cardart:
            return name, score
        try:
            an, asc, _margin = self.cardart().identify(card_bgr)
        except Exception:              # a broken library must never stop a draft: fall back to "unknown"
            return None, score
        if an is None:
            return None, score
        return an, asc


def load_draft_extra(path: Path = DRAFT_EXTRA_PATH) -> int:
    """Merge data/draft_extra.json (generated by tools/build_card_art.py extra) into draft.load()'s in-memory document:
    elixir costs for cards cards_all.json predates (they win over draft.json's assumed extra_cards) and the champion
    exclusions. data/draft.json itself is never edited. Returns the number of cards merged."""
    from . import draft
    try:
        extra = json.loads(path.read_text(encoding="utf-8")).get("cards", {})
    except (OSError, ValueError):
        return 0
    doc = draft.load()
    for name, rec in extra.items():
        n = draft._n(name)
        if "elixir" in rec:
            doc["_extra"][n] = {"elixir": rec["elixir"], "assumed": True}
        if rec.get("excluded"):
            doc["_excluded"].add(n)
    return len(extra)


def valid_card_name(name: str) -> Optional[str]:
    """Canonical spelling of a card name from data/cards_all.json or data/draft.json, or None."""
    from . import cardstats, draft
    c = cardstats.card(name)
    if c:
        return c["name"]
    doc = draft.load()
    hit = doc["_cards"].get(_norm(name))
    if hit:
        return hit[0]
    for k in doc.get("extra_cards", {}):
        if _norm(k) == _norm(name):
            return k
    return None


def save_exemplar(crop_path: Path, name: str, cards_dir: Path = CARDS_DIR, force_name: bool = False) -> Path:
    """Copy a crop into the exemplar folder under a card name (must be a known card unless force_name)."""
    canon = valid_card_name(name)
    if canon is None and not force_name:
        raise ValueError(f"{name!r} is not in data/cards_all.json or data/draft.json (use force_name for a new card)")
    canon = canon or name
    img = cv2.imread(str(crop_path))
    if img is None:
        raise ValueError(f"cannot read {crop_path}")
    cards_dir.mkdir(parents=True, exist_ok=True)
    out = cards_dir / f"{canon}.png"
    k = 2
    while out.exists():
        out = cards_dir / f"{canon}__{k}.png"
        k += 1
    cv2.imwrite(str(out), img)
    return out


# ---------------------------------------------------------------- logging helpers
def append_jsonl(path: Path, rec: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps({"wall": time.time(), **rec}, default=str) + "\n")


def write_draft_deck(deck: list, path: Path = DRAFT_DECK_PATH, partial: bool = False, now: Optional[float] = None) -> Optional[Path]:
    """state/draft_deck.json = {"wall", "deck" (named cards only), "unknown" (unnamed picks), "partial"} written atomically (os.replace).
    advise.draft_inputs uses it for the next match only (fresh, bound to the first match id it sees): hand names outside the deck are misreads,
    unnamed hand cards are resolved by cost, the win condition and roles come from the deck. Returns the path or None."""
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        named = [c for c in deck if c and not str(c).startswith("unknown_")]
        rec = {"wall": time.time() if now is None else now, "time": time.strftime("%Y-%m-%d %H:%M:%S"), "deck": named,
               "unknown": [c for c in deck if not c or str(c).startswith("unknown_")], "partial": bool(partial), "source": "draftflow.DraftRunner"}
        tmp = path.with_suffix(path.suffix + f".{os.getpid()}.tmp")
        tmp.write_text(json.dumps(rec, indent=1), encoding="utf-8")
        os.replace(tmp, path)
        return path
    except OSError:
        return None


def note_unknown_cards(deck: list, path: Path = UNKNOWN_PATH, advisor_cards=None) -> list:
    """Record drafted cards the advisor has no rules for in state/draft_unknown_cards.json; returns the names.
    2026-12-07: by default this uses the same coverage the draft scorer uses (draftscore.advisor_gaps: no name in advise.py / adv_*.py and no
    cardlogic table entry); the old fixed 11-card ADVISOR_CARDS list called Wizard, Hog Rider, Valkyrie... 'unknown'. Pass advisor_cards
    to use a fixed list instead."""
    if advisor_cards is None:
        try:
            from . import draftscore
            miss = sorted(set(draftscore.advisor_gaps(deck)))
        except Exception:
            miss = []
    else:
        known = {_norm(c) for c in advisor_cards}
        miss = sorted({c for c in deck if c and _norm(c) not in known})
    if not miss:
        return []
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        doc = {}
    doc.setdefault("_note", "Cards drafted that advise.py has no play rules for (it only knows the 11 owned cards).")
    stamp = time.strftime("%Y-%m-%d %H:%M:%S")
    for c in miss:
        e = doc.setdefault(c, {"count": 0, "first_seen": stamp})
        e["count"] += 1
        e["last_seen"] = stamp
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc, indent=1), encoding="utf-8")
    return miss


# ---------------------------------------------------------------- the runner
class DraftRunner:
    """Waits for the draft pick screen, picks 8 times, stops when the battle starts.

    env needs: grab() -> (bgr, rect) | None, click(screen_pt), key_down(vk), in_front() -> bool (tries to bring the window
    forward), covered() -> bool, rect() -> rect | None.  tick(now) does one poll and returns a dict."""

    def __init__(self, env: Any, cfg: dict, matcher: CardMatcher, log: Callable[[dict], None], dry_run: bool = False,
                 max_actions: int = 24, timeout_s: float = 600.0, frames_dir: Path = FRAMES_DIR,
                 cards_dir: Path = CARDS_DIR, picker: Optional[Callable] = None, confirm_ticks: int = 2,
                 after_pick_s: float = 6.0, save_frames: bool = True, require_real: Optional[bool] = None,
                 deck_path: Optional[Path] = None, blind_wait_s: float = BLIND_WAIT_S, complete_grace_s: float = COMPLETE_GRACE_S) -> None:
        from . import draft, screens
        self.env, self.cfg, self.matcher, self.log = env, cfg, matcher, log
        self.dry_run, self.max_actions, self.timeout_s = dry_run, max_actions, timeout_s
        self.frames_dir, self.cards_dir = frames_dir, cards_dir
        if picker is None:
            from . import draftscore      # 2026-12-07: deck-checklist scorer with look-ahead (draft.choose_pick stays the fallback)
            picker = draftscore.choose_pick
        self.picker = picker
        load_draft_extra()
        self.strip_cache: dict = {}
        self.last_strip: Optional[list] = None
        self.tap_pick_no = 0                # pick number of the last tap (the strip shows whether it registered)
        self.screens = screens
        self.confirm_ticks, self.after_pick_s = confirm_ticks, after_pick_s
        self.save_frames = save_frames
        self.picked: list = []
        self.offers_log: list = []
        self.opp_offers: list = []          # one list of named cards per 'Opponent Chooses From' row seen
        self.blind_costs: dict = {}         # unknown_<n> -> elixir read from its drop
        self.actions = 0
        self.started: Optional[float] = None
        self.stopped = False
        self.done = False
        self.reason = ""
        self.last_sig: Optional[np.ndarray] = None
        self.stable = 0
        self.last_tap_sig: Optional[np.ndarray] = None
        self.last_tap_t = -1e9
        self.retries = 0
        self.prev_screen = ""
        self.saved = 0
        self.last_saved_t = -1e9
        self.complete = False
        self.complete_t: Optional[float] = None
        self.require_real = REQUIRE_REAL_SCREEN if require_real is None else bool(require_real)
        self.deck_path = None if dry_run else deck_path     # tools/draft_mode.py passes DRAFT_DECK_PATH (tests and dry runs write nothing)
        self.blind_wait_s, self.complete_grace_s = blind_wait_s, complete_grace_s
        self.unnamed_since: Optional[float] = None
        self.passed: list = []              # per pick: the offered cards we did NOT take (denial / split evidence)
        self.opp_rows_by_pick: list = []    # per pick: the opponent row read on that pick's screen (or None)

    def split_evidence(self, min_transitions: int = 2) -> Optional[bool]:
        """Do the cards we pass reach the opponent? True when a card we passed on pick k shows up in their row on a later pick; False after
        `min_transitions` fully read transitions without overlap; None while unknown. (The 2026-11-27 11:25 draft: 0 overlaps in 7 transitions.)"""
        seen_ok = 0
        for k, passed in enumerate(self.passed):
            later = [r for r in self.opp_rows_by_pick[k + 1:] if r]
            if not passed or not later:
                continue
            if any(_norm(p) in {_norm(x) for x in row} for row in later for p in passed if p):
                return True
            if self.opp_rows_by_pick[k + 1:k + 2] and self.opp_rows_by_pick[k + 1]:
                seen_ok += 1
        return False if seen_ok >= min_transitions else None

    # -- helpers
    def _cost_of(self, name: str) -> Optional[float]:
        if not name or str(name).startswith("unknown_"):
            return self.blind_costs.get(name)
        try:
            from . import draft
            return draft.info(name)["cost"]
        except Exception:
            return None

    def _stop(self, why: str) -> dict:
        self.stopped, self.reason = True, why
        self.log({"event": "stop", "why": why, "picked": list(self.picked)})
        return {"result": "stopped", "why": why}

    def _save(self, img: np.ndarray, tag: str, now: float, min_gap: float = 0.0) -> Optional[str]:
        if not self.save_frames or self.saved >= 150 or now - self.last_saved_t < min_gap:
            return None
        self.frames_dir.mkdir(parents=True, exist_ok=True)
        p = self.frames_dir / f"{time.strftime('%Y%m%d-%H%M%S')}_{self.saved:03d}_{tag}.png"
        cv2.imwrite(str(p), img)
        self.saved += 1
        self.last_saved_t = now
        return str(p)

    @staticmethod
    def _sig(img: np.ndarray, boxes: list) -> np.ndarray:
        parts = [cv2.resize(cv2.cvtColor(crop(img, b), cv2.COLOR_BGR2GRAY), (16, 20), interpolation=cv2.INTER_AREA) for b in boxes]
        return np.concatenate([p.astype(np.float32).ravel() for p in parts])

    # -- one poll
    def tick(self, now: float) -> dict:
        if self.started is None:
            self.started = now
        if self.env.key_down(VK_F9):
            return self._stop("kill key (F9) pressed")
        if now - self.started > self.timeout_s:
            return self._stop(f"no draft finished within {self.timeout_s:.0f}s")
        got = self.env.grab()
        if got is None:
            return {"result": "wait", "why": "could not capture the window"}
        img, rect = got
        res = self.screens.classify(img, self.cfg)
        first = self.prev_screen == ""
        if res.name != self.prev_screen:
            self.log({"event": "screen", "screen": res.name, "conf": round(res.confidence, 2), "why": res.why})
        self.prev_screen = res.name

        if res.name == "in_battle" and res.confidence >= 0.8:
            if self.complete:
                return self._finish("battle started")
            if first or not self.picked:
                return self._stop("the game is in a battle without a draft in progress: refusing")
            return self._finish(f"battle started after only {len(self.picked)} picks", partial=True)

        if self.complete and self.complete_t is not None and now - self.complete_t > self.complete_grace_s:
            return self._finish(f"8 picks done; no battle seen within {self.complete_grace_s:.0f} s (stopped cleanly)")
        boxes = find_offers(img, self.cfg)
        if boxes is not None and self.require_real and _find_real_pick_screen(_ref(img)) is None:
            boxes = None                    # only the verified 'Choose Your Card' screen (title template + 3 drops) is ever tapped
        if boxes is None:
            if res.name not in ("home", "menu_other"):
                path = self._save(img, res.name, now, 2.5)
                if path:
                    self.log({"event": "frame", "screen": res.name, "path": path})
            self.stable = 0
            self.last_sig = None
            self.unnamed_since = None
            if self.complete:
                return {"result": "wait", "why": "8 picks done, waiting for the battle"}
            return {"result": "wait", "screen": res.name}

        sig = self._sig(img, boxes)
        if self.last_sig is not None and float(np.abs(sig - self.last_sig).mean()) < 6.0:
            self.stable += 1
        else:
            self.stable = 1
            self.unnamed_since = None
        self.last_sig = sig
        same_as_tap = self.last_tap_sig is not None and float(np.abs(sig - self.last_tap_sig).mean()) < 6.0
        # the deck strip (real screen only) is the truth about how many picks the game registered
        strip = read_strip(img, self.matcher, self.strip_cache)
        if strip is not None:
            self.last_strip = strip
            settled = now - self.last_tap_t >= self.after_pick_s
            mismatch = any(s and _norm(s) != _norm(p or "") for s, p in zip(strip, self.picked))
            if len(strip) > len(self.picked) or mismatch or (len(strip) < len(self.picked) and settled):
                self._resync(strip, now)
        if self.complete and not (same_as_tap and now - self.last_tap_t >= self.after_pick_s):
            return {"result": "wait", "why": "8 picks done, waiting for the battle"}
        if self.stable < self.confirm_ticks:
            return {"result": "wait", "why": "pick screen settling"}
        if same_as_tap:
            if now - self.last_tap_t < self.after_pick_s:
                return {"result": "wait", "why": "waiting for the next offer"}
            if strip is not None and len(strip) >= self.tap_pick_no:
                return {"result": "wait", "why": "the tap registered (deck strip); waiting for the next offer"}
            # the tap did not register: tap again (no give-up after N retries any more: the 11:00 draft lost picks 7-8 that way;
            # max_actions, the timeout and F9 still bound it)
            self.retries += 1
            self.log({"event": "retry", "pick": len(self.picked), "retry": self.retries})
            if strip is None:                  # no strip read: undo the unregistered pick by hand (the strip resync did it otherwise)
                self.picked.pop()
                self.offers_log.pop()
                if self.passed:
                    self.passed.pop()
                    self.opp_rows_by_pick.pop()
            self.complete, self.complete_t = len(self.picked) >= PICKS, (self.complete_t if len(self.picked) >= PICKS else None)
        else:
            self.retries = 0
        return self._pick(now, img, rect, boxes, sig)

    def _resync(self, strip: list, now: float) -> None:
        """Make self.picked match the deck strip's COUNT. Names: the strip's (the card the game really gave
        us: on 2026-11-27 a Witch was logged as the 'Fireball' read while the offer was still sliding in), else what we tapped, else unknown_<n>."""
        before = list(self.picked)
        k = len(strip)
        new = []
        for i in range(k):
            ours = before[i] if i < len(before) and before[i] and not str(before[i]).startswith("unknown_") else None
            new.append(strip[i] or ours or (before[i] if i < len(before) and before[i] else f"unknown_{i + 1}"))
        self.picked = new
        for lst, pad in ((self.offers_log, []), (self.passed, []), (self.opp_rows_by_pick, None)):
            del lst[k:]
            while len(lst) < k:
                lst.insert(0, pad)             # picks made before this runner started: nothing known about their offers
        self.complete = k >= PICKS
        self.complete_t = (self.complete_t or now) if self.complete else None
        self.log({"event": "resync", "why": "deck strip differs from the runner's picks", "before": before, "after": list(new)})

    def _pick(self, now: float, img: np.ndarray, rect: Any, boxes: list, sig: np.ndarray) -> dict:
        n = len(self.picked) + 1
        names, scores, crops = [], [], []
        cimgs = [crop(img, b) for b in boxes]
        for c in cimgs:
            nm, sc = self.matcher.identify(c)
            names.append(nm)
            scores.append(sc)
        if not any(names):
            # never tap blind at once: the art may still be sliding in; re-read for blind_wait_s before the cost fallback
            if self.unnamed_since is None:
                self.unnamed_since = now
            if now - self.unnamed_since < self.blind_wait_s:
                return {"result": "wait", "why": f"no offered card named yet; re-reading for up to {self.blind_wait_s:.0f} s before a cost-based pick"}
        frame = self._save(img, f"pick{n}", now) or ""
        for i, c in enumerate(cimgs):
            nm = names[i]
            cp = ""
            if self.save_frames:
                sub = self.cards_dir / ("_unknown" if nm is None else "_seen")
                sub.mkdir(parents=True, exist_ok=True)
                cp = str(sub / f"{time.strftime('%Y%m%d-%H%M%S')}_p{n}_{i}.png")
                cv2.imwrite(cp, c)
            crops.append(cp)
        known = [x for x in names if x]
        rec: dict = {"event": "pick", "pick_no": n, "offered": names, "match_scores": scores, "frame": frame, "crops": crops,
                     "picked_before": list(self.picked), "dry_run": self.dry_run}
        # the opponent's three options (real screen only); remembered for every later round
        opp_names: list = []
        ob = opponent_boxes(img)
        if ob is not None:
            for b in ob:
                c = crop(img, b)
                nm = self.matcher.identify(c)[0] if _has_card(c) else None
                opp_names.append(nm)
            row = [x for x in opp_names if x]
            if row and (not self.opp_offers or self.opp_offers[-1] != row):    # a retry of the same offer adds nothing
                self.opp_offers.append(row)
            rec["opponent_offered"] = opp_names
        if known:
            # never the middle card when some are named: choose among the named by score
            split = self.split_evidence()
            rec["split_evidence"] = split
            try:
                try:
                    r = self.picker(known, picked=list(self.picked), opponent_offered=list(self.opp_offers), split=split)
                except TypeError:               # a picker without the split / opponent arguments (tests, older callers)
                    try:
                        r = self.picker(known, picked=list(self.picked), opponent_offered=list(self.opp_offers))
                    except TypeError:
                        r = self.picker(known, picked=list(self.picked))
                if r.get("pick") not in known:
                    raise ValueError(f"picker returned {r.get('pick')!r}, not an offered card")
            except Exception as e:              # a broken scorer must never cost a pick: old greedy picker, else the first named card
                rec["picker_error"] = repr(e)[:200]
                try:
                    from . import draft
                    r = draft.choose_pick(known, picked=list(self.picked))
                except Exception:
                    r = {"pick": known[0], "ranking": [{"card": known[0], "total": 0, "breakdown": {}, "notes": ["fallback"]}], "summary": {}}
            choice = r["pick"]
            idx = names.index(choice)
            rec["ranking"] = [{"card": x["card"], "total": x["total"], "breakdown": x["breakdown"], "notes": x["notes"]}
                              for x in r["ranking"]]
            rec["summary"] = r["summary"]
            rec["why"] = "choose_pick" + ("" if len(known) == 3 else f" among {len(known)} identified of 3")
        else:
            choice = None
            art = None
            if self.matcher.use_cardart:
                try:
                    art = self.matcher.cardart()
                except Exception:
                    art = None
            costs = [read_cost(crop(img, b), art) for b in boxes]
            idx = blind_choice(costs, [self._cost_of(p) for p in self.picked])
            rec["read_costs"] = costs
            rec["why"] = ("no offered card identified: taking the middle card" if not any(c is not None for c in costs)
                          else f"no offered card identified: took the {costs[idx]}-elixir card (keeps the deck near 3.4 avg)")
        rec["chosen_index"], rec["chosen"] = idx, choice
        tx, ty = box_center(boxes[idx])
        if self.retries % 2 == 1:
            ty -= 0.2 * (boxes[idx][3] - boxes[idx][1])     # a retry taps the upper art instead of the centre (still inside the card)
            rec["retry_tap"] = self.retries
        # a green card art (potions, goblins) trips the green gem detector; on the verified 'Choose Your Card' screen there are
        # no price buttons, so the gem check only applies to screens recognised some other way
        if _find_real_pick_screen(_ref(img)) is None and self.screens.has_gem(_ref(img), (tx - 40, ty - 60, tx + 40, ty + 60)):
            rec["refused"] = "gem icon inside the card box"
            self.log(rec)
            return self._stop("a gem icon is inside the chosen card box: refusing to tap")
        if self.actions >= self.max_actions:
            self.log(rec)
            return self._stop(f"max actions ({self.max_actions}) reached")
        left, top, right, bottom = rect
        pt = (round(left + tx * (right - left) / REF_W), round(top + ty * (bottom - top) / REF_H))
        rec["ref"], rec["screen_px"] = (round(tx), round(ty)), pt
        if not self.dry_run:
            if self.env.covered() or not self.env.in_front():
                self.log({"event": "skip", "why": "window not in front / covered"})
                self.stable = 0
                return {"result": "skip", "why": "window not in front / covered"}
            cur = self.env.rect()
            if cur is None or tuple(cur) != tuple(rect):
                self.log({"event": "skip", "why": "window moved"})
                return {"result": "skip", "why": "window moved since the screenshot"}
            self.env.click(pt)
        self.actions += 1
        self.last_tap_sig, self.last_tap_t = sig, now
        self.tap_pick_no = n
        self.picked.append(choice or names[idx] or f"unknown_{n}")
        if self.picked[-1] == f"unknown_{n}" and rec.get("read_costs"):
            self.blind_costs[self.picked[-1]] = rec["read_costs"][idx]
        self.offers_log.append(names)
        self.passed.append([x for i, x in enumerate(names) if x and i != idx])
        self.opp_rows_by_pick.append([x for x in opp_names if x] or None)
        self.unnamed_since = None
        self.log(rec)
        if len(self.picked) >= PICKS:
            self.complete, self.complete_t = True, now
        if self.dry_run:
            return self._stop("dry run: first pick logged, nothing was clicked")
        return {"result": "tapped" if not self.dry_run else "would_tap", "pick_no": n, "chosen": choice, "offered": names}

    def _finish(self, why: str, partial: bool = False) -> dict:
        self.done = True
        self.reason = why
        unknown = note_unknown_cards(self.picked)
        written = write_draft_deck(self.picked, self.deck_path, partial=partial) if self.deck_path is not None else None
        self.log({"event": "draft_complete", "partial": partial, "deck": list(self.picked), "offers": self.offers_log,
                  "unknown_to_advisor": unknown, "why": why, "deck_file": str(written) if written else None,
                  "split_evidence": self.split_evidence(),
                  "learn": "after the match: python tools/draft_mode.py outcome win|loss|draw"})
        if self.deck_path is not None:                      # live runs only (tests and dry runs write nothing): the opponent's likely deck
            try:
                from . import draft_intel
                draft_intel.write_from_log(LOG_PATH, Path(self.deck_path).parent / "draft_opp_deck.json")
            except Exception:
                pass                                        # any failure = the old behaviour
        return {"result": "done", "why": why, "deck": list(self.picked), "unknown_to_advisor": unknown}


# ---------------------------------------------------------------- live environment
def print_window(hwnd: int, w: int, h: int) -> Optional[np.ndarray]:
    """BGR capture of a window via PrintWindow(PW_RENDERFULLCONTENT): works while another window covers it."""
    import ctypes
    from ctypes import wintypes
    u, g = ctypes.windll.user32, ctypes.windll.gdi32     # type: ignore[attr-defined]

    class BI(ctypes.Structure):
        _fields_ = [("s", wintypes.DWORD), ("w", wintypes.LONG), ("h", wintypes.LONG), ("p", wintypes.WORD),
                    ("bc", wintypes.WORD), ("c", wintypes.DWORD), ("si", wintypes.DWORD), ("x", wintypes.LONG),
                    ("y", wintypes.LONG), ("cu", wintypes.DWORD), ("ci", wintypes.DWORD)]
    dc = u.GetWindowDC(hwnd)
    m = g.CreateCompatibleDC(dc)
    b = g.CreateCompatibleBitmap(dc, w, h)
    try:
        g.SelectObject(m, b)
        if not u.PrintWindow(hwnd, m, 2):
            return None
        bi = BI(ctypes.sizeof(BI), w, -h, 1, 32, 0, 0, 0, 0, 0, 0)
        buf = ctypes.create_string_buffer(w * h * 4)
        g.GetDIBits(m, b, 0, h, buf, ctypes.byref(bi), 0)
        return np.frombuffer(buf, np.uint8).reshape(h, w, 4)[:, :, :3].copy()
    finally:
        g.DeleteObject(b)
        g.DeleteDC(m)
        u.ReleaseDC(hwnd, dc)


class LiveEnv:
    """Real window: capture works even when the window is covered (PrintWindow); clicks need it in front."""

    def __init__(self, cfg: dict) -> None:
        from . import window as win
        from .inputs import WinInput
        win.enable_dpi_awareness()
        self.win, self.cfg = win, cfg
        self.be = WinInput()

    def hwnd(self) -> Optional[int]:
        return self.win.find_window(self.cfg["window_title_contains"], self.cfg["window_title_excludes"], restore=True)

    def rect(self) -> Optional[tuple]:
        h = self.hwnd()
        r = self.win.get_rect(h) if h else None
        return (r.left, r.top, r.right, r.bottom) if r else None

    def grab(self) -> Optional[tuple]:
        h = self.hwnd()
        r = self.win.get_rect(h) if h else None
        if r is None:
            return None
        img = print_window(h, r.width, r.height)
        return (img, (r.left, r.top, r.right, r.bottom)) if img is not None else None

    def covered(self) -> bool:
        h = self.hwnd()
        r = self.win.get_rect(h) if h else None
        return bool(h and r and self.win.is_covered(h, r))

    def in_front(self) -> bool:
        h = self.hwnd()
        if h is None:
            return False
        root = self.win.user32.GetAncestor(h, self.win.GA_ROOT)
        for _ in range(4):
            if self.be.foreground_root() == root and not self.covered():
                return True
            self.be.bring_to_front(root)
            time.sleep(0.4)
            if self.be.foreground_root() != root:      # Windows refused: minimise + restore forces it
                self.win.user32.ShowWindow(root, 6)
                time.sleep(0.3)
                self.win.user32.ShowWindow(root, 9)
                time.sleep(0.6)
        return self.be.foreground_root() == root and not self.covered()

    def click(self, pt: tuple) -> None:
        self.be.click(pt)

    def key_down(self, vk: int) -> bool:
        return self.be.key_down(vk)

    def release(self) -> None:
        self.be.release()


def latest_in_match(path: Path = ROOT / "state" / "latest.json", max_age_s: float = 20.0, now: Optional[float] = None) -> bool:
    """True when the recorder's (fresh) latest.json says a match is running."""
    try:
        d = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    now = time.time() if now is None else now
    return bool(d.get("in_match")) and now - float(d.get("wall", 0)) <= max_age_s
