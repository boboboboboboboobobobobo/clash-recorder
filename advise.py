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
try:
    import cardlogic as cl                  # round 6: role-based play engine for any card (data/cards_knowledge); None = the old rules only
except Exception:                           # a broken data file never stops the advisor
    cl = None
RIVER_Y = round(_tiles.RIVER_CENTRE_Y)   # 386, measured by tools/measure_tiles.py; your half is below it
MY_TOWER_Y = 545       # princess tower row on your side
LANE_X = {"left": 170, "right": 412}     # princess tower columns (reference px)
THREAT_Y = 330         # an enemy unit below this is past the bridge or close to it
SLOT_CENTERS_X = [204, 292, 380, 467]    # card slot centres (reference px), from config.json slots
SLOT_Y = 778
RANGED = ("Musketeer", "Archers", "Spear Goblins")
SUPPORT_ORDER = ("Spear Goblins", "Archers", "Musketeer")
MAX_PLAN = 3
# ---- round 7 (run 20261126-203539: a hand the recorder could not name was never played and the bot sat at 10 elixir while its towers fell)
GENERIC_COST_UNKNOWN = 5.0    # ASSUMPTION: an unnamed card whose drop digit is unreadable is planned as a 5 elixir card (a drag of a dearer one is simply not confirmed)
GENERIC_IDLE_S = 8.0          # nothing played for this long with an unnamed card affordable (and 3 elixir spare): play it as a generic unit
GENERIC_SPARE = 3.0           # an idle play keeps this much elixir (a cap play does not)
GENERIC_CAP = 9.3             # "at the cap" (same as the old never-sit-at-the-cap rule)
GENERIC_TOWER_Y = 110         # a threat this close to our tower row (or nearer) is "at the tower"
GENERIC_COST_SLACK = 3.0      # an unnamed card may cost up to the group's value + this when the threat is at the tower
CENTER_X = round(_tiles.CENTRE_X, 1)   # 290.7, the measured arena centre line (not REF_W/2: the arena is offset in the window)
TILE_PX = _tiles.ROW_PITCH   # one arena row in reference px (18.05 measured; columns are 22.08 wide)
KITE_Y = round(_tiles.KEY_PLACEMENTS["centre_pull"]["y"], 1)   # four tiles below the river, the centre placement from the Pixen Lab video
KITE_TYPES = {"Mini P.E.K.K.A", "P.E.K.K.A", "Prince", "Dark Prince", "Giant Skeleton", "Bandit"}  # single-target heavy hitters that a cheap decoy in the middle drags into both towers (round 8: the big ones too)
BIG_HITTERS = KITE_TYPES | {"Valkyrie", "Hog Rider", "Giant", "Mega Knight", "Royal Giant", "Battle Ram", "Golem"}   # out-damage a tower: never "let the tower tank it", never a same-group wait
LOSS_RATE_HOT = 150.0         # our tower losing at least this many hit points per second (abs, over ~1.5 s): the group is winning, no waiting rule applies
LOCK_TANKS = {"Giant", "Hog Rider", "Golem", "Balloon", "Royal Giant", "Goblin Giant", "Battle Ram", "Ram Rider"}   # building-targeting attackers: troops never pull them
NO_DAMAGE_VS_TANK = {"Skeletons", "Ice Spirit", "Fire Spirit", "Skeleton Army", "Bats", "Goblin Gang"}   # cheap swarms / spirits: no pull, no damage worth the elixir against a tank
R8_LOCK_Y = 440.0             # a Giant this deep is (about) at the pull row (KITE_Y 458 minus a margin): it has locked onto the tower
R8_DECOY_LATE_Y = 433.0       # a kite target already this deep (KITE_Y - 25): the centre tile no longer pulls it, the decoy goes right in front of it
KITERS = ("Skeletons", "Spear Goblins", "Knight", "Minions")   # Skeletons first: a 1-elixir decoy that also trades well with Mini P.E.K.K.A
ARROW_Y = 290                 # watch for swarms from here (a few tiles before the bridge), not only once they have crossed
ARROWS_ECHO_S = 7.0           # no second Arrows on the same spot this soon: the red arrow shafts left on the ground are read as units
ARROWS_ECHO_PX = 130
CLUMP_PX = 70                 # units this close together are one clump (about the Arrows radius)
SWARM_TYPES = {"Skeletons", "Goblins", "Minions"}
TOWER_HANDLES = {"Skeletons", "Goblins", "Bomber"}   # a lone one of these is left to a healthy princess tower (round 10: an UNTYPED lone unit is not: see group_value)
R10_LONE_UNTYPED_VALUE = 3.0  # a lone untyped enemy unit is planned as a 3 elixir card (14 of 17 typed-later lone tracks cost 3-5)
R11_SPLIT_AGE_S = 1.5         # round 11: two untyped units whose tracks were born this far apart are two cards, not one swarm (swarm pairs: 75 % within 0.3 s)
R11_COARSE_P = 0.5            # round 11: the recorder's coarse hp_class is trusted at this probability
R10_RANGED_RATE = 80.0      # round 10: our lane tower losing at least this many hp/s with an enemy past the river = the enemy is AT the tower (ranged attackers stand at y ~400)
R10_INCOMING_Y = 250.0        # round 10: an enemy unit below this row on their half is a push on its way (the cap spread waits for it)
HOLD_TOWER_HP = 0.7
DOUBLE_ELIXIR_S = 118      # match time (s) after which elixir regenerates twice as fast (2:00 of a 3:00 game; the recorder clock may be a few s behind)
PUSH_ELIXIR = 9.0          # elixir to start a Giant push when nothing else triggers it
PUSH_ELIXIR_DOUBLE = 8.0   # in double elixir we refill quickly, so a beatdown deck can start pushes sooner (Not Satoshi rule 18, Vlakx)
SWARM_ANSWERS = ("Knight", "Archers", "Spear Goblins", "Musketeer", "Minions")   # never Mini P.E.K.K.A: slow hit; cheapest sufficient first, Knight in front of a ground swarm (can_hit drops it against air)
SPREADERS = ("Archers", "Spear Goblins", "Musketeer", "Knight", "Minions", "Valkyrie")
STAGGER_PX = 35                  # place support off the answer's column so one spell cannot hit both (Not Satoshi rule 7)
TOWER_FINISH_HP = 0.08           # an enemy princess tower this low can be finished with a spell (rule 21)
# enemy princess tower centres (reference px) = the centre of their 3x3 footprint in clash_recorder/tiles.py (cols 2-4 / 13-15, rows 5-7):
# (169.3, 214.5) and (412.2, 214.5), mirror-symmetric about the centre line like the bridges (169.5 / 411.5). The old by-eye (180, 195) /
# (432, 195) sat on the HP-bar plate: 0.5 / 0.9 tiles right of the towers and 1.1 tiles above them (spell audit 2026-11-27).
ENEMY_TOWER_XY = {lane: tuple(round(v, 1) for v in _tiles.tile_to_ref((_tiles.TOWERS[k][0] + _tiles.TOWERS[k][1]) / 2.0,
                                                                      (_tiles.TOWERS[k][2] + _tiles.TOWERS[k][3]) / 2.0))
                  for lane, k in (("left", "enemy_left"), ("right", "enemy_right"))}
PRESSURE_CARDS = ("Spear Goblins", "Knight", "Minions", "Skeletons")    # Skeletons last: the researched deck has neither Spear Goblins nor Minions
SWARM_ANSWERS_BIG = ("Valkyrie",) + SWARM_ANSWERS     # a group of this many ground units (or more) is Valkyrie's job: it surrounds them (round 4)
VALKYRIE_SWARM_MIN = 3
SINGLE_ANSWERS = ("Knight", "Musketeer", "Archers", "Spear Goblins", "Minions", "Valkyrie", "Mini P.E.K.K.A")
ESCORT_MIN = 2                # a tank with this many other units (swarm-sized) around it also gets a surround card (Valkyrie) near the tower
RANGED_Y = MY_TOWER_Y - 10     # ranged support goes low and next to the tower, not forward where it is hit first (Innvader Oct 2025, 7:07)
SUPPORT_Y = MY_TOWER_Y - 20
FINISHED_HP = 0.3              # attackers this weak are left to the tower: a late card is wasted elixir (Innvader 3:35)
EARLY_INFO_S = 45          # the first seconds are for information: no Giant push before we have seen two plays (Innvader May 2025, 1:30)
SURVIVOR_SUPPORT = ("Musketeer", "Valkyrie", "Mini P.E.K.K.A", "Archers", "Knight")   # behind a survivor when there is no Giant: a 3 elixir defence becomes a 6 elixir push
PULL_TYPES = {"Giant", "Hog Rider"}     # building-targeting attackers that a building in the middle drags through both towers
PUSH_ORDER = ("Knight", "Minions", "Musketeer", "Archers", "Spear Goblins")   # a cheap push when the opponent is drained and we have no Giant
DEFENSE_SLACK = 2          # a defence may cost up to what they spent on the push, plus this (Not Satoshi: "did I spend more than they did?")
COUNTER_PUSH_ZONE = (RIVER_Y - 130, RIVER_Y + 90)   # a friendly unit this close to the bridge is a counter-push waiting for a tank
TIE_TOWER_DIFF = 0.15      # enemy towers this close in health count as even when choosing a push lane

# ---- spell aim and swarm play (user report from live play: Arrows/Fireball landed off-centre; Arrows plus Musketeer spammed on one swarm)
# Spell radii in tiles: the user's figures (Arrows 4, Fireball 2.5). The 2023 dataset lists Arrows at 1.4, which looks like the
# per-volley projectile radius, so it is NOT used here. travel_s is an ASSUMPTION (time from the drop to the hit; not measured);
# waves is the known game fact that Arrows hit three times (the dataset damage is per wave).
# 2026-11-27 spell audit: Arrows is 3.5 tiles since the Mar 2025 nerf (data/cards_knowledge/spells_buildings.json); the old 4.0 let the planner count
# units 3.5-3.6 tiles out as covered. The radius actually used comes from the data (spell_radius_t); these values are the no-data fallback.
# travel_s is only the fallback for a spell with no flight model (spell_travel_s: Arrows / Fireball fly from our king tower at their data speed).
SPELLS = {"Arrows": {"radius_t": 3.5, "travel_s": 0.5, "waves": 3}, "Fireball": {"radius_t": 2.5, "travel_s": 0.9, "waves": 1}}
DRAG_LATENCY_S = 0.4          # the round-4 robust drag (inputs.drag_schedule) takes about 0.39 s from press to release (the old one 0.12 s: median act_ms 0.216 s of which 0.1 s was the sleep after it); play.py replaces this with its measured drag time
MAX_LEAD_S = 1.6
VELOCITY_TRUST = 0.7          # fraction of the measured velocity extrapolated: on state/units.jsonl full trust was worse than standing still
                              # for the fastest units (units retarget and stop at 3 Hz sampling); 0.5-0.75 was best (tools/aim_replay.py)
SPELL_MARGIN_T = 0.4          # aim error allowance (detection jitter, speed changes): cover with a radius this much smaller

# ---- spell targeting v2 (2026-11-27 spell audit, tools/audit_spells.py) --------------------------------------------------------------------------
# (1) Units are logged at their LEVEL BADGE, which the game draws above the unit: the unit stands BODY_DY reference px lower. Measured on our own
#     deploys (exec_log drop point vs the first badge of the new friendly track, 1.4 s later, walking removed): Spear Goblins ~8, Archers ~18,
#     Musketeer ~24, Mini P.E.K.K.A ~32, Knight ~34, Giant ~38; small units by eye on labelled crops (Skeletons ~10, Goblins ~14, Minions ~13 + flight
#     height). Spells aimed at the badges landed 0.5-2 tiles short (toward the enemy side) of the units. Only spell aim uses this (troop placement and
#     the threat rows were tuned on badge coordinates).
# (2) Projectile spells fly from our king tower: the flight time depends on the target distance (Fireball 10 tiles/s: 0.5 s near our tower, 1.4 s at
#     the bridge; Rocket 5.83 tiles/s: up to 4 s at their tower), not a constant (data/micro_rules.json projectile speeds).
KING_XY = _tiles.tile_to_ref(8.5, 28.5)          # our king tower centre (footprint cols 7-10, rows 27-30)
# Measured 2026-12-04 (run 20261204-154032, 3 Arrows casts, units.jsonl): the bot predicted the hit 1.22-1.32 s after the decision, the enemies
# actually died / were missed 1.7-2.4 s after it (goblins walked 30-80 px past the aim; one cast missed all three Spear Goblins). The flight
# speed alone is too optimistic: add the difference. Only Arrows was measured.
SPELL_EXTRA_S = {"Arrows": 0.75}
SPELL_SPEED_TPS = {"Arrows": 18.33, "Fireball": 10.0, "Rocket": 5.83, "Giant Snowball": 13.33}
BODY_DY = {"Skeletons": 10, "Goblins": 14, "Spear Goblins": 8, "Bats": 18, "Minions": 18, "Minion Horde": 18, "Fire Spirit": 10, "Ice Spirit": 10,
           "Electro Spirit": 10, "Heal Spirit": 10, "Wall Breakers": 12, "Skeleton Army": 10, "Goblin Gang": 12, "Archers": 18, "Bomber": 20,
           "Musketeer": 24, "Wizard": 24, "Ice Wizard": 24, "Electro Wizard": 24, "Witch": 26, "Princess": 22, "Dart Goblin": 14, "Firecracker": 20,
           "Valkyrie": 28, "Knight": 34, "Mini P.E.K.K.A": 32, "Hog Rider": 32, "Prince": 34, "Dark Prince": 32, "Bandit": 26, "Lumberjack": 28,
           "Mega Minion": 22, "Baby Dragon": 30, "Inferno Dragon": 30, "Giant": 38, "Golem": 40, "P.E.K.K.A": 40, "Royal Giant": 38, "Giant Skeleton": 40,
           "Mega Knight": 40, "Electro Giant": 40, "Goblin Giant": 38, "Balloon": 36, "Lava Hound": 36, "Royal Hogs": 20, "Battle Ram": 30}
BODY_DY_CLASS = {"light": 12, "medium": 22, "heavy": 34}   # untyped unit: the recorder's coarse hp_class
BODY_DY_UNKNOWN = 16                                        # untyped, no coarse class (the median of the table, weighted to swarms)
TOWER_AIM_STEP_T = 0.25        # grid step (tiles) of the tower-spell search: keep the tower inside the circle, move toward units beside it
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
# round 17 levers (each False restores the round 16 behaviour of that change; see notes/improvement_log.md 'Round 17')
R17_VALUE_FIX = True          # one card per visible swarm type (visible_share_fix) in group_value and plan_spell's stakes
R17_SENSIBLE = True           # cl_sensible: cardlogic's gate without the flat cost term
R17_WC_GUARD = True           # round 8 starvation / heavy win condition: attackers at their bridge (ARROW_Y) count as attackers
R17_FIRE = True               # under_fire: R1 reserve / R13 cost cap / let-the-tower-tank / small-answer wait lifted while the lane tower loses hp
R17_SMALL_ANSWER_S = 1.0             # round 17: an answer older than this ...
R17_SMALL_ANSWER_FRAC = 0.5          # ... that cost less than this share of the group's value no longer blocks a second card while the tower is under fire
TOWER_TANK_PATIENCE_S = 4.0          # ... for this long; a group still alive after that is answered
DEFENSIVE_RESERVE = 3.0              # elixir kept back from optional plays (support, pressure, chip) so the next enemy play can be answered
GIANT_DRAINED_MIN = 6.0              # a Giant into a (verified) drained opponent keeps 1 elixir; below it the Giant waits
GIANT_COUNTER_MIN = 9.5              # a Giant behind a survivor only with elixir that would otherwise leak; otherwise a support card first
FOLLOW_ORDER = ("Musketeer", "Valkyrie", "Mini P.E.K.K.A", "Archers", "Spear Goblins", "Knight")   # support behind a crossing tank, best first
DRAINED_HI = 3.0
OPP_MIN_PLAY_COST = 2.0              # ASSUMPTION: an average opponent card costs at least this (the cheapest cards cost 1-2); used to test the estimator
OPP_ESTIMATE_SLACK = 2.0
GHOST_STILL_S = 20.0                 # a typed non-building enemy unit that has not moved for this long on their half is a detector ghost
FOLLOW_SUPPORT_MIN_Y = RIVER_Y + 40  # a friendly unit this far up the lane has reached (or crossed) the river: the tank is moving
FOLLOW_SUPPORT_AFTER_S = 3.0         # ... and at least this long after the tank was played
BRIDGE_ROW_Y = round(_tiles.tile_to_ref(0, _tiles.FIRST_OWN_ROW + 0.5)[1], 1)   # one and a half rows below the river: bridge spam
OFFENCE_SPELL_MARGIN = 1.0           # a Fireball at their clump must win at least this much elixir (value - cost)

# ---- round 5, hard override (coordinator, 172930_m6 lost with the enemy tower at 13 HP, Arrows in hand and never cast)
TOWER_FINISH_MARGIN = 1.5            # RETIRED 2026-11-27 (spell audit): the override now needs damage >= hit points; kept so old notes / tools still import
TOWER_LOW_FRAC = 0.12                # a tower bar below this is "low but unknown": chip it with a spell
TOWER_LOW_MEMORY_S = 5.0             # a low reading is remembered this long when the bar is missing or reads higher (towers never heal)
TOWER_CAST_REFIRE_S = 3.5            # the same tower is not targeted again this soon (the first spell is still flying)


# ---- round 4: data-driven rules (data/placements.json, data/counterattacks.json, clash_recorder/cycle.py). Each loader is stdlib only and
# degrades to "no data" (the hand-written rules above then apply): a missing or broken file never stops the advisor.
DATA_DIR = ROOT / "data"


def _load_json(name: str) -> dict | None:
    try:
        return json.loads((DATA_DIR / name).read_text(encoding="utf-8"))
    except Exception:
        return None


def card_key(name: str | None) -> str:
    """'Mini P.E.K.K.A' -> 'mini_pekka', 'Goblin Cage' -> 'goblin_cage', 'X-Bow' -> 'xbow' (the vocabulary of data/placements.json)."""
    return (name or "").lower().replace(".", "").replace("-", "").replace(" ", "_")


_CONF_RANK = {"high": 3, "medium": 2, "low": 1}
STAGGER_TILES = {"Arrows": 7.0, "Fireball": 5.0, "Zap": 5.0, "The Log": 4.0, "Log": 4.0}   # placements.json stagger_vs_* rules (min tile separation)
STAGGER_UNKNOWN_TILES = 5.0     # no cycle data on their spells: the medium-confidence Fireball/Zap figure
AVOID_SHIFT_ROWS = 3            # ... and moved this many rows back (toward our tower) from it
AVOID_RADIUS_T = 1.2            # a placement this close (tiles) to an 'avoid' tile for the same card and enemy is moved away from it


def _load_placements() -> list[dict]:
    doc = _load_json("placements.json")
    if not doc:
        return []
    return [r for r in doc.get("rules", []) if "col" in (r.get("tile") or {}) and "row" in (r.get("tile") or {})
            and r.get("kind") in ("defence", "pull", "kite", "avoid", "offence")]


PLACEMENTS = _load_placements()


def placement_rule(card: str, enemy: str | None, lane: str | None, kinds=("defence", "pull", "kite")) -> dict | None:
    """The best data rule for our `card` against enemy type `enemy` in the enemy's `lane` ('left'/'right'): highest confidence first,
    a rule for that lane before a lane-independent one. None when the data has nothing (callers keep their hand-written tile)."""
    if not PLACEMENTS or not card or not enemy:
        return None
    ck, ek = card_key(card), card_key(enemy)
    best, best_k = None, None
    for r in PLACEMENTS:
        if r["kind"] not in kinds or r["card"] != ck or r["situation"].get("enemy") != ek:
            continue
        rl = r["situation"].get("lane")
        if rl not in (lane, "any"):
            continue
        k = (_CONF_RANK.get(r.get("confidence"), 0), 1 if rl == lane else 0)
        if best is None or k > best_k:
            best, best_k = r, k
    return best


def placement_xy(rule: dict) -> tuple[float, float]:
    t = rule["tile"]
    x, y = _tiles.tile_to_ref(t["col"], t["row"])
    return round(x, 1), round(y, 1)


def avoided(card: str, enemy: str | None, x: float, y: float) -> dict | None:
    """The 'avoid' rule (data/placements.json kind 'avoid') that this spot for `card` against `enemy` falls inside, if any."""
    ck, ek = card_key(card), card_key(enemy)
    for r in PLACEMENTS:
        if r["kind"] != "avoid" or r["card"] != ck or r["situation"].get("enemy") != ek:
            continue
        ax, ay = placement_xy(r)
        if math.hypot((x - ax) / _tiles.TILE_W, (y - ay) / _tiles.ROW_PITCH) <= AVOID_RADIUS_T:
            return r
    return None


def place_card(card: str, enemy: str | None, lane: str, default_x: float, default_y: float,
               kinds=("defence", "pull", "kite")) -> tuple[float, float, str]:
    """Where to put `card` against `enemy` in `lane`: the data tile when there is one, else the hand-written default, and never on a tile
    the data says to avoid (then the lane's own column four rows down). Returns (x, y, note) with the note for the `why` text."""
    rule = placement_rule(card, enemy, lane, kinds)
    if rule is not None:
        x, y = placement_xy(rule)
        return x, y, f" [tile ({rule['tile']['col']},{rule['tile']['row']}) {rule['id']}, {rule['confidence']}]"
    bad = avoided(card, enemy, default_x, default_y)
    if bad is not None:
        ax, ay = placement_xy(bad)
        return ax, round(ay + AVOID_SHIFT_ROWS * _tiles.ROW_PITCH, 1), f" [moved off the avoid tile {bad['id']}]"
    return default_x, default_y, ""


def stagger_tiles(opp: dict) -> float:
    """Minimum separation (tiles) between two of our troops so one enemy spell cannot hit both (placements.json stagger_vs_*): the widest
    radius among the spells they have shown (Arrows 7, Fireball/Zap 5, Log 4); 5 when we know nothing about their spells; the old 1.6
    tiles only when four or more of their cards are known and none is a spell."""
    deck = opp.get("deck") if isinstance(opp.get("deck"), dict) else opp
    seen = deck.get("seen")
    if seen is None:
        return STAGGER_UNKNOWN_TILES
    found = [STAGGER_TILES[s] for s in seen if s in STAGGER_TILES]
    if found:
        return max(found)
    return STAGGER_PX / _tiles.TILE_W if len(seen) >= 4 else STAGGER_UNKNOWN_TILES


def staggered_x(answer_x: float, lane: str, tiles: float) -> float:
    """Support column `tiles` tiles from the answer's column (the field edge limits it): on the lane's outer side first, else the other side."""
    d = tiles * _tiles.TILE_W
    lo, hi = _tiles.FIELD_LEFT_X + 12.0, _tiles.FIELD_RIGHT_X - 12.0
    outer = -1.0 if lane == "left" else 1.0
    cands = [min(hi, max(lo, answer_x + outer * d)), min(hi, max(lo, answer_x - outer * d))]
    return max(cands, key=lambda c: abs(c - answer_x))


# ---- card roles. A deck swap must not leave a card without a rule: every card of cards.json gets a role here (explicit for the ones this
# advisor plays, generic from the stats dataset for the rest), and the generic fallbacks below pick a defender by role.
CARD_ROLES = {
    "Giant": "tank", "Hog Rider": "tank", "Royal Giant": "tank", "Golem": "tank", "Balloon": "tank", "Battle Ram": "tank",
    "Mini P.E.K.K.A": "tank_killer", "P.E.K.K.A": "tank_killer", "Prince": "tank_killer", "Dark Prince": "melee",
    "Valkyrie": "surround_melee", "Knight": "melee", "Mega Knight": "surround_melee",
    "Musketeer": "ranged", "Archers": "ranged", "Spear Goblins": "ranged", "Wizard": "ranged", "Dart Goblin": "ranged",
    "Electro Wizard": "ranged", "Ice Wizard": "ranged", "Bomber": "ranged",
    "Minions": "air", "Bats": "air",
    "Skeletons": "swarm", "Goblins": "swarm", "Goblin Gang": "swarm", "Fire Spirit": "swarm",
    "Miner": "melee", "Goblin Barrel": "spell_like",
    "Arrows": "spell_swarm", "Zap": "spell_swarm", "The Log": "spell_swarm", "Fireball": "spell_splash", "Poison": "spell_splash",
    "Lightning": "spell_splash", "Rocket": "spell_splash",
    "Goblin Cage": "building_pull", "Cannon": "building_pull", "Tombstone": "building_pull", "Tesla": "building_pull",
    "Inferno Tower": "building_pull", "Bomb Tower": "building_pull", "Furnace": "building_pull", "Mortar": "building_siege",
}
GENERIC_DEFENDER_ROLES = ("melee", "surround_melee", "ranged", "air", "tank_killer")    # roles that may answer a plain ground attacker when nothing listed fits
SPELL_ROLES = ("spell_swarm", "spell_splash", "spell_like")


def _cl_role(name: str) -> str | None:
    """Legacy role word for a card the explicit table does not list, from cardlogic's data-derived profile (None when the card has no data at all)."""
    try:
        p = cl.profile(name)
    except Exception:
        return None
    if p.source == "generic":
        return None
    if p.kind == "spell":
        return {"spell_small": "spell_swarm", "spell_area": "spell_splash", "spell_big": "spell_splash"}.get(p.role, "spell_like")
    if p.kind == "building":
        return "building_siege" if p.building_kind in ("siege", "eco") else "building_pull"
    if p.is_wincon or "tank" in p.roles and p.buildings_only:
        return "tank"
    if "tank_killer" in p.roles:
        return "tank_killer"
    if "air" in p.roles and not p.is_wincon:
        return "air" if p.hits_air else "melee"
    if "ranged_dps" in p.roles:
        return "ranged"
    if "swarm" in p.roles:
        return "swarm"
    return "melee"


def card_role(name: str | None) -> str:
    """Role of a card: explicit table first, then from the stats dataset (spell / building / tank by hit points), else 'melee'."""
    if not name:
        return "unknown"
    r = CARD_ROLES.get(name)
    if r:
        return r
    if cl is not None:
        mapped = _cl_role(name)
        if mapped:
            return mapped
    if _STATS is not None:
        cs = _STATS[0]
        try:
            if cs.card(name).get("spell"):
                return "spell_splash"
        except Exception:
            pass
        try:
            if cs.is_building(name):
                return "building_pull"
            hp = cs.hp(name, _STATS[2])
            if hp is not None and hp >= TANK_HP:
                return "tank"
        except Exception:
            pass
    return "melee"


def is_spell_card(name: str | None) -> bool:
    return card_role(name) in SPELL_ROLES


# ---- counter-attack rules (data/counterattacks.json; reference matcher = tests/test_counterattacks_data.py load_rules / rule_matches / best_rule)
COUNTER = _load_json("counterattacks.json")
COUNTER_RULES: list[dict] = list((COUNTER or {}).get("rules", []))
# rules the round-3 numeric code already decides better (tower damage in hit points, Fireball value in elixir): the data rule is not executed
COUNTER_SKIP = {"arrows_finish_low_tower", "fireball_wait_for_second_target", "arrows_on_swarm_defender_now", "lane_alternate_after_push",
                "lane_opposite_when_nothing_survived", "lane_survivor_lane_default", "lane_lower_tower_when_even_state", "two_pushes_failed_change_lane",
                "tank_then_support_delay"}      # the last one: rule 1e (support behind the tank) is the richer version of it
CHIP_RULES = {"punish_giant_class_cheap_only", "punish_big_back_cheap_opposite", "punish_after_cheap_defence_swap_lane"}   # cheap-card chips
COUNTER_MIN_PRIORITY = 60       # below this (phase / lane advice) the hand-written logic decides
COUNTER_REFIRE_S = 6.0          # the same rule does not fire again this soon
COUNTER_PUSH_LEAD = 1.0         # elixir that must be left after a rule's first card (so the next enemy play can still be met)
OVERTIME_S = 180
BAIT_WINDOW_S = 8.0             # after a bait card the Giant is not delayed again for this long


def ca_rule_matches(rule: dict, st: dict) -> bool:
    """tests/test_counterattacks_data.py::rule_matches, plus the suffix rule for numeric keys that file leaves to equality
    (`enemy_tower_hp_max` reads st['enemy_tower_hp'], `opp_other_plays_since_key_max` reads st['opp_other_plays_since_key'], ...).
    An input missing from `st` FAILS the clause: unknown is never a yes."""
    w = rule["when"]
    hand = set(st.get("hand", []))
    for k, v in w.items():
        if k == "stage":
            if st.get("stage") not in v:
                return False
        elif k == "phase":
            if st.get("phase") not in v:
                return False
        elif k == "survivor":
            sv = st.get("survivor")
            if not (("none" in v and sv is None) or ("any" in v and sv is not None) or (sv in v)):
                return False
        elif k == "hand_has":
            if not set(v) <= hand:
                return False
        elif k == "hand_has_any":
            if not set(v) & hand:
                return False
        elif k in ("opp_card_known", "opp_last_play_types", "enemy_types", "last_push_lane"):
            have = st.get({"opp_card_known": "opp_cards_known", "opp_last_play_types": "opp_last_types", "enemy_types": "enemy_types",
                           "last_push_lane": "last_push_lane"}[k])
            if have is None:
                return False
            have = have if isinstance(have, (list, set, tuple)) else [have]
            if not set(v) & set(have):
                return False
        elif k == "opp_last_play_lane":
            if st.get("opp_last_lane") != v:
                return False
        elif k == "opp_style":
            if st.get("opp_style") != v:
                return False
        elif k.endswith(("_min", "_max", "_min_s", "_max_s")):
            suffix = next(s for s in ("_min_s", "_max_s", "_min", "_max") if k.endswith(s))
            base = k[: -len(suffix)]
            alias = {"opp_last_play_cost": "opp_last_cost", "opp_play_age": "opp_play_age_s", "match_time": "match_time_s",
                     "opp_elixir": "opp_elixir", "our_elixir": "our_elixir", "opp_plays_seen": "opp_plays_seen",
                     "our_tank_placed_age": "our_tank_placed_age_s", "opp_play_age_s": "opp_play_age_s"}
            val = st.get(alias.get(base, base))
            if val is None:
                val = st.get(base + "_s")
            if val is None:
                return False
            if suffix.startswith("_min") and val < v:
                return False
            if suffix.startswith("_max") and val > v:
                return False
        else:                                   # boolean / informational keys: must equal the supplied value; missing = fail
            if st.get(k) != v:
                return False
    return True


def ca_best_rules(st: dict, min_priority: int = 0) -> list[dict]:
    """All matching counter-attack rules, highest priority first."""
    hits = [r for r in COUNTER_RULES if r.get("priority", 0) >= min_priority and ca_rule_matches(r, st)]
    return sorted(hits, key=lambda r: -r["priority"])


try:
    from clash_recorder import cycle as _cycle
except Exception:           # the cycle helpers are optional
    _cycle = None


def sync_our_cycle(state: dict, memory: dict, kb: dict, hand_names: list[str | None]):
    """Keep an OurCycle in `memory` in step with the hand the recorder reads; None until the 8-card deck is known. The deck is the one in
    cards.json (`your_deck_inferred`) when every card seen in hand belongs to it, else the 8 distinct cards seen so far (so a swapped deck
    works). A new match (state['match'] changes) starts over. A card that left the hand is passed to OurCycle.play so the queue order is learned."""
    if _cycle is None:
        return None
    mk = state.get("match")
    if memory.get("cycle_match") != mk:
        for k in ("our_cycle", "deck_seen", "prev_hand"):
            memory.pop(k, None)
        memory["cycle_match"] = mk
    names = [c for c in hand_names if c]
    seen: set = memory.setdefault("deck_seen", set())
    seen.update(names)
    oc = memory.get("our_cycle")
    if oc is None:
        deck = list(dict.fromkeys(kb.get("your_deck_inferred") or []))
        if not (len(deck) == 8 and seen <= set(deck)):
            deck = sorted(seen) if len(seen) == 8 else []
        if len(deck) != 8:
            return None
        costs = {c: ((kb["cards"].get(c) or {}).get("cost") if (kb["cards"].get(c) or {}).get("cost") is not None
                     else (cl.cost_of(c, kb) if cl is not None else 3)) for c in deck}
        try:
            oc = _cycle.OurCycle(deck, costs)
        except Exception:
            return None
        memory["our_cycle"] = oc
    if not set(names) <= set(oc.deck):
        memory.pop("our_cycle", None)           # a card outside the deck: the deck changed, rebuild once 8 are known
        return None
    for c in [c for c in (memory.get("prev_hand") or []) if c and c not in names]:
        oc.play(c)
    oc.sync(names, state.get("next_card"))
    memory["prev_hand"] = list(names)
    return oc


RULE_AFTER_DEFENCE_S = 15.0     # we count as "after a defence" this long after our last answer
BACK_Y = RIVER_Y - 5 * _tiles.ROW_PITCH      # an opponent deploy further up the field than this was played in their back
RANGED_ENEMY = {"Archers", "Musketeer", "Wizard", "Bomber", "Spear Goblins", "Electro Wizard", "Dart Goblin"}


def counter_state(*, now_t: float, elixir: float, hand_names: list[str], opp: dict, towers: dict, friendly: list[dict],
                  enemies: list[dict], memory: dict, tr: dict | None, kb: dict) -> dict:
    """The flat dict the data/counterattacks.json rules read (key names as in the file's `when`). A value we cannot know stays None, so a
    clause that needs it fails: the unknown is never a yes (notes/counterattack_research.md, integration hints). Opponent elixir is given only
    when the estimate is consistent (opponent_estimate_trusted); opp_counter_in_cycle is True for the cycle verdict 'risky', False for
    'safe' and None for 'unknown', so a Giant push that needs 'no counter in their hand' does not fire on a guess."""
    trusted = opp.get("elixir_est") is not None and opponent_estimate_trusted(opp, now_t)
    ans = sorted((a for a in (memory.get("answers") or []) if 0 <= now_t - a["t"] <= RULE_AFTER_DEFENCE_S), key=lambda a: -a["t"])
    stage = "push_in_progress" if tr is not None else ("after_defence" if ans else "idle")
    phase = "single" if now_t < DOUBLE_ELIXIR_S else ("double" if now_t < OVERTIME_S else "overtime")
    surv = [u for u in friendly if COUNTER_PUSH_ZONE[0] <= u.get("y", 0) <= COUNTER_PUSH_ZONE[1] and u.get("hp", 1.0) >= 0.3
            and not (tr is not None and lane_of(u["x"]) == tr["lane"])]
    sv = sv_hp = sv_near = sv_lane = None
    if surv:
        u = min(surv, key=lambda v: v["y"])
        sv_lane = lane_of(u["x"])
        name = u.get("type") or next((a["cards"][0] for a in ans if a["lane"] == sv_lane and a.get("cards")), None)
        sv, sv_hp, sv_near = name or "unknown", u.get("hp", 1.0), u["y"] <= RIVER_Y + 60
    deck = opp.get("deck") if isinstance(opp.get("deck"), dict) else {}
    last = list(deck.get("last_plays") or [])
    counters = set((kb["cards"].get("Giant") or {}).get("answered_by", []))
    since = next((len(last) - 1 - i for i in range(len(last) - 1, -1, -1) if last[i] in counters), None)
    verdict = (opp.get("cycle") or {}).get("verdict")
    lx, ly, lt = opp.get("last_deploy_x"), opp.get("last_deploy_y"), opp.get("last_deploy_t")
    bl = {lane_of(b["x"]) for b in live_buildings(enemies)}
    lane_i = sv_lane or (ans[0]["lane"] if ans else None) or (tr["lane"] if tr else None) or (lane_of(lx) if lx is not None else None)
    el, er = towers.get("enemy_left"), towers.get("enemy_right")
    ours = [towers.get("your_left"), towers.get("your_right")]
    tank_units = [u for u in friendly if tr is not None and abs(u.get("x", -999) - LANE_X[tr["lane"]]) <= 110]
    near_tank = [u for u in enemies if tank_units and any(abs(u["x"] - t["x"]) <= 120 and abs(u["y"] - t["y"]) <= 120 for t in tank_units)]
    st = {
        "stage": stage, "phase": phase, "our_elixir": elixir, "hand": list(hand_names), "match_time_s": now_t,
        "survivor": sv, "survivor_hp": sv_hp, "survivor_near_bridge": sv_near,
        "opp_elixir": float(opp["elixir_est"]) if trusted else None,
        "opp_plays_seen": opp.get("deploys_seen"), "opp_last_cost": opp.get("last_deploy_cost"),
        "opp_last_lane": ("back" if (ly is not None and ly < BACK_Y) else (lane_of(lx) if lx is not None else None)),
        "opp_play_age_s": (now_t - lt) if lt is not None else None,
        "opp_last_types": list(opp.get("last_deploy_types") or []) or None, "opp_cards_known": list(deck.get("seen") or []) or None,
        "opp_building_in_lane": (lane_i in bl) if lane_i else bool(bl),
        "opp_counter_in_cycle": {"risky": True, "safe": False}.get(verdict),
        "opp_key_counter_just_played": (since is not None and since <= 1) if last else None,
        "opp_other_plays_since_key": since,
        "our_tank_placed_age_s": (now_t - tr["t"]) if tr is not None else None,
        "enemy_swarm_near_our_tank": (sum(1 for u in near_tank if u.get("type") in SWARM_TYPES or not u.get("type")) >= 3) if tr is not None else None,
        "enemy_ranged_defender_near_tower": (any(u.get("type") in RANGED_ENEMY and u["y"] < RIVER_Y - 100 for u in enemies)) if tr is not None else None,
        "enemy_tower_hp": min([v for v in (el, er) if v is not None], default=None),
        "enemy_tower_hp_diff": abs(el - er) if el is not None and er is not None else None,
        "last_push_lane": memory.get("push_lane"),
        "our_tower_hp_behind": ((sum(v for v in ours if v is not None) < sum(v for v in (el, er) if v is not None) - 0.15)
                                if None not in ours and el is not None and er is not None else None),
    }
    return st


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
    ob = opp.get("over_budget") or 0
    if ob >= 4 and ob > 0.35 * n:        # round 4 estimator: most deployments exceeded what they could afford, so the detections are noisy
        return False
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
    """Damage a spell does to a crown tower. Round 6: the 2026 per-card value of data/cards_knowledge/spells_buildings.json (Arrows 75, Fireball 159,
    Zap 48, Log 35, Poison 168, Rocket 342, Lightning 265, Freeze 37; level 11) via cardlogic.tower_damage_info; the old dataset path
    (damage x waves reduced by crown_tower_damage_percent, 43 for Arrows at our level) only when the data has no value for the card."""
    if cl is not None:
        info = cl.tower_damage_info(name)
        if info is not None:
            return info[0]
    if _STATS is None or name not in SPELLS:
        return None
    full = _spell_total_damage(name)
    if full is None:
        return None
    try:
        pct = _STATS[0].card(name)["spell"].get("crown_tower_damage_percent")
    except Exception:
        pct = None
    return full * (1.0 + (pct if pct is not None else 0.0) / 100.0)


TOWER_CHIP_MIN_DMG = 100.0          # round 6: only a spell this strong to a crown tower (Fireball 159, Poison 168, Rocket 342, Lightning 265) is thrown as a chip; Zap / Log / Arrows only finish


def _tower_spell_names(avail) -> list:
    """Spells of the hand that damage a crown tower: the old pair first (Fireball, Arrows), then every other spell with a 2026 tower value, cheapest first."""
    base = [n for n in ("Fireball", "Arrows") if n in avail]
    if cl is None:
        return base
    return base + [n for n in cl.tower_spells(avail) if n not in base]


def tower_spell_choice(bar: float, avail: dict, friendly_near: int, drained: bool, elixir: float, reserve: float,
                       hp_abs: float | None = None, hp_max: float | None = None) -> dict | None:
    """Which spell (if any) to throw at an enemy princess tower whose bar reads `bar`. Fields: card, kind, dmg, left (hit points).
    finish: the spell alone takes the rest (the printed hit points `hp_abs` when the recorder read them: damage >= hit points; bar only: one bar
    pixel of slack); follow-up: the spell plus units already at the tower for TOWER_SPELL_FOLLOW_S finish it; chip: opponent drained and the
    tower is within TOWER_CHIP_FACTOR spells of dying. `hp_max` (towers_max) replaces the assumed ENEMY_PRINCESS_HP."""
    full = float(hp_max) if hp_max else float(ENEMY_PRINCESS_HP)
    if hp_abs is not None:
        left, slack = float(hp_abs), 0.0
    else:
        left, slack = float(bar) * full, full / TOWER_BAR_PX
    if left <= 0:
        return None                     # rubble: a destroyed tower is never a spell target
    best = None
    for name in _tower_spell_names(avail):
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
        elif dmg >= TOWER_CHIP_MIN_DMG and drained and left <= TOWER_CHIP_FACTOR * dmg and elixir - avail[name]["cost"] >= reserve:
            kind = "chip"
        if kind is None:
            continue
        rank = {"finish": 0, "follow-up": 1, "chip": 2}[kind]
        if best is None or (rank, avail[name]["cost"]) < (best["rank"], avail[best["card"]]["cost"]):
            best = {"card": name, "kind": kind, "dmg": dmg, "left": left, "rank": rank}
    return best


def enemy_tower_destroyed(src: str | None, frac, ab) -> bool:
    """Round 9: the recorder marks a destroyed tower with towers_src 'destroyed' (bar None, hit points 0). A bar of None with exactly 0 hit points is the
    same thing from a recorder that does not send towers_src."""
    return src == "destroyed" or (frac is None and isinstance(ab, (int, float)) and ab <= 0)


def tower_low_reads(state: dict, memory: dict, now_t: float) -> dict:
    """Per enemy princess tower ('left'/'right'): {'frac', 'abs', 'hp', 'remembered'} for towers that are (or were within TOWER_LOW_MEMORY_S) low.
    Absolute hit points come from state['towers_abs'] / state['tower_hp_abs'] (keys 'enemy_left' or 'left') when the recorder supplies them,
    else fraction x ENEMY_PRINCESS_HP. A missing bar (None) or a bar that reads HIGHER than a low reading of the last 5 s keeps the low value."""
    towers = state.get("towers") or {}
    ab_src = state.get("towers_abs") or state.get("tower_hp_abs") or {}
    src = state.get("towers_src") or {}
    conf = state.get("towers_conf") or {}
    full = enemy_princess_max(state)
    mem = memory.setdefault("tower_low", {})
    if "tower_dead" not in memory or memory["tower_dead"].get("match") != state.get("match"):
        memory["tower_dead"] = {"match": state.get("match")}
    out: dict = {}
    for tl in ("left", "right"):
        frac = towers.get("enemy_" + tl)
        ab = ab_src.get("enemy_" + tl, ab_src.get(tl))
        if enemy_tower_destroyed(src.get("enemy_" + tl), frac, ab):
            # round 9 (farm run 220241: 15 of 22 'finish' Arrows went into rubble, e.g. m10 105.5 / 132.1 / 162.3 s after the left tower died at 66.8 s)
            mem.pop(tl, None)
            memory["tower_dead"][tl] = True
            continue
        if memory["tower_dead"].get(tl) and frac is None and ab is None:
            continue                # a destroyed tower never comes back: an unread bar after it is still rubble
        c_ = conf.get("enemy_" + tl)
        if ab is not None and isinstance(c_, (int, float)) and c_ < 0.5 and frac is not None:
            ab = None               # a printed-digit read the recorder itself doubts: fall back to the bar
        low = (ab is not None and ab <= TOWER_LOW_FRAC * full) or (frac is not None and frac < TOWER_LOW_FRAC)
        rec = mem.get(tl)
        fresh = rec is not None and 0 <= now_t - rec["t"] <= TOWER_LOW_MEMORY_S
        remembered = False
        if low:
            if fresh:
                frac = rec["frac"] if frac is None else (min(frac, rec["frac"]) if rec["frac"] is not None else frac)
                ab = rec["abs"] if ab is None else (min(ab, rec["abs"]) if rec["abs"] is not None else ab)
            mem[tl] = {"t": now_t, "frac": frac, "abs": ab}
        elif fresh and ((frac is None and ab is None) or (frac is not None and rec["frac"] is not None and frac > rec["frac"] + 0.02)
                        or (ab is not None and rec["abs"] is not None and ab > rec["abs"] + 20)):
            frac, ab, remembered = rec["frac"], rec["abs"], True
        else:
            continue
        hp = ab if ab is not None else (frac * full if frac is not None else None)
        if hp is not None and hp > 0:
            out[tl] = {"frac": frac, "abs": ab, "hp": hp, "remembered": remembered}
    return out


def friendly_near_tower(friendly: list[dict], tl: str) -> int:
    tx, ty = ENEMY_TOWER_XY[tl]
    return sum(1 for u in friendly if not u.get("stale") and u.get("hp", 1.0) >= 0.3
               and abs(u.get("x", -999) - tx) <= 6 * _tiles.TILE_W and abs(u.get("y", -999) - ty) <= 6 * _tiles.ROW_PITCH)


def _coarse_hp(u: dict) -> str | None:
    """The recorder's coarse hp_class ('light' / 'medium' / 'heavy' ...) when its probability is at least R11_COARSE_P, else None."""
    c = u.get("coarse")
    if not isinstance(c, dict):
        return None
    h = c.get("hp_class")
    p = (c.get("p") or {}).get("hp_class", 1.0) if isinstance(c.get("p"), dict) else 1.0
    return h if h and p is not None and p >= R11_COARSE_P else None


R12_FRONT_MAX_N = 2            # round 12: the in-front placement is for one or two attackers (bigger groups keep the splash / middle logic)
R12_MELEE_TILES = 2.0          # ... and for melee answers (range <= this many tiles)


def r12_late_front(card: str, group: list[dict], n: int, kb: dict):
    """Round 12: (x, y, note) for a melee answer to a non-building ground attacker that is already past the pull row (y >= R8_DECOY_LATE_Y), or None.
    Up to MY_TOWER_Y - 45 the card goes one row in front of the deepest attacker (between it and the tower: the round 10 geometry); deeper (it is at
    the tower) beside it, toward the middle (the round 11 geometry). Arrival check (cycle 5 engagement audit: exec 0.4 s + deploy 1.0 s, 1 tile/s):
    from y >= 433 the attacker reaches the tower's front in <= ~3 s, before a defender on the middle tile (4-6 tiles away) can reach it."""
    if n > R12_FRONT_MAX_N or card in RANGED or card_role(card) == "surround_melee" or cl is None or not group:
        return None
    try:
        rng = float(cl.profile(card, kb).range or 9.0)
    except Exception:       # noqa: BLE001
        rng = 9.0
    if rng > R12_MELEE_TILES:
        return None
    ground = [u for u in group if isinstance(u.get("y"), (int, float)) and isinstance(u.get("x"), (int, float))
              and not is_building_type(u.get("type")) and can_hit(card, u.get("type")) is not False]
    if not ground:
        return None
    deep = max(ground, key=lambda u: u["y"])
    if deep["y"] < R8_DECOY_LATE_Y:
        return None
    if deep["y"] <= MY_TOWER_Y - 45:
        px, py = deep["x"], min(MY_TOWER_Y - 20, deep["y"] + 1.2 * TILE_PX)
        note = f"; already at y={deep['y']:.0f}: placed directly in front of it"
    else:
        side = 1.0 if CENTER_X > deep["x"] else -1.0
        px, py = deep["x"] + side * 18.0, min(MY_TOWER_Y - 10, deep["y"] + 0.5 * TILE_PX)
        note = f"; already at the tower (y={deep['y']:.0f}): dropped beside it"
    px, py = cl.safe_target(card, px, py, kb)
    return px, py, note + f" ({px:.0f}, {py:.0f})"


def r11_two_cards(group: list[dict]) -> bool:
    """Round 11: exactly two UNTYPED enemy units that are two separate mid-size cards, not one swarm. Recorded evidence (units.jsonl, every archived
    match, untyped pairs past y 330 whose tracks were typed later): swarm pairs (Skeletons / Goblins / Minions) were born together (track age difference
    median 0.0 s, 75 % <= 0.3 s), pairs with a mid-size card were not (median 5.9 s, 75 % >= 1.8 s); spacing does not separate them (median 27 vs 35 px).
    Live states also carry coarse.hp_class: two non-light units are two cards, two light ones stay a swarm. The old rule ('two untyped = swarm-like')
    refused Mini P.E.K.K.A: 16 of ~50 Mini P.E.K.K.A plays on 2026-11-26 came from the executor fallback after 45-97 s."""
    if len(group) != 2 or any(u.get("type") for u in group):
        return False
    hc = [_coarse_hp(u) for u in group]
    if all(h == "light" for h in hc):
        return False
    if all(h is not None and h != "light" for h in hc):
        return True
    ages = [u.get("age_s") for u in group]
    if any(a is None for a in ages):
        return False
    return abs(float(ages[0]) - float(ages[1])) >= R11_SPLIT_AGE_S


def group_value(group: list[dict], cards: dict) -> float:
    """Elixir the group's cards cost the opponent (typed: card cost per unit; untyped: 1 per unit, except a LONE untyped unit: R10_LONE_UNTYPED_VALUE).
    Round 10 (farm runs 220241-224910): of 17 lone tracks that crossed the river untyped and were typed later, 14 were 3-5 elixir cards (Archers x4,
    Musketeer x3, Mini P.E.K.K.A x2, Skeleton Army x2, Giant, Golden Knight, Valkyrie), 3 were cheap (Goblins x2, Skeletons); valued at 1 the advisor left
    them to the tower (224313_m1 71-85 s: an untyped Valkyrie took the left tower 1399 -> 2 while we held at 5-8 elixir)."""
    if len(group) == 1 and not group[0].get("type"):
        return R10_LONE_UNTYPED_VALUE
    if r11_two_cards(group):
        return 2 * R10_LONE_UNTYPED_VALUE
    fix = visible_share_fix(group, cards) if R17_VALUE_FIX else {}           # round 17: one card per visible type, not cost / units per badge
    return sum(fix.get(u.get("type"), unit_stake(u, cards, "Arrows")[0]) if u.get("type") else 1.0 for u in group)


def is_swarm_type(t: str | None) -> bool:
    """Round 17: a swarm card by the data (3+ units per card: Skeleton Army, Goblin Gang, Minion Horde, Bats, Barbarians ...), not only the three
    legacy names of SWARM_TYPES (a Skeleton Army + Goblins clump failed the Arrows rule's 'swarm' test unless it reached 4 kills)."""
    if not t:
        return False
    if t in SWARM_TYPES:
        return True
    if cl is None:
        return False
    try:
        p = cl.profile(t)
        return p.kind in ("troop", "champion") and p.count >= 3
    except Exception:          # noqa: BLE001
        return False


CL_COST_WEIGHT = 0.35          # cardlogic.score_defender's flat cost term (score -= 0.35 x cost)


def cl_sensible(c) -> bool:
    """Round 17: a cardlogic candidate is a SENSIBLE answer when its score WITHOUT the flat cost term clears cardlogic.MIN_DEFENDER_SCORE. The cost
    term ranks cheap cards first, but as a gate it made every 3+ elixir card without data bonuses 'not sensible' against an untyped unit (-0.35 x 3
    < -1.0): 120013_m1 25-36 s held 'nothing affordable' at 8-9 elixir with Witch / Night Witch / Guards in hand while the right tower fell 3052 -> 0.
    Over-paying stays capped by cardlogic's OVERPAY_MAX (-inf) and advise's R13 COST_SLACK."""
    if c is None or cl is None:
        return False
    if not R17_SENSIBLE:
        return c.score >= cl.MIN_DEFENDER_SCORE
    try:
        return c.score + CL_COST_WEIGHT * float(c.prof.cost) >= cl.MIN_DEFENDER_SCORE
    except Exception:          # noqa: BLE001
        return c.score >= cl.MIN_DEFENDER_SCORE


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
    if cl is not None:
        try:
            fx = cl.facts(name)                  # round 19: data/card_facts.json first (Furnace is a troop since Aug 2025)
        except Exception:                        # noqa: BLE001
            fx = None
        if fx:
            return fx.get("type") == "building"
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


def body_dy(u: dict) -> float:
    """Reference px between a unit's level badge (what the recorder logs) and the unit's ground position (what a spell must cover): BODY_DY by
    type, else the recorder's coarse hp_class, else by hit points from the stats table, else BODY_DY_UNKNOWN."""
    t = u.get("type")
    if t in BODY_DY:
        return float(BODY_DY[t])
    c = u.get("coarse") if isinstance(u.get("coarse"), dict) else {}
    if c.get("hp_class") in BODY_DY_CLASS:
        return float(BODY_DY_CLASS[c["hp_class"]])
    if t:
        hp = None
        if cl is not None:
            hp = cl.profile(t).hp
        elif _STATS is not None:
            try:
                hp = _STATS[0].hp(t, _STATS[2])
            except Exception:
                hp = None
        if hp:
            return 12.0 if hp < 400 else (34.0 if hp >= 1400 else 22.0)
    return float(BODY_DY_UNKNOWN)


def predict_ground(u: dict, lead_s: float) -> tuple[float, float]:
    """predict() moved from the badge to the unit's ground position: the point a spell has to cover."""
    x, y = predict(u, lead_s)
    return x, y + body_dy(u)


def spell_radius_t(name: str) -> float:
    """The spell's radius in tiles from the card data (cardlogic profile: Arrows 3.5, Fireball 2.5 ...), else SPELLS, else 2.5."""
    if cl is not None:
        try:
            r = cl.profile(name).radius
            if r:
                return float(r)
        except Exception:
            pass
    return float((SPELLS.get(name) or {}).get("radius_t", 2.5))


def spell_travel_s(name: str, x: float, y: float) -> float:
    """Seconds from the release to the hit for a spell aimed at (x, y): projectile spells fly from our king tower at their data speed; the others
    use cardlogic.TRAVEL_S (deploy delay), else SPELLS travel_s, else 0.8."""
    if name in SPELL_SPEED_TPS:
        return math.dist(_tp(*KING_XY), _tp(x, y)) / SPELL_SPEED_TPS[name] + SPELL_EXTRA_S.get(name, 0.0)
    if cl is not None and name in cl.TRAVEL_S:
        return float(cl.TRAVEL_S[name])
    return float((SPELLS.get(name) or {}).get("travel_s", 0.8))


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


def card_unit_count(t: str, cards: dict) -> int:
    """Units one card of type `t` deploys (UNIT_COUNT_FIX, else the stats table, else 1)."""
    count = UNIT_COUNT_FIX.get(t)
    if count is None and _STATS is not None:
        try:
            count = _STATS[0].count(t)
        except Exception:       # noqa: BLE001
            count = None
    return max(1, int(count or 1))


def visible_share_fix(units: list[dict], cards: dict) -> dict:
    """Round 17: {type: elixir share of ONE visible track} for the typed units of `units`. The recorder shows about one badge per swarm card
    (archived matches 26-27 Nov: Skeleton Army median 1 track of 15 units, p90 2; Minion Horde 1 of 6; Minions 1 of 3; Goblins 1 of 3), so the
    old per-unit share (cost / units) valued a whole Skeleton Army at 0.2 elixir: the tower was left to 'tank' it, R13 capped the answer at 1.2
    elixir and Arrows failed its value check (220241_m5 17-18 s: Skeleton Army + Goblins at the tower, hold at 5.3 elixir, right tower 1890 -> 0).
    Each type now counts as ceil(tracks / units per card) cards, spread over its tracks."""
    n = Counter(u.get("type") for u in units if u.get("type"))
    out = {}
    for t, k in n.items():
        cost = (cards.get(t) or {}).get("cost")
        if cost is None and _STATS is not None:
            try:
                cost = _STATS[0].cost(t)
            except Exception:   # noqa: BLE001
                cost = None
        if cost is None:
            continue
        cnt = card_unit_count(t, cards)
        out[t] = float(cost) * math.ceil(k / cnt) / k
    return out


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
    frac = min(1.0, dmg / max(1.0, hp * float(u.get("hp", 1.0) or 1.0)))
    if globals().get("R20_SPELL_KILL") and spell in R20_CHIP_SPELLS and frac < globals().get("R20_KILL_FRAC", 0.9):
        frac *= globals().get("R20_CHIP_SHARE", 0.35)       # round 20: a unit the spell leaves alive is chip damage, not value (Arrows on Musketeers)
    return share, frac


def plan_spell(name: str, units: list[dict], cards: dict, lead_s: float, max_units: int = 16) -> dict | None:
    """Aim `name` at the units: predict each unit's GROUND position `lead_s` + flight time ahead, then centre the spell on the best-covered group
    (most elixir destroyed inside the data radius minus SPELL_MARGIN_T; the tightest such group; centre of its minimum enclosing circle). The flight
    time depends on the aim point, so the aim is solved twice (start: the units' current ground centroid). None when nothing worth hitting is left
    (buildings are skipped). Fields: x, y (aim, ref px), now_x, now_y (badge centroid of the covered units now), n (units inside), killed (units
    mostly destroyed), value (elixir value destroyed), cost, lead_s (latency + flight)."""
    us = [u for u in units if not is_building_type(u.get("type"))]
    if not us:
        return None
    stakes = [unit_stake(u, cards, name) for u in us]
    fix = visible_share_fix(us, cards) if R17_VALUE_FIX else {}              # round 17: a swarm card's value is spread over the tracks the recorder shows, not cost / units
    stakes = [(fix.get(u.get("type"), st[0]), st[1]) if u.get("type") else st for u, st in zip(us, stakes)]
    order = sorted(range(len(us)), key=lambda i: -stakes[i][0] * stakes[i][1])[:max_units]
    us, stakes = [us[i] for i in order], [stakes[i] for i in order]
    weights = [s * f + 0.05 for s, f in stakes]
    radius = max(0.3, spell_radius_t(name) - SPELL_MARGIN_T)
    gx = [predict_ground(u, 0.0) for u in us]
    ax, ay = sum(p[0] for p in gx) / len(gx), sum(p[1] for p in gx) / len(gx)
    idx: list[int] = []
    lead = lead_s
    for _ in range(2):
        lead = lead_s + spell_travel_s(name, ax, ay)
        pts = [_tp(*predict_ground(u, lead)) for u in us]
        idx, centre = best_cover(pts, weights, radius)
        if not idx:
            return None
        ax, ay = _from_tp(centre)
    cov = [us[i] for i in idx]
    eff = swarm_eff(us, cards)              # round 18: units per badge (a swarm card shows ~1 badge)
    return {"card": name, "x": ax, "y": ay, "n": len(idx), "killed": sum(1 for i in idx if stakes[i][1] >= 0.5),
            "eff_killed": round(sum(eff[i] for i in idx if stakes[i][1] >= 0.5), 1), "typed": any(u.get("type") for u in cov),
            "swarm": any(is_swarm_type(u.get("type")) for u in cov),
            "value": sum(stakes[i][0] * stakes[i][1] for i in idx), "cost": (cards.get(name) or {}).get("cost", 3),
            "now_x": sum(u["x"] for u in cov) / len(cov), "now_y": sum(u["y"] for u in cov) / len(cov), "lead_s": lead}


def spell_pool(lane_units: list[dict], enemies: list[dict], name: str) -> list[dict]:
    """The units a spell at this lane's group may also catch: the lane group plus units of the other lane (at or past ARROW_Y) within one spell
    diameter of a group unit. A clump straddling the centre line was split in two by lane_of and each half judged alone."""
    if not lane_units:
        return []
    reach = 2.0 * spell_radius_t(name)
    ids = {id(u) for u in lane_units}
    extra = [u for u in enemies if id(u) not in ids and u["y"] >= ARROW_Y and not is_building_type(u.get("type"))
             and any(math.dist(_tp(u["x"], u["y"]), _tp(v["x"], v["y"])) <= reach for v in lane_units)]
    return list(lane_units) + extra


def aim_tower_spell(name: str, lane: str, enemies: list[dict], lead_s: float, cards: dict | None = None) -> dict:
    """Where to throw `name` at the enemy princess tower of `lane`: on the tower's footprint centre (tiles.TOWERS) and, when enemy units stand
    next to the tower, moved toward them (grid of TOWER_AIM_STEP_T tiles) as far as the tower centre stays inside the circle shrunk by
    SPELL_MARGIN_T, so the tower is hit whatever the aim error and the units inside are a bonus. Rolling spells (The Log, Barbarian Barrel) start on
    the tower column just below the lowest unit in front of the tower. Fields: x, y, n (units also inside), value (their elixir), tower (x, y)."""
    tx, ty = ENEMY_TOWER_XY[lane]
    out = {"x": tx, "y": ty, "n": 0, "value": 0.0, "tower": (tx, ty)}
    prof = cl.profile(name) if cl is not None else None
    r = spell_radius_t(name)
    reach = r - SPELL_MARGIN_T
    lead = lead_s + spell_travel_s(name, tx, ty)
    pts = []
    for u in enemies:
        if is_building_type(u.get("type")) or u.get("stale") or not isinstance(u.get("x"), (int, float)):
            continue
        if prof is not None and u.get("type"):
            fl = cl.profile(u["type"]).flying
            if (fl and not prof.hits_air) or (not fl and not prof.hits_ground):
                continue
        pts.append((_tp(*predict_ground(u, lead)), unit_stake(u, cards or {}, "Arrows")[0]))
    c0 = _tp(tx, ty)
    if prof is not None and prof.spell_kind == "small_ground":
        front = [p for p, _ in pts if abs(p[0] - c0[0]) <= reach and c0[1] <= p[1] <= c0[1] + 4.0]
        if front:
            sy = max(p[1] for p in front) + 0.3
            out.update(y=sy * _tiles.ROW_PITCH, n=len(front))
        return out
    if reach <= 0 or not pts:
        return out
    steps = int(reach / TOWER_AIM_STEP_T)
    best = (0.0, 0.0, c0, 0)
    for i in range(-steps, steps + 1):
        for j in range(-steps, steps + 1):
            d = math.hypot(i * TOWER_AIM_STEP_T, j * TOWER_AIM_STEP_T)
            if d > reach + 1e-9:
                continue
            c = (c0[0] + i * TOWER_AIM_STEP_T, c0[1] + j * TOWER_AIM_STEP_T)
            ins = [w for p, w in pts if math.dist(c, p) <= reach]
            w = sum(ins)
            if w > best[0] + 1e-9 or (abs(w - best[0]) <= 1e-9 and d < best[1]):
                best = (w, d, c, len(ins))
    if best[3]:
        x, y = _from_tp(best[2])
        out.update(x=round(x, 1), y=round(y, 1), n=best[3], value=round(best[0], 2))
    return out


def enemy_princess_max(state: dict) -> float:
    """Full hit points of an enemy princess tower: the recorder's towers_max (read from the printed digits), else ENEMY_PRINCESS_HP."""
    v = (state.get("towers_max") or {}).get("enemy_princess")
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and v > 0 else float(ENEMY_PRINCESS_HP)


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


# ---- round 5 (notes/mistakes_round5.md R1-R14, notes/advisor_round5.md). Numbers are the rule values from those notes; anything not measured says so.
ENEMY_DECK = ("Skeletons", "Goblins", "Bomber", "Archers", "Minions", "Tombstone", "Mini P.E.K.K.A", "Giant")   # R5: all 23 bot matches with deploys
ENEMY_TANK_TYPES = {"Giant", "Mini P.E.K.K.A", "Hog Rider", "Royal Giant", "Golem", "Prince", "Battle Ram", "Mega Knight", "P.E.K.K.A", "Balloon"}
DECK_KNOWN_MIN_TYPES = 2          # R5: the deck is "known" once this many of its 8 types were seen (and at most one type outside it)
# our preferred answers per enemy type of that deck (first affordable, sensible card wins); spells are decided by plan_spell, not here
DECK_PREFS = {"Minions": ("Spear Goblins", "Archers", "Musketeer"),                   # air: only ranged cards hit it (Knight / Mini P.E.K.K.A cannot)
              "Bomber": ("Archers", "Spear Goblins", "Musketeer", "Knight", "Valkyrie"),   # out of its 5-tile range, or a melee card that reaches it
              "Goblins": ("Valkyrie", "Knight", "Archers", "Spear Goblins"),          # ground swarm: melee surround first
              "Skeletons": ("Valkyrie", "Knight", "Archers", "Spear Goblins"),
              "Archers": ("Knight", "Skeletons", "Valkyrie", "Musketeer"),
              "Mini P.E.K.K.A": ("Skeletons", "Spear Goblins", "Knight", "Musketeer")}   # pull at the centre, then shoot; never a 4-elixir answer
RESERVE_R1 = 3.0                  # R1: elixir kept after any non-urgent play
RESERVE_R1_TANK = 4.0             # ... while an enemy tank is on the board or was played in the last TANK_RECENT_S (a Mini P.E.K.K.A is 4)
TANK_RECENT_S = 20.0
TOWER_URGENT_TILES = 8.0          # R1: a group this close to our tower may be answered below the reserve
TOWER_LEAVE_VALUE = 2.0           # R1: a group worth this much or less (Skeletons, Bomber, a lone Goblins) is no emergency (an answer is urgent above it) ...
TOWER_LEAVE_HP = 0.5              # ... and the tower tanks cheap groups (4 s patience) while it is ABOVE this
R1_NO_WAIT = True                 # 2026-12-07: the R1 reserve does not hold an answer back from these attackers (switch off to restore the old rule)
R1_NO_WAIT_TYPES = {"Mini P.E.K.K.A", "Wizard", "Musketeer"}   # measured, 293 archived matches 12-03..12-06, R1 holds deduplicated per lane and 12 s:
#                                   with one of these in the group the lane tower lost 297 hp in the next 12 s (32 % of holds 300+, n 222; wins alone 228,
#                                   n 105); every other group 121 hp (15 %, n 1371). The 30 latest losses: 61 such holds in 19 matches in the replay.
R1_NO_WAIT_BAD = {("Mini P.E.K.K.A", "Cannon"), ("Mini P.E.K.K.A", "Bomber"), ("Musketeer", "Bomber")}   # ... unless the pick is a measured bad first
#                                   card for that attacker (adv_defense D5_TABLE: Cannon 714 / Bomber 365 hp per push on a Mini P.E.K.K.A, Bomber 614 on a
#                                   Musketeer): then the old hold stands
COST_SLACK = 1.0                  # R13: our card may cost at most the enemy group's elixir value plus this (not against a tank)
ELIXIR_BIAS = 0.5                 # R11: the recorder reads a whole-number floor, so the true elixir is about 0.5 higher (Giant thresholds only)
GIANT_MIN_EST = 8.0               # R4
GIANT_MIN_EST_LANE_READ = 7.0     # R2 (one-lane opponent read): the Giant in the OTHER lane may start a point earlier
GIANT_TANK_QUIET_S = 25.0         # R4: no enemy tank in our half this long
GIANT_LANE_QUIET_S = 20.0         # R4: no enemy deploy in the chosen lane this long
LANE_READ_WINDOW_S = 40.0         # R2
LANE_READ_FRAC = 0.8
LANE_READ_MIN_DEPLOYS = 3
DEAD_SLOT_S = 45.0                # R7
GIANT_SUPPORT_WINDOW_S = 6.0      # R8: support only this long after the Giant crossed the river
GIANT_LOST_WITHOUT_CROSSING_S = 14.0   # R8: a Giant never seen crossing: the whole walk (about 4 s) plus the window, then give up
CHASE_FROM_S = 100.0              # R14: behind on crowns from here (80 s left of 180): bank elixir, Giant + support at the weakest tower
CHASE_BANK = 9.0                  # elixir (estimate) at which the chase Giant goes
TIE_CHIP_FROM_S = 270.0           # overtime's last 30 s with equal crowns: chip the weakest tower (the lowest-HP tower loses the tiebreak)
TOWER_GONE_S = 3.0                # a tower bar missing this long after it was seen counts as destroyed (a crown)


def r5_update(state: dict, memory: dict, now_t: float, enemies: list[dict], opp: dict, hand_names: list[str], towers: dict) -> dict:
    """Per-match bookkeeping kept in memory['r5']: enemy deploy history (lane, cost, types), enemy types seen, tank sightings, the time each
    hand card has been waiting unplayed (R7), tower presence (crowns). A new match (state['match'] changes or the clock goes back) starts over."""
    r5 = memory.get("r5")
    if r5 is None or r5.get("match") != state.get("match") or now_t < r5.get("t", 0.0) - 5.0:
        r5 = {"match": state.get("match"), "deploys": [], "types": set(), "tank_half_t": None, "tank_seen_t": None, "tank_played_t": None,
              "hand_since": {}, "tw": {}, "t": now_t, "giant_cross_t": None}
        memory["r5"] = r5
    r5["t"] = now_t
    ld = opp.get("last_deploy_t")
    if ld is not None and (not r5["deploys"] or abs(r5["deploys"][-1]["t"] - float(ld)) > 1e-6):
        lx = opp.get("last_deploy_x")
        types = [t for t in (opp.get("last_deploy_types") or []) if t]
        r5["deploys"].append({"t": float(ld), "lane": lane_of(lx) if lx is not None else None, "cost": opp.get("last_deploy_cost"), "types": types})
        r5["types"].update(types)
        if any(t in ENEMY_TANK_TYPES for t in types):
            r5["tank_played_t"] = float(ld)
    for u in enemies:
        t = u.get("type")
        if t:
            r5["types"].add(t)
        if t in ENEMY_TANK_TYPES:
            r5["tank_seen_t"] = now_t
            if u["y"] >= RIVER_Y:
                r5["tank_half_t"] = now_t
    hs = r5["hand_since"]
    for n in list(hs):
        if n not in hand_names:
            hs.pop(n)                       # played (or hidden): the clock restarts when it is drawn again
    for n in hand_names:
        hs.setdefault(n, now_t)
    for k in ("your_left", "your_right", "enemy_left", "enemy_right"):
        rec = r5["tw"].setdefault(k, {"seen": False, "none_since": None})
        v = towers.get(k)
        if v is not None and v > 0.0:
            rec["seen"], rec["none_since"] = True, None
        elif rec["seen"] and rec["none_since"] is None:
            rec["none_since"] = now_t
    return r5


def r5_crowns(r5: dict, now_t: float) -> tuple[int, int]:
    """(our crowns, their crowns) from princess towers that were seen and then stayed missing for TOWER_GONE_S (the recorder has no crown count)."""
    def gone(k: str) -> bool:
        rec = r5["tw"].get(k)
        return bool(rec and rec["seen"] and rec["none_since"] is not None and now_t - rec["none_since"] >= TOWER_GONE_S)
    return sum(gone(k) for k in ("enemy_left", "enemy_right")), sum(gone(k) for k in ("your_left", "your_right"))


def r5_lane_read(r5: dict, now_t: float) -> str | None:
    """R2: the lane that holds at least LANE_READ_FRAC of the enemy deploys of the last LANE_READ_WINDOW_S (needs LANE_READ_MIN_DEPLOYS)."""
    recent = [d["lane"] for d in r5["deploys"] if d["lane"] and 0 <= now_t - d["t"] <= LANE_READ_WINDOW_S]
    if len(recent) < LANE_READ_MIN_DEPLOYS:
        return None
    lane, n = Counter(recent).most_common(1)[0]
    return lane if n / len(recent) >= LANE_READ_FRAC else None


def r5_tank_out(r5: dict, now_t: float, enemies: list[dict]) -> bool:
    """R1: an enemy tank is on the board now or was played in the last TANK_RECENT_S."""
    tp, ts = r5["tank_played_t"], r5["tank_seen_t"]      # seen anywhere on the board in the last 20 s (the detector flickers) or seen being deployed
    return (any(u.get("type") in ENEMY_TANK_TYPES for u in enemies) or (tp is not None and 0 <= now_t - tp <= TANK_RECENT_S)
            or (ts is not None and 0 <= now_t - ts <= TANK_RECENT_S))


def r5_giant_gate(r5: dict, lane: str, now_t: float, elixir_read: float, lane_read: str | None, minimum: float | None = None) -> str | None:
    """R4: None when a Giant may go in `lane`, else the reason it may not. `minimum` (round 6: a heavy tank other than the Giant) replaces the elixir minimum."""
    est = elixir_read + ELIXIR_BIAS
    need = minimum if minimum is not None else (GIANT_MIN_EST_LANE_READ if lane_read is not None and lane == other(lane_read) else GIANT_MIN_EST)
    if est < need:
        return f"elixir {elixir_read:.1f} (about {est:.1f}) is under the Giant minimum {need:.0f}"
    th = r5["tank_half_t"]
    if th is not None and 0 <= now_t - th <= GIANT_TANK_QUIET_S:
        return f"an enemy tank was in our half {now_t - th:.0f} s ago (needs {GIANT_TANK_QUIET_S:.0f} s of quiet)"
    for d in r5["deploys"]:
        if d["lane"] == lane and 0 <= now_t - d["t"] <= GIANT_LANE_QUIET_S:
            return f"the enemy deployed in the {lane} lane {now_t - d['t']:.0f} s ago (needs {GIANT_LANE_QUIET_S:.0f} s of quiet)"
    return None


def r5_deck_known(r5: dict) -> bool:
    seen = r5["types"]
    return len(seen & set(ENEMY_DECK)) >= DECK_KNOWN_MIN_TYPES and len(seen - set(ENEMY_DECK)) <= 1


def _advise(state: dict, kb: dict, frame_scale: float, memory: dict | None = None) -> dict:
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
        cost = (cards.get(name) or {}).get("cost") if name else None
        if name and cost is None and cl is not None and name != "Mirror":
            cost = cl.cost_of(name, kb)             # round 6: a card cards.json does not list is costed from the research data (else an assumed 4)
        generic = h.get("state") == "card" and not name
        if generic:
            c_read = h.get("cost")                   # round 7: the drop digit the recorder read for a card it could not name (None: unknown)
            cost = float(c_read) if isinstance(c_read, (int, float)) and not isinstance(c_read, bool) and 1 <= c_read <= 10 else None
        slots.append({"slot": h["slot"], "name": name, "cost": cost, "ready": h.get("state") == "card", "generic": generic})

    hand_names = [sl["name"] for sl in slots if sl["name"]]
    foreign_hand = cl is not None and any(n not in cl.LEGACY_CARDS for n in hand_names)    # round 6: a card the original rules do not know is in hand
    deck_model = None
    if cl is not None:
        deck_model = memory.get("cl_deck")
        if deck_model is None or memory.get("cl_deck_match") != state.get("match"):
            dk = state.get("deck")
            deck_model = cl.DeckModel([d.get("card") if isinstance(d, dict) else d for d in dk] if isinstance(dk, (list, tuple)) else None, kb)
            memory["cl_deck"], memory["cl_deck_match"] = deck_model, state.get("match")
        deck_model.update(hand_names + [state.get("next_card")])
    oc = sync_our_cycle(state, memory, kb, [sl["name"] for sl in slots])      # round 4: our own queue (None until the 8-card deck is known)

    plan: list[dict] = []
    left = {"e": float(elixir)}
    used: set[int] = set()

    def available() -> dict[str, dict]:
        return {s["name"]: s for s in slots
                if s["ready"] and s["name"] and s["cost"] is not None and s["slot"] not in used and s["cost"] <= left["e"]}

    def add(slot: dict, lane: str, why: str, y: float | None = None, x: float | None = None) -> None:
        tx = LANE_X[lane] if x is None else x
        ty = (MY_TOWER_Y - 70) if y is None else y
        if cl is not None and slot["name"] not in cl.LEGACY_CARDS:
            tx, ty = cl.safe_target(slot["name"], tx, ty, kb)     # round 6: a unit / building never lands on their half or on our own tower
        plan.append({"action": "play", "slot": slot["slot"], "card": slot["name"], "cost": slot["cost"], "lane": lane,
                     "from_frame": to_frame(SLOT_CENTERS_X[slot["slot"]], SLOT_Y, win, frame_scale),
                     "to_frame": to_frame(tx, ty, win, frame_scale), "to_ref": [round(tx), round(ty)],
                     "why": why})
        used.add(slot["slot"])
        left["e"] -= slot["cost"]
        if cl is not None and slot["name"] not in cl.LEGACY_CARDS and cl.profile(slot["name"], kb).kind == "building":
            memory.setdefault("cl_bld", {})[slot["name"]] = float(state.get("t") or 0)      # cardlogic does not stack the same building while it stands

    def generic_pool(allow_named: bool) -> list[dict]:
        """Round 7: slots that can still be played as a generic troop. An UNNAMED ready slot always counts (its read cost, else GENERIC_COST_UNKNOWN);
        a named troop (not a spell / building) counts only when `allow_named` (the cap rule: the named rules above declined every card)."""
        out = []
        gl: dict = memory.setdefault("generic_last", {})
        for sl in slots:
            if not sl["ready"] or sl["slot"] in used:
                continue
            if sl["generic"]:
                cst = sl["cost"] if sl["cost"] is not None else GENERIC_COST_UNKNOWN
            elif allow_named and sl["name"] and sl["cost"] is not None and card_role(sl["name"]) not in SPELL_ROLES + ("building_pull", "building_siege"):
                if cl is not None:
                    pr = cl.profile(sl["name"], kb)
                    if pr.kind in ("spell", "building"):
                        continue
                    if pr.buildings_only:
                        continue            # round 17: a Hog Rider / Giant / Balloon walks past the attackers (120013_m1 26.7 s: Hog Rider as 'generic defence')
                cst = sl["cost"]
            else:
                continue
            if cst <= left["e"] + 1e-9:
                out.append({**sl, "gcost": cst, "gtried": gl.get(sl["slot"], -1e9)})
        out.sort(key=lambda c: (c["gcost"], c["gtried"], c["slot"]))        # cheapest first; equal cost: the slot tried longest ago (rotation)
        return out

    def add_generic(c: dict, lane: str, why: str, x: float | None = None, y: float | None = None) -> None:
        tx = LANE_X[lane] + 0.35 * (CENTER_X - LANE_X[lane]) if x is None else x
        ty = (MY_TOWER_Y - 70) if y is None else y
        if cl is not None:
            tx, ty = cl.safe_target(c["name"] or "Knight", tx, ty, kb)     # off our own tower, inside our half
        plan.append({"action": "play", "slot": c["slot"], "card": c["name"], "cost": c["gcost"], "lane": lane,
                     "from_frame": to_frame(SLOT_CENTERS_X[c["slot"]], SLOT_Y, win, frame_scale),
                     "to_frame": to_frame(tx, ty, win, frame_scale), "to_ref": [round(tx), round(ty)],
                     "why": why, "rule": "generic_unnamed" if c["generic"] else "generic_troop", "generic": True,
                     "cost_assumed": bool(c["generic"] and c["cost"] is None)})
        used.add(c["slot"])
        left["e"] -= c["gcost"]
        memory.setdefault("generic_last", {})[c["slot"]] = float(state.get("t") or 0)

    enemies = [u for u in (state.get("enemy_units") or [])
               if not u.get("stale") and not is_ghost(u) and isinstance(u.get("x"), (int, float)) and isinstance(u.get("y"), (int, float))]   # ghosts never trigger plays
    threats = [u for u in enemies if u["y"] >= THREAT_Y]
    towers = state.get("towers") or {}
    opp = state.get("opponent") or {}

    now0 = float(state.get("t") or 0)
    r5 = r5_update(state, memory, now0, enemies, opp, hand_names, towers)
    lane_read = r5_lane_read(r5, now0)                    # R2: the lane the opponent keeps attacking, or None
    crowns_us, crowns_them = r5_crowns(r5, now0)
    r1_reserve = RESERVE_R1_TANK if r5_tank_out(r5, now0, enemies) else RESERVE_R1      # R1
    if crowns_us > crowns_them:
        mode = "lead"                                     # R14: ahead by a crown: defend only
    elif now0 >= CHASE_FROM_S and (crowns_us < crowns_them or now0 >= OVERTIME_S):
        mode = "chase"                                    # R14: behind (or in overtime, first crown wins): bank elixir, Giant + support at the weakest tower
    else:
        mode = "normal"
    memory["r5_mode"] = mode

    # ---- 0) ROUND 5 HARD OVERRIDE: an enemy princess tower that one spell finishes (or is nearly dead) is hit NOW, before threats, the
    #          group cooldown, the reserve and the counter-attack rules. 172930_m6 was lost with the enemy tower at 13 HP and Arrows in hand.
    lows = tower_low_reads(state, memory, now0)
    cast_t: dict = memory.setdefault("tower_cast", {})
    for tl, rd in sorted(lows.items(), key=lambda kv: kv[1]["hp"]):
        if 0 <= now0 - cast_t.get(tl, -1e9) < TOWER_CAST_REFIRE_S:
            continue
        av0 = available()
        fin = []
        for nm in _tower_spell_names(av0):
            dmg = tower_spell_damage(nm) if nm in av0 else None
            if not dmg:
                continue
            # 2026-11-27 spell audit: the override fires only when the spell is LETHAL by the best hit-point read: damage >= the printed hit
            # points (towers_abs), or >= bar x towers_max when only the bar is known. The old 1.5 x margin and the < 12 % bar 'chip' cast
            # 3-4 elixir ahead of every defence for a tower that survived it; a non-lethal chip is rule 1b's job (drained opponent only).
            if dmg >= rd["hp"]:
                fin.append((av0[nm]["cost"], -dmg, nm, dmg))                # the cheapest lethal spell
        if not fin:
            continue
        nm, dmg = min(fin)[2], min(fin)[3]
        aim = aim_tower_spell(nm, tl, enemies, min(MAX_LEAD_S, max(0.0, float(state.get("age_s") or 0.0)) + float(state.get("drag_s", DRAG_LATENCY_S))), cards)
        tx, ty = aim["x"], aim["y"]
        cast_t[tl] = now0
        info = cl.tower_damage_info(nm) if cl is not None else None
        src = info[1] if info else "old dataset path"
        bonus = f", also {aim['n']} enemy unit(s) beside it worth {aim['value']:.1f}" if aim["n"] else ""
        add(av0[nm], tl, f"OVERRIDE: enemy {tl} tower has {'' if rd['abs'] is not None else 'about '}{rd['hp']:.0f} hp"
            f"{' (remembered low reading)' if rd['remembered'] else ''}; {nm} does {dmg:.0f} to a crown tower [{src}]: lethal finish, cast now at "
            f"({tx:.0f}, {ty:.0f}) (tower centre {aim['tower'][0]:.0f}, {aim['tower'][1]:.0f}{bonus}), ahead of defence and reserve rules",
            y=ty, x=tx)
        plan[-1]["rule"] = "tower_finish_override"
        plan[-1]["aim"] = {"x": tx, "y": ty, "n": aim["n"], "value": aim["value"], "tower": list(aim["tower"])}
        return _finish(plan, left["e"], opp)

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

    def under_fire(lane: str) -> bool:
        """Round 17: this lane's princess tower is losing hit points now (our 1.5 s abs history or the recorder's hp_loss_rate >= R10_RANGED_RATE)
        with an enemy of that lane past the river. While it is, the PATIENCE holds (let the tower tank, the R1 reserve, the R13 cost cap, waiting on
        an answer that is too small) do not apply: in the archived losses those holds were followed by the most tower damage (sim_round17)."""
        rate = max(float(((memory.get("r8") or {}).get("rate") or {}).get(lane) or 0.0),
                   float((state.get("hp_loss_rate") or {}).get("your_" + lane) or 0.0))
        return R17_FIRE and rate >= R10_RANGED_RATE and any(lane_of(u["x"]) == lane and u["y"] >= RIVER_Y for u in enemies)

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
                        "types": sorted({u.get("type") for u in group if u.get("type")}), "cards": [p["card"] or "unnamed card" for p in played],
                        "cost": sum(float(p.get("cost") or 0.0) for p in played)})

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
        losing = (((memory.get("r8") or {}).get("rate") or {}).get(lane) or 0.0) >= LOSS_RATE_HOT      # round 8: our tower in this lane is losing hit points now
        small_answer = (rec is not None and under_fire(lane) and now_t - rec["t"] >= R17_SMALL_ANSWER_S
                        and float(rec.get("cost") or 0.0) < R17_SMALL_ANSWER_FRAC * group_value(watch, cards))
        rec_wait = rec is not None and answer_blocks(rec, watch, now_t) and not losing and not small_answer
        if rec_wait and not (R18_ARROWS and any(c in avail for c in SPELLS) and not any(is_spell_card(c) for c in rec["cards"])):
            waiting.append(f"{lane} lane: {'+'.join(rec['cards'])} was played {now_t - rec['t']:.1f} s ago against this group; waiting "
                           f"{DEFENSE_WAIT_S:.1f} s for it to engage before adding more")
            return
        # Arrows / Fireball on a clump as soon as it is in range of the bridge, before it reaches the tower, aimed at where
        # the units WILL be when the spell lands, centred so the most units are inside the radius
        last_ar = memory.get("last_arrows")          # (t, x, y): the stuck arrows of our own spell look like an enemy clump
        arrows_echo = (last_ar is not None and 0 <= now_t - last_ar[0] <= ARROWS_ECHO_S
                       and abs(kx - last_ar[1]) <= ARROWS_ECHO_PX and abs(ky - last_ar[2]) <= ARROWS_ECHO_PX)
        lead0 = min(MAX_LEAD_S, max(0.0, float(state.get("age_s") or 0.0)) + float(state.get("drag_s", DRAG_LATENCY_S)))
        if R19_BUILDINGS:
            # round 19: a building-targeting win condition in this lane and a building in hand: the building first (before a spell on its escort,
            # before the troop rules), or wait for its elixir while it still pulls
            r19 = r19_building_answer(watch, lane, slots, used, left["e"], lead0, towers, now_t, under_fire(lane))
            if r19 is not None:
                if r19["act"] == "play":
                    add(r19["slot"], lane, r19["why"], y=r19["y"], x=r19["x"])
                    plan[-1]["rule"] = "r19_building"
                    memory.pop("r19_save", None)
                    return
                if r19["act"] == "save":
                    memory["r19_save"] = {"t": now_t, "match": state.get("match"), "lane": lane, "card": r19["card"], "cost": r19["cost"], "why": r19["why"]}
                    waiting.append(r19["why"])
                    return
                if r19["act"] == "early":
                    bl = sorted((s_ for s_ in slots if s_["ready"] and s_["name"] and s_["cost"] is not None and r19_building_ok(s_["name"], r19["wc"])),
                                key=lambda s_: (-r19_score(s_["name"], r19["wc"]), s_["cost"]))
                    if bl and bl[0]["cost"] <= left["e"] + R19_SAVE_MAX_DEFICIT:
                        memory["r19_save"] = {"t": now_t, "match": state.get("match"), "lane": lane, "card": bl[0]["name"], "cost": bl[0]["cost"],
                                              "why": r19["why"] + f"; {bl[0]['name']} ({bl[0]['cost']:g}) is kept for it"}
                        if not any(u["y"] >= MY_TOWER_Y - TOWER_URGENT_TILES * TILE_PX * 0.5 for u in watch if u is not r19_wc_unit(watch)):
                            # nothing else of this lane is near the tower: no troop goes at the win condition before the building can pull it
                            # (Knight / Mini P.E.K.K.A at a Golem / Ram Rider / Elixir Golem on the far bank, battery 'bwc')
                            waiting.append(memory["r19_save"]["why"])
                            return
                if r19["act"] == "late":
                    avail = {k: v for k, v in avail.items() if not (r19_building_ok(k, r19["wc"]) and float(_r19_facts(k).get("dmg") or 0) <= 0)}
        best_sp = None
        wt_hp = towers.get("your_left") if lane == "left" else towers.get("your_right")
        for sp_name in SPELLS:
            if sp_name not in avail:
                continue
            pl = plan_spell(sp_name, spell_pool(watch, enemies, sp_name), cards, lead0)
            if pl is None:
                continue
            if sp_name == "Arrows":
                if R18_ARROWS:
                    # round 18: units per CARD (a lone Minion Horde / Skeleton Army badge is 6 / 15 units, not one); counted that way a 2-elixir
                    # Goblins / Spear Goblins card reaches 3 units, so the trade must not lose more than half an elixir unless the tower is hurt
                    # (the round-17 badge gate still passes on its own; the per-card count only ADDS casts that do not lose the trade)
                    ek = pl.get("eff_killed", pl["killed"])
                    badge_ok = clump_n >= 3 and pl["killed"] >= 3 and (w_dom is None or is_swarm_type(w_dom) or pl["killed"] >= 4)
                    card_ok = (ek >= 3 and (w_dom is None or is_swarm_type(w_dom) or pl.get("swarm") or ek >= 4)
                               and (pl["value"] >= pl["cost"] - 0.5 or (wt_hp is not None and wt_hp <= 0.4)))
                    ok = ((badge_ok or card_ok)
                          and not (arrows_echo and abs(pl["now_x"] - last_ar[1]) <= ARROWS_ECHO_PX
                                   and abs(pl["now_y"] - last_ar[2]) <= ARROWS_ECHO_PX))
                else:
                    ok = (clump_n >= 3 and pl["killed"] >= 3 and (w_dom is None or is_swarm_type(w_dom) or pl["killed"] >= 4)
                          and not (arrows_echo and abs(pl["now_x"] - last_ar[1]) <= ARROWS_ECHO_PX
                                   and abs(pl["now_y"] - last_ar[2]) <= ARROWS_ECHO_PX))
                # round 3: a 3 elixir spell on 1-2 elixir of Skeletons is a losing trade (the logs: 72 % of our elixir went on such answers);
                # with a healthy tower in that lane (known) it needs to win the trade, with a hurt or unknown tower it keeps the old rule
                # round 5 (R10): the trade must be won whenever the (known) tower is not in trouble (12 of 12 Arrows in the losses were
                # 1-2 units: 3 elixir for 1-2); a hurt tower (< 0.4) keeps the old rule
                if ok and wt_hp is not None and wt_hp > 0.4 and pl["value"] < pl["cost"] - 0.5:
                    ok = False
                # round 13: in double elixir the Arrows are kept for the big swarm pushes (231530_m2 119.6 s Arrows on 3 units, then 11-18 units in the
                # right lane at 130-174 s met by single-target cards); a 3-unit clump gets a cheap troop while the lane tower is healthy
                if (ok and now_t >= DOUBLE_ELIXIR_S and (pl.get("eff_killed", pl["killed"]) if R18_ARROWS else pl["killed"]) < R13_DE_ARROWS_MIN
                        and wt_hp is not None and wt_hp >= R13_SOAK_FLOOR
                        and not any(u["y"] >= MY_TOWER_Y - 60 for u in watch)):
                    ok = False
                # 2026-12-08 (data/strategy/spell_value.json, 1,400 archived Arrows: 40 % landed on an empty radius, 4 % removed their cost):
                # count what will be in the radius at the predicted landing, not at the press (cardlogic.CL_IX_ARROWS, off by default)
                if ok and cl is not None and getattr(cl, "CL_IX_ARROWS", False):
                    try:
                        ok, _why = cl.arrows_ok(enemies, pl["x"], pl["y"], lead_s=pl.get("lead_s"), predict=predict_ground, kb=kb)
                    except Exception:       # noqa: BLE001  the gate never breaks a defence
                        pass
            else:   # Fireball: positive elixir trade by the cardstats table; a lone unit only when it is worth a lot more than the spell
                need = pl["cost"] + (1.0 if pl["n"] == 1 else 0.0)
                ok = pl["value"] >= need and can_spend_extra(pl["cost"], first=not plan)
            pos_swarm = R18_ARROWS and pl.get("swarm") and pl["value"] >= pl["cost"]     # round 18: a winning trade on a swarm card is itself the defence
            if (ok and left["e"] - pl["cost"] < r1_reserve and not pos_swarm
                    and not any(u["y"] >= MY_TOWER_Y - TOWER_URGENT_TILES * TILE_PX for u in watch)):
                ok = False                                  # R1: a spell below the reserve only when the group is already at the tower
            if ok and rec_wait and not (pl["value"] >= pl["cost"] and (pl.get("swarm") or pl.get("eff_killed", 0) >= 4)):
                ok = False                                  # round 18: past a pending troop answer only a winning swarm spell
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
        if rec_wait:
            waiting.append(f"{lane} lane: {'+'.join(rec['cards'])} was played {now_t - rec['t']:.1f} s ago against this group; waiting "
                           f"{DEFENSE_WAIT_S:.1f} s for it to engage before adding more")
            return
        cl_grp = None
        if foreign_hand or (cl is not None and w_dom is not None and w_dom not in cards):
            cl_grp = cl.analyse_group(watch, group_value(watch, cards), tank_of(watch), clump_n, kb)
        if foreign_hand:
            # round 6: spells the old rules do not know (Zap, Log, Poison, Rocket, Lightning, Freeze, Tornado ...): cardlogic's aimed, value-checked defence spell
            spc = cl.defence_spell({k: v for k, v in avail.items() if k not in SPELLS}, watch, lead0, predict_ground, kb, MY_TOWER_Y, g=cl_grp, hand=hand_names,
                                   elixir=left["e"])
            if spc is not None and not any(u.get("type") for u in watch):
                spc = None      # 2026-12-06 (110059_m1: five Zaps on "type unknown" units, 10 elixir): a spell needs at least one named unit in the group
            if spc is not None:
                at_tower = any(u["y"] >= MY_TOWER_Y - TOWER_URGENT_TILES * TILE_PX for u in watch)
                cst = avail[spc["card"]]["cost"]
                if (at_tower or left["e"] - cst >= r1_reserve) and can_spend_extra(cst, first=not plan):
                    add(avail[spc["card"]], lane, f"{len(watch)} enemy units ({w_dom or 'type unknown'}) in the {lane} lane: {spc['card']} aimed at "
                        f"({spc['x']:.0f}, {spc['y']:.0f}); cardlogic: {spc['why']}", y=spc["y"], x=spc["x"])
                    plan[-1]["rule"] = "cardlogic_defence_spell"
                    if "now_x" in spc:
                        plan[-1]["aim"] = {k: spc[k] for k in ("x", "y", "now_x", "now_y", "lead_s", "n", "killed", "value") if k in spc}
                    return
        if w_dom == "Wall Breakers":
            # rule 16: answer them early (before the bridge); cheap / ranged cards in the middle, so a split pair is covered
            cand = next((c for c in WALL_BREAKER_ANSWERS if c in avail), None)
            if cand:
                px, py, note = place_card(cand, w_dom, lane, CENTER_X, KITE_Y)
                add(avail[cand], lane, f"Wall Breakers heading down the {lane} lane: {cand} in the middle ({px}, {py}) covers a "
                    f"split pair (research round 2 rule 16: BrainDead, Hypo){note}", y=py, x=px)
                return
        group = [u for u in watch if u["y"] >= THREAT_Y]
        if not group:
            tower_wait.pop(lane, None)
            return                              # still on their side of the bridge: keep watching
        n = len(group)
        types = Counter(u.get("type") for u in group if u.get("type"))
        dominant = types.most_common(1)[0][0] if types else None
        swarm_like = is_swarm_type(dominant) or clump_n >= 3 or (dominant is None and n >= 2 and not r11_two_cards(group))
        tower_hp = (towers.get("your_left") if lane == "left" else towers.get("your_right"))
        tk = tank_of(group)
        if tk is not None:
            # round 3: answer the tank by its hit points, not the swarm around it (a Giant with Skeletons was "swarm-like" and got a Knight)
            dominant, swarm_like = tk["type"], False
            if all(u["y"] < TANK_TRIGGER_Y for u in group):
                waiting.append(f"{lane} lane: {dominant} has not reached the river yet; the defender meets it inside the towers' range")
                return
        # round 13 (recorder cycle 2: '4 x Mini P.E.K.K.A' was one Mini P.E.K.K.A + Goblins / untyped units named after the tank): label by composition
        _cmp = Counter(u.get("type") or "untyped" for u in group)
        glabel = ", ".join(f"{c} {t}" for t, c in sorted(_cmp.items(), key=lambda kv: (kv[0] != dominant, -kv[1], kv[0])))
        if n == 1 and dominant in TOWER_HANDLES and tower_hp is not None and tower_hp >= HOLD_TOWER_HP:
            return                              # conservative: one small unit and a healthy tower, save the elixir
        g_value = group_value(group, cards)
        deck_known = r5_deck_known(r5)
        if all(u.get("type") == "Tombstone" for u in group):
            waiting.append(f"{lane} lane: only a building (R5: the Tombstone's skeletons are the tower's job)")
            return
        if tk is None and tower_hp is not None and tower_hp > TOWER_LEAVE_HP and elixir < 9.3:   # R1 (round 5): the tower holds above 50 %, was 75 %
            value = group_value(group, cards)
            if value <= TOWER_TANK_VALUE and not losing and not under_fire(lane) and not any(u.get("type") in BIG_HITTERS | PULL_TYPES | RAM_TYPES for u in group):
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
            px, py, note = place_card("Goblin Cage", "Hog Rider", lane, px, py)
            add(avail["Goblin Cage"], lane, f"Hog Rider in the {lane} lane: Goblin Cage in line with the {lane} tower, four tiles from "
                f"the river ({px}, {py}), not the centre (research round 2 rule 9: Hypo, BrainDead){note}", y=py, x=px)
            return
        if dominant in PULL_TYPES or dominant in LOCK_TANKS:
            # round 8 (live screenshot, Giant on our tower at 800 hp, Cage beside the tower, Skeletons dropped on it): a building pulls a Giant / Hog only BEFORE it has
            # locked onto the tower, so the Cage goes down at the 4-3 tile while the tank is still above the pull row (it is built 1 s later, the walk from the river
            # takes ~12 s for a Giant); once it is at / past the pull row the Cage is useless and cheap swarms (Skeletons, Ice Spirit ...) neither pull nor hurt it:
            # the answer is damage on the tank (Mini P.E.K.K.A at its feet, ranged behind the tower)
            tku = max((u for u in group if u.get("type") == dominant), key=lambda u: u["y"], default=None)
            locked = tku is not None and tku["y"] >= R8_LOCK_Y
            if R18_KITE and tku is not None and not locked:
                # round 18: lead the tank by its speed and the drag / landing time (a Hog Rider covers 2 tiles per second)
                locked = kite_point(tku, lane, lead0, towers, building=True) is None
            if locked and "Goblin Cage" in avail:
                avail = {k: v for k, v in avail.items() if k != "Goblin Cage"}
            if dominant in LOCK_TANKS or locked:
                avail = {k: v for k, v in avail.items() if k not in NO_DAMAGE_VS_TANK}
        if dominant in PULL_TYPES and "Goblin Cage" in avail:
            # a building four tiles from the river, centred: the attacker walks into the range of both princess towers
            # (Pixen Lab #2); it also saves Mini P.E.K.K.A for the counter-push
            px, py, note = place_card("Goblin Cage", dominant, lane, CENTER_X, KITE_Y)      # Giant: the 4-3 plant (7,20) / (10,20)
            tku = max((u for u in group if u.get("type") == dominant), key=lambda u: u["y"], default=None)
            if R18_KITE and tku is not None and kite_judge(tku, lane, (px, py), lead0 + R18_KITE_LAND_S, towers)["late"]:
                kp = kite_point(tku, lane, lead0, towers, building=True)        # round 18: the 4-3 tile no longer pulls from where it will be
                if kp is not None:
                    px, py, note = kp["x"], kp["y"], f" [round 18 pull tile ({kp['col']:g},{kp['row']:g}): predicted at {kp['pred']}, {kp['margin']:.1f} tiles nearer than the tower]"
            add(avail["Goblin Cage"], lane, f"{dominant} in the {lane} lane: Goblin Cage at ({px}, {py}) pulls it "
                f"through both princess towers (Pixen Lab, Feb 2026 placement #2){note}", y=py, x=px)
            return
        spell_risk = bool(spell_may_be_in_hand(opp))
        if dominant in RAM_TYPES:
            # rule 10: Mini P.E.K.K.A (or Knight) walks in; no building or Skeleton pull (Hypo x2, Pixen comment). Placed in the
            # lane next to the princess tower so it meets the ram / the Royal Giant as it comes into range
            avail = {k: v for k, v in avail.items() if k not in NO_PULL_CARDS}
            cand = next((c for c in RAM_ANSWERS if c in avail), None)
            if cand:
                px, py = _lane_pt(lane, _tiles.KEY_PLACEMENTS["front_of_left_princess"]["row"])
                px, py, note = place_card(cand, dominant, lane, px, py)
                spent_defending["n"] += avail[cand]["cost"]
                add(avail[cand], lane, f"{dominant} in the {lane} lane: {cand} walks in beside the tower, no pull "
                    f"(research round 2 rule 10: Hypo, Pixen Lab comment){note}", y=py, x=px)
                return
        if (dominant == "Mini P.E.K.K.A" and "Goblin Cage" in avail
                and now_t - r5["hand_since"].get("Goblin Cage", now_t) >= DEAD_SLOT_S):
            # R7: the Cage has sat unplayed for 45 s and this deck's Mini P.E.K.K.A is the other card it can pull: the 4-3 plant in the middle
            px, py, note = place_card("Goblin Cage", "Giant", lane, CENTER_X, KITE_Y)
            mpu = max((u for u in group if u.get("type") == dominant), key=lambda u: u["y"], default=None)
            kp = kite_point(mpu, lane, lead0, towers) if (R18_KITE and mpu is not None) else None
            if kp is not None:
                px, py, note = kp["x"], kp["y"], f" [round 18 pull tile ({kp['col']:g},{kp['row']:g}), {kp['margin']:.1f} tiles nearer than the tower]"
            add(avail["Goblin Cage"], lane, f"Mini P.E.K.K.A in the {lane} lane: R7 dead-slot Goblin Cage (unplayed {now_t - r5['hand_since']['Goblin Cage']:.0f} s) "
                f"at ({px}, {py}) pulls it through both princess towers{note}", y=py, x=px)
            return
        if dominant == "Mega Knight" and "Goblin Cage" in avail:
            # rule 9 (Sleepy): opposite lane, two tiles from the river, so the Mega Knight jumps away from our tower
            opp_lane = other(lane)
            px, py = _lane_pt(opp_lane, MK_CAGE_ROW)
            px, py, note = place_card("Goblin Cage", dominant, lane, px, py)
            add(avail["Goblin Cage"], opp_lane, f"Mega Knight in the {lane} lane: Goblin Cage in the {opp_lane} lane two tiles from the "
                f"river pulls it away (research round 2 rule 9, Sleepy){note}", y=py, x=px)
            return
        if dominant in CART_CLASS and "Skeletons" in avail and not spell_risk:
            k = _tiles.KEY_PLACEMENTS["skeleton_pull_" + lane]
            px, py, note = place_card("Skeletons", dominant, lane, k["x"], k["y"])
            add(avail["Skeletons"], lane, f"{dominant} in the {lane} lane: Skeletons at the pull tile ({px}, {py}) drag it off "
                f"its path (tiles.KEY_PLACEMENTS skeleton_pull_{lane}; cart-class pull, placement is an interpretation){note}",
                y=py, x=px)
            return
        if dominant in SKELETON_TARGETS and dominant not in KITE_TYPES and n <= 2 and "Skeletons" in avail and not spell_risk:
            k = _tiles.KEY_PLACEMENTS["skeleton_pull_" + lane]
            known = "their small spells are out of hand" if spell_may_be_in_hand(opp) is False else "no cycle data on their small spells"
            px, py, note = place_card("Skeletons", dominant, lane, k["x"], k["y"])
            add(avail["Skeletons"], lane, f"{dominant} in the {lane} lane: Skeletons first, 1 elixir against a 2-4 elixir card "
                f"(research round 2 rule 4: ARCTO, Hypo, BrainDead; {known}){note}", y=py, x=px)
            return
        if spell_risk and dominant in SKELETON_TARGETS:
            avail = {k: v for k, v in avail.items() if k != "Skeletons"}   # rule 4: no Skeletons into a spell that has cycled back
        if dominant in KITE_TYPES and n <= 2:
            for cand in KITERS:
                if cand == "Skeletons" and spell_risk:
                    continue                      # rule 4: a spell seen and cycled back would kill the decoy for nothing
                if cand in avail:
                    kt = max((u for u in group if u.get("type") == dominant), key=lambda u: u["y"], default=None)
                    if R18_KITE and kt is not None:
                        # round 18: the tile from the attacker's predicted position (lane, speed, sight, the towers that will cover it); none = too late
                        # for a decoy, the damage answers below take over
                        kp = kite_point(kt, lane, lead0, towers)
                        if kp is None:
                            break
                        add(avail[cand], lane, f"{dominant} in the {lane} lane: {cand} as a decoy at ({kp['x']:.0f}, {kp['y']:.0f}) tile ({kp['col']:g},{kp['row']:g}): "
                            f"it will be at {kp['pred']} when the decoy lands, {kp['margin']:.1f} tiles nearer than the tower, {kp['cover']} princess tower(s) "
                            f"cover the tile (round 18 kite)", y=kp["y"], x=kp["x"])
                        plan[-1]["rule"] = "r18_kite"
                        break
                    if kt is not None and R8_DECOY_LATE_Y <= kt["y"] <= MY_TOWER_Y - 45:
                        # round 8 (211008 m1: Mini P.E.K.K.A first seen 63 px past the river, decoy at the centre tile 107 px away was never its nearest target):
                        # a melee unit attacks the NEAREST target, so a late decoy goes between it and the tower, one row in front of it
                        px, py = kt["x"], min(MY_TOWER_Y - 20, kt["y"] + 1.2 * TILE_PX)
                        px, py = (cl.safe_target(cand, px, py, kb) if cl is not None else (px, py))
                        add(avail[cand], lane, f"{dominant} in the {lane} lane is already at y={kt['y']:.0f} (past the centre pull row): {cand} directly in front of it "
                            f"({px:.0f}, {py:.0f}) so it is its nearest target (round 8 late decoy)", y=py, x=px)
                        break
                    px, py, note = place_card(cand, dominant, lane, CENTER_X, KITE_Y)
                    add(avail[cand], lane, f"{dominant} in the {lane} lane: put {cand} in the middle ({px}, {py}) so it turns "
                        f"toward the centre and both princess towers shoot it (Pixen Lab, Feb 2026 placement #1){note}",
                        y=py, x=px)
                    break
            if plan and plan[-1]["why"].startswith(dominant):
                return
        avail_all = avail
        if foreign_hand:
            avail = {k: v for k, v in avail.items() if k in cl.LEGACY_CARDS}    # the old pick only chooses among the cards its rules know
        slow_hitters = ("Mini P.E.K.K.A",) if swarm_like else ()
        if deck_known and dominant in DECK_PREFS and tk is None:
            # R5: the opponent plays one known 8-card deck: the listed answer for that card, cheapest sensible first
            for cand in DECK_PREFS[dominant]:
                if (cand in avail and can_hit(cand, dominant) is not False
                        and not (card_role(cand) == "surround_melee" and n < VALKYRIE_SWARM_MIN)):
                    pick = (cand, f"{glabel} in the {lane} lane; R5 known opponent deck: {cand} is the planned answer to {dominant}")
                    break
        if pick is None and dominant and not swarm_like:
            fk = fastest_killer(dominant, avail)
            if fk is not None:
                pick = (fk[0], f"{glabel} in the {lane} lane; {fk[0]} kills it fastest in the stats ({fk[1]:.0f} s, 2023 data, "
                               f"our card levels, enemy level assumed)")
        if pick is None and dominant and dominant in cards:
            for cand in sorted((c for c in cards[dominant]["answered_by"]
                                if c in avail and c not in slow_hitters and c not in SPELLS   # spells are decided by plan_spell above, never as a fallback
                                and not (card_role(c) == "surround_melee" and n < VALKYRIE_SWARM_MIN and tk is None)),   # no 4 elixir surround for one or two units
                               key=lambda c: avail[c]["cost"]):
                pick = (cand, f"{glabel} in the {lane} lane; {cand} is a listed answer to {dominant}")
                break
        if pick is None:
            # Mini P.E.K.K.A is kept for a typed tank; an unknown single unit gets the cheaper card first (Innvader 1:01: save the counter)
            order = (SWARM_ANSWERS_BIG if (swarm_like and n >= VALKYRIE_SWARM_MIN) else SWARM_ANSWERS) if swarm_like else SINGLE_ANSWERS
            for cand in order:
                if cand in avail and can_hit(cand, dominant) is not False:
                    pick = (cand, f"{n} enemy unit(s) in the {lane} lane; {cand} is the cheapest sensible answer in hand "
                                  f"(enemy type {'unknown' if not dominant else dominant + ', no listed answer in hand'}"
                                  f"{'; swarm-like, so not Mini P.E.K.K.A (slow hit)' if swarm_like else ''})")
                    break
            if pick is None:
                # round 4: a card this advisor has no explicit rule for (a swapped deck) still answers by ROLE: the cheapest troop that can hit it
                fb = sorted((c for c in avail.values() if card_role(c["name"]) in GENERIC_DEFENDER_ROLES and can_hit(c["name"], dominant) is not False
                             and not (swarm_like and c["name"] == "Mini P.E.K.K.A")), key=lambda c: c["cost"])
                if fb:
                    pick = (fb[0]["name"], f"{n} enemy unit(s) in the {lane} lane; {fb[0]['name']} ({card_role(fb[0]['name'])}) is the cheapest "
                                           f"troop in hand that can hit it (no explicit rule for this card)")
        avail = avail_all
        # round 6: cardlogic ranks EVERY affordable card against what the group is (air / ground / swarm / tank / ranged / building-targeter) from the data
        # (hard and soft counters, how_to_defend_it, targets, cost against the group's value, TTK). Its best card replaces the old pick when the old pick
        # is not an answer by the data, or when it scores CL_OVERRIDE_MARGIN better. A hand of the original twelve cards against an enemy the old
        # tables know never reaches this code.
        cl_on = cl is not None and (foreign_hand or (dominant is not None and dominant not in cards))
        cl_ranked: list = []
        cl_place = None
        if cl_on:
            grp = cl.analyse_group(group, g_value, tk, clump_n, kb)
            cl_ranked = cl.rank_defenders(avail, grp, lane, deck_model, kb)
            top = cl_ranked[0] if cl_ranked else None
            if top is not None and cl_sensible(top):
                leg = next((c for c in cl_ranked if pick and c.card == pick[0]), None)
                if pick is None or leg is None or (top.card != pick[0] and top.score >= leg.score + cl.CL_OVERRIDE_MARGIN):
                    pick = (top.card, f"{glabel} in the {lane} lane; cardlogic ({top.prof.role}, cost {top.prof.cost:g}, "
                                      f"data {top.prof.source}/{top.prof.confidence}): {top.reason()}")
                    cl_place = top if top.card not in cl.LEGACY_CARDS else None
        if pick and tk is None:
            # R13: never pay more than the enemy group's elixir value + COST_SLACK: a cheaper listed/sensible card, else the tower
            if avail[pick[0]]["cost"] > g_value + COST_SLACK:
                cheaper = None
                if cl_on and cl_ranked:
                    cc = next((c for c in cl_ranked if c.prof.cost <= g_value + COST_SLACK and cl_sensible(c)), None)
                    if cc is not None:
                        cheaper = avail[cc.card]
                        cl_place = cc if cc.card not in cl.LEGACY_CARDS else None
                else:
                    cheaper = next((c for c in sorted(avail.values(), key=lambda c: c["cost"])
                                    if c["cost"] <= g_value + COST_SLACK and card_role(c["name"]) in GENERIC_DEFENDER_ROLES + ("swarm",)
                                    and can_hit(c["name"], dominant) is not False
                                    and not (swarm_like and c["name"] == "Mini P.E.K.K.A")), None)
                if cheaper is not None:
                    pick = (cheaper["name"], f"{n} enemy unit(s) in the {lane} lane worth {g_value:.1f} elixir; R13 {cheaper['name']} "
                                             f"(cost {cheaper['cost']}) instead of {pick[0]}: never pay more than their cost + {COST_SLACK:.0f}")
                elif tower_hp is not None and tower_hp >= TOWER_LEAVE_HP and not under_fire(lane):
                    waiting.append(f"{lane} lane: R13 no card costs at most {g_value + COST_SLACK:.1f} elixir (the group is worth {g_value:.1f}): the tower answers")
                    return
        r18_place = None
        if pick and R18_TRADE:
            # round 18: the duel from the card data at the levels in play; a defender that dies before destroying ~its cost (Musketeer vs Mini P.E.K.K.A,
            # 150658_m1 35.9 s) gives way to the best trade in hand, a ranged card with no better partner goes behind the tower
            att = r18_engaged(pick[0], group)
            if att is not None and pick[0] in avail:
                alt = r18_trade_pick(pick[0], avail, att, lane, towers, kb, swarm_like, None if tk is not None else g_value + COST_SLACK)
                if alt is not None:
                    c_alt, e_alt, r18_place = alt
                    e_old = trade_eval(pick[0], att["type"])
                    if c_alt != pick[0]:
                        pick = (c_alt, f"{glabel} in the {lane} lane; round 18 trade: {c_alt} (duel vs {att['type']}: destroys {e_alt['frac']:.0%}, "
                                       f"{'survives' if e_alt['survives'] else 'dies'}, trade {e_alt['trade']:+.1f}) instead of {pick[0]}"
                                       f"{' (it dies first: ' + format(e_old['value'], '.1f') + ' elixir destroyed for ' + format(avail[pick[0]]['cost'], 'g') + ')' if e_old and e_old['bad'] else ''}")
                        cl_place = None
                    else:
                        pick = (pick[0], pick[1] + f"; round 18: behind the tower (a {att['type']} kills it first in the open; the tower is then its nearest target)")
        if pick:
            near_tw = any(u["y"] >= MY_TOWER_Y - TOWER_URGENT_TILES * TILE_PX for u in group)
            urgent = tk is not None or under_fire(lane) or (near_tw and (g_value > TOWER_LEAVE_VALUE or tower_hp is None or tower_hp < TOWER_LEAVE_HP))
            urgent = urgent or (R1_NO_WAIT and any(u.get("type") in R1_NO_WAIT_TYPES and (u.get("type"), pick[0]) not in R1_NO_WAIT_BAD
                                                   for u in group))
            if not urgent and left["e"] - avail[pick[0]]["cost"] < r1_reserve:
                waiting.append(f"{lane} lane: R1 {pick[0]} would leave {left['e'] - avail[pick[0]]['cost']:.1f} elixir (reserve {r1_reserve:.0f}) and the "
                               f"group is not at the tower yet: hold")
                return
        if pick:
            card, why = pick
            spent_defending["n"] += avail[card]["cost"]
            front = r12_late_front(card, group, n, kb)
            r18_att = r18_primary_attacker(group) if (R18_KITE or r18_place) else None
            r18_kp = None
            if (r18_att is not None and n <= 2 and card not in RANGED and card_role(card) != "surround_melee" and r18_place in (None, "kite", "front")
                    and not (_r18_stats(r18_att.get("type"), False) or {}).get("bld_only") and not att_is_ranged(r18_att.get("type"))):
                r18_kp = kite_point(r18_att, lane, lead0, towers, building=bool((_r18_stats(card, True) or {}).get("building")))
            if r18_place == "shield":
                px, py = shield_xy(lane)
                add(avail[card], lane, why, y=py, x=px)
                plan[-1]["rule"] = "r18_shield"
            elif r18_kp is not None:
                # round 18: a melee / decoy answer to one troop-targeting attacker goes where it pulls it from its predicted position (not the fixed
                # middle tile, which was late in 70 % of the live kites)
                add(avail[card], lane, why + f"; round 18 pull tile ({r18_kp['col']:g},{r18_kp['row']:g}) ({r18_kp['x']:.0f}, {r18_kp['y']:.0f}): "
                    f"{r18_kp['margin']:.1f} tiles nearer than the tower when it lands, {r18_kp['cover']} tower(s) cover it", y=r18_kp["y"], x=r18_kp["x"])
                plan[-1]["rule"] = "r18_kite"
            elif r18_att is not None and n <= 2 and r18_place in ("kite", "front") and card not in RANGED:
                # too late to pull: in front of the attacker, between it and the tower
                gx, gy = r18_att["x"], min(MY_TOWER_Y - 20, r18_att["y"] + 1.2 * TILE_PX)
                gx, gy = (cl.safe_target(card, gx, gy, kb) if cl is not None else (gx, gy))
                add(avail[card], lane, why + f"; too late to pull it: directly in front of it ({gx:.0f}, {gy:.0f})", y=gy, x=gx)
                plan[-1]["rule"] = "r18_front"
            elif front is not None and dominant is not None:
                # round 12: a NAMED attacker (fastest killer / R5 deck answer / listed answer) already past the pull row: the middle tile and
                # cardlogic's tile no longer pull it (220241_m9 63.9 s Knight vs Giant at (147, 446) sent to the middle tile (230, 476); 230241_m2
                # 40.7 s Knight vs Giant at (402, 445)), so the melee answer goes in front of / beside it like the round 10 / 11 untyped case
                px, py, note = front
                add(avail[card], lane, why + note, y=py, x=px)
                plan[-1]["rule"] = "r12_late_front"
            elif cl_place is not None and cl_place.card == card:
                x0, y0 = cl.tile_xy(cl_place.col, cl_place.row)
                px, py, note = place_card(card, dominant, lane, x0, y0)
                add(avail[card], lane, why + f"; tile: {cl_place.tile_src}" + note, y=py, x=px)
                plan[-1]["rule"] = "cardlogic_defence"
            elif card in RANGED:
                px, py, note = place_card(card, dominant, lane, LANE_X[lane], RANGED_Y)
                add(avail[card], lane, why + note, y=py, x=px)
            elif card_role(card) == "surround_melee":
                # a surround (splash) melee card waits NEAR the tower so the swarm walks into it under tower fire (round 4, deck research: Valkyrie)
                kp = _tiles.KEY_PLACEMENTS["front_of_" + lane + "_princess"]
                px, py, note = place_card(card, dominant, lane, kp["x"], kp["y"])
                add(avail[card], lane, why + "; kept next to the tower: it surrounds what reaches it" + note, y=py, x=px)
            else:
                # melee answers go low and toward the middle so BOTH princess towers engage the attacker
                # (Pixen Lab #1-#2, Not Satoshi 4:05, Vlakx 2026)
                mid_x = LANE_X[lane] + 0.5 * (CENTER_X - LANE_X[lane])
                deep = max(group, key=lambda u: u["y"])
                if n <= 2 and dominant is None and R8_DECOY_LATE_Y <= deep["y"] <= MY_TOWER_Y - 45:   # round 11: also two untyped units
                    # round 10: a lone untyped attacker already past the pull row (224313_m1 77 s: at (143, 427-456)); the middle tile (230, 476) is
                    # ~4 tiles from it and it reaches the tower in ~3 s at 1 tile/s: the melee answer goes one row in front of it, between it and the tower
                    px, py = deep["x"], min(MY_TOWER_Y - 20, deep["y"] + 1.2 * TILE_PX)
                    px, py = (cl.safe_target(card, px, py, kb) if cl is not None else (px, py))
                    add(avail[card], lane, why + f"; already at y={deep['y']:.0f}: placed directly in front of it ({px:.0f}, {py:.0f})", y=py, x=px)
                else:
                    px, py, note = place_card(card, dominant, lane, mid_x, KITE_Y)
                    add(avail[card], lane, why + "; placed toward the middle so both towers shoot" + note, y=py, x=px)
            answer_x = plan[-1]["to_ref"][0]
            # ranged support behind a melee answer
            # rule 15 (don't panic and over-defend): add support only against a big unit or a group
            weakened = all(u.get("hp", 1.0) <= 0.5 for u in group)       # the first card may already be enough (rule 15)
            ranged_card = card in RANGED or (cl_place is not None and "ranged_dps" in cl_place.prof.roles)
            if (not ranged_card and len(plan) < MAX_PLAN and (dominant in ("Giant", "Mini P.E.K.K.A") or n >= (5 if swarm_like else 3))
                    and not weakened):
                st_tiles = stagger_tiles(opp)
                escorts = sum(1 for u in group if u is not tk and (u.get("type") in SWARM_TYPES or not u.get("type")))
                order = (("Valkyrie",) + SUPPORT_ORDER) if (tk is not None and escorts >= ESCORT_MIN and card != "Valkyrie") else SUPPORT_ORDER
                if cl_on and foreign_hand:
                    order = order + tuple(c for c in cl.support_order(available(), dominant, kb, exclude=(card,), offence=False) if c not in order)   # round 6: any ranged / splash card (defence: attack roles not applied)
                for sup in order:
                    if (sup in available() and defence_budget_left(available()[sup]["cost"])
                            and can_spend_extra(available()[sup]["cost"]) and can_hit(sup, dominant) is not False):
                        spent_defending["n"] += available()[sup]["cost"]
                        sx = staggered_x(answer_x, lane, st_tiles)       # one enemy spell must not hit both (placements.json stagger_vs_*)
                        sy = SUPPORT_Y
                        if card_role(sup) == "surround_melee":
                            kp = _tiles.KEY_PLACEMENTS["front_of_" + lane + "_princess"]
                            sy = kp["y"]
                        add(available()[sup], lane, f"support behind {card} in the {lane} lane, {st_tiles:.1f} tiles apart"
                            f"{' (tank with escorts: a surround card next to the tower)' if card_role(sup) == 'surround_melee' else ''}",
                            y=sy, x=sx)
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

    if threats and not waiting and len(plan) == 0:
        # ---- 1z) round 7 safety net: the rules above found no answer (an unnamed hand, a card no rule fits, "nothing affordable" at 10 elixir).
        # An enemy at our tower, or the elixir at the cap, with a troop in hand is never a hold: the cheapest troop goes down in that lane.
        now_g = float(state.get("t") or 0)
        top_u = max(threats, key=lambda u: u["y"])
        g_lane = lane_of(top_u["x"])
        g_grp = [u for u in threats if lane_of(u["x"]) == g_lane]
        at_tower = any(u["y"] >= MY_TOWER_Y - GENERIC_TOWER_Y for u in g_grp)
        if not at_tower:
            # round 10: ranged attackers (Spear Goblins, Archers, Musketeer) hit the tower from y ~400, short of the y >= 435 line (220241 m4 47-56 s:
            # 'Goblins' standing at y 407 while the right tower fell 1890 -> 508): a lane tower that is losing hit points with an enemy past the river
            # counts as 'at the tower'
            g_rate = max(float(((memory.get("r8") or {}).get("rate") or {}).get(g_lane) or 0.0),
                         float((state.get("hp_loss_rate") or {}).get("your_" + g_lane) or 0.0))
            at_tower = g_rate >= R10_RANGED_RATE and any(u["y"] >= RIVER_Y for u in g_grp)
        g_twr = towers.get("your_left" if g_lane == "left" else "your_right")
        weak_tower = g_twr is None or g_twr < 0.7
        at_cap = float(elixir) >= GENERIC_CAP
        if at_cap or at_tower:
            pool_g = generic_pool(allow_named=foreign_hand and (at_cap or (at_tower and weak_tower)))     # a hand of the original cards keeps its round-5 rules (tests pin that)
            if any(u.get("type") in LOCK_TANKS for u in g_grp):
                pool_g = [c for c in pool_g if c["name"] not in NO_DAMAGE_VS_TANK and c["name"] != "Goblin Cage"]     # round 8: swarms / spirits / a late Cage do nothing to a locked tank
            _, gkx, gky = best_clump(g_grp)
            rec_g = recent_answer(g_lane, gkx, gky, now_g)
            if rec_g is not None and answer_blocks(rec_g, g_grp, now_g):
                waiting.append(f"{g_lane} lane: {'+'.join(str(c) for c in rec_g['cards'])} was played {now_g - rec_g['t']:.1f} s ago against this group; "
                               f"waiting {DEFENSE_WAIT_S:.1f} s for it to engage before adding more")
            else:
                gv = group_value(g_grp, cards)
                for c in pool_g:
                    if at_cap or weak_tower or c["gcost"] <= gv + GENERIC_COST_SLACK:
                        if at_tower:
                            gx = LANE_X[g_lane] + 0.3 * (CENTER_X - LANE_X[g_lane])
                            gy = MY_TOWER_Y + 30                    # behind / beside the tower: it is shot over, not in the attackers' face
                            where = "behind the tower"
                        else:
                            gx = gy = None
                            where = "in front of the tower, toward the middle"
                        label = c["name"] or f"unnamed card (cost {'read ' if c['cost'] is not None else 'assumed '}{c['gcost']:.0f})"
                        add_generic(c, g_lane, f"round 7 generic defence: {len(g_grp)} enemy unit(s) in the {g_lane} lane"
                                    f"{' at our tower' if at_tower else ''}, elixir {elixir}{' (at the cap)' if at_cap else ''}, tower "
                                    f"{'gone / unread' if g_twr is None else format(g_twr, '.0%')}; {label} as a generic troop {where}", x=gx, y=gy)
                        note_answer(g_lane, g_grp, plan[-1:])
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
    if _cycle is not None:
        # round 4: the reserve from clash_recorder/cycle.elixir_reserve (single elixir: the cheapest non-win-condition card in hand; double:
        # 1; 0 while the opponent is verified drained), never above the old 3 (4 when their counter is probably in hand)
        try:
            band = ((opp.get("elixir_low", 0.0), float(opp["elixir_est"]), opp.get("elixir_high", 10.0))
                    if opp.get("elixir_est") is not None and opponent_estimate_trusted(opp, now_t) else None)
            wc = next((n for n in hand_names if card_role(n) == "tank"), None)
            er_ = _cycle.elixir_reserve(elixir, hand_names, {n: (cards.get(n) or {}).get("cost", 3) for n in hand_names}, now_t,
                                        win_condition=wc, opp_band=band)
            reserve = min(DEFENSIVE_RESERVE, max(1.0 if not er_["punish"] else 0.0, er_["reserve"])) + (1.0 if cycle_risky else 0.0)
        except Exception:
            pass

    reserve = max(reserve, r1_reserve)                     # R1: never below 3 (4 while an enemy tank is out) for an optional play
    no_push = mode == "lead"                               # R14: ahead by a crown: defend only, cycle cheap, no push / pressure / Giant
    if mode == "chase":
        reserve = max(reserve, CHASE_BANK - 1.0)           # R14: banking for the final Giant + support: only answers spend

    # ---- 1b) round 3, rule 21 rebuilt on numbers: a spell at an enemy princess tower when the damage (30 % of the spell against a
    #          crown tower, tower_spell_damage) finishes it, or finishes it together with units already there, or chips it while
    #          the opponent is drained
    best_t = None
    ab_t = state.get("towers_abs") or state.get("tower_hp_abs") or {}
    src_t = state.get("towers_src") or {}
    for tl in ("left", "right"):
        bar = towers.get("enemy_" + tl)
        if bar is None or enemy_tower_destroyed(src_t.get("enemy_" + tl), bar, ab_t.get("enemy_" + tl)):
            continue
        hab = ab_t.get("enemy_" + tl)
        hab = float(hab) if isinstance(hab, (int, float)) and not isinstance(hab, bool) else None
        ch = tower_spell_choice(bar, available(), friendly_near_tower(friendly, tl), drained, elixir, reserve, hp_abs=hab, hp_max=enemy_princess_max(state))
        if ch is not None and (best_t is None or ch["rank"] < best_t[1]["rank"]):
            best_t = (tl, ch)
    if best_t is not None:
        tl, ch = best_t
        aim = aim_tower_spell(ch["card"], tl, enemies, min(MAX_LEAD_S, max(0.0, float(state.get("age_s") or 0.0)) + float(state.get("drag_s", DRAG_LATENCY_S))), cards)
        tx, ty = aim["x"], aim["y"]
        info_ = cl.tower_damage_info(ch["card"]) if cl is not None else None
        bonus_ = f", also {aim['n']} enemy unit(s) beside the tower" if aim["n"] else ""
        add(available()[ch["card"]], tl, f"enemy {tl} tower is at {towers['enemy_' + tl]:.0%} (about {ch['left']:.0f} hp): {ch['card']} does {ch['dmg']:.0f} "
            f"to a crown tower [{info_[1] if info_ else 'old dataset path'}], {ch['kind']}; aimed at ({tx:.0f}, {ty:.0f}){bonus_}", y=ty, x=tx)
        plan[-1]["aim"] = {"x": tx, "y": ty, "n": aim["n"], "value": aim["value"], "tower": list(aim["tower"])}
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

    # ---- 1b3) round 4: data/counterattacks.json. The highest-priority rule that fits the state decides: a hold / cycle rule (a veto) blocks
    #           every optional push below, a play rule is executed when its card is in hand and affordable and its lane resolves
    tr = memory.get("tank")
    if tr is not None and not (0 <= now_t - tr["t"] <= 30.0):
        memory.pop("tank", None)
        tr = None
    veto: dict | None = None
    fired: dict = memory.setdefault("rule_fired", {})
    if COUNTER_RULES:
        cst = counter_state(now_t=now_t, elixir=elixir, hand_names=hand_names, opp=opp, towers=towers, friendly=friendly,
                            enemies=enemies, memory=memory, tr=tr, kb=kb)
        el_, er_t = towers.get("enemy_left"), towers.get("enemy_right")
        siege_ = next((b for b in live_buildings(enemies) if b.get("type") in SIEGE_BUILDINGS and b["y"] < RIVER_Y), None)
        mk_ = next((u for u in enemies if u.get("type") == "Mega Knight" and not u.get("stale")), None)
        bl_ = {lane_of(b["x"]) for b in live_buildings(enemies)}
        surv_lane = None
        if cst["survivor"] is not None:
            surv_lane = lane_of(min((u for u in friendly if COUNTER_PUSH_ZONE[0] <= u.get("y", 0) <= COUNTER_PUSH_ZONE[1]
                                     and u.get("hp", 1.0) >= 0.3 and not (tr is not None and lane_of(u["x"]) == tr["lane"])),
                                    key=lambda u: u["y"])["x"])
        last_ans = max((a for a in (memory.get("answers") or []) if 0 <= now_t - a["t"] <= RULE_AFTER_DEFENCE_S), key=lambda a: a["t"], default=None)
        last_x_ = opp.get("last_deploy_x")

        def rule_lane(tok: str | None) -> str | None:
            if tok == "survivor":
                return surv_lane
            if tok == "opposite_of_opp_play":
                return other(lane_of(last_x_)) if last_x_ is not None else None
            if tok == "lane_where_counter_was_used":
                return lane_of(last_x_) if last_x_ is not None else None
            if tok == "defence":
                return last_ans["lane"] if last_ans else None
            if tok == "opposite_of_defence":
                return other(last_ans["lane"]) if last_ans else None
            if tok == "lower_enemy_tower":
                return None if el_ is None or er_t is None or abs(el_ - er_t) < 0.02 else ("left" if el_ < er_t else "right")
            if tok in ("other_than_last_push", "opposite_of_last_push", "opposite_of_push"):
                pl = memory.get("push_lane")
                return other(pl) if pl in ("left", "right") else None
            if tok in ("same_as_tank",):
                return tr["lane"] if tr else None
            return None

        def rule_xy(step: dict, lane_: str, card_: str) -> tuple[float, float] | None:
            place = step.get("place")
            n_ = float(step.get("tiles_below_river", 1.0))
            if place == "bridge":
                return LANE_X[lane_], round(_tiles.tile_to_ref(0, 16 + n_)[1], 1)
            if place == "back":
                return LANE_X[lane_], round(_tiles.tile_to_ref(0, min(29, 16 + n_))[1], 1)
            if place == "centre_pull":
                return CENTER_X, KITE_Y
            if place == "behind_survivor":
                u_ = min((u for u in friendly if COUNTER_PUSH_ZONE[0] <= u.get("y", 0) <= COUNTER_PUSH_ZONE[1] and u.get("hp", 1.0) >= 0.3
                          and lane_of(u["x"]) == lane_), key=lambda u: u["y"], default=None)
                if u_ is None:
                    return None
                x_ = u_["x"]
                if card_role(card_) not in ("tank",):          # a support card keeps the spell spacing from the survivor, a tank goes straight behind
                    x_ = staggered_x(u_["x"], lane_, max(step.get("stagger_tiles", 0.0), stagger_tiles(opp)))
                return round(x_, 1), round(min(MY_TOWER_Y - 20, u_["y"] + float(step.get("behind_tiles", 1.5)) * _tiles.ROW_PITCH), 1)
            return None

        def try_rule(r: dict) -> bool:
            if r["id"] in COUNTER_SKIP or now_t - fired.get(r["id"], -1e9) < COUNTER_REFIRE_S or not r["do"]:
                return False
            if mode != "normal":
                return False                                  # R14: lead = defend only, chase = the dedicated Giant + support below
            if r["id"] in CHIP_RULES and "Giant" in hand_names and elixir >= push_at:
                return False                                  # enough elixir for a real Giant push: the push logic below decides, not a chip
            if "push_in_progress" in r["when"].get("stage", []):
                # a rule about a push under way waits until our tank has crossed the river and both support cards (rule 1e) are down
                lx_ = LANE_X[tr["lane"]] if tr is not None else None
                if tr is None or tr.get("n", 0) < 2 or now_t - tr["t"] < FOLLOW_SUPPORT_AFTER_S or not any(
                        abs(u.get("x", -999) - lx_) <= 90 and u.get("y", 9999) <= FOLLOW_SUPPORT_MIN_Y and u.get("hp", 1.0) >= 0.3 for u in friendly):
                    return False
            step = r["do"][0]
            if "target" in step or "place" not in step:
                return False                                  # spells and cycle roles are decided by the numeric rules above / the cap rule below
            avail_ = available()
            cands = [step["card"]] if "card" in step else list(step.get("card_any", []))
            card_ = next((c for c in cands if c in avail_ and left["e"] - avail_[c]["cost"] >= COUNTER_PUSH_LEAD
                          and left["e"] - avail_[c]["cost"] >= (0.0 if card_role(c) != "tank" else COUNTER_PUSH_LEAD)
                          and (card_role(c) == "tank" or left["e"] - avail_[c]["cost"] >= r1_reserve)), None)      # R1: a push card keeps the reserve too
            if card_ is None:
                return False
            lane_ = rule_lane(step.get("lane"))
            if lane_ is None:
                return False
            tank_card = card_role(card_) == "tank"
            if tank_card and (lane_ in bl_ or siege_ is not None or mk_ is not None):
                return False                                  # rules 6, 11, 12 (a Giant never into a building lane, siege / Mega Knight lanes)
            if tank_card and r5_giant_gate(r5, lane_, now_t, elixir, lane_read) is not None:
                return False                                  # R4
            xy = rule_xy(step, lane_, card_)
            if xy is None:
                return False
            add(avail_[card_], lane_, f"counter-attack rule {r['id']} ({r['confidence']}, priority {r['priority']}): {r['reason']}",
                y=xy[1], x=xy[0])
            plan[-1]["rule"] = r["id"]
            fired[r["id"]] = now_t
            memory["push_lane"] = lane_
            if tank_card:
                memory["tank"] = {"t": now_t, "lane": lane_, "n": 0, "card": card_}
            return True

        for r in ca_best_rules(cst, COUNTER_MIN_PRIORITY):
            if r["action"] in ("hold", "cycle"):
                veto = r
                break
            if r["action"] == "play" and try_rule(r):
                return _finish(plan, left["e"], opp)

    def avail_cost(card: str) -> float:
        return float(next((sl["cost"] for sl in slots if sl["name"] == card), 0.0))

    def cl_pressure(av: dict) -> tuple:
        """Round 6: bridge-pressure cards beyond the old four (cheap fast troops of any hand, from cardlogic), only when the hand holds a card the old rules do not know."""
        if not foreign_hand:
            return ()
        return tuple(c for c in cl.pressure_cards({k: v for k, v in av.items() if k not in cl.LEGACY_CARDS}, kb))

    # ---- 1c) rule 14: an enemy tank building up on their side is answered by cheap pressure in the OTHER lane
    tank = next((u for u in enemies if u.get("type") == "Giant" and u["y"] < RIVER_Y - 20), None)
    if (tank is not None and elixir >= 5 and now_t >= EARLY_INFO_S and veto is None and not no_push and mode != "chase"
            and memory.get("pressured_tank") != (round(tank["x"] / 40), round(tank["y"] / 40))
            and not ("Giant" in available() and elixir >= push_at)):
        memory["pressured_tank"] = (round(tank["x"] / 40), round(tank["y"] / 40))   # once per Giant position bucket, no spam
        avail = available()
        for cand in PRESSURE_CARDS + cl_pressure(avail):
            if cand in avail and elixir - avail[cand]["cost"] >= reserve:
                lane_p = other(lane_of(tank["x"]))
                add(avail[cand], lane_p, f"enemy Giant is building a push in the {lane_of(tank['x'])} lane: {cand} in the {lane_p} lane "
                    f"forces them to split their elixir (cheap pressure, not a dump)", y=MY_TOWER_Y - 85)
                return _finish(plan, left["e"], opp)

    # ---- 1d) they just played a 4+ elixir card (about ten elixir, back of their side): cheap pressure on the OTHER lane
    #          before they can rebuild (Vlakx Sep 2025 5:01, Miyagi 2:06, Not Satoshi Dec 2025 1:02); a drained opponent or a
    #          full bar is handled by the push below instead
    ld_t, ld_x = opp.get("last_deploy_t"), opp.get("last_deploy_x")
    if (veto is None and not no_push and mode != "chase" and not drained and elixir < push_at and elixir >= 5 and (opp.get("last_deploy_cost") or 0) >= 4
            and ld_t is not None and ld_x is not None and 0 <= now_t - ld_t <= 4.0):
        avail = available()
        for cand in PRESSURE_CARDS + cl_pressure(avail):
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
    if tr is not None and tr.get("n", 0) < 2:
        # R8: support only within GIANT_SUPPORT_WINDOW_S of the Giant crossing the river; a Giant that died or never crossed cancels the push
        if tr.get("cross_t") is None and any(abs(u.get("x", -999) - LANE_X[tr["lane"]]) <= 90 and u.get("y", 9999) <= RIVER_Y and not u.get("stale")
                                             for u in friendly):
            tr["cross_t"] = now_t
        if (tr.get("cross_t") is not None and now_t - tr["cross_t"] > GIANT_SUPPORT_WINDOW_S) or (
                tr.get("cross_t") is None and now_t - tr["t"] > GIANT_LOST_WITHOUT_CROSSING_S):
            tr["n"] = 2                                       # push cancelled: no more cards into a Giant that is already deep or dead
            tr["cancelled"] = now_t
    if tr is not None and tr.get("n", 0) < (3 if mode == "chase" else 2) and now_t - tr["t"] >= FOLLOW_SUPPORT_AFTER_S and not tr.get("cancelled"):
        lx = LANE_X[tr["lane"]]
        lead_units = [u for u in friendly if abs(u.get("x", -999) - lx) <= 90 and u.get("y", 9999) <= FOLLOW_SUPPORT_MIN_Y
                      and u.get("hp", 1.0) >= 0.3]
        avail = available()
        if lead_units:
            fy = min(u["y"] for u in lead_units)
            fol = FOLLOW_ORDER
            if foreign_hand:
                fol = FOLLOW_ORDER + tuple(c for c in cl.support_order(avail, tr.get("card"), kb) if c not in FOLLOW_ORDER)   # round 6: any ranged / splash / champion card
            for cand in fol:
                if cand in avail and left["e"] - avail[cand]["cost"] >= (0.0 if mode == "chase" else (1.0 if not cycle_risky else RESERVE_RISKY)):
                    sy = max(min(SUPPORT_Y, fy + 3 * _tiles.ROW_PITCH), round(_tiles.tile_to_ref(0, _tiles.FIRST_OWN_ROW)[1], 1))   # round 6: never on their side of the river (a lead unit past the bridge put it at y 351)
                    sx, _, snote = place_card(cand, "own_giant_at_bridge", tr["lane"], support_x(tr["lane"]), sy, kinds=("offence",))
                    add(avail[cand], tr["lane"], f"the tank is at the river in the {tr['lane']} lane ({now_t - tr['t']:.0f} s after it was "
                        f"played): {cand} right behind it, support only after the tank has crossed (round 3){snote}", y=sy, x=sx)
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
    if veto is not None or no_push:
        giant_ok = False                                   # a counter-attack veto (hold / cycle) or a lead to protect outranks every push (round 4, R14)
    giant_gate_msg = None
    lane_giant = chase_giant = False
    if "Giant" in avail and giant_ok:
        forced = siege is not None or mk is not None
        if mode == "chase" and not forced and el is not None and er is not None and abs(el - er) >= 0.02:
            lane = "left" if el < er else "right"          # R14: the weakest enemy tower (lowest read HP)
        elif lane_read is not None and not forced and not counter and other(lane_read) not in blocked:
            lane = other(lane_read)                        # R2: the opponent only attacks one lane: the Giant goes in the other
        giant_gate_msg = r5_giant_gate(r5, lane, now_t, elixir, lane_read)
        if (giant_gate_msg is not None and not forced and not counter and other(lane) not in blocked
                and r5_giant_gate(r5, other(lane), now_t, elixir, lane_read) is None):
            lane, giant_gate_msg = other(lane), None
        if giant_gate_msg is not None:
            giant_ok = False                               # R4
        else:
            lane_giant = lane_read is not None and lane == other(lane_read) and not early_info and not counter
            chase_giant = mode == "chase" and elixir + ELIXIR_BIAS >= CHASE_BANK
    if ("Giant" in avail and giant_ok and ((elixir >= push_at + (1 if cycle_risky else 0) and not early_info and not counter)
                                           or (drained and elixir >= GIANT_DRAINED_MIN) or counter_giant or siege_push
                                           or lane_giant or chase_giant)):
        # round 4: bait the spell that would kill the support before the Giant goes down (cycle.OurCycle.bait_plan on the card we would play next)
        sup_c = next((c for c in FOLLOW_ORDER if c in hand_names and c != "Giant"), None)
        bt = memory.get("bait") or {}
        if oc is not None and sup_c and isinstance(opp.get("deck"), dict) and not (0 <= now_t - bt.get("t", -1e9) <= BAIT_WINDOW_S):
            try:
                bp = oc.bait_plan(sup_c, opp["deck"], elixir=left["e"] - avail["Giant"]["cost"])
            except Exception:
                bp = None
            if bp and bp.get("verdict") == "bait" and bp.get("bait") in avail and left["e"] - avail[bp["bait"]]["cost"] >= avail["Giant"]["cost"]:
                bc = bp["bait"]
                add(avail[bc], lane, f"before the Giant: {bp['reason']} (the spell would otherwise hit {sup_c} behind it); {bc} at the bridge in the "
                    f"{lane} lane, the Giant follows", y=BRIDGE_ROW_Y)
                memory["bait"] = {"t": now_t, "card": bc}
                return _finish(plan, left["e"], opp)
        why_pre = (f"R2 the opponent keeps attacking the {lane_read} lane (>= {LANE_READ_FRAC:.0%} of its deploys in {LANE_READ_WINDOW_S:.0f} s): " if lane_giant
                   else f"R14 behind on crowns ({crowns_us}-{crowns_them}), banked {elixir:.1f}: at the weakest tower; " if chase_giant else "")
        why = why_pre + ("opponent elixir is low even at the upper bound (and the estimate is consistent), push the lane opposite their last play; "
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
        memory["tank"] = {"t": now_t, "lane": lane, "n": 0, "card": "Giant"}       # round 3: tank first, support later (rule 1e)
        return _finish(plan, left["e"], opp)
    if counter and elixir >= 6 and veto is None and not no_push and mode != "chase":
        for cand in SURVIVOR_SUPPORT + (tuple(c for c in cl.support_order(avail, None, kb) if c not in SURVIVOR_SUPPORT) if foreign_hand else ()):
            if cand in avail and elixir - avail[cand]["cost"] >= 1.0:
                add(avail[cand], lane, f"a surviving unit is at the bridge: {cand} behind it turns the defence into a push", y=SUPPORT_Y,
                    x=support_x(lane))
                memory["push_lane"] = lane
                return _finish(plan, left["e"], opp)
    if drained and elixir >= 6 and veto is None and not no_push and mode != "chase" and "Giant" not in hand_names:   # R4: with a Giant in hand the elixir is banked for it
        # no Giant in hand but they are low and the estimate holds: bridge spam in the lane opposite their last play (round 3: one card
        # at the bridge, not a stack)
        for cand in PUSH_ORDER + cl_pressure(avail):
            if cand in avail and elixir - avail[cand]["cost"] >= 2.0:
                add(avail[cand], lane, f"opponent is drained: {cand} at the bridge in the {lane} lane before they can rebuild (bridge spam)",
                    y=BRIDGE_ROW_Y)
                memory["push_lane"] = lane
                return _finish(plan, left["e"], opp)

    # ---- 2a) round 6: cardlogic offence for the cards the old push rules do not know (Hog Rider, Golem, Balloon, Miner, Rage, Freeze, Graveyard, siege /
    #          spawner / collector buildings, champions ...). The old Giant, counter-push and pressure rules above ran first and keep their cards.
    cl_ctx = None
    if foreign_hand and veto is None:
        foreign_av = {k: v for k, v in available().items() if k not in cl.LEGACY_CARDS}
        if foreign_av:
            lane_pref = lane
            forced_ = siege is not None or mk is not None
            if lane_read is not None and not forced_ and not counter and other(lane_read) not in blocked:
                lane_pref = other(lane_read)
            punish_ = lane_of(ld_x) if (ld_t is not None and ld_x is not None and (opp.get("last_deploy_cost") or 0) >= 4
                                        and 0 <= now_t - ld_t <= cl.PUNISH_WINDOW_S) else None
            cl_ctx = {"avail": foreign_av, "elixir": left["e"], "elixir_read": elixir, "now_t": now_t, "mode": mode, "early_info": early_info,
                      "drained": drained, "double": now_t >= DOUBLE_ELIXIR_S, "lane": lane_pref, "blocked": blocked, "punish": punish_,
                      "tank_gate": lambda ln, need: r5_giant_gate(r5, ln, now_t, elixir, lane_read, minimum=need), "reserve": reserve, "kb": kb,
                      "survivor_lane": lane_of(survivors[0]["x"]) if counter else None,
                      "deck": deck_model, "friendly": friendly, "enemies": enemies, "safe": not threats, "ahead": crowns_us > crowns_them,
                      "tower_hp": {"left": towers.get("enemy_left"), "right": towers.get("enemy_right")}, "enemy_tower_xy": ENEMY_TOWER_XY,
                      "spell_risk": spell_may_be_in_hand(opp), "last_off_t": memory.get("cl_last_off"), "lead_elixir": lead, "predict": predict_ground,
                      "lead_s": min(MAX_LEAD_S, max(0.0, float(state.get("age_s") or 0.0)) + float(state.get("drag_s", DRAG_LATENCY_S))),
                      "memory": memory, "anywhere_buildings": True,      # 2026-12-06: adv_place leaves a Goblin Drill on their half (SPELL_FALLBACK)
                      "stale_cards": [n for n, t0 in (r5.get("hand_since") or {}).items() if now_t - t0 >= DEAD_SLOT_S and n in available()
                                      and cl.profile(n, kb).kind in ("troop", "champion") and cl.profile(n, kb).unit_kind != "wc_heavy"]}
            res = cl.offence_play(cl_ctx)
            if res is not None and left["e"] - avail_cost(res["card"]) >= 0.0:
                add(available()[res["card"]], res["lane"], "cardlogic offence: " + res["why"], y=res["y"], x=res["x"])
                plan[-1]["rule"] = "cardlogic_offence"
                if res.get("aim"):
                    plan[-1]["aim"] = res["aim"]
                if res.get("ability"):
                    plan[-1]["ability"] = res["ability"]                  # single-use champion ability: needs an executor action (not supported by play.py yet)
                if res.get("register_tank"):
                    memory["tank"] = {"t": now_t, "lane": res["lane"], "n": 0, "card": res["card"]}   # rule 1e puts support behind it once it has crossed
                    memory["push_lane"] = res["lane"]
                if res["kind"] in ("wincon", "champion", "pressure"):
                    memory["cl_last_off"] = now_t
                if res["kind"] == "pressure":
                    plan[-1]["pressure"] = True       # 2026-12-06: a lone bridge-pressure card: adv_attack B / adv_plan P1 P6 guard it like a win condition
                return _finish(plan, left["e"], opp)

    # ---- 2b) R14 tie-break: equal crowns in overtime's last 30 s: chip the weakest enemy tower with a spell (the lowest-HP tower loses the tiebreak).
    #          Damage to a crown tower: Fireball ~24 % of a normal hit (micro_research row 11, 2026 wiki; the 2023 data's -70 % is outdated),
    #          here tower_spell_damage() = the 30 % princess figure of that same row. Unverified in a live match.
    if now_t >= TIE_CHIP_FROM_S and crowns_us == crowns_them and veto is None:
        cands = [(towers.get("enemy_" + tl), tl) for tl in ("left", "right") if towers.get("enemy_" + tl) is not None]
        av_ = available()
        if cands:
            frac_, tl_ = min(cands)
            sp_ = next((n for n in _tower_spell_names(av_) if n in av_ and left["e"] - av_[n]["cost"] >= 0.0), None)
            if sp_ and not (0 <= now_t - cast_t.get(tl_, -1e9) < 5.0):
                cast_t[tl_] = now_t
                aim_ = aim_tower_spell(sp_, tl_, enemies, min(MAX_LEAD_S, max(0.0, float(state.get("age_s") or 0.0)) + float(state.get("drag_s", DRAG_LATENCY_S))), cards)
                tx_, ty_ = aim_["x"], aim_["y"]
                add(av_[sp_], tl_, f"overtime tiebreak, crowns {crowns_us}-{crowns_them}: {sp_} chips the weakest enemy tower ({tl_}, bar {frac_:.0%}); "
                    f"the lowest-HP tower loses the tiebreak", y=ty_, x=tx_)
                return _finish(plan, left["e"], opp)

    # ---- 2c) R7 dead slot: a card that has waited DEAD_SLOT_S in hand is played when it is a sensible card. Spells and the Giant keep their own
    #          rules; the Goblin Cage is a pull for the enemy Giant / Mini P.E.K.K.A (played against them in handle_lane), so it waits for them
    if mode == "normal" and veto is None and not (("Giant" in hand_names) and elixir >= 7.0):
        stale_cards = sorted((n for n, t0 in r5["hand_since"].items() if now_t - t0 >= DEAD_SLOT_S and n in available()
                              and (not foreign_hand or n in cl.LEGACY_CARDS)
                              and card_role(n) not in SPELL_ROLES + ("tank", "building_pull", "building_siege")),
                             key=lambda n: r5["hand_since"][n])
        av_ = available()
        for n in stale_cards:
            if left["e"] - av_[n]["cost"] < r1_reserve:
                continue
            ln_ = lane_read or (lane_of(opp["last_deploy_x"]) if opp.get("last_deploy_x") is not None else lane)
            if n in RANGED:
                px, py, note = place_card(n, None, ln_, LANE_X[ln_], RANGED_Y)
            else:
                px, py, note = place_card(n, None, ln_, LANE_X[ln_] + 0.5 * (CENTER_X - LANE_X[ln_]), KITE_Y)
            add(av_[n], ln_, f"R7 dead slot: {n} has waited {now_t - r5['hand_since'][n]:.0f} s in hand, playing it in the {ln_} lane (the lane the "
                f"opponent attacks) keeps all four slots cycling{note}", y=py, x=px)
            return _finish(plan, left["e"], opp)
        if foreign_hand:
            # round 6: a card the old rules do not know that has waited 45 s: cardlogic plays it the sensible way (unit behind the tower / middle, win condition at the
            # bridge, building at the 4-3 tile, damaging spell at a clump or the weaker tower); a utility spell with nothing to act on stays
            av_ = available()
            ln_ = lane_read or (lane_of(opp["last_deploy_x"]) if opp.get("last_deploy_x") is not None else lane)
            for n in sorted((n for n, t0 in r5["hand_since"].items() if now_t - t0 >= DEAD_SLOT_S and n in av_ and n not in cl.LEGACY_CARDS),
                            key=lambda n: r5["hand_since"][n]):
                dctx = {"elixir": left["e"], "reserve": r1_reserve, "lane": ln_, "kb": kb, "enemies": enemies, "safe": not threats,
                        "waited_s": now_t - r5["hand_since"][n],
                        "enemy_tower_xy": ENEMY_TOWER_XY, "tower_hp": {"left": towers.get("enemy_left"), "right": towers.get("enemy_right")}, "predict": predict_ground,
                        "lead_s": min(MAX_LEAD_S, max(0.0, float(state.get("age_s") or 0.0)) + float(state.get("drag_s", DRAG_LATENCY_S)))}
                dres = cl.dead_slot_play(n, dctx)
                if dres is None:
                    continue
                add(av_[n], dres["lane"], dres["why"] + f" (unplayed {now_t - r5['hand_since'][n]:.0f} s)", y=dres["y"], x=dres["x"])
                plan[-1]["rule"] = "cardlogic_dead_slot"
                if dres.get("kind") == "pressure":
                    plan[-1]["pressure"] = True
                if dres.get("ability"):
                    plan[-1]["ability"] = dres["ability"]
                if dres.get("register_tank"):
                    memory["tank"] = {"t": now_t, "lane": dres["lane"], "n": 0, "card": n}
                return _finish(plan, left["e"], opp)

    # ---- 3) never sit at the cap
    avail = {n: c for n, c in avail.items() if card_role(n) not in SPELL_ROLES + ("building_pull", "building_siege")}   # round 4: a spell or a building is not "spend the cheapest"
    if elixir >= 9.3 and avail and veto is not None and veto["action"] == "cycle" and veto["do"]:
        cyc = [c for c in veto["do"][0].get("card_any", []) if c in avail]
        if cyc:
            c = min(cyc, key=lambda n: avail[n]["cost"])
            add(avail[c], lane, f"elixir {elixir} is at the cap but counter-attack rule {veto['id']} says the Giant waits: cycle with {c} "
                f"({veto['reason']})", y=MY_TOWER_Y - 90)
            return _finish(plan, left["e"], opp)
    if elixir >= 9.3 and avail:
        spread = [c for c in SPREADERS if c in avail]
        if len(spread) >= 2 and not early_info and not no_push:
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

    # ---- 3b) round 7: an unnamed card (the recorder could not name it) is played as a generic unit at the cap, or when nothing has been played for GENERIC_IDLE_S
    idle_s = now_t - float(memory.setdefault("last_play_t", now_t))
    if elixir >= GENERIC_CAP or (idle_s >= GENERIC_IDLE_S and mode != "chase"):
        spare = 0.0 if elixir >= GENERIC_CAP else GENERIC_SPARE
        pool_g = [c for c in generic_pool(allow_named=False) if left["e"] - c["gcost"] >= spare]
        if pool_g:
            ln_g = lane_read or (lane_of(opp["last_deploy_x"]) if opp.get("last_deploy_x") is not None else lane)
            c = pool_g[0]
            gx = LANE_X[ln_g] + 0.5 * (CENTER_X - LANE_X[ln_g])
            label = c["name"] or f"unnamed card (cost {'read ' if c['cost'] is not None else 'assumed '}{c['gcost']:.0f})"
            add_generic(c, ln_g, f"round 7 generic play: {label} as a support / pressure unit in the {ln_g} lane "
                        f"({'elixir ' + str(elixir) + ' is at the cap' if elixir >= GENERIC_CAP else 'idle for %.0f s' % idle_s}; the card has no name, so no card rule applies)",
                        x=gx, y=KITE_Y)
            return _finish(plan, left["e"], opp)

    why = f"no threat, elixir {elixir}; save for a push or an answer"
    if veto is not None:
        why += f" (counter-attack rule {veto['id']}: {veto['reason']})"
    return {"action": "hold", "why": why, "opponent_est": opp.get("elixir_est")}


# ---------------------------------------------------------------------------------------------------------------------------------------------
# ROUND 8 overlay (improver, cycle 2; evidence: notes/improvement_log.md "Cycle 2"): four recorded losses (203539_m1, 210146_m1, 210146 match 2, 211008_m1)
# showed (a) the drafted win condition never played (Goblin Giant 136 s) behind endless 1-for-1 cheap defence at a mean of 3.4 elixir, (b) an opening
# card spent at the 10-elixir cap with nothing on the board, (c) a big tower hit with no defender, (d) a heavy win condition sent while a push was
# already on our side (Giant to 2 elixir at 18 s in 211008). It runs AFTER _advise and may turn a play into a hold, or an idle moment into the win condition.
WC_STARVE_S = 40.0            # a win condition in hand and none played for this long: bank for it and play it (PL-061 / lead brief)
WC_SPARE = 2.0                # ... when elixir >= its cost + this (support behind it)
R11_MELEE_RANGE = 2.0         # round 11: a defender with at most this range (tiles) is dropped beside an attacker already at our tower
R11_BESIDE_PX = 18.0          # ... this far from it, toward the arena centre
R11_STARVE_DEFENDER = 4.0    # round 11: ... or its cost + this when an enemy attacker is on our half (a defender must stay affordable)
OPENING_HOLD_S = 20.0         # no cap-spend before this unless an enemy unit has crossed the river (first info; 211008 m1 spent 7 elixir in 6 s on nothing)
CHEAP_COST = 3                # a "cheap one-for-one" defence costs at most this
CHEAP_STREAK_MAX = 2          # at most this many cheap defences in a row (within CHEAP_STREAK_S) while mean elixir stays under CHEAP_MEAN_ELX
CHEAP_STREAK_S = 30.0
CHEAP_MEAN_ELX = 4.0
BIG_HIT_HP = 600.0            # a tower that loses this many hit points inside BIG_HIT_S (and survives) is under a big hit: answer at once
BIG_HIT_S = 1.2
BIG_HIT_ALIVE = 150.0
BIG_HIT_WINDOW_S = 5.0
HEAVY_BROKE_LEFT = 3.0        # a heavy win condition is not sent into a live attack when it would leave less than this


def _r8_state(memory: dict, state: dict, now: float) -> dict:
    r8 = memory.get("r8")
    if r8 is None or r8.get("match") != state.get("match") or now < r8.get("t", 0.0) - 5.0:
        r8 = {"match": state.get("match"), "t": now, "wc_t": None, "plays": [], "elx": [], "tw": {}, "big_t": None, "big_lane": None, "wc_seen": None, "hist": {}, "rate": {}}
        memory["r8"] = r8
    r8["t"] = now
    return r8


def _r8_is_wc(name: str | None, kb: dict) -> bool:
    if cl is None or not name:
        return False
    try:
        p = cl.profile(name, kb)
    except Exception:       # noqa: BLE001 - a card without data is simply not a win condition
        return False
    return bool(p.is_wincon and p.kind in ("troop", "champion"))


def _r8_threats(enemies: list[dict], towers: dict, r8: dict, now: float) -> tuple[bool, str]:
    """(emergency, reason): a push the tower cannot be left to absorb."""
    lanes: dict[str, list[dict]] = {}
    for u in enemies:
        if u["y"] >= THREAT_Y:
            lanes.setdefault(lane_of(u["x"]), []).append(u)
    if r8["big_t"] is not None and 0 <= now - r8["big_t"] <= BIG_HIT_WINDOW_S and lanes.get(r8["big_lane"]):
        return True, f"the {r8['big_lane']} tower just lost a big hit"
    for lane, grp in lanes.items():
        tf = towers.get("your_" + lane)
        if tf is not None and tf < TOWER_LEAVE_HP:
            return True, f"{lane} tower at {tf:.0%} with enemies past the bridge"
        if tf is None and any(u["y"] >= MY_TOWER_Y - 150 for u in grp):
            return True, f"{lane} tower gone or unread with enemies at it"
        if any(u.get("type") in ENEMY_TANK_TYPES or u.get("type") in KITE_TYPES for u in grp):
            return True, f"a tank / big hitter in the {lane} lane"
        if len(grp) >= 3:
            return True, f"{len(grp)} units in the {lane} lane"
    return False, ""


def _r8_mkplay(slot: int, name: str, cost: float, lane: str, tx: float, ty: float, why: str, rule: str, win: dict, frame_scale: float) -> dict:
    return {"action": "play", "slot": slot, "card": name, "cost": cost, "lane": lane,
            "from_frame": to_frame(SLOT_CENTERS_X[slot], SLOT_Y, win, frame_scale),
            "to_frame": to_frame(tx, ty, win, frame_scale), "to_ref": [round(tx), round(ty)], "why": why, "rule": rule}


def _finish_r8(plan: list[dict], elixir: float, opp_est) -> dict:
    out = dict(plan[0])
    out["plan"] = plan
    out["elixir"] = round(float(elixir), 1)
    out["elixir_after_plan"] = round(float(elixir) - sum(p["cost"] for p in plan), 1)
    out["opponent_est"] = opp_est
    return out


def _r8_track(state: dict, memory: dict) -> None:
    """Per-call bookkeeping that must be fresh BEFORE _advise runs: elixir history, our towers' absolute hit points, hit-point loss rate per lane (the same-group
    wait and the tower-tank patience read it), big hits."""
    if state.get("status") != "ok" or not state.get("in_match"):
        return
    now = float(state.get("t") or 0)
    r8 = _r8_state(memory, state, now)
    elixir = state.get("elixir")
    if elixir is not None:
        r8["elx"] = [(t, e) for t, e in r8["elx"] if now - t <= CHEAP_STREAK_S] + [(now, float(elixir))]
    ab = state.get("towers_abs") or state.get("tower_hp_abs") or {}
    for lane in ("left", "right"):
        v = ab.get("your_" + lane)
        prev = r8["tw"].get(lane)
        if isinstance(v, (int, float)) and v > 0:
            if prev is not None and 0 < now - prev[0] <= BIG_HIT_S and prev[1] - v >= BIG_HIT_HP and v >= BIG_HIT_ALIVE:
                r8["big_t"], r8["big_lane"] = now, lane
            hist = [x for x in r8["hist"].get(lane, []) if now - x[0] <= 1.5] + [(now, float(v))]
            r8["hist"][lane] = hist
            r8["rate"][lane] = max(0.0, (hist[0][1] - hist[-1][1]) / (hist[-1][0] - hist[0][0])) if hist[-1][0] - hist[0][0] >= 0.25 else 0.0
            r8["tw"][lane] = (now, float(v))


def round8_overlay(state: dict, kb: dict, frame_scale: float, memory: dict, out: dict) -> dict:
    if state.get("status") != "ok" or not state.get("in_match") or cl is None:
        return out
    elixir, hand, win = state.get("elixir"), state.get("hand") or [], state.get("window")
    if elixir is None or len(hand) < 4 or not win:
        return out
    now = float(state.get("t") or 0)
    r8 = _r8_state(memory, state, now)
    towers = state.get("towers") or {}
    opp = state.get("opponent") or {}
    enemies = [u for u in (state.get("enemy_units") or []) if not u.get("stale") and not is_ghost(u)
               and isinstance(u.get("x"), (int, float)) and isinstance(u.get("y"), (int, float))]
    emergency, why_em = _r8_threats(enemies, towers, r8, now)

    slots = []
    for h in hand:
        nm = h.get("card") if h.get("state") == "card" else None
        if not nm:
            continue
        c = (kb["cards"].get(nm) or {}).get("cost")
        if c is None:
            c = cl.cost_of(nm, kb)
        slots.append({"slot": h["slot"], "name": nm, "cost": float(c)})
    plan = out.get("plan") if out.get("action") == "play" else []
    cur_cards = {p.get("card") for p in plan}
    el_after = float(elixir) - sum(p.get("cost") or 0 for p in plan)
    opp_est = out.get("opponent_est", opp.get("elixir_est"))
    r5 = memory.get("r5") or {}

    def hold(why: str) -> dict:
        return {"action": "hold", "why": why, "opponent_est": opp_est, "rule": "round8_hold"}

    # (b) opening: no spend at the cap with nothing on the board and nothing seen from the opponent
    if (plan and now < OPENING_HOLD_S and not any(u["y"] >= RIVER_Y for u in enemies)
            and all("at the cap" in (p.get("why") or "") or "double-lane pressure" in (p.get("why") or "") for p in plan)):
        # round 10: the second card of the cap spread ('double-lane pressure') is part of the same cap play (224313_m1 5.7 s Musketeer + Knight,
        # 220241_m13 18.3 s Archers + Musketeer: 7 elixir gone before the first enemy push, both pushes then took a tower)
        return hold(f"round 8 opening hold: elixir {elixir:.1f} is at the cap at {now:.1f} s but no enemy unit has crossed the river; a cheap card now answers nothing "
                    f"(203539_m1 Skeleton Army at 1.1 s, 210146 Skeletons at 6 s, 211008 Archers at 5 s); first info first")

    wcs = [s for s in slots if _r8_is_wc(s["name"], kb)]
    if wcs and r8.get("wc_seen") is None:
        r8["wc_seen"] = now                  # the clock starts when a win condition is first in hand (the bot may start mid-match; names flicker, so it is never reset by a vanishing name)
    wc_clock = max(r8["wc_t"] if r8["wc_t"] is not None else 0.0, r8.get("wc_seen") if r8.get("wc_seen") is not None else now)
    starve_s = R26_STARVE_S if (R26_GATE and any(s["name"] in R26_FAST_WC for s in wcs)) else WC_STARVE_S      # round 26: the measured card goes sooner
    starving = bool(wcs) and now >= starve_s and now - wc_clock >= starve_s

    # (d) a big tower hit with no answer planned: the best defender now
    if not plan and r8["big_t"] is not None and 0 <= now - r8["big_t"] <= BIG_HIT_WINDOW_S:
        grp = [u for u in enemies if u["y"] >= ARROW_Y and lane_of(u["x"]) == r8["big_lane"]]
        if grp:
            av = {s["name"]: s for s in slots if s["cost"] <= elixir and not is_spell_card(s["name"])}
            try:
                g = cl.analyse_group(grp, group_value(grp, kb["cards"]), tank_of(grp), best_clump(grp)[0], kb)
                ranked = cl.rank_defenders(av, g, r8["big_lane"], None, kb)
            except Exception:       # noqa: BLE001
                ranked = []
            top = next((c for c in ranked if cl_sensible(c)), None)
            if top is not None:
                sl = av[top.card]
                tx, ty = cl.tile_xy(top.col, top.row)
                lane_b = r8["big_lane"]
                r8["big_t"] = None
                return _finish_r8([_r8_mkplay(sl["slot"], top.card, sl["cost"], lane_b, tx, ty,
                                              f"round 8 big hit: the {lane_b} tower lost {BIG_HIT_HP:.0f}+ hit points inside {BIG_HIT_S:.1f} s with {len(grp)} unit(s) "
                                              f"on it: {top.card} at once ({top.reason()})", "round8_big_hit", win, frame_scale)], elixir, opp_est)

    if starving and not (cur_cards & {s["name"] for s in wcs}):
        w = min(wcs, key=lambda s: s["cost"])
        need = w["cost"] + WC_SPARE
        if r5:
            read = r5_lane_read(r5, now)
        else:
            read = None
        if read is None and opp.get("last_deploy_x") is not None:
            read = lane_of(opp["last_deploy_x"])
        quiet_lane = other(read or "left")
        tank_out = bool(r5) and r5_tank_out(r5, now, enemies)
        # round 11: the attackers past the bridge INCLUDING tracks the recorder flags stale (live walking attackers are flagged stale for seconds:
        # 231530_m1 55.7 s the unit at (398, 440-480) was stale while the Giant went into its lane; the tower lost 478 hp in 3 s at 2.1 elixir).
        # With any attacker on our half the win condition also needs a defender's elixir left (224313_m2 122.7 s Giant at 7.1 while attacked).
        # round 17: ... and the attackers at THEIR bridge (y >= ARROW_Y): 8 tower losses (14.6 k hp) followed a win condition played 1-15 s before a push
        # crossed, e.g. 234919_m1 75.1 s starvation Giant (the push crossed at 75.6 s, elixir 2.1; king tower -4806), 220241_m2 77.6 s, 234919_m3 13.1 s
        att_y = ARROW_Y if R17_WC_GUARD else THREAT_Y
        att = [u for u in (state.get("enemy_units") or []) if isinstance(u.get("x"), (int, float)) and isinstance(u.get("y"), (int, float))
               and u["y"] >= att_y and not is_ghost(u) and not is_building_type(u.get("type")) and float(u.get("hp", 1.0) or 0.0) > FINISHED_HP]
        need_send = max(need, w["cost"] + R11_STARVE_DEFENDER) if att else need
        if not emergency and elixir >= need_send and not tank_out and not any(lane_of(u["x"]) == quiet_lane for u in att):
            p = cl.profile(w["name"], kb)
            col, row, src = cl._push_tile(p, quiet_lane)
            col, row = cl.clear_tile(col, row)
            tx, ty = cl.tile_xy(col, row)
            memory["tank"] = {"t": now, "lane": quiet_lane, "n": 0, "card": w["name"]}      # the existing support rule (1e) follows it
            memory["push_lane"] = quiet_lane
            return _finish_r8([_r8_mkplay(w["slot"], w["name"], w["cost"], quiet_lane, tx, ty,
                                          f"round 8 win-condition starvation: {w['name']} (cost {w['cost']:g}) has been in hand with no win condition played for "
                                          f"{now - wc_clock:.0f} s; elixir {elixir:.1f} >= {need_send:.1f}, no emergency, no tank out; sent in the {quiet_lane} lane "
                                          f"(the lane the opponent is not using) at {src}; support follows", "round8_wincon", win, frame_scale)], elixir, opp_est)
        if plan and not emergency and el_after < need and not any(is_spell_card(p.get("card")) for p in plan) and elixir < GENERIC_CAP:
            return hold(f"round 8 bank: {w['name']} (cost {w['cost']:g}) is starving ({now - wc_clock:.0f} s without a win condition); this cheap play would leave "
                        f"{el_after:.1f} < {need:.1f}; no emergency ({why_em or 'tower can absorb it'}): save elixir")

    # (e) never more than CHEAP_STREAK_MAX cheap one-for-one defences in a row while elixir stays low
    recent = [p for p in r8["plays"] if now - p[0] <= CHEAP_STREAK_S]
    if (plan and not emergency and len(recent) >= CHEAP_STREAK_MAX and all(c <= CHEAP_COST for _, c in recent[-CHEAP_STREAK_MAX:])
            and all(p.get("cost", 9) <= CHEAP_COST and not is_spell_card(p.get("card")) for p in plan)
            and r8["elx"] and sum(e for _, e in r8["elx"]) / len(r8["elx"]) < CHEAP_MEAN_ELX):
        return hold(f"round 8 bank: {len(recent)} cheap defences in the last {CHEAP_STREAK_S:.0f} s at a mean of "
                    f"{sum(e for _, e in r8['elx']) / len(r8['elx']):.1f} elixir; no emergency ({why_em or 'tower can absorb it'}): bank for a counter-push")

    # (f) a heavy win condition is not sent into a live attack when it would leave us broke
    for p in plan:
        if _r8_is_wc(p.get("card"), kb) and cl.profile(p["card"], kb).unit_kind == "wc_heavy" and p.get("rule") != "round8_wincon":
            live = [u for u in enemies if u["y"] >= (ARROW_Y if R17_WC_GUARD else THREAT_Y)]
            if live and el_after < HEAVY_BROKE_LEFT and elixir < GENERIC_CAP:
                return hold(f"round 8: {p['card']} would leave {el_after:.1f} elixir while {len(live)} enemy unit(s) are past the bridge: defend first "
                            f"(211008 m1: Giant at 18 s left 2 elixir against a right-lane push)")
    return out


# ---- round 9 (perception audit signals + farm run 20261126-220241) ----------------------------------------------------------------------------------
R9_NAME_CONF_MIN = 0.6        # a hand name with less than 3 of 5 agreeing reads (recorder name_conf) is not dragged by name: the slot is played by its read cost
R9_DYING_HP = 0.05            # an enemy unit at or below this bar fraction ...
R9_DYING_PREV_HP = 0.3        # ... whose previous read was already low (a 1.0 -> 0.0 -> 1.0 blip is a misread: 45 of 78 low tracks of run 220241 recovered) ...
R9_DYING_SPEED = 8.0          # ... and that does not move (px/s, recorder vx/vy) is a death silhouette, not a threat ...
R9_DYING_MAX_S = 1.5          # ... for at most this long (the animation lasts 1-1.5 s; live m12 79-81 s: an attacker read hp 0.0-0.03 for 2.4 s at our left tower
R9_HURT_RATE = 100.0          #     while it fell 1191 -> 569) and never while the tower of its lane loses >= this many hp/s
R9_BIG_RATE = 400.0           # recorder hp_loss_rate (hp/s over 1 s) at or above this on one of our towers = an unknown big hit: best defender at once
R9_SUSTAINED_HP = 450.0       # ... or this many hit points lost inside R9_SUSTAINED_S (150 hp/s sustained)
R9_SUSTAINED_S = 3.0
R9_ONE_STEP_HP = 400.0        # a single drop this big is no spell
R9_REFIRE_S = 2.5             # one big-hit answer per lane per this many seconds (the first one needs time to engage)
R9_BLIND_ORDER = ("Mini P.E.K.K.A", "P.E.K.K.A", "Knight", "Valkyrie", "Mega Minion", "Musketeer", "Archers", "Spear Goblins", "Skeleton Army",
                  "Goblins", "Skeletons")      # the attacker is not seen: a sturdy single-target melee first, then damage, then any troop


def _r9_hand(hand: list, kb: dict) -> list:
    out = []
    for h in hand:
        nm = h.get("card") if h.get("state") == "card" else None
        if nm:
            conf = h.get("name_conf")
            rc = h.get("cost")
            cat = (kb.get("cards", {}).get(nm) or {}).get("cost")
            if cat is None and cl is not None and nm != "Mirror":
                try:
                    cat = cl.cost_of(nm, kb)
                except Exception:       # noqa: BLE001
                    cat = None
            low = isinstance(conf, (int, float)) and conf < R9_NAME_CONF_MIN
            mismatch = (isinstance(rc, (int, float)) and not isinstance(rc, bool) and isinstance(cat, (int, float)) and nm != "Mirror"
                        and abs(float(rc) - float(cat)) >= 0.99)
            if low or mismatch:
                # 210146_m1: slot 3 (Goblin Giant, 6) named Minions four times; the drags did nothing. Unnamed = played only by its read cost (generic rules)
                h = {**h, "card": None, "r9_dropped_name": nm, "r9_why": "low name_conf" if low else f"read cost {rc} != {nm} cost {cat}"}
        out.append(h)
    return out


R12_GHOST_Y = 500.0            # round 12: an untyped enemy track BORN this deep on our half ...
R12_GHOST_AGE_S = 1.0          # ... and younger than this, alone (no other enemy within R12_GHOST_SOLO_PX), with its lane tower not being hurt, is ignored
R12_GHOST_SOLO_PX = 60.0       # (tracks born at y >= 520 in every archived match: 61, median life 0.7 s, 4 ever typed; live 232030_m1 32.4 s and 112.4 s
                               #  Archers were sent at a 'unit' born at (382, 539) = on our right princess tower, stale from birth)


def r12_ghost(u: dict, all_units: list, hurting: bool) -> bool:
    """Round 12: a fresh untyped enemy 'unit' that appears deep on our half, alone, while nothing hurts the lane tower: a ghost (tower plate, our own
    deploy, a dying silhouette re-acquired). A real one (Goblin Barrel, a deploy behind a fallen tower) is seen again 1 s later and hurts the tower."""
    if hurting or u.get("type") or not isinstance(u.get("y"), (int, float)) or not isinstance(u.get("x"), (int, float)):
        return False
    age = u.get("age_s")
    if not isinstance(age, (int, float)) or age >= R12_GHOST_AGE_S or u["y"] < R12_GHOST_Y:
        return False
    return not any(v is not u and isinstance(v.get("x"), (int, float)) and isinstance(v.get("y"), (int, float))
                   and math.hypot(v["x"] - u["x"], v["y"] - u["y"]) <= R12_GHOST_SOLO_PX for v in all_units)


def round9_inputs(state: dict, kb: dict, memory: dict) -> dict:
    """The recorder's round 9 quality signals applied to a state BEFORE any rule reads it (a new dict; the caller's state is not changed):
    hand names with a low name_conf or a read cost that contradicts the name are dropped (the slot stays playable by its cost); dying silhouettes
    (bar <= 0.05, not moving, previous read already low) are removed; enemy types are blanked when perception.poor says typing_rate < 0.3."""
    if state.get("status") != "ok" or not state.get("in_match"):
        return state
    st = dict(state)
    if st.get("hand"):
        st["hand"] = _r9_hand(list(st["hand"]), kb)
    r9 = memory.get("r9")
    if r9 is None or r9.get("match") != state.get("match"):
        r9 = memory["r9"] = {"match": state.get("match"), "hp": {}}
    t = float(state.get("t") or 0.0)
    poor = (state.get("perception") or {}).get("poor") or []
    blind = any(isinstance(p, str) and p.startswith("typing_rate<") for p in poor)
    units = []
    seen = r9["hp"]
    rates = state.get("hp_loss_rate") or {}
    for u in state.get("enemy_units") or []:
        tid, hp = u.get("track_id"), u.get("hp")
        prev, low_since = None, None
        if tid is not None and isinstance(hp, (int, float)):
            rec = seen.get(tid)
            low = float(hp) <= R9_DYING_HP
            if rec is None:
                seen[tid] = (t, float(hp), None, t if low else None)
            elif rec[0] != t:
                seen[tid] = (t, float(hp), rec[1], (rec[3] if rec[3] is not None else t) if low else None)
            prev, low_since = seen[tid][2], seen[tid][3]
        vx, vy = u.get("vx"), u.get("vy")
        still = (math.hypot(vx, vy) < R9_DYING_SPEED) if isinstance(vx, (int, float)) and isinstance(vy, (int, float)) else float(u.get("still_s") or 0.0) >= 0.3
        hurting = isinstance(u.get("x"), (int, float)) and float(rates.get("your_" + lane_of(u["x"])) or 0.0) >= R9_HURT_RATE
        if (isinstance(hp, (int, float)) and hp <= R9_DYING_HP and still and prev is not None and prev <= R9_DYING_PREV_HP
                and low_since is not None and t - low_since <= R9_DYING_MAX_S and not hurting):
            continue
        if r12_ghost(u, state.get("enemy_units") or [], hurting or float(rates.get("your_king") or 0.0) >= R9_HURT_RATE):
            continue
        if blind and u.get("type") and not is_building_type(u.get("type")):
            u = {**u, "type": None, "type_unreliable": u.get("type")}
        units.append(u)
    if len(seen) > 400:
        for k in [k for k, v in seen.items() if t - v[0] > 10.0]:
            seen.pop(k, None)
    st["enemy_units"] = units
    if blind:
        st["r9_types_blind"] = True
    _r17_phantom_towers(st, r9)
    return st


def _r17_phantom_towers(st: dict, r9: dict) -> None:
    """Round 17: our princess tower flagged 'destroyed' while the recorder's own digit read (towers_raw[k][0]) still prints a positive hit-point
    number is a phantom (our unit or a spell covering the bar plate; the recorder then latches 'destroyed'): 220241_m13 left 103-116 s
    (digits 1890), 224910_m1 right 72-175 s, 230241_m1 right 81-149 s, 220241_m2 right 82-173 s (archive: 9 matches, up to 100 s). The advisor then
    defended a 'gone' tower, counted a lost crown (R14 chase mode) and sent fallbacks to the other lane. The tower is restored from the digits
    (bar fraction from the raw bar, else digits / the highest digits seen this match). A real kill has no digits (raw [None, ...])."""
    src = st.get("towers_src") or {}
    raw = st.get("towers_raw") or {}
    mx = r9.setdefault("tw_max", {})
    ab0 = st.get("towers_abs") or {}
    for k in ("your_left", "your_right"):
        v = ab0.get(k)
        if isinstance(v, (int, float)) and not isinstance(v, bool) and v > 0 and src.get(k) != "destroyed":
            mx[k] = max(mx.get(k, 0.0), float(v))
        rw = raw.get(k)
        if src.get(k) != "destroyed" or not isinstance(rw, (list, tuple)) or not rw:
            continue
        dig = rw[0]
        if not isinstance(dig, (int, float)) or isinstance(dig, bool) or dig <= 0:
            continue
        bar = rw[1] if len(rw) > 1 and isinstance(rw[1], (int, float)) and not isinstance(rw[1], bool) and rw[1] > 0 else None
        top = max(float(dig), float(mx.get(k) or 0.0), float((st.get("towers_max") or {}).get(k) or 0.0))
        st["towers"] = {**(st.get("towers") or {}), k: round(bar if bar is not None else float(dig) / top, 3)}
        st["towers_abs"] = {**(st.get("towers_abs") or {}), k: dig}
        st["towers_src"] = {**src, k: "r17_phantom_restored"}
        src = st["towers_src"]


def _r9_loss(state: dict, memory: dict, now: float) -> dict:
    """Per tower of ours ('left', 'right', 'king'): (rate hp/s, hit points lost in the last R9_SUSTAINED_S, alive)."""
    r8 = memory.get("r8") or {}
    rec = state.get("hp_loss_rate") or {}
    ab = state.get("towers_abs") or state.get("tower_hp_abs") or {}
    r9 = memory.setdefault("r9", {"match": state.get("match"), "hp": {}})
    hist = r9.setdefault("tw3", {})
    out = {}
    for k in ("left", "right", "king"):
        v = ab.get("your_" + k)
        alive = isinstance(v, (int, float)) and v >= BIG_HIT_ALIVE
        h = [x for x in hist.get(k, []) if 0 <= now - x[0] <= R9_SUSTAINED_S]
        if isinstance(v, (int, float)) and v > 0 and (not h or h[-1][0] != now):
            h.append((now, float(v)))
        hist[k] = h
        lost = max(0.0, max(x[1] for x in h) - h[-1][1]) if h else 0.0
        drops = [a[1] - b[1] for a, b in zip(h, h[1:]) if a[1] - b[1] >= 30.0]
        rate = rec.get("your_" + k)
        rate = float(rate) if isinstance(rate, (int, float)) else 0.0
        if k in ("left", "right"):
            rate = max(rate, float((r8.get("rate") or {}).get(k) or 0.0))
        # a spell is ONE step of at most ~350 to a crown tower (Rocket 342, Lightning 265, Fireball 159): melee damage is several steps or one big one
        troop_like = len(drops) >= 2 or (bool(drops) and max(drops) >= R9_ONE_STEP_HP)
        out[k] = (rate, lost, alive, troop_like)
    return out


def round9_big_hit(state: dict, kb: dict, frame_scale: float, memory: dict, out: dict) -> dict:
    """Round 9: one of our towers is losing hit points fast (recorder hp_loss_rate >= R9_BIG_RATE, or R9_SUSTAINED_HP inside R9_SUSTAINED_S) and the current
    answer is not a defence in that lane: the best defender goes down at once, even when the attacker is not seen.
    Farm run 220241: m4 47.9-56.5 s our right tower 1890 -> 508 while the advisor held 'nothing affordable' at 6-9 elixir (Cage / Mini P.E.K.K.A /
    Skeletons / Giant in hand), then sent the Giant to the OTHER lane; m11 10.2-16.0 s right tower 1418 -> 2 with the attacker undetected, the Giant
    went left 'near the cap'."""
    if state.get("status") != "ok" or not state.get("in_match") or cl is None:
        return out
    elixir, hand, win = state.get("elixir"), state.get("hand") or [], state.get("window")
    if elixir is None or len(hand) < 4 or not win:
        return out
    now = float(state.get("t") or 0)
    loss = _r9_loss(state, memory, now)
    enemies = [u for u in (state.get("enemy_units") or []) if not u.get("stale") and not is_ghost(u)
               and isinstance(u.get("x"), (int, float)) and isinstance(u.get("y"), (int, float))]
    towers = state.get("towers") or {}
    hit = None
    for k, (rate, lost, alive, troop_like) in loss.items():
        if not alive or not (rate >= R9_BIG_RATE or lost >= R9_SUSTAINED_HP):
            continue
        if not troop_like and not any(u["y"] >= RIVER_Y for u in enemies):
            continue                         # one small step and nobody on our half: a spell, not an attacker to block
        if k == "king":
            ours = [u for u in enemies if u["y"] >= RIVER_Y]
            if ours:
                lane = lane_of(max(ours, key=lambda u: u["y"])["x"])
            else:
                gone = [ln for ln in ("left", "right") if towers.get("your_" + ln) is None]
                lane = gone[0] if len(gone) == 1 else None
            if lane is None:
                continue
        else:
            lane = k
        if hit is None or rate > hit[1]:
            hit = (lane, rate, lost, k)
    if hit is None:
        return out
    lane, rate, lost, k = hit
    r9 = memory.setdefault("r9", {})
    last = (r9.get("big_t") or {}).get(lane, -1e9)
    if 0 <= now - last < R9_REFIRE_S:
        return out
    plan = out.get("plan") if out.get("action") == "play" else []
    for p in plan or []:
        if p.get("rule") == "tower_finish_override":
            return out                       # a crown now is worth more than one defence
        if p.get("lane") == lane and not _r8_is_wc(p.get("card"), kb):
            return out                       # already defending that lane
    lp = memory.get("last_play_lane")
    if lp is not None and lp[1] == lane and 0 <= now - lp[0] < R9_REFIRE_S:
        return out                           # our card in that lane went down a moment ago: let it engage
    slots = []
    for h in hand:
        nm = h.get("card") if h.get("state") == "card" else None
        if not nm:
            continue
        c = (kb["cards"].get(nm) or {}).get("cost")
        if c is None:
            c = cl.cost_of(nm, kb)
        if float(c) <= float(elixir) + 1e-9 and not is_spell_card(nm):
            try:
                if cl.profile(nm, kb).kind in ("spell", "building") or _r8_is_wc(nm, kb) and cl.profile(nm, kb).unit_kind == "wc_heavy":
                    continue
                if cl.profile(nm, kb).buildings_only:
                    continue                 # round 17: a Hog Rider / Balloon / Ram walks past the attackers to the tower

            except Exception:       # noqa: BLE001
                pass
            slots.append({"slot": h["slot"], "name": nm, "cost": float(c)})
    if not slots:
        return out
    av = {s["name"]: s for s in slots}
    grp = [u for u in enemies if u["y"] >= ARROW_Y and lane_of(u["x"]) == lane]
    pick = None
    if grp:
        try:
            g = cl.analyse_group(grp, group_value(grp, kb["cards"]), tank_of(grp), best_clump(grp)[0], kb)
            ranked = cl.rank_defenders(av, g, lane, None, kb)
        except Exception:       # noqa: BLE001
            ranked = []
        top = next((c for c in ranked if cl_sensible(c)), None)
        if top is not None:
            tx, ty = cl.tile_xy(top.col, top.row)
            pick = (av[top.card], tx, ty, f"{len(grp)} unit(s) seen there: {top.card} ({top.reason()})")
    if pick is None:
        typed = [u.get("type") for u in grp if u.get("type") and not is_building_type(u.get("type"))]
        if R18_TRADE and typed:
            # round 18: the blind order sent Skeletons / Knight at a Minion Horde (6 of the sim's bad trades): only a card that can hit what is there
            av = {n: v for n, v in av.items() if any(can_hit(n, t) is not False for t in typed)}
            if not av:
                return out
        name = next((n for n in R9_BLIND_ORDER if n in av), None) or min(av, key=lambda n: av[n]["cost"])
        tx, ty = LANE_X[lane] + 0.25 * (CENTER_X - LANE_X[lane]), MY_TOWER_Y - 40
        tx, ty = cl.safe_target(name, tx, ty, kb)
        pick = (av[name], tx, ty, f"{'attacker not seen' if not grp else 'no ranked defender'}: {name} in front of the tower")
    sl, tx, ty, why = pick
    deep = max(grp, key=lambda u: u["y"]) if grp else None
    try:
        rng = float(cl.profile(sl["name"], kb).range or 9.0)
    except Exception:       # noqa: BLE001
        rng = 9.0
    if deep is not None and deep["y"] >= R8_LOCK_Y and rng <= R11_MELEE_RANGE:
        # round 11: the attacker is already AT the tower (the tower is losing hit points), so the melee answer lands beside it, a little toward the
        # middle, not on cardlogic's generic defence tile: replay of tonight's runs (engagement check: exec 0.4 s + deploy 1 s, attacker speed from
        # micro_rules) put 12 of 13 round 9 answers on the centre tile (291, 476) 90-120 px (5-6 tiles, 3-4 s of walking) from an attacker at
        # (200, 519) / (375, 484) (231530_m2 125.8 s, 130.4 s; 220241_m1 145.9 s)
        side = 1.0 if CENTER_X > deep["x"] else -1.0
        tx, ty = deep["x"] + side * R11_BESIDE_PX, min(MY_TOWER_Y - 10, deep["y"] + 0.5 * TILE_PX)
        tx, ty = cl.safe_target(sl["name"], tx, ty, kb)
        why += f"; attacker already at y={deep['y']:.0f}: dropped beside it ({tx:.0f}, {ty:.0f})"
    r9.setdefault("big_t", {})[lane] = now
    what = "king tower" if k == "king" else f"{lane} tower"
    return _finish_r8([_r8_mkplay(sl["slot"], sl["name"], sl["cost"], lane, tx, ty,
                                  f"round 9 big hit: our {what} is losing {rate:.0f} hp/s ({lost:.0f} lost in {R9_SUSTAINED_S:.0f} s); {why}, at once",
                                  "round9_big_hit", win, frame_scale)], elixir, out.get("opponent_est", (state.get("opponent") or {}).get("elixir_est")))


def round10_cap_spread(state: dict, kb: dict, frame_scale: float, memory: dict, out: dict) -> dict:
    """Round 10: the 'never sit at the cap' double-lane spread (two cheap cards, one per lane, ~6-7 elixir) is cut to ONE card in the lane of an
    incoming enemy push when enemy units are already on the board heading down (y >= R10_INCOMING_Y). 220241_m13 18.3 s: Archers left + Musketeer right
    at 10 elixir while a Minion Horde (17.3 s) and a Mini P.E.K.K.A (21.1 s) came down the right lane; 3.1 elixir left, Skeletons only, the right tower
    fell 1890 -> 0 in 5 s (26.5-31.6 s) with our Mini P.E.K.K.A in hand at 1.1 elixir."""
    if out.get("action") != "play":
        return out
    plan = out.get("plan") or []
    if len(plan) < 2 or not any("pressure both lanes" in (p.get("why") or "") for p in plan):
        return out
    enemies = [u for u in (state.get("enemy_units") or []) if not u.get("stale") and not is_ghost(u) and not is_building_type(u.get("type"))
               and isinstance(u.get("x"), (int, float)) and isinstance(u.get("y"), (int, float)) and u["y"] >= R10_INCOMING_Y]
    if not enemies:
        return out
    lane = lane_of(max(enemies, key=lambda u: u["y"])["x"])
    keep = min(plan, key=lambda p: p.get("cost") or 9)
    win = state.get("window")
    if not win or keep.get("slot") is None:
        return {"action": "hold", "why": f"round 10: cap spread held, {len(enemies)} enemy unit(s) incoming in the {lane} lane", "rule": "round10_cap_spread",
                "opponent_est": out.get("opponent_est")}
    tx, ty = LANE_X[lane], MY_TOWER_Y - 60
    try:
        tx, ty = cl.safe_target(keep["card"], tx, ty, kb) if cl is not None else (tx, ty)
    except Exception:       # noqa: BLE001
        pass
    p = _r8_mkplay(keep["slot"], keep["card"], float(keep.get("cost") or 0), lane, tx, ty,
                   f"elixir {state.get('elixir')} is at the cap; round 10: {len(enemies)} enemy unit(s) already coming down the {lane} lane, so ONE card "
                   f"({keep['card']}) waits behind the {lane} bridge instead of a two-lane spread (220241_m13 18.3 s)", "round10_cap_spread", win, frame_scale)
    return _finish_r8([p], float(state.get("elixir") or 0), out.get("opponent_est"))


# ---- round 13 (improver cycle 7; evidence: notes/improvement_log.md "Cycle 7") -------------------------------------------------------------------------
# Cycle 6 found the offence halved after cycles 4-5 (damage dealt ~2500 -> ~1270 per match, Giant 2.25 -> ~1.7 per match) and 12.6k of 23.7k tower hp lost
# while broke, mostly in double-elixir swarm pushes answered one single-target card at a time (231530_m2 130-174 s: 18 units, Knight / Musketeer / Archers /
# Skeletons / Knight / Mini P.E.K.K.A ... one every 3-4 s at 1-4 elixir). Sim (cycle 7, every archived match): with the Giant in hand and >= 6.5 elixir the
# advisor HELD 'no threat' 2.5k ticks (counter-attack vetoes on an opponent elixir estimate that over-counts) and spent the CHEAPEST card at the cap 86 times.
R13_SWARM_N = 4               # this many enemy units of one lane on our half (no tank among them, swarm-typed or untyped) are a swarm push
R13_SWARM_TYPES = {"Skeletons", "Goblins", "Minions", "Skeleton Army", "Goblin Gang", "Minion Horde", "Bats", "Spear Goblins", "Archers", "Tombstone"}
R13_SPLASH = {"Arrows", "Fireball", "Zap", "The Log", "Poison", "Valkyrie", "Wizard", "Bomber", "Baby Dragon", "Executioner", "Bowler", "Dark Prince", "Mega Knight", "Electro Wizard", "Ice Wizard", "Fire Spirit", "Giant Snowball", "Earthquake", "Tornado", "Lightning", "Rocket", "Firecracker"}
R13_SOAKERS = ("Knight", "Archers", "Spear Goblins", "Skeletons")   # one cheap defender that soaks a swarm under the tower (Knight first: 1400+ hp for 3)
R13_SOAK_S = 6.0              # after one defender went into a swarm lane, no second single-target card for this long ...
R13_SOAK_FLOOR = 0.4          # ... while that lane's princess tower is at or above this fraction (below it, or gone / unread: every answer is allowed)
R14_SOAK_HOLD_FLOOR = 0.7     # round 14 (live 235921_m1/m3): a pure soak HOLD only while the lane tower is at or above this (the soaker swap keeps 0.4)
R14_SOAK_DEF_COST = 3.0       # ... and only when the defender already in that swarm cost at least this (Skeletons are not a soak)
R14_DROP_S = 3.0              # ... and never while that tower lost >= R14_DROP_FRAC of its hp within this many seconds
R14_DROP_FRAC = 0.08          # (~150 hp of 1890)
R14_COUNTER_RESERVE = 2.5     # round 14: a counter-push support card leaves at least this much (sim 220241_m3 78.8 s: Archers left ~2, big hit at 85.1 s answered 1.7 s late)
R13_DE_ARROWS_MIN = 4       # double elixir: Arrows only when they kill this many (3-unit clumps get a cheap troop; the 7-14 unit pushes need the Arrows)
R13_WC_SPARE = 3.0            # tempo win condition: elixir >= its cost + this (single elixir) ...
R13_WC_SPARE_DOUBLE = 2.0     # ... + this in double elixir or behind a survivor (refills twice as fast / the survivor is the support)
R13_WC_GAP_S = 20.0           # ... at most one tempo win condition per this many seconds (the round 8 starvation clock keeps its 40 s)
R13_INFO_S = 45.0             # ... not before this unless two enemy plays were seen (giant_not_before_info)
R13_TANK_RECENT_S = 10.0      # ... nor within this long of an enemy tank sighting (R1 uses 20 s: 312 sim ticks with the Giant affordable were blocked by it)
R13_COUNTER_MIN = 5.0         # counter-push: a surviving unit + at least this much elixir -> support behind it
R13_COUNTER_REFIRE_S = 8.0
R13_SUPPORT_ORDER = ("Musketeer", "Archers", "Spear Goblins", "Knight", "Mini P.E.K.K.A")
R13_RESPECT_VETOES = ("survivor_but_opp_has_elixir_hold", "giant_not_before_info")   # counterattacks.json vetoes the overlay keeps (the opp-elixir 'full' / 'single elixir' ones it overrides)
R13_NO_SURVIVOR = {"Goblin Cage", "Tombstone", "Cannon", "Tesla", "Inferno Tower", "Bomb Tower", "Furnace", "Mortar", "X-Bow", "Goblin Hut", "Barbarian Hut"}


def _r13_splash(name: str | None) -> bool:
    return bool(name) and (name in R13_SPLASH or card_role(name) in ("spell_swarm", "spell_splash", "surround_melee"))


def _r13_swarm(units: list[dict]) -> bool:
    if len(units) < R13_SWARM_N:
        return False
    if any(u.get("type") in ENEMY_TANK_TYPES or u.get("type") in KITE_TYPES or u.get("type") in LOCK_TANKS for u in units):
        return False
    return sum(1 for u in units if not u.get("type") or u.get("type") in R13_SWARM_TYPES) >= R13_SWARM_N


def round13_overlay(state: dict, kb: dict, frame_scale: float, memory: dict, out: dict) -> dict:
    """Round 13: (a) swarm discipline - a single-target card into a swarm push only when no splash is coming and no defender is already soaking it;
    (b) tempo win condition - a 'no threat' hold or a cap-spend with the win condition affordable becomes the win condition in the quiet / survivor lane;
    (c) counter-push - a surviving defender near the bridge with >= 5 elixir gets a support card behind it; (d) double elixir - the two-lane cap spread
    becomes a same-lane pair (tank-ish card in front, ranged behind)."""
    if state.get("status") != "ok" or not state.get("in_match") or cl is None:
        return out
    elixir, hand, win = state.get("elixir"), state.get("hand") or [], state.get("window")
    if elixir is None or len(hand) < 4 or not win:
        return out
    elixir = float(elixir)
    now = float(state.get("t") or 0)
    towers = state.get("towers") or {}
    opp = state.get("opponent") or {}
    opp_est = out.get("opponent_est", opp.get("elixir_est"))
    r13 = memory.get("r13")
    if r13 is None or r13.get("match") != state.get("match") or now < r13.get("t", 0.0) - 5.0:
        r13 = {"match": state.get("match"), "t": now, "def": {}, "wc_t": None, "counter_t": -1e9}
        memory["r13"] = r13
    r13["t"] = now
    all_en = [u for u in (state.get("enemy_units") or []) if isinstance(u.get("x"), (int, float)) and isinstance(u.get("y"), (int, float))
              and not is_ghost(u) and not is_building_type(u.get("type"))]
    live = [u for u in all_en if not u.get("stale")]
    slots = []
    for h in hand:
        nm = h.get("card") if h.get("state") == "card" else None
        if not nm:
            continue
        c = (kb["cards"].get(nm) or {}).get("cost")
        if c is None:
            c = cl.cost_of(nm, kb)
        slots.append({"slot": h["slot"], "name": nm, "cost": float(c)})
    by_name = {s["name"]: s for s in slots}
    plan = out.get("plan") if out.get("action") == "play" else []

    def hold(why: str, rule: str) -> dict:
        return {"action": "hold", "why": why, "opponent_est": opp_est, "rule": rule}

    # round 14: our princess tower fractions over the last few seconds (the recorder's hp_loss_rate reads 0 on many real drops: 235921_m1 217-219 s 831 -> 393)
    hp_hist = r13.setdefault("hp", {})
    for side in ("left", "right"):
        f_ = towers.get("your_" + side)
        hist = [h for h in hp_hist.get(side, []) if 0 <= now - h[0] <= R14_DROP_S]
        if isinstance(f_, (int, float)):
            hist.append((now, float(f_)))
        hp_hist[side] = hist

    # (a) swarm discipline
    if plan and not any(_r13_splash(p.get("card")) for p in plan):
        p0 = plan[0]
        ln = p0.get("lane")
        grp = [u for u in live if u["y"] >= THREAT_Y and lane_of(u["x"]) == ln] if ln in ("left", "right") else []
        tf = towers.get("your_" + ln) if ln in ("left", "right") else None
        rate = float((state.get("hp_loss_rate") or {}).get("your_" + ln) or 0.0) if ln in ("left", "right") else 0.0
        big = "big hit" in (p0.get("why") or "") or str(p0.get("rule") or "").endswith("big_hit") or rate >= R9_BIG_RATE
        drop = (max(h[1] for h in hp_hist.get(ln, [])) - float(tf)) if (tf is not None and hp_hist.get(ln)) else 0.0
        hurt = drop >= R14_DROP_FRAC or rate >= LOSS_RATE_HOT
        n_air = sum(1 for u in grp if u.get("type") and can_hit("Knight", u.get("type")) is False)
        air_answer = n_air >= max(2, len(grp) / 3.0) and can_hit(p0.get("card") or "", "Minions") is True
        if (grp and _r13_swarm(grp) and tf is not None and tf >= R13_SOAK_FLOOR and p0.get("rule") != "tower_finish_override"
                and not big and not hurt):          # round 14: a tower that lost >= 8 % in 3 s (or >= 150 hp/s) is never left to soak
            splash = [s for s in slots if _r13_splash(s["name"])]
            if splash and min(s["cost"] for s in splash) > elixir:
                sp = min(splash, key=lambda s: s["cost"])
                return hold(f"round 13: {len(grp)} enemy units (swarm) in the {ln} lane and {sp['name']} is in hand at {elixir:.1f} elixir: splash first, "
                            f"no single-target card into the swarm (the {ln} tower is at {tf:.0%})", "round13_splash_first")
            # round 14: pure holds only while the tower is healthy, never against an air swarm the planned card shoots (Archers / Musketeer vs Minions),
            # and the 'defender soaking it' must be a real one (>= 3 elixir; 235921_m1 10-21 s: Skeletons 'soaked' 7 Minions / Goblins, tower 1890 -> 0)
            soak_ok = tf >= R14_SOAK_HOLD_FLOOR and not air_answer
            if not splash and soak_ok:
                last_def = r13["def"].get(ln)
                def_cost = (r13.get("def_cost") or {}).get(ln, 3.0)
                if last_def is not None and 0 <= now - last_def <= R13_SOAK_S and def_cost >= R14_SOAK_DEF_COST:
                    return hold(f"round 13: {len(grp)} enemy units (swarm) in the {ln} lane, no splash in hand and a defender went in {now - last_def:.1f} s ago: "
                                f"the tower and that defender soak it, bank for a counter-push instead of feeding single-target cards one by one "
                                f"(231530_m2 130-174 s; tower {tf:.0%})", "round13_soak")
            if not splash and not air_answer:
                if (p0.get("cost") or 0) >= 4 and card_role(p0.get("card")) != "tank":
                    sk = next((by_name[n] for n in R13_SOAKERS if n in by_name and by_name[n]["cost"] <= elixir), None)
                    if sk is None:
                        if not soak_ok:
                            return out
                        return hold(f"round 13: {len(grp)} enemy units (swarm) in the {ln} lane, no splash and no cheap soaker in hand: {p0.get('card')} "
                                    f"({p0.get('cost'):g} elixir, single target) is not spent into it while the tower is at {tf:.0%}", "round13_soak")
                    deep = max(grp, key=lambda u: u["y"])
                    tx, ty = LANE_X[ln], max(min(MY_TOWER_Y - 45, deep["y"] + 1.2 * TILE_PX), RIVER_Y + 2 * TILE_PX)
                    try:
                        tx, ty = cl.safe_target(sk["name"], tx, ty, kb)
                    except Exception:       # noqa: BLE001
                        pass
                    return _finish_r8([_r8_mkplay(sk["slot"], sk["name"], sk["cost"], ln, tx, ty,
                                                  f"round 13: {len(grp)} enemy units (swarm) in the {ln} lane, no splash in hand: {sk['name']} ({sk['cost']:g}) soaks it in front "
                                                  f"of the tower instead of {p0.get('card')} ({p0.get('cost'):g}, single target)", "round13_soaker", win, frame_scale)],
                                      elixir, opp_est)

    # (b)-(d) only on an idle moment: a 'no threat' hold, or a cap-spend with nothing coming
    why0 = out.get("why") or ""
    idle_hold = out.get("action") != "play" and why0.startswith("no threat")
    cap_play = bool(plan) and all(("at the cap" in (p.get("why") or "") or "double-lane pressure" in (p.get("why") or "")) for p in plan)
    if not (idle_hold or cap_play):
        return out
    if any(v in why0 for v in R13_RESPECT_VETOES) or any("Giant waits" in (p.get("why") or "") for p in plan):
        return out                                  # data vetoes with direct evidence (their counter is probably in hand, their elixir after our defence, first info)
    if memory.get("r5_mode") in ("lead", "chase"):
        return out                                  # R14: ahead = defend only; behind = the dedicated chase bank / Giant
    if any(u["y"] >= RIVER_Y for u in all_en):
        return out                                  # an attacker on our half (stale-flagged included): the defence logic owns the elixir
    r5 = memory.get("r5") or {}
    if any(u.get("type") in ENEMY_TANK_TYPES and u["y"] >= R10_INCOMING_Y for u in live) or (r5 and any(
            r5.get(k) is not None and 0 <= now - r5[k] <= R13_TANK_RECENT_S for k in ("tank_played_t", "tank_seen_t"))):
        return out                                  # an enemy tank coming down (or seen in the last 10 s): elixir stays for its answer
    tr = memory.get("tank")
    own_tank_lane = tr["lane"] if tr is not None and 0 <= now - tr.get("t", -1e9) <= 15.0 else None
    blocked = {lane_of(b["x"]) for b in live_buildings([u for u in (state.get("enemy_units") or []) if isinstance(u.get("x"), (int, float))])}
    friendly = [u for u in (state.get("friendly_units") or []) if not u.get("stale") and isinstance(u.get("x"), (int, float))]
    surv = [u for u in friendly if COUNTER_PUSH_ZONE[0] <= u.get("y", 0) <= COUNTER_PUSH_ZONE[1] and float(u.get("hp", 1.0) or 0) >= 0.5
            and u.get("type") not in R13_NO_SURVIVOR and not _r8_is_wc(u.get("type"), kb) and lane_of(u["x"]) != own_tank_lane]
    read = r5_lane_read(r5, now) if r5 else None
    if read is None and opp.get("last_deploy_x") is not None and opp.get("last_deploy_t") is not None and now - float(opp["last_deploy_t"]) <= 15.0:
        read = lane_of(opp["last_deploy_x"])
    double = now >= DOUBLE_ELIXIR_S
    r8 = memory.get("r8") or {}
    last_wc = max([x for x in (r8.get("wc_t"), r13.get("wc_t")) if x is not None], default=None)

    # (b) tempo win condition (Giant behind a survivor, else in the lane the opponent is not pressuring)
    wcs = [s for s in slots if _r8_is_wc(s["name"], kb) and card_role(s["name"]) == "tank"]
    info_ok = now >= R13_INFO_S or (opp.get("deploys_seen") or 0) >= 2
    fast = R26_GATE and bool(wcs) and min(wcs, key=lambda s: s["cost"])["name"] in R26_FAST_WC
    if wcs and info_ok and now >= OPENING_HOLD_S and (last_wc is None or now - last_wc >= (R26_GAP_S if fast else R13_WC_GAP_S)):
        w = min(wcs, key=lambda s: s["cost"])
        s_lane = None
        if surv:
            su = min(surv, key=lambda u: u["y"])
            if lane_of(su["x"]) not in blocked:
                s_lane = lane_of(su["x"])
        lane = s_lane or other(read) if (s_lane or read) else None
        if lane is None:
            el_, er_ = towers.get("enemy_left"), towers.get("enemy_right")
            lane = "left" if (el_ is not None and er_ is not None and el_ < er_ - 0.02) else (other(memory["push_lane"]) if memory.get("push_lane") in ("left", "right") else "right")
        if lane in blocked:
            lane = other(lane) if other(lane) not in blocked and s_lane is None else None
        spare = R13_WC_SPARE_DOUBLE if (double or s_lane) else (R26_SPARE if fast else R13_WC_SPARE)
        if lane is not None and elixir + 1e-9 >= w["cost"] + spare:
            if s_lane == lane:
                su = min((u for u in surv if lane_of(u["x"]) == lane), key=lambda u: u["y"])
                tx, ty = su["x"], min(MY_TOWER_Y - 20, su["y"] + 1.0 * TILE_PX)
                where = f"right behind our surviving {su.get('type') or 'unit'} at ({su['x']:.0f}, {su['y']:.0f})"
            else:
                col, row, src = cl._push_tile(cl.profile(w["name"], kb), lane)
                col, row = cl.clear_tile(col, row)
                tx, ty = cl.tile_xy(col, row)
                where = f"at {src} (the lane the opponent is not pressuring)"
            memory["tank"] = {"t": now, "lane": lane, "n": 0, "card": w["name"]}
            memory["push_lane"] = lane
            r13["wc_t"] = now
            base = "a 'no threat' hold" if idle_hold else "a cheap card at the cap"
            return _finish_r8([_r8_mkplay(w["slot"], w["name"], w["cost"], lane, tx, ty,
                                          f"round 13 tempo: {w['name']} in the {lane} lane {where} instead of {base}; elixir {elixir:.1f} >= {w['cost'] + spare:.1f}, "
                                          f"nothing on our half, last win condition {('%.0f s ago' % (now - last_wc)) if last_wc is not None else 'never'}"
                                          f"{', double elixir' if double else ''}; support follows", "round13_tempo_wc", win, frame_scale)], elixir, opp_est)

    # (c) counter-push: a surviving defender at the bridge gets support behind it
    if surv and elixir >= R13_COUNTER_MIN and now - r13["counter_t"] >= R13_COUNTER_REFIRE_S:
        su = min(surv, key=lambda u: u["y"])
        lane = lane_of(su["x"])
        if not (read == lane and any(u["y"] >= R10_INCOMING_Y and lane_of(u["x"]) == lane for u in live)):
            styp = su.get("type")
            for n in R13_SUPPORT_ORDER:
                s = by_name.get(n)
                if s is None or n == styp or elixir - s["cost"] < R14_COUNTER_RESERVE:
                    continue
                if card_role(styp) == "ranged" and card_role(n) == "ranged":
                    continue                        # a ranged survivor wants a front unit, not a second ranged card
                ranged = card_role(n) == "ranged"
                ty = min(MY_TOWER_Y - 20, su["y"] + (2.0 if ranged else -1.0) * TILE_PX)
                tx = staggered_x(su["x"], lane, stagger_tiles(opp)) if ranged else su["x"]
                try:
                    tx, ty = cl.safe_target(n, tx, ty, kb)
                except Exception:       # noqa: BLE001
                    pass
                r13["counter_t"] = now
                memory["push_lane"] = lane
                return _finish_r8([_r8_mkplay(s["slot"], n, s["cost"], lane, tx, ty,
                                              f"round 13 counter-push: our surviving {styp or 'unit'} at ({su['x']:.0f}, {su['y']:.0f}) in the {lane} lane, nothing of theirs on "
                                              f"our half, elixir {elixir:.1f}: {n} {'behind' if ranged else 'in front of'} it turns the defence into a push",
                                              "round13_counter", win, frame_scale)], elixir, opp_est)

    # (d) double elixir: the two-lane cap spread becomes one coordinated pair in the quiet lane
    if double and cap_play and len(plan) >= 2 and len({p.get("lane") for p in plan}) == 2:
        lane = other(read) if read else (plan[0].get("lane") or "right")
        if lane in blocked and other(lane) not in blocked:
            lane = other(lane)
        front, back = sorted(plan[:2], key=lambda p: 0 if card_role(p.get("card")) in ("melee", "tank_killer", "surround_melee", "tank") else 1)
        fx, fy = LANE_X[lane], MY_TOWER_Y - 100
        bx, by = staggered_x(fx, lane, stagger_tiles(opp)), MY_TOWER_Y - 60
        try:
            fx, fy = cl.safe_target(front["card"], fx, fy, kb)
            bx, by = cl.safe_target(back["card"], bx, by, kb)
        except Exception:       # noqa: BLE001
            pass
        memory["push_lane"] = lane
        return _finish_r8([_r8_mkplay(front["slot"], front["card"], float(front.get("cost") or 0), lane, fx, fy,
                                      f"elixir {elixir:.1f} at the cap in double elixir; round 13: {front['card']} and {back['card']} together in the {lane} lane "
                                      f"(one coordinated push, not one card per lane)", "round13_de_pair", win, frame_scale),
                           _r8_mkplay(back["slot"], back["card"], float(back.get("cost") or 0), lane, bx, by,
                                      f"{back['card']} behind {front['card']} in the {lane} lane (round 13 double-elixir pair)", "round13_de_pair", win, frame_scale)],
                          elixir, opp_est)
    return out


# ---- round 15 (improver cycle 9): behind on crowns, the win condition goes at the WEAKER enemy princess tower.
# Damage proxy over the recorded matches (63 live Giant plays with the lane tower alive, enemy tower hp lost in the 25 s after): the damage does
# not depend on the target (mean 454 into towers > 1500 hp, 490 at 800-1500, 344 at <= 800; weaker-tower lane 388 vs stronger 429), so the chance
# that one push TAKES the tower falls with its hp: 2 of 7 pushes into towers <= 800 hp, 2 of 11 at 800-1500, 2 of 45 above 1500. Behind on crowns
# only a crown helps, yet every rule except the chase Giant picked its lane by the opponent's pressure (234919_m1 126.8 s: 0-1 down, enemy towers
# 460 / 1890, the round 8 starvation Giant went at the 1890 tower; 23 recorded behind-at-100 s phases, the chase Giant fired 0 times live).
R15_WEAK_RATIO = 0.6          # the weaker tower is at most this fraction of the stronger one (towers read as fractions)
R15_LANE_CROWD = 2            # ... and fewer than this many fresh enemy units are on our half in its lane (the defence there owns the elixir)


def round15_overlay(state: dict, kb: dict, frame_scale: float, memory: dict, out: dict) -> dict:
    """Behind on crowns: a win-condition play aimed at the stronger enemy princess tower is moved to the weaker one's lane (see R15_WEAK_RATIO)."""
    if out.get("action") != "play" or cl is None:
        return out
    win = state.get("window")
    if not win:
        return out
    now = float(state.get("t") or 0)
    r5 = memory.get("r5")
    if not r5 or not isinstance(r5.get("tw"), dict):
        return out
    try:
        c_us, c_them = r5_crowns(r5, now)
    except Exception:       # noqa: BLE001
        return out
    if c_us >= c_them:
        return out
    towers = state.get("towers") or {}
    el, er = towers.get("enemy_left"), towers.get("enemy_right")
    if not isinstance(el, (int, float)) or not isinstance(er, (int, float)) or el <= 0.02 or er <= 0.02:
        return out
    weak, strong = ("left", "right") if el < er else ("right", "left")
    w_hp, s_hp = min(el, er), max(el, er)
    if w_hp > R15_WEAK_RATIO * s_hp:
        return out
    units = [u for u in (state.get("enemy_units") or []) if isinstance(u.get("x"), (int, float)) and isinstance(u.get("y"), (int, float))]
    if weak in {lane_of(b["x"]) for b in live_buildings(units)}:
        return out                                      # rule 6: never into a live enemy building
    crowd = [u for u in units if not u.get("stale") and not is_ghost(u) and u["y"] >= RIVER_Y and lane_of(u["x"]) == weak]
    if len(crowd) >= R15_LANE_CROWD:
        return out
    plan = out.get("plan") or [out]
    changed = False
    new_plan = []
    for p in plan:
        why = p.get("why") or ""
        if (p.get("lane") == strong and _r8_is_wc(p.get("card"), kb) and card_role(p.get("card")) == "tank"
                and "surviving" not in why and "Mega Knight" not in why and "locked on the tower" not in why):
            try:
                col, row, src = cl._push_tile(cl.profile(p["card"], kb), weak)
                col, row = cl.clear_tile(col, row)
                tx, ty = cl.tile_xy(col, row)
            except Exception:       # noqa: BLE001
                new_plan.append(p)
                continue
            q = dict(p)
            q["lane"] = weak
            q["to_frame"] = to_frame(tx, ty, win, frame_scale)
            q["to_ref"] = [round(tx), round(ty)]
            q["why"] = (f"round 15 behind on crowns ({c_us}-{c_them}): {p['card']} moved to the {weak} lane, the weaker enemy tower "
                        f"({w_hp:.0%} vs {s_hp:.0%}: one push takes it far more often) at {src}; was: " + why)
            q["rule"] = "round15_weak_tower"
            new_plan.append(q)
            changed = True
            tr = memory.get("tank")
            if tr is not None and tr.get("card") == p.get("card"):
                tr["lane"] = weak
            if memory.get("push_lane") == strong:
                memory["push_lane"] = weak
        else:
            new_plan.append(p)
    if not changed:
        return out
    res = dict(out)
    res.update({k: v for k, v in new_plan[0].items() if k in ("lane", "to_frame", "to_ref", "why", "rule", "slot", "card", "cost", "from_frame")})
    res["plan"] = new_plan
    return res


R16_OPEN_S = 10.0             # round 16 (234249_m1 3.4 s Knight + 4.5 s Archers at Tombstone skeletons on THEIR half; the sim still sent a Knight at 3.1 s
                              #  at an untyped track at y 342; 233247_m3 9.0 s, 235921_m3 6.2 s the same at y 338 / 315-360): in the first R16_OPEN_S
                              #  seconds a troop answer needs an enemy unit of that lane past the river (y >= RIVER_Y)
R16_CROSS_Y = RIVER_Y - 10     # 'crossed' = on the bridge or past it (a unit at y 380 is on the bridge; spawns / first tracks seen at y 315-360)
R16_SPAWN_PX = 75.0           # an uncrossed enemy unit this close to an enemy building (or a still, building-like untyped unit) on their half is its spawn
R16_STILL_AGE_S = 2.0         # an untyped unit counts as a building once it is this old and not moving (a fresh deploy stands ~1 s: 234249_m1 Goblins at
                              #  7.97 s), or once the recorder's coarse archetype said building (sticky per track: it flips back, track 1 at 3.42 s)
R16_STILL_SPEED = 1.0           # px/s
R16_SWARM_RES_S = 60.0        # round 16 (234919_m1 21-31 s, 235921_m2 11-23 s: the first swarm push met 0.2-2.1 elixir): until the first swarm push has
                              #  crossed, a non-urgent single-target troop answer keeps the cost of the splash card in hand when the opponent has shown swarm cards
R16_SWARM_SHOWN = {"Goblins", "Minions", "Skeleton Army", "Goblin Gang", "Minion Horde", "Bats", "Tombstone", "Skeletons", "Goblin Hut", "Furnace",
                   "Spear Goblins"}
R16_TOWER_OK = 0.7            # ... only while the lane tower is at or above this ...
R16_AT_TOWER_Y = MY_TOWER_Y - GENERIC_TOWER_Y     # ... and no unit of the lane is this deep (435)
R16_HURT_RATE = 80.0          # ... and the lane tower is not losing this many hp/s


def _r16_buildingish(u: dict, sticky: set | None = None) -> bool:
    """An enemy building on their half: typed as one, or an untyped unit that does not move (speed < R16_STILL_SPEED) and either the recorder's coarse
    archetype says building or it is R16_STILL_AGE_S old. Sticky per track while it stays untyped (the coarse read flips: 234249_m1 track 1 at 3.42 s);
    the coarse read alone is not enough (234249_m1 track 6, a Goblins pack walking at 2-46 px/s, read 'building' at 7.65-8.25 s)."""
    if u.get("stale") or not isinstance(u.get("y"), (int, float)) or u["y"] >= RIVER_Y:
        return False
    if is_building_type(u.get("type")):
        return True
    if u.get("type"):
        return False
    tid = u.get("track_id")
    if sticky is not None and tid is not None and tid in sticky:
        return True
    vx, vy = u.get("vx"), u.get("vy")
    still = isinstance(vx, (int, float)) and isinstance(vy, (int, float)) and math.hypot(vx, vy) < R16_STILL_SPEED
    if still and ((u.get("coarse") or {}).get("archetype") == "building" or float(u.get("age_s") or 0.0) >= R16_STILL_AGE_S):
        if sticky is not None and tid is not None:
            sticky.add(tid)
        return True
    return False


def round16_overlay(state: dict, kb: dict, frame_scale: float, memory: dict, out: dict) -> dict:
    """Round 16: (a) no troop answer in the first R16_OPEN_S seconds to a lane whose enemies have not crossed the river; (b) never an answer (troop or
    spell) to the spawns of an enemy building still on their half; (c) the first swarm push of a swarm deck meets the splash card: a non-urgent
    single-target troop answer that would leave less than the splash card's cost is held until that push has crossed (or R16_SWARM_RES_S)."""
    now = float(state.get("t") or 0)
    r16 = memory.get("r16")
    if r16 is None or r16.get("match") != state.get("match") or now < r16.get("t", 0.0) - 5.0:
        r16 = memory["r16"] = {"match": state.get("match"), "swarm_t": None, "t": now, "blds": set()}
    r16["t"] = now
    units = [u for u in (state.get("enemy_units") or []) if isinstance(u.get("x"), (int, float)) and isinstance(u.get("y"), (int, float))]
    sticky = r16.setdefault("blds", set())
    blds = [u for u in units if _r16_buildingish(u, sticky)]
    bids = {id(u) for u in blds}
    live = [u for u in units if not u.get("stale") and not is_ghost(u) and not is_building_type(u.get("type")) and id(u) not in bids]
    for ln in ("left", "right"):
        if r16["swarm_t"] is None and _r13_swarm([u for u in live if u["y"] >= RIVER_Y and lane_of(u["x"]) == ln]):
            r16["swarm_t"] = now
    if out.get("action") != "play":
        return out
    plan = out.get("plan") or [out]
    towers = state.get("towers") or {}
    rates = state.get("hp_loss_rate") or {}
    elixir = float(out.get("elixir") if isinstance(out.get("elixir"), (int, float)) else state.get("elixir") or 0.0)
    el_after = elixir - sum(float(p.get("cost") or 0.0) for p in plan)
    r5 = memory.get("r5") or {}
    shown = set(r5.get("types") or ()) & R16_SWARM_SHOWN
    hand = [h.get("card") for h in (state.get("hand") or []) if h.get("state") == "card" and h.get("card")]
    planned = {p.get("card") for p in plan}
    splash = [(float((kb.get("cards", {}).get(c) or {}).get("cost") or 3.0), c) for c in hand if _r13_splash(c) and c not in planned]
    keep, why = [], []
    for p in plan:
        ln, card = p.get("lane"), p.get("card")
        if ln not in ("left", "right") or _r8_is_wc(card, kb):
            keep.append(p)
            continue
        grp = [u for u in live if u["y"] >= THREAT_Y and lane_of(u["x"]) == ln]
        if not grp:
            keep.append(p)              # not an answer to units (cap / tempo / counter-push play)
            continue
        crossed = any(u["y"] >= R16_CROSS_Y for u in grp)
        spell = is_spell_card(card)
        if not crossed and blds and all(any(math.hypot(u["x"] - b["x"], u["y"] - b["y"]) <= R16_SPAWN_PX for b in blds) for u in grp):
            why.append(f"{card}: the {len(grp)} unit(s) in the {ln} lane are the spawns of a building on their half (y {min(u['y'] for u in grp):.0f}); "
                       f"the tower handles them once they cross")
            continue
        if not spell and not crossed and now < R16_OPEN_S:
            why.append(f"{card}: opening ({now:.1f} s), nothing in the {ln} lane has crossed the river yet (deepest y {max(u['y'] for u in grp):.0f} < {R16_CROSS_Y})")
            continue
        tw = towers.get("your_" + ln)
        if (not spell and not _r13_splash(card) and shown and splash and r16["swarm_t"] is None and now < R16_SWARM_RES_S
                and not _r13_swarm(grp) and el_after < splash[0][0] and isinstance(tw, (int, float)) and tw >= R16_TOWER_OK
                and float(rates.get("your_" + ln) or 0.0) < R16_HURT_RATE and not any(u["y"] >= R16_AT_TOWER_Y for u in grp)):
            why.append(f"{card} would leave {el_after:.1f} elixir; the opponent has shown {', '.join(sorted(shown))} and its first swarm push has not come: "
                       f"keep {splash[0][0]:.0f} for {splash[0][1]} ({ln} tower {tw:.0%}, group not at the tower)")
            continue
        keep.append(p)
    if len(keep) == len(plan):
        return out
    if not keep:
        return {"action": "hold", "why": "round 16: " + "; ".join(why), "opponent_est": out.get("opponent_est"), "rule": "round16_hold"}
    res = _finish_r8(keep, elixir, out.get("opponent_est"))
    res["why"] = (res.get("why") or "") + " | round 16 dropped: " + "; ".join(why)
    return res


# ---- DRAFT / play-everything (draft agent, 2026-11-27; evidence: notes/improvement_log.md 2026-11-27 entry) --------------------------------------
# The drafted deck never reached the advisor: in 203539_m1 (Triple Draft: Mega Minion, Electro Wizard, Mother Witch, Prince + Arrows, Skeletons, Spear Goblins,
# Rocket) the hand reader called cards 'Skeleton Army' and 'Goblin Barrel' (neither drafted) and left the rest unnamed, and play.py guessed unnamed slots
# from the LADDER deck (state/deck_applied.json). The runner now writes state/draft_deck.json; draft_inputs uses it for the next match: names outside the
# deck are misreads (resolved by the read cost or dropped to 'unnamed'), unnamed slots are named when the read cost (or the cards not in hand) leave
# exactly one drafted card, and the deck is given to the cycle tracker and cardlogic's DeckModel (win condition and roles known from the first second).
# draft_overlay: the round 8 opening hold leaked 1.5-6 elixir per logged draft match (all of the simulated leak): at the real cap the bot now plays a
# card IN THE BACK (heavy tank behind the princess tower, else the cheapest troop behind it), and any later hold at the cap (9.0 in double elixir)
# plays a troop in the back / a building at the centre tile instead of leaking; a spell stuck in hand for DRAFT_DEAD_SPELL_S is cycled by
# cardlogic.dead_slot_play (its own targeting) once its cost + 2 is in the bar. No spell is cast by the cap rule.
DRAFT_DECK_PATH = ROOT / "state" / "draft_deck.json"
DRAFT_DECK_MAX_AGE_S = 480.0     # the deck file binds only to a match first seen within this long after the draft (a draft match follows at once)
DRAFT_REJECT_NAMES = 3           # this many distinct confident hand names outside the drafted deck in one match: it is not the draft match, ignore it
R19_OPENING_CAP_ALL = True       # round 19: the opening-at-the-cap play also in non-draft matches (see draft_overlay)
R32_OPENING_ONE = True           # round 32 (2026-12-08): at most one such opener before the first enemy deploy (False: as before)
DRAFT_CAP = 9.6                  # 'at the cap' for the play-everything net (the bar reads 9.93 when full)
DRAFT_CAP_DOUBLE = 9.0           # ... in double elixir (refill 0.71/s: 9.0 -> 10 in 1.4 s, the executor needs ~1 s per batch)
DRAFT_DEAD_SPELL_S = 90.0        # a spell that has sat in hand this long is cycled (2 x the R7 dead-slot time)
DRAFT_NET_ALL_MATCHES = False    # True: the cap net also runs in matches without a drafted deck (ladder); off until a live check
DRAFT_BACK_ROW = 27.0            # tile row behind our princess towers (cardlogic: 'heavy tank in the back')
_DRAFT_FILE: dict = {}           # module cache: {"mtime", "doc", "bound": match key}


def _draft_cost(name: str | None, kb: dict) -> float | None:
    if not name:
        return None
    c = (kb.get("cards", {}).get(name) or {}).get("cost")
    if c is None and cl is not None:
        try:
            c = cl.cost_of(name, kb)
        except Exception:       # noqa: BLE001
            c = None
    return float(c) if isinstance(c, (int, float)) else None


def load_draft_deck(state: dict, now_wall: float | None = None) -> list | None:
    """The drafted deck for this state: state['draft_deck'] when the caller gives it (simulator, tests; None = no draft), else state/draft_deck.json when
    it was written at most DRAFT_DECK_MAX_AGE_S before the first state of this match it is used for (bound to that match key afterwards)."""
    if "draft_deck" in state:
        d = state.get("draft_deck")
        return [c for c in d if c] if isinstance(d, (list, tuple)) and len(d) >= 4 else None
    import os
    import time as _time
    try:
        mt = os.path.getmtime(DRAFT_DECK_PATH)
    except OSError:
        return None
    if _DRAFT_FILE.get("mtime") != mt:
        try:
            doc = json.loads(DRAFT_DECK_PATH.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        _DRAFT_FILE.clear()
        _DRAFT_FILE.update({"mtime": mt, "doc": doc, "bound": None})
    doc = _DRAFT_FILE.get("doc") or {}
    deck = [c for c in (doc.get("deck") or []) if c]
    if len(deck) < 4:
        return None
    key = (state.get("run"), state.get("match"))
    if _DRAFT_FILE.get("bound") is not None:
        return deck if _DRAFT_FILE["bound"] == key else None
    now_wall = float(state.get("wall") or _time.time()) if now_wall is None else now_wall
    if 0 <= now_wall - float(doc.get("wall") or 0) <= DRAFT_DECK_MAX_AGE_S:
        _DRAFT_FILE["bound"] = key
        return deck
    return None


def draft_inputs(state: dict, kb: dict, memory: dict) -> tuple[dict, dict]:
    """(state, kb) with the drafted deck applied (see the block comment above); unchanged when there is no drafted deck for this match."""
    if state.get("status") != "ok" or not state.get("in_match"):
        return state, kb
    deck = load_draft_deck(state)
    if not deck:
        return state, kb
    dm = memory.get("draft")
    if dm is None or dm.get("match") != state.get("match"):
        dm = memory["draft"] = {"match": state.get("match"), "foreign": set(), "rejected": False, "resolved": 0, "dropped": 0}
    if dm["rejected"]:
        return state, kb
    norm = {card_key(c): c for c in deck}
    costs = {c: _draft_cost(c, kb) for c in deck}
    hand = list(state.get("hand") or [])
    for h in hand:
        nm = h.get("card") if h.get("state") == "card" else None
        if nm and card_key(nm) not in norm and isinstance(h.get("name_conf"), (int, float)) and h["name_conf"] >= 0.8:
            rc = h.get("cost")
            if not (isinstance(rc, (int, float)) and _draft_cost(nm, kb) is not None and abs(float(rc) - _draft_cost(nm, kb)) >= 0.99):
                dm["foreign"].add(nm)
    if len(dm["foreign"]) >= DRAFT_REJECT_NAMES:
        dm["rejected"] = True              # confident names that are not in the drafted deck: this is another deck (a ladder match after the draft)
        return state, kb
    named_in_hand = {norm[card_key(h["card"])] for h in hand if h.get("state") == "card" and h.get("card") and card_key(h["card"]) in norm}
    new_hand = []
    for h in hand:
        if h.get("state") != "card":
            new_hand.append(h)
            continue
        nm = h.get("card")
        if nm and card_key(nm) in norm:
            new_hand.append({**h, "card": norm[card_key(nm)]} if norm[card_key(nm)] != nm else h)
            continue
        rc = h.get("cost")
        rc = float(rc) if isinstance(rc, (int, float)) and not isinstance(rc, bool) and 1 <= rc <= 10 else None
        cands = [c for c in deck if c not in named_in_hand and (rc is None or (costs.get(c) is not None and abs(costs[c] - rc) < 0.5))]
        if len(cands) == 1:
            dm["resolved"] += 1
            named_in_hand.add(cands[0])
            new_hand.append({**h, "card": cands[0], "draft_guess": True, "draft_was": nm,
                             "cost": h.get("cost") if h.get("cost") is not None else costs.get(cands[0])})
        elif nm:
            dm["dropped"] += 1
            new_hand.append({**h, "card": None, "draft_dropped_name": nm, "draft_candidates": cands})      # not a drafted card: played by its read cost, never by the wrong name
        else:
            new_hand.append({**h, "draft_candidates": cands})
    st = dict(state, hand=new_hand, draft_deck=list(deck))
    if not st.get("deck"):
        st["deck"] = list(deck)
    kb2 = dict(kb, your_deck_inferred=list(deck)) if len(deck) == 8 else kb
    return st, kb2


def _draft_lane(state: dict) -> str:
    """The lane for a back play: away from enemies on our half, else opposite the opponent's last deploy, else left."""
    en = [u for u in (state.get("enemy_units") or []) if isinstance(u.get("x"), (int, float)) and isinstance(u.get("y"), (int, float))
          and not u.get("stale") and u["y"] >= THREAT_Y]
    if en:
        return other(lane_of(en[0]["x"]))
    lx = (state.get("opponent") or {}).get("last_deploy_x")
    return other(lane_of(lx)) if isinstance(lx, (int, float)) else "left"


def draft_overlay(state: dict, kb: dict, frame_scale: float, memory: dict, out: dict) -> dict:
    """Play-everything net (see the block comment above draft_inputs). Only turns a HOLD into a play; never touches a planned play."""
    if out.get("action") == "play" or cl is None or state.get("status") != "ok" or not state.get("in_match"):
        return out
    nondraft = not state.get("draft_deck") and not DRAFT_NET_ALL_MATCHES
    if nondraft and not (R19_OPENING_CAP_ALL and out.get("rule") == "round8_hold" and "opening hold" in str(out.get("why") or "")):
        return out              # draft matches only: on the 71 archived (mostly ladder) matches the net answered big hits slower (median 1.21 -> 2.00 s)
        # round 19 (coordinator, live 20261127-163128_m3 / m4: the opening hold sat at 10.0 elixir from ~6 s to 20.4 s, ~5 elixir leaked): the
        # opening-at-the-cap branch (cheapest LIGHT troop behind the princess tower) also runs in non-draft matches; the later hold-at-cap branches
        # stay draft-only
    elixir, hand, win = state.get("elixir"), state.get("hand") or [], state.get("window")
    if elixir is None or len(hand) < 4 or not win:
        return out
    elixir = float(elixir)
    now = float(state.get("t") or 0)
    double = now >= DOUBLE_ELIXIR_S
    opening = out.get("rule") == "round8_hold" and "opening hold" in str(out.get("why") or "")
    cap = DRAFT_CAP_DOUBLE if double else DRAFT_CAP
    opp_est = out.get("opponent_est")
    slots = []
    for h in hand:
        if h.get("state") != "card":
            continue
        nm = h.get("card")
        c = _draft_cost(nm, kb) if nm else (float(h["cost"]) if isinstance(h.get("cost"), (int, float)) and 1 <= h["cost"] <= 10 else None)
        cands = h.get("draft_candidates") or []
        if c is None and not nm and cands and all(cl.profile(x, kb).kind in ("troop", "champion") and not cl.profile(x, kb).anywhere for x in cands):
            c = max(_draft_cost(x, kb) or 4.0 for x in cands)     # unread cost, but every drafted card it can be is a troop: safe in the back
        if c is None or c > elixir + 1e-9:
            continue
        slots.append({"slot": h["slot"], "name": nm, "cost": c, "prof": cl.profile(nm, kb) if nm else None})
    # (c) a spell stuck in hand: cycle it through cardlogic's dead-slot play once cost + 2 is in the bar (its own targeting; a utility spell may stay)
    since = (memory.get("r5") or {}).get("hand_since") or {}
    for s in slots:
        p = s["prof"]
        if nondraft or p is None or p.kind != "spell" or now - float(since.get(s["name"], now)) < DRAFT_DEAD_SPELL_S or elixir < s["cost"] + 2.0:
            continue
        try:
            towers = state.get("towers") or {}
            res = cl.dead_slot_play(s["name"], {"elixir": elixir, "reserve": 2.0, "lane": _draft_lane(state), "kb": kb,
                                                "enemies": [u for u in (state.get("enemy_units") or []) if isinstance(u.get("y"), (int, float))],
                                                "safe": True, "waited_s": now - float(since.get(s["name"], now)), "enemy_tower_xy": ENEMY_TOWER_XY,
                                                "tower_hp": {"left": towers.get("enemy_left"), "right": towers.get("enemy_right")}, "predict": predict,
                                                "lead_s": 0.4})
        except Exception:       # noqa: BLE001
            res = None
        if res is not None:
            return _finish_r8([_r8_mkplay(s["slot"], s["name"], s["cost"], res["lane"], res["x"], res["y"],
                                          f"draft play-everything: {res['why']} (in hand {now - float(since.get(s['name'], now)):.0f} s)", "draft_dead_spell",
                                          win, frame_scale)], elixir, opp_est)
    if elixir < cap:
        return out
    # (a) opening at the real cap / (b) any later hold at the cap: a card in the back instead of leaking
    lane = _draft_lane(state)
    troops = [s for s in slots if s["prof"] is not None and s["prof"].kind in ("troop", "champion") and not s["prof"].anywhere
              and not (s["prof"].is_wincon and s["prof"].fast)]
    heavy = [s for s in troops if s["prof"].unit_kind == "wc_heavy"]
    pick, where = None, ""
    light = [s for s in troops if s["prof"].unit_kind != "wc_heavy"]
    if nondraft:
        light = [s for s in light if not s["prof"].is_wincon and s["prof"].cost <= 4]
        if not light:
            return out
        heavy, troops = [], light
    if heavy and not (opening and light):
        # mid-match: the tank walks from the back while the bar refills (support follows at the river, rule 1e). Not as the opener while a cheap troop
        # is in hand: the sim (71 matches) answered big hits slower (median 1.21 -> 2.08 s) when 5+ elixir went into an opening tank
        pick = min(heavy, key=lambda s: s["cost"])
        where = "heavy win condition in the back (the tank walks while elixir refills)"
    elif troops:
        troops = light or troops
        pick = min(troops, key=lambda s: (s["cost"], 0 if ("mini_tank" in s["prof"].roles or "tank" in s["prof"].roles) else 1, s["slot"]))
        where = "cheapest troop behind the princess tower (keeps elixir moving, shows nothing at the bridge)"
    if pick is not None and nondraft and opening and R32_OPENING_ONE:
        # round 32 (notes/stuck_1600_report.md): one at-the-cap opener before the first enemy deploy, not two (the bar was empty when the first push landed)
        o1 = memory.get("r32_open")
        if not isinstance(o1, dict) or o1.get("match") != state.get("match") or now < float(o1.get("t", 0.0)):
            o1 = memory["r32_open"] = {"match": state.get("match"), "t": now, "n": 0}
        o1["t"] = now
        seen = (state.get("opponent") or {}).get("last_deploy_t") is not None or bool((state.get("opponent") or {}).get("deploys_seen"))
        if o1["n"] >= 1 and not seen:
            return out
        o1["n"] += 1
    if pick is not None:
        col, row = cl.clear_tile(float(cl.LANE_COL[lane]), DRAFT_BACK_ROW)
        tx, ty = cl.tile_xy(col, row)
        if pick["prof"].unit_kind == "wc_heavy":
            memory["tank"] = {"t": now, "lane": lane, "n": 0, "card": pick["name"]}      # rule 1e puts support behind it once it crosses
            memory["push_lane"] = lane
        tag = "opening at the cap" if opening else f"hold at the cap{' (double elixir)' if double else ''}"
        return _finish_r8([_r8_mkplay(pick["slot"], pick["name"], pick["cost"], lane, tx, ty,
                                      f"draft play-everything: {tag}, elixir {elixir:.1f} would leak; {pick['name']} ({pick['prof'].role}, cost {pick['cost']:g}): "
                                      f"{where} in the {lane} lane (was: {str(out.get('why') or '')[:90]})", "draft_cap_back", win, frame_scale)], elixir, opp_est)
    blds = [s for s in slots if s["prof"] is not None and s["prof"].kind == "building" and s["prof"].building_kind in ("defensive", "spawner")
            and not (0 <= now - float((memory.get("cl_bld") or {}).get(s["name"], -1e9)) < (s["prof"].lifetime or 30.0))]
    if blds and not opening:
        b = min(blds, key=lambda s: s["cost"])
        col, row = cl.clear_tile(7.0 if lane == "left" else 10.0, 20.5)
        tx, ty = cl.tile_xy(col, row)
        memory.setdefault("cl_bld", {})[b["name"]] = now
        return _finish_r8([_r8_mkplay(b["slot"], b["name"], b["cost"], lane, tx, ty,
                                      f"draft play-everything: hold at the cap, elixir {elixir:.1f} would leak; {b['name']} ({b['prof'].building_kind} building) at the "
                                      f"central tile as stored elixir", "draft_cap_building", win, frame_scale)], elixir, opp_est)
    unnamed = [s for s in slots if s["name"] is None and s["cost"] <= 5]
    if unnamed:
        u = min(unnamed, key=lambda s: s["cost"])
        tx, ty = cl.safe_target("Knight", *cl.tile_xy(float(cl.LANE_COL[lane]), DRAFT_BACK_ROW))
        return _finish_r8([_r8_mkplay(u["slot"], None, u["cost"], lane, tx, ty,
                                      f"draft play-everything: elixir {elixir:.1f} at the cap; unnamed card (read cost {u['cost']:g}) behind the {lane} princess tower",
                                      "draft_cap_unnamed", win, frame_scale)], elixir, opp_est)
    return out


# ---- round 18 (live round-17 matches 20261127-150658 m1-m3, user review; notes/improvement_log.md 'Round 18') ---------------------------------------
# (1) TRADE: the answer table picked Musketeer for a Mini P.E.K.K.A (m1 35.9 s, DECK_PREFS 'Mini P.E.K.K.A' -> ... Musketeer with Mini P.E.K.K.A and the
#     Goblin Cage in hand): 374 damage per hit one-shots a level-4 Musketeer (374 hp). trade_eval runs a small duel from the card data at the levels in
#     play (our account levels, the enemy at its assumed level clamped to the card's first level), with the drop distance, the deploy time and the
#     tower's fire; a defender that dies before destroying ~its cost (TRADE_BAD_FRAC) is replaced by the best trade in hand, and a ranged card with no
#     better partner goes BEHIND the tower so the tower is the attacker's nearest target.
# (2) KITE: one fixed centre tile (KITE_Y / placements 'def_skel_middle_*'): 19 of 27 live kites (70 %) landed after the attacker had the tower as its
#     nearest target (scratch live_kites.py on exec_log + archived tracks). kite_point picks the tile from the attacker's PREDICTED ground position
#     (badge + body offset, recorder velocity x latency), its sight and attack range, the towers that will cover the tile (only towers still standing),
#     and returns None when no tile pulls it any more (then a damage answer goes in front instead of a decoy).
# (3) ARROWS: the swarm gate counted badges (clump >= 3, >= 3 killed) but the recorder shows ~1 badge per swarm card (round 17), so a lone Minion Horde /
#     Skeleton Army badge never qualified; the R1 reserve then blocked a positive spell until the swarm was at the tower; the echo guard blocked typed
#     swarms. eff_killed counts units per card, a positive swarm trade skips the reserve and a pending troop answer, the echo guard is for untyped clumps.
# (4) SUPPORT: our win condition went alone: _advise returns at the first threat (any enemy past y 330 in either lane) before rule 1e, 1e needs a
#     detected friendly unit near the river (friendly badges are sparse) and 3 s, then cancels 6 s after the crossing; round 13's counter-push skips the
#     tank lane. round18_overlay adds a ranged card behind the win condition in ITS lane within R18_SUPPORT_MAX_S, replaces optional plays in the other
#     lane while the push is on, and casts a small spell on the defenders that meet it.
R18_TRADE = True
R18_KITE = True
R18_ARROWS = True
R18_SUPPORT = True
TRADE_BAD_FRAC = 0.75            # a defender that dies having destroyed less than this share of its own cost is a bad trade
TRADE_SWITCH_MARGIN = 1.5        # ... or another card in hand trades this many elixir better
R18_TOWER_DPS = 91.0             # our princess tower: 73 damage per 0.8 s (tower level 5 = the 1890 hp read on our towers; tools/fightsim.py tables). ASSUMPTION
R18_TOWER_ALIVE = 0.25           # the lane tower helps a duel only while it holds at least this fraction
R18_DEPLOY_S = 1.0               # deploy time of a troop (micro_rules); a building is targetable at once
R18_FIRST_HIT = 0.5              # first hit after this share of the hit speed once in range (load time; ASSUMPTION)
R18_HORIZON_S = 14.0
R18_SIGHT_T = 5.5                # sight range of a troop-targeting melee unit (data/micro_rules.json: 5.5 for Mini P.E.K.K.A, Prince, Valkyrie ...)
R18_BLD_SIGHT_T = 7.0            # a building-targeter looks this far for a building (Hog / Giant 7.5 less a margin)
R18_PULL_MARGIN_T = 1.0          # the decoy must be this much nearer than the tower when it lands
R18_TOWER_COVER_T = 7.0          # a princess tower covers a tile within this of its centre (range 7.5)
R18_KITE_LAND_S = 0.3            # drop -> the decoy is on the ground and targetable, on top of the drag latency
R18_SUPPORT_MIN_S = 0.8          # support behind our win condition from this long after it was played ...
R18_SUPPORT_MAX_S = 6.0          # ... until this long after (user: 'support within 6 s behind our Giant')
R18_SUPPORT_N = 2                # at most this many troop cards behind one win condition
R18_SUPPORT_LEFT2 = 2.0          # the second support card must leave this much elixir
R18_SUPPORT_BEHIND_T = 2.5       # tiles behind the win condition's estimated position
R18_PUSH_SPELL_S = 14.0          # a spell on the defenders until this long after the win condition was played
R18_PUSH_SPELL_REACH_T = 4.5     # enemy units this close to our win condition (estimated) are its defenders
R18_OPTIONAL_WORDS = ("pressure", "at the cap", "cap spread", "double-lane", "idle", "fallback", "cycle", "chip", "bridge spam", "bait")


def _r18_stats(name: str | None, ours: bool) -> dict | None:
    """Combat numbers of one unit of `name` at the level in play (ours: data/account_levels.json; theirs: the assumed enemy level clamped into the card's
    level table, e.g. an epic starts at level 6), or None without data."""
    if _STATS is None or not name:
        return None
    cs, levels, elv = _STATS
    try:
        c = cs.card(name)
    except Exception:          # noqa: BLE001
        return None
    if not c or not c.get("units"):
        return None
    u = c["units"][0]
    hp_t = u.get("hp") or {}
    keys = sorted(int(k) for k in hp_t if str(k).isdigit())
    if not keys:
        return None
    lv = int(levels.get(name, 4) if ours else elv)
    lv = min(max(lv, keys[0]), keys[-1])
    hp = hp_t.get(str(lv))
    dmg_t = u.get("damage") or {}
    dkeys = sorted(int(k) for k in dmg_t if str(k).isdigit())
    dmg = dmg_t.get(str(min(max(lv, dkeys[0]), dkeys[-1]))) if dkeys else None
    if hp is None:
        return None
    bld = c.get("type") == "building"
    return {"n": max(1, int(u.get("count") or 1)), "hp": float(hp), "dmg": float(dmg) if dmg else 0.0, "hit_s": float(u.get("hit_speed_s") or 1.0),
            "range": float(u.get("range_tiles") or (0.0 if bld else 0.8)), "speed": float(u.get("speed") or 0.0) / 60.0,
            "flying": bool(u.get("flying")), "air": bool(u.get("air")), "ground": bool(u.get("ground", True)), "bld_only": bool(u.get("buildings_only")),
            "splash": u.get("splash_radius_tiles") is not None, "building": bld, "cost": float(c.get("elixir") or 3)}


def trade_eval(card: str, attacker: str, dist_t: float | None = None, tower_dps: float = R18_TOWER_DPS) -> dict | None:
    """Round 18: a one-lane duel of our `card` (dropped `dist_t` tiles from the attacker) against one enemy `attacker` card, with the tower firing at the
    attacker throughout (`tower_dps`, 0 without tower help). Ranged defenders shoot while the attacker closes in, melee ones from contact; the attacker
    walks to our card at its speed when it targets it, hits it after its load time and then every hit_speed (single target: one body per hit; splash:
    every body). Returns survives, killed (attacker destroyed), frac (share of its hit points destroyed), value (= frac x its cost), lost (our elixir
    dead), trade (= value - lost) and bad (our card dead with value < TRADE_BAD_FRAC x its cost). None without data. Lateral geometry, retargeting,
    death spawns and shields are not modelled (labelled approximation, like tools/fightsim.py)."""
    d, a = _r18_stats(card, True), _r18_stats(attacker, False)
    if d is None or a is None:
        return None
    our_hits = (not d["bld_only"]) and d["dmg"] > 0 and ((a["flying"] and d["air"]) or (not a["flying"] and d["ground"]))
    their_hits = (not a["bld_only"] or d["building"]) and ((d["flying"] and a["air"]) or (not d["flying"] and a["ground"]))
    dist = float(dist_t if dist_t is not None else (4.0 if d["range"] >= 3.0 else 1.5))
    gap = max(dist, 0.0)
    hp_a = a["hp"] * a["n"]
    hp_a0 = hp_a
    bodies = [d["hp"]] * d["n"]
    dps_d = d["dmg"] / max(0.1, d["hit_s"])
    t, dt = 0.0, 0.05
    contact_t = None
    next_hit = None
    while t < R18_HORIZON_S and hp_a > 0 and any(b > 0 for b in bodies):
        # movement: the attacker closes in only when it targets our card; our troop walks to it once deployed (buildings stay)
        if their_hits and gap > a["range"] + 0.3:
            gap -= a["speed"] * dt
        if t >= R18_DEPLOY_S and not d["building"] and our_hits and gap > d["range"] + 0.3:
            gap -= d["speed"] * dt
        gap = max(gap, 0.0)
        alive = sum(1 for b in bodies if b > 0)
        firing = t >= (0.0 if d["building"] else R18_DEPLOY_S) and gap <= max(d["range"], 1.0) + 0.5
        if our_hits and firing:
            hp_a -= alive * dps_d * dt
        if firing or contact_t is not None:
            hp_a -= tower_dps * dt          # the tower joins once the fight is on (not from the drop: a far drop is no free tower time)
        if their_hits and gap <= a["range"] + 0.35:
            if contact_t is None:
                contact_t = t
                next_hit = t + R18_FIRST_HIT * a["hit_s"]
            if t >= next_hit:
                n_alive_a = max(1, math.ceil(max(hp_a, 0.0) / a["hp"]))
                for _ in range(n_alive_a):
                    if a["splash"]:
                        bodies = [b - a["dmg"] for b in bodies]
                    else:
                        i = next((k for k, b in enumerate(bodies) if b > 0), None)
                        if i is not None:
                            bodies[i] -= a["dmg"]
                next_hit += a["hit_s"]
        t += dt
    dead = sum(1 for b in bodies if b <= 0)
    frac = min(1.0, max(0.0, (hp_a0 - max(hp_a, 0.0)) / hp_a0))
    value = frac * a["cost"]
    lost = d["cost"] * dead / d["n"]
    survives = dead < d["n"]
    bad_frac = TRADE_BAD_FRAC
    if d["building"]:
        lost *= 0.5             # a building's job is the pull (and the Goblin Cage's Brawler fights on): half its cost counts as lost, the bar is half its cost
        bad_frac = 0.5
    return {"card": card, "attacker": attacker, "survives": survives, "killed": hp_a <= 0, "frac": round(frac, 3), "value": round(value, 2),
            "lost": round(lost, 2), "trade": round(value - lost, 2), "t": round(t, 2), "contact_s": None if contact_t is None else round(contact_t, 2),
            "bad": (not survives) and value < bad_frac * d["cost"], "ranged": d["range"] >= 3.0, "building": d["building"],
            "multi": d["n"] >= 2, "air": d["flying"], "can_hit": our_hits}


def _r18_ground_tile(u: dict) -> tuple[float, float]:
    return _tiles.ref_to_tile(float(u["x"]), float(u["y"]) + body_dy(u))


def _r18_rect(key: str) -> tuple[float, float, float, float]:
    c0, c1, r0, r1 = _tiles.TOWERS[key]
    return c0 - 0.5, c1 + 0.5, r0 - 0.5, r1 + 0.5


def _r18_dist_rect(p: tuple[float, float], key: str) -> float:
    x0, x1, y0, y1 = _r18_rect(key)
    return math.hypot(max(x0 - p[0], 0.0, p[0] - x1), max(y0 - p[1], 0.0, p[1] - y1))


def _r18_alive(towers: dict | None, lane: str) -> bool:
    f = (towers or {}).get("your_" + lane)
    return f is None or (isinstance(f, (int, float)) and f > 0.02)       # unread = assume standing (the phantom 'destroyed' latch, round 17)


def _r18_velocity(u: dict, st: dict | None, target: tuple[float, float], p: tuple[float, float]) -> tuple[float, float]:
    """Tiles per second: the recorder's vx / vy (trusted VELOCITY_TRUST), else the data speed straight at the target."""
    vx, vy = u.get("vx"), u.get("vy")
    if isinstance(vx, (int, float)) and isinstance(vy, (int, float)) and math.hypot(vx, vy) >= 5.0:
        return VELOCITY_TRUST * vx / _tiles.TILE_W, VELOCITY_TRUST * vy / _tiles.ROW_PITCH
    spd = (st or {}).get("speed") or 1.0
    dx, dy = target[0] - p[0], target[1] - p[1]
    n = math.hypot(dx, dy) or 1.0
    return spd * dx / n, spd * dy / n


def kite_point(u: dict, lane: str, lead_s: float, towers: dict | None = None, building: bool = False) -> dict | None:
    """Round 18: where a decoy (a cheap troop, or a building for a building-targeter) pulls the attacker `u` away from our `lane` tower. The attacker's
    ground position is predicted to the moment the decoy lands (lead_s + R18_KITE_LAND_S); every free tile of our half is scored and the tile must be in
    the attacker's sight and at least R18_PULL_MARGIN_T nearer than the tower it walks to (a melee unit attacks the nearest target; once it is in range of
    the tower it is locked). Score: princess towers still standing that cover the tile (the centre pull is covered by both, a pull toward the other
    princess tower when ours is gone), lateral pull toward the centre, closeness to the attacker. None when no tile qualifies (too late: a damage card
    answers instead). Fields: x, y, col, row, pred (predicted tile), margin (tower distance - decoy distance), cover, late (False)."""
    st = _r18_stats(u.get("type"), False)
    p0 = _r18_ground_tile(u)
    tkey = "own_" + lane if _r18_alive(towers, lane) else "own_king"
    x0, x1, y0, y1 = _r18_rect(tkey)
    tgt = ((x0 + x1) / 2.0, y0)
    v = _r18_velocity(u, st, tgt, p0)
    lead = max(0.0, lead_s) + R18_KITE_LAND_S
    p = (p0[0] + v[0] * lead, p0[1] + v[1] * lead)
    rng = (st or {}).get("range") or 1.0
    sight = R18_BLD_SIGHT_T if building or (st or {}).get("bld_only") else R18_SIGHT_T
    dtow = _r18_dist_rect(p, tkey)
    if dtow <= rng + 0.5:
        return None
    lane_col = _LANE_COL[lane]
    inward = 1.0 if lane == "left" else -1.0
    cover_keys = [k for k, ln in (("own_left", "left"), ("own_right", "right")) if _r18_alive(towers, ln)]
    centres = {}
    for k in cover_keys:
        r_ = _r18_rect(k)
        centres[k] = ((r_[0] + r_[1]) / 2.0, (r_[2] + r_[3]) / 2.0)
    best = None
    for ci in range(0, 35):
        col = 0.5 + 0.5 * ci
        for ri in range(0, 21):
            row = float(_tiles.FIRST_OWN_ROW) + 0.5 * ri
            if any(_r18_dist_rect((col, row), k) < 0.6 for k in ("own_left", "own_right", "own_king")):
                continue
            dd = math.dist(p, (col, row))
            if dd > sight - 0.5 or dd + R18_PULL_MARGIN_T > dtow:
                continue
            cover = sum(1 for k, c in centres.items() if math.dist((col, row), c) <= R18_TOWER_COVER_T)
            lateral = min(6.0, max(0.0, (col - lane_col) * inward))
            s = 2.0 * cover + 0.5 * lateral - 0.35 * dd - 0.1 * abs(row - 20.5)
            if best is None or s > best[0]:
                best = (s, col, row, dd, cover)
    if best is None:
        return None
    _, col, row, dd, cover = best
    x, y = _tiles.tile_to_ref(col, row)
    return {"x": round(x, 1), "y": round(y, 1), "col": col, "row": row, "pred": (round(p[0], 2), round(p[1], 2)), "margin": round(dtow - dd, 2),
            "cover": cover, "late": False}


def kite_judge(u: dict, lane: str, decoy_xy: tuple[float, float], land_s: float, towers: dict | None = None) -> dict:
    """Round 18 metric (tools/sim_round18.py and the live audit): walk the attacker from its ground tile toward the tower it attacks; after `land_s` the
    decoy at `decoy_xy` pulls it when it is in sight and nearer than the tower, before the attacker is in range of the tower. late = it reached the tower
    first (or never had the decoy in sight). margin = tower distance - decoy distance at landing."""
    st = _r18_stats(u.get("type"), False)
    p = list(_r18_ground_tile(u))
    tkey = "own_" + lane if _r18_alive(towers, lane) else "own_king"
    x0, x1, y0, y1 = _r18_rect(tkey)
    tgt = ((x0 + x1) / 2.0, y0)
    spd = math.hypot(*_r18_velocity(u, st, tgt, tuple(p))) or 1.0
    rng = (st or {}).get("range") or 1.0
    sight = R18_BLD_SIGHT_T if (st or {}).get("bld_only") else R18_SIGHT_T
    dec = _tiles.ref_to_tile(*decoy_xy)
    m0, t = None, 0.0
    while t <= 10.0:
        dd, dtw = math.dist(p, dec), _r18_dist_rect(tuple(p), tkey)
        if t >= land_s:
            if m0 is None:
                m0 = dtw - dd
            if dtw <= rng + 0.3:
                return {"late": True, "margin": round(m0, 2), "why": "in range of the tower first"}
            if dd <= sight and dd + 0.3 < dtw:
                return {"late": False, "margin": round(m0, 2), "why": "pulled"}
        dx, dy = tgt[0] - p[0], tgt[1] - p[1]
        n = math.hypot(dx, dy) or 1.0
        p[0] += dx / n * spd * 0.05
        p[1] += dy / n * spd * 0.05
        t += 0.05
    return {"late": True, "margin": round(m0 if m0 is not None else -9.0, 2), "why": "never in sight"}


def swarm_eff(units: list[dict], cards: dict) -> list[float]:
    """Round 18: units each badge stands for (a typed swarm card shows ~1 badge: ceil(tracks / units per card) x units per card, spread over its
    tracks; untyped 1)."""
    n = Counter(u.get("type") for u in units if u.get("type"))
    w = {}
    for t, k in n.items():
        cnt = card_unit_count(t, cards)
        w[t] = cnt * math.ceil(k / cnt) / k
    return [w.get(u.get("type"), 1.0) if u.get("type") else 1.0 for u in units]


def r18_engaged(card: str | None, group: list[dict]) -> dict | None:
    """The enemy unit our `card` will fight: the strongest typed unit of the group it can hit; when it can hit none of them, the strongest one that
    can hit it (the card is then useless against the group: a bad trade)."""
    hittable = [u for u in group if u.get("type") and can_hit(card, u.get("type")) is not False]
    if hittable:
        return r18_primary_attacker(hittable)
    return r18_primary_attacker([u for u in group if u.get("type") and can_hit(u.get("type"), card) is not False])


def r18_primary_attacker(group: list[dict]) -> dict | None:
    """The typed, non-building enemy unit of a group that out-damages the rest (hp x dps at its level), or None."""
    best, best_s = None, 0.0
    for u in group:
        t = u.get("type")
        if not t or is_building_type(t):
            continue
        st = _r18_stats(t, False)
        if st is None:
            continue
        s = st["hp"] * st["n"] * (st["dmg"] / max(0.1, st["hit_s"])) * st["n"]
        if s > best_s:
            best, best_s = u, s
    return best


def r18_trade_pick(pick_card: str, avail: dict, att: dict, lane: str, towers: dict | None, kb: dict, swarm_like: bool,
                   max_cost: float | None = None) -> tuple[str, dict, str] | None:
    """Round 18: (card, its trade_eval, placement 'kite' / 'front' / 'shield' / 'keep') when the picked defender is a bad trade against the primary
    attacker `att` (or another card in hand trades TRADE_SWITCH_MARGIN better); None to keep the pick. Candidates: affordable troops and buildings that can
    hit it (no spells, no building-only troops, no win condition tanks), each with the distance its usual placement leaves."""
    at = att.get("type")
    if not at:
        return None
    tf = (towers or {}).get("your_" + lane)
    tower = R18_TOWER_DPS if (tf is None or float(tf) >= R18_TOWER_ALIVE) else 0.0
    ag = _r18_ground_tile(att)
    rng_spot = _tiles.ref_to_tile(LANE_X[lane], RANGED_Y)
    d_ranged = max(0.5, math.dist(ag, rng_spot))

    both = _r18_alive(towers, "left") and _r18_alive(towers, "right")

    def ev(c: str):
        st = _r18_stats(c, True)
        if st is None:
            return None
        if st["bld_only"] or (cl is not None and card_role(c) == "tank"):
            return None
        if is_spell_card(c):
            return None
        dist = d_ranged if st["range"] >= 3.0 else 1.5
        kite = st["building"] or (st["n"] >= 2 and st["range"] < 3.0)
        return trade_eval(c, at, dist, tower * (2.0 if kite and both else 1.0))      # a centre pull is covered by both princess towers

    cur = ev(pick_card)
    if cur is None:
        return None
    pool = []
    for c, sl in avail.items():
        if c == pick_card:
            continue
        if swarm_like and c == "Mini P.E.K.K.A":
            continue
        if max_cost is not None and float(sl["cost"]) > max_cost + 1e-9:
            continue                        # R13: never more than the group's value + COST_SLACK (not against a tank)
        e = ev(c)
        if e is not None and not e["bad"] and (e["can_hit"] or e["building"]):
            pool.append((e["trade"] - 0.05 * float(sl["cost"]), c, e))
    pool.sort(key=lambda z: -z[0])
    best = pool[0] if pool else None
    if cur["bad"] or (best is not None and not cur["survives"] and best[2]["survives"]
                      and best[0] >= cur["trade"] - 0.05 * float(avail[pick_card]["cost"]) + TRADE_SWITCH_MARGIN):
        if best is not None:
            e = best[2]
            place = "kite" if (e["building"] or (e["multi"] and not e["ranged"])) else ("shield" if e["ranged"] and not att_is_ranged(at) else "front")
            return best[1], e, place
        if cur["bad"] and cur["ranged"] and tower > 0 and not att_is_ranged(at):
            # nothing better in hand: the ranged card goes behind the tower, which is then the attacker's nearest target (tower + card kill it)
            sh = trade_eval(pick_card, at, d_ranged + 2.0, tower)
            return pick_card, sh or cur, "shield"
    return None


def att_is_ranged(t: str | None) -> bool:
    st = _r18_stats(t, False)
    return bool(st and st["range"] >= 3.0)


def shield_xy(lane: str) -> tuple[float, float]:
    """Behind our lane princess tower (tile row 27.5, tower column): the tower stands between the attacker and the ranged card."""
    x, y = _tiles.tile_to_ref(_LANE_COL[lane], 27.5)
    return round(x, 1), round(y, 1)


def _r18_push_pos(push: dict, now: float) -> tuple[float, float]:
    """Estimated ground tile of our win condition: from its drop tile, walking up its lane at its data speed after the deploy time."""
    spd = (_r18_stats(push.get("card"), True) or {}).get("speed") or 0.75
    row = push["row"] - spd * max(0.0, now - push["t"] - R18_DEPLOY_S)
    return push["col"], row


def _r18_defensive(p: dict, enemies: list[dict]) -> bool:
    ln = p.get("lane")
    return ln in ("left", "right") and any(lane_of(u["x"]) == ln and u["y"] >= THREAT_Y for u in enemies)


def _r18_optional(p: dict, enemies: list[dict], kb: dict) -> bool:
    """A play that answers nothing: no enemy of its lane at or past the bridge, not a win condition, and a cap / pressure / idle / cycle reason."""
    if _r8_is_wc(p.get("card"), kb) or _r18_defensive(p, enemies) or is_spell_card(p.get("card")):
        return False
    w = (p.get("why") or "").lower()
    return any(k in w for k in R18_OPTIONAL_WORDS) or str(p.get("rule") or "").startswith(("generic", "round10", "draft", "fallback"))


def round18_overlay(state: dict, kb: dict, frame_scale: float, memory: dict, out: dict) -> dict:
    """Round 18: one-lane win-condition push. While our win condition (any rule played it) walks, a ranged card goes behind it in ITS lane from
    R18_SUPPORT_MIN_S to R18_SUPPORT_MAX_S after the drop (a second card if elixir allows), optional plays in the other lane are dropped for it, and a
    small spell hits the enemy units that meet it. Defence in the other lane keeps priority while that tower is under fire."""
    if not R18_SUPPORT or state.get("status") != "ok" or not state.get("in_match") or cl is None:
        return out
    elixir, hand, win = state.get("elixir"), state.get("hand") or [], state.get("window")
    if elixir is None or len(hand) < 4 or not win:
        return out
    elixir = float(elixir)
    now = float(state.get("t") or 0)
    r18 = memory.get("r18")
    if r18 is None or r18.get("match") != state.get("match") or now < r18.get("t", 0.0) - 5.0:
        r18 = memory["r18"] = {"match": state.get("match"), "t": now, "push": None}
    r18["t"] = now
    cards = kb["cards"]
    opp_est = out.get("opponent_est", (state.get("opponent") or {}).get("elixir_est"))
    enemies = [u for u in (state.get("enemy_units") or []) if not u.get("stale") and not is_ghost(u) and isinstance(u.get("x"), (int, float))
               and isinstance(u.get("y"), (int, float)) and not is_building_type(u.get("type"))]
    plan = list(out.get("plan") or []) if out.get("action") == "play" else []
    push = r18.get("push")
    if push is not None and not (0 <= now - push["t"] <= R18_PUSH_SPELL_S):
        push = r18["push"] = None
    if push is not None and not any(_r8_is_wc(p.get("card"), kb) for p in plan):
        lane = push["lane"]
        age = now - push["t"]
        slots = []
        used = {p.get("slot") for p in plan}
        for h in hand:
            nm = h.get("card") if h.get("state") == "card" else None
            if not nm or h.get("slot") in used:
                continue
            c = (cards.get(nm) or {}).get("cost")
            slots.append({"slot": h["slot"], "name": nm, "cost": float(c if c is not None else cl.cost_of(nm, kb))})
        new_plan = [p for p in plan if not (p.get("lane") == other(lane) and _r18_optional(p, enemies, kb))]
        dropped = [p for p in plan if p not in new_plan]
        el = elixir - sum(float(p.get("cost") or 0.0) for p in new_plan)
        rate_o = max(float(((memory.get("r8") or {}).get("rate") or {}).get(other(lane)) or 0.0),
                     float((state.get("hp_loss_rate") or {}).get("your_" + other(lane)) or 0.0))
        emergency = rate_o >= R10_RANGED_RATE and any(lane_of(u["x"]) == other(lane) and u["y"] >= RIVER_Y for u in enemies)
        col, row = _r18_push_pos(push, now)
        notes = []
        if (push["n"] < R18_SUPPORT_N and R18_SUPPORT_MIN_S <= age <= R18_SUPPORT_MAX_S and not emergency
                and not any(p.get("lane") == lane and not is_spell_card(p.get("card")) for p in new_plan)):
            cands = []
            for sl in slots:
                pr = cl.profile(sl["name"], kb)
                if pr.kind not in ("troop", "champion") or _r8_is_wc(sl["name"], kb) or pr.buildings_only:
                    continue
                st = _r18_stats(sl["name"], True)
                ranged = (st["range"] >= 3.0) if st else ("ranged_dps" in (pr.roles or ()))
                splash = bool(st and st["splash"])
                dps = (st["dmg"] / max(0.1, st["hit_s"]) * st["n"]) if st else 50.0
                # round 26: ranged splash first (359 Battle Rams: Bomber behind it 946 hp of tower, Valkyrie 849, alone 766, Musketeer 747, Knight 720)
                cands.append(((-1 if (ranged and splash and R26_GATE) else 0 if ranged else (1 if splash else 2)), -dps / max(1.0, sl["cost"]), sl, ranged))
            cands.sort(key=lambda z: (z[0], z[1]))
            floor = 0.0 if push["n"] == 0 else R18_SUPPORT_LEFT2
            regen = 2.0 / 2.8 if now >= DOUBLE_ELIXIR_S else 1.0 / 2.8
            pick = None
            for k, (_, _, sl, ranged) in enumerate(cands):
                if sl["cost"] <= el - floor + 1e-9:
                    # a better (earlier-ranked) card that is affordable before the window ends is worth a short wait at the start
                    top = cands[0][2] if cands else None
                    if (k > 0 and top is not None and age < 3.0 and push["n"] == 0
                            and age + (top["cost"] - el) / regen <= R18_SUPPORT_MAX_S - 0.5):
                        pick = None
                        break
                    pick = (sl, ranged)
                    break
            if pick is not None:
                sl, ranged = pick
                inward = 1.0 if lane == "left" else -1.0
                srow = min(27.0, max(_tiles.FIRST_OWN_ROW + 0.5, row + R18_SUPPORT_BEHIND_T))
                scol = _LANE_COL[lane] + (1.5 * inward if ranged else 0.5 * inward)
                scol, srow = cl.clear_tile(scol, srow)
                tx, ty = cl.tile_xy(scol, srow)
                tx, ty = cl.safe_target(sl["name"], tx, ty, kb)
                new_plan.append(_r8_mkplay(sl["slot"], sl["name"], sl["cost"], lane, tx, ty,
                                           f"round 18 support: our {push['card']} in the {lane} lane ({age:.1f} s after it was played, about tile row {row:.1f}): "
                                           f"{sl['name']} {R18_SUPPORT_BEHIND_T:g} tiles behind it in the same lane ({'ranged' if ranged else 'support'}), elixir "
                                           f"{el:.1f} -> {el - sl['cost']:.1f}", "r18_support", win, frame_scale))
                el -= sl["cost"]
                push["n"] += 1
                tr = memory.get("tank")
                if tr is not None and tr.get("lane") == lane:
                    tr["n"] = tr.get("n", 0) + 1
                notes.append("support")
        if push["spell"] == 0 and age <= R18_PUSH_SPELL_S and row <= _tiles.FIRST_OWN_ROW + 2 and not any(is_spell_card(p.get("card")) for p in new_plan):
            near = [u for u in enemies if math.dist(_r18_ground_tile(u), (col, row)) <= R18_PUSH_SPELL_REACH_T and u["y"] <= RIVER_Y + 60]
            if near:
                lead = min(MAX_LEAD_S, max(0.0, float(state.get("age_s") or 0.0)) + float(state.get("drag_s", DRAG_LATENCY_S)))
                best = None
                for sl in slots:
                    if sl["name"] not in SPELLS or sl["cost"] > el + 1e-9 or any(p.get("slot") == sl["slot"] for p in new_plan):
                        continue
                    pl = plan_spell(sl["name"], near, cards, lead)
                    if pl is None:
                        continue
                    if sl["name"] == "Arrows":
                        good = (pl.get("eff_killed", 0) >= 3 or pl.get("swarm")) and pl["value"] >= pl["cost"] - 0.5
                    else:
                        good = pl["value"] >= pl["cost"] - 0.5 and (pl["n"] >= 2 or pl["value"] >= pl["cost"] + 1.0)
                    if good and (best is None or pl["value"] - pl["cost"] > best[1]["value"] - best[1]["cost"]):
                        best = (sl, pl)
                if best is not None:
                    sl, pl = best
                    new_plan.append(_r8_mkplay(sl["slot"], sl["name"], sl["cost"], lane, pl["x"], pl["y"],
                                               f"round 18 push spell: {pl['n']} enemy unit(s) meeting our {push['card']} in the {lane} lane: {sl['name']} aimed "
                                               f"{pl['lead_s']:.2f} s ahead (elixir value {pl['value']:.1f} for {pl['cost']})", "r18_push_spell", win, frame_scale))
                    new_plan[-1]["aim"] = {k: pl[k] for k in ("x", "y", "now_x", "now_y", "lead_s", "n", "killed", "value")}
                    el -= sl["cost"]
                    push["spell"] = 1
                    notes.append("spell")
        if notes or dropped:
            if not new_plan:
                return {"action": "hold", "why": f"round 18: optional play in the {other(lane)} lane dropped while our {push['card']} pushes the {lane} lane",
                        "opponent_est": opp_est, "rule": "r18_hold"}
            res = _finish_r8(new_plan, elixir, opp_est)
            if dropped:
                res["why"] = (res.get("why") or "") + f" | round 18 dropped {', '.join(str(p.get('card')) for p in dropped)} in the {other(lane)} lane (one-lane push)"
            out = res
            plan = new_plan
    for p in plan:
        if _r8_is_wc(p.get("card"), kb) and p.get("lane") in ("left", "right"):
            c, r = _tiles.ref_to_tile(*(p.get("to_ref") or [LANE_X[p["lane"]], MY_TOWER_Y - 100]))
            r18["push"] = {"t": now, "lane": p["lane"], "card": p.get("card"), "col": c, "row": r, "n": 0, "spell": 0}
    return out


# ==== ROUND 19 (2026-11-27): every card by its data; buildings answer building-targeting win conditions ====================================
# User: 'it won't defend a Giant with Goblin Cage (or Goblin Hut, Tombstone, Cannon, Tesla, Inferno Tower, Bomb Tower ...)'. Cause (exec_log x the
# reconstructed hand, 20261127-150658_m1 / 113245_m1, and a replay of every logged Giant with a building injected into the hand, tools/sim_round19.py):
# (1) the building's elixir was gone when the Giant crossed: Arrows on its escort (113245_m1 10.0 s, '5 enemy units (Giant)'), Skeletons on an
#     Archer, Mini P.E.K.K.A ... and once at 3 elixir the cheapest affordable card (Knight / Archers) went in at once instead of waiting < 1 s
#     for the 4-elixir Cage (150658_m1 11.4 / 20.3 / 62.5 / 70.9 s with the Cage in slot 1 from 11.3 s to 82.2 s);
# (2) only 'Goblin Cage' was a building answer, and only against Giant / Hog Rider (PULL_TYPES); a Tesla / Cannon / Inferno / Tombstone / Goblin Hut
#     reached the old 'listed answer' / 'fastest killer' rules, which name troops (Knight, Mini P.E.K.K.A): replay with a Tesla in hand 7 of 72 Giants;
# (3) the y >= 440 'locked' line removed the Cage while it still pulled (the Giant locks on when it is in range of the tower, not at row 19);
# (4) rule 10 forbade a building against Battle Ram / Royal Giant.
# Fix: r19_building_answer runs first in handle_lane for any building-targeting win condition (data: targets buildings, win_condition tag,
# cost >= 3): the best building in hand by its duel (trade_eval) + pull value, air win conditions only air-hitting buildings; tile = the 4-3 pull
# (slow) / in line with the tower (fast), judged by kite_judge from the attacker's predicted position with the building's deploy time; a late tile
# is replaced by kite_point(building=True); no tile = too late (no-damage buildings dropped from the answers). Short of elixir by <= 2 with the pull
# still valid when it is affordable: HOLD (and the final guard drops other plays that would spend the building's elixir).
R19_BUILDINGS = True
R19_BLD_TARGETABLE_S = 0.5    # ASSUMPTION: a building pulls from about half-way through its 1 s deploy (targetable while deploying: unverified, wiki)
R19_MIN_WC_COST = 3.0         # a building trade only against a building-targeting win condition worth at least this (not Wall Breakers / Bush)
R19_SAVE_MAX_DEFICIT = 2.0    # wait for at most this much elixir for the building
R19_SAVE_HOLD_S = 2.0         # the guard keeps the saved elixir this long after the last saving tick (the recorder loses a Giant badge for 1-2 s)
R19_EARLY_SLOW_Y = RIVER_Y - 15   # a slow win condition is pulled once it reaches the river (it then retargets at once; earlier wastes lifetime)
R19_EARLY_FAST_Y = ARROW_Y    # a fast one (Hog 2 tiles/s, jumps the river) from the far bank
R19_PULL_BONUS = 2.0          # elixir value of the pull itself (both towers shoot it, it does not touch the tower)


def _r19_facts(name: str | None) -> dict:
    if cl is None or not name:
        return {}
    try:
        return cl.facts(name) or {}
    except Exception:          # noqa: BLE001
        return {}


def r19_is_bwc(t: str | None) -> bool:
    """A building-targeting win condition (Giant, Golem, Hog Rider, Royal Giant, Balloon, Ram Rider, Battle Ram, Goblin Giant, Electro Giant,
    Elixir Golem, Lava Hound, Royal Hogs, Rune Giant ...): data targets 'buildings', win_condition tag, cost >= R19_MIN_WC_COST."""
    f = _r19_facts(t)
    if f:
        return f.get("targets") == "buildings" and "win_condition" in (f.get("tags") or []) and float(f.get("cost") or 0) >= R19_MIN_WC_COST
    return t in LOCK_TANKS


def r19_building_ok(card: str | None, wc: str | None) -> bool:
    """A building of our hand that answers win condition `wc`: defensive or spawner (not siege / eco / anywhere); against a flying win condition
    (Balloon, Lava Hound) only one that hits air itself (Tesla, Inferno Tower)."""
    f = _r19_facts(card)
    if not f or f.get("type") != "building" or f.get("anywhere"):
        return False
    if f.get("building_kind") not in ("defensive", "spawner"):
        return False
    if _r19_facts(wc).get("flying"):
        return f.get("targets") == "air_ground" and float(f.get("dmg") or 0) > 0
    return True


def r19_score(card: str, wc: str) -> float:
    """Elixir value of `card` against `wc`: the pull, the duel (trade_eval, half the building's cost counted lost), death / periodic spawns,
    the Inferno ramp against a tank; minus 0.35 x cost so a cheaper building wins a tie."""
    f, fw = _r19_facts(card), _r19_facts(wc)
    ev = trade_eval(card, wc) or {}
    v = R19_PULL_BONUS + min(float(fw.get("cost") or 5), float(ev.get("value") or 0.0))
    if f.get("death") or f.get("building_kind") == "spawner":
        v += 1.0
    if "ramp" in str(f.get("mechanic") or "") and float(fw.get("hp") or 0) >= 2000:
        v += 2.0
    return v - 0.35 * float(f.get("cost") or 4)


def r19_tile(card: str, wc_u: dict, lane: str, lead_s: float, towers: dict | None) -> dict | None:
    """Where `card` pulls `wc_u`: the 4-3 tile (slow win condition) or in line with the lane tower four tiles from the river (fast), judged
    from the attacker's predicted position at landing + R19_BLD_TARGETABLE_S; when late, kite_point(building=True); None = too late."""
    fw = _r19_facts(wc_u.get("type"))
    fast = float(fw.get("speed") or 1.0) >= 1.5
    if fast:
        px, py = _lane_pt(lane, HOG_CAGE_ROW)
        src = "in line with the tower, 4 tiles from the river"
    else:
        px, py = _tiles.tile_to_ref(7.0 if lane == "left" else 10.0, 20.0)
        src = "the 4-3 pull tile"
    px, py, note = place_card(card, wc_u.get("type"), lane, px, py)
    land = lead_s + R18_KITE_LAND_S + R19_BLD_TARGETABLE_S
    j = kite_judge(wc_u, lane, (px, py), land, towers)
    if not j["late"]:
        return {"x": px, "y": py, "src": src + note, "margin": j["margin"]}
    kp = kite_point(wc_u, lane, lead_s + R19_BLD_TARGETABLE_S, towers, building=True)
    if kp is None:
        return None
    return {"x": kp["x"], "y": kp["y"], "src": f"pull tile ({kp['col']:g},{kp['row']:g}) from its predicted position {kp['pred']}", "margin": kp["margin"]}


def r19_wc_unit(group: list[dict]) -> dict | None:
    """The most advanced building-targeting win condition of a lane group."""
    c = [u for u in group if r19_is_bwc(u.get("type"))]
    return max(c, key=lambda u: u["y"]) if c else None


def r19_building_answer(group: list[dict], lane: str, slots: list[dict], used: set, elixir_left: float, lead_s: float, towers: dict | None,
                        now_t: float, under_fire: bool) -> dict | None:
    """{'act': 'play'|'save'|'late'|'early', ...} for the building answer to the lane's building-targeting win condition, or None (no such
    win condition, or no building in hand). 'play': slot, card, x, y, why. 'save': wait for the building's elixir. 'late': no tile pulls it."""
    wc_u = r19_wc_unit(group)
    if wc_u is None:
        return None
    wc = wc_u["type"]
    blds = [s for s in slots if s["ready"] and s["name"] and s["cost"] is not None and s["slot"] not in used and r19_building_ok(s["name"], wc)]
    if not blds:
        return None
    fw = _r19_facts(wc)
    fast = float(fw.get("speed") or 1.0) >= 1.5
    if wc_u["y"] < (R19_EARLY_FAST_Y if fast else R19_EARLY_SLOW_Y):
        return {"act": "early", "wc": wc, "why": f"{lane} lane: {wc} has not reached the river yet; the building goes down when it does (round 19)"}
    ranked = sorted(blds, key=lambda s: (-r19_score(s["name"], wc), s["cost"]))
    best = ranked[0]
    cap = float(fw.get("cost") or 5) + 1.5
    affordable = [s for s in ranked if s["cost"] <= elixir_left + 1e-9 and s["cost"] <= cap]
    pick = affordable[0] if affordable else None
    if pick is None:
        if best["cost"] > cap:
            return None
        deficit = best["cost"] - elixir_left
        regen = 1.4 if now_t >= DOUBLE_ELIXIR_S else 2.8
        wait_s = max(0.0, deficit) * regen
        if deficit <= R19_SAVE_MAX_DEFICIT and not under_fire:
            t2 = r19_tile(best["name"], wc_u, lane, lead_s + wait_s, towers)
            if t2 is not None:
                return {"act": "save", "card": best["name"], "cost": best["cost"], "wc": wc, "wait_s": wait_s,
                        "why": f"{lane} lane: round 19: saving for {best['name']} against the {wc} ({deficit:.1f} elixir short, ~{wait_s:.1f} s); "
                               f"it still pulls it then ({t2['src']}): no cheaper troop in its place"}
        return None
    t = r19_tile(pick["name"], wc_u, lane, lead_s, towers)
    if t is None:
        return {"act": "late", "wc": wc, "why": f"{lane} lane: {wc} is past every pull tile (it is about to lock onto the tower): no building pull"}
    return {"act": "play", "slot": pick, "card": pick["name"], "wc": wc, "x": t["x"], "y": t["y"],
            "why": f"{wc} in the {lane} lane: {pick['name']} at {t['src']} ({t['x']:.0f}, {t['y']:.0f}) pulls it into both princess towers before it "
                   f"locks onto the tower ({t['margin']:.1f} tiles nearer than the tower when it can target it; round 19 building answer, "
                   f"value {r19_score(pick['name'], wc):+.1f})"}


def r19_guard(state: dict, memory: dict, out: dict) -> dict:
    """While round 19 saves for a building, no other play may spend the building's elixir (the overlays after _advise included), except the
    building itself, a lethal tower finish or a big-hit answer in a lane whose tower is under fire."""
    sv = memory.get("r19_save")
    if not sv or out.get("action") != "play":
        return out
    now = float(state.get("t") or 0)
    if sv.get("match") != state.get("match") or not (0.0 <= now - sv["t"] <= R19_SAVE_HOLD_S):
        memory.pop("r19_save", None)
        return out
    plan = out.get("plan") or [out]
    if any(p.get("card") == sv["card"] for p in plan) or any(p.get("rule") in ("tower_finish_override",) for p in plan):
        return out
    el = float(state.get("elixir") or 0)
    spend = sum(float(p.get("cost") or 0) for p in plan)
    if el - spend + 1e-9 >= sv["cost"]:
        return out
    if any(str(p.get("rule") or "").startswith("round9") and p.get("lane") != sv["lane"] for p in plan):
        return out
    keep, left = [], el
    for p in plan:                                    # keep the plays that still leave the building's elixir (a cap play of one card)
        c = float(p.get("cost") or 0)
        if left - c + 1e-9 >= sv["cost"]:
            keep.append(p)
            left -= c
    if keep:
        o2 = dict(keep[0])
        o2["plan"] = keep
        o2["elixir_after_plan"] = round(left, 1)
        o2["why"] = keep[0].get("why", "") + f" [round 19 guard: {sv['cost']:g} elixir kept for {sv['card']}]"
        return o2
    return {"action": "hold", "why": sv["why"] + f" [round 19 guard: dropped {'+'.join(str(p.get('card')) for p in plan)}]",
            "threat_lane": sv["lane"], "rule": "r19_save"}


# ---- round 20 (live run 20261127-183423: 10 matches, 6 wins, 4 losses) ------------------------------------------------------------------------
# All four losses lost a tower right after an ATTACK was started with enemy units already on the way (m8 28.5 s: Battle Ram + Bomber at 5.0 elixir with
# Archers + an untyped unit walking down the other lane, left tower 2002 -> 0 at 0-2 elixir; m5 156 s, m2 105 s, m4 19.5 s the same), and the bot held
# 5-9 elixir with enemy units already across the river ("R1 ... would leave 1.2 elixir (reserve 4) and the group is not at the tower yet").
R20_GATE = True                  # False: attacks are not checked against the enemy units on the way
R20_FLOOR = True                 # False: a hold stays a hold whatever is in the bank
R20_SPELL_KILL = True            # False: a spell that only damages a unit counts its full damage share again (Arrows on two Musketeers, m4 70 s)
R20_CHIP_SHARE = 0.35            # a unit the spell does not kill counts this share of the damage fraction
R20_KILL_FRAC = 0.9
R20_CHIP_SPELLS = {"Arrows", "Zap", "Giant Snowball", "The Log", "Barbarian Barrel", "Royal Delivery"}   # small spells: a survivor walks on (a Fireball leaves it for the tower)
R20_SPELL_ON_PX = 90.0           # a spell aimed this close to a unit on the way answers it
R20_CENTRE_PX = 70.0             # a troop this close to the centre line on our half defends either lane
R20_INCOMING_Y = 240.0           # an enemy troop below this row has left their towers (y 215): it is on its way
R20_SMOOTH_S = 2.5               # the reserve is the highest value seen in this long (tracks flicker stale for a frame or two)
R20_RESERVE_MAX = 6.0
R20_DEF_SHARE = 0.8              # our defenders already in that lane count this share of their cost against the enemy group
R20_CAP = 9.5                    # at the cap anything is better than leaking
R20_FLOOR_ELX = 5.0              # holding this much with an unanswered group across the river: answer it now
R20_FLOOR_VALUE = 2.5            # ... when the group is worth at least this (a lone 2-elixir card at a full tower stays the tower's)
R20_FLOOR_WAIT_S = 3.0           # ... and nothing was played into that lane for this long
R20_SPELL_WAIT_S = 1.3           # ... or 1.3 s after a spell (it has landed by then: m2 7.5 s Arrows, the Mini P.E.K.K.A walked on for 4 s)
R20_FLOOR_LEFT = 2.0             # ... and the answer leaves this much (the tower is not being hit yet) ...
R20_FLOOR_LEFT_EARLY = 3.0       # ... or this much in the first minute (round 16: the first swarm push needs the Arrows affordable)
R20_DYING_HP = 0.2               # an attacker at or below this bar fraction is left to the tower
R20_SLOW_HIT_S = 1.5             # Mini P.E.K.K.A 1.6, P.E.K.K.A 1.8, Prince 1.4
R20_FLOOR_SLACK = 1.5            # the answer costs at most the group's value + this, when such a card is in hand
R20_HURT_RATE = 40.0             # a lane tower losing this many hp/s is being hit: answer with whatever can reach
R20_AT_TOWER_Y = MY_TOWER_Y - GENERIC_TOWER_Y


def _r20_mem(state: dict, memory: dict, now: float) -> dict:
    r20 = memory.get("r20")
    if r20 is None or r20.get("match") != state.get("match") or now < r20.get("t", 0.0) - 5.0:
        r20 = {"match": state.get("match"), "t": now, "bld": set(), "need": {"left": [], "right": []}}
        memory["r20"] = r20
    r20["t"] = now
    return r20


def r20_incoming(state: dict, sticky: set | None = None) -> dict:
    """Enemy troops that have left their towers, by lane (buildings, standing spawners, ghosts and stale tracks excluded)."""
    lanes: dict = {"left": [], "right": []}
    for u in state.get("enemy_units") or []:
        if not isinstance(u.get("x"), (int, float)) or not isinstance(u.get("y"), (int, float)):
            continue
        if u.get("stale") or is_ghost(u) or is_building_type(u.get("type")) or _r16_buildingish(u, sticky) or u["y"] < R20_INCOMING_Y:
            continue
        lanes[lane_of(u["x"])].append(u)
    return lanes


def r20_defenders(state: dict, kb: dict, lane: str) -> float:
    """Elixir value of our troops and buildings standing on our half of the lane (win conditions excluded: they walk away from the defence)."""
    v = 0.0
    for u in state.get("friendly_units") or []:
        if not isinstance(u.get("x"), (int, float)) or not isinstance(u.get("y"), (int, float)) or u.get("stale"):
            continue
        if u["y"] < THREAT_Y or lane_of(u["x"]) != lane:
            continue
        t = u.get("type")
        if t and _r8_is_wc(t, kb):
            continue
        st = _r18_stats(t, True) if t else None
        c = (st["cost"] / st["n"]) if st else 2.0
        hp = u.get("hp")
        v += c * (min(1.0, max(0.2, float(hp))) if isinstance(hp, (int, float)) else 1.0)
    return v


def r20_defensive(p: dict, lanes: dict, kb: dict) -> bool:
    """Whether a planned play answers the enemy units on the way (kept whatever the bank) or is an attack / optional play (gated)."""
    card, ln = p.get("card"), p.get("lane")
    ref = p.get("to_ref") or [None, None]
    ty = ref[1] if len(ref) > 1 else None
    rule, why = str(p.get("rule") or ""), str(p.get("why") or "")
    if "finish" in rule or why.startswith("OVERRIDE") or "big hit" in why or rule.startswith("r19_building") or rule in ("r18_kite", "r20_floor"):
        return True
    tx = ref[0] if ref else None
    if not isinstance(ty, (int, float)) or not isinstance(tx, (int, float)):
        return False
    if card and is_spell_card(card):
        # on the units that are on the way (wherever they are), or anywhere at the river / on our half; a tower or an empty tile on their half = a push spell
        return ty >= ARROW_Y or any(math.hypot(u["x"] - tx, u["y"] - ty) <= R20_SPELL_ON_PX for g in lanes.values() for u in g)
    if card and _r8_is_wc(card, kb):
        return False
    if ty < RIVER_Y - 10 or not any(lanes.values()):
        return False
    if is_building_type(card):
        return True                                                       # a building on our half pulls from either lane (Cage vs Mega Knight: opposite lane)
    return bool(lanes.get(ln)) or abs(tx - CENTER_X) <= R20_CENTRE_PX     # a troop in the threatened lane, or in the middle (kite / pull)


def r20_allows(state: dict, kb: dict, plan: list, elixir: float) -> bool:
    """For plays made outside the overlay chain (play.py's dead-slot fallback: 212224_m1 52.9 s, a Battle Ram 'unplayed for 52s' into a Giant push):
    True when the plan answers the units on the way or leaves at least their worth in the bank."""
    if not R20_GATE or elixir >= R20_CAP:
        return True
    lanes = r20_incoming(state, None)
    need = min(R20_RESERVE_MAX, sum(max(0.0, group_value(g, kb["cards"]) - R20_DEF_SHARE * r20_defenders(state, kb, ln)) for ln, g in lanes.items() if g))
    if need <= 0.0:
        return True
    cost = sum(float(p.get("cost") or 0.0) for p in plan)
    dcost = sum(float(p.get("cost") or 0.0) for p in plan if r20_defensive(p, lanes, kb))
    return dcost >= cost or elixir - cost >= max(0.0, need - dcost) - 1e-6


def _r20_air(u: dict) -> bool:
    t = u.get("type")
    st = _r18_stats(t, False) if t else None
    if st is not None:
        return bool(st["flying"])
    return (u.get("coarse") or {}).get("air_ground") == "air"


def round20_overlay(state: dict, kb: dict, frame_scale: float, memory: dict, out: dict) -> dict:
    """Round 20: (a) attack gate - a play that does not answer the enemy units on the way is dropped when it would leave less elixir than those units
    are worth (less our defenders already in their lane); (b) defence floor - a hold with R20_FLOOR_ELX in the bank and an unanswered group across the
    river (or the lane tower being hit) becomes the best-fitting card in hand in front of the tower."""
    if state.get("status") != "ok" or not state.get("in_match") or cl is None or not (R20_GATE or R20_FLOOR):
        return out
    elixir, hand, win = state.get("elixir"), state.get("hand") or [], state.get("window")
    if elixir is None or len(hand) < 4 or not win:
        return out
    elixir = float(elixir)
    now = float(state.get("t") or 0)
    cards = kb["cards"]
    opp_est = out.get("opponent_est", (state.get("opponent") or {}).get("elixir_est"))
    r20 = _r20_mem(state, memory, now)
    lanes = r20_incoming(state, r20["bld"])
    defv = {ln: r20_defenders(state, kb, ln) for ln in lanes}
    need = 0.0
    for ln, g in lanes.items():
        raw = max(0.0, group_value(g, cards) - R20_DEF_SHARE * defv[ln]) if g else 0.0
        hist = [h for h in r20["need"][ln] if 0 <= now - h[0] <= R20_SMOOTH_S] + [(now, raw)]
        r20["need"][ln] = hist
        need += max(h[1] for h in hist)
    need = min(R20_RESERVE_MAX, need)

    # (a) attack gate
    if R20_GATE and out.get("action") == "play" and need > 0.0 and elixir < R20_CAP:
        plan = out.get("plan") or [out]
        is_def = [r20_defensive(p, lanes, kb) for p in plan]
        spent_def = sum(float(p.get("cost") or 0.0) for p, d in zip(plan, is_def) if d)
        left = elixir - spent_def
        need_eff = max(0.0, need - spent_def)
        keep, dropped = [], []
        for p, d in zip(plan, is_def):
            c = float(p.get("cost") or 0.0)
            if d:
                keep.append(p)
            elif left - c >= need_eff - 1e-6:
                keep.append(p)
                left -= c
            else:
                dropped.append(p)
        if dropped:
            n_in = sum(len(g) for g in lanes.values())
            where = " and ".join(ln for ln, g in lanes.items() if g) or "a"
            note = (f"round 20 gate: {n_in} enemy unit(s) worth about {need:.1f} elixir on the way in the {where} lane; "
                    f"{dropped[0].get('card') or 'unnamed card'} would leave {elixir - sum(float(p.get('cost') or 0.0) for p in plan):.1f}: "
                    f"defend first, attack with what survives")
            if keep:
                out = _finish_r8(keep, elixir, opp_est)
                out["r20_dropped"] = [p.get("card") for p in dropped]
            else:
                out = {"action": "hold", "why": note, "opponent_est": opp_est, "rule": "r20_gate"}

    # (b) defence floor
    if R20_FLOOR and out.get("action") != "play":
        slots = []
        for h in hand:
            nm = h.get("card") if h.get("state") == "card" else None
            if not nm or is_spell_card(nm) or _r8_is_wc(nm, kb):
                continue
            c = (cards.get(nm) or {}).get("cost")
            if c is None:
                c = cl.cost_of(nm, kb)
            if float(c) <= elixir + 1e-9:
                slots.append({"slot": h["slot"], "name": nm, "cost": float(c), "st": _r18_stats(nm, True)})
        best = None
        for ln, g in lanes.items():
            if not slots or not any(u["y"] >= RIVER_Y - 10 for u in g):
                continue
            crossed = [u for u in g if u["y"] >= ARROW_Y           # one unit is across: the rest of the group at the bridge follows it
                       and not (isinstance(u.get("hp"), (int, float)) and u["hp"] <= R20_DYING_HP)]      # a nearly dead attacker is the tower's
            if not crossed:
                continue
            n_unk = sum(1 for u in crossed if not u.get("type"))
            v = group_value(crossed, cards) + (0.5 * n_unk if n_unk >= 2 else 0.0)      # two unnamed units are rarely two 1-elixir units (m2 9 s: a Mini P.E.K.K.A)
            if defv[ln] >= 0.6 * v:
                continue
            if any(a.get("lane") == ln and 0 <= now - float(a.get("t") or -1e9) < (
                    R20_SPELL_WAIT_S if all(is_spell_card(c) for c in a.get("cards") or [None]) else R20_FLOOR_WAIT_S) for a in memory.get("answers") or []):
                continue
            lp = memory.get("last_play_lane")
            if lp and lp[1] == ln and 0 <= now - lp[0] < R20_FLOOR_WAIT_S:
                continue
            rate = max(float(((memory.get("r8") or {}).get("rate") or {}).get(ln) or 0.0), float((state.get("hp_loss_rate") or {}).get("your_" + ln) or 0.0))
            hurting = rate >= R20_HURT_RATE
            if not ((elixir >= R20_FLOOR_ELX and v >= R20_FLOOR_VALUE) or hurting):
                continue
            at_twr = any(u["y"] >= R20_AT_TOWER_Y for u in crossed)
            keep_after = 0.0 if (hurting or at_twr) else (R20_FLOOR_LEFT_EARLY if now < R16_SWARM_RES_S else R20_FLOOR_LEFT)
            air = [_r20_air(u) for u in crossed]
            swarm = len(crossed) >= 3 or n_unk >= 2 or any(is_swarm_type(u.get("type")) for u in crossed)
            tank = any(u.get("type") in LOCK_TANKS for u in crossed)
            att = r18_primary_attacker(crossed)
            att_t = (att or {}).get("type")
            cands = []
            for s in slots:
                st = s["st"]
                if st is not None and st["bld_only"]:
                    continue
                hits_air = bool(st and st["air"])
                if all(air) and not hits_air:
                    continue
                if tank and s["name"] in NO_DAMAGE_VS_TANK:
                    continue
                if elixir - s["cost"] < keep_after - 1e-6:
                    continue
                if swarm and st is not None and not st["splash"] and st["n"] == 1 and st["hit_s"] >= R20_SLOW_HIT_S:
                    continue                    # a slow single-target hitter into a swarm kills one unit per swing (round 11 / 13)
                fit = 0.0
                if any(air) and hits_air:
                    fit += 1.0
                if swarm and st is not None and st["splash"]:
                    fit += 1.5
                if st is not None and not swarm:
                    fit += min(1.5, st["dmg"] * st["n"] / max(0.3, st["hit_s"]) / 300.0)
                over = max(0.0, s["cost"] - (v + R20_FLOOR_SLACK))
                bad = False
                if R18_TRADE and att_t:
                    ev = trade_eval(s["name"], att_t) or {}
                    bad = bool(ev) and not ev.get("survives") and float(ev.get("frac") or 0.0) < TRADE_BAD_FRAC      # round 18 duel: dies without its worth
                cands.append(((bad, over > 0.0, -fit, abs(s["cost"] - v)), s))
            if not cands:
                continue
            s = min(cands, key=lambda c: c[0])[1]
            top = max(crossed, key=lambda u: u["y"])
            key = (hurting, v)
            if best is None or key > best[0]:
                best = (key, ln, s, top, crossed, v, hurting)
        if best is not None:
            _, ln, s, top, crossed, v, hurting = best
            st = s["st"]
            at_tower = top["y"] >= R20_AT_TOWER_Y
            toward = 1.0 if LANE_X[ln] < CENTER_X else -1.0
            if st is not None and st["building"]:
                tx, ty, where = LANE_X[ln] + 0.6 * (CENTER_X - LANE_X[ln]), MY_TOWER_Y - 95, "toward the middle, in front of the tower row"
            elif at_tower and (st is None or st["range"] <= R11_MELEE_RANGE):
                tx, ty, where = top["x"] + toward * R11_BESIDE_PX, min(top["y"] + 6, MY_TOWER_Y + 10), "beside the attacker at the tower"
            elif at_tower:
                tx, ty, where = LANE_X[ln] + 0.3 * (CENTER_X - LANE_X[ln]), MY_TOWER_Y + 30, "behind the tower"
            else:
                tx = LANE_X[ln] + 0.35 * (CENTER_X - LANE_X[ln])
                ty = min(MY_TOWER_Y - 60, max(top["y"] + 70, R20_AT_TOWER_Y))
                where = "in front of the tower, toward the middle so the tower shoots too"
            if s["name"] not in cl.LEGACY_CARDS:
                tx, ty = cl.safe_target(s["name"], tx, ty, kb)
            names = ", ".join(sorted({u.get("type") or "untyped" for u in crossed}))
            why = (f"round 20 floor: {len(crossed)} enemy unit(s) ({names}, about {v:.1f} elixir) across the river in the {ln} lane"
                   f"{', tower being hit' if hurting else ''} with {elixir:.1f} elixir in the bank and no answer out; {s['name']} {where}"
                   f" (was: {str(out.get('why') or '')[:90]})")
            play = _r8_mkplay(s["slot"], s["name"], s["cost"], ln, tx, ty, why, "r20_floor", win, frame_scale)
            memory.setdefault("answers", []).append({"t": now, "lane": ln, "x": top["x"], "y": top["y"], "n": len(crossed),
                                                     "types": sorted({u.get("type") for u in crossed if u.get("type")}), "cards": [s["name"]],
                                                     "cost": s["cost"]})
            out = _finish_r8([play], elixir, opp_est)
    return out


CYC_PLAY_WINDOW_S = 3.0       # a name that vanishes within this long of a play planned from its slot = the card left (not a reading flicker)


def cycle_hand(state: dict, memory: dict) -> dict:
    """Name a hand card the reader left unnamed, from the hand cycle (2026-12-04: run 20261204-154032, the card that slid into a slot right after
    a play was unnamed twice and went down 'as a generic troop behind the tower'; by cost and timing it was the Cannon).

    Clash Royale deals the 8 cards in a fixed queue: a played card goes to the back, the card that has been out longest comes in. This keeps,
    per match, the name last read in each slot and the queue of names that left the hand. An unnamed card is then
      - the same card as before, when no play was planned from that slot in the last CYC_PLAY_WINDOW_S and its read cost does not contradict;
      - else the only out-of-hand card with its read cost; with four cards out (the whole queue known), the oldest one with that cost.
    Inferred slots get "name_inferred": True. Nothing is guessed without a read cost. Returns a new state (the caller's is not changed)."""
    if state.get("status") != "ok" or not state.get("in_match") or not state.get("hand"):
        return state
    cy = memory.get("cyc")
    if cy is None or cy.get("match") != state.get("match"):
        cy = memory["cyc"] = {"match": state.get("match"), "slot": {}, "out": [], "cost": {}, "played": {}}
    t = float(state.get("t") or 0.0)
    out, costs = cy["out"], cy["cost"]
    hand = state["hand"]
    named = {h["card"] for h in hand if h.get("state") == "card" and h.get("card")}
    for n in named:
        if n in out:
            out.remove(n)

    def left(rec: dict) -> None:
        n = rec.get("name")
        if n and n not in named and n not in out:
            out.append(n)
        rec["left"], rec["name"] = n, None

    new, taken, changed = [], set(), False
    for h in hand:
        rec = cy["slot"].setdefault(h.get("slot"), {"name": None, "left": None})
        if h.get("state") != "card":
            if rec["name"]:
                left(rec)
            new.append(h)
            continue
        nm, rc = h.get("card"), h.get("cost")
        rc = rc if isinstance(rc, (int, float)) and not isinstance(rc, bool) else None
        if nm:
            if rec["name"] and rec["name"] != nm:
                left(rec)
            rec["name"] = nm
            if rc is not None:
                costs[nm] = rc
            new.append(h)
            continue
        guess = None
        recently_played = t - float(cy["played"].get(h.get("slot"), -1e9)) <= CYC_PLAY_WINDOW_S
        if rec["name"] and not recently_played and (rc is None or costs.get(rec["name"]) in (None, rc)):
            guess = rec["name"]                                   # the same card, the name flickered
        else:
            if rec["name"]:
                left(rec)
            if rc is not None:
                cands = [n for n in out if n not in named and n not in taken and n != rec.get("left") and costs.get(n) == rc]
                if len(cands) == 1 or (cands and len(out) >= 4):
                    guess = cands[0]
        if guess:
            taken.add(guess)
            new.append({**h, "card": guess, "name_inferred": True})
            changed = True
        else:
            new.append(h)
    return {**state, "hand": new} if changed else state


def _cycle_note_plays(state: dict, memory: dict, out: dict) -> None:
    cy = memory.get("cyc")
    if not cy or not isinstance(out, dict):
        return
    for p in out.get("plan") or []:
        if isinstance(p, dict) and p.get("slot") is not None:
            cy["played"][p["slot"]] = float(state.get("t") or 0.0)


def _advise_r20(state: dict, kb: dict, frame_scale: float, memory: dict | None = None) -> dict:
    """The play plan for one recorder state (see `_advise`); also remembers when a plan was last produced (round 7: the idle rule for unnamed cards) and applies
    the round 8 overlay (win-condition starvation, opening hold, cheap-defence streak cap, big-hit answer, no heavy win condition into a live attack)
    and the round 9 input filter (round9_inputs) and big-hit answer (round9_big_hit)."""
    memory = memory if memory is not None else {}
    try:
        state = round9_inputs(state, kb, memory)
    except Exception as exc:        # noqa: BLE001
        memory["r9_error"] = repr(exc)
    try:
        if cl is not None:
            dk = (state.get("opponent") or {}).get("deck") if isinstance(state.get("opponent"), dict) else None
            seen = (dk or {}).get("seen") if isinstance(dk, dict) else None
            cl.OPP_BUILDING_TARGETERS = (set(seen) & LOCK_TANKS) if seen else set()
    except Exception as exc:        # noqa: BLE001
        memory["save_building_error"] = repr(exc)
    try:
        state = cycle_hand(state, memory)
    except Exception as exc:        # noqa: BLE001
        memory["cyc_error"] = repr(exc)
    try:
        state, kb = draft_inputs(state, kb, memory)
    except Exception as exc:        # noqa: BLE001
        memory["draft_error"] = repr(exc)
    try:
        _r8_track(state, memory)
    except Exception as exc:        # noqa: BLE001
        memory["r8_error"] = repr(exc)
    ans0 = {id(a) for a in memory.get("answers") or []}
    out = _advise(state, kb, frame_scale, memory)
    _cycle_note_plays(state, memory, out)
    out = _r14_advise_tail(state, kb, frame_scale, memory, out)
    if R19_BUILDINGS:
        try:
            out = r19_guard(state, memory, out)
        except Exception as exc:    # noqa: BLE001
            memory["r19_error"] = repr(exc)
    # round 14: _advise notes an answer for every PLANNED defence; when an overlay turned that plan into a hold (or another card), the note is a
    # phantom that blocks the lane for 2.5 s ('Archers was played 0.0 s ago' after a round 13 soak hold, 235921_m1 11-15 s, nothing was played)
    try:
        fplan = (out.get("plan") or []) if out.get("action") == "play" else []
        final = {(p.get("card") or "unnamed card") for p in fplan}
        ans = memory.get("answers")
        if ans:
            keep = []
            for a in ans:
                if id(a) in ans0 or set(a.get("cards") or []) <= final:
                    keep.append(a)
                    continue
                same = [p.get("card") or "unnamed card" for p in fplan if p.get("lane") == a.get("lane")]
                if same:                    # an overlay swapped the card: the note now names what was really played
                    a["cards"] = same
                    keep.append(a)
            ans[:] = keep
    except Exception as exc:        # noqa: BLE001
        memory["r14_error"] = repr(exc)
    return out


def _r14_advise_tail(state: dict, kb: dict, frame_scale: float, memory: dict, out: dict) -> dict:
    """The overlays after `_advise` (rounds 8, 9, 10, 13), in order, and the play bookkeeping (soak window, last play, win-condition clock)."""
    try:
        out = round8_overlay(state, kb, frame_scale, memory, out)
    except Exception as exc:        # noqa: BLE001 - the live bot must never die in an overlay: fall back to the plain answer
        memory["r8_error"] = repr(exc)
    try:
        out = round9_big_hit(state, kb, frame_scale, memory, out)
    except Exception as exc:        # noqa: BLE001
        memory["r9_error"] = repr(exc)
    try:
        out = round10_cap_spread(state, kb, frame_scale, memory, out)
    except Exception as exc:        # noqa: BLE001
        memory["r10_error"] = repr(exc)
    try:
        out = round13_overlay(state, kb, frame_scale, memory, out)
    except Exception as exc:        # noqa: BLE001
        memory["r13_error"] = repr(exc)
    try:
        out = round15_overlay(state, kb, frame_scale, memory, out)
    except Exception as exc:        # noqa: BLE001
        memory["r15_error"] = repr(exc)
    try:
        out = round16_overlay(state, kb, frame_scale, memory, out)
    except Exception as exc:        # noqa: BLE001
        memory["r16_error"] = repr(exc)
    try:
        out = round18_overlay(state, kb, frame_scale, memory, out)
    except Exception as exc:        # noqa: BLE001
        memory["r18_error"] = repr(exc)
    try:
        out = draft_overlay(state, kb, frame_scale, memory, out)
    except Exception as exc:        # noqa: BLE001
        memory["draft_error"] = repr(exc)
    try:
        out = round20_overlay(state, kb, frame_scale, memory, out)
    except Exception as exc:        # noqa: BLE001
        memory["r20_error"] = repr(exc)
    if out.get("action") == "play":
        now = float(state.get("t") or 0)
        r13 = memory.get("r13")
        if r13 is not None:
            for p in out.get("plan") or []:
                ln_ = p.get("lane")
                if ln_ in ("left", "right") and not _r13_splash(p.get("card")) and _r13_swarm(
                        [u for u in (state.get("enemy_units") or []) if isinstance(u.get("y"), (int, float)) and isinstance(u.get("x"), (int, float))
                         and u["y"] >= THREAT_Y and lane_of(u["x"]) == ln_ and not u.get("stale") and not is_ghost(u) and not is_building_type(u.get("type"))]):
                    r13["def"][ln_] = now          # a defender went into this lane's swarm: round 13 soak window
                    r13.setdefault("def_cost", {})[ln_] = float(p.get("cost") or 0.0)
        memory["last_play_t"] = now
        for p in out.get("plan") or []:
            if p.get("lane") in ("left", "right") and not is_spell_card(p.get("card")) and not _r8_is_wc(p.get("card"), kb):
                memory["last_play_lane"] = (now, p["lane"])
        r8 = memory.get("r8")
        if r8 is not None:
            for p in out.get("plan") or []:
                if _r8_is_wc(p.get("card"), kb):
                    r8["wc_t"] = now
                elif not is_spell_card(p.get("card")):
                    r8["plays"].append((now, p.get("cost") or 9))
            r8["plays"] = [x for x in r8["plays"] if now - x[0] <= 60.0]
    return out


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


# ---- round 21 (2026-12-04, run 20261204-162636, 5 matches, 160 plays) ----------------------------------------------------------------------------
# 87 plays were made with no enemy unit near or past the bridge and no tower losing hit points, and still left less than 3 elixir (support behind
# the Battle Ram 3.0 -> 0.0, bridge Musketeer 6.2 -> 2.2, "slot unplayed" fallbacks 6.0 -> 2.0, win-condition starvation, Arrows on units still on
# their side ...). Our towers lost 38.9 hp/s while the elixir 3 s earlier was <= 3 and 13.8 hp/s otherwise. The R1 reserve only guards one rule
# path; this is the same reserve applied to whatever plan comes out. It never touches a play made while an enemy is at / past the bridge or a
# tower is losing hit points, a play at the cap, or a spell that finishes a crown tower.
# A reserve of 3 held 21 of the 160 plays but broke 10 older tests that deliberately send a win condition at 6-7 elixir (Giant at 7, a starving
# Battle Ram at 6); 2 keeps all of them and still holds the plays that went to 0-1.5 elixir.
R21_GATE = True
R21_RESERVE = 2.0               # elixir an optional play must leave
R21_RESERVE_DOUBLE = 1.0        # ... in double elixir
R21_CAP = 9.4                   # at the cap anything beats leaking


def r21_reserve_gate(state: dict, memory: dict, out: dict, new_answers: list | None = None) -> dict:
    if not R21_GATE or not isinstance(out, dict) or out.get("action") != "play" or not out.get("plan"):
        return out
    el = state.get("elixir")
    if not isinstance(el, (int, float)) or isinstance(el, bool) or el >= R21_CAP:
        return out
    for u in state.get("enemy_units") or []:
        if not u.get("stale") and isinstance(u.get("y"), (int, float)) and u["y"] >= THREAT_Y:
            return out
    rates = state.get("hp_loss_rate") or {}
    if any(float(rates.get(k) or 0.0) > 0.0 for k in ("your_left", "your_right", "your_king")):
        return out
    reserve = R21_RESERVE_DOUBLE if float(state.get("t") or 0.0) >= DOUBLE_ELIXIR_S else R21_RESERVE
    keep, e, first_drop = [], float(el), None
    for p in out["plan"]:
        c = float(p.get("cost") or 0.0)
        if "crown tower" in str(p.get("why") or ""):
            keep.append(p)
            e -= c
            continue
        if e - c < reserve:
            first_drop = (p, e - c)
            break
        keep.append(p)
        e -= c
    if first_drop is None:
        return out
    dropped = out["plan"][len(keep):]
    names = {p.get("card") for p in dropped}
    answers = memory.get("answers")
    if answers and new_answers:
        for a in new_answers:                       # a play that was never made answered nothing
            if a in answers and names & set(a.get("cards") or []):
                answers.remove(a)
    memory["r21_holds"] = int(memory.get("r21_holds") or 0) + 1
    if keep:
        return {**out, "plan": keep, "r21_dropped": [p.get("card") for p in dropped]}
    p, after = first_drop
    return {"action": "hold", "r21": True,
            "why": f"round 21 reserve: {p.get('card') or 'unnamed card'} would leave {after:.1f} elixir with no enemy at the bridge and no tower "
                   f"under fire (reserve {reserve:g}): hold"}


# ---- round 22: lane priority (2026-12-04, runs 172246 / 172639 / 183209: 8 of 196 plays) -----------------------------------------------------------
# The plan answered the lane with one unit while 2-4 enemy units were across the bridge in the other (183209_m3 163 s: Knight left for 2 untyped,
# 4 Barbarians right; 179-183 s: Valkyrie + Knight right for 1 untyped, Skeletons + Archers + Mini P.E.K.K.A left). When the other lane holds the
# clearly bigger undefended group, the same rules run again without the small lane's units, so the big group gets the card.
R22_GATE = True
R22_EXTRA_N = 2                 # the other lane has this many more units than the lane the plan goes to ...
R22_MIN_N = 2                   # ... or at least this many against at most one, worth more elixir


def r22_lane_priority(state: dict, kb: dict, frame_scale: float, memory: dict, out: dict, new_answers: list | None = None) -> dict:
    if not R22_GATE or not isinstance(out, dict) or out.get("action") != "play" or not out.get("plan"):
        return out
    p = out["plan"][0]
    why = str(p.get("why") or "")
    ln = p.get("lane")
    if ln not in ("left", "right") or "crown tower" in why or why.startswith("OVERRIDE") or is_building_type(p.get("card")):
        return out
    lanes = {k: [u for u in g if u["y"] >= THREAT_Y] for k, g in r20_incoming(state, None).items()}
    ot = other(ln)
    mine, big = lanes[ln], lanes[ot]
    if len(big) < R22_MIN_N:
        return out
    cards = kb["cards"]
    v_m, v_o = (group_value(mine, cards) if mine else 0.0), group_value(big, cards)
    if not (len(big) >= len(mine) + R22_EXTRA_N or (len(mine) <= 1 and v_o > v_m)):
        return out
    if R20_DEF_SHARE * r20_defenders(state, kb, ot) >= v_o:
        return out                                              # that lane already has its defence
    rates = state.get("hp_loss_rate") or {}
    if float(rates.get(f"your_{ln}") or 0.0) > 0.0 and float(rates.get(f"your_{ot}") or 0.0) <= 0.0:
        return out                                              # the plan's lane is the one being hit right now
    answers = memory.get("answers")
    if answers and new_answers:
        for a in new_answers:                                   # the first plan is not made
            if a in answers:
                answers.remove(a)
    st2 = dict(state)
    st2["enemy_units"] = [u for u in state.get("enemy_units") or []
                          if not (isinstance(u.get("x"), (int, float)) and isinstance(u.get("y"), (int, float))
                                  and u["y"] >= THREAT_Y and lane_of(u["x"]) == ln)]
    before = {id(a) for a in memory.get("answers") or []}
    out2 = _advise_r20(st2, kb, frame_scale, memory)
    if isinstance(out2, dict) and out2.get("action") == "play" and out2.get("plan") and out2["plan"][0].get("lane") == ot:
        memory["r22_swaps"] = int(memory.get("r22_swaps") or 0) + 1
        tag = f"round 22 lane priority: {len(big)} enemy units in the {ot} lane against {len(mine)} in the {ln}; "
        plan = [dict(q) for q in out2["plan"]]
        plan[0]["why"] = tag + str(plan[0].get("why") or "")
        return {**out2, "plan": plan, "r22": True}
    answers = memory.get("answers")
    if answers:
        for a in [a for a in answers if id(a) not in before]:
            answers.remove(a)
    return out


# ---- round 23: support plays keep a reserve (2026-12-04, run 191820: 11 matches, 325 plays) ----------------------------------------------------------
# 13 'round 18 support' plays; 6 went out at 2.9-4.5 elixir and left 0.9-2 (m4 31.9 s: Knight behind the Battle Ram at 3.9 with Skeletons crossing
# in the other lane, the push at 43 s met 4.1; m9 176 s: Bomber at 2.9 with 3 Barbarians crossing). The round 21 reserve steps aside as soon as any
# enemy is past the bridge, which is when these are made. A support card is optional: it leaves R23_LEFT and never goes out while enemy units
# are across the bridge in the other lane.
R23_GATE = True
R23_LEFT = 2.5                  # elixir a support play leaves (the round 14 counter-push reserve; 3 broke two older counter-push tests) ...
R23_LEFT_DOUBLE = 2.0           # ... in double elixir
R23_WORDS = ("round 18 support", "support behind", "turns the defence into a push")


def r23_support_gate(state: dict, memory: dict, out: dict, new_answers: list | None = None) -> dict:
    if not R23_GATE or not isinstance(out, dict) or out.get("action") != "play" or not out.get("plan"):
        return out
    el = state.get("elixir")
    if not isinstance(el, (int, float)) or isinstance(el, bool) or el >= R21_CAP:
        return out
    left = R23_LEFT_DOUBLE if float(state.get("t") or 0.0) >= DOUBLE_ELIXIR_S else R23_LEFT
    lanes = {k: [u for u in g if u["y"] >= THREAT_Y] for k, g in r20_incoming(state, None).items()}
    keep, e, drop = [], float(el), None
    for p in out["plan"]:
        c = float(p.get("cost") or 0.0)
        why = str(p.get("why") or "")
        if any(w in why for w in R23_WORDS):
            ln = p.get("lane")
            crossing = lanes.get(other(ln)) if ln in ("left", "right") else None
            if ln in ("left", "right") and lanes.get(ln):
                keep.append(p)                                  # enemy units in its own lane: the card is part of the defence
                e -= c
                continue
            if e - c < left or crossing:
                drop = (p, e - c, len(crossing or []))
                break
        keep.append(p)
        e -= c
    if drop is None:
        return out
    dropped = out["plan"][len(keep):]
    names = {p.get("card") for p in dropped}
    answers = memory.get("answers")
    if answers and new_answers:
        for a in new_answers:
            if a in answers and names & set(a.get("cards") or []):
                answers.remove(a)
    memory["r23_holds"] = int(memory.get("r23_holds") or 0) + 1
    if keep:
        return {**out, "plan": keep, "r23_dropped": [p.get("card") for p in dropped]}
    p, after, n = drop
    return {"action": "hold", "r23": True,
            "why": f"round 23: support {p.get('card') or 'card'} would leave {after:.1f} elixir (keeps {left:g})"
                   + (f" and {n} enemy unit(s) are across the bridge in the other lane" if n else "") + ": hold"}


# ---- round 24: learned matchups (2026-12-05, 1294 push episodes from 364 archived matches, tools/learn_matchups.py) -----------------------------------
# data/learned_matchups.json holds the lane tower health lost in the 20 s after an enemy card reached our half, by our FIRST answer card.
# Barbarians: Cannon first 76 times (avg 543 lost), Bomber 40 (731), Musketeer 30 (741), Valkyrie 35 (315). Mini P.E.K.K.A: Cannon 613, Bomber 589,
# Musketeer 232, Valkyrie 334. Giant: Valkyrie 1011, Bomber 784, Cannon 500. When the planned first answer has measurably cost more than another
# card in hand that is affordable now, the rules run again without the bad card, so the better one goes out with its own placement.
R24_GATE = True
R24_MIN_N = 8                   # both cards need this many measured episodes
R24_MIN_GAIN = 150.0            # the alternative lost at least this much less tower health on average ...
R24_RATIO = 0.7                 # ... and at most this share of the planned card's loss
_R24_TABLE: dict | None = None


def r24_table() -> dict:
    global _R24_TABLE
    if _R24_TABLE is None:
        try:
            _R24_TABLE = json.loads((Path(__file__).resolve().parent / "data" / "learned_matchups.json").read_text(encoding="utf-8")).get("matchups") or {}
        except Exception:       # noqa: BLE001
            _R24_TABLE = {}
    return _R24_TABLE


def r24_learned_gate(state: dict, kb: dict, frame_scale: float, memory: dict, out: dict, new_answers: list | None = None) -> dict:
    if not R24_GATE or not isinstance(out, dict) or out.get("action") != "play" or not out.get("plan"):
        return out
    table = r24_table()
    if not table:
        return out
    el = state.get("elixir")
    if not isinstance(el, (int, float)) or isinstance(el, bool):
        return out
    p = out["plan"][0]
    why, ln, card = str(p.get("why") or ""), p.get("lane"), p.get("card")
    if not card or ln not in ("left", "right") or "crown tower" in why or why.startswith("OVERRIDE") or any(w in why for w in R23_WORDS):
        return out
    group = [u for u in r20_incoming(state, None).get(ln) or [] if u["y"] >= THREAT_Y and u.get("type")]
    if not group:
        return out
    enemy = max((u["type"] for u in group), key=lambda t: float((kb["cards"].get(t) or {}).get("cost") or 3))
    row = table.get(enemy) or {}
    mine = row.get(card)
    if not mine or mine.get("n", 0) < R24_MIN_N:
        return out
    known = {}
    for h in state.get("hand") or []:
        c = h.get("card")
        r = row.get(c) if c else None
        if h.get("state") == "card" and r and r.get("n", 0) >= R24_MIN_N:
            cost = h.get("cost") if isinstance(h.get("cost"), (int, float)) else (kb["cards"].get(c) or {}).get("cost")
            known[c] = (r, cost)
    best = min(((r["avg_loss"], c) for c, (r, cost) in known.items() if isinstance(cost, (int, float)) and cost <= el + 1e-9), default=None)
    if best is None:
        return out

    def worse(r: dict) -> bool:
        return best[0] <= r["avg_loss"] - R24_MIN_GAIN and best[0] <= R24_RATIO * r["avg_loss"]

    if not worse(mine):
        return out
    bad = {c for c, (r, _) in known.items() if worse(r)}         # every card in hand the measured best clearly beats (the rules' next pick may be one)
    answers = memory.get("answers")
    before = {id(a) for a in answers or []}
    st2 = dict(state)
    st2["hand"] = [({"slot": h.get("slot"), "state": "empty"} if h.get("card") in bad else h) for h in state.get("hand") or []]
    out2 = _advise_r20(st2, kb, frame_scale, memory)
    if not (isinstance(out2, dict) and out2.get("action") == "play" and out2.get("plan") and out2["plan"][0].get("lane") == ln
            and out2["plan"][0].get("card") and out2["plan"][0].get("card") not in bad):
        if answers:
            for a in [a for a in answers if id(a) not in before]:
                answers.remove(a)
        return out
    if answers and new_answers:
        for a in new_answers:                                   # the first plan is not made
            if a in answers:
                answers.remove(a)
    memory["r24_swaps"] = int(memory.get("r24_swaps") or 0) + 1
    plan = [dict(q) for q in out2["plan"]]
    plan[0]["why"] = (f"round 24 learned: {card} lost {mine['avg_loss']:g} hp on average against {enemy} in {mine['n']} recorded pushes, "
                      f"{best[1]} {best[0]:g}. ") + str(plan[0].get("why") or "")
    return {**out2, "plan": plan, "r24": True}


# ---- round 26: attack more, into the open lane (2026-12-05, 359 Battle Ram plays in 360 archived matches) ----------------------------------------
# Enemy lane tower health lost in the 25 s after a Battle Ram, and ours in the same 25 s:
#   our elixir 6-7 at the play: 807 dealt / 192 lost (n 139)    7-8: 833 / 316 (n 119)    8-9: 635 / 194 (n 75)    9+: 609 / 325 (n 26)
#   lane with no enemy unit on their side: 868 (n 271)          lane with defenders while the other was empty: 460 (n 68)
#   an offline count of the opponent's elixir (5 at the start, regeneration, minus typed deploys) did not predict the damage: 0-2: 795, 8-10: 806
# The ram was sent about once a match. For the measured card only (R26_FAST_WC; Giant and Hog Rider keep their rules, there is no data on them):
# starvation clock 40 -> 30 s, tempo spare 3 -> 2 (the ram goes at 6 elixir), tempo gap 20 -> 15 s.
# r26_open_lane: a win condition aimed at a lane that has enemy units on their side goes to the other lane when that one is empty.
R26_GATE = True
R26_FAST_WC = {"Battle Ram"}
R26_STARVE_S = 30.0
R26_SPARE = 2.0
R26_GAP_S = 15.0


def r26_open_lane(state: dict, kb: dict, frame_scale: float, memory: dict, out: dict) -> dict:
    if not R26_GATE or cl is None or not isinstance(out, dict) or out.get("action") != "play" or not out.get("plan"):
        return out
    p = out["plan"][0]
    card, ln, win = p.get("card"), p.get("lane"), state.get("window")
    why = str(p.get("why") or "")
    if not card or ln not in ("left", "right") or not win or not _r8_is_wc(card, kb) or "behind our surviving" in why or "counter-push" in why:
        return out
    ot = other(ln)
    n = {"left": 0, "right": 0}
    for u in state.get("enemy_units") or []:
        if u.get("stale") or not isinstance(u.get("x"), (int, float)) or not isinstance(u.get("y"), (int, float)) or is_ghost(u):
            continue
        if u["y"] < RIVER_Y:
            n[lane_of(u["x"])] += 1
        elif lane_of(u["x"]) == ot:
            return out                                           # the other lane is being attacked: the ram there walks into the push
    towers = state.get("towers") or {}
    if n[ln] == 0 or n[ot] > 0 or not _r18_alive({"your_" + k[6:]: v for k, v in towers.items() if k.startswith("enemy_")}, ot):
        return out                                               # the other lane's enemy tower must still stand
    col, row, src = cl._push_tile(cl.profile(card, kb), ot)
    col, row = cl.clear_tile(col, row)
    tx, ty = cl.tile_xy(col, row)
    q = _r8_mkplay(p["slot"], card, p.get("cost"), ot, tx, ty,
                   f"round 26 open lane: {n[ln]} enemy unit(s) on their side of the {ln} lane, none in the {ot} lane. " + why, p.get("rule") or "", win, frame_scale)
    q["r26"] = True
    if isinstance(memory.get("tank"), dict) and memory["tank"].get("card") == card:
        memory["tank"]["lane"] = ot
    if memory.get("push_lane") == ln:
        memory["push_lane"] = ot
    rest = [x for x in out["plan"][1:] if x.get("lane") != ln or is_spell_card(x.get("card"))]      # support aimed at the old lane is dropped
    return {**out, "plan": [q] + rest}


# ---- round 27: attack by what the opponent just played (2026-12-05, the same 359 Battle Ram plays) ------------------------------------------------
# Enemy tower health lost in 25 s after a ram / ours, by the opponent's deploys the recorder saw before it:
#   nothing played in the last 10 s: 965 / 231 (n 128)        6+ elixir played in the last 10 s: 608 / 381 (n 52)
#   last play 8+ s ago: about 930 / 230 (n 151)               last play under 8 s ago: about 640 / 250 (n 208)
#   they played in the ram's lane in the last 10 s: 391-464 (n 98)     nothing in that lane: 887 (n 261)
# So against these opponents the ram lands when they are quiet and where they have not just put troops; "they spent, so attack" loses
# (their troops are on the field). The opponent model now publishes its last 15 s of plays (`recent`).
#   - they played in the ram's lane in the last R27_LANE_S and not in the other: the ram goes to the other lane
#   - else any play in the last R27_QUIET_S: the ram waits (at most R27_MAX_WAIT_S, never at R27_CAP elixir)
R27_GATE = True
R27_LANE_S = 10.0
R27_QUIET_S = 8.0
R27_MAX_WAIT_S = 10.0
R27_CAP = 9.0


def _r27_move(state: dict, kb: dict, frame_scale: float, memory: dict, out: dict, ot: str, note: str, tag: str) -> dict:
    p = out["plan"][0]
    ln, card = p["lane"], p["card"]
    col, row, _src = cl._push_tile(cl.profile(card, kb), ot)
    col, row = cl.clear_tile(col, row)
    tx, ty = cl.tile_xy(col, row)
    q = _r8_mkplay(p["slot"], card, p.get("cost"), ot, tx, ty, note + str(p.get("why") or ""), p.get("rule") or "", state["window"], frame_scale)
    q[tag] = True
    if isinstance(memory.get("tank"), dict) and memory["tank"].get("card") == card:
        memory["tank"]["lane"] = ot
    if memory.get("push_lane") == ln:
        memory["push_lane"] = ot
    rest = [x for x in out["plan"][1:] if x.get("lane") != ln or is_spell_card(x.get("card"))]      # support aimed at the old lane is dropped
    return {**out, "plan": [q] + rest}


def r27_opponent_plays(state: dict, kb: dict, frame_scale: float, memory: dict, out: dict, saved: dict | None = None) -> dict:
    if not R27_GATE or cl is None or not isinstance(out, dict) or out.get("action") != "play" or not out.get("plan"):
        memory.pop("r27_since", None)
        return out
    p = out["plan"][0]
    card, ln, why = p.get("card"), p.get("lane"), str(p.get("why") or "")
    now, el = state.get("t"), state.get("elixir")
    if (card not in R26_FAST_WC or ln not in ("left", "right") or not state.get("window") or "behind our surviving" in why or "counter-push" in why
            or why.startswith("OVERRIDE") or not isinstance(now, (int, float)) or not isinstance(el, (int, float))):
        return out
    recent = [d for d in (state.get("opponent") or {}).get("recent") or []
              if isinstance(d.get("t"), (int, float)) and isinstance(d.get("x"), (int, float)) and now - d["t"] >= -1.5]
    if not recent:
        memory.pop("r27_since", None)
        return out
    ot = other(ln)
    spent = {"left": 0.0, "right": 0.0}
    for d in recent:
        if now - d["t"] <= R27_LANE_S:
            spent[lane_of(d["x"])] += float(d.get("cost") or 0.0)
    quiet = min(now - d["t"] for d in recent)
    towers = state.get("towers") or {}
    other_ok = (_r18_alive({"your_" + k[6:]: v for k, v in towers.items() if k.startswith("enemy_")}, ot)
                and not any(not u.get("stale") and isinstance(u.get("y"), (int, float)) and isinstance(u.get("x"), (int, float))
                            and u["y"] >= RIVER_Y and lane_of(u["x"]) == ot for u in state.get("enemy_units") or []))
    if spent[ln] > 0 and spent[ot] <= 0 and other_ok and not p.get("r26"):
        memory.pop("r27_since", None)
        return _r27_move(state, kb, frame_scale, memory, out, ot,
                         f"round 27: the opponent played {spent[ln]:g} elixir in the {ln} lane in the last {R27_LANE_S:g} s and nothing in the {ot} lane. ", "r27")
    if quiet < R27_QUIET_S and el < R27_CAP:
        since = memory.setdefault("r27_since", now)
        if now - since <= R27_MAX_WAIT_S:
            for k, v in (saved or {}).items():                  # the ram was not played: its clocks go back
                tgt = memory.get(k[0]) if isinstance(k, tuple) else None
                if isinstance(k, tuple) and isinstance(tgt, dict):
                    tgt[k[1]] = v
                elif not isinstance(k, tuple):
                    if v is None:
                        memory.pop(k, None)
                    else:
                        memory[k] = v
            last = max(recent, key=lambda d: d["t"])
            return {"action": "hold", "r27": True,
                    "why": f"round 27: the opponent played {last.get('card') or 'a card'} ({float(last.get('cost') or 0):g} elixir) {quiet:.1f} s ago; "
                           f"{card} waits for {R27_QUIET_S:g} s without a play (waited {now - since:.1f} of {R27_MAX_WAIT_S:g} s)"}
    memory.pop("r27_since", None)
    return out


# ---- round 28: finish the damaged tower (2026-12-05, 221 decided matches of 2026-12-04/05) ------------------------------------------------------------
# Matches where we dealt 1.0-1.5 towers of damage: 80 % won when 80 %+ of it was on ONE tower (n 20), 19 % when it was split (n 27). Of 79 lost
# matches in which we took no tower, 24 ended with an enemy tower at 20 % or less and 31 with both towers damaged. The lane choices (the lane the
# opponent is not using, round 26 open lane, round 27) send each ram where it lands best and so spread the damage.
#   - once one enemy tower is at R28_HP or less and R28_GAP below the other, a win condition goes to that lane, whatever moved it elsewhere
#   - not when enemy troops are across the river in that lane (the ram would meet them), and not for a play that follows our own troops
R28_GATE = True
R28_WC = {"Battle Ram", "Giant", "Hog Rider"}
R28_HP = 0.85
R28_GAP = 0.10
R28_BUILDINGS = {"Cannon", "Tesla", "Inferno Tower", "Bomb Tower", "Tombstone", "Goblin Cage", "Goblin Hut", "Barbarian Hut", "Furnace"}


def r28_focus(state: dict, kb: dict, frame_scale: float, memory: dict, out: dict) -> dict:
    if not R28_GATE or cl is None or not isinstance(out, dict) or out.get("action") != "play" or not out.get("plan"):
        return out
    p = out["plan"][0]
    card, ln, why = p.get("card"), p.get("lane"), str(p.get("why") or "")
    if (card not in R28_WC or ln not in ("left", "right") or not state.get("window") or "behind our surviving" in why or "counter-push" in why
            or why.startswith("OVERRIDE")):
        return out
    towers = state.get("towers") or {}
    hp = {k: towers.get("enemy_" + k) for k in ("left", "right")}
    if not all(isinstance(v, (int, float)) and v > 0 for v in hp.values()):
        return out                                              # a tower is down or unread: the other rules choose
    weak = min(hp, key=lambda k: hp[k])
    if weak == ln or hp[weak] > R28_HP or hp[other(weak)] - hp[weak] < R28_GAP:
        return out
    if any(not u.get("stale") and isinstance(u.get("y"), (int, float)) and isinstance(u.get("x"), (int, float)) and lane_of(u["x"]) == weak
           and (u["y"] >= RIVER_Y or u.get("type") in R28_BUILDINGS) for u in state.get("enemy_units") or []):
        return out                                              # their push, or a defensive building of theirs, is in that lane
    return _r27_move(state, kb, frame_scale, memory, out, weak,
                     f"round 28: the enemy {weak} tower is at {hp[weak] * 100:.0f} % and the {other(weak)} one at {hp[other(weak)] * 100:.0f} %: "
                     f"{card} goes at the damaged tower. ", "r28")


# ---- round 29: defence budget (2026-12-05, 31 live matches at 1300 trophies, 205 attacks) --------------------------------------------------------------
# Elixir we played in the 10 s around an attack, by what the attack cost the opponent: 0-2 elixir -> 7.0 (2.2 cards), 2.5-4 -> 7.0, 4.5-6 -> 8.2,
# 7+ -> 8.0. The spend did not follow the threat, and when an enemy Battle Ram crossed we held 3.1 elixir (median; under 3 in 32 % of 37) and the
# hold reason was "nothing affordable". Each rule answers the group it sees; none counts what the lane has already been given.
#   - a further defensive card in a lane is held while the cards played there in the last R29_WINDOW_S already cost the attack's value + R29_MARGIN
#   - not at R29_CAP elixir, not for an attack worth R29_BIG or more, not when that tower is under R29_TOWER, and not when our defenders are gone
#     (the attackers have reached the tower, or R29_GONE_S after the last card none of our units is in the lane: the earlier cards did not hold)
R29_GATE = True
R29_WINDOW_S = 10.0
R29_MARGIN = 1.0
R29_BIG = 7.0
R29_TOWER = 0.4
R29_CAP = 9.0
R29_GONE_S = 2.5              # a card played this long ago with none of our units in the lane is spent (a spell, or it died)


def r29_budget_gate(state: dict, kb: dict, memory: dict, out: dict, new_answers: list | None = None) -> dict:
    if not R29_GATE or not isinstance(out, dict) or out.get("action") != "play" or not out.get("plan") or not new_answers:
        return out                                              # no new answer record: the plan is not a defence
    el, now = state.get("elixir"), state.get("t")
    if not isinstance(el, (int, float)) or isinstance(el, bool) or el >= R29_CAP or not isinstance(now, (int, float)):
        return out
    ln = new_answers[-1].get("lane")
    p = out["plan"][0]
    if ln not in ("left", "right") or p.get("lane") != ln or str(p.get("why") or "").startswith("OVERRIDE"):
        return out
    ok = lambda u: not u.get("stale") and isinstance(u.get("x"), (int, float)) and isinstance(u.get("y"), (int, float)) and lane_of(u["x"]) == ln   # noqa: E731
    group = [u for u in state.get("enemy_units") or [] if ok(u) and u["y"] >= THREAT_Y]
    if not group:
        return out
    value = group_value(group, kb.get("cards") or {})
    if value >= R29_BIG:
        return out
    ids = {id(a) for a in new_answers}
    spent = sum(float(a.get("cost") or 0.0) for a in memory.get("answers") or []
                if id(a) not in ids and a.get("lane") == ln and 0 <= now - float(a.get("t") or -1e9) <= R29_WINDOW_S)
    if spent < value + R29_MARGIN:
        return out
    seen_n = max((int(a.get("n") or 0) for a in memory.get("answers") or []
                  if id(a) not in ids and a.get("lane") == ln and 0 <= now - float(a.get("t") or -1e9) <= R29_WINDOW_S), default=0)
    if len(group) > seen_n:
        return out                                              # more attackers than the lane was answered for: reinforcements
    tw = (state.get("towers") or {}).get("your_" + ln)
    if isinstance(tw, (int, float)) and tw < R29_TOWER:
        return out
    mine = [u for u in state.get("friendly_units") or [] if ok(u) and u["y"] >= RIVER_Y]
    last = max((float(a.get("t") or -1e9) for a in memory.get("answers") or [] if id(a) not in ids and a.get("lane") == ln), default=-1e9)
    if not mine and (any(u["y"] >= MY_TOWER_Y - 60 for u in group) or now - last >= R29_GONE_S):
        return out                                              # nothing of ours is left in the lane: the earlier cards did not hold
    answers = memory.get("answers")
    if answers:
        for a in new_answers:
            if a in answers:
                answers.remove(a)
    memory["r29_holds"] = int(memory.get("r29_holds") or 0) + 1
    return {"action": "hold", "r29": True,
            "why": f"round 29 budget: {spent:g} elixir already played in the {ln} lane in the last {R29_WINDOW_S:g} s against an attack worth "
                   f"{value:.1f}; {p.get('card') or 'the next card'} stays in hand"}


# ---- round 30: the pocket (2026-12-05) ------------------------------------------------------------------------------------------------------------
# When an enemy princess tower has fallen, cards can be placed across the river on that side. A win condition sent down that lane is placed R30_ROW
# (5 tiles past the river, in front of where the tower stood) instead of at the bridge. The exact depth of the pocket is not measured here: if the
# game refuses the placement (the card is still in hand and the elixir did not drop) the rule switches itself off for the rest of the match.
R30_GATE = True
R30_ROW = 11.0   # 2026-12-06: saved frames with a tower down show rows 11-14 deployable, row 10 red
R30_DOWN_S = 6.0
T_FIRST_OWN_ROW = 17.0          # tiles.FIRST_OWN_ROW: the first row on our side of the river


def r30_pocket(state: dict, kb: dict, frame_scale: float, memory: dict, out: dict) -> dict:
    now, el = state.get("t"), state.get("elixir")
    if not R30_GATE or cl is None or not isinstance(now, (int, float)) or not isinstance(el, (int, float)):
        return out
    last = memory.get("r30")
    if isinstance(last, dict):
        if now < last["t"]:
            memory.pop("r30", None)                             # a new match
            memory.pop("r30_off", None)
        elif now - last["t"] >= 1.5:
            in_hand = any(isinstance(h, dict) and h.get("card") == last["card"] for h in state.get("hand") or [])
            if now - last["t"] <= 5.0 and in_hand and el >= last["elixir"] - 0.5:
                memory["r30_off"] = True
            memory.pop("r30", None)
    if memory.get("r30_off") or not isinstance(out, dict) or out.get("action") != "play" or not out.get("plan") or not state.get("window"):
        return out
    p = out["plan"][0]
    card, ln, why = p.get("card"), p.get("lane"), str(p.get("why") or "")
    if card not in R28_WC or ln not in ("left", "right") or "behind our surviving" in why or why.startswith("OVERRIDE"):
        return out
    tw = ((memory.get("r5") or {}).get("tw") or {}).get("enemy_" + ln) or {}
    if not (tw.get("seen") and isinstance(tw.get("none_since"), (int, float)) and now - tw["none_since"] >= R30_DOWN_S):
        return out
    tx, ty = cl.tile_xy(float(cl.LANE_COL[ln]), R30_ROW)
    q = _r8_mkplay(p["slot"], card, p.get("cost"), ln, tx, ty,
                   f"round 30: the enemy {ln} tower is down: {card} goes in the pocket, {T_FIRST_OWN_ROW - R30_ROW:g} tiles past our edge of the river. " + why,
                   p.get("rule") or "", state["window"], frame_scale)
    q["r30"] = True
    memory.setdefault("r30", {"t": float(now), "card": card, "elixir": float(el)})
    return {**out, "plan": [q] + list(out["plan"][1:])}


# ---- round 25: meet the push, do not wait at the tower (2026-12-05, 870 first answers in the overnight run) ------------------------------------------
# Lane tower health lost in the 20 s after a push crossed, by where the first answer was dropped (reference y; our tower row is 545):
#   Knight          470-520: 160 (n 66)    560+: 633 (n 16)      Valkyrie   up to 80 px behind the deepest enemy: 110 (n 42)   80-160 px: 325 (n 90)   560+: 1009
#   Mini P.E.K.K.A  up to 80 px behind: 284 (n 75)   80-160: 547 (n 55)        Bomber  560+: 520 (n 109)   160+ px behind: 567 (n 73)   470-520: 173 (n 10)
#   Musketeer       160+ px behind the deepest enemy: 907 (n 16), nearer: about 310
# A troop dropped at the tower while the push is still at the river lets the push arrive. The first answer now lands at most R25_MELEE_PX
# (melee) or 0.9 x its range (ranged) behind the deepest attacker, never further forward than R25_MIN_Y (inside the tower's reach) and never
# further back than the rules chose. Buildings, spells, win conditions, pulls / kites and plays without an attacker in the lane are untouched.
R25_GATE = True
R25_MELEE_PX = 70.0
R25_RANGED_SHARE = 0.9
R25_MIN_Y = 470.0
R25_MIN_MOVE = 20.0              # smaller corrections are not worth a different tile


def r25_meet_gate(state: dict, kb: dict, frame_scale: float, out: dict) -> dict:
    if not R25_GATE or not isinstance(out, dict) or out.get("action") != "play" or not out.get("plan"):
        return out
    p = out["plan"][0]
    card, ln, ref = p.get("card"), p.get("lane"), p.get("to_ref")
    why, rule = str(p.get("why") or ""), str(p.get("rule") or "")
    win = state.get("window")
    if not card or ln not in ("left", "right") or not ref or len(ref) < 2 or not win:
        return out
    if is_spell_card(card) or is_building_type(card) or _r8_is_wc(card, kb) or "kite" in rule or "pull" in why or "kite" in why             or "crown tower" in why or why.startswith("OVERRIDE") or any(w in why for w in R23_WORDS):
        return out
    st = _r18_stats(card, True)
    if st is None or st.get("building"):
        return out
    group = [u for u in r20_incoming(state, None).get(ln) or [] if u["y"] >= THREAT_Y]
    if not group:
        return out
    deep = max(u["y"] for u in group)
    limit = R25_MELEE_PX if st["range"] < 3.0 else R25_RANGED_SHARE * st["range"] * TILE_PX
    ty = float(ref[1])
    new_y = max(R25_MIN_Y, deep + limit)
    if cl is not None:                               # never onto a tower's tiles: step forward off the footprint
        for _ in range(8):
            if not cl._in_footprint(*_tiles.ref_to_tile(ref[0], new_y)):
                break
            new_y -= TILE_PX / 2.0
        if new_y < R25_MIN_Y or cl._in_footprint(*_tiles.ref_to_tile(ref[0], new_y)):
            return out
    if ty - new_y < R25_MIN_MOVE:
        return out
    q = dict(p)
    q["to_ref"] = [ref[0], round(new_y)]
    q["to_frame"] = to_frame(ref[0], new_y, win, frame_scale)
    q["why"] = (f"round 25 meet the push: dropped {ty - new_y:.0f} px further forward (the deepest attacker is at y {deep:.0f}, "
                f"the tower row is {MY_TOWER_Y}). ") + why
    q["r25"] = True
    return {**out, "plan": [q] + list(out["plan"][1:])}


# ---- round 31: guard the cracked tower (2026-12-08, 351 archived decided matches + state/exec_log.jsonl plays) --------------------------------------
# Crowns level (or ahead) and our weaker princess tower at 30 % or less: an attack (win condition, counter-push, starvation push, cycle card at the
# bridge) sent down the OTHER lane was followed by that weak tower falling within 25 s in 22 of 57 plays (39 %; round 8 starvation pushes 9 of 21,
# 43 %), against 4 of 34 (12 %) for the same starvation pushes while our weaker tower was above 60 %. Single elixir 10 of 26, double 9 of 27,
# overtime 3 of 4; with one tower left each 5 of 5, all lost. The weak tower is where the match is decided (overtime: the first tower wins).
#   - such a play is dropped when it leaves less than R31_KEEP elixir (an answer for the weak lane); at the cap (R31_CAP) it goes ahead
#   - defensive plays (r20_defensive), spells, the finish override, plan P3 (last stand) and plays in the weak tower's lane are never touched
#   - not while behind on crowns (the chase / pressure rules decide), not in the first R31_FROM_S
R31_GATE = True
R31_WEAK = 0.30
R31_KEEP = 4.0
R31_CAP = 9.5
R31_FROM_S = 30.0


def r31_guard_weak_tower(state: dict, kb: dict, memory: dict, out: dict) -> dict:
    if not R31_GATE or not isinstance(out, dict) or out.get("action") != "play" or not out.get("plan"):
        return out
    el, now = state.get("elixir"), state.get("t")
    if not isinstance(el, (int, float)) or isinstance(el, bool) or el >= R31_CAP or not isinstance(now, (int, float)) or now < R31_FROM_S:
        return out
    r5 = memory.get("r5")
    if not isinstance(r5, dict) or not isinstance(r5.get("tw"), dict):
        return out
    us, them = r5_crowns(r5, float(now))
    if us < them:
        return out
    towers = state.get("towers") or {}
    alive = {}
    for ln in ("left", "right"):
        v = towers.get("your_" + ln)
        if isinstance(v, (int, float)) and not isinstance(v, bool) and v > 0:
            alive[ln] = float(v)
        else:
            rec = r5["tw"].get("your_" + ln) or {}
            if not (rec.get("seen") and rec.get("none_since") is not None and now - rec["none_since"] >= TOWER_GONE_S):
                return out                                      # unread, not known to be down: no guess
    if not alive:
        return out
    weak = min(alive, key=lambda k: alive[k])
    if alive[weak] > R31_WEAK:
        return out
    lanes = r20_incoming(state, None)
    keep, e, dropped = [], float(el), []
    for p in out["plan"]:
        c = float(p.get("cost") or 0.0)
        card, ln, why = p.get("card"), p.get("lane"), str(p.get("why") or "")
        exempt = (ln == weak or ln not in ("left", "right") or (card and is_spell_card(card)) or why.startswith("OVERRIDE")
                  or why.startswith("plan P3") or "crown tower" in why or r20_defensive(p, lanes, kb))
        if not exempt and e - c < R31_KEEP:
            dropped.append(p)
            continue
        keep.append(p)
        e -= c
    if not dropped:
        return out
    memory["r31_holds"] = int(memory.get("r31_holds") or 0) + 1
    p = dropped[0]
    msg = (f"round 31 guard: our {weak} tower is at {alive[weak] * 100:.0f} % with crowns {us}-{them}; {p.get('card') or 'the card'} in the "
           f"{p.get('lane')} lane would leave {float(el) - float(p.get('cost') or 0.0):.1f} elixir (keep {R31_KEEP:g} for the {weak} lane)")
    if keep:
        return {**out, "plan": keep, "r31_dropped": [q.get("card") for q in dropped], "r31": msg}
    return {"action": "hold", "r31": True, "why": msg + ": hold"}


# ---- round 33: bank for one push when behind late (notes/stuck_1600_report.md, 2026-12-08) -----------------------------------------------------------
# Behind on crowns at 120 s: 33 W / 87 L (archive); plan P3 sent single cards to the bridge every 4-6 s and never turned a loss. In the last minute
# of regulation, behind on crowns, with no enemy troop on the way, an attacking play (not a defence, spell, finish or a play at the cap) is held
# until R33_BANK elixir, so the win condition goes with its support (adv_synergy pairs Knight + Battle Ram) instead of alone.
R33_GATE = True
R33_FROM_S = 120.0
R33_TO_S = 180.0
R33_BANK = 8.0
R33_LAST_S = 15.0               # the last seconds of regulation: no time to bank, anything goes
R33_TANK_COST = 5.0              # a play this expensive (Giant) is not held: it is the slow front of a push already


def r33_bank_push(state: dict, kb: dict, memory: dict, out: dict) -> dict:
    if not R33_GATE or not isinstance(out, dict) or out.get("action") != "play" or not out.get("plan"):
        return out
    el, now = state.get("elixir"), state.get("t")
    if not isinstance(el, (int, float)) or isinstance(el, bool) or el >= R33_BANK or not isinstance(now, (int, float)) or not R33_FROM_S <= now < R33_TO_S - R33_LAST_S:
        return out
    r5 = memory.get("r5")
    if not isinstance(r5, dict) or not isinstance(r5.get("tw"), dict):
        return out
    us, them = r5_crowns(r5, float(now))
    lanes = r20_incoming(state, None)
    if us >= them or any(u["y"] >= THREAT_Y for g in lanes.values() for u in g):
        return out
    p = out["plan"][0]
    card, why = p.get("card"), str(p.get("why") or "")
    if (card and is_spell_card(card)) or why.startswith("OVERRIDE") or "crown tower" in why or r20_defensive(p, lanes, kb):
        return out
    if float(p.get("cost") or 0.0) >= R33_TANK_COST:
        return out                                              # a heavy tank walks slowly: support follows it (rule 1e, round 15)
    memory["r33_holds"] = int(memory.get("r33_holds") or 0) + 1
    return {"action": "hold", "r33": True,
            "why": f"round 33 bank: behind {us}-{them} with {R33_TO_S - now:.0f} s of regulation left; {card or 'the card'} waits until "
                   f"{R33_BANK:g} elixir (now {float(el):.1f}) so the push goes in together"}


# ---- round 40: the stuck heavy card (2026-12-07, run 20261206-223349, 118 decided matches) ---------------------------------------------------------
# P.E.K.K.A was played 0.09 times a minute and not at all in 86 of 118 matches: once drawn it sat in hand for the rest of the match, so the bot
# cycled 3 cards. Mean elixir 3.5, almost never 7 in the bank: nothing ever saved for it. Rule: a non-spell card costing R40_MIN_COST or more that has
# been in hand R40_STUCK_S seconds is played (a) against a ground-only enemy push on our side of the river, in front of that unit, when elixir covers
# it, or (b) at R40_CAP elixir with nothing coming, behind the princess tower of the lane whose enemy tower is weaker, as the front of the next push.
R40_GATE = False
R40_MIN_COST = 6.0
R40_STUCK_S = 15.0
R40_CAP = 9.0
R40_DEF_Y = 400.0             # an enemy ground unit this far down (reference px, river 386) is a push on our side
R40_BACK_ROW = 30.0


def r40_stuck_heavy(state: dict, kb: dict, frame_scale: float, memory: dict, out: dict) -> dict:
    if not R40_GATE or cl is None or not isinstance(out, dict) or not state.get("window") or not state.get("in_match"):
        return out
    el, now = state.get("elixir"), state.get("t")
    if not isinstance(el, (int, float)) or isinstance(el, bool) or not isinstance(now, (int, float)):
        return out
    rec = memory.get("r40")
    if not isinstance(rec, dict) or rec.get("match") != state.get("match"):
        rec = memory["r40"] = {"match": state.get("match"), "seen": {}}
    cards = kb.get("cards") or {}
    heavy = None
    names_now = set()
    for h in state.get("hand") or []:
        nm = h.get("card") if h.get("state") == "card" else None
        if not nm:
            continue
        names_now.add(nm)
        c = (cards.get(nm) or {}).get("cost")
        if c is None:
            c = cl.cost_of(nm, kb)
        if c is None or float(c) < R40_MIN_COST or is_spell_card(nm) or is_building_type(nm):
            continue
        rec["seen"].setdefault(nm, float(now))
        if now - rec["seen"][nm] >= R40_STUCK_S and float(el) >= float(c):
            heavy = (h["slot"], nm, float(c))
    for nm in list(rec["seen"]):
        if nm not in names_now:
            rec["seen"].pop(nm)                                  # played (or cycled): the clock restarts when it is drawn again
    if heavy is None:
        return out
    plan = out.get("plan") or []
    if any(p.get("card") == heavy[1] for p in plan):
        return out
    slot, nm, cost = heavy
    if any(why.startswith("OVERRIDE") for why in (str(p.get("why") or "") for p in plan)):
        return out
    lanes = r20_incoming(state, None)
    best = None
    for ln, g in lanes.items():
        ground = [u for u in g if u["y"] >= R40_DEF_Y]
        if not ground or any(_r20_air(u) for u in g):
            continue
        front = max(ground, key=lambda u: u["y"])
        if best is None or front["y"] > best[1]["y"]:
            best = (ln, front)
    if best is not None:
        ln, u = best
        tx, ty = float(u["x"]), min(float(u["y"]) + 45.0, 760.0)
        why = f"round 40: {nm} has sat in hand {now - rec['seen'][nm]:.0f} s; it meets the ground push in the {ln} lane"
    elif float(el) >= R40_CAP and not any(lanes.values()):
        towers = state.get("towers") or {}
        hp = {k: towers.get("enemy_" + k) for k in ("left", "right")}
        ln = min(("left", "right"), key=lambda k: hp[k] if isinstance(hp[k], (int, float)) and hp[k] > 0 else 9.0)
        tx, ty = cl.tile_xy(float(cl.LANE_COL[ln]), R40_BACK_ROW)
        why = f"round 40: {nm} has sat in hand {now - rec['seen'][nm]:.0f} s at {float(el):.1f} elixir; it starts a push from behind the {ln} tower"
    else:
        return out
    q = _r8_mkplay(slot, nm, cost, ln, tx, ty, why, "r40_heavy", state["window"], frame_scale)
    q["r40"] = True
    memory["r40_plays"] = int(memory.get("r40_plays") or 0) + 1
    res = dict(q)
    res["plan"] = [q]
    res["elixir"] = round(float(el), 1)
    res["elixir_after_plan"] = round(float(el) - cost, 1)
    return res


def advise(state: dict, kb: dict, frame_scale: float, memory: dict | None = None) -> dict:
    """The play plan for one recorder state: every earlier round (`_advise_r20`), the round 22 lane priority, then the round 21 reserve gate."""
    memory = memory if memory is not None else {}
    before = {id(a) for a in memory.get("answers") or []}
    saved = {("r8", "wc_t"): (memory.get("r8") or {}).get("wc_t"), ("r13", "wc_t"): (memory.get("r13") or {}).get("wc_t"),
             "tank": memory.get("tank"), "push_lane": memory.get("push_lane")}
    out = _advise_r20(state, kb, frame_scale, memory)
    try:
        new = [a for a in memory.get("answers") or [] if id(a) not in before]
        out = r24_learned_gate(state, kb, frame_scale, memory, out, new)
    except Exception as exc:        # noqa: BLE001
        memory["r24_error"] = repr(exc)
    try:
        new = [a for a in memory.get("answers") or [] if id(a) not in before]
        out = r22_lane_priority(state, kb, frame_scale, memory, out, new)
    except Exception as exc:        # noqa: BLE001
        memory["r22_error"] = repr(exc)
    try:
        new = [a for a in memory.get("answers") or [] if id(a) not in before]
        out = r23_support_gate(state, memory, out, new)
    except Exception as exc:        # noqa: BLE001
        memory["r23_error"] = repr(exc)
    try:
        out = r26_open_lane(state, kb, frame_scale, memory, out)
    except Exception as exc:        # noqa: BLE001
        memory["r26_error"] = repr(exc)
    try:
        out = r27_opponent_plays(state, kb, frame_scale, memory, out, saved)
    except Exception as exc:        # noqa: BLE001
        memory["r27_error"] = repr(exc)
    try:
        out = r28_focus(state, kb, frame_scale, memory, out)
    except Exception as exc:        # noqa: BLE001
        memory["r28_error"] = repr(exc)
    try:
        out = r30_pocket(state, kb, frame_scale, memory, out)
    except Exception as exc:        # noqa: BLE001
        memory["r30_error"] = repr(exc)
    try:
        out = r25_meet_gate(state, kb, frame_scale, out)
    except Exception as exc:        # noqa: BLE001
        memory["r25_error"] = repr(exc)
    for name in ("adv_synergy", "adv_place"):                      # 2026-12-06: escorts and ordering, then legal and better tiles
        try:
            if name == "adv_synergy":
                memory["syn_saved"] = saved
            out = __import__(name).apply(state, kb, frame_scale, memory, out)
        except Exception as exc:        # noqa: BLE001
            memory[name + "_error"] = repr(exc)
    try:
        new = [a for a in memory.get("answers") or [] if id(a) not in before]
        out = r29_budget_gate(state, kb, memory, out, new)
    except Exception as exc:        # noqa: BLE001
        memory["r29_error"] = repr(exc)
    try:
        new = [a for a in memory.get("answers") or [] if id(a) not in before]
        out = r21_reserve_gate(state, memory, out, new)
    except Exception as exc:        # noqa: BLE001
        memory["r21_error"] = repr(exc)
    for name in ("adv_defense", "adv_attack", "adv_plan"):         # 2026-12-06: early answer to chargers, ram rules, match-phase plan
        try:
            mod = __import__(name)
            out = mod.apply(state, kb, frame_scale, memory, out, saved) if name == "adv_attack" else mod.apply(state, kb, frame_scale, memory, out)
        except Exception as exc:        # noqa: BLE001
            memory[name + "_error"] = repr(exc)
    if R31_GATE:
        try:
            out = r31_guard_weak_tower(state, kb, memory, out)
        except Exception as exc:        # noqa: BLE001
            memory["r31_error"] = repr(exc)
    if R33_GATE:
        try:
            out = r33_bank_push(state, kb, memory, out)
        except Exception as exc:        # noqa: BLE001
            memory["r33_error"] = repr(exc)
    if R40_GATE:
        try:
            out = r40_stuck_heavy(state, kb, frame_scale, memory, out)
        except Exception as exc:        # noqa: BLE001
            memory["r40_error"] = repr(exc)
    try:                                                            # 2026-12-08: value spells and defending under fire, only over a HOLD
        out = __import__("adv_spell").apply(state, kb, frame_scale, memory, out)
    except Exception as exc:        # noqa: BLE001
        memory["adv_spell_error"] = repr(exc)
    return out
