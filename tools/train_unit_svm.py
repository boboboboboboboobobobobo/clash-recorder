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
         "Mega Knight": "P.E.K.K.A", "Firecracker": "Musketeer",        # (that robot is neither: see ROBOT_IS below)
         # 2026-12-07: the 10 'Goblin Giant' crops of 20261126-211320_m1 are the muscular green goblin with red braces and nothing on its
         # back, the same sprite as the 133 'Goblin Brawler' crops (checked side by side on a sheet; desert arena, level 4)
         "Goblin Giant": "Goblin Brawler"}


# 2026-12-19: the 'large light-blue horned robot' labelled P.E.K.K.A until 2026-12-17 is not P.E.K.K.A. Our own P.E.K.K.A (named by our
# card_played events, state/unit_crops_friendly) is the big dark navy one, and so are the enemy ones of run 20261218-221507. The light
# robot shows level 5 badges (P.E.K.K.A is epic: level 6 at least), and in the river band its tracks are spread like Minions and Bats
# (49 % outside the bridge column; Knight 15 %, Mini P.E.K.K.A 13 %): a flying rare card, by its look Mega Minion (ASSUMED name; that it
# is not P.E.K.K.A is measured). Labels of crops recorded before ROBOT_UNTIL are renamed; model-written names (late files) always are,
# because the model that wrote them had learned the old class.
ROBOT_IS = "Mega Minion"
ROBOT_UNTIL = "20261218"


def fix_robot(crop: str, label: str, model_named: bool = False) -> str:
    return ROBOT_IS if label == "P.E.K.K.A" and (model_named or crop[:8] < ROBOT_UNTIL) else label


def load_labels() -> dict:
    lab: dict = {}
    late: list = []
    for p in sorted(glob.glob(str(ROOT / "data" / "audit" / "unit_labels_*.json"))):
        d = json.load(open(p, encoding="utf-8"))
        # a file with "override": true is applied after the label sheets (2026-12-07: its by-eye corrections of sheet labels must win)
        if d.get("override"):
            late.append(d.get("labels", {}))
        else:
            lab.update(d.get("labels", {}))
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
    for d in late:
        lab.update(d)
    return {f: fix_robot(f, MERGE.get(v, v)) for f, v in lab.items() if isinstance(v, str) and v.strip() and v != "?"}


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
            xb, yb = X[j].astype(np.float32), y[j]          # X may be stored as float16 (main: about 1 GB instead of 4)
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


def mlp_train(X: np.ndarray, y: np.ndarray, k: int, hid: int = 384, epochs: int = 14, l2: float = 1e-4, drop: float = 0.5, seed: int = 0) -> list:
    """One hidden layer (ReLU), input dropout 0.2, hidden dropout `drop`, Adam. Returns [W1 (d x hid), b1, W2 (hid x k), b2]."""
    rng = np.random.default_rng(seed)
    n, d = X.shape
    P = [(rng.standard_normal((d, hid)) * np.sqrt(2 / d)).astype(np.float32), np.zeros(hid, np.float32),
         (rng.standard_normal((hid, k)) * np.sqrt(1 / hid)).astype(np.float32), np.zeros(k, np.float32)]
    M, V = [np.zeros_like(p) for p in P], [np.zeros_like(p) for p in P]
    cw = (n / (k * np.maximum(1, np.bincount(y, minlength=k)))).astype(np.float32) ** 0.5
    lr, bs, st = 0.001, 256, 0
    for ep in range(epochs):
        if ep == int(epochs * 0.6):
            lr *= 0.3
        order = rng.permutation(n)
        for i in range(0, n, bs):
            j = order[i:i + bs]
            x = X[j].astype(np.float32)
            x = x * (rng.random(x.shape, dtype=np.float32) > 0.2) / 0.8
            h = np.maximum(0, x @ P[0] + P[1])
            m = (rng.random(h.shape, dtype=np.float32) > drop) / (1 - drop)
            h2 = h * m
            z = h2 @ P[2] + P[3]
            z -= z.max(axis=1, keepdims=True)
            p = np.exp(z)
            p /= p.sum(axis=1, keepdims=True)
            p[np.arange(len(j)), y[j]] -= 1.0
            p *= cw[y[j]][:, None]
            p /= len(j)
            dh = (p @ P[2].T) * m * (h > 0)
            grads = (x.T @ dh + l2 * P[0], dh.sum(axis=0), h2.T @ p + l2 * P[2], p.sum(axis=0))
            st += 1
            for q, g in enumerate(grads):
                M[q] = 0.9 * M[q] + 0.1 * g
                V[q] = 0.999 * V[q] + 0.001 * g * g
                P[q] -= lr * (M[q] / (1 - 0.9 ** st)) / (np.sqrt(V[q] / (1 - 0.999 ** st)) + 1e-8)
    return P


def both(Xn: np.ndarray, Wm: np.ndarray, b: np.ndarray, P: list) -> np.ndarray:
    """Class probabilities of standardised rows: geometric mean of the linear model and the hidden-layer model (unit_svm.UnitSVM.scores)."""
    z = Xn @ Wm.T + b
    z -= z.max(axis=1, keepdims=True)
    p = np.exp(z)
    p /= p.sum(axis=1, keepdims=True)
    z = np.maximum(0, Xn @ P[0] + P[1]) @ P[2] + P[3]
    z -= z.max(axis=1, keepdims=True)
    q = np.exp(z)
    q /= q.sum(axis=1, keepdims=True)
    g = np.sqrt((p + 1e-9) * (q + 1e-9))
    return g / g.sum(axis=1, keepdims=True)


FRIENDLY_PREFIX = "friendly/"     # label keys of state/unit_crops_friendly crops (--friendly)


def friendly_labels() -> dict:
    """2026-12-07: crops of our own units, labelled by the recorder from the card we played (sidecar <crop>.json, friendly_crops.py).
    Keys carry FRIENDLY_PREFIX. Blue team colour: they are added to TRAINING only (never a validation crop), and only with --friendly."""
    out: dict = {}
    for p in glob.glob(str(ROOT / "state" / "unit_crops_friendly" / "*.json")):
        try:
            lab = json.load(open(p, encoding="utf-8")).get("label")
        except (OSError, ValueError):
            continue
        png = Path(p).with_suffix(".png")
        if lab and png.exists():
            out[FRIENDLY_PREFIX + png.name] = MERGE.get(lab, lab)
    return out


def late_labels() -> dict:
    """2026-12-07: data/audit/unit_late_names_*.json {"labels": {crop: card}}: crops of tracks the recorder named consistently (>= 3 crops of the track
    named the same card at type_p >= 0.8 by the svm, crop within 2.5 s of them; the model's not_a_unit probability of the crop < 0.2). On
    human-labelled crops this rule agreed with the label 94 % of the time. TRAINING only, without jittered copies, never a validation crop.
    Held-out runs: troops named right 87.4 -> 90.3 %, wrong 2.3 -> 2.1 % (notes/recorder_fields.md has no figures; see the report of 2026-12-07)."""
    out: dict = {}
    for p in sorted(glob.glob(str(ROOT / "data" / "audit" / "unit_late_names_*.json"))):
        out.update(json.load(open(p, encoding="utf-8")).get("labels", {}))
    return {f: fix_robot(f, MERGE.get(v, v), True) for f, v in out.items() if isinstance(v, str) and v}


def model_named() -> set:
    """Crops named by the classifier itself (tools/selftrain_unit_labels.py: files with a "rule" key). 2026-12-18: left out of the training
    side of the validation folds, because the model that wrote them had seen the labels of every run, the held-out ones included."""
    out: set = set()
    for p in sorted(glob.glob(str(ROOT / "data" / "audit" / "unit_late_names_*.json"))):
        d = json.load(open(p, encoding="utf-8"))
        if "rule" in d:
            out.update(d.get("labels", {}))
    return out


def crop_path(f: str) -> Path:
    if f.startswith(FRIENDLY_PREFIX):
        return ROOT / "state" / "unit_crops_friendly" / f[len(FRIENDLY_PREFIX):]
    return ROOT / "state" / "unit_crops_wide" / f


def build(files: list, labels: dict, classes: list, aug: int, rng, dtype=np.float32) -> tuple:
    """Feature rows of the crops and `aug` jittered copies of each. dtype float16 keeps the training set at about 1 GB (2026-12-07: the
    float32 list + array + standardised copy needed about 6 GB for 9,400 crops and the machine had 2-3 GB free)."""
    ci = {c: i for i, c in enumerate(classes)}
    X = None
    y = []
    n = 0
    for f in files:
        im = cv2.imread(str(crop_path(f)))
        if im is None:
            continue
        lab = labels[f] if labels[f] in ci else "other"
        for v in [us.features(im)] + [us.features(a) for a in us.augment(im, rng, aug)]:
            if X is None:
                X = np.zeros((len(files) * (1 + aug), len(v)), dtype)
            X[n] = v
            n += 1
            y.append(ci[lab])
    if X is None:
        return np.zeros((0, 0), dtype), np.zeros(0, np.int64)
    return X[:n], np.asarray(y, np.int64)


def with_late(Xy: tuple, files: list, late: dict, classes: list, rng) -> tuple:
    """Append the late-named crops (no jittered copies) to a (X, y) training set."""
    if not files:
        return Xy
    Xl, yl = build(files, late, classes, 0, rng, np.float16)
    return np.concatenate([Xy[0], Xl]), np.concatenate([Xy[1], yl])


def standardise(X: np.ndarray, chunk: int = 4096) -> tuple:
    """Column mean / std (float64 sums), then X is standardised IN PLACE chunk by chunk. Returns (mean, std) as float32."""
    s = np.zeros(X.shape[1], np.float64)
    s2 = np.zeros(X.shape[1], np.float64)
    for i in range(0, len(X), chunk):
        c = X[i:i + chunk].astype(np.float64)
        s += c.sum(axis=0)
        s2 += (c * c).sum(axis=0)
    mean = s / max(1, len(X))
    std = np.sqrt(np.maximum(s2 / max(1, len(X)) - mean * mean, 0.0)) + 1e-3
    mean, std = mean.astype(np.float32), std.astype(np.float32)
    for i in range(0, len(X), chunk):
        X[i:i + chunk] = (X[i:i + chunk].astype(np.float32) - mean) / std
    return mean, std


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--min-n", type=int, default=15)
    ap.add_argument("--min-matches", type=int, default=3)
    ap.add_argument("--aug", type=int, default=5)
    ap.add_argument("--l2", type=float, default=3e-3)      # 2026-12-03: 3e-4 -> 3e-3 with the finer colour bins (tools/eval_unit_svm.py)
    ap.add_argument("--epochs", type=int, default=30)
    ap.add_argument("--folds", type=int, default=4)
    ap.add_argument("--no-save", action="store_true")
    ap.add_argument("--friendly", action="store_true", help="also train on state/unit_crops_friendly (our own units, labelled from card_played)")
    ap.add_argument("--no-late", action="store_true", help="do not train on data/audit/unit_late_names_*.json")
    ap.add_argument("--validate-only", action="store_true", help="run the held-out folds and store only their report in the existing meta.json")
    ap.add_argument("--no-validate", action="store_true", help="skip the held-out folds (about 45 min) and keep the stored validation report")
    a = ap.parse_args()
    labels = load_labels()
    wide = ROOT / "state" / "unit_crops_wide"
    labels = {f: v for f, v in labels.items() if (wide / f).exists()}
    friendly = friendly_labels() if a.friendly else {}
    if friendly:
        print(len(friendly), "friendly crops (training only)")
    late = {} if a.no_late else {f: v for f, v in late_labels().items() if f not in labels and (wide / f).exists()}
    if late:
        print(len(late), "late-named crops (training only, no jitter)")
    labels_all = {**labels, **friendly}
    cnt = collections.Counter(labels_all.values())
    # 2026-12-04: a class also needs crops in >= --min-matches matches, so it can be trained AND held out by match (the labels of
    # data/audit/unit_labels_20261204.json: Elixir Golem 37 crops in 2 matches, Executioner 23 in 1, stay in "other")
    nm = collections.Counter(c for c, _m in {(v, f.split("_t")[0]) for f, v in labels_all.items()})
    classes = sorted(c for c, n in cnt.items() if n >= a.min_n and nm[c] >= a.min_matches) + ["other"]
    classes = list(dict.fromkeys(classes))
    print(len(labels), "labelled crops;", len(classes), "classes")
    print(" ", ", ".join(f"{c} {cnt[c]}" for c in classes if c != "other"), "| other", sum(n for c, n in cnt.items() if c not in classes))
    runs = sorted({f[:15] for f in labels})
    self_named = model_named()
    rng = np.random.default_rng(0)
    conf = collections.Counter()
    tot = collections.Counter()
    per = collections.defaultdict(collections.Counter)
    for k in range(0 if a.no_validate else a.folds):
        test_runs = set(runs[k::a.folds])
        tr = [f for f in labels if f[:15] not in test_runs] + [f for f in friendly if f[len(FRIENDLY_PREFIX):][:15] not in test_runs]
        te = [f for f in labels if f[:15] in test_runs]
        if not te or not tr:
            continue
        Xtr, ytr = with_late(build(tr, labels_all, classes, a.aug, rng, np.float16), [f for f in late if f[:15] not in test_runs and f not in self_named], late, classes, rng)
        mean, std = standardise(Xtr)
        Wm, b = softmax_train(Xtr, ytr, len(classes), a.l2, a.epochs)
        P = mlp_train(Xtr, ytr, len(classes))
        del Xtr
        Xte, yte = build(te, labels, classes, 0, rng)
        p = both((Xte - mean) / std, Wm, b, P)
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
    if a.no_validate:
        try:
            rep = json.loads((ROOT / "data" / "unit_svm" / "meta.json").read_text(encoding="utf-8")).get("validation") or rep
        except (OSError, ValueError):
            pass
    if a.validate_only:
        mp = ROOT / "data" / "unit_svm" / "meta.json"
        meta = json.loads(mp.read_text(encoding="utf-8"))
        meta["validation"] = rep
        mp.write_text(json.dumps(meta), encoding="utf-8")
        print("validation report stored in", mp)
        return
    if a.no_save:
        return
    X, y = with_late(build(list(labels_all), labels_all, classes, a.aug, rng, np.float16), list(late), late, classes, rng)
    mean, std = standardise(X)
    Wm, b = softmax_train(X, y, len(classes), a.l2, a.epochs)
    P = mlp_train(X, y, len(classes))
    d = ROOT / "data" / "unit_svm"
    d.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(str(d / "weights.npz"), W=Wm.astype(np.float16), b=b, M1=P[0].astype(np.float16), c1=P[1], M2=P[2].astype(np.float16), c2=P[3])
    (d / "meta.json").write_text(json.dumps({"classes": classes, "mean": [round(float(v), 5) for v in mean], "std": [round(float(v), 5) for v in std],
                                             "temp": 1.0, "features": us.FEATURE_VERSION, "l2": a.l2, "n_labels": len(labels), "n_friendly": len(friendly), "n_late": len(late), "validation": rep}), encoding="utf-8")
    print("saved", d)


if __name__ == "__main__":
    main()
