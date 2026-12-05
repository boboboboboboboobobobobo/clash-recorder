"""Tower health lost per (enemy card, our first answer card), measured on the archived matches.

    python tools/learn_matchups.py [--since WALL] [--out data/learned_matchups.json]

An episode starts when an enemy unit is on our half of a lane (y >= 386) after 8 s without one. The enemy card is the most expensive typed card seen
in that lane in the next 4 s; our answer is the FIRST card the executor played from 2.5 s before to 6 s after; the cost is the lane tower's health
lost in the 20 s after the start. Read-only on state/; writes one JSON file.
"""
from __future__ import annotations

import argparse
import bisect
import collections
import json
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RIVER_Y, NEAR_Y, MID_X = 386, 330, 290


def _rows(p: Path) -> list[dict]:
    out = []
    if p.exists():
        for line in p.read_bytes().decode("utf-8", "replace").splitlines():
            try:
                out.append(json.loads(line))
            except ValueError:
                pass
    return out


def lane(x: float) -> str:
    return "left" if x < MID_X else "right"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--since", type=float, default=0.0)
    ap.add_argument("--out", type=Path, default=ROOT / "data" / "learned_matchups.json")
    a = ap.parse_args()
    cards = json.loads((ROOT / "cards.json").read_text(encoding="utf-8")).get("cards", {})
    allc = {}
    try:
        for c in json.loads((ROOT / "data" / "cards_all.json").read_text(encoding="utf-8")).get("cards", []):
            allc[c.get("name")] = c.get("cost")
    except Exception:       # noqa: BLE001
        pass

    def cost(name: str) -> float:
        return float((cards.get(name) or {}).get("cost") or allc.get(name) or 3)

    ex = [r for r in _rows(ROOT / "state" / "exec_log.jsonl") if r.get("event") == "batch" and not r.get("dry_run") and r.get("wall", 0) >= a.since]
    exw = [r["wall"] for r in ex]
    table: dict = collections.defaultdict(list)
    n_matches = n_ep = 0
    for m in _rows(ROOT / "state" / "matches" / "index.jsonl"):
        if (m.get("wall_start") or 0) < a.since:
            continue
        d = ROOT / "state" / "matches" / m["path"]
        try:
            w0 = json.loads((d / "summary.json").read_text(encoding="utf-8"))["wall_start"]
        except Exception:       # noqa: BLE001
            continue
        un, tl = _rows(d / "units.jsonl"), _rows(d / "timeline.jsonl")
        if not un or not tl or w0 is None:
            continue
        n_matches += 1
        tt, ut = [r["t"] for r in tl], [r["t"] for r in un]

        def hp(t: float, k: str):
            v = (tl[min(len(tl) - 1, bisect.bisect(tt, t))].get("towers_abs") or {}).get(k)
            return v if isinstance(v, (int, float)) else None

        last = {"left": -99.0, "right": -99.0}
        for j, r in enumerate(un):
            for ln in ("left", "right"):
                if not any(u["team"] == "enemy" and not u.get("stale") and u["y"] >= RIVER_Y and lane(u["x"]) == ln for u in r["units"]):
                    continue
                t0, fresh = r["t"], r["t"] - last[ln] >= 8.0
                last[ln] = r["t"]
                if not fresh:
                    continue
                types = set()
                for q in un[j:bisect.bisect(ut, t0 + 4.0)]:
                    types |= {u["type"] for u in q["units"] if u["team"] == "enemy" and not u.get("stale") and u.get("type")
                              and u["y"] >= NEAR_Y and lane(u["x"]) == ln}
                if not types:
                    continue
                enemy = max(types, key=cost)
                first = None
                for q in ex[bisect.bisect(exw, w0 + t0 - 2.5):]:
                    if q["wall"] - w0 - t0 > 6.0:
                        break
                    first = next((p.get("card") for p in q["plays"] if p.get("card")), None)
                    if first:
                        break
                h0, h1 = hp(t0, "your_" + ln), hp(t0 + 20.0, "your_" + ln)
                if first is None or h0 is None or h1 is None or h0 <= 0:
                    continue
                table[(enemy, first)].append(max(0.0, h0 - h1))
                n_ep += 1
    out: dict = {"_provenance": f"tools/learn_matchups.py: {n_ep} episodes from {n_matches} archived matches; lane tower health lost in the 20 s after an "
                                "enemy card reached our half, by our first answer card. Small samples: use n.", "matchups": {}}
    for (enemy, card), v in sorted(table.items()):
        out["matchups"].setdefault(enemy, {})[card] = {"n": len(v), "avg_loss": round(statistics.mean(v)), "median_loss": round(statistics.median(v))}
    a.out.write_text(json.dumps(out, indent=1), encoding="utf-8")
    print(f"{n_ep} episodes, {n_matches} matches -> {a.out}")
    for enemy, row in sorted(out["matchups"].items(), key=lambda kv: -sum(x["n"] for x in kv[1].values())):
        big = {c: x for c, x in row.items() if x["n"] >= 8}
        if len(big) >= 2:
            print(f"{enemy:16s}", " | ".join(f"{c} n={x['n']} avg={x['avg_loss']} med={x['median_loss']}" for c, x in sorted(big.items(), key=lambda kv: kv[1]["avg_loss"])))
    return 0


if __name__ == "__main__":
    sys.exit(main())
