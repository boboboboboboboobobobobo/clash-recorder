from pathlib import Path

import cv2

from clash_recorder.unit_types import UnitTyper

ROOT = Path(__file__).resolve().parent.parent


def test_troop_typing_leave_one_out_is_mostly_right_and_rarely_wrong():
    typer = UnitTyper(ROOT / "exemplars_units")
    assert len(typer.examples) >= 85 and len({n for n, _, _ in typer.examples}) >= 8
    ok = wrong = 0
    for name, key, _ in typer.examples:
        r, _ = typer.classify(cv2.imread(str(ROOT / "exemplars_units" / name / key)), exclude_key=key)
        if r is None:
            continue
        ok += r == name
        wrong += r != name
    # measured 80 right, 2 wrong, 10 unnamed of 92 after adding Archers (15) and more Bomber/Minions/Mini P.E.K.K.A/Tombstone;
    # the wrong-answer limit stays 2 (not loosened), the right-answer floor rises with the larger set
    assert wrong <= 2 and ok >= 75


def test_empty_or_tiny_crops_stay_unnamed():
    import numpy as np
    typer = UnitTyper(ROOT / "exemplars_units")
    assert typer.classify(np.zeros((5, 5, 3), np.uint8))[0] is None
    assert UnitTyper(ROOT / "nowhere").classify(np.zeros((60, 67, 3), np.uint8))[0] is None


def test_every_class_is_mostly_right_when_one_example_is_held_out():
    typer = UnitTyper(ROOT / "exemplars_units")
    per: dict = {}
    for name, key, _ in typer.examples:
        r, _ = typer.classify(cv2.imread(str(ROOT / "exemplars_units" / name / key)), exclude_key=key)
        p = per.setdefault(name, [0, 0, 0])
        p[0 if r == name else (2 if r is None else 1)] += 1
    assert "Archers" in per and per["Archers"][0] >= 13 and per["Archers"][1] == 0     # measured 15/0/0
    for name, (right, wrong, _) in per.items():
        assert wrong <= 1, name
    assert per["Giant"][0] >= 8 and per["Minions"][0] >= 10 and per["Mini P.E.K.K.A"][0] >= 5


def test_a_deploy_clock_on_the_unit_is_left_out_of_the_colour_feature():
    import json
    from clash_recorder.deploy import detect_deploy_clocks
    cfg = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
    typer = UnitTyper(ROOT / "exemplars_units")
    want = {"crop_197.png": "Skeletons", "crop_244.png": "Skeletons", "crop_488.png": "Goblins"}
    for fname, label in want.items():
        im = cv2.imread(str(ROOT / "tests" / "fixtures" / "clocks" / fname))
        c = detect_deploy_clocks(im, cfg, roi=(0, 0, 9999, 9999), scale=(1.39, 1.39))[0]
        disk = (c["x"] * 1.39, c["y"] * 1.39, c["r"] * 1.39)
        assert typer.classify(im)[0] == "Archers"             # the clock's red/white face reads as an Archer
        assert typer.classify(im, exclude_disk=disk)[0] == label
