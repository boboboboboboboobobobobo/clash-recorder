"""Cast and no-cast moments for Arrows / Fireball from the archived matches (saved data only).

    python tools/brain_spell_data.py      # writes state/brain/spell_rows.jsonl.gz

Casts: every Arrows / Fireball play of the executor log (aligned by tools/spell_value.spell_plays_by_match). Features: brain_spell.features on the
board just before the press (eval_bot.Match.state), units moved to the predicted landing. Labels: spell_value.measure_cast (elixir 'removed',
HEADLINE_DELAY) and our princess tower hit points lost in the next 10 s (eval_bot.Match.loss).
No-cast: every HOLD_EVERY_S, the spell in hand with the elixir for it, an enemy unit in our half or at the bridge, no spell of ours within
[-3, +10] s; aim = brain_spell.best_aim; removed = 0. Also stored: the advisor's own value (why text), cardlogic.arrows_ok at the landing,
the units in the radius at the landing (eval board-only baseline).
"""
from __future__ import annotations

import gzip
import json
import multiprocessing as mp
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

OUT = ROOT / "state" / "brain" / "spell_rows.jsonl.gz"
HOLD_EVERY_S = 2.0
H_S = 10.0
SPELLS = ("Arrows", "Fireball")
_G: dict = {}


def _init():
    import eval_bot as eb
    import spell_value as sv
    _G["eb"], _G["sv"] = eb, sv
    _G["stats"] = eb.Stats(ROOT)
    _G["walls"], _G["plays"] = eb.load_exec_plays(ROOT / "state")
    _G["geo"] = eb._slot_geometry()
    _G["ctx"] = sv.make_ctx()
    _G["kb"] = json.loads((ROOT / "cards.json").read_text(encoding="utf-8"))


def _clok(st, x, y, kb):
    try:
        import advise
        import cardlogic as cl
        ok, _ = cl.arrows_ok(st["enemy_units"], x, y, lead_s=None, predict=advise.predict_ground, kb=kb)
        return bool(ok)
    except Exception:  # noqa: BLE001
        return None


def match_rows(job) -> list:
    import brain_spell as bs
    mdir, casts = job
    eb, sv, ctx, kb = _G["eb"], _G["sv"], _G["ctx"], _G["kb"]
    m = eb.Match(Path(mdir), _G["stats"], _G["walls"], _G["plays"], _G["geo"])
    if not m.ok:
        return []
    ser = sv.tower_series(m.tl)
    rows = []
    taken = lambda t: m.loss("your_left", t, t + H_S) + m.loss("your_right", t, t + H_S)   # noqa: E731
    dealt = lambda t: m.loss("enemy_left", t, t + H_S) + m.loss("enemy_right", t, t + H_S)  # noqa: E731
    all_spell_t = [c["t"] for c in casts]
    for c in casts:
        if c["card"] not in SPELLS or c["t"] + H_S > m.t_end:
            continue
        st = m.state(c["t"] - 0.1, _G["stats"])
        if st is None:
            continue
        mc = sv.measure_cast(c, m.un, m.ut, m.tl, m.tt, ser, ctx["cost_of"], ctx["count_of"], ctx["hp_of"], ctx["dmg_of"], sv.HEADLINE_DELAY)
        if mc is None:
            continue
        f = bs.features(st, c["card"], (c["x"], c["y"]), kb)
        rows.append({"name": m.name, "kind": "cast", "spell": c["card"], "t": round(c["t"], 2), "x": round(c["x"], 1), "y": round(c["y"], 1),
                     "f": [round(float(v), 4) for v in f], "removed": mc["removed"], "n_dead": mc["n_dead"], "n_in": mc["n_in"],
                     "taken": round(taken(c["t"]), 1), "dealt": round(dealt(c["t"]), 1), "adv_value": sv.parse_why(c.get("why"))["value"],
                     "why_kind": sv.parse_why(c.get("why"))["kind"],
                     "clok": _clok(st, c["x"], c["y"], kb) if c["card"] == "Arrows" else None, "won": c.get("won")})
    t = 8.0
    while t + H_S < m.t_end:
        if not any(-3.0 <= (ct - t) <= H_S for ct in all_spell_t):
            st = m.state(t, _G["stats"])
            if st is not None and any(isinstance(u.get("y"), (int, float)) and u["y"] >= bs.RIVER_Y - 60 and not u.get("stale")
                                      for u in st["enemy_units"]):
                for h in st["hand"]:
                    sp = h.get("card")
                    if sp in SPELLS and (h.get("cost") or 9) <= st["elixir"]:
                        aim = bs.best_aim(st, sp, kb)
                        if aim is None:
                            continue
                        f = bs.features(st, sp, aim, kb)
                        rows.append({"name": m.name, "kind": "hold", "spell": sp, "t": round(t, 2), "x": round(aim[0], 1), "y": round(aim[1], 1),
                                     "f": [round(float(v), 4) for v in f], "removed": 0.0, "taken": round(taken(t), 1), "dealt": round(dealt(t), 1),
                                     "clok": _clok(st, aim[0], aim[1], kb) if sp == "Arrows" else None})
        t += HOLD_EVERY_S
    return rows


def main() -> int:
    import spell_value as sv
    jobs = [(str(mdir), casts) for mdir, _s, casts in sv.spell_plays_by_match()]
    print("matches with spell plays:", len(jobs), file=sys.stderr)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    n = {"cast": 0, "hold": 0}
    with mp.Pool(8, initializer=_init) as pool, gzip.open(OUT, "wt", encoding="utf-8") as f:
        for rows in pool.imap(match_rows, jobs, chunksize=2):
            for r in rows:
                f.write(json.dumps(r, separators=(",", ":")) + "\n")
                n[r["kind"]] += 1
    print("rows: %d casts, %d no-cast moments -> %s" % (n["cast"], n["hold"], OUT.relative_to(ROOT)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
