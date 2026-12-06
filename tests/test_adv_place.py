"""adv_place: the placement pass (2026-12-05). Tile numbers: 18 x 32 grid of clash_recorder/tiles.py, river rows 15-16, first own row 17."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import advise  # noqa: E402,F401  (loaded so adv_place uses the advisor's card data)
import adv_place as ap  # noqa: E402
from clash_recorder import tiles as T  # noqa: E402

WIN = {"left": 0, "top": 0, "width": 524, "height": 868}


def _play(card, col, row, lane, why="", rule=""):
    x, y = T.tile_to_ref(col, row)
    p = {"action": "play", "slot": 0, "card": card, "cost": 3, "lane": lane, "from_frame": [204, 778], "to_frame": [round(x), round(y)],
         "to_ref": [round(x), round(y)], "why": why, "rule": rule}
    out = dict(p)
    out["plan"] = [p]
    return out


def _state(enemy=(), friendly=(), t=100.0, **kw):
    return {"t": t, "elixir": 8.0, "window": WIN, "enemy_units": list(enemy), "friendly_units": list(friendly), **kw}


def _u(col, row, typ=None, **kw):
    x, y = T.tile_to_ref(col, row)
    return {"x": x, "y": y, "type": typ, "stale": False, **kw}


def _tile(out, i=0):
    return T.tile_of(*out["plan"][i]["to_ref"])


def test_legal_base_rules():
    assert ap.legal((3, 17)) and ap.legal((8, 20)) and ap.legal((0, 31)) and ap.legal((17, 22))
    assert not ap.legal((3, 15)) and not ap.legal((3, 16))                    # river (the bridge too: not deployable)
    assert not ap.legal((3, 14)) and not ap.legal((14, 11))                   # enemy side, towers standing
    assert not ap.legal((3, 25)) and not ap.legal((14, 24)) and not ap.legal((8, 28))    # our princess towers, our king tower
    assert not ap.legal((-1, 20)) and not ap.legal((18, 20)) and not ap.legal((5, 32)) and not ap.legal(None)
    assert ap.legal((3, 5), spell=True) and ap.legal((3, 15), spell=True)


def test_pocket_is_rows_11_to_14_of_the_fallen_side_only():
    for c in range(18):
        for r in range(0, 15):
            want = 11 <= r <= 14 and c >= 9
            assert ap.legal((c, r), down=("right",)) == want, (c, r)
    assert ap.legal((8, 11), down=("left",)) and not ap.legal((9, 11), down=("left",))
    assert not ap.legal((14, 10), down=("right",))                            # the row round 30 clicks: red in both saved frames
    assert not ap.legal((14, 15), down=("right",))


def test_nearest_legal():
    assert ap.nearest_legal(6.2, 20.1) == (6.2, 20.1)                         # legal points are not snapped
    assert ap.nearest_legal(14, 10, down=("right",)) == (14.0, 11.0)
    assert ap.nearest_legal(5, 12) == (5.0, 17.0)                             # no pocket: back to our bank
    assert ap.nearest_legal(3, 24, not_forward=True) == (5.0, 24.0)           # beside the tower, inner side
    assert ap.nearest_legal(14, 24, not_forward=True) == (12.0, 24.0)
    assert ap.nearest_legal(3, 24) == (3.0, 23.0)


def test_round30_row_10_is_moved_into_the_pocket():
    mem = {"r5": {"tw": {"enemy_right": {"seen": True, "none_since": 50.0}}}}
    out = ap.apply(_state(), {}, 1.0, mem, _play("Battle Ram", 14, 10, "right", why="round 30: the enemy right tower is down"))
    assert _tile(out) == (14, 11) and out["to_ref"] == out["plan"][0]["to_ref"] and "placement:" in out["plan"][0]["why"]
    # tower gone for less than 6 s, or not known to be down: no pocket, the card goes to our bank
    mem = {"r5": {"tw": {"enemy_right": {"seen": True, "none_since": 97.0}}}}
    assert _tile(ap.apply(_state(), {}, 1.0, mem, _play("Battle Ram", 14, 10, "right"))) == (14, 17)
    # a legal pocket tile is left alone
    mem = {"r5": {"tw": {"enemy_right": {"seen": True, "none_since": 50.0}}}}
    o = _play("Battle Ram", 14, 12, "right")
    assert ap.apply(_state(), {}, 1.0, mem, o) is o


def test_holds_spells_and_missing_window_are_untouched():
    hold = {"action": "hold", "why": "x"}
    assert ap.apply(_state(), {}, 1.0, {}, hold) is hold
    o = _play("Arrows", 14, 6, "right")
    assert ap.apply(_state(), {}, 1.0, {}, o) is o
    o = _play("Knight", 3, 12, "left")
    st = _state()
    st.pop("window")
    assert ap.apply(st, {}, 1.0, {}, o) is o


def test_ranged_on_our_tower_goes_beside_it_not_in_front():
    out = ap.apply(_state(enemy=[_u(3, 19, "Knight")]), {}, 1.0, {}, _play("Musketeer", 3, 24, "left"))
    assert _tile(out) == (5, 24)
    out = ap.apply(_state(enemy=[_u(14, 19, "Knight")]), {}, 1.0, {}, _play("Archers", 14, 24, "right"))
    assert _tile(out) == (12, 24)


def test_ranged_goes_behind_our_front_unit():
    # the Giant is on the bridge (row 16): Archers aimed across the river land behind it on our bank, not on the enemy side
    out = ap.apply(_state(friendly=[_u(3, 16, "Giant")]), {}, 1.0, {}, _play("Archers", 5, 14, "left"))
    c, r = _tile(out)
    assert r == 18 and c == 5
    # our Knight fights at row 21: a Musketeer aimed at row 20 goes two rows behind it
    out = ap.apply(_state(friendly=[_u(4, 21, "Knight")], enemy=[_u(4, 20, "Valkyrie")]), {}, 1.0, {}, _play("Musketeer", 5, 20, "left"))
    assert _tile(out) == (5, 23)
    # already behind it: untouched; a melee card is not moved by this rule; the other lane does not count
    o = _play("Musketeer", 6, 23, "left")
    assert ap.apply(_state(friendly=[_u(4, 21, "Knight")]), {}, 1.0, {}, o) is o
    o = _play("Musketeer", 12, 20, "right")
    assert ap.apply(_state(friendly=[_u(4, 21, "Knight")]), {}, 1.0, {}, o) is o


def test_defensive_building_goes_to_the_exact_central_tile():
    hog = [_u(14, 17, "Hog Rider")]
    out = ap.apply(_state(enemy=hog), {}, 1.0, {}, _play("Cannon", 8.5, 20.5, "right", why="pull the Hog Rider"))
    assert out["plan"][0]["adv_place"]["tile"] == [9.0, 20.0]
    out = ap.apply(_state(enemy=[_u(3, 18, "Giant")]), {}, 1.0, {}, _play("Cannon", 2, 23, "left"))
    assert out["plan"][0]["adv_place"]["tile"] == [8.0, 20.0]
    assert ap.tiles_from_river_row(20) == 4
    # already on an exact central tile, or no attack on the board: untouched
    o = _play("Cannon", 7, 20, "left")
    assert ap.apply(_state(enemy=[_u(3, 18, "Giant")]), {}, 1.0, {}, o) is o
    o = _play("Cannon", 2, 23, "left")
    assert ap.apply(_state(), {}, 1.0, {}, o) is o


def test_melee_defender_is_pulled_to_the_inner_side():
    out = ap.apply(_state(enemy=[_u(2, 18, "Mini P.E.K.K.A")]), {}, 1.0, {}, _play("Knight", 1, 22, "left"))
    assert _tile(out) == (5, 22)
    out = ap.apply(_state(enemy=[_u(15, 18, "Prince")]), {}, 1.0, {}, _play("Knight", 16, 22, "right"))
    assert _tile(out) == (12, 22)
    # a building-targeting attacker is not pulled by a troop; an attacker already at the tower is answered where the rules chose
    o = _play("Knight", 1, 22, "left")
    assert ap.apply(_state(enemy=[_u(2, 18, "Giant")]), {}, 1.0, {}, o) is o
    o = _play("Knight", 1, 22, "left")
    assert ap.apply(_state(enemy=[_u(2, 19, "Mini P.E.K.K.A")]), {}, 1.0, {}, o) is o


def test_troops_are_not_stacked_on_each_other():
    out = ap.apply(_state(friendly=[_u(5, 22, "Knight")], enemy=[_u(4, 18, "Minions")]), {}, 1.0, {}, _play("Valkyrie", 5, 22.5, "left"))
    c, r = out["plan"][0]["adv_place"]["tile"]
    assert abs(c - 5) >= 1.9 and c < 8.5 and ap.legal((c, r))
    # the second card of one plan is kept off the first
    a, b = _play("Knight", 5, 21, "left"), _play("Valkyrie", 5, 21, "left")
    a["plan"].append(b["plan"][0])
    out = ap.apply(_state(), {}, 1.0, {}, a)
    assert _tile(out, 0) == (5, 21) and _tile(out, 1) == (7, 21)


def test_kite_and_win_condition_tiles_are_kept_when_legal():
    o = _play("Skeletons", 7, 19, "left", why="kite the Mini P.E.K.K.A into both towers", rule="kite")
    assert ap.apply(_state(friendly=[_u(7, 19.3, "Knight")], enemy=[_u(3, 18, "Mini P.E.K.K.A")]), {}, 1.0, {}, o) is o
    o = _play("Giant", 3, 17, "left")
    assert ap.apply(_state(friendly=[_u(3, 17.2, "Knight")]), {}, 1.0, {}, o) is o


def test_every_result_is_legal_on_a_sweep():
    mem = {"r5": {"tw": {"enemy_left": {"seen": True, "none_since": 0.0}}}}
    st = _state(enemy=[_u(4, 18, "Knight"), _u(13, 19, "Hog Rider")], friendly=[_u(4, 20, "Knight"), _u(13, 13, "Giant")])
    for card in ("Knight", "Musketeer", "Cannon", "Giant", "Valkyrie", "Archers"):
        for c in range(-1, 19):
            for r in range(0, 33, 1):
                ln = "left" if c < 9 else "right"
                out = ap.apply(st, {}, 1.0, dict(mem), _play(card, c, r, ln))
                assert ap.legal(_tile(out), down=("left",)), (card, c, r, _tile(out))


# ---- evolved Cannon (2026-12-06) ----
def _evo_state(hand, match=1, enemies=()):
    return {"match": match, "hand": [{"slot": i, "state": "card", "card": c} for i, c in enumerate(hand)],
            "enemy_units": [{"x": x, "y": y, "type": t} for (x, y, t) in enemies]}


def test_every_third_cannon_of_a_match_is_the_evolved_one_and_a_new_match_starts_over():
    import adv_place as P
    mem, with_c, without = {}, ["Cannon", "Knight", "Bomber", "Arrows"], ["Wizard", "Knight", "Bomber", "Arrows"]
    seq = []
    for _ in range(3):
        seq.append(P.evo_next(_evo_state(with_c), mem))
        P.evo_next(_evo_state(without), mem)                      # the Cannon left the hand: one play
    assert seq == [False, False, True]
    assert P.evo_next(_evo_state(with_c, match=2), mem) is False


def test_the_evolved_cannon_goes_where_its_barrage_covers_the_group_and_stays_central_for_a_building_targeter():
    import adv_place as P
    from clash_recorder import tiles as T
    pts = [T.tile_to_ref(3.0, 22.0), T.tile_to_ref(4.0, 23.0), T.tile_to_ref(3.0, 23.5)]
    st = _evo_state([], enemies=[(x, y, "Goblins") for x, y in pts])
    col, row, why = P._rule_evo(8.0, 20.0, st, ())
    import math
    assert all(math.hypot(c - col, r - row) <= P.EVO_RADIUS for c, r in ((3.0, 22.0), (4.0, 23.0), (3.0, 23.5))) and "barrage" in why
    assert P._rule_evo(8.0, 20.0, _evo_state([], enemies=[(pts[0][0], pts[0][1], "Goblins")]), ()) is None      # one unit is not worth it
    st2 = _evo_state([], enemies=[(pts[0][0], pts[0][1], "Giant"), (pts[1][0], pts[1][1], "Goblins")])
    r = P._rule_evo(8.0, 20.0, st2, ())
    assert r is None or abs(r[0] - 8.5) <= 3.0                                                                 # the pull is kept
