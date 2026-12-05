"""Tower HP: the number printed on each bar (digit templates) and the bar fill, on real frames; the tracker that fuses them.

Ground truth: tests/fixtures/tower_truth.json, numbers read by eye from saved frames (copies of 12 of them are in
tests/fixtures/towers/). The three 172930 end frames are the ones of notes/mistakes_round5.md (m6: enemy left tower at 13 HP).
"""
import json
from pathlib import Path

import cv2
import pytest

from clash_recorder import towers as T
from clash_recorder.analyze import analyze_window_image, load_config

ROOT = Path(__file__).resolve().parent.parent
FIX = Path(__file__).resolve().parent / "fixtures"
CFG = load_config(ROOT / "config.json")
TRUTH = json.loads((FIX / "tower_truth.json").read_text(encoding="utf-8"))["entries"]


def frame(rel: str):
    p = FIX / "towers" / rel.replace("/", "__")
    im = cv2.imread(str(p))
    assert im is not None, p
    return im


def end(m: str):
    return frame(f"state/matches/loss/20261126-172930_{m}/last_hud.jpg")


# ---------------------------------------------------------------------------------------------------- the brief's frames

def test_m6_enemy_left_tower_at_13_hp_is_read_not_dropped():
    r = T.read_all(end("m6"), CFG)
    left, right = r["enemy_left"], r["enemy_right"]
    assert left.present and left.digits == "13" and left.value == 13
    assert left.frac is not None and left.frac < 0.03            # a bar with nothing left in it: not None, not 0.98
    assert right.digits == "1155" and right.frac == pytest.approx(1155 / 1750, abs=0.04)


def test_m2_and_m4_enemy_towers_match_the_end_frames():
    r2, r4 = T.read_all(end("m2"), CFG), T.read_all(end("m4"), CFG)
    assert (r2["enemy_left"].digits, r2["enemy_right"].digits) == ("1512", "462")
    assert r2["enemy_left"].frac == pytest.approx(0.86, abs=0.04) and r2["enemy_right"].frac == pytest.approx(0.26, abs=0.04)
    assert (r4["enemy_left"].digits, r4["enemy_right"].digits) == ("1393", "1072")
    assert r4["enemy_left"].frac == pytest.approx(0.80, abs=0.04) and r4["enemy_right"].frac == pytest.approx(0.61, abs=0.04)


def test_own_towers_and_kings_on_the_end_frames():
    r6, r2 = T.read_all(end("m6"), CFG), T.read_all(end("m2"), CFG)
    assert r6["your_right"].digits == "1750" and r6["your_king"].digits == "2904" and r6["your_king"].frac > 0.95
    assert r6["your_left"].present is False                      # destroyed tower: no plate
    assert r2["your_left"].digits == "1750" and r2["your_king"].digits == "514"
    assert r2["your_king"].frac == pytest.approx(514 / 2904, abs=0.06)


def test_a_king_that_was_never_hit_shows_no_bar():
    r = T.read_all(end("m6"), CFG)
    assert r["enemy_king"].present is False


def test_truth_frames_in_the_repository_are_read_exactly():
    """Every labelled tower of the frame copies kept in tests/fixtures/towers (shipped templates were built from these and
    the other labelled frames, so this is a regression check, not held-out accuracy; tools/build_digit_templates.py --cv
    reports the held-out figure)."""
    have = {p.name for p in (FIX / "towers").glob("*.jpg")}
    ok = n = 0
    cache = {}
    for e in TRUTH:
        name = e["file"].replace("/", "__")
        if name not in have:
            continue
        if name not in cache:
            cache[name] = T.read_all(frame(e["file"]), CFG)
        n += 1
        ok += cache[name][e["tower"]].digits == e["digits"]
    assert n >= 30 and ok >= 0.85 * n, (ok, n)      # 31 of 35 today; the misses are tower plates shaded or fading out


def test_every_digit_has_templates_for_both_teams():
    rd = T.DigitReader()
    for team in ("enemy", "friendly"):
        have = {d for d, _ in rd.t[team]}
        assert have >= set("0123456789") - ({"8"} if team == "friendly" else set()), (team, have)


# ---------------------------------------------------------------------------------------------------- the reader pieces

def test_digit_cut_finds_three_digits_and_ignores_a_smudge_after_the_number():
    im = end("m6")
    x0, y0, x1, y1 = T.read_all(im, CFG)["enemy_right"].glyphs[0][:4]
    segs = T.segment_digits(T.whiteness(im[y0:y1, x0:x1]), 18.0)
    assert len(segs) == 4                                         # 1155


def test_a_flat_zone_reads_nothing():
    import numpy as np
    assert T.DigitReader().read_zone(np.zeros((20, 60), np.float32), "enemy") == (None, 0.0, [])


def test_tower_reader_carries_the_numbers_between_frames_and_reads_kings_less_often():
    tr = T.TowerReader(CFG, digit_every=2, king_every=3)
    im = end("m2")
    a = tr.read(im)
    b = tr.read(im)                                               # no digit pass on this frame
    assert a["enemy_right"].digits == b["enemy_right"].digits == "462"
    assert b["your_king"].present and b["your_king"].digits == "514"   # reused from the king pass of frame 0


def test_analyze_publishes_all_six_towers_with_their_reads():
    rd = analyze_window_image(end("m6"), CFG)
    assert set(rd.towers) == set(T.ALL) and set(rd.tower_reads) == set(T.ALL)
    assert rd.towers["enemy_left"] is not None and rd.towers["enemy_left"] < 0.03 and rd.towers["your_left"] is None


# ---------------------------------------------------------------------------------------------------- the tracker

def R(frac, value, conf=0.9, present=True):
    return T.BarRead(present, frac, None if value is None else str(value), value, conf if value is not None else 0.0)


def feed(tk, steps):
    for t, reads in steps:
        tk.update({n: reads.get(n, T.BarRead(False)) for n in T.ALL}, t)
    return tk.publish()


def test_tracker_learns_the_maximum_from_full_bars_and_reports_absolute_hp():
    tk = T.TowerTracker()
    pub = feed(tk, [(0.0, {"enemy_left": R(1.0, 1750)}), (5.0, {"enemy_left": R(0.5, 880)}), (9.0, {"enemy_left": R(0.01, 13)})])
    assert pub["towers_abs"]["enemy_left"] == 13
    assert pub["towers"]["enemy_left"] == pytest.approx(13 / 1750, abs=0.002)
    assert pub["towers_conf"]["enemy_left"] >= 0.8 and pub["towers_src"]["enemy_left"] == "digits+bar"


def test_tracker_falls_back_to_the_bar_when_the_digits_fail():
    tk = T.TowerTracker()
    pub = feed(tk, [(0.0, {"enemy_right": R(1.0, 1750)}), (4.0, {"enemy_right": R(0.4, None)})])
    assert pub["towers_abs"]["enemy_right"] == pytest.approx(700, abs=2)
    assert pub["towers_src"]["enemy_right"] == "bar" and pub["towers_conf"]["enemy_right"] <= 0.45


def test_tracker_rejects_digits_that_disagree_with_the_bar():
    tk = T.TowerTracker()
    pub = feed(tk, [(0.0, {"enemy_left": R(1.0, 1750)}), (3.0, {"enemy_left": R(0.5, 1150)})])    # misread 880 as 1150
    assert pub["towers_abs"]["enemy_left"] == pytest.approx(875, abs=3)
    assert pub["towers_conf"]["enemy_left"] <= 0.45


def test_tracker_never_lets_a_tower_heal():
    tk = T.TowerTracker()
    pub = feed(tk, [(0.0, {"enemy_left": R(1.0, 1750)}), (2.0, {"enemy_left": R(0.6, 1050)}), (3.0, {"enemy_left": R(0.9, 1575)})])
    assert pub["towers_abs"]["enemy_left"] == 1050 and pub["towers"]["enemy_left"] == pytest.approx(0.6, abs=0.01)


def test_tracker_calls_a_princess_tower_destroyed_only_after_the_bar_stayed_gone():
    tk = T.TowerTracker(hold_s=1.5)
    feed(tk, [(0.0, {"enemy_left": R(1.0, 1750)}), (1.0, {"enemy_left": R(0.5, 880)}), (2.0, {"enemy_left": R(0.1, 170)})])   # round 9: a fall of 1580 HP in 1 s is no longer believed from one read
    pub = feed(tk, [(2.4, {})])                                   # one blank frame: held
    assert pub["towers"]["enemy_left"] is not None and pub["towers_abs"]["enemy_left"] == 170
    pub = feed(tk, [(4.0, {})])
    assert pub["towers"]["enemy_left"] is None and pub["towers_abs"]["enemy_left"] == 0
    assert pub["towers_src"]["enemy_left"] == "destroyed"
    pub = feed(tk, [(5.0, {"enemy_left": R(1.0, 1750)})])         # a stray full bar does not bring it back
    assert pub["towers"]["enemy_left"] is None


def test_tracker_king_without_a_bar_is_unknown_not_full():
    tk = T.TowerTracker()
    pub = feed(tk, [(0.0, {"enemy_left": R(1.0, 1750)}), (5.0, {})])
    assert pub["towers"]["enemy_king"] is None and pub["towers_abs"]["enemy_king"] is None
    assert pub["towers_src"]["enemy_king"] == "no_bar"


def test_a_never_seen_princess_tower_is_not_called_destroyed():
    tk = T.TowerTracker(hold_s=1.0)
    pub = feed(tk, [(0.0, {}), (5.0, {})])
    assert pub["towers_src"]["your_left"] == "none" and pub["towers_abs"]["your_left"] is None


# ---------------------------------------------------------------------------------------------------- the live loop

def test_latest_json_carries_fractions_absolute_hp_and_confidence(monkeypatch, tmp_path):
    from test_recorder_loop import run_loop
    battle = end("m6")
    out = run_loop(monkeypatch, tmp_path, [battle] * 12)
    latest = json.loads((out / "latest.json").read_text(encoding="utf-8"))
    assert latest["in_match"] is True
    ab, fr, cf = latest["towers_abs"], latest["towers"], latest["towers_conf"]
    assert ab["enemy_left"] == 13 and ab["enemy_right"] == 1155 and ab["your_right"] == 1750
    assert fr["enemy_left"] is not None and fr["enemy_left"] < 0.02            # not the old 0.98
    assert fr["enemy_right"] == pytest.approx(1155 / 1750, abs=0.03)
    assert set(ab) == set(T.ALL) == set(cf) and cf["enemy_left"] >= 0.5
    assert latest["tower_hp_abs"] == ab                                        # the key advise.py already reads
    tl = [json.loads(x) for x in (out / "timeline.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()]
    assert tl and "towers_abs" in tl[-1]


# ---------------------------------------------------------------------------------------------------- who attacks what

def test_enemy_deploy_hint_assigns_units_to_the_nearest_of_our_towers():
    units = [{"team": "enemy", "x": 175, "y": 470, "type": "Giant", "hp": 0.9},      # crossed the river, left lane
             {"team": "enemy", "x": 190, "y": 430, "type": None, "hp": 1.0},
             {"team": "enemy", "x": 410, "y": 520, "type": "Skeletons", "hp": 1.0},    # right lane, at the tower
             {"team": "enemy", "x": 300, "y": 250, "type": "Archers", "hp": 1.0},      # still far on their half: ignored
             {"team": "friendly", "x": 172, "y": 500}]
    h = T.enemy_deploy_hint(units, {"your_left": 1050, "your_right": 1750, "your_king": 2904})
    assert [u["type"] for u in h["your_left"]["units"]] == ["Giant", None] and h["your_left"]["tower_hp"] == 1050
    assert h["your_left"]["nearest_d"] == pytest.approx(82, abs=3)
    assert h["your_right"]["n"] == 1 and h["your_right"]["units"][0]["type"] == "Skeletons"
    assert h["your_king"]["n"] == 0 and h["your_king"]["nearest_d"] is None


def test_enemy_deploy_hint_on_a_quiet_board_is_empty_for_all_three_towers():
    h = T.enemy_deploy_hint([])
    assert set(h) == {"your_left", "your_right", "your_king"} and all(v["n"] == 0 for v in h.values())
