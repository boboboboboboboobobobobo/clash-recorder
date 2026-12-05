"""Round 19: build data/card_facts.json, ONE table of every playable card (the art manifest's playable + draftable cards), and notes/card_audit.md.

    python tools/build_card_facts.py            # writes data/card_facts.json and notes/card_audit.md

Per card (level 11, the tournament standard; the simulator scales other levels from its tables or by 10 % per level):
  cost (cost_alt for Spirit Empress), rarity, type (troop | champion | building | spell), targets (ground | air_ground | buildings | none),
  flying, range (tiles), speed (tiles/s = wiki units / 60: slow 0.75, medium 1.0, fast 1.5, very fast 2.0), hp, shield, dmg, hit_s, splash
  (radius, tiles), count, deploy_s, lifetime_s, death / spawn, the key mechanic, role tags, sources, confidence, and a `sim` block the arena
  simulator (crsim/cards.py) applies on top of (or instead of) the 2023 RoyaleAPI tables.

Sources, in order (each card lists the ones used):
  R19   data/research/card_research_round19.json: Fandom wiki pages read through Wayback Machine snapshots dated 2025-09 .. 2026-11 (URLs per card)
  KNOW  data/cards_knowledge/*.json (2026 patch notes, deckshop hp; their own source keys are kept)
  RA23  data/cards_all.json (RoyaleAPI cr-api-data, 2023-10-18: costs, unit tables; balance is stale for 2024-2026)
  OBS   observed in our own matches (state/matches/...): Goblin Hut 5.11 -> 1.13 elixir when played (20261127-161934_m1 36.4 s) = cost 4
Excluded on the user's instruction (not real / not playable): Raging Prince, Rocket Silo, Santa Hog Rider, Warmth, Wizard Trio, Baby Goblins,
Barbarian Launcher, Heal; Royal Chef, Dagger Duchess and Cannoneer are tower troops, not cards. Little Prince costs 3.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

EXCLUDED = {"Raging Prince", "Rocket Silo", "Santa Hog Rider", "Warmth", "Wizard Trio", "Baby Goblins", "Barbarian Launcher", "Heal",
            "Royal Chef", "Dagger Duchess", "Cannoneer"}
SPEED_CLASS = {0.75: "slow", 1.0: "medium", 1.5: "fast", 2.0: "very fast"}
WIKI = "https://clashroyale.fandom.com/wiki/"

# ---- corrections from research (level 11). Every entry names its source; 'sim' is applied by crsim/cards.py ----------------------------------
# u(...) = one unit block for the simulator; values at level 11.
def u(char, hp, dmg, hit_s, speed, rng, count=1, **kw):
    d = {"char": char, "hp": hp, "dmg": dmg, "hit_s": hit_s, "speed": speed, "rng": rng, "count": count}
    d.update(kw)
    return d


CORR = {
    # ---- cards missing from the 2023 tables (no simulator spec before round 19) ----
    "Berserker": {"cost": 2, "type": "troop", "targets": "ground", "hp": 896, "dmg": 102, "hit_s": 0.6, "speed": 1.5, "range": 0.8,
                  "mechanic": "cheap melee with a 0.6 s hit speed", "src": ["R19:" + WIKI + "Berserker"], "conf": "high",
                  "sim": {"units": [u("Berserker", 896, 102, 0.6, 1.5, 0.8, first_s=0.2)]}},
    "Boss Bandit": {"cost": 6, "type": "champion", "targets": "ground", "hp": 2624, "dmg": 268, "hit_s": 1.2, "speed": 1.5, "range": 0.8,
                    "mechanic": "dashes at ground units 3.5-6 tiles away for 537; 1-elixir Getaway Grenade (2 uses): invisible, teleports 6 tiles back",
                    "src": ["R19:" + WIKI + "Boss_Bandit"], "conf": "medium",
                    "sim": {"units": [u("BossBandit", 2624, 268, 1.2, 1.5, 0.8, first_s=0.4, charge_dmg=537, charge_after=3.5)]}},
    "Elixir Collector": {"cost": 6, "type": "building", "targets": "none", "hp": 1070, "dmg": 0, "lifetime_s": 93, "deploy_s": 1.0,
                         "mechanic": "1 elixir every 13 s for 93 s, +1 when destroyed; a building, so building-targeters walk to it",
                         "src": ["R19:" + WIKI + "Elixir_Collector", "KNOW:S_ELIXD_UPD (Oct 2026: 110 s / 15 s)"], "conf": "medium",
                         "sim": {"units": [u("ElixirCollector", 1070, 0, 10.0, 0.0, 0.0, building=True, lifetime=93.0, elixir_every=13.0)]}},
    "Goblin Curse": {"cost": 2, "type": "spell", "targets": "air_ground", "dmg": 210, "radius": 3.0, "lifetime_s": 6.0,
                     "mechanic": "35 dps for 6 s on troops (CT 10/s); enemy troops that die cursed become our Goblins",
                     "src": ["R19:" + WIKI + "Goblin_Curse", "KNOW:S_ELIXD_UPD"], "conf": "medium",
                     "sim": {"spell": {"dmg": 210, "radius": 3.0, "duration": 6.0, "tower_frac": 0.29}}},
    "Goblin Demolisher": {"cost": 4, "type": "troop", "targets": "ground", "hp": 1300, "dmg": 186, "hit_s": 1.2, "speed": 1.0, "range": 5.0,
                          "splash": 1.5, "mechanic": "throws dynamite (area); below 50 % hp becomes a very fast building-targeting kamikaze (404 death damage)",
                          "src": ["R19:" + WIKI + "Goblin_Demolisher"], "conf": "high",
                          "sim": {"units": [u("GoblinDemolisher", 1300, 186, 1.2, 1.0, 5.0, splash=1.5, death_dmg=404, death_r=2.5)]}},
    "Goblin Machine": {"cost": 5, "type": "troop", "targets": "ground", "hp": 2150, "dmg": 212, "hit_s": 1.2, "speed": 1.0, "range": 1.2,
                       "mechanic": "melee mech + rocket launcher (304 area every 3.5 s, range 2.5-5, hits air)",
                       "src": ["R19:" + WIKI + "Goblin_Machine"], "conf": "high",
                       "sim": {"units": [u("GoblinMachine", 2150, 212 + 304 * 1.2 / 3.5, 1.2, 1.0, 1.2, hits_air=True)]}},
    "Goblinstein": {"cost": 5, "type": "champion", "targets": "air_ground", "hp": 721, "dmg": 92, "hit_s": 1.8, "speed": 1.0, "range": 5.5,
                    "count": 2, "mechanic": "Doctor (ranged, 0.5 s stun) + building-targeting Monster (2393 hp); 2-elixir Lightning Link",
                    "src": ["R19:" + WIKI + "Goblinstein"], "conf": "high",
                    "sim": {"units": [u("GoblinsteinDoctor", 721, 92, 1.8, 1.0, 5.5, hits_air=True, stun_s=0.5),
                                      u("GoblinsteinMonster", 2393, 128, 1.5, 1.0, 1.2, bonly=True, first_s=0.8)]}},
    "Heal Spirit": {"cost": 1, "type": "troop", "targets": "air_ground", "hp": 230, "dmg": 110, "hit_s": 0.3, "speed": 2.0, "range": 2.5,
                    "splash": 1.5, "mechanic": "kamikaze, small area damage, then a heal zone (about 401 hp over 1 s)",
                    "src": ["R19:" + WIKI + "Heal_Spirit"], "conf": "medium",
                    "sim": {"units": [u("HealSpirit", 230, 110, 0.3, 2.0, 2.5, splash=1.5, hits_air=True, kamikaze=True)]}},
    "Little Prince": {"cost": 3, "type": "champion", "targets": "air_ground", "hp": 698, "dmg": 104, "hit_s": 0.6, "speed": 1.0, "range": 5.5,
                      "mechanic": "fire rate ramps 1.2 -> 0.6 -> 0.4 s; 3-elixir Royal Rescue: Guardienne (1600 hp) dashes in with knockback",
                      "src": ["R19:" + WIKI + "Little_Prince", "user: costs 3"], "conf": "medium",
                      "sim": {"units": [u("LittlePrince", 698, 104, 0.6, 1.0, 5.5, hits_air=True, first_s=0.4)]}},
    "Rune Giant": {"cost": 4, "type": "troop", "targets": "buildings", "hp": 2662, "dmg": 120, "hit_s": 1.5, "speed": 1.0, "range": 1.2,
                   "mechanic": "enchants the 2 nearest friendly troops (8.5 tiles): every 3rd attack +220 damage",
                   "src": ["R19:" + WIKI + "Rune_Giant"], "conf": "medium",
                   "sim": {"units": [u("RuneGiant", 2662, 120, 1.5, 1.0, 1.2, bonly=True)]}},
    "Spirit Empress": {"cost": 3, "cost_alt": 6, "type": "troop", "targets": "ground", "hp": 1121, "dmg": 320, "hit_s": 1.2, "speed": 1.5,
                       "range": 1.2, "mechanic": "played with < 6 elixir: 3-elixir fast melee ground form; with >= 6: 6-elixir flying ranged form (range 5)",
                       "src": ["R19:" + WIKI + "Spirit_Empress"], "conf": "low",
                       "sim": {"units": [u("SpiritEmpress", 1121, 320, 1.2, 1.5, 1.2, first_s=0.3)]}},
    "Suspicious Bush": {"death": "2 x Bush Goblin", "cost": 2, "type": "troop", "targets": "buildings", "hp": 81, "dmg": 0, "hit_s": 1.0, "speed": 1.0, "range": 0.5,
                        "mechanic": "near-invisible bush walks to buildings; reaching one or dying releases 2 Bush Goblins (304 hp, 256 dmg)",
                        "src": ["R19:" + WIKI + "Suspicious_Bush"], "conf": "medium",
                        "sim": {"units": [u("SuspiciousBush", 81, 0, 1.0, 1.0, 0.5, bonly=True, kamikaze=True,
                                            death_unit=u("BushGoblin", 304, 256, 1.4, 1.0, 0.8, count=2))]}},
    "Vines": {"cost": 3, "type": "spell", "targets": "air_ground", "dmg": 306, "radius": 2.5, "lifetime_s": 2.0,
              "mechanic": "roots the 3 highest-hp enemies in its radius for 2 s (air pulled down), 306 damage over 2 s",
              "src": ["R19:" + WIKI + "Vines", "KNOW:S_SC_VINES"], "conf": "medium",
              "sim": {"spell": {"dmg": 306, "radius": 2.5, "stun_s": 2.0, "max_targets": 3, "tower_frac": 0.23, "delay": 0.9}}},
    "Void": {"cost": 5, "type": "spell", "targets": "air_ground", "dmg": 696, "radius": 2.5, "lifetime_s": 3.0,
             "mechanic": "strikes once per second; per strike 696 on a lone target, 307 each on 2-4, 153 each on 5+",
             "src": ["KNOW:S_SC_AUG26 (Aug 2026 rework: 5 elixir)", "R19:" + WIKI + "Void (Feb 2026 snapshot, 3 elixir version)"], "conf": "low",
             "sim": {"spell": {"dmg": 696 * 3, "radius": 2.5, "tower_frac": 0.14, "split_by_targets": True}}},
    "Ronin": {"cost": 5, "type": "troop", "targets": "ground", "hp": 1779, "dmg": 371, "hit_s": 1.4, "speed": 1.5, "range": 1.2,
              "mechanic": "parries one melee hit every 3.5 s and reflects 200 %",
              "src": ["R19:" + WIKI + "Ronin"], "conf": "medium",
              "sim": {"units": [u("Ronin", 1779, 371, 1.4, 1.5, 1.2, first_s=0.3)]}},
    "Terry": {"cost": 4, "type": "champion", "targets": "buildings", "hp": 2300, "dmg": 350, "hit_s": 1.6, "speed": 2.0, "range": 0.8,
              "mechanic": "hog-riding champion (event card); 1-elixir Hoggy Heights slam 500 area",
              "src": ["R19:" + WIKI + "Terry"], "conf": "high",
              "sim": {"units": [u("Terry", 2300, 350, 1.6, 2.0, 0.8, bonly=True, jumps_river=True)]}},
    "Party Rocket": {"cost": 5, "type": "spell", "targets": "air_ground", "dmg": 1000, "radius": 2.0,
                     "mechanic": "event-style big rocket; stats NOT verified (no source gives them): treated like a smaller Rocket",
                     "src": ["KNOW (no stats)", "ASSUMPTION: 1000 damage, 2.0 radius"], "conf": "none",
                     "sim": {"spell": {"dmg": 1000, "radius": 2.0, "tower_frac": 0.25}}},
    # ---- corrections to cards the 2023 tables have ----
    "Furnace": {"type": "troop", "death": None, "targets": "air_ground", "hp": 727, "dmg": 179, "hit_s": 1.8, "speed": 1.0, "range": 6.0, "lifetime_s": None,
                "mechanic": "a walking troop since 4 Aug 2025 (was a building): spawns a Fire Spirit every 7 s, no death spawn",
                "src": ["R19:" + WIKI + "Furnace"], "conf": "medium",
                "sim": {"replace": True, "kind": "troop", "units": [u("Furnace", 727, 179, 1.8, 1.0, 6.0, hits_air=True, spawn_char="FireSpirits",
                                                                       spawn_n=1, spawn_pause=7.0, spawn_start=1.0)]}},
    "Goblin Hut": {"cost": 4, "hp": 1228, "lifetime_s": 30,
                   "mechanic": "spawns 1 Spear Goblin every 2.2 s while an enemy is within 6 tiles, 1 more when destroyed",
                   "src": ["R19:" + WIKI + "Goblin_Hut", "OBS:20261127-161934_m1 36.4 s, elixir 5.11 -> 1.13"], "conf": "high",
                   "sim": {"patch": {"hp": 1228, "lifetime": 30.0, "spawn_char": "SpearGoblin", "spawn_n": 1, "spawn_pause": 2.2, "spawn_start": 1.5}}},
    "Tesla": {"lifetime_s": 25, "hp": 1182, "src": ["KNOW:S_SC_JUN26 (25 s, 1182 hp since 1 Jun 2026)", "R19:" + WIKI + "Tesla"], "conf": "high",
              "sim": {"patch": {"lifetime": 25.0, "hp": 1182}}},
    "Goblin Cage": {"death": "1 x Goblin Brawler", "hp": 780, "lifetime_s": 20, "mechanic": "no attack; pulls building-targeters; releases a Goblin Brawler (1080 hp, 337 dmg / 1.1 s) when destroyed",
                    "src": ["R19:" + WIKI + "Goblin_Cage"], "conf": "high",
                    "sim": {"patch": {"hp": 780, "lifetime": 20.0, "death_unit": u("GoblinBrawler", 1080, 337, 1.1, 1.5, 0.8)}}},
    "Tombstone": {"mechanic": "2 Skeletons every 3.5 s, 4 Skeletons when destroyed (wiki text; its table says 4 s / its history 3)",
                  "src": ["R19:" + WIKI + "Tombstone"], "conf": "medium", "sim": {"patch": {"spawn_n": 2, "spawn_pause": 3.5, "death_n": 4}}},
    "Hunter": {"dmg": 840, "mechanic": "10 pellets x 84 in a cone: full damage point blank", "src": ["R19:" + WIKI + "Hunter"], "conf": "medium",
               "sim": {"patch": {"dmg": 84 * 7, "splash": 1.0}}},
    "Firecracker": {"dmg": 320, "mechanic": "rocket bursts into 5 x 64 shrapnel that fly on behind the target", "src": ["R19:" + WIKI + "Firecracker"],
                    "conf": "medium", "sim": {"patch": {"dmg": 64 * 3, "splash": 1.2}}},
    "Cannon Cart": {"shield": 917, "hp": 892, "mechanic": "shield 917 on the cart; at 0 hp it becomes a stationary Broken Cannon building (30 s)",
                    "src": ["KNOW (1809 = cart + shield)", "RA23"], "conf": "medium", "sim": {"patch": {"shield": 917}}},
    "Skeleton Army": {"hp": 81, "src": ["KNOW (81 at level 11; the 2023 table row reads 51)"], "conf": "high", "sim": {"patch": {"hp": 81}}},
    "Guards": {"shield": 256, "src": ["R19:" + WIKI + "Guards"], "conf": "high", "sim": {"patch": {"shield": 256}}},
    "Dark Prince": {"shield": 240, "mechanic": "shield 240; charge after 3 tiles: 532", "src": ["R19:" + WIKI + "Dark_Prince"], "conf": "high",
                    "sim": {"patch": {"shield": 240, "charge_dmg": 532, "charge_after": 3.0}}},
    "Royal Recruits": {"shield": 240, "count": 6, "src": ["R19:" + WIKI + "Royal_Recruits"], "conf": "high",
                       "sim": {"patch": {"shield": 240, "count": 6}}},
    "Battle Ram": {"mechanic": "charges (573) and breaks on its first building hit, releasing 2 Barbarians", "src": ["R19:" + WIKI + "Battle_Ram"],
                   "conf": "high", "sim": {"patch": {"kamikaze": True, "dmg": 573}}},
    "Prince": {"mechanic": "charge after ~3 tiles: double damage", "src": ["KNOW"], "conf": "medium", "sim": {"patch": {"charge_dmg": 784, "charge_after": 3.0}}},
    "Bandit": {"mechanic": "dashes 3.5-6 tiles for double damage, invulnerable while dashing", "src": ["KNOW"], "conf": "medium",
               "sim": {"patch": {"charge_dmg": 386, "charge_after": 3.5}}},
    "Ram Rider": {"mechanic": "ram charge on buildings; the rider's bola snares ground troops", "src": ["KNOW"], "conf": "medium",
                  "sim": {"patch": {"charge_dmg": 532, "charge_after": 3.0}}},
    "Inferno Tower": {"mechanic": "damage ramps 43 -> 158 -> 847 per 0.4 s while locked (2 s per stage)", "src": ["R19:" + WIKI + "Inferno_Tower"],
                      "conf": "high", "sim": {"patch": {"ramp": True}}},
    "Inferno Dragon": {"mechanic": "damage ramps like the Inferno Tower", "src": ["KNOW"], "conf": "medium", "sim": {"patch": {"ramp": True}}},
    "Electro Wizard": {"mechanic": "two targets, each hit stuns 0.5 s; spawn zap", "src": ["KNOW"], "conf": "medium", "sim": {"patch": {"stun_s": 0.5}}},
    "Zappies": {"mechanic": "each hit stuns 0.5 s", "src": ["KNOW"], "conf": "medium", "sim": {"patch": {"stun_s": 0.5}}},
    "Electro Spirit": {"mechanic": "kamikaze chain zap, stuns 0.5 s", "src": ["KNOW"], "conf": "medium", "sim": {"patch": {"stun_s": 0.5, "splash": 1.5}}},
    "Electro Dragon": {"mechanic": "chain lightning to 3 targets, stuns 0.5 s", "src": ["KNOW"], "conf": "medium", "sim": {"patch": {"stun_s": 0.5, "splash": 1.5}}},
    "Mega Knight": {"mechanic": "spawn damage 430, jumps 3.5-5 tiles onto targets for 537 area", "src": ["R19:" + WIKI + "Mega_Knight"], "conf": "high",
                    "sim": {"patch": {"spawn_dmg": 430, "spawn_r": 2.2, "charge_dmg": 537, "charge_after": 3.5}}},
    "Goblin Giant": {"mechanic": "2 Spear Goblins ride on its back (they shoot air and ground) and drop when it dies", "src": ["KNOW"], "conf": "medium",
                     "sim": {"extra_units": [u("SpearGoblin", 133, 81, 1.7, 1.0, 5.0, count=2, hits_air=True, riders=True)]}},
    "Ice Golem": {"mechanic": "death nova: small damage and a slow", "src": ["KNOW"], "conf": "medium", "sim": {"patch": {"death_dmg": 84, "death_r": 2.0}}},
    # ---- spells: numbers the simulator lacked (2023 table gave 0 or nothing) ----
    "The Log": {"sim": {"spell": {"dmg": 290, "radius": 1.95, "hits_air": False, "line": 10.1}}, "src": ["KNOW"], "conf": "medium"},
    "Barbarian Barrel": {"sim": {"spell": {"dmg": 215, "radius": 1.3, "hits_air": False, "line": 4.5, "spawn": "Barbarian", "spawn_n": 1}},
                         "src": ["KNOW:S_ELIXD_UPD (215 since 6 Oct 2026)"], "conf": "medium"},
    "Earthquake": {"sim": {"spell": {"dmg": 248, "radius": 3.5, "hits_air": False, "duration": 3.0, "building_mult": 4.5, "tower_frac": 0.59}},
                   "src": ["KNOW (derived 83/s x 3 s, buildings +350 %)"], "conf": "low"},
    "Poison": {"sim": {"spell": {"dmg": 728, "radius": 3.5, "duration": 8.0, "tower_frac": 0.23}}, "src": ["KNOW (derived ~91/s x 8 s)"], "conf": "low"},
    "Freeze": {"sim": {"spell": {"dmg": 148, "radius": 3.0, "stun_s": 3.5, "tower_frac": 0.25}}, "src": ["KNOW:S_ELIXD_UPD (148, 3.5 s)"], "conf": "medium"},
    "Tornado": {"sim": {"spell": {"dmg": 177, "radius": 5.5, "pull": 2.5, "tower_frac": 0.0}}, "src": ["KNOW (derived ~169/s x 1.05 s)"], "conf": "low"},
    "Rage": {"sim": {"spell": {"dmg": 0, "radius": 3.0, "rage_s": 6.0, "rage_mult": 1.35}}, "src": ["KNOW (+35 % speed / attack speed, 6 s)"], "conf": "medium"},
    "Clone": {"sim": {"spell": {"dmg": 0, "radius": 3.0, "clone": True}}, "src": ["KNOW (clones have 1 hp)"], "conf": "medium"},
    "Lightning": {"sim": {"spell": {"dmg": 1056, "radius": 3.5, "max_targets": 3, "stun_s": 0.5, "tower_frac": 0.25, "hits_air": True, "hits_ground": True}},
                  "src": ["RA23", "KNOW (3 highest-hp targets)"], "conf": "high"},
    "Royal Delivery": {"sim": {"spell": {"dmg": 384, "radius": 3.0, "delay": 2.0, "spawn": "DeliveryRecruit", "spawn_n": 1, "tower_frac": 0.0}},
                       "src": ["KNOW:S_SC_AUG26 (384)"], "conf": "medium"},
    "Graveyard": {"sim": {"spell": {"dmg": 0, "radius": 4.0, "spawn": "Skeleton", "spawn_n": 12, "spawn_over": 9.5, "delay": 2.2}},
                  "src": ["KNOW:S_SC_JUN26 (12 Skeletons)"], "conf": "medium"},
    "Goblin Barrel": {"sim": {"spell": {"spawn": "Goblin", "spawn_n": 3, "radius": 1.5, "dmg": 0}}, "src": ["KNOW"], "conf": "high"},
    "Mirror": {"mechanic": "replays the last card played at +1 elixir (cost = that card + 1)", "src": ["KNOW"], "conf": "medium"},
}
for _n in ("Miner", "Goblin Drill", "Goblin Barrel", "Graveyard", "Royal Delivery"):
    CORR.setdefault(_n, {}).setdefault("anywhere", True)
for _n in ("Hog Rider", "Royal Hogs", "Ram Rider"):
    CORR.setdefault(_n, {}).setdefault("sim", {}).setdefault("patch", {})["jumps_river"] = True


def _speed(v):
    if v is None:
        return None
    return min(SPEED_CLASS, key=lambda s: abs(s - v)) if v > 0 else 0.0


def _tags(f: dict) -> list:
    """Role tags by stats (generic, never per card): win_condition, tank, mini_tank, support_dps, swarm, splash, anti_air, building_defensive,
    building_spawner, building_siege, building_eco, small_spell, big_spell, utility_spell, cycle."""
    t = set()
    typ, hp, cnt = f["type"], f.get("hp") or 0, f.get("count") or 1
    spell_dmg = f.get("dmg") or 0
    if typ == "spell":
        if f["name"] in ("Graveyard", "Goblin Barrel"):
            t |= {"win_condition", "utility_spell"}
        elif spell_dmg <= 0 or f["name"] in ("Freeze", "Tornado", "Rage", "Clone", "Mirror", "Royal Delivery", "Vines"):
            t.add("utility_spell")
        elif f["cost"] >= 4:
            t.add("big_spell")
        else:
            t.add("small_spell")
    elif typ == "building":
        bk = f.get("building_kind") or "defensive"
        t.add("building_" + bk)
        if bk == "siege":
            t.add("win_condition")
        if f.get("targets") in ("air_ground",) and (f.get("dmg") or 0) > 0:
            t.add("anti_air")
    else:
        if f.get("targets") == "buildings" or f.get("wc"):
            t.add("win_condition")
        if hp >= 2500 and cnt == 1 and typ != "champion":
            t.add("tank")
        elif hp >= 1100 and cnt <= 2 and f.get("targets") != "buildings":
            t.add("mini_tank")
        if f.get("targets") == "buildings" and f["name"] == "Ice Golem":
            t.discard("win_condition")
            t.add("mini_tank")
        if cnt >= 3 and hp < 700:
            t.add("swarm")
        if (f.get("splash") or 0) > 0:
            t.add("splash")
        if f.get("targets") == "air_ground" and (f.get("dmg") or 0) > 0:
            t.add("anti_air")
        if f.get("targets") != "buildings" and (f.get("dmg") or 0) > 0 and not ({"tank", "swarm"} & t):
            t.add("support_dps")
    if f["cost"] <= 2:
        t.add("cycle")
    return sorted(t)


def build() -> dict:
    import cardlogic as cl
    man = json.loads((ROOT / "data" / "card_art" / "manifest.json").read_text(encoding="utf-8"))
    names = [c["name"] for c in man["cards"] if c.get("playable", True) and c.get("draftable", True) and c["name"] not in EXCLUDED]
    ra = {c["name"]: c for c in json.loads((ROOT / "data" / "cards_all.json").read_text(encoding="utf-8"))["cards"]}
    know = cl._knowledge()
    out = {}
    for n in sorted(names):
        k = know.get(cl.key_of(n)) or {}
        r = ra.get(n)
        cr = CORR.get(n, {})
        u0 = (r or {}).get("units", [{}])[0] if (r and r.get("units")) else {}
        typ = cr.get("type") or (k.get("type") if k.get("type") in ("troop", "champion", "spell", "building") else None) or (r or {}).get("type") or "troop"
        if n in cl.CHAMPIONS:
            typ = "champion"
        cost = cr.get("cost")
        if cost is None:
            cost = cl._num(k.get("cost")) if k.get("cost") is not None else None
        if cost is None and r:
            cost = r.get("elixir")
        tg_raw = str(k.get("targets") or "")
        tg, air, gr, bonly = cl._parse_targets(tg_raw, typ)
        if u0:
            if u0.get("buildings_only"):
                bonly = True
            elif typ != "spell" and not k:
                air = bool(u0.get("air"))
        targets = cr.get("targets") or ("buildings" if bonly else ("none" if tg == "none" else ("air_ground" if air else "ground")))
        if n == "Goblin Cage":
            targets = "none"
        def pick(field, kfield, ufield=None, conv=None):
            if field in cr:
                return cr[field]
            v = cl._num(k.get(kfield)) if kfield and k.get(kfield) is not None else None
            if v is None and ufield and u0:
                uv = u0.get(ufield)
                if isinstance(uv, dict):
                    uv = uv.get("11")
                v = uv
                if v is not None and conv:
                    v = conv(v)
            return v
        hp = pick("hp", "hp_l11", "hp")
        dmg = pick("dmg", "dmg_l11", "damage")
        if dmg is None and typ == "spell":
            dmg = ((cr.get("sim") or {}).get("spell") or {}).get("dmg")
        f = {"name": n, "cost": float(cost) if cost is not None else None, "rarity": (k.get("rarity") or (r or {}).get("rarity") or "").lower(),
             "type": typ, "targets": targets if typ != "spell" else (cr.get("targets") or ("ground" if tg == "ground" else "air_ground")),
             "flying": bool(u0.get("flying")) if u0 else bool(((cr.get("sim") or {}).get("units") or [{}])[0].get("flying")),
             "range": pick("range", "range_tiles", "range_tiles"), "speed": _speed(pick("speed", "speed_tiles_s", "speed", lambda s: s / 60.0)),
             "hp": hp, "shield": cr.get("shield"), "dmg": dmg, "hit_s": pick("hit_s", "hit_speed_s", "hit_speed_s"),
             "splash": cr.get("splash", (u0.get("splash_radius_tiles") or 0.0) if u0 else 0.0),
             "count": int(cr.get("count") or cl._num(k.get("count"), None) or (u0.get("count") if u0 else 1) or 1),
             "deploy_s": cr.get("deploy_s", (u0.get("deploy_time_s") if u0 else None) or (None if typ == "spell" else 1.0)),
             "lifetime_s": cr.get("lifetime_s", cl._num(k.get("lifetime_s")) if k.get("lifetime_s") is not None else (u0.get("life_time_s") if u0 else None)),
             "death": cr.get("death", f"{u0.get('death_spawn_count') or 1} x {u0['death_spawn']}" if u0 and u0.get("death_spawn") else None),
             "radius": cr.get("radius", cl._num(k.get("radius_tiles")) if typ == "spell" else None),
             "anywhere": bool(cr.get("anywhere") or n in cl.ANYWHERE_CARDS),
             "mechanic": cr.get("mechanic"), "conf": cr.get("conf") or str(k.get("confidence") or ("RA23" if r else "none")),
             "src": list(cr.get("src") or []) + (["KNOW:" + ",".join(map(str, k.get("source") or []))] if k else []) + (["RA23"] if r else [])}
        if cr.get("cost_alt"):
            f["cost_alt"] = cr["cost_alt"]
        if typ == "spell":
            f["flying"] = False
            f["range"] = f["speed"] = None
        if typ == "building":
            f["building_kind"] = cl.BUILDING_KIND.get(n) or ("spawner" if "spawn" in str(k.get("role")).lower() else "defensive")
            f["speed"] = 0.0
        if cl.UNIT_KIND.get(n) in ("wc_fast", "wc_heavy", "wc_anywhere") or n in ("Elixir Golem", "Miner", "Goblin Drill", "Suspicious Bush"):
            f["wc"] = True
        if f["speed"] is not None and f["speed"] > 0:
            f["speed_class"] = SPEED_CLASS.get(f["speed"])
        f["tags"] = _tags(f)
        if "sim" in cr:
            f["sim"] = cr["sim"]
        out[n] = f
    return out


def audit_md(facts: dict) -> str:
    L = ["# Card audit (round 19, 2026-11-27)", "",
         f"{len(facts)} playable cards (data/card_art/manifest.json playable + draftable, minus the user's excluded list). Level 11 numbers; "
         "`data/card_facts.json` holds the sources per card. speed in tiles/s (wiki units / 60). Consumer columns: cardlogic profile, advise rule "
         "coverage, crsim spec (filled in by tools/card_audit.py).", "",
         "| card | cost | type | targets | range | speed | hp (+shield) | dmg | hit s | splash | n | deploy | life | death / spawn | tags | conf |",
         "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for n, f in facts.items():
        hp = "" if f.get("hp") is None else f"{f['hp']:.0f}" + (f" (+{f['shield']})" if f.get("shield") else "")
        cost = f"{f['cost']:g}" + (f"/{f['cost_alt']}" if f.get("cost_alt") else "")
        L.append(f"| {n} | {cost} | {f['type']} | {f['targets']} | {f.get('range') if f.get('range') is not None else ''} | "
                 f"{f.get('speed') if f.get('speed') is not None else ''} | {hp} | {'' if f.get('dmg') is None else round(f['dmg'])} | "
                 f"{f.get('hit_s') or ''} | {f.get('splash') or ''} | {f.get('count')} | {f.get('deploy_s') or ''} | {f.get('lifetime_s') or ''} | "
                 f"{f.get('death') or ''} | {', '.join(f['tags'])} | {f['conf']} |")
    return "\n".join(L) + "\n"


def _atomic(path: Path, text: str) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp19")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def main() -> int:
    facts = build()
    doc = {"_meta": {"built_by": "tools/build_card_facts.py", "date": "2026-11-27", "level": 11, "n": len(facts),
                     "sources": {"R19": "data/research/card_research_round19.json (Fandom wiki via Wayback snapshots, URLs per card)",
                                 "KNOW": "data/cards_knowledge/*.json (their own source keys)", "RA23": "data/cards_all.json (RoyaleAPI 2023-10-18)",
                                 "OBS": "our recorded matches"},
                     "excluded": sorted(EXCLUDED)}, "cards": facts}
    _atomic(ROOT / "data" / "card_facts.json", json.dumps(doc, indent=1))
    _atomic(ROOT / "notes" / "card_audit.md", audit_md(facts))
    print(len(facts), "cards")
    return 0


if __name__ == "__main__":
    sys.exit(main())
