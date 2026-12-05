"""Round 20 before/after replay: attacks started into enemy units on the way, and elixir held while a group is across the river.

    python tools/sim_round20.py --before advise_round20_baseline.py [--after advise.py] [--only 20261127-18] [--md notes/sim_round20.md]

Same replay as tools/sim_round7.py (our elixir and hand simulated from the match's draw events; the enemy, the towers and our units are replayed from
the log and never react to our plays). Both versions are judged with the CANDIDATE advisor's round 20 helpers, so the numbers measure the decisions:

  risky attacks   ticks whose plan holds a play that does not answer the enemy units on the way (r20_defensive is False) while the plan leaves less
                  elixir than those units are worth (group_value less 0.8 x our defenders in their lane), below 9.5 elixir. Count / elixir.
  rich idle s     seconds without a play at >= 5 elixir while an enemy group worth >= 2 is across the river with defenders worth < 60 % of it.
  plays / spent / s<4 elixir / median reaction: from sim_round7.run.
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
sys.path.insert(0, str(ROOT / "tools"))
import sim_compare as sc  # noqa: E402
import sim_round17 as s17  # noqa: E402,F401  (patches sim_round7.make_state with the raw tower reads)
import sim_round7 as s7  # noqa: E402


class Probe:
    def __init__(self, adv, ref, kb):
        self.adv, self.ref, self.kb = adv, ref, kb
        self.c = Counter()
        self.prev_t = None
        self.examples = []

    def advise(self, state, kb, fs, memory):
        out = self.adv.advise(state, kb, fs, memory)
        ref, t, el = self.ref, float(state["t"]), float(state["elixir"])
        dt = 0.0 if self.prev_t is None or t < self.prev_t else min(2.0, t - self.prev_t)
        self.prev_t = t
        lanes = ref.r20_incoming(state, None)
        cards = kb["cards"]
        defv = {ln: ref.r20_defenders(state, kb, ln) for ln in lanes}
        need = min(ref.R20_RESERVE_MAX, sum(max(0.0, ref.group_value(g, cards) - ref.R20_DEF_SHARE * defv[ln]) for ln, g in lanes.items() if g))
        if out.get("action") == "play":
            plan = out.get("plan") or [out]
            cost = sum(float(p.get("cost") or 0) for p in plan)
            dcost = sum(float(p.get("cost") or 0) for p in plan if ref.r20_defensive(p, lanes, kb))
            off = [p for p in plan if not ref.r20_defensive(p, lanes, kb)]
            if off and el < ref.R20_CAP and el - cost < max(0.0, need - dcost) - 1e-6:
                self.c["risky"] += 1
                self.c["risky_el"] += sum(float(p.get("cost") or 0) for p in off)
                if len(self.examples) < 400:
                    self.examples.append((round(t, 1), round(el, 1), round(need, 1), off[0].get("card"), (off[0].get("why") or "")[:110]))
            for p in plan:
                r = str(p.get("rule") or "")
                if r.startswith("r20"):
                    self.c[r] += 1
        else:
            if str(out.get("rule") or "") == "r20_gate":
                self.c["gate_hold_ticks"] += 1
            if el >= 5.0:
                for ln, g in lanes.items():
                    cr = [u for u in g if u["y"] >= ref.RIVER_Y - 10]
                    if cr:
                        v = ref.group_value(cr, cards)
                        if v >= 2.0 and defv[ln] < 0.6 * v:
                            self.c["rich_idle_s"] += dt
                            break
        return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--before", type=Path, default=ROOT / "advise_round20_baseline.py")
    ap.add_argument("--after", type=Path, default=ROOT / "advise.py")
    ap.add_argument("--state", type=Path, default=ROOT / "state")
    ap.add_argument("--only", default="", help="substring of the match name")
    ap.add_argument("--md", type=Path, default=None)
    ap.add_argument("--examples", type=int, default=0)
    a = ap.parse_args()
    kb = json.loads((ROOT / "cards.json").read_text(encoding="utf-8"))
    old, new = sc.load_advise(a.before, "advise_before"), sc.load_advise(a.after, "advise_after")
    tot = {"before": Counter(), "after": Counter()}
    react = {"before": [], "after": []}
    rows, n = [], 0
    for name, m in s7.all_matches(a.state):
        if a.only and a.only not in name:
            continue
        n += 1
        snaps = sc.model_snapshots(m, kb)
        for ver, adv in (("before", old), ("after", new)):
            pr = Probe(adv, new, kb)
            res = s7.run(pr, m, kb, snaps)
            c = pr.c
            c["plays"], c["spent"], c["low_s"], c["dur"] = res["n"], res["spent"], res["low_s"], res["dur"]
            c["wc"] = res["wc_n"]
            tot[ver].update(c)
            react[ver] += res["react"]
            rows.append((name.split()[0], ver, c))
            if a.examples and ver == "after":
                for e in pr.examples[:a.examples]:
                    print("   ", name.split()[0], e)
    keys = ["plays", "spent", "wc", "low_s", "risky", "risky_el", "rich_idle_s", "r20_floor", "gate_hold_ticks"]
    lines = ["| match | ver | " + " | ".join(keys) + " |", "|---|---|" + "---|" * len(keys)]
    for nm, ver, c in rows:
        lines.append(f"| {nm} | {ver} | " + " | ".join(f"{c[k]:.0f}" for k in keys) + " |")
    lines.append("")
    lines.append(f"**{n} matches**")
    lines.append("")
    lines.append("| total | " + " | ".join(keys) + " | s<4 share | median reaction s |")
    lines.append("|---|" + "---|" * (len(keys) + 2))
    for ver in ("before", "after"):
        c = tot[ver]
        med = statistics.median(react[ver]) if react[ver] else float("nan")
        lines.append(f"| {ver} | " + " | ".join(f"{c[k]:.0f}" for k in keys) + f" | {100 * c['low_s'] / max(1.0, c['dur']):.0f}% | {med:.2f} |")
    text = "\n".join(lines)
    print(text if n <= 12 else "\n".join(lines[-5:]))
    if a.md:
        a.md.write_text("# Round 20 replay\n\n" + text + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
