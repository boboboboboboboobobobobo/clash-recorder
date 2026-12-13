"""Validate data/cards_knowledge/interactions.json and hold the single source of the COMPUTED facts.

    python tools/check_interactions.py            # exit 0 when everything passes, 1 otherwise

compute_card(name, facts, tower_dmg) derives, from data/card_facts.json alone (stats at level 11, equal-level matchups):
    one_shot_by      spells whose single hit kills every unit of the card (hp + shield per unit; the card dies completely only if all
                     units sit inside the spell radius)
    survives         the same spells when they do NOT kill: hit points left
    spell_plus_tower spells that leave at most 2 tower hits of hit points (princess tower level 11, TOWER_HIT_DMG)
    combo_kills      pairs of instant spells (total <= 6 elixir) that kill a card neither kills alone
    free_hits        ranged troops/buildings (range >= 4): volleys they land on a walking melee unit before it reaches them
    one_shots        (spells) the cards the spell kills in one cast, with the elixir trade
    trade / duel     for every counter entry: elixir difference and a stat-only time-to-kill comparison
tools/build_interactions.py writes the file; this module recomputes the same numbers and compares them, so a stale or hand-edited
computed entry fails the check."""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FACTS = ROOT / "data" / "card_facts.json"
SPELLS_KB = ROOT / "data" / "cards_knowledge" / "spells_buildings.json"
OUT = ROOT / "data" / "cards_knowledge" / "interactions.json"

LEVEL = 11
# ASSUMPTION: princess tower level 11 = 3052 hp, damage 50 * 3052 / 1400 (crsim.cards.tower_stats scales 50 dmg at 1400 hp) = 109 per hit, 0.8 s.
TOWER_HIT_DMG = 109
TOWER_HIT_S = 0.8
INSTANT = ["Arrows", "Barbarian Barrel", "Fireball", "Giant Snowball", "Party Rocket", "Rocket", "Royal Delivery", "The Log", "Zap"]
MELEE_REF = ["Giant", "Golem", "Hog Rider", "Knight", "Valkyrie", "Mini P.E.K.K.A", "P.E.K.K.A", "Prince", "Mega Knight", "Lumberjack",
             "Bandit", "Royal Giant", "Goblin Giant", "Electro Giant", "Giant Skeleton", "Battle Ram"]
SOURCES = {"computed", "general knowledge"}
CONFS = {"low", "medium", "high"}
_RANK = {"low": 0, "medium": 1, "medium-high": 1, "high": 2}


def load_facts() -> dict:
    return json.loads(FACTS.read_text(encoding="utf-8"))["cards"]


def load_tower_dmg() -> dict:
    kb = json.loads(SPELLS_KB.read_text(encoding="utf-8"))["cards"]
    out = {}
    for n, c in kb.items():
        v = (c.get("tower_damage_pct") or {}).get("crown_tower_dmg_l11")
        if isinstance(v, (int, float)) and v > 0:
            out[n] = float(v)
    return out


def conf_of(facts: dict, *names: str) -> str:
    r = min(_RANK.get(facts[n]["conf"], 0) for n in names)
    return ["low", "medium", "high"][r]


def ehp(c: dict) -> float:
    return float((c.get("hp") or 0) + (c.get("shield") or 0))


def _can_hit(spell: dict, target: dict) -> bool:
    return not (spell["targets"] == "ground" and target["flying"])


def _killable(c: dict) -> bool:
    return c["type"] != "spell" and bool(c.get("hp"))


def dps(c: dict):
    if not c.get("dmg") or not c.get("hit_s") or c["type"] == "spell":
        return None
    return c["dmg"] * (c.get("count") or 1) / c["hit_s"]


def duel(counter: dict, target: dict):
    """Stat-only time-to-kill: seconds for the counter's units to kill the target's units and vice versa (all bodies, no splash, no
    range, no tower, no movement). None when either side has no damage race (spell, no dps)."""
    dc, dt = dps(counter), dps(target)
    if not dc or not dt or not _killable(counter) or not _killable(target):
        return None
    t_target = ehp(target) * (target.get("count") or 1) / dc
    t_counter = ehp(counter) * (counter.get("count") or 1) / dt
    return {"counter_kills_target_s": round(t_target, 1), "target_kills_counter_s": round(t_counter, 1),
            "stats_favour_counter": t_target < t_counter,
            "note": "all bodies, single-target dps, no splash/range/movement/tower"}


def free_hits(r: dict, m: dict):
    """Volleys ranged unit r lands on walking melee unit m before contact (m walks straight at r from just inside r's range)."""
    if not (r["range"] and r["range"] >= 4 and r.get("dmg") and r.get("hit_s")) or r["type"] == "spell":
        return None
    if m["flying"] or not m.get("hp") or not m.get("speed") or (m.get("range") or 9) > 1.7 or r["targets"] == "air":
        return None
    gap = r["range"] - m["range"]
    if gap <= 0:
        return None
    t = gap / m["speed"]
    n = int(t // r["hit_s"]) + 1
    dmg = n * r["dmg"]
    return {"card": m["name"], "gap_tiles": round(gap, 2), "walk_s": round(t, 2), "free_hits": n, "free_damage": round(dmg, 1),
            "pct_of_hp": round(100 * dmg / ehp(m), 1),
            "note": "straight walk, first hit on entering range, ignores wind-up, deploy time and charge speed-ups"}


def _entry(facts, names, **kw):
    return {**kw, "source": "computed", "confidence": conf_of(facts, *names)}


def compute_card(name: str, facts: dict, tower_dmg: dict) -> dict:
    c = facts[name]
    out = {"one_shot_by": [], "survives": [], "spell_plus_tower": [], "combo_kills": [], "free_hits": [], "one_shots": []}
    if _killable(c):
        e = ehp(c)
        for s in INSTANT:
            sp = facts[s]
            if not _can_hit(sp, c):
                continue
            d = sp["dmg"]
            if d >= e:
                out["one_shot_by"].append(_entry(facts, [name, s], card=s, spell_dmg=d, target_ehp_per_unit=e, trade_elixir=c["cost"] - sp["cost"],
                                                 whole_card_dies_only_if_all_units_in_radius=(c.get("count") or 1) > 1))
            else:
                left = e - d
                out["survives"].append(_entry(facts, [name, s], card=s, spell_dmg=d, hp_left=left, pct_left=round(100 * left / e, 1)))
                hits = math.ceil(left / TOWER_HIT_DMG)
                if hits <= 2 and (c.get("count") or 1) == 1:
                    out["spell_plus_tower"].append(_entry(facts, [name, s], card=s, spell_dmg=d, hp_left=left, tower_hits=hits,
                                                          tower_hit_dmg=TOWER_HIT_DMG,
                                                          note="then the princess tower needs this many hits (0.8 s each); single-body cards only"))
        for i, a in enumerate(INSTANT):
            for b in INSTANT[i + 1:]:
                A, B = facts[a], facts[b]
                if not (_can_hit(A, c) and _can_hit(B, c)) or A["cost"] + B["cost"] > 6:
                    continue
                if A["dmg"] < e and B["dmg"] < e and A["dmg"] + B["dmg"] >= e and "Party Rocket" not in (a, b):
                    out["combo_kills"].append(_entry(facts, [name, a, b], cards=[a, b], total_dmg=A["dmg"] + B["dmg"], cost=A["cost"] + B["cost"]))
        for mname in MELEE_REF:
            r = free_hits(c, facts[mname])
            if r:
                out["free_hits"].append(_entry(facts, [name, mname], **r))
    if c["type"] == "spell" and name in INSTANT:
        for n2, c2 in facts.items():
            if _killable(c2) and _can_hit(c, c2) and c["dmg"] >= ehp(c2):
                out["one_shots"].append(_entry(facts, [name, n2], card=n2, trade_elixir=c2["cost"] - c["cost"], units=c2.get("count") or 1))
    return out


def counter_numbers(card: str, counter: str, facts: dict) -> dict:
    d = {"trade_elixir": facts[card]["cost"] - facts[counter]["cost"]}
    du = duel(facts[counter], facts[card])
    if du:
        d["duel"] = du
    return d


COMPUTED_KEYS = ["one_shot_by", "survives", "spell_plus_tower", "combo_kills", "free_hits", "one_shots"]
REF_KEYS = ("card", "cards", "counter", "with")


def _walk_refs(x, path, found):
    if isinstance(x, dict):
        for k, v in x.items():
            if k in REF_KEYS:
                for n in (v if isinstance(v, list) else [v]):
                    found.append((path + "/" + k, n))
            _walk_refs(v, path + "/" + k, found)
    elif isinstance(x, list):
        for i, v in enumerate(x):
            _walk_refs(v, f"{path}[{i}]", found)


def _walk_entries(x, path, found):
    if isinstance(x, dict):
        if "source" in x:
            found.append((path, x))
        for k, v in x.items():
            _walk_entries(v, path + "/" + k, found)
    elif isinstance(x, list):
        for i, v in enumerate(x):
            _walk_entries(v, f"{path}[{i}]", found)


def validate(path: Path = OUT, facts: dict | None = None) -> list[str]:
    errs: list[str] = []
    facts = facts or load_facts()
    if not path.exists():
        return [f"missing {path}"]
    data = json.loads(path.read_text(encoding="utf-8"))
    cards = data.get("cards", {})
    for n in facts:
        if n not in cards:
            errs.append(f"card missing: {n}")
    for n in cards:
        if n not in facts:
            errs.append(f"unknown card entry: {n}")
    tower = load_tower_dmg()
    for n, ent in cards.items():
        if n not in facts:
            continue
        c = facts[n]
        refs: list = []
        _walk_refs(ent, n, refs)
        for p, r in refs:
            if r not in facts:
                errs.append(f"{p}: referenced card does not exist: {r!r}")
        ents: list = []
        _walk_entries(ent, n, ents)
        for p, e in ents:
            if e["source"] not in SOURCES:
                errs.append(f"{p}: bad source {e['source']!r}")
            if e.get("confidence") not in CONFS:
                errs.append(f"{p}: bad confidence {e.get('confidence')!r}")
        if not ent.get("placement"):
            errs.append(f"{n}: no placement note")
        if c["type"] == "spell":
            if not ent.get("spell_value"):
                errs.append(f"{n}: spell without spell_value")
        elif not ent.get("counters", {}).get("hard"):
            errs.append(f"{n}: no hard counter")
        if not ent.get("synergies") and c["type"] != "spell":
            errs.append(f"{n}: no synergies")
        # computed facts reproduce
        want = compute_card(n, facts, tower)
        for k in COMPUTED_KEYS:
            if ent.get(k, []) != want[k]:
                errs.append(f"{n}: computed section {k} does not reproduce from card_facts.json")
        for strength in ("hard", "soft"):
            for e in ent.get("counters", {}).get(strength, []):
                if e["card"] in facts:
                    exp = counter_numbers(n, e["card"], facts)
                    for k, v in exp.items():
                        if e.get(k) != v:
                            errs.append(f"{n}: counter {e['card']} {k} {e.get(k)!r} != {v!r}")
        if n in tower:
            sv = [e for e in ent.get("spell_value", []) if e.get("kind") == "crown_tower_damage"]
            if not sv or sv[0].get("crown_tower_dmg_l11") != tower[n]:
                errs.append(f"{n}: crown tower damage entry missing or differs from spells_buildings.json")
        if ent.get("cost") != c["cost"] or ent.get("type") != c["type"]:
            errs.append(f"{n}: cost/type differ from card_facts.json")
    return errs


def coverage(path: Path = OUT) -> dict:
    data = json.loads(path.read_text(encoding="utf-8"))
    ents: list = []
    _walk_entries(data["cards"], "", ents)
    n_comp = sum(1 for _, e in ents if e["source"] == "computed")
    return {"cards": len(data["cards"]), "entries": len(ents), "computed": n_comp, "general_knowledge": len(ents) - n_comp}


def main() -> int:
    errs = validate()
    if errs:
        print(f"{len(errs)} problem(s):")
        for e in errs[:80]:
            print("  -", e)
        return 1
    print("interactions.json OK", coverage())
    return 0


if __name__ == "__main__":
    sys.exit(main())
