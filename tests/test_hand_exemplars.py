"""Hand reader: the Goblin Cage (cost 4, a goblin behind cage bars) is named; greyed look; leave-one-out figures hold."""
from pathlib import Path

import cv2
import numpy as np

from clash_recorder.analyze import load_config
from clash_recorder.fastident import FastIdentifier
from clash_recorder.identify import Identifier

ROOT = Path(__file__).resolve().parent.parent
CFG = load_config(ROOT / "config.json")
IDENT = Identifier(ROOT / "exemplars", CFG["slot_inner_margin"])
FAST = FastIdentifier(IDENT)
CAGE = sorted((ROOT / "exemplars" / "Goblin Cage").glob("live*.png"))


def test_goblin_cage_crops_are_named_and_not_taken_for_spear_goblins():
    assert len(CAGE) >= 3                      # real hand crops from state/unknown_cards (run 20261126-172930)
    for f in CAGE:
        im = cv2.imread(str(f))
        assert IDENT.identify(im)[0] == "Goblin Cage"
        assert FAST.identify(im)[0] == "Goblin Cage"
        top = IDENT.rank(im, 2)
        assert top[0][0] == "Goblin Cage" and top[1][1] < top[0][1] - 0.05


def test_cage_without_its_own_exemplar_is_not_confused_with_a_named_card():
    """Both green cards share colours; the cost badge (4 vs 2) must keep Spear Goblins and the Cage apart."""
    f = CAGE[0]
    others = [e for e in IDENT.examples if e.name != "Goblin Cage"]
    sub = Identifier(Path("/nonexistent"), CFG["slot_inner_margin"])
    sub.examples = others
    name, _ = sub.identify(cv2.imread(str(f)))
    assert name != "Spear Goblins"


def test_a_greyed_out_cage_is_named_too():
    im = cv2.imread(str(CAGE[0]))
    g = np.clip(cv2.cvtColor(im, cv2.COLOR_BGR2GRAY).astype(np.float32) * 0.88 + 70, 0, 255).astype(np.uint8)
    # a slightly different grey from the stored synthetic one (offset), as the sweeping sheen would give
    g = np.clip(g.astype(np.int16) + 6, 0, 255).astype(np.uint8)
    assert IDENT.identify(cv2.cvtColor(g, cv2.COLOR_GRAY2BGR))[0] == "Goblin Cage"


def test_every_hand_card_of_the_deck_has_exemplars():
    have = {p.name for p in (ROOT / "exemplars").iterdir() if p.is_dir() and any(p.glob("*.png"))}
    assert {"Giant", "Mini P.E.K.K.A", "Musketeer", "Knight", "Archers", "Arrows", "Minions", "Spear Goblins",
            "Skeletons", "Fireball", "Goblin Cage"} <= have


def test_session_leave_one_out_stays_high_for_the_well_covered_cards():
    """Every exemplar of a recording session removed, then identified, over the classes with >= 15 examples.
    2026-12-04: the exemplar path now needs a score of 0.8 (at 0.6 it gave cards it had no exemplar of another card's name), so on its own it
    names fewer crops; what it leaves unnamed goes to the art matcher, as in analyze_window_image. The contract is: the exemplar path is never
    wrong and still names most crops, and exemplar + art fallback names >= 0.95."""
    import re
    from clash_recorder import handart
    art = handart.shared_hand_art()
    ex = [e for e in IDENT.examples if not e.key.startswith("synth_") and not e.name.startswith("_")]
    ok = wrong = both = n = 0
    for e in ex:
        if sum(1 for x in ex if x.name == e.name) < 15 or e.key.startswith("auto_"):
            continue          # round 9: the live recorder adds auto_* crops (greyed, sheened); they are references, not the held-out queries
        sess = re.match(r"([a-z]+\d*)_", e.key)
        sess = sess.group(1) if sess else ""
        sub = Identifier(Path("/nonexistent"), CFG["slot_inner_margin"])
        sub.examples = [x for x in ex if not x.key.startswith(sess + "_")]
        im = cv2.imread(str(ROOT / "exemplars" / e.name / e.key))
        got = sub.identify(im)[0]
        n += 1
        ok += got == e.name
        wrong += got is not None and got != e.name
        both += (got if got is not None else art.identify(im)[0]) == e.name
    assert n >= 100 and wrong == 0 and ok >= 0.7 * n and both >= 0.95 * n, (ok, wrong, both, n)
