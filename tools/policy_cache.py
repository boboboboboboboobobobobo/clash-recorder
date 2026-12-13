"""Decision states + the rules' (advise.advise) decision on each, for training / evaluating brain_policy. Saved data only.

    python tools/policy_cache.py [--matches N] [--every S]     # writes state/brain/policy_cache.pkl

Uses tools/eval_bot.py as is (its pinned, open-loop advisor replay): every --every s of each bot match the recorder state is rebuilt and the
current advisor is run on it. Per state also: the real net tower damage in the next 12 / 20 s (eval_bot Match.net_outcome) and the match
result (from the archive pile). Nothing here touches the game.
"""
from __future__ import annotations

import argparse
import pickle
import shutil
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

import eval_bot as eb  # noqa: E402

OUT = ROOT / "state" / "brain" / "policy_cache.pkl"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--matches", type=int, default=0, help="most recent N bot matches (0 = all)")
    ap.add_argument("--every", type=float, default=1.0)
    ap.add_argument("--workers", type=int, default=10)
    a = ap.parse_args(argv)
    t0 = time.time()
    stats = eb.Stats(ROOT)
    ctx, evidence = eb.load_context(ROOT / "state", a.matches, a.every, stats, lambda *x: print(*x, flush=True))
    print("states", sum(len(s) for _, s in ctx), "matches", len(ctx), "(%.0f s)" % (time.time() - t0), flush=True)
    k = max(1, min(a.workers, len(ctx)))
    chunks = [[{"name": m.name, "states": s} for i, (m, s) in enumerate(ctx) if i % k == j] for j in range(k)]
    tmp = Path(tempfile.mkdtemp(prefix="policy_cache_"))
    try:
        dec = eb.run_advisor(ROOT, chunks, tmp, "cur")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    out = []
    for m, states in ctx:
        d = dec.get(m.name) or []
        if len(d) != len(states):
            continue
        res = m.dir.parent.name
        out.append({"name": m.name, "win": 1.0 if res == "win" else 0.0 if res == "loss" else None, "states": states, "rules": d,
                    "net12": [m.net_outcome(s["t"], 12.0) for s in states], "net20": [m.net_outcome(s["t"], 20.0) for s in states],
                    "actual": [m.actual_choice(s["t"], a.every) for s in states]})
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with open(OUT, "wb") as f:
        pickle.dump({"every": a.every, "matches": out, "ctx": ctx, "evidence": evidence}, f)
    print("wrote", OUT, "matches", len(out), "(%.0f s)" % (time.time() - t0))
    return 0


if __name__ == "__main__":
    sys.exit(main())
