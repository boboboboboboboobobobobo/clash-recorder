"""Lag round: the hand stage's periodic re-identification is limited to one slot per frame (analyze.SlotCache.new_frame)."""
import numpy as np

from clash_recorder.analyze import SlotCache


def test_at_most_one_periodic_refresh_per_frame():
    cache = SlotCache(4, refresh_every=2)
    t = np.full((25, 20), 100, np.uint8)
    for i in range(4):
        cache.store(i, t, "Giant")
    for _ in range(2):                                  # two frames of reuse: every slot is now due for a refresh
        cache.new_frame()
        assert all(cache.lookup(i, t)[0] for i in range(4))
    cache.new_frame()
    assert [cache.lookup(i, t)[0] for i in range(4)] == [False, True, True, True]   # one refresh, the rest wait
    cache.store(0, t, "Giant")
    cache.new_frame()
    assert [cache.lookup(i, t)[0] for i in range(4)] == [True, False, True, True]


def test_a_changed_picture_is_identified_at_once_even_without_allowance():
    cache = SlotCache(2, refresh_every=1)
    t = np.full((25, 20), 100, np.uint8)
    cache.store(0, t, "Giant")
    cache.store(1, t, "Knight")
    cache.new_frame()
    cache.lookup(0, t)
    cache.lookup(0, t)                                  # uses the frame's refresh
    assert cache.lookup(1, t + 40) == (False, None)     # a different card is never answered from the cache
