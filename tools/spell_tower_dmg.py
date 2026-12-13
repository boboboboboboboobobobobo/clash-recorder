"""Measured tower damage per spell cast, from the logged rows (our casts that land on an alive enemy princess tower): the drop of that tower
in the first 3 s (HORIZONS[0]), median over casts with no other unit of ours within 4 tiles of the tower. Saved data only.

    python tools/spell_tower_dmg.py [--rows candidate/rows.jsonl.gz]   # writes data/brain/candidate/spell_tower_dmg.json
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

import brain_data as bd  # noqa: E402
import brain_feats as bf  # noqa: E402

OUT = ROOT / "data" / "brain" / "candidate" / "spell_tower_dmg.json"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--rows", default="candidate/rows.jsonl.gz")
    a = ap.parse_args(argv)
    kb = json.loads((ROOT / "cards.json").read_text(encoding="utf-8"))
    obs: dict = {}
    for r in bd.iter_rows(ROOT / "state" / "brain" / a.rows):
        p = r.get("play")
        if r["kind"] not in (0, 2) or not p or not p.get("card"):
            continue
        info = bf.card_info(p["card"], kb)
        if info["kind"] != "spell":
            continue
        ln = bf.lane_of(p["x"])
        tx, ty = bf.OWN_TOWER_XY[ln]
        ey = bf.mirror_y(ty)
        if math.hypot(p["x"] - tx, p["y"] - ey) / bf.TILE_PX > max(info["radius"], 1.0) + 1.5:
            continue
        fr = r["frame"]
        if (fr.get("towers_src") or {}).get("enemy_" + ln) == "destroyed" or not (fr.get("towers") or {}).get("enemy_" + ln):
            continue
        if any(u.get("team") == "friendly" and math.hypot(u["x"] - tx, u["y"] - ey) / bf.TILE_PX < 4.0 for u in fr.get("units") or []):
            continue
        d = r["lab"]["dmg"]["enemy_" + ln][0]
        if d is not None and not r["lab"]["rev"].get("enemy_" + ln):
            obs.setdefault(p["card"], []).append(float(d))
    out = {}
    for c, v in sorted(obs.items()):
        pos = [x for x in v if x > 0]
        if len(pos) >= 3:
            out[c] = {"tower_dmg": round(float(np.median(pos)), 1), "n": len(pos), "n_all": len(v),
                      "table": bf.card_info(c, kb)["tower_dmg"]}
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(out, indent=1), encoding="utf-8")
    print(json.dumps(out, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
