"""Self-training labels for the unit classifier: the current model names the crops nobody labelled, the confident ones become training data.

    python tools/selftrain_unit_labels.py [--min-p 0.95] [--per-class 700] [--procs 6] [--out data/audit/unit_late_names_<today>_selftrain.json]

Why (2026-12-18): nearly all by-eye labels are from 2026-11-27 .. 12-05, and the classifier is much weaker on a recording date whose arenas
are not among them. With two dates held out of training (2026-12-17 and 2026-11-26) and 9,161 confident names of unlabelled crops of
2026-12-10 .. 12-15 added, per-crop accuracy on 2026-12-17 went 78.1 -> 81.8 % and troops named right at p >= 0.8 76.0 -> 83.6 %; on
2026-11-26 80.2 -> 80.4 % and 72.1 -> 74.2 % (confident wrong names 6.7 -> 8.3 %).

The output is a unit_late_names_*.json file: tools/train_unit_svm.py uses it for TRAINING only, never as a validation crop. Its leave-runs-out
validation is optimistic once this file exists (the model that wrote these names had seen every labelled run); run the validation with the
file moved away, or judge by held-out dates. Per class at most --per-class crops, spread evenly over the recording dates."""
from __future__ import annotations

import argparse
import collections
import datetime
import json
import sys
from multiprocessing import Pool
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))
WIDE = ROOT / "state" / "unit_crops_wide"
_model = None


def score(files: list) -> list:
    global _model
    from clash_recorder import unit_svm as us
    if _model is None:
        _model = us.UnitSVM(ROOT)
    out = []
    for f in files:
        im = cv2.imread(str(WIDE / f))
        if im is None:
            continue
        lab, p, _top = _model.predict(im)
        out.append((f, lab, round(p, 4)))
    return out


def main() -> None:
    import train_unit_svm as t
    ap = argparse.ArgumentParser()
    ap.add_argument("--min-p", type=float, default=0.95)
    ap.add_argument("--per-class", type=int, default=700)
    ap.add_argument("--procs", type=int, default=6)
    ap.add_argument("--out", default="")
    a = ap.parse_args()
    out = Path(a.out) if a.out else ROOT / "data" / "audit" / f"unit_late_names_{datetime.date.today():%Y%m%d}_selftrain.json"
    known = set(t.load_labels()) | {f for p in (ROOT / "data" / "audit").glob("unit_late_names_*.json") if p.resolve() != out.resolve()
                                    for f in json.loads(p.read_text(encoding="utf-8")).get("labels", {})}
    files = sorted(f.name for f in WIDE.glob("*.png") if f.name not in known)
    with Pool(a.procs) as pool:
        rows = [r for part in pool.map(score, [files[i:i + 300] for i in range(0, len(files), 300)]) for r in part]
    by = collections.defaultdict(lambda: collections.defaultdict(list))
    for f, lab, p in rows:
        if p >= a.min_p:
            by[lab][f[:8]].append(f)
    rng = np.random.default_rng(0)
    labels = {}
    for lab, dates in sorted(by.items()):
        pools = [list(rng.permutation(v)) for _d, v in sorted(dates.items())]
        got = 0
        while got < a.per_class and any(pools):
            for q in pools:
                if q and got < a.per_class:
                    labels[str(q.pop())] = lab
                    got += 1
        print(f"  {lab}: {got} of {sum(len(v) for v in dates.values())} confident crops")
    out.write_text(json.dumps({"rule": f"model name at p >= {a.min_p}, at most {a.per_class} per class, spread over recording dates",
                               "scored": len(rows), "labels": labels}), encoding="utf-8")
    print(len(labels), "labels of", len(rows), "unlabelled crops ->", out)


if __name__ == "__main__":
    main()
