"""A window covering the game must not blind the recorder (2026-12-03): 198 'occluded' spells were logged, up to 36 s in a match."""
import numpy as np

from clash_recorder import window as w

RECT = w.Rect(0, 0, 100, 200)
GAME = np.full((200, 100, 3), 90, np.uint8)


def _pts(n):
    return [{"fx": 0.5, "fy": 0.5, "title": "Other app", "class": "X"}] * n


def test_own_render_is_used_whatever_covers_the_window(monkeypatch):
    monkeypatch.setattr(w, "cover_points", lambda h, r: _pts(9))
    monkeypatch.setattr(w, "grab_window", lambda h, r: GAME)
    img, info = w.grab_covered(1, RECT, None)
    assert img is GAME and info["src"] == "printwindow" and info["points"] == 9 and info["by"] == ["Other app"]


def test_small_cover_falls_back_to_the_screen_when_the_own_render_is_blank(monkeypatch):
    monkeypatch.setattr(w, "cover_points", lambda h, r: _pts(2))
    monkeypatch.setattr(w, "grab_window", lambda h, r: None)
    monkeypatch.setattr(w, "grab", lambda r, sct: GAME)
    img, info = w.grab_covered(1, RECT, None)
    assert img is GAME and info["src"] == "screen_partial"


def test_large_cover_without_an_own_render_stays_occluded(monkeypatch):
    monkeypatch.setattr(w, "cover_points", lambda h, r: _pts(3))
    monkeypatch.setattr(w, "grab_window", lambda h, r: None)
    monkeypatch.setattr(w, "grab", lambda r, sct: GAME)
    img, info = w.grab_covered(1, RECT, None)
    assert img is None and info["src"] is None and info["points"] == 3


def test_a_window_that_does_not_exist_gives_no_image():
    assert w.grab_window(0x7FFFFFF0, RECT) is None
