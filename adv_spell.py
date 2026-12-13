"""Value spells and defending under fire (2026-12-08): a last overlay for `advise.advise()`.

Why: tools/eval_bot.py on the rule chain (2026-12-07, 3 seeds) scored spell 17 / 100 (about 80 good casts against ~670 missed moments
where an affordable spell would have killed its archived 75th-percentile value) and hold_hit 27 / 100 (the chain held in ~3 of 4 moments
where a tower of ours was losing hp and a card was affordable). Both rules below only act when the chain chose HOLD; they never replace a play.

  S1 value spell   Arrows / Fireball in hand and affordable: advise.plan_spell on the enemy troops (buildings skipped) gives the elixir the
                   blast destroys at the predicted landing. Cast when value >= cost + EDGE (Fireball) / cost + EDGE_ARROWS, at least
                   MIN_KILLED units mostly destroyed, typed units in the blast, and the learned cast / hold model (brain_spell, when its
                   weights load) does not prefer holding.
  S2 under fire    a tower of ours is losing hp (state hp_loss_rate) and enemy troops worth >= FIRE_VALUE elixir stand in that lane on our
                   side: the cheapest affordable troop that can hit every attacker type (never the win condition, never a spell) goes in
                   front of that tower. Skipped while the tower is healthy and the attackers are tiny (the tower answers those).
Returns `out` itself (the same object) whenever no rule fires. Each rule has its own switch.
"""
from __future__ import annotations

import math

SPELL_GATE = True
S1_VALUE_SPELL = True
S2_UNDER_FIRE = True

EDGE = 0.5                  # S1 Fireball: destroy at least cost + this (a positive elixir trade, not an even one)
EDGE_ARROWS = 0.0           # S1 Arrows: 3 elixir; a swarm card killed whole is already worth it (Skeleton Army, Goblin Gang, Minions)
MIN_KILLED = 1              # S1: units mostly destroyed (stake fraction >= 0.5) inside the blast
MIN_Y = 100.0               # S1: ignore units behind the enemy towers (prediction too far ahead, travel long)
FIRE_VALUE = 1.5            # S2: attackers in the lane worth at least this much elixir
TINY_TOWER = 0.5            # S2: below this bar the tower is defended whatever the attackers are worth
DEFEND_DY = 45.0            # S2: melee answers this many px in front of (above) our tower row; ranged ones at advise.RANGED_Y


def _num(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def _adv():
    try:
        import advise
        return advise
    except Exception:           # noqa: BLE001
        return None


def _troops(state: dict, adv, min_y: float) -> list[dict]:
    res = []
    for u in state.get("enemy_units") or []:
        if not isinstance(u, dict) or u.get("stale") or not _num(u.get("x")) or not _num(u.get("y")) or u["y"] < min_y:
            continue
        try:
            if adv.is_ghost(u) or adv.is_building_type(u.get("type")):
                continue
        except Exception:       # noqa: BLE001
            pass
        res.append(u)
    return res


def _fired(memory: dict, rule: str) -> None:
    m = memory.setdefault("adv_spell", {"fired": {}})
    m["fired"][rule] = int(m["fired"].get(rule) or 0) + 1


def _lead(state: dict, adv) -> float:
    return min(adv.MAX_LEAD_S, max(0.0, float(state.get("age_s") or 0.0)) + float(state.get("drag_s", adv.DRAG_LATENCY_S)))


def _brain_spell_ok(state: dict, kb: dict, name: str, aim) -> bool:
    """The learned cast / hold model's veto: False only when it loads and prefers holding."""
    try:
        import brain_spell
        r = brain_spell.score(state, kb, name, aim)
    except Exception:           # noqa: BLE001
        return True
    if not r or "cast" not in r:
        return True
    return bool(r["cast"])


def value_spell(state: dict, kb: dict, adv, hand: list[dict], el: float) -> tuple[dict, dict] | None:
    cards = (kb or {}).get("cards") or {}
    enemies = _troops(state, adv, MIN_Y)
    if not enemies:
        return None
    lead = _lead(state, adv)
    best = None
    for c in hand:
        if c["name"] not in adv.SPELLS or c["cost"] > el:
            continue
        try:
            pl = adv.plan_spell(c["name"], enemies, cards, lead)
        except Exception:       # noqa: BLE001
            continue
        if not pl or not pl.get("typed") or int(pl.get("killed") or 0) < MIN_KILLED:
            continue
        edge = EDGE_ARROWS if c["name"] == "Arrows" else EDGE
        gain = float(pl["value"]) - c["cost"]
        if gain < edge:
            continue
        if not _brain_spell_ok(state, kb, c["name"], (pl["x"], pl["y"])):
            continue
        if best is None or gain > best[0]:
            best = (gain, c, pl)
    return None if best is None else (best[1], best[2])


def _attacker_value(units: list[dict], cards: dict, adv) -> float:
    fix = {}
    try:
        fix = adv.visible_share_fix(units, cards)
    except Exception:           # noqa: BLE001
        pass
    v = 0.0
    for u in units:
        t = u.get("type")
        if not t:
            v += 1.0
            continue
        try:
            v += fix.get(t, adv.unit_stake(u, cards, "Arrows")[0])
        except Exception:       # noqa: BLE001
            v += 1.0
    return v


def _tower_frac(state: dict, key: str):
    tw = (state.get("towers") or {}).get(key)
    if isinstance(tw, dict):
        tw = tw.get("frac", tw.get("hp"))
    return float(tw) if _num(tw) else None


def under_fire(state: dict, kb: dict, adv, hand: list[dict], el: float) -> tuple[dict, str, float, float, str] | None:
    rate = state.get("hp_loss_rate") or {}
    cards = (kb or {}).get("cards") or {}
    troops = _troops(state, adv, adv.RIVER_Y)
    best = None
    for lane in ("left", "right"):
        r = rate.get("your_" + lane)
        if not _num(r) or r <= 0:
            continue
        att = [u for u in troops if adv.lane_of(u["x"]) == lane]
        if not att:
            continue
        val = _attacker_value(att, cards, adv)
        frac = _tower_frac(state, "your_" + lane)
        if val < FIRE_VALUE and (frac is None or frac >= TINY_TOWER):
            continue
        types = {u.get("type") for u in att if u.get("type")}
        opts = []
        for c in hand:
            if c["cost"] > el:
                continue
            try:
                if adv.is_spell_card(c["name"]) or adv.is_building_type(c["name"]) or adv._r8_is_wc(c["name"], kb):
                    continue
            except Exception:   # noqa: BLE001
                continue
            if any(adv.can_hit(c["name"], t) is False for t in types):
                continue
            opts.append(c)
        if not opts:
            continue
        c = min(opts, key=lambda o: (o["cost"], o["name"]))
        if best is None or r > best[0]:
            best = (r, c, lane, val)
    if best is None:
        return None
    _, c, lane, val = best
    tx = adv.ENEMY_TOWER_XY[lane][0]
    ranged = False
    try:
        prof = adv.cl.profile(c["name"])
        ranged = float(getattr(prof, "range_t", 0) or 0) >= 3.0
    except Exception:           # noqa: BLE001
        ranged = c["name"] in ("Archers", "Musketeer", "Spear Goblins", "Dart Goblin", "Magic Archer", "Wizard", "Electro Wizard")
    ty = adv.RANGED_Y if ranged else adv.MY_TOWER_Y - DEFEND_DY
    why = f"S2 under fire: our {lane} tower is losing hp to {val:.1f} elixir of attackers; {c['name']} ({c['cost']:.0f}) defends in front of it"
    return c, lane, tx, ty, why


def apply(state: dict, kb: dict, frame_scale: float, memory: dict, out: dict) -> dict:
    if not SPELL_GATE or not isinstance(out, dict) or not isinstance(state, dict) or out.get("action") != "hold":
        return out
    if state.get("status") != "ok" or not state.get("in_match") or not _num(state.get("elixir")) or not state.get("window"):
        return out
    adv = _adv()
    if adv is None:
        return out
    memory = memory if memory is not None else {}
    try:
        import adv_plan
        hand = adv_plan._hand(state, kb, adv)
    except Exception:           # noqa: BLE001
        return out
    if not hand:
        return out
    el = float(state["elixir"])

    if S2_UNDER_FIRE:
        r = under_fire(state, kb, adv, hand, el)
        if r is not None:
            c, lane, tx, ty, why = r
            _fired(memory, "s2_under_fire")
            return adv_plan._play(state, kb, frame_scale, adv, c, lane, tx, ty, why, "spell_s2_under_fire")

    if S1_VALUE_SPELL:
        r = value_spell(state, kb, adv, hand, el)
        if r is not None:
            c, pl = r
            lane = adv.lane_of(pl["x"])
            why = (f"S1 value spell: {c['name']} kills {pl['value']:.1f} elixir ({pl['killed']} unit(s) of {pl['n']} in the blast) "
                   f"for {c['cost']:.0f}")
            _fired(memory, "s1_value_spell")
            res = adv_plan._play(state, kb, frame_scale, adv, c, lane, pl["x"], pl["y"], why, "spell_s1_value")
            return res
    return out
