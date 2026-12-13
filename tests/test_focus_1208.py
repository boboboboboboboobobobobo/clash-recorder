"""Focus recovery 1208: judge_cover (what blocks an unfocused drag), escalation in force_foreground, and the Executor focus block
(play into a visible game while a toast holds the foreground, faster retries when blind, focus_regained logging). Fake backends only."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
from clash_recorder import inputs  # noqa: E402
import test_play_round5 as r  # noqa: E402


def pts(*fy_list):
    return [{"fx": 0.5, "fy": fy, "title": "t", "class": "c"} for fy in fy_list]


def test_judge_cover_toast_in_a_corner_does_not_block_but_card_bar_does():
    assert inputs.judge_cover([])[0]
    ok, why = inputs.judge_cover(pts(0.12, 0.28))                 # 2 of 15 arena samples
    assert ok and "arena points covered" in why
    assert not inputs.judge_cover(pts(0.94))[0]                   # anything on the cards blocks
    assert not inputs.judge_cover(pts(0.12, 0.28, 0.44, 0.6, 0.76, 0.12))[0]       # more than a third of the arena


class HeavyWin(r.FakeWin):
    def __init__(self, succeed_on_try):
        super().__init__(succeed_on_try=99)
        self.succ = succeed_on_try
        self.calls_by_try = []

    def allow_any(self):
        self.calls.append(("allow",))

    def lock_timeout(self, ms):
        self.calls.append(("lock", ms))
        return 7 if ms is None else None

    def switch_to(self, h):
        self.calls.append(("switch",))
        if len([c for c in self.calls if c[0] == "alt"]) >= self.succ:
            self.fg = h

    def topmost_pulse(self, h):
        self.calls.append(("pulse",))


def test_force_foreground_escalates_from_the_second_try_and_restores_the_lock_timeout():
    api = HeavyWin(succeed_on_try=3)
    res = inputs.force_foreground(api, 5, tries=4, sleep=lambda s: None)
    assert res["ok"] and res["tries"] == 3
    kinds = [c[0] for c in api.calls]
    first = kinds[:kinds.index("allow")]                            # everything before the first heavy remedy = try 1
    assert first.count("alt") == 1 and "switch" not in first and "lock" not in first
    assert "allow" in kinds and ("lock", 0) in api.calls and ("lock", 7) in api.calls   # restored after each heavy try
    assert api.calls.count(("lock", 0)) == api.calls.count(("lock", 7))


def test_force_foreground_without_the_new_helpers_behaves_as_before():
    res = inputs.force_foreground(r.FakeWin(succeed_on_try=99), 5, tries=2, sleep=lambda s: None)
    assert res["ok"] is False and res["holder"] == "window 9"


class ToastBackend(r.FakeBackend):
    """The foreground is a toast (root 99); `clear` says whether drags can reach the game."""
    def __init__(self, clear=True):
        super().__init__()
        self.clear, self.focused, self.fg = clear, [], 99
        self.last_cover = {"ok": clear, "why": "x", "covering": ["Windows.UI.Core.CoreWindow|New notification"]}

    def foreground_root(self):
        return self.fg

    def bring_to_front(self, hwnd):
        self.focused.append(hwnd)
        return self.fg == hwnd

    def play_clear(self, hwnd):
        return self.clear

    def foreground_info(self):
        return "toast"


def run(be, n=6, dt=0.1, elixir=8.0):
    ex, log = r.make(be)
    ex.focus = True
    ex.in_match_seen, ex.match_key, ex.match_t0 = True, None, 0.0
    for s in (0, 2, 3):
        ex.slot_played[s] = 90.0
    st = r.state(elixir=elixir, enemies=[], hand=["Knight", "Archers", "Knight", "Arrows"])
    return ex, log, [r.tk(ex, st, 100.0 + dt * i) for i in range(n)]


def test_play_continues_into_an_uncovered_game_after_one_failed_focus_attempt():
    be = ToastBackend(clear=True)
    ex, log, outs = run(be)
    assert outs[0]["why"] == "bringing the game window to the front" and len(be.focused) == 1
    assert any(o["result"] == "played" for o in outs[1:])
    assert any(e["event"] == "play_unfocused" and e["cover"] for e in log)
    assert any(e["event"] == "focus_failed" and e["play_clear"] is True for e in log)


def test_blocked_game_retries_focus_every_half_second_and_logs_what_covers_it_once():
    be = ToastBackend(clear=False)
    ex, log, outs = run(be, n=40, dt=0.1)                         # 4 s
    assert all(o["result"] == "skip" for o in outs)
    assert 3 <= len(be.focused) <= 5                              # 0, 0.5, 1.5, 3.5 s (0.5 / 1 / 2 s backoff); the old schedule gave 2
    blocked = [e for e in log if e["event"] == "play_blocked"]
    assert len(blocked) == 1 and blocked[0]["cover"]["covering"] and blocked[0]["holder"] == "toast"


def test_focus_regained_is_logged_with_the_blind_time():
    be = ToastBackend(clear=False)
    ex, log, _ = run(be, n=10, dt=0.1)
    be.fg = 1
    st = r.state(elixir=3.0, enemies=[], hand=["Knight", "Archers", "Knight", "Arrows"])
    r.tk(ex, st, 105.0)
    ev = [e for e in log if e["event"] == "focus_regained"]
    assert len(ev) == 1 and ev[0]["lost_s"] >= 4.9 and ex.focus_fails == 0


def test_backend_without_play_clear_falls_back_to_game_uncovered_and_no_focus_plays_when_clear():
    class Old(ToastBackend):
        play_clear = None

        def game_uncovered(self, hwnd):
            return True
    ex, log, outs = run(Old())
    assert any(o["result"] == "played" for o in outs[1:])
    be = ToastBackend(clear=True)
    ex2, log2 = r.make(be)
    ex2.focus = False                                              # --no-focus: never grabs, but plays when the game is reachable
    ex2.in_match_seen, ex2.match_key, ex2.match_t0 = True, None, 0.0
    for s in (0, 2, 3):
        ex2.slot_played[s] = 90.0
    st = r.state(elixir=8.0, enemies=[], hand=["Knight", "Archers", "Knight", "Arrows"])
    assert any(r.tk(ex2, st, 100.0 + 0.1 * i)["result"] == "played" for i in range(3)) and not be.focused
