from pathlib import Path

import cv2

from clash_recorder.analyze import load_config
from clash_recorder.result import enemy_crowns, end_screen, read_banner, you_crowns

ROOT = Path(__file__).resolve().parent.parent
FIX = Path(__file__).resolve().parent / "fixtures"
CFG = load_config(ROOT / "config.json")


def load(name):
    img = cv2.imread(str(FIX / name))
    assert img is not None
    return img


def test_three_crown_wins_read_as_three():
    assert you_crowns(load("result_3_crowns_1.png"), CFG) == 3
    assert you_crowns(load("result_3_crowns_2.png"), CFG) == 3


def test_battle_and_menu_frames_do_not_look_like_a_result():
    for name in ("towers_all_full.png", "menu_full_no_hud.png", "units_none_battle.png"):
        assert you_crowns(load(name), CFG) < 3


def test_sand_colored_arena_is_not_read_as_crowns():
    # a battle in the Builder's Workshop arena (sand floor) read as 3 gold crowns before the blue-band check
    assert you_crowns(load("sand_arena_battle.png"), CFG) == 0



def test_enemy_three_crown_banner_and_score_read_as_loss_evidence():
    img = load("result_enemy_3_loss.jpg")
    r = read_banner(img, CFG)
    assert (r["kind"], r["enemy"], r["you"]) == ("popup", 3, 0)
    assert r["score_enemy"] == 3 and r["score_you"] == 0
    assert enemy_crowns(img, CFG) == 3 and you_crowns(img, CFG) == 0


def test_enemy_popup_icons_alone_are_not_trusted():
    # same pop-up one moment earlier: three icons but the score badge still says 1
    r = read_banner(load("result_enemy_popup_score_1.jpg"), CFG)
    assert r["enemy"] == 3 and r["score_enemy"] == 1
    # score badge covered by another window: icons read, score unreadable
    r = read_banner(load("result_enemy_popup_score_covered.jpg"), CFG)
    assert r["enemy"] == 3 and r["score_enemy"] is None


def test_you_popup_is_not_read_as_enemy_and_vice_versa():
    assert enemy_crowns(load("result_3_crowns_1.png"), CFG) == 0
    assert you_crowns(load("result_enemy_3_loss.jpg"), CFG) == 0


def test_end_screen_crowns_read_for_both_sides():
    for name in ("result_end_screen_1_0.jpg", "result_end_screen_1_0_b.jpg"):
        r = read_banner(load(name), CFG)
        assert (r["kind"], r["you"], r["enemy"]) == ("end", 1, 0), name


def test_animating_end_screen_is_not_read():
    # empty ribbons while the banner animates in: neither a result nor an end screen
    assert end_screen(load("result_end_screen_animating.jpg"), CFG) is None


def test_battle_frames_have_no_enemy_crowns_or_score():
    for name in ("towers_all_full.png", "menu_full_no_hud.png", "units_none_battle.png", "sand_arena_battle.png"):
        r = read_banner(load(name), CFG)
        assert r["kind"] is None and r["enemy"] == 0, name
        assert r["score_enemy"] != 3


def test_empty_frames():
    assert read_banner(None, CFG)["kind"] is None
    assert enemy_crowns(None, CFG) is None and end_screen(None, CFG) is None
