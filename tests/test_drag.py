"""Robust drag (round 4): the schedule is pure data, the executor class is driven through a fake pointer (no real input is sent)."""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from clash_recorder import inputs  # noqa: E402


def test_schedule_order_hover_press_walk_settle_release():
    a, b = (1000, 1076), (700, 600)
    sc = inputs.drag_schedule(a, b)
    acts = [x[0] for x in sc]
    assert acts[:3] == ["move", "verify", "down"] and acts[-3:] == ["move", "verify", "up"]
    assert acts.count("down") == 1 and acts.count("up") == 1
    # opus latency pass: the default drag is ~0.2 s (CR_DRAG=normal); it still hovers, holds and settles, just shorter
    assert sc[0][1] == a and sc[0][2] >= 0.02                 # the pointer rests on the card before the press
    assert sc[2][2] >= 0.02                                   # and the card is held before the first move
    assert sc[-3][1] == b and sc[-3][2] >= 0.03               # rests on the target before the release
    pts = [p for act, p, _ in sc if act == "move"]
    assert pts[-1] == b and all(pts[i][1] >= pts[i + 1][1] for i in range(len(pts) - 1))   # straight up the screen, never backwards
    assert len(pts) >= 6


def test_total_drag_time_stays_under_half_a_second():
    assert sum(w for _, _, w in inputs.drag_schedule((0, 0), (300, 500))) < 0.25     # the latency pass target: about 0.2 s


class FakePointer(inputs.WinInput):
    """WinInput without a desktop: records what it would send; the cursor reaches the point after `lag` re-sent moves."""

    def __init__(self, lag: int = 0):
        self.button_down = False
        self.sent = []
        self.lag = lag
        self._target = None
        self._tries = 0

    def _send(self, flags, p=None, data=0):
        self.sent.append((flags, p))
        if flags == inputs.MOUSEEVENTF_MOVE:
            self._target = p
            self._tries += 1

    def cursor_pos(self):
        return self._target if self._tries > self.lag else (0, 0)


@pytest.fixture(autouse=True)
def no_sleep(monkeypatch):
    monkeypatch.setattr(inputs.time, "sleep", lambda s: None)


def test_drag_presses_once_and_releases_last():
    fp = FakePointer()
    fp.drag((10, 20), (200, 100))
    flags = [f for f, _ in fp.sent]
    assert flags.count(inputs.MOUSEEVENTF_LEFTDOWN) == 1 and flags[-1] == inputs.MOUSEEVENTF_LEFTUP and not fp.button_down
    assert flags.index(inputs.MOUSEEVENTF_LEFTDOWN) > 0 and fp.sent[0] == (inputs.MOUSEEVENTF_MOVE, (10, 20))


def test_a_pointer_that_lags_is_nudged_before_the_press():
    fp = FakePointer(lag=2)
    fp.drag((10, 20), (200, 100))
    first_down = [f for f, _ in fp.sent].index(inputs.MOUSEEVENTF_LEFTDOWN)
    moves_before = [p for f, p in fp.sent[:first_down] if f == inputs.MOUSEEVENTF_MOVE]
    assert moves_before.count((10, 20)) >= 2                  # the move onto the card was re-sent until the cursor arrived


def test_an_interrupted_drag_still_lets_go():
    fp = FakePointer()
    orig = fp._send
    calls = {"n": 0}

    def boom(flags, p=None, data=0):
        calls["n"] += 1
        if calls["n"] == 6:
            raise KeyboardInterrupt
        orig(flags, p, data)

    fp._send = boom
    with pytest.raises(KeyboardInterrupt):
        fp.drag((10, 20), (200, 100))
    assert not fp.button_down and fp.sent[-1][0] == inputs.MOUSEEVENTF_LEFTUP
