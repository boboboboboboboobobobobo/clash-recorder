"""play.py round 3: single-instance lock, standing-still tracking, drag confirmation (notes/play_analysis.md findings 1 and 6)."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
import play  # noqa: E402
from test_play import FakeBackend, KB, state  # noqa: E402

THREAT = [(415, 420, "Giant")]


def test_second_executor_cannot_start(tmp_path):
    lock = tmp_path / "play.lock"
    first = play.acquire_single_instance(lock)
    assert first is not None
    assert play.acquire_single_instance(lock) is None            # the 10:46 session had two of these: every play twice
    first.close()
    again = play.acquire_single_instance(lock)
    assert again is not None                                     # released with the first holder
    again.close()


def test_still_s_counts_how_long_a_unit_has_stood_on_one_spot():
    mt = play.MotionTracker()
    ghost = {"team": "enemy", "x": 154.0, "y": 159.0, "type": "Giant", "stale": False}
    out = []
    for i in range(30):
        out = mt.update([dict(ghost, x=154.0 + (i % 3) * 0.5)], 100.0 + i)       # jitter of a pixel, no motion
    assert out[0]["still_s"] == 29.0
    mover = {"team": "enemy", "x": 300.0, "y": 100.0, "type": "Knight", "stale": False}
    mt2 = play.MotionTracker()
    res = []
    for i in range(10):
        res = mt2.update([dict(mover, y=100.0 + 20 * i)], 100.0 + i)             # 20 px per second
    assert res[0]["still_s"] <= 1.0


def test_still_ghost_reaches_the_advisor_and_is_ignored():
    be = FakeBackend()
    log = []
    ex = play.Executor(KB, be, "training", False, log.append, lambda: 1)
    st = state(wall=100.0, elixir=7.0, hand=["Knight", "Archers", "Spear Goblins", "Arrows"], enemies=[(154, 159, "Giant")])
    st["t"] = 100.0
    for i in range(25):                                          # 25 s of the same unit on the same spot
        st = dict(st, wall=100.0 + i)
        ex.tick(st, now=10.0 + i, wall=100.0 + i + 0.1)
    assert ex.last_enemies[0]["still_s"] >= 20.0
    assert len(be.drags) <= 1                                    # the one pressure play before it was known to be a ghost; none after
    n = len(be.drags)
    ex.tick(dict(st, wall=130.0), now=40.0, wall=130.1)
    assert len(be.drags) == n


def run_one_play():
    be = FakeBackend()
    log = []
    ex = play.Executor(KB, be, "training", False, log.append, lambda: 1)
    out = ex.tick(state(wall=100.0, elixir=6.0, enemies=THREAT), now=10.0, wall=100.1)
    assert out["result"] == "played"
    return ex, be, log, out["plays"][0]["slot"]


def test_a_drag_that_empties_its_slot_is_confirmed():
    ex, be, log, slot = run_one_play()
    st = state(wall=100.8, elixir=3.0, enemies=THREAT)
    st["hand"][slot] = {"slot": slot, "state": "empty", "card": None}
    ex.tick(st, now=10.8, wall=100.9)
    assert ex.confirmed == 1 and ex.unconfirmed == 0
    assert any(e.get("event") == "confirmed" for e in log) and not ex.pending


def test_a_drag_that_changes_nothing_is_reported_and_its_slot_is_freed():
    ex, be, log, slot = run_one_play()
    st = state(wall=102.0, elixir=6.0, enemies=THREAT)          # same hand, same elixir
    ex.tick(st, now=11.0, wall=102.1)
    assert ex.unconfirmed == 0                                   # too early to say
    ex.tick(dict(st, wall=102.5), now=12.5, wall=102.6)
    assert ex.unconfirmed == 1 and ex.memory["play_failures"] == 1
    ev = [e for e in log if e.get("event") == "unconfirmed"]
    assert ev and ev[0]["slot"] == slot
    assert slot not in ex.slot_t or ex.retries == 1              # may be tried again at once (round 4: it is, in the same tick, as a retry)
    assert json.dumps(ev[0])                                     # loggable


def test_a_dropped_elixir_bar_also_confirms():
    ex, be, log, slot = run_one_play()
    ex.tick(state(wall=101.0, elixir=1.9, enemies=THREAT), now=11.0, wall=101.1)    # 6 - cost, hand still unread
    assert ex.confirmed == 1
