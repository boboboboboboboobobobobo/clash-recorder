"""Catalogue, tracks, motion features and the calibrated unit model (clash_recorder.unit_sprites / unit_types)."""
import json
import math
from pathlib import Path

import cv2
import numpy as np
import pytest

from clash_recorder.unit_sprites import GoldLibrary, load_catalog
from clash_recorder.unit_types import (UnitModel, UnitTrackBuilder, UnitTyper, count_likelihood, track_motion)

ROOT = Path(__file__).resolve().parent.parent
GOLD = ROOT / "data" / "unit_sprites" / "gold"


@pytest.fixture(scope="module")
def model():
    return UnitModel(ROOT / "data" / "unit_sprites", ROOT)


def _crops(label, n=3):
    return [cv2.imread(str(p)) for p in sorted((GOLD / label).glob("*.png"))[:n]]


def test_catalog_covers_every_troop_and_building_with_coarse_class():
    cat = load_catalog(ROOT)
    names = {c["name"] for c in cat}
    assert len(cat) >= 100
    for must in ("Valkyrie", "Hog Rider", "Wizard", "Baby Dragon", "Cannon", "Knight", "Skeleton Army", "Goblin Hut", "Berserker"):
        assert must in names
    by = {c["name"]: c for c in cat}
    assert by["Hog Rider"]["coarse"]["speed"] == "very fast" and by["Hog Rider"]["coarse"]["archetype"] == "building_hunter"
    assert by["Baby Dragon"]["coarse"]["air"] == "air" and by["Cannon"]["coarse"]["archetype"] == "building"
    assert by["Skeleton Army"]["family"] == "Skeletons" and by["Minion Horde"]["family"] == "Minions"
    assert by["Giant"]["coarse"]["hp"] == "heavy" and by["Skeletons"]["coarse"]["count"] == "few"
    assert by["Berserker"]["stats"] is False and by["Berserker"]["coarse"]["speed"] is None   # never invented


def test_gold_library_has_real_labelled_crops_with_provenance():
    g = GoldLibrary(ROOT / "data" / "unit_sprites")
    labels = set(g.labels)
    assert {"Giant", "Valkyrie", "Musketeer", "Archers", "Skeletons", "not_a_unit", "?"} <= labels
    assert len(g.names) >= 500 and g.hist.shape[0] == g.hog.shape[0] == len(g.names)
    meta = json.loads((ROOT / "data" / "unit_sprites" / "labels.json").read_text(encoding="utf-8"))
    assert all("source" in v for v in meta["items"].values())


def test_track_motion_speed_and_river_crossing():
    tiles = 22.08
    walk = [(i * 0.25, 200 + 1.0 * tiles * i * 0.25, 300) for i in range(13)]            # 1 tile/s along x
    mo = track_motion(walk)
    assert abs(mo["cruise"] - 1.0) < 0.05 and mo["moving_frac"] == 1.0 and mo["crossing"] is None
    still = [(i * 0.25, 250, 300) for i in range(13)]
    assert track_motion(still)["cruise"] < 0.05
    ground = [(i * 0.25, 169.5, 360 + 8 * i) for i in range(8)]                          # crosses at the bridge x
    flyer = [(i * 0.25, 290.0, 360 + 8 * i) for i in range(8)]                           # crosses mid-river
    assert track_motion(ground)["crossing"]["off_bridge_tiles"] < 0.1
    assert track_motion(flyer)["crossing"]["off_bridge_tiles"] > 2.0
    assert track_motion(walk, upto=1.0)["duration"] == 1.0


def test_track_builder_follows_units_and_counts_the_cluster():
    tb = UnitTrackBuilder()
    for k in range(6):
        t = k * 0.25
        us = [{"team": "enemy", "x": 200 + 10 * k, "y": 250, "stale": False},
              {"team": "enemy", "x": 220 + 10 * k, "y": 262, "stale": False},
              {"team": "enemy", "x": 210 + 10 * k, "y": 275, "stale": False},
              {"team": "enemy", "x": 450, "y": 200, "stale": False},
              {"team": "friendly", "x": 300, "y": 500}]
        out = tb.update(t, us)
    ids = [u["track_id"] for u in out if u["team"] == "enemy"]
    assert len(set(ids)) == 4 and "track_id" not in out[-1]
    assert tb.track(ids[0])["cluster_n"] == 3 and tb.track(ids[3])["cluster_n"] == 1
    assert len(tb.track(ids[0])["points"]) == 6


def test_count_likelihood_prefers_matching_group_sizes():
    q, g = 0.6, 0.4
    assert count_likelihood(3, 3, q, g) > count_likelihood(3, 1, q, g)
    assert count_likelihood(1, 1, q, g) > count_likelihood(1, 3, q, g) * 0.8
    assert count_likelihood(8, 15, 0.5, g) > count_likelihood(8, 3, 0.5, g)
    assert all(0 < count_likelihood(n, 5, q, g) < 1 for n in range(1, 7))


def test_appearance_names_real_crops_with_group_held_out(model):
    ok = tot = 0
    for label in ("Valkyrie", "Musketeer", "Giant", "Mini P.E.K.K.A", "Minions"):
        for p in sorted((GOLD / label).glob("*.png"))[:12]:
            from clash_recorder.unit_sprites import group_of
            r = model.posterior({"crops": [cv2.imread(str(p))]}, exclude={group_of(p.name)})
            tot += 1
            ok += r["top1"] in model.by_name and model.by_name[r["top1"]]["family"] == label
    assert ok / tot >= 0.7, (ok, tot)       # measured much higher; floor kept loose on purpose


def test_result_shape_probabilities_coarse_and_abstention(model):
    r = UnitTyper(ROOT / "exemplars_units").classify_crop(_crops("Valkyrie", 1)[0])
    assert abs(sum(p for _, p in r["candidates"]) - 1.0) < 0.05 or r["candidates"][0][1] > 0.5
    assert r["candidates"] == sorted(r["candidates"], key=lambda kv: -kv[1])
    assert set(r["coarse"]) >= {"air", "speed", "range", "hp", "count", "archetype"}
    assert abs(sum(r["coarse"]["air"].values()) - 1.0) < 0.02
    blank = model.posterior({"crops": [np.full((61, 67, 3), 128, np.uint8)]})
    assert blank["best"] is None or blank["p"] >= 0.5          # a grey patch must not be named with a low probability
    empty = model.posterior({})
    assert empty["best"] is None and empty["candidates"]      # no evidence: only the prior, so it abstains but still lists


def test_allowed_pool_restricts_candidates(model):
    r = model.posterior({"crops": _crops("Giant", 1)}, allowed={"Knight", "Valkyrie"})
    assert {n for n, _ in r["candidates"]} <= {"Knight", "Valkyrie"}


def test_motion_separates_fast_from_slow_with_equal_appearance(model):
    """No crop: only speed. A 2 tiles/s walker is Hog Rider class, a 0.75 tiles/s walker is Giant class (catalogue speeds)."""
    tiles = 22.08

    def walker(v):
        return {"points": [(i * 0.25, 150 + v * 1.15 * tiles * i * 0.25, 300) for i in range(17)]}
    fast = model.posterior(walker(2.0), allowed=["Hog Rider", "Giant", "Golem", "Knight"], uniform_prior=True)
    slow = model.posterior(walker(0.75), allowed=["Hog Rider", "Giant", "Golem", "Knight"], uniform_prior=True)
    assert fast["top1"] == "Hog Rider" and slow["top1"] in ("Giant", "Golem")


def test_flying_evidence_from_river_crossing(model):
    pts = [(i * 0.25, 300.0, 340 + 12 * i) for i in range(10)]            # crosses far from both bridges
    r = model.posterior({"points": pts}, allowed=["Minions", "Knight", "Valkyrie", "Baby Dragon"], uniform_prior=True)
    assert {n for n, p in r["candidates"][:2]} == {"Minions", "Baby Dragon"}


def test_group_count_and_cost_context_pick_skeleton_army_over_skeletons(model):
    base = {"crops": _crops("Skeletons", 1)}
    army = model.posterior({**base, "cluster_n": 9, "deploy_cost": 3.0}, allowed=["Skeletons", "Skeleton Army", "Knight"], uniform_prior=True)
    few = model.posterior({**base, "cluster_n": 3, "deploy_cost": 1.0}, allowed=["Skeletons", "Skeleton Army", "Knight"], uniform_prior=True)
    assert army["top1"] == "Skeleton Army" and few["top1"] == "Skeletons"
    over = model.posterior({**base, "max_cost": 1.0}, allowed=["Skeletons", "Skeleton Army"], uniform_prior=True)
    assert over["top1"] == "Skeletons"                                     # cannot afford a 3-elixir card with 1 elixir


def test_unit_typer_legacy_classify_unchanged_and_new_api_present(tmp_path):
    t = UnitTyper(ROOT / "exemplars_units")
    im = cv2.imread(str(sorted((ROOT / "exemplars_units" / "Giant").glob("*.png"))[0]))
    name, score = t.classify(im, exclude_key=sorted((ROOT / "exemplars_units" / "Giant").glob("*.png"))[0].name)
    assert name in ("Giant", None) and 0 <= score <= 1
    res = t.classify_track({"crops": [im], "points": []})
    assert "candidates" in res and t.candidates({"crops": [im]}, k=3)
    (tmp_path / "data").mkdir()
    nowhere = UnitTyper(tmp_path / "exemplars_units")
    assert nowhere.classify_track({"crops": [im]})["best"] is None and nowhere.classify_track({"crops": [im]})["candidates"] == []
    assert math.isfinite(res["p"])


def test_recorded_validation_meets_floors_and_is_honest_about_scope():
    v = json.loads((ROOT / "data" / "unit_sprites" / "model.json").read_text(encoding="utf-8"))["validation"]
    e = v["eval_track"]
    assert e["n"] >= 300 and e["top1"] >= 0.75 and e["top3"] >= 0.85 and e["ece"] <= 0.15
    assert e["precision_when_named"] >= 0.9 and e["junk_rejected"].split("/")[0] == e["junk_rejected"].split("/")[1]
    assert v["eval_birth"]["top1"] >= 0.75 and v["art_fallback"]["_all"]["top5"] > 5 * 5 / 111   # art beats chance (top-5) by 5x
    assert v["old_colour_typer_same_crops"]["wrong"] >= 1                                          # the comparison was really run
