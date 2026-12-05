"""Recorder cycle 2 (2026-11-26 ~23:30): hand settle rule, units before towers, one card per type per deployment, 4 Hz opponent feed."""
import numpy as np

from clash_recorder import recorder
from clash_recorder.analyze import SlotCache
from clash_recorder.opponent import group_cost


def test_settle_mode_waits_for_a_still_picture():
    cache = SlotCache(1, settle=True)
    t = np.full((25, 20), 100, np.uint8)
    cache.new_frame()
    assert cache.lookup(0, t) == (False, None) and cache.settling(0)        # first sight: wait one frame
    cache.new_frame()
    assert cache.lookup(0, t) == (False, None) and not cache.settling(0)    # held still: identify now
    cache.store(0, t, "Giant")
    cache.new_frame()
    assert cache.lookup(0, t) == (True, "Giant")
    for k in (40, 60, 80):                                                  # sliding in: a new picture every frame
        cache.new_frame()
        assert cache.lookup(0, t + k)[0] is False and cache.settling(0)
    cache.new_frame()
    assert cache.lookup(0, t + 80)[0] is False and not cache.settling(0)    # settled: identified once
    cache.store(0, None, None)                                              # empty slot: the next card starts as moving
    cache.new_frame()
    cache.lookup(0, t)
    assert cache.settling(0)


def test_settle_off_by_default_identifies_at_once():
    cache = SlotCache(1)
    t = np.full((25, 20), 100, np.uint8)
    assert cache.lookup(0, t) == (False, None) and not cache.settling(0)


def test_one_card_per_type_per_deployment():
    assert group_cost(["Mini P.E.K.K.A", "Mini P.E.K.K.A"]) == 4                  # was 8 (220241_m13 '4 x Mini P.E.K.K.A')
    assert group_cost(["Archers", "Archers", "Archers"]) == 3                     # was 6
    assert group_cost(["Giant", "Mini P.E.K.K.A"]) == 9                           # two different cards still add up
    assert group_cost(["Skeletons"] * 9) == 3                                     # a field of 8+ skeletons is a Skeleton Army
    assert group_cost(["Goblins", "Spear Goblins", "Goblins"]) == 2               # one sprite family = one card


def test_opponent_feed_rate_constant():
    assert 0.2 <= recorder.OPP_FEED_S <= 0.34                                     # the 3-4 Hz the model was tuned for


def test_single_missed_frame_is_not_stale_and_long_zero_hp_is_held():
    from clash_recorder.units import UnitSmoother
    sm = UnitSmoother()
    u = {"team": "enemy", "x": 100.0, "y": 300.0, "hp": 0.8}
    sm.update(0.0, [dict(u)])
    out = sm.update(0.05, [])
    assert out and out[0]["stale"] is False                              # one frame without the badge
    assert sm.update(0.4, [])[0]["stale"] is True or sm.update(0.4, []) == []
    sm = UnitSmoother()
    t = 0.0
    for _ in range(3):
        sm.update(t, [{**u, "hp": 0.8}])
        t += 0.05
    hps = []
    while t < 3.0:                                                       # a live unit whose bar reads empty for seconds
        hps.append((t, sm.update(t, [{**u, "hp": 0.0}])[0]))
        t += 0.05
    assert hps[5][1]["hp"] == 0.0                                        # a real drop shows at once (dying silhouette)
    assert hps[-1][1]["hp"] == 0.8 and hps[-1][1]["hp_src"] == "held"   # still detected after 1.5 s: alive, bar misread


def test_named_track_keeps_its_name():
    from clash_recorder.track_typing import _merge_guess
    old = {"type": "Giant", "type_p": 0.9, "candidates": [["Giant", 0.9]]}
    assert _merge_guess(old, {"type": None, "type_p": 0.3})["type"] == "Giant"
    assert _merge_guess(old, {"type": "Knight", "type_p": 0.55})["type"] == "Giant"
    assert _merge_guess(old, {"type": "Knight", "type_p": 0.8})["type"] == "Knight"
    assert _merge_guess(None, {"type": None, "type_p": 0.1})["type"] is None


def test_units_log_keeps_compact_typing_fields():
    u = {"team": "enemy", "x": 1, "y": 2, "type": "Giant", "candidates": [["Giant", 0.912], ["Golem", 0.05], ["Knight", 0.01], ["X", 0.0]],
         "coarse": {"hp_class": "heavy", "p": {"hp_class": 0.9}}, "group": "slow ground melee heavy", "p_not_unit": 0.1}
    out = recorder._log_unit(u)
    assert out["coarse"] == {"hp_class": "heavy"} and out["group"] and len(out["candidates"]) == 3 and "p_not_unit" not in out


def test_unreadable_drop_digit_is_read_once_per_picture(monkeypatch):
    from clash_recorder import analyze as A
    cache = SlotCache(1)
    t = np.full((25, 20), 100, np.uint8)
    cache.store(0, t, None, None)
    assert cache.cost_tried == [False]
    cache.cost_tried[0] = True
    cache.store(0, t, None, None)
    assert cache.cost_tried == [False]                 # a new picture is read again
    cache.store(0, t, "Giant", 5)
    assert cache.cost_tried == [True]
    assert hasattr(A, "read_drop_cost")


def test_king_first_value_needs_agreeing_reads_and_max_is_published():
    from clash_recorder.towers import BarRead, TowerTracker
    tt = TowerTracker()
    full = BarRead(True, 1.0, "3056", 3056, 0.9)
    for i in range(3):                                   # the king's maximum is learned from full reads first
        tt.update({"enemy_king": full}, 0.1 * i)
    tt.reset()
    seq = [BarRead(True, 1.0, "3056", 3056, 0.9), BarRead(True, 0.22, "678", 678, 0.9), BarRead(True, 0.82, "2500", 2500, 0.9),
           BarRead(True, 0.81, "2490", 2490, 0.9), BarRead(True, 0.81, "2480", 2480, 0.9)]
    pubs = []
    for i, r in enumerate(seq):
        tt.update({"enemy_king": r}, 10.0 + 0.1 * i)
        pubs.append(tt.publish()["towers_abs"]["enemy_king"])
    assert pubs[:3] == [3056, 3056, 3056]                # 678 is a fast drop (pending), 2500 is above: held
    assert 2400 <= pubs[-1] <= 2510                      # three agreeing reads re-seed the king within its first 1.5 s
    assert tt.hp_loss_rate("enemy_king") == 0.0          # the jump is not counted as damage
    assert tt.publish()["towers_max"].get("enemy_king")


def test_enemy_ghost_on_our_tower_plate():
    assert recorder.enemy_ghost_on_our_tower({"team": "enemy", "x": 382.5, "y": 539.0, "age_s": 0.1})
    assert not recorder.enemy_ghost_on_our_tower({"team": "enemy", "x": 382.5, "y": 539.0, "age_s": 3.0})   # walked there: real
    assert not recorder.enemy_ghost_on_our_tower({"team": "friendly", "x": 382.5, "y": 539.0, "age_s": 0.1})
    assert not recorder.enemy_ghost_on_our_tower({"team": "enemy", "x": 290.0, "y": 539.0, "age_s": 0.1})
