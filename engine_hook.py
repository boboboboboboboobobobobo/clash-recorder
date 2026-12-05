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
VALID = ("advise", "planner", "shadow", "ab")     # "ab": alternate planner / advise per match (live comparison)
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


def decide(ex, state: dict) -> dict:
    """What play.py's Executor calls instead of advise.advise(state, kb, 1.0, memory)."""
    eng = engine()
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
