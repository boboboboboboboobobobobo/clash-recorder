"""Benchmark of the LIVE opponent-elixir estimator (clash_recorder/opponent.py OpponentModel) against the simulator's true value.

    python tools/opp_elixir_bench.py --archs bot,swarm,beatdown,hogcycle,bait,hog26,lavaloon,golem,logbait,midladder --seeds 8 --seed0 7000 \
        --procs 3 [--baseline-file state/backups/20261213/opponent.py] [--json state/rl/opp_bench.json]

Live recordings have no ground truth for the opponent's elixir; the simulator has (`a.elixir[1]`). One honest self-play match per
(deck, seed) is driven like tools/selfplay.py::play_match (judge = crsim Variant, perception = HonestPerceiver: the board 0.4 s old, 12 %
badge dropout, 8 % of squads never seen, 60 % typing, enemy spells unseen; our side = the advise rules, the scripted Bot on the other). Every
0.25 s (the recorder's OPP_FEED_S) the perceived `enemy_units` and `t` are fed to a fresh OpponentModel per match and its snapshot is
compared with the true elixir of that moment. Nothing here starts the live bot; it only simulates.

Estimators reported:
  live          OpponentModel of the working tree, fed exactly what the recorder would feed it
  before        the same class loaded from --baseline-file (a backup of opponent.py), when given
  sim_simple    HonestPerceiver.update_estimate (crsim/variant.py), the estimate the simulated engines read (without its +-1.0 noise)
  sim_noisy     the same with the noise, i.e. state["opponent"]["elixir_est"]
  regen_only    5 + regeneration, capped at 10 (no information at all: the floor any estimator must beat)
  const         the constant that minimises the absolute error on this run (the median of the truth; a second floor, uses the truth)
ORACLE variants (they read the truth, they are only there to split the error by cause):
  o_spells      live, plus every enemy spell charged at its real cost the moment it is cast
  o_typed       live, fed with every seen badge named (typing 100 %)
  o_both        both of the above
What is left in o_both is the tracker itself plus squads that are never seen (8 %) and badge dropout.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import random
import statistics
import sys
import time
from multiprocessing import Pool
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

FEED_S = 0.25          # recorder.OPP_FEED_S
DELAY_S = 0.4          # selfplay.HONEST_DELAY_S
RECENT_S = 12.0        # "an unseen play happened recently" window for the cause split


def _load_model_class(path: str | None):
    """OpponentModel of the working tree, or of a backup file (loaded inside the clash_recorder package so its relative imports work)."""
    if not path:
        from clash_recorder.opponent import OpponentModel
        return OpponentModel
    import clash_recorder  # noqa: F401
    name = "clash_recorder._opp_bench_baseline"
    if name in sys.modules:
        return sys.modules[name].OpponentModel
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod.OpponentModel


def feed(m, st: dict, enemy_units: list) -> None:
    """One recorder sample into a model (the two arguments the recorder passes)."""
    m.update(st["t"], enemy_units)


def pack_frame(st: dict, named: list, truth: float) -> dict:
    """What a replay needs of one sample (enemy badges with the perceived and the true name, our units, our tower hp, the truth)."""
    return {"t": st["t"], "truth": round(truth, 2),
            "eu": [[u["x"], u["y"], u.get("type"), n.get("type"), u["track_id"]] for u, n in zip(st["enemy_units"], named)],
            "fu": [[u["x"], u["y"], u.get("hp"), u.get("type"), u["track_id"]] for u in st.get("friendly_units") or []],
            "tw": {k: v for k, v in (st.get("towers_abs") or {}).items() if k.startswith("your_")}}


def unpack_frame(fr: dict, true_names: bool = False) -> dict:
    return {"t": fr["t"],
            "enemy_units": [{"x": x, "y": y, "type": (tn if true_names else ty), "track_id": tid, "team": "enemy", "stale": False}
                            for x, y, ty, tn, tid in fr["eu"]],
            "friendly_units": [{"x": x, "y": y, "hp": hp, "type": ty, "track_id": tid, "team": "friendly", "stale": False}
                               for x, y, hp, ty, tid in fr["fu"]],
            "towers_abs": fr["tw"]}


def replay(frames: list, model) -> list:
    """Feed dumped frames (--frames) to `model`; the elixir_est after every sample. The match does not depend on the model, so this is
    exactly what the model would have said in that match."""
    out = []
    for fr in frames:
        st = unpack_frame(fr)
        feed(model, st, st["enemy_units"])
        out.append(model.snapshot()["elixir_est"])
    return out


def play_match(args) -> dict:
    arch, seed, deck_name, baseline_file, engine = args[:5]
    keep_frames = len(args) > 5 and bool(args[5])
    frames: list = []
    import selfplay as SP
    from clash_recorder import tiles as T
    from crsim import cards as C
    from crsim.arena import Arena, regen_period
    from crsim.variant import HonestPerceiver, Variant

    Live = _load_model_class(None)
    Before = _load_model_class(baseline_file) if baseline_file else None
    kb = SP.kb()
    deck = SP.DECKS[deck_name]
    rng = random.Random(f"{arch}-{seed}")
    lvl = SP.ENEMY_LEVEL + rng.choice((-1, 0, 0, 1))
    a = Arena(levels=[C.our_levels(), {}], record=True)
    a.default_level = [4, lvl]
    ours, theirs = SP.Hand(deck, random.Random(f"us-{seed}")), SP.Hand(SP.ARCHETYPES[arch], random.Random(f"them-{arch}-{seed}"))
    a.variant = Variant(seed)
    per = HonestPerceiver(typing_rate=0.6, swarm_badges=1, seed=seed, jitter_px=6.0, elixir_noise=1.0)
    bot = SP.Bot(arch, random.Random(f"bot-{arch}-{seed}"), lvl, punish=True)
    exec_rng = random.Random(f"exec-{seed}")
    memory: dict = {}
    hist: list = []
    models = {"live": Live(kb), "o_spells": Live(kb), "o_typed": Live(kb), "o_both": Live(kb)}
    if Before is not None:
        models["before"] = Before(kb)
    regen_only = 5.0
    ticks: dict = {k: [] for k in ("t", "truth", "sim_simple", "sim_noisy", "regen_only", "lo", "hi", *models)}
    plays: list = []            # true enemy plays: {t, card, cost, kind, nid}
    eids_of: dict = {}          # nid -> set of entity ids
    seen_eid: set = set()
    named_eid: set = set()
    card_of_eid: dict = {}
    next_dec, next_bot, last_batch = 0.3, 0.55, -9.0
    end = SP.REGULATION_S
    nid = 0
    last_t = 0.0
    while not a.over:
        a.step(SP.DT)
        regen_only = min(10.0, regen_only + (a.t - last_t) / regen_period(a.t))
        last_t = a.t
        hist.append(a.clone())
        if len(hist) > 8:
            hist.pop(0)
        if a.t >= end - 1e-9:
            if a.t < SP.REGULATION_S + SP.OVERTIME_S and a.crowns[0] == a.crowns[1] and end == SP.REGULATION_S:
                end = SP.REGULATION_S + SP.OVERTIME_S
            else:
                break
        if end > SP.REGULATION_S and a.crowns[0] != a.crowns[1]:
            break
        if a.t >= next_bot:
            next_bot += SP.DECISION_S
            d = bot.decide(a, theirs)
            if d is not None:
                c, x, y = d
                slot = theirs.slot_of(c)
                nid += 1
                if slot is not None and a.deploy_card(1, c, x, y, delay=0.3, tag=("card", c, -nid)):
                    theirs.play(slot)
                    spell = C.is_spell(c)
                    per.note_enemy_play(c, a.t, is_spell=spell)
                    cs = C.card_spec(c, lvl)
                    rec = C.card_record(c) or {}
                    plays.append({"t": a.t, "card": c, "cost": float(cs.cost), "kind": "spell" if spell else (rec.get("type") or "troop"),
                                  "nid": -nid})
                    if spell:
                        for k in ("o_spells", "o_both"):
                            models[k].note_play(a.t, c, cost=float(cs.cost))
        if a.t >= next_dec:
            next_dec += FEED_S
            k = max(0, len(hist) - 1 - int(round(DELAY_S / SP.DT)))
            old = hist[k]
            st = per.state(old, ours.hand, ours.queue[0])
            st["elixir"] = round(a.elixir[0], 2)
            st["t"] = round(a.t, 2)
            for e in old.units(1):
                card_of_eid[e.id] = e.spec.card if e.spec is not None else None
                if isinstance(e.tag, tuple) and e.tag and e.tag[0] == "card":
                    eids_of.setdefault(e.tag[2], set()).add(e.id)
            units = st["enemy_units"]
            named = []
            for u in units:
                eid = u["track_id"] // 10
                seen_eid.add(eid)
                if u.get("type"):
                    named_eid.add(eid)
                card = card_of_eid.get(eid)
                named.append({**u, "type": card} if (card and C.card_record(card) is not None) else u)
            for name, m in models.items():
                feed(m, st, named if name in ("o_typed", "o_both") else units)
            if keep_frames:
                frames.append(pack_frame(st, named, a.elixir[1]))
            snap = models["live"].snapshot()
            ticks["t"].append(round(a.t, 2))
            ticks["truth"].append(round(a.elixir[1], 2))
            ticks["sim_simple"].append(round(per.est, 2))
            ticks["sim_noisy"].append(st["opponent"]["elixir_est"])
            ticks["regen_only"].append(round(regen_only, 2))
            ticks["lo"].append(snap["elixir_low"])
            ticks["hi"].append(snap["elixir_high"])
            ticks["live"].append(snap["elixir_est"])
            for name, m in models.items():
                if name != "live":
                    ticks[name].append(m.snapshot()["elixir_est"])
            if a.t - last_batch < SP.COOLDOWN_S:
                continue
            try:
                out = SP.engine_call(engine, st, memory)
            except Exception as exc:        # noqa: BLE001
                out = {"action": "wait", "why": repr(exc)}
            if out.get("action") != "play":
                continue
            done = 0
            for p in (out.get("plan") or [out])[:2]:
                slot = p.get("slot")
                if slot is None or not (0 <= slot < 4):
                    continue
                card = ours.hand[slot]
                if p.get("card") and p["card"] != card:
                    continue
                x, y = T.ref_to_tile(*p["to_ref"])
                if exec_rng.random() < 0.05:
                    continue
                x, y = x + exec_rng.gauss(0, 0.35), y + exec_rng.gauss(0, 0.35)
                if a.deploy_card(0, card, x, y, delay=SP.EXEC_LATENCY_S):
                    ours.play(slot)
                    done += 1
            if done:
                last_batch = a.t
    # what perception made of each true play
    for p in plays:
        ids = eids_of.get(p["nid"], set())
        if p["kind"] == "spell":
            p["seen"] = "spell"
        elif not (ids & seen_eid):
            p["seen"] = "never_seen"
        elif ids & named_eid:
            p["seen"] = "named"
        else:
            p["seen"] = "unnamed"
    live = models["live"]
    return {"arch": arch, "seed": seed, "dur": round(a.t, 1), "ticks": ticks,
            "plays": [{k: p[k] for k in ("t", "card", "cost", "kind", "seen")} for p in plays],
            "leaked": round(a.leaked[1], 1), "spent": round(a.spent[1], 1),
            "charged": {n: round(m.charged, 1) for n, m in models.items()},
            "deploys": [{"t": d["t"], "card": d.get("card"), "cost": d["assumed_cost"], "typed": d["typed"]} for d in live.deploys], "frames": frames}


# ---- report ------------------------------------------------------------------------------------------------------------------------
def _stats(est: list, truth: list) -> dict:
    n = len(est)
    if not n:
        return {"n": 0}
    err = [e - t for e, t in zip(est, truth)]
    return {"n": n, "bias": sum(err) / n, "mae": sum(abs(x) for x in err) / n,
            "rmse": (sum(x * x for x in err) / n) ** 0.5,
            "est_ge9": sum(1 for e in est if e >= 9.0) / n, "truth_ge9": sum(1 for t in truth if t >= 9.0) / n,
            "est_le3": sum(1 for e in est if e <= 3.0) / n, "truth_le3": sum(1 for t in truth if t <= 3.0) / n,
            "mean_est": sum(est) / n, "mean_truth": sum(truth) / n,
            "within1": sum(1 for x in err if abs(x) <= 1.0) / n, "within2": sum(1 for x in err if abs(x) <= 2.0) / n}


def _fmt_row(name: str, s: dict) -> str:
    if not s.get("n"):
        return f"| {name} | 0 |"
    return (f"| {name} | {s['n']} | {s['bias']:+.2f} | {s['mae']:.2f} | {s['rmse']:.2f} | {100 * s['est_ge9']:.1f} | {100 * s['truth_ge9']:.1f} "
            f"| {100 * s['est_le3']:.1f} | {100 * s['truth_le3']:.1f} | {s['mean_est']:.2f} | {s['mean_truth']:.2f} | {100 * s['within1']:.0f} "
            f"| {100 * s['within2']:.0f} |")


HEAD = ("| {} | ticks | bias | MAE | RMSE | est>=9 % | truth>=9 % | est<=3 % | truth<=3 % | mean est | mean truth | within 1 % | within 2 % |\n"
        "|---|---|---|---|---|---|---|---|---|---|---|---|---|")


def _tick_cause(res: dict) -> list:
    """Per tick: which kind of true play, invisible to a perfect tracker of named units, happened in the last RECENT_S seconds."""
    out = []
    plays = res["plays"]
    for t in res["ticks"]["t"]:
        kinds = {p["seen"] for p in plays if 0.0 <= t - p["t"] <= RECENT_S}
        if "spell" in kinds:
            out.append("spell")
        elif "never_seen" in kinds:
            out.append("never_seen")
        elif "unnamed" in kinds:
            out.append("unnamed")
        elif "named" in kinds:
            out.append("named_only")
        else:
            out.append("quiet")
    return out


def report(results: list, names: list) -> dict:
    summary: dict = {"matches": len(results), "estimators": {}, "by_arch": {}, "by_cause": {}, "by_phase": {}}
    truth = [v for r in results for v in r["ticks"]["truth"]]
    med = statistics.median(truth)
    print(f"matches {len(results)}, ticks {len(truth)} (every {FEED_S} s), truth mean {sum(truth) / len(truth):.2f} median {med:.2f}")
    print()
    print(HEAD.format("estimator"))
    for n in names:
        est = [v for r in results for v in r["ticks"][n]]
        s = _stats(est, truth)
        summary["estimators"][n] = s
        print(_fmt_row(n, s))
    s = _stats([med] * len(truth), truth)
    summary["estimators"]["const"] = s
    print(_fmt_row(f"const {med:.1f}", s))
    lo = [v for r in results for v in r["ticks"]["lo"]]
    hi = [v for r in results for v in r["ticks"]["hi"]]
    cover = sum(1 for a_, b_, t_ in zip(lo, hi, truth) if a_ - 0.05 <= t_ <= b_ + 0.05) / len(truth)
    width = sum(b_ - a_ for a_, b_ in zip(lo, hi)) / len(truth)
    summary["band"] = {"cover": cover, "width": width}
    print(f"\nlive band [elixir_low, elixir_high]: truth inside {100 * cover:.1f} % of ticks, mean width {width:.2f}")
    show = [n for n in ("before", "live", "sim_simple") if n in names]
    print("\nPer opponent deck (bias / MAE / est>=9 % / truth>=9 %):")
    print("| deck | matches | " + " | ".join(show) + " |")
    print("|---|---|" + "---|" * len(show))
    for arch in sorted({r["arch"] for r in results}):
        rs = [r for r in results if r["arch"] == arch]
        tr = [v for r in rs for v in r["ticks"]["truth"]]
        cells = []
        summary["by_arch"][arch] = {}
        for n in show:
            s = _stats([v for r in rs for v in r["ticks"][n]], tr)
            summary["by_arch"][arch][n] = s
            cells.append(f"{s['bias']:+.2f} / {s['mae']:.2f} / {100 * s['est_ge9']:.0f} / {100 * s['truth_ge9']:.0f}")
        print(f"| {arch} | {len(rs)} | " + " | ".join(cells) + " |")
    print(f"\nBy what happened in the last {RECENT_S:.0f} s (true plays; first match wins: spell, never-seen squad, unnamed, named only, quiet):")
    print("| last plays | ticks % | " + " | ".join(f"{n} bias / MAE" for n in show) + " |")
    print("|---|---|" + "---|" * len(show))
    causes = [c for r in results for c in _tick_cause(r)]
    for c in ("spell", "never_seen", "unnamed", "named_only", "quiet"):
        idx = [i for i, x in enumerate(causes) if x == c]
        if not idx:
            continue
        tr = [truth[i] for i in idx]
        cells = []
        summary["by_cause"][c] = {"share": len(idx) / len(truth)}
        for n in show:
            est = [v for r in results for v in r["ticks"][n]]
            s = _stats([est[i] for i in idx], tr)
            summary["by_cause"][c][n] = s
            cells.append(f"{s['bias']:+.2f} / {s['mae']:.2f}")
        print(f"| {c} | {100 * len(idx) / len(truth):.1f} | " + " | ".join(cells) + " |")
    print("\nBy game phase:")
    print("| phase | ticks % | " + " | ".join(f"{n} bias / MAE" for n in show) + " |")
    print("|---|---|" + "---|" * len(show))
    ts = [v for r in results for v in r["ticks"]["t"]]
    for label, t0, t1 in (("0-60 s", 0, 60), ("60-120 s", 60, 120), ("120-180 s (x2)", 120, 180), ("180 s+ (overtime)", 180, 1e9)):
        idx = [i for i, t in enumerate(ts) if t0 <= t < t1]
        if not idx:
            continue
        tr = [truth[i] for i in idx]
        cells = []
        summary["by_phase"][label] = {}
        for n in show:
            est = [v for r in results for v in r["ticks"][n]]
            s = _stats([est[i] for i in idx], tr)
            summary["by_phase"][label][n] = s
            cells.append(f"{s['bias']:+.2f} / {s['mae']:.2f}")
        print(f"| {label} | {100 * len(idx) / len(truth):.1f} | " + " | ".join(cells) + " |")
    # where the opponent's elixir really went, against what the live model charged
    spent = sum(r["spent"] for r in results)
    cat: dict = {}
    for r in results:
        for p in r["plays"]:
            cat[p["seen"]] = cat.get(p["seen"], 0.0) + p["cost"]
    n_plays = sum(len(r["plays"]) for r in results)
    print(f"\nTrue opponent spend: {spent:.0f} elixir in {n_plays} plays, leaked at the cap {sum(r['leaked'] for r in results):.0f}.")
    print("| what perception got of the play | elixir | share % |")
    print("|---|---|---|")
    for k in ("named", "unnamed", "never_seen", "spell"):
        print(f"| {k} | {cat.get(k, 0.0):.0f} | {100 * cat.get(k, 0.0) / max(1.0, spent):.1f} |")
    summary["spend"] = {"total": spent, **cat}
    for n in ("before", "live", "o_spells", "o_typed", "o_both"):
        if results and n in results[0]["charged"]:
            ch = sum(r["charged"][n] for r in results)
            print(f"charged by {n}: {ch:.0f} elixir ({100 * ch / max(1.0, spent):.1f} % of the true spend)")
            summary.setdefault("charged", {})[n] = ch
    return summary


# ---- live archive (no ground truth) ------------------------------------------------------------------------------------------------
def live_matches(n: int, skip: int = 0) -> list:
    """The last `n` archived matches the executor played (state/matches/*/*: units.jsonl as the recorder fed it, timeline.jsonl for the
    game clock), one per wall_start, oldest first."""
    found, seen = [], set()
    for pile in ("loss", "unknown", "win"):
        for d in (ROOT / "state" / "matches" / pile).glob("*"):
            try:
                sm = json.loads((d / "summary.json").read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            ex = sm.get("executor") or {}
            if not ex.get("plays") or ex["plays"] == ex.get("dry_run_batches") or not (d / "units.jsonl").exists():
                continue
            key = round(sm.get("wall_start") or 0)
            if key in seen:
                continue
            seen.add(key)
            found.append((d.name, d))
    found = sorted(found)
    return [d for _, d in found[max(0, len(found) - skip - n):len(found) - skip]]


def _jsonl(path: Path) -> list:
    out = []
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                try:
                    out.append(json.loads(line))
                except ValueError:
                    pass
    except OSError:
        pass
    return out


def live_replay(args) -> dict:
    """One archived match through the working-tree model and (optionally) the baseline file. What can be said without ground truth:
    how high the estimate sits, and how often a NAMED play cost more than the estimate held just before it (then the estimate was
    provably too LOW at that moment: a player cannot spend what they do not have)."""
    d, baseline_file = args
    from clash_recorder import cards as RC
    from clash_recorder.opponent import estimate_clock_offset
    d = Path(d)
    kb = RC.load()
    units = _jsonl(d / "units.jsonl")
    tl = [r for r in _jsonl(d / "timeline.jsonl") if r.get("elixir") is not None]
    clocks = [e for e in _jsonl(d / "events.jsonl") if e.get("type") == "deploy_clock"]
    if len(units) < 40 or not tl:
        return {}
    offset = estimate_clock_offset([(r["t"], r.get("elixir_frac", r["elixir"])) for r in tl if r["t"] <= 25.0])
    classes = {"live": _load_model_class(None)}
    if baseline_file:
        classes["before"] = _load_model_class(baseline_file)
    out = {"name": d.name}
    for name, cls in classes.items():
        m = cls(kb, clock_offset_s=offset)
        est, fed_t, k = [], -1e9, 0
        for r in units:
            t = float(r["t"])
            if t - fed_t < FEED_S:
                continue
            fed_t = t
            while k + 1 < len(tl) and tl[k + 1]["t"] <= t:
                k += 1
            st = {"t": t, "friendly_units": [u for u in r["units"] if u.get("team") == "friendly"], "towers_abs": tl[k].get("towers_abs")}
            feed(m, st, [u for u in r["units"] if u.get("team") == "enemy"])
            est.append(round(m.mid, 1))
        named = [dp for dp in m.deploys if dp["typed"] and dp["assumed_cost"] > 0]
        dur = float(units[-1]["t"]) + offset
        budget = 5.0 + min(dur, 120.0) / 2.8 + max(0.0, min(dur, 240.0) - 120.0) / 1.4 + max(0.0, dur - 240.0) / 0.93
        hit = sum(1 for c in clocks if any(abs(dp["t"] + 1.0 - c["t"]) <= 2.5 and abs(dp["x"] - c["x"]) <= 80 and abs(dp["y"] - c["y"]) <= 80
                                           for dp in m.deploys))
        out[name] = {"n": len(est), "sum": sum(est), "ge9": sum(1 for e in est if e >= 9.0), "le3": sum(1 for e in est if e <= 3.0),
                     "named": len(named), "over": sum(1 for dp in named if dp["assumed_cost"] > dp.get("had", 10.0) + 0.5),
                     "slack": sum(dp.get("had", 10.0) - dp["assumed_cost"] for dp in named), "deploys": len(m.deploys),
                     "charged": m.charged, "budget": budget, "clocks": len(clocks), "clock_hit": hit}
    return out


def live_report(n: int, baseline_file, procs: int, skip: int = 0) -> None:
    dirs = live_matches(n, skip)
    jobs = [(str(d), baseline_file) for d in dirs]
    if procs > 1:
        with Pool(procs) as pool:
            res = [r for r in pool.map(live_replay, jobs, chunksize=2) if r]
    else:
        res = [r for r in map(live_replay, jobs) if r]
    if not res:
        print("no archived matches found")
        return
    print(f"# live archive replay: {len(res)} matches, {res[0]['name']} .. {res[-1]['name']} (no ground truth; fed every {FEED_S} s)")
    print("| model | samples | mean est | est>=9 % | est<=3 % | plays charged / match | named plays | named plays they could not afford % | "
          "mean (held - cost) at named plays | charged / regenerated | deploy clocks with a play % |")
    print("|---|---|---|---|---|---|---|---|---|---|---|")
    for name in ("before", "live"):
        rs = [r[name] for r in res if name in r]
        if not rs:
            continue
        tot = {k: sum(r[k] for r in rs) for k in rs[0]}
        print(f"| {name} | {tot['n']} | {tot['sum'] / tot['n']:.2f} | {100 * tot['ge9'] / tot['n']:.1f} | {100 * tot['le3'] / tot['n']:.1f} | "
              f"{tot['deploys'] / len(rs):.1f} | {tot['named']} | {100 * tot['over'] / max(1, tot['named']):.1f} | "
              f"{tot['slack'] / max(1, tot['named']):+.2f} | {tot['charged'] / tot['budget']:.2f} | "
              f"{100 * tot['clock_hit'] / max(1, tot['clocks']):.1f} |")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--archs", default="bot,swarm,beatdown,hogcycle,bait,hog26,lavaloon,golem,logbait,midladder")
    ap.add_argument("--seeds", type=int, default=8)
    ap.add_argument("--seed0", type=int, default=7000)
    ap.add_argument("--procs", type=int, default=3)
    ap.add_argument("--deck", default="today")
    ap.add_argument("--engine", default="advise")
    ap.add_argument("--baseline-file", default=None, help="a backup of opponent.py to report next to the working tree's class ('before')")
    ap.add_argument("--json", default=None, help="write the summary (and per-match play lists) here")
    ap.add_argument("--dump", default=None, help="write every match's ticks and true plays here (JSON lines)")
    ap.add_argument("--live", type=int, default=0, help="instead of simulating: replay the last N archived live matches (no ground truth)")
    ap.add_argument("--live-skip", type=int, default=0, help="with --live: leave out the newest K matches (an older, separate sample)")
    ap.add_argument("--frames", action="store_true", help="with --dump: also keep every fed sample (large), so replay() can re-run a model")
    args = ap.parse_args()
    if args.procs > 3:
        sys.exit("--procs is limited to 3 (the CPU is shared with a training run)")
    archs = [x for x in args.archs.split(",") if x]
    base = str(Path(args.baseline_file).resolve()) if args.baseline_file else None
    if args.live:
        live_report(args.live, base, args.procs, args.live_skip)
        return
    jobs = [(arch, seed, args.deck, base, args.engine, args.frames and bool(args.dump)) for arch in archs for seed in range(args.seed0, args.seed0 + args.seeds)]
    t0 = time.time()
    if args.procs > 1:
        with Pool(args.procs) as pool:
            results = pool.map(play_match, jobs, chunksize=1)
    else:
        results = [play_match(j) for j in jobs]
    print(f"# opp_elixir_bench: decks {','.join(archs)}; seeds {args.seed0}..{args.seed0 + args.seeds - 1}; our deck {args.deck}; our engine "
          f"{args.engine}; {time.time() - t0:.0f} s")
    names = (["before"] if base else []) + ["live", "sim_simple", "sim_noisy", "regen_only", "o_spells", "o_typed", "o_both"]
    summary = report(results, names)
    if args.json:
        Path(args.json).parent.mkdir(parents=True, exist_ok=True)
        Path(args.json).write_text(json.dumps({"args": vars(args), "summary": summary}, indent=1), encoding="utf-8")
    if args.dump:
        Path(args.dump).parent.mkdir(parents=True, exist_ok=True)
        with open(args.dump, "w", encoding="utf-8") as f:
            for r in results:
                f.write(json.dumps(r) + "\n")


if __name__ == "__main__":
    main()
