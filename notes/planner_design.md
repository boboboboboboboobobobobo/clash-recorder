# Planner (search-based decision engine) — design

Written 2026-11-27. Code: `planner.py`, `crsim/` (arena, cards, fromstate, synth), tools `tools/validate_arena.py`, `tools/selfplay.py`,
`tools/planner_logged.py`, tests `tests/test_arena.py`, `tests/test_planner.py`. Results: `notes/arena_validation.md`, `notes/selfplay_planner.md`,
`notes/planner_logged.md`. The package is `crsim`, not `sim`: `tools/sim.py` already owns the name `sim` whenever `tools/` is on `sys.path`.

## Why
advise.py is cardlogic plus 17 rounds of if-then overlays; each round fixes one case and breaks another. The planner replaces rules with
search: candidate plays -> simulate the next ~9 s -> pick the best outcome. advise.py and cardlogic.py are imported (spell aim helpers,
output format) and never edited.

## Architecture
```
recorder state (latest.json) --crsim.fromstate--> Arena (tiles, team 0 = us)
        |                                              |
        |                       Planner.candidates(): hand cards x situational placements + WAIT
        |                                              |
        |              stage 1: every candidate, rollout dt 0.4 s, 9 s  -> evaluate() - WAIT(same dt, horizon)
        |              stage 2: top 3, rollout dt 0.2 s + opponent reply (worst of 2, 50/50 with no reply) + timing probe (+1.2 s)
        v                                              v
 advise-format dict  <------------ best margin >= PLAY_MARGIN (else WAIT, with the reason)
```

### crsim/arena.py — simulator
- Real tile grid (tiles.py): 18 x 32, river rows 15-16, bridges at cols 3 / 14, towers at the tiles.py footprints.
- Entities are SQUADS (one card's bodies of one character) with per-body hit points: single-target hits kill bodies one by one, splash and
  spells hit the covered share of bodies (spread radius 0.35 sqrt(n)). This keeps 15 Skeletons as one entity: ~1 ms for 10 s of a 10-squad
  board at dt 0.2 (test_speed_10s_board_under_few_ms).
- Targeting: nearest legal target in sight, or the lane's tower when nearer; buildings-only troops see only buildings; attacking / locked
  targets kept (pull and kite emerge: a decoy in sight drags the attacker; a Goblin Cage nearer than the tower pulls a Giant).
- First-hit delay, hit speed, range + radii, splash, deploy time, death spawns / death damage, spawners, building decay, Inferno ramp,
  stun (Zap / Ice Spirit), kamikaze spirits, river jumpers, king activation (damage or a princess down), crowns, elixir x1/x2/x3, leak.
- Spells travel from the caster's king (data speed) — radius from `advise.spell_radius_t`, travel like `advise.spell_travel_s`.
- Not modelled: collisions / body blocking / pushback, troop projectile flight, retarget delay, charges, heals, rage / freeze / tornado,
  champions, collector. Deterministic.

### crsim/cards.py — data
cards_all.json (2023 RoyaleAPI) for units / levels, micro_rules.json for first-hit delay, sight, collision radius, deploy time, raw
RoyaleAPI files for spawned characters. Unified levels; a level below a card's first level is clamped (an epic is at least 6). Tower damage
scales with the princess tower's max hp (50 at 1400 hp; ASSUMPTION). Value per body = cost / bodies (death spawns carry 40 %).

### crsim/fromstate.py — perception fallbacks
- Badge -> ground with `advise.body_dy`.
- Swarms: the recorder shows ~1 badge per swarm card. Tracks of one swarm type within 3 tiles = ceil(tracks / bodies) cards with all their
  bodies while young (< 3 s), 60 % later.
- Untyped units: the recorder's top candidate (p >= 0.3) -> the opponent-deck card whose coarse class matches (air/ground, speed, hp class,
  range, building) -> a generic unit of its coarse size and speed. Counters per decision are in the output (`planner.perception`).
- Towers from towers_abs with the round-17 phantom-'destroyed' guard; our just-sent plays that are not visible yet are added for 2 s
  (`memory['planner_pending']`).
- Low hand confidence (name_conf < 0.45) -> the slot is treated as an unnamed card of its read cost (played only to stop a leak).

### planner.py — candidates, opponent model, evaluation
Candidates per affordable card (deduplicated, at most 22):
- intercept in front of each of the top 3 threats (its predicted position after latency + deploy time, toward our tower);
- ranged cards at their range on our tower side, and to the side;
- kite / pull points computed from the attacker's predicted position, speed and sight (55 % / 85 % of the way to the centre line, 2-3.5
  rows deeper, clipped to its sight range): the kite point moves with the attacker (test_kite_point_follows_the_attacker);
- buildings: centre pull points inside a buildings-only attacker's sight, nearer than our tower;
- behind a buildings-only threat (hit its back); support behind our own tank in its lane (or at its bridge once it crossed);
- win conditions / tanks: bridge, behind the princess tower, behind the king (slow build) when no threat; cheap troops at the weak lane's bridge;
- spells: `advise.plan_spell` (predict_ground + travel + radius, best-covered cluster), the simulated threat's predicted position, and
  `advise.aim_tower_spell` when one cast finishes an enemy princess tower;
- WAIT.
Opponent model: elixir estimate from the recorder; likely cards = cycle tracker's in-hand cards, else the seen deck, else the logged bot deck.
For the top candidates that send units to their half, their 2 best affordable replies (counter on our unit as it crosses, or a spell on our
clump worth >= 0.8 x its cost) are simulated; score = 0.5 x no-reply + 0.5 x worst reply. If they cannot afford a reply the push is scored
unanswered: low opponent elixir is exploited by the search itself, not by a rule.
Evaluation (elixir units, at the horizon):
- tower hp: 100 hp = 1 elixir, x (1 + 1.5 x (1 - hp left / max)) — crown risk —, + crown bonus (princess 10, king 60);
- material: our bank - their bank, + our alive unit value x 0.75 (x 0.95 on their half), - their alive value x 0.75 (x 1.05 near our towers);
- projected tower damage after the horizon for attackers within 5 s of a tower, discounted by the defender's elixir;
- leak x 0.5 extra; reserve: 0.35 x (cheapest troop left - (elixir after the play + 1)) when they hold >= 5 elixir and nothing threatens now
  (x 0.4 in double elixir).
Each candidate's score is its margin over WAIT simulated at the same step and horizon. A play needs margin >= 0.35 (leak: > -1.5).
Timing probe: if the best play scores > 0.4 better when sent 1.2 s later (and nothing threatens), WAIT now.

### Integration (play.py, config.json)
`config.json "engine"`: `"advise"` (default behaviour), `"planner"`, or `"shadow"` (advise plays; the planner runs at most every 0.25 s after
the tick and its choice is appended to `state/planner_shadow.jsonl` with advise's). In `"planner"` mode the planner is called at most every
0.25 s; an error or exception falls back to advise for that tick. The setting is re-read every 5 s (no restart needed). The dashboard's
reload list watches play.py / advise.py / cardlogic.py only, so a change to planner.py or crsim/ alone reloads the executor only at its next
restart.

## Known limits
See the "not modelled" list above, the validation numbers (the sim over-predicts big pushes ~1.6x and misses invisible damage: enemy spells,
untracked units), and that self-play uses the same simulator the planner plans with.

## Results (2026-11-27 16:00)
### Simulator vs logged pushes (`tools/validate_arena.py`, notes/arena_validation.md)
88 archived matches, 1423 windows of 6 s (start every 3 s when units are within 10 tiles of a tower), only rows with towers_abs; new tracks
injected as they appear, spells not injected.
| towers | subset | sim MAE / bias / r | zero baseline MAE | hp_loss_rate x 6 s MAE / r |
|---|---|---|---|---|
| ours (enemy pushes) | no spell of ours in window (n=727) | 244 hp / +45 / 0.61 | 266 | 256 / 0.29 |
| ours | push windows (n=391) | 428 / +89 / 0.46 | 475 | 431 / 0.18 |
| enemy (our pushes) | no spell (n=431) | 174 / +54 / 0.45 | 176 | 222 / 0.16 |
| enemy | push windows (n=238) | 302 / +98 / 0.15 | 307 | 350 / 0.06 |
Calibration: predicted 0 -> logged 74 hp mean (invisible damage: enemy spells, untracked units); predicted 800+ -> logged 769 vs 1300
predicted (big pushes over-predicted ~1.6x: no collisions / body blocking, our unseen defenders). Enemy level 3/4/5 and the swarm-rebuild
parameters move MAE by < 15 hp. Ranking is useful (r 0.61 on our towers); absolute numbers are not.

### Self-play (`tools/selfplay.py`, notes/selfplay_planner.md): 400 matches, 40 seeds x 5 archetypes x 2 engines
| archetype | planner win % | advise win % | planner crowns for-against | advise crowns |
|---|---|---|---|---|
| bot (logged deck) | 92 | 85 | 1.25-0.07 | 0.75-0.12 |
| swarm / spam | 35 | 2 | 0.17-0.30 | 0.03-1.10 |
| beatdown | 92 | 78 | 0.85-0.03 | 0.65-0.17 |
| hog cycle | 100 | 88 | 1.10-0.00 | 0.55-0.03 |
| bait | 72 | 40 | 0.78-0.05 | 0.42-0.53 |
| all | 78 | 58 | 0.83-0.09 | 0.48-0.39 |
Paired by seed: planner better in 51, worse in 11, same 138. Our tower hp lost per match 930 vs 1758; enemy tower hp dealt 2439 vs 1769;
elixir value killed / lost 74.0 / 81.3 (planner) vs 72.9 / 81.3 (advise): the planner wins on towers, not on raw trades. Leak 0.0 vs 1.0.
CAVEAT: the planner plans with the simulator the match runs on (only perception noise and enemy-level variance differ), so this overstates
its live edge. Swarm decks remain the weak spot for both engines.
Tuning done on self-play (30-seed sweeps): a 14 s horizon for all offence plays lost (58-68 % overall: it raced towers while ours were
dying), so offence uses 9 s and only slow builds 10 s; PLAY_MARGIN 0.8 / TOP_K 5 / RESERVE_W 0.8 / CONT_S 7 / horizon 7 or 11 were no better.

### Logged states (`tools/planner_logged.py`, notes/planner_logged.md): 43 matches, 6635 states
Same first choice as advise 52 %; one waits while the other plays 41 %. Blunder states (advise's choice) and what the planner picks there:
- Musketeer onto a Mini P.E.K.K.A: 0 cases in today's advise (rounds 5-17 fixed it); test_no_musketeer_onto_mini_pekka covers the planner.
- swarm past their bridge, Arrows in hand, advise no Arrows: 566 states -> planner Archers 250, Arrows 140, WAIT 118.
- tower losing >= 300 hp in 6 s while advise holds with >= 3 elixir: 281 -> planner plays in 206 (Archers 88, Mini P 61, Arrows 25), WAIT 75.
- our Giant across the river alone, advise holds: 212 -> planner supports in 187 (Archers 113, Mini P 27), WAIT 25.
- opponent estimate <= 2, us >= 6, no threat, advise holds: 60 -> planner plays in 48 (Archers 26, Giant 16).
- kite / decoy spots vs Mini P.E.K.K.A-class attackers: planner 26 distinct tiles of 46 (advise 14 of 33).
These are choices, not outcomes: the log cannot say whether the planner's play would have worked.

### Latency
Real logged states (single process): planner p50 10.8 ms, p90 21.5, p99 31.6, max 74.6 (advise p50 1.7). Self-play (4 processes): p50 3.0,
p99 25.8. The 25 ms budget holds at p90, not at p99: stage 1 screens at least 8 candidates even past 1.3 x budget.

## 2026-11-27 evening: fixes after the first live A/B (run 20261127-172425)
Live: planner 1 win (m1), 2 losses (m3 king at 16 hp, m5 both princess towers), 1 unfinished (m7); advise 3 wins (two three-crowns).
Play-by-play (tools/planner_live_check.py re-runs the planner on any logged state; the audit numbers are in notes/improvement_log.md):
76-84 % of the planner's plays left <= 0.5 elixir (it played each card the moment it was affordable; advise kept a median 1.6-2.1).
Root causes (all verified on the logged states, see the log) and what changed:
1. WAIT was 'do nothing for 9 s'. Any enemy on the board walks to our tower unopposed in that rollout, so nearly every play beat it by 1-3
   (live median margin 1.9-3.3). WAIT now has an OPTION value: the best play now must beat the same play 1.5 / 3 s later and every card
   affordable within 1.2 elixir (LATER_S, LATER_MAX_DEFICIT) by LATER_TOL. Later options are simulated LATER_JITTER_S (0.6 s) later than
   nominal (a put-off play lands late) and the elixir earmarked for them is not counted as reserve while waiting (res_commit).
2. Held elixir had no value (the opponent never spends in a rollout; by the horizon regen refilled the bank). reserve_value: RES_K x our
   average shortfall over the first 10 s against min(4, 1 + 0.35 x their bank), x crown risk, halved in x2. Archive calibration gives 1.1
   (a floor); RES_K 3.0 from honest self-play. Crown risk = the lowest standing exposed tower (the king once a princess tower fell).
3. The sim over-predicts pushes 1.6x: Arena.troop_tower_mult = TOWER_CAL (0.60 ours, 0.62 theirs) in the planner's model; spells exact.
   PULL_PREF 1.5 -> 2.5 so the building pull keeps its round-19 preference after the calibration.
4. Replies: every play that sends units to their half (threat or not), weight REPLY_P 0.8; our attackers on their half keep
   0.95 x (1 - p_def) + 0.35 x p_def of their value (p_def = their bank / 6, max 0.85).
5. QUIET_MARGIN 1.0 when no enemy troop is at row >= 11 or within 9 tiles of our towers (else PLAY_MARGIN 0.35).
6. Time cap: BUDGET_MS 18; every stage checks time_for(frac, n): elapsed + n x the slowest rollout so far <= frac x budget (stage 1 stops at
   55 % after 6 candidates). Real logged states (1901, game running): p50 3.7-5.5 ms, p90 14-16, p99 17-19 (before: p99 20-35).
7. crsim/fromstate: 2-body cards (Archers) are grouped like swarms (two tracks of one Archers card counted as two cards in 19 % of frames).
Honest self-play (tools/selfplay.py --honest): the judge is crsim/variant.Variant (per-card stat noise, troop damage on towers x 0.55-0.85)
with crsim/variant.HonestPerceiver (0.4 s old board, 12 % badge dropout, 8 % never-seen squads, 60 % typing, our units 85 %, unseen
enemy spells, deploy-based opponent elixir), 5 % failed / 0.35-tile-off drags, both engines every 0.25 s, and opponents that punish an
empty bar (Bot punish) with +0.2 answer skill. CAVEAT: even this judge favoured the OLD planner over advise (73 vs 66 %) while it lost live:
self-play still does not reproduce what lost live (human-like multi-card pushes, perception of real matches). Live matches decide.
Results (honest, seeds 0-39, 200 matches per engine): planner 73 % -> 85 %, advise 66 %; planner mean elixir 2.56 -> 3.79, broke
(<= 3 elixir) 67 % -> 38 % (advise 38 %), plays 33 -> 31. Same-sim judge (seeds 0-19): 86 % -> 95 %, advise 72 %. Card battery: bwc
75 -> 73 of 77, save 51 -> 47 of 70, the other checks unchanged (all pass).
