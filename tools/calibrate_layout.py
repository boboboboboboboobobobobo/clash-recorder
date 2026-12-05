"""Print the detected layout of saved frames and measure reading accuracy at other window shapes.

  python tools/calibrate_layout.py frame1.png frame2.jpg      detected viewport, strip offset, arena shift per frame
  python tools/calibrate_layout.py --synthetic                standard battle fixtures re-shaped to 8 aspects (0.50 to 0.78),
                                                              elixir / hand / towers / units against the standard shape

The synthetic frames come from `layout.reshape_like_game` (measured viewport behaviour, pixels re-scaled): they check geometry
and resampling, not any change the game itself makes. Real frames at other shapes: tests/fixtures/shapes."""
from __future__ import annotations

import argparse
import glob
import json
import sys
from pathlib import Path

import cv2

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from clash_recorder.analyze import analyze_window_image  # noqa: E402
from clash_recorder.identify import Identifier  # noqa: E402
from clash_recorder.layout import detect_layout, reshape_like_game  # noqa: E402

SHAPES = [(577, 1154), (600, 1154), (624, 1154), (660, 1154), (701, 1154), (760, 1154), (830, 1154), (900, 1154), (500, 1154), (701, 900)]


def compare(a, b, tol_px=10.0):
    """(elixir ok, hand ok, tower ok, unit matches, unit total) of reading b against reading a (the standard shape)."""
    el = (a.elixir is None and b.elixir is None) or (a.elixir is not None and b.elixir is not None and abs(a.elixir - b.elixir) <= 0.3)
    hand = [s.name for s in a.slots] == [s.name for s in b.slots]
    keys = set(a.towers) | set(b.towers)
    tw = sum(1 for k in keys if (a.towers.get(k) is None) == (b.towers.get(k) is None)
             and (a.towers.get(k) is None or abs(a.towers[k] - b.towers[k]) <= 0.04))
    un = sum(1 for u in a.units if any(abs(u["x"] - v["x"]) <= tol_px and abs(u["y"] - v["y"]) <= tol_px and u["team"] == v["team"] for v in b.units))
    return el, hand, tw, len(keys), un, len(a.units)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("frames", nargs="*")
    ap.add_argument("--synthetic", action="store_true")
    args = ap.parse_args()
    cfg = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
    for f in args.frames:
        im = cv2.imread(f)
        lay = detect_layout(im)
        print(f, None if lay is None else lay.as_dict())
    if args.synthetic:
        ident = Identifier(ROOT / "exemplars", cfg["slot_inner_margin"])
        sources = sorted(glob.glob(str(ROOT / "tests/fixtures/shapes/battle_std730*.jpg")))
        base = [(f, analyze_window_image(cv2.imread(f), cfg, ident)) for f in sources]
        print("shape      aspect  elixir  hand  towers  units   (over", len(base), "standard battle frames)")
        for w, h in SHAPES:
            tot = [0, 0, 0, 0, 0, 0, 0]
            for f, a in base:
                im = cv2.imread(f)
                fr = reshape_like_game(im, w, h)
                lay = detect_layout(fr)
                b = analyze_window_image(lay.rectify(fr), cfg, ident)
                el, hand, tw, tn, un, ut = compare(a, b)
                for i, v in enumerate((el, hand, tw, tn, un, ut, 1)):
                    tot[i] += int(v)
            print(f"{w}x{h}  {w / h:.3f}  {tot[0]}/{tot[6]}  {tot[1]}/{tot[6]}  {tot[2]}/{tot[3]}  {tot[4]}/{tot[5]}")


if __name__ == "__main__":
    main()
