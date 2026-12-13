"""Train brain_rerank's weights from self-play outcome logs (tools/selfplay.py engine hybx, the 'decisions' of each match).

    python tools/train_rerank.py state/rl/round1.jsonl [more.jsonl ...] [--l2 3.0] [--out data/brain/rerank.json] [--scale 1.0]

Ridge regression of each executed play's reward (tower damage difference in the 20 s after it + 0.5 x match result) on phi(state, play).
Only differences of w . phi between candidates of one decision matter, so the constant feature absorbs the baseline. Reports a 5-fold
(by match) R^2 so an empty signal is visible."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT)]
import brain_rerank as BR  # noqa: E402


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("logs", nargs="+")
    ap.add_argument("--l2", type=float, default=3.0)
    ap.add_argument("--scale", type=float, default=1.0)
    ap.add_argument("--out", default=str(BR.WEIGHTS))
    a = ap.parse_args(argv)
    X, Y, G = [], [], []
    for f in a.logs:
        for g, line in enumerate(open(f, encoding="utf-8")):
            d = json.loads(line)
            for q in d.get("decisions") or []:
                X.append(q["phi"]); Y.append(q["r"]); G.append(hash((f, g)) % 5)
    X, Y, G = np.array(X, np.float64), np.array(Y, np.float64), np.array(G)
    print("plays", len(Y), "matches ~", len(set(zip(G, Y.round(0)))) if len(Y) else 0, "reward mean %.3f sd %.3f" % (Y.mean(), Y.std()))

    BIAS = 39

    def fit(Xt, Yt):
        A = Xt.T @ Xt + a.l2 * np.eye(Xt.shape[1])
        A[BIAS, BIAS] -= a.l2
        return np.linalg.solve(A, Xt.T @ Yt)
    r2 = []
    for k in range(5):
        tr, te = G != k, G == k
        w = fit(X[tr], Y[tr])
        p = X[te] @ w
        r2.append(1 - ((Y[te] - p) ** 2).sum() / ((Y[te] - Y[tr].mean()) ** 2).sum())
    w = fit(X, Y)
    print("5-fold R^2 %.4f (%s)" % (np.mean(r2), " ".join("%.3f" % x for x in r2)))
    names = ["%s@%s" % (c, z) for c in BR.DECK for z in ("back", "front", "bridge", "enemy")] + \
            ["spell_hits", "threat", "answers_threat", "away_from_threat", "elixir_after", "lane_tower_hp", "time", "bias"] + \
            ["%s*near" % c for c in BR.DECK] + ["%s*threat" % c for c in BR.DECK] + ["%s*swarm" % c for c in BR.DECK] + \
            ["threat@%s" % z for z in ("back", "front", "bridge", "enemy")] + ["opp_elixir", "elixir_lead", "swarm_on_our_half"]
    if len(names) != X.shape[1]:
        names = ["f%d" % i for i in range(X.shape[1])]
    bias = names.index("bias") if "bias" in names else X.shape[1] - 1
    order = [i for i in np.argsort(-np.abs(w)) if i != bias][:14]
    print("biggest:", ", ".join("%s %+.3f" % (names[i], w[i]) for i in order))
    Path(a.out).write_text(json.dumps({"w": [round(float(x), 5) for x in w], "scale": a.scale, "names": names, "plays": len(Y),
                                       "r2": round(float(np.mean(r2)), 4), "logs": a.logs}, indent=1), encoding="utf-8")
    print("wrote", a.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
