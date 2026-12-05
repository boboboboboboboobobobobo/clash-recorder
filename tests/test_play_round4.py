"""play.py round 4: retry once when a drag did not register (only while the card is still in its slot), then leave that slot alone."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
import play  # noqa: E402
from test_play import FakeBackend, KB, state  # noqa: E402

THREAT = [(415, 420, "Giant")]


def first_play():
    be = FakeBackend()
    log = []
    ex = play.Executor(KB, be, "training", False, log.append, lambda: 1)
    out = ex.tick(state(wall=100.0, elixir=6.0, enemies=THREAT), now=10.0, wall=100.1)
    assert out["result"] == "played"
    return ex, be, log, out["plays"][0]["slot"], out["plays"][0]["card"]


def fail_once(ex, now0=10.0):
    st = state(wall=102.0, elixir=6.0, enemies=THREAT)
    ex.tick(st, now=now0 + 1.0, wall=102.1)
    return ex.tick(dict(st, wall=102.5), now=now0 + 2.5, wall=102.6)        # the confirmation time-out passes inside this tick


def test_first_failure_with_the_card_still_there_marks_a_retry_and_the_advisor_decides_again():
    ex, be, log, slot, card = first_play()
    assert len(be.drags) == 1
    out = fail_once(ex)
    ev = [e for e in log if e.get("event") == "unconfirmed"]
    assert ev and ev[0]["still_in_slot"] is True and ev[0]["retry_next"] is True and ev[0]["streak"] == 1
    # the failed play is forgotten by the advisor's memory, so on the same state it answers again at once: the same slot, once more
    assert out["result"] == "played" and len(be.drags) == 2 and out["plays"][0]["slot"] == slot
    assert ex.retries == 1 and any(e.get("event") == "retry" for e in log) and ex.pending[-1]["retry"] is True


def test_a_failed_play_is_forgotten_by_the_advisor_memory():
    ex, be, log, slot, card = first_play()
    ex.memory["answers"] = [{"cards": ["Knight"], "t": 1.0}, {"cards": ["Giant"], "t": 2.0}]
    ex.memory["tank"] = {"t": 2.0, "lane": "left", "n": 0}
    ex.memory["last_arrows"] = (3.0, 100, 100)
    ex._forget_play("Giant")
    assert [a["cards"] for a in ex.memory["answers"]] == [["Knight"]] and "tank" not in ex.memory and "last_arrows" in ex.memory
    ex._forget_play("Arrows")
    assert "last_arrows" not in ex.memory


def test_a_card_that_left_its_slot_is_never_repeated():
    ex, be, log, slot, card = first_play()
    st = state(wall=102.0, elixir=6.0, enemies=THREAT)
    st["hand"][slot] = {"slot": slot, "state": "card", "card": "Giant"}      # the slot shows another card now (the play DID land)
    ex.tick(st, now=11.0, wall=102.1)
    ex.tick(dict(st, wall=102.5), now=12.5, wall=102.6)
    ev = [e for e in log if e.get("event") in ("unconfirmed", "confirmed")]
    assert ev and ev[0]["event"] == "confirmed"                              # a changed slot confirms, so nothing is retried
    assert slot not in ex.retry_slots


def test_two_failures_in_a_row_give_up_and_cool_the_slot_off():
    ex, be, log, slot, card = first_play()
    ex.fail_streak[(slot, card)] = 1                                         # as if the retry had already failed once
    fail_once(ex)
    assert ex.gave_up == 1 and slot in ex.cooloff and slot not in ex.retry_slots
    assert any(e.get("event") == "gave_up" for e in log)
    until = ex.cooloff[slot]
    out = ex.tick(state(wall=103.0, elixir=6.0, enemies=THREAT), now=until - 1.0, wall=103.1)
    assert all(p["slot"] != slot for p in out.get("plays", []))               # another card may answer, but never this slot while it cools off
    out = ex.tick(state(wall=104.0, elixir=6.0, enemies=THREAT), now=until + 0.5, wall=104.1)
    assert ex.cooloff[slot] <= until + 0.5                                   # and it is playable again afterwards


def test_a_confirmed_play_clears_its_failure_streak():
    ex, be, log, slot, card = first_play()
    ex.fail_streak[(slot, card)] = 1
    st = state(wall=100.8, elixir=3.0, enemies=THREAT)
    st["hand"][slot] = {"slot": slot, "state": "empty", "card": None}
    ex.tick(st, now=10.8, wall=100.9)
    assert (slot, card) not in ex.fail_streak and ex.confirmed == 1


def test_play_lockout_is_long_enough_for_the_elixir_bar_to_show_the_spend():
    assert play.PLAY_LOCKOUT_S >= play.SPEND_VISIBLE_S
