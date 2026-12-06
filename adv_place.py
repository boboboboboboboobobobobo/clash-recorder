"""Placement pass for an already chosen play (2026-12-05). It never changes WHICH card is played or whether it is played, only where.

    out = adv_place.apply(state, kb, frame_scale, memory, out)      # in advise.advise(), after r25_meet_gate (the last rule that moves a play)
    adv_place.legal((col, row), down=("right",))                    # may a troop / building be dropped on this tile?

What is measured and what is not
--------------------------------
MEASURED (tools: scratchpad place/fail.py, place/land.py; state/exec_log.jsonl, 10,799 executed plays matched to a confirm / unconfirm event):
* Pocket. Two saved real-match frames show the red no-deploy overlay with one enemy princess tower down
  (state/ends/20261127-183423_m1_last_hud.jpg: right tower down; state/ends/20261127-172425_m5_last_hud.jpg: left tower down). Sampled per tile on
  the 18 x 32 grid of clash_recorder/tiles.py, the tiles that are NOT red are rows 11..14 and the 9 columns of the fallen tower's side
  (0..8 or 9..17): four rows deep from the enemy bank, up to the centre line. Row 10 is red in both frames.
* A click on a tile that is not deployable is not refused: the card still leaves the hand (clicks on our own princess tower tiles (3,24) / (14,24):
  783 plays, 761 confirmed; clicks on the enemy side with both enemy towers standing: 12 of 12 confirmed). The game moves the drop to a tile of its
  own choice, so an illegal target means a placement nobody chose.
* 783 of 2,918 ranged plays (Musketeer, Archers, Spear Goblins) were clicked on our own princess tower (y 537 on the tower column).
NOT MEASURED (rules of thumb, each behind its own switch below):
* where the game puts a drop made on a tower tile (119 unit sightings: most often about one row in front of the tower; noisy);
* the effect on tower damage of rules B, C, D below. No replay or live match was run with this module.
* whether the river tiles on the pocket side can be used (treated as not deployable).

The adjustments, in order (spells are never touched; a play whose reason says kite / pull / OVERRIDE keeps its tile except for legality):
B  a defensive building against an incoming push goes on one exact central tile: row 20 (the 4th tile from the river), column 8 (push on the
   left) or 9 (push on the right), when it was aimed on a tile boundary or outside the central box.
C  a ranged troop is not dropped in front of (or level with) our front-most unit in that lane: it goes two rows behind it.
D1 a melee defender against troop-targeting attackers that have not reached the tower is not dropped on the outside of the lane: at least two
   columns inside the tower column, so the attacker is dragged toward the middle and both towers.
D2 a troop is not dropped within 1.5 tiles of another of our troops (or of the play before it in the same plan): two columns to the side, so one
   splash does not hit both.
E  the final tile is legal: our half (rows 17..31), not on our towers, or the pocket of a fallen enemy tower (rows 11..14 of that side). A ranged
   troop aimed on our princess tower goes beside it on the inner side, not in front of it.
"""
from __future__ import annotations

import math
import sys
from pathlib import Path
from typing import Iterable, Optional

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from clash_recorder import tiles as T  # noqa: E402

# ---- switches and numbers -----------------------------------------------------------------------------------------------------------------------
GATE = True
GATE_BUILDING = True          # B
GATE_RANGED = True            # C
GATE_PULL = True              # D1
GATE_SPREAD = True            # D2
GATE_LEGAL = True             # E

POCKET_ROWS = (11, 14)        # MEASURED on two frames (module docstring): deployable rows on the enemy side once that side's princess tower is down
POCKET_DOWN_S = 6.0           # the tower must have been gone this long (same as advise.R30_DOWN_S: the overlay opens after the collapse)
OWN_ROWS = (T.FIRST_OWN_ROW, T.ROWS - 1)      # 17..31
BUILDING_ROW = 20.0           # the 4th tile from the river (rows 17, 18, 19, 20)
BUILDING_COL = {"left": 8.0, "right": 9.0}    # the centre column on the side of the push
BUILDING_BOX = (3.0, 18.0, 22.0)              # central box: at most 3 columns from the centre line, rows 18..22
RANGED_BEHIND_ROWS = 2.0      # C: rows behind our front unit
RANGED_LEVEL_ROWS = 1.0       # C: "in front of" = less than this many rows behind it
RANGED_NEAR_COLS = 4.0        # C: the front unit counts when it is this close sideways ...
RANGED_NEAR_ROWS = 7.0        # ... and the drop is at most this many rows in front of it
PULL_INSIDE_COLS = 2.0        # D1: columns inside the tower column
PULL_MAX_Y = 433.0            # D1: attackers deeper than this are at the tower: the earlier rules drop the answer on them (advise round 10)
SPREAD_TILES = 1.5            # D2
SPREAD_SHIFT_COLS = 2.0
MIN_MOVE_PX = 6.0             # a smaller correction is not worth a different click

RANGED_FALLBACK = {"Musketeer", "Archers", "Spear Goblins", "Bomber", "Wizard", "Dart Goblin", "Princess", "Firecracker", "Magic Archer", "Ice Wizard",
                   "Electro Wizard", "Witch", "Executioner", "Hunter", "Flying Machine"}
BUILDING_FALLBACK = {"Cannon", "Tesla", "Inferno Tower", "Bomb Tower", "Goblin Cage", "Tombstone", "Furnace", "Goblin Hut", "Barbarian Hut",
                     "Mortar", "X-Bow", "Elixir Collector"}
SPELL_FALLBACK = {"Arrows", "Fireball", "Zap", "The Log", "Log", "Rocket", "Poison", "Lightning", "Giant Snowball", "Freeze", "Rage", "Tornado",
                  "Earthquake", "Goblin Barrel", "Graveyard", "Miner", "Royal Delivery", "Barbarian Barrel", "Void", "Vines",
                  "Goblin Drill"}   # 2026-12-06: a tunnel building that may land on their half: its tile is cardlogic's, like the Miner's
SIEGE = {"Mortar", "X-Bow", "Elixir Collector"}
WINCON_FALLBACK = {"Giant", "Hog Rider", "Battle Ram", "Royal Giant", "Golem", "Balloon", "Goblin Giant", "Ram Rider", "Royal Hogs", "Wall Breakers"}
LOCK_FALLBACK = {"Giant", "Hog Rider", "Golem", "Balloon", "Royal Giant", "Goblin Giant", "Battle Ram", "Ram Rider"}
KEEP_WORDS = ("kite", "pull", "OVERRIDE")
REF_W, REF_H = 524, 868


# ---- the advisor's helpers, when it is loaded (never imported at module level: advise.py imports this file) ------------------------------------------
def _adv():
    for name in ("advise", "__main__"):
        m = sys.modules.get(name)
        if m is not None and hasattr(m, "to_frame") and hasattr(m, "is_spell_card"):
            return m
    return None


def _call(fn_name: str, default, *args):
    m = _adv()
    if m is None or not hasattr(m, fn_name):
        return default
    try:
        r = getattr(m, fn_name)(*args)
    except Exception:          # noqa: BLE001
        return default
    return default if r is None else r


def is_spell(card: Optional[str]) -> bool:
    return bool(card) and (card in SPELL_FALLBACK or bool(_call("is_spell_card", False, card)))


def is_building(card: Optional[str]) -> bool:
    return bool(card) and bool(_call("is_building_type", card in BUILDING_FALLBACK, card))


def is_wincon(card: Optional[str], kb: Optional[dict]) -> bool:
    return bool(card) and (card in WINCON_FALLBACK or bool(_call("_r8_is_wc", False, card, kb or {})))


def is_ranged(card: Optional[str]) -> bool:
    if not card or is_spell(card) or is_building(card):
        return False
    st = _call("_r18_stats", None, card, True)
    if isinstance(st, dict) and isinstance(st.get("range"), (int, float)):
        return st["range"] >= 3.0 and not st.get("building")
    return card in RANGED_FALLBACK


def _to_frame(x: float, y: float, win: dict, frame_scale: float) -> list:
    m = _adv()
    if m is not None:
        return m.to_frame(x, y, win, frame_scale)
    return [round((win["left"] + x * win["width"] / REF_W) * frame_scale), round((win["top"] + y * win["height"] / REF_H) * frame_scale)]


# ---- legality ------------------------------------------------------------------------------------------------------------------------------------
def lane_of_col(col: float) -> str:
    return T.lane_of_col(col)


def on_own_tower(col: float, row: float) -> Optional[str]:
    c, r = int(round(col)), int(round(row))
    for key, (a, b, r0, r1) in T.TOWERS.items():
        if key.startswith("own_") and a <= c <= b and r0 <= r <= r1:
            return key
    return None


def in_pocket(col: float, row: float, down: Iterable[str] = ()) -> bool:
    c, r = int(round(col)), int(round(row))
    return 0 <= c < T.COLS and POCKET_ROWS[0] <= r <= POCKET_ROWS[1] and lane_of_col(c) in set(down or ())


def legal(tile, down: Iterable[str] = (), spell: bool = False) -> bool:
    """May a card be dropped on `tile` = (col, row)? Continuous values are rounded to their tile. `down`: the enemy lanes ('left' / 'right') whose
    princess tower has fallen. Troops and buildings: our half off our towers, or the pocket. Spells: anywhere on the field."""
    try:
        col, row = float(tile[0]), float(tile[1])
    except (TypeError, ValueError, IndexError):
        return False
    c, r = int(round(col)), int(round(row))
    if not (0 <= c < T.COLS and 0 <= r < T.ROWS):
        return False
    if spell:
        return True
    if r in T.RIVER_ROWS:
        return False
    if OWN_ROWS[0] <= r <= OWN_ROWS[1]:
        return on_own_tower(c, r) is None
    return in_pocket(c, r, down)


def tiles_from_river_row(row: float) -> float:
    """Which tile from the river a row of our half is: row 17 is the 1st, row 20 the 4th."""
    return row - T.FIRST_OWN_ROW + 1


def nearest_legal(col: float, row: float, down: Iterable[str] = (), not_forward: bool = False) -> tuple:
    """The legal tile centre nearest to (col, row); (col, row) itself when it is already legal. `not_forward`: prefer a tile beside or behind the
    wanted one to one in front of it (ranged troops), the inner side first."""
    if legal((col, row), down):
        return float(col), float(row)
    best, best_k = None, None
    for c in range(T.COLS):
        for r in range(T.ROWS):
            if not legal((c, r), down):
                continue
            d = math.hypot(c - col, r - row)
            if not_forward and r < round(row):
                d += 1.5
            k = (round(d, 1), abs(c - (T.COLS - 1) / 2.0))      # 0.1 tile: a rounded click must not flip a tie to the outer side
            if best_k is None or k < best_k:
                best, best_k = (float(c), float(r)), k
    return best if best is not None else (float(col), float(row))


def enemy_down(state: dict, memory: Optional[dict]) -> set:
    """Enemy lanes whose princess tower is down: the advisor's own tower memory (memory['r5']['tw'], as round 30 reads it), or
    state['enemy_towers_down'] when a caller supplies it."""
    down = {ln for ln in (state.get("enemy_towers_down") or ()) if ln in ("left", "right")}
    now = state.get("t")
    tw = ((memory or {}).get("r5") or {}).get("tw") or {}
    if isinstance(now, (int, float)):
        for ln in ("left", "right"):
            e = tw.get("enemy_" + ln) or {}
            if e.get("seen") and isinstance(e.get("none_since"), (int, float)) and now - e["none_since"] >= POCKET_DOWN_S:
                down.add(ln)
    return down


# ---- board readers -------------------------------------------------------------------------------------------------------------------------------
def _units(state: dict, key: str) -> list:
    out = []
    for u in state.get(key) or []:
        if isinstance(u, dict) and isinstance(u.get("x"), (int, float)) and isinstance(u.get("y"), (int, float)) and not u.get("stale"):
            out.append(u)
    return out


def _ground(u: dict) -> tuple:
    gy = u.get("gy")
    return T.ref_to_tile(float(u["x"]), float(gy if isinstance(gy, (int, float)) else u["y"]))


def _standing_building(u: dict) -> bool:
    """A friendly unit typed as a building that does not move (the friendly namer calls many walking troops 'Cannon': a moving one is a troop)."""
    if not is_building(u.get("type")):
        return False
    vx, vy = u.get("vx"), u.get("vy")
    return not (isinstance(vx, (int, float)) and isinstance(vy, (int, float)) and math.hypot(vx, vy) >= 5.0)


def _lane_x(x: float) -> str:
    return "left" if x < T.CENTRE_X else "right"


def _attackers(state: dict, lane: str) -> list:
    """Enemy troops on our half of `lane` (buildings excluded)."""
    return [u for u in _units(state, "enemy_units") if _lane_x(u["x"]) == lane and u["y"] >= T.RIVER_CENTRE_Y and not is_building(u.get("type"))]


def _lock_types() -> set:
    m = _adv()
    return set(getattr(m, "LOCK_TANKS", LOCK_FALLBACK)) if m is not None else set(LOCK_FALLBACK)


# ---- evolved Cannon (2026-12-06) ---------------------------------------------------------------------------------------------------------------
# An evolved Cannon fires a barrage when it lands that damages and knocks back everything within about 2.5 tiles, ground and air, and every third
# Cannon of a match is the evolved one (two cycles). So the third, sixth ... Cannon goes where the barrage covers the most attackers, not on the
# fixed pull tile. With a building-targeter among them it stays inside the central box so it still pulls. Unverified live.
GATE_EVO = True
EVO_CARDS = {"Cannon": 2}          # card: cycles before each evolved deploy
EVO_RADIUS = 2.5
EVO_MIN_HIT = 2


def evo_next(state: dict, memory: Optional[dict], card: str = "Cannon") -> bool:
    """Counts our own plays of `card` (it leaves the hand) and says whether the next one is the evolved deploy."""
    if not GATE_EVO or card not in EVO_CARDS or not isinstance(memory, dict):
        return False
    m = memory.setdefault("evo", {})
    e = m.get(card)
    if not isinstance(e, dict) or e.get("match") != state.get("match"):
        e = m[card] = {"match": state.get("match"), "had": False, "n": 0}
    hand = [h for h in state.get("hand") or [] if isinstance(h, dict)]
    if len([h for h in hand if h.get("state") == "card" and h.get("card")]) >= 3:      # a readable hand: a missing card really left it
        has = any(h.get("card") == card for h in hand)
        if e["had"] and not has:
            e["n"] += 1
        e["had"] = has
    return e["n"] % (EVO_CARDS[card] + 1) == EVO_CARDS[card]


def _rule_evo(col, row, state, down):
    foes = [u for u in _units(state, "enemy_units") if u["y"] >= T.RIVER_CENTRE_Y and not is_building(u.get("type"))]
    if len(foes) < EVO_MIN_HIT:
        return None
    pts = [_ground(u) for u in foes]
    lock = any(u.get("type") in _lock_types() for u in foes)
    half, r_lo, r_hi = BUILDING_BOX
    centre = (T.COLS - 1) / 2.0

    def hits(c, r):
        return sum(1 for (uc, ur) in pts if math.hypot(uc - c, ur - r) <= EVO_RADIUS)

    best, best_key = None, None
    for r in range(int(T.RIVER_ROWS[1]) + 1, int(T.RIVER_ROWS[1]) + 9):
        for c in range(0, int(T.COLS)):
            if lock and not (abs(c - centre) <= half and r_lo <= r <= r_hi):
                continue
            if not legal((float(c), float(r)), down):
                continue
            key = (hits(c, r), -math.hypot(c - col, r - row))
            if best_key is None or key > best_key:
                best, best_key = (float(c), float(r)), key
    if best is None or best_key[0] < EVO_MIN_HIT or best_key[0] <= hits(col, row):
        return None
    return best[0], best[1], f"evolved Cannon: its landing barrage ({EVO_RADIUS:g} tiles) covers {best_key[0]} attackers from here"


# ---- the rules -----------------------------------------------------------------------------------------------------------------------------------
def _rule_building(card, col, row, state):
    if not GATE_BUILDING or card in SIEGE:
        return None
    lanes = {ln: _attackers(state, ln) for ln in ("left", "right")}
    if not lanes["left"] and not lanes["right"]:
        return None
    half, r_lo, r_hi = BUILDING_BOX
    centre = (T.COLS - 1) / 2.0
    on_boundary = abs(col - round(col)) > 0.35 or abs(row - round(row)) > 0.35
    central = abs(col - centre) <= half and r_lo <= row <= r_hi
    if central and not on_boundary:
        return None
    if central:                                        # aimed between two tiles: the nearer side of the push, the row kept (20.5 -> 20)
        ln = "left" if col < centre else "right"
        if abs(col - centre) < 0.75:
            ln = max(lanes, key=lambda k: (max((u["y"] for u in lanes[k]), default=-1.0), k == "left"))
            return BUILDING_COL[ln], float(math.floor(row + 0.49)), "on an exact central tile (it was aimed between two tiles)"
        return float(round(col)), float(math.floor(row + 0.49)), "on an exact tile (it was aimed between two tiles)"
    ln = max(lanes, key=lambda k: (max((u["y"] for u in lanes[k]), default=-1.0), k == "left"))
    return BUILDING_COL[ln], BUILDING_ROW, f"in the middle, 4 tiles from the river on the {ln} side of the centre line, so it pulls into both towers"


def _rule_ranged(col, row, lane, state):
    if not GATE_RANGED:
        return None
    front = None
    for u in _units(state, "friendly_units"):
        t = u.get("type")
        if _lane_x(u["x"]) != lane or _standing_building(u) or (t and is_ranged(t)):
            continue
        c, r = _ground(u)
        if abs(c - col) > RANGED_NEAR_COLS or r < 1 or r > 26:
            continue
        if front is None or r < front[1]:
            front = (c, r)
    if front is None:
        return None
    if row >= front[1] + RANGED_LEVEL_ROWS or front[1] - row > RANGED_NEAR_ROWS:
        return None
    return col, front[1] + RANGED_BEHIND_ROWS, f"{RANGED_BEHIND_ROWS:g} rows behind our front unit (row {front[1]:.1f}), not in front of it"


def _rule_pull(col, row, lane, state):
    if not GATE_PULL:
        return None
    att = _attackers(state, lane)
    if not att or max(u["y"] for u in att) >= PULL_MAX_Y:
        return None
    lock = _lock_types()
    if all(u.get("type") in lock for u in att):
        return None                                    # building-targeting attackers are not pulled by a troop
    tc = T.BRIDGE_COLS[0] if lane == "left" else T.BRIDGE_COLS[1]
    inner = tc + PULL_INSIDE_COLS if lane == "left" else tc - PULL_INSIDE_COLS
    if (lane == "left" and col >= tc) or (lane == "right" and col <= tc):
        return None                                    # already on the tower column or inside it
    return inner, row, "on the inner side of the lane, so the attacker is dragged toward the middle and both towers"


def _rule_spread(col, row, lane, state, placed):
    if not GATE_SPREAD:
        return None
    others = [_ground(u) for u in _units(state, "friendly_units") if not _standing_building(u) and u["y"] >= T.RIVER_CENTRE_Y] + list(placed)
    if not any(math.hypot(c - col, r - row) < SPREAD_TILES for c, r in others):
        return None
    centre = (T.COLS - 1) / 2.0
    step = SPREAD_SHIFT_COLS if lane == "left" else -SPREAD_SHIFT_COLS
    for cand in (col + step, col - step, col + 2 * step):
        if not 0 <= cand <= T.COLS - 1 or (lane == "left") != (cand < centre):
            continue
        if all(math.hypot(c - cand, r - row) >= SPREAD_TILES for c, r in others):
            return cand, row, f"{SPREAD_SHIFT_COLS:g} columns away from our other troop there, so one splash does not hit both"
    return None


def place(card: Optional[str], col: float, row: float, lane: Optional[str], state: dict, kb: Optional[dict], down: Iterable[str] = (),
          why: str = "", rule: str = "", placed: Iterable[tuple] = (), evo: bool = False) -> tuple:
    """The tile for `card` wanted at (col, row): (col, row, notes). Pure: no window, no memory."""
    notes: list = []
    if not card or is_spell(card):
        return col, row, notes
    ln = lane if lane in ("left", "right") else lane_of_col(col)
    keep = any(w in why for w in KEEP_WORDS) or any(w in rule for w in ("kite", "pull"))
    building, ranged, wincon = is_building(card), is_ranged(card), is_wincon(card, kb)
    on_enemy_side = row < T.RIVER_ROWS[0]
    res = None
    if building:
        half, r_lo, r_hi = BUILDING_BOX
        if not keep or (abs(col - (T.COLS - 1) / 2.0) <= half and r_lo <= row <= r_hi):      # a deliberate pull tile elsewhere is kept
            res = (_rule_evo(col, row, state, down) if evo else None) or _rule_building(card, col, row, state)
    elif not keep and not wincon:
        if ranged:
            res = _rule_ranged(col, row, ln, state)
        elif not on_enemy_side:
            res = _rule_pull(col, row, ln, state)
    if res:
        col, row = res[0], res[1]
        notes.append(res[2])
    if not building and not keep and not wincon and not on_enemy_side and row >= T.RIVER_ROWS[1]:
        res = _rule_spread(col, row, ln, state, placed)
        if res and legal((res[0], res[1]), down):
            col, row = res[0], res[1]
            notes.append(res[2])
    if GATE_LEGAL and not legal((col, row), down):
        was = (col, row)
        col, row = nearest_legal(col, row, down, not_forward=ranged)
        what = "our tower" if on_own_tower(*was) else ("the river" if int(round(was[1])) in T.RIVER_ROWS else
                                                     "the enemy side" if was[1] < T.RIVER_ROWS[0] else "outside the field")
        notes.append(f"tile ({was[0]:.1f}, {was[1]:.1f}) is on {what} and cannot take a card: nearest legal tile ({col:g}, {row:g})")
    return col, row, notes


def apply(state: dict, kb: dict, frame_scale: float, memory: Optional[dict], out: dict) -> dict:
    """Adjust the position of every play in out['plan'] (see the module docstring). Returns `out` itself when nothing changes."""
    if isinstance(state, dict):
        for _c in EVO_CARDS:
            evo_next(state, memory, _c)                # keep the play count current on every frame
    if not GATE or not isinstance(out, dict) or out.get("action") != "play" or not out.get("plan") or not isinstance(state, dict):
        return out
    win = state.get("window")
    if not isinstance(win, dict) or not all(isinstance(win.get(k), (int, float)) for k in ("left", "top", "width", "height")):
        return out
    down = enemy_down(state, memory)
    plan, changed, placed = [], False, []
    for i, p in enumerate(out["plan"]):
        ref = p.get("to_ref") if isinstance(p, dict) else None
        if not isinstance(p, dict) or not ref or len(ref) < 2 or not all(isinstance(v, (int, float)) for v in ref[:2]):
            plan.append(p)
            continue
        col0, row0 = T.ref_to_tile(float(ref[0]), float(ref[1]))
        col, row, notes = place(p.get("card"), col0, row0, p.get("lane"), state, kb, down, str(p.get("why") or ""), str(p.get("rule") or ""), placed,
                                evo=bool(p.get("card") in EVO_CARDS and evo_next(state, memory, p.get("card"))))
        x, y = T.tile_to_ref(col, row)
        if not is_spell(p.get("card")):
            placed.append((col, row))
        if not notes or math.hypot(x - ref[0], y - ref[1]) < MIN_MOVE_PX:
            plan.append(p)
            continue
        q = dict(p)
        q["to_ref"] = [round(x), round(y)]
        q["to_frame"] = _to_frame(x, y, win, frame_scale)
        q["why"] = "placement: " + "; ".join(notes) + ". " + str(p.get("why") or "")
        q["adv_place"] = {"from_ref": [ref[0], ref[1]], "tile": [round(col, 2), round(row, 2)], "notes": notes}
        plan.append(q)
        changed = True
        if i == 0 and out.get("to_ref") == p.get("to_ref"):
            out = {**out, "to_ref": q["to_ref"], "to_frame": q["to_frame"], "why": q["why"]}
    if not changed:
        return out
    if isinstance(memory, dict):
        memory["adv_place_n"] = int(memory.get("adv_place_n") or 0) + 1
    return {**out, "plan": plan}
