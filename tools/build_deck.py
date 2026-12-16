"""Propose the best 8-card deck from the owned cards and plan upgrades (recommendation only, no clicks).

    python tools/build_deck.py                       # uses data/account_levels.json + data/account_counts.json
    python tools/build_deck.py --top 5 --gold 2000
    python tools/build_deck.py --current "Knight,Archers,Minions,Arrows,Spear Goblins,Giant,Musketeer,Mini P.E.K.K.A"
    python tools/build_deck.py --levels my_levels.json --counts my_counts.json --trophies 1500 --json

--counts is optional/partial: {"have": {card: stock}, "gold": n, "trophies": n}.  The current deck defaults to the
one played in the newest archived matches.  Run with the project root as working directory or anywhere.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from clash_recorder import collection as col  # noqa: E402
from clash_recorder import deckbuilder as db  # noqa: E402

STATE_MD = ROOT / "notes" / "account_state.md"
COUNTS = ROOT / "data" / "account_counts.json"


def deck_from_account_state(path=STATE_MD) -> list:
    """Card names of the '## Battle deck' table in notes/account_state.md."""
    text = Path(path).read_text(encoding="utf-8")
    sec = text.split("## Battle deck", 1)[1].split("\n## ", 1)[0]
    return [m.group(1).strip() for m in re.finditer(r"^\|\s*([A-Za-z.' -]+?)\s*\|\s*\d+\s*\|\s*\d+\s*\|", sec, re.M)
            if m.group(1).strip() not in ("Card",)]


def deck_from_matches(matches: list, last: int = 12) -> list:
    """The deck of the newest archived matches: the 8 cards played most in the last `last` of them, [] when they do not show 8 cards.
    `matches` = brain_deck.load_matches() (oldest first, "ours" = the cards played)."""
    n: dict = {}
    for m in matches[-last:]:
        for c in m["ours"]:
            n[c] = n.get(c, 0) + 1
    top = sorted(n, key=lambda c: -n[c])[:8]
    return top if len(top) == 8 else []


def current_deck() -> list:
    import brain_deck as bd
    return deck_from_matches(bd.load_matches()) or list(bd.CURRENT_DECK)


def scanned_only(account):
    """The account without cards no scan has seen: once a scan exists, entries typed in by hand before it are out of date."""
    if any(c.source == "scan" for c in account.cards.values()):
        account.cards = {n: c for n, c in account.cards.items() if c.source == "scan"}
    return account


PROPOSAL = ROOT / "notes" / "deck_proposal.json"


def build(levels, have, gold, trophies, current, top=5, assume_cards_ok=False, ref_level=4):
    levels, assumptions = db.with_assumed(levels)
    advisor = db.advisor_knowledge()
    arena = col.arena_for_trophies(trophies) if trophies is not None else None
    cur = db.score_deck(current, levels, ref_level, advisor, any(db.kb()[n]["kind"] == "building" for n in levels
                                                                 if n in db.kb()))
    ranked = db.best_decks(levels, ref_level, advisor, top=top)
    best = ranked[0] if ranked else None
    names = [p["name"] for p in best["cards"]] if best else []
    plan = db.plan_upgrades(names, levels, have, gold, ref_level, advisor, assume_cards_ok) if best else None
    plan_cur = db.plan_upgrades(current, levels, have, gold, ref_level, advisor, assume_cards_ok)
    unowned = []
    if arena is not None:
        unowned = [n for n in col.cards_available_in_arena(arena) if n not in levels and n in db.kb()]
    order = db.rank_upgrades(names, levels, have, gold, ref_level, advisor) if best else []
    return {"assumptions": assumptions, "order": order, "arena": arena, "ref_level": ref_level, "advisor": advisor, "current": cur, "ranked": ranked,
            "best": best, "diff": db.compare(cur, best) if best else None, "plan": plan, "plan_current": plan_cur,
            "unowned_in_arena": unowned}


def _plan_text(plan, title):
    out = [title]
    if plan is None:
        return "\n".join(out + ["  (no deck)"])
    for i, s in enumerate(plan["steps"], 1):
        out.append("  %d. %s L%d -> L%d  gold %d, cards %d (stock %s), deck-score gain %+.2f, value %.2f per 1000 gold"
                   % (i, s["card"], s["from"], s["to"], s["gold"], s["need"], s["have"], s["gain"],
                      s["value_per_1000_gold"]))
    if not plan["steps"]:
        out.append("  nothing is affordable right now")
    out.append("  gold spent %d, left %s" % (plan["gold_spent"], plan["gold_left"]))
    for b in plan["blocked"]:
        out.append("  waiting: %s L%d->L%d  %s (value %.2f per 1000 gold)" % (
            b["card"], b["from"], b["to"], b["why"], b["value_per_1000_gold"]))
    return "\n".join(out)


def proposal(res) -> dict:
    """Short JSON for the dashboard: deck, avg elixir, why, swaps vs current, caveats."""
    best, cur, d, adv = res["best"], res["current"], res["diff"], res["advisor"]
    if best is None:
        return {"deck": [], "caveats": ["not enough owned cards"]}
    deck = [{"card": p["name"], "level": p["level"], "cost": p["cost"]} for p in best["cards"]]
    names = [p["name"] for p in best["cards"]]
    wins = [p["name"] for p in best["cards"] if p["win_condition"]]
    why = ["win condition: %s (one only)" % ", ".join(wins),
           "air answer: " + ", ".join(p["name"] for p in best["cards"] if p["air_answer"]),
           "spell: " + ", ".join(p["name"] for p in best["cards"] if p["spell"]),
           "splash/swarm answer: " + ", ".join(p["name"] for p in best["cards"] if p["splash_answer"]),
           "cheap cycle: " + ", ".join(p["name"] for p in best["cards"] if p["cheap"]),
           "score %.2f vs current %.2f (level-weighted strength + role bonuses; formula in deckbuilder.py)" % (
               best["total"], cur["total"])]
    no_rules = [n for n in names if not adv["refs"].get(n)]
    caveats = list(res["assumptions"])
    if no_rules:
        caveats.append("advise.py has no rules for: " + ", ".join(no_rules) + " (it will play them generically)")
    caveats.append("enemy level assumed %d; card roles from memory; scores are heuristics, never tested in a match"
                   % res["ref_level"])
    ru = res["ranked"][1:3]
    if ru and best["total"] - ru[0]["total"] < 0.5:
        caveats.append("the top decks are within %.2f points (near tie); runner-up: %s" % (
            best["total"] - ru[0]["total"], ", ".join(p["name"] for p in ru[0]["cards"])))
    if res["arena"] is not None:
        caveats.append("arena %s derived from trophies with the 2023 table" % res["arena"])
    nxt = next((o for o in res["order"] if o["status"] == "ready"), None)
    return {"deck": deck, "avg_elixir": round(best["avg_elixir"], 2), "score": round(best["total"], 2),
            "runners_up": [{"deck": [p["name"] for p in r["cards"]], "score": round(r["total"], 2)} for r in ru],
            "why": why, "swaps_vs_current": {"out": d["out"], "in": d["in"]},
            "next_upgrade": nxt and {k: nxt[k] for k in ("card", "from", "to", "gold", "need")},
            "upgrade_order": [{k: o[k] for k in ("rank", "card", "from", "to", "gold", "need", "have", "status")}
                              for o in res["order"]],
            "caveats": caveats}


def ai_proposal(levels: dict, current: list, fallback: dict) -> dict:
    """2026-12-07: the deck comes from the learned deck brain (brain_deck.py, trained on archived match results), searched over the
    cards the account file lists with a level (apply_deck.py can only find those in the collection). Same JSON shape as proposal()."""
    try:
        import brain_deck as bd
        brain = bd.DeckBrain()
        owned = [n for n in levels if levels.get(n)]
        ranked = brain.search(owned, levels, top=3)
    except Exception as exc:        # noqa: BLE001  no model / bad data: keep the old proposal, say why
        fallback.setdefault("caveats", []).append("deck brain unavailable (%r); hand-written score used" % exc)
        return fallback
    if not ranked:
        fallback.setdefault("caveats", []).append("deck brain found no legal deck in the owned cards; hand-written score used")
        return fallback
    best = ranked[0]
    cur = brain.score(current, levels) if len(current) == 8 else None
    names = list(best["deck"])
    deck = [{"card": n, "level": levels.get(n), "cost": bd.cost(n)} for n in names]
    return {"deck": deck, "avg_elixir": round(sum(bd.cost(n) for n in names) / 8.0, 2), "score": round(best["win"], 3),
            "source": "brain_deck",
            "runners_up": [{"deck": list(r["deck"]), "score": round(r["win"], 3)} for r in ranked[1:]],
            "why": ["learned deck brain: predicted win %.0f%% [95%% %.0f-%.0f%%] vs the recent opponent pool" % (
                        100 * best["win"], 100 * best["lo"], 100 * best["hi"])]
                   + (["current deck predicted %.0f%%" % (100 * cur["win"])] if cur else []),
            "swaps_vs_current": {"out": [n for n in current if n not in names], "in": [n for n in names if n not in current]},
            "next_upgrade": fallback.get("next_upgrade"), "upgrade_order": fallback.get("upgrade_order", []),
            "caveats": ["trained on few matches (see brain_deck report); retrain after each session with tools/train_brain_deck.py"]}


DECK_SIM = ROOT / "data" / "deck_sim.json"


def tested_proposal(levels: dict, current: list, fallback: dict, path=DECK_SIM) -> dict:
    """The deck to play: the current one unless a deck of owned cards beat it in simulated matches at the account's levels
    (tools/deck_sim.py own) by more than luck explains (gained - lost >= 1.64 * sqrt(gained + lost)). Same JSON shape as proposal()."""
    import brain_deck as bd
    caveats, rows, best, why = [], [], None, []
    try:
        doc = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        doc = None
    if doc is None or sorted(doc["current"]) != sorted(current):
        caveats.append("no simulated deck test for the current deck: run python tools/deck_sim.py own (about an hour of CPU)")
    else:
        changed = [c for c, lv in doc["levels"].items() if levels.get(c) != lv]
        if changed:
            caveats.append("levels changed since the deck test: " + ", ".join(changed))
        rows = sorted((r for r in doc["decks"] if all(c in levels for c in r["deck"])), key=lambda r: -r["wins"])
        beat = [r for r in rows if r["gained"] - r["lost"] >= max(1.0, 1.64 * (r["gained"] + r["lost"]) ** .5)]
        best = beat[0] if beat else None
        cur = next((r for r in rows if sorted(r["deck"]) == sorted(current)), None)
        if cur:
            why.append("current deck won %d of %d simulated matches" % (cur["wins"], cur["n"]))
        if best:
            why.insert(0, "won %d of %d simulated matches, %d more than the current deck on the same seeds" % (
                best["wins"], best["n"], best["gained"] - best["lost"]))
        else:
            why.append("no tested deck beat it by more than luck explains")
        caveats.append("simulated against scripted opponents; not tested in real matches")
    names = list(best["deck"]) if best else list(current)
    return {"deck": [{"card": n, "level": levels.get(n), "cost": bd.cost(n)} for n in names],
            "avg_elixir": round(sum(bd.cost(n) for n in names) / 8.0, 2), "score": round(best["wins"] / best["n"], 3) if best else None,
            "source": "deck_sim", "why": why or ["keeping the deck you play now"],
            "runners_up": [{"deck": r["deck"], "score": round(r["wins"] / r["n"], 3)} for r in rows if r["deck"] != names][:3],
            "swaps_vs_current": {"out": [n for n in current if n not in names], "in": [n for n in names if n not in current]},
            "next_upgrade": fallback.get("next_upgrade"), "upgrade_order": fallback.get("upgrade_order", []), "caveats": caveats}


def summary_line(prop: dict) -> str:
    if not prop.get("deck"):
        return "DECK: no proposal (not enough owned cards)"
    sw = prop["swaps_vs_current"]
    return "DECK: %s | avg elixir %.2f | swaps: out %s, in %s | %d caveats" % (
        ", ".join(c["card"] for c in prop["deck"]), prop["avg_elixir"], "+".join(sw["out"]) or "none",
        "+".join(sw["in"]) or "none", len(prop["caveats"]))


def report(res) -> str:
    adv = res["advisor"]
    out = ["== What advise.py knows (read-only scan of advise.py) =="]
    out.append("  win conditions it can push with: %s" % (", ".join(adv["push_cards"]) or "none found"))
    for k in ("RANGED", "SUPPORT_ORDER", "KITERS", "KITE_TYPES", "SKELETON_TARGETS", "SMALL_SPELLS",
              "WALL_BREAKER_ANSWERS", "NO_PULL_CARDS", "PULL_TYPES"):
        if k in adv["lists"]:
            out.append("  %-20s %s" % (k, ", ".join(adv["lists"][k])))
    out.append("  cards named in advise.py (line count): " + ", ".join(
        "%s %d" % (n, c) for n, c in sorted(adv["refs"].items(), key=lambda kv: -kv[1])))
    for a in res["assumptions"]:
        out.append("  ASSUMPTION: " + a)
    out.append("  reference level of the enemy (assumption): %d; arena from trophies: %s" % (res["ref_level"], res["arena"]))
    out.append("")
    out.append(db.format_score(res["current"], "== CURRENT DECK =="))
    out.append("")
    if res["best"] is None:
        out.append("not enough owned cards for a deck")
        return "\n".join(out)
    out.append(db.format_score(res["best"], "== PROPOSED DECK =="))
    d = res["diff"]
    out.append("\n  change: out %s, in %s, score %+.2f" % (d["out"] or "-", d["in"] or "-", d["score_delta"]))
    out.append("\n== RUNNERS-UP ==")
    for r in res["ranked"][1:]:
        out.append("  %.2f  %s  (avg %.2f)%s" % (r["total"], ", ".join("%s L%d" % (p["name"], p["level"])
                                                                       for p in r["cards"]), r["avg_elixir"],
                                                 "  VIOLATIONS" if r["violations"] else ""))
    out.append("")
    out.append(_plan_text(res["plan"], "== UPGRADE PLAN for the proposed deck =="))
    out.append("")
    out.append(_plan_text(res["plan_current"], "== UPGRADE PLAN if you keep the current deck =="))
    if res["unowned_in_arena"]:
        out.append("\nCards that unlock by this arena (2023 table) but are not owned: " + ", ".join(res["unowned_in_arena"]))
    return "\n".join(out)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--levels", type=Path, default=col.ACCOUNT_PATH)
    ap.add_argument("--counts", type=Path, default=COUNTS)
    ap.add_argument("--current", help="comma separated card names (default: the deck of the newest archived matches)")
    ap.add_argument("--gold", type=int)
    ap.add_argument("--trophies", type=int)
    ap.add_argument("--ref-level", type=int, help="assumed enemy card level (default: enemy_level_default)")
    ap.add_argument("--top", type=int, default=5)
    ap.add_argument("--assume-cards-ok", action="store_true", help="treat cards with unknown stock as enough")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--no-write", action="store_true", help="do not write notes/deck_proposal.json")
    ap.add_argument("--out", type=Path, default=PROPOSAL)
    ap.add_argument("--rules", action="store_true", help="old hand-written deck score instead of the simulated deck test")
    ap.add_argument("--brain", action="store_true", help="old learned deck brain (no evidence on cards the bot never played)")
    a = ap.parse_args(argv)
    account = scanned_only(col.load_account(a.levels))
    levels = account.levels()
    doc = json.loads(Path(a.levels).read_text(encoding="utf-8"))
    ref = a.ref_level or int(doc.get("enemy_level_default", 4))
    counts = json.loads(a.counts.read_text(encoding="utf-8")) if a.counts and a.counts.exists() else {}
    have = {n: c.have for n, c in account.cards.items() if c.have is not None}
    have = {**counts.get("have", {}), **have}        # the scan's stock wins over the hand-typed file
    gold = a.gold if a.gold is not None else (account.gold if account.gold is not None else counts.get("gold"))
    trophies = a.trophies if a.trophies is not None else counts.get("trophies")
    current = [s.strip() for s in a.current.split(",")] if a.current else current_deck()
    missing = [n for n in current if n not in db.with_assumed(levels)[0]]
    if missing:
        print("current deck has cards without a level: %s" % missing, file=sys.stderr)
        return 2
    res = build(levels, have, gold, trophies, current, a.top, a.assume_cards_ok, ref)
    prop = proposal(res)
    if a.brain:
        prop = ai_proposal(levels, current, prop)
    elif not a.rules:
        prop = tested_proposal(levels, current, prop)
        order = db.rank_upgrades([c["card"] for c in prop["deck"]], levels, have, gold, ref)
        prop["upgrade_order"] = [{k: o[k] for k in ("rank", "card", "from", "to", "gold", "need", "have", "status")} for o in order]
        nxt = next((o for o in order if o["status"] == "ready"), None)
        prop["next_upgrade"] = nxt and {k: nxt[k] for k in ("card", "from", "to", "gold", "need")}
    if not a.no_write:
        a.out.write_text(json.dumps(prop, indent=1, ensure_ascii=False), encoding="utf-8")
    if a.json:
        print(json.dumps({k: res[k] for k in ("arena", "diff", "unowned_in_arena")}, indent=1, default=str))
        print(json.dumps({"best": [p["name"] for p in res["best"]["cards"]] if res["best"] else None,
                          "plan": res["plan"], "plan_current": res["plan_current"]}, indent=1, default=str))
    else:
        print(report(res))
    print(summary_line(prop))       # last stdout line: the dashboard shows it
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
