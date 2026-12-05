"""Round 6 regression check: the round-5 advisor (advise_round5_baseline.py) against the current advise.py, BOTH fed the same recorded matches and the same
round-4 opponent-model snapshots, so every difference comes from advise.py itself (cardlogic, the 2026 tower damage values), not from the estimator.

    python tools/sim_round6.py [--matches loss,unknown,win] [--md notes/sim_round6.md]

Same approximation as tools/sim_round5.py (read its docstring): our elixir and hand are simulated, the enemy / towers / friendly units are replayed from the
log and never react to our plays. The base deck never holds a card outside advise.LEGACY_CARDS, so cardlogic only reaches the tower-damage numbers here.
It also lists, per match, the plays (time, card, lane) that exist in only one of the two versions.
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))
import sim_compare as sc  # noqa: E402
import sim_round5 as s5  # noqa: E402


def play_log(adv, m, kb, snaps):
    """Re-run sim_round5.run but keep every play (t, card, lane) so two versions can be diffed."""
    seen = []
    orig = adv.advise

    class Wrap:
        def advise(self, state, kb_, scale, memory=None):
            out = orig(state, kb_, scale, memory)
            if out.get("action") == "play":
                seen.append((round(state["t"], 1), tuple((p["card"], p.get("lane")) for p in out["plan"])))
            return out

    r = s5.run(Wrap(), m, kb, snaps)
    return r, seen


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--before", type=Path, default=ROOT / "advise_round5_baseline.py")
    ap.add_argument("--state", type=Path, default=ROOT / "state")
    ap.add_argument("--matches", default="loss,unknown,win")
    ap.add_argument("--md", type=Path, default=None)
    a = ap.parse_args()
    kb = json.loads((ROOT / "cards.json").read_text(encoding="utf-8"))
    old, new = sc.load_advise(a.before, "advise_before"), sc.load_advise(ROOT / "advise.py", "advise_after")
    lines = ["| match | plays before | plays after | elixir before | elixir after | plays only in before | plays only in after |", "|---|---|---|---|---|---|---|"]
    tot = Counter()
    for name, m in sc.pick_matches(a.state, a.matches.split(",")):
        if len(m["rows"]) < 20:
            continue
        snaps = sc.model_snapshots(m, kb)
        rb, lb = play_log(old, m, kb, snaps)
        ra, la = play_log(new, m, kb, snaps)
        sb, sa = Counter(lb), Counter(la)
        only_b, only_a = sb - sa, sa - sb
        lines.append(f"| {name} | {rb['n']} | {ra['n']} | {rb['spent']} | {ra['spent']} | {sum(only_b.values())} | {sum(only_a.values())} |")
        tot.update(nb=rb["n"], na=ra["n"], eb=rb["spent"], ea=ra["spent"], ob=sum(only_b.values()), oa=sum(only_a.values()), matches=1)
    lines += ["", f"Totals over {tot['matches']} matches: plays {tot['nb']} -> {tot['na']}, elixir spent {tot['eb']} -> {tot['ea']}, "
                  f"play batches that exist in only one version: before {tot['ob']}, after {tot['oa']}."]
    text = "\n".join(lines) + "\n"
    print(text)
    if a.md:
        a.md.write_text(text, encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
