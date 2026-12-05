"""Link every saved enemy-unit crop (state/unit_crops*/<run>_m<match>_t<t*10>_<k>.png) back to the detection row it was cut from.

recorder.py saves a crop for an enemy unit when its (x//30, y//30, t//4) cell is new for the run (cell set is per RUN, not per match),
at most 300 per run, while writing a units.jsonl row. Replaying that rule over state/units.jsonl gives, per crop file, the recorded
unit dict (position, hp, type, type_p, stale, track_id, ...). A link is accepted only when the reconstructed file name exists.
"""
from __future__ import annotations

import collections
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def link(runs: list[str] | None = None, state: Path | None = None) -> dict[str, dict]:
    state = state or ROOT / "state"
    existing = {p.name for p in (state / "unit_crops").glob("*.png")}
    rows: dict[str, list] = collections.defaultdict(list)
    for line in open(state / "units.jsonl", encoding="utf-8"):
        try:
            r = json.loads(line)
        except ValueError:
            continue
        if runs is None or r.get("run") in runs:
            rows[r.get("run")].append(r)
    out: dict[str, dict] = {}
    for run, rs in rows.items():
        seen: set = set()
        saved = 0
        for r in rs:
            t = r["t"]
            for ui, d in enumerate(r["units"]):
                cell = (int(d["x"] // 30), int(d["y"] // 30), int(t // 4))
                if d["team"] == "enemy" and cell not in seen and saved < 300:
                    seen.add(cell)
                    saved += 1
                    fn = f"{run}_m{r['match']}_t{int(t * 10):05d}_{saved}.png"
                    if fn in existing:
                        out[fn] = {"run": run, "match": r["match"], "t": t, "unit": d, "n_units": len(r["units"])}
    return out


if __name__ == "__main__":
    L = link()
    print(len(L), "crops linked")
