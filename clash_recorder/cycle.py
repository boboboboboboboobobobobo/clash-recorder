"""Our own deck cycle tracker and cycle-play helpers (pure Python, standard library only).

PROVENANCE (long version: notes/cycle_research.md; numbers: data/cycle_rules.json)
- Rotation: 8 cards, order [hand x4, next, q1, q2, q3]. A played hand card leaves the hand, the old "next" takes its
  place and the played card goes to the BACK of the queue. Same rule as clash_recorder/opponent_deck.py. Sources:
  RoyaleAPI "4-Card Cycle" (search summary 2026-11-26; the page itself returned HTTP 403 to our fetch) and Ian77's
  counting video (notes/research_round2.md). Not checked in a live match here.
- Ordinary cards, multi-unit cards (Skeleton Army, Goblin Gang, Rascals, Minions) all use ONE slot per play.
  (Game knowledge, not from a fetched source.) Mirror, Champion and Clone exceptions are NOT modelled: see rules json.
- Cost sources: cards.json (kb["cards"][name]["cost"]) or a plain {name: cost} dict. Elixir reserve numbers are
  labelled assumptions in data/cycle_rules.json.

Interface (all plain dicts/lists, no I/O except `load_rules`):
    oc = OurCycle(deck, costs)            # deck: 8 names; costs {name: int}
    oc.sync(hand, next_card)              # call every frame with what the recorder reads
    oc.play(card)                         # call when we play a hand card (optional; sync also repairs)
    oc.queue_order()                      # [hand x4, next, q1, q2, q3]  (None = not yet known)
    oc.plays_until("Giant")               # (lo, hi) own plays until the card is in hand (0 = in hand)
    oc.cycle_cost_to("Giant")             # cheapest elixir to cycle back to it (excl. its own cost)
    oc.bait_plan("Giant", opp)            # who to play first, given the opponent's spell cycle
    elixir_reserve(...)                   # how much to hold back
"""
from __future__ import annotations

import itertools
import json
from pathlib import Path
from typing import Any, Iterable, Optional

DECK_SIZE = 8
HAND_SIZE = 4
RULES_PATH = Path(__file__).resolve().parent.parent / "data" / "cycle_rules.json"


def load_rules(path: Path = RULES_PATH) -> dict[str, Any]:
    with Path(path).open("r", encoding="utf-8") as f:
        return json.load(f)


def four_card_cycle_cost(costs: Iterable[int]) -> int:
    """RoyaleAPI "4-Card Cycle": sum of the four cheapest cards (least elixir to get back to any other card)."""
    return sum(sorted(costs)[:HAND_SIZE])


def deck_cycle_stats(deck: list[str], costs: dict[str, float]) -> dict[str, Any]:
    cs = [float(costs[c]) for c in deck]
    cyc = four_card_cycle_cost(cs)
    return {"avg_elixir": round(sum(cs) / len(cs), 3), "cycle4": cyc,
            "cycle_deck": cyc <= 7.0}   # RoyaleAPI search filter uses 4-card cycle <= 7.0


class OurCycle:
    """Tracks our own queue. `order` has 8 slots; None = a slot whose card we do not know yet."""

    def __init__(self, deck: list[str], costs: dict[str, float]) -> None:
        if len(set(deck)) != DECK_SIZE:
            raise ValueError("deck must be 8 distinct card names")
        self.deck = list(deck)
        self.costs = dict(costs)
        self.order: list[Optional[str]] = [None] * DECK_SIZE
        self.hand_known = False

    # ---- input ------------------------------------------------------------------------------------------
    def sync(self, hand: Iterable[Optional[str]], next_card: Optional[str] = None) -> None:
        """Adopt what the screen shows. Hand = up to 4 names (None for unreadable); next_card may be None.
        Queue knowledge learned from earlier plays is kept when still consistent."""
        h = [c for c in hand if c in self.deck]
        h = list(dict.fromkeys(h))
        nxt = next_card if next_card in self.deck and next_card not in h else None
        old_tail = self.order[5:] if self.hand_known else [None] * 3
        tail = [c if (c is not None and c not in h and c != nxt) else None for c in old_tail]
        head: list[Optional[str]] = list(h) + [None] * (HAND_SIZE - len(h))
        self.order = head + [nxt] + tail
        self.hand_known = len(h) >= 1
        self._resolve()

    def play(self, card: str) -> bool:
        """We played `card` from the hand. Returns False if it was not in the known hand (no change)."""
        hand = self.order[:HAND_SIZE]
        if card not in hand:
            return False
        rest = [c for c in hand if c != card]
        self.order = rest + self.order[HAND_SIZE:] + [card]
        self._resolve()
        return True

    def _resolve(self) -> None:
        """If exactly one unknown card is left for exactly one empty slot, place it."""
        for _ in range(3):
            missing = [c for c in self.deck if c not in self.order]
            empty = [i for i, c in enumerate(self.order) if c is None]
            if len(missing) == 1 and len(empty) == 1:
                self.order[empty[0]] = missing[0]
            else:
                break

    # ---- state ------------------------------------------------------------------------------------------
    @property
    def pool(self) -> list[str]:
        """Deck cards whose slot is not known."""
        return [c for c in self.deck if c not in self.order]

    def queue_order(self) -> list[Optional[str]]:
        return list(self.order)

    def hand(self) -> list[Optional[str]]:
        return list(self.order[:HAND_SIZE])

    def next_card(self) -> Optional[str]:
        return self.order[HAND_SIZE]

    def fully_known(self) -> bool:
        return all(c is not None for c in self.order)

    def _positions(self, card: str) -> list[int]:
        if card in self.order:
            return [self.order.index(card)]
        if card in self.pool:
            return [i for i, c in enumerate(self.order) if c is None]
        return []

    def plays_until(self, card: str) -> Optional[tuple[int, int]]:
        """(lo, hi) number of OWN plays until `card` is in hand. 0 if in hand, 1 if it is the next card, then
        position - 3 for the queue (positions 5..7 -> 2..4). A card whose slot is unknown gets a range.
        None if the card is not in the deck."""
        pos = self._positions(card)
        if not pos:
            return None
        ns = [0 if p < HAND_SIZE else p - 3 for p in pos]
        return (min(ns), max(ns))

    def can_play_after(self, card: str) -> Optional[tuple[int, int]]:
        """Same as plays_until: after that many plays the card is in hand and may be the next play."""
        return self.plays_until(card)

    # ---- cycle cost -------------------------------------------------------------------------------------
    def _cost(self, c: str) -> float:
        return float(self.costs.get(c, 3.0))

    def _min_cost(self, order: list[str], target: str) -> Optional[tuple[float, list[str]]]:
        """Cheapest sequence of hand plays (never the target) until the target is in hand, on a full order."""
        best: Optional[tuple[float, list[str]]] = None

        def rec(o: list[str], spent: float, path: list[str]) -> None:
            nonlocal best
            if target in o[:HAND_SIZE]:
                if best is None or spent < best[0]:
                    best = (spent, list(path))
                return
            if best is not None and spent >= best[0]:
                return
            for c in o[:HAND_SIZE]:
                rest = [x for x in o[:HAND_SIZE] if x != c]
                rec(rest + o[HAND_SIZE:] + [c], spent + self._cost(c), path + [c])

        rec(order, 0.0, [])
        return best

    def cycle_cost_to(self, card: str) -> Optional[dict[str, Any]]:
        """Cheapest elixir (excluding the target's own cost) to get `card` into hand by playing only hand cards.

        With unknown queue slots every arrangement of the unknown cards is tried: min / max / mean over them are
        returned (`exact` is True when the order is fully known; then `path` is the cheapest play sequence).
        Elixir only; see `cycle_seconds` for regeneration time."""
        if card not in self.deck:
            return None
        empty = [i for i, c in enumerate(self.order) if c is None]
        pool = self.pool
        if len(empty) != len(pool):
            return None
        results: list[tuple[float, list[str]]] = []
        for perm in itertools.permutations(pool):
            o = list(self.order)
            for i, c in zip(empty, perm):
                o[i] = c
            r = self._min_cost(o, card)  # type: ignore[arg-type]
            if r is not None:
                results.append(r)
        if not results:
            return None
        costs = [r[0] for r in results]
        best = min(results, key=lambda r: r[0])
        return {"card": card, "min": min(costs), "max": max(costs), "mean": round(sum(costs) / len(costs), 2),
                "exact": not empty, "path": best[1] if not empty else None,
                "plays": plays_len(results) if not empty else None}

    def cycle_seconds(self, card: str, seconds_per_elixir: float = 2.8) -> Optional[dict[str, float]]:
        """Regeneration seconds needed to pay the cycle cost (assumes you start at 0 spare elixir; subtract what
        you already hold: seconds = max(0, cost - elixir) * rate). Rate 2.8 s single, 1.4 s double."""
        c = self.cycle_cost_to(card)
        if c is None:
            return None
        return {"min": round(c["min"] * seconds_per_elixir, 1), "max": round(c["max"] * seconds_per_elixir, 1)}

    def hand_after(self, plays: int) -> list[Optional[str]]:
        """Hand if the next `plays` plays are the cheapest hand cards each time (ties: first in hand). Unknown
        slots stay None. Useful for "what will I have after two cycles"."""
        o = list(self.order)
        for _ in range(plays):
            hand = [c for c in o[:HAND_SIZE] if c is not None]
            if not hand:
                break
            c = min(hand, key=lambda x: self._cost(x))
            o = [x for x in o[:HAND_SIZE] if x != c] + o[HAND_SIZE:] + [c]
        return o[:HAND_SIZE]

    # ---- baiting ----------------------------------------------------------------------------------------
    def bait_plan(self, target: str, opp: dict[str, Any], rules: Optional[dict[str, Any]] = None,
                  elixir: Optional[float] = None) -> dict[str, Any]:
        """Which card to play first so the opponent's spell is gone when `target` goes down.

        `opp` is a plain dict shaped like OpponentDeck.snapshot()/OpponentTracker.snapshot()["deck"]:
          certainly_out: [names]     typed cards played within the last 4 plays (cannot be in hand)
          p_in_hand: {name: p}       probability each seen card is in hand now
          seen: [names]              distinct typed cards seen so far
          last_plays: [name|None]    the last <= 4 plays, newest last (gives how many plays until a spell returns)
          band: (lo, mid, hi)        optional opponent elixir band (copy of OpponentElixir.band())
        Spells that threaten `target` come from rules["spell_hits"] (assumption table).
        Verdict: "go" (no threatening spell can be in hand), "bait" (play `bait` first), "wait" (spell likely in
        hand but nothing in our hand baits it: cycle), "unknown" (spells not seen, opponent deck mostly unseen).
        """
        rules = rules or load_rules()
        hits = rules["spell_hits"]
        spell_cost = rules["spell_costs"]
        out = set(opp.get("certainly_out", []))
        seen = set(opp.get("seen", []))
        p_in = opp.get("p_in_hand", {})
        last = list(opp.get("last_plays", []))
        threats = [s for s, names in hits.items() if target in names]
        info: list[dict[str, Any]] = []
        for s in threats:
            if s in out:
                m = len(last) - 1 - max(i for i, c in enumerate(last) if c == s) if s in last else 0
                info.append({"spell": s, "state": "out", "safe_opponent_plays": HAND_SIZE - m})
            elif s in seen:
                info.append({"spell": s, "state": "maybe", "p": round(float(p_in.get(s, 0.5)), 2)})
            else:
                info.append({"spell": s, "state": "unseen"})
        out_plan: dict[str, Any] = {"target": target, "threats": info, "bait": None, "verdict": "go",
                                    "reason": "no listed spell threatens it", "bait_candidates": []}
        if not threats:
            return out_plan
        live = [i for i in info if i["state"] != "out"]
        if not live:
            out_plan["reason"] = "all threatening spells seen and out of hand"
            return out_plan
        seen_live = [i for i in live if i["state"] == "maybe"]
        pmax = max([i["p"] for i in seen_live], default=0.0)
        # candidate baits: hand cards (not the target) that a live spell hits and that cost <= that spell
        cands: list[tuple[float, str, str]] = []
        hand = [c for c in self.order[:HAND_SIZE] if c and c != target]
        for c in hand:
            for i in live:
                s = i["spell"]
                if c in hits[s] and self._cost(c) <= spell_cost.get(s, 4):
                    if elixir is None or self._cost(c) <= elixir:
                        cands.append((self._cost(c), c, s))
        cands.sort()
        out_plan["bait_candidates"] = [{"card": c, "spell": s, "cost": k} for k, c, s in cands]
        if seen_live and pmax >= rules["bait_p_threshold"]:
            if cands:
                out_plan.update(verdict="bait", bait=cands[0][1],
                                reason=f"{cands[0][2]} likely in hand (p={pmax}); bait it with {cands[0][1]} first")
            else:
                out_plan.update(verdict="wait", reason="spell likely in hand and no cheaper card in hand baits it")
        elif seen_live:
            out_plan.update(verdict="unknown", reason=f"spell possibly in hand (p={pmax})")
            if cands:
                out_plan["bait"] = cands[0][1]
        else:
            out_plan.update(verdict="unknown", reason="threatening spells not seen yet; opponent deck partly hidden")
        return out_plan

    # ---- snapshot ---------------------------------------------------------------------------------------
    def snapshot(self) -> dict[str, Any]:
        return {"order": self.queue_order(), "pool": self.pool, "fully_known": self.fully_known(),
                "plays_until": {c: self.plays_until(c) for c in self.deck}}


def plays_len(results: list[tuple[float, list[str]]]) -> int:
    return min(len(r[1]) for r in results)


# ---------------------------------------------------------------------------------------------------------
def elixir_reserve(own_elixir: float, hand: Iterable[Optional[str]], costs: dict[str, float], match_s: float,
                   win_condition: Optional[str] = None, opp_band: Optional[tuple[float, float, float]] = None,
                   rules: Optional[dict[str, Any]] = None) -> dict[str, Any]:
    """Recommended elixir to hold back, plus a leak flag. Every threshold is an ASSUMPTION from
    data/cycle_rules.json (reserve section), with the source videos noted there.

    reserve: elixir to keep after the next play so one cheap answer stays castable (single elixir: cheapest
             non-win-condition card in hand; double/triple: 0 because regeneration refills).
    leak:    True when own_elixir >= leak_at (default 9.5) and a card in hand is castable: play the cheapest.
    punish:  True when the opponent's high estimate is <= punish_opp_high: the reserve drops to 0.
    """
    rules = rules or load_rules()
    r = rules["reserve"]
    hand_cards = [c for c in hand if c]
    defence = [float(costs.get(c, 3.0)) for c in hand_cards if c != win_condition] or [3.0]
    cheapest = min([float(costs.get(c, 3.0)) for c in hand_cards] or [3.0])
    phase = "single" if match_s < 120 else ("double" if match_s < 240 else "triple")
    reserve = min(defence) if phase == "single" else (0.0 if phase == "triple" else r["double_reserve"])
    punish = bool(opp_band) and opp_band[2] <= r["punish_opp_high"]
    if punish:
        reserve = 0.0
    elif opp_band and opp_band[0] >= r["opp_full_low"] and phase == "single":
        reserve += 1.0
    leak = own_elixir >= r["leak_at"] and own_elixir >= cheapest
    opening = match_s < r["opening_hold_s"]
    return {"phase": phase, "reserve": reserve, "leak": leak, "punish": punish,
            "may_spend": max(0.0, own_elixir - reserve), "opening_hold": opening and not leak,
            "cheapest_in_hand": cheapest}
