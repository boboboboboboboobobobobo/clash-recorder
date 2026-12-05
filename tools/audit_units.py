"""Unit typing audit against by-eye labels (data/audit/unit_labels_*.json), per component.

    python tools/audit_units.py                       # recorded types (what the live recorder wrote) and the current model on every labelled crop
    python tools/audit_units.py --model-loo           # also: the current model with the crop's own (run, match, 30 s) group left out of the gold set
    python tools/audit_units.py --json out.json

Labels: a card name, 'not_a_unit' (tower plate, king, clock only, spell, banner text), 'dying' (pink death silhouette), '?' (a unit I could not
name). Metrics (labelled real cards only): named = type is not None; right = type equals the label or a card that shares its sprite
(Skeletons / Skeleton Army, Goblins / Spear Goblins / Goblin Gang, Minions / Minion Horde); wrong = named and not right; abstain = not named.
Crops that are not units: `ghost_named` = share that still got a card name. Reads crops from state/unit_crops (the narrow window every model uses).
"""
from __future__ import annotations

import argparse
import collections
import glob
import json
import sys
from pathlib import Path

import cv2

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

from audit_link import link  # noqa: E402

FAMILY = [{"Skeletons", "Skeleton Army"}, {"Goblins", "Spear Goblins", "Goblin Gang"}, {"Minions", "Minion Horde"}]


def same(a, b) -> bool:
    return a == b or any(a in f and b in f for f in FAMILY)


def load_labels() -> dict[str, str]:
    out: dict[str, str] = {}
    for p in sorted(glob.glob(str(ROOT / "data" / "audit" / "unit_labels_*.json"))):
        out.update(json.loads(Path(p).read_text(encoding="utf-8"))["labels"])
    return out


def score(pairs: list[tuple]) -> dict:
    """pairs: (label, predicted type or None). Returns counts and rates."""
    real = [(l, p) for l, p in pairs if l not in ("not_a_unit", "dying", "?")]
    junk = [(l, p) for l, p in pairs if l in ("not_a_unit", "dying")]
    unk = [(l, p) for l, p in pairs if l == "?"]
    named = [(l, p) for l, p in real if p]
    right = [(l, p) for l, p in named if same(l, p)]
    per = collections.defaultdict(lambda: [0, 0, 0])
    for l, p in real:
        per[l][0] += 1
        per[l][1] += 1 if (p and same(l, p)) else 0
        per[l][2] += 1 if (p and not same(l, p)) else 0
    n = max(1, len(real))
    return {"n_real": len(real), "named": len(named), "right": len(right), "wrong": len(named) - len(right),
            "abstain": len(real) - len(named), "named_rate": round(len(named) / n, 3), "top1_of_all": round(len(right) / n, 3),
            "precision_when_named": round(len(right) / max(1, len(named)), 3), "wrong_rate": round((len(named) - len(right)) / n, 3),
            "n_junk": len(junk), "ghost_named": round(sum(1 for _, p in junk if p) / max(1, len(junk)), 3),
            "n_unknown_units": len(unk), "unknown_named": round(sum(1 for _, p in unk if p) / max(1, len(unk)), 3),
            "per_class": {k: {"n": v[0], "right": v[1], "wrong": v[2]} for k, v in sorted(per.items())}}


def eval_model(model, labels: dict, wide: bool = False, loo: str = "none") -> dict:
    """loo: 'none' | 'group' (the crop's own run/match/30 s bucket left out of the gold set) | 'match' (its whole match left out)."""
    from clash_recorder.unit_sprites import group_of
    crops_dir = ROOT / "state" / ("unit_crops_wide" if wide else "unit_crops")
    pairs = []
    for f, lab in labels.items():
        im = cv2.imread(str(crops_dir / f))
        if im is None:
            continue
        g = group_of(f)
        if loo == "group":
            ex = {g}
        elif loo == "match":
            ex = {x for x in set(model.gold.groups) if x[:2] == g[:2]}
        else:
            ex = None
        r = model.posterior({"crops": [im], "points": []}, exclude=ex)
        pairs.append((lab, r.get("type")))
    return score(pairs)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--sprites", help="sprite library dir (default data/unit_sprites)")
    ap.add_argument("--wide", action="store_true", help="read the wide crops (state/unit_crops_wide)")
    ap.add_argument("--loo", default="none", choices=("none", "group", "match"))
    ap.add_argument("--no-recorded", action="store_true")
    ap.add_argument("--json")
    a = ap.parse_args()
    labels = load_labels()
    res: dict = {"labelled": len(labels)}
    if not a.no_recorded:
        L = link()
        recorded = [(lab, L[f]["unit"].get("type")) for f, lab in labels.items() if f in L]
        res["linked"] = len(recorded)
        res["recorded_type"] = score(recorded)
    from clash_recorder.unit_types import UnitModel
    sprites = Path(a.sprites) if a.sprites else ROOT / "data" / "unit_sprites"
    model = UnitModel(sprites, ROOT)
    res["model_dir"] = str(sprites)
    res["gold_classes"] = sorted(set(model.gold.labels))
    res["model"] = eval_model(model, labels, a.wide, a.loo)
    res["loo"], res["wide"] = a.loo, a.wide
    txt = json.dumps(res, indent=1)
    print(txt)
    if a.json:
        Path(a.json).write_text(txt, encoding="utf-8")


if __name__ == "__main__":
    main()
