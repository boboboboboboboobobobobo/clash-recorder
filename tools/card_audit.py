"""Round 19: check every playable card of data/card_facts.json against the three consumers (cardlogic.py, advise.py, crsim/).

    python tools/card_audit.py [--facts data/card_facts.json] [--md notes/card_audit_consumers.md]
    CR_ROOT=<another repo copy> python tools/card_audit.py --facts <this repo>/data/card_facts.json     # judge an older copy by the same table

Per card and consumer, a list of problems (empty = consistent with the facts table):
  cardlogic  no data (generic profile), cost, kind (troop / champion / building / spell), targets buildings-only, flying, win-condition flag
             (buildings-only troops), lifetime of buildings, a buildings-only troop that `can_defend`
  advise     is_spell_card / is_building_type wrong, a building it would not use against a building-targeting win condition it can hit
             (round 19: r19_building_ok; before: only the hard-coded Goblin Cage), a building-targeting win condition it does not treat as one
  crsim      no spec (the planner never plays it), kind, hit points off by > 25 % at level 11, buildings-only, flying, building lifetime, the
             round-19 mechanics (kamikaze Battle Ram, Furnace a troop, Goblin Hut spawns, spell numbers > 0 for damage spells)."""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(os.environ.get("CR_ROOT") or Path(__file__).resolve().parent.parent)
sys.path.insert(0, str(ROOT))

import advise  # noqa: E402
import cardlogic as cl  # noqa: E402
from crsim import cards as C  # noqa: E402

KB = json.loads((ROOT / "cards.json").read_text(encoding="utf-8"))


def check(facts: dict) -> dict:
    out = {}
    r19 = hasattr(advise, "r19_building_ok")
    for n, f in facts.items():
        pr = {"cardlogic": [], "advise": [], "crsim": []}
        p = cl.profile(n, KB)
        typ = f["type"]
        if p.source == "generic":
            pr["cardlogic"].append("no data")
        if f.get("cost") is not None and abs(p.cost - f["cost"]) > 0.01:
            pr["cardlogic"].append(f"cost {p.cost:g} (facts {f['cost']:g})")
        kind_ok = p.kind == typ or (typ in ("troop", "champion") and p.kind in ("troop", "champion"))
        if not kind_ok:
            pr["cardlogic"].append(f"kind {p.kind} (facts {typ})")
        if typ in ("troop", "champion"):
            if p.buildings_only != (f["targets"] == "buildings"):
                pr["cardlogic"].append(f"buildings_only {p.buildings_only} (facts targets {f['targets']})")
            if f["targets"] == "buildings" and "win_condition" in f["tags"] and not p.is_wincon:
                pr["cardlogic"].append("not a win condition")
            if p.buildings_only and p.can_defend:
                pr["cardlogic"].append("buildings-only troop can_defend")
            if bool(f.get("flying")) != bool(p.flying):
                pr["cardlogic"].append(f"flying {p.flying} (facts {f.get('flying')})")
        if typ == "building" and f.get("lifetime_s") and p.lifetime and abs(p.lifetime - f["lifetime_s"]) > 1.0:
            pr["cardlogic"].append(f"lifetime {p.lifetime:g} (facts {f['lifetime_s']:g})")
        # advise
        if bool(advise.is_spell_card(n)) != (typ == "spell"):
            pr["advise"].append(f"is_spell_card {advise.is_spell_card(n)}")
        if bool(advise.is_building_type(n)) != (typ == "building"):
            pr["advise"].append(f"is_building_type {advise.is_building_type(n)}")
        if typ == "building" and f.get("building_kind") in ("defensive", "spawner") and not f.get("anywhere"):
            uses = advise.r19_building_ok(n, "Giant") if r19 else n == "Goblin Cage"
            if not uses:
                pr["advise"].append("never used as the building answer to a Giant / Hog")
        if typ in ("troop", "champion") and f["targets"] == "buildings" and "win_condition" in f["tags"] and (f.get("cost") or 0) >= 3:
            known = advise.r19_is_bwc(n) if r19 else (n in getattr(advise, "PULL_TYPES", set()) or n in getattr(advise, "LOCK_TANKS", set()))
            if not known:
                pr["advise"].append("building-targeting win condition not recognised")
            elif not r19 and n not in getattr(advise, "PULL_TYPES", set()):
                pr["advise"].append("recognised as a tank but no building pull rule (only Giant / Hog Rider had one)")
        # crsim
        cs = C.card_spec(n, 11)
        if cs is None:
            if n != "Mirror":
                pr["crsim"].append("no spec (planner never plays it)")
        else:
            ck = "troop" if typ in ("troop", "champion") else typ
            if cs.kind != ck:
                pr["crsim"].append(f"kind {cs.kind} (facts {typ})")
            if cs.units:
                u = cs.units[0][0]
                if f.get("hp") and u.hp and abs(u.hp - (f["hp"] + (f.get("shield") or 0))) / (f["hp"] + (f.get("shield") or 0)) > 0.25:
                    pr["crsim"].append(f"hp {u.hp:.0f} (facts {f['hp']:.0f}{'+' + str(f['shield']) if f.get('shield') else ''})")
                if typ != "building" and u.bonly != (f["targets"] == "buildings") and not (n == "Goblinstein"):
                    pr["crsim"].append(f"bonly {u.bonly}")
                if bool(u.flying) != bool(f.get("flying")):
                    pr["crsim"].append(f"flying {u.flying}")
                if typ == "building" and f.get("lifetime_s") and u.lifetime and abs(u.lifetime - f["lifetime_s"]) > 1.0:
                    pr["crsim"].append(f"lifetime {u.lifetime:g} (facts {f['lifetime_s']:g})")
                if n == "Battle Ram" and not getattr(u, "kamikaze", False):
                    pr["crsim"].append("keeps hitting (it breaks on its first building hit)")
                if (f.get("dmg") or 0) > 0 and u.dmg <= 0 and typ != "building":
                    pr["crsim"].append("deals no damage")
            elif cs.spell is not None and "utility_spell" not in f["tags"] and (cs.spell.dmg or 0) <= 0 and not cs.spell.spawn:
                pr["crsim"].append("spell deals no damage")
        out[n] = pr
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--facts", type=Path, default=Path(__file__).resolve().parent.parent / "data" / "card_facts.json")
    ap.add_argument("--md", type=Path, default=None)
    ap.add_argument("--json", type=Path, default=None)
    a = ap.parse_args()
    facts = json.loads(a.facts.read_text(encoding="utf-8"))["cards"]
    res = check(facts)
    L = [f"# Card audit against the consumers ({ROOT})", "", f"{len(facts)} cards; problems per consumer:", ""]
    for c in ("cardlogic", "advise", "crsim"):
        bad = {n: v[c] for n, v in res.items() if v[c]}
        L.append(f"- {c}: {len(bad)} cards")
    L += ["", "| card | cardlogic | advise | crsim |", "|---|---|---|---|"]
    for n, v in res.items():
        if any(v.values()):
            L.append(f"| {n} | {'; '.join(v['cardlogic'])} | {'; '.join(v['advise'])} | {'; '.join(v['crsim'])} |")
    txt = "\n".join(L) + "\n"
    print(txt)
    if a.md:
        a.md.write_text(txt, encoding="utf-8")
    if a.json:
        a.json.write_text(json.dumps(res, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
