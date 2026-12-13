"""Attack rules measured on the saved matches (2026-12-05): 283 archived matches of 2026-12-04 19:18 .. 2026-12-05 19:40, 469 Battle Ram plays
(exec_log x units.jsonl x timeline.jsonl; scripts in the session scratchpad, attack/extract.py and an1..an5.py).

    out = adv_attack.apply(state, kb, frame_scale, memory, out, saved)       # LAST step of advise.advise, after r21_reserve_gate

"Damage" below is the enemy lane tower's health lost in the 25 s after the ram, for rams sent at a tower with 1000+ hp (n 323).

(B) defended lane.  Ram into a lane with no enemy unit on their side: 976 (n 249, 17 % did under 50).  One unit or building there: 541 (n 45).
    Two: 276 (n 15, 73 % under 50).  Both lanes guarded: 275 (n 16, 62 % under 50).  Round 26 moves the ram when the other lane is empty; when it
    cannot, the ram is held while its lane has ADV_B_MIN_DEF units on their side, or one with the other lane guarded too. At most ADV_B_MAX_WAIT_S,
    never at ADV_B_CAP elixir, never for a counter-push / pocket / OVERRIDE play.

(A) reinforce an answered ram.  The opponent dropped a card in the ram's lane within 7 s after 91 of the 249 rams sent into an empty lane
    (median 4.8 s after it).  Not answered: 1121.  Answered and we played nothing more in that lane within 10 s: 462 (n 51, 43 % under 50).
    Answered and we did: 942 (n 40, 18 % under 50); with no enemy on our half at that moment 972 (n 33) against 419 (n 44).  In 49 of the 51
    unreinforced cases we had 3+ elixir within 4 s.  The round 18 support window ends 6 s after the drop and round 23 / round 21 make a support
    card leave 2.5 / 2 elixir, which a ram sent at 6-7 elixir cannot meet in time.  So: up to ADV_A_MAX_S after our win condition, when enemy
    units stand in its lane and nothing threatens us, a 'no threat' / reserve hold becomes ONE troop at the bridge behind it (leaves ADV_A_LEFT).

(C) counter-push.  919 times a defence ended with a unit of ours alive in the lane and no enemy on our half (3.25 a match); the bank was under
    4 elixir in 730 of them.  With 4+ (n 189) a ram followed in that lane within 8 s 21 times (hand contents unknown).  Ram with a unit of ours
    already in a GUARDED lane: 573 (n 21) against 389 alone (n 45); in an empty lane it changed nothing (896 against 982) but our towers lost
    55 against 268 in the same 25 s.  So: on a 'no threat' / reserve hold, with a unit of ours walking up a lane on our half and nothing of theirs
    past the bridge, the win condition goes behind it once it leaves ADV_C_LEFT.  NOT measured: no saved ram was sent under 6 elixir.

Nothing here was replayed end to end (saved matches hold no hand names) and nothing was run live.
"""
from __future__ import annotations

import advise as A

try:
    import cardlogic as cl
except Exception:       # noqa: BLE001
    cl = None

ADV_GATE = True
ADV_A_GATE = True
ADV_B_GATE = True
ADV_C_GATE = True
# 2026-12-06 (i), measured on 301 archived matches with a result (148 W / 153 L), 463 win-condition plays at a standing tower, damage = that
# tower's hp lost in 20 s.  Wins play 3.0 win conditions a match, losses 1.59.
#   B1  a win condition ALONE (no troop of ours in the plan or in the lane) into a lane with 1+ enemy unit on their side: 273 hp (n 36;
#       83 in lost matches, n 18) against 699 alone into an empty lane and 466 with a support troop.  Round B now also holds it (same timers).
#   D   'counter-attack rule' holds that wait on the OPPONENT's elixir (no_push_opp_full..., survivor_but_opp_has_elixir..., single_elixir...)
#       were 278 + 79 + 62 holds at 7+ elixir.  Damage does not depend on the opponent estimate (8+: 674 hp, under 2: 659, all: 664) nor on
#       what they spent in the last 8 s (none: 717, 5+: 588-680), in wins or losses.  So at D_EL+ elixir, on such a hold, a quiet board and a
#       lane with nothing of theirs on their side, the win condition goes there (open lane: 737 hp, 24 % under 50).
ADV_B1_ALONE = True
ADV_D_GATE = True
ADV_D_EL = 7.0                # elixir needed (a 4-elixir ram leaves 3)
ADV_D_GAP_S = 12.0            # not within this long of our last win condition
ADV_D_WORDS = ("no_push_opp_full", "survivor_but_opp_has_elixir", "single_elixir_no_survivor_wait_for_double")

ADV_B_MIN_DEF = 2             # enemy units on their side of the ram's lane that hold it on their own
ADV_B_MAX_WAIT_S = 8.0        # the ram waits at most this long for the lane to clear ...
ADV_B_FREE_S = 6.0            # ... and is then left alone this long
ADV_B_CAP = 9.0               # never held at this much elixir

ADV_A_MIN_S = 0.8             # reinforcement window after the win condition was played (the measured follow-ups: within 10 s)
ADV_A_MAX_S = 10.0
ADV_A_LEFT = 1.0              # elixir the reinforcement leaves
ADV_A_N = 1                   # troop cards this rule adds behind one win condition
ADV_A_DEF_Y = A.RIVER_Y + 60  # enemy units of the lane up to here are meeting our push; deeper ones are an attack on us

ADV_C_LEFT = 1.0              # elixir the counter-push win condition leaves (Battle Ram: goes at 5)
ADV_C_VY = 3.0                # a survivor walks up the lane at least this fast (reference px / s) ...
ADV_C_Y = (A.RIVER_Y - 30, A.MY_TOWER_Y + 15)   # ... between the bridge and our tower row
ADV_C_HP = 0.4                # ... with at least this share of its health (unread health counts)
ADV_C_GAP_S = 10.0            # not within this long of our last win condition

HOLD_OK = ("no threat",)      # base holds these rules may turn into a play (plus the round 21 / 23 reserve holds and the round 18 one-lane hold)
SKIP_WORDS = ("behind our surviving", "counter-push")


def _num(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _units(state: dict, key: str) -> list[dict]:
    return [u for u in state.get(key) or [] if isinstance(u, dict) and not u.get("stale") and _num(u.get("x")) and _num(u.get("y")) and not A.is_ghost(u)]


def _mem(state: dict, memory: dict, now: float) -> dict:
    m = memory.get("adv_attack")
    if not isinstance(m, dict) or m.get("match") != state.get("match") or now < m.get("t", 0.0) - 5.0:
        m = memory["adv_attack"] = {"match": state.get("match"), "t": now, "push": None, "b_since": None, "b_free": None, "clocks": None}
    m["t"] = now
    return m


def _clocks(memory: dict) -> dict:
    return {("r8", "wc_t"): (memory.get("r8") or {}).get("wc_t"), ("r13", "wc_t"): (memory.get("r13") or {}).get("wc_t"),
            "tank": memory.get("tank"), "push_lane": memory.get("push_lane")}


def _restore(memory: dict, saved: dict | None, now: float) -> None:
    """The win condition was not played: its clocks go back (the same keys as round 27), and round 18 forgets the push it noted this tick."""
    for k, v in (saved or {}).items():
        if isinstance(k, tuple):
            tgt = memory.get(k[0])
            if isinstance(tgt, dict):
                tgt[k[1]] = v
        elif v is None:
            memory.pop(k, None)
        else:
            memory[k] = v
    r18 = memory.get("r18")
    if isinstance(r18, dict) and isinstance(r18.get("push"), dict) and abs(float(r18["push"].get("t") or -1e9) - now) < 1e-6:
        r18["push"] = None


def _their_side(enemies: list[dict]) -> dict:
    n = {"left": 0, "right": 0}
    for u in enemies:
        if u["y"] < A.RIVER_Y:
            n[A.lane_of(u["x"])] += 1
    return n


def _guarded(n: dict, ln: str) -> bool:
    return n[ln] >= ADV_B_MIN_DEF or (n[ln] >= 1 and n[A.other(ln)] >= 1)


def _quiet(state: dict, enemies: list[dict], push_lane: str | None = None) -> bool:
    """Nothing of theirs is attacking: no unit at or past the bridge (in the push lane: past ADV_A_DEF_Y) and no tower of ours losing health."""
    for u in enemies:
        if u["y"] >= (ADV_A_DEF_Y if push_lane and A.lane_of(u["x"]) == push_lane else A.THREAT_Y):
            return False
    rates = state.get("hp_loss_rate") or {}
    return not any(float(rates.get(k) or 0.0) > 0.0 for k in ("your_left", "your_right", "your_king"))


def _hold_ok(out: dict) -> bool:
    if out.get("action") != "hold" or out.get("adv_attack") or out.get("r27"):
        return False
    return bool(out.get("r21") or out.get("r23") or out.get("rule") == "r18_hold" or str(out.get("why") or "").startswith(HOLD_OK))


def _hand(state: dict, kb: dict) -> list[dict]:
    res = []
    for h in state.get("hand") or []:
        nm = h.get("card") if isinstance(h, dict) and h.get("state") == "card" else None
        if not nm or not _num(h.get("slot")):
            continue
        c = (kb.get("cards") or {}).get(nm, {}).get("cost")
        if c is None:
            c = h.get("cost") if _num(h.get("cost")) else cl.cost_of(nm, kb)
        res.append({"slot": h["slot"], "name": nm, "cost": float(c)})
    return res


def _tower_up(state: dict, ln: str) -> bool:
    towers = state.get("towers") or {}
    return A._r18_alive({"your_" + k[6:]: v for k, v in towers.items() if k.startswith("enemy_")}, ln)


# ---- (B) -------------------------------------------------------------------------------------------------------------------------------------------
def defended_lane_hold(state: dict, kb: dict, memory: dict, m: dict, out: dict, saved: dict | None, frame_scale: float = 1.0) -> dict:
    now, el = float(state["t"]), float(state["elixir"])
    if not ADV_B_GATE or out.get("action") != "play" or not out.get("plan"):
        m["b_since"] = None
        return out
    p = out["plan"][0]
    card, ln, why = p.get("card"), p.get("lane"), str(p.get("why") or "")
    if (ln not in ("left", "right") or not (A._r8_is_wc(card, kb) or p.get("pressure")) or any(w in why for w in SKIP_WORDS) or why.startswith("OVERRIDE") or p.get("r30")
            or el >= ADV_B_CAP):
        m["b_since"] = None
        return out
    n = _their_side(_units(state, "enemy_units"))
    if not _guarded(n, ln):
        m["b_since"] = None
        if ADV_B1_ALONE and n[ln] >= 1 and _alone(state, kb, out, ln):
            return _b1_escort(state, kb, out, ln, n[ln], frame_scale)
        return out
    if m.get("b_free") is not None and now < m["b_free"]:
        return out
    since = m["b_since"] if m.get("b_since") is not None else now
    m["b_since"] = since
    if now - since > ADV_B_MAX_WAIT_S:
        m["b_since"], m["b_free"] = None, now + ADV_B_FREE_S
        return out
    _restore(memory, saved if saved is not None else m.get("clocks"), now)
    ot = A.other(ln)
    return {"action": "hold", "adv_attack": "defended",
            "why": f"attack B: {n[ln]} enemy unit(s) on their side of the {ln} lane" + (f" and {n[ot]} in the {ot} lane" if n[ot] else "")
                   + f": {card} waits for an open lane (waited {now - since:.1f} of {ADV_B_MAX_WAIT_S:g} s; measured 276-541 hp of tower against 976)"}


def _alone(state: dict, kb: dict, out: dict, ln: str) -> bool:
    """B1: no other troop card of the plan goes down `ln` and no unit of ours stands in `ln` between our tower row and the bridge."""
    for q in (out.get("plan") or [])[1:]:
        c = q.get("card")
        if q.get("lane") == ln and c and not A.is_spell_card(c) and not A.is_building_type(c):
            return False
    for u in _units(state, "friendly_units"):
        if A.lane_of(u["x"]) == ln and A.RIVER_Y - 60 <= u["y"] <= A.MY_TOWER_Y + 15:
            return False
    return True


def _support_pick(state: dict, kb: dict, avail: float, defs: list[dict]) -> tuple | None:
    """The troop card that goes behind a win condition against `defs`: splash against a swarm, single target otherwise, then the cheapest.
    (slot dict, ranged) or None."""
    swarm = len(defs) >= 3 or any(A.is_swarm_type(u.get("type")) for u in defs)
    cands = []
    for sl in _hand(state, kb):
        nm = sl["name"]
        try:
            pr = cl.profile(nm, kb)
        except Exception:       # noqa: BLE001
            continue
        if pr.kind not in ("troop", "champion") or A._r8_is_wc(nm, kb) or pr.buildings_only or A.is_spell_card(nm) or A.is_building_type(nm):
            continue
        if sl["cost"] > avail + 1e-9:
            continue
        if defs and all(A.can_hit(nm, u.get("type")) is False for u in defs):
            continue                                             # it cannot touch what came to defend (air)
        st = A._r18_stats(nm, True)
        splash = bool(st and st.get("splash"))
        ranged = bool(st and st.get("range", 0) >= 3.0)
        cands.append(((0 if splash == swarm else 1), sl["cost"], sl, ranged))
    if not cands:
        return None
    cands.sort(key=lambda z: (z[0], z[1]))
    return cands[0][2], cands[0][3]


def _b1_escort(state: dict, kb: dict, out: dict, ln: str, n_def: int, frame_scale: float = 1.0) -> dict:
    """B1: a lone win condition into a lane with an enemy unit on their side gets ONE troop behind it when that leaves ADV_A_LEFT; else unchanged."""
    if not state.get("window"):
        return out
    enemies = _units(state, "enemy_units")
    if not _quiet(state, enemies):
        return out
    el = float(state["elixir"])
    spent = sum(float(q.get("cost") or 0.0) for q in out["plan"])
    defs = [u for u in enemies if A.lane_of(u["x"]) == ln and u["y"] < A.RIVER_Y and not A.is_building_type(u.get("type"))]
    used = {q.get("slot") for q in out["plan"]}
    pick = _support_pick(state, kb, el - spent - ADV_A_LEFT, defs)
    if pick is None or pick[0]["slot"] in used:
        return out
    sl, ranged = pick
    p = out["plan"][0]
    ref = p.get("to_ref") or [A.LANE_X[ln], A.BRIDGE_ROW_Y]
    inward = 1.0 if ln == "left" else -1.0
    tx, ty = float(ref[0]) + (1.0 if ranged else 0.5) * inward * A.TILE_PX, float(ref[1]) + (2.5 if ranged else 1.5) * A.TILE_PX
    tx, ty = cl.safe_target(sl["name"], tx, ty, kb)
    q = A._r8_mkplay(sl["slot"], sl["name"], sl["cost"], ln, tx, ty,
                     f"attack B1: {p.get('card')} would go alone into the {ln} lane with {n_def} enemy unit(s) on their side: {sl['name']} behind it, "
                     f"elixir {el - spent:.1f} -> {el - spent - sl['cost']:.1f} (alone into a defended lane: 273 hp of tower, 83 in lost matches; "
                     f"with a support troop: 466)", "adv_attack_b1_escort", state["window"], frame_scale)
    q["adv_attack"] = "b1_escort"
    res = dict(out)
    res["plan"] = list(out["plan"]) + [q]
    res["elixir_after_plan"] = round(el - spent - sl["cost"], 1)
    return res


# ---- (A) -------------------------------------------------------------------------------------------------------------------------------------------
def reinforce(state: dict, kb: dict, frame_scale: float, m: dict, out: dict) -> dict:
    push = m.get("push")
    now, el = float(state["t"]), float(state["elixir"])
    if not ADV_A_GATE or not isinstance(push, dict) or not _hold_ok(out) or not state.get("window"):
        return out
    age = now - push["t"]
    if not (ADV_A_MIN_S <= age <= ADV_A_MAX_S) or push.get("n", 0) >= ADV_A_N:
        return out
    ln = push["lane"]
    enemies = _units(state, "enemy_units")
    if not _quiet(state, enemies, ln):
        return out
    defs = [u for u in enemies if A.lane_of(u["x"]) == ln and u["y"] <= ADV_A_DEF_Y and not A.is_building_type(u.get("type"))]
    if not defs:
        return out
    swarm = len(defs) >= 3 or any(A.is_swarm_type(u.get("type")) for u in defs)
    cands = []
    for sl in _hand(state, kb):
        nm = sl["name"]
        try:
            pr = cl.profile(nm, kb)
        except Exception:       # noqa: BLE001
            continue
        if pr.kind not in ("troop", "champion") or A._r8_is_wc(nm, kb) or pr.buildings_only or A.is_spell_card(nm) or A.is_building_type(nm):
            continue
        if sl["cost"] > el - ADV_A_LEFT + 1e-9:
            continue
        if all(A.can_hit(nm, u.get("type")) is False for u in defs):
            continue                                             # it cannot touch what came to defend (air)
        st = A._r18_stats(nm, True)
        splash = bool(st and st.get("splash"))
        ranged = bool(st and st.get("range", 0) >= 3.0)
        cands.append(((0 if splash == swarm else 1), sl["cost"], sl, ranged))
    if not cands:
        return out
    cands.sort(key=lambda z: (z[0], z[1]))
    _, _, sl, ranged = cands[0]
    inward = 1.0 if ln == "left" else -1.0
    col, row = cl.clear_tile(cl.LANE_COL[ln] + (1.5 if ranged else 0.5) * inward, A.T_FIRST_OWN_ROW + 0.5)
    tx, ty = cl.safe_target(sl["name"], *cl.tile_xy(col, row), kb)
    names = ", ".join(sorted({str(u.get("type") or "untyped") for u in defs}))
    q = A._r8_mkplay(sl["slot"], sl["name"], sl["cost"], ln, tx, ty,
                     f"attack A: {len(defs)} enemy unit(s) ({names}) came to meet our {push['card']} in the {ln} lane {age:.1f} s after it was played: "
                     f"{sl['name']} at the bridge behind it, elixir {el:.1f} -> {el - sl['cost']:.1f} (answered rams: 942 hp of tower with a second "
                     f"card, 462 without; was: {str(out.get('why') or '')[:90]})", "adv_attack_reinforce", state["window"], frame_scale)
    q["adv_attack"] = "reinforce"
    return A._finish_r8([q], el, out.get("opponent_est", (state.get("opponent") or {}).get("elixir_est")))


# ---- (C) -------------------------------------------------------------------------------------------------------------------------------------------
def survivors(state: dict) -> dict:
    res = {"left": [], "right": []}
    for u in _units(state, "friendly_units"):
        hp = u.get("hp")
        # friendly names are unreliable (mobile troops are often read as "Cannon"): a unit that walks up the lane is a troop, whatever its name
        if ADV_C_Y[0] <= u["y"] <= ADV_C_Y[1] and _num(u.get("vy")) and u["vy"] <= -ADV_C_VY and (not _num(hp) or hp >= ADV_C_HP):
            res[A.lane_of(u["x"])].append(u)
    return res


def counter_push(state: dict, kb: dict, frame_scale: float, memory: dict, m: dict, out: dict) -> dict:
    now, el = float(state["t"]), float(state["elixir"])
    if not ADV_C_GATE or not _hold_ok(out) or not state.get("window"):
        return out
    push = m.get("push")
    if isinstance(push, dict) and now - push["t"] < ADV_C_GAP_S:
        return out
    enemies = _units(state, "enemy_units")
    if not _quiet(state, enemies):
        return out
    wcs = [sl for sl in _hand(state, kb) if A._r8_is_wc(sl["name"], kb) and sl["cost"] <= el - ADV_C_LEFT + 1e-9]
    if not wcs:
        return out
    surv = survivors(state)
    n = _their_side(enemies)
    lanes = [ln for ln in ("left", "right") if surv[ln] and not _guarded(n, ln) and _tower_up(state, ln)]
    if not lanes:
        return out
    ln = max(lanes, key=lambda k: len(surv[k]))
    sl = min(wcs, key=lambda z: z["cost"])
    col, row, _src = cl._push_tile(cl.profile(sl["name"], kb), ln)
    col, row = cl.clear_tile(col, row)
    tx, ty = cl.tile_xy(col, row)
    su = min(surv[ln], key=lambda u: u["y"])
    q = A._r8_mkplay(sl["slot"], sl["name"], sl["cost"], ln, tx, ty,
                     f"attack C counter-push: {len(surv[ln])} unit(s) of ours walking up the {ln} lane (front one at y {su['y']:.0f}), nothing of theirs "
                     f"past the bridge: {sl['name']} goes with them, elixir {el:.1f} -> {el - sl['cost']:.1f} (was: {str(out.get('why') or '')[:90]})",
                     "adv_attack_counter_push", state["window"], frame_scale)
    q["adv_attack"] = "counter_push"
    r8 = memory.get("r8")
    if isinstance(r8, dict):
        r8["wc_t"] = now
    r18 = memory.get("r18")
    if isinstance(r18, dict):                                    # round 18 support / push spell follow this win condition too
        r18["push"] = {"t": now, "lane": ln, "card": sl["name"], "col": col, "row": row, "n": 0, "spell": 0}
    return A._finish_r8([q], el, out.get("opponent_est", (state.get("opponent") or {}).get("elixir_est")))


# ---- (D) -------------------------------------------------------------------------------------------------------------------------------------------
def open_lane_push(state: dict, kb: dict, frame_scale: float, memory: dict, m: dict, out: dict) -> dict:
    now, el = float(state["t"]), float(state["elixir"])
    if not ADV_D_GATE or el < ADV_D_EL or not _hold_ok(out) or not state.get("window"):
        return out
    why = str(out.get("why") or "")
    if not any(w in why for w in ADV_D_WORDS):
        return out
    push = m.get("push")
    if isinstance(push, dict) and now - push["t"] < ADV_D_GAP_S:
        return out
    wc_t = (memory.get("r8") or {}).get("wc_t") if isinstance(memory.get("r8"), dict) else None
    if _num(wc_t) and 0.0 <= now - wc_t < ADV_D_GAP_S:
        return out
    enemies = _units(state, "enemy_units")
    if not _quiet(state, enemies):
        return out
    wcs = [sl for sl in _hand(state, kb) if A._r8_is_wc(sl["name"], kb) and sl["cost"] <= el - 3.0 + 1e-9]
    if not wcs:
        return out
    n = _their_side(enemies)
    lanes = [ln for ln in ("left", "right") if n[ln] == 0 and _tower_up(state, ln)]
    if not lanes:
        return out
    tw = state.get("towers") or {}
    ln = min(lanes, key=lambda k: (float(tw.get("enemy_" + k)) if _num(tw.get("enemy_" + k)) else 1.0, k))
    sl = min(wcs, key=lambda z: z["cost"])
    col, row, _src = cl._push_tile(cl.profile(sl["name"], kb), ln)
    col, row = cl.clear_tile(col, row)
    tx, ty = cl.tile_xy(col, row)
    q = A._r8_mkplay(sl["slot"], sl["name"], sl["cost"], ln, tx, ty,
                     f"attack D open lane: {el:.1f} elixir, nothing of theirs on their side of the {ln} lane or on our half: {sl['name']} goes now, "
                     f"elixir {el:.1f} -> {el - sl['cost']:.1f} (the hold waited on the opponent's elixir, which measured no effect on ram damage: "
                     f"674 hp at 8+ against 664 overall; was: {why[:90]})", "adv_attack_open_lane", state["window"], frame_scale)
    q["adv_attack"] = "open_lane"
    r8 = memory.get("r8")
    if isinstance(r8, dict):
        r8["wc_t"] = now
    r18 = memory.get("r18")
    if isinstance(r18, dict):
        r18["push"] = {"t": now, "lane": ln, "card": sl["name"], "col": col, "row": row, "n": 0, "spell": 0}
    return A._finish_r8([q], el, out.get("opponent_est", (state.get("opponent") or {}).get("elixir_est")))


def _note(state: dict, kb: dict, m: dict, out: dict) -> None:
    """Remember the win condition this tick sends, and count troop cards that follow it down its lane."""
    now = float(state["t"])
    push = m.get("push")
    if isinstance(push, dict) and now - push["t"] > max(ADV_A_MAX_S, ADV_C_GAP_S):
        push = m["push"] = None
    if not isinstance(out, dict) or out.get("action") != "play":
        return
    for p in out.get("plan") or []:
        card, ln = p.get("card"), p.get("lane")
        if ln not in ("left", "right") or not card:
            continue
        if A._r8_is_wc(card, kb):
            push = m["push"] = {"t": now, "lane": ln, "card": card, "n": 0}
        elif isinstance(push, dict) and ln == push["lane"] and now > push["t"] and not A.is_spell_card(card) and not A.is_building_type(card):
            push["n"] = push.get("n", 0) + 1


def apply(state: dict, kb: dict, frame_scale: float, memory: dict, out: dict, saved: dict | None = None) -> dict:
    """Last step of the advise chain. `saved` is the clock snapshot advise.advise takes before the rules run (optional: without it the snapshot
    taken at the end of the previous call is used)."""
    if not ADV_GATE or cl is None or not isinstance(out, dict) or not isinstance(memory, dict) or not isinstance(state, dict):
        return out
    now, el = state.get("t"), state.get("elixir")
    if not _num(now) or not _num(el) or state.get("status", "ok") != "ok" or state.get("in_match") is False:
        return out
    try:
        m = _mem(state, memory, float(now))
        res = defended_lane_hold(state, kb, memory, m, out, saved, frame_scale)
        if res is out:
            res = reinforce(state, kb, frame_scale, m, out)
        if res is out:
            res = counter_push(state, kb, frame_scale, memory, m, out)
        if res is out:
            res = open_lane_push(state, kb, frame_scale, memory, m, out)
        _note(state, kb, m, res)
        m["clocks"] = _clocks(memory)
        return res
    except Exception as exc:        # noqa: BLE001 - a broken attack rule must never cost the play the other rules chose
        memory["adv_attack_error"] = repr(exc)
        return out
