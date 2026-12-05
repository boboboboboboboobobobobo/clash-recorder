"""Round 9 (perception audit): tower HP must not be pinned by one bad read, and big hits are reported as rates.

Evidence (state/timeline.jsonl, 2026-11-26): a princess tower went 1890 -> 9 in one 0.3 s sample (210146 m2 at 32.0 s, 211008 m1 at 48.3 s, 211320 m1 at
12.6 s) and the king 3096 -> 687 (211320 m1 at 110 s) while the saved frame of 211320 m1 at 1:53 / 0:51 left showed 851 / 3054. The values 9, 15, 687 and
1071 recur in different matches. latest.json read 'digits+bar+held' with 9 while higher honest reads were thrown away."""
import pytest

from clash_recorder import towers as T


def R(frac, value, conf=0.9, present=True):
    return T.BarRead(present, frac, None if value is None else str(value), value, conf if value is not None else 0.0)


def feed(tk, steps, name="your_left"):
    for t, rd in steps:
        tk.update({n: (rd if n == name else T.BarRead(False)) for n in T.ALL}, t)
    return tk.publish()


def series(tk, t0, dt, n, rd, name="your_left"):
    for i in range(n):
        tk.update({k: (rd if k == name else T.BarRead(False)) for k in T.ALL}, t0 + i * dt)


def test_a_single_wrong_small_number_with_a_full_bar_is_ignored():
    tk = T.TowerTracker()
    series(tk, 0.0, 0.1, 10, R(1.0, 1890))
    pub = feed(tk, [(1.1, R(1.0, 9))])                       # the '9': digits say 9, the bar says full
    assert pub["towers_abs"]["your_left"] == 1890 and pub["towers"]["your_left"] == pytest.approx(1.0, abs=0.01)
    pub = feed(tk, [(1.2, R(1.0, 1890))])
    assert pub["towers_abs"]["your_left"] == 1890 and pub["hp_loss_rate"]["your_left"] == 0.0


def test_digits_and_bar_both_wrong_for_one_read_do_not_ratchet_the_tower():
    tk = T.TowerTracker()
    series(tk, 0.0, 0.1, 10, R(1.0, 3096), "your_king")
    pub = feed(tk, [(1.1, R(0.222, 687))], "your_king")      # a bar read of 0.22 and matching digits: 2409 HP in one look
    assert pub["towers_abs"]["your_king"] == 3096 and "your_king" in pub["towers_pending"]
    pub = feed(tk, [(1.2, R(1.0, 3096))], "your_king")
    assert pub["towers_abs"]["your_king"] == 3096 and "your_king" not in pub["towers_pending"]
    assert pub["towers_quality"]["your_king"]["rejected_drops"] == 0 or pub["towers_quality"]["your_king"]["rejected_drops"] == 1


def test_a_wrong_low_value_that_was_accepted_is_undone_by_repeated_honest_reads():
    tk = T.TowerTracker()
    series(tk, 0.0, 0.1, 10, R(1.0, 1890))
    series(tk, 1.0, 0.1, 4, R(0.005, 9))                     # persistent misread: believed after 3 reads (it did repeat)
    assert tk.publish()["towers_abs"]["your_left"] == 9
    assert tk.publish()["towers_quality"]["your_left"]["big_drops"] == 1
    series(tk, 1.5, 0.1, 2, R(0.45, 851))                    # honest reads, two so far: still held
    assert tk.publish()["towers_abs"]["your_left"] == 9 and tk.publish()["towers_src"]["your_left"].endswith("+held")
    series(tk, 1.7, 0.1, 2, R(0.45, 851))                    # the third consistent honest read overturns it
    pub = tk.publish()
    assert pub["towers_abs"]["your_left"] == 851 and pub["towers_quality"]["your_left"]["corrections"] == 1


def test_a_real_fast_fall_is_believed_after_three_reads_and_reports_a_loss_rate():
    tk = T.TowerTracker()
    series(tk, 0.0, 0.1, 10, R(1.0, 1890))
    feed(tk, [(1.0, R(0.55, 1040))])                         # 850 HP in 0.1 s: pending
    assert tk.publish()["towers_abs"]["your_left"] == 1890
    feed(tk, [(1.1, R(0.5, 945)), (1.25, R(0.45, 850))])
    pub = tk.publish()
    assert pub["towers_abs"]["your_left"] == 850
    assert pub["hp_loss_rate"]["your_left"] == pytest.approx(1040, abs=120)      # over the last second of believed values


def test_normal_chip_damage_is_not_delayed():
    tk = T.TowerTracker()
    series(tk, 0.0, 0.3, 4, R(1.0, 1890))
    pub = feed(tk, [(1.5, R(0.95, 1790))])                   # 100 HP: one Mini P.E.K.K.A hit
    assert pub["towers_abs"]["your_left"] == 1790 and "your_left" not in pub["towers_pending"]


def test_a_small_number_needs_a_near_empty_bar_to_count_as_nearly_dead():
    mx = 1890.0
    hp, frac, conf, src = T.TowerTracker._candidate(R(1.0, 9), mx)
    assert src == "bar" and hp == pytest.approx(mx)
    hp, frac, conf, src = T.TowerTracker._candidate(R(0.004, 9), mx)
    assert src == "digits+bar" and hp == 9.0


def test_one_wrong_full_bar_number_cannot_raise_the_maximum():
    tk = T.TowerTracker()
    series(tk, 0.0, 0.1, 6, R(1.0, 1890))
    series(tk, 0.6, 0.1, 1, R(1.0, 7890))
    assert tk.max_hp["your_princess"] == 1890.0


def test_destroyed_tower_has_no_loss_rate_and_publish_keys_exist():
    tk = T.TowerTracker(hold_s=1.0)
    series(tk, 0.0, 0.2, 5, R(1.0, 1750), "enemy_left")
    feed(tk, [(3.0, T.BarRead(False))], "enemy_left")
    pub = tk.publish()
    assert set(pub) >= {"towers", "towers_abs", "towers_conf", "towers_src", "hp_loss_rate", "towers_pending", "towers_quality"}
    assert pub["hp_loss_rate"]["enemy_left"] == 0.0


def test_the_nine_is_the_empty_bar_fallback_and_a_good_number_beats_it():
    """0.005 * 1890 = 9 and 0.005 * 3052 = 15: the recurring 'HP' values are the old fallback for a bar whose fill was not found (frac 0.0). A number that
    continues the believed value wins; an empty bar with no number on a healthy tower is unknown."""
    tk = T.TowerTracker()
    series(tk, 0.0, 0.1, 10, R(1.0, 1890))
    pub = feed(tk, [(1.1, R(0.0, 1890))])                    # bar fill not found, digits fine
    assert pub["towers_abs"]["your_left"] == 1890 and pub["towers_src"]["your_left"] == "digits_continuity"
    pub = feed(tk, [(1.2, R(0.0, None))])                    # bar empty, no number at all
    assert pub["towers_abs"]["your_left"] == 1890 and pub["towers_src"]["your_left"] == "bar_empty_ignored"


def test_a_low_fill_hidden_under_the_printed_number_is_read_from_the_number():
    """state/audit_snaps 20261126-211623: our right tower at 145 HP shows its number over the left end of the bar; fill read 0 of 71 px."""
    tk = T.TowerTracker()
    series(tk, 0.0, 0.1, 10, R(1.0, 1890), "your_right")
    series(tk, 1.0, 0.3, 8, R(0.5, 945), "your_right")
    series(tk, 3.4, 0.3, 6, R(0.30, 560), "your_right")
    series(tk, 5.2, 0.3, 6, R(0.14, 276), "your_right")
    pub = feed(tk, [(7.0, R(0.0, 145))], "your_right")
    assert pub["towers_abs"]["your_right"] == 145 and pub["towers_src"]["your_right"] == "digits+bar"
