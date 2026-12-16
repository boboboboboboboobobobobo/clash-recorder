"""Deck builder and upgrade planner (standard library + the project's data files only; never touches the game).

Inputs: owned cards with levels (data/account_levels.json, see collection.py), card roles (cards.json, written from
Claude's memory 2026-11-25), card stats (cardstats.py, RoyaleAPI data of 2023-10-18), unlock/upgrade tables
(data/unlocks.json).  Output: the best 8-card deck among the OWNED cards with a printed score breakdown.

What the score is (everything is a labeled HEURISTIC; none of the weights was fitted to match results):
  strength  sum over cards of ROLE_WEIGHT[role] * level_factor, level_factor = stat(level)/stat(ref_level), clamped
            to [0.5, 2.0]; stat = hit points (troops/buildings) or damage (spells) from cardstats; ref_level = the
            assumed enemy level (account_levels.json "enemy_level_default", a guess).  The data gives about +10% per level.
  roles     +BONUS each for: one win condition, a spell, an air answer (a unit that hits air), a ground answer, a building
            (only when the pool has one), two cheap (<=2 elixir) cycle cards (half for one), a swarm answer (small spell),
            a tank killer (a unit with >= TANK_KILLER_DPS damage/s), and -PENALTY if a tank win condition has fewer than
            two support cards behind it, or if there are more than 2 spells.
  hard      violations (deck unusable, -1000): not exactly one win condition; average elixir outside 3.0-4.2; no air
            answer; no spell; no splash/swarm answer (a card with an area radius in cardstats: Arrows, Fireball,
            Valkyrie...); no cheap (<=2 elixir) cycle card.  Soft: mild pull toward 3.6 average.
  assumed   ASSUMED_OWNED = cards the user says they own whose level is unknown (Valkyrie, level 3 = the rare start
            level in this account's tables; ASSUMPTION flagged in every output).  Real levels in account_levels.json win.
  advisor   +ADVISOR_CARD per card the advisor has rules for (a tie-breaker); -ADVISOR_NO_WINCON when the win condition is
            one advise.py does not know how to push with (its push logic is written for the Giant).
Not modeled: counters to specific enemy decks, synergy beyond the above, the elixir-cost of the real opponent meta, evolutions.
"""
from __future__ import annotations

import ast
import itertools
import json
import re
from pathlib import Path
from typing import Optional

from . import cardstats as cs
from . import collection as col

ROOT = Path(__file__).resolve().parent.parent
CARDS_JSON = ROOT / "cards.json"
ADVISE_PY = ROOT / "advise.py"

DECK_SIZE = 8
ELIXIR_MIN, ELIXIR_MAX, ELIXIR_TARGET = 3.0, 4.2, 3.6
TANK_KILLER_DPS = 150.0
BONUS = 2.0
PENALTY_SUPPORT = 2.0
PENALTY_SPELLS = 1.0
ELIXIR_PULL = 1.5
ADVISOR_CARD = 0.15
ADVISOR_NO_WINCON = 1.5
LF_MIN, LF_MAX = 0.5, 2.0
FALLBACK_PER_LEVEL = 1.10      # used only when cardstats has no stat for a card (labeled: ~ +10% per level)
# primary role -> weight (ASSUMPTION: rough importance of a slot, higher for the card that decides games)
ROLE_PRIORITY = [("win_condition", 2.0), ("tank", 1.2), ("mini_tank", 1.2), ("tank_killer", 1.2), ("ranged", 1.3),
                 ("support", 1.3), ("air", 1.1), ("spell_big", 1.1), ("spell_small", 1.0),
                 ("defensive_building", 0.9), ("swarm", 0.8), ("cheap", 0.8)]
DEFAULT_ROLE_WEIGHT = 1.0
ASSUMED_OWNED = {"Valkyrie": 3}   # owned per the user (2026-11-26), level not read yet: ASSUMPTION, level 3
MAX_COMBOS = 400_000

_KB = {}


def with_assumed(levels: dict) -> tuple[dict, list]:
    """(levels + ASSUMED_OWNED cards not already present, list of assumption strings)."""
    out, notes = dict(levels), []
    for n, lv in ASSUMED_OWNED.items():
        if n not in out:
            out[n] = lv
            notes.append("%s is owned but its level is unknown: assumed level %d (re-read the Cards tab)" % (n, lv))
    return out, notes


def kb() -> dict:
    if "kb" not in _KB:
        with open(CARDS_JSON, encoding="utf-8") as f:
            _KB["kb"] = json.load(f)["cards"]
        # cards.json is also the live engine's card table, so cards it lacks (Battle Ram, Goblin Hut, ...) are added here only, from the
        # draft knowledge (data/draft.json, data/card_facts.json)
        from . import draft, draftscore
        for n in draft.load()["cards"]:
            c = draftscore.card(n)
            if n not in _KB["kb"] and not c["excluded"]:
                roles = sorted(c["roles"]) + (["spell_small"] if c["small"] else [])
                _KB["kb"][n] = {"cost": c["cost"], "kind": c["type"], "roles": roles, "note": "from draft.json"}
    return _KB["kb"]


# ----------------------------------------------------------------------------------------------- stats


def stat(name: str, level: int) -> Optional[float]:
    """Hit points (troop/building) or damage (spell) at `level`; None if the dataset has none."""
    v = cs.hp(name, level)
    if v is None:
        v = cs.damage(name, level)
    return v


def level_factor(name: str, level: int, ref_level: int) -> tuple[float, str]:
    """(factor, note) = stat(level)/stat(ref_level) clamped; note says when the +10%/level fallback was used."""
    a, b = stat(name, level), stat(name, ref_level)
    if a is None or b is None or b == 0:
        f, note = FALLBACK_PER_LEVEL ** (level - ref_level), "fallback +10%/level (no stat in dataset)"
    else:
        f, note = a / b, ""
    return max(LF_MIN, min(LF_MAX, f)), note


def profile(name: str, level: int, ref_level: int) -> Optional[dict]:
    """All facts the scorer uses for one card, or None for a card without a cards.json record."""
    k = kb().get(name)
    if k is None:
        return None
    roles = list(k["roles"])
    w = next((wt for r, wt in ROLE_PRIORITY if r in roles), DEFAULT_ROLE_WEIGHT)
    lf, note = level_factor(name, level, ref_level)
    dps = cs.group_dps(name, level) if k["kind"] != "spell" else None
    is_spell = k["kind"] == "spell"
    is_bld = k["kind"] == "building"
    hits_air = cs.targets_air(name)
    hits_ground = cs.targets_ground(name)
    has_damage = (cs.damage(name, level) is not None)
    return {"name": name, "level": level, "cost": k["cost"], "roles": roles, "role_weight": w, "lf": lf,
            "lf_note": note, "dps": dps, "spell": is_spell, "building": is_bld,
            "air_answer": bool(hits_air) and has_damage and not is_spell,
            "ground_answer": bool(hits_ground) and has_damage and not is_spell,
            "win_condition": "win_condition" in roles, "tank": "tank" in roles,
            "support": bool({"ranged", "support"} & set(roles)),
            "splash_answer": cs.is_splash(name) is True and not is_bld,
            "cheap": k["cost"] <= 2, "small_spell": "spell_small" in roles,
            "tank_killer": bool(dps and dps >= TANK_KILLER_DPS and not is_spell)}


# ----------------------------------------------------------------------------------------- advisor info


def advisor_knowledge(path=None) -> dict:
    """What advise.py (read-only) has rules for: per-card reference counts, and the card tuples/sets it names.

    {"refs": {card: number of source lines naming it}, "lists": {CONSTANT: [cards]}, "push_cards": [...]}.
    push_cards = win-condition cards the advisor has push logic for = win conditions of cards.json that appear
    in a line containing 'avail' or 'push' (the Giant push block)."""
    text = Path(path or ADVISE_PY).read_text(encoding="utf-8")
    names = sorted(kb(), key=len, reverse=True)
    refs = {}
    lines = text.splitlines()
    for n in names:
        pat = re.compile(r'["\']' + re.escape(n) + r'["\']')
        c = sum(1 for ln in lines if pat.search(ln))
        if c:
            refs[n] = c
    lists = {}
    for node in ast.parse(text).body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            vals = [n.value for n in ast.walk(node.value) if isinstance(n, ast.Constant) and isinstance(n.value, str)]
            vals = [v for v in vals if v in kb()]
            if vals:
                lists[node.targets[0].id] = sorted(set(vals))
    push = sorted(n for n, k in kb().items() if "win_condition" in k["roles"]
                  and any(re.search(r'["\']' + re.escape(n) + r'["\']', ln) and ("avail" in ln or "push" in ln)
                          for ln in lines))
    return {"refs": refs, "lists": lists, "push_cards": push}


# ----------------------------------------------------------------------------------------------- scoring


def score_deck(names, levels: dict, ref_level: int, advisor: Optional[dict] = None, pool_has_building=True) -> dict:
    """Score one deck.  Returns {"total", "parts": [(label, value, note)], "violations": [...], "avg_elixir",
    "cards": [profile...]}.  Total is -inf-like (-1000) when a hard rule is broken."""
    advisor = advisor or {"refs": {}, "push_cards": []}
    profs = [profile(n, levels[n], ref_level) for n in names]
    if any(p is None for p in profs) or len(names) != DECK_SIZE:
        return {"total": -1000.0, "parts": [], "violations": ["unknown card or wrong size"], "avg_elixir": None,
                "cards": profs}
    parts, violations = [], []
    avg = sum(p["cost"] for p in profs) / len(profs)
    for p in profs:
        v = p["role_weight"] * p["lf"]
        note = "weight %.1f x level factor %.2f (level %d vs %d)%s" % (
            p["role_weight"], p["lf"], p["level"], ref_level, " [" + p["lf_note"] + "]" if p["lf_note"] else "")
        parts.append(("strength: " + p["name"], v, note))
    wins = [p for p in profs if p["win_condition"]]
    checks = [
        ("one win condition", len(wins) == 1, "has %d (%s)" % (len(wins), ", ".join(p["name"] for p in wins) or "none")),
        ("has a spell", any(p["spell"] for p in profs), ""),
        ("has an air answer", any(p["air_answer"] for p in profs),
         ", ".join(p["name"] for p in profs if p["air_answer"])),
        ("has a ground answer", any(p["ground_answer"] for p in profs), ""),
        ("has a building", any(p["building"] for p in profs) if pool_has_building else True,
         "" if pool_has_building else "waived: none owned"),
        ("swarm answer (small spell)", any(p["small_spell"] for p in profs), ""),
        ("splash/swarm answer", any(p["splash_answer"] for p in profs),
         ", ".join(p["name"] for p in profs if p["splash_answer"])),
        ("tank killer", any(p["tank_killer"] for p in profs), ", ".join(p["name"] for p in profs if p["tank_killer"])),
    ]
    for label, ok, note in checks:
        parts.append(("role: " + label, BONUS if ok else 0.0, note or ("yes" if ok else "missing")))
    ncheap = sum(1 for p in profs if p["cheap"])
    parts.append(("role: cheap cycle cards (<=2)", BONUS if ncheap >= 2 else BONUS / 2 if ncheap == 1 else 0.0,
                  "%d cards" % ncheap))
    if wins and wins[0]["tank"]:
        nsup = sum(1 for p in profs if p["support"])
        if nsup < 2:
            parts.append(("penalty: tank without support", -PENALTY_SUPPORT, "%d support cards" % nsup))
    nsp = sum(1 for p in profs if p["spell"])
    if nsp > 2:
        parts.append(("penalty: more than 2 spells", -PENALTY_SPELLS, "%d spells" % nsp))
    for label, ok in (("exactly one win condition", len(wins) == 1), ("a spell", any(p["spell"] for p in profs)),
                      ("an air answer", any(p["air_answer"] for p in profs)),
                      ("a splash/swarm answer", any(p["splash_answer"] for p in profs)),
                      ("a cheap (<=2) cycle card", ncheap >= 1)):
        if not ok:
            violations.append("missing " + label if "win" not in label else "not " + label)
    parts.append(("elixir pull toward %.1f" % ELIXIR_TARGET, -ELIXIR_PULL * abs(avg - ELIXIR_TARGET),
                  "average %.2f" % avg))
    if not ELIXIR_MIN <= avg <= ELIXIR_MAX:
        violations.append("average elixir %.2f outside %.1f-%.1f" % (avg, ELIXIR_MIN, ELIXIR_MAX))
    refs = advisor.get("refs", {})
    adv = sum(ADVISOR_CARD for p in profs if refs.get(p["name"]))
    parts.append(("advisor has rules for these cards", adv, "%d of 8" % sum(1 for p in profs if refs.get(p["name"]))))
    push = advisor.get("push_cards", [])
    if wins and push and wins[0]["name"] not in push:
        parts.append(("penalty: advisor cannot push with this win condition", -ADVISOR_NO_WINCON,
                      "advisor push logic exists for: " + ", ".join(push)))
    total = sum(v for _, v, _ in parts)
    if violations:
        total -= 1000.0
    return {"total": total, "parts": parts, "violations": violations, "avg_elixir": avg, "cards": profs}


def best_decks(levels: dict, ref_level: int, advisor: Optional[dict] = None, top: int = 5, allow=None) -> list:
    """Top decks among the owned cards (those in `levels` that have a cards.json record, optionally limited to
    `allow`).  Exhaustive when C(n,8) <= MAX_COMBOS, otherwise a hill climb from the strongest cards."""
    pool = sorted(n for n in levels if n in kb() and (allow is None or n in allow))
    has_bld = any(kb()[n]["kind"] == "building" for n in pool)
    if len(pool) < DECK_SIZE:
        return []
    from math import comb
    results = {}

    def ev(names):
        key = tuple(sorted(names))
        if key not in results:
            results[key] = score_deck(key, levels, ref_level, advisor, has_bld)
        return results[key]["total"]

    if comb(len(pool), DECK_SIZE) <= MAX_COMBOS:
        for combo in itertools.combinations(pool, DECK_SIZE):
            ev(combo)
    else:
        start = sorted(pool, key=lambda n: -profile(n, levels[n], ref_level)["role_weight"]
                       * profile(n, levels[n], ref_level)["lf"])[:DECK_SIZE]
        cur, cur_s = list(start), ev(start)
        improved = True
        while improved:
            improved = False
            for i in range(DECK_SIZE):
                for cand in pool:
                    if cand in cur:
                        continue
                    trial = cur[:i] + [cand] + cur[i + 1:]
                    s = ev(trial)
                    if s > cur_s + 1e-9:
                        cur, cur_s, improved = trial, s, True
    ranked = sorted(results.values(), key=lambda r: -r["total"])
    return ranked[:top]


def format_score(res: dict, title: str = "") -> str:
    out = []
    if title:
        out.append(title)
    out.append("  cards: " + ", ".join("%s L%d (%d)" % (p["name"], p["level"], p["cost"]) for p in res["cards"] if p))
    for label, v, note in res["parts"]:
        out.append("    %+6.2f  %s%s" % (v, label, "  - " + note if note else ""))
    out.append("  TOTAL %.2f   avg elixir %s%s" % (
        res["total"], "%.2f" % res["avg_elixir"] if res["avg_elixir"] is not None else "?",
        "   VIOLATIONS: " + "; ".join(res["violations"]) if res["violations"] else ""))
    return "\n".join(out)


def compare(current: dict, proposed: dict) -> dict:
    """Card-by-card difference between two scored decks."""
    cur = {p["name"] for p in current["cards"] if p}
    new = {p["name"] for p in proposed["cards"] if p}
    return {"out": sorted(cur - new), "in": sorted(new - cur), "kept": sorted(cur & new),
            "score_delta": proposed["total"] - current["total"]}


# ------------------------------------------------------------------------------------------ upgrade planner


def plan_upgrades(deck, levels: dict, have: dict, gold: Optional[int], ref_level: int, advisor=None,
                  assume_cards_ok: bool = False, max_steps: int = 30) -> dict:
    """Recommend upgrades for the chosen deck, best value per gold first.  Recommendation only.

    deck: 8 names; levels: {name: level}; have: {name: cards in stock} (may be partial; a missing card has an unknown
    stock and is listed as 'unknown' unless assume_cards_ok); gold: available gold or None (unknown = no limit shown).
    Value of an upgrade = increase in the deck score (score_deck) divided by its gold cost, x1000.
    The greedy loop spends the stock: an upgrade uses `need` cards and gold, and the next step's cost is read from
    the rarity table (data/unlocks.json, 2023 values)."""
    lv, stock = dict(levels), dict(have or {})
    budget = None if gold is None else int(gold)
    steps, spent = [], 0
    for _ in range(max_steps):
        base = score_deck(deck, lv, ref_level, advisor)["total"]
        options = []
        for n in deck:
            st = col.upgrade_step(n, lv[n])
            if st is None:
                continue
            owned = stock.get(n)
            cards_ok = (owned is not None and owned >= st["need"]) or (owned is None and assume_cards_ok)
            gold_ok = budget is None or budget >= st["gold"]
            lv2 = dict(lv)
            lv2[n] = lv[n] + 1
            gain = score_deck(deck, lv2, ref_level, advisor)["total"] - base
            options.append({"card": n, "from": lv[n], "to": lv[n] + 1, "gold": st["gold"], "need": st["need"],
                            "have": owned, "gain": gain, "value_per_1000_gold": 1000.0 * gain / max(1, st["gold"]),
                            "cards_ok": cards_ok, "gold_ok": gold_ok})
        feas = [o for o in options if o["cards_ok"] and o["gold_ok"]]
        if not feas:
            return {"steps": steps, "gold_spent": spent, "gold_left": budget, "blocked": _blocked(options)}
        best = max(feas, key=lambda o: o["value_per_1000_gold"])
        steps.append(best)
        spent += best["gold"]
        if budget is not None:
            budget -= best["gold"]
        lv[best["card"]] += 1
        if stock.get(best["card"]) is not None:
            stock[best["card"]] -= best["need"]
    return {"steps": steps, "gold_spent": spent, "gold_left": budget, "blocked": []}


def rank_upgrades(deck, levels: dict, counts: Optional[dict], gold: Optional[int], ref_level: int,
                  advisor=None) -> list:
    """PURE planner: next-level upgrade of every deck card ranked by deck-score gain per gold (recommendation only).

    counts: {card: cards in stock}, may be partial or None (a missing card is status 'unknown_cards'); gold: int or
    None (unknown).  No gems, no real money, nothing is clicked.  Each row: card, from, to, gold, need, have, gain,
    value_per_1000_gold, status in {"ready", "need_cards", "need_gold", "unknown_cards"}, rank 1.. among all rows.
    'ready' rows come first (best value first), then the rest by value, so the head of the list is what to do now."""
    counts = counts or {}
    base = score_deck(deck, levels, ref_level, advisor)["total"]
    rows = []
    for n in deck:
        st = col.upgrade_step(n, levels[n])
        if st is None:
            continue
        lv2 = dict(levels)
        lv2[n] += 1
        gain = score_deck(deck, lv2, ref_level, advisor)["total"] - base
        have = counts.get(n)
        if have is None:
            status = "unknown_cards"
        elif have < st["need"]:
            status = "need_cards"
        elif gold is not None and gold < st["gold"]:
            status = "need_gold"
        else:
            status = "ready"
        rows.append({"card": n, "from": levels[n], "to": levels[n] + 1, "gold": st["gold"], "need": st["need"],
                     "have": have, "gain": gain, "value_per_1000_gold": 1000.0 * gain / max(1, st["gold"]),
                     "status": status})
    rows.sort(key=lambda r: (r["status"] != "ready", -r["value_per_1000_gold"], r["card"]))
    for i, r in enumerate(rows, 1):
        r["rank"] = i
    return rows


def _blocked(options) -> list:
    out = []
    for o in sorted(options, key=lambda o: -o["value_per_1000_gold"]):
        why = []
        if not o["cards_ok"]:
            why.append("needs %d cards, %s in stock" % (o["need"], "unknown" if o["have"] is None else o["have"]))
        if not o["gold_ok"]:
            why.append("costs %d gold" % o["gold"])
        out.append({**o, "why": "; ".join(why)})
    return out
