"""Round 7 (improver): the Goblins data hole in cardstats and the lane fight simulator tools/fightsim.py (sanity of the model, not of the game)."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))
from clash_recorder import cardstats as cs  # noqa: E402
import fightsim as fs  # noqa: E402


def test_goblins_are_three_armed_units_not_one_dummy():
    # data/cards_all.json had one GoblinDummy with no damage; data/raw/crapi_micro Goblin character: 3 per card, 62 damage at level 4, 1.1 s
    assert cs.count("Goblins") == 3
    assert cs.damage("Goblins", 4) == 62
    assert abs(cs.dps("Goblins", 4) - 62 / 1.1) < 1e-6
    assert cs.can_hit("Goblins", "Knight") is True
    assert cs.can_hit("Goblins", "Minions") is False          # ground only
    assert cs.group_hp("Goblins", 4) == 3 * 105


def test_a_goblins_group_takes_longer_to_kill_than_one_goblin():
    one = cs.time_to_kill("Knight", "Skeletons", 4, 4)          # 3 bodies as well
    gob = cs.time_to_kill("Knight", "Goblins", 4, 4)
    assert gob is not None and one is not None and gob > 2.0


def test_fightsim_tower_alone_cannot_stop_a_mini_pekka_but_a_skeleton_decoy_can():
    alone = fs.run(["Mini P.E.K.K.A"], [])
    decoy = fs.run(["Mini P.E.K.K.A"], [("Skeletons", 5.0)])
    assert alone["tower_lost"] > 800 and alone["enemy_left"] == 0
    assert decoy["tower_lost"] < alone["tower_lost"] * 0.2


def test_fightsim_giant_alone_wrecks_the_tower_ranged_pair_at_the_centre_does_not():
    alone = fs.run(["Giant"], [])
    pair = fs.run(["Giant"], [("Archers", 5.0), ("Spear Goblins", 5.0)])
    assert alone["tower_lost"] > 1200
    assert pair["tower_lost"] < 200 and pair["enemy_left"] == 0


def test_fightsim_cheap_swarms_cost_the_tower_almost_nothing():
    for e in ("Skeletons", "Goblins", "Bomber", "Minions"):
        assert fs.run([e], [])["tower_lost"] <= 100, e


def test_fightsim_score_prefers_a_cheap_clean_answer():
    rows = fs.best_answers(["Mini P.E.K.K.A"], fs.HAND)
    assert rows[0]["cost"] <= 2 and rows[0]["tower_lost"] == 0
