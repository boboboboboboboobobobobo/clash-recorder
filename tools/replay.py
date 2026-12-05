"""Replay a recorded match through advise.py and summarise what it would have done.

    python tools/replay.py [--run RUN] [--match N]

Inputs are the recorder's own logs: units.jsonl (enemy positions and types), timeline.jsonl (elixir, towers) and
events.jsonl (cards drawn and played, to rebuild the hand). It applies the executor's cooldown (1.0 s per batch) and
per-slot lockout (2.0 s). It does NOT simulate spending: elixir comes from the log, which already reflects what
the original player spent, so this is an approximation of the decisions, not a prediction of the result.
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import advise  # noqa: E402
from clash_recorder.summary import read_jsonl  # noqa: E402

WIN = {"left": 0, "top": 0, "width": 524, "height": 868, "screen_w": 524, "screen_h": 868}


def hand_at(events: list, t: float) -> list:
    slots: dict = {}
    for e in events:
        if e["t"] > t:
            break
        if e["type"] in ("card_drawn", "card_replaced"):
            slots[e["slot"]] = e.get("card")
        elif e["type"] == "card_played":
            slots[e["slot"]] = None
    return [{"slot": i, "state": "card" if slots.get(i) else "empty", "card": slots.get(i)} for i in range(4)]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--state", type=Path, default=ROOT / "state")
    ap.add_argument("--run", default=None)
    ap.add_argument("--match", type=int, default=None)
    a = ap.parse_args()
    ev = read_jsonl(a.state / "events.jsonl")
    tl = read_jsonl(a.state / "timeline.jsonl")
    un = read_jsonl(a.state / "units.jsonl")
    if a.run is None:
        longest = {}
        for r in tl:
            k = (r["run"], r["match"])
            longest[k] = max(longest.get(k, 0), r["t"])
        a.run, a.match = max(longest, key=lambda k: longest[k] if not k[0].startswith("legacy") else -1)
    kb = json.loads((ROOT / "cards.json").read_text(encoding="utf-8"))
    hand_events = sorted((e for e in ev if e["run"] == a.run and e.get("match") == a.match
                          and e["type"] in ("card_drawn", "card_replaced", "card_played")), key=lambda e: e["t"])
    rows = [r for r in tl if r["run"] == a.run and r["match"] == a.match and r.get("elixir") is not None]
    units = {round(r["t"], 1): r["units"] for r in un if r["run"] == a.run and r["match"] == a.match}
    memory: dict = {}
    last_batch, slot_t = -1e9, {}
    plays, reasons, elixir_at_play, holds = [], Counter(), [], Counter()
    for r in rows:
        t = r["t"]
        enemy = [{**u, "x": u["x"], "y": u["y"]} for u in units.get(round(t, 1), []) if u["team"] == "enemy"]
        state = {"status": "ok", "in_match": True, "t": t, "elixir": r["elixir"], "window": WIN,
                 "hand": hand_at(hand_events, t), "towers": r.get("towers") or {}, "enemy_units": enemy,
                 "friendly_units": [u for u in units.get(round(t, 1), []) if u["team"] == "friendly"], "opponent": {}}
        if t - last_batch < advise.__dict__.get("COOLDOWN", 1.0):
            continue
        out = advise.advise(state, kb, 1.0, memory)
        if out["action"] != "play":
            holds[out.get("why", "")[:40]] += 1
            continue
        fresh = [p for p in out["plan"] if slot_t.get(p["slot"], -1e9) + 2.0 <= t]
        if not fresh:
            continue
        last_batch = t
        for p in fresh:
            slot_t[p["slot"]] = t
            plays.append((t, p["card"], p["why"]))
            reasons[p["why"].split(":")[0][:48]] += 1
        elixir_at_play.append(r["elixir"])
    dur = rows[-1]["t"] if rows else 0
    print(f"run {a.run} match {a.match}: {dur:.0f} s, {len(rows)} samples")
    print(f"advisor would play {len(plays)} cards ({len(plays) / max(dur, 1) * 60:.1f} per minute); the recorded executor played 65 in 282 s (13.8 per minute)")
    if elixir_at_play:
        print(f"mean elixir when it plays: {sum(elixir_at_play) / len(elixir_at_play):.1f}")
    print("cards:", dict(Counter(p[1] for p in plays)))
    print("top reasons:")
    for k, v in reasons.most_common(8):
        print(f"  {v:3d}  {k}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
