from pathlib import Path

from clash_recorder.summary import read_jsonl, smooth_tower_series, tower_events

FIX = Path(__file__).resolve().parent / "fixtures"


def events_by_tower(rows):
    out = {}
    for e in tower_events(rows):
        out.setdefault(e["tower"], []).append(e)
    return out


def test_one_blank_sample_is_not_a_destroyed_tower():
    # real recording: your_right read None for a single sample (the crown animation covered it)
    rows = read_jsonl(FIX / "match2_timeline_flicker.jsonl")
    blank = [r["t"] for r in rows if r["towers"]["your_right"] is None]
    assert blank and len(blank) <= 2  # the flicker really is in the data
    ev = events_by_tower(rows)
    assert "your_right" not in ev or all(e["event"] != "destroyed" for e in ev["your_right"])


def test_enemy_tower_destroyed_when_the_bar_stays_gone():
    rows = read_jsonl(FIX / "match2_timeline_flicker.jsonl")
    ev = events_by_tower(rows)
    destroyed = [e for e in ev["enemy_right"] if e["event"] == "destroyed"]
    assert len(destroyed) == 1
    assert 19.0 <= destroyed[0]["t"] <= 20.5  # first blank run that never ends; earlier blanks were flicker


def test_health_cannot_rise_after_smoothing():
    s = smooth_tower_series([1.0, 0.9, 0.95, 0.5, 0.6, 0.55, 0.3])
    vals = [v for v in s if v is not None]
    assert all(b <= a for a, b in zip(vals, vals[1:]))


def test_damaged_tower_reports_first_hit():
    rows = [{"t": i * 0.25, "towers": {"x": 0.98 if i < 8 else 0.7}} for i in range(20)]
    ev = tower_events(rows)
    assert ev and ev[0]["event"] == "first_hit" and ev[0]["t"] >= 2.0
