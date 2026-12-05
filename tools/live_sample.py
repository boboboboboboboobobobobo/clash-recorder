"""Sample state/latest.json for N seconds during a match: per-stage medians/p90, loop, fps, state age when read."""
import json, sys, time
from pathlib import Path

p = Path(__file__).resolve().parent.parent / "state" / "latest.json"
secs = float(sys.argv[1]) if len(sys.argv) > 1 else 120
out = sys.argv[2] if len(sys.argv) > 2 else None
rows, ages, seen = [], [], None
end = time.time() + secs
while time.time() < end:
    try:
        s = json.loads(p.read_bytes())
    except Exception:
        time.sleep(0.005); continue
    w = s.get("wall")
    now = time.time()
    if s.get("in_match") and w is not None:
        ages.append((now - w) * 1000)
        if w != seen:
            seen = w
            rows.append(s)
    time.sleep(0.01)


def q(xs, f):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(len(xs) * f))] if xs else float("nan")


res = {"n_states": len(rows), "age_med": q(ages, .5), "age_p90": q(ages, .9)}
for k in ("loop_ms", "fps", "latency_ms", "frame_age_ms"):
    xs = [r[k] for r in rows if r.get(k) is not None]
    res[k] = (q(xs, .5), q(xs, .9))
stages = {}
for r in rows:
    for k, v in (r.get("timing_ms") or {}).items():
        stages.setdefault(k, []).append(v)
res["stages"] = {k: (round(q(v, .5), 2), round(q(v, .9), 2)) for k, v in stages.items()}
if rows:
    span = rows[-1]["wall"] - rows[0]["wall"]
    res["fps_states"] = round(len(rows) / span, 1) if span > 0 else None
print(json.dumps(res, indent=1))
if out:
    Path(out).write_text(json.dumps(res, indent=1))
