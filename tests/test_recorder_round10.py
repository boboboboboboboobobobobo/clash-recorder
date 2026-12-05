"""Round 10 (overnight recorder cycle): floor-bin colour feature, gold cache versioning."""
from pathlib import Path

import cv2
import numpy as np

from clash_recorder import unit_types as U
from clash_recorder.unit_sprites import GoldLibrary

ROOT = Path(__file__).resolve().parent.parent
PINK = ROOT / "state" / "unit_crops" / "20261126-203539_m1_t00160_40.png"   # Archers on the pink/white draft arena floor


def test_floor_bins_remove_dominant_floor_colour():
    crop = np.full((61, 67, 3), (205, 190, 225), np.uint8)              # pinkish-white tile floor (BGR)
    crop[30:55, 25:42] = (40, 160, 40)                                 # a green body
    old = U.feature(crop)
    new = U.feature(crop, floor_bins=U.FLOOR_BIN_SHARE)
    floor_bin = int(np.argmax(U._hist(crop[:5])))
    assert new is not None and new[floor_bin] == 0.0
    assert old is not None and new.max() >= old.max()


def test_crop_features_uses_floor_bins_on_real_pink_crop():
    im = cv2.imread(str(PINK))
    if im is None:
        return
    f = U.crop_features(im)
    assert f is not None and abs(float(f["hist"].sum()) - 1.0) < 1e-3


def test_gold_cache_of_old_version_is_ignored(tmp_path):
    src = ROOT / "data" / "unit_sprites"
    key = "Archers/" + sorted(p.name for p in (src / "gold" / "Archers").glob("*.png"))[0]
    (tmp_path / "gold" / "Archers").mkdir(parents=True)
    (tmp_path / "gold" / key).write_bytes((src / "gold" / key).read_bytes())
    (tmp_path / "labels.json").write_text('{"items": {"%s": {"label": "Archers"}}}' % key, encoding="utf-8")
    np.savez_compressed(tmp_path / "gold_features.npz", names=np.array([key]), hist=np.zeros((1, 108), np.float32),
                        hog=np.zeros((1, 1), np.float32))                  # no version = feature version 1
    g = GoldLibrary(tmp_path)
    assert g.hist.sum() > 0.5                                           # recomputed, not the stale zeros
    g.save_cache()
    z = np.load(tmp_path / "gold_features.npz")
    assert int(z["version"]) == U.FEATURE_VERSION
    assert GoldLibrary(tmp_path).hist.shape == g.hist.shape


# ---- match split by a covering window (212930 m1 + m2 were one game) -----------------------------------------------
ENDS = ROOT / "state" / "ends"


def test_foreign_frame_on_saved_frames():
    from clash_recorder.recorder import _foreign_frame
    cov = cv2.imread(str(ENDS / "20261126-212930_m1_after_first.jpg"))
    if cov is not None:
        assert _foreign_frame(cov)
    for name in ("20261126-212930_m1_last_hud.jpg", "20261126-203539_m1_last_hud.jpg", "20261126-210146_m1_after_2s.jpg"):
        im = cv2.imread(str(ENDS / name))
        if im is not None:
            assert not _foreign_frame(im), name
    for name in ("result_3_crowns_1.png", "towers_all_full.png", "menu_no_hud.png"):
        assert not _foreign_frame(cv2.imread(str(ROOT / "tests" / "fixtures" / name))), name


def test_covering_window_pauses_the_match(monkeypatch, tmp_path):
    from test_recorder_loop import run_loop, img, jl
    battle = img("towers_all_full.png")
    white = np.full_like(battle, 245)                                   # another app over the game rectangle, status "ok"
    frames = [battle] * 25 + [white] * 100 + [battle] * 25             # 10 s covered > 5 s grace
    out = run_loop(monkeypatch, tmp_path, frames)
    kinds = [e["type"] for e in jl(out / "events.jsonl")]
    assert kinds.count("match_start") == 1 and kinds.count("match_end") == 0
    assert "window_covered" in kinds


def test_unit_hp_single_frame_blip_is_smoothed():
    from clash_recorder.units import UnitSmoother
    s = UnitSmoother()
    hps = [0.9, 0.88, 0.02, 0.86, 0.5, 0.45, 0.4]
    out = [s.update(i * 0.1, [{"team": "enemy", "x": 200.0, "y": 300.0, "hp": h}])[0] for i, h in enumerate(hps)]
    assert out[2]["hp"] >= 0.8 and out[2]["hp_raw"] == 0.02           # the blip is not published
    assert out[-1]["hp"] <= 0.5                                         # a real fall still comes through, one read late
    assert all(not k.startswith("_") for k in out[-1])
