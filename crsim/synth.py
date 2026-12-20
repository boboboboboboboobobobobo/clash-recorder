"""Arena -> recorder-format state (state/latest.json shape) from OUR side, with optional perception noise. Used by the self-play harness
(tools/selfplay.py), the planner tests and the advise.py adapter, so both engines see the same kind of input the live recorder writes.

Perception emulation (defaults follow what the logs show): swarm cards show `swarm_badges` badges (live ~1), a unit is typed with probability
`typing_rate` (untyped units keep the coarse class), badges sit body_dy above the ground point, velocities come from the previous call."""
from __future__ import annotations

import math
import os
import random
from typing import Optional

from clash_recorder import tiles as T

from . import cards as C
from . import fromstate as FS
from .arena import Arena

# SP_SWARM_FRAC: share of a swarm's bodies the recorder reports as separate units (0 = the old rule: swarm_badges, 1 badge).
# Real matches of 2026-12-19 (state/matches, 24,506 samples): 3 or more Skeletons at once on 46 % of the samples that show any, 8 or more on
# 14 %; Barbarians 3+ on 47 %, Bats 3+ on 51 %. One badge per swarm, measured on older recordings, no longer describes the recorder.
SWARM_FRAC = float(os.environ.get("SP_SWARM_FRAC") or 0.0)

WIN = {"left": 0, "top": 0, "width": 524, "height": 868, "screen_w": 524, "screen_h": 868}
SIDE_KEYS = {0: "your", 1: "enemy"}


def _speed_class(v: float) -> str:
    return FS._speed_class(v)


def coarse_of(e) -> dict:
    sp = e.spec
    hp = e.body_hp
    return {"air_ground": "air" if e.flying else "ground", "speed": _speed_class(e.speed),
            "range": "ranged" if e.rng >= 3.0 else "melee", "hp_class": FS._hp_class(hp),
            "archetype": "building" if e.is_building else ("swarm" if e.n >= 3 else ("ranged_unit" if e.rng >= 3.0 else "melee_fighter")),
            "_card": sp.card if sp is not None else None}


class Perceiver:
    """Stateful: keeps first-seen times and last positions so age_s / vx / vy look like the recorder's tracks."""

    def __init__(self, typing_rate: float = 1.0, swarm_badges: int = 1, seed: int = 0, jitter_px: float = 0.0, elixir_noise: float = 0.0):
        self.typing_rate = typing_rate
        self.swarm_badges = swarm_badges
        self.rng = random.Random(seed)
        self.first: dict = {}
        self.last: dict = {}
        self.typed: dict = {}
        self.jitter = jitter_px
        self.elixir_noise = elixir_noise
        self.opp_seen: list = []
        self.opp_plays: list = []
        self.prev_t = None
        self.prev_tower: dict = {}

    def note_enemy_play(self, card: str, t: float) -> None:
        if card not in self.opp_seen:
            self.opp_seen.append(card)
        self.opp_plays.append((t, card))

    def _badges(self, a: Arena, team: int) -> list:
        out = []
        for e in a.units(team):
            if e.deploy > 0.6:
                continue
            nb = e.n if e.n <= 2 else max(1, min(8, round(SWARM_FRAC * e.n))) if SWARM_FRAC > 0 else min(e.n, self.swarm_badges)
            if e.id not in self.typed:
                self.typed[e.id] = self.rng.random() < (1.0 if team == 0 else self.typing_rate)
            typed = self.typed[e.id]
            card = e.spec.card if e.spec is not None else None
            if card in ("GoblinBrawler",) or (e.spec is not None and e.spec.value <= C.SPAWN_TOKEN_VALUE + 1e-9 and card in (None, "")):
                card = None
            for b in range(nb):
                ang = 2 * math.pi * b / max(1, nb)
                gx = e.x + (e.spread * 0.5 * math.cos(ang) if nb > 1 else 0.0)
                gy = e.y + (e.spread * 0.5 * math.sin(ang) if nb > 1 else 0.0)
                xr, yr = T.tile_to_ref(gx, gy)
                key = (e.id, b)
                tname = card if typed else None
                if tname and e.spec is not None and e.spec.char not in ("generic",) and C.card_record(tname) is None:
                    tname = None
                u = {"team": "friendly" if team == 0 else "enemy", "type": tname, "coarse": coarse_of(e),
                     "hp": round(e.hps[0] / max(1.0, e.body_hp), 3) if e.hps else 0.0, "track_id": e.id * 10 + b, "stale": False}
                yb = yr - FS.body_dy(u)
                if self.jitter:
                    xr += self.rng.gauss(0, self.jitter)
                    yb += self.rng.gauss(0, self.jitter)
                u["x"], u["y"] = round(xr, 1), round(yb, 1)
                self.first.setdefault(key, a.t)
                u["age_s"] = round(a.t - self.first[key], 2)
                if key in self.last and self.prev_t is not None and a.t > self.prev_t:
                    lx, ly, lt = self.last[key]
                    u["vx"], u["vy"] = round((u["x"] - lx) / (a.t - lt), 1), round((u["y"] - ly) / (a.t - lt), 1)
                else:
                    u["vx"] = u["vy"] = 0.0
                self.last[key] = (u["x"], u["y"], a.t)
                u["candidates"] = [] if typed else ([[card, 0.2]] if card else [])
                u["coarse"].pop("_card", None)
                out.append(u)
        return out

    def state(self, a: Arena, hand: list, next_card: Optional[str] = None, opp_cycle: Optional[dict] = None) -> dict:
        towers, tabs, src, mx, rate = {}, {}, {}, {}, {}
        for team in (0, 1):
            sk = SIDE_KEYS[team]
            for k in ("left", "right", "king"):
                name = f"{sk}_{k}"
                e = a.towers[team].get(k)
                if e is None:
                    towers[name], tabs[name], src[name] = None, 0, "destroyed"
                    hp = 0.0
                else:
                    hp = e.hps[0]
                    towers[name] = round(hp / e.max_hp, 3)
                    tabs[name] = int(round(hp))
                    src[name] = "digits+bar"
                    mx[f"{sk}_{'king' if k == 'king' else 'princess'}"] = int(e.max_hp)
                prev = self.prev_tower.get(name)
                rate[name] = round(max(0.0, (prev[0] - hp) / max(0.05, a.t - prev[1])), 1) if prev and a.t > prev[1] else 0.0
                self.prev_tower[name] = (hp, a.t)
        el1 = a.elixir[1] + (self.rng.gauss(0, self.elixir_noise) if self.elixir_noise else 0.0)
        el1 = max(0.0, min(10.0, el1))
        opp = {"elixir_est": round(el1, 1), "elixir_low": round(max(0.0, el1 - 1.5), 1), "elixir_high": round(min(10.0, el1 + 1.5), 1),
               "deploys_seen": len(self.opp_plays), "seen": list(self.opp_seen)}
        if self.opp_plays:
            opp["last_deploy_t"] = self.opp_plays[-1][0]
        if opp_cycle:
            opp["deck"] = opp_cycle
        elif self.opp_seen:
            opp["deck"] = {"order": list(self.opp_seen), "plays_until": {}}
        st = {"status": "ok", "in_match": True, "match": 1, "t": round(a.t, 2), "elixir": round(a.elixir[0], 2), "window": dict(WIN),
              "hand": [{"slot": i, "state": "card", "card": c, "cost": C.cost(c), "name_conf": 1.0} if c else {"slot": i, "state": "empty"}
                       for i, c in enumerate(hand)],
              "next_card": next_card, "towers": towers, "towers_abs": tabs, "tower_hp_abs": tabs, "towers_src": src, "towers_max": mx,
              "hp_loss_rate": rate, "enemy_units": self._badges(a, 1), "friendly_units": self._badges(a, 0), "opponent": opp,
              "age_s": 0.1, "drag_s": 0.4}
        self.prev_t = a.t
        return st


__all__ = ["Perceiver", "WIN", "coarse_of"]
