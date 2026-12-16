"""Fast deterministic Clash Royale arena simulator on the real tile grid (clash_recorder/tiles.py).

Coordinates are TILES (col 0..17 = x, row 0..31 = y, tile (c, r) centred on the integer point, as tiles.py). Team 0 is US (bottom half,
rows 17..31), team 1 the ENEMY (top half). The river covers rows 15-16 (y 14.5..16.5); ground units cross only on the bridges (cols 3 and 14,
2 tiles wide) except river jumpers (Hog Rider ...). Plain Python, no dependencies; one Arena with ~10 squads steps 10 s at dt 0.2 in ~1 ms.

Model (every line is an approximation; notes/planner_design.md has the list of what is and is not modelled):
- An entity is a SQUAD: one card's bodies of one character, moving as one centroid with a spread radius (0.35 * sqrt(n) tiles). Each body
  keeps its own hit points, so a single-target hit kills bodies one at a time (overkill wasted) and splash / spells hit the share of bodies
  the circle covers. 15 Skeletons are one entity, not 15: that is what keeps the step cheap.
- Targeting: a troop walking toward its default target (the enemy princess tower of its lane, the king once that tower fell) re-acquires every
  step: the nearest legal enemy inside its sight range wins (buildings-only troops see only buildings; the nearest building inside sight vs the
  lane tower). A target the troop is attacking, or a troop it locked on, is kept until it dies or gets more than 1.5 x sight away: this is the
  pull / kite behaviour (a decoy in the centre drags a Mini P.E.K.K.A across both towers' range).
- Attacks: the first hit lands first_s after reaching range, then every hit_s. Melee / ranged reach = range + both radii (towers: footprint
  half size). Splash hits the covered share of every enemy squad within the splash radius of the target.
- Towers: princess range 7.5, hit 0.8 s; king range 7, hit 1.0 s, asleep until it is damaged or a princess tower of its side falls (then 1 s
  to wake). Tower damage scales with the princess tower's hit points (crsim.cards.tower_stats, ASSUMPTION).
- Spells: travel from the caster's king tower at the data speed (else a fixed delay), damage on impact to the covered share of each squad,
  crown towers take tower_frac of it. Goblin Barrel spawns its Goblins at the impact. Zap / Ice Spirit stun.
- Buildings lose hit points linearly over their lifetime; spawners (Tombstone, Witch, huts) spawn on their timer; death spawns / death damage.
- Elixir: 1 per 2.8 s (x1), 1.4 s from 120 s (x2), 0.933 s from 240 s (x3); cap 10; leaked elixir is counted.
- Round 19 (data/card_facts.json 'sim' blocks): kamikaze troops release their death spawn (Battle Ram -> Barbarians, Suspicious Bush -> Bush
  Goblins), charges (first hit after charge_after tiles walked: Prince, Dark Prince, Bandit, Ram Rider, Mega Knight jump), spawn damage
  (Mega Knight), shields (added to hit points), death bombs (Balloon, Giant Skeleton, Bomb Tower: their death damage lands after the bomb's
  timer), the Elixir Collector, Lightning / Vines (the N highest-hp targets), Freeze (area stun), Tornado (pull), Rage, Clone, Earthquake
  (x building_mult on buildings), Graveyard (spawns over time), Void (damage split by targets), Miner / Goblin Drill anywhere.
NOT modelled: collisions / pushback / body blocking, projectile flight time of troop attacks, retarget delays, heals, champions' abilities
(the executor cannot press the ability button), Mirror. Deterministic: no random numbers anywhere in this module.
"""
from __future__ import annotations

import math
import os
from typing import Optional

from . import cards as C

RIVER_TOP, RIVER_BOT = 14.5, 16.5
MID_Y = 15.5
CENTRE_X = 8.5
BRIDGES = (3.0, 14.0)
BRIDGE_HALF = 1.0
TOWER_POS = {0: {"left": (3.0, 25.0), "right": (14.0, 25.0), "king": (8.5, 28.5)},
             1: {"left": (3.0, 6.0), "right": (14.0, 6.0), "king": (8.5, 2.5)}}
TOWER_HALF = {"left": 1.5, "right": 1.5, "king": 2.0}
DEFAULT_PRINCESS_HP = 2352.0      # towers_abs of the 112 matches of 2026-12-11/12, both sides (1890 in November)
DEFAULT_KING_HP = 3768.0          # same matches
KAMIKAZE = {"Ice Spirit", "Fire Spirit", "Electro Spirit", "Heal Spirit", "Wall Breakers"}
INFERNO_RAMP = ((2.0, 1.0), (4.0, 3.75), (1e9, 20.0))   # raw InfernoTower variable damage 20 / 75 / 400 every 2 s
# 2026-12-03: crown towers do not hit the instant a target walks into range. TOWER_ACQUIRE_S passes between a NEW target and the shot being
# released, and the arrow / cannonball then flies at the data speed (data/micro_rules.json: princess 10 tiles/s, king 16.67). Without both, a
# lone small unit never reached our tower in the model: 95 logged windows with only Goblins on our half lost 163 hp on average, the model said
# 71 (Minions 200 vs 116, Archers 267 vs 174; tools/validate_arena.py, per-type table). Set either to 0 for the old behaviour.
TOWER_ACQUIRE_S = 0.5
TOWER_PROJ_SPEED = {"left": 10.0, "right": 10.0, "king": 16.67}


def regen_period(t: float) -> float:
    return 2.8 if t < 120.0 else (1.4 if t < 240.0 else 2.8 / 3.0)


class Ent:
    """A squad, a building or a crown tower."""
    __slots__ = ("id", "team", "kind", "spec", "card", "x", "y", "hps", "body_hp", "spread", "target", "locked", "cd", "attacking",
                 "deploy", "stun", "life", "next_spawn", "lock_t", "tkey", "active", "wake_at", "max_hp", "dmg", "hit_s", "rng", "sight",
                 "radius", "flying", "hits_air", "hits_ground", "bonly", "splash", "speed", "value", "is_building", "tag", "level",
                 "walked", "rage_until", "rage_mult", "elx_t")

    def hp_total(self) -> float:
        return sum(self.hps)

    @property
    def n(self) -> int:
        return len(self.hps)

    @property
    def alive(self) -> bool:
        return bool(self.hps)


# copies every slot of one Ent to another: plain assignments, 3 x faster than a getattr / setattr loop (clone() runs for every rollout)
exec("def _copy_ent(n, e):\n" + "".join(f"    n.{_s} = e.{_s}\n" for _s in Ent.__slots__))


def _spread(n: int) -> float:
    return 0.0 if n <= 1 else 0.35 * math.sqrt(n)


# 2026-12-16, measured on the recordings since 2026-12-05 (straight walks of 1.4-1.8 s, the mode per card): every one of 25 cards moves 1.16-1.19 x
# its table speed (60 = 1 tile/s), and a Battle Ram doubles its speed after 2-3 tiles. CRSIM_PACE sets the simulator the engine plans with.
REAL_PACE = 1.175
PACE = float(os.environ.get("CRSIM_PACE") or 1.0)
CHARGE_RUN = {"Battle Ram": 2.5, "Prince": 2.5, "Dark Prince": 2.5, "Ram Rider": 2.5}     # tiles walked; measured for the Battle Ram only


class Arena:
    def __init__(self, t: float = 0.0, princess_hp=(DEFAULT_PRINCESS_HP, DEFAULT_PRINCESS_HP), king_hp=(DEFAULT_KING_HP, DEFAULT_KING_HP),
                 tower_hp: Optional[dict] = None, elixir=(5.0, 5.0), levels=None, record: bool = False):
        self.t = float(t)
        self.ents: list[Ent] = []
        self._nid = 0
        self.elixir = [float(elixir[0]), float(elixir[1])]
        self.leaked = [0.0, 0.0]
        self.spent = [0.0, 0.0]
        self.killed_value = [0.0, 0.0]        # value of ENEMY bodies this team destroyed
        self.lost_value = [0.0, 0.0]          # value of this team's bodies destroyed
        self.tower_dmg = [0.0, 0.0]           # hp this team's towers LOST
        self.crowns = [0, 0]
        self.pending: list[tuple] = []        # (t, kind, payload)
        self.levels = levels or [C.our_levels(), {}]
        self.default_level = [4, C.enemy_default_level()]
        self.over = False
        self.winner: Optional[int] = None
        self.record = record
        self.events: list = []
        self.pace, self.charge_run = PACE, PACE > 1.0     # the judge's variant sets its own (crsim/variant.py)
        self.variant = None                   # crsim.variant.Variant: the self-play JUDGE's model mismatch (None = the planner's model)
        self.troop_tower_mult = [1.0, 1.0]    # per attacking team: troop damage on crown towers (planner.py calibrates its model with it)
        # 2026-12-03: a SOFT calibration instead of the flat factor. Per attacking team (free_hp, tail): the first free_hp of troop damage on
        # one crown tower counts in full, the rest x tail. Arena validation: the model was right for small pushes and ~1.7 x too high for big
        # ones (predicted 1249 -> logged 714), so a flat 0.6 made every small push look harmless. None = off.
        self.troop_tower_soft = [None, None]
        self.troop_dealt: dict = {}           # tower entity id -> troop damage it took so far (only filled when troop_tower_soft is set)
        self.towers: dict = {0: {}, 1: {}}
        for team in (0, 1):
            ts = C.tower_stats(princess_hp[team])
            for key in ("left", "right", "king"):
                hp = (king_hp[team] if key == "king" else princess_hp[team])
                if tower_hp is not None and (team, key) in tower_hp:
                    hp_now = tower_hp[(team, key)]
                else:
                    hp_now = hp
                if hp_now is None or hp_now <= 0:
                    self.towers[team][key] = None
                    continue
                e = self._new(team, "tower")
                e.x, e.y = TOWER_POS[team][key]
                e.hps = [float(hp_now)]
                e.max_hp = float(hp)
                e.tkey = key
                e.dmg = ts["dmg"]
                e.hit_s = ts["king_hit_s"] if key == "king" else ts["princess_hit_s"]
                e.rng = ts["king_range"] if key == "king" else ts["princess_range"]
                e.sight = e.rng
                e.radius = TOWER_HALF[key]
                e.hits_air = e.hits_ground = True
                e.is_building = True
                e.active = key != "king"
                e.value = 0.0
                self.ents.append(e)
                self.towers[team][key] = e
        for team in (0, 1):
            k = self.towers[team].get("king")
            if k is not None and (self.towers[team].get("left") is None or self.towers[team].get("right") is None
                                  or k.hps[0] < k.max_hp - 1):
                k.active = True

    # ---- construction -------------------------------------------------------------------------------------------------------------
    def _new(self, team: int, kind: str) -> Ent:
        e = Ent()
        self._nid += 1
        e.id, e.team, e.kind = self._nid, team, kind
        e.spec = None
        e.card = None
        e.x = e.y = 0.0
        e.hps = []
        e.body_hp = 0.0
        e.spread = 0.0
        e.target = None
        e.locked = False
        e.cd = 0.0
        e.attacking = False
        e.deploy = 0.0
        e.stun = 0.0
        e.life = None
        e.next_spawn = None
        e.lock_t = 0.0
        e.tkey = None
        e.active = True
        e.wake_at = None
        e.max_hp = 0.0
        e.dmg = e.hit_s = e.rng = e.sight = e.radius = e.speed = 0.0
        e.flying = e.hits_air = e.bonly = e.is_building = False
        e.hits_ground = True
        e.splash = 0.0
        e.value = 0.0
        e.tag = None
        e.level = 0
        e.walked = 0.0
        e.rage_until = -1.0
        e.rage_mult = 1.0
        e.elx_t = 0.0
        return e

    def add_unit(self, team: int, spec: C.UnitSpec, x: float, y: float, n: int = 1, deploy: Optional[float] = None, hp_frac: float = 1.0,
                 value: Optional[float] = None, tag=None) -> Ent:
        if self.variant is not None:
            spec = self.variant.spec_for(team, spec)
        e = self._new(team, "building" if spec.building else "unit")
        e.spec, e.card = spec, spec.card
        e.x, e.y = float(x), float(y)
        e.body_hp = spec.hp
        e.hps = [spec.hp] * max(1, int(n))
        if hp_frac < 1.0:
            e.hps[0] = max(1.0, spec.hp * hp_frac)
        e.max_hp = spec.hp
        e.spread = _spread(e.n)
        e.dmg, e.hit_s, e.rng, e.sight, e.radius = spec.dmg, spec.hit_s, spec.rng, spec.sight, spec.radius
        e.speed, e.flying, e.hits_air, e.hits_ground, e.bonly = spec.speed, spec.flying, spec.hits_air, spec.hits_ground, spec.bonly
        e.splash, e.is_building = spec.splash, spec.building
        e.deploy = spec.deploy_s if deploy is None else float(deploy)
        e.cd = spec.first_s
        e.value = spec.value if value is None else float(value)
        e.life = spec.lifetime
        if spec.spawn_char:
            e.next_spawn = spec.spawn_start
        e.tag = tag
        e.level = spec.level
        e.elx_t = spec.elixir_every
        if spec.spawn_dmg and spec.spawn_r:
            self.pending.append((self.t + e.deploy, "area", (team, e.x, e.y, spec.spawn_r, spec.spawn_dmg, False, True)))
        self.ents.append(e)
        return e

    def level_of(self, team: int, card: str) -> int:
        return int((self.levels[team] or {}).get(card, self.default_level[team]))

    def deploy_card(self, team: int, card: str, x: float, y: float, level: Optional[int] = None, delay: float = 0.0, pay: bool = True,
                    tag=None, clamp: bool = True) -> bool:
        """Play `card` for `team` at tile (x, y). Units land after `delay` (+ their deploy time); spells travel from the king. Pays elixir
        when `pay` (returns False, and does nothing, if the team cannot afford it)."""
        lvl = self.level_of(team, card) if level is None else level
        cs = C.card_spec(card, lvl)
        if cs is None:
            return False
        if pay:
            if self.elixir[team] + 1e-6 < cs.cost:
                return False
            self.elixir[team] -= cs.cost
            self.spent[team] += cs.cost
        if cs.kind == "spell":
            sp = cs.spell
            kx, ky = TOWER_POS[team]["king"]
            travel = math.hypot(x - kx, y - ky) / sp.speed if sp.speed else sp.delay
            self.pending.append((self.t + delay + travel, "spell", (team, sp, float(x), float(y), tag)))
        else:
            if clamp and cs.anywhere:
                x, y = self.clamp_anywhere(team, x, y)
            elif clamp:
                x, y = self.clamp_deploy(team, x, y, cs)
            k = 0
            for u, n in cs.units:
                ox = (k - (len(cs.units) - 1) / 2.0) * 0.8
                k += 1
                if delay > 0:
                    self.pending.append((self.t + delay, "unit", (team, u, x + ox, y, n, tag)))
                else:
                    self.add_unit(team, u, x + ox, y, n, tag=tag)
        if self.record:
            self.events.append((round(self.t, 2), team, card, round(x, 2), round(y, 2)))
        return True

    def clamp_deploy(self, team: int, x: float, y: float, cs: Optional[C.CardSpec] = None) -> tuple[float, float]:
        """The nearest legal drop point for a troop / building: own half (plus the pocket of a fallen enemy princess tower), inside the
        field, off our own tower footprints."""
        x = min(17.0, max(0.0, x))
        lane = "left" if x < CENTRE_X else "right"
        pocket = self.towers[1 - team].get(lane) is None
        if team == 0:
            lo = 11.5 if pocket else 17.0
            y = min(31.0, max(lo, y))
        else:
            hi = 19.5 if pocket else 14.0
            y = max(0.0, min(hi, y))
        for key, (tx, ty) in TOWER_POS[team].items():
            if self.towers[team].get(key) is None:
                continue
            h = TOWER_HALF[key] + 0.3
            if abs(x - tx) < h and abs(y - ty) < h:
                dy = (y - ty)
                y = ty + (h if dy >= 0 else -h) if abs(dy) >= abs(x - tx) * 0.5 else y
                if abs(x - tx) < h and abs(y - ty) < h:
                    x = tx + (h if x >= tx else -h)
        return x, y

    def clamp_anywhere(self, team: int, x: float, y: float) -> tuple[float, float]:
        """Miner / Goblin Drill: anywhere inside the field, off every standing tower footprint."""
        x = min(17.0, max(0.0, x))
        y = min(31.0, max(0.0, y))
        for tm in (0, 1):
            for key, (tx, ty) in TOWER_POS[tm].items():
                if self.towers[tm].get(key) is None:
                    continue
                h = TOWER_HALF[key] + 0.4
                if abs(x - tx) < h and abs(y - ty) < h:
                    y = ty + (h if (y >= ty) == (tm == 1) else -h)
        return x, y

    # ---- elixir ------------------------------------------------------------------------------------------------------------------------
    def _regen(self, dt: float) -> None:
        g = dt / regen_period(self.t)
        for team in (0, 1):
            v = self.elixir[team] + g
            if v > 10.0:
                self.leaked[team] += v - 10.0
                v = 10.0
            self.elixir[team] = v

    # ---- geometry -----------------------------------------------------------------------------------------------------------------------
    def lane_tower(self, team: int, x: float) -> Optional[Ent]:
        """The tower a troop of `team` walks to by default: the enemy princess tower of its lane, else the enemy king."""
        tw = self.towers[1 - team]
        lane = "left" if x < CENTRE_X else "right"
        e = tw.get(lane)
        if e is not None and e.hps:
            return e
        k = tw.get("king")
        return k if (k is not None and k.hps) else None

    @staticmethod
    def _waypoint(e: Ent, tx: float, ty: float) -> tuple[float, float]:
        if e.flying or e.spec is not None and e.spec.jumps_river:
            return tx, ty
        y = e.y
        up = ty < MID_Y
        if (y > RIVER_BOT and ty > RIVER_BOT) or (y < RIVER_TOP and ty < RIVER_TOP):
            return tx, ty
        bx = BRIDGES[0] if e.x < CENTRE_X else BRIDGES[1]
        in_band = RIVER_TOP <= y <= RIVER_BOT
        if in_band and abs(e.x - bx) <= BRIDGE_HALF:
            return bx, (RIVER_TOP - 0.3 if up else RIVER_BOT + 0.3)
        if (up and y > RIVER_BOT) or (not up and y < RIVER_TOP):
            if abs(e.x - bx) <= BRIDGE_HALF * 0.7:
                return bx, (RIVER_TOP - 0.3 if up else RIVER_BOT + 0.3)
            return bx, (RIVER_BOT + 0.4 if up else RIVER_TOP - 0.4)
        if in_band:     # pushed into the water off a bridge: back to the nearest bridge
            return bx, y
        return tx, ty

    # ---- targeting ---------------------------------------------------------------------------------------------------------------------
    def _can_hit(self, a: Ent, b: Ent) -> bool:
        if a.bonly and not b.is_building:
            return False
        return a.hits_air if b.flying else a.hits_ground

    def _acquire(self, e: Ent, foes: list[Ent]) -> Optional[Ent]:
        """Nearest legal target. Towers / buildings: the nearest foe inside range (they never shoot towers). Troops: the nearest legal foe
        inside sight, or their lane's enemy tower when that is nearer (buildings-only troops: only buildings and the lane tower)."""
        ex, ey = e.x, e.y
        best, bd = None, 1e9
        if e.kind != "unit":
            r = e.rng + e.radius
            for f in foes:
                if not f.hps or f.kind == "tower" or not self._can_hit(e, f):
                    continue
                d = math.hypot(f.x - ex, f.y - ey) - f.radius - f.spread * 0.3
                if d <= r and d < bd:
                    best, bd = f, d
            return best
        sight = e.sight + e.spread * 0.3
        bonly = e.bonly
        for f in foes:
            if not f.hps or f.kind == "tower":
                continue
            if bonly and not f.is_building:
                continue
            if not (e.hits_air if f.flying else e.hits_ground):
                continue
            d = math.hypot(f.x - ex, f.y - ey) - f.radius - f.spread * 0.3
            if d <= sight and d < bd:
                best, bd = f, d
        dflt = self.lane_tower(e.team, ex)
        if dflt is not None and e.hits_ground:
            dd = math.hypot(dflt.x - ex, dflt.y - ey) - dflt.radius
            if best is None or dd < bd:
                return dflt
        return best

    # ---- damage -----------------------------------------------------------------------------------------------------------------------
    def _hit_bodies(self, f: Ent, dmg: float, k: int, src_team: int) -> None:
        """`dmg` to the first `k` bodies of squad f (k = 1: a single-target hit)."""
        if not f.hps or dmg <= 0:
            return
        k = min(k, len(f.hps))
        new = []
        dead = 0
        for i, h in enumerate(f.hps):
            if i < k:
                h -= dmg
            if h > 0:
                new.append(h)
            else:
                dead += 1
        if f.kind == "tower":
            lost = min(dmg, f.hps[0])
            self.tower_dmg[f.team] += lost
            if f.tkey == "king" and not f.active and f.wake_at is None:
                f.wake_at = self.t + 1.0
        f.hps = new
        if dead and f.kind != "tower":
            v = f.value * dead
            self.killed_value[src_team] += v
            self.lost_value[f.team] += v
        if not new:
            self._on_death(f)
        elif dead:
            f.spread = _spread(len(new))

    def _area(self, team: int, x: float, y: float, r: float, dmg: float, air: bool, ground: bool, tower_frac: float = 1.0,
              stun: float = 0.0, exclude_towers: bool = False, bmult: float = 1.0) -> None:
        """Area damage by `team` centred on (x, y): the covered share of each enemy squad's bodies."""
        for f in self.ents:
            if f.team == team or not f.hps:
                continue
            if f.flying and not air or not f.flying and not ground:
                continue
            d = math.hypot(f.x - x, f.y - y)
            if f.kind == "tower":
                if exclude_towers or d > r + f.radius:
                    continue
                self._hit_bodies(f, dmg * tower_frac, 1, team)
                continue
            s = f.spread
            if d > r + s + f.radius * 0.5:
                continue
            if s <= 0.01 or d + s <= r:
                k = len(f.hps)
            else:
                frac = (r - (d - s)) / (2.0 * s)
                k = max(1, int(round(min(1.0, max(0.0, frac)) * len(f.hps))))
            if stun:
                f.stun = max(f.stun, stun)
            self._hit_bodies(f, dmg * (bmult if f.kind == "building" else 1.0), k, team)

    def _on_death(self, e: Ent) -> None:
        if e.kind == "tower":
            if e.tkey == "king":
                self.crowns[1 - e.team] = 3
                self.over = True
                self.winner = 1 - e.team
            else:
                self.crowns[1 - e.team] += 1
                k = self.towers[e.team].get("king")
                if k is not None and k.hps and not k.active and k.wake_at is None:
                    k.wake_at = self.t + 1.0
            self.towers[e.team][e.tkey] = None
            if self.record:
                self.events.append((round(self.t, 2), e.team, "tower_down", e.tkey))
            return
        sp = e.spec
        if sp is None:
            return
        if sp.death_dmg and sp.death_r:
            self._area(e.team, e.x, e.y, sp.death_r, sp.death_dmg, True, True, tower_frac=1.0)
        if sp.elixir_every:
            self.elixir[e.team] = min(10.0, self.elixir[e.team] + 1.0)        # Elixir Collector: +1 when destroyed
        if sp.death_unit is not None and sp.death_spawn_n:
            self.add_unit(e.team, sp.death_unit, e.x, e.y, sp.death_spawn_n, deploy=0.5, value=sp.death_value)
        elif sp.death_spawn and sp.death_spawn_n:
            u = C.unit_by_char(sp.death_spawn, e.level or 4, sp.card, sp.death_value)
            if u is not None and u.hp <= 0:
                # round 19: a death 'bomb' (BalloonBomb, GiantSkeletonBomb, BombTowerBomb, SkeletonContainer) is not a unit: its death damage
                # lands after its timer, then its own death spawn (Skeleton Barrel -> 7 Skeletons)
                self.pending.append((self.t + max(0.1, u.deploy_s), "bomb", (e.team, u, e.x, e.y, e.level or 4)))
            elif u is not None:
                self.add_unit(e.team, u, e.x, e.y, sp.death_spawn_n, deploy=0.5, value=sp.death_value)

    # ---- the step -----------------------------------------------------------------------------------------------------------------------
    def _apply_pending(self) -> None:
        if not self.pending:
            return
        due = [p for p in self.pending if p[0] <= self.t + 1e-9]
        if not due:
            return
        self.pending = [p for p in self.pending if p[0] > self.t + 1e-9]
        for _, kind, pl in due:
            if kind == "unit":
                team, u, x, y, n, tag = pl
                self.add_unit(team, u, x, y, n, tag=tag)
            elif kind == "spell":
                team, sp, x, y, tag = pl
                self._cast(team, sp, x, y, tag)
            elif kind == "dot":
                team, sp, x, y, d = pl
                self._area(team, x, y, sp.radius, d, sp.hits_air, sp.hits_ground, sp.tower_frac, bmult=sp.building_mult)
            elif kind == "area":
                team, x, y, r, d, air, ground = pl
                self._area(team, x, y, r, d, air, ground, exclude_towers=True)
            elif kind == "bomb":
                team, u, x, y, lvl = pl
                if u.death_dmg:
                    self._area(team, x, y, u.death_r or 2.0, u.death_dmg, True, True, tower_frac=1.0)
                raw = C._load()["raw"].get(u.char) or {}
                ch, cnt = raw.get("death_spawn_character"), int(raw.get("death_spawn_count") or 0)
                if ch and cnt:
                    s2 = C.unit_by_char(ch, lvl, u.card)
                    if s2 is not None and s2.hp > 0:
                        self.add_unit(team, s2, x, y, cnt, deploy=0.3)
            elif kind == "spawn":
                team, u, x, y, n, tag = pl
                self.add_unit(team, u, x, y, n, deploy=0.3, tag=tag)
            elif kind == "hit":
                team, tid, dmg = pl
                for f in self.ents:
                    if f.id == tid:
                        if f.hps:
                            self._hit_bodies(f, dmg, 1, team)
                        break

    def _in_circle(self, team: int, x: float, y: float, r: float, enemies: bool = True, air: bool = True, ground: bool = True,
                   towers: bool = False) -> list:
        out = []
        for f in self.ents:
            if not f.hps or (f.team == team) == enemies:
                continue
            if f.kind == "tower" and not towers:
                continue
            if (f.flying and not air) or (not f.flying and not ground):
                continue
            if math.hypot(f.x - x, f.y - y) <= r + (f.radius if f.kind == "tower" else f.spread + f.radius * 0.5):
                out.append(f)
        return out

    def _cast(self, team: int, sp, x: float, y: float, tag=None) -> None:
        """One spell landing (round 19: every SpellSpec field, see crsim/cards.py)."""
        if sp.pull > 0:                                       # Tornado: drag troops toward the centre first
            for f in self._in_circle(team, x, y, sp.radius):
                if f.kind != "unit":
                    continue
                d = math.hypot(x - f.x, y - f.y)
                if d > 1e-6:
                    k = min(d, sp.pull) / d
                    f.x += (x - f.x) * k
                    f.y += (y - f.y) * k
        if sp.rage_s > 0:
            for f in self._in_circle(team, x, y, sp.radius, enemies=False):
                if f.kind == "unit" or f.kind == "building":
                    f.rage_until, f.rage_mult = self.t + sp.rage_s, sp.rage_mult
        if sp.clone:
            for f in self._in_circle(team, x, y, sp.radius, enemies=False):
                if f.kind == "unit" and f.spec is not None and not f.spec.generic:
                    c = self.add_unit(team, f.spec, f.x + 0.6, f.y, len(f.hps), deploy=0.2, value=0.0)
                    c.hps = [1.0] * len(f.hps)
                    c.body_hp = 1.0
        if sp.dmg > 0 and sp.max_targets:                     # Lightning / Vines: the N highest-hp enemies in the circle
            pool = self._in_circle(team, x, y, sp.radius, air=sp.hits_air or sp.max_targets > 0, ground=True, towers=True)
            pool.sort(key=lambda f: -(f.hps[0] if f.hps else 0.0))
            for f in pool[:sp.max_targets]:
                if sp.stun_s:
                    f.stun = max(f.stun, sp.stun_s)
                self._hit_bodies(f, sp.dmg * (sp.tower_frac if f.kind == "tower" else 1.0), 1, team)
        elif sp.dmg > 0 and sp.split_by_targets:              # Void: per-target damage by the number of targets (696 / 307 / 153 per strike)
            pool = self._in_circle(team, x, y, sp.radius, towers=True)
            nb = sum(len(f.hps) for f in pool if f.kind != "tower") + sum(1 for f in pool if f.kind == "tower")
            mult = 1.0 if nb <= 1 else (307.0 / 696.0 if nb <= 4 else 153.0 / 696.0)
            for f in pool:
                self._hit_bodies(f, sp.dmg * mult * (sp.tower_frac if f.kind == "tower" else 1.0), len(f.hps), team)
        elif sp.dmg > 0 and sp.duration <= 0:
            self._area(team, x, y, sp.radius, sp.dmg, sp.hits_air, sp.hits_ground, sp.tower_frac, sp.stun_s, bmult=sp.building_mult)
        elif sp.dmg > 0 and sp.duration > 0:     # damage over time: four pulses (cheap approximation)
            for i in range(4):
                self.pending.append((self.t + (i + 0.5) * sp.duration / 4, "dot", (team, sp, x, y, sp.dmg / 4)))
        elif sp.stun_s > 0:
            for f in self._in_circle(team, x, y, sp.radius, towers=True):
                f.stun = max(f.stun, sp.stun_s)
        if sp.spawn:
            u = C.unit_by_char(sp.spawn, sp.level, sp.card, value=3.0 / max(1, sp.spawn_n))
            if u is not None and u.hp > 0:
                if sp.spawn_over > 0:                         # Graveyard: one body at a time around the circle
                    n = max(1, sp.spawn_n)
                    for i in range(n):
                        ang = 2.399 * i                       # golden-angle spiral: deterministic spread
                        rr = sp.radius * 0.7 * math.sqrt((i + 0.5) / n)
                        self.pending.append((self.t + i * sp.spawn_over / n, "spawn",
                                             (team, u, x + rr * math.cos(ang), y + rr * math.sin(ang), 1, tag)))
                else:
                    self.add_unit(team, u, x, y, sp.spawn_n, deploy=0.4, tag=tag)

    def step(self, dt: float = 0.1) -> None:
        if self.over:
            return
        self.t += dt
        self._regen(dt)
        self._apply_pending()
        ents = self.ents
        # what _acquire may pick from: never a tower (a troop's default tower comes from lane_tower)
        foes_of = ([e for e in ents if e.team == 1 and e.hps and e.kind != "tower"], [e for e in ents if e.team == 0 and e.hps and e.kind != "tower"])
        for e in ents:
            if not e.hps:
                continue
            if e.deploy > 0:
                e.deploy -= dt
                continue
            if e.kind == "tower":
                if not e.active:
                    if e.wake_at is not None and self.t >= e.wake_at:
                        e.active = True
                    else:
                        continue
            if e.stun > 0:
                e.stun -= dt
                continue
            # buildings: lifetime decay and spawns
            if e.kind == "building":
                if e.spec is not None and e.spec.elixir_every:
                    e.elx_t -= dt
                    if e.elx_t <= 0:
                        e.elx_t += e.spec.elixir_every
                        self.elixir[e.team] = min(10.0, self.elixir[e.team] + 1.0)
                if e.life is not None:
                    e.life -= dt
                    decay = e.max_hp / max(1.0, e.spec.lifetime or 30.0) * dt
                    e.hps[0] -= decay
                    if e.life <= 0 or e.hps[0] <= 0:
                        e.hps = []
                        self._on_death(e)
                        continue
            if e.next_spawn is not None:
                e.next_spawn -= dt
                if e.next_spawn <= 0:
                    sp = e.spec
                    u = C.unit_by_char(sp.spawn_char, e.level or 4, sp.card)
                    if u is not None:
                        oy = -1.0 if e.team == 0 else 1.0
                        self.add_unit(e.team, u, e.x, e.y + oy, sp.spawn_n, deploy=0.3)
                    e.next_spawn = sp.spawn_pause
            if e.dmg <= 0:
                continue
            foes = foes_of[e.team]
            tg = e.target
            if tg is not None and not tg.hps:
                tg = None
                e.target = None
                e.attacking = False
            reach_extra = e.radius + e.spread * 0.3
            if tg is not None:
                d = math.hypot(tg.x - e.x, tg.y - e.y) - tg.radius - tg.spread * 0.3 - reach_extra
                if e.kind != "unit":
                    if d > e.rng:
                        tg = None
                elif e.attacking:
                    if d > e.rng + 0.5:
                        e.attacking = False
                        if not e.locked:
                            tg = None
                elif e.locked:
                    if d > e.sight * 1.5:
                        tg = None
                        e.locked = False
                else:
                    tg = None       # walking to a default target: look again
            if tg is None:
                tg = self._acquire(e, foes)
                if tg is not e.target:
                    e.attacking = False
                    e.lock_t = 0.0
                e.target = tg
                e.locked = tg is not None and tg.kind != "tower" and e.kind == "unit"
                if tg is None:
                    continue
            d = math.hypot(tg.x - e.x, tg.y - e.y) - tg.radius - tg.spread * 0.3 - reach_extra
            if d <= e.rng + (0.5 if e.attacking else 1e-6):
                if not e.attacking:
                    e.attacking = True
                    first = e.spec.first_s if e.spec is not None else (TOWER_ACQUIRE_S if e.kind == "tower" else 0.0)
                    if e.cd < first:
                        e.cd = first
                    if e.kind == "unit" and tg.kind == "unit":
                        e.locked = True
                e.cd -= dt * (e.rage_mult if e.rage_until > self.t else 1.0)
                if e.cd <= 0:
                    e.cd += e.hit_s
                    self._attack(e, tg)
                    if e.spec is not None and e.spec.ramp:
                        e.lock_t += e.hit_s
            elif e.speed > 0:
                if e.attacking:
                    e.attacking = False
                    e.lock_t = 0.0
                wx, wy = self._waypoint(e, tg.x, tg.y)
                dx, dy = wx - e.x, wy - e.y
                dist = math.hypot(dx, dy)
                if dist > 1e-6:
                    stepd = e.speed * self.pace * dt * (e.rage_mult if e.rage_until > self.t else 1.0)
                    if self.charge_run and e.card in CHARGE_RUN and e.spec.bonly | (e.spec.charge_dmg > 0) and e.walked >= CHARGE_RUN[e.card]:
                        stepd *= 2.0
                    e.walked += stepd
                    if wx == tg.x and wy == tg.y:
                        stepd = min(stepd, max(0.0, d - e.rng) + 0.05)
                    if stepd >= dist:
                        e.x, e.y = wx, wy
                    else:
                        e.x += dx / dist * stepd
                        e.y += dy / dist * stepd
                if e.cd > 0:
                    e.cd = max(0.0, e.cd - dt)
        for e in ents:
            if not e.hps:
                self.ents = [e for e in ents if e.hps]
                break

    def _attack(self, e: Ent, tg: Ent) -> None:
        dmg = e.dmg
        sp0 = e.spec
        if e.kind == "tower":
            v = TOWER_PROJ_SPEED.get(e.tkey) or 0.0
            if v > 0:
                # the shot is in the air: it lands on that target (if it still lives) after the flight; the tower keeps firing meanwhile
                fl = max(0.0, math.hypot(tg.x - e.x, tg.y - e.y) - e.radius) / v
                self.pending.append((self.t + fl, "hit", (e.team, tg.id, dmg)))
                return
        if sp0 is not None and sp0.charge_dmg and e.walked >= sp0.charge_after:
            dmg = sp0.charge_dmg                          # round 19: a charge / dash / jump hit
        e.walked = 0.0
        if tg.kind == "tower" and e.kind != "tower":
            dmg *= self.troop_tower_mult[e.team]
            soft = self.troop_tower_soft[e.team]
            if soft is not None:
                done = self.troop_dealt.get(tg.id, 0.0)
                if done >= soft[0]:
                    dmg *= soft[1]
                self.troop_dealt[tg.id] = done + dmg * len(e.hps)
            if self.variant is not None:
                dmg *= self.variant.tower_mult   # judge only: real pushes deal less than this sim predicts (body blocking, retargets)
        kamikaze = e.card in KAMIKAZE or (sp0 is not None and sp0.kamikaze)
        if e.spec is not None and e.spec.ramp:
            for lim, mul in INFERNO_RAMP:
                if e.lock_t < lim:
                    dmg *= mul
                    break
        n = len(e.hps) if e.kind != "tower" else 1
        if e.splash > 0:
            # each body's splash centred on the target; n bodies -> n hits (rarely > 1 for splash units)
            for _ in range(n):
                self._area(e.team, tg.x, tg.y, e.splash + tg.radius * 0.5, dmg, e.hits_air, e.hits_ground,
                           exclude_towers=tg.kind != "tower")
                if not tg.hps:
                    break
            if e.spec is not None and e.spec.stun_s:
                tg.stun = max(tg.stun, e.spec.stun_s)
            if kamikaze:
                e.hps = []          # spent on its hit (no value counted as lost: it did its job)
                self._on_death(e)
            return
        for _ in range(n):
            if not tg.hps:
                break
            self._hit_bodies(tg, dmg, 1, e.team)
        if e.spec is not None and e.spec.stun_s:
            tg.stun = max(tg.stun, e.spec.stun_s)
        if kamikaze:
            e.hps = []
            self._on_death(e)       # Battle Ram -> 2 Barbarians, Suspicious Bush -> 2 Bush Goblins (spirits: no death spawn)

    def run(self, seconds: float, dt: float = 0.1) -> "Arena":
        end = self.t + seconds - 1e-9
        while self.t < end and not self.over:
            self.step(dt)
        return self

    # ---- reading the board --------------------------------------------------------------------------------------------------------------
    def tower_hp(self, team: int, key: str) -> float:
        e = self.towers[team].get(key)
        return e.hps[0] if (e is not None and e.hps) else 0.0

    def tower_hps(self) -> dict:
        return {(team, k): self.tower_hp(team, k) for team in (0, 1) for k in ("left", "right", "king")}

    def units(self, team: Optional[int] = None) -> list[Ent]:
        return [e for e in self.ents if e.kind != "tower" and e.hps and (team is None or e.team == team)]

    def alive_value(self, team: int) -> float:
        return sum(e.value * len(e.hps) * (1.0 if len(e.hps) > 1 else max(0.2, e.hps[0] / max(1.0, e.body_hp)))
                   for e in self.ents if e.team == team and e.kind != "tower" and e.hps)

    def clone(self) -> "Arena":
        a = Arena.__new__(Arena)
        a.t = self.t
        a._nid = self._nid
        a.elixir = list(self.elixir)
        a.leaked = list(self.leaked)
        a.spent = list(self.spent)
        a.killed_value = list(self.killed_value)
        a.lost_value = list(self.lost_value)
        a.tower_dmg = list(self.tower_dmg)
        a.crowns = list(self.crowns)
        a.pending = list(self.pending)
        a.levels = self.levels
        a.default_level = self.default_level
        a.over, a.winner, a.record, a.events = self.over, self.winner, False, []
        a.variant = self.variant
        a.pace, a.charge_run = self.pace, self.charge_run
        a.troop_tower_mult = self.troop_tower_mult
        a.troop_tower_soft = self.troop_tower_soft
        a.troop_dealt = dict(self.troop_dealt)
        mp = {}
        ents = []
        for e in self.ents:
            n = Ent()
            _copy_ent(n, e)
            n.hps = list(e.hps)
            mp[id(e)] = n
            ents.append(n)
        for n in ents:
            if n.target is not None:
                n.target = mp.get(id(n.target))
                if n.target is None:
                    n.locked = n.attacking = False
        a.ents = ents
        a.towers = {team: {k: (mp.get(id(v)) if v is not None else None) for k, v in self.towers[team].items()} for team in (0, 1)}
        return a


__all__ = ["Arena", "Ent", "TOWER_POS", "BRIDGES", "regen_period"]
