"""Card/unit statistics and a conservative trade calculator (standard library only).

Data: data/cards_all.json, built by data/build_cards_all.py from
https://github.com/RoyaleAPI/cr-api-data (docs/json/*), last upstream commit 2023-10-18.
That is OLD: balance changes and every card released after Oct 2023 are missing or
may differ.  Elixir costs were cross-checked against values read off the live game
screen (see "observed_cost_check" in the dataset).  Hitpoints/damage are NOT verified
against the live game.

Rules of this module: only fields present in the dataset are used; a missing field
(unknown card, level outside the dataset, no damage value, e.g. Goblin Cage) yields
None, never a guess.  Per-unit values are for ONE unit of a card; "group" values
multiply by the number of units the card spawns.  Level = the in-game card level
(a Rare card starts at level 3, Epic 6, Legendary 9, Champion 11).
"""
import json
import re
from pathlib import Path

DATA_PATH = Path(__file__).resolve().parent.parent / "data" / "cards_all.json"
_CACHE = {}


def load(path=None):
    """Return the dataset dict (cached).  Pass a path to load another file."""
    key = str(path or DATA_PATH)
    if key not in _CACHE:
        with open(path or DATA_PATH, encoding="utf-8") as f:
            doc = json.load(f)
        _patch_goblins(doc)
        doc["_index"] = {_norm(c["name"]): c for c in doc["cards"]}
        _CACHE[key] = doc
    return _CACHE[key]


_GOBLIN_DMG = [47, 51, 56, 62, 68, 75, 82, 90, 99, 109, 120, 132, 145, 159, 174, 192, 211, 232, 256]


def _patch_goblins(doc):
    """Round 7 data-hole fix. data/cards_all.json holds the Goblins card as ONE 'GoblinDummy' (count 1, no damage, no hit speed, no speed): the build
    script took the placeholder character. The real troop is the 'Goblin' character of data/raw/crapi_micro/cards_stats_characters.json (same hit
    points per level, damage_per_level above, hit speed 1100 ms, speed 120, 3 per card; data/micro_rules.json 'Goblins' also says count 3, 1.1 s).
    Without it time_to_kill treated a Goblins group as one 105-hp unit and Goblins could not be a legal attacker (None)."""
    for c in doc["cards"]:
        if c.get("name") == "Goblins" and c.get("units") and c["units"][0].get("damage") is None:
            u = c["units"][0]
            u.update({"character": "Goblin", "count": 3, "damage": {str(i + 1): d for i, d in enumerate(_GOBLIN_DMG)}, "hit_speed_s": 1.1, "speed": 120})


def _norm(name):
    return re.sub(r"[^a-z0-9]", "", str(name).lower())


def card(name):
    """Card record for a name (case/punctuation-insensitive), or None."""
    idx = load()["_index"]
    n = _norm(name)
    if n in idx:
        return idx[n]
    # tolerate singular/plural ("Archer" for "Archers") only if unambiguous
    alt = n[:-1] if n.endswith("s") else n + "s"
    return idx.get(alt)


def cost(name):
    c = card(name)
    return None if c is None else c["elixir"]


def _lv(table, level):
    if not table or level is None:
        return None
    return table.get(str(int(level)))


def _unit(c):
    return c["units"][0] if c and c["units"] else None


def count(name):
    u = _unit(card(name))
    return None if u is None else u["count"]


def hp(name, level):
    """Hitpoints of ONE unit of the card at this level (None if unknown)."""
    u = _unit(card(name))
    return None if u is None else _lv(u["hp"], level)


def damage(name, level):
    """Damage per hit of one unit (or the spell's damage), None if unknown."""
    c = card(name)
    if c is None:
        return None
    if c["spell"] is not None:
        return _lv(c["spell"]["damage"], level)
    u = _unit(c)
    return None if u is None else _lv(u["damage"], level)


def dps(name, level):
    """Damage per second of ONE unit = damage / hit_speed (None if unknown).

    Uses the source hit_speed as the whole attack cycle; ignores first-hit load time."""
    c = card(name)
    u = _unit(c)
    if u is None or not u.get("hit_speed_s"):
        return None
    d = _lv(u["damage"], level)
    return None if d is None else d / u["hit_speed_s"]


def group_hp(name, level):
    h, n = hp(name, level), count(name)
    return None if h is None or n is None else h * n


def group_dps(name, level):
    d, n = dps(name, level), count(name)
    return None if d is None or n is None else d * n


def targets_air(name):
    """True/False from the dataset (spells: hits_air); None if unknown card."""
    c = card(name)
    if c is None:
        return None
    if c["spell"] is not None:
        return c["spell"]["hits_air"]
    u = _unit(c)
    return None if u is None else u["air"]


def targets_ground(name):
    c = card(name)
    if c is None:
        return None
    if c["spell"] is not None:
        return c["spell"]["hits_ground"]
    u = _unit(c)
    return None if u is None else u["ground"]


def targets_buildings_only(name):
    """True if the unit only attacks buildings (Giant, Hog Rider...)."""
    u = _unit(card(name))
    return None if u is None else u["buildings_only"]


def is_building(name):
    c = card(name)
    return None if c is None else c["type"] == "building"


def is_flying(name):
    u = _unit(card(name))
    return None if u is None else u["flying"]


def is_splash(name):
    """True if the card has an area-damage radius in the data, False if the data
    has none for a unit; spells are area by nature (True when a radius exists)."""
    c = card(name)
    if c is None:
        return None
    if c["spell"] is not None:
        return c["spell"]["radius_tiles"] is not None
    u = _unit(c)
    return None if u is None else u["splash_radius_tiles"] is not None


def can_hit(attacker, defender):
    """Can the attacker's units damage the defender's units?  True/False, or None
    if either card is unknown or the attacker has no damage data."""
    a, d = card(attacker), card(defender)
    if a is None or d is None:
        return None
    du = _unit(d)
    if du is None:
        return None  # defender is a spell
    if a["spell"] is not None:
        s = a["spell"]
        if s["damage"] is None:
            return None
        return bool(s["hits_air"] if du["flying"] else s["hits_ground"])
    au = _unit(a)
    if au is None or au["damage"] is None:
        return None
    if du["flying"]:
        return au["air"]
    if au["buildings_only"] and d["type"] != "building":
        return False
    return au["ground"]


def _simulate(a_hp, a_dps, d_hp, d_dps, dt=0.05, limit=120.0):
    """Two groups, units attack the first living enemy unit, continuous damage.
    Returns (t_all_defenders_dead or None, fraction of attacker hp left,
    fraction of defender hp left)."""
    a, d = list(a_hp), list(d_hp)
    a_tot, d_tot = sum(a), sum(d)
    t = 0.0
    while t < limit and sum(a) > 0 and sum(d) > 0:
        na = sum(1 for x in a if x > 0)
        nd = sum(1 for x in d if x > 0)
        dmg_to_d, dmg_to_a = na * a_dps * dt, nd * d_dps * dt
        for arr, dmg in ((d, dmg_to_d), (a, dmg_to_a)):
            while dmg > 0 and any(x > 0 for x in arr):
                i = next(i for i, x in enumerate(arr) if x > 0)
                take = min(arr[i], dmg)
                arr[i] -= take
                dmg -= take
        t += dt
    t_kill = t if sum(d) <= 0 else None
    return t_kill, sum(a) / a_tot, sum(d) / d_tot


def time_to_kill(attacker, defender, level_a, level_d):
    """Seconds for the attacker group to destroy the defender group (None if it
    cannot, or any needed field is missing).  Assumptions: every attacker unit
    attacks from t=0 with no travel/deploy time, focus-fires the first living
    defender, splash ignored (conservative), defender does not fight back."""
    if can_hit(attacker, defender) is not True:
        return None
    ad, dh = dps(attacker, level_a), hp(defender, level_d)
    n_a, n_d = count(attacker), count(defender)
    if None in (ad, dh, n_a, n_d):
        return None
    t, _, _ = _simulate([1e18] * n_a, ad, [dh] * n_d, 0.0)
    return t


def elixir_efficiency(ours, theirs, level_ours, level_theirs):
    """Conservative single-target trade estimate of OUR card vs THEIR card.

    Returns a dict, or None if a needed field is missing:
      value_per_elixir = (their elixir * fraction of their hp we destroy) / our elixir
      we_win, seconds, our_hp_left, their_hp_left, assumptions
    Assumptions (all optimistic/pessimistic choices are listed here): 1v1 in an empty
    arena, both groups start fighting at once (no travel, range, deploy time, tower
    support, pushback), focus fire on the first living enemy unit, continuous damage
    = damage/hit_speed, splash and spawn-on-death ignored, spells hit every enemy
    unit in one cast (optimistic for spread-out groups) and not buildings' towers.
    If they cannot hit us at all we simply take no damage.  Not verified in a match."""
    a, t = card(ours), card(theirs)
    if a is None or t is None or a["elixir"] is None or t["elixir"] is None:
        return None
    assumptions = "1v1, instant engagement, focus fire, no splash/range/travel/tower, data from 2023-10"
    if can_hit(ours, theirs) is not True:
        return None if can_hit(ours, theirs) is None else {
            "value_per_elixir": 0.0, "we_win": False, "seconds": None, "our_hp_left": 1.0,
            "their_hp_left": 1.0, "assumptions": assumptions, "reason": "cannot target it"}
    if a["spell"] is not None:
        d = damage(ours, level_ours)
        h = hp(theirs, level_theirs)
        if d is None or h is None:
            return None
        # a spell that does not kill leaves the units damaged: count hp destroyed
        frac = 1.0 if d >= h else d / h
        return {"value_per_elixir": t["elixir"] * frac / a["elixir"], "we_win": d >= h,
                "seconds": 0.0, "our_hp_left": 1.0, "their_hp_left": 1.0 - frac,
                "assumptions": assumptions + "; spell hits all units once"}
    ad, ah = dps(ours, level_ours), hp(ours, level_ours)
    n_a, n_t = count(ours), count(theirs)
    th = hp(theirs, level_theirs)
    if None in (ad, ah, n_a, n_t, th):
        return None
    their_can = can_hit(theirs, ours)
    td = dps(theirs, level_theirs) if their_can else 0.0
    if their_can is None or td is None:
        return None
    t_kill, a_left, t_left = _simulate([ah] * n_a, ad, [th] * n_t, td)
    value = t["elixir"] * (1.0 - t_left) / a["elixir"]
    return {"value_per_elixir": value, "we_win": t_kill is not None, "seconds": t_kill,
            "our_hp_left": a_left, "their_hp_left": t_left, "assumptions": assumptions}


def _level_for(name, levels, default_level, enemy=False):
    if isinstance(levels, int):
        return levels
    lv = (levels or {}).get(name)
    return default_level if lv is None else lv


def answers(attacker_name, hand_names, elixir, levels=None, enemy_level=None, default_level=None):
    """Rank hand cards as answers to an enemy card, best value per elixir first.

    levels: int (all our cards) or {card name: level}; enemy_level: level of the
    attacker; default_level used for cards missing from `levels`.  Unaffordable cards
    and cards with unknown data are returned last with the reason.  Returns a list of
    (card name, value_per_elixir or None, one-line reason)."""
    elv = enemy_level if enemy_level is not None else _level_for(attacker_name, levels, default_level)
    ranked, rest = [], []
    for h in hand_names:
        c = card(h)
        if c is None:
            rest.append((h, None, "unknown card"))
            continue
        if elixir is not None and c["elixir"] > elixir:
            rest.append((h, None, "costs %d, only %s elixir" % (c["elixir"], elixir)))
            continue
        lv = _level_for(h, levels, default_level)
        if lv is None or elv is None:
            rest.append((h, None, "level unknown"))
            continue
        r = elixir_efficiency(h, attacker_name, lv, elv)
        if r is None:
            rest.append((h, None, "no data for this matchup"))
            continue
        if r.get("reason"):
            reason = r["reason"]
        elif r["we_win"]:
            reason = "wins%s, destroys %d elixir for %d (x%.2f)" % (
                " in %.1fs" % r["seconds"] if r["seconds"] else "",
                round(card(attacker_name)["elixir"] * (1 - r["their_hp_left"])),
                c["elixir"], r["value_per_elixir"])
        elif c["spell"] is not None:
            reason = "one cast only takes %d%% of its hp (x%.2f)" % (
                round(100 * (1 - r["their_hp_left"])), r["value_per_elixir"])
        else:
            reason = "loses 1v1, removes %d%% of its hp (x%.2f)" % (
                round(100 * (1 - r["their_hp_left"])), r["value_per_elixir"])
        ranked.append((h, r["value_per_elixir"], reason))
    ranked.sort(key=lambda x: -x[1])
    return ranked + rest
