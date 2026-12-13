"""The trained play scorer at run time: board + candidate play -> predicted tower damage dealt / taken and a win chance.

Weights come from tools/train_brain.py (data/brain/weights.npz, a few tens of KB). Shadow use only for now: play.py logs the score of
each play next to the score of holding and the scorer's own top options (rank()), so the numbers can be checked against what really
happened before they are allowed to decide.

    brain.score(state, play, kb)     -> {"dealt", "taken", "win"} or None
    brain.rank(state, kb)            -> every option of brain_options.options() scored, best first (value = dealt - taken)
    brain.pick(state, kb, play)      -> the option that WOULD replace the advisor's play, or None. Off unless BRAIN_PICK is True or the file
                                        state/brain_pick exists, and even then only on a quiet board with a margin of PICK_MARGIN. play.py
                                        does not call it to play anything; it only logs what it would have done.
    brain.compare(state, kb, base, alts) -> predicted advantage of each alt over base, mean and spread over the seed ensemble
                                        (weights.npz + weights_s*.npz); the executor's explore mode picks its alternative with it.
"""
from __future__ import annotations

import math
from pathlib import Path
from typing import Optional

import numpy as np

import brain_feats as bf

ROOT = Path(__file__).resolve().parent
WEIGHTS = ROOT / "data" / "brain" / "weights.npz"
PICK_FILE = ROOT / "state" / "brain_pick"
BRAIN_PICK = False             # OFF. See pick(): what would justify turning it on is in the 2026-12-07 report / tools/brain_experiments.py
PICK_MARGIN = 0.15             # thousands of hp of predicted net damage over the advisor's own play (about one Arrows on a tower)
try:                           # the executor's explore mode uses the same line for "something of theirs is on the way"
    from play import EXPLORE_CLEAR_Y as QUIET_Y
except Exception:              # noqa: BLE001
    QUIET_Y = 300.0
_NET: dict = {}


def load(path: Path = WEIGHTS) -> Optional[dict]:
    """The network, or None when the file is missing or was trained on a different feature layout (n_feats / version mismatch)."""
    key = str(path)
    if key not in _NET:
        try:
            d = np.load(path, allow_pickle=False)
            layers = []
            while "w%d" % len(layers) in d.files:
                layers.append((d["w%d" % len(layers)], d["b%d" % len(layers)]))
            ver = int(d["version"]) if "version" in d.files else 1
            ok = bool(layers) and int(d["n_feats"]) == bf.N_FEATS and ver == bf.VERSION and layers[0][0].shape[0] == bf.N_FEATS
            _NET[key] = {"mu": d["mu"], "sd": d["sd"], "layers": layers} if ok else None
        except (OSError, ValueError, KeyError):
            _NET[key] = None
    return _NET[key]


def _forward(net: dict, X: np.ndarray) -> np.ndarray:
    x = (X - net["mu"]) / net["sd"]
    for i, (w, b) in enumerate(net["layers"]):
        x = x @ w + b
        if i < len(net["layers"]) - 1:
            x = np.maximum(x, 0.0)
    return x


def _out(row: np.ndarray) -> dict:
    return {"dealt": round(float(row[0]), 3), "taken": round(float(row[1]), 3), "win": round(float(1.0 / (1.0 + np.exp(-row[2]))), 3)}


def score(state: dict, play: Optional[dict], kb: Optional[dict] = None, path: Path = WEIGHTS) -> Optional[dict]:
    """play: {"card", "cost", "x", "y"} in reference px, or None for holding. None when no weights are there."""
    net = load(path)
    if net is None:
        return None
    return _out(_forward(net, bf.features(bf.frame_from_state(state), play, kb)[None, :])[0])


def rank(state: dict, kb: Optional[dict] = None, path: Path = WEIGHTS, extra: Optional[list] = None) -> list:
    """Every option (brain_options.options) scored on one board, best first: [{"play": option|None, "dealt", "taken", "win", "value"}].
    `extra`: more plays to score on the same board (play.py passes the advisor's own play); they are flagged "extra": True. [] without weights."""
    net = load(path)
    if net is None:
        return []
    import brain_options
    frame = bf.frame_from_state(state)
    board = bf.board(frame, kb)
    hand = [dict(h, slot=h.get("slot", i)) for i, h in enumerate(state.get("hand") or [])
            if isinstance(h, dict) and h.get("state", "card") == "card"]
    opts = brain_options.options_frame(frame, kb, hand)
    n_opt = len(opts)
    opts = opts + list(extra or [])
    X = np.stack([bf.features(frame, o, kb, board) for o in opts])
    Y = _forward(net, X)
    out = []
    for i, (o, y) in enumerate(zip(opts, Y)):
        r = _out(y)
        r["value"] = round(r["dealt"] - r["taken"], 3)
        r["play"] = o
        if i >= n_opt:
            r["extra"] = True
        out.append(r)
    out.sort(key=lambda r: -r["value"])
    return out


def ensemble_paths(path: Path = WEIGHTS) -> list:
    """The shipped weights plus the extra-seed copies tools/train_brain.py writes next to them (weights_s1.npz, ...)."""
    return [path] + sorted(path.parent.glob(path.stem + "_s*.npz"))


def compare(state: dict, kb: Optional[dict], base: dict, alts: list, paths: Optional[list] = None) -> list:
    """For each play in `alts`, the predicted advantage over `base` (value = dealt - taken, thousands of hp) on this board, by every net of
    the ensemble: [{"adv": mean, "unc": spread across nets, "n": nets}]. [] when no usable weights. Used by the executor's explore mode to
    try the alternatives the scorer is least sure about or disagrees most with the advisor on."""
    nets = [n for n in (load(p) for p in (paths or ensemble_paths())) if n is not None]
    if not nets or not alts:
        return []
    frame = bf.frame_from_state(state)
    board = bf.board(frame, kb)
    X = np.stack([bf.features(frame, o, kb, board) for o in [base] + list(alts)])
    V = np.stack([(lambda y: y[:, 0] - y[:, 1])(_forward(n, X)) for n in nets])       # (nets, 1 + alts)
    A = V[:, 1:] - V[:, :1]
    return [{"adv": round(float(A[:, i].mean()), 3), "unc": round(float(A[:, i].std()), 3), "n": len(nets)} for i in range(A.shape[1])]


def quiet(state: dict) -> bool:
    """Nothing of theirs on the way and no tower of ours losing hp (the same notion of 'quiet' as the executor's explore mode)."""
    if any(isinstance(u, dict) and isinstance(u.get("y"), (int, float)) and u["y"] >= QUIET_Y for u in state.get("enemy_units") or []):
        return False
    return not any((v or 0) > 0 for k, v in (state.get("hp_loss_rate") or {}).items() if str(k).startswith("your"))


def pick_enabled() -> bool:
    return BRAIN_PICK or PICK_FILE.exists()


def pick(state: dict, kb: Optional[dict], play: Optional[dict], ranked: Optional[list] = None, force: bool = False) -> Optional[dict]:
    """The option that would replace the advisor's `play` ({"card", "cost", "x", "y"}): only when switched on (or force=True, for the shadow
    log), on a quiet board, when the best option is a play (never a hold) and beats the advisor's play by PICK_MARGIN. Else None."""
    if not (force or pick_enabled()) or play is None or not quiet(state):
        return None
    ranked = ranked if ranked is not None else rank(state, kb, extra=[play])
    mine = [r for r in ranked if r.get("extra")]
    best = next((r for r in ranked if not r.get("extra")), None)
    if not mine or best is None or best["play"] is None:
        return None
    if best["value"] - mine[0]["value"] < PICK_MARGIN:
        return None
    b = best["play"]
    if b.get("card") == play.get("card") and math.hypot(b["x"] - float(play.get("x") or 0), b["y"] - float(play.get("y") or 0)) < bf.TILE_PX:
        return None
    return {**b, "margin": round(best["value"] - mine[0]["value"], 3)}
