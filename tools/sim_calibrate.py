"""Fit the sim calibration on the archive's 'fit' matches and print before / after metrics on the held-out 'test' matches.
Saved data only; never touches the game.

    python tools/sim_calibrate.py --rows-file <snapshot of state/brain/rows.jsonl.gz> [--cache windows.pkl] [--save] [--md out.md]

--save writes sim/calibrated.json (Params) and sim/answers.json (opponent answer model). Without it the fitted files go next to --cache.
Takes ~30-60 min (window extraction ~2 min, fit ~20-40 min, evaluation ~5 min).
"""
from __future__ import annotations

import argparse
import gzip
import json
import pickle
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from sim import archive as A  # noqa: E402
from sim import evaluate as E  # noqa: E402
from sim import fit as F  # noqa: E402
from sim import model as M  # noqa: E402
from sim import policy as P  # noqa: E402


def load_rows(path: Path, split: str) -> list:
    out = []
    try:
        with gzip.open(path, "rt", encoding="utf-8") as f:
            for line in f:
                try:
                    r = json.loads(line)
                except ValueError:
                    continue
                if r.get("kind") == 0 and r.get("play") and r.get("frame") and r.get("lab") and A.split_of(r.get("name") or "") == split:
                    out.append(r)
    except (OSError, EOFError):
        pass
    return out


def table(before: dict, after: dict) -> list:
    L = ["| metric | before | after | threshold |", "|---|---|---|---|"]
    for side in ("ours", "enemy"):
        b, a = before[f"A10_{side}"], after[f"A10_{side}"]
        L.append(f"| 10 s tower dmg MAE, {side} towers (zero-MAE {b['zero']:.0f}) | {b['mae']:.0f} ({b['mae'] / b['zero']:.2f}x zero) | "
                 f"{a['mae']:.0f} ({a['mae'] / a['zero']:.2f}x zero) | <= 0.75x zero |")
        L.append(f"| 10 s bias, {side} | {b['bias']:+.0f} | {a['bias']:+.0f} | abs < 30 |")
        L.append(f"| 10 s r, {side} | {b['r']:.2f} | {a['r']:.2f} | |")
    for H in ("5", "10"):
        b, a = before[f"B{H}"], after[f"B{H}"]
        L.append(f"| survival acc {H} s (majority {b['majority']:.2f}) | {b['acc']:.2f} | {a['acc']:.2f} | > majority |")
    b, a = before["D"], after["D"]
    L.append(f"| defence cleared-in-10 s agreement (majority {b['majority']:.2f}) | {b['agree']:.2f} | {a['agree']:.2f} | > majority |")
    L.append(f"| defence kill-time bias s | {b['kt_bias']:+.2f} | {a['kt_bias']:+.2f} | |")
    return L


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--rows-file", type=Path, required=True)
    ap.add_argument("--cache", type=Path, default=None, help="pickle of sim.archive.extract() output (made if missing)")
    ap.add_argument("--save", action="store_true")
    ap.add_argument("--md", type=Path, default=None)
    ap.add_argument("--skip-fit", action="store_true", help="evaluate the saved sim/calibrated.json + sim/answers.json")
    a = ap.parse_args()
    t0 = time.time()
    if a.cache and a.cache.exists():
        wins = pickle.load(a.cache.open("rb"))
    else:
        wins = A.extract(progress=False)
        if a.cache:
            pickle.dump(wins, a.cache.open("wb"))
    fitw = [w for w in wins if w["split"] == "fit"]
    test = [w for w in wins if w["split"] == "test"]
    out_dir = (ROOT / "sim") if a.save else (a.cache.parent if a.cache else Path("."))
    if a.skip_fit:
        p, am = M.load_default(), P.AnswerModel.load()
    else:
        p = F.fit_all(fitw, log=lambda s: print(s, file=sys.stderr, flush=True))
        am = P.AnswerModel.fit()
        p.save(out_dir / "calibrated.json")
        am.save(out_dir / "answers.json")
    before = E.window_metrics(test, M.Params(), 0.1)
    after = E.window_metrics(test, p, 0.1)
    L = [f"# sim calibration, held-out matches ({len({w['m'] for w in test})} test matches, {len(test)} windows; fit on "
         f"{len({w['m'] for w in fitw})} other matches)", ""] + table(before, after)
    rows = load_rows(a.rows_file, "test")
    tmax = {w["m"]: w["tmax"] for w in wins}
    L += ["", f"Look-ahead on {len(rows)} logged plays of the test matches (12 s; pairs: different plays on similar boards):", "",
          "| model | enemy during look-ahead | pairs | pair accuracy | play-effect r | r actual play | MAE |", "|---|---|---|---|---|---|---|"]
    for label, pp in (("before", M.Params()), ("after", p)):
        for mode in ("idle", "answer", "oracle"):
            m = E.lookahead_metrics(rows, pp, mode, am, tmax)
            L.append(f"| {label} | {mode} | {m['pairs']} | {m['pair_acc']:.3f} | {m['r_effect']:+.3f} | {m['r_act']:.3f} | {m['mae']:.0f} |")
            print(L[-1], file=sys.stderr, flush=True)
    L += ["", "Per-card 10 s bias (princess lanes, n >= 20), before -> after:", ""]
    for c, (n, bb) in sorted(before["card_bias"].items(), key=lambda kv: -kv[1][0]):
        ab = after["card_bias"].get(c, (0, float("nan")))[1]
        L.append(f"- {c} (n {n}): {bb:+.0f} -> {ab:+.0f}")
    L += ["", f"Run time {time.time() - t0:.0f} s."]
    txt = "\n".join(L)
    print(txt)
    if a.md:
        a.md.write_text(txt + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
