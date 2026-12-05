"""One-call advisor: read state/latest.json and print a short plan of plays as JSON.

    python advise.py [--state state/latest.json] [--frame-scale 0.7234]

Decision support for a human or for Claude playing through desktop control; it never clicks. It uses
only the standard library so it starts in about 0.3 s.

The top-level fields are the FIRST play (action, slot, card, from_frame, to_frame, why). A `plan` list
holds up to three plays that fit the elixir and can be sent in one batch with no screenshot between.

Rules (v1, see notes/playbook.md), all heuristics that have not been tested against real defense:
answer threats first, using the card table's `answered_by` for the enemy's recognised troop type (or a
class-level guess when the type is unknown); put ranged support behind a melee answer; push with the
Giant when the opponent looks drained or elixir is near the cap; never sit at the cap.
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
REF_W, REF_H = 524, 868
from clash_recorder import tiles as _tiles  # noqa: E402
RIVER_Y = round(_tiles.RIVER_CENTRE_Y)   # 386, measured by tools/measure_tiles.py; your half is below it
MY_TOWER_Y = 545       # princess tower row on your side
LANE_X = {"left": 170, "right": 412}     # princess tower columns (reference px)
THREAT_Y = 330         # an enemy unit below this is past the bridge or close to it
SLOT_CENTERS_X = [204, 292, 380, 467]    # card slot centres (reference px), from config.json slots
SLOT_Y = 778
RANGED = ("Musketeer", "Archers", "Spear Goblins")
SUPPORT_ORDER = ("Spear Goblins", "Archers", "Musketeer")
MAX_PLAN = 3
CENTER_X = round(_tiles.CENTRE_X, 1)   # 290.7, the measured arena centre line (not REF_W/2: the arena is offset in the window)
TILE_PX = _tiles.ROW_PITCH   # one arena row in reference px (18.05 measured; columns are 22.08 wide)
KITE_Y = round(_tiles.KEY_PLACEMENTS["centre_pull"]["y"], 1)   # four tiles below the river, the centre placement from the Pixen Lab video
KITE_TYPES = {"Mini P.E.K.K.A"}  # single-target heavy hitters that a cheap decoy in the middle drags into both towers
KITERS = ("Skeletons", "Spear Goblins", "Knight", "Minions")   # Skeletons first: a 1-elixir decoy that also trades well with Mini P.E.K.K.A
ARROW_Y = 290                 # watch for swarms from here (a few tiles before the bridge), not only once they have crossed
ARROWS_ECHO_S = 7.0           # no second Arrows on the same spot this soon: the red arrow shafts left on the ground are read as units
ARROWS_ECHO_PX = 130
CLUMP_PX = 70                 # units this close together are one clump (about the Arrows radius)
SWARM_TYPES = {"Skeletons", "Goblins", "Minions"}
TOWER_HANDLES = {None, "Skeletons", "Goblins", "Bomber"}   # a lone one of these is left to a healthy princess tower
HOLD_TOWER_HP = 0.7
DOUBLE_ELIXIR_S = 118      # match time (s) after which elixir regenerates twice as fast (2:00 of a 3:00 game; the recorder clock may be a few s behind)
PUSH_ELIXIR = 9.0          # elixir to start a Giant push when nothing else triggers it
PUSH_ELIXIR_DOUBLE = 8.0   # in double elixir we refill quickly, so a beatdown deck can start pushes sooner (Not Satoshi rule 18, Vlakx)
SWARM_ANSWERS = ("Knight", "Archers", "Spear Goblins", "Musketeer", "Minions")   # never Mini P.E.K.K.A: slow hit; cheapest sufficient first, Knight in front of a ground swarm (can_hit drops it against air)
SPREADERS = ("Archers", "Spear Goblins", "Musketeer", "Knight", "Minions")
STAGGER_PX = 35                  # place support off the answer's column so one spell cannot hit both (Not Satoshi rule 7)
TOWER_FINISH_HP = 0.08           # an enemy princess tower this low can be finished with a spell (rule 21)
ENEMY_TOWER_XY = {"left": (180, 195), "right": (432, 195)}   # tower centres in reference px, measured by eye on two frames
PRESSURE_CARDS = ("Spear Goblins", "Knight", "Minions")
RANGED_Y = MY_TOWER_Y - 10     # ranged support goes low and next to the tower, not forward where it is hit first (Innvader Oct 2025, 7:07)
SUPPORT_Y = MY_TOWER_Y - 20
FINISHED_HP = 0.3              # attackers this weak are left to the tower: a late card is wasted elixir (Innvader 3:35)
EARLY_INFO_S = 45          # the first seconds are for information: no Giant push before we have seen two plays (Innvader May 2025, 1:30)
SURVIVOR_SUPPORT = ("Musketeer", "Mini P.E.K.K.A", "Archers", "Knight")   # behind a survivor when there is no Giant: a 3 elixir defence becomes a 6 elixir push
PULL_TYPES = {"Giant", "Hog Rider"}     # building-targeting attackers that a building in the middle drags through both towers
PUSH_ORDER = ("Knight", "Minions", "Musketeer", "Archers", "Spear Goblins")   # a cheap push when the opponent is drained and we have no Giant
DEFENSE_SLACK = 2          # a defence may cost up to what they spent on the push, plus this (Not Satoshi: "did I spend more than they did?")
COUNTER_PUSH_ZONE = (RIVER_Y - 130, RIVER_Y + 90)   # a friendly unit this close to the bridge is a counter-push waiting for a tank
TIE_TOWER_DIFF = 0.15      # enemy towers this close in health count as even when choosing a push lane

# ---- spell aim and swarm play (user report from live play: Arrows/Fireball landed off-centre; Arrows plus Musketeer spammed on one swarm)
# Spell radii in tiles: the user's figures (Arrows 4, Fireball 2.5). The 2023 dataset lists Arrows at 1.4, which looks like the
# per-volley projectile radius, so it is NOT used here. travel_s is an ASSUMPTION (time from the drop to the hit; not measured);
# waves is the known game fact that Arrows hit three times (the dataset damage is per wave).
SPELLS = {"Arrows": {"radius_t": 4.0, "travel_s": 0.5, "waves": 3}, "Fireball": {"radius_t": 2.5, "travel_s": 0.9, "waves": 1}}
DRAG_LATENCY_S = 0.12         # median act_ms of the real batches in state/exec_log.jsonl is 0.216 s, of which 0.1 s is the sleep after the drag; play.py replaces this with its measured drag time
MAX_LEAD_S = 1.6
VELOCITY_TRUST = 0.7          # fraction of the measured velocity extrapolated: on state/units.jsonl full trust was worse than standing still
                              # for the fastest units (units retarget and stop at 3 Hz sampling); 0.5-0.75 was best (tools/aim_replay.py)
SPELL_MARGIN_T = 0.4          # aim error allowance (detection jitter, speed changes): cover with a radius this much smaller
UNIT_COUNT_FIX = {"Goblins": 3}   # cards.json: "Three fast goblins"; the stats table lists one
DEFENSE_WAIT_S = 2.5          # after a defensive play wait this long for it to engage before adding cards to the same group
ENGAGE_S = 1.5                # only after this long may "they are still winning" override the wait
GROUP_MATCH_PX = 220          # a group within this of the answered one (same lane) is the same group
RESERVE_RISKY = 4.0           # elixir kept back for extras when the opponent cycle verdict is risky

# ---- research round 2 rules (notes/research_round2.md, "Proposed rules"); every pixel below comes from tiles.py, none is guessed
_LANE_COL = {"left": _tiles.BRIDGE_COLS[0], "right": _tiles.BRIDGE_COLS[1]}   # the princess-tower / bridge columns


def _lane_pt(lane: str, row: float) -> tuple[float, float]:
    x, y = _tiles.tile_to_ref(_LANE_COL[lane], row)
    return round(x, 1), round(y, 1)


HOG_CAGE_ROW = _tiles.KEY_PLACEMENTS["centre_pull"]["row"]            # 20.5 = four tiles below the river (rule 9)
MK_CAGE_ROW = _tiles.FIRST_OWN_ROW - 0.5 + 2.0                        # 18.5 = two tiles below the river (rule 9, Sleepy)
RAM_TYPES = {"Battle Ram", "Royal Giant"}                             # rule 10: answered by walking Mini P.E.K.K.A in, never pulled
NO_PULL_CARDS = {"Goblin Cage", "Skeletons"}                          # rule 10: "Cage and Skeleton pulls do not work"
RAM_ANSWERS = ("Mini P.E.K.K.A", "Knight")
CART_CLASS = {"Cannon Cart"}                                          # Skeletons pull a cart-class unit (it targets troops, unlike Hog/Giant)
SKELETON_TARGETS = {"Mini P.E.K.K.A", "Musketeer", "Spear Goblins", "Wizard"}   # rule 4 (ARCTO, Hypo, BrainDead, Miyagi)
SMALL_SPELLS = ("Zap", "The Log", "Arrows", "Fireball")               # rule 4: what kills a 1-elixir Skeletons play
WALL_BREAKER_ANSWERS = ("Skeletons", "Archers", "Musketeer", "Spear Goblins")   # rule 16: cheap or ranged, in the middle
SIEGE_BUILDINGS = {"Mortar", "X-Bow"}                                 # rule 11
BUILDING_FALLBACK = {"Cannon", "Tesla", "Inferno Tower", "Bomb Tower", "Mortar", "X-Bow", "Goblin Cage", "Furnace",
                     "Tombstone", "Barbarian Hut", "Goblin Hut", "Elixir Collector"}   # used when cardstats is unavailable
SIEGE_MIN_ELIXIR = 7.0     # Giant 5 plus a support card (rule 11)

# ---- round 3 (notes/play_analysis.md: what the recorded matches showed). Every number below is measured there, taken from
# cardstats, or labelled ASSUMPTION.
ENEMY_PRINCESS_HP = 1750   # ASSUMPTION: princess tower hit points at tower level 4 (the default enemy level). Not in the dataset, not measured;
                           # a larger value only makes the tower-spell rules MORE cautious (more hp left for a given bar)
TOWER_BAR_PX = 52          # measured: the princess-tower bar is about 52 px long (config.json provenance), so one pixel is 1/52 of the bar
TOWER_SPELL_FOLLOW_S = 3.0           # seconds of fire from units already at the tower that count as the "small follow-up"
FRIENDLY_UNIT_DPS = 60.0             # ASSUMPTION: one of our untyped units near their tower deals about this much per second (Knight 87, Archers 68)
TOWER_CHIP_FACTOR = 3.0              # chip: tower hp left <= this many spells, opponent drained, nothing to answer
TANK_HP = 1200                       # a typed enemy unit with at least this many hit points (cardstats, enemy level) is a tank: answer IT, not its swarm
TANK_TRIGGER_Y = RIVER_Y - 15        # a tank is answered when it reaches the river: the defender then meets it inside the towers' range
TOWER_TANK_VALUE = 2.5               # a group worth this many elixir or less (and no tank) is left to a healthy tower ...
TOWER_TANK_HP = 0.75                 # ... when the tower is at least this healthy ...
TOWER_TANK_PATIENCE_S = 4.0          # ... for this long; a group still alive after that is answered
DEFENSIVE_RESERVE = 3.0              # elixir kept back from optional plays (support, pressure, chip) so the next enemy play can be answered
GIANT_DRAINED_MIN = 6.0              # a Giant into a (verified) drained opponent keeps 1 elixir; below it the Giant waits
GIANT_COUNTER_MIN = 9.5              # a Giant behind a survivor only with elixir that would otherwise leak; otherwise a support card first
FOLLOW_ORDER = ("Musketeer", "Mini P.E.K.K.A", "Archers", "Spear Goblins", "Knight")   # support behind a crossing tank, best first
DRAINED_HI = 3.0
OPP_MIN_PLAY_COST = 2.0              # ASSUMPTION: an average opponent card costs at least this (the cheapest cards cost 1-2); used to test the estimator
OPP_ESTIMATE_SLACK = 2.0
GHOST_STILL_S = 20.0                 # a typed non-building enemy unit that has not moved for this long on their half is a detector ghost
FOLLOW_SUPPORT_MIN_Y = RIVER_Y + 40  # a friendly unit this far up the lane has reached (or crossed) the river: the tank is moving
FOLLOW_SUPPORT_AFTER_S = 3.0         # ... and at least this long after the tank was played
BRIDGE_ROW_Y = round(_tiles.tile_to_ref(0, _tiles.FIRST_OWN_ROW + 0.5)[1], 1)   # one and a half rows below the river: bridge spam
OFFENCE_SPELL_MARGIN = 1.0           # a Fireball at their clump must win at least this much elixir (value - cost)


def regen_total(t: float) -> float:
    """Most elixir an opponent can have produced by recorder time t: 5 at the start, 1 per 2.8 s, 1 per 1.4 s from 120 s."""
    return 5.0 + min(t, DOUBLE_ELIXIR_S) / 2.8 + max(0.0, t - DOUBLE_ELIXIR_S) / 1.4


def opponent_estimate_trusted(opp: dict, t: float) -> bool:
    """False when the opponent estimate cannot be right: the deploy counter says they spent more elixir than they could have had.
    Measured on the 10 recorded bot matches (notes/play_analysis.md): deploys are over-counted 2.2-3.5 times, so `elixir_high <= 3`
    held for 55-94 % of every match. With no deploy count the estimate is taken as given (old behaviour)."""
    n = opp.get("deploys_seen")
    if not n:
        return True
    return n * OPP_MIN_PLAY_COST <= regen_total(t) + OPP_ESTIMATE_SLACK


def opponent_drained(opp: dict, t: float) -> bool:
    """The opponent really has little elixir: the estimate says so AND the estimate is consistent. When it is not, only a fresh
    typed 5+ elixir play (they just spent a lot) counts as drained."""
    hi = opp.get("elixir_high")
    if hi is None or hi > DRAINED_HI:
        return False
    if opponent_estimate_trusted(opp, t):
        return True
    ld = opp.get("last_deploy_t")
    return (opp.get("last_deploy_cost") or 0) >= 5 and ld is not None and 0 <= t - float(ld) <= 7.0


def tower_spell_damage(name: str) -> float | None:
    """Damage a spell does to a crown tower: the dataset damage (times waves) reduced by crown_tower_damage_percent (-70 for both)."""
    if _STATS is None:
        return None
    full = _spell_total_damage(name)
    if full is None:
        return None
    try:
        pct = _STATS[0].card(name)["spell"].get("crown_tower_damage_percent")
    except Exception:
        pct = None
    return full * (1.0 + (pct if pct is not None else 0.0) / 100.0)


def tower_spell_choice(bar: float, avail: dict, friendly_near: int, drained: bool, elixir: float, reserve: float) -> dict | None:
    """Which spell (if any) to throw at an enemy princess tower whose bar reads `bar`. Fields: card, kind, dmg, left (hit points).
    finish: the spell alone takes the rest (one bar pixel of slack); follow-up: the spell plus units already at the tower for
    TOWER_SPELL_FOLLOW_S finish it; chip: opponent drained and the tower is within TOWER_CHIP_FACTOR spells of dying."""
    left = float(bar) * ENEMY_PRINCESS_HP
    slack = ENEMY_PRINCESS_HP / TOWER_BAR_PX
    best = None
    for name in ("Fireball", "Arrows"):
        if name not in avail:
            continue
        dmg = tower_spell_damage(name)
        if dmg is None or dmg <= 0:
            continue
        kind = None
        if left <= dmg + slack:
            kind = "finish"
        elif friendly_near and left <= dmg + friendly_near * FRIENDLY_UNIT_DPS * TOWER_SPELL_FOLLOW_S:
            kind = "follow-up"
        elif name == "Fireball" and drained and left <= TOWER_CHIP_FACTOR * dmg and elixir - avail[name]["cost"] >= reserve:
            kind = "chip"
        if kind is None:
            continue
        rank = {"finish": 0, "follow-up": 1, "chip": 2}[kind]
        if best is None or (rank, avail[name]["cost"]) < (best["rank"], avail[best["card"]]["cost"]):
            best = {"card": name, "kind": kind, "dmg": dmg, "left": left, "rank": rank}
    return best


def friendly_near_tower(friendly: list[dict], tl: str) -> int:
    tx, ty = ENEMY_TOWER_XY[tl]
    return sum(1 for u in friendly if not u.get("stale") and u.get("hp", 1.0) >= 0.3
               and abs(u.get("x", -999) - tx) <= 6 * _tiles.TILE_W and abs(u.get("y", -999) - ty) <= 6 * _tiles.ROW_PITCH)


def group_value(group: list[dict], cards: dict) -> float:
    """Elixir the group's cards cost the opponent (typed: card cost per unit; untyped: 1 per unit)."""
    return sum(unit_stake(u, cards, "Arrows")[0] for u in group)


def tank_of(group: list[dict]) -> dict | None:
    """The heaviest typed unit if it is a tank (hit points at the assumed enemy level >= TANK_HP)."""
    if _STATS is None:
        return None
    cs, _, enemy_level = _STATS
    best, best_hp = None, 0.0
    for u in group:
        t = u.get("type")
        if not t or is_building_type(t):
            continue
        try:
            h = cs.hp(t, enemy_level)
        except Exception:
            h = None
        if h is not None and h >= TANK_HP and h > best_hp:
            best, best_hp = u, h
    return best


def is_ghost(u: dict) -> bool:
    """A typed non-building enemy unit that has stood still for GHOST_STILL_S seconds on their half (play.py supplies still_s)."""
    return (float(u.get("still_s") or 0.0) >= GHOST_STILL_S and bool(u.get("type")) and not is_building_type(u.get("type"))
            and u.get("y", 0) < RIVER_Y - 60)


def is_building_type(name: str | None) -> bool:
    if not name:
        return False
    if _STATS is not None:
        try:
            r = _STATS[0].is_building(name)
            if r is not None:
                return bool(r)
        except Exception:
            pass
    return name in BUILDING_FALLBACK


def live_buildings(enemies: list[dict]) -> list[dict]:
    """Typed enemy buildings on the board (not flagged stale)."""
    return [u for u in enemies if is_building_type(u.get("type")) and not u.get("stale")]


def spell_may_be_in_hand(opp: dict) -> bool | None:
    """Rule 4: could the opponent still hold a small spell? None when the state has no cycle data (callers degrade to old behaviour).

    Reads the opponent deck snapshot (keys `seen`, `last_plays`, `certainly_out` as written by OpponentDeck.snapshot), either
    nested under opp['deck'] or flat. A spell seen at all but NOT inside the last four plays has had time to cycle back (Ian77:
    four other cards played = back in hand), so Skeletons are risky; a spell inside the last four plays is certainly out of hand."""
    deck = opp.get("deck") if isinstance(opp.get("deck"), dict) else opp
    seen, last = deck.get("seen"), deck.get("last_plays")
    if seen is None or last is None:
        return None
    out = set(deck.get("certainly_out") or []) | {c for c in last if c}
    return any(sp in seen and sp not in out for sp in SMALL_SPELLS)


def _load_stats():
    """cardstats plus our card levels, or None when the dataset is unavailable (the advisor then uses its hand-written lists)."""
    try:
        from clash_recorder import cardstats as cs
        cs.load()
        acct = json.loads((ROOT / "data" / "account_levels.json").read_text(encoding="utf-8"))
        return cs, acct["levels"], int(acct.get("enemy_level_default", 4))
    except Exception:
        return None


_STATS = _load_stats()
TTK_FAST = 4.0       # a card that kills the attacker this quickly is "enough"; among those pick the cheapest
TTK_OK = 14.0        # slower than this and the card alone will not stop it before it reaches the tower


def fastest_killer(enemy: str, avail: dict, enemy_level: int | None = None) -> tuple[str, float] | None:
    """The card in `avail` that destroys `enemy` best according to the 2023 stats dataset (instant engagement, no tower help).

    Cheapest card killing it within TTK_FAST seconds; otherwise the one with the shortest kill time if it is within TTK_OK.
    None when the data cannot answer (unknown card, spells, missing fields)."""
    if _STATS is None:
        return None
    cs, levels, default_enemy = _STATS
    lv_e = enemy_level or default_enemy
    timed = []
    for name, slot in avail.items():
        try:
            t = cs.time_to_kill(name, enemy, levels.get(name, 4), lv_e)
        except Exception:
            t = None
        if t is not None:
            timed.append((t, slot["cost"], name))
    if not timed:
        return None
    fast = sorted((c, t, n) for t, c, n in timed if t <= TTK_FAST)
    if fast:
        return fast[0][2], fast[0][1]
    t, _, n = min(timed)
    return (n, t) if t <= TTK_OK else None


def best_clump(units: list[dict]) -> tuple[int, float, float]:
    """The largest group of units within CLUMP_PX of one another: (count, centre x, centre y)."""
    best: tuple[int, float, float] = (0, 0.0, 0.0)
    for u in units:
        near = [v for v in units if abs(v["x"] - u["x"]) <= CLUMP_PX and abs(v["y"] - u["y"]) <= CLUMP_PX]
        if len(near) > best[0]:
            best = (len(near), sum(v["x"] for v in near) / len(near), sum(v["y"] for v in near) / len(near))
    return best


def can_hit(card: str, target: str | None) -> bool | None:
    """Whether our card can hit the enemy type (flying / ground), None when unknown."""
    if _STATS is None or not target:
        return None
    try:
        return _STATS[0].can_hit(card, target)
    except Exception:
        return None


# ---- spell aiming -------------------------------------------------------------------------------------------------
def _tp(x: float, y: float) -> tuple[float, float]:
    """Reference px -> tile units (distances are circles in tile space, ellipses on screen)."""
    return x / _tiles.TILE_W, y / _tiles.ROW_PITCH


def _from_tp(p: tuple[float, float]) -> tuple[float, float]:
    return p[0] * _tiles.TILE_W, p[1] * _tiles.ROW_PITCH


def predict(u: dict, lead_s: float) -> tuple[float, float]:
    """Where unit `u` (reference px) will be `lead_s` seconds from now, from its optional velocity vx, vy (px/s). A unit that
    already stands at the tower line stops there; without a velocity the unit is assumed to stay."""
    vx, vy = VELOCITY_TRUST * float(u.get("vx") or 0.0), VELOCITY_TRUST * float(u.get("vy") or 0.0)
    x, y = u["x"] + vx * lead_s, u["y"] + vy * lead_s
    if vy > 0:
        y = min(y, max(u["y"], MY_TOWER_Y - 25))
    return min(max(x, _tiles.FIELD_LEFT_X), _tiles.FIELD_RIGHT_X), y


def _circle3(a, b, c):
    d = 2 * (a[0] * (b[1] - c[1]) + b[0] * (c[1] - a[1]) + c[0] * (a[1] - b[1]))
    if abs(d) < 1e-9:
        return None
    a2, b2, c2 = a[0] ** 2 + a[1] ** 2, b[0] ** 2 + b[1] ** 2, c[0] ** 2 + c[1] ** 2
    ux = (a2 * (b[1] - c[1]) + b2 * (c[1] - a[1]) + c2 * (a[1] - b[1])) / d
    uy = (a2 * (c[0] - b[0]) + b2 * (a[0] - c[0]) + c2 * (b[0] - a[0])) / d
    return (ux, uy), math.hypot(ux - a[0], uy - a[1])


def min_enclosing_circle(pts: list[tuple[float, float]]) -> tuple[tuple[float, float], float]:
    """Smallest circle holding every point (exact, brute force over pairs and triples; fine for the 16 units we pass)."""
    if len(pts) == 1:
        return pts[0], 0.0
    best = None
    for i in range(len(pts)):
        for j in range(i + 1, len(pts)):
            cands = [(((pts[i][0] + pts[j][0]) / 2, (pts[i][1] + pts[j][1]) / 2), math.dist(pts[i], pts[j]) / 2)]
            for k in range(j + 1, len(pts)):
                t = _circle3(pts[i], pts[j], pts[k])
                if t is not None:
                    cands.append(t)
            for c, r in cands:
                if (best is None or r < best[1]) and all(math.dist(c, p) <= r + 1e-6 for p in pts):
                    best = (c, r)
    return best  # type: ignore[return-value]


def best_cover(pts: list[tuple[float, float]], weights: list[float], radius: float) -> tuple[list[int], tuple[float, float]]:
    """The spell centre (tile space) whose circle of `radius` holds the most weight, and the indexes inside it. Candidates are
    each point, each pair midpoint and each triple circumcentre (an optimal circle can always be moved onto one of those); of
    the best sets the tightest wins, and the final centre is the centre of that set's minimum enclosing circle, not its mean."""
    n = len(pts)
    cands = list(pts)
    for i in range(n):
        for j in range(i + 1, n):
            if math.dist(pts[i], pts[j]) <= 2 * radius:
                cands.append(((pts[i][0] + pts[j][0]) / 2, (pts[i][1] + pts[j][1]) / 2))
                for k in range(j + 1, n):
                    t = _circle3(pts[i], pts[j], pts[k])
                    if t is not None and t[1] <= radius:
                        cands.append(t[0])
    best_idx: list[int] = []
    best_w, best_r = -1.0, 0.0
    seen: set[tuple[int, ...]] = set()
    for c in cands:
        idx = tuple(i for i in range(n) if math.dist(c, pts[i]) <= radius + 1e-6)
        if idx in seen:
            continue
        seen.add(idx)
        w = sum(weights[i] for i in idx)
        if w < best_w - 1e-9:
            continue
        r = min_enclosing_circle([pts[i] for i in idx])[1] if idx else 0.0
        if w > best_w + 1e-9 or r < best_r:
            best_idx, best_w, best_r = list(idx), w, r
    if not best_idx:
        return [], (0.0, 0.0)
    return best_idx, min_enclosing_circle([pts[i] for i in best_idx])[0]


def _spell_total_damage(name: str) -> float | None:
    if _STATS is None:
        return None
    cs, levels, _ = _STATS
    try:
        dmg = cs.card(name)["spell"]["damage"].get(str(levels.get(name, 1)))
    except Exception:
        return None
    return None if dmg is None else float(dmg) * SPELLS[name]["waves"]


def unit_stake(u: dict, cards: dict, spell: str) -> tuple[float, float]:
    """(elixir value of this unit's share of its card, fraction of it the spell destroys). An untyped unit is assumed to be one
    1-elixir swarm unit that dies (the old behaviour: Arrows on an untyped clump)."""
    t = u.get("type")
    if not t:
        return 1.0, 1.0
    cost = (cards.get(t) or {}).get("cost")
    count = UNIT_COUNT_FIX.get(t)
    hp = None
    if _STATS is not None:
        cs, _, enemy_level = _STATS
        try:
            cost = cost if cost is not None else cs.cost(t)
            count = count or cs.count(t)
            hp = cs.hp(t, enemy_level)
        except Exception:
            pass
    share = float(cost if cost is not None else 3) / max(1, count or 1)
    dmg = _spell_total_damage(spell)
    if hp is None or dmg is None:
        return share, 0.5       # unknown hp: assume half destroyed (labelled assumption)
    return share, min(1.0, dmg / max(1.0, hp * float(u.get("hp", 1.0) or 1.0)))


def plan_spell(name: str, units: list[dict], cards: dict, lead_s: float, max_units: int = 16) -> dict | None:
    """Aim `name` at the units: predict each `lead_s` + travel time ahead, then centre the spell on the best-covered group.
    None when nothing worth hitting is left (buildings are skipped). Fields: x, y (aim, ref px), now_x, now_y (where the
    covered units are now), n (units inside), killed (units mostly destroyed), value (elixir value destroyed), cost, lead_s."""
    sp = SPELLS[name]
    us = [u for u in units if not is_building_type(u.get("type"))]
    if not us:
        return None
    stakes = [unit_stake(u, cards, name) for u in us]
    order = sorted(range(len(us)), key=lambda i: -stakes[i][0] * stakes[i][1])[:max_units]
    us, stakes = [us[i] for i in order], [stakes[i] for i in order]
    lead = lead_s + sp["travel_s"]
    pts = [_tp(*predict(u, lead)) for u in us]
    idx, centre = best_cover(pts, [s * f + 0.05 for s, f in stakes], sp["radius_t"] - SPELL_MARGIN_T)
    if not idx:
        return None
    ax, ay = _from_tp(centre)
    cov = [us[i] for i in idx]
    return {"card": name, "x": ax, "y": ay, "n": len(idx), "killed": sum(1 for i in idx if stakes[i][1] >= 0.5),
            "value": sum(stakes[i][0] * stakes[i][1] for i in idx), "cost": (cards.get(name) or {}).get("cost", 3),
            "now_x": sum(u["x"] for u in cov) / len(cov), "now_y": sum(u["y"] for u in cov) / len(cov), "lead_s": lead}


def other(lane: str) -> str:
    return "left" if lane == "right" else "right"


def support_x(lane: str) -> float:
    """Support column: the lane's column nudged toward the centre, so it is not stacked on the answer."""
    return LANE_X[lane] + (STAGGER_PX if lane == "left" else -STAGGER_PX)


def lane_of(x: float) -> str:
    return "left" if x < CENTER_X else "right"     # the measured centre line, not REF_W/2


def to_frame(x_ref: float, y_ref: float, win: dict, frame_scale: float) -> list[int]:
    """Reference-window px -> the coordinates computer-use clicks expect (screenshot frame px)."""
    px = win["left"] + x_ref * win["width"] / REF_W
    py = win["top"] + y_ref * win["height"] / REF_H
    return [round(px * frame_scale), round(py * frame_scale)]


def advise(state: dict, kb: dict, frame_scale: float, memory: dict | None = None) -> dict:
    """`memory` is an optional dict the caller keeps between calls (for example the executor); it holds the lane
    of the last push so consecutive pushes can alternate lanes (Ian77, Nov 2026)."""
    memory = memory if memory is not None else {}
    if state.get("status") != "ok":
        return {"action": "wait", "why": f"recorder status is {state.get('status')}"}
    if not state.get("in_match"):
        return {"action": "wait", "why": "not in a battle"}
    elixir = state.get("elixir")
    hand = state.get("hand") or []
    win = state.get("window")
    if elixir is None or len(hand) < 4 or not win:
        return {"action": "wait", "why": "hand or elixir unknown for this frame"}

    cards = kb["cards"]
    slots = []
    for h in hand:
        name = h.get("card") if h.get("state") == "card" else None
        slots.append({"slot": h["slot"], "name": name, "cost": (cards.get(name) or {}).get("cost") if name else None,
                      "ready": h.get("state") == "card"})

    plan: list[dict] = []
    left = {"e": float(elixir)}
    used: set[int] = set()

    def available() -> dict[str, dict]:
        return {s["name"]: s for s in slots
                if s["ready"] and s["name"] and s["cost"] is not None and s["slot"] not in used and s["cost"] <= left["e"]}

    def add(slot: dict, lane: str, why: str, y: float | None = None, x: float | None = None) -> None:
        tx = LANE_X[lane] if x is None else x
        ty = (MY_TOWER_Y - 70) if y is None else y
        plan.append({"action": "play", "slot": slot["slot"], "card": slot["name"], "cost": slot["cost"], "lane": lane,
                     "from_frame": to_frame(SLOT_CENTERS_X[slot["slot"]], SLOT_Y, win, frame_scale),
                     "to_frame": to_frame(tx, ty, win, frame_scale), "to_ref": [round(tx), round(ty)],
                     "why": why})
        used.add(slot["slot"])
        left["e"] -= slot["cost"]

    enemies = [u for u in (state.get("enemy_units") or [])
               if not u.get("stale") and not is_ghost(u) and isinstance(u.get("x"), (int, float)) and isinstance(u.get("y"), (int, float))]   # ghosts never trigger plays
    threats = [u for u in enemies if u["y"] >= THREAT_Y]
    towers = state.get("towers") or {}
    opp = state.get("opponent") or {}

    last_cost = opp.get("last_deploy_cost")
    spent_defending = {"n": 0}

    def defence_budget_left(extra: int) -> bool:
        """False when adding `extra` elixir would make this defence cost more than their last play plus slack."""
        if last_cost is None:
            return True
        return spent_defending["n"] + extra <= last_cost + DEFENSE_SLACK

    cycle_risky = ((opp.get("cycle") or {}).get("verdict") == "risky")   # a Giant counter is probably in their hand: wait for a full bar so the push has backup
    waiting: list[str] = []

    def can_spend_extra(cost: float, first: bool = False) -> bool:
        """An optional card (support, a second answer, a Fireball) must leave RESERVE_RISKY elixir when the cycle verdict is risky."""
        return first or not cycle_risky or left["e"] - cost >= RESERVE_RISKY

    answers: list[dict] = memory.setdefault("answers", [])
    tower_wait: dict = memory.setdefault("tower_wait", {})     # lane -> time its current cheap group was first seen

    def recent_answer(lane: str, x: float, y: float, now_t: float) -> dict | None:
        """The latest defensive play still engaging this group: same lane, near the group, played within the last 12 s."""
        answers[:] = [a for a in answers if 0 <= now_t - a["t"] <= 12.0]
        near = [a for a in answers if a["lane"] == lane and abs(a["x"] - x) <= GROUP_MATCH_PX and abs(a["y"] - y) <= GROUP_MATCH_PX]
        return max(near, key=lambda a: a["t"]) if near else None

    def answer_blocks(rec: dict, group: list[dict], now_t: float) -> bool:
        """True while the answer is still travelling or fighting. It stops blocking when the group has new types, has grown by 2 or
        more units, or (after ENGAGE_S) is still healthy and at the tower, i.e. the hp states say the answer is not winning."""
        el = now_t - rec["t"]
        if el >= DEFENSE_WAIT_S:
            return False
        if {u.get("type") for u in group if u.get("type")} - set(rec["types"]):
            return False
        if len(group) >= rec["n"] + 2:
            return False
        hp = sum(u.get("hp", 1.0) for u in group) / len(group)
        near_tower = any(u["y"] >= MY_TOWER_Y - 110 for u in group)
        return not (el >= ENGAGE_S and near_tower and hp >= 0.85 and len(group) >= rec["n"])

    def note_answer(lane: str, group: list[dict], played: list[dict]) -> None:
        _, gx, gy = best_clump(group)
        answers.append({"t": float(state.get("t") or 0), "lane": lane, "x": gx, "y": gy, "n": len(group),
                        "types": sorted({u.get("type") for u in group if u.get("type")}), "cards": [p["card"] for p in played]})

    # ---- 1) threats, most advanced lane first
    lanes: dict[str, list[dict]] = {}
    for u in enemies:
        if u["y"] >= ARROW_Y:
            lanes.setdefault(lane_of(u["x"]), []).append(u)
    def handle_lane(lane: str, watch: list[dict]) -> None:
        avail = available()
        w_types = Counter(u.get("type") for u in watch if u.get("type"))
        w_dom = w_types.most_common(1)[0][0] if w_types else None
        clump_n, kx, ky = best_clump(watch)
        now_t = float(state.get("t") or 0)
        # one answer per group per engagement: a card already sent at this group is still travelling / fighting (swarm rule)
        rec = recent_answer(lane, kx, ky, now_t)
        if rec is not None and answer_blocks(rec, watch, now_t):
            waiting.append(f"{lane} lane: {'+'.join(rec['cards'])} was played {now_t - rec['t']:.1f} s ago against this group; waiting "
                           f"{DEFENSE_WAIT_S:.1f} s for it to engage before adding more")
            return
        # Arrows / Fireball on a clump as soon as it is in range of the bridge, before it reaches the tower, aimed at where
        # the units WILL be when the spell lands, centred so the most units are inside the radius
        last_ar = memory.get("last_arrows")          # (t, x, y): the stuck arrows of our own spell look like an enemy clump
        arrows_echo = (last_ar is not None and 0 <= now_t - last_ar[0] <= ARROWS_ECHO_S
                       and abs(kx - last_ar[1]) <= ARROWS_ECHO_PX and abs(ky - last_ar[2]) <= ARROWS_ECHO_PX)
        lead0 = min(MAX_LEAD_S, max(0.0, float(state.get("age_s") or 0.0)) + float(state.get("drag_s", DRAG_LATENCY_S)))
        best_sp = None
        wt_hp = towers.get("your_left") if lane == "left" else towers.get("your_right")
        for sp_name in SPELLS:
            if sp_name not in avail:
                continue
            pl = plan_spell(sp_name, watch, cards, lead0)
            if pl is None:
                continue
            if sp_name == "Arrows":
                ok = (clump_n >= 3 and pl["killed"] >= 3 and (w_dom in (None,) + tuple(SWARM_TYPES) or pl["killed"] >= 4)
                      and not (arrows_echo and abs(pl["now_x"] - last_ar[1]) <= ARROWS_ECHO_PX
                               and abs(pl["now_y"] - last_ar[2]) <= ARROWS_ECHO_PX))
                # round 3: a 3 elixir spell on 1-2 elixir of Skeletons is a losing trade (the logs: 72 % of our elixir went on such answers);
                # with a healthy tower in that lane (known) it needs to win the trade, with a hurt or unknown tower it keeps the old rule
                if ok and wt_hp is not None and wt_hp >= 0.6 and pl["value"] < pl["cost"] - 0.5:
                    ok = False
            else:   # Fireball: positive elixir trade by the cardstats table; a lone unit only when it is worth a lot more than the spell
                need = pl["cost"] + (1.0 if pl["n"] == 1 else 0.0)
                ok = pl["value"] >= need and can_spend_extra(pl["cost"], first=not plan)
            if ok and (best_sp is None or (pl["value"] - pl["cost"]) > (best_sp["value"] - best_sp["cost"])):
                best_sp = pl
        if best_sp is not None:
            sp_name = best_sp["card"]
            if sp_name == "Arrows":
                memory["last_arrows"] = (now_t, best_sp["x"], best_sp["y"])
            add(avail[sp_name], lane, f"{best_sp['n']} enemy units ({w_dom or 'type unknown'}) heading down the {lane} lane: {sp_name} "
                f"aimed at the predicted spot {best_sp['lead_s']:.2f} s ahead, centred so {best_sp['n']} are inside the radius "
                f"(elixir value {best_sp['value']:.1f} for {best_sp['cost']})", y=best_sp["y"], x=best_sp["x"])
            plan[-1]["aim"] = {k: best_sp[k] for k in ("x", "y", "now_x", "now_y", "lead_s", "n", "killed", "value")}
            return
        if w_dom == "Wall Breakers":
            # rule 16: answer them early (before the bridge); cheap / ranged cards in the middle, so a split pair is covered
            cand = next((c for c in WALL_BREAKER_ANSWERS if c in avail), None)
            if cand:
                add(avail[cand], lane, f"Wall Breakers heading down the {lane} lane: {cand} in the middle ({CENTER_X}, {KITE_Y}) covers a "
                    f"split pair (research round 2 rule 16: BrainDead, Hypo)", y=KITE_Y, x=CENTER_X)
                return
        group = [u for u in watch if u["y"] >= THREAT_Y]
        if not group:
            tower_wait.pop(lane, None)
            return                              # still on their side of the bridge: keep watching
        n = len(group)
        types = Counter(u.get("type") for u in group if u.get("type"))
        dominant = types.most_common(1)[0][0] if types else None
        swarm_like = dominant in SWARM_TYPES or clump_n >= 3 or (dominant is None and n >= 2)
        tower_hp = (towers.get("your_left") if lane == "left" else towers.get("your_right"))
        tk = tank_of(group)
        if tk is not None:
            # round 3: answer the tank by its hit points, not the swarm around it (a Giant with Skeletons was "swarm-like" and got a Knight)
            dominant, swarm_like = tk["type"], False
            if all(u["y"] < TANK_TRIGGER_Y for u in group):
                waiting.append(f"{lane} lane: {dominant} has not reached the river yet; the defender meets it inside the towers' range")
                return
        if n == 1 and dominant in TOWER_HANDLES and tower_hp is not None and tower_hp >= HOLD_TOWER_HP:
            return                              # conservative: one small unit and a healthy tower, save the elixir
        if tk is None and tower_hp is not None and tower_hp >= TOWER_TANK_HP and elixir < 9.3:
            value = group_value(group, cards)
            if value <= TOWER_TANK_VALUE and not any(u.get("type") in KITE_TYPES | PULL_TYPES | RAM_TYPES for u in group):
                first = tower_wait.setdefault(lane, now_t)
                if now_t - first < TOWER_TANK_PATIENCE_S:
                    waiting.append(f"{lane} lane: the group is worth {value:.1f} elixir and the tower is at {tower_hp:.0%}: let the tower "
                                   f"tank it for {TOWER_TANK_PATIENCE_S:.0f} s before spending a card")
                    return
        if all(u.get("hp", 1.0) <= FINISHED_HP for u in group) and (tower_hp is None or tower_hp >= 0.5):
            return                              # nearly dead already: do not commit a card late, the tower finishes it
        pick = None
        if dominant == "Hog Rider" and "Goblin Cage" in avail:
            # rule 9 (Hypo, BrainDead): in the Hog's lane, in line with the tower, four tiles from the river - NOT the centre
            px, py = _lane_pt(lane, HOG_CAGE_ROW)
            add(avail["Goblin Cage"], lane, f"Hog Rider in the {lane} lane: Goblin Cage in line with the {lane} tower, four tiles from "
                f"the river ({px}, {py}), not the centre (research round 2 rule 9: Hypo, BrainDead)", y=py, x=px)
            return
        if dominant in PULL_TYPES and "Goblin Cage" in avail:
            # a building four tiles from the river, centred: the attacker walks into the range of both princess towers
            # (Pixen Lab #2); it also saves Mini P.E.K.K.A for the counter-push
            add(avail["Goblin Cage"], lane, f"{dominant} in the {lane} lane: Goblin Cage in the middle ({CENTER_X}, {KITE_Y}) pulls it "
                f"through both princess towers (Pixen Lab, Feb 2026 placement #2)", y=KITE_Y, x=CENTER_X)
            return
        spell_risk = bool(spell_may_be_in_hand(opp))
        if dominant in RAM_TYPES:
            # rule 10: Mini P.E.K.K.A (or Knight) walks in; no building or Skeleton pull (Hypo x2, Pixen comment). Placed in the
            # lane next to the princess tower so it meets the ram / the Royal Giant as it comes into range
            avail = {k: v for k, v in avail.items() if k not in NO_PULL_CARDS}
            cand = next((c for c in RAM_ANSWERS if c in avail), None)
            if cand:
                px, py = _lane_pt(lane, _tiles.KEY_PLACEMENTS["front_of_left_princess"]["row"])
                spent_defending["n"] += avail[cand]["cost"]
                add(avail[cand], lane, f"{dominant} in the {lane} lane: {cand} walks in beside the tower, no pull "
                    f"(research round 2 rule 10: Hypo, Pixen Lab comment)", y=py, x=px)
                return
        if dominant == "Mega Knight" and "Goblin Cage" in avail:
            # rule 9 (Sleepy): opposite lane, two tiles from the river, so the Mega Knight jumps away from our tower
            opp_lane = other(lane)
            px, py = _lane_pt(opp_lane, MK_CAGE_ROW)
            add(avail["Goblin Cage"], opp_lane, f"Mega Knight in the {lane} lane: Goblin Cage in the {opp_lane} lane two tiles from the "
                f"river pulls it away (research round 2 rule 9, Sleepy)", y=py, x=px)
            return
        if dominant in CART_CLASS and "Skeletons" in avail and not spell_risk:
            k = _tiles.KEY_PLACEMENTS["skeleton_pull_" + lane]
            add(avail["Skeletons"], lane, f"{dominant} in the {lane} lane: Skeletons at the pull tile ({k['x']}, {k['y']}) drag it off "
                f"its path (tiles.KEY_PLACEMENTS skeleton_pull_{lane}; cart-class pull, placement is an interpretation)",
                y=k["y"], x=k["x"])
            return
        if dominant in SKELETON_TARGETS and dominant not in KITE_TYPES and n <= 2 and "Skeletons" in avail and not spell_risk:
            k = _tiles.KEY_PLACEMENTS["skeleton_pull_" + lane]
            known = "their small spells are out of hand" if spell_may_be_in_hand(opp) is False else "no cycle data on their small spells"
            add(avail["Skeletons"], lane, f"{dominant} in the {lane} lane: Skeletons first, 1 elixir against a 2-4 elixir card "
                f"(research round 2 rule 4: ARCTO, Hypo, BrainDead; {known})", y=k["y"], x=k["x"])
            return
        if spell_risk and dominant in SKELETON_TARGETS:
            avail = {k: v for k, v in avail.items() if k != "Skeletons"}   # rule 4: no Skeletons into a spell that has cycled back
        if dominant in KITE_TYPES and n <= 2:
            for cand in KITERS:
                if cand == "Skeletons" and spell_risk:
                    continue                      # rule 4: a spell seen and cycled back would kill the decoy for nothing
                if cand in avail:
                    add(avail[cand], lane, f"{dominant} in the {lane} lane: put {cand} in the middle ({CENTER_X}, {KITE_Y}) so it turns "
                        f"toward the centre and both princess towers shoot it (Pixen Lab, Feb 2026 placement #1)",
                        y=KITE_Y, x=CENTER_X)
                    break
            if plan and plan[-1]["why"].startswith(dominant):
                return
        slow_hitters = ("Mini P.E.K.K.A",) if swarm_like else ()
        if dominant and not swarm_like:
            fk = fastest_killer(dominant, avail)
            if fk is not None:
                pick = (fk[0], f"{n} x {dominant} in the {lane} lane; {fk[0]} kills it fastest in the stats ({fk[1]:.0f} s, 2023 data, "
                               f"our card levels, enemy level assumed)")
        if pick is None and dominant and dominant in cards:
            for cand in sorted((c for c in cards[dominant]["answered_by"]
                                if c in avail and c not in slow_hitters and c not in SPELLS),   # spells are decided by plan_spell above, never as a fallback
                               key=lambda c: avail[c]["cost"]):
                pick = (cand, f"{n} x {dominant} in the {lane} lane; {cand} is a listed answer to {dominant}")
                break
        if pick is None:
            # Mini P.E.K.K.A is kept for a typed tank; an unknown single unit gets the cheaper card first (Innvader 1:01: save the counter)
            order = SWARM_ANSWERS if swarm_like else ("Knight", "Musketeer", "Archers", "Spear Goblins", "Minions", "Mini P.E.K.K.A")
            for cand in order:
                if cand in avail and can_hit(cand, dominant) is not False:
                    pick = (cand, f"{n} enemy unit(s) in the {lane} lane; {cand} is the cheapest sensible answer in hand "
                                  f"(enemy type {'unknown' if not dominant else dominant + ', no listed answer in hand'}"
                                  f"{'; swarm-like, so not Mini P.E.K.K.A (slow hit)' if swarm_like else ''})")
                    break
        if pick:
            card, why = pick
            spent_defending["n"] += avail[card]["cost"]
            if card in RANGED:
                add(avail[card], lane, why, y=RANGED_Y)
            else:
                # melee answers go low and toward the middle so BOTH princess towers engage the attacker
                # (Pixen Lab #1-#2, Not Satoshi 4:05, Vlakx 2026)
                mid_x = LANE_X[lane] + 0.5 * (CENTER_X - LANE_X[lane])
                add(avail[card], lane, why + "; placed toward the middle so both towers shoot", y=KITE_Y, x=mid_x)
            # ranged support behind a melee answer
            # rule 15 (don't panic and over-defend): add support only against a big unit or a group
            weakened = all(u.get("hp", 1.0) <= 0.5 for u in group)       # the first card may already be enough (rule 15)
            if (card not in RANGED and len(plan) < MAX_PLAN and (dominant in ("Giant", "Mini P.E.K.K.A") or n >= (5 if swarm_like else 3))
                    and not weakened):
                for sup in SUPPORT_ORDER:
                    if (sup in available() and defence_budget_left(available()[sup]["cost"])
                            and can_spend_extra(available()[sup]["cost"]) and can_hit(sup, dominant) is not False):
                        spent_defending["n"] += available()[sup]["cost"]
                        add(available()[sup], lane, f"support behind {card} in the {lane} lane, staggered", y=SUPPORT_Y,
                            x=support_x(lane))
                        break

    for ln in list(tower_wait):
        if ln not in lanes:
            tower_wait.pop(ln)                  # the cheap group is gone: the next one gets its own patience window
    for lane, watch in sorted(lanes.items(), key=lambda kv: -max(u["y"] for u in kv[1])):
        if len(plan) >= MAX_PLAN:
            break
        n0 = len(plan)
        handle_lane(lane, watch)
        if len(plan) > n0:
            note_answer(lane, watch, plan[n0:])

    if plan:
        return _finish(plan, left["e"], opp)

    if threats and waiting:
        return {"action": "hold", "why": waiting[0], "threat_lane": lane_of(threats[0]["x"])}
    if threats:
        return {"action": "hold", "why": f"threat in the {lane_of(threats[0]['x'])} lane but nothing affordable; elixir {elixir}",
                "threat_lane": lane_of(threats[0]["x"])}

    now_t = float(state.get("t") or 0)
    drained = opponent_drained(opp, now_t)               # round 3: not when the estimator is inconsistent (it over-counts deploys 2-3x)
    push_at = PUSH_ELIXIR_DOUBLE if now_t >= DOUBLE_ELIXIR_S else PUSH_ELIXIR
    friendly = [u for u in (state.get("friendly_units") or []) if not u.get("stale")]
    reserve = RESERVE_RISKY if cycle_risky else DEFENSIVE_RESERVE

    # ---- 1b) round 3, rule 21 rebuilt on numbers: a spell at an enemy princess tower when the damage (30 % of the spell against a
    #          crown tower, tower_spell_damage) finishes it, or finishes it together with units already there, or chips it while
    #          the opponent is drained
    best_t = None
    for tl in ("left", "right"):
        bar = towers.get("enemy_" + tl)
        if bar is None:
            continue
        ch = tower_spell_choice(bar, available(), friendly_near_tower(friendly, tl), drained, elixir, reserve)
        if ch is not None and (best_t is None or ch["rank"] < best_t[1]["rank"]):
            best_t = (tl, ch)
    if best_t is not None:
        tl, ch = best_t
        tx, ty = ENEMY_TOWER_XY[tl]
        add(available()[ch["card"]], tl, f"enemy {tl} tower is at {towers['enemy_' + tl]:.0%} (about {ch['left']:.0f} hp at the assumed "
            f"{ENEMY_PRINCESS_HP}): {ch['card']} does {ch['dmg']:.0f} to a crown tower, {ch['kind']}", y=ty, x=tx)
        return _finish(plan, left["e"], opp)

    # ---- 1b2) round 3: Fireball at a clump on THEIR side (support behind a tank, Musketeer plus friends) when it wins the elixir trade
    avail = available()
    if "Fireball" in avail and elixir - avail["Fireball"]["cost"] >= 2.0:
        lead0 = min(MAX_LEAD_S, max(0.0, float(state.get("age_s") or 0.0)) + float(state.get("drag_s", DRAG_LATENCY_S)))
        pl = plan_spell("Fireball", [u for u in enemies if 100 <= u["y"] < ARROW_Y], cards, lead0)
        if pl is not None and pl["killed"] >= 2 and pl["value"] >= pl["cost"] + OFFENCE_SPELL_MARGIN and can_spend_extra(pl["cost"]):
            add(avail["Fireball"], lane_of(pl["x"]), f"{pl['n']} enemy units clumped on their side ({pl['killed']} would die): Fireball worth "
                f"{pl['value']:.1f} elixir for {pl['cost']} (trade +{pl['value'] - pl['cost']:.1f})", y=pl["y"], x=pl["x"])
            plan[-1]["aim"] = {k: pl[k] for k in ("x", "y", "now_x", "now_y", "lead_s", "n", "killed", "value")}
            return _finish(plan, left["e"], opp)

    # ---- 1c) rule 14: an enemy tank building up on their side is answered by cheap pressure in the OTHER lane
    tank = next((u for u in enemies if u.get("type") == "Giant" and u["y"] < RIVER_Y - 20), None)
    if (tank is not None and elixir >= 5 and now_t >= EARLY_INFO_S
            and memory.get("pressured_tank") != (round(tank["x"] / 40), round(tank["y"] / 40))
            and not ("Giant" in available() and elixir >= push_at)):
        memory["pressured_tank"] = (round(tank["x"] / 40), round(tank["y"] / 40))   # once per Giant position bucket, no spam
        avail = available()
        for cand in PRESSURE_CARDS:
            if cand in avail and elixir - avail[cand]["cost"] >= reserve:
                lane_p = other(lane_of(tank["x"]))
                add(avail[cand], lane_p, f"enemy Giant is building a push in the {lane_of(tank['x'])} lane: {cand} in the {lane_p} lane "
                    f"forces them to split their elixir (cheap pressure, not a dump)", y=MY_TOWER_Y - 85)
                return _finish(plan, left["e"], opp)

    # ---- 1d) they just played a 4+ elixir card (about ten elixir, back of their side): cheap pressure on the OTHER lane
    #          before they can rebuild (Vlakx Sep 2025 5:01, Miyagi 2:06, Not Satoshi Dec 2025 1:02); a drained opponent or a
    #          full bar is handled by the push below instead
    ld_t, ld_x = opp.get("last_deploy_t"), opp.get("last_deploy_x")
    if (not drained and elixir < push_at and elixir >= 5 and (opp.get("last_deploy_cost") or 0) >= 4
            and ld_t is not None and ld_x is not None and 0 <= now_t - ld_t <= 4.0):
        avail = available()
        for cand in PRESSURE_CARDS:
            if cand in avail and elixir - avail[cand]["cost"] >= reserve:
                lane_p = other(lane_of(ld_x))
                add(avail[cand], lane_p, f"they just spent {opp['last_deploy_cost']} elixir in the {lane_of(ld_x)} lane: {cand} in the "
                    f"{lane_p} lane before they rebuild (cheap pressure, not a dump)", y=MY_TOWER_Y - 85)
                return _finish(plan, left["e"], opp)

    # ---- 1e) round 3: the tank is on its way: support goes behind it once it has reached the river, one card at a time
    tr = memory.get("tank")
    if tr is not None and not (0 <= now_t - tr["t"] <= 30.0):
        memory.pop("tank", None)
        tr = None
    if tr is not None and tr.get("n", 0) < 2 and now_t - tr["t"] >= FOLLOW_SUPPORT_AFTER_S:
        lx = LANE_X[tr["lane"]]
        lead_units = [u for u in friendly if abs(u.get("x", -999) - lx) <= 90 and u.get("y", 9999) <= FOLLOW_SUPPORT_MIN_Y
                      and u.get("hp", 1.0) >= 0.3]
        avail = available()
        if lead_units:
            fy = min(u["y"] for u in lead_units)
            for cand in FOLLOW_ORDER:
                if cand in avail and left["e"] - avail[cand]["cost"] >= (1.0 if not cycle_risky else RESERVE_RISKY):
                    sy = min(SUPPORT_Y, fy + 3 * _tiles.ROW_PITCH)
                    add(avail[cand], tr["lane"], f"the tank is at the river in the {tr['lane']} lane ({now_t - tr['t']:.0f} s after it was "
                        f"played): {cand} right behind it, support only after the tank has crossed (round 3)", y=sy, x=support_x(tr["lane"]))
                    tr["n"] = tr.get("n", 0) + 1
                    return _finish(plan, left["e"], opp)

    # ---- 2) push: counter-push survivors, Giant when drained or near the cap, cheap punish, then support behind it
    el, er = towers.get("enemy_left"), towers.get("enemy_right")
    lane = "right"
    if el is not None and er is not None and abs(el - er) < TIE_TOWER_DIFF:
        # even towers: alternate lanes so the opponent cannot defend the tower and the tank together
        lane = other(memory["push_lane"]) if memory.get("push_lane") in ("left", "right") else "right"
    elif el is not None and (er is None or el < er):
        lane = "left"
    elif er is None and el is not None:
        lane = "left"
    last_x = opp.get("last_deploy_x")
    if drained and last_x is not None:
        lane = "left" if lane_of(last_x) == "right" else "right"   # they cannot defend there and push back at once
    survivors = [u for u in friendly   # our own tank on its way (rule 1e handles its support) is not a survivor
                 if COUNTER_PUSH_ZONE[0] <= u.get("y", 0) <= COUNTER_PUSH_ZONE[1] and u.get("hp", 1.0) >= 0.3
                 and not (tr is not None and lane_of(u["x"]) == tr["lane"])]
    counter = bool(survivors) and not drained
    if counter:
        lane = lane_of(survivors[0]["x"])             # push where our survivor already is
    avail = available()
    early_info = now_t < EARLY_INFO_S and (opp.get("deploys_seen") or 0) < 2
    # elixir lead (round 3): ours minus the opponent's estimate when the estimate is consistent; unknown otherwise
    opp_mid = opp.get("elixir_est")
    lead = (elixir - float(opp_mid)) if (opp_mid is not None and opponent_estimate_trusted(opp, now_t)) else None
    # rule 11: Mortar / X-Bow in their back -> tank in the lane opposite it so it stays locked on the tower
    siege = next((b for b in live_buildings(enemies) if b.get("type") in SIEGE_BUILDINGS and b["y"] < RIVER_Y), None)
    # rule 12: a Mega Knight on the board -> no stacked push; the win condition goes alone in the lane opposite it
    mk = next((u for u in enemies if u.get("type") == "Mega Knight" and not u.get("stale")), None)
    siege_push = siege is not None and elixir >= SIEGE_MIN_ELIXIR and not early_info
    if siege is not None:
        lane = other(lane_of(siege["x"]))
    if mk is not None:
        lane = other(lane_of(mk["x"]))
    # rule 6: never send the Giant into a lane that has a live enemy building (Inferno / Cannon / Tesla...): use the other, else wait
    blocked = {lane_of(b["x"]) for b in live_buildings(enemies)}
    giant_ok = True
    if lane in blocked:
        lane = other(lane)
        giant_ok = lane not in blocked
    # a counter-push Giant behind a survivor needs elixir to spare (it would leak otherwise) and no known elixir deficit; below that
    # the survivor gets a support card first (round 3: the 11 recorded survivor plays; scenario 13)
    counter_giant = counter and elixir >= GIANT_COUNTER_MIN and (lead is None or lead >= 1.0)
    if ("Giant" in avail and giant_ok and ((elixir >= push_at + (1 if cycle_risky else 0) and not early_info and not counter)
                                           or (drained and elixir >= GIANT_DRAINED_MIN) or counter_giant or siege_push)):
        why = ("opponent elixir is low even at the upper bound (and the estimate is consistent), push the lane opposite their last play; "
               if drained else f"a surviving unit is at the bridge and we have {elixir:.1f} elixir: Giant behind it; " if counter
               else "elixir near cap; ")
        if siege is not None:
            why = (f"enemy {siege['type']} in the {lane_of(siege['x'])} lane: tank in the opposite lane keeps it locked on the tower "
                   f"(research round 2 rule 11: Hypo); ")
        if mk is not None:
            why += "Mega Knight on the board: Giant goes alone in the opposite lane, no stacked push (rule 12: Sleepy, BrainDead); "
        if blocked:
            why += f"lane chosen away from the enemy building(s) in the {'/'.join(sorted(blocked))} lane (rule 6: BrainDead, Abdod, Hypo); "
        add(avail["Giant"], lane, why + f"Giant in the {lane} lane, support follows once it is at the river", y=MY_TOWER_Y - 100)
        memory["push_lane"] = lane
        memory["tank"] = {"t": now_t, "lane": lane, "n": 0}       # round 3: tank first, support later (rule 1e)
        return _finish(plan, left["e"], opp)
    if counter and elixir >= 6:
        for cand in SURVIVOR_SUPPORT:
            if cand in avail and elixir - avail[cand]["cost"] >= 1.0:
                add(avail[cand], lane, f"a surviving unit is at the bridge: {cand} behind it turns the defence into a push", y=SUPPORT_Y,
                    x=support_x(lane))
                memory["push_lane"] = lane
                return _finish(plan, left["e"], opp)
    if drained and elixir >= 6:
        # no Giant in hand but they are low and the estimate holds: bridge spam in the lane opposite their last play (round 3: one card
        # at the bridge, not a stack)
        for cand in PUSH_ORDER:
            if cand in avail and elixir - avail[cand]["cost"] >= 2.0:
                add(avail[cand], lane, f"opponent is drained: {cand} at the bridge in the {lane} lane before they can rebuild (bridge spam)",
                    y=BRIDGE_ROW_Y)
                memory["push_lane"] = lane
                return _finish(plan, left["e"], opp)

    # ---- 3) never sit at the cap
    if elixir >= 9.3 and avail:
        spread = [c for c in SPREADERS if c in avail]
        if len(spread) >= 2 and not early_info:
            # double-lane pressure: one cheap card in each lane forces the opponent to answer both
            add(avail[spread[0]], "left", f"elixir {elixir} is at the cap; {spread[0]} on the left to pressure both lanes", y=MY_TOWER_Y - 60)
            nxt = available()
            second = next((c for c in spread[1:] if c in nxt), None)
            if second:
                add(nxt[second], "right", f"{second} on the right: double-lane pressure", y=MY_TOWER_Y - 60)
        else:
            s = min(avail.values(), key=lambda c: c["cost"])
            add(s, lane, f"elixir {elixir} is at the cap; spend the cheapest card", y=MY_TOWER_Y - 90)
        return _finish(plan, left["e"], opp)

    return {"action": "hold", "why": f"no threat, elixir {elixir}; save for a push or an answer",
            "opponent_est": opp.get("elixir_est")}


def _finish(plan: list[dict], elixir_left: float, opp: dict) -> dict:
    out = dict(plan[0])
    out["plan"] = plan
    out["elixir"] = round(elixir_left + sum(p["cost"] for p in plan), 1)
    out["elixir_after_plan"] = round(elixir_left, 1)
    out["opponent_est"] = opp.get("elixir_est")
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--state", type=Path, default=ROOT / "state" / "latest.json")
    ap.add_argument("--cards", type=Path, default=ROOT / "cards.json")
    ap.add_argument("--frame-scale", type=float, default=None,
                    help="screenshot frame px per physical px (default 868 / screen height)")
    a = ap.parse_args()
    try:
        state = json.loads(a.state.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:      # the recorder may be mid-replace
        print(json.dumps({"action": "wait", "why": f"cannot read state: {exc}"}))
        return 0
    kb = json.loads(a.cards.read_text(encoding="utf-8"))
    scale = a.frame_scale or (868 / state["window"]["screen_h"] if state.get("window", {}).get("screen_h") else 0.7234)
    print(json.dumps(advise(state, kb, scale)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
