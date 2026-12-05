"""Build data/cards_all.json from the RoyaleAPI/cr-api-data JSON files.

Usage (the raw files are untrusted data, so run isolated and pass paths):
    python -I data/build_cards_all.py data/raw/cr-api-data data/cards_all.json

Source: https://github.com/RoyaleAPI/cr-api-data (files under docs/json/), last commit
2023-10-18 (see data/raw/cr-api-data/commits.json).  Only the numeric fields we need are
copied.  Nothing is guessed: a value the source does not have is null.

Level convention: the per-level arrays in the source start at the card's first
displayed level, which is 1 + rarity.relative_level (Common 1, Rare 3, Epic 6,
Legendary 9, Champion 11).  This is consistent with rarities.json
`tournament_level_index` (all rarities land on standard level 11).
Units: range/radius are 1000ths of a tile in the source (stored as tiles);
hit_speed / deploy_time / lifetime are milliseconds (stored as seconds);
speed is the raw source speed value (45 slow, 60 medium, 90 fast, 120 very fast by
community convention -- the convention is NOT in the source).
"""
import json
import sys
from pathlib import Path

OWNED = ["Knight", "Archers", "Arrows", "Minions", "Spear Goblins", "Musketeer",
         "Mini P.E.K.K.A", "Giant", "Skeletons", "Fireball", "Goblin Cage"]
OBSERVED_COST = {"Knight": 3, "Archers": 3, "Arrows": 3, "Minions": 3, "Spear Goblins": 2,
                 "Musketeer": 4, "Mini P.E.K.K.A": 4, "Giant": 5, "Skeletons": 1,
                 "Fireball": 4, "Goblin Cage": 4}
# card name -> projectile entry used for its damage (projectile-delivered spells)
SPELL_PROJECTILE = {"Fireball": "FireballSpell", "Arrows": "ArrowsSpell", "Rocket": "RocketSpell",
                    "Giant Snowball": "SnowballSpell", "Lightning": "LighningSpell",
                    "The Log": "LogProjectile", "Barbarian Barrel": "BarbLogProjectile",
                    "Royal Delivery": "RoyalDeliveryProjectile"}
SOURCE = "RoyaleAPI/cr-api-data docs/json (cards, cards_stats_troop/characters/building/spell/projectile, rarities)"
SOURCE_URL = "https://github.com/RoyaleAPI/cr-api-data"
SOURCE_DATE = "2023-10-18"  # last commit of the repo (GitHub API, fetched 2026-11-25)


def load(d, name):
    return json.loads((Path(d) / name).read_text(encoding="utf-8"))


def levels(arr, rel):
    if not arr:
        return None
    return {str(i + 1 + rel): v for i, v in enumerate(arr)}


def tiles(v):
    return None if v in (None, 0) else v / 1000.0


def secs(v):
    return None if v in (None, 0) else v / 1000.0


def unit_from(ch, projs, rel, count):
    proj = projs.get(ch.get("projectile")) if ch.get("projectile") else None
    dmg = ch.get("damage_per_level")
    if not dmg and proj:
        dmg = proj.get("damage_per_level")
    radius = ch.get("area_damage_radius") or (proj or {}).get("radius") or 0
    return {
        "character": ch["name"],
        "count": count,
        "hp": levels(ch.get("hitpoints_per_level"), rel),
        "damage": levels(dmg, rel),
        "hit_speed_s": secs(ch.get("hit_speed")),
        "speed": ch.get("speed") or None,
        "range_tiles": tiles(ch.get("range")),
        "deploy_time_s": secs(ch.get("deploy_time")),
        "flying": bool(ch.get("flying_height")),
        "ground": bool(ch.get("attacks_ground")),
        "air": bool(ch.get("attacks_air")),
        "buildings_only": bool(ch.get("target_only_buildings")),
        "splash_radius_tiles": tiles(radius),
        "projectile": ch.get("projectile"),
        "melee": ch.get("projectile") is None,
        "multiple_projectiles": ch.get("multiple_projectiles") or None,
        "life_time_s": secs(ch.get("life_time")),
        "death_spawn": ch.get("death_spawn_character"),
        "death_spawn_count": ch.get("death_spawn_count") or None,
        "death_damage": ch.get("death_damage") or None,
    }


def main(rawdir, out):
    cards = load(rawdir, "cards.json")
    troops = {t["name_en"]: t for t in load(rawdir, "cards_stats_troop.json") if t.get("name_en")}
    chars = {c["name"]: c for c in load(rawdir, "cards_stats_characters.json") if c.get("name")}
    projs = {p["name"]: p for p in load(rawdir, "cards_stats_projectile.json")}
    spells = {}
    for s in load(rawdir, "cards_stats_spell.json"):
        spells.setdefault(s["name"], []).append(s)
    blds = {}
    for b in load(rawdir, "cards_stats_building.json"):
        blds.setdefault(b["name"], []).append(b)
    rel_of = {r["name"]: r["relative_level"] for r in load(rawdir, "rarities.json")}
    res, missing = [], []
    for c in cards:
        rel = rel_of[c["rarity"]]
        entry = {"name": c["name"], "key": c["key"], "id": c["id"], "elixir": c["elixir"],
                 "type": c["type"].lower(), "rarity": c["rarity"].lower(),
                 "first_level": 1 + rel, "owned": c["name"] in OWNED,
                 "units": [], "spell": None, "source": SOURCE, "source_url": SOURCE_URL,
                 "source_date": SOURCE_DATE}
        if c["type"] == "Troop":
            t = troops.get(c["name"])
            if not t or t.get("summon_character") not in chars:
                missing.append(c["name"])
            else:
                n1 = t.get("summon_number") or 1
                entry["units"].append(unit_from(chars[t["summon_character"]], projs, rel, n1))
                sec = t.get("summon_character_second")
                if sec in chars:
                    entry["units"].append(unit_from(chars[sec], projs, rel,
                                                    t.get("summon_character_second_count") or 1))
        elif c["type"] == "Building":
            b = (blds.get(c["sc_key"]) or [None])[0]
            if b is None:
                missing.append(c["name"])
            else:
                u = unit_from(b, projs, rel, 1)
                u["building"] = True
                entry["units"].append(u)
        else:  # Spell
            p = projs.get(SPELL_PROJECTILE.get(c["name"]))
            s = (spells.get(c["sc_key"]) or [None])[0]
            if p is None and s is None:
                missing.append(c["name"])
            else:
                src = p if p is not None else s
                entry["spell"] = {
                    "damage": levels(src.get("damage_per_level"), rel),
                    "radius_tiles": tiles(src.get("radius")),
                    "hits_ground": src.get("aoe_to_ground", src.get("hits_ground")),
                    "hits_air": src.get("aoe_to_air", src.get("hits_air")),
                    "crown_tower_damage_percent": src.get("crown_tower_damage_percent"),
                    "duration_s": secs((s or {}).get("life_duration")),
                    "pushback": tiles(src.get("pushback")),
                    "damage_in_source": bool(src.get("damage_per_level")),
                }
        res.append(entry)
    doc = {"source": SOURCE, "source_url": SOURCE_URL, "source_date": SOURCE_DATE,
           "fetched": "2026-11-25", "cards_missing_stats": missing,
           "observed_cost_check": {}, "cards": res}
    byname = {e["name"]: e for e in res}
    for n, v in OBSERVED_COST.items():
        doc["observed_cost_check"][n] = {"observed": v, "dataset": byname[n]["elixir"],
                                         "match": byname[n]["elixir"] == v}
    Path(out).write_text(json.dumps(doc, indent=1), encoding="utf-8")
    print("cards", len(res), "missing stats", missing)
    print("cost mismatches", [n for n, r in doc["observed_cost_check"].items() if not r["match"]])


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
