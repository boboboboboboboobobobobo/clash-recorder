"""Triple Draft deck-building scorer with look-ahead (standard library only; replaces draft.choose_pick as the runner's picker).

The old picker (draft.choose_pick) scored each offered card greedily. This one scores the DECK: a checklist over the final 8 cards
(1-2 win conditions, a big and a small spell, no 3-spell deck, >= 2 air-hitting cards, a tank or mini-tank, splash, a tank killer, at
most one building, average elixir 3.0-4.0, synergy pairs, card tier, and whether the advisor has play rules for each card). For each
offered card it plays out the remaining picks many times with random offers drawn from the real Triple Draft pool (data/draft.json
cards minus champions / excluded) and a greedy completion policy, and takes the card with the best expected final checklist score.
Common random offers are used for every candidate, seeded from the situation, so the choice is reproducible.

Opponent terms: the cards we pass may go to the opponent (draftflow.split_evidence says whether that was observed); passing a card that
hard-counters our deck costs points, weighted by that evidence. Cards seen in the 'Opponent Chooses From' row count against a candidate
they hard-counter and for a candidate that counters them.

Card knowledge: draft.info (tier, roles, cost, air), data/card_facts.json (type, splash, count), data/cards_knowledge/attack_roles.json
(attack role), data/synergy.json + draft pairs + synergies.json (pairs), advisor coverage = card name written in advise.py / adv_*.py
('explicit'), else draft.playability level (cardlogic tables 'specific', knowledge-only 'data', nothing 'generic').
Everything is heuristic and has not been validated in a live draft.

2026-12-07 night additions (notes in each function):
  * win condition quality: a deck whose only 'win condition' is a bridge-pressure / counter-push card (Prince, P.E.K.K.A, Mega Knight, Bandit...)
    gets a third of the credit; a tower-targeting / siege / anywhere win condition the advisor can push gets all of it.
  * defensive building, elixir curve (a 1-2 elixir cycle card, at most one 6+ card), needs-partner cards (Graveyard / Sparky / Lava Hound).
  * bot record: per-card adjustment learned from the logged matches (draftlearn, data/draft_learned.json; small, shrunk, capped).
  * denial: what a passed card is worth to the opponent = strength + hard counters to our deck + a threat our deck cannot answer (air / tank /
    swarm / building-targeter from draft.json threat_tags) + the learned 'this bot loses to it' value; the opponent takes ONE passed card, so the
    best one counts fully and the others half. mode="pair" (2-card draft: the opponent gets the other card for certain) uses weight 1.
  * opponent rows: a candidate that answers a threat class the opponent is likely to hold (expected count from their rows) gains, more when
    our deck has no answer yet.
The checklist weights are hand-set: the log holds 4 draft matches with a result (draftlearn.build()['drafts']), far too few to fit them.
"""
from __future__ import annotations

import json
import random
import zlib
from pathlib import Path

from . import draft, draftlearn

ROOT = Path(__file__).resolve().parent.parent
FACTS_PATH = ROOT / "data" / "card_facts.json"
ROLES_PATH = ROOT / "data" / "cards_knowledge" / "attack_roles.json"
SYNERGY_PATH = ROOT / "data" / "synergy.json"
ADVISOR_FILES = ("advise.py", "adv_attack.py", "adv_defense.py", "adv_place.py", "adv_plan.py", "adv_synergy.py")
TOTAL = 8
ROLLOUTS = 60
FILL_COST = 3.5
ELIXIR_LO, ELIXIR_HI, ELIXIR_TARGET = 3.0, 4.0, 3.4
# advisor coverage -> points per card (explicit rule in advise/adv_* > cardlogic table > knowledge only > nothing)
COVER_POINTS = {"explicit": 0.0, "base": 0.0, "specific": -0.3, "data": -1.0, "generic": -2.0}
DENY_WEIGHT = {True: 0.6, None: 0.25, False: 0.0}      # evidence that passed cards reach the opponent -> weight
DENY_WEIGHT_PAIR = 1.0                                 # 2-card draft: the card we do not take IS the opponent's
SOFT_WC_POINTS, WC_POINTS = 1.0, 3.0
PARTNER_PENALTY = -1.5
LEARNED_CAP = 1.5                                      # cap on the summed bot-record adjustment of a deck
THREAT_ANSWER = {"air_threat": "air", "tank_threat": "tank_killer", "swarm": "swarm_answer", "building_target": "def_building"}
NOT_DEFENSIVE_BUILDING = ("eco_building", "siege_building", "win_condition_anywhere")
SIM_PATH = ROOT / "data" / "draft_sim.json"           # tools/deck_sim.py fit: what a card is worth to THIS bot in simulated draft matches
SIM_ON = True                                         # off = the hand-written tier and advisor points (tools/deck_sim.py drafts compares both)
WC_ROLES = ("win_condition_fast", "win_condition_heavy", "win_condition_anywhere", "siege_building")
_C: dict = {}


def _n(s) -> str:
    return draft._n(s)


def _json(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _tables() -> dict:
    if "t" in _C:
        return _C["t"]
    facts = {_n(k): v for k, v in (_json(FACTS_PATH).get("cards") or {}).items()}
    roles = {_n(k): v for k, v in (_json(ROLES_PATH).get("cards") or {}).items()}
    src = ""
    for f in ADVISOR_FILES:
        try:
            src += (ROOT / f).read_text(encoding="utf-8")
        except OSError:
            pass
    pairs: dict = {}

    def add(a, b, v):
        if a and b and _n(a) != _n(b):
            k = frozenset((_n(a), _n(b)))
            pairs[k] = pairs.get(k, 0.0) + float(v)
    doc = draft.load()
    for p in doc.get("pairs", []):
        add(p.get("a"), p.get("b"), p.get("value", 0.5))
    for k, v in draft._meta()["syn"].items():
        if len(k) == 2:
            a, b = tuple(k)
            pairs[k] = pairs.get(k, 0.0) + 0.5 * v
    syn = _json(SYNERGY_PATH)
    for p in syn.get("pairs", []):
        cs = p.get("cards") or []
        if len(cs) == 2:
            add(cs[0], cs[1], 0.5)
    for t in syn.get("trios", []):
        cs = t.get("cards") or []
        for i, a in enumerate(cs):
            for b in cs[i + 1:]:
                add(a, b, 0.25)
    counters = {k: set(v) for k, v in doc["_counters"].items()}
    for k, v in draft._syn_counters().items():
        counters.setdefault(k, set()).update(v)
    tags = {tag: set(v) for tag, v in (doc.get("_tags") or {}).items()}
    partners = {k: set(v) for k, v in (doc.get("_partners") or {}).items()}
    _C["t"] = {"facts": facts, "roles": roles, "src": src, "pairs": pairs, "counters": counters, "tags": tags, "partners": partners}
    return _C["t"]


def coverage(name: str) -> str:
    """'explicit' (named in advise.py / adv_*.py), else draft.playability level: 'base', 'specific', 'data' or 'generic'."""
    t = _tables()
    if ('"%s"' % name) in t["src"] or ("'%s'" % name) in t["src"]:
        return "explicit"
    try:
        return draft.playability(name)[1]
    except Exception:
        return "generic"


def card(name: str) -> dict:
    """Derived deck-building attributes of one card (cached)."""
    key = "c:" + str(name)
    if key in _C:
        return _C[key]
    t = _tables()
    unknown = (not name) or str(name).startswith("unknown_")
    if unknown:
        rec = {"name": name, "cost": FILL_COST, "tier": 4.5, "roles": set(), "air": False, "excluded": False, "type": "?",
               "wc": False, "big": False, "small": False, "spell": False, "building": False, "tank": False, "splash": False,
               "tank_killer": False, "swarm": False, "cover": "generic",
               "real_wc": False, "def_building": False, "tags": frozenset(), "partners": None, "own_adj": 0.0, "opp_threat": 0.0,
               "swarm_answer": False, "norm": ""}
        _C[key] = rec
        return rec
    i = draft.info(name)
    nm = i["name"]
    f = t["facts"].get(_n(nm)) or {}
    ar = (t["roles"].get(_n(nm)) or {}).get("attack_role")
    roles = set(i["roles"])
    typ = f.get("type") or ("spell" if roles & {"small_spell", "big_spell"} else "troop")
    cost = i["cost"] if i["cost"] is not None else (f.get("cost") or 4.0)
    wc = "win_condition" in roles or (not i["known"] and ar in WC_ROLES)
    spell = typ == "spell" and not wc
    big = ("big_spell" in roles and ar != "spell_utility") or (spell and cost >= 4 and ar == "spell_damage")
    small = ("small_spell" in roles and ar != "spell_utility") or (spell and not big and cost <= 3 and ar == "spell_damage")
    # splash from the facts only for troops that are not win conditions (Wall Breakers / Skeleton Barrel 'splash' is a death bomb)
    splash = bool(roles & {"splash", "swarm_clear"}) or (float(f.get("splash") or 0) > 0 and typ == "troop" and not wc)
    # air defence = a troop or building that hits air; a spell is not air defence
    air = bool(i["air"]) and typ != "spell"
    rec = {"name": nm, "cost": float(cost), "tier": float(i["tier"]), "roles": roles, "air": air,
           "excluded": bool(i["excluded"]), "type": typ, "wc": wc, "big": big, "small": small, "spell": spell,
           "building": typ == "building", "tank": bool(roles & {"tank", "mini_tank"}), "splash": splash,
           "tank_killer": bool(roles & {"tank_killer", "building_defense"}), "swarm": int(f.get("count") or 1) >= 3,
           "cover": coverage(nm)}
    # a real win condition goes for the tower itself and the advisor has a push rule for it (or its attack role says so)
    try:
        pushable = bool(draft.pushable_wc(nm))
    except Exception:
        pushable = False
    rec["real_wc"] = wc and (pushable or ar in WC_ROLES)
    rec["def_building"] = typ == "building" and not wc and ar not in NOT_DEFENSIVE_BUILDING
    rec["swarm_answer"] = splash or small
    rec["norm"] = _n(nm)
    rec["tags"] = frozenset(tag for tag, names in t["tags"].items() if rec["norm"] in names)
    rec["partners"] = t["partners"].get(rec["norm"])
    lt = learned()
    rec["own_adj"] = float(lt["own"].get(rec["norm"], 0.0))
    rec["opp_threat"] = float(lt["opp"].get(rec["norm"], 0.0))
    _C[key] = rec
    return rec


def learned() -> dict:
    """draftlearn.table(): {"own": {norm: adj}, "opp": {norm: threat}}; neutral when data/draft_learned.json is missing."""
    if "learned" not in _C:
        try:
            _C["learned"] = draftlearn.table()
        except Exception:
            _C["learned"] = {"own": {}, "opp": {}, "drafts_n": 0}
    return _C["learned"]


def simulated() -> dict:
    """{"own": {norm card: points}, "opp": {norm card: points}} from data/draft_sim.json, or {} when missing / switched off."""
    if "sim" not in _C:
        doc = _json(SIM_PATH) if SIM_ON and SIM_PATH.exists() else {}
        k = float(doc.get("points_per_win") or 0.0)
        _C["sim"] = {side: {_n(c): k * float(v) for c, v in doc[side].items()} for side in ("own", "opp")} if doc.get("own") else {}
    return _C["sim"]


def pool() -> list:
    """The Triple Draft card pool: data/draft.json cards that are not excluded (champions, Mirror/Clone/...)."""
    if "pool" not in _C:
        _C["pool"] = sorted(c for c in draft.load()["cards"] if not card(c)["excluded"])
    return _C["pool"]


# ---------------------------------------------------------------- deck checklist
def checklist(deck, total: int = TOTAL) -> dict:
    """Score a (partial) deck. Returns {"score", "items": [(id, ok, points, detail)], "avg_elixir", "counts"}.
    For a partial deck, missing-requirement penalties are scaled by how full the deck is and the average elixir counts the
    open slots at FILL_COST."""
    cs = [card(c) for c in deck if c]
    k = len(cs)
    frac = min(1.0, k / float(total)) if total else 1.0
    full = k >= total
    cnt = {
        "wc": sum(c["wc"] for c in cs), "big": sum(c["big"] for c in cs), "small": sum(c["small"] for c in cs),
        "spells": sum(c["spell"] for c in cs), "air": sum(c["air"] for c in cs), "tank": sum(c["tank"] for c in cs),
        "splash": sum(c["splash"] for c in cs), "tank_killer": sum(c["tank_killer"] for c in cs),
        "buildings": sum(c["building"] for c in cs), "real_wc": sum(c["real_wc"] for c in cs),
        "def_building": sum(c["def_building"] for c in cs), "cheap": sum(c["cost"] <= 2 for c in cs),
        "heavy": sum(c["cost"] >= 6 for c in cs), "swarm_answer": sum(c["swarm_answer"] for c in cs),
    }
    items = []

    def item(iid, ok, pts, detail, scale_if_missing=True):
        if not ok and scale_if_missing and not full:
            pts *= frac
        items.append((iid, bool(ok), round(pts, 3), detail))

    w = cnt["wc"]
    if w == 0:
        item("win_condition", False, -6.0, "no win condition")
    elif w <= 2:
        if cnt["real_wc"]:
            item("win_condition", True, WC_POINTS, f"{w} win condition(s)")
        else:       # Prince / P.E.K.K.A / Mega Knight...: pressure, but nothing that walks to the tower on its own
            item("win_condition", False, SOFT_WC_POINTS, "only a soft win condition (no tower-targeting one)", False)
    else:
        item("win_condition", False, (WC_POINTS if cnt["real_wc"] else SOFT_WC_POINTS) - 4.0 * (w - 2), f"{w} win conditions (max 2)", False)
    item("big_spell", cnt["big"] >= 1, 2.0 if cnt["big"] else -2.5, f"{cnt['big']} big spell(s)")
    item("small_spell", cnt["small"] >= 1, 2.0 if cnt["small"] else -2.0, f"{cnt['small']} small spell(s)")
    if cnt["spells"] >= 3:
        item("spell_count", False, -3.0 * (cnt["spells"] - 2), f"{cnt['spells']} spells (max 2)", False)
    else:
        item("spell_count", True, 0.0, f"{cnt['spells']} spells")
    a = cnt["air"]
    item("air_defence", a >= 2, {0: -6.0, 1: -1.5}.get(a, 3.0 + (0.5 if a >= 3 else 0.0)), f"{a} card(s) hit air")
    item("tank", cnt["tank"] >= 1, 1.5 if cnt["tank"] else -1.5, f"{cnt['tank']} tank / mini-tank")
    item("splash", cnt["splash"] >= 1, 2.0 if cnt["splash"] else -2.5, f"{cnt['splash']} splash / swarm clear")
    item("tank_killer", cnt["tank_killer"] >= 1, 1.5 if cnt["tank_killer"] else -1.5, f"{cnt['tank_killer']} tank killer(s)")
    b = cnt["buildings"]
    item("buildings", b <= 1, 0.0 if b <= 1 else -2.0 * (b - 1), f"{b} building(s)", False)
    db = cnt["def_building"]
    item("def_building", db >= 1, 0.8 if db else -0.8, f"{db} defensive building(s)")
    item("cycle_card", cnt["cheap"] >= 1, 0.8 if cnt["cheap"] else -0.8, f"{cnt['cheap']} card(s) of 1-2 elixir")
    hv = cnt["heavy"]
    item("heavy_cards", hv <= 1, 0.0 if hv <= 1 else -1.5 * (hv - 1), f"{hv} card(s) of 6+ elixir", False)
    costs = [c["cost"] for c in cs]
    avg = (sum(costs) + max(0, total - k) * FILL_COST) / float(max(total, k)) if (costs or total) else 0.0
    dist = max(0.0, ELIXIR_LO - avg, avg - ELIXIR_HI)
    # inside 3.0-4.0 is fine, a little cheaper is better (the bot went broke on 3.9+ decks: draftflow.blind_choice note)
    item("avg_elixir", dist == 0.0, (2.0 if dist == 0.0 else -3.0 * dist) - 1.0 * abs(avg - ELIXIR_TARGET), f"avg {avg:.2f}", False)
    # synergy pairs, tier, advisor coverage
    t = _tables()
    syn = 0.0
    names = [_n(c["name"]) for c in cs]
    for i, x in enumerate(names):
        for y in names[i + 1:]:
            syn += t["pairs"].get(frozenset((x, y)), 0.0)
    syn = max(-2.0, min(3.0, syn))
    items.append(("synergy", syn > 0, round(syn, 3), "synergy pairs"))
    # Graveyard / Sparky / Lava Hound without any of their partners (scaled: an open slot can still bring one)
    nameset = set(names)
    lonely = [c["name"] for c in cs if c["partners"] and not (c["partners"] & nameset)]
    item("partners", not lonely, PARTNER_PENALTY * len(lonely) if lonely else 0.0,
         "no partner for: " + ", ".join(lonely) if lonely else "partners ok")
    # how the logged matches went with / without each card (draftlearn; 0 for cards the bot has not played enough)
    rec = max(-LEARNED_CAP, min(LEARNED_CAP, sum(c["own_adj"] for c in cs)))
    items.append(("bot_record", rec >= 0, round(rec, 3), "logged win rate with these cards"))
    sim = simulated().get("own")
    if sim:         # measured with the engine that plays the deck: replaces the human tier list and the old advisor's rule coverage
        s = sum(sim.get(c["norm"], 0.0) for c in cs)
        items.append(("simulated", s >= 0, round(s, 3), "simulated win rate of this bot with these cards"))
        return {"score": round(sum(x[2] for x in items), 3), "items": items, "avg_elixir": round(avg, 2), "counts": cnt}
    tier = sum(c["tier"] - 5.0 for c in cs) * 0.35
    items.append(("tier", tier >= 0, round(tier, 3), "card strength (tier)"))
    cov = sum(COVER_POINTS.get(c["cover"], -2.0) for c in cs)
    nocov = [c["name"] for c in cs if c["cover"] in ("data", "generic")]
    items.append(("advisor_rules", not nocov, round(cov, 3), "advisor has no rules for: " + ", ".join(nocov) if nocov else "advisor knows every card"))
    return {"score": round(sum(x[2] for x in items), 3), "items": items, "avg_elixir": round(avg, 2), "counts": cnt}


def _quick(deck, total: int) -> float:
    return checklist(deck, total)["score"]


# ---------------------------------------------------------------- opponent terms
def _counters(a: str, b: str) -> bool:
    """True when card a hard-counters card b."""
    return _n(a) in _tables()["counters"].get(_n(b), set())


def _unanswered(p: dict, cnt: dict) -> tuple:
    """(0..1, tag) how badly our deck lacks an answer to the threat classes of card p (draft.json threat_tags)."""
    worst, wtag = 0.0, None
    for tag in p["tags"]:
        have = cnt.get(THREAT_ANSWER.get(tag, ""), 0)
        if tag == "air_threat":
            v = 1.0 if have == 0 else (0.4 if have == 1 else 0.0)
        elif tag == "building_target":
            v = 0.5 if have == 0 and cnt.get("tank_killer", 0) == 0 else (0.25 if have == 0 else 0.0)
        else:
            v = 1.0 if have == 0 else 0.0
        if v > worst:
            worst, wtag = v, tag
    return worst, wtag


def opponent_value(p: str, mine, total: int = TOTAL) -> tuple:
    """What card p is worth to the opponent against the deck `mine`: (value >= 0, notes)."""
    pc = card(p)
    if pc["excluded"] or not pc["norm"]:
        return 0.0, []
    notes = []
    v = max(0.0, pc["tier"] - 5.0) * 0.3
    hits = [c for c in mine if c and _counters(p, c)]
    if hits:
        # a counter to our win condition hurts more than one to a support card
        v += min(2.5, sum(1.5 if card(c)["real_wc"] else 1.0 for c in hits))
        notes.append(f"passing {p} hands the opponent a counter to {', '.join(hits)}")
    cs = [card(c) for c in mine if c]
    cnt = {k: sum(bool(c[k]) for c in cs) for k in ("air", "tank_killer", "swarm_answer", "def_building")}
    gap, tag = _unanswered(pc, cnt)
    if gap:
        frac = min(1.0, len(cs) / float(total)) if total else 1.0
        v += 0.8 * gap * (0.3 + 0.7 * frac)          # early in the draft the gap can still be closed
        notes.append(f"passing {p}: our deck has no answer to that {tag.replace('_', ' ')} yet")
    if pc["opp_threat"]:
        v += pc["opp_threat"]
        if pc["opp_threat"] >= 0.3:
            notes.append(f"passing {p}: the logged matches go worse when the opponent has it")
    return max(0.0, round(v, 3)), notes


def deny_weight(split=None, mode=None) -> float:
    if mode == "pair":
        return DENY_WEIGHT_PAIR
    return DENY_WEIGHT.get(split, DENY_WEIGHT[None])


def deny_penalty(candidate: str, offered, deck, split=None, mode=None, total: int = TOTAL) -> tuple:
    """Cost of handing the other offered cards to the opponent, weighted by the evidence that passed cards reach them (mode 'pair': certain).
    The opponent takes one of them: the most valuable counts fully, the rest half."""
    wgt = deny_weight(split, mode)
    if wgt == 0.0:
        return 0.0, []
    mine = [c for c in list(deck) + [candidate] if c]
    vals, notes = [], []
    skipped = False
    for p in offered:
        if not p:
            continue
        if p == candidate and not skipped:
            skipped = True
            continue
        v, nn = opponent_value(p, mine, total)
        vals.append(v)
        notes += nn
    vals.sort(reverse=True)
    pen = -wgt * (vals[0] + 0.5 * sum(vals[1:])) if vals else 0.0
    return round(pen, 3), notes


def _rows(opponent_offered) -> list:
    """The opponent's offer rows as lists of names; a flat list of names is read as rows of three."""
    rows, flat = [], []
    for row in opponent_offered or []:
        if isinstance(row, (list, tuple)):
            r = [c for c in row if c]
            if r:
                rows.append(r)
        elif row:
            flat.append(row)
    rows += [flat[i:i + 3] for i in range(0, len(flat), 3)]
    return rows


def opponent_term(candidate: str, opponent_offered, deck=()) -> tuple:
    """Hard counters among the opponent's offers (for and against the candidate) plus threat classes the candidate answers. The opponent takes
    one card of each row, so a row card counts 1/len(row) (a row read only in part still counts a third each)."""
    rows = _rows(opponent_offered)
    opp = [c for r in rows for c in r]
    bad = sum(1 for o in opp if _counters(o, candidate))
    good = sum(1 for o in opp if _counters(candidate, o))
    v = max(-1.2, -0.4 * bad) + min(1.2, 0.3 * good)
    notes = []
    if bad:
        notes.append(f"opponent was offered {bad} counter(s) to it")
    if good:
        notes.append(f"counters {good} card(s) the opponent was offered")
    cc = card(candidate)
    if rows:
        cs = [card(c) for c in deck if c]
        exp: dict = {}
        for r in rows:
            wt = 1.0 / max(3, len(r))
            for o in r:
                for tag in card(o)["tags"]:
                    exp[tag] = exp.get(tag, 0.0) + wt
        ans = 0.0
        for tag, e in exp.items():
            key = THREAT_ANSWER.get(tag)
            if key and cc.get(key):
                have = sum(bool(c[key]) for c in cs)
                need = 1.0 if have == 0 else (0.5 if have == 1 and tag == "air_threat" else 0.25)
                ans += 0.6 * min(e, 1.5) * need
                if need >= 0.5:
                    notes.append(f"answers the opponent's likely {tag.replace('_', ' ')} ({e:.1f} expected)")
        v += min(1.5, ans)
    return round(v, 3), notes


# ---------------------------------------------------------------- look-ahead
def _rollout_offers(seed: int, avail: list, picks_left: int, rollouts: int, width: int = 3) -> list:
    rng = random.Random(seed)
    out = []
    for _ in range(rollouts):
        p = list(avail)
        rng.shuffle(p)
        out.append([p[width * j:width * j + width] for j in range(picks_left) if len(p) >= width * j + width])
    return out


def expected_final(deck, offers_list, total: int = TOTAL) -> float:
    """Mean final checklist score when the rest of the deck is completed greedily from each offer sequence."""
    if len(deck) >= total or not offers_list:
        return _quick(deck, total)
    s = 0.0
    for offers in offers_list:
        d = list(deck)
        for off in offers:
            if len(d) >= total:
                break
            d.append(max(off, key=lambda c: _quick(d + [c], total)))
        s += _quick(d, total)
    return s / len(offers_list)


def choose_pick(offered, picked=(), opponent_offered=None, split=None, opponent_picks=None, total: int = TOTAL,
                rollouts: int = ROLLOUTS, seed=None, mode=None, **_kw) -> dict:
    """Rank the offered cards; same return shape as draft.choose_pick: {"pick", "ranking": [{card, total, breakdown, notes}], "summary"}.
    mode="pair": a 2-card draft where the card we do not take goes to the opponent for certain (full denial weight; the look-ahead draws
    pairs). opponent_picks: cards the opponent is KNOWN to hold (counted as a full row each)."""
    offered = [c for c in offered if c]
    if not offered:
        raise ValueError("no offered card")
    picked = [c for c in picked if c]
    seen = {_n(c) for c in picked} | {_n(c) for c in offered}
    for row in opponent_offered or []:
        for c in (row if isinstance(row, (list, tuple)) else [row]):
            if c:
                seen.add(_n(c))
    avail = [c for c in pool() if _n(c) not in seen]
    left = max(0, total - len(picked) - 1)
    if seed is None:
        seed = zlib.crc32(("|".join(picked) + "#" + "|".join(sorted(offered))).encode("utf-8"))
    width = 2 if mode == "pair" else 3
    offers_list = _rollout_offers(seed, avail, left, rollouts, width) if left else []
    opp_rows = _rows(opponent_offered) + [[c] * 3 for c in (opponent_picks or []) if c]
    ranking = []
    for c in offered:
        deck = picked + [c]
        now = checklist(deck, total)
        ev = expected_final(deck, offers_list, total)
        dn, dnotes = deny_penalty(c, offered, picked, split, mode, total)
        op, onotes = opponent_term(c, opp_rows, picked)
        notes = [f"{x[0]}: {x[3]}" for x in now["items"] if not x[1] and x[0] not in ("tier", "synergy", "simulated")]
        cov = card(c)["cover"]
        if cov in ("data", "generic") and not simulated():
            notes.append(f"advisor has no play rule for {c} ({cov})")
        ranking.append({"card": c, "total": round(ev + dn + op, 3),
                        "breakdown": {"lookahead": round(ev, 3), "deck_now": now["score"], "deny": dn, "opponent": op},
                        "notes": dnotes + onotes + notes})
    ranking.sort(key=lambda r: (-r["total"], offered.index(r["card"])))
    best = ranking[0]["card"]
    summ = draft.deck_summary(picked + [best], total)
    summ["checklist"] = checklist(picked + [best], total)
    return {"pick": best, "ranking": ranking, "summary": summ}


def advisor_gaps(deck) -> list:
    """Cards of a deck the advisor has no play rule for (coverage 'data' or 'generic')."""
    return [c for c in deck if c and not str(c).startswith("unknown_") and card(c)["cover"] in ("data", "generic")]
