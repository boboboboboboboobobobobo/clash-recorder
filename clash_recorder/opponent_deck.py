"""Opponent hand and elixir model (pure Python, standard library only).

PROVENANCE AND STATUS (read notes/opponent_model.md for the long version)
- Cycle rule: 8-card deck, 4 in hand, 1 "next", 3 queued; a played card goes to the back of the queue.
  Derivation (verified by simulation in tests/test_opponent_deck.py, rules sources below): order the 8 cards as
  [hand x4, next, q1, q2, q3]. Playing hand card c removes it and appends it at the back, so the new hand is the
  other three plus the old "next". Hence the 4 cards NOT in hand are always exactly the last 4 plays (once 4 plays
  have happened), a card played m plays ago (m = 0 is the latest play) is out of hand iff m <= 3, and it is back in
  hand after 4 - m more plays. It can be played again at the earliest on play a+5.
  Sources for the rule: RoyaleAPI "4-Card Cycle" blog (royaleapi.com/blog/four-card-cycle) and the cycle-time
  calculator at west-games.com/?p=31829 (found by web search 2026-11-25, third-party, rule text only), plus the
  lead's videos. NOT checked against a live match in this repo.
- Elixir: start 5, cap 10, 2.8 s/elixir single (our logs measure 2.87 s, n=38; VERIFIED on our timelines).
  Double 1.4 s from 120 s is stated by the same calculator page (not by our logs). Triple (0.9333 s from 240 s)
  is from memory only: UNVERIFIED. All rates are constructor parameters.
- Costs come from cards.json (nine observed on this account, the rest memory) or an assumed cost, labeled.
- Everything about the opponent's hand is an inference from detected deployments; a missed play (spells, hidden
  or untyped cards that were never seen) shifts the cycle and is the main way "certain" can be wrong.
"""
from __future__ import annotations

from typing import Any, Iterable, Optional

from . import cards as cards_mod

DECK_SIZE = 8
HAND_SIZE = 4

# Recorder troop type -> card name. ASSUMPTION: "Goblins" is the 2-elixir Goblins card (the unit type cannot
# distinguish Goblins from Spear Goblins/Goblin Gang); a Tombstone's skeletons also read as "Skeletons".
TYPE_TO_CARD = {
    "Giant": "Giant", "Mini P.E.K.K.A": "Mini P.E.K.K.A", "Minions": "Minions", "Goblins": "Goblins",
    "Skeletons": "Skeletons", "Bomber": "Bomber", "Tombstone": "Tombstone",
}
SKELETON_ARMY_UNITS = 8   # same threshold as opponent.group_cost


def deploy_to_cards(types: Iterable[str], units: int = 1) -> list[Optional[str]]:
    """Map one logged enemy_deploy to the plays it represents.

    No typed units -> [None] (one untyped play). Each distinct known type is one play of that card (a cluster
    of several Mini P.E.K.K.A badges is ONE card, not several). Skeletons with >= 8 units are a Skeleton Army.
    Unknown type strings (not in TYPE_TO_CARD) are ignored; if nothing known remains the play is untyped.
    """
    out: list[Optional[str]] = []
    for t in dict.fromkeys(types or []):
        name = TYPE_TO_CARD.get(t)
        if name == "Skeletons" and units >= SKELETON_ARMY_UNITS:
            name = "Skeleton Army"
        if name:
            out.append(name)
    return out or [None]


class OpponentDeck:
    """What we can infer about the opponent's deck cycle from plays."""

    def __init__(self, reject_violations: bool = False) -> None:
        # reject_violations: drop a typed play of a card still inside the last 4 plays (impossible under the
        # cycle rule, so most likely a re-detection or a spawned troop). Heuristic, off by default here.
        self.reject_violations = reject_violations
        self.dropped = 0
        self.history: list[Optional[str]] = []     # every play in order; None = detected but untyped
        self.times: list[float] = []
        self.seen: list[str] = []                  # distinct typed cards in first-seen order (<= 8)
        self.anomalies: list[dict[str, Any]] = []  # contradictions with the cycle rule

    # ---- input -----------------------------------------------------------------------------------------
    def observe_play(self, card: Optional[str], t: float = 0.0, cost: Optional[float] = None) -> bool:
        """Record one play; returns False if it was dropped (reject_violations only).
        card=None means a deployment that could not be typed (it still uses a hand slot).
        `cost` is accepted for interface symmetry with OpponentElixir and ignored here."""
        idx = len(self.history)
        if card is not None and self.reject_violations and card in self.history[-HAND_SIZE:]:
            self.dropped += 1
            self.anomalies.append({"i": idx, "t": t, "kind": "dropped_replay", "card": card})
            return False
        if card is not None:
            if card not in self.seen:
                if len(self.seen) >= DECK_SIZE:
                    self.anomalies.append({"i": idx, "t": t, "kind": "ninth_card", "card": card})
                    card = None            # cannot be a 9th card: a misread, keep the slot but forget the name
                else:
                    self.seen.append(card)
            if card is not None and card in self.history[-HAND_SIZE:]:
                # Impossible under the cycle rule: an earlier play was missed/misread, or this one is.
                self.anomalies.append({"i": idx, "t": t, "kind": "replayed_within_4", "card": card})
        self.history.append(card)
        self.times.append(t)
        return True

    # ---- counts ----------------------------------------------------------------------------------------
    @property
    def plays(self) -> int:
        return len(self.history)

    @property
    def unknown_plays(self) -> int:
        return sum(1 for c in self.history if c is None)

    def unknown_in_window(self, slack: int = 0) -> int:
        return sum(1 for c in self._window(slack) if c is None)

    def unseen_slots(self) -> int:
        """Deck slots whose card has never been seen (assumes the deck has 8 distinct cards)."""
        return DECK_SIZE - len(self.seen)

    def cycle_known(self) -> bool:
        return len(self.seen) >= DECK_SIZE

    # ---- hand reasoning --------------------------------------------------------------------------------
    def _window(self, slack: int = 0) -> list[Optional[str]]:
        """Last (4 - slack) plays. `slack` = number of plays you suspect were never detected: each one makes the
        oldest play in the window possibly already back in hand."""
        n = max(0, HAND_SIZE - max(0, slack))
        return self.history[-n:] if n else []

    def certainly_out(self, slack: int = 0) -> set[str]:
        """Typed cards certainly NOT in hand: played within the last 4 plays (untyped plays count as plays).
        Exact when every play was detected (slack=0); needs no knowledge of the other cards."""
        return {c for c in self._window(slack) if c is not None}

    def _typed_window(self, slack: int = 0) -> int:
        return len(self.certainly_out(slack))

    def p_in_hand(self, card: str, slack: int = 0) -> float:
        """Probability `card` is in hand now.

        0 if in the window. Otherwise 4 / (8 - t) where t = distinct typed cards in the window. Assumption: the
        8 - t cards that are not typed-out (including the cards of untyped plays and cards never seen) are
        exchangeable, so the 4 hand slots are a uniform draw among them. With a fully typed window of 4 this
        gives 1.0 (the hand is exactly the other 4 cards); each untyped play in the window lowers it to
        4/(4+j). Before 4 plays it is 4/(8-p) (p plays so far). Sums to 4 over the 8 deck slots."""
        if card in self.certainly_out(slack):
            return 0.0
        return HAND_SIZE / (DECK_SIZE - self._typed_window(slack))

    def p_unseen_in_hand(self, slack: int = 0) -> float:
        """Probability that one particular never-seen deck slot is in hand (same uniform assumption)."""
        return HAND_SIZE / (DECK_SIZE - self._typed_window(slack))

    def certainly_in_hand(self, slack: int = 0) -> set[str]:
        """Seen cards with probability 1: the window is 4 distinct typed cards, so the hand is the other four."""
        if self._typed_window(slack) == HAND_SIZE and len(self._window(slack)) == HAND_SIZE:
            return {c for c in self.seen if c not in self.certainly_out(slack)}
        return set()

    def possibly_in_hand(self, slack: int = 0) -> set[str]:
        """Seen cards that could be in hand: all seen cards except the certainly-out ones."""
        return set(self.seen) - self.certainly_out(slack)

    def expected_unseen_in_hand(self, slack: int = 0) -> float:
        return self.unseen_slots() * self.p_unseen_in_hand(slack)

    def confidence(self, slack: int = 0) -> float:
        """Share of the 4 hand slots whose card is named with certainty: 1.0 = hand fully known. Falls by 0.25 per
        untyped play in the last 4 plays (and per unseen deck card that would have to fill the hand)."""
        return len(self.certainly_in_hand(slack)) / HAND_SIZE

    def hand_probabilities(self, slack: int = 0) -> dict[str, float]:
        return {c: self.p_in_hand(c, slack) for c in self.seen}

    # ---- future ----------------------------------------------------------------------------------------
    def plays_until_return(self, card: str) -> Optional[int]:
        """Opponent plays needed until `card` is back in hand: 0 if possibly already in hand, else 4 - m.
        None if never seen."""
        if card not in self.seen:
            return None
        recent = self.history[-HAND_SIZE:]
        for m, c in enumerate(reversed(recent)):
            if c == card:
                return HAND_SIZE - m
        return 0

    def next_return(self, k: int) -> list[str]:
        """Typed cards that will be back in hand within k more plays, in return order (earliest first).
        Untyped window slots return too but cannot be named; see next_return_slots."""
        return [c for c in self.next_return_slots(k) if c is not None]

    def next_return_slots(self, k: int) -> list[Optional[str]]:
        """Like next_return but keeps None for untyped plays (one entry per returning slot)."""
        recent = self.history[-HAND_SIZE:]
        out: list[Optional[str]] = []
        for m in range(len(recent)):                      # oldest play first
            m_ago = len(recent) - 1 - m
            if HAND_SIZE - m_ago <= k:
                out.append(recent[m])
        return out

    def snapshot(self, slack: int = 0) -> dict[str, Any]:
        return {
            "plays": self.plays, "unknown_plays": self.unknown_plays,
            "seen": list(self.seen), "unseen_slots": self.unseen_slots(), "cycle_known": self.cycle_known(),
            "certainly_out": sorted(self.certainly_out(slack)),
            "certainly_in_hand": sorted(self.certainly_in_hand(slack)),
            "possibly_in_hand": sorted(self.possibly_in_hand(slack)),
            "p_in_hand": {c: round(p, 2) for c, p in self.hand_probabilities(slack).items()},
            "confidence": self.confidence(slack), "anomalies": len(self.anomalies),
            "last_plays": self.history[-HAND_SIZE:],
        }


# ---------------------------------------------------------------------------------------------------------
DEFAULT_PHASES = ((0.0, 2.8), (120.0, 1.4), (240.0, 0.9333))   # (from game second, seconds per elixir)
RISKY_P = 0.75             # P(any counter in hand) at which key_counter_tracker says risky (tunable)
ASSUMED_COST = 4.0          # LABELED ASSUMPTION for a play with no known card and no cost hint
LO_UNKNOWN_COST = 5.0       # low band spends at least this on an unknown play
HI_UNKNOWN_COST = 2.0       # high band spends at most this on an unknown play


class OpponentElixir:
    """Opponent elixir estimate with low <= mid <= high.

    Known cards are charged their cards.json cost in all three bands. Unknown plays are charged `cost`
    (the recorder's assumed_cost hint, else ASSUMED_COST) in mid, at least 5 in low, at most 2 in high.
    Phases are (from_game_second, seconds_per_elixir); only the first is verified by our logs.
    """

    def __init__(self, kb: Optional[dict[str, Any]] = None, phases=DEFAULT_PHASES, start: float = 5.0,
                 cap: float = 10.0, clock_offset_s: float = 0.0, assumed_cost: float = ASSUMED_COST) -> None:
        self.kb = kb if kb is not None else cards_mod.load()
        self.phases = tuple(sorted(phases))
        self.cap = cap
        self.clock_offset_s = clock_offset_s
        self.assumed_cost = assumed_cost
        self.lo = self.mid = self.hi = float(start)
        self.last_t: Optional[float] = None
        self.wasted_mid = 0.0       # elixir the mid estimate lost to the cap (leaking)
        self.at_cap_mid = False
        self.overdrafts = 0         # plays whose cost exceeded the mid estimate before paying (estimate drift)
        self.spent: list[dict[str, Any]] = []

    # ---- regen -----------------------------------------------------------------------------------------
    def rate_at(self, game_s: float) -> float:
        rate = self.phases[0][1]
        for frm, r in self.phases:
            if game_s >= frm:
                rate = r
        return rate

    def regen(self, g0: float, g1: float) -> float:
        """Elixir regenerated between game seconds g0 and g1, exact over phase boundaries."""
        if g1 <= g0:
            return 0.0
        bounds = [frm for frm, _ in self.phases if g0 < frm < g1] + [g1]
        total, g = 0.0, g0
        for b in bounds:
            total += (b - g) / self.rate_at(g)
            g = b
        return total

    def advance(self, t: float) -> None:
        """Move the clock to recorder time t (earlier or equal times are ignored)."""
        if self.last_t is None:
            gained = self.regen(0.0, self.clock_offset_s + t) if (self.clock_offset_s + t) > 0 else 0.0
            self.last_t = t
        else:
            if t <= self.last_t:
                return
            gained = self.regen(self.last_t + self.clock_offset_s, t + self.clock_offset_s)
            self.last_t = t
        raw_mid = self.mid + gained
        if raw_mid > self.cap:
            self.wasted_mid += raw_mid - self.cap
        self.lo = min(self.cap, self.lo + gained)
        self.mid = min(self.cap, self.mid + gained)
        self.hi = min(self.cap, self.hi + gained)
        self.at_cap_mid = self.mid >= self.cap - 1e-9

    # ---- spending --------------------------------------------------------------------------------------
    def card_cost(self, card: Optional[str]) -> tuple[float, bool]:
        """(cost, known) for a card name; the assumed cost when the card is None or not in cards.json."""
        c = cards_mod.cost(self.kb, card) if card else None
        return (float(c), True) if c is not None else (self.assumed_cost, False)

    def observe_play(self, card: Optional[str], t: float, cost: Optional[float] = None) -> None:
        self.advance(t)
        known_cost = cards_mod.cost(self.kb, card) if card else None
        if known_cost is not None:
            lo_c = mid_c = hi_c = float(known_cost)
            known = True
        else:
            mid_c = float(cost) if cost is not None else self.assumed_cost
            lo_c, hi_c, known = max(LO_UNKNOWN_COST, mid_c), min(HI_UNKNOWN_COST, mid_c), False
        if known and self.mid < mid_c - 0.5:
            self.overdrafts += 1
        self.lo = max(0.0, self.lo - lo_c)
        self.mid = max(0.0, self.mid - mid_c)
        self.hi = max(0.0, self.hi - hi_c)
        self.at_cap_mid = False
        self.spent.append({"t": t, "card": card, "cost": mid_c, "known": known})

    # ---- queries ---------------------------------------------------------------------------------------
    def band(self) -> tuple[float, float, float]:
        return (self.lo, self.mid, self.hi)

    def leaking(self) -> bool:
        """True when the mid estimate is sitting at the cap: they are wasting regeneration."""
        return self.at_cap_mid

    def certainly_leaking(self) -> bool:
        return self.lo >= self.cap - 1e-9

    def can_afford(self, card_name: str) -> str:
        """'yes' if even the low estimate covers it, 'no' if even the high estimate does not, else 'maybe'."""
        c, _ = self.card_cost(card_name)
        if self.lo >= c:
            return "yes"
        if self.hi < c:
            return "no"
        return "maybe"

    def _time_to_reach(self, start: float, need: float, g0: float) -> float:
        """Seconds from game time g0 until elixir `start` has grown to `need` (inf if need > cap)."""
        if need <= start:
            return 0.0
        if need > self.cap + 1e-9:
            return float("inf")
        t, elixir, step = 0.0, start, 0.25
        while elixir < need - 1e-9 and t < 600:
            dt = step
            gain = self.regen(g0 + t, g0 + t + dt)
            if elixir + gain >= need:        # linear inside the step
                return t + dt * (need - elixir) / gain
            elixir += gain
            t += dt
        return t

    def elixir_when_card_returns(self, card_name: str, plays_until: int = 0,
                                 other_cost: Optional[float] = None) -> dict[str, Any]:
        """If the opponent plays the `plays_until` cards ahead of `card_name` as soon as they can afford them
        (each charged `other_cost`, default the assumed cost), when can they first PLAY `card_name`, and what would they hold?

        Returns {plays_until, chain_cost, earliest_playable_s (lo/mid/hi, seconds from the last advance()),
        card_cost}. A small earliest_playable_s means the card is a threat soon; inf means the chain is not
        reachable under the cap (they would have to leak or skip plays)."""
        cc, _ = self.card_cost(card_name)
        oc = float(other_cost) if other_cost is not None else self.assumed_cost
        chain = plays_until * oc + cc
        g0 = (self.last_t or 0.0) + self.clock_offset_s
        # sequential: pay each play when affordable; elixir cap makes the sum-of-costs shortcut wrong when > cap
        out = {}
        for name, e0 in (("lo", self.lo), ("mid", self.mid), ("hi", self.hi)):
            e, t = e0, 0.0
            for cost in [oc] * plays_until + [cc]:
                wait = self._time_to_reach(e, cost, g0 + t)
                if wait == float("inf"):
                    t = float("inf")
                    break
                gained = self.regen(g0 + t, g0 + t + wait)
                e = min(self.cap, e + gained) - cost
                t += wait
            out[name] = t
        return {"plays_until": plays_until, "chain_cost": chain, "card_cost": cc,
                "earliest_playable_s": {k: (None if v == float("inf") else round(v, 2)) for k, v in out.items()}}

    def snapshot(self) -> dict[str, Any]:
        return {"elixir_low": round(self.lo, 1), "elixir_est": round(self.mid, 1), "elixir_high": round(self.hi, 1),
                "leaking": self.leaking(), "wasted_est": round(self.wasted_mid, 1), "overdrafts": self.overdrafts}


# ---------------------------------------------------------------------------------------------------------
def key_counter_tracker(deck: OpponentDeck, win_condition: str = "Giant", kb: Optional[dict[str, Any]] = None,
                        slack: int = 0, unseen_counter_prior: Optional[float] = None) -> dict[str, Any]:
    """Are the cards that answer our win condition out of the opponent's hand?

    Counters = cards.json[cards][win_condition].answered_by (qualitative list; includes buildings/spells the
    recorder may never type). verdict:
      "safe"    every listed counter is certainly out of hand AND the deck is fully seen (nothing hidden)
      "risky"   a seen counter is certainly in hand, or P(any counter in hand) >= 0.75
      "unknown" otherwise (some counter possibly in hand or unseen slots could hold one)
    p_any_counter_in_hand = 1 - prod(1 - p_i) over seen counters, times (1 - q)^(expected unseen cards in hand)
    for unseen slots, q = unseen_counter_prior. APPROXIMATION: treats hand slots as independent. Default q =
    (listed counters not yet seen) / (cards in cards.json not yet seen): a prior over our 49-card table, not
    over the real game.
    """
    kb = kb if kb is not None else cards_mod.load()
    counters = list(kb["cards"].get(win_condition, {}).get("answered_by", []))
    seen = set(deck.seen)
    out_now = deck.certainly_out(slack)
    seen_counters = [c for c in counters if c in seen]
    certain_in = [c for c in seen_counters if c in deck.certainly_in_hand(slack)]
    possible = [c for c in seen_counters if c not in out_now]
    unseen_pool = [c for c in kb["cards"] if c not in seen]
    unseen_counters = [c for c in counters if c not in seen]
    if unseen_counter_prior is None:
        q = len(unseen_counters) / len(unseen_pool) if unseen_pool else 0.0
    else:
        q = unseen_counter_prior
    q = q if deck.unseen_slots() > 0 else 0.0
    p_none = 1.0
    for c in possible:
        p_none *= 1.0 - deck.p_in_hand(c, slack)
    p_none *= (1.0 - q) ** deck.expected_unseen_in_hand(slack)
    p_any = 1.0 - p_none
    if certain_in or p_any >= RISKY_P:
        verdict = "risky"
    elif not possible and deck.unseen_slots() == 0:
        verdict = "safe"
    else:
        verdict = "unknown"
    return {
        "win_condition": win_condition, "verdict": verdict, "p_any_counter_in_hand": round(p_any, 3),
        "counters_certainly_out": [c for c in seen_counters if c in out_now],
        "counters_possibly_in_hand": {c: round(deck.p_in_hand(c, slack), 2) for c in possible},
        "counters_certainly_in_hand": certain_in,
        "counters_not_seen": unseen_counters, "unseen_slots": deck.unseen_slots(),
        "unseen_counter_prior": round(q, 3),
        "returns_within_2_plays": [c for c in deck.next_return(2) if c in counters],
    }


class OpponentTracker:
    """Deck + elixir + counters behind one object: the thing the advisor should hold."""

    def __init__(self, kb: Optional[dict[str, Any]] = None, win_condition: str = "Giant",
                 reject_violations: bool = True, **elixir_kw: Any) -> None:
        self.kb = kb if kb is not None else cards_mod.load()
        self.deck = OpponentDeck(reject_violations)
        self.elixir = OpponentElixir(self.kb, **elixir_kw)
        self.win_condition = win_condition

    def observe_play(self, card: Optional[str], t: float, cost: Optional[float] = None) -> None:
        if self.deck.observe_play(card, t, cost):
            self.elixir.observe_play(card, t, cost)
        else:
            self.elixir.advance(t)

    def observe_deploy(self, t: float, types: Iterable[str] = (), units: int = 1,
                       assumed_cost: Optional[float] = None) -> None:
        """Feed one recorder `enemy_deploy` event (fields t, types, units, assumed_cost)."""
        for card in deploy_to_cards(types, units):
            self.observe_play(card, t, None if card else assumed_cost)

    def advance(self, t: float) -> None:
        self.elixir.advance(t)

    def counters(self, slack: int = 0) -> dict[str, Any]:
        return key_counter_tracker(self.deck, self.win_condition, self.kb, slack)

    def elixir_when_card_returns(self, card_name: str) -> dict[str, Any]:
        n = self.deck.plays_until_return(card_name)
        return self.elixir.elixir_when_card_returns(card_name, 0 if n is None else n)

    def snapshot(self) -> dict[str, Any]:
        return {"deck": self.deck.snapshot(), "elixir": self.elixir.snapshot(), "counters": self.counters()}
