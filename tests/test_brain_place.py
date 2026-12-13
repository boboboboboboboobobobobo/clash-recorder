import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import adv_place as ap  # noqa: E402
import brain_place as bp  # noqa: E402
from clash_recorder import tiles as T  # noqa: E402

STATE = {"enemy_units": [{"x": 420.0, "y": 420.0, "type": "Mini P.E.K.K.A", "air": False}], "friendly_units": [],
         "towers": {"your_left": 1.0, "your_right": 1.0}, "elixir": 7.0, "opp_elixir": 3.0, "t": 30.0}


def test_kinds():
    assert bp.kind("Knight") == "melee"
    assert bp.kind("Musketeer") == "ranged"
    assert bp.kind("Cannon") == "building"
    assert bp.kind("Arrows") == "spell"


def test_feature_shape_and_relative():
    push = STATE["enemy_units"]
    ac, ar = T.ref_to_tile(420.0, 420.0)
    v_level = bp.place_features(push, [], "right", "Knight", ac, ar)
    v_behind = bp.place_features(push, [], "right", "Knight", ac, ar + 2)
    assert v_level.shape == (bp.N_PLACE,)
    assert v_level[bp.PLACE_NAMES.index("m_level_front")] == 1.0
    assert v_behind[bp.PLACE_NAMES.index("m_behind_1_3")] == 1.0


def test_no_push_or_spell_gives_none():
    m = bp.Model(bp.fit(np.random.default_rng(0).normal(size=(80, bp.N_FEATS)), np.zeros((80, 2)), n_stumps=2, min_leaf=10))
    assert bp.score({"enemy_units": []}, None, "Knight", 8, 22, lane="right", model=m) is None
    assert bp.best_spot(STATE, None, "Arrows", model=m) is None


def test_best_spot_is_legal_candidate():
    m = bp.load()
    if m is None:
        return
    r = bp.best_spot(STATE, None, "Knight")
    assert r is not None
    assert ap.legal((r[0], r[1]))
    s = bp.score(STATE, None, "Knight", r[0], r[1])
    assert s is not None and s["dmg"] >= 0.0
