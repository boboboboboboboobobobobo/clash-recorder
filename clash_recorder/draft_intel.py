"""What a Triple Draft tells us about the OPPONENT's deck, and the plan for our own (offline; reads the draft log, never writes it).

Facts the logs show (state/draft_log.jsonl, 4 drafts with an 'Opponent Chooses From' row read, 2026-11-27 and 2026-12-06):
  * Each round the opponent takes ONE card of its own row of three (`opponent_offered` on that round's pick record). Its deck lies inside the
    union of its rows (<= 24 cards) and holds exactly one card per row.
  * The cards WE pass did not show up in any later opponent row (0 overlaps over all logged transitions; the only same-card hits are the same
    card offered to both sides in one round, e.g. Fireball twice in 12:00). So `P_PASS` (the chance that a passed card reaches them) is a
    parameter driven by the observed evidence (`split_evidence`): 0.0 when the log shows no overlap, 0.5 when a passed card did reappear,
    0.1 while unknown. The same card can be in both decks (12:00: the opponent row and our offers both held Fireball in round 3).
  * Unread slots (None in a row) are unknown cards, not absent cards: they keep probability mass for "something else".

The model (`OppDeck`): per round a pick distribution over the row (softmax of the card tier, draft.info; an unread slot is an average card), a
card's deck probability = 1 - prod(1 - p_round), a passed-card term when P_PASS > 0, and an optional update from the cards seen in the battle
(`seen`: {card: sightings}, detection-likelihood update that also moves the row-mates down). `cannot_have` is non-empty only when all rows were read
completely (then everything outside the rows is impossible); otherwise it is empty and `p_has` of an outside card is the small unknown-slot mass.

Everything is heuristic and was checked on 3 matches only (`validate()`); standard library only (draft / cardstats are imported lazily and the
module still works, with default tiers and no roles, without them).

Hooks (nothing here edits other modules): see notes in `write_from_log` and `OppDeck.prior_pool`.
"""
from __future__ import annotations

import json
import math
import os
import time
from pathlib import Path
from typing import Any, Iterable, Optional

ROOT = Path(__file__).resolve().parent.parent
LOG_PATH = ROOT / "state" / "draft_log.jsonl"
OPP_DECK_PATH = ROOT / "state" / "draft_opp_deck.json"
MATCHES_DIR = ROOT / "state" / "matches"
FACTS_PATH = ROOT / "data" / "card_facts.json"
VERSION = 1
PICKS = 8
TIER_T = 1.5            # softmax temperature on the tier (0-10 scale); 1.5: a tier-8 card beats a tier-5 one ~7:1
DEFAULT_TIER = 5.0
P_PASS = {True: 0.5, None: 0.1, False: 0.0}
SEEN_FALSE_POS = 0.04   # P(a typed card is seen | the opponent does not have it): a typer misread
SEEN_MAX_DETECT = 0.9
UNLIKELY_P = 0.02
POOL_MIN_P = 0.05
FRESH_S = 480.0         # advise.DRAFT_DECK_MAX_AGE_S: a draft binds to a match that starts at most this long after it

# a sprite shared by several cards: a typed name stands for any of them (opponent.SPRITE_FAMILIES)
FAMILIES = ({"Skeletons", "Skeleton Army"}, {"Goblins", "Spear Goblins", "Goblin Gang"}, {"Minions", "Minion Horde"})

# our spells -> what to keep them for. "cards" are exact names, "tags" are card tags (see `card_tags`).
SPELL_USE = {
    "Zap": {"cards": ["Skeleton Army", "Skeletons", "Goblin Gang", "Spear Goblins", "Bats", "Inferno Tower", "Inferno Dragon", "Sparky", "Electro Wizard"],
            "tags": ["swarm"], "note": "reset / kill swarms; stun an Inferno before it ramps"},
    "Arrows": {"cards": ["Minion Horde", "Skeleton Army", "Goblin Gang", "Princess", "Dart Goblin", "Barbarians", "Bats", "Minions"],
               "tags": ["swarm"], "note": "wide swarms and 1-hp ranged support"},
    "The Log": {"cards": ["Skeleton Army", "Skeletons", "Goblin Gang", "Goblins", "Barbarians", "Royal Recruits", "Princess", "Dart Goblin"],
                "tags": ["swarm"], "note": "ground swarms only (it misses air)"},
    "Giant Snowball": {"cards": ["Skeleton Army", "Goblin Gang", "Barbarians", "Princess", "Dart Goblin"], "tags": ["swarm"], "note": "slow + small push-back"},
    "Barbarian Barrel": {"cards": ["Skeleton Army", "Goblin Gang", "Barbarians", "Royal Recruits"], "tags": ["swarm"], "note": "ground swarms"},
    "Fireball": {"cards": ["Wizard", "Witch", "Night Witch", "Electro Wizard", "Musketeer", "Princess", "Dart Goblin", "Firecracker", "Magic Archer",
                           "Minion Horde", "Barbarians", "Goblin Gang", "Mother Witch", "Ice Wizard", "Executioner"],
                 "tags": ["swarm"], "note": "squishy support and clumped swarms behind a tank"},
    "Poison": {"cards": ["Graveyard", "Skeleton Army", "Goblin Gang", "Barbarians", "Witch", "Night Witch", "Musketeer", "Wizard", "Goblin Hut", "Barbarian Hut"],
               "tags": ["swarm", "building_target"], "note": "area over time: swarms, spawners and a Graveyard"},
    "Lightning": {"cards": ["Inferno Tower", "Tesla", "Cannon", "Bomb Tower", "X-Bow", "Mortar", "Wizard", "Witch", "Musketeer", "Electro Wizard"],
                  "tags": [], "note": "the 2-3 highest-value targets (buildings, support troops) together"},
    "Rocket": {"cards": ["X-Bow", "Mortar", "Inferno Tower", "Tesla", "Cannon", "Bomb Tower", "Witch", "Wizard", "Elixir Collector"],
               "tags": ["building_target"], "note": "buildings and the tower damage race"},
    "Earthquake": {"cards": ["X-Bow", "Mortar", "Cannon", "Tesla", "Inferno Tower", "Bomb Tower", "Goblin Hut", "Barbarian Hut", "Tombstone", "Furnace", "Goblin Cage"],
                   "tags": ["building_target"], "note": "buildings"},
    "Freeze": {"cards": ["Inferno Tower", "Inferno Dragon", "Sparky", "Golem", "P.E.K.K.A", "Mega Knight"], "tags": ["tank_threat"], "note": "freeze to push through"},
    "Void": {"cards": ["Wizard", "Witch", "Musketeer", "Electro Wizard", "Hunter", "Mega Minion", "Balloon", "Giant", "Golem"], "tags": [], "note": "single high-value troop"},
    "Tornado": {"cards": ["Wizard", "Witch", "Executioner", "Princess", "Musketeer", "Dart Goblin", "Skeleton Army"], "tags": [], "note": "pull a group onto our tower/splash"},
}
SMALL_SPELLS = {"Zap", "Arrows", "The Log", "Giant Snowball", "Barbarian Barrel", "Royal Delivery", "Goblin Curse"}

_C: dict = {}


# ------------------------------------------------------------------------------------------------------------------ card knowledge
def _nm(s: Any) -> str:
    return "".join(ch for ch in str(s).lower() if ch.isalnum())


def _draft():
    if "draft" not in _C:
        try:
            from . import draft
            draft.load()
            _C["draft"] = draft
        except Exception:
            _C["draft"] = None
    return _C["draft"]


def _facts() -> dict:
    if "facts" not in _C:
        try:
            doc = json.loads(FACTS_PATH.read_text(encoding="utf-8")).get("cards") or {}
        except (OSError, ValueError):
            doc = {}
        _C["facts"] = {_nm(k): v for k, v in doc.items()}
    return _C["facts"]


def tier_of(card: str) -> float:
    d = _draft()
    if d is None:
        return DEFAULT_TIER
    try:
        t = d.info(card)["tier"]
        return float(t) if t is not None else DEFAULT_TIER
    except Exception:
        return DEFAULT_TIER


def cost_of(card: str) -> Optional[float]:
    d = _draft()
    if d is not None:
        try:
            c = d.info(card)["cost"]
            if c is not None:
                return float(c)
        except Exception:
            pass
    c = (_facts().get(_nm(card)) or {}).get("cost")
    return float(c) if isinstance(c, (int, float)) else None


def card_tags(card: str) -> set:
    """Roles and threat tags of a card: draft.json roles (win_condition, big_spell, small_spell, tank, swarm_clear, air_defense, ...), card_facts tags
    and type ('spell', 'building'), and the draft.json threat tags (tank_threat, swarm, air_threat, building_target)."""
    tags: set = set()
    n = _nm(card)
    d = _draft()
    if d is not None:
        try:
            tags |= set(d.info(card)["roles"])
            for t, names in d.load().get("_tags", {}).items():
                if n in names:
                    tags.add(t)
        except Exception:
            pass
    f = _facts().get(n) or {}
    tags |= {t for t in (f.get("tags") or []) if isinstance(t, str)}
    if f.get("type") in ("spell", "building"):
        tags.add(f["type"])
    if f.get("wc"):
        tags.add("win_condition")
    if card in SPELL_USE or card in SMALL_SPELLS:
        tags.add("spell")
        tags.add("small_spell" if card in SMALL_SPELLS else "big_spell")
    if "small_spell" in tags or "big_spell" in tags:
        tags.add("spell")
    return tags


def _counters_of(card: str) -> set:
    """Normalised names that counter `card` (draft.json countered_by)."""
    d = _draft()
    if d is None:
        return set()
    try:
        return set(d.load().get("_counters", {}).get(_nm(card), set()))
    except Exception:
        return set()


def pool_size() -> int:
    d = _draft()
    try:
        return max(60, len(d.load()["cards"])) if d is not None else 100
    except Exception:
        return 100


# ------------------------------------------------------------------------------------------------------------------ log parsing
def _read_log(path: Path) -> list:
    out = []
    try:
        with Path(path).open(encoding="utf-8", errors="replace") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    r = json.loads(line)
                except ValueError:
                    continue
                if isinstance(r, dict) and isinstance(r.get("wall"), (int, float)):
                    out.append(r)
    except OSError:
        pass
    return out


def _named(x: Any) -> Optional[str]:
    return x if isinstance(x, str) and x and not x.startswith("unknown_") else None


def _slots(row: Any) -> list:
    r = list(row or [])[:3]
    r += [None] * (3 - len(r))
    return [_named(c) for c in r]


def parse_drafts(records: list) -> list:
    """Drafts in a draft_log record list. A draft is the run of pick records between two of start / end / draft_complete (or a pick number that does
    not increase). Each: {"start", "end", "complete", "partial", "deck" (named picks, None for an unnamed one), "rounds": [{"pick_no", "offered",
    "chosen", "passed", "opp_row" (3 slots, None = unread)}], "complete_rec"}. A retried pick (same number twice) is merged: the better-read row
    wins slot by slot."""
    drafts, cur, last_no = [], [], 0

    def close(end_rec: Optional[dict]) -> None:
        nonlocal cur, last_no
        if cur or (end_rec and end_rec.get("event") == "draft_complete"):
            drafts.append(_build_draft(cur, end_rec))
        cur, last_no = [], 0

    for r in records:
        ev = r.get("event")
        if ev == "pick":
            no = r.get("pick_no")
            if isinstance(no, int) and cur and no < last_no:
                close(None)
            if isinstance(no, int):
                last_no = max(last_no, no)
            cur.append(r)
        elif ev == "draft_complete":
            close(r)
        elif ev in ("start", "end"):
            if cur:
                close(None)
    if cur:
        close(None)
    return [d for d in drafts if d["rounds"] or d["complete"]]


def _build_draft(picks: list, end_rec: Optional[dict]) -> dict:
    by_no: dict = {}
    for r in picks:
        no = r.get("pick_no")
        if not isinstance(no, int):
            continue
        cur = by_no.get(no)
        offered, opp = _slots(r.get("offered")), _slots(r.get("opponent_offered"))
        if cur is None:
            by_no[no] = {"pick_no": no, "offered": offered, "chosen": _named(r.get("chosen")), "opp_row": opp, "wall": r["wall"]}
        else:
            cur["offered"] = [a or b for a, b in zip(cur["offered"], offered)]
            cur["opp_row"] = [a or b for a, b in zip(cur["opp_row"], opp)]
            cur["chosen"] = cur["chosen"] or _named(r.get("chosen"))
            cur["wall"] = r["wall"]
    rounds = [by_no[k] for k in sorted(by_no)]
    deck_rec = list((end_rec or {}).get("deck") or [])
    for rd in rounds:
        i = rd["pick_no"] - 1
        if not rd["chosen"] and 0 <= i < len(deck_rec):
            rd["chosen"] = _named(deck_rec[i])
        rd["passed"] = [c for c in rd["offered"] if c]
        if rd["chosen"] in rd["passed"]:
            rd["passed"].remove(rd["chosen"])      # one copy: the same card can be offered twice in one round (Freeze, Rocket, Freeze)
    deck = [rd["chosen"] for rd in rounds] if rounds else [_named(c) for c in deck_rec]
    if not any(deck) and deck_rec:
        deck = [_named(c) for c in deck_rec]
    return {"start": picks[0]["wall"] if picks else (end_rec or {}).get("wall"), "end": (end_rec or {}).get("wall"),
            "complete": end_rec is not None, "partial": bool((end_rec or {}).get("partial", end_rec is None)), "deck": deck,
            "deck_named": [c for c in deck if c], "rounds": rounds, "complete_rec": end_rec}


def split_evidence(rounds: list) -> Optional[bool]:
    """Do the cards we pass reach the opponent? True when a card passed in round k is in the opponent's row of a LATER round; False after two
    fully-read transitions without overlap (draftflow.DraftRunner.split_evidence on parsed rounds); None while unknown."""
    seen_ok = 0
    for k, rd in enumerate(rounds):
        later = [r["opp_row"] for r in rounds[k + 1:]]
        if not rd["passed"] or not any(any(r) for r in later):
            continue
        if any(p in {c for c in row if c} for row in later for p in rd["passed"]):
            return True
        if k + 1 < len(rounds) and all(rounds[k + 1]["opp_row"]):
            seen_ok += 1
    return False if seen_ok >= 2 else None


def latest_draft(records: list, complete_only: bool = True) -> Optional[dict]:
    ds = parse_drafts(records)
    if complete_only:
        ds = [d for d in ds if d["complete"]]
    return ds[-1] if ds else None


# ------------------------------------------------------------------------------------------------------------------ opponent deck model
def _weight(card: Optional[str]) -> float:
    return math.exp(((DEFAULT_TIER if card is None else tier_of(card)) - DEFAULT_TIER) / TIER_T)


def _row_probs(slots: list) -> tuple:
    """({card: p}, unknown_mass) for one row of 3 slots (None = unread)."""
    ws = [(c, _weight(c)) for c in slots]
    tot = sum(w for _c, w in ws) or 1.0
    probs: dict = {}
    unk = 0.0
    for c, w in ws:
        if c is None:
            unk += w / tot
        else:
            probs[c] = probs.get(c, 0.0) + w / tot
    return probs, unk


def p_pass_for(evidence: Optional[bool]) -> float:
    return P_PASS.get(evidence, P_PASS[None])


class OppDeck:
    """The opponent's deck as probabilities. Build with `build(rows, passed=..., evidence=...)` or `from_draft(draft)`; update with `observe(seen)`."""

    def __init__(self, rows: list, passed: Optional[list] = None, evidence: Optional[bool] = None, p_pass: Optional[float] = None) -> None:
        self.rows = [_slots(r) for r in rows]                      # per round: 3 slots (None unread)
        self.passed = [[c for c in (p or []) if c] for p in (passed or [])]
        self.evidence = evidence
        self.p_pass = p_pass_for(evidence) if p_pass is None else float(p_pass)
        self.seen: dict = {}
        self._row_p: list = []
        self._unk: list = []
        self._pass_p: dict = {}
        self.unexplained: list = []
        self._extra: dict = {}
        self._recompute()

    # -- construction
    @classmethod
    def from_draft(cls, d: dict, **kw) -> "OppDeck":
        rounds = d["rounds"]
        return cls([r["opp_row"] for r in rounds], [r["passed"] for r in rounds], split_evidence(rounds), **kw)

    # -- math
    def _recompute(self) -> None:
        self._row_p, self._unk = [], []
        for slots in self.rows:
            p, u = _row_probs(slots)
            self._row_p.append(p)
            self._unk.append(u)
        self._pass_p = {}
        if self.p_pass > 0:
            for ps in self.passed:
                tot = sum(_weight(c) for c in ps) or 1.0
                for c in ps:
                    q = self.p_pass * _weight(c) / tot
                    self._pass_p[c] = 1 - (1 - self._pass_p.get(c, 0.0)) * (1 - q)
        if self.seen:
            self._apply_seen()

    def _apply_seen(self) -> None:
        """Detection-likelihood update. A card seen n times has detect probability r = 1 - 0.5^n (capped); the posterior of 'in the deck' is
        p*r / (p*r + (1-p)*f). The round where the card was most likely taken moves up by the same amount and its row-mates share the rest.
        A seen card outside every row is kept (`_extra`) only while an unread slot could hold it; a sprite-family name stands for the one family
        member that is in the rows."""
        self.unexplained, self._extra = [], {}
        names = self._names()
        direct: dict = {}
        for name, n in self.seen.items():
            if name in names:
                direct[name] = direct.get(name, 0) + n
                continue
            fam = next((f for f in FAMILIES if name in f), None)
            cand = sorted(c for c in (fam or ()) if c in names and c != name)
            if len(cand) == 1:
                direct[cand[0]] = direct.get(cand[0], 0) + max(1, n // 2)
            elif sum(self._unk) > 0 and not self.exhaustive:
                prior = min(0.5, sum(self._unk) / pool_size())
                r = min(SEEN_MAX_DETECT, 1 - 0.5 ** max(1, n))
                self._extra[name] = prior * r / (prior * r + (1 - prior) * SEEN_FALSE_POS)
            else:
                self.unexplained.append(name)
        for card, n in direct.items():
            r = min(SEEN_MAX_DETECT, 1 - 0.5 ** max(1, n))
            prior = self.p_has_prior(card)
            post = prior * r / (prior * r + (1 - prior) * SEEN_FALSE_POS) if prior > 0 else 0.0
            ks = [k for k, p in enumerate(self._row_p) if card in p]
            if not ks:
                self._pass_p[card] = max(self._pass_p.get(card, 0.0), post)
                continue
            k = max(ks, key=lambda i: self._row_p[i][card])
            old = self._row_p[k][card]
            new = min(1.0, max(old, old + post - prior))
            rest = 1 - old
            scale = (1 - new) / rest if rest > 0 else 0.0
            for c in list(self._row_p[k]):
                self._row_p[k][c] = new if c == card else self._row_p[k][c] * scale
            self._unk[k] *= scale

    def _names(self) -> set:
        return {c for p in self._row_p for c in p} | set(self._pass_p)

    def p_has_prior(self, card: str) -> float:
        """Deck probability from the rows (and passed cards) alone, before the battle update."""
        q = 1.0
        for slots in self.rows:
            q *= 1 - _row_probs(slots)[0].get(card, 0.0)
        return 1 - q * (1 - self._pass_unseen(card))

    def _pass_unseen(self, card: str) -> float:
        if self.p_pass <= 0:
            return 0.0
        q = 1.0
        for ps in self.passed:
            if card in ps:
                tot = sum(_weight(c) for c in ps) or 1.0
                q *= 1 - self.p_pass * _weight(card) / tot
        return 1 - q

    # -- evidence from the battle
    def observe(self, seen: dict) -> "OppDeck":
        """Set the cards seen played so far, {card: sightings}; recomputes. Returns self."""
        self.seen = {c: int(n) for c, n in (seen or {}).items() if c and n}
        self._recompute()
        return self

    # -- queries
    @property
    def unknown_mass(self) -> float:
        return float(sum(self._unk))

    @property
    def rows_read(self) -> int:
        return sum(1 for r in self.rows if any(r))

    @property
    def rows_complete(self) -> int:
        return sum(1 for r in self.rows if all(r))

    @property
    def exhaustive(self) -> bool:
        """True when every one of the 8 rows was read completely and no passed card can reach them: the pool is closed."""
        return len(self.rows) >= PICKS and self.rows_complete >= PICKS and self.p_pass <= 0

    def p_has(self, card: str) -> float:
        """P(the opponent's deck holds `card`)."""
        n = _nm(card)
        q = 1.0
        for p in self._row_p:
            for c, v in p.items():
                if _nm(c) == n:
                    q *= 1 - v
        pp = next((v for c, v in self._pass_p.items() if _nm(c) == n), 0.0)
        have = 1 - q * (1 - pp)
        known = have > 0 or any(_nm(c) == n for p in self._row_p for c in p)
        if known:
            return min(1.0, max(0.0, have))
        # outside every row: only an unread slot (or a passed card) can explain it
        if card in self._extra:
            return self._extra[card]
        return min(1.0, sum(self._unk) / pool_size()) if not self.exhaustive else 0.0

    def probs(self) -> dict:
        names = self._names()
        return {c: round(self.p_has(c), 4) for c in sorted(names, key=lambda c: (-self.p_has(c), c))}

    def p_any(self, cards: Iterable[str]) -> float:
        q = 1.0
        for c in cards:
            q *= 1 - self.p_has(c)
        return 1 - q

    def pool(self, min_p: float = POOL_MIN_P) -> list:
        """Cards the opponent can plausibly hold (for OpponentModel.pool / the troop typer prior), most likely first."""
        return [c for c, p in self.probs().items() if p >= min_p]

    def cannot_have(self, candidates: Optional[Iterable[str]] = None) -> list:
        """Cards the opponent cannot hold. Only when all 8 rows were read completely (and no passed card reaches them): every card outside the rows
        (`candidates`, default: the whole Triple Draft pool of draft.json) is impossible. Otherwise [] (an unread slot could be anything; use p_has)."""
        if not self.exhaustive:
            return []
        if candidates is None:
            d = _draft()
            try:
                candidates = [v[0] for v in d.load()["_cards"].values()] if d is not None else []
            except Exception:
                candidates = []
        return sorted(c for c in candidates if self.p_has(c) <= 0.0)

    def is_impossible(self, card: str) -> bool:
        return self.exhaustive and self.p_has(card) <= 0.0

    def unlikely(self, max_p: float = UNLIKELY_P) -> list:
        """Cards that were in a row but whose chance fell to <= max_p after the battle update (their row's pick was seen elsewhere)."""
        return [c for c, p in self.probs().items() if p <= max_p]

    def by_tag(self, tag: str, min_p: float = 0.1) -> list:
        return [(c, p) for c, p in self.probs().items() if p >= min_p and tag in card_tags(c)]

    def win_conditions(self, min_p: float = 0.15) -> list:
        return self.by_tag("win_condition", min_p)

    def spells(self, min_p: float = 0.1) -> list:
        return self.by_tag("spell", min_p)

    def likely_deck(self, n: int = PICKS) -> list:
        """The most likely deck: cards by probability, each assigned to the free round where it is most likely: [{card, p, round}]."""
        p = self.probs()
        used: set = set()
        out: list = []
        for c in sorted(p, key=lambda c: (-p[c], c)):
            if len(out) >= n:
                break
            ks = [k for k, rp in enumerate(self._row_p) if c in rp and k not in used]
            if not ks:
                continue
            k = max(ks, key=lambda i: self._row_p[i][c])
            used.add(k)
            out.append({"card": c, "p": p[c], "round": k + 1})
        return out

    def expected_elixir(self) -> Optional[float]:
        ld = self.likely_deck()
        cs = [cost_of(x["card"]) for x in ld]
        cs = [c for c in cs if c is not None]
        return round(sum(cs) / len(cs), 2) if cs else None

    def prior_pool(self, min_p: float = POOL_MIN_P) -> set:
        """What OpponentModel.pool / draftctx's opp_pool take: a set of names (see the hook notes at the bottom)."""
        return set(self.pool(min_p))

    # -- serialisation
    def to_dict(self) -> dict:
        probs = self.probs()
        rounds = []
        for k, slots in enumerate(self.rows):
            rounds.append({"round": k + 1, "row": slots, "p": {c: round(v, 4) for c, v in sorted(self._row_p[k].items(), key=lambda kv: -kv[1])},
                           "unknown_p": round(self._unk[k], 4)})
        return {"cards": {c: {"p": p, "rounds": [k + 1 for k, rp in enumerate(self._row_p) if c in rp], "tags": sorted(card_tags(c))}
                          for c, p in probs.items()},
                "pool": self.pool(), "likely_deck": self.likely_deck(), "expected_elixir": self.expected_elixir(),
                "win_conditions": [{"card": c, "p": p} for c, p in self.win_conditions()],
                "spells": [{"card": c, "p": p} for c, p in self.spells()],
                "exhaustive": self.exhaustive, "cannot_have": "any card outside `cards` (rows complete)" if self.exhaustive else [],
                "unknown_mass": round(self.unknown_mass, 3), "rows_read": self.rows_read, "rows_complete": self.rows_complete,
                "rounds": rounds, "seen": dict(self.seen), "unexplained_seen": list(self.unexplained),
                "p_pass": self.p_pass, "split_evidence": self.evidence}


def load_opp_deck(doc: dict) -> OppDeck:
    """Rebuild an OppDeck from a saved state/draft_opp_deck.json document (rows + passed are stored for that)."""
    o = doc.get("opponent") or {}
    deck = OppDeck([r["row"] for r in o.get("rounds") or []], doc.get("passed") or [], o.get("split_evidence"), o.get("p_pass"))
    return deck.observe(o.get("seen") or {})


# ------------------------------------------------------------------------------------------------------------------ our plan
def _answers_to(threat: str, deck: list) -> list:
    """Cards of `deck` that answer `threat`: draft.json countered_by first, then a role match (tank killer / air / swarm / building target)."""
    ctr = _counters_of(threat)
    tags = card_tags(threat)
    out = []
    for c in deck:
        if _nm(c) == _nm(threat):
            continue
        ct = card_tags(c)
        why = None
        if _nm(c) in ctr:
            why = "listed counter"
        elif "tank_threat" in tags and ("tank_killer" in ct or ("building_defense" in ct and "building" in ct)):
            why = "tank killer"
        elif "air_threat" in tags and ("air_defense" in ct):
            why = "air defence"
        elif "swarm" in tags and ("swarm_clear" in ct or "splash" in ct):
            why = "swarm clear"
        elif "building_target" in tags and "building" in ct and "win_condition" not in ct:
            why = "building defence"
        elif "win_condition" in tags and "building_defense" in ct:
            why = "building defence"
        if why:
            out.append({"card": c, "why": why})
    return out


def draft_strategy(our_deck: Iterable[str], opp: OppDeck, min_p: float = 0.2) -> dict:
    """In-match plan for `our_deck` against the opponent's likely deck (structured, no I/O)."""
    deck = [c for c in our_deck if c]
    tags = {c: card_tags(c) for c in deck}
    costs = {c: cost_of(c) for c in deck}
    known_costs = [v for v in costs.values() if v is not None]
    avg = round(sum(known_costs) / len(known_costs), 2) if known_costs else None
    wcs = [c for c in deck if "win_condition" in tags[c] and "spell" not in tags[c]]
    wcs.sort(key=lambda c: (-tier_of(c), costs.get(c) or 9))
    primary = wcs[0] if wcs else None
    secondary = wcs[1] if len(wcs) > 1 else None
    spells = [c for c in deck if "spell" in tags[c]]
    support = [c for c in deck if c not in wcs and c not in spells]

    pc = costs.get(primary) if primary else None
    heavy = bool(primary and (pc is not None and pc >= 5 or "tank" in tags[primary]))
    if primary is None:
        style, when = "defend_counter", "no win condition drafted: defend, then counter-push with the best surviving troop"
    elif heavy:
        style, when = "beatdown", "build the push behind the tower at 8+ elixir; play the tank at the back, support after it crosses the river"
    else:
        style, when = "bridge_pressure", "cycle the win condition on punish windows (opponent just spent 5+ elixir), always with one cheap support card"
    push = [c for c in support if any(r in tags[c] for r in ("support", "swarm_clear", "splash", "tank_killer", "mini_tank"))][:3]

    threats = []
    for c, p in opp.probs().items():
        if p < min_p:
            continue
        t = card_tags(c)
        if not (t & {"win_condition", "tank_threat", "air_threat", "swarm", "building_target", "tank"}):
            continue
        ans = _answers_to(c, deck)
        threats.append({"card": c, "p": p, "tags": sorted(t), "our_answers": ans, "gap": not ans,
                        "note": ("no clear answer in our deck: use the tower plus the cheapest trade and keep a spell for it" if not ans
                                 else f"answer with {ans[0]['card']}" + (f" (or {ans[1]['card']})" if len(ans) > 1 else ""))})
    threats.sort(key=lambda x: (-x["p"], x["card"]))

    spell_plan = []
    probs = opp.probs()
    for s in spells:
        use = SPELL_USE.get(s) or {"cards": [], "tags": ["swarm"] if "small_spell" in tags[s] else [], "note": "keep for the card it answers"}
        targets = []
        for c, p in probs.items():
            if p < 0.1 or c == s:
                continue
            if c in use["cards"] or (use["tags"] and set(use["tags"]) & card_tags(c)):
                targets.append({"card": c, "p": p})
        targets.sort(key=lambda x: (-x["p"], x["card"]))
        spell_plan.append({"spell": s, "cost": costs.get(s), "save_for": targets[:5], "note": use["note"],
                           "save": bool(targets) and targets[0]["p"] >= 0.3})

    counters_to_us = []
    for c in deck:
        for oc, p in probs.items():
            if p >= 0.15 and _nm(oc) in _counters_of(c):
                counters_to_us.append({"our_card": c, "their_card": oc, "p": p,
                                       "primary": c == primary or c == secondary})
    counters_to_us.sort(key=lambda x: (not x["primary"], -x["p"]))

    hints = []
    if primary:
        blockers = [x for x in counters_to_us if x["our_card"] == primary]
        if blockers:
            b = blockers[0]
            hints.append(f"{b['their_card']} ({b['p']:.0%}) counters our {primary}: bait it with a cheaper card first, push when it is out of the cycle")
        else:
            hints.append(f"no likely counter to {primary} in their rows: it is our main push")
    for t in threats[:3]:
        hints.append(f"{t['card']} ({t['p']:.0%}): {t['note']}")
    for sp in spell_plan:
        if sp["save"]:
            hints.append(f"save {sp['spell']} for {sp['save_for'][0]['card']} ({sp['save_for'][0]['p']:.0%})")
    oe = opp.expected_elixir()
    if avg is not None and oe is not None and oe - avg >= 0.4:
        hints.append(f"their deck is heavier ({oe} vs {avg}): cycle faster and punish their expensive plays")
    elif avg is not None and oe is not None and avg - oe >= 0.4:
        hints.append(f"our deck is heavier ({avg} vs {oe}): do not spend into a quick counter-push")
    return {"our": {"deck": deck, "avg_elixir": avg, "win_conditions": wcs, "spells": spells, "support": support},
            "plan": {"style": style, "primary_wc": primary, "secondary_wc": secondary, "push_with": push, "when": when},
            "their_threats": threats, "spell_plan": spell_plan, "play_around": counters_to_us, "hints": hints,
            "confidence": round(min(1.0, opp.rows_complete / PICKS) * (1.0 if opp.p_pass == 0 else 0.7), 2)}


# ------------------------------------------------------------------------------------------------------------------ analysis and storage
def analyze(draft: dict, seen: Optional[dict] = None, now: Optional[float] = None) -> dict:
    """Full result for one parsed draft (see `parse_drafts`): our deck, the opponent model, the strategy. `seen` = cards seen in the battle."""
    opp = OppDeck.from_draft(draft)
    if seen:
        opp.observe(seen)
    ours = [c for c in draft["deck"] if c]
    d = opp.to_dict()
    return {"version": VERSION, "wall": time.time() if now is None else now, "time": time.strftime("%Y-%m-%d %H:%M:%S"),
            "source": "draft_intel", "draft": {"start": draft.get("start"), "end": draft.get("end"), "complete": draft["complete"],
                                               "partial": draft["partial"], "rounds": len(draft["rounds"])},
            "our_deck": ours, "passed": [r["passed"] for r in draft["rounds"]], "opponent": d,
            "strategy": draft_strategy(ours, opp)}


def save(result: dict, path: Path = OPP_DECK_PATH) -> Optional[Path]:
    """Atomic write (os.replace), like draftflow.write_draft_deck. Returns the path or None."""
    try:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(path.suffix + f".{os.getpid()}.tmp")
        tmp.write_text(json.dumps(result, indent=1), encoding="utf-8")
        os.replace(tmp, path)
        return path
    except OSError:
        return None


def write_from_log(log_path: Path = LOG_PATH, out_path: Path = OPP_DECK_PATH, now: Optional[float] = None) -> Optional[dict]:
    """Parse the log, analyse the LAST draft (complete or interrupted-with-rows) and write state/draft_opp_deck.json. Never raises; returns the result.

    HOOK (draftflow.DraftRunner._finish, after `self.log({... "event": "draft_complete" ...})`, because this reads that record from the log):
        try:
            from . import draft_intel
            draft_intel.write_from_log(LOG_PATH, ROOT / "state" / "draft_opp_deck.json")
        except Exception:
            pass
    The file is written next to state/draft_deck.json (same moment, same 'wall' clock) so the same freshness rule (FRESH_S, 480 s) binds it to the
    match that follows. A partial draft (battle started early) is written too, with `strategy.confidence` scaled down by the rows that were read."""
    try:
        d = latest_draft(_read_log(Path(log_path)), complete_only=False)
        if d is None or not d["rounds"]:
            return None
        res = analyze(d, now=now)
        if d.get("end"):
            res["wall"] = float(d["end"]) if now is None else res["wall"]
        save(res, out_path)
        return res
    except Exception:
        return None


def load_fresh(path: Path = OPP_DECK_PATH, battle_wall: Optional[float] = None, max_age_s: float = FRESH_S) -> Optional[OppDeck]:
    """The saved opponent deck when it was written at most `max_age_s` before `battle_wall` (default: now), else None."""
    try:
        doc = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    bw = time.time() if battle_wall is None else battle_wall
    if not 0 <= bw - float(doc.get("wall") or 0) <= max_age_s:
        return None
    try:
        return load_opp_deck(doc)
    except Exception:
        return None


# ------------------------------------------------------------------------------------------------------------------ validation against matches
def seen_from_events(events: Iterable[dict]) -> dict:
    """{card: sightings} of the opponent's cards in a match's events (enemy_deploy 'card' when named, else every typed name of the deploy)."""
    out: dict = {}
    for e in events:
        if e.get("type") != "enemy_deploy":
            continue
        names = [e["card"]] if isinstance(e.get("card"), str) and e["card"] else [t for t in (e.get("types") or []) if isinstance(t, str)]
        for n in set(names):
            out[n] = out.get(n, 0) + 1
    return out


def read_events(match_dir: Path) -> list:
    out = []
    try:
        with (Path(match_dir) / "events.jsonl").open(encoding="utf-8", errors="replace") as f:
            for line in f:
                line = line.strip()
                if line:
                    try:
                        out.append(json.loads(line))
                    except ValueError:
                        pass
    except OSError:
        pass
    return out


def match_for_draft(draft: dict, index_rows: list, max_gap_s: float = 300.0) -> Optional[dict]:
    """The first logged match that starts within `max_gap_s` after the draft completed."""
    end = draft.get("end")
    if not end:
        return None
    c = [m for m in index_rows if isinstance(m.get("wall_start"), (int, float)) and -5 <= m["wall_start"] - end <= max_gap_s]
    return min(c, key=lambda m: m["wall_start"]) if c else None


def validate(log_path: Path = LOG_PATH, matches_dir: Path = MATCHES_DIR) -> list:
    """For every complete draft with opponent rows and a bound match: how well did the rows / the model predict the cards the opponent was seen
    playing? Per draft: seen cards, how many are inside the pool, the model probability before and after (leave-nothing-out: the 'before' number is
    the prior from the rows only, which is what the battle start has), the mean probability of the 12 most likely cards that WERE seen vs not."""
    recs = _read_log(Path(log_path))
    try:
        idx = [json.loads(line) for line in (Path(matches_dir) / "index.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]
    except (OSError, ValueError):
        idx = []
    out = []
    for d in parse_drafts(recs):
        if not d["complete"] or sum(1 for r in d["rounds"] if any(r["opp_row"])) < 4:
            continue
        m = match_for_draft(d, idx)
        if m is None:
            continue
        seen = seen_from_events(read_events(Path(matches_dir) / m["path"]))
        if not seen:
            continue
        opp = OppDeck.from_draft(d)
        probs = opp.probs()
        pool = set(probs)
        inside = [c for c in seen if c in pool]
        fam_inside = [c for c in seen if c not in pool and any(c in f and (f - {c}) & pool for f in FAMILIES)]
        prior = {c: opp.p_has(c) for c in seen}
        random_p = PICKS / pool_size()
        opp.observe(seen)
        out.append({"match": m["name"], "result": m.get("result"), "draft_end": d["end"], "rows_read": opp.rows_read, "rows_complete": opp.rows_complete,
                    "pool_size": len(pool), "seen": seen, "seen_in_pool": sorted(inside), "seen_via_family": sorted(fam_inside),
                    "seen_outside": sorted(c for c in seen if c not in inside and c not in fam_inside),
                    "mean_p_seen_prior": round(sum(prior[c] for c in inside) / len(inside), 3) if inside else None,
                    "random_baseline_p": round(random_p, 3), "pool_vs_random": round(len(pool) / pool_size(), 3),
                    "p_pass": opp.p_pass, "split_evidence": opp.evidence,
                    "top8_likely": [x["card"] for x in OppDeck.from_draft(d).likely_deck()]})
    return out


def main(argv: Optional[list] = None) -> int:
    import argparse
    ap = argparse.ArgumentParser(description="Opponent deck intelligence from the Triple Draft log (offline).")
    ap.add_argument("--log", default=str(LOG_PATH))
    ap.add_argument("--out", default=None, help="write the analysis of the last draft here (default: print only)")
    ap.add_argument("--validate", action="store_true", help="compare the rows with the cards seen in the bound matches")
    a = ap.parse_args(argv)
    if a.validate:
        print(json.dumps(validate(Path(a.log)), indent=1))
        return 0
    res = write_from_log(Path(a.log), Path(a.out)) if a.out else None
    if res is None:
        d = latest_draft(_read_log(Path(a.log)), complete_only=False)
        res = analyze(d) if d else {}
    print(json.dumps(res, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
