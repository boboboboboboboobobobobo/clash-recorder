"""tools/train_unit_svm.py: the low-memory training path (float16 rows, in-place standardisation) and the label merges."""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import train_unit_svm as T  # noqa: E402


def test_standardise_in_place_matches_float64():
    rng = np.random.default_rng(0)
    X64 = rng.normal(3.0, 2.0, (500, 7))
    X = X64.astype(np.float16)
    mean, std = T.standardise(X, chunk=128)
    ref = X64.astype(np.float16).astype(np.float64)
    assert np.allclose(mean, ref.mean(axis=0), atol=1e-3)
    assert np.allclose(std, ref.std(axis=0) + 1e-3, atol=1e-3)
    assert X.dtype == np.float16 and abs(float(X.astype(np.float64).mean())) < 1e-2


def test_trainers_accept_float16_rows():
    rng = np.random.default_rng(1)
    y = np.repeat(np.arange(3), 1000)
    X = rng.normal(0, 1, (3000, 10))
    X[np.arange(3000), y] += 4.0                     # each class has its own direction
    X = X.astype(np.float16)
    Wm, b = T.softmax_train(X, y, 3, 1e-3, 10)
    P = T.mlp_train(X, y, 3, hid=16, epochs=10)
    p = T.both(X.astype(np.float32), Wm, b, P)
    assert (p.argmax(axis=1) == y).mean() > 0.9


def test_goblin_giant_label_is_the_brawler():
    assert T.MERGE["Goblin Giant"] == "Goblin Brawler"


def test_override_label_file_wins_over_label_sheets(tmp_path, monkeypatch):
    import json
    (tmp_path / "data" / "audit").mkdir(parents=True)
    (tmp_path / "state" / "label_sheets").mkdir(parents=True)
    (tmp_path / "data" / "audit" / "unit_labels_1.json").write_text(json.dumps({"labels": {"a.png": "Knight", "b.png": "Giant"}}))
    (tmp_path / "data" / "audit" / "unit_labels_2.json").write_text(json.dumps({"override": True, "labels": {"c.png": "Inferno Tower"}}))
    (tmp_path / "state" / "label_sheets" / "index.json").write_text(json.dumps({"s1": ["b.png", "c.png"]}))
    (tmp_path / "state" / "label_sheets" / "labels_part1.json").write_text(json.dumps({"s1": ["Valkyrie", "Tesla"]}))
    monkeypatch.setattr(T, "ROOT", tmp_path)
    assert T.load_labels() == {"a.png": "Knight", "b.png": "Valkyrie", "c.png": "Inferno Tower"}


def test_friendly_labels_read_sidecars(tmp_path, monkeypatch):
    import json
    d = tmp_path / "state" / "unit_crops_friendly"
    d.mkdir(parents=True)
    (d / "r_m1_t00100_f1.png").write_bytes(b"x")
    (d / "r_m1_t00100_f1.json").write_text(json.dumps({"label": "Minion Horde"}), encoding="utf-8")
    (d / "r_m1_t00200_f2.json").write_text(json.dumps({"label": "Knight"}), encoding="utf-8")     # no picture: skipped
    monkeypatch.setattr(T, "ROOT", tmp_path)
    lab = T.friendly_labels()
    assert lab == {T.FRIENDLY_PREFIX + "r_m1_t00100_f1.png": "Minions"}
    assert T.crop_path(next(iter(lab))) == d / "r_m1_t00100_f1.png"
