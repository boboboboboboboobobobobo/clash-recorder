"""Leave-one-out accuracy of the hand reader (identify.Identifier) on the labelled slot crops in exemplars/.

    python tools/hand_loo.py [--add-synthetic-grey]

Three figures per card class (and overall):
  * file LOO     : each exemplar identified with only itself removed (optimistic: near copies of the same slot stay).
  * session LOO  : every exemplar of the same recording session (file prefix live3_, live4_, ... / fixture_) removed too,
                   which is what a new match looks like. A crop the reader refuses (None) counts as a miss.
  * refused      : share of session-LOO samples answered None (not wrong).
`--add-synthetic-grey` writes `synth_grey_*.png` copies (greyed-out look, fitted on measured Knight/Giant/Minions pairs:
grey = 0.88 * gray + 70) for classes that have no greyed example of their own, so a card that is too expensive to play
right now is still named. They are synthetic, labelled as such by their file name, and excluded from the figures above.
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from clash_recorder import identify as ident          # noqa: E402
from clash_recorder.analyze import load_config        # noqa: E402

EX = ROOT / "exemplars"


def session_of(name: str) -> str:
    m = re.match(r"([a-z]+\d*)_", name)
    return m.group(1) if m else "other"


def is_grey(im: np.ndarray) -> bool:
    return float(cv2.cvtColor(im, cv2.COLOR_BGR2HSV)[..., 1].mean()) < 25


def add_synthetic_grey() -> int:
    n = 0
    for d in sorted(p for p in EX.iterdir() if p.is_dir() and not p.name.startswith("_")):
        files = [f for f in d.glob("*.png") if not f.name.startswith("synth_")]
        ims = {f: cv2.imread(str(f)) for f in files}
        if any(is_grey(im) for im in ims.values()):
            continue
        for f, im in ims.items():
            g = np.clip(cv2.cvtColor(im, cv2.COLOR_BGR2GRAY).astype(np.float32) * 0.88 + 70, 0, 255).astype(np.uint8)
            cv2.imwrite(str(d / f"synth_grey_{f.name}"), cv2.cvtColor(g, cv2.COLOR_GRAY2BGR))
            n += 1
    return n


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--add-synthetic-grey", action="store_true")
    args = ap.parse_args()
    if args.add_synthetic_grey:
        print("synthetic greyed exemplars written:", add_synthetic_grey())
    cfg = load_config(ROOT / "config.json")
    base = ident.Identifier(EX, cfg["slot_inner_margin"])
    base.examples = [e for e in base.examples if not e.key.startswith("synth_")]      # synthetic copies would leak their source
    real = [e for e in base.examples if not e.name.startswith("_")]
    stats: dict[str, list[int]] = {}
    for e in real:
        img = cv2.imread(str(EX / e.name / e.key))
        sess = session_of(e.key)
        # file LOO
        best = base.identify(img, exclude_key=e.key)[0]
        # session LOO: a reader without that session's examples
        sub = ident.Identifier(Path("/nonexistent"), cfg["slot_inner_margin"])
        sub.examples = [x for x in base.examples if session_of(x.key) != sess]
        sess_name = sub.identify(img)[0] if any(x.name == e.name for x in sub.examples) else "n/a"
        s = stats.setdefault(e.name, [0, 0, 0, 0, 0])
        s[0] += 1
        s[1] += best == e.name
        if sess_name != "n/a":
            s[2] += 1
            s[3] += sess_name == e.name
            s[4] += sess_name is None
    print(f"{'card':16}{'n':>4}{'file LOO':>10}{'session LOO':>13}{'(n)':>5}{'refused':>9}")
    tot = [0, 0, 0, 0, 0]
    for k, s in sorted(stats.items()):
        print(f"{k:16}{s[0]:>4}{s[1] / s[0]:>10.2f}{(s[3] / s[2] if s[2] else float('nan')):>13.2f}{s[2]:>5}{(s[4] / s[2] if s[2] else 0):>9.2f}")
        tot = [a + b for a, b in zip(tot, s)]
    print(f"{'ALL':16}{tot[0]:>4}{tot[1] / tot[0]:>10.2f}{tot[3] / max(1, tot[2]):>13.2f}{tot[2]:>5}{tot[4] / max(1, tot[2]):>9.2f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
