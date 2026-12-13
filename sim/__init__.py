"""sim: look-ahead and validation layer over the project's existing arena simulator (crsim/arena.py).

crsim already is a deterministic 2D battle simulator on the real tile grid (clash_recorder/tiles.py) with card stats from the repo's data
files (crsim/cards.py): walking along lanes / bridges, retargeting, hit speed, splash, spells with crown-tower reduction, towers, elixir
regeneration (x2 after 2:00). Rather than write a second, less tested engine, this package adds what was missing on top of it:

    sim.arena_from(state_or_frame)          # recorder state (state/latest.json) or brain frame (brain_feats) -> crsim Arena
    sim.rollout(arena, horizon)             # run forward, return an outcome dict (tower hp lost per lane, trade, units alive)
    sim.lookahead(state, kb, options=None)  # one predicted outcome per candidate play (brain_options.options() by default)

Nothing here reads the screen, clicks or plays. Not wired into the bot. See notes/sim_report.md for the validation numbers.
"""
from .core import arena_from, frame_to_state, rollout, lookahead, play_tile, apply_play, score_outcome  # noqa: F401

__all__ = ["arena_from", "frame_to_state", "rollout", "lookahead", "play_tile", "apply_play", "score_outcome"]
