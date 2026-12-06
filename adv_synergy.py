"""Card synergy overlay for the advisor (2026-12-05). Data: data/synergy.json.

`apply(state, kb, frame_scale, memory, out)` takes the plan advise() is about to return and returns it, possibly changed:

  S1 escort   a win condition (Battle Ram) planned alone into a quiet board gets its best partner from the hand in the same plan
              (Bomber behind it, or Valkyrie / Knight / Mini P.E.K.K.A leading it) when both are affordable with the reserve left;
              when the pair is at most `wait_max_missing` elixir short, the ram waits (at most `wait_max_s`, never at `wait_cap`).
  S2 behind   a ranged troop is ordered after, and placed behind, the front troop of its lane (never on top of or in front of it),
              as long as it still reaches the nearest attacker.
  S3 spread   two fragile ranged troops never land within one spell radius of each other.
  S4 save     an optional play does not spend the card that is the deck's answer to a win condition the opponent has shown,
              when another troop in hand can be played instead; escorts skip such cards too.
  S5 cycle    a hold at 9+ elixir on a quiet board without the win condition in hand plays the cheapest cycle card at the back.

Measured on state/exec_log.jsonl (354 matches, 11,525 plays): 589 rams, 351 with no troop of ours in their lane within 6 s, 37 with one
placed before them; of 944 ranged plays that followed a front troop within 6 s, 206 landed on top of it and 82 in front of it; 114 ranged
plays landed within 45 px of another ranged play.

Nothing here sends input; it only edits the plan dict. Every rule can be switched off with the SYN_* flags. Never raises: on any error
the plan comes back unchanged and memory['syn_error'] holds the reason.
"""
from __future__ import annotations

import json
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parent
TABLE_PATH = ROOT / "data" / "synergy.json"

SYN_GATE = True
SYN_ESCORT = True
SYN_BEHIND = True
SYN_SPREAD = True
SYN_SAVE = True
SYN_CYCLE = True

# geometry of the reference window (same numbers as advise.py; advise's own are used when it can be imported)
REF_W, REF_H = 524, 868
RIVER_Y = 386
CENTER_X = 290.7
TILE_PX = 18.05
LANE_X = {"left": 170, "right": 412}
SLOT_CENTERS_X = [204, 292, 380, 467]
SLOT_Y = 778
X_MIN, X_MAX = 70.0, 512.0
DEFENCE_WORDS = ("crown tower", "kite", "pull")

_TABLE: dict | None = None


def table(reload: bool = False) -> dict:
    global _TABLE
    if _TABLE is None or reload:
        _TABLE = json.loads(TABLE_PATH.read_text(encoding="utf-8"))
    return _TABLE


def _adv():
    try:
        import advise
        return advise
    except Exception:       # noqa: BLE001
        return None


def _num(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def lane_of(x: float) -> str:
    return "left" if x < CENTER_X else "right"


def to_frame(x: float, y: float, win: dict, frame_scale: float) -> list[int]:
    px = win["left"] + x * win["width"] / REF_W
    py = win["top"] + y * win["height"] / REF_H
    return [round(px * frame_scale), round(py * frame_scale)]


def _safe(card: str, x: float, y: float, kb: dict) -> tuple[float, float]:
    """Inside our deploy zone and off our towers (cardlogic.safe_target when available)."""
    x = min(max(x, X_MIN), X_MAX)
    a = _adv()
    cl = getattr(a, "cl", None) if a is not None else None
    if cl is not None:
        try:
            return cl.safe_target(card, x, y, kb)
        except Exception:       # noqa: BLE001
            pass
    return x, max(y, RIVER_Y + TILE_PX)


def _pos(u: dict) -> tuple[float, float] | None:
    x, y = u.get("gx", u.get("x")), u.get("gy", u.get("y"))
    return (float(x), float(y)) if _num(x) and _num(y) else None


def _cost(card: str | None, kb: dict, hand_cost=None) -> float | None:
    if _num(hand_cost):
        return float(hand_cost)
    c = ((kb or {}).get("cards") or {}).get(card) or {}
    if _num(c.get("cost")):
        return float(c["cost"])
    c = table()["cost"].get(card)
    return float(c) if _num(c) else None


def hand_cards(state: dict, kb: dict) -> dict[str, dict]:
    """Named, ready hand cards: name -> {slot, cost}."""
    res = {}
    for h in state.get("hand") or []:
        if h.get("state") != "card" or not h.get("card"):
            continue
        c = _cost(h["card"], kb, None) or _cost(h["card"], kb, h.get("cost"))
        if c is not None and _num(h.get("slot")):
            res[h["card"]] = {"slot": int(h["slot"]), "cost": c}
    return res


def _enemies(state: dict) -> list[dict]:
    a = _adv()
    res = []
    for u in state.get("enemy_units") or []:
        if u.get("stale") or not _num(u.get("x")) or not _num(u.get("y")):
            continue
        if a is not None:
            try:
                if a.is_ghost(u):
                    continue
            except Exception:   # noqa: BLE001
                pass
        res.append(u)
    return res


def quiet(state: dict) -> bool:
    """No enemy unit on our half and no tower of ours losing health."""
    if any(u["y"] >= RIVER_Y for u in _enemies(state)):
        return False
    rates = state.get("hp_loss_rate") or {}
    return not any(float(rates.get(k) or 0.0) > 0.0 for k in ("your_left", "your_right", "your_king"))


def reserved(state: dict) -> dict[str, str]:
    """Our card -> the opponent card it is being kept for (shown by the opponent, not on the field, not played in the last few seconds)."""
    opp = state.get("opponent") if isinstance(state.get("opponent"), dict) else {}
    deck = opp.get("deck") if isinstance(opp.get("deck"), dict) else {}
    seen = set(deck.get("seen") or [])
    if not seen:
        return {}
    now = state.get("t")
    out_now = {u.get("type") for u in _enemies(state) if u.get("type")}
    rs = table()["params"]["counter_recent_s"]
    for d in opp.get("recent") or []:
        if _num(now) and _num(d.get("t")) and now - d["t"] <= rs and d.get("card"):
            out_now.add(d["card"])
    res = {}
    for ours, theirs in table()["counters_to_save"].items():
        if ours.startswith("_"):
            continue
        hit = [t for t in theirs if t in seen and t not in out_now]
        if hit:
            res[ours] = hit[0]
    return res


def _mk(slot: int, card: str, cost: float, lane: str, x: float, y: float, why: str, tag: str, win: dict, fs: float, kb: dict) -> dict:
    x, y = _safe(card, x, y, kb)
    return {"action": "play", "slot": slot, "card": card, "cost": cost, "lane": lane,
            "from_frame": to_frame(SLOT_CENTERS_X[slot], SLOT_Y, win, fs), "to_frame": to_frame(x, y, win, fs),
            "to_ref": [round(x), round(y)], "why": why, "rule": "synergy " + tag, "syn": tag}


def _moved(p: dict, x: float, y: float, note: str, tag: str, win: dict, fs: float, kb: dict) -> dict:
    x, y = _safe(p.get("card"), x, y, kb)
    q = dict(p)
    q["to_ref"] = [round(x), round(y)]
    q["to_frame"] = to_frame(x, y, win, fs)
    q["why"] = note + str(p.get("why") or "")
    q["syn"] = tag
    return q


def _finish(out: dict, plan: list[dict], state: dict) -> dict:
    """advise's shape: the first play's fields at the top level, then the plan."""
    res = {k: v for k, v in out.items() if k not in ("slot", "card", "cost", "lane", "from_frame", "to_frame", "to_ref", "why", "rule", "syn")}
    res.update(plan[0])
    res["plan"] = plan
    el = state.get("elixir")
    if _num(el):
        res["elixir_after_plan"] = round(float(el) - sum(float(p.get("cost") or 0.0) for p in plan), 1)
    return res


def _count(memory: dict, key: str) -> None:
    c = memory.setdefault("syn", {}).setdefault("counts", {})
    c[key] = int(c.get(key) or 0) + 1


def _reserve(state: dict) -> float:
    pr = table()["params"]
    return pr["reserve_double"] if float(state.get("t") or 0.0) >= pr["double_elixir_s"] else pr["reserve"]


def _roles() -> dict[str, set]:
    return {k: set(v) for k, v in table()["roles"].items()}


def _optional(p: dict) -> bool:
    why = str(p.get("why") or "")
    return not why.startswith("OVERRIDE") and not any(w in why for w in DEFENCE_WORDS)


# ---- S1: escort the win condition ---------------------------------------------------------------------------------------------------------
def _clock_snapshot(memory: dict) -> dict:
    return {("r8", "wc_t"): (memory.get("r8") or {}).get("wc_t") if isinstance(memory.get("r8"), dict) else None,
            ("r13", "wc_t"): (memory.get("r13") or {}).get("wc_t") if isinstance(memory.get("r13"), dict) else None,
            "tank": memory.get("tank"), "push_lane": memory.get("push_lane")}


def _clock_restore(memory: dict, saved: dict) -> None:
    """A win condition that was planned and then held was not played: its clocks go back (same as advise round 27)."""
    for k, v in saved.items():
        if isinstance(k, tuple):
            tgt = memory.get(k[0])
            if isinstance(tgt, dict):
                tgt[k[1]] = v
        elif v is None:
            memory.pop(k, None)
        else:
            memory[k] = v


def s1_escort(state: dict, kb: dict, fs: float, memory: dict, out: dict, saved: dict | None) -> dict:
    syn = memory.setdefault("syn", {})
    plan = out["plan"]
    p = plan[0]
    card, ln, ref, win = p.get("card"), p.get("lane"), p.get("to_ref"), state.get("window")
    el, now = state.get("elixir"), state.get("t")
    roles, pr = _roles(), table()["params"]
    escorts = table()["escorts"].get(card)
    why = str(p.get("why") or "")
    if (card not in roles["win_condition"] or not escorts or ln not in ("left", "right") or not ref or not win or not _num(el) or not _num(now)
            or "behind our surviving" in why or "counter-push" in why or why.startswith("OVERRIDE") or not quiet(state)):
        syn.pop("wait_since", None)
        return out
    front_ranged = roles["front"] | roles["ranged"]
    if any(q.get("card") in front_ranged and q.get("lane") == ln for q in plan[1:]):
        syn.pop("wait_since", None)
        return out                                  # the rules already put a troop with it
    for u in state.get("friendly_units") or []:
        pos = _pos(u)
        if not u.get("stale") and pos and lane_of(pos[0]) == ln and u.get("type") in front_ranged and pos[1] <= ref[1] + 6 * TILE_PX:
            syn.pop("wait_since", None)
            return out                              # one of ours is already walking in front of it
    hand = hand_cards(state, kb)
    used = {q.get("slot") for q in plan}
    held = reserved(state) if SYN_SAVE else {}
    ram_cost = float(p.get("cost") or _cost(card, kb) or 4.0)
    spent_rest = sum(float(q.get("cost") or 0.0) for q in plan[1:])
    reserve = 0.0 if el >= pr["cap"] else _reserve(state)
    short = None
    for e in escorts:
        h = hand.get(e["card"])
        if h is None or h["slot"] in used or e["card"] in held:
            continue
        missing = ram_cost + spent_rest + h["cost"] + reserve - float(el)
        if missing <= 1e-9:
            syn.pop("wait_since", None)
            x, y = float(ref[0]), float(ref[1])
            toward = 1.0 if x < CENTER_X else -1.0
            note = f"synergy: {e['card']} + {card} ({ram_cost + h['cost']:g} elixir): {e['why']}. "
            if e.get("place") == "lead":
                lead = _mk(h["slot"], e["card"], h["cost"], ln, x, y, note + "It leads; the win condition follows one tile behind.", "escort_lead", win, fs, kb)
                ram = _moved(p, x, y + TILE_PX, note, "escort", win, fs, kb)
                new = [lead, ram] + list(plan[1:])
            else:
                sup = _mk(h["slot"], e["card"], h["cost"], ln, x + toward * float(e.get("dx") or 0.0), y + float(e.get("dy") or 2 * TILE_PX),
                          note + "It goes behind the win condition.", "escort_behind", win, fs, kb)
                new = [dict(p, syn="escort", why=note + why)] + [sup] + list(plan[1:])
            _count(memory, "escort")
            return _finish(out, new, state)
        if short is None or missing < short[0]:
            short = (missing, e, h)
    if (short is not None and pr.get("wait_for_partner") and saved is not None and short[0] <= pr["wait_max_missing"] and el < pr["wait_cap"]
            and "fallback" not in why):
        since = syn.setdefault("wait_since", float(now))
        if 0.0 <= now - since <= pr["wait_max_s"]:
            _clock_restore(memory, saved)
            _count(memory, "wait")
            e, h = short[1], short[2]
            return {"action": "hold", "syn": "wait",
                    "why": f"synergy: {card} waits for {e['card']} ({ram_cost + h['cost']:g} elixir + {reserve:g} kept, {short[0]:.1f} short; "
                           f"waited {now - since:.1f} of {pr['wait_max_s']:g} s)"}
        return out                                  # waited long enough: it goes alone
    syn.pop("wait_since", None)
    return out


# ---- S4: keep the answer to their win condition ---------------------------------------------------------------------------------------------
def s4_save(state: dict, kb: dict, fs: float, memory: dict, out: dict) -> dict:
    plan = out["plan"]
    p = plan[0]
    card, ln, ref, win, el = p.get("card"), p.get("lane"), p.get("to_ref"), state.get("window"), state.get("elixir")
    roles, pr = _roles(), table()["params"]
    if (not card or card in roles["win_condition"] or card in roles["spell"] or card in roles["building"] or not ref or not win or not _num(el)
            or el >= pr["cap"] or ln not in ("left", "right") or not _optional(p) or not quiet(state)):
        return out
    held = reserved(state)
    if card not in held:
        return out
    hand = hand_cards(state, kb)
    used = {q.get("slot") for q in plan}
    cost = float(p.get("cost") or 0.0)
    same = roles["ranged"] if card in roles["ranged"] else roles["front"]
    alts = [(n, h) for n, h in hand.items() if n in same and n not in held and n not in roles["win_condition"] and h["slot"] not in used
            and h["cost"] <= cost]
    if not alts:
        return out
    n, h = min(alts, key=lambda a: a[1]["cost"])
    q = _mk(h["slot"], n, h["cost"], ln, float(ref[0]), float(ref[1]),
            f"synergy: {card} is kept for their {held[card]} (seen, not on the field); {n} is played instead. " + str(p.get("why") or ""),
            "save", win, fs, kb)
    _count(memory, "save")
    return _finish(out, [q] + list(plan[1:]), state)


# ---- S2: ranged behind the front troop -------------------------------------------------------------------------------------------------------
def s2_behind(state: dict, kb: dict, fs: float, memory: dict, out: dict) -> dict:
    win = state.get("window")
    roles, pr = _roles(), table()["params"]
    plan = list(out["plan"])
    if not win:
        return out
    changed = False
    # order: in one lane the front troop is played before the ranged one
    for i, p in enumerate(plan):
        if p.get("card") in roles["ranged"] and not p.get("syn"):
            for j in range(i + 1, len(plan)):
                q = plan[j]
                if q.get("card") in roles["front"] and q.get("lane") == p.get("lane") and q.get("card") not in roles["win_condition"]:
                    plan[i], plan[j] = plan[j], plan[i]
                    changed = True
                    break
    fronts = []
    for u in state.get("friendly_units") or []:
        pos = _pos(u)
        if not u.get("stale") and pos and u.get("type") in roles["front"] and pos[1] >= RIVER_Y - 2 * TILE_PX:
            fronts.append(pos)
    enemies = [(float(u["x"]), float(u["y"])) for u in _enemies(state) if u["y"] >= RIVER_Y - 4 * TILE_PX]
    for i, p in enumerate(plan):
        card, ln, ref = p.get("card"), p.get("lane"), p.get("to_ref")
        if card not in roles["ranged"] or ln not in ("left", "right") or not ref or p.get("syn") or not _optional(p):
            continue
        x, y = float(ref[0]), float(ref[1])
        cands = [f for f in fronts if lane_of(f[0]) == ln]
        cands += [tuple(map(float, q["to_ref"])) for q in plan[:i] if q.get("card") in roles["front"] and q.get("lane") == ln and q.get("to_ref")]
        cands = [f for f in cands if math.dist(f, (x, y)) <= pr["behind_reach_px"]]
        if not cands:
            continue
        f = min(cands, key=lambda c: c[1])                      # the one furthest forward
        new_y = min(f[1] + pr["behind_gap_px"], pr["behind_max_y"])
        if new_y - y < 10.0:
            continue                                            # already behind it
        near = [e for e in enemies if lane_of(e[0]) == ln]
        if near:
            reach = float(table()["range_tiles"].get(card) or 4.5) * TILE_PX
            if min(math.dist(e, (x, new_y)) for e in near) > reach:
                continue                                        # from behind the front troop it would not reach the attackers
        plan[i] = _moved(p, x, new_y, f"synergy: {card} goes {new_y - f[1]:.0f} px behind our front troop (was {'in front of' if y < f[1] - 10 else 'on top of'} it). ",
                         "behind", win, fs, kb)
        changed = True
        _count(memory, "behind")
    return _finish(out, plan, state) if changed else out


# ---- S3: fragile troops are not stacked -----------------------------------------------------------------------------------------------------
def s3_spread(state: dict, kb: dict, fs: float, memory: dict, out: dict) -> dict:
    win = state.get("window")
    roles, pr = _roles(), table()["params"]
    if not win:
        return out
    plan = list(out["plan"])
    spots = []
    for u in state.get("friendly_units") or []:
        pos = _pos(u)
        if not u.get("stale") and pos and u.get("type") in roles["fragile"]:
            spots.append(pos)
    changed = False
    need = float(pr["stack_px"])
    for i, p in enumerate(plan):
        card, ref = p.get("card"), p.get("to_ref")
        if card not in roles["fragile"] or not ref:
            continue
        x, y = float(ref[0]), float(ref[1])
        close = [s for s in spots if math.dist(s, (x, y)) < need]
        if close:
            s = min(close, key=lambda c: math.dist(c, (x, y)))
            dy = y - s[1]
            dx = math.sqrt(max(need * need - dy * dy, 0.0)) + 4.0
            side = lane_of(x)
            lo, hi = (X_MIN, CENTER_X - 12.0) if side == "left" else (CENTER_X + 12.0, X_MAX)
            first = 1.0 if x >= s[0] else -1.0
            for sign in (first, -first):
                nx = s[0] + sign * dx
                if lo <= nx <= hi and all(math.dist(o, (nx, y)) >= need - 1.0 for o in spots):
                    q = _moved(p, nx, y, f"synergy: {card} moved {abs(nx - x):.0f} px sideways, off the other ranged troop (one spell would take both). ",
                               "spread", win, fs, kb)
                    if all(math.dist(o, tuple(map(float, q["to_ref"]))) >= need - 6.0 for o in spots):
                        plan[i] = q
                        x, y = map(float, q["to_ref"])
                        changed = True
                        _count(memory, "spread")
                    break
        spots.append((x, y))
    return _finish(out, plan, state) if changed else out


# ---- S5: cycle to the win condition instead of sitting at the cap ---------------------------------------------------------------------------
def s5_cycle(state: dict, kb: dict, fs: float, memory: dict, out: dict) -> dict:
    win, el, now = state.get("window"), state.get("elixir"), state.get("t")
    roles, pr = _roles(), table()["params"]
    if (out.get("action") != "hold" or out.get("syn") or not win or not _num(el) or not _num(now) or el < pr["cycle_elixir"]
            or now < pr["cycle_min_t"] or not quiet(state)):
        return out
    hand = hand_cards(state, kb)
    if len(hand) < 4 or any(c in hand for c in roles["win_condition"]):
        return out
    held = reserved(state) if SYN_SAVE else {}
    pick = next((c for c in table()["roles"]["cycle"] if c in hand and c not in held), None)
    if pick is None:
        return out
    towers = state.get("towers") or {}
    hp = {ln: towers.get("enemy_" + ln) for ln in ("left", "right")}
    alive = [ln for ln in ("left", "right") if not _num(hp[ln]) or hp[ln] > 0]
    if not alive:
        return out
    ln = min(alive, key=lambda k: hp[k] if _num(hp[k]) else 1.0)
    if memory.get("push_lane") in alive and hp.get("left") == hp.get("right"):
        ln = memory["push_lane"]
    h = hand[pick]
    q = _mk(h["slot"], pick, h["cost"], ln, LANE_X[ln], float(pr["cycle_y"]),
            f"synergy cycle: {el:.1f} elixir, quiet board, no win condition in hand; {pick} at the back brings it round and walks ahead of it. "
            f"(was: {out.get('why')})", "cycle", win, fs, kb)
    _count(memory, "cycle")
    res = _finish({"elixir": round(float(el), 1), "opponent_est": out.get("opponent_est")}, [q], state)
    return res


def apply(state: dict, kb: dict, frame_scale: float, memory: dict | None, out: dict) -> dict:
    """The synergy overlay. `memory['syn_saved']`, when the caller sets it to advise()'s `saved` dict, is used to put the win-condition clocks
    back on a wait; without it the snapshot this module took at the end of its previous call is used."""
    if not SYN_GATE or not isinstance(out, dict) or not isinstance(state, dict):
        return out
    memory = memory if memory is not None else {}
    syn = memory.setdefault("syn", {})
    if syn.get("match") != state.get("match"):
        syn.clear()
        syn["match"] = state.get("match")
    res = out
    try:
        table()
        saved = memory.get("syn_saved") if isinstance(memory.get("syn_saved"), dict) else syn.get("clocks")
        if out.get("action") == "play" and out.get("plan"):
            if SYN_SAVE:
                res = s4_save(state, kb, frame_scale, memory, res)
            if SYN_ESCORT:
                res = s1_escort(state, kb, frame_scale, memory, res, saved)
            if res.get("action") == "play" and res.get("plan"):
                if SYN_BEHIND:
                    res = s2_behind(state, kb, frame_scale, memory, res)
                if SYN_SPREAD:
                    res = s3_spread(state, kb, frame_scale, memory, res)
        else:
            syn.pop("wait_since", None)
            if SYN_CYCLE:
                res = s5_cycle(state, kb, frame_scale, memory, res)
    except Exception as exc:        # noqa: BLE001 - the live bot never dies in an overlay
        memory["syn_error"] = repr(exc)
        res = out
    try:
        syn["clocks"] = _clock_snapshot(memory)
    except Exception:               # noqa: BLE001
        pass
    return res
