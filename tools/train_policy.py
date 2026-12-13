"""Train brain_policy in two stages and evaluate it held out by match (seeds 0-2). Saved data only; nothing touches the game.

    python tools/policy_cache.py          # once: replayed decision states + the rules' decision on each (state/brain/policy_cache.pkl)
    python tools/train_policy.py [--step 2] [--seeds 0,1,2] [--final]

Stage 1, imitation: a listwise softmax net over the options of brain_options (HOLD included) learns to reproduce advise.advise on the
replayed archive states (tools/eval_bot.py states, every --step s). Stage 2, outcome: an outcome net Q(board, play) -> net tower damage
12 / 20 s is trained on the logged plays (state/brain/rows.jsonl.gz, newest run x3); the policy is fine-tuned on the logged decisions with
advantage weights exp(A / tau), A = real net damage (12-20 s) - board-only expectation + match-result term, newest run x3; the final score is
logit + beta * Q-advantage over holding + hold_bias on HOLD, beta / hold_bias chosen on validation matches (inside the training split).
Held-out (test matches, 20 % per seed): top-1 agreement with the rules, explore-pair accuracy, AWR fit. Writes data/brain/policy_s<seed>.npz
(with its test match names, for tools/eval_policy.py) and, with --final, data/brain/policy.npz trained on every match.
"""
from __future__ import annotations

import argparse
import json
import math
import multiprocessing as mp
import pickle
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

import brain_data as bd  # noqa: E402
import brain_feats as bf  # noqa: E402
import brain_options as bo  # noqa: E402
import brain_policy as bp  # noqa: E402
import train_brain as tb  # noqa: E402

KB = json.loads((ROOT / "cards.json").read_text(encoding="utf-8"))
CACHE = ROOT / "state" / "brain" / "policy_cache.pkl"
NEWEST = "20261206-223349"
NEWEST_W = 3.0
POLICY_HIDDEN = (128, 64)
Q_HIDDEN = tb.HIDDEN
AGREE_SLACK = 0.03          # beta may cost at most 3 points of validation agreement with the rules
Q_EPOCHS = 40                # outcome net epochs (80 overfit on 2026-12-08: held-out corr under the board-only net)
NEXT_W = 3                  # --pure2 target: the next card really played within this many 1 s states (else HOLD)
DEF_W = 1                   # --pure2 defence (2026-12-09): matchup table (eval_bot.build_evidence, TRAINING matches only) flags answers worse
                            # than no answer and retargets pushes to the best measured answer in hand
HOLD_FLAG = False           # flag unanswered-push holds too (tried 2026-12-09: defence unchanged, more ignore_push)
BAD_W = 10.0                 # --pure2: unlikelihood weight on options tools/blunder_check.py flags (2026-12-09, after the live trial)
LEAK_W2 = 0.15              # --pure2 reward: thousands of hp per elixir leaked in the next 6 s
BETA_FIX = None             # --beta: fixed weight of the outcome net's advantage in the decision (None = chosen on validation)
PLAY_RATE = 0.0             # --play-rate: target play share per decision second for the hold bias (0 = the archive's real rate)
MASS = False                # set by --mass: decide play / hold on the total play probability
PURE_BETA_MAX = 2.0         # --pure: the AWR score is built from the same outcomes Q predicts, so it always prefers a bigger beta
LEAK_W = 0.08              # --pure reward: thousands of hp per elixir wasted at the cap in the next 6 s (1 elixir ~ 80 hp of tower)
WIN_A = 0.1                # match result term of the advantage: +-100 hp
SIM_COL = 1                 # 2026-12-09: the simulated margin over HOLD of each option (tools/sim_label.py) is an input column (last)
SIM_W = 0.0                 # ... and a direct term of the decision score (z += SIM_W * margin); --sim-w
SIM_T = 0.0                 # ... and the teacher: the played card's spot is picked by Q + SIM_T * margin; --sim-t
SIM_BAD = 0.0               # --sim-bad: options the simulator scores this many elixir under HOLD are flagged (unlikelihood, like blunders)
SIM_DEF = 0.0               # --sim-def: a HOLD target where the simulator's best play beats HOLD by this much becomes that play
SIM_LABELS = ROOT / "state" / "brain" / "sim_labels.pkl"
OUT_DIR = ROOT / "data" / "brain"
RES = ROOT / "state" / "brain" / "policy_eval.json"


# ---------------------------------------------------------------------------------------------------------------------------- features
def rule_target(opts: list, d: dict):
    if d.get("a") == "play" and d.get("c") and d.get("x") is not None:
        return bo.nearest_option(opts, {"card": d["c"], "x": d["x"], "y": d["y"]})
    return 0


def _cache_match(job):
    name, states, rules, n12, n20, win, step, actual = job
    out = []
    tr = bp.Tracker()
    for k in range(len(states)):
        st = states[k]
        tr.update(st)
        if k % step:
            continue
        mem = tr.snapshot(st)
        frame = bf.frame_from_state(st)
        opts = bo.options_frame(frame, KB, bp._hand(st))
        tgt = rule_target(opts, rules[k])
        nxt = None
        if actual and actual[k] != "?":
            nxt = "HOLD"
            for j in range(k, min(len(states), k + NEXT_W)):
                if actual[j] not in ("HOLD", "?"):
                    nxt = actual[j]
                    break
        leak = 0.0
        if k + 6 < len(states) and isinstance(st.get("elixir"), (int, float)) and isinstance(states[k + 6].get("elixir"), (int, float)):
            gt = float(st.get("game_t") or st.get("t") or 0.0)
            rate = 1.0 / 2.8 if gt < 120 else 2.0 / 2.8 if gt < 240 else 3.0 / 2.8
            spent = sum(float(((KB.get("cards") or {}).get(actual[j]) or {}).get("cost") or 0.0)
                        for j in range(k, k + 6) if actual and actual[j] not in ("HOLD", "?"))
            leak = max(0.0, float(st["elixir"]) + 6.0 * rate - spent - float(states[k + 6]["elixir"]))
        X = bp.option_matrix(frame, opts, KB, mem=mem)
        try:
            import blunder_check as _bc
            costs = [o.get("cost") for o in opts if o is not None and (bf.card_info(o.get("card"), KB)["kind"] != "spell")]
            bl = [(int(_bc.judge_hold(frame, KB, st.get("elixir"), costs)) if HOLD_FLAG else 0) if o is None else int(bool(_bc.judge(frame, o, KB)))
                  for o in opts]
        except Exception:  # noqa: BLE001
            bl = [0] * len(opts)
        out.append({"name": name, "k": k, "X": X, "t": tgt, "rule_play": rules[k].get("a") == "play" and bool(rules[k].get("c")),
                    "n12": n12[k], "n20": n20[k], "win": win,
                    "real_play": None if not actual or actual[k] == "?" else actual[k] != "HOLD",
                    "actual": None if not actual else actual[k], "next": nxt, "leak": leak, "bl": bl, "tt": st.get("t"), "xs": [None if o is None else o.get("x") for o in opts], "cards": [None if o is None else o.get("card") for o in opts]})
    return out


def _leak(el: dict, t: float) -> float:
    """Elixir wasted at the cap in the 6 s after a decision: what we had + what the clock gave - what we spent - what is left."""
    e0, e6, sp = el.get("ours0"), el.get("ours6"), el.get("spent_ours6")
    if not all(isinstance(v, (int, float)) for v in (e0, e6, sp)):
        return 0.0
    rate = 1.0 / 2.8 if t < 120 else 2.0 / 2.8 if t < 240 else 3.0 / 2.8
    return float(max(0.0, e0 + 6.0 * rate - sp - e6))


def _row_job(r):
    """A logged decision row: option matrix + index of the option played (+ the explore pair's original), Q features of the real play."""
    frame, play = r["frame"], r["play"]
    opts = bo.options_frame(frame, KB)
    out = {"name": r["name"], "kind": r["kind"], "win": r["win"], "named": r.get("named", True),
           "xq": bf.features(frame, play, KB).astype(np.float32), "xb": None}
    y = []
    for h in (12, 20):
        if any(r["lab"]["dmg"][tw][bd.HORIZONS.index(h)] is None for tw in bd.TOWERS):
            y.append(np.nan)
        else:
            a, b = bd.label_vec(r["lab"], h)
            y.append(a - b)
    out["y"] = y
    out["leak"] = _leak(r["lab"].get("el") or {}, bf._f(frame.get("t"), 0.0))
    if r["kind"] in (0, 1, 2):
        mem = {"ages": {}, "since_play": min(30.0, bf._f(frame.get("since_ours"), 30.0)), "el5": None, "opp_el": frame.get("opp_elixir"),
               "since_dep": min(30.0, bf._f(frame.get("since_theirs"), 30.0)), "played": 0, "push_lane": None,
               "gt": bf._f(frame.get("t"), 0.0), "elixir": frame.get("elixir")}       # logged rows: no hand history (card ages unknown)
        out["X"] = bp.option_matrix(frame, opts, KB, mem=mem)
        out["t"] = bo.nearest_option(opts, play)
        if r["kind"] == 2 and r.get("orig"):
            pe = [play, r["orig"]]
            out["XP"] = bp.option_matrix(frame, pe, KB)
            out["XPq"] = np.stack([bf.features(frame, p, KB) for p in pe]).astype(np.float32)
    return out


# ------------------------------------------------------------------------------------------------------------------------- listwise net
def train_listwise(Xn, groups: list, targets: np.ndarray, gw: np.ndarray, seed: int, epochs: int, net=None, lr0: float = tb.LR,
                   per_batch: int = 128, bad: list = None) -> list:
    """Softmax over each group (index array into Xn) with a one-hot target (index inside the group) and a per-group weight."""
    rng = np.random.default_rng(seed)
    net = net or tb.init(Xn.shape[1], rng, 1)
    opt = tb.Adam(net)
    for ep in range(epochs):
        lr = lr0 * (0.5 ** (ep // 10))
        for chunk in np.array_split(rng.permutation(len(groups)), max(1, len(groups) // per_batch)):
            gl = [groups[c] for c in chunk]
            idx = np.concatenate(gl)
            lens = np.array([len(g) for g in gl])
            starts = np.concatenate([[0], np.cumsum(lens)[:-1]])
            out, acts = tb.forward(net, Xn[idx])
            s = out[:, 0]
            gid = np.repeat(np.arange(len(gl)), lens)
            mx = np.maximum.reduceat(s, starts)
            e = np.exp(s - mx[gid])
            p = e / np.add.reduceat(e, starts)[gid]
            onehot = np.zeros_like(p)
            onehot[starts + targets[chunk]] = 1.0
            g = np.zeros_like(out)
            g[:, 0] = (p - onehot) * gw[chunk][gid]
            if bad is not None and BAD_W > 0:
                # unlikelihood: minimise BAD_W * P(blunder options); d/ds_i = p_i * (bad_i - P_bad)
                bm = np.concatenate([bad[c] for c in chunk]).astype(np.float64)
                pb = np.add.reduceat(p * bm, starts)[gid]
                g[:, 0] += BAD_W * p * (bm - pb) * gw[chunk][gid]
            opt.apply(net, acts, g / max(gw[chunk].sum(), 1e-6), lr)
    return net


def group_scores(net, Xn, groups):
    s = tb.forward(net, Xn)[0][:, 0]
    return [s[g] for g in groups]


# -------------------------------------------------------------------------------------------------------------------------------- main
def split(names: list, seed: int, frac: float = 0.2) -> set:
    u = sorted(set(names))
    p = np.random.default_rng(seed).permutation(len(u))
    return {u[i] for i in p[: int(len(u) * frac)]}


def wilson(k, n, z=1.96):
    if n == 0:
        return (float("nan"), float("nan"))
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (round(c - h, 3), round(c + h, 3))


class Data:
    pass


def build(step: int, procs: int) -> Data:
    t0 = time.time()
    with open(CACHE, "rb") as f:
        cache = pickle.load(f)
    jobs = [(m["name"], m["states"], m["rules"], m["net12"], m["net20"], m["win"], step, m.get("actual")) for m in cache["matches"]]
    rows = [r for r in bd.iter_rows() if r["kind"] in (0, 1, 2) or (r["kind"] == 3 and r.get("named"))]
    with mp.Pool(procs) as pool:
        cg = [g for gs in pool.imap(_cache_match, jobs, chunksize=2) for g in gs]
        print("cache groups %d (%.0f s)" % (len(cg), time.time() - t0), flush=True)
        lr = pool.map(_row_job, rows, chunksize=64)
    print("logged rows %d (%.0f s)" % (len(lr), time.time() - t0), flush=True)
    sl = pickle.load(open(SIM_LABELS, "rb")) if SIM_LABELS.exists() else {}
    n_sim = 0
    for g in cg:
        m = (sl.get(g["name"]) or {}).get(g["k"])
        if m is not None and len(m) == len(g["X"]):
            g["sim"] = np.array([0.0 if v is None else v for v in m], np.float32)
            n_sim += 1
        else:
            g["sim"] = np.zeros(len(g["X"]), np.float32)
    print("sim labels on %d / %d groups" % (n_sim, len(cg)), flush=True)
    D = Data()
    D.cg, D.lr = cg, lr
    D.ctx = {}
    for e in cache.get("ctx") or []:
        m = e[0] if isinstance(e, tuple) else e
        D.ctx[m.name] = m
    return D


def pack(groups_X: list):
    lens = [len(x) for x in groups_X]
    X = np.concatenate(groups_X).astype(np.float32)
    starts = np.concatenate([[0], np.cumsum(lens)[:-1]]).astype(int)
    return X, [np.arange(s, s + n) for s, n in zip(starts, lens)]


def run(D: Data, test: set, seed: int, epochs: int, val_frac: float = 0.15, pure: bool = False, pure2: bool = False) -> dict:
    t0 = time.time()
    tr_names = sorted({g["name"] for g in D.cg} | {r["name"] for r in D.lr}) if not test else None
    allnames = sorted({g["name"] for g in D.cg} | {r["name"] for r in D.lr})
    train_names = [n for n in allnames if n not in test]
    val = split(train_names, 100 + seed, val_frac)
    fit_names = set(train_names) - val
    # ---- imitation data
    C = [g for g in D.cg if g["t"] is not None and len(g["X"]) > 1]
    Xc, Gc = pack([np.concatenate([g["X"], g["sim"][:, None]], axis=1) if SIM_COL else g["X"] for g in C])
    SC = [C[i]["sim"] for i in range(len(C))]
    Tc = np.array([g["t"] for g in C])
    cname = np.array([g["name"] for g in C])
    fit_c = np.isin(cname, list(fit_names))
    mu = Xc[np.concatenate([Gc[i] for i in np.where(fit_c)[0]])].mean(0)
    sd = Xc.std(0) + 1e-3
    Xcn = (Xc - mu) / sd
    # ---- outcome net Q on the logged plays (fit names only)
    L = D.lr
    yq = np.array([np.nanmean(r["y"]) if not all(np.isnan(r["y"])) else np.nan for r in L])
    Yq = np.array([r["y"] for r in L], np.float32)
    Yq = np.where(np.isnan(Yq), yq[:, None], Yq)
    lname = np.array([r["name"] for r in L])
    Xq = np.stack([r["xq"] for r in L])
    Wq = np.array([np.nan if r["win"] is None else r["win"] for r in L], np.float32)
    swq = np.where(np.char.startswith(lname.astype(str), NEWEST), NEWEST_W, 1.0)
    okq = ~np.isnan(yq)
    fq = okq & np.isin(lname, list(fit_names))
    qmu, qsd = Xq[fq].mean(0), Xq[fq].std(0) + 1e-3
    Xqn = (Xq - qmu) / qsd
    qnet = tb.train(Xqn[fq], Yq[fq], Wq[fq], seed, Q_EPOCHS, sw=swq[fq])
    Xbn = Xqn.copy()
    Xbn[:, bf.N_STATE:] = 0.0
    vnet = tb.train(Xbn[fq], Yq[fq], Wq[fq], seed + 50, 40, sw=swq[fq])
    V = tb.forward(vnet, Xbn)[0][:, :2].mean(1)
    Qp = tb.forward(qnet, Xqn)[0][:, :2].mean(1)
    te_q = okq & np.isin(lname, list(test))
    q_corr = tb.corr(Qp[te_q], yq[te_q]) if te_q.any() else None
    v_corr = tb.corr(V[te_q], yq[te_q]) if te_q.any() else None
    print("  seed %d: outcome net held-out corr %.3f (board-only %.3f) (%.0f s)" % (seed, q_corr or 0, v_corr or 0, time.time() - t0), flush=True)
    # ---- stage 1: imitation
    fi = np.where(fit_c)[0]
    tb.HIDDEN = POLICY_HIDDEN
    if not (pure or pure2):
        inet = train_listwise(Xcn, [Gc[i] for i in fi], Tc[fi], np.ones(len(fi)), seed, epochs)
        print("  imitation trained (%.0f s)" % (time.time() - t0), flush=True)
    # ---- stage 2: advantage-weighted fine-tune on the logged decisions
    A_idx = [i for i, r in enumerate(L) if r["kind"] in (0, 1, 2) and r.get("t") is not None and len(r["X"]) > 1 and okq[i]]
    A = np.array([yq[i] - V[i] + WIN_A * (0.0 if L[i]["win"] is None else 2 * L[i]["win"] - 1)
                  - (LEAK_W * L[i].get("leak", 0.0) if pure else 0.0) for i in A_idx])
    tau = float(np.std(A)) or 1.0
    wA = np.clip(np.exp(A / tau), 0.1, 5.0) * np.where(np.char.startswith(lname[A_idx].astype(str), NEWEST), NEWEST_W, 1.0)
    Xa, Ga = pack([np.concatenate([L[i]["X"], np.zeros((len(L[i]["X"]), 1), np.float32)], axis=1) if SIM_COL else L[i]["X"] for i in A_idx])
    Xan = (Xa - mu) / sd
    Ta = np.array([L[i]["t"] for i in A_idx])
    an = lname[A_idx]
    fa = np.isin(an, list(fit_names))
    # mixture: imitation groups (weight 1) + logged decisions (advantage weights, scaled to the same total)
    Xm = np.concatenate([Xcn, Xan])
    off = len(Xcn)
    Gm = [Gc[i] for i in fi] + [Ga[i] + off for i in np.where(fa)[0]]
    Tm = np.concatenate([Tc[fi], Ta[fa]])
    wfa = wA[fa] * (len(fi) / max(wA[fa].sum(), 1e-6)) * 0.5
    Wm = np.concatenate([np.ones(len(fi)), wfa])
    if pure2:
        # --pure2: every second of every archived match (cache states), target = what was REALLY done there (the card, or HOLD; the spot of a
        # play is not in the cache: the card's option with the best Q advantage stands for it), weighted by how it turned out: exp(A / tau),
        # A = real net tower damage in the next 12-20 s minus the board-only expectation (+ match result). No rule decision is used.
        qv = tb.forward(qnet, (Xc[:, :bf.N_FEATS] - qmu) / qsd)[0][:, :2].mean(1)
        Xcb = (Xc[:, :bf.N_FEATS] - qmu) / qsd
        Xcb[:, bf.N_STATE:] = 0.0
        vc = tb.forward(vnet, Xcb)[0][:, :2].mean(1)
        P_idx, P_t, P_a = [], [], []
        dfx = {}
        if DEF_W and getattr(D, "ctx", None):
            import eval_bot as eb
            tbl = eb.build_evidence([D.ctx[n] for n in train_names if n in D.ctx], eb.Stats(ROOT))["matchups"]
            n_flag = n_rt = 0
            for i in fi:
                g = C[i]
                m = D.ctx.get(g["name"])
                tt = g.get("tt")
                if m is None or tt is None or not g.get("xs"):
                    continue
                for pu in m.push_list:
                    if not (pu["t0"] - 1.0 <= tt <= pu["t0"] + 3.0):
                        continue
                    row = tbl.get(pu["attacker"])
                    if not row:
                        continue
                    none = (row.get("(none)") or [None])[0]
                    best_j, best_v = None, None
                    for j, (c, x) in enumerate(zip(g["cards"], g["xs"])):
                        if c is None or x is None or c not in row or (("left" if x < 290.7 else "right") != pu["lane"]):
                            continue
                        v = row[c][0]
                        if none is not None and v > none:
                            g["bl"][j] = 1
                            n_flag += 1
                        elif best_v is None or v < best_v:
                            best_j, best_v = j, v
                    if best_j is not None and none is not None and best_v < 0.7 * none:
                        dfx[i] = best_j
                        n_rt += 1
                    break
            print("  defence table: %d attackers, %d answer options flagged, %d push moments retargeted" % (len(tbl), n_flag, n_rt), flush=True)
        for i in fi:
            g = C[i]
            act = g.get("next") if NEXT_W > 1 else g.get("actual")
            n_out = [v for v in (g.get("n12"), g.get("n20")) if v is not None]
            if i in dfx and n_out:
                P_idx.append(i)
                P_t.append(dfx[i])
                P_a.append(float(np.mean(n_out)) / 1000.0 - float(vc[Gc[i][0]]) + 0.5)
                continue
            if act in (None, "?") or not n_out:
                continue
            if act == "HOLD":
                if (g.get("bl") or [0])[0]:
                    continue                      # do not imitate a hold that leaves a push unanswered
                t = 0
                if SIM_DEF > 0 and len(g["sim"]) > 1:
                    blm = g.get("bl") or [0] * len(g["sim"])
                    cand = [j for j in range(1, len(g["sim"])) if not blm[j]]
                    if cand:
                        jb = max(cand, key=lambda j: g["sim"][j])
                        if g["sim"][jb] >= SIM_DEF:
                            t = jb
            else:
                idx = [j for j, c in enumerate(g.get("cards") or []) if c == act]
                if not idx:
                    continue
                gq = qv[Gc[i]]
                blm = g.get("bl") or [0] * len(gq)
                good = [j for j in idx if not blm[j]] or idx
                t = max(good, key=lambda j: gq[j] + SIM_T * float(g["sim"][j]))
            P_idx.append(i)
            P_t.append(t)
            P_a.append(float(np.mean(n_out)) / 1000.0 - float(vc[Gc[i][0]]) + WIN_A * (0.0 if g["win"] is None else 2 * g["win"] - 1)
                       - LEAK_W2 * float(g.get("leak") or 0.0))
        if SIM_BAD > 0:
            n_sb = 0
            for i in P_idx:
                g = C[i]
                bl = g.get("bl") or [0] * len(g["sim"])
                for j in range(1, len(bl)):
                    if g["sim"][j] < -SIM_BAD and not bl[j]:
                        bl[j] = 1
                        n_sb += 1
                g["bl"] = bl
            print("  sim-bad: %d options flagged" % n_sb, flush=True)
        P_a = np.array(P_a)
        tau2 = float(np.std(P_a)) or 1.0
        w2 = np.clip(np.exp(P_a / tau2), 0.1, 5.0)
        anet = train_listwise(Xcn, [Gc[i] for i in P_idx], np.array(P_t), w2 / w2.mean(), seed + 1, epochs,
                              bad=[np.array(C[i].get("bl") or [0] * len(Gc[i])) for i in P_idx])
        inet = anet
        print("  pure2: %d real decisions (play share %.3f) trained (%.0f s)" % (len(P_t), float(np.mean(np.array(P_t) > 0)), time.time() - t0), flush=True)
    elif pure:
        # --pure: no rule targets at all. The policy learns only from logged decisions, weighted by what really happened after them
        # (net tower damage 12-20 s over the board-only expectation + match result); every logged decision counts, holds included.
        Gp = [Ga[i] for i in np.where(fa)[0]]
        anet = train_listwise(Xan, Gp, Ta[fa], wA[fa] / max(float(wA[fa].mean()), 1e-6), seed + 1, epochs)
        inet = anet
    else:
        anet = train_listwise(Xm, Gm, Tm, Wm, seed + 1, max(4, epochs // 3), net=[[w.copy(), b.copy()] for w, b in inet], lr0=tb.LR / 2)
    tb.HIDDEN = Q_HIDDEN
    print("  AWR fine-tune trained (%.0f s)" % (time.time() - t0), flush=True)

    # ---- helpers on any packed set
    def qadv(Xraw, groups, hold0=True):
        v = tb.forward(qnet, (Xraw[:, :bf.N_FEATS] - qmu) / qsd)[0][:, :2].mean(1)
        return [v[g] - v[g][0] for g in groups]

    qa_c = qadv(Xc, Gc)
    qa_a = qadv(Xa, Ga)
    sw_c = [SIM_W * s_ for s_ in SC]
    sw_a = [np.zeros(len(g_)) for g_ in Ga]

    def picks(net, Xn_, groups, qa, beta, hb, sw=None):
        s = group_scores(net, Xn_, groups)
        out = []
        for gi, (si, q) in enumerate(zip(s, qa)):
            z = si + beta * q + hb * (np.arange(len(si)) == 0) + (sw[gi] if sw is not None else 0.0)
            if MASS and len(z) > 1:         # play / hold on the total play probability, then the best play (brain_policy.pick, mass)
                zp = z[1:]
                m = float(zp.max() + np.log(np.exp(zp - zp.max()).sum()))
                out.append(int(np.argmax(zp)) + 1 if m > z[0] else 0)
            else:
                out.append(int(np.argmax(z)))
        return np.array(out)

    def logp(net, Xn_, groups, qa, beta, hb, T):
        s = group_scores(net, Xn_, groups)
        out = []
        for si, q, t in zip(s, qa, T):
            z = si + beta * q + hb * (np.arange(len(si)) == 0)
            z = z - z.max()
            out.append(z[t] - math.log(np.exp(z).sum()))
        return np.array(out)

    vi = np.where(np.isin(cname, list(val)))[0]
    va = np.where(np.isin(an, list(val)))[0]
    # hold bias: the validation play rate of the AWR net matches the rules' play rate (a driving policy must play about as often)
    hbs = [round(-8.0 + 0.25 * k, 2) for k in range(73)]          # -8 .. 10 in 0.25 steps (play-rate calibration)
    rp_val = [C[i]["real_play"] for i in vi if C[i].get("real_play") is not None]
    rule_rate = PLAY_RATE if PLAY_RATE else float(np.mean(rp_val)) if ((pure or pure2) and rp_val) else float((Tc[vi] > 0).mean())     # pure: how often real games played, per second
    hb_rate = [float((picks(anet, Xcn, [Gc[i] for i in vi], [qa_c[i] for i in vi], 0.0, h, [sw_c[i] for i in vi]) > 0).mean()) for h in hbs]
    hb = hbs[int(np.argmin([abs(r - rule_rate) for r in hb_rate]))]
    hb_acc = hb_rate
    # beta: best corr(advantage, log pi(logged action)) on validation logged decisions (the AWR objective, real outcomes)
    betas = [0.0, 0.25, 0.5, 1.0, 1.5, 2.0, 3.0, 4.0, 8.0]
    bscore, bagree = [], []
    for b in betas:
        lp = logp(anet, Xan, [Ga[i] for i in va], [qa_a[i] for i in va], b, hb, Ta[va])
        bscore.append(tb.corr(lp, A[va]))
        bagree.append(float((picks(anet, Xcn, [Gc[i] for i in vi], [qa_c[i] for i in vi], b, hb, [sw_c[i] for i in vi]) == Tc[vi]).mean()))
    # largest score among the betas that keep validation agreement within AGREE_SLACK of beta 0 (do not throw the rule knowledge away);
    # ties within 0.005 -> smaller beta
    okb = [i for i in range(len(betas)) if betas[i] <= PURE_BETA_MAX] if (pure or pure2) else [i for i in range(len(betas)) if bagree[i] >= bagree[0] - AGREE_SLACK]
    best = max(bscore[i] for i in okb)
    beta = next(betas[i] for i in okb if bscore[i] >= best - 0.005)
    if BETA_FIX is not None:
        beta = BETA_FIX
    if pure or pure2:   # beta's Q term shifts the play rate: re-fit the hold bias with the chosen beta so the AI plays as often as real games
        hb_rate = [float((picks(anet, Xcn, [Gc[i] for i in vi], [qa_c[i] for i in vi], beta, h, [sw_c[i] for i in vi]) > 0).mean()) for h in hbs]
        hb = hbs[int(np.argmin([abs(r - rule_rate) for r in hb_rate]))]
        hb_acc = hb_rate
    print("  hold_bias %.2f (val play rate %s, rules %.3f) beta %.1f (val awr-corr %s, val agree %s)" % (
        hb, [round(x, 3) for x in hb_acc], rule_rate, beta, [round(x, 4) for x in bscore], [round(x, 3) for x in bagree]), flush=True)

    res = {"seed": seed, "test_matches": len(test), "q_corr": q_corr, "board_corr": v_corr, "hold_bias": hb, "beta": beta,
           "val_beta_awr_corr": dict(zip(map(str, betas), bscore)), "val_beta_agree": dict(zip(map(str, betas), bagree))}
    if test:
        ti = np.where(np.isin(cname, list(test)))[0]
        n_all = sum(1 for g in D.cg if g["name"] in test and len(g["X"]) > 1)
        G_t, q_t, T_t = [Gc[i] for i in ti], [qa_c[i] for i in ti], Tc[ti]
        rp = np.array([C[i]["rule_play"] for i in ti])
        for tag, net, b, h in (("imitation", inet, 0.0, 0.0), ("awr", anet, 0.0, hb), ("final", anet, beta, hb)):
            pk = picks(net, Xcn, G_t, q_t, b, h, [sw_c[i] for i in ti] if tag != "imitation" else None)
            ok = pk == T_t
            res["agree_" + tag] = round(float(ok.mean()), 4)
            res["agree_all_" + tag] = round(float(ok.sum() / max(n_all, 1)), 4)       # rule plays no option stands for count as misses
            res["playhold_" + tag] = round(float(((pk > 0) == (T_t > 0)).mean()), 4)
            res["agree_on_rule_plays_" + tag] = round(float(ok[rp].mean()), 4) if rp.any() else None
            res["play_rate_" + tag] = round(float((pk > 0).mean()), 4)
            # which play, given that the rules play: best non-hold option == the rules' option
            sc = group_scores(net, Xcn, G_t)
            ch = [int(np.argmax((si + b * q)[1:])) + 1 for si, q, t in zip(sc, q_t, T_t) if t > 0]
            res["choice_given_play_" + tag] = round(float(np.mean(np.array(ch) == T_t[T_t > 0])), 4) if ch else None
        res["choice_given_play_random"] = round(float(np.mean([1.0 / (len(g) - 1) for g, t in zip(G_t, T_t) if t > 0])), 4)
        res["play_rate_rules"] = round(float((T_t > 0).mean()), 4)
        res["n_test_states"] = int(len(ti))
        res["n_test_states_all"] = int(n_all)
        ta = np.where(np.isin(an, list(test)))[0]
        for tag, net, b, h in (("imitation", inet, 0.0, 0.0), ("final", anet, beta, hb)):
            lp = logp(net, Xan, [Ga[i] for i in ta], [qa_a[i] for i in ta], b, h, Ta[ta])
            res["test_awr_corr_" + tag] = round(tb.corr(lp, A[ta]), 4)
        # explore pairs: does the policy prefer the explore play over the rules' original exactly when it really did better than the board?
        ex = [i for i, r in enumerate(L) if r["kind"] == 2 and "XP" in r and okq[i] and r["name"] in test]
        if ex:
            real = np.array([yq[i] - V[i] for i in ex])
            prefs = {}
            for tag, net, b in (("imitation", inet, 0.0), ("final", anet, beta), ("outcome_only", None, 1.0)):
                d = []
                for i in ex:
                    XP = L[i]["XP"]
                    if SIM_COL:
                        XP = np.concatenate([XP, np.zeros((len(XP), 1), np.float32)], axis=1)
                    v = tb.forward(qnet, (L[i]["XPq"] - qmu) / qsd)[0][:, :2].mean(1)
                    s = (tb.forward(net, (XP - mu) / sd)[0][:, 0] if net is not None else np.zeros(2)) + b * v
                    d.append(s[0] - s[1])
                d = np.array(d)
                hit = (d > 0) == (real > 0)
                prefs[tag] = {"acc": round(float(hit.mean()), 4), "ci": wilson(int(hit.sum()), len(ex)), "prefers_explore": round(float((d > 0).mean()), 3)}
            prefs["always_rules"] = {"acc": round(float((real <= 0).mean()), 4)}
            res["explore"] = {"n": len(ex), "mean_real_hp": round(1000 * float(real.mean()), 1), **prefs}
        else:
            res["explore"] = {"n": 0}
    res["nets"] = (inet, anet, qnet, mu, sd, qmu, qsd)
    print("  done seed %d (%.0f s)" % (seed, time.time() - t0), flush=True)
    return res


def main(argv=None) -> int:
    global MASS, PLAY_RATE, BETA_FIX, SIM_W, SIM_T, SIM_COL, OUT_DIR, SIM_BAD, SIM_DEF
    ap = argparse.ArgumentParser()
    ap.add_argument("--step", type=int, default=2)
    ap.add_argument("--seeds", default="0,1,2")
    ap.add_argument("--epochs", type=int, default=20)
    ap.add_argument("--procs", type=int, default=12)
    ap.add_argument("--final", action="store_true")
    ap.add_argument("--play-rate", type=float, default=0.0)
    ap.add_argument("--beta", type=float, default=None)
    ap.add_argument("--mass", action="store_true", help="decide play / hold on the total play probability (saved in the weights)")
    ap.add_argument("--pure2", action="store_true", help="learn from every archived second: what was really done, weighted by its outcome")
    ap.add_argument("--pure", action="store_true", help="no imitation of the rules: learn only from real outcomes of logged decisions")
    ap.add_argument("--sim-w", type=float, default=SIM_W)
    ap.add_argument("--sim-t", type=float, default=SIM_T)
    ap.add_argument("--sim-bad", type=float, default=SIM_BAD)
    ap.add_argument("--sim-def", type=float, default=SIM_DEF)
    ap.add_argument("--no-sim-col", action="store_true")
    ap.add_argument("--out-dir", default=None)
    a = ap.parse_args(argv)
    SIM_W, SIM_T, SIM_COL = a.sim_w, a.sim_t, 0 if a.no_sim_col else 1
    SIM_BAD = a.sim_bad
    SIM_DEF = a.sim_def
    if a.out_dir:
        OUT_DIR = Path(a.out_dir)
    MASS = a.mass
    PLAY_RATE = a.play_rate
    BETA_FIX = a.beta
    D = build(a.step, a.procs)
    allnames = sorted({g["name"] for g in D.cg} | {r["name"] for r in D.lr})
    out = {"time": time.strftime("%Y-%m-%d %H:%M"), "step": a.step, "cache_groups": len(D.cg), "logged_rows": len(D.lr),
           "rule_play_unrepresentable": round(float(np.mean([g["t"] is None for g in D.cg if g["rule_play"]])), 4), "seeds": []}
    print("rule plays with no matching option: %.1f%%" % (100 * out["rule_play_unrepresentable"]))
    betas, hbs = [], []
    for s in [int(x) for x in a.seeds.split(",") if x != ""]:
        test = split(allnames, s)
        r = run(D, test, s, a.epochs, pure=a.pure, pure2=a.pure2)
        inet, anet, qnet, mu, sd, qmu, qsd = r.pop("nets")
        bp.save(OUT_DIR / ("policy_s%d.npz" % s), anet, qnet, mu, sd, qmu, qsd, r["beta"], r["hold_bias"],
                extra={"test_names": np.array(sorted(test)), "mass": int(MASS), "sim": int(SIM_COL), "sim_w": float(SIM_W)})
        bp.save(OUT_DIR / ("policy_imit_s%d.npz" % s), inet, qnet, mu, sd, qmu, qsd, 0.0, 0.0, extra={"test_names": np.array(sorted(test)), "sim": int(SIM_COL)})
        print(json.dumps(r), flush=True)
        out["seeds"].append(r)
        betas.append(r["beta"])
        hbs.append(r["hold_bias"])
        RES.write_text(json.dumps(out, indent=1, default=float), encoding="utf-8")
    if a.final:
        r = run(D, set(), 0, a.epochs, pure=a.pure, pure2=a.pure2)
        inet, anet, qnet, mu, sd, qmu, qsd = r.pop("nets")
        beta = float(np.median(betas)) if betas else r["beta"]
        hb = float(np.median(hbs)) if hbs else r["hold_bias"]
        bp.save(OUT_DIR / "policy_final.npz", anet, qnet, mu, sd, qmu, qsd, beta, hb, extra={"mass": int(MASS), "sim": int(SIM_COL), "sim_w": float(SIM_W)})
        out["final"] = {"beta": beta, "hold_bias": hb}
        print("wrote", OUT_DIR / "policy_final.npz")
    RES.write_text(json.dumps(out, indent=1, default=float), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
