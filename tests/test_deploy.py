"""Deploy clock detector (real crops saved from live matches) and the dataset writer."""
import json
from pathlib import Path

import cv2
import numpy as np

from clash_recorder.analyze import load_config
from clash_recorder.deploy import DatasetWriter, deploy_cfg, detect_deploy_clocks

ROOT = Path(__file__).resolve().parent.parent
FIX = Path(__file__).resolve().parent / "fixtures"
CFG = load_config(ROOT / "config.json")
CROP_SCALE = (1.39, 1.39)          # the saved crops come from a 730x1200 capture of the 524x868 window
BIG = (0, 0, 9999, 9999)


def test_clocks_are_found_in_real_crops_and_not_in_clockless_ones():
    clocks = sorted((FIX / "clocks").glob("*.png"))
    assert len(clocks) >= 8
    for f in clocks:
        assert detect_deploy_clocks(cv2.imread(str(f)), CFG, roi=BIG, scale=CROP_SCALE), f.name
    for f in sorted((FIX / "noclock").glob("*.png")):
        assert detect_deploy_clocks(cv2.imread(str(f)), CFG, roi=BIG, scale=CROP_SCALE) == [], f.name


def paste_clock(base, name, x, y):
    c = cv2.imread(str(FIX / "clocks" / name))
    c = cv2.resize(c, None, fx=1 / 1.39, fy=1 / 1.39, interpolation=cv2.INTER_AREA)
    im = base.copy()
    im[y:y + c.shape[0], x:x + c.shape[1]] = c
    return im


def test_clock_pasted_on_a_battle_frame_is_located_on_the_opponent_half():
    base = cv2.imread(str(FIX / "towers_all_full.png"))
    found = 0
    for name in ("crop_197.png", "crop_107.png", "crop_630.png", "crop_488.png"):
        res = detect_deploy_clocks(paste_clock(base, name, 240, 250), CFG)
        for c in res:
            assert 238 <= c["x"] <= 292 and 248 <= c["y"] <= 300 and c["side"] == "opponent_half" and c["team"] is None
        found += bool(res)
    assert found >= 3                       # measured 4 of 4 when written


def test_no_false_clocks_on_battle_frames_without_clocks():
    names = ["towers_all_full", "units_7_enemies", "units_4_enemies", "units_none_battle", "sand_arena_battle",
             "sand_swarm_after_first", "sand_swarm_left_lane", "towers_enemy_left_damaged", "towers_enemy_right_destroyed",
             "elixir4_full_hand", "elixir5_full_hand"]
    for n in names:
        assert detect_deploy_clocks(cv2.imread(str(FIX / f"{n}.png")), CFG) == [], n
    for f in sorted((ROOT / "state" / "ends").glob("*_last_hud.jpg")):
        assert detect_deploy_clocks(cv2.imread(str(f)), CFG) == [], f.name


def test_defaults_come_from_deploy_py_and_config_can_override():
    d = deploy_cfg({})
    assert d["use_clocks"] is False and d["capture_dataset"] is False and d["clock_detect"] is True
    assert deploy_cfg({"deploy": {"use_clocks": True}})["use_clocks"] is True


def crop(v=0):
    return np.full((44, 48, 3), v, np.uint8)


def test_dataset_writer_records_first_and_later_crop_and_merges_one_card(tmp_path):
    w = DatasetWriter(tmp_path, "run1", {"deploy": {"dataset_later_s": 3.0}})
    got = lambda x, y: crop(10)
    w.observe(1, 5.0, [(100, 100, "badge"), (110, 105, "badge")], got)     # two units of one card: one record
    w.observe(1, 5.1, [(100, 100, "badge"), (110, 105, "badge")], got)     # still the same units: nothing new
    w.observe(1, 6.0, [(100, 100, "badge"), (300, 200, "clock")], got)     # a second card elsewhere
    w.tick(7.0, got)
    assert (w.files, w.n) == (2, 2)
    w.tick(9.1, got, [(120, 110)])
    rows = [json.loads(x) for x in (tmp_path / "run1" / "deployments.jsonl").read_text().splitlines()]
    final = [r for r in rows if r["update"]]
    assert len(final) == 2 and {r["first_seen"] for r in final} == {"badge", "clock"} and all(r["crop_later"] for r in final)
    assert len(list((tmp_path / "run1").glob("*.png"))) == 4


def test_dataset_writer_hard_caps_files_and_bytes(tmp_path):
    w = DatasetWriter(tmp_path, "r", {"deploy": {"dataset_max_files": 3}})
    for i in range(10):
        w.observe(1, float(i * 5), [(50 + i * 60 % 400, 80, "badge")], lambda x, y: crop(i))
        w.tick(float(i * 5) + 4, lambda x, y: crop(i))
    assert w.files == 3 and len(list((tmp_path / "r").glob("*.png"))) == 3
    w2 = DatasetWriter(tmp_path, "r2", {"deploy": {"dataset_max_mb": 0.0001}})        # ~100 bytes
    for i in range(5):
        w2.observe(1, float(i * 5), [(50 + i * 70, 80, "badge")], lambda x, y: np.random.randint(0, 255, (44, 48, 3), np.uint8))
    assert w2.files == 1 and w2.full()
