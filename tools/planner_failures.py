"""Where would the planner play BADLY on real states? Replays the CURRENT planner over every archived match and counts failure modes.

    python tools/planner_failures.py --dump state/planner_failures.jsonl [--runs 20261127-17,20261127-18,20261127-21] [--every 1.0]
    python tools/planner_failures.py --report state/planner_failures.jsonl [--md out.md]
    python tools/planner_failures.py --shadow            # the same 'waits while a tower is hit' count on state/planner_shadow.jsonl

State per second of each match: units / towers / our elixir from the archive, the hand by cycle from the card_played events
(tools/planner_live_check.CycleHand: an approximation), the opponent from the deploy-based estimate. The planner keeps its memory over the
match. The board does NOT react to the planner's choice (the logged engine played), so these are DECISIONS on real boards joined to what the
real board then did to our towers (logged hp lost in the next 6 s): a count of situations, not of results.

Failure modes (each: states, and the logged hp our towers lost in the next 6 s summed over those states' distinct 6 s episodes):
  wait_under_fire   WAIT with a troop / building affordable while our towers lose >= 150 hp in the next 6 s and an enemy is on our half
  wait_enemy_at_tower  WAIT with a troop affordable while an enemy troop is within 4.5 tiles of a princess / king tower of ours
  wrong_air         a ground-only troop (or a building that cannot hit air) played while every enemy within 6 tiles of the drop flies
  single_vs_swarm   a single-target troop of >= 4 elixir (Mini P.E.K.K.A, Musketeer, Battle Ram ...) as the answer to a typed swarm of 3+
  spell_waste       a damage spell whose circle (predicted) holds less enemy value than 0.7 x its cost and no tower finish
  overcommit        a play that leaves < 1 elixir while enemy troops worth >= 3 elixir are on the board but the play is not a defence
                    (dropped more than 7 tiles from every enemy), or leaves < 1 with nothing on the board at all (quiet all-in)
  no_push           elixir >= 9.5 and WAIT (leak)
  far_defence       a defensive kind (intercept / kite / ranged_* / pull_*) dropped > 8 tiles from every enemy unit
  unknown_ignored   every enemy on our half is untyped (generic) and the planner WAITs with a troop affordable
"""
from __future__ import annotations

import argparse
import bisect
import json
import math
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.append(str(ROOT / "tools"))
import planner  # noqa: E402
from clash_recorder import tiles as T  # noqa: E402
from crsim import cards as C  # noqa: E402
from crsim import fromstate as FS  # noqa: E402
from crsim.arena import TOWER_POS  # noqa: E402
import validate_arena as V  # noqa: E402
from planner_logged import make_state, opp_snapshot  # noqa: E402
from planner_live_check import CycleHand  # noqa: E402

OLD_DECK = ["Archers", "Arrows", "Giant", "Goblin Cage", "Knight", "Mini P.E.K.K.A", "Musketeer", "Skeletons"]
LIVE_DECK = ["Knight", "Bomber", "Valkyrie", "Arrows", "Cannon", "Mini P.E.K.K.A", "Battle Ram", "Musketeer"]
DEF_KINDS = ("intercept", "kite", "ranged_behind", "ranged_side", "pull_centre", "pull_43", "pull_inline", "pull_path", "behind_threat",
             "unknown_guard")
SWARM_MIN = 3


def enemy_list(st: dict) -> list:
    out = []
    deck = FS.opponent_deck(st.get("opponent") or {})
    for u in st.get("enemy_units") or []:
        if not FS._valid(u):
            continue
        x, y = FS.ground_tile(u)
        name, how = FS.resolve_type(u, deck, 4)
        cs = C.card_spec(name, 4) if name else None
        flying = bool(cs.units[0][0].flying) if (cs and cs.units) else ((u.get("coarse") or {}).get("air_ground") == "air")
        bodies = cs.bodies if cs else 1
        val = float(cs.cost) if cs else 3.0
        out.append({"type": name, "how": how, "x": round(x, 1), "y": round(y, 1), "flying": flying, "bodies": bodies, "value": val,
                    "building": bool(cs and cs.kind == "building") or (u.get("coarse") or {}).get("archetype") == "building"})
    return out


def dump(a) -> int:
    kb = json.loads((ROOT / "cards.json").read_text(encoding="utf-8"))
    runs = [r for r in (a.runs or "").split(",") if r]
    n = 0
    t_start = time.time()
    with open(a.dump, "w", encoding="utf-8") as fo:
        for name, rows, urows, events in V.matches(ROOT / "state"):
            if runs and not any(name.startswith(r) for r in runs):
                continue
            if not any(r.get("towers_abs") for r in rows):
                continue
            played = []
            for e in events:
                if e.get("type") == "card_played" and e.get("card") and e["card"] not in played:
                    played.append(e["card"])
            if len(played) < 4:
                continue
            base = LIVE_DECK if sum(c in LIVE_DECK for c in played) >= sum(c in OLD_DECK for c in played) else OLD_DECK
            deck = (played + [c for c in base if c not in played])[:8]
            hand = CycleHand(events, deck)
            deploys = sorted((e for e in events if e.get("type") == "enemy_deploy"), key=lambda e: e["t"])
            urows = [u for u in urows if "t" in u and "units" in u]
            ut = [u["t"] for u in urows]
            rt = [r["t"] for r in rows]
            series = {k: V.clean_series(rows, k) for k in ("your_left", "your_right", "your_king")}
            mem: dict = {}
            print(f"{name}", file=sys.stderr, flush=True)
            t = 3.0
            tmax = rows[-1]["t"] - 6.0
            while t < tmax:
                i, j = bisect.bisect_right(rt, t) - 1, bisect.bisect_right(ut, t) - 1
                if i < 0 or j < 0 or rows[i].get("elixir") is None or not rows[i].get("towers_abs") or t - rt[i] > 1.0 or t - ut[j] > 1.0:
                    t += a.every
                    continue
                h = hand.at(t)
                st = make_state(t, rows[i], urows[j], h, opp_snapshot(deploys, t))
                o = planner.plan(dict(st), kb, 1.0, mem)
                meta = o.get("planner") or {}
                p = (o.get("plan") or [o])[0] if o.get("action") == "play" else None
                kind = None
                tile = None
                if p:
                    tile = [round(v, 1) for v in T.ref_to_tile(*p["to_ref"])]
                    w = p.get("why") or ""
                    kind = w.split(" at tile")[0].split()[-1] if w.startswith("planner:") else None
                loss = {k: round(V.loss_between(s, t, t + 6.0)) for k, s in series.items()}
                rec = {"match": name, "t": round(t, 1), "elixir": round(st["elixir"], 1), "hand": h, "card": p.get("card") if p else None,
                       "kind": kind, "tile": tile, "why": (o.get("why") or "")[:160], "top": meta.get("top"), "near": meta.get("near"), "wait_loss": meta.get("wait_loss"),
                       "perception": meta.get("perception"), "enemy": enemy_list(st), "loss6": loss, "loss6_sum": sum(loss.values()),
                       "towers": {k: (st["towers_abs"] or {}).get(k) for k in ("your_left", "your_right", "your_king")},
                       "opp": st["opponent"]["elixir_est"], "rate": {k: v for k, v in (st.get("hp_loss_rate") or {}).items() if k.startswith("your") and v}, "ms": meta.get("ms"), "err": o.get("planner_error"),
                       "friendly": len([u for u in st["friendly_units"] if FS._valid(u)])}
                fo.write(json.dumps(rec) + "\n")
                n += 1
                t += a.every
    print(f"{n} states, {time.time() - t_start:.0f} s -> {a.dump}", file=sys.stderr)
    return 0


def _cheapest_troop(hand: list) -> float:
    cs = [C.cost(c) for c in hand if c and not C.is_spell(c)]
    return min(cs) if cs else 99.0


def _episodes(recs: list) -> tuple[int, float]:
    """(distinct episodes, hp): states of one match closer than 6 s are one episode; its hp is the largest 6 s loss inside it."""
    best: list = []
    last_m, last_t = None, -1e9
    for r in sorted(recs, key=lambda r: (r["match"], r["t"])):
        if r["match"] == last_m and r["t"] - last_t <= 6.0:
            best[-1] = max(best[-1], r["loss6_sum"])
        else:
            best.append(r["loss6_sum"])
        last_m, last_t = r["match"], r["t"]
    return len(best), float(sum(best))


def classify(r: dict) -> list:
    out = []
    en = r["enemy"]
    troops = [e for e in en if not e["building"]]
    ours = [e for e in troops if e["y"] >= 16.5]
    cheap = _cheapest_troop(r["hand"])
    can = r["elixir"] + 1e-6 >= cheap
    card, kind, tile = r["card"], r["kind"] or "", r["tile"]
    at_tower = [e for e in troops if min(math.hypot(e["x"] - tx, e["y"] - ty) for tx, ty in TOWER_POS[0].values()) <= 4.5]
    if card is None:
        if can and ours and r["loss6_sum"] >= 150:
            out.append("wait_under_fire")
        if can and at_tower:
            out.append("wait_enemy_at_tower")
        if r["elixir"] >= 9.5:
            out.append("no_push")
        if can and ours and all(e["how"] == "generic" for e in ours):
            out.append("unknown_ignored")
        return out
    cs = C.card_spec(card, 4)
    if cs is None:
        return out
    after = r["elixir"] - cs.cost
    dists = [(math.hypot(e["x"] - tile[0], e["y"] - tile[1]), e) for e in troops] if tile else []
    nearest = min((d for d, _ in dists), default=99.0)
    if cs.kind == "spell":
        if cs.spell.dmg > 0 and not cs.spell.spawn and "spell_tower" not in kind:
            val = sum(e["value"] for d, e in dists if d <= cs.spell.radius + 1.5)
            if val < 0.7 * cs.cost:
                out.append("spell_waste")
    else:
        u0 = cs.units[0][0]
        close = [e for d, e in dists if d <= 6.0]
        if close and all(e["flying"] for e in close) and not u0.hits_air and not u0.bonly:
            out.append("wrong_air")
        sw = [e for e in close if e["type"] and e["bodies"] >= SWARM_MIN]
        if sw and cs.cost >= 4 and u0.splash <= 0 and cs.bodies <= 1 and not u0.bonly and kind in DEF_KINDS \
                and not [e for e in close if e["bodies"] < SWARM_MIN]:
            out.append("single_vs_swarm")
        if kind in DEF_KINDS and nearest > 8.0:
            out.append("far_defence")
    if after < 1.0:
        board = sum(e["value"] for e in troops if e["y"] >= 11.0)
        if (board >= 3.0 and nearest > 7.0 and cs.kind != "spell") or (not troops and r["elixir"] < 9.3):
            out.append("overcommit")
    return out


def report(a) -> int:
    recs = [json.loads(x) for x in open(a.report, encoding="utf-8") if x.strip()]
    by = defaultdict(list)
    for r in recs:
        for f in classify(r):
            by[f].append(r)
    nm = len({r["match"] for r in recs})
    plays = [r for r in recs if r["card"]]
    lines = [f"# Planner failure modes on logged states ({time.strftime('%Y-%m-%d %H:%M')})", "",
             f"{nm} matches, {len(recs)} states (1 per s), planner plays in {len(plays)} ({100 * len(plays) / max(1, len(recs)):.0f} %), "
             f"errors {sum(1 for r in recs if r.get('err'))}.", "",
             "| failure mode | states | % of states | distinct episodes | logged hp our towers lost in those episodes (next 6 s) |", "|---|---|---|---|---|"]
    order = ["wait_under_fire", "wait_enemy_at_tower", "unknown_ignored", "wrong_air", "single_vs_swarm", "spell_waste", "overcommit", "no_push",
             "far_defence"]
    for k in order:
        rs = by.get(k, [])
        eps, hp = _episodes(rs)
        lines.append(f"| {k} | {len(rs)} | {100 * len(rs) / max(1, len(recs)):.1f} | {eps} | {hp:.0f} |")
    tot_loss_states = [r for r in recs if r["loss6_sum"] >= 150]
    e_all, hp_all = _episodes(tot_loss_states)
    lines += ["", f"Reference: states followed by >= 150 hp lost in 6 s: {len(tot_loss_states)} ({e_all} episodes, {hp_all:.0f} hp).", ""]
    wuf = by.get("wait_under_fire", [])
    import re
    cc = Counter(re.sub(r"[-+]?\d+\.?\d*", "N", r["why"])[:80] for r in wuf)
    lines.append("wait_under_fire by reason: " + "; ".join(f"{v} x {k}" for k, v in cc.most_common(8)))
    cc = Counter(r["card"] for r in plays)
    lines.append("")
    lines.append("Planner plays by card: " + ", ".join(f"{c} {n}" for c, n in cc.most_common()))
    cc = Counter(r["kind"] for r in plays)
    lines.append("Planner plays by kind: " + ", ".join(f"{c} {n}" for c, n in cc.most_common()))
    el_after = [r["elixir"] - (C.cost(r["card"]) or 0) for r in plays]
    if el_after:
        el_after.sort()
        lines.append(f"Elixir left after a play: median {el_after[len(el_after) // 2]:.1f}, < 1 in {100 * sum(1 for v in el_after if v < 1) / len(el_after):.0f} %")
    # typed vs untyped threats
    for lab, pred in (("all enemies on our half typed", lambda es: all(e["how"] != "generic" for e in es)),
                      ("at least one untyped (generic)", lambda es: any(e["how"] == "generic" for e in es)),
                      ("all untyped (generic)", lambda es: all(e["how"] == "generic" for e in es))):
        rs = [r for r in recs if [e for e in r["enemy"] if e["y"] >= 16.5 and not e["building"]]
              and pred([e for e in r["enemy"] if e["y"] >= 16.5 and not e["building"]]) and r["elixir"] >= _cheapest_troop(r["hand"])]
        if rs:
            pl = sum(1 for r in rs if r["card"])
            lines.append(f"Enemy on our half, a troop affordable, {lab}: {len(rs)} states, planner plays in {100 * pl / len(rs):.0f} %, "
                         f"mean logged loss next 6 s {sum(r['loss6_sum'] for r in rs) / len(rs):.0f} hp")
    ms = sorted(r["ms"] for r in recs if r.get("ms") is not None)
    if ms:
        lines.append(f"Latency: p50 {ms[len(ms) // 2]:.1f} ms, p90 {ms[int(.9 * len(ms))]:.1f}, p99 {ms[int(.99 * len(ms))]:.1f}, max {ms[-1]:.1f}")
    lines += ["", "Examples (first 5 per mode):", ""]
    for k in order:
        for r in by.get(k, [])[:5]:
            en = ", ".join(f"{e['type'] or '?'}@({e['x']},{e['y']})" for e in r["enemy"][:5])
            lines.append(f"- {k}: {r['match']} t={r['t']} elx {r['elixir']} hand {r['hand']} | {r['card'] or 'WAIT'} {r['kind'] or ''} {r['tile'] or ''} | "
                         f"enemy {en} | loss6 {r['loss6_sum']} | {r['why'][:110]}")
    txt = "\n".join(lines)
    print(txt)
    if a.md:
        a.md.write_text(txt + "\n", encoding="utf-8")
    return 0


def shadow(a) -> int:
    """The live shadow log (the planner's choice on the REAL state, real hand): planner WAIT while our towers then lose hp."""
    rows = [json.loads(x) for x in open(ROOT / "state" / "planner_shadow.jsonl", encoding="utf-8") if x.strip()]
    idx = [json.loads(x) for x in open(ROOT / "state" / "matches" / "index.jsonl", encoding="utf-8") if x.strip()]
    idx = sorted((m for m in idx if m.get("wall_start")), key=lambda m: m["wall_start"])
    ws = [m["wall_start"] for m in idx]
    series = {}
    out = defaultdict(lambda: Counter())
    eps = defaultdict(list)
    for r in rows:
        i = bisect.bisect_right(ws, r["wall"]) - 1
        if i < 0 or r.get("t") is None or r["wall"] - idx[i]["wall_start"] > idx[i]["duration_s"] + 15:
            continue
        m = idx[i]
        if abs((r["wall"] - m["wall_start"]) - r["t"]) > 3:
            continue
        name = m["name"]
        if name not in series:
            d = ROOT / "state" / "matches" / m["path"]
            tl = [x for x in V.read_jsonl(d / "timeline.jsonl") if "t" in x]
            series[name] = [V.clean_series(tl, k) for k in ("your_left", "your_right", "your_king")]
        loss = sum(V.loss_between(s, r["t"], r["t"] + 6.0) for s in series[name])
        run = name.split("_")[0]
        c = out[run]
        c["states"] += 1
        pw = r["planner"]["action"] != "play"
        el = r.get("elixir") or 0
        c["planner_wait"] += pw
        if loss >= 150:
            c["loss150"] += 1
            if pw and el >= 4:
                c["wait_under_fire_elx4"] += 1
                eps[run].append({"match": name, "t": r["t"], "loss6_sum": loss})
            if r["advise"]["action"] != "play" and el >= 4:
                c["advise_hold_under_fire_elx4"] += 1
        if el >= 9.5 and pw:
            c["no_push_elx9.5"] += 1
        p = r.get("perception") or {}
        if p.get("generic") and not p.get("typed") and not p.get("candidate") and not p.get("deck"):
            c["all_generic"] += 1
            c["all_generic_wait"] += pw
    for run, c in sorted(out.items()):
        e, hp = _episodes(eps[run])
        print(run, dict(c), f"wait_under_fire episodes {e}, hp {hp:.0f}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dump", type=Path, default=None)
    ap.add_argument("--report", type=Path, default=None)
    ap.add_argument("--shadow", action="store_true")
    ap.add_argument("--runs", default="")
    ap.add_argument("--every", type=float, default=1.0)
    ap.add_argument("--md", type=Path, default=None)
    a = ap.parse_args()
    if a.shadow:
        return shadow(a)
    if a.dump:
        dump(a)
        if a.report is None:
            a.report = a.dump
    if a.report:
        return report(a)
    return 0


if __name__ == "__main__":
    sys.exit(main())
