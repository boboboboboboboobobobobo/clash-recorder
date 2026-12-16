"""The full AI reads the corrected game clock: live t starts ~10 s after the game's 0:00."""
import brain_q


def test_times_move_to_the_game_clock_together():
    st = {"t": 112.0, "game_t": 122.0, "opponent": {"last_deploy_t": 110.0, "recent": [{"t": 109.0}]}, "last_spend": {"t": 111.0}}
    out = brain_q.game_time(st)
    assert out["t"] == 122.0 and out["opponent"]["last_deploy_t"] == 120.0
    assert out["opponent"]["recent"][0]["t"] == 119.0 and out["last_spend"]["t"] == 121.0
    assert st["t"] == 112.0 and st["opponent"]["last_deploy_t"] == 110.0          # the recorder's state is not changed
    v = brain_q.state_vec(out, None)
    assert v[21] == 1.0 and brain_q.state_vec(st, None)[21] == 0.0                # double elixir seen on time


def test_a_state_without_a_game_clock_is_left_alone():
    st = {"t": 50.0, "game_t": None}
    assert brain_q.game_time(st) is st
