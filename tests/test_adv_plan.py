"""2026-12-05 match-phase game plan (adv_plan.apply): phase / situation and the five rules, on synthetic states."""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import adv_plan  # noqa: E402
import advise  # noqa: E402

KB = json.loads((ROOT / "cards.json").read_text(encoding="utf-8"))
WIN = {"left": 555, "top": 0, "width": 730, "height": 1200, "screen_w": 1920, "screen_h": 1200}
HAND = ["Bomber", "Battle Ram", "Valkyrie", "Knight"]
FULL = {"your_left": 1.0, "your_right": 1.0, "enemy_left": 1.0, "enemy_right": 1.0}


def st(elixir, t=100.0, towers=None, enemies=(), hand=HAND, rate=None, abs_=None, game_t=None):
    s = {"status": "ok", "in_match": True, "match": 7, "t": t, "elixir": elixir, "window": WIN,
         "hand": [{"slot": i, "state": "card", "card": c} for i, c in enumerate(hand)],
         "towers": {**FULL, **(towers or {})}, "towers_abs": abs_ or {}, "hp_loss_rate": rate or {},
         "enemy_units": [dict(u) for u in enemies], "friendly_units": []}
    if game_t is not None:
        s["game_t"] = game_t
    return s


def unit(x, y, typ=None):
    return {"team": "enemy", "x": x, "y": y, "type": typ, "stale": False, "vx": 0.0, "vy": 30.0, "age_s": 4.0}


def play(card, cost, lane="left", x=170, y=475, why="1 enemy unit(s) in the left lane", slot=0, rule="test"):
    return advise._finish_r8([advise._r8_mkplay(slot, card, cost, lane, x, y, why, rule, WIN, 1.0)], 6.0, None)


def hold(why="no threat; save for a push or an answer"):
    return {"action": "hold", "why": why}


# ---- phase and situation ------------------------------------------------------------------------------------------------------------------

def test_phase_uses_the_game_clock_when_the_recorder_has_it():
    assert [adv_plan.phase_of(c) for c in (5, 60, 119.9, 120, 179.9, 180, 290)] == ["opening", "single", "single", "double", "double", "overtime", "overtime"]
    assert adv_plan.clock(st(5, t=112.0, game_t=121.8)) == 121.8 and adv_plan.clock(st(5, t=112.0)) == 112.0
    assert adv_plan.classify(st(5, t=112.0, game_t=121.8), {})["phase"] == "double"


def test_situation_is_crowns_first_then_tower_health():
    assert adv_plan.classify(st(5), {})["situation"] == "level"
    i = adv_plan.classify(st(5, towers={"your_left": 0.6, "your_right": 0.9}), {})
    assert (i["situation"], i["basis"]) == ("behind", "hp")
    assert adv_plan.classify(st(5, towers={"enemy_left": 0.7}), {})["situation"] == "ahead"
    assert adv_plan.classify(st(5, towers={"enemy_left": 0.8}), {})["situation"] == "level"          # under SIT_HP
    i = adv_plan.classify(st(5, towers={"enemy_left": 0.0, "your_left": 0.2, "your_right": 0.2}), {})
    assert (i["situation"], i["basis"], i["crowns"]) == ("ahead", "crowns", (1, 0))


def test_an_unread_tower_is_down_only_after_a_low_reading_and_a_delay():
    mem = {}
    adv_plan.classify(st(5, t=50, towers={"your_left": 0.2}), mem)
    assert adv_plan.classify(st(5, t=51, towers={"your_left": None}), mem)["crowns"] == (0, 0)       # just unread
    assert adv_plan.classify(st(5, t=55, towers={"your_left": None}), mem)["crowns"] == (0, 1)       # unread for 3 s after 20 %
    mem = {}
    adv_plan.classify(st(5, t=50, towers={"your_left": 0.9}), mem)
    i = adv_plan.classify(st(5, t=60, towers={"your_left": None}), mem)
    assert i["crowns"] == (0, 0) and i["situation"] == "level"                                        # a healthy tower that went unread is not a crown
    assert adv_plan.classify(st(5, t=3, towers={"your_left": 0.9}), mem)["crowns"] == (0, 0)          # new match (clock went back): memory reset
    assert mem["plan"]["seen"]["your_left"] == 0.9


def test_out_is_returned_untouched_when_no_rule_fires():
    for out in (hold(), play("Knight", 3), {"action": "wait", "why": "not in a battle"}):
        assert adv_plan.apply(st(6.0), KB, 1.0, {}, out) is out
    bad = st(6.0)
    bad["status"] = "window_not_found"
    out = hold()
    assert adv_plan.apply(bad, KB, 1.0, {}, out) is out


# ---- P1 lead guard ------------------------------------------------------------------------------------------------------------------------

AHEAD = {"enemy_left": 0.0}


def test_p1_holds_a_new_push_in_the_last_30_s_when_ahead_on_crowns():
    ram = play("Battle Ram", 4, "right", 412, 422, "round 13 win-condition starvation", slot=1)
    out = adv_plan.apply(st(6.0, t=155.0, towers=AHEAD), KB, 1.0, {}, ram)
    assert out["action"] == "hold" and out["rule"] == "plan_lead" and "Battle Ram" in out["why"]
    assert adv_plan.apply(st(6.0, t=140.0, towers=AHEAD), KB, 1.0, {}, ram) is ram                    # not yet the last 30 s
    assert adv_plan.apply(st(6.0, t=155.0), KB, 1.0, {}, ram) is ram                                  # level: push
    hp_lead = {"enemy_left": 0.3}
    assert adv_plan.apply(st(6.0, t=155.0, towers=hp_lead), KB, 1.0, {}, ram) is ram                  # a health lead does not end the match at 3:00


def test_p1_keeps_answers_and_finishers_and_drops_only_the_win_condition():
    barbs = [unit(170, 400, "Barbarians"), unit(180, 405, "Barbarians")]
    knight = play("Knight", 3)
    s = st(6.0, t=160.0, towers=AHEAD, enemies=barbs)
    assert adv_plan.apply(s, KB, 1.0, {}, knight) is knight
    s2 = st(6.0, t=160.0, towers=AHEAD, rate={"your_left": 30.0})                                     # tower under fire, attacker unseen
    assert adv_plan.apply(s2, KB, 1.0, {}, knight) is knight
    fin = play("Arrows", 3, "right", 412, 214, "OVERRIDE: enemy right tower has 54 hp; Arrows does 75 to a crown tower")
    assert adv_plan.apply(st(6.0, t=160.0, towers=AHEAD), KB, 1.0, {}, fin) is fin
    ram = play("Battle Ram", 4, "right", 412, 422, "tempo", slot=1)
    assert adv_plan.apply(s, KB, 1.0, {}, ram)["action"] == "hold"                                    # a ram is not an answer to Barbarians
    both = advise._finish_r8(knight["plan"] + ram["plan"], 8.0, None)
    out = adv_plan.apply(s, KB, 1.0, {}, both)
    assert [p["card"] for p in out["plan"]] == ["Knight"] and out["plan_dropped"] == ["Battle Ram"] and out["card"] == "Knight"


def test_p1_overtime_tiebreak_lead_defends_only_in_the_last_30_s():
    ram = play("Battle Ram", 4, "right", 412, 422, "tempo", slot=1)
    lead = {"your_left": 1500, "your_right": 1800, "enemy_left": 900, "enemy_right": 2000}
    assert adv_plan.apply(st(6.0, t=275.0, abs_=lead), KB, 1.0, {}, ram)["rule"] == "plan_lead"
    assert adv_plan.apply(st(6.0, t=240.0, abs_=lead), KB, 1.0, {}, ram) is ram
    close = {**lead, "enemy_left": 1400}
    assert adv_plan.apply(st(6.0, t=275.0, abs_=close), KB, 1.0, {}, ram) is ram                      # 100 hp is inside the reading error
    chip = play("Arrows", 3, "left", 170, 214, "overtime tiebreak, crowns 0-0: Arrows chips the weakest enemy tower")
    assert adv_plan.apply(st(6.0, t=275.0, abs_=lead), KB, 1.0, {}, chip) is chip


def test_p1_forgets_the_answer_note_of_the_play_it_dropped():
    ans = {"cards": ["Battle Ram"], "t": 155.0, "lane": "right"}
    old = {"cards": ["Knight"], "t": 150.0, "lane": "left"}
    mem = {"answers": [old, ans]}
    ram = play("Battle Ram", 4, "right", 412, 422, "tempo", slot=1)
    assert adv_plan.apply(st(6.0, t=155.0, towers=AHEAD), KB, 1.0, mem, ram)["action"] == "hold"
    assert mem["answers"] == [old] and mem["plan"]["fired"] == {"p1_lead": 1}


# ---- P2 tiny threat -----------------------------------------------------------------------------------------------------------------------

def test_p2_leaves_a_lone_small_unit_to_a_healthy_tower():
    knight = play("Knight", 3)
    out = adv_plan.apply(st(6.0, enemies=[unit(170, 400, "Spear Goblins")]), KB, 1.0, {}, knight)
    assert out["action"] == "hold" and out["rule"] == "plan_tiny" and "tower answers" in out["why"]
    out = adv_plan.apply(st(6.0, enemies=[unit(170, 400, "Skeletons"), unit(176, 404, "Skeletons")]), KB, 1.0, {}, play("Valkyrie", 4, slot=2))
    assert out["action"] == "hold"


def test_p2_never_touches_a_real_or_unknown_threat_a_low_tower_or_overtime():
    knight = play("Knight", 3)
    for enemies in ([unit(170, 400, None)],                                                    # untyped: could be anything
                    [unit(170, 400, "Spear Goblins"), unit(170, 300, "Giant")],                # a tank behind it
                    [unit(170, 400, "Skeletons")] * 4,                                         # worth more than TINY_VALUE
                    [unit(170, 400, "Mini P.E.K.K.A")]):
        assert adv_plan.apply(st(6.0, enemies=enemies), KB, 1.0, {}, knight) is knight
    gob = [unit(170, 400, "Spear Goblins")]
    assert adv_plan.apply(st(6.0, enemies=gob, towers={"your_left": 0.4}), KB, 1.0, {}, knight) is knight       # low tower: every hit counts
    assert adv_plan.apply(st(6.0, enemies=gob, towers={"your_left": None}), KB, 1.0, {}, knight) is knight      # unread tower
    assert adv_plan.apply(st(6.0, t=200.0, enemies=gob), KB, 1.0, {}, knight) is knight                         # overtime: one hit can decide
    assert adv_plan.apply(st(9.6, enemies=gob), KB, 1.0, {}, knight) is knight                                  # at the cap


def test_p2_keeps_cheap_answers_win_conditions_support_and_finishers():
    gob = [unit(170, 400, "Spear Goblins")]
    s = st(6.0, enemies=gob)
    bomber = play("Bomber", 1, why="cheap answer")                                                   # cost <= value + margin
    assert adv_plan.apply(s, KB, 1.0, {}, bomber) is bomber
    ram = play("Battle Ram", 4, "right", 412, 422, "tempo", slot=1)
    assert adv_plan.apply(s, KB, 1.0, {}, ram) is ram
    sup = play("Bomber", 2, why="round 18 support: our Battle Ram in the left lane")
    assert adv_plan.apply(s, KB, 1.0, {}, sup) is sup
    fin = play("Arrows", 3, "right", 412, 214, "OVERRIDE: enemy right tower has 54 hp; Arrows does 75 to a crown tower")
    assert adv_plan.apply(s, KB, 1.0, {}, fin) is fin


# ---- P3 last stand ------------------------------------------------------------------------------------------------------------------------

BEHIND = {"your_right": 0.0, "enemy_left": 0.6}


def test_p3_sends_the_win_condition_at_the_weaker_tower_when_behind_with_30_s_left():
    mem = {"r8": {"wc_t": None, "plays": []}}
    out = adv_plan.apply(st(4.2, t=152.0, towers=BEHIND), KB, 1.0, mem, hold())
    assert out["action"] == "play" and out["card"] == "Battle Ram" and out["lane"] == "left" and out["rule"] == "plan_allin"
    assert out["to_ref"][1] >= advise.RIVER_Y and out["slot"] == 1 and mem["r8"]["wc_t"] == 152.0
    assert adv_plan.apply(st(4.2, t=153.0, towers=BEHIND), KB, 1.0, mem, hold())["action"] == "hold"            # one card per 2 s
    out = adv_plan.apply(st(4.2, t=155.0, towers=BEHIND, hand=["Bomber", "Arrows", "Valkyrie", "Cannon"]), KB, 1.0, mem, hold())
    assert out["card"] == "Valkyrie"                                                                  # no win condition: the biggest troop, never a spell / building


def test_p3_does_not_override_a_play_or_a_hold_under_attack_and_not_before_the_last_30_s():
    knight = play("Knight", 3)
    assert adv_plan.apply(st(6.0, t=152.0, towers=BEHIND), KB, 1.0, {}, knight) is knight
    h = hold("threat in the left lane but nothing affordable")
    assert adv_plan.apply(st(4.2, t=152.0, towers=BEHIND, enemies=[unit(170, 420, "Giant")]), KB, 1.0, {}, h) is h
    assert adv_plan.apply(st(4.2, t=152.0, towers=BEHIND, rate={"your_left": 20.0}), KB, 1.0, {}, h) is h
    assert adv_plan.apply(st(4.2, t=100.0, towers=BEHIND), KB, 1.0, {}, h) is h
    assert adv_plan.apply(st(3.0, t=152.0, towers=BEHIND, hand=["Battle Ram", "Valkyrie", "Arrows", "Cannon"]), KB, 1.0, {}, h) is h   # nothing affordable


def test_p3_overtime_goes_all_in_when_the_tiebreak_is_being_lost():
    losing = {"your_left": 700, "your_right": 1800, "enemy_left": 1200, "enemy_right": 2000}
    out = adv_plan.apply(st(4.5, t=260.0, abs_=losing, towers={"enemy_left": 0.55, "your_left": 0.35}), KB, 1.0, {}, hold())
    assert out["rule"] == "plan_allin" and out["lane"] == "left" and "tiebreak" in out["why"]
    h = hold()
    assert adv_plan.apply(st(4.5, t=260.0, abs_={**losing, "your_left": None}), KB, 1.0, {}, h) is h            # unread hit points: no claim


# ---- P4 pressure --------------------------------------------------------------------------------------------------------------------------

def test_p4_pushes_when_behind_in_double_elixir_with_a_full_bank_and_an_empty_board():
    mem = {}
    out = adv_plan.apply(st(7.2, t=125.0, towers={"your_left": 0.0, "enemy_right": 0.7}), KB, 1.0, mem, hold())
    assert out["rule"] == "plan_press" and out["card"] == "Battle Ram" and out["lane"] == "right"
    assert adv_plan.apply(st(7.5, t=130.0, towers={"your_left": 0.0, "enemy_right": 0.7}), KB, 1.0, mem, hold())["action"] == "hold"   # 12 s gap
    out = adv_plan.apply(st(7.2, t=125.0, towers={"your_left": 0.3, "your_right": 1.0}), KB, 1.0, {}, hold())
    assert out["rule"] == "plan_press"                                                                # 0.7 of a tower behind on health


def test_p4_waits_in_single_elixir_below_7_with_troops_on_the_way_or_only_slightly_behind():
    tw = {"your_left": 0.0}
    h = hold()
    assert adv_plan.apply(st(7.2, t=90.0, towers=tw), KB, 1.0, {}, h) is h
    assert adv_plan.apply(st(6.5, t=125.0, towers=tw), KB, 1.0, {}, h) is h
    assert adv_plan.apply(st(7.2, t=125.0, towers=tw, enemies=[unit(412, 260, None)]), KB, 1.0, {}, h) is h
    assert adv_plan.apply(st(7.2, t=125.0, towers={"your_left": 0.7}), KB, 1.0, {}, h) is h
    assert adv_plan.apply(st(7.2, t=125.0, towers=tw, hand=["Bomber", "Knight", "Valkyrie", "Arrows"]), KB, 1.0, {}, h) is h


# ---- P5 no leak ---------------------------------------------------------------------------------------------------------------------------

def test_p5_never_sits_at_the_cap_and_plays_the_cheapest_troop_behind_the_weaker_tower():
    out = adv_plan.apply(st(9.8, t=40.0, towers={"your_right": 0.6, "enemy_right": 0.6}), KB, 1.0, {}, hold("round 8 opening hold"))
    assert out["rule"] == "plan_leak" and out["card"] == "Bomber" and out["lane"] == "right"
    assert out["to_ref"][1] > advise.MY_TOWER_Y and out["cost"] == 2
    out = adv_plan.apply(st(9.8, t=40.0, hand=["Cannon", "Arrows", "Battle Ram", "Knight"]), KB, 1.0, {}, hold())
    assert out["card"] == "Knight"                                                                    # never a building, a spell or the win condition
    out = adv_plan.apply(st(9.8, t=40.0, enemies=[unit(412, 300, None)]), KB, 1.0, {}, hold())
    assert out["lane"] == "right"                                                                     # the lane their troop walks down


def test_p5_thresholds_and_no_eligible_card():
    h = hold()
    assert adv_plan.apply(st(9.6, t=40.0), KB, 1.0, {}, h) is h                                       # 9.7 in single elixir
    assert adv_plan.apply(st(9.6, t=130.0), KB, 1.0, {}, h)["rule"] == "plan_leak"                    # 9.5 in double
    assert adv_plan.apply(st(10.0, t=40.0, hand=["Cannon", "Arrows", "Battle Ram", "Arrows"]), KB, 1.0, {}, h) is h
    w = {"action": "wait", "why": "hand or elixir unknown for this frame"}
    assert adv_plan.apply(st(10.0, t=40.0), KB, 1.0, {}, w) is w


def test_a_lead_hold_at_the_cap_is_not_turned_back_into_a_play():
    ram = play("Battle Ram", 4, "right", 412, 422, "elixir 9.9 is at the cap", slot=1)
    out = adv_plan.apply(st(9.9, t=160.0, towers=AHEAD), KB, 1.0, {}, ram)
    assert out["action"] == "hold" and out["rule"] == "plan_lead"
    knight = play("Knight", 3, why="elixir 9.9 is at the cap; spend the cheapest card")
    assert adv_plan.apply(st(9.9, t=160.0, towers=AHEAD), KB, 1.0, {}, knight) is knight              # a troop at the cap is fine when ahead


def test_switches_turn_every_rule_off():
    try:
        adv_plan.PLAN_GATE = False
        h = hold()
        assert adv_plan.apply(st(10.0, t=40.0), KB, 1.0, {}, h) is h
    finally:
        adv_plan.PLAN_GATE = True


import pytest as _pt


@_pt.fixture(autouse=True)
def _rules_on(monkeypatch):
    """Rules switched off in the live build are still tested here."""
    import adv_plan as _m
    monkeypatch.setattr(_m, 'P2_TINY', True)
    monkeypatch.setattr(_m, 'P5_LEAK', True)


# ---- P6 defend first (2026-12-06) ----
def test_p6_no_win_condition_at_the_bridge_while_a_tower_is_losing_hp_or_attackers_have_crossed():
    wb = play("Battle Ram", 4, lane="right", x=400, y=advise.RIVER_Y - 10, why="round 13 tempo: at the bridge")
    burning = st(5.0, rate={"your_right": 120.0})
    out = adv_plan.apply(burning, KB, 1.0, {}, wb)
    assert out["action"] == "hold" and "P6" in out["why"]
    crossed = st(5.0, enemies=[unit(400, advise.THREAT_Y + 40), unit(420, advise.THREAT_Y + 60)])
    assert adv_plan.apply(crossed, KB, 1.0, {}, wb)["action"] == "hold"
    assert adv_plan.apply(st(5.0), KB, 1.0, {}, wb)["action"] == "play"                                   # quiet board: it goes
    knight = play("Knight", 3, lane="right", x=400, y=475)
    assert adv_plan.apply(burning, KB, 1.0, {}, knight)["action"] == "play"                               # an answer is never held
    cp = play("Battle Ram", 4, lane="right", x=400, y=advise.RIVER_Y - 10, why="round 13 counter-push: behind our Knight")
    assert adv_plan.apply(burning, KB, 1.0, {}, cp)["action"] == "play"
