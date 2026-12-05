# Card audit (round 19, 2026-11-27)

125 playable cards (data/card_art/manifest.json playable + draftable, minus the user's excluded list). Level 11 numbers; `data/card_facts.json` holds the sources per card. speed in tiles/s (wiki units / 60). Consumer columns: cardlogic profile, advise rule coverage, crsim spec (filled in by tools/card_audit.py).

| card | cost | type | targets | range | speed | hp (+shield) | dmg | hit s | splash | n | deploy | life | death / spawn | tags | conf |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Archer Queen | 5 | champion | air_ground | 5.0 | 1.0 | 1000 | 232 | 1.2 |  | 1 | 1.0 |  |  | anti_air, support_dps | medium |
| Archers | 3 | troop | air_ground | 5.0 | 1.0 | 304 | 107 | 0.9 |  | 2 | 1.0 |  |  | anti_air, support_dps | medium |
| Arrows | 3 | spell | air_ground |  |  |  | 366 |  |  | 1 |  |  |  | small_spell | medium-high (numbers) / medium (placement) |
| Baby Dragon | 4 | troop | air_ground | 3.5 | 1.5 | 1152 | 160 | 1.5 | 1.2 | 1 | 1.0 |  |  | anti_air, mini_tank, splash, support_dps | medium |
| Balloon | 5 | troop | buildings | 0.1 | 1.0 | 1680 | 640 | 2.0 |  | 1 | 1.0 |  | 1 x BalloonBomb | win_condition | medium |
| Bandit | 3 | troop | ground | 0.75 | 1.5 | 906 | 193 | 1.0 |  | 1 | 1.0 |  |  | support_dps | medium |
| Barbarian Barrel | 2 | spell | ground |  |  |  | 215 |  |  | 1 |  |  |  | cycle, small_spell | medium |
| Barbarian Hut | 6 | building | ground |  | 0.0 | 1166 |  | 10.0 |  | 1 | 1.0 | 30.0 | 1 x Barbarian | building_spawner | low |
| Barbarians | 5 | troop | ground | 0.7 | 1.0 | 716 | 192 | 1.3 |  | 5 | 1.0 |  |  | support_dps | medium |
| Bats | 2 | troop | air_ground | 1.2 | 2.0 | 81 | 81 | 1.3 |  | 5 | 1.0 |  |  | anti_air, cycle, swarm | medium |
| Battle Healer | 4 | troop | ground | 1.6 | 1.0 | 1920 | 148 | 1.5 |  | 1 | 1.0 |  |  | mini_tank, support_dps | low |
| Battle Ram | 4 | troop | buildings | 0.5 | 1.0 | 967 | 286 | 0.4 |  | 1 | 1.0 |  | 2 x Barbarian | win_condition | high |
| Berserker | 2 | troop | ground | 0.8 | 1.5 | 896 | 102 | 0.6 |  | 1 | 1.0 |  |  | cycle, support_dps | high |
| Bomb Tower | 4 | building | ground | 6.0 | 0.0 | 1356 | 222 | 1.6 | 1.5 | 1 | 1.0 | 30.0 | 1 x BombTowerBomb | building_defensive | medium |
| Bomber | 2 | troop | ground | 4.5 | 1.0 | 304 | 222 | 1.8 | 1.5 | 1 | 1.0 |  |  | cycle, splash, support_dps | medium |
| Boss Bandit | 6 | champion | ground | 0.8 | 1.5 | 2624 | 268 | 1.2 |  | 1 | 1.0 |  |  | mini_tank, support_dps | medium |
| Bowler | 5 | troop | ground | 4.0 | 0.75 | 2081 | 288 | 2.5 | 1.8 | 1 | 1.0 |  |  | mini_tank, splash, support_dps | low |
| Cannon | 3 | building | ground | 5.5 | 0.0 | 824 | 202 | 0.9 |  | 1 | 1.0 | 30.0 |  | building_defensive | medium-high |
| Cannon Cart | 5 | troop | ground | 5.5 | 1.0 | 892 (+917) | 212 | 1.0 |  | 1 | 1.0 |  | 1 x BrokenCannon | support_dps | medium |
| Clone | 3 | spell | air_ground |  |  |  | 0 |  |  | 1 |  |  |  | utility_spell | medium |
| Dark Prince | 4 | troop | ground | 1.2 | 1.0 | 1200 (+240) | 248 | 1.3 | 1.1 | 1 | 1.0 |  |  | mini_tank, splash, support_dps | high |
| Dart Goblin | 3 | troop | air_ground | 6.5 | 2.0 | 261 | 131 | 0.7 |  | 1 | 1.0 |  |  | anti_air, support_dps | low |
| Earthquake | 3 | spell | ground |  |  |  | 248 |  |  | 1 |  | 3.0 |  | small_spell | low |
| Electro Dragon | 5 | troop | air_ground | 3.5 | 1.0 | 950 | 192 | 2.1 |  | 1 | 1.0 |  |  | anti_air, support_dps | medium |
| Electro Giant | 7 | troop | buildings | 1.2 | 0.75 | 3952 | 163 | 2.1 |  | 1 | 1.0 |  |  | tank, win_condition | low |
| Electro Spirit | 1 | troop | air_ground | 2.5 | 2.0 | 215 | 99 | 0.3 |  | 1 | 1.0 |  |  | anti_air, cycle, support_dps | medium |
| Electro Wizard | 4 | troop | air_ground | 5.0 | 1.5 | 714 | 110 | 1.8 |  | 1 | 1.0 |  |  | anti_air, support_dps | medium |
| Elite Barbarians | 6 | troop | ground | 1.2 | 1.5 | 1341 | 384 | 1.4 |  | 2 | 1.0 |  |  | mini_tank, support_dps | low |
| Elixir Collector | 6 | building | none |  | 0.0 | 1070 | 0 |  |  | 1 | 1.0 | 93 |  | building_eco | medium |
| Elixir Golem | 3 | troop | buildings | 0.8 | 0.75 | 1569 | 254 | 1.1 |  | 1 | 1.0 |  | 2 x ElixirGolem2 | win_condition | low |
| Executioner | 5 | troop | air_ground | 4.5 | 1.0 | 1280 | 169 | 0.9 | 1.0 | 1 | 1.0 |  |  | anti_air, mini_tank, splash, support_dps | low |
| Fire Spirit | 1 | troop | air_ground | 2.0 | 2.0 | 215 | 207 | 0.3 | 2.3 | 1 | 1.0 |  |  | anti_air, cycle, splash, support_dps | low |
| Fireball | 4 | spell | air_ground |  |  |  | 689 |  |  | 1 |  |  |  | big_spell | medium-high |
| Firecracker | 3 | troop | air_ground | 6.0 | 1.5 | 304 | 320 | 3.0 |  | 1 | 1.0 |  |  | anti_air, support_dps | medium |
| Fisherman | 3 | troop | ground | 1.2 | 1.0 | 870 | 193 | 1.3 |  | 1 | 1.0 |  |  | support_dps | low |
| Flying Machine | 4 | troop | air_ground | 6.0 | 1.5 | 614 | 171 | 1.1 |  | 1 | 1.0 |  |  | anti_air, support_dps | low |
| Freeze | 4 | spell | air_ground |  |  |  | 148 |  |  | 1 |  | 3.5 |  | utility_spell | medium |
| Furnace | 4 | troop | air_ground | 6.0 | 1.0 | 727 | 179 | 1.8 |  | 1 | 1.0 |  |  | anti_air, support_dps | medium |
| Giant | 5 | troop | buildings | 1.2 | 0.75 | 3968 | 254 | 1.5 |  | 1 | 1.0 |  |  | tank, win_condition | medium |
| Giant Skeleton | 6 | troop | ground | 0.8 | 1.0 | 3361 | 267 | 1.4 |  | 1 | 1.0 |  | 1 x GiantSkeletonBomb | tank | low |
| Giant Snowball | 2 | spell | air_ground |  |  |  | 192 |  |  | 1 |  |  |  | cycle, small_spell | medium |
| Goblin Barrel | 3 | spell | ground |  |  |  | 0 |  |  | 1 |  |  |  | utility_spell, win_condition | high |
| Goblin Cage | 4 | building | none | 5.0 | 0.0 | 780 |  | 10.0 |  | 1 | 1.0 | 20 | 1 x Goblin Brawler | building_defensive | high |
| Goblin Curse | 2 | spell | air_ground |  |  |  | 210 |  |  | 1 |  | 6.0 |  | cycle, small_spell | medium |
| Goblin Demolisher | 4 | troop | ground | 5.0 | 1.0 | 1300 | 186 | 1.2 | 1.5 | 1 | 1.0 |  |  | mini_tank, splash, support_dps | high |
| Goblin Drill | 4 | building | ground | 2.0 | 0.0 | 1440 |  | 1.1 |  | 1 | 1.0 | 9.0 | 2 x Goblin | building_spawner | low-medium |
| Goblin Gang | 3 | troop | air_ground | 0.5 | 2.0 | 202 | 120 | 1.1 |  | 6 | 1.0 |  |  | anti_air, swarm | low |
| Goblin Giant | 6 | troop | buildings | 1.2 | 1.0 | 3110 | 176 | 1.5 |  | 1 | 1.0 |  |  | tank, win_condition | medium |
| Goblin Hut | 4 | building | air_ground |  | 0.0 | 1228 |  | 10.0 |  | 1 | 1.0 | 30 | 1 x SpearGoblin | building_spawner | high |
| Goblin Machine | 5 | troop | ground | 1.2 | 1.0 | 2150 | 212 | 1.2 |  | 1 | 1.0 |  |  | mini_tank, support_dps | high |
| Goblins | 2 | troop | ground | 0.5 | 2.0 | 202 | 120 | 1.1 |  | 1 | 1.0 |  |  | cycle, support_dps | medium |
| Goblinstein | 5 | champion | air_ground | 5.5 | 1.0 | 721 | 92 | 1.8 |  | 2 | 1.0 |  |  | anti_air, support_dps | high |
| Golden Knight | 4 | champion | ground | 1.2 | 1.0 | 1800 | 160 | 0.9 |  | 1 | 1.0 |  |  | mini_tank, support_dps | low |
| Golem | 8 | troop | buildings | 0.75 | 0.75 | 5120 | 312 | 2.5 |  | 1 | 3.0 |  | 2 x Golemite | tank, win_condition | medium |
| Graveyard | 5 | spell | ground |  |  |  | 0 |  |  | 1 |  | 9.5 |  | utility_spell, win_condition | medium |
| Guards | 3 | troop | ground | 1.6 | 1.5 | 81 (+256) | 121 | 1.0 |  | 3 | 1.0 |  |  | swarm | high |
| Heal Spirit | 1 | troop | air_ground | 2.5 | 2.0 | 230 | 110 | 0.3 | 1.5 | 1 | 1.0 |  |  | anti_air, cycle, splash, support_dps | medium |
| Hog Rider | 4 | troop | buildings | 0.8 | 2.0 | 1697 | 318 | 1.6 |  | 1 | 1.0 |  |  | win_condition | medium |
| Hunter | 4 | troop | air_ground | 4.0 | 1.0 | 885 | 840 | 2.2 | 0.07 | 1 | 1.0 |  |  | anti_air, splash, support_dps | medium |
| Ice Golem | 2 | troop | buildings | 0.75 | 0.75 | 1228 | 84 | 2.5 |  | 1 | 1.0 |  |  | cycle, mini_tank | medium |
| Ice Spirit | 1 | troop | air_ground | 2.5 | 2.0 | 215 | 110 | 0.3 | 1.5 | 1 | 1.0 |  |  | anti_air, cycle, splash, support_dps | low |
| Ice Wizard | 3 | troop | air_ground | 5.5 | 1.0 | 688 | 90 | 1.7 | 1.0 | 1 | 1.0 |  |  | anti_air, splash, support_dps | low |
| Inferno Dragon | 4 | troop | air_ground | 3.5 | 1.0 | 1294 | 36 | 0.4 |  | 1 | 1.0 |  |  | anti_air, mini_tank, support_dps | medium |
| Inferno Tower | 5 | building | air_ground | 6.0 | 0.0 | 1749 | 42 | 0.4 |  | 1 | 1.0 | 30.0 |  | anti_air, building_defensive | high |
| Knight | 3 | troop | ground | 1.2 | 1.0 | 1766 | 202 | 1.2 |  | 1 | 1.0 |  |  | mini_tank, support_dps | medium |
| Lava Hound | 7 | troop | buildings | 3.5 | 0.75 | 3581 | 54 | 1.3 |  | 1 | 1.0 |  | 6 x LavaPups | tank, win_condition | medium |
| Lightning | 6 | spell | air_ground |  |  |  | 1056 |  |  | 1 |  | 1.5 |  | big_spell | high |
| Little Prince | 3 | champion | air_ground | 5.5 | 1.0 | 698 | 104 | 0.6 |  | 1 | 1.0 |  |  | anti_air, support_dps | medium |
| Lumberjack | 4 | troop | ground | 0.7 | 2.0 | 1282 | 242 | 0.8 |  | 1 | 1.0 |  | 1 x RageBarbarianBottle | mini_tank, support_dps | low |
| Magic Archer | 4 | troop | air_ground | 7.0 | 1.0 | 529 | 134 | 1.1 | 0.25 | 1 | 1.0 |  |  | anti_air, splash, support_dps | low |
| Mega Knight | 7 | troop | ground | 1.2 | 1.0 | 3993 | 268 | 1.7 | 1.3 | 1 | 1.0 |  |  | splash, tank | high |
| Mega Minion | 3 | troop | air_ground | 1.6 | 1.0 | 837 | 311 | 1.5 |  | 1 | 1.0 |  |  | anti_air, support_dps | medium |
| Mighty Miner | 4 | champion | ground | 1.6 | 1.0 | 2250 | 43 | 0.4 |  | 1 | 1.0 |  |  | mini_tank, support_dps | low |
| Miner | 3 | troop | ground | 1.2 | 1.5 | 1210 | 193 | 1.2 |  | 1 | 1.0 |  |  | mini_tank, support_dps, win_condition | low |
| Mini P.E.K.K.A | 4 | troop | ground | 0.8 | 1.5 | 1390 | 720 | 1.6 |  | 1 | 1.0 |  |  | mini_tank, support_dps | medium |
| Minion Horde | 5 | troop | air_ground | 1.6 | 1.5 | 230 | 117 | 1.0 |  | 6 | 1.0 |  |  | anti_air, swarm | medium |
| Minions | 3 | troop | air_ground | 1.6 | 1.5 | 230 | 117 | 1.0 |  | 3 | 1.0 |  |  | anti_air, swarm | medium |
| Mirror | 1 | spell | air_ground |  |  |  |  |  |  | 1 |  |  |  | cycle, utility_spell | medium |
| Monk | 5 | champion | ground | 1.2 | 1.0 | 2214 | 140 | 0.8 |  | 1 | 1.0 |  |  | mini_tank, support_dps | low |
| Mortar | 4 | building | ground | 11.5 | 0.0 | 1369 | 266 | 5.0 | 2.0 | 1 | 3.5 | 30.0 |  | building_siege, win_condition | medium |
| Mother Witch | 4 | troop | air_ground | 5.5 | 1.0 | 529 | 133 | 1.0 |  | 1 | 1.0 |  |  | anti_air, support_dps | low |
| Musketeer | 4 | troop | air_ground | 6.0 | 1.0 | 721 | 218 | 1.0 |  | 1 | 1.0 |  |  | anti_air, support_dps | medium |
| Night Witch | 4 | troop | ground | 1.6 | 1.0 | 906 | 314 | 1.3 |  | 1 | 1.0 |  | 1 x Bat | support_dps | low |
| P.E.K.K.A | 7 | troop | ground | 1.2 | 0.75 | 3760 | 816 | 1.8 |  | 1 | 1.0 |  |  | tank | medium |
| Party Hut | 5 | building | air_ground | 11.0 | 0.0 | 851 | 131 | 0.7 |  | 1 | 3.5 | 20.0 | 3 x SpearGoblinParty | anti_air, building_spawner | very low (stub) |
| Party Rocket | 5 | spell | air_ground |  |  |  | 1000 |  |  | 1 |  |  |  | big_spell | none |
| Phoenix | 4 | troop | air_ground | 1.6 | 1.0 | 1052 | 217 | 1.0 |  | 1 | 1.0 |  |  | anti_air, support_dps | medium |
| Poison | 4 | spell | air_ground |  |  |  | 728 |  |  | 1 |  | 8.0 |  | big_spell | low |
| Prince | 5 | troop | ground | 1.6 | 1.0 | 1920 | 392 | 1.4 |  | 1 | 1.0 |  |  | mini_tank, support_dps | medium |
| Princess | 3 | troop | air_ground | 9.0 | 1.0 | 261 |  | 3.0 | 2.5 | 1 | 1.0 |  |  | splash | low |
| Rage | 2 | spell | air_ground |  |  |  | 0 |  |  | 1 |  | 6.0 |  | cycle, utility_spell | medium |
| Ram Rider | 5 | troop | buildings | 0.8 | 1.0 | 1766 | 266 | 1.8 |  | 1 | 1.0 |  |  | win_condition | medium |
| Rascals | 5 | troop | air_ground | 0.8 | 1.0 | 1940 | 133 | 1.5 |  | 3 | 1.0 |  |  | anti_air, support_dps | low |
| Rocket | 6 | spell | air_ground |  |  |  | 1484 |  |  | 1 |  |  |  | big_spell | medium-high |
| Ronin | 5 | troop | ground | 1.2 | 1.5 | 1779 | 371 | 1.4 |  | 1 | 1.0 |  |  | mini_tank, support_dps | medium |
| Royal Delivery | 3 | spell | air_ground |  |  |  | 384 |  |  | 1 |  | 2.0 |  | utility_spell | medium |
| Royal Ghost | 3 | troop | ground | 1.2 | 1.5 | 1152 | 261 | 1.8 | 1.0 | 1 | 1.0 |  |  | mini_tank, splash, support_dps | low |
| Royal Giant | 6 | troop | buildings | 5.0 | 0.75 | 3164 | 307 | 1.7 |  | 1 | 1.0 |  |  | tank, win_condition | medium |
| Royal Hogs | 5 | troop | buildings | 0.75 | 2.0 | 837 | 74 | 1.2 |  | 4 | 1.0 |  |  | win_condition | low |
| Royal Recruits | 7 | troop | ground | 1.6 |  | 547 (+240) | 133 | 1.3 |  | 6 | 1.0 |  |  | swarm | high |
| Rune Giant | 4 | troop | buildings | 1.2 | 1.0 | 2662 | 120 | 1.5 |  | 1 | 1.0 |  |  | tank, win_condition | medium |
| Skeleton Army | 3 | troop | ground | 0.5 | 1.5 | 81 | 81 | 1.0 |  | 15 | 1.0 |  |  | swarm | high |
| Skeleton Barrel | 3 | troop | buildings | 0.35 | 1.5 | 532 |  | 0.3 |  | 1 | 1.0 |  | 1 x SkeletonContainer | win_condition | low |
| Skeleton Dragons | 4 | troop | air_ground | 3.5 | 1.5 | 560 | 161 | 1.9 | 0.8 | 2 | 1.0 |  |  | anti_air, splash, support_dps | medium |
| Skeleton King | 4 | champion | ground | 1.2 | 1.0 | 2300 | 205 | 1.6 | 1.3 | 1 | 1.0 |  |  | mini_tank, splash, support_dps | low |
| Skeletons | 1 | troop | ground | 0.5 | 1.5 | 81 | 81 | 1.0 |  | 3 | 1.0 |  |  | cycle, swarm | medium |
| Sparky | 6 | troop | ground | 5.0 | 0.75 | 1451 | 1331 | 4.0 | 1.8 | 1 | 1.0 |  |  | mini_tank, splash, support_dps | low |
| Spear Goblins | 2 | troop | air_ground | 5.5 | 2.0 | 133 | 81 | 1.7 |  | 3 | 1.0 |  |  | anti_air, cycle, swarm | medium |
| Spirit Empress | 3/6 | troop | ground | 1.2 | 1.5 | 1121 | 320 | 1.2 |  | 1 | 1.0 |  |  | mini_tank, support_dps | low |
| Suspicious Bush | 2 | troop | buildings | 0.5 | 1.0 | 81 | 0 | 1.0 |  | 1 | 1.0 |  | 2 x Bush Goblin | cycle, win_condition | medium |
| Terry | 4 | champion | buildings | 0.8 | 2.0 | 2300 | 350 | 1.6 |  | 1 | 1.0 |  |  | win_condition | high |
| Tesla | 4 | building | air_ground | 5.5 | 0.0 | 1182 | 230 | 1.1 |  | 1 | 1.0 | 25 |  | anti_air, building_defensive | high |
| The Log | 2 | spell | ground |  |  |  | 290 |  |  | 1 |  |  |  | cycle, small_spell | medium |
| Three Musketeers | 9 | troop | air_ground | 6.0 | 1.0 | 906 | 218 | 1.0 |  | 3 | 1.0 |  |  | anti_air, support_dps | low |
| Tombstone | 3 | building | ground |  | 0.0 | 530 |  | 10.0 |  | 1 | 1.0 | 30.0 | 4 x Skeleton | building_spawner | medium |
| Tornado | 3 | spell | air_ground |  |  |  | 177 |  |  | 1 |  | 1.05 |  | utility_spell | low |
| Valkyrie | 4 | troop | ground | 1.2 | 1.0 | 1907 | 267 | 1.5 | 2.0 | 1 | 1.0 |  |  | mini_tank, splash, support_dps | medium |
| Vines | 3 | spell | air_ground |  |  |  | 306 |  |  | 1 |  | 2.0 |  | utility_spell | medium |
| Void | 5 | spell | air_ground |  |  |  | 696 |  |  | 1 |  | 3.0 |  | big_spell | low |
| Wall Breakers | 2 | troop | buildings | 0.5 | 2.0 | 330 | 392 | 1.2 | 1.5 | 2 | 1.0 |  |  | cycle, splash, win_condition | low |
| Witch | 5 | troop | air_ground | 5.5 | 1.0 | 839 | 134 | 1.1 | 1.0 | 1 | 1.0 |  |  | anti_air, splash, support_dps | medium |
| Wizard | 5 | troop | air_ground | 5.5 | 1.0 | 755 | 281 | 1.4 | 1.5 | 1 | 1.0 |  |  | anti_air, splash, support_dps | medium |
| X-Bow | 6 | building | ground | 11.5 | 0.0 | 1600 | 61 | 0.3 |  | 1 | 3.5 | 30.0 |  | building_siege, win_condition | medium |
| Zap | 2 | spell | air_ground |  |  |  | 192 |  |  | 1 |  |  |  | cycle, small_spell | medium-high |
| Zappies | 4 | troop | air_ground | 4.5 | 1.0 | 529 | 116 | 2.1 |  | 3 | 1.0 |  |  | anti_air, swarm | medium |
