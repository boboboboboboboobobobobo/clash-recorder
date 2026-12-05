"""Round 17 before/after comparison: defence metrics plus tower-HP-weighted decision mistakes, over every archived match.

    python tools/sim_round17.py --before advise_round17_baseline.py [--after advise.py] [--md notes/sim_round17.md] [--only 20261127]

Same replay as tools/sim_round7.py (read its docstring): OUR elixir and hand are simulated from the match's own draw events, the enemy, the towers and
our friendly units are replayed from the log and never react to our plays. So the 'mistake' numbers are a decision-quality proxy, not an outcome:
a tick where the advisor holds while the LOGGED tower of that lane goes on to lose hit points is weighted by that loss.

Metrics (per version, summed over matches):
  big hits <= 1.5 s / median      sim_round7's big-hit episodes (recorder hp_loss_rate >= 400): seconds to our next play in that lane
  reaction median                 enemy track crossing the river -> our next play (sim_round7)
  broke %                         share of match time at <= 3 simulated elixir (scorecard's broke_pct, on the simulated bar)
  cap plays / cap time %          plays made at >= 9.3 elixir; share of time at >= 9.8 (leaking)
  wc / match                      win-condition troop plays per match
  HP-weighted mistakes            per lane and 1 s bucket, the logged hp the lane's princess tower (or the king, when it is the one losing) lost in
                                  the 4 s after the tick, when >= 100:
     hold_affordable   the advisor held (or played only in the other lane / at their side) while a troop it could afford was in hand and an
                       enemy of that lane was on our half
     broke             same, but nothing affordable (elixir under the cheapest troop): the spending of the 10 s before is the real cause
     offence_into_attack   a win-condition / push play while >= 2 enemy units (or a typed tank) stood on our half in either lane; weighted by
                       the hp any of our towers lost in the 8 s after
"""
from __future__ import annotations

import argparse
import bisect
import json
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))
import sim  # noqa: E402
import sim_compare as sc  # noqa: E402
import sim_round7 as s7  # noqa: E402

_make_state7 = s7.make_state


def _make_state(m, r, t, elixir, cyc, snaps, snap_t, kb, memory):
    """sim_round7.make_state plus the recorder's raw tower reads (towers_raw / towers_max), which round 17's phantom-tower guard needs."""
    st = _make_state7(m, r, t, elixir, cyc, snaps, snap_t, kb, memory)
    st["towers_raw"] = r.get("towers_raw") or {}
    st["towers_max"] = r.get("towers_max") or {}
    return st


s7.make_state = _make_state        # both sim_round7.run and run17 build their states through it

CENTER_X = 290.7
OWN_HALF_Y = 386


def clean_series(rows: list, key: str) -> list:
    """(t, hp) of one of our towers: the recorder's phantom 'destroyed' latch removed (raw digits still read a number), median of 3."""
    vals = []
    for r in rows:
        v = (r.get("towers_abs") or {}).get(key)
        raw = (r.get("towers_raw") or {}).get(key)
        if (r.get("towers_src") or {}).get(key) == "destroyed" and raw and isinstance(raw[0], (int, float)) and raw[0] > 0:
            v = raw[0]
        if v is None:
            continue
        vals.append((r["t"], float(v)))
    out = []
    for i in range(len(vals)):
        w = sorted(x[1] for x in vals[max(0, i - 1): i + 2])
        out.append((vals[i][0], w[len(w) // 2]))
    return out


def loss_between(series: list, t0: float, t1: float) -> float:
    if not series:
        return 0.0
    ts = [x[0] for x in series]
    i = max(0, bisect.bisect_right(ts, t0) - 1)
    j = bisect.bisect_right(ts, t1)
    seg = series[i:j]
    if not seg:
        return 0.0
    return max(0.0, seg[0][1] - min(x[1] for x in seg))


def lane_of(x: float) -> str:
    return "left" if x < CENTER_X else "right"


def run17(adv, m: dict, kb: dict, snaps: list | None, dbg: list | None = None) -> dict:
    """sim_round7.run plus per-tick hold / mistake bookkeeping."""
    rows = m["rows"]
    snap_t = [x[0] for x in snaps] if snaps else []
    deck = sim.deck_from_events(m["events"])
    cyc = sim.Cycle(deck[:4], deck[4:8])
    elixir = float(rows[0]["elixir"])
    memory: dict = {}
    last_batch, slot_t = -1e9, {}
    plays, prev_t = [], rows[0]["t"]
    broke_s = cap_s = 0.0
    ser = {k: clean_series(rows, "your_" + k) for k in ("left", "right", "king")}
    mistakes = defaultdict(float)
    mistake_n = Counter()
    seen_bucket = set()
    hold_why = Counter()
    hold_why_hp = defaultdict(float)
    broke_spend = defaultdict(float)
    last_def: dict = {}
    reans = {"n": 0, "el": 0.0}
    troop_costs = {c: s7.cost_of(c, kb) for c in deck if not _is_spell(c, kb)}
    for r in rows:
        t = r["t"]
        dt = max(0.0, t - prev_t)
        prev_t = t
        if elixir <= 3.0:
            broke_s += dt
        if elixir >= 9.8:
            cap_s += dt
        elixir = min(sim.MAX_ELIXIR, elixir + dt * sim.regen_rate(t))
        if t - last_batch < sim.COOLDOWN_S:
            continue
        state = s7.make_state(m, r, t, elixir, cyc, snaps, snap_t, kb, memory)
        out = adv.advise(state, kb, 1.0, memory)
        played_lanes = set()
        new_plays = []
        if out["action"] == "play":
            fresh = [p for p in out["plan"] if slot_t.get(p["slot"], -1e9) + sim.SLOT_LOCK_S <= t]
            if fresh:
                last_batch = t
                for p in fresh:
                    card = cyc.hand[p["slot"]]
                    cost = s7.cost_of(card, kb)
                    if cost > elixir + 1e-9:
                        continue
                    ln = p.get("lane")
                    to = p.get("to_ref") or [0, 999]
                    pl = {"t": t, "card": cyc.play(p["slot"]), "elixir_before": elixir, "cost": cost, "rule": p.get("rule"), "why": p["why"],
                          "lane": ln, "y": to[1]}
                    plays.append(pl)
                    new_plays.append(pl)
                    if ln in ("left", "right") and to[1] >= OWN_HALF_Y - 10 and "OVERRIDE" not in (p.get("why") or ""):
                        played_lanes.add(ln)
                    elixir -= cost
                    slot_t[p["slot"]] = t
        # ---- mistake bookkeeping (1 s buckets per lane)
        us = [u for u in m["units"].get(round(t, 1), []) if u.get("team") == "enemy" and not u.get("stale") and u.get("y", 0) >= OWN_HALF_Y]
        # replay artifact gauge: a defensive play at enemy tracks our previous play in that lane (>= 3 s earlier) already met; in the real game
        # those units would be dead or hurt, in the replay they never die
        for pl in new_plays:
            ln = pl.get("lane")
            if ln not in ("left", "right") or pl.get("y", 0) < OWN_HALF_Y - 10:
                continue
            ids = {u.get("track_id") for u in us if lane_of(u["x"]) == ln and u.get("track_id") is not None}
            prev = last_def.get(ln)
            if prev is not None and t - prev[0] >= 3.0 and ids & prev[1]:
                reans["n"] += 1
                reans["el"] += pl["cost"]
            last_def[ln] = (t, ids | (prev[1] if prev is not None and t - prev[0] < 3.0 else set()))
        hand_troops = [troop_costs.get(c) for c in cyc.hand if c in troop_costs]
        cheapest = min([x for x in hand_troops if x is not None], default=None)
        for ln in ("left", "right"):
            lane_u = [u for u in us if lane_of(u["x"]) == ln]
            if not lane_u:
                continue
            hp = loss_between(ser[ln], t, t + 4.0)
            if hp < 100:
                hp_k = loss_between(ser["king"], t, t + 4.0)
                if hp_k >= 100 and (ser[ln] and ser[ln][-1][1] <= 0 or not ser[ln]):
                    hp = hp_k                       # the lane tower is gone: the king takes it
                else:
                    continue
            b = (ln, int(t))
            if b in seen_bucket or ln in played_lanes:
                continue
            seen_bucket.add(b)
            kind = "hold_affordable" if (cheapest is not None and elixir + 1e-9 >= cheapest) else "broke"
            mistakes[kind] += hp
            mistake_n[kind] += 1
            if kind == "broke":
                prior = [p for p in plays if t - 10.0 <= p["t"] <= t]
                spent = sum(p["cost"] for p in prior) or 1.0
                for p in prior:
                    broke_spend[_spend_kind(p, ln, kb)] += hp * p["cost"] / spent
                if not prior:
                    broke_spend["nothing spent in 10 s"] += hp
            if kind == "hold_affordable":
                w = (out.get("why") or "") if out["action"] != "play" else "played elsewhere: " + str(out.get("rule") or out.get("why", ""))[:40]
                hold_why[_klass(w)] += 1
                if dbg is not None:
                    dbg.append((round(t, 1), ln, round(elixir, 1), list(cyc.hand), round(hp), w[:200],
                                [(u.get("type") or "?", round(u["x"]), round(u["y"])) for u in lane_u]))
                hold_why_hp[_klass(w)] += hp
        for pl in new_plays:
            if s7.is_wc(pl["card"], kb) or (pl.get("rule") or "").startswith(("round8_starv", "tempo", "push")):
                crowd = [u for u in us if u.get("y", 0) >= OWN_HALF_Y]
                if len(crowd) >= 2 or any((u.get("type") or "") in ("Giant", "Golem", "P.E.K.K.A", "Mega Knight", "Royal Giant", "Hog Rider") for u in crowd):
                    hp = sum(loss_between(ser[k], t, t + 8.0) for k in ("left", "right", "king"))
                    if hp >= 100:
                        mistakes["offence_into_attack"] += hp
                        mistake_n["offence_into_attack"] += 1
    dur = rows[-1]["t"] - rows[0]["t"]
    # big-hit episodes (sim_round7's onsets), answered when a play in that lane lands from 2 s BEFORE the onset to 1.5 s after it (sim_round7
    # counts only plays at / after the onset, so an answer that went down 0.3 s early scores as 'late')
    big_fair, big_wide, active = [], [], set()
    for r in rows:
        for ln in ("left", "right"):
            v = (r.get("hp_loss_rate") or {}).get("your_" + ln) or 0
            if v >= 400 and ln not in active and ((r.get("towers_abs") or {}).get("your_" + ln) or 0) >= 150:
                active.add(ln)
                big_fair.append(any(p.get("lane") == ln and r["t"] - 2.0 <= p["t"] <= r["t"] + 1.5 for p in plays))
                big_wide.append(any(p.get("lane") == ln and r["t"] - 4.0 <= p["t"] <= r["t"] + 1.5 for p in plays))
            elif v < 200:
                active.discard(ln)
    return {"reans": reans, "big_fair": big_fair, "big_wide": big_wide, "plays": plays, "broke_s": broke_s, "cap_s": cap_s, "dur": dur, "mistakes": dict(mistakes), "mistake_n": dict(mistake_n),
            "hold_why": hold_why, "hold_why_hp": dict(hold_why_hp), "broke_spend": dict(broke_spend), "cap_plays": sum(1 for p in plays if p["elixir_before"] >= 9.3),
            "wc_n": sum(1 for p in plays if s7.is_wc(p["card"], kb))}


def _spend_kind(p: dict, lane: str, kb: dict) -> str:
    w = (p.get("why") or "")
    if s7.is_wc(p["card"], kb):
        return "win condition"
    if _is_spell(p["card"], kb):
        return "spell (same lane)" if p.get("lane") == lane and p.get("y", 0) >= 250 else "spell (elsewhere / tower)"
    if "cap" in w and "elixir" in w and "threat" not in w:
        return "cap / idle spend"
    if "support" in w or "counter" in w or "surviving" in w:
        return "support / counter-push"
    return "troop same lane" if p.get("lane") == lane else "troop other lane"


def _is_spell(card: str, kb: dict) -> bool:
    try:
        import cardlogic as cl
        return cl.profile(card, kb).kind == "spell"
    except Exception:          # noqa: BLE001
        return card in ("Arrows", "Fireball", "Zap", "The Log")


def _klass(w: str) -> str:
    w = w or ""
    for key, lab in (("nothing affordable", "nothing affordable"), ("let the tower", "let the tower tank"), ("waiting", "wait for answer"),
                     ("would leave", "R1 reserve"), ("not reached the river", "tank not at river"), ("R13 no card", "R13 cost cap"),
                     ("round 13", "R13 soak"), ("round16", "R16 hold"), ("round 16", "R16 hold"), ("opening hold", "R8 opening hold"),
                     ("round 8 bank", "R8 bank"), ("no threat", "no threat"), ("played elsewhere", "played elsewhere"), ("only a building", "building only")):
        if key in w:
            return lab
    return w[:40]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--before", type=Path, default=ROOT / "advise_round17_baseline.py")
    ap.add_argument("--after", type=Path, default=ROOT / "advise.py")
    ap.add_argument("--state", type=Path, default=ROOT / "state")
    ap.add_argument("--md", type=Path, default=None)
    ap.add_argument("--only", default=None, help="match-name substring filter")
    a = ap.parse_args()
    kb = json.loads((ROOT / "cards.json").read_text(encoding="utf-8"))
    vers = {"before": sc.load_advise(a.before, "advise_before17"), "after": sc.load_advise(a.after, "advise_after17")}
    tot = {k: Counter() for k in vers}
    mist = {k: defaultdict(float) for k in vers}
    mist_n = {k: Counter() for k in vers}
    whyc = {k: Counter() for k in vers}
    whyhp = {k: defaultdict(float) for k in vers}
    bspend = {k: defaultdict(float) for k in vers}
    reacts = {k: [] for k in vers}
    bigs = {k: [] for k in vers}
    per_match = []
    for name, m in s7.all_matches(a.state):
        if a.only and a.only not in name:
            continue
        snaps = sc.model_snapshots(m, kb)
        row = [name]
        for tag, adv in vers.items():
            r7 = s7.run(adv, m, kb, snaps)
            r = run17(adv, m, kb, snaps)
            t = tot[tag]
            t.update(rean_n=r["reans"]["n"], rean_el=r["reans"]["el"])
            t.update(big_fair=sum(r["big_fair"]), big_wide=sum(r["big_wide"]), big_n=len(r["big_fair"]))
            t.update(matches=1, n=r7["n"], dur=r["dur"], broke=r["broke_s"], cap=r["cap_s"], cap_plays=r["cap_plays"], wc=r7["wc_n"], spent=r7["spent"])
            reacts[tag] += r7["react"]
            bigs[tag] += r7["big"]
            for k, v in r["mistakes"].items():
                mist[tag][k] += v
            mist_n[tag].update(r["mistake_n"])
            whyc[tag].update(r["hold_why"])
            for k, v in r["hold_why_hp"].items():
                whyhp[tag][k] += v
            for k, v in r["broke_spend"].items():
                bspend[tag][k] += v
            row.append(sum(r["mistakes"].values()))
        per_match.append(row)
    L = ["| version | matches | plays | spent | big hits <= 1.5 s (of) | big-hit median s | big hits answered -2..+1.5 s (-4..+1.5 s) | reaction median s | broke % | cap time % | cap plays | wc / match |"
         " HP-weighted: hold while affordable (n) | broke (n) | offence into attack (n) | total |", "|" + "---|" * 16]
    for k in vers:
        t = tot[k]
        b = bigs[k]
        ans = sorted(x for x in b if x is not None)
        mm = mist[k]
        mn = mist_n[k]
        L.append(f"| {k} | {t['matches']} | {t['n']} | {t['spent']:.0f} | {sum(1 for x in ans if x <= 1.5)} ({len(b)}) | "
                 f"{statistics.median(ans) if ans else float('nan'):.2f} | {t['big_fair']} ({t['big_wide']}) of {t['big_n']} | {statistics.median(reacts[k]) if reacts[k] else float('nan'):.2f} | "
                 f"{100 * t['broke'] / max(t['dur'], 1):.1f} | {100 * t['cap'] / max(t['dur'], 1):.1f} | {t['cap_plays']} | {t['wc'] / max(t['matches'], 1):.2f} | "
                 f"{mm['hold_affordable']:.0f} ({mn['hold_affordable']}) | {mm['broke']:.0f} ({mn['broke']}) | "
                 f"{mm['offence_into_attack']:.0f} ({mn['offence_into_attack']}) | {sum(mm.values()):.0f} |")
    L += ["", "Replay artifact gauge: defensive plays at enemy tracks our previous play in that lane (>= 3 s earlier) already met (they never die in the "
          "replay): " + "; ".join(f"{k} {tot[k]['rean_n']} plays / {tot[k]['rean_el']:.0f} elixir" for k in vers)]
    L += ["", "Hold-while-affordable reasons (count / logged hp lost in the next 4 s):", ""]
    keys = sorted(set(whyc["before"]) | set(whyc["after"]), key=lambda k: -(whyhp["before"].get(k, 0) + whyhp["after"].get(k, 0)))
    L += ["| reason | before n | before hp | after n | after hp |", "|---|---|---|---|---|"]
    for k in keys[:16]:
        L.append(f"| {k} | {whyc['before'][k]} | {whyhp['before'].get(k, 0):.0f} | {whyc['after'][k]} | {whyhp['after'].get(k, 0):.0f} |")
    L += ["", "Broke buckets: hp attributed to what the 10 s before were spent on (by elixir share):", "", "| spent on | before hp | after hp |", "|---|---|---|"]
    for k in sorted(set(bspend["before"]) | set(bspend["after"]), key=lambda k: -bspend["before"].get(k, 0)):
        L.append(f"| {k} | {bspend['before'].get(k, 0):.0f} | {bspend['after'].get(k, 0):.0f} |")
    L += ["", "Per match HP-weighted mistakes (before -> after), largest change first:", ""]
    per_match.sort(key=lambda r: -abs(r[2] - r[1]))
    L += [f"- {r[0]}: {r[1]:.0f} -> {r[2]:.0f}" for r in per_match[:20]]
    text = "\n".join(L) + "\n"
    print(text)
    if a.md:
        a.md.write_text(text, encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
