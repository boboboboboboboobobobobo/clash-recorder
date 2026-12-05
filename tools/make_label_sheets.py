"""Contact sheets of saved enemy-unit crops for labelling by eye.

    python tools/make_label_sheets.py --runs 20261127-183423 20261127-212224 [--per 30] [--out state/label_sheets]

Each sheet is a 6 x 5 grid of wide crops (state/unit_crops_wide, 2x) with a cell number; state/label_sheets/index.json maps
sheet -> [crop file names in cell order]. Crops already labelled in data/audit/unit_labels_*.json are skipped. The recorder's own
guess is NOT drawn on the sheet (labels must be independent of it)."""
from __future__ import annotations

import argparse
import glob
import json
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
COLS, ROWS, SCALE, CW, CH = 6, 5, 2, 100, 83


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", nargs="+", required=True)
    ap.add_argument("--out", default=str(ROOT / "state" / "label_sheets"))
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    done: set = set()
    for p in glob.glob(str(ROOT / "data" / "audit" / "unit_labels_*.json")):
        done |= set(json.load(open(p, encoding="utf-8")).get("labels", {}))
    wide = ROOT / "state" / "unit_crops_wide"
    files = []
    for run in a.runs:
        fs = [Path(p).name for p in glob.glob(str(wide / f"{run}_*.png"))]
        fs.sort(key=lambda n: int(n.rsplit("_", 1)[1].split(".")[0]))
        files += [f for f in fs if f not in done]
    per = COLS * ROWS
    index = {}
    w, h = CW * SCALE, CH * SCALE
    for si in range(0, len(files), per):
        chunk = files[si:si + per]
        sheet = np.full((ROWS * (h + 4), COLS * (w + 4), 3), 30, np.uint8)
        for k, fn in enumerate(chunk):
            im = cv2.imread(str(wide / fn))
            if im is None:
                continue
            im = cv2.resize(im, (w, h), interpolation=cv2.INTER_CUBIC)
            r, c = divmod(k, COLS)
            y, x = r * (h + 4), c * (w + 4)
            sheet[y:y + h, x:x + w] = im
            cv2.rectangle(sheet, (x, y), (x + 34, y + 20), (0, 0, 0), -1)
            cv2.putText(sheet, str(k + 1), (x + 3, y + 16), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (255, 255, 255), 1, cv2.LINE_AA)
        name = f"sheet_{si // per:04d}.png"
        cv2.imwrite(str(out / name), sheet)
        index[name] = chunk
    (out / "index.json").write_text(json.dumps(index, indent=0), encoding="utf-8")
    print(len(files), "crops on", len(index), "sheets ->", out)


if __name__ == "__main__":
    main()
