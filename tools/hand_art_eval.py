"""Accuracy and speed of the hand-card art matcher (clash_recorder/handart.py).

    python tools/hand_art_eval.py

Sets (top-1 = named correctly, wrong = named as another card, refused = None):
  exemplars : every labelled crop in exemplars/ (11 cards; synthetic and _emote ones excluded), art matcher alone. The library is
              never fitted on these crops (only the three grey-matching constants were chosen on them), so this is a fair figure.
  pipeline  : exemplar Identifier with the crop's whole recording session removed (leave-one-SESSION-out), the art matcher as the
              fallback when it answers None: what a new match looks like.
  fixtures  : tests/fixtures/handart/ crops of cards OUTSIDE the 11 (kind hand = real in-battle hand crops from state/unknown_cards,
              kind strip = the 8-card draft strip, same art in smaller crops, kind next = the 'Next' card), labelled by eye.
"""
from __future__ import annotations

import json
import re
import sys
import time
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from clash_recorder import handart as H           # noqa: E402
from clash_recorder.analyze import load_config    # noqa: E402
from clash_recorder.identify import Identifier    # noqa: E402

FIX = ROOT / "tests" / "fixtures" / "handart"


def labelled_exemplars() -> list:
    out = []
    for f in sorted((ROOT / "exemplars").glob("*/*.png")):
        if f.parent.name.startswith("_") or f.name.startswith("synth_"):
            continue
        out.append((f.parent.name, f.name, cv2.imread(str(f))))
    return out


def tally(rows: list) -> str:
    n = len(rows)
    ok = sum(1 for want, got in rows if got == want)
    ref = sum(1 for want, got in rows if got is None)
    return f"n={n} top1={ok} ({ok / max(n, 1):.1%}) wrong={n - ok - ref} refused={ref}"


def main() -> None:
    cv2.setNumThreads(1)
    t = time.perf_counter()
    ha = H.HandArt()
    print(f"library {len(ha)} cards, built in {time.perf_counter() - t:.2f} s")
    ex = labelled_exemplars()
    rows, grey_rows, col_rows, ms = [], [], [], []
    for want, _fn, im in ex:
        t = time.perf_counter()
        got = ha.identify(im)[0]
        ms.append((time.perf_counter() - t) * 1000)
        rows.append((want, got))
        (grey_rows if H.art_saturation(im) < H.GREY_SAT else col_rows).append((want, got))
    print("exemplars  all     ", tally(rows))
    print("exemplars  coloured ", tally(col_rows))
    print("exemplars  greyed   ", tally(grey_rows))
    print(f"identify per crop: mean {np.mean(ms):.1f} ms, median {np.median(ms):.1f}, p95 {np.percentile(ms, 95):.1f}")

    cfg = load_config(ROOT / "config.json")
    prow, alone = [], []
    # building one Identifier per crop is slow; build once and filter
    base = Identifier(ROOT / "exemplars", cfg["slot_inner_margin"])
    for want, fn, im in ex:
        sess = re.match(r"([a-z]+\d*)_", fn)
        sess = (sess.group(1) + "_") if sess else "\0"
        sub = Identifier(Path("/nonexistent"), cfg["slot_inner_margin"])
        sub.examples = [e for e in base.examples if not e.key.startswith(sess)]
        got = sub.identify(im)[0]
        exemplar_only = got
        if got is None:
            got = ha.identify(im)[0]
        prow.append((want, got))
        alone.append(exemplar_only)
    print("pipeline (exemplar, session removed, art fallback)", tally(prow))
    print("exemplar path alone, session removed             ", tally([(w, g) for (w, _), g in zip(prow, alone)]))

    labels = json.loads((FIX / "labels.json").read_text(encoding="utf-8"))
    for kind in ("hand", "strip", "next"):
        r = []
        for fn, meta in labels.items():
            if meta["kind"] != kind:
                continue
            im = cv2.imread(str(FIX / fn))
            got = ha.identify_next_crop(im)[0] if kind == "next" else ha.identify(im)[0]
            r.append((meta["card"], got))
            if got != meta["card"]:
                print("   miss", kind, fn, "->", got)
        print(f"fixtures {kind:6s}", tally(r))

    # 'Next' card on whole frames
    frames = []
    for f in sorted((ROOT / "state" / "matches").glob("*/*/last_hud.jpg")):
        im = cv2.imread(str(f))
        if im is not None and im.shape[:2] == (1200, 730):
            frames.append(im)
    t = time.perf_counter()
    res = [ha.identify_next(im) for im in frames]
    print(f"next card on {len(frames)} last_hud frames: named {sum(r[0] is not None for r in res)}, "
          f"{(time.perf_counter() - t) / max(len(frames), 1) * 1000:.1f} ms per frame; names {sorted({r[0] for r in res if r[0]})}")


if __name__ == "__main__":
    main()
