import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import replay  # noqa: E402


def test_hand_is_rebuilt_from_draw_and_play_events():
    ev = [{"t": 0.5, "type": "card_drawn", "slot": 0, "card": "Knight"},
          {"t": 0.6, "type": "card_drawn", "slot": 1, "card": "Giant"},
          {"t": 5.0, "type": "card_played", "slot": 1, "card": "Giant"},
          {"t": 7.0, "type": "card_drawn", "slot": 1, "card": "Arrows"}]
    h = replay.hand_at(ev, 6.0)
    assert [x["card"] for x in h[:2]] == ["Knight", None] and h[1]["state"] == "empty" and h[2]["state"] == "empty"
    assert replay.hand_at(ev, 8.0)[1]["card"] == "Arrows"
