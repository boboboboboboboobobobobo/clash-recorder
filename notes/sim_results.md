# Spending simulation (APPROXIMATION): run 20261125-213922 match 1

282 s replayed, 921 samples; deck Spear Goblins, Arrows, Archers, Mini P.E.K.K.A, Giant, Knight, Musketeer, Minions.

| metric | advisor (simulated) | recorded player |
|---|---|---|
| plays | 56 | 60 |
| plays per minute | 11.9 | 12.8 |
| mean elixir when a card is played | 3.7 | 3.6 |
| time at 10 elixir (leak) | 0 s (0%) | not measured |
| elixir wasted by overflow | 0.0 | not measured |
| elixir spent | 162 | not measured |

Cards played: {'Archers': 12, 'Spear Goblins': 11, 'Knight': 11, 'Arrows': 11, 'Minions': 7, 'Giant': 1, 'Musketeer': 3}

Top reasons:
- 7 x 2 enemy unit(s) in the left lane; Archers is the
- 3 x 3 clumped enemy units (Skeletons) heading down t
- 3 x 2 enemy unit(s) in the left lane; Knight is the 
- 3 x 3 enemy unit(s) in the left lane; Minions is the
- 3 x 2 enemy unit(s) in the left lane; Spear Goblins 
- 3 x 3 enemy unit(s) in the left lane; Knight is the 
- 3 x 3 enemy unit(s) in the left lane; Spear Goblins 
- 2 x they just spent 4 elixir in the left lane

Caveats: enemy units, towers and opponent deploys are replayed from the log and never react to the simulated plays; the hand cycle and regeneration are modelled (2.8 s per elixir, 1.4 s from t = 120 s, replacement card at once); the opponent state has only last-deploy fields. Reproduce with `python tools/sim.py --md notes/sim_results.md`. Not verified in a live match.
