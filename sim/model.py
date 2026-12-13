"""Calibrated model on top of crsim (crsim itself is not edited: everything here subclasses or wraps it).

    p = Params.load(path) / Params()            # Params() = the plain crsim model ("before")
    a = build_arena(state, p, tmax=None)        # CalibArena (crsim.arena.Arena subclass) with the fitted numbers applied
    a, h0, died = replay_window(win, H, p)      # one archive window (sim.archive) replayed with the logged later deploys injected

What a Params carries (all fitted by sim/fit.py on the 'fit' matches; defaults = plain crsim):
- per-card multipliers on hit points / damage / speed (speed from the logged tracks, hp / damage from the windows), with shrinkage
  toward a per-role default (tank / swarm / other) when a card has few samples;
- a retarget / distraction pause: a troop that switches to a NEW non-tower target stands still `retarget_s` (real units hesitate, turn
  and walk around each other; crsim switches instantly);
- body blocking: ground squads (and buildings / towers, immovable) push each other apart by mass (hit points), `collide` on/off;
- troop damage on crown towers x `tower_mult`;
- unknown units: hit points / dps per coarse class (hp class x air / ground x ranged) instead of crsim.cards.generic_unit's guesses;
- tower levels: princess max snapped to the level table (1890 / 2030 / 2184 / 2352 ...) and the king from the logged king or the level.
The opponent answer during the look-ahead is sim.policy.
"""
from __future__ import annotations

import dataclasses
import json
import math
from pathlib import Path
from typing import Optional

from crsim import cards as C
from crsim import fromstate as FS
from crsim.arena import Arena

PRINCESS_LEVELS = (1400.0, 1512.0, 1624.0, 1750.0, 1890.0, 2030.0, 2184.0, 2352.0, 2534.0, 2734.0, 2926.0, 3144.0, 3380.0)
KING_RATIO = 1.6          # king max / princess max at the same level (ASSUMPTION, used only when no king reading is logged)
TANKS = {"Giant", "P.E.K.K.A", "Golem", "Royal Giant", "Goblin Giant", "Electro Giant", "Elixir Golem", "Giant Skeleton", "Mega Knight",
         "Lava Hound", "Battle Ram", "Ram Rider", "Hog Rider", "Balloon", "Royal Hogs"}


def snap_princess(hp: float) -> float:
    """The level-table princess max nearest to a reading (a full tower reads its max)."""
    if not hp or hp <= 0:
        return 0.0
    return min(PRINCESS_LEVELS, key=lambda v: abs(v - hp))


def king_for_princess(p: Optional[float]) -> Optional[float]:
    return round(p * KING_RATIO) if p else None


def role(card: str) -> str:
    if card in TANKS:
        return "tank"
    cs = C.card_spec(card, 4)
    if cs is not None and cs.bodies >= 3:
        return "swarm"
    return "other"


def generic_class(spec) -> str:
    hpc = "light" if spec.hp < 400 else ("heavy" if spec.hp >= 1300 else "medium")
    return f"{hpc}/{'air' if spec.flying else 'ground'}/{'ranged' if spec.rng >= 3.0 else 'melee'}"


@dataclasses.dataclass
class Params:
    hp: dict = dataclasses.field(default_factory=dict)          # card -> multiplier
    dmg: dict = dataclasses.field(default_factory=dict)
    speed: dict = dataclasses.field(default_factory=dict)
    role_hp: dict = dataclasses.field(default_factory=dict)     # role -> multiplier (cards without their own)
    role_dmg: dict = dataclasses.field(default_factory=dict)
    role_speed: dict = dataclasses.field(default_factory=dict)
    generic: dict = dataclasses.field(default_factory=dict)     # generic class -> {"hp": .., "dps": .., "speed": ..}
    tower_mult: float = 1.0
    retarget_s: float = 0.0
    collide: bool = False
    tower_levels: bool = False
    push_k: float = 1.0          # share of the overlap removed per step

    @property
    def plain(self) -> bool:
        return (not self.hp and not self.dmg and not self.speed and not self.role_hp and not self.role_dmg and not self.role_speed
                and not self.generic and self.tower_mult == 1.0 and self.retarget_s == 0.0 and not self.collide and not self.tower_levels)

    def save(self, path: Path) -> None:
        Path(path).write_text(json.dumps(dataclasses.asdict(self), indent=1, sort_keys=True), encoding="utf-8")

    @classmethod
    def load(cls, path: Path) -> "Params":
        d = json.loads(Path(path).read_text(encoding="utf-8"))
        return cls(**{k: v for k, v in d.items() if k in {f.name for f in dataclasses.fields(cls)}})

    def copy(self, **kw) -> "Params":
        d = {f.name: (dict(getattr(self, f.name)) if isinstance(getattr(self, f.name), dict) else getattr(self, f.name))
             for f in dataclasses.fields(self)}
        d.update(kw)
        return Params(**d)


DEFAULT_PATH = Path(__file__).resolve().parent / "calibrated.json"


def load_default() -> Params:
    """The fitted parameters shipped in sim/calibrated.json (plain crsim when the file is missing)."""
    try:
        return Params.load(DEFAULT_PATH)
    except (OSError, ValueError, TypeError):
        return Params()


class CalibVariant:
    """Plugs into crsim's Arena.variant hook (Arena.add_unit calls variant.spec_for): rewrites each UnitSpec with the fitted multipliers.
    tower_mult is read by Arena._attack for troop hits on crown towers."""

    def __init__(self, p: Params):
        self.p = p
        self.tower_mult = float(p.tower_mult)
        self._cache: dict = {}

    def spec_for(self, team: int, spec):
        key = (spec.card, spec.char, spec.level, spec.hp, spec.flying, spec.rng, spec.speed)
        s = self._cache.get(key)
        if s is not None:
            return s
        p = self.p
        kw = {}
        if spec.generic:
            g = p.generic.get(generic_class(spec))
            if g:
                if g.get("hp"):
                    kw["hp"] = float(g["hp"])
                if g.get("dps"):
                    kw["dmg"] = float(g["dps"]) * spec.hit_s
                if g.get("speed") and spec.speed > 0:
                    kw["speed"] = float(g["speed"])
        else:
            r = role(spec.card) if spec.card else "other"
            hm = p.hp.get(spec.card, p.role_hp.get(r, 1.0))
            dm = p.dmg.get(spec.card, p.role_dmg.get(r, 1.0))
            vm = p.speed.get(spec.card, p.role_speed.get(r, 1.0))
            if not spec.building:
                for f, m in (("hp", hm), ("dmg", dm), ("speed", vm), ("charge_dmg", dm), ("death_dmg", dm)):
                    v = getattr(spec, f, 0.0)
                    if m != 1.0 and isinstance(v, (int, float)) and v:
                        kw[f] = v * m
        s = dataclasses.replace(spec, **kw) if kw else spec
        self._cache[key] = s
        return s


class CalibArena(Arena):
    """crsim Arena + body blocking and a retarget pause (see the module doc)."""
    params: Params = Params()

    def clone(self) -> "CalibArena":
        a = Arena.clone(self)
        a.__class__ = CalibArena
        a.params = self.params
        return a

    def _acquire(self, e, foes):
        tg = Arena._acquire(self, e, foes)
        rs = self.params.retarget_s
        if rs > 0 and e.kind == "unit" and tg is not None and tg.kind != "tower" and tg is not e.target and e.target is not None:
            e.stun = max(e.stun, rs)        # a pause, not a stun: crsim's stun simply skips the troop's move / attack for that long
        return tg

    def step(self, dt: float = 0.1) -> None:
        Arena.step(self, dt)
        if self.params.collide and not self.over:
            self._collide()

    def _collide(self) -> None:
        k = self.params.push_k
        movers = []
        fixed = []
        for e in self.ents:
            if not e.hps or e.flying:
                continue
            if e.kind == "unit" and e.deploy <= 0:
                movers.append(e)
            elif e.kind in ("building", "tower"):
                fixed.append(e)
        if not movers:
            return
        n = len(movers)
        for i in range(n):
            a = movers[i]
            ra = a.radius + a.spread * 0.3
            ma = a.body_hp * len(a.hps)
            for j in range(i + 1, n):
                b = movers[j]
                rb = b.radius + b.spread * 0.3
                dx, dy = b.x - a.x, b.y - a.y
                d = math.hypot(dx, dy)
                ov = ra + rb - d
                if ov <= 0:
                    continue
                if d < 1e-6:
                    dx, dy, d = 0.0, (1.0 if a.team == 0 else -1.0), 1.0
                mb = b.body_hp * len(b.hps)
                wa = mb / max(1.0, ma + mb)
                ux, uy = dx / d, dy / d
                s = ov * k
                a.x -= ux * s * wa
                a.y -= uy * s * wa
                b.x += ux * s * (1.0 - wa)
                b.y += uy * s * (1.0 - wa)
            for f in fixed:
                rf = f.radius
                dx, dy = a.x - f.x, a.y - f.y
                if f.kind == "tower":       # square footprint: push out along the shallow axis
                    ox, oy = rf + ra - abs(dx), rf + ra - abs(dy)
                    if ox > 0 and oy > 0:
                        if ox < oy:
                            a.x += ox * (1 if dx >= 0 else -1)
                        else:
                            a.y += oy * (1 if dy >= 0 else -1)
                    continue
                d = math.hypot(dx, dy)
                ov = rf + ra - d
                if ov > 0 and d > 1e-6:
                    a.x += dx / d * ov
                    a.y += dy / d * ov


def _apply_tower_levels(state: dict, tmax: Optional[dict]) -> dict:
    """A copy of the state whose towers_max carries the level-snapped princess max and the king max (tmax from
    sim.archive.match_tower_max, else snapped from the state's own readings)."""
    st = dict(state)
    tm = dict(st.get("towers_max") or {})
    for team, side in ((0, "your"), (1, "enemy")):
        p = (tmax or {}).get("princess", {}).get(team) if tmax else None
        if not p:
            cand = [tm.get(f"{side}_princess")] + [(st.get("towers_abs") or {}).get(f"{side}_{k}") for k in ("left", "right")]
            vals = [float(v) for v in cand if isinstance(v, (int, float)) and 0 < v < 5000]
            p = snap_princess(max(vals)) if vals else None
            # a damaged tower reads below its max: only a value above every level below it is trusted
        if p:
            tm[f"{side}_princess"] = p
        k = (tmax or {}).get("king", {}).get(team) if tmax else None
        k = k or king_for_princess(p)
        if k:
            tm[f"{side}_king"] = k
    st["towers_max"] = tm
    # crsim reads the king max from towers_max['<side>_king']: same key scheme as fromstate._tower_hp
    return st


def build_arena(state: dict, p: Optional[Params] = None, tmax: Optional[dict] = None, enemy_level: Optional[int] = None) -> Arena:
    """crsim.fromstate.build_arena with the calibration applied. p None or plain -> exactly the old arena (a plain crsim Arena)."""
    if "units" in state and "enemy_units" not in state and "friendly_units" not in state:
        from .core import frame_to_state
        state = frame_to_state(state)
    if p is None or p.plain:
        return FS.build_arena(state, enemy_level=enemy_level)
    if p.tower_levels:
        state = _apply_tower_levels(state, tmax)
    a0 = Arena.__new__(CalibArena)
    # build through crsim with the variant set from the start: fromstate creates the Arena itself, so build plain and re-add
    base = FS.build_arena(state, enemy_level=enemy_level)
    a0.__dict__.update(base.__dict__)
    a0.params = p
    a0.variant = CalibVariant(p)
    a0.ents = []
    for e in base.ents:
        if e.kind == "tower":
            a0.ents.append(e)
            continue
        ne = a0.add_unit(e.team, e.spec, e.x, e.y, len(e.hps), deploy=e.deploy, value=e.value, tag=e.tag)
        frac = e.hps[0] / max(1.0, e.body_hp) if e.hps else 1.0
        if len(e.hps) == 1 and frac < 1.0:
            ne.hps[0] = max(1.0, ne.body_hp * frac)
        if e.life is not None and ne.life is not None:
            ne.life = e.life
    return a0


def replay_window(win: dict, H: float, p: Optional[Params] = None, dt: float = 0.1, snaps: tuple = ()):
    """Replay one sim.archive window H seconds with the logged later deploys injected (as tools/sim_validate.replay).
    Returns (arena, start tower hps, {track_id: death time} of the tracks present at t0). snaps: horizons < H whose tower hps are put in
    arena.snaps[h]."""
    st = win["st"]
    a = build_arena(st, p, win.get("tmax"))
    a.snaps = {}
    pend = sorted(snaps)
    h0 = a.tower_hps()
    tagged = {e.tag[1]: e for e in a.units() if isinstance(e.tag, tuple) and e.tag[0] == "seen"}
    died: dict = {}
    deck = list(st.get("opponent", {}).get("seen") or [])
    inj = win["inject"]
    j = 0
    t0 = a.t
    our = list(C.our_levels())
    while a.t < t0 + H - 1e-9 and not a.over:
        while j < len(inj) and inj[j][0] <= a.t - t0 + 1e-9:
            u = inj[j][1]
            j += 1
            team = 1 if u.get("team") == "enemy" else 0
            name, _ = FS.resolve_type(u, deck if team == 1 else our, 4)
            x, y = FS.ground_tile(u)
            if name and any(e.card == name and e.team == team and math.hypot(e.x - x, e.y - y) < 2.0 for e in a.units(team)):
                continue
            if name:
                cs = C.card_spec(name, a.level_of(team, name))
                if cs is None or cs.kind == "spell":
                    continue
                for spec, n in cs.units:
                    a.add_unit(team, spec, x, y, n, deploy=max(0.0, spec.deploy_s - float(u.get("age_s") or 0.0)))
            else:
                a.add_unit(team, C.generic_unit(u.get("coarse") if isinstance(u.get("coarse"), dict) else None), x, y, 1, deploy=0.0)
        a.step(dt)
        for tid, e in tagged.items():
            if tid not in died and not e.hps:
                died[tid] = a.t - t0
        while pend and a.t - t0 >= pend[0] - 1e-9:
            a.snaps[pend.pop(0)] = a.tower_hps()
    for h in pend:
        a.snaps[h] = a.tower_hps()
    return a, h0, died


__all__ = ["Params", "CalibArena", "CalibVariant", "build_arena", "replay_window", "snap_princess", "king_for_princess", "load_default",
           "role", "generic_class"]
