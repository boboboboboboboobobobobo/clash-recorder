"""tools/tactics_mine.py detectors on small synthetic matches (no archives needed)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import tactics_mine as tm  # noqa: E402

R = tm.RIVER_Y
LX = tm.LANE_X


def U(i, team, x, y, air=False):
    return {"id": i, "team": team, "x": float(x), "y": float(y), "hp": 1.0, "type": None, "air": air}


def D(t, side, card, cost, kind, x, y):
    return {"t": float(t), "side": side, "card": card, "cost": float(cost), "kind": kind, "x": x, "y": y}


def match(frames, deploys, towers=None, result="win", dt=0.3, t_end=None):
    """frames: function t -> list of units (team 'us'/'opp'), sampled every dt up to t_end."""
    t_end = t_end or 40.0
    ft = [round(k * dt, 2) for k in range(int(t_end / dt) + 1)]
    fu = [frames(t) for t in ft]
    tw = towers or {}
    full = {k: [tw.get(k, lambda t: 2352.0)(t) for t in ft] for k in ("us_left", "us_right", "opp_left", "opp_right")}
    return {"name": "syn", "result": result, "ft": ft, "fu": fu, "tt": ft, "towers": full, "deploys": deploys}


def view(m, side="us"):
    return tm.make_view(m, side)


# --- kite / building pull --------------------------------------------------------------------------------------------------------------
def _attacker(dev):
    """A foe ground unit walking down the left lane on our half; after t=5 it drifts toward the centre when dev is True."""
    def f(t):
        y = 400 + 10 * t
        x = LX["left"] + (max(0.0, t - 5.0) * 20.0 if dev else 0.0)
        return [U(1, "opp", min(x, 260), min(y, 540))]
    return f


def test_kite_positive_when_attacker_deviates_toward_centre():
    m = match(_attacker(True), [D(5.0, "us", "Knight", 3, "troop", 255, 470)])
    c = tm.detect_kite(view(m))
    assert len(c) == 1 and c[0]["positive"] and c[0]["deviation_px"] >= 30


def test_kite_negative_on_lane_or_without_deviation():
    m = match(_attacker(False), [D(5.0, "us", "Knight", 3, "troop", 255, 470), D(6.0, "us", "Knight", 3, "troop", 172, 500)])
    c = tm.detect_kite(view(m))
    assert len(c) == 2 and not any(x["positive"] for x in c)


def test_building_pull_uses_buildings_only():
    m = match(_attacker(True), [D(5.0, "us", "Cannon", 3, "building", 280, 500)])
    assert tm.detect_kite(view(m)) == []
    c = tm.detect_building_pull(view(m))
    assert len(c) == 1 and c[0]["positive"]


# --- counter push ------------------------------------------------------------------------------------------------------------------------
def test_counter_push_with_survivor_crossing():
    def f(t):
        us = [U(10, "us", 170, 480 if t < 10 else max(300, 480 - 30 * (t - 10)))]     # our defender, alive from t=0, walks up after t=10
        if 2 <= t <= 7:
            us.append(U(2, "opp", 170, 420))                                            # their attacker on our half (the defence)
        return us
    m = match(f, [D(10.0, "us", "Musketeer", 4, "troop", 170, 500)])
    c = tm.detect_counter_push(view(m))
    assert len(c) == 1 and c[0]["positive"] and c[0]["survivors"] == 1


def test_counter_push_fresh_push_is_comparable():
    def f(t):
        return [U(2, "opp", 170, 420)] if 2 <= t <= 7 else []
    m = match(f, [D(10.0, "us", "Musketeer", 4, "troop", 170, 500)])
    c = tm.detect_counter_push(view(m))
    assert len(c) == 1 and not c[0]["positive"]


# --- split push --------------------------------------------------------------------------------------------------------------------------
def test_split_push_both_lanes():
    def f(t):
        us = []
        if t >= 3:
            us.append(U(1, "us", LX["left"], 300))
        if t >= 25:
            us += [U(2, "us", LX["left"], 300), U(3, "us", LX["right"], 300)]
        return us
    c = tm.detect_split_push(view(match(f, [])))
    assert [x["positive"] for x in c][:2] == [False, True]


def test_split_push_second_lane_joining_soon_upgrades_the_push():
    def f(t):
        return [U(1, "us", LX["left"], 300)] + ([U(3, "us", LX["right"], 300)] if t >= 8 else []) if t >= 3 else []
    c = tm.detect_split_push(view(match(f, [])))
    assert len(c) == 1 and c[0]["positive"] and c[0]["t"] >= 8


# --- tower tank + punish / opposite lane punish -------------------------------------------------------------------------------------------
def test_tower_tank_punish():
    deps = [D(5.0, "opp", "Goblins", 2, "troop", LX["left"], 330), D(8.0, "us", "Hog Rider", 4, "troop", LX["right"], 400),
            D(20.0, "opp", "Goblins", 2, "troop", LX["left"], 330), D(21.0, "us", "Knight", 3, "troop", LX["left"], 480)]
    c = tm.detect_tower_tank(view(match(lambda t: [], deps)))
    assert [x["positive"] for x in c] == [True, False]


def test_opposite_lane_punish_big_commit():
    deps = [D(5.0, "opp", "Golem", 8, "troop", LX["left"], 120), D(9.0, "us", "Hog Rider", 4, "troop", LX["right"], 400),
            D(25.0, "opp", "P.E.K.K.A", 7, "troop", LX["left"], 300), D(27.0, "us", "Knight", 3, "troop", LX["left"], 500)]
    c = tm.detect_opposite_punish(view(match(lambda t: [], deps)))
    assert [x["positive"] for x in c] == [True, False]


def test_opposite_lane_punish_mirrored_for_opponent():
    """The opponent's view: our big commit in the left lane, their attack placed in the right lane at their bridge (screen y < river)."""
    deps = [D(5.0, "us", "Golem", 8, "troop", LX["left"], 650), D(8.0, "opp", "Hog Rider", 4, "troop", LX["right"], 370)]
    c = tm.detect_opposite_punish(view(match(lambda t: [], deps), "opp"))
    assert len(c) == 1 and c[0]["positive"]


# --- spell value -------------------------------------------------------------------------------------------------------------------------
def test_spell_value_tower_plus_units():
    tx, ty = 169.3, tm.FOE_TOWER_Y
    def f(t):
        return [U(1, "opp", tx + 20, ty + 30), U(2, "opp", tx - 15, ty + 35)]
    deps = [D(5.0, "us", "Fireball", 4, "spell", tx + 5, ty + 25), D(10.0, "us", "Fireball", 4, "spell", 290, 330)]
    c = tm.detect_spell_value(view(match(f, deps)))
    assert [x["positive"] for x in c] == [True, False] and c[0]["units_hit"] == 2


# --- cycle -------------------------------------------------------------------------------------------------------------------------------
def test_cycle_to_key_card():
    deps = [D(2.0, "us", "Skeletons", 1, "troop", 290, 650), D(5.0, "us", "Ice Spirit", 1, "troop", 290, 650),
            D(9.0, "us", "Hog Rider", 4, "troop", LX["left"], 400), D(30.0, "us", "Hog Rider", 4, "troop", LX["left"], 400)]
    c = tm.detect_cycle(view(match(lambda t: [], deps)))
    assert [x["positive"] for x in c] == [True, False]


def test_cycle_ignores_defensive_cheap_plays():
    deps = [D(2.0, "us", "Skeletons", 1, "troop", 170, 520), D(5.0, "us", "Ice Spirit", 1, "troop", 170, 520),
            D(9.0, "us", "Hog Rider", 4, "troop", LX["left"], 400)]
    c = tm.detect_cycle(view(match(lambda t: [U(1, "opp", 170, 500)] if t < 7 else [], deps)))
    assert len(c) == 1 and not c[0]["positive"]


# --- king activation ---------------------------------------------------------------------------------------------------------------------
def test_king_activation_front_of_king():
    deps = [D(5.0, "us", "Knight", 3, "troop", tm.CENTER_X, 585), D(15.0, "us", "Knight", 3, "troop", 170, 500)]
    c = tm.detect_king_activation(view(match(lambda t: [U(1, "opp", 175, 520)], deps)))
    assert [x["positive"] for x in c] == [True, False]


def test_king_activation_needs_both_towers():
    deps = [D(5.0, "us", "Knight", 3, "troop", tm.CENTER_X, 585)]
    m = match(lambda t: [U(1, "opp", 175, 520)], deps, towers={"us_right": lambda t: 0.0})
    assert tm.detect_king_activation(view(m)) == []


# --- pocket ------------------------------------------------------------------------------------------------------------------------------
def test_pocket_after_tower_falls():
    deps = [D(3.0, "us", "Giant", 5, "troop", LX["left"], 300),          # tower still up: not a candidate
            D(15.0, "us", "Giant", 5, "troop", LX["left"], 300), D(25.0, "us", "Giant", 5, "troop", LX["left"], 420)]
    m = match(lambda t: [], deps, towers={"opp_left": lambda t: 2352.0 if t < 10 else 0.0})
    c = tm.detect_pocket(view(m))
    assert [x["positive"] for x in c] == [True, False]


# --- outcomes / aggregation --------------------------------------------------------------------------------------------------------------
def test_outcome_damage_and_elixir_edge():
    deps = [D(5.0, "us", "Hog Rider", 4, "troop", LX["left"], 400), D(6.0, "opp", "Golem", 8, "troop", LX["right"], 120)]
    m = match(lambda t: [], deps, towers={"opp_left": lambda t: 2352.0 if t < 8 else 1852.0})
    o = tm.outcome(view(m), 5.0)
    assert abs(o["dealt"] - 500.0) < 1 and o["taken"] == 0 and o["elixir_edge"] == 4.0
    o2 = tm.outcome(view(m, "opp"), 5.0)
    assert abs(o2["taken"] - 500.0) < 1 and o2["elixir_edge"] == -4.0


def test_single_misread_frame_is_not_damage():
    m = match(lambda t: [], [], towers={"opp_left": lambda t: 100.0 if abs(t - 9.0) < 0.1 else 2352.0})
    assert tm.outcome(view(m), 5.0)["dealt"] == 0


def test_mirror_swaps_result_and_sides():
    v = view(match(lambda t: [U(1, "us", 170, 500)], [D(1.0, "us", "Knight", 3, "troop", 170, 500)]), "opp")
    assert v.result == "loss" and v.fu[0][0]["team"] == "foe" and v.fu[0][0]["y"] == 2 * R - 500 and v.deploys[0]["side"] == "foe"


def test_aggregate_shapes():
    m = match(_attacker(True), [D(5.0, "us", "Knight", 3, "troop", 255, 470)])
    pm = [("syn", "us", "win", tm.run_view(view(m))), ("syn", "opp", "loss", tm.run_view(view(m, "opp")))]
    agg = tm.aggregate(pm)
    assert agg["kite"]["us"]["instances"] == 1 and agg["kite"]["us"]["match_win_rate"]["with"] == 1.0
    assert isinstance(tm.rank_lessons(agg), list)
