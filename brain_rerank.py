"""Outcome-trained reranker for the hybrid engine (2026-12-12).

The hybrid lets the rules decide WHEN to play and brain_policy (imitation net + 9 s sim + learned placement) decide WHICH card and WHERE.
This module adds a learned correction to brain_policy's score of each candidate play: score' = score + SCALE * w . phi(state, play).
w is trained by tools/train_rerank.py from self-play outcomes (tools/selfplay.py engine 'hybx'): every executed play is rewarded with
the tower damage difference in the REWARD_S seconds after it plus a share of the match result, so the AI learns what actually wins,
not what the recorded games did.

phi: card x zone one-hots (the deck's cards x own back / own front / bridge / enemy half), spell hits near the target, threat on our
half, the play answering the biggest threat (same lane, our half), elixir after the play, the play lane's enemy tower hp, match time.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Optional

import numpy as np

import brain_feats as bf

ROOT = Path(__file__).resolve().parent
WEIGHTS = ROOT / "data" / "brain" / "rerank.json"
DECK = ["P.E.K.K.A", "Mini P.E.K.K.A", "Knight", "Valkyrie", "Battle Ram", "Cannon", "Arrows", "Skeleton Dragons"]
ZONES = 4
CENTRE_X = 290.0
N_PHI = len(DECK) * ZONES + 8 + len(DECK) * 3 + ZONES + 3
SCALE = 1.0
_W = {"mtime": None, "w": None, "scale": SCALE}


def zone(y: float) -> int:
    if y >= 545.0:
        return 0          # own back (behind the princess towers)
    if y >= 440.0:
        return 1          # own front
    if y >= 380.0:
        return 2          # bridge
    return 3              # enemy half


def phi(state: dict, play: dict, kb: Optional[dict]) -> np.ndarray:
    v = np.zeros(N_PHI, np.float32)
    card = play.get("card")
    x, y = float(play.get("x") or 0.0), float(play.get("y") or 0.0)
    if card in DECK:
        v[DECK.index(card) * ZONES + zone(y)] = 1.0
    k = len(DECK) * ZONES
    enemies = [u for u in state.get("enemy_units") or [] if isinstance(u.get("x"), (int, float)) and isinstance(u.get("y"), (int, float))]
    is_spell = bf.card_info(card, kb)["kind"] == "spell"
    if is_spell:
        v[k] = sum(1 for u in enemies if ((u["x"] - x) ** 2 + (u["y"] - y) ** 2) ** 0.5 <= 110.0) / 5.0
    threat = [(u, float(bf.unit_value(u.get("type"), kb) or 1.0)) for u in enemies if u["y"] >= 360.0]
    tv = sum(t for _, t in threat)
    v[k + 1] = tv / 10.0
    if threat:
        big = max(threat, key=lambda q: q[1])[0]
        same_lane = (big["x"] < CENTRE_X) == (x < CENTRE_X)
        v[k + 2] = float(same_lane and y >= 380.0)
        v[k + 3] = float(not same_lane and y < 440.0)          # going the other way while they push
    el = float(state.get("elixir") or 0.0)
    v[k + 4] = (el - float(play.get("cost") or bf.card_info(card, kb)["cost"] or 0.0)) / 10.0
    tw = state.get("towers") or {}
    side = "enemy_left" if x < CENTRE_X else "enemy_right"
    r = tw.get(side)
    v[k + 5] = float(r) if isinstance(r, (int, float)) and y < 440.0 else 0.0
    v[k + 6] = min(1.0, float(state.get("t") or 0.0) / 180.0)
    # v2 (2026-12-12 round 3): card x (enemies near the target / 5), card x threat present, card x swarm on our half; zone x threat;
    # opponent elixir estimate, our elixir lead, swarm units on our half
    k2 = k + 8
    near = sum(1 for u in enemies if ((u["x"] - x) ** 2 + (u["y"] - y) ** 2) ** 0.5 <= 150.0) / 5.0
    swarm = sum(1 for u, val in threat if val <= 1.0) / 5.0
    if card in DECK:
        i = DECK.index(card)
        v[k2 + i] = near
        v[k2 + len(DECK) + i] = float(tv >= 3.0)
        v[k2 + 2 * len(DECK) + i] = swarm
    k3 = k2 + 3 * len(DECK)
    v[k3 + zone(y)] = tv / 10.0
    opp = (state.get("opponent") or {}).get("elixir_est")
    opp = float(opp) if isinstance(opp, (int, float)) else 5.0
    v[k3 + ZONES] = opp / 10.0
    v[k3 + ZONES + 1] = (el - opp) / 10.0
    v[k3 + ZONES + 2] = swarm
    v[k + 7] = 1.0
    return v


def load(path: Path = WEIGHTS) -> Optional[dict]:
    try:
        m = path.stat().st_mtime
    except OSError:
        return None
    if _W["mtime"] != m:
        d = json.loads(path.read_text(encoding="utf-8"))
        if len(d.get("w") or []) != N_PHI:
            return None
        _W.update(mtime=m, w=np.array(d["w"], np.float32), scale=float(d.get("scale", SCALE)))
    return _W


def adjust(rows: list, state: dict, kb: Optional[dict], path: Path = WEIGHTS, scale: Optional[float] = None) -> list:
    """rows (brain_policy.candidates_forced) with 'score' corrected by the learned weights; unchanged when there are none."""
    W = load(path)
    if W is None:
        return rows
    s = W["scale"] if scale is None else scale
    for x in rows:
        x["score0"] = x.get("score0", x["score"])
        x["score"] = x["score0"] + s * float(W["w"] @ phi(state, x["play"], kb))
    return rows
