"""Build and validate the unit-recognition library (data/unit_sprites/) for clash_recorder.unit_types.UnitModel.

    python tools/build_unit_sprites.py build      # catalog.json + gold_features.npz (features of the hand-labelled crops)
    python tools/build_unit_sprites.py validate   # leave-one-group-out evaluation, parameter fit, writes model.json + report
    python tools/build_unit_sprites.py            # both

Inputs (all in this repository): data/unit_sprites/gold/<label>/*.png + labels.json (hand labels of real crops, provenance in
the file), data/card_art/ (card art, weak fallback), data/cards_all.json + data/micro_rules.json (stats), and for the
motion/count evidence the units logs state/matches/*/*/units.jsonl. Each saved crop in state/unit_crops is linked back to the
detection it was cut from by replaying recorder.py's crop-saving rule (cell = x//30, y//30, t//4 per run, 300 per run); a
link is accepted only when the reconstructed file name (run, match, t, running index) exists, 1830 of 1888 do.

Evaluation protocol: "leave one group out": when a crop is classified, every gold crop of the same (run, match, 30 s) is
left out of the example set and of the class-frequency prior, so neighbouring frames of one unit never vouch for each other.
It is NOT an independent test set: the crops come from the same 12 recorder runs (Training Camp bots and low-level ladder),
the same arenas and the same few opponents. Read the numbers as "works across matches of this account", not "works on all
cards".
"""
from __future__ import annotations

import collections
import glob
import json
import math
import os
import re
import sys
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from clash_recorder.unit_sprites import SPRITES, GoldLibrary, load_catalog  # noqa: E402
from clash_recorder.unit_types import UnitModel, UnitTrackBuilder  # noqa: E402

GRID_BETA = (10.0, 15.0, 22.0, 30.0, 40.0)


def build() -> None:
    cat = load_catalog(ROOT)
    out = {
        "note": "Troop and building cards with the stats unit recognition uses; built by tools/build_unit_sprites.py",
        "sources": ["data/cards_all.json (RoyaleAPI cr-api-data, 2023-10-18)", "data/micro_rules.json", "data/card_art/manifest.json"],
        "cards": cat,
        "stats_missing": [c["name"] for c in cat if not c["stats"]],
    }
    SPRITES.mkdir(parents=True, exist_ok=True)
    (SPRITES / "catalog.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
    g = GoldLibrary(SPRITES, use_cache=False)
    g.save_cache()
    n_art = sum(1 for c in cat if (ROOT / "data" / "card_art" / f"{c['slug']}.png").exists())
    print(f"catalog: {len(cat)} cards ({n_art} with card art, {len(out['stats_missing'])} without stats); gold crops: {len(g.names)}")


# ---------------------------------------------------------------------------------------------------------------------
def link_crops() -> dict[str, tuple]:
    """crop file name -> (units.jsonl path, row index, unit index), by replaying recorder.py's crop-saving rule."""
    runs: dict[str, list] = collections.defaultdict(list)
    for f in glob.glob(str(ROOT / "state" / "matches" / "*" / "*" / "units.jsonl")):
        m = re.match(r"(\d{8}-\d{6})_m(\d+)", os.path.basename(os.path.dirname(f)))
        if m:
            runs[m.group(1)].append((int(m.group(2)), f))
    existing = {os.path.basename(p) for p in glob.glob(str(ROOT / "state" / "unit_crops" / "*.png"))}
    out = {}
    for run, ms in runs.items():
        seen: set = set()
        saved = 0
        for _, f in sorted(ms):
            for ri, line in enumerate(open(f, encoding="utf-8")):
                r = json.loads(line)
                t = r["t"]
                for ui, d in enumerate(r["units"]):
                    if d["team"] != "enemy":
                        continue
                    cell = (int(d["x"] // 30), int(d["y"] // 30), int(t // 4))
                    if cell not in seen and saved < 300:
                        seen.add(cell)
                        saved += 1
                        fn = f"{run}_m{r['match']}_t{int(t * 10):05d}_{saved}.png"
                        if fn in existing:
                            out[fn] = (f, ri, ui)
    return out


def match_tracks(path: str) -> tuple[dict, dict]:
    """Run the track builder over one units.jsonl. Returns (tracks, {(row, unit): (track_id, cluster_n at that time)})."""
    tb = UnitTrackBuilder(forget_s=1e9)
    at: dict = {}
    for ri, line in enumerate(open(path, encoding="utf-8")):
        r = json.loads(line)
        us = r["units"]
        tb.update(r["t"], us)
        for ui, u in enumerate(us):
            if "track_id" in u:
                at[(ri, ui)] = (u["track_id"], tb.tracks[u["track_id"]]["cluster_n"], r["t"])
    return tb.tracks, at


def load_samples(gold: GoldLibrary) -> list[dict]:
    links = link_crops()
    cache: dict = {}
    samples = []
    for k, lab, grp in zip(gold.names, gold.labels, gold.groups):
        fn = os.path.basename(k)
        s = {"key": k, "label": lab, "group": grp, "img": cv2.imread(str(gold.root / "gold" / k)), "track": None}
        if fn in links:
            path, ri, ui = links[fn]
            if path not in cache:
                cache[path] = match_tracks(path)
            tracks, at = cache[path]
            if (ri, ui) in at:
                tid, cn, t = at[(ri, ui)]
                s["track"] = {"points": list(tracks[tid]["points"]), "t": t, "cluster_n": cn, "id": tid}
        samples.append(s)
    return samples


# ---------------------------------------------------------------------------------------------------------------------
def card_labels(model: UnitModel) -> dict[str, set]:
    """label -> set of card names whose sprite that label stands for (the family)."""
    out: dict[str, set] = collections.defaultdict(set)
    for c, lab in model.label_of.items():
        if lab:
            out[lab].add(c)
    return out


def run_eval(model: UnitModel, samples: list[dict], mode: str, uniform_prior: bool = False) -> list[dict]:
    """mode: 'app' (one crop), 'birth' (+ count at birth, motion up to the crop time), 'track' (+ whole-track motion)."""
    fam = card_labels(model)
    rows = []
    for s in samples:
        if s["img"] is None or s["label"] == "?":
            continue
        tr = {"crops": [s["img"]], "points": []}
        kw = {"exclude": {s["group"]}, "uniform_prior": uniform_prior}
        if mode != "app" and s["track"]:
            tr["cluster_n"] = s["track"]["cluster_n"]
            tr["points"] = s["track"]["points"]
            if mode == "birth":
                kw["upto"] = s["track"]["t"]
        r = model.posterior(tr, top_k=len(model.cards), **kw)
        truth = fam.get(s["label"], set())
        pm = {n: p for n, p in r["candidates"]}
        rows.append({"key": s["key"], "label": s["label"], "r": r, "truth": truth, "p_truth": sum(pm.get(n, 0.0) for n in truth),
                     "has_track": s["track"] is not None})
    return rows


def summarize(rows: list[dict]) -> dict:
    """Top-1 accuracy over real-card labels (junk class counted separately), per class, confusions, log loss, calibration."""
    cards = [r for r in rows if r["label"] != "not_a_unit"]
    junk = [r for r in rows if r["label"] == "not_a_unit"]
    per: dict = collections.defaultdict(lambda: [0, 0, 0])      # right, wrong, abstained  (top-1 reported only above floor)
    top1: dict = collections.defaultdict(lambda: [0, 0])        # forced top-1 right/total
    conf: collections.Counter = collections.Counter()
    ll, bins = [], collections.defaultdict(lambda: [0, 0.0, 0])
    for r in cards:
        t1 = r["r"]["top1"] if r["r"]["candidates"] else None
        ok1 = t1 in r["truth"]
        top1[r["label"]][0] += ok1
        top1[r["label"]][1] += 1
        if not ok1:
            conf[(r["label"], t1)] += 1
        best = r["r"]["type"]
        if best is None:
            per[r["label"]][2] += 1
        elif best in r["truth"]:
            per[r["label"]][0] += 1
        else:
            per[r["label"]][1] += 1
        ll.append(-math.log(max(r["p_truth"], 1e-6)))
        b = min(int(r["r"]["type_p"] * 10), 9)
        bins[b][0] += 1
        bins[b][1] += r["r"]["type_p"]
        bins[b][2] += ok1
    n = len(cards)
    tot_ok = sum(v[0] for v in top1.values())
    in_top3 = sum(1 for r in cards if any(c in r["truth"] for c, _ in r["r"]["candidates"][:3]))
    ece = sum(abs(v[1] / v[0] - v[2] / v[0]) * v[0] for v in bins.values()) / max(n, 1)
    decided = sum(v[0] + v[1] for v in per.values())
    return {
        "n": n, "top1": tot_ok / n, "top3": in_top3 / n, "log_loss": float(np.mean(ll)),
        "ece": ece, "abstain_rate": sum(v[2] for v in per.values()) / n,
        "precision_when_named": (sum(v[0] for v in per.values()) / decided) if decided else None,
        "per_class": {k: {"top1": f"{v[0]}/{v[1]}", "named_right": per[k][0], "named_wrong": per[k][1], "abstained": per[k][2]}
                      for k, v in sorted(top1.items())},
        "confusions": [(a, b, c) for (a, b), c in conf.most_common(12)],
        "reliability": {f"{b / 10:.1f}-{(b + 1) / 10:.1f}": {"n": v[0], "mean_p": round(v[1] / v[0], 3), "acc": round(v[2] / v[0], 3)}
                        for b, v in sorted(bins.items())},
        "junk_rejected": f"{sum(1 for r in junk if r['r']['type'] is None)}/{len(junk)}" if junk else None,
    }


def art_simulation(model: UnitModel, samples: list[dict]) -> dict:
    """How good is the card-art fallback? Hide each real label's crops, classify its crops from card art alone."""
    fam = card_labels(model)
    res: dict = {}
    allr = []
    for lab in sorted(fam):
        if lab in ("Tombstone",):
            continue
        ss = [s for s in samples if s["label"] == lab and s["img"] is not None]
        if len(ss) < 10:
            continue
        ranks, pt = [], []
        for s in ss:
            r = model.posterior({"crops": [s["img"]], "points": []}, top_k=len(model.cards), exclude={s["group"]},
                                hide_labels={lab}, uniform_prior=True)
            order = [n for n, _ in r["candidates"]]
            truth = fam[lab]
            rk = min((order.index(n) for n in truth if n in order), default=len(model.cards))
            ranks.append(rk)
            pt.append(sum(p for n, p in r["candidates"] if n in truth))
        res[lab] = {"n": len(ss), "top1": float(np.mean([r == 0 for r in ranks])), "top5": float(np.mean([r < 5 for r in ranks])),
                    "top10": float(np.mean([r < 10 for r in ranks])), "median_rank": int(np.median(ranks)),
                    "mean_p_truth": float(np.mean(pt))}
        allr += ranks
    res["_all"] = {"n": len(allr), "top1": float(np.mean([r == 0 for r in allr])), "top5": float(np.mean([r < 5 for r in allr])),
                   "top10": float(np.mean([r < 10 for r in allr])), "chance_top1": 1 / len(model.cards),
                   "mean_p_truth": float(np.mean([res[k]["mean_p_truth"] for k in res if not k.startswith("_")]))}
    return res


def motion_report(samples: list[dict], model: UnitModel) -> dict:
    """Measured cruise speed per class (tracks that contain a hand-labelled crop) against the catalogue speed."""
    from clash_recorder.unit_types import track_motion
    by: dict = collections.defaultdict(list)
    cross: dict = collections.defaultdict(list)
    cn: dict = collections.defaultdict(list)
    for s in samples:
        if s["track"] is None or s["label"] in ("?", "not_a_unit"):
            continue
        mo = track_motion(s["track"]["points"])
        if mo["n_windows"] >= 3:
            by[s["label"]].append(mo["cruise"])
        if mo["crossing"]:
            cross[s["label"]].append(mo["crossing"]["off_bridge_tiles"])
        cn[s["label"]].append(s["track"]["cluster_n"])
    out = {}
    for lab in sorted(set(by) | set(cn)):
        c = model.by_name.get(lab) or model.by_name.get(next(iter(card_labels(model).get(lab, [lab])), lab))
        v = by.get(lab, [])
        out[lab] = {"n_tracks_speed": len(v), "cruise_median": round(float(np.median(v)), 2) if v else None,
                    "cruise_p25_p75": [round(float(np.percentile(v, 25)), 2), round(float(np.percentile(v, 75)), 2)] if v else None,
                    "catalog_speed": c["speed"] if c else None,
                    "river_crossings_off_bridge": f"{sum(1 for x in cross.get(lab, []) if x > 2.0)}/{len(cross.get(lab, []))}",
                    "cluster_n_at_birth": dict(sorted(collections.Counter(cn[lab]).items())) if cn[lab] else None,
                    "catalog_count": c["count"] if c else None}
    return out


def label_card(model: UnitModel, lab: str):
    c = model.by_name.get(lab)
    if c is None:
        fam = card_labels(model).get(lab)
        c = model.by_name[sorted(fam)[0]] if fam else None
    return c


def fit_track_params(samples: list[dict], model: UnitModel) -> dict:
    """Fit the motion / river / count parameters from the labelled crops whose tracks are known."""
    from clash_recorder.unit_types import STILL_SPEED, count_likelihood, track_motion
    ratios, still, tot_troop, off_f, n_f, off_g, n_g = [], 0, 0, 0, 0, 0, 0
    rows = []
    for s in samples:
        if s["track"] is None or s["label"] in ("?", "not_a_unit"):
            continue
        c = label_card(model, s["label"])
        if c is None:
            continue
        mo = track_motion(s["track"]["points"])
        if c["kind"] == "troop" and mo["n_windows"] >= 3 and mo["cruise"] is not None:
            tot_troop += 1
            still += mo["cruise"] < STILL_SPEED
            if c["speed"] and mo["cruise"] >= STILL_SPEED:
                ratios.append(mo["cruise"] / c["speed"])
        if mo["crossing"]:
            off = mo["crossing"]["off_bridge_tiles"] > 2.0
            if c["flying"]:
                n_f += 1
                off_f += off
            else:
                n_g += 1
                off_g += off
        rows.append((s["track"]["cluster_n"], c["count"]))
    lr = np.log(np.array(ratios))
    bias = float(np.exp(np.median(lr)))
    sigma = float(1.4826 * np.median(np.abs(lr - np.median(lr))))
    best = None
    for q in (0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9):
        for g in (0.2, 0.3, 0.4, 0.5, 0.6, 0.7):
            ll = sum(math.log(max(count_likelihood(n, k, q, g), 1e-4)) for n, k in rows)
            if best is None or ll > best[0]:
                best = (ll, q, g)
    return {"speed_bias": round(bias, 2), "speed_sigma": round(max(sigma, 0.25), 2), "p_still": round((still + 1) / (tot_troop + 2), 2),
            "p_off_fly": round((off_f + 1) / (n_f + 2), 2), "p_off_ground": round((off_g + 1) / (n_g + 2), 3),
            "q_detect": best[1], "g_extra": best[2],
            "_fit": {"speed_ratio_tracks": len(ratios), "troop_tracks": tot_troop, "crossings_fly": n_f, "crossings_ground": n_g,
                     "count_rows": len(rows)}}


def fit_and_validate() -> dict:
    gold = GoldLibrary(SPRITES)
    samples = load_samples(gold)
    report: dict = {"n_gold": len(samples), "n_with_track": sum(1 for s in samples if s["track"])}

    def cached_model(params):
        m = UnitModel(SPRITES, ROOT, params)
        cache: dict = {}
        orig = m.label_scores

        def cached(feats, exclude=None):
            k = (feats[0]["hist"].tobytes(), tuple(sorted(exclude)) if exclude else ())
            if k not in cache:
                cache[k] = orig(feats, exclude)
            return cache[k]
        m.label_scores = cached
        return m

    def objective(m):
        """Appearance + prior log loss with all real crops visible (art cards are distractors) PLUS the log loss of the card-art
        fallback when a class is hidden: the two pull the art parameters in opposite directions."""
        main = summarize(run_eval(m, samples, "app"))
        art = art_simulation(m, samples)["_all"]
        return main["log_loss"] + (-math.log(max(art["mean_p_truth"], 1e-3))), main, art
    trials = []
    best = None
    models = {w: cached_model({"w_hog": w}) for w in (0.5, 1.0)}
    for w_hog, m in models.items():
        for beta in (10.0, 15.0, 22.0, 30.0, 40.0):
            for mix in (0.0, 0.5):
                for a_unseen, gamma, cap in ((0.5, 0.0, 0.0), (0.5, 2.0, 0.1), (0.45, 2.0, 0.1), (0.45, 5.0, 0.15), (0.55, 2.0, 0.1), (0.4, 5.0, 0.3)):
                    m.params.update({"beta": beta, "prior_mix": mix, "a_unseen": a_unseen, "gamma_art": gamma, "art_cap": cap})
                    obj, main, art = objective(m)
                    trials.append({"w_hog": w_hog, "beta": beta, "prior_mix": mix, "a_unseen": a_unseen, "gamma_art": gamma, "art_cap": cap,
                                   "objective": round(obj, 3), "main_log_loss": round(main["log_loss"], 3), "main_top1": round(main["top1"], 3),
                                   "art_top5": round(art["top5"], 3), "art_p_truth": round(art["mean_p_truth"], 3)})
                    if best is None or obj < best[0]:
                        best = (obj, dict(w_hog=w_hog, beta=beta, prior_mix=mix, a_unseen=a_unseen, gamma_art=gamma, art_cap=cap))
    report["grid_best10"] = sorted(trials, key=lambda t: t["objective"])[:10]
    report["chosen"] = {**best[1], "criterion": "lowest [log loss with all real crops visible + log loss of the art fallback with the class hidden], leave-one-group-out"}
    model = cached_model(best[1])
    art_sim = art_simulation(model, samples)
    report["art_fallback"] = art_sim
    fitted = fit_track_params(samples, model)
    report["track_params_fit"] = fitted
    model.params.update({k: v for k, v in fitted.items() if not k.startswith("_")})
    report["motion_and_count_measured"] = motion_report(samples, model)
    # final evaluation under three evidence levels
    for mode in ("app", "birth", "track"):
        rows = run_eval(model, samples, mode)
        report[f"eval_{mode}"] = summarize(rows)
    rows_u = run_eval(model, samples, "track", uniform_prior=True)
    report["eval_track_uniform_prior"] = summarize(rows_u)
    # abstention floor: precision vs coverage on the full-evidence mode
    rows = run_eval(model, samples, "track")
    curve = []
    for thr in (0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9):
        cards = [r for r in rows if r["label"] != "not_a_unit"]
        named = [r for r in cards if r["r"]["type_p"] >= thr]
        curve.append({"floor": thr, "coverage": round(len(named) / len(cards), 3),
                      "precision": round(sum(r["r"]["top1"] in r["truth"] for r in named) / max(len(named), 1), 3)})
    report["abstain_curve_track"] = curve
    # unknown / ambiguous crops: how often does the model refuse
    amb = [s for s in samples if s["label"] == "?" and s["img"] is not None]
    ab = 0
    for s in amb:
        r = model.posterior({"crops": [s["img"]], "points": []}, exclude={s["group"]})
        ab += r["type"] is None
    report["ambiguous_crops_abstained"] = f"{ab}/{len(amb)}"
    # old typer on the same labelled crops, for comparison
    from clash_recorder.unit_types import UnitTyper
    old = UnitTyper(ROOT / "exemplars_units")
    fam = card_labels(model)
    ok = wrong = none = 0
    for s in samples:
        if s["img"] is None or s["label"] in ("?", "not_a_unit"):
            continue
        r, _ = old.classify(s["img"], exclude_key=os.path.basename(s["key"]))
        if r is None:
            none += 1
        elif r in fam.get(s["label"], {s["label"]}) or r == s["label"]:
            ok += 1
        else:
            wrong += 1
    report["old_colour_typer_same_crops"] = {"right": ok, "wrong": wrong, "unnamed": none,
                                             "note": "old typer sees only 8 classes, so Valkyrie/Musketeer crops can never be right"}
    params = {k: (round(v, 4) if isinstance(v, float) else v) for k, v in model.params.items()}
    (SPRITES / "model.json").write_text(json.dumps({"params": params, "validation": report}, indent=1, default=str), encoding="utf-8")
    return report


def main() -> None:
    cmd = sys.argv[1] if len(sys.argv) > 1 else "all"
    if cmd in ("build", "all"):
        build()
    if cmd in ("validate", "all"):
        rep = fit_and_validate()
        for k in ("chosen", "track_params_fit", "ambiguous_crops_abstained", "old_colour_typer_same_crops"):
            print(k, json.dumps(rep[k], default=str)[:600])
        for mode in ("app", "birth", "track", "track_uniform_prior"):
            e = rep[f"eval_{mode}"]
            print(mode, {k: (round(v, 3) if isinstance(v, float) else v) for k, v in e.items()
                         if k in ("n", "top1", "top3", "log_loss", "ece", "abstain_rate", "precision_when_named", "junk_rejected")})
        print("per class (track):", json.dumps(rep["eval_track"]["per_class"]))
        print("confusions:", rep["eval_track"]["confusions"])
        print("abstain curve:", rep["abstain_curve_track"])
        print("motion:", json.dumps(rep["motion_and_count_measured"]))


if __name__ == "__main__":
    main()
