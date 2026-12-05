"""Re-run the planner on the logged states of a live match, at given times (or at every logged play / tower loss).

    python tools/planner_live_check.py 20261127-172425_m5 --at 43.3,45.8,55.8
    python tools/planner_live_check.py 20261127-172425_m5 --losses        # 14 s before every tower-loss episode, every 1 s
    python tools/planner_live_check.py 20261127-172425_m5 --plays         # at every live play of the match

State: units / towers / our elixir from the archive (state/matches/*/<name>, else the run's rows in state/timeline.jsonl etc.); the hand by
CYCLE from the card_played events (the newest runs log card_drawn names as null): once 4 cards were played, the hand is the deck minus the
last 4 played; before that, the deck minus what was played, first 4 in deck order. The deck is the 8 cards played over the match (else the
live deck). Opponent: tools/planner_logged.opp_snapshot (deploy-based estimate; no cycle tracker in the archive). The planner keeps one memory
dict over the times asked (as live). Output: per time, the logged elixir, the planner's choice and its top 3 (card, kind, margin), and what
the live engine did there.
"""
from __future__ import annotations

import argparse
import bisect
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.append(str(ROOT / "tools"))
import planner  # noqa: E402
from planner_logged import make_state, opp_snapshot  # noqa: E402

LIVE_DECK = ["Giant", "Cannon", "Arrows", "Bomber", "Mini P.E.K.K.A", "Knight", "Battle Ram", "Valkyrie"]


def load(name: str):
    d = next((p for p in (ROOT / "state" / "matches").glob(f"*/{name}")), None)
    if d is not None:
        rd = lambda f: [json.loads(x) for x in open(d / f, encoding="utf-8") if x.strip()]   # noqa: E731
        return rd("timeline.jsonl"), rd("units.jsonl"), rd("events.jsonl")
    run, m = name.rsplit("_m", 1)
    out = ([], [], [])
    for fn, lst in zip(("timeline.jsonl", "units.jsonl", "events.jsonl"), out):
        for x in open(ROOT / "state" / fn, encoding="utf-8", errors="replace"):
            if run not in x[:80]:
                continue
            try:
                r = json.loads(x)
            except ValueError:
                continue
            if r.get("run") == run and r.get("match") == int(m):
                lst.append(r)
    return out


class CycleHand:
    def __init__(self, events, deck):
        self.plays = sorted(((e["t"], e.get("card")) for e in events if e.get("type") == "card_played" and e.get("card")), key=lambda p: p[0])
        self.deck = deck

    def at(self, t: float) -> list:
        done = [c for tt, c in self.plays if tt <= t]
        last4 = done[-4:]
        if len(done) >= 4:
            hand = [c for c in self.deck if c not in last4]
        else:
            hand = [c for c in self.deck if c not in done]
        return (hand + [c for c in self.deck if c not in hand])[:4]


class Match:
    def __init__(self, name: str):
        self.name = name
        self.rows, urows, self.events = load(name)
        self.urows = [u for u in urows if "units" in u]
        self.rt = [r["t"] for r in self.rows]
        self.ut = [u["t"] for u in self.urows]
        played = []
        for e in self.events:
            if e.get("type") == "card_played" and e.get("card") and e["card"] not in played:
                played.append(e["card"])
        deck = played + [c for c in LIVE_DECK if c not in played]
        self.deck = deck[:8]
        self.hand = CycleHand(self.events, self.deck)
        self.deploys = sorted((e for e in self.events if e.get("type") == "enemy_deploy"), key=lambda e: e["t"])
        self.plays = [(e["t"], e.get("card")) for e in self.events if e.get("type") == "card_played"]

    def state(self, t: float):
        i, j = bisect.bisect_right(self.rt, t) - 1, bisect.bisect_right(self.ut, t) - 1
        if i < 0 or j < 0 or self.rows[i].get("elixir") is None:
            return None
        st = make_state(t, self.rows[i], self.urows[j], self.hand.at(t), opp_snapshot(self.deploys, t))
        st["match"] = self.name
        return st

    def losses(self, min_hp: float = 300.0):
        """(t, tower, hp lost in 6 s) for our towers."""
        out = []
        for k in ("your_left", "your_right", "your_king"):
            ser, lo = [], None
            for r in self.rows:
                v = (r.get("towers_abs") or {}).get(k)
                if (r.get("towers_src") or {}).get(k) == "destroyed":
                    v = 0
                if isinstance(v, (int, float)):
                    lo = v if lo is None else min(lo, v)
                    ser.append((r["t"], lo))
            ts = [s[0] for s in ser]
            last = -99.0
            for t, v in ser:
                jj = bisect.bisect_right(ts, t + 6.0) - 1
                if v - ser[jj][1] >= min_hp and t - last > 8.0:
                    out.append((t, k, v - ser[jj][1]))
                    last = t
        return sorted(out)


def run(name: str, times: list, kb: dict, quiet: bool = False) -> list:
    m = Match(name)
    mem: dict = {}
    out = []
    for t in times:
        st = m.state(t)
        if st is None:
            continue
        o = planner.plan(st, kb, 1.0, mem)
        meta = o.get("planner") or {}
        live = [(round(tt, 1), c) for tt, c in m.plays if t - 0.3 <= tt <= t + 1.5]
        rec = {"t": round(t, 1), "elixir": round(st["elixir"], 1), "opp": st["opponent"]["elixir_est"], "hand": [h["card"] for h in st["hand"]],
               "action": o.get("action"), "card": o.get("card"), "why": (o.get("why") or "")[:170], "top": meta.get("top"), "live": live,
               "ms": meta.get("ms")}
        out.append(rec)
        if not quiet:
            print(f"t={rec['t']:6.1f} elx {rec['elixir']:4.1f} opp~{rec['opp']} | {rec['action']:4s} {rec['card'] or '':15s} | live {live} | "
                  f"{rec['why']}")
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("name")
    ap.add_argument("--at", default="")
    ap.add_argument("--losses", action="store_true")
    ap.add_argument("--plays", action="store_true")
    ap.add_argument("--json", type=Path, default=None)
    a = ap.parse_args()
    kb = json.loads((ROOT / "cards.json").read_text(encoding="utf-8"))
    m = Match(a.name)
    times = [float(x) for x in a.at.split(",") if x]
    if a.losses:
        for t, k, hp in m.losses():
            print(f"# loss {k} {hp:.0f} hp in 6 s from t={t:.1f}")
            times += [round(t - 14 + i, 1) for i in range(15)]
    if a.plays:
        times += [round(tt - 0.4, 1) for tt, _ in m.plays]
    times = sorted(set(times))
    res = run(a.name, times, kb)
    if a.json:
        a.json.write_text(json.dumps(res, indent=1, default=str), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
