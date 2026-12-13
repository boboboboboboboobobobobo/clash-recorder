"""Build data/cards_knowledge/interactions.json from data/card_facts.json (stats), tools/interactions_knowledge.py (hand-written general
knowledge) and the counter lists already in data/cards_knowledge/*.json.   python tools/build_interactions.py   (never touches the game)"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_interactions as CI  # noqa: E402
from interactions_knowledge import RAW  # noqa: E402

KB_FILES = ("ground_troops", "air_champions", "spells_buildings")


def parse_raw() -> dict:
    out = {}
    for line in RAW.strip().splitlines():
        name, rest = line.split(" :: ", 1)
        d = {}
        for part in rest.split(" || "):
            k, v = part.split("=", 1)
            d.setdefault(k.strip(), []).append(v.strip())
        out[name.strip()] = d
    return out


def gk(conf: str, **kw) -> dict:
    return {**kw, "source": "general knowledge", "confidence": conf}


def repo_lists() -> dict:
    res: dict = {}
    for f in KB_FILES:
        d = json.loads((CI.ROOT / "data" / "cards_knowledge" / f"{f}.json").read_text(encoding="utf-8"))["cards"]
        for n, c in d.items():
            res.setdefault(n, {"hard": [], "soft": [], "file": f, "conf": c.get("confidence", "low")})
            for s in ("hard", "soft"):
                res[n][s] += [x for x in c.get(f"{s}_counters", []) if isinstance(x, str)]
    return res


def build() -> dict:
    facts = CI.load_facts()
    tower = CI.load_tower_dmg()
    raw = parse_raw()
    repo = repo_lists()
    cards = {}
    for name, c in facts.items():
        k = raw.get(name, {})
        conf = (k.get("conf") or ["medium"])[0]
        ent = {"type": c["type"], "cost": c["cost"], "stats_confidence": CI.conf_of(facts, name)}
        ent.update(CI.compute_card(name, facts, tower))
        counters = {"hard": [], "soft": []}
        mine = set()
        for s in ("hard", "soft"):
            for cn in [x.strip() for v in k.get(s, []) for x in v.split(",") if x.strip() and x.strip() != "-"]:
                if cn in mine:
                    continue
                mine.add(cn)
                counters[s].append(gk(conf, card=cn, **CI.counter_numbers(name, cn, facts)))
        ent["counters"] = counters
        # counters from the repo's older knowledge files that this file does not already list (names that are real cards only)
        extra = []
        r = repo.get(name)
        if r:
            for s in ("hard", "soft"):
                for cn in r[s]:
                    if cn in facts and cn not in mine and cn != name:
                        mine.add(cn)
                        extra.append(gk("low", card=cn, strength=s, origin=f"data/cards_knowledge/{r['file']}.json", **CI.counter_numbers(name, cn, facts)))
        ent["repo_counters"] = extra
        ent["kiting"] = [gk(conf, text=t) for t in k.get("kite", [])]
        ent["distraction"] = [gk(conf, text=t) for t in k.get("pull", [])]
        if c["targets"] == "buildings":
            pulls = sorted(({"card": n2, "cost": c2["cost"], "trade_elixir": c["cost"] - c2["cost"]} for n2, c2 in facts.items()
                            if c2["type"] == "building" and c2["cost"] <= c["cost"]), key=lambda x: (x["cost"], x["card"]))
            ent["distraction"].insert(0, CI._entry(facts, [name], kind="building_targeter", cannot_be_pulled_by="troops",
                                                   pulled_by_buildings=pulls,
                                                   note="targets buildings only (card_facts): any building closer than the tower pulls it"))
        sv = [gk(conf, kind="spell_use", text=t) for t in k.get("spell", [])] + [gk(conf, kind="bait", text=t) for t in k.get("bait", [])]
        if c["type"] == "spell":
            if name in tower:
                sv.insert(0, CI._entry(facts, [name], kind="crown_tower_damage", crown_tower_dmg_l11=tower[name],
                                       tower_hits_equivalent=round(tower[name] / CI.TOWER_HIT_DMG, 2),
                                       note="read from spells_buildings.json; tower-hit equivalent uses the 109 dmg level-11 princess tower assumption"))
            if c["dmg"]:
                sv.insert(0, CI._entry(facts, [name], kind="break_even", spell_cost=c["cost"], note="a hit pays when the units it kills cost more than this "
                                       "(see one_shots for single-cast kills with the elixir trade)"))
        ent["spell_value"] = sv
        ent["synergies"] = [gk(conf, card=cn) for v in k.get("syn", []) for cn in [x.strip() for x in v.split(",")] if cn]
        ent["ability"] = [gk(conf, kind="ability", text=t) for t in k.get("ability", [])] + [gk("low", kind="evolution", text=t) for t in k.get("evo", [])]
        ent["placement"] = [gk(conf, text=t) for t in k.get("place", [])]
        cards[name] = ent
    meta = {
        "built_by": "tools/build_interactions.py",
        "validate_with": "tools/check_interactions.py",
        "level_assumption": "all stats are level 11 (data/card_facts.json) and equal-level matchups are assumed; an opponent at a higher level breaks one-shot facts",
        "tower_assumption": f"princess tower hit = {CI.TOWER_HIT_DMG} dmg every {CI.TOWER_HIT_S} s (level 11, scaled from 50 dmg at 1400 hp as crsim does); not verified online",
        "source_values": {"computed": "derived from data/card_facts.json by tools/check_interactions.py compute_card (re-checked on every run)",
                          "general knowledge": "hand-written (tools/interactions_knowledge.py) or imported from older repo knowledge files; not verified in a live match"},
        "confidence_values": ["low", "medium", "high"],
        "conventions": {"trade_elixir": "target cost minus counter cost; positive favours the defender",
                        "one_shot_by": "per-unit hp + shield vs one instant spell; swarms die entirely only if every body is inside the radius",
                        "combo_kills / spell_plus_tower": "damage adds up; tower hits 0.8 s apart so the unit must stay in tower range"},
        "n_cards": len(cards),
    }
    return {"_meta": meta, "cards": cards}


def main() -> int:
    data = build()
    CI.OUT.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print("wrote", CI.OUT, CI.coverage())
    return 0


if __name__ == "__main__":
    sys.exit(main())
