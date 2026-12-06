"""The trained play scorer at run time: board + candidate play -> predicted tower damage dealt / taken and a win chance.

Weights come from tools/train_brain.py (data/brain/weights.npz, a few tens of KB). Shadow use only for now: play.py logs the score of
each play next to the score of holding, so the numbers can be checked against what really happened before they are allowed to decide.
"""
from __future__ import annotations

from pathlib import Path
from typing import Optional

import numpy as np

import brain_feats as bf

WEIGHTS = Path(__file__).resolve().parent / "data" / "brain" / "weights.npz"
_NET: dict = {}


def load(path: Path = WEIGHTS) -> Optional[dict]:
    key = str(path)
    if key not in _NET:
        try:
            d = np.load(path, allow_pickle=False)
            layers = []
            while "w%d" % len(layers) in d.files:
                layers.append((d["w%d" % len(layers)], d["b%d" % len(layers)]))
            ok = layers and int(d["n_feats"]) == bf.N_FEATS
            _NET[key] = {"mu": d["mu"], "sd": d["sd"], "layers": layers} if ok else None
        except (OSError, ValueError, KeyError):
            _NET[key] = None
    return _NET[key]


def score(state: dict, play: Optional[dict], kb: Optional[dict] = None, path: Path = WEIGHTS) -> Optional[dict]:
    """play: {"card", "cost", "x", "y"} in reference px, or None for holding. None when no weights are there."""
    net = load(path)
    if net is None:
        return None
    x = (bf.features(bf.frame_from_state(state), play, kb) - net["mu"]) / net["sd"]
    for i, (w, b) in enumerate(net["layers"]):
        x = x @ w + b
        if i < len(net["layers"]) - 1:
            x = np.maximum(x, 0.0)
    return {"dealt": round(float(x[0]), 3), "taken": round(float(x[1]), 3), "win": round(float(1.0 / (1.0 + np.exp(-x[2]))), 3)}
