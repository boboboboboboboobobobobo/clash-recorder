import pytest

from clash_recorder import cards
from clash_recorder.opponent import OpponentModel

KB = cards.load()


def units(*xy):
    return [{"x": x, "y": y} for x, y in xy]


def test_card_table_is_self_consistent():
    names = set(KB["cards"])
    for n, c in KB["cards"].items():
        assert c["cost"] in range(1, 10) and c["cost_source"] in ("observed", "memory")
        assert all(a in names for a in c["answered_by"]), n
    assert all(d in names for d in KB["your_deck_inferred"])
    observed = {"Knight": 3, "Archers": 3, "Arrows": 3, "Minions": 3, "Spear Goblins": 2,
                "Musketeer": 4, "Mini P.E.K.K.A": 4, "Giant": 5, "Fireball": 4}
    assert all(KB["cards"][n]["cost"] == c for n, c in observed.items())


def test_answers_in_hand_respect_elixir_and_cost_order():
    hand = ["Knight", "Archers", "Mini P.E.K.K.A", "Arrows"]
    assert cards.answers_in_hand(KB, "Giant", hand, 5.0) == ["Knight", "Mini P.E.K.K.A"]
    assert cards.answers_in_hand(KB, "Giant", hand, 3.0) == ["Knight"]
    assert cards.answers_in_hand(KB, "Unknown Card", hand, 10.0) == []


def test_regen_phases():
    assert cards.regen_seconds_per_elixir(KB, 10) == 2.8
    assert cards.regen_seconds_per_elixir(KB, 130) == 1.4


def test_regen_alone_fills_to_the_cap():
    m = OpponentModel(KB)
    for k in range(0, 200):
        m.update(k * 0.25, [])
    snap = m.snapshot()
    assert snap["elixir_est"] == 10.0 and snap["deploys_seen"] == 0


def test_a_deploy_group_is_charged_once_and_a_moving_unit_is_not_new():
    m = OpponentModel(KB)
    t = 0.0
    for _ in range(40):                     # 10 s with nothing: reaches about 8.6
        m.update(t, [])
        t += 0.25
    before = m.snapshot()["elixir_est"]
    for step in range(12):                  # three goblins appear together, then walk 8 px per sample
        m.update(t, units((200 + step * 8, 150), (210 + step * 8, 160), (190 + step * 8, 155)))
        t += 0.25
    m.update(t + 2, [])                     # cluster closes
    snap = m.snapshot()
    assert snap["deploys_seen"] == 1        # one card, not three, and the walking did not re-trigger
    assert snap["elixir_est"] < before
    assert snap["elixir_low"] <= snap["elixir_est"] <= snap["elixir_high"]


def test_two_separate_cards_are_two_deploys():
    m = OpponentModel(KB)
    t = 0.0
    for _ in range(20):
        m.update(t, [])
        t += 0.25
    m.update(t, units((150, 300)))
    t += 0.25
    m.update(t, units((150, 300), (400, 320)))   # a second, far-away unit
    t += 0.25
    m.update(t, units((150, 305), (400, 325)))   # a card counts once it has been seen on two samples
    m.update(t + 3, [])
    assert m.snapshot()["deploys_seen"] == 2


def test_clock_offset_gives_the_opponent_a_head_start():
    a, b = OpponentModel(KB, clock_offset_s=0.0), OpponentModel(KB, clock_offset_s=8.4)
    a.update(0.0, [])
    b.update(0.0, [])
    assert b.snapshot()["elixir_est"] == pytest.approx(5 + 8.4 / 2.8, abs=0.1)
    assert a.snapshot()["elixir_est"] == 5.0


def test_typed_deploys_are_charged_the_card_cost():
    from clash_recorder.opponent import group_cost
    assert group_cost(["Giant"]) == 5
    assert group_cost(["Minions", "Minions", "Minions"]) == 3            # one card, three units
    assert group_cost(["Goblins"] * 3 + ["Goblins"]) == 2               # recorder cycle 2: one card per type per deployment (a deck has one copy)
    assert group_cost(["Skeletons"] * 3) == 1 and group_cost(["Skeletons"] * 9) == 3   # army vs three skeletons
    assert group_cost([None, None]) is None and group_cost([]) is None
    assert group_cost(["Giant", None, "Skeletons"]) == 5 + 1


def test_opponent_model_uses_types_when_given():
    m = OpponentModel(KB)
    t = 0.0
    for _ in range(20):
        m.update(t, [])
        t += 0.25
    before = m.snapshot()["elixir_est"]
    m.update(t, [{"x": 200, "y": 250, "type": "Giant"}])
    m.update(t + 0.3, [{"x": 200, "y": 255, "type": "Giant"}])
    m.update(t + 3, [])
    d = m.deploys[-1]
    assert d["typed"] and d["assumed_cost"] == 5 and d["types"] == ["Giant"]
    after = m.snapshot()["elixir_est"]      # the 5 spent, less about 1.1 regenerated while the cluster closes
    assert before - 4.5 <= after + 1.5 and after <= before - 3.0


# ---- persistent tracking: a unit that flickers out or moves fast is not a new card

def _drive(model, frames):
    """frames: list of (t, [unit dicts]); returns all deployments closed."""
    out = []
    for t, units in frames:
        out += model.update(t, units)
    out += model.update(frames[-1][0] + 3.0, [])      # let the last cluster close
    return out


def u(x, y, ty=None, stale=False):
    return {"x": x, "y": y, "type": ty, "stale": stale}


def test_a_unit_that_flickers_out_and_back_is_one_deployment():
    m = OpponentModel(KB)
    frames = [(0.0, []), (0.25, [u(200, 150, "Giant")]), (0.5, [u(205, 160, "Giant")]),
              (0.75, []), (1.0, []), (1.5, []), (2.0, []),                       # badge hidden for 1.5 s
              (2.25, [u(210, 200, "Giant")]), (2.5, [u(215, 215, "Giant")])]
    assert len(_drive(m, frames)) == 1


def test_a_fast_unit_is_followed_not_recounted():
    m = OpponentModel(KB)
    frames = [(0.0, [])] + [(0.25 * k, [u(150 + 28 * k, 120 + 40 * k, "Minions")]) for k in range(1, 9)]   # 28 px and 40 px per sample
    assert len(_drive(m, frames)) == 1


def test_two_different_known_types_next_to_each_other_are_two_cards():
    m = OpponentModel(KB)
    frames = [(0.0, []), (0.25, [u(200, 150, "Giant"), u(215, 160, "Minions")]), (0.5, [u(200, 160, "Giant"), u(215, 170, "Minions")])]
    deps = _drive(m, frames)
    assert sorted(t for d in deps for t in d["types"]) == ["Giant", "Minions"]


def test_skeletons_next_to_a_tombstone_are_its_spawn_not_new_cards():
    m = OpponentModel(KB)
    frames = [(0.0, []), (0.25, [u(300, 300, "Tombstone")]), (0.5, [u(300, 300, "Tombstone")])]
    frames += [(1.0 + 0.25 * k, [u(300, 300, "Tombstone"), u(290 + 10 * k, 320, "Skeletons")]) for k in range(6)]
    frames += [(3.0 + 0.25 * k, [u(300, 300, "Tombstone"), u(280 - 10 * k, 330, None)]) for k in range(4)]
    deps = _drive(m, frames)
    assert [d["types"] for d in deps] == [["Tombstone"]]


def test_a_genuinely_new_unit_far_away_still_counts():
    m = OpponentModel(KB)
    frames = [(0.0, [])] + [(0.25 + 0.5 * k, [u(150, 150 + 10 * k, "Giant")]) for k in range(8)]          # the Giant walks on
    frames += [(4.25, [u(150, 230, "Giant"), u(420, 140, "Goblins")]), (4.5, [u(150, 240, "Giant"), u(420, 150, "Goblins")])]
    assert len(_drive(m, frames)) == 2
