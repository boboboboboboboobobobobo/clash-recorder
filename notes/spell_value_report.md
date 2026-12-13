# Spell value: what every cast of ours was worth

Saved data only (state/exec_log.jsonl + state/matches/*/*, 402 matches, 1430 casts: Arrows 1400, Fireball 27, Zap 3; Rocket, Log, Poison, Lightning, Snowball, Freeze never cast).
Numbers: data/strategy/spell_value.json. Code: tools/spell_value.py (`python tools/spell_value.py`, about 4 minutes), tests: tests/test_spell_value.py (11 tests).

## Method
- Cast time: the executor play aligned to the recorder clock the way tools/brain_data.py does it. Aim converted to reference px with its window fit.
- Landing: cast + the advisor's own "N s ahead" lead + 0.45 s. The 0.45 s is calibrated: the share of in-radius units that vanish, minus the same share of a control ring, peaks at 0.3-0.6 s (excess 0.10 / 0.126 / 0.11; 0.085 at 0.9 s).
- Units in radius: enemy, not stale, within the spell radius (Arrows 3.5, Fireball 2.5, tiles) of the aim at the last frame before landing. Vanished: no same track id and no same-type enemy within 50 px in any frame 1.0-2.0 s after landing.
- Control: units 1-2 radii from the aim. 20% of them "vanish" by themselves (track churn, deaths to towers and troops), so every "corrected" figure subtracts 0.20 per unit in the radius. "id only" is the generous upper bound (track id gone, no position matching).
- Elixir removed: card cost / units per card per vanished unit (untyped unit = 1.0, like the advisor). Tower damage: 3-frame-median hit points, both sides, next 15 s. Baseline for 15 s: 7521 quiet moments in the same matches (tower damage dealt 282, taken 191); 2.2 s baseline drop of an enemy tower 24 hp.

## Arrows (1400 casts, 3 elixir each)
| | per cast |
|---|---|
| units in radius when we pressed | 2.39 |
| units in radius at landing | 1.23 |
| landing on an empty radius | 40.5% |
| no unit vanished | 75.2% (357 of 487 casts in lost matches) |
| elixir removed, gross / corrected / id-only | 0.42 / 0.14 / 0.60 |
| net after the 3 elixir cost (corrected) | -2.86 |
| casts that removed >= 3 elixir | 4.4% |

Of the 2.4 units in the radius at the press, about 1.4 have lost their track id by the landing 1.7 s later (killed by troops or towers, or re-identified by the tracker); only 0.07 walked out. The advisor's group of about 3 is mostly gone or different by the time the arrows land.

By situation (corrected removal / share of casts removing >= cost):
- Reason: defence "heading down" 1098 casts 0.15 / 4.6%; tower spell 186: 0.07 / 2.7%; push spell 59: 0.00 / 1.7%; cap dump 12: 0.
- Units in radius at landing: 0: 0 (567 casts); 1: 0.16 / 3%; 2: 0.12 / 3%; 3: 0.51 / 17%; 4-5: 0.43 / 19%; 6+: 0.00 (13).
- Target class: swarm 0.27 / 5% (461); untyped 0.14 / 2% (246); tank-type 0.35 / 29% (59); ranged support 0.56 / 25% (32); mixed 0.11 / 26% (35).
- Class x count: ranged 3+ units: gross 2.29 elixir, 40% reach the cost (15 casts); mixed 3+: 1.77, 32% (28); swarm 3+: 1.06, 12% (178); swarm 1-2 units: 0.43, 0.4% (283); untyped 1-2: 0.37, 0% (222).
- Distance to the nearest tower: 0-2 tiles 0.05; 2-4 0.06; 4-7 0.16; 7+ 0.19 (the closer to a tower, the emptier the radius: 73% empty within 2 tiles).
- Side of the river: our half 0.14, their half 0.14 (no difference).
- Tower in radius: 207 casts, 0.07 corrected removal, 70% empty; hit points lost by that tower in the next 2.5 s: mean 67, median 39 (nominal 75, baseline 24).
- Advisor's own value claim: "elixir value" 2-3: 0.12; 3-4: 0.23; 4-6: 0.14; 6+: 0.0. It does not predict what happens. Units in radius at landing and in-radius value do (>= 3 units: 0.45; value >= 5: gross 1.62, 27% reach cost).
- Match result: casts in lost matches: 0.11 removed, next 15 s tower damage taken 355; in won matches 0.18 and 168 (casts happen under pressure, so this is not a causal effect). Casts where a unit vanished vs none: damage taken 266 vs 234, dealt 202 vs 172, so a kill did not visibly protect the tower.

Prediction check: of 1361 units the advisor-style hp x damage test says the Arrows (account level 1, 144 damage) kill, 35% vanished (control 20%). Per type, corrected vanish rate: Spear Goblins 0.52, Goblins 0.24, Archers 0.24, Minions 0.18, Skeletons 0.12, untyped 0.10, Barbarians 0.0, Minion Horde 0.0, Giant 0.01. Units with the new hp_conf field are too few (99) to say whether hp misreads explain the misses; the 1623 older units have none. Caution: a dead swarm unit re-matches a neighbouring one in the position test, so swarm kills are undercounted; the id-only column (0.60 elixir per cast) is the ceiling.

Tower finishing (tower in radius, hp reading before landing):
- reading 0 (rubble): 37 casts, 0 effect, 111 elixir wasted (18% of tower-aimed Arrows).
- 1-75 hp: 78 casts, tower reaches 0 within 3 s in 59 (76%).
- 76-159: 26 casts, 10 reach 0; 160-342: 40, 17; above 342: 26, 3 (our troops were also hitting).

## Fireball (27 casts, 4 elixir) and Zap (3)
Fireball: 15 casts land on an empty radius, 2 made units vanish (Archers + Goblins 3.0 and 0.67 elixir), corrected removal 0.0 per cast; 2 tower casts (reading 160-342 and 1-75 hp), neither finished it. No Musketeer + tower case exists. Zap: 3 casts, one removed 3 untyped units (3.0), two hit nothing (one of them in the first 8 seconds).
From the stats table (not measured): Fireball at the account's level 3 (325) leaves a level-4 Musketeer (374 hp) at 49 hp and does 159 to the tower; at level 11 (689) it still does not one-shot a Musketeer (720). Rocket (1484) one-shots Musketeer and Mini P.E.K.K.A and does 342 to a tower. The Arrows at account level 1 (144) one-shot only Minions, Spear Goblins, Skeletons, Goblins, Bats, Fire/Ice Spirit, Dart Goblin, Goblin Gang; Archers and Bomber only at level 11 (kill_table in the json).

## Thresholds (what the data supports)
No Arrows threshold has a positive average: the best subgroups remove 1.2-2.3 elixir for 3. Least bad, and what the advisor should require:
1. Arrows in defence: at least 3 units in the radius at the predicted landing (not at the press) AND at least 5 elixir of units in the radius (card cost / units per card), or 3+ ranged support units; never for 1-2 swarm units (0.4% reach the cost), never on an empty or untyped-only radius, never on a unit the account's Arrows cannot kill.
2. Arrows at a tower: only when the hit-point reading is 1-75 (reaches zero in 76%), never on a reading of 0.
3. Fireball: elixir trade at least +1 as now, plus a unit kept near a tower we can hit; no data for a cheaper threshold. Rocket: only to finish a tower at or below 342 (advisor rule matches). Zap: finish at or below 48.

## Advisor spell rules against the measurement (advise.py, adv_defense.py, cardlogic.py, read only)
Exact conditions are in the json (advisor_rules). Differences:
- Defence Arrows: ok = (clump >= 3 and killed >= 3 and swarm/untyped dominant or killed >= 4) or (eff_killed >= 3 ...) with value >= cost - 0.5; the group is the one seen at the press (3.0 units on average), the check never looks at what will be in the radius 1.7 s later (1.2 units, 40% empty). Add the landing-time count and skip the cast when the aim has fewer than 3.
- unit_stake treats every untyped unit as a 1-elixir unit that always dies; untyped units are 40% of all units in the radius and 10% of them corrected-vanish. The value 3+ the rule trusts has no relation to removal (6+: 0.0).
- Account level 1 Arrows (144 damage): hp x fraction <= 144 passes for Goblins, Minions, Skeletons, but only 12-24% of them vanish beyond the control.
- Tower finish matches the numbers (left <= 75 / 159 / 342 / 48); the rubble guard (round 9) still leaves 18% of tower-aimed Arrows on a reading of 0. Arrows at 76-342 hp are in the data and are the "follow-up" kind; they only worked with troops at the tower.
- Fireball defence has no kill requirement (value >= cost, +1 for a single unit); the 27 casts removed nothing net. The offence Fireball rule (clump on their side, killed >= 2, value >= cost + 1) never fired in the archive.
- R13_DE_ARROWS_MIN = 4 in double elixir agrees with the measurement; the same requirement should apply in single elixir (3+ units in radius at landing).
- Rules for Zap / Log / Rocket / Poison / Lightning (cardlogic SPELL_RULES) cannot be checked: 3 Zaps, nothing else.

Limits: the tracker decides what "vanished" means (20% control rate), enemy hp and the account's spell levels come from assumed tables (account_levels.json, enemy level 4), cast/landing times are 0.3 s accurate at best, the next-15-second numbers are confounded by when we cast. The relative picture (3+ units, ranged, tower at 1-75) is stable across the three matching definitions (excess 0.10-0.14).
