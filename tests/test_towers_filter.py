"""Tower HP reading, 2026-12-08 pass: dim-frame plate recall, level tables, digit repair and the per-tower filter in TowerTracker.

Frame truth (read by eye from tests/fixtures/towers/*): 193422_m1 end frame (a dimmed frame; enemy right 868, our left 2352, our right 1501),
193422_m7 (enemy right 2352, enemy king 3768, our left 670, our right 2352), 193422_m12 (our right 2271, our king 3768).
Series come from the cases found in state/matches/*/timeline.jsonl (tools/tower_audit.py), named in each test.
"""
from pathlib import Path

import cv2
import pytest

from clash_recorder import towers as T
from clash_recorder.analyze import load_config

ROOT = Path(__file__).resolve().parent.parent
FIX = Path(__file__).resolve().parent / "fixtures" / "towers"
CFG = load_config(ROOT / "config.json")


def frame(m: str):
    im = cv2.imread(str(FIX / f"state__matches__win__20261206-193422_{m}__last_hud.jpg"))
    assert im is not None
    return im


def R(frac, value, conf=0.9, present=True):
    return T.BarRead(present, frac, None if value is None else str(value), value, conf if value is not None else 0.0)


def run(tk, steps):
    """steps: [(t, {tower: BarRead})] -> list of published towers_abs per step."""
    out = []
    for t, reads in steps:
        tk.update({n: reads.get(n, T.BarRead(False)) for n in T.ALL}, t)
        out.append(tk.publish()["towers_abs"])
    return out


# ------------------------------------------------------------------------------------------------------------- reader

def test_dimmed_frame_plates_are_found_and_read():
    """The crown is dimmer than the fixed threshold on this frame (spell preview): all three plates were missed."""
    r = T.read_all(frame("m1"), CFG)
    assert r["enemy_right"].digits == "868" and r["your_left"].digits == "2352" and r["your_right"].digits == "1501"
    assert r["enemy_right"].frac == pytest.approx(868 / 2352, abs=0.06)
    assert r["your_right"].frac == pytest.approx(1501 / 2352, abs=0.06)


def test_enemy_king_plate_with_digits_over_its_top_frame_is_found():
    r = T.read_all(frame("m7"), CFG)
    assert r["enemy_king"].present and r["enemy_king"].digits == "3768" and r["enemy_king"].frac > 0.95
    assert (r["your_left"].digits, r["your_right"].digits, r["enemy_right"].digits) == ("670", "2352", "2352")


def test_kings_and_princess_on_another_dim_frame():
    r = T.read_all(frame("m12"), CFG)
    assert r["your_right"].digits == "2271" and r["your_king"].digits == "3768"


def test_bright_frames_do_not_use_the_loose_crown_pass():
    """The shipped fixtures read the same as before: every labelled frame copy still reads (tests/test_towers_digits.py)."""
    im = cv2.imread(str(FIX / "state__ends__20261126-104637_m3_last_hud.jpg"))
    assert im is not None
    assert T._crowns(im, T._CROWN_BAND["enemy_left"], 730 / 524, 1200 / 868) == T._crowns(im, T._CROWN_BAND["enemy_left"], 730 / 524, 1200 / 868, False)


# ------------------------------------------------------------------------------------------------------------- tables

def test_level_tables_cover_the_maxima_seen_in_the_archives():
    for v in (1890, 2030, 2184, 2352, 2534, 3052):
        assert v in T.PRINCESS_HP
    for v in (3096, 3312, 3568, 3768, 4824):
        assert v in T.KING_HP
    assert len(T.PRINCESS_HP) == len(T.KING_HP)


def test_snap_max_fixes_confused_digits_but_leaves_unknown_levels():
    assert T.snap_max("enemy_king", 3528) == 3568 and T.snap_max("your_king", 3766) == 3768 and T.snap_max("your_king", 3056) == 3096
    assert T.snap_max("enemy_princess", 2431) == 2352 or T.snap_max("enemy_princess", 2431) == 2431     # 3.4 % from 2352: either is allowed
    assert T.snap_max("enemy_princess", 2660) == 2660                                                  # between levels: kept
    assert T.snap_max("enemy_princess", 2075, 0.93) == 2184 and T.snap_max("enemy_princess", 2075, 1.0) == 2030   # a short bar picks the level


def test_king_maximum_follows_the_princess_level_once_the_king_prints_a_number():
    tk = T.TowerTracker()
    run(tk, [(0.0, {"enemy_left": R(1.0, 2184), "enemy_right": R(1.0, 2184)}),
             (0.5, {"enemy_left": R(1.0, 2184), "enemy_king": R(0.81, 3098, 0.6)})])
    assert tk.max_hp["enemy_king"] == 3568.0                    # 3098 / 0.81 = 3825 would have been learned from the bar


def test_king_bar_alone_does_not_get_an_absolute_value_from_the_pairing():
    tk = T.TowerTracker()
    ab = run(tk, [(0.0, {"enemy_left": R(1.0, 2184)}), (1.0, {"enemy_left": R(1.0, 2184), "enemy_king": R(0.95, None)})])
    assert ab[-1]["enemy_king"] is None


# ------------------------------------------------------------------------------------------------------------- repair

def test_a_number_that_lost_its_last_digit_is_restored_from_the_bar():
    assert T.repair_digits(207, 0.931, "enemy_princess", None) == (2075, True)      # 20261127-112603 m1
    assert T.repair_digits(218, 0.99, "enemy_princess", 2184) == (2185, True)
    assert T.repair_digits(207, 0.931, "enemy_princess", 2184)[1] is True


def test_numbers_that_agree_or_cannot_be_repaired_are_left_alone():
    assert T.repair_digits(868, 0.37, "enemy_princess", 2352) == (868, False)       # agrees
    assert T.repair_digits(811, 1.0, "enemy_princess", 2184) == (811, False)        # a lost LEADING digit cannot be restored
    assert T.repair_digits(62, 0.0, "your_king", 3768) == (62, False)
    assert T.repair_digits(None, 0.5, "your_king", 3768) == (None, False)


def test_tracker_learns_the_maximum_from_the_repaired_number_not_207():
    tk = T.TowerTracker()
    ab = run(tk, [(t * 0.3, {"enemy_left": R(0.931, 207, 0.6)}) for t in range(8)])
    assert tk.max_hp["enemy_princess"] == 2184.0
    assert ab[-1]["enemy_left"] == pytest.approx(2075, abs=10)


def test_a_number_above_the_level_table_is_dropped_before_it_can_be_believed():
    """20261204-213230 m179: 8528 printed for the enemy king with no maximum known: published for 340 frames."""
    tk = T.TowerTracker()
    ab = run(tk, [(0.0, {"enemy_king": R(0.95, 8528, 0.6)}), (0.3, {"enemy_king": R(0.95, 8528, 0.6)})])
    assert ab[-1]["enemy_king"] is None
    assert tk.state["enemy_king"].rejected_over == 2


# ------------------------------------------------------------------------------------------------------------- the filter

def test_an_unreadable_number_keeps_the_last_number_while_the_bar_has_not_moved():
    """20261204-213230 m151 king: 3138 printed, bar 0.939; frames without a number used fraction x maximum = 2947 and the value jumped back."""
    tk = T.TowerTracker()
    steps = [(0.0, {"your_left": R(1.0, 2030), "your_king": R(0.95, 3138, 0.6)})]
    steps += [(0.3 * i, {"your_left": R(1.0, 2030), "your_king": R(0.939, 3138 if i % 2 else None, 0.6)}) for i in range(1, 12)]
    ab = run(tk, steps)
    assert {a["your_king"] for a in ab} == {3138}
    assert tk.publish()["towers_src"]["your_king"] in ("digits+bar", "digits_held")


def test_a_one_frame_dip_of_the_bar_is_not_damage():
    tk = T.TowerTracker()
    steps = [(0.3 * i, {"enemy_left": R(0.95, 2184, 0.7)}) for i in range(6)]
    steps += [(2.0, {"enemy_left": R(0.70, None)}), (2.3, {"enemy_left": R(0.95, None)})]
    ab = run(tk, steps)
    assert ab[-2]["enemy_left"] == 2184 and ab[-1]["enemy_left"] == 2184


def test_a_steady_bar_fall_without_numbers_is_followed_from_the_anchor():
    tk = T.TowerTracker()
    steps = [(0.3 * i, {"enemy_left": R(1.0, 2184, 0.7)}) for i in range(5)]
    steps += [(3.0 + 0.3 * i, {"enemy_left": R(0.60, None)}) for i in range(6)]
    ab = run(tk, steps)
    assert ab[-1]["enemy_left"] == pytest.approx(0.6 * 2184, abs=30)


def test_held_value_inside_the_noise_band_is_replaced_by_repeated_equal_numbers():
    """20261206-211427 m2 enemy left: 2047 held (a bar estimate) for 8 s while 2122 was printed on every frame."""
    tk = T.TowerTracker()
    steps = [(0.0, {"enemy_left": R(1.0, 2352)}), (1.0, {"enemy_left": R(0.87, None)})]       # held value comes from the bar: about 2047
    steps += [(2.0 + 0.3 * i, {"enemy_left": R(0.87, 2122, 0.7)}) for i in range(8)]
    ab = run(tk, steps)
    assert ab[-1]["enemy_left"] == 2122


def test_numbers_never_raise_the_value_on_a_single_read():
    tk = T.TowerTracker()
    ab = run(tk, [(0.0, {"enemy_left": R(1.0, 2184)}), (0.3, {"enemy_left": R(0.8, 1747)}), (0.6, {"enemy_left": R(0.8, 1748, 0.5)})])
    assert ab[-1]["enemy_left"] == 1747


def test_numbers_that_the_bar_confirmed_beat_the_bar_when_it_reads_off():
    """20261204-213230 m91 king: 3098 printed for 43 s (then 2947, 2796: -151 per hit) while the bar alternated 0.67 / 0.81."""
    tk = T.TowerTracker()
    steps = [(0.0, {"enemy_left": R(1.0, 2184), "enemy_king": R(0.82, 3098, 0.6)})]
    for i in range(1, 30):
        bar = 0.82 if i % 7 == 0 else 0.672
        steps.append((0.3 * i, {"enemy_left": R(1.0, 2184), "enemy_king": R(bar, 3098, 0.58)}))
    ab = run(tk, steps)
    assert [a["enemy_king"] for a in ab[-8:]] == [3098] * 8
    assert tk.publish()["towers_src"]["enemy_king"] in ("digits_stable", "digits+bar", "digits_continuity")


def test_destroyed_still_needs_the_bar_to_stay_gone():
    tk = T.TowerTracker()
    ab = run(tk, [(0.3 * i, {"enemy_left": R(0.5, 1092, 0.7)}) for i in range(5)] + [(2.0, {})])
    assert ab[-1]["enemy_left"] == 1092 and tk.hidden(2.0).get("enemy_left") is not None


def test_publish_keys_are_unchanged():
    tk = T.TowerTracker()
    run(tk, [(0.0, {"enemy_left": R(1.0, 2184)})])
    assert set(tk.publish()) >= {"towers", "towers_abs", "towers_conf", "towers_src", "hp_loss_rate", "towers_pending", "towers_quality",
                                 "towers_max", "towers_hidden"}


# ------------------------------------------------------------------------------------------------------------- the audit tool

def test_audit_counts_the_impossible_series():
    import sys
    sys.path.insert(0, str(ROOT / "tools"))
    import tower_audit as A
    s = [(0.0, 2184), (0.3, 2184), (0.6, 1500), (0.9, 2184), (1.2, 2184), (1.5, 218), (1.8, 2184), (2.0, 0), (2.3, 1900)]
    c = A.count_issues(s, 2184.0)
    assert c["rise"] >= 3 and c["bounce"] >= 1 and c["revive"] == 1 and c["digit_drop"] == 1
    assert A.count_issues([(0.0, 2184), (1.0, 2000), (2.0, 1800)], 2184.0) == dict.fromkeys(A.KINDS, 0)
    assert A.count_issues([(0.0, 2184), (1.0, 2400)], 2184.0)["over_max"] == 1
