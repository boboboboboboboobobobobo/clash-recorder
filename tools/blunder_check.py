"""Blunder benchmark (2026-12-09, after the live trial): counts the mistakes seen live, per 100 plays, for the rules, the logged actual
plays and the learned policy, on archived match states.

  spell_waste   spell whose radius kills under 1 elixir of enemy value and touches under half its cost
  retreat       troop / building dropped at a king_ / behind_ spot while enemies are on our half and none within 160 px of it
  wrong_side    building dropped in the lane with no enemy while enemies are on our half in the other lane
  ignore_push   a play on the far half (bridge / enemy side) while enemies on our half are worth >= 4 elixir

    python tools/blunder_check.py [--matches 120] [--policy data/brain/policy.npz]
"""
from __future__ import annotations

import argparse
import json
import pickle
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tools")]

import brain_feats as bf  # noqa: E402

RIVER_Y = 430.0       # reference px: our half is y > RIVER_Y
KINDS = ("spell_waste", "retreat", "wrong_side", "ignore_push")
HOLD_PUSH_V = 4.0     # no_answer: holding while enemies on our half are worth this much elixir


def _foes_ours(fr):
    return [u for u in fr["units"] if u.get("team") == "enemy" and float(u.get("y", 0)) > RIVER_Y]


def _val(u, kb):
    try:
        return float(bf.unit_value(u.get("type"), kb))
    except Exception:  # noqa: BLE001
        return 1.0


def judge(fr, play, kb):
    """Set of blunder kinds for one play {"card","x","y","spot"} on frame fr."""
    out = set()
    card = play.get("card")
    info = bf.card_info(card, kb) if card else {"kind": "troop", "cost": 3}
    x, y, spot = float(play["x"]), float(play["y"]), str(play.get("spot") or "")
    ours = _foes_ours(fr)
    if info["kind"] == "spell":
        act = bf.action_vec(bf.board(fr, kb), dict(play, cost=info["cost"]), kb)
        killed = float(act[36]) * 5.0
        r = float(info.get("radius") or 2.5) * 30 + 20
        touched = sum(_val(u, kb) for u in fr["units"] if u.get("team") == "enemy"
                      and ((float(u["x"]) - x) ** 2 + (float(u["y"]) - y) ** 2) ** 0.5 <= r)
        if killed < 1.0 and touched < 0.5 * float(info["cost"] or 3):
            out.add("spell_waste")
        return out
    if ours:
        near = min(((float(u["x"]) - x) ** 2 + (float(u["y"]) - y) ** 2) ** 0.5 for u in ours)
        if (spot.startswith("king_") or spot.startswith("behind_")) and near > 160:
            out.add("retreat")
        if info["kind"] == "building":
            mid = 290.7
            if all((float(u["x"]) < mid) != (x < mid) for u in ours):
                out.add("wrong_side")
        if y < RIVER_Y + 10 and sum(_val(u, kb) for u in ours) >= 4.0:
            out.add("ignore_push")
    return out


def judge_hold(fr, kb, elixir, hand_costs) -> bool:
    """no_answer: HOLD while enemies on our half (>= HOLD_PUSH_V elixir, one within 200 px of our side's tower line) and a non-spell card is
    affordable."""
    ours = _foes_ours(fr)
    if not ours or sum(_val(u, kb) for u in ours) < HOLD_PUSH_V:
        return False
    if not any(float(u.get("y", 0)) > 520 for u in ours):
        return False
    return any(c is not None and c <= float(elixir or 0) for c in hand_costs)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--matches", type=int, default=120)
    ap.add_argument("--policy", default=str(ROOT / "data" / "brain" / "policy.npz"))
    ap.add_argument("--no-policy", action="store_true")
    a = ap.parse_args(argv)
    kb = json.loads((ROOT / "cards.json").read_text(encoding="utf-8"))
    c = pickle.load(open(ROOT / "state" / "brain" / "policy_cache.pkl", "rb"))
    import brain_options as bo
    import brain_policy as bp
    tally = {k: {"plays": 0, **{b: 0 for b in KINDS}} for k in ("rules", "policy")}
    noans = {"rules": [0, 0], "policy": [0, 0]}
    for m in c["matches"][-a.matches:]:
        mem = {}
        for s, r in zip(m["states"], m["rules"]):
            fr = bp.frame_of(s)
            costs = [h.get("cost") for h in bp._hand(s) if bf.card_info(h.get("name") or h.get("card"), kb)["kind"] != "spell"]
            push = judge_hold(fr, kb, s.get("elixir"), costs)
            if push:
                noans["rules"][1] += 1
                noans["rules"][0] += int(r.get("a") != "play")
            if r.get("a") == "play" and r.get("x") is not None:
                spot = None
                for o in bo.options_frame(fr, kb, bp._hand(s)):
                    if o and o.get("card") == r.get("c") and abs(o["x"] - r["x"]) < 25 and abs(o["y"] - r["y"]) < 25:
                        spot = o.get("spot")
                        break
                t = tally["rules"]
                t["plays"] += 1
                for b in judge(fr, {"card": r.get("c"), "x": r["x"], "y": r["y"], "spot": spot}, kb):
                    t[b] += 1
            if not a.no_policy:
                try:
                    p = bp.pick(s, kb, Path(a.policy), memory=mem)
                except Exception:  # noqa: BLE001
                    p = None
                if push:
                    noans["policy"][1] += 1
                    noans["policy"][0] += int(not p)
                if p:
                    t = tally["policy"]
                    t["plays"] += 1
                    for b in judge(fr, p, kb):
                        t[b] += 1
    res = {}
    for k, t in tally.items():
        n = max(t["plays"], 1)
        res[k] = {"plays": t["plays"], **{b: round(100.0 * t[b] / n, 1) for b in KINDS}}
        res[k]["total"] = round(sum(res[k][b] for b in KINDS), 1)
        print("%-7s plays %5d  " % (k, t["plays"]) + "  ".join("%s %5.1f" % (b, res[k][b]) for b in KINDS) + "  TOTAL %.1f per 100" % res[k]["total"])
    for k, (h, n) in noans.items():
        if n:
            print("%-7s no_answer: holds %.1f%% of %d moments with a push at our towers and a troop affordable" % (k, 100.0 * h / n, n))
            res[k]["no_answer"] = round(100.0 * h / n, 1)
    (ROOT / "state" / "brain" / "blunders.json").write_text(json.dumps(res, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
