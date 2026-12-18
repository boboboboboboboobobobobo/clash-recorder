"""BlueStacks: the game picture is a child window; window.py presents it as a frame shaped like the game's own window."""
import numpy as np

from clash_recorder import layout
from clash_recorder import window as win


def _picture(w=650, h=1157):
    rng = np.random.default_rng(0)
    return rng.integers(60, 255, (h, w, 3), dtype=np.uint8)


def test_padded_rect_and_frame_give_the_picture_as_viewport(monkeypatch):
    top, child = 101, 202
    monkeypatch.setitem(win._emulator, top, child)
    monkeypatch.setattr(win.user32, "IsWindowVisible", lambda h: 1, raising=False)
    monkeypatch.setattr(win, "_raw_rect", lambda h: win.Rect(614, 41, 1264, 1198) if h == child else win.Rect(0, 0, 1920, 1200))
    r = win.get_rect(top)
    assert (r.left, r.top, r.right, r.bottom) == (612, -5, 1269, 1203) and r.inner == (614, 41, 1264, 1198)
    frame = win._framed(_picture(), r)
    assert frame.shape == (r.height, r.width, 3) and layout.has_title_bar(frame)
    lay = layout.detect_viewport(frame)
    assert lay.confidence == 1.0 and lay.viewport == (2.0, 46.0, 652.0, 1203.0)
    fx, fy = lay.ref_to_frame(262, 434)                      # middle of the reference window -> inside the picture on screen
    assert 614 < r.left + fx < 1264 and 41 < r.top + fy < 1198


def test_screen_grab_reads_only_the_picture():
    class Sct:
        def grab(self, box):
            self.box = box
            return np.dstack([_picture(box["width"], box["height"]), np.full((box["height"], box["width"]), 255, np.uint8)])
    sct, r = Sct(), win.Rect(612, -5, 1269, 1203, (614, 41, 1264, 1198))
    img = win.grab(r, sct)
    assert sct.box == {"left": 614, "top": 41, "width": 650, "height": 1157} and img.shape == (1208, 657, 3)
    assert img[46:1203, 2:652].min() >= 60 and img[1:46].max() == 0 and img[1203:].max() == 0


def test_landscape_picture_is_no_game_window(monkeypatch):
    monkeypatch.setitem(win._emulator, 101, 202)
    monkeypatch.setattr(win.user32, "IsWindowVisible", lambda h: 1, raising=False)
    monkeypatch.setattr(win, "_raw_rect", lambda h: win.Rect(0, 40, 1600, 940))
    assert win.get_rect(101) is None


def test_emulator_window_is_never_resized(monkeypatch):
    monkeypatch.setitem(win._emulator, 101, 202)
    win._last_fix["t"] = 0.0
    assert win.ensure_aspect(101, win.Rect(0, 0, 1920, 1200)) is False


def test_game_window_mode_separates_the_two(monkeypatch):
    monkeypatch.setenv("CLASH_GAME_WINDOW", "gpg")
    assert win.game_window_mode() == "gpg"
    assert win._is_game_title("Clash Royale - me", "Clash Royale", []) and not win._is_game_title("BlueStacks App Player", "Clash Royale", [])
    monkeypatch.setenv("CLASH_GAME_WINDOW", "bluestacks")
    assert not win._is_game_title("Clash Royale - me", "Clash Royale", []) and win._is_game_title("BlueStacks App Player", "Clash Royale", [])
    monkeypatch.setenv("CLASH_GAME_WINDOW", "nonsense")
    assert win.game_window_mode() == "auto"
