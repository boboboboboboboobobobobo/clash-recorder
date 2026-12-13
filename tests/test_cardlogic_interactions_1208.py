"""cardlogic interactions API (2026-12-08): spell_kills / counter_score from the computed rows of data/cards_knowledge/interactions.json,
and the switches CL_IX_VETO / CL_IX_TIEBREAK / CL_IX_SPELL (off by default: no change)."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import cardlogic as cl  # noqa: E402


def U(t, hp=None, conf=None, x=200.0, y=500.0):
    u = {"type": t, "x": x, "y": y, "team": "enemy"}
    if hp is not None:
        u["hp"] = hp
    if conf is not None:
        u["hp_conf"] = conf
    return u


class Switches:
    def __init__(self, **kw):
        self.kw = kw

    def __enter__(self):
        self.old = {k: getattr(cl, k) for k in self.kw}
        for k, v in self.kw.items():
            setattr(cl, k, v)

    def __exit__(self, *a):
        for k, v in self.old.items():
            setattr(cl, k, v)


class TestSpellKills(unittest.TestCase):
    def test_defaults_off(self):
        self.assertFalse(cl.CL_IX_VETO or cl.CL_IX_TIEBREAK or cl.CL_IX_SPELL)

    def test_arrows_goblins_not_knight(self):
        r = cl.spell_kills("Arrows", [U("Goblins"), U("Knight")])
        self.assertEqual(r["killed"], ["Goblins"])
        self.assertEqual(r["survive"], ["Knight"])
        self.assertTrue(r["decided"])

    def test_hp_conf(self):
        self.assertFalse(cl.spell_unit_kill("Arrows", "Barbarians", 1.0))
        self.assertTrue(cl.spell_kills("Arrows", [U("Barbarians", 0.3, 0.9)])["killed"])
        self.assertFalse(cl.spell_kills("Arrows", [U("Barbarians", 0.3, 0.2)])["killed"])     # low confidence: full hp
        self.assertFalse(cl.spell_kills("Arrows", [U("Barbarians", 0.3)])["killed"])          # no confidence: full hp

    def test_unknown_and_air(self):
        r = cl.spell_kills("Arrows", [{"type": None, "x": 1, "y": 1}])
        self.assertEqual(r["unknown"], 1)
        self.assertFalse(r["decided"])
        self.assertEqual(cl.spell_kills("The Log", [U("Minions")])["killed"], [])              # Log cannot hit air: left out

    def test_fireball_archers(self):
        self.assertTrue(cl.spell_unit_kill("Fireball", "Archers"))
        self.assertFalse(cl.spell_unit_kill("Fireball", "Valkyrie"))


class TestCounterScore(unittest.TestCase):
    def test_splash_veto(self):
        s, why, veto = cl.counter_score("Skeletons", [U("Valkyrie")])
        self.assertEqual(s, float("-inf"))
        self.assertIn("Valkyrie", veto)

    def test_cannot_hit(self):
        self.assertIsNotNone(cl.counter_score("Knight", [U("Minions")])[2])

    def test_duel_and_free_hits(self):
        s, _, v = cl.counter_score("Mini P.E.K.K.A", [U("Knight")])
        self.assertIsNone(v)
        self.assertGreater(s, 0)
        s2, why2, _ = cl.counter_score("Archers", [U("Knight")])
        self.assertTrue(any("free volleys" in w for w in why2))
        self.assertGreater(s2, 0)

    def test_no_types(self):
        self.assertEqual(cl.counter_score("Knight", [{"type": None, "x": 1, "y": 1}]), (0.0, [], None))


class TestHooks(unittest.TestCase):
    def test_veto_in_rank_defenders(self):
        g = cl.analyse_group([U("Valkyrie")])
        av = {"Skeletons": 0, "Knight": 1}
        base = [c.card for c in cl.rank_defenders(av, g, "left")]
        with Switches(CL_IX_VETO=True):
            on = [c.card for c in cl.rank_defenders(av, g, "left")]
        self.assertNotIn("Skeletons", on)
        self.assertEqual([c for c in base if c != "Skeletons"], on)

    def test_off_identical(self):
        g = cl.analyse_group([U("Knight"), U("Archers"), U("Archers")])
        av = {"Mini P.E.K.K.A": 0, "Archers": 1, "Musketeer": 2, "Skeletons": 3}
        a = [(c.card, c.score) for c in cl.rank_defenders(av, g, "right")]
        with Switches(CL_IX_TIEBREAK=False, CL_IX_VETO=False):
            b = [(c.card, c.score) for c in cl.rank_defenders(av, g, "right")]
        self.assertEqual(a, b)

    def test_tiebreak_changes_score_only_by_weight(self):
        g = cl.analyse_group([U("Knight")])
        p = cl.profile("Mini P.E.K.K.A")
        s0, _ = cl.score_defender(p, g)
        with Switches(CL_IX_TIEBREAK=True):
            s1, why = cl.score_defender(p, g)
        self.assertAlmostEqual(s1 - s0, cl.CL_IX_WEIGHT * cl.counter_score("Mini P.E.K.K.A", g.units, g=g)[0])
        self.assertTrue(any("duel" in w for w in why))


class TestArrowsGate(unittest.TestCase):
    def test_off_by_default(self):
        self.assertFalse(cl.CL_IX_ARROWS)

    def test_empty_and_small(self):
        self.assertFalse(cl.arrows_ok([], 200, 500)[0])
        self.assertFalse(cl.arrows_ok([U("Goblins")] * 2, 200, 500)[0])
        self.assertFalse(cl.arrows_ok([U(None)] * 5, 200, 500)[0])          # untyped: low value
        self.assertFalse(cl.arrows_ok([U("Goblins", x=600, y=100)] * 4, 200, 500)[0])   # outside the radius

    def test_ranged_and_value(self):
        self.assertTrue(cl.arrows_ok([U("Archers"), U("Archers"), U("Musketeer")], 200, 500)[0])
        self.assertTrue(cl.arrows_ok([U("Minions")] * 3 + [U("Goblins")] * 3 + [U("Spear Goblins")] * 3, 200, 500)[0])

    def test_predict_used(self):
        far = lambda u, s: (900.0, 900.0)   # noqa: E731
        self.assertFalse(cl.arrows_ok([U("Archers")] * 3, 200, 500, predict=far)[0])

    def test_tower(self):
        self.assertTrue(cl.arrows_ok([], 0, 0, tower_hp=0.5)[0])
        self.assertFalse(cl.arrows_ok([], 0, 0, tower_hp=0.0)[0])
        self.assertFalse(cl.arrows_ok([], 0, 0, tower_hp=0.9)[0])


if __name__ == "__main__":
    unittest.main()
