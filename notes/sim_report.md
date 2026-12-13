# sim: battle simulator for look-ahead / training data — validation report (2026-12-06)

## Update: calibration round (held-out matches)

What was added (crsim untouched; all in `sim/` plus `tools/sim_calibrate.py`):
- `sim/archive.py`: window extraction, a stable 70/30 match split (fit / test), misread-row filter (tower series that rises, king losing
  > 60 % of max in 10 s; drops ~7 % of lane rows), per-match tower max snapped to the level table.
- `sim/model.py`: `Params` + `CalibArena` (Arena subclass): body blocking (mass-weighted push between ground squads, out of towers /
  buildings), retarget pause, per-card / per-role hp, dmg and speed multipliers via crsim's `variant.spec_for` hook, troop->tower
  multiplier, fitted stats for unknown units by coarse class, tower levels (1890 / 2030 / 2184 / 2352 ...).
- `sim/fit.py`: greedy fit on fit matches, each step confirmed on the other half of the fit matches. Result in `sim/calibrated.json`:
  collisions on, retarget pause 1.0 s, troop->tower x0.55, tanks hp x0.6 / dmg x1.3, Barbarians / P.E.K.K.A hp x0.55, Goblins x0.75,
  Musketeer / Wizard hp x1.3, unknown medium ground melee 540 hp. Per-card speeds from tracks came out >= data speed and were rejected
  (the travel error is distraction / pathing, not raw speed). Tower levels are neutral on the metrics; kept as a correctness fix.
- `sim/policy.py`: opponent answer model (`sim/answers.json`, fitted on fit matches) and an oracle (the opponent's real next deploys).
- Battle Ram travel: the old measurement let the tower kill the walker; travel is now measured with an invulnerable walker. Ram reached
  19 / 19 on test matches (was 2 / 74 overall), MAE 3.3 s vs 2.7 s card-median baseline.
- `tools/sim_validate.py`: `--params calibrated --split test --clean --opp answer`.

Held-out results (111 test matches, 2,933 windows, 3,341 logged plays; misread rows dropped in both columns):

| metric | before | after | bar |
|---|---|---|---|
| 10 s MAE our towers (zero 109) | 156 (1.43x) | 107 (0.99x) | <= 0.75x |
| 10 s bias our towers | +84 | -9 | abs < 30 |
| 10 s MAE enemy towers (zero 122) | 112 (0.93x) | 103 (0.84x) | <= 0.75x |
| 10 s bias enemy towers | -19 | -63 | abs < 30 |
| survival 10 s (majority 0.75) | 0.67 | 0.70 | > 0.75 |
| defence cleared-in-10 s (majority 0.76) | 0.68 | 0.73 | > 0.76 |
| pair accuracy, enemy idle | 0.497 (1271) | 0.474 (1180) | >= 0.60 on 1000+ |
| pair accuracy, answer model | 0.469 | 0.467 | |
| pair accuracy, oracle opponent | 0.490 | 0.457 | |
| play-effect r (idle / answer / oracle) | -0.08 / -0.12 / -0.10 | -0.13 / -0.14 / -0.14 | >= 0.2 |

Reading: the calibration fixed the damage magnitudes (bias on our towers +84 -> -9, look-ahead MAE 577 -> 366) but no threshold is
met, and play ranking did not improve at all. Even injecting what the opponent really played next does not lift pair accuracy above a
coin flip, so the missing enemy reply is not the bottleneck; the play signal in these rows is too weak relative to board / perception
noise for this sim to rank. **Verdict: still do not use it for look-ahead or for training data.**
Reproduce: `python tools/sim_calibrate.py --rows-file <rows snapshot> --cache <windows.pkl>` (add `--skip-fit` to evaluate the shipped
params; ~7 min).

## What was built

- The repo already had a deterministic 2D arena simulator, `crsim/` (tile grid from `clash_recorder/tiles.py`, card stats from the data
  files, lanes / bridges, retargeting, splash, spells with crown-tower reduction, towers, elixir x1/x2/x3). Writing a second engine would
  have meant a less tested copy, so `sim/` is a new layer on top of it. Nothing in `crsim/` was changed.
  - `sim.arena_from(state_or_frame)`: a recorder state (`state/latest.json` shape) or a brain frame (`brain_feats`) becomes a crsim Arena.
  - `sim.rollout(arena, horizon, dt, play)`: runs a clone forward and returns tower hp lost per lane, the elixir trade, our units alive
    and a score.
  - `sim.lookahead(state, kb, options=None, horizon=10)`: one outcome per candidate. The candidates come from `brain_options` by default.
- `tools/sim_validate.py`: validation against the archives (sections A-F below). It reads saved data only.
  `--rows-file` takes a snapshot of `state/brain/rows.jsonl.gz`, because another process kept rewriting that file during this run.
- `tests/test_sim.py`: 6 tests, all passing.
- It is not wired into the bot.

Look-ahead assumptions: the enemy plays nothing during the horizon. Score = net tower damage + 150 x elixir trade + 50 x (value of our
troops still alive - elixir spent). These weights were chosen, not fitted.

## Numbers (446 archived matches, windows every 3 s with a push near a tower, no spell of ours in the window)

**Speed (E).** A 10 s rollout with 4 v 5 cards takes 3.1 ms at dt 0.2 (about 3200x real time) and 8.9 ms at dt 0.1 (about 1100x).
In the look-ahead on real boards, 34,466 option rollouts over 12 s each averaged 3.3 ms per option, including the arena build.
That meets the >= 200x target by a wide margin.

**Tower hp lost per lane (A).** The baseline is "same loss rate as the last 5 s". All windows, MAE in hp:

| horizon | side | sim MAE | baseline MAE | zero MAE | r sim | r baseline |
|---|---|---|---|---|---|---|
| 5 s | our towers | 77 | 75 | 72 | 0.56 | 0.31 |
| 5 s | enemy towers | 81 | 88 | 83 | 0.35 | 0.17 |
| 10 s | our towers | 167 (bias +78) | 136 | 127 | 0.53 | 0.26 |
| 10 s | enemy towers | 136 (bias -35) | 158 | 141 | 0.34 | 0.15 |

- The sim correlates with real damage about twice as well as the baseline (r 0.53-0.60 on princess lanes).
- On MAE it is only roughly level with "always zero". It over-predicts damage to our towers (bias +78 hp at 10 s; there is no body blocking or pushback in the model).
- Princess lanes on the enemy side are where it does best: 10 s MAE 169 / 131 against a baseline of 209 / 177.
- King rows are polluted by misread end-of-match king values: the worst errors are logged losses of 7,500-9,750 hp in 10 s, which are not real.

Per attacking card, 10 s:

- Better than the baseline: Knight, Cannon, Musketeer, Bomber, Spear Goblins, Wizard.
- Badly over-predicted: Skeleton Army (+355 bias), Minion Horde (+263), P.E.K.K.A (+246), Barbarians (+106), Archers and Goblins (about +95). Swarms get through to the tower far more in the sim than in reality.
- Under-predicted: Cannon (-96).

**Survival (B).** Single-body typed units present at the window start; 14,890 units.

- At 5 s, the sim gets 0.60 right vs 0.51 for the best constant guess.
- At 10 s, it gets 0.67 right vs 0.74 for "all die", so it is worse than the constant.
- Giant and P.E.K.K.A survive far too often in the sim (0.60 / 0.88 survive in the sim vs 0.31 / 0.44 in reality).
- Untyped units ("?") are poor: 0.47 right.

**Defence kill time (D).** 5,917 windows with enemy troops on our half.

- Agreement on "cleared within 10 s" is 0.67, below the majority baseline of 0.77.
- Where both cleared: kill-time MAE 2.74 s with bias +1.28 s (the sim is too slow), vs 2.22 s for predicting the mean.

**Travel time to the tower (C).** Fresh deploys that really reached a tower; 387 tracks.

- Mini P.E.K.K.A: MAE 3.9 s vs 4.5 s baseline. Giant: 7.5 s vs 8.7 s. P.E.K.K.A: 7.2 s vs 7.3 s.
- The sim is always faster than reality, by 3-5 s, because real units get distracted or blocked.
- Battle Ram: only 2 of 74 were detected as "reached" in the sim. This is a bug in the measurement: the ram dies on contact before the reach check fires. Unverified, not fixed.

**Look-ahead vs reality (F).** 1,200 logged plays plus 25 explore plays, 12 s horizon.

- r between the sim's net damage for the actual play and the logged 12 s net is 0.27. The sim's "hold" prediction on the same boards also gives r 0.28.
- So the information comes from the board, not from the play: the play effect (play - hold) has r -0.08.
- MAE is 561 hp, vs 269 for predicting the mean.
- Pairwise test: two different plays on similar boards (same enemies-on-our-half count, lane, elixir bucket and towers down) whose real outcomes differed by >= 200 hp; both plays were simulated on both boards. Over 1,486 pairs the sim's net-damage preference agreed with reality 0.49 of the time, and its score preference 0.41. A coin flip is 0.50.
- When the actual play was in the sim's top quarter, the real net was -46 hp (n=660). In the sim's bottom quarter it was +102 hp (n=197). Reality is mildly inverted.
- The 25 explore plays (mostly Battle Ram lane switches) show no useful pattern; the table is in the tool output.

## Verdict and the bar to use it

**As it stands, the sim cannot tell good plays from bad.** It does not beat a coin flip at ranking plays and has no positive play signal.
Do not use it for look-ahead or for generating brain training data yet; synthetic data from it would teach the brain the sim's biases.

Accuracy that would make it worth using:

- **Look-ahead:** the pairwise agreement in section F needs to be >= 0.60 on >= 1,000 pairs, and the play effect needs r >= 0.2 against
  logged outcomes. The brain itself should be checked against the same pairwise test as a reference.
- **Training data:** 10 s tower-damage MAE must be clearly below both baselines on both sides (aim <= 0.75 x zero-MAE), with |bias| < 30 hp.
  Survival accuracy at 10 s must beat the majority baseline. Per-card bias must be within +-60 hp for the cards in our deck and in common
  enemy decks.

## Biggest model gaps (from the errors)

1. No collisions or body blocking. Swarms and tanks deal too much damage to towers, and defenders "pass through".
2. Tanks survive too long (Giant, P.E.K.K.A), probably from the level guesses and the missing focus fire of real defence.
3. No enemy reply during the horizon. Every look-ahead assumes the opponent idles, which is the main reason its play preferences fail.
4. Perception: untyped units become generic classes, and spells are invisible in the replay.

## Unverified / caveats

- The ground truth is the recorder's own readings: tower hp misreads (king values especially) and lost tracks count as "deaths".
- The look-ahead check used a snapshot of `state/brain/rows.jsonl.gz` taken while another process was rewriting it.
- The Battle Ram travel figure is a measurement bug (see C).
- Tower max hp comes from `towers_max` when logged, otherwise from crsim's default of 1890. The per-level values 2030 / 2184 / 2352 were not imposed.

Reproduce: `python tools/sim_validate.py --rows-file <snapshot of rows.jsonl.gz>` takes about 13 minutes.
