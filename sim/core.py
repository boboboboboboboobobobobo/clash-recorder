"""State conversion, rollouts and the look-ahead over crsim.arena.Arena (see sim/__init__.py).

Coordinates: plays and frames are in reference pixels (524 x 868) as brain_options / brain_feats use them; the arena works in tiles
(clash_recorder.tiles.ref_to_tile). Team 0 = us (bottom), team 1 = the enemy.

Look-ahead model (ASSUMPTIONS, all stated in notes/sim_report.md):
- the enemy plays NOTHING during the horizon (only what is already on the board, plus its towers); a look-ahead therefore measures what our
  play does against the current board, not against a reply;
- score = net tower damage (hp dealt - hp taken) + TRADE_W x elixir trade (enemy value destroyed - ours, elixir) + ALIVE_W x (value of our
  troops still alive at the end - elixir we spent). The weights are a choice, not fitted.
Deterministic: crsim has no random numbers, and options are evaluated on clones of one arena.
"""
from __future__ import annotations

import time
from typing import Optional

from clash_recorder import tiles as T
from crsim import cards as C
from crsim import fromstate as FS
from crsim.arena import Arena

TRADE_W = 150.0
ALIVE_W = 50.0
LANES = ("left", "right", "king")


def frame_to_state(frame: dict) -> dict:
    """A brain_feats frame (units in reference px, towers as fractions) as the recorder-state dict crsim.fromstate.build_arena reads."""
    def conv(u):
        return {"x": u.get("x"), "y": u.get("y"), "hp": u.get("hp"), "type": u.get("type"), "track_id": u.get("track_id"),
                "team": u.get("team"), "coarse": {"air_ground": "air" if u.get("air") else "ground"}}
    us = [u for u in frame.get("units") or [] if isinstance(u, dict)]
    return {"t": frame.get("t") or 0.0, "elixir": frame.get("elixir") or 0.0, "towers": frame.get("towers") or {},
            "opponent": {"elixir_est": frame.get("opp_elixir")},
            "enemy_units": [conv(u) for u in us if u.get("team") == "enemy"],
            "friendly_units": [conv(u) for u in us if u.get("team") == "friendly"]}


def arena_from(state: dict, enemy_level: Optional[int] = None, params=None, tmax: Optional[dict] = None) -> Arena:
    """crsim Arena for a recorder state (has enemy_units / friendly_units) or a brain frame (has units). params: a sim.model.Params
    (None = the plain crsim model); tmax: per-match tower maxima (sim.archive.match_tower_max) for the tower-level fix."""
    if "units" in state and "enemy_units" not in state and "friendly_units" not in state:
        state = frame_to_state(state)
    if params is not None:
        from . import model as M
        return M.build_arena(state, params, tmax, enemy_level=enemy_level)
    return FS.build_arena(state, enemy_level=enemy_level)


def play_tile(play: dict) -> tuple:
    """(col, row) tile of a play given in reference px."""
    return T.ref_to_tile(float(play["x"]), float(play["y"]))


def apply_play(a: Arena, play: Optional[dict], team: int = 0, pay: bool = True) -> bool:
    """Deploy a candidate play (None = hold) on `a`. Falls back to not paying when the arena's elixir estimate is short (the recorder's
    elixir reading and the option list can disagree by a fraction)."""
    if play is None or not play.get("card"):
        return True
    x, y = play_tile(play)
    if a.deploy_card(team, play["card"], x, y, pay=pay):
        return True
    return a.deploy_card(team, play["card"], x, y, pay=False)


def _snap(a: Arena) -> dict:
    return {"hp": a.tower_hps(), "killed": list(a.killed_value), "lost": list(a.lost_value), "spent": list(a.spent)}


def outcome(a: Arena, s0: dict) -> dict:
    hp1 = a.tower_hps()
    lost = {team: {k: max(0.0, s0["hp"][(team, k)] - hp1[(team, k)]) for k in LANES} for team in (0, 1)}
    taken, dealt = sum(lost[0].values()), sum(lost[1].values())
    trade = (a.killed_value[0] - s0["killed"][0]) - (a.lost_value[0] - s0["lost"][0])
    ours = a.units(0)
    return {"dealt": dealt, "taken": taken, "net_tower": dealt - taken, "lost_by_lane": {"ours": lost[0], "enemy": lost[1]},
            "elixir_trade": trade, "spent": a.spent[0] - s0["spent"][0], "our_alive": len(ours),
            "our_alive_value": a.alive_value(0), "enemy_alive_value": a.alive_value(1)}


def score_outcome(o: dict) -> float:
    return o["net_tower"] + TRADE_W * o["elixir_trade"] + ALIVE_W * (o["our_alive_value"] - o["spent"])


def rollout(a: Arena, horizon: float = 10.0, dt: float = 0.2, play: Optional[dict] = None, clone: bool = True,
            opp: Optional[list] = None) -> dict:
    """Run `a` (a clone of it unless clone=False) forward `horizon` seconds after applying `play`; return the outcome dict.
    opp: enemy deploys [(delay s, card, x, y tiles)] queued during the horizon (sim.policy); None = the enemy plays nothing."""
    b = a.clone() if clone else a
    s0 = _snap(b)
    apply_play(b, play)
    if opp:
        from . import policy as P
        P.apply(b, opp)
    b.run(horizon, dt)
    o = outcome(b, s0)
    o["score"] = score_outcome(o)
    return o


def lookahead(state: dict, kb: Optional[dict] = None, options: Optional[list] = None, horizon: float = 10.0, dt: float = 0.2,
              arena: Optional[Arena] = None, params=None, answers=None) -> list:
    """Predicted `horizon`-second outcome of every candidate play. `state` is a recorder state or a brain frame; options default to
    brain_options.options(state, kb) (recorder state) / options_frame(frame, kb). Returns [{"option", "dealt", "taken", "net_tower",
    "elixir_trade", "our_alive", "score", "ms", ...}] in option order (index 0 = hold when brain_options built the list).
    params: sim.model.Params (None = plain crsim); answers: a sim.policy.AnswerModel for the enemy's reply (None = the enemy idles)."""
    if options is None:
        import brain_options as BO
        if "units" in state and "enemy_units" not in state:
            options = BO.options_frame(state, kb)
        else:
            options = BO.options(state, kb)
    base = arena if arena is not None else arena_from(state, params=params)
    deck = enemy_deck(state)
    out = []
    for opt in options:
        t0 = time.perf_counter()
        opp = None
        if answers is not None and opt:
            opp = answers.answer(opt, deck, base.elixir[1], play_tile(opt))
        o = rollout(base, horizon, dt, opt, opp=opp)
        o["ms"] = (time.perf_counter() - t0) * 1000.0
        o["option"] = opt
        out.append(o)
    return out


def enemy_deck(state: dict) -> list:
    """Enemy card names visible in a state / frame (typed enemy units) plus the state's opponent.seen."""
    out = []
    us = state.get("units") or state.get("enemy_units") or []
    for u in us:
        if isinstance(u, dict) and u.get("team") == "enemy" and u.get("type") and u["type"] not in out:
            out.append(u["type"])
    for n in ((state.get("opponent") or {}).get("seen") or []):
        if n not in out:
            out.append(n)
    return out


__all__ = ["enemy_deck", "frame_to_state", "arena_from", "play_tile", "apply_play", "outcome", "score_outcome", "rollout", "lookahead"]
