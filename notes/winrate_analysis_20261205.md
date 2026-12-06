# Win-rate analysis, matches of 2026-12-04 and 2026-12-05

Read-only analysis of the archived matches in `state/matches/` (294 folders named 20261204-* / 20261205-*), joined with
`state/exec_log.jsonl` for the reason of every play and hold. Nothing was replayed or simulated; every number below is a
count or a mean over recorded matches. Reproduce the table and the aggregates with

    python tools/match_report.py --since 20261204            # all 294
    python tools/match_report.py --since 20261205            # today's live runs
    python tools/match_report.py --since <next run> --no-table   # to compare a later version

## 1. Data and its limits

- 294 archived matches: archive piles 91 win / 125 loss / 78 unknown.
- Unknown results: 72 of 78 inferred (66 losses, 6 wins), 6 left unknown. Rules (in `infer_result`): enemy pop-up read
  3 crowns -> loss (the common case: the king tower died, the archive only said "three crowns not ruled out"); our banner
  3 -> win; unequal crowns at or after the end of regulation -> the side ahead; equal crowns at the end of overtime ->
  tiebreak on the weakest standing tower.
- With those, every match with a result: 97 W / 191 L (34 %, n 288). Today's live runs: 11 W / 33 L (25 %, n 44).
- 84 matches are not usable for comparing behaviour and are flagged, not dropped:
  - `late` 56 + `frag` 17: the recording began with a tower already damaged or gone, or lasted under 60 s. All but four are
    in the overnight run 20261204-213230 and get more frequent with the match number (matches 1-80: 3 late, 1 fragment;
    121-222: 41 late, 13 fragments). The bot was absent for the start of those games. 61 of the 73 are losses. This is the
    load problem already logged on 2026-12-05 (log rotation); it is not an `advise.py` cause and is excluded below.
  - `stop` 5: the executor was stopped mid-match and the game ran on without it (all counted as losses by the game).
  - `unk` 6.
- "ok" matches, used for everything below: 85 W / 125 L (40 %, n 210). Today: 10 W / 28 L (26 %, n 38); by run:
  123725 3 W / 16 L, 141945 0 W / 7 L, 164853 1 W / 0 L, 185706 (after rounds 29-30) 6 W / 5 L. Eleven matches are too
  few to say the last run is better.
- Tower hit points are the recorder's digit readings (noise of about +-100, cleaned with a 5-sample median and a
  running minimum). Enemy king hit points are unreliable (readings such as 8078) and are not used.
- The `cr` column counts towers seen destroyed plus banner readings; it misses a tower that fell in the last samples,
  so a few rows show a result that the crowns do not explain (a loss at 1-1, a win at 1-1). The result column is the
  archive's, not derived from `cr`.
- The game clock is the recorder's `game_t` (recording time + about 10 s).
- Opponent elixir is the recorder's assumed cost of the deploys it saw; spells are not seen, so it is a lower bound.
- Attack / defence / cap is a classification of the executor's reason text (word lists in `tools/match_report.py`);
  plays whose reason starts "round 25 meet the push" keep the class of the underlying reason.
- Levels: in 153 of the 210 matches the opponent's princess towers had 2184 hp against our 2030 (one level higher):
  60 W / 93 L (39 %). Equal towers (2030/2030): 17 W / 13 L (57 %, n 30). Two levels higher (2352): 6 W / 17 L (26 %,
  n 23). Part of the deficit is levels and cannot be fixed in `advise.py`.

## 2. Per-match table, 2026-12-05 (44 matches)

The 250 rows of 2026-12-04 are printed by the first command above. Columns are explained in the script's docstring
(`*` = result inferred; gend = game clock at the end; lost1 = game clock when our first tower fell; took60 = tower hit
points lost by 1:00).

```
match                start       result  flag   dur gend cr  plays  spent leak cap_s wc wc/m   att   def lost1 lane  dealtL dealtR tookL tookR took60
20261205-123725_m1   12-05 12:37 loss    ok     138  150 1-3    21   65.5  0.0   0.0  2 0.87   7.0  57.0    77 left    2184   1200  2030     0     28
20261205-123725_m2   12-05 12:40 loss    ok     178  187 0-1    27   83.0  0.0   0.0  2 0.68   7.0  82.0    83 right   1895   1006  1589  2030   2621
20261205-123725_m3   12-05 12:43 loss*   ok     298  308 1-3    60  191.0  1.7   4.7  3  0.6  16.5 177.0    53 left    2184   1865  2030   536   2030
20261205-123725_m4   12-05 12:48 loss*   ok     102  111 1-3    14   41.5  0.0   0.0  1 0.59   3.5  38.0    43 right   2184      0     0  2030   2030
20261205-123725_m5   12-05 12:50 loss    ok     173  183 1-2    29   91.5  0.0   0.0  3 1.04  16.5  76.0   121 right   1145   2184  2030  2030    596
20261205-123725_m6   12-05 12:54 loss    ok     198  208 0-2    27   92.0  0.0   0.0  2  0.6  23.0  76.0   208 left     924   1214  2030   508   1030
20261205-123725_m7   12-05 12:58 loss    ok     200  210 1-3    32  105.5  0.0   0.0  3  0.9  31.5  78.0   207 right   1604   2109     0  2030      0
20261205-123725_m8   12-05 13:01 win     ok     178  187 1-0    27   83.0  0.0   0.0  4 1.35  21.0  70.0     -         1453   2184   573   134    153
20261205-123725_m9   12-05 13:04 loss    ok     178  188 0-1    29   93.5  0.0   0.0  0  0.0   0.0  89.0    95 left     924      0  2030     0   1780
20261205-123725_m10  12-05 13:08 loss*   ok     189  198 1-3    31  102.5  0.0   0.0  1 0.32  10.5  89.0   177 right   2184      0  1324  2030   1362
20261205-123725_m11  12-05 13:11 loss    ok     178  188 1-1    28   87.5  0.0   0.0  1 0.34   3.5  87.0   110 right   1411   1336     0  2030    394
20261205-123725_m12  12-05 13:14 win     ok     178  187 1-1    27   85.0  0.0   0.0  2 0.68  13.0  84.0     -         1801   2106  1663   209      0
20261205-123725_m13  12-05 13:18 loss    ok     116  126 0-3    17   51.5  0.0   0.0  1 0.52   3.5  45.0    68 left     860   1979  2030     0    225
20261205-123725_m14  12-05 13:20 loss*   late   183  192 1-2    20   65.5 20.6  28.9  3 0.99  24.0  41.5   170 right   2184   1789  1696  2030    394
20261205-123725_m15  12-05 13:23 loss*   ok     218  228 1-3    36  115.5  6.2  17.5  3 0.82  16.5  96.0    28 left    2184   1540  2030     0   2030
20261205-123725_m16  12-05 13:28 win     ok     228  238 2-1    41  131.0  0.0   0.0  3 0.79  31.0  98.5    98 right   2169   2184     0  2030    282
20261205-123725_m17  12-05 13:32 loss    ok     177  187 0-1    27   88.5  0.0   0.0  2 0.68  11.0  79.0   136 left      94      0  2030   704    197
20261205-123725_m18  12-05 13:35 loss    ok     146  156 0-3    21   66.5  1.5   4.2  1 0.41   4.0  65.5    52 left    1352      0  2030  1269   2639
20261205-123725_m19  12-05 13:38 loss    ok     178  188 0-1    30   97.0  0.0   0.0  2 0.67   7.0  83.0   110 left    1529   1092  2030     0      0
20261205-123725_m20  12-05 13:41 loss    ok     146  156 0-3    23   70.5  0.0   0.0  1 0.41   3.5  68.0    77 left    1450   1850  2030     0    618
20261205-123725_m21  12-05 13:44 win     late   177  187 2-0    27   87.0  0.0   0.0  3 1.02  15.5  73.0     -         2079   2184  1368     0      0
20261205-141945_m1   12-05 14:19 loss    ok     178  191 1-1    29   92.0  0.0   0.0  1 0.34   3.5  89.0    90 left     151   1624  2030     0   1264
20261205-141945_m2   12-05 14:23 loss*   ok     163  173 1-3    26   83.5  0.0   0.0  2 0.73  20.0  62.0    72 left    2184   1846  2030     0    668
20261205-141945_m3   12-05 14:26 loss*   ok     192  201 1-3    31  101.0  0.0   0.0  1 0.31  11.5  92.0   118 right   1390   2184     0  2030      0
20261205-141945_m4   12-05 14:30 loss    ok     177  186 0-1    27   87.0  0.0   0.0  3 1.02  13.5  72.0    73 left     589   1616  2030    67   1381
20261205-141945_m5   12-05 14:33 loss    ok     178  188 0-1    28   87.5  0.0   0.0  0  0.0   0.0  89.0    81 left     732      0  2030     0    600
20261205-141945_m6   12-05 14:36 loss    ok     177  186 0-1    29   91.5  0.0   0.0  1 0.34   7.5  81.0    70 left     358   1867  2030     0     94
20261205-141945_m7   12-05 14:40 loss*   stop   162  172 1-3    21   64.5  8.0  11.2  1 0.37  11.5  53.0   127 left    2184   1846  2030     0    495
20261205-141945_m8   12-05 14:43 loss    frag    32   45 0-3     0      0 10.5  29.3  0  0.0   0.0   0.0    35 left       0      0  2030     0   2030
20261205-141945_m9   12-05 14:44 loss    frag    30   43 0-3     0      0  9.3  26.2  0  0.0   0.0   0.0    31 left       0      0  2030     0   2030
20261205-141945_m10  12-05 14:44 loss    ok     178  188 0-1    19   62.5  0.6   0.8  1 0.34   6.5  56.0   153 right   1119    719  1795  2030    174
20261205-164853_m1   12-05 16:49 win     ok     175  188 1-1    25   84.5  2.1   2.9  3 1.03  10.0  74.5     -         2184      0  1058     0     28
20261205-185706_m1   12-05 18:57 win     ok     226  238 1-0    37  120.5  0.0   0.0  3  0.8  18.5 109.0     -         2184   1872  1947     0     28
20261205-185706_m2   12-05 19:01 loss    ok     262  271 1-1    47  154.0  0.0   0.0  4 0.92  40.0 114.0   269 left    1962    293  2030     0    451
20261205-185706_m3   12-05 19:05 win     ok     261  270 2-1    50  155.5  0.0   0.0  5 1.15  20.5 135.0   123 left    1790   2184  2030     0      0
20261205-185706_m4   12-05 19:10 loss    ok     246  256 0-1    41  136.0  0.0   0.0  2 0.49  34.0 108.0   253 right   2022   2137     0  2030      0
20261205-185706_m5   12-05 19:14 win     ok     298  307 2-1    60  191.0  0.0   0.0  6 1.21  52.0 142.0   105 left    2184   2178  2030  2020   1039
20261205-185706_m6   12-05 19:20 win     ok     172  182 2-0    26   86.5  0.0   0.0  3 1.04   3.5  83.0     -         2184   2184  1972    94      0
20261205-185706_m7   12-05 19:23 loss    ok     178  187 0-1    30   92.5  0.0   0.0  1 0.34   3.5  89.0    38 left     919   1859  2030     0   2030
20261205-185706_m8   12-05 19:26 loss    ok     165  175 0-3    27   86.5  0.0   0.0  2 0.73  15.0  67.0   122 right     94    162  2030  2030   1744
20261205-185706_m9   12-05 19:29 win     ok     175  185 2-1    27   88.0  0.0   0.0  3 1.03  16.5  68.0   135 left    2170   2184  2030   728   1228
20261205-185706_m10  12-05 19:35 loss    ok      93  102 0-3    13     39  0.0   0.0  0  0.0   7.0  32.0    70 left    1567      0  2030     0    526
20261205-185706_m11  12-05 19:37 win     ok     204  214 3-1    34  108.5  0.0   0.0  3 0.88  21.5  87.0    31 right    885   2184  1280  2030   2367
20261205-185706_m12  12-05 19:40 loss    stop    90  100 0-3     6     20 10.5  29.3  0  0.0   3.0  13.0    93 left       0      0  2030     0      0
```

## 3. What separates wins from losses (210 "ok" matches: 85 W / 125 L)

| measure | wins | losses |
|---|---|---|
| duration, s | 208 | 173 |
| elixir spent per minute | 32.8 | 31.0 |
| mean elixir in the bank | 3.82 | 3.45 |
| share of the match under 2 elixir | 16 % | 22 % |
| elixir leaked at the cap, per match | 0.33 | 1.04 |
| seconds at the cap, per match | 0.9 | 2.5 |
| "no threat" holds with 5+ elixir, s per match | 8.9 | 5.1 |
| "nothing affordable" holds, s per match | about 33 | about 34 |
| defence elixir per minute (reason text) | 21.9 | 21.6 |
| attack elixir per minute | 8.9 | 7.4 |
| win-condition (Battle Ram) plays per match / per minute | 2.68 / 0.78 | 1.62 / 0.56 |
| princess-tower hp dealt | 3744 | 2274 |
| princess-tower hp taken | 2180 | 2786 |
| tower hp lost by game clock 1:00 | 880 | 1159 |
| lost a tower before 2:00 | 36 % | 70 % |
| opponent deploys seen per minute | 5.6 | 4.9 |

Not causes:
- **Leaked elixir.** One elixir per lost match. The bot is almost never at the cap.
- **Idling with elixir.** Wins hold longer on "no threat" than losses do.
- **Total elixir spent, or elixir spent on defence.** Identical per minute in wins and losses.

What the bot's defence buys (1,377 enemy pushes that crossed the river against a standing tower; damage = hit points
that lane's tower lost from the first deploy to 25 s after the last):
- Mean 460 hp per push; 331 in wins, 580 in losses; 35 % of pushes cost 500+.
- Our elixir spent minus the push's seen cost has no relation to the damage: under by 3+: 421 hp (n 255); within 1: 414
  (n 307); over by 3-6: 476 (n 288); over by 6+: 578 (n 143).
- Committing the answer at once or spreading it out makes no difference (6+ elixir within 4 s of the first answer: 506 hp,
  n 518; under 4 within 4 s: 503, n 285).
- 58 % of defensive plays in losses (49 % in wins) leave under 1 elixir in the bank.
- 85-90 % of the tower damage taken in bursts of 300+ hp fell on lanes where a defensive card had already been played
  before the damage started; only 11 % came with no answer and an empty bank, 5 % with no answer and elixir available.
- Timing: first answer 3+ s before the crossing 349 hp (n 298); in the 3 s before 522 (n 481); 2+ s after the crossing
  about 700 (n 159).
- By game clock at the crossing: first 30 s 781 hp (52 % cost 500+, n 192); 30-60 s 496; 60-120 s 459; 120-180 s 317;
  overtime 268.

Threat:
- Tower hp dealt divided by win-condition plays is the same in wins and losses: 1396 and 1414 (all damage dealt is in
  the numerator, so this overstates the ram itself). Losses simply contain fewer rams.
- Win rate by win-condition plays per minute: under 0.4: 22 % (n 54); 0.4-0.7: 40 % (n 62); 0.7-1.0: 43 % (n 60);
  1.0+: 65 % (n 34). Today: 0 % (n 10), 9 % (n 11), 33 % (n 9), 75 % (n 8).
- Between two rams the bot plays a mean of 9 other cards (4 is the minimum the cycle allows) and 59-63 s pass.
  The first ram comes after 8-10 other plays, at a median game clock of about 70 s.
- 55 of 125 losses had at most one ram (12 of 85 wins). 87 of 125 losses took no tower; in 31 of those the best enemy
  tower was left with 25 % or less, in 12 with 10 % or less; 27 never took half a tower.

How the first tower is lost and what follows:
- Never lost a tower: 36 W / 1 L. First tower lost before 1:15: 21 W / 43 L; 1:15-2:00: 9 W / 45 L; 2:00-3:00:
  19 W / 24 L; in overtime: 0 W / 12 L.
- Crown state at 2:00: ahead 14 W / 1 L; level 48 W / 43 L; behind 22 W / 72 L.
- Last 60 s of regulation when behind at 2:00 (n 67 that reached 3:00): 29.7 elixir on defence, 11.4 on attack, 0.73 rams,
  205 tower hp taken, 1074 dealt. Those that still won (n 22): 0.95 rams, 12.6 attack elixir; those that lost (n 45):
  0.62 rams, 10.9. When level at 2:00 (n 80): 0.97 rams, 13.0 attack elixir.
- Overtime is the bot's best phase: 49 wins against 16 losses are decided there. Regulation ends 35 W / 59 L. Before
  time: 1 three-crown win against 50 three-crown losses.
- The 50 three-crown losses: first tower lost at a median game clock of 70 s, king dead a median 84 s later. In 37 of
  the 50 only one princess tower fell; the king died through that lane. In the last 30 s the bot still played 6.6
  cards (20.8 elixir, 4.6 of it on attack) at a mean bank of 2.9 and spent 9.3 of the 30 s on "nothing affordable".
- Of 910 defensive plays into a lane whose tower was already down, 452 carry placement wording that refers to the
  tower ("both towers" 152, "next to the tower" 133, "pull tile" 96, "in front of the tower" 71). One checked case
  (20261205-185706_m10, 86 s): Cannon "behind the tower" at (152, 568) in the left lane 26 s after the left tower fell,
  the Barbarians walked past it to the king. How many of the 452 are misplaced was not measured.

First answer by enemy card (pushes containing the card; mean tower hp lost; observational, the card played first also
depends on what was affordable):

| enemy card | better first answers | worse first answers |
|---|---|---|
| Barbarians (n 157, mean 562) | Valkyrie 198 (n 24) | Musketeer 1059 (n 17), Bomber 724 (n 13), Arrows 532 (n 22), Cannon 520 (n 36) |
| Mini P.E.K.K.A (n 172, mean 537) | Mini P.E.K.K.A 363 (n 33), Bomber 390 (n 16) | Cannon 755 (n 33), Knight 547 (n 43) |
| Giant (n 117, mean 646) | Mini P.E.K.K.A 434 (n 24), Cannon 505 (n 30) | Valkyrie 1046 (n 11), Knight 856 (n 21), Bomber 675 (n 17) |
| Battle Ram (n 203, mean 607) | Knight 440 (n 39) | Arrows 827 (n 11), Cannon 687 (n 53), Valkyrie 641 (n 20) |
| Musketeer (n 115, mean 556) | Knight 323 (n 18), Bomber 396 (n 19) | Mini P.E.K.K.A 768 (n 17), Cannon 662 (n 16) |
| Knight (n 121, mean 460) | Mini P.E.K.K.A 275 (n 28) | Cannon 579 (n 22), Knight 503 (n 18) |

Over all pushes: Cannon first 551 hp (n 269), Knight first 409 (n 239), Mini P.E.K.K.A 461 (n 183), Valkyrie 475
(n 158), Arrows 460 (n 145), Bomber 457 (n 120), Musketeer 563 (n 80). Cells with n under 20 are too small to act on
alone.

## 4. The ten worst losses of 2026-12-05

1. **185706_m8, 0-3 at 175 s.** 256 hp dealt all match with two rams. Right tower down to 202 hp by 1:40, then
   Barbarians + Skeleton Dragons crossed with no defensive play in that lane (Arrows and Wizard went out as attack
   plays); left tower fell 16 s later with 0.1 elixir in the bank.
2. **123725_m18, 0-3 at 156 s.** Left tower 2030 -> 0 in under 10 s, gone 42 s into the recording, to Minions and unnamed units. The bank was
   at 0.2 when they crossed: Battle Ram as a cap play at 20 s, then Cannon + Valkyrie (7 elixir) into the right lane.
   One ram in the match.
3. **185706_m10, 0-3 at 102 s.** No ram at all. Left tower lost at 70 s to Mini P.E.K.K.A + Barbarians + Knight
   (14 elixir seen) against 7 of defence after 5 spent on Knight / Bomber attack plays. King 3312 -> 0 in the next
   32 s: single cards at 2.2-3.9 elixir, Arrows on a Knight, Cannon behind the dead tower.
4. **123725_m13, 0-3 at 126 s.** Ram right at 36 s, then Barbarians + P.E.K.K.A + Mini P.E.K.K.A left; Cannon,
   Knight and Arrows (9 elixir) and the tower went 1805 -> 0 in 14 s. Enemy tower left at 9 %. One ram.
5. **123725_m20, 0-3 at 156 s.** Giant + Valkyrie + Knight (19 elixir counted) down the left; the ram was played
   right in the same second and only Mini P.E.K.K.A (4) defended. Enemy tower left at 15 %. One ram.
6. **123725_m4, 1-3 at 111 s.** Barbarians + Archers + Bomber (10 seen) took the right tower 2030 -> 0 by 43 s
   against Arrows, Cannon, Valkyrie, Bomber (12 elixir). Under 2 elixir for 37 % of the match; king dead 68 s later.
7. **123725_m1, 1-3 at 150 s.** Left tower 2002 -> 0 in 10 s (hits of 209, then 519 hp) from a Battle Ram push with
   unnamed units and a Mini P.E.K.K.A; Cannon first, Valkyrie 8 s later; own ram 12 s before had emptied the bank to 2.
8. **123725_m10, 1-3 at 198 s.** One ram in 189 s. Right tower (526 hp left) fell at 2:57 to Barbarians + Skeletons +
   Mini P.E.K.K.A (13.5 seen) through five defensive cards (15 elixir); king dead 21 s later.
9. **123725_m3, 1-3 at 308 s.** 10 elixir in the bank when Skeletons + Mini P.E.K.K.A crossed at 6 s; first answer
   3.4 s after the crossing; 1843 hp lost to the first push, tower gone at 53 s. 143 elixir on defence, 44.5 on attack.
10. **141945_m3, 1-3 at 201 s.** Right tower 2030 -> 0 in 14 s at 1:58 to Knight + Spear Goblins + Archers +
    Mini P.E.K.K.A (11.5 seen) against Cannon + Arrows (6) and a forward Bomber. One ram.

Common to the ten: at most one ram in seven of them, the first tower lost before 2:00 in eight, a three-crown in all ten.

## 5. Top five causes, by the number of losses they are present in (125 "ok" losses; they overlap)

Each rule is a proposal. None was tested; the numbers are correlations from recorded play.

**1. The Battle Ram stays in the hand (55 losses with at most one ram; 79 of 125 losses under 0.7 rams per minute).**
Under 0.7 rams/min: 37 W / 79 L (32 %); 0.7+: 48 W / 46 L (51 %). Nine other cards between rams where four are
possible. Damage per ram play is the same in wins and losses.
Rule: `if "Battle Ram" in hand and elixir >= 6 (>= 5 once the clock passes 2:00) and no enemy troop is across the
river in the lane whose own tower is under 50 %: play it now` (lane from the round 26 / 28 rules), ahead of the
starvation clock (30 s) and of the round 27 wait for a quiet opponent. And while the ram is in hand and the bank is
under that threshold: a push worth 3 elixir or less against a tower above 60 % gets no card (the tower takes it).

**2. Behind at 2:00 and still defending (72 losses; behind at 2:00 wins 23 %).**
In the last minute the bot behind on crowns puts 72 % of its elixir into defence while taking 205 hp, and plays
fewer rams (0.73) than when level (0.97).
Rule: `if game clock >= 120 and enemy crowns > our crowns:` ram threshold drops to 4 elixir and it goes to the lane of
the weakest enemy tower every time it is in hand; a defensive play is allowed only against a push headed for the king
or for a standing tower under 50 %, and then one card per push (round 29 budget with the allowance set to the push's
value, no "+1").

**3. One tower down, then the king (50 losses, 40 %; 13 of today's 28).**
37 of the 50 lost a single princess tower; the bot kept spending 21 elixir per 30 s at a bank of 2.9.
Rule: `if own princess tower in lane L is destroyed:` (a) every defensive placement for L is computed from the king
tower: troops on the centre columns in front of the king, Cannon on the centre tile two rows in front of the king,
and the "behind / next to the tower", "both towers" and pull-tile branches are skipped for L; (b) no attack-class
play (support, counter-push, cap) while an enemy troop is on our half in L and the bank is under 7; (c) Arrows only
on three or more units. Check (a) against the 452 plays first: one misplacement is confirmed, the rest are not.

**4. The opening push (43 losses lost a tower before 1:15; tower lost before 1:15 wins 33 %).**
Pushes crossing in the first 30 s cost 781 hp on average against 317 after 2:00, with 9.3 elixir spent on them. An
answer down a second or more before the crossing: 653 hp (n 118); within a second of it: 999 (n 52). Bot had played
under 3 elixir before the crossing: 961 (n 51), otherwise 691 (n 133).
Rule: `if game clock < 40 and an enemy deploy is seen in lane L and elixir >= 6:` drop the round 8 / round 16 opening
holds ("nothing has crossed the river yet") and place the first answer when the deepest attacker is two tiles above
the river, at the tower-front tile, not at the crossing.

**5. The first answer is the wrong card or late (per push, not per game: 269 Cannon-first pushes cost 551 hp against
409 for 239 Knight-first; 159 pushes answered 2+ s after the crossing cost about 700).**
Rule: a first-answer order per named attacker, taken from the table in section 3: Barbarians -> Valkyrie; Mini
P.E.K.K.A -> Mini P.E.K.K.A, then Bomber; Giant -> Mini P.E.K.K.A, then Cannon, never Knight or Valkyrie first;
Battle Ram -> Knight, never Arrows first; Musketeer -> Knight or Bomber; Knight -> Mini P.E.K.K.A. `if the preferred
card is in hand, costs at most 1.5 more than the bank holds and the deepest attacker is more than 3 tiles from the
tower: wait for it` instead of playing the cheapest card. Cells with n under 20 need more matches before they are
trusted.

## 6. Not done

- No rule was implemented or replayed; saved matches still lack the hand's card names, so `advise.py` cannot be re-run
  on them.
- Placement after a tower loss was read from the reason wording, not from drop coordinates.
- Spells are invisible to the recorder: damage "with an answer already played" includes spell damage.
- The 84 flagged matches were not analysed for behaviour.
