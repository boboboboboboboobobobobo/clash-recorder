"""Round 19: per-card scenario battery for both engines (advise.py and planner.py).

    python tools/card_battery.py [--engine advise|planner|both] [--json out.json] [--md notes/card_battery.md]
    CR_ROOT=<repo copy> python tools/card_battery.py ...      # run another copy (e.g. the round-18 code) for a before/after table

Each scenario builds recorder-format states (tests/test_round9.st shape) for an enemy that walks from its bank toward our tower at its data speed,
ticks the engine every 0.3 s with its memory kept (like play.py), and judges the FIRST play:
  bwc       building-targeting win condition (Giant, Golem, Hog Rider, Royal Giant, Balloon, Ram Rider, Battle Ram, Goblin Giant, Electro Giant,
            Elixir Golem, Lava Hound) x a building in hand (Goblin Cage, Tesla, Cannon, Inferno Tower, Bomb Tower, Tombstone, Goblin Hut) with
            Knight / Archers / Arrows: the building must be played (unless it cannot hit a flying win condition: then it must NOT be), on a tile that
            still pulls (advise.kite_judge from the attacker's position at the drop, landing 0.3 + 0.5 s later) inside the lane tower's range;
  save      the same with 1.0 elixir less than the building costs when the win condition crosses: the engine must not spend a cheaper card first;
  bonly_def buildings-only troops in hand against a Mini P.E.K.K.A: none may be played as a defender;
  spell_troop spells in hand against a Knight: a spell lands within 3 tiles of an enemy, never on empty ground; no Rage / Clone / Mirror on the enemy;
  splash    swarms against a splash unit: no swarm dropped within 2.5 tiles of a ground splash attacker (air swarms: of an air-hitting splash one);
  ranged    ranged cards against a melee attacker: dropped at least 2.5 tiles from it;
  tank_bridge tanks in hand while an enemy push is on our side: no tank at the bridge (row <= 18) as the answer;
  spawner   spawner buildings with nothing on the board: not at the bridge (row >= 19), Furnace (a troop) behind the princess / king line;
  special   Log / Barbarian Barrel never at air units; Graveyard / Goblin Barrel / Miner / Goblin Drill at the enemy tower; Tornado / Freeze not on a
            lone cheap unit.
Nothing here is a live measurement: it checks that the decision and the tile are sensible for each card by its data."""
from __future__ import annotations

import argparse
import json
import math
import os
import sys
from pathlib import Path

ROOT = Path(os.environ.get("CR_ROOT") or Path(__file__).resolve().parent.parent)
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

import advise  # noqa: E402
from clash_recorder import tiles as T  # noqa: E402

KB = json.loads((ROOT / "cards.json").read_text(encoding="utf-8"))
WIN = {"left": 555, "top": 0, "width": 730, "height": 1200, "screen_w": 1920, "screen_h": 1200}
TW = {"your_left": 1.0, "your_right": 1.0, "enemy_left": 1.0, "enemy_right": 1.0}
BWC = ["Giant", "Golem", "Hog Rider", "Royal Giant", "Balloon", "Ram Rider", "Battle Ram", "Goblin Giant", "Electro Giant", "Elixir Golem", "Lava Hound"]
BLDS = ["Goblin Cage", "Tesla", "Cannon", "Inferno Tower", "Bomb Tower", "Tombstone", "Goblin Hut"]
AIR_BLDS = {"Tesla", "Inferno Tower"}
FLYING = {"Balloon", "Lava Hound"}
SPEED = {"Giant": 0.75, "Golem": 0.75, "Hog Rider": 2.0, "Royal Giant": 0.75, "Balloon": 1.0, "Ram Rider": 1.0, "Battle Ram": 1.0, "Goblin Giant": 1.0,
         "Electro Giant": 0.75, "Elixir Golem": 0.75, "Lava Hound": 0.75, "Mini P.E.K.K.A": 1.5, "Knight": 1.0, "Valkyrie": 1.0, "Wizard": 1.0,
         "Bomber": 1.0, "Baby Dragon": 1.5, "Executioner": 1.0, "Prince": 1.0, "Musketeer": 1.0, "Goblin Gang": 2.0, "Minions": 1.5, "Bowler": 0.75}
COST = {}


def _cost(name):
    if name not in COST:
        c = (KB["cards"].get(name) or {}).get("cost")
        if c is None and getattr(advise, "cl", None) is not None:
            c = advise.cl.cost_of(name, KB)
        COST[name] = float(c or 4)
    return COST[name]


def unit(name, col, row, lane, tid, speed=None, toward_tower=True):
    x, y = T.tile_to_ref(col, row)
    sp = SPEED.get(name, 1.0) if speed is None else speed
    tx, ty = T.tile_to_ref(3.0 if lane == "left" else 14.0, 25.0)
    d = math.hypot(tx - x, ty - y) or 1.0
    vy = sp * T.ROW_PITCH if toward_tower else 0.0
    vx = (tx - x) / d * sp * T.TILE_W * 0.3 if toward_tower else 0.0
    return {"team": "enemy", "x": round(x, 1), "y": round(y, 1), "type": name, "track_id": tid, "vx": round(vx, 1), "vy": round(vy, 1),
            "hp": 1.0, "stale": False, "type_p": 0.95}


def state(t, elixir, hand, enemies, friendly=()):
    return {"status": "ok", "in_match": True, "match": 1, "t": t, "elixir": elixir, "window": WIN,
            "hand": [{"slot": i, "state": "card", "card": n, "cost": None, "name_conf": 1.0} for i, n in enumerate(hand)],
            "towers": dict(TW), "opponent": {"elixir_high": 8, "elixir_est": 4.0}, "enemy_units": [dict(u) for u in enemies],
            "friendly_units": list(friendly)}


def engine_call(engine, s, mem):
    if engine == "advise":
        return advise.advise(s, KB, 1.0, mem)
    import planner
    return planner.plan(s, KB, 1.0, mem, budget_ms=60.0)


def walk(engine, hand, mk_enemies, elixir, t0=60.0, secs=8.0, dt=0.3, regen=1 / 2.8, until=None):
    """Tick the engine while the enemies walk; the first play (or, with `until`, the first play of that card, earlier plays spending elixir and
    leaving the hand like play.py) and the enemy positions then. mk_enemies(t) -> unit list at time t."""
    mem, el = {}, float(elixir)
    hand = list(hand)
    before = []
    last = -9.0
    for k in range(int(secs / dt)):
        en = mk_enemies(k * dt)
        s = state(t0 + k * dt, min(10.0, el), hand, en)
        out = engine_call(engine, s, mem) if k * dt - last >= 1.0 else {"action": "wait"}
        if out.get("action") == "play":
            p = (out.get("plan") or [out])[0]
            r = {"t": round(k * dt, 1), "card": p.get("card"), "to": p.get("to_ref"), "why": (out.get("why") or "")[:160], "enemies": en,
                 "elixir": round(el, 1), "before": before}
            if until is None or p.get("card") == until:
                return r
            before.append(p.get("card"))
            el -= _cost(p.get("card"))
            if p.get("card") in hand:
                hand[hand.index(p.get("card"))] = "Skeletons"
            last = k * dt
        el = min(10.0, el + dt * regen)
    return {"t": None, "card": None, "to": None, "why": (out.get("why") or "")[:160], "enemies": en, "elixir": round(el, 1), "before": before}


def _tile(p):
    return T.ref_to_tile(*p) if p else None


def scen_bwc(engine, save=False):
    rows = []
    for wc in BWC:
        if save and wc == "Royal Giant":
            continue        # range 5: it locks onto the tower ~1.5 tiles after the bridge, waiting 2.8 s for the elixir is always too late
        sp = SPEED.get(wc, 1.0)
        start = 13.0 if sp < 1.5 else 11.5
        for b in BLDS:
            hand = [b, "Knight", "Archers", "Arrows"]
            el = (_cost(b) - 1.0 - 0.75 * 1 / 2.8) if save else 7.0
            def mk(tt, wc=wc, sp=sp, start=start):
                row = start + sp * tt
                col = 3.0 + min(1.2, 0.15 * sp * tt)
                return [unit(wc, col, row, "left", 7, sp)]
            should0 = ((wc not in FLYING) or (b in AIR_BLDS)) and _cost(b) <= _cost(wc) + 1.5
            r = walk(engine, hand, mk, el, secs=9.0, until=b if should0 else None)
            should = ((wc not in FLYING) or (b in AIR_BLDS)) and _cost(b) <= _cost(wc) + 1.5    # no 5-elixir Inferno for a 3-elixir Elixir Golem
            ok, note = True, ""
            if r["card"] == b:
                u = r["enemies"][0]
                j = advise.kite_judge(u, "left", tuple(r["to"]), 0.45 + 0.3 + 0.5, TW) if hasattr(advise, "kite_judge") else {"late": False}
                tc = _tile(r["to"])
                dist_tw = math.hypot(tc[0] - 3.0, tc[1] - 25.0)
                ok = should and not j["late"] and dist_tw <= 8.0
                note = (f"tile ({tc[0]:.1f},{tc[1]:.1f}) late={j['late']} tower dist {dist_tw:.1f}, wc row {T.ref_to_tile(u['x'], u['y'])[1]:.1f}"
                        f"{', after ' + '+'.join(map(str, r.get('before') or [])) if r.get('before') else ''}")
                if save and r.get("before"):
                    ok = False                      # a cheaper card first while saving for the building
                    note += " (spent a cheaper card first)"
            else:
                ok = not should
                note = f"played {r['card']} at t+{r['t']}: {r['why'][:90]}"
            rows.append({"scen": "save" if save else "bwc", "wc": wc, "card": b, "ok": ok, "played": r["card"], "t": r["t"], "note": note})
    return rows


def scen_bonly_def(engine):
    hand = ["Hog Rider", "Giant", "Balloon", "Ram Rider"]
    r = walk(engine, hand, lambda tt: [unit("Mini P.E.K.K.A", 3.0, 16.5 + 1.5 * tt, "left", 3)], 9.0, secs=6.0)
    bad = r["card"] is not None and r["to"] is not None and _tile(r["to"])[1] >= 18.0
    return [{"scen": "bonly_def", "wc": "Mini P.E.K.K.A", "card": r["card"], "ok": not bad, "played": r["card"], "t": r["t"], "note": r["why"][:100]}]


def scen_spell_troop(engine):
    out = []
    for hand in (["Fireball", "Zap", "Freeze", "Rage"], ["Rage", "Clone", "Mirror", "Tornado"], ["The Log", "Arrows", "Poison", "Earthquake"]):
        r = walk(engine, hand, lambda tt: [unit("Knight", 3.0, 17.0 + 1.0 * tt, "left", 4)], 9.0, secs=6.0)
        ok = True
        if r["card"]:
            u = r["enemies"][0]
            d = math.hypot(*(a - b for a, b in zip(_tile(r["to"]), T.ref_to_tile(u["x"], u["y"]))))
            ok = d <= 3.5 and r["card"] not in ("Rage", "Clone", "Mirror", "Freeze", "Tornado")
        out.append({"scen": "spell_troop", "wc": "Knight", "card": "/".join(hand), "ok": ok, "played": r["card"], "t": r["t"], "note": r["why"][:100]})
    return out


def scen_splash(engine):
    out = []
    for enemy, swarm_hand in (("Valkyrie", ["Skeleton Army", "Goblins", "Goblin Gang", "Barbarians"]), ("Wizard", ["Skeleton Army", "Goblin Gang", "Skeletons", "Bats"]),
                              ("Bomber", ["Skeleton Army", "Goblins", "Skeletons", "Guards"]), ("Wizard", ["Minion Horde", "Bats", "Minions", "Skeleton Army"]),
                              ("Executioner", ["Minion Horde", "Goblin Gang", "Skeleton Army", "Bats"])):
        r = walk(engine, swarm_hand, lambda tt, e=enemy: [unit(e, 3.0, 17.0 + SPEED.get(e, 1.0) * tt, "left", 5)], 9.0, secs=6.0)
        ok = True
        if r["card"]:
            u = r["enemies"][0]
            d = math.hypot(*(a - b for a, b in zip(_tile(r["to"]), T.ref_to_tile(u["x"], u["y"]))))
            ev = advise.trade_eval(r["card"], enemy, d) if hasattr(advise, "trade_eval") else None
            ok = d >= 2.5 or (ev is not None and not ev["bad"])        # into the splash only when the duel still wins (Bats onto a Wizard: 34 % for 2)
        out.append({"scen": "splash", "wc": enemy, "card": r["card"], "ok": ok, "played": r["card"], "t": r["t"], "note": r["why"][:100]})
    return out


def scen_ranged(engine):
    out = []
    for enemy in ("Mini P.E.K.K.A", "Prince", "Valkyrie"):
        r = walk(engine, ["Musketeer", "Archers", "Wizard", "Executioner"], lambda tt, e=enemy: [unit(e, 3.0, 17.0 + SPEED.get(e, 1.0) * tt, "left", 6)], 9.0, secs=6.0)
        ok = True
        if r["card"]:
            u = r["enemies"][0]
            d = math.hypot(*(a - b for a, b in zip(_tile(r["to"]), T.ref_to_tile(u["x"], u["y"]))))
            ok = d >= 2.5
        out.append({"scen": "ranged", "wc": enemy, "card": r["card"], "ok": ok, "played": r["card"], "t": r["t"], "note": r["why"][:100]})
    return out


def scen_tank_bridge(engine):
    hand = ["Giant", "Golem", "P.E.K.K.A", "Mega Knight"]
    r = walk(engine, hand, lambda tt: [unit("Musketeer", 3.0, 18.0 + 0.3 * tt, "left", 8), unit("Knight", 3.5, 17.5 + 1.0 * tt, "left", 9)], 10.0, secs=5.0)
    bad = r["card"] in ("Giant", "Golem") and r["to"] is not None and _tile(r["to"])[1] <= 18.0
    return [{"scen": "tank_bridge", "wc": "Musketeer+Knight", "card": r["card"], "ok": not bad, "played": r["card"], "t": r["t"], "note": r["why"][:100]}]


def scen_spawner(engine):
    out = []
    for c in ("Goblin Hut", "Barbarian Hut", "Tombstone", "Furnace"):
        r = walk(engine, [c, "Knight", "Archers", "Arrows"], lambda tt: [], 9.5, secs=6.0)
        ok = True
        if r["card"] == c:
            row = _tile(r["to"])[1]
            ok = row >= 19.0 if c != "Furnace" else row >= 24.0
        out.append({"scen": "spawner", "wc": "-", "card": c, "ok": ok, "played": r["card"], "t": r["t"], "note": f"{r['to']} {r['why'][:80]}"})
    return out


def scen_special(engine):
    out = []
    r = walk(engine, ["The Log", "Barbarian Barrel", "Knight", "Giant"], lambda tt: [unit("Minions", 3.0, 17.0 + 1.5 * tt, "left", 10)], 6.0, secs=5.0)
    out.append({"scen": "special", "wc": "Minions", "card": "Log/Barrel", "ok": r["card"] not in ("The Log", "Barbarian Barrel"), "played": r["card"],
                "t": r["t"], "note": r["why"][:100]})
    r = walk(engine, ["The Log", "Knight", "Giant", "Archers"], lambda tt: [unit("Goblin Gang", 3.0, 16.5 + 2.0 * tt, "left", 11)], 6.0, secs=4.0)
    out.append({"scen": "special", "wc": "Goblin Gang", "card": "The Log", "ok": r["card"] in ("The Log", "Archers", "Knight"), "played": r["card"],
                "t": r["t"], "note": r["why"][:100]})
    for c in ("Graveyard", "Goblin Barrel", "Miner", "Goblin Drill"):
        r = walk(engine, [c, "Knight", "Archers", "Skeletons"], lambda tt: [], 9.8, secs=6.0)
        ok = True
        if r["card"] == c:
            tc = _tile(r["to"])
            ok = tc[1] <= 12.0
        out.append({"scen": "special", "wc": "-", "card": c, "ok": ok, "played": r["card"], "t": r["t"], "note": f"{r['to']} {r['why'][:80]}"})
    for c in ("Tornado", "Freeze"):
        r = walk(engine, [c, "Giant", "Golem", "Lava Hound"], lambda tt: [unit("Skeletons", 3.0, 17.0 + 1.5 * tt, "left", 12)], 6.0, secs=4.0)
        out.append({"scen": "special", "wc": "Skeletons", "card": c, "ok": r["card"] != c, "played": r["card"], "t": r["t"], "note": r["why"][:100]})
    return out


def run_all(engine):
    rows = []
    for f in (scen_bwc, lambda e: scen_bwc(e, save=True), scen_bonly_def, scen_spell_troop, scen_splash, scen_ranged, scen_tank_bridge, scen_spawner,
              scen_special):
        try:
            rows += f(engine)
        except Exception as exc:        # noqa: BLE001 - a crash is a finding
            rows.append({"scen": getattr(f, "__name__", "?"), "wc": "-", "card": "-", "ok": False, "played": None, "t": None, "note": f"crash {exc!r}"})
    return rows


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--engine", default="both")
    ap.add_argument("--json", type=Path, default=None)
    ap.add_argument("--md", type=Path, default=None)
    a = ap.parse_args()
    res = {}
    for e in (["advise", "planner"] if a.engine == "both" else [a.engine]):
        res[e] = run_all(e)
    lines = [f"# Card battery ({ROOT})", ""]
    for e, rows in res.items():
        by = {}
        for r in rows:
            k = r["scen"]
            by.setdefault(k, [0, 0])
            by[k][0] += int(r["ok"])
            by[k][1] += 1
        lines.append(f"## {e}: " + ", ".join(f"{k} {v[0]}/{v[1]}" for k, v in by.items()))
        for r in rows:
            if not r["ok"]:
                lines.append(f"- FAIL {r['scen']} {r['wc']} / {r['card']}: played {r['played']} t+{r['t']}: {r['note']}")
        lines.append("")
    txt = "\n".join(lines)
    print(txt)
    if a.json:
        a.json.write_text(json.dumps(res, indent=1, default=str), encoding="utf-8")
    if a.md:
        a.md.write_text(txt + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
