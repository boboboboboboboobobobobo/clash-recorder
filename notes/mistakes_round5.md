# Why the bot loses or drags games (round 5, frame-by-frame, 2026-11-26)

Method: `python tools/replay_view.py <match> [--no-elx] [--from t --to t] [--sheet out.jpg]` renders events + timeline + units + exec_log
(+ executor `confirmed`/`unconfirmed`) as a text table. Read: every match of run `20261126-172930` (the newest code, round 4: 4 losses
m2,m3,m4,m6; 1 unknown-label loss m1; 4 wins m5,m7,m8,m9) and the older bot matches (`104637`, `101701`, `162045`) for cross-checks; end frames
(`last_hud.jpg`) of 9 matches read by eye for ground-truth tower HP. Anything marked (inferred) is my reading, not a measurement.

## 0. What is going on, in six facts
1. **Every opponent plays the same 8-card deck**: Skeletons 1, Goblins 2, Bomber 2, Archers 3, Minions 3, Tombstone 3, Mini P.E.K.K.A 4, Giant 5
   (avg 2.9 elixir). Seen in all 23 bot matches that have enemy deploys (Giant 22, Goblins 23, Skeletons 23, Archers 22, Bomber 21, Minions 19,
   Tombstone 19, Mini PEKKA 18; the missing ones are just not-seen-yet). The advisor treats the deck as unknown ("enemy type unknown", "no listed answer").
2. **The opponent hits ONE lane for the whole match** (enemy deploys per lane L/R: m3 7/0, m6 19/4, m2 1/13, 104637_m7 22/0, m9 33/1; wins: m8 18/0).
   In the 4 losses, 85-97 % of our elixir went into that lane (m3 58 of 60, m6 83 of 89, m2 66 of 91 by the `why` lane) and we made
   1 Giant (m6: 2) in 93-174 s: 5 Giants of 98 attempted plays (5 %, 25 of 284 elixir).
3. **We spend exactly at regeneration (30.6 elixir/min in the losses, regen 21.4/min before 2:00) and are never above 4 elixir for long**: elixir under
   4 for 54-82 % of the time in the losses (62, 82, 67, 54) vs 41-61 % in the wins; leak at the cap is only 3-5 %. Not waste: a permanently empty bar.
4. **The first hit on one of our towers always arrives when we are broke**: m2 30 s elx 2.1, m3 29 s 2.1, m4 31 s 2.1-3.1, m6 17 s 3.1 (wins: 1.1, 1.1, 6, 4: those were
   saved by the first defence unit being already down). The towers then die in 5-7 s (m3 left 0.98 -> gone 29.1-36.4 s; m4 right 0.98 -> gone 31.1-36.5 s; m2 right
   0.98 -> 0.43 in 6.6 s) under 4-7 enemy cards (about 20 elixir) against our 3-4 plays of 1-3 elixir.
5. **Wins and losses are separated by one tower**: end frames: m6 LOSS with the enemy left tower at **13 HP**; m7 and m5 "wins" ended in overtime (24 HP / 183 HP
   left on the enemy tower); m8, m9 won 1-0 at 174 s. So tower HP knowledge and finishing blows decide games, and the recorder is blind to them (mistake 3).
6. **Typed trades are NOT the problem**: where `why` names the enemy ("2 x Bomber" ...) we paid 73 elixir for 110 of theirs in losses (and 71 for 108 in wins).
   The leak is volume: untyped/"no listed answer" plays (36 of 77 non-Giant, non-Arrows plays in losses, 111 elixir) plus the lane stacking, plus no counter-attack.

## Ranked mistakes (top 15 by estimated cost)

Cost scale: games decided (G), elixir, or time. "m3 36 s" = match 172930_m3 at 36 s.

1. **Spending down to 1-3 elixir before the real push arrives** (G: all 4 losses). First tower hit at elixir 2.1/2.1/2.1-3.1/3.1; 82 % of m3 under 4 elixir.
   Rule R1: `if opponent_pressure_lane exists and our_elixir - cost(card) < RESERVE` -> skip the play unless the play is the only answer to a unit
   already within 8 tiles of our tower. RESERVE = 4 (a Mini PEKKA) while an enemy Giant/Mini PEKKA is on the board or was deployed < 20 s ago, else 3.
   Never answer Skeletons/Bomber/lone Goblins (value <= 2) with anything but the tower, or Skeletons/Spear Goblins at 1-2 elixir, if that leaves < RESERVE.
2. **Pure reaction, no second front, no tempo** (G: all losses; 85-97 % of elixir in the attacked lane; in m2 the left lane had no enemy card for 174 s
   and we built one Giant at 152 s). Their one-lane spam never defends the other lane early (m2 their right tower was down to 462 HP when it ended).
   Rule R2: `if enemy deploys in one lane >= 80 % over the last 40 s and our elixir >= 7 and no enemy tank on the board` -> Giant in the OTHER lane
   (behind our tower side, x of that lane), then Musketeer/Archers one at a time behind it (the m9 pattern: Giant at 66 s elx 7, enemy tower 1.00 -> 0.26 by 91 s).
3. **Enemy tower HP is wrong or frozen in the recorder** (G: m6; also m2, m4). Ground truth from end frames vs the last recorded timeline value:
   m2 enemy left 1512/1750 = 0.86 and right 462 = **0.26**, recorder 0.966 / 0.966 for the whole match (3 distinct values in 586 samples);
   m6 left **13 HP = 0.007**, right 1155 = 0.66, recorder 0.98 / 0.95 (when I re-ran `towers.tower_health` on that frame it gave None for the 13-HP bar (min_px
   rule, read as "destroyed") and 0.663 for the right one, so the live path smooths/holds the old value, and m2's tower skin has pink parts that pass the enemy hue mask);
   m4 left 1393 (0.80) and right 1072 (0.61), recorder 0.95 / 0.97. In 3 of 4 checked losses the finish rules (tower-finish Arrows, "lane with the weaker tower")
   never fired. Rule R3: tower fraction is only trusted if it changed monotonically (never rises) and the digits agree: read the printed HP number above each bar
   (template match 0-9, the numbers are large and clean in `last_hud.jpg`), `towers_hp[name] = ocr or bar`; a bar run shorter than 4 px while the king is not damaged =
   "almost dead" (0.01), not None; a tower is destroyed only when the crown stub is visible (or None for >= 2 s AND the king plate appears).
4. **Giant thrown in the opponent's attacking lane at "near cap" with no board check** (G: m3, m6). m3 11.4 s Giant left lane (elx 9->4 with Goblins x4, Archers,
   Tombstone already in that lane; tower gone 36 s); m6 32.4 s Giant left lane into their Giant+Bomber+Skeletons push (our tower 0.72 at 35 s, gone 73 s);
   m4 19.1 s Giant at elx 6.1 (->1.1) 10 s before their Giant+Archers+Goblins crossed the other lane (our right tower gone 36.5 s).
   Rule R4: `play Giant only if (a) elixir >= 8 (>= 10 if an enemy tank is on the board), (b) no enemy tank/Mini PEKKA deployed in the last 25 s in our half, (c) the lane
   chosen is the one where we have seen no enemy deploy in 20 s`, otherwise hold and answer.
5. **Enemy type never leveraged: known 8-card deck**. 36 untyped/"no listed answer" plays; "Musketeer vs 1 enemy type Skeletons", Archers vs "1 Tombstone", Mini
   PEKKA vs "enemy type unknown". Rule R5: preload `enemy_deck = {Skeletons, Goblins, Bomber, Archers, Minions, Tombstone, Mini P.E.K.K.A, Giant}` as soon as >= 2 of these
   types are seen (or from t=0 when the opponent's trophies/name fit); answers: Giant -> Mini PEKKA at the river centre-lane or Musketeer+Archers behind the tower; 3+ units of
   Goblins/Skeletons/Minions -> Arrows (if >= 3 inside and they stay > 1 s) else Archers/Spear Goblins behind the tower; Tombstone -> ignore unless it spawns (tower kills
   skeletons) ; Bomber -> Archers/Spear Goblins out of its 5-tile range; Mini PEKKA -> Skeletons/Spear Goblins pull at the centre then Musketeer.
6. **No tower-trade discipline (defending in front of the tower with the tower already dying)** (G: m3, m4, m6, m2). After our princess tower dies the enemy keeps coming in the same
   lane and the king takes damage; we keep placing at (789,740) behind the dead tower every 3-9 s (m6 73-174 s: 20 plays, the lane has no tower). Rule R6: if our tower in the
   attacked lane is gone, defend with a single 4-elixir card per wave at the king-tower line and put the remaining elixir into a Giant in the other lane at >= 8 (R2).
7. **Dead hand slot** (cost: ~25 % of hand choice every game). In 8 of 9 matches of the latest run plays came from only 3 of the 4 slots
   (slots used: {0,1,2},{1,2,3},{0,1,3},{0,1,3},{1,2,3},{1,2,3},{0,1,2},{0,2,3}); `cards_played` shows 7 cards (Spear Goblins, Archers, Skeletons,
   Musketeer, Arrows, Mini PEKKA, Giant), never Goblin Cage (the 16:58 deck swap Fireball -> Cage in `state/deck_applied.json`) and never Fireball. An unplayed
   card stays in its slot, so after it is drawn the bot plays a 7-card deck out of 3 slots. `card_drawn` has `card=null` in 262 of 266 events: the Cage is never named.
   Rule R7: `if a hand slot has been unplayed >= 45 s and elixir >= its cost (4) and no 5-elixir card in hand` -> play it (Cage at the centre line, 4 tiles below the river, next to the attacked lane, as a defensive building); or take the Cage out of the deck and use Knight (3) / Minions (3) so the 8 are all playable). Add Cage exemplars so it is named.
8. **"Survivor at the bridge" and "tank is at the river" support rules fire while we are broke** (m2 49.7 Musketeer behind a survivor at elx 6.1; m6 47.2/53.4 Archers and Spear Goblins
   at the river 15 and 21 s after the Giant). Support arrives 15-21 s late and after the elixir was spent on defence. Rule R8: Giant support only within 6 s of the Giant crossing the river and only
   if elixir >= 6, else cancel the push (do not keep adding to a dead Giant: it died while bridge cards were still being queued).
9. **First play delayed / opening spends the cheapest card at the cap** (all matches: first play 4.8-8.2 s; m2 Spear Goblins at 10 elixir, m3 and m4 the same, `why` "elixir 10.0 is at the cap;
   spend the cheapest card"). Time at >= 9 elixir 3-9 % (about 5-15 s, 2-5 elixir lost per match) and the opening is the only moment the opponent is not attacking.
   Rule R9: at t < 12 s with elixir >= 9 play Giant in the lane opposite their first deploy (their first card is a Skeleton/Goblin swarm that the tower and Archers handle) with Archers at 3 s.
10. **Arrows on 1-2 units or on ghosts** (earlier measured in `play_analysis.md`: 18 of 52 Arrows on nothing; this run: 12 Arrows in losses = 36 elixir, 25 in wins = 75). The aim says "3 enemy units
    (Minions) ... inside" but the same Minions group is counted at 2 positions across consecutive deploys. Rule R10: Arrows only if the typed units inside the radius >= 3 AND their `track age` < 3 s AND their summed
    elixir value >= 4; otherwise Spear Goblins/Archers.
11. **Recorder misses plays and lies about elixir after a play** (cost: wrong cycle/hand model, wrong reserve). Executor confirmed 263 of 273 drags (96 %; 8 of the 10 failures are one 24 s episode in
    m1); the recorder saw only 91 of the 96 confirmed plays in the losses and 158 of 160 in the wins; `elixir_after == elixir_before` in 185 of 252 `card_played` events (the bar had not updated yet),
    and the elixir reading is a whole-number floor ("2.1", "3.1", never 2.6): the advisor sees on average 0.5 elixir less than we have, so Giant at "9.1" really is 9-10, Mini PEKKA at "3.1" is 3-4.
    Rule R11: use `elixir_est = elixir_read + 0.5` for decisions with cost margins; subtract the spend of any confirmed-but-not-seen drag for 4 s (exec_log `confirmed` is the truth).
12. **Frozen state episode with failing drags (m1, 24 s)**: elixir read 8.1 from 9.4 to 33.3 s, 8 drags of Giant/Arrows/Mini PEKKA/Musketeer "unconfirmed", the left tower fell at 22.9 s, no play
    landed until 33.4 s (and the first plays carry coordinates x 1618/1282/789: the window position changed in this run). Rule R12: after 2 consecutive unconfirmed drags with an identical elixir read,
    stop issuing plays, re-find the window rectangle, release the mouse (mouse-up), click the empty arena corner once, and re-read before the next play; never retry the same Giant 4 times at 2 s intervals.
13. **Mini PEKKA/Musketeer (4) used on 1-2 cheap units with a "kills it fastest" justification** (m2 161.0 Mini PEKKA vs "2 x Archers", 91.8 Musketeer vs "1 unit type unknown";
    m6 161.2 Mini PEKKA vs "2 x Archers" at elx 3.1): cheapest-killer logic ignores the 2.9-elixir average of the opponent's cycle. Rule R13: card_cost <= enemy_group_cost + 1, else the cheaper card;
    4-elixir cards are reserved for Giant / Mini PEKKA / groups >= 6 elixir.
14. **Result and wins are by a thin margin and the endgame is not played** (m6 lost by 13 HP; m5/m7 overtime; m8/m9 1-0). In the last 40 s the bot keeps answering the same lane. Rule R14: at t >= 140 s
    (regular time), if our crowns <= theirs: bank 9-10 elixir at 135 s and send Giant + Musketeer + Archers (3 plays in 3 s) at the weaker enemy tower (lowest read HP after R3); if crowns > theirs: defend only,
    no Giant (a 1-0 lead lost in overtime is the m7 case).
15. **Result labels and recorder end-of-match misreads** (cost: bad statistics, not games): `loss` labels from `tower_hp_inferred` with the end frame showing no result banner (104637_m7: 1:33 left, both our
    princess towers alive in the frame, labelled loss at 80.7 s); 162045_m2 `Time left 1:47`, m9 `opponent_banner 3` with `crowns max 1`; 104637_m6 win ended 0:00 overtime. Rule R15: `result` from the banner only;
    otherwise `unknown`, and store the printed `Time left` digits.

## Recorder misreads that mislead the advisor
| misread | evidence | effect |
|---|---|---|
| enemy tower HP bar frozen/full | m2 0.966/0.966 vs truth 0.86/0.26; m6 0.98/0.95 vs 0.007/0.66; m4 0.95/0.97 vs 0.80/0.61 | tower-finish and lane-choice rules blind |
| 13-HP bar returns None (min_px 4) | m6 `towers.tower_health` on the last frame | "tower destroyed", no finishing play |
| enemy deploys under-counted | m2 14 deploys / 41.5 elixir in 174 s (the opponent plays about 60-70 cards); `OVER-BUDGET` on 4 of 6 deploys in m1 | opponent elixir stays high; "drained" Giant rule rarely fires (it did only in m4 19 s, m9 66 s, 114 s) |
| a deploy event per frame of arrival, 2-3 events per card | m3 `Goblins x4` 6.4 s, `Archers` 8.5 s, Skeletons 15.9 s ... | cost sums not comparable to a cycle |
| 2 x Tombstone "in the right lane" (m2 24.4 s) | one Tombstone + its skeletons | Skeletons (1) answer for a building: fine, but "Tombstone vs Skeletons" is counted as 2 targets |
| untyped group sizes ("1 enemy unit(s)", "enemy type unknown") on 36 of 77 plays | `why` strings | falls back to "cheapest sensible answer" |
| `card_played.elixir_after == elixir_before` 185/252, elixir whole-number floor | events.jsonl | bar not yet updated, 0.5 average under-read |
| recorder missed 5 of 96 confirmed plays (losses) | exec_log confirmed vs card_played | hand/cycle model drifts |
| `card_drawn.card=null` 262/266 | events.jsonl | hand names are known only at play time; the Cage is never named |
| `result_source tower_hp_inferred` | 6 of 10 wins/losses | labels not reliable (R15) |

## Quantities, for the record
- latest run (172930), 9 matches: attempts 273, executor-confirmed 263 (96 %); excluding m1 (8 of 15 unconfirmed): 99.6 %.
- deploy -> our next play, median 2.2 s, mean 3.1 s, p90 7.4 s, 14 % over 6 s (n = 159 deploys of cost >= 2). Reaction speed is not the problem; the bar is empty.
- landed elixir: losses 284 (4 matches, 557 s) = 30.6/min; wins 464 (4 matches, 811 s) = 34.3/min.
- plays by `why` in losses: cheapest/no listed answer 36, kills-fastest 31, Arrows 12, at-cap 6, Giant 5, tank-support 4, survivor 3.
- Giants in losses: m2 152 s (elx 9), m3 11 s (9), m4 19 s (6), m6 32 s and 143 s (9, 9). Giants in wins: m5 170 s, m7 47/244/286 s, m9 66/114/168 s at elx 6-9, in the lane with no enemy cards.

## What I could not measure
Whether a given Giant actually damaged a tower (tower reader unreliable, mistake 3); true opponent elixir; unit HP; whether our spells hit (no per-frame screenshots, only 4 frames per match,
so `--sheet` shows the end frames only); the cause of the m1 freeze.
