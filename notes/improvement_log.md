# Improvement log (improver agent)

## Cycle 1, 2026-11-26 20:40-20:55

**Inputs.** state/matches/index.jsonl has 45 matches; the only one newer than notes/mistakes_round5.md is `20261126-203539_m1` (35.5 s, unknown result, 3 plays). Its deck was Skeleton Army / Goblin Barrel / Arrows /
Mini P.E.K.K.A / Musketeer (a foreign deck: cardlogic path). It shows nothing new for the 8-card bot deck. `data/pro_learned_rules.json` does not exist yet (no pro-learner output to read);
pro_gameplay_rules.json R01-R31 were checked against advise.py: the applicable ones (R01 slow opening, R02/R03/R15 lane punish, R08 final-minute tower spell, R13 tower tanks, R19/R30 stagger, R22 kite) are already coded; R12 (king) does not apply
(the opponent deck has no spells).

**Changes (with evidence)**
1. `clash_recorder/cardstats.py::_patch_goblins` (data hole). `data/cards_all.json` holds the Goblins card as ONE `GoblinDummy` (count 1, damage None). So `cardstats.time_to_kill(x, 'Goblins')` treated 3 goblins as one 105-hp unit and
   Goblins could not be a legal attacker. Fixed from the real `Goblin` character of `data/raw/crapi_micro/cards_stats_characters.json` (damage per level, 1.1 s) and micro_rules.json (count 3). Tests: `tests/test_round7.py` (3 tests). Sim
   (tools/sim_round5.py, 26 matches, `after`): plays 641 -> 637, elixir spent 1960 -> 1950, time under 4 elixir 39 % -> 38 %, Giants under 7.5 elixir 7 -> 5. Small, direction as expected (fewer answers wasted on a mis-sized Goblin group);
   not an outcome measurement.
2. `tools/fightsim.py` + `notes/fightsim_round7.md` (new, 1-D lane fight model with princess tower; assumptions in its docstring: tower level 4, enemy level 4, no lateral geometry). Findings used as a check of the planned answers:
   - Tower alone vs one card of the opponent deck: Skeletons 0 hp, Bomber 0, Goblins 62, Minions 61, Archers 220, Mini P.E.K.K.A 1122, Giant 1716 (it dies after 28 s). Cheap swarms really are "the tower's job" (matches R1/R13 and TOWER_TANK_VALUE).
   - Mini P.E.K.K.A: a 1-elixir Skeletons decoy at the centre / behind the tower cuts the tower loss from 1122 to 0 (cost 0.7-1 elixir): supports DECK_PREFS (Skeletons, Spear Goblins first). Nothing to change.
   - Lone Giant: Archers + Spear Goblins at the centre (5 elixir) lose 0 tower hp and no unit; Mini P.E.K.K.A (4) loses 396 tower hp; Archers alone (3, behind) 528. The advisor's Cage / Mini P.E.K.K.A answer is acceptable, the ranged pair is better when
     nothing else is on the board (TODO, not coded: needs a replay check of the lateral geometry, the 1-D model hides blocking and escorts).
   - No contradiction with DECK_PREFS found; the Minions row of DECK_PREFS (Spear Goblins first) scores 2.0 against 2.5 for a Skeletons decoy: noise.
   Tests: 4 fightsim sanity tests in tests/test_round7.py.
3. No behaviour change in advise.py / cardlogic.py / play.py by me this cycle (baseline `advise_round6_baseline.py` kept; sim_round6 against it: 637 -> 637 plays, 0 differing batches, but both versions now include the other editor's edits, see below).

**Concurrent editor found.** advise.py and play.py were edited at 20:43-20:48 by someone else ("round 7": generic play of unnamed hand cards, `GENERIC_*` constants, stale-elixir logic in play.py). That is outside my edits. After it,
`tests/test_advise.py::test_nothing_to_do_holds_and_unnamed_cards_are_never_played` fails (an unnamed hand at 9.9 elixir now plays, which is the intended new behaviour; the test's expectation is stale). I did not touch it. Backups of the pre-edit files: state/backups/20261126-204016/.

**For the recorder owner**
- 172930_m6: after our left tower died (73.4 s) the timeline keeps flipping `your_left` between 0.83 / 0.36 / 0.37 / 0.84 and GONE for 90 s (dozens of toggles). A destroyed tower must stay destroyed; the crown counter (R14) depends on a stable missing bar.
- cards_all.json Goblins record is a GoblinDummy (fixed on read in cardstats; `data/build_cards_all.py` should take the `Goblin` character). Same hole: Princess, Skeleton Barrel, Firecracker, Super Archers (no damage).
- 203539_m1: the foreign deck's cards were named, but enemy deploys at 0.8 / 1.8 s are untyped ("?" cost 3.5): opening deploys are the least typed.

**Unverified / remaining.** Everything in fightsim is a model (levels, geometry). No new loss to replay this cycle. TODO queue is in notes/continuous_state.json.


## Cycle 2, 2026-11-26 21:05-21:50 (input: four losses 203539_m1, 210146_m1, 210146 match 2 (raw), 211008_m1 (raw) + the lead's latency and Giant/Cage messages)

Backups: state/backups/20261126-210847/ (before) and 20261126-213335/ (after). Frozen baseline of this cycle: `advise_round7_baseline.py` (advise.py before my edits); the baseline for the NEXT cycle is `advise_round8_baseline.py` (advise.py after this cycle).
Tools: `tools/sim_round7.py` (new; before/after with win-condition, time-under-4-elixir, early-cap, cheap-run and reaction-time metrics; `--trace <match> --from --to` prints the current advisor tick by tick), results in `notes/sim_round7.md`.

### 1. What went wrong, per match (P = proven from the logs, H = hypothesis)

**203539_m1 (A, Triple Draft, 35.5 s, deck Skeleton Army / Goblin Barrel / Arrows / Mini P.E.K.K.A / Musketeer / Giant ...).**
- P: Skeleton Army played at 1.1 s at 10.0 elixir ("at the cap; spend the cheapest card") with nothing on the board; the first enemy unit was seen at about 2.8 s.
- P: the left tower reads 86 % at 10.2 s and 52 % at 12.5 s (a real gradual damage curve here); the advisor held on 'the group is worth 2.0 elixir and the tower is at 86 %: let the tower tank it for 4 s' and 'Musketeer was played 1.1 s ago: waiting 2.5 s' while broke (1.2-3.8 elixir after Musketeer + Knight at 10.8 / 13.3 s). 7 elixir were spent in the first 14 s, 3 plays in 35 s. Verdict: decided by TEMPO (opening spend + waits) plus the idle 21 s (fixed earlier by round 7).

**210146_m1 (B, Triple Draft, 136 s, 22 plays, mean elixir 3.42).**
- P (main finding): the recorder names slot 3 as Minions / Lightning / Giant in turn (card_replaced at 9.1, 16.3, 17.4, 19.6, 24.2, 28.9, 30.2, 43.4, 44.2, 51.5, 53.5 s ...). The executor dragged "Minions" from slot 3 at 10.5, 19.1, 52.7, 61.0, 86.6 s; only the first registered (recorder: ONE Minions play; summary: executor Minions 5). The other four drags happened at about 3.1 elixir: the card in slot 3 was the 6-elixir Goblin Giant (deck given by the lead), unaffordable, so nothing moved. It was never played because the bot never reached 6 elixir while spending 3-5 on Ice Spirit x5, Mega Minion x4, Mini P.E.K.K.A x4, Electro Wizard x3, Valkyrie x3. Cause class: RECOGNITION BLINDNESS (hand art misread; the 'landed 26/26' counter is wrong, 4 of 26 drags did nothing) + TEMPO / no banking for the win condition.
- P: 'your_left 1.0 -> 0.0, abs 3052 -> 15' in ONE sample at 4.8 s, and 'your_right 3052 -> 2707 -> 15' at 14.6 / 15.2 s. The only enemy unit near the left tower at 4.8 s is one untyped unit at (160, 501), 77 px from the tower centre, deployed at 1.7 s; nothing in the read deck deals 3037 hp in 0.28 s. The 'abs' value 15 (also 9 in 210146 m2, and 15 for the king at 67.1 s in 211008) is a constant small number read when the bar is at 0 / gone: it looks like a level-badge or digit fragment, not a hit-point count. I cannot tell whether the tower truly died at 4.8 s; the end frames show all three of our towers as rubble, so they died before 136 s. H: bar occluded, read as 0.0 with a garbage number. The advisor treated the left tower as dead for 130 s ('tower 0%', 'tower gone / unread').
- P: 20 of 22 plays 'enemy type unknown'; 1 Giant seen at 16.0 s, a Valkyrie at 62 s. enemy_right ended at 0.41.

**210146 match 2 (C, normal deck Skeletons / Spear Goblins / Giant / Arrows / Musketeer / Archers, towers 1890).**
- P: Skeletons at 6.0 s at 10.0 elixir (cap, no threat), Giant at 14.5 s with 9.1 elixir, Arrows 23.9 s, Musketeer 32.9 s. Opponent (per the typer): Skeletons, Skeleton Army, Tombstone, Bomber, Goblins, Musketeer, Archers, Valkyrie, Mini P.E.K.K.A, many 'None'.
- P: right tower 1890 -> 9 with bar 0.0 in a single sample at 32.0 s; king 3054 -> 687 at 46.0 s (bar fraction and digits agree, 0.945 -> 0.222, a consistent read); the king then falls to 140 only at 65.7 s. Nothing on the board explains 2239 hp in 0.34 s (nearest enemy about 120 px). H1: a misread step; H2: a big unit the typer calls 'Skeletons' (the lead's Giant Skeleton idea). Not confirmable from saved data (no mid-match frames archived). Open for the recorder owner.
- Verdict: tempo + recognition (tower reads), not a card-answer error.

**211008_m1 (D, normal deck, 109 s).** Right tower 1890 -> 1458 (46.8 s) -> 0 / abs 9 (48.3 s); our 'Skeletons kite' at 46.0 s.
- P: the Mini P.E.K.K.A is first seen at (409, 449) with age 0.0 at 44.8-45.1 s: 63 px past the river with NO earlier track and no enemy_deploy event (the last deploy is the Musketeer at 37.0 s); from 46.5 s it is untyped at (409-411, 482), static for 8 s. So the advisor could not react before about 45.1 s; the Skeletons went at 46.0 to the centre tile (301.8, 467.2), 107 px from it, never its nearest target. The tower lost 432 then 1449 hp in 1.5 s, consistent with Mini P.E.K.K.A hits. H: the tracker lost the unit while it crossed; the late kite is recognition blindness plus bad geometry, not an advisor wait.
- P: exec_log shows Goblin Cage at 66.6 s from the executor FALLBACK ('fallback: slot 0 (Goblin Cage) unplayed for 65s'); `_fallback_plan` defaulted to the LEFT lane unless an enemy was on the field, and a fixed spot behind the tower; the pushes were in the right lane.

Plays of 211008_m1 (time, card, why from exec_log, verdict):

| t (s) | card | why (live) | verdict |
|---|---|---|---|
| 5.0 | Archers | at the cap, cheapest card | bad: spent at the cap on nothing (their Musketeer + Skeletons still on their half); opening hold now |
| 6.0 | Musketeer | '2 x Musketeer in the right lane; kills it fastest' | bad: a second 3-4 elixir card 1 s after the first against one Musketeer the tower could take (7 elixir gone by 6 s); probably a double read of one unit |
| 18.2 | Giant | R2 lane read: Giant left, 'elixir near cap' at 7.04 | bad: 5-elixir Giant leaving 2 against a live right-lane push; no support for 31 s (Musketeer only at 49.5 s); now blocked when it leaves < 3 elixir with enemies past the bridge |
| 23.3 | Arrows | 4 Skeletons heading right, value 3.3 for 3 | ok (wins the trade), but the elixir was needed for the Giant's support |
| 31.2 | Spear Goblins | 6 x Skeletons right, R5 planned answer | ok |
| 37.6 | Archers | 4 units left (Skeleton Army), cheapest sensible | ok-bad: Arrows / Valkyrie would be the answer; none in hand |
| 46.1 | Skeletons | Mini P.E.K.K.A kite at the centre tile | bad geometry (late-decoy rule added) |
| 49.3 | Musketeer | 1 unit right lane, type unknown, tower already 0 | ok |
| 66.1 | Goblin Cage | executor fallback, left lane | bad: building into the lane without enemies, wrong side; fallback fixed |
| 69.2 | Arrows | 4 Archers right | good |
| 74.6 | Spear Goblins | 1 Goblins unit, tower gone | ok |
| 82.8 | Skeletons | R13 instead of Archers, 1 unit | ok |
| 86.0 | Archers | 2 Goblins | ok |
| 97.2 | Musketeer | 7 units right | ok-bad: a single-target 4-elixir card against 7 units |
| 105.6 | Arrows | 3 units unknown | good |

Decided by: tempo (7 elixir in the first 6 s, 3.1 left for the first push) + the Giant alone at 18 s + recognition blindness for the Mini P.E.K.K.A (first seen 0.5 s before the tower hit).

### 2. Changes (advise.py unless stated; tests in tests/test_round8.py, 18 tests)
1. `round8_overlay` + `_r8_track` (run in `advise()` around `_advise`; an exception falls back to the plain answer):
   - win-condition starvation: a troop win condition (cardlogic profile is_wincon: Goblin Giant, Giant, Hog ...) in hand and none played for 40 s (clock starts when first in hand, never reset by a vanishing name): with elixir >= cost + 2, no emergency, no enemy tank out, nothing past the bridge in the quiet lane, it is played in the lane the opponent is NOT using at the cardlogic push tile and registered as the tank (the existing support rule follows); while starving, a cheap play that would leave < cost + 2 becomes a hold ('bank') unless an emergency exists. Emergency = our tower in the threatened lane < 50 %, gone with enemies at it, a tank / big hitter, >= 3 units, or a big hit in the last 5 s.
   - opening: a play whose only reason is 'at the cap' is held until an enemy unit has crossed the river or 20 s have passed.
   - at most 2 cheap (<= 3 elixir) non-spell plays in a row within 30 s while mean elixir stays under 4, unless an emergency exists.
   - a tower that loses >= 600 hp inside 1.2 s and survives (>= 150) gets the best cardlogic defender at once when nothing else was planned; the per-lane hit-point loss rate (hp/s over 1.5 s) is published to memory.
   - a heavy win condition is not sent when it leaves < 3 elixir with enemy units past the bridge.
2. handle_lane: the 'tower tanks cheap groups for 4 s' rule no longer applies to BIG_HITTERS (Mini P.E.K.K.A, P.E.K.K.A, Prince, Dark Prince, Giant Skeleton, Bandit, Valkyrie, Hog, Giant, Mega Knight, Royal Giant, Battle Ram, Golem) or while the lane's tower loses >= 150 hp/s; the 2.5 s same-group wait is lifted under the same loss-rate condition. KITE_TYPES extended with the big single-target hitters.
3. Late decoy: a kite target already at y >= 433 (and not yet at the tower) gets the decoy one row in front of it (between it and the tower), not the centre tile (geometry from 211008 above).
4. Giant / Hog / Golem / Balloon / Ram family (live screenshot: Giant on our tower at 800 hp, Cage beside the tower, Skeletons dropped on it): the Goblin Cage goes down at the 4-3 tile while the tank is above y = 440 (about the pull row); after lock-on the Cage is removed from the options, and swarms / spirits (Skeletons, Ice Spirit, Fire Spirit, Skeleton Army, Bats, Goblin Gang) are removed from every answer path including the round 7 generic defence, so the answer is damage (Mini P.E.K.K.A at its feet, ranged behind). Not verified live; R8_LOCK_Y is an estimate.
5. play.py: default 50 Hz; `read_state()` prefers state/fast.json when newer (merged over latest.json); MIN_LOCKOUT_S 0.6 -> 0.35 (the 1.8 s lockout while a drag is unconfirmed and the 2.0 s same-slot lockout are unchanged); each play logs `reaction_ms` (from the first time WE saw that lane's enemy track at or past the river) and `track_age_s`; a 'hold' event with the advisor's why is logged when enemies are past y = 290 (de-duplicated, at most every 2 s per message); fallback: lane from the deploy distribution of the last 60 s (else last deploy lane, else the lowest enemy, else RIGHT), never a spell or a building, placement from cardlogic.dead_slot_play.
Existing tests changed (intended behaviour changes): tests/test_advise.py (2 states given t), tests/test_advise_round5.py (R7 dead-slot test uses a hand without a win condition), tests/test_cardlogic.py (round-5 battery skips states with a late decoy or a Giant-family unit).

### 3. Sim before/after (tools/sim_round7.py, 30 matches incl. the two raw ones; baseline advise_round7_baseline.py; enemy replayed, our elixir simulated; NOT an outcome measurement)
| | plays | elixir spent | time under 4 elixir | win condition within 60 s (matches whose sim deck holds one) | mean longest gap without a win condition | plays at the cap in the first 10 s | mean longest cheap run |
|---|---|---|---|---|---|---|---|
| before | 696 | 2116 | 38.5 % | 14 / 30 | 104 s | 42 | 3.1 |
| after | 658 | 2047 | 38.9 % | 17 / 30 | 78 s | 12 | 2.9 |

Reaction (enemy track crossing y >= 386 to our next play, tracks answered within 15 s): before median 2.42 s (148 tracks), after 2.53 s (162 tracks). NOT improved in the sim: the time is dominated by our simulated elixir and the banking holds a few more plays. Time under 4 elixir did not improve either (38.5 -> 38.9 %). The latency work in play.py (50 Hz, fast.json, lockout) and the recognition delay cannot show in this sim: measure live with the new `reaction_ms` and 'hold' events.

### 4. Where the advisor's INPUT looked wrong (for the recorder owner / perception audit)
- Hand slot identity: 210146_m1 slot 3 = Goblin Giant read as Minions / Lightning / Giant (11 card_replaced events); four executor drags of 'Minions' did nothing; 'landed 26/26' counts them as landed. Suggest never naming a card from one frame, and checking the drop-cost digit against the name (hand entries carry the catalog cost, not the digit read).
- Tower hit points: abs 15 / 9 with bar 0.0 (three towers in three matches) is a constant garbage read at bar 0; single-sample drops of 1881-3037 hp (B left 4.8 s, B right 15.2 s, C right 32.0 s, C king 46.0 s) that no unit can cause. A destroyed tower should read gone (None), not a small number; a fall from full to about 0 inside 0.3 s should be held until confirmed.
- 211008 m1: Mini P.E.K.K.A first seen at age 0.0, 63 px past the river, no enemy_deploy event, typed for only 1.3 s then untyped; static at (410, 482) for 8 s while hitting the tower (check the tracker's anchor point).
- Untyped 'None' enemy units: 20 of 22 B plays, most of C's early units; C's 'Skeletons' x12 per the typer, some probably Goblins / Skeleton Army.
- The same Musketeer counted twice at 6.0 s in D ('2 x Musketeer').
- exec_log: holds were never logged (now logged by play.py); 'confirmed' events exist for drags that moved nothing.
- Full suite: 14 failures: the known unrelated ones (test_collection x7, test_deploy, test_opponent_round4, test_screens, flaky test_recorder_speed) plus test_hand_exemplars, test_handart (speed), test_identify_summary, which are recorder-side and which I did not investigate.

## For the improver (from the perception audit, 2026-11-26 ~22:00, see notes/perception_audit.md) - DO NEXT
- latest.json now carries: towers_quality, towers_pending, hp_loss_rate (HP/s per tower), last_spend + spends (elixir drops), hand entries with name_conf + cost + cost_checked, perception {typing_rate, mean_conf, layout_conf, stale_frames, ghost_filter, poor: [...]}.
- Use hp_loss_rate >= 400 as "unknown big hit" -> best defender at once.
- Ignore stationary units with hp <= 0.05 (dying silhouettes still read as units).
- When perception.poor contains "typing_rate<0.3", treat enemy types as unknown and decide from coarse/group/hp_loss_rate.
- Do not drag a hand slot whose name_conf is low; prefer the cost when the name is uncertain.
- play.py: confirm drags with last_spend/spends (elixir drop) instead of only the slot picture.
- Tower values that dropped implausibly are now held in towers_pending until confirmed; do not react to a single-sample tower collapse.

## Cycle 3, 2026-11-26 22:33-23:20 (input: farm run 20261126-220241, m1-m11 analysed, m12-m13 seen live after the first reload)

Backup before: state/backups/20261126-223347/ (advise.py, cardlogic.py, play.py, sim_round7.py, test_round8.py renamed .bak so pytest does not collect it).
Frozen baseline for this cycle: `advise_round9_baseline.py` (= advise.py before my edits, byte-identical to advise_round8_baseline.py).
Note: the panel reloaded advise.py while I worked. For a few minutes the live advisor carried a KeyError in `tower_low_reads` that only fires for a
state without a `match` key (the tests caught it; the live states carry `match`, and exec_log shows no `advise_error`). It is fixed.

### 1. The run, measured (exec_log batches/holds, timeline, events; scratch scripts, numbers reproducible with tools/scorecard.py and tools/sim_round7.py)
Results m1-m11: 6 wins (m2 2-1, m4 3-0, m6 3-0, m8 3-0, m10 3-0, m11), 5 losses (m1 1-3, m3 0-2, m5 0-2, m7 0-3, m9 0-3).
- **Reaction time explains the split best.** Median executor `reaction_ms` in wins: 375, 1110, 2516, 1125, 1156; in losses: 3406, 4844, 2844, 2961, 3610.
  Most holds while enemies are on our side say 'threat in the X lane but nothing affordable' (31-76 per match) or 'let the tower tank it for 4 s'.
- **P: Arrows into rubble.** 29 'OVERRIDE: enemy tower has about 0 hp' Arrows in m1-m13; **25 of them hit an already destroyed tower** (towers_src
  'destroyed', abs 0, bar None): m1 84/118/139 s, m2 100/135/155, m3 142/160/180, m4 142, m7 171, m8 99/128/151, m9 166/183, m10 105/132/162, m11 40/83/124,
  m12 109/135/161. 75 elixir thrown away, and the Arrows were missing on defence (m9 166.5 s Arrows at rubble, then 6-10 Goblins in the left lane at
  168-173 s answered by Musketeer / Archers / Knight one after another). Cause: `tower_low_reads` read abs 0 as 'about 0 hp'.
- **P: a tower melting while we hold.** m4 47.9-56.5 s: our right tower 1890 -> 508; hand (events) Goblin Cage / Mini P.E.K.K.A / Skeletons / Giant,
  elixir 6-9; the advisor held 'nothing affordable' for 9 s (Mini P.E.K.K.A excluded as a slow hitter vs a swarm, Cage/Giant no answer, R13 against
  Skeletons; the round 7 safety net needs y >= 435 or 9.3 elixir, the Goblins stood at y 407) and then sent the Giant to the OTHER lane at 9.1 elixir.
  m11 10.2-16.0 s: right tower 1418 -> 2 with the attacker undetected (en = [] in units.jsonl), Giant sent left 'near the cap' at 12.7 s.
  Same pattern on the king in m6 86.7-90 s (2659 -> 1606) and m1 116 s. 19 big-loss episodes (recorder hp_loss_rate >= 400) in the recorded rows: only 7
  answered in that lane within 1.5 s.
- Other plays seen but not changed this cycle: the Mini P.E.K.K.A is mostly played by the executor FALLBACK after 45-90 s (m1 67 s, m3 47 s, m9 90/181 s);
  untyped single units are valued at 1 elixir, so R13 sends Skeletons or holds even when the unit turns out to be a tower killer (m11 6.6 s at 10 elixir).

### 2. Changes (advise.py unless stated; tests/test_round9.py, 12 tests from the recorded situations above)
1. Recorder signals (DO NEXT list), `round9_inputs` run first in `advise()`:
   - hand: `name_conf` < 0.6 or a read `cost` that contradicts the name's cost -> the name is dropped, the slot is played only by its read cost (generic rules);
   - dying silhouettes: bar <= 0.05, not moving (vx/vy < 8 px/s), previous read already <= 0.3, low for at most 1.5 s, and only while the lane's tower is NOT
     losing >= 100 hp/s. (Measured: 45 of 78 tracks that read <= 0.05 recovered later, mostly single-frame 1.0 -> 0.0 blips, so a plain 'hp <= 0.05' filter
     would hide live units; live m12 78-81 s an attacker read 0.0-0.03 for 2.4 s at our tower while it fell 1191 -> 569 and the first version hid it.)
   - `perception.poor` containing `typing_rate<...` -> enemy troop types blanked (`type_unreliable` keeps the guess; buildings keep their type).
   - towers: `enemy_tower_destroyed` (towers_src 'destroyed', or bar None with 0 hp) -> never a finish target; held by match. `towers_pending` needs no
     advisor code: the recorder keeps the old value while a drop is pending.
2. `round9_big_hit` (after the round 8 overlay): one of our towers (king included, lane from the lowest enemy or the lane whose tower is gone) loses
   >= 400 hp/s (recorder `hp_loss_rate`, or the round 8 1.5 s rate) or >= 450 hp in 3 s, and the plan is not already a defence in that lane (a tower-finish
   override is kept): the best cardlogic defender against the units seen in that lane goes down at once; if none is seen, Mini P.E.K.K.A > Knight > Valkyrie
   > ... in front of the tower. Guards: one per lane per 2.5 s, not right after our own card in that lane, never a spell / building / heavy win condition,
   and a single spell-sized step (< 400) with nobody on our half is ignored (Rocket / Lightning / Fireball on the tower).
3. play.py: a drag is also confirmed by the recorder's spends log (drops after the click adding up to the batch cost within 0.5).
4. tools/sim_round7.py: passes towers_src / hp_loss_rate to the advisor and reports 'rubble casts' and big-hit episode answer times.

### 3. Sim before/after (tools/sim_round7.py --before advise_round9_baseline.py, 44 matches, full table in notes/sim_round9.md; NOT an outcome measurement)
| | plays | elixir spent | time under 4 elixir | wc within 60 s | early cap plays | finish casts at rubble | big-hit episodes answered in-lane within 1.5 s | median answer time |
|---|---|---|---|---|---|---|---|---|
| before | 1041 | 3237 | 39.0 % | 26 / 46 | 17 | 25 | 7 / 19 | 2.57 s |
| after | 1054 | 3281 | 39.3 % | 25 / 46 | 17 | 0 | 14 / 19 | 0.55 s |

Reaction from a river crossing to our next play: median 2.48 s both (603 vs 568 tracks answered). Elixir and win-condition metrics are flat (the elixir that
went into rubble now goes into defence in the sim). The tower damage these answers would save cannot be measured here (the replayed enemy never reacts).

Scorecard before (live, m1-m11 of run 220241): react_ms median wins 375-2516 / losses 2844-4844; elx_mean 3.5-5.2. 'After' needs the next live matches:
read `python tools/scorecard.py` and grep exec_log for 'round 9 big hit' and 'OVERRIDE' (the latter should now only fire at living towers).

### 4. For the recorder owner
- Undetected attackers at our tower: m11 10.2-16.0 s the right tower went 1418 -> 2 with no enemy unit published near it (the unit walked in at 4-9 s,
  then vanished or went stale at (410, 453)); m6 86-90 s and m12 78-81 s attackers at the tower read hp 0.0-0.07 for seconds (bar misread on a live unit).
- hp bar blips: 45 of 78 enemy tracks that read hp <= 0.05 in run 220241 read >= 0.3 again later (mostly one frame of 0.0 between 1.0 reads).
- typing: 'Goblins' typed for units standing still at y 407 (m4 47-56 s) while our tower 140 px away lost 1400 hp: probably Spear Goblins (range) typed as Goblins.


## Cycle 4, 2026-11-26 23:28-00:20 (input: losses 220241_m12, m13, 224313_m1, m2, 224910_m1; 230241 m1-m3 and 231219_m1 seen at the end)

Backup before: state/backups/20261126-232800/ (advise.py, cardlogic.py, play.py, sim_round7.py). Frozen baseline: `advise_round10_baseline.py`
(= advise.py at the start of this cycle). cardlogic.py and play.py unchanged this cycle.

### 1. Play-by-play of tonight's losses, ranked by tower HP lost (scratch scripts: tower episodes = >= 400 hp lost inside 5 s, exec_log holds/plays in the window)
1. **A lone UNTYPED attacker left to the tower** (about 3300 hp in two matches). 224313_m1 71-86 s: one untyped unit (typed Valkyrie for one frame at 80.5 s)
   walked down the left lane y 343 -> 477 while we held 'threat in the left lane but nothing affordable' at 5.1 -> 8.1 elixir with Knight / Mini P.E.K.K.A
   in hand; cause: `TOWER_HANDLES` contained None (a lone untyped unit + tower >= 70 % = silent return), then 'worth 1.0 elixir: let the tower tank it 4 s',
   then 'R13 no card costs at most 2.0'. Left tower 1399 -> 2. 220241_m12 75.9-79.9 s: same chain at 3.1-4.1 elixir (Archers affordable), left tower
   1593 -> 811, then R13 sent Skeletons 'instead of Musketeer'. Evidence for a new value: of 17 lone tracks that crossed the river untyped and were typed
   later (all 2026-11-26 evening matches), 14 were 3-5 elixir cards, 3 cheap; 83 more were never typed.
2. **7 elixir at the cap into two lanes right before a push** (220241_m13: right tower 1890 -> 0 in 26.5-31.6 s, then the king 3056 -> 13; 6823 hp in the
   match). 18.3 s Archers left + Musketeer right ('pressure both lanes') while a Minion Horde (17.3 s) was at y 302-306 in the right lane and a Mini
   P.E.K.K.A followed (21.1 s): 3.1 elixir left, Arrows on the Horde, Skeletons on the Mini P.E.K.K.A, our own Mini P.E.K.K.A drawn at 24.4 s with 1.1
   elixir. Same pair at 224313_m1 5.7 s (Musketeer + Knight before anything crossed). The round 8 opening hold only matched 'at the cap'; the spread's
   second card says 'double-lane pressure', so the pair went through.
3. **Broke during the big pushes** (most of the remaining episodes: elixir 0.2-3.1 in 220241_m13 32-58 s, 224313_m1 79-104 s and 133-142 s). Mostly the
   consequence of 1 and 2 plus the win-condition starvation Giant (224313_m2 122.7 s left at 7.1 elixir while the right lane was attacked). Not changed.
4. Recorder artifacts counted as losses: 224910_m1 your_right 1890 -> 0 in one sample at 72.4 s with no enemy in that lane (the match ended 1-1);
   224313_m2 your_left 1678 -> 0 in one sample at 124.4 s. These are not play mistakes (see section 4).
Holds 'threat ... but nothing affordable' with >= 5 elixir in the loss windows were all case 1 (lone untyped) or a group still above THREAT_Y.

### 2. Changes (advise.py; tests/test_round10.py, 9 tests from the recorded situations, each also run against the baseline to prove the mistake)
1. `group_value`: a lone untyped unit is worth `R10_LONE_UNTYPED_VALUE` = 3.0 (swarm pieces keep 1 each); `TOWER_HANDLES` no longer contains None (a lone
   TYPED Skeleton / Goblin / Bomber is still left to a healthy tower). Effect: no 'tower tanks it' wait, R13 allows a 3-4 elixir card, R1 urgency at y >= 401.
2. Placement: a lone untyped attacker already at y >= 433 gets the melee answer one row in front of it (between it and the tower), not the middle tile
   (230, 476) which was ~4 tiles from its path with ~3 s left before lock-on (224313_m1 78.8 s at (143, 456)).
3. Round 7 safety net 1z: 'at the tower' also when the lane tower loses >= `R10_RANGED_RATE` (80 hp/s, recorder hp_loss_rate or the round 8 rate) with an
   enemy past the river (ranged attackers stand at y ~400-410, short of the y >= 435 line: 220241_m4 47-56 s).
4. Round 8 opening hold also matches the spread's 'double-lane pressure' card.
5. `round10_cap_spread` (after round 9): a cap spread is cut to ONE card (the cheaper one) behind the bridge of the lane of an incoming push when non-building
   enemy units are on the board at y >= 250.
Existing tests changed (intended): tests/test_advise.py lone-unit test uses a typed Skeleton; tests/test_cardlogic.py round-5 battery skips states with a
lone untyped unit in a lane or a round10_cap_spread answer.
TODO items done: untyped single unit valued at 1 (item 1), the y >= 435 safety line (item 3). Mini P.E.K.K.A by fallback: of ~50 Mini P.E.K.K.A plays tonight
16 were executor fallbacks after 45-97 s; the excluding rules were R13 (untyped lone = 1 elixir, cost 4 > 2) and 'swarm-like' (two untyped units). Item 1
removes the first; the second (two untyped units -> swarm, Mini P.E.K.K.A excluded) is unchanged and is the next candidate.

### 3. Sim (tools/sim_round7.py --before advise_round10_baseline.py, 49 matches incl. 230241 m1-m3, notes/sim_round10.md; NOT an outcome measurement;
the placement change 2 was made after the sim started and is not in these numbers)
| | plays | elixir spent | time under 4 elixir | wc within 60 s | mean longest wc gap | early cap plays | cheap run | big-hit answered in-lane <= 1.5 s | reaction median / mean |
|---|---|---|---|---|---|---|---|---|---|
| before | 1134 | 3531 | 39.8 % | 28 / 49 | 77 s | 19 | 2.5 | 17 / 25 | 2.50 / 3.78 s |
| after | 1119 | 3538 | 40.1 % | 23 / 49 | 78 s | 22 | 2.6 | 18 / 25 | 2.26 / 3.62 s |
Reaction from a river crossing to our next play improved (median -0.24 s). Cost: 'win condition within 60 s' fell 28 -> 23 (the elixir that used to wait
for the Giant now answers lone units); the longest gap is unchanged (77 -> 78 s). Watch this live.

Scorecard before (live, the losses analysed): our_lost 3780-6823, enemy_lost 210-2595, react_ms 719-4578. Already after cycle 3's round 9 reload:
230241_m1 loss 3780 / 2705, m2 win 1685 / 2485 (react_ms 625), m3 win 4124 / 2848, 231219_m1 ? 2270 / 3315. 'After' for this cycle needs the next live
matches: `python tools/scorecard.py`, and grep exec_log for 'round 10' and 'already at y=' plays.

### 4. For the recorder owner
- Tower value to 0 in ONE sample with no attacker: 224910_m1 your_right 1890 -> 0 at 72.4 s (stays 0; match ended 1-1, so possibly the 0 is a misread or
  the value was frozen at 1890 before); 224313_m2 your_left 1678 -> 0 at 124.4 s. towers_pending did not hold either drop.
- Live attackers flagged stale while walking: 224313_m1 77-79 s the Valkyrie at (143, 427-456) 'stale' for several frames; 220241_m12 75.9-79.5 s the
  attacker at (164, 471-480) stale with hp 0.62 -> 0.00 while the tower lost 220 hp/s.
- Count inflation in one group: 220241_m13 24.9 s '4 x Mini P.E.K.K.A' (one card), '2 x Minion Horde' at 39.5 s.
- Typing: 83 of 100 lone tracks that crossed the river untyped were never typed in the whole match.


## Cycle 5, 2026-11-26 23:16-23:50 (local clock; input: live matches after the cycle-4 reload 231530_m1, m2, 232030_m1-m4; every archived match for the replays)

Backup before: state/backups/20261126-231741/ (advise.py, cardlogic.py, play.py, sim_round7.py, fightsim.py, test_decks_data.py.bak).
Frozen baseline: `advise_round11_baseline.py` (= advise.py at the start of this cycle). cardlogic.py / play.py unchanged. Note: the executor reloaded advise.py at
23:20, 23:25, 23:26 and 23:29 while I worked, so 232030_m1-m4 already ran parts of this cycle (every intermediate file passed pyflakes and the round tests).

### 1. Live check of cycle 4 (scorecard + exec_log; executor reload with the cycle-4 code at 23:14:44)
| match | code | result | our_lost | enemy_lost | react_ms |
|---|---|---|---|---|---|
| 230241_m1-m3, 231219_m1 | cycle 3 | 3 W, 1 L | 1685-4124 | 2485-3780 | 625-2937 |
| 231530_m1 | cycle 4 | L 0-3 in 84 s | 5377 | 162 | 6203 |
| 231530_m2 | cycle 4 | L | 6757 | 238 | 7547 |
| 232030_m1 | cycle 5 (partial) | L | 2257 | 1274 | 1781 |
| 232030_m2 | cycle 5 (partial) | L? (banner 0-3) | 5298 | 2408 | 4250 |
| 232030_m3 | cycle 5 | W 3-0 | 603 | 3780 | 1961 |
- Too few matches to judge; the two cycle-4 matches were against Giant / swarm decks that out-cycled us (231530_m1: Giant answered with Mini P.E.K.K.A + Knight +
  Musketeer = 11 elixir at 12-17 s, then broke at 0.1-2 elixir for 15 s while the left tower fell).
- Lone-unit defence fired (plays '1 enemy unit(s) ... Knight / Musketeer / Archers', one 'already at y=455' Mini P.E.K.K.A); no hold 'worth 1.0 elixir' any more.
- Giant starvation: live first Giant at 55 s, 89 s, 43 s (round 8 starvation each time). Not starved in the sense of never, but the harm was the OPPOSITE:
  **231530_m1 55.7 s the starvation sent the Giant into the right lane where an attacker (track 14, flagged stale in that frame) was walking down; at 59-60 s
  the right tower lost 478 hp in 3 s at 2.1 elixir.** Same pattern as the TODO 224313_m2 122.7 s. Fixed (change 2).

### 2. Changes (advise.py; tests/test_round11.py, 7 tests, the behaviour tests run the baseline too and reproduce the recorded mistake)
1. `r11_two_cards`: two UNTYPED units are two cards (not 'swarm-like'; valued 2 x 3.0) when the recorder's coarse.hp_class says both are non-light (p >= 0.5),
   or, without a confident coarse class, when their tracks were born >= 1.5 s apart. Evidence (units.jsonl of every archived match, untyped pairs past y 330
   whose tracks were typed later): swarm pairs born together (age difference median 0.0 s, 75 % <= 0.3 s, n = 44), pairs with a mid-size card not (median 5.9 s,
   75 % >= 1.8 s, n = 18); spacing does not separate them (median 27 vs 35 px). units.jsonl has no coarse field, so the coarse branch is live-only.
   Recorded case: 224313_m2 117.9 s, untyped Giant + Mini P.E.K.K.A in the right lane, hand Giant / Mini P.E.K.K.A / Cage / Arrows at 6.8 elixir:
   baseline 'nothing affordable' (then live the Giant went to the other lane), now Mini P.E.K.K.A in that lane.
2. Round 8 starvation: the quiet-lane check now sees stale-flagged attackers past the bridge, and with any attacker on our half the win condition needs
   cost + 4 (R11_STARVE_DEFENDER) instead of cost + 2; the bank hold keeps the old threshold (defence is never blocked by it). Test from 231530_m1 55.66 s.
3. Placement vs arrival (task 3): replay engagement check over tonight's runs (scratch script engage.py: the defender lands after exec 0.4 s + deploy 1.0 s;
   attacker speed from micro_rules by type, else the track's vy, else 1 tile/s; lock = tower front edge minus the attacker's range; a troop retargets to the
   nearest target until it attacks). Baseline per rule (bad = lands after lock-on, or placed farther than the tower and locks first):
   round9_big_hit 12 / 13 bad (centre tile (291, 476) 5-6 tiles from an attacker already on the tower), fastest killer 8 / 15, R5 deck pref 5 / 12, listed answer
   5 / 14, cheapest sensible 41 / 191 (26 of them simply late: the attacker was at the tower when the play was made), kite 'put Skeletons in the middle'
   3 / 4 (Mini P.E.K.K.A still at y 338-369; the 1-D model is borderline here, not changed), R13 2 / 21, round 10 late lone 2 / 15.
   Fixes: (a) round 9 big hit: a melee answer (range <= 2 tiles) against an attacker already at y >= 440 is dropped beside it, 18 px toward the middle
   (231530_m2 125.8 s: Skeletons now (219, 530) next to the attacker at (200, 519) instead of (291, 476)); (b) the round 10 'one row in front of it'
   placement also covers TWO untyped attackers past y 433. After: round 9 answers land within ~1 tile of the attacker (still classed 'late' by
   definition: the tower is already being hit); round 10 late placement 21 plays, 17 OK.
4. tests/test_decks_data.py::test_advisor_coverage_agrees_with_advise_py...: the test counted ANY quoted card name in advise.py as a card rule. Mega Minion /
   Skeleton Army / Ice Spirit are named only in the generic lists NO_DAMAGE_VS_TANK (round 8) and R9_BLIND_ORDER (round 9). The data (has_card_rule false) is
   right: draft.py rates has_card_rule cards as 'base' (played well) and these are not; so the TEST was wrong. It now skips those two constant lines;
   data/synergies.json unchanged.

### 3. Sim (tools/sim_round7.py --before advise_round11_baseline.py, 54 matches, notes/sim_round11.md; NOT an outcome measurement)
| | plays | elixir spent | time under 4 elixir | wc within 60 s | mean longest wc gap | early cap plays | cheap run | big-hit answered in-lane <= 1.5 s | reaction median / mean |
|---|---|---|---|---|---|---|---|---|---|
| before | 1236 | 3902 | 42.1 % | 26 / 54 | 79 s | 24 | 2.6 | 22 / 33 | 2.14 / 3.62 s |
| after | 1237 | 3905 | 41.8 % | 26 / 54 | 81 s | 24 | 2.4 | 22 / 33 | 2.26 / 3.71 s |
Mini P.E.K.K.A plays 101 -> 108, Giant 104 -> 99 (several starvation Giants 1-7 s later, once the attacker is gone), 'swarm-like' plays 140 -> 136,
R13 cheap swaps 38 -> 32. Reaction median +0.12 s (the Giant waits now cost a few early answers in the sim's simulated elixir).
Live (cycle 5 code from 23:20): 88 plays, Mini P.E.K.K.A 10 (2 direct '2 enemy unit(s)' plays; 3 still by the fallback, preceded by low elixir and
'group worth 2.0, let the tower tank it' holds = same-age pairs), 'dropped beside it' fired twice.

### 4. For the recorder owner
- units.jsonl (match archive) does not carry coarse / group / candidates / p_not_unit that latest.json has: the coarse-class rules cannot be replayed.
- Walking attackers flagged stale for single frames (231530_m1 track 14 at 55.56 s and 56.35 s while moving 392 -> 480); stale tracks are dropped by most
  advisor rules.
- Attackers on our tower read hp 0.0 while alive (231530_m1 22.7-25.2 s (144, 451-452) 0.0, later 1.0); 224313_m2 117.9 s Mini P.E.K.K.A at 0.03.
- A unit typed Giant 14 times (224313_m2 track 24) is untyped again later (types are not kept per track once assigned).
- 231530_m1: our left tower destroyed by ~30 s; index result source 'tower_hp_inferred'.
Existing test changed (intended): tests/test_cardlogic.py round-5 battery also skips states with exactly two untyped units in a lane (1 of 400 differed: the
round 11 pair rule / late placement). Full suite: 12 failures = the known unrelated ones (test_collection x7, test_deploy, test_opponent_round4, test_screens,
test_recorder_speed) plus this battery before the skip; after it only the known ones.


## Cycle 6, 2026-11-26 (bash clock 23:34-00:2x; input: live 231530_m1-m2, 232030_m1-m4, 233247_m1-m2 vs the cycle-3 matches)

Backup before: state/backups/20261126-233815/ (advise.py, cardlogic.py, play.py, sim_round7.py, fightsim.py). Frozen baseline: `advise_round12_baseline.py`
(= advise.py at the start of this cycle). cardlogic.py / play.py unchanged.

### 1. Did cycles 4-5 make play worse, or did the opponents get stronger? (scratch scripts over index/summary/timeline/units/exec_log)
- Results: cycle-3 code (230241 m1-m3, 231219_m1) 3 W 1 L; run 220241 (cycles 2-3) 6 W 5 L 3 unknown. Cycle 4/5 code (231530 m1-m2, 232030 m1-m4, 233247 m1-m2)
  2 W 6 L. Fisher-type odds on these counts are ~0.1-0.2: suggestive, not proof.
- Opponents: princess towers 1890 in every match since 220241 except **231530_m1 (2030 = one level higher)**; enemy deploy rate (assumed elixir/min) 18-37 in
  the cycle-4/5 losses vs 14-39 in earlier wins and losses; same card pool (Goblins / Skeleton Army / Minions / Giant / Archers / Musketeer). Opponent
  strength explains 231530_m1, not the others.
- Elixir: we spend ~80-87 per full match in every version (ours/opp ratio 0.78-1.52, no separation between wins and losses).
- **Offense fell**: damage dealt (enemy_lost) median ~2500 before vs ~1270 after (162, 238, 1274, 2408, 3780, 1621, 356); Giant plays per match 2.25 ->
  ~1.7. Sim (sim_round7, advise_round10_baseline = cycle-3 code vs cycle-5 code, 57 matches): plays 1327 -> 1310, spend flat, wc within 60 s 33 -> 28,
  early cap plays 21 -> 25, big hits answered <= 1.5 s 21 -> 25. So cycles 4-5 traded some win-condition tempo for faster defence; the tower loss did not fall.
- New rules in the losses: R10 lone-untyped answers fired 30 times / ~99 elixir in 8 matches (about 4 per match). 4-5 of them (~14 elixir) went at tracks that
  lived < 1.5 s or were born ON our princess tower ((382, 539), age 0.07 s, 232030_m1 32.4 s and 112.4 s Archers): ghosts. Fixed (change 2). The rest
  answered real units (several typed later as Giant / Goblins / Minions). R11 pair rule and 'dropped beside' fired a few times, no harm found.
  Nothing reverted: no new rule is shown to cost a tower; the ghost answers were the provably wasted part.
- Where the tower HP went (5 losses, 23.7k hp, per advisor state at the time of each loss sample, implausible >600 hp steps excluded):
  **'threat but nothing affordable' (broke) 12.6k, mean elixir 2.3**; same-group 2.5 s wait 5.0k (mean elixir 1.5, i.e. also broke); within 3 s of our play 2.6k;
  'no threat' 2.3k (231530_m1: king attackers at y 561-583 after the left tower fell); tower-tanks-it 1.0k; R13 0.1k. The plays preceding the broke losses
  were mostly 'cheapest sensible answer vs swarm-like' (Knight / Musketeer / Archers one at a time into 7-14 Goblins / Skeleton Army / Tombstone pushes in
  double elixir) and Arrows. This is the biggest remaining source; it is a deck/tempo problem and was NOT changed this cycle (TODO).

### 2. Changes (advise.py; tests/test_round12.py, 5 tests, behaviour tests run the baseline too)
1. `r12_late_front` (TODO from the cycle-5 audit): a melee answer (range <= 2 tiles) to one or two NAMED ground attackers already past the pull row
   (y >= 433) goes one row in front of the deepest one (deeper than MY_TOWER_Y - 45: beside it, toward the middle), instead of the middle tile / cardlogic
   tile. Recorded: 230241_m2 40.7 s Knight vs Giant at (402, 445) went to the middle tile; 220241_m9 63.9 s Knight and 220241_m12 143.4 s Mini P.E.K.K.A vs a
   Giant at (147, 446) the same. Arrival: from y >= 433 the attacker reaches the tower front in <= ~3 s at 1 tile/s, a middle-tile defender (4-6 tiles away,
   exec 0.4 s + deploy 1 s) arrives after lock-on. Sim: 52 plays take this placement.
2. `r12_ghost` (in round9_inputs): an untyped enemy track younger than 1 s, born at y >= 500, with no other enemy within 60 px, while neither its lane tower nor
   the king loses >= 100 hp/s, is ignored. Evidence: tracks born at y >= 520 in every archived match: 61, median life 0.7 s, 4 ever typed. Sim: 168 unit-ticks dropped.
Existing test changed (intended): tests/test_cardlogic.py round-5 battery skips plans with an r12_late_front play (11 of 400 differed, all this placement).

### 3. Sim (tools/sim_round7.py --before advise_round12_baseline.py, 59 matches, notes/sim_round12.md; NOT an outcome measurement; placement is not modelled)
| | plays | elixir spent | time under 4 elixir | wc within 60 s | mean longest wc gap | early cap plays | cheap run | big-hit <= 1.5 s | reaction median / mean |
|---|---|---|---|---|---|---|---|---|---|
| before | 1366 | 4327 | 42.7 % | 29 / 59 | 80 s | 27 | 2.4 | 25 / 38 | 2.22 / 3.64 s |
| after | 1361 | 4317 | 42.6 % | 30 / 59 | 79 s | 27 | 2.5 | 25 / 38 | 2.25 / 3.66 s |
Live scorecard trend (first 5 vs last 5 matches of the index): broke_pct 51.6 -> 28.4, elx_mean 3.34 -> 4.14, react_s -> 1.72; wins 2 -> 1 of 5.
Full suite: the known unrelated failures only (test_collection x7, test_deploy, test_opponent_round4 x2, test_screens, test_recorder_speed).

### 4. For the recorder owner
- Enemy-team ghost tracks born on OUR princess tower plate: 232030_m1 track 17 and 54 at (382-383, 539), age 0.07-0.12 s (units.jsonl flags them stale, the
  executor state apparently did not: they were answered). 61 enemy tracks born at y >= 520 across the archive, median life 0.7 s.
- units.jsonl `stale` differs from what the executor saw (same ghost answered live while archived as stale from birth).
- King-tower reads when the king bar first appears: 232030_m4 58.3 s king 3056 -> 678 -> 2500; 231530_m2 144.6 s '2378 lost in 3 s' at 0 hp/s: round 9 big
  hit fires on it (1 elixir Skeletons each time).
- Opponent card levels are only visible via tower HP (2030 in 231530_m1): publishing the enemy king level per match would let the scorecard separate
  'stronger opponent' from 'worse play'.


## Cycle 7, 2026-11-26/27 (bash clock 23:48-00:15; input: cycle-6 findings, 231530_m1/m2, 232030_m1/m4 swarm episodes, live matches since 233247)

Backup before: state/backups/20261126-234900/ (advise.py, cardlogic.py, play.py, sim_round7.py, fightsim.py, the three edited tests as .bak, these notes).
Frozen baseline: `advise_round13_baseline.py` (= advise.py at the start of this cycle). cardlogic.py / play.py unchanged.

### 1. Findings (scratch scripts over units/timeline/events/exec_log, and the sim with an instrumented advisor)
- **Swarm episodes** (>= 4 enemy units of one lane on our half for >= 1.5 s): 231530_m2 130-174 s, max 18 units (Minions / Skeleton Army / Tombstone /
  untyped), 12 plays in 42 s (Skeletons, Knight, Musketeer, Arrows, Archers, Skeletons, Knight, Mini P.E.K.K.A, Arrows, Archers, Skeletons, Knight), each at
  1-4 elixir, ~1.5k hp off the right tower, then the king. 123-130 s left lane: Arrows at 119.6 s on 3 units, then 11 units at 133.7 s met by a Musketeer.
  231530_m1 62-76 s and 232030_m1 55-61 s (1260 hp) show the same pattern. The live deck (Knight, Musketeer, Archers, Skeletons, Arrows, Mini P.E.K.K.A, Giant,
  Goblin Cage) has ONE splash card.
- **Why the Giant is not played** (sim, every archived match, ticks with the Giant in hand and >= 6.5 elixir): 'no threat' holds 2.5k ticks, 1261 of them
  on the counter-attack veto `no_push_opp_full_no_survivor` (opponent estimate >= 7, our elixir <= 9) and 286 on `single_elixir_no_survivor_wait_for_double`;
  86 plays spent the CHEAPEST card at the cap. Remaining blocked idle ticks with >= 8 elixir: first-45-s info rule 487, R1 'tank seen in the last 20 s' 312,
  R14 lead 276 / chase 190 (kept), stale attacker on our half 49.

### 2. Changes (advise.py; tests/test_round13.py, 11 tests; the recorded swarm state 231530_m2 133.6 s is reproduced on the baseline)
1. `round13_overlay` (runs last in `advise()`):
   (a) swarm discipline: a non-splash play into a lane with >= 4 enemy units on our half (no tank; swarm-typed or untyped) while that lane's tower is >= 40 %
       and not losing >= 400 hp/s (round 9 big hits keep their answer): splash in hand but unaffordable -> hold ('splash first'); no splash and a defender
       already went into that swarm in the last 6 s -> hold ('soak, bank for a counter-push'); a >= 4 elixir single-target card -> the cheapest soaker
       (Knight > Archers > Spear Goblins > Skeletons) in front of the tower, or a hold when there is none.
   (b) tempo win condition: a 'no threat' hold or a cap-spend becomes the Giant when elixir >= cost + 3 (single) / + 2 (double elixir or behind a survivor),
       nothing of theirs on our half (stale included), no enemy tank on the board at y >= 250 or seen in the last 10 s, >= 20 s since the last win condition,
       after 45 s or two enemy plays. Lane: behind a surviving defender, else the lane the opponent is not pressuring (lane read / last deploy), never a
       building lane. Vetoes kept: survivor_but_opp_has_elixir_hold, giant_not_before_info, the 'Giant waits' cycle (their counter in hand), R14 lead/chase.
   (c) counter-push: a surviving defender (not a building / win condition) in the counter-push zone, hp >= 0.5, elixir >= 5, nothing on our half: support
       (Musketeer > Archers > Spear Goblins > Knight > Mini P.E.K.K.A; a ranged survivor gets a front unit) behind / in front of it, at most every 8 s.
   (d) double elixir: the two-lane cap spread becomes one pair in the quiet lane (melee in front, ranged behind, staggered).
2. Double elixir: Arrows only when they kill >= 4 (3-unit clumps go to a troop) while the lane tower is >= 40 % and nothing is at the tower (y >= 485).
3. Coordinator / recorder cycle 2 request: the '4 x Mini P.E.K.K.A' labels were advise.py's (n = the whole lane group, named after the tank). handle_lane now
   labels groups by composition ('1 Mini P.E.K.K.A, 1 Goblins, 1 untyped'). Stale units: `_advise` already drops them; round 13 counts only fresh units for
   swarm size and uses stale ones only to BLOCK an offence play. 'held' hp needs no advisor change (it is the trusted last healthy value).
Existing tests changed (intended): tests/test_advise.py single-elixir Giant hold now checked at 7.6 (tempo needs 8, was 9); tests/test_cardlogic.py round-5
battery skips round13 rules and double-elixir Arrows; tests/test_decks_data.py skips the round 13 category lists (synergies data unchanged).

### 3. Sim (tools/sim_round7.py --before advise_round13_baseline.py, 65 matches, notes/sim_round13.md; NOT an outcome measurement; new offence proxies)
| | time under 4 elixir | wc within 60 s | wc plays / match | wc + support pairs | counter-push plays | single-target cards into swarms (elixir) | big hit <= 1.5 s | reaction median |
|---|---|---|---|---|---|---|---|---|
| before | 43.3 % | 30 / 63 | 1.98 | 56 | 55 | 119 (355) | 27 / 46 | 2.16 s |
| after | 44.8 % | 37 / 63 | 2.14 | 60 | 71 | 109 (315) | 25 / 46 | 2.27 s |
Win condition per match 1.98 -> 2.14 (target 2.25; the rest is blocked by the info rule and R14 lead/chase), counter-pushes +29 %, single-target cards into
swarms -8 % (40 elixir). Cost: two big-hit episodes answered later than 1.5 s, reaction median +0.11 s, time under 4 elixir +1.5 points (the Giant spends).
The tower cost of the soak holds cannot be measured here (the replayed enemy never reacts): watch live, grep exec_log for 'round 13'.

Live scorecard (tools/scorecard.py): cycle-4/5 code 2 W 6 L; cycle-6 code (234249_m1 - 235921_m2) 3 W 3 L 1 unknown, damage dealt (enemy_lost) 1413, 2604,
1549, 3780, 4074, 2080, 3003 (median ~2600, back to the cycle-3 level); trend first 5 vs last 5 matches: broke_pct 51.6 -> 37.4, elx_mean 3.34 -> 3.82.
Full suite: only the known unrelated failures (test_collection x7, test_deploy, test_opponent_round4 x2, test_screens, test_recorder_speed).

### 4. For the recorder owner
- Stale single-row blips are 37 % of published enemy units (coordinator); units.jsonl still lacks coarse / group fields.
- The opponent elixir estimate is 'trusted' often enough to veto 1.2k sim ticks at >= 7: check opponent.py against the recorded deploys of swarm decks
  (are Skeleton Army / Goblins pieces counted as separate deploys?) to tell whether the 'opponent full' vetoes are real.
- Friendly units are mostly untyped (232030_m1: 288 of 606 friendly unit-rows typed None); survivor types come from our last answer in that lane.
- King activation reads (round 9 big hit fires on '0 hp/s, 2378 lost in 3 s') still open.


## Cycle 8, 2026-11-27 (bash clock 00:10-00:35; input: live 234919_m3 - 001301_m2, exec_log 'round 13' entries, sim over 69 matches)

Backup before: state/backups/20261127-001246/ (advise.py, cardlogic.py, play.py, sim_round7.py, fightsim.py, test_round13.py.bak, these notes).
Frozen baseline: `advise_round14_baseline.py` (= advise.py at the start of this cycle). cardlogic.py / play.py / sim tools unchanged. All edits installed
atomically (staging copy in the scratchpad, compile check, temp file + os.replace).

### 1. Live check of round 13 (13 'round 13' exec_log entries since 1795755386; tower hp from the archived timeline 6 s later)
- **Soak holds preceded whole-tower losses.** 235921_m1 11.2-14.9 s: six soak holds at 6.1-7.1 elixir; the 'defender that went in' was Skeletons (1 elixir,
  aimed at Archers) and the swarm was 5 Minions + 3 Goblins + Archers; the planned card (Archers) shoots Minions. Left tower 1890 -> 0 by 21.4 s (lossL
  65-218 hp/s already during the holds). Each hold also left a **phantom answer note**: _advise notes every PLANNED defence, so after the overlay turned
  Archers into a hold the lane waited 2.5 s more for 'Archers was played 0.0 s ago' (pre-existing for every overlay hold, round 8 included).
  235921_m3 14.5 s: hold at 5.1 elixir (tower 100 %), tower 1890 -> 56 within 6 s. 235921_m1 217.7 s: hold at 3.1 elixir with the right tower at 44 %,
  831 -> 46 (the recorder's hp_loss_rate read 0 during 831 -> 393). 235921_m2 23.0 s: hold at 1.1 elixir, 288 hp.
- Counter-push fired 3 times (234919_m3 60.8 s Archers, 235921_m1 177.7 s Knight, current match Knight), each at 5.1 elixir; no tower loss followed.
- Tempo Giant fired once (235921_m2 53.8 s, 8.0 elixir, quiet right lane); enemy towers unchanged 15 s later (inconclusive).
- Results since the round 13 reloads: 235921_m1 unknown, 235921_m2 L, 235921_m3 L, 000954_m1 W, 001301_m1 L and 001301_m2 L are **recorder outages**
  (exec_log: 'recorder is not updating latest.json' 117, 'status occluded' 305, in_match False; 4 plays / 0 plays). Clean: 1 W 2 L 1 unknown.

### 2. Changes (advise.py; tests/test_round14.py 6 tests, recorded state 235921_m1 11.78 s reproduced on the baseline)
1. Round 13 soak tightening: a pure soak HOLD needs the lane tower >= 70 % (R14_SOAK_HOLD_FLOOR; the Knight soaker swap keeps 40 %), the defender already in
   that swarm must have cost >= 3 (R14_SOAK_DEF_COST; r13['def_cost'] recorded with the soak window), no hold against an air swarm (>= 2 and >= 1/3 flying
   units) when the planned card hits air, and no (a)-rule at all while the lane tower lost >= 8 % in the last 3 s (own history, R14_DROP_*) or loses
   >= 150 hp/s (LOSS_RATE_HOT).
2. Phantom answers: advise() drops the answer notes _advise added this tick when the final plan does not play them; if an overlay swapped the card in the
   same lane the note is renamed to the card really played. The overlay chain moved into `_r14_advise_tail` (same order, same bookkeeping).
3. Counter-push reserve (task 3): round 13 counter-push support must leave >= 2.5 elixir (R14_COUNTER_RESERVE, was 1.0).
Existing tests changed (intended): test_round13 soak tests now use a 75 % tower (at 58 % the card goes); the counter-push test expects Archers at 5.6
(Musketeer would leave 1.6).

### 3. Task 2 / task 3 findings (sim, scratch scripts bigdiag.py / simvar.py)
- **Big hits answered late after cycle 7**: no tempo Giant preceded any of them. Cycle-7 regressions: 220241_m3 85.1 s (round 13 counter-push Archers at
  78.8 s + Goblin Cage, elixir 1.2 at the hit: 1.7 s vs 0.0 s), 231530_m2 128.1 / 133.6 s (round 8 starvation Giant at 122.1 s and the soaker, not round 13 b),
  220241_m2 96.6 s (Arrows 1 s before). Fix = change 3; the reserve restores big-hit <= 1.5 s 26 -> 27 and median 1.57 -> 1.31 s.
- **Info rule relaxation**: tempo Giant from 25 s at elixir >= 9.8 (and again at >= 8.0) with the giant_not_before_info veto lifted fired **0 times** in 69
  matches (identical sim output): by 25 s the opponent has nearly always deployed twice, so info_ok already holds; the 487 'blocked' ticks of cycle 7 are
  before 25 s or below the elixir bar. Not shipped. Behind-on-crowns (R14 chase) not changed: no time left to build a damage proxy for it (TODO).

### 4. Sim (tools/sim_round7.py --before advise_round14_baseline.py, 69 matches, notes/sim_round14.md; NOT an outcome measurement)
| | plays | spent | time under 4 elixir | wc within 60 s | wc / match | wc + support pairs | counter-push | single-target into swarms (elixir) | big hit <= 1.5 s (median) | reaction median / mean |
|---|---|---|---|---|---|---|---|---|---|---|
| before | 1642 | 5203 | 46.6 % | 40 | 2.10 | 62 | 73 | 117 (335) | 27 / 52 (1.31 s) | 2.31 / 3.48 s |
| after | 1644 | 5198 | 46.5 % | 40 | 2.10 | 55 | 63 | 118 (346) | 27 / 52 (1.31 s) | 2.29 / 3.50 s |
The soak tightening alone: wc 2.06, big hit 26 / 52 (median 1.57 s); with the reserve as above. The replayed enemy never reacts: the soak holds' tower cost
is only visible live. Live scorecard trend (first 5 vs last 5 of the index): broke_pct 51.6 -> 30.5, elx_mean 3.34 -> 4.45 (inflated by the two outage
matches), wins 2 -> 1 of 5.
Full suite: the known unrelated failures only (test_collection x7, test_deploy, test_opponent_round4 x2, test_screens); the cycle-7 counter-push test
adjusted as above.

### 5. For the recorder owner
- 001301_m1 / m2: executor saw 'the recorder is not updating state/latest.json' (117 ticks), 'status occluded, in_match True' (305) and in_match False
  through most of both matches (4 plays in 108 s, 0 plays in 80 s); recorder reloads at 1795756633 / 723 / 909 coincide.
- hp_loss_rate reads 0 during real drops (235921_m1 217.5-218.7 s right tower 831 -> 393 with rate 0; 235921_m3 16-19 s 1890 -> 56 at 261-700).
- Friendly 'survivor' types are still mostly untyped (counter-push said 'our surviving unit').
- units.jsonl still lacks coarse / group fields; king-activation reads still trigger round 9 big hits.


## Cycle 9, 2026-11-27 (clock 00:31-00:50; input: reloads/exec_log/autopilot since the cycle-8 reload, damage proxy over every live Giant play, loss episodes of 233247_m3 - 235921_m3)

Backup before: state/backups/20261127-003514/ (advise.py, cardlogic.py, play.py, sim_round7.py, fightsim.py, these notes).
Frozen baseline: `advise_round15_baseline.py` (= advise.py at the start of this cycle). cardlogic.py / play.py unchanged. advise.py installed once, by
os.replace from a staging copy in the project dir (advise_r15_stage.py: a copy in the scratchpad loads the wrong data dir, ROOT = __file__'s folder).

### 1. Live check of cycle 8: NO DATA
- Executor reload 1795757075 (00:24). Since then 0 matches: exec_log only 'status ok, in_match False'. The farm is **stuck on the result screen** of a
  3-crown loss (last_frame.jpg 'Winner!' banner over our 0 crowns; index ends at 001301_m2): autopilot loops 'Play Again' x3 -> 'play_again_failed' ->
  'OK' x4 -> 'stop' -> restart, every ~70 s since ~00:16 (autopilot_log, recorder owner's area). The Play Again / OK buttons in the frame sit on the
  window's bottom edge next to the taskbar; the taps report screen_px (1415, 1106) / (1616, 1106).
- Last clean scorecard: 1 W 2 L 1 unknown since the round 13 reloads (235921_m2/m3 L, 000954_m1 W, 235921_m1 unknown); 001301_m1/m2 are recorder outages.

### 2. Behind-on-crowns damage proxy (scratch giantdmg.py / behind.py / crownp.py)
- 63 live Giant plays with their lane tower alive (exec_log batch -> match timeline, enemy lane tower hp lost in the 25 s after, 3-row median):
  mean 448 / median 259. Lane-window baseline (25 s windows every 10 s): with a Giant in that lane +-25 s 323 mean (n 265), without 183 (n 652).
- Same-lane troop support within 8 s: mean 588 / median 478 (n 16) vs none 400 / 169 (n 47). R2 Giants (lane opposite the one the opponent keeps
  attacking) 792 / 639 (n 19) vs round 8 starvation Giants 229 / 119 (n 32).
- Damage does NOT depend on the target tower: weaker-tower lane 388, stronger 429, equal 533; by tower hp <= 800: 344, 800-1500: 490, > 1500: 454.
  So the chance that one push TAKES the tower falls with its hp: 2/7 (<= 800), 2/11 (800-1500), 2/45 (> 1500); P(push >= 460 hp) 19/63, >= 1890 1/63.
- 23 recorded 'behind at >= 100 s' phases: our elixir mean 2.3-5.3, time at >= 9.5 elixir ~0 %; the R14 chase Giant (CHASE_BANK 9) fired **0 times**
  in 2187 live plays. 12 phases got a Giant anyway, all from round 8 starvation / R2, lane chosen by the opponent's pressure, e.g. 234919_m1 126.8 s
  (0-1, enemy towers 460 / 1890: Giant at the 1890 tower).
- CHASE_BANK 9 -> 7.5 variant (sim): win-condition plays 145 -> 145, pairs +1, plays +2: starvation fires first; NOT shipped.

### 3. Change (advise.py round15_overlay, last in _r14_advise_tail; tests/test_round15.py 5 tests from the 234919_m1 126.8 s shape, reproduced on the baseline)
Behind on crowns (r5_crowns, any time), both enemy princess towers alive and the weaker <= 0.6 x the stronger (R15_WEAK_RATIO): a win-condition tank
play aimed at the stronger tower's lane (any rule: round 8 starvation, R2, tempo, _advise) moves to the weaker lane's push tile; memory tank/push_lane
follow so support goes with it. Not when: a live enemy building is in the weaker lane, >= 2 fresh enemy units are on our half in it (R15_LANE_CROWD), the
play is placed behind our survivor, or it is a Mega Knight / siege-lock placement.
Sim (notes/sim_round15.md, 69 matches): 4 moves in 4 matches, all behind with the weaker tower at 8 % (230241_m1 134.7 s), 24 % (234919_m1), 41 %, 42 %;
every defence metric identical (plays 1644, time under 4 elixir 46.5 %, big hit 27/52 median 1.31 s, reaction median 2.29 s), wc + support pairs 55 -> 56.
The replayed enemy never reacts: whether the moved Giant takes the tower is a live question (exec_log rule 'round15_weak_tower').
tools/sim_round7.py: new --after (test a staging copy while the bot runs).

### 4. Task 3: where our tower hp went (scratch dmgsrc.py / attrib.py; newest losses 233247_m3, 234249_m1, 234919_m1, 235921_m2, 235921_m3)
- hp lost in the 15 s after each live play category (since 220241): defence 265 mean (14 % >= 600, n 677), Giant 334 (18 %, n 72), fallback 171 (7 %,
  n 56), counter-push 188 (9 %, n 33), cap 76. Whole-tower losses right after a starvation Giant are all before the round 11 fix (220241-224910).
- Newest losses: 4 of 5 lost the first princess tower before 50 s to swarm decks (Goblins / Minion Horde / Minions + Archers / Tombstone) with our
  elixir at 0.2-3.1; 'threat in the X lane but nothing affordable' is the top hold in every episode. 234249_m1 3.5 / 4.5 s: Knight + Archers (6 elixir)
  went at the Tombstone's first skeletons on THEIR half (untyped tracks at y 326-342, age 0.1 s, next to an untyped stationary unit at the river), then
  the left Goblins + Minions push at 6-11 s met 1-3 elixir: -1384 hp. The current advisor (trace) still answers that first untyped track with a Knight
  at 3.1 s, then holds correctly. Not changed this cycle (no time to back a rule with replays); TODO below.
- 235921_m2 90.2 s / 131.6 s: play.py fallback (Musketeer / Mini P.E.K.K.A 'unplayed for 80 / 111 s') went into the LEFT lane (the 60 s deploy
  majority) while the right lane was being attacked: right tower -1369 / -432 in the next 10 s. Overall fallbacks are not a big source (7 %).

Full suite against the staged advisor: 1100 passed, only the known unrelated failures (test_collection x7, test_deploy, test_opponent_round4 x2,
test_screens; test_recorder_speed deselected). pyflakes clean.

### 5. For the recorder owner
- **Farm stuck since ~00:16** on the result screen ('Play Again did nothing', 'tapped result_ok 4 times and the game did not move on', looping).
- Match archive ends at 001301_m2; the two 001301 matches were recorder outages (cycle 8 report).
- Opponent buildings placed AT the river (Tombstone y 300) spawn tracks at y 326-342 that pass THREAT_Y 330 while still on their half; typing the
  Tombstone took 1.1 s (untyped at 3.15 s, typed at 4.29 s).
- Still open: hp_loss_rate 0 during real drops, friendly survivors untyped, units.jsonl coarse/group fields, king-activation reads.


## Cycle 10, 2026-11-27 (clock 00:48-01:10; OFFLINE: farm stalled on a result screen since ~00:20; input: recorded matches only)

Backup before: state/backups/20261127-004813/ (advise.py, cardlogic.py, play.py, sim_round7.py, fightsim.py, these notes).
Frozen baseline: advise_round16_baseline.py (= advise.py at the start of this cycle). cardlogic.py / sim tools unchanged. advise.py and play.py staged as
advise_r16_stage.py / play_r16_stage.py in the project dir, full suite run against them (modules aliased by a scratch runner), then both installed in ONE
batch at 01:01 (copy to *.r16tmp + os.replace). Tests: tests/test_round16.py (6, recorded shapes reproduced on the baseline).

### 1. Task 1: opening waste (round16_overlay, last in _r14_advise_tail, rule 'round16_hold')
- Recorded: 234249_m1 3.15 s Tombstone at (353, 300) untyped for 1.1 s (coarse 'building', speed 0.3 px/s) + first skeleton track at (376, 342) age
  0.13 s; the baseline still plays the Knight at 3.1 s. The same first Knight at an uncrossed untyped track: 233247_m3 9.0 s (y 338), 235921_m3 6.2 s
  (y 315 / 360), 234919_m1 14.1 s (y 342, after 10 s: not covered).
- (a) opening: t < 10 s (R16_OPEN_S), a TROOP answer needs a unit of that lane on the bridge or past it (y >= R16_CROSS_Y = RIVER_Y - 10 = 376; units at
  y 380 are on the bridge, test_advise swarm test). Spells still allowed (Arrows at a fresh Goblins pack is a fair trade).
- (b) building spawns (any time): every unit of the lane group uncrossed and within 75 px of an enemy building on their half -> no answer (troop or
  spell). Building = typed building, or untyped + speed < 1 px/s + (coarse archetype 'building' or age >= 2 s), sticky per track while untyped. The
  coarse read alone is NOT trusted: 234249_m1 track 6 (a walking Goblins pack, 2-46 px/s) read 'building' at 7.65-8.25 s.
- Trace 234249_m1 after: holds at 3.1 / 4.0 s (spawns), the tower handles the skeletons, Arrows at 7.1 s on the Goblins pack, and the Goblins + Minions
  push at 10 s meets **8.0 elixir** (Knight, then Archers) instead of ~4.

### 2. Task 2: what drained the elixir before the early swarm tower losses (live events.jsonl + sim trace, scratch drain.py)
- 234919_m1 (left tower 1601 -> 238 at 30-44 s, elixir 2.1-3.1): Knight 14.3 s at an uncrossed untyped track, Archers 15.3, Musketeer 21.4 into 5 Goblins,
  Arrows 24.6 vs Minion Horde + Musketeer. 235921_m2 (left tower fell 73.5 s): Arrows 9.7 + Knight 11.0 + Cage 13.2 (7.1 -> 1.2) vs Giant + Goblins, then
  0.2-2.1 elixir at 60-72 s after the 53.8 s tempo Giant. 235921_m3 (tower fell at 19 s with **6.1 elixir**: the cycle-8 soak holds, already fixed).
  234249_m1: the 6-elixir opening above.
- So the drains are (i) the first-unit Knight at an uncrossed track (rule a) and (ii) single-target cards INTO the swarm itself (round 13's job).
- (c) swarm reserve, shipped narrow: t < 60 s, the opponent has shown a swarm card (R16_SWARM_SHOWN in r5 types), its first swarm push (_r13_swarm past
  the river) has not come, a splash card is in hand and not planned: a non-urgent single-target troop answer to a NON-swarm group (lane tower >= 70 %,
  < 80 hp/s, nothing at y >= 435) that would leave less than the splash cost is held. Fires 38-39 ticks in 69 matches (R1 reserve 3 already covers most).
- Sim proxy, elixir when >= 3 enemy units first stand in one lane of our half before 60 s (56 matches): baseline mean 3.58 (27 under 3), rules (b)+(c)
  only 3.74, all of round 16 3.91 (26 under 3).

### 3. Task 3: play.py fallback lane (_fallback_lane)
235921_m2 90.2 s: our left tower was ALREADY DESTROYED, Archers crossing right (y 390-395), the 60 s deploy majority left -> Musketeer went left; 131.6 s
the same with a unit at x 282 (just left of the centre line). New order: the only lane whose princess tower still stands; else the lane of the deepest live
enemy past THREAT_Y (not stale / ghost / building); else deploy majority, last deploy, right (unchanged).

### 4. Sim (tools/sim_round7.py --before advise_round16_baseline.py --after advise_r16_stage.py, 69 matches, notes/sim_round16.md; NOT an outcome measure)
| | plays | spent | under 4 elixir | early cap plays | wc plays | wc <= 60 s | pairs | counter-push | single-target into swarms | big hit <= 1.5 s (median) | reaction median |
|---|---|---|---|---|---|---|---|---|---|---|---|
| before | 1644 | 5197 | 46.5 % | 33 | 145 | 40 | 56 | 63 | 118 (346) | 27 / 52 (1.31 s) | 2.29 s |
| after | 1641 | 5189 | 45.6 % | 24 | 139 | 38 | 55 | 75 | 115 (332) | 25 / 52 (1.65 s) | 2.35 s |
The big-hit and wc losses look like replay cascades, not round 16 holds: per match, 10 matches change big-hit times BOTH ways (224313_m1 38 -> 8 s,
235921_m1 11.0 -> 1.4 s; 234919_m2 0.25 -> 24.7 s). 234919_m2 traced: by 78 s the simulated hand differs (no Skeletons), and the round 8 starvation Giant
goes at 82.9 s one tick after 'threat in the left lane but nothing affordable', leaving 2.4 elixir for the 83.5 s hit (an existing round 8 weakness, TODO).
Variant runs (pre-bridge-margin version): full 26 / 1.47 s, without (a) 27 / 1.31 s, without (c) 25 / 1.65 s; the numbers move by one or two episodes
between nearly identical versions. The replayed enemy never reacts, so the saved opening elixir cannot show here: LIVE CHECK needed (exec_log
'round16_hold'). If live big hits get worse, the first lever is R16_OPEN_S = 0 (rule a off).
Full suite against the staged files: 1092 passed, only the known unrelated failures (test_collection x7, test_deploy, test_opponent_round4 x2,
test_screens; test_recorder_speed deselected). pyflakes clean.

### 5. For the recorder owner
- Coarse archetype is unstable per track: Tombstone track 1 'building' at 3.15 s, 'ranged_unit' at 3.42-4.02 s; a walking Goblins pack 'building' at
  7.65-8.25 s (234249_m1). Speed (vx / vy) is the reliable building cue, but vx / vy is missing on a track's first read.
- Tracks first seen on THEIR half at y 315-360, age 0.1-0.5 s (spawns, bridge deploys), are published past THREAT_Y 330; typing takes ~1 s (Tombstone
  born 2.9 s, typed 4.29 s).
- Farm stalled since ~00:20 on the result screen (no new matches this cycle). Still open: hp_loss_rate 0 during real drops, friendly survivors untyped,
  king-activation reads trigger round 9 big hits.

### TODO (next cycle)
- LIVE CHECK rounds 14-16: 'round16_hold' reasons (opening / spawns / swarm reserve), our elixir + tower hp when the first swarm push crosses, fallback lanes.
- Round 8 starvation Giant one tick after a threat hold leaves < 3 elixir (sim 234919_m2 82.9 s): require no enemy on our half for it.
- Single-target cards INTO swarms remain the main early drain (234919_m1 Musketeer into 5 Goblins at 4.8 elixir): the deck has one splash (Arrows).

## 2026-11-27 spell targeting audit (Arrows / Fireball / Zap / Log / Rocket ...; offline, NOT verified live)
Backup: state/backups/20261127-121359/ (advise.py, cardlogic.py, tools/aim_replay.py, tests/test_aim.py, tests/test_cardlogic.py, tests/test_advise.py,
tests/test_advise_round5.py, notes/improvement_log.md). New: tools/audit_spells.py (live / moments / sim modes), tests/test_spell_targeting.py (16 tests).

Root causes found (each checked on the logs):
1. Units are logged at their LEVEL BADGE, which the game draws above the unit. Measured on our own deploys (exec_log drop point vs the first badge
   of the new friendly track, 1.4 s later): Spear Goblins ~8 px, Archers ~19, Musketeer ~26, Mini P.E.K.K.A ~39, Knight ~42, Giant ~43 above the drop
   point (a few px of that is walking). Spells were aimed at badges, i.e. 0.5-2 tiles short of the units toward the enemy side ("slightly off, not
   on top"). Live Arrows: the unit centroid at impact was 9.5 px (median) BELOW the aim on ground positions. Fix: advise.BODY_DY / body_dy /
   predict_ground (spell aim only; troop placement and thresholds still use badges).
2. Arrows radius 4.0 in advise.SPELLS; the game (data, Mar 2025 nerf) is 3.5: the planner counted units 3.5-3.6 tiles out as covered. Now the
   data radius (spell_radius_t).
3. Flight time was a constant (Fireball 0.9 s, Rocket 2.0 s). Projectile spells fly from our king tower: Fireball 10 tiles/s = 0.5 s at our tower,
   1.4 s at the bridge; Rocket 5.83 tiles/s = ~4 s at their tower (micro_rules.json). Now spell_travel_s (advise + cardlogic), aim solved twice.
4. Enemy tower aim ENEMY_TOWER_XY (180,195)/(432,195) was by eye on the HP-bar plate: 0.5 / 0.9 tiles right and 1.1 tiles above the towers, not
   mirror-symmetric. Now the tiles.TOWERS footprint centres (169.3, 214.5) / (412.2, 214.5); aim_tower_spell also moves the circle toward enemy
   units beside the tower while the tower centre stays inside radius - margin.
5. Tower-finish override fired on a 1.5 x margin and as a "chip" under 12 % bar: non-lethal casts ahead of every defence. Now lethal only
   (damage >= printed hp; bar x towers_max when only the bar is read; doubted digits (towers_conf < 0.5) fall back to the bar; rubble skipped).
   Rule 1b uses printed hp / towers_max (enemy towers were 1890 and 2616 hp in recent runs, not the assumed 1750).
6. Swarms straddling the centre line were split by lane_of: spell_pool adds the other lane's units within one spell diameter.
7. The Log / Barbarian Barrel were planned as 1.95 / 1.3-tile CIRCLES; now a rolling band (cardlogic._plan_line: half width, roll 10.1 / 4.5 tiles,
   dropped just behind the deepest unit). Tornado / Poison / Earthquake keep circles (TRAVEL_S deploy delays).
Checked, no bug: play.py maps to_ref through Layout.ref_to_screen, the exact inverse of the recorder's rectify (no constant offset); the drag
releases exactly on the target; to_ref rounding <= 0.5 px. Historical: 6 live Fireballs "placed toward the middle" as a troop answer (Nov 26 morning)
are already excluded by the 'c not in SPELLS' guard.

Numbers (tools/audit_spells.py; truth = ground positions on the logged tracks at release + flight, data radius, no collision radius):
- live, every logged spell (331): 785 units hit (2.37 / cast), 779.9 elixir value, 37 tower hits, 55 misses (17 %); 25 of them were rubble casts
  (fixed in round 9); 15 casts had no enemy alive anywhere at impact (ghosts).
- moments (the 306 live cast moments minus rubble, re-aimed with identical inputs): before 701 units (2.29), value 688.9, misses 53 (17 %) ->
  after 797 units (2.60, +14 %), value 780.3 (+13 %), misses 44 (14 %). Defence 692 -> 784 units; tower casts: tower hit 22/22 both, units beside
  the tower 9 -> 13 (value 8.3 -> 16.0). On raw badge positions after still wins (775 -> 799 units). Decision lag 0.25 / 0.6 s: +12 % / +15 %.
  Reconstruction check: the before re-aim lands 16 px (median) from the real live drag (replay velocities are the recorder's, not MotionTracker's).
- sim (full replays, 73 matches): 206 -> 204 spell casts, units hit 669 -> 698, value 611.4 -> 650.9, misses 10 -> 7. sim_round7 metrics unchanged
  (plays 1719 -> 1717, big hits within 1.5 s 27 -> 27, reaction median 2.29 -> 2.32 s).
- aim_replay (now scored on ground positions): Arrows units covered 85.5 % unaimed -> 91.9 % aimed; Fireball 68.4 % -> 79.3 %.
Tests: the old aim tests moved to ground positions / flight model on purpose (test_aim x2, test_advise x2, test_cardlogic battery: spell to_ref
excluded, test_advise_round5 low-bar chip -> lethal-only).

For the recorder owner: (a) units.x/y are BADGE centres; a ground position (or a per-unit body offset) in the state would let every consumer use
it. (b) 20261127-112603_m1: enemy_right flagged towers_src 'destroyed' (hp 0, bar None) from 108.2 to 112.4 s, then read 696 hp again; towers_max
was {} in those rows while the tower read 2616 hp.
UNVERIFIED LIVE: the BODY_DY table (small units and air units by eye; air units' ground point under the sprite is a guess), the Log / Barrel roll
lengths, and whether lethal-only finishing loses any tower the old margin would have taken.


## Triple Draft: pro drafting + play-everything + pick-flow robustness, 2026-11-27 (draft agent)

Backups: state/backups/20261127-122200/. Frozen advisor baseline for the next cycle: `advise_draft_baseline.py` (advise.py
as it was live right before this landing, incl. the spell-targeting agent's changes). Nothing here was run in a live draft.

**Root problems (from state/draft_log.jsonl, 3 draft matches 203539_m1 / 210146_m1 / 112603_m1, exec_log):**
1. The drafted deck never reached the advisor or the executor. play.py named unnamed slots from the LADDER deck (state/deck_applied.json); the
   hand reader called draft cards 'Skeleton Army' / 'Goblin Barrel' (203539_m1, neither drafted) or left them unnamed (draws with card null).
2. The match the user saw (203539_m1, picks 1/3/5/7 good, 4 picks blind): 3 plays in 35 s; the executor logged 'no state' for 22 s (recorder
   outage, recorder owner) and the rest of the hand was unnamed. In the replays of all three draft matches EVERY leaked elixir is in the round 8
   opening hold (holds at the cap until 20 s if nothing crosses): 10.1 elixir leaked over the 3 matches with the true decks.
3. Lightning / Goblin Giant sat in hand all of 210146_m1 (dead-slot rule needs cost + 3: 9 elixir).
4. Scorer gaps: a second win condition cost nothing before pick 5 (123 of 200 synthetic drafts ended with 2+), Golem / Lava Hound counted as air
   defence (dataset 'air' flag on buildings-only units), unplayable cards and tower troops (user list) were draftable, no measured bot outcome.
5. Pick flow: the drop-row fallback could still accept a screen without the 'Choose Your Card' title; an all-unnamed offer was tapped at once;
   after 8 picks the runner waited up to 10 min; a lost 8th tap was never retried.
6. sim_round7 note: a --before copy placed in tools/ loads data from tools/ (ROOT = its folder) and gives a wrong baseline; keep baselines in ROOT.

**Changes**
- data/draft_principles.json (new): 12 pro principles with sources (lootbar 2026-11, trophycoach, Ryley/Ian77, royaletracker CMD, own logs, user)
  and reasoning; needs checklist (hard: win condition, 2 air, a spell, tank answer; soft: small AND big spell, splash, 3rd air); second-win-condition
  penalty; denial weights; unplayable list (+ manifest playable:false); Little Prince 3; elixir fill 3.7.
- clash_recorder/draft.py: load_principles, unmet_needs, deny_value, deny_weight_for; info() (unplayable -> excluded, cost fix, buildings-only
  units are not air); _score: second_wc from pick 1 (cheap chip secondary x0.4), hard/soft needs, bot_outcome, deny (weight from split evidence:
  0.4 split / 0.15 unknown / 0 measured independent); choose_pick(split=, deny_weight=); deck_summary unmet_needs.
- tools/bot_card_stats.py (new) -> data/bot_card_outcomes.json: per card plays, hand time, plays/min in hand, shrunk win rate, draft adjustment
  (Goblin Cage -0.74, Giant -0.48, Minions -0.47, Archers +0.50; draft cards ~0, one match each).
- clash_recorder/draftflow.py: REQUIRE_REAL_SCREEN (only the verified title + 3 drops screen is tapped), BLIND_WAIT_S 3 s re-read before the cost
  fallback, COMPLETE_GRACE_S 90 s clean finish, 8th-pick retry, split_evidence (do passed cards show up in the opponent's later rows?),
  write_draft_deck -> state/draft_deck.json (atomic). tools/draft_mode.py passes the deck path. Gem rule unchanged (no taps outside the 3 cards).
- advise.py (draft block above advise(); no spell-targeting code touched): load_draft_deck (file binds to ONE match first seen <= 480 s after the
  draft), draft_inputs (names outside the deck dropped / resolved by read cost; unnamed slots named when one drafted card fits; deck to DeckModel and
  the cycle tracker; 3 confident foreign names = not the draft match), draft_overlay (draft matches only, DRAFT_NET_ALL_MATCHES False): opening at the
  real cap (9.6) -> cheapest troop behind the princess tower; later holds at the cap (9.0 in double elixir) -> heavy tank in the back, else cheapest
  troop, else a defensive building at the centre tile, else an unnamed card with a safe cost; a spell stuck 90 s is cycled via cardlogic.dead_slot_play
  at cost + 2. The cap rule never casts a spell.
- play.py _name_unnamed: the drafted deck first, the ladder deck only without one.
- tests/test_draft_pro.py (22 tests); tests/test_draftflow.py synthetic runners pass require_real=False.

**Numbers**
- Picks, logged offers (4 drafts, 20 named rounds): same picks as before except the known round-7 change (Goblin Giant -> Graveyard); the only fully
  named draft (11:25) keeps all 8 picks, checklist 8/8, avg 3.38. Synthetic 200 drafts (random offers, so forced wc rounds count too): single win
  condition 77 -> 100, big spell 108 -> 111, small spell 175 -> 176, tank answer 193 -> 194, splash 194 -> 196, avg in 3.0-3.8 140 -> 149, mean avg
  3.65 -> 3.59; bot playability 1.15 -> 1.12.
- Draft-match replays (sim_round7 loop, scratch drafteval; 3 matches, true drafted decks; before = live advise.py, after = this landing):
  named hand: leaked elixir 10.1 -> 1.9, sim ticks at >= 9.3 elixir without a play 105 -> 28, unplayed deck cards 4 -> 3 (Lightning now cycled);
  draft cards unnamed with a read cost: leak 11.1 -> 0.0, holds 109 -> 4, plays 69 -> 75, unplayed 5 -> 5 (two 6-cost cards stay ambiguous);
  unnamed without a read cost: leak 11.1 -> 10.1 only (no safe play while a spell may be in the slot).
- sim_round7, 71 archived (mostly ladder) matches: identical before/after (the net is draft-only). With DRAFT_NET_ALL_MATCHES True: plays
  1698 -> 1754, reaction median 2.27 -> 2.20 s, win-condition plays 143 -> 172, wc+support pairs 59 -> 76, but big hits answered within 1.5 s
  26 -> 25 (median 1.77 -> 2.00 s): left off until a live check.

**Needs a live draft:** the 3 s blind wait vs the pick timer; split evidence on a real draft (expect False); state/draft_deck.json binding to the
draft match (and rejection in the next ladder match); back plays' landing tiles; hand cost digits for draft cards (the unnamed-without-cost case
still leaks). For the recorder owner: 203539_m1 'no state' for 22 s mid-match; draft cards read as legacy names.


## Round 17, 2026-11-27 (12:43-13:40; OFFLINE: loss analysis of overnight run 220241-001301 + today 002159-120013; tools/sim_round17.py)

Backup: state/backups/20261127-124324/ (advise.py, cardlogic.py, play.py, sim_round7.py, improvement_log.md, tests/test_cardlogic.py,
tests/test_round10.py, tests/test_round7_unnamed.py). Frozen baseline: advise_round17_baseline.py (= live advise.py incl. today's spell + draft work).
advise.py installed once at 13:31 (stage copy -> advise.py.r17tmp -> os.replace). cardlogic.py / play.py unchanged. Spell targeting (predict_ground,
aim_tower_spell, lethal-only finish, spell_radius_t, spell_travel_s) and draft code (load_draft_deck, draft_inputs, draft_overlay) untouched.

### 1. Where the tower HP went (scratch episodes.py / holdcost.py; tower series cleaned of the recorder's phantom 'destroyed' latch)
Loss / unknown matches, 129 episodes >= 250 hp: defended on time but still lost 86 k (61 eps), late defence with elixir available 31 k (21), late
and broke 17 k (14), broke at the crossing 15 k (10), outage 5 k (5). Live holds weighted by the lane hp lost in the next 4 s: 'nothing affordable'
at < 4 elixir 149 k, waiting on an answer 101 k, 'let the tower tank' 76 k (138 holds followed by >= 200 hp), 'no threat' 56 k (perception),
'nothing affordable' at >= 4 elixir 54 k (602 holds), R1 reserve 19 k, R13 cost cap 10 k.
Root causes (advisor unless marked):
1. Swarm cards valued per badge: the recorder shows ~1 badge per swarm card (Skeleton Army median 1 track of 15, Minion Horde 1 of 6, Minions 1 of 3)
   and group_value used cost / units, so a Skeleton Army was 0.2 elixir: let-the-tower-tank, R13 cost cap ~1 elixir, Arrows value check failed.
   113245_m2 36-41.5 s right tower 1890 -> 0 vs 2 x Minion Horde + Minions + Goblins (6 let-tower holds); 220241_m5 15-24 s right 1890 -> 0 vs
   Skeleton Army + Goblins + Mini P.E.K.K.A ('worth 2.3', 6 let-tower + 6 R1 holds); 220241_m1 37.3 s right -2009 (8 let-tower holds).
2. cardlogic gate: the flat -0.35 x cost term made every 3+ elixir card without data bonuses 'not sensible' vs an untyped unit. 120013_m1 (draft)
   25-36 s 'nothing affordable' at 8-9 elixir with Witch / Night Witch / Guards; right tower 3052 -> 0 at 36-41 s; in the replay the cap rule then
   sent the Hog Rider as a 'generic defence' (buildings-only troops were allowed in the generic pool).
3. Patience holds while the tower was being hit (R1 reserve, R13 cost cap, let-tower): 220241_m5 18 s, 224313_m1 79 s (-1439), 235921_m3 12-16 s.
4. Win condition into an incoming push: 8 episodes, 14.6 k hp, e.g. 234919_m1 75.1 s starvation Giant, push crossed 75.6 s, king -4806 at 2.1
   elixir; 220241_m2 77.6 s (-1729); 234919_m3 13.1 s (-1654); 220241_m5 11.7 s cap Giant left while Mini P.E.K.K.A + Goblins came right.
5. Piecemeal single-target cards into swarms while broke (232030_m4 10-17 s Arrows + Knight + Archers + Skeletons vs Goblins, left -1677;
   235921_m3 7.5-21 s left 1890 -> 0). Partly addressed by 1 (Arrows now pass on swarm cards); not otherwise changed.
6. Perception (recorder): phantom 'destroyed' own tower, outages, untyped enemies, late match start. Executor: minor (section 5).

### 2. Changes (advise.py; each lever False restores round 16)
- R17_VALUE_FIX: visible_share_fix / card_unit_count: each typed card in a group counts ceil(tracks / units per card) x cost, spread over its
  tracks; used by group_value and plan_spell's stakes (geometry unchanged). is_swarm_type: swarm by the data (3+ units) for the Arrows rule and
  swarm_like, not only the 3 legacy names.
- R17_SENSIBLE: cl_sensible(c) = score + 0.35 x cost >= MIN_DEFENDER_SCORE at all 4 cardlogic gates (ranking unchanged; OVERPAY_MAX and R13 still cap).
- R17_FIRE: under_fire(lane) (r8 1.5 s rate or recorder hp_loss_rate >= 80 hp/s, enemy of that lane past the river) lifts let-the-tower-tank, the R13
  cost-cap hold, the R1 reserve hold, and the answer wait when the earlier answer (>= 1 s old) cost < half the group's value.
- R17_WC_GUARD: round 8 starvation / heavy-wc guard counts attackers from ARROW_Y (their bridge), not THREAT_Y.
- Buildings-only troops (Hog Rider, Balloon, Ram ...) never used by the generic net or round 9.
- _r17_phantom_towers (in round9_inputs): our tower flagged 'destroyed' while towers_raw digits are positive is restored from the digits.
- Tried and dropped: round 9 firing on any seen moderate loss (>= 80 hp/s) and a generic-net named-troop extension for legacy hands
  (fair big-hit answers 45 -> 41 / 36, broke % up); a 'lite' value fix (spells + let-tower only) was no better than the full one.

### 3. Sim (tools/sim_round17.py --before advise_round17_baseline.py, 73 matches; notes/sim_round17.md, sim_round7 table notes/sim_round17_r7.md)
| | plays | big hits <= 1.5 s (median) | answered -2..+1.5 s / -4..+1.5 s | reaction median | broke % | cap time % | cap plays | wc / match | HP-weighted hold while affordable | single-target into swarms |
|---|---|---|---|---|---|---|---|---|---|---|
| before | 1717 | 27 / 59 (1.99 s) | 45 / 52 | 2.32 s | 31.6 | 4.4 | 229 | 2.01 | 259.7 k (479) | 121 (354 elixir) |
| after | 1717 | 24 / 59 (2.81 s) | 40 / 51 | 2.32 s | 33.4 | 4.3 | 247 | 1.92 | 223.0 k (433) | 106 (306 elixir) |
Hold reasons after: let-the-tower-tank 43 -> 9 ticks, R13 cost cap 6 -> 0, 'nothing affordable' 123 k -> 102 k hp. Spells (audit_spells sim):
204 -> 220 casts, units hit 698 -> 755; moments re-aim 797 -> 800 units (aim not degraded).
Justification for the worse big-hit numbers: of the 6 episodes lost, 4 were answered EARLIER (0.8-2.5 s before the window: 120013_m1 Ice Wizard
36.5 vs 37.3 s, 000954_m1 Archers 17.5 s, 001301_m1 support at 67.7 s); with a -4 s window it is 52 -> 51. Null perturbations (DEFENSE_WAIT_S 2.4,
TOWER_TANK_PATIENCE_S 3.8) leave 45 / 52 unchanged, so the extra earlier spending is real in the replay, but the replayed enemy never dies, so the
defence it buys cannot show. Broke +1.8 pts and wc/match -0.09 are the cost of answering groups the baseline left to the tower. LIVE CHECK.
Tests: tests/test_round17.py (10). Adjusted on purpose: test_cardlogic round-5 battery (states whose lane value changed are skipped),
test_round10 cap spread (Arrows on the Minion Horde accepted), test_round7_unnamed (cardlogic's Mother Witch accepted).

### 4. Live verification needed
exec_log reasons: fewer 'let the tower tank' / 'nothing affordable' at >= 4 elixir; Arrows on Skeleton Army / Minion Horde badges; draft matches
defend with mid-cost cards; no Hog Rider as a defender; elixir at the first swarm push. First levers if big hits get worse: R17_VALUE_FIX, R17_FIRE.

### 5. For the recorder / executor owners
- Phantom 'destroyed' own tower while raw digits read full hp (our unit covering the plate; the flag latches): 220241_m13 left 103-116 s, 220241_m5
  left 148-178 s, 224313_m2 left 124-166 s, 230241_m1 right 81-149 s, 234249_m1 right 162-180 s, 224910_m1 right 72-175 s, 220241_m10 left 86-172 s,
  220241_m2 right 82-173 s, 220241_m8 left 120-165 s. scorecard our_lost counts these as lost hp.
- Late match start: 115906_m1 and 120013_m1 begin at 10.0 / 8.05 elixir at t 0 (match detected ~10+ s late); 115906_m1 lost 2 towers in 24 s.
- Enemy typing in today's draft matches 15-17 % (112603_m1, 115906_m1, 120013_m1).
- 'no threat' holds while a tower lost >= 300 hp in 4 s: 36 cases, 18 k hp (220241_m11 13.2 s right -944, 235921_m1 73.0 s right -860,
  231219_m1 71.9 s right -860, 231530_m1 23.4 s left -788): attackers at our tower not detected.
- Outages: 001301_m2 'hand or elixir unknown' all match (5 episodes, 5 k hp); 001301_m1 occluded / not updating.
- Executor: 002159_m1 'status occluded' x11 and focus_failed at 140.9 / 148.8 / 151.5 s (during the king's -2625); 224313_m2 'state is old' x21,
  unconfirmed + gave_up Knight 147-151 s; 120013_m1 state_age p90 279 ms, Zap unconfirmed 7.1 s; gave_up drags in 224910_m1 175 s,
  233247_m1 170.7 s, 112603_m2 177 s.


## Round 18, 2026-11-27 (15:15-16:10; user review of the live round-17 matches 20261127-150658 m1-m3; tools/sim_round18.py)

Backup: state/backups/20261127-154836/ (advise.py, play.py, notes/improvement_log.md, tests/test_advise.py, test_advise_round4.py, test_advise_rules.py,
test_advise_round5.py, test_round8.py, test_cardlogic.py). Frozen baseline: advise_round18_baseline.py. advise.py and play.py landed once (stage copy ->
*.r18tmp -> os.replace). Spell aim math (predict_ground, aim_tower_spell, spell_radius_t, spell_travel_s) untouched. Levers: R18_TRADE, R18_KITE,
R18_ARROWS, R18_SUPPORT (each False restores round 17 for that part).

### Root causes (evidence)
1. Musketeer into Mini P.E.K.K.A: m1 35.9 s 'R5 known opponent deck: Musketeer is the planned answer' (DECK_PREFS['Mini P.E.K.K.A'] ends in Musketeer;
   replayed hand Musketeer / Goblin Cage / Giant / Mini P.E.K.K.A). A level-4 enemy Mini P.E.K.K.A hits for 374 = a level-4 Musketeer's hp; the right tower
   was at 163 hp, so no tower help either. No answer path checked whether the defender survives (fastest_killer ignores the defender dying).
2. Kites: one fixed tile (KITE_Y / placements def_skel_middle_*). Live audit (exec_log kites x archived tracks, attacker walked to the tower it attacks):
   19 of 27 kites (70 %) were 'late' (the tower was the nearer target before the decoy was in sight), median margin 0.23 tiles.
3. Arrows: (a) the swarm gate counted badges (clump >= 3, 3 killed) but a swarm card shows ~1 badge, so a lone Minion Horde / Skeleton Army never
   qualified; (b) the R1 reserve blocked a winning spell until the swarm was at the tower; (c) a pending troop answer blocked it.
   (d) EXECUTOR: state/deck_applied.json still lists Spear Goblins (today's deck has Knight), so play.py _name_unnamed called every lone unnamed slot
   'Spear Goblins'; m2 135.8 s that slot was the Arrows (cycle: drawn after the 133.5 s Cage play, 4 plays after the 116.0 s Arrows) and it was dragged
   behind our left tower as a troop. Same mislabel at m1 119.4 / 151.5 s and m2 99.0 s (there it was the Archers).
4. Defence overall: the three above plus the R9 blind order sending Skeletons / Knight at a Minion Horde.
5. Giant support: _advise returns at the first threat in EITHER lane (hold / answer) before rule 1e; 1e needs a detected friendly unit near the river
   (friendly badges are sparse) and 3 s, and cancels 6 s after the crossing; 1c / 1d cheap pressure in the OTHER lane run before 1e; round 13's
   counter-push skips the tank lane. m2 45.4 s Giant left -> support 52.5 / 56.6 s; m1 102.2 s and m2 93.2 s nothing; m3 21.2 s Giant right, next play
   Musketeer left (defence).

### Changes
- advise.py trade_eval (duel from cardstats at the levels in play; enemy level clamped into the card's table, e.g. epics from 6; drop distance, deploy
  time, load time, single target vs splash, tower fire once the fight is on) and r18_trade_pick in handle_lane after R13: a pick that dies having destroyed
  < 75 % of its cost (buildings < 50 %) is replaced by the best trade in hand under the R13 cap; a ranged card with no partner goes behind the tower
  (shield_xy). r18_engaged = the unit the card will fight. R9 blind order only with cards that can hit the typed units there.
- kite_point / kite_judge: decoy and building-pull tiles from the attacker's predicted ground position (badge + body offset, recorder velocity x
  (drag + landing)), its sight / range, the towers still standing (centre pull, or toward the other princess tower); None = too late (a damage card goes
  in front). Used by the kite stage, melee answers to one troop-targeting attacker, the R7 Cage and the Giant / Hog Cage (4-3 tile kept while it still
  pulls; lock judged on the predicted position).
- Arrows: plan_spell returns eff_killed (units per card, swarm_eff); the per-card gate ADDS casts that do not lose more than 0.5 elixir (the round-17
  badge gate still passes alone); a winning swarm spell skips the R1 reserve and a pending troop answer. Echo guard unchanged.
- round18_overlay (after round 16): support behind our win condition in its lane 0.8-6 s after it was played (ranged first; a second card if 2 elixir
  stays), optional plays in the other lane dropped while the push is on (defence there kept; no support while that tower is under fire), a small spell on
  the units meeting it (value >= cost - 0.5) within 14 s.
- play.py _name_unnamed: no guess when a hand name this match is not in the deck file (stale file), nor when the slot's read cost differs from the guess.

### Sim (tools/sim_round18.py --before advise_round18_baseline.py, 75 matches; notes/sim_round18.md with per-event lists)
| | big hits <= 1.5 s (median) | answered -2..+1.5 / -4..+1.5 | reaction median | broke % | HP-weighted hold / broke |
|---|---|---|---|---|---|
| before | 26 / 62 (2.61 s) | 43 / 54 | 2.29 s | 33.9 | 228 k / 375 k |
| after | 26 / 62 (2.14 s) | 44 / 52 | 2.48 s | 41.8 | 245 k / 356 k |

| | bad-trade defences (judged) / elixir | kites late / median margin | Arrows swarm episodes early / let through (of) | Arrows casts | wc support <= 6 s / median delay / other-lane play |
|---|---|---|---|---|---|
| before | 31 (547) / 72 | 35 of 45 (78 %) / 0.33 t | 157 / 283 (440) | 206 | 29 of 143 / 3.3 s / 48 |
| after | 28 (516) / 64 | 10 of 42 (24 %) / 1.45 t | 212 / 144 (356) | 264 | 122 of 143 / 1.4 s / 35 |
Lever split (same run): broke % +3.8 pts from the support, +3.3 from the Arrows. Justification: big hits within 1.5 s unchanged and their median
0.5 s faster, the fair window one better; the extra spending is what the user asked for (support behind the Giant, Arrows before the tower), and the total
HP-weighted mistakes are flat (603 k -> 601 k: broke-bucket -19 k, hold +17 k). Reaction median +0.19 s comes from the bar being lower when the next push
crosses. The replayed enemy never dies, so the value of a support card or an early Arrows cannot show as saved tower hp. The bad-trade judge uses the
candidate's own model (both versions judged by it): a decision measure, not proof of the model.
Tests: tests/test_round18.py (15). Updated on purpose: test_advise (support timing, kite tiles judged by kite_judge, Bomber -> Knight), test_advise_round4 /
test_advise_rules (Cage 4-3 at the bridge; from y 420 it is late), test_advise_round5 (Arrows below the reserve on a swarm), test_round8 (kite wording),
test_cardlogic battery (round 18 decisions exempt).

### Watch live
exec_log rules r18_kite / r18_front / r18_shield / r18_support / r18_push_spell and 'round 18 trade'; no Musketeer / Archers into a lone Mini P.E.K.K.A,
P.E.K.K.A, Prince or Valkyrie unless 'behind the tower'; Arrows on lone Minion Horde / Skeleton Army badges at the bridge; a card behind every Giant within
~2 s; executor 'stale_deck_guards' > 0 and no 'Spear Goblins' plays with today's deck (update state/deck_applied.json). First levers if defence suffers:
R18_SUPPORT (broke %), then R18_ARROWS.
UNVERIFIED LIVE: the duel model (no lateral geometry, shields, death spawns), sight 5.5 / 7.0, the tower dps assumption (91), the 0.3 s landing time.

## Planner (search-based engine), 2026-11-27 15:00-16:10 (separate agent from round 18; advise.py / cardlogic.py not edited)
New: planner.py, engine_hook.py, crsim/ (arena.py simulator, cards.py, fromstate.py, synth.py), tools/validate_arena.py, tools/selfplay.py,
tools/planner_logged.py, tests/test_arena.py (11), tests/test_planner.py (9), tests/test_engine_hook.py (4). Design and all numbers:
notes/planner_design.md (also notes/arena_validation.md, notes/selfplay_planner.md, notes/planner_logged.md).
- Arena vs logged pushes (727 windows, our towers): MAE 244 hp vs 266 for 'zero', r 0.61; big pushes over-predicted ~1.6x.
- Self-play 400 matches: planner 78 % wins vs advise 58 % (bot 92/85, swarm 35/2, beatdown 92/78, hog 100/88, bait 72/40); same simulator
  plans and judges, so this overstates the live edge.
- Logged states: agrees with advise 52 %; plays where advise held in most flagged blunder states. Latency p50 10.8 ms, p99 31.6 ms.
Landed 16:02 (backup state/backups/20261127-160212/: play.py, config.json): play.py imports engine_hook (3 lines), config.json
"engine": "shadow" (advise plays; planner logged to state/planner_shadow.jsonl at <= 4 Hz after the drags). "advise" restores the old path;
"planner" lets it play. Not verified live yet.
Before "planner" live: (1) a session of shadow logs reviewed (agreement, ms on the live PC, perception counters), (2) a few friendly / bot
matches with "planner" watched, (3) swarm decks (35 % in self-play) and the p99 latency.


## Perception round, 2026-11-27 (recorder agent, 15:20-16:40; OFFLINE: saved frames + archived matches; recorder not running during the work)

Backup: state/backups/20261127-162029-perception/ (notes/improvement_log.md, clash_recorder/recorder.py, towers.py, analyze.py, opponent.py, handart.py, fastident.py, units.py,
unit_types.py, track_typing.py, tests/test_towers_revive.py, tests/test_opponent_round4.py). New: clash_recorder/draftctx.py,
tests/test_perception_1127.py (20 tests). All recorder files landed in ONE batch (stage copy -> *.perctmp -> os.replace). advise.py, cardlogic.py,
planner.py, sim/ untouched. Only fields were added to latest.json / fast.json / timeline / units.jsonl; nothing renamed or removed.
Measurement scripts (scratch, not in the repo): tower_replay.py (TowerTracker over every archived towers_raw), opp_replay.py (OpponentModel over every
archived units.jsonl at the live 4 Hz feed), typing_eval.py (saved unit crops linked to their tracks), unseen.py, bench_loop.py (recorder.run threaded
on 40 saved battle frames with a fake 60 Hz capture, real file writes).

### Faults, causes, fixes, numbers
1. Phantom 'destroyed' towers. Cause: a princess bar missing for hold_s (1.5 s) was called destroyed whatever HP the tower had; troops standing on the
   plate hide it. The cycle-1 revive could not undo 234249_m1 (believed 1813 from a held misread, honest 1890 > 1813 x 1.03) and never ran without
   a learned maximum (112603_m1). Fix (towers.py): destroyed needs evidence scaled to what the tower had: <= 30 % of max -> hold_s as before; above
   -> as long as its own loss rate over the last 4 s needs to empty it (>= hold_s, <= HIDDEN_MAX_S 6 s); meanwhile `towers_hidden` {tower: s}.
   Revive: consecutive confident reads (REVIVE_N 4; 8 over >= 0.5 s when it was destroyed from low), pre-gap value + 6 %, works without a maximum.
   Replay of 92 archived matches (raw reads, ~4 Hz): phantom destroyed time 121 s on 10 towers (current code; 441 s on 18 towers as recorded live
   by older code) -> 0 s / 0 towers; real destructions found 78 / 78 both, delay median 1.97 s, p90 2.11 s, max 2.21 -> 2.37 s.
   Also: towers_max and towers_hidden now in timeline.jsonl. TowerReader reuses an unchanged plate (speed, see 8): 0 reading mismatches on 224 frames.
2. 'Late' match starts. Not a detection delay: t = 0 is when the battle HUD appears, which is game second ~9.4 (median over 52 matches from the
   first whole-elixir step of our bar; 5.5-12.2), so elixir ~8 at t = 0 is normal. 120013_m1 started the second the autopilot saw the HUD (12:00:46).
   115906_m1 was a panel restart mid-match (11:58:59): the recorder needs ~7.9 s before its first frame, 5.05 s of it the troop model. Fix: the model
   loads on a thread (units untyped until it is in): bench start-up to first in-match state 10.0-16.0 s -> 3.3-3.5 s (machine loaded by other agents).
   New `clock` {offset_s, src first_reading|first_step|capped_first_reading, late_start, game_t} and `game_t` (opponent.GameClock; a first reading
   at the cap = late_start). The opponent model takes the exact offset at the first step.
3. Enemy typing in Triple Draft. Cause: the troop model chose among ~120 cards; the opponent's draft rows were in state/draft_log.jsonl but unused.
   Fix: draftctx.load_draft_context (deck, our offers, the opponent's 8 rows, pool <= 24) at match start; OppPool gives the troop model log-prior
   boosts (pool +4.0; a row settles after one of its cards is seen with p >= 0.8 on 2 tracks: that card +5, its row-mates -1); ladder: cards seen
   this match +1.5. UnitModel.posterior(prior_boost=...). Offline, 408 saved enemy crops of 112603_m1 / 115906_m1 / 120013_m1 linked to their
   tracks: typed 6.9 % (21 % of those names in the pool) -> 29.7 % (97 % in the pool); live recorded was 17.9 % (60 % in pool). Row settling is
   not in that number (live only). Card level: `enemy_cards` [{t, card, types, cost, units_seen, units_card, alive, track_ids, x, y}] (last 8 s),
   sprite families resolved by the pool (a 'Skeletons' badge from a pool with Skeleton Army only = Skeleton Army, 3 elixir, 15 units).
   Visual check of 24 crops: within-pool naming is still mediocre (art-only cards); LIVE CHECK.
4. Attackers at our tower not seen. Archive: tower-loss episodes (>= 300 HP in 4 s) with a fresh enemy within 170 px in < 50 % of the rows:
   38 episodes / 18.3 k HP in matches before the cycle-1 badge/HP-bar split fix (23:20) -> 8 / 3.9 k after; 5 of the 8 are 112603_m1, a stationary
   unit at the bridge (published, 160 px out: a long-range attacker). New `tower_threat` per tower of ours {losing (>= 40 HP/s), hp_loss_rate,
   n_enemies, unseen (losing with nobody near: a spell or a missed attacker), hidden}.
5. Ground positions: every unit has gx / gy / g_src beside x / y (units.ground_point: the spell agent's measured badge heights for Spear Goblins 8,
   Archers 19, Musketeer 26, Mini P.E.K.K.A 39, Knight 42, Giant 43 px; other types from the advise BODY_DY table scaled to those; else coarse hp
   class; else 20 px). In latest.json, fast.json and units.jsonl. Air units and enemy units UNVERIFIED (measured on our own deploys).
6. Outages. 001301_m2: the end frame shows the Windows taskbar over the hand strip (the window reached below the work area); elixir and hand were
   None for all 80 s while the three bars kept in_hud true. Fix: after 1.5 s of that `hud_covered` true, perception.poor "hud_covered", an event,
   and window.ensure_aspect moves / shrinks the window into the work area (throttled 3 s; config layout.fix_covered_hud false = off). UNVERIFIED
   LIVE. 203539_m1 22 s gap: the recorder's timeline / units are continuous for the whole match; the gap is executor-side (no exec_log entries
   20:35:52-20:36:24).
7. Draft hand misreads. Cause: the exemplar path names from exemplars/, which holds auto-learned crops of earlier drafts (Hog Rider 5, Goblin Barrel
   2, Skeleton Army 2, Mirror 4, Witch 3, Lightning 3): 120013_m1 'Hog Rider' (previous draft), 203539_m1 'Skeleton Army' / 'Goblin Barrel'. Fix:
   in a draft battle FastIdentifier.allowed = deck + offers; the art matcher keeps a name outside that only on a clear win (score >= 0.88, margin
   >= 0.15: the draft reader itself misreads, 120013_m1's strip shows a Witch where the log says Fireball twice), else the best card of the prior;
   nothing outside the prior is learned. Out-of-draft names in the events: 203539_m1 3, 120013_m1 2 (Witch possibly real) before; no in-battle
   hand frames of those matches exist to re-measure (unit test only). Costs: unchanged (a named card takes the library cost when the drop digit
   is unreadable).
8. Speed. Hot spots (saved frames): towers 12 ms serial / 4-8 ms live-like, hand misses 26 ms cold, badge detector ~7 ms CPU (3 colour profiles)
   that waits ~11 ms on the pool under contention, latest.json write 4-6 ms. Fixes: TowerReader reuses a plate whose pixels did not change
   (signature of the bar + digit zone; fresh read every 20 frames), the hand strip is reused while unchanged and fully named, latest.json is
   serialised and written on a background thread (fast.json stays inline), and the background model load. Tried and left OFF (slower, GIL
   contention): starting the badge detector before the towers (towers p90 6 -> 24 ms), an async clock detector. Bench (threaded loop, real writes,
   other agents' self-play loading the machine; interleaved runs before/after): loop_ms mean 23.9 -> 22.5, 26.2 -> 42.3 (load spike), 44.3 -> 37.3;
   per stage towers median 3.5-6.0 -> 0.6-1.3 ms, write 3.8-5.9 -> 2.3-3.6 ms; unloaded single run earlier 20.0 ms before. The badge detector is now
   the floor (~11 ms of the loop). Target <= 28 ms NOT proven: the live loop must be re-measured.

### Opponent elixir and cycle (opp_replay.py, 85 matches, 1520 deploys)
Typed deploys costing more than the estimate held just before (+0.5): 153 / 1020 = 15.0 % (355 elixir short in all) -> 76 / 876 = 8.7 % (162);
over_budget 260 -> 150. Cause: the same card charged twice (120 of the 153 came 0-3 s after another deploy: a pack confirmed in two clusters, a
track lost and re-found on their half). Fix: a card type already charged within 5 s (and 200 px + 45 px/s of walking) is not charged again
(`merged`, 188 merged), untyped units born within 1.5 s / 80 px of a deploy join it; families resolved by the pool; exact game clock (offset
from the first elixir step: 9.4 s median vs the old 8.5 s from the first reading). charged / regen budget median 0.64 -> 0.60, share of samples at
10 elixir 22.6 % -> 26.8 %. Unmeasurable here: spells and anything else unseen (no ground truth for the opponent's elixir).

### Tests
tests/test_perception_1127.py (20). Changed on purpose: test_towers_revive (a full tower must be hidden HIDDEN_MAX_S, not 1.7 s, before it is
destroyed), test_opponent_round4 spend-cap test (12 DIFFERENT 5-elixir cards: the same card twice within 5 s is now one card).
Full suite: 1173 passed, 12 failed = the known unrelated ones (test_collection x7, test_decks_data, test_deploy, test_opponent_round4 x2 recorded-matches, test_screens); pyflakes clean on the changed files.

### Live verification needed
loop_ms / fps live (target <= 28 ms); towers_hidden instead of destroyed when our troops stand on a plate, and real destructions still within
~2 s; hud_covered + the window move (does the executor follow the new window rect?); typed share in the next draft match and whether settled rows
lock onto a wrong card; enemy_cards track_ids; gx/gy for air units; the hand prior in a draft whose log misread a pick.

## 2026-11-27 17:40 live A/B of the two engines
- Last live matches on round-18 code: 3W 3L in the full-length ones (run 163128). In 163128_m4 the round-8 opening hold sat at 10 elixir from ~6 s to 20.4 s, then Arrows went on 2 Archers 1 s before a Minion Horde; left tower 1906 -> 44 in 4 s with 1-2 elixir in the bar. The planner shadow wanted a play from 3 s.
- engine_hook.py: new engine mode "ab": planner and advise alternate per match (state/ab_engine.json, exec_log event engine_ab). tools/scorecard.py: engine column and per-engine win/loss lines. config.json engine = ab. Backup state/backups/20261127-ab/.
- Opening-leak fix for non-draft matches handed to the card-understanding agent (same advise.py batch).


## Round 19, 2026-11-27 (16:40-18:10; every card by its data, buildings vs building-targeting win conditions; OFFLINE: recorded matches + sims)
User: "it won't defend a Giant with Goblin Cage (or Goblin Hut, Tombstone, Cannon, Tesla, Inferno Tower, Bomb Tower ...)" and "doesn't understand all
cards". Baseline: advise_round19_baseline.py. Backup: state/backups/20261127-174009-round19/. Coordinator addition: the opening-at-the-cap play in
non-draft matches (live 20261127-163128_m3 / m4 leaked ~5 elixir at the opening).

### Why no Goblin Cage on the Giant (evidence)
exec_log x the hand rebuilt from card_played slots (card_drawn names are null in the newest runs), units.jsonl Giant tracks:
- 20261127-150658_m1: the Cage sat in slot 1 from 11.3 s to 82.2 s (slot 1 next played at 82.2 s, the Cage). Giants crossed at 11-20 s and 59-73 s;
  the bot played Archers 11.4 s ('enemy type Giant, no listed answer'), Knight 20.3 s ('listed answer to Giant'), Knight 62.5 s, Archers 70.9 s, each
  at ~3.1 elixir: the Cage (4) was never affordable because elixir had gone on Mini P.E.K.K.A / Arrows on the escort / Skeletons, and at 3 elixir the
  cheapest affordable troop went in at once instead of waiting < 1 s for the Cage. 113245_m1: Cage in hand from the start, Arrows at 10.0 s on
  '5 enemy units (Giant)' (0.1 left), Knight at the Giant 13.8 s.
- Code: only 'Goblin Cage' was ever a building answer and only vs PULL_TYPES {Giant, Hog Rider}; Tesla / Cannon / Inferno / Bomb Tower / Tombstone /
  Goblin Hut reached the 'listed answer' / 'fastest killer' rules that name troops; rule 10 forbade a building vs Battle Ram / Royal Giant; the y >= 440
  'locked' line dropped the Cage while it still pulled; no rule kept the building's elixir.
- Replay (tools/building_replay.py: every logged Giant-class arrival, building injected into [building, Knight, Archers, Arrows], elixir >= 6):
  round-18 advise played the building in Cage 38 / Tesla 13 / Cannon 38 / Inferno 29 / Bomb Tower 13 / Tombstone 33 / Goblin Hut 7 of 85 arrivals.
  Planner: Cage 10 / Tesla 19 of 90 (its 9 s horizon ended before a Giant from the bridge reaches the tower, so WAIT looked free).
- The rest of the misses are perception: the Giant is untyped for its first frames (no useful candidates: 112 of 113 frames p < 0.3) and gets a
  Knight 'enemy type unknown' before it is named. Not fixed (needs the recorder).

### Card audit (data/card_facts.json, tools/build_card_facts.py; notes/card_audit.md = the 125-card table; tools/card_audit.py)
125 playable cards (manifest playable + draftable, minus the user's excluded 11). Per card: cost, type, targets, range, speed, hp (+shield), damage,
hit speed, splash, count, deploy, lifetime, death / spawns, mechanic, role tags, sources (R19 = Fandom wiki via Wayback snapshots, URLs per card in
data/research/card_research_round19.json; KNOW = cards_knowledge; RA23 = cards_all 2023; OBS = our match: Goblin Hut cost 4 from 5.11 -> 1.13 elixir).
Problems against the table (round 18 -> round 19; notes/card_audit_consumers_round18.md / notes/card_audit_consumers.md):
- cardlogic 6 -> 0: Furnace a building (a troop since Aug 2025), Goblin Hut cost 5 (4), Goblin Demolisher buildings-only (hits ground), Elixir Golem
  and Terry not win conditions, Elixir Collector lifetime.
- advise 22 -> 0: 7 defensive / spawner buildings never used vs a Giant / Hog, 6 building-targeters recognised as tanks with no building rule (Golem,
  Balloon, Royal Giant, Ram Rider, Battle Ram, Goblin Giant), 8 not recognised (Electro Giant, Elixir Golem, Lava Hound, Royal Hogs, Rune Giant,
  Skeleton Barrel, Terry ...), Furnace typed as a building.
- crsim 27 -> 0: 15 cards had no spec (Berserker, Boss Bandit, Elixir Collector, Goblin Curse, Goblin Demolisher, Goblin Machine, Goblinstein, Heal
  Spirit, Little Prince, Rune Giant, Spirit Empress, Suspicious Bush, Vines, Void, Ronin: the planner could never play them), Battle Ram kept hitting
  (breaks on its first building hit), Furnace a building with no damage, Firecracker 0 damage, Goblin Hut hp 848 (1228), Tesla lifetime 30 (25),
  shields missing (Guards, Royal Recruits, Cannon Cart), Skeleton Army 51 hp (81), Barbarian Barrel / Earthquake / Party Rocket 0 damage.
Also fixed in crsim (no audit column): death bombs never exploded (BalloonBomb, GiantSkeletonBomb, BombTowerBomb, Skeleton Barrel's container:
hp-0 units that stayed forever), kamikaze death spawns (Battle Ram -> Barbarians, Bush -> Bush Goblins), charges (Prince, Dark Prince, Bandit,
Ram Rider, Mega Knight jump + spawn damage), Lightning / Vines (3 highest-hp targets), Freeze stun, Tornado pull, Rage, Clone, Graveyard over time,
Void split by targets, Earthquake x4.5 on buildings, Elixir Collector, Inferno Dragon ramp, E-Wiz / Zappies / spirits stun, Goblin Giant riders,
Miner / Goblin Drill anywhere. Not modelled: champion abilities (play.py cannot press the ability button: needs a calibrated button position),
Mirror, heals, collisions.

### Changes
- advise.py round 19 (R19_BUILDINGS): r19_building_answer first in handle_lane for any building-targeting win condition (data: targets buildings,
  win_condition tag, cost >= 3): best building by trade_eval + pull value (air win conditions: only air-hitting buildings); tile = 4-3 (slow) / in line
  with the tower (fast), judged by kite_judge with 0.3 s landing + 0.5 s of the 1 s deploy (ASSUMPTION: targetable mid-deploy is unverified); late ->
  kite_point(building=True); none -> no-damage buildings dropped. 'early' (not at the river yet): hold, building kept. Short by <= 2 elixir with the pull
  still valid when affordable: hold ('saving for'). r19_guard after every overlay: no other play may spend the building's elixir (trims a plan to the
  plays that leave it). Rule 10's building ban and the y 440 lock are superseded (R19 runs first). is_building_type reads the facts first.
- advise.py R19_OPENING_CAP_ALL (coordinator): draft_overlay's opening-at-the-cap branch (cheapest light non-win-condition troop <= 4 behind the
  princess tower) runs in non-draft matches when the output is the round-8 opening hold; the later hold-at-cap / dead-spell / building branches stay
  draft-only.
- cardlogic.py: _apply_facts (cost unless observed in cards.json, type, targets, numbers, tags); building bonus vs ANY building-targeter (spawners too;
  air needs an air-hitting building), fast building-targeters get the in-line tile; UNIT_KIND Elixir Golem / Suspicious Bush / Terry.
- crsim/cards.py, crsim/arena.py: facts 'sim' blocks (replace / patch / extra_units / spell), the mechanics above.
- planner.py: building candidates on sight-checked pull tiles (4-3, in-line, on-path) for building-targeters; horizon to the attacker's tower arrival
  + 6 s (max 16) vs a building-targeter; 'later' candidates (a building <= 2 elixir short, simulated when affordable -> WAIT 'saving for');
  reserve penalty 1.5 / missing elixir for plays that leave less than the building costs while a building-targeter is on the board; PULL_PREF 1.5;
  Goblin Barrel / Graveyard at their tower, Miner / Goblin Drill anywhere, Rage / Clone only on our push, Freeze / Tornado / Vines only on >= 1.5 x cost.

### Numbers (all replayed / simulated, NOT live)
- Building replay (advise, 85 arrivals): Cage 38 -> 57, Tesla 13 -> 59, Cannon 38 -> 62, Inferno 29 -> 51, Bomb Tower 13 -> 58, Tombstone 33 -> 62,
  Goblin Hut 7 -> 60. Planner (90): Cage 10 -> 56, Tesla 19 -> 61.
- Card battery (tools/card_battery.py; notes/card_battery.md, round 18 in notes/card_battery_round18.md): advise bwc 35 -> 77 of 77, save 30 -> 70 of 70;
  planner bwc 25 -> 73, save 11 -> 51; generic checks (buildings-only defenders, spells as troops, swarms into splash, ranged in melee reach, tank alone
  at the bridge, spawner tiles, Log/Barrel/Graveyard/Goblin Barrel/Miner/Drill/Tornado/Freeze) all pass for both except advise Bats onto a Wizard
  (the duel says 34 % for 2 elixir, kept).
- Opening leak (tools/leak_opening.py, 83 matches, first 20 s): 177.0 -> 2.4 elixir (2.13 -> 0.03 per match), 506 -> 12 s at the cap.
- sim_round18 (83 matches; notes/sim_round19.md). Before | round-19 cards only | + opening play:
  big hits <= 1.5 s 27 | 27 | 24 (of 65); wide window 57 | 57 | 52; reaction median 2.37 | 2.39 | 2.47 s; broke 41.3 | 41.3 | 40.1 %; cap time 4.2 | 4.3 |
  0.1 %; HP-weighted hold / broke / offence-into-attack 251k/403k/352 | 250k/406k/352 | 260k/389k/1279; bad-trade defences 36 | 35 | 28.
  The building fix is neutral on these (the replayed decks rarely hold a building when a Giant crosses); the opening play removes the leak but costs
  3 big hits within 1.5 s and raises 'offence into attack' (light troops from the back walking into the next push). Lever: R19_OPENING_CAP_ALL.
- Self-play 400 matches (the judge is the round-19 crsim, so before/after differ in judge too): planner 76 % -> 76 %, advise 58 % -> 60 %; planner p99
  latency 19 -> 35 ms (longer horizon, more candidates: over the 25 ms budget at p99).
Tests: tests/test_round19.py (20). Updated on purpose: test_advise_rules (rule 10: building or Mini P.E.K.K.A, never Skeletons; r19 wording / tile),
test_cardlogic (Cannon tile judged by round 19), test_round8 / test_round10 / test_draft_pro (opening at the cap plays a light troop behind the tower).

### Watch live
exec_log rule 'r19_building' (building at (7,20)/(10,20) or the lane column row 20 when a Giant-class unit reaches the river), holds 'round 19: saving
for <building>' (should end in that building within ~3 s, never a Knight first), 'round 19 guard' trims, and no Knight / Archers at a Giant while a
building is in hand. Opening: 'draft play-everything: opening at the cap' in ladder matches; if big hits get answered late, set R19_OPENING_CAP_ALL False.
planner.py / crsim changes take effect only after an executor restart (shadow log state/planner_shadow.jsonl); advise.py / cardlogic.py / data hot-reload.

## 2026-11-27 19:30 planner fixes from its first live matches (run 20261127-172425; planner.py, crsim/; OFFLINE: logged states + honest self-play)
Live A/B: planner m1 win (291 s), m3 loss (king 16 hp at 232 s), m5 loss (both princess towers by 145 s), m7 unfinished; advise m2 / m4 / m6
wins. Backup of the originals: state/backups/20261127-192008-planner-live1/.

### What lost the planner's matches (exec_log x archived timeline / units; tools/planner_live_check.py re-runs the planner on any logged state)
- 76-84 % of planner plays left <= 0.5 elixir (median elixir at the play 3.1 = cost + 0.1; advise 4.0-5.6). Mean elixir 2.4-2.9, <= 3 elixir
  45-60 % of samples.
- m5 55.8-61.9 s: left tower 2030 -> 0 in 6 s to Musketeer + Goblins + Minions (+ untyped) at 1.1 elixir. At 43.3 / 45.8 s it had spent
  Bomber (ranged_side) + Cannon (pull_centre, +0.79) on one Goblins card at their bridge; sat at 1.1 from 46 s; Valkyrie at 56.9 s too late.
  Right tower 121.7-145 s: Valkyrie intercept with nothing near (121.7), Cannon 125.3, Bomber 128.3, Knight 132.7, all at cost + 0.1, then
  Musketeer + Minions + Skeletons (+ Heal Spirit) took it at 0.1-2.1 elixir; king hit at 142.9 / 151.1 s.
- m3 35-48 s: left tower 2030 -> 0 to Minion Horde + Minions (25.6 s), Minions + Valkyrie (31.6 s), Musketeer (40.1 s). Arrows, the deck's
  only air answer, went at 17.6 s on Archers + Goblins on THEIR side (+0.36); Bomber kite (31.5 s, cannot hit air) and Knight intercept
  (33.2 s) left 0.1 elixir. King lost 674 hp at 89.8 s (1.1 elixir after a lone Mini P.E.K.K.A bridge 78.1 s + Knight 86.7 s), 676 at 142.1 s
  (2.1 elixir after Battle Ram bridge, Cannon, Arrows, Bomber in 11 s), ended at 16 hp.
- Every planner play (185 in m1/m3/m5/m7): answers to a threat on our half 104 (313 elixir; 93 followed by < 300 hp tower loss in 8 s),
  offence 41 (153 elixir; 17 dealt >= 100 hp per elixir within 14 s), spells on their half 18 (54 elixir; 5), plays with no threat on our
  half and not offence 22 (73 elixir; 0 worth it).
- Advise in m2 / m4 / m6: played from a bank (median 4.0-5.6 elixir at the play, 1.6-2.1 left after in m2 / m4), defended next to the
  tower once the push was on our side, pushed with a win condition at 7+ elixir and support 2.5 tiles behind, used Arrows on swarms in
  our lane and to finish towers (m2 53.7 s, 163.7 s), and turned surviving defenders into counter-pushes.

### Root causes (checked on logged states) and fixes (planner.py top comment, notes/planner_design.md)
1. WAIT was a straw man ('do nothing for 9 s'): enemies walk to our tower unopposed in it, so any play beat it by 1-3 (live median margin
   1.9-3.3). Re-run at m5 44.8 s: Cannon +0.79 vs WAIT, but the same Cannon 1.5 s later scores +0.93 more. Fix: WAIT's option value (same
   play 1.5 / 3 s later, cards affordable within 1.2 elixir; later options simulated 0.6 s late, their elixir earmarked); LATER_TOL 0.25.
2. No value for held elixir: rollouts never let the opponent spend and regen refilled the bank by the 9 s horizon. Fix: reserve term on
   the average shortfall over the first 10 s vs min(4, 1 + 0.35 x their bank). Archive calibration (63 matches, 8989 samples: 391 hp lost in
   10 s at 0-2 elixir with an enemy on our half vs ~200 at 4-6) gives RES_K 1.1 (a floor: no crown loss, advise matches kept a reserve);
   honest self-play, 80 matches per setting on held-out seeds: RES_K 1.1 / 2 / 3 / 4 / 4.5 -> broke 38 / 33 / 30 / 28 / 34 %, win within
   noise (71-89 %); RES_K 3.0. Crown risk uses the lowest standing exposed tower (a fallen princess tower made every play cost 2.5 x).
3. Push damage over-predicted (logged 0.62 x predicted on our towers above 250 hp, 0.60 on theirs): troop damage on towers scaled in the
   planner's arena (Arena.troop_tower_mult); PULL_PREF 1.5 -> 2.5 to keep the building pull (bwc 60 -> 73 of 77).
4. Reply model: ran only with no threat on the board, weight 0.5. Now every play with units on their half, weight 0.8; our attackers on
   their half valued by their chance to survive (p_def = their bank / 6).
5. With no threat near, a play needs +1.0 over waiting (was 0.35).
5b. Latency: every stage checks elapsed + n x the slowest rollout so far against its share of BUDGET_MS 18 (a check between rollouts
   alone overshot under CPU load).
6. Perception: two Archers tracks = two cards in 19 % of Archers frames (fromstate groups 2-body cards now).
Not changed: spell values (the m3 Arrows waste came from 1 + 5: re-run, the planner holds them at 16.5-17.2 s and plays Cannon there);
the horizon (the reserve window covers the push after it). No card-level reserve ('keep the only air answer') yet.

### Honest self-play (tools/selfplay.py --honest; crsim/variant.py)
Judge = crsim/variant.Variant (per-card hp / damage sd 12 %, speed sd 7 %, troop damage on towers x 0.55-0.85 per match) +
HonestPerceiver (board 0.4 s old, 12 % badge dropout, 8 % squads never seen, 60 % typing, our units 85 %, enemy spells unseen and not in
the elixir estimate, which comes from visible deploys) + 5 % failed drags landing 0.35 tile off + both engines every 0.25 s with the same
1 s lockout + opponents that punish an empty bar (multi-card pushes, counter-pushes) and answer crossings +0.2 more. Deck = the live one.
Seeds 0-39 x 5 archetypes, 200 matches per engine:
| engine | win % | crowns for-against | our tower hp lost | enemy tower hp lost | mean elixir | broke % (<= 3) | plays |
|---|---|---|---|---|---|---|---|
| planner before | 73 | 0.57-0.14 | 923 | 1986 | 2.56 | 67 | 33 |
| planner after | 85 | 0.84-0.08 | 968 | 2443 | 3.79 | 38 | 31 |
| advise | 66 | 0.48-0.24 | 1379 | 1933 | 3.86 | 38 | 33 |
Per archetype before -> after: bot 70 -> 85, swarm 82 -> 85, beatdown 48 -> 72, hog cycle 95 -> 90, bait 70 -> 92.
Held-out seeds 300-309 after the last latency change (50 per engine): after 72, before 68, advise 64.
Same-sim judge (the old setup, live deck, seeds 0-19): before 86 / after 95 / advise 72; broke 63 / 42 / 35 %.
First honest version (no punishing opponent, no drag noise): before 76 vs advise 64. CAVEAT: every judge so far ranks the OLD planner
above advise, but live it went 1-2 against advise's 3-0: self-play is still not the live game (opponents build multi-card pushes, real
perception). Broke 38 % is above the ~30 % target: RES_K 4.5 reached 34 % at no clear win-rate cost but no gain either; not pushed further.

### Latency (real logged states of m1 / m3 / m5 / m7, 1901 states, single process with the game running)
planner after: p50 3.7-5.5 ms, p90 14-16, p99 17.0-18.7, max 42-52 (rare); before on the same states p99 20.4 (35 in the earlier
report). Self-play with 4 processes + the game: p99 17.4 ms (32 before the rollout-cost-aware cap). Budget 25 ms: met at p99.

### Logged-state check (tools/planner_live_check.py, live elixir so later states still show the live spending)
- m5 41.8-45.8 s (before the left tower fell at 55.8): WAIT every time ('Bomber ranged_behind +1.03 better 3 s later', 'Cannon
  pull_centre +1.75 / +0.93 better later', 'Knight kite better later'); live played Bomber 43.3 + Cannon 45.8 and sat at 1.1. 56.7: Valkyrie
  intercept at our tower (as live). m5 opening 1.5-30 s: waits where live played Mini P.E.K.K.A bridge 1.9, Bomber bridge 6.9, Cannon 8.9,
  Knight 10.8, Arrows on their side 19.3, Mini P.E.K.K.A bridge 30.4 (all below the quiet margin now, -2.8 to +0.6).
- m5 121-145 s (right tower): waits at 121.1 (live Valkyrie with nothing near), Cannon pull_centre at 122.1, waits at 128.1 (live Bomber),
  Arrows on the push at the bridge at 132.9 (live Knight), saving / waiting 136-143 (live Arrows, Mini P.E.K.K.A, Battle Ram).
- m3 16.5-17.2 s: Cannon pull_centre, Arrows kept (live: Arrows on Archers + Goblins on their side, the air answer gone before the Minion
  Horde); 31.2 waits (live Bomber kite vs Minions); 32.0 Knight intercept (live 33.2). 77.7-78.5 waits (live lone Mini P.E.K.K.A bridge),
  130.5-135.5 waits (live Battle Ram bridge, Cannon), 138.0 Bomber ranged_side (live Arrows), 141-142 saving for Knight (live Bomber).

### Tests
tests/test_planner_live1127.py (11): reserve vs shortfall / their bank / x2, shortfall counted inside the window, troop_tower_mult scales
troops not spells, Variant determinism (shared specs untouched), HonestPerceiver (spells unseen, deploy-based estimate), two Archers tracks =
one card, live m5 42.8 / 44.8 s fixture (tests/fixtures/planner_live_m5_goblins.json) waits with a 'later' reason, no Cannon for a Mini
P.E.K.K.A still on their side at 3.1 elixir, still defends a Mini P.E.K.K.A at the tower, time cap on a busy board, an honest self-play match.
Changed on purpose (the planner now times its plays, so the attacker walks while it decides): test_planner.test_counter_to_giant,
test_round19.test_planner_puts_the_cage_on_a_pull_tile_against_a_crossing_giant (card_battery.walk, the Cage within 3 s).
Full suite: 1243 passed, 12 failed = the known unrelated ones (test_collection x7, test_decks_data, test_deploy, test_opponent_round4 x2,
test_screens); pyflakes clean on every changed file. Card battery (planner): bwc 73/77 (75 before), save 47/70 (51), the rest all pass.

### Watch live (needs an executor restart: planner.py / crsim are loaded once; the panel restarts the executor only for play.py /
advise.py / cardlogic.py changes)
- planner holds 'X scores +N better 1.5 / 3.0 s later' / 'saving for X': should end in a play within ~3 s, never while a push hits a tower.
- elixir at the play (exec_log batch 'elixir'): no longer cost + 0.1 for most plays; broke % and mean elixir per match in tools/scorecard.py.
- the m3 pattern (Arrows on their side while an air deck is in their cycle) is NOT covered by a rule; watch Arrows timing vs Minion Horde.
- my self-play runs (11 processes, 18:00-18:52) shared the CPU with the live run started 18:21 (confirm rates 0.5-0.9, 'state is old'
  skips in its matches 1-5): those matches are not a clean sample.

## 2026-11-27 19:15 round 20: attack gate + defence floor (live run 20261127-183423)

### Live result (engine "shadow": advise played every match)
10 matches: m1 win, m2 loss (our king at 14), m3 win (three crowns), m4 loss, m5 loss (index says unknown; our king 404 and falling when it ended at
267 s), m6 win (three crowns), m7 win, m8 loss, m9 win, m10 win. 6 wins, 4 losses. m1-m5 are a dirty sample: the planner agent ran 11 self-play
processes until 18:52 (drag confirmations 50-90 %, stale-state skips).

### What lost the four matches
- An attack started with enemy units already walking at us, leaving 0-2 elixir: m8 28.5 s Battle Ram + Bomber at 5.0 elixir ("the opponent is
  drained") with Archers + an untyped unit (the deck list shows one Mini P.E.K.K.A) coming down the left lane; left tower 2002 -> 54 at 39.2-42.9 s
  while we held 0.1-2.1 elixir. Same shape: m5 156 s (Battle Ram tempo + Bomber, left tower 1311 -> 0), m2 105 s (starvation Battle Ram + Knight, king
  2056 -> 878), m4 19.5 s (Mini P.E.K.K.A "turns the defence into a push", left tower 2002 -> 10 to Minion Horde + Goblins).
- Elixir held with a group across the river: 106 logged holds "nothing affordable" / "R1 ... would leave 1.2 elixir (reserve 4) and the group is not
  at the tower yet" at 3-9 elixir. 522 of 1360 logged holds were "threat ... nothing affordable"; 416 of them below 3 elixir.
- Towers melt in 3-5 s once a melee hitter connects: 16 episodes of >= 700 hp inside 3.5 s in 10 matches (m2 12-16.6 s Mini P.E.K.K.A + Skeletons,
  2030 -> 96). Half of the enemy deploys were never typed.
- Arrows on units they do not kill: m4 70 s on two Musketeers (value counted as 2 x half a Musketeer).
- The deck played (Knight, Bomber, Valkyrie, Arrows, Cannon, Mini P.E.K.K.A, Battle Ram, Giant) has no troop that hits air; the opponents played
  Minions in 3 matches and Minion Horde in 2. state/deck_applied.json still lists the old deck (play.py logged 413 stale-deck guards per match).

### Change (advise.py, switches R20_GATE / R20_FLOOR / R20_SPELL_KILL; False restores round 19)
- round20_overlay, last in the overlay chain. Gate: a play that does not answer the enemy troops past y 240 (their value by group_value, less 0.8 x our
  defenders on our half of that lane, highest of the last 2.5 s, at most 6) is dropped when the plan would leave less than that; hold rule "r20_gate".
  Not above 9.5 elixir, never for tower-finishing spells, big-hit answers, round-19 buildings, kites.
- Floor: a hold with >= 5 elixir, one enemy unit across the river, the lane group (y >= 290) worth >= 2.5 and our defenders under 60 % of it, nothing
  played into that lane for 3 s (1.3 s after a spell) becomes the best-fitting non-win-condition troop / building in hand (air needs an air-hitter,
  splash for 3+ units, damage per second otherwise; cost <= value + 1.5 when possible; must leave 2 elixir, 3 in the first minute) in front of the
  tower. Any elixir when the lane tower loses >= 40 hp/s. Units at <= 20 % hp are left to the tower. Play rule "r20_floor".
- unit_stake: a unit the spell does not kill (< 90 % of its hp) counts 35 % of the damage share.

### Replay (tools/sim_round20.py, before = advise_round20_baseline.py; the enemy never reacts to our plays, so these count decisions, not results)
| matches | version | plays | win-condition plays | attacks into units on the way (count / elixir) | rich idle s | time under 4 elixir | median reaction s |
|---|---|---|---|---|---|---|---|
| the 10 of 183423 | before | 353 | 31 | 17 / 58 | 49 | 67 % | 2.15 |
| the 10 of 183423 | after | 353 | 26 | 0 / 0 | 46 | 64 % | 1.74 |
| all archived | before | 2581 | 208 | 96 / 298 | 429 | 57 % | 2.31 |
| all archived | after | 2601 | 182 | 13 / 32 | 358 | 55 % | 2.19 |

Per-match table: notes/sim_round20.md. Spending is unchanged (the bot still spends all it earns); what changed is when.

### Tests
tests/test_round20.py (7 new). tests/test_round9.py: two tests adjusted (the 'recorded mistake' hold at 6.1 elixir is now an r20_floor play; the sustained
loss test switches the floor off for its first tick). Full suite: 1249 passed, 13 failed = the 12 known unrelated ones + test_handart cost-per-crop
(a timing test; the machine was loaded, the run took 14 min).

### Watch live
exec_log holds 'round 20 gate: N enemy unit(s) worth about X elixir on the way ...' (should be followed by a defence, then an attack with elixir to
spare), plays with rule 'r20_floor'. If the bot turns passive (elixir at the cap, few win conditions), set R20_GATE = False; if it overspends on
defence, R20_FLOOR = False. Backup: state/backups/20261127-r20/advise.py, baseline advise_round20_baseline.py.

### Not fixed
- Untyped attackers: the floor treats two unnamed units as 3 elixir, but a single unnamed Mini P.E.K.K.A still looks like any unnamed unit.
- The planner agent's fix (planner.py / crsim, 19:20) is installed but has not played a live match; engine stays "shadow".
- play.py still does not learn a changed deck by itself.
- Not live-validated: no match has been played with round 20 yet.

### Regression check with the round 18 metrics (tools/sim_round18.py, the 10 matches of 183423, before = advise_round20_baseline.py)
Worse: bad-trade defences 12 of 125 (31 elixir) -> 22 of 135 (57 elixir); win-condition pushes supported within 6 s 26 of 31 -> 15 of 26 (the gate
drops the support card when units are on the way). Better: late kites 6 of 11 -> 3 of 10; swarms let through without Arrows 20 of 54 -> 16 of 51;
broke time 50.6 % -> 48.2 %. The floor now skips a card whose round 18 duel against the lane's main attacker is a bad trade; that did not move the
bad-trade count, so those plays come from the older rules firing in a different hand order. Open.

## 2026-11-27 22:10 round 20 live: 2 matches, 2 losses (run 20261127-212224), fallback hole closed
m1 loss (our king 17, we took 991 hp), m2 loss (both princess towers gone). Deck now has Musketeer instead of Giant. Drag confirm rate 90 %.
Live counts over both: 5 r20_floor plays, 3 gate holds, 3 win-condition plays, 106 logged holds 'nothing affordable'.
Hole: play.py's dead-slot fallback is outside the overlay chain, so the gate never saw it. m1 52.9 s: Battle Ram 'unplayed for 52s' at 6.0 elixir with
Giant + Goblins + one more unit at the river; the push (plus Minions, Archers, Skeleton Army) took the right tower 1295 -> 10 at 61-72 s while we had
1-5 elixir. m2 68.5 s: Musketeer by the same fallback 6 s before the Goblin Giant push. Fix: advise.r20_allows(state, kb, plan, elixir), called by
play.py after _fallback_plan (backup state/backups/20261127-r20/play.py); test in tests/test_round20.py.
Still open: the bot spends everything on one-card answers and deals almost no tower damage; half the enemy units are never named.

## 2026-11-27 22:40 elixir reader: the charging segment is now read
User: 'like 2 s delay for elixir reading'. True: vision.read_elixir measures only the magenta run, and the game draws the fraction of the next elixir
in a lighter blue (183423_m4 last_hud: three magenta segments + blue to ~3.85, read 3.1). The published value stayed on the whole number for up to
2.8 s. New vision.read_elixir_frac (blue run after the magenta one, at most whole + 0.99); FrameReading.elixir_frac; recorder publishes it as
state "elixir" (old value as "elixir_whole"; timeline keeps "elixir" whole and adds "elixir_frac"). Spend detector, game clock and trackers keep
the whole-elixir steps. On 14 saved frames: 2.15 -> 2.74, 4.07 -> 4.91, 3.1 -> 3.69. Affordability is unchanged (a card was already playable the
moment the whole number stepped); what changes is the panel and every rule that compares the bank. Needs a recorder restart. Not live-tested.
Recorder speed measured idle: loop 13 ms, 28 fps, capture 34 ms, executor state age 62 ms median. Backup state/backups/20261127-elxfrac/.

## 2026-11-27 22:50 rework step 1: enemy recognition from real labelled crops
Old state, measured on by-eye labels (739 real units linked to their recorded row): recorded type right 26 %, wrong 28 %, unnamed 46 %.
- tools/make_label_sheets.py: 5,786 unlabelled wide crops of runs 150658 .. 212224 on 193 numbered sheets (state/label_sheets, index.json).
- Four agents labelled every cell by eye, no recorder output visible (labels_part1-4.json): 5,026 usable labels after dropping '?'.
  Two names differed between labellers and are merged in the trainer: the large light-blue horned robot ('Mega Knight' in part 1, 'P.E.K.K.A' in
  parts 2-3 -> P.E.K.K.A; NOT verified against a banner) and the long-range gunner ('Firecracker' in part 3 -> Musketeer). The small dark robot is
  Mini P.E.K.K.A (deploy banners seen by three labellers).
- clash_recorder/unit_svm.py + tools/train_unit_svm.py: HOG + spatial HSV histogram of the wide crop, multinomial logistic regression in numpy
  (no new packages; OpenCV 5 has no HOGDescriptor, so the HOG is numpy). 21 classes: Archers, Barbarians, Battle Ram, Bomber, Cannon, Giant,
  Goblin Brawler, Goblin Cage, Goblin Hut, Goblins, Knight, Mini P.E.K.K.A, Minions, Musketeer, P.E.K.K.A, Skeletons, Spear Goblins, Tombstone,
  Valkyrie, not_a_unit, other. Model in data/unit_svm/ (weights.npz, meta.json with the validation report).
- Validation, whole runs held out (4 folds): 85.6 % per crop; at p >= 0.7 it answers 90 % of crops and is right on 90 %. Weakest: Barbarians 68 %,
  Goblin Brawler 68 %, Bomber 76 %, Valkyrie 77 %, Goblins 79 % (mixed up with Spear Goblins). 'other' (43 crops) is not learned: a card outside
  the 19 named ones will be given one of those names. 0.9 ms per crop.
- track_typing.py: enemy tracks keep their 5 newest wide crops; after the older model's answer, apply_svm overrides the name at track p >= 0.6
  (type_src "svm"), unnames the track at not_a_unit p >= 0.8, and otherwise leaves the old guess. Backup state/backups/20261127-elxfrac/track_typing.py.
- Tests: tests/test_unit_svm.py (5); test_track_typing accepts type_src "svm".
Not done: no live match yet (needs a recorder restart); the labels are one labeller per crop, not cross-checked; Minion Horde and Skeleton Army
are named Minions / Skeletons per unit (the card is decided by the count downstream, as before).

## 2026-12-03 recorder blind spells: a covering window no longer drops the frame
User: 'many seconds where the program doesnt see anything, no towers, elixir'. Measured on the 42 matches of 2026-11-27 (timeline rows more
than 1 s apart): 129 s blind in 6,742 s, 14 matches hit, longest 36.6 s (002159 m1), 11.8 s, 8.0 s; recorder_stdout.log has 198 'status
occluded'. Cause: window.is_covered returned True when ANY of nine sample points belonged to another window, and the grabber then returned
no image at all. Nothing logged WHICH window.
Fix (window.py, recorder.py; backup state/backups/20261203-cover/): when covered, (1) window.grab_window reads the window's own render with
PrintWindow(PW_RENDERFULLCONTENT), which ignores what is in front; (2) if that is blank and at most 2 of 9 points are covered, a plain screen
grab is used; (3) otherwise 'occluded' as before. latest.json / fast state carry "cover" {src, points, by}; the log prints
'covered at N of 9 points by [...]' on every change. config "covered_capture": {"enabled", "printwindow", "partial_max_points"} (all optional).
Tests: tests/test_cover_capture.py (4); test_recorder_loop + test_recorder_speed pass (29).
Verified: grab_window returns the right picture for fully covered Explorer and Chromium windows (47-65 ms at 1938x1218). NOT verified: the
Google Play Games window (it was not open; an emulator surface may render black, in which case step 1 gives None and only step 2 helps), and
the cost per frame while covered. The whole test suite was not re-run. Short 1 s gaps with status ok are a different cause, not looked at.

## 2026-12-03 recorder stalls (the ~1 s gaps with status ok) and the result record
The short gaps are not window cover: in run 183423 matches 1-5 had 73-115 timeline rows each arriving 0.6-1 s apart (median spacing 0.30-0.37 s),
matches 6-10 of the SAME run (same code, same window) had none. So the recorder process was starved (something else using the CPU while it ran:
test suites and simulations were being run that evening), not a slow stage in its own code. Not proven which program.
- `python -m clash_recorder run` now raises its own priority to above normal (config "process_priority": "normal" | "above_normal" | "high").
- A gap of 0.75 s or more between analysed frames inside a match writes a `stall` event (gap_s, the previous frame's loop_ms and per-stage times)
  and prints a 'stall: ...' line, so the next occurrence shows whether one stage was slow or the whole process waited.
- Correction to my earlier statement that results were not recorded: state/matches/index.jsonl (archive.py) has them. 118 matches: 52 wins,
  40 losses, 26 unknown. By day: 11-25 11 W / 0 L, 11-26 25 W / 27 L, 11-27 16 W / 13 L. 60 of the 92 known results are inferred from tower bars.
Not verified live (needs a recorder restart). Tests: test_recorder_loop + test_cover_capture pass (15).

## 2026-12-03 enemy troop names: checked end to end, wrong names 12 % -> 1.3 %
Scope: unit_svm.py, track_typing.py, tools/train_unit_svm.py, new tools/eval_unit_svm.py, data/unit_svm. Nothing was run live. Backup:
state/backups/20261203-units/ (code, tests, the model of 2026-11-27 in unit_svm_data/).

### What was measured (tools/eval_unit_svm.py; every crop scored by a model that never saw its run, 4 folds of whole runs)
- The 85.6 % reproduces: tools/train_unit_svm.py --no-save gave 85.5 % on 5,026 crops (p >= 0.7: 90.9 % of crops answered, 90.1 % right). At the
  threshold track_typing really used (0.6): 93.3 % answered, 89.9 % right. Weakest recall: Goblin Brawler 68 %, Barbarians 71 %, Bomber 73 %,
  Valkyrie 79 %, Goblins 81 %. Largest confusions: Barbarians -> not_a_unit 30, not_a_unit -> Skeletons 29, Spear Goblins -> Goblins 29.
- End to end: 4,435 of the labelled crops were linked to the units.jsonl row they were cut from (1,277 tracks; 3,341 crops of real units,
  1,094 of non-units) and replayed per track through apply_svm + _merge_guess. 'Instant' = the name the track carries at each labelled crop
  against that crop's label; 'track' = one verdict per track with a real unit (908): wrong if it ever carried a wrong name, right if right at
  more than half of its crops. Goblins = Spear Goblins etc. count as right, as in tools/audit_units.py.

| path | instant right / wrong / unnamed | non-units named | track right / wrong / unnamed |
|---|---|---|---|
| older model alone (what the recorder wrote) | 35.9 / 25.1 / 39.0 | 29.8 % | 25.9 / 33.4 / 40.7 |
| 2026-11-27 (classifier + old rule) | 81.5 / 11.9 / 6.6 | 25.1 % | 68.1 / 22.5 / 9.5 |
| retrained classifier, old rule | 84.1 / 9.5 / 6.4 | 23.7 % | 71.5 / 18.6 / 9.9 |
| old classifier, new rule | 78.9 / 2.5 / 18.7 | 5.4 % | 72.7 / 7.4 / 19.9 |
| now (retrained + new rule) | 82.6 / 1.3 / 16.1 | 4.5 % | 78.1 / 3.7 / 18.2 |

  Now, not forgiving Goblins vs Spear Goblins: 81.6 / 2.3 / 16.1. A name, when given, is right 98.5 % of the time (was 87.3 %).
- Why the 2026-11-27 path was wrong 12 % of the time when the classifier alone was wrong on 5 % of crops:
  (1) track ids move to another unit: two labelled crops of one track show different cards in 12 % of pairs under 1 s apart, 38 % at 4-8 s,
  73 % at 8-16 s; the name was only refreshed on the older model's schedule (last call at 16 s), so tracks older than 16 s were wrong 23.6 %
  (now 1.1 %); (2) with no classifier answer the older model's name stayed: right 47 times, wrong 70, on a non-unit 50; (3) a name stuck
  through later unsure answers.
- Unknown cards (six groups of classes left out of training in turn, 3,298 crops replayed as cards the model has never seen): the 2026-11-27
  path gave them a wrong name 58.8 % of the time; now 16.9 % (plus 11.6 % named as a card of the same family, e.g. Goblins for Spear
  Goblins); known cards in the same runs 84.7 % right / 0.8 % wrong. The 43 labelled crops of cards outside the classes (Elixir Golem 13,
  Suspicious Bush 11, Goblin Giant 10, Golden Knight 8, Fire Spirit 1): 23 named before, 16 now.

### What changed
- unit_svm.decide_scores, the one rule for a track's crops: one crop needs p >= 0.8; two or more need the vote p >= 0.6 AND the newest crop on
  its own putting the same card first with p >= 0.5; crops older than 2.5 s against the newest do not vote. Wrong names are mostly
  inconsistent from crop to crop, a real card is not. Thresholds can be overridden in data/unit_svm/meta.json "decision".
- track_typing.apply_svm: the classifier alone names enemy tracks. No answer = type None (the older model's name is kept only as model_type
  in the guess; its coarse fields and group stay). Candidates of a refused answer are published at p <= 0.45, of a non-unit not at all,
  because crsim/fromstate.resolve_type takes candidates[0] as the name at p >= 0.5 (a refused best guess was right 49 % of the time).
- The classifier votes again on every fresh crop (SVM_REFRESH_S 0.3 s, on the typing worker, scores cached per crop), not only on the older
  model's eight calls. Skipped while the worker queue is half full.
- Classifier retrained (features v2): 24 x 5 x 5 colour bins per cell instead of 12 x 3 x 3, L2 3e-3 instead of 3e-4. Held-out runs: 86.1 % ->
  89.6 % per crop in the tool (trainer's own validation 85.5 % -> 90.2 %). Recall now: Barbarians 86 %, Bomber 84 %, Valkyrie 85 %, Goblins
  89 % (precision 77 %: Spear Goblins -> Goblins 31 is the largest confusion left), Goblin Brawler 81 %. One crop under the new rule: right
  85.7 %, wrong 2.2 %, unnamed 12.1 %; non-units named 4.3 %. HOG is now built with bincount. 0.83-0.94 ms per crop on this machine
  (idle), the rule itself 0.04 ms; TrackTyper.update + public with 7 enemy tracks, threaded: 0.3 ms median per frame.
  meta.json carries "features": a model trained with other features is refused at load (track_typing then runs the older model alone).

### Tried, measured, not adopted
- Opponent deck as a prior (classes the classifier itself named earlier in the match get a log-prior boost of 0.5 to 3.0): right 84.5 ->
  84.7-85.1 %, wrong 5.8 -> 5.9-6.3 % on the same replay. No gain, not added. The seen set came only from the labelled crops (sparser than
  live), so this is not the last word.
- Other unknown-card scores, all on or under the same right-vs-unknown curve as a plain probability threshold: max logit, top-2 margin,
  nearest-neighbour distance in PCA space (AUROC 0.56-0.79), HOG-only and colour-only models having to agree, an 'unknown' class trained on
  the 1,132 crops the labellers marked '?'. A hidden layer on 300 PCA components: 84.7 %, worse than the linear model.
- Keeping a name for a few seconds through unsure answers: +0.5 right, +0.7 wrong.

### Tests
tests/test_unit_svm.py (10: the rule, apply_svm, score caching, the re-vote between calls, load, speed); tests/test_track_typing.py: one
test now checks the names on units standing still (its walk slides the badges off a static picture, where 'unnamed' is the right answer).
Ran: test_unit_svm, test_track_typing, test_recorder_cycle2, test_recorder_cycle3, test_recorder_loop, test_recorder_speed, test_unit_types:
76 passed. The whole suite was not run.

### Not verified
- No live match; the recorder must be restarted to load the new model and rule.
- The saved crops of a track are seconds apart; live they are 0.35 s apart and look more alike, so 'the newest crop must agree' will remove
  fewer wrong names live than in this replay, and cost fewer right ones. The size of that difference is not measured.
- The colour bins and L2 were chosen on the same four folds the result is reported on (seven colour layouts, four L2 values tried); 89.6 % is somewhat optimistic.
- Labels are still one labeller per crop. The two guessed merges: I looked at 10 + 10 random crops of each pair and they show the same
  sprite (horned light-blue robot; purple-haired helmeted gunner), but no deploy banner was checked.
- Unknown cards: 16.9 % wrong names is for classes removed from THIS set of 19; a card that looks like a known one (a second goblin or
  skeleton card, a Mega Knight next to P.E.K.K.A) will still be named as it. 16 of 43 real 'other' crops still get a name.
- 16 % of real units are now unnamed (6.6 % before): what the planner does with them (candidate at <= 0.45 if the card is in the seen deck,
  else coarse class) was not measured. Non-units still carry a name 4.5 % of the time (tower / king art, death silhouettes).
- Track ids moving between units is a tracker fault (unit_types.UnitTrackBuilder); it was worked around here, not fixed.

## 2026-12-03 planner: defence on real states (still "engine": "shadow", never played live)
Question: is planner.py good enough to be the live engine. Method: tools/planner_failures.py replays the planner over 70 archived matches
(11,361 states at 1 per s, hands rebuilt from the card cycle) and compares what it does with the tower hp that was then lost;
tools/planner_matchups.py is the table 'enemy X at the bridge, 5 elixir' for the current deck (Knight, Bomber, Valkyrie, Arrows, Cannon,
Mini P.E.K.K.A, Battle Ram, Musketeer; state/deck_applied.json is stale).
Found (before): of 249 episodes with >= 150 hp lost in 6 s (212,784 hp), the planner never played in 77 (56,027 hp) although it had >= 3
elixir; in 31 of those its model predicted < 150 hp. wait_under_fire 383-391 states (two runs), unknown attacker ignored 257, Cannon as the
first answer to 15 of 27 enemy cards (Minion Horde and Baby Dragon included), hand without an air-hitter lost 610 / 400 hp to them.
Causes and fixes (backup state/backups/20261203-planner/):
- crsim/arena.py: crown towers hit instantly, so small units never arrived (lone Goblins logged 163 hp, model 44; Minions 200 vs 72). Now
  TOWER_ACQUIRE_S 0.5 and a flying shot (TOWER_PROJ_SPEED). The flat x0.6 on troop damage is replaced in the planner by TOWER_SOFT (first
  300 hp per tower full, the rest x0.45). tools/validate_arena.py --cal, 113 matches, our towers: bias -58 -> +5 hp, MAE 206 -> 212, r 0.58 -> 0.59.
- crsim/cards.py: untyped medium unit 650 hp / 110 dps -> 900 / 150 (lone untyped unit: logged 207 hp, model 141).
- crsim/fromstate.py: an untyped enemy track that has not moved for 3 s is a building (680 states); a tower of ours losing >= 40 hp/s for
  0.9 s with no enemy troop within 10 tiles gets a small unseen attacker (133 states; mean 201 hp followed; the planner played in 23).
- planner.py: reserve weight 1.1 instead of 3.0 when waiting is predicted to cost >= 150 hp (answers scored -5..-7 with the attacker at
  the tower); no 'better later' hold when an attacker is within 2.5 s of a tower; the keep-elixir-for-a-building penalty only while a pull
  tile exists; pull preference only for real pulls of building-targeters; buildings / ground-only troops not offered against flyers,
  except a tank (>= 700 hp) as a decoy; a hand card with no sim data is treated as an unnamed card instead of being skipped for ever.
After: never-answered episodes 77 -> 50 (56,027 -> 30,470 hp; model-blind 31 -> 13); wait_under_fire 261 states; wait_enemy_at_tower
300 -> 186; unknown_ignored 257 -> 171; plays 24 % -> 29 % of states; all-typed enemy on our half and a troop affordable: plays in 36 % -> 47 %.
Worse: overcommit 74-80 -> 109 states, elixir < 1 after a play 18-19 % -> 22 %, single_vs_swarm 35 -> 43, wrong_air 13-20 -> 29.
Matchup table (54 rows, tower hp lost summed): 4,099 -> 2,491; rows >= 400 hp lost 3 -> 1 (Balloon with no air-hitter in hand, 1,350).
Unknown attacker (no type, no coarse class): 4,992 hp, a card is always played, Cannon first in 26 rows; typed wrongly as Knight: 5,741 hp
(P.E.K.K.A 1,530, Balloon 1,350).
Self-play (honest judge, live deck, 100 matches per engine): before 87 % planner / 65 % advise; after 72 % / 58 %. The judge uses the same
arena, so it changed too: the OLD planner on the NEW arena scores 79 %, the new planner 72 % and 79 % in two identical runs (the 18 ms
budget makes runs differ). Ablations of each planner change gave 76-84 %. So self-play shows no difference either way at this sample
size. Current deck (Musketeer for Giant): planner 78 %, advise 59 %. tools/planner_logged.py (43 matches): planner WAIT in
swarm_no_arrows states 304 -> 242 of 573, weak_defence 180 -> 146 of 268; latency p50 8.8 ms, p99 15.5, max 31.7.
Tests: tests/test_planner_1203.py (17); with test_planner, test_arena, test_planner_live1127, test_round19: 68 pass. Whole suite not run.
NOT verified: nothing was played live; in the replay the board does not react to the planner's cards, so 'answered' means a card was
played, not that the tower was saved; the unseen-attacker and urgent rules have never seen a live frame; mistyped attackers are taken at
their word (no fix); the tower-lag numbers are fitted to our logs, not to game data; play.py was not changed and must be restarted to
load the new planner / crsim. New self-play deck "current" in tools/selfplay.py.

## 2026-12-03 card stats corrected in the simulator (from notes/card_stats_check.md)
Applied through data/card_facts.json 'sim.patch' (crsim/cards.py patch now also accepts hit_s and rng). Level 11 values:
Goblins 3 -> 4 bodies (wiki only); Skeleton Army 51 -> 81 damage per skeleton; Minions damage 117 -> 107, hit speed 1.0 -> 1.2 s, range
1.6 -> 2.5 (Supercell balance posts); Minion Horde range 1.6 -> 2.5 (its hit speed/damage left: the wiki contradicts itself); Wizard hp
720 -> 832 (wiki only). The other 40 discrepancies are a few percent each and were NOT applied. Backup state/backups/20261203-cardstats/.
tests/test_planner_1203.py: the tower-lag test no longer demands that the lag helps level-4 Minions (one volley lands either way at 1.2 s).
After: planner / arena / typing / recorder test files 104 passed. tools/planner_matchups.py --typing typed: 1 row with regret >= 250 hp
(Goblin Barrel with hand B, 375); worst absolute row is still Balloon with no air-hitter in hand (1350). The deck has ONE troop that hits
air (Musketeer) plus Arrows.

## 2026-12-04 overlay
New overlay.py (project root, `python overlay.py`): a borderless, topmost, colour-keyed tkinter window laid exactly over the game window
(same title rule as window.find_window; follows moves / resizes every 60 ms, hidden while the game is missing or minimised). It reads
state/latest.json 6 times a second and draws: a box around each unit (the 48 x 44 reference-px unit crop around the badge; enemy red,
friendly blue, dashed when stale) with its type or a yellow "?" and hp % when damaged; tower HP numbers (towers_abs, else %); hand card
names over the slots; the elixir reading left of the bar; a status line in the title bar. When the frame behind latest.json ("wall") is
older than 1.5 s: red frame + "NO DATA <age>"; when status is not ok: "RECORDER BLIND: <status> by <covering window>"; no boxes then.
Reference px are mapped through latest.json["layout"] (a pure-Python copy of layout.Layout.ref_to_frame, checked against it in the
tests), and like menu.ref_to_screen when there is no layout. Standard library only (no numpy / OpenCV import). Sends no input.
Verified on 2026-12-04, over a white tkinter test window (518 x 847), the game window was NOT open:
- extended style 0x80800a8 = LAYERED | TRANSPARENT | TOOLWINDOW | NOACTIVATE | TOPMOST.
- window.cover_points(test window) = [] (0 of 9), is_covered False, with the overlay drawing; WindowFromPoint on a 10 px grid: 4000 of
  4000 points owned by the test window, none by the overlay.
- capture: with --no-exclude an mss grab of the rectangle had 1021 red, 945-1064 blue and about 3950 non-white pixels in the client area
  (the drawings); with SetWindowDisplayAffinity(WDA_EXCLUDEFROMCAPTURE), which succeeded on this machine: 0 red, 0 non-white.
- click-through: one real SendInput left click on a pixel of a drawn box edge arrived in the test window (its handler logged it).
- focus: Tk makes its first window the foreground window when it is created; the overlay hands the foreground back at once (and
  re-checks every ~1.3 s). After that the foreground window was the test window before and after the click, after a move, a resize,
  a minimise and a restore; the overlay followed the rectangle exactly and hid while the window was minimised.
- reading: 328 atomic rewrites of a 14 kB state file at 10 Hz next to the overlay: 0 os.replace retries, 0 failed writes.
- CPU (time.process_time over the run, start-up of about 0.2 s included, while two other agents' Python jobs were loading the laptop):
  2.1 % of one core over 40 s of the moving demo, 2.4 % over 30 s following the 10 Hz writer, 1.5 % over 20 s showing NO DATA.
  Drawing updates canvas items in place; a rebuild of all items on every frame had cost 5.4-5.8 %.
- tests/test_overlay.py: 20 tests (mapping against menu.ref_to_screen and layout.Layout, partial / wrong files, staleness, draw list).
NOT verified: anything on the real game window (box and label placement over live units, the letterboxed layout on screen, legibility
on the arena; placement was only checked by rendering the draw list onto tests/fixtures/attacker_at_our_tower_211623_046.jpg); the
recorder running next to the overlay (cover_points / the mss grab were called from a test script, not from a live recorder run);
PrintWindow of the game with the overlay on top; whether Google Play Games' renderer behaves differently under a topmost layered window;
play.py / autopilot.py foreground checks with the overlay up; more than one monitor or a DPI scale other than this screen's; the
fallback when exclusion from capture fails (status line in the title bar only) was exercised in the tests, not on a machine where the
call fails. The overlay stays visible over a window that covers the game. Backups of README.md and this file: state/backups/20261204-overlay/.

## 2026-12-04 autopilot farm: chest reveal page, matchmaking wait, unknown-screen recovery, --upgrade-every
Asked for: open chests when they are on the screen, upgrade cards, come back from other tabs, farm without getting stuck.
Changed: clash_recorder/screens.py (new classes chest_reveal and matchmaking; nav_bar, find_close_x, recovery_target),
autopilot.py (chest taps, matchmaking wait, recovery taps on unknown screens, --upgrade-every / --upgrade-max-gold /
--upgrade-max-upgrades, a stopped autopilot never ticks again), clash_recorder/deckops.py (classify_page: the two new classes are
"busy"), dashboard.py (number field "Upgrade cards with gold every N matches", passed as --upgrade-every), data/screens/labels.json
(+ chest_reveal.png, matchmaking.png). New: tests/test_farm_1204.py (41 tests), tests/fixtures/chest_reveal_20261204.png,
chest_reveal_glow_20261126.png, chest_reveal_card_20261126.png, matchmaking_20261126.png, matchmaking_fading_home_20261127.png.
Backup of every edited file: state/backups/20261204-farm/.

Chest reveal. The user's snip data/screens/chest_reveal_user_20261204_raw.png (680x1198) holds the game area at x 15-659, y 45-1196
(644x1151; title bar above, a strip of another window left and right, 2 px of desktop below): that crop is the fixture
chest_reveal_20261204.png. state/autopilot_unknown already held two more real frames of the same page from 2026-11-26 16:14
(whole-window captures WITH the title bar and the Google Play Games sidebar): 161421 = the chest glowing white with 3 "?" coins left,
161424 = a "Valkyrie x2" reward card with NO coin row. So the coin row is not always there and the detector uses the background only:
warm pixels (hue 5-33, sat >= 150, val >= 110) share of the frame / the top band (y 40-150) / the floor band (y 690-850), thresholds
0.60 / 0.85 / 0.60. Measured: user snip 0.86 / 1.00 / 0.97, glow 0.75 / 1.00 / 0.95, reward card 0.79 / 1.00 / 0.77. Over the other
1,400 saved frames (state/ends, state/matches, state/audit_snaps, state/autopilot_unknown, state/deck_flow, data/screens*,
tests/fixtures, state/label_sheets) the largest frame share is 0.33 (a label sheet; best real game frame 0.30, the red-tile arena in
battle), so no other frame passes; sand arena and home frames are far below. The check sits after the battle HUD test. Coins (pale
gold, hue 14-30, sat 60-175, val >= 215, 30-66 px discs in y >= 740) are counted into details: 4 / 3 / 0 on the three frames.
Tap = first of (283,655), (283,700), (160,690), (410,690) whose 44 px box is >= 90 % floor colour and touches no coin: (283,655) on
the snip and the reward card, (410,690) on the glow frame (the glow covers the middle). Autopilot: one tap per 1.5 s, own budget of
30 taps per minute (not counted in --max-per-min), stop after 60 taps without the page changing; gem refusal, F9, foreground and
window checks as for every tap.

Matchmaking. "Searching for opponent" used to be unknown, so a search longer than 20 s stopped the farm. Now a wait class (red Cancel
button 110-200 x 45-110 px at y 540-760, tested last, only where the result was unknown; limit 300 s). Verified on the 8 such frames
in state/autopilot_unknown and on state/ends/20261127-163128_m6_after_grace.jpg (home fading into the search page). Cancel is never a
tap target.

Recovery on unknown screens. After 5 s of unknown, at most 3 taps 4 s apart (counter reset only by home or a battle), inside the
unchanged --unknown-timeout (20 s): the Battle tab when the bottom tab bar shows, tried at x 325, 295, 262; or a dialog's red close X
(only with --allow-unverified). Tab bar = slate blue (hue 98-116, sat 50-140) share of x 70-510, y 798-858, threshold 0.40. Measured:
46 of the 54 saved home / menu frames read 0.49-0.85; the other 8 are frames without a tab bar (full-screen level-up and card detail
pages, one old home capture, the user's button crop); battle, result, VS, reward, chest and matchmaking frames read <= 0.23.
find_close_x fires on none of the saved frames.

Farm routine. --upgrade-every N: on the home page, when N matches have finished since the last run (battle HUD on 3 consecutive ticks,
then home or the result page), the autopilot runs `tools/auto_upgrade.py --max-gold 1500 --max-upgrades 5 --go` as a child process and
waits (10 min at most). No second upgrade flow: the tool keeps its own gold cap, coin-button checks, state/game_lock, match gate and
F9, and goes back to home. With --dry-run the tool is run without --go (it lists, clicks nothing). Exit code 3 (refused) is retried
after the next match, 3 times at most; a "kill key" stop of the tool stops the autopilot.

Regression: old vs new classifier on 780 saved frames: 19 differ, all unknown -> matchmaking (12) or unknown -> chest_reveal (7).
Tests: tests/test_farm_1204.py 41 passed; tests/test_autopilot.py + tests/test_screens.py + tests/test_deckops.py 80 passed, 1 failed
(tests/test_screens.py::test_no_saved_frame_is_a_result_page_except_the_labelled_ones, already failing on 2026-12-03, see
state/_pytest_20261203.txt: four newer state/ends frames are result pages and are not in its allow-list).

NOT verified (nothing was clicked today; the game was closed, `python autopilot.py --once` said "game window not found"):
- that a tap on the floor advances the chest reveal, how many taps a chest needs, and what the page after the last reward looks like.
  The 2026-11-26 log shows a blue OK (read as result_ok at (237,805)) right before and right after that chest; no frame of it is saved.
- the chest tap points on a live window; the user's snip has no sidebar while the old captures have one, so the same reference x is a
  different spot of the game in the two layouts (both spots are bare floor on the saved frames).
- the close X detector: no saved frame shows a dialog with an X; it is synthetic-only and off without --allow-unverified.
- the recovery Battle-tab tap on a page that is really unknown: the tab bar measure is real, the unknown page in the tests is a
  Collection frame with the page greyed out. The hamburger-menu popup (state/autopilot_unknown/20261126-102747.png) dims the tab bar
  and is still unknown: nothing is tapped there.
- --upgrade-every end to end: the child-process call and the counting are tested with a fake tool; the tool itself was last run live
  on 2026-11-26.
- the dashboard field was not opened in a browser (only Supervisor._cmd is tested).
Not done on purpose: the home page's gold "Claim" button with a red badge (Pass Royale, top left, seen in two saved frames) is not
tapped: the page behind it is not saved and it sits next to paid tiers. No home frame shows a chest slot or a chest ready to open,
so there is no tap for that. No tower-troop page frame is saved, so that page is not recognised by name; it is left through the
Battle tab if it shows the tab bar or the blue menu background.
Seen while reading the logs, not changed: on 2026-11-27 00:16-03:54 the autopilot stopped 186 times with "tapped result_ok 4 times and
the game did not move on" on a window without the sidebar (state/probe_now.png, 650x1200, taskbar over its bottom edge); the cause is
unknown. --max-actions (200) also counts chest taps.

## 2026-12-04 card recognition (hand / menu card art, enemy troop classifier)
Nothing was run live; no input was sent to the game. Backup of every edited file: state/backups/20261204-cards/ (same relative paths; the four
removed exemplars are in exemplars/Mirror there). All card art came from files on disk, nothing was downloaded.

### A. Cards in the hand and in menus
Coverage (tools/hand_eval_labelled.py --coverage): the library has 136 pictures, 125 of them matchable cards (11 are tower troops / event art,
never offered). Of the 120 cards of data/cards_all.json, 114 are matchable; the 6 missing are the "Super ..." event cards. 22 library cards
are newer than cards_all.json. Not in the library at all: every evolution, every hero variant (tools/build_card_art.py skips -ev1 / -hero
files), and any card released after the library was built (2026-11-26); I could not list those from the data on disk.
79 of the 125 were checked on real crops (40 as hand crops, 72 as draft-pick crops); 46 have never been seen in any saved crop.

What was measured, on what:
- 264 hand-slot crops of state/unknown_cards, labelled by eye today (data/audit/hand_labels_20261204.json; shown beside the library art of
  the first guess, confirmed or renamed; one labeller): 216 one clear card of 24 cards, 30 not a card, 18 a card cut off-centre.
- 331 crops of exemplars/ (39 cards; 183 are auto_* crops whose label is the art matcher's own: checked by eye, 4 were wrong).
- 192 saved draft-pick crops (data/screens_draft/cards): 150 real cards of 73 different cards, 42 empty tiles; checked by eye.

| set | before | after |
|---|---|---|
| hand pipeline, exemplars with the crop's session removed (335 / 331 crops) | 310 right, 20 WRONG, 5 unnamed | 325 right, 0 wrong, 6 unnamed |
| hand pipeline, card seen for the first time (all its exemplars removed) | 279 right, 32 WRONG, 24 unnamed | 307 right, 0 wrong, 24 unnamed |
| hand pipeline, unknown_cards clear cards (216) | 210 right, 0 wrong, 6 unnamed | 212 right, 0 wrong, 4 unnamed |
| unknown_cards not-a-card (30) | 3 named (1 Mega Minion, 2 '_emote', which is not a card class) | 0 named as a card |
| art matcher alone, greyed crops (297) | 280 right, 4 wrong | 280 right, 0 wrong |
| menu matcher, draft crops (150 cards) | 148 right, 0 wrong, 2 unnamed (both Bandit) | Bandit held-out crop named (0.99); the other was used to build the picture |

Causes found and fixed:
1. identify.Identifier named a card it had NO exemplar of as another card with the same cost digit (greyed Hog Rider, Battle Ram, Electro
   Wizard, Hunter, Goblin Hut ... -> Mini P.E.K.K.A, score 0.61-0.77), and the art matcher was then never asked, so the card was never
   learned. min_score 0.6 -> 0.8. The exemplar path alone now names fewer crops (session removed: 141 -> 114 of 331) and what it leaves goes
   to the art matcher (a few ms, once per new slot picture, on its worker thread).
2. Four self-learned exemplars in exemplars/Mirror were greyed Archers (2) and Mini P.E.K.K.A (2) cut off-centre: the flat Mirror picture
   won the grey match at 0.71-0.74. Removed; handart.GREY_STRICT makes a greyed crop need 0.85 to be called Mirror.
3. Goblin Hut: the library said 5 elixir (2023 data), the game prints 4 (read on real crops; data/card_facts.json also says 4). A coloured
   Goblin Hut lost 0.25 of its score and analyze.cost_checked dropped the name. Manifest fixed; kept on a rebuild (COST_FIXES).
4. Bandit: the library picture (black hood) is not the game's current one (green hood): both saved draft crops scored 0.49. New
   tools/build_alt_art.py rebuilds a library-frame picture from a draft crop (geometry = medians of 147 fitted crops) and lists it under
   "alt_files"; cardart / handart load it as a second template of the same card. Check of the method on 19 other cards (library file
   replaced by a rebuilt one): 240 of 263 real hand crops named, same as with the library art, 0 wrong; menu matcher 25 of 25.
Confusions looked for: no wrong name between two real cards was found after the fixes. Greyed cards: 280 / 297, the rest unnamed. No crop of
an evolution, hero or champion-ability look exists on disk, so those are untested. The art window excludes the frame, so level frames do
not enter the match (not tested separately).
Tests: tests/test_handart.py +9, tests/test_cardart.py +2; tests/test_hand_exemplars.py::test_session_leave_one_out... rewritten: it
asserted that the exemplar path ALONE names >= 85 %, which the old threshold reached only by also giving wrong names; it now asserts
0 wrong, >= 70 % alone and >= 95 % with the art fallback.

Not verified / not fixed (hand):
- The exemplar threshold 0.8 is the lowest value with 0 wrong on these same crops (0.75 left 1-6 wrong), so 0 wrong is in-sample.
- The SELECTED card (raised and enlarged in the hand) is unnamed: 6 of the 216 crops (Minions, Giant, Arrows, Mini P.E.K.K.A). Not fixed.
- Cards cut off-centre (sliding in): 18 of 18 unnamed by the art matcher (retried later by HandNamer; not measured live).
- Mirror: no real Mirror crop on disk; its library cost (1) is wrong by design of the card; untouched.
- Spirit Empress: manifest 6 elixir, card_facts 3; no crop to decide. 46 library cards never seen: any of them may have an outdated picture
  like the Bandit (1 of 73 seen cards had).
- cardart loads data/card_art/ronin.png (253 x 312, the only file not 150 x 180) without resizing it; left as it was, no Ronin crop to test.

### B. Troops on the battlefield: the model was NOT changed (19 classes, same weights)
- Yesterday's figures reproduce (tools/eval_unit_svm.py --loco, 5,026 crops, 4 folds of whole runs, 4,435 linked): per crop 89.6 %;
  instant right / wrong / unnamed 82.9 / 1.3 / 15.8 %, name right when given 98.4 %, non-units named 4.2 %; unknown cards (classes left
  out) named wrong 16.8 %.
- Crops per card (labelled, after the trainer's merges; matches in brackets): Minions 529 (16), Skeletons 494 (21), Spear Goblins 374 (20),
  Mini P.E.K.K.A 325 (29), Knight 321 (19), Archers 275 (18), Barbarians 242 (11), Giant 210 (14), Goblins 182 (14), Valkyrie 162 (18),
  Musketeer 134 (11), Bomber 129 (18), P.E.K.K.A 107 (4), Battle Ram 91 (9), Goblin Hut 82 (10), Tombstone 53 (11), Goblin Brawler 41 (4),
  Cannon 34 (4), Goblin Cage 17 (4); not_a_unit 1,273 (39). Outside the classes: Elixir Golem 37 (2 matches), Executioner 23 (1), dark
  horned knight 15 (1), Suspicious Bush 11 (1), Goblin Giant 10 (1), Golem 9 (1), Golden Knight 8 (1), Bomb Tower 6 (1), Witch 5 (1),
  Dart Goblin 5 (1), Fire Spirit 1. No card outside the 19 has crops in three matches, so none can be trained and held out by match:
  no class was added. data/unit_sprites holds only real crops of the same cards, no sprite art to build classes from.
- New labels: data/audit/unit_labels_20261204.json, 179 of the 313 wide crops of three level-11 draft matches (203539_m1, 115906_m1,
  120013_m1), by eye, one labeller; 87 are cards outside the classes. The 8,091 other unlabelled crops (30 runs) were clustered and looked
  at on montage sheets: they show the same 19 cards (bot opponents), so labelling them would not add classes.
- tools/train_unit_svm.py and eval_unit_svm.py: a class now also needs crops in >= 3 matches (--min-matches), otherwise the new label file
  would have made Elixir Golem / Executioner / dark horned knight classes on the next retrain without any held-out check. With the new
  file both tools read 5,205 labels and still give the same 19 classes.
- Tried: training with the new labels (same 4 folds for the old 5,026 crops, the two new runs as extra folds). Old set: per crop 89.8 ->
  90.5 %, instant 83.2 / 1.3 / 15.5 -> 82.8 / 1.0 / 16.2, right when named 98.4 -> 98.8 %, the 43 old 'other' crops named 39.5 -> 23.3 %
  (one crop each), the 87 new 'other' crops named 25.3 -> 23.0 % when held out. Fewer wrong names, 0.4 points fewer right ones; the
  leave-classes-out test was not run for it, so the model in data/unit_svm was NOT retrained. Two further runs (confident predictions on
  unlabelled crops as extra training data; unsure unlabelled crops as 'other') were started and stopped before they finished: no result.
- Time per crop: unchanged code and weights. 1.1-1.8 ms measured today with other programs using the CPU (yesterday 0.83-0.94 ms idle).
- New doubt about a class name: in the draft matches a second large horned unit appears, navy with pink horns and a sword (15 crops,
  labelled 'Dark horned knight'), which looks like the real P.E.K.K.A. The light-blue horned robot the model calls P.E.K.K.A (107 crops,
  called Mega Knight by one labeller) may therefore be the Mega Knight. No deploy banner settles it. Not changed.

### What the owner would need to record
- Hand: one screenshot of the hand with each evolution / hero card, with a selected (raised) card, and with a Mirror; a draft or collection
  screenshot of any of the 46 never-seen cards.
- Troops: matches against opponents who play other cards (draft mode gave 7 cards outside the classes in 3 matches). A card needs about 30 crops in at
  least 3 matches, then labelling. A deploy banner frame of the light-blue horned robot.

## 2026-12-04 live match 20261204-154032 (owner's complaints, checked against the logs)

Match played in friendly mode with the rule brain (engine "shadow"), window 650x1200 without sidebar. Findings from exec_log.jsonl x units.jsonl:

- **Arrows late.** 3 defensive casts. Predicted hit 1.22-1.32 s after the decision; enemies actually vanished 1.7-1.9 s (cast 1), ~2.0-2.4 s
  (cast 3, the two leading Goblins walked out and survived) and cast 2 missed all three Spear Goblins (aim y 333, they were at y 396-427
  two seconds later). Fix: `advise.SPELL_EXTRA_S = {"Arrows": 0.75}` added to `spell_travel_s`. Three casts only; not re-measured live.
- **"Cannon behind the tower".** Two plays were `card: null` "unnamed card (cost read 3) as a generic troop behind the tower", each right after a
  play from that slot (the new card had just slid in). By cost and hand it was most likely the Cannon (not proven: no crop saved). Fix:
  `advise.cycle_hand` names an unnamed card from the hand cycle (same card if no play was planned from the slot in 3 s; else the only out-of-hand
  card with that read cost; with the whole queue known, the oldest one). Never guesses without a read cost.
- **Cannon spent before the Giant.** Cannon went down vs Goblins at 51 s and 94 s; the Giant then took the left tower 88 % -> 16 % with no building
  in hand. Fix: `cardlogic.OPP_BUILDING_TARGETERS` (set each tick from opponent.deck.seen) gives a defensive building -4.0 against a group with no
  building-targeter/tank once the opponent has shown one. Soft: the building is still played when nothing else answers.
- **Names blinking.** 22 of 54 enemy tracks changed name; typical "Giant x3 > ? x2 > Giant x5". `_merge_guess` returned every classifier answer
  unchanged. Fix: a refused vote whose best candidate is still the old name keeps the name. Tracks that jump between units (track 12:
  Musketeer > Mini P.E.K.K.A > Spear Goblins > Goblins in 24 s) are NOT fixed.
- **Own troops misnamed** (not fixed): friendly units are named by a model with no friendly crops ("Cannon" 461 of 863 rows; Valkyrie and Battle
  Ram never named). play.py now writes state/plan.json (card, target, time): typing friendly tracks from it is the obvious next step.
- The first Cannon (13 s, "Giant in the left lane") landed where aimed (badge at ref (242,425) for aim (258,467)), but that "Giant" was
  probably Goblins mistyped (three "Giants" at once at 7 s).

Tests: tests/test_live_1204.py (7). Backups: state/backups/20261204-live1/. Nothing here has been run live yet.

## 2026-12-04 run 20261204-162636 (5 matches, 160 plays): reserve gate, spell chip value, P.E.K.K.A data

Full per-match analysis: notes/match_analysis_20261204_162636.txt. Recorder healthy (one 0.7 s gap; PrintWindow cover fallback worked on the
real game window). Our towers lost 38.9 hp/s when the elixir 3 s earlier was <= 3.1 (46 % of the time) and 13.8 hp/s otherwise.

- **Round 21 reserve gate** (`advise.r21_reserve_gate`, last step of `advise.advise`; the old body is `_advise_r20`). An optional play (no enemy
  at/past THREAT_Y, no tower losing hp, not at the cap, not a crown-tower finisher) must leave 2 elixir (1 in double elixir). On today's logged
  plays it would have held 9 of 160 (Knight 3.0 -> 0.0 behind a Battle Ram x3, Arrows 3.4 -> 0.4 on units still on their side x2 ...).
  A reserve of 3 would have held 21 but broke 10 older tests that deliberately push at 6-7 elixir, so 2 was kept. This is a small change:
  most low-elixir time comes from defence plays, which the gate does not touch. Not run live.
- **Arrows on Barbarians / Valkyrie** (m1 140 s "value 4.5", 167 s "value 7.0"): `cardlogic.unit_stake` counted partial damage in full. It now
  discounts a unit a small spell does not kill to 35 % (same as advise.unit_stake round 20).
- **Cannon "hard counter of P.E.K.K.A"** (3 plays): removed Cannon from P.E.K.K.A's hard_counters in data/cards_knowledge/ground_troops.json.
  Mini P.E.K.K.A keeps Cannon (a fair trade with the tower's help); my earlier note calling that wrong was itself wrong.
- `OPP_BUILDING_TARGETERS` now includes Battle Ram (two of today's opponents used it).
- NOT addressed: the bot's Arrows are level 1 in data/account_levels.json (2026-11-25; may be stale) against an assumed enemy level 4;
  cardlogic values spells at equal levels, so Arrows on Archers is counted as a kill when it may not be.

Tests: tests/test_live_1204.py (11). Full suite 1365 passed, the 12 known failures. Backups: state/backups/20261204-live2/.

- 2026-12-04 reward page: the purple reward page (card or gold after a chest) was recognised (85 % purple, conf 1.0) but sat in autopilot.UNVERIFIED, so it was only tapped with --allow-unverified. Real frame saved (tests/fixtures/reward_card_fireball_20261204.png); UNVERIFIED is now empty and the tap at ref (262, 760) is bare floor with no gem. Not yet seen tapping it live.

- 2026-12-04 reward rows: autopilot log 17:18 shows six reward-page taps, then 'skip: reward_screen rate limit 6/min' with the Gold x1600 page still up. reward_screen now has its own budget (30/min), a 1.5 s cooldown and a same-screen limit of 40 (was the shared 6/min, 4 s, 4). Gold frame saved as tests/fixtures/reward_gold_20261204.png (reads reward_screen 1.0). Not seen live yet. Noted, not fixed: between reward pages one frame reads in_battle ('elixir icon magenta 100%').

## 2026-12-04 round 22: lane priority (runs 172246, 172639, 183209; 6 matches, 196 plays)
- 8 plays went to the lane with 0-1 enemy units while 2-4 were across the bridge in the other (183209_m3 163 s, 179 s, 183 s; 183209_m1 170 s; 172639_m1 110 s, 174 s).
- `advise.r22_lane_priority`: when the other lane has 2+ more units (or 2+ against at most one, worth more) and no defence of ours, the rules run again without the small lane's units. Buildings, tower-finishing spells and a lane whose tower is being hit are left alone. Switch: `R22_GATE`.
- Not fixed: with 3+ enemies on our half the bank was under 2 elixir in 44 of 201 rows (183209_m3: 21 of 63). Dead-slot fallback plays (Battle Ram / Valkyrie "unplayed for 45-55 s") spend 4 at 6 elixir shortly before pushes.
- Recorder: no gap over 0.6 s in the 6 matches. Tests: 1370 passed, the 12 known failures. Not seen live.
- Timer fallback (play.py): 25 of 243 plays in the six matches, 23 of them at 5.5-6.6 elixir. `FALLBACK_SPARE` 2 -> 4, new `FALLBACK_GAP_S` 20 (was 10). Tests: 1371 passed, the 12 known failures. Not seen live.

## 2026-12-04 run 191820 (11 matches after rounds 22 + fallback change: 7 wins, 2 losses, 2 unread; m1 was a 0-3 loss)
- Timer fallback plays 10 of 325 (before: 25 of 243). Round 22 never fired; the 14 "wrong side" flags of the script were mostly middle placements.
- m1 29-78 s: toast 'New notification' (Windows.UI.Core.CoreWindow) held the foreground, 7 focus attempts failed, nothing played for 49 s at 10 elixir, left tower 2002 -> 0. play.py: after a failed focus attempt, plays go out when `backend.game_uncovered(hwnd)` (new in inputs.py: no other window on the nine sample points). Log event `play_unfocused`.
- Support plays: 6 of 13 'round 18 support' went out at 2.9-4.5 elixir. `advise.r23_support_gate`: a support card leaves 2.5 (2 in double) and is held while enemy units are across the bridge in the other lane; a support in the attacked lane is untouched. Switch `R23_GATE`.
- Still open: with 3+ enemies on our half the bank was under 2 in 177 of 550 rows (m10 69/159, m11 38/115, m4 35/83).
- Tests: 1373 passed, the 12 known failures. Not seen live.

## 2026-12-05 overnight run (20:29-09:47, 228 matches: 69 wins, 93 losses, 66 unread of which 46 were 0-3 losses)
- Win rate by hour: about 45% until 03:00, about 20% after 04:00. Executor timings and recorder frame gaps did not change.
- Cause: `archive_after_match` ran inside the capture loop and read the whole of timeline.jsonl + units.jsonl + exec_log.jsonl (500 MB by morning) after every match. Delay from the first in-battle frame to the recorder's match start: median 0.2-2.9 s at 22:00-23:00, 13 s at 03:00, 23 s at 09:00 (max 43 s). The bot joined every match that late.
- Fix: `archive._read_match_tail` reads the match from the end of each file (0.12 s for the latest match against 14.3 s; record counts identical to the stored summaries for m1, m100, m220), exec_log tail 16 MB, and the recorder calls `archive_after_match_async` (background thread).
- Autopilot: nine stops on "unrecognised screen for 20s" right after a Play Again tap. Farm mode now waits `FARM_UNKNOWN_S` = 180 s (a covered window keeps 20 s). `state/autopilot_unknown` now keeps the newest 40 frames (it had been full since 2026-11-26, so none of last night's screens were saved).
- Focus: `play_unfocused` fired twice; 37 focus failures, all the 'New notification' toast.
- tools/sim.py: cost lookup no longer fails on cards missing from cards.json.
- Not seen live.

## 2026-12-05 round 24: learned matchups, and what the delay numbers say
- Delay, measured on 848 pushes in the 100 matches before 03:00: with 4+ elixir the first answer came 0.6 s after the crossing (median), p90 3.8 s; slow answers did not lose more tower than fast ones (215 against 265 hp). Executor timings: state age 55 ms, decision 3 ms, drag 350 ms. The delay that cost matches was the late join (fixed above).
- Troop naming on 46 sampled matches: 16% of tracks never named, 39% of sightings unnamed, time to first name p50 0.35 s / p90 2.8 s. The classifier's refused top guess matched the later name in 40-52% of frames, so lowering the threshold would add wrong names. Left as is.
- `tools/learn_matchups.py` -> `data/learned_matchups.json`: 1294 push episodes from 364 archived matches; lane tower health lost in 20 s by our first answer card. Barbarians: Valkyrie 315 (n 35), Knight 476, Cannon 543 (n 76, the most used), Bomber 731, Musketeer 741. Mini P.E.K.K.A: Musketeer 232, Valkyrie 334, Knight 377, Bomber 589, Cannon 613. Giant: Cannon 500, Bomber 784, Valkyrie 1011.
- The base rules pick Valkyrie against Barbarians; the round 18 duel then swaps to Cannon ("destroys 100%, survives") or Bomber. `advise.r24_learned_gate`: when the planned first answer lost 150+ hp more (and 1/0.7 times more) than an affordable card in hand, both with 8+ episodes, the rules run again without the cards the best one clearly beats. Switch `R24_GATE`.
- Tests: 1376 passed, the 12 known failures. Not seen live. Re-run `python tools/learn_matchups.py` after more matches to refresh the table.

## 2026-12-05 (second pass): tower princess, PC load, placement
- Enemy tower princess read as a troop: in 38 sampled overnight matches 2502 enemy detections sat inside the enemy tower boxes, 235 named "Musketeer". They flicker (track 1.4 s median, then gone > 1 s, back at the same pixel), so the 3 s stillness clock of `GhostFilter` restarted. Now a spot that was dropped once, or seen a second time within 90 s, is remembered for the match (`GHOST_SPOT_PX`, `GHOST_RETURN_S`), stillness limit 2 s, and the recorder publishes no troop name for an enemy unit while it is inside an enemy tower box. Replay on the sample: 2144 -> 1248 detections published (now unnamed), 0 of 40158 detections outside the boxes dropped.
- PC load overnight: the recorder console shows 55-69 s pauses after each match by 09:50 (the whole-history read; fixed earlier today, it also parsed about 480 MB of JSON into memory every match). Added `clash_recorder/logrot.py`: at process start timeline / units / events over 64 MB, exec_log over 64 MB, planner_shadow over 32 MB and the console logs over 5 MB move to `<name>.old`.
- Placement (870 first answers overnight, lane tower loss in 20 s): Knight dropped at y 470-520: 160 (n 66), at y 560+: 633 (n 16); Valkyrie within 80 px of the deepest attacker 110 (n 42), 80-160 px behind 325 (n 90), 560+ 1009 (n 18); Mini P.E.K.K.A within 80 px 284 (n 75), 80-160 px 547 (n 55); Bomber 560+ 520 (n 109), 470-520 173 (n 10); Musketeer 160+ px behind 907 (n 16). `advise.r25_meet_gate`: the first troop answer lands at most 70 px (melee) or 0.9 x range (ranged) behind the deepest attacker, not above y 470, never on a tower tile, never further back than the rules chose. Switch `R25_GATE`. The y buckets come from screen drop points converted with an assumed scale of 1.318; the loss numbers are correlations (a card dropped at the tower is also a late card).
- Not seen live.

## 2026-12-05 round 26: attack more, into the open lane (359 Battle Ram plays, 360 archived matches)
- Enemy lane tower health lost in 25 s after a ram / ours in the same 25 s: our elixir 6-7: 807 / 192 (n 139); 7-8: 833 / 316 (n 119); 8-9: 635 / 194 (n 75); 9+: 609 / 325 (n 26).
- Lane with no enemy unit on their side: 868 (n 271); lane with defenders while the other was empty: 460 (n 68).
- Support within 6 s: Bomber 946 (n 81), Valkyrie 849 (n 16), none 766 (n 129), Cannon 760, Musketeer 747, Knight 720, Arrows 568.
- By reason: tempo 1037 / 880, starvation 832, fallback 642, counter-push 537, at the cap 670, behind on crowns 327, "punish: the opponent is drained" 237 (n 17).
- Opponent elixir, counted offline (5 at the start, regeneration, minus typed deploys): 0-2: 795, 2-4: 632, 4-6: 881, 6-8: 678, 8-10: 806. No relation to the damage, so no rule was built on it.
- About one ram per match. Changes, for Battle Ram only (`R26_FAST_WC`): starvation clock 40 -> 30 s, tempo spare 3 -> 2 (goes at 6 elixir), tempo gap 20 -> 15 s; support ranking puts ranged splash first; `r26_open_lane` moves a win condition to the other lane when its lane has enemy units on their side and the other has none (not when the other lane is being attacked or its tower is down). Switch `R26_GATE`. Giant / Hog Rider rules unchanged (no data).
- Tests: 1380 passed + the 12 known failures; test_recorder_speed failed once under load and passes alone. Not seen live.

## 2026-12-05 (d) - attack by what the opponent just played

Measured on the overnight data (359 Battle Ram plays, 447 enemy deploys replayed):
- Enemy plays named when charged: 69 %. Named within a few seconds after: +11 %. Never named: about 21 %. Spells are not seen at all.
- Ram damage in 25 s: 965 when the opponent played nothing in the last 10 s, 608 after they played 6+ elixir,
  391-464 when they had just played in the ram's lane, 887 when they had not.

Changes:
- `opponent.py`: `_retype` corrects a play's cost once its troop is named (81 % named after replay); snapshot gains `recent` (last 15 s of plays) and `retyped`.
- `advise.py` round 27: the ram switches lane when the opponent played only in its lane in the last 10 s; otherwise it waits for 8 s
  without an enemy play (at most 10 s, never at 9+ elixir). Defence plays are never held.
- Tests: two in `tests/test_live_1204.py`.

Not seen in a live game yet. Recognition is not perfect and cannot be made so from the screen alone.

## 2026-12-05 (e) - opponent elixir in the panel, recogniser retrained on the new games

- Panel: "Their elixir (beta)" row (estimate, low-high range, last card seen, cost, seconds ago). `dashboard.py` read a key that
  never existed (`elixir_mid`), so the value was always empty before.
- 1,751 crops from the matches of 2026-12-04 put on sheets (1,050 the classifier was unsure of, the rest spread over its classes) and
  labelled by eye: 1,077 named, 674 not identifiable (deploy clock, explosion, crowd). Labels: `data/audit/unit_labels_20261205.json`.
- Old model on those 1,077 (never seen): 71.5 % right; names a real troop correctly at p >= 0.8 on 54 %, precision 95 %.
- Retrained (same model type, 6,282 labels), whole runs held out: on the new games 84 % right, real troops named 72 %, precision 96 %.
  All data: 88 % right; p >= 0.9 covers 81 % at 95 %.
- A one-hidden-layer net on the same features was tried: troops named 79 % but precision 92 %. Not used.
- Not recognised at all: cards with too few crops (Wizard 8, Inferno Tower 7, Tesla 2) and every spell.

## 2026-12-05 (f) - live slump at 1300 trophies: new cards, recogniser rebuilt, finish the damaged tower

Live run 20261205-123725 (21 matches with this morning's changes): 4 wins, 12 losses, 5 unread. Elixir, lag and plays per match were the
same as overnight. What differed:
- 45 % of enemy unit sightings had no name (37 % overnight); unnamed attackers were in the lane in 30 of 31 windows where a tower lost
  600+ hp in 12 s. The arena is new (wooden floor) but the floor costs little: a model that never saw it still names Barbarians 94 %,
  Mini P.E.K.K.A 84 %. The loss is three cards common here that it had not learned: Wizard 0 %, Fire Spirit 0 %, Skeleton Dragons 31 %
  (16 % of the enemy troops). Skeleton Dragons fly; named "Skeletons" or unnamed they were answered with ground troops.
- Damage was spread: 1.0-1.5 towers of damage dealt won 80 % when on one tower (n 20) and 19 % when split (n 27); 24 of 79 lost
  matches with no tower taken left an enemy tower at 20 % or less.

Changes:
- Labels: +2,400 random crops of 2026-12-04 and +1,800 of the wooden arena, by eye (3,029 named, 1,171 not identifiable). 9,311 in all.
- Recogniser: a second model (one hidden layer, same features) averaged with the first; classes + Wizard, Skeleton Dragons, Fire Spirit.
  Whole runs held out (8,091 labels), names at p >= 0.8: troops named right 86.2 -> 90.1 %, precision 96.0 -> 95.0 %; random sample of
  the grass games 89.6 -> 93.1 % at 97.9 %. Wooden arena, odd matches held out: 91.5 % at 98.5 % (the model shipped at noon: 67 %).
  Unlabelled wooden-arena crops the model is unsure of: 26 % -> 12 %. 3 ms per crop.
- Tried and not used: extra colour/thumbnail features (same accuracy, lower precision); removing floor-coloured pixels (+3 points only
  on an arena never trained on).
- `track_typing`: a named enemy keeps its name through 4 refused votes (about 1.2 s); a decoration vote still drops it at once.
  Gaps inside a named track came back with the same name 793 times and another 257 times.
- `advise` round 28: a win condition goes to the enemy tower at 85 % or less and 10 points under the other, unless their push or a
  building of theirs is in that lane. `cards.json`: Skeleton Dragons.
- `opponent`: Goblin Hut spear goblins and the Goblin Cage's Brawler are not charged as cards (60 matches replayed: plays the opponent
  could not afford 82 -> 75).
- `recorder`: the "covered by" console line no longer raises on window titles outside the code page.
- `tools/train_unit_svm.py --no-validate` trains without the 45-minute folds.

Not seen live. Spells are still invisible; Goblins / Spear Goblins are mostly not told apart, by the labellers either.

## 2026-12-05 (g) - overspending on defence, the pocket, P.E.K.K.A overcharge

From the user's watching (overdefends, broke when the ram comes, never uses the pocket, opponent counter overprices) and the 31 live
matches of today:
- Elixir played in the 10 s around an attack, by the attack's cost: 0-2 -> 7.0, 2.5-4 -> 7.0, 4.5-6 -> 8.2, 7+ -> 8.0 (205 attacks).
- When an enemy Battle Ram crossed (37): our answer came 0.35 s BEFORE the crossing at the median, but we held 3.1 elixir and under 3
  in 32 %; the hold reason then was "nothing affordable". The late ram defence is the empty bank, not the reaction.
- Opponent model: 7 of 14 plays named P.E.K.K.A were more than they could hold.

Changes:
- `advise` round 29 (budget): a further defensive card in a lane is held while the lane already got the attack's value + 1 in the
  last 10 s. Off at 9+ elixir, for attacks worth 7+, under 40 % tower, and when our defenders are gone with attackers on the tower.
  Estimate from the play log (threat values read from the play reasons): 230 of 617 defensive plays held, about 22 elixir a match.
- `advise` round 30 (pocket): with an enemy princess tower down, a win condition sent down that lane is placed 5 tiles past the
  river. The depth of the pocket was not found in any source and is not measured; a refused placement (card still in hand, elixir
  not spent) turns the rule off for the match.
- `opponent`: a P.E.K.K.A they cannot afford is charged as a Mini P.E.K.K.A (unaffordable plays over today's matches 38 -> 32).

Could not be replayed offline: saved matches do not hold the hand's card names, so the advisor cannot be re-run on them.
Not looked at: the tower hit-point reading ("slightly off"). First live match on the new recogniser: 78 % of enemy sightings named
(55 % before), 83 % after the first half second.

## 2026-12-07 enemy unit naming (classifier retrain + late-named deploys)
- archive.backfill_deploy_names: an unnamed enemy_deploy in the ARCHIVED events gets the name its troops (born within 1 s of t+1 s,
  60 px) carried in units.jsonl over the next 8 s (>= 2 sightings); card_live None, named_late True. Last 40 matches: unnamed deploys
  67.2 % -> 26.6 %; on live-named deploys the rule agreed with the live name 150 of 165. state/events.jsonl and matches already archived
  are not rewritten.
- data/unit_svm retrained (tools/train_unit_svm.py --no-validate): new class Inferno Tower (35 crops, 5 matches), +54 Goblin Brawler crops
  from the desert arena, 'Goblin Giant' merged into Goblin Brawler, 2 'Tesla' sheet labels overridden (data/audit/unit_labels_20261207.json,
  "override": true). Held out by run, same 7,462 unit crops: named right 86.5 -> 87.0 %, wrong 2.9 -> 2.7 %; Inferno 97 % right, 0 wrong.
  Runs 20261205-185706, 20261206-005805/015107/095721 were never labelled (test): crop-level named share 68.9 -> 69.0 %.
- Not added (fewer than 3 matches or unsure identity): Elixir Golem, the blue winged unit (2 matches), Ice Wizard (1), Bomb Tower, draft
  level-11 cards. No enemy crop of Hog Rider / Prince / Baby Dragon / Mega Knight / Goblin Barrel was found. Friendly crops are never
  saved, so own plays give no labels. Red-tinted units are the death flash (labelled 'dying' = not_a_unit) and were left that way.
- The trainer stores features as float16 and standardises in place (it needed ~6 GB before).

## 2026-12-17 enemy troop recogniser: labels of the lava arena

Measured on the 12 live matches of run 20261217-161455 (6 won, 6 lost, about 1800 trophies):
- Own hand: 316 of 321 plays carried a card name.
- Enemy troops: 38 % of sightings had no name; 27.5 % of the 1,107 tracks never got one; of the tracks that lived 3 s or longer 46 % changed name.
  About half of the unnamed sightings in long tracks are decoration the classifier refused on purpose (no candidates); the rest are real troops.
- The shipped model, crop by crop, on the 2,906 saved crops: troop named at p >= 0.9 on 63 %, decoration 20 %, unsure 17 %. Four full sheets of its
  confident guesses checked by eye: 185 of 188 right. Unsure crops are mostly real troops under a deploy clock, an explosion or another unit, and
  troops on the orange lava floor guessed as Giant.
- One class is misnamed in the training data itself: the light-blue robot with dark-red horns and large fists is called "P.E.K.K.A". Our own
  P.E.K.K.A and Mini P.E.K.K.A crops (named from the card played) are both dark slate with cyan horns, so it is a third card. Not renamed: its
  identity is not established (notes/unknown_troops_20261217.jpg, row A).

Change: 411 crops labelled by eye (data/audit/unit_labels_20261217.json) and 1,763 confident guesses added for training only
(unit_late_names_20261217_confident.json); same model type, same 28 classes.
Held out: matches 7-13 and the two evening runs (1,752 crops), model trained without them: crops with no answer 15.9 % -> 13.0 %, troop named
65.5 % -> 67.2 %; where the old model was very sure (1,219 crops) the new one gives another name 10 times and no answer 31 times. On the 211
by-eye troop labels of those matches (half of them picked because the old model was unsure, so this favours the new one): right 118 -> 167,
unnamed 87 -> 32, wrong 6 -> 12. A small gain, not a large one.
Not done: new classes (Ram Rider 3 crops, Baby Dragon 1, others unnamed), the name-holding rule (HOLD_VOTES was already tuned on gaps).
tests/test_unit_svm.py::test_the_saved_model_loads_and_reports_its_validation failed before this change too (the stored report of 2026-12-12 has
no "accuracy" key).

## 2026-12-17/18 night: phantom enemies, what recognition is worth, patient opponents (simulator; nothing seen in the game)

- Recorder (commit 4a8b707): enemy tracks the classifier calls decoration for 1.5 s without a break are dropped. Before, crsim.fromstate made a
  generic enemy unit of each (11 % of fresh enemy sightings, 19 % of frames; one beside our king tower from 174 s on in about half the matches).
- What recognition is worth to the live model (OPP_BOT=human, +2 levels, SP_REAL=1, 300 matches, same seeds; SP_TYPING / SP_DROPOUT / SP_NEVER
  in tools/selfplay.py): share of enemy troops named 25 % -> 173 wins, 60 % (the default) -> 180, 100 % -> 182, 100 % and no missed badge -> 182.
  The model hardly uses card names; the simulator's result did not track the real result of the same opponent either (sim win rate 56 % where
  the real match was won, 64 % where it was lost).
- Real matches of run 20261217-161455: 2-4 s at full elixir per match on average, 17.6 s in m10 (calm board, model kept choosing WAIT for 25 s).
  In the simulator the live model leaks 0.3 elixir per match (deck_sim.play now returns "leaked").
- Opponent tempo (HUMAN_RATE, default 1.6): a first 120 matches suggested the live model is weaker against slow opponents (66 of 120 at 0.4
  against 83 at 1.0). It was noise: on 150 fresh matches each it won 91 (0.4), 95 (0.8), 86 (1.6).
- 420 new rollout label files against tempo 0.4 / 0.8 (state/rl/spot/hT2, hS2). tools/train_decide.py on hT1 + hT2: held-out +0.028 (alpha 1)
  to +0.056 (alpha 3) per decision, waits on 39-26 % of boards instead of 58 %. Full matches, 150 per tempo, against the live model's
  91 / 95 / 86: alpha 1 80 / 77 / 69, alpha 2 68 / 64 / 57, alpha 3 54 / 58 / 45. Much worse; discarded. Once more a held-out gain per decision
  that is a loss in full matches, and less waiting was the wrong direction.
- Last night's candidate h1a_2_12 at slower tempos: 205 against the live model's 176 of 300 (z 2.9) on a first set, then 709 against 736 of
  1,200 fresh matches at tempo 0.4 / 0.8 / 1.0 / 1.6 (179-190, 178-190, 186-176, 166-180). Not installed. A z of 2.9 on 300 matches picked out of
  several candidates and tempos was luck; the live model wins 736 of 1,200 (61 %) whatever the tempo.
- m10's idle stretch: both sides waited from 48 s to 71 s, the board was empty and our elixir stood at 10 from 61 s; the model played 1.5 s after
  the opponent's Hog Rider. The simulated opponent never stands off, so the model has not seen this situation in training.
- Correction to the entry above about "P.E.K.K.A": the light-blue robot with red horns is most likely the ENEMY-coloured P.E.K.K.A (our own
  has cyan horns), i.e. the class is probably named right. Not established either way; the training data was not changed.
- data/live_opponents.json (491 decks) and data/human_opponent.npz rebuilt with the matches up to 2026-12-17.
- Deck, refreshed opponents, live model, 600 matches per deck (tempo 1.0 and 1.6): current 340, Barbarians + Archers for Knight + Mini P.E.K.K.A
  488, plus Skeleton Army for Valkyrie 550. Levels in data/account_levels.json: Barbarians 8, Archers 8, Skeleton Army 6 against Knight 7,
  Mini P.E.K.K.A 5, Valkyrie 5.
- Two extra levels on one card of the current deck (SP_TRUE_LEVELS, 300 matches, same seeds, baseline 168): P.E.K.K.A 221, Skeleton Dragons 207,
  Mini P.E.K.K.A 190, Valkyrie 190, Knight 184, Cannon 180, Battle Ram 174, Arrows 171.
- Hand reader (tools/hand_art_eval.py): sessions left out, 418 of 426 right, 2 wrong, 6 refused.
- Troop recogniser retrained with its 4 held-out folds (runs left out), 10,048 labels: accuracy 0.910; at p >= 0.9 coverage 0.907, accuracy
  0.952. Weakest: Fire Spirit 0.32 (28 crops), other 0.57, Bomb Tower 0.69 (26), Bats 0.81, Skeleton Dragons 0.83, Wizard 0.84.
- Full test suite: 35 failed, 2,286 passed (36 failed before tonight; the stored validation report repaired test_unit_svm's one). units.jsonl
  keeps decor_s; p_not_unit stays out of it as tests/test_recorder_cycle2.py requires.
- Deck search over the collection (tools/deck_sim.py own, DECK_SIM_WORK=state/rl/draft18, scripted opponent decks, 510 matches per deck): current
  400, Skeleton Army for Knight 445, Barbarians + Bomb Tower + Skeleton Army for Knight + Mini P.E.K.K.A + Valkyrie 456. On the benchmark of
  this night (human-like opponents, 300 matches, same seeds, current deck 168): Barbarians + Archers + Skeleton Army 275, the Bomb Tower deck 267,
  Skeleton Army for Knight alone 239.
- Where the night ended: the live model is unchanged (no candidate beat it on fresh matches); the measured levers are the deck and card levels,
  both the user's decision. Open: names of the unknown troops (notes/unknown_troops_20261217.jpg), a live match with the phantom-enemy fix.

## 2026-12-18, day run (card recognition first)
- Troop recogniser, same arenas (4 folds of whole runs, 10,048 labels): v2 features 90.96 % per crop. Learned patch features (k-means dictionary of
  512 patches) alone 86.7 %, added to v2 91.25 %; a second copy of the v2 features on the centre of the crop 91.27 %. By eye, the 908 held-out errors
  are mostly crops with several units under neighbouring badges, units under the deploy clock (labelled inconsistently) and Goblins against Spear
  Goblins (Goblin Gang is merged into Goblins). Features are not what limits the same-arena figure.
- The real weakness is a recording date whose arenas are not in the labels (nearly all labels are 2026-11-27 .. 12-05): the crops the model cannot
  name cluster by arena (lava arena, grey stone arena). Whole dates held out of training, per-crop accuracy / troops named right at p >= 0.8:
  v2 72.0 % / 64.1 % (2026-12-17), 76.2 % / 63.3 % (2026-11-26), 91.3 % / 86.9 % (2026-12-05, arenas also in other dates).
  Colour-normalised crops (grey world) 67.2 / 70.9 / 83.5 % per crop: worse. Random colour tints of the training crops: mixed (70.8 / 78.9 / 90.9 %).
  Arena floor masked out of the colour histograms 75.9 / 79.8 / 90.7 %; with a foreground-weighted HOG and one whole-crop foreground histogram
  as well (features v3, shipped) 75.4 / 80.9 / 91.2 % per crop and 73.1 / 72.9 / 87.1 % of troops named right.
- Self-training (tools/selftrain_unit_labels.py): with both unfamiliar dates held out, adding the model's own names (p >= 0.95) of unlabelled
  crops of 2026-12-10 .. 12-15 took 2026-12-17 from 78.1 to 81.8 % and, after a second round, 83.0 % per crop (troops named right 76.0 -> 85.0 %,
  named wrong 7.7 -> 7.1 %); 2026-11-26 80.2 -> 79.8 %, 72.1 -> 73.3 %. Shipped: v3 features, 15,086 self-named crops (at most 700 per class,
  spread over the dates) of 70,479 unlabelled ones. features() costs 2.7 ms per crop (v2: 0.9 ms).
- Spot check by eye of 48 crops the old model left unnamed and the new one names: roughly 6 in 10 clearly right; the doubtful ones are mostly
  crops that show only the deploy clock (several called Hog Rider on the grey stone arena). On 8,939 unlabelled crops of 10-17 December the named
  share went from 4,795 to 5,194, unnamed from 1,375 to 971.
- Opponent elixir (tools/opp_elixir_bench.py, 40 matches): live estimate bias +1.9, mean absolute error 2.2; it charges 56 % of the true spend
  (spells 22 % never seen, unnamed squads 27 %, never-seen squads 8 %). A perfect estimate is worth nothing to the current model: 300 matches on the
  same seeds, 176 wins with the live estimate, 175 with the true value (SP_OPP_TRUE=1, crsim/variant.py).
- Shipped model (second self-training round, 15,553 self-named crops). Leave-runs-out validation of the first-round v3 model with the self-named
  crops left out of the folds: 91.4 % per crop (v2 91.0 %); at p >= 0.9 coverage 92.6 %, accuracy 94.7 %. Of 26,634 unlabelled crops since 8 Dec
  the model leaves 2,052 unnamed; clustered and viewed, they are deploy splashes, explosion flashes and crowds, not a missing card class.
- Placement (tools/train_spot.py --fast on 770 spot-rollout files, 4,612 boards): the live spot is +0.13 above the board's average spot (spread
  of a spot's value 0.35); every retrained spot net is at or below the live spot on held-out seeds (best +0.0002 +- 0.0021). Nothing installed.
- Full test suite: 35 failed, 2,286 passed (the same 35 as on 2026-12-17). data/brain/q.npz unchanged.
- Open: no match played with the v3 recogniser; crops that show only the deploy clock can get a confident wrong name (seen by eye, not counted).

## 2026-12-18, afternoon (card recognition: the opponent's seen cards as a prior)

- No new recordings since the morning. Until now the real-crop classifier, which alone decides an enemy troop's name, ignored what the opponent
  had already played (the seen-card boost only reached the older model). New: cards seen with confidence on two tracks (draftctx.OppPool.seen)
  get a log boost among the troop classes (unit_svm.seen_boost / with_prior, wired through track_typing.apply_svm and the recorder); 'not a unit'
  and 'other' keep their probability.
- Measured by replaying EVERY crop (9,142) of the two held-out dates in time order with a model that never saw them (state/rec18/dp_fit.py,
  dp_sim.py), scored on the by-eye labels: 2026-12-17 (379 troops) named right 84.7 -> 86.0 %, named wrong 7.1 -> 6.1 %; 2026-11-26 (240 troops)
  72.9 -> 72.5 %, wrong 7.5 -> 7.1 %; decoration named as a troop 8.1 -> 8.1 % and 59.4 -> 56.2 % (32 crops). A gain of a few crops per date:
  small, and inside what these sample sizes can show. A stronger prior that also takes probability from 'not a unit' named more troops
  (74.6 / 87.1 %) but named more decoration (8.1 -> 11.4 %): not used.
- What is still missed on those dates has no single cause: a long tail of one-to-five-crop confusions (Mini P.E.K.K.A as P.E.K.K.A or Skeletons,
  Skeletons as Giant, Goblins as Spear Goblins, Barbarians and Archers left as 'other', Bomb Tower dropped as decoration).
- Correction of the morning entry: one crop costs 5-7 ms end to end with features v3, not 2.7 ms (that was features() alone; the two models
  then read 20 MB of weights from a cold cache). The timing test's bound is now 15 ms.
- Full test suite (tests/): 35 failed, 2,287 passed, the same 35 failures as in the morning.
- Open: no match played with either change; the effect of 5-7 ms per crop on the recorder's frame rate is not measured.

## 2026-12-19

- Troop recogniser retrained on by-eye labels of 2026-12-18 and installed (commit 104a1da): held-out 19 -> 28 of 33 named right, P.E.K.K.A
  misnamed 13 -> 3 of 14.
- Live record of the day (tools/match_report.py --since 20261219): 24 wins, 24 losses in 48 usable matches (2026-12-18: 11 wins, 3 losses).
  9 of the losses were three-crown losses.
- Queue stall at 20:22: a blue 'Tap to open' chest page was read as menu_other, the autopilot tapped the Battle tab position 4 times and stopped.
  screens.py now reads the blue chest page as chest_reveal (855b4ce). In farm mode the autopilot no longer stops on a stuck screen: it saves the
  frame and tries safe fallback taps every 15 s (8a17c9a). Tests pass; neither change has been seen working in the live game.
- tools/loss_review.py (8a17c9a): over 20 archived losses, 38.5 % of princess-tower damage fell in tower-hp reading gaps, 24.2 % with only
  unnamed enemy troops present, Hog Rider 5.9 % (top named card). Attribution is by presence, not by who hit.
- Play model inputs: brain_q.psi (74 inputs) carries a per-lane threat value but nothing about the candidate card against the enemy troops.
  New block brain_q.matchup (16 inputs, card statistics only; 62c497c). Check: against 12 Skeleton Army bodies P.E.K.K.A reads time-to-kill 1.0
  (the cap) and 0.9 wasted damage, Witch 0.05 and 0.
- RoyaleAPI, read 2026-12-19: 125 base cards on the ranked list, crsim.cards builds 122 (no record: Minion Giant, Barbarian King; Royal Chef is a
  tower troop). 12 of the 20 most-rated ladder decks added to tools/selfplay.py (META26), base card forms only.
- Goblin Barrel labels: 302 matches against bait and logbait (state/rl/barrel/labels, 4,778 boards). A correction trained on them alone:
  held-out +0.053 at alpha 1, +0.083 at alpha 2. Not benchmarked alone (it would replace the general correction).

## 2026-12-20 (night loop, laptop)

**Simulator swarm view was wrong.** `crsim/synth.py` reported each swarm as one badge. Real matches of 2026-12-19 (24,506 samples)
show 3+ Skeletons on 46 % of samples with any, 8+ on 14 %; Barbarians 3+ 47 %; Bats 3+ 51 %. New `SP_SWARM_FRAC=0.6` (default 0 =
old view) reports 60 % of a swarm's bodies, at most 8. Label and benchmark runs should use it. New `PROBE_CROWD=3` in
`tools/rollout_probes.py` adds a probe when 3+ enemy bodies are on our half (boards with 3+ bodies in front of a card: 5 % -> 21 %).

**Play model: nothing installed, `data/brain/q.npz` unchanged.** All benchmarks paired against live, `--deck now`, 29 opponent decks,
`OPP_BOT=human SP_REAL=1 DECK_SIM_LEVELS_UP=2`. Rule: gained - lost >= 1.64*sqrt(gained+lost).

| candidate | view | pairs | cand | live | gained/lost | verdict |
|---|---|---|---|---|---|---|
| cand_m_a2 (m3 labels, matchup, alpha 2) | old | 229 | 72.5 % | 78.6 % | 20/34 | rejected |
| cand2_m (m3+crowd, matchup) | old | 260 | 80.4 % | 81.2 % | - | tie, stopped |
| cand2_m | 0.6 | 290 | 80.3 % | 79.7 % | 40/38 | tie |
| c3 (s6 labels only, matchup) | 0.6 | 522 | 80.3 % | 83.0 % | 52/66 | rejected |
| live, wait_bias 0.8 | 0.6 | 522 | 70.9 % | 78.0 % | 54/91 | worse |
| live, wait_bias 1.4 | 0.6 | 522 | 75.1 % | 77.4 % | 60/72 | not better |
| c4 (all s6 labels, 10,604 boards) + wait_bias 1.4 | 0.6 | 522 | 83.1 % | 79.5 % | 76/57 | narrow pass |
| same, confirmation on fresh seeds | 0.6 | 580 | 78.4 % | 80.3 % | 66/77 | failed -> not installed |
| c4 + wait_bias 1.7 | 0.6 | see log | ~70 % | ~81 % | - | worse |

Readings: (1) the 16 matchup inputs alone gave no held-out gain (+0.0404 vs +0.0406); (2) held-out label gain (+0.04) does not
turn into match wins - five candidates in a row tie or lose; (3) wait_bias 1.1 is near the optimum, both directions lose;
(4) a single 522-pair pass at the threshold was noise - always confirm on fresh seeds. Live per deck under the 0.6 view: swarm 50 %,
lavaloon 50 %, bait / m_egolem / m_gyfurnace / m_bait 60 %. The simulator is easier than ladder (live went 24-24 for real on 12-19).

**Recogniser (installed, `data/unit_svm`):** 28 -> 32 classes with 150 by-eye labels (`data/audit/unit_labels_20261219b.json`),
trained `--min-matches 2`. Held-out by match: 91.6 % of 10,357 (was 91.4 %); Witch 94 % (n 78), Baby Dragon 97 % (n 40),
P.E.K.K.A 36 % (n 28, was 0 of 19; confused with Mini P.E.K.K.A - needs more matches), Skeletons 93 %. On unlabelled crops, 35 of 60
new Witch / Baby Dragon calls were right by eye, 14 wrong. Backup of the old model: `state/backups/20261219/unit_svm_b/`.
Still unnamed in crops: gold-armoured knight, goblin in barrel armour, grey-bearded giant, lava-pot building.

Later the same night (realistic view, second label batch -> `state/rl/s6/labels` 1,294 files, 20,459 boards):

| candidate | pairs | cand | live | gained/lost | verdict |
|---|---|---|---|---|---|
| c5 (all s6 labels, matchup, alpha 1) | 522 | 76.6 % | 77.0 % | 63/65 | tie |
| c5 + wait_bias 1.4 | 522 | 80.3 % | 77.6 % | 64/50 | short of 17.5 |
| same, confirmation on fresh seeds | 870 | 80.8 % | 79.8 % | 105/96 | not proven -> not installed |

Label-trained correction + wait_bias 1.4 over all four runs (c4 and c5, 2,494 pairs): gained 311, lost 280, needed 39.9. At most a
gain of about one point in the simulator; doubling the labels did not change it. `state/rl/s6/c5_wp.npz` is kept for the training PC.

Recogniser, last attempt of the night: 18 more by-eye labels (12 P.E.K.K.A, 6 Mini P.E.K.K.A; label file now 168). Held-out:
overall 91.4 % of 10,375 (previous 91.6 %), P.E.K.K.A 47 % of 40 (previous 36 % of 28), Mini P.E.K.K.A 92 %, Skeletons 92 %,
Baby Dragon 95 % (each one point lower). Overall did not hold, so the previous model (commit 62fd0ec) stays installed; the trial
model is in `state/backups/20261220/unit_svm_d/`. The labels are kept: P.E.K.K.A needs crops from more matches, not more crops
from the same four.

## 2026-12-20 (day): real-opponent benchmark

- `tools/deck_sim.py models --opponents live`: one recorded ladder opponent per seed from `data/live_opponents.json` (563 decks,
  refreshed). Live model there: 58.6 % of 700 and 56.6 % of another 700 (real record 53-62 %): a calibrated test. The 29-deck
  benchmark is diluted (ten decks won 95-100 %).
- c5_wp (29-deck labels, wait_bias 1.4) on real opponents: 57.0 % vs 58.6 % of 700 (129/140) - not better.
- l1 = correction trained only on real-opponent labels (`state/rl/lad/labels`, 700 matches, 11,176 boards; held-out +0.026 at alpha 1):
  49.4 % vs live 56.6 % of 700 (gained 106, lost 156) - clearly WORSE. A positive held-out label score and a 7-point loss in matches
  means the rollout-label -> correction-net method itself is not trustworthy, not just short of data. Do not scale it up before finding
  out why (suspects: labels value a play under the teacher's continuation while the corrected policy continues differently; the 6-20 s
  horizons; alpha). `l2` in the same run never trained (train_decide takes one --labels folder); its 0 % row is not a result.
- Real matches 12-18/19 (47 W, 29 L): every win took a tower, 18 of 29 losses did; tempo/elixir/opening do not differ; a single-target
  card into 3+ enemy troops 1.4 per loss vs 0.4 per win; plays failing to land 17 of ~1,550 (not a cause).
