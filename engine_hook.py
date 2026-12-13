"""Engine switch for play.py: config.json "engine" = "advise" (default) | "planner" | "shadow".

  advise   advise.advise, exactly as before.
  planner  planner.plan at most every PLANNER_EVERY_S (between calls the last planner WAIT is repeated, never a play); an error or a
           'planner_error' result falls back to advise.advise for that tick.
  shadow   advise.advise decides and plays; after the tick (so the drags are not delayed) planner.plan runs on the same state at most every
           PLANNER_EVERY_S and both choices are appended to state/planner_shadow.jsonl.
The setting is re-read from config.json every CONFIG_EVERY_S, so switching needs no restart. Removing the two engine_hook lines from play.py
(or setting "advise") restores the old behaviour completely."""
from __future__ import annotations

import json
import time
from pathlib import Path

import advise

ROOT = Path(__file__).resolve().parent
CONFIG = ROOT / "config.json"
SHADOW_LOG = ROOT / "state" / "planner_shadow.jsonl"
VALID = ("advise", "planner", "shadow", "ab", "policy", "policy_ab", "hybrid", "ai")     # "policy": the learned AI (brain_policy) decides, 2026-12-09 live trial     # "ab": alternate planner / advise per match (live comparison)
AB_FILE = ROOT / "state" / "ab_engine.json"
AB_SAME_MATCH_S = 420.0
PLANNER_EVERY_S = 0.25
CONFIG_EVERY_S = 5.0
_cfg = {"t": -1e9, "engine": "advise"}


def engine() -> str:
    now = time.monotonic()
    if now - _cfg["t"] >= CONFIG_EVERY_S:
        _cfg["t"] = now
        try:
            e = json.loads(CONFIG.read_text(encoding="utf-8")).get("engine", "advise")
            _cfg["engine"] = e if e in VALID else "advise"
        except (OSError, ValueError):
            pass                                 # keep the last good setting (the file may be mid-write)
    return _cfg["engine"]


def _ab_engine(ex, state: dict) -> str:
    """"ab" mode: planner and advise take turns, one match each, so their live win rates can be compared (tools/scorecard.py reads the
    engine_ab events). The choice is kept in state/ab_engine.json so an executor restart inside a match does not flip it."""
    key = state.get("match")
    if key is None or not state.get("in_match"):
        return getattr(ex, "_ab_eng", "advise")
    if getattr(ex, "_ab_key", None) != key:
        try:
            d = json.loads(AB_FILE.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            d = {}
        now = time.time()
        if d.get("match") == key and now - float(d.get("wall") or 0) < AB_SAME_MATCH_S and d.get("engine") in ("planner", "advise"):
            eng = d["engine"]
        else:
            n = int(d.get("n") or 0) + 1
            eng = "planner" if n % 2 else "advise"
            try:
                tmp = AB_FILE.with_suffix(".tmp")
                tmp.write_text(json.dumps({"n": n, "match": key, "engine": eng, "wall": now}), encoding="utf-8")
                tmp.replace(AB_FILE)
            except OSError:
                pass
        ex._ab_key, ex._ab_eng = key, eng
        try:
            ex.log({"event": "engine_ab", "engine": eng, "match": key})
        except Exception:               # noqa: BLE001
            pass
    return ex._ab_eng


def _pmem(ex) -> dict:
    m = getattr(ex, "planner_memory", None)
    if m is None:
        m = {}
        ex.planner_memory = m
    return m


def _brief(out: dict) -> dict:
    p = (out.get("plan") or [out])[0] if out.get("action") == "play" else {}
    return {"action": out.get("action"), "card": p.get("card"), "slot": p.get("slot"), "to_ref": p.get("to_ref"),
            "why": (out.get("why") or "")[:200]}


POLICY_EVERY_S = 0.5
POLICY_LOG = ROOT / "state" / "policy_live.jsonl"
# 2026-12-12 live A/B, now of the reserve guard (brain_policy.RESERVE_GUARD; the defense round is always on): engine "policy_ab" plays even match numbers with it ("new") and
# odd ones without ("old"); each match's arm goes to AB_LOG once. tools/ab_report.py splits the results by arm.
AB_LOG = ROOT / "state" / "ab_arms.jsonl"


def ab_arm(match) -> str:
    return "new" if isinstance(match, int) and match % 2 == 0 else "old"


def _policy(ex, state: dict, ab: bool = False) -> dict:
    """Learned AI decides (brain_policy.pick). Between decisions: wait. Any error -> advise.advise for that tick (logged)."""
    now = time.monotonic()
    if now - getattr(ex, "_policy_t", -1e9) < POLICY_EVERY_S:
        return {"action": "wait", "why": "policy: between decisions"}
    ex._policy_t = now
    try:
        import brain_policy
        arm = None
        if ab:
            import brain_options
            arm = ab_arm(state.get("match"))
            brain_options.DEFENSE_ROUND = True
            brain_policy.RESERVE_GUARD = arm == "new"
        else:
            brain_policy.RESERVE_GUARD = True
        if not ab and "brain_options" in __import__("sys").modules:
            __import__("sys").modules["brain_options"].DEFENSE_ROUND = True
        if getattr(ex, "_policy_match", None) != state.get("match") or not hasattr(ex, "_policy_mem"):
            ex._policy_match, ex._policy_mem = state.get("match"), {}
            if arm is not None:
                try:
                    with AB_LOG.open("a", encoding="utf-8") as f:
                        f.write(json.dumps({"wall": time.time(), "run": state.get("run"), "match": state.get("match"), "arm": arm}) + "\n")
                except OSError:
                    pass
        p = brain_policy.pick(state, ex.kb, memory=ex._policy_mem)
        if p is None or p.get("slot") is None:
            out = {"action": "wait", "why": "policy: hold", "rule": "policy"}
        else:
            win = state.get("window") or {"left": 0, "top": 0, "width": advise.REF_W, "height": advise.REF_H}
            tx, ty = float(p["x"]), float(p["y"])
            out = {"action": "play", "slot": p["slot"], "card": p.get("card"), "cost": p.get("cost"), "lane": "left" if tx < advise.CENTER_X else "right",
                   "from_frame": advise.to_frame(advise.SLOT_CENTERS_X[p["slot"]], advise.SLOT_Y, win, 1.0),
                   "to_frame": advise.to_frame(tx, ty, win, 1.0), "to_ref": [round(tx), round(ty)], "rule": "policy",
                   "why": f"policy{'[' + arm + ']' if arm else ''}: {p.get('card')} at {p.get('spot')} score {p.get('score')} adv {p.get('adv')}"}
            out["plan"] = [dict(out)]
        try:
            with POLICY_LOG.open("a", encoding="utf-8") as f:
                f.write(json.dumps({"wall": time.time(), "t": state.get("t"), "match": state.get("match"), "elixir": state.get("elixir"),
                                    "out": _brief(out)}, default=str) + "\n")
        except OSError:
            pass
        return out
    except Exception as exc:            # noqa: BLE001
        try:
            ex.log({"event": "policy_error", "error": repr(exc)})
        except Exception:               # noqa: BLE001
            pass
        return advise.advise(state, ex.kb, 1.0, ex.memory)


def _hybrid(ex, state: dict) -> dict:
    """2026-12-12 hybrid: the rules (advise.advise, with its live memory) decide WHEN to play; the learned AI (brain_policy.pick_forced, learned
    placement) decides WHICH card and WHERE. Honest self-play, today's deck, 200 matches: 62 % vs rules 48 % vs policy 46 % (notes/selfplay_1212*).
    Any error in the learned part -> the rules' own play."""
    a = advise.advise(state, ex.kb, 1.0, ex.memory)
    try:
        import brain_policy
        brain_policy.RESERVE_GUARD = False
        if getattr(ex, "_policy_match", None) != state.get("match") or not hasattr(ex, "_policy_mem"):
            ex._policy_match, ex._policy_mem = state.get("match"), {}
        big = brain_policy.big_card_decision(state, ex.kb, a, ex._policy_mem)
        if big is not None and big.get("action") == "wait":
            return {"action": "wait", "why": "hybrid: " + big["why"], "rule": "hybrid"}
        if big is None and a.get("action") != "play":
            # DEFEND_OVERRIDE: the rules wait but units are on our half -> the AI answers them anyway
            if getattr(brain_policy, "DEFEND_OVERRIDE", False) and float(state.get("elixir") or 0.0) >= brain_policy.DEF_EL and \
                    sum(v for _, v in brain_policy.threat_units(state, ex.kb)) >= brain_policy.DEF_V:
                p = brain_policy.pick_forced(state, ex.kb, memory=ex._policy_mem)
                if p is not None and p.get("slot") is not None:
                    a = dict(a, action="play", card=p.get("card"), cost=p.get("cost"), slot=p.get("slot"), why="defend override")
                    big = p
            if big is None:
                return a
        if getattr(brain_policy, "SWARM_FULL_RULES", False) and big is None and a.get("action") == "play" and \
                brain_policy._swarm_seen(state, ex.kb, ex._policy_mem) >= brain_policy.BIG_SWARM_N:
            return a
        cards = None
        if getattr(brain_policy, "SWARM_RULES_CARD", False) and a.get("action") == "play" and \
                brain_policy._swarm_seen(state, ex.kb, ex._policy_mem) >= brain_policy.BIG_SWARM_N:
            cards = {a.get("card")}
        p = big if big is not None else brain_policy.pick_forced(state, ex.kb, memory=ex._policy_mem, cards=cards)
        if p is None or p.get("slot") is None:
            return a
        win = state.get("window") or {"left": 0, "top": 0, "width": advise.REF_W, "height": advise.REF_H}
        tx, ty = float(p["x"]), float(p["y"])
        out = {"action": "play", "slot": p["slot"], "card": p.get("card"), "cost": p.get("cost"), "lane": "left" if tx < advise.CENTER_X else "right",
               "from_frame": advise.to_frame(advise.SLOT_CENTERS_X[p["slot"]], advise.SLOT_Y, win, 1.0),
               "to_frame": advise.to_frame(tx, ty, win, 1.0), "to_ref": [round(tx), round(ty)], "rule": "hybrid",
               "why": f"hybrid: rules say play ({a.get('card')}); AI: {p.get('card')} at {p.get('spot')} score {p.get('score')}"}
        out["plan"] = [dict(out)]
        try:
            with POLICY_LOG.open("a", encoding="utf-8") as f:
                f.write(json.dumps({"wall": time.time(), "t": state.get("t"), "match": state.get("match"), "elixir": state.get("elixir"),
                                    "out": _brief(out)}, default=str) + "\n")
        except OSError:
            pass
        return out
    except Exception as exc:            # noqa: BLE001
        try:
            ex.log({"event": "policy_error", "error": repr(exc)})
        except Exception:               # noqa: BLE001
            pass
        return a


def _ai(ex, state: dict) -> dict:
    """"ai" (2026-12-13): the full AI. brain_q's value network decides WHEN (wait or play), WHICH card and, through the learned
    placement, WHERE; no rules. Trained by self-play outcomes (tools/train_q.py). An error here waits (and is logged); advise is
    imported only for the screen geometry helpers."""
    import advise
    try:
        import brain_q
        if getattr(ex, "_policy_match", None) != state.get("match") or not hasattr(ex, "_policy_mem"):
            ex._policy_match, ex._policy_mem = state.get("match"), {}
        d = brain_q.decide(state, ex.kb, ex._policy_mem)
        p = d["play"]
        if p is None or p.get("slot") is None:
            return {"action": "wait", "why": "ai: wait (q %.2f, %d options)" % (d["q"], d["n"]), "rule": "ai"}
        win = state.get("window") or {"left": 0, "top": 0, "width": advise.REF_W, "height": advise.REF_H}
        tx, ty = float(p["x"]), float(p["y"])
        out = {"action": "play", "slot": p["slot"], "card": p.get("card"), "cost": p.get("cost"), "lane": "left" if tx < advise.CENTER_X else "right",
               "from_frame": advise.to_frame(advise.SLOT_CENTERS_X[p["slot"]], advise.SLOT_Y, win, 1.0),
               "to_frame": advise.to_frame(tx, ty, win, 1.0), "to_ref": [round(tx), round(ty)], "rule": "ai",
               "why": "ai: %s at %s (q %.2f)" % (p.get("card"), p.get("spot"), d["q"])}
        out["plan"] = [dict(out)]
        try:
            with POLICY_LOG.open("a", encoding="utf-8") as f:
                f.write(json.dumps({"wall": time.time(), "t": state.get("t"), "match": state.get("match"), "elixir": state.get("elixir"),
                                    "out": _brief(out)}, default=str) + "\n")
        except OSError:
            pass
        return out
    except Exception as exc:            # noqa: BLE001
        try:
            ex.log({"event": "ai_error", "error": repr(exc)})
        except Exception:               # noqa: BLE001
            pass
        return {"action": "wait", "why": "ai error: %r" % (exc,), "rule": "ai"}


def decide(ex, state: dict) -> dict:
    """What play.py's Executor calls instead of advise.advise(state, kb, 1.0, memory)."""
    eng = engine()
    if eng == "ai":
        return _ai(ex, state)
    if eng == "hybrid":
        return _hybrid(ex, state)
    if eng == "policy":
        return _policy(ex, state)
    if eng == "policy_ab":
        return _policy(ex, state, ab=True)
    if eng == "ab":
        eng = _ab_engine(ex, state)
    if eng == "planner":
        now = time.monotonic()
        if now - getattr(ex, "_planner_t", -1e9) < PLANNER_EVERY_S:
            last = getattr(ex, "_planner_last", None)
            return last if (last and last.get("action") == "wait") else {"action": "wait", "why": "planner: between decisions"}
        ex._planner_t = now
        try:
            import planner
            out = planner.plan(state, ex.kb, 1.0, _pmem(ex))
        except Exception as exc:        # noqa: BLE001
            out = {"action": "wait", "planner_error": repr(exc)}
        if out.get("planner_error"):
            try:
                ex.log({"event": "planner_error", "error": out["planner_error"]})
            except Exception:           # noqa: BLE001
                pass
            return advise.advise(state, ex.kb, 1.0, ex.memory)
        ex._planner_last = out
        return out
    out = advise.advise(state, ex.kb, 1.0, ex.memory)
    if eng == "shadow":
        ex._shadow = (state, out)
    return out


def after_tick(ex) -> None:
    """Shadow mode: run the planner on the last advised state (after play.py has dragged) and log both choices."""
    pend = getattr(ex, "_shadow", None)
    if pend is None:
        return
    ex._shadow = None
    now = time.monotonic()
    if now - getattr(ex, "_shadow_t", -1e9) < PLANNER_EVERY_S:
        return
    ex._shadow_t = now
    state, adv = pend
    try:
        import planner
        t0 = time.perf_counter()
        pout = planner.plan(dict(state), ex.kb, 1.0, _pmem(ex))
        ms = round((time.perf_counter() - t0) * 1000, 1)
        meta = pout.get("planner") or {}
        rec = {"wall": time.time(), "t": state.get("t"), "match": state.get("match"), "elixir": state.get("elixir"),
               "opp_elixir": (state.get("opponent") or {}).get("elixir_est"), "advise": _brief(adv), "planner": _brief(pout), "ms": ms,
               "top": meta.get("top"), "perception": meta.get("perception"), "error": pout.get("planner_error")}
        with SHADOW_LOG.open("a", encoding="utf-8") as f:
            f.write(json.dumps(rec, default=str) + "\n")
    except Exception as exc:            # noqa: BLE001 - shadow logging must never disturb the executor
        try:
            ex.log({"event": "planner_shadow_error", "error": repr(exc)})
        except Exception:               # noqa: BLE001
            pass
