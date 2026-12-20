import json
from pathlib import Path

import cv2
import numpy as np
import pytest

from clash_recorder import screens

ROOT = Path(__file__).resolve().parents[1]
CFG = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
SCR = ROOT / "data" / "screens"
FIX = ROOT / "tests" / "fixtures"
BATTLEISH = {"in_battle", "battle_transition"}


def cls(path):
    return screens.classify(cv2.imread(str(path)), CFG)


def test_exemplars_match_their_labels():
    labels = json.loads((SCR / "labels.json").read_text(encoding="utf-8"))["labels"]
    for fn, want in labels.items():
        r = cls(SCR / fn)
        assert r.name == want, (fn, r.name, r.why)
        assert r.confidence >= 0.8, (fn, r.confidence)


def test_home_tap_is_inside_the_battle_button():
    r = cls(SCR / "home_menu_full.png")
    assert r.tap and 216 <= r.tap[0] <= 371 and 644 <= r.tap[1] <= 726 and r.verified


def test_other_home_layout_also_found():
    r = cls(SCR / "home_pass_royale.png")
    assert r.name == "home" and abs(r.tap[0] - 293) < 12 and 640 < r.tap[1] < 730


def test_scaled_window_still_classified():
    img = cv2.imread(str(SCR / "home_menu_full.png"))
    big = cv2.resize(img, (730, 1200))
    assert screens.classify(big, CFG).name == "home"


def test_narrow_orange_button_is_not_home():
    # the card popup "Use" button is orange but only about 70 px wide
    img = np.zeros((868, 524, 3), np.uint8)
    cv2.rectangle(img, (200, 650), (270, 700), (30, 160, 255), -1)       # BGR orange
    assert screens.classify(img, CFG).name != "home"


def test_blank_and_partial_frames_are_unknown():
    assert screens.classify(np.zeros((868, 524, 3), np.uint8), CFG).name == "unknown"
    assert screens.classify(None, CFG).name == "unknown"
    for fn in ("result_3_crowns_1.png", "menu_no_hud.png", "cards_tab_no_hud.png"):   # bottom/middle strips only
        assert cls(FIX / fn).name == "unknown", fn


def test_battle_fixtures_are_never_actionable():
    for p in sorted(FIX.glob("*.png")):
        if p.name.startswith(("elixir", "king_", "towers_", "units_", "sand_", "taskbar")):
            r = cls(p)
            assert r.name in BATTLEISH, (p.name, r.name)
            assert r.tap is None


def test_gem_icon_detection():
    img = np.zeros((868, 524, 3), np.uint8)
    cv2.circle(img, (100, 100), 8, (60, 200, 60), -1)                    # green gem
    assert screens.has_gem(img, (80, 80, 120, 120))
    assert not screens.has_gem(img, (300, 300, 340, 340))


# Hand labels for saved end frames (state/ends). Frames not listed here and not from a run in LABELLED_RUNS have no
# label and are skipped: new recordings must be looked at and added before they count towards the accuracy.
LABELLED_RUNS = ("20261125-",)       # every frame of these runs was checked by eye: battle-like unless in `special`
VS = "banner_overlay"
special = {"20261125-183625_m2_after_grace": VS, "20261125-201051_m1_after_grace": VS,
           "20261125-201051_m3_after_grace": VS, "20261125-213422_m1_after_grace": VS,
           "20261125-213922_m1_after_grace": VS, "20261125-201051_m2_after_2s": "home",
           "20261125-201051_m2_after_first": "home", "20261125-201051_m2_after_grace": "home",
           "20261125-201051_m2_last_hud": "reward_screen",
           # 20261126-101701: m1 popup "Enemy" over the arena, m2 "Match Over!" then the VS/result banner
           "20261126-101701_m1_after_grace": VS, "20261126-101701_m2_after_grace": VS}
battle_labelled = {f"20261126-101701_m{m}_{s}" for m in (1, 2) for s in ("last_hud", "after_first", "after_2s")}


def test_saved_end_frames_accuracy():
    ends = [p for p in sorted((ROOT / "state" / "ends").glob("*.jpg"))
            if p.stem in special or p.stem in battle_labelled or p.stem.startswith(LABELLED_RUNS)]
    if len(ends) < 39:
        pytest.skip("labelled frames in state/ends not present")
    ok = 0
    for p in ends:
        want = special.get(p.stem)
        r = cls(p)
        ok += (r.name == want) if want else (r.name in BATTLEISH)
        if want is None:
            assert r.tap is None, (p.name, r.name)       # safety: no battle frame is ever tappable
    assert ok / len(ends) >= 0.97, (ok, len(ends))


# ---- end-of-battle page: orange Play Again + blue OK -------------------------------------------------
REAL = SCR / "result_play_again_real.png"       # real full-window frame saved by the recorder (state/last_frame.jpg)


def real_img():
    return cv2.imread(str(REAL))


def test_real_result_frame_is_play_again_with_ok_target():
    r = screens.classify(real_img(), CFG)
    assert r.name == "result_play_again" and r.verified and r.confidence >= 0.85, r
    assert abs(r.tap[0] - 219) <= 6 and abs(r.tap[1] - 790) <= 6          # measured by eye on the real frame
    ox, oy = r.details["ok_tap"]
    assert abs(ox - 364) <= 8 and abs(oy - 790) <= 6
    assert r.tap[0] < ox


def test_composite_and_user_crop_frames():
    assert cls(SCR / "result_play_again.png").name == "result_play_again"
    # result_play_again_crop.png (the user's raw 566x711 crop) is NOT a window frame: stretched to 524x868 it is read
    # as "home" with its tap on Play Again. The autopilot only ever sees whole-window captures, so it is not a label.


def test_result_page_scaled_windows():
    img = real_img()
    for size in ((584, 960), (730, 1200), (400, 663)):
        r = screens.classify(cv2.resize(img, size), CFG)
        assert r.name == "result_play_again", (size, r.name)
        assert abs(r.tap[0] - 219) <= 8 and abs(r.tap[1] - 790) <= 8        # always in 524x868 reference px


def ok_alone():
    img = real_img()
    mask = np.zeros(img.shape[:2], np.uint8)
    mask[750:835, 150:290] = 255                                              # paint the Play Again button out
    return cv2.inpaint(img, mask, 5, cv2.INPAINT_TELEA)


def test_ok_alone_is_result_ok():
    r = screens.classify(ok_alone(), CFG)
    assert r.name == "result_ok" and r.verified, r
    assert abs(r.tap[0] - 364) <= 8 and abs(r.tap[1] - 790) <= 6


def test_orange_alone_without_ok_is_not_play_again():
    img = real_img()
    mask = np.zeros(img.shape[:2], np.uint8)
    mask[750:835, 295:440] = 255                                              # paint the OK button out
    r = screens.classify(cv2.inpaint(img, mask, 5, cv2.INPAINT_TELEA), CFG)
    assert r.name not in ("result_play_again", "result_ok", "home") and r.tap is None or r.name == "menu_other"


def test_battle_hud_wins_over_pasted_result_buttons():
    # the in-battle frame keeps the elixir HUD: even with the two buttons drawn on it, it is still a battle
    img = cv2.imread(str(SCR / "battle_hud.png"))
    real = real_img()
    img[760:825, 150:430] = real[760:825, 150:430]
    assert screens.classify(img, CFG).name == "in_battle"


def test_no_saved_frame_is_a_result_page_except_the_labelled_ones():
    # state/ends keeps the frames taken after each match. last_hud / after_2s still show the battle (or the pop-up over
    # it): they must never read as a result page. after_first / after_grace are often the real post-battle page (Play Again
    # + OK buttons; 46 of the 47 flagged ones were checked by eye on 2026-12-08, the 47th is the "New Arena Reached" page
    # with its OK button), so those may be flagged. Fixtures and exemplars stay strict: only the labelled ones.
    battle, strict = [], []
    for pat in ("state/ends/*.jpg", "state/autopilot_unknown/*.png", "tests/fixtures/*.png", "data/screens/*.png"):
        for p in sorted(ROOT.glob(pat)):
            img = cv2.imread(str(p))
            if img is None or img.shape[0] < 600:
                continue
            r = screens.classify(img, CFG)
            if r.name not in ("result_play_again", "result_ok"):
                continue
            if pat.startswith("state/ends"):
                if not p.stem.endswith(("after_first", "after_grace")):
                    battle.append(p.name)
                assert r.details.get("hud", 0.0) == 0.0, p.name         # a result page never carries the battle HUD
            else:
                strict.append(p.name)
    assert not battle, battle
    assert set(strict) <= {"result_play_again.png", "result_play_again_real.png"}, strict
    assert "result_play_again_real.png" in strict


def test_home_and_menu_frames_are_not_result_pages():
    for fn in ("home_menu_full.png", "home_pass_royale.png", "menu_collection.png", "menu_decks.png", "reward_gold.png",
               "vs_page.png", "result_page.png", "transition_after_battle.png"):
        assert not cls(SCR / fn).name.startswith("result_"), fn


def test_blue_chest_page_is_a_chest_not_a_menu():
    p = FIX / "chest_reveal_blue_20261219.jpg"
    if not p.exists():
        pytest.skip("local fixture")
    r = cls(p)
    assert r.name == "chest_reveal" and r.tap == (283, 655)
