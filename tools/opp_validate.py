"""Replay the 13 recorded bot matches through an OpponentModel and compare its elixir estimate with what is plausible.

    python tools/opp_validate.py [--model clash_recorder.opponent] [--baseline tools/opponent_round3_baseline.py] [--md PATH]

What "plausible" means here (there is NO ground truth for the opponent's elixir in these logs):
  * regen budget = elixir the opponent can have produced by the end of the match (5 at the start, 1 per 2.8 s, 1 per 1.4 s from 120 s,
    cap 10 only reduces it). A model that charges more than this over-counts, because nobody spends elixir they never had.
    ratio = charged / budget; plausible band is 0.5 to 1.0 (bot opponents spend most of what they get, but they float some and leak at 10).
  * share of samples with elixir_high <= 3 (the advisor's "drained" flag). A real player is that low only a minority of the time.
  * the estimate must stay inside 0..10 and mid inside lo..hi.
Input: state/matches/*/*/units.jsonl (enemy units as the recorder fed them to the model) of the matches the executor played, one per
wall_start (duplicates written by a second recorder are dropped). The recorder in config.json has use_clocks false, so no clock units.
"""
from __future__ import annotations

import argparse
import importlib
import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))
from clash_recorder import cards  # noqa: E402
from clash_recorder.summary import read_jsonl  # noqa: E402

DOUBLE_AT = 120.0


def regen_budget(t: float, offset: float = 0.0) -> float:
    g = t + offset
    return 5.0 + min(g, DOUBLE_AT) / 2.8 + max(0.0, g - DOUBLE_AT) / 1.4


def load_model(spec: str):
    if spec.endswith(".py"):
        s = importlib.util.spec_from_file_location("opp_baseline", spec)
        mod = importlib.util.module_from_spec(s)
        sys.modules["opp_baseline"] = mod
        s.loader.exec_module(mod)
        return mod
    return importlib.import_module(spec)


def bot_matches(state: Path) -> list[tuple[str, list[dict], list[dict]]]:   # (name, units rows, timeline rows)
    out, seen = [], set()
    for pile in ("loss", "unknown", "win"):
        for d in sorted((state / "matches" / pile).glob("*")):
            try:
                s = json.loads((d / "summary.json").read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            ex = s.get("executor") or {}
            if not ex.get("plays") or ex["plays"] == ex.get("dry_run_batches"):
                continue
            key = round(s["wall_start"])
            if key in seen:
                continue
            seen.add(key)
            un = read_jsonl(d / "units.jsonl")
            tl = [r for r in read_jsonl(d / "timeline.jsonl") if r.get("elixir") is not None]
            if len(un) >= 20 and tl:
                out.append((f"{s['name']} {pile}", un, tl))
    return out


def replay(mod, kb: dict, un: list[dict], offset: float) -> dict:
    m = mod.OpponentModel(kb, clock_offset_s=offset)
    rows, charged = [], 0.0
    n_lo = n = 0
    bad = 0
    for r in un:
        t = float(r["t"])
        enemy = [u for u in r["units"] if u.get("team") == "enemy"]
        m.update(t, enemy)
        s = m.snapshot()
        rows.append((t, s))
        n += 1
        if s["elixir_high"] <= 3.0:
            n_lo += 1
        if not (0.0 <= s["elixir_low"] <= s["elixir_est"] + 1e-6 <= s["elixir_high"] + 2e-6 <= 10.0 + 3e-6):
            bad += 1
    charged = sum(d["assumed_cost"] for d in m.deploys)
    T = float(un[-1]["t"])
    lastsnap = rows[-1][1]
    return {"dur": T, "deploys": len(m.deploys), "charged": charged, "budget": regen_budget(T, offset) - 5.0 + 5.0,
            "low_share": n_lo / max(n, 1), "bad": bad, "mean_est": sum(s["elixir_est"] for _, s in rows) / n,
            "over_budget": getattr(m, "over_budget", 0), "snapshot": lastsnap,
            "capped": getattr(m, "charged", None)}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="clash_recorder.opponent")
    ap.add_argument("--baseline", default=str(ROOT / "tools" / "opponent_round3_baseline.py"))
    ap.add_argument("--state", type=Path, default=ROOT / "state")
    ap.add_argument("--md", type=Path, default=None)
    a = ap.parse_args()
    kb = cards.load()
    old, new = load_model(a.baseline), load_model(a.model)
    lines = ["| match | s | regen budget | old: elixir charged (x budget, deploys) | new: elixir charged (x budget, deploys, over budget) | old elixir_high<=3 | new elixir_high<=3 | new mean estimate | new invalid rows |",
             "|---|---|---|---|---|---|---|---|---|"]
    tot = {"b": 0.0, "o": 0.0, "n": 0.0, "od": 0, "nd": 0, "ol": 0.0, "nl": 0.0}
    k = 0
    for name, un, ev in bot_matches(a.state):
        # the recorder's clock starts a few seconds into the game: its first elixir reading says how many (everyone starts on 5)
        offset = max(0.0, float(ev[0]["elixir"]) - 5.0) * 2.8      # ev is the timeline here
        o, n = replay(old, kb, un, offset), replay(new, kb, un, offset)
        b = o["budget"]
        lines.append(f"| {name} | {o['dur']:.0f} | {b:.0f} | {o['charged']:.0f} ({o['charged'] / b:.1f}x, {o['deploys']}) | "
                     f"{n['charged']:.0f} ({n['charged'] / b:.2f}x, {n['deploys']}, {n['over_budget']}) | {o['low_share']:.0%} | {n['low_share']:.0%} | "
                     f"{n['mean_est']:.1f} | {n['bad']} |")
        for key, v in (("b", b), ("o", o["charged"]), ("n", n["charged"]), ("od", o["deploys"]), ("nd", n["deploys"]),
                       ("ol", o["low_share"]), ("nl", n["low_share"])):
            tot[key] += v
        k += 1
    lines += ["", f"Totals over {k} matches: budget {tot['b']:.0f}; old charged {tot['o']:.0f} ({tot['o'] / tot['b']:.2f}x, {tot['od']} deploys); "
              f"new charged {tot['n']:.0f} ({tot['n'] / tot['b']:.2f}x, {tot['nd']} deploys); mean share of time elixir_high <= 3: "
              f"old {tot['ol'] / max(k, 1):.0%}, new {tot['nl'] / max(k, 1):.0%}"]
    text = "\n".join(lines) + "\n"
    print(text)
    if a.md:
        a.md.write_text(text, encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
