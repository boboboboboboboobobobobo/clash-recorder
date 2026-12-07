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
    other = old                                           # another best candidate: held for HOLD_VOTES votes (2026-12-05), then dropped
    for _ in range(tt.HOLD_VOTES + 1):
        other = tt._merge_guess(other, {"type": None, "type_p": 0.0, "type_src": "svm", "candidates": [["Goblins", 0.45], ["Giant", 0.2]]})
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


def test_a_card_that_measurably_loses_more_tower_is_swapped_for_a_better_one_in_hand():
    """Overnight 2026-12-05: Cannon was the first answer to Barbarians 76 times (543 hp lost on average), Valkyrie 35 times (315)."""
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).parent))
    import test_round20 as r
    barbs = [r.unit(140 + 8 * i, 400 + 6 * i, "Barbarians", tid=10 + i) for i in range(4)]
    hand = ["Cannon", "Valkyrie", "Musketeer", "Bomber"]
    state = r.st(7.0, hand=hand, enemies=barbs, t=120.0)
    old, advise._R24_TABLE = advise._R24_TABLE, {"Barbarians": {
        "Cannon": {"n": 76, "avg_loss": 543}, "Valkyrie": {"n": 35, "avg_loss": 315}, "Musketeer": {"n": 30, "avg_loss": 741},
        "Bomber": {"n": 40, "avg_loss": 731}}}
    try:
        for bad in ("Cannon", "Bomber", "Musketeer"):
            plan = {"action": "play", "plan": [{"card": bad, "slot": hand.index(bad), "cost": 3, "lane": "left", "to_ref": [150, 620],
                                                "why": "4 Barbarians in the left lane"}]}
            out = advise.r24_learned_gate(state, r.KB, 1.0, {}, plan, [])
            assert out.get("r24") and out["plan"][0]["card"] == "Valkyrie" and "round 24 learned" in out["plan"][0]["why"], bad
        good = {"action": "play", "plan": [{"card": "Valkyrie", "slot": 1, "cost": 4, "lane": "left", "to_ref": [150, 620], "why": "4 Barbarians"}]}
        assert not advise.r24_learned_gate(state, r.KB, 1.0, {}, good, []).get("r24")
        poor = r.st(3.0, hand=hand, enemies=barbs, t=120.0)                      # Valkyrie (4) is not affordable: the Cannon stays
        plan = {"action": "play", "plan": [{"card": "Cannon", "slot": 0, "cost": 3, "lane": "left", "to_ref": [150, 620], "why": "4 Barbarians"}]}
        assert not advise.r24_learned_gate(poor, r.KB, 1.0, {}, plan, []).get("r24")
        advise._R24_TABLE = {"Barbarians": {"Cannon": {"n": 3, "avg_loss": 900}, "Valkyrie": {"n": 35, "avg_loss": 315}}}
        assert not advise.r24_learned_gate(state, r.KB, 1.0, {}, plan, []).get("r24")     # 3 episodes are not evidence
        out = advise.advise(state, r.KB, 1.0, {})                                # whole chain still returns a plan
        assert out["action"] in ("play", "hold")
    finally:
        advise._R24_TABLE = old


def test_the_first_answer_meets_the_push_instead_of_waiting_at_the_tower():
    """Overnight 2026-12-05: Valkyrie dropped 80-160 px behind the push lost 325 hp of tower on average, within 80 px 110."""
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).parent))
    import test_round20 as r
    barbs = [r.unit(160 + 8 * i, 395 + 3 * i, "Barbarians", tid=10 + i) for i in range(4)]         # deepest at y 404
    st = r.st(7.0, hand=["Cannon", "Valkyrie", "Musketeer", "Bomber"], enemies=barbs, t=120.0)

    def plan(card, y, why="4 Barbarians in the left lane", rule="", lane="left"):
        return {"action": "play", "plan": [advise._r8_mkplay(1, card, 4.0, lane, 170, y, why, rule, r.WIN, 1.0)]}

    out = advise.r25_meet_gate(st, r.KB, 1.0, plan("Valkyrie", 560))
    q = out["plan"][0]
    assert q["r25"] and q["to_ref"] == [170, 474] and q["to_frame"] == advise.to_frame(170, 474, r.WIN, 1.0)       # 404 + 70
    out = advise.r25_meet_gate(st, r.KB, 1.0, plan("Bomber", 590))
    assert out["plan"][0]["to_ref"][1] == round(404 + 0.9 * 4.5 * advise.TILE_PX)                                   # inside its range
    assert not advise.r25_meet_gate(st, r.KB, 1.0, plan("Valkyrie", 485))["plan"][0].get("r25")                    # already close
    assert not advise.r25_meet_gate(st, r.KB, 1.0, plan("Cannon", 560))["plan"][0].get("r25")                      # a building
    assert not advise.r25_meet_gate(st, r.KB, 1.0, plan("Valkyrie", 560, rule="r18_kite"))["plan"][0].get("r25")
    assert not advise.r25_meet_gate(st, r.KB, 1.0, plan("Valkyrie", 560, lane="right"))["plan"][0].get("r25")      # nobody in that lane
    near = [r.unit(170, 520, "Barbarians", tid=1)]                                                                   # already at the tower
    assert not advise.r25_meet_gate(r.st(7.0, enemies=near), r.KB, 1.0, plan("Valkyrie", 560))["plan"][0].get("r25")


def _r26():
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).parent))
    import test_round20 as r
    return r


def test_the_battle_ram_goes_at_six_elixir_and_the_giant_still_waits():
    """359 Battle Rams: 807 dealt / 192 lost when sent at 6-7 elixir, 833 / 316 at 7-8, 635 / 194 at 8-9."""
    r = _r26()
    hand = ["Bomber", "Battle Ram", "Valkyrie", "Knight"]
    s = r.st(6.3, hand=hand, t=100.0)
    s["opponent"] = {"elixir_est": 6.0, "deploys_seen": 6, "last_deploy_t": 80.0, "last_deploy_x": 420, "last_deploy_cost": 3}
    out = advise.advise(dict(s), r.KB, 1.0, {})
    assert out["action"] == "play" and out["plan"][0]["card"] == "Battle Ram"
    advise.R26_GATE = False
    try:
        old = advise.advise(dict(s), r.KB, 1.0, {})
    finally:
        advise.R26_GATE = True
    assert old["action"] == "hold" or old["plan"][0]["card"] != "Battle Ram"
    low = advise.advise(dict(s, elixir=5.4), r.KB, 1.0, {})                    # 5.4 - 4 leaves less than 2
    assert low["action"] == "hold" or low["plan"][0]["card"] != "Battle Ram"


def test_a_win_condition_goes_to_the_lane_with_no_defenders():
    """Battle Ram into a lane with enemy units on their side: 460 hp of tower (n 68); into an empty lane: 868 (n 271)."""
    r = _r26()
    guard = [r.unit(420, 300, "Musketeer", tid=5, vy=0.0)]                      # on their side of the right lane
    s = r.st(7.0, enemies=guard, t=100.0)
    ram = {"action": "play", "plan": [r.ram("round 13 tempo: Battle Ram in the right lane")]}
    out = advise.r26_open_lane(s, r.KB, 1.0, {"push_lane": "right"}, ram)
    q = out["plan"][0]
    assert q["r26"] and q["lane"] == "left" and q["to_ref"][0] < 262 and "open lane" in q["why"]
    assert not advise.r26_open_lane(r.st(7.0, t=100.0), r.KB, 1.0, {}, ram)["plan"][0].get("r26")                  # nobody there: unchanged
    both = guard + [r.unit(150, 300, "Knight", tid=6, vy=0.0)]
    assert not advise.r26_open_lane(r.st(7.0, enemies=both, t=100.0), r.KB, 1.0, {}, ram)["plan"][0].get("r26")    # both lanes guarded
    push = guard + [r.unit(150, 450, "Giant", tid=7)]                                                              # the other lane is being attacked
    assert not advise.r26_open_lane(r.st(7.0, enemies=push, t=100.0), r.KB, 1.0, {}, ram)["plan"][0].get("r26")
    s2 = r.st(7.0, enemies=guard, t=100.0)
    s2["towers"]["enemy_left"] = 0.0                                                                                # that tower is already down
    assert not advise.r26_open_lane(s2, r.KB, 1.0, {}, ram)["plan"][0].get("r26")
    knight = {"action": "play", "plan": [advise._r8_mkplay(3, "Knight", 3.0, "right", 412, 500, "1 Giant in the right lane", "", r.WIN, 1.0)]}
    assert not advise.r26_open_lane(s, r.KB, 1.0, {}, knight)["plan"][0].get("r26")                                 # not a win condition


def _ram_state(r, recent, elixir=7.0, t=100.0, enemies=()):
    s = r.st(elixir, enemies=enemies, t=t)
    s["opponent"] = {"elixir_est": 5.0, "recent": recent}
    return s


def test_the_ram_avoids_the_lane_the_opponent_just_played_in_and_waits_while_they_are_busy():
    """359 Battle Rams: 965 dealt with no enemy play in the last 10 s, 391-464 when they had just played in that lane."""
    r = _r26()
    ram = lambda: {"action": "play", "plan": [r.ram("round 13 tempo: Battle Ram in the right lane")]}          # noqa: E731
    right = [{"t": 95.0, "x": 420, "cost": 4, "typed": True, "card": "Musketeer"}]
    out = advise.r27_opponent_plays(_ram_state(r, right), r.KB, 1.0, {}, ram())
    assert out["plan"][0]["r27"] and out["plan"][0]["lane"] == "left" and "round 27" in out["plan"][0]["why"]
    both = right + [{"t": 96.0, "x": 150, "cost": 3, "typed": True, "card": "Knight"}]
    mem = {"r8": {"wc_t": 100.0}, "push_lane": "right"}
    out = advise.r27_opponent_plays(_ram_state(r, both), r.KB, 1.0, mem, ram(), {("r8", "wc_t"): 40.0, "push_lane": None})
    assert out["action"] == "hold" and out["r27"] and "Knight" in out["why"]
    assert mem["r8"]["wc_t"] == 40.0 and "push_lane" not in mem                                                 # the ram's clocks went back
    assert advise.r27_opponent_plays(_ram_state(r, both, t=111.0), r.KB, 1.0, mem, ram())["action"] == "play"   # waited 10 s: it goes
    assert advise.r27_opponent_plays(_ram_state(r, both, elixir=9.5), r.KB, 1.0, {}, ram())["action"] == "play"  # at the cap
    old = [{"t": 85.0, "x": 420, "cost": 4, "typed": True, "card": "Musketeer"}]
    assert advise.r27_opponent_plays(_ram_state(r, old), r.KB, 1.0, {}, ram())["plan"][0].get("r27") is None     # 15 s ago: quiet
    assert advise.r27_opponent_plays(_ram_state(r, []), r.KB, 1.0, {}, ram())["plan"][0].get("r27") is None
    push = [r.unit(150, 450, "Giant", tid=7)]                                                                    # the other lane is under attack
    out = advise.r27_opponent_plays(_ram_state(r, right, enemies=push), r.KB, 1.0, {}, ram())
    assert out["action"] == "hold" or out["plan"][0]["lane"] == "right"
    knight = {"action": "play", "plan": [advise._r8_mkplay(3, "Knight", 3.0, "right", 412, 500, "1 Giant in the right lane", "", r.WIN, 1.0)]}
    assert advise.r27_opponent_plays(_ram_state(r, both), r.KB, 1.0, {}, knight)["action"] == "play"            # a defence is never held


def test_an_enemy_play_charged_by_head_count_is_corrected_when_its_troop_is_named():
    """Overnight 2026-12-05: 11 % of enemy plays were named only a moment after they were charged."""
    import json
    from pathlib import Path
    from clash_recorder import opponent as O
    kb = json.loads((Path(__file__).resolve().parent.parent / "cards.json").read_text(encoding="utf-8"))
    m = O.OpponentModel(kb)
    t = 20.0
    for i in range(12):                                             # an unnamed unit walks down the right lane
        m.update(t, [{"team": "enemy", "x": 410.0, "y": 150.0 + 8 * i, "type": None}])
        t += 0.25
    assert len(m.deploys) == 1 and not m.deploys[0]["typed"]
    guess, before = m.deploys[0]["assumed_cost"], m.mid
    for i in range(12, 20):                                         # ... and is then named
        m.update(t, [{"team": "enemy", "x": 410.0, "y": 150.0 + 8 * i, "type": "Giant"}])
        t += 0.25
    d = m.deploys[0]
    assert d["typed"] and d["types"] == ["Giant"] and d["assumed_cost"] == 5 and m.retyped == 1 and len(m.deploys) == 1
    snap = m.snapshot()
    assert snap["retyped"] == 1 and snap["recent"] and snap["recent"][0]["card"] == "Giant" and snap["recent"][0]["cost"] == 5
    if guess != 5:
        assert m.mid < before + 3.0                                 # the estimate moved by the correction, not by a second charge


def test_goblin_hut_spear_goblins_and_the_cage_brawler_are_not_charged_as_cards():
    """60 matches replayed 2026-12-05: 82 -> 75 enemy plays the opponent could not have afforded."""
    import json
    from pathlib import Path
    from clash_recorder import opponent as O
    kb = json.loads((Path(__file__).resolve().parent.parent / "cards.json").read_text(encoding="utf-8"))
    assert O.group_cost(["Goblin Brawler"], O.type_cards(kb)) == 0
    assert O.type_cards(kb)["Skeleton Dragons"][0] == 4 and "air" in kb["cards"]["Skeleton Dragons"]["roles"]
    m = O.OpponentModel(kb)
    t = 30.0
    hut = {"team": "enemy", "x": 400.0, "y": 200.0, "type": "Goblin Hut"}
    for _ in range(16):                                              # the hut stands (one card)
        m.update(t, [dict(hut)])
        t += 0.25
    n = len(m.deploys)
    for i in range(16):                                              # its spear goblin walks off: not a second card
        m.update(t, [dict(hut), {"team": "enemy", "x": 405.0, "y": 215.0 + 6 * i, "type": "Spear Goblins"}])
        t += 0.25
    assert len(m.deploys) == n and m.ignored_births >= 1


def test_the_recogniser_uses_both_models_and_knows_the_cards_of_the_wooden_arena():
    """2026-12-05: whole runs held out, troops named right at p >= 0.8 86 % -> 90 %; held-out wooden-arena matches 91.5 % at 98.5 % precision."""
    from pathlib import Path
    import numpy as np
    from clash_recorder import unit_svm as us
    m = us.UnitSVM(Path(__file__).resolve().parent.parent)
    assert m.mlp is not None and m.mlp[0].shape[0] == m.W.shape[1] and m.mlp[2].shape[1] == len(m.classes)
    for c in ("Wizard", "Skeleton Dragons", "Mini P.E.K.K.A", "Barbarians"):
        assert c in m.classes
    p = m.scores(np.full((83, 100, 3), 90, np.uint8))
    assert abs(float(p.sum()) - 1.0) < 1e-4 and p.min() >= 0


def test_a_named_enemy_keeps_its_name_through_a_few_refused_votes_but_not_through_a_decoration_vote():
    from clash_recorder import track_typing as tt
    old = {"type": "Giant", "type_p": 0.9, "type_src": "svm"}
    refused = {"type": None, "type_p": 0.0, "type_src": "svm", "p_not_unit": None, "candidates": [["Knight", 0.3]]}
    g = old
    for i in range(tt.HOLD_VOTES):
        g = tt._merge_guess(g, dict(refused))
        assert g["type"] == "Giant" and g["type_held"] and g["held_n"] == i + 1
    assert tt._merge_guess(g, dict(refused))["type"] is None                                    # the hold runs out
    assert tt._merge_guess(old, {"type": None, "type_src": "svm", "p_not_unit": 0.9, "candidates": []})["type"] is None
    assert tt._merge_guess(g, {"type": "Knight", "type_p": 0.8, "type_src": "svm"})["type"] == "Knight"   # a real answer always wins


def test_a_win_condition_goes_at_the_damaged_enemy_tower():
    """221 decided matches: 1.0-1.5 towers of damage dealt won 80 % when it was on one tower and 19 % when it was split."""
    r = _r26()
    ram = lambda lane="right": {"action": "play", "plan": [dict(r.ram("round 13 tempo: Battle Ram in the right lane"), lane=lane)]}   # noqa: E731

    def st(left, right, enemies=()):
        s = r.st(7.0, enemies=enemies, t=100.0)
        s["towers"] = dict(s.get("towers") or {}, enemy_left=left, enemy_right=right)
        return s
    out = advise.r28_focus(st(0.30, 1.0), r.KB, 1.0, {}, ram())
    assert out["plan"][0]["r28"] and out["plan"][0]["lane"] == "left" and "round 28" in out["plan"][0]["why"]
    assert advise.r28_focus(st(1.0, 0.30), r.KB, 1.0, {}, ram())["plan"][0].get("r28") is None            # already going there
    assert advise.r28_focus(st(0.95, 1.0), r.KB, 1.0, {}, ram())["plan"][0].get("r28") is None            # barely scratched
    assert advise.r28_focus(st(0.60, 0.65), r.KB, 1.0, {}, ram())["plan"][0].get("r28") is None           # no clear weaker tower
    assert advise.r28_focus(st(None, 1.0), r.KB, 1.0, {}, ram())["plan"][0].get("r28") is None            # a tower is down / unread
    push = [r.unit(150, 450, "Giant", tid=7)]
    assert advise.r28_focus(st(0.30, 1.0, push), r.KB, 1.0, {}, ram())["plan"][0].get("r28") is None      # their push is in that lane
    cannon = [r.unit(150, 250, "Cannon", tid=8)]
    assert advise.r28_focus(st(0.30, 1.0, cannon), r.KB, 1.0, {}, ram())["plan"][0].get("r28") is None    # their building guards that lane
    knight = {"action": "play", "plan": [advise._r8_mkplay(3, "Knight", 3.0, "right", 412, 500, "1 Giant in the right lane", "", r.WIN, 1.0)]}
    assert advise.r28_focus(st(0.30, 1.0), r.KB, 1.0, {}, knight)["plan"][0].get("r28") is None           # only win conditions move


def test_a_lane_that_already_got_its_elixir_gets_no_more_cards():
    """31 live matches: 7.0 elixir played around attacks worth 0-2, 8.0 around attacks worth 7+; 3.1 in the bank when an enemy ram crossed."""
    r = _r26()
    knight = lambda: {"action": "play", "plan": [advise._r8_mkplay(3, "Knight", 3.0, "left", 170, 500, "1 Bomber in the left lane", "", r.WIN, 1.0)]}   # noqa: E731
    en = [r.unit(150, 450, "Bomber", tid=7)]                                            # a 2-elixir attack

    def run(mem_answers, elixir=6.0, enemies=en, towers=None, friends=()):
        s = r.st(elixir, enemies=enemies, t=100.0)
        s["friendly_units"] = list(friends)
        if towers:
            s["towers"] = dict(s.get("towers") or {}, **towers)
        new = {"t": 100.0, "lane": "left", "cost": 3.0, "cards": ["Knight"]}
        mem = {"answers": list(mem_answers) + [new]}
        return advise.r29_budget_gate(s, r.KB, mem, knight(), [new]), mem
    mine = [{"x": 160, "y": 480, "team": "friendly", "type": "Valkyrie"}]
    out, mem = run([{"t": 95.0, "lane": "left", "cost": 4.0, "n": 1, "cards": ["Valkyrie"]}], friends=mine)
    assert out["action"] == "hold" and out["r29"] and "round 29" in out["why"] and len(mem["answers"]) == 1      # 4 already against 2
    assert run([], friends=mine)[0]["action"] == "play"                                                          # the first answer always goes
    assert run([{"t": 95.0, "lane": "right", "cost": 4.0, "n": 1, "cards": ["Valkyrie"]}], friends=mine)[0]["action"] == "play"     # the other lane's spend
    assert run([{"t": 80.0, "lane": "left", "cost": 4.0, "n": 1, "cards": ["Valkyrie"]}], friends=mine)[0]["action"] == "play"      # 20 s ago
    assert run([{"t": 95.0, "lane": "left", "cost": 4.0, "n": 1, "cards": ["Valkyrie"]}], elixir=9.5, friends=mine)[0]["action"] == "play"   # at the cap
    assert run([{"t": 95.0, "lane": "left", "cost": 4.0, "n": 1, "cards": ["Valkyrie"]}], towers={"your_left": 0.2}, friends=mine)[0]["action"] == "play"
    big = [r.unit(150, 450, "Giant", tid=7), r.unit(160, 430, "Musketeer", tid=8)]                               # 9 elixir: no cap
    assert run([{"t": 95.0, "lane": "left", "cost": 4.0, "n": 1, "cards": ["Valkyrie"]}], enemies=big, friends=mine)[0]["action"] == "play"
    two = en + [r.unit(170, 440, "Bomber", tid=9)]                                                               # a second attacker arrived
    assert run([{"t": 95.0, "lane": "left", "cost": 4.0, "n": 1, "cards": ["Valkyrie"]}], enemies=two, friends=mine)[0]["action"] == "play"
    at_tower = [r.unit(165, 520, "Bomber", tid=7)]                                                               # our defender died, it is on the tower
    assert run([{"t": 95.0, "lane": "left", "cost": 4.0, "n": 1, "cards": ["Valkyrie"]}], enemies=at_tower)[0]["action"] == "play"


def test_a_win_condition_goes_in_the_pocket_once_that_enemy_tower_is_down():
    r = _r26()
    ram = lambda: {"action": "play", "plan": [dict(r.ram("round 13 tempo: Battle Ram in the right lane"))]}       # noqa: E731
    down = {"r5": {"tw": {"enemy_right": {"seen": True, "none_since": 60.0}, "enemy_left": {"seen": True, "none_since": None}}}}
    s = r.st(7.0, hand=["Battle Ram", "Knight", "Bomber", "Arrows"], t=100.0)
    mem = json_copy(down)
    out = advise.r30_pocket(s, r.KB, 1.0, mem, ram())
    q = out["plan"][0]
    assert q["r30"] and q["to_ref"][1] < advise.RIVER_Y - 60 and "round 30" in q["why"] and mem["r30"]["card"] == "Battle Ram"
    standing = {"r5": {"tw": {"enemy_right": {"seen": True, "none_since": None}}}}
    assert advise.r30_pocket(s, r.KB, 1.0, standing, ram())["plan"][0].get("r30") is None
    fresh = {"r5": {"tw": {"enemy_right": {"seen": True, "none_since": 98.0}}}}                                   # unread for 2 s: not trusted yet
    assert advise.r30_pocket(s, r.KB, 1.0, fresh, ram())["plan"][0].get("r30") is None
    # the game refused it (the ram is still in hand 2 s later, the elixir did not drop): the rule goes off for the match
    later = r.st(7.6, hand=["Battle Ram", "Knight", "Bomber", "Arrows"], t=102.0)
    out = advise.r30_pocket(later, r.KB, 1.0, mem, ram())
    assert mem.get("r30_off") and out["plan"][0].get("r30") is None
    # it went through (the ram left the hand): the rule stays on
    mem2 = json_copy(down)
    advise.r30_pocket(s, r.KB, 1.0, mem2, ram())
    gone = r.st(3.2, hand=["Valkyrie", "Knight", "Bomber", "Arrows"], t=102.0)
    advise.r30_pocket(gone, r.KB, 1.0, mem2, {"action": "hold"})
    assert not mem2.get("r30_off")


def json_copy(d):
    import json
    return json.loads(json.dumps(d))


def test_a_pekka_the_opponent_cannot_afford_is_charged_as_a_mini_pekka():
    """31 live matches: 7 of 14 plays named P.E.K.K.A were over the opponent's elixir; after the fix 0 of 8."""
    import json
    from pathlib import Path
    from clash_recorder import opponent as O
    kb = json.loads((Path(__file__).resolve().parent.parent / "cards.json").read_text(encoding="utf-8"))
    m = O.OpponentModel(kb)
    m.mid, m.lo, m.hi = 4.5, 3.5, 5.5
    t = 40.0
    m.last_t = t                 # the level above is the one at t (the first sample would otherwise add the regeneration since 0)
    for i in range(14):
        m.update(t, [{"team": "enemy", "x": 400.0, "y": 150.0 + 6 * i, "type": "P.E.K.K.A"}])
        t += 0.25
    assert m.deploys and m.deploys[-1]["types"] == ["Mini P.E.K.K.A"] and m.deploys[-1]["assumed_cost"] == 4 and not m.deploys[-1]["over_budget"]


def test_a_dear_card_dead_for_a_minute_is_played_with_two_elixir_spare():
    """110059_m1: Wizard (5) never left the hand in 152 s; the timer needed 9 elixir for it."""
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).parent))
    import play
    import test_play_round5 as r
    hand = ["Knight", "Wizard", "Knight", "Arrows"]

    def run(elixir, wizard_since):
        ex, _ = r.make(r.FakeBackend())
        ex.in_match_seen, ex.match_key, ex.match_t0, ex.last_fallback_t = True, None, 0.0, -1e9
        for s in (0, 2, 3):
            ex.slot_played[s] = 95.0
        ex.slot_played[1] = wizard_since
        return ex._fallback_plan(r.state(elixir=elixir, enemies=[], hand=hand), elixir, 100.0)

    assert [p["card"] for p in run(7.2, 30.0)] == ["Wizard"]        # 70 s in hand, 7.2 elixir: goes, 2.2 left
    assert not run(6.5, 30.0)                                        # would leave 1.5
    assert not run(7.2, 50.0)                                        # 50 s: the old rule (cost <= 4 only)
