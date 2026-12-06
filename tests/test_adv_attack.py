"""adv_attack (2026-12-05): defended-lane hold (B), reinforcing an answered win condition (A), counter-push behind survivors (C).
Synthetic states only: the saved matches hold no hand names, so none of this is a replay."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
import advise  # noqa: E402
import adv_attack as aa  # noqa: E402
import test_round20 as r  # noqa: E402

KB = r.KB
HOLD = {"action": "hold", "why": "no threat, elixir 5.2; save for a push or an answer"}


def ap(state, kb, fs, mem, out, saved=None):
    res = aa.apply(state, kb, fs, mem, out, saved)
    assert "adv_attack_error" not in mem, mem.get("adv_attack_error")       # a swallowed exception must not pass for a hold
    return res


def ram_out(why="round 13 tempo: Battle Ram in the right lane"):
    return {"action": "play", "plan": [r.ram(why)]}


def friend(x, y, vy=-25.0, hp=0.8, typ="Knight"):
    return {"team": "friendly", "x": x, "y": y, "type": typ, "track_id": 50, "hp": hp, "stale": False, "vx": 0.0, "vy": vy, "age_s": 9.0}


def after_ram(mem, t=100.0, hand=r.HAND):
    """The ram goes down the right lane at t (nothing in the way) and is noted."""
    out = ap(r.st(6.5, hand=hand, t=t), KB, 1.0, mem, ram_out())
    assert out["action"] == "play" and mem["adv_attack"]["push"]["lane"] == "right"
    return mem


# ---- (B) defended lane ---------------------------------------------------------------------------------------------------------------------------
def test_ram_waits_when_two_units_guard_its_lane_or_both_lanes_are_guarded():
    two = [r.unit(420, 300, "Musketeer", 5, vy=0.0), r.unit(400, 250, "Knight", 6, vy=0.0)]
    mem = {}
    out = ap(r.st(7.0, enemies=two), KB, 1.0, mem, ram_out())
    assert out["action"] == "hold" and out["adv_attack"] == "defended" and "attack B" in out["why"]
    assert mem["adv_attack"]["push"] is None                                    # a ram that was held is not a push
    both = [r.unit(420, 300, "Musketeer", 5, vy=0.0), r.unit(150, 300, "Knight", 6, vy=0.0)]
    assert ap(r.st(7.0, enemies=both), KB, 1.0, {}, ram_out())["action"] == "hold"


def test_ram_is_not_held_in_an_open_lane_or_for_one_unit_round_26_could_not_avoid():
    assert ap(r.st(7.0), KB, 1.0, {}, ram_out())["action"] == "play"
    one = [r.unit(420, 300, "Musketeer", 5, vy=0.0)]
    assert ap(r.st(7.0, enemies=one), KB, 1.0, {}, ram_out())["action"] == "play"
    far = [r.unit(150, 300, "Knight", 5, vy=0.0), r.unit(160, 250, "Archers", 6, vy=0.0)]      # the OTHER lane is guarded, ours is open
    assert ap(r.st(7.0, enemies=far), KB, 1.0, {}, ram_out())["action"] == "play"


def test_defended_hold_exceptions_cap_counter_push_pocket_override_and_non_win_conditions():
    two = [r.unit(420, 300, "Musketeer", 5, vy=0.0), r.unit(400, 250, "Knight", 6, vy=0.0)]
    assert ap(r.st(9.2, enemies=two), KB, 1.0, {}, ram_out())["action"] == "play"
    cp = ram_out("cardlogic offence: counter-push: a surviving unit of ours is at the bridge in the right lane")
    assert ap(r.st(7.0, enemies=two), KB, 1.0, {}, cp)["action"] == "play"
    assert ap(r.st(7.0, enemies=two), KB, 1.0, {}, ram_out("OVERRIDE: finish"))["action"] == "play"
    pocket = ram_out()
    pocket["plan"][0]["r30"] = True
    assert ap(r.st(7.0, enemies=two), KB, 1.0, {}, pocket)["action"] == "play"
    knight = {"action": "play", "plan": [advise._r8_mkplay(3, "Knight", 3.0, "right", 412, 500, "1 Giant in the right lane", "", r.WIN, 1.0)]}
    assert ap(r.st(7.0, enemies=two), KB, 1.0, {}, knight)["action"] == "play"
    stale = [dict(u, stale=True) for u in two]
    assert ap(r.st(7.0, enemies=stale), KB, 1.0, {}, ram_out())["action"] == "play"


def test_defended_hold_ends_after_the_wait_and_puts_the_clocks_back():
    two = [r.unit(420, 300, "Musketeer", 5, vy=0.0), r.unit(400, 250, "Knight", 6, vy=0.0)]
    mem = {"r8": {"wc_t": 100.0}, "r18": {"push": {"t": 100.0, "lane": "right", "card": "Battle Ram", "n": 0, "spell": 0}}, "push_lane": "right"}
    out = ap(r.st(7.0, enemies=two, t=100.0), KB, 1.0, mem, ram_out(), {("r8", "wc_t"): 55.0, "push_lane": None})
    assert out["action"] == "hold"
    assert mem["r8"]["wc_t"] == 55.0 and "push_lane" not in mem and mem["r18"]["push"] is None
    assert ap(r.st(7.5, enemies=two, t=104.0), KB, 1.0, mem, ram_out())["action"] == "hold"
    assert ap(r.st(8.0, enemies=two, t=108.5), KB, 1.0, mem, ram_out())["action"] == "play"       # waited 8 s: it goes
    assert ap(r.st(8.0, enemies=two, t=110.0), KB, 1.0, mem, ram_out())["action"] == "play"       # and is not held again at once


def test_defended_hold_uses_its_own_clock_snapshot_when_none_is_passed():
    two = [r.unit(420, 300, "Musketeer", 5, vy=0.0), r.unit(400, 250, "Knight", 6, vy=0.0)]
    mem = {"r8": {"wc_t": 40.0}}
    ap(r.st(5.0, t=99.0), KB, 1.0, mem, dict(HOLD))            # previous tick: the snapshot is taken
    mem["r8"]["wc_t"] = 100.0                                        # this tick the rules planned the ram and reset its clock
    assert ap(r.st(7.0, enemies=two, t=100.0), KB, 1.0, mem, ram_out())["action"] == "hold"
    assert mem["r8"]["wc_t"] == 40.0


# ---- (A) reinforce -------------------------------------------------------------------------------------------------------------------------------
def test_an_answered_ram_gets_one_troop_at_the_bridge():
    mem = after_ram({})
    skel = [r.unit(410, 300, "Skeletons", 7), r.unit(420, 305, "Skeletons", 8), r.unit(400, 310, "Skeletons", 9)]
    out = ap(r.st(3.6, hand=["Bomber", "Arrows", "Valkyrie", "Knight"], enemies=skel, t=105.0), KB, 1.0, mem, dict(HOLD))
    assert out["action"] == "play" and out["card"] == "Bomber" and out["lane"] == "right" and out["plan"][0]["adv_attack"] == "reinforce"
    assert out["to_ref"][1] >= advise.RIVER_Y and out["to_ref"][0] > 290 and "attack A" in out["why"]
    assert mem["adv_attack"]["push"]["n"] == 1
    again = ap(r.st(4.5, hand=["Cannon", "Arrows", "Valkyrie", "Knight"], enemies=skel, t=106.5), KB, 1.0, mem, dict(HOLD))
    assert again["action"] == "hold"                                 # one card per push


def test_reinforcement_overrides_the_reserve_holds_and_picks_a_single_target_card_against_one_defender():
    mem = after_ram({})
    one = [r.unit(410, 300, "Mini P.E.K.K.A", 7)]
    held = {"action": "hold", "r23": True, "why": "round 23: support Knight would leave 1.0 elixir (keeps 2.5): hold"}
    out = ap(r.st(4.0, hand=["Bomber", "Arrows", "Cannon", "Knight"], enemies=one, t=105.0), KB, 1.0, mem, held)
    assert out["action"] == "play" and out["card"] == "Knight" and out["elixir_after_plan"] == 1.0


def test_no_reinforcement_without_defenders_elixir_window_or_a_plain_hold():
    one = [r.unit(410, 300, "Mini P.E.K.K.A", 7)]
    hand = ["Bomber", "Arrows", "Cannon", "Knight"]
    assert ap(r.st(4.0, hand=hand, t=105.0), KB, 1.0, after_ram({}), dict(HOLD))["action"] == "hold"                # nobody answered the ram
    assert ap(r.st(2.5, hand=hand, enemies=one, t=105.0), KB, 1.0, after_ram({}), dict(HOLD))["action"] == "hold"   # Bomber would leave 0.5
    assert ap(r.st(4.0, hand=hand, enemies=one, t=111.0), KB, 1.0, after_ram({}), dict(HOLD))["action"] == "hold"   # 11 s after the ram
    assert ap(r.st(4.0, hand=hand, enemies=one, t=105.0), KB, 1.0, {}, dict(HOLD))["action"] == "hold"              # no win condition out
    other_hold = {"action": "hold", "why": "threat in the left lane but nothing affordable; elixir 4.0"}
    assert ap(r.st(4.0, hand=hand, enemies=one, t=105.0), KB, 1.0, after_ram({}), other_hold) is other_hold
    only = ["Arrows", "Cannon", "Battle Ram", "Arrows"]                                                                    # no troop to send
    assert ap(r.st(8.0, hand=only, enemies=one, t=105.0), KB, 1.0, after_ram({}), dict(HOLD))["action"] == "hold"


def test_no_reinforcement_while_we_are_attacked():
    hand = ["Bomber", "Arrows", "Cannon", "Knight"]
    one = [r.unit(410, 300, "Mini P.E.K.K.A", 7)]
    crossing = one + [r.unit(150, 400, "Giant", 8)]                              # the other lane is under attack
    assert ap(r.st(5.0, hand=hand, enemies=crossing, t=105.0), KB, 1.0, after_ram({}), dict(HOLD))["action"] == "hold"
    deep = [r.unit(410, 470, "Mini P.E.K.K.A", 7)]                               # their unit is past our push, at our tower
    assert ap(r.st(5.0, hand=hand, enemies=deep, t=105.0), KB, 1.0, after_ram({}), dict(HOLD))["action"] == "hold"
    s = r.st(5.0, hand=hand, enemies=one, t=105.0, rate={"your_left": 30.0})     # a tower is losing health
    assert ap(s, KB, 1.0, after_ram({}), dict(HOLD))["action"] == "hold"


def test_a_ground_melee_card_is_not_sent_at_air_defenders():
    mem = after_ram({})
    air = [r.unit(410, 300, "Minions", 7), r.unit(420, 300, "Minions", 8), r.unit(400, 300, "Minions", 9)]
    out = ap(r.st(6.0, hand=["Knight", "Valkyrie", "Musketeer", "Cannon"], enemies=air, t=105.0), KB, 1.0, mem, dict(HOLD))
    assert out["action"] == "play" and out["card"] == "Musketeer"


def test_a_card_that_follows_the_ram_by_another_rule_counts_as_the_reinforcement():
    mem = after_ram({})
    sup = {"action": "play", "plan": [advise._r8_mkplay(0, "Bomber", 2.0, "right", 430, 420, "round 18 support: our Battle Ram", "r18_support", r.WIN, 1.0)]}
    ap(r.st(4.6, t=102.0), KB, 1.0, mem, sup)
    one = [r.unit(410, 300, "Mini P.E.K.K.A", 7)]
    assert ap(r.st(5.0, hand=["Arrows", "Cannon", "Valkyrie", "Knight"], enemies=one, t=105.0), KB, 1.0, mem, dict(HOLD))["action"] == "hold"


# ---- (C) counter-push ----------------------------------------------------------------------------------------------------------------------------
def test_ram_goes_behind_a_survivor_walking_up_the_lane():
    mem = {"r8": {"wc_t": 30.0}, "r18": {"push": None}}
    s = r.st(5.2, friends=[friend(170, 470)], t=100.0)
    out = ap(s, KB, 1.0, mem, dict(HOLD))
    assert out["action"] == "play" and out["card"] == "Battle Ram" and out["lane"] == "left" and out["plan"][0]["adv_attack"] == "counter_push"
    assert "counter-push" in out["why"] and out["to_ref"][0] < 290
    assert mem["r8"]["wc_t"] == 100.0 and mem["r18"]["push"]["lane"] == "left" and mem["adv_attack"]["push"]["lane"] == "left"
    r21 = {"action": "hold", "r21": True, "why": "round 21 reserve: Battle Ram would leave 1.2 elixir"}
    assert ap(s, KB, 1.0, {}, r21)["action"] == "play"


def test_no_counter_push_without_elixir_a_walking_survivor_or_the_ram():
    assert ap(r.st(4.8, friends=[friend(170, 470)]), KB, 1.0, {}, dict(HOLD))["action"] == "hold"                   # would leave 0.8
    assert ap(r.st(6.0, friends=[friend(170, 470, vy=0.0)]), KB, 1.0, {}, dict(HOLD))["action"] == "hold"           # a building / standing unit
    assert ap(r.st(6.0, friends=[friend(170, 470, hp=0.2)]), KB, 1.0, {}, dict(HOLD))["action"] == "hold"           # nearly dead
    assert ap(r.st(6.0, friends=[friend(170, 250)]), KB, 1.0, {}, dict(HOLD))["action"] == "hold"                   # already across
    assert ap(r.st(6.0, friends=[]), KB, 1.0, {}, dict(HOLD))["action"] == "hold"
    hand = ["Bomber", "Arrows", "Valkyrie", "Knight"]
    assert ap(r.st(6.0, hand=hand, friends=[friend(170, 470)]), KB, 1.0, {}, dict(HOLD))["action"] == "hold"


def test_no_counter_push_into_an_attack_a_guarded_lane_a_fallen_tower_or_other_holds():
    f = [friend(170, 470)]
    assert ap(r.st(6.0, friends=f, enemies=[r.unit(420, 420, "Knight", 3)]), KB, 1.0, {}, dict(HOLD))["action"] == "hold"
    guard = [r.unit(150, 300, "Musketeer", 5, vy=0.0), r.unit(170, 250, "Knight", 6, vy=0.0)]
    assert ap(r.st(6.0, friends=f, enemies=guard), KB, 1.0, {}, dict(HOLD))["action"] == "hold"
    s = r.st(6.0, friends=f)
    s["towers"]["enemy_left"] = 0.0
    assert ap(s, KB, 1.0, {}, dict(HOLD))["action"] == "hold"
    r27 = {"action": "hold", "r27": True, "why": "round 27: the opponent played Knight 2.0 s ago"}
    assert ap(r.st(6.0, friends=f), KB, 1.0, {}, r27) is r27
    bank = {"action": "hold", "why": "left lane: Giant has not reached the river yet; the building goes down when it does"}
    assert ap(r.st(6.0, friends=f), KB, 1.0, {}, bank) is bank
    mem = after_ram({}, t=95.0)                                                    # our ram went 5 s ago: no second one behind its own escort
    assert ap(r.st(6.0, friends=f, t=100.0), KB, 1.0, mem, dict(HOLD))["action"] == "hold"


# ---- plumbing ------------------------------------------------------------------------------------------------------------------------------------
def test_plays_and_other_states_pass_through_untouched_and_the_switch_turns_it_off():
    knight = {"action": "play", "plan": [advise._r8_mkplay(3, "Knight", 3.0, "left", 200, 470, "2 Archers in the left lane", "", r.WIN, 1.0)]}
    assert ap(r.st(7.0), KB, 1.0, {}, knight) is knight
    s = r.st(7.0)
    s["elixir"] = None
    assert ap(s, KB, 1.0, {}, HOLD) is HOLD
    two = [r.unit(420, 300, "Musketeer", 5, vy=0.0), r.unit(400, 250, "Knight", 6, vy=0.0)]
    aa.ADV_GATE = False
    try:
        o = ram_out()
        assert ap(r.st(7.0, enemies=two), KB, 1.0, {}, o) is o
    finally:
        aa.ADV_GATE = True


def test_a_new_match_forgets_the_push():
    mem = after_ram({})
    s = r.st(5.0, hand=["Bomber", "Arrows", "Cannon", "Knight"], enemies=[r.unit(410, 300, "Mini P.E.K.K.A", 7)], t=4.0)
    s["match"] = 21
    assert ap(s, KB, 1.0, mem, dict(HOLD))["action"] == "hold"


def test_after_the_whole_chain_the_result_is_still_a_valid_plan():
    """advise.advise followed by adv_attack.apply, the way it is meant to be wired."""
    mem = {}
    s = r.st(6.3, hand=["Bomber", "Battle Ram", "Valkyrie", "Knight"], friends=[friend(170, 470)], t=100.0)
    out = ap(s, KB, 1.0, mem, advise.advise(dict(s), KB, 1.0, mem))
    assert out["action"] in ("play", "hold") and "adv_attack_error" not in mem
    if out["action"] == "play":
        assert all(p.get("to_frame") and p.get("to_ref") for p in out["plan"])
