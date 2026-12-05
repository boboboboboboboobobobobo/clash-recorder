"""Train and validate the real-crop unit classifier (clash_recorder/unit_svm.py).

    python tools/train_unit_svm.py                 # leave-runs-out validation, then train on everything and save data/unit_svm/
    python tools/train_unit_svm.py --no-save       # validation only

Labels: data/audit/unit_labels_*.json ({"labels": {crop file: label}}) and state/label_sheets/labels_part*.json (sheet -> labels in cell order,
resolved through state/label_sheets/index.json). '?' is dropped; 'dying' joins 'not_a_unit'; 'Skeleton Army' joins 'Skeletons', 'Minion Horde'
joins 'Minions'; a class with fewer than --min-n crops becomes 'other'. Crops: state/unit_crops_wide. Validation folds are whole runs (a match
never has crops on both sides). The classifier is a multinomial logistic regression on unit_svm.features, trained with Adam in numpy."""
from __future__ import annotations

import argparse
import collections
import glob
import json
import sys
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from clash_recorder import unit_svm as us  # noqa: E402

MERGE = {"dying": "not_a_unit", "Skeleton Army": "Skeletons", "Minion Horde": "Minions", "Goblin Gang": "Goblins",
         # the four labellers named two units differently (same sprite, checked on the sheets): the large light-blue horned robot was 'Mega Knight' in
         # part 1 and 'P.E.K.K.A' in parts 2-3; the long-range gunner was 'Firecracker' in part 3 and 'Musketeer' elsewhere (the opponents' decks
         # in the logs list Musketeer, never Firecracker)
         "Mega Knight": "P.E.K.K.A", "Firecracker": "Musketeer"}


def load_labels() -> dict:
    lab: dict = {}
    for p in sorted(glob.glob(str(ROOT / "data" / "audit" / "unit_labels_*.json"))):
        lab.update(json.load(open(p, encoding="utf-8")).get("labels", {}))
    idx_p = ROOT / "state" / "label_sheets" / "index.json"
    if idx_p.exists():
        index = json.load(open(idx_p, encoding="utf-8"))
        for p in sorted(glob.glob(str(ROOT / "state" / "label_sheets" / "labels_part*.json"))):
            try:
                part = json.load(open(p, encoding="utf-8"))
            except ValueError:
                continue
            for sheet, labels in part.items():
                files = index.get(sheet) or []
                if len(labels) != len(files):
                    print(f"  skipped {sheet}: {len(labels)} labels for {len(files)} cells")
                    continue
                lab.update(dict(zip(files, labels)))
    return {f: MERGE.get(v, v) for f, v in lab.items() if isinstance(v, str) and v.strip() and v != "?"}


def softmax_train(X: np.ndarray, y: np.ndarray, k: int, l2: float, epochs: int, seed: int = 0) -> tuple:
    rng = np.random.default_rng(seed)
    n, d = X.shape
    Wm, b = np.zeros((k, d), np.float32), np.zeros(k, np.float32)
    cw = (n / (k * np.maximum(1, np.bincount(y, minlength=k)))).astype(np.float32) ** 0.5       # softened class balance
    mW, vW, mb, vb = np.zeros_like(Wm), np.zeros_like(Wm), np.zeros_like(b), np.zeros_like(b)
    lr, bs, step = 0.002, 256, 0
    for ep in range(epochs):
        order = rng.permutation(n)
        for i in range(0, n, bs):
            j = order[i:i + bs]
            xb, yb = X[j], y[j]
            z = xb @ Wm.T + b
            z -= z.max(axis=1, keepdims=True)
            p = np.exp(z)
            p /= p.sum(axis=1, keepdims=True)
            p[np.arange(len(j)), yb] -= 1.0
            p *= cw[yb][:, None]
            gW = p.T @ xb / len(j) + l2 * Wm
            gb = p.mean(axis=0)
            step += 1
            for g, m, v, prm in ((gW, mW, vW, Wm), (gb, mb, vb, b)):
                m *= 0.9
                m += 0.1 * g
                v *= 0.999
                v += 0.001 * g * g
                prm -= lr * (m / (1 - 0.9 ** step)) / (np.sqrt(v / (1 - 0.999 ** step)) + 1e-8)
        if ep == int(epochs * 0.6):
            lr *= 0.3
    return Wm, b


def build(files: list, labels: dict, classes: list, aug: int, rng) -> tuple:
    wide = ROOT / "state" / "unit_crops_wide"
    X, y = [], []
    ci = {c: i for i, c in enumerate(classes)}
    for f in files:
        im = cv2.imread(str(wide / f))
        if im is None:
            continue
        lab = labels[f] if labels[f] in ci else "other"
        X.append(us.features(im))
        y.append(ci[lab])
        for a in us.augment(im, rng, aug):
            X.append(us.features(a))
            y.append(ci[lab])
    return np.asarray(X, np.float32), np.asarray(y, np.int64)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--min-n", type=int, default=15)
    ap.add_argument("--min-matches", type=int, default=3)
    ap.add_argument("--aug", type=int, default=5)
    ap.add_argument("--l2", type=float, default=3e-3)      # 2026-12-03: 3e-4 -> 3e-3 with the finer colour bins (tools/eval_unit_svm.py)
    ap.add_argument("--epochs", type=int, default=30)
    ap.add_argument("--folds", type=int, default=4)
    ap.add_argument("--no-save", action="store_true")
    a = ap.parse_args()
    labels = load_labels()
    wide = ROOT / "state" / "unit_crops_wide"
    labels = {f: v for f, v in labels.items() if (wide / f).exists()}
    cnt = collections.Counter(labels.values())
    # 2026-12-04: a class also needs crops in >= --min-matches matches, so it can be trained AND held out by match (the labels of
    # data/audit/unit_labels_20261204.json: Elixir Golem 37 crops in 2 matches, Executioner 23 in 1, stay in "other")
    nm = collections.Counter(c for c, _m in {(v, f.split("_t")[0]) for f, v in labels.items()})
    classes = sorted(c for c, n in cnt.items() if n >= a.min_n and nm[c] >= a.min_matches) + ["other"]
    classes = list(dict.fromkeys(classes))
    print(len(labels), "labelled crops;", len(classes), "classes")
    print(" ", ", ".join(f"{c} {cnt[c]}" for c in classes if c != "other"), "| other", sum(n for c, n in cnt.items() if c not in classes))
    runs = sorted({f[:15] for f in labels})
    rng = np.random.default_rng(0)
    conf = collections.Counter()
    tot = collections.Counter()
    per = collections.defaultdict(collections.Counter)
    for k in range(a.folds):
        test_runs = set(runs[k::a.folds])
        tr = [f for f in labels if f[:15] not in test_runs]
        te = [f for f in labels if f[:15] in test_runs]
        if not te or not tr:
            continue
        Xtr, ytr = build(tr, labels, classes, a.aug, rng)
        mean, std = Xtr.mean(axis=0), Xtr.std(axis=0) + 1e-3
        Wm, b = softmax_train((Xtr - mean) / std, ytr, len(classes), a.l2, a.epochs)
        Xte, yte = build(te, labels, classes, 0, rng)
        z = ((Xte - mean) / std) @ Wm.T + b
        z -= z.max(axis=1, keepdims=True)
        p = np.exp(z)
        p /= p.sum(axis=1, keepdims=True)
        pred, pm = p.argmax(axis=1), p.max(axis=1)
        for yi, pi, pp in zip(yte, pred, pm):
            tot["n"] += 1
            tot["ok"] += int(yi == pi)
            for thr in (0.5, 0.7, 0.9):
                if pp >= thr:
                    tot[f"n{thr}"] += 1
                    tot[f"ok{thr}"] += int(yi == pi)
            per[classes[yi]]["n"] += 1
            per[classes[yi]]["ok"] += int(yi == pi)
            if yi != pi:
                conf[(classes[yi], classes[pi])] += 1
        print(f"  fold {k}: {len(te)} test crops, accuracy {np.mean(pred == yte):.3f}")
    rep = {"n": tot["n"], "accuracy": round(tot["ok"] / max(1, tot["n"]), 3)}
    for thr in (0.5, 0.7, 0.9):
        rep[f"p>={thr}"] = {"coverage": round(tot[f"n{thr}"] / max(1, tot["n"]), 3), "accuracy": round(tot[f"ok{thr}"] / max(1, tot[f"n{thr}"]), 3)}
    rep["per_class"] = {c: {"n": v["n"], "recall": round(v["ok"] / max(1, v["n"]), 2)} for c, v in sorted(per.items())}
    rep["top_confusions"] = [f"{t} -> {p}: {n}" for (t, p), n in conf.most_common(15)]
    print(json.dumps(rep, indent=1))
    if a.no_save:
        return
    X, y = build(list(labels), labels, classes, a.aug, rng)
    mean, std = X.mean(axis=0), X.std(axis=0) + 1e-3
    Wm, b = softmax_train((X - mean) / std, y, len(classes), a.l2, a.epochs)
    d = ROOT / "data" / "unit_svm"
    d.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(str(d / "weights.npz"), W=Wm.astype(np.float16), b=b)
    (d / "meta.json").write_text(json.dumps({"classes": classes, "mean": [round(float(v), 5) for v in mean], "std": [round(float(v), 5) for v in std],
                                             "temp": 1.0, "features": us.FEATURE_VERSION, "l2": a.l2, "n_labels": len(labels), "validation": rep}), encoding="utf-8")
    print("saved", d)


if __name__ == "__main__":
    main()
