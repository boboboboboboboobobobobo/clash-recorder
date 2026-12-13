"""Offline scan of the match archives with clash_recorder/spells.py.

    python tools/spell_scan.py [--limit N] [--signals tower,area] [--out state/spell_scan.json] [--match NAME]

1. VALIDATION on our own spells (side="own"): our card_played Arrows / Fireball / Zap are ground truth. The recorder logs
   card_played ~2.7 s before the hit lands (measured: the lag histogram of enemy-unit hits after our Arrows peaks at
   2.4-3.2 s), so a detection matches a play when it falls in [t + LAG_LO, t + LAG_HI].
     recall    = own spells with a matching detection / own spells
     precision = detections inside some own-spell window / all detections
     chance    = the same recall with every play shifted by +SHIFT_S (windows with no spell of ours): what luck alone gives
2. ENEMY (side="enemy"): spells inferred per match, elixir they add, and the opponent's seen spending vs a regen budget
   (5 + 1/2.8 s, 1/1.4 s after 120 s; the 10 cap ignored, so this is an upper bound).
Only matches whose units carry track_id (newer archives) are used: the area signal needs tracks.
"""
from __future__ import annotations

import argparse
import json
import statistics
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from clash_recorder import spells  # noqa: E402

OWN_SPELLS = {"Arrows", "Fireball", "Zap", "Rocket", "The Log", "Giant Snowball", "Poison", "Earthquake", "Lightning", "Tornado"}
LAG_LO, LAG_HI = 2.0, 3.6
SHIFT_S = 7.0


def regen_budget(duration: float) -> float:
    return 5.0 + min(duration, 120.0) / 2.8 + max(0.0, duration - 120.0) / 1.4


def load_match(d: Path):
    try:
        ev = [json.loads(l) for l in open(d / "events.jsonl", encoding="utf-8")]
        tl = [json.loads(l) for l in open(d / "timeline.jsonl", encoding="utf-8")]
        un = [json.loads(l) for l in open(d / "units.jsonl", encoding="utf-8")]
    except Exception:
        return None
    if not any("track_id" in u for r in un[:400] for u in r.get("units") or []):
        if not any("track_id" in u for r in un for u in r.get("units") or []):
            return None
    try:
        summ = json.loads((d / "summary.json").read_text(encoding="utf-8"))
    except Exception:
        summ = {}
    return ev, spells.merge_frames(tl, un), summ


def match_score(dets: list[dict], plays: list[float], shift: float = 0.0) -> tuple[int, int]:
    """(plays with a detection in their window, detections inside any window)."""
    ps = [p + shift for p in plays]
    hit = sum(1 for p in ps if any(p + LAG_LO <= d["t"] <= p + LAG_HI for d in dets))
    inw = sum(1 for d in dets if any(p + LAG_LO <= d["t"] <= p + LAG_HI for p in ps))
    return hit, inw


def main(argv=None) -> dict:
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--signals", default="area")
    ap.add_argument("--match", default="")
    ap.add_argument("--out", default=str(ROOT / "state" / "spell_scan.json"))
    a = ap.parse_args(argv)
    sig = tuple(s for s in a.signals.split(",") if s)
    dirs = sorted(p for p in (ROOT / "state" / "matches").glob("*/*") if p.is_dir() and (not a.match or a.match in p.name))
    if a.limit:
        dirs = dirs[-a.limit:]
    own = Counter()
    per_sig = Counter()
    card_ok = Counter()
    enemy_rows = []
    seen_wall = set()
    for d in dirs:
        m = load_match(d)
        if m is None:
            continue
        ev, frames, summ = m
        wall = summ.get("wall_start")
        if wall is not None:
            if wall in seen_wall:
                continue
            seen_wall.add(wall)
        own_plays = [(e["t"], e["card"]) for e in ev if e.get("type") == "card_played" and e.get("card") in OWN_SPELLS]
        our_deck = sorted({e.get("card") for e in ev if e.get("type") == "card_played" and e.get("card") in spells.SPELLS})
        # ---- validation (mirror) ----
        dets = spells.scan(frames, side="own", deck=our_deck or None, signals=sig)
        pt = [t for t, _ in own_plays]
        h, i = match_score(dets, pt)
        hs, _ = match_score(dets, pt, SHIFT_S)
        own.update(plays=len(pt), dets=len(dets), hit=h, inwin=i, chance_hit=hs, dur=frames[-1]["t"] if frames else 0, matches=1)
        for dd in dets:
            ok = any(p + LAG_LO <= dd["t"] <= p + LAG_HI for p in pt)
            per_sig[(dd["signal"], "det")] += 1
            per_sig[(dd["signal"], "in")] += int(ok)
            for p, c in own_plays:
                if p + LAG_LO <= dd["t"] <= p + LAG_HI:
                    card_ok["n"] += 1
                    card_ok["ok"] += int(dd["card"] == c)
                    break
        # ---- enemy ----
        deploys = [e for e in ev if e.get("type") == "enemy_deploy"]
        eplays = [(e["t"], e.get("card") or "?") for e in deploys]
        edets = spells.scan(frames, side="enemy", plays=eplays, signals=sig)
        dur = float(summ.get("duration_s") or (frames[-1]["t"] if frames else 0))
        seen = sum(float(e.get("assumed_cost") or 0) for e in deploys)
        added = sum(x["cost"] for x in edets)
        enemy_rows.append({"match": d.name, "dur": round(dur, 1), "n_spells": len(edets), "added_elixir": added,
                           "seen_elixir": seen, "budget": round(regen_budget(dur), 1),
                           "cards": dict(Counter(x["card"] for x in edets)), "signals": dict(Counter(x["signal"] for x in edets))})
    res: dict = {"signals": list(sig), "lag_window": [LAG_LO, LAG_HI]}
    if own["plays"]:
        res["own"] = {"matches": own["matches"], "own_spells": own["plays"], "detections": own["dets"],
                      "recall": round(own["hit"] / own["plays"], 3), "precision": round(own["inwin"] / max(1, own["dets"]), 3),
                      "chance_recall": round(own["chance_hit"] / own["plays"], 3),
                      "window_share_of_time": round(own["plays"] * (LAG_HI - LAG_LO) / max(1, own["dur"]), 3),
                      "card_label_acc": round(card_ok["ok"] / max(1, card_ok["n"]), 3), "card_label_n": card_ok["n"],
                      "by_signal": {s: {"det": per_sig[(s, "det")], "precision": round(per_sig[(s, "in")] / max(1, per_sig[(s, "det")]), 3)}
                                    for s in sig}}
    if enemy_rows:
        n = len(enemy_rows)
        cov0 = [r["seen_elixir"] / r["budget"] for r in enemy_rows if r["budget"] > 0]
        cov1 = [(r["seen_elixir"] + r["added_elixir"]) / r["budget"] for r in enemy_rows if r["budget"] > 0]
        tot = Counter()
        for r in enemy_rows:
            tot.update(r["cards"])
        res["enemy"] = {"matches": n, "spells_per_match_mean": round(sum(r["n_spells"] for r in enemy_rows) / n, 2),
                        "spells_per_match_median": statistics.median(r["n_spells"] for r in enemy_rows),
                        "added_elixir_per_match_mean": round(sum(r["added_elixir"] for r in enemy_rows) / n, 2),
                        "coverage_seen_mean": round(statistics.mean(cov0), 3),
                        "coverage_with_spells_mean": round(statistics.mean(cov1), 3), "cards": dict(tot.most_common())}
        res["enemy_matches"] = enemy_rows
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps(res, indent=1), encoding="utf-8")
    print(json.dumps({k: v for k, v in res.items() if k != "enemy_matches"}, indent=1))
    return res


if __name__ == "__main__":
    main()
