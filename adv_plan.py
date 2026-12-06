"""Match-phase game plan (2026-12-05): a last overlay for `advise.advise()`.

`apply(state, kb, frame_scale, memory, out)` classifies the match phase (opening / single / double / overtime) and the situation
(ahead / level / behind, on crowns first and princess-tower health second) and adjusts the action the rule chain already chose.
It returns `out` itself (the same object) whenever no rule fires.  See notes/game_plan_20261205.md for the plan and the measurements.

Rules, in the order they run (each has its own switch):
  P1 lead guard    ahead on crowns in the last LEAD_S of regulation, or ahead on the tiebreak in the last TIE_LEAD_S of overtime:
                   no new push.  Finishers and answers to enemy troops on the way are kept.
  P2 tiny threat   every enemy troop on the way is a named, tiny unit worth TINY_VALUE elixir or less in all, the lane tower is at
                   TINY_TOWER or more: a defender that costs more than the units + TINY_MARGIN stays in hand, the tower answers.
  P3 last stand    behind on crowns in the last ALLIN_S of regulation (or losing the tiebreak in the last TIE_ALLIN_S of overtime) and
                   the chain holds with nothing across the bridge: the win condition (else the biggest troop) goes at the weaker tower.
  P4 pressure      behind in double elixir / overtime, the chain holds, no enemy troop on the way, PRESS_ELIXIR or more: the win
                   condition goes at the weaker enemy tower (at most one every PRESS_GAP_S).
  P5 no leak       the chain holds at the cap: the cheapest troop goes behind our weaker princess tower (never a spell, a building
                   or the win condition).
No rule removes an answer while a non-tiny or unnamed enemy troop is on the way, while a tower of ours is under TINY_TOWER, or a finisher.
"""
from __future__ import annotations

PLAN_GATE = True
P1_LEAD = True
P2_TINY = False     # off 2026-12-06: round 17 already leaves tiny units to the tower and knows when the tower is losing hp
P3_ALLIN = True
P4_PRESS = True
P6_DEFEND_FIRST = True   # 2026-12-06 (110059_m1 47.7 s: Wall Breakers at the bridge while our tower in that lane lost 875 hp in 7 s)
P5_LEAK = False     # off 2026-12-06: leak measured at ~1 elixir a match, and it overrode deliberate holds (rounds 16, 17)

# ---- clock (seconds of game time; state["game_t"] when the recorder has read the clock, else state["t"]) -----------------------------
OPENING_S = 20.0            # advise.OPENING_HOLD_S
DOUBLE_S = 120.0            # x2 elixir from 2:00 (Supercell support article "Elixir": minute 3 is x2)
REGULATION_S = 180.0        # overtime starts here
TRIPLE_S = 240.0            # x3 elixir in the last minute of overtime (same article)
MATCH_END_S = 300.0         # longest matches in state/exec_log.jsonl: 304.6 - 304.9 s

# ---- situation -------------------------------------------------------------------------------------------------------------------------
SIT_HP = 0.25               # same crowns: ahead / behind when the sums of the two princess-tower bars differ by this much
DOWN_SEEN = 0.35            # an unread tower last seen under this bar ...
DOWN_AFTER_S = 3.0          # ... and unread for this long is counted as destroyed

# ---- rules -----------------------------------------------------------------------------------------------------------------------------
FAR_Y = 250.0               # an enemy troop below this row has left its towers (advise.R20_INCOMING_Y is 240, their tower row 215)
CAP = 9.5                   # at the cap anything beats leaking (advise.R20_CAP)
LEAD_S = 30.0               # P1: the last 30 s of regulation
TIE_LEAD_S = 30.0           # P1: the last 30 s of overtime (advise.TIE_CHIP_FROM_S is 270)
TIE_HP = 150.0              # P1 / P3: lowest princess tower, printed hit points: ours minus theirs must differ by this much
ALLIN_S = 30.0              # P3: the last 30 s of regulation
TIE_ALLIN_S = 45.0          # P3: the last 45 s of overtime
ALLIN_GAP_S = 2.0           # P3: one card per this many seconds (the executor needs about 1 s per play)
PRESS_ELIXIR = 7.0          # P4: leaves 3 after a 4-elixir win condition, refilled in 4.2 s at x2
PRESS_HP = 0.5              # P4: behind on health alone counts from this difference (half a tower)
PRESS_GAP_S = 12.0          # P4: at most one plan push per this many seconds
TINY_VALUE = 1.0            # P2: all enemy troops on the way are worth at most this
TINY_MARGIN = 1.0           # P2: a defender costing more than value + margin is held
TINY_TOWER = 0.5            # P2: only while the lane's princess tower has at least this bar
LEAK_CAP = 9.7              # P5: single elixir (the chain's own cap plays fire from 9.4 - 9.5)
LEAK_CAP_DOUBLE = 9.5       # P5: from DOUBLE_S

# per-unit worth of the units a full princess tower kills alone (card cost / units; Goblins priced up on purpose: melee damage adds up)
TINY_UNIT = {"Skeletons": 0.34, "Bats": 0.4, "Spear Goblins": 0.67, "Goblins": 0.67,
             "Fire Spirit": 1.0, "Ice Spirit": 1.0, "Electro Spirit": 1.0, "Heal Spirit": 1.0}
WC_FALLBACK = {"Battle Ram", "Giant", "Hog Rider", "Royal Giant", "Balloon", "Golem", "Ram Rider", "Wall Breakers", "Royal Hogs", "Goblin Barrel", "Miner"}
KEEP_WORDS = ("support", "counter-push", "behind our", "behind it")      # P2 never drops a card that follows our own push


def _num(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _adv():
    try:
        import advise           # lazy: advise imports this module at the end of its chain
        return advise
    except Exception:           # noqa: BLE001
        return None


def clock(state: dict) -> float:
    g = state.get("game_t")
    if _num(g) and g >= 0:
        return float(g)
    t = state.get("t")
    return float(t) if _num(t) else 0.0


def phase_of(c: float) -> str:
    if c < OPENING_S:
        return "opening"
    if c < DOUBLE_S:
        return "single"
    if c < REGULATION_S:
        return "double"
    return "overtime"


def _mem(state: dict, memory: dict, c: float) -> dict:
    m = memory.get("plan")
    if not isinstance(m, dict) or m.get("match") != state.get("match") or c < float(m.get("clock") or 0.0) - 5.0:
        m = {"match": state.get("match"), "seen": {}, "none_since": {}, "fired": {}}
        memory["plan"] = m
    m["clock"] = c
    return m


def towers_read(state: dict, m: dict, c: float) -> dict:
    """Per princess tower: {'frac': bar or None, 'down': bool}. A tower is down at bar 0, or unread for DOWN_AFTER_S after a bar under DOWN_SEEN."""
    tw = state.get("towers") or {}
    res = {}
    for k in ("your_left", "your_right", "enemy_left", "enemy_right"):
        v = tw.get(k)
        if _num(v):
            m["seen"][k] = float(v)
            m["none_since"].pop(k, None)
            res[k] = {"frac": float(v), "down": v <= 0.0}
            continue
        since = m["none_since"].setdefault(k, c)
        last = m["seen"].get(k)
        down = last is not None and (last <= 0.0 or (last < DOWN_SEEN and c - since >= DOWN_AFTER_S))
        res[k] = {"frac": 0.0 if down else last, "down": down}
    return res


def classify(state: dict, memory: dict) -> dict:
    """Phase and situation for this state; also kept in memory['plan']['last']."""
    c = clock(state)
    m = _mem(state, memory, c)
    tr = towers_read(state, m, c)
    us = sum(1 for k in ("enemy_left", "enemy_right") if tr[k]["down"])
    them = sum(1 for k in ("your_left", "your_right") if tr[k]["down"])
    fr = [tr[k]["frac"] for k in ("your_left", "your_right", "enemy_left", "enemy_right")]
    diff = (fr[0] + fr[1]) - (fr[2] + fr[3]) if all(f is not None for f in fr) else None
    if us != them:
        sit, basis = ("ahead" if us > them else "behind"), "crowns"
    elif diff is not None and abs(diff) >= SIT_HP:
        sit, basis = ("ahead" if diff > 0 else "behind"), "hp"
    else:
        sit, basis = "level", "hp"
    ab = state.get("towers_abs") or {}
    mine = [ab.get(k) for k in ("your_left", "your_right") if not tr[k]["down"]]
    theirs = [ab.get(k) for k in ("enemy_left", "enemy_right") if not tr[k]["down"]]
    tie = None                                   # lowest princess tower, ours minus theirs (printed hit points); None when any is unread
    if us == them and mine and theirs and all(_num(v) and v > 0 for v in mine + theirs):
        tie = float(min(mine) - min(theirs))
    info = {"clock": round(c, 1), "phase": phase_of(c), "situation": sit, "basis": basis, "crowns": (us, them),
            "hp_diff": None if diff is None else round(diff, 3), "tie_hp": tie, "towers": tr}
    m["last"] = {k: v for k, v in info.items() if k != "towers"}
    return info


def _enemy_troops(state: dict, adv) -> list[dict]:
    res = []
    for u in state.get("enemy_units") or []:
        if not isinstance(u, dict) or u.get("stale") or not _num(u.get("x")) or not _num(u.get("y")) or u["y"] < FAR_Y:
            continue
        try:
            if adv.is_ghost(u) or adv.is_building_type(u.get("type")):
                continue
        except Exception:       # noqa: BLE001
            pass
        res.append(u)
    return res


def _under_fire(state: dict) -> bool:
    r = state.get("hp_loss_rate") or {}
    return any(_num(r.get(k)) and r[k] > 0 for k in ("your_left", "your_right", "your_king"))


def _is_wc(name, kb, adv) -> bool:
    if not name:
        return False
    try:
        if adv._r8_is_wc(name, kb):
            return True
    except Exception:           # noqa: BLE001
        pass
    return name in WC_FALLBACK


def _finisher(p: dict) -> bool:
    why, rule = str(p.get("why") or ""), str(p.get("rule") or "")
    return why.startswith("OVERRIDE") or "crown tower" in why or "tiebreak" in why or "finish" in rule


def _hand(state: dict, kb: dict, adv) -> list[dict]:
    res = []
    cards = (kb or {}).get("cards") or {}
    for h in state.get("hand") or []:
        if not isinstance(h, dict) or h.get("state") != "card" or not h.get("card") or not _num(h.get("slot")):
            continue
        name = h["card"]
        cost = (cards.get(name) or {}).get("cost")
        if not _num(cost):
            cost = h.get("cost")
        if not _num(cost):
            try:
                cost = adv.cl.cost_of(name, kb)
            except Exception:   # noqa: BLE001
                cost = None
        if _num(cost):
            res.append({"slot": int(h["slot"]), "name": name, "cost": float(cost)})
    return res


def _troop(c: dict, kb: dict, adv) -> bool:
    try:
        return not adv.is_spell_card(c["name"]) and not adv.is_building_type(c["name"])
    except Exception:           # noqa: BLE001
        return False


def weak_enemy_lane(info: dict, state: dict, adv) -> str:
    """The lane of the standing enemy princess tower with the lower bar; equal bars: the lane with fewer enemy units, then left."""
    tr = info["towers"]
    alive = [ln for ln in ("left", "right") if not tr["enemy_" + ln]["down"]]
    if len(alive) == 1:
        return alive[0]
    if not alive:
        alive = ["left", "right"]
    n = {"left": 0, "right": 0}
    for u in state.get("enemy_units") or []:
        if isinstance(u, dict) and _num(u.get("x")) and not u.get("stale"):
            n[adv.lane_of(u["x"])] += 1
    fr = {ln: tr["enemy_" + ln]["frac"] if tr["enemy_" + ln]["frac"] is not None else 1.0 for ln in alive}
    return min(alive, key=lambda ln: (round(fr[ln], 2), n[ln], ln))


def _play(state, kb, frame_scale, adv, c: dict, lane: str, tx: float, ty: float, why: str, rule: str) -> dict:
    try:
        tx, ty = adv.cl.safe_target(c["name"], tx, ty, kb)
    except Exception:           # noqa: BLE001
        pass
    q = adv._r8_mkplay(c["slot"], c["name"], c["cost"], lane, tx, ty, why, rule, state["window"], frame_scale)
    return adv._finish_r8([q], float(state["elixir"]), (state.get("opponent") or {}).get("elixir_est") if isinstance(state.get("opponent"), dict) else None)


def _forget_answers(memory: dict, state: dict, names: set) -> None:
    """A play that was never made answered nothing (same bookkeeping as advise.r21_reserve_gate)."""
    ans, now = memory.get("answers"), state.get("t")
    if not ans or not _num(now):
        return
    ans[:] = [a for a in ans if not (isinstance(a, dict) and _num(a.get("t")) and abs(a["t"] - now) < 1e-6 and names & set(a.get("cards") or []))]


def _fired(m: dict, rule: str) -> None:
    m["fired"][rule] = int(m["fired"].get(rule) or 0) + 1


def apply(state: dict, kb: dict, frame_scale: float, memory: dict, out: dict) -> dict:
    if not PLAN_GATE or not isinstance(out, dict) or not isinstance(state, dict) or out.get("action") not in ("play", "hold"):
        return out
    if state.get("status") != "ok" or not state.get("in_match") or not _num(state.get("elixir")):
        return out
    adv = _adv()
    if adv is None:
        return out
    memory = memory if memory is not None else {}
    info = classify(state, memory)
    m = memory["plan"]
    c, ph, sit, basis = info["clock"], info["phase"], info["situation"], info["basis"]
    el = float(state["elixir"])
    troops = _enemy_troops(state, adv)
    crossed = [u for u in troops if u["y"] >= adv.THREAT_Y]
    fire = _under_fire(state)
    tie = info["tie_hp"]
    lead_reg = sit == "ahead" and basis == "crowns" and REGULATION_S - LEAD_S <= c < REGULATION_S
    lead_tie = ph == "overtime" and c >= MATCH_END_S - TIE_LEAD_S and tie is not None and tie >= TIE_HP
    lose_reg = sit == "behind" and basis == "crowns" and REGULATION_S - ALLIN_S <= c < REGULATION_S
    lose_tie = ph == "overtime" and c >= MATCH_END_S - TIE_ALLIN_S and tie is not None and tie <= -TIE_HP

    # ---- P1 lead guard: no new push while a lead only has to be held --------------------------------------------------------------------
    if P1_LEAD and out.get("action") == "play" and out.get("plan") and (lead_reg or lead_tie):
        keep, drop = [], []
        for p in out["plan"]:
            wc = _is_wc(p.get("card"), kb, adv) or bool(p.get("pressure"))     # a lone bridge-pressure card (cardlogic) is a push too
            if _finisher(p) or (not wc and (troops or fire)) or (not wc and el >= CAP):
                keep.append(p)                      # a finisher, an answer, or a troop at the cap
            else:
                drop.append(p)
        if drop:
            _fired(m, "p1_lead")
            _forget_answers(memory, state, {p.get("card") for p in drop})
            left_s = (REGULATION_S if lead_reg else MATCH_END_S) - c
            note = (f"plan P1 lead guard: {'ahead on crowns' if lead_reg else f'ahead on the tiebreak by {tie:.0f} hp'} with {left_s:.0f} s left: "
                    f"no new push ({', '.join(str(p.get('card') or 'unnamed card') for p in drop)} stays in hand), defend only")
            if keep:
                out = {**out, **{k: v for k, v in keep[0].items()}, "plan": keep, "plan_dropped": [p.get("card") for p in drop], "plan_note": note}
            else:
                out = {"action": "hold", "rule": "plan_lead", "why": note}

    # ---- P6 defend first: no win condition at the bridge while a tower of ours is losing hp or attackers are across the river ---------------
    if (P6_DEFEND_FIRST and out.get("action") == "play" and out.get("plan") and (fire or len(crossed) >= 2) and el < CAP and not (lose_reg or lose_tie)):
        p0 = out["plan"][0]
        ref = p0.get("to_ref") or [0, 1e9]
        if (len(out["plan"]) == 1 and (_is_wc(p0.get("card"), kb, adv) or p0.get("pressure")) and not _finisher(p0) and _num(ref[1]) and ref[1] <= adv.RIVER_Y + 60
                and "counter-push" not in str(p0.get("why") or "") and "behind our surviving" not in str(p0.get("why") or "")):
            _fired(m, "p6_defend_first")
            _forget_answers(memory, state, {p0.get("card")})
            what = "a tower of ours is losing hp" if fire else f"{len(crossed)} attacker(s) are across the river"
            out = {"action": "hold", "rule": "plan_defend_first",
                   "why": f"plan P6 defend first: {what}: {p0.get('card')} is not sent to the bridge alone now, the elixir stays for the defence"}

    # ---- P2 tiny threat: the tower answers a skeleton or a spirit ------------------------------------------------------------------------
    if (P2_TINY and out.get("action") == "play" and out.get("plan") and troops and ph != "overtime" and el < CAP and not (lose_reg or lose_tie)
            and all(u.get("type") in TINY_UNIT for u in troops)):
        value = sum(TINY_UNIT[u["type"]] for u in troops)
        tr = info["towers"]
        lanes = {adv.lane_of(u["x"]) for u in troops}
        healthy = all(not tr["your_" + ln]["down"] and _num(tr["your_" + ln]["frac"]) and tr["your_" + ln]["frac"] >= TINY_TOWER for ln in lanes)
        if value <= TINY_VALUE and healthy:
            keep, drop = [], []
            for p in out["plan"]:
                ref = p.get("to_ref") or [None, None]
                why = str(p.get("why") or "")
                ours = len(ref) > 1 and _num(ref[1]) and ref[1] >= adv.RIVER_Y
                if (_finisher(p) or _is_wc(p.get("card"), kb, adv) or not ours or any(w in why for w in KEEP_WORDS)
                        or float(p.get("cost") or 0.0) <= value + TINY_MARGIN):
                    keep.append(p)
                else:
                    drop.append(p)
            if drop:
                _fired(m, "p2_tiny")
                _forget_answers(memory, state, {p.get("card") for p in drop})
                names = ", ".join(sorted({u["type"] for u in troops}))
                note = (f"plan P2 tiny threat: only {len(troops)} small unit(s) ({names}, about {value:.1f} elixir) on the way and the tower is at "
                        f"{min(tr['your_' + ln]['frac'] for ln in lanes) * 100:.0f} %: {', '.join(str(p.get('card')) for p in drop)} stays in hand, the tower answers")
                if keep:
                    out = {**out, **{k: v for k, v in keep[0].items()}, "plan": keep, "plan_dropped": [p.get("card") for p in drop], "plan_note": note}
                else:
                    out = {"action": "hold", "rule": "plan_tiny", "why": note}

    if out.get("action") != "hold" or not state.get("window") or len(state.get("hand") or []) < 4 or out.get("rule") in ("plan_lead", "plan_tiny"):
        return out
    hand = [h for h in _hand(state, kb, adv) if h["cost"] <= el]
    wcs = [h for h in hand if _is_wc(h["name"], kb, adv)]
    weak = weak_enemy_lane(info, state, adv)
    bridge = (float(adv.LANE_X[weak]), float(adv.BRIDGE_ROW_Y))

    # ---- P3 last stand: nothing to protect any more --------------------------------------------------------------------------------------
    if P3_ALLIN and (lose_reg or lose_tie) and not crossed and not fire and c - float(m.get("allin_t") or -1e9) >= ALLIN_GAP_S:
        pool = wcs or [h for h in hand if _troop(h, kb, adv)]
        if pool:
            pick = max(pool, key=lambda h: (h["cost"], -h["slot"]))
            left_s = (REGULATION_S if lose_reg else MATCH_END_S) - c
            m["allin_t"] = m["push_t"] = c
            _fired(m, "p3_allin")
            _note_play(memory, state, pick, kb, adv)
            return _play(state, kb, frame_scale, adv, pick, weak, bridge[0], bridge[1],
                         f"plan P3 last stand: {'behind on crowns' if lose_reg else f'losing the tiebreak by {-tie:.0f} hp'} with {left_s:.0f} s left and "
                         f"nothing across the bridge: {pick['name']} at the bridge toward the weaker enemy tower ({weak}). (was: {str(out.get('why') or '')[:120]})",
                         "plan_allin")

    # ---- P4 pressure when behind in double elixir ----------------------------------------------------------------------------------------
    behind = sit == "behind" and (basis == "crowns" or (info["hp_diff"] is not None and info["hp_diff"] <= -PRESS_HP))
    if (P4_PRESS and behind and c >= DOUBLE_S and not troops and not fire and el >= PRESS_ELIXIR and wcs
            and c - float(m.get("push_t") or -1e9) >= PRESS_GAP_S):
        pick = min(wcs, key=lambda h: (h["cost"], h["slot"]))
        m["push_t"] = c
        _fired(m, "p4_press")
        _note_play(memory, state, pick, kb, adv)
        return _play(state, kb, frame_scale, adv, pick, weak, bridge[0], bridge[1],
                     f"plan P4 pressure: behind ({basis}) in {ph} elixir with {el:.1f} elixir and no enemy troop on the way: {pick['name']} at the bridge "
                     f"toward the weaker enemy tower ({weak}). (was: {str(out.get('why') or '')[:120]})", "plan_press")

    # ---- P5 no leak: never sit at the cap ------------------------------------------------------------------------------------------------
    if P5_LEAK and el >= (LEAK_CAP_DOUBLE if c >= DOUBLE_S else LEAK_CAP):
        pool = [h for h in hand if _troop(h, kb, adv) and not _is_wc(h["name"], kb, adv)]
        tr = info["towers"]
        up = [ln for ln in ("left", "right") if not tr["your_" + ln]["down"]]
        if pool and up:
            if troops and adv.lane_of(max(troops, key=lambda u: u["y"])["x"]) in up:
                lane = adv.lane_of(max(troops, key=lambda u: u["y"])["x"])          # the lane their deepest troop walks down
            else:
                lane = min(up, key=lambda ln: (tr["your_" + ln]["frac"] if tr["your_" + ln]["frac"] is not None else 1.0, ln))
            pick = min(pool, key=lambda h: (h["cost"], h["slot"]))
            tx, ty = adv.shield_xy(lane)
            _fired(m, "p5_leak")
            _note_play(memory, state, pick, kb, adv)
            return _play(state, kb, frame_scale, adv, pick, lane, tx, ty,
                         f"plan P5 no leak: {el:.1f} elixir is at the cap and the rules hold: {pick['name']} (cheapest troop) behind our {lane} princess "
                         f"tower, where it defends or starts the next push. (was: {str(out.get('why') or '')[:120]})", "plan_leak")
    return out


def _note_play(memory: dict, state: dict, pick: dict, kb: dict, adv) -> None:
    """The bookkeeping advise._r14_advise_tail does for a play (this overlay runs after it)."""
    now = state.get("t")
    if not _num(now):
        return
    memory["last_play_t"] = float(now)
    r8 = memory.get("r8")
    if isinstance(r8, dict):
        if _is_wc(pick["name"], kb, adv):
            r8["wc_t"] = float(now)
        elif isinstance(r8.get("plays"), list):
            r8["plays"].append((float(now), pick["cost"]))
