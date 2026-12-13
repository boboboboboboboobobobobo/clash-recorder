"""2026-12-04 farm work: chest reveal page, matchmaking wait, unknown-screen recovery, --upgrade-every.

Real frames: tests/fixtures/chest_reveal_20261204.png (the user's snip, game area only),
chest_reveal_glow_20261126.png / chest_reveal_card_20261126.png (whole-window captures with title bar and sidebar,
from state/autopilot_unknown), matchmaking_20261126.png, matchmaking_fading_home_20261127.png.
Everything else here is synthetic and says so.
"""
import json
from pathlib import Path

import cv2
import numpy as np
import pytest

import autopilot as ap
from clash_recorder import deckops, screens
from clash_recorder.inputs import VK_F9

ROOT = Path(__file__).resolve().parents[1]
CFG = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
SCR = ROOT / "data" / "screens"
FIX = ROOT / "tests" / "fixtures"
RECT = (100, 50, 100 + 524, 50 + 868)
CHESTS = ("chest_reveal_20261204.png", "chest_reveal_glow_20261126.png", "chest_reveal_card_20261126.png")


def load(p):
    img = cv2.imread(str(p))
    assert img is not None, p
    return img


def cls(p):
    return screens.classify(load(p), CFG)


# ------------------------------------------------------------------------------------------- screens: chest reveal

def test_real_chest_frames_are_chest_reveal_with_a_floor_tap():
    for fn in CHESTS:
        r = cls(FIX / fn)
        assert r.name == "chest_reveal" and r.verified and r.confidence >= 0.85, (fn, r)
        assert r.tap is not None, fn
        tx, ty = r.tap
        assert 600 <= ty <= 730 and 100 <= tx <= 440, (fn, r.tap)             # the floor band, above the coin row
        for x, y, w, h in r.details["coins"]:
            assert not (x - 5 <= tx <= x + w + 5 and y - 5 <= ty <= y + h + 5), (fn, "tap on a coin")
        assert not screens.has_gem(screens._ref(load(FIX / fn)), (tx - 45, ty - 30, tx + 45, ty + 30))


def test_coin_row_is_counted_but_not_required():
    assert len(cls(FIX / "chest_reveal_20261204.png").details["coins"]) == 4
    assert len(cls(FIX / "chest_reveal_glow_20261126.png").details["coins"]) == 3      # the first coin is already spent
    assert cls(FIX / "chest_reveal_card_20261126.png").details["coins"] == []          # reward card shown: no coin row


def test_chest_fixture_is_the_user_snip_without_title_bar_and_neighbour_window():
    raw = SCR / "chest_reveal_user_20261204_raw.png"
    if not raw.exists():
        pytest.skip("raw snip not present")
    crop = load(raw)[45:1196, 15:659]
    assert np.array_equal(crop, load(FIX / "chest_reveal_20261204.png"))


def test_chest_reveal_scaled_windows():
    img = load(FIX / "chest_reveal_20261204.png")
    for size in ((524, 868), (584, 960), (730, 1200), (400, 663)):
        r = screens.classify(cv2.resize(img, size), CFG)
        assert r.name == "chest_reveal" and r.tap is not None, (size, r.name)


def test_chest_art_may_change_synthetic():
    # synthetic: another chest drawn over the real one, and the coin row painted out; the background decides
    img = screens._ref(load(FIX / "chest_reveal_20261204.png")).copy()
    cv2.rectangle(img, (140, 360), (400, 590), (200, 60, 30), -1)                 # a blue box instead of the purple chest
    assert screens.classify(img, CFG).name == "chest_reveal"
    img[760:835, 100:420] = img[700:775, 100:420]                                 # floor copied over the coins
    r = screens.classify(img, CFG)
    assert r.name == "chest_reveal" and r.details["coins"] == [] and r.tap is not None


def test_sand_arena_home_and_flat_sand_are_not_chest_reveal():
    for p in [FIX / "sand_arena_battle.png", *sorted(FIX.glob("sand_swarm_*.png")), SCR / "home_menu_full.png",
              SCR / "home_pass_royale.png", SCR / "result_play_again_real.png", SCR / "reward_gold.png"]:
        assert cls(p).name != "chest_reveal", p.name
    sand = cv2.cvtColor(np.full((868, 524, 3), (17, 120, 200), np.uint8), cv2.COLOR_HSV2BGR)      # synthetic sand colour
    assert screens.classify(sand, CFG).name != "chest_reveal"
    half = screens._ref(load(FIX / "chest_reveal_20261204.png")).copy()
    half[:434] = (60, 40, 30)                                                     # synthetic: only the lower half is orange
    assert screens.classify(half, CFG).name != "chest_reveal"


def test_battle_hud_wins_over_an_orange_screen():
    # synthetic: the chest page with the battle HUD strip of a real battle frame pasted in is still a battle
    img = screens._ref(load(FIX / "chest_reveal_20261204.png")).copy()
    hud = load(SCR / "battle_hud.png")
    img[780:868] = hud[780:868]
    assert screens.classify(img, CFG).name == "in_battle"


OK_CHEST = {"chest_reveal.png", "chest_reveal_user_20261204_raw.png", *CHESTS, "20261126-161421.png", "20261126-161424.png",
            # 2026-12-10: the pink / teal chest reveal (fixture + its state/autopilot_unknown captures, 13:32-15:21, checked by eye)
            "chest_reveal_pink_20261210.png", "chest_card_upgrade_bar_20261211.jpg",
            *("%s_after_%s.jpg" % (m, k) for m in ("20261207-202022_m16", "20261210-074042_m18", "20261211-193927_m17") for k in ("2s", "first", "grace")), *("20261210-%s.png" % t for t in ('133222', '133528', '133833', '134138', '134443', '134749', '135054', '135359', '135704', '140010', '140315', '140620', '140925', '141231', '141536', '141841', '142147', '142452', '142757', '143102', '143408', '143713', '144018', '144323', '144629', '144934', '145239', '145544', '145850', '150155', '150500', '150806', '151111', '151416', '151721', '152027', '152125', '152133', '152138', '152142'))}
OK_MATCHMAKING = {"matchmaking.png", "matchmaking_20261126.png", "matchmaking_fading_home_20261127.png",
                  "20261127-163128_m6_after_grace.jpg",
                  # state/autopilot_unknown: the eight "Searching for opponent" captures, checked by eye
                  "20261126-103256.png", "20261126-155142.png", "20261126-161427.png", "20261126-161903.png",
                  "20261126-164822.png", "20261126-170457.png", "20261126-172359.png", "20261126-173037.png"}


def test_no_other_saved_frame_is_a_chest_or_matchmaking_or_has_a_close_x():
    chest, mm, n = set(), set(), 0
    for pat in ("state/ends/*.jpg", "state/autopilot_unknown/*.png", "tests/fixtures/*.png", "tests/fixtures/*.jpg",
                "data/screens/*.png", "data/screens_deck/*.png", "state/deck_flow/**/*.png"):
        for p in sorted(ROOT.glob(pat)):
            img = cv2.imread(str(p))
            if img is None or img.shape[0] < 600:
                continue
            n += 1
            r = screens.classify(img, CFG)
            if r.name == "chest_reveal":
                chest.add(p.name)
            if r.name == "matchmaking":
                mm.add(p.name)
            assert screens.find_close_x(img) is None, p.name
    assert n >= 60
    assert chest <= OK_CHEST and set(CHESTS) <= chest, chest
    assert mm <= OK_MATCHMAKING and "matchmaking_20261126.png" in mm, mm


# ------------------------------------------------------------------------- screens: matchmaking, tab bar, recovery

def test_matchmaking_is_waited_on_never_tapped():
    for fn in ("matchmaking_20261126.png", "matchmaking_fading_home_20261127.png"):
        r = cls(FIX / fn)
        assert r.name == "matchmaking" and r.tap is None and r.confidence >= 0.8, (fn, r)


def test_tab_bar_measure():
    for fn in ("home_pass_royale.png", "home_menu_full.png", "menu_collection.png", "menu_decks.png"):
        assert screens.nav_bar(load(SCR / fn)) >= screens.NAV_MIN, fn
    for p in (SCR / "battle_hud.png", SCR / "result_play_again_real.png", SCR / "vs_page.png", SCR / "reward_gold.png",
              FIX / "chest_reveal_20261204.png", FIX / "matchmaking_20261126.png", FIX / "sand_arena_battle.png"):
        assert screens.nav_bar(load(p)) < 0.3, p.name


def unknown_menu():
    """Synthetic: the real Collection frame with everything above the tab bar greyed out (a menu page classify does not know)."""
    img = load(SCR / "menu_collection.png").copy()
    img[60:785] = (40, 40, 40)
    return img


def close_x_frame(n=1, size=40):
    """Synthetic dialog: dark screen with `n` red square(s) carrying a white X. No real frame of a close button is saved."""
    img = np.full((868, 524, 3), (50, 40, 30), np.uint8)
    for k in range(n):
        x, y = 430 - 120 * k, 150
        cv2.rectangle(img, (x, y), (x + size, y + size), (40, 40, 230), -1)
        cv2.line(img, (x + 9, y + 9), (x + size - 9, y + size - 9), (255, 255, 255), 5)
        cv2.line(img, (x + size - 9, y + 9), (x + 9, y + size - 9), (255, 255, 255), 5)
    return img


def test_recovery_target_battle_tab_when_the_tab_bar_shows():
    img = unknown_menu()
    t = screens.recovery_target(img)
    assert t["kind"] == "battle_tab" and t["verified"] and t["tap"] == (325, 825)
    assert [screens.recovery_target(img, k)["tap"][0] for k in range(4)] == [325, 295, 262, 262]
    assert screens.recovery_target(np.zeros((868, 524, 3), np.uint8)) is None
    assert screens.recovery_target(None) is None


def test_close_x_synthetic_is_found_but_unverified():
    img = close_x_frame()
    t = screens.recovery_target(img)
    assert t["kind"] == "close_x" and t["verified"] is False
    assert abs(t["tap"][0] - 450) <= 3 and abs(t["tap"][1] - 170) <= 3
    assert screens.recovery_target(img, unverified=False) is None
    assert screens.find_close_x(close_x_frame(n=2)) is None                       # two candidates: not "clearly detected"
    assert screens.find_close_x(close_x_frame(size=18)) is None                   # a red notification badge is too small
    wide = np.full((868, 524, 3), (50, 40, 30), np.uint8)
    cv2.rectangle(wide, (200, 300), (350, 380), (40, 40, 230), -1)                # a wide red button (Cancel) is not an X
    cv2.putText(wide, "Cancel", (215, 350), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (255, 255, 255), 3)
    assert screens.find_close_x(wide) is None


def test_deckops_treats_the_new_screens_as_busy():
    assert deckops.classify_page(load(FIX / "chest_reveal_20261204.png"), CFG).name == "busy"
    assert deckops.classify_page(load(FIX / "matchmaking_20261126.png"), CFG).name == "busy"


# ------------------------------------------------------------------------------------------------- autopilot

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


class Screen:
    """What the fake window shows; tests swap `.img` between ticks."""

    def __init__(self, img):
        self.img = img

    def grab(self):
        return self.img, RECT


def make(img, **kw):
    be, logs, saved = Backend(), [], []
    scr = Screen(img)
    pilot = ap.Autopilot(CFG, be, scr.grab, lambda: 7, lambda: False, logs.append,
                         save_unknown=lambda im, why: saved.append(why), **kw)
    return pilot, be, logs, scr


def run(pilot, n, t0=100.0, dt=0.6):
    return [pilot.tick(t0 + k * dt) for k in range(n)]


def ref_of(click):
    return click[0] - RECT[0], click[1] - RECT[1]


def test_chest_is_tapped_repeatedly_on_the_floor():
    p, be, logs, _ = make(load(FIX / "chest_reveal_20261204.png"))
    out = run(p, 21)                                                   # 12 s
    assert out[0]["result"] == "skip" and not p.stopped
    assert 6 <= len(be.clicks) <= 8                                    # one tap per 1.5 s cooldown (0.6 s ticks: every 1.8 s)
    assert all(ref_of(c) == (283, 655) for c in be.clicks)
    acts = [r for r in logs if r.get("event") == "action"]
    assert all(a["target"] == "chest_reveal" for a in acts)
    assert "chest_reveal" not in ap.UNVERIFIED


def test_chest_frames_with_window_chrome_are_tapped_too():
    for fn, want in (("chest_reveal_glow_20261126.png", (410, 690)), ("chest_reveal_card_20261126.png", (283, 655))):
        p, be, *_ = make(load(FIX / fn))
        run(p, 4)
        assert len(be.clicks) >= 1 and ref_of(be.clicks[0]) == want, fn


def test_chest_dry_run_never_clicks():
    p, be, *_ = make(load(FIX / "chest_reveal_20261204.png"), dry_run=True)
    out = run(p, 10)
    assert be.clicks == [] and any(o["result"] == "would_tap" for o in out)


def test_chest_has_a_generous_stuck_limit_then_stops():
    p, be, *_ = make(load(FIX / "chest_reveal_20261204.png"))
    run(p, 200, dt=2.1)
    assert ap.MAX_SAME["chest_reveal"] >= 40 > ap.MAX_SAME_TAPS
    assert len(be.clicks) == ap.MAX_SAME["chest_reveal"]
    assert p.stopped and "chest_reveal" in p.stop_reason and "did not move on" in p.stop_reason


def test_chest_taps_have_their_own_per_minute_budget():
    p, be, *_ = make(load(FIX / "chest_reveal_20261204.png"), max_per_min=2)
    run(p, 37, dt=1.6)                                                 # 57.6 s: 36 tap chances
    assert len(be.clicks) == ap.OWN_RATE["chest_reveal"] == 30         # not held to --max-per-min 2, but capped at 30/min


def test_chest_taps_do_not_use_up_the_menu_budget():
    p, be, _, scr = make(load(FIX / "chest_reveal_20261204.png"), max_per_min=2)
    run(p, 20)
    n = len(be.clicks)
    assert n >= 5 and p.tap_times == []
    scr.img = load(SCR / "home_menu_full.png")
    run(p, 4, t0=120.0)
    assert len(be.clicks) == n + 1                                     # Battle is tapped straight away
    x, y = ref_of(be.clicks[-1])
    assert 216 <= x <= 371 and 644 <= y <= 726


def test_gem_icon_near_the_chest_tap_is_refused():
    img = screens._ref(load(FIX / "chest_reveal_20261204.png")).copy()
    cv2.circle(img, (300, 660), 7, (60, 200, 60), -1)                  # synthetic green gem beside the tap point
    r = screens.classify(img, CFG)
    assert r.name == "chest_reveal" and r.tap != (283, 655)            # 2026-12-11: a candidate with a gem in its box is skipped
    assert not screens.has_gem(img, (r.tap[0] - 45, r.tap[1] - 30, r.tap[0] + 45, r.tap[1] + 30))
    p, be, logs, _ = make(img)
    run(p, 8)
    assert be.clicks
    assert not any(r.get("event") == "refused" for r in logs)


def test_f9_stops_during_a_chest():
    p, be, *_ = make(load(FIX / "chest_reveal_20261204.png"))
    run(p, 5)
    n = len(be.clicks)
    be.f9 = True
    assert p.tick(200.0)["result"] == "stopped" and len(be.clicks) == n


def test_chest_needs_the_game_window_in_front():
    p, be, *_ = make(load(FIX / "chest_reveal_20261204.png"), focus=False)
    be.fg = 99
    run(p, 8)
    assert be.clicks == []


def test_matchmaking_waits_without_clicks_and_has_a_long_limit():
    p, be, *_ = make(load(FIX / "matchmaking_20261126.png"))
    out = run(p, 60, dt=1.0)                                           # a minute of searching: the old code stopped at 20 s
    assert be.clicks == [] and not p.stopped and out[-1] == {"result": "wait", "screen": "matchmaking"}
    run(p, 300, t0=160.0, dt=1.0)
    assert p.stopped and "matchmaking" in p.stop_reason and be.clicks == []


# ---- recovery on unknown screens

def test_unknown_menu_gets_the_battle_tab_after_5s_three_times_then_stops():
    p, be, logs, _ = make(unknown_menu(), unknown_timeout_s=30.0)
    run(p, 8)                                                          # 4.2 s
    assert be.clicks == []
    run(p, 60, t0=104.8)
    assert [ref_of(c) for c in be.clicks] == [(325, 825), (295, 825), (262, 825)]
    assert len(be.clicks) == ap.RECOVER_MAX
    assert p.stopped and "unrecognised" in p.stop_reason
    acts = [r for r in logs if r.get("event") == "action"]
    assert [a["target"] for a in acts] == ["recover_battle_tab"] * 3


def test_recovery_keeps_the_default_timeout_and_the_rate_limit():
    p, be, *_ = make(unknown_menu())                                   # default 20 s timeout
    run(p, 50)
    assert p.stopped and 1 <= len(be.clicks) <= ap.RECOVER_MAX
    p, be, *_ = make(unknown_menu(), unknown_timeout_s=60.0, max_per_min=1)
    run(p, 50)
    assert len(be.clicks) == 1


def test_recovery_counter_resets_on_home_only():
    p, be, _, scr = make(unknown_menu(), unknown_timeout_s=1000.0, max_per_min=100)
    run(p, 40)
    assert len(be.clicks) == 3
    scr.img = load(SCR / "menu_collection.png")                        # a known menu page in between does not reset it
    run(p, 3, t0=130.0)
    n = len(be.clicks)
    scr.img = unknown_menu()
    run(p, 40, t0=140.0)
    assert len(be.clicks) == n
    scr.img = load(SCR / "home_menu_full.png")
    run(p, 3, t0=200.0)
    n = len(be.clicks)
    scr.img = unknown_menu()
    run(p, 40, t0=220.0)
    assert len(be.clicks) == n + 3


def test_blank_unknown_screen_is_never_tapped():
    p, be, *_ = make(np.zeros((868, 524, 3), np.uint8), unknown_timeout_s=15.0)
    run(p, 40)
    assert p.stopped and be.clicks == []


def test_close_x_needs_allow_unverified():
    p, be, *_ = make(close_x_frame(), unknown_timeout_s=15.0)
    run(p, 40)
    assert p.stopped and be.clicks == []
    p, be, logs, _ = make(close_x_frame(), unknown_timeout_s=15.0, allow_unverified=True)
    run(p, 12)
    assert len(be.clicks) == 1
    x, y = ref_of(be.clicks[0])
    assert abs(x - 450) <= 3 and abs(y - 170) <= 3


def test_close_x_with_a_gem_in_the_box_is_refused():
    img = close_x_frame()
    cv2.circle(img, (470, 185), 7, (60, 200, 60), -1)                  # synthetic gem right beside the X
    p, be, logs, _ = make(img, unknown_timeout_s=15.0, allow_unverified=True)
    run(p, 20)
    assert be.clicks == [] and any(r.get("event") == "refused" for r in logs)


def test_recovery_dry_run_and_f9():
    p, be, *_ = make(unknown_menu(), dry_run=True)
    out = run(p, 20)
    assert be.clicks == [] and any(o["result"] == "would_tap" for o in out)
    p, be, *_ = make(unknown_menu())
    be.f9 = True
    run(p, 20)
    assert p.stopped and be.clicks == []


# ---- farm routine: --upgrade-every

class Upgrader:
    def __init__(self, rc=0, tail="done: 0 upgrade(s), 0 gold"):
        self.calls, self.rc, self.tail = [], rc, tail

    def __call__(self, dry):
        self.calls.append(dry)
        return {"rc": self.rc, "tail": self.tail}


def play_match(p, scr, t0):
    scr.img = load(SCR / "battle_hud.png")
    run(p, 5, t0=t0)
    scr.img = load(SCR / "home_menu_full.png")


def test_upgrade_runs_on_home_after_n_matches_then_battle_is_tapped():
    up = Upgrader()
    p, be, logs, scr = make(load(SCR / "home_menu_full.png"), upgrade_every=2, upgrader=up)
    run(p, 3)
    assert up.calls == [] and len(be.clicks) == 1                      # no match finished yet: plain Battle tap
    play_match(p, scr, 120.0)
    run(p, 4, t0=130.0)
    assert up.calls == [] and p.matches == 1 and len(be.clicks) == 2
    play_match(p, scr, 150.0)
    out = run(p, 2, t0=160.0)
    assert up.calls == [False] and out[-1]["result"] == "upgrade" and len(be.clicks) == 2    # the tool ran instead of a tap
    run(p, 4, t0=162.0)
    assert len(be.clicks) == 3 and up.calls == [False] and p.since_upgrade == 0              # then Battle, counter reset
    ev = [r["event"] for r in logs]
    assert ev.count("upgrade_start") == 1 and ev.count("upgrade_end") == 1 and ev.count("match_end") == 2


def test_upgrade_is_off_by_default_and_needs_an_upgrader():
    p, be, _, scr = make(load(SCR / "home_menu_full.png"))
    play_match(p, scr, 110.0)
    run(p, 4, t0=120.0)
    assert p.upgrade_every == 0 and p.upgrades_run == 0 and len(be.clicks) == 1
    p, be, _, scr = make(load(SCR / "home_menu_full.png"), upgrade_every=1, upgrader=None)
    play_match(p, scr, 110.0)
    run(p, 4, t0=120.0)
    assert p.upgrades_run == 0 and len(be.clicks) == 1


def test_one_misread_battle_frame_is_not_a_match():
    p, be, _, scr = make(load(SCR / "home_menu_full.png"), upgrade_every=1, upgrader=Upgrader())
    scr.img = load(SCR / "battle_hud.png")
    run(p, 2, t0=100.0)                                                # fewer than BATTLE_STREAK ticks
    scr.img = load(SCR / "home_menu_full.png")
    run(p, 4, t0=102.0)
    assert p.matches == 0 and p.upgrader.calls == []


def test_match_also_ends_on_the_result_page():
    p, be, _, scr = make(load(SCR / "home_menu_full.png"), upgrade_every=5, upgrader=Upgrader())
    scr.img = load(SCR / "battle_hud.png")
    run(p, 4, t0=100.0)
    scr.img = load(SCR / "result_play_again_real.png")
    run(p, 3, t0=110.0)
    scr.img = load(SCR / "home_menu_full.png")
    run(p, 3, t0=120.0)
    assert p.matches == 1                                              # counted once, not again on home


def test_upgrade_dry_run_passes_dry_to_the_tool():
    up = Upgrader()
    p, be, _, scr = make(load(SCR / "home_menu_full.png"), upgrade_every=1, upgrader=up, dry_run=True)
    play_match(p, scr, 110.0)
    run(p, 3, t0=120.0)
    assert up.calls == [True] and be.clicks == []


def test_upgrade_refusal_is_retried_after_the_next_match_at_most_three_times():
    up = Upgrader(rc=3, tail="refused: a match is on")
    p, be, _, scr = make(load(SCR / "home_menu_full.png"), upgrade_every=1, upgrader=up, max_per_min=100)
    t = 110.0
    for k in range(1, 4):
        play_match(p, scr, t)
        run(p, 6, t0=t + 10)
        assert len(up.calls) == k                                      # once per match, not once per tick
        assert len(be.clicks) == k                                     # and Battle is still tapped
        t += 30
    assert p.since_upgrade == 0                                        # third refusal: give up until N more matches


def test_upgrade_stop_by_kill_key_stops_the_autopilot():
    up = Upgrader(rc=4, tail="STOPPED: kill key (F9) pressed")
    p, be, _, scr = make(load(SCR / "home_menu_full.png"), upgrade_every=1, upgrader=up)
    play_match(p, scr, 110.0)
    run(p, 4, t0=120.0)
    assert p.stopped and "F9" in p.stop_reason and be.clicks == []


def test_upgrade_tool_crash_does_not_kill_the_farm():
    def boom(dry):
        raise OSError("no python")
    p, be, logs, scr = make(load(SCR / "home_menu_full.png"), upgrade_every=1, upgrader=boom)
    play_match(p, scr, 110.0)
    run(p, 6, t0=120.0)
    assert not p.stopped and len(be.clicks) == 1 and p.upgrades_run == 1
    assert [r for r in logs if r.get("event") == "upgrade_end"][0]["rc"] == -1


def test_upgrade_never_runs_off_the_home_page():
    up = Upgrader()
    p, be, _, scr = make(load(SCR / "home_menu_full.png"), upgrade_every=1, upgrader=up)
    scr.img = load(SCR / "battle_hud.png")
    run(p, 5, t0=100.0)
    scr.img = load(SCR / "result_play_again_real.png")
    run(p, 5, t0=110.0)
    assert p.matches == 1 and up.calls == []
    scr.img = load(FIX / "chest_reveal_20261204.png")
    run(p, 5, t0=120.0)
    scr.img = load(SCR / "menu_collection.png")
    run(p, 5, t0=130.0)
    assert up.calls == []


def test_make_upgrader_runs_the_existing_tool_with_go_only_when_live(monkeypatch):
    import subprocess
    seen = []

    class Done:
        returncode, stdout, stderr = 0, "done: 1 upgrade(s), 50 gold\n", ""

    def fake_run(cmd, **kw):
        seen.append((cmd, kw))
        return Done()
    monkeypatch.setattr(subprocess, "run", fake_run)
    up = ap.make_upgrader(400, 2)
    assert up(False) == {"rc": 0, "tail": "done: 1 upgrade(s), 50 gold"}
    assert up(True)["rc"] == 0
    live, dry = seen[0][0], seen[1][0]
    assert Path(live[1]) == ROOT / "tools" / "auto_upgrade.py" and (ROOT / "tools" / "auto_upgrade.py").exists()
    assert live[2:] == ["--max-gold", "400", "--max-upgrades", "2", "--go"]
    assert "--go" not in dry and dry[2:] == ["--max-gold", "400", "--max-upgrades", "2"]
    assert seen[0][1]["timeout"] > 0

    def slow(cmd, **kw):
        raise subprocess.TimeoutExpired(cmd, 1)
    monkeypatch.setattr(subprocess, "run", slow)
    assert ap.make_upgrader()(False)["rc"] == -2


def test_dashboard_passes_upgrade_every():
    import dashboard
    sup = dashboard.Supervisor()
    assert "--upgrade-every" not in sup._cmd("autopilot")
    sup.opts["upgrade_every"] = 5
    cmd = sup._cmd("autopilot")
    assert cmd[cmd.index("--upgrade-every") + 1] == "5"


def test_reward_card_page_is_recognised_and_tapped_without_allow_unverified():
    import cv2, json
    from pathlib import Path
    import autopilot
    from clash_recorder import screens
    root = Path(__file__).resolve().parent.parent
    img = cv2.imread(str(root / "tests" / "fixtures" / "reward_card_fireball_20261204.png"))
    r = screens.classify(img, json.loads((root / "config.json").read_text(encoding="utf-8")))
    assert r.name == "reward_screen" and r.verified and r.confidence >= 0.8
    tx, ty = r.tap
    ref = screens._ref(img)
    assert not screens.has_gem(ref, (tx - 45, ty - 30, tx + 45, ty + 30))
    assert "reward_screen" not in autopilot.UNVERIFIED and "reward_screen" in autopilot.ACT_SCREENS


def test_a_row_of_reward_pages_is_tapped_through_without_the_shared_rate_limit():
    import autopilot
    from tests.test_autopilot import make
    p, be, *_ = make("reward_gold.png")
    t = 0.0
    for _ in range(60):                       # 36 s on the same kind of page, as with a chest that gives many rewards
        p.tick(t)
        t += 0.6
    assert not p.stopped
    assert len(be.clicks) >= 15               # was 6 (the shared 6-per-minute limit)
    assert autopilot.OWN_RATE["reward_screen"] == 30 and autopilot.ACT_SCREENS["reward_screen"] == 1.5


def test_the_farm_waits_three_minutes_on_an_unrecognised_screen_before_stopping():
    """Overnight 2026-12-05: nine stops 20 s after a Play Again tap; each idled the farm."""
    p, be, *_ = make(np.zeros((868, 524, 3), np.uint8), unknown_timeout_s=20.0, farm=True)
    t = 0.0
    while t < 170.0 and not p.stopped:
        p.tick(t)
        t += 1.0
    assert not p.stopped
    while t < 200.0 and not p.stopped:
        p.tick(t)
        t += 1.0
    assert p.stopped and "unrecognised" in p.stop_reason
    q, *_ = make(np.zeros((868, 524, 3), np.uint8), unknown_timeout_s=20.0)          # not farming: the short limit
    for i in range(25):
        q.tick(float(i))
    assert q.stopped


def test_a_match_is_read_from_the_end_of_a_long_log(tmp_path):
    """Overnight 2026-12-05: reading 500 MB of history after every match blocked the recorder 20 s."""
    import json
    from clash_recorder import archive as A
    f = tmp_path / "timeline.jsonl"
    rows = []
    for m in range(1, 60):
        rows += [{"run": "r", "match": m, "t": i, "pad": "x" * 200} for i in range(40)]
        rows.append({"run": "r", "note": "between matches"})
    rows += [{"run": "r", "match": 60, "t": 0}]                                      # the next match has already started
    f.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
    old_chunk, A.TAIL_CHUNK = A.TAIL_CHUNK, 3000                                     # several chunks, lines cut at the edges
    try:
        for m in (59, 30, 1):
            got = A._read_match_tail(f, "r", m)
            assert got == [r for r in A._read_jsonl(f) if A._is_match(r, "r", m)] and len(got) == 40
        assert A._read_match_tail(f, "r", 61) == [] and A._read_match_tail(tmp_path / "none.jsonl", "r", 1) == []
    finally:
        A.TAIL_CHUNK = old_chunk


def test_big_logs_are_rotated_and_small_ones_left(tmp_path):
    from clash_recorder.logrot import rotate_if_big
    big, small = tmp_path / "units.jsonl", tmp_path / "events.jsonl"
    big.write_bytes(b"x" * (2 * 1024 * 1024))
    small.write_bytes(b"y" * 1000)
    (tmp_path / "units.jsonl.old").write_bytes(b"previous")
    assert rotate_if_big(big, 1) and not rotate_if_big(small, 1) and not rotate_if_big(tmp_path / "missing.jsonl", 1)
    assert not big.exists() and (tmp_path / "units.jsonl.old").stat().st_size == 2 * 1024 * 1024 and small.exists()


def test_a_flickering_tower_decoration_is_remembered_for_the_match():
    """Overnight 2026-12-05: the enemy tower princess came back at the same pixel every few seconds and was named Musketeer."""
    from clash_recorder.units import GhostFilter
    g = GhostFilter()
    spot = {"team": "enemy", "x": 150.0, "y": 186.0}
    shown = 0
    t = 0.0
    for burst in range(6):                              # 1.2 s visible, 2 s gone, six times
        for i in range(6):
            shown += len(g.update(t, [dict(spot)]))
            t += 0.2
        for i in range(10):
            g.update(t, [])
            t += 0.2
    assert shown <= 7                                   # the first burst only; later ones are dropped at once
    walker = [{"team": "enemy", "x": 160.0, "y": 200.0 + 6 * i} for i in range(8)]     # a troop walking out of the box is never dropped
    assert all(len(g.update(100 + 0.2 * i, [dict(u)])) == 1 for i, u in enumerate(walker))
    assert len(g.update(200.0, [{"team": "enemy", "x": 300.0, "y": 400.0}])) == 1
    g.reset()
    assert len(g.update(0.0, [dict(spot)])) == 1        # a new match starts clean


# ------------------------------------------------------------------------- 2026-12-10: unknown chest palettes
def _reveal_frame(top_hue: int, floor_hue: int) -> np.ndarray:
    hsv = np.zeros((868, 524, 3), np.uint8)
    hsv[:, :, 1], hsv[:, :, 2] = 160, 230
    hsv[:434, :, 0], hsv[434:, :, 0] = top_hue, floor_hue
    return cv2.cvtColor(hsv, cv2.COLOR_HSV2BGR)


def test_pink_chest_reveal_is_recognised_and_tapped_on_the_floor():
    img = cv2.imread(str(ROOT / "tests" / "fixtures" / "chest_reveal_pink_20261210.png"))
    r = screens.classify(img, CFG)
    assert r.name == "chest_reveal" and r.tap == (130, 790), r


def test_unknown_reveal_palette_gets_a_tap_through_but_blank_does_not():
    img = _reveal_frame(0, 85)                                        # a palette no detector knows: red sky, teal floor
    t = screens.recovery_target(img, 0, unverified=False)
    assert t is not None and t["kind"] == "tap_through" and t["tap"] == screens.TAP_THROUGH
    assert screens.recovery_target(np.zeros((868, 524, 3), np.uint8), 0, unverified=False) is None


def test_tap_through_refused_when_a_button_sits_at_the_tap_point():
    img = _reveal_frame(0, 85)
    cv2.rectangle(img, (213, 675), (353, 725), (0, 140, 255), -1)      # an orange button over the tap point
    assert screens.recovery_target(img, 0, unverified=False) is None


def test_pink_chest_pages_get_a_tap_that_autopilot_gem_check_accepts():
    # 2026-12-11: the teal floor holds gem-hue pixels (hue ~78) and the card page's green upgrade bar added more; every
    # upper floor candidate was refused by autopilot's gem box and the bot sat on the card page for 33 min
    for fn in ("chest_card_upgrade_bar_20261211.jpg", "chest_reveal_pink_20261210.png"):
        img = load(FIX / fn)
        r = screens.classify(img, CFG)
        assert r.name == "chest_reveal" and r.tap is not None, fn
        tx, ty = r.tap
        assert not screens.has_gem(screens._ref(img), (tx - 45, ty - 30, tx + 45, ty + 30)), fn
