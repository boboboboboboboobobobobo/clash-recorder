"""Add the game's CURRENT picture of a card to the art library from a saved draft-pick crop, when the library file shows an older picture.

    python tools/build_alt_art.py "Bandit" data/screens_draft/cards/_unknown/20261127-115826_p6_2.png bandit-game2026.png

Why: data/card_art/bandit.png (RoyaleAPI cards-150) shows the Bandit in a black hood; the game on 2026-11-27 drew her in a green hood, another
pose. Both saved draft crops of her scored 0.49 against the library and stayed unnamed (every other card seen in 150 saved draft crops matched).

How: a draft-pick crop (about 131 x 148 px) shows the card art zoomed 1.28x, aspect 0.90, the library card's central window (cardart.WIN)
starting at (12, 8) px of the crop scaled to 100 px wide. These four numbers are the medians of 147 draft crops fitted against their library
art (10th..90th percentile: zoom 1.26..1.30, aspect 0.88..0.92, x 11..13, y 6..9). The crop is resampled back into the 150 x 180 library
frame (edges replicated; the card frame and the elixir drop fall outside the window the matchers use) and saved as <out> in data/card_art;
the card's manifest entry gets it under "alt_files", which cardart.CardArt and handart.HandArt load as one more template of the same card.
Checked 2026-12-04 on 19 other cards: with their library file REPLACED by a picture rebuilt this way from one draft crop, the hand matcher
named 240 of 263 real hand crops (library art: 240; no wrong name either way) and the menu matcher 25 of 25 other draft crops.
No download: the picture comes from a file already on disk.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from clash_recorder import cardart  # noqa: E402

ZOOM, ASPECT, X0, Y0 = 1.28, 0.90, 12.0, 8.0


def rebuild(crop_bgr: np.ndarray) -> np.ndarray:
    """150 x 180 library-style picture from a draft-pick crop."""
    f = 100.0 / crop_bgr.shape[1]
    q = cv2.resize(crop_bgr, (100, int(round(crop_bgr.shape[0] * f))), interpolation=cv2.INTER_AREA).astype(np.float32)
    y0f, _y1f, x0f, _x1f = cardart.WIN
    base = 100.0 / 150.0
    xs, ys = np.meshgrid(np.arange(150, dtype=np.float32), np.arange(180, dtype=np.float32))
    u = X0 + (xs - x0f * 150) * base * ZOOM
    v = Y0 + (ys - int(180 * y0f)) * base * ZOOM * ASPECT
    return cv2.remap(q, u.astype(np.float32), v.astype(np.float32), cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE).astype(np.uint8)


def main() -> int:
    if len(sys.argv) != 4:
        print(__doc__)
        return 2
    name, crop_path, out = sys.argv[1], Path(sys.argv[2]), sys.argv[3]
    crop = cv2.imread(str(crop_path if crop_path.is_absolute() else ROOT / crop_path))
    if crop is None:
        print("cannot read", crop_path)
        return 1
    mf = cardart.ART_DIR / "manifest.json"
    doc = json.loads(mf.read_text(encoding="utf-8"))
    card = next((c for c in doc["cards"] if c["name"] == name), None)
    if card is None:
        print("no such card in the manifest:", name)
        return 1
    cv2.imwrite(str(cardart.ART_DIR / out), rebuild(crop))
    alts = list(card.get("alt_files") or [])
    if out not in alts:
        alts.append(out)
    card["alt_files"] = alts
    card["alt_source"] = f"tools/build_alt_art.py from {Path(sys.argv[2]).as_posix()}"
    mf.write_text(json.dumps(doc, indent=1), encoding="utf-8")
    print("saved", cardart.ART_DIR / out, "and listed it under", name)
    return 0


if __name__ == "__main__":
    sys.exit(main())
