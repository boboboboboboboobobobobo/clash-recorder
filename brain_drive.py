"""Off-by-default switch: let the learned policy (brain_policy) decide instead of advise.advise.

    if brain_drive.enabled(): decision = brain_drive.decide(state, kb, 1.0, memory)

enabled(): ENABLED below, or the file state/brain_drive, or the environment variable BRAIN_DRIVE=1. Off unless one of those is set.
decide() returns the advise.advise output format ({"action": "play", "plan": [...], "slot", "card", "cost", "lane", "from_frame", "to_frame",
"to_ref", "why", "rule", ...} or {"action": "hold" / "wait", "why"}). advise.advise is used only when the policy raises (no weights, a bad
state). Safety: a play goes out only for a card that is in the hand right now (state "card") at a slot index that exists, and only when the
current elixir pays for it; anything else becomes a hold.
"""
from __future__ import annotations

import os
from pathlib import Path

import advise
import brain_policy

ROOT = Path(__file__).resolve().parent
ENABLED = False
FLAG = ROOT / "state" / "brain_drive"


def enabled() -> bool:
    return ENABLED or os.environ.get("BRAIN_DRIVE") == "1" or FLAG.exists()


def _hold(why: str, state: dict) -> dict:
    return {"action": "hold", "why": why, "rule": "policy", "opponent_est": (state.get("opponent") or {}).get("elixir_est")
            if isinstance(state.get("opponent"), dict) else None}


def safe_play(state: dict, p: dict) -> bool:
    """The option's card is in hand at that slot and the current elixir pays for it."""
    hand = state.get("hand") or []
    slot = p.get("slot")
    el = state.get("elixir")
    if not isinstance(slot, int) or not 0 <= slot < min(len(hand), len(advise.SLOT_CENTERS_X)) or not isinstance(el, (int, float)):
        return False
    h = hand[slot]
    if not isinstance(h, dict) or h.get("state", "card") != "card" or h.get("card") != p.get("card"):
        return False
    cost = p.get("cost")
    return isinstance(cost, (int, float)) and 0 < cost <= float(el) + 1e-6


def decide(state: dict, kb: dict, frame_scale: float, memory: dict | None = None) -> dict:
    if state.get("status") != "ok":
        return {"action": "wait", "why": f"recorder status is {state.get('status')}"}
    if not state.get("in_match"):
        return {"action": "wait", "why": "not in a battle"}
    if state.get("elixir") is None or not state.get("hand"):
        return {"action": "wait", "why": "hand or elixir unknown for this frame"}
    try:
        p = brain_policy.pick(state, kb, memory=memory if memory is not None else {})
        if p is None:
            return _hold("policy: hold", state)
        if not safe_play(state, p):
            return _hold("policy pick failed the hand / elixir check: %s" % p.get("card"), state)
        win = state.get("window")
        if not win:
            raise RuntimeError("no window geometry")
        x, y = float(p["x"]), float(p["y"])
        lane = "left" if x < advise.CENTER_X else "right"
        why = "policy %s at %s (score %.2f, adv %+.0f hp)" % (p["card"], p.get("spot"), p.get("score", 0.0), 1000 * p.get("adv", 0.0))
        play = advise._r8_mkplay(p["slot"], p["card"], float(p["cost"]), lane, x, y, why, "policy", win, frame_scale)
        opp = state.get("opponent") if isinstance(state.get("opponent"), dict) else {}
        return advise._finish_r8([play], float(state["elixir"]), opp.get("elixir_est"))
    except Exception as exc:        # noqa: BLE001
        if memory is not None:
            memory["policy_error"] = repr(exc)
        return advise.advise(state, kb, frame_scale, memory)
