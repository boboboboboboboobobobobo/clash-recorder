"""adv_synergy: the card synergy overlay (2026-12-05). Synthetic states only; nothing here touches the game."""
import json
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import advise  # noqa: E402
import adv_synergy as syn  # noqa: E402

KB = json.loads((Path(advise.__file__).resolve().parent / "cards.json").read_text(encoding="utf-8"))
WIN = {"left": 0, "top": 0, "width": 524, "height": 868}
COST = syn.table()["cost"]


def _st(el, hand, t=60.0, enemies=(), friendly=(), seen=(), rate=0.0, towers=None):
    return {"status": "ok", "in_match": True, "match": 1, "t": t, "elixir": el, "window": WIN,
            "hand": [{"slot": i, "state": "card", "card": c, "cost": COST[c]} for i, c in enumerate(hand)],
            "enemy_units": [{"team": "enemy", "type": ty, "x": x, "y": y} for ty, x, y in enemies],
            "friendly_units": [{"team": "friendly", "type": ty, "x": x, "y": y} for ty, x, y in friendly],
            "hp_loss_rate": {"your_left": rate, "your_right": 0.0, "your_king": 0.0},
            "towers": towers or {"enemy_left": 1.0, "enemy_right": 1.0},
            "opponent": {"deck": {"seen": list(seen)}, "recent": []}}


def _play(state, card, x, y, why="tempo push", lane=None):
    slot = next(h["slot"] for h in state["hand"] if h["card"] == card)
    return {"action": "play", "slot": slot, "card": card, "cost": COST[card], "lane": lane or syn.lane_of(x),
            "from_frame": [0, 0], "to_frame": [x, y], "to_ref": [x, y], "why": why}


def _out(*plays):
    out = dict(plays[0])
    out["plan"] = list(plays)
    return out


def _cards(out):
    return [p["card"] for p in out["plan"]]


def test_table_covers_the_deck_and_costs():
    t = syn.table()
    assert len(t["deck"]) == 8 and all(c in t["cost"] for c in t["deck"])
    assert {e["card"] for e in t["escorts"]["Battle Ram"]} <= set(t["cost"])
    for e in t["escorts"]["Battle Ram"]:
        assert e["total"] == t["cost"]["Battle Ram"] + t["cost"][e["card"]]


def test_ram_gets_the_bomber_behind_it_when_both_are_affordable_with_the_reserve():
    st = _st(8.0, ["Battle Ram", "Bomber", "Knight", "Arrows"])
    out = syn.apply(st, KB, 1.0, {}, _out(_play(st, "Battle Ram", 170, 400)))
    assert _cards(out) == ["Battle Ram", "Bomber"] and out["card"] == "Battle Ram"
    ram, bomber = out["plan"]
    assert bomber["to_ref"][1] >= ram["to_ref"][1] + 30 and bomber["lane"] == "left" and bomber["slot"] == 1
    assert bomber["to_ref"][0] > ram["to_ref"][0]                       # off the ram's column, toward the middle
    assert out["elixir_after_plan"] == 2.0 and "synergy" in bomber["why"]


def test_melee_partner_leads_and_the_ram_follows():
    st = _st(10.0, ["Battle Ram", "Valkyrie", "Cannon", "Arrows"])
    out = syn.apply(st, KB, 1.0, {}, _out(_play(st, "Battle Ram", 412, 400)))
    assert _cards(out) == ["Valkyrie", "Battle Ram"]
    assert out["plan"][1]["to_ref"][1] > out["plan"][0]["to_ref"][1] and out["plan"][0]["lane"] == "right"


def test_no_escort_into_a_live_attack_or_when_a_troop_already_leads():
    st = _st(9.0, ["Battle Ram", "Bomber", "Knight", "Arrows"], enemies=[("Giant", 400, 450)])
    plan = _out(_play(st, "Battle Ram", 170, 400))
    assert syn.apply(st, KB, 1.0, {}, plan) is plan
    st = _st(9.0, ["Battle Ram", "Bomber", "Knight", "Arrows"], rate=40.0)
    plan = _out(_play(st, "Battle Ram", 170, 400))
    assert syn.apply(st, KB, 1.0, {}, plan) is plan
    st = _st(9.0, ["Battle Ram", "Bomber", "Cannon", "Arrows"], friendly=[("Knight", 168, 420)])
    plan = _out(_play(st, "Battle Ram", 170, 400, why="tempo"))
    assert _cards(syn.apply(st, KB, 1.0, {}, plan)) == ["Battle Ram"]
    st = _st(9.0, ["Battle Ram", "Bomber", "Knight", "Arrows"])
    plan = _out(_play(st, "Battle Ram", 170, 400, why="counter-push behind our surviving Knight"))
    assert syn.apply(st, KB, 1.0, {}, plan) is plan


def test_ram_waits_briefly_for_the_partner_and_then_goes_alone():
    mem = {"r8": {"wc_t": 10.0, "plays": []}, "push_lane": "right"}
    hand = ["Battle Ram", "Bomber", "Cannon", "Arrows"]
    st = _st(5.0, hand, t=50.0)
    syn.apply(st, KB, 1.0, mem, {"action": "hold", "why": "saving"})          # an earlier frame: the clocks are snapshotted
    mem["r8"]["wc_t"] = 50.3                                                  # advise planned the ram and moved its clock
    st = _st(7.0, hand, t=50.3)
    out = syn.apply(st, KB, 1.0, mem, _out(_play(st, "Battle Ram", 170, 400)))
    assert out["action"] == "hold" and out["syn"] == "wait" and "Bomber" in out["why"]
    assert mem["r8"]["wc_t"] == 10.0 and mem["push_lane"] == "right"         # the ram was not played: its clock is back
    mem["r8"]["wc_t"] = 55.0
    st = _st(7.4, hand, t=55.0)                                               # 4.7 s later, still short: no more waiting
    plan = _out(_play(st, "Battle Ram", 170, 400))
    assert syn.apply(st, KB, 1.0, mem, plan) is plan


def test_no_wait_when_far_short_or_at_nine_elixir_or_without_a_snapshot():
    hand = ["Battle Ram", "Valkyrie", "Cannon", "Arrows"]
    st = _st(6.0, hand)                                                       # Valkyrie pair needs 10: 4 short
    plan = _out(_play(st, "Battle Ram", 170, 400))
    mem = {}
    syn.apply(_st(5.0, hand, t=59.0), KB, 1.0, mem, {"action": "hold", "why": "x"})
    assert syn.apply(st, KB, 1.0, mem, plan) is plan
    st = _st(9.0, hand)                                                       # 1 short but at the wait cap
    plan = _out(_play(st, "Battle Ram", 170, 400))
    assert syn.apply(st, KB, 1.0, mem, plan) is plan
    st = _st(7.0, ["Battle Ram", "Bomber", "Cannon", "Arrows"])
    plan = _out(_play(st, "Battle Ram", 170, 400))
    assert syn.apply(st, KB, 1.0, {}, plan) is plan                           # first call ever: nothing to restore the clocks from


def test_ranged_troop_is_moved_behind_the_front_troop():
    st = _st(6.0, ["Bomber", "Cannon", "Arrows", "Valkyrie"], friendly=[("Knight", 170, 470)], enemies=[("Goblins", 172, 440)])
    out = syn.apply(st, KB, 1.0, {}, _out(_play(st, "Bomber", 172, 465, why="swarm answer")))
    p = out["plan"][0]
    assert p["syn"] == "behind" and p["to_ref"][1] >= 470 + 30 and out["to_ref"] == p["to_ref"]
    assert math.dist(p["to_ref"], (172, 440)) <= 4.5 * syn.TILE_PX           # still reaches the goblins


def test_ranged_troop_stays_when_it_would_lose_reach_or_is_already_behind():
    st = _st(6.0, ["Wizard", "Cannon", "Arrows", "Valkyrie"], friendly=[("Knight", 170, 520)], enemies=[("Minions", 172, 400)])
    plan = _out(_play(st, "Wizard", 172, 480, why="air answer"))
    assert syn.apply(st, KB, 1.0, {}, plan) is plan                           # behind the Knight it would be 156 px from the Minions
    st = _st(6.0, ["Bomber", "Cannon", "Arrows", "Valkyrie"], friendly=[("Knight", 170, 430)])
    plan = _out(_play(st, "Bomber", 172, 470))
    assert syn.apply(st, KB, 1.0, {}, plan) is plan


def test_front_troop_is_ordered_before_the_ranged_one_in_the_same_plan():
    st = _st(9.0, ["Bomber", "Knight", "Arrows", "Cannon"], enemies=[("Barbarians", 172, 450)])
    out = syn.apply(st, KB, 1.0, {}, _out(_play(st, "Bomber", 172, 470, why="splash"), _play(st, "Knight", 170, 468, why="body")))
    assert _cards(out) == ["Knight", "Bomber"] and out["card"] == "Knight"
    assert out["plan"][1]["to_ref"][1] >= out["plan"][0]["to_ref"][1] + 30


def test_two_fragile_ranged_troops_are_not_stacked():
    st = _st(8.0, ["Wizard", "Cannon", "Arrows", "Valkyrie"], friendly=[("Bomber", 170, 520)])
    out = syn.apply(st, KB, 1.0, {}, _out(_play(st, "Wizard", 180, 525, why="support")))
    p = out["plan"][0]
    assert p["syn"] == "spread" and math.dist(p["to_ref"], (170, 520)) >= 44 and syn.lane_of(p["to_ref"][0]) == "left"
    st = _st(8.0, ["Wizard", "Cannon", "Arrows", "Valkyrie"], friendly=[("Bomber", 170, 520)])
    plan = _out(_play(st, "Wizard", 250, 525, why="support"))
    assert syn.apply(st, KB, 1.0, {}, plan) is plan                           # 80 px apart already


def test_counter_is_kept_for_their_win_condition_on_an_optional_play():
    st = _st(7.0, ["Mini P.E.K.K.A", "Knight", "Arrows", "Cannon"], seen=["Giant", "Archers"])
    out = syn.apply(st, KB, 1.0, {}, _out(_play(st, "Mini P.E.K.K.A", 170, 480, why="pressure")))
    assert _cards(out) == ["Knight"] and out["plan"][0]["slot"] == 1 and "Giant" in out["why"]
    # their Giant is on the field: the Mini P.E.K.K.A is free
    st = _st(7.0, ["Mini P.E.K.K.A", "Knight", "Arrows", "Cannon"], seen=["Giant"], enemies=[("Giant", 400, 200)])
    plan = _out(_play(st, "Mini P.E.K.K.A", 170, 480, why="pressure"))
    assert syn.apply(st, KB, 1.0, {}, plan) is plan
    # a defence is never swapped
    st = _st(7.0, ["Mini P.E.K.K.A", "Knight", "Arrows", "Cannon"], seen=["Giant"], enemies=[("Prince", 170, 450)])
    plan = _out(_play(st, "Mini P.E.K.K.A", 170, 480, why="answer"))
    assert syn.apply(st, KB, 1.0, {}, plan) is plan
    # nothing else to play: unchanged
    st = _st(7.0, ["Mini P.E.K.K.A", "Bomber", "Arrows", "Cannon"], seen=["Giant"])
    plan = _out(_play(st, "Mini P.E.K.K.A", 170, 480, why="pressure"))
    assert syn.apply(st, KB, 1.0, {}, plan) is plan


def test_escort_skips_a_card_kept_for_their_air():
    st = _st(10.0, ["Battle Ram", "Wizard", "Knight", "Arrows"], seen=["Balloon"])
    out = syn.apply(st, KB, 1.0, {}, _out(_play(st, "Battle Ram", 170, 400)))
    assert _cards(out) == ["Knight", "Battle Ram"]


def test_cycle_card_at_the_back_instead_of_a_hold_at_nine_elixir():
    st = _st(9.5, ["Knight", "Bomber", "Cannon", "Arrows"], towers={"enemy_left": 1.0, "enemy_right": 0.6})
    out = syn.apply(st, KB, 1.0, {}, {"action": "hold", "why": "nothing to do"})
    assert out["action"] == "play" and _cards(out) == ["Bomber"] and out["lane"] == "right" and out["to_ref"][1] >= 560
    hold = {"action": "hold", "why": "nothing to do"}
    assert syn.apply(_st(9.5, ["Knight", "Bomber", "Battle Ram", "Arrows"]), KB, 1.0, {}, hold) is hold      # the ram is in hand
    assert syn.apply(_st(8.0, ["Knight", "Bomber", "Cannon", "Arrows"]), KB, 1.0, {}, hold) is hold
    assert syn.apply(_st(9.5, ["Knight", "Bomber", "Cannon", "Arrows"], enemies=[("Knight", 170, 450)]), KB, 1.0, {}, hold) is hold
    wait = {"action": "wait", "why": "not in a battle"}
    assert syn.apply(_st(9.5, ["Knight", "Bomber", "Cannon", "Arrows"]), KB, 1.0, {}, wait) is wait


def test_never_raises_and_passes_other_outputs_through():
    assert syn.apply({}, KB, 1.0, None, None) is None
    bad = {"action": "play", "plan": [{"card": "Battle Ram", "lane": "left", "to_ref": "x"}]}
    assert syn.apply({"t": "x", "elixir": 9, "window": WIN, "hand": [{}]}, KB, 1.0, {}, bad) is bad
    st = _st(9.0, ["Knight", "Bomber", "Cannon", "Arrows"])
    plan = _out(_play(st, "Arrows", 170, 200, why="OVERRIDE: tower finisher"))
    assert syn.apply(st, KB, 1.0, {}, plan) is plan


def test_switch_turns_everything_off():
    st = _st(8.0, ["Battle Ram", "Bomber", "Knight", "Arrows"])
    plan = _out(_play(st, "Battle Ram", 170, 400))
    syn.SYN_GATE = False
    try:
        assert syn.apply(st, KB, 1.0, {}, plan) is plan
    finally:
        syn.SYN_GATE = True


def test_runs_after_the_real_advisor_without_changing_its_contract():
    st = _st(9.8, ["Battle Ram", "Bomber", "Knight", "Arrows"], t=70.0)
    mem = {}
    out = advise.advise(st, KB, 1.0, mem)
    res = syn.apply(st, KB, 1.0, mem, out)
    assert isinstance(res, dict) and res.get("action") in ("play", "hold", "wait") and "syn_error" not in mem
    if res.get("action") == "play":
        for p in res["plan"]:
            assert len(p["to_ref"]) == 2 and len(p["to_frame"]) == 2 and p["to_ref"][1] > advise.RIVER_Y
