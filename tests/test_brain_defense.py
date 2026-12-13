"""brain_defense: features, the numpy fit, score / rank_answers on a synthetic state, and the shipped weights (data/brain/defense.npz)."""
import json
from pathlib import Path

import numpy as np
import pytest

import brain_defense as bdf

ROOT = Path(__file__).resolve().parent.parent
KB = json.loads((ROOT / "cards.json").read_text(encoding="utf-8"))


def _state(enemy, hand=("Cannon", "Knight", "Musketeer", "Arrows"), elixir=7.0):
    return {"t": 60.0, "elixir": elixir, "opp_elixir": 4.0, "towers": {"your_left": 1.0, "your_right": 1.0},
            "enemy_units": [{"x": 170.0, "y": 420.0, "type": t, "track_id": k} for k, t in enumerate(enemy)],
            "friendly_units": [], "hand": [{"slot": k, "card": c, "state": "card"} for k, c in enumerate(hand)]}


def test_feature_shapes_and_none():
    push = [{"x": 170.0, "y": 420.0, "type": "Mini P.E.K.K.A", "air": False}]
    x = bdf.features(push, [], {}, "left", 60.0, 7.0, 4.0, 0.0, None, KB)
    assert x.shape == (bdf.N_FEATS,) and np.isfinite(x).all()
    assert x[bdf.N_BOARD] == 1.0                                   # the "none" flag
    y = bdf.features(push, [], {}, "left", 60.0, 7.0, 4.0, 0.0, {"card": "Knight", "x": 170.0, "y": 480.0, "dt": 0.5}, KB)
    assert y[bdf.N_BOARD] == 0.0 and np.allclose(x[:bdf.N_BOARD], y[:bdf.N_BOARD])


def test_unknown_names_generalise():
    push = [{"x": 170.0, "y": 420.0, "type": "Not A Card", "air": False}, {"x": 170.0, "y": 420.0, "type": None, "air": True}]
    x = bdf.features(push, [], {}, "left", 10.0, None, None, 0.0, {"card": "Also Not A Card", "x": 170, "y": 480}, KB)
    assert np.isfinite(x).all()


def test_air_unit_flags_ground_only_answer():
    push = [{"x": 170.0, "y": 420.0, "type": "Minions", "air": True}]
    a = bdf.answer_features(push, {"card": "Knight", "x": 170, "y": 480}, "left", 7.0, KB)
    b = bdf.answer_features(push, {"card": "Musketeer", "x": 170, "y": 480}, "left", 7.0, KB)
    i = bdf.FEAT_NAMES.index("air_ok") - bdf.N_BOARD
    assert a[i] == 0.0 and b[i] == 1.0


def test_placement_categories():
    assert bdf.placement_of("Knight", 170, 500, KB) == "front"
    assert bdf.placement_of("Cannon", 258, 467, KB) == "centre"
    assert bdf.placement_of("Knight", 170, 420, KB) == "bridge"
    assert bdf.placement_of("Arrows", 170, 420, KB) == "spell"
    assert bdf.placement_of(None, None, None, KB) == "none"


def test_fit_recovers_a_signal():
    rng = np.random.default_rng(0)
    X = rng.normal(size=(600, bdf.N_FEATS))
    X[:, 0] = 1.0
    Y = np.stack([0.5 * X[:, 3] + 0.3 * (X[:, 7] > 0.5), -0.2 * X[:, 5]], 1) + rng.normal(scale=0.05, size=(600, 2))
    m = bdf.Model(bdf.fit(X, Y, lam=1.0, n_stumps=20))
    p = m.predict(X)
    assert np.corrcoef(p[:, 0], Y[:, 0])[0, 1] > 0.95 and np.corrcoef(p[:, 1], Y[:, 1])[0, 1] > 0.9


def test_score_and_rank_with_toy_model():
    rng = np.random.default_rng(1)
    X = rng.normal(size=(200, bdf.N_FEATS))
    m = bdf.Model(bdf.fit(X, np.stack([X[:, 1], X[:, 2]], 1), n_stumps=0))
    st = _state(["Mini P.E.K.K.A"])
    s = bdf.score(st, KB, {"card": "Knight", "x": 170.0, "y": 480.0}, model=m)
    assert s and s["lane"] == "left" and s["placement"] == "front"
    r = bdf.rank_answers(st, KB, model=m)
    assert r and r == sorted(r, key=lambda o: o["value"])
    assert any(o["card"] is None for o in r)                       # holding is a candidate
    assert {o["placement"] for o in r if o["card"] == "Arrows"} == {"spell"}
    assert {o["placement"] for o in r if o["card"] == "Knight"} == {"front", "centre"}
    assert bdf.rank_answers(_state([]), KB, model=m) == []         # no push, nothing to rank
    assert all(o["card"] != "Musketeer" for o in bdf.rank_answers(_state(["Knight"], elixir=3.5), KB, model=m))


@pytest.mark.skipif(not bdf.WEIGHTS.exists(), reason="no trained weights")
def test_shipped_weights_load_and_score():
    m = bdf.load()
    assert m is not None
    st = _state(["Mini P.E.K.K.A"])
    r = bdf.rank_answers(st, KB)
    assert r and all(np.isfinite(o["dmg"]) and o["dmg"] >= 0 for o in r)
