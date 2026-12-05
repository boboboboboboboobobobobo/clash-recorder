"""Round 15 (improver cycle 9): behind on crowns, the win condition goes at the weaker enemy princess tower.

Live 20261126-234919_m1 (state/matches/loss/20261126-234919_m1/timeline.jsonl, state/exec_log.jsonl): our left tower fell at 47 s (0-1); at 126.8 s the
enemy towers read 460 (left, 24 %) and 1890 (right) and the round 8 starvation Giant went into the RIGHT lane at 7.04 elixir ('the lane the opponent is
not using'); the left tower was never finished and the match was lost 0-1+. Damage proxy (63 live Giant plays): the damage after a push does not depend
on the target tower, so a push takes a 24 % tower about as often as it deals 460 (19 of 63) and a full tower almost never (1 of 63). Each test also runs
the frozen advisor of the start of this cycle (advise_round15_baseline.py) where the recorded lane choice is reproduced."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
import advise  # noqa: E402
import advise_round15_baseline as base  # noqa: E402
from test_play import KB  # noqa: E402
from test_round9 import st  # noqa: E402

HAND = ["Giant", "Knight", "Archers", "Skeletons"]


def tw(our_left=True, el=460 / 1890, er=1.0):
    return {"enemy_left": el, "enemy_right": er, "your_left": 0.6 if our_left else None, "your_right": 1.0}


def run_to(adv, t_end=126.8, elixir=7.04, el=460 / 1890, er=1.0, behind=True, enemies=(), opp_x=150.0, mem=None):
    """Replay the shape of 234919_m1: Giant in hand since 80 s, our left tower seen then gone (behind 0-1 when `behind`), the opponent's
    recent deploys in the left lane (so 'the lane the opponent is not using' is the right one), nothing on our half at 126.8 s."""
    mem = {} if mem is None else mem
    opp = {"elixir_est": 4.0, "elixir_high": 5.0, "elixir_low": 3.0, "deploys_seen": 12, "last_deploy_t": 110.0, "last_deploy_x": opp_x,
           "last_deploy_cost": 3}
    for t in (80.0, 81.0, 100.0, 104.0, 110.0, 120.0):
        s = st(2.0, HAND, enemies=[], t=t, towers=tw(our_left=(t < 100.0) or not behind, el=el, er=er))
        s["opponent"] = dict(opp)
        adv.advise(s, KB, 1.0, mem)
    s = st(elixir, HAND, enemies=list(enemies), t=t_end, towers=tw(our_left=not behind, el=el, er=er))
    s["opponent"] = dict(opp)
    return adv.advise(s, KB, 1.0, mem), mem


def giant_lane(out):
    for p in (out.get("plan") or []) if out.get("action") == "play" else []:
        if p.get("card") == "Giant":
            return p.get("lane")
    return None


def test_recorded_giant_into_the_full_tower_is_reproduced_on_the_baseline():
    b, _ = run_to(base)
    assert giant_lane(b) == "right", b.get("why")


def test_behind_the_giant_goes_at_the_weaker_tower():
    a, mem = run_to(advise)
    assert giant_lane(a) == "left", a.get("why")
    assert a.get("rule") == "round15_weak_tower" and "round 15 behind on crowns (0-1)" in a.get("why", "")
    assert a["to_ref"][0] < advise.CENTER_X and a["plan"][0]["to_ref"] == a["to_ref"]
    assert mem.get("push_lane") == "left" and (mem.get("tank") or {}).get("lane") == "left"     # the support rule follows the moved Giant


def test_not_behind_keeps_the_quiet_lane():
    a, _ = run_to(advise, behind=False)
    assert a.get("rule") != "round15_weak_tower"
    # 2026-12-05 (round 28): a tower at 24 % against one at 100 % is finished even when we are not behind (split damage won 19 %, focused 80 %)
    assert giant_lane(a) in ("left", None), a.get("why")
    advise.R28_GATE = False
    try:
        old, _ = run_to(advise, behind=False)
    finally:
        advise.R28_GATE = True
    assert giant_lane(old) in ("right", None), old.get("why")


def test_towers_close_in_hp_keep_the_lane():
    a, _ = run_to(advise, el=0.7, er=1.0)
    assert a.get("rule") != "round15_weak_tower", a.get("why")


def test_unit_overlay_guards():
    mem = {"r5": {"tw": {"your_left": {"seen": True, "none_since": 90.0}, "your_right": {"seen": True, "none_since": None},
                         "enemy_left": {"seen": True, "none_since": None}, "enemy_right": {"seen": True, "none_since": None}}}}
    play = advise._r8_mkplay(0, "Giant", 5, "right", 400, 450, "round 8 win-condition starvation: ...", "round8_wincon", st(7, HAND)["window"], 1.0)
    out = advise._finish_r8([play], 7.0, None)
    s = st(7.0, HAND, t=126.8, towers=tw(our_left=False))
    assert advise.round15_overlay(s, KB, 1.0, mem, out)["lane"] == "left"
    # an enemy building in the weaker lane: never (rule 6)
    sb = st(7.0, HAND, t=126.8, towers=tw(our_left=False), enemies=[{"x": 150, "y": 250, "type": "Inferno Tower"}])
    assert advise.round15_overlay(sb, KB, 1.0, mem, out)["lane"] == "right"
    # two fresh attackers on our half in the weaker lane: the defence owns that lane
    sc = st(7.0, HAND, t=126.8, towers=tw(our_left=False), enemies=[{"x": 150, "y": 450, "type": "Knight"}, {"x": 170, "y": 470, "type": "Archers"}])
    assert advise.round15_overlay(sc, KB, 1.0, mem, out)["lane"] == "right"
    # a Giant placed right behind our surviving unit keeps that placement
    sv = dict(play, why="round 13 tempo: Giant in the right lane right behind our surviving Knight at (400, 420)")
    assert advise.round15_overlay(s, KB, 1.0, mem, advise._finish_r8([sv], 7.0, None))["lane"] == "right"
    # a non win condition is never moved
    kn = advise._r8_mkplay(1, "Knight", 3, "right", 400, 450, "2 enemy units", "x", st(7, HAND)["window"], 1.0)
    assert advise.round15_overlay(s, KB, 1.0, mem, advise._finish_r8([kn], 7.0, None))["lane"] == "right"
    # an enemy tower already destroyed: nothing to choose
    sd = st(7.0, HAND, t=126.8, towers=tw(our_left=False, el=None))
    assert advise.round15_overlay(sd, KB, 1.0, mem, out)["lane"] == "right"
