"""planner.py: picks counters, kites from the attacker's position, Arrows on swarms, advise.py's output contract, perception fallbacks."""
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import planner  # noqa: E402
from clash_recorder import tiles as T  # noqa: E402
from crsim import cards as C  # noqa: E402
from crsim.arena import Arena  # noqa: E402
from crsim.synth import Perceiver  # noqa: E402

KB = json.loads((ROOT / "cards.json").read_text(encoding="utf-8"))


def scenario(enemies, hand, elixir=7.0, t=40.0, opp_el=4.0, friends=(), typing=1.0):
    a = Arena(t=t, elixir=(elixir, opp_el))
    for c, x, y in enemies:
        for s, n in C.card_spec(c, 4).units:
            a.add_unit(1, s, x, y, n, deploy=0)
    for c, x, y in friends:
        for s, n in C.card_spec(c, C.our_levels().get(c, 4)).units:
            a.add_unit(0, s, x, y, n, deploy=0)
    p = Perceiver(typing_rate=typing)
    p.state(a, hand)
    a.step(0.2)
    return p.state(a, hand)


def decide(st, budget=200.0):
    return planner.plan(st, KB, 1.0, {}, budget_ms=budget)


def tile_of(out):
    return T.ref_to_tile(*out["to_ref"])


def test_no_musketeer_onto_mini_pekka():
    out = decide(scenario([("Mini P.E.K.K.A", 14, 15.0)], ["Musketeer", "Skeletons", "Knight", "Arrows"]))
    assert out["action"] == "play"
    assert out["card"] in ("Skeletons", "Knight"), out["why"]


def test_arrows_on_minion_horde():
    out = decide(scenario([("Minion Horde", 14, 18.5)], ["Arrows", "Knight", "Mini P.E.K.K.A", "Giant"]))
    assert out["action"] == "play" and out["card"] == "Arrows", out.get("why")


def test_arrows_on_skeleton_army_when_no_splash():
    out = decide(scenario([("Skeleton Army", 14, 18.5)], ["Arrows", "Giant", "Musketeer", "Goblin Cage"]))
    assert out["action"] == "play" and out["card"] == "Arrows", out.get("why")


def test_kite_point_follows_the_attacker():
    hand = ["Skeletons", "Giant", "Arrows", "Musketeer"]
    o1 = decide(scenario([("Mini P.E.K.K.A", 14, 14.5)], hand))
    o2 = decide(scenario([("Mini P.E.K.K.A", 3, 17.5)], hand))
    assert o1["card"] == "Skeletons" and o2["card"] == "Skeletons", (o1["why"], o2["why"])
    x1, _ = tile_of(o1)
    x2, _ = tile_of(o2)
    assert x1 < 14.0 and x2 > 3.0, "the decoy is placed toward the centre of the attacker's lane"
    assert abs(x1 - x2) > 3.0, "not one fixed kite spot"


def test_counter_to_giant():
    # 2026-11-27: the planner times its plays, so let the Giant walk (one decision every 0.25 s) until it answers
    a = Arena(t=40.0, elixir=(7.0, 4.0))
    for s, n in C.card_spec("Giant", 4).units:
        a.add_unit(1, s, 14, 15.5, n, deploy=0)
    hand = ["Mini P.E.K.K.A", "Arrows", "Archers", "Skeletons"]
    p, mem, out = Perceiver(typing_rate=1.0), {}, {}
    for _ in range(16):
        a.step(0.25)
        out = planner.plan(p.state(a, hand), KB, 1.0, mem, budget_ms=200.0)
        if out["action"] == "play":
            break
    assert out["action"] == "play" and out["card"] in ("Mini P.E.K.K.A", "Archers"), out["why"]


def test_output_contract_and_latency():
    st = scenario([("Knight", 3, 16.0), ("Archers", 3, 12.0)], ["Musketeer", "Skeletons", "Mini P.E.K.K.A", "Arrows"])
    decide(st)          # warm caches
    t = time.perf_counter()
    out = planner.plan(st, KB, 1.0, {})
    ms = (time.perf_counter() - t) * 1000
    assert ms < 120, ms
    if out["action"] == "play":
        for k in ("slot", "card", "cost", "lane", "from_frame", "to_frame", "to_ref", "why", "plan"):
            assert k in out
        assert out["plan"][0]["slot"] == out["slot"]
    else:
        assert "why" in out


def test_untyped_units_do_not_break_it():
    st = scenario([("Mini P.E.K.K.A", 14, 16.0), ("Goblins", 3, 17.0)], ["Musketeer", "Skeletons", "Knight", "Arrows"], typing=0.0)
    assert all(u["type"] is None for u in st["enemy_units"])
    out = decide(st)
    assert out["action"] in ("play", "wait") and "planner_error" not in out


def test_waits_for_recorder_problems():
    assert planner.plan({"status": "occluded"}, KB)["action"] == "wait"
    assert planner.plan({"status": "ok", "in_match": True, "elixir": None, "hand": []}, KB)["action"] == "wait"


def test_no_spell_into_empty_board():
    out = decide(scenario([], ["Arrows", "Giant", "Musketeer", "Knight"], elixir=5.0))
    assert not (out["action"] == "play" and out["card"] == "Arrows")
