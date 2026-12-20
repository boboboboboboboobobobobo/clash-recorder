# TRAINING_PC.md: training the play model on a second, bigger PC

Written 2026-12-19 for a NEW chat on the owner's desktop PC, which starts with no memory of the laptop sessions. Read this file fully,
then `AGENTS.md` (the hard rules and the live decision path), then the last four sections of `notes/improvement_log.md` and
`notes/training_20261217.md`. Everything here was read from the code or measured on the laptop on the dates given; things that were
not checked are marked NOT VERIFIED.

## 0. What the owner asked for (his words, 2026-12-19)

> "why does it play pekka on pekka not witch or swarm like it doesnt understand swarm and i feel like this ai is js rules again with an
> ai title ... it doesnt understand the games card deep enough ... placement elixir whats the best choice i need a faster response on
> goblin barrel or skarmy faster than any human but accurate i need more accurate elixir count of opponent placement of spells and
> reactions to swarms ... i need u to teach this more"

Standing rules from the owner (they also bind the new chat):
- Learned behaviour only. No hand-written tactics of the form "if P.E.K.K.A then Witch". Card STATS as model inputs are fine; the
  pairing must be learned from simulated or recorded matches.
- Never restart Windows or change system settings. Do not launch the live bot, the dashboard or the game: the owner does that.
- No anti-detection work, no memory reading of the game, no bypassing Cloudflare (RoyaleAPI), no attacking other services.
- Replace the live weights `data/brain/q.npz` ONLY when a candidate wins measurably more on fresh seeds: at least 500 full matches per
  model on the same seeds, install rule `gained - lost >= 1.64 * sqrt(gained + lost)` on the paired results. Back up first.
- Ask before installing any package beyond numpy, opencv and mss. Everything in this repo is numpy only (no torch, sklearn, scipy).
- Push straight to `main` (the owner wants that); commit messages end with the co-author line the tool gives you.
- `state/`, `tests/fixtures/` and `data/screens*` are git-ignored and must stay off GitHub (recordings, account screenshots).
- Never change the owner's in-game deck, spend gold, or switch `config.json` `"engine"` without him.

## 1. What this PC is for, and what it is not for

- FOR: simulator self-play, label generation (rollouts) and the big A/B comparisons. These are CPU bound, one Python process per
  core, and need only the repository. On the laptop (12 logical cores, 15 GB, game running) they are limited to 4 idle-priority workers.
- NOT FOR: the live bot. It stays on the laptop (Google Play Games window). Only the finished weights travel back, through git.
- A graphics card does nothing here: all training is numpy on the CPU. Porting to a GPU framework would need the owner's OK to
  install it and is not obviously worth it, because the slow part is the match simulator (pure Python), not the network fit.
- Cores decide the speed. Check first:
  `powershell -c "(Get-CimInstance Win32_Processor | Measure-Object NumberOfLogicalProcessors -Sum).Sum"`
  Use `--procs` = logical cores minus 2.

## 2. Setup on the new PC

```powershell
python --version                      # 3.12 was used on the laptop
git clone <the origin URL of this repository> clash_recorder
cd clash_recorder
python -m pip install -r requirements.txt     # mss, numpy, opencv-python-headless, pytest (laptop: numpy 2.5.5, cv2 5.1.0)
```
For every match run set (bash syntax; in PowerShell use `$env:NAME="1"`):
`OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 PYTHONHASHSEED=0`. Without the first two every worker starts its own BLAS threads and the
machine thrashes; PYTHONHASHSEED keeps seeds reproducible.

First check that the clone works:
```bash
mkdir -p state/rl
OPP_BOT=human SP_REAL=1 DECK_SIM_LEVELS_UP=2 OPENBLAS_NUM_THREADS=1 PYTHONHASHSEED=0 \
  python tools/deck_sim.py models data/brain/q.npz --seeds 1 --seed0 990000 --procs 2 --out state/rl/t.jsonl
```
This check passed on a clean clone on the laptop (section 9). `--seeds 1` is 17 matches per model, a few minutes on 2 workers.

What is NOT in the clone (git-ignored `state/`, on the laptop only):
| Folder on the laptop | Size | Needed for |
|---|---|---|
| `state/rl/` | 1.7 GB | old self-play logs and rollout labels. Optional: regenerate here with more cores instead |
| `state/unit_crops_wide/` | about 82,000 PNGs | retraining the troop recogniser only (section 8). Not needed for the play model |
| `state/matches/`, `state/units.jsonl` | recordings | rebuilding `data/human_opponent.npz` / `data/live_opponents.json`; both built files ARE in git |

Tests: `python -m pytest tests -q` (never bare `pytest`: it collects old backup copies). The full suite takes about 33 minutes and
some tests need the git-ignored fixtures, so on a clean clone run the model tests only:
`python -m pytest -q tests/test_brain_policy.py tests/test_engine_hook.py tests/test_sim.py`.

## 3. How the bot works end to end (so you know what the model is fed)

1. `python -m clash_recorder run` (the recorder) captures the game window 30 times a second and writes `state/latest.json`:
   our elixir, our hand, tower health, every unit with team, position, health bar and a NAME from the troop recogniser
   (`clash_recorder/unit_svm.py`), plus an estimate of the opponent's elixir (`clash_recorder/opponent.py`).
2. `play.py` (the executor) reads that state, calls `engine_hook.decide`, and drags the card with the mouse.
3. `config.json` has `"engine": "ai"`, so `engine_hook` calls `brain_q.decide(state, kb, memory)` with weights `data/brain/q.npz`.
4. `autopilot.py` taps the menus between matches. `dashboard.py` starts and stops all of these.

Measured live on 2026-12-19: deciding takes 40 ms, the drag 200 ms, the state is 62 ms old. An enemy troop gets its name a median of
0.67 s after it appears; one in ten takes more than 4 s. The delay is perception, not the model.

## 4. The play model as it is today (`brain_q.py`, 320 lines: read it)

`decide()`:
1. `candidates()`: WAIT plus, for every affordable card (at most 4), the best spot according to `brain_policy.rank`. That ranker is
   the OLD engine: an imitation net plus a 9 s simulator lookahead, with hand-set switches. So WHERE-candidates still come from it.
2. `psi()` builds 74 numbers per candidate: `state_vec` (30), `action_vec` (26), `state_vec2` (12), `action_vec2` (6).
3. `forward()` scores each candidate. The weights file is a stack:
   - `W0..W2` base value net (74 -> 256 -> 128 -> 1) plus `B_*` (a base net on the first 56 columns),
   - `wait_bias` (1.1): a bonus for WAIT, i.e. patience,
   - `C_*`: 5 small nets (75 inputs) that correct the scores, trained on paired rollouts (`tools/train_decide.py`),
   - `S_*`: 5 nets (82 inputs) that choose the tile of the chosen card (`brain_policy.place_learned`, trained by `tools/train_spot.py`).
4. The best score is played.

### The gap the owner is feeling (read from the feature code, 2026-12-19)
The network never sees WHICH enemy troop is on the board.
- Enemy units enter only as: summed elixir value per lane on our half / their half, number flying per lane, number of cheap units
  (value <= 1), value of building-targeting units, and what kinds of card the opponent has shown this match.
- Our own card enters only as: cost, troop / spell / building, hits air, win condition, has a radius, buildings-only, body count,
  splash, flying, plus three scores handed over by the old ranker (`score`, `sim`, `adv`).
- Nothing says "that enemy is one slow single-target tank with 3,000 hp" or "this card is six weak bodies". A P.E.K.K.A and a
  Giant + Knight of the same total elixir are the same input. The only place matchups exist is the ranker's 9 s simulator score.
- Measured on the laptop (2026-12-17, 300 matches, same seeds): naming 25 % of enemy troops gave 173 wins, 60 % gave 180, 100 %
  gave 182. The model hardly uses card names, which is the same finding from the other side.

## 5. THE TASK: make the model matchup-aware, by learning

Add a third feature block (keep the first 74 columns unchanged so the installed nets keep loading; `load()` checks `W0.shape[0]`,
extend that check), for example:

State side, per lane, for the enemy units on our half or crossing (from `brain_feats._profile(card)` and `data/card_facts.json`,
which carry hp, damage, hit speed, speed, range, splash, count, flying, targets):
- total hit points and total damage per second of the lane's enemies, split ground / air;
- hit points of the single toughest enemy, and whether it is single-target or splash;
- number of enemy bodies, and how many die to one hit of 100 / 200 / 300 damage (swarm-ness in numbers, not names);
- whether the enemies there can hit air.

Action side, for the candidate card against the enemies within reach of its spot:
- its bodies, hit points per body, damage per hit, hits per second, splash radius, flying, range;
- time to kill the toughest enemy near the spot with this card's damage per second (capped), and the reverse: how long this card's
  bodies survive that enemy's damage (single-target enemy against many bodies: bodies x hit time);
- share of the enemy bodies near the spot this card can kill per hit (splash against swarm);
- for a spell: enemy hit points inside its radius that it removes, in elixir of the cards killed, minus its own cost.

These are physics of the two cards, computed from stats; the model learns what they are worth. Do NOT add a table of counters.

Unknown or unnamed enemies (the recorder leaves about a third unnamed early in a deploy): use the generic values `crsim/fromstate`
already assumes and add a flag column, so training sees the same blindness as the live game. The simulator's perception model
(`crsim/variant.HonestPerceiver`, `SP_TYPING` 0.6, `SP_DROPOUT` 0.12, `SP_NEVER` 0.08 in `tools/selfplay.py`) already does this.

Training route that has worked before in this repo (each tool's docstring has the exact usage; read it before running):
1. Generate paired-rollout labels with the live model as teacher, on fresh seeds, human-like opponents two levels up:
   `OPP_BOT=human SP_REAL=1 python tools/rollout_probes.py --seed0 <S> --seeds <N> --teacher data/brain/q.npz --procs <P> --folder state/rl/rollout/labelsM`
   The label files store `brain_q.psi` rows, so the NEW block must be in `psi()` before generating them.
2. Fit a correction on those labels: `python tools/train_decide.py --labels state/rl/rollout/labelsM --out state/rl/spot/m1.npz --alpha 1`
   (it writes a full weights file that `brain_q` loads; check its input width handling for the new columns).
3. Compare in full matches (section 6). Only that counts.
With many cores, also consider what the laptop could not afford: self-play generations with exploration
(`tools/selfplay.py --engines aix@<weights>` with `AI_EPS`, then `tools/train_q.py`), so the base net itself, not just a correction,
learns from the new columns.

Seeds already used (do not reuse for evaluation): everything below 1,000,000. Use `--seed0` 2,000,000 and up on this PC and write
down in `notes/improvement_log.md` which ranges were used for training and which for evaluation.

Other parts of the owner's request, in order of expected value:
- Placement of spells and reactions to swarms: the spell's value as a feature (above) plus `tools/spot_rollouts.py` /
  `tools/train_spot.py` for tiles. Spot candidates come from `brain_policy.spot_candidates`.
- Fast reaction to Goblin Barrel and Skeleton Army: mostly perception, done on the laptop (section 8). In the simulator the
  opponent's spells are "unseen" by the perceiver; if the laptop adds in-flight detection, mirror it with a perceiver switch here
  and measure what seeing the barrel 1 s early is worth before training on it.
- Opponent elixir count: `clash_recorder/opponent.py`; it is driven by recognised deploys, so it improves with recognition.

## 6. How to prove a model is better (the only accepted evidence)

```bash
OPP_BOT=human SP_REAL=1 DECK_SIM_LEVELS_UP=2 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 PYTHONHASHSEED=0 \
  python tools/deck_sim.py models CANDIDATE.npz --seeds 30 --seed0 2000000 --procs <P> --out state/rl/cmp_candidate.jsonl
```
`models` plays the candidate and the live weights on the same seeds against the 17 opponent decks (`--seeds 30` = 510 matches per
model) and continues from its output file if interrupted. `OPP_BOT=human` uses `data/human_opponent.npz`, an opponent learned from
the recorded matches; `SP_REAL=1` uses the recorded opponents' decks (`data/live_opponents.json`); `DECK_SIM_LEVELS_UP=2` puts them
two levels above ours. Reference: the live model wins about 60-61 % there (1,080 of 1,800 and 736 of 1,200 on the laptop).

The owner's CURRENT deck (since 2026-12-18) is Cannon, Witch, Mini P.E.K.K.A, Baby Dragon, Valkyrie, P.E.K.K.A, Arrows, Battle Ram.
`tools/selfplay.py` `TODAY_DECK` still lists Knight and Skeleton Dragons instead of Witch and Baby Dragon. Evaluate with the real deck:
either add it to `DECKS` in `tools/selfplay.py` and pass `--deck`, or use `python tools/deck_sim.py decks FILE.json` with
`{"now": ["Cannon","Witch","Mini P.E.K.K.A","Baby Dragon","Valkyrie","P.E.K.K.A","Arrows","Battle Ram"]}`. Card levels come from
`data/account_levels.json`; Baby Dragon is missing there and was ASSUMED level 7 from badges seen in crops (`SP_TRUE_LEVELS=<file>`
overrides the levels file). On the laptop the live model won 124 of 170 with this deck against 111 with the old one.

Lessons paid for in earlier nights (`notes/training_20261217.md`):
- A held-out gain per decision does not predict wins. Six candidates looked better per decision and none won more full matches.
- A lead under about z = 2 on 150-250 matches was luck every time; picking the best of several candidates makes it worse. Evaluate
  the one chosen candidate again on a fresh seed range before installing.
- Less waiting was the wrong direction; the WAIT bonus matters.
- The simulator is optimistic and its opponent never stands off. A simulator win is a reason to try live, not proof.

## 7. Bringing a result back to the laptop

1. Keep candidates under `state/rl/` or as `data/brain/q_<name>.npz`. Do not overwrite `data/brain/q.npz` until section 6 is passed.
2. To install: copy the old file to `state/backups/<date>/q.npz`, also commit it as `data/brain/q_prev_<date>.npz`, overwrite
   `data/brain/q.npz`, add the numbers (matches, wins both sides, seed ranges, z) to `notes/improvement_log.md`, commit, push.
3. On the laptop: `git pull`, then restart the dashboard. The executor loads weights when it starts.
4. Code that changes `brain_q.psi` must be pushed together with weights that match it, or the live bot loads a mismatched file.

## 8. What stays on the laptop (do not redo here)

- Troop recogniser (`clash_recorder/unit_svm.py`, `tools/train_unit_svm.py`, 13,609 features, softmax + small net). Found
  2026-12-19: the class labelled "P.E.K.K.A" until 2026-12-17 is a different troop, a light steel horned flyer (level 5 badges,
  crosses the river off the bridges like Minions; ASSUMED to be Mega Minion). Real enemy P.E.K.K.A (big, dark navy) was therefore
  named Mini P.E.K.K.A in live matches. `tools/train_unit_svm.py` now renames the old labels (`ROBOT_IS`), 33 real P.E.K.K.A and 32
  Mega Minion crops of 2026-12-18 were labelled by eye (`data/audit/unit_labels_20261219.json`), and the retrained recogniser is installed
  (commit `104a1da`: held-out 19 -> 28 of 33 named right, P.E.K.K.A misnamed 13 -> 3 of 14).
- 2026-12-19 (commit `62c497c`): `brain_q.matchup` adds 16 inputs per candidate card (its statistics against the enemy troops it would
  meet). Label files written from then on are 90 columns wide; `tools/train_decide.py --matchup` reads them, older 74-column files are
  skipped with that flag. `tools/selfplay.py` has `now` (the live deck) and 12 RoyaleAPI ladder decks (`m_*`), so `--arch every` and the
  benchmark now cover 29 opponent decks.
- Enemy spells are never recognised; `clash_recorder/spells.py` skips Goblin Barrel by name. In-flight detection is not built.
- Layout fix of 2026-12-19 (commit `3ea535b`): arenas with a blue wall above the card strip made the elixir read 0 and the bot
  stopped playing. Fixed in `clash_recorder/layout.py`; seen working in live matches the same day (the bot played cards again).
- The autopilot's clicks did nothing once when the dashboard was started from an Administrator PowerShell; from a normal one they
  worked. Cause not proven.

## 9. Honest status of this document

- Commands in sections 5 and 6 are taken from the tools' own docstrings and from `notes/improvement_log.md`; the laptop ran
  `deck_sim.py models` and `deck_sim.py decks` many times in this form.
- Clean clone: VERIFIED on the laptop 2026-12-19. A fresh `git clone` in a temp folder, with no `state/` folder, ran the section 2
  check and wrote full match results (28 matches finished when checked, both the candidate and the live weights). One trap: starting
  it under the shell's `timeout` wrapper killed Python's multiprocessing with "Access is denied" (DuplicateHandle); start it plainly.
- NOT VERIFIED: that `tools/train_decide.py` and `tools/train_rollout_q.py` accept a feature block wider than 74 columns without
  changes; that old label folders (laptop `state/rl`) are still compatible after `psi()` grows (they are not, unless the new block
  is appended and the tools slice by column count).
- Nothing in this file has been run on the desktop PC.

## 10. How to report to the owner

He reads short, plain messages. Lead with the result, give real numbers (matches, wins for both models, seed range), say what was
not checked, and never call something better or working unless a run in this session showed it. After each piece of work list:
files changed; commands run with exit codes; checks and their results; and "not verified in the game" unless he saw it live.


## 9. Settings found on 2026-12-20 (use these for every label and benchmark run)

- `SP_SWARM_FRAC=0.6`: the simulated recorder reports 60 % of a swarm's bodies (max 8), as real matches show. Without it a swarm
  is one badge and the model never learns what a swarm looks like.
- `PROBE_CROWD=3`: extra label boards when 3+ enemy bodies are on our half.
- Labels from this view: `state/rl/s6/labels` (656 files, 10,604 boards). Older folders (`m3`, `crowd`, `barrel`) used the old view.
- A candidate that passes one 500-pair benchmark at the threshold must pass a second one on fresh seeds before install
  (one did pass and then failed, see `notes/improvement_log.md`).
- Five label-trained candidates tied or lost against live on the laptop. The big machine should spend its budget on many more
  realistic-view labels (10x) and on longer rollout horizons, not on more inputs.

## 11. START HERE (2026-12-20, written after the laptop's 10-hour night): the test that matters is real opponents

The 29 hand-picked decks of `tools/selfplay.py` are a diluted test: ten are won 95-100 %, and the model wins about 80 % overall
while the owner's real record is 53-62 %. The calibrated test is the 563 decks rebuilt from his recorded opponents
(`data/live_opponents.json`, refresh with `python tools/live_opponents.py`): the live model wins 58.6 % of 700 there.

Benchmark (one recorded opponent per seed; `--seeds` = number of paired matches; seeds on this PC start at 2,000,000):
```bash
SP_SWARM_FRAC=0.6 OPP_BOT=human SP_REAL=1 DECK_SIM_LEVELS_UP=2 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 PYTHONHASHSEED=0 \
  python tools/deck_sim.py models CAND.npz --opponents live --seeds 1000 --seed0 2000000 --procs <cores> --deck now --out state/rl/lad/b.jsonl
```
Labels against the same real decks (resumable: existing files are skipped):
```bash
SP_SWARM_FRAC=0.6 PROBE_CROWD=3 PROBE_DECKS=now OPP_BOT=human SP_REAL=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 PYTHONHASHSEED=0 \
  python tools/rollout_probes.py --seed0 2100000 --seeds 5000 --procs <cores> --arch live --folder state/rl/lad/labels
python tools/train_decide.py --matchup --labels state/rl/lad/labels --live data/brain/q.npz --out state/rl/lad/l1.npz
```
Install rule unchanged: gained - lost >= 1.64*sqrt(gained+lost) on >= 500 pairs, then the same again on fresh seeds, both on
`--opponents live`. Results so far on real opponents: `state/rl/s6/c5_wp.npz` (trained on the 29 decks) 57.0 % vs live 58.6 % of 700:
not better. No candidate trained on real-opponent labels has been benchmarked yet.

What the real matches of 12-18/19 say (47 wins, 29 losses; `state/rec19/*.py` are the scratch scripts): every win took a tower, only
18 of 29 losses did; tempo, elixir held and opening card do not differ; a single-target card into 3+ enemy troops is played 1.4
times per loss against 0.4 per win, while on simulator boards the same model picks splash 90 % of the time - a sim-to-real gap in
what the board looks like, not yet explained.

The zip made on 2026-12-20 contains the repository at that commit plus `state/rl/s6/labels` (1,294 files, 29 decks, realistic view),
`state/rl/lad/labels` (real opponents, as far as the laptop got) and the candidates `state/rl/s6/c5*.npz`.

Update, same day: `l1` (correction trained only on the 700 real-opponent label matches) scored 49.4 % against live 56.6 % on 700 fresh
real opponents - clearly worse, although its held-out label score was positive. So before generating 10x more labels, find out why
label gain turns into match loss (see `notes/improvement_log.md`, 2026-12-20 day). Cheapest experiments: alpha 0.25-0.5 on the
real-opponent benchmark; labels whose continuation is played by the candidate instead of the teacher (one round of policy iteration);
longer horizons. `train_decide.py --labels` takes ONE folder.
