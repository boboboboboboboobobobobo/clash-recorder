import json
from pathlib import Path

import cv2
import pytest

import autopilot as ap
from clash_recorder import modes

ROOT = Path(__file__).resolve().parents[1]
CFG = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
DRAFT_FRAME = ROOT / "data" / "screens_draft" / "frames" / "20261126-190101_003_unknown.png"
HOME_FRAME = ROOT / "data" / "screens" / "home_menu_full.png"


def bar(sec_per, t_end=100.0, dt=0.25, start_g=0.0, plays=()):
    """Synthetic timeline: our bar rising one whole step every `sec_per` s from 0, with drops of 3 at `plays` times."""
    rows, e, t, nxt = [], 0.0, 0.0, sec_per
    while t <= t_end:
        if t >= nxt:
            e, nxt = min(10.0, e + 1), nxt + sec_per
        if plays and t >= plays[0]:
            e, plays = max(0.0, e - 3), plays[1:]
        rows.append({"t": round(t, 2), "game_t": round(t + start_g, 2), "elixir": e + 0.02})
        t += dt
    return rows


FRESH = {"towers_abs": {"your_left": 2352, "your_right": 2352, "enemy_left": 2184, "enemy_right": 2184}}


@pytest.mark.parametrize("sec,mult", [(2.8, 1), (1.4, 2), (0.93, 3)])
def test_elixir_multiplier_from_our_bar(sec, mult):
    tl = bar(sec, t_end=60, plays=[20.0, 40.0])     # cap would stop the rises: plays keep it below 10
    assert modes.elixir_multiplier(tl)["mult"] == mult


def test_double_elixir_phase_is_not_a_double_mode():
    tl = bar(1.4, t_end=60, start_g=125.0, plays=[20.0, 40.0])
    out = modes.elixir_multiplier(tl)
    assert out["phase"] == 1 and out["mult"] == 1


def test_event_rate_needs_a_fresh_start():
    tl = bar(1.4, t_end=60, plays=[20.0, 40.0])
    damaged = {"towers_abs": {"your_left": 2352, "your_right": 900, "enemy_left": 2184, "enemy_right": 2184}}
    none = modes.teammate_evidence([], [])
    assert modes.combine(modes.elixir_multiplier(tl), modes.tower_layout(FRESH), none).mode == "double_elixir"
    late = modes.combine(modes.elixir_multiplier(tl), modes.tower_layout(damaged), none)
    assert late.elixir_mult is None and "late_start" in late.tags and late.mode != "double_elixir"


def test_level_capped_towers():
    capped = {"towers_abs": {"your_left": 3052, "your_right": 3052, "enemy_left": 3052, "enemy_right": 3052}}
    assert modes.tower_layout(capped)["level_capped"]
    assert not modes.tower_layout(FRESH)["level_capped"]


def _unit_rows(spawns, t_end=120.0):
    """units.jsonl-like rows: each spawn (t, x, y, id) lives 4 s."""
    rows, t = [], 0.0
    while t <= t_end:
        us = [{"team": "friendly", "track_id": k, "x": x, "y": y, "age_s": 0.0} for (t0, x, y, k) in spawns if t0 <= t < t0 + 4]
        rows.append({"t": round(t, 2), "units": us})
        t += 0.25
    return rows


def test_teammate_units_without_our_plays_flag_2v2():
    ours = [(10.0 * i, 150, 600, i) for i in range(1, 10)]
    mate = [(10.0 * i + 5, 380, 560, 100 + i) for i in range(1, 10)]
    plays = [10.0 * i for i in range(1, 10)]
    ev = modes.teammate_evidence(_unit_rows(ours + mate), plays)
    assert ev["teammate"] and ev["orphans"] >= 6
    solo = modes.teammate_evidence(_unit_rows(ours), plays)
    assert not solo["teammate"] and solo["orphans"] == 0


def test_enemy_half_and_short_lived_units_are_not_teammates():
    far = [(10.0 * i + 5, 380, 300, 100 + i) for i in range(1, 10)]       # above the river
    assert modes.teammate_evidence(_unit_rows(far), [])["orphans"] == 0


def test_mode_tracker_live_states():
    tr = modes.ModeTracker()
    for r in bar(0.93, t_end=40, plays=[15.0, 30.0]):
        tr.feed({"in_match": True, "match": 3, **r, **FRESH, "hand": []})
    assert tr.info().mode == "triple_elixir"
    assert abs(tr.info().sec_per_elixir(10.0) - 2.8 / 3) < 1e-6
    tr.feed({"in_match": True, "match": 4, "t": 0.0, "elixir": 5.0})
    assert tr.match == 4 and len(tr.samples) == 1


def test_sec_per_elixir_normal_table():
    info = modes.ModeInfo(elixir_mult=1)
    assert info.sec_per_elixir(30) == 2.8 and info.sec_per_elixir(130) == 1.4 and info.sec_per_elixir(250) == 0.93


def test_sudden_death_is_only_a_hint():
    s = {"duration_s": 70.0, "crowns": {"you_banner": 1, "opponent_banner": 0}}
    info = modes.combine({"mult": 1}, modes.tower_layout(FRESH), modes.teammate_evidence([], []), summary=s)
    assert "sudden_death?" in info.tags and info.mode == "ladder_1v1"


def test_archived_match_is_ladder_if_present():
    d = ROOT / "state" / "matches" / "win" / "20261206-211427_m5"
    if not d.exists():
        pytest.skip("archive not present")
    info = modes.detect_match(d)
    assert info.mode == "ladder_1v1" and info.elixir_mult == 1 and not info.team


@pytest.mark.skipif(not DRAFT_FRAME.exists(), reason="draft frame not present")
def test_screen_mode_draft_pick():
    assert modes.screen_mode(cv2.imread(str(DRAFT_FRAME))) == "draft_pick"
    assert modes.screen_mode(cv2.imread(str(HOME_FRAME))) is None
    assert modes.screen_mode(None) is None


class _Backend:
    def __init__(self):
        self.fg, self.clicks = 7, []

    def key_down(self, vk):
        return False

    def foreground_root(self):
        return self.fg

    def bring_to_front(self, h):
        self.fg = h

    def click(self, p):
        self.clicks.append(p)


@pytest.mark.skipif(not DRAFT_FRAME.exists(), reason="draft frame not present")
def test_autopilot_waits_on_draft_pick_and_never_taps():
    img = cv2.imread(str(DRAFT_FRAME))
    be, logs, saved = _Backend(), [], []
    p = ap.Autopilot(CFG, be, lambda: (img, (0, 0, img.shape[1], img.shape[0])), lambda: 7, lambda: False, logs.append,
                     save_unknown=lambda im, why: saved.append(why))
    out = [p.tick(100.0 + k) for k in range(40)]                 # 40 s: past the 20 s unknown timeout and the recovery taps
    assert be.clicks == [] and not p.stopped
    assert all(o["result"] == "wait" and o["screen"] == "draft_pick" for o in out)
    assert saved == []
