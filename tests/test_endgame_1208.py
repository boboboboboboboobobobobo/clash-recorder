"""Round 31 (2026-12-08): guard the cracked tower. Crowns level or ahead and our weaker princess tower at 30 % or less: an attack sent down the
other lane that leaves less than R31_KEEP elixir is dropped. Synthetic plans fed straight to advise.r31_guard_weak_tower, plus the switch."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import advise  # noqa: E402

KB = {"cards": {}}


def mem(gone=(), t=100.0):
    tw = {k: {"seen": True, "none_since": None} for k in ("your_left", "your_right", "enemy_left", "enemy_right")}
    for k in gone:
        tw[k]["none_since"] = t - 10.0
    return {"r5": {"tw": tw, "match": 1, "t": t}}


def state(left=0.2, right=0.9, elixir=7.0, t=100.0, enemies=()):
    return {"t": t, "elixir": elixir, "match": 1, "towers": {"your_left": left, "your_right": right, "enemy_left": 0.8, "enemy_right": 0.8},
            "enemy_units": list(enemies), "friendly_units": []}


def play(card="Giant", lane="right", cost=5, why="round 8 win-condition starvation: Giant", y=430, x=None):
    x = advise.LANE_X[lane] if x is None else x
    return {"action": "play", "plan": [{"slot": 0, "card": card, "cost": cost, "lane": lane, "to_ref": [x, y], "why": why, "rule": "r8"}]}


def test_attack_in_the_other_lane_is_held_when_our_weak_tower_is_cracked():
    out = advise.r31_guard_weak_tower(state(), KB, mem(), play())
    assert out["action"] == "hold" and out.get("r31") and "left tower" in out["why"]


def test_play_in_the_weak_lane_is_kept():
    p = play(lane="left")
    assert advise.r31_guard_weak_tower(state(), KB, mem(), p) is p


def test_enough_elixir_left_or_at_the_cap_goes_ahead():
    p = play()
    assert advise.r31_guard_weak_tower(state(elixir=9.2), KB, mem(), p) is p          # leaves 4.2
    assert advise.r31_guard_weak_tower(state(elixir=9.6), KB, mem(), p) is p          # cap


def test_healthy_towers_behind_on_crowns_or_early_are_untouched():
    p = play()
    assert advise.r31_guard_weak_tower(state(left=0.5), KB, mem(), p) is p
    m = mem(gone=("your_right",))
    assert advise.r31_guard_weak_tower(state(right=None), KB, m, p) is p                      # behind 0-1: chase rules decide
    assert advise.r31_guard_weak_tower(state(t=20.0), KB, mem(t=20.0), p) is p


def test_one_tower_each_the_last_tower_is_guarded():
    m = mem(gone=("your_right", "enemy_left"))
    out = advise.r31_guard_weak_tower(state(left=0.25, right=None), KB, m, play(lane="right"))
    assert out["action"] == "hold"


def test_unread_tower_spells_override_and_last_stand_are_exempt():
    p = play()
    assert advise.r31_guard_weak_tower(state(right=None), KB, mem(), p) is p                  # unread, not known down
    sp = play(card="Arrows", cost=3, why="enemy right tower is at 10%", y=200)
    assert advise.r31_guard_weak_tower(state(elixir=5.0), KB, mem(), sp) is sp
    ov = play(why="OVERRIDE: enemy right tower has 40 hp")
    assert advise.r31_guard_weak_tower(state(), KB, mem(), ov) is ov
    p3 = play(why="plan P3 last stand: losing the tiebreak")
    assert advise.r31_guard_weak_tower(state(), KB, mem(), p3) is p3


def test_defence_in_the_other_lane_is_kept():
    enemy = {"x": advise.LANE_X["right"], "y": 450, "type": "Knight", "team": "enemy"}
    p = play(card="Knight", cost=3, why="1 Knight in the right lane", y=520)
    assert advise.r31_guard_weak_tower(state(elixir=5.0, enemies=[enemy]), KB, mem(), p) is p


def test_multi_card_plan_keeps_the_rest():
    out = play(lane="left", card="Knight", cost=3, why="1 enemy unit in the left lane", y=520)
    out["plan"].append({"slot": 1, "card": "Giant", "cost": 5, "lane": "right", "to_ref": [412, 430], "why": "push", "rule": "x"})
    res = advise.r31_guard_weak_tower(state(elixir=8.0), KB, mem(), out)
    assert res["action"] == "play" and [p["card"] for p in res["plan"]] == ["Knight"] and res["r31_dropped"] == ["Giant"]


def test_switch_off_returns_the_same_object():
    p = play()
    old = advise.R31_GATE
    try:
        advise.R31_GATE = False
        assert advise.r31_guard_weak_tower(state(), KB, mem(), p) is p
    finally:
        advise.R31_GATE = old


def bank_state(elixir=6.0, t=150.0, enemies=()):
    return state(left=0.9, right=0.9, elixir=elixir, t=t, enemies=enemies)


def test_r33_behind_late_banks_a_lone_attack():
    m = mem(gone=("your_left",), t=150.0)
    out = advise.r33_bank_push(bank_state(), KB, m, play(card="Battle Ram", cost=4, why="plan P3 last stand"))
    assert out["action"] == "hold" and out.get("r33")


def test_r33_not_when_level_rich_early_or_defending():
    p = play(card="Battle Ram", cost=4, why="plan P3 last stand")
    assert advise.r33_bank_push(bank_state(), KB, mem(t=150.0), p) is p                           # level
    m = mem(gone=("your_left",), t=150.0)
    assert advise.r33_bank_push(bank_state(elixir=8.2), KB, m, p) is p
    assert advise.r33_bank_push(bank_state(t=100.0), KB, m, p) is p
    assert advise.r33_bank_push(bank_state(t=190.0), KB, m, p) is p
    enemy = {"x": advise.LANE_X["right"], "y": 450, "type": "Knight", "team": "enemy"}
    assert advise.r33_bank_push(bank_state(enemies=[enemy]), KB, m, p) is p
    old = advise.R33_GATE
    try:
        advise.R33_GATE = False
        assert advise.r33_bank_push(bank_state(), KB, m, p) is p
    finally:
        advise.R33_GATE = old


def test_r32_switch_exists():
    assert isinstance(advise.R32_OPENING_ONE, bool)
