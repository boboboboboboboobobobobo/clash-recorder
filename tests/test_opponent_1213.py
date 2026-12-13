"""2026-12-13 opponent elixir round (tools/opp_elixir_bench.py): unseen spend as a share of regeneration, optional charge on note_play."""
from clash_recorder import cards
from clash_recorder import opponent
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


def test_after_a_seen_play_a_long_quiet_spell_settles_below_seven_and_the_bounds_stay_ordered():
    m = OpponentModel(KB)
    t = play(m, 1.0, 120, "Knight")
    quiet(m, t, 60)
    assert m.deploys and 3.0 < m.mid < 7.0
    assert m.hi == 10.0                                   # the upper bound never drains
    assert m.lo < m.mid                                   # the lower bound drains harder
    s = m.snapshot()
    assert 0.0 <= s["elixir_low"] <= s["elixir_est"] <= s["elixir_high"] <= 10.0


def test_nothing_is_drained_before_the_first_seen_play():
    m = OpponentModel(KB)
    quiet(m, 0.0, 30)
    assert not m.deploys and m.mid == m.lo == m.hi == 10.0


def test_the_drain_follows_the_regeneration_rate():
    """In double elixir twice as much is regenerated per second, so twice as much is spent unseen: the level the estimate settles at
    does not rise with the rate (the per-second drain let it)."""
    levels = []
    for start in (1.0, 125.0):
        m = OpponentModel(KB)
        m.update(start - 0.5, [])
        t = play(m, start, 120, "Knight")
        quiet(m, t, 40)
        levels.append(m.mid)
    assert abs(levels[0] - levels[1]) < 0.3


def test_the_old_drain_per_second_is_still_there_when_the_share_is_switched_off(monkeypatch):
    monkeypatch.setattr(opponent, "UNSEEN_SHARE", None)
    m = OpponentModel(KB)
    t = play(m, 1.0, 120, "Knight")
    quiet(m, t, 60)
    assert 7.0 < m.mid < 9.0 and m.hi == 10.0


def test_note_play_charges_only_when_a_cost_is_given():
    m = OpponentModel(KB)
    m.update(0.0, [])
    m.update(5.6, [])                                     # 5 + 2 regenerated
    before = (m.mid, m.lo, m.hi)
    m.note_play(5.6, "Fireball")
    assert (m.mid, m.lo, m.hi) == before
    m.note_play(5.7, "Fireball", cost=4)
    assert abs(m.mid - (before[0] - 4)) < 1e-9 and abs(m.hi - (before[2] - 4)) < 1e-9
    m.note_play(5.8, "Rocket", cost=6)                    # more than they are thought to hold: never below 0
    assert m.mid == 0.0 and m.lo == 0.0 and m.hi >= 0.0
    assert [c for _, c in m.extra_plays] == ["Fireball", "Fireball", "Rocket"]
