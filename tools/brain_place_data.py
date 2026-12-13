"""Rows for brain_place from the pushes tools/brain_defense_data.py already extracted (state/brain/defense_pushes.jsonl.gz).

Keeps pushes answered by a troop or building (no spells) with at least one push unit at the answer time. Each row: the push, the card, the
drop tile (col, row), targets dmg (tower hp taken) and survivors (our units left in the lane after the push).

    python tools/brain_place_data.py         # prints counts
"""
from __future__ import annotations

import gzip
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
import brain_place as bp  # noqa: E402
from clash_recorder import tiles as T  # noqa: E402

PUSHES = ROOT / "state" / "brain" / "defense_pushes.jsonl.gz"


def load_kb() -> dict | None:
    try:
        return json.loads((ROOT / "cards.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def load_rows(kb=None, path: Path = PUSHES) -> list:
    out = []
    with gzip.open(path, "rt", encoding="utf-8") as f:
        for line in f:
            r = json.loads(line)
            a = r.get("answer")
            if not a or not a.get("card") or not r.get("push") or bp.kind(a["card"], kb) == "spell":
                continue
            if not isinstance(a.get("x"), (int, float)) or not isinstance(a.get("y"), (int, float)):
                continue
            col, row = T.ref_to_tile(float(a["x"]), float(a["y"]))
            if row < T.RIVER_ROWS[1]:
                continue                                   # dropped on the enemy side: not a defensive placement
            r["card"], r["col"], r["row"] = a["card"], float(col), float(row)
            out.append(r)
    return out


def main() -> int:
    kb = load_kb()
    R = load_rows(kb)
    from collections import Counter
    print(len(R), "rows,", len({r["name"] for r in R}), "matches")
    print(Counter(bp.kind(r["card"], kb) for r in R))
    print(Counter(r["card"] for r in R).most_common(12))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
