"""Defense benchmark (2026-12-11, after the user's live review: support dropped in front of our P.E.K.K.A so the tower locked onto the
Skeleton Dragons, Cannons in odd spots, cycling at the king while their push was on our side, a weak elixir read).

Replays archived match states (state/brain/policy_cache.pkl) through the LIVE policy (brain_policy.rank + the same play/hold "mass" rule as
pick) and judges every decision taken in a defense moment or a tank-support moment:

  push moments   enemies on our half worth >= PUSH_V elixir
    answer        share of push moments with a non-spell card affordable where the AI plays (vs holds)
    regret        simulated margin (crsim, tools/sim_label, elixir units over HOLD, 9 s) of the best option minus the chosen one; 0 = it
                  picked what the simulator rates best
    cycle_push    a play at a king_ / behind_ spot with no enemy within 160 px of it (cycling while their push walks in)
    bld_off       a building placed anywhere but the building / centre-pull tiles
    bld_wrong     a building placed in the lane with no enemy while every enemy on our half is in the other lane
  tank moments   our own tank (profile hp >= TANK_HP) on the field and a support troop affordable
    sup_ahead     a support troop (hp < SUPPORT_HP) placed in the tank's lane CLOSER to the enemy than the tank (the tower shoots it first)
    sup_behind    a support troop placed in the tank's lane behind it (wanted)

    python tools/defense_bench.py [--matches 80] [--every 2] [--policy data/brain/policy.npz] [--out state/brain/defense_bench.json]
"""
from __future__ import annotations

import argparse
import json
import math
import pickle
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tools")]
import os  # noqa: E402
if os.environ.get("DEFENSE_BENCH_OPTS"):          # a directory holding an older brain_options.py / brain_policy.py to benchmark instead
    sys.path.insert(0, os.environ["DEFENSE_BENCH_OPTS"])

import brain_feats as bf  # noqa: E402
import brain_options as bo  # noqa: E402
import brain_policy as bp  # noqa: E402
import sim_label as sl  # noqa: E402

RIVER_Y = 430.0
PUSH_V = 3.0
TANK_HP = 1500.0
SUPPORT_HP = 1000.0
MID_X = 290.7
BUILDING_SPOTS = ("building_left", "building_right", "kite_centre")


def hp_of(card) -> float:
    p = bf._profile(card)
    return float(getattr(p, "hp", 0) or 0) if p is not None else 0.0


def is_tank(typ) -> bool:
    return hp_of(typ) >= TANK_HP


def is_support(card, kb) -> bool:
    info = bf.card_info(card, kb)
    return info["kind"] == "troop" and not info["wincon"] and 0 < hp_of(card) < SUPPORT_HP


def lane(x: float) -> str:
    return "left" if x < MID_X else "right"


def foes_ours(fr):
    return [u for u in fr["units"] if u.get("team") == "enemy" and float(u.get("y", 0)) > RIVER_Y]


def own_tanks(fr):
    return [u for u in fr["units"] if u.get("team") != "enemy" and is_tank(u.get("type")) and float(u.get("hp") or 1) > 0.15]


def choose(ranked: list, net: dict):
    """The option pick() would take, from rank()'s output."""
    if net.get("mass"):
        hold = next((x["score"] for x in ranked if x["play"] is None), -1e9)
        plays = [x for x in ranked if x["play"] is not None]
        if not plays:
            return None
        z = np.array([x["score"] for x in plays])
        if float(z.max() + np.log(np.exp(z - z.max()).sum())) <= hold:
            return None
        return plays[0]["play"]
    return ranked[0]["play"]


def judge(fr, play, kb, out):
    ours = foes_ours(fr)
    if play is None:
        return
    card, x, y, spot = play["card"], float(play["x"]), float(play["y"]), str(play.get("spot") or "")
    info = bf.card_info(card, kb)
    if ours and info["kind"] != "spell":
        near = min(math.hypot(float(u["x"]) - x, float(u["y"]) - y) for u in ours)
        if (spot.startswith("king_") or spot.startswith("behind_left") or spot.startswith("behind_right")) and near > 160:
            out["cycle_push"] += 1
    if info["kind"] == "building":
        out["bld_n"] += 1
        if spot not in BUILDING_SPOTS:
            out["bld_off"] += 1
        if ours and all(lane(float(u["x"])) != lane(x) for u in ours):
            out["bld_wrong"] += 1
    tanks = own_tanks(fr)
    if is_support(card, kb) and tanks:
        same = [u for u in tanks if lane(float(u["x"])) == lane(x)]
        if same:
            out["sup_n"] += 1
            t = max(same, key=lambda u: -float(u["y"]))          # the lead tank (closest to the enemy)
            if y < float(t["y"]) - 15:
                out["sup_ahead"] += 1
            elif y > float(t["y"]) + 15:
                out["sup_behind"] += 1


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--matches", type=int, default=80)
    ap.add_argument("--every", type=int, default=2, help="take every n-th qualifying state")
    ap.add_argument("--policy", default=str(ROOT / "data" / "brain" / "policy.npz"))
    ap.add_argument("--out", default=str(ROOT / "state" / "brain" / "defense_bench.json"))
    ap.add_argument("--defend-margin", type=float, default=None, help="override brain_policy.DEFEND_SIM_MARGIN (0 = off)")
    a = ap.parse_args(argv)
    if a.defend_margin is not None and hasattr(bp, "DEFEND_SIM_MARGIN"):
        bp.DEFEND_SIM_MARGIN = a.defend_margin
    kb = json.loads((ROOT / "cards.json").read_text(encoding="utf-8"))
    c = pickle.load(open(ROOT / "state" / "brain" / "policy_cache.pkl", "rb"))
    path = Path(a.policy)
    net = bp.load(path)
    t = {k: 0 for k in ("push", "push_aff", "answered", "plays", "cycle_push", "bld_n", "bld_off", "bld_wrong", "tank", "sup_n",
                        "sup_ahead", "sup_behind")}
    regret = []
    k = 0
    for m in c["matches"][-a.matches:]:
        mem = {}
        for s in m["states"]:
            fr = bp.frame_of(s)
            ours = foes_ours(fr)
            pv = sum(bf.unit_value(u.get("type"), kb) for u in ours)
            hand = bp._hand(s)
            push = pv >= PUSH_V
            tank = bool(own_tanks(fr)) and any(is_support(h.get("card"), kb) and float(h.get("cost") or 99) <= float(s.get("elixir") or 0)
                                                 for h in hand)
            if not (push or tank):
                # keep the tracker's memory in step with the match
                try:
                    bp.tracked(s, mem)
                except Exception:  # noqa: BLE001
                    pass
                continue
            k += 1
            if k % a.every:
                continue
            try:
                r = bp.rank(s, kb, path, memory=mem)
            except Exception:  # noqa: BLE001
                continue
            row = bp.choose(r, net, s, kb) if hasattr(bp, "choose") else choose(r, net)
            p = row["play"] if isinstance(row, dict) and "play" in row else row
            if p is not None and getattr(bp, "LEARNED_PLACE", False):
                try:
                    moved = bp.place(s, dict(p), kb, mem)
                except Exception:  # noqa: BLE001
                    moved = p
                if moved.get("place") == "learned":
                    # the regret below is about the chosen OPTION; with learned placement it is judged on the moved play instead
                    r = r + [{"play": moved, "score": 0.0, "logit": 0.0, "adv": 0.0, "sim": None}]
                    p = moved
            if push:
                t["push"] += 1
                aff = any(bf.card_info(h.get("card"), kb)["kind"] != "spell" and float(h.get("cost") or 99) <= float(s.get("elixir") or 0)
                          for h in hand)
                if aff:
                    t["push_aff"] += 1
                    t["answered"] += int(p is not None)
                opts = [x["play"] for x in r]
                try:
                    mg = sl.option_margins(s, opts, kb, memory=mem.setdefault("sim_memory", {}))
                except Exception:  # noqa: BLE001
                    mg = None
                if mg:
                    vals = [-99.0 if (x["play"] or {}).get("shadow") else (0.0 if v is None else v) for v, x in zip(mg, r)]
                    ci = next(i for i, x in enumerate(r) if x["play"] is p)
                    t["sim_n"] = t.get("sim_n", 0) + 1
                    regret.append(max(vals) - vals[ci])
            if tank:
                t["tank"] += 1
            if p is not None:
                t["plays"] += 1
                judge(fr, p, kb, t)
    res = {
        "push_moments": t["push"], "answer_pct": round(100.0 * t["answered"] / max(1, t["push_aff"]), 1),
        "regret_mean": round(float(np.mean(regret)), 3) if regret else None,
        "regret_zero_pct": round(100.0 * float(np.mean([v <= 0.05 for v in regret])), 1) if regret else None,
        "cycle_push_per100": round(100.0 * t["cycle_push"] / max(1, t["plays"]), 2),
        "buildings": t["bld_n"], "bld_off_pct": round(100.0 * t["bld_off"] / max(1, t["bld_n"]), 1),
        "bld_wrong_pct": round(100.0 * t["bld_wrong"] / max(1, t["bld_n"]), 1),
        "tank_moments": t["tank"], "support_plays": t["sup_n"],
        "sup_ahead_pct": round(100.0 * t["sup_ahead"] / max(1, t["sup_n"]), 1),
        "sup_behind_pct": round(100.0 * t["sup_behind"] / max(1, t["sup_n"]), 1),
        "plays": t["plays"],
    }
    print(json.dumps(res, indent=1))
    Path(a.out).write_text(json.dumps(res, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
