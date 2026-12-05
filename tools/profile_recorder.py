"""Per-stage timing of the recorder's frame analysis on saved frames.

    python tools/profile_recorder.py [--frames GLOB] [--n 11] [--repeat 15] [--capture] [--package-dir DIR] [--json OUT]

Defaults to the first 11 `state/ends/*last_hud.jpg` (real 730x1200 battle captures). Stages are timed by wrapping
the functions the recorder calls, so the same script measures an older copy of the package (`--package-dir`
points at a folder that contains a `clash_recorder` package) and the current one:

  hud      battle-HUD icon test           towers   tower health bars        elixir   elixir bar
  hand     card slots (identify)          units    badge detector           typing   enemy troop naming
  clocks   deploy-clock detector (the recorder runs it every 3rd battle frame; here every frame, so divide by 3)

Two modes are printed. "serial" runs every stage one after the other with no caches (the cost of each stage).
"live" is how the recorder runs: unit and clock detection on a thread pool beside the hand reading, the
hand-slot cache warm. Its "analysis wall" is what one frame costs end to end after it has been grabbed.
`--capture` also times the screen grab of a 730x1200 region (needs a desktop; it is content independent).
Nothing here touches the game window.
"""
from __future__ import annotations

import argparse
import collections
import glob
import inspect
import json
import statistics
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STAGES = ("hud", "towers", "elixir", "hand", "units", "typing", "clocks")


def med(xs):
    return statistics.median(xs)


def p95(xs):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(len(xs) * 0.95))]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--frames", default=str(ROOT / "state" / "ends" / "*last_hud.jpg"))
    ap.add_argument("--n", type=int, default=11, help="number of frames")
    ap.add_argument("--repeat", type=int, default=15)
    ap.add_argument("--capture", action="store_true")
    ap.add_argument("--package-dir", default=str(ROOT), help="folder containing the clash_recorder package to measure")
    ap.add_argument("--json", help="write the numbers here")
    a = ap.parse_args()

    sys.path.insert(0, a.package_dir)
    import cv2
    from clash_recorder import analyze, deploy, vision as v, units as U
    from clash_recorder.identify import Identifier
    from clash_recorder.unit_types import UnitTyper

    cfg = analyze.load_config(ROOT / "config.json")
    ident = Identifier(ROOT / "exemplars", cfg["slot_inner_margin"])
    fast = None
    try:
        from clash_recorder.fastident import FastIdentifier
        fast = FastIdentifier(ident)
    except ImportError:
        pass
    typer = UnitTyper(ROOT / "exemplars_units")
    files = sorted(glob.glob(a.frames))[: a.n]
    imgs = [cv2.imread(f) for f in files]
    imgs = [i for i in imgs if i is not None]
    if not imgs:
        print("no frames found:", a.frames)
        return 2
    print(f"package: {Path(analyze.__file__).parent}\nframes: {len(imgs)} of {imgs[0].shape[1]}x{imgs[0].shape[0]}")

    acc: dict[str, float] = collections.defaultdict(float)

    def wrap(obj, name, key):
        f = getattr(obj, name)

        def g(*args, **kw):
            t = time.perf_counter()
            try:
                return f(*args, **kw)
            finally:
                acc[key] += (time.perf_counter() - t) * 1000.0
        setattr(obj, name, g)

    wrap(v, "magenta_fraction", "hud")
    wrap(analyze, "tower_health" if hasattr(analyze, "tower_health") else "read_all", "towers")
    wrap(v, "read_elixir", "elixir")
    wrap(analyze, "detect_units", "units")
    if hasattr(analyze, "begin_detect_units"):
        wrap(analyze, "begin_detect_units", "units_setup")     # live mode reports the analysis' own timings instead
    wrap(typer, "classify", "typing")
    for who in (ident, fast):
        if who is not None:
            wrap(who, "identify", "hand")
    detect_clocks = deploy.detect_deploy_clocks
    live_ident = fast or ident
    params = inspect.signature(analyze.analyze_window_image).parameters
    has_live = "pool" in params and "slot_cache" in params
    pool = ThreadPoolExecutor(4) if has_live else None

    def one(img, mode):
        acc.clear()
        t0 = time.perf_counter()
        if mode == "serial":
            r = analyze.analyze_window_image(img, cfg, live_ident)
        else:
            tm: dict = {}
            r = analyze.analyze_window_image(img, cfg, live_ident, tm, cache, pool, True)
            acc.clear()
            acc.update({k: tm.get(k, 0.0) for k in ("hud", "towers", "elixir", "hand", "units", "clocks")})
        t_a = time.perf_counter()
        for d in r.units:
            if d["team"] == "enemy":
                typer.classify(U.unit_crop(img, d, cfg))
        t_ty = time.perf_counter()
        if mode == "serial":
            t = time.perf_counter()
            detect_clocks(img, cfg)
            acc["clocks"] += (time.perf_counter() - t) * 1000.0
        return dict(acc), (t_a - t0) * 1000.0, (t_ty - t_a) * 1000.0, (time.perf_counter() - t0) * 1000.0

    results = {}
    modes = ["serial"] + (["live"] if has_live else [])
    for mode in modes:
        per = collections.defaultdict(list)
        walls = []
        for img in imgs:
            cache = analyze.SlotCache(len(cfg["slots"])) if has_live else None
            for i in range(a.repeat + 2):
                stages, t_an, t_ty, wall = one(img, mode)
                if i < 2:
                    continue         # warm-up (and, in live mode, a cold slot cache on the first repeat only)
                for k in STAGES:
                    per[k].append(stages.get(k, 0.0))
                per["analysis"].append(t_an)
                walls.append(t_an + t_ty if mode == "live" else wall)
        results[mode] = {"stages": {k: (statistics.mean(per[k]), p95(per[k]), med(per[k])) for k in per},
                         "wall": (statistics.mean(walls), p95(walls), med(walls))}
        print(f"\n== {mode} ==   (ms per frame: mean / median / p95)")
        for k in STAGES + ("analysis",):
            m, q, md = results[mode]["stages"][k]
            note = ""
            if mode == "live" and k in ("units", "clocks"):
                note = "   (time still waiting for the pool after the hand was read)"
            print(f"  {k:9s} {m:7.2f} / {md:7.2f} / {q:7.2f}{note}")
        m, q, md = results[mode]["wall"]
        label = "sum of stages + clocks every frame" if mode == "serial" else "analysis wall incl. typing; units and clocks run in parallel with the hand"
        print(f"  {'TOTAL':9s} {m:7.2f} / {md:7.2f} / {q:7.2f}   ({label})")
    if has_live:
        c0 = analyze.SlotCache(len(cfg["slots"]))
        cold = []
        for img in imgs:
            for _ in range(5):
                c0.reset()
                t = time.perf_counter()
                analyze.analyze_window_image(img, cfg, live_ident, None, c0, pool, False)
                cold.append((time.perf_counter() - t) * 1000.0)
        print(f"\n  live, cold hand cache, no clocks: {statistics.mean(cold):.2f} ms mean (a new card in a slot costs this much once)")

    if a.capture:
        import mss
        from clash_recorder import window as win
        win.enable_dpi_awareness()
        rect = win.Rect(0, 0, 730, 1200)
        with win.new_capturer() as sct:
            ts = []
            for _ in range(60):
                t = time.perf_counter()
                win.grab(rect, sct)
                ts.append((time.perf_counter() - t) * 1000.0)
        results["capture_ms"] = (statistics.mean(ts), p95(ts))
        print(f"\ncapture 730x1200 (mss {mss.__version__}): {results['capture_ms'][0]:.2f} ms mean / {results['capture_ms'][1]:.2f} p95"
              " (the GDI grab waits for the next desktop composition, about one 60 Hz refresh)")
    if a.json:
        Path(a.json).write_text(json.dumps(results, indent=1), encoding="utf-8")
    if pool is not None:
        pool.shutdown()
    return 0


if __name__ == "__main__":
    sys.exit(main())
