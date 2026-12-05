from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import cv2

from .analyze import analyze_window_image, load_config
from . import vision as v

ROOT = Path(__file__).resolve().parent.parent


def _overlay(img, cfg):
    ref = tuple(cfg["ref_size"])
    size = (img.shape[1], img.shape[0])
    boxes = [("bar", cfg["elixir_bar"]["roi"]), ("icon", cfg["battle_hud_icon"]["roi"])]
    boxes += [(f"slot{i}", b) for i, b in enumerate(cfg["slots"])]
    out = img.copy()
    for name, b in boxes:
        x0, y0, x1, y1 = v.scale_box(tuple(b), ref, size)
        cv2.rectangle(out, (x0, y0), (x1, y1), (0, 255, 255), 1)
        cv2.putText(out, name, (x0, max(10, y0 - 3)), cv2.FONT_HERSHEY_SIMPLEX, 0.35, (0, 255, 255), 1)
    return out


def main() -> int:
    p = argparse.ArgumentParser(prog="clash_recorder")
    p.add_argument("--config", type=Path, default=ROOT / "config.json")
    sub = p.add_subparsers(dest="cmd", required=True)

    r = sub.add_parser("run", help="watch the live game window and keep state/ files current")
    r.add_argument("--out", type=Path, default=ROOT / "state")
    r.add_argument("--exemplars", type=Path, default=ROOT / "exemplars")
    r.add_argument("--hz", type=float, default=30.0,
                   help="target analysis rate; frames are grabbed continuously and the newest one is analysed")
    r.add_argument("--sync", action="store_true", help="grab and analyse in one thread (the old behaviour)")
    r.add_argument("--newest", action="store_true",
                   help="analyse the newest grabbed frame at once even if it is a few ms old: higher update rate, slightly older states")

    a = sub.add_parser("analyze", help="analyze a saved image of the game window")
    a.add_argument("image", type=Path)
    a.add_argument("--window", help="x0,y0,x1,y1 of the game window inside the image")

    m = sub.add_parser("summarize", help="print a per-match summary from the state files")
    m.add_argument("--state", type=Path, default=ROOT / "state")

    s = sub.add_parser("snapshot", help="grab the live window once and save an ROI overlay")
    s.add_argument("--out", type=Path, default=ROOT / "state")

    args = p.parse_args()
    if getattr(args, "hz", 1.0) <= 0:
        p.error("--hz must be greater than 0")
    cfg = load_config(args.config)

    if args.cmd == "run":
        from .recorder import run
        # other programs (a test run, a simulation, a browser) starved the recorder: on 2026-11-27 five matches in a row had
        # ~100 frames each arriving 0.6 to 1 s late. Run above normal priority so the recorder is scheduled first.
        if cfg.get("process_priority", "above_normal") != "normal":
            try:
                import ctypes
                k32 = ctypes.windll.kernel32
                k32.GetCurrentProcess.restype = ctypes.c_void_p
                k32.SetPriorityClass.argtypes = [ctypes.c_void_p, ctypes.c_uint]
                k32.SetPriorityClass(k32.GetCurrentProcess(), 0x00000080 if cfg.get("process_priority") == "high" else 0x00008000)
            except Exception:
                pass
        try:
            run(cfg, args.out, args.exemplars, args.hz, threaded=not args.sync,
                max_frame_age_s=None if args.newest else 0.004)
        except KeyboardInterrupt:
            print("stopped")
        return 0

    if args.cmd == "analyze":
        img = cv2.imread(str(args.image))
        if img is None:
            print(f"cannot read {args.image}", file=sys.stderr)
            return 2
        if args.window:
            x0, y0, x1, y1 = (int(t) for t in args.window.split(","))
            img = img[y0:y1, x0:x1]
        rd = analyze_window_image(img, cfg)
        print(json.dumps({
            "in_battle_hud": rd.in_battle_hud, "hud_magenta": round(rd.hud_magenta, 3),
            "elixir": None if rd.elixir is None else round(rd.elixir, 2),
            "slots": [{"empty": s.empty, "hash": None if s.hash is None else v.hash_hex(s.hash)} for s in rd.slots],
        }, indent=2))
        return 0

    if args.cmd == "summarize":
        from .summary import read_jsonl, summarize_all
        out = summarize_all(read_jsonl(args.state / "events.jsonl"), read_jsonl(args.state / "timeline.jsonl"))
        print(json.dumps(out, indent=2))
        return 0

    if args.cmd == "snapshot":
        from . import window as win
        win.enable_dpi_awareness()
        hwnd = win.find_window(cfg["window_title_contains"], cfg["window_title_excludes"])
        if hwnd is None:
            print("window not found", file=sys.stderr)
            return 2
        rect = win.get_rect(hwnd)
        assert rect is not None
        if win.is_covered(hwnd, rect):
            print("the game window is covered by another window; bring it to the front and retry",
                  file=sys.stderr)
            return 3
        args.out.mkdir(parents=True, exist_ok=True)
        with win.new_capturer() as sct:
            img = win.grab(rect, sct)
        cv2.imwrite(str(args.out / "snapshot.png"), img)
        cv2.imwrite(str(args.out / "snapshot_overlay.png"), _overlay(img, cfg))
        print(f"window '{win.window_title(hwnd)}' {rect.width}x{rect.height} at ({rect.left},{rect.top}); "
              f"wrote snapshot.png and snapshot_overlay.png to {args.out}")
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(main())
