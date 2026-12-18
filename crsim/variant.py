"""Model mismatch for HONEST self-play: the judge arena is a variant of the simulator the planner plans with.

tools/selfplay.py --honest gives the match arena (the judge) a Variant; the engines keep planning with the plain crsim model. A planner judged
by its own simulator only meets the mismatch of perception noise, which is how self-play said 76 % while the first live matches lost.
What differs, per match (deterministic per seed):
- stats: every (team, card, character) gets its own hit points / damage multiplier (gauss sd STAT_SD, clipped +-2 sd) and speed multiplier
  (sd SPEED_SD): the data are 2023 numbers at assumed levels, and the opponent's levels are guessed;
- troop damage on crown towers x tower_mult, drawn in TOWER_MULT: arena validation (notes/arena_validation.md, 727 windows) found logged
  tower damage ~0.62 x the sim's for pushes above 250 predicted hp (no collisions / body blocking / retarget delays in the sim);
The perception side of the mismatch (delay, dropout, unseen enemy spells, a deploy-based opponent elixir estimate) is HonestPerceiver below.
"""
from __future__ import annotations

import dataclasses
import os
import random

from .synth import Perceiver

STAT_SD = 0.12
SPEED_SD = 0.07
TOWER_MULT = (0.55, 0.85)
# 2026-12-16: SP_REAL=1 makes the judge move its troops at the measured speed, with the charge run, and land troop hits on towers in full (real
# Hog Rider hits read 239 / 478 / 956 = 1, 2, 4 x the table damage at level 8).
REAL = os.environ.get("SP_REAL") == "1"


class Variant:
    def __init__(self, seed, stat_sd: float = STAT_SD, speed_sd: float = SPEED_SD, tower_mult=TOWER_MULT):
        if REAL:
            speed_sd, tower_mult = 0.01, 1.0
        self.rng = random.Random(f"variant-{seed}")
        self.stat_sd, self.speed_sd = stat_sd, speed_sd
        self.tower_mult = self.rng.uniform(*tower_mult) if isinstance(tower_mult, (tuple, list)) else float(tower_mult)
        self._cache: dict = {}

    def _mult(self, sd: float) -> float:
        return 1.0 + max(-2 * sd, min(2 * sd, self.rng.gauss(0.0, sd)))

    def spec_for(self, team: int, spec):
        key = (team, spec.card, spec.char, spec.level)
        s = self._cache.get(key)
        if s is None:
            hm, dm, vm = self._mult(self.stat_sd), self._mult(self.stat_sd), self._mult(self.speed_sd)
            kw = {}
            for f, m in (("hp", hm), ("dmg", dm), ("speed", vm), ("death_dmg", dm), ("charge_dmg", dm), ("spawn_dmg", dm)):
                if hasattr(spec, f) and isinstance(getattr(spec, f), (int, float)) and getattr(spec, f):
                    kw[f] = getattr(spec, f) * m
            s = dataclasses.replace(spec, **kw) if kw else spec
            self._cache[key] = s
        return s


class HonestPerceiver(Perceiver):
    """Perceiver with the live recorder's blind spots:
    - delay: the state shows the board DELAY_S old (the arena snapshot handed in by the harness; the harness keeps the history);
    - dropout: each enemy badge is missing from a frame with probability `dropout`, NEVER_SEEN of the enemy squads are never seen at all
      (the archive's 'invisible damage': logged 74-81 hp per 6 s where the sim predicted 0), and a unit is not seen before SEEN_AFTER_S;
    - our own units: typed with probability `friendly_typing` (live 20261127-172425_m5 showed our Valkyrie as 'Giant');
    - unseen spells: an enemy spell is not noted (the recorder cannot see spells) and does not lower the elixir estimate;
    - opponent elixir: estimated like the recorder from VISIBLE deploys (regen from 5 at t 0, minus each first-seen card's cost), + noise.
    """
    SEEN_AFTER_S = 0.5

    def __init__(self, *a, dropout: float = 0.12, never_seen: float = 0.08, friendly_typing: float = 0.85, **k):
        super().__init__(*a, **k)
        self.friendly_typing = friendly_typing
        self.dropout = dropout
        self.never_seen = never_seen
        self.hidden: dict = {}
        self.est = 5.0
        self.est_t = 0.0
        self.charged: set = set()
        self._live_opp = None

    def note_enemy_play(self, card: str, t: float, is_spell: bool = False) -> None:
        if is_spell:
            return
        super().note_enemy_play(card, t)

    def _badges(self, a, team: int) -> list:
        if team == 0:
            for e in a.units(0):
                if e.id not in self.typed:
                    self.typed[e.id] = self.rng.random() < self.friendly_typing
        out = super()._badges(a, team)
        if team == 1:
            keep = []
            for u in out:
                eid = u["track_id"] // 10
                if eid not in self.hidden:
                    self.hidden[eid] = self.rng.random() < self.never_seen
                if self.hidden[eid] or self.rng.random() < self.dropout:
                    continue
                keep.append(u)
            out = keep
        return out

    def update_estimate(self, a) -> None:
        """Recorder-like opponent elixir estimate: regen, minus the cost of each enemy squad the first time it is visible."""
        from .arena import regen_period
        from . import cards as C
        dt = max(0.0, a.t - self.est_t)
        self.est = min(10.0, self.est + dt / regen_period(a.t))
        self.est_t = a.t
        for e in a.units(1):
            if e.id in self.charged or e.deploy > 0.6 - self.SEEN_AFTER_S or e.spec is None:
                continue
            self.charged.add(e.id)
            src = e.tag if isinstance(e.tag, tuple) and e.tag and e.tag[0] == "card" else None
            if src is None:
                continue                              # death spawns / spawner units are not deploys
            cs = C.card_spec(src[1], e.level or 4)
            if cs is not None and src[2] not in self.charged:
                self.charged.add(src[2])
                self.est = max(0.0, self.est - cs.cost)

    def state(self, a, hand, next_card=None, opp_cycle=None, true_elixir1: float = None) -> dict:
        self.update_estimate(a)
        real = a.elixir[1]
        a.elixir[1] = self.est                         # the parent reads the estimate from the arena (+ its noise)
        try:
            st = super().state(a, hand, next_card, opp_cycle)
        finally:
            a.elixir[1] = real
        if LIVE_OPP:
            # 2026-12-13: the opponent elixir numbers come from the LIVE estimator (clash_recorder.opponent.OpponentModel) fed with the
            # perceived units, so engines are trained and judged on the same estimate they get in real games
            if self._live_opp is None:
                import json
                from pathlib import Path
                from clash_recorder.opponent import OpponentModel
                kb = json.loads((Path(__file__).resolve().parent.parent / "cards.json").read_text(encoding="utf-8"))
                self._live_opp = OpponentModel(kb)
            try:
                self._live_opp.update(float(a.t), st.get("enemy_units") or [])
                sn = self._live_opp.snapshot()
                st.setdefault("opponent", {}).update({k: sn[k] for k in ("elixir_est", "elixir_low", "elixir_high")})
            except Exception:  # noqa: BLE001
                pass
        if os.environ.get("SP_OPP_TRUE") == "1":       # experiment only: what a perfect opponent-elixir estimate would be worth
            st.setdefault("opponent", {}).update({"elixir_est": round(real, 2), "elixir_low": round(real, 2), "elixir_high": round(real, 2)})
        return st


import os as _os  # noqa: E402
LIVE_OPP = _os.environ.get("SIM_LIVE_OPP", "1") != "0"

__all__ = ["Variant", "HonestPerceiver"]
