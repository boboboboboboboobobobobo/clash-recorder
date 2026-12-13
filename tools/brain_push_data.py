"""Push-or-hold moments from the play-scorer rows (saved data only).

    python tools/brain_push_data.py      # needs state/brain/rows.jsonl.gz (tools/brain_data.py); writes state/brain/push_moments.jsonl.gz

A PUSH moment: one of our logged plays (kind 0 / 2) of a win condition (brain_push.is_wc); its support is our next play within
brain_push.SUPPORT_S s in the same lane that is a troop and not a win condition. A HOLD moment: a quiet sample (kind 1, no play of ours
within 2.5 s) with a win condition in hand that we could afford. Only rows with all four tower labels at 20 s.
Labels (20 s, tools/brain_data.py: 5-frame medians, misread towers count 0): dealt, taken, net = dealt - taken (hp); win (match result).
"""
from __future__ import annotations

import collections
import gzip
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

import brain_data as bd  # noqa: E402
import brain_push as bp  # noqa: E402

SRC = ROOT / "state" / "brain" / "rows.jsonl.gz"
OUT = ROOT / "state" / "brain" / "push_moments.jsonl.gz"
H = 20


def labels(lab: dict) -> dict | None:
    k = bd.HORIZONS.index(H)
    d = {}
    for tw in bd.TOWERS:
        v = lab["dmg"][tw][k]
        if v is None:
            return None
        d[tw] = 0.0 if lab["rev"].get(tw) else float(v)
    dealt = d["enemy_left"] + d["enemy_right"]
    taken = d["your_left"] + d["your_right"]
    return {"dealt": dealt, "taken": taken, "net": dealt - taken}


def moments(rows: list, kb: dict) -> list:
    by_m = collections.defaultdict(list)
    for r in rows:
        if r["kind"] in (0, 1, 2):
            by_m[r["name"]].append(r)
    out = []
    for name, rs in by_m.items():
        rs.sort(key=lambda r: r["t"])
        plays = [r for r in rs if r["kind"] in (0, 2) and r.get("play")]
        for r in rs:
            fr = r["frame"]
            lb = labels(r["lab"])
            if lb is None:
                continue
            el = fr.get("elixir")
            if r["kind"] in (0, 2):
                c = r["play"]["card"]
                if not bp.is_wc(c, kb):
                    continue
                ln = bp.lane_of(r["play"]["x"])
                sup = None
                for q in plays:
                    if r["t"] < q["t"] <= r["t"] + bp.SUPPORT_S and bp.lane_of(q["play"]["x"]) == ln:
                        qc = q["play"]["card"]
                        if qc and not bp.is_wc(qc, kb) and not bp.bdf.prof(qc, kb)["spell"] and not bp.bdf.prof(qc, kb)["building"]:
                            sup = qc
                            break
                push = {"card": c, "x": r["play"]["x"], "y": r["play"]["y"], "support": sup}
            else:
                hand = [h["card"] for h in fr.get("hand") or []]
                aff = [c for c in hand if bp.is_wc(c, kb) and isinstance(el, (int, float)) and bp.bdf.prof(c, kb)["cost"] <= el + 1e-6]
                if not aff:
                    continue
                push = None
            out.append({"name": name, "t": r["t"], "kind": r["kind"], "frame": fr, "push": push, "win": r["win"], **lb})
    return out


def main() -> int:
    kb = json.loads((ROOT / "cards.json").read_text(encoding="utf-8"))
    rows = list(bd.iter_rows(SRC))
    M = moments(rows, kb)
    with gzip.open(OUT, "wt", encoding="utf-8") as f:
        for m in M:
            f.write(json.dumps(m, separators=(",", ":")) + "\n")
    n_p = sum(m["push"] is not None for m in M)
    print("moments %d (push %d, of which supported %d; hold %d) from %d matches -> %s" % (
        len(M), n_p, sum(1 for m in M if m["push"] and m["push"]["support"]), len(M) - n_p, len({m["name"] for m in M}),
        OUT.relative_to(ROOT)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
