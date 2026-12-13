"""adv_place 2026-12-08: F1 melee into the attacker's path, F2 ranged back from an attacker it was dropped on."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import advise  # noqa: E402,F401
import adv_place as ap  # noqa: E402
from clash_recorder import tiles as T  # noqa: E402


def _u(col, row, typ=None, **kw):
    x, y = T.tile_to_ref(col, row)
    return {"x": x, "y": y, "type": typ, "stale": False, **kw}


def _st(enemy=(), friendly=()):
    return {"t": 100.0, "enemy_units": list(enemy), "friendly_units": list(friendly)}


def _gates(**kw):
    old = {k: getattr(ap, k) for k in kw}
    for k, v in kw.items():
        setattr(ap, k, v)
    return old


def test_melee_beside_an_attacker_goes_into_its_path():
    st = _st([_u(5, 21, "Mini P.E.K.K.A")])
    old = _gates(GATE_PULL=False, GATE_SPREAD=False)
    try:
        col, row, notes = ap.place("Knight", 8, 21, "left", st, {})          # level, 3 tiles away
        assert (col, row) == (5.0, 23.0) and any("path" in n for n in notes)
        ap.GATE_NEW_MELEE_PATH = False
        assert ap.place("Knight", 8, 21, "left", st, {})[:2] == (8, 21)
    finally:
        ap.GATE_NEW_MELEE_PATH = True
        _gates(**old)


def test_melee_rule_leaves_close_far_behind_air_and_kite_drops():
    old = _gates(GATE_PULL=False, GATE_SPREAD=False)
    try:
        st = _st([_u(5, 21, "Valkyrie")])
        assert ap.place("Knight", 5.5, 21, "left", st, {})[:2] == (5.5, 21)       # on top: kept
        assert ap.place("Knight", 5, 23, "left", st, {})[:2] == (5, 23)           # already 2 rows behind it
        assert ap.place("Knight", 11, 21, "left", st, {})[:2] == (11, 21)         # 6 tiles away
        assert ap.place("Knight", 8, 21, "left", st, {}, why="kite it")[:2] == (8, 21)
        assert ap.place("Knight", 8, 21, "left", _st([_u(5, 21, "Minions", air=True)]), {})[:2] == (8, 21)
        assert ap.place("Giant", 8, 21, "left", st, {})[:2] == (8, 21)            # a win condition is never moved
    finally:
        _gates(**old)


def test_melee_path_not_outside_the_tower_column():
    old = _gates(GATE_PULL=False, GATE_SPREAD=False)
    try:
        col, row, _ = ap.place("Knight", 3, 20, "left", _st([_u(1, 20, "Knight")]), {})
        assert (col, row) == (3.0, 22.0)
    finally:
        _gates(**old)


def test_ranged_on_top_of_an_attacker_goes_back_three_tiles():
    old = _gates(GATE_RANGED=False, GATE_SPREAD=False)
    try:
        st = _st([_u(6, 20, "Knight")])
        col, row, notes = ap.place("Musketeer", 6, 21, "left", st, {})
        assert (col, row) == (6, 23.0) and any("back" in n for n in notes)
        assert ap.place("Musketeer", 6, 24, "left", st, {})[:2] == (6, 24)        # already 4 tiles away
        ap.GATE_NEW_RANGED_GAP = False
        assert ap.place("Musketeer", 6, 21, "left", st, {})[:2] == (6, 21)
    finally:
        ap.GATE_NEW_RANGED_GAP = True
        _gates(**old)


def test_no_attacker_on_our_half_changes_nothing():
    st = _st([_u(5, 10, "Knight")])
    assert ap.place("Knight", 8, 21, "left", st, {})[:2] == ap.place("Knight", 8, 21, "left", _st(), {})[:2]
    assert ap.place("Musketeer", 6, 21, "left", st, {})[:2] == (6, 21)


def test_evo_cannon_goes_in_front_of_a_far_troop_push():
    st = _st([_u(4, 18, "Knight")])
    col, row, notes = ap.place("Cannon", 8, 20, "left", st, {}, evo=True)
    assert (col, row) == (4.0, 20.0) and any("barrage" in n for n in notes)
    ap.GATE_NEW_EVO_ONTOP = False
    try:
        assert ap.place("Cannon", 8, 20, "left", st, {}, evo=True)[:2] == (8, 20)
    finally:
        ap.GATE_NEW_EVO_ONTOP = True
    assert ap.place("Cannon", 8, 20, "left", _st([_u(4, 18, "Hog Rider")]), {}, evo=True)[:2] == (8, 20)    # a building-targeter: pull tile kept
    assert ap.place("Cannon", 8, 20, "left", _st([_u(7, 18, "Knight")]), {}, evo=True)[:2] == (8, 20)      # already within 4 tiles


def test_normal_cannon_off_centre_goes_to_the_centre_tile():
    st = _st([_u(4, 18, "Knight")])
    col, row, _ = ap.place("Cannon", 11, 20, "right", st, {})
    assert (col, row) == (9.0, 20.0)
    assert ap.place("Cannon", 11, 20, "right", st, {}, evo=True)[:2] != (9.0, 20.0)
    assert ap.place("Cannon", 11, 20, "right", _st([_u(4, 18, "Giant")]), {})[:2] == (11, 20)
    assert ap.place("Tesla", 11, 20, "right", st, {})[:2] == (11, 20)
    ap.GATE_NEW_CANNON_CENTRE = False
    try:
        assert ap.place("Cannon", 11, 20, "right", st, {})[:2] == (11, 20)
    finally:
        ap.GATE_NEW_CANNON_CENTRE = True
