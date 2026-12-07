"""The trained scorer (brain.py) and the try-another-play mode of the executor (play.py)."""
import json
from pathlib import Path

import numpy as np

import brain
import brain_feats as bf
import play
from clash_recorder import tiles

play.tiles_centre = lambda: float(tiles.CENTRE_X)

ROOT = Path(__file__).resolve().parent.parent
KB = json.loads((ROOT / "cards.json").read_text(encoding="utf-8"))
WIN = {"left": 0, "top": 0, "width": 524, "height": 868}


def _state(enemy_y=None, loss=0.0):
    hand = [{"card": c, "cost": KB["cards"][c]["cost"]} for c in ("Knight", "Musketeer", "Fireball", "Valkyrie")]
    units = [{"x": 150.0, "y": enemy_y, "type": "Giant"}] if enemy_y is not None else []
    return {"elixir": 9.0, "t": 40.0, "hand": hand, "enemy_units": units, "friendly_units": [], "towers": {},
            "hp_loss_rate": {"your_left": loss, "your_right": 0.0}}


def _plan():
    return [{"slot": 0, "card": "Knight", "cost": 3, "to_ref": [150.0, 520.0], "from_frame": (100.0, 800.0), "to_frame": (150.0, 520.0),
             "why": "test", "lane": "left"}]


def _ex(p):
    ex = play.Executor(KB, None, "auto", True, lambda rec: None, lambda: 1)
    ex.explore_p = p
    return ex


def test_features_have_the_declared_length_and_are_finite():
    fr = bf.frame_from_state(_state(enemy_y=450.0))
    for pl in (None, {"card": "Knight", "cost": 3, "x": 150.0, "y": 520.0}, {"card": "No Such Card", "cost": None, "x": 400.0, "y": 300.0}):
        v = bf.features(fr, pl, KB)
        assert v.shape == (bf.N_FEATS,) and np.isfinite(v).all()


def test_score_is_finite_when_weights_exist_and_none_without():
    assert brain.score(_state(), None, KB, path=ROOT / "no_such_weights.npz") is None
    s = brain.score(_state(enemy_y=450.0), {"card": "Knight", "cost": 3, "x": 150.0, "y": 520.0}, KB)
    if s is not None:
        assert all(np.isfinite(v) for v in s.values()) and 0.0 <= s["win"] <= 1.0


def test_off_by_default_the_plan_is_untouched():
    ex = play.Executor(KB, None, "auto", True, lambda rec: None, lambda: 1)
    plan = _plan()
    assert ex.explore_p == 0.0 and ex._explore(_state(), plan, WIN, 0.0) is plan


def test_on_a_quiet_board_it_tries_another_troop_or_the_other_lane_never_a_spell():
    seen = set()
    for seed in range(40):
        ex = _ex(1.0)
        ex.rng.seed(seed)
        out = ex._explore(_state(), _plan(), WIN, 0.0)
        assert len(out) == 1 and out[0].get("explore") in ("card", "lane")
        seen.add(out[0]["explore"])
        if out[0]["explore"] == "card":
            assert out[0]["card"] in ("Musketeer", "Valkyrie") and out[0]["to_ref"] == [150.0, 520.0]
        else:
            assert out[0]["card"] == "Knight" and abs(out[0]["to_ref"][0] - (2 * play.tiles_centre() - 150.0)) < 0.01 and out[0]["to_ref"][1] == 520.0 and out[0]["lane"] == "right"
    assert seen == {"card", "lane"}


def test_never_when_they_are_coming_a_tower_is_losing_hp_or_late_in_the_match():
    for st in (_state(enemy_y=420.0), _state(enemy_y=120.0), _state(loss=30.0), {**_state(), "t": 160.0}, {**_state(), "t": 10.0}):
        plan = _plan()
        assert _ex(1.0)._explore(st, plan, WIN, 0.0) is plan
    spell = [{**_plan()[0], "card": "Fireball", "slot": 2}]
    assert _ex(1.0)._explore(_state(), spell, WIN, 0.0) is spell
