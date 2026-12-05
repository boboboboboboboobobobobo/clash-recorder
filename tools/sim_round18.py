"""Round 18 before/after comparison: sim_round17's defence metrics plus four new ones (user review of the live round-17 matches 20261127-150658).

    python tools/sim_round18.py --before advise_round18_baseline.py [--after advise.py] [--md notes/sim_round18.md] [--only 20261127] [--list]

Same replay as tools/sim_round7.py / sim_round17.py (our elixir and hand simulated from the match's draw events; the enemy, the towers and our friendly
units replayed from the log, they never react to our plays). New metrics, judged the same way for both versions with the CANDIDATE advisor's model
functions (trade_eval / kite_judge / swarm_eff), so they measure the decisions, not the model:

  bad-trade defences   troop / building plays in a lane with a typed troop attacker on our approach (y >= 330): the duel (trade_eval) of the card
                       against the unit it will fight (r18_engaged: the strongest typed unit of the lane it can hit) from the drop point, tower help while the lane tower is >= 25 %:
                       the card dies having destroyed < 75 % of its cost (buildings < 50 %). Counted plays / elixir.
  kite lateness        cheap troops (<= 3) and buildings played into a lane with a troop-targeting melee heavy hitter (KITE_TYPES) on our approach:
                       kite_judge walks the attacker from its replayed position at the drop toward the tower it attacks; late = in range of the tower
                       before the decoy (landing 0.65 s after the drop) is in its sight and nearer than the tower. Median margin at landing (tiles).
  Arrows on swarms     swarm episodes: a swarm card (data: 3+ units, or an untyped clump of 3 within 70 px) of one lane reaching y >= 290 while Arrows is
                       in the simulated hand with >= 3 elixir; cast early = Arrows in that lane before any swarm unit of the episode reaches the tower
                       zone (y >= 485); let through = it reached the zone (or the episode ended) with no Arrows cast although affordable.
  support behind wc    our win-condition plays: a troop card in the same lane within 6 s (and the median delay), a spell on their half of that lane within
                       14 s, and plays in the OTHER lane within 6 s (split).
"""
from __future__ import annotations

import argparse
import json
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))
import sim_compare as sc  # noqa: E402
import sim_round17 as s17  # noqa: E402  (patches sim_round7.make_state with the raw tower reads)
import sim_round7 as s7  # noqa: E402

THREAT_Y, ARROW_Y, ZONE_Y, RIVER_Y = 330, 290, 485, 386


class Recorder:
    """Proxy around an advisor module: records (t, elixir, hand) of every call so the metrics know what was in hand."""

    def __init__(self, adv):
        self.adv = adv
        self.ticks = []

    def advise(self, state, kb, fs, memory):
        self.ticks.append((state["t"], float(state["elixir"]), [h.get("card") for h in state.get("hand") or []]))
        return self.adv.advise(state, kb, fs, memory)


def lane_of(x: float) -> str:
    return "left" if x < 290.7 else "right"


def units_at(m: dict, t: float) -> list:
    return [u for u in m["units"].get(round(t, 1), []) if u.get("team") == "enemy" and not u.get("stale")
            and isinstance(u.get("x"), (int, float)) and isinstance(u.get("y"), (int, float))]


def tower_frac(m: dict, t: float, lane: str) -> float | None:
    best = None
    for r in m["rows"]:
        if r["t"] > t:
            break
        best = (r.get("towers") or {}).get("your_" + lane, best)
    return best


def metrics(J, m: dict, kb: dict, plays: list, ticks: list, lists: dict, name: str) -> dict:
    out = Counter()
    margins = []
    sup_delay = []
    # ---- bad trades and kites
    for p in plays:
        card, ln, t = p["card"], p.get("lane"), p["t"]
        if ln not in ("left", "right") or not card or J.is_spell_card(card) or s7.is_wc(card, kb):
            continue
        to = p.get("to") or [0, 0]
        grp = [u for u in units_at(m, t) if lane_of(u["x"]) == ln and u["y"] >= THREAT_Y and not J.is_building_type(u.get("type"))]
        att = J.r18_engaged(card, grp)
        if att is None:
            continue
        st = J._r18_stats(att["type"], False)
        if st is None or st["bld_only"]:
            continue
        tf = tower_frac(m, t, ln)
        tower = J.R18_TOWER_DPS if (tf is None or tf >= J.R18_TOWER_ALIVE) else 0.0
        dist = J.math.dist(J._r18_ground_tile(att), J._tiles.ref_to_tile(*to))
        ev = J.trade_eval(card, att["type"], dist, tower)
        if ev is not None:
            out["trade_n"] += 1
            if ev["bad"]:
                out["bad_n"] += 1
                out["bad_el"] += float(p["cost"])
                lists["bad"].append((name, round(t, 1), card, att["type"], round(dist, 1), ev["value"], p.get("rule"), (p.get("why") or "")[:90]))
        if att["type"] in J.KITE_TYPES and (p["cost"] <= 3 or J.is_building_type(card)) and st["range"] < 3.0:
            towers = {"your_" + k: tower_frac(m, t, k) for k in ("left", "right")}
            kj = J.kite_judge(att, ln, tuple(to), 0.65, towers)
            out["kite_n"] += 1
            out["kite_late"] += int(kj["late"])
            margins.append(kj["margin"])
            lists["kite"].append((name, round(t, 1), card, att["type"], (round(att["x"]), round(att["y"])), tuple(round(v) for v in to), kj["late"], kj["margin"], p.get("rule")))
    # ---- Arrows episodes
    arrows_t = [(p["t"], p.get("lane"), (p.get("to") or [0, 0])) for p in plays if p["card"] == "Arrows"]
    out["arrows_casts"] += len(arrows_t)
    tick_t = [x[0] for x in ticks]
    import bisect
    eps = {}
    for t in sorted(m["units"]):
        us = units_at(m, t)
        for ln in ("left", "right"):
            lu = [u for u in us if lane_of(u["x"]) == ln and u["y"] >= ARROW_Y and not J.is_building_type(u.get("type"))]
            sw = [u for u in lu if J.is_swarm_type(u.get("type"))]
            unt = [u for u in lu if not u.get("type")]
            if len(unt) >= 3 and J.best_clump(unt)[0] >= 3:
                sw += unt
            e = eps.get(ln)
            if sw:
                if e is None or t - e["last"] > 2.0:
                    if e is not None:
                        lists["_eps"].append(e)
                    e = eps[ln] = {"lane": ln, "t0": t, "last": t, "reach": None, "types": Counter(), "avail": False}
                e["last"] = t
                e["types"].update(u.get("type") or "untyped" for u in sw)
                if e["reach"] is None and any(u["y"] >= ZONE_Y for u in sw):
                    e["reach"] = t
                if e["reach"] is None:
                    i = bisect.bisect_right(tick_t, t) - 1
                    if i >= 0 and "Arrows" in ticks[i][2] and ticks[i][1] >= 3.0:
                        e["avail"] = True
    for e in list(eps.values()) + lists.pop("_eps", []):
        if not e["avail"]:
            continue
        end = e["reach"] if e["reach"] is not None else e["last"]
        early = any(e["t0"] - 0.5 <= at <= end and al == e["lane"] for at, al, _ in arrows_t)
        late = (not early) and any(end < at <= e["last"] + 1.0 and al == e["lane"] for at, al, _ in arrows_t)
        out["sw_n"] += 1
        out["sw_early"] += int(early)
        out["sw_late"] += int(late)
        out["sw_through"] += int(not early)
        if not early:
            lists["through"].append((name, round(e["t0"], 1), e["lane"], dict(e["types"].most_common(3)), "late cast" if late else "none"))
    lists.setdefault("_eps", [])
    # ---- support behind our win condition
    for p in plays:
        if not s7.is_wc(p["card"], kb) or p.get("lane") not in ("left", "right"):
            continue
        ln, t = p["lane"], p["t"]
        out["wc_n"] += 1
        sup = [q for q in plays if q is not p and q.get("lane") == ln and 0 < q["t"] - t <= 6.0 and not J.is_spell_card(q["card"]) and not s7.is_wc(q["card"], kb)]
        spl = [q for q in plays if q.get("lane") == ln and 0 < q["t"] - t <= 14.0 and J.is_spell_card(q["card"]) and (q.get("to") or [0, 999])[1] < RIVER_Y]
        split = [q for q in plays if q.get("lane") not in (ln, None) and 0 < q["t"] - t <= 6.0]
        out["wc_sup"] += int(bool(sup))
        out["wc_spell"] += int(bool(spl))
        out["wc_split"] += int(bool(split))
        if sup:
            sup_delay.append(min(q["t"] for q in sup) - t)
        lists["wc"].append((name, round(t, 1), p["card"], ln, [(q["card"], round(q["t"] - t, 1)) for q in sup], [q["card"] for q in spl], [q["card"] for q in split]))
    return {"c": out, "margins": margins, "sup_delay": sup_delay}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--before", type=Path, default=ROOT / "advise_round18_baseline.py")
    ap.add_argument("--after", type=Path, default=ROOT / "advise.py")
    ap.add_argument("--state", type=Path, default=ROOT / "state")
    ap.add_argument("--md", type=Path, default=None)
    ap.add_argument("--only", default=None)
    ap.add_argument("--list", action="store_true", help="print the per-event lists (bad trades, kites, swarms let through, win-condition pushes)")
    a = ap.parse_args()
    kb = json.loads((ROOT / "cards.json").read_text(encoding="utf-8"))
    vers = {"before": sc.load_advise(a.before, "advise_before18"), "after": sc.load_advise(a.after, "advise_after18")}
    J = vers["after"]
    tot = {k: Counter() for k in vers}
    marg = {k: [] for k in vers}
    sdel = {k: [] for k in vers}
    reacts = {k: [] for k in vers}
    bigs = {k: [] for k in vers}
    mist = {k: defaultdict(float) for k in vers}
    lists = {k: defaultdict(list) for k in vers}
    for name, m in s7.all_matches(a.state):
        if a.only and a.only not in name:
            continue
        snaps = sc.model_snapshots(m, kb)
        for tag, adv in vers.items():
            r7 = s7.run(adv, m, kb, snaps)
            rec = Recorder(adv)
            r = s17.run17(rec, m, kb, snaps)
            plays = r7["plays"]                 # same decisions as run17 (deterministic); sim_round7 keeps the card / lane, we need the drop point
            _attach_drop(adv, m, kb, snaps, plays)
            mt = metrics(J, m, kb, plays, rec.ticks, lists[tag], name.split()[0])
            t = tot[tag]
            t.update(mt["c"])
            marg[tag] += mt["margins"]
            sdel[tag] += mt["sup_delay"]
            t.update(matches=1, n=r7["n"], spent=r7["spent"], dur=r["dur"], broke=r["broke_s"], cap=r["cap_s"], big_fair=sum(r["big_fair"]),
                     big_wide=sum(r["big_wide"]), big_n=len(r["big_fair"]), wc=r7["wc_n"])
            reacts[tag] += r7["react"]
            bigs[tag] += r7["big"]
            for k, v in r["mistakes"].items():
                mist[tag][k] += v
    L = ["| version | matches | plays | big hits <= 1.5 s (of) | big-hit median s | answered -2..+1.5 s (-4..+1.5 s) | reaction median s | broke % | cap time % | "
         "HP-weighted hold / broke / offence-into-attack |", "|" + "---|" * 10]
    for k in vers:
        t = tot[k]
        ans = sorted(x for x in bigs[k] if x is not None)
        mm = mist[k]
        L.append(f"| {k} | {t['matches']} | {t['n']} | {sum(1 for x in ans if x <= 1.5)} ({len(bigs[k])}) | {statistics.median(ans) if ans else float('nan'):.2f} | "
                 f"{t['big_fair']} ({t['big_wide']}) of {t['big_n']} | {statistics.median(reacts[k]) if reacts[k] else float('nan'):.2f} | "
                 f"{100 * t['broke'] / max(t['dur'], 1):.1f} | {100 * t['cap'] / max(t['dur'], 1):.1f} | "
                 f"{mm['hold_affordable']:.0f} / {mm['broke']:.0f} / {mm['offence_into_attack']:.0f} |")
    L += ["", "| version | bad-trade defences (of judged) / elixir | kites late (of) / median margin t | Arrows swarm episodes: early / late / let through (of) | "
          "Arrows casts | wc pushes: support <= 6 s / median delay s / spell <= 14 s / other-lane play <= 6 s (of) |", "|---|---|---|---|---|---|"]
    for k in vers:
        t = tot[k]
        L.append(f"| {k} | {t['bad_n']} ({t['trade_n']}) / {t['bad_el']:.0f} | {t['kite_late']} ({t['kite_n']}) / "
                 f"{statistics.median(marg[k]) if marg[k] else float('nan'):.2f} | {t['sw_early']} / {t['sw_late']} / {t['sw_through']} ({t['sw_n']}) | "
                 f"{t['arrows_casts']} | {t['wc_sup']} / {statistics.median(sdel[k]) if sdel[k] else float('nan'):.1f} / {t['wc_spell']} / {t['wc_split']} ({t['wc_n']}) |")
    text = "\n".join(L) + "\n"
    if a.list:
        for k in vers:
            for key in ("bad", "kite", "through", "wc"):
                text += f"\n### {k} {key} ({len(lists[k][key])})\n" + "\n".join(str(x) for x in lists[k][key][:400]) + "\n"
    print(text)
    if a.md:
        a.md.write_text(text, encoding="utf-8")
    return 0


def _attach_drop(adv, m, kb, snaps, plays):
    """sim_round7.run does not keep the drop point; replay once more and copy to_ref onto the plays (deterministic: same plays in the same order)."""
    import sim
    rows = m["rows"]
    snap_t = [x[0] for x in snaps] if snaps else []
    deck = sim.deck_from_events(m["events"])
    cyc = sim.Cycle(deck[:4], deck[4:8])
    elixir = float(rows[0]["elixir"])
    memory: dict = {}
    last_batch, slot_t = -1e9, {}
    prev_t = rows[0]["t"]
    k = 0
    for r in rows:
        t = r["t"]
        elixir = min(sim.MAX_ELIXIR, elixir + max(0.0, t - prev_t) * sim.regen_rate(t))
        prev_t = t
        if t - last_batch < sim.COOLDOWN_S:
            continue
        state = s7.make_state(m, r, t, elixir, cyc, snaps, snap_t, kb, memory)
        out = adv.advise(state, kb, 1.0, memory)
        if out["action"] != "play":
            continue
        fresh = [p for p in out["plan"] if slot_t.get(p["slot"], -1e9) + sim.SLOT_LOCK_S <= t]
        if not fresh:
            continue
        last_batch = t
        for p in fresh:
            card = cyc.hand[p["slot"]]
            cost = s7.cost_of(card, kb)
            if cost > elixir + 1e-9:
                continue
            cyc.play(p["slot"])
            elixir -= cost
            slot_t[p["slot"]] = t
            if k < len(plays):
                plays[k]["to"] = p.get("to_ref")
                plays[k]["rule"] = p.get("rule")
            k += 1


if __name__ == "__main__":
    sys.exit(main())
