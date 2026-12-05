"""Build the digit templates of the tower HP reader (exemplars_digits/) from hand-read ground truth, and report accuracy.

Input: tests/fixtures/tower_truth.json, entries {file, tower, digits}: the number printed on that tower's bar, read BY EYE from
the saved frame. Each frame is rectified to the 730x1200 canvas (layout.py), the digit zone of the tower is located exactly as
the live reader does, cut into digits (towers.segment_digits) and, when the number of pieces equals the number of labelled
digits, each piece is stored as a canvas `exemplars_digits/<enemy|friendly>/<digit>_<id>.png` (near duplicates are dropped).

    python tools/build_digit_templates.py            # write exemplars_digits/
    python tools/build_digit_templates.py --cv       # 4-fold cross-validation by match, nothing is written
    python tools/build_digit_templates.py --report   # read every labelled frame with the written templates

Accuracy is exact-string accuracy of the printed number (a single wrong digit is an error).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from clash_recorder import layout as L          # noqa: E402
from clash_recorder import towers as T          # noqa: E402
from clash_recorder.analyze import load_config  # noqa: E402

TRUTH = ROOT / "tests" / "fixtures" / "tower_truth.json"
FIXDIR = ROOT / "tests" / "fixtures" / "towers"
OUT = ROOT / "exemplars_digits"


def load_frame(rel: str):
    """The saved frame (original path, else the fixture copy), rectified to the standard canvas; None when missing."""
    p = ROOT / rel
    if not p.exists():
        p = FIXDIR / rel.replace("/", "__")
    if not p.exists():
        return None
    img = cv2.imread(str(p))
    if img is None:
        return None
    if img.shape[:2] not in ((1200, 730), (868, 524)):
        lay = L.detect_layout(img)
        img = lay.rectify(img) if lay else None
    return img


def team_of(tower: str) -> str:
    return "enemy" if tower.startswith("enemy") else "friendly"


def harvest(entries, cfg, frames=None):
    """{team: [(digit, canvas, source_key)]} from the entries whose segmentation matches the label."""
    empty = T.DigitReader(templates={})
    out = {"enemy": [], "friendly": []}
    used = bad = 0
    for e in entries:
        img = (frames or {}).get(e["file"]) if frames is not None else load_frame(e["file"])
        if img is None:
            continue
        r = T.read_all(img, cfg, empty)[e["tower"]]
        if not r.present:
            bad += 1
            continue
        x0, y0, x1, y1 = r.glyphs[0][:4]
        W = T.whiteness(img[y0:y1, x0:x1])
        segs = T.segment_digits(W, None if "king" in e["tower"] else 18.0)
        if len(segs) != len(e["digits"]):
            bad += 1
            continue
        used += 1
        for (c0, c1, a, b), d in zip(segs, e["digits"]):
            out[team_of(e["tower"])].append((d, T.glyph_canvas(W[a:b, c0:c1]), e["file"] + "|" + e["tower"]))
    return out, used, bad


def dedupe(items, thr=0.93):
    keep = []
    for d, cv, key in items:
        if all(not (d2 == d and float(np.minimum(cv, c2).sum() / max(1e-6, np.maximum(cv, c2).sum())) > thr) for d2, c2, _ in keep):
            keep.append((d, cv, key))
    return keep


def reader_from(h) -> T.DigitReader:
    return T.DigitReader(templates={t: [(d, c) for d, c, _ in v] for t, v in h.items()})


def match_of(rel: str) -> str:
    parts = rel.replace("\\", "/").split("/")
    stem = parts[-1]
    if "matches" in parts:
        return parts[-2]
    return stem.rsplit("_", 1)[0] if stem.startswith("2026") else stem


def evaluate(reader, entries, cfg, frames):
    ok = n = 0
    errs = []
    for e in entries:
        img = frames.get(e["file"])
        if img is None:
            continue
        r = T.read_all(img, cfg, reader)[e["tower"]]
        n += 1
        if r.digits == e["digits"]:
            ok += 1
        else:
            errs.append((e["file"], e["tower"], e["digits"], r.digits))
    return ok, n, errs


def group_of(tower: str) -> str:
    return ("enemy" if tower.startswith("enemy") else "own") + (" king" if "king" in tower else " princess")


def by_group(entries, errs) -> str:
    wrong = {(e[0], e[1]) for e in errs}
    tot, bad = {}, {}
    for e in entries:
        g = group_of(e["tower"])
        tot[g] = tot.get(g, 0) + 1
        bad[g] = bad.get(g, 0) + ((e["file"], e["tower"]) in wrong)
    return "; ".join(f"{g} {tot[g] - bad[g]}/{tot[g]}" for g in sorted(tot))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cv", action="store_true")
    ap.add_argument("--report", action="store_true")
    args = ap.parse_args()
    cfg = load_config(ROOT / "config.json")
    entries = json.loads(TRUTH.read_text(encoding="utf-8"))["entries"]
    frames = {}
    for e in entries:
        if e["file"] not in frames:
            frames[e["file"]] = load_frame(e["file"])
    entries = [e for e in entries if frames.get(e["file"]) is not None]
    print(f"{len(entries)} labelled towers in {len({e['file'] for e in entries})} frames")
    if args.cv:
        matches = sorted({match_of(e["file"]) for e in entries})
        folds = [set(matches[i::4]) for i in range(4)]
        tot_ok = tot_n = 0
        all_errs = []
        for k, fold in enumerate(folds):
            train = [e for e in entries if match_of(e["file"]) not in fold]
            test = [e for e in entries if match_of(e["file"]) in fold]
            h, _, _ = harvest(train, cfg, frames)
            h = {t: dedupe(v) for t, v in h.items()}
            ok, n, errs = evaluate(reader_from(h), test, cfg, frames)
            tot_ok += ok
            tot_n += n
            all_errs += errs
            print(f"fold {k}: {ok}/{n}")
        print(f"cross-validation by match: {tot_ok}/{tot_n} = {tot_ok / max(1, tot_n):.3f}")
        print("  by tower:", by_group(entries, all_errs))
        calm = [e for e in entries if "after_2s" not in e["file"]]
        print("  without the after_2s frames (frames saved 2 s after the HUD vanished: assumed to be the result screen fading in, not checked):", by_group(calm, all_errs))
        return 0
    if args.report:
        ok, n, errs = evaluate(T.DigitReader(), entries, cfg, frames)
        print(f"written templates on all labelled towers: {ok}/{n} = {ok / max(1, n):.3f}")
        print("  by tower:", by_group(entries, errs))
        for e in errs:
            print("  wrong:", e)
        return 0
    h, used, bad = harvest(entries, cfg, frames)
    h = {t: dedupe(v) for t, v in h.items()}
    for team, items in h.items():
        d = OUT / team
        d.mkdir(parents=True, exist_ok=True)
        for f in d.glob("*.png"):
            f.unlink()
        for digit, cv, key in items:
            tag = hashlib.md5(key.encode()).hexdigest()[:6]
            name = f"{digit}_{tag}.png"
            k = 0
            while (d / name).exists():
                k += 1
                name = f"{digit}_{tag}{k}.png"
            cv2.imwrite(str(d / name), (cv * 255).astype(np.uint8))
        counts = {dg: sum(1 for x in items if x[0] == dg) for dg in "0123456789"}
        print(team, len(items), "templates", counts)
    print(f"{used} labelled towers used, {bad} skipped (bar not found or the cut did not match the label)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
