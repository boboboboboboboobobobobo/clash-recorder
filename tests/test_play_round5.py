"""play.py / inputs.py round 5: stale elixir, unconfirmed-drag recovery, forced focus, letterboxed layout, unnamed card, dead slot, match summary."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
import play  # noqa: E402
from clash_recorder import inputs  # noqa: E402
from clash_recorder.layout import Layout  # noqa: E402
from test_play import FakeBackend, KB, state  # noqa: E402

THREAT = [(415, 420, "Giant")]


class RelBackend(FakeBackend):
    def __init__(self, **kw):
        super().__init__(**kw)
        self.released = []
        self.focused = []

    def release(self, force=False):
        self.released.append(force)

    def bring_to_front(self, hwnd):
        self.focused.append(hwnd)
        return True


def make(be=None, root=1):
    log = []
    ex = play.Executor(KB, be or FakeBackend(), "training", False, log.append, lambda: root)
    ex.deck_path = None
    return ex, log


def tk(ex, st, now):
    return ex.tick(dict(st, wall=100.0 + now), now=now, wall=100.1 + now)


def test_a_frozen_elixir_read_is_flagged_after_two_ticks_and_logged():
    ex, log = make()
    for i in range(0, 8):
        tk(ex, state(elixir=8.1, enemies=[]), 10.0 + i)
    assert ex.stale and ex.m["stale_skips"] >= 1 and any(e["event"] == "stale_elixir" for e in log)
    assert not any(e["event"] == "stale_elixir" and e["frozen_s"] < 5.6 for e in log)          # round 7: two elixir ticks, not 3.2 s
    tk(ex, state(elixir=9.1, enemies=THREAT), 19.0)               # the read moves again: planning resumes
    assert not ex.stale and any(e["event"] == "stale_elixir_cleared" for e in log)


def test_the_cap_and_a_recent_spend_are_not_stale():
    ex, _ = make()
    for i in range(8):
        tk(ex, state(elixir=10.0, enemies=[]), 10.0 + i)
    assert not ex.stale
    ex2, _ = make()
    tk(ex2, state(elixir=6.0, enemies=THREAT), 10.0)
    assert ex2.last_batch_t == 10.0
    tk(ex2, state(elixir=6.0, enemies=[]), 12.5)
    tk(ex2, state(elixir=6.0, enemies=[]), 13.0)
    assert not ex2.stale                                           # 3 s since the spend, not since the first read


def test_confirmed_spend_is_subtracted_until_the_bar_shows_it():
    ex, _ = make()
    ex.spends = [{"slot": 1, "t": 10.0, "cost": 3, "cum": 3, "before": 8.0, "status": "confirmed"}]
    assert ex._unshown_spend(8.0, 12.0) == 3                       # bar still at 8
    assert ex._unshown_spend(5.2, 12.5) == 0                       # shown
    ex.spends = [{"slot": 1, "t": 10.0, "cost": 3, "cum": 3, "before": 8.0, "status": "confirmed"}]
    assert ex._unshown_spend(8.0, 14.5) == 0                       # expired after 4 s


def test_two_unconfirmed_drags_with_a_flat_elixir_trigger_the_recovery():
    be = RelBackend()
    ex, log = make(be)
    for k in range(2):
        ex.pending = [{"slot": 0, "card": "Knight", "cost": 3, "t": 10.0 + 3 * k, "elixir_before": 6.0, "retry": False, "hand_card": "Knight"}]
        tk(ex, state(elixir=6.0, enemies=[]), 13.0 + 3 * k)
    assert ex.m["recoveries"] == 1 and any(e["event"] == "recovery" for e in log)
    assert True in be.released and be.focused == [1]
    assert tk(ex, state(elixir=6.5, enemies=THREAT), 16.5)["why"] == "paused after a recovery"


def test_unconfirmed_drags_with_a_moving_elixir_do_not_recover():
    ex, _ = make(RelBackend())
    for k, e in enumerate((6.0, 8.0)):
        ex.pending = [{"slot": 0, "card": "Knight", "cost": 3, "t": 10.0 + 3 * k, "elixir_before": 6.0, "retry": False, "hand_card": "Knight"}]
        tk(ex, state(elixir=e, enemies=[]), 13.0 + 3 * k)
    assert ex.m["recoveries"] == 0


LAY = {"frame": [650, 1200], "viewport": [2.0, 46.0, 645.0, 1195.0], "name": "650x1200@0.560", "confidence": 1.0, "native": False,
       "arena": [1.0, 0.0], "strip_dy": -1.0, "arena_seen": False}
LWIN = {"left": 1128, "top": 26, "width": 650, "height": 1200, "screen_w": 1920, "screen_h": 1200}


def test_letterboxed_layout_maps_slots_and_targets():
    from types import SimpleNamespace
    import advise
    be = FakeBackend()
    ex, _ = make(be)
    st = dict(state(elixir=7.0, enemies=THREAT), window=LWIN, layout=LAY)
    out = tk(ex, st, 10.0)
    assert out["result"] == "played"
    lay = Layout.from_dict(LAY)
    rect = SimpleNamespace(left=LWIN["left"], top=LWIN["top"])
    for pl, (a, b) in zip(out["plays"], be.drags):
        assert a == lay.ref_to_screen(rect, advise.SLOT_CENTERS_X[pl["slot"]], advise.SLOT_Y)
        naive = (round(LWIN["left"] + advise.SLOT_CENTERS_X[pl["slot"]] * LWIN["width"] / 524),
                 round(LWIN["top"] + advise.SLOT_Y * LWIN["height"] / 868))
        assert a != naive                                          # the letterbox moved the slot
        assert inputs.inside((1128, 26, 1778, 1226), b)


def test_one_unnamed_ready_slot_is_the_one_deck_card_never_seen():
    ex, _ = make()
    ex.kb = dict(KB, your_deck_inferred=["Knight", "Archers", "Mini P.E.K.K.A", "Arrows", "Goblin Cage", "Giant", "Musketeer", "Minions"])
    ex.names_seen = {"Knight", "Archers", "Mini P.E.K.K.A", "Arrows", "Giant", "Musketeer", "Minions"}
    st = state()
    st["hand"][1] = {"slot": 1, "state": "card", "card": None}
    out = ex._name_unnamed(st)
    assert out["hand"][1]["card"] == "Goblin Cage" and ex.m["named_guesses"] == 1
    ex.names_seen.discard("Giant")                                 # two never seen: no guess
    assert ex._name_unnamed(st)["hand"][1]["card"] is None


def test_a_dead_slot_is_played_by_the_fallback_when_the_advisor_holds():
    be = FakeBackend()
    ex, log = make(be)
    ex.in_match_seen, ex.match_key, ex.match_t0 = True, None, 0.0
    for s in (0, 2, 3):
        ex.slot_played[s] = 90.0
    st = state(elixir=8.0, enemies=[], hand=["Knight", "Archers", "Knight", "Arrows"])
    out = tk(ex, st, 100.0)
    assert out["result"] == "played" and out["plays"][0]["slot"] == 1 and "fallback" in out["plays"][0]["why"]
    assert ex.m["fallback_plays"] == 1


class FakeWin:
    """api for force_foreground: the foreground changes only on the n-th SetForegroundWindow."""
    def __init__(self, succeed_on_try=1):
        self.fg, self.calls, self.n, self.succeed = 9, [], 0, succeed_on_try

    def foreground(self):
        return self.fg

    def root(self, h):
        return h

    def iconic(self, h):
        return False

    def show(self, h, cmd):
        self.calls.append(("show", cmd))

    def alt_tap(self):
        self.calls.append(("alt",))

    def thread_of(self, h):
        return h + 100

    def current_thread(self):
        return 1

    def attach(self, a, b, on):
        self.calls.append(("attach", on))

    def to_top(self, h):
        self.calls.append(("top",))

    def set_fg(self, h):
        self.n += 1
        if self.n >= self.succeed:
            self.fg = h

    def describe(self, h):
        return f"window {h}"


def test_force_foreground_uses_the_full_sequence_and_retries_with_backoff():
    api, waits = FakeWin(succeed_on_try=3), []
    r = inputs.force_foreground(api, 5, tries=4, sleep=waits.append)
    assert r == {"ok": True, "tries": 3, "holder": ""} and waits == [0.05, 0.1]
    assert [c[0] for c in api.calls[:6]] == ["show", "alt", "attach", "attach", "top", "attach"]
    assert api.calls[0] == ("show", inputs.SW_SHOW)


def test_force_foreground_reports_which_window_keeps_the_foreground():
    r = inputs.force_foreground(FakeWin(succeed_on_try=99), 5, tries=3, sleep=lambda s: None)
    assert r["ok"] is False and r["tries"] == 3 and r["holder"] == "window 9"
    assert inputs.force_foreground(FakeWin(), 9, sleep=lambda s: None)["tries"] == 1      # already in front: no calls


class StubbornBackend(FakeBackend):
    def __init__(self):
        super().__init__(front=2)
        self.last_focus = {"ok": False, "tries": 4, "holder": "Claude panel"}
        self.n = 0

    def bring_to_front(self, h):
        self.n += 1

    def foreground_info(self):
        return "Claude panel"


def test_focus_failures_are_logged_with_the_holder_and_backed_off():
    be = StubbornBackend()
    ex, log = make(be)
    for k in range(100):
        tk(ex, state(elixir=6.0 + (k % 3) * 0.2, enemies=THREAT), 10.0 + k * 0.2)
    fails = [e for e in log if e["event"] == "focus_failed"]
    assert fails and fails[0]["holder"] == "Claude panel"
    assert be.n < 8 and ex.m["focus_failures"] == len(fails)       # backoff, not a retry every 2 s


def test_match_summary_is_logged_at_match_end():
    ex, log = make(FakeBackend())
    st = dict(state(elixir=7.0, enemies=THREAT), match="m1")
    tk(ex, st, 10.0)
    tk(ex, dict(st, status="ok", in_match=False), 40.0)
    assert not [e for e in log if e["event"] == "match_summary"]    # needs 2 s of no match
    tk(ex, dict(st, status="ok", in_match=False), 42.5)
    s = [e for e in log if e["event"] == "match_summary"]
    assert len(s) == 1 and s[0]["match"] == "m1" and s[0]["plays"] >= 1
    assert {"confirm_rate", "stale_skips", "focus_failures", "recoveries", "duration_s"} <= set(s[0])
    tk(ex, dict(st, status="ok", in_match=False), 50.0)
    assert len([e for e in log if e["event"] == "match_summary"]) == 1
