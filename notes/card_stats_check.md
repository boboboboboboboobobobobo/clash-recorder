# Card stats check (2026-12-03)

Read-only audit. Project side: `crsim.cards.card_spec(name, 11)` and `cards.json`. Current side: Clash Royale Fandom wiki card pages (fetched today through the MediaWiki API), cross-checked against official Supercell balance posts where one could be fetched.

**Level used: 11 (tournament standard) on both sides.** The account's own cards are far lower (Archers 5, Knight 4, Goblin Cage 5, Arrows 1, Skeletons 1, Giant 3, Musketeer 4, Mini P.E.K.K.A 5; enemy level assumed 4 in data/account_levels.json; tower levels are not in the notes). Level scaling is multiplicative, so the percentage gaps below apply at those levels too.

Cards checked (40): Archers, Knight, Goblin Cage, Arrows, Skeletons, Giant, Musketeer, Mini P.E.K.K.A (deck) + Goblins, Minions, Spear Goblins, Bomber, Valkyrie, Barbarians, Battle Ram, Cannon, Goblin Hut, Tombstone, P.E.K.K.A, Skeleton Army, Minion Horde, Heal Spirit, Fireball, Baby Dragon, Witch, Prince, Hog Rider, Wizard, Mega Knight, Zap, The Log, Goblin Barrel, Balloon, Inferno Tower, Mega Minion, Bats, Goblin Gang, Dart Goblin, Fire Spirit, Ice Spirit.

No discrepancy found (within rounding of 1-3 points): Knight, Goblin Cage (incl. Goblin Brawler), Valkyrie, Prince, Hog Rider, Mega Knight, Inferno Tower, Mega Minion, Goblin Hut, Goblin Barrel, all elixir costs, all air/ground/building targeting in crsim, all body counts except Goblins, Arrows radius 3.5, Fireball/Zap radius 2.5, building lifetimes, deploy times.

## (a) Discrepancies

| Card | Field | Project | Current | Source | Matters | Cross-check / note |
|---|---|---|---|---|---|---|
| Goblins | count | 3 | 4 | https://clashroyale.fandom.com/wiki/Goblins | large | wiki only (infobox x4 and card text); crsim uses a 3-body GoblinDummy patch, data/card_facts.json says count 1 |
| Goblins | damage | 120 | 125 | https://clashroyale.fandom.com/wiki/Goblins | small | https://supercell.com/en/games/clashroyale/blog/news/final-august-balance-changes-826/ |
| Goblins | first_hit_s | 0.4 | 0.6 | https://clashroyale.fandom.com/wiki/Goblins | small | wiki only |
| Skeleton Army | damage_per_skeleton | 51 | 81 | https://clashroyale.fandom.com/wiki/Skeleton_Army | large | wiki only; project gives the army's skeletons 51 but the Skeletons card 81 at the same level |
| Skeleton Army | hit_speed_s | 1.0 | 1.1 | https://clashroyale.fandom.com/wiki/Skeleton_Army | small | wiki only (history 6/10/2025) |
| Minions | hit_speed_s | 1.0 | 1.2 | https://clashroyale.fandom.com/wiki/Minions | large | https://supercell.com/en/games/clashroyale/blog/news/february-balance-changes-26/ |
| Minions | range_tiles | 1.6 | 2.5 | https://clashroyale.fandom.com/wiki/Minions | large | https://supercell.com/en/games/clashroyale/blog/release-notes/august-balance-changes-2 |
| Minions | damage | 117 | 107 | https://clashroyale.fandom.com/wiki/Minions | small | wiki only (history 6/10/2025, -9%); DPS falls 117 -> 89 with the hit-speed change |
| Minion Horde | range_tiles | 1.6 | 2.5 | https://clashroyale.fandom.com/wiki/Minion_Horde | large | https://supercell.com/en/games/clashroyale/blog/release-notes/august-balance-changes-2 |
| Minion Horde | damage | 117 | 107 | https://clashroyale.fandom.com/wiki/Minion_Horde | small | wiki only |
| Minion Horde | hit_speed_s | 1.0 | 1.1 | https://clashroyale.fandom.com/wiki/Minion_Horde | small | UNCERTAIN: Horde page says 1.1, Minions page and Supercell Feb 2026 say Minions 1.2 |
| Wizard | hitpoints | 720 | 832 | https://clashroyale.fandom.com/wiki/Wizard | large | wiki only (history 6/8/2024 +4.8%); project lets our Mini P.E.K.K.A (720) one-shot it, currently 755 < 832 needs two hits |
| Mini P.E.K.K.A | damage | 720 | 755 | https://clashroyale.fandom.com/wiki/Mini_P.E.K.K.A | small | wiki only |
| Mini P.E.K.K.A | hitpoints | 1361 | 1390 | https://clashroyale.fandom.com/wiki/Mini_P.E.K.K.A | small | wiki only |
| Giant | hitpoints | 4091 | 3968 | https://clashroyale.fandom.com/wiki/Giant | small | https://supercell.com/en/games/clashroyale/blog/news/february-balance-changes-26/ |
| Archers | damage | 107 | 112 | https://clashroyale.fandom.com/wiki/Archers | small | https://supercell.com/en/games/clashroyale/blog/release-notes/august-balance-changes-2 |
| Musketeer | first_hit_s | 0.8 | 0.7 | https://clashroyale.fandom.com/wiki/Musketeer | small | wiki only |
| Skeletons | hit_speed_s | 1.0 | 1.1 | https://clashroyale.fandom.com/wiki/Skeletons | small | wiki only (history 6/10/2025) |
| Arrows | crown_tower_fraction | 0.3 | 0.25 | https://clashroyale.fandom.com/wiki/Arrows | small | wiki table 93/366 = 25%; its history says 20% since 1/6/2026 (table not updated?) - either way below 0.30 |
| Spear Goblins | range_tiles | 5.5 | 5.0 | https://clashroyale.fandom.com/wiki/Spear_Goblins | small | https://supercell.com/en/games/clashroyale/blog/release-notes/august-balance-changes-2 |
| Spear Goblins | hit_speed_s | 1.7 | 1.6 | https://clashroyale.fandom.com/wiki/Spear_Goblins | small | https://supercell.com/en/games/clashroyale/blog/news/final-august-balance-changes-826/ |
| Bomber | hitpoints | 332 | 304 | https://clashroyale.fandom.com/wiki/Bomber | small | wiki only |
| Bomber | damage | 222 | 212 | https://clashroyale.fandom.com/wiki/Bomber | small | wiki only |
| Barbarians | hitpoints | 670 | 716 | https://clashroyale.fandom.com/wiki/Barbarians | small | https://supercell.com/en/games/clashroyale/blog/release-notes/march-balance-changes-2026/ and https://supercell.com/en/games/clashroyale/blog/news/final-august-balance-changes-826/ |
| Barbarians | hit_speed_s | 1.3 | 1.4 | https://clashroyale.fandom.com/wiki/Barbarians | small | https://supercell.com/en/games/clashroyale/blog/release-notes/march-balance-changes-2026/ |
| Battle Ram | barbarian_hitpoints | 670 | 716 | https://clashroyale.fandom.com/wiki/Battle_Ram | small | same Barbarian change |
| Cannon | hit_speed_s | 0.9 | 1.0 | https://clashroyale.fandom.com/wiki/Cannon | small | wiki only (history 4/3/2025); 10% less DPS |
| Cannon | first_hit_s | 0.9 | 1.0 | https://clashroyale.fandom.com/wiki/Cannon | small | wiki only |
| P.E.K.K.A | damage | 816 | 842 | https://clashroyale.fandom.com/wiki/P.E.K.K.A | small | wiki only (history 6/7/2026 +3%) |
| Baby Dragon | damage | 160 | 168 | https://clashroyale.fandom.com/wiki/Baby_Dragon | small | wiki only |
| Baby Dragon | splash_radius | 1.2 | 1.5 | https://clashroyale.fandom.com/wiki/Baby_Dragon | small | wiki only |
| Witch | splash_radius | 1.0 | 1.5 | https://clashroyale.fandom.com/wiki/Witch | small | wiki only |
| Dart Goblin | damage | 131 | 156 | https://clashroyale.fandom.com/wiki/Dart_Goblin | small | https://supercell.com/en/games/clashroyale/blog/release-notes/august-balance-changes-2 (wiki history also lists -8% on 12/1/2026 that its table does not show) |
| Dart Goblin | hit_speed_s | 0.7 | 0.8 | https://clashroyale.fandom.com/wiki/Dart_Goblin | small | https://supercell.com/en/games/clashroyale/blog/release-notes/august-balance-changes-2 |
| The Log | damage | 290 | 268 | https://clashroyale.fandom.com/wiki/The_Log | small | wiki only |
| The Log | crown_tower_fraction | 0.3 | 0.13 | https://clashroyale.fandom.com/wiki/The_Log | small | wiki table 35/268 |
| Fireball | crown_tower_fraction | 0.3 | 0.25 | https://clashroyale.fandom.com/wiki/Fireball | small | wiki history 1/6/2026; table 159/688 = 23% |
| Zap | crown_tower_fraction | 0.3 | 0.25 | https://clashroyale.fandom.com/wiki/Zap | small | wiki table 48/192 |
| Balloon | death_damage | 150 | 240 | https://clashroyale.fandom.com/wiki/Balloon | small | wiki only; 240 kills Minions (230), 150 does not |
| Bats | hit_speed_s | 1.3 | 1.2 | https://supercell.com/en/games/clashroyale/blog/release-notes/march-balance-changes-2026/ | small | Supercell post; wiki table still shows 1.3 but its history lists the change |
| Heal Spirit | hitpoints | 230 | 215 | https://clashroyale.fandom.com/wiki/Heal_Spirit | small | https://supercell.com/en/games/clashroyale/blog/news/final-august-balance-changes-826/ |
| Fire Spirit | hitpoints | 230 | 215 | https://clashroyale.fandom.com/wiki/Fire_Spirit | small | https://supercell.com/en/games/clashroyale/blog/news/final-august-balance-changes-826/ |
| Fire Spirit | range_tiles | 2.0 | 2.5 | https://clashroyale.fandom.com/wiki/Fire_Spirit | small | wiki only |
| Ice Spirit | hitpoints | 230 | 215 | https://clashroyale.fandom.com/wiki/Ice_Spirit | small | https://supercell.com/en/games/clashroyale/blog/news/final-august-balance-changes-826/ |
| Ice Spirit | freeze_s | 1.2 | 1.1 | https://clashroyale.fandom.com/wiki/Ice_Spirit | small | wiki only |
| Minions / Bats / Mega Minion / Baby Dragon | cards.json hits | air | both (Air & Ground) | https://clashroyale.fandom.com/wiki/Minions | small | cards.json only (fallback path in cardlogic.py); crsim already has air+ground |

## (b) Cards the project has no data for

All 40 cards load through crsim/cards.py. Missing only from `cards.json` (costs / targets / counters table):

| Card | Missing in | Current basics | Source |
|---|---|---|---|
| Battle Ram | cards.json | {"cost": 4, "targets": "buildings", "kind": "troop"} | https://clashroyale.fandom.com/wiki/Battle_Ram |
| Goblin Hut | cards.json | {"cost": 4, "targets": "spawns Spear Goblins (air & ground)", "kind": "building"} | https://clashroyale.fandom.com/wiki/Goblin_Hut |
| Minion Horde | cards.json | {"cost": 5, "targets": "air & ground", "kind": "troop", "count": 6} | https://clashroyale.fandom.com/wiki/Minion_Horde |
| Heal Spirit | cards.json | {"cost": 1, "targets": "air & ground", "kind": "troop"} | https://clashroyale.fandom.com/wiki/Heal_Spirit |
| Goblin Brawler | cards.json (classifier class; it is the Goblin Cage's unit, not a card) | {"hp_l11": 1080, "damage_l11": 337, "hit_speed_s": 1.1} | https://clashroyale.fandom.com/wiki/Goblin_Cage |

## (c) Counter table: our 8 cards vs the 15 most common opponent cards

Deck: Archers, Knight, Goblin Cage, Arrows, Skeletons, Giant, Musketeer, Mini P.E.K.K.A. Note Arrows is level 1 on this account, so 'Arrows kills it' rows may fail against level 4+ swarms.

| Opponent card | Our answer | Where / how | Basis |
|---|---|---|---|
| Goblins | Archers | at a distance behind the tower-side so they shoot first; or Skeletons in the centre to stall under tower fire. Arrows only if it also hits more (negative trade) | source https://clashroyale.fandom.com/wiki/Goblins |
| Minions | Archers (near tower so it helps); Arrows is a neutral trade | Do not rely on Musketeer if Minions can be dropped on top of her | source https://clashroyale.fandom.com/wiki/Minions |
| Archers | Knight | middle of our side, slightly toward the counter-push lane, so both Archers turn onto him | source https://clashroyale.fandom.com/wiki/Archers |
| Skeletons | none worth a card: tower, or whatever troop is already there | - | my inference |
| Mini P.E.K.K.A | Skeletons | in his path inside tower range so he wastes slow swings; Goblin Cage in the centre as second choice | Skeletons: source https://clashroyale.fandom.com/wiki/Skeletons ; Cage: my inference |
| Giant | Mini P.E.K.K.A | on/behind the Giant once he has crossed; kill support first if it is weak. Goblin Cage centre to pull him | card: source https://clashroyale.fandom.com/wiki/Giant ; placement and Cage: my inference |
| Skeleton Army | Arrows; or Archers | Archers at a distance with tower help; Arrows when it is on our Giant/Mini P.E.K.K.A | source https://clashroyale.fandom.com/wiki/Skeleton_Army |
| Musketeer | Skeletons | directly on top of her inside tower range; Knight or Mini P.E.K.K.A on top also works | Skeletons: source https://clashroyale.fandom.com/wiki/Skeletons ; others: my inference |
| Minion Horde | Arrows | on the horde as it crosses; keep Arrows in hand once a Horde has been seen | source https://clashroyale.fandom.com/wiki/Minion_Horde |
| Bomber | Knight or Mini P.E.K.K.A | dropped on top of him; never Arrows (bad trade) | source https://clashroyale.fandom.com/wiki/Bomber |
| Valkyrie | Archers or Skeletons | at a distance to stall her while the tower shoots; do NOT fight her 1v1 with Mini P.E.K.K.A or swarms next to her | source https://clashroyale.fandom.com/wiki/Valkyrie |
| Knight | Musketeer (or Mini P.E.K.K.A) | Musketeer at range behind the tower; Mini P.E.K.K.A on him if he tanks for something | source https://clashroyale.fandom.com/wiki/Musketeer and https://clashroyale.fandom.com/wiki/Knight |
| Barbarians | Knight in front + Archers/Musketeer behind, or Goblin Cage centre | Arrows does not kill them | Arrows fact: source https://clashroyale.fandom.com/wiki/Barbarians ; answer: my inference |
| Cannon | Musketeer | behind our Giant: range 6 outranges the Cannon's 5.5 so she kills it unanswered | source https://clashroyale.fandom.com/wiki/Musketeer |
| Goblin Hut | Musketeer / Archers snipe; Arrows on the stacked Spear Goblins | attack the other lane with Giant; never walk Giant straight into the hut | source https://clashroyale.fandom.com/wiki/Goblin_Hut |

## (d) Could not verify

- No second independent stat table: royaleapi.com, statsroyale.com and liquipedia returned 403, fandom HTML 402 (read through its MediaWiki API instead), deckshop card pages show cost only, and the RoyaleAPI cr-api-data JSON is still the 2023-10-18 file the project already uses. Rows marked 'wiki only' rest on the Fandom wiki alone; rows with a supercell.com URL were confirmed in official balance posts.
- Tombstone spawn interval: wiki infobox says 4 s, wiki text says 2 Skeletons every 3.5 s (project uses 3.5). Not resolved.
- Cannon damage: wiki history lists -5% on 6/4/2026 but its level-11 table still shows 212 (= project). Not resolved.
- Arrows crown-tower share: 25% (table) or 20% (history, 1/6/2026).
- Minion Horde hit speed: 1.1 (Horde page) or 1.2 (Minions page, Supercell Feb 2026).
- Dart Goblin damage: 156 (table, Supercell Aug 2025) or about 143 if the wiki's 12/1/2026 -8% line is right.
- Goblin Barrel / Goblin Gang goblins: sub-pages still show damage 120 and first hit 0.4 while the Goblins page shows 125 / 0.6; Goblin Gang / Goblin Hut Spear Goblins show hit speed 1.7 vs 1.6. Probably stale sub-pages; not confirmed.
- Goblins count 4: only the wiki (no official post fetched for it).
- Opponent levels: the recorder does not read them (project assumes 4). All comparisons are at level 11; percentage gaps carry to other levels because level scaling is multiplicative, but absolute numbers and one-shot thresholds at levels 1-5 were not checked.
- Opponent frequency: state/events.jsonl enemy_deploy rows carry no card name, so the opponent list comes from notes/opponent_deck_retyped.md, the SVM class list and planner_shadow.jsonl, padded with common low-arena cards.
- Evolution and Hero forms of any card were not checked.
