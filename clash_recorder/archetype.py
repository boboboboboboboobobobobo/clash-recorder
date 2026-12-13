"""Opponent deck archetype from the cards seen so far (data-driven, no side effects).

classify(cards_seen) -> {archetype, conf, key_cards, advice, scores, runner_up}
  archetype: name from data/strategy/archetypes.json, or "unknown" when evidence is too thin.
  conf: 0..1, top/(top+runner-up score) * (1 - exp(-top / evidence_k)).
  advice: keys of the advice entries whose conditions hold (see advice_for for the context flags).
advice_for(result, ctx) -> list of entries (key, do, text); ctx is an optional dict of live facts.

Hook (not wired in): in the advisor, once per tick, feed the set of named enemy_deploy cards from the opponent pool, call
classify(), and pass the result to advice_for(result, ctx) with ctx from the current state (enemy_tank_placed, our_elixir_below,
...). Map each entry's `do` onto the advisor's own plan types, or use it as a tie-breaker between candidate plays.
"""
from __future__ import annotations

import json
import math
from functools import lru_cache
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "data" / "strategy" / "archetypes.json"


@lru_cache(maxsize=1)
def load(path: str = str(DATA)) -> dict:
    with open(path, encoding="utf8") as f:
        return json.load(f)


def _norm(name) -> str:
    return " ".join(str(name).replace(".", "").lower().split())


@lru_cache(maxsize=1)
def _index():
    cfg = load()
    w = {_norm(c): v for c, v in cfg["weights"].items()}
    syn = [({_norm(c) for c in s["all"]}, s["arch"], s["bonus"]) for s in cfg["synergy"]]
    return w, syn


def classify(cards_seen, cfg: dict | None = None) -> dict:
    cfg = cfg or load()
    w, syn = _index()
    p = cfg["params"]
    seen = {_norm(c) for c in cards_seen if c}
    scores = {a: 0.0 for a in cfg["archetypes"]}
    contrib: dict[str, dict[str, float]] = {a: {} for a in scores}
    for c in seen:
        for a, v in w.get(c, {}).items():
            scores[a] += v
            contrib[a][c] = v
    for cs, a, b in syn:
        if cs <= seen:
            scores[a] += b
    ranked = sorted(scores.items(), key=lambda kv: -kv[1])
    top_a, top = ranked[0]
    second = ranked[1] if len(ranked) > 1 else (None, 0.0)
    total = sum(scores.values())
    if top < p["min_score"] or total <= 0:
        return {"archetype": "unknown", "conf": 0.0, "key_cards": [], "advice": [], "scores": scores, "runner_up": None}
    conf = (top / (top + second[1])) * (1.0 - math.exp(-top / p["evidence_k"]))
    key = [c for c, _ in sorted(contrib[top_a].items(), key=lambda kv: -kv[1])]
    disp = {_norm(c): c for c in cards_seen if c}
    res = {"archetype": top_a, "conf": round(conf, 3), "key_cards": [disp.get(c, c) for c in key],
           "scores": scores, "runner_up": second[0] if second[1] > 0 else None}
    res["advice"] = [e["key"] for e in advice_for(res, None, cards_seen, cfg)]
    return res


def _holds(when: dict, res: dict, ctx, seen_norm: set, min_conf_default: float) -> bool:
    if res["conf"] < when.get("min_conf", min_conf_default):
        return False
    if "any_seen" in when and not ({_norm(c) for c in when["any_seen"]} & seen_norm):
        return False
    if "all_seen" in when and not ({_norm(c) for c in when["all_seen"]} <= seen_norm):
        return False
    for k, v in (when.get("ctx") or {}).items():
        if ctx is None:
            return False  # a context condition cannot be checked without context: not listed in the plain classify() output
        have = ctx.get(k)
        if k.endswith("_below"):
            if have is None or not have < v:
                return False
        elif have != v:
            return False
    return True


def advice_for(res: dict, ctx: dict | None = None, cards_seen=(), cfg: dict | None = None) -> list[dict]:
    cfg = cfg or load()
    if res.get("archetype") in (None, "unknown"):
        return []
    seen = {_norm(c) for c in (cards_seen or res.get("key_cards", []))}
    out = []
    for e in cfg["advice"].get(res["archetype"], []):
        if _holds(e.get("when", {}), res, ctx, seen, cfg["params"]["min_conf"]):
            out.append({"key": e["key"], "do": e["do"], "text": e["text"]})
    return out
