"""brain_spell: landing features (typed / untyped, hp_conf), save / load, score on a synthetic state, the shipped weights (data/brain/spell.npz)."""
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tools")]
import brain_defense as bdf  # noqa: E402
import brain_spell as bs  # noqa: E402
import train_brain_spell as T  # noqa: E402

STILL = lambda u, s: (u["x"], u["y"])                      # noqa: E731  no movement
I = {n: i for i, n in enumerate(bs.FEAT_NAMES)}


def state(units, towers=None):
    return {"enemy_units": units, "friendly_units": [], "towers": towers or {"your_left": 1.0, "your_right": 1.0}, "elixir": 6.0, "game_t": 60.0}


class TestFeatures(unittest.TestCase):
    def test_landing_counts_typed_untyped(self):
        us = [{"x": 170, "y": 450, "type": "Skeletons"}, {"x": 175, "y": 455, "type": None}, {"x": 420, "y": 450, "type": "Knight"}]
        f = bs.features(state(us), "Arrows", (170, 450), predict=STILL)
        self.assertEqual(f.shape, (bs.N_FEATS,))
        self.assertEqual(f[I["n_land"]], 2)
        self.assertEqual(f[I["n_typed"]], 1)
        self.assertEqual(f[I["n_untyped"]], 1)
        self.assertEqual(f[I["lane_n"]], 2)

    def test_prediction_moves_units_out(self):
        us = [{"x": 170, "y": 450, "type": "Goblins"}]
        away = lambda u, s: (u["x"] + 300, u["y"])          # noqa: E731
        self.assertEqual(bs.features(state(us), "Arrows", (170, 450), predict=away)[I["n_land"]], 0)
        self.assertEqual(bs.features(state(us), "Arrows", (170, 450), predict=away)[I["n_press"]], 1)

    def test_hp_conf(self):
        self.assertEqual(bs.hp_frac({"hp": 0.2, "hp_conf": 0.9}), 0.2)
        self.assertEqual(bs.hp_frac({"hp": 0.2, "hp_conf": 0.1}), 1.0)
        self.assertEqual(bs.hp_frac({}), 1.0)

    def test_auc(self):
        self.assertAlmostEqual(T.auc([1, 2, 3, 4], [0, 0, 1, 1]), 1.0)
        self.assertAlmostEqual(T.auc([1, 1, 1, 1], [0, 1, 0, 1]), 0.5)


class TestModel(unittest.TestCase):
    def test_save_load_score(self):
        rng = np.random.default_rng(0)
        X = rng.normal(size=(200, bs.N_FEATS))
        X[:, 0] = 1.0
        X[:, 2] = rng.integers(0, 6, 200)
        y = 0.4 * X[:, 2]
        rem = bdf.fit(X, np.c_[y, y], n_stumps=5, min_leaf=20)
        c = (rng.random(200) > 0.5).astype(float)
        tak = bdf.fit(bs.tak_x(X, c), np.c_[y, y], n_stumps=5, min_leaf=20)
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "s.npz"
            bs.save(p, rem, tak, {"threshold": -1.0})
            m = bs.load(p)
            self.assertIsNotNone(m)
            self.assertEqual(m.threshold, -1.0)
            us = [{"x": 170 + 5 * k, "y": 450, "type": "Skeletons"} for k in range(4)]
            s = bs.score(state(us), None, "Arrows", (175, 450), model=m, predict=STILL)
            self.assertEqual(s["n_land"], 4)
            self.assertIn("cast", s)
            self.assertIsNone(bs.score(state(us), None, "Zap", (175, 450), model=m, predict=STILL))
            empty = bs.score(state(us), None, "Arrows", (420, 200), model=m, predict=STILL)
            self.assertFalse(empty["cast"])              # never on an empty landing radius

    def test_shipped_weights(self):
        if not bs.WEIGHTS.exists():
            self.skipTest("no data/brain/spell.npz")
        m = bs.load()
        self.assertIsNotNone(m)
        us = [{"x": 170 + 6 * k, "y": 440, "type": "Minions", "hp": 1.0, "hp_conf": 0.9} for k in range(3)]
        s = bs.score(state(us), None, "Arrows", (176, 440), model=m, predict=STILL)
        self.assertGreaterEqual(s["removed"], 0.0)


if __name__ == "__main__":
    unittest.main()
