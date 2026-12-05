"""Card database for the arena simulator: one UnitSpec / SpellSpec per (card, level), built from the project's own data files.

Sources, in order of preference for each field:
  data/cards_all.json        (RoyaleAPI 2023, card -> unit characters, hp / damage per card level, speed, range, splash, count, death spawn)
  data/micro_rules.json      (first-attack delay, sight range, collision radius, deploy time, projectile speeds, tower and elixir constants)
  data/raw/crapi_micro/*.json (characters / buildings not in cards_all: spawned Skeletons, Goblin Brawler, Golemites, spawner timings)
  advise.py                  (spell radius and travel time: spell_radius_t / spell_travel_s are the project's tested spell-aim helpers)

Levels are the unified card levels (Common 1, Rare 3, Epic 6, Legendary 9, Champion 11 as the first level). A level under a card's first
level is clamped up to it (a 'level 4' bot cannot own a level 4 Epic). Per-level arrays in the raw files start at the rarity's first level.
Anything the data does not give is an ASSUMPTION and says so. Pure Python, no I/O after the first call (cached)."""
from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
RARITY_FIRST = {"common": 1, "rare": 3, "epic": 6, "legendary": 9, "champion": 11}
DEFAULT_ENEMY_LEVEL = 4          # same ASSUMPTION as advise.py / data/account_levels.json enemy_level_default
SPELL_WAVES = {"Arrows": 3}      # advise.SPELLS: the 2023 table lists Arrows per wave, 3 waves per cast
GOBLIN_BARREL_N = 3
# spawned units carry a token value so the evaluation still sees them as a (small) threat; their card's cost stays on the parent
SPAWN_TOKEN_VALUE = 0.15
DEATH_SPAWN_SHARE = 0.4          # a card with a death spawn: this share of its cost sits on the spawned units (Goblin Cage -> Brawler)


@dataclass
class UnitSpec:
    card: str
    char: str
    level: int
    hp: float
    dmg: float
    hit_s: float
    first_s: float
    speed: float               # tiles / s (0 for buildings)
    rng: float                 # tiles
    sight: float
    radius: float              # collision radius, tiles
    flying: bool = False
    hits_air: bool = False
    hits_ground: bool = True
    bonly: bool = False        # targets buildings only (Giant, Hog Rider, Balloon ...)
    splash: float = 0.0        # splash radius, tiles
    deploy_s: float = 1.0
    building: bool = False
    lifetime: Optional[float] = None
    death_spawn: Optional[str] = None      # character name
    death_spawn_n: int = 0
    death_dmg: float = 0.0
    death_r: float = 0.0
    death_value: float = SPAWN_TOKEN_VALUE  # value of each death-spawned body
    jumps_river: bool = False              # Hog Rider / Royal Hogs / Ram Rider jump the river anywhere
    spawn_char: Optional[str] = None       # periodic spawner (Tombstone, Witch, huts)
    spawn_n: int = 0
    spawn_pause: float = 0.0
    spawn_start: float = 0.0
    ramp: bool = False                     # Inferno Tower style damage ramp
    stun_s: float = 0.0                    # a hit freezes the target this long (Ice Spirit)
    value: float = 0.0                     # elixir value of ONE body (cost / bodies of the card)
    generic: bool = False
    # round 19 (data/card_facts.json 'sim' blocks): mechanics the 2023 tables did not carry
    kamikaze: bool = False                 # spent on its first hit (Battle Ram, spirits, Wall Breakers, Suspicious Bush)
    charge_dmg: float = 0.0                # first hit after walking charge_after tiles (Prince, Dark Prince, Bandit, Ram Rider, Mega Knight jump)
    charge_after: float = 0.0
    spawn_dmg: float = 0.0                 # area damage when it lands (Mega Knight)
    spawn_r: float = 0.0
    death_unit: Optional["UnitSpec"] = None   # explicit death spawn (Goblin Brawler, Bush Goblins) when the raw character is missing / stale
    elixir_every: float = 0.0              # Elixir Collector


@dataclass
class SpellSpec:
    card: str
    level: int
    dmg: float                 # total damage per cast to troops
    radius: float              # tiles
    tower_frac: float          # share of dmg dealt to crown towers
    speed: Optional[float]     # projectile tiles / s from the king tower (None: fixed delay)
    delay: float               # fixed delay when speed is None
    hits_air: bool = True
    hits_ground: bool = True
    stun_s: float = 0.0
    spawn: Optional[str] = None             # Goblin Barrel: character spawned at the impact
    spawn_n: int = 0
    duration: float = 0.0                   # damage over time (Poison): dmg spread over duration
    max_targets: int = 0                    # Lightning / Vines: only the N highest-hp enemies in the circle (0 = all)
    pull: float = 0.0                       # Tornado: troops in the circle are dragged this far toward its centre
    rage_s: float = 0.0                     # Rage: our troops in the circle move / attack rage_mult faster for rage_s
    rage_mult: float = 1.0
    clone: bool = False                     # Clone: our troops in the circle are duplicated with 1 hp per body
    building_mult: float = 1.0              # Earthquake: x this against buildings (not crown towers)
    spawn_over: float = 0.0                 # Graveyard: spawn_n bodies spread over this many seconds
    split_by_targets: bool = False          # Void: damage per target falls with the number of targets (1 / 2-4 / 5+)


@dataclass
class CardSpec:
    name: str
    cost: float
    kind: str                  # troop | building | spell
    units: list = field(default_factory=list)     # [(UnitSpec, count)]
    spell: Optional[SpellSpec] = None
    level: int = 1
    anywhere: bool = False                        # Miner / Goblin Drill: deployable anywhere on the arena

    @property
    def bodies(self) -> int:
        return sum(n for _, n in self.units)

    @property
    def is_wincon(self) -> bool:
        return any(u.bonly for u, _ in self.units)


_DOC: dict = {}


def _norm(name) -> str:
    return re.sub(r"[^a-z0-9]", "", str(name or "").lower())


def _load() -> dict:
    if _DOC:
        return _DOC
    cards = json.loads((DATA / "cards_all.json").read_text(encoding="utf-8"))["cards"]
    _DOC["cards"] = {_norm(c["name"]): c for c in cards}
    micro = json.loads((DATA / "micro_rules.json").read_text(encoding="utf-8"))
    _DOC["micro"] = {_norm(k): v for k, v in micro["cards"].items()}
    _DOC["micro_spells"] = {_norm(k): v for k, v in micro["spells"].items()}
    _DOC["towers"] = micro["towers"]
    _DOC["elixir"] = micro["elixir"]
    raw = {}
    for f in ("cards_stats_characters", "cards_stats_building"):
        p = DATA / "raw" / "crapi_micro" / f"{f}.json"
        try:
            for c in json.loads(p.read_text(encoding="utf-8")):
                raw.setdefault(c["name"], c)
        except (OSError, ValueError):
            pass
    _DOC["raw"] = raw
    try:
        sp = json.loads((DATA / "raw" / "crapi_micro" / "cards_stats_spell.json").read_text(encoding="utf-8"))
        _DOC["raw_spell"] = {_norm(c.get("name_en") or c["name"]): c for c in sp}
    except (OSError, ValueError):
        _DOC["raw_spell"] = {}
    try:
        _DOC["facts"] = json.loads((DATA / "card_facts.json").read_text(encoding="utf-8")).get("cards") or {}
    except (OSError, ValueError):
        _DOC["facts"] = {}
    _DOC["facts_n"] = {_norm(k): v for k, v in _DOC["facts"].items()}
    try:
        _DOC["levels"] = json.loads((DATA / "account_levels.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        _DOC["levels"] = {"levels": {}, "enemy_level_default": DEFAULT_ENEMY_LEVEL}
    return _DOC


def our_levels() -> dict:
    return dict(_load()["levels"].get("levels") or {})


def enemy_default_level() -> int:
    return int(_load()["levels"].get("enemy_level_default") or DEFAULT_ENEMY_LEVEL)


def facts(name: Optional[str]) -> Optional[dict]:
    """Round 19: the card's row in data/card_facts.json (level 11 numbers, role tags, sources, the simulator's 'sim' block) or None."""
    if not name:
        return None
    return _load()["facts_n"].get(_norm(name))


def card_record(name: str) -> Optional[dict]:
    d = _load()["cards"]
    n = _norm(name)
    if n in d:
        return d[n]
    alt = n[:-1] if n.endswith("s") else n + "s"
    if alt in d:
        return d[alt]
    f = _load()["facts_n"].get(n)
    if f is not None and f.get("cost") is not None:      # round 19: a card the 2023 tables lack (Berserker, Little Prince, Void ...)
        return {"name": f["name"], "elixir": f["cost"], "type": "building" if f["type"] == "building" else ("spell" if f["type"] == "spell" else "troop"),
                "rarity": f.get("rarity") or "common", "units": [], "spell": None, "_facts": True}
    return None


def first_level(rec: dict) -> int:
    return int(rec.get("first_level") or RARITY_FIRST.get(str(rec.get("rarity", "common")).lower(), 1))


def _lv(table, level):
    if not table:
        return None
    v = table.get(str(int(level)))
    if v is None:                       # level outside the table: nearest level present
        ks = sorted(int(k) for k in table)
        if not ks:
            return None
        k = min(ks, key=lambda x: abs(x - level))
        v = table[str(k)] * (1.1 ** (level - k))          # ASSUMPTION: ~10 % per level outside the table
    return float(v)


def _raw_lv(c: dict, key: str, level: int) -> Optional[float]:
    arr = c.get(key)
    if not arr:
        return None
    first = RARITY_FIRST.get(str(c.get("rarity", "common")).lower(), 1)
    i = int(level) - first
    i = max(0, min(len(arr) - 1, i))
    return float(arr[i])


def _raw_unit(char: str, level: int, card: str, value: float) -> Optional[UnitSpec]:
    """A character that only the raw RoyaleAPI files describe (spawned / death-spawned units)."""
    c = _load()["raw"].get(char)
    if c is None:
        return None
    hp = _raw_lv(c, "hitpoints_per_level", level) or float(c.get("hitpoints") or 0)
    dmg = _raw_lv(c, "damage_per_level", level) or float(c.get("damage") or 0)
    if not dmg and c.get("projectile"):
        # ranged spawned unit: its damage sits on the projectile (not loaded); ASSUMPTION: a small ranged unit hits for hp / 2
        dmg = hp * 0.5
    flying = bool(c.get("flying_height"))
    return UnitSpec(card=card, char=char, level=level, hp=hp, dmg=dmg, hit_s=(c.get("hit_speed") or 1000) / 1000.0,
                    first_s=(c.get("load_time") or 500) / 1000.0, speed=(c.get("speed") or 0) / 60.0, rng=(c.get("range") or 500) / 1000.0,
                    sight=(c.get("sight_range") or 5500) / 1000.0, radius=(c.get("collision_radius") or 500) / 1000.0, flying=flying,
                    hits_air=bool(c.get("attacks_air")), hits_ground=bool(c.get("attacks_ground", True)),
                    bonly=bool(c.get("target_only_buildings")), splash=(c.get("area_damage_radius") or 0) / 1000.0,
                    deploy_s=(c.get("deploy_time") or 1000) / 1000.0, death_dmg=float(c.get("death_damage") or 0),
                    death_r=(c.get("death_damage_radius") or 0) / 1000.0, value=value)


_CACHE: dict = {}


def card_spec(name: str, level: Optional[int] = None) -> Optional[CardSpec]:
    """CardSpec for `name` at `level` (clamped to the card's first level); None for a card with no usable data."""
    rec = card_record(name)
    if rec is None:
        return None
    lvl = max(first_level(rec), int(level if level is not None else enemy_default_level()))
    key = (rec["name"], lvl)
    if key in _CACHE:
        return _CACHE[key]
    spec = _build_facts(rec, lvl)
    _CACHE[key] = spec
    return spec


def _scale(lvl: int) -> float:
    return 1.1 ** (int(lvl) - 11)          # ASSUMPTION for facts-only numbers: ~10 % per level from level 11 (the tables grow 8-10 %)


def _unit_from_block(b: dict, card: str, lvl: int, value: float, building: bool = False, k: Optional[float] = None) -> UnitSpec:
    k = _scale(lvl) if k is None else k
    hp = float(b.get("hp") or 1.0) * k + float(b.get("shield") or 0.0) * k
    bld = bool(building or b.get("building"))
    return UnitSpec(card=card, char=b.get("char") or card, level=lvl, hp=hp, dmg=float(b.get("dmg") or 0.0) * k, hit_s=float(b.get("hit_s") or 1.0),
                    first_s=float(b.get("first_s") or 0.5), speed=0.0 if bld else float(b.get("speed") or 1.0),
                    rng=float(b.get("rng") or (0.0 if bld else 1.0)), sight=float(b.get("sight") or max(5.5, float(b.get("rng") or 1.0))),
                    radius=float(b.get("radius") or 0.5), flying=bool(b.get("flying")), hits_air=bool(b.get("hits_air")),
                    hits_ground=bool(b.get("hits_ground", True)), bonly=bool(b.get("bonly")), splash=float(b.get("splash") or 0.0),
                    deploy_s=float(b.get("deploy_s") or 1.0), building=bld, lifetime=b.get("lifetime"),
                    death_dmg=float(b.get("death_dmg") or 0.0) * k, death_r=float(b.get("death_r") or 0.0), jumps_river=bool(b.get("jumps_river")),
                    spawn_char=b.get("spawn_char"), spawn_n=int(b.get("spawn_n") or 0), spawn_pause=float(b.get("spawn_pause") or 0.0),
                    spawn_start=float(b.get("spawn_start") or 0.0), ramp=bool(b.get("ramp")), stun_s=float(b.get("stun_s") or 0.0), value=value,
                    kamikaze=bool(b.get("kamikaze")), charge_dmg=float(b.get("charge_dmg") or 0.0) * k, charge_after=float(b.get("charge_after") or 0.0),
                    spawn_dmg=float(b.get("spawn_dmg") or 0.0) * k, spawn_r=float(b.get("spawn_r") or 0.0), elixir_every=float(b.get("elixir_every") or 0.0))


def _death_unit(u: UnitSpec, du: dict, card: str, lvl: int, cost: float, k: float) -> None:
    n = max(1, int(du.get("count") or 1))
    u.death_unit = _unit_from_block(du, card, lvl, cost * DEATH_SPAWN_SHARE / n, k=k)
    u.death_spawn = du.get("char")
    u.death_spawn_n = n
    u.death_value = cost * DEATH_SPAWN_SHARE / n


def _build_facts(rec: dict, lvl: int) -> Optional[CardSpec]:
    """The 2023-table spec with data/card_facts.json's 'sim' block applied: 'replace' / facts-only cards are built from the block, 'patch'
    overrides fields of the first unit (level-11 numbers rescaled to `lvl` by the table's own level ratio), 'extra_units' adds squads,
    'spell' overrides the spell's numbers. A card neither source can build returns None (the planner never plays it, e.g. Mirror)."""
    f = facts(rec["name"]) or {}
    sim = f.get("sim") or {}
    cost = float(f.get("cost") or rec.get("elixir") or 3)
    if rec.get("_facts") or sim.get("replace") or (sim.get("units") and not rec.get("units") and rec.get("type") != "spell"):
        if f.get("type") == "spell":
            sp = sim.get("spell")
            if not sp:
                return None
            return CardSpec(name=f["name"], cost=cost, kind="spell", level=lvl, spell=_spell_block(f["name"], lvl, sp, _scale(lvl)),
                            anywhere=True)
        blocks = sim.get("units") or []
        if not blocks:
            return None
        bodies = sum(int(b.get("count") or 1) for b in blocks) or 1
        share = (1.0 - DEATH_SPAWN_SHARE) if any(b.get("death_unit") for b in blocks) else 1.0
        kind = sim.get("kind") or ("building" if f.get("type") == "building" else "troop")
        units = []
        k = _scale(lvl)
        for b in blocks:
            us = _unit_from_block(b, f["name"], lvl, cost * share / bodies, building=kind == "building", k=k)
            if b.get("death_unit"):
                _death_unit(us, b["death_unit"], f["name"], lvl, cost, k)
            units.append((us, int(b.get("count") or 1)))
        return CardSpec(name=f["name"], cost=cost, kind=kind, units=units, level=lvl, anywhere=bool(f.get("anywhere")))
    spec = _build(rec, lvl)
    if spec is None:
        return None
    spec.cost = cost
    spec.anywhere = bool(f.get("anywhere"))
    if spec.kind == "spell":
        if sim.get("spell"):
            spec.spell = _spell_block(spec.name, lvl, sim["spell"], _scale(lvl), base=spec.spell)
        return spec
    pt = sim.get("patch") or {}
    if pt and spec.units:
        u0, n0 = spec.units[0]
        u = UnitSpec(**{**u0.__dict__})
        rec_u = (rec.get("units") or [{}])[0]
        t11 = _lv(rec_u.get("hp"), 11) if rec_u.get("hp") else None
        tl = _lv(rec_u.get("hp"), lvl) if rec_u.get("hp") else None
        ratio = (tl / t11) if (t11 and tl) else _scale(lvl)
        for fld in ("hp", "dmg", "charge_dmg", "spawn_dmg", "death_dmg"):
            if fld in pt:
                setattr(u, fld, float(pt[fld]) * ratio)
        if "shield" in pt:
            u.hp += float(pt["shield"]) * ratio
        for fld in ("lifetime", "spawn_pause", "spawn_start", "splash", "charge_after", "spawn_r", "stun_s", "death_r", "hit_s", "rng"):
            if fld in pt:
                setattr(u, fld, float(pt[fld]))
        for fld in ("kamikaze", "ramp", "jumps_river"):
            if fld in pt:
                setattr(u, fld, bool(pt[fld]))
        if "spawn_char" in pt:
            u.spawn_char = pt["spawn_char"]
        if "spawn_n" in pt:
            u.spawn_n = int(pt["spawn_n"])
        if "death_n" in pt:
            u.death_spawn_n = int(pt["death_n"])
        if pt.get("death_unit"):
            _death_unit(u, pt["death_unit"], spec.name, lvl, cost, ratio)
        n = int(pt.get("count") or n0)
        if n != n0:
            u.value = u0.value * n0 / n
        spec.units[0] = (u, n)
    for b in sim.get("extra_units") or []:
        us = _unit_from_block(b, spec.name, lvl, SPAWN_TOKEN_VALUE)
        if b.get("riders") and spec.units:
            us.speed = spec.units[0][0].speed
        spec.units.append((us, int(b.get("count") or 1)))
    return spec


def _spell_block(name: str, lvl: int, sp: dict, k: float, base: Optional[SpellSpec] = None) -> SpellSpec:
    out = base if base is not None else SpellSpec(card=name, level=lvl, dmg=0.0, radius=2.5, tower_frac=0.3, speed=None, delay=_spell_delay(name))
    if "dmg" in sp:
        out.dmg = float(sp["dmg"]) * k
    if "radius" in sp:
        out.radius = float(sp["radius"])
    for fld in ("tower_frac", "duration", "pull", "rage_s", "rage_mult", "building_mult", "spawn_over", "stun_s"):
        if fld in sp:
            setattr(out, fld, float(sp[fld]))
    if "delay" in sp:
        out.delay, out.speed = float(sp["delay"]), None
    for fld in ("hits_air", "hits_ground", "clone", "split_by_targets"):
        if fld in sp:
            setattr(out, fld, bool(sp[fld]))
    if "max_targets" in sp:
        out.max_targets = int(sp["max_targets"])
    if "spawn" in sp:
        out.spawn, out.spawn_n = sp["spawn"], int(sp.get("spawn_n") or 1)
    return out


def _build(rec: dict, lvl: int) -> Optional[CardSpec]:
    name, cost = rec["name"], float(rec["elixir"] or 3)
    D = _load()
    if rec["type"] == "spell":
        return CardSpec(name=name, cost=cost, kind="spell", spell=_spell(rec, lvl), level=lvl)
    m = D["micro"].get(_norm(name), {})
    units = []
    bodies = sum(int(u.get("count") or 1) for u in rec["units"]) or 1
    if name == "Goblins":
        bodies = 3
    has_death = any(u.get("death_spawn") for u in rec["units"])
    own_share = (1.0 - DEATH_SPAWN_SHARE) if has_death else 1.0
    for u in rec["units"]:
        n = int(u.get("count") or 1)
        hp = _lv(u.get("hp"), lvl)
        dmg = _lv(u.get("damage"), lvl)
        raw = D["raw"].get(u.get("character") or "", {})
        if name == "Goblins":           # data hole: cards_all holds a GoblinDummy (see cardstats._patch_goblins)
            raw = D["raw"].get("Goblin", {})
            n = 3
            hp = _raw_lv(raw, "hitpoints_per_level", lvl) or hp
            dmg = _raw_lv(raw, "damage_per_level", lvl)
        if hp is None:
            hp = _raw_lv(raw, "hitpoints_per_level", lvl) if raw else None
        if dmg is None:
            dmg = _raw_lv(raw, "damage_per_level", lvl) if raw else None
        if hp is None:
            continue
        building = rec["type"] == "building"
        speed = float(m.get("speed_tiles_per_s") or ((u.get("speed") or 0) / 60.0))
        if name == "Goblins":
            speed = 2.0
        rng = float(u.get("range_tiles") or m.get("range_tiles") or (raw.get("range") or 500) / 1000.0)
        sight = float(m.get("sight_range_tiles") or (raw.get("sight_range") or 5500) / 1000.0)
        if building and not dmg:
            sight = rng = 0.0
        hit_s = float(u.get("hit_speed_s") or m.get("hit_speed_s") or (raw.get("hit_speed") or 1000) / 1000.0)
        first_s = float(m.get("first_attack_delay_s") or (raw.get("load_time") or 500) / 1000.0)
        if first_s >= hit_s * 1.5:
            first_s = min(first_s, hit_s)
        spec = UnitSpec(card=name, char=u.get("character") or name, level=lvl, hp=float(hp), dmg=float(dmg or 0.0), hit_s=hit_s,
                        first_s=first_s, speed=0.0 if building else speed, rng=rng, sight=max(sight, rng),
                        radius=float(m.get("collision_radius_tiles") or (raw.get("collision_radius") or 500) / 1000.0),
                        flying=bool(u.get("flying")), hits_air=bool(u.get("air")), hits_ground=bool(u.get("ground", True)),
                        bonly=bool(u.get("buildings_only")), splash=float(u.get("splash_radius_tiles") or 0.0),
                        deploy_s=float(m.get("deploy_time_s") or u.get("deploy_time_s") or 1.0), building=building,
                        lifetime=float(u["life_time_s"]) if u.get("life_time_s") else None,
                        value=cost * own_share / bodies)
        if name == "Princess":              # data: range 9 with a 2.0 splash projectile; damage from the projectile table
            spec.splash = 2.0
            spec.dmg = spec.dmg or 140.0 * (1.1 ** (lvl - 9))
        if name == "Ice Spirit":
            spec.stun_s, spec.splash = 1.2, 1.5
        if name == "Inferno Tower":
            spec.ramp = True
        # death spawn / death damage
        ds = u.get("death_spawn") or raw.get("death_spawn_character")
        if ds:
            spec.death_spawn = ds
            spec.death_spawn_n = int(u.get("death_spawn_count") or raw.get("death_spawn_count") or 1)
        if u.get("death_damage"):
            spec.death_dmg = float(_raw_lv(raw, "death_damage_per_level", lvl) or u["death_damage"])
            spec.death_r = (raw.get("death_damage_radius") or 2000) / 1000.0
        # periodic spawns (Tombstone, huts, Witch)
        if raw.get("spawn_character") and raw.get("spawn_pause_time"):
            spec.spawn_char = raw["spawn_character"]
            spec.spawn_n = int(raw.get("spawn_number") or 1)
            spec.spawn_pause = raw["spawn_pause_time"] / 1000.0
            spec.spawn_start = (raw.get("spawn_start_time") or 0) / 1000.0 or (1.0 if building else spec.spawn_pause)
        if spec.death_spawn and spec.death_spawn_n:
            spec.death_value = cost * DEATH_SPAWN_SHARE / (spec.death_spawn_n * max(1, n))
        if name in ("Hog Rider", "Royal Hogs", "Ram Rider"):
            spec.jumps_river = True
        units.append((spec, n))
    if not units:
        return None
    return CardSpec(name=name, cost=cost, kind="building" if rec["type"] == "building" else "troop", units=units, level=lvl)


def _spell(rec: dict, lvl: int) -> SpellSpec:
    name = rec["name"]
    D = _load()
    sp = rec.get("spell") or {}
    ms = D["micro_spells"].get(_norm(name), {})
    dmg = _lv(sp.get("damage"), lvl) or 0.0
    dmg *= SPELL_WAVES.get(name, 1)
    pct = sp.get("crown_tower_damage_percent")
    tower_frac = 1.0 + (pct / 100.0) if isinstance(pct, (int, float)) else 0.3
    radius = spell_radius(name, float(sp.get("radius_tiles") or ms.get("radius_tiles_dataset") or 2.5))
    speed = ms.get("projectile_speed_tiles_per_s")
    out = SpellSpec(card=name, level=lvl, dmg=float(dmg), radius=radius, tower_frac=tower_frac, speed=float(speed) if speed else None,
                    delay=_spell_delay(name), hits_air=bool(sp.get("hits_air", True)), hits_ground=bool(sp.get("hits_ground", True)))
    if name == "Zap":
        out.stun_s = 0.5
    if name == "Goblin Barrel":
        out.spawn, out.spawn_n, out.dmg, out.radius = "Goblin", GOBLIN_BARREL_N, 0.0, 1.5
    if name == "Poison":
        out.duration = 8.0
        out.dmg = 57.0 * 8 * (1.1 ** (lvl - 6))           # buff dps 57 at Epic level 6 (raw), 8 s
    if name == "The Log":
        out.dmg = out.dmg or 240.0 * (1.1 ** (lvl - 9))   # ASSUMPTION: Log damage ~240 at level 9 (not in the 2023 table)
        out.hits_air = False
    return out


def spell_radius(name: str, default: float) -> float:
    """advise.spell_radius_t (cardlogic profile: Arrows 3.5, Fireball 2.5 ...) when advise imports, else the data radius."""
    try:
        import advise  # noqa: WPS433 - lazy: the arena itself runs without the advisor
        return float(advise.spell_radius_t(name))
    except Exception:       # noqa: BLE001
        return float(default)


def _spell_delay(name: str) -> float:
    try:
        import cardlogic
        return float(cardlogic.TRAVEL_S.get(name, cardlogic.DEFAULT_TRAVEL_S))
    except Exception:       # noqa: BLE001
        return 0.8


# 2026-12-03: an attacker the recorder cannot name is NOT a small unit. Logged windows with one untyped ground unit alone on our half lost
# 207 hp in 6 s (465 once it stood at row >= 21), as much as a typed Giant (252) or Mini P.E.K.K.A (279) and more than Goblins (163); the old
# 'medium' default (650 hp, 110 dps) predicted 141 / 201. The unnamed ones are mostly cards the recogniser has no class for (P.E.K.K.A,
# Prince, Elixir Golem, Goblin Giant, Barbarians ...). Medium / no class: a Knight's body with a harder hit, worth 4 elixir.
GENERIC_HP = {"light": 200.0, "medium": 900.0, "heavy": 1800.0}
GENERIC_DPS = {"light": 70.0, "medium": 150.0, "heavy": 140.0}
GENERIC_VALUE = {"light": 2.0, "medium": 4.0, "heavy": 5.0}


def generic_unit(coarse: Optional[dict], card: str = "?", value: Optional[float] = None) -> UnitSpec:
    """A unit whose type the recorder could not read, built from its coarse class (air/ground, speed, range, hp class, archetype).
    Every number here is an ASSUMPTION: the median low-level card of that class (light ~ Goblins/Archers, medium ~ Musketeer/Valkyrie,
    heavy ~ Giant/Mini P.E.K.K.A). Value: light 2, medium 3.5, heavy 5 elixir."""
    c = coarse or {}
    hpc = c.get("hp_class") or "medium"
    hp = GENERIC_HP.get(hpc, GENERIC_HP["medium"])
    dps = GENERIC_DPS.get(hpc, GENERIC_DPS["medium"])
    spd = {"slow": 0.75, "medium": 1.0, "fast": 1.5, "very_fast": 2.0, "stationary": 0.0}.get(c.get("speed") or "medium", 1.0)
    ranged = c.get("range") == "ranged" or c.get("archetype") == "ranged_unit"
    flying = c.get("air_ground") == "air"
    building = c.get("archetype") == "building" or spd == 0.0
    tank = c.get("archetype") in ("tank", "win_condition") or (hpc == "heavy" and not ranged)
    val = value if value is not None else GENERIC_VALUE.get(hpc, GENERIC_VALUE["medium"])
    return UnitSpec(card=card, char="generic", level=0, hp=hp, dmg=dps, hit_s=1.0, first_s=0.5, speed=spd, rng=5.0 if ranged else 1.0,
                    sight=5.5, radius=0.5, flying=flying, hits_air=ranged or flying, hits_ground=True,
                    bonly=bool(tank and c.get("archetype") == "win_condition"), building=building, value=val, generic=True,
                    lifetime=30.0 if building else None)


def unit_by_char(char: str, level: int, card: str = "", value: float = SPAWN_TOKEN_VALUE) -> Optional[UnitSpec]:
    """A spawned character (death spawn / periodic spawn / Goblin Barrel)."""
    key = ("char", char, level, round(value, 3))
    if key in _CACHE:
        return _CACHE[key]
    if char == "Goblin":
        cs = card_spec("Goblins", level)
        u = None
        if cs:
            u = UnitSpec(**{**cs.units[0][0].__dict__})
            u.value = value
    else:
        u = _raw_unit(char, level, card or char, value)
    _CACHE[key] = u
    return u


def tower_stats(princess_hp: float) -> dict:
    """Princess / king tower combat numbers for a princess tower with `princess_hp` full hit points. The tower's damage is scaled from
    its hit points (both tables grow ~ 8-10 % per level): 50 damage at 1400 hp (TowerPrincessProjectile level 1). ASSUMPTION."""
    T = _load()["towers"]
    scale = max(0.5, princess_hp / 1400.0)
    return {"princess_range": float(T["princess"]["range_tiles"]), "princess_hit_s": float(T["princess"]["hit_speed_s"]),
            "king_range": float(T["king"]["range_tiles"]), "king_hit_s": float(T["king"]["hit_speed_s"]),
            "king_wake_s": 1.0, "dmg": 50.0 * scale}


def elixir_rules() -> dict:
    return dict(_load()["elixir"])


def cost(name: Optional[str]) -> Optional[float]:
    rec = card_record(name) if name else None
    return float(rec["elixir"]) if rec else None


def is_spell(name: Optional[str]) -> bool:
    rec = card_record(name) if name else None
    return bool(rec and rec["type"] == "spell")


def known(name: Optional[str]) -> bool:
    return bool(name) and card_spec(name) is not None


def total_hp(cs: CardSpec) -> float:
    return sum(u.hp * n for u, n in cs.units)


def total_dps(cs: CardSpec) -> float:
    return sum((u.dmg / max(0.1, u.hit_s)) * n for u, n in cs.units)


__all__ = ["UnitSpec", "SpellSpec", "CardSpec", "card_spec", "unit_by_char", "generic_unit", "tower_stats", "elixir_rules", "our_levels",
           "enemy_default_level", "cost", "is_spell", "known", "total_hp", "total_dps", "math"]
