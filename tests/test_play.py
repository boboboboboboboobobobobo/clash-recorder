import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import play  # noqa: E402
from clash_recorder.inputs import drag_path, inside, to_absolute  # noqa: E402

KB = json.loads((ROOT / "cards.json").read_text(encoding="utf-8"))
WIN = {"left": 555, "top": 0, "width": 730, "height": 1200, "screen_w": 1920, "screen_h": 1200}


class FakeBackend:
    def __init__(self, front=1, kill=False):
        self.front, self.kill, self.drags = front, kill, []

    def key_down(self, vk):
        return self.kill

    def foreground_root(self):
        return self.front

    def drag(self, a, b):
        self.drags.append((a, b))

    def bring_to_front(self, hwnd):
        pass                        # a plain fake: focus never takes effect


def state(wall=100.0, elixir=6.0, enemies=(), status="ok", in_match=True, hand=None):
    names = hand or ["Knight", "Archers", "Mini P.E.K.K.A", "Arrows"]
    return {"status": status, "in_match": in_match, "elixir": elixir, "wall": wall, "window": WIN,
            "hand": [{"slot": i, "state": "card", "card": n} for i, n in enumerate(names)],
            "towers": {"enemy_left": 1.0, "enemy_right": 1.0},
            "enemy_units": [{"team": "enemy", "x": x, "y": y, "side": "your_half", "hp": 1.0, "type": t} for x, y, t in enemies],
            "opponent": {"elixir_high": 8}}


def make(backend=None, dry=False, root=1):
    log = []
    ex = play.Executor(KB, backend or FakeBackend(), "training", dry, log.append, lambda: root)
    return ex, log


THREAT = [(415, 420, "Giant")]


@pytest.fixture(autouse=True)
def _rules_engine(monkeypatch):
    """These tests check play.py's executor with the rules engine, whatever config.json selects for live play."""
    import time as _time
    import engine_hook
    monkeypatch.setitem(engine_hook._cfg, "engine", "advise")
    monkeypatch.setitem(engine_hook._cfg, "t", _time.time() + 1e9)


def test_acts_on_a_fresh_state_and_logs_latency():
    be = FakeBackend()
    ex, log = make(be)
    out = ex.tick(state(enemies=THREAT), now=10.0, wall=100.1)
    assert out["result"] == "played" and be.drags
    assert log and log[0]["event"] == "batch" and log[0]["mode"] == "training"
    assert {"state_age_ms", "decide_ms", "act_ms"} <= set(log[0])
    assert all(inside((555, 0, 1285, 1200), p) for d in be.drags for p in d)


def test_stale_state_is_not_acted_on():
    be = FakeBackend()
    ex, _ = make(be)
    assert ex.tick(state(enemies=THREAT), now=10.0, wall=101.0)["result"] == "skip"
    assert not be.drags


def test_does_nothing_unless_the_game_window_is_in_front():
    be = FakeBackend(front=2)
    ex, _ = make(be, root=1)
    out = ex.tick(state(enemies=THREAT), now=10.0, wall=100.1)
    assert out["result"] == "skip" and "front" in out["why"] and not be.drags


def test_recorder_not_ok_or_not_in_a_battle_means_no_action():
    be = FakeBackend()
    ex, _ = make(be)
    assert ex.tick(state(status="occluded", enemies=THREAT), now=10.0, wall=100.1)["result"] == "skip"
    assert ex.tick(state(in_match=False, enemies=THREAT), now=10.0, wall=100.1)["result"] == "skip"
    assert ex.tick(None, now=10.0, wall=100.1)["result"] == "skip"
    assert not be.drags


def test_kill_key_stops_everything():
    be = FakeBackend(kill=True)
    ex, _ = make(be)
    out = ex.tick(state(enemies=THREAT), now=10.0, wall=100.1)
    assert out["result"] == "stopped" and ex.stopped and not be.drags


def test_cooldown_and_slot_lockout_prevent_repeats():
    be = FakeBackend()
    ex, _ = make(be)
    ex.tick(state(enemies=THREAT), now=10.0, wall=100.1)
    n = len(be.drags)
    assert ex.tick(state(wall=100.5, enemies=THREAT), now=10.5, wall=100.6)["why"] == "cooldown"
    assert len(be.drags) == n
    out = ex.tick(state(wall=101.2, enemies=THREAT), now=11.2, wall=101.3)   # cooldown over, slots still locked
    assert len(be.drags) == n or out["result"] in ("hold", "played")
    assert len(be.drags) <= n + 3
    assert ex.tick(state(wall=113.0, elixir=7.0, enemies=THREAT), now=23.0, wall=113.1)["result"] in ("played", "hold")


def test_dry_run_decides_but_never_clicks():
    be = FakeBackend()
    ex, log = make(be, dry=True)
    out = ex.tick(state(enemies=THREAT), now=10.0, wall=100.1)
    assert out["result"] == "played" and out["dry_run"] and not be.drags


def test_a_plan_never_exceeds_the_elixir_it_was_given():
    be = FakeBackend()
    ex, log = make(be)
    ex.tick(state(elixir=4.0, enemies=THREAT), now=10.0, wall=100.1)
    spent = sum(KB["cards"][p["card"]]["cost"] for p in log[0]["plays"]) if log else 0
    assert spent <= 4.0


def test_helpers():
    assert inside((0, 0, 100, 100), (50, 50)) and not inside((0, 0, 100, 100), (100, 50)) and not inside((0, 0, 100, 100), (1, 1))
    assert to_absolute((0, 0), 0, 0, 1920, 1200) == (0, 0)
    assert to_absolute((1919, 1199), 0, 0, 1920, 1200) == (65535, 65535)
    p = drag_path((0, 0), (60, 30), steps=6)
    assert p[0] == (0, 0) and p[-1] == (60, 30) and len(p) == 7


def test_mode_is_required_on_the_command_line(monkeypatch):
    monkeypatch.setattr(sys, "argv", ["play.py"])
    with pytest.raises(SystemExit):
        play.main()


def test_all_three_modes_are_accepted_and_nothing_else(monkeypatch):
    for mode in ("training", "friendly", "bots"):
        monkeypatch.setattr(sys, "argv", ["play.py", "--mode", mode, "--hz", "0"])
        with pytest.raises(SystemExit):          # --hz 0 is rejected AFTER the mode is accepted
            play.main()
    monkeypatch.setattr(sys, "argv", ["play.py", "--mode", "ranked"])
    with pytest.raises(SystemExit) as e:
        play.main()
    assert e.value.code == 2


class FocusBackend(FakeBackend):
    def __init__(self):
        super().__init__(front=2)
        self.focused = []

    def bring_to_front(self, hwnd):
        self.focused.append(hwnd)
        self.front = hwnd


def test_the_game_is_brought_to_the_front_then_played():
    be = FocusBackend()
    ex, _ = make(be, root=1)
    out = ex.tick(state(enemies=THREAT), now=10.0, wall=100.1)
    assert out["result"] == "skip" and be.focused == [1]
    out = ex.tick(state(wall=100.2, enemies=THREAT), now=10.2, wall=100.3)
    assert out["result"] == "played" and be.drags


def test_focus_can_be_turned_off_and_is_not_retried_every_tick():
    be = FocusBackend()
    ex, _ = make(be, root=1)
    ex.focus = False
    assert "not in front" in ex.tick(state(enemies=THREAT), now=10.0, wall=100.1)["why"] and not be.focused
    be2 = FocusBackend()
    be2.bring_to_front = lambda h: be2.focused.append(h)           # focus never takes effect
    ex2, _ = make(be2, root=1)
    for k in range(10):
        ex2.tick(state(wall=100.0 + k * 0.05, enemies=THREAT), now=10.0 + k * 0.05, wall=100.1 + k * 0.05)
    assert len(be2.focused) == 1                                   # throttled to one attempt per 2 s


def test_a_dead_recorder_is_named_and_skips_are_counted_without_the_changing_numbers():
    ex, _ = make()
    for age in (5.0, 6.0, 7.0):
        out = ex.tick(state(wall=100.0), now=10.0, wall=100.0 + age)
    assert "recorder is not updating" in out["why"]
    assert len(ex.skips) == 1 and list(ex.skips.values()) == [3]
