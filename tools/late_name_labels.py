"""Training labels from late naming (2026-12-07): crops of enemy tracks the recorder named consistently.

    python tools/late_name_labels.py [--out data/audit/unit_late_names_20261207.json]

A saved crop is linked to the units.jsonl row it was cut from (tools/eval_unit_svm.link_all). A track gives labels when >= 3 of its linked crops
carry the same card at type_p >= 0.8 from the svm (no other card at that level); every crop of the track within 2.5 s of those gets that card,
unless a human already labelled it or the model in data/unit_svm gives it not_a_unit p >= 0.2 (without that filter non-units named on
held-out runs went 5.5 -> 9.4 %). Buildings are left out (--keep-buildings to keep them): Inferno Tower fell 94 -> 74 % with them in.
Checked on the human-labelled crops: the rule agreed with the label on 94 % (3 % were non-units, 3 % another card).
tools/train_unit_svm.py trains on these as extra rows (training only, no jittered copies, never validation)."""
from __future__ import annotations

import argparse
import collections
import json
import os
import sys
from pathlib import Path

import cv2

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))
import eval_unit_svm as E  # noqa: E402
import train_unit_svm as T  # noqa: E402
from clash_recorder import unit_svm as us  # noqa: E402

BUILDINGS = {"Cannon", "Tombstone", "Goblin Hut", "Goblin Cage", "Inferno Tower", "Bomb Tower"}


def track_labels(links: dict, min_crops: int = 3, min_p: float = 0.8, span: float = 2.5) -> dict:
    tracks = collections.defaultdict(list)
    for f, L in links.items():
        tid = L["unit"].get("track_id")
        if tid is not None:
            tracks[(L["run"], L["match"], tid)].append((L["t"], f, L["unit"]))
    out = {}
    for tr in tracks.values():
        tr.sort(key=lambda r: r[0])
        typed = [(t, T.MERGE.get(u["type"], u["type"])) for t, f, u in tr if u.get("type") and float(u.get("type_p") or 0) >= min_p
                 and u.get("type_src") in ("svm", None) and not u.get("stale")]
        if len(typed) < min_crops or len({c for _, c in typed}) != 1:
            continue
        t0, t1 = typed[0][0] - span, typed[-1][0] + span
        out.update({f: typed[0][1] for t, f, u in tr if t0 <= t <= t1})
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(ROOT / "data" / "audit" / "unit_late_names_20261207.json"))
    ap.add_argument("--keep-buildings", action="store_true")
    a = ap.parse_args()
    wide = ROOT / "state" / "unit_crops_wide"
    human = T.load_labels()
    lab = track_labels(E.link_all(set(os.listdir(wide))))
    lab = {f: c for f, c in lab.items() if f not in human and (a.keep_buildings or c not in BUILDINGS)}
    svm = us.UnitSVM(ROOT)
    ni = svm.classes.index("not_a_unit")
    keep = {}
    for f, c in lab.items():
        im = cv2.imread(str(wide / f))
        if im is not None and float(svm.scores(im)[ni]) < 0.2:
            keep[f] = c
    print(len(keep), "late-named crops;", collections.Counter(keep.values()).most_common())
    Path(a.out).write_text(json.dumps({"note": __doc__.split("\n\n")[0] + " See tools/late_name_labels.py.", "labels": keep}, indent=0), encoding="utf-8")


if __name__ == "__main__":
    main()
