"""Accuracy of the whole hand-card path (exemplar Identifier -> printed-cost check -> card-art matcher) on labelled hand crops.

    python tools/hand_eval_labelled.py                      # the code as it is
    python tools/hand_eval_labelled.py --ex-min-score 0.6   # the exemplar threshold used until 2026-12-04
    python tools/hand_eval_labelled.py --coverage           # only the coverage table (library against data/cards_all.json)

Sets (right = named as the label, WRONG = named as another card, refused = no name):
  unknown card / junk / off : the 264 slot crops of state/unknown_cards, labelled by eye in data/audit/hand_labels_20261204.json
                              (216 one clear card, 30 not a card = must be refused, 18 one card cut off-centre). The exemplars include
                              self-learned crops of the same matches, so 'right' of the pipeline is optimistic here; 'WRONG' is not.
  session   : every crop of exemplars/ with its whole recording session removed from the exemplars (file prefix live3_, auto_, ...).
  new card  : every crop of exemplars/ with ALL exemplars of its own card removed: the first time a card is seen in the hand.
For each set: `art` = handart.HandArt alone, `exemplar` = identify.Identifier alone (after the cost check), `pipeline` = what
analyze_window_image publishes (exemplar name, dropped when the printed cost contradicts it, else the art matcher's name, same check).
The labels of exemplars/auto_* are the art matcher's own (checked by eye 2026-12-04: 4 wrong, removed), so `art` on them is circular.
"""
from __future__ import annotations

import argparse
import collections
import json
import re
import sys
from pathlib import Path

import cv2

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from clash_recorder import analyze as A           # noqa: E402
from clash_recorder import handart as H           # noqa: E402
from clash_recorder import identify as ident      # noqa: E402

LABELS = ROOT / "data" / "audit" / "hand_labels_20261204.json"


def coverage() -> dict:
    """Library (data/card_art/manifest.json) against the card list (data/cards_all.json)."""
    man = json.loads((ROOT / "data" / "card_art" / "manifest.json").read_text(encoding="utf-8"))["cards"]
    allc = [c["name"] for c in json.loads((ROOT / "data" / "cards_all.json").read_text(encoding="utf-8"))["cards"]]
    playable = [c["name"] for c in man if c.get("playable", True)]
    ex = sorted(d.name for d in (ROOT / "exemplars").iterdir() if d.is_dir() and not d.name.startswith("_")) if (ROOT / "exemplars").exists() else []
    return {"cards_all": len(allc), "library_files": len(man), "library_matchable": len(playable),
            "cards_all_matchable": sum(1 for n in allc if n in playable),
            "cards_all_missing": [n for n in allc if n not in playable],
            "library_only (newer than cards_all)": [n for n in playable if n not in allc],
            "library_not_matched (tower troops, event art)": [c["name"] for c in man if not c.get("playable", True)],
            "no_fixed_cost": [c["name"] for c in man if c.get("playable", True) and c.get("elixir") is None],
            "cards_with_real_hand_crops": ex}


def _top2(idf: "ident.Identifier", im) -> tuple:
    s, b = ident._feat(im, idf.margin), ident._badge(im)
    best: dict = {}
    for e in idf.examples:
        v = min(ident._ncc(s, e.feat), ident._ncc(b, e.badge, 2))
        if v > best.get(e.name, -1.0):
            best[e.name] = v
    r = sorted(best.items(), key=lambda kv: -kv[1])
    return (r[0][0], r[0][1], r[1][1] if len(r) > 1 else -1.0) if r else (None, -1.0, -1.0)


def evaluate(ex_min_score: float | None = None, verbose: bool = True) -> dict:
    cfg = A.load_config(ROOT / "config.json")
    ha = H.HandArt()
    base = ident.Identifier(ROOT / "exemplars", cfg["slot_inner_margin"])
    base.examples = [e for e in base.examples if not e.key.startswith("synth_")]
    ms = base.min_score if ex_min_score is None else ex_min_score
    out: dict = collections.defaultdict(collections.Counter)

    def score(scn: str, truth, idf, im, tag: str) -> None:
        n, t, s2 = _top2(idf, im)
        exn = n if (n is not None and t >= ms and t - s2 >= idf.min_margin) else None
        rc = A.read_drop_cost(ha, im)
        exn = A.cost_checked(ha, exn, rc)
        an, _sc, _mg, ac = ha.identify(im)
        pn = exn if exn is not None else A.cost_checked(ha, an, rc if rc is not None else ac)
        for key, nm in (("art", an), ("exemplar", exn), ("pipeline", pn)):
            if nm is not None and nm.startswith("_"):
                nm = None                                   # exemplars/_emote etc. are 'not a card' classes
            res = "refused" if nm is None else "right" if nm == truth else "WRONG"
            out[f"{scn} | {key}"][res] += 1
            if res == "WRONG" and verbose:
                print(f"   WRONG {scn} {key}: {truth} -> {nm}  ({tag})")

    if LABELS.exists():
        lab = json.loads(LABELS.read_text(encoding="utf-8"))["labels"]
        for fn, m in sorted(lab.items()):
            im = cv2.imread(str(ROOT / "state" / "unknown_cards" / fn))
            if im is None:
                continue
            scn = "junk (must refuse)" if m["card"] is None else "off-centre card" if m["off_centre"] else "unknown_cards card"
            score(scn, m["card"], base, im, fn)
    for f in sorted((ROOT / "exemplars").glob("*/*.png")):
        if f.parent.name.startswith("_") or f.name.startswith("synth_"):
            continue
        im = cv2.imread(str(f))
        mo = re.match(r"([a-z]+\d*)_", f.name)
        sess = (mo.group(1) + "_") if mo else "\0"
        sub = ident.Identifier(Path("/nonexistent"), cfg["slot_inner_margin"])
        sub.examples = [e for e in base.examples if not e.key.startswith(sess)]
        score("exemplars, session removed", f.parent.name, sub, im, f.name)
        sub.examples = [e for e in base.examples if e.name != f.parent.name]
        score("exemplars, as a new card", f.parent.name, sub, im, f.name)
    return {"exemplar_min_score": ms, "sets": {k: dict(v) for k, v in sorted(out.items())}}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--ex-min-score", type=float)
    ap.add_argument("--coverage", action="store_true")
    ap.add_argument("--json")
    a = ap.parse_args()
    rep: dict = {"coverage": coverage()}
    if not a.coverage:
        rep.update(evaluate(a.ex_min_score))
    txt = json.dumps(rep, indent=1)
    print(txt)
    if a.json:
        Path(a.json).write_text(txt, encoding="utf-8")


if __name__ == "__main__":
    main()
