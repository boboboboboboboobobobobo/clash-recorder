"""An opponent that plays like the recorded ones: when, which card and where are learned from the recorded matches. Numpy only, offline.

    python tools/human_opponent.py            # trains, prints held-out numbers, writes data/human_opponent.npz

Three parts, all reading the same board features (feats(), mirrored so that our most threatening lane is the left one):
  when   probability that the opponent plays within the next second
  which  a score per card in hand (softmax over the cards not among its last four)
  where  the tile of one of the NEAR most similar recorded plays of that card
Opponent spells are never named in the recordings, so spells keep the scripted rules of selfplay.Bot (ASSUMPTION).
"""
from __future__ import annotations

import glob
import json
import os
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tools")]
import selfplay as sp  # noqa: E402

C, OUT = sp.C, ROOT / "data" / "human_opponent.npz"
RATE = float(os.environ.get("HUMAN_RATE") or 1.6)
LAG, NEAR, SINCE = 1.2, 6, "20261126"      # LAG: the opponent decided about this long before the recorder names the play
_SPEC: dict = {}


def spec(card):
    if card not in _SPEC:
        s = C.card_spec(card, 8) if card and C.known(card) else None
        _SPEC[card] = s if s is not None and s.kind != "spell" else None
    return _SPEC[card]


def card_vec(card) -> np.ndarray:
    s = spec(card)
    if s is None:
        return np.zeros(11, np.float32)
    u = s.units[0][0]
    n = sum(k[1] if isinstance(k, tuple) and len(k) > 1 and isinstance(k[1], int) else 1 for k in s.units)
    return np.array([s.cost / 5, np.log10(max(1, C.total_hp(s))) - 3, np.log10(max(1, C.total_dps(s))) - 2, u.bonly, u.flying, u.hits_air, u.rng / 5,
                     u.splash > 0, s.kind == "building", u.speed, min(n, 10) / 10], np.float32)


def feats(t, el_us, el_them, ours, theirs, last_t, last) -> tuple:
    """(features, mirrored). ours / theirs: [(card or None, col, row, value)]; last = their last play (card, col, row) or None."""
    front = max(ours, key=lambda u: (16.0 - u[2]) + 2 * u[3], default=None)
    key = front if front is not None else (None, last[1], 0, 0) if last is not None else None
    mir = key is not None and key[1] > 8.5
    X = (lambda c: 17.0 - c) if mir else (lambda c: c)
    f = [el_them / 10, (el_them / 10) ** 2, el_them > 9.5, el_us / 10, t / 180, t > 120, min(t - last_t, 15) / 15, min(t - last_t, 4) / 4]
    for us in (ours, theirs):
        for left in (True, False):
            g = [u for u in us if (X(u[1]) <= 8.5) == left]
            v = [sum(u[3] for u in g if lo <= u[2] < hi) for lo, hi in ((-9, 8), (8, 15.5), (15.5, 23), (23, 99))]
            f += [min(x, 12) / 6 for x in v]
            f.append((min((u[2] for u in g), default=31) if us is ours else max((u[2] for u in g), default=0)) / 31)
    f += [0, 0] if front is None else [1, front[2] / 31]
    f += list(card_vec(front[0] if front else None)) + list(card_vec(last[0] if last else None))
    f += [0, 0] if last is None else [X(last[1]) / 17, last[2] / 31]
    return np.array(f, np.float32), mir


# ---- small nets ----------------------------------------------------------------------------------------------------------------------------
def init(n, h, rng):
    s = (n, *h, 1)
    return [(rng.normal(0, np.sqrt(2 / a), (a, b)).astype(np.float32), np.zeros(b, np.float32)) for a, b in zip(s, s[1:])]


def fwd(net, x, keep=False):
    hs = [x]
    for i, (w, b) in enumerate(net):
        x = x @ w + b
        if i < len(net) - 1:
            x = np.maximum(x, 0)
        hs.append(x)
    return (x[:, 0], hs) if keep else x[:, 0]


def fit(x, grad, groups, h=(48,), epochs=12, lr=2e-3, wd=1e-4, batch=512, seed=0):
    """grad(scores, rows) -> d loss / d score. groups = row index arrays kept together (a hand of cards, or single rows)."""
    rng = np.random.default_rng(seed)
    net = init(x.shape[1], h, rng)
    m = [[np.zeros_like(p) for p in l] for l in net]
    v = [[np.zeros_like(p) for p in l] for l in net]
    k = 0
    for ep in range(epochs):
        order = rng.permutation(len(groups))
        for i in range(0, len(order), batch):
            part = [groups[j] for j in order[i:i + batch]]
            rows = np.concatenate(part) if not isinstance(groups, np.ndarray) else np.array(part)
            s, hs = fwd(net, x[rows], True)
            g = (grad(s, rows, part) / len(part)).astype(np.float32)[:, None]
            k += 1
            step = lr * (1 - ep / epochs) ** .5
            for li in range(len(net) - 1, -1, -1):
                w, b = net[li]
                dw, db = hs[li].T @ g + wd * w, g.sum(0)
                if li:
                    g = (g @ w.T) * (hs[li] > 0)
                for pi, (p, d) in enumerate(((w, dw), (b, db))):
                    m[li][pi] = .9 * m[li][pi] + .1 * d
                    v[li][pi] = .999 * v[li][pi] + .001 * d * d
                    p -= (step * (m[li][pi] / (1 - .9 ** k)) / (np.sqrt(v[li][pi] / (1 - .999 ** k)) + 1e-8)).astype(np.float32)
    return net


# ---- recordings ----------------------------------------------------------------------------------------------------------------------------
def unit_rows(units, team):
    out = []
    for u in units:
        if u.get("team") == team and u.get("gx") is not None:
            c, r = sp.T.ref_to_tile(u["gx"], u["gy"])
            s = spec(u.get("type"))
            v = 2.0 if s is None else s.cost / max(1, sum(k[1] if isinstance(k, tuple) and len(k) > 1 and isinstance(k[1], int) else 1 for k in s.units))
            out.append((u.get("type"), c, r, v * max(.2, u.get("hp") or 1.0)))
    return out


def read_match(d: Path) -> dict:
    E = [json.loads(x) for x in open(d / "events.jsonl", encoding="utf-8")]
    U = [json.loads(x) for x in open(d / "units.jsonl", encoding="utf-8")]
    T = [json.loads(x) for x in open(d / "timeline.jsonl", encoding="utf-8")]
    dep = [e for e in E if e["type"] == "enemy_deploy" and not e.get("over_budget") and not e.get("mirror") and e.get("x") is not None]
    if len(U) < 50 or len(dep) < 5:
        return {}
    off = [x["game_t"] - x["t"] for x in T if isinstance(x.get("game_t"), (int, float))]
    off = float(np.median(off)) if off else 0.0
    ut, tt = np.array([u["t"] for u in U]), np.array([x["t"] for x in T])
    cards = [e["card"] for e in dep if e.get("card") and spec(e["card"]) is not None]
    deck = [c for c, _ in sorted({c: cards.count(c) for c in cards}.items(), key=lambda z: -z[1])][:8]

    def at(t):
        u = U[max(0, int(np.searchsorted(ut, t)) - 1)]["units"]
        e = T[max(0, int(np.searchsorted(tt, t)) - 1)].get("elixir")
        past = [p for p in dep if p["t"] - LAG < t - 1e-6]
        el, last = 5.0 + min(5.0, max(0.0, off) / 2.8), 0.0
        for p in past:
            el = min(10.0, el + (p["t"] - LAG - last) / (1.4 if last + off > 120 else 2.8))
            el, last = max(0.0, el - (p.get("assumed_cost") or 3.5)), p["t"] - LAG
        el = min(10.0, el + (t - last) / (1.4 if t + off > 120 else 2.8))
        lp = None
        if past:
            c, r = sp.T.ref_to_tile(past[-1]["x"], past[-1]["y"])
            lp = (past[-1].get("card"), c, r + 1.0)
        return feats(t + off, e if isinstance(e, (int, float)) else 5.0, el, unit_rows(u, "friendly"), unit_rows(u, "enemy"),
                     past[-1]["t"] - LAG + off if past else off - 5, lp)[0:2] + (past,)

    out = {"hx": [], "hy": [], "px": [], "pc": [], "pxy": [], "pdeck": [], "precent": []}
    times = np.array([p["t"] - LAG for p in dep])
    for t in np.arange(2.0, ut[-1] - 1.5, 1.0):
        out["hx"].append(at(t)[0])
        out["hy"].append(float(((times > t) & (times <= t + 1.0)).any()))
    for p in dep:
        if p.get("card") in deck and p["t"] > 2:
            f, mir, past = at(p["t"] - LAG)
            c, r = sp.T.ref_to_tile(p["x"], p["y"])
            c, r = min(17, max(0, c)), min(15, max(0, r + 1.0))       # the badge hangs about a tile above the feet
            out["px"].append(f)
            out["pc"].append(p["card"])
            out["pxy"].append((17 - c if mir else c, r))
            out["pdeck"].append(deck)
            out["precent"].append([q.get("card") for q in past[-4:]])
    return out


def hands(M, names):
    """Rows (board features + card features + one-hot) for every card the opponent could have held, grouped by play."""
    X, G, Y, n = [], [], [], 0
    for m in M:
        for f, c, deck, recent in zip(m["px"], m["pc"], m["pdeck"], m["precent"]):
            cs = [k for k in deck if k not in recent or k == c]
            if len(cs) < 2:
                continue
            X += [row(f, k, names) for k in cs]
            Y += [k == c for k in cs]
            G.append(np.arange(n, n + len(cs)))
            n += len(cs)
    return np.array(X, np.float32), np.array(Y), G


def row(f, card, names):
    o = np.zeros(len(names), np.float32)
    if card in names:
        o[names.index(card)] = 1
    s = spec(card)
    return np.concatenate([f, card_vec(card), o, [(s.cost if s else 3.5) / 10 - f[0]]])


def train(M, names, seed=0):
    hx, hy = np.concatenate([m["hx"] for m in M]), np.concatenate([m["hy"] for m in M])
    mu, sd = hx.mean(0), hx.std(0) + .05
    when = fit((hx - mu) / sd, lambda s, r, g: 1 / (1 + np.exp(-s)) - hy[r], np.arange(len(hx)), seed=seed)
    x, y, G = hands(M, names)
    x[:, :len(mu)] = (x[:, :len(mu)] - mu) / sd

    def soft(s, rows, part):
        out, i = np.empty_like(s), 0
        for g in part:
            e = np.exp(s[i:i + len(g)] - s[i:i + len(g)].max())
            out[i:i + len(g)] = e / e.sum()
            i += len(g)
        return out - y[rows]
    which = fit(x, soft, G, batch=128, wd=1e-3, seed=seed)
    return {"mu": mu, "sd": sd, "when": when, "which": which}


# ---- the opponent --------------------------------------------------------------------------------------------------------------------------
_NET: dict = {}


def load():
    if not _NET:
        with np.load(OUT, allow_pickle=False) as f:
            d = {k: f[k] for k in f.files}
        for p in ("when", "which"):
            _NET[p] = [(d[f"{p}_w{i}"], d[f"{p}_b{i}"]) for i in range(2)]
        _NET.update({k: d[k] for k in ("mu", "sd", "px", "pxy")}, names=[str(x) for x in d["names"]])
        pc = d["pc"]
        _NET["rows"] = {str(c): np.flatnonzero(pc == c) for c in np.unique(pc)}
    return _NET


class _Spells:
    """The spells of a hand, for the scripted bot's spell rules."""
    def __init__(self, hand):
        self.hand = [c for c in hand.hand if C.is_spell(c)]


class HumanBot(sp.Bot):
    def __init__(self, arch, rng, level, punish=False):
        super().__init__(arch, rng, level, punish)
        self.last, self.last_t, self.recent = None, -5.0, []

    def decide(self, a, hand):
        n = load()
        if any(C.is_spell(c) for c in hand.hand):
            d = super().decide(a, _Spells(hand))
            if d is not None:
                return d
        el = a.elixir[1]
        cards = [c for c in hand.hand if not C.is_spell(c) and spec(c) is not None and C.card_spec(c, self.level).cost <= el + 1e-6]
        if not cards:
            return None
        rows = lambda team: [(e.card, e.x, e.y, e.value * sum(h / max(1.0, e.body_hp) for h in e.hps)) for e in a.units(team)]  # noqa: E731
        f, mir = feats(a.t, a.elixir[0], el, rows(0), rows(1), self.last_t, self.last)
        z = (f - n["mu"]) / n["sd"]
        p = 1 / (1 + np.exp(-fwd(n["when"], z[None].clip(-6, 6))[0]))
        if self.rng.random() > 1 - (1 - p) ** (sp.DECISION_S * RATE) and el < 9.9:
            return None
        x = np.array([row(f, c, n["names"]) for c in cards], np.float32)
        x[:, :len(z)] = z.clip(-6, 6)
        s = fwd(n["which"], x)
        w = np.exp(s - s.max())
        c = self.rng.choices(cards, w.tolist())[0]
        r = n["rows"].get(c)
        if r is None or len(r) < NEAR:
            like = min((k for k in n["rows"] if len(n["rows"][k]) >= 40), key=lambda k: float(np.abs(card_vec(k) - card_vec(c)).sum()))
            r = n["rows"][like]
        d2 = ((n["px"][r] - z) ** 2).sum(1)
        j = r[self.rng.choice(np.argsort(d2)[:NEAR].tolist())]
        cx, cy = (float(v) for v in n["pxy"][j])
        cx = 17 - cx if mir else cx
        cy = min(14.0, cy)
        self.last, self.last_t = (c, cx, cy), a.t
        return c, cx, cy


if __name__ == "__main__":
    from multiprocessing import Pool
    ds = [Path(p).parent for p in sorted(glob.glob(str(ROOT / "state/matches/*/*_m*/units.jsonl"))) if Path(p).parts[-2][:8] >= SINCE]
    with Pool(8) as pool:
        M = [m for m in pool.map(read_match, ds, chunksize=8) if m and m["px"]]
    cnt: dict = {}
    for m in M:
        for c in m["pc"]:
            cnt[c] = cnt.get(c, 0) + 1
    names = sorted(c for c, k in cnt.items() if k >= 30)
    print("matches", len(M), "seconds", sum(len(m["hy"]) for m in M), "named plays", sum(cnt.values()), "cards", len(cnt), flush=True)
    te, tr = M[::5], [m for i, m in enumerate(M) if i % 5]
    n = train(tr, names)
    hx, hy = np.concatenate([m["hx"] for m in te]), np.concatenate([m["hy"] for m in te])
    p = 1 / (1 + np.exp(-fwd(n["when"], (hx - n["mu"]) / n["sd"])))
    ll = lambda p: -np.mean(hy * np.log(p) + (1 - hy) * np.log(1 - p))  # noqa: E731
    print("when: held-out loss %.4f, constant rate %.4f | rate %.3f predicted %.3f" % (ll(p), ll(np.full(len(hy), hy.mean())), hy.mean(), p.mean()))
    x, y, G = hands(te, names)
    x[:, :len(n["mu"])] = (x[:, :len(n["mu"])] - n["mu"]) / n["sd"]
    s = fwd(n["which"], x)
    print("which: held-out top pick right %.1f %%, by chance %.1f %%" % (100 * np.mean([y[g][np.argmax(s[g])] for g in G]), 100 * np.mean([1 / len(g) for g in G])))
    n = train(M, names)
    px = (np.concatenate([m["px"] for m in M]) - n["mu"]) / n["sd"]
    np.savez_compressed(OUT, mu=n["mu"], sd=n["sd"], names=np.array(names), px=px.astype(np.float32), pxy=np.concatenate([m["pxy"] for m in M]).astype(np.float32),
                        pc=np.array([c for m in M for c in m["pc"]]), **{f"{k}_{v}{i}": l[j] for k in ("when", "which") for i, l in enumerate(n[k]) for j, v in enumerate("wb")})
    print("wrote", OUT)
