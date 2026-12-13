"""brain_policy with long-horizon targets and the extended inputs (brain_policy.N_FEATS_X). Saved data only; writes data/brain/candidate/ only.

    python tools/train_policy_longh.py [--step 4] [--procs 4] [--seeds 0,1,2] [--final]

Same two stages as tools/train_policy.py (imitation of the rules on replayed states, then advantage-weighted fine-tune on the logged
decisions), with:
  * reference outcome R = net tower damage over 30 s (dealt - taken, missing horizons past the match end carry the last value) + WIN_R x
    match result (+-500 hp). R - V_R(board) is the long-horizon advantage used for every validation choice and test number.
  * the Q target (beta term) is a mix of 12/20/25/30 s net damage (own-tower weight 1 or 1.5, optional result term), the mix chosen per seed
    on validation matches (inside the training split) by corr(Q-adv, R-adv). The AWR advantage = chosen mix - board baseline + result term.
  * hold_bias and beta chosen jointly on validation by corr(log pi(logged action), R-adv) (no play-rate matching).
  * the test split per seed is the OLD policy_s<seed>.npz's test_names, so old vs new are compared on the same held-out matches.
"""
from __future__ import annotations

import argparse
import json
import math
import multiprocessing as mp
import os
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
import train_policy as tp  # noqa: E402

KB = tp.KB
ROWS = ROOT / "state" / "brain" / "candidate" / "rows.jsonl.gz"
CAND = ROOT / "data" / "brain" / "candidate"
RES = ROOT / "state" / "brain" / "candidate" / "policy_eval_longh.json"
NEWEST = ("20261206-223349", "20261207-174035")
NEWEST_W = 3.0
H4 = (12, 20, 25, 30)
WIN_R = 0.5
EL_COL = 2 * bf.N_LANE            # board global 0: elixir / 10
T0 = bp.N_FEATS                   # first column of the extended tail
MIXES = [  # (name, horizon weights over H4, own weight, result term)
    ("old_12_20", (0.5, 0.5, 0, 0), 1.0, 0.0),
    ("12_20_30", (1 / 3, 1 / 3, 0, 1 / 3), 1.0, 0.0),
    ("20_30", (0, 0.5, 0, 0.5), 1.0, 0.0),
    ("25_30", (0, 0, 0.5, 0.5), 1.0, 0.0),
    ("30", (0, 0, 0, 1.0), 1.0, 0.0),
    ("12_20_30_own1.5", (1 / 3, 1 / 3, 0, 1 / 3), 1.5, 0.0),
    ("20_30_own1.5", (0, 0.5, 0, 0.5), 1.5, 0.0),
    ("20_30_own1.5_win", (0, 0.5, 0, 0.5), 1.5, 0.5),
]
CARDS = os.environ.get("POLICY_CARDS", "1") == "1"   # card-knowledge inputs (brain_policy.N_FEATS_XC)
NCOLS = bp.N_FEATS_XC if CARDS else bp.N_FEATS_X
if CARDS:
    CAND = CAND / "card"
    RES = RES.with_name("policy_eval_card.json")
PAIRS = None      # contrastive outcome pairs (tools/train_policy_pairs.py): dicts {name, X (option group), g, b, w}; g should outscore b
PAIR_W = float(os.environ.get("POLICY_PAIR_W", "0.3"))   # total pair-loss weight relative to the imitation groups
if os.environ.get("POLICY_OUT"):
    CAND = ROOT / os.environ["POLICY_OUT"]
    RES = RES.with_name("policy_eval_%s.json" % CAND.name)
PLAY_BAND = tuple(float(x) for x in os.environ.get("POLICY_PLAY_BAND", "0.17,0.40").split(","))
BETAS = tuple(float(x) for x in os.environ.get("POLICY_BETAS", "0,0.5,1,2,4,8,12,16,24").split(","))          # validation replay play rate band for hold_bias/beta (replay 0.17-0.40 ~ live eval 0.10-0.27)
BOARD_TAIL = (5, 6, 7, 9, 11, 12)  # extended inputs that do not depend on the option (kept in the board-only baseline)


def _cache_match(job):
    name, states, rules, win, step = job
    out = []
    tr = bp.Tracker()
    for k in range(len(states)):
        st = states[k]
        tr.update(st)
        if k % step:
            continue
        mem = tr.snapshot(st)
        frame = bp.frame_of(st)
        opts = bo.options_frame(frame, KB, bp._hand(st))
        X = bp.option_matrix(frame, opts, KB, mem=mem, extended=True, cards=CARDS)
        out.append({"name": name, "k": k, "X": X, "t": tp.rule_target(opts, rules[k]),
                    "rule_play": rules[k].get("a") == "play" and bool(rules[k].get("c")), "win": win})
    return out


def _row_job(r):
    frame, play = r["frame"], r["play"]
    ctx = bp.new_ctx(frame, KB)
    out = {"name": r["name"], "kind": r["kind"], "win": r["win"],
           "xq": np.concatenate([bf.features(frame, play, KB), np.asarray(bp.new_vec(ctx, play, KB) + (bp.card_vec(bp.card_ctx(frame, KB), play, KB) if CARDS else []), np.float32)]).astype(np.float32)}
    dt, tk = [], []
    for h in H4:
        if any(r["lab"]["dmg"][tw][bd.HORIZONS.index(h)] is None for tw in bd.TOWERS):
            dt.append(np.nan)
            tk.append(np.nan)
        else:
            a, b = bd.label_vec(r["lab"], h)
            dt.append(a)
            tk.append(b)
    for j in range(1, len(H4)):          # past the match end the towers no longer change: carry the last horizon
        if np.isnan(dt[j]) and not np.isnan(dt[j - 1]):
            dt[j], tk[j] = dt[j - 1], tk[j - 1]
    out["dt"], out["tk"] = dt, tk
    if r["kind"] in (0, 1, 2):
        mem = {"ages": {}, "since_play": min(30.0, bf._f(frame.get("since_ours"), 30.0)), "el5": None, "opp_el": frame.get("opp_elixir"),
               "since_dep": min(30.0, bf._f(frame.get("since_theirs"), 30.0)), "played": 0, "push_lane": None,
               "gt": bf._f(frame.get("t"), 0.0), "elixir": frame.get("elixir")}
        opts = bo.options_frame(frame, KB)
        out["X"] = bp.option_matrix(frame, opts, KB, mem=mem, extended=True, cards=CARDS)
        out["t"] = bo.nearest_option(opts, play)
    return out


def build(step: int, procs: int, path: Path):
    if path.exists():
        with open(path, "rb") as f:
            return pickle.load(f)
    t0 = time.time()
    with open(tp.CACHE, "rb") as f:
        cache = pickle.load(f)
    jobs = [(m["name"], m["states"], m["rules"], m["win"], step) for m in cache["matches"]]
    del cache
    rows = [r for r in bd.iter_rows(ROWS) if r["kind"] in (0, 1, 2) or (r["kind"] == 3 and r.get("named"))]
    with mp.Pool(procs) as pool:
        cg = [g for gs in pool.imap(_cache_match, jobs, chunksize=2) for g in gs]
        del jobs
        print("cache groups %d (%.0f s)" % (len(cg), time.time() - t0), flush=True)
        lr = pool.map(_row_job, rows, chunksize=64)
    print("logged rows %d (%.0f s)" % (len(lr), time.time() - t0), flush=True)
    D = tp.Data()
    D.cg, D.lr = cg, lr
    with open(path, "wb") as f:
        pickle.dump(D, f, protocol=4)
    return D


def corr(a, b):
    return tb.corr(np.asarray(a, float), np.asarray(b, float))


def net_dict(pol, q, mu, sd, qmu, qsd, beta, hb):
    return {"pol": pol, "q": q, "mu": mu, "sd": sd, "qmu": qmu, "qsd": qsd, "beta": beta, "hold_bias": hb, "n_q": int(qmu.shape[0]),
            "n_in": int(mu.shape[0])}


def evaluate(net, groups_X, ncols, beta=None, hb=None):
    """Per group: (pick index, total scores, log-softmax of totals)."""
    out = []
    for X in groups_X:
        Xs = X[:, :ncols]
        tot = bp.scores(net, Xs, np.arange(len(X)) == 0, beta, hb)[0]
        z = tot - tot.max()
        out.append((int(np.argmax(tot)), tot, z - math.log(np.exp(z).sum())))
    return out


def case_stats(groups_X, picks):
    """Finish case: an option exists whose spell would kill an enemy princess tower now; push case: >= 5 enemy elixir on our side and our
    elixir <= 4."""
    fin = fin_hit = fin_arr = fin_arr_hit = push = push_spell = push_play = rubble = 0
    sw_st = sw_splash = sw_single = bld = bld_late = 0
    for X, p in zip(groups_X, picks):
        kill = X[:, T0 + 2] > 0.5
        if kill.any():
            fin += 1
            fin_hit += int(kill[p])
            arr = kill & (np.abs(X[:, T0 + 4] - 48.0 / 500.0) < 1e-3)
            if arr.any():
                fin_arr += 1
                fin_arr_hit += int(arr[p])
        if X[0, T0 + 11] >= 0.5 and X[0, EL_COL] * 10.0 <= 4.0:
            push += 1
            push_spell += int(X[p, T0] > 0.5)
            push_play += int(p > 0)
        rubble += int(X[p, T0 + 20] > 0.5)
        if X.shape[1] >= bp.N_FEATS_XC:
            K = T0 + bp.N_NEW
            if (X[1:, K + 16] > 0).any() and ((X[1:, K + 17] > 0).any()) and p > 0 and X[p, K + 11] < 0.5:
                sw_st += 1
                sw_splash += int(X[p, K + 17] > 0)
                sw_single += int(X[p, K + 18] > 0)
            if p > 0 and X[p, K + 12] > 0.5:
                bld += 1
                bld_late += int(X[p, T0 + 17] * 20.0 <= 3.0)
    r = lambda a, b: round(a / b, 3) if b else None
    extra = {"swarm_troop_picks": sw_st, "swarm_splash_rate": r(sw_splash, sw_st), "swarm_single_rate": r(sw_single, sw_st),
             "building_picks": bld, "building_late_rate": r(bld_late, bld)}
    return {"finish_states": fin, "finish_pick_rate": r(fin_hit, fin), "arrows_finish_states": fin_arr, "arrows_finish_pick_rate": r(fin_arr_hit, fin_arr),
            "push_low_el_states": push, "push_low_el_tower_spell_rate": r(push_spell, push), "push_low_el_play_rate": r(push_play, push),
            "rubble_casts": rubble, **extra}


def summarize(groups_X, ev, A_ref=None, T=None):
    picks = [e[0] for e in ev]
    play = np.array([p > 0 for p in picks])
    el = np.array([X[0, EL_COL] * 10.0 for X in groups_X])
    after = np.array([X[p, T0 + 8] * 10.0 for X, p in zip(groups_X, picks)])
    s = {"n": len(picks), "play_rate": round(float(play.mean()), 4),
         "mean_elixir_at_play": round(float(el[play].mean()), 2) if play.any() else None,
         "mean_elixir_after_play": round(float(after[play].mean()), 2) if play.any() else None,
         "frac_plays_leaving_le2": round(float((after[play] <= 2.0).mean()), 3) if play.any() else None}
    if A_ref is not None:
        lp = np.array([e[2][t] for e, t in zip(ev, T)])
        sc = np.array([e[1][t] - e[1][0] for e, t in zip(ev, T)])
        s["corr_logpi_logged_vs_longA"] = round(corr(lp, A_ref), 4)
        s["corr_score_minus_hold_vs_longA"] = round(corr(sc, A_ref), 4)
        agree = np.array([(p > 0) == (t > 0) for p, t in zip(picks, T)])
        s["longA_when_policy_agrees_playhold"] = round(1000 * float(A_ref[agree].mean()), 1) if agree.any() else None
        s["longA_when_disagrees"] = round(1000 * float(A_ref[~agree].mean()), 1) if (~agree).any() else None
    s.update(case_stats(groups_X, picks))
    return s


def run(D, test: set, seed: int, epochs: int, val_frac: float = 0.15) -> dict:
    t0 = time.time()
    allnames = sorted({g["name"] for g in D.cg} | {r["name"] for r in D.lr})
    train_names = [n for n in allnames if n not in test]
    val = tp.split(train_names, 100 + seed, val_frac)
    fit = set(train_names) - val
    C = [g for g in D.cg if g["t"] is not None and len(g["X"]) > 1]
    Xc, Gc = tp.pack([g["X"] for g in C])
    Tc = np.array([g["t"] for g in C])
    cname = np.array([g["name"] for g in C])
    fit_c = np.isin(cname, list(fit))
    mu = Xc[np.concatenate([Gc[i] for i in np.where(fit_c)[0]])].mean(0)
    sd = Xc.std(0) + 1e-3
    Xcn = (Xc - mu) / sd
    # ---- labels
    L = D.lr
    DT = np.array([r["dt"] for r in L], np.float32)
    TK = np.array([r["tk"] for r in L], np.float32)
    win = np.array([np.nan if r["win"] is None else r["win"] for r in L], np.float32)
    wterm = np.where(np.isnan(win), 0.0, 2 * np.nan_to_num(win) - 1)
    ok = ~np.isnan(DT).any(1)
    R = (DT[:, 3] - TK[:, 3]) + WIN_R * wterm
    lname = np.array([r["name"] for r in L])
    sw = np.where(np.isin(np.array([n[:15] for n in lname]), NEWEST), NEWEST_W, 1.0)
    Xq = np.stack([r["xq"] for r in L])
    fq = ok & np.isin(lname, list(fit))
    vq = ok & np.isin(lname, list(val))
    te = ok & np.isin(lname, list(test))
    qmu, qsd = Xq[fq].mean(0), Xq[fq].std(0) + 1e-3
    Xqn = (Xq - qmu) / qsd
    Xbn = Xqn.copy()
    keep = np.zeros(Xq.shape[1], bool)
    keep[:bf.N_STATE] = True
    keep[[bf.N_FEATS + j for j in BOARD_TAIL]] = True
    Xbn[:, ~keep] = 0.0
    tr2 = lambda X, y, s: tb.train(X[fq], np.stack([y[fq], y[fq]], 1), win[fq], s, 40, sw=sw[fq])
    pred = lambda net, X: tb.forward(net, X)[0][:, :2].mean(1)
    VR = pred(tr2(Xbn, R, seed + 50), Xbn)
    AR = R - VR
    # ---- mix choice on validation
    mix_res, best = {}, None
    for name, w, own, wq in MIXES:
        y = sum(w[j] * (DT[:, j] - own * TK[:, j]) for j in range(4)) + wq * wterm
        y = np.where(ok, y, 0.0)
        qn = tr2(Xqn, y, seed)
        vn = tr2(Xbn, y, seed + 50)
        adv = pred(qn, Xqn) - pred(vn, Xbn)
        sc = corr(adv[vq], AR[vq])
        mix_res[name] = {"val": round(sc, 4), "test": round(corr(adv[te], AR[te]), 4) if test else None}
        if best is None or sc > best[0]:
            best = (sc, name, w, own, wq, qn, vn, y)
    _, mname, mw, mown, mwq, qnet, vnet, ymix = best
    print("  seed %d mix corr(Q-adv, 30s-adv) %s -> %s (%.0f s)" % (seed, json.dumps(mix_res), mname, time.time() - t0), flush=True)
    Vm = pred(vnet, Xbn)
    # ---- imitation
    fi = np.where(fit_c)[0]
    tb.HIDDEN = tp.POLICY_HIDDEN
    inet = tp.train_listwise(Xcn, [Gc[i] for i in fi], Tc[fi], np.ones(len(fi)), seed, epochs)
    print("  imitation trained (%.0f s)" % (time.time() - t0), flush=True)
    # ---- AWR with the long-horizon advantage
    A_idx = [i for i, r in enumerate(L) if r["kind"] in (0, 1, 2) and r.get("t") is not None and len(r["X"]) > 1 and ok[i]]
    A = np.array([ymix[i] - Vm[i] + (WIN_R if mwq == 0 else 0.0) * wterm[i] for i in A_idx])
    tau = float(np.std(A)) or 1.0
    wA = np.clip(np.exp(A / tau), 0.1, 5.0) * sw[A_idx]
    Xa, Ga = tp.pack([L[i]["X"] for i in A_idx])
    Xan = (Xa - mu) / sd
    Ta = np.array([L[i]["t"] for i in A_idx])
    an = lname[A_idx]
    fa = np.isin(an, list(fit))
    Xm = np.concatenate([Xcn, Xan])
    off = len(Xcn)
    Gm = [Gc[i] for i in fi] + [Ga[i] + off for i in np.where(fa)[0]]
    Tm = np.concatenate([Tc[fi], Ta[fa]])
    Wm = np.concatenate([np.ones(len(fi)), wA[fa] * (len(fi) / max(wA[fa].sum(), 1e-6)) * 0.5])
    if PAIRS:          # pairwise ranking loss = 2-option softmax groups (good, bad) with target 0
        fp = [p for p in PAIRS if p["name"] in fit]
        if fp:
            Xp = np.concatenate([(p["X"][[p["g"], p["b"]]] - mu) / sd for p in fp]).astype(Xm.dtype)
            o2 = len(Xm)
            Xm = np.concatenate([Xm, Xp])
            Gm = Gm + [np.array([o2 + 2 * i, o2 + 2 * i + 1]) for i in range(len(fp))]
            Tm = np.concatenate([Tm, np.zeros(len(fp), Tm.dtype)])
            pw = np.array([p["w"] for p in fp], float)
            Wm = np.concatenate([Wm, pw * (PAIR_W * len(fi) / pw.sum())])
            print("  pairs in fit: %d" % len(fp), flush=True)
    anet = tp.train_listwise(Xm, Gm, Tm, Wm, seed + 1, max(4, epochs // 3), net=[[w.copy(), b.copy()] for w, b in inet], lr0=tb.LR / 2)
    tb.HIDDEN = tp.Q_HIDDEN
    del Xm, Xan
    print("  AWR trained (%.0f s)" % (time.time() - t0), flush=True)
    # ---- hold_bias x beta on validation logged decisions, by the long-horizon advantage
    ARa = AR[A_idx]
    va = np.where(np.isin(an, list(val)))[0]
    GXv = [Xa[Ga[i]] for i in va]
    new = net_dict(anet, qnet, mu, sd, qmu, qsd, 0.0, 0.0)
    pol_s = [tb.forward(anet, (X - mu) / sd)[0][:, 0] for X in GXv]
    qv = [pred(qnet, (bp.q_input(X, len(qmu)) - qmu) / qsd) for X in GXv]
    qa = [q - q[0] for q in qv]
    # replay play rate on the validation matches' replayed states (what the live bot sees), for the play-rate band
    vci = [i for i in range(len(C)) if C[i]["name"] in val]
    GXr = [C[i]["X"] for i in vci]
    pol_r = [tb.forward(anet, (X - mu) / sd)[0][:, 0] for X in GXr]
    qa_r = [(lambda q: q - q[0])(pred(qnet, (bp.q_input(X, len(qmu)) - qmu) / qsd)) for X in GXr]
    grid = {}
    for hb in (-3.0, -2.0, -1.5, -1.0, -0.5, 0.0, 0.5, 1.0, 1.5, 2.0, 3.0, 4.0, 5.0, 6.0, 8.0):
        for beta in BETAS:
            lp, pr, gain = [], [], []
            for s_, q_, t_, a_ in zip(pol_s, qa, Ta[va], ARa[va]):
                z = s_ + beta * q_ + hb * (np.arange(len(s_)) == 0)
                pk = int(np.argmax(z))
                pr.append(pk > 0)
                if pk == t_:
                    gain.append(a_)
                z = z - z.max()
                lp.append(z[t_] - math.log(np.exp(z).sum()))
            rp = float(np.mean([int(np.argmax(s_ + beta * q_ + hb * (np.arange(len(s_)) == 0))) > 0 for s_, q_ in zip(pol_r, qa_r)]))
            grid[(hb, beta)] = (corr(lp, ARa[va]), float(np.mean(pr)), rp, float(np.mean(gain)) if len(gain) >= 30 else -9.0)
    inband = [k for k in grid if PLAY_BAND[0] <= grid[k][2] <= PLAY_BAND[1]]
    if not inband:          # nothing in the band: the setting whose replay play rate is closest to it
        mid = 0.5 * sum(PLAY_BAND)
        inband = [min(grid, key=lambda k: abs(grid[k][2] - mid))]
    hb, beta = max(inband, key=lambda k: grid[k][0])
    print("  hold_bias %.2f beta %.2f (val corr %.4f, logged play %.3f, replay play %.3f, agree-A %.4f; %d in band)"
          % (hb, beta, *grid[(hb, beta)], len(inband)), flush=True)
    res = {"seed": seed, "mix": mname, "mix_corr": mix_res, "hold_bias": hb, "beta": beta,
           "val_grid": {"%g_%g" % k: [round(v[0], 4), round(v[1], 3)] for k, v in grid.items()}}
    if test:
        new.update(beta=beta, hold_bias=hb)
        old = bp.load(ROOT / "data" / "brain" / ("policy_s%d.npz" % seed))
        ti = [i for i in range(len(C)) if C[i]["name"] in test]
        GXc = [C[i]["X"] for i in ti]
        ta = np.where(np.isin(an, list(test)))[0]
        GXa = [Xa[Ga[i]] for i in ta]
        for tag, net, nc in (("old", old, bp.N_FEATS), ("new", new, NCOLS)):
            evc = evaluate(net, GXc, nc)
            res["replay_" + tag] = summarize(GXc, evc)
            res["replay_" + tag]["agree_rules"] = round(float(np.mean([e[0] == Tc[i] for e, i in zip(evc, ti)])), 4)
            res["logged_" + tag] = summarize(GXa, evaluate(net, GXa, nc), ARa[ta], Ta[ta])
        tpp = [p for p in (PAIRS or []) if p["name"] in test]
        for tag, net, nc in (("old", old, bp.N_FEATS), ("new", new, NCOLS)):
            if tpp:
                res["pair_acc_" + tag] = round(float(np.mean([(lambda z: z[p["g"]] > z[p["b"]])(
                    bp.scores(net, p["X"][:, :nc], np.arange(len(p["X"])) == 0)[0]) for p in tpp])), 4)
        res["pair_test_n"] = len(tpp)
        res["rules_replay_play_rate"] = round(float(np.mean([Tc[i] > 0 for i in ti])), 4)
        print(json.dumps({k: res[k] for k in res if k.startswith(("replay_", "logged_"))}), flush=True)
    res["nets"] = (anet, qnet, mu, sd, qmu, qsd)
    print("  done seed %d (%.0f s)" % (seed, time.time() - t0), flush=True)
    return res


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--step", type=int, default=4)
    ap.add_argument("--seeds", default="0,1,2")
    ap.add_argument("--epochs", type=int, default=20)
    ap.add_argument("--procs", type=int, default=4)
    ap.add_argument("--final", action="store_true")
    a = ap.parse_args(argv)
    a.procs = min(a.procs, 4)
    D = build(a.step, a.procs, ROOT / "state" / "brain" / "candidate" / ("data%s_step%d.pkl" % ("_card" if CARDS else "", a.step)))
    out = {"time": time.strftime("%Y-%m-%d %H:%M"), "step": a.step, "cache_groups": len(D.cg), "logged_rows": len(D.lr), "seeds": []}
    hbs, betas = [], []
    for s in [int(x) for x in a.seeds.split(",") if x != ""]:
        test = set(np.load(ROOT / "data" / "brain" / ("policy_s%d.npz" % s))["test_names"].tolist())
        r = run(D, test, s, a.epochs)
        anet, qnet, mu, sd, qmu, qsd = r.pop("nets")
        bp.save(CAND / ("policy_s%d.npz" % s), anet, qnet, mu, sd, qmu, qsd, r["beta"], r["hold_bias"], extra={"test_names": np.array(sorted(test))})
        out["seeds"].append(r)
        hbs.append(r["hold_bias"])
        betas.append(r["beta"])
        RES.write_text(json.dumps(out, indent=1, default=float), encoding="utf-8")
    if a.final:
        r = run(D, set(), 0, a.epochs)
        anet, qnet, mu, sd, qmu, qsd = r.pop("nets")
        beta = float(np.median(betas)) if betas else r["beta"]
        hb = float(np.median(hbs)) if hbs else r["hold_bias"]
        bp.save(CAND / "policy.npz", anet, qnet, mu, sd, qmu, qsd, beta, hb)
        out["final"] = {"beta": beta, "hold_bias": hb, "mix": r["mix"]}
        print("wrote", CAND / "policy.npz")
    RES.write_text(json.dumps(out, indent=1, default=float), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
