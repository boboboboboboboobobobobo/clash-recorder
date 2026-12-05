"""Round 19: elixir leaked in the first 20 s of every recorded match, replayed like tools/sim_round7.py (our elixir and hand simulated).

    python tools/leak_opening.py --before advise_round19_baseline.py [--after advise.py] [--until 20]"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))
import sim  # noqa: E402
import sim_compare as sc  # noqa: E402
import sim_round7 as s7  # noqa: E402


def leak(adv, m, kb, snaps, until):
    rows = m["rows"]
    snap_t = [x[0] for x in snaps]
    deck = sim.deck_from_events(m["events"])
    cyc = sim.Cycle(deck[:4], deck[4:8])
    el = float(rows[0]["elixir"])
    mem, last, slot_t, prev, lk, cap_s = {}, -1e9, {}, rows[0]["t"], 0.0, 0.0
    for r in rows:
        t = r["t"]
        if t > until:
            break
        dt = max(0.0, t - prev)
        prev = t
        g = el + dt * sim.regen_rate(t)
        if g > 10.0:
            lk += g - 10.0
            cap_s += dt
        el = min(10.0, g)
        if t - last < sim.COOLDOWN_S:
            continue
        out = adv.advise(s7.make_state(m, r, t, el, cyc, snaps, snap_t, kb, mem), kb, 1.0, mem)
        if out["action"] != "play":
            continue
        fresh = [p for p in out["plan"] if slot_t.get(p["slot"], -1e9) + sim.SLOT_LOCK_S <= t]
        if fresh:
            last = t
        for p in fresh:
            c = s7.cost_of(cyc.hand[p["slot"]], kb)
            if c <= el + 1e-9:
                el -= c
                cyc.play(p["slot"])
                slot_t[p["slot"]] = t
    return lk, cap_s


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--before", type=Path, required=True)
    ap.add_argument("--after", type=Path, default=ROOT / "advise.py")
    ap.add_argument("--until", type=float, default=20.0)
    a = ap.parse_args()
    kb = json.loads((ROOT / "cards.json").read_text(encoding="utf-8"))
    vers = {"before": sc.load_advise(a.before, "adv_b"), "after": sc.load_advise(a.after, "adv_a")}
    tot = {k: [0.0, 0.0, 0] for k in vers}
    per = []
    for name, m in s7.all_matches(ROOT / "state"):
        snaps = sc.model_snapshots(m, kb)
        row = [name]
        for k, adv in vers.items():
            lk, cs = leak(adv, m, kb, snaps, a.until)
            tot[k][0] += lk
            tot[k][1] += cs
            tot[k][2] += 1
            row.append(round(lk, 1))
        per.append(row)
    for r in per:
        if r[1] or r[2]:
            print(r)
    for k, (lk, cs, n) in tot.items():
        print(f"{k}: {n} matches, elixir leaked in the first {a.until:.0f} s {lk:.1f} (mean {lk / max(n, 1):.2f}), seconds at the cap {cs:.0f}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
