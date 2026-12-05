"""End-to-end latency of the recorder loop (frame returned by the screen grab -> state visible to a reader), offline.

    python tools/measure_latency.py [--seconds 12] [--hz 30] [--sync] [--package-dir DIR] [--frames GLOB]

The real recorder is NOT started and the game window is not touched. The window functions of
`clash_recorder.window` are replaced by fakes that serve saved battle frames (a new frame every 0.5 s, so the hand
cache sees both repeats and changes) and make each grab block until the next tick of a 60 Hz "compositor",
which is what a GDI grab of the live window does (measured 14 to 17 ms at any region size). The real
recorder loop then runs on real time in a thread, and this script polls state/latest.json (and fast.json when the
recorder writes it) every few milliseconds, from a separate process, like the executor does, noting for each new state how old the frame behind it is.

`--package-dir` measures another copy of the package (the pre-optimisation one); `--sync` runs the current
loop without the capture thread. Numbers are for this PC while it was doing other things as well.
"""
from __future__ import annotations

import argparse
import glob
import inspect
import json
import statistics
import sys
import tempfile
import threading
import time
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def reader_main(out: Path, seconds: float, poll_ms: float, dest: Path) -> int:
    """Separate process: poll latest.json and fast.json like the executor does (but faster) and log what it sees."""
    rows = []
    end = time.time() + seconds
    last = {"latest.json": None, "fast.json": None}
    while time.time() < end:
        for name in ("latest.json", "fast.json"):
            try:
                raw = (out / name).read_bytes()
            except OSError:
                continue
            now = time.time()
            try:
                st = json.loads(raw)
            except ValueError:
                continue
            key = st.get("capture_wall", st.get("wall"))
            if st.get("status") == "ok" and st.get("in_match") and key != last[name]:
                last[name] = key
                rows.append({"file": name, "read": now, "key": key, "has_cw": "capture_wall" in st, "latency_ms": st.get("latency_ms"),
                             "loop_ms": st.get("loop_ms"), "timing": st.get("timing_ms"), "t": st.get("t")})
        time.sleep(poll_ms / 1000.0)
    dest.write_text(json.dumps(rows), encoding="utf-8")
    return 0


def main() -> int:
    if len(sys.argv) > 1 and sys.argv[1] == "--reader":
        return reader_main(Path(sys.argv[2]), float(sys.argv[3]), float(sys.argv[4]), Path(sys.argv[5]))
    ap = argparse.ArgumentParser()
    ap.add_argument("--seconds", type=float, default=12.0)
    ap.add_argument("--hz", type=float, default=None, help="recorder target rate (default: its own default, 10 for the old loop)")
    ap.add_argument("--sync", action="store_true")
    ap.add_argument("--newest", action="store_true", help="threaded loop analyses the newest frame at once (max_frame_age_s=None)")
    ap.add_argument("--poll-ms", type=float, default=3.0, help="how often the reader process polls the state files")
    ap.add_argument("--vsync-hz", type=float, default=60.0)
    ap.add_argument("--package-dir", default=str(ROOT))
    ap.add_argument("--frames", default=str(ROOT / "state" / "ends" / "*last_hud.jpg"))
    ap.add_argument("--n", type=int, default=11)
    a = ap.parse_args()

    sys.path.insert(0, a.package_dir)
    import cv2
    from clash_recorder import analyze, recorder
    from clash_recorder.window import Rect

    cfg = analyze.load_config(ROOT / "config.json")
    imgs = [cv2.imread(f) for f in sorted(glob.glob(a.frames))[: a.n]]
    imgs = [i for i in imgs if i is not None]
    h, w = imgs[0].shape[:2]
    threaded_param = "threaded" in inspect.signature(recorder.run).parameters
    hz = a.hz if a.hz is not None else (30.0 if threaded_param else 10.0)

    tick = 1.0 / a.vsync_hz
    epoch = time.time()
    grabs: list[tuple[float, float]] = []       # (grab call time, grab return time), both time.time()
    t0 = time.time()

    class Cap:
        def __enter__(self):
            return self

        def __exit__(self, *e):
            return False

    def fake_grab(rect, sct):
        call = time.time()
        nxt = epoch + (int((call - epoch) / tick) + 1) * tick           # block until the next compositor tick
        time.sleep(max(0.0, nxt - call))
        ret = time.time()
        grabs.append((call, ret))
        return imgs[int((ret - t0) / 0.5) % len(imgs)].copy()

    win = recorder.win
    win.enable_dpi_awareness = lambda: None
    win.find_window = lambda *x, **k: 1
    win.get_rect = lambda hwnd: Rect(0, 0, w, h)
    win.is_covered = lambda hwnd, rect: False
    win.new_capturer = lambda: Cap()
    win.grab = fake_grab
    win.user32 = types.SimpleNamespace(IsWindow=lambda hwnd: True, IsIconic=lambda hwnd: False,
                                       GetSystemMetrics=lambda i: 1920 if i == 0 else 1200)

    out = Path(tempfile.mkdtemp(prefix="latency_"))
    kw = {"threaded": not a.sync} if threaded_param else {}
    if threaded_param and a.newest:
        kw["max_frame_age_s"] = None
    th = threading.Thread(target=lambda: recorder.run(cfg, out, ROOT / "exemplars", hz, **kw), daemon=True)
    th.start()

    import subprocess
    dest = out / "reader.json"
    proc = subprocess.Popen([sys.executable, "-I", str(Path(__file__).resolve()), "--reader", str(out),
                             str(a.seconds + 2.0), str(a.poll_ms), str(dest)])
    time.sleep(a.seconds + 2.0)
    proc.wait(timeout=30)
    skip_until = t0 + 2.0                               # let the models load and the match start
    rows = [r for r in json.loads(dest.read_text(encoding="utf-8")) if r["read"] >= skip_until]
    lat, fastlat, wall_list, state_times, stage_rows, lat_self = [], [], [], [], [], []
    for r in rows:
        if r["has_cw"]:
            frame_ret = r["key"]                                      # recorder's own grab-return timestamp
        else:
            cands = [g for c, g in grabs if g >= r["key"] - 0.001]    # old loop stamps the time BEFORE the grab
            frame_ret = cands[0] if cands else r["key"]
        age = (r["read"] - frame_ret) * 1000.0
        if r["file"] == "fast.json":
            fastlat.append(age)
            continue
        lat.append(age)
        state_times.append(r["read"])
        wall_list.append(r["loop_ms"] or 0)
        if r["latency_ms"] is not None:
            lat_self.append(r["latency_ms"])
        if r["timing"]:
            stage_rows.append(r["timing"])

    def q(xs, p):
        xs = sorted(xs)
        return xs[min(len(xs) - 1, int(len(xs) * p))]

    def line(name, xs):
        print(f"  {name:34s} n={len(xs):4d}  mean {statistics.mean(xs):6.1f}  median {statistics.median(xs):6.1f}"
              f"  p95 {q(xs, 0.95):6.1f}  max {max(xs):6.1f}")

    print(f"package {Path(recorder.__file__).parent}, mode {'threaded' if (threaded_param and not a.sync) else 'sync'}, "
          f"target {hz:g} Hz, vsync {a.vsync_hz:g} Hz, frames {len(imgs)} of {w}x{h}")
    if len(state_times) < 3:
        print("too few states were written; nothing to report")
        return 1
    span = state_times[-1] - state_times[0]
    print(f"  states seen {len(state_times)} in {span:.1f} s = {len(state_times) / span:.1f} Hz (polled every 3 ms by a separate process; a state replaced between polls is missed)")
    line("age of frame when latest.json read (ms)", lat)
    if lat_self:
        line("latency_ms (grab -> serialised)", lat_self)
    if fastlat:
        line("age of frame when fast.json read (ms)", fastlat)
    line("loop_ms (pick-up -> serialised)", wall_list)
    if stage_rows:
        print("  mean per-stage ms of the analysed frame:",
              {k: round(statistics.mean(r[k] for r in stage_rows if k in r), 2) for k in stage_rows[0]})
    return 0


if __name__ == "__main__":
    sys.exit(main())
