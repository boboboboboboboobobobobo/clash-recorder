"""Tests for brain_push (saved weights / synthetic states only; nothing touches the game)."""
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

import brain_push as bp  # noqa: E402
import brain_push_data as bpd  # noqa: E402

KB = json.loads((ROOT / "cards.json").read_text(encoding="utf-8"))


def _state(elixir=9.0, enemy_left=1.0):
    return {"elixir": elixir, "opp_elixir": 4.0, "game_t": 60.0,
            "towers": {"your_left": 1.0, "your_right": 1.0, "enemy_left": enemy_left, "enemy_right": 1.0},
            "enemy_units": [{"x": 170.0, "y": 300.0, "type": "Knight"}], "friendly_units": [],
            "hand": [{"slot": 0, "card": "Giant"}, {"slot": 1, "card": "Musketeer"}, {"slot": 2, "card": "Arrows"},
                     {"slot": 3, "card": "Knight"}]}


def test_wc():
    assert bp.is_wc("Giant", KB) and bp.is_wc("Battle Ram", KB)
    assert not bp.is_wc("Knight", KB) and not bp.is_wc("Arrows", KB) and not bp.is_wc(None, KB)


def test_features_shape_and_hold_block():
    fr = bp.state_frame(_state())
    h = bp.features(fr, None, KB)
    p = bp.features(fr, {"card": "Giant", "x": 170.0, "y": 520.0, "support": "Musketeer"}, KB)
    assert h.shape == p.shape == (bp.N_FEATS,)
    assert np.all(h[bp.N_BOARD:] == 0) and p[bp.N_BOARD] == 1.0
    assert np.allclose(h[:bp.N_BOARD], p[:bp.N_BOARD])
    assert np.all(np.isfinite(p))


def test_score_structure():
    s = bp.score(_state(), KB)
    if s is None:                       # no weights yet
        return
    assert set(s["hold"]) == {"net", "taken", "win"}
    assert s["push"] and all(o["card"] == "Giant" for o in s["push"])
    assert {o["lane"] for o in s["push"]} == {"left", "right"}
    assert any(o["support"] == "Musketeer" for o in s["push"]) and any(o["support"] is None for o in s["push"])
    assert s["best"]["d_net"] == max(o["d_net"] for o in s["push"])
    assert all(0.0 <= o["win"] <= 1.0 for o in s["push"])


def test_score_unaffordable():
    s = bp.score(_state(elixir=3.0), KB)
    if s is None:
        return
    assert s["push"] == [] and s["best"] is None


def test_labels_rev_and_missing():
    k = len((3, 6, 9, 12, 15, 20, 25, 30))
    row = lambda v: [v] * k
    lab = {"dmg": {"your_left": row(100.0), "your_right": row(0.0), "enemy_left": row(500.0), "enemy_right": row(300.0)},
           "rev": {"enemy_right": True}}
    lb = bpd.labels(lab)
    assert lb == {"dealt": 500.0, "taken": 100.0, "net": 400.0}
    lab["dmg"]["your_right"] = row(None)
    assert bpd.labels(lab) is None


def test_weights_file():
    z = np.load(ROOT / "data" / "brain" / "push.npz")
    assert int(z["n_feats"]) == bp.N_FEATS and int(z["version"]) == bp.VERSION
    assert z["w"].shape == (bp.N_FEATS, 3)
