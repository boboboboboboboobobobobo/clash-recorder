import json
from pathlib import Path

import cv2
import numpy as np

import autopilot as ap
from clash_recorder.inputs import VK_F9

ROOT = Path(__file__).resolve().parents[1]
CFG = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
SCR = ROOT / "data" / "screens"
RECT = (100, 50, 100 + 524, 50 + 868)


class Backend:
    def __init__(self):
        self.fg, self.clicks, self.fronted, self.f9 = 7, [], 0, False

    def key_down(self, vk):
        return self.f9 and vk == VK_F9

    def foreground_root(self):
        return self.fg

    def bring_to_front(self, h):
        self.fronted += 1
        self.fg = h

    def click(self, p):
        self.clicks.append(p)


def make(frame, **kw):
    img = cv2.imread(str(SCR / frame))
    be = kw.pop("backend", None) or Backend()
    logs, saved = [], []
    pilot = ap.Autopilot(CFG, be, lambda: (img, RECT), lambda: 7, kw.pop("covered", lambda: False), logs.append,
                         save_unknown=lambda im, why: saved.append(why), **kw)
    return pilot, be, logs, saved


def run(pilot, n, t0=100.0, dt=0.6):
    return [pilot.tick(t0 + k * dt) for k in range(n)]


def test_home_is_tapped_once_in_the_button_after_confirmation():
    p, be, logs, _ = make("home_menu_full.png")
    out = run(p, 6)
    assert out[0]["result"] == "skip"                       # needs 2 consistent frames
    assert len(be.clicks) == 1                              # the 8 s cooldown holds the rest
    x, y = be.clicks[0]
    assert 100 + 216 <= x <= 100 + 371 and 50 + 644 <= y <= 50 + 726
    assert any(r.get("event") == "action" for r in logs)


def test_dry_run_never_clicks_but_logs():
    p, be, logs, _ = make("home_menu_full.png", dry_run=True)
    out = run(p, 4)
    assert be.clicks == [] and any(o["result"] == "would_tap" for o in out)


def test_battle_screens_are_only_waited_on():
    for f in ("battle_hud.png", "vs_page.png", "result_page.png", "transition_after_battle.png"):
        p, be, _, _ = make(f)
        run(p, 5)
        assert be.clicks == [], f


def test_reward_page_is_tapped_without_the_flag():
    # 2026-12-04: the purple reward page has a real frame (tests/fixtures/reward_card_fireball_20261204.png) and left autopilot.UNVERIFIED
    p, be, *_ = make("reward_gold.png")
    run(p, 4)
    assert len(be.clicks) == 1


def test_menu_other_taps_battle_tab():
    p, be, *_ = make("menu_collection.png")
    run(p, 4)
    assert len(be.clicks) == 1
    x, y = be.clicks[0]
    assert abs(x - (100 + 325)) <= 1 and abs(y - (50 + 825)) <= 1


def test_unknown_screen_stops_after_timeout_and_saves_frame():
    p, be, logs, saved = make("battle_hud.png", unknown_timeout_s=3.0)
    p.grab = lambda: (np.zeros((868, 524, 3), np.uint8), RECT)
    out = run(p, 8)
    assert p.stopped and "unrecognised" in p.stop_reason and saved and be.clicks == []
    assert out[-1]["result"] == "stopped"


def test_low_confidence_counts_as_unknown():
    p, be, *_ = make("home_menu_full.png", min_conf=1.01, unknown_timeout_s=2.0)
    run(p, 8)
    assert p.stopped and be.clicks == []


def test_kill_key_stops_before_anything():
    p, be, *_ = make("home_menu_full.png")
    be.f9 = True
    assert p.tick(1.0)["result"] == "stopped" and be.clicks == []


def test_covered_window_never_clicks():
    p, be, *_ = make("home_menu_full.png", covered=lambda: True, unknown_timeout_s=100)
    run(p, 5)
    assert be.clicks == []


def test_background_window_is_fronted_once_then_clicked():
    be = Backend()
    be.fg = 99                                              # another window is in front
    p, be, *_ = make("home_menu_full.png", backend=be)
    first = run(p, 2)
    assert be.clicks == [] and be.fronted == 1              # confirmation tick, then it asked for focus
    assert first[-1]["why"].startswith("bringing")
    run(p, 6, t0=110)
    assert len(be.clicks) == 1 and be.fronted == 1          # the click came only once the window was in front


def test_no_focus_flag_skips_instead_of_stealing_focus():
    be = Backend()
    be.fg = 99
    p, be, *_ = make("home_menu_full.png", backend=be, focus=False)
    run(p, 5)
    assert be.clicks == [] and be.fronted == 0


def test_stuck_on_same_screen_stops():
    p, be, *_ = make("home_menu_full.png", max_per_min=100)
    run(p, 60, dt=9.0)                                       # 540 s of an unchanging home screen
    assert p.stopped and "did not move on" in p.stop_reason
    assert len(be.clicks) == ap.MAX_SAME_TAPS


def test_per_minute_cap():
    p, be, *_ = make("menu_collection.png", max_per_min=2)
    run(p, 12, dt=4.5)                                       # cooldown 4 s would allow a tap per tick; cap allows 2 per minute
    assert len(be.clicks) == 2


def test_gem_icon_at_target_is_refused():
    img = cv2.imread(str(SCR / "home_menu_full.png"))
    cv2.circle(img, (293, 685), 10, (60, 200, 60), -1)       # a green gem drawn on the button
    p, be, logs, _ = make("home_menu_full.png")
    p.grab = lambda: (img, RECT)
    run(p, 5)
    assert be.clicks == [] and any(r.get("event") == "refused" for r in logs)


def test_window_moved_between_screenshot_and_click():
    img = cv2.imread(str(SCR / "home_menu_full.png"))
    p, be, *_ = make("home_menu_full.png")
    n = {"i": 0}

    def grab():
        n["i"] += 1
        return img, (RECT if n["i"] % 2 else (110, 50, 634, 918))   # the rectangle check grab sees a moved window
    p.grab = grab
    run(p, 4)
    assert be.clicks == []


# ---- result page: Play Again / OK, farm mode, fallback, window sizes -------------------------------
REAL = "result_play_again_real.png"


def make_sized(frame, size, **kw):
    """Autopilot looking at `frame` captured from a window of `size` (w, h) placed at (100, 50)."""
    img = cv2.resize(cv2.imread(str(SCR / frame)), size)
    rect = (100, 50, 100 + size[0], 50 + size[1])
    be = Backend()
    logs = []
    pilot = ap.Autopilot(CFG, be, lambda: (img, rect), lambda: 7, lambda: False, logs.append, **kw)
    return pilot, be, logs, rect


def ref_of(click, rect):
    return ((click[0] - rect[0]) * 524 / (rect[2] - rect[0]), (click[1] - rect[1]) * 868 / (rect[3] - rect[1]))


def test_result_page_is_verified_so_no_unverified_flag_needed():
    assert "result_play_again" not in ap.UNVERIFIED and "result_ok" not in ap.UNVERIFIED
    p, be, *_ = make(REAL, farm=True)
    run(p, 4)
    assert len(be.clicks) == 1


def test_farm_taps_play_again_centre():
    p, be, logs, _ = make(REAL, farm=True)
    run(p, 3)
    x, y = be.clicks[0]
    assert abs((x - 100) - 219) <= 6 and abs((y - 50) - 790) <= 6
    assert [r for r in logs if r.get("event") == "action"][0]["target"] == "result_play_again"


def test_without_farm_taps_ok_not_play_again():
    p, be, *_ = make(REAL)
    run(p, 3)
    x, y = be.clicks[0]
    assert abs((x - 100) - 364) <= 8 and abs((y - 50) - 790) <= 6


def test_play_again_falls_back_to_ok_after_three_taps_and_20_seconds():
    p, be, logs, _ = make(REAL, farm=True, max_per_min=100)
    run(p, 40, dt=1.0)                                     # the screen never changes: Play Again does nothing
    xs = [c[0] - 100 for c in be.clicks]
    stuck = [r for r in logs if r.get("event") == "stuck"]
    assert not p.stopped and len(stuck) == 1 and "result_ok" in stuck[0]["why"]      # farm mode: a stuck screen never ends the run
    assert [r.get("target") for r in logs if r.get("event") == "action"][:3 + ap.MAX_SAME_TAPS] == ["result_play_again"] * 3 + ["result_ok"] * ap.MAX_SAME_TAPS
    assert all(abs(x - 219) <= 6 for x in xs[:3])          # exactly three Play Again taps first
    assert abs(xs[3] - 364) <= 8                           # then OK
    first_ok_t = [r for r in logs if r.get("event") == "play_again_failed"]
    assert len(first_ok_t) == 1 and first_ok_t[0]["taps"] == 3 and first_ok_t[0]["after_s"] >= 20


def test_no_fallback_before_twenty_seconds():
    p, be, *_ = make(REAL, farm=True, max_per_min=100)
    run(p, 15, dt=1.0)                                     # 15 s: at most 3-4 cooldown-limited Play Again taps
    assert be.clicks and all(abs(c[0] - 100 - 219) <= 6 for c in be.clicks)


def test_play_again_state_resets_when_a_new_battle_starts():
    p, be, *_ = make(REAL, farm=True, max_per_min=100)
    run(p, 25, dt=1.0)
    assert p.pa_failed
    hud = cv2.imread(str(SCR / "battle_hud.png"))
    p.grab = lambda: (hud, RECT)
    run(p, 2, t0=200)
    assert not p.pa_failed and p.pa_taps == 0


def test_ok_alone_is_tapped_without_the_flag():
    import tests.test_screens as ts
    img = ts.ok_alone()
    p, be, *_ = make(REAL)
    p.grab = lambda: (img, RECT)
    run(p, 4)
    assert len(be.clicks) == 1 and abs((be.clicks[0][0] - 100) - 364) <= 8


def test_window_584x960_maps_taps_correctly():
    for farm, want_x in ((True, 219), (False, 364)):
        p, be, _, rect = make_sized(REAL, (584, 960), farm=farm)
        run(p, 4)
        assert len(be.clicks) == 1
        rx, ry = ref_of(be.clicks[0], rect)
        assert abs(rx - want_x) <= 8 and abs(ry - 790) <= 8, (farm, rx, ry)
        assert rect[0] < be.clicks[0][0] < rect[2] and rect[1] < be.clicks[0][1] < rect[3]


def test_window_584x960_home_and_battle_screens_still_work():
    p, be, _, rect = make_sized("home_menu_full.png", (584, 960))
    run(p, 4)
    rx, ry = ref_of(be.clicks[0], rect)
    assert len(be.clicks) == 1 and 216 <= rx <= 371 and 644 <= ry <= 726
    for f in ("battle_hud.png", "vs_page.png", "result_page.png", "transition_after_battle.png"):
        p, be, _, _ = make_sized(f, (584, 960), farm=True)
        run(p, 5)
        assert be.clicks == [], f


def test_result_page_taps_never_happen_on_other_screens_in_farm_mode():
    for f in ("battle_hud.png", "vs_page.png", "result_page.png", "transition_after_battle.png"):
        p, be, *_ = make(f, farm=True)
        run(p, 5)
        assert be.clicks == [], f


def test_connection_lost_dialog_over_home_taps_retry_login_with_growing_gaps():
    """2026-12-16: the dialog over the home page was read as home, and Battle was tapped behind it for 4.5 hours."""
    p, be, _, _ = make("home_menu_full.png")
    img = cv2.imread(str(SCR / "home_menu_full.png"))
    img = cv2.resize(img, (524, 868), interpolation=cv2.INTER_AREA)
    dialog = cv2.imread(str(SCR / "connection_lost_dialog.png"))
    img[355:355 + dialog.shape[0], 82:82 + dialog.shape[1]] = dialog
    p.grab = lambda: (img, RECT)
    t, taps = 100.0, []
    while t < 100 + 1500:
        n = len(be.clicks)
        p.tick(t)
        if len(be.clicks) > n:
            taps.append(t - 100)
        t += 1.0
    assert not p.stopped and [round(b - a) for a, b in zip(taps, taps[1:])] == [60, 180, 600, 600][:len(taps) - 1] and 30 <= taps[0] <= 33
    x, y = be.clicks[0]
    assert 100 + 105 <= x <= 100 + 185 and 50 + 485 <= y <= 50 + 505         # the RETRY LOGIN text, not Battle (y 687)


def test_farm_mode_never_stops_on_a_stuck_screen_and_tries_fallback_taps():
    p, be, logs, saved = make("home_menu_full.png", farm=True, max_per_min=100)
    run(p, 120, dt=9.0)                                      # 18 minutes of a home screen that ignores every tap
    acts = [r["target"] for r in logs if r.get("event") == "action"]
    assert not p.stopped and acts.count("stuck_fallback") >= 3 and acts.count("home") > ap.MAX_SAME_TAPS
    assert len([r for r in logs if r.get("event") == "stuck"]) == 1 and any(w.startswith("stuck: ") for w in saved)


def test_fallback_taps_avoid_buttons_and_gems():
    img = cv2.imread(str(SCR / REAL))                        # result page: orange Play Again and blue OK at the bottom
    ref = ap.screens._ref(img)
    for x, y in ap.screens.fallback_taps(img):
        assert not ap.screens.has_gem(ref, (x - 45, y - 30, x + 45, y + 30))
    assert ap.screens.fallback_taps(None) == []
