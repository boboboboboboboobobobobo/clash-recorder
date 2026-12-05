"""Card catalogue, coarse classes and the sprite library for unit recognition (see notes/unit_recognition.md).

What is here
------------
* `load_catalog()`: every troop and building card the game has, with the numbers a recogniser can use: elixir, unit count,
  speed (tiles/s), flying, melee/range, HP class, buildings-only targeting. Sources, all in this repository:
  data/cards_all.json (RoyaleAPI cr-api-data, 2023-10-18; elixir, HP, flying, range), data/micro_rules.json (built from the
  same raw data; unit count and speed in tiles/s, collision radius) and data/card_art/manifest.json (the card-art agent's list,
  2026; adds ten newer troops with name and elixir only: their stats are None and every feature that needs a stat is neutral
  for them). Nothing is invented: a missing stat stays None.
* `coarse_of(card)`: the robust output (air/ground, speed class, range class, HP class, count class, archetype) used when the
  exact card is not certain. HP class cut-offs are terciles of the level-11 unit HP of the catalogue's troops (computed, not
  assumed); archetype rules are listed in `archetype_of`.
* `art_signature(slug)`: colour histogram of a card's art (the weak fallback appearance for cards never seen in a match).
* `GoldLibrary`: the hand-labelled real crops in data/unit_sprites/gold/<label>/ with cached features.

Wiki renders: the Clash Royale fandom wiki was probed on 2026-11-26 (MediaWiki API, `list=allimages`). Its unit images have no
uniform naming ("Valkyrie_full_body.png", "Knight_Render.png", "Hog Rider" has only card art) and are 3/4-view renders, not
the top-down in-game sprite, so they were NOT downloaded: they would not match the arena view better than the card art does.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Optional

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
SPRITES = ROOT / "data" / "unit_sprites"

# Cards whose in-game sprite is the same unit as a card we have real crops of. Derived from the catalogue's character names
# (Skeleton Army = Skeletons' sprite, Minion Horde = Minions' sprite) plus one manual family: the goblin cards. The saved
# "Goblins" crops mix Goblins and Spear Goblins (not separable by eye at this size), so the three goblin cards share them.
MANUAL_FAMILIES = {"Goblin Gang": "Goblins", "Spear Goblins": "Goblins"}
# Spell cards that put troops on the field: not in the troop catalogue, their units look like these cards' units.
SPELL_SPAWNS = {"Goblin Barrel": "Goblins", "Graveyard": "Skeletons", "Barbarian Barrel": "Barbarians", "Royal Delivery": "Royal Recruits"}

NEWER_TROOPS = {"Berserker", "Boss Bandit", "Goblin Demolisher", "Goblin Machine", "Goblinstein", "Little Prince", "Rune Giant",
                "Spirit Empress", "Suspicious Bush", "Ronin"}   # card-art manifest names missing from cards_all.json (troops)


def slugify(name: str) -> str:
    return name.lower().replace(".", "").replace("'", "").replace(" ", "-")


def _hp_level(hp: dict, level: int = 11) -> Optional[float]:
    if not hp:
        return None
    if str(level) in hp:
        return float(hp[str(level)])
    return float(hp[sorted(hp, key=int)[0]])          # card that starts above level 11 (none today) or has fewer levels


def load_catalog(root: Path = ROOT) -> list[dict[str, Any]]:
    cards = json.loads((root / "data" / "cards_all.json").read_text(encoding="utf-8"))["cards"]
    micro = json.loads((root / "data" / "micro_rules.json").read_text(encoding="utf-8"))["cards"]
    out: list[dict[str, Any]] = []
    for c in cards:
        if c["type"] not in ("troop", "building"):
            continue
        m = micro.get(c["name"], {})
        units = c.get("units") or []
        u0 = units[0] if units else {}
        speed = m.get("speed_tiles_per_s")
        hp_unit = _hp_level(u0.get("hp") or {})
        out.append({
            "name": c["name"], "slug": c.get("key") or slugify(c["name"]), "kind": c["type"], "elixir": c["elixir"],
            "count": int(m.get("count") or sum(u.get("count", 1) for u in units) or 1),
            "character": u0.get("character"),
            "speed": speed, "speed_class": m.get("speed_class"),
            "flying": bool(m.get("flying", u0.get("flying", False))),
            "melee": bool(m.get("melee", u0.get("melee", True))),
            "range": m.get("range_tiles", u0.get("range_tiles")),
            "radius": m.get("collision_radius_tiles"),
            "buildings_only": bool(m.get("buildings_only", u0.get("buildings_only", False))),
            "lifetime_s": m.get("lifetime_s"), "hp11": hp_unit, "stats": True,
        })
    have = {c["name"] for c in out}
    manifest = json.loads((root / "data" / "card_art" / "manifest.json").read_text(encoding="utf-8")) \
        if (root / "data" / "card_art" / "manifest.json").exists() else {"cards": []}
    for c in manifest["cards"]:
        if c["name"] in NEWER_TROOPS and c["name"] not in have:
            out.append({"name": c["name"], "slug": c["slug"], "kind": "troop", "elixir": c.get("elixir"), "count": None,
                        "character": None, "speed": None, "speed_class": None, "flying": None, "melee": None, "range": None,
                        "radius": None, "buildings_only": None, "lifetime_s": None, "hp11": None, "stats": False})
    hp = sorted(c["hp11"] for c in out if c["kind"] == "troop" and c["hp11"])
    cuts = (hp[len(hp) // 3], hp[2 * len(hp) // 3]) if hp else (0.0, 0.0)
    for c in out:
        c["coarse"] = coarse_of(c, cuts)
        c["family"] = family_of(c, out)
    return out


def family_of(card: dict[str, Any], catalog: list[dict[str, Any]]) -> str:
    """Name of the card whose real crops stand for this card's sprite (itself unless an alias applies)."""
    if card["name"] in MANUAL_FAMILIES:
        return MANUAL_FAMILIES[card["name"]]
    ch = card.get("character")
    if ch:
        for o in catalog:                      # first card in the catalogue with the same unit sprite (cheapest card order)
            if o.get("character") == ch and o["elixir"] is not None and card["elixir"] is not None \
                    and (o["elixir"], o["name"]) < (card["elixir"], card["name"]):
                return o["name"]
    return card["name"]


def archetype_of(c: dict[str, Any]) -> str:
    """Rules, in order: building; building-hunter (data field buildings_only); swarm (5+ units); air; ranged; heavy melee; melee."""
    if c["kind"] == "building":
        return "building"
    if c.get("buildings_only"):
        return "building_hunter"
    if (c.get("count") or 1) >= 5:
        return "swarm"
    if c.get("flying"):
        return "air_unit"
    if c.get("melee") is False or (c.get("range") or 0) > 2.0:
        return "ranged_unit"
    if c.get("hp_class") == "heavy":
        return "melee_tank"
    return "melee_fighter"


def coarse_of(c: dict[str, Any], hp_cuts: tuple = (0.0, 0.0)) -> dict[str, Any]:
    """Coarse description; every field is None when the catalogue lacks the stat (then it never contributes)."""
    if c["kind"] == "building":
        speed = "stationary"
    else:
        speed = c.get("speed_class")
    hp = c.get("hp11")
    hp_class = None if hp is None else ("light" if hp <= hp_cuts[0] else "medium" if hp <= hp_cuts[1] else "heavy")
    n = c.get("count")
    cnt = None if n is None else ("single" if n == 1 else "few" if n <= 4 else "swarm")
    air = None if c.get("flying") is None else ("air" if c["flying"] else "ground")
    if c["kind"] == "building":
        air = "ground"
    rng = None if c.get("melee") is None else ("melee" if (c["melee"] and (c.get("range") or 0) <= 2.0) else "ranged")
    d = {"kind": c["kind"], "air": air, "speed": speed, "range": rng, "hp": hp_class, "count": cnt}
    d["archetype"] = archetype_of({**c, "hp_class": hp_class}) if c.get("stats", True) else None
    d["group"] = " ".join(x for x in (d["speed"], d["air"], d["range"], d["hp"], d["archetype"]) if x)
    return d


# ---------------------------------------------------------------------------------------------------------------------
def art_signature(slug: str, root: Path = ROOT) -> Optional[np.ndarray]:
    """Floor-subtracted colour histogram of the centre of a card's art (same 108 bins as the crop feature), or None."""
    from .unit_types import feature        # local import: unit_types imports this module
    p = root / "data" / "card_art" / f"{slug}.png"
    if not p.exists():
        return None
    im = cv2.imread(str(p), cv2.IMREAD_UNCHANGED)
    if im is None:
        return None
    if im.ndim == 3 and im.shape[2] == 4:
        a = im[:, :, 3:4].astype(np.float32) / 255.0
        im = (im[:, :, :3] * a + 128 * (1 - a)).astype(np.uint8)
    h, w = im.shape[:2]
    centre = im[int(h * 0.12):int(h * 0.72), int(w * 0.1):int(w * 0.9)]
    # make it look like a unit crop (67 x 61, body in the lower part) so `feature` samples the same regions
    canvas = cv2.resize(centre, (67, 61), interpolation=cv2.INTER_AREA)
    return feature(canvas)


class GoldLibrary:
    """Hand-labelled real crops (data/unit_sprites/gold/<label>/*.png) with cached features.

    `names[i]` is the file key ("Giant/20261125-....png"), `labels[i]` the label ("?" ambiguous, "not_a_unit" static art),
    `groups[i]` a (run, match, 30 s bucket) tuple used to keep neighbouring frames of one unit out of each other's way.
    """

    def __init__(self, root: Path = SPRITES, use_cache: bool = True):
        from .unit_types import crop_features, FEATURE_VERSION
        self.root = Path(root)
        self.names: list[str] = []
        self.labels: list[str] = []
        self.groups: list[tuple] = []
        hist, hog = [], []
        meta_p = self.root / "labels.json"
        items = json.loads(meta_p.read_text(encoding="utf-8"))["items"] if meta_p.exists() else {}
        cache = self.root / "gold_features.npz"
        cached = None
        if use_cache and cache.exists():
            z = np.load(cache, allow_pickle=False)
            ver = int(z["version"]) if "version" in z.files else 1
            if ver == FEATURE_VERSION and list(z["names"]) == sorted(items):
                cached = z
        order = sorted(items)
        for i, k in enumerate(order):
            if cached is not None:
                hist.append(cached["hist"][i])
                hog.append(cached["hog"][i])
            else:
                im = cv2.imread(str(self.root / "gold" / k))
                f = crop_features(im) if im is not None else None
                if f is None:
                    continue
                hist.append(f["hist"])
                hog.append(f["hog"])
            self.names.append(k)
            self.labels.append(items[k]["label"])
            self.groups.append(group_of(k))
        self.hist = np.array(hist, np.float32).reshape(len(self.names), -1)
        self.hog = np.array(hog, np.float32).reshape(len(self.names), -1)

    def save_cache(self) -> None:
        import os
        from .unit_types import FEATURE_VERSION
        tmp = self.root / "gold_features.tmp.npz"
        np.savez_compressed(tmp, names=np.array(self.names), hist=self.hist, hog=self.hog, version=np.array(FEATURE_VERSION))
        os.replace(tmp, self.root / "gold_features.npz")


def group_of(key: str) -> tuple:
    """(run, match, 30 s bucket) from a crop file name like 20261125-175634_m2_t00100_11.png."""
    import re
    m = re.search(r"(\d{8}-\d{6})_m(\d+)_t(\d+)", key)
    return (m.group(1), int(m.group(2)), int(m.group(3)) // 300) if m else (key,)
