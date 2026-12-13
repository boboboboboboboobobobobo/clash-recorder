"""Simulated placement labels for brain_place2: every legal tile of a card, scored in the crsim arena.

    python tools/place2_data.py [--cache state/brain/policy_cache.pkl] [--out state/brain/place2_labels.pkl] [--procs 10] [--hold-every 4]

Samples, per cached match:
  * every state where a troop / building card was really played (cache "actual"): that card
  * every --hold-every-th state with enemies worth >= 2 elixir on our half where we held: one affordable troop / building card (seeded)
Each sample: the card, the legal tiles (brain_place2.legal_tiles) and the margin over HOLD of the card on each tile (tools/sim_label
option_margins: crsim rollout 9 s, elixir units, clip +-30).
Output: {match name: [(state index, card, tiles, margins float32), ...]}.
"""
from __future__ import annotations

import argparse
import json
import multiprocessing as mp
import pickle
import random
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tools")]

_KB = None
ALT_CARD = False      # --alt: for each real play, also another affordable troop / building card of the hand (more card x situation pairs)
ALT_ONLY = False      # --alt-only: only those alternates (and holds with --hold-every 1), to extend an existing label set


def _kb():
    global _KB
    if _KB is None:
        _KB = json.loads((ROOT / "cards.json").read_text(encoding="utf-8"))
    return _KB


def samples_of(m: dict, hold_every: int, kb: dict) -> list:
    import brain_feats as bf
    import brain_policy as bp
    rng = random.Random(m["name"])
    out = []
    k_hold = 0
    for i, (s, a) in enumerate(zip(m["states"], m["actual"])):
        hand = bp._hand(s)
        el = float(s.get("elixir") or 0.0)
        aff = [h.get("card") for h in hand if bf.card_info(h.get("card"), kb)["kind"] != "spell" and float(h.get("cost") or 99) <= el + 1e-6]
        if a not in ("HOLD", "?", None):
            if bf.card_info(a, kb)["kind"] != "spell":
                if not ALT_ONLY:
                    out.append((i, a))
                others = [c for c in aff if c != a]
                if ALT_CARD and others:
                    out.append((i, rng.choice(others)))
            continue
        if ALT_ONLY and hold_every > 1:
            continue
        fr = bp.frame_of(s)
        v = sum(bf.unit_value(u.get("type"), kb) for u in fr["units"] if u.get("team") == "enemy" and u["y"] >= 430)
        if v >= 2.0 and aff:
            k_hold += 1
            if k_hold % hold_every == 0:
                out.append((i, rng.choice(aff)))
    return out


def _job(args):
    name, states, actual, hold_every, alt, alt_only = args
    global ALT_CARD, ALT_ONLY
    ALT_CARD, ALT_ONLY = alt, alt_only
    import brain_feats as bf
    import brain_place2 as P2
    import sim_label as sl
    sl.CLIP = 30.0
    kb = _kb()
    res = []
    for i, card in samples_of({"name": name, "states": states, "actual": actual}, hold_every, kb):
        st = states[i]
        try:
            fr = bf.frame_from_state(st)
            building = bool((P2.unit_desc(card) or P2.GENERIC)[9])
            tiles, xy = P2.legal_tiles(fr, building)
            cost = float(bf.card_info(card, kb)["cost"] or 3.0)
            opts = [None] + [{"card": card, "cost": cost, "slot": 0, "x": x, "y": y} for x, y in xy]
            mg = sl.option_margins(st, opts, kb)[1:]
            if sum(v is not None for v in mg) < 0.8 * len(mg):
                continue
            res.append((i, card, tiles, np.array([np.nan if v is None else v for v in mg], np.float32)))
        except Exception:  # noqa: BLE001
            continue
    return name, res


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cache", default=str(ROOT / "state" / "brain" / "policy_cache.pkl"))
    ap.add_argument("--out", default=str(ROOT / "state" / "brain" / "place2_labels.pkl"))
    ap.add_argument("--procs", type=int, default=10)
    ap.add_argument("--hold-every", type=int, default=4)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--alt", action="store_true")
    ap.add_argument("--alt-only", action="store_true")
    a = ap.parse_args(argv)
    global ALT_CARD, ALT_ONLY
    ALT_CARD, ALT_ONLY = a.alt or a.alt_only, a.alt_only
    cache = pickle.load(open(a.cache, "rb"))
    out = Path(a.out)
    done = pickle.load(open(out, "rb")) if out.exists() else {}
    ms = [m for m in cache["matches"][: a.limit or None] if m["name"] not in done]
    print("matches", len(ms), "already", len(done), flush=True)
    t0 = time.time()
    with mp.Pool(a.procs) as pool:
        for k, (name, res) in enumerate(pool.imap_unordered(_job, [(m["name"], m["states"], m["actual"], a.hold_every, ALT_CARD, ALT_ONLY) for m in ms])):
            done[name] = res
            if (k + 1) % 25 == 0 or k + 1 == len(ms):
                pickle.dump(done, open(out, "wb"))
                print("%d/%d  samples %d  %.0fs" % (k + 1, len(ms), sum(len(v) for v in done.values()), time.time() - t0), flush=True)
    pickle.dump(done, open(out, "wb"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
