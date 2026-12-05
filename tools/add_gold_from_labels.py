"""Add the by-eye audit labels (data/audit/unit_labels_*.json) to a unit-sprite library as gold crops.

    python tools/add_gold_from_labels.py --dest data/unit_sprites                 # narrow crops (state/unit_crops) into the live library
    python tools/add_gold_from_labels.py --dest data/unit_sprites_wide --wide      # wide crops (state/unit_crops_wide) into a separate library
    python tools/add_gold_from_labels.py --dest SCRATCH_COPY                       # experiments: any copy of the library

Rules (the audit labels are described in the label file): '?' (a unit I could not name) and 'dying' (pink death silhouette) are not added;
'Skeleton Army' crops go to the Skeletons class (same sprite); 'not_a_unit' crops are added only when no deploy clock is in the crop (a
clock-only crop is a real unit hidden by its clock, not decoration); Skeletons are thinned to every third crop (82 would swamp the class
prior). Existing files are never overwritten. The wide library starts from the same labels.json structure and copies model.json (fitted
parameters of the narrow model: they were fitted on narrow crops, see notes/perception_audit.md for how the wide model fares).
After adding: `python tools/build_unit_sprites.py build` refreshes catalog.json and gold_features.npz; `... validate` refits and reports.
"""
from __future__ import annotations

import argparse
import collections
import json
import shutil
import sys
from pathlib import Path

import cv2

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))
from audit_units import load_labels  # noqa: E402

SOURCE = "audit 2026-11-26 by eye on the wide crop, recorder output not visible (data/audit/unit_labels_20261126.json)"
UNSURE = {"Golden Knight": "about 75 % sure", "Goblin Giant": "about 75 % sure"}


def clock_in(im) -> bool:
    h, w = im.shape[:2]
    c = im[int(h * 0.15):int(h * 0.95), int(w * 0.15):int(w * 0.85)]
    hsv = cv2.cvtColor(c, cv2.COLOR_BGR2HSV)
    return bool((((hsv[..., 0] >= 17) & (hsv[..., 0] <= 32) & (hsv[..., 1] >= 140) & (hsv[..., 2] >= 190))).mean() >= 0.05)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dest", required=True)
    ap.add_argument("--wide", action="store_true")
    ap.add_argument("--keep-skeletons", type=int, default=3, help="keep every n-th Skeletons crop")
    a = ap.parse_args()
    dest = Path(a.dest)
    if not dest.is_absolute():
        dest = ROOT / dest
    src_dir = ROOT / "state" / ("unit_crops_wide" if a.wide else "unit_crops")
    if not (dest / "labels.json").exists():
        dest.mkdir(parents=True, exist_ok=True)
        (dest / "gold").mkdir(exist_ok=True)
        (dest / "labels.json").write_text(json.dumps({"note": "wide-crop library from the audit labels", "items": {}}), encoding="utf-8")
        mp = ROOT / "data" / "unit_sprites" / "model.json"
        if mp.exists():
            shutil.copy(mp, dest / "model.json")
        for name in ("catalog.json",):
            if (ROOT / "data" / "unit_sprites" / name).exists():
                shutil.copy(ROOT / "data" / "unit_sprites" / name, dest / name)
    meta = json.loads((dest / "labels.json").read_text(encoding="utf-8"))
    items = meta["items"]
    added = collections.Counter()
    nsk = 0
    for f, l in sorted(load_labels().items()):
        if l in ("?", "dying"):
            continue
        im = cv2.imread(str(src_dir / f))
        if im is None:
            continue
        if l == "not_a_unit":
            if clock_in(im):
                continue
            folder, label = "_not_a_unit", "not_a_unit"
        else:
            label = {"Skeleton Army": "Skeletons"}.get(l, l)
            folder = label
            if label == "Skeletons":
                nsk += 1
                if nsk % a.keep_skeletons:
                    continue
        key = f"{folder}/{f}"
        if key in items:
            continue
        out = dest / "gold" / key
        out.parent.mkdir(parents=True, exist_ok=True)
        cv2.imwrite(str(out), im)
        items[key] = {"label": label, "source": SOURCE + (f"; {UNSURE[l]}" if l in UNSURE else "")}
        added[label] += 1
    (dest / "labels.json").write_text(json.dumps(meta, indent=0), encoding="utf-8")
    print(dest, "added", dict(added), "total items", len(items))


if __name__ == "__main__":
    main()
