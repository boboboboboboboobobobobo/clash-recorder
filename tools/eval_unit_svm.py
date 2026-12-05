"""End-to-end check of the real-crop unit classifier (clash_recorder/unit_svm.py + track_typing.apply_svm) on the by-eye labels.

    python tools/eval_unit_svm.py                      # held-out runs: per crop and per track; prints one JSON report (about 2 min)
    python tools/eval_unit_svm.py --cache DIR          # keep the features / held-out probabilities in DIR (a second run takes seconds)
    python tools/eval_unit_svm.py --loco               # also the unknown-card test (24 more trainings, about 8 min)
    python tools/eval_unit_svm.py --json out.json

What is measured (every crop is scored by a model that never saw its RUN; folds are whole runs, as in tools/train_unit_svm.py):
* per_crop: accuracy, per-class recall and precision, confusions, precision / coverage at several probabilities, and what
  unit_svm.decide_scores does with ONE crop.
* per track ("what a decision would see"): every labelled crop is linked to the units.jsonl row it was cut from (track id, track age, the
  type the recorder published then = the older model's answer). Per track, in time order, the live code runs on the track's crops:
  `track_svm` = track_typing.apply_svm at every labelled crop (live it votes at least every SVM_REFRESH_S), `track_legacy` = the rule of
  2026-11-27 (vote at p >= 0.6, the older model's name kept otherwise, sticky merge, calls only at CALL_AGES), `track_old_model_only` = the
  recorded type. `instant` scores the published name at every labelled crop against that crop's label; `per_track` gives one verdict
  per track (wrong = a wrong name at any of its labelled real-unit crops, right = right at more than half of them and never wrong);
  `final` scores the name after the track's last crop against the track's most frequent label (a track id often moves to another unit,
  so `final` is the least meaningful of the three).
  right / wrong / unnamed as in tools/audit_units.py (Skeletons = Skeleton Army, Goblins = Spear Goblins = Goblin Gang, Minions = Minion
  Horde count as right); `strict` does not forgive Goblins vs Spear Goblins. ghost_named = share of non-unit crops that carry a name.
  LIMIT: the saved crops of a track are mostly seconds apart (one per 30 px cell and 4 s bucket); live the crops are 0.35 s apart.
* unknown cards: (a) the labelled crops whose card is not one of the model's named classes (few); (b) --loco: six groups of named classes
  are removed from training in turn and their crops replayed as cards the model has never seen.
"""
from __future__ import annotations

import argparse
import collections
import glob
import json
import os
import re
import sys
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

import train_unit_svm as T  # noqa: E402
from clash_recorder import track_typing as tt  # noqa: E402
from clash_recorder import unit_svm as us  # noqa: E402

FAMILY = [{"Skeletons", "Skeleton Army"}, {"Goblins", "Spear Goblins", "Goblin Gang"}, {"Minions", "Minion Horde"}]
JUNK = ("not_a_unit", "dying")
FN_RE = re.compile(r"(\d{8}-\d{6})_m(\d+)_t(\d+)_(\d+)\.png")


def same(a, b, strict: bool = False) -> bool:
    return a == b or (not strict and any(a in f and b in f for f in FAMILY))


# ---- labels and links -------------------------------------------------------------------------------------------------------------------
def raw_labels() -> dict:
    """file -> the labeller's own word (before the trainer's merges), '?' dropped."""
    merge, T.MERGE = T.MERGE, {}
    try:
        return T.load_labels()
    finally:
        T.MERGE = merge


def link_all(files: set) -> dict:
    """file -> {"run", "match", "t", "unit"}: the logged detection a saved crop was cut from. Replays the recorder's saving rule (old: cells per
    run, 300 per run; new: cells per match, 200 per match) over state/units.jsonl, then, for crops still unlinked, aligns the match's crop files
    (in counter order) with the save events of the archived state/matches/*/<run>_m<k>/units.jsonl by their time stamp."""
    runs = {f[:15] for f in files}
    rows: dict = collections.defaultdict(list)
    p = ROOT / "state" / "units.jsonl"
    if p.exists():
        for line in open(p, encoding="utf-8"):
            try:
                r = json.loads(line)
            except ValueError:
                continue
            if r.get("run") in runs:
                rows[r["run"]].append(r)
    out: dict = {}
    for rule in ("old", "new"):
        for run, rs in rows.items():
            seen: set = set()
            saved = 0
            pm: collections.Counter = collections.Counter()
            for r in rs:
                t, m = r["t"], r["match"]
                for d in r["units"]:
                    if rule == "old":
                        cell, ok = (int(d["x"] // 30), int(d["y"] // 30), int(t // 4)), saved < 300
                    else:
                        cell, ok = (m, int(d["x"] // 30), int(d["y"] // 30), int(t // 4)), saved < 3000 and pm[m] < 200
                    if d["team"] == "enemy" and cell not in seen and ok:
                        seen.add(cell)
                        saved += 1
                        pm[m] += 1
                        fn = f"{run}_m{m}_t{int(t * 10):05d}_{saved}.png"
                        if fn in files:
                            out[fn] = {"run": run, "match": m, "t": t, "unit": d}
    bym: dict = collections.defaultdict(list)
    for f in os.listdir(ROOT / "state" / "unit_crops_wide"):
        mo = FN_RE.match(f)
        if mo and mo[1] in runs:
            bym[(mo[1], int(mo[2]))].append((int(mo[4]), int(mo[3]), f))
    for p in glob.glob(str(ROOT / "state" / "matches" / "*" / "*" / "units.jsonl")):
        name = os.path.basename(os.path.dirname(p))
        if "_m" not in name:
            continue
        run, m = name.rsplit("_m", 1)
        key = (run, int(m)) if m.isdigit() else None
        if key not in bym or all(f in out or f not in files for _, _, f in bym[key]):
            continue
        seen = set()
        ev = []
        for line in open(p, encoding="utf-8"):
            try:
                r = json.loads(line)
            except ValueError:
                continue
            t = r["t"]
            for d in r["units"]:
                cell = (int(d["x"] // 30), int(d["y"] // 30), int(t // 4))
                if d["team"] == "enemy" and cell not in seen:
                    seen.add(cell)
                    ev.append((int(t * 10), t, d))
        i = 0
        for _, tk, f in sorted(bym[key]):
            j = i
            while j < len(ev) and ev[j][0] != tk:
                j += 1
            if j < len(ev):
                i = j + 1
                if f in files and f not in out:
                    out[f] = {"run": key[0], "match": key[1], "t": ev[j][1], "unit": ev[j][2]}
    return out


# ---- features and held-out probabilities --------------------------------------------------------------------------------------------------
def load_features(files: list, aug: int, cache: Path | None) -> tuple:
    """(base features n x d, augmented features n x aug x d). Cached as float16 when `cache` is given."""
    cp = cache / f"feats_a{aug}_{us.FEATURE_VERSION}.npz" if cache else None
    if cp and cp.exists():
        z = np.load(str(cp), allow_pickle=False)
        if list(z["files"]) == files:
            return z["base"].astype(np.float32), z["aug"].astype(np.float32)
    wide = ROOT / "state" / "unit_crops_wide"
    rng = np.random.default_rng(0)
    base, augs = [], []
    for f in files:
        im = cv2.imread(str(wide / f))
        base.append(us.features(im))
        augs.append([us.features(a) for a in us.augment(im, rng, aug)])
    base, augs = np.asarray(base, np.float32), np.asarray(augs, np.float32).reshape(len(files), aug, -1)
    if cp:
        cache.mkdir(parents=True, exist_ok=True)
        np.savez(str(cp), files=np.asarray(files), base=base.astype(np.float16), aug=augs.astype(np.float16))
    return base, augs


def fit(base: np.ndarray, augs: np.ndarray, y: np.ndarray, idx: np.ndarray, k: int, l2: float, epochs: int) -> tuple:
    X = np.concatenate([base[idx]] + [augs[idx, a] for a in range(augs.shape[1])])
    yy = np.concatenate([y[idx]] * (1 + augs.shape[1]))
    mean, std = X.mean(axis=0), X.std(axis=0) + 1e-3
    Wm, b = T.softmax_train((X - mean) / std, yy, k, l2, epochs)
    return Wm, b, mean, std


def probs(model: tuple, X: np.ndarray, temp: float = 1.0) -> np.ndarray:
    Wm, b, mean, std = model
    z = (((X - mean) / std) @ Wm.T + b) / temp
    z -= z.max(axis=1, keepdims=True)
    p = np.exp(z)
    return p / p.sum(axis=1, keepdims=True)


def fold_of(files: list, folds: int) -> np.ndarray:
    runs = sorted({f[:15] for f in files})
    rk = {r: i % folds for i, r in enumerate(runs)}
    return np.asarray([rk[f[:15]] for f in files])


def oof(base, augs, y, fold, k, l2, epochs, keep: np.ndarray | None = None) -> np.ndarray:
    """Held-out probabilities: every crop scored by the model trained on the other folds (`keep`: rows allowed in training)."""
    P = np.zeros((len(y), k), np.float32)
    for f in sorted(set(fold.tolist())):
        tr = np.where((fold != f) & (keep if keep is not None else True))[0]
        te = np.where(fold == f)[0]
        if len(tr) and len(te):
            P[te] = probs(fit(base, augs, y, tr, k, l2, epochs), base[te])
    return P


# ---- scoring --------------------------------------------------------------------------------------------------------------------------------
def rwu(pairs: list, strict: bool = False) -> dict:
    """pairs: (label, published type or None). right / wrong / unnamed over the real units, ghost_named over the non-units."""
    real = [(l, p) for l, p in pairs if l not in JUNK]
    junk = [(l, p) for l, p in pairs if l in JUNK]
    n = max(1, len(real))
    right = sum(1 for l, p in real if p and same(l, p, strict))
    named = sum(1 for l, p in real if p)
    return {"n": len(real), "right": round(right / n, 3), "wrong": round((named - right) / n, 3), "unnamed": round((len(real) - named) / n, 3),
            "precision_when_named": round(right / max(1, named), 3),
            "n_not_unit": len(junk), "ghost_named": round(sum(1 for _, p in junk if p) / max(1, len(junk)), 3)}


class OofSvm:
    """Stands in for UnitSVM in the replay: a 'crop' is a row index into the held-out probability matrix."""

    def __init__(self, P: np.ndarray, classes: list, meta: dict | None = None):
        self.P, self.classes = P, classes
        self.decision = dict((meta or {}).get("decision") or {})

    def scores(self, i: int) -> np.ndarray:
        return self.P[i]

    def decide(self, crops: list) -> tuple:
        return us.decide_scores([self.P[i] for i in crops], self.classes, self.decision)


def tracks_of(files: list, links: dict) -> dict:
    tracks: dict = collections.defaultdict(list)
    for i, f in enumerate(files):
        L = links.get(f)
        if L is None or L["unit"].get("track_id") is None:
            continue
        tracks[(L["run"], L["match"], L["unit"]["track_id"])].append((L["t"], i))
    for tr in tracks.values():
        tr.sort()
    return tracks


def legacy_guess(svm, old: dict, idx: list) -> dict:
    """track_typing.apply_svm as it was on 2026-11-27 (state/backups/20261203-units/track_typing.py)."""
    p = us.vote([svm.scores(i) for i in idx])
    k = int(np.argmax(p))
    label, pk = svm.classes[k], float(p[k])
    g = dict(old)
    if label == "not_a_unit":
        if pk >= 0.8:
            g.update(type=None, type_p=0.0, type_src="svm")
    elif label != "other" and pk >= 0.6:
        g.update(type=label, type_p=pk, type_src="svm")
    return g


def replay(svm, files: list, labels: list, links: dict, mode: str = "svm") -> dict:
    """mode: "svm" (the live path now), "legacy" (2026-11-27), "old" (the recorded type). Returns (label, published type) pairs."""
    tracks = tracks_of(files, links)
    inst, fin, ages, mixed, per = [], [], [], 0, []
    for key, tr in tracks.items():
        g, k = None, 0
        per.append([])
        for n, (t, i) in enumerate(tr):
            u = links[files[i]]["unit"]
            age = float(u.get("age_s") or 0.0)
            old = {"type": u.get("type"), "type_p": u.get("type_p") or 0.0, "candidates": u.get("candidates") or [], "coarse": {},
                   "group": None, "p_not_unit": None}
            if mode == "old":
                g = old
            elif mode == "svm":
                g = tt._merge_guess(g, tt.apply_svm(old, svm, [{"t": tj, "im": j, "p": None} for tj, j in tr[:n + 1]]))
            elif n == 0 or (k < len(tt.CALL_AGES) and age >= tt.CALL_AGES[k]):
                while k < len(tt.CALL_AGES) and age >= tt.CALL_AGES[k]:
                    k += 1
                new = legacy_guess(svm, old, [j for tj, j in tr[:n + 1] if t - tj <= 2.0][-5:])
                g = tt._merge_guess(g, new)
            inst.append((labels[i], g.get("type")))
            per[-1].append(inst[-1])
            ages.append(age)
        real = [labels[i] for _, i in tr if labels[i] not in JUNK]
        truth = collections.Counter(real).most_common(1)[0][0] if real else "not_a_unit"
        mixed += int(any(not same(a, real[0]) for a in real))
        fin.append((truth, g.get("type")))
    return {"instant": inst, "final": fin, "ages": ages, "tracks": len(tracks), "tracks_with_two_cards": mixed, "per_track": per}


def per_track(per: list) -> dict:
    """One verdict per track that has at least one labelled real unit: right = named right at more than half of its real-unit crops and
    never wrong; wrong = a wrong name at any of them; unnamed = the rest (no name at half or more of them, never a wrong one)."""
    n = right = wrong = 0
    for tr in per:
        real = [(l, p) for l, p in tr if l not in JUNK]
        if not real:
            continue
        n += 1
        bad = any(p and not same(l, p) for l, p in real)
        good = sum(1 for l, p in real if p and same(l, p))
        wrong += bad
        right += (not bad) and good * 2 > len(real)
    return {"n": n, "right": round(right / max(1, n), 3), "wrong": round(wrong / max(1, n), 3), "unnamed": round((n - right - wrong) / max(1, n), 3)}


def track_report(r: dict) -> dict:
    out = {"tracks": r["tracks"], "tracks_with_two_cards": r["tracks_with_two_cards"],
           "instant": rwu(r["instant"]), "instant_strict": rwu(r["instant"], True), "per_track": per_track(r["per_track"]),
           "final": rwu(r["final"]),
           "instant_by_track_age": {}}
    for lo, hi in ((0, 2.5), (2.5, 7.5), (7.5, 16), (16, 1e9)):
        out["instant_by_track_age"][f"{lo}-{hi if hi < 1e9 else 'up'} s"] = rwu([x for x, ag in zip(r["instant"], r["ages"]) if lo <= ag < hi])
    return out


LOCO_GROUPS = [["Archers", "Giant", "Skeletons", "Tombstone"], ["Barbarians", "Minions", "Cannon"], ["Knight", "Spear Goblins", "Goblin Cage"],
               ["Mini P.E.K.K.A", "Goblins", "Goblin Hut"], ["Valkyrie", "Musketeer", "Battle Ram"], ["P.E.K.K.A", "Bomber", "Goblin Brawler"]]


def crop_report(P: np.ndarray, y: np.ndarray, classes: list, svm) -> dict:
    pred = P.argmax(axis=1)
    k = len(classes)
    cm = np.zeros((k, k), int)
    np.add.at(cm, (y, pred), 1)
    per = {}
    for c in range(k):
        per[classes[c]] = {"n": int(cm[c].sum()), "recall": round(cm[c, c] / max(1, cm[c].sum()), 3),
                           "precision": round(cm[c, c] / max(1, cm[:, c].sum()), 3)}
    conf = sorted(((int(cm[a, b]), f"{classes[a]} -> {classes[b]}") for a in range(k) for b in range(k) if a != b and cm[a, b]), reverse=True)
    rep = {"n": int(len(y)), "accuracy": round(float((pred == y).mean()), 3), "per_class": per,
           "confusions": [f"{s}: {n}" for n, s in conf[:25]]}
    pm = P.max(axis=1)
    for thr in (0.5, 0.6, 0.7, 0.9):
        m = pm >= thr
        rep[f"p>={thr}"] = {"coverage": round(float(m.mean()), 3), "accuracy": round(float((pred[m] == y[m]).mean()), 3)}
    # the decision the live code takes on ONE crop (decide_svm): name / not a unit / no answer
    dec = [svm.decide([i]) for i in range(len(y))]
    real = np.asarray([classes[c] not in ("not_a_unit", "other") for c in y])
    named = np.asarray([d[0] == "name" for d in dec])
    right = np.asarray([d[0] == "name" and d[1] == classes[c] for d, c in zip(dec, y)])
    junk = np.asarray([classes[c] == "not_a_unit" for c in y])
    oth = np.asarray([classes[c] == "other" for c in y])
    rep["live_decision_one_crop"] = {
        "named_cards": {"n": int(real.sum()), "right": round(float(right[real].mean()), 3), "wrong": round(float((named & ~right)[real].mean()), 3),
                        "unnamed": round(float((~named)[real].mean()), 3),
                        "precision_when_named": round(float(right[real].sum() / max(1, named[real].sum())), 3)},
        "not_a_unit": {"n": int(junk.sum()), "named": round(float(named[junk].mean()), 3),
                       "flagged_not_unit": round(float(np.mean([d[0] == "not_unit" for d, j in zip(dec, junk) if j])), 3)},
        "other_cards": {"n": int(oth.sum()), "named": round(float(named[oth].mean()), 3) if oth.any() else None}}
    return rep


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cache")
    ap.add_argument("--min-n", type=int, default=15)
    ap.add_argument("--min-matches", type=int, default=3)
    ap.add_argument("--aug", type=int, default=5)
    ap.add_argument("--l2", type=float, default=3e-3)
    ap.add_argument("--epochs", type=int, default=30)
    ap.add_argument("--folds", type=int, default=4)
    ap.add_argument("--loco", action="store_true", help="also the unknown-card test: six groups of classes left out of training (slow)")
    ap.add_argument("--json")
    a = ap.parse_args()
    cache = Path(a.cache) if a.cache else None
    wide = ROOT / "state" / "unit_crops_wide"
    raw = {f: v for f, v in raw_labels().items() if (wide / f).exists()}
    files = sorted(raw)
    merged = [T.MERGE.get(raw[f], raw[f]) for f in files]
    cnt = collections.Counter(merged)
    nm = collections.Counter(c for c, _m in {(m, f.split("_t")[0]) for f, m in zip(files, merged)})
    classes = list(dict.fromkeys(sorted(c for c, n in cnt.items() if n >= a.min_n and nm[c] >= a.min_matches) + ["other"]))
    ci = {c: i for i, c in enumerate(classes)}
    y = np.asarray([ci.get(m, ci["other"]) for m in merged])
    base, augs = load_features(files, a.aug, cache)
    fold = fold_of(files, a.folds)
    pp = cache / f"oof_{us.FEATURE_VERSION}_{a.folds}_{a.l2}_{a.epochs}.npy" if cache else None
    if pp and pp.exists() and np.load(str(pp)).shape == (len(files), len(classes)):
        P = np.load(str(pp))
    else:
        P = oof(base, augs, y, fold, len(classes), a.l2, a.epochs)
        if pp:
            np.save(str(pp), P)
    meta = json.loads((ROOT / "data" / "unit_svm" / "meta.json").read_text(encoding="utf-8")) if (ROOT / "data" / "unit_svm" / "meta.json").exists() else {}
    svm = OofSvm(P, classes, meta)
    rep: dict = {"labels": len(files), "classes": classes, "decision": {"min_p": us.MIN_P, "min_p_one": us.MIN_P_ONE, "newest_p": us.NEWEST_P,
                                                                        "not_unit_p": us.NOT_UNIT_P, "span_s": us.SPAN_S, **svm.decision},
                 "per_crop": crop_report(P, y, classes, svm)}
    links = link_all(set(files))
    rep["linked"] = len(links)
    # the older model's recorded answer, scored with the labeller's own words (as tools/audit_units.py did)
    rep["recorded_before_svm"] = rwu([(raw[f], links[f]["unit"].get("type")) for f in files if f in links])
    for mode in ("old", "legacy", "svm"):
        r = replay(svm, files, merged, links, mode)
        rep["track_" + {"old": "old_model_only"}.get(mode, mode)] = track_report(r)
        if mode != "old":
            oth = [(l, p) for l, p in r["instant"] if l not in ci and l not in JUNK]
            rep["track_" + mode]["other_cards_named"] = f"{sum(1 for _, p in oth if p)} of {len(oth)}"
    if a.loco:
        tot: dict = collections.defaultdict(collections.Counter)
        for gi, grp in enumerate(LOCO_GROUPS):
            gc = [ci[c] for c in grp if c in ci]
            pg = cache / f"oof_{us.FEATURE_VERSION}_{a.folds}_{a.l2}_{a.epochs}_loco{gi}.npy" if cache else None
            if pg and pg.exists():
                Pg = np.load(str(pg))
            else:
                Pg = oof(base, augs, y, fold, len(classes), a.l2, a.epochs, keep=~np.isin(y, gc))
                if pg:
                    np.save(str(pg), Pg)
            sg = OofSvm(Pg, classes, meta)
            for mode in ("legacy", "svm"):
                r = replay(sg, files, merged, links, mode)
                for lab, typ in r["instant"]:
                    cat = "not_unit" if lab in JUNK else "other" if lab not in ci else "unknown" if ci[lab] in gc else "known"
                    c = tot[(mode, cat)]
                    c["n"] += 1
                    c["named"] += bool(typ)
                    c["right"] += bool(typ) and same(lab, typ)
        rep["unknown_cards_leave_classes_out"] = {}
        for mode in ("legacy", "svm"):
            kn, un, ju = tot[(mode, "known")], tot[(mode, "unknown")], tot[(mode, "not_unit")]
            rep["unknown_cards_leave_classes_out"][mode] = {
                "known_cards": {"n": kn["n"], "right": round(kn["right"] / max(1, kn["n"]), 3),
                                "wrong": round((kn["named"] - kn["right"]) / max(1, kn["n"]), 3)},
                "unknown_cards": {"n": un["n"], "named_wrong": round((un["named"] - un["right"]) / max(1, un["n"]), 3),
                                  "named_same_family": round(un["right"] / max(1, un["n"]), 3)},
                "not_units_named": round(ju["named"] / max(1, ju["n"]), 3)}
    txt = json.dumps(rep, indent=1)
    print(txt)
    if a.json:
        Path(a.json).write_text(txt, encoding="utf-8")


if __name__ == "__main__":
    main()
