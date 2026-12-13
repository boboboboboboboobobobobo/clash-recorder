"""Train brain_deck (deck-vs-deck P(win)), evaluate held-out by match, save data/brain/deck.npz, print top decks.

usage: python tools/train_brain_deck.py [--boots 30] [--no-save]
Reads saved matches only (state/matches/{win,loss}). Never touches the game.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import brain_deck as BD  # noqa: E402


def logloss(p, y):
    p = np.clip(p, 1e-6, 1 - 1e-6)
    return float(-np.mean(y * np.log(p) + (1 - y) * np.log(1 - p)))


def auc(p, y):
    pos, neg = p[y == 1], p[y == 0]
    if len(pos) == 0 or len(neg) == 0:
        return float("nan")
    r = np.argsort(np.argsort(np.concatenate([pos, neg]))) + 1.0
    # average ties
    allp = np.concatenate([pos, neg])
    for v in np.unique(allp):
        idx = allp == v
        r[idx] = r[idx].mean()
    return float((r[: len(pos)].sum() - len(pos) * (len(pos) + 1) / 2) / (len(pos) * len(neg)))


def _sig(x):
    return 1 / (1 + np.exp(-x))


def fit_logreg(X, y, l2=1.0, steps=800, lr=0.1):
    """Antisymmetric logistic regression without intercept (rows are A-minus-B features)."""
    w = np.zeros(X.shape[1]); n = len(y)
    m = np.zeros_like(w); s = np.zeros_like(w)
    for t in range(1, steps + 1):
        g = X.T @ (_sig(X @ w) - y) / n + 2 * l2 * w / n
        m = 0.9 * m + 0.1 * g; s = 0.999 * s + 0.001 * g * g
        w -= lr * (m / (1 - 0.9 ** t)) / (np.sqrt(s / (1 - 0.999 ** t)) + 1e-8)
    return w


def card_vec(cards, vocab):
    v = np.zeros(len(vocab))
    for c in cards:
        if c in vocab:
            v[vocab[c]] += 1.0 / len(cards)
    return v


def avg_cost(cards):
    return np.array([np.mean([BD.cost(c) for c in cards]) - 3.8])


def side_rows(matches, f):
    X, y = [], []
    for m in matches:
        d = f(m["ours"]) - f(m["opp"])
        X += [d, -d]; y += [m["result"], 1 - m["result"]]
    return np.array(X), np.array(y)


def evaluate(matches, seeds=(0, 1, 2, 3, 4), frac=0.25, levels=None):
    """model = with the learned level input (levels: our account levels); model_v1 = the pre-level 19 inputs."""
    vocab = {c: i for i, c in enumerate(sorted({c for m in matches for c in m["ours"] + m["opp"]}))}
    res = {k: [] for k in ("model", "model_v1", "card_only", "elixir_only", "constant")}
    for sd in seeds:
        rng = np.random.default_rng(sd)
        idx = rng.permutation(len(matches)); k = int(len(matches) * frac)
        te = [matches[i] for i in idx[:k]]; tr = [matches[i] for i in idx[k:]]
        yt = np.array([m["result"] for m in te])          # our-perspective sample of each held-out match
        A, B, y = BD.pairs(tr, levels)
        P = BD.fit(A, B, y, seed=sd)
        pm = np.array([BD.predict(P, BD.deck_z(m["ours"], levels), BD.deck_z(m["opp"]))[0] for m in te])
        A1, B1, y1 = BD.pairs(tr, None, BD.N_Z_V1)
        P1 = BD.fit(A1, B1, y1, seed=sd)
        pm1 = np.array([BD.predict(P1, BD.deck_z(m["ours"], None, BD.N_Z_V1), BD.deck_z(m["opp"], None, BD.N_Z_V1))[0] for m in te])
        Xc, yc = side_rows(tr, lambda c: card_vec(c, vocab))
        wc = fit_logreg(Xc, yc, l2=5.0)
        pc = _sig(np.array([card_vec(m["ours"], vocab) - card_vec(m["opp"], vocab) for m in te]) @ wc)
        Xe, ye = side_rows(tr, avg_cost)
        we = fit_logreg(Xe, ye, l2=1.0)
        pe = _sig(np.array([avg_cost(m["ours"]) - avg_cost(m["opp"]) for m in te]) @ we)
        p0 = np.full(len(te), np.mean([m["result"] for m in tr]))
        for name, p in (("model", pm), ("model_v1", pm1), ("card_only", pc), ("elixir_only", pe), ("constant", p0)):
            res[name].append((logloss(p, yt), auc(p, yt), float(np.mean((p > 0.5) == (yt > 0.5)))))
    return {k: (float(np.mean([a for a, _, _ in v])), float(np.nanmean([b for _, b, _ in v])), float(np.mean([c for _, _, c in v])))
            for k, v in res.items()}


def cost_range_from(matches):
    avgs = [np.mean([BD.cost(c) for c in d]) for m in matches for d in (m["ours"], m["opp"]) if len(d) >= 5]
    if len(avgs) < 10:
        return (2.8, 4.6)
    return (round(float(np.percentile(avgs, 5)), 2), round(float(np.percentile(avgs, 95)), 2))


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--boots", type=int, default=30)
    ap.add_argument("--no-save", action="store_true")
    ap.add_argument("--out", type=Path, default=BD.MODEL_PATH, help="where to save (default: the live weights)")
    a = ap.parse_args(argv)
    levels = BD.account_levels()

    matches = BD.load_matches()
    print(f"matches with result + known cards on both sides: {len(matches)} "
          f"(wins {int(sum(m['result'] for m in matches))}); opponent cards seen per match: "
          f"mean {np.mean([len(m['opp']) for m in matches]):.2f}")
    ev = evaluate(matches, levels=levels)
    print("held-out by match, 25% x seeds 0-4 (log-loss lower is better, AUC 0.5 = no signal):")
    for k, (ll, au, ac) in ev.items():
        print(f"  {k:12s} log-loss {ll:.4f}  AUC {au:.3f}  acc {ac:.3f}")

    A, B, y = BD.pairs(matches, levels)
    main_p = BD.fit(A, B, y, seed=0)
    rng = np.random.default_rng(123)
    boots = []
    for i in range(a.boots):
        bm = [matches[j] for j in rng.integers(0, len(matches), len(matches))]
        bA, bB, by = BD.pairs(bm, levels)
        boots.append(BD.fit(bA, bB, by, seed=i, steps=800))
    pool = [m["opp"] for m in matches[-BD.POOL_N:]]
    cr = cost_range_from(matches)
    meta = {"n_matches": len(matches), "eval": ev, "pool_n": len(pool), "cost_range": cr,
            "features": list(BD.FEATURE_NAMES) + list(BD.AGG_NAMES)}
    if not a.no_save:
        BD.save_model(a.out, main_p, boots, pool, cr, meta)
        print(f"saved {a.out}")
    else:
        return 0

    brain = BD.DeckBrain(a.out)
    owned = BD.owned_cards(matches)
    print(f"average-cost range (5-95th pct of seen decks): {cr}; owned pool ({len(owned)}): {', '.join(owned)}")
    cur = brain.score(BD.CURRENT_DECK, levels)
    print(f"current deck: win {cur['win']:.3f} [{cur['lo']:.3f}, {cur['hi']:.3f}] (raw {cur['raw_win']:.3f}, "
          f"legal={BD.legal(BD.CURRENT_DECK, *cr)})")
    for i, r in enumerate(brain.search(owned, levels, top=5), 1):
        print(f"#{i} win {r['win']:.3f} [{r['lo']:.3f}, {r['hi']:.3f}] raw {r['raw_win']:.3f}: {', '.join(r['deck'])}")
    w = main_p["w"]
    names = meta["features"]
    print("largest linear weights:", ", ".join(f"{names[i]} {w[i]:+.2f}" for i in np.argsort(-np.abs(w))[:6]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
