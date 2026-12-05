"""Passive audit sniffer: copies state/last_frame.jpg + state/latest.json (same moment) into state/audit_snaps/ whenever the
frame file changes. Reads files only; never touches the recorder or the game window. Usage:
    python tools/audit_snap.py [--seconds 600] [--every 0.5] [--max 1500]
Each snapshot is <stamp>_<n>.jpg + <stamp>_<n>.json, the pair that the audit tools (audit_towers.py, audit_perception.py) compare:
the frame is the recorder's rectified 730x1200 canvas (what the readers saw), latest.json what it published for that frame.
"""
from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

STATE = Path(__file__).resolve().parent.parent / "state"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seconds", type=float, default=600)
    ap.add_argument("--every", type=float, default=0.5)
    ap.add_argument("--max", type=int, default=1500)
    a = ap.parse_args()
    out = STATE / "audit_snaps"
    out.mkdir(exist_ok=True)
    last, n = None, 0
    t_end = time.time() + a.seconds
    stamp = time.strftime("%Y%m%d-%H%M%S")
    while time.time() < t_end and n < a.max:
        try:
            f = STATE / "last_frame.jpg"
            m = f.stat().st_mtime_ns
            if m != last:
                last = m
                data = f.read_bytes()
                js = (STATE / "latest.json").read_text(encoding="utf-8")
                json.loads(js)
                (out / f"{stamp}_{n:05d}.jpg").write_bytes(data)
                (out / f"{stamp}_{n:05d}.json").write_text(js, encoding="utf-8")
                n += 1
        except (OSError, ValueError):
            pass
        time.sleep(a.every)
    print("snapshots:", n)


if __name__ == "__main__":
    main()
