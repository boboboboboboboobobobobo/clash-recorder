"""adv_attack B1 (support troop behind a lone win condition into a defended lane) and D (open-lane push on holds that wait on the
opponent's elixir), 2026-12-06. Synthetic states."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest as _pt

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
import advise  # noqa: E402
import adv_attack as aa  # noqa: E402
import test_round20 as r  # noqa: E402

KB = r.KB
OPP_HOLD = {"action": "hold", "why": "no threat, elixir 8.0; save for a push or an answer (counter-attack rule no_push_opp_full_no_survivor: They are "
                                     "at 7+ and nothing of ours survived)"}


@_pt.fixture(autouse=True)
def _switches():
    old = (aa.ADV_B1_ALONE, aa.ADV_D_GATE)
    aa.ADV_B1_ALONE, aa.ADV_D_GATE = True, True
    yield
    aa.ADV_B1_ALONE, aa.ADV_D_GATE = old


def ap(state, mem, out, saved=None):
    res = aa.apply(state, KB, 1.0, mem, out, saved)
    assert "adv_attack_error" not in mem, mem.get("adv_attack_error")
    return res


def ram_out(why="round 13 tempo: Battle Ram in the right lane"):
    return {"action": "play", "plan": [r.ram(why)]}


ONE = [r.unit(420, 300, "Musketeer", 5, vy=0.0)]


# ---- B1 -------------------------------------------------------------------------------------------------------------------------------------------
def test_b1_adds_one_troop_behind_a_lone_ram_into_a_lane_with_one_defender():
    out = ap(r.st(8.5, enemies=ONE), {}, ram_out())
    assert out["action"] == "play" and len(out["plan"]) == 2
    sup = out["plan"][1]
    assert sup["adv_attack"] == "b1_escort" and sup["lane"] == "right" and sup["card"] in ("Knight", "Valkyrie", "Bomber")
    assert sup["to_ref"][1] > out["plan"][0]["to_ref"][1]                      # behind the ram
    assert 8.5 - 4.0 - sup["cost"] >= aa.ADV_A_LEFT - 1e-9


def test_b1_leaves_the_ram_alone_when_short_open_lane_or_escorted_or_switched_off():
    assert len(ap(r.st(6.5, enemies=ONE), {}, ram_out())["plan"]) == 1          # 6.5 - 4 - 2 (Bomber) leaves under 1
    assert len(ap(r.st(8.5), {}, ram_out())["plan"]) == 1                       # nothing of theirs in the lane
    esc = ram_out()
    esc["plan"].append(advise._r8_mkplay(0, "Bomber", 2.0, "right", 412, 470, "synergy escort", "", r.WIN, 1.0))
    assert len(ap(r.st(8.5, enemies=ONE), {}, esc)["plan"]) == 2                # already has a troop with it
    walk = [{"team": "friendly", "x": 410, "y": 470, "type": "Knight", "track_id": 50, "hp": 1.0, "stale": False, "vx": 0, "vy": -20, "age_s": 3}]
    assert len(ap(r.st(8.5, enemies=ONE, friends=walk), {}, ram_out())["plan"]) == 1
    aa.ADV_B1_ALONE = False
    assert len(ap(r.st(8.5, enemies=ONE), {}, ram_out())["plan"]) == 1


def test_b1_never_on_a_busy_board():
    crossed = ONE + [r.unit(150, 500, "Knight", 7)]
    assert len(ap(r.st(8.5, enemies=crossed), {}, ram_out())["plan"]) == 1


# ---- D --------------------------------------------------------------------------------------------------------------------------------------------
def test_d_turns_an_opponent_elixir_hold_into_a_ram_at_the_open_lane():
    mem = {"r8": {"wc_t": 50.0}}
    out = ap(r.st(8.0, t=100.0), mem, dict(OPP_HOLD))
    assert out["action"] == "play" and out["plan"][0]["card"] == "Battle Ram" and out["plan"][0]["adv_attack"] == "open_lane"
    assert mem["r8"]["wc_t"] == 100.0


def test_d_picks_the_unguarded_lane_then_the_weaker_tower():
    left_guard = [r.unit(150, 300, "Knight", 5, vy=0.0)]
    assert ap(r.st(8.0, enemies=left_guard), {}, dict(OPP_HOLD))["plan"][0]["lane"] == "right"
    s = r.st(8.0)
    s["towers"]["enemy_left"] = 0.4
    assert ap(s, {}, dict(OPP_HOLD))["plan"][0]["lane"] == "left"


def test_d_does_not_fire_on_other_holds_low_elixir_threats_recent_ram_or_switch_off():
    plain = {"action": "hold", "why": "no threat, elixir 8.0; save for a push or an answer"}
    assert ap(r.st(8.0), {}, plain) is plain
    h = dict(OPP_HOLD)
    assert ap(r.st(6.5), {}, h) is h
    crossed = [r.unit(400, 470, "Knight", 7)]
    assert ap(r.st(8.0, enemies=crossed), {}, h) is h
    assert ap(r.st(8.0, rate={"your_left": 30.0}), {}, h) is h
    assert ap(r.st(8.0, t=100.0), {"r8": {"wc_t": 95.0}}, h) is h
    both = [r.unit(150, 300, "Knight", 5, vy=0.0), r.unit(420, 300, "Musketeer", 6, vy=0.0)]
    assert ap(r.st(8.0, enemies=both), {}, h) is h
    aa.ADV_D_GATE = False
    assert ap(r.st(8.0), {}, h) is h


def test_switches_off_return_the_same_object():
    aa.ADV_B1_ALONE = aa.ADV_D_GATE = False
    out = ram_out()
    res = ap(r.st(8.5, enemies=ONE), {}, out)
    assert res is out and len(out["plan"]) == 1
