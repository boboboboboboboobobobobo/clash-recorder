"""Offline tests for clash_recorder.cardart (card-art library matcher) using crops saved from REAL draft/collection frames
(tests/fixtures/cardart/, taken from data/screens_draft and data/screens_deck on 2026-11-26)."""
import json
from pathlib import Path

import cv2
import numpy as np
import pytest

from clash_recorder import cardart, draft, draftflow as df

ROOT = Path(__file__).resolve().parents[1]
FIX = ROOT / "tests" / "fixtures" / "cardart"
CFG = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))

# file -> (card, elixir cost printed in the drop or None)
TRUTH = {
    "freeze": ("Freeze", 4), "rocket": ("Rocket", 6), "lightning": ("Lightning", 6), "fireball": ("Fireball", 4),
    "valkyrie": ("Valkyrie", 4), "knight": ("Knight", 3), "arrows": ("Arrows", 3), "goblin_curse": ("Goblin Curse", 2),
    "tornado": ("Tornado", 3), "elite_barbarians": ("Elite Barbarians", 6), "tesla": ("Tesla", 4), "void": ("Void", 5),
    "opp0": ("Earthquake", 3), "opp1": ("Poison", 4), "opp2": ("Lightning", 6),
    "coll_giant": ("Giant", 5), "coll_spear": ("Spear Goblins", 2),
}


@pytest.fixture(scope="module")
def ca():
    return cardart.CardArt()


def img(name):
    im = cv2.imread(str(FIX / f"{name}.png"))
    assert im is not None, name
    return im


def test_library_manifest_complete():
    doc = json.loads((cardart.ART_DIR / "manifest.json").read_text(encoding="utf-8"))
    assert doc["count"] >= 120 and len(doc["cards"]) == doc["count"]
    assert doc["total_bytes"] < 25 * 1024 * 1024
    for c in doc["cards"]:
        assert (cardart.ART_DIR / c["file"]).exists() and c["file"].endswith(".png")
    names = {c["name"] for c in doc["cards"]}
    for n in ("Goblin Curse", "Tornado", "Arrows", "Void", "Vines", "Goblin Demolisher", "Rocket", "Fireball", "Freeze"):
        assert n in names


@pytest.mark.parametrize("key", sorted(TRUTH))
def test_identifies_real_crops(ca, key):
    want, cost = TRUTH[key]
    name, score, margin = ca.identify(img(key))
    assert name == want, (key, name, score, margin)
    assert score >= 0.9 and margin >= 0.15
    assert ca.read_cost(img(key))[0] in (cost, None)


def test_elixir_digit_reads_agree_with_the_drop(ca):
    reads = {k: ca.read_cost(img(k))[0] for k in TRUTH}
    right = [k for k, v in reads.items() if v == TRUTH[k][1]]
    wrong = [k for k, v in reads.items() if v is not None and v != TRUTH[k][1]]
    assert not wrong
    assert len(right) >= 12


def test_refuses_non_cards(ca):
    assert ca.identify(img("junk"))[0] is None          # transition frame: arena background, no card
    assert ca.identify(img("arena"))[0] is None
    rng = np.random.RandomState(3)
    noise = cv2.resize(rng.randint(0, 255, (30, 26, 3)).astype(np.uint8), (131, 148), interpolation=cv2.INTER_CUBIC)
    assert ca.identify(noise)[0] is None
    assert ca.identify(np.zeros((0, 0, 3), np.uint8)) == (None, 0.0, 0.0)
    assert ca.identify(np.zeros((10, 10, 3), np.uint8))[0] is None


def test_cost_filter_is_soft(ca):
    # a wrong forced cost lowers the score but cannot turn a 0.97 match into another card
    r = ca.rank(img("arrows"), cost=6)
    assert r[0][0] == "Arrows" or r[0][1] < 0.9


def test_real_pick_frame_with_card_matcher_and_no_exemplars(tmp_path):
    frame = cv2.imread(str(ROOT / "data" / "screens_draft" / "frames" / "20261126-190107_005_unknown.png"))
    if frame is None:
        pytest.skip("saved real frame missing")
    boxes = df.find_offers(frame, CFG)
    assert boxes is not None
    m = df.CardMatcher(tmp_path / "no_exemplars")
    got = [m.identify(df.crop(frame, b))[0] for b in boxes]
    assert got == ["Rocket", "Fireball", "Freeze"]
    assert df.CardMatcher(tmp_path / "no_exemplars", use_cardart=False).identify(df.crop(frame, boxes[0])) == (None, 0.0)


def test_exemplars_win_over_the_library(tmp_path):
    d = tmp_path / "cards"
    d.mkdir()
    cv2.imwrite(str(d / "Totally Different Name.png"), img("knight"))
    m = df.CardMatcher(d)
    assert m.identify(img("knight"))[0] == "Totally Different Name"
    assert m.identify(img("arrows"))[0] == "Arrows"          # exemplars cannot name it: the art library does


@pytest.fixture
def restore_draft_doc():
    """load_draft_extra mutates draft.load()'s cached document: put it back so other test modules see draft.json as written."""
    doc = draft.load()
    extra, excluded = dict(doc["_extra"]), set(doc["_excluded"])
    yield
    doc["_extra"].clear()
    doc["_extra"].update(extra)
    doc["_excluded"].clear()
    doc["_excluded"].update(excluded)


def test_every_library_card_is_known_to_choose_pick(restore_draft_doc):
    df.load_draft_extra()
    doc = draft.load()
    ca = cardart.CardArt()
    unknown = []
    for n in ca.names:
        i = draft.info(n, doc)
        if not i["known"] and n not in json.loads(df.DRAFT_EXTRA_PATH.read_text(encoding="utf-8"))["cards"]:
            unknown.append(n)
    assert not unknown
    names = ca.names
    for k in range(0, len(names) - 2, 3):
        r = draft.choose_pick(names[k:k + 3], picked=[])
        assert r["pick"] in names[k:k + 3]
    assert draft.info("Goblin Curse", doc)["cost"] == 2
    assert draft.info("Void", doc)["cost"] == 5                # read in game; draft.json's assumed 3 is overridden


# ---------------------------------------------------------------- 2026-12-04: the game's current Bandit picture (alt_files)
def test_bandit_current_art_is_named_from_a_crop_it_was_not_built_from():
    """data/card_art/bandit.png shows an older picture (black hood); both saved draft crops of the 2026 Bandit scored 0.49 and stayed unnamed.
    bandit-game2026.png was rebuilt from bandit_2026_source.png (tools/build_alt_art.py); the other crop is the held-out check."""
    ca = cardart.CardArt(draftable_only=False)
    assert ca.names.count("Bandit") == 2
    name, score, margin = ca.identify(cv2.imread(str(FIX / "bandit_2026_heldout.png")))
    assert name == "Bandit" and score >= 0.9 and margin >= 0.3, (name, score, margin)
    names = [n for n, _ in ca.rank(cv2.imread(str(FIX / "bandit_2026_heldout.png")))]
    assert len(names) == len(set(names))                 # a card with two pictures is ranked once


def test_alt_art_rebuild_matches_the_library_window():
    """tools/build_alt_art.rebuild puts a draft crop back into the library frame: a known card rebuilt from its crop still matches its crop."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("build_alt_art", ROOT / "tools" / "build_alt_art.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    out = mod.rebuild(cv2.imread(str(FIX / "bandit_2026_source.png")))
    assert out.shape == (180, 150, 3)
    lib = cv2.imread(str(cardart.ART_DIR / "bandit-game2026.png"))
    assert lib is not None and float(np.abs(out.astype(int) - lib.astype(int)).mean()) < 2.0
