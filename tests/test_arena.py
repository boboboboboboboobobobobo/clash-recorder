"""crsim/arena.py: known matchups on the real tile grid (our levels from data/account_levels.json, enemy level 4)."""
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from crsim import cards as C  # noqa: E402
from crsim.arena import Arena  # noqa: E402

LV = C.our_levels()


def put(a, team, card, x, y, level=None, deploy=0.0):
    lv = level if level is not None else (LV.get(card, 4) if team == 0 else 4)
    cs = C.card_spec(card, lv)
    out = []
    for spec, n in cs.units:
        out.append(a.add_unit(team, spec, x, y, n, deploy=deploy))
    return out


def test_mini_pekka_one_shots_musketeer():
    a = Arena()
    mp = put(a, 1, "Mini P.E.K.K.A", 14, 18)[0]
    mu = put(a, 0, "Musketeer", 14, 20.5)[0]
    a.run(4.0, 0.1)
    assert not mu.alive, "the Mini P.E.K.K.A reaches the Musketeer and kills it in one hit"
    assert mp.alive
    assert a.killed_value[1] >= 3.9


def test_tower_and_skeletons_kill_mini_pekka():
    a = Arena()
    mp = put(a, 1, "Mini P.E.K.K.A", 14, 16.8)[0]
    put(a, 0, "Skeletons", 14, 21.0)
    hp0 = a.tower_hp(0, "right")
    a.run(12.0, 0.1)
    assert not mp.alive
    assert hp0 - a.tower_hp(0, "right") < 450, "the Skeletons hold it while the tower shoots: at most a hit or so on the tower"


def test_arrows_kill_minion_horde():
    a = Arena()
    horde = put(a, 1, "Minion Horde", 14, 19.5)[0]
    assert horde.n == 6
    a.deploy_card(0, "Arrows", 14, 19.5, pay=False)
    a.run(1.5, 0.05)
    assert not horde.alive, "Arrows (level 1, 3 waves) out-damage a level 4 Minion"


def test_giant_locks_onto_tower_and_ignores_troops():
    a = Arena()
    g = put(a, 1, "Giant", 14, 17.0)[0]
    put(a, 0, "Knight", 12.5, 19.5)
    a.run(9.0, 0.1)
    assert g.alive
    assert g.target is a.towers[0]["right"], "a buildings-only Giant walks past the Knight to the princess tower"
    assert a.tower_hp(0, "right") < a.towers[0]["right"].max_hp


def test_goblin_cage_pulls_giant():
    a = Arena()
    g = put(a, 1, "Giant", 12.5, 17.5)[0]
    cage = put(a, 0, "Goblin Cage", 9.5, 20.5)[0]
    a.run(4.0, 0.1)
    assert g.target is cage


def test_skeleton_decoy_kites_mini_pekka_to_centre():
    a = Arena()
    mp = put(a, 1, "Mini P.E.K.K.A", 14, 17.0)[0]
    put(a, 0, "Skeletons", 10.5, 19.5)
    a.run(2.5, 0.1)
    assert mp.x < 13.5, "the Mini P.E.K.K.A turns toward the decoy instead of walking down its lane"


def test_minions_fly_over_river_and_ground_units_use_bridge():
    a = Arena()
    m = put(a, 1, "Minions", 8.5, 12.0)[0]
    k = put(a, 1, "Knight", 8.5, 12.0)[0]
    a.run(3.0, 0.1)
    assert m.y > 14.5 and abs(m.x - 8.5) < 6
    assert abs(k.x - 3.0) < 2.5 or abs(k.x - 14.0) < 2.5 or k.y < 14.5


def test_elixir_regen_phases():
    a = Arena(t=0.0, elixir=(0.0, 0.0))
    a.run(2.8, 0.1)
    assert abs(a.elixir[0] - 1.0) < 0.06
    b = Arena(t=130.0, elixir=(0.0, 0.0))
    b.run(2.8, 0.1)
    assert abs(b.elixir[0] - 2.0) < 0.1
    c = Arena(t=0.0, elixir=(9.5, 0.0))
    c.run(5.6, 0.1)
    assert c.elixir[0] == 10.0 and c.leaked[0] > 1.0


def test_king_wakes_when_princess_falls():
    a = Arena(tower_hp={(0, "left"): 50.0})
    put(a, 1, "Knight", 3.0, 22.5)
    a.run(6.0, 0.1)
    assert a.towers[0]["left"] is None
    assert a.crowns[1] == 1
    assert a.towers[0]["king"].active


def test_speed_10s_board_under_few_ms():
    def board():
        a = Arena()
        for c, x, y in (("Giant", 14, 13), ("Musketeer", 14, 10), ("Archers", 13, 9), ("Skeleton Army", 4, 18), ("Minions", 5, 14)):
            a.deploy_card(1, c, x, y, pay=False, clamp=False)
        for c, x, y in (("Knight", 13, 21), ("Mini P.E.K.K.A", 9, 22), ("Archers", 4, 24), ("Musketeer", 8, 26), ("Goblin Cage", 8.5, 21)):
            a.deploy_card(0, c, x, y, pay=False, clamp=False)
        return a
    base = board()
    t = time.perf_counter()
    for _ in range(20):
        base.clone().run(10.0, 0.2)
    ms = (time.perf_counter() - t) / 20 * 1000
    assert ms < 8.0, ms


def test_deterministic():
    def go():
        a = Arena()
        put(a, 1, "Skeleton Army", 14, 18)
        put(a, 0, "Knight", 14, 21)
        a.run(8, 0.1)
        return a.tower_hps(), a.killed_value
    assert go() == go()
