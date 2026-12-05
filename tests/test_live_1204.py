"""2026-12-04 fixes from the live match 20261204-154032: Arrows lead, unnamed hand card named from the cycle."""
import advise


def _st(t, hand):
    return {"status": "ok", "in_match": True, "match": 1, "t": t,
            "hand": [{"slot": i, "state": "empty"} if h is None else {"slot": i, "state": "card", "card": h[0], "cost": h[1]} for i, h in enumerate(hand)]}


def test_arrows_travel_includes_the_measured_extra():
    x, y = 410, 324
    base = advise.math.dist(advise._tp(*advise.KING_XY), advise._tp(x, y)) / advise.SPELL_SPEED_TPS["Arrows"]
    assert abs(advise.spell_travel_s("Arrows", x, y) - (base + 0.75)) < 1e-9
    assert advise.spell_travel_s("Fireball", x, y) == advise.math.dist(advise._tp(*advise.KING_XY), advise._tp(x, y)) / advise.SPELL_SPEED_TPS["Fireball"]


def test_unnamed_card_after_a_play_is_named_from_the_cycle():
    mem = {}
    full = [("Knight", 3), ("Musketeer", 4), ("Arrows", 3), ("Bomber", 2)]
    advise.cycle_hand(_st(1.0, full), mem)
    # Cannon was seen earlier and left the hand
    mem["cyc"]["out"].append("Cannon"); mem["cyc"]["cost"]["Cannon"] = 3
    advise._cycle_note_plays(_st(2.0, full), mem, {"plan": [{"slot": 0}]})          # Knight played from slot 0
    st = advise.cycle_hand(_st(2.5, [(None, 3), ("Musketeer", 4), ("Arrows", 3), ("Bomber", 2)]), mem)
    assert st["hand"][0]["card"] == "Cannon" and st["hand"][0]["name_inferred"]    # not Knight (just left), not Arrows (in hand)
    assert "Knight" in mem["cyc"]["out"]


def test_name_flicker_keeps_the_card_and_cost_contradiction_does_not():
    mem = {}
    full = [("Knight", 3), ("Musketeer", 4), ("Arrows", 3), ("Bomber", 2)]
    advise.cycle_hand(_st(1.0, full), mem)
    st = advise.cycle_hand(_st(1.3, [(None, 3), ("Musketeer", 4), ("Arrows", 3), ("Bomber", 2)]), mem)
    assert st["hand"][0]["card"] == "Knight"
    st = advise.cycle_hand(_st(1.6, [(None, 5), ("Musketeer", 4), ("Arrows", 3), ("Bomber", 2)]), mem)
    assert st["hand"][0]["card"] is None


def test_nothing_is_guessed_without_a_cost_or_with_two_candidates():
    mem = {}
    advise.cycle_hand(_st(1.0, [("Knight", 3), ("Musketeer", 4), ("Bomber", 2), ("Valkyrie", 4)]), mem)
    mem["cyc"]["out"] += ["Cannon", "Arrows"]; mem["cyc"]["cost"].update({"Cannon": 3, "Arrows": 3})
    advise._cycle_note_plays(_st(2.0, []), mem, {"plan": [{"slot": 0}]})
    st = advise.cycle_hand(_st(2.4, [(None, 3), ("Musketeer", 4), ("Bomber", 2), ("Valkyrie", 4)]), mem)
    assert st["hand"][0]["card"] is None                       # Cannon or Arrows: queue not fully known
    st = advise.cycle_hand(_st(2.6, [(None, None), ("Musketeer", 4), ("Bomber", 2), ("Valkyrie", 4)]), mem)
    assert st["hand"][0]["card"] is None


def test_cannon_is_kept_for_their_giant_when_only_goblins_come():
    import cardlogic as cl
    from tests.test_cardlogic import KB, grp, top
    gob = [{"type": "Goblins", "x": 400, "y": 450, "team": "enemy"}, {"type": "Goblins", "x": 410, "y": 455, "team": "enemy"}]
    hand = ("Cannon", "Knight", "Valkyrie", "Bomber")
    try:
        cl.OPP_BUILDING_TARGETERS = set()
        s0, _ = cl.score_defender(cl.profile("Cannon", KB), grp(gob), None)
        cl.OPP_BUILDING_TARGETERS = {"Giant"}
        s1, why = cl.score_defender(cl.profile("Cannon", KB), grp(gob), None)
        assert abs(s1 - (s0 - cl.SAVE_BUILDING_PENALTY)) < 1e-9 and any("kept in hand" in w for w in why)
        assert top(hand, gob)[0].card != "Cannon"
        giant = [{"type": "Giant", "x": 160, "y": 430, "team": "enemy"}]
        assert top(hand, giant, lane="left")[0].card == "Cannon"          # the Giant itself still gets the building
    finally:
        cl.OPP_BUILDING_TARGETERS = set()


def test_refused_vote_keeps_the_name_only_when_it_is_still_the_best_candidate():
    from clash_recorder import track_typing as tt
    old = {"type": "Giant", "type_p": 0.9, "type_src": "svm"}
    same = tt._merge_guess(old, {"type": None, "type_p": 0.0, "type_src": "svm", "candidates": [["Giant", 0.45], ["Knight", 0.2]]})
    assert same["type"] == "Giant" and same["type_held"]
    other = tt._merge_guess(old, {"type": None, "type_p": 0.0, "type_src": "svm", "candidates": [["Goblins", 0.45], ["Giant", 0.2]]})
    assert other["type"] is None
    new = tt._merge_guess(old, {"type": "Goblins", "type_p": 0.85, "type_src": "svm", "candidates": [["Goblins", 0.85]]})
    assert new["type"] == "Goblins"


def _r21_state(el, enemy_y=None, rate=0.0, t=30.0):
    return {"status": "ok", "in_match": True, "t": t, "elixir": el,
            "enemy_units": [] if enemy_y is None else [{"x": 170, "y": enemy_y, "team": "enemy"}],
            "hp_loss_rate": {"your_left": rate, "your_right": 0.0, "your_king": 0.0}}


def _plan(*cards):
    return {"action": "play", "plan": [{"card": c, "cost": k, "slot": i, "why": w} for i, (c, k, w) in enumerate(cards)]}


def test_r21_holds_an_optional_play_that_would_leave_less_than_the_reserve():
    out = advise.r21_reserve_gate(_r21_state(5.5), {}, _plan(("Musketeer", 4, "a surviving unit is at the bridge")))
    assert out["action"] == "hold" and "round 21 reserve" in out["why"]
    out = advise.r21_reserve_gate(_r21_state(7.0), {}, _plan(("Battle Ram", 4, "push"), ("Knight", 3, "support")))
    assert [p["card"] for p in out["plan"]] == ["Battle Ram"] and out["r21_dropped"] == ["Knight"]


def test_r21_never_touches_defence_the_cap_double_elixir_room_or_a_tower_finisher():
    plan = _plan(("Knight", 3, "defence"))
    assert advise.r21_reserve_gate(_r21_state(3.0, enemy_y=advise.THREAT_Y + 5), {}, plan) is plan      # enemy at the bridge
    assert advise.r21_reserve_gate(_r21_state(3.0, rate=40.0), {}, plan) is plan                        # tower under fire
    assert advise.r21_reserve_gate(_r21_state(9.6), {}, _plan(("Valkyrie", 4, "opening"), ("Knight", 3, "x"), ("Bomber", 2, "x"))) is not None
    assert advise.r21_reserve_gate(_r21_state(9.6), {}, plan) is plan                                   # at the cap
    assert advise.r21_reserve_gate(_r21_state(5.0, t=130.0), {}, plan) is plan                          # double elixir: reserve 2
    fin = _plan(("Arrows", 3, "OVERRIDE: enemy left tower has 54 hp; Arrows does 75 to a crown tower"))
    assert advise.r21_reserve_gate(_r21_state(3.2), {}, fin) is fin


def test_r21_forgets_the_answer_of_a_play_it_dropped():
    ans = {"cards": ["Knight"], "t": 30.0}
    mem = {"answers": [ans]}
    out = advise.r21_reserve_gate(_r21_state(4.0), mem, _plan(("Knight", 3, "x")), [ans])
    assert out["action"] == "hold" and mem["answers"] == []


def test_arrows_on_units_it_cannot_kill_is_chip_not_value():
    import cardlogic as cl
    from tests.test_cardlogic import KB
    sp = cl.profile("Arrows", KB)
    assert cl.unit_stake({"type": "Minions", "hp": 1.0}, sp, KB)[1] == 1.0
    assert cl.unit_stake({"type": "Barbarians", "hp": 1.0}, sp, KB)[1] < 0.25
    assert cl.unit_stake({"type": "Valkyrie", "hp": 1.0}, sp, KB)[1] < 0.1
    assert "Cannon" not in cl.profile("P.E.K.K.A", KB).hard and "Cannon" in cl.profile("Mini P.E.K.K.A", KB).hard


def _r22_state():
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).parent))
    import test_round20 as r
    barbs = [r.unit(400 + 8 * i, 345 + 6 * i, "Barbarians", tid=10 + i) for i in range(4)]
    lone = [r.unit(150, 350, None, tid=3)]
    return r, barbs, lone


def test_the_lane_with_the_swarm_gets_the_card_not_the_lane_with_one_unit():
    """183209_m3 163 s: Knight went left for an untyped unit while 4 Barbarians crossed on the right."""
    r, barbs, lone = _r22_state()
    state = r.st(5.0, enemies=barbs + lone, t=163.0)
    advise.R22_GATE = False
    try:
        base = advise.advise(state, r.KB, 1.0, {})
    finally:
        advise.R22_GATE = True
    out = advise.advise(state, r.KB, 1.0, {})
    assert out["action"] == "play" and out["plan"][0]["lane"] == "right"
    if base["action"] == "play" and base["plan"][0]["lane"] == "left":
        assert out.get("r22") and "lane priority" in out["plan"][0]["why"]


def test_lane_priority_leaves_an_even_board_and_a_single_lane_alone():
    r, barbs, lone = _r22_state()
    for enemies in (barbs, lone, barbs[:1] + lone):
        state = r.st(6.0, enemies=enemies, t=163.0)
        out = advise.advise(state, r.KB, 1.0, {})
        assert not out.get("r22")


def test_lane_priority_swaps_a_plan_aimed_at_the_small_lane():
    r, barbs, lone = _r22_state()
    state = r.st(5.0, enemies=barbs + lone, t=163.0)
    plan = {"action": "play", "plan": [{"card": "Knight", "slot": 0, "cost": 3, "lane": "left", "to_ref": [150, 620], "why": "1 enemy unit(s) in the left lane"}]}
    out = advise.r22_lane_priority(state, r.KB, 1.0, {}, plan, [])
    assert out.get("r22") and out["plan"][0]["lane"] == "right"


def test_the_timer_fallback_keeps_four_elixir_and_waits_twenty_seconds():
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).parent))
    import play
    import test_play_round5 as r
    assert play.FALLBACK_SPARE == 4.0 and play.FALLBACK_GAP_S == 20.0
    hand = ["Knight", "Archers", "Knight", "Arrows"]

    def run(elixir, last=-1e9):
        ex, _ = r.make(r.FakeBackend())
        ex.in_match_seen, ex.match_key, ex.match_t0, ex.last_fallback_t = True, None, 0.0, last
        for s in (0, 2, 3):
            ex.slot_played[s] = 90.0
        return ex._fallback_plan(r.state(elixir=elixir, enemies=[], hand=hand), elixir, 100.0)

    assert not run(6.0)                    # the 6.0-elixir timer plays of 183209_m3
    assert run(7.0)
    assert not run(8.0, last=85.0)         # 15 s after the last one


def test_a_toast_holding_the_foreground_does_not_stop_play_when_the_game_is_not_covered():
    """191820_m1 29-78 s: 'New notification' held the foreground, 7 focus attempts failed, nothing was played for 49 s."""
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).parent))
    import test_play_round5 as r

    class Toast(r.FakeBackend):
        covered = False

        def foreground_root(self):
            return 99

        def game_uncovered(self, hwnd):
            return not self.covered

    def run(covered):
        be = Toast()
        be.covered = covered
        ex, log = r.make(be)
        ex.focus = True
        ex.in_match_seen, ex.match_key, ex.match_t0 = True, None, 0.0
        for s in (0, 2, 3):
            ex.slot_played[s] = 90.0
        st = r.state(elixir=8.0, enemies=[], hand=["Knight", "Archers", "Knight", "Arrows"])
        outs = [r.tk(ex, st, 100.0 + 0.1 * i) for i in range(4)]
        return outs, log

    outs, log = run(False)
    assert outs[0]["why"] == "bringing the game window to the front"
    assert any(o["result"] == "played" for o in outs[1:]) and any(e.get("event") == "play_unfocused" for e in log)
    outs, _ = run(True)                                     # another window really is on top of the game: still nothing
    assert all(o["result"] == "skip" for o in outs)


def test_a_support_card_keeps_three_elixir_and_waits_while_the_other_lane_is_crossed():
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).parent))
    import test_round20 as r

    def sup(lane="right"):
        return {"action": "play", "plan": [{"card": "Knight", "slot": 3, "cost": 3, "lane": lane, "to_ref": [412, 556],
                                            "why": "round 18 support: our Battle Ram in the right lane"}]}

    assert advise.r23_support_gate(r.st(3.9), {}, sup())["action"] == "hold"                       # 191820_m4 31.9 s: would leave 0.9
    assert advise.r23_support_gate(r.st(6.5), {}, sup())["action"] == "play"
    skel = [r.unit(150, 370, "Skeletons", tid=1), r.unit(160, 388, "Skeletons", tid=2)]
    assert advise.r23_support_gate(r.st(8.0, enemies=skel), {}, sup())["action"] == "hold"         # the other lane is crossed
    assert advise.r23_support_gate(r.st(8.0, enemies=skel), {}, sup("left"))["action"] == "play"   # same lane: the support is the defence
    assert advise.r23_support_gate(r.st(9.6, enemies=skel), {}, sup())["action"] == "play"         # at the cap
    assert advise.r23_support_gate(r.st(5.2), {}, sup())["action"] == "hold" and advise.r23_support_gate(r.st(5.2, t=200.0), {}, sup())["action"] == "play"   # double elixir keeps 2
    d = {"action": "play", "plan": [{"card": "Knight", "slot": 3, "cost": 3, "lane": "left", "to_ref": [150, 620], "why": "1 Giant in the left lane"}]}
    assert advise.r23_support_gate(r.st(3.0), {}, d)["action"] == "play"                           # a defence is never held
