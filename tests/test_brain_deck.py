import json
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import brain_deck as BD  # noqa: E402


def _write_match(root, pile, i, ours, opp):
    d = root / pile / f"run_m{i}"
    d.mkdir(parents=True)
    (d / "summary.json").write_text(json.dumps({"name": d.name, "result": pile, "wall_start": i,
                                                "cards_played": {c: 1 for c in ours}}), encoding="utf-8")
    with open(d / "events.jsonl", "w", encoding="utf-8") as f:
        for c in opp:
            f.write(json.dumps({"type": "enemy_deploy", "card": c}) + "\n")
        f.write(json.dumps({"type": "enemy_deploy", "card": None}) + "\n")


def test_load_matches_and_pairs(tmp_path):
    _write_match(tmp_path, "win", 1, ["Knight", "Arrows"], ["Giant", "Musketeer"])
    _write_match(tmp_path, "loss", 2, ["Knight"], ["Barbarians"])
    _write_match(tmp_path, "loss", 3, ["Knight"], [])          # no opponent cards -> skipped
    ms = BD.load_matches(tmp_path)
    assert [m["result"] for m in ms] == [1.0, 0.0]
    A, B, y = BD.pairs(ms)
    assert A.shape == (4, BD.N_Z) and list(y) == [1.0, 0.0, 0.0, 1.0]
    assert np.allclose(A[0], B[1]) and np.allclose(A[1], B[0])


def test_masked_deck_z_handles_partial_decks():
    assert np.allclose(BD.deck_z([]), 0)
    z1, z3 = BD.deck_z(["Giant"]), BD.deck_z(["Giant", "Giant", None])
    assert np.allclose(z1, z3)


def test_model_is_antisymmetric_and_learns():
    rng = np.random.default_rng(0)
    zA, zB = rng.normal(size=(200, BD.N_Z)), rng.normal(size=(200, BD.N_Z))
    true = np.zeros(BD.N_Z); true[0] = 2.0
    y = (rng.random(200) < 1 / (1 + np.exp(-(zA - zB) @ true))).astype(float)
    P = BD.fit(np.vstack([zA, zB]), np.vstack([zB, zA]), np.concatenate([y, 1 - y]), steps=400, l2=0.1, l2_m=0.1)
    p_ab, p_ba = BD.predict(P, zA[:5], zB[:5]), BD.predict(P, zB[:5], zA[:5])
    assert np.allclose(p_ab + p_ba, 1.0)
    assert P["w"][0] > 0.5 and abs(P["w"][0]) == np.abs(P["w"]).max()


def test_legality():
    assert BD.legal(BD.CURRENT_DECK)
    no_spell = [c for c in BD.CURRENT_DECK if c != "Arrows"] + ["Archers"]
    assert not BD.legal(no_spell)
    no_wc = [c for c in BD.CURRENT_DECK if c != "Battle Ram"] + ["Archers"]
    assert not BD.legal(no_wc)
    assert not BD.legal(BD.CURRENT_DECK[:7])
    assert not BD.legal(BD.CURRENT_DECK, 4.5, 6.0)


def test_level_logit():
    assert BD.level_logit(["Knight"], None) == 0.0
    lv = {"Knight": 6, "Arrows": 2, "Giant": 4}
    assert BD.level_logit(["Knight"], lv) > 0 > BD.level_logit(["Arrows"], lv)
    assert BD.level_logit(["Wizard"], lv) == 0.0                 # unknown level = neutral


@pytest.mark.skipif(not BD.MODEL_PATH.exists(), reason="run tools/train_brain_deck.py first")
def test_saved_model_scores_and_search():
    b = BD.DeckBrain()
    s = b.score(BD.CURRENT_DECK)
    assert 0 < s["lo"] <= s["win"] <= s["hi"] < 1 or 0 < s["lo"] <= s["hi"] < 1
    pool = ["Knight", "P.E.K.K.A", "Cannon", "Valkyrie", "Mini P.E.K.K.A", "Skeleton Dragons", "Arrows",
            "Battle Ram", "Musketeer", "Fireball"]
    top = b.search(pool, top=3, cost_range=(0, 99))
    assert 1 <= len(top) <= 3 and all(BD.legal(r["deck"]) for r in top)
    assert top[0]["win"] >= top[-1]["win"]
