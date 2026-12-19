"""The real-crop unit classifier (clash_recorder/unit_svm.py) and its hook in track_typing.apply_svm."""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from clash_recorder import track_typing as tt  # noqa: E402
from clash_recorder import unit_svm as us  # noqa: E402

HAVE = (ROOT / "data" / "unit_svm" / "meta.json").exists()


def test_features_have_a_fixed_length_and_are_finite():
    rng = np.random.default_rng(0)
    a = us.features(rng.integers(0, 255, (83, 100, 3), dtype=np.uint8))
    b = us.features(rng.integers(0, 255, (60, 66, 3), dtype=np.uint8))
    assert a.shape == b.shape and np.isfinite(a).all()


CLS = ["Giant", "Knight", "Mini P.E.K.K.A", "not_a_unit", "other"]


def vec(**kw):
    """Class probabilities: the named classes get the given mass, the rest is spread evenly."""
    rest = (1.0 - sum(kw.values())) / (len(CLS) - len(kw))
    return np.asarray([kw.get(c.replace(" ", "_").replace(".", ""), rest) for c in CLS])


class Fake:
    """A classifier whose answer per 'crop' is the crop itself (a probability vector)."""
    classes = CLS
    decision: dict = {}

    def __init__(self):
        self.n = 0

    def scores(self, crop):
        self.n += 1
        return crop


OLD = {"type": "Giant", "type_p": 0.55, "candidates": [["Giant", 0.55]], "coarse": {"speed": "slow"}, "group": "slow ground", "p_not_unit": None}


def test_one_crop_needs_a_high_probability():
    assert us.decide_scores([vec(Knight=0.85)], CLS)[:2] == ("name", "Knight")
    kind, label, p, top = us.decide_scores([vec(Knight=0.7)], CLS)                 # the 2026-11-27 rule named this (>= 0.6)
    assert kind == "none" and label == "Knight" and 0.69 < p < 0.71 and top[0][0] == "Knight"
    assert us.decide_scores([], CLS)[0] == "none"


def test_several_crops_must_agree_with_the_newest_one():
    assert us.decide_scores([vec(Knight=0.7), vec(Knight=0.7)], CLS)[:2] == ("name", "Knight")      # two modest crops that agree
    # the vote still says Knight, the newest crop says Giant: an unknown card or a track id that moved to another unit
    assert us.decide_scores([vec(Knight=0.97), vec(Knight=0.97), vec(Giant=0.5, Knight=0.3)], CLS)[0] == "none"
    assert us.decide_scores([vec(Knight=0.9), vec(Knight=0.45, Giant=0.3)], CLS)[0] == "none"      # newest agrees, but below NEWEST_P
    assert us.decide_scores([vec(Knight=0.9), vec(Knight=0.45, Giant=0.3)], CLS, {"newest_p": 0.4})[0] == "name"   # thresholds from meta.json


def test_decoration_and_the_other_class_are_never_named():
    assert us.decide_scores([vec(not_a_unit=0.9)], CLS)[0] == "not_unit"
    assert us.decide_scores([vec(not_a_unit=0.6)], CLS)[0] == "none"
    assert us.decide_scores([vec(Knight=0.95), vec(not_a_unit=0.9)], CLS)[0] == "not_unit"         # the unit died: the newest crop is a silhouette
    assert us.decide_scores([vec(other=0.99)], CLS)[0] == "none"


def test_a_confident_answer_names_the_track_and_no_answer_leaves_it_unnamed():
    g = tt.apply_svm(dict(OLD), Fake(), [vec(Mini_PEKKA=0.93)])
    assert g["type"] == "Mini P.E.K.K.A" and g["type_src"] == "svm" and g["type_p"] == 0.93 and g["model_type"] == "Giant"
    assert g["coarse"] == OLD["coarse"] and g["group"] == OLD["group"]                  # the older model's coarse fields stay
    g = tt.apply_svm(dict(OLD), Fake(), [vec(Knight=0.4)])
    # the older model's name is no longer kept (measured: right 47 times, wrong 70 times, on a non-unit 50 times)
    assert g["type"] is None and g["type_src"] == "svm" and g["model_type"] == "Giant" and g["svm"][0] == "Knight"
    assert g["candidates"][0] == ["Knight", 0.4]
    g = tt.apply_svm(dict(OLD), Fake(), [vec(Knight=0.97), vec(Giant=0.5, Knight=0.3)])
    assert g["type"] is None and g["candidates"][0] == ["Knight", tt.NONE_CAND_P]      # below the planner's 0.5 bar for a candidate name
    assert tt.apply_svm(dict(OLD), Fake(), [vec(other=0.99)])["type"] is None
    g = tt.apply_svm(dict(OLD), Fake(), [vec(not_a_unit=0.95)])
    assert g["type"] is None and g["p_not_unit"] == 0.95 and g["candidates"] == []
    assert tt.apply_svm(dict(OLD), Fake(), [])["type"] == "Giant"                      # no wide crop yet: the older guess
    assert tt.apply_svm(dict(OLD), None, [vec(Knight=0.99)])["type"] == "Giant"        # no classifier on disk: the older guess
    assert tt.apply_svm(None, Fake(), [vec(Knight=0.9)])["type"] == "Knight"


def test_old_crops_do_not_vote_and_scores_are_computed_once_per_crop():
    f = Fake()
    wide = [{"t": 0.0, "im": vec(Giant=0.99), "p": None}, {"t": 5.0, "im": vec(Knight=0.9), "p": None}]
    assert tt.apply_svm(dict(OLD), f, wide)["type"] == "Knight"       # the 5 s old Giant crop is outside unit_svm.SPAN_S
    assert f.n == 1 and wide[0]["p"] is None and wide[1]["p"] is not None
    wide.append({"t": 5.4, "im": vec(Knight=0.8), "p": None})
    assert tt.apply_svm(dict(OLD), f, wide)["type"] == "Knight" and f.n == 2          # only the new crop was scored


def test_an_svm_answer_is_never_overruled_by_a_held_name():
    old = {"type": "Giant", "type_p": 0.9, "type_src": "svm"}
    assert tt._merge_guess(old, {"type": "Knight", "type_p": 0.62, "type_src": "svm"})["type"] == "Knight"
    assert tt._merge_guess(old, {"type": None, "type_p": 0.0, "type_src": "svm", "p_not_unit": 0.9})["type"] is None     # a decoration vote drops it
    g = old                                    # 2026-12-05: a refused vote is held for HOLD_VOTES votes, then the name goes
    for _ in range(tt.HOLD_VOTES + 1):
        g = tt._merge_guess(g, {"type": None, "type_p": 0.0, "type_src": "svm"})
    assert g["type"] is None


class StubTyper:
    """The older model: always answers 'Giant' (so any other published name comes from the real-crop classifier)."""
    model = object()
    examples: list = []

    def classify_track(self, track, **kw):
        return {"type": "Giant", "type_p": 0.9, "candidates": [("Giant", 0.9)], "coarse": {}, "group": None, "p_not_unit": 0.0}


class SwitchSvm:
    classes = CLS
    decision: dict = {}

    def __init__(self):
        self.now = vec(Knight=0.99)

    def scores(self, crop):
        return self.now


def test_the_classifier_votes_again_between_the_older_models_calls():
    from clash_recorder.analyze import load_config
    cfg = load_config(ROOT / "config.json")
    img = np.random.default_rng(0).integers(0, 255, (868, 524, 3), dtype=np.uint8)
    typer = tt.TrackTyper(StubTyper(), threaded=False)
    typer.svm = svm = SwitchSvm()
    unit = {"team": "enemy", "x": 250.0, "y": 300.0, "hp": 1.0}
    seen = {}
    for i in range(49):                                   # 0 .. 2.4 s at 20 fps; the older model is called at 0, 0.4 and 1.2 s (next: 2.5 s)
        t = i / 20
        if t >= 1.3:
            svm.now = vec(Mini_PEKKA=0.99)                # the track id moved to another unit after the last call
        u = dict(unit)
        typer.update(t, [u], img, cfg, [])
        seen[round(t, 2)] = typer.public(u, t).get("type")
    assert typer.calls == 3
    assert seen[1.25] == "Knight"
    assert seen[1.6] is None                               # the first crop of the new unit disagrees with the vote: no name
    assert seen[2.4] == "Mini P.E.K.K.A" and typer.svm_calls >= 3          # before this change: 'Knight' until the 2.5 s call
    key = ("enemy", 1)
    assert len(typer.state[key]["wide"]) == tt.SVM_CROPS and all(e["p"] is not None for e in typer.state[key]["wide"][:-1])


@pytest.mark.skipif(not HAVE, reason="no trained model on disk")
def test_the_saved_model_loads_and_reports_its_validation():
    import json
    m = us.UnitSVM(ROOT)
    meta = json.loads((ROOT / "data" / "unit_svm" / "meta.json").read_text(encoding="utf-8"))
    assert "Mini P.E.K.K.A" in m.classes and "not_a_unit" in m.classes
    assert meta["validation"]["accuracy"] >= 0.8 and meta["n_labels"] >= 4000
    label, p, top = m.predict(np.zeros((83, 100, 3), np.uint8))
    assert label in m.classes and 0.0 <= p <= 1.0 and len(top) == 3
    kind, label2, p2, _ = m.decide([np.zeros((83, 100, 3), np.uint8)] * 2)
    assert kind in ("name", "not_unit", "none") and label2 == label


@pytest.mark.skipif(not HAVE, reason="no trained model on disk")
def test_one_crop_costs_about_a_millisecond():
    import time
    m = us.UnitSVM(ROOT)
    crop = np.random.default_rng(0).integers(0, 255, (83, 100, 3), dtype=np.uint8)
    m.scores(crop)
    t0 = time.perf_counter()
    for _ in range(50):
        m.scores(crop)
    # 2026-12-03 (features v2): about 1 ms. 2026-12-18 (features v3, 13,609 values): 5-7 ms, of which features 2.5 ms and the rest the two
    # models reading 20 MB of weights that the feature step pushed out of the cache. The bound only catches a gross slowdown.
    assert (time.perf_counter() - t0) / 50 < 0.015


def test_seen_cards_prior():
    """2026-12-18: cards the opponent was already seen playing are boosted among the troop classes; decoration keeps its probability."""
    cls = ["Giant", "Knight"] + [f"Card{i}" for i in range(24)] + ["not_a_unit", "other"]

    class Many(Fake):
        classes = cls

    def v(**kw):
        a = np.full(len(cls), (1.0 - sum(kw.values())) / (len(cls) - len(kw)))
        for k, x in kw.items():
            a[cls.index(k)] = x
        return a

    assert us.seen_boost([], cls) is None and us.seen_boost(["not_a_unit", "No Such Card"], cls) is None
    assert us.seen_boost(["Knight"], CLS)[CLS.index("Knight")] == 0.0          # fewer troop classes than a deck holds: no information
    b = us.seen_boost(["Knight"], cls)
    assert abs(b[cls.index("Knight")] - 1.5 * np.log(25 / 7)) < 1e-9 and b[cls.index("Giant")] == 0 and b[cls.index("not_a_unit")] == 0
    assert us.seen_boost(cls[:7], cls)[0] == us.SEEN_CAP
    s = v(Knight=0.4, Giant=0.45, not_a_unit=0.1)
    q = us.with_prior(s, cls, b)
    assert abs(q.sum() - s.sum()) < 1e-9 and abs(q[cls.index("not_a_unit")] - 0.1) < 1e-9
    assert q[cls.index("Knight")] > q[cls.index("Giant")]
    assert (us.with_prior(s, cls, None) == s).all()
    assert tt.apply_svm(dict(OLD), Many(), [v(Knight=0.4, Giant=0.45)])["type"] is None
    assert tt.apply_svm(dict(OLD), Many(), [v(Knight=0.4, Giant=0.45)], ["Knight"])["type"] == "Knight"
    assert tt.apply_svm(dict(OLD), Many(), [v(not_a_unit=0.95, Knight=0.03)], ["Knight"])["type"] is None
