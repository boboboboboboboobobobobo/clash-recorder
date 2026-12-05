"""Planner vs advise on REAL logged states (archived matches): what each engine picks, and the blunder states the user complained about.

    python tools/planner_logged.py [--md notes/planner_logged.md] [--limit 0] [--every 1.0]

States: every `--every` s of each archived match with towers_abs (newer recorder). Units, towers and our elixir come from the log; the hand is
rebuilt from the match's card_drawn / card_played events (unnamed slots are filled with deck cards not in hand, in deck order: an
approximation); the opponent snapshot is tools/sim_compare.opponent_snapshots (the recorder's deploy-based estimate). advise.advise and
planner.plan each get the same state (advise keeps its own memory over the match, as in play.py; the planner too).
What advise REALLY did live is the next card_played event; 'what happened next' is the logged tower loss of our towers in the next 6 s.
Blunder flags (each counted on the logged states, with both engines' choices):
  musketeer_on_minipekka  advise picks Musketeer while a typed enemy Mini P.E.K.K.A is within 7 tiles of our half's front (row >= 13)
  swarm_no_arrows         a typed swarm (3+ bodies) is past their bridge, Arrows is in hand and affordable, and advise does not cast it
  weak_defence            our towers lose >= 300 hp in the next 6 s (logged) while advise holds with >= 3 elixir
  giant_unsupported       our Giant is past the river and nothing else of ours is in that lane while advise holds with >= 3 elixir
  opp_broke_no_push       opponent estimate <= 2, our elixir >= 6, no enemy past their bridge, advise holds
  kite_spots              the tile spread of the kite / pull placements each engine chooses for a Mini P.E.K.K.A / Prince class attacker
"""
from __future__ import annotations

import argparse
import bisect
import json
import statistics
import sys
import time
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.append(str(ROOT / "tools"))
import advise  # noqa: E402
import planner  # noqa: E402
from clash_recorder import tiles as T  # noqa: E402
from crsim import cards as C  # noqa: E402
from crsim import fromstate as FS  # noqa: E402
import validate_arena as V  # noqa: E402

OUR_DECK = ["Archers", "Arrows", "Giant", "Goblin Cage", "Knight", "Mini P.E.K.K.A", "Musketeer", "Skeletons"]
SWARMS = {"Skeleton Army", "Minion Horde", "Goblin Gang", "Minions", "Goblins", "Skeletons", "Bats", "Spear Goblins", "Barbarians", "Guards"}
KITERS = {"Mini P.E.K.K.A", "P.E.K.K.A", "Prince", "Dark Prince", "Knight", "Valkyrie", "Giant Skeleton", "Bandit"}
WIN = {"left": 0, "top": 0, "width": 524, "height": 868, "screen_w": 524, "screen_h": 868}


def opp_snapshot(deploys, t):
    hi = mid = 5.0
    last = 0.0
    for d in deploys:
        if d["t"] > t:
            break
        rate = 1 / 1.4 if d["t"] >= 120 else 1 / 2.8
        hi, mid = min(10.0, hi + (d["t"] - last) * rate), min(10.0, mid + (d["t"] - last) * rate)
        last = d["t"]
        hi, mid = max(0.0, hi - 2), max(0.0, mid - (d.get("assumed_cost") or 4))
    rate = 1 / 1.4 if t >= 120 else 1 / 2.8
    mid = min(10.0, mid + (t - last) * rate)
    seen = sorted({ty for d in deploys if d["t"] <= t for ty in d.get("types") or []})
    return {"elixir_est": round(mid, 1), "deploys_seen": sum(1 for d in deploys if d["t"] <= t), "seen": seen,
            "deck": {"order": seen, "plays_until": {}}}


class HandTrack:
    def __init__(self, events, deck):
        self.ev = sorted((e for e in events if e.get("type") in ("card_drawn", "card_played", "card_replaced")), key=lambda e: e["t"])
        self.deck = deck
        self.i = 0
        self.slots = [None] * 4

    def at(self, t):
        while self.i < len(self.ev) and self.ev[self.i]["t"] <= t:
            e = self.ev[self.i]
            s = e.get("slot")
            if isinstance(s, int) and 0 <= s < 4:
                self.slots[s] = e.get("card") if e["type"] != "card_played" else None
            self.i += 1
        hand = list(self.slots)
        rest = [c for c in self.deck if c not in hand]
        for k in range(4):
            if hand[k] is None and rest:
                hand[k] = rest.pop(0)
        return hand


def make_state(t, row, urow, hand, opp):
    return {"status": "ok", "in_match": True, "match": 1, "t": t, "elixir": float(row.get("elixir") or 0.0), "window": dict(WIN),
            "hand": [{"slot": i, "state": "card", "card": c, "cost": C.cost(c), "name_conf": 1.0} for i, c in enumerate(hand)],
            "towers": row.get("towers") or {}, "towers_abs": row.get("towers_abs") or {}, "towers_src": row.get("towers_src") or {},
            "towers_raw": row.get("towers_raw") or {}, "towers_max": row.get("towers_max") or {}, "hp_loss_rate": row.get("hp_loss_rate") or {},
            "enemy_units": [u for u in urow["units"] if u.get("team") == "enemy"],
            "friendly_units": [u for u in urow["units"] if u.get("team") == "friendly"], "opponent": opp, "age_s": 0.1, "drag_s": 0.4}


def first_play(out):
    if out.get("action") != "play":
        return None
    p = (out.get("plan") or [out])[0]
    return p


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--every", type=float, default=1.0)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--md", type=Path, default=None)
    a = ap.parse_args()
    kb = json.loads((ROOT / "cards.json").read_text(encoding="utf-8"))
    flags = Counter()
    flag_rows: dict = {k: [] for k in ("musketeer_on_minipekka", "swarm_no_arrows", "weak_defence", "giant_unsupported", "opp_broke_no_push")}
    agree = Counter()
    kites = {"advise": [], "planner": []}
    lat_p, lat_a = [], []
    nm = 0
    nstates = 0
    t_start = time.time()
    for name, rows, urows, events in V.matches(ROOT / "state"):
        played = {e.get("card") for e in events if e.get("type") == "card_played" and e.get("card")}
        if not played or not played <= set(OUR_DECK) | {"Spear Goblins", "Fireball"}:
            continue
        if not any(r.get("towers_abs") for r in rows):
            continue
        nm += 1
        if a.limit and nm > a.limit:
            break
        deck = [c for c in OUR_DECK if c in played] + [c for c in played if c not in OUR_DECK]
        deck += [c for c in OUR_DECK if c not in deck]
        deck = deck[:8]
        ht = HandTrack(events, deck)
        deploys = sorted((e for e in events if e.get("type") == "enemy_deploy"), key=lambda e: e["t"])
        urows = [u for u in urows if "t" in u and "units" in u]
        ut = [u["t"] for u in urows]
        rt = [r["t"] for r in rows]
        series = [V.clean_series(rows, k) for k in ("your_left", "your_right", "your_king")]
        mem_a, mem_p = {}, {}
        print(f"[{nm}] {name}", file=sys.stderr, flush=True)
        t = 3.0
        tmax = rows[-1]["t"] - 6.0
        while t < tmax:
            i, j = bisect.bisect_right(rt, t) - 1, bisect.bisect_right(ut, t) - 1
            if i < 0 or j < 0 or rows[i].get("elixir") is None or not rows[i].get("towers_abs"):
                t += a.every
                continue
            hand = ht.at(t)
            st = make_state(t, rows[i], urows[j], hand, opp_snapshot(deploys, t))
            t0 = time.perf_counter()
            try:
                oa = advise.advise(dict(st), kb, 1.0, mem_a)
            except Exception as exc:        # noqa: BLE001
                oa = {"action": "wait", "why": repr(exc)}
            lat_a.append((time.perf_counter() - t0) * 1000)
            t0 = time.perf_counter()
            op = planner.plan(dict(st), kb, 1.0, mem_p)
            lat_p.append((time.perf_counter() - t0) * 1000)
            nstates += 1
            pa, pp = first_play(oa), first_play(op)
            ca, cp = (pa or {}).get("card") if pa else "WAIT", (pp or {}).get("card") if pp else "WAIT"
            agree["same" if ca == cp else "diff"] += 1
            if (ca == "WAIT") != (cp == "WAIT"):
                agree["one_waits"] += 1
            el = st["elixir"]
            loss_next = sum(V.loss_between(s, t, t + 6.0) for s in series)
            en = [u for u in st["enemy_units"] if FS._valid(u)]
            en_t = [(u, FS.ground_tile(u)) for u in en]
            rec = {"match": name, "t": round(t, 1), "elixir": round(el, 1), "advise": ca, "planner": cp, "loss_next6": round(loss_next),
                   "planner_why": (op.get("why") or "")[:140], "advise_why": (oa.get("why") or "")[:140]}
            # flags
            if ca == "Musketeer" and any(u.get("type") == "Mini P.E.K.K.A" and p[1] >= 13.0 for u, p in en_t):
                flags["musketeer_on_minipekka"] += 1
                flag_rows["musketeer_on_minipekka"].append(rec)
            sw = [u for u, p in en_t if u.get("type") in SWARMS and p[1] >= 12.5]
            if sw and "Arrows" in hand and el >= 3 and ca != "Arrows":
                flags["swarm_no_arrows"] += 1
                flag_rows["swarm_no_arrows"].append(rec)
            if loss_next >= 300 and ca == "WAIT" and el >= 3:
                flags["weak_defence"] += 1
                flag_rows["weak_defence"].append(rec)
            gi = [FS.ground_tile(u) for u in st["friendly_units"] if FS._valid(u) and u.get("type") == "Giant"]
            if gi and ca == "WAIT" and el >= 3:
                gx, gy = gi[0]
                if gy < 16.5:
                    others = [u for u in st["friendly_units"] if FS._valid(u) and u.get("type") != "Giant"
                              and (FS.ground_tile(u)[0] < 8.5) == (gx < 8.5)]
                    if not others:
                        flags["giant_unsupported"] += 1
                        flag_rows["giant_unsupported"].append(rec)
            if st["opponent"]["elixir_est"] <= 2 and el >= 6 and ca == "WAIT" and not any(p[1] >= 13.0 for _, p in en_t):
                flags["opp_broke_no_push"] += 1
                flag_rows["opp_broke_no_push"].append(rec)
            kiter = [p for u, p in en_t if u.get("type") in KITERS and p[1] >= 12.0]
            if kiter:
                for eng, pl in (("advise", pa), ("planner", pp)):
                    if pl and pl.get("card") in ("Skeletons", "Knight", "Goblin Cage", "Archers") and pl.get("to_ref"):
                        x, y = T.ref_to_tile(*pl["to_ref"])
                        kites[eng].append((round(x, 1), round(y, 1), round(kiter[0][0], 1), round(kiter[0][1], 1)))
            t += a.every
    el = time.time() - t_start

    def pct(v, n):
        return f"{v} ({100 * v / max(1, n):.0f} %)"

    def q(xs, p):
        xs = sorted(xs)
        return xs[int(p * (len(xs) - 1))] if xs else 0.0
    lines = [f"# Planner vs advise on logged states ({time.strftime('%Y-%m-%d %H:%M')})", "",
             f"{nm} matches (our deck, newer recorder), {nstates} states every {a.every} s, {el:.0f} s.", "",
             f"Same first choice (card or WAIT): {pct(agree['same'], nstates)}; one engine waits and the other plays: {pct(agree['one_waits'], nstates)}.",
             "", f"Latency on real states: planner p50 {q(lat_p, .5):.1f} ms, p90 {q(lat_p, .9):.1f}, p99 {q(lat_p, .99):.1f}, max {max(lat_p or [0]):.1f};"
             f" advise p50 {q(lat_a, .5):.1f} ms, p99 {q(lat_a, .99):.1f}.", "",
             "| blunder state (advise's choice) | n | planner's choice in those states |", "|---|---|---|"]
    for k, rs in flag_rows.items():
        cc = Counter(r["planner"] for r in rs)
        lines.append(f"| {k} | {len(rs)} | " + ", ".join(f"{c} {n}" for c, n in cc.most_common(6)) + " |")
    for eng in ("advise", "planner"):
        ks = kites[eng]
        if ks:
            xs, ys = [k[0] for k in ks], [k[1] for k in ks]
            dx = [k[0] - k[2] for k in ks]
            lines.append(f"\nKite / decoy placements vs a Mini P.E.K.K.A-class attacker, {eng}: n={len(ks)}, x sd {statistics.pstdev(xs):.2f} tiles, "
                         f"y sd {statistics.pstdev(ys):.2f}, distinct tiles {len({(round(x), round(y)) for x, y in zip(xs, ys)})}, "
                         f"mean x offset from the attacker {statistics.fmean(dx):+.1f}")
    lines += ["", "Examples (first 4 per flag):", ""]
    for k, rs in flag_rows.items():
        for r in rs[:4]:
            lines.append(f"- {k}: {r['match']} t={r['t']} elixir {r['elixir']} | advise {r['advise']} | planner {r['planner']} | logged loss next 6 s "
                         f"{r['loss_next6']} | {r['planner_why']}")
    txt = "\n".join(lines)
    print(txt)
    if a.md:
        a.md.write_text(txt + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
