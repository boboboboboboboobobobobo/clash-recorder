from clash_recorder.tracker import HandTracker, SlotObs, median

A = SlotObs(False, 0x00FF00FF00FF00FF)
B = SlotObs(False, 0xF0F0F0F0F0F0F0F0)
E = SlotObs(True, None)


def feed(tr: HandTracker, frames, start=0.0, dt=0.1, elixir=5.0):
    events = []
    for k, f in enumerate(frames):
        events += tr.update(start + k * dt, f, elixir)
    return events


def test_card_played_then_drawn():
    tr = HandTracker(n_slots=2, stable_frames=2)
    ev = feed(tr, [[A, B]] * 3 + [[E, B]] * 3 + [[A, B]] * 3)
    kinds = [(e["type"], e["slot"]) for e in ev]
    assert ("card_played", 0) in kinds
    assert ("card_drawn", 0) in kinds
    assert all(e["slot"] == 0 for e in ev)
    played = next(e for e in ev if e["type"] == "card_played")
    assert played["elixir_before"] == 5.0


def test_single_noisy_frame_is_ignored():
    tr = HandTracker(n_slots=1, stable_frames=2)
    ev = feed(tr, [[A], [A], [E], [A], [A]])
    assert ev == []


def test_card_replaced_without_empty_frame():
    tr = HandTracker(n_slots=1, stable_frames=2)
    ev = feed(tr, [[A]] * 3 + [[B]] * 3)
    assert [e["type"] for e in ev] == ["card_replaced"]


def test_reset_clears_state():
    tr = HandTracker(n_slots=1)
    feed(tr, [[A]] * 3)
    tr.reset()
    assert tr.hand() == [None]


def test_median():
    assert median([]) is None
    assert median([3.0, 1.0, 2.0]) == 2.0


def test_a_name_that_settles_after_the_slot_stabilised_is_adopted():
    tr = HandTracker(n_slots=1, stable_frames=2)
    unnamed = SlotObs(False, 0x1111111111111111, None)
    named = SlotObs(False, 0x1111111111111111, "Knight")
    ev = []
    for k, o in enumerate([unnamed] * 3 + [named] * 3 + [E] * 3):
        ev += tr.update(k * 0.1, [o], 5.0)
    played = [e for e in ev if e["type"] == "card_played"]
    assert len(played) == 1 and played[0]["card"] == "Knight"   # used to stay None for the whole stay


def test_hand_reports_the_name_once_known():
    tr = HandTracker(n_slots=1, stable_frames=2)
    for k, o in enumerate([SlotObs(False, 0x2222222222222222, None)] * 3 + [SlotObs(False, 0x2222222222222222, "Giant")] * 2):
        tr.update(k * 0.1, [o], 5.0)
    assert tr.hand()[0].name == "Giant"
