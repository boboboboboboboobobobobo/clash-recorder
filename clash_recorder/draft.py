"""Triple Draft / Draft Challenge pick chooser (standard library only).

Given the cards offered now, the cards we already hold and (optionally) the opponent's
picks, rank the offered cards with a transparent score breakdown.

Data: data/draft.json (tiers, roles, synergy pairs, counters, weights, every entry with a
source key; see notes/draft_research.md) and data/cards_all.json via cardstats (elixir cost,
air targeting).  Card LEVELS are deliberately ignored: in Triple Draft the cards are scaled
to a tournament standard so both players have equal levels (trophycoach 2026; not verified
in game).

Everything here is heuristic.  The tiers are a compilation of creator/tier-list opinions,
not measured win rates, and the scorer has never been validated in a live draft.

Score = sum of: tier, win-condition availability, role coverage, synergy, average elixir,
counters to the opponent's picks (and counters to us), partner requirements, optional denial.
Every term is returned in ``breakdown`` so a caller can print why a card won.
"""
import json
import sys
from pathlib import Path

from . import cardstats

ROOT = Path(__file__).resolve().parent.parent
DATA_PATH = ROOT / "data" / "draft.json"
META_PATH = ROOT / "data" / "meta_decks.json"
SYN_PATH = ROOT / "data" / "synergies.json"
KNOWLEDGE_DIR = ROOT / "data" / "cards_knowledge"
PRINCIPLES_PATH = ROOT / "data" / "draft_principles.json"
MANIFEST_PATH = ROOT / "data" / "card_art" / "manifest.json"
TOTAL_PICKS = 8
_CACHE = {}
_BOT = {}
_META = {}
_PRIN = {}

# Fallback when data/draft_principles.json is missing (same meaning, see that file for sources and reasoning).
_DEFAULT_NEEDS = {
    "hard": [{"id": "win_condition", "roles": ["win_condition"], "n": 1}, {"id": "air", "air": True, "n": 2},
             {"id": "any_spell", "roles": ["small_spell", "big_spell"], "n": 1},
             {"id": "tank_answer", "roles": ["tank_killer", "building_defense"], "n": 1}],
    "soft": [], "soft_fill": 0.0, "soft_block": 0.0,
}


# ---------------------------------------------------------------- pro principles (data/draft_principles.json)
def load_principles(path=None):
    """data/draft_principles.json plus derived sets: '_unplayable' (normalised names: the file's list and every manifest card marked
    playable:false), '_outcomes' ({norm card: adj} from data/bot_card_outcomes.json). Missing files give neutral defaults."""
    key = str(path or PRINCIPLES_PATH)
    if key in _PRIN:
        return _PRIN[key]
    try:
        doc = json.loads(Path(key).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        doc = {}
    unp = {_n(x) for x in doc.get("unplayable", [])}
    try:
        man = json.loads(MANIFEST_PATH.read_text(encoding="utf-8")).get("cards", [])
        unp |= {_n(c.get("name")) for c in man if isinstance(c, dict) and c.get("playable") is False}
    except (OSError, ValueError, AttributeError):
        pass
    doc["_unplayable"] = unp
    out = {}
    bo = doc.get("bot_outcome") or {}
    try:
        od = json.loads((ROOT / bo.get("path", "data/bot_card_outcomes.json")).read_text(encoding="utf-8"))
        out = {_n(k): float(v.get("adj", 0.0)) for k, v in (od.get("cards") or {}).items()}
    except (OSError, ValueError, AttributeError):
        pass
    doc["_outcomes"] = out
    doc["_cost_fix"] = {_n(k): v for k, v in (doc.get("cost_fix") or {}).items()}
    _PRIN[key] = doc
    return doc


def _need_count(need, infos):
    if need.get("air"):
        return sum(1 for i in infos if i["air"])
    roles = set(need.get("roles") or ())
    return sum(1 for i in infos if i["roles"] & roles)


def unmet_needs(infos, needs):
    """List of need ids (repeated per missing unit) that `infos` does not cover."""
    out = []
    for nd in needs:
        out += [nd["id"]] * max(0, int(nd.get("n", 1)) - _need_count(nd, infos))
    return out


# ---------------------------------------------------------------- what the bot can actually play
def _bot_tables(doc):
    """{norm name: (level, kind)}: how well the advisor plays a card (round 7, notes/draft_learning.md).

    level 'base'     = the old advisor cards with hand-written rules in advise.py (draftflow.ADVISOR_CARDS + data/synergies.json
                       advisor_rule_coverage has_card_rule),
          'specific' = a hand-written entry in cardlogic.py's tables (SPELL_KIND / BUILDING_KIND / UNIT_KIND),
          'data'     = only a data/cards_knowledge record (cardlogic derives the role from data words),
          'generic'  = nothing: cardlogic plays it as a generic 4-elixir ground troop.
    cardlogic.py is imported for its tables (they change with the advisor); when it cannot be imported the copy in
    data/draft.json bot_playability.specific_fallback is used."""
    if "t" in _BOT:
        return _BOT["t"]
    cfg = doc.get("bot_playability", {})
    kinds = {}
    try:
        if str(ROOT) not in sys.path:
            sys.path.insert(0, str(ROOT))
        import cardlogic as cl      # noqa: WPS433 (read-only use of its tables)
        for tbl in (cl.SPELL_KIND, cl.BUILDING_KIND, cl.UNIT_KIND):
            for k, v in tbl.items():
                kinds[_n(k)] = (k, v)
        for k in cl.CHAMPIONS:
            kinds[_n(k)] = (k, "champion")
    except Exception:              # the advisor module is optional here: fall back to the JSON copy
        for k, v in cfg.get("specific_fallback", {}).items():
            kinds[_n(k)] = (k, v)
    data_names = set()
    for f in sorted(KNOWLEDGE_DIR.glob("*.json")):
        try:
            data_names |= {_n(k) for k in json.loads(f.read_text(encoding="utf-8")).get("cards", {})}
        except (OSError, ValueError):
            pass
    base = {_n(x) for x in cfg.get("base_cards", [])}
    try:
        cov = json.loads(SYN_PATH.read_text(encoding="utf-8")).get("advisor_rule_coverage", {})
        base |= {_n(k) for k, v in cov.items() if isinstance(v, dict) and v.get("has_card_rule")}
    except (OSError, ValueError):
        pass
    _BOT["t"] = {"kinds": kinds, "data": data_names, "base": base}
    return _BOT["t"]


def playability(card, doc=None):
    """(score, level, kind) of how well the advisor plays `card`; score from data/draft.json bot_playability."""
    doc = doc or load()
    cfg = doc.get("bot_playability", {})
    lv = cfg.get("levels", {"base": 2.0, "specific": 1.0, "data": 0.0, "generic": -1.5})
    t = _bot_tables(doc)
    n = _n(card)
    kind = t["kinds"].get(n, (None, None))[1]
    if n in t["base"]:
        level = "base"
    elif kind is not None:
        level = "specific"
    elif n in t["data"]:
        level = "data"
    else:
        level = "generic"
    s = lv.get(level, 0.0)
    for k, v in cfg.get("weak", {}).items():
        if _n(k) == n:
            s += v
    return s, level, kind


def pushable_wc(card, doc=None):
    """True when the advisor has a push rule for this win condition (cardlogic UNIT_KIND wc_fast / wc_heavy / wc_anywhere,
    spawn-at-tower spells, or a base card)."""
    doc = doc or load()
    t = _bot_tables(doc)
    kind = t["kinds"].get(_n(card), (None, None))[1]
    return kind in ("wc_fast", "wc_heavy", "wc_anywhere", "spawn_tower") or _n(card) == "giant"


def _strip(name):
    for p in ("Evo ", "Hero "):
        if name.startswith(p):
            return name[len(p):]
    return name


def _meta():
    """Pair weights from data/meta_decks.json (co-occurrence in a meta list) and data/synergies.json (pairs, triples as
    pairs, anti-synergies negative)."""
    if "m" in _META:
        return _META["m"]
    pairs = {}

    def add(a, b, v):
        if not a or not b or a == b:
            return
        k = frozenset((_n(a), _n(b)))
        pairs[k] = pairs.get(k, 0.0) + v
    try:
        for d in json.loads(META_PATH.read_text(encoding="utf-8")).get("decks", []):
            cards = [_strip(c) for c in d.get("cards", []) if c and c != "?"]
            for i, a in enumerate(cards):
                for b in cards[i + 1:]:
                    add(a, b, 1.0)
    except (OSError, ValueError):
        pass
    meta = dict(pairs)
    syn = {}
    try:
        s = json.loads(SYN_PATH.read_text(encoding="utf-8"))
        for p in s.get("pairs", []):
            syn[frozenset((_n(p["a"]), _n(p["b"])))] = syn.get(frozenset((_n(p["a"]), _n(p["b"]))), 0.0) + float(p.get("weight", 0))
        for tr in s.get("triples", []) + s.get("anti_synergies", []):
            cs = tr.get("cards", [])
            for i, a in enumerate(cs):
                for b in cs[i + 1:]:
                    k = frozenset((_n(a), _n(b)))
                    syn[k] = syn.get(k, 0.0) + float(tr.get("weight", 0)) / 2.0
    except (OSError, ValueError, KeyError):
        pass
    _META["m"] = {"meta": meta, "syn": syn}
    return _META["m"]


def load(path=None):
    key = str(path or DATA_PATH)
    if key not in _CACHE:
        with open(path or DATA_PATH, encoding="utf-8") as f:
            doc = json.load(f)
        doc["_cards"] = {cardstats._norm(k): (k, v) for k, v in doc["cards"].items()}
        doc["_extra"] = {cardstats._norm(k): v for k, v in doc.get("extra_cards", {}).items()}
        doc["_pairs"] = {}
        for p in doc["pairs"]:
            doc["_pairs"][frozenset((cardstats._norm(p["a"]), cardstats._norm(p["b"])))] = p
        doc["_counters"] = {cardstats._norm(k): {cardstats._norm(x) for x in v}
                            for k, v in doc["countered_by"].items()}
        doc["_tags"] = {t: {cardstats._norm(x) for x in v} for t, v in doc["threat_tags"].items()}
        doc["_partners"] = {cardstats._norm(k): {cardstats._norm(x) for x in v}
                            for k, v in doc["needs_partner"].items()}
        doc["_excluded"] = {cardstats._norm(x) for x in doc["excluded_from_triple_draft"]}
        _CACHE[key] = doc
    return _CACHE[key]


def _n(name):
    return cardstats._norm(name)


def info(name, doc=None):
    """Curated record for a card: dict(name, tier, roles, known, cost, cost_assumed,
    air, excluded).  Unknown cards get the default tier and no roles."""
    doc = doc or load()
    n = _n(name)
    hit = doc["_cards"].get(n)
    rec = hit[1] if hit else None
    roles = set(rec["roles"]) if rec else set()
    pr = load_principles()
    cost = cardstats.cost(name)
    assumed = False
    if n in pr["_cost_fix"]:
        cost = pr["_cost_fix"][n]            # user-confirmed cost (Little Prince 3)
    elif cost is None and n in doc["_extra"]:
        cost = doc["_extra"][n]["elixir"]
        assumed = True
    air = cardstats.targets_air(name)
    if air and cardstats.targets_buildings_only(name):
        air = False                           # Golem / Lava Hound / Giant 'air' flag in the dataset: they only hit buildings, no air defence
    c = cardstats.card(name)
    is_champion = bool(c and c.get("rarity") in doc.get("excluded_rarities", []))
    if n in pr["_unplayable"]:
        is_champion = True                    # not a real / playable card, or a tower troop (user list + manifest playable:false)
    return {
        "name": hit[0] if hit else (c["name"] if c else str(name)),
        "tier": rec["tier"] if rec else doc["defaults"]["tier"],
        "roles": roles,
        "known": rec is not None,
        "cost": cost,
        "cost_assumed": assumed,
        "air": bool(air) or ("air_defense" in roles),
        "excluded": n in doc["_excluded"] or is_champion,
    }


def _role_counts(infos):
    cnt = {}
    for i in infos:
        for r in i["roles"]:
            cnt[r] = cnt.get(r, 0) + 1
        if i["air"]:
            cnt["air_target"] = cnt.get("air_target", 0) + 1
    return cnt


def _avg(costs, extra_cost, fill, total):
    s = sum(costs) + extra_cost
    n = len(costs) + 1
    return (s + max(0, total - n) * fill) / total


def deck_summary(cards, total=TOTAL_PICKS, doc=None):
    """Quick description of a (partial) deck: average elixir, role counts, warnings."""
    doc = doc or load()
    infos = [info(c, doc) for c in cards]
    costs = [i["cost"] if i["cost"] is not None else doc["defaults"]["cost"] for i in infos]
    cnt = _role_counts(infos)
    warn = []
    if len(cards) >= total // 2 and not cnt.get("win_condition"):
        warn.append("no win condition")
    if len(cards) == total:
        if cnt.get("air_target", 0) < 2:
            warn.append("fewer than 2 air-targeting cards")
        if not cnt.get("small_spell") and not cnt.get("big_spell"):
            warn.append("no spell")
    avg = sum(costs) / len(costs) if costs else 0.0
    if avg > doc["elixir"]["hard_cap"]:
        warn.append("average elixir above %.1f" % doc["elixir"]["hard_cap"])
    needs = load_principles().get("needs") or _DEFAULT_NEEDS
    return {"avg_elixir": round(avg, 2), "roles": cnt, "warnings": warn,
            "unmet_needs": unmet_needs(infos, (needs.get("hard") or []) + (needs.get("soft") or []))}


def _syn_counters():
    """{norm card: {norm hard counters}} from data/synergies.json counters."""
    if "c" not in _META:
        out = {}
        try:
            for c in json.loads(SYN_PATH.read_text(encoding="utf-8")).get("counters", []):
                out.setdefault(_n(c["card"]), set()).update(_n(x) for x in c.get("hard_countered_by", []))
        except (OSError, ValueError, KeyError):
            pass
        _META["c"] = out
    return _META["c"]


def _score(card, picked, opp_picks, shared, total, doc, perspective_opp=None, opp_offered=None, deny_weight=0.0):
    w = doc["weights"]
    pr = load_principles()
    me = info(card, doc)
    mine = [info(c, doc) for c in picked]
    opp = [info(c, doc) for c in (opp_picks or [])]
    bd, notes = {}, []
    k = len(picked)  # picks already made
    left_after = total - k - 1

    bd["tier"] = w["tier"] * me["tier"]
    if not me["known"]:
        bd["unknown_card"] = w["unknown_card"]
        notes.append("card not in draft.json: default tier, no roles")
    if me["excluded"]:
        bd["excluded"] = w["excluded"]
        notes.append("card should never appear in Triple Draft (champion or excluded)")

    # win-condition availability
    have_wc = sum(1 for i in mine if "win_condition" in i["roles"])
    is_wc = "win_condition" in me["roles"]
    wcp = 0.0
    push = pushable_wc(card, doc) if is_wc else False
    if is_wc and have_wc == 0:
        # early: a win condition is worth taking first; late: even more. One the advisor has no push rule for counts less.
        wcp = w["win_condition_first"] * (1.0 + k / max(1, total - 1))
        if not push:
            wcp *= w.get("win_condition_unpushable_factor", 1.0)
            notes.append("first win condition (advisor has no push rule for it)")
        else:
            notes.append("first win condition")
    elif is_wc and have_wc == 1:
        sw = pr.get("second_wc")
        if sw:
            # P2 (draft_principles.json): a second win condition costs at every pick; a cheap chip secondary less
            wcp = float(sw.get("penalty", -2.0))
            if _n(card) in {_n(x) for x in sw.get("cheap_secondary", [])}:
                wcp *= float(sw.get("cheap_secondary_factor", 0.4))
        else:
            wcp = w["win_condition_second"] if k >= total // 2 else 0.0
        notes.append("second win condition (backup)")
    elif is_wc:
        wcp = w["win_condition_extra"]
        notes.append("third win condition: wasteful")
    elif have_wc == 0:
        # we pass on a win condition: risk grows as picks run out
        frac = (k / max(1, total - 1)) ** 2
        wcp = w["win_condition_missing_late"] * frac * -1.0
        if left_after == 0:
            notes.append("last pick and still no win condition")
    bd["win_condition"] = wcp

    # expensive win conditions: the bot rarely banks the 8+ elixir its heavy-push gate needs (Goblin Giant 6 never played,
    # 2026-11-26 210146_m1). Softer when the rest of the deck is cheap.
    c_cost0 = me["cost"] if me["cost"] is not None else doc["defaults"]["cost"]
    ew = doc.get("expensive_wc", {})
    if is_wc and c_cost0 >= ew.get("from_cost", 6):
        rest = [i["cost"] if i["cost"] is not None else doc["defaults"]["cost"] for i in mine]
        rest_avg = sum(rest) / len(rest) if rest else doc["defaults"]["fill_cost"]
        lo_avg, hi_avg = ew.get("cheap_rest_avg", 2.8), ew.get("dear_rest_avg", 3.5)
        f = min(1.0, max(ew.get("min_factor", 0.3), (rest_avg - lo_avg) / max(0.1, hi_avg - lo_avg)))
        bd["expensive_wc"] = ew.get("per_elixir", -1.5) * (c_cost0 - ew.get("from_cost", 6) + 1) * f
        notes.append("expensive win condition (%d elixir, rest of deck avg %.1f)" % (c_cost0, rest_avg))
    if is_wc and push:
        kind = playability(card, doc)[2]
        kb = doc.get("wc_kind_bonus", {}).get(kind, 0.0)
        if kb:
            bd["wc_kind"] = kb
            notes.append("win condition kind %s" % kind)

    # how well the advisor plays it (specific rules > data-derived > generic)
    ps_, lvl, _kind = playability(card, doc)
    bd["playability"] = w.get("playability", 1.0) * ps_
    notes.append("bot plays it: %s" % lvl)

    # deck coherence (P3-P6, data/draft_principles.json needs): the hard needs (1 win condition, 2 air answers, a spell, a building or tank killer)
    # must fit in the picks left; soft needs (small AND big spell, splash, a third air answer) earn a smaller bonus
    needs = pr.get("needs") or _DEFAULT_NEEDS
    hard = needs.get("hard") or _DEFAULT_NEEDS["hard"]
    u0, u1 = len(unmet_needs(mine, hard)), len(unmet_needs(mine + [me], hard))
    co = 0.0
    if u1 < u0:
        co += w.get("coherence_fill", 0.8) * (u0 - u1) * (1.0 + k / total)
    if u1 > left_after:
        co += w.get("coherence_block", -3.0) * (u1 - left_after)
        notes.append("deck can no longer cover its needs (%d unmet, %d picks left)" % (u1, left_after))
    bd["coherence"] = co
    soft = needs.get("soft") or []
    if soft:
        s0, s1 = unmet_needs(mine, soft), unmet_needs(mine + [me], soft)
        sc = float(needs.get("soft_fill", 0.6)) * (len(s0) - len(s1)) * (2.0 * k / total)      # gap filling is a late-pick job (TC pick order)
        if len(s1) < len(s0):
            notes.append("covers " + ", ".join(sorted(set(s0) - set(s1)) or ["a soft need"]))
        if left_after == 0 and s1:
            sc += float(needs.get("soft_block", -0.8)) * len(s1)
        bd["needs_soft"] = sc

    # P11: what the logs say about how this bot plays the card (tools/bot_card_stats.py -> data/bot_card_outcomes.json)
    adj = pr["_outcomes"].get(_n(card))
    if adj:
        bd["bot_outcome"] = float((pr.get("bot_outcome") or {}).get("weight", 1.0)) * adj
        notes.append("logged bot outcome %+.2f" % adj)

    # role coverage (candidate's roles counted on top of what we have)
    base = _role_counts(mine)
    cand = _role_counts([me])
    rp = 0.0
    urgency = 1.0 + k / total
    for role, tgt in doc["role_targets"].items():
        if role == "win_condition":
            continue
        if not cand.get(role):
            continue
        have = base.get(role, 0)
        rw = doc["role_weight"].get(role, 1.0)
        if have < tgt["want"]:
            rp += w["role_need"] * rw * urgency
            notes.append("fills role " + role)
        elif have >= tgt["cap"]:
            rp += w["role_surplus"] * rw
            notes.append("surplus role " + role)
    cap = w["role_bonus_cap"]
    bd["roles"] = min(rp, cap)

    # synergy with our picks
    sp = 0.0
    for m in mine:
        p = doc["_pairs"].get(frozenset((_n(card), _n(m["name"]))))
        if p:
            sp += w["synergy"] * p["value"]
            notes.append("synergy with %s (%s)" % (m["name"], p["src"]))
    bd["synergy"] = sp

    # meta-deck co-occurrence and synergies.json pairs (capped)
    mt = _meta()
    ms = 0.0
    for m in mine:
        key = frozenset((_n(card), _n(m["name"])))
        ms += w.get("meta_pair", 0.4) * mt["meta"].get(key, 0.0) + w.get("syn_pair", 1.0) * mt["syn"].get(key, 0.0)
    cap_m = w.get("meta_cap", 1.5)
    bd["meta_synergy"] = max(-cap_m, min(cap_m, ms))

    # needs a partner (Graveyard, Sparky, Lava Hound...)
    ps = doc["_partners"].get(_n(card))
    if ps and not any(_n(m["name"]) in ps for m in mine):
        bd["needs_partner"] = w["needs_partner"]
        notes.append("needs a partner we do not have yet")

    # average elixir: project the final deck assuming the rest cost fill_cost
    costs = [i["cost"] if i["cost"] is not None else doc["defaults"]["cost"] for i in mine]
    c_cost = me["cost"] if me["cost"] is not None else doc["defaults"]["cost"]
    proj = _avg(costs, c_cost, float((pr.get("elixir") or {}).get("fill_cost", doc["defaults"]["fill_cost"])), total)
    lo, hi = doc["elixir"]["target_low"], doc["elixir"]["target_high"]
    ep = 0.0
    if proj > hi:
        ep = w["elixir_over"] * (proj - hi) / 0.5
        notes.append("projected avg %.2f above %.1f" % (proj, hi))
    elif proj < lo:
        ep = w["elixir_under"] * (lo - proj) / 0.5
    bd["elixir"] = ep
    if me["cost_assumed"]:
        notes.append("cost assumed, not in dataset")

    # counters to what the opponent has
    cp = 0.0
    # weighted opponent cards: known picks count 1, each card the opponent was OFFERED (the 'Opponent Chooses From' row,
    # they take one of three) counts w['opp_offer_weight'] (1/3 by default)
    ow = w.get("opp_offer_weight", 1.0 / 3.0)
    wopp = [(o, 1.0) for o in opp] + [(info(c, doc), ow) for c in (opp_offered or []) if c]
    if wopp:
        tag_need = {"tank_threat": "tank_killer", "swarm": "swarm_clear",
                    "air_threat": "air_target", "building_target": "building_defense"}
        for tag, role in tag_need.items():
            n_threat = sum(wt for o, wt in wopp if _n(o["name"]) in doc["_tags"][tag])
            if n_threat and (role in me["roles"] or (role == "air_target" and me["air"])):
                cp += w["counter_opponent"] * min(n_threat, 2)
                notes.append("answers opponent %s x%.1f" % (tag, n_threat))
        # direct hard counter lists (draft.json countered_by + synergies.json counters)
        for o, wt in wopp:
            if _n(card) in doc["_counters"].get(_n(o["name"]), ()) or _n(card) in _syn_counters().get(_n(o["name"]), ()):
                cp += w["counter_opponent"] * wt
                notes.append("hard counter to " + o["name"] + ("" if wt == 1.0 else " (offered to them)"))
        bd["counters"] = cp
        # their picks / offers that counter this card when it is a win condition
        if is_wc:
            pen = 0.0
            cb = doc["_counters"].get(_n(card), set()) | _syn_counters().get(_n(card), set())
            hits = [(o["name"], wt) for o, wt in wopp if _n(o["name"]) in cb]
            if hits:
                pen = w["countered_by_opponent"] * min(sum(wt for _x, wt in hits), 2)
                notes.append("opponent holds / is offered counters: " + ", ".join(x for x, _w in hits))
            bd["countered_by_opponent"] = pen
    else:
        bd["counters"] = 0.0

    # P10 denial: what the card is worth to the OPPONENT if we pass it (counts fully only when passed cards really reach them; the runner measures that)
    if deny_weight and perspective_opp is None:
        dv = deny_value(card, picked, doc)
        if dv > 0:
            bd["deny"] = deny_weight * dv
            notes.append("denial: worth %.1f to the opponent" % dv)
    total_score = sum(bd.values())
    return {"card": me["name"], "total": round(total_score, 3),
            "breakdown": {k_: round(v, 3) for k_, v in bd.items()}, "notes": notes,
            "cost": me["cost"], "projected_avg_elixir": round(proj, 2)}


def deny_value(card, our_picks, doc=None):
    """P10: how much `card` would be worth to the opponent above data/draft_principles.json deny.baseline: its tier, plus counter_bonus for every
    card of ours it hard-counters (our win condition counts double). 0 when below the baseline or excluded."""
    doc = doc or load()
    dcfg = load_principles().get("deny") or {}
    me = info(card, doc)
    if me["excluded"]:
        return 0.0
    v = float(me["tier"])
    for c in our_picks or ():
        oi = info(c, doc)
        cb = doc["_counters"].get(_n(oi["name"]), set()) | _syn_counters().get(_n(oi["name"]), set())
        if _n(card) in cb:
            v += float(dcfg.get("counter_bonus", 2.0)) * (2.0 if "win_condition" in oi["roles"] else 1.0)
    return max(0.0, v - float(dcfg.get("baseline", 6.0)))


def deny_weight_for(split=None):
    """Denial weight: split True (a card we passed showed up in the opponent's options) -> weight_split, False (measured independent) ->
    weight_independent, None (not known yet) -> weight_prior (a small hedge: the user says passed cards go to the opponent)."""
    d = load_principles().get("deny") or {}
    if split is True:
        return float(d.get("weight_split", 0.4))
    if split is False:
        return float(d.get("weight_independent", 0.0))
    return float(d.get("weight_prior", 0.15))


def choose_pick(offered, picked=(), opponent_picks=None, opponent_offered=None,
                shared_offers=False, total=TOTAL_PICKS, doc=None, deny_weight=None, split=None):
    """Rank the offered cards.  Returns dict(pick, ranking, summary).

    offered: names offered to us now (usually 3).  picked: our cards so far.
    opponent_picks: their cards if known (often unknown: the game hides picks until play).
    opponent_offered: the 3 cards the opponent is choosing from now, if the screen shows
    them: a flat list or one list per round (every 'Opponent Chooses From' row seen so far).
    Each offered card counts 1/3 of a known pick in the counter terms (weights.opp_offer_weight).
    shared_offers: True for modes where both players draw from the same cards (denial then counts fully).
    split: True / False / None = passed cards measured to reach the opponent / measured not to / unknown (DraftRunner.split_evidence);
    sets the denial weight (draft_principles.json deny) unless deny_weight is given.
    """
    doc = doc or load()
    if deny_weight is None:
        deny_weight = deny_weight_for(True if shared_offers else split)
    offered = [o for o in offered if o]
    if not offered:
        raise ValueError("no offered cards")
    flat = []
    for x in (opponent_offered or []):
        if isinstance(x, (list, tuple)):
            flat.extend(c for c in x if c)
        elif x:
            flat.append(x)
    ranking = [_score(c, list(picked), list(opponent_picks or []), shared_offers, total, doc, opp_offered=flat, deny_weight=deny_weight)
               for c in offered]
    ranking.sort(key=lambda r: (-r["total"], r["card"]))
    after = list(picked) + [ranking[0]["card"]]
    return {"pick": ranking[0]["card"], "ranking": ranking,
            "summary": deck_summary(after, total, doc), "opponent_offered": list(opponent_offered or [])}


def explain(result):
    """Human-readable lines for a choose_pick result."""
    out = []
    for i, r in enumerate(result["ranking"]):
        parts = ", ".join("%s %+.1f" % (k, v) for k, v in r["breakdown"].items() if v)
        out.append("%s%s %.1f  [%s]  %s" % ("*" if i == 0 else " ", r["card"], r["total"], parts,
                                             "; ".join(r["notes"])))
    return "\n".join(out)
