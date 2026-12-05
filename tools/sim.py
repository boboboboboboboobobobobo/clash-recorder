"""Crude SPENDING simulator: replay a recorded match through advise.py while simulating OUR elixir and hand.

    python tools/sim.py [--state state] [--run RUN] [--match N] [--md notes/sim_results.md]

APPROXIMATION, read before trusting any number. tools/replay.py takes elixir and hand from the log, which reflect what the
ORIGINAL player did. This tool instead lets the advisor spend:
  * our elixir: starts at the logged first reading, regenerates 1 per 2.8 s, 1 per 1.4 s from t = 120 s (the recorder clock
    may lag the game clock by a few seconds), capped at 10, minus the card cost on every play;
  * our hand: 4 cards cycling through the 8-card deck (a played card goes to the back of the queue, the head of the queue
    takes its slot at once; the real game has a short delay). Deck and initial hand are read from the match's own card_drawn
    events (the first four draws are the hand, other cards in order of first appearance are the queue), padded from
    DEFAULT_DECK if fewer than 8 distinct cards were seen;
  * executor limits as in replay.py: 1.0 s between batches, 2.0 s per-slot lockout.
What is NOT simulated: the enemy never reacts to our plays (enemy units, tower health and opponent deploys are replayed from
the log exactly as recorded), cards do not fight, towers do not change. Opponent state given to the advisor is only
last_deploy_t/x/cost and deploys_seen rebuilt from enemy_deploy events (assumed_cost is the recorder's own guess); no
elixir estimate, no cycle data. So the numbers say how the advisor would SPEND elixir given the same board the recorded
player faced, not whether its plays would have worked. Nothing here was verified in a live match.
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
DEFAULT_DECK = ["Giant", "Mini P.E.K.K.A", "Musketeer", "Knight", "Archers", "Arrows", "Minions", "Spear Goblins"]
REGEN_S, REGEN_DOUBLE_S, DOUBLE_AT = 2.8, 1.4, 120.0
MAX_ELIXIR = 10.0
COOLDOWN_S, SLOT_LOCK_S = 1.0, 2.0
LEAK_AT = 9.95            # "at 10": elixir this high is treated as capped (regeneration is being wasted)


class Cycle:
    """The 4-card hand plus the queue of the other 4 cards."""

    def __init__(self, hand: list[str], queue: list[str]):
        self.hand = list(hand)
        self.queue = list(queue)

    def play(self, slot: int) -> str:
        card = self.hand[slot]
        self.hand[slot] = self.queue.pop(0)
        self.queue.append(card)
        return card


def regen_rate(t: float) -> float:
    return 1.0 / (REGEN_DOUBLE_S if t >= DOUBLE_AT else REGEN_S)


def deck_from_events(events: list[dict]) -> list[str]:
    """Cards in order of first appearance in draw events (first four = opening hand), padded to 8 from DEFAULT_DECK."""
    seen: list[str] = []
    for e in sorted((e for e in events if e["type"] in ("card_drawn", "card_replaced", "card_played")), key=lambda e: e["t"]):
        c = e.get("card")
        if c and c not in seen:
            seen.append(c)
    seen = seen[:8]
    seen += [c for c in DEFAULT_DECK if c not in seen][:8 - len(seen)]
    return seen


def simulate(rows: list[dict], units: dict, deploys: list[dict], deck: list[str], kb: dict, start_elixir: float | None = None) -> dict:
    cyc = Cycle(deck[:4], deck[4:8])
    elixir = float(rows[0]["elixir"] if start_elixir is None else start_elixir)
    memory: dict = {}
    last_batch, slot_t = -1e9, {}
    plays: list[dict] = []
    time_at_cap = wasted = 0.0
    prev_t = rows[0]["t"]
    for r in rows:
        t = r["t"]
        dt = max(0.0, t - prev_t)
        prev_t = t
        gain = dt * regen_rate(t)
        if elixir + gain > MAX_ELIXIR:
            wasted += elixir + gain - MAX_ELIXIR
        if elixir >= LEAK_AT:
            time_at_cap += dt
        elixir = min(MAX_ELIXIR, elixir + gain)
        if t - last_batch < COOLDOWN_S:
            continue
        seen_d = [d for d in deploys if d["t"] <= t]
        opp: dict = {"deploys_seen": len(seen_d)}
        if seen_d:
            d = seen_d[-1]
            opp.update(last_deploy_t=d["t"], last_deploy_x=d.get("x"), last_deploy_cost=d.get("assumed_cost"))
        us = units.get(round(t, 1), [])
        state = {"status": "ok", "in_match": True, "t": t, "elixir": elixir, "window": WIN,
                 "hand": [{"slot": i, "state": "card", "card": c} for i, c in enumerate(cyc.hand)],
                 "towers": r.get("towers") or {}, "enemy_units": [u for u in us if u["team"] == "enemy"],
                 "friendly_units": [u for u in us if u["team"] == "friendly"], "opponent": opp}
        out = advise.advise(state, kb, 1.0, memory)
        if out["action"] != "play":
            continue
        fresh = [p for p in out["plan"] if slot_t.get(p["slot"], -1e9) + SLOT_LOCK_S <= t]
        if not fresh:
            continue
        last_batch = t
        for p in fresh:
            cost = (kb["cards"].get(p["card"]) or {}).get("cost", p.get("cost") or 0.0)      # draft cards (Battle Ram) are not in cards.json
            if cost > elixir + 1e-9:
                continue
            plays.append({"t": t, "card": cyc.play(p["slot"]), "elixir_before": elixir, "cost": cost,
                          "why": p["why"].split(":")[0][:48]})
            elixir -= cost
            slot_t[p["slot"]] = t
    dur = rows[-1]["t"] - rows[0]["t"]
    spent = sum(p["cost"] for p in plays)
    return {"duration_s": dur, "plays": plays, "n_plays": len(plays), "plays_per_min": len(plays) / max(dur, 1) * 60,
            "mean_elixir_at_play": sum(p["elixir_before"] for p in plays) / len(plays) if plays else None,
            "time_at_cap_s": time_at_cap, "time_at_cap_frac": time_at_cap / max(dur, 1), "wasted_elixir": wasted,
            "elixir_spent": spent, "final_elixir": elixir,
            "cards": dict(Counter(p["card"] for p in plays)), "reasons": Counter(p["why"] for p in plays).most_common(8)}


def load_match(state_dir: Path, run: str | None, match: int | None) -> dict:
    ev = read_jsonl(state_dir / "events.jsonl")
    tl = read_jsonl(state_dir / "timeline.jsonl")
    un = read_jsonl(state_dir / "units.jsonl")
    if run is None:
        longest: dict = {}
        for r in tl:
            k = (r["run"], r["match"])
            longest[k] = max(longest.get(k, 0), r["t"])
        run, match = max(longest, key=lambda k: longest[k] if not k[0].startswith("legacy") else -1)
    mev = [e for e in ev if e.get("run") == run and e.get("match") == match]
    return {"run": run, "match": match, "events": mev,
            "rows": [r for r in tl if r["run"] == run and r["match"] == match and r.get("elixir") is not None],
            "units": {round(r["t"], 1): r["units"] for r in un if r["run"] == run and r["match"] == match},
            "deploys": sorted((e for e in mev if e["type"] == "enemy_deploy"), key=lambda e: e["t"])}


def recorded_stats(events: list[dict], dur: float) -> dict:
    played = [e for e in events if e["type"] == "card_played"]
    eb = [e["elixir_before"] for e in played if e.get("elixir_before") is not None]
    return {"n_plays": len(played), "plays_per_min": len(played) / max(dur, 1) * 60,
            "mean_elixir_at_play": sum(eb) / len(eb) if eb else None}


def report(m: dict, res: dict) -> str:
    rec = recorded_stats(m["events"], res["duration_s"])
    f = lambda v: "n/a" if v is None else f"{v:.1f}"  # noqa: E731
    lines = [f"# Spending simulation (APPROXIMATION): run {m['run']} match {m['match']}", "",
             f"{res['duration_s']:.0f} s replayed, {len(m['rows'])} samples; deck {', '.join(deck_from_events(m['events']))}.", "",
             "| metric | advisor (simulated) | recorded player |", "|---|---|---|",
             f"| plays | {res['n_plays']} | {rec['n_plays']} |",
             f"| plays per minute | {res['plays_per_min']:.1f} | {rec['plays_per_min']:.1f} |",
             f"| mean elixir when a card is played | {f(res['mean_elixir_at_play'])} | {f(rec['mean_elixir_at_play'])} |",
             f"| time at 10 elixir (leak) | {res['time_at_cap_s']:.0f} s ({res['time_at_cap_frac']:.0%}) | not measured |",
             f"| elixir wasted by overflow | {res['wasted_elixir']:.1f} | not measured |",
             f"| elixir spent | {res['elixir_spent']} | not measured |", "",
             f"Cards played: {res['cards']}", "", "Top reasons:"]
    lines += [f"- {n} x {k}" for k, n in res["reasons"]]
    return "\n".join(lines) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--state", type=Path, default=ROOT / "state")
    ap.add_argument("--run", default=None)
    ap.add_argument("--match", type=int, default=None)
    ap.add_argument("--md", type=Path, default=None, help="also write the report to this markdown file")
    a = ap.parse_args()
    m = load_match(a.state, a.run, a.match)
    if not m["rows"]:
        print("no timeline rows for that match")
        return 1
    kb = json.loads((ROOT / "cards.json").read_text(encoding="utf-8"))
    res = simulate(m["rows"], m["units"], m["deploys"], deck_from_events(m["events"]), kb)
    text = report(m, res)
    print(text)
    if a.md:
        a.md.write_text(text, encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
