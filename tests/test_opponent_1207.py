"""2026-12-07 opponent elixir round: unseen-spend drain, cycle rule, Mirror, first-sample regeneration, Elixir Collector."""
from clash_recorder import cards
from clash_recorder.opponent import OpponentModel

KB = cards.load()


def u(x, y, ty=None):
    return {"x": x, "y": y, "type": ty, "stale": False}


def play(m, t, x, ty, y=300):
    for k in range(4):
        m.update(t + 0.3 * k, [u(x, y + 6 * k, ty)])
    m.update(t + 5.0, [])
    return t + 5.0


def quiet(m, t0, secs):
    t = t0
    while t < t0 + secs:
        t += 0.25
        m.update(t, [])
    return t


def test_first_sample_after_t0_still_gets_its_regeneration():
    m = OpponentModel(KB, clock_offset_s=0.0)
    m.update(14.0, [])
    assert abs(m.mid - 10.0) < 1e-9 and m.mid == m.hi          # 5 + 14 / 2.8


def test_estimate_does_not_sit_at_the_cap_once_plays_are_seen_but_the_upper_bound_does():
    m = OpponentModel(KB)
    t = play(m, 1.0, 120, "Knight")
    quiet(m, t, 40)
    assert m.deploys and m.mid < 9.0 and m.hi == 10.0 and m.lo <= m.mid <= m.hi


def test_a_card_again_within_three_plays_is_not_a_new_play_but_a_mirror_is_charged_one_more():
    m = OpponentModel(KB)
    t = play(m, 1.0, 120, "Knight")
    t = quiet(m, t, 20)
    t = play(m, t, 420, "Knight")                              # same card: cannot be back in the cycle yet
    assert [d["card"] for d in m.deploys] == ["Knight"]
    m2 = OpponentModel(KB)
    m2.pool = {"Knight", "Mirror"}
    t = play(m2, 1.0, 120, "Knight")
    t = quiet(m2, t, 20)
    play(m2, t, 420, "Knight")
    assert [d["card"] for d in m2.deploys] == ["Knight", "Knight"] and m2.deploys[1]["assumed_cost"] == 4 and m2.deploys[1]["mirror"]


def test_an_elixir_collector_adds_income():
    a, b = OpponentModel(KB), OpponentModel(KB)
    for m in (a, b):
        t = play(m, 1.0, 140, "Elixir Collector", y=250) if m is a else play(m, 1.0, 140, "Knight", y=250)
        m.mid = m.lo = m.hi = 0.0
        quiet(m, t, 10)
    assert a.collectors and a.mid > b.mid + 0.5
