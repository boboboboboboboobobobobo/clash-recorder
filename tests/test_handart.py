"""Hand reader from the card-art library: any card is named, greyed too, the Next card, caching, self-learning."""
import json
import time
from pathlib import Path

import cv2
import numpy as np
import pytest

from clash_recorder import handart as H
from clash_recorder.analyze import SlotCache, analyze_window_image, load_config
from clash_recorder.identify import Identifier
from clash_recorder.tracker import HandTracker, SlotObs

ROOT = Path(__file__).resolve().parent.parent
FIX = ROOT / "tests" / "fixtures" / "handart"
CFG = load_config(ROOT / "config.json")
LABELS = json.loads((FIX / "labels.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def art():
    return H.shared_hand_art()


def _files(kind):
    return sorted(fn for fn, m in LABELS.items() if m["kind"] == kind)


@pytest.mark.parametrize("fn", _files("hand") + _files("strip"))
def test_names_cards_outside_the_exemplar_set(art, fn):
    name, score, margin, _cost = art.identify(cv2.imread(str(FIX / fn)))
    assert name == LABELS[fn]["card"], (fn, name, score, margin)
    assert score >= 0.85 and margin >= 0.10


@pytest.mark.parametrize("fn", _files("next"))
def test_names_the_next_card(art, fn):
    assert art.identify_next_crop(cv2.imread(str(FIX / fn)))[0] == LABELS[fn]["card"]


def test_next_card_refuses_a_picture_without_a_card(art):
    assert art.identify_next(np.full((1200, 730, 3), (160, 90, 40), np.uint8))[0] is None


def test_all_exemplars_never_named_wrong_and_most_named(art):
    ok = wrong = n = 0
    for f in sorted((ROOT / "exemplars").glob("*/*.png")):
        if f.parent.name.startswith("_") or f.name.startswith("synth_"):
            continue
        got = art.identify(cv2.imread(str(f)))[0]
        n += 1
        ok += got == f.parent.name
        wrong += got not in (None, f.parent.name)
    assert wrong == 0 and ok >= 0.8 * n, (ok, wrong, n)


def test_a_greyed_card_is_named_and_its_cost_read(art):
    f = FIX / "hand_3e3c5cdcd8d97370.png"                   # Witch, cost 5
    im = cv2.imread(str(f))
    g = np.clip(cv2.cvtColor(im, cv2.COLOR_BGR2GRAY).astype(np.float32) * 0.88 + 70, 0, 255).astype(np.uint8)
    name, score, _m, _c = art.identify(cv2.cvtColor(g, cv2.COLOR_GRAY2BGR))
    assert name == "Witch" and score >= 0.6


def test_real_greyed_exemplars_read_their_cost(art):
    ok = n = 0
    for f in sorted((ROOT / "exemplars" / "Knight").glob("live*.png")):
        im = cv2.imread(str(f))
        if H.art_saturation(im) < H.GREY_SAT:
            c, conf = art.read_cost(im)
            n += c is not None
            ok += c == 3
    assert n >= 3 and ok == n


def test_cost_of(art):
    assert art.cost_of("Witch") == 5 and art.cost_of("No Such Card") is None


def test_identify_cost_per_crop_is_low(art):
    im = cv2.imread(str(FIX / "hand_3c3cac64ced678d2.png"))
    art.identify(im)
    t = time.perf_counter()
    for _ in range(10):
        art.identify(im)
    assert (time.perf_counter() - t) / 10 < 0.05           # about 6 ms measured; the 0.26 s cardart search would fail this


def _frame_hand(names_to_paste):
    """A standard battle frame (fixture) whose four hand slots show the given crops (None keeps the fixture's card)."""
    im = cv2.imread(str(ROOT / "tests" / "fixtures" / "elixir5_full_hand.png"))
    from clash_recorder import vision as v
    size = (im.shape[1], im.shape[0])
    for i, c in enumerate(names_to_paste):
        if c is None:
            continue
        x0, y0, x1, y1 = v.scale_box(tuple(CFG["slots"][i]), tuple(CFG["ref_size"]), size)
        im[y0:y1, x0:x1] = cv2.resize(c, (x1 - x0, y1 - y0))
    return im


def test_analyze_names_unknown_cards_and_gives_costs():
    crops = [cv2.imread(str(FIX / "hand_3c3cac64ced678d2.png")), cv2.imread(str(FIX / "hand_3e3c5cdcd8d97370.png")),
             cv2.imread(str(FIX / "hand_8c03050c4ced6e33.png")), cv2.imread(str(FIX / "hand_9a53484b643e0c97.png"))]
    im = _frame_hand(crops)
    empty_ident = Identifier(Path("/nonexistent"), CFG["slot_inner_margin"])
    namer = H.HandNamer(H.shared_hand_art(), 4, threaded=False)
    cache = SlotCache(4)
    r = analyze_window_image(im, CFG, empty_ident, slot_cache=cache, hand_namer=namer)
    assert [s.name for s in r.slots] == ["Valkyrie", "Witch", "Skeleton Barrel", "Freeze"]
    assert [s.cost for s in r.slots] == [4, 5, 3, 4]
    n0 = namer.stats["jobs"]
    analyze_window_image(im.copy(), CFG, empty_ident, slot_cache=cache, hand_namer=namer)
    assert namer.stats["jobs"] == n0                       # same pictures: reused, no new match


def test_threaded_namer_answers_later_and_caches():
    art = H.shared_hand_art()
    namer = H.HandNamer(art, 4, threaded=True)
    crop = cv2.imread(str(FIX / "hand_3e3c5cdcd8d97370.png"))
    first = namer.name_for(0, crop)
    assert first == (None, None) or first[0] == "Witch"
    for _ in range(100):
        if namer.res[0].done:
            break
        time.sleep(0.02)
    assert namer.name_for(0, crop) == ("Witch", 5)
    jobs = namer.stats["jobs"]
    namer.name_for(0, crop)
    assert namer.stats["jobs"] == jobs
    namer.close()


def test_self_learning_saves_capped_distinct_crops_and_hands_them_over(tmp_path):
    namer = H.HandNamer(H.shared_hand_art(), 4, threaded=False, learn_dir=tmp_path, log_path=tmp_path / "log.jsonl")
    crop = cv2.imread(str(FIX / "hand_3e3c5cdcd8d97370.png"))
    namer.name_for(0, crop)
    saved = list((tmp_path / "Witch").glob("auto_*.png"))
    assert len(saved) == 1
    got = namer.drain_learned()
    assert got and got[0][0] == "Witch" and namer.drain_learned() == []
    assert (tmp_path / "log.jsonl").exists()
    # the same look again is not saved twice
    namer.reset()
    namer.name_for(1, crop)
    assert len(list((tmp_path / "Witch").glob("auto_*.png"))) == 1
    # a refused crop (pure noise) saves nothing
    rng = np.random.default_rng(1)
    namer.name_for(2, rng.integers(0, 255, crop.shape, dtype=np.uint8))
    assert not any(p.name != "Witch" for p in tmp_path.iterdir() if p.is_dir())


def test_learned_crop_joins_the_exemplar_identifier(tmp_path):
    ident = Identifier(Path("/nonexistent"), CFG["slot_inner_margin"])
    crop = cv2.imread(str(FIX / "hand_3e3c5cdcd8d97370.png"))
    assert ident.identify(crop)[0] is None
    ident.add_example("Witch", "auto_x.png", crop)
    assert ident.identify(crop)[0] == "Witch"


def test_tracker_carries_cost_and_adopts_a_late_name():
    tr = HandTracker(1, stable_frames=2)
    tr.update(0.0, [SlotObs(False, 0x1, None, None)], 5)
    tr.update(0.1, [SlotObs(False, 0x1, None, None)], 5)
    tr.update(0.2, [SlotObs(False, 0x1, "Witch", 5)], 5)
    h = tr.hand()[0]
    assert h.name == "Witch" and h.cost == 5
    tr2 = HandTracker(1, stable_frames=2)
    for t in (0.0, 0.1, 0.2):
        tr2.update(t, [SlotObs(False, 0x1, None, 4 if t > 0.05 else None)], 5)
    assert tr2.hand()[0].name is None and tr2.hand()[0].cost == 4


# ---------------------------------------------------------------- 2026-12-04 card recognition
@pytest.mark.parametrize("fn", ["offgrey_archers_1.png", "offgrey_archers_2.png", "offgrey_minipekka_1.png", "offgrey_minipekka_2.png"])
def test_off_centre_greyed_card_is_not_named_mirror(art, fn):
    """Greyed Archers / Mini P.E.K.K.A cut off-centre were named Mirror (0.71-0.74) and saved as Mirror exemplars by the self-learning."""
    name, score, _margin, _cost = art.identify(cv2.imread(str(FIX / fn)))
    assert name is None, (fn, name, score)


def test_goblin_hut_survives_the_cost_check(art):
    """The library said 5 elixir (2023 data), the game prints 4: a coloured Goblin Hut lost 0.25 of its score and the cost check dropped its name."""
    from clash_recorder.analyze import cost_checked, read_drop_cost
    im = cv2.imread(str(FIX / "hand_goblin_hut_coloured.png"))
    assert art.cost_of("Goblin Hut") == 4
    name, score, margin, _cost = art.identify(im)
    assert name == "Goblin Hut" and score >= 0.9 and margin >= 0.3, (name, score, margin)
    assert read_drop_cost(art, im) == 4
    assert cost_checked(art, name, read_drop_cost(art, im)) == "Goblin Hut"


@pytest.mark.parametrize("fn,card", [("newcard_hog_rider_grey.png", "Hog Rider"), ("newcard_electro_wizard.png", "Electro Wizard"),
                                     ("newcard_battle_ram.png", "Battle Ram")])
def test_exemplar_path_does_not_name_a_card_it_has_no_exemplar_of(art, fn, card):
    """With min_score 0.6 these were named Mini P.E.K.K.A (same cost digit, art score 0.61-0.77) and the art matcher was never asked."""
    from clash_recorder.fastident import FastIdentifier
    if not (ROOT / "exemplars").exists():
        pytest.skip("no exemplars folder")
    im = cv2.imread(str(FIX / fn))
    ident = Identifier(ROOT / "exemplars", CFG["slot_inner_margin"])
    assert ident.min_score >= 0.8
    ident.examples = [e for e in ident.examples if e.name != card]
    assert ident.identify(im)[0] is None
    assert FastIdentifier(ident).identify(im)[0] is None
    assert art.identify(im)[0] == card


def test_no_exemplar_folder_holds_another_cards_crops(art):
    """Every self-learned exemplar (auto_*.png) must be a crop the art matcher still gives the folder's name, or no name: never another card."""
    bad = []
    for f in sorted((ROOT / "exemplars").glob("*/auto_*.png")):
        name = art.identify(cv2.imread(str(f)))[0]
        if name is not None and name != f.parent.name:
            bad.append((f.parent.name, f.name, name))
    assert not bad, bad
