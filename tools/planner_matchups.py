"""Defence matchups of the CURRENT deck: 'enemy card X at the bridge, we hold 5 elixir: what does the planner play, where, and what does
the simulator say happens'.

    python tools/planner_matchups.py [--md out.md] [--elixir 5] [--typing typed|untyped|wrong] [--deck Knight,Bomber,...]

Two tables.
1. ORACLE (the simulator's own matchup matrix, no planner): for each enemy card and each deck card we can afford, the best result over a small
   grid of drop points and times (tower hp lost in 20 s, did the attacker die, elixir spent). This is the table to hold against game
   knowledge: a wrong cell is a simulator bug or a missing mechanic.
2. PLANNER, closed loop: the planner decides every 0.25 s on a recorder-format state (crsim.synth.Perceiver), its plays land after 0.4 s,
   1 s lockout, for 20 s; two fixed hands (the deck split in two). Reported: the first play, its tile and time, every later play, our tower hp
   lost, whether the attacker died, elixir spent, and the regret against the oracle's best single card of that hand (hp).
The judge is the UNCALIBRATED arena (the planner plans with planner.TOWER_SOFT); the enemy plays nothing after its card. Planner budget 200 ms so
the table is deterministic (live: 18 ms). --typing untyped: the enemy unit reaches the planner without a type (coarse class only);
--typing none: no type and no coarse class at all; --typing wrong: typed as a Knight whatever it is.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import planner  # noqa: E402
from clash_recorder import tiles as T  # noqa: E402
from crsim import cards as C  # noqa: E402
from crsim.arena import Arena  # noqa: E402
from crsim.synth import Perceiver  # noqa: E402

DECK = ["Knight", "Bomber", "Valkyrie", "Arrows", "Cannon", "Mini P.E.K.K.A", "Battle Ram", "Musketeer"]
HANDS = (["Knight", "Musketeer", "Arrows", "Cannon"], ["Valkyrie", "Bomber", "Mini P.E.K.K.A", "Battle Ram"])
ENEMIES = ["Goblins", "Spear Goblins", "Skeletons", "Skeleton Army", "Archers", "Bomber", "Knight", "Valkyrie", "Musketeer", "Mini P.E.K.K.A",
           "Barbarians", "Giant", "Goblin Giant", "Hog Rider", "Battle Ram", "Prince", "Minions", "Minion Horde", "Bats", "Baby Dragon",
           "Mega Minion", "Balloon", "Wizard", "Witch", "P.E.K.K.A", "Elixir Golem", "Goblin Barrel"]
T0 = 40.0
SECS = 20.0
DT = 0.1
LANE_X = 14.0
START_Y = 13.5


def board(enemy: str, elixir: float, lvl: int = 4) -> Arena:
    a = Arena(t=T0, elixir=(elixir, 3.0))
    a.default_level = [4, lvl]
    cs = C.card_spec(enemy, lvl)
    if cs.kind == "spell":                      # Goblin Barrel: on our right princess tower
        a.deploy_card(1, enemy, LANE_X, 24.5, pay=False)
    else:
        a.deploy_card(1, enemy, LANE_X, START_Y, pay=False)
    return a


def outcome(a: Arena, a0_towers: dict, enemy: str) -> dict:
    lost = sum(a0_towers[k] - a.tower_hp(0, k) for k in ("left", "right", "king"))
    alive = [e for e in a.units(1)]
    ours = [e for e in a.units(0)]
    return {"lost": round(lost), "killed": not alive, "enemy_left": sum(len(e.hps) for e in alive),
            "ours_left": round(sum(e.value * len(e.hps) * (1.0 if len(e.hps) > 1 else e.hps[0] / max(1.0, e.body_hp)) for e in ours), 1)}


def towers0(a: Arena) -> dict:
    return {k: a.tower_hp(0, k) for k in ("left", "right", "king")}


def oracle(enemy: str, card: str, elixir: float) -> dict:
    """Best single play of `card` over a grid of tiles and delays (None when it cannot be afforded)."""
    cs = C.card_spec(card, C.our_levels().get(card, 4))
    if cs is None or cs.cost > elixir + 1e-6:
        return None
    best = None
    if cs.kind == "spell":
        pts = [(LANE_X, y) for y in (16.0, 18.0, 20.0, 22.0, 24.0)]
    else:
        pts = [(x, y) for x in (14.0, 12.0, 10.0, 8.0, 15.5) for y in (17.5, 19.5, 21.5, 23.5, 26.5)]
    for delay in (0.4, 2.0, 4.0, 6.0):
        for x, y in pts:
            a = board(enemy, elixir)
            t0 = towers0(a)
            a.run(delay, DT)
            a.deploy_card(0, card, x, y, pay=True, clamp=cs.kind != "spell")
            a.run(SECS - delay, DT)
            o = outcome(a, t0, enemy)
            o.update(tile=(x, y), delay=delay, card=card)
            key = (o["lost"] + (0 if o["killed"] else 150) - 40 * o["ours_left"])
            if best is None or key < best[0]:
                best = (key, o)
    return best[1]


def closed_loop(enemy: str, hand: list, elixir: float, typing: str, kb: dict, budget: float) -> dict:
    a = board(enemy, elixir)
    t0 = towers0(a)
    per = Perceiver(typing_rate=1.0 if typing == "typed" else 0.0)
    mem: dict = {}
    hand = list(hand)
    plays = []
    next_dec, last = a.t + 0.25, -9.0
    spent = 0.0
    while a.t < T0 + SECS - 1e-9 and not a.over:
        a.step(DT)
        if a.t + 1e-9 < next_dec:
            continue
        next_dec += 0.25
        if a.t - last < 1.0:
            continue
        st = per.state(a, hand)
        for u in st["enemy_units"]:
            if typing == "wrong":
                u["type"], u["candidates"] = "Knight", []
            elif typing == "none":
                u["type"], u["candidates"], u["coarse"] = None, [], None
            elif typing == "untyped":
                u["candidates"] = []
        out = planner.plan(st, kb, 1.0, mem, budget_ms=budget)
        if out.get("action") != "play":
            continue
        p = (out.get("plan") or [out])[0]
        slot = p.get("slot")
        card = hand[slot]
        x, y = T.ref_to_tile(*p["to_ref"])
        if a.deploy_card(0, card, x, y, delay=0.4, clamp=not C.is_spell(card)):
            kind = (p.get("why") or "").split(" at tile")[0].split()[-1]
            plays.append((round(a.t - T0, 1), card, kind, round(x, 1), round(y, 1)))
            spent += C.cost(card)
            hand[slot] = None                   # no redraw: the four cards of this hand only
            last = a.t
    o = outcome(a, t0, enemy)
    o.update(plays=plays, spent=spent)
    return o


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--md", type=Path, default=None)
    ap.add_argument("--elixir", type=float, default=5.0)
    ap.add_argument("--typing", default="typed", choices=("typed", "untyped", "none", "wrong"))
    ap.add_argument("--deck", default="")
    ap.add_argument("--budget", type=float, default=200.0)
    ap.add_argument("--no-oracle", action="store_true")
    ap.add_argument("--json", type=Path, default=None)
    a = ap.parse_args()
    deck = [c.strip() for c in a.deck.split(",") if c.strip()] or DECK
    hands = HANDS if deck == DECK else (deck[:4], deck[4:8])
    kb = json.loads((ROOT / "cards.json").read_text(encoding="utf-8"))
    t_start = time.time()
    lines = [f"# Defence matchups ({time.strftime('%Y-%m-%d %H:%M')}), deck {', '.join(deck)}; {a.elixir:g} elixir, enemy level 4 at the right bridge, "
             f"typing {a.typing}", ""]
    orc: dict = {}
    res = {"oracle": {}, "planner": {}}
    base = {}
    for en in ENEMIES:
        if C.card_spec(en, 4) is None:
            continue
        b = board(en, a.elixir)
        t0 = towers0(b)
        b.run(SECS, DT)
        base[en] = outcome(b, t0, en)["lost"]
    if not a.no_oracle:
        lines += ["## 1. Simulator matchup matrix (best single card; tower hp lost in 20 s / attacker dead? / our card's value left)", "",
                  "| enemy | no answer | " + " | ".join(deck) + " |", "|---|---|" + "---|" * len(deck)]
        for en in base:
            cells = []
            for c in deck:
                o = oracle(en, c, a.elixir)
                orc[(en, c)] = o
                cells.append("-" if o is None else f"{o['lost']} {'dead' if o['killed'] else 'alive ' + str(o['enemy_left'])} / {o['ours_left']:.1f}")
            res["oracle"][en] = {c: orc[(en, c)] for c in deck}
            lines.append(f"| {en} | {base[en]} | " + " | ".join(cells) + " |")
        lines.append("")
    lines += ["## 2. Planner, closed loop (first play; all plays as t+s card kind (x,y); tower hp lost; attacker dead?; elixir spent; regret hp vs the"
              " oracle's best card of that hand)", "",
              "| enemy | hand | plays | lost | attacker | spent | oracle best (lost) | regret |", "|---|---|---|---|---|---|---|---|"]
    bad = 0
    for en in base:
        for hi, hand in enumerate(hands):
            o = closed_loop(en, hand, a.elixir, a.typing, kb, a.budget)
            ob = None
            if orc:
                cands = [orc[(en, c)] for c in hand if orc.get((en, c)) is not None]
                ob = min(cands, key=lambda x: x["lost"] + (0 if x["killed"] else 150)) if cands else None
            regret = (o["lost"] - ob["lost"]) if ob else None
            if regret is not None and regret >= 250:
                bad += 1
            pl = "; ".join(f"{t:+.1f}s {c} {k} ({x},{y})" for t, c, k, x, y in o["plays"]) or "WAIT (no play)"
            res["planner"][f"{en}|{hi}"] = dict(o, regret=regret, base=base[en])
            lines.append(f"| {en} | {'A' if hi == 0 else 'B'} | {pl} | {o['lost']} | {'dead' if o['killed'] else 'alive ' + str(o['enemy_left'])} | "
                         f"{o['spent']:g} | {(ob['card'] + ' ' + str(ob['lost'])) if ob else ''} | {regret if regret is not None else ''} |")
    lines += ["", f"Hands: A = {', '.join(hands[0])}; B = {', '.join(hands[1])}. Rows with regret >= 250 hp: {bad}. {time.time() - t_start:.0f} s."]
    txt = "\n".join(lines)
    print(txt)
    if a.md:
        a.md.write_text(txt + "\n", encoding="utf-8")
    if a.json:
        a.json.write_text(json.dumps(res, default=str), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
