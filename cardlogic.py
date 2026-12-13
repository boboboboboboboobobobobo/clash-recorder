"""cardlogic.py: a role-based play engine for ANY Clash Royale card (standard library only, no I/O except reading data/*.json once).

advise.py only knew its twelve original cards. This module derives, for every card name it is given, a PROFILE (cost, kind, role,
targets, speed, range, hit points, counters, placement tiles) from the research data and scores plays with it:

    data/cards_knowledge/{ground_troops,air_champions,spells_buildings}.json   per-card role, targets, how_to_play_it, how_to_defend_it,
                                                                               hard/soft counters, placement tiles, spell radius, tower damage
    data/cards_all.json (clash_recorder.cardstats)                             fallback stats: cost, hp, count, flying, splash
    cards.json (the `kb` dict advise.py passes)                                observed costs win over every other source
    (nothing)                                                                  a generic troop at a safe tile behind the tower

Public surface (advise.py calls these; tests/test_cardlogic.py pins them):

    profile(name, kb=None) -> Profile                    role / targets / cost / counters of a card (cached)
    cost_of(name, kb=None) -> float                      observed cost, else data, else an assumed 4
    tower_damage_info(name) -> (damage, source) | None   2026 crown-tower damage of a spell (spells_buildings.json)
    analyse_group(units, value) -> Group                 what the enemy group is (air / ground / swarm / tank / ranged / pullable)
    rank_defenders(avail, group, lane, ctx) -> [Candidate]   best answer first; each has score, reason and a placement tile
    plan_spell(name, units, ...) -> dict | None          generic aimed spell (radius / damage / kill tables of the data)
    defence_spell(avail, units, ...) -> dict | None      which spell of the hand (if any) answers this group, with the reason
    offence_play(ctx) -> dict | None                     win condition / support / spell / building / champion / pressure play when nothing threatens
    support_order(avail, tank, ...) -> [names]           cards worth putting behind a tank or a survivor
    dead_slot_play(name, ctx) -> dict | None             a card that has waited in hand for DEAD_SLOT_S: the sensible way to play it anyway
    DeckModel                                            the 8 cards of the deck (given, else those seen in the hand so far)
    coverage() -> dict                                   cards with explicit logic vs cards that run on the generic role engine

Every number that is not read from a data file is a named constant below and labelled ASSUMPTION. Nothing here was tested in a live
match; the data files themselves say 'low' or 'medium' confidence for most cards, and the profile carries that flag (`confidence`) so
callers (and the reason text) treat a 'low' card as a hint, not a fact.
"""
from __future__ import annotations

import json
import math
import re
import sys
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Iterable, Optional

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from clash_recorder import tiles as T  # noqa: E402

DATA = ROOT / "data"
KNOWLEDGE_FILES = ("ground_troops", "air_champions", "spells_buildings")

# the cards advise.py had explicit rules for before this module existed: a hand made only of these runs the old code unchanged
LEGACY_CARDS = frozenset({"Knight", "Archers", "Minions", "Arrows", "Spear Goblins", "Giant", "Musketeer", "Mini P.E.K.K.A", "Skeletons",
                          "Fireball", "Goblin Cage", "Valkyrie"})
# cards that can be dropped anywhere on the arena (not only on our half): spells and the "tunnel / barrel / drill" cards
ANYWHERE_CARDS = frozenset({"Miner", "Goblin Barrel", "Goblin Drill", "Graveyard", "Royal Delivery"})

# ---- constants (ASSUMPTION unless a comment names a data file) ---------------------------------------------------------------------------
DEFAULT_COST = 4.0              # ASSUMPTION: a card with no data and no observed cost costs this (the median card)
ENEMY_LEVEL_HP_NOTE = "hit points are level 11 (data files); spell damage is level 11: an equal-level matchup is assumed"
LANE_COL = {"left": T.BRIDGE_COLS[0], "right": T.BRIDGE_COLS[1]}
CENTRE_COL = 8.5
CL_OVERRIDE_MARGIN = 1.0        # a generic pick replaces the old advisor's pick only when it scores this much better
MIN_DEFENDER_SCORE = -1.0       # below this no card in hand is a sensible answer
SUPPORT_MIN_SCORE = 1.0
TOWER_FOOTPRINTS = (T.TOWERS["own_left"], T.TOWERS["own_right"], T.TOWERS["own_king"])
TRAVEL_S = {"Zap": 0.1, "The Log": 0.6, "Giant Snowball": 0.6, "Barbarian Barrel": 0.6, "Fireball": 0.9, "Arrows": 0.5, "Poison": 0.7,
            "Rocket": 2.0, "Lightning": 0.6, "Freeze": 0.4, "Rage": 0.3, "Tornado": 0.5, "Earthquake": 0.3, "Void": 0.6, "Goblin Curse": 0.5,
            "Vines": 0.5}                   # ASSUMPTION: seconds from the drop to the hit (Fireball 10 tiles/s and Rocket 5.8 tiles/s from micro_rules.json)
DEFAULT_TRAVEL_S = 0.8
# 2026-11-27 spell audit: projectile spells fly from OUR king tower, so their flight time grows with the distance (data/micro_rules.json speeds, raw/60):
# Fireball 10 tiles/s is 0.5 s at our tower but 1.4 s at the bridge, Rocket 5.83 tiles/s up to 4 s at their tower. TRAVEL_S stays for the rest.
KING_TILE = (8.5, 28.5)                     # our king tower centre (tiles.TOWERS own_king cols 7-10, rows 27-30)
PROJECTILE_TPS = {"Arrows": 18.33, "Fireball": 10.0, "Rocket": 5.83, "Giant Snowball": 13.33}
# rolling spells: (half width, roll length) in tiles; they start where they are dropped and roll toward the enemy (up the screen)
LINE_SPELLS = {"The Log": (1.95, 10.1), "Barbarian Barrel": (1.3, 4.5)}   # widths: data radius_tiles; lengths: ASSUMPTION (Log ~10-11 tiles, Barrel ~4.5)
ROLL_TPS = 6.0                               # rolling speed of both (data/micro_rules.json 360 raw)
LINE_BEHIND_T = 0.3                          # a rolling spell is dropped this far behind (below) the deepest unit it should hit
DEFAULT_RADIUS = 2.5            # ASSUMPTION: a damage spell whose radius the data does not give (Void, Party Rocket) is treated as Fireball-sized
POISON_TOTAL_DAMAGE = 600.0     # spells_buildings.json: "treat 560-728 total as a range": the low end, because units walk out of the circle
FAST_UNIT_SPEED = 1.5           # tiles/s: a unit this fast leaves a damage-over-time circle early
RESET_TARGETS = {"Inferno Dragon", "Sparky", "Electro Wizard", "Prince", "Dark Prince", "Battle Ram", "Bandit", "Ram Rider", "Hog Rider", "Mega Knight",
                 "Inferno Tower", "Executioner", "Royal Ghost", "Lumberjack", "Mini P.E.K.K.A", "P.E.K.K.A"}   # data: Zap "reset an Inferno / Sparky / Hog charge"
PULL_CLASS_IN_LINE = {"Hog Rider", "Battle Ram", "Ram Rider", "Royal Hogs", "Wall Breakers", "Prince", "Dark Prince", "Bandit"}   # placements: "in line (Hog/Ram)"
OVERPAY_MAX = 2.5               # a defender may cost at most the group's elixir value + this (advise.py's R13 then applies its tighter +1)
TORNADO_MIN_VALUE = 6.0         # a 3-elixir set-up spell is only worth it against a group this valuable (the follow-up spell must be affordable at once)
RESET_TILES = 4.0               # a Zap "reset" only when the charging unit is this close to our tower
SWARM_MAX_HP = 400              # a ground unit with fewer hit points than this (level 11) counts as swarm material
TANK_MIN_HP = 2500
MINI_TANK_MIN_HP = 1400
RANGED_MIN_RANGE = 3.0
DEAD_SLOT_S = 45.0              # same as advise.DEAD_SLOT_S (R7)
DEAD_SLOT_MIN_SPARE = 2.0       # a dead-slot card is played only with this much elixir left over (the executor's own fallback keeps 2.5)
FAST_WC_GAP_S = 12.0            # a win condition cycles at most this often when nothing else triggers it
PUNISH_WINDOW_S = 5.0
LEAK_ELIXIR = 9.0               # at or above this a win condition is played instead of leaking elixir
COLLECTOR_MIN_ELIXIR_SPARE = 3.0
COLLECTOR_LATEST_S = 130.0      # ASSUMPTION: a 6-elixir collector needs about 55 s to pay itself back
HEAVY_GATE_CAP = 9.5            # elixir estimate that always suffices for a heavy tank (the bar floors at 9)

# ---- explicit logic tables (the "specific" cards; everything else is derived from data by role) ---------------------------------------------
SPELL_KIND = {
    "Arrows": "small_area", "Zap": "small", "The Log": "small_ground", "Giant Snowball": "small", "Barbarian Barrel": "small_ground",
    "Fireball": "area", "Poison": "dot", "Earthquake": "dot_ground", "Goblin Curse": "dot", "Void": "area",
    "Rocket": "big", "Party Rocket": "big", "Lightning": "big3", "Freeze": "freeze", "Rage": "rage", "Tornado": "tornado",
    "Vines": "util", "Clone": "clone", "Mirror": "mirror", "Graveyard": "spawn_tower", "Goblin Barrel": "spawn_tower",
    "Royal Delivery": "spawn_defence",
}
# per damage spell: (minimum units killed, minimum value - cost, ground only, hits towers by the data)
SPELL_RULES = {
    "small": (2, 0.0), "small_area": (3, -0.5), "small_ground": (2, 0.0), "area": (2, 1.0), "dot": (2, 0.0), "dot_ground": (2, 0.0),
    "big": (1, 1.5), "big3": (1, 1.0),
}
BUILDING_KIND = {
    "Cannon": "defensive", "Tesla": "defensive", "Inferno Tower": "defensive", "Bomb Tower": "defensive", "Goblin Cage": "defensive",
    "Tombstone": "spawner", "Goblin Hut": "spawner", "Furnace": "spawner", "Barbarian Hut": "spawner", "Goblin Drill": "spawner",
    "Mortar": "siege", "X-Bow": "siege", "Elixir Collector": "eco", "Party Hut": "spawner",
}
# unit kinds the heuristics would misjudge, set by hand: fast / heavy win conditions, tunnel cards, bridge pressure, tank killers, air win conditions
UNIT_KIND = {
    "Hog Rider": "wc_fast", "Battle Ram": "wc_fast", "Ram Rider": "wc_fast", "Royal Hogs": "wc_fast", "Balloon": "wc_fast", "Wall Breakers": "wc_fast",
    "Skeleton Barrel": "wc_fast",
    "Giant": "wc_heavy", "Golem": "wc_heavy", "Royal Giant": "wc_heavy", "Electro Giant": "wc_heavy", "Lava Hound": "wc_heavy",
    "Goblin Giant": "wc_heavy", "Rune Giant": "wc_heavy", "Super Lava Hound": "wc_heavy",
    "Miner": "wc_anywhere", "Goblin Drill": "wc_anywhere", "Goblin Barrel": "wc_anywhere", "Graveyard": "wc_anywhere",
    "Bandit": "pressure", "Prince": "pressure", "Dark Prince": "pressure", "Elixir Golem": "wc_heavy", "Lumberjack": "pressure",
    "Suspicious Bush": "wc_fast", "Terry": "wc_fast",
    "Mega Knight": "tank_melee", "Giant Skeleton": "tank_melee", "Ice Golem": "mini_tank", "Knight": "mini_tank", "Valkyrie": "splash_melee",
    "P.E.K.K.A": "tank_killer", "Mini P.E.K.K.A": "tank_killer", "Royal Ghost": "melee", "Guards": "swarm", "Skeleton Army": "swarm",
    "Goblin Gang": "swarm", "Barbarians": "swarm", "Minion Horde": "air_swarm", "Bats": "air_swarm", "Minions": "air_swarm",
    "Mega Minion": "air", "Baby Dragon": "air_splash", "Inferno Dragon": "air", "Electro Dragon": "air_splash", "Phoenix": "air",
    "Flying Machine": "air", "Skeleton Dragons": "air_splash",
    # 2026-12-08 card coverage: cards that only had a role from attack_roles.json now have a hand-set kind too (same kind as their role, so the
    # play is unchanged; it documents the intent). Sparky / Night Witch / Mother Witch / Battle Healer / Zappies follow a tank, never alone;
    # Fisherman defends (pull) then counter-pushes; Goblin Demolisher is a defensive splash card.
    "Sparky": "support", "Night Witch": "support", "Mother Witch": "support", "Battle Healer": "support", "Zappies": "support",
    "Fisherman": "counter_push", "Goblin Demolisher": "defender",
    # event / Triple-Draft-only cards that are in cards_all.json but not in card_facts.json (roles: attack_roles.json "event_cards")
    "Santa Hog Rider": "wc_fast", "Super Ice Golem": "wc_heavy", "Raging Prince": "pressure", "Super Mini P.E.K.K.A": "tank_killer",
    "Super Archers": "support", "Super Magic Archer": "support", "Super Witch": "support",
}
CHAMPIONS = {"Archer Queen", "Golden Knight", "Skeleton King", "Mighty Miner", "Monk", "Little Prince", "Goblinstein", "Boss Bandit", "Terry"}

# 2026-12-06: data/cards_knowledge/attack_roles.json gives EVERY card one attack role (merged from the hand tables above, card_facts tags and the 1206
# research, see its meta). A troop or champion that UNIT_KIND does not name takes the unit kind of its role, so no card is "generic" any more.
ROLE_VOCAB = ("win_condition_fast", "win_condition_heavy", "win_condition_anywhere", "bridge_pressure", "support_behind_tank", "cycle_filler",
              "counter_push_only", "defence_only", "spell_damage", "spell_utility", "defensive_building", "spawner_building", "siege_building", "eco_building")
ROLE_UNIT_KIND = {"win_condition_fast": "wc_fast", "win_condition_heavy": "wc_heavy", "win_condition_anywhere": "wc_anywhere", "bridge_pressure": "pressure",
                  "support_behind_tank": "support", "cycle_filler": "cycle", "counter_push_only": "counter_push", "defence_only": "defender"}
NON_WC_KINDS = ("pressure", "mini_tank", "tank_melee", "splash_melee", "tank_killer", "melee", "swarm", "air_swarm", "air", "air_splash",
                "support", "cycle", "counter_push", "defender")
NOT_ALONE_ROLES = ("support_behind_tank", "counter_push_only", "defence_only", "cycle_filler")   # never sent across the bridge on their own
PRESSURE_MIN_SPARE = 3.0        # ASSUMPTION: a bridge-pressure card goes when this much elixir stays (a Prince at 8 elixir, a Bandit at 6)

PRIMARY_ORDER = ("champion", "win_condition", "tank", "air_splash", "splash", "swarm", "tank_killer", "air", "ranged_dps", "mini_tank",
                 "melee_dps", "support")


# ---- data loading ------------------------------------------------------------------------------------------------------------------------
_ALIASES = {"log": "thelog", "minipekka": "minipekka", "pekka": "pekka", "skeletonarmy": "skeletonarmy", "arrow": "arrows"}


def key_of(name: Optional[str]) -> str:
    k = re.sub(r"[^a-z0-9]", "", str(name or "").lower())
    return _ALIASES.get(k, k)


_CACHE: dict = {}


def attack_roles() -> dict:
    """{key: entry} of data/cards_knowledge/attack_roles.json (attack_role, attack_how, attack_when, defend_*, bad_against, spawns, basis ...); {} if missing."""
    if "roles" not in _CACHE:
        doc = _read(DATA / "cards_knowledge" / "attack_roles.json") or {}
        cards = dict(doc.get("event_cards") or {})       # 2026-12-08: event-only cards (not in card_facts.json); the main table wins on a clash
        cards.update(doc.get("cards") or {})
        _CACHE["roles"] = {key_of(n): dict(c, _name=n) for n, c in cards.items() if isinstance(c, dict) and c.get("attack_role") in ROLE_VOCAB}
    return _CACHE["roles"]


def attack_info(name: Optional[str]) -> Optional[dict]:
    return attack_roles().get(key_of(name))


def _read(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def _num(v, default=None):
    """A number from a number or the first number in a string ('1 (+1 Guardienne)' -> 1.0); `default` when there is none."""
    if isinstance(v, bool):
        return default
    if isinstance(v, (int, float)):
        return float(v)
    if isinstance(v, str):
        m = re.match(r"\s*(\d+(?:\.\d+)?)", v)
        if m:
            return float(m.group(1))
    return default


def _knowledge() -> dict:
    """{key: merged knowledge entry}. A card listed in two files (air + ground lists overlap on 20 cards) takes the entry with more filled
    fields and fills its gaps from the other; the entry from spells_buildings.json wins for spells and buildings."""
    if "know" in _CACHE:
        return _CACHE["know"]
    out: dict = {}
    for fname in KNOWLEDGE_FILES:
        doc = _read(DATA / "cards_knowledge" / f"{fname}.json") or {}
        for name, c in (doc.get("cards") or {}).items():
            if not isinstance(c, dict):
                continue
            k = key_of(name)
            c = dict(c, _name=name, _file=fname)
            if k not in out:
                out[k] = c
                continue
            old = out[k]
            filled = lambda d: sum(1 for v in d.values() if v not in (None, "", [], {}))   # noqa: E731
            first, second = (old, c) if (filled(old) >= filled(c) or old.get("type") in ("spell", "building")) else (c, old)
            merged = dict(first)
            for f, v in second.items():
                if merged.get(f) in (None, "", [], {}) and v not in (None, "", [], {}):
                    merged[f] = v
            out[k] = merged
    _CACHE["know"] = out
    return out


def _facts() -> dict:
    """Round 19: data/card_facts.json {key: row} (one table of all 125 playable cards, level 11, with sources; tools/build_card_facts.py)."""
    if "facts" not in _CACHE:
        doc = _read(DATA / "card_facts.json") or {}
        _CACHE["facts"] = {key_of(n): f for n, f in (doc.get("cards") or {}).items()}
    return _CACHE["facts"]


def facts(name: Optional[str]) -> Optional[dict]:
    return _facts().get(key_of(name))


def _apply_facts(p: "Profile", fx: dict) -> None:
    """Round 19: the facts table wins where it is fresher than the knowledge / 2023 files (a research row, R19) or fills what they lack:
    cost (unless observed in cards.json), type (Furnace is a troop since Aug 2025), targets (Goblin Demolisher hits ground; Rune Giant and the
    Goblinstein Monster target buildings), numbers, lifetime and the role tags."""
    fresh = any(str(s_).startswith(("R19", "OBS")) for s_ in (fx.get("src") or []))
    if fx.get("cost") is not None and p.cost_source != "cards.json" and (fresh or p.cost_source in ("assumed", "knowledge", "cards_all")):
        if p.cost != float(fx["cost"]):
            p.cost, p.cost_source = float(fx["cost"]), "card_facts"
    t = fx.get("type")
    if t in ("troop", "champion", "spell", "building") and (fresh or p.source == "generic"):
        p.kind = t
    tg = fx.get("targets")
    if p.kind != "spell" and tg and (fresh or p.source == "generic"):
        if tg == "buildings":
            p.targets, p.hits_air, p.hits_ground, p.buildings_only = "buildings", False, True, True
        elif tg == "air_ground":
            p.targets, p.hits_air, p.hits_ground, p.buildings_only = "both", True, True, False
        elif tg == "ground":
            p.targets, p.hits_air, p.hits_ground, p.buildings_only = "ground", False, True, False
    for fld, attr in (("hp", "hp"), ("dmg", "dmg"), ("range", "range"), ("speed", "speed"), ("hit_s", "hit_speed"), ("lifetime_s", "lifetime")):
        v = fx.get(fld)
        if v is not None and (getattr(p, attr) is None or fresh):
            setattr(p, attr, float(v))
    if fx.get("count") and (p.count == 1 or fresh):
        p.count = int(fx["count"])
    if fx.get("flying"):
        p.flying = True
    if fx.get("anywhere"):
        p.anywhere = True
    if (fx.get("splash") or 0) > 0:
        p.splash = True


def _stats():
    """clash_recorder.cardstats (cards_all.json) or None."""
    if "stats" not in _CACHE:
        try:
            from clash_recorder import cardstats
            cardstats.load()
            _CACHE["stats"] = cardstats
        except Exception:
            _CACHE["stats"] = None
    return _CACHE["stats"]


def known(name: Optional[str]) -> bool:
    """True when some data file describes the card."""
    k = key_of(name)
    if k in _knowledge():
        return True
    cs = _stats()
    try:
        return bool(cs is not None and cs.card(name))
    except Exception:
        return False


# ---- profile -------------------------------------------------------------------------------------------------------------------------------
@dataclass
class Profile:
    name: str
    cost: float
    kind: str = "troop"                 # troop | champion | spell | building
    role: str = "melee_dps"             # primary role (PRIMARY_ORDER, spell_*, building_*)
    roles: set = field(default_factory=set)
    targets: str = "ground"             # ground | air | both | buildings | none
    hits_air: bool = False
    hits_ground: bool = True
    buildings_only: bool = False
    flying: bool = False
    speed: Optional[float] = None       # tiles/s (RoyaleAPI raw / 60)
    range: Optional[float] = None       # tiles
    hp: Optional[float] = None          # level 11 hit points of one unit
    dmg: Optional[float] = None         # per hit (troop) / total (spell), level 11
    hit_speed: Optional[float] = None
    count: int = 1
    splash: bool = False
    radius: Optional[float] = None      # spells, tiles
    tower_dmg: Optional[float] = None   # spells: damage to a crown tower, 2026 (spells_buildings.json)
    spell_kind: Optional[str] = None
    building_kind: Optional[str] = None
    unit_kind: Optional[str] = None
    attack_role: Optional[str] = None   # attack_roles.json: ROLE_VOCAB entry (every card has one)
    anywhere: bool = False
    lifetime: Optional[float] = None
    tags: list = field(default_factory=list)     # round 19: data/card_facts.json role tags (win_condition, tank, building_defensive ...)
    hard: list = field(default_factory=list)
    soft: list = field(default_factory=list)
    spells_vs: list = field(default_factory=list)
    synergies: list = field(default_factory=list)
    what_it_counters: list = field(default_factory=list)
    weaknesses: list = field(default_factory=list)
    kills: set = field(default_factory=set)      # spell: names of cards every unit of which dies to one cast (equal level, data table)
    defend_entries: list = field(default_factory=list)   # how_to_defend_it of THIS card: who counters it and where
    play_entries: list = field(default_factory=list)     # how_to_play_it of this card
    pull_tiles: dict = field(default_factory=dict)
    ability: Optional[dict] = None
    confidence: str = "none"            # data confidence: high | medium | low | none
    source: str = "generic"             # knowledge | cards_all | cards.json | generic
    cost_source: str = "assumed"

    @property
    def is_unit(self) -> bool:
        return self.kind in ("troop", "champion")

    @property
    def is_wincon(self) -> bool:
        return self.role == "win_condition" or self.unit_kind in ("wc_fast", "wc_heavy", "wc_anywhere")

    @property
    def fast(self) -> bool:
        return self.unit_kind == "wc_fast" or bool(self.speed and self.speed >= 1.8)

    @property
    def can_defend(self) -> bool:
        """It can fight enemy troops (a buildings-only troop, a utility spell and an eco building cannot)."""
        if self.kind == "spell":
            return False
        if self.kind == "building":
            return self.building_kind in ("defensive", "spawner") or (self.building_kind == "siege" and self.name == "Mortar")
        return not self.buildings_only

    def can_hit(self, other: "Profile") -> bool:
        if self.buildings_only and other.kind != "building":
            return False
        return self.hits_air if other.flying else self.hits_ground

    def conf_rank(self) -> int:
        c = (self.confidence or "none").lower()
        for lvl, r in (("high", 3), ("medium", 2), ("low", 1)):
            if c.startswith(lvl) or lvl in c:
                return r
        return 0


def _parse_targets(t: str, kind: str) -> tuple[str, bool, bool, bool]:
    """(targets, hits_air, hits_ground, buildings_only) from the data's free text ('both', 'air and ground, area', 'ground only', 'buildings', 'none; pulls')."""
    s = (t or "").lower().strip()
    if s.startswith("buildings"):
        return "buildings", False, True, True
    if s.startswith("none"):
        return "none", False, False, False
    if s.startswith("spawns"):
        air, gr = "air" in s, True
        return ("both" if air else "ground"), air, gr, False
    air = bool(re.search(r"\bair\b", s)) or s.startswith("both")
    gr = ("ground" in s) or s.startswith("both") or "troops" in s
    if "ground only" in s or ("ground" in s and not air):
        return "ground", False, True, False
    if air and not gr:
        return "air", True, False, False
    if air and gr:
        return "both", True, True, False
    if s.startswith("enemy troops") or s.startswith("3 highest"):
        return "both", True, True, False
    return ("ground" if kind != "spell" else "both"), False, True, False


def _text_roles(c: dict) -> str:
    r = c.get("role")
    if isinstance(r, list):
        return " ".join(str(x) for x in r).lower()
    return str(r or "").lower()


def _derive_unit_roles(p: Profile, txt: str) -> None:
    ai = attack_info(p.name)
    kind = UNIT_KIND.get(p.name) or (ROLE_UNIT_KIND.get((ai or {}).get("attack_role")) if ai else None)    # hand table first, then the role file
    p.unit_kind = kind
    roles: set = set()
    if p.kind == "champion" or p.name in CHAMPIONS:
        roles.add("champion")
    non_wc = kind in NON_WC_KINDS
    if kind in ("wc_fast", "wc_heavy", "wc_anywhere") or (not non_wc and (p.buildings_only or "win condition" in txt or "beatdown" in txt)):
        roles.add("win_condition")
    clean = re.sub(r"mini[ -]tank|tank[ -]killer|cheap tank|tank pull|tank plus ranged", "", txt)
    if kind in ("wc_heavy", "tank_melee") or (p.hp or 0) >= TANK_MIN_HP or (re.search(r"tank", clean) and (p.hp or 0) >= 2000):
        roles.add("tank")
    if "tank killer" in txt or "tank-killer" in txt or kind == "tank_killer":
        roles.add("tank_killer")
    if kind in ("mini_tank", "splash_melee") or "mini tank" in txt or "mini-tank" in txt or (MINI_TANK_MIN_HP <= (p.hp or 0) < TANK_MIN_HP and "tank" not in roles):
        roles.add("mini_tank")
    if p.flying or (kind or "").startswith("air"):
        roles.add("air")
    if kind == "air_splash":
        roles.add("air_splash")
    if p.splash or kind in ("splash_melee", "air_splash") or "splash" in txt or "anti-swarm" in txt or "swarm eraser" in txt:
        roles.add("splash")
    if p.count >= 3 or kind in ("swarm", "air_swarm") or ("swarm" in txt and (p.hp or 0) < 600):
        roles.add("swarm")
    if (p.range or 0) >= RANGED_MIN_RANGE:
        roles.add("ranged_dps")
    elif not p.buildings_only:
        roles.add("melee_dps")
    if "support" in txt or "healer" in txt or "buff" in txt:
        roles.add("support")
    if "spawner" in txt:
        roles.add("spawner")
    if kind == "pressure" or "bridge" in txt or "pressure" in txt:
        roles.add("pressure")
    if p.cost <= 2:
        roles.add("cheap")
    p.roles = roles
    for r in PRIMARY_ORDER:
        if r in roles:
            p.role = r
            break
    else:
        p.role = "melee_dps"


def _spell_profile(p: Profile, c: dict) -> None:
    p.kind = "spell"
    p.spell_kind = SPELL_KIND.get(p.name)
    p.anywhere = True
    if p.spell_kind is None:
        p.spell_kind = "big" if p.cost >= 5 else ("area" if p.cost >= 3 else "small")
    sk = p.spell_kind
    roles = {"spell"}
    if sk in ("small", "small_area", "small_ground"):
        roles |= {"spell_small", "spell_direct"}
    elif sk in ("area", "dot", "dot_ground"):
        roles |= {"spell_area"}
    elif sk in ("big", "big3"):
        roles |= {"spell_big", "spell_direct"}
    else:
        roles.add("spell_util")
    p.roles = roles
    p.role = next(r for r in ("spell_small", "spell_area", "spell_big", "spell_util") if r in roles)
    if sk in ("small_ground", "dot_ground"):
        p.hits_air, p.hits_ground = False, True
    elif sk in ("rage", "clone", "mirror", "spawn_tower", "spawn_defence"):
        p.hits_air, p.hits_ground = False, False
    p.radius = _num(c.get("radius_tiles")) or (DEFAULT_RADIUS if p.hits_air or p.hits_ground else None)
    tdp = c.get("tower_damage_pct")
    if isinstance(tdp, dict):
        v = tdp.get("crown_tower_dmg_l11")
        if isinstance(v, (int, float)) and not isinstance(v, bool) and v > 0:
            p.tower_dmg = float(v)
    one = (c.get("one_shots_by_level") or {}).get("level_11_vs_level_11")
    if isinstance(one, dict):
        p.kills = set(one.get("kills_every_unit_of") or [])
        d = _num(one.get("damage"))
        if d:
            p.dmg = d
    if p.dmg is None:
        p.dmg = _num(c.get("dmg_l11"))
    if sk == "dot":
        p.dmg = POISON_TOTAL_DAMAGE if p.name == "Poison" else (p.dmg or POISON_TOTAL_DAMAGE)


def _building_profile(p: Profile, c: dict) -> None:
    p.kind = "building"
    p.building_kind = BUILDING_KIND.get(p.name)
    txt = _text_roles(c)
    if p.building_kind is None:
        if "siege" in txt:
            p.building_kind = "siege"
        elif "spawn" in txt:
            p.building_kind = "spawner"
        elif "collector" in p.name.lower() or "elixir" in txt:
            p.building_kind = "eco"
        else:
            p.building_kind = "defensive"
    bk = p.building_kind
    p.unit_kind = UNIT_KIND.get(p.name)                  # Goblin Drill is a building AND a tunnel win condition (wc_anywhere): is_wincon must see it
    p.roles = {"building", f"building_{bk}"}
    p.role = f"building_{bk}"
    if p.name == "Goblin Cage":                          # data says targets 'none; pulls': the Brawler it releases fights on the ground
        p.hits_ground, p.hits_air, p.targets = True, False, "ground"
    if bk in ("eco",):
        p.hits_ground = p.hits_air = False
    if p.name in ("Elixir Collector", "Party Hut", "Goblin Drill"):
        p.hits_air = False
    pp = c.get("pull_placements")
    if isinstance(pp, dict):
        p.pull_tiles = {k: v for k, v in pp.items() if isinstance(v, dict) and "col" in v and "row" in v}


def _fill_from_stats(p: Profile, cs) -> None:
    """Numbers the knowledge entry lacks, from cards_all.json (2023 dataset: costs verified, hp / damage stale)."""
    try:
        rec = cs.card(p.name)
    except Exception:
        rec = None
    if not rec:
        return
    u = rec["units"][0] if rec.get("units") else None
    if p.cost_source == "assumed" and rec.get("elixir") is not None:
        p.cost, p.cost_source = float(rec["elixir"]), "cards_all"
    if p.source == "generic":
        p.source = "cards_all"
    if rec.get("type") and p.kind == "troop" and rec["type"] in ("spell", "building"):
        p.kind = rec["type"]
    if u:
        p.flying = bool(u.get("flying")) if not p.flying else True
        if p.hp is None:
            p.hp = _num((u.get("hp") or {}).get("11"))
        if p.dmg is None:
            p.dmg = _num((u.get("damage") or {}).get("11"))
        if p.range is None:
            p.range = _num(u.get("range_tiles"))
        if p.speed is None and u.get("speed"):
            p.speed = float(u["speed"]) / 60.0
        if u.get("count") and p.count == 1:
            p.count = int(u["count"])
        p.splash = p.splash or bool(u.get("splash_radius_tiles"))
        if p.hit_speed is None:
            p.hit_speed = _num(u.get("hit_speed_s"))
        if not p.buildings_only and u.get("buildings_only"):
            p.buildings_only = True
        if p.source == "cards_all":
            p.hits_air, p.hits_ground = bool(u.get("air")), bool(u.get("ground", True))
            p.targets = "both" if (p.hits_air and p.hits_ground) else ("air" if p.hits_air else "ground")
            if p.buildings_only:
                p.targets, p.hits_air = "buildings", False
    sp = rec.get("spell")
    if sp and p.radius is None:
        p.radius = _num(sp.get("radius_tiles"))


def profile(name: Optional[str], kb: Optional[dict] = None) -> Profile:
    """The profile of a card by name (cached per (name, kb cost)). Never raises: a name with no data at all gets a generic troop."""
    nm = name or "?"
    kcost = None
    kcard = None
    if kb:
        kcard = (kb.get("cards") or {}).get(nm)
        if kcard and isinstance(kcard.get("cost"), (int, float)):
            kcost = float(kcard["cost"])
    ck = (key_of(nm), kcost)
    if ck in _CACHE:
        return _CACHE[ck]
    p = _build_profile(nm, kcost, kcard)
    _CACHE[ck] = p
    return p


def _build_profile(nm: str, kcost: Optional[float], kcard: Optional[dict]) -> Profile:
    know = _knowledge().get(key_of(nm))
    p = Profile(name=nm, cost=DEFAULT_COST)
    if kcost is not None:
        p.cost, p.cost_source = kcost, "cards.json"
    if know:
        if know.get("_name") and key_of(know["_name"]) == key_of(nm):
            p.name = know["_name"]                       # the canonical spelling ('The Log' for 'Log') so the kill / counter tables match
        p.source = "knowledge"
        p.confidence = str(know.get("confidence") or "low")
        kc = _num(know.get("cost"))
        if kc is not None and p.cost_source == "assumed":
            p.cost, p.cost_source = kc, "knowledge"
        t = know.get("type")
        p.kind = t if t in ("troop", "champion", "spell", "building") else "troop"
        p.targets, p.hits_air, p.hits_ground, p.buildings_only = _parse_targets(str(know.get("targets") or ""), p.kind)
        p.speed = _num(know.get("speed_tiles_s"))
        p.range = _num(know.get("range_tiles"))
        p.hp = _num(know.get("hp_l11"))
        p.dmg = _num(know.get("dmg_l11"))
        p.hit_speed = _num(know.get("hit_speed_s"))
        p.count = int(_num(know.get("count"), 1) or 1)
        p.lifetime = _num(know.get("lifetime_s"))
        p.hard = list(know.get("hard_counters") or [])
        p.soft = list(know.get("soft_counters") or [])
        p.spells_vs = list(know.get("countered_by_spells") or [])
        p.synergies = list(know.get("synergies") or [])
        p.what_it_counters = list(know.get("what_it_counters") or [])
        p.weaknesses = list(know.get("weaknesses") or [])
        p.defend_entries = [e for e in (know.get("how_to_defend_it") or []) if isinstance(e, dict)]
        p.play_entries = [e for e in (know.get("how_to_play_it") or []) if isinstance(e, dict)]
        ab = know.get("ability")
        p.ability = ab if isinstance(ab, dict) else None
    cs = _stats()
    if cs is not None:
        _fill_from_stats(p, cs)
    if not know and kcard:                              # cards.json only: its own kind / hits / answered_by
        p.source = "cards.json" if p.source == "generic" else p.source
        k = kcard.get("kind")
        p.kind = {"spell": "spell", "building": "building"}.get(k, p.kind)
        h = str(kcard.get("hits") or "")
        if h:
            p.targets, p.hits_air, p.hits_ground, p.buildings_only = _parse_targets(h, p.kind)
        p.hard = list(kcard.get("answered_by") or [])
    fx = facts(p.name) or facts(nm)
    if fx:
        _apply_facts(p, fx)
        p.tags = list(fx.get("tags") or [])
    if nm in CHAMPIONS:
        p.kind = "champion"
    p.flying = p.flying or ("air" in _text_roles(know or {}) and p.kind != "spell" and ("air" == p.targets or "flying" in _text_roles(know or {})))
    if p.kind == "spell" or (p.source != "knowledge" and not know and p.kind == "spell"):
        _spell_profile(p, know or {})
    elif p.kind == "building":
        _building_profile(p, know or {})
    else:
        if p.flying and p.speed is None:
            p.speed = 1.0
        _derive_unit_roles(p, _text_roles(know or {}))
    if p.name in ANYWHERE_CARDS:
        p.anywhere = True
    ai = attack_info(p.name)
    p.attack_role = ai["attack_role"] if ai else None
    if p.name == "Mirror":
        p.cost_source = p.cost_source if p.cost_source != "assumed" else "knowledge"
    return p


def cost_of(name: Optional[str], kb: Optional[dict] = None) -> float:
    """Observed cost (cards.json) first, then the data, else DEFAULT_COST."""
    return profile(name, kb).cost


def card_role(name: Optional[str], kb: Optional[dict] = None) -> str:
    return profile(name, kb).role


def play_style(name: Optional[str], kb: Optional[dict] = None) -> Optional[str]:
    """The hand-set or role-derived play style of a card: unit_kind (troops, champions, Goblin Drill), spell_kind (spells) or building_kind; None for a
    card the engine only knows generically."""
    p = profile(name, kb)
    return p.unit_kind or (p.spell_kind if p.kind == "spell" else None) or (p.building_kind if p.kind == "building" else None)


# ---- tower damage (2026 values, spells_buildings.json) -----------------------------------------------------------------------------------
def tower_damage_info(name: str) -> Optional[tuple[float, str]]:
    """(damage to a crown tower, source text) for a damaging spell, or None. Values are level-11 figures after the 1 Jun 2026 nerf
    (Arrows 75, Fireball 159 since Sep 2026, Zap 48, Log 35, Poison 168, Rocket 342, Lightning 265, Freeze 37)."""
    p = profile(name)
    if p.kind != "spell" or not p.tower_dmg:
        return None
    return p.tower_dmg, f"spells_buildings.json {p.name} crown_tower_dmg_l11={p.tower_dmg:.0f} (2026 patch notes, level 11)"


def tower_spells(avail: Iterable[str]) -> list[str]:
    """Spells of the hand that damage a crown tower, cheapest first."""
    names = [n for n in avail if tower_damage_info(n) is not None]
    return sorted(names, key=lambda n: (profile(n).cost, -(profile(n).tower_dmg or 0)))


# ---- placement helpers -------------------------------------------------------------------------------------------------------------------
def tile_xy(col: float, row: float) -> tuple[float, float]:
    x, y = T.tile_to_ref(col, row)
    return round(x, 1), round(y, 1)


def other(lane: str) -> str:
    return "left" if lane == "right" else "right"


def lane_of_x(x: float) -> str:
    return "left" if x < T.CENTRE_X else "right"


def mirror_col(col: float, written_lane: Optional[str], lane: str) -> float:
    """The data writes a tile for the left lane (or the right one, or the centre): the same tile for `lane`."""
    c = float(col)
    if abs(c - CENTRE_COL) <= 0.75 or written_lane is None:
        return c
    return c if written_lane == lane else float(T.COLS - 1) - c


def _written_lane(text: str) -> Optional[str]:
    s = (text or "").lower().split("(")[0]          # 'either (mirror col 17-col for the right lane)' -> 'either'
    if s.startswith("centre") or s.startswith("center") or "behind towers" in s:
        return None
    li, ri = s.find("left"), s.find("right")
    if li < 0 and ri < 0:
        return "left"
    if li < 0:
        return "right"
    if ri < 0:
        return "left"
    return "left" if li < ri else "right"


def _in_footprint(col: float, row: float) -> bool:
    c, r = int(round(col)), int(round(row))
    return any(a <= c <= b and rmin <= r <= rmax for a, b, rmin, rmax in TOWER_FOOTPRINTS)


def _footprint_of(col: float, row: float):
    c, r = int(round(col)), int(round(row))
    for a, b, rmin, rmax in TOWER_FOOTPRINTS:
        if a <= c <= b and rmin <= r <= rmax:
            return a, b, rmin, rmax
    return None


def clear_tile(col: float, row: float, unit_zone: bool = True) -> tuple[float, float]:
    """Move a tile into our deploy zone and off our own tower footprints (a card cannot be placed on a tower): to the nearest free tile just beside or in
    front of / behind the tower it was on."""
    col = min(max(col, 0.0), T.COLS - 1.0)
    if unit_zone:
        row = min(max(row, float(T.FIRST_OWN_ROW)), float(T.ROWS - 3))
        fp = _footprint_of(col, row)
        if fp is not None:
            a, b, rmin, rmax = fp
            cands = [(a - 1.0, row), (b + 1.0, row), (col, rmin - 1.0), (col, rmax + 1.0)]
            cands = [(min(max(c, 0.0), T.COLS - 1.0), min(max(r, float(T.FIRST_OWN_ROW)), float(T.ROWS - 3))) for c, r in cands]
            cands = [c for c in cands if _footprint_of(*c) is None]
            if cands:
                col, row = min(cands, key=lambda c: math.hypot(c[0] - col, c[1] - row))
    return col, row


def entry_tile(entry: dict, lane: str) -> Optional[tuple[float, float, str]]:
    """(col, row, text) of a how_to_* entry's placement for `lane`, mirrored; None when it has no numeric tile."""
    pl = entry.get("placement")
    if not isinstance(pl, dict):
        return None
    col, row = _num(pl.get("col")), _num(pl.get("row"))
    if col is None or row is None or row < T.FIRST_OWN_ROW:
        return None
    wl = _written_lane(str(pl.get("lane") or ""))
    return mirror_col(col, wl, lane), row, str(pl.get("lane") or "")


# ---- group of enemy units ------------------------------------------------------------------------------------------------------------------
@dataclass
class Group:
    units: list
    n: int
    types: Counter
    dominant: Optional[str]
    profs: dict
    air_n: int
    ground_n: int
    tank: Optional[dict]
    tank_prof: Optional[Profile]
    swarm: bool
    ranged_n: int
    pullable: bool
    value: float
    max_hp: float
    clump_n: int = 0

    @property
    def has_air(self) -> bool:
        return self.air_n > 0

    @property
    def air_only(self) -> bool:
        return self.air_n > 0 and self.ground_n == 0

    @property
    def main(self) -> Optional[Profile]:
        """The unit that matters: the tank if there is one, else the dominant typed unit."""
        if self.tank_prof is not None:
            return self.tank_prof
        return self.profs.get(self.dominant) if self.dominant else None


def analyse_group(units: list, value: Optional[float] = None, tank: Optional[dict] = None, clump_n: int = 0, kb: Optional[dict] = None) -> Group:
    types = Counter(u.get("type") for u in units if u.get("type"))
    profs = {t: profile(t, kb) for t in types}
    air_n = sum(1 for u in units if u.get("type") and profs[u["type"]].flying)
    typed_n = sum(types.values())
    ground_n = (len(units) - air_n)
    ranged_n = sum(1 for u in units if u.get("type") and (profs[u["type"]].range or 0) >= RANGED_MIN_RANGE and profs[u["type"]].kind != "building")
    pullable = any(profs[t].buildings_only for t in types)
    tank_prof = profs.get(tank["type"]) if tank is not None and tank.get("type") else None
    if tank_prof is None:
        heavy = [(profs[t].hp or 0, t) for t in types if "tank" in profs[t].roles and profs[t].kind != "building"]
        if heavy:
            t = max(heavy)[1]
            tank_prof = profs[t]
            tank = next(u for u in units if u.get("type") == t)
    dominant = types.most_common(1)[0][0] if types else None
    if tank_prof is not None and tank is not None:
        dominant = tank.get("type")
    n = len(units)
    swarm = (n >= 3 and (typed_n == 0 or all((profs[t].count >= 3 or (profs[t].hp or 9999) < SWARM_MAX_HP or "swarm" in profs[t].roles) for t in types)
                         or clump_n >= 4)) or (typed_n >= 1 and all(profs[t].count >= 3 for t in types) and tank_prof is None)
    if value is None:
        value = sum((profs[u["type"]].cost / max(1, profs[u["type"]].count)) if u.get("type") else 1.0 for u in units)
    max_hp = max([(profs[t].hp or 0) for t in types] or [0.0])
    return Group(units=list(units), n=n, types=types, dominant=dominant, profs=profs, air_n=air_n, ground_n=ground_n, tank=tank, tank_prof=tank_prof,
                 swarm=swarm, ranged_n=ranged_n, pullable=pullable, value=float(value), max_hp=float(max_hp), clump_n=clump_n)


# ---- defence ------------------------------------------------------------------------------------------------------------------------------
@dataclass
class Candidate:
    card: str
    score: float
    why: list
    col: float
    row: float
    tile_src: str
    prof: Profile
    kind: str = "unit"              # unit | building | pull

    def reason(self) -> str:
        return "; ".join(self.why)


def _name_in(text: str, name: str) -> bool:
    if not text:
        return False
    pat = r"(?<![A-Za-z])" + re.escape(name) + r"(?![A-Za-z])"
    if name == "Prince":
        pat = r"(?<!Dark )(?<!Little )(?<!Raging )" + pat
    return re.search(pat, text, re.I) is not None


def _in_list(lst: Iterable[str], name: str) -> bool:
    return any(_name_in(str(x), name) for x in lst)


def _trade_value(s) -> float:
    """'+3', '-1', 'even', '+1 to +2' -> a number in [-2, 2]."""
    if not isinstance(s, str):
        return 0.0
    m = re.search(r"([+-]?\d+(?:\.\d+)?)", s.replace("−", "-"))
    if not m:
        return 0.0
    return max(-2.0, min(2.0, float(m.group(1))))


def _ttk_bonus(card: Profile, enemy: Optional[Profile]) -> float:
    """Seconds one card needs to kill one enemy unit (cardstats simulation, equal level 11): fast kills are worth a little."""
    cs = _stats()
    if cs is None or enemy is None or card.kind != "troop" or enemy.kind != "troop":
        return 0.0
    try:
        t = cs.time_to_kill(card.name, enemy.name, 11, 11)
    except Exception:
        t = None
    if t is None:
        return 0.0
    return 1.5 if t <= 4 else (0.7 if t <= 8 else (0.0 if t <= 14 else -1.5))


def _defence_tile(card: Profile, g: Group, lane: str) -> tuple[float, float, str, str]:
    """(col, row, source text, kind) where `card` should stand against group `g` in `lane` (our deploy zone, off our towers)."""
    enemy = g.main
    # 1) the enemy card's own how_to_defend_it entry for this card (placement of the counter)
    if enemy is not None:
        for e in enemy.defend_entries:
            if _name_in(str(e.get("counter_card") or ""), card.name):
                tl = entry_tile(e, lane)
                if tl:
                    return tl[0], tl[1], f"{enemy.name} how_to_defend_it tile ({tl[0]:g},{tl[1]:g})", "entry"
    # 2) building pulls by the class of the attacker (pull_placements of the building entry)
    if card.kind == "building":
        in_line = bool(g.dominant in PULL_CLASS_IN_LINE or (enemy is not None and (enemy.name in PULL_CLASS_IN_LINE
                                                                                    or (enemy.buildings_only and (enemy.speed or 0) >= 1.5))))
        key = "in line (Hog/Ram)" if in_line else ("4-3 (building-targeters Giant/Golem)" if g.pullable or (enemy and "tank" in enemy.roles) else "centre")
        pt = card.pull_tiles.get(key)
        if pt is None and card.building_kind == "defensive":
            pt = {"col": 3 if in_line else (7 if key.startswith("4-3") else CENTRE_COL), "row": 20.0 if key != "centre" else 21.0}
        if pt is not None:
            wl = None if abs(float(pt["col"]) - CENTRE_COL) <= 0.75 else "left"
            col = mirror_col(float(pt["col"]), wl, lane)
            return col, float(pt["row"]), f"{card.name} pull_placements '{key}'", "pull"
        col = 7.0 if lane == "left" else 10.0
        return col, 21.0, "defensive building default 4-3 tile", "pull"
    # 3) the card's own how_to_play_it entry about defence
    for e in card.play_entries:
        if re.search(r"defen|vs |against|counter ", str(e.get("situation") or ""), re.I):
            tl = entry_tile(e, lane)
            if tl:
                return tl[0], tl[1], f"{card.name} how_to_play_it tile ({tl[0]:g},{tl[1]:g})", "entry"
    # 4) role defaults (the old advisor's logic: ranged behind the tower, melee toward the middle, surround next to the tower)
    lc = float(LANE_COL[lane])
    if card.kind != "building" and ("splash_melee" == card.unit_kind or "Valkyrie" == card.name):
        return lc, 23.0, "surround melee next to the tower", "role"
    if "ranged_dps" in card.roles or "air" in card.roles or "splash" in card.roles and (card.range or 0) >= RANGED_MIN_RANGE:
        return lc, 27.0, "ranged behind the tower", "role"
    if "swarm" in card.roles or card.cost <= 2:
        return CENTRE_COL, 20.5, "cheap card in the middle (kite)", "role"
    if "tank" in card.roles or "mini_tank" in card.roles:
        return lc, 22.0, "tank in front of the tower", "role"
    return (lc + CENTRE_COL) / 2.0, 20.5, "melee toward the middle (both towers shoot)", "role"


# Building-targeting win conditions the opponent has shown this match (set by advise.advise every tick). 2026-12-04, run 20261204-154032: the
# Cannon went down against Goblins at 51 s and 94 s and was out of hand when their Giant walked to the tower (88 % -> 16 %).
OPP_BUILDING_TARGETERS: set = set()
SAVE_BUILDING_PENALTY = 4.0


def score_defender(card: Profile, g: Group, deck: Optional["DeckModel"] = None) -> tuple[float, list]:
    """Score of `card` as the answer to group `g` (higher is better; -inf = cannot answer). Returns (score, reasons)."""
    why: list = []
    if card.kind == "spell" or not card.can_defend:
        return -math.inf, ["not a defender"]
    main = g.main
    # reach: can it hit what matters? a building-puller (building) always "reaches" a building-targeter
    if card.kind == "building":
        if g.air_only and not card.hits_air:
            return -math.inf, ["cannot hit air"]
        if not g.pullable and not g.has_air and card.building_kind == "spawner" and g.value < 4:
            return -math.inf, ["spawner against a cheap group is the tower's job"]
    else:
        if g.air_only and not card.hits_air:
            return -math.inf, ["cannot hit air"]
        if main is not None and not card.can_hit(main) and not (g.ground_n and card.hits_ground and not main.flying):
            return -math.inf, [f"cannot hit {main.name}"]
        if main is not None and main.flying and not card.hits_air:
            return -math.inf, ["cannot hit air"]
    ix_s, ix_why = 0.0, []
    if CL_IX_VETO or CL_IX_TIEBREAK:
        ix_s, ix_why, ix_veto = counter_score(card.name, g.units, None, g)
        if ix_veto and CL_IX_VETO:
            return -math.inf, ix_why
        if ix_veto:
            ix_s, ix_why = 0.0, []
    score = 0.0
    names = [t for t in g.types] or []
    # listed counters (data)
    best_hard = any(_in_list(g.profs[t].hard, card.name) for t in names)
    best_soft = any(_in_list(g.profs[t].soft, card.name) for t in names)
    if best_hard:
        score += 4.0
        why.append(f"{card.name} is a listed hard counter of {', '.join(t for t in names if _in_list(g.profs[t].hard, card.name))}")
    elif best_soft:
        score += 2.0
        why.append(f"{card.name} is a listed soft counter")
    listed = None
    for t in names:
        for i, e in enumerate(g.profs[t].defend_entries):
            if _name_in(str(e.get("counter_card") or ""), card.name):
                listed = (i, e)
                break
        if listed:
            break
    if listed:
        score += max(0.0, 3.0 - 0.4 * listed[0]) + 0.5 * _trade_value(listed[1].get("trade_elixir"))
        why.append(f"listed in how_to_defend_it ({listed[1].get('why') or 'counter'}, trade {listed[1].get('trade_elixir')})")
    if any(_in_list(card.what_it_counters, t) for t in names):
        score += 2.5
        why.append("its what_it_counters names the enemy")
    # the enemy counters us
    for t in names:
        if _in_list(card.hard, t):
            score -= 3.0
            why.append(f"{t} hard-counters {card.name}")
            break
        if _in_list(card.soft, t):
            score -= 1.2
            why.append(f"{t} soft-counters {card.name}")
            break
    # group shape
    if g.swarm:
        if card.splash or "splash" in card.roles:
            score += 3.0
            why.append("splash against a swarm")
        elif "swarm" in card.roles:
            score += 0.5
        if "tank_killer" in card.roles and not card.splash:
            score -= 2.0
    if card.kind == "building" and g.pullable and card.building_kind in ("defensive", "spawner"):
        # round 19: a building is THE answer to a building-targeting win condition (Giant, Hog, Golem, Balloon ...): it pulls it into both
        # towers, whatever its hit points (the Hog Rider is not a 'tank' by hit points, so the old tank-only bonus missed it)
        air_wc = any(g.profs[t].buildings_only and g.profs[t].flying for t in g.types)
        if not air_wc or (card.hits_air and (card.dmg or 0) > 0):
            score += 3.5
            why.append("a building pulls the building-targeting win condition into both towers")
    elif g.tank_prof is not None:
        if card.kind == "building" and "tank" in g.tank_prof.roles and card.building_kind == "defensive":
            score += 2.5
            why.append("a defensive building pulls and kills a tank")
    if g.tank_prof is not None:
        if "tank_killer" in card.roles:
            score += 2.0
            why.append("tank killer")
        if (card.dmg or 0) / max(card.hit_speed or 1.2, 0.3) >= 150 and "swarm" not in card.roles:
            score += 0.8
    if (card.kind == "building" and card.building_kind == "defensive" and OPP_BUILDING_TARGETERS and not g.pullable
            and g.tank_prof is None):
        score -= SAVE_BUILDING_PENALTY
        why.append(f"kept in hand for their {', '.join(sorted(OPP_BUILDING_TARGETERS))} (another card answers this group)")
    if g.has_air and card.hits_air:
        score += 1.0 if (card.range or 0) >= RANGED_MIN_RANGE else 0.5
    if g.ranged_n and not g.swarm and (card.speed or 0) >= 1.5 and "melee_dps" in card.roles:
        score += 1.2
        why.append("fast melee reaches ranged units")
    if main is not None and card.kind != "building":
        tb = _ttk_bonus(card, main)
        if tb:
            score += tb
    # cost: cheaper is better, and never much more than the group is worth (R13)
    score -= 0.35 * card.cost
    if card.cost > g.value + 1.5:
        score -= (card.cost - g.value - 1.5) * 0.7
        why.append(f"costs {card.cost:g} against a group worth {g.value:.1f}")
    if "win_condition" in card.roles and card.buildings_only:
        return -math.inf, ["buildings-only win condition cannot defend"]
    if g.tank_prof is None and card.cost > g.value + OVERPAY_MAX:
        return -math.inf, [f"costs {card.cost:g} against a group worth {g.value:.1f}: the tower answers"]
    if "win_condition" in card.roles and card.is_wincon and g.value < 6:
        score -= 1.5                       # keep the win condition for offence against small groups
    if "champion" in card.roles:
        score -= 0.4
    if card.cost >= 6 and g.value < 4:
        score -= 3.0
    if "tank" in card.roles or "mini_tank" in card.roles:
        score += 0.4                       # survives and starts a counter-push
    elif card.attack_role == "counter_push_only":
        score += 0.3                       # its job is exactly this: defend, survive, then push (attack_roles.json)
    if deck is not None and card.hits_air and not g.has_air and deck.air_answers() <= 1 and card.kind != "building":
        score -= 0.8                       # our only anti-air stays in hand
    if card.conf_rank() <= 1 and card.source == "knowledge" and not best_hard:
        score -= 0.3                       # a 'low' data card is a hint, not a fact
    if CL_IX_TIEBREAK and ix_s:
        score += CL_IX_WEIGHT * ix_s
        why.extend(ix_why)
    if not why:
        why.append(f"{card.role} that can hit the group")
    return score, why


def rank_defenders(avail: dict, g: Group, lane: str, deck: Optional["DeckModel"] = None, kb: Optional[dict] = None) -> list:
    """All affordable cards of `avail` ({name: slot}) that can answer group `g`, best first, each with a placement tile. Spells are not here (defence_spell)."""
    out: list = []
    for name in avail:
        p = profile(name, kb)
        s, why = score_defender(p, g, deck)
        if s == -math.inf:
            continue
        col, row, src, kind = _defence_tile(p, g, lane)
        col, row = clear_tile(col, row)
        out.append(Candidate(card=name, score=s, why=why, col=col, row=row, tile_src=src, prof=p, kind="pull" if kind == "pull" else "unit"))
    out.sort(key=lambda c: (-c.score, c.prof.cost, c.card))
    return out


# ---- spells (generic aimed spell) ----------------------------------------------------------------------------------------------------------
def _tp(x: float, y: float) -> tuple[float, float]:
    return x / T.TILE_W, y / T.ROW_PITCH


def _from_tp(p: tuple[float, float]) -> tuple[float, float]:
    return p[0] * T.TILE_W, p[1] * T.ROW_PITCH


def _circle3(a, b, c):
    d = 2 * (a[0] * (b[1] - c[1]) + b[0] * (c[1] - a[1]) + c[0] * (a[1] - b[1]))
    if abs(d) < 1e-9:
        return None
    a2, b2, c2 = a[0] ** 2 + a[1] ** 2, b[0] ** 2 + b[1] ** 2, c[0] ** 2 + c[1] ** 2
    ux = (a2 * (b[1] - c[1]) + b2 * (c[1] - a[1]) + c2 * (a[1] - b[1])) / d
    uy = (a2 * (c[0] - b[0]) + b2 * (a[0] - c[0]) + c2 * (b[0] - a[0])) / d
    return (ux, uy), math.hypot(ux - a[0], uy - a[1])


def _min_circle(pts):
    if len(pts) == 1:
        return pts[0], 0.0
    best = None
    for i in range(len(pts)):
        for j in range(i + 1, len(pts)):
            cands = [(((pts[i][0] + pts[j][0]) / 2, (pts[i][1] + pts[j][1]) / 2), math.dist(pts[i], pts[j]) / 2)]
            for k in range(j + 1, len(pts)):
                t = _circle3(pts[i], pts[j], pts[k])
                if t is not None:
                    cands.append(t)
            for c, r in cands:
                if (best is None or r < best[1]) and all(math.dist(c, p) <= r + 1e-6 for p in pts):
                    best = (c, r)
    return best


def best_cover(pts: list, weights: list, radius: float) -> tuple[list, tuple]:
    """Spell centre (tile space) whose circle holds the most weight (same method as advise.best_cover)."""
    n = len(pts)
    cands = list(pts)
    for i in range(n):
        for j in range(i + 1, n):
            if math.dist(pts[i], pts[j]) <= 2 * radius:
                cands.append(((pts[i][0] + pts[j][0]) / 2, (pts[i][1] + pts[j][1]) / 2))
                for k in range(j + 1, n):
                    t = _circle3(pts[i], pts[j], pts[k])
                    if t is not None and t[1] <= radius:
                        cands.append(t[0])
    best_idx: list = []
    best_w, best_r = -1.0, 0.0
    seen: set = set()
    for c in cands:
        idx = tuple(i for i in range(n) if math.dist(c, pts[i]) <= radius + 1e-6)
        if idx in seen:
            continue
        seen.add(idx)
        w = sum(weights[i] for i in idx)
        if w < best_w - 1e-9:
            continue
        r = _min_circle([pts[i] for i in idx])[1] if idx else 0.0
        if w > best_w + 1e-9 or r < best_r:
            best_idx, best_w, best_r = list(idx), w, r
    if not best_idx:
        return [], (0.0, 0.0)
    return best_idx, _min_circle([pts[i] for i in best_idx])[0]


# 2026-12-04 (run 20261204-162636): Arrows went on "3 Barbarians" (value 4.5) and "2 Valkyrie" (value 7.0): partial damage counted in full here,
# while advise.unit_stake has discounted it since round 20. Same numbers as advise.R20_*.
CHIP_SPELLS = {"Arrows", "Zap", "Giant Snowball", "The Log", "Barbarian Barrel", "Royal Delivery"}
CHIP_KILL_FRAC = 0.9
CHIP_SHARE = 0.35


def unit_stake(u: dict, spell: Profile, kb: Optional[dict] = None) -> tuple[float, float]:
    """(elixir value of this unit's share of its card, fraction of it the spell destroys). Untyped: a 1-elixir swarm unit that dies (advise.unit_stake)."""
    t = u.get("type")
    if not t:
        return 1.0, 1.0
    ep = profile(t, kb)
    share = ep.cost / max(1, ep.count)
    if spell.kind != "spell" or not spell.dmg:
        return share, 0.5
    if ep.name in spell.kills:
        frac = 1.0
    elif ep.hp:
        eff = spell.dmg
        if spell.spell_kind in ("dot", "dot_ground") and (ep.speed or 0) >= FAST_UNIT_SPEED:
            eff *= 0.6
        frac = min(1.0, eff / max(1.0, ep.hp * float(u.get("hp", 1.0) or 1.0)))
        if spell.name in CHIP_SPELLS and frac < CHIP_KILL_FRAC:
            frac *= CHIP_SHARE          # a unit a small spell leaves alive walks on: chip damage, not value (advise.unit_stake round 20)
    else:
        frac = 0.5
    return share, frac


SPELL_EXTRA_S = {"Arrows": 0.75}       # measured 2026-12-04 (see advise.SPELL_EXTRA_S): Arrows hit about 0.75 s later than the flight speed says


def spell_travel_s(name: str, x: Optional[float] = None, y: Optional[float] = None) -> float:
    """Seconds from the drop to the hit at (x, y) reference px: projectile spells by their flight from our king tower (PROJECTILE_TPS), the others
    TRAVEL_S (deploy delay; no position: the old constants)."""
    if name in PROJECTILE_TPS and x is not None and y is not None:
        kx, ky = T.tile_to_ref(*KING_TILE)
        return math.dist(_tp(kx, ky), _tp(x, y)) / PROJECTILE_TPS[name] + SPELL_EXTRA_S.get(name, 0.0)
    return float(TRAVEL_S.get(name, DEFAULT_TRAVEL_S))


def _spell_targets(sp: "Profile", units: list, kb: Optional[dict]) -> list:
    us = [u for u in units if profile(u.get("type"), kb).kind != "building" or not u.get("type")]
    return [u for u in us if (sp.hits_air or not (u.get("type") and profile(u["type"], kb).flying))
            and (sp.hits_ground or (u.get("type") and profile(u["type"], kb).flying))]


def _plan_line(sp: "Profile", us: list, stakes: list, lead_s: float, predict: Optional[Callable], margin: float) -> Optional[dict]:
    """A rolling spell (The Log, Barbarian Barrel): a band of half-width hw (minus the margin) rolling `length` tiles up the screen from its drop
    point. Every unit x is tried as the band centre; inside the band the window of `length` rows holding the most weight wins; the drop point is
    LINE_BEHIND_T below the deepest unit of that window, so every unit of it is in front of the roll. Units are predicted to the moment the roll
    reaches them (lead + roll distance / ROLL_TPS)."""
    hw, length = LINE_SPELLS[sp.name]
    hw = max(0.3, hw - margin)
    lead = lead_s + TRAVEL_S.get(sp.name, DEFAULT_TRAVEL_S)
    pts = []
    for u in us:
        x, y = predict(u, lead) if predict is not None else (u["x"], u["y"])
        pts.append(_tp(x, y))
    weights = [s * f + 0.05 for s, f in stakes]
    best = None
    for cx in sorted({p[0] for p in pts} | {(a[0] + b[0]) / 2 for a in pts for b in pts if abs(a[0] - b[0]) <= 2 * hw}):
        band = sorted((i for i in range(len(pts)) if abs(pts[i][0] - cx) <= hw + 1e-9), key=lambda i: -pts[i][1])
        for k, i in enumerate(band):
            top = pts[i][1] - (length - LINE_BEHIND_T - margin)
            win = [j for j in band[k:] if pts[j][1] >= top]
            w = sum(weights[j] for j in win)
            if best is None or w > best[0] + 1e-9:
                best = (w, cx, pts[i][1] + LINE_BEHIND_T, win)
    if best is None:
        return None
    _, cx, sy, idx = best
    ax, ay = _from_tp((cx, sy))
    cov = [us[i] for i in idx]
    return {"card": sp.name, "x": ax, "y": ay, "n": len(idx), "killed": sum(1 for i in idx if stakes[i][1] >= 0.5),
            "value": sum(stakes[i][0] * stakes[i][1] for i in idx), "cost": sp.cost, "radius": LINE_SPELLS[sp.name][0], "lead_s": lead,
            "now_x": sum(u["x"] for u in cov) / len(cov), "now_y": sum(u["y"] for u in cov) / len(cov), "kind": sp.spell_kind, "line": True}


def plan_spell(name: str, units: list, lead_s: float = 0.0, predict: Optional[Callable] = None, kb: Optional[dict] = None,
               max_units: int = 16) -> Optional[dict]:
    """Aim spell `name` at the best-covered group of `units` (reference px; `predict(u, s)` gives a unit's position s seconds ahead: advise passes
    its ground-position predictor). Circle spells: the flight time depends on the aim point (spell_travel_s), so the aim is solved twice from the
    units' current centroid. Rolling spells (LINE_SPELLS): a band, see _plan_line. Fields: x, y, now_x, now_y, n, killed, value, cost, radius, lead_s."""
    sp = profile(name, kb)
    if sp.kind != "spell" or not sp.radius:
        return None
    us = _spell_targets(sp, units, kb)
    if not us:
        return None
    stakes = [unit_stake(u, sp, kb) for u in us]
    order = sorted(range(len(us)), key=lambda i: -stakes[i][0] * stakes[i][1])[:max_units]
    us, stakes = [us[i] for i in order], [stakes[i] for i in order]
    margin = 0.4
    if sp.name in LINE_SPELLS:
        return _plan_line(sp, us, stakes, lead_s, predict, margin)

    def at(u, s):
        return predict(u, s) if predict is not None else (u["x"], u["y"])
    now = [at(u, 0.0) for u in us]
    ax, ay = sum(p[0] for p in now) / len(now), sum(p[1] for p in now) / len(now)
    idx: list = []
    lead = lead_s
    for _ in range(2):
        lead = lead_s + spell_travel_s(sp.name, ax, ay)
        pts = [_tp(*at(u, lead)) for u in us]
        idx, centre = best_cover(pts, [s * f + 0.05 for s, f in stakes], max(0.3, sp.radius - margin))
        if not idx:
            return None
        ax, ay = _from_tp(centre)
    if sp.spell_kind == "big3" and len(idx) > 3:           # Lightning hits only the three highest-hit-point targets inside the circle
        hp_of = lambda i: (profile(us[i].get("type"), kb).hp or 0) * float(us[i].get("hp", 1.0) or 1.0)   # noqa: E731
        idx = sorted(idx, key=lambda i: -hp_of(i))[:3]
    ax, ay = _from_tp(centre)
    cov = [us[i] for i in idx]
    return {"card": sp.name, "x": ax, "y": ay, "n": len(idx), "killed": sum(1 for i in idx if stakes[i][1] >= 0.5),
            "value": sum(stakes[i][0] * stakes[i][1] for i in idx), "cost": sp.cost, "radius": sp.radius, "lead_s": lead,
            "now_x": sum(u["x"] for u in cov) / len(cov), "now_y": sum(u["y"] for u in cov) / len(cov),
            "kind": sp.spell_kind}


def _at_tower(units: list, my_tower_y: float, tiles: float = 8.0) -> bool:
    return any(u["y"] >= my_tower_y - tiles * T.ROW_PITCH for u in units)


def defence_spell(avail: dict, units: list, lead_s: float, predict: Optional[Callable], kb: Optional[dict], my_tower_y: float,
                  g: Optional[Group] = None, skip: Iterable[str] = (), hand: Iterable[str] = (), elixir: Optional[float] = None) -> Optional[dict]:
    """The best generic spell of `avail` against `units` that wins its elixir trade, or None. Arrows / Fireball are the old advisor's job (skip)."""
    best = None
    hand = list(hand) or list(avail)
    for name in avail:
        if name in skip:
            continue
        sp = profile(name, kb)
        if sp.kind != "spell":
            continue
        sk = sp.spell_kind
        reason = None
        pl = None
        if sk in SPELL_RULES:
            pl = plan_spell(name, units, lead_s, predict, kb)
            if pl is None:
                continue
            min_killed, margin = SPELL_RULES[sk]
            net = pl["value"] - sp.cost
            ok = pl["killed"] >= min_killed and net >= margin
            if sk == "big3":
                ok = pl["value"] >= sp.cost + margin and pl["n"] >= 2
            if not ok and sk == "small" and g is not None and g.main is not None and g.main.name in RESET_TARGETS \
                    and _at_tower(units, my_tower_y, RESET_TILES) and g.value >= 3.0 and g.n <= 2:
                ok, reason = True, f"stun resets {g.main.name} at the tower (data: {name} resets Inferno / Sparky / Hog charges)"
            if not ok and sk == "big" and g is not None and g.tank_prof is None and g.value >= sp.cost + 2.0 and pl["n"] >= 2 and _at_tower(units, my_tower_y):
                ok = True
            if ok and reason is None and CL_IX_SPELL:
                sk_ = spell_kills(name, units, kb)
                if sk_["decided"] and not sk_["killed"]:
                    continue                   # the computed table: this cast kills none of the units (hp_conf-aware)
            if not ok:
                continue
            reason = reason or (f"{pl['killed']} of {pl['n']} units destroyed, elixir value {pl['value']:.1f} for {sp.cost:g} "
                                f"(radius {sp.radius:g} tiles, {sp.name} kills table: level 11)")
        elif sk == "freeze":
            if g is None or g.value < 8.0 or not _at_tower(units, my_tower_y):
                continue
            pl = plan_spell(name, units, lead_s, predict, kb) or {"x": sum(u["x"] for u in units) / len(units), "y": sum(u["y"] for u in units) / len(units),
                                                                   "n": len(units), "killed": 0, "value": g.value, "cost": sp.cost, "lead_s": lead_s}
            reason = f"a {g.value:.0f}-elixir group is at the tower: Freeze for {sp.cost:g} lets tower and troops kill it ({sp.radius:g}-tile radius)"
        elif sk == "tornado":
            followups = [h for h in hand if h != name and profile(h, kb).kind == "spell" and profile(h, kb).spell_kind in ("dot", "area", "small", "small_area", "big")
                         and (elixir is None or elixir - sp.cost >= profile(h, kb).cost)]
            if g is None or g.n < 2 or not followups or g.ranged_n < 1 or g.value < TORNADO_MIN_VALUE:
                continue
            pl = plan_spell(name, units, lead_s, predict, kb)
            if pl is None or pl["n"] < 2:
                continue
            reason = f"Tornado clumps {pl['n']} units (ranged among them) for {followups[0]} (data: clump creator, synergy with Poison / Fireball)"
        else:
            continue
        if pl is None:
            continue
        net = pl["value"] - sp.cost - (100.0 if sk == "tornado" else 0.0)      # Tornado is only a set-up for a second spell: a direct spell wins
        if best is None or net > best[0]:
            best = (net, dict(pl, card=sp.name, why=reason, kind=sk))
    return best[1] if best else None


# ---- deck model ---------------------------------------------------------------------------------------------------------------------------
class DeckModel:
    """The deck is `names` when the state gives it, else every distinct card seen in the hand so far (up to 8)."""

    def __init__(self, names: Optional[Iterable[str]] = None, kb: Optional[dict] = None) -> None:
        self.given = [n for n in dict.fromkeys(names or []) if n]
        self.seen: list = []
        self.kb = kb

    def update(self, hand: Iterable[Optional[str]]) -> "DeckModel":
        for n in hand:
            if n and n not in self.seen:
                self.seen.append(n)
        return self

    @property
    def names(self) -> list:
        return list(self.given) if len(self.given) >= 2 else list(self.seen[:8])

    @property
    def complete(self) -> bool:
        return len(self.names) >= 8

    def profiles(self) -> list:
        return [profile(n, self.kb) for n in self.names]

    def wincons(self) -> list:
        return [p.name for p in self.profiles() if p.is_wincon and p.kind != "spell"]

    def air_answers(self) -> int:
        return sum(1 for p in self.profiles() if p.hits_air and p.kind in ("troop", "champion", "building") and p.can_defend)

    def spells(self) -> list:
        return [p.name for p in self.profiles() if p.kind == "spell"]

    def has_small_spell(self) -> bool:
        return any(p.role == "spell_small" for p in self.profiles())

    def avg_cost(self) -> float:
        ps = self.profiles()
        return sum(p.cost for p in ps) / len(ps) if ps else 0.0

    def describe(self) -> str:
        return (f"{len(self.names)} cards ({'given' if len(self.given) >= 2 else 'seen in hand'}), win conditions {self.wincons() or 'none seen'}, "
                f"anti-air cards {self.air_answers()}, spells {self.spells()}")


# ---- offence ------------------------------------------------------------------------------------------------------------------------------
def support_order(avail: dict, tank: Optional[str], kb: Optional[dict] = None, exclude: Iterable[str] = (), min_score: float = SUPPORT_MIN_SCORE,
                  offence: bool = True) -> list:
    """Cards of `avail` worth placing behind a tank / survivor, best first: synergy with the tank, then ranged / splash / support / mini-tank roles.
    offence=False (support behind one of our DEFENDERS): the attack roles of attack_roles.json are not applied, a defence-only card is welcome there."""
    tp = profile(tank, kb) if tank else None
    scored = []
    for name in avail:
        if name in exclude or name == tank:
            continue
        p = profile(name, kb)
        if p.kind not in ("troop", "champion") or p.buildings_only or p.anywhere:
            continue
        if p.unit_kind == "wc_heavy" or (p.is_wincon and p.fast):
            continue
        s = 0.0
        if tp is not None and (_in_list(tp.synergies, name) or _in_list(p.synergies, tp.name)):
            s += 3.0
        if "ranged_dps" in p.roles:
            s += 2.0
        if "splash" in p.roles:
            s += 1.0
        if "support" in p.roles:
            s += 1.0
        if "mini_tank" in p.roles or "tank_killer" in p.roles:
            s += 1.0
        if p.hits_air:
            s += 0.5
        if "champion" in p.roles:
            s += 0.5
        if not offence:
            pass                           # defence: the attack role says nothing about a card behind our own defender
        elif p.attack_role == "support_behind_tank":
            s += 1.0                       # attack_roles.json: it is meant to follow a tank / win condition
        elif p.attack_role == "defence_only":
            s -= 2.5                       # stays home (a Princess / Executioner behind a tank is a bait, not support)
        elif p.attack_role == "counter_push_only":
            s -= 1.5                       # starts its own push from defence
        s -= 0.15 * p.cost
        if tp is not None and _in_list(tp.weaknesses, p.name):
            s -= 1.0
        if s >= min_score:
            scored.append((-s, p.cost, name))
    return [n for _, _, n in sorted(scored)]


def pressure_cards(avail: dict, kb: Optional[dict] = None) -> list:
    """Cheap fast cards for bridge spam / punishing a spend: 'pressure' tagged or cost <= 3 troops that are not win-condition-only, cheapest first."""
    out = []
    for name in avail:
        p = profile(name, kb)
        if p.kind not in ("troop", "champion") or p.buildings_only or p.anywhere or p.cost > 4 or "win_condition" in p.roles and p.is_wincon and p.fast is False and p.cost > 4:
            continue
        if p.attack_role in ("defence_only", "counter_push_only"):
            continue                       # a Princess / Bomber / Fisherman at the bridge only feeds the tower
        if "pressure" in p.roles or p.cost <= 3:
            out.append((p.cost, name))
    return [n for _, n in sorted(out)]


def lane_for(preferred: str, blocked: set) -> Optional[str]:
    if preferred not in blocked:
        return preferred
    o = other(preferred)
    return o if o not in blocked else None


def _push_tile(p: Profile, lane: str) -> tuple[float, float, str]:
    """Where a win condition goes: heavy tanks in the back (behind the tower), fast ones at the bridge, tunnel cards on the enemy tower."""
    lc = float(LANE_COL[lane])
    for e in p.play_entries:
        tl = entry_tile(e, lane)
        if tl and re.search(r"bridge|cycle|back|behind|punish|lead", str(e.get("situation") or ""), re.I):
            c, r = clear_tile(tl[0], tl[1])
            return c, r, f"{p.name} how_to_play_it tile ({tl[0]:g},{tl[1]:g})"
    if p.anywhere:
        return lc, 8.0, "in front of the enemy princess tower (tunnel / barrel / drill card, data tile row 8)"
    if p.unit_kind == "wc_heavy":
        return lc, 27.0, "heavy tank in the back (behind the princess tower)"
    return lc, float(T.FIRST_OWN_ROW), "fast win condition at the bridge"


def champion_ability(p: Profile) -> Optional[dict]:
    if p.name not in CHAMPIONS and p.kind != "champion":
        return None
    ab = p.ability or {}
    return {"name": ab.get("name"), "cost": ab.get("cost"), "effect": ab.get("effect"),
            "single_use": "Boss Bandit" != p.name, "needs_executor_action": True,
            "hint": "tap the champion's ability button after it is on the field (not supported by play.py yet)"}


def offence_play(ctx: dict) -> Optional[dict]:
    """A play for a hand of arbitrary cards when nothing threatens. `ctx` keys (all supplied by advise.py):
    avail {name: slot}, elixir (what is left), now_t, mode ('normal'|'chase'|'lead'), early_info, drained, double, lane (preferred push lane),
    blocked (lanes with an enemy building), tank_gate (callable lane -> None | reason, for heavy tanks), punish (None | enemy lane just spent into),
    reserve, kb, deck, memory, friendly, enemies, towers, opp_ahead, lane_read, last_off_t, safe (bool: no enemy unit on our half),
    ahead (our crowns > theirs), tower_hp {lane: fraction of THEIR tower}, anywhere_buildings (optional bool: the placement layer accepts a Goblin Drill
    on their half; without it the Drill is not offered).
    Returns {card, lane, x, y, why, kind, register_tank, ability?} or None."""
    avail, el, now_t = ctx["avail"], ctx["elixir"], ctx["now_t"]
    kb = ctx.get("kb")
    mode = ctx.get("mode", "normal")
    reserve = ctx.get("reserve", 3.0)
    blocked = set(ctx.get("blocked") or ())
    prefer = ctx.get("lane", "right")
    double = ctx.get("double", False)
    out: Optional[dict] = None

    # 0) spells that need no enemy: Rage / Freeze / Graveyard behind our own push, Barrel on a tower
    sp = offence_spell(ctx)
    if sp is not None:
        return sp

    # 1) win conditions (troops)
    if mode != "lead":
        cands = sorted((n for n in avail if profile(n, kb).is_wincon and (profile(n, kb).kind in ("troop", "champion")
                                                                         or (profile(n, kb).kind == "building" and profile(n, kb).anywhere
                                                                             and ctx.get("anywhere_buildings")))),   # Goblin Drill: only once adv_place lets a building go to their side
                       key=lambda n: profile(n, kb).cost)
        for name in cands:
            p = profile(name, kb)
            lane = lane_for(prefer, blocked)
            if lane is None:
                continue
            gap_ok = now_t - float(ctx.get("last_off_t") or -1e9) >= FAST_WC_GAP_S
            spare = el - p.cost
            why_t = None
            if p.unit_kind == "wc_heavy":
                need = max(8.0, min(HEAVY_GATE_CAP, p.cost + 1.5)) - (1.0 if double else 0.0)
                if ctx.get("drained") and el - p.cost >= 1.0:
                    need = min(need, p.cost + 1.0)
                if ctx.get("early_info") and el < 9.5:
                    continue
                gate = ctx.get("tank_gate")
                msg = gate(lane, need) if gate else None
                if msg is not None:
                    other_l = other(lane)
                    if other_l not in blocked and gate and gate(other_l, need) is None:
                        lane, msg = other_l, None
                if msg is not None:
                    continue
                if el + 0.5 < need:
                    continue
                why_t = (f"heavy win condition ({p.role}, cost {p.cost:g}): estimate {el + 0.5:.1f} >= {need:.1f}, no enemy tank in our half, the lane is quiet")
            else:
                if ctx.get("early_info") and el < LEAK_ELIXIR:
                    continue
                punish = ctx.get("punish")
                surv = ctx.get("survivor_lane")
                if surv is not None and spare >= 2.0 and surv not in blocked and not ctx.get("drained"):
                    lane = surv
                    why_t = f"counter-push: a surviving unit of ours is at the bridge in the {surv} lane, {name} goes with it"
                elif punish is not None and spare >= 2.0:
                    lane = lane_for(other(punish), blocked) or lane
                    why_t = f"punish: the opponent just spent in the {punish} lane, {name} goes in the other lane"
                elif ctx.get("drained") and spare >= 1.0:
                    why_t = "the opponent is drained (estimate consistent): cross the bridge before they rebuild"
                elif el >= LEAK_ELIXIR:
                    why_t = f"elixir {el:.1f} is at the cap: a win condition beats leaking"
                elif gap_ok and spare >= 4.0 - (1.0 if double else 0.0) and ctx.get("safe", True) and ctx.get("elixir_read", el) >= 6.0:
                    why_t = "cycle pressure: nothing threatens and the bar has room (a win condition is played about every 12 s)"
                if why_t is None:
                    continue
            if p.anywhere and ctx.get("spell_risk"):
                continue
            col, row, src = _push_tile(p, lane)
            if not p.anywhere:
                col, row = clear_tile(col, row)
            x, y = tile_xy(col, row)
            out = {"card": name, "lane": lane, "x": x, "y": y, "kind": "wincon", "register_tank": not p.anywhere,
                   "why": f"{why_t}; {name} in the {lane} lane at {src}", "prof": p}
            if "champion" in p.roles:
                out["ability"] = champion_ability(p)
            return out

    # 1b) bridge pressure (attack_role "bridge_pressure": Prince, Dark Prince, Bandit, Lumberjack, Elite Barbarians, champions that charge ...): sent at the
    #     bridge when the board is quiet and elixir allows, not kept for defence only
    pr = offence_pressure(ctx)
    if pr is not None:
        return pr

    # 2) champions and strong troops with nothing else to do: a counter-push piece behind a survivor is handled by support_order in advise;
    #    here a champion simply deploys when elixir is high and the hand has nothing better
    if mode != "lead":
        for name in sorted(avail, key=lambda n: profile(n, kb).cost):
            p = profile(name, kb)
            if p.kind != "champion":
                continue
            if el - p.cost >= max(reserve, 2.0) and el >= 7.0 and not ctx.get("early_info"):
                lane = lane_for(prefer, blocked) or prefer
                col, row = _champion_tile(p, lane)
                x, y = tile_xy(*clear_tile(col, row))
                return {"card": name, "lane": lane, "x": x, "y": y, "kind": "champion", "register_tank": False, "prof": p, "ability": champion_ability(p),
                        "why": f"champion {name} ({p.role}, cost {p.cost:g}): elixir {el:.1f} leaves {el - p.cost:.1f}; deploy at the lane tile of its data; "
                               f"the single-use ability ({(p.ability or {}).get('name')}) needs an executor action (not supported yet)"}

    # 3) buildings: siege / spawner / eco when safe
    b = offence_building(ctx)
    if b is not None:
        return b
    return out


def _pressure_tile(p: Profile, lane: str) -> tuple[float, float, str]:
    """A pressure card stands at the bridge of its lane (the row next to the river); a data tile of a 'bridge / punish / pressure' situation wins."""
    lc = float(LANE_COL[lane])
    for e in p.play_entries:
        tl = entry_tile(e, lane)
        if tl and re.search(r"bridge|punish|pressure", str(e.get("situation") or ""), re.I):
            c, r = clear_tile(tl[0], tl[1])
            return c, r, f"{p.name} how_to_play_it tile ({tl[0]:g},{tl[1]:g})"
    c, r = clear_tile(lc, float(T.FIRST_OWN_ROW))
    return c, r, "the bridge of the lane"


def offence_pressure(ctx: dict) -> Optional[dict]:
    """Send a bridge-pressure card (attack_role 'bridge_pressure') across when it makes sense: a surviving unit of ours is at the bridge, the opponent just
    spent in the other lane, the opponent is drained, elixir is at the cap, or the board is quiet and PRESSURE_MIN_SPARE elixir stay (at most every
    FAST_WC_GAP_S, and not while another card of the hand has waited DEAD_SLOT_S: ctx['stale_cards']). A heavy win condition in hand keeps its
    elixir unless the cap / a punish / a drained opponent says otherwise.
    Returns the same dict as the win-condition branch of offence_play but with kind 'pressure' (advise records the time of the last offence for it and
    marks the play, so the guards that keep a lone win condition out of a guarded lane / a tower under fire also hold it), or None."""
    if ctx.get("mode") == "lead":
        return None
    avail, el, now_t = ctx["avail"], ctx["elixir"], ctx["now_t"]
    kb = ctx.get("kb")
    blocked = set(ctx.get("blocked") or ())
    prefer = ctx.get("lane", "right")
    double = ctx.get("double", False)
    heavy_waiting = any(profile(n, kb).unit_kind == "wc_heavy" for n in avail)
    cands = sorted((n for n in avail if profile(n, kb).attack_role == "bridge_pressure" and profile(n, kb).kind in ("troop", "champion")),
                   key=lambda n: (profile(n, kb).cost, n))
    for name in cands:
        p = profile(name, kb)
        lane = lane_for(prefer, blocked)
        if lane is None:
            return None
        spare = el - p.cost
        if ctx.get("early_info") and el < LEAK_ELIXIR:
            continue
        gap_ok = now_t - float(ctx.get("last_off_t") or -1e9) >= FAST_WC_GAP_S
        punish, surv = ctx.get("punish"), ctx.get("survivor_lane")
        why_t = None
        if surv is not None and spare >= 2.0 and surv not in blocked and not ctx.get("drained"):
            lane = surv
            why_t = f"counter-push: a surviving unit of ours is at the bridge in the {surv} lane, {name} goes with it"
        elif punish is not None and spare >= 2.0:
            lane = lane_for(other(punish), blocked) or lane
            why_t = f"punish: the opponent just spent in the {punish} lane, {name} pressures the other lane"
        elif ctx.get("drained") and spare >= 1.0:
            why_t = "the opponent is drained (estimate consistent): bridge pressure before they rebuild"
        elif el >= LEAK_ELIXIR:
            why_t = f"elixir {el:.1f} is at the cap: bridge pressure beats leaking"
        elif (gap_ok and not heavy_waiting and spare >= PRESSURE_MIN_SPARE - (1.0 if double else 0.0) and ctx.get("safe", True)
              and ctx.get("elixir_read", el) >= 6.0 and not ctx.get("early_info")
              and not any(s != name for s in ctx.get("stale_cards") or ())):      # a card stuck DEAD_SLOT_S in hand (a Wizard) goes first (R7)
            why_t = f"quiet board: {name} (bridge pressure) at the bridge with {spare:.1f} elixir left; one pressure card about every {FAST_WC_GAP_S:.0f} s"
        if why_t is None:
            continue
        col, row, src = _pressure_tile(p, lane)
        x, y = tile_xy(col, row)
        out = {"card": name, "lane": lane, "x": x, "y": y, "kind": "pressure", "register_tank": p.cost >= 4, "prof": p,
               "why": f"{why_t}; {name} in the {lane} lane at {src}"}
        if "champion" in p.roles:
            out["ability"] = champion_ability(p)
        return out
    return None


def _champion_tile(p: Profile, lane: str) -> tuple[float, float]:
    for e in p.play_entries:
        tl = entry_tile(e, lane)
        if tl:
            return tl[0], tl[1]
    lc = float(LANE_COL[lane])
    return lc, 25.0 if "ranged_dps" in p.roles else 22.0


def offence_building(ctx: dict) -> Optional[dict]:
    avail, el, now_t = ctx["avail"], ctx["elixir"], ctx["now_t"]
    kb = ctx.get("kb")
    prefer = ctx.get("lane", "right")
    blocked = set(ctx.get("blocked") or ())
    for name in sorted(avail, key=lambda n: profile(n, kb).cost):
        p = profile(name, kb)
        if p.kind != "building":
            continue
        bk = p.building_kind
        spare = el - p.cost
        last_b = (ctx.get("memory") or {}).get("cl_bld", {}).get(name)
        if last_b is not None and 0 <= now_t - last_b < (p.lifetime or 30.0):
            continue                                   # the one we placed is still standing
        if bk == "eco":
            if (ctx.get("safe", True) and spare >= COLLECTOR_MIN_ELIXIR_SPARE and 15.0 <= now_t <= COLLECTOR_LATEST_S
                    and (ctx.get("ahead") or ctx.get("drained") or (ctx.get("lead_elixir") or 0) >= 2.0) and ctx.get("mode") != "chase"):
                col, row = clear_tile(6.0, 28.0)             # the data tile (8.5, 28) is the king's own footprint on tiles.py: one tile beside it
                x, y = tile_xy(col, row)
                return {"card": name, "lane": prefer, "x": x, "y": y, "kind": "building", "register_tank": False, "prof": p,
                        "why": f"{name}: nothing is on our half, we are ahead (crowns / elixir / drained opponent) and {spare:.1f} elixir stay; "
                               f"placed behind the king (data: behind the towers, tile 8.5,28 moved off the king); it needs about {COLLECTOR_LATEST_S - now_t:.0f}+ s to pay back"}
        elif bk == "siege":
            if ctx.get("safe", True) and spare >= 3.0 and not ctx.get("early_info") and ctx.get("mode") != "lead":
                lane = lane_for(prefer, blocked) or prefer
                for e in p.play_entries:
                    if re.search(r"siege", str(e.get("situation") or ""), re.I):
                        tl = entry_tile(e, lane)
                        if tl:
                            col, row = clear_tile(tl[0], tl[1])
                            x, y = tile_xy(col, row)
                            return {"card": name, "lane": lane, "x": x, "y": y, "kind": "building", "register_tank": False, "prof": p,
                                    "why": f"{name} ({p.role}): safe board and {spare:.1f} spare elixir; siege tile ({tl[0]:g},{tl[1]:g}) of the data, in range of the "
                                           f"{lane} tower (range {p.range or 11.5:g})"}
                col, row = clear_tile(CENTRE_COL, 18.0)
                x, y = tile_xy(col, row)
                return {"card": name, "lane": lane, "x": x, "y": y, "kind": "building", "register_tank": False, "prof": p,
                        "why": f"{name}: safe board, {spare:.1f} spare elixir; centre siege tile near the river"}
        elif bk == "spawner":
            if (p.name != "Goblin Drill" and ctx.get("safe", True) and spare >= 3.0 and not ctx.get("early_info") and ctx.get("mode") != "lead"
                    and (ctx.get("ahead") or ctx.get("drained") or el >= LEAK_ELIXIR)):
                lane = lane_for(prefer, blocked) or prefer
                col = 7.0 if lane == "left" else 10.0
                col, row = clear_tile(col, 20.0)
                x, y = tile_xy(col, row)
                return {"card": name, "lane": lane, "x": x, "y": y, "kind": "building", "register_tank": False, "prof": p,
                        "why": f"{name} (spawner): stored elixir at the 4-3 tile while the board is safe and {spare:.1f} elixir stay"}
    return None


def offence_spell(ctx: dict) -> Optional[dict]:
    """Rage / Freeze behind our own push, Graveyard behind a tank at their tower, Goblin Barrel on a tower, damage spells on a clump on their half,
    Mirror on the last card. None when nothing is worth it."""
    avail, el = ctx["avail"], ctx["elixir"]
    kb = ctx.get("kb")
    friendly = ctx.get("friendly") or []
    enemies = ctx.get("enemies") or []
    towers_hp = ctx.get("tower_hp") or {}
    reserve = ctx.get("reserve", 3.0)
    for name in sorted(avail, key=lambda n: profile(n, kb).cost):
        p = profile(name, kb)
        if p.kind != "spell":
            continue
        sk = p.spell_kind
        spare = el - p.cost
        if sk == "rage":
            pushers = [u for u in friendly if u.get("hp", 1.0) >= 0.3 and u["y"] <= T.RIVER_CENTRE_Y + 40 and not u.get("stale")]
            val = sum(profile(u.get("type"), kb).cost / max(1, profile(u.get("type"), kb).count) if u.get("type") else 2.0 for u in pushers)
            if len(pushers) >= 2 and val >= 6.0 and spare >= 1.0:
                cx = sum(u["x"] for u in pushers) / len(pushers)
                cy = sum(u["y"] for u in pushers) / len(pushers)
                return {"card": name, "lane": lane_of_x(cx), "x": cx, "y": cy, "kind": "spell", "register_tank": False, "prof": p,
                        "why": f"Rage on our push ({len(pushers)} friendly units worth {val:.0f} elixir at/over the river): +35 % speed and attack speed (data), radius {p.radius or 3:g}"}
        elif sk == "freeze":
            pushers = [u for u in friendly if u.get("hp", 1.0) >= 0.3 and u["y"] <= 280 and not u.get("stale")]
            defenders = [u for u in enemies if 120 <= u["y"] <= 280]
            if pushers and defenders and spare >= 1.0:
                cx = sum(u["x"] for u in defenders) / len(defenders)
                cy = sum(u["y"] for u in defenders) / len(defenders)
                return {"card": name, "lane": lane_of_x(cx), "x": cx, "y": cy, "kind": "spell", "register_tank": False, "prof": p,
                        "why": f"Freeze their {len(defenders)} defenders while our {len(pushers)} units are at their tower ({p.radius or 3:g}-tile radius, 3.5 s)"}
        elif sk == "spawn_tower" and p.name == "Graveyard":
            tanks = [u for u in friendly if u.get("hp", 1.0) >= 0.4 and u["y"] <= 280 and u.get("type") and "tank" in profile(u["type"], kb).roles]
            if tanks and spare >= 1.0:
                u = tanks[0]
                tx, ty = ctx["enemy_tower_xy"][lane_of_x(u["x"])]
                return {"card": name, "lane": lane_of_x(u["x"]), "x": tx, "y": ty, "kind": "spell", "register_tank": False, "prof": p,
                        "why": "Graveyard on the tower behind our tank at their tower (data: tank soaks, skeletons hit the tower)"}
        elif sk == "spawn_tower" and p.name == "Goblin Barrel":
            low = [(towers_hp.get(l, 1.0) if towers_hp.get(l) is not None else 1.0, l) for l in ("left", "right")]
            frac, lane = min(low)
            if spare >= max(2.0, reserve) and (ctx.get("drained") or ctx.get("spell_risk") is False or el >= LEAK_ELIXIR) and not ctx.get("early_info"):
                tx, ty = ctx["enemy_tower_xy"][lane]
                return {"card": name, "lane": lane, "x": tx, "y": ty, "kind": "spell", "register_tank": False, "prof": p,
                        "why": f"Goblin Barrel on the weaker enemy tower ({lane}, bar {frac:.0%}): they cannot Zap / Log it (drained opponent, no small spell in hand or at the cap)"}
        elif sk in ("small", "small_area", "small_ground", "area", "dot", "dot_ground", "big", "big3", "tornado"):
            if sk == "tornado":
                continue
            pl = plan_spell(name, [u for u in enemies if 100 <= u["y"] < 290], ctx.get("lead_s", 0.4), ctx.get("predict"), kb)
            if pl is None:
                continue
            min_killed, margin = SPELL_RULES.get(sk, (2, 1.0))
            if pl["killed"] >= max(min_killed, 2) and pl["value"] >= p.cost + max(margin, 1.0) and spare >= 2.0:
                return {"card": name, "lane": lane_of_x(pl["x"]), "x": pl["x"], "y": pl["y"], "kind": "spell", "register_tank": False, "prof": p,
                        "aim": {k: pl[k] for k in ("x", "y", "now_x", "now_y", "lead_s", "n", "killed", "value")},
                        "why": f"{pl['n']} enemy units clumped on their side ({pl['killed']} would die): {name} worth {pl['value']:.1f} elixir for {p.cost:g} "
                               f"(trade +{pl['value'] - p.cost:.1f}, radius {p.radius:g})"}
    return None


# ---- dead slot (R7) -----------------------------------------------------------------------------------------------------------------------
def dead_slot_play(name: str, ctx: dict) -> Optional[dict]:
    """How to play a card that has waited DEAD_SLOT_S in hand. Units go where the opponent attacks (behind the tower for ranged / air, toward the middle
    for melee); a win condition crosses the bridge when 2 elixir stay; a building takes the 4-3 tile; a damaging spell goes at the best clump or, failing
    that, the weaker enemy tower; a utility spell with nothing to act on stays (None)."""
    kb = ctx.get("kb")
    p = profile(name, kb)
    el = ctx["elixir"]
    lane = ctx.get("lane") or "left"
    spare = el - p.cost
    if spare < max(ctx.get("reserve", 3.0), DEAD_SLOT_MIN_SPARE):
        return None
    if p.kind == "spell":
        if p.spell_kind in ("clone", "mirror"):
            return None                                   # copies / duplicates need a card or a unit to act on: never cast at nothing
        if p.spell_kind in ("rage", "freeze", "tornado", "util", "spawn_defence"):
            # utility spells have no target without our own push: they are held for value (R6) until they have blocked a slot for twice the dead-slot time,
            # then they are cycled: a defence-style spell in front of the tower, the others at the weaker enemy tower (they chip it a little)
            if float(ctx.get("waited_s") or 0.0) < 2 * DEAD_SLOT_S or spare < 4.0:
                return None
            if p.spell_kind == "spawn_defence":
                col, row = clear_tile(float(LANE_COL[lane]), 23.0)
                x, y = tile_xy(col, row)
                return {"card": name, "lane": lane, "x": x, "y": y, "kind": "spell",
                        "why": f"R7 dead slot (twice the limit): {name} has blocked a slot for {ctx.get('waited_s'):.0f} s; cast in front of the {lane} tower to cycle it"}
            frac = ctx.get("tower_hp") or {}
            tl = min(("left", "right"), key=lambda l: frac.get(l) if frac.get(l) is not None else 1.0)
            tx, ty = ctx["enemy_tower_xy"][tl]
            return {"card": name, "lane": tl, "x": tx, "y": ty, "kind": "spell",
                    "why": f"R7 dead slot (twice the limit): {name} ({p.spell_kind}) has blocked a slot for {ctx.get('waited_s'):.0f} s with no target; cast at the weaker "
                           f"enemy tower ({tl}) so the cycle moves on"}
        pl = plan_spell(name, [u for u in (ctx.get("enemies") or []) if u["y"] >= 100], ctx.get("lead_s", 0.4), ctx.get("predict"), kb)
        if pl is not None and pl["value"] >= p.cost - 0.5 and pl["n"] >= 1:
            return {"card": name, "lane": lane_of_x(pl["x"]), "x": pl["x"], "y": pl["y"], "kind": "spell",
                    "why": f"R7 dead slot: {name} has waited in hand; the best target is {pl['n']} unit(s) worth {pl['value']:.1f}"}
        frac = ctx.get("tower_hp") or {}
        tl = min(("left", "right"), key=lambda l: frac.get(l) if frac.get(l) is not None else 1.0)
        if p.tower_dmg and spare >= 3.0:
            tx, ty = ctx["enemy_tower_xy"][tl]
            return {"card": name, "lane": tl, "x": tx, "y": ty, "kind": "spell",
                    "why": f"R7 dead slot: {name} has waited in hand with no target; it chips the weaker enemy tower ({tl}) for {p.tower_dmg:.0f} "
                           f"(spells_buildings.json crown_tower_dmg_l11)"}
        if p.spell_kind in ("spawn_tower",) or float(ctx.get("waited_s") or 0.0) >= 2 * DEAD_SLOT_S:
            tx, ty = ctx["enemy_tower_xy"][tl]
            return {"card": name, "lane": tl, "x": tx, "y": ty, "kind": "spell",
                    "why": f"R7 dead slot: {name} has blocked a slot for {float(ctx.get('waited_s') or 0.0):.0f} s with no target; cast on the weaker enemy tower ({tl})"}
        return None
    if p.kind == "building":
        if p.building_kind == "eco" and not ctx.get("safe", True):
            return None
        col = 6.0 if p.building_kind in ("eco",) else (7.0 if lane == "left" else 10.0)
        col, row = clear_tile(col, 28.0 if p.building_kind == "eco" else 20.5)
        x, y = tile_xy(col, row)
        return {"card": name, "lane": lane, "x": x, "y": y, "kind": "building",
                "why": f"R7 dead slot: {name} ({p.role}) has waited in hand; placed at the central tile as stored elixir"}
    if p.is_wincon:
        if p.unit_kind == "wc_heavy" and el < 9.0:
            return None
        col, row, src = _push_tile(p, lane)
        if not p.anywhere:
            col, row = clear_tile(col, row)
        x, y = tile_xy(col, row)
        return {"card": name, "lane": lane, "x": x, "y": y, "kind": "wincon", "register_tank": not p.anywhere,
                "why": f"R7 dead slot: win condition {name} has waited in hand; {src} in the {lane} lane"}
    if p.attack_role == "bridge_pressure":
        col, row, src = _pressure_tile(p, lane)
        x, y = tile_xy(col, row)
        out = {"card": name, "lane": lane, "x": x, "y": y, "kind": "pressure", "register_tank": p.cost >= 4,
               "why": f"R7 dead slot: bridge-pressure card {name} has waited in hand; {src} in the {lane} lane"}
        if p.kind == "champion":
            out["ability"] = champion_ability(p)
        return out
    # a normal unit / champion / unknown card: where the opponent attacks, safe tile
    g = analyse_group([], 0.0)
    col, row, src, _ = _defence_tile(p, g, lane)
    if "ranged_dps" in p.roles or "air" in p.roles or p.source == "generic":
        col, row = float(LANE_COL[lane]), 27.0
        src = "behind the princess tower (safe tile)"
    col, row = clear_tile(col, row)
    x, y = tile_xy(col, row)
    out = {"card": name, "lane": lane, "x": x, "y": y, "kind": "unit",
           "why": f"R7 dead slot: {name} ({p.role}{', no data: generic troop' if p.source == 'generic' else ''}) has waited in hand; played at {src} in the {lane} lane"}
    if p.kind == "champion":
        out["ability"] = champion_ability(p)
    return out


def safe_target(card: str, x: float, y: float, kb: Optional[dict] = None) -> tuple[float, float]:
    """A target in reference px that is legal for `card`: spells and tunnel cards anywhere, everything else inside our deploy zone and off our towers."""
    p = profile(card, kb)
    if p.kind == "spell" or p.anywhere:
        return x, y
    col, row = T.ref_to_tile(x, y)
    col, row = clear_tile(col, row)
    nx, ny = T.tile_to_ref(col, row)
    return (x, y) if (abs(nx - x) < 0.5 and abs(ny - y) < 0.5) else (round(nx, 1), round(ny, 1))


# ---- coverage report -----------------------------------------------------------------------------------------------------------------------
def all_card_names() -> list:
    names = {v.get("_name"): 1 for v in _knowledge().values()}
    cs = _stats()
    if cs is not None:
        try:
            names.update({c["name"]: 1 for c in cs.load()["cards"]})
        except Exception:
            pass
    return sorted(n for n in names if n)


def coverage() -> dict:
    """{'explicit': [...], 'generic': [...]}: a card is explicit when a hand-written table (SPELL_KIND, BUILDING_KIND, UNIT_KIND, CHAMPIONS) names it,
    generic when its role comes from the data files alone."""
    explicit_names = set(SPELL_KIND) | set(BUILDING_KIND) | set(UNIT_KIND) | CHAMPIONS | set(LEGACY_CARDS)
    names = all_card_names()
    ex = [n for n in names if n in explicit_names]
    ge = [n for n in names if n not in explicit_names]
    return {"explicit": ex, "generic": ge, "total": len(names)}


# ---- interactions knowledge (data/cards_knowledge/interactions.json, 2026-12-08) -----------------------------------------------------------
# Only the COMPUTED facts are used here (one-shots per spell from the 'one_shot_by' / 'survives' rows of each target; free volleys of a ranged
# unit vs a walking melee unit from 'free_hits'), plus the splash one-hit check recomputed from data/card_facts.json. The 'general knowledge'
# rows are ignored. Every number is level 11, equal levels. Switches (all off: the advisor's output is then byte-identical to before):
#   CL_IX_VETO      score_defender: -inf for an answer whose every body dies to ONE hit of an enemy splash unit it would face
#   CL_IX_TIEBREAK  score_defender: + CL_IX_WEIGHT x counter_score (free volleys, stats duel), a tie-breaker between close answers
#   CL_IX_SPELL     defence_spell: skip a kill-based spell when the computed table says it kills none of the typed units it would hit
CL_IX_VETO = False
CL_IX_TIEBREAK = False
CL_IX_SPELL = False
CL_IX_WEIGHT = 0.5
HP_CONF_MIN = 0.6               # an hp reading with hp_conf below this (or none) is a guess: the unit is assumed at full hit points
IX_FILE = DATA / "cards_knowledge" / "interactions.json"


def _ix() -> dict:
    """{key: interactions entry} of interactions.json ({} when the file is missing)."""
    if "ix" not in _CACHE:
        doc = _read(IX_FILE) or {}
        _CACHE["ix"] = {key_of(n): c for n, c in (doc.get("cards") or {}).items() if isinstance(c, dict)}
    return _CACHE["ix"]


def ix_entry(name: Optional[str]) -> Optional[dict]:
    return _ix().get(key_of(name)) if name else None


def unit_hp_frac(u: dict) -> float:
    """The unit's hp fraction when the reading is trusted (hp_conf >= HP_CONF_MIN), else 1.0 (full)."""
    hp, conf = u.get("hp"), u.get("hp_conf")
    if isinstance(hp, (int, float)) and isinstance(conf, (int, float)) and conf >= HP_CONF_MIN and 0.0 < hp <= 1.0:
        return float(hp)
    return 1.0


def spell_unit_kill(spell: str, target: Optional[str], hp_frac: float = 1.0) -> Optional[bool]:
    """True / False when the computed table decides whether ONE body of `target` at `hp_frac` dies to one cast of `spell`; None when unknown."""
    e = ix_entry(target)
    if e is None:
        return None
    sk = key_of(spell)
    for r in e.get("one_shot_by") or []:
        if r.get("source") == "computed" and key_of(r.get("card")) == sk:
            dmg, ehp = _num(r.get("spell_dmg")), _num(r.get("target_ehp_per_unit"))
            return True if dmg is None or ehp is None else dmg >= ehp * hp_frac
    for r in e.get("survives") or []:
        if r.get("source") == "computed" and key_of(r.get("card")) == sk:
            dmg, left = _num(r.get("spell_dmg")), _num(r.get("hp_left"))
            if dmg is None or left is None:
                return False
            return dmg >= (dmg + left) * hp_frac
    return None


def spell_kills(spell: str, units: list, kb: Optional[dict] = None) -> dict:
    """What one cast of `spell` kills among `units` (unit dicts with type / hp / hp_conf; every unit is assumed inside the radius, buildings and
    units the spell cannot hit are left out). {'killed': [types], 'survive': [types], 'unknown': n (untyped or no computed row),
    'value': elixir share of the killed bodies, 'decided': True when every unit was decided by the table}."""
    sp = profile(spell, kb)
    killed, survive, unknown, value = [], [], 0, 0.0
    for u in _spell_targets(sp, units, kb) if sp.kind == "spell" else []:
        t = u.get("type")
        k = spell_unit_kill(sp.name, t, unit_hp_frac(u)) if t else None
        if k is None:
            unknown += 1
        elif k:
            killed.append(t)
            ep = profile(t, kb)
            value += ep.cost / max(1, ep.count)
        else:
            survive.append(t)
    return {"killed": killed, "survive": survive, "unknown": unknown, "value": round(value, 2), "decided": unknown == 0 and bool(killed or survive)}


def _fx_ehp(name: str) -> Optional[float]:
    f = facts(name)
    if not f or f.get("hp") is None:
        return None
    return float(f["hp"]) + float(f.get("shield") or 0.0)


def splash_one_hit(attacker: str, defender: str) -> bool:
    """card_facts: `attacker` deals splash damage, can hit `defender`, and one hit is at least one body's hit points (+ shield) of `defender`."""
    a, d = facts(attacker), facts(defender)
    if not a or not d or not (a.get("splash") or 0) or a.get("dmg") is None or d.get("type") not in ("troop", "champion"):
        return False
    tg = a.get("targets") or ""
    if tg == "buildings" or (d.get("flying") and "air" not in tg) or (not d.get("flying") and tg == "air"):
        return False
    ehp = _fx_ehp(defender)
    return ehp is not None and float(a["dmg"]) >= ehp


def _duel_s(a: str, b: str) -> Optional[float]:
    """Seconds all bodies of `a` need to kill all bodies of `b` (card_facts, single-target dps, no range / splash / movement)."""
    fa, fb = facts(a), facts(b)
    if not fa or not fb or not fa.get("dmg") or not fa.get("hit_s") or _fx_ehp(b) is None:
        return None
    dps = float(fa["dmg"]) / float(fa["hit_s"]) * int(fa.get("count") or 1)
    return _fx_ehp(b) * int(fb.get("count") or 1) / max(dps, 1e-6)


def counter_score(our_card: str, enemy_units: list, kb: Optional[dict] = None, g: Optional["Group"] = None) -> tuple[float, list, Optional[str]]:
    """(score in about [-1.5, 1.5], reasons, veto or None) of `our_card` as the answer to `enemy_units`, from computed facts only.
    Veto: it cannot hit the main enemy unit, or every body of it dies to one hit of an enemy splash unit. Score: free volleys of a ranged card
    on a walking melee unit (interactions 'free_hits', up to +1), and the stats duel against the main unit (+0.5 won, -0.5 lost at twice the speed)."""
    p = profile(our_card, kb)
    types = [u.get("type") for u in enemy_units if u.get("type")]
    if not types or p.kind == "spell":
        return 0.0, [], None
    g = g if g is not None else analyse_group(enemy_units, kb=kb)
    main = g.main
    why: list = []
    if main is not None and p.kind != "building" and not p.can_hit(main) and not (g.ground_n and p.hits_ground):
        return -math.inf, [f"{our_card} cannot hit {main.name}"], f"cannot hit {main.name}"
    if p.kind in ("troop", "champion"):
        for t in dict.fromkeys(types):
            if splash_one_hit(t, p.name):
                return -math.inf, [f"one {t} splash hit kills every {our_card} body (card_facts)"], f"dies to one {t} hit"
    s = 0.0
    e = ix_entry(our_card) or {}
    best_free = 0.0
    for r in e.get("free_hits") or []:
        if r.get("source") == "computed" and r.get("card") in types:
            best_free = max(best_free, min(1.0, float(r.get("pct_of_hp") or 0.0) / 100.0))
    if best_free:
        s += best_free
        why.append(f"free volleys take {best_free:.0%} of the walking unit's hit points (computed)")
    if main is not None and p.kind in ("troop", "champion"):
        us, them = _duel_s(p.name, main.name), _duel_s(main.name, p.name)
        if us is not None and them is not None:
            if us < them:
                s += 0.5
                why.append(f"wins the stats duel vs {main.name} ({us:.1f} s vs {them:.1f} s)")
            elif them * 2.0 <= us and not best_free:      # a ranged card with free volleys is not judged by a standing duel
                s -= 0.5
                why.append(f"loses the stats duel vs {main.name} ({us:.1f} s vs {them:.1f} s)")
    return s, why, None


# ---- Arrows defence gate (data/strategy/spell_value.json, 1,400 archived Arrows casts) ------------------------------------------------------
# Measured: 40.5 % of casts land on an empty radius, 75 % make nothing vanish, net ~0.14 elixir removed (upper bound 0.60) for 3; the group in the
# radius halves between the press (2.4 units) and the landing (1.2); untyped units vanish 10 % of the time. Gate (CL_IX_ARROWS, off): Arrows in
# defence only with >= ARROWS_MIN_UNITS units inside the radius AT THE PREDICTED LANDING and >= ARROWS_MIN_VALUE elixir of them (untyped units
# count ARROWS_UNTYPED_VALUE), or >= ARROWS_MIN_RANGED typed ranged units; never on an empty radius; at a tower only when it reads 1-75 % hp.
CL_IX_ARROWS = False
ARROWS_MIN_UNITS = 3
ARROWS_MIN_VALUE = 5.0
ARROWS_MIN_RANGED = 3
ARROWS_UNTYPED_VALUE = 0.3
ARROWS_TOWER_MAX = 0.75


def arrows_ok(units: list, x: float, y: float, lead_s: Optional[float] = None, predict: Optional[Callable] = None,
              tower_hp: Optional[float] = None, kb: Optional[dict] = None) -> tuple[bool, str]:
    """(allowed, reason) for Arrows aimed at (x, y) reference px. `units`: enemy unit dicts; `predict(u, s)` gives a unit's position s seconds
    ahead (advise.predict_ground); `lead_s` defaults to the Arrows flight to (x, y) (spell_travel_s). `tower_hp`: the fraction a targeted
    tower reads (then the tower rule decides alone). Value: the computed kill table (spell_kills, hp_conf-aware) for typed units."""
    if tower_hp is not None:
        ok = 0.0 < tower_hp <= ARROWS_TOWER_MAX
        return ok, f"tower reads {tower_hp:.0%} ({'finish' if ok else 'not low enough' if tower_hp > 0 else 'reads 0: unread'})"
    sp = profile("Arrows", kb)
    r = float(sp.radius or 4.0)
    lead = spell_travel_s("Arrows", x, y) if lead_s is None else lead_s
    cx, cy = _tp(x, y)
    inside = []
    for u in _spell_targets(sp, units, kb):
        px, py = predict(u, lead) if predict is not None else (u["x"], u["y"])
        if math.dist(_tp(px, py), (cx, cy)) <= r:
            inside.append(u)
    if not inside:
        return False, "empty radius at the predicted landing"
    value, ranged = 0.0, 0
    for u in inside:
        t = u.get("type")
        if not t:
            value += ARROWS_UNTYPED_VALUE
            continue
        ep = profile(t, kb)
        if (ep.range or 0) >= RANGED_MIN_RANGE and ep.kind != "building":
            ranged += 1
        k = spell_unit_kill("Arrows", t, unit_hp_frac(u))
        share = ep.cost / max(1, ep.count)
        value += share if k else (share * CHIP_SHARE * 0.3 if k is False else share * 0.5)
    if ranged >= ARROWS_MIN_RANGED:
        return True, f"{ranged} ranged units in the radius at landing"
    if len(inside) >= ARROWS_MIN_UNITS and value >= ARROWS_MIN_VALUE:
        return True, f"{len(inside)} units worth {value:.1f} elixir in the radius at landing"
    return False, f"{len(inside)} unit(s) worth {value:.1f} elixir at landing (needs {ARROWS_MIN_UNITS} and {ARROWS_MIN_VALUE:g})"
