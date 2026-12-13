"""Estimate the opponent's elixir from what can be seen: when their troops appear.

Round 4 rewrite (notes/play_analysis.md finding 3). The old estimator charged the opponent 2.0-3.4 times more elixir than
regeneration can have produced (replayed on the 14 recorded bot matches, tools/opp_validate.py), so its "drained" verdict was
true for 56 % of every match. Where the over-count came from (measured by switching each cause off on those replays):
  * a unit whose TYPE changed between two sightings (the typer flips Archers / Bomber / Tombstone on one unit) was a new unit
    (types alone: 2430 -> 1653 elixir charged),
  * a unit hidden for more than 3 s (behind a tower, under another sprite) came back as a new card (memory 3 s -> 8 s: -35 %),
  * a unit first seen on OUR half, or inside an enemy tower sprite, was charged as a deployment (a card is played on their half;
    a unit that shows up at our bridge is one that was lost earlier; a typed "Giant" on a tower is the tower),
  * a one-frame detection was charged like a real card,
  * a typed building (Tombstone) that walked away is a misread troop,
  * untyped cards were charged 4 (single) or 3 (group) regardless of how many units there were.
How it works now:
  * TRACKS. Each detection is linked (greedy, nearest first) to a remembered unit by position, with a gate that grows with the time
    since it was seen and with its measured speed; type is NOT part of the link (the typer is the noisiest signal), the track keeps
    a vote of its types and uses the majority.
  * A track becomes a CARD only when it has been seen on at least CONFIRM_OBS samples over CONFIRM_SPAN_S seconds and was first seen
    on their half outside a tower sprite, and not next to a spawner (Tombstone skeletons).
  * Cards confirmed within CLUSTER_S and CLUSTER_PX of each other are one deployment. Its cost is per TYPE: the card cost times
    ceil(units / units per card) (Goblins are 3 units for 2, Archers 2 units for 3 ...). Untyped units use a table by group size
    (labelled assumption).
  * SPEND CAP. The estimate never spends more than the opponent can have had: a deployment charges at most `mid + 0.5`; when the
    detection says they spent more, the estimate is re-synced (they had at least that much, so afterwards they have about 0) and
    the deployment is flagged `over_budget` (counted in the snapshot, so the advisor can distrust the verdict). The same is applied
    to the low and high bounds. Leaking is natural: the regeneration clips at the cap, so a long quiet spell refills them.
  * `lo` charges cost + 1 for untyped and weakly typed cards (opponent has less than mid), `hi` charges only the cheapest card
    (1 per card) for those (opponent has more).
Still unseen (the estimate is then too HIGH: they hold less than it says): spells, buildings placed out of view, units hidden for good,
and cards played before the recorder started.

2026-12-05 (f): see the block above NEW_SPEED_PX_S for what the replay against the recorder's deploy clocks changed (tracking gate, tower
zone, spawn parents, one play per card, unnamed plays priced by what they can afford, re-pricing of earlier guesses). Regeneration was
checked against our own bar (294 matches, s per elixir by game clock): 2.5-2.8 before 120 s, 1.3-1.4 from 120 s, 0.84-0.92 from 240 s;
the phase table in cards.json (2.8 / 1.4 / 0.93 at 0 / 120 / 240 s) stands.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Optional

from . import cards

GATE_MAX_UNSEEN_S = 1.5  # see _gate
MATCH_PX = 45.0       # base gate: a detection this close to a remembered unit is the same unit (reference px)
SPEED_PX_S = 120.0    # extra gate per second since the unit was last seen, used only for a unit with no measured velocity
TRACK_MEMORY_S = 3.5  # a unit that vanishes (behind a tower, under another sprite) is remembered this long (3.0 over-counted; 8.0 absorbed real new cards, see tools/opp_validate.py)
SPAWNER_PX = 70.0     # skeletons/goblins this close to a spawner building are its spawn, not a new card
# 2026-12-05: the Goblin Hut spawns SPEAR Goblins and the Goblin Cage releases a Goblin Brawler; both were charged as new cards
SPAWNER_TYPES = {"Tombstone", "Goblin Hut", "Barbarian Hut", "Furnace", "Witch", "Night Witch", "Goblin Cage"}
SPAWN_TYPES = {None, "Skeletons", "Goblins", "Spear Goblins", "Barbarians", "Fire Spirit", "Bats", "Goblin Brawler"}
CLUSTER_PX = 60.0     # confirmed cards this close, born within CLUSTER_S, are one deployment (a swarm spreads out as it walks)
CLUSTER_S = 1.2
BADGE_DELAY_S = 1.0   # a troop shows its badge about a second after the card is played
CONFIRM_OBS = 2       # a new unit must be seen on this many samples ...
CONFIRM_SPAN_S = 0.25  # ... covering at least this long, before it counts as a card (kills one-frame false detections)
RIVER_Y = 386.0       # a card is played on their half; a unit first seen below this (+ margin) is an old one that came back
BIRTH_MAX_Y = RIVER_Y + 12.0
# enemy tower sprites (x0, y0, x1, y1) in reference px, tiles.TOWER_SPRITES: a unit born inside one is the tower misread as a unit
TOWER_BOXES = ((137, 169, 194, 249), (389, 169, 440, 249), (249, 84, 335, 190))
MOVED_PX = 40.0       # a "building" track that has moved this far is a troop with a wrong type
OVER_BUDGET_SLACK = 0.5
# 2026-12-05 (f) - replay of the 44 matches of the day against the deploy clocks the recorder logged (events `deploy_clock`: the stopwatch the game
# draws on every card that is placed; 661 clock groups). Before: 437 of 507 named plays had a clock (86 %) but only 50 of 133 unnamed ones (38 %),
# and 198 clocks had no play. What was measured, cause by cause:
#   * a lost track took a new card far up the field as "itself" (a Cannon placed 124 px behind a Minion that had been gone 2.7 s; a one-frame
#     detection of the clock picture adopted a Battle Ram's Barbarians and was charged 5): the link gate is tighter (NEW_SPEED_PX_S, BACK_PX_S,
#     ONE_FRAME_MEMORY_S, a walking troop never becomes a building);
#   * every unit born inside an enemy tower sprite was dropped (Minions and a Goblin Cage placed at the tower were never charged), while unnamed
#     detections just outside the sprites (tower top, king's crown) were charged 3.5 each (41 of the 83 unnamed plays without a clock): a unit
#     born in the padded tower zone is HELD until it walks out or is named a building;
#   * death spawns (Battle Ram -> Barbarians, Goblin Cage -> Brawler, Tombstone/Witch skeletons) are tied to the parent seen in the last seconds;
#   * an unnamed play costs what they can afford (its cost is a guess, the elixir they hold is not); a cluster of two cards is two plays.
# Spells: not inferred. Mirror test on our own 141 Arrows casts: the signature "two or more enemy units lose HP in one sample" followed 4 of
# them (3 %) and fired 77 times without a cast; our towers lost HP with no enemy unit near 23 times in 44 matches, most of them reader glitches.
NEW_SPEED_PX_S = 80.0       # link gate per unseen second for a unit seen fewer than 3 times (was SPEED_PX_S)
BACK_PX_S = 15.0            # extra up-field slack per unseen second (was 40: a lost unit took a new card behind it)
LOST_S, LOST_BACK_PX = 1.0, 10.0   # a unit gone longer than LOST_S comes back where it was or further down, never behind (bots drop the next card on the same tile)
ONE_FRAME_MEMORY_S = 1.2    # a detection seen once is forgotten this fast (TRACK_MEMORY_S for the others)
TOWER_ZONE_PAD = (20.0, 45.0, 20.0, 5.0)   # the tower sprites, padded left / up / right / down: births in here are held
TOP_Y = 100.0               # unnamed stationary detections above this line (banner, king's crown) are held too
HOLD_MOVE_PX = 25.0         # a held unit is released once it has moved this far from where it was born ...
PAD_NAME_VOTES = 2          # ... or, born in the padding (not in the sprite), carries a troop name on this many samples
HOLD_BUILDING_VOTES = 3     # ... or was named a building on this many samples
PARENT_LINGER_S = 3.0       # a spawner / death-spawn parent is remembered this long after it was last seen
BUILDING_LIFE_S, BUILDING_PX = 30.0, 25.0   # a building named again on the spot of one charged this recently is that building (track lost, found again)
STATIC_Y, STATIC_PX = 260.0, 12.0           # the same for an unnamed detection up the field (bots drop troop after troop on one bridge tile, lower down)
LANE_DX, LANE_DY = 60.0, 150.0              # a spawner building's units are first seen this far to the side of / below it
REFOUND_S, REFOUND_DY, REFOUND_DX, REFOUND_PX_S = 25.0, 40.0, 60.0, 45.0
LOOKBACK_S = 20.0           # an unaffordable named play re-prices the guesses made in the last seconds (unnamed cards, a P.E.K.K.A that was a Mini)
DEATH_PX = 30.0             # extra radius around a parent that has just vanished
# parent -> what comes out of it (while it stands, or when it dies); None = an unnamed unit
SPAWN_CHILDREN = {
    "Tombstone": {"Skeletons", "Skeleton Army"}, "Witch": {"Skeletons", "Skeleton Army"}, "Goblin Hut": {"Spear Goblins", "Goblins"},
    "Barbarian Hut": {"Barbarians"}, "Furnace": {"Fire Spirit"}, "Night Witch": {"Bats"}, "Goblin Cage": {"Goblin Brawler"},
    "Battle Ram": {"Barbarians"}, "Goblin Giant": {"Spear Goblins", "Goblins"}, "Skeleton Barrel": {"Skeletons", "Skeleton Army"},
    "Graveyard": {"Skeletons", "Skeleton Army"}, "Lava Hound": {"Lava Pups"}, "Golem": {"Golemite"}, "Elixir Golem": {"Elixir Golemite"},
}
BACK_PX = 30.0        # a detection this far up the field from a remembered unit (plus 40 px/s of slack) is not that unit
TYPE_PENALTY_PX = 25.0
# Perception round 2026-11-27 (opponent elixir accuracy). Replaying every archived match (state/matches/*/units.jsonl at the live 4 Hz feed),
# 153 of 1020 typed deploys (15 %) cost more than the estimate held just before (an impossible spend: the estimate had been charged twice
# for something earlier), and 120 of those 153 came 0-3 s after another deploy: the same card counted again (a swarm whose units were
# confirmed in two clusters, a track lost and re-found on their half, a Goblins pack spreading out). A deck holds each card once and a
# played card needs four other plays before it can return, so a deploy whose card type was already charged within DUP_S (anywhere within
# DUP_PX) is that card: it is not charged again (`merged`). An untyped group born within UNTYPED_DUP_S / UNTYPED_DUP_PX of a deploy is part of it.
# 2026-12-07: UNSEEN SPEND. Replaying all 429 archived matches, the seen plays explain 55 % of the elixir the opponent regenerated (the rest:
# spells, buildings and troops hidden or missed, champion abilities), so a model that only subtracts seen plays sat at 10 for 36 % of the time
# and held 7.7 at their plays. `mid` and `lo` therefore drain by UNSEEN_DRAIN_PER_S for every elixir above UNSEEN_FROM (a real player does not
# float near the cap), `hi` (the upper bound) does not. Values: tools replay sweep, see the report of that day (comment at UNSEEN_* below).
UNSEEN_FROM = 6.0
UNSEEN_DRAIN_PER_S = 0.2
# 2026-12-13: UNSEEN SHARE (tools/opp_elixir_bench.py, the first benchmark with a ground truth: simulated matches where the opponent's real
# elixir is known, perception as live - spells unseen, 8 % of squads never seen, 60 % of badges named). The 0.2 / s drain above 6 left the
# estimate +3.4 too high on average (MAE 3.5, at 9+ for 7 % of the time against 0.1 % in truth); the model charged 58 % of what the opponent
# really spent (17 % was spells, 9 % squads never seen, the rest merged or under-priced plays) - the same share the live archive shows
# (charged / regenerated 0.57 over the last 60 live matches), and it grew with the regeneration rate (+2.2 in the first minute, +4.4 in
# double elixir) because a drain per second does not follow the rate. The unseen spend is now a SHARE OF WHAT THEY REGENERATE that rises
# with the level the estimate stands at: (share at or below `from`, share at or above `full`, from, full). With (0, 1, 3, 7) nothing is
# taken below 3 and everything they regenerate is assumed spent unseen from 7 up, so after the first seen play `mid` settles below 7 until
# plays are seen (`hi`, the upper bound, still never drains and says what they could hold). `lo` uses a stronger share: the truth was below
# the old `lo` on 84 % of the samples. Measured numbers: see the report of that day; None restores the per-second drain above.
# What this costs: the estimate is lower, so a named play is more often dearer than the estimate held (live archive, 60 matches: 8.6 % ->
# 17.7 % of named plays; most of those come 0-3 s after another charge, i.e. from the tracker, not from the drain).
UNSEEN_SHARE: Optional[tuple] = (0.0, 1.0, 3.0, 7.0)
UNSEEN_SHARE_LO: Optional[tuple] = (0.35, 1.0, 0.0, 6.0)
COLLECTOR_S, COLLECTOR_LIFE_S = 9.0, 70.0           # an Elixir Collector makes 1 elixir per ~9 s (after the first 9 s) for its life
CYCLE_PLAYS, CYCLE_S = 3, 40.0
DUP_S, DUP_PX = 5.0, 200.0
DUP_WALK_PX_S = 45.0
UNTYPED_DUP_S, UNTYPED_DUP_PX = 1.5, 80.0


def assumed_cost(n_units: int) -> float:
    """Cost charged for an UNTYPED deployment of n units (ASSUMPTION): a lone unit is usually a 3-5 elixir troop (Knight 3, Musketeer 4,
    Giant 5, Mini P.E.K.K.A 4, Bomber 2); a pair is a 2-unit card (Archers 3) or two cards; a pack of 3+ is a swarm card (Goblins 2,
    Skeletons 1, Spear Goblins 2, Minions 3). Round 3 charged 4 for one unit and 3 for any group."""
    return 3.5 if n_units <= 1 else (3.0 if n_units == 2 else 2.5)


# troop type -> (elixir cost of the card, units one card puts on the field); from cards.json knowledge, extended by cardstats when present
TYPE_CARDS = {
    "Giant": (5, 1), "Mini P.E.K.K.A": (4, 1), "Minions": (3, 3), "Goblins": (2, 3), "Skeletons": (1, 3), "Bomber": (2, 1),
    "Tombstone": (3, 1), "Archers": (3, 2), "Knight": (3, 1), "Musketeer": (4, 1), "Spear Goblins": (2, 3), "Valkyrie": (4, 1),
    "Wizard": (5, 1), "Hog Rider": (4, 1), "Battle Ram": (4, 1), "Barbarians": (5, 5), "Cannon": (3, 1), "Goblin Cage": (4, 1),
    "Goblin Brawler": (0, 1),          # not a card: it comes out of a Goblin Cage (a deployment named Brawler costs nothing)
    "Skeleton Army": (3, 15), "Mega Minion": (3, 1), "Prince": (5, 1), "Baby Dragon": (4, 1), "Witch": (5, 1), "Balloon": (5, 1),
}
BUILDINGS = {"Tombstone", "Cannon", "Goblin Cage", "Goblin Hut", "Barbarian Hut", "Furnace", "Tesla", "Inferno Tower", "Bomb Tower",
             "Mortar", "X-Bow", "Elixir Collector"}


_CATALOG: dict | None = None


def catalog_cards() -> dict[str, tuple[float, int]]:
    """name -> (elixir, units per card) for every troop/building card of the unit-recognition catalogue (data/cards_all.json 2023 plus
    the newer troops of the card-art manifest: name and elixir only, one unit assumed). Cached; empty when the data is missing."""
    global _CATALOG
    if _CATALOG is None:
        try:
            from .unit_sprites import load_catalog
            _CATALOG = {c["name"]: (c["elixir"], int(c.get("count") or 1)) for c in load_catalog() if c.get("elixir") is not None}
            _CATALOG["_buildings"] = {c["name"] for c in load_catalog() if c["kind"] == "building"}  # type: ignore[assignment]
        except Exception:
            _CATALOG = {}
    return {k: v for k, v in _CATALOG.items() if not k.startswith("_")}


def catalog_buildings() -> set[str]:
    catalog_cards()
    return set((_CATALOG or {}).get("_buildings", set()))


BUILDINGS |= catalog_buildings()


def type_cards(kb: dict | None = None) -> dict[str, tuple[float, int]]:
    """TYPE_CARDS, extended with every card the troop typer can name (cost and units per card from the catalogue: a typed Valkyrie, Knight,
    Wizard ... charges its real cost), with the costs of cards.json (the observed or remembered table) on top when it knows the card."""
    out = {**catalog_cards(), **TYPE_CARDS}
    if kb:
        for name, c in (kb.get("cards") or {}).items():
            if isinstance(c, dict) and c.get("cost") is not None:
                per = out.get(name, (None, 1))[1]
                out[name] = (c["cost"], per)
    return out


LOOKALIKE = {"P.E.K.K.A": "Mini P.E.K.K.A"}       # a bigger card the classifier confuses with a cheaper one (see _close)
SPRITE_FAMILIES = ({"Skeletons", "Skeleton Army"}, {"Goblins", "Spear Goblins", "Goblin Gang"}, {"Minions", "Minion Horde"})
RECENT_CARD_S = 8.0
RECENT_PLAYS_S = 15.0
PRIOR_MIN_P, PRIOR_MARGIN = 0.2, 0.15   # draft prior: a family member is preferred only when this likely and this much likelier than the typed name
SWARM_OF = {"Skeletons": "Skeleton Army", "Minions": "Minion Horde", "Goblins": "Goblin Gang"}


def _prior_pick(name: str, prior) -> str:
    """Draft prior (draft_intel.OppDeck): among the cards one sprite stands for, the one the opponent most likely holds; `name` when unclear."""
    try:
        fam = next((f for f in SPRITE_FAMILIES if name in f), None)
        if fam is None:
            return name
        cand = [c for c in fam if not prior.is_impossible(c)]
        if name not in cand and not cand:
            return name
        best = max(cand, key=lambda c: (prior.p_has(c), c == name))
        if best != name and prior.p_has(best) >= PRIOR_MIN_P and prior.p_has(best) - prior.p_has(name) >= PRIOR_MARGIN:
            return best
    except Exception:
        pass
    return name


def resolve_family(name: str, n_units: int, pool, prior=None) -> str:
    """The card a sprite-family type stands for, given the cards the opponent can hold (perception round 2026-11-27): a 'Skeletons' badge from an
    opponent whose draft pool has Skeleton Army and not Skeletons is the Skeleton Army (3 elixir, 15 units, ~1 badge seen). With both (or neither)
    in the pool the name stays, except that 4+ badges of one deploy pick the bigger swarm when it is possible."""
    if not pool:
        return _prior_pick(name, prior) if prior is not None else name
    fam = next((f for f in SPRITE_FAMILIES if name in f), None)
    if fam is None:
        return name
    inside = [c for c in fam if c in pool]
    if len(inside) == 1:
        return inside[0]
    if len(inside) > 1 and n_units >= 4 and SWARM_OF.get(name) in inside:
        return SWARM_OF[name]
    return _prior_pick(name, prior) if prior is not None else name


def group_cost(types: list, table: dict | None = None) -> float | None:
    """Elixir spent by one deployment whose units were typed; None when no unit has a type.

    A field of 8 or more skeletons is a Skeleton Army (3 elixir), not the 1-elixir Skeletons card.
    """
    table = table or TYPE_CARDS
    known = [t for t in types if t in table]
    if not known:
        return None
    # cards that share one sprite are told apart only by the model's guess: units of one deployment typed as both (Skeletons / Skeleton
    # Army, Goblins / Spear Goblins / Goblin Gang, Minions / Minion Horde) are one card, the most voted name
    for fam in SPRITE_FAMILIES:
        present = [t for t in known if t in fam]
        if len(set(present)) > 1:
            top = max(set(present), key=lambda n: (present.count(n), table[n][0]))
            known = [top if t in fam else t for t in known]
    # Recorder cycle 2: a deck holds each card ONCE and a played card goes to the back of the 8-card cycle, so one deployment (units born
    # within CLUSTER_S / CLUSTER_PX) contains each card type at most once. The old `cost * ceil(n / per)` charged two detections of one
    # Mini P.E.K.K.A (a re-found track, a badge split) as 8 elixir and a typed swarm by its detected head count.
    total = 0
    for name in set(known):
        n = known.count(name)
        cost, per = table[name]
        if name == "Skeletons" and n >= 8:
            total += 3
        else:
            total += cost
    return total


def _in_tower(x: float, y: float) -> bool:
    return any(x0 <= x <= x1 and y0 <= y <= y1 for x0, y0, x1, y1 in TOWER_BOXES)


def _in_tower_zone(x: float, y: float) -> bool:
    pl, pu, pr, pd = TOWER_ZONE_PAD
    return y <= TOP_Y or any(x0 - pl <= x <= x1 + pr and y0 - pu <= y <= y1 + pd for x0, y0, x1, y1 in TOWER_BOXES)


@dataclass
class OpponentModel:
    kb: dict[str, Any]
    clock_offset_s: float = 0.0       # game seconds elapsed when the recorder's t was 0
    start: float = 5.0
    cap: float = 10.0
    mid: float = field(init=False)
    lo: float = field(init=False)
    hi: float = field(init=False)
    last_t: Optional[float] = None
    tracks: list = field(default_factory=list)    # remembered units: x, y, vx, vy, t (last seen), born_t, born_xy, obs, votes, counted
    pending: list = field(default_factory=list)   # confirmed new cards waiting to be clustered: dicts t, x, y, type, strong
    deploys: list = field(default_factory=list)
    over_budget: int = 0              # deployments whose cost exceeded what the estimate said they had (spend capped, estimate re-synced)
    charged: float = 0.0              # elixir actually charged to `mid` (never more than regeneration allowed)
    detected_cost: float = 0.0        # elixir the detections asked for before the cap
    ignored_births: int = 0           # tracks that were not charged (our half, tower sprite, spawner)
    merged: int = 0                   # groups recognised as a card charged moments ago (DUP_S) and not charged again
    spawned: int = 0                  # units recognised as the spawn of a parent seen moments ago (never charged)
    retyped: int = 0                  # deploys charged by head count whose cost was corrected once the troop was named

    def __post_init__(self) -> None:
        self.mid = self.lo = self.hi = self.start
        self.table = type_cards(self.kb)
        self._next_id = 0
        self.prior = None                    # optional draft_intel.OppDeck: weights typing between look-alike cards (None = old behaviour)
        self._prior_seen: dict = {}
        self.pool: Optional[set] = None      # cards the opponent can hold (draft pool) or was seen with: resolves sprite families
        self.collectors: list = []           # game second at which each Elixir Collector of theirs was placed
        self.parents: dict = {}              # track id -> {type, x, y, t}: spawners and death-spawn parents seen in the last PARENT_LINGER_S
        self.extra_plays: list = []          # (t, card) plays the tracker cannot see (note_play): card cycle only

    # ---- regeneration -------------------------------------------------------------------------------------------
    def _advance(self, t: float) -> None:
        if self.last_t is None:
            self.last_t = t
            # elixir the opponent has regenerated by the time the first sample arrives (the recorder's t = 0 is game second clock_offset_s,
            # and the first sample may come later than t = 0: 2026-12-07, that gap used to be lost)
            gained = self._gain(0.0, self.clock_offset_s + max(0.0, t))
            self.mid = self.lo = self.hi = min(self.cap, self.start + gained)
            return
        g0, g1 = self.last_t + self.clock_offset_s, t + self.clock_offset_s
        if g1 <= g0:
            return
        # sub-steps, so that the unseen-spend drain below follows the level the estimate is at
        n = max(1, int(math.ceil((g1 - g0) / 0.5)))
        for i in range(n):
            a, b = g0 + (g1 - g0) * i / n, g0 + (g1 - g0) * (i + 1) / n
            gained = self._gain(a, b) + self._collector_gain(a, b)
            self.hi = min(self.cap, self.hi + gained)          # the upper bound: nothing unseen is spent
            for attr in ("mid", "lo"):
                e = min(self.cap, getattr(self, attr) + gained)
                if self.deploys:                # until a first play is seen nothing says the detector works: plain regeneration
                    e -= self._unseen(e, gained, b - a, attr)
                setattr(self, attr, max(0.0, e))
        self.last_t = t

    def _unseen(self, e: float, gained: float, dt: float, attr: str) -> float:
        """Elixir the opponent spent unseen (spells, squads never detected) while `gained` was regenerated in `dt` seconds, for the
        estimate standing at `e`: see the UNSEEN_* block."""
        if UNSEEN_SHARE is None:
            return UNSEEN_DRAIN_PER_S * max(0.0, e - UNSEEN_FROM) * dt
        base, top, lo_, hi_ = (UNSEEN_SHARE_LO or UNSEEN_SHARE) if attr == "lo" else UNSEEN_SHARE
        return gained * (base + (top - base) * min(1.0, max(0.0, (e - lo_) / max(1e-6, hi_ - lo_))))

    def _collector_gain(self, g0: float, g1: float) -> float:
        """Elixir an Elixir Collector they placed produced between game times g0 and g1 (1 per COLLECTOR_S, for COLLECTOR_LIFE_S)."""
        total = 0.0
        for g_born in self.collectors:
            lo_, hi_ = max(g0, g_born + COLLECTOR_S), min(g1, g_born + COLLECTOR_LIFE_S)
            if hi_ > lo_:
                total += (hi_ - lo_) / COLLECTOR_S
        return total

    def _gain(self, g0: float, g1: float) -> float:
        """Elixir regenerated between game times g0 and g1, honoring the phase table."""
        total, step = 0.0, 0.25
        g = g0
        while g < g1 - 1e-9:
            dt = min(step, g1 - g)
            total += dt / cards.regen_seconds_per_elixir(self.kb, g)
            g += dt
        return total

    # ---- spending -----------------------------------------------------------------------------------------------
    def _recent_types(self, t: float, x: float, y: float) -> tuple[set, bool]:
        """(card types charged within DUP_S near (x, y), whether any deploy at all lies within UNTYPED_DUP_S / UNTYPED_DUP_PX)."""
        seen, near_any = set(), False
        tb = t - BADGE_DELAY_S
        for d in reversed(self.deploys):
            if tb - d["t"] > DUP_S:
                break
            reach = DUP_PX + DUP_WALK_PX_S * max(0.0, tb - d["t"])        # the card walked on since it was charged
            if abs(d["x"] - x) <= reach and abs(d["y"] - y) <= reach:
                seen.update(d.get("types") or ())
            if tb - d["t"] <= UNTYPED_DUP_S and abs(d["x"] - x) <= UNTYPED_DUP_PX and abs(d["y"] - y) <= UNTYPED_DUP_PX:
                near_any = True
        return seen, near_any

    def _split_cards(self, pairs: list) -> list:
        """[(card name, units, member ids)] of one cluster, most units first: sprite families are one card (the most voted name), unnamed
        units belong to the first card. Empty when no unit has a name."""
        known = [(tt, m) for tt, m in pairs if tt in self.table]
        if not known:
            return []
        names = [tt for tt, _ in known]
        for fam in SPRITE_FAMILIES:
            present = [n for n in names if n in fam]
            if len(set(present)) > 1:
                top = max(set(present), key=lambda n: (present.count(n), self.table[n][0]))
                known = [(top if tt in fam else tt, m) for tt, m in known]
                names = [tt for tt, _ in known]
        order = sorted(set(names), key=lambda n: (-names.count(n), -self.table[n][0], n))
        out = [(n, names.count(n), [m for tt, m in known if tt == n]) for n in order]
        rest = [m for tt, m in pairs if tt not in self.table]
        if rest:
            out[0] = (out[0][0], out[0][1] + len(rest), out[0][2] + rest)
        return out

    def _card_cost(self, name: str, n: int) -> float:
        return 3 if (name == "Skeletons" and n >= 8) else self.table[name][0]

    def _spend(self, t: float, n_units: int, x: float, y: float, types: list | None = None, members: list | None = None) -> None:
        types = list(types or [])
        members = list(members or [])
        members += [None] * (len(types) - len(members))
        recent, near_any = self._recent_types(t, x, y)
        named = [tt for tt in types if tt in self.table]
        pairs = list(zip(types, members))
        tb = t - BADGE_DELAY_S
        for d in reversed(self.deploys):
            if tb - d["t"] > BUILDING_LIFE_S:
                break
            dx, dy = abs(d["x"] - x), abs(d["y"] - y)
            if d.get("card") in BUILDINGS and dx <= BUILDING_PX and dy <= BUILDING_PX:
                recent.add(d["card"])              # that building still stands there
            if not named and y <= STATIC_Y and dx <= STATIC_PX and dy <= STATIC_PX and (not d["typed"] or d.get("card") in BUILDINGS):
                near_any = True
        # a card comes back only after four other cards: the same name again, further DOWN the field than where it was charged (a new card of
        # these bots lands on the same tile, not below it), is that unit found again after TRACK_MEMORY_S
        others = 0
        for d in reversed(self.deploys):
            if tb - d["t"] > REFOUND_S or others >= 4:
                break
            if (d.get("card") in named and REFOUND_DY <= y - d["y"] <= REFOUND_DY + REFOUND_PX_S * (tb - d["t"])
                    and abs(x - d["x"]) <= REFOUND_DX):
                recent.add(d["card"])
            others += 1
        # 2026-12-07 CYCLE RULE: a played card goes to the back of the 8-card cycle and returns after four other cards, so the same card
        # again after fewer than 4 seen plays (a third of them are missed, so the real gap is longer) is the same unit found again, a spawn tick
        # or a re-detection - not a new play (replay of 429 matches: 1,100 of 6,740 plays repeated a card within 3 plays). The exception is
        # the Mirror: it copies the card played just before it for 1 more elixir, so with Mirror in their pool a repeat of the LAST play is that.
        mirror_ok = bool(self.pool) and "Mirror" in self.pool
        self._mirror = set()
        for k, d in enumerate(reversed(self.deploys[-CYCLE_PLAYS:]), 1):
            if tb - d["t"] > CYCLE_S or d.get("card") not in named:
                continue
            if k == 1 and mirror_ok and tb - d["t"] > DUP_S:
                self._mirror.add(d["card"])
            else:
                recent.add(d["card"])
        # the same card under its other name: a look-alike pair (P.E.K.K.A / Mini), a sprite family (Minions / Minion Horde)
        recent |= {big for big, small in LOOKALIKE.items() if small in recent or big in recent} | {LOOKALIKE[r] for r in recent if r in LOOKALIKE}
        for fam in SPRITE_FAMILIES:
            if recent & fam:
                recent |= fam
        if named:
            fresh = [(tt, m) for tt, m in pairs if tt not in recent]
            if not [tt for tt, _ in fresh if tt in self.table]:
                self.merged += 1                   # every card type of this group was charged moments ago: the same card(s)
                self._join_members(t, x, y, members)
                return
            pairs = fresh
        elif near_any:
            self.merged += 1                       # untyped units born next to a deploy of the last moments: part of it
            self._join_members(t, x, y, members)
            return
        if self.pool or self.prior is not None:
            pairs = [(resolve_family(tt, n_units, self.pool, self.prior) if tt else tt, m) for tt, m in pairs]
        split = self._split_cards(pairs)
        if not split:
            self._charge(t, None, n_units, x, y, [m for m in members if m is not None])
            return
        for name, n, ids in split:                 # two cards dropped on one spot are two plays (each with its own name and cost)
            self._charge(t, name, n, x, y, [m for m in ids if m is not None])

    def _charge(self, t: float, name: Optional[str], n_units: int, x: float, y: float, members: list) -> None:
        strong = name is not None
        have = self.mid
        mirror = strong and name in getattr(self, "_mirror", ())
        if strong:
            mid_c = self._card_cost(name, n_units) + (1.0 if mirror else 0.0)
            alt = LOOKALIKE.get(name)
            if alt in self.table and mid_c > have + OVER_BUDGET_SLACK and self.table[alt][0] < mid_c:
                # 2026-12-05 (31 live matches): 7 of 14 plays named P.E.K.K.A (7 elixir) were more than the opponent could hold; the classifier's
                # labellers could not always tell it from the Mini P.E.K.K.A (4) either. A play they could not afford is charged as the smaller twin.
                name, mid_c = alt, self.table[alt][0]
            if mid_c > have + OVER_BUDGET_SLACK:
                self._reprice(t, mid_c - have)
                have = self.mid
        else:
            mid_c = self._prior_cost(n_units)
            if mid_c > have + OVER_BUDGET_SLACK:
                # the cost of an unnamed card is a guess, the elixir they hold is counted: they played something they could pay for
                mid_c = max(1.0, math.floor(have * 2.0) / 2.0)
        lo_c = mid_c if strong else mid_c + 1.0
        hi_c = mid_c if strong else 1.0
        over = False
        self.detected_cost += mid_c
        for attr, c in (("mid", mid_c), ("lo", lo_c), ("hi", hi_c)):
            held = getattr(self, attr)
            if c > held + OVER_BUDGET_SLACK:
                # they cannot have spent more than they had: they had at least `held` plus the slack (re-sync), and now hold about 0
                if attr == "mid":
                    over = True
                c = max(0.0, held)
            setattr(self, attr, max(0.0, held - c))
            if attr == "mid":
                self.charged += c
        self.lo, self.hi = min(self.lo, self.mid), max(self.hi, self.mid)     # the play proves what they held: the range closes around it
        if over:
            self.over_budget += 1
        self.deploys.append({"t": round(t - BADGE_DELAY_S, 2), "units": n_units, "x": round(x), "y": round(y),
                             "assumed_cost": mid_c, "typed": strong, "types": [name] if strong else [], "card": name,
                             "over_budget": over, "had": round(have, 1), "_members": list(members), "mirror": mirror})
        if strong:
            self._observe_prior(name)
        if name == "Elixir Collector":
            self.collectors.append(t - BADGE_DELAY_S + self.clock_offset_s)

    def _prior_cost(self, n_units: int) -> float:
        """Cost charged for a play with no card name: the group-size table (assumed_cost), pulled toward the average cost of the cards this
        opponent has been seen playing (a swarm deck and a heavy deck differ by a full elixir), by up to half once 6 named plays are known.
        Only for a lone unit, whose table value (3.5) is the one a deck average can improve."""
        base = assumed_cost(n_units)
        named = [d["assumed_cost"] for d in self.deploys if d["typed"] and d["assumed_cost"] > 0]
        if n_units > 1 or not named:
            return base
        w = min(0.5, len(named) / 12.0)
        return base * (1.0 - w) + (sum(named) / len(named)) * w

    def _reprice(self, t: float, need: float) -> None:
        """A named card they could not pay for: the earlier guesses were too dear. Newest first, within LOOKBACK_S: a look-alike charged as the
        big twin becomes the small one, an unnamed card costs as little as 1. Gives back at most `need`... never more than was charged."""
        tb = t - BADGE_DELAY_S
        for d in reversed(self.deploys):
            if need <= 1e-6 or tb - d["t"] > LOOKBACK_S:
                break
            if d.get("over_budget"):
                break                              # the estimate was re-synced there: nothing older is still in it
            back = 0.0
            alt = LOOKALIKE.get(d.get("card"))
            if alt in self.table and self.table[alt][0] < d["assumed_cost"]:
                back = d["assumed_cost"] - self.table[alt][0]
                d.update(card=alt, types=[alt], assumed_cost=self.table[alt][0], relabelled=True)
            elif not d["typed"] and d["assumed_cost"] > 1.0:
                back = min(d["assumed_cost"] - 1.0, math.ceil(need * 2.0) / 2.0)
                d.update(assumed_cost=d["assumed_cost"] - back, repriced=True)
            if back > 0.0:
                self.mid = min(self.cap, self.mid + back)
                self.lo = min(self.mid, self.lo + back)
                self.hi = max(self.mid, min(self.cap, self.hi + (back if d["typed"] else 0.0)))
                self.charged -= back
                self.detected_cost -= back
                need -= back

    def _join_members(self, t: float, x: float, y: float, members: list | None) -> None:
        """A merged group's tracks belong to the card it repeats (for `recent_cards`)."""
        if not members:
            return
        tb = t - BADGE_DELAY_S
        for d in reversed(self.deploys):
            if tb - d["t"] > DUP_S:
                break
            if abs(d["x"] - x) <= DUP_PX and abs(d["y"] - y) <= DUP_PX:
                d.setdefault("_members", []).extend(members)
                return

    def recent_cards(self, t: float, window_s: float = RECENT_CARD_S) -> list[dict[str, Any]]:
        """Card-level view of the opponent's recent plays (perception round 2026-11-27): one entry per deploy of the last `window_s` seconds
        with the card (types resolved by the opponent's draft pool / units seen), its cost, how many units one card puts down (`units_card`,
        the catalogue: Skeleton Army 15) against how many badges were seen (`units_seen`; swarms show ~1 badge per card), and the current
        positions of its tracked members (`members_xy`) so the recorder can tie them to published track ids."""
        out = []
        by_id = {tr["id"]: tr for tr in self.tracks}
        for d in self.deploys:
            if t - BADGE_DELAY_S - d["t"] > window_s:
                continue
            types = d.get("types") or []
            card = types[0] if len(types) == 1 else None
            per = self.table.get(card, (None, None))[1] if card else None
            xy = []
            for mid in d.get("_members") or []:
                tr = by_id.get(mid)
                if tr is not None and t - tr["t"] <= 1.0:
                    xy.append([round(tr["x"], 1), round(tr["y"], 1)])
            out.append({"t": d["t"], "card": card, "types": types, "cost": d["assumed_cost"], "typed": d["typed"],
                        "units_seen": d["units"], "units_card": per, "x": d["x"], "y": d["y"], "alive": len(xy), "members_xy": xy})
        return out

    # ---- tracking -----------------------------------------------------------------------------------------------
    @staticmethod
    def _best_type(votes: dict) -> Optional[str]:
        return max(votes, key=votes.get) if votes else None

    def _track_type(self, tr: dict) -> Optional[str]:
        """Majority type of the track; a building type is dropped for a track that has moved (a troop mistaken for a Tombstone)."""
        votes = tr["votes"]
        if tr["moved"] >= MOVED_PX:
            votes = {k: v for k, v in votes.items() if k not in BUILDINGS}
        return self._best_type(votes)

    def _gate(self, tr: dict, t: float) -> float:
        """How far from its last spot a detection may be and still be this unit: MATCH_PX plus what the unit could have walked while
        unseen. A tracked unit uses its measured speed, a new one SPEED_PX_S; the unseen time counts at most GATE_MAX_UNSEEN_S, so a unit that
        has been gone for three seconds is not allowed to match anything on the whole field (that swallowed real new cards)."""
        dt = min(max(0.0, t - tr["t"]), GATE_MAX_UNSEEN_S)
        speed = math.hypot(tr["vx"], tr["vy"])
        if tr.get("hold"):
            return MATCH_PX + min(60.0, speed * 1.5) * dt      # a held (tower zone) detection is released by walking, not by a jump
        if tr["obs"] >= 3:
            return MATCH_PX + min(SPEED_PX_S, speed * 1.5 + 25.0) * dt
        return MATCH_PX + (min(NEW_SPEED_PX_S, speed * 1.5 + 25.0) if tr["obs"] == 2 else NEW_SPEED_PX_S) * dt

    def _near_parents(self, x: float, y: float, t: float) -> set:
        """Types of the spawners / death-spawn parents standing (or just gone) next to (x, y)."""
        out = set()
        for p in self.parents.values():
            r = SPAWNER_PX + (DEATH_PX if t - p["t"] > 0.6 else 0.0)
            if abs(x - p["x"]) <= r and abs(y - p["y"]) <= r:
                out.add(p["type"])
        return out

    @staticmethod
    def _is_spawn(ty: Optional[str], near: set) -> bool:
        if not near:
            return False
        return ty is None or any(ty in SPAWN_CHILDREN.get(p, ()) for p in near)

    def update(self, t: float, enemy_units: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Feed one sample (about 3-4 Hz) of detected enemy units, in reference px.
        Returns the deployments closed by this sample."""
        self._advance(t)
        before = len(self.deploys)
        cur = [u for u in enemy_units if not u.get("stale") and isinstance(u.get("x"), (int, float)) and isinstance(u.get("y"), (int, float))]
        self.tracks = [tr for tr in self.tracks if t - tr["t"] <= (TRACK_MEMORY_S if tr["obs"] >= 2 else ONE_FRAME_MEMORY_S)]
        for tr in self.tracks:                     # spawners and death-spawn parents, by the type the track had settled on
            if tr["type"] in SPAWN_CHILDREN and tr["votes"].get(tr["type"], 0) >= 2 and not (tr["type"] in BUILDINGS and tr["moved"] >= MOVED_PX):
                if tr["t"] >= (self.parents.get(tr["id"]) or {}).get("t", -1e9):
                    self.parents[tr["id"]] = {"type": tr["type"], "x": tr["x"], "y": tr["y"], "t": tr["t"]}
        self.parents = {k: p for k, p in self.parents.items() if t - p["t"] <= PARENT_LINGER_S}
        pairs = []
        for ui, u in enumerate(cur):
            for ti, tr in enumerate(self.tracks):
                dt = max(0.0, t - tr["t"])
                px, py = tr["x"] + tr["vx"] * dt * 0.7, tr["y"] + tr["vy"] * dt * 0.7      # predicted spot (part of the velocity: units turn)
                d = min(max(abs(u["x"] - tr["x"]), abs(u["y"] - tr["y"])), max(abs(u["x"] - px), abs(u["y"] - py)))
                if d > self._gate(tr, t):
                    continue
                if u["y"] < tr["y"] - (BACK_PX + BACK_PX_S * dt if dt <= LOST_S else LOST_BACK_PX):
                    continue                      # enemy troops walk toward our side: a unit well behind a lost one is a new unit
                if u.get("type") in BUILDINGS and tr["moved"] >= MOVED_PX and d > 20.0:
                    continue                      # a troop that has walked does not turn into a building somewhere else
                if u.get("type") and tr["type"] and u["type"] != tr["type"] and tr["votes"].get(tr["type"], 0) >= 3:
                    d += TYPE_PENALTY_PX          # prefer a same-type track; a different type still links (the typer flickers)
                pairs.append((d, ui, ti))
        used_u: set[int] = set()
        used_t: set[int] = set()
        for d, ui, ti in sorted(pairs):
            if ui in used_u or ti in used_t:
                continue
            used_u.add(ui)
            used_t.add(ti)
            u, tr = cur[ui], self.tracks[ti]
            dt = t - tr["t"]
            if dt > 1e-6 and tr["obs"] >= 1:
                a = 0.5
                tr["vx"] = (1 - a) * tr["vx"] + a * (u["x"] - tr["x"]) / dt
                tr["vy"] = (1 - a) * tr["vy"] + a * (u["y"] - tr["y"]) / dt
            tr["moved"] = max(tr["moved"], math.hypot(u["x"] - tr["born_x"], u["y"] - tr["born_y"]))
            tr.update(x=u["x"], y=u["y"], t=t)
            tr["obs"] += 1
            if u.get("type"):
                tr["votes"][u["type"]] = tr["votes"].get(u["type"], 0) + 1
        # unmatched detections start tracks
        for ui, u in enumerate(cur):
            if ui in used_u:
                continue
            self._next_id += 1
            spawner = any(tr["type"] in SPAWNER_TYPES and abs(u["x"] - tr["x"]) <= SPAWNER_PX and abs(u["y"] - tr["y"]) <= SPAWNER_PX
                          for tr in self.tracks if tr.get("type"))
            near = self._near_parents(u["x"], u["y"], t)
            child = u["y"] <= BIRTH_MAX_Y and u.get("type") is not None and self._is_spawn(u["type"], near)
            ignore = u["y"] > BIRTH_MAX_Y or (spawner and u.get("type") in SPAWN_TYPES) or child
            self.spawned += int(child)
            self.tracks.append({"id": self._next_id, "x": u["x"], "y": u["y"], "vx": 0.0, "vy": 0.0, "t": t, "born_t": t,
                                "born_x": u["x"], "born_y": u["y"], "obs": 1, "moved": 0.0, "type": None,
                                "votes": {u["type"]: 1} if u.get("type") else {}, "counted": ignore, "ignored": ignore,
                                "hold": (not ignore) and _in_tower_zone(u["x"], u["y"]), "near": near})
            if ignore:
                self.ignored_births += 1
        # tracks that have now been seen long enough become cards
        for tr in self.tracks:
            tr["type"] = self._track_type(tr) if tr["votes"] else None
            if not tr["counted"] and tr["obs"] >= CONFIRM_OBS and tr["t"] - tr["born_t"] >= CONFIRM_SPAN_S:
                if tr.get("hold"):
                    # born on / next to an enemy tower sprite: the tower itself (its top, the king's crown) until it walks out or is a building
                    # (a NAMED unit in the padding around a sprite is a card: the recorder publishes no troop name inside the sprite itself)
                    if not (tr["moved"] >= HOLD_MOVE_PX or (tr["type"] in BUILDINGS and tr["votes"].get(tr["type"], 0) >= HOLD_BUILDING_VOTES)
                            or (tr["type"] is not None and tr["votes"].get(tr["type"], 0) >= PAD_NAME_VOTES
                                and not _in_tower(tr["born_x"], tr["born_y"]) and tr["born_y"] > TOP_Y)):
                        continue
                    tr["hold"] = False
                tr["counted"] = True
                self.pending.append({"t": tr["born_t"], "x": tr["born_x"], "y": tr["born_y"], "type": tr["type"], "id": tr["id"],
                                     "near": tr.get("near") or set()})
        # a card's type can still be settling while it waits in `pending`: refresh from the track
        by_id = {tr["id"]: tr for tr in self.tracks}
        for p in self.pending:
            tr = by_id.get(p["id"])
            if tr is not None:
                p["type"] = tr["type"]
        # close clusters whose last member is older than CLUSTER_S
        if self.pending and t - max(i["t"] for i in self.pending) >= CLUSTER_S:
            groups: list[list[dict]] = []
            kept = []
            for item in self.pending:
                # what a spawner puts out, or what is left when a Battle Ram / Goblin Cage dies, is not a card
                lone_ram = item["near"] == {"Battle Ram"} and sum(1 for i in self.pending if i["near"] == item["near"]) > 2
                lane = {d["card"] for d in self.deploys if d.get("card") in SPAWNER_TYPES and d["card"] in BUILDINGS
                        and 0.0 <= item["t"] - BADGE_DELAY_S - d["t"] <= BUILDING_LIFE_S
                        and abs(item["x"] - d["x"]) <= LANE_DX and -SPAWNER_PX <= item["y"] - d["y"] <= LANE_DY}
                if item["type"] is not None and self._is_spawn(item["type"], lane):
                    self.spawned += 1
                    self.ignored_births += 1
                elif self._is_spawn(item["type"], item["near"]) and not lone_ram:
                    self.spawned += 1
                    self.ignored_births += 1
                else:
                    kept.append(item)
            for item in sorted(kept, key=lambda i: i["t"]):
                for g in groups:
                    if abs(item["x"] - g[0]["x"]) <= CLUSTER_PX and abs(item["y"] - g[0]["y"]) <= CLUSTER_PX and abs(item["t"] - g[0]["t"]) <= CLUSTER_S * 2:
                        g.append(item)
                        break
                else:
                    groups.append([item])
            for g in groups:
                self._spend(g[0]["t"], len(g), sum(i["x"] for i in g) / len(g), sum(i["y"] for i in g) / len(g), [i["type"] for i in g],
                            [i["id"] for i in g])
            self.pending = []
        new = self.deploys[before:]
        self._retype(t)
        return new

    # 2026-12-05 (overnight run, 934 deploys in 76 matches): 69 % had a card name when they were charged, another 11 % got one on a nearby unit
    # within 6 s (median 2.4 s later), 21 % never. A deploy charged by head count (1 unit = 3 elixir ...) keeps that guess for good, so the
    # estimate stays wrong after the troop is named. While its tracks are remembered, the charge is corrected to the named card's cost.
    RETYPE_S = 15.0
    RETYPE_VOTES = 2

    def _retype(self, t: float) -> None:
        by_id = {tr["id"]: tr for tr in self.tracks}
        for d in reversed(self.deploys):
            if t - BADGE_DELAY_S - d["t"] > self.RETYPE_S:
                break
            if d.get("typed") or d.get("over_budget"):
                continue
            # (a name seen on one sample of a dying unit re-priced a play as "Wizard": the name must have held for RETYPE_VOTES samples)
            pairs = [(by_id[m]["type"], m) for m in d.get("_members") or [] if m in by_id and by_id[m].get("type")
                     and by_id[m]["votes"].get(by_id[m]["type"], 0) >= self.RETYPE_VOTES]
            if self.pool or self.prior is not None:
                pairs = [(resolve_family(tt, d["units"], self.pool, self.prior), m) for tt, m in pairs]
            split = self._split_cards(pairs)
            if not split:
                continue
            name = split[0][0]                              # one play is one card: the name most of its units carry
            cost = self._card_cost(name, d["units"])
            had = d.get("had", self.cap)
            alt = LOOKALIKE.get(name)
            if alt in self.table and cost > had + OVER_BUDGET_SLACK and self.table[alt][0] < cost:
                name, cost = alt, self.table[alt][0]
            same = any(e is not d and e.get("card") == name and abs(e["t"] - d["t"]) <= DUP_S
                       and abs(e["x"] - d["x"]) <= DUP_PX and abs(e["y"] - d["y"]) <= DUP_PX for e in self.deploys)
            if same:
                cost = 0.0                                  # the units of a card charged moments ago (named too late for _spend to see it)
            diff = d["assumed_cost"] - cost                 # positive: they spent less than charged -> give it back
            self.mid = min(self.cap, max(0.0, self.mid + diff))
            self.lo = min(self.cap, max(0.0, self.lo + (d["assumed_cost"] + 1.0 - cost)))
            self.hi = min(self.cap, max(0.0, self.hi + (1.0 - cost)))
            self.lo, self.hi = min(self.lo, self.mid), max(self.hi, self.mid)
            self.charged -= diff
            self.detected_cost -= diff
            self.retyped += 1
            if same:
                self.merged += 1
                self.deploys.remove(d)
                continue
            over = cost > had + OVER_BUDGET_SLACK           # named after the fact: was it more than they held when it was played?
            if over:
                self.over_budget += 1
            d.update(assumed_cost=cost, typed=True, types=[name], card=name, retyped=True, over_budget=over)
            self._observe_prior(name)

    def _observe_prior(self, name: str) -> None:
        """A card named confidently (held for RETYPE_VOTES samples): tell the draft prior it was seen. Never raises."""
        if self.prior is None or not name:
            return
        try:
            self._prior_seen[name] = self._prior_seen.get(name, 0) + 1
            self.prior.observe(self._prior_seen)
        except Exception:
            pass

    def snapshot(self) -> dict[str, Any]:
        return {
            "elixir_est": round(self.mid, 1), "elixir_low": round(self.lo, 1), "elixir_high": round(self.hi, 1),
            "deploys_seen": len(self.deploys),
            "last_deploy_t": self.deploys[-1]["t"] if self.deploys else None,
            "last_deploy_x": self.deploys[-1]["x"] if self.deploys else None,
            "last_deploy_y": self.deploys[-1]["y"] if self.deploys else None,
            "last_deploy_types": self.deploys[-1]["types"] if self.deploys else [],
            "last_deploy_cost": self.deploys[-1]["assumed_cost"] if self.deploys else None,
            "last_deploy_card": self.deploys[-1].get("card") if self.deploys else None,
            "spawned": self.spawned,
            "over_budget": self.over_budget,
            "merged": self.merged,
            "retyped": self.retyped,
            # 2026-12-05: what they played in the last RECENT_PLAYS_S seconds, for the attack rule (advise round 27) and the panel
            "recent": [{"t": d["t"], "x": d["x"], "cost": d["assumed_cost"], "typed": d["typed"], "card": (d["types"][0] if len(d["types"]) == 1 else None)}
                       for d in self.deploys if self.last_t is not None and self.last_t - d["t"] <= RECENT_PLAYS_S],
            "charged": round(self.charged, 1),
            "basis": "tracked units (type voted per track), one play per card at the card's cost, unnamed plays by group size and never more "
                     "than they held; spawn of a parent seen moments ago is free; spells are not seen (the estimate is an upper guess); "
                     "over_budget counts the named plays that cost more than the estimate held (estimate re-synced)",
            **self.cycle().snapshot(),
        }

    # ---- card cycle (2026-12-08) --------------------------------------------------------------------------------
    def note_play(self, t: float, card: Optional[str], cost: Optional[float] = None) -> None:
        """A play the unit tracker cannot see (an inferred spell, e.g. from spells.py): it enters the card cycle. With `cost` (optional,
        2026-12-13) that elixir is also taken from the estimate and its bounds, never below 0; without it the estimate is untouched,
        as before."""
        self.extra_plays.append((float(t), card))
        if cost is not None and cost > 0:
            self.charged += min(float(cost), self.mid)
            self.mid, self.lo, self.hi = (max(0.0, v - float(cost)) for v in (self.mid, self.lo, self.hi))

    def cycle(self) -> "CardCycle":
        """The opponent's card cycle rebuilt from the current deploys (deploys are re-typed, merged and removed after the fact, so the cycle
        is recomputed rather than kept) plus the plays given to note_play."""
        cc = CardCycle()
        plays = [(d["t"], cycle_card(d, self.table)) for d in self.deploys] + list(getattr(self, "extra_plays", []))
        for t, card in sorted(plays, key=lambda p: p[0]):
            if card is not False:
                cc.play(t, card)
        return cc


# ---------------------------------------------------------------------------------------------------------------------
# Card cycle (2026-12-08). 8-card deck, 4 in hand; a played card goes to the back of a 4-card queue and is drawn again after 4 more
# plays (same rule as opponent_deck.py / cycle.py). So the 4 cards NOT in hand are the last 4 plays: a card with k plays after its last
# play (k = 0..3) cannot be in hand, and is back after 4 - k more plays. Every miss (an unseen spell, a play the tracker lost) makes the
# real k larger than the seen k, so "out of hand" can be wrong only when plays are missed or a play is misnamed; "in hand possible" is
# never wrong for that reason. Unnamed plays advance the cycle (they are a card) but name nothing. Mirror: the Mirror card cycles, the
# copied card does not.
DECK_SIZE, QUEUE_SIZE = 8, 4
KEY_SPELLS = ("Fireball", "Arrows", "Zap", "The Log", "Rocket")
CARD_ALIASES = {"Log": "The Log"}
WIN_CONDITIONS = ("Giant", "Hog Rider", "Battle Ram", "Balloon", "Golem", "Royal Giant", "Goblin Giant", "Electro Giant", "Lava Hound",
                  "X-Bow", "Mortar", "Graveyard", "Goblin Barrel", "Miner", "Ram Rider", "Wall Breakers", "Elixir Golem", "Goblin Drill",
                  "Skeleton Barrel", "Three Musketeers", "P.E.K.K.A", "Royal Hogs")
NOT_CARDS = {"Goblin Brawler", "Golemite", "Elixir Golemite", "Lava Pups"}     # spawn of another card, never played


def cycle_card(d: dict, table: dict | None = None):
    """The card one deploy put into the cycle: the Mirror for a mirrored play, None for an unnamed play, False for something that is not a
    play (a spawn named as a card, a free Brawler)."""
    if d.get("mirror"):
        return "Mirror"
    card = d.get("card")
    if card is None:
        types = d.get("types") or []
        card = types[0] if len(types) == 1 else None
    if card is None:
        return None if (d.get("assumed_cost") or 0) > 0 or not d.get("typed") else False
    card = CARD_ALIASES.get(card, card)
    if card in NOT_CARDS or (table and card in table and not table[card][0]):
        return False
    return card


class CardCycle:
    """Feed every play in order with play(t, card) (card None = unnamed play)."""

    def __init__(self) -> None:
        self.plays: list = []           # (t, card or None)
        self.last_idx: dict = {}        # card -> index of its last play
        self.count: dict = {}           # card -> times played
        self.repeats: list = []         # (card, plays between) for a card played again before 4 other plays: a miss or a misname

    def play(self, t: float, card: Optional[str]) -> None:
        card = CARD_ALIASES.get(card, card) if card else None
        n = len(self.plays)
        if card is not None:
            if card in self.last_idx and n - self.last_idx[card] - 1 < QUEUE_SIZE:
                self.repeats.append((card, n - self.last_idx[card] - 1))
            self.last_idx[card] = n
            self.count[card] = self.count.get(card, 0) + 1
        self.plays.append((t, card))

    def deck(self) -> dict:
        """Seen cards (first-seen order, up to 8; with more than 8 names, the 8 most played: the rest are misnames) and unknown slots."""
        names = sorted(self.last_idx, key=lambda c: min(i for i, (_, k) in enumerate(self.plays) if k == c))
        extra = []
        if len(names) > DECK_SIZE:
            keep = set(sorted(names, key=lambda c: (-self.count[c], names.index(c)))[:DECK_SIZE])
            extra = [c for c in names if c not in keep]
            names = [c for c in names if c in keep]
        return {"cards": names, "unknown_slots": DECK_SIZE - len(names), "complete": len(names) == DECK_SIZE, "extra": extra}

    def plays_since(self, card: str) -> Optional[int]:
        card = CARD_ALIASES.get(card, card)
        i = self.last_idx.get(card)
        return None if i is None else len(self.plays) - i - 1

    def plays_until_back(self, card: str) -> int:
        """0 = may be in hand; k = needs k more plays (seen ones; missed plays only shorten it)."""
        k = self.plays_since(card)
        return 0 if k is None else max(0, QUEUE_SIZE - k)

    def in_hand_possible(self, card: str) -> bool:
        return self.plays_until_back(card) == 0

    def out_of_cycle(self, cards) -> list:
        """Those of `cards` that cannot be in their hand now."""
        return [CARD_ALIASES.get(c, c) for c in cards if not self.in_hand_possible(c)]

    def counter_out(self, counters) -> bool:
        """True when every card of `counters` they have shown is out of hand and at least one was shown (e.g. their only small spell)."""
        shown = [c for c in counters if CARD_ALIASES.get(c, c) in self.last_idx]
        return bool(shown) and all(not self.in_hand_possible(c) for c in shown)

    def spell_out(self, spell: str) -> bool:
        return not self.in_hand_possible(spell)

    def hand(self) -> Optional[list]:
        """Their exact hand: only when all 8 cards are known and the last 4 plays are named and distinct."""
        dk = self.deck()
        q = [c for _, c in self.plays[-QUEUE_SIZE:]]
        if not dk["complete"] or dk["extra"] or len(q) < QUEUE_SIZE or None in q or len(set(q)) < QUEUE_SIZE:
            return None
        return [c for c in dk["cards"] if c not in q]

    def snapshot(self) -> dict:
        dk = self.deck()
        per = {c: {"in_hand_possible": self.in_hand_possible(c), "plays_until_back": self.plays_until_back(c),
                   "last_t": self.plays[self.last_idx[c]][0], "played": self.count[c]} for c in dk["cards"]}
        out = [c for c in dk["cards"] if not per[c]["in_hand_possible"]]
        return {
            "opp_deck": dk,
            "opp_cycle": {"plays": len(self.plays), "queue": [c for _, c in reversed(self.plays[-QUEUE_SIZE:])], "hand": self.hand(),
                          "cards": per, "repeats": len(self.repeats)},
            "opp_out_of_cycle": {"cards": out, "key_spells": [c for c in out if c in KEY_SPELLS],
                                 "win_conditions": [c for c in out if c in WIN_CONDITIONS],
                                 "key_spells_shown": [c for c in dk["cards"] if c in KEY_SPELLS]},
        }


# ---------------------------------------------------------------------------------------------------------------------
# Game clock (perception round 2026-11-27). The recorder's t starts when the battle HUD appears, which is NOT the game's 0:00: over 52 archived
# matches the first whole-elixir step of our own bar (the reader is integer-quantised: 8.05, 9.07 ...) put t = 0 at game second 9.4 (median,
# 5.5-12.2), and double elixir (2.8 -> 1.4 s per elixir, measured from our own bar's steps) begins at recorder t ~ 105-120. The opponent model
# used (first reading - 5) x 2.8 = 8.5 s for an 8.05 reading. GameClock keeps the offset (game seconds at t = 0): first from the first reading
# (middle of its whole-elixir bucket), then exactly from the first upward step before any spend. A first reading at the cap (10) means the
# recorder came in late (a restart mid-match, 115906_m1): `late_start`, and the offset is only a lower bound.
SEC_PER_ELIXIR0 = 2.8


class GameClock:
    def __init__(self, start: float = 5.0) -> None:
        self.start = start
        self.offset: Optional[float] = None
        self.src: Optional[str] = None
        self.late_start = False
        self._prev: Optional[float] = None
        self._spent = False

    def update(self, t: float, elixir: Optional[float]) -> Optional[float]:
        if elixir is None:
            return self.offset
        e = float(elixir)
        if self.offset is None:
            if e >= 9.95:
                self.offset, self.src, self.late_start = (10.0 - self.start) * SEC_PER_ELIXIR0, "capped_first_reading", True
            else:
                self.offset = max(0.0, (math.floor(e + 0.05) + 0.5 - self.start) * SEC_PER_ELIXIR0) - t
                self.src = "first_reading"
        elif self.src in ("first_reading", "capped_first_reading") and not self._spent and self._prev is not None and t <= 25.0:
            d = e - self._prev
            if d < -0.5:
                self._spent = True
            elif 0.7 <= d <= 1.3 and e < 9.95:
                k = round(e)
                self.offset, self.src = (k - self.start) * SEC_PER_ELIXIR0 - t, "first_step"
                self.late_start = False
        self._prev = e
        return self.offset

    def snapshot(self, t: float) -> dict:
        return {"offset_s": None if self.offset is None else round(self.offset, 2), "src": self.src, "late_start": self.late_start,
                "game_t": None if self.offset is None else round(t + self.offset, 2)}


def estimate_clock_offset(points: list) -> float:
    """Offset (game s at recorder t = 0) from [(t, elixir)] of the first seconds of a match (GameClock; 0.0 without readings)."""
    gc = GameClock()
    for t, e in points:
        gc.update(t, e)
    return gc.offset or 0.0
