"""Round 8 before/after comparison with win-condition and low-elixir metrics, over every recorded match (archived ones plus the raw rows of a match that is
not archived yet).

    python tools/sim_round7.py --before advise_round7_baseline.py [--md notes/sim_round7.md]
    python tools/sim_round7.py --trace 20261126-203539_m1 --from 8 --to 16        # what the CURRENT advisor says tick by tick (holds with their reason)

Same approximation as tools/sim_round5.py (read its docstring): OUR elixir and hand are simulated from the match's own draw events, the enemy, the
towers and our friendly units are replayed from the log and never react to our plays; the recorder's tower readings are used as logged (some are
misreads, see notes/improvement_log.md cycle 2). Nothing here says a play would have won a fight.

Metrics per match and version:
  plays, elixir spent, seconds under 4 elixir (% of the match), the time of the first win-condition play (troop win condition per cardlogic.profile, or
  None), whether the match's deck holds one at all ('wc deck'), 'wc<=60' (a win condition played within 60 s), the longest gap between two
  win-condition plays (or from 0 s), plays at the 10-elixir cap in the first 10 s ('early cap plays'), and the longest run of one-for-one cheap
  plays (cost <= 3) in a row while the running mean elixir stayed under 4 ('cheap run').
"""
from __future__ import annotations

import argparse
import bisect
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))
import sim  # noqa: E402
import sim_compare as sc  # noqa: E402
import cardlogic as cl  # noqa: E402

EXTRA_RAW = [("20261126-210146", 2), ("20261126-211008", 1)]       # (run, match) of matches whose raw rows are in state/*.jsonl but which are not archived yet


def is_wc(card: str | None, kb: dict) -> bool:
    if not card:
        return False
    p = cl.profile(card, kb)
    return bool(p.is_wincon and p.kind in ("troop", "champion"))


def cost_of(card: str, kb: dict) -> float:
    c = (kb["cards"].get(card) or {}).get("cost")
    return float(c) if c is not None else float(cl.cost_of(card, kb))


def make_state(m, r, t, elixir, cyc, snaps, snap_t, kb, memory):
    us = m["units"].get(round(t, 1), [])
    st = {"status": "ok", "in_match": True, "match": 1, "t": t, "elixir": elixir, "window": sim.WIN,
          "hand": [{"slot": i, "state": "card", "card": c} for i, c in enumerate(cyc.hand)],
          "towers": r.get("towers") or {}, "towers_abs": r.get("towers_abs") or {},
          "towers_src": r.get("towers_src") or {}, "hp_loss_rate": r.get("hp_loss_rate") or {},      # round 9 recorder fields (newer runs only)
          "enemy_units": [u for u in us if u["team"] == "enemy"],
          "friendly_units": [u for u in us if u["team"] == "friendly"], "opponent": sc.opponent_snapshots(m["deploys"], t, {})}
    if snaps:
        i = bisect.bisect_right(snap_t, t) - 1
        if i >= 0:
            st["opponent"] = dict(snaps[i][1])
    return st


def run(adv, m: dict, kb: dict, snaps: list | None, trace: tuple | None = None) -> dict:
    rows = m["rows"]
    snap_t = [x[0] for x in snaps] if snaps else []
    deck = sim.deck_from_events(m["events"])
    cyc = sim.Cycle(deck[:4], deck[4:8])
    elixir = float(rows[0]["elixir"])
    memory: dict = {}
    last_batch, slot_t = -1e9, {}
    plays, prev_t, low_s = [], rows[0]["t"], 0.0
    for r in rows:
        t = r["t"]
        dt = max(0.0, t - prev_t)
        prev_t = t
        if elixir < 4.0:
            low_s += dt
        elixir = min(sim.MAX_ELIXIR, elixir + dt * sim.regen_rate(t))
        if t - last_batch < sim.COOLDOWN_S:
            continue
        state = make_state(m, r, t, elixir, cyc, snaps, snap_t, kb, memory)
        out = adv.advise(state, kb, 1.0, memory)
        if trace and trace[0] <= t <= trace[1]:
            print(f"{t:6.1f} elx {elixir:4.1f} hand {cyc.hand} {out['action']:5s} {(out.get('card') or '')}: {out.get('why', '')[:230]}")
        if out["action"] != "play":
            continue
        fresh = [p for p in out["plan"] if slot_t.get(p["slot"], -1e9) + sim.SLOT_LOCK_S <= t]
        if not fresh:
            continue
        last_batch = t
        for p in fresh:
            card = cyc.hand[p["slot"]]
            cost = cost_of(card, kb)
            if cost > elixir + 1e-9:
                continue
            ln = p.get("lane")
            rubble = bool(p.get("rule") == "tower_finish_override" and ln in ("left", "right")
                          and ((r.get("towers_src") or {}).get("enemy_" + ln) == "destroyed"
                               or ((r.get("towers") or {}).get("enemy_" + ln) is None and (r.get("towers_abs") or {}).get("enemy_" + ln) == 0)))
            en_l = [u for u in m["units"].get(round(t, 1), []) if u.get("team") == "enemy" and not u.get("stale") and u.get("y", 0) >= 330
                    and ln in ("left", "right") and (("left" if u.get("x", 0) < 291 else "right") == ln)]
            plays.append({"t": t, "card": cyc.play(p["slot"]), "elixir_before": elixir, "cost": cost, "rule": p.get("rule"), "why": p["why"],
                          "lane": ln, "rubble": rubble, "swarm_n": len(en_l) if len(en_l) >= 4 and not any(
                              u.get("type") in ("Giant", "Mini P.E.K.K.A", "Hog Rider", "Valkyrie", "Prince", "P.E.K.K.A") for u in en_l) else 0})
            elixir -= cost
            slot_t[p["slot"]] = t
    dur = rows[-1]["t"] - rows[0]["t"]
    wc_t = [round(p["t"], 1) for p in plays if is_wc(p["card"], kb)]
    gaps, last = [], 0.0
    for x in wc_t + [dur]:
        gaps.append(x - last)
        last = x
    run_len = best = 0
    run_el = 0.0
    for p in plays:
        if p["cost"] <= 3:
            run_len += 1
            run_el += p["elixir_before"]
            if run_el / run_len < 4.0:
                best = max(best, run_len)
        else:
            run_len, run_el = 0, 0.0
    cross: dict = {}
    for tt in sorted(m["units"]):
        for u in m["units"][tt]:
            tid = u.get("track_id")
            if u.get("team") == "enemy" and tid is not None and not u.get("stale") and u.get("y", 0) >= 386 and tid not in cross:
                cross[tid] = tt
    # round 9: big-hit episodes on our princess towers (recorder hp_loss_rate >= 400, newer runs only): seconds to our next play in that lane
    big, active = [], set()
    for r in rows:
        for ln in ("left", "right"):
            v = (r.get("hp_loss_rate") or {}).get("your_" + ln) or 0
            if v >= 400 and ln not in active and ((r.get("towers_abs") or {}).get("your_" + ln) or 0) >= 150:
                active.add(ln)
                nxt = next((p["t"] for p in plays if p["t"] >= r["t"] - 0.05 and p.get("lane") == ln), None)
                big.append(None if nxt is None else nxt - r["t"])
            elif v < 200:
                active.discard(ln)
    pt = sorted(p["t"] for p in plays)
    react = []
    for tc in cross.values():
        i = bisect.bisect_left(pt, tc)
        if i < len(pt) and pt[i] - tc <= 15.0:
            react.append(pt[i] - tc)
    # round 13: offence proxies - win-condition plays, win condition + support pairs (a non-spell card in the same lane 1-12 s later), counter-push plays
    # (a support card behind a surviving defender), single-target cards spent into a swarm (>= 4 enemy units of one lane on our half, no tank)
    splash = {"Arrows", "Fireball", "Zap", "The Log", "Valkyrie", "Wizard", "Bomber", "Baby Dragon", "Poison"}
    wc_plays = [p for p in plays if is_wc(p["card"], kb)]
    pairs = sum(1 for w in wc_plays if any(q is not w and q.get("lane") == w.get("lane") and 1.0 <= q["t"] - w["t"] <= 12.0 and not is_wc(q["card"], kb)
                                          and q["card"] not in splash for q in plays))
    counter_n = sum(1 for p in plays if p.get("rule") in ("round13_counter",) or "surviving unit" in (p.get("why") or "")
                    or str(p.get("rule") or "").startswith("survivor_"))
    st_swarm = sum(1 for p in plays if p.get("swarm_n") and p["card"] not in splash)
    st_swarm_el = sum(p["cost"] for p in plays if p.get("swarm_n") and p["card"] not in splash)
    de_spent = sum(p["cost"] for p in plays if p["t"] >= 118)
    de_plays = sum(1 for p in plays if p["t"] >= 118)
    return {"wc_n": len(wc_plays), "pairs": pairs, "counter_n": counter_n, "st_swarm": st_swarm, "st_swarm_el": st_swarm_el, "de_spent": de_spent, "de_plays": de_plays,
            "react": react, "big": big, "rubble": sum(1 for p in plays if p["rubble"]), "dur": dur, "n": len(plays), "spent": sum(p["cost"] for p in plays), "low_s": low_s, "wc_t": wc_t, "wc_deck": any(is_wc(c, kb) for c in deck),
            "wc60": any(x <= 60 for x in wc_t), "wc_gap": max(gaps) if gaps else dur,
            "early_cap": sum(1 for p in plays if p["t"] <= 10 and p["elixir_before"] >= 9.3), "cheap_run": best, "plays": plays}


def all_matches(state_dir: Path):
    out = list(sc.pick_matches(state_dir, ["loss", "unknown", "win"]))
    have = {n.split()[0] for n, _ in out}
    for run_id, mt in EXTRA_RAW:
        name = f"{run_id}_m{mt}"
        if name in have:
            continue
        try:
            m = sim.load_match(state_dir, run_id, mt)
        except Exception:                       # noqa: BLE001 - tool: a missing raw match is simply skipped
            continue
        if len(m["rows"]) >= 20:
            out.append((name + " raw", m))
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--before", type=Path, default=ROOT / "advise_round7_baseline.py")
    ap.add_argument("--after", type=Path, default=ROOT / "advise.py", help="the candidate advisor (default: the live advise.py; use a staging copy while the bot runs)")
    ap.add_argument("--state", type=Path, default=ROOT / "state")
    ap.add_argument("--md", type=Path, default=None)
    ap.add_argument("--trace", default=None, help="match name (substring): print the current advisor's answer per tick")
    ap.add_argument("--from", dest="t0", type=float, default=0.0)
    ap.add_argument("--to", dest="t1", type=float, default=1e9)
    ap.add_argument("--which", default="after", choices=["before", "after"])
    a = ap.parse_args()
    kb = json.loads((ROOT / "cards.json").read_text(encoding="utf-8"))
    old, new = sc.load_advise(a.before, "advise_before"), sc.load_advise(a.after, "advise_after")
    if a.trace:
        for name, m in all_matches(a.state):
            if a.trace in name:
                run(new if a.which == "after" else old, m, kb, sc.model_snapshots(m, kb), trace=(a.t0, a.t1))
        return 0
    lines = ["| match | ver | plays | spent | s<4 elixir | first wc (s) | wc deck | wc<=60 | longest wc gap | early cap plays | cheap run |", "|---|---|---|---|---|---|---|---|---|---|---|"]
    tot = {"before": Counter(), "after": Counter()}
    reacts = {"before": [], "after": []}
    bigs = {"before": [], "after": []}
    for name, m in all_matches(a.state):
        snaps = sc.model_snapshots(m, kb)
        for tag, adv in (("before", old), ("after", new)):
            r = run(adv, m, kb, snaps)
            first = r["wc_t"][0] if r["wc_t"] else None
            lines.append(f"| {name} | {tag} | {r['n']} | {r['spent']:.0f} | {r['low_s']:.0f} ({r['low_s'] / max(r['dur'], 1):.0%}) | {first if first is not None else '-'} | "
                         f"{'y' if r['wc_deck'] else 'n'} | {'y' if r['wc60'] else 'n'} | {r['wc_gap']:.0f} | {r['early_cap']} | {r['cheap_run']} |")
            t = tot[tag]
            reacts[tag] += r["react"]
            bigs[tag] += r["big"]
            t.update(rubble=r["rubble"], wc_n=r["wc_n"], pairs=r["pairs"], counter_n=r["counter_n"], st_swarm=r["st_swarm"], st_swarm_el=r["st_swarm_el"],
                     de_spent=r["de_spent"], de_plays=r["de_plays"])
            t.update(matches=1, n=r["n"], spent=r["spent"], dur=r["dur"], low=r["low_s"], wcdeck=int(r["wc_deck"]), wc60=int(r["wc60"] and r["wc_deck"]),
                     early=r["early_cap"], cheap=r["cheap_run"], gap=r["wc_gap"] if r["wc_deck"] else 0.0)
    lines += ["", "| version | matches | plays | elixir spent | time under 4 elixir | matches with a wc in the deck | wc played within 60 s | mean longest wc gap (wc decks, s) | early cap plays | mean cheap run |",
              "|---|---|---|---|---|---|---|---|---|---|"]
    for k in ("before", "after"):
        t = tot[k]
        lines.append(f"| {k} | {t['matches']} | {t['n']} | {t['spent']:.0f} | {t['low'] / max(t['dur'], 1):.1%} | {t['wcdeck']} | {t['wc60']} | "
                     f"{t['gap'] / max(t['wcdeck'], 1):.0f} | {t['early']} | {t['cheap'] / max(t['matches'], 1):.1f} |")
    import statistics
    lines += ["", "Reaction time from an enemy track crossing the river (y >= 386) to OUR next play (tracks answered within 15 s; replayed enemy, our elixir simulated):", ""]
    for k in ("before", "after"):
        r_ = reacts[k]
        lines.append(f"- {k}: {len(r_)} tracks, median {statistics.median(r_) if r_ else float('nan'):.2f} s, mean {sum(r_) / max(len(r_), 1):.2f} s")
    lines += ["", "Round 9: finish spells cast at a destroyed enemy tower ('rubble'), and big-hit episodes on our princess towers (recorder hp_loss_rate >= 400; "
              "seconds to our next play in that lane, None = no play in that lane within the match):", ""]
    for k in ("before", "after"):
        b = bigs[k]
        ans = sorted(x for x in b if x is not None)
        lines.append(f"- {k}: rubble casts {tot[k]['rubble']}; big-hit episodes {len(b)}, answered within 1.5 s {sum(1 for x in ans if x <= 1.5)}, "
                     f"median {statistics.median(ans) if ans else float('nan'):.2f} s, never answered in-lane {sum(1 for x in b if x is None)}")
    lines += ["", "Round 13 offence / swarm proxies ('pairs' = win condition followed by a non-spell card in its lane 1-12 s later; "
              "'single-target into swarm' = non-splash card played into a lane with >= 4 enemy units on our half and no tank):", "",
              "| version | win-condition plays / match | wc + support pairs | counter-push plays | single-target cards into swarms (elixir) | double-elixir plays / elixir |",
              "|---|---|---|---|---|---|"]
    for k in ("before", "after"):
        t = tot[k]
        mm = max(t["matches"], 1)
        lines.append(f"| {k} | {t['wc_n'] / mm:.2f} ({t['wc_n']}) | {t['pairs']} | {t['counter_n']} | {t['st_swarm']} ({t['st_swarm_el']:.0f}) | {t['de_plays']} / {t['de_spent']:.0f} |")
    text = "\n".join(lines) + "\n"
    print(text)
    if a.md:
        a.md.write_text(text, encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
