# Planner vs advise on logged states (2026-11-27 16:01)

43 matches (our deck, newer recorder), 6635 states every 1.0 s, 91 s.

Same first choice (card or WAIT): 3480 (52 %); one engine waits and the other plays: 2717 (41 %).

Latency on real states: planner p50 10.1 ms, p90 21.0, p99 29.6, max 100.6; advise p50 1.6 ms, p99 7.5.

| blunder state (advise's choice) | n | planner's choice in those states |
|---|---|---|
| musketeer_on_minipekka | 0 |  |
| swarm_no_arrows | 566 | Archers 246, Arrows 138, WAIT 117, Mini P.E.K.K.A 24, Knight 14, Giant 12 |
| weak_defence | 281 | Archers 87, WAIT 76, Mini P.E.K.K.A 57, Arrows 24, Skeletons 16, Knight 8 |
| giant_unsupported | 212 | Archers 120, WAIT 27, Mini P.E.K.K.A 24, Arrows 14, Musketeer 10, Giant 6 |
| opp_broke_no_push | 60 | Archers 27, Giant 17, WAIT 11, Mini P.E.K.K.A 2, Arrows 2, Musketeer 1 |

Kite / decoy placements vs a Mini P.E.K.K.A-class attacker, advise: n=33, x sd 4.07 tiles, y sd 2.27, distinct tiles 14, mean x offset from the attacker -0.9

Kite / decoy placements vs a Mini P.E.K.K.A-class attacker, planner: n=49, x sd 4.03 tiles, y sd 2.88, distinct tiles 28, mean x offset from the attacker -0.5

Examples (first 4 per flag):

- swarm_no_arrows: 20261126-220241_m13 t=22.0 elixir 3.1 | advise Skeletons | planner Arrows | logged loss next 6 s 815 | planner: Arrows spell_threat at tile (14.3,17.2), +1.58 better than waiting (towers -0.6, units ours 0.0 / theirs 2.5)
- swarm_no_arrows: 20261126-220241_m13 t=23.0 elixir 4.1 | advise WAIT | planner Goblin Cage | logged loss next 6 s 1444 | planner: Goblin Cage pull_centre at tile (9.0,20.1), +51.45 better than waiting (towers +0.0, units ours 0.0 / theirs 11.4)
- swarm_no_arrows: 20261126-220241_m5 t=12.0 elixir 9.1 | advise WAIT | planner Arrows | logged loss next 6 s 0 | planner: Arrows spell_cluster at tile (14.2,13.1), +15.02 better than waiting (towers +5.5, units ours 3.5 / theirs 0.0)
- swarm_no_arrows: 20261126-220241_m5 t=13.0 elixir 4.1 | advise WAIT | planner Arrows | logged loss next 6 s 457 | planner: Arrows spell_cluster at tile (13.5,14.0), +9.53 better than waiting (towers +0.0, units ours 0.0 / theirs 3.4)
- weak_defence: 20261126-220241_m1 t=39.0 elixir 3.1 | advise WAIT | planner Arrows | logged loss next 6 s 1739 | planner: Arrows spell_cluster at tile (16.0,21.5), +2.72 better than waiting (towers +5.5, units ours 0.9 / theirs 0.0)
- weak_defence: 20261126-220241_m1 t=59.0 elixir 3.1 | advise WAIT | planner Archers | logged loss next 6 s 384 | planner: Archers ranged_behind at tile (2.9,22.6), +2.27 better than waiting (towers +0.0, units ours 2.2 / theirs 0.0)
- weak_defence: 20261126-220241_m1 t=60.0 elixir 3.1 | advise WAIT | planner WAIT | logged loss next 6 s 384 | planner: best play Archers (bridge) only -0.43 vs waiting
- weak_defence: 20261126-220241_m1 t=61.0 elixir 3.1 | advise WAIT | planner Archers | logged loss next 6 s 320 | planner: Archers ranged_side at tile (4.7,21.7), +2.11 better than waiting (towers +0.0, units ours 5.7 / theirs 0.0)
- giant_unsupported: 20261126-220241_m1 t=104.0 elixir 3.1 | advise WAIT | planner Archers | logged loss next 6 s 269 | planner: Archers ranged_side at tile (10.9,17.0), +3.18 better than waiting (towers +1.6, units ours 2.2 / theirs 0.4)
- giant_unsupported: 20261126-220241_m12 t=90.0 elixir 3.1 | advise WAIT | planner WAIT | logged loss next 6 s 536 | planner: best play Archers (support_tank) only -1.09 vs waiting
- giant_unsupported: 20261126-220241_m12 t=96.0 elixir 5.1 | advise WAIT | planner Archers | logged loss next 6 s 576 | planner: Archers bridge at tile (3.0,17.0), +7.31 better than waiting (towers +34.1, units ours 11.3 / theirs 0.0, their reply Goblins)
- giant_unsupported: 20261126-220241_m12 t=99.0 elixir 6.1 | advise WAIT | planner Mini P.E.K.K.A | logged loss next 6 s 576 | planner: Mini P.E.K.K.A bridge at tile (3.0,17.0), +13.31 better than waiting (towers +57.1, units ours 8.2 / theirs 2.6)
- opp_broke_no_push: 20261126-220241_m5 t=9.0 elixir 10.0 | advise WAIT | planner Mini P.E.K.K.A | logged loss next 6 s 0 | planner: Mini P.E.K.K.A bridge at tile (3.0,17.0), +10.90 better than waiting (towers +6.5, units ours 2.5 / theirs 0.0, their reply Goblins
- opp_broke_no_push: 20261126-230241_m1 t=3.0 elixir 9.1 | advise WAIT | planner Archers | logged loss next 6 s 0 | planner: Archers ranged_side at tile (12.1,17.0), +6.18 better than waiting (towers +0.0, units ours 2.9 / theirs 0.0)
- opp_broke_no_push: 20261126-230241_m1 t=57.0 elixir 6.1 | advise WAIT | planner Musketeer | logged loss next 6 s 0 | planner: Musketeer bridge at tile (14.0,17.0), +6.30 better than waiting (towers +7.7, units ours 8.2 / theirs 0.0)
- opp_broke_no_push: 20261126-230241_m1 t=141.0 elixir 6.1 | advise WAIT | planner Giant | logged loss next 6 s 0 | planner: Giant behind_princess at tile (13.0,28.5), +3.62 better than waiting (towers +0.0, units ours 7.5 / theirs 8.8)
