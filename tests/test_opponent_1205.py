"""Opponent elixir counter, round 2026-12-05 (f): replay of the day's 44 matches against the recorder's deploy clocks.

Before -> after on those matches: plays with a deploy clock nearby 487 of 640 -> 579 of 662, clocks answered by a play 463 -> 551 of 661,
named plays the estimate could not pay for 38 -> 6."""
import json
from pathlib import Path

from clash_recorder import opponent as O

KB = json.loads((Path(__file__).resolve().parent.parent / "cards.json").read_text(encoding="utf-8"))


def u(x, y, ty=None):
    return {"team": "enemy", "x": float(x), "y": float(y), "type": ty, "stale": False}


def model(t0=30.0):
    m = O.OpponentModel(KB)
    t = 0.0
    while t < t0:
        m.update(t, [])
        t += 0.25
    return m, t


def run(m, t, frames, dt=0.25):
    for us in frames:
        m.update(t, us)
        t += dt
    return t


def test_a_new_card_far_behind_a_lost_unit_is_a_new_card():
    """20261205-123725_m7 118.5 s: a Cannon placed 124 px up the field was linked to a Minion lost 2.7 s earlier and never charged."""
    m, t = model()
    t = run(m, t, [[u(410, 250 + 8 * k, "Minions")] for k in range(14)])
    assert [d["card"] for d in m.deploys] == ["Minions"]
    t = run(m, t, [[] for _ in range(10)])                                   # the Minion is gone for 2.5 s
    t = run(m, t, [[u(330, 240, "Cannon")] for _ in range(10)])
    assert [d["card"] for d in m.deploys] == ["Minions", "Cannon"]


def test_the_next_card_on_the_same_tile_is_not_the_unit_that_walked_off():
    """20261205-185706_m9 31.3 s: the bots drop card after card on one bridge tile; a Battle Ram there was taken for a unit lost 3 s before."""
    m, t = model()
    t = run(m, t, [[u(170, 304 + 5 * k, "Knight")] for k in range(8)])       # last seen at y 339
    t = run(m, t, [[] for _ in range(12)])
    t = run(m, t, [[u(170, 304 + (3 * k if k > 4 else 0), "Battle Ram")] for k in range(12)])
    assert [d["card"] for d in m.deploys] == ["Knight", "Battle Ram"]


def test_minions_placed_on_their_own_tower_are_charged_once_they_fly_out():
    """Every unit born inside a tower sprite used to be dropped (123725_m7 108 s: Minions at (397..424, 186..237) never charged)."""
    m, t = model()
    run(m, t, [[u(400, 200 + 9 * k, None if k < 4 else "Minions"), u(425, 205 + 9 * k, None if k < 4 else "Minions")] for k in range(16)])
    assert len(m.deploys) == 1 and m.deploys[0]["card"] == "Minions" and m.deploys[0]["assumed_cost"] == 3


def test_a_building_named_on_their_tower_is_a_card_and_a_still_unnamed_blob_is_not():
    m, t = model()
    t = run(m, t, [[u(158, 244, "Goblin Cage")] for _ in range(12)])         # 123725_m2 40.8 s: inside the left tower sprite
    assert [d["card"] for d in m.deploys] == ["Goblin Cage"]
    m2, t2 = model()
    run(m2, t2, [[u(400, 158), u(320, 40), u(160, 160)] for _ in range(20)])  # tower tops and the king's crown: 41 of 83 unnamed plays without a clock
    assert m2.deploys == [] and m2.mid == 10.0


def test_a_held_tower_blob_is_not_released_by_a_unit_appearing_somewhere_else():
    """141945_m4: the blob at (266,123) was charged 3.5 three times, each time a unit showed up 100+ px away within its memory."""
    m, t = model()
    t = run(m, t, [[u(266, 123)], [u(266, 123)]])
    t = run(m, t, [[] for _ in range(4)])
    run(m, t, [[u(202, 240 + 6 * k, "Knight")] for k in range(10)])
    assert [d["card"] for d in m.deploys] == ["Knight"]


def test_battle_ram_barbarians_are_not_a_second_card_but_a_real_barbarians_card_is():
    m, t = model()
    t = run(m, t, [[u(170, 304 + 4 * k, "Battle Ram")] for k in range(12)])  # ram walks to y 348 and breaks
    spent = m.charged
    t = run(m, t, [[u(165, 352 + 3 * k, "Barbarians"), u(185, 356 + 3 * k, "Barbarians")] for k in range(8)])
    assert [d["card"] for d in m.deploys] == ["Battle Ram"] and m.charged == spent and m.spawned >= 1
    t = run(m, t, [[] for _ in range(40)])
    run(m, t, [[u(400 + 12 * i, 300 + 4 * k, "Barbarians") for i in range(5)] for k in range(10)])
    assert [d["card"] for d in m.deploys] == ["Battle Ram", "Barbarians"] and m.deploys[-1]["assumed_cost"] == 5 and m.deploys[-1]["units"] == 5


def test_tombstone_skeletons_first_seen_down_the_lane_are_free_and_the_stone_found_again_is_the_same_stone():
    """185706_m11: Tombstone at (396,300), skeletons first seen at y 370-375 charged 1 each, the stone charged again 10 s later."""
    m, t = model()
    stone = u(396, 300, "Tombstone")
    t = run(m, t, [[stone] for _ in range(10)])
    t = run(m, t, [[stone, u(415, 372 + 2 * k, "Skeletons")] for k in range(6)])
    t = run(m, t, [[] for _ in range(20)])                                   # hidden for 5 s
    run(m, t, [[u(398, 300, "Tombstone")] for _ in range(10)])
    assert [d["card"] for d in m.deploys] == ["Tombstone"] and m.charged == 3


def test_two_cards_on_one_spot_are_two_plays_each_with_its_name_and_cost():
    m, t = model()
    run(m, t, [[u(200, 300 + 5 * k, "Giant"), u(215, 310 + 5 * k, "Knight")] for k in range(10)])
    assert sorted((d["card"], d["assumed_cost"]) for d in m.deploys) == [("Giant", 5), ("Knight", 3)]
    s = m.snapshot()
    assert s["last_deploy_card"] in ("Giant", "Knight") and s["last_deploy_cost"] in (3, 5)
    assert all(r["card"] and r["cost"] in (3, 5) for r in s["recent"])        # the panel's "last:" line shows one card, not "unknown troop (8)"


def test_one_card_of_several_units_is_priced_once():
    for name, n, cost in (("Goblins", 4, 2), ("Spear Goblins", 3, 2), ("Archers", 2, 3), ("Skeleton Dragons", 2, 4), ("Minions", 3, 3)):
        m, t = model()
        run(m, t, [[u(380 + 14 * i, 300 + 5 * k + 3 * i, name) for i in range(n)] for k in range(12)])
        assert [(d["card"], d["assumed_cost"]) for d in m.deploys] == [(name, cost)], name
        assert m.charged == cost, name


def test_an_unnamed_play_never_costs_more_than_they_hold_and_a_named_one_tightens_the_range():
    m, t = model()
    m.mid, m.lo, m.hi = 2.2, 1.0, 6.0
    t = run(m, t, [[u(300, 300 + 5 * k)] for k in range(8)])
    d = m.deploys[-1]
    assert not d["typed"] and 1.0 <= d["assumed_cost"] <= d["had"] < 3.5 and not d["over_budget"] and m.over_budget == 0
    m.mid, m.lo, m.hi = 6.0, 2.0, 9.0
    t = run(m, t, [[] for _ in range(8)])
    lo0, hi0 = m.lo, m.hi
    run(m, t, [[u(170, 300 + 5 * k, "Giant")] for k in range(8)])
    assert m.deploys[-1]["card"] == "Giant" and not m.deploys[-1]["over_budget"]
    assert m.lo <= m.mid <= m.hi and m.lo < 0.5                               # they held at least 5: the low bound (2-and-a-bit) is about 0 after it
    assert (m.hi - m.lo) < (hi0 - lo0) + 1.5


def test_an_unaffordable_named_play_reprices_the_guesses_before_it():
    """A named card they could not pay for means the earlier guesses were too dear: an unnamed 3.5 drops toward 1, a P.E.K.K.A becomes a Mini."""
    m, t = model()
    m.mid = m.lo = m.hi = 8.0
    t = run(m, t, [[u(410, 300 + 5 * k, "P.E.K.K.A")] for k in range(10)])   # 7 of 8.x
    assert m.deploys[-1]["card"] == "P.E.K.K.A"
    t = run(m, t, [[] for _ in range(6)])
    t = run(m, t, [[u(170, 300 + 5 * k, "Valkyrie")] for k in range(10)])    # 4 more, a few seconds later: only if the first was the Mini
    assert [d["card"] for d in m.deploys] == ["Mini P.E.K.K.A", "Valkyrie"] and m.deploys[0].get("relabelled")
    assert m.over_budget == 0 and m.mid >= 0.0


def test_a_name_seen_once_does_not_reprice_an_unnamed_play():
    """185706_m9 11.4 s: one 'Wizard' sample on a dying unit turned a 3.5 guess into 5."""
    m, t = model()
    t = run(m, t, [[u(170, 324 + 4 * k)] for k in range(10)])
    assert len(m.deploys) == 1 and not m.deploys[0]["typed"]
    run(m, t, [[u(170, 364, "Wizard")]] + [[u(170, 366)] for _ in range(6)])
    assert not m.deploys[0]["typed"] and m.retyped == 0


def test_a_giant_found_again_down_the_lane_is_the_same_giant():
    m, t = model()
    t = run(m, t, [[u(276, 120 + 5 * k, "Giant")] for k in range(10)])
    t = run(m, t, [[] for _ in range(24)])                                   # hidden for 6 s (longer than the track memory)
    run(m, t, [[u(270, 300 + 5 * k, "Giant")] for k in range(10)])
    assert [d["card"] for d in m.deploys] == ["Giant"] and m.charged == 5


def test_regeneration_follows_the_three_phases_of_the_match_clock():
    m = O.OpponentModel(KB)
    assert abs(m._gain(0.0, 28.0) - 10.0) < 0.2                              # 2.8 s per elixir
    assert abs(m._gain(120.0, 134.0) - 10.0) < 0.2                           # double from 2:00 (measured 1.3-1.4 on our own bar)
    assert abs(m._gain(240.0, 249.3) - 10.0) < 0.3                           # triple in the last minute of overtime (measured 0.84-0.92)


def test_estimate_stays_inside_zero_to_ten_and_inside_its_range():
    m, t = model(5.0)
    names = ["Giant", "Knight", "Musketeer", "Valkyrie", "Wizard", "Bomber", "Archers", "Minions"]
    for k in range(40):
        ty = names[k % len(names)] if k % 3 else None
        t = run(m, t, [[u(110 + 40 * (k % 8), 300 + 6 * j, ty)] for j in range(5)])
        assert 0.0 <= m.lo <= m.mid <= m.hi <= 10.0
