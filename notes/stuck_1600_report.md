# Why the bot is stuck at ~1600 (analysis of 2026-12-06)

This is analysis only. No code was changed. The scratch scripts are in the session scratchpad (a.py to g.py).
The data covers every archived match from 2026-12-03 to 2026-12-06 that has an exec_log window.

Groups used below:
- **A**: earlier matches, before 2026-12-06 14:00 (the ~1300 level): 97 W / 130 L / 80 unknown.
- **C**: matches since 14:00 (the ~1600 level): 23 W / 13 L / 6 unknown. One of those losses, 214140_m1, came after match_report's list. One unknown, 22_m16, lasted 2570 s and is bogus.

## 1. What is different at 1600

| metric | A (1300) | C (1600) |
|---|---|---|
| our princess max hp | 2030 (232 of 263 reads) | **2352** (40/40) |
| opponent princess max hp | 2184 (226), 2352 (28), 2030 (31) | **2352** (35), 2534 (2), 2184 (2), 1890 (1) |
| level gap | we were **one level below** | **level-equal**. Losses: 9 vs equal, 2 vs higher (2534), 1 vs lower (1890) |
| losses where our tower lost >1200 hp in 20 s | 75 % | **100 %** (13/13) |
| ... with that crash before t=90 | 66 % | **85 %** (11/13). Wins: 32 % |
| our weakest tower hp at t=45, losses vs wins | 850 vs 1211 | **1068 vs 1891** |
| our weakest tower hp at t=75, losses vs wins | 478 vs 884 | **569 vs 1413** |
| losses in which we took an enemy tower | 11/125 | 1/12 (plus 214140_m1, see below) |
| win-condition plays (Ram/Hog) per loss | 1.3 | 2.5 |
| "last stand" (plan P3) plays per loss | 0.04 | **2.5** (8 of 13 losses; it never turned one) |
| Arrows per game, W / L | 3.8 / 2.5 | 3.2 / 3.2 |
| Arrows on a bad target (Barbarians, Skeletons, Knight, tanks), per game | ~0.9 | ~0.9 (wins the same) |
| explore plays ("trying ...") per game, W / L / unknown | 0 | 0.6 / 0.4 / 1.6 (too few to matter) |
| focus_failed + play_unfocused per game, W / L / **unknown** | 0.1 / 0.2 / 0.2 | 0.2 / 0.2 / **1.8** |
| our elixir at the cap (pct_at_cap) | ~0.4 W / high in old frag games | ~0.1, so we do not leak |

What the table says:
- The climb from 1300 to 1600 lines up with **our tower level going from 2030 to 2352**, which happened between the 12-05 and 12-06 morning runs. At 1300 we were one level below the opponents. Now we are level with them, so that advantage is used up.
- The opponents' cards are the same family as before: Giant, Knight, Barbarians, Skeletons, Mini P.E.K.K.A, Wizard, Valkyrie, Minions, Musketeer, Skeleton Dragons. Giant now shows up in 27 of 40 games (it was 6 of 13 in the morning). Barbarians, Minions and Musketeer are more common.
- **Losses are decided by the first big enemy push, at t=20-60.** Wins and losses look alike in elixir spent, holds and plays per window. What differs is whether the first push takes 1300-2350 hp off a princess tower in under 20 s.
- The last 15 games alternate W/L. That is what ~50 % at equilibrium looks like: the bot is at its real rating for this deck at equal levels.

Unknown results (6). 557_m1, 557_m2, 557_m3, 422_m3 and 422_m8 have no banner read. The tower state at the end suggests two lean loss (557_m2 our right at 9 %, 422_m8 our right destroyed) and two lean win (557_m1 enemy right at 14 %, 557_m3 enemy right at 7 %); 422_m3 is a toss-up (both sides' right towers near 10 %). The unknowns cluster with focus failures (1.8 per game, "New notification" windows) and with explore plays.

## 2. Loss timelines since 14:00 (tower hp is absolute; "yl" means our left tower)

1. **153302_m2** (vs 2352). t=23-45: Mini P.E.K.K.A + Skeletons x2, then Goblin Cage. yl 2319 -> 426. The bot put an opening Valkyrie + Mini P.E.K.K.A behind the tower at the cap (t=3, 15), then **two Arrows (t=28, 35) on Skeletons** plus Skeleton Dragons + Knight, which is 14 elixir on about 6. Decided at t=45. It should have answered Mini P.E.K.K.A with Knight/Cannon alone (3) and kept the elixir for the Skeleton follow-up. The tower then bled to 37. Lost 0-1.
2. **193422_m10** (vs 2352). We hit the enemy left early (2352 -> 715 by t=45). The opponent's Giant + Battle Ram + Musketeer cycle took yl 2256 -> 1044 (t=45-60) and down to 63 by the end. We sent a Ram 3 more times at a 19 % tower, each time alone. Mini P.E.K.K.A came 4-6 s behind and was met by Musketeer. Decided at t=150, with the enemy left at 451 hp and no finisher. It should have saved Ram + Mini P.E.K.K.A + Knight together, or sent Arrows twice at 451 hp (2 x 75 is not enough, so a real spell is missing from the deck). Lost 0-1 on time.
3. **193422_m13** (vs 2352). t=21-45: Spear Goblins, Skeleton Dragons, Mini P.E.K.K.A + Goblins. yl 2190 -> **0 in 15 s**. Before that the bot played an opening Valkyrie (left back) + Skeleton Dragons (right back) at the cap, then Arrows, Mini P.E.K.K.A and Cannon after the fact. Decided at t=45. It then lost 1800 more on the right. The P3 last stand was 4 single cards at the bridge (t=144-165) and dealt about 40 hp.
4. **193422_m14** (vs 2352, three-tower game). We took the enemy right (2020 -> 0, t=75-106). Giant + Wizard + Minions took yl 2161 -> 0 (t=88-121), then Giant pushes took yr 1287 -> 0. The bot answered each Giant with Cannon + Mini P.E.K.K.A while Wizard/Minions behind it went unanswered (Arrows went to Spear Goblins/Skeletons instead). Decided at t=150 (yr 141).
5. **193422_m2** (vs **2534**, a level above). Battle Ram + Wizard on the left at t=25-46 took yl 2352 -> 522. Giant + Battle Ram on the right at t=71-106 took yr 1494 -> 0. A Knight decoy and Mini P.E.K.K.A were used on the Rams, but against a level-higher Wizard nothing in hand kills it fast. Last stand: 3 single cards. Decided at t=106.
6. **193422_m4** (vs 2352). Mini P.E.K.K.A + Wizard + Barbarians bled yl to 0 by t=91 (no single crash, about 40 hp/s for 90 s). Then Giant + Barbarians took yr 1849 -> 0. **Arrows at t=68 on 2 Knights.** Four last-stand singles, about 0 damage. Decided at t=91.
7. **193422_m5** (vs 2352). Opponent Goblin Cage + Giant + Minions + Mini P.E.K.K.A + Skeleton Dragons at t=12-34. **yl 2256 -> 0 in 30 s (t=29-61).** We had committed Knight + Mini P.E.K.K.A + Battle Ram at t=15-22 (a counter-push into a Goblin Cage). Decided at t=61.
8. **193422_m6** (vs 2352). Our Ram got the enemy left to 192 hp by t=91 (8 % at t=137). We **never finished it**: Arrows at 8 % "does 75" twice, and no other spell. Meanwhile repeated Giants took yl to 144. This was the closest loss. It should have sent Ram + Knight the moment the tower was under 300 and the bridge was clear, or the deck needs a 4-elixir finisher (Fireball). Lost on time.
9. **193422_m9** (vs 1890, a lower level; overtime). The left lane took constant pressure from Barbarians + Musketeer + Mini P.E.K.K.A (yl 2319 -> 636 at t=115-121). We played a 28-card defensive grind with 2 explore plays that replaced Battle Ram, and only 2 Rams in 300 s. Behind on hp in double elixir, P4/P3 plays came at t=163 and from t=260 on (8 singles). Decided at about t=240. This is the passivity case: we were level-favoured and never attacked.
10. **211427_m2** (vs **2534**). Battle Ram + Spear Goblins + Knight/Minions/Goblins, all left. yl 1642 -> 0 at t=30-60, while the bot spent 3-4 elixir on each small group (Skeleton Dragons on 2-elixir Spear Goblins, Arrows on 3 units). Last stand: 5 singles including an explore lane-swap. Decided at t=60.
11. **211427_m6** (vs 2352). **Barbarians at the right bridge, t=9.** The bot cast Arrows (t=10, does not kill equal-level Barbarians), then Cannon (t=13), then Skeleton Dragons (t=16): 10 elixir on 5. Then it logged "threat in the right lane but nothing affordable" from t=18 to t=25. **yr 2352 -> 0 between t=15 and t=25.** The recorder logged only 3 enemy deploys in 123 s, so the units reader was half-blind. Decided at t=25. The right answer was Valkyrie (4) alone at the tower, or Cannon pulling into both towers, with no Arrows.
12. **211427_m7** (vs 2352). An opening Knight + Mini P.E.K.K.A was played at the cap in the left back, then **Arrows on Skeletons (1 elixir)** and Cannon on a left Giant. A Knight push came down the right while elixir was 0-3 ("nothing affordable" from t=16 to t=25). **yr 2352 -> 123 (t=15-30)**, destroyed at about t=50. Decided at t=30.
13. **214140_m1** (three-crown loss). yl 2352 -> 1242 by t=15, 716 at t=50, 0 at t=60. We took the enemy left (t=26-46), then lost the king (opponent banner 3). The tower fell to the first pushes as above.

Pattern: in 11 of 13 losses the game was decided by **t <= 61** (m10, m6 and m9 are the exceptions).

## 3. Causes ranked by losses explained

| # | cause | losses explained (of 13) | also in wins? |
|---|---|---|---|
| 1 | **First-push collapse.** A tower loses 1300-2350 hp in 10-30 s at t=20-60. In that window we are "nothing affordable" for about 16 s (8 such holds per crash window), because the opening at-the-cap plays plus over-commitment on the previous small group (2-3 cards on a 2-5 elixir group) emptied the bar | 11 (153302_m2, m13, m14 [later], m2, m4, m5, 211427_m2, m6, m7, 214140_m1, and m10 for yl) | yes, 32 % of wins have an early crash, but there the tower survives (1891 hp at t=45 vs 1068) |
| 2 | **No comeback or finisher once a tower is down.** Lone Battle Rams, Arrows chip of 75 at a tower under 10 %, and the plan P3 last stand trickling single cards to the bridge every 4-6 s (mean about 300 hp per game) | 12 (every 0-1 loss; the closest are m6 at 144 hp, m10 at 451 and m9) | P3 rarely fires in wins (0.2 per game) |
| 3 | **Spell misuse.** Arrows on Barbarians, Skeletons, Knights and Giants, about 0.9 per game, and Arrows tower chip. Arrows never on Wizard/Musketeer/Minions behind a Giant | about 6 contributed (153302_m2, m4, m6 [21:31], m7, m14, m13) | yes, the same rate in wins: a leak, not the decider |
| 4 | **Equal levels plus deck ceiling.** No real spell (only Arrows), and a light win condition (Battle Ram) against Cannon/Goblin Cage/Knight. 2 losses were against higher level (2534) | all 13 indirectly; 2 directly | the deck is the same in wins |
| 5 | **Perception gaps.** "no threat" holds (about 5.8) inside crash windows while the tower is being hit; many units untyped or "type unknown"; 211427_m6 logged only 3 enemy deploys | about 4 (211427_m6, m7, 193422_m4, 214140_m1) | yes (5.5 "no threat" holds per crash window in wins) |
| 6 | **Passivity at a level edge** (only 2 Rams in 300 s against a lower-level opponent; 2 explore plays replaced Ram) | 1 (m9) | no |
| 7 | **Focus failures, causing unknown results** | 0 losses; 6 unknowns (1.8 failures per game) | no |

The explore plays (0.4 per loss vs 0.6 per win) do not explain losses.

## 4. Who owns the fix, with a rule proposal for each

**Cause 1, first-push collapse.**
- Owner: **adv_defense**, which owns the defence spend and the reserve.
- Second owner: **advise.py draft_overlay** (R19_OPENING_CAP_ALL). advise.py is busy (the endgame agent), so hand this over.
- Rule A, opening. With R19_OPENING_CAP_ALL, in a non-draft match (no bound state/draft_deck.json) play at most **one** at-the-cap card before the first `enemy_deploy`. When `elixir >= DRAFT_CAP` and `t < 25`, prefer a 3-cost card (Knight/Cannon) over a 4-cost one. The current behaviour plays 2 cards totalling 7-8 elixir at t=3-15 in most games.
- Rule B, defence budget (adv_defense). Define `group_value` as the elixir worth of the enemy group in a lane. Spend at most `group_value + 1` elixir on that group until the tower is being hit (`hp_loss_rate[tower] > 0`).
  - While `t < 90` and `elixir_after_play < 3`, refuse the 2nd or 3rd answer to a group already answered (`answered_by` set, played < 3 s ago), unless the hp of `towers[lane]` is falling faster than 150 hp/s.
  - The "round 29 budget" exists, but the "round 20 floor" overrides it (211427_m6: Arrows + Cannon + Skeleton Dragons on 5-elixir Barbarians). Make the floor respect the budget when an answer card is already out.
- Rule C, keep one answer back. If `t < 120` and the opponent has not shown a tank in the other lane, keep `elixir >= 3` after any play, unless that play kills a group of 4 or more elixir.

**Cause 2, no finisher or comeback.**
- Owner: **advise.py endgame (plan P3/P4)**, which is busy, together with **adv_attack/adv_plan** (busy).
- Rule D, finisher. If `towers[enemy_X] * max_hp <= 300` and that lane has no enemy unit on their side: send the win condition plus a cheap tank together when `elixir >= 7`, as one batch, even mid-game. Today round 28 sends the Ram alone.
- Rule E, last stand. Replace the singles trickle in P3. When `crowns behind` and `time_left <= 60` (P4 already exists from double elixir), **bank to `elixir >= 8`**, then commit Ram + Knight/Valkyrie + Mini P.E.K.K.A in one lane in a single batch. Defend only if `hp_loss_rate[our tower] > 0` and that tower is the last one standing. Start at 60 s left, not 30 s.
- Rule F, Arrows at a tower. Allow it only when `towers_abs[enemy_X] <= 75 * n_arrows_castable` or at `time_left < 5`. Today it fires at 8-10 % (180-240 hp), which needs 3 Arrows.

**Cause 3, spell targets.**
- Owner: **cardlogic** (spell value), which is busy, and the adv_defense spell path.
- Rule G. Remove from the Arrows targets units that survive Arrows at the enemy's level: Barbarians, Knight, Giant, Valkyrie and P.E.K.K.A at level-equal. Skeletons alone are worth 1 elixir, so cast Arrows on them only if 3 or more other elixir worth is in the radius. The required elixir value is 3.0 + 0.5 per "type unknown" unit.
- The enemy level must come from `towers_abs` max hp: 2030 means level -1, 2184 means level 0, 2352 means equal, 2534 means +1. The current `enemy_level_default: 4` in data/account_levels.json is a stale guess.

**Cause 4, deck and levels.**
- Owner: **deck choice**, which is not code.
- state/deck_applied.json is stale. It lists the 2026-11-27 deck (Archers, Goblin Cage, Giant, Musketeer ...).
- The deck actually played since 14:00 is Knight, Cannon, Skeleton Dragons, Valkyrie, Mini P.E.K.K.A, Arrows, Battle Ram, plus Hog Rider (10 games) or P.E.K.K.A (7 games).
- data/account_levels.json is also stale: it was scanned 12-06 01:46 for the old cards, and it has no level for Valkyrie, Battle Ram, Skeleton Dragons or Cannon. So every "our card levels, enemy level assumed" kill-time in cardlogic uses wrong numbers.
- Proposal:
  - Rescan levels (tools/scan_collection.py) and refresh deck_applied.json.
  - Put a medium spell (Fireball, owned per account_levels) in for the 8th slot, the Hog Rider/P.E.K.K.A flex slot. It kills Wizard/Musketeer behind a Giant and finishes towers under 600 hp.
  - Further trophies at equal level then depend on causes 1-2, not on levels.

**Cause 5, perception.**
- Owner: **recorder readers** (units/towers), which are busy.
- Rule H. When `hp_loss_rate[our tower] > 100` for 1 s or more and the units list for that lane is empty, the advisor must not emit "no threat". Treat it as `blind_threat` and drop the cheapest ground or air answer at the tower. "Round 9 big hit" does this today, but only after 600+ hp.
- Log the counts of `blind_threat` episodes per match so the readers team can see them.

**Cause 6, passivity, and the explore plays.**
- Owner: **play.py explore**.
- Rule I. Never let an explore swap replace the win condition (`p.card in {"Battle Ram", "Hog Rider"}`) when we are behind on tower hp. Lower EXPLORE_P from 0.8 while the rating is flat.
- Owner: **adv_plan**.
- Rule J. If the opponent tower is below our level (max hp < ours) and `t > 90` with fewer than 2 win-condition plays, run a P4-style pressure push.

**Cause 7, unknown results.**
- Owner: **play.py focus**.
- Six unknowns since 14:00, with 1.8 focus failures per game, caused by "New notification" windows.
- Suppress or close notifications before the match. If `focus_failed.streak >= 2`, mark the match so the recorder can read the end banner.

## Bottom line
At 1600 the opponents are now level-equal, so the bot's own play is the limit. It loses when the first enemy push meets an empty bar, which accounts for 11 of 13 losses. Once a tower is down it has no way to finish or come back, which covers 12 of 13. The biggest and cheapest gains are in **adv_defense** (spending budget plus one card kept back), the **draft_overlay opening** (one card, not two), and the **advise.py endgame** (bank elixir and commit as one push instead of the P3 singles). Second come the **deck** (a real spell, and rescanned levels) and **cardlogic** Arrows targets.
