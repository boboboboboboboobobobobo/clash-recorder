"""tools/blunder_check.judge (2026-12-09): the live-trial blunders are flagged, sensible plays are not."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tools")]
import blunder_check as bc  # noqa: E402

KB = json.loads((ROOT / "cards.json").read_text(encoding="utf-8"))


def _fr(units):
    return {"elixir": 7, "t": 60, "towers": {}, "loss": {}, "opp_spent": 0, "units": units}


def test_arrows_on_empty_tower_is_waste():
    assert "spell_waste" in bc.judge(_fr([]), {"card": "Arrows", "x": 169, "y": 214, "spot": "tower_left"}, KB)


def test_retreat_and_wrong_side_building():
    push = [{"team": "enemy", "x": 150, "y": 560, "hp": 1.0, "type": "Hog Rider"}]
    assert "retreat" in bc.judge(_fr(push), {"card": "Knight", "x": 420, "y": 700, "spot": "king_right"}, KB)
    assert "wrong_side" in bc.judge(_fr(push), {"card": "Cannon", "x": 400, "y": 600, "spot": "building_right"}, KB)
    assert not bc.judge(_fr(push), {"card": "Knight", "x": 160, "y": 580, "spot": "front_left"}, KB)
