"""tools/replay_view.py on one real recorded match (skipped when the state folder is absent)."""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import replay_view as rv  # noqa: E402

NAME = "20261126-172930_m3"
pytestmark = pytest.mark.skipif(not list((ROOT / "state" / "matches").glob("*/" + NAME)), reason="no recorded match")


def test_rows_are_sorted_and_cover_kinds():
    m = rv.load_match(rv.find_match(NAME))
    rows = rv.build_rows(m)
    times = [r[0] for r in rows]
    assert times == sorted(times)
    kinds = {r[2] for r in rows}
    assert {"PLAY", "ENEMY", "TOWER", "ELX"} <= kinds


def test_attempts_have_confirmation_and_lane():
    m = rv.load_match(rv.find_match(NAME))
    att = rv.attempts(m)
    assert len(att) >= 15 and sum(a["landed"] for a in att) >= 15
    assert rv.lane_of(100) == "L" and rv.lane_of(400) == "R"


def test_main_prints_and_makes_sheet(tmp_path, capsys):
    out = tmp_path / "s.jpg"
    assert rv.main([NAME, "--from", "0", "--to", "20", "--sheet", str(out)]) == 0
    assert out.exists() and out.stat().st_size > 1000
    assert "PLAY" in capsys.readouterr().out
