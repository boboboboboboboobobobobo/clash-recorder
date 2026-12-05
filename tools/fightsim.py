"""Lane fight micro-simulator (round 7, improver agent): one lane, our princess tower against a group of the opponent's cards, with OUR answer
placed on a tile. It exists to test the planned answers in advise.DECK_PREFS / cardlogic against the card data instead of by opinion.

    python tools/fightsim.py [--enemy "Giant+Archers"] [--md notes/fightsim_round7.md]

MODEL (every line is an approximation, read before trusting a number):
- 1-D lane, positions in tiles measured from OUR princess tower's centre toward the river (river at 9.0, tower range 7.5 from its centre).
  The lateral dimension, collisions, bridge detours, pushback, spawn-on-death (Tombstone skeletons, Skeleton Army) and target switching
  delay are NOT modelled.
- Data: data/cards_all.json via clash_recorder.cardstats (RoyaleAPI, Oct 2023: hit points, damage, hit speed, speed, range, count,
  splash) and data/micro_rules.json (sight range, first attack delay, deploy time). Princess tower: damage per level and hit speed 0.8 s from
  data/raw/crapi_micro/cards_stats_projectile.json / cards_stats_building.json; its LEVEL is an assumption (TOWER_LEVEL = 4, matching the
  1750 hp the advisor assumes).
- Levels: our cards from data/account_levels.json, the enemy's at ENEMY_LEVEL = 4 (ASSUMPTION, advise.py uses the same).
- The enemy group is deployed at the river (9.0) at t = 0, walks toward our tower. Our answer is dropped at t = 0 at a chosen position and is
  deployed (cannot act, can be hit) for its deploy time (1.0 s from micro_rules). The tower fires at the nearest enemy in range.
- Targeting: troops attack the nearest legal target within sight (ours: units, then the tower is not an enemy of ours; theirs: our units in sight,
  else our tower). Giant-class (buildings_only) go for the tower only. Air / ground legality from the data.
- A unit acts when its first-attack delay has passed and attacks every hit_speed seconds; it moves at speed (tiles per second) until its target
  is within range.
- Result per run: tower hit points lost, our elixir lost (dead units, pro rata by body count), their elixir destroyed, who is left after 40 s.
Not verified against a live match: the lateral geometry (kiting), the pull of the king, and everything about levels.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from clash_recorder import cardstats as cs  # noqa: E402

ENEMY_LEVEL = 4
TOWER_LEVEL = 4
TOWER_RANGE = 7.5
TOWER_HIT_S = 0.8
RIVER = 9.0
DT = 0.05
HORIZON = 40.0
_TOWER_DMG = [50, 55, 60, 66, 73, 80, 88, 96, 106, 116, 128, 140, 154, 169, 186, 204, 225, 247, 272]   # TowerPrincessProjectile damage_per_level (cr-api-data, 2023)
_TOWER_HP = [1400, 1512, 1624, 1750, 1890, 2030, 2184, 2352, 2534, 2736, 2954, 3188, 3444, 3720, 4016, 4336, 4682, 5056, 5460]   # PrincessTower hp, 4th = 1750 (ASSUMED table, see ENEMY_PRINCESS_HP in advise.py)
_MICRO = json.loads((ROOT / "data" / "micro_rules.json").read_text(encoding="utf-8"))["cards"]
_LEVELS = json.loads((ROOT / "data" / "account_levels.json").read_text(encoding="utf-8"))["levels"]
_ALIAS = {"Skeletons": "Skeletons", "Goblins": "Goblins", "Spear Goblins": "Spear Goblins"}


# cards_all.json holds the Goblins card as ONE GoblinDummy with no damage (a data hole: cardstats.count('Goblins') == 1, dps None). The real unit is the
# 'Goblin' character of data/raw/crapi_micro/cards_stats_characters.json (hit points / damage per level, 3 per card, hit speed 1.1 s).
_GOBLIN_HP = [79, 86, 95, 105, 115, 126, 139, 152, 167, 184, 202, 221, 244, 267, 293, 323, 355, 391, 430]
_GOBLIN_DMG = [47, 51, 56, 62, 68, 75, 82, 90, 99, 109, 120, 132, 145, 159, 174, 192, 211, 232, 256]


class Body:
    """One body (a card with 3 Archers is 2 bodies)."""

    def __init__(self, card: str, team: str, level: int, pos: float, idx: int):
        c = cs.card(card)
        u = c["units"][0]
        m = _MICRO.get(card) or _MICRO.get(card.rstrip("s")) or {}
        self.card, self.team, self.idx = card, team, idx
        self.hp = float(cs.hp(card, level))
        self.max_hp = self.hp
        self.dmg = float(cs.damage(card, level) or 0.0)
        self.hit_s = float(u["hit_speed_s"] or 1.0)
        if card == "Goblins":
            self.hp = self.max_hp = float(_GOBLIN_HP[level - 1])
            self.dmg, self.hit_s = float(_GOBLIN_DMG[level - 1]), 1.1
        self.speed = float(m.get("speed_tiles_per_s") or (u["speed"] or 60) / 60.0)
        self.range = float(u["range_tiles"] or 1.0)
        self.sight = float(m.get("sight_range_tiles") or max(5.5, self.range))
        self.first = float(m.get("first_attack_delay_s") or 0.5)
        self.deploy = float(m.get("deploy_time_s") or 1.0)
        self.air = bool(u["flying"])
        self.hits_air, self.hits_ground = bool(u["air"]), bool(u["ground"])
        self.bonly = bool(u["buildings_only"])
        self.splash = float(u["splash_radius_tiles"] or 0.0)
        self.pos = pos
        self.cd = self.deploy + self.first        # time until the first hit
        self.elixir = c["elixir"] / (3 if card == "Goblins" else max(1, u["count"]))


def spawn(card: str, team: str, level: int, pos: float) -> list[Body]:
    n = 3 if card == "Goblins" else (cs.count(card) or 1)
    return [Body(card, team, level, pos + 0.15 * (i - (n - 1) / 2), i) for i in range(n)]


def run(enemy_cards: list[str], our_cards: list[tuple[str, float]], tower_level: int = TOWER_LEVEL, enemy_level: int = ENEMY_LEVEL) -> dict:
    """enemy_cards: names dropped at the river. our_cards: (name, position in tiles from the tower). Returns the result dict."""
    en = [b for c in enemy_cards for b in spawn(c, "e", enemy_level, RIVER + 0.5)]
    us = [b for c, p in our_cards for b in spawn(c, "u", _LEVELS.get(c, 4), p)]
    for b in en:
        b.cd = b.first                             # their cards were dropped a little earlier: no deploy wait
    tower_hp, tower_dmg, tcd = float(_TOWER_HP[tower_level - 1]), float(_TOWER_DMG[tower_level - 1]), 0.0
    tower_hp0 = tower_hp
    t = 0.0
    while t < HORIZON:
        if not any(b.hp > 0 for b in en) or tower_hp <= 0:
            break
        # tower
        tcd -= DT
        if tcd <= 0:
            tg = [b for b in en if b.hp > 0 and abs(b.pos) <= TOWER_RANGE]
            if tg:
                min(tg, key=lambda b: abs(b.pos)).hp -= tower_dmg
                tcd = TOWER_HIT_S
        hits = []                                              # (attacker, target) resolved this tick
        for b in en + us:
            if b.hp <= 0:
                continue
            foes = us if b.team == "e" else en
            legal = [f for f in foes if f.hp > 0 and (f.air and b.hits_air or not f.air and b.hits_ground) and not b.bonly]
            tgt = None
            if legal:
                near = min(legal, key=lambda f: abs(f.pos - b.pos))
                if abs(near.pos - b.pos) <= b.sight:
                    tgt = near
            to_tower = b.team == "e" and tgt is None
            if tgt is None and b.team == "u":
                continue                                       # our unit holds its tile
            tpos = 0.0 + 0.0 if to_tower else tgt.pos
            reach = b.range + (1.5 if to_tower else 0.0)       # tower footprint radius 1.5 tiles
            dist = abs(b.pos - tpos)
            if t < b.deploy and b.team == "u":
                continue
            if dist > reach + 1e-9:
                step = min(b.speed * DT, dist - reach)
                b.pos += -step if b.pos > tpos else step
                continue
            b.cd -= DT
            if b.cd <= 0:
                hits.append((b, None if to_tower else tgt))
                b.cd = b.hit_s
        for b, tgt in hits:
            if tgt is None:
                tower_hp -= b.dmg
            else:
                victims = [tgt]
                if b.splash:
                    victims = [f for f in (us if b.team == "e" else en) if f.hp > 0 and abs(f.pos - tgt.pos) <= b.splash and f.air == tgt.air]
                for v in victims:
                    v.hp -= b.dmg
        t += DT
    our_lost = sum(b.elixir * (1 - max(0.0, b.hp) / b.max_hp) if b.hp <= 0 else 0.0 for b in us)
    their_lost = sum(b.elixir for b in en if b.hp <= 0)
    return {"t": round(t, 1), "tower_lost": round(tower_hp0 - max(tower_hp, 0.0)), "tower_dead": tower_hp <= 0, "our_lost_elixir": round(our_lost, 1),
            "their_destroyed_elixir": round(their_lost, 1), "enemy_left": sum(1 for b in en if b.hp > 0), "ours_left": sum(1 for b in us if b.hp > 0),
            "enemy_total": len(en), "our_survivor_value": round(sum(b.elixir for b in us if b.hp > 0), 1)}


# positions: -1.0 behind the tower, 2.0 beside it, 5.0 the 'centre pull' tile (about 4 tiles below the river), 8.0 at the river
POSITIONS = {"behind": -1.0, "beside": 2.0, "centre": 5.0}


TOWER_HP_PER_ELIXIR = 100.0     # ASSUMPTION: 100 tower hit points count as 1 elixir of damage taken (a dead tower, 1750 hp, about 17)
SURVIVOR_VALUE = 0.5            # ASSUMPTION: an own unit that survives is worth half its elixir (it can counter-push or cycle back)


def score(r: dict) -> float:
    """Elixir-equivalent result of the answer: what we destroyed, minus what the answer cost, minus tower damage, plus half the value of survivors.
    A tower that dies or a group that survives is penalised by 20 elixir each (ASSUMPTION)."""
    spent = r["cost"]
    surv = r.get("our_survivor_value", 0.0) * SURVIVOR_VALUE
    return round(r["their_destroyed_elixir"] - spent + surv - r["tower_lost"] / TOWER_HP_PER_ELIXIR - (20 if r["tower_dead"] else 0) - (20 if r["enemy_left"] else 0), 2)


def best_answers(enemy: list[str], hand: list[str], max_cost: int = 8) -> list[dict]:
    """Every single card and every pair of hand cards placed on every named position: ranked by tower hit points lost, then elixir spent."""
    rows = []
    cands = [(c,) for c in hand] + [(a, b) for i, a in enumerate(hand) for b in hand[i + 1:]]
    for combo in cands:
        cost = sum(cs.cost(c) for c in combo)
        if cost > max_cost:
            continue
        for pn, pp in POSITIONS.items():
            r = run(enemy, [(c, pp) for c in combo])
            rows.append({"answer": "+".join(combo), "pos": pn, "cost": cost, **r})
    for r in rows:
        r["score"] = score(r)
    rows.sort(key=lambda r: -r["score"])
    return rows


def describe(r: dict) -> str:
    return (f"{r['answer']:<28}@{r['pos']:<6} cost {r['cost']} | tower -{r['tower_lost']:>4} hp{' DEAD' if r['tower_dead'] else ''} | enemy left {r['enemy_left']}/{r['enemy_total']} "
            f"| we lose {r['our_lost_elixir']} elixir, they lose {r['their_destroyed_elixir']} | score {r.get('score', '-')} | {r['t']} s")


HAND = ["Knight", "Archers", "Musketeer", "Minions", "Spear Goblins", "Mini P.E.K.K.A", "Skeletons"]
ENEMIES = ["Skeletons", "Goblins", "Bomber", "Archers", "Minions", "Mini P.E.K.K.A", "Giant", "Giant+Archers", "Goblins+Skeletons",
           "Mini P.E.K.K.A+Archers", "Giant+Bomber+Skeletons", "Minions+Archers", "Goblins+Bomber"]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--enemy", default=None)
    ap.add_argument("--top", type=int, default=5)
    ap.add_argument("--md", type=Path, default=None)
    a = ap.parse_args()
    out = []
    for e in ([a.enemy] if a.enemy else ENEMIES):
        cards = [c for c in e.split("+") if cs.card(c) and cs.hp(c, ENEMY_LEVEL)]
        if not cards:
            continue
        nothing = run(cards, [])
        out.append(f"### {e}  (no answer: {describe({**nothing, 'answer': '(tower only)', 'pos': '-', 'cost': 0})})")
        for r in best_answers(cards, HAND)[:a.top]:
            out.append("    " + describe(r))
    text = "\n".join(out)
    print(text)
    if a.md:
        a.md.write_text("```\n" + text + "\n```\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
