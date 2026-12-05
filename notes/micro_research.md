# Micro mechanics for an automated player (research, 2026-11-26)

Data file: `data/micro_rules.json` (99 troop/building rows, 19 spells, towers, elixir). Built by a throwaway script from `data/cards_all.json` plus raw RoyaleAPI files saved in `data/raw/crapi_micro/` (cards_stats_characters/projectile/spell/building/troop.json, cr-api-data master, upstream last commit 2023-10-18). Nothing here was verified in a live match. Raw stats are from Oct 2023, so later balance changes are missing (confidence column says how much that matters).

Confidence: H = two independent sources or the game's own data plus a wiki; M = one good source; L = derived or single community source; U = unverified/guess.

## Sources used
- S1 RoyaleAPI cr-api-data raw JSON (sight_range, load_time, hit_speed, range, deploy_time, speed, projectile speed, radii). 2023-10-18.
- S2 Supercell support, Elixir article (support.clashroyale.com/hc/en-us/articles/49484936933403-Elixir), read 2026-11-26.
- S3 Fandom wiki pages read in the built-in browser: Elixir, Basics of Battle, Overtime, King's Tower, Princess Towers, Goblin Barrel, Glossary.
- S4 AesDragon fandom blogs (2020, data taken from Sheets Royale): "Hidden card stats: Sight range", "First attack speed", "Projectile travel speeds".
- Not reachable: royaleapi.com/blog/secret-stats (Cloudflare challenge; I did not try to bypass it), Fandom through the plain fetch tool. No YouTube transcripts were used (the wiki and data sources covered the questions; frame-perfect videos remain a gap for spell landing delays).

## Rules and numbers

| # | Rule | Value | Source | Conf |
|---|---|---|---|---|
| 1 | Speed unit | raw speed = tiles per MINUTE; tiles/s = raw/60. 45 slow 0.75, 60 medium 1.0, 90 fast 1.5, 120 very fast 2.0 tiles/s | S4 (and S1 values: Knight 60, Giant 45, Hog 120) | H |
| 2 | Deploy | troops/buildings have a deploy time (almost all 1.0 s; per card in json). Troops enter with the next attack preloaded, so first attack lands soon after deploy ends | S1, S4 | H (1.0 s), M (preload) |
| 3 | Attack timing | hit_speed = full cycle; load_time = how much of the cycle is pre-spent. First attack on a fresh target takes hit_speed - load_time (Balloon 0.2 s, Knight 0.5 s, Giant 0.5 s, Musketeer 0.8 s). Walking/waiting with no target refills the load; a hit that is interrupted (stun, knockback) does not regain the fast first hit | S4, S1 | H |
| 4 | Sight range (aggro) | a troop locks the nearest valid target inside sight range. Most troops 5.5, Musketeer 6, building-chasers longer: Giant/Royal Giant/Goblin Giant 7.5, Hog 9.5, Balloon 7.7, Golem/Wall Breakers 7, Battle Ram 5.5. Sight is usually attack range +0.5 for ranged cards | S4, S1 | H for 2020/2023 values; M now |
| 5 | Building-chasers ignore troops and go for the nearest building or tower within sight; a building placed within their sight range pulls them. Other troops attack the nearest ground/air enemy in sight, towers included | S4 text, S3 | M |
| 6 | Towers | princess: range 7.5, hit 0.8 s, projectile 10 tiles/s, sight = range. King: range 7.0, hit 1.0 s, load 0.5 s. Princess tower range reaches to just before the river | S1, S3 | H (2023 values) |
| 7 | King tower activation | inactive until it takes damage OR either princess tower is destroyed. Wake-up takes 4.0 s (3.3 s to aim + 0.7 s to the first cannonball). Any spell/Log/Zap touching the king wakes it | S3 | M (single wiki page) |
| 8 | Territory | you deploy on your half (rows 17..31). After you destroy an enemy princess tower a small rectangle beyond the bridge on that side opens. Crown towers are active from the start | S3 | H |
| 9 | Spell flight | spells and projectiles travel: time = distance / speed (tiles/s): Arrows 18.3, Giant Snowball 13.3, Fireball 10.0, Goblin Barrel 6.67, Rocket 5.83, Lightning 8.3, The Log 6.0 airborne then rolls 3.33 t/s, Barbarian Barrel 3.33 rolling. Zap is instant. The wiki says a spell's damage originates from the King Tower; I assume flight starts there (UNVERIFIED), which means Fireball to an enemy princess tower from your king (distance about 22 tiles) takes about 2 s on paper; calibrate with frames before trusting | S4, S1, S3 | M for speeds, U for launch point/exact landing time |
| 10 | Spell radii (tiles) | Zap 2.5, Fireball 2.5, Giant Snowball 2.5, Rocket 2.0, Lightning 3.5 (hits 3 targets), Tornado 5.5 (1.05 s, pull), Poison 3.5 (8 s), Freeze 3.0 (4 s), Rage 3.0, Clone 3.0, Earthquake 3.5, Log width about 3.9 (radius 1.95), Goblin Barrel landing radius 1.5. Arrows: S1 projectile radius is 1.4 per wave (3 waves), community card info says 4.0 total spread (UNVERIFIED; treat Arrows as about 4 tiles wide only after checking) | S1 | M; Arrows U |
| 11 | Crown tower damage cut | 2023 data: spells deal -70% to towers (Rocket -75). Current wiki (2026) lists Arrows ~20%, Fireball/Rocket ~23-24%, Zap/Snowball ~25-26%, Log ~13% to the king (princess a bit higher: Arrows/Zap/Fireball 30%, Log 20%, Rocket 25%). Use the wiki numbers, the 2023 -70 is outdated | S3 vs S1 | M |
| 12 | Elixir | start 5, cap 10. 2.8 s per elixir for 0:00-2:00, 1.4 s from 2:00, about 0.93 s (2.8/3; wiki says about 0.9) from 4:00 (overtime's last minute). Triple is at 4:00 elapsed, NOT 3:00. 2v2 slower | S2, S3 | H (schedule), L (0.933) |
| 13 | Match length | 3:00 regulation + 2:00 overtime. Overtime ends the instant any tower falls. If nobody scores, tiebreak: all towers lose HP until the lowest-HP tower dies; identical HP = draw | S3 | H |
| 14 | Hog/Santa-type river jump | Hog Rider is untargetable by ground attackers while jumping the river (wiki Hog Rider page text seen in search snippet) | S3 snippet | L |
| 15 | Tricky/Barrel plays | Tornado 1 s before the barrel lands pulls the Goblins to the king; Giant Snowball dropped when the barrel's shadow is 2 tiles above the tower; barrel 3 tiles above a tower looks like a centre barrel; a Log placed too far forward misses Goblins | S3 (Goblin Barrel page) | M |

## Helper formulas (all tile units, tiles.py grid, rows increase downward, row 7.5 = enemy princess front edge, river edges 14.5-16.5, own bank 16.5)
- `t_walk = distance_tiles / speed_tiles_per_s`; speed = raw/60.
- Lane run own bank to tower front edge = 9.0 tiles, so `t = 9/speed`. Giant 12.0 s, Knight/Musketeer 9.0 s, Mini PEKKA/Minions 6.0 s, Hog 4.5 s. Add 1.0 s deploy if you start timing at the tap. Drop at row 17 (just below the river) adds only dep + (17-7.5)/speed.
- Attack position: tower front + unit range (approx, ignores collision radii). `t_attack = max(0, 9 - range)/speed`.
- Tower exposure before attacking: the tower reaches row 13.5 (centre row 6 + 7.5). `exposure_tiles = 13.5 - (7.5 + range)`; shots absorbed about `floor(exposure/speed/0.8)+1`. Giant ~9 shots, Knight 7, Hog 4, Archers 2, Musketeer 0 (range 6 means she shoots from 6 tiles, tower does reach her while she aims; "0" only means no walking exposure beyond her firing position in this model).
- Outrange: a ranged unit outranges the princess tower only if range > 7.5; none of our cards do (Musketeer 6, Archers 5). Fireball/other spells sidestep range completely.
- Kite by sight: a unit follows the nearest valid target inside sight range. To pull a ground troop, place a cheap unit/building closer to it than its current target and within its sight (5.5 tiles for most, 7.5-9.5 for building chasers). Centre pull on our grid: 4.0 tiles below the river puts the target about 5-6 tiles from the tower line.
- Spell landing: `t_land = path_length / projectile_speed`. For a Fireball wanted to hit a unit moving at v tiles/s that is `d` tiles from the target point, aim `v * t_land` ahead along its path (lead). Examples: Fireball 10 t/s, target Musketeer 1 t/s, flight 1.5 s gives a 1.5 tile lead.
- Arrow on a Goblin Barrel: barrel flies at 6.67 t/s; Arrows are 18.3 t/s, so Arrows fired when the barrel is still in the air land first; Zap after landing. Reaction: auto-player sees the barrel shadow; fire the spell so that spell_land >= barrel_land.

## Why an auto-player can exploit this (0.1 s reaction vs human 0.25-0.4 s plus tap error)
1. Exact Log/Zap on spawn: Goblin Barrel, Skeleton Army and Bats are fully countered if the spell is in the air before they land.
2. King tower wake-up: avoid touching the enemy king with spells (4 s of free king fire otherwise); deliberately use a Log/Zap to wake your OWN king via the enemy's Electro/Tornado style plays only if the data shows it is worth it.
3. Pre-placed Fireball/Arrows leads using the flight table.
4. Tower pulls with a 1-elixir card at the exact sight-edge distance.
5. Bridge-spam timing: a Hog Rider covers bank to tower front in 4.5 s with only 4 tower shots; counter-drop needs deploy 1.0 s, so respond within about 3 s.
6. Elixir clock: exploit the 4:00 triple-elixir switch and 2:00 double switch; at 0.93 s per elixir a full 10 is reached in under 5 s, so the last minute is a chase of 10-elixir bursts.
7. Overtime: first tower wins, so stack all spells on one princess tower and use tiebreaker HP: chip damage on the lowest-HP tower counts.

## Gaps and risks
- Spell launch point and true landing delays (Arrows, Fireball, Goblin Barrel) are not measured; calibrate from state/ frames (timestamp the tap, timestamp the first damage).
- Arrows radius conflict (1.4 vs about 4) unresolved.
- Princess tower hit speed/damage changed in the 2023-12 Tower Troop update; 0.8 s is still the wiki value but the dataset is 2023.
- Retargeting delays (stun/knockback resets, "retarget lock") are described qualitatively only; no exact retarget time found.
- Deploy invulnerability: not established whether a deploying troop can be hit; assume it can (U).
- Geometry model ignores collision radius, pathing offsets and bridge detours; crossing times are best-case straight runs.
