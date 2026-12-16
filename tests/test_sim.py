"""Tests for the sim package (look-ahead layer over crsim). Pure computation; no game, no saved-state writes."""
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import sim  # noqa: E402
from crsim.arena import Arena  # noqa: E402
from clash_recorder import tiles as T  # noqa: E402


def _px(col, row):
    return T.tile_to_ref(col, row)


def _frame(units=(), elixir=8.0, t=60.0):
    return {"t": t, "elixir": elixir, "towers": {"your_left": 1.0, "your_right": 1.0, "enemy_left": 1.0, "enemy_right": 1.0},
            "units": list(units), "hand": [{"card": "Knight", "cost": 3}, {"card": "Hog Rider", "cost": 4}, {"card": "Fireball", "cost": 4}]}


def test_frame_to_arena_counts_units():
    x, y = _px(14, 20)
    a = sim.arena_from(_frame([{"team": "enemy", "x": x, "y": y, "hp": 1.0, "type": "Knight", "air": False}]))
    assert len(a.units(1)) == 1 and a.units(1)[0].card == "Knight"
    assert len(a.units(0)) == 0


def test_rollout_is_deterministic_and_does_not_mutate():
    x, y = _px(14, 21)
    fr = _frame([{"team": "enemy", "x": x, "y": y, "hp": 1.0, "type": "Giant", "air": False}])
    a = sim.arena_from(fr)
    t0 = a.t
    o1 = sim.rollout(a, 10.0)
    o2 = sim.rollout(a, 10.0)
    assert a.t == t0
    assert o1["taken"] == o2["taken"] and o1["score"] == o2["score"]


def test_unanswered_giant_damages_our_tower_and_defence_reduces_it():
    x, y = _px(14, 19)
    fr = _frame([{"team": "enemy", "x": x, "y": y, "hp": 1.0, "type": "Giant", "air": False}])
    hold, knight = sim.lookahead(fr, None, [None, {"card": "Knight", "x": x, "y": _px(14, 23)[1]}], horizon=12.0)
    assert hold["taken"] > 0
    # no body blocking in the model: a Knight does not stop the Giant's first hits, but it does wear the Giant down
    assert knight["taken"] <= hold["taken"]
    assert knight["enemy_alive_value"] < hold["enemy_alive_value"]


def test_hog_reaches_enemy_tower_in_plausible_time():
    a = Arena(t=30.0)
    a.deploy_card(0, "Hog Rider", 14.0, 17.5, pay=False)
    hog = a.units(0)[0]
    tw = a.towers[1]["right"]
    t_hit = None
    while a.t < 50.0:
        a.step(0.1)
        if tw.hps[0] < tw.max_hp:
            t_hit = a.t - 30.0
            break
    assert hog is not None and t_hit is not None and 2.0 < t_hit < 8.0


def test_lookahead_default_options_from_brain_options():
    res = sim.lookahead(_frame(), None, horizon=5.0)
    assert res[0]["option"] is None and len(res) > 3
    assert all("net_tower" in r and "ms" in r for r in res)


def test_plain_params_give_the_old_arena():
    from sim import model as M
    x, y = _px(14, 21)
    fr = _frame([{"team": "enemy", "x": x, "y": y, "hp": 1.0, "type": "Giant", "air": False}])
    a_old, a_new = sim.arena_from(fr), sim.arena_from(fr, params=M.Params())
    assert type(a_new) is Arena
    assert sim.rollout(a_old, 10.0)["taken"] == sim.rollout(a_new, 10.0)["taken"]


def test_tower_levels_snap_to_table():
    from sim import model as M
    assert M.snap_princess(2350) == 2352 and M.snap_princess(2190) == 2184 and M.snap_princess(2031) == 2030
    st = {"t": 30.0, "towers_abs": {"your_left": 2534, "your_right": 2400, "enemy_left": 2734, "enemy_right": 2734}}
    a = M.build_arena(st, M.Params(tower_levels=True))
    assert a.towers[0]["left"].max_hp == 2534 and a.towers[1]["right"].max_hp == 2734
    assert a.towers[1]["king"].max_hp == M.king_for_princess(2734)


def test_multipliers_apply_through_the_variant_hook():
    from sim import model as M
    from crsim import cards as C
    a = M.build_arena({"t": 30.0}, M.Params(hp={"Giant": 0.5}, speed={"Giant": 0.8}))
    base = C.card_spec("Giant", a.default_level[1]).units[0][0]
    a.deploy_card(1, "Giant", 14.0, 10.0, pay=False)
    g = a.units(1)[0]
    assert abs(g.body_hp - base.hp * 0.5) < 1e-6 and abs(g.speed - base.speed * 0.8) < 1e-6
    assert type(a.clone()) is M.CalibArena


def test_body_blocking_slows_a_tank_behind_a_defender():
    from sim import model as M

    def giant_y(p):
        a = M.build_arena({"t": 30.0}, p)
        a.add_unit(1, __import__("crsim").cards.card_spec("Giant", 4).units[0][0], 14.0, 18.0, 1, deploy=0.0)
        # a building-blind wall: our Knight with no damage stands in the Giant's path
        import dataclasses
        from crsim import cards as C
        k = dataclasses.replace(C.card_spec("Knight", 4).units[0][0], dmg=0.0, speed=0.0)
        a.add_unit(0, k, 14.0, 19.5, 1, deploy=0.0)
        a.run(1.5, 0.1)
        return a.units(1)[0].y

    free, blocked = giant_y(M.Params(tower_levels=True)), giant_y(M.Params(tower_levels=True, collide=True))
    assert blocked < free           # the Giant (walking down, +y) got less far


def test_answer_model_answers_and_respects_elixir():
    from sim import policy as P
    am = P.AnswerModel(counts={"Hog Rider": {"Cannon": 5, "": 1}}, pos={"Cannon": [12.0, 9.0], "Knight": [13.0, 8.0]},
                       delay={"Cannon": 1.5, "Knight": 2.0}, n_any={"Cannon": 30, "Knight": 30})
    x, y = _px(14, 17)
    out = am.answer({"card": "Hog Rider", "x": x, "y": y}, ["Cannon", "Knight"], 9.0, (14.0, 17.0))
    assert out and out[0][1] == "Cannon" and out[0][2] == 12.0
    xl, _ = _px(3, 17)
    assert am.answer({"card": "Hog Rider", "x": xl, "y": y}, ["Cannon"], 9.0, (3.0, 17.0))[0][2] == 17.0 - 12.0
    assert am.answer({"card": "Hog Rider", "x": x, "y": y}, ["Cannon"], 0.0, (14.0, 17.0)) == []
    assert am.answer(None, ["Cannon"], 9.0) == []
    a = sim.arena_from(_frame())
    hold = sim.rollout(a, 8.0, play={"card": "Hog Rider", "x": x, "y": y})
    ans = sim.rollout(a, 8.0, play={"card": "Hog Rider", "x": x, "y": y}, opp=out)
    assert ans["dealt"] <= hold["dealt"]


def test_speed_at_least_200x_real_time():
    a = Arena(t=60.0)
    for c, x, y in (("Hog Rider", 14, 19), ("Musketeer", 13, 24), ("Valkyrie", 3, 20)):
        a.deploy_card(0, c, x, y, pay=False)
    for c, x, y in (("Giant", 14, 12), ("Minions", 13, 13), ("Knight", 3, 12)):
        a.deploy_card(1, c, x, y, pay=False)
    n = 10
    t0 = time.perf_counter()
    for _ in range(n):
        a.clone().run(10.0, 0.2)
    per = (time.perf_counter() - t0) / n
    assert 10.0 / per >= 200.0
