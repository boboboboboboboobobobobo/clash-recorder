# How the bot actually played (round 3 analysis, 2026-11-26)

Scope: every recorded match the executor played for real (not dry run), read from `state/matches/*/*/` (summary, events, timeline,
units) and `state/exec_log.jsonl`. 14 distinct matches (see "data caveats"): 8 wins, 4 losses (31.8 s, 183.5 s, 80.7 s, 67.4 s) and
2 matches filed as `unknown` whose opponent crown banner was 2 and 3 (almost certainly losses, but not marked). The task text said
"the lone loss"; there are 4 filed losses now, plus those 2. Deck in all of them: Giant, Mini P.E.K.K.A, Musketeer, Knight, Archers,
Arrows, (Minions / Spear Goblins in the first session), Fireball in later ones. The advisor changed between sessions (the logged
`why` strings of the 21:39 and 10:xx sessions come from earlier code, for example Fireball and Arrows as "listed answers"), so
these numbers describe the old code, not the current one.

Method: bot "attempts" are the `batch` plays in exec_log inside a match's wall-clock window; "landed" is a recorder `card_played`
event of the same card 0 to 4 s later; elixir at play is the recorder's `elixir_before`; spell targets are exec_log `to` (screen px)
converted with the window of the time (left 1110, scale 730/524); "on nothing" means no recorded enemy unit inside the spell radius
0.8 s after the cast (Arrows 4 tiles, Fireball 2.5, the user's figures). All of it is read off recorder logs that have their own
errors (below).

## Data caveats found on the way
- Two recorder processes ran at once on 2026-11-26 (runs `104637` and `162045` wrote the same matches: m8 = 162045_m1, m9 = 162045_m2,
  same wall start to 0.1 s) and one line of `state/units.jsonl` is torn (it broke `tests/test_aim.py`, now made robust). Duplicates
  are excluded here.
- Two executors ran at once in the 10:46 session: exec_log holds 240 batch copies of the same play 20-40 ms apart (`start` events:
  four `friendly` starts before 10:46 and no matching `stop`). Counted once here.
- Elixir is read in whole steps (1.1, 2.1, 3.1, ...), not continuously.

## Per match (distinct matches the bot played)
| match | result | s | plays | per min | mean elixir at play | s at 10 | time under 2 elixir | unique drags / landed |
|---|---|---|---|---|---|---|---|---|
| 213922_m1 (old code) | win | 282 | 60 | 12.8 | 3.6 | 0.3 | 36 % | 65 / 60 |
| 101701_m1 | LOSS | 32 | 4 | 7.5 | 7.7 | 1.8 | 0 % | 11 / 4 |
| 101701_m2 | win | 172 | 24 | 8.4 | 4.3 | 0.3 | 18 % | 32 / 24 |
| 104637_m1 | unknown (opp 2 crowns) | 218 | 34 | 9.4 | 5.1 | 0.6 | 17 % | 40 / 34 |
| 104637_m2 | win | 175 | 26 | 8.9 | 4.0 | 0.3 | 32 % | 29 / 26 |
| 104637_m3 | unknown (opp 3 crowns) | 228 | 29 | 7.6 | 5.1 | 0.6 | 21 % | 41 / 29 |
| 104637_m4 | LOSS (2 towers) | 184 | 25 | 8.2 | 4.7 | 5.7 | 25 % | 42 / 25 |
| 104637_m5 | win | 118 | 13 | 6.6 | 4.6 | 0.3 | 31 % | 13 / 13 |
| 104637_m6 | win | 298 | 53 | 10.7 | 5.2 | 0.6 | 18 % | 62 / 53 |
| 104637_m7 | LOSS | 81 | 10 | 7.4 | 4.7 | 0.3 | 29 % | 10 / 10 |
| 104637_m8 | win | 175 | 24 | 8.2 | 4.8 | 0.3 | 25 % | 28 / 24 |
| 104637_m9 | LOSS | 67 | 9 | 8.0 | 4.8 | 0.6 | 29 % | 10 / 9 |
| 104637_m10 | win | partial at time of writing | | | | | | |
| 213422_m1 | win | 70 | 9 | 7.7 | 4.1 | 23.5 | 18 % | dry run, not counted |

Elixir leaked at 10: 0.3-5.7 s per match, except the very first dry-run match. The bot is NOT leaking elixir. It spends all of it,
at 24-39 elixir per minute against a regeneration of 21.4 per minute (42.9 after 2:00), always at 2-5 elixir, never building anything.

## The top findings (numbers)
1. **One drag in five never registered, and the losses are the worst.** 424 unique drags in 13 matches, 331 produced a
   `card_played` (78 %): wins 220 of 270 (81 %), unknown 63 of 81 (78 %), losses 48 of 73 (66 %); in the 32 s loss only 4 of 11. A failed
   drag leaves the elixir bar unchanged (Knight at 22.3, 24.3 and 26.3 s of 101701_m1: elixir 4.0, 5.0, 5.0, then it landed on the fourth
   try at 6.0). 104637_m4 at 108-113 s: Arrows, Mini P.E.K.K.A, Fireball, Knight, Knight, Arrows in six seconds while a Giant with
   Goblins and Skeletons reached the left tower; 4 of the 6 did not land. Part of this is the duplicate executor (two programs moving one
   mouse); a single executor still failed 7 of 11 in 101701_m1 and 8 of 32 in 101701_m2. Cause of the single-executor failures: unknown.
2. **70 % of all elixir went on answering cheap cards 1-for-1.** 807 of the 1147 elixir of landed plays were reactive answers to groups
   the opponent had paid 1-3 elixir for: Skeletons (1 elixir for three), Goblins, Bomber, Minions, Archers, untyped units. 66 attempts
   used a 3-4 elixir card on "1 enemy unit (type unknown), cheapest sensible answer". The opponents in the losses were swarm and
   cycle decks (Skeletons, Goblins, Tombstone, Archers, Minions, Bomber, plus a Giant): in 104637_m9 and m7 the left tower was gone
   at about 50 s and 60 s with our elixir at 0-3 the whole time. Of the tower damage I could attribute to a unit type near the
   tower (bar drops of 4 % or more, smoothed), about 85 % was Skeletons, Goblins or untyped small units; the Giant only 2 %.
3. **The opponent estimate is broken in a way that makes the bot push the Giant at 5 elixir.** The recorder's deploy counter
   over-counts: assumed elixir spent by the opponent was 3308 against at most 1189 that regeneration allows (2.8 times; per match 2.2
   to 5.0 times). `elixir_high <= 3` (the "drained" flag) was true for 55-94 % of every match. 21 of the Giants were played on that
   flag ("opponent elixir is low even at the upper bound"); 20 of 35 Giants were played at 5.1 elixir or less, with nothing behind
   them. Giants played with 7+ elixir: 3 of 7 took the enemy tower down by 10 %+ in 45 s; at 5-6 elixir: 11 of 20 (too small to
   separate; the tower bars flicker).
4. **Spells landed on nothing.** Of the 52 Arrows that registered, 18 had no enemy unit in their radius 0.8 s later; of the 10
   Fireballs, 7. Most were not swarms: "Arrows is a listed answer to Goblins" on one or two units, and Fireball as a "listed answer" to
   a Tombstone or a lone Archers (the current code no longer does that fallback). That is about 18 Arrows x 3 + 7 Fireballs x 4 = 82
   elixir, 7 % of everything spent. Cannot separate dead-on-arrival from aimed-at-a-ghost with these logs.
5. **No tank-first beatdown, no punishment.** 245 of the 331 plays that landed (74 %) are answers; Giant pushes are 35 plays in 13 matches (8 % of
   plays); where the Giant went, support came 4-7 s later in only 1.1 plays per push on average (0.75 when the Giant was played at 5
   elixir). The survivor rule ("a surviving unit is at the bridge") fired 11 times, 4 of them did not land, and it threw the Giant
   at 6 elixir. The opponent's pace was the same as ours (about 85 deploys per 3 minutes), so a bot that reacts to every play is
   always one card behind.
6. Data-quality: a typed "Giant" sat at (154, 159) for 100 s in 104637_m4 (the enemy tower area; the recorder reads the tower as a
   Giant), and a friendly unit at (152, 528) for 40 s. The first is now filtered (`still_s`, below).

## The four filed losses and the two unknowns, one line each
- 101701_m1 (32 s, 3 crowns against us in the file, left tower gone about 18-23 s): recorder started mid-match (elixir 9.6 at t 5).
  Goblins, Archers, Giant, Skeletons, Tombstone against us; 7 of 11 drags failed; the plays that landed were Archers, Musketeer, Arrows,
  Knight; the Mini P.E.K.K.A at 13.8 s with 8 elixir did not.
- 104637_m4 (183 s, 2 towers lost, we killed 1): their Giant went down the left at 7 s; our first three plays failed (duplicate
  executor), then Giant (right) at 11 s. Elixir 0-3 for the next 170 s. Left tower gone at 113-116 s with Giant, Goblins, Skeletons
  at it and four plays in four seconds (13 elixir, two failed); right tower at 148 s the same way. 3 of our 4 Giants came on the
  "drained" flag at 5 elixir.
- 104637_m7 (81 s) and 104637_m9 (67 s): Skeleton/Goblin/Archer/Minion cycle down the left lane; in m9 a 5-Skeleton group reached
  the tower at 42 s while we sat at 1 elixir and our Knight did not land; tower gone at 50 s.
- 104637_m1 / m3 (218 s, 228 s, opp crown banner 2 and 3): the same pattern, 5 and 3 Giants in 34 and 29 plays, mean elixir at play 5.1.

## What I changed (advise.py, play.py), each with tests
All in `tests/test_advise_round3.py` (23 tests), `tests/test_play_round3.py` (6), plus updated old tests.
- **Trusted drained flag** (`opponent_estimate_trusted`, `opponent_drained`): drained now needs `deploys_seen * 2 <= regen_total(t) + 2`
  (the estimator cannot have seen more elixir spent than exists); otherwise only a fresh typed 5+ elixir play counts. On the
  recorded matches (replaying the recorder's own estimate, 2406 samples) the flag drops from 78 % of the time to 21 %. `GIANT_DRAINED_MIN = 6`.
- **Tower spells on numbers** (`tower_spell_damage`, `tower_spell_choice`): damage = cardstats damage x waves x (1 - 70 %) (Fireball L3: 97.5;
  Arrows L1: 43). Tower hp at the ASSUMED level 4: 1750 (not in the dataset, not measured; larger = safer). The bar is 52 px, so one pixel
  is 34 hp of slack. Rules: finish (hp left <= spell + one pixel: Fireball at <= 7.5 % of the bar, Arrows at <= 4.4 %; the old rule
  threw Arrows at 8 %, which cannot kill), follow-up (hp left <= spell + units already within 6 tiles x 60 dps x 3 s; the 60 dps is
  an assumption), chip (Fireball only, trusted-drained opponent, hp left <= 3 spells, 3 elixir kept back).
- **Offensive Fireball** on a clump on their side (y 100-290) when at least 2 units would die and the elixir value destroyed (cardstats
  hp and cost per unit) beats the cost by 1; keeps 2 elixir back.
- **Defence by composition** (`tank_of`): a typed unit with 1200+ hp (the Giant) is answered as the tank by `fastest_killer`, even with
  Skeletons around it (before, the swarm made it "swarm-like" and it got a Knight); a tank is answered when it reaches the river
  (`TANK_TRIGGER_Y`), so the defender meets it inside the towers' range; **the tower tanks cheap groups**: a group worth 2.5 elixir or
  less (no tank, no Mini P.E.K.K.A or Giant) with the tower at 75 %+ and our elixir under 9.3 is left for 4 s, then answered;
  Arrows on a clump must win the trade (value >= cost - 0.5) while the tower in that lane is 60 %+ (unknown tower = old rule).
- **Defend then counter**: a survivor at the bridge now gets a support card first (Musketeer, Mini P.E.K.K.A, Archers, Knight; needs 6
  elixir and 1 left); a Giant behind it only at 9.5+ elixir and not with a known elixir deficit (our elixir minus the opponent's estimate
  when the estimate is consistent). Scenario 13 (strict xfail) now passes and the xfail is removed.
- **Tank-first offence**: the Giant is played alone; support goes behind it one card at a time (at most 2) once a friendly unit in the
  lane is at the river and 3 s have passed (`memory["tank"]`), placed 3 rows behind that unit. Our own Giant no longer counts as a
  "survivor" that triggers the support at once.
- **Bridge spam** (no Giant, trusted drained, 6+ elixir): one cheap card at the first row below the river in the lane opposite their last
  play, not a stack at the tower.
- **Reserve**: pressure plays (1c, 1d) keep 3 elixir back, 4 when the opponent cycle verdict is risky.
- **Ghosts**: `play.py` MotionTracker adds `still_s`; `advise.is_ghost` ignores typed non-building enemy units that stood still for 20 s on
  their half.
- **play.py**: single-instance lock (`state/play.lock`, `msvcrt`/`fcntl`, dies with the process) because of the double executor; every
  drag is now confirmed (slot emptied or changed, or the elixir bar dropped by about the cost) or logged as `unconfirmed` after 2.2 s
  (its slot is released), with counters `confirmed` / `unconfirmed` and `memory["play_failures"]`. This adds measurement; it does not
  yet fix finding 1 (cause unknown).
- Tests touched: `test_advise.py` (support-behind-Giant, nearly-dead-tower Arrows, survivor counter, bridge spam updated to the new rules),
  `test_scenarios.py` (xfail of scenario 13 removed), `test_aim.py` (reads only valid lines of the live units file).

## Simulation before / after (tools/sim_compare.py, notes/sim_compare.md)
Same replay as tools/sim.py (enemy, towers and friendly units replayed from the log; our elixir and hand simulated), but with the opponent
estimate rebuilt the recorder's way, over-counting included. The baseline is `advise_round2_baseline.py` (frozen copy of the old advisor).
13 bot matches:

| | plays | elixir spent | on defence | Giants (under 6.5 elixir) | spells (on nothing) | offence plays |
|---|---|---|---|---|---|---|
| before | 351 | 1167 | 785 (67 %) | 43 (31) | 49 (10) | 64 |
| after | 356 | 1169 | 738 (63 %) | 26 (6) | 54 (10) | 66 |

Honest reading: the sim says the new advisor spends the same elixir with a few fewer, better-timed Giants (31 low-elixir Giants down to
6); defence share falls only 4 points (the tower-tank rule needs a known healthy tower and a cheap group, and the replay's groups are often
untyped); spells on nothing did not improve in the sim (10 of 49 before, 10 of 54 after, 20 %); mean elixir at a play rose by about 0.5 in most matches.
The sim cannot show whether any of these plays would have won a fight, nor the effect of drag failures.

## Not verified
Nothing here was verified in a live match. Specifically: tower hp 1750 and the 60 dps follow-up are assumptions; Arrows damage (dataset
per wave, 3 waves) is from the 2023 dataset; the cause of failed drags (finding 1) is unknown and the new confirmation only measures
it; the ghost filter and trusted-drained thresholds are fitted to these 13 matches (2.0 elixir minimum per opponent card is an
assumption); the recorder's deploy over-counting (finding 3) should be fixed at its source (`clash_recorder/opponent.py`, not mine);
sim_compare cannot tell if the spell plays would hit.

---
# Round 4 (2026-11-26): estimator, data rules, deck, drags

Files: `clash_recorder/opponent.py` (rewritten), `advise.py`, `play.py`, `clash_recorder/inputs.py` (drag only), tests `test_opponent_round4.py`,
`test_advise_round4.py`, `test_drag.py`, `test_play_round4.py`; tools `tools/opp_validate.py` (+ frozen `tools/opponent_round3_baseline.py`),
`tools/sim_compare.py` (before = `advise_round3_baseline.py` with the recorded estimate, after = new advisor with the new estimator);
outputs `notes/opp_validate.md`, `notes/sim_compare.md`.

## 1. Opponent elixir estimate (finding 3), measured on the replayed matches
Replay of `state/matches/*/*/units.jsonl` (16 files now, 14 distinct bot matches, one of them a dry run) through the old and new `OpponentModel`.
Switching off one cause at a time on the old code: type flicker on one unit (typed units linked by type) 2430 -> 1653 elixir charged; memory 3 s -> 8 s -> 1591;
both -> 926. Other causes found in the data: units first seen on OUR half (our own units read as enemy, or old units that came back: 21 of the 35 tracks of one match), a typed "Giant" standing on their tower, single-frame detections, a Tombstone vote on a unit that walks, a 3.5 or 4 default cost.
New model: tracked units with a type vote, born on their half and outside tower sprites, 2 sightings to count, cost per type (card cost x ceil(units / units
per card); Archers 2 units, Goblins 3), untyped cost by group size (3.5 / 3 / 2.5, an assumption), spend capped at what the estimate holds (+0.5), the
estimate re-synced to about 0 when a deployment exceeds it (`over_budget` counts these), same for the low/high bounds.
| | old | new |
|---|---|---|
| elixir charged / regen budget (16 matches) | 2762 / 1356 = 2.04x | 950 / 1356 = 0.70x |
| deployments | 801 | 334 |
| share of samples with elixir_high <= 3 ("drained") | 56 % | 17 % |
Per match the new ratio is 0.27x to 1.06x. There is no ground truth for the opponent's elixir: "plausible" = at most the regeneration budget, and in aggregate
below it because spells and hidden cards are not seen. Weak spots: matches 104637_m10, m5, m9, m7 and 213422 read 0.27-0.46x (few units were
detected or most of them stood on our half), the estimate there sits near 8-9, i.e. "they have a lot"; this errs on the safe side for pushing.

## 2. Advisor, data rules (all with graceful fallback to the hand-written rules when a file is missing)
* `data/placements.json`: defence tile per enemy type and lane (`place_card`; Mini P.E.K.K.A vs Giant (4,21) / (13,21), Cage vs Giant the 4-3 plant (7,20) / (10,20),
  Cage vs Hog in line (3,20) / (14,20), Mega Knight cage in the other lane (12,18) / (5,18), Skeletons vs Mini P.E.K.K.A (8,20) / (9,20) ...); 'avoid' tiles are never
  used; supports are staggered by the widest spell they have shown (Arrows 7, Fireball/Zap 5, Log 4 tiles, 5 when unknown, the old 1.6 tiles only when four of their cards
  are known and none is a spell); support behind our Giant uses the data column (same as the tank).
* `data/counterattacks.json`: `ca_rule_matches` = the reference matcher plus the suffix rule for numeric keys (verified identical to the reference on 9 scenarios x 40 rules);
  `counter_state` builds the flat state from `state['opponent']` (opponent elixir only when the estimate is consistent; cycle verdict risky/safe/unknown -> True/False/None,
  unknown never satisfies a clause). The highest-priority matching rule decides: hold / cycle = veto of every optional push (and a cheap cycle card at the cap), play = first
  step executed when the card is in hand, the lane resolves and the elixir allows (Giants never into a building / siege / Mega Knight lane). Rules the numeric round-3 code
  already decides (tower finish, offence Fireball, Arrows on the swarm at our tank, lane rules, support after the tank) are skipped. Cheap chips are not used when a real Giant push is affordable.
* `clash_recorder/cycle.py`: `OurCycle` synced from the hand every tick (deck = cards.json `your_deck_inferred`, else the 8 distinct cards seen; the state has no "next card",
  so the queue is learned from cards that leave the hand); `bait_plan` on the support we would play behind the Giant, one cheap bait card at the bridge first when their spell
  is probably in hand; `elixir_reserve` replaces the fixed reserve of 3 (cheapest non-win-condition card in single elixir, 1 in double, 0 when the opponent is verified drained).
## 3. Deck
Valkyrie: surround answer to ground swarms of 3+ units (listed before Knight, kept next to the tower, never against air or 1-2 units), second card next to the tower against a tank with
2+ swarm escorts, and in FOLLOW_ORDER / SURVIVOR_SUPPORT. `CARD_ROLES` + the dataset give every card of cards.json a role (test); a card with no explicit rule defends by role;
spells and buildings are no longer thrown away by the "never sit at the cap" rule. Both decks (current and notes/deck_research.md) are covered by a test that plays every card
in some situation. `data/synergies.json` Valkyrie entry changed to has_card_rule true (the old test asserted none).
## 4. Drags
428 unique drags in 13 matches: 85 % registered. Failures: a repeat of a failed play in the same slot registered 19 % of the time (16 cases) and 0 % in 6 more; a play in ANOTHER slot
less than 2 s after a landed play 73 % (n=45) against 93 % at 4 s or more (n=86); spells 71 % (Arrows) and 58 % (Fireball) against 89-96 % for troops; no dependence on elixir margin, state age, batch
position. `state/exec_log.jsonl` holds no `confirmed`/`unconfirmed` events (the confirmation was never run live), so the real confirm rate is unmeasured.
Changes: `inputs.drag_schedule` (hover 60 ms, cursor check with re-send, press, hold 50 ms, 10 steps of 16 ms, rest 80 ms on the target, release; 0.39 s per drag, was 0.12 s), `PLAY_LOCKOUT_S`
1.0 -> 1.8, retry once when a drag did not register and the slot still shows the card (the advisor decides again on the fresh state, the failed play is removed from its memory), after two failures
that slot is left alone for 5 s, `stop` event logs confirmed / unconfirmed / retries / gave_up. DRAG_LATENCY_S 0.12 -> 0.4.
## Not verified
Nothing here ran in a live match. The cause of the failed drags is a hypothesis (pointer queue of the emulator, card animation); the new drag timing and the 1.8 s lockout are the standard remedy
and a measured correlation, not proven. Estimator parameters (memory 3.5 s, gate, 2 sightings, untyped costs, over-budget slack) were chosen on these 16 replays, so they are fitted to them.
sim_compare cannot show whether a play would win a fight; with the new estimator the sim player no longer sees "drained" opponents, so pressure plays (31 -> 7) and bridge spam (15 -> 1) disappear and
the same elixir shows up as defence (65 % -> 70 %): the replayed enemy does not react to what we do.
