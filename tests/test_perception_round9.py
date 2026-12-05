"""Round 9 perception audit: ghost detections on tower plates, the perception block of latest.json, the hp_loss_rate keys."""
import json
from pathlib import Path

import pytest

from clash_recorder.units import GhostFilter

FIX = Path(__file__).resolve().parent / "fixtures" / "ghost_rows_20261126.jsonl"


def rows(run, match):
    return [json.loads(x) for x in FIX.read_text(encoding="utf-8").splitlines() if x.strip()
            and json.loads(x)["run"] == run and json.loads(x)["match"] == match]


def replay(rs):
    g = GhostFilter()
    kept = dropped = 0
    last = []
    for r in rs:
        us = [dict(u) for u in r["units"]]
        out = g.update(r["t"], us)
        n_e = sum(1 for u in us if u["team"] == "enemy")
        n_o = sum(1 for u in out if u["team"] == "enemy")
        kept, dropped = kept + n_o, dropped + (n_e - n_o)
        last = out
    return kept, dropped, g, last


def test_a_static_untyped_detection_on_the_enemy_left_tower_is_dropped_after_three_seconds():
    rs = rows("20261126-210146", 2)                       # (168..172, 205..208) never moved for 35 s: the red tower decoration
    assert rs
    kept, dropped, g, last = replay(rs)
    assert dropped >= 20
    assert not any(abs(u["x"] - 170) < 6 and abs(u["y"] - 206) < 6 for u in last if u["team"] == "enemy")
    assert g.ghosts and abs(g.ghosts[0][0] - 170) <= 6


def test_a_typed_giant_that_sits_on_a_tower_plate_is_a_ghost_too():
    rs = rows("20261126-172930", 9)                       # 'Giant' at (160,160) for 11 s was charged as 4 deployments
    kept, dropped, g, last = replay(rs)
    assert dropped >= 30                                  # fixture covers 88-106 s of the 92-125 s ghost


def test_moving_units_and_the_first_seconds_are_never_dropped():
    rs = rows("20261126-172930", 7)
    first = [r for r in rs if r["t"] < 11.0]
    kept, dropped, g, last = replay(first)
    assert dropped == 0                                    # ghost first seen at 9.4 s: not yet 3 s old
    g = GhostFilter()
    walker = [{"team": "enemy", "x": 170.0, "y": 200.0 + 4 * i, "type": None, "hp": 1.0} for i in range(40)]
    out = [g.update(i * 0.25, [dict(walker[i])]) for i in range(40)]
    assert all(len(o) == 1 for o in out)


def test_a_building_next_to_the_tower_and_friendly_units_are_kept():
    g = GhostFilter()
    for i in range(40):
        out = g.update(i * 0.25, [{"team": "enemy", "x": 165.0, "y": 200.0, "type": "Tombstone", "hp": 1.0},
                                  {"team": "friendly", "x": 165.0, "y": 200.0, "type": None, "hp": 1.0}])
        assert len(out) == 2
    assert g.dropped == 0


def test_a_ghost_that_is_covered_for_less_than_a_second_keeps_its_clock():
    g = GhostFilter()
    u = {"team": "enemy", "x": 170.0, "y": 206.0, "type": None, "hp": 1.0}
    for i in range(10):                                    # seen 0 .. 2.25 s
        g.update(i * 0.25, [dict(u)])
    g.update(2.6, [])                                      # covered for 0.35 s
    out = g.update(3.1, [dict(u)])
    assert out == []


def test_perception_block_in_latest_json(monkeypatch, tmp_path):
    from test_recorder_loop import run_loop
    from test_towers_digits import end
    out = run_loop(monkeypatch, tmp_path, [end("m6")] * 12)
    latest = json.loads((out / "latest.json").read_text(encoding="utf-8"))
    p = latest["perception"]
    assert set(p) >= {"typing_rate", "mean_conf", "layout_conf", "stale_frames", "ghost_filter", "poor", "tower_pending", "enemy_fresh"}
    assert set(p["ghost_filter"]) == {"dropped", "ghosts"} and isinstance(p["poor"], list)
    assert set(latest["hp_loss_rate"]) == {"enemy_left", "enemy_right", "your_left", "your_right", "enemy_king", "your_king"}
    assert latest["hp_loss_rate"]["enemy_left"] == pytest.approx(0.0, abs=1.0)
    tl = [json.loads(x) for x in (out / "timeline.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()]
    assert "towers_raw" in tl[-1] and "hp_loss_rate" in tl[-1]
    fast = json.loads((out / "fast.json").read_text(encoding="utf-8")) if (out / "fast.json").exists() else {}
    if fast:
        assert "perception" in fast and "hp_loss_rate" in fast


def test_a_unit_hidden_for_six_seconds_keeps_its_track_when_it_comes_back_ahead_of_where_it_was():
    """211008 m1: the badge of an enemy unit (Musketeer typed at (404,325), last real detection 38.7 s) was hidden while our Giant fought next to it and
    came back at 44.8 s at (410,450) as 'Mini P.E.K.K.A' with age 0 and no deploy: a new track every time the gap exceeded 1.2 s."""
    from clash_recorder.unit_types import UnitTrackBuilder
    fx = Path(__file__).resolve().parent / "fixtures" / "occlusion_rows_211008_m1.jsonl"
    rs = [json.loads(x) for x in fx.read_text(encoding="utf-8").splitlines() if x.strip()]
    ids = {}
    for gap in (0.0, 7.0):
        tb = UnitTrackBuilder(occlusion_gap_s=gap)
        for r in rs:
            us = [dict(u) for u in r["units"]]
            tb.update(r["t"], us)
        ids[gap] = {round(tr["points"][0][0], 2) for tr in tb.tracks.values() if any(abs(p[1] - 410) < 8 and abs(p[2] - 450) < 8 for p in tr["points"])}
    assert ids[0.0] == {44.82}                      # before: the unit is born at 44.8 s
    assert ids[7.0] and min(ids[7.0]) < 40.0        # after: its track started when it was first seen at the deployment


def test_spend_detector_reports_elixir_drops_with_time_and_ignores_regeneration():
    from clash_recorder.recorder import SpendDetector
    sd = SpendDetector()
    evs = []
    e = 6.0
    for i in range(40):                                     # regeneration only: 0.36/s
        e += 0.36 * 0.1
        evs.append(sd.update(i * 0.1, e, 100.0 + i * 0.1))
    assert not any(evs) and sd.last is None
    ev = sd.update(4.2, e - 3.0, 104.2)                       # a 3-elixir card
    assert ev and ev["drop"] == pytest.approx(3.0, abs=0.01) and ev["t"] == 4.2 and sd.last == ev
    assert sd.update(4.3, e - 2.95, 104.3) is None            # no second event for the same fall
    for k in range(1, 17):
        sd.update(4.3 + 0.1 * k, e - 2.95 + 0.036 * k, 104.3 + 0.1 * k)
    ev2 = sd.update(6.0, e - 5.0, 106.0)
    assert ev2 and sd.recent == [ev, ev2]
