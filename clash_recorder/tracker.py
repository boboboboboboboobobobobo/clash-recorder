"""Pure state tracking: turns per-frame slot observations into card events."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

from .vision import hamming


@dataclass(frozen=True)
class SlotObs:
    empty: bool
    hash: Optional[int]  # None when empty
    name: Optional[str] = None  # identified card, None when unknown
    cost: Optional[int] = None  # elixir cost read from the card's drop (or the library cost of its name), None when unreadable


@dataclass
class _Slot:
    stable: Optional[SlotObs] = None
    candidate: Optional[SlotObs] = None
    candidate_count: int = 0
    candidate_since: float = 0.0
    elixir_when_occupied: Optional[float] = None


@dataclass
class HandTracker:
    n_slots: int = 4
    stable_frames: int = 2
    max_dist: int = 10
    slots: list[_Slot] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.slots = [_Slot() for _ in range(self.n_slots)]

    def reset(self) -> None:
        self.slots = [_Slot() for _ in range(self.n_slots)]

    def _same(self, a: SlotObs, b: SlotObs) -> bool:
        if a.empty or b.empty:
            return a.empty == b.empty
        if a.name is not None and b.name is not None:
            return a.name == b.name
        if a.name is not None or b.name is not None:
            return True  # one side unidentified (grey or sliding card): do not call it a new card
        assert a.hash is not None and b.hash is not None
        return hamming(a.hash, b.hash) <= self.max_dist * 3  # unnamed crops drift a lot (sheen, dimming)

    def update(self, t: float, obs: list[SlotObs], elixir: Optional[float]) -> list[dict]:
        """Feed one frame. Returns events committed on this frame."""
        events: list[dict] = []
        for i, o in enumerate(obs[: self.n_slots]):
            s = self.slots[i]
            if o.name is not None and o.name.startswith("_"):
                continue  # emote/chat overlay on top of the hand: keep the last known state
            if s.stable is not None and self._same(s.stable, o):
                s.candidate = None
                s.candidate_count = 0
                if not o.empty:
                    s.elixir_when_occupied = elixir
                    if s.stable.cost is None and o.cost is not None and s.stable.name is None:
                        s.stable = SlotObs(s.stable.empty, s.stable.hash, s.stable.name, o.cost)
                    if s.stable.name is None and o.name is not None:
                        # the slot was committed before its name settled; adopt the name now so that the hand
                        # and the later card_played event carry it
                        s.stable = SlotObs(o.empty, o.hash, o.name, o.cost if o.cost is not None else s.stable.cost)
                continue
            if s.candidate is not None and self._same(s.candidate, o):
                s.candidate_count += 1
            else:
                s.candidate = o
                s.candidate_count = 1
                s.candidate_since = t
            if s.candidate_count < self.stable_frames:
                continue
            prev, new = s.stable, o
            s.stable, s.candidate, s.candidate_count = new, None, 0
            if prev is None:
                if not new.empty:
                    s.elixir_when_occupied = elixir
                continue
            if not prev.empty and new.empty:
                events.append({
                    "type": "card_played", "slot": i, "t": round(s.candidate_since, 2),
                    "hash": f"{prev.hash:016x}", "card": prev.name,
                    "elixir_before": s.elixir_when_occupied, "elixir_after": elixir,
                })
            elif prev.empty and not new.empty:
                events.append({"type": "card_drawn", "slot": i, "t": round(s.candidate_since, 2),
                               "hash": f"{new.hash:016x}", "card": new.name})
                s.elixir_when_occupied = elixir
            elif not prev.empty and not new.empty:
                events.append({
                    "type": "card_replaced", "slot": i, "t": round(s.candidate_since, 2),
                    "old_hash": f"{prev.hash:016x}", "hash": f"{new.hash:016x}",
                    "old_card": prev.name, "card": new.name,
                    "elixir_before": s.elixir_when_occupied, "elixir_after": elixir,
                })
                s.elixir_when_occupied = elixir
        return events

    def hand(self) -> list[Optional[SlotObs]]:
        return [s.stable for s in self.slots]


def vote_name(hist, vote_min: int, fast_n: int = 2) -> Optional[str]:
    """The slot's name from its recent per-frame reads: the most common one when it has `vote_min` votes, or at once when the last `fast_n`
    frames agree (a card that has just stopped sliding is named 0.2 s later at 10 Hz instead of 0.3-0.5 s; a flicker of one frame never counts)."""
    from collections import Counter
    top = Counter(n for n in hist if n).most_common(1)
    if top and top[0][1] >= vote_min:
        return top[0][0]
    tail = list(hist)[-fast_n:]
    if fast_n >= 1 and len(tail) == fast_n and tail[0] and all(n == tail[0] for n in tail):
        return tail[0]
    return None


def median(values: list[float]) -> Optional[float]:
    if not values:
        return None
    v = sorted(values)
    return v[len(v) // 2]


@dataclass
class StickyNames:
    """Keep a card's name while it stays in its slot.

    A card is easy to name in its colored state and hard while greyed out (not enough elixir)
    or mid-slide. Once a slot has been named, later unnamed views of the same occupied slot
    inherit that name until the slot empties or a different name is read.
    """
    n_slots: int = 4
    names: list = field(default_factory=list)

    def __post_init__(self) -> None:
        self.names = [None] * self.n_slots

    def reset(self) -> None:
        self.names = [None] * self.n_slots

    def update(self, slot: int, empty: bool, name: Optional[str]) -> Optional[str]:
        if empty:
            self.names[slot] = None
            return None
        if name is not None:
            self.names[slot] = name
            return name
        return self.names[slot]
