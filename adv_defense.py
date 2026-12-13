"""Defence add-on for advise.advise(): fast chargers are answered when they are SEEN, bridge spam gets one cheap card per decision.

Call it as the LAST step of advise.advise(), after r21_reserve_gate:   out = adv_defense.apply(state, kb, frame_scale, memory, out)

Measured on the saved matches (scratch scripts measure.py / ram.py / spam2.py, exec_log joined on wall time), 2026-12-03 .. 12-05:
  Battle Ram, 314 episodes in 117 matches, first seen on their side: first seen at y 304 (median: it is dropped at the bridge), named 0.53 s later
  (median; p90 6.3 s), first card in that lane 2.18 s after the name (median; p75 3.7 s) with the ram at y 341, our unit visible 2.0 s after the
  batch with the ram at y 405. The ram's median y by time since first seen: 308 (1 s), 328 (2 s), 348 (3 s), 382 (4 s), 426 (5 s), 459 (6 s, at the
  tower). 164 of 314 reached y >= 440 and 177 cost the tower 100+ hit points. 2026-12-05 only (55 episodes): mean tower loss 175 when the card
  was chosen with the ram at y <= 330, 231 at 331-385, 648 at 386+ (n 29 / 14 / 8); by first card: Mini P.E.K.K.A 165 (n 15), Knight 169 (7),
  Valkyrie 240 (6), Cannon 391 (11), Bomber 623 (6).
  The holds between the name and the card: "no threat" (the ram is above THREAT_Y 330), "has not reached the river yet; the building goes down when
  it does" (round 19), "would leave # elixir (reserve) and the group is not at the tower yet", the round 21 reserve.
  Bridge spam (3+ enemy deploys first seen at y >= 285 in one lane inside 10 s): 112 windows in 298 matches, their cost 10 (median), ours in that
  lane 7.5 in 2 cards, mean tower loss 442. Loss did not follow our spend (457 when we spent more than they did + 1, n 18; 415 when 3+ less, n 46).

Rules (each can be switched off with its gate):
  D1 fast charger: a typed fast win condition / charger (FAST_CHARGERS) from D1_MIN_Y down, not moving away, in a lane that has no answer yet, is
     answered NOW with the cheapest card in hand that deals its hit points before it reaches the tower (stats; troops before buildings for
     advise.RAM_TYPES, buildings first for the other building-targeters), else with the card that deals the largest share. Melee lands just in
     front of where the charger will be when the card lands, ranged behind that point, a building on the pull tile. The play is recorded in
     memory["answers"] so round 29 counts it; D1 itself spends nothing when the lane already got the attack's value + R29_MARGIN in R29_WINDOW_S.
  D2 let it work: after a D1 card the lane gets no second defensive card until the charger's estimated arrival + D2_AFTER_ARRIVAL_S, unless
     more attackers came, the tower is being hit or under R29_TOWER, the group is worth R29_BIG, or we are at R29_CAP.
  D3 bridge spam: while a lane is being spammed, a defensive plan for it is cut to one card, and a first card dearer than the group's value +
     R29_MARGIN is swapped for the strongest cheaper card in hand that can hit the group. Not at R29_CAP elixir, not for a group worth R29_BIG, not
     with that tower under R29_TOWER.
  D4 Goblin Barrel and D5 measured matchups: see their sections below (D5 runs after D2, so a swapped card never skips D2's wait). D6 (off) widens
  D5's Arrows swap to Barbarian groups with untyped bodies.
Only the Battle Ram numbers are measured; the other FAST_CHARGERS use the same rule on the stats table (no Hog Rider was typed in these matches).
"""
from __future__ import annotations

import advise as A

D1_GATE = True
D3_GATE = False   # off: measured tower loss under bridge spam did not follow our spend
FAST_CHARGERS = {"Battle Ram", "Hog Rider", "Ram Rider", "Royal Hogs", "Wall Breakers", "Prince", "Dark Prince", "Bandit", "Elite Barbarians",
                 "Lumberjack"}
CHARGE_TYPES = {"Battle Ram", "Prince", "Dark Prince", "Ram Rider"}     # double speed once they have run a few tiles
D1_MIN_Y = 250.0            # about 7.5 tiles before the river: from here a charger is "heading to the bridge"
D1_MAX_Y = 480.0            # at the tower already: the other rules' at-the-tower paths decide
CONTACT_DY = 90.0           # measured: the ram's y stops at about 455-476 (tower row 545)
PRE_RIVER_PX_S = 20.0       # measured, Battle Ram: y 308 -> 348 between 1 s and 3 s after it was first seen (a speed-1.0 card)
POST_RIVER_PX_S = 40.0      # measured, Battle Ram: y 382 -> 426 between 4 s and 5 s
DEPLOY_S = 1.0              # every card's deploy time
MEET_PX = 45.0              # melee lands this far in front of the charger's predicted position
MELEE_MIN_Y = A.BRIDGE_ROW_Y            # one and a half rows below the river
MELEE_MAX_Y = 480.0
PULL_EXTRA_S = 2.5          # ASSUMPTION (not measured): a building on the pull tile delays a building-targeter by this long
D1_MIN_SHARE = 0.35         # a card that deals less than this share of the charger's hit points is not an answer
D1_SAME_TRACK_S = 6.0       # one D1 card per charger
NEAR_SHARE = 0.15           # when no card deals all its hit points in time, shares this close to the best count as equal: the cheapest goes
D2_GATE = True
D2_AFTER_ARRIVAL_S = 1.0    # the D1 answer is given until the charger's estimated arrival + this before the lane gets another card
DEFENDER_DPS = 80.0         # a typed friendly troop with at least this much damage per second already in the lane counts as the answer
SPAM_WINDOW_S = 12.0
SPAM_MIN = 3                # deploys first seen at the bridge in one lane inside the window
SPAM_SEEN_Y = 285.0
SPAM_SAME_DEPLOY_S = 0.7    # tracks first seen this close together are one card (Barbarians, Goblins)


def _num(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _units(state: dict, key: str) -> list[dict]:
    return [u for u in state.get(key) or [] if not u.get("stale") and _num(u.get("x")) and _num(u.get("y"))]


def _mem(memory: dict, now: float) -> dict:
    md = memory.get("advdef")
    if not isinstance(md, dict) or now < md.get("t", 0.0) - 1.0:
        md = memory["advdef"] = {"seen": {}, "d1": {}, "t": now}       # a new match
    md["t"] = now
    return md


def note_tracks(state: dict, memory: dict) -> dict:
    """Remembers where each enemy track was first seen; returns {'left': n, 'right': n}: bridge deploys per lane in the last SPAM_WINDOW_S."""
    now = float(state["t"])
    md = _mem(memory, now)
    seen = md["seen"]
    for u in _units(state, "enemy_units"):
        tid = u.get("track_id")
        if tid is not None and tid not in seen and not A.is_building_type(u.get("type")):
            first_y = u["y"] if float(u.get("age_s") or 0.0) <= 1.0 else None      # a track we meet when it is already old: unknown origin
            seen[tid] = {"t": now, "y": first_y, "lane": A.lane_of(u["x"])}
    for tid in [k for k, v in seen.items() if now - v["t"] > 4 * SPAM_WINDOW_S]:
        del seen[tid]
    n = {"left": 0, "right": 0}
    for ln in n:
        ts = sorted(v["t"] for v in seen.values() if v["lane"] == ln and v["y"] is not None and SPAM_SEEN_Y <= v["y"] < A.RIVER_Y + 30
                    and now - v["t"] <= SPAM_WINDOW_S)
        last = None
        for t in ts:
            if last is None or t - last > SPAM_SAME_DEPLOY_S:
                n[ln] += 1
            last = t
    md["spam"] = n
    return n


def arrival_s(u: dict) -> float:
    """Seconds until the unit reaches our princess tower (contact at tower row - CONTACT_DY)."""
    st = A._r18_stats(u.get("type"), False) or {}
    sp = max(1.0, float(st.get("speed") or 1.0))
    pre = PRE_RIVER_PX_S * sp
    post = (POST_RIVER_PX_S if u.get("type") in CHARGE_TYPES else PRE_RIVER_PX_S) * sp
    vy = u.get("vy")
    if _num(vy) and vy > post:
        post = float(vy)
    y, end = float(u["y"]), A.MY_TOWER_Y - CONTACT_DY
    t = max(0.0, DEPLOY_S - float(u["age_s"])) if _num(u.get("age_s")) else 0.0
    if y < A.RIVER_Y:
        t += (A.RIVER_Y - y) / pre
        y = float(A.RIVER_Y)
    return t + max(0.0, end - y) / post


def position_at(u: dict, lead_s: float) -> float:
    """The unit's y after lead_s (same two speeds as arrival_s)."""
    st = A._r18_stats(u.get("type"), False) or {}
    sp = max(1.0, float(st.get("speed") or 1.0))
    pre = PRE_RIVER_PX_S * sp
    post = (POST_RIVER_PX_S if u.get("type") in CHARGE_TYPES else PRE_RIVER_PX_S) * sp
    left = lead_s - (max(0.0, DEPLOY_S - float(u["age_s"])) if _num(u.get("age_s")) else 0.0)
    y = float(u["y"])
    if left <= 0:
        return y
    if y < A.RIVER_Y:
        step = min(left, (A.RIVER_Y - y) / pre)
        y += step * pre
        left -= step
    return y + left * post


def hand_cards(state: dict, kb: dict, elixir: float) -> list[dict]:
    """Named, affordable, non-spell, non-win-condition cards in hand with combat stats."""
    cards = kb.get("cards") or {}
    res = []
    for h in state.get("hand") or []:
        if not isinstance(h, dict) or h.get("state") != "card" or not h.get("card"):
            continue
        name = h["card"]
        cost = (cards.get(name) or {}).get("cost")
        if cost is None:
            cost = h.get("cost")
        if not _num(cost) or cost > elixir + 1e-6 or A.is_spell_card(name) or A._r8_is_wc(name, kb):
            continue
        st = A._r18_stats(name, True)
        if st is None or st["dmg"] <= 0:
            continue
        res.append({"slot": h["slot"], "name": name, "cost": float(cost), "st": st})
    return res


def _dps(st: dict) -> float:
    return st["n"] * st["dmg"] / max(0.1, st["hit_s"])


def share_before_tower(c: dict, u: dict, lead_s: float) -> float:
    """Share of the charger's hit points the card deals before it reaches the tower (the princess tower's own shots are not counted)."""
    est = A._r18_stats(u.get("type"), False)
    if est is None or A.can_hit(c["name"], u.get("type")) is False:
        return 0.0
    st = c["st"]
    if est["flying"] and not st["air"]:
        return 0.0
    t = arrival_s(u) - lead_s - 0.5 * st["hit_s"]                      # ASSUMPTION: the first hit lands half a hit interval after contact
    if st["building"] and est["bld_only"]:
        t += PULL_EXTRA_S
    return max(0.0, t) * _dps(st) / (est["hp"] * est["n"])


def choose_counter(cands: list[dict], u: dict, lead_s: float) -> tuple[dict, float] | None:
    scored = [(c, share_before_tower(c, u, lead_s)) for c in cands]
    scored = [(c, s) for c, s in scored if s >= D1_MIN_SHARE]
    if not scored:
        return None
    troops_first = u.get("type") in A.RAM_TYPES or not (A._r18_stats(u.get("type"), False) or {}).get("bld_only")
    kills = [(c, s) for c, s in scored if s >= 1.0]
    if kills:
        return min(kills, key=lambda cs: (cs[0]["st"]["building"] == troops_first, cs[0]["cost"], -cs[1]))
    best = max(s for _c, s in scored)                                  # nobody kills it alone: the cheapest card close to the best share
    return min(((c, s) for c, s in scored if s >= best - NEAR_SHARE), key=lambda cs: (cs[0]["cost"], -cs[1]))


def placement(c: dict, enemy_type: str | None, lane: str, y_pred: float) -> tuple[float, float]:
    st = c["st"]
    sign = 1.0 if lane == "left" else -1.0                             # toward the middle
    if st["building"]:
        x, y, _ = A.place_card(c["name"], enemy_type, lane, A.CENTER_X - sign * 1.5 * 22.0, 467.0)
    elif st["range"] >= 3.0:
        x = A.LANE_X[lane] + sign * 2 * 22.0
        y = min(max(y_pred + 0.9 * st["range"] * A.TILE_PX, MELEE_MIN_Y + 2 * A.TILE_PX), float(A.RANGED_Y))
    else:
        x = float(A.LANE_X[lane])
        y = min(max(y_pred + MEET_PX, MELEE_MIN_Y), MELEE_MAX_Y)
    if A.cl is not None and not st["building"]:
        for _ in range(8):                                             # never onto a tower's tiles
            if not A.cl._in_footprint(*A._tiles.ref_to_tile(x, y)):
                break
            y -= A.TILE_PX / 2.0
    return float(x), float(y)


def lane_spent(memory: dict, lane: str, now: float, skip: set | None = None) -> tuple[float, float]:
    """(elixir played defensively in the lane in the last R29_WINDOW_S, time of the last such play)."""
    rec = [a for a in memory.get("answers") or [] if a.get("lane") == lane and id(a) not in (skip or set())
           and 0 <= now - float(a.get("t") or -1e9) <= A.R29_WINDOW_S]
    return sum(float(a.get("cost") or 0.0) for a in rec), max((float(a["t"]) for a in rec), default=-1e9)


def _is_fixed(p: dict) -> bool:
    why = str(p.get("why") or "")
    return why.startswith("OVERRIDE") or "crown tower" in why


def d1_fast_charger(state: dict, kb: dict, frame_scale: float, memory: dict, out: dict) -> dict:
    now, el, win = float(state["t"]), float(state["elixir"]), state.get("window")
    md = _mem(memory, now)
    enemies = _units(state, "enemy_units")
    chargers = [u for u in enemies if u.get("type") in FAST_CHARGERS and D1_MIN_Y <= u["y"] <= D1_MAX_Y and not A.is_ghost(u)
                and not (_num(u.get("vy")) and u["vy"] < -5.0)]
    if not chargers or not win:
        return out
    plan = list(out.get("plan") or []) if out.get("action") == "play" else []
    if plan and _is_fixed(plan[0]):
        return out
    friendly = _units(state, "friendly_units")
    for u in sorted(chargers, key=lambda v: -v["y"]):
        ln = A.lane_of(u["x"])
        tid = u.get("track_id")
        if tid is not None and now - md["d1"].get(tid, -1e9) < D1_SAME_TRACK_S:
            continue
        if any((p.get("lane") in (ln, None) or A.is_building_type(p.get("card"))) and not A.is_spell_card(p.get("card")) for p in plan):
            continue                                                   # the chain is answering this lane in this very plan
        group = [e for e in enemies if A.lane_of(e["x"]) == ln and e["y"] >= D1_MIN_Y and not A.is_building_type(e.get("type"))]
        value = A.group_value(group, kb.get("cards") or {})
        spent, last = lane_spent(memory, ln, now)
        mine = [f for f in friendly if A.lane_of(f["x"]) == ln and A.RIVER_Y - 10 <= f["y"] <= A.MY_TOWER_Y]
        if now - last < A.DEFENSE_WAIT_S:
            continue                                                   # a card for this lane is landing
        if spent >= value + A.R29_MARGIN and mine:
            continue                                                   # round 29's budget: the lane already has what the attack is worth
        if any((A._r18_stats(f.get("type"), True) or {}).get("dmg") and not (A._r18_stats(f["type"], True) or {}).get("building")
               and _dps(A._r18_stats(f["type"], True)) >= DEFENDER_DPS and f["y"] >= u["y"] for f in mine):
            continue                                                   # a defender of ours already stands between it and the tower
        lead = A.DRAG_LATENCY_S + DEPLOY_S
        pick = choose_counter(hand_cards(state, kb, el), u, lead)
        if pick is None:
            continue
        c, share = pick
        tx, ty = placement(c, u.get("type"), ln, position_at(u, lead))
        why = (f"adv_defense fast charger: {u['type']} at y {u['y']:.0f} in the {ln} lane, about {arrival_s(u):.1f} s from the tower; {c['name']} "
               f"({c['cost']:g}) deals {min(share, 9.9) * 100:.0f} % of its hit points before it arrives"
               + (f" (was: {str(out.get('why') or '')[:90]})" if out.get("action") != "play" else ""))
        q = A._r8_mkplay(c["slot"], c["name"], c["cost"], ln, tx, ty, why, "advdef_fast", win, frame_scale)
        q["advdef"] = "fast"
        keep, left = [], el - c["cost"]
        for p in plan:                                                 # the earlier plan stays behind the answer as far as the elixir goes
            pc = float(p.get("cost") or 0.0)
            if p.get("slot") != c["slot"] and left - pc >= 0 and len(keep) < A.MAX_PLAN - 1:
                keep.append(p)
                left -= pc
        dropped = {p.get("card") for p in plan if p not in keep}
        answers = memory.setdefault("answers", [])
        answers[:] = [a for a in answers if not (a.get("t") == now and dropped & set(a.get("cards") or []))]
        answers.append({"t": now, "lane": ln, "x": u["x"], "y": u["y"], "n": len(group), "types": sorted({e["type"] for e in group if e.get("type")}),
                        "cards": [c["name"]], "cost": c["cost"]})
        if tid is not None:
            md["d1"][tid] = now
        md.setdefault("lane", {})[ln] = {"t": now, "until": now + arrival_s(u) + D2_AFTER_ARRIVAL_S, "n": len(group), "card": c["name"]}
        memory["advdef_fast"] = int(memory.get("advdef_fast") or 0) + 1
        res = A._finish_r8([q] + keep, el, out.get("opponent_est"))
        res["advdef"] = "fast"
        return res
    return out


# ---- D4 Goblin Barrel (2026-12-06) -------------------------------------------------------------------------------------------------------------
# A Goblin Barrel flies over the arena and drops three Goblins on a tower: the recorder never sees them cross the river, they simply appear beside
# our tower. Units first seen that deep were thrown, not walked. They are answered at once on the tower: a small spell that kills them, else a
# cheap troop on them (in 110059_m1 they got a Mini P.E.K.K.A in the middle, one target at a time). Unverified live.
D4_GATE = True
BARREL_DEPTH_PX = 110.0       # first seen at most this far in front of our tower row (or behind it)
BARREL_AGE_S = 2.5
BARREL_MIN = 2
BARREL_REPEAT_S = 4.0
BARREL_ORDER = ("Arrows", "The Log", "Barbarian Barrel", "Giant Snowball", "Valkyrie", "Guards", "Skeletons", "Goblins", "Spear Goblins", "Archers",
                "Bomber", "Knight", "Goblin Gang", "Skeleton Army", "Bats", "Minions", "Dark Prince", "Wizard", "Zap", "Musketeer", "Mini P.E.K.K.A")


def _cost(h: dict, kb: dict):
    c = ((kb.get("cards") or {}).get(h.get("card")) or {}).get("cost")
    if c is None:
        c = h.get("cost")
    if c is None:
        try:
            c = A.cl.cost_of(h.get("card"), kb)
        except Exception:      # noqa: BLE001
            c = None
    return c


def d4_barrel(state: dict, kb: dict, frame_scale: float, memory: dict, out: dict) -> dict:
    now, el, win = float(state["t"]), float(state["elixir"]), state.get("window")
    if not win:
        return out
    md = _mem(memory, now)
    seen = md["seen"]
    thrown = {"left": [], "right": []}
    for u in _units(state, "enemy_units"):
        v = seen.get(u.get("track_id"))
        if (v and v.get("y") is not None and v["y"] >= A.MY_TOWER_Y - BARREL_DEPTH_PX and now - v["t"] <= BARREL_AGE_S
                and not A.is_building_type(u.get("type")) and not A.is_ghost(u)):
            thrown[A.lane_of(u["x"])].append(u)
    plan = list(out.get("plan") or []) if out.get("action") == "play" else []
    if plan and _is_fixed(plan[0]):
        return out
    for ln, us in thrown.items():
        if len(us) < BARREL_MIN and not any(u.get("type") == "Goblins" for u in us):
            continue
        if now - md.setdefault("d4", {}).get(ln, -1e9) < BARREL_REPEAT_S or now - lane_spent(memory, ln, now)[1] < A.DEFENSE_WAIT_S:
            continue
        if any(p.get("lane") == ln and p.get("to_ref") and p["to_ref"][1] >= A.MY_TOWER_Y - BARREL_DEPTH_PX - 40 for p in plan):
            continue                                                   # the chain is already playing onto them
        hand = {h["card"]: h for h in state.get("hand") or [] if isinstance(h, dict) and h.get("state") == "card" and h.get("card")}
        pick = next((hand[n] for n in BARREL_ORDER if n in hand and _num(_cost(hand[n], kb)) and _cost(hand[n], kb) <= el + 1e-6), None)
        if pick is None:
            continue
        cost = float(_cost(pick, kb))
        cx, cy = sum(u["x"] for u in us) / len(us), sum(u["y"] for u in us) / len(us)
        if A.is_spell_card(pick["card"]):
            tx, ty = cx, cy
        else:                                                          # a troop beside the tower on the inner side, level with them
            tx = A.LANE_X[ln] + (55.0 if ln == "left" else -55.0)
            ty = min(max(cy, A.MY_TOWER_Y - 60.0), A.MY_TOWER_Y + 20.0)
        why = (f"adv_defense barrel: {len(us)} unit(s) appeared beside our {ln} tower without crossing the river (Goblin Barrel): "
               f"{pick['card']} ({cost:g}) on them at once" + (f" (was: {str(out.get('why') or '')[:80]})" if out.get("action") != "play" else ""))
        q = A._r8_mkplay(pick["slot"], pick["card"], cost, ln, tx, ty, why, "advdef_barrel", win, frame_scale)
        q["advdef"] = "barrel"
        keep, left = [], el - cost
        for p in plan:
            pc = float(p.get("cost") or 0.0)
            if p.get("slot") != pick["slot"] and left - pc >= 0 and len(keep) < A.MAX_PLAN - 1:
                keep.append(p)
                left -= pc
        memory.setdefault("answers", []).append({"t": now, "lane": ln, "x": cx, "y": cy, "n": len(us),
                                                 "types": sorted({u["type"] for u in us if u.get("type")}), "cards": [pick["card"]], "cost": cost})
        md["d4"][ln] = now
        memory["opp_barrel_t"] = now
        res = A._finish_r8([q] + keep, el, out.get("opponent_est"))
        res["advdef"] = "barrel"
        return res
    return out


# ---- D5 measured matchups (2026-12-07) ----------------------------------------------------------------------------------------------------------
# The first card a push gets decides most of the tower damage. Measured on the 293 archived matches of 2026-12-03 .. 12-06 that the bot played
# (2206 pushes: enemy tracks crossing the river, grouped per lane within 4 s; first card of ours in that lane within 3 s of the crossing; pushes of
# at most 3 units; damage = hit points that lane's princess tower lost until 20 s after the last crossing). Mean damage (pushes):
#   Mini P.E.K.K.A: Cannon 714 (16), Bomber 365 (16) | Musketeer 102 (6), Valkyrie 226 (9), Mini P.E.K.K.A 297 (23), Knight 334 (26)
#   Battle Ram:     Cannon 727 (27), Bomber 685 (6)  | Mini P.E.K.K.A 328 (8), Knight 354 (9)
#   Giant:          Bomber 470 (7)                   | Goblin Cage 39 (8), Cannon 240 (35)
#   Musketeer:      Bomber 614 (7)                   | Mini P.E.K.K.A 46 (5), Cannon 257 (5), Knight 364 (7)
#   Knight:         Bomber 296 (10), Arrows 796 (5)  | Valkyrie 30 (9), Knight 85 (12), Mini P.E.K.K.A 89 (23), Cannon 184 (13)
#   Barbarians:     Arrows 292 (7)                   | Cannon 167 (19), Bomber 205 (15), Valkyrie 211 (20)
#   Valkyrie:       Arrows 441 (6)                   | Mini P.E.K.K.A 284 (14)
# In the 30 most recent losses the chain still made these first plays in the open-loop replay (scratch replay_dump.py / replay_cats.py): Cannon on
# a Mini P.E.K.K.A / Battle Ram 26 decisions in 15 matches, Bomber on a group with no swarm unit 25 in 12, Arrows on a group it kills none of
# (advise.unit_stake below 0.5 for every unit, the advisor's own spell data) 7 in 6.
# D5 swaps such a first card for the best measured alternative in hand that is at least D5_MARGIN_HP better (Arrows that kill nothing: also the
# cheapest troop that can hit every unit when the table has no entry). Only when every unit of the lane group is typed (one untyped unit is allowed
# next to a Mini P.E.K.K.A / Battle Ram for the Cannon case), there is no swarm unit, and no other building-targeter (a Giant with a Mini P.E.K.K.A
# still gets the Cannon). The alternative goes where adv_defense places a D1 answer. Unverified live.
D5_GATE = True
D5_MARGIN_HP = 100.0
D5_TABLE = {   # attacker -> {our card: mean tower damage}; the measured rows above (n >= 5 except where the row has no other entry)
    "Mini P.E.K.K.A": {"Cannon": 714, "Bomber": 365, "Musketeer": 102, "Valkyrie": 226, "Mini P.E.K.K.A": 297, "Knight": 334},
    "Battle Ram": {"Cannon": 727, "Bomber": 685, "Mini P.E.K.K.A": 328, "Knight": 354},
    "Giant": {"Bomber": 470, "Goblin Cage": 39, "Cannon": 240},
    "Musketeer": {"Bomber": 614, "Mini P.E.K.K.A": 46, "Cannon": 257, "Knight": 364},
    "Knight": {"Bomber": 296, "Arrows": 796, "Valkyrie": 30, "Knight": 85, "Mini P.E.K.K.A": 89, "Cannon": 184},
    "Barbarians": {"Arrows": 292, "Cannon": 167, "Bomber": 205, "Valkyrie": 211},
    "Valkyrie": {"Arrows": 441, "Mini P.E.K.K.A": 284},
}
D5_BAD = {"Mini P.E.K.K.A": {"Cannon", "Bomber"}, "Battle Ram": {"Cannon", "Bomber"}, "Giant": {"Bomber"}, "Musketeer": {"Bomber"},
          "Knight": {"Bomber", "Arrows"}, "Barbarians": {"Arrows"}, "Valkyrie": {"Arrows"}}     # the swaps D5 makes; every other entry is a replacement
D5_CARDS = {"Cannon", "Bomber", "Arrows"}
D5_SWARM = {"Skeletons", "Goblins", "Spear Goblins", "Minions", "Minion Horde", "Bats", "Skeleton Army", "Goblin Gang", "Archers", "Barbarians",
            "Skeleton Dragons", "Guards", "Wall Breakers", "Royal Hogs", "Elite Barbarians", "Fire Spirit", "Ice Spirit", "Electro Spirit",
            "Heal Spirit", "Bomber", "Princess", "Dart Goblin", "Firecracker", "Royal Recruits", "Rascals", "Goblins", "Barbarian Barrel"}
D5_BUILDING_TARGETERS = {"Giant", "Golem", "Royal Giant", "Hog Rider", "Balloon", "Goblin Giant", "Electro Giant", "Lava Hound", "Ram Rider",
                         "Elixir Golem", "Goblin Barrel"}
# ---- D6 Arrows on Barbarians with untyped bodies (2026-12-07-f) ----
# D5 leaves Arrows alone as soon as one unit of the group is untyped (an untyped unit counts as a swarm unit the spell kills). Barbarians come five at a
# time and the classifier types only some of them, so the defensive Arrows still went on Barbarian groups: in the 67 'ok' archived matches since
# 2026-12-05, Arrows "heading down" a lane with Barbarians in the group or the reason 43 times in 38 losses (1.13 per match, that lane's tower lost
# 310 hp in the next 15 s per cast) against 21 in 29 wins (0.72, 203 hp); other defensive Arrows 237 / 197 hp. D6 lets D5 treat such a group as
# Barbarians: only Barbarians are named, the group has at most five units (one Barbarians card), and the swap happens only to a card of D5's
# measured Barbarians row (Cannon 167 hp per push against Arrows 292); never D5's unmeasured cheapest-troop fallback. Unverified live; default
# off: in the open-loop replay it changes 2026-12-06 decisions mostly in matches that were won (see the report of 2026-12-07-f).
D6_GATE = False
D6_MAX_UNITS = 5


def _d5_main(group: list[dict], kb: dict) -> str | None:
    ts = {u.get("type") for u in group if u.get("type")}
    return max(ts, key=lambda t: (float(((kb.get("cards") or {}).get(t) or {}).get("cost") or 0.0), t)) if ts else None


def d5_matchup(state: dict, kb: dict, frame_scale: float, memory: dict, out: dict) -> dict:
    if out.get("action") != "play" or not out.get("plan") or out.get("advdef") in ("barrel", "spam", "matchup"):
        return out
    now, el, win = float(state["t"]), float(state["elixir"]), state.get("window")
    p = out["plan"][0]
    card, ln = p.get("card"), p.get("lane")
    if card not in D5_CARDS or ln not in ("left", "right") or _is_fixed(p) or not win:
        return out
    if card == "Arrows" and "heading down" not in str(p.get("why") or ""):
        return out                                                     # only the defensive spell on a group, never a tower finish
    if out.get("advdef") != "fast" and not any(a.get("t") == now and a.get("lane") == ln for a in memory.get("answers") or []):
        return out                                                     # not a defensive plan (cycle, support, counter-push): left alone
    group = [e for e in _units(state, "enemy_units") if A.lane_of(e["x"]) == ln and e["y"] >= D1_MIN_Y and not A.is_building_type(e.get("type"))
             and not A.is_ghost(e)]
    if not group:
        return out
    types = [e.get("type") for e in group]
    named = {t for t in types if t}
    untyped = sum(1 for t in types if not t)
    rows = [t for t in named if card in D5_BAD.get(t, ())]
    main = max(rows, key=lambda t: (D5_TABLE[t][card], t)) if rows else None    # the attacker this card does worst against
    if card == "Cannon":
        main = "Battle Ram" if "Battle Ram" in named else ("Mini P.E.K.K.A" if "Mini P.E.K.K.A" in named else None)
        if main is None or untyped > 1 or named & (D5_BUILDING_TARGETERS | D5_SWARM):
            return out
    elif card == "Bomber":
        if main is None or untyped or named & D5_SWARM:
            return out
    elif untyped or not named:                                         # Arrows: every unit typed (killability is checked below)
        d6 = D6_GATE and untyped and named == {"Barbarians"} and len(group) <= D6_MAX_UNITS
        if not d6:
            return out
    d6 = card == "Arrows" and bool(untyped)                            # only reachable through the D6 test above
    if card == "Arrows" and main is None:
        main = _d5_main(group, kb)
    cards = kb.get("cards") or {}
    if card == "Arrows":
        if any(A.unit_stake(e, cards, "Arrows")[1] >= 0.5 for e in group if not (d6 and not e.get("type"))):
            return out                                                 # the spell kills something there: the chain's own rules decide
    elif named & {"Minions", "Bats", "Minion Horde", "Skeleton Dragons", "Baby Dragon", "Balloon", "Mega Minion", "Inferno Dragon", "Lava Hound"}:
        return out
    row = D5_TABLE.get(main) or {}
    bad = row.get(card)
    if bad is None and card != "Arrows":
        return out
    used = {x.get("slot") for x in out["plan"][1:]}
    hand = [c for c in hand_cards(state, kb, el) if c["slot"] not in used and c["slot"] != p.get("slot")]
    hand += [c for c in _d5_buildings(state, kb, el) if c["slot"] not in used and c["slot"] != p.get("slot") and c["name"] not in {h["name"] for h in hand}]
    opts = [c for c in hand if c["name"] in row and c["name"] not in D5_BAD.get(main, ()) and (bad is None or row[c["name"]] <= bad - D5_MARGIN_HP)
            and all(A.can_hit(c["name"], t) is not False for t in named)]
    note = ""
    if opts:
        c = min(opts, key=lambda k: (row[k["name"]], k["cost"]))
        note = f"measured {main}: {card} {bad if bad is not None else '-'} hp, {c['name']} {row[c['name']]} hp per push"
        if d6:
            note += f" (D6: {untyped} untyped unit(s) next to the Barbarians counted as Barbarians)"
            memory["advdef_d6"] = int(memory.get("advdef_d6") or 0) + 1
    elif card == "Arrows" and not d6:
        fb = [c for c in hand if not c["st"]["building"] and all(A.can_hit(c["name"], t) is not False for t in named)]
        if not fb:
            return out
        c = min(fb, key=lambda k: (k["cost"], k["name"]))
        note = f"Arrows kill none of {', '.join(sorted(named))} (advise.unit_stake): the cheapest troop that hits them"
    else:
        return out
    deep = max(group, key=lambda e: e["y"])
    lead = A.DRAG_LATENCY_S + DEPLOY_S
    tx, ty = placement(c, deep.get("type"), ln, position_at(deep, lead))
    why = f"adv_defense matchup: {c['name']} ({c['cost']:g}) instead of {card} on the {ln} {main}; {note} (was: {str(p.get('why') or '')[:90]})"
    q = A._r8_mkplay(c["slot"], c["name"], c["cost"], ln, tx, ty, why, "advdef_matchup", win, frame_scale)
    q["advdef"] = "matchup"
    keep, left = [], el - c["cost"]
    for x in out["plan"][1:]:
        pc = float(x.get("cost") or 0.0)
        if x.get("slot") != c["slot"] and left - pc >= 0:
            keep.append(x)
            left -= pc
    for a in memory.get("answers") or []:                              # the chain's record of this play now names the card that goes
        if a.get("t") == now and a.get("lane") == ln and card in (a.get("cards") or []):
            a["cards"] = [c["name"] if k == card else k for k in a["cards"]]
            a["cost"] = float(a.get("cost") or 0.0) - float(p.get("cost") or 0.0) + c["cost"]
    d = (_mem(memory, now).get("lane") or {}).get(ln)
    if d and d.get("t") == now and d.get("card") == card:
        d["card"] = c["name"]
    memory["advdef_matchup"] = int(memory.get("advdef_matchup") or 0) + 1
    res = A._finish_r8([q] + keep, el, out.get("opponent_est"))
    res["advdef"] = "matchup"
    return res


def _d5_buildings(state: dict, kb: dict, elixir: float) -> list[dict]:
    """Affordable buildings in hand with stats (hand_cards drops those that deal no damage, such as the Goblin Cage)."""
    cards = kb.get("cards") or {}
    res = []
    for h in state.get("hand") or []:
        if not isinstance(h, dict) or h.get("state") != "card" or not h.get("card"):
            continue
        st = A._r18_stats(h["card"], True)
        cost = (cards.get(h["card"]) or {}).get("cost", h.get("cost"))
        if st is None or not st["building"] or not _num(cost) or cost > elixir + 1e-6:
            continue
        res.append({"slot": h["slot"], "name": h["card"], "cost": float(cost), "st": st})
    return res


def d2_let_it_work(state: dict, kb: dict, memory: dict, out: dict) -> dict:
    """After a D1 answer the lane gets no further defensive card until the charger has had time to arrive, unless more attackers came, the
    tower is being hit or is low, or we are at the cap (round 29's exits; its 10 s sum alone lets a 3 elixir card follow a 4 elixir one)."""
    if out.get("action") != "play" or not out.get("plan") or out.get("advdef"):
        return out
    now, el = float(state["t"]), float(state["elixir"])
    p = out["plan"][0]
    ln = p.get("lane")
    d = (_mem(memory, now).get("lane") or {}).get(ln)
    if not d or not (d["t"] < now < d["until"]) or el >= A.R29_CAP or _is_fixed(p):
        return out
    recs = [a for a in memory.get("answers") or [] if a.get("t") == now and a.get("lane") == ln]
    if not recs:
        return out                                                     # not a defensive plan
    group = [e for e in _units(state, "enemy_units") if A.lane_of(e["x"]) == ln and e["y"] >= D1_MIN_Y and not A.is_building_type(e.get("type"))]
    tw = (state.get("towers") or {}).get("your_" + ln)
    if (len(group) > d["n"] or float((state.get("hp_loss_rate") or {}).get("your_" + ln) or 0.0) > 0.0 or (_num(tw) and tw < A.R29_TOWER)
            or A.group_value(group, kb.get("cards") or {}) >= A.R29_BIG):
        return out
    answers = memory["answers"]
    answers[:] = [a for a in answers if not any(a is r for r in recs)]
    memory["advdef_waits"] = int(memory.get("advdef_waits") or 0) + 1
    return {"action": "hold", "advdef": "wait",
            "why": f"adv_defense: {d['card']} was played {now - d['t']:.1f} s ago against the charger in the {ln} lane and it has not arrived yet; "
                   f"{p.get('card') or 'the next card'} stays in hand"}


def d3_bridge_spam(state: dict, kb: dict, frame_scale: float, memory: dict, out: dict, spam: dict) -> dict:
    if out.get("action") != "play" or not out.get("plan") or out.get("advdef"):
        return out
    now, el, win = float(state["t"]), float(state["elixir"]), state.get("window")
    p = out["plan"][0]
    ln = p.get("lane")
    if ln not in ("left", "right") or spam.get(ln, 0) < SPAM_MIN or el >= A.R29_CAP or _is_fixed(p) or not win:
        return out
    rec = next((a for a in reversed(memory.get("answers") or []) if a.get("t") == now and a.get("lane") == ln), None)
    if rec is None:
        return out                                                     # not a defensive plan
    tw = (state.get("towers") or {}).get("your_" + ln)
    enemies = _units(state, "enemy_units")
    group = [e for e in enemies if A.lane_of(e["x"]) == ln and e["y"] >= A.THREAT_Y and not A.is_building_type(e.get("type"))]
    if not group or (_num(tw) and tw < A.R29_TOWER):
        return out
    value = A.group_value(group, kb.get("cards") or {})
    if value >= A.R29_BIG:
        return out
    plan, note = [p], ""
    extra = [x for x in out["plan"][1:] if x.get("lane") != ln]
    cut = [x for x in out["plan"][1:] if x.get("lane") == ln]
    cap = value + A.R29_MARGIN
    cost = float(p.get("cost") or 0.0)
    if cost > cap and not A.is_spell_card(p.get("card")):
        used = {x.get("slot") for x in out["plan"]}
        types = [e.get("type") for e in group]
        opts = [c for c in hand_cards(state, kb, el) if c["cost"] <= cap and c["slot"] not in used
                and all(A.can_hit(c["name"], t) is not False for t in types)
                and not (any((A._r18_stats(t, False) or {}).get("flying") for t in types if t) and not c["st"]["air"])]
        if opts:
            c = max(opts, key=lambda k: (_dps(k["st"]) * (min(len(group), 3) if k["st"]["splash"] else 1), -k["cost"]))
            deep = max(group, key=lambda e: e["y"])
            tx, ty = placement(c, deep.get("type"), ln, deep["y"])
            q = A._r8_mkplay(c["slot"], c["name"], c["cost"], ln, tx, ty, "", "advdef_spam", win, frame_scale)
            note = f"{c['name']} ({c['cost']:g}) instead of {p.get('card')} ({cost:g}): the group is worth {value:.1f}. "
            plan = [q]
    if plan[0] is p and not cut:
        return out
    if cut:
        note += f"one card per decision ({', '.join(str(x.get('card')) for x in cut)} stay in hand). "
    q = dict(plan[0])
    q["why"] = (f"adv_defense bridge spam: {spam[ln]} deploys at the {ln} bridge in the last {SPAM_WINDOW_S:g} s. " + note + str(p.get("why") or ""))
    q["advdef"] = "spam"
    rec["cards"], rec["cost"] = [q.get("card")], float(q.get("cost") or 0.0)
    memory["advdef_spam"] = int(memory.get("advdef_spam") or 0) + 1
    res = A._finish_r8([q] + extra, el, out.get("opponent_est"))
    res["advdef"] = "spam"
    return res


# ---- D7..D10 (2026-12-08-o) -----------------------------------------------------------------------------------------------------------------------
# Each rule has its own switch; the replay numbers that set the defaults are in the report of task 2026-12-08-o (tests/test_adv_defense_1208.py).
# D7 learned answer: brain_defense (held-out pair accuracy 0.640 vs D5 table 0.611) is good only on ground melee / mini-tank pushes, poor on air and
#    on building-targeters, and biased toward 'no answer'. So: only a defensive first play, only when every typed unit of the lane group is one of
#    D7_ATTACKERS (one untyped unit allowed, nothing flying), only troops as replacements, never a hold, never a building next to a building-
#    targeter, and only when the replacement is predicted >= D7_MARGIN_HP better than the planned card at the same placement type. A card that
#    D5's measured table rates well against that attacker (in the row, not one of D5_BAD) is only replaced by a card the table rates better
#    (first replay: the model swapped the measured-best Cannon on Barbarians, 167 hp per push, for Knight / Valkyrie).
# D8 fast answer: principles P09 (3+ enemy units on our half of a lane, answered in that lane within 4 s: +7.7 pp of a tower per situation, n 1321).
#    When the chain holds although such a push has stood unanswered for D8_MIN_S, the cheapest splash troop / building that can hit every unit goes.
# D9 king-front: tactics king_activation (opponents placing the answer in front of their king when an attacker reaches the princess tower: +22 hp
#    net, +1.4 elixir edge, n 58; ours n 3). Moves a defensive troop's drop to the centre column 2.5 tiles above the king when a ground attacker has
#    reached the tower and both princess towers stand.
# D10 spend cap: notes/stuck_1600_report.md (11 of 13 recent losses: 2-3 cards on a small group, empty bar for the next big push). A further
#    defensive card in a lane is held when the lane's cards in R29_WINDOW_S would cost more than the group's value + D10_MARGIN, and before
#    D10_RESERVE_T s a further card must leave D10_RESERVE elixir. The first card a lane gets is never touched. Exits: a tower losing
#    >= D10_FAST_HP_S hp/s or under R29_TOWER, R29_CAP elixir, a group worth R29_BIG.
# Open-loop replay, 98 bot matches 2026-12-05 .. 12-06, 64082 ticks (all four off: byte-identical to the backup in state/backups/20261208-o):
#   D7 20 decisions changed (10 in wins, 7 losses); the 6 with both cards in D5_TABLE: 214 -> 91 hp per push; brain 373 -> 179 hp. Promising, but
#      left OFF: on, it swaps a deliberate kite decoy (test_advise_rules kite test) and breaks two D5 isolation tests; kite plans are now
#      skipped; turn on after a live check.
#   D8 0 changed: the chain already answers every 3+ unit push inside 4 s. OFF (no effect).
#   D9 77 changed; D5 table 252 -> 252, brain 238 -> 205 (the model never saw king-front drops); it also moves bridge answers to a Battle Ram
#      to the king. Evidence (+22 hp, n 58) too thin. OFF.
#   D10 715 changed (707 plays -> holds, 2308 elixir kept, about 7 per match, in wins as often as losses); open-loop cannot show what the held
#      cards would have saved or cost. Too broad to ship unmeasured. OFF.
# interactions.json vetoes (D7, D8): a card that cannot hit a unit of the group (air), or that a named attacker one-shots.
D7_GATE = False
D7_MARGIN_HP = 150.0
D7_ATTACKERS = {"Mini P.E.K.K.A", "Knight", "Valkyrie", "Barbarians", "P.E.K.K.A", "Battle Ram"}
D8_GATE = False
D8_MIN_UNITS = 3
D8_MIN_S = 1.5            # the chain gets this long to answer by itself
D8_MAX_S = 4.0            # P09's window
D8_MIN_T = 3.0            # P19: never before 3 s (advise's own rule; D8 simply does not act before it)
D9_GATE = False
D9_REACH_Y = 467.5        # tactics.json king_threat_y
D9_DX = 30.0
D9_Y = 575.0              # 2.5 tiles above the king (king centre y 620.65)
D10_GATE = False
D10_MARGIN = 1.0
D10_RESERVE = 3.0
D10_RESERVE_T = 120.0
D10_FAST_HP_S = 200.0
_FLYING = {"Minions", "Bats", "Minion Horde", "Skeleton Dragons", "Baby Dragon", "Balloon", "Mega Minion", "Inferno Dragon", "Lava Hound",
           "Electro Dragon", "Phoenix", "Flying Machine"}
_IX: dict | None = None


def _interactions() -> dict:
    global _IX
    if _IX is None:
        try:
            import json
            from pathlib import Path
            _IX = json.loads((Path(__file__).resolve().parent / "data" / "cards_knowledge" / "interactions.json").read_text(encoding="utf-8")).get("cards") or {}
        except Exception:           # noqa: BLE001
            _IX = {}
    return _IX


def _is_air(u: dict) -> bool:
    t = u.get("type")
    if t:
        return t in _FLYING or bool((A._r18_stats(t, False) or {}).get("flying"))
    return bool(u.get("air")) or (u.get("coarse") or {}).get("air_ground") == "air"


def veto(card: str, group: list[dict]) -> str | None:
    """Why this card is no answer to the group (interactions.json / stats), or None."""
    st = A._r18_stats(card, True) or {}
    named = {u.get("type") for u in group if u.get("type")}
    if any(A.can_hit(card, t) is False for t in named):
        return "cannot hit"
    if any(_is_air(u) for u in group) and not st.get("air"):
        return "cannot hit air"
    ix = _interactions()
    if named & {x.get("card") for x in (ix.get(card) or {}).get("one_shot_by") or []}:
        return "one-shot"
    if any(card in {x.get("card") for x in (ix.get(t) or {}).get("one_shots") or []} for t in named):
        return "one-shot"
    return None


def _lane_group(state: dict, ln: str) -> list[dict]:
    return [e for e in _units(state, "enemy_units") if A.lane_of(e["x"]) == ln and e["y"] >= D1_MIN_Y and not A.is_building_type(e.get("type"))
            and not A.is_ghost(e)]


def _defensive(out: dict, memory: dict, now: float, ln) -> bool:
    return out.get("advdef") in ("fast", "matchup") or any(a.get("t") == now and a.get("lane") == ln for a in memory.get("answers") or [])


def _swap_first(state, kb, frame_scale, memory, out, c, tx, ty, why, tag) -> dict:
    """Replace plan[0] by card c at (tx, ty); the rest of the plan stays as far as the elixir goes; round 29's record follows."""
    now, el, win = float(state["t"]), float(state["elixir"]), state.get("window")
    p = out["plan"][0]
    card, ln = p.get("card"), p.get("lane")
    q = A._r8_mkplay(c["slot"], c["name"], c["cost"], ln, tx, ty, why, "advdef_" + tag, win, frame_scale)
    q["advdef"] = tag
    keep, left = [], el - c["cost"]
    for x in out["plan"][1:]:
        pc = float(x.get("cost") or 0.0)
        if x.get("slot") != c["slot"] and left - pc >= 0:
            keep.append(x)
            left -= pc
    for a in memory.get("answers") or []:
        if a.get("t") == now and a.get("lane") == ln and card in (a.get("cards") or []):
            a["cards"] = [c["name"] if k == card else k for k in a["cards"]]
            a["cost"] = float(a.get("cost") or 0.0) - float(p.get("cost") or 0.0) + c["cost"]
    d = (_mem(memory, now).get("lane") or {}).get(ln)
    if d and d.get("t") == now and d.get("card") == card:
        d["card"] = c["name"]
    res = A._finish_r8([q] + keep, el, out.get("opponent_est"))
    res["advdef"] = tag
    return res


def d7_learned(state: dict, kb: dict, frame_scale: float, memory: dict, out: dict) -> dict:
    if out.get("action") != "play" or not out.get("plan") or out.get("advdef") in ("barrel", "spam", "wait"):
        return out
    now, el = float(state["t"]), float(state["elixir"])
    p = out["plan"][0]
    card, ln, ref = p.get("card"), p.get("lane"), p.get("to_ref")
    if (not card or ln not in ("left", "right") or _is_fixed(p) or not state.get("window") or A.is_spell_card(card) or not ref
            or not _defensive(out, memory, now, ln) or "kite" in str(p.get("why") or "").lower() or "kite" in str(p.get("rule") or "")):
        return out
    group = _lane_group(state, ln)
    named = {u.get("type") for u in group if u.get("type")}
    if not named or not named <= D7_ATTACKERS or sum(1 for u in group if not u.get("type")) > 1 or any(_is_air(u) for u in group):
        return out
    try:
        import brain_defense as B
    except Exception:               # noqa: BLE001
        return out
    s0 = B.score(state, kb, {"card": card, "x": float(ref[0]), "y": float(ref[1])}, ln)
    if not s0:
        return out
    used = {x.get("slot") for x in out["plan"][1:]} | {p.get("slot")}
    pool = {c["name"]: c for c in hand_cards(state, kb, el) if c["slot"] not in used and not c["st"]["building"] and veto(c["name"], group) is None}
    if not pool:
        return out
    hand = [{"slot": c["slot"], "card": c["name"], "state": "card"} for c in pool.values()]
    ranked = [r for r in B.rank_answers(state, kb, hand=hand, lane=ln) if r.get("card") in pool and r.get("placement") == s0["placement"]]
    if not ranked:
        return out
    rows = [D5_TABLE[t] for t in named if t in D5_TABLE and card in D5_TABLE[t] and card not in D5_BAD.get(t, ())]
    ranked = [r for r in ranked if all(r["card"] in row and row[r["card"]] < row[card] for row in rows)]   # never against the measured table
    if not ranked:
        return out
    best = min(ranked, key=lambda r: (r["dmg"], pool[r["card"]]["cost"]))
    if s0["dmg"] - best["dmg"] < D7_MARGIN_HP:
        return out
    c = pool[best["card"]]
    why = (f"adv_defense learned answer: {c['name']} ({c['cost']:g}) instead of {card} on the {ln} {', '.join(sorted(named))}; brain_defense "
           f"predicts {best['dmg']:.0f} hp against {s0['dmg']:.0f} at the {s0['placement']} spot (was: {str(p.get('why') or '')[:90]})")
    memory["advdef_learned"] = int(memory.get("advdef_learned") or 0) + 1
    return _swap_first(state, kb, frame_scale, memory, out, c, float(best["x"]), float(best["y"]), why, "learned")


def d8_fast_answer(state: dict, kb: dict, frame_scale: float, memory: dict, out: dict) -> dict:
    now, el, win = float(state["t"]), float(state["elixir"]), state.get("window")
    md = _mem(memory, now)
    pushes = md.setdefault("d8", {})
    friendly = _units(state, "friendly_units")
    best = None
    for ln in ("left", "right"):
        group = [e for e in _lane_group(state, ln) if e["y"] >= A.RIVER_Y]
        if len(group) < D8_MIN_UNITS:
            pushes.pop(ln, None)
            continue
        start = pushes.setdefault(ln, now)
        if not (D8_MIN_S <= now - start <= D8_MAX_S):
            continue
        if any(a.get("lane") == ln and float(a.get("t") or -1e9) >= start - DEPLOY_S for a in memory.get("answers") or []):
            continue
        if any(A.lane_of(f["x"]) == ln and A.RIVER_Y - 10 <= f["y"] <= A.MY_TOWER_Y and not (A._r18_stats(f.get("type"), True) or {}).get("building")
               and _dps(A._r18_stats(f.get("type"), True) or {"n": 0, "dmg": 0, "hit_s": 1}) >= DEFENDER_DPS for f in friendly if f.get("type")):
            continue                                                   # a defender of ours is already in the lane
        if best is None or len(group) > len(best[1]):
            best = (ln, group)
    if best is None or out.get("action") != "hold" or out.get("advdef") or now < D8_MIN_T or not win:
        return out
    ln, group = best
    opts = [c for c in hand_cards(state, kb, el) if veto(c["name"], group) is None]
    if not opts:
        return out
    c = min(opts, key=lambda k: (not k["st"]["splash"], k["cost"], k["name"]))
    deep = max(group, key=lambda e: e["y"])
    lead = A.DRAG_LATENCY_S + DEPLOY_S
    tx, ty = placement(c, deep.get("type"), ln, position_at(deep, lead))
    why = (f"adv_defense fast answer: {len(group)} enemy units on our half of the {ln} lane for {now - pushes[ln]:.1f} s with no answer; "
           f"{c['name']} ({c['cost']:g}) (was: {str(out.get('why') or '')[:90]})")
    q = A._r8_mkplay(c["slot"], c["name"], c["cost"], ln, tx, ty, why, "advdef_d8", win, frame_scale)
    q["advdef"] = "d8"
    memory.setdefault("answers", []).append({"t": now, "lane": ln, "x": deep["x"], "y": deep["y"], "n": len(group),
                                             "types": sorted({e["type"] for e in group if e.get("type")}), "cards": [c["name"]], "cost": c["cost"]})
    memory["advdef_d8"] = int(memory.get("advdef_d8") or 0) + 1
    res = A._finish_r8([q], el, out.get("opponent_est"))
    res["advdef"] = "d8"
    return res


def d9_king_front(state: dict, kb: dict, frame_scale: float, memory: dict, out: dict) -> dict:
    if out.get("action") != "play" or not out.get("plan"):
        return out
    now, win = float(state["t"]), state.get("window")
    p = out["plan"][0]
    card, ln = p.get("card"), p.get("lane")
    if not card or ln not in ("left", "right") or _is_fixed(p) or not win or A.is_spell_card(card) or not _defensive(out, memory, now, ln):
        return out
    st = A._r18_stats(card, True)
    tw = state.get("towers") or {}
    if st is None or st["building"] or not all(_num(tw.get("your_" + k)) and tw["your_" + k] > 0 for k in ("left", "right")):
        return out
    group = _lane_group(state, ln)
    if not any(e["y"] >= D9_REACH_Y and not _is_air(e) for e in group):
        return out
    sign = -1.0 if ln == "left" else 1.0
    tx, ty = A.CENTER_X + sign * D9_DX, D9_Y
    q = A._r8_mkplay(p["slot"], card, float(p.get("cost") or 0.0), ln, tx, ty,
                     f"adv_defense king-front: {card} in front of the king to pull the {ln} attackers into its range. " + str(p.get("why") or ""),
                     str(p.get("rule") or "advdef_king"), win, frame_scale)
    q["advdef"] = "king"
    memory["advdef_king"] = int(memory.get("advdef_king") or 0) + 1
    res = A._finish_r8([q] + out["plan"][1:], float(state["elixir"]), out.get("opponent_est"))
    res["advdef"] = out.get("advdef") or "king"
    return res


def d10_spend_cap(state: dict, kb: dict, memory: dict, out: dict) -> dict:
    if out.get("action") != "play" or not out.get("plan") or out.get("advdef") in ("fast", "barrel", "wait"):
        return out
    now, el = float(state["t"]), float(state["elixir"])
    p = out["plan"][0]
    ln = p.get("lane")
    if ln not in ("left", "right") or _is_fixed(p) or el >= A.R29_CAP:
        return out
    recs = [a for a in memory.get("answers") or [] if a.get("t") == now and a.get("lane") == ln]
    if not recs:
        return out                                                     # not a defensive plan
    group = _lane_group(state, ln)
    value = A.group_value(group, kb.get("cards") or {})
    tw = (state.get("towers") or {}).get("your_" + ln)
    if (value >= A.R29_BIG or float((state.get("hp_loss_rate") or {}).get("your_" + ln) or 0.0) >= D10_FAST_HP_S
            or (_num(tw) and tw < A.R29_TOWER)):
        return out
    spent, _last = lane_spent(memory, ln, now, skip={id(a) for a in recs})
    cap, reserve = value + D10_MARGIN, (D10_RESERVE if now < D10_RESERVE_T else 0.0)
    keep, cut, left, lane_sum, first = [], [], el, spent, spent <= 0.0
    for x in out["plan"]:
        pc = float(x.get("cost") or 0.0)
        if x.get("lane") != ln:
            keep.append(x)
            left -= pc
            continue
        if first:                                                      # the first card the lane gets is never touched
            first = False
        elif lane_sum + pc > cap or left - pc < reserve:
            cut.append(x)
            continue
        keep.append(x)
        left -= pc
        lane_sum += pc
    if not cut:
        return out
    names = [str(x.get("card")) for x in cut]
    memory["advdef_cap"] = int(memory.get("advdef_cap") or 0) + 1
    note = (f"adv_defense spend cap: the {ln} group is worth {value:.1f}, the lane already got {spent:.1f} in {A.R29_WINDOW_S:g} s"
            + (f", {reserve:g} elixir stay in reserve before {D10_RESERVE_T:g} s" if reserve else "") + f"; {', '.join(names)} stay in hand")
    for a in recs:
        a["cards"] = [k for k in a.get("cards") or [] if k not in names]
        a["cost"] = sum(float(x.get("cost") or 0.0) for x in keep if x.get("lane") == ln and x.get("card") in a["cards"])
    if not keep or keep[0] is not p:
        answers = memory["answers"]
        answers[:] = [a for a in answers if not any(a is r for r in recs) or a.get("cards")]
        if not keep:
            return {"action": "hold", "advdef": "cap", "why": note}
    q = dict(keep[0])
    q["why"] = note + ". " + str(q.get("why") or "")
    res = A._finish_r8([q] + keep[1:], el, out.get("opponent_est"))
    res["advdef"] = out.get("advdef") or "cap"
    return res


def apply(state: dict, kb: dict, frame_scale: float, memory: dict | None, out: dict) -> dict:
    """Last step of advise.advise(). Never raises: on any error the plan it was given is returned unchanged."""
    if memory is None or not isinstance(out, dict) or not isinstance(state, dict):
        return out
    try:
        if state.get("status") != "ok" or not state.get("in_match") or not _num(state.get("t")) or not _num(state.get("elixir")):
            return out
        spam = note_tracks(state, memory)
        if D1_GATE:
            out = d1_fast_charger(state, kb, frame_scale, memory, out)
        if D4_GATE:
            out = d4_barrel(state, kb, frame_scale, memory, out)
        if D2_GATE:
            out = d2_let_it_work(state, kb, memory, out)
        if D5_GATE:                                                    # after D2: a swapped card never skips D2's wait
            out = d5_matchup(state, kb, frame_scale, memory, out)
        if D7_GATE:                                                    # after D5 / D6
            out = d7_learned(state, kb, frame_scale, memory, out)
        if D8_GATE:
            out = d8_fast_answer(state, kb, frame_scale, memory, out)
        if D10_GATE:
            out = d10_spend_cap(state, kb, memory, out)
        if D9_GATE:
            out = d9_king_front(state, kb, frame_scale, memory, out)
        if D3_GATE:
            out = d3_bridge_spam(state, kb, frame_scale, memory, out, spam)
        return out
    except Exception as exc:        # noqa: BLE001
        memory["advdef_error"] = repr(exc)
        return out
