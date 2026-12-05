# Deck and synergy research (2026-11-26)

Data files: `data/decks.json` (per arena: available cards, listed decks, my recommended deck, upgrade costs), `data/synergies.json` (pairs, triples, anti-synergies, counters, advisor rule coverage). Tests: `tests/test_decks_data.py`.
Nothing here was tested in a live match. Sources: [RT] royaletracker.gg/best-decks/arena-1..8 (fetched today), [PT] pockettactics.gg/clash-royale/arenas (Oct 3 2026), [U23] data/unlocks.json (RoyaleAPI 2023), [V*] transcripts already read in `notes/research_round2.md` (Vlakx arenas, Hypo 22 win conditions, Sweep, OJ+Sweep, Not Satoshi overlevelled, Miyagi). I did NOT read new YouTube transcripts this session; RoyaleAPI, deckshop and the fandom wiki were unreachable (wiki 402, one other host refused).

## Account now
~440 trophies = arena 2 (Bone Pit, 300-600). Owned: Knight 4, Archers 5, Minions 3, Arrows 1, Spear Goblins 4, Giant 3, Musketeer 4, Mini P.E.K.K.A 5, Skeletons 1, Fireball 3, Goblin Cage 5, Valkyrie (unknown, assumed 3). Counts are from 2026-11-25 and stale.

## Unlocks per arena (U23, cross-checked with PT; "unlock" = enters chest drops, not owned)
| Arena (trophies) | New cards |
|---|---|
| 0 Training Camp | Knight, Archers, Giant, Minions, Musketeer, Mini P.E.K.K.A, Fireball, Arrows |
| 1 Goblin Stadium (0-300) | Goblins, Spear Goblins, Goblin Hut, Goblin Cage |
| 2 Bone Pit (300-600) | Skeletons, Valkyrie, Bomber, Tombstone |
| 3 Barbarian Bowl (600-1000) | Barbarians, Battle Ram, Mega Minion, Cannon |
| 4 Spell Valley (1000-1300) | Wizard, Fire Spirit, Electro Spirit, Inferno Tower, Bomb Tower, Skeleton Dragons (2023) / Skeleton Tower (PT) |
| 5 Builder's Workshop (1300-1600) | Hog Rider, Bats, Flying Machine, Mortar, Rocket, Zap |
| 6 P.E.K.K.A's Playhouse (1600-2000) | P.E.K.K.A, Witch, Skeleton Army, Baby Dragon, Guards, Goblin Barrel (first epics) |
| 7 Royal Arena (2000-2300) | Balloon, Prince, Dark Prince, Royal Giant, Royal Hogs, Royal Recruits, Three Musketeers |
| 8 Frozen Peak (2300-2600) | Ice Spirit, Ice Golem, Giant Skeleton, Battle Healer, Freeze, Lightning, Giant Snowball (+ Cannoneer, Vines per PT) |
| 9 Jungle Arena (2600-3000) | Dart Goblin, Goblin Gang, Skeleton Barrel, Goblin Giant, Barbarian Hut, Poison, Barbarian Barrel (+ Berserker, Rune Giant) |
Arenas 10-18 are in decks.json from the 2023 table only (10 Hog Mountain: Golem, Minion Horde, Tesla, X-Bow...; 11: legendaries). Discrepancies: PT adds Skeleton Tower (4), Cannoneer/Vines (8), Berserker/Rune Giant (9), Dagger Duchess (11), Goblin Demolisher (12); the 2023 data lists Super Witch and Santa Hog Rider in arena 5, which are not real unlocks.

## Recommended path for this account (my judgment; confidence per arena in decks.json)
1. NOW (arena 2): **Giant, Mini P.E.K.K.A, Musketeer, Archers, Goblin Cage, Fireball, Skeletons, Knight** (avg 3.5). Arrows is level 1, so Fireball is the spell; Skeletons are the 1-elixir decoy. deckbuilder's own pick (Arrows, Skeletons, Spear Goblins, no Knight/Fireball, avg 3.25) is within noise; either is fine. [RT] puts Cage at 52.0% (S tier), Giant 47.7% and Musketeer 47.6% (D), but its card table is identical on every arena page so it is probably one global table: low confidence.
2. Arena 3 (600): add Valkyrie once advise.py has a rule: Giant, Mini P.E.K.K.A, Valkyrie, Musketeer, Minions, Archers, Skeletons, Fireball. New cards worth chasing: Mega Minion, Cannon (a second building).
3. Arena 5 (1300): all-owned deck [RT deck 3]: Giant, Mini P.E.K.K.A, Valkyrie, Musketeer, Minions, Archers, Fireball, Arrows. Zap replaces Arrows. Hog Rider unlocks, but Hog cycle needs skill and the advisor has no play rule for our own Hog.
4. Arena 6-8: keep the Giant shell, add Witch/Baby Dragon/Ice Spirit as they drop (low confidence: RT lists only Hog/Goblin Barrel/Royal Giant decks there).
Next 3 unlocks that matter: Mega Minion (arena 3), Wizard (arena 4; every arena-4 opponent runs one, Fireball is the answer, ours adds splash behind the Giant), Zap (arena 5). Hog Rider (arena 5) matters mostly for what the enemy does.

## Opponent behaviour by arena (V1 Vlakx)
Arenas 1-3: half the opponents throw a Giant at the bridge; defend first, then Giant behind survivors, punish those who spend all 10. Arena 4: everyone has a Wizard. Arena 5: Hog appears, pull it to the middle, do not spend everything on the first push. Arena 6: let their push cross, defend with the towers. Arena 7: need win condition + air answer + cheap cards.

## Levels (point 3)
Level numbering is shared: a rare starts at 3, epic at 6, legendary at 9 [U23 rarities], about +10% hit points or damage per level (cardstats). No source says the matchmaker equalises levels at low arenas; enemy level 4 is an assumption in account_levels.json. Not Satoshi (overlevelled video, one source): cheap cards (Skeletons, Knight) neutralise overlevelled troops by stretching pushes across both towers, and overlevelled opponents overspend; he also says avoid heavy beatdown when underlevelled, which our Giant deck contradicts (flagged in round 2). Practical: prefer cards where we are relatively high (Archers 5, Mini P.E.K.K.A 5, Cage 5), avoid Arrows until it is level 3+, and fix the level-1 Arrows/Skeletons first because they are the cheapest.

## Upgrade priority and costs (point 4; 2023 tables, matched to the account for levels 1-5 only)
Per step (cards / gold): common 2/5, 4/20, 10/50, 20/150, 50/400, 100/1000; rare from L3: 2/50, 4/150, 10/400, 20/1000, 50/2000.
1. Skeletons L1 to L5 now: 36 cards (have 50), 225 gold total.
2. Knight L4 to 5: 3 more cards (17/20), 150 gold. 3. Arrows 1 to 2: 1 more card, 5 gold. 4. Giant 3 to 4: 1 more card (1/2), 50 gold. 5. Fireball 3 to 4: same (count unconfirmed). 6. Musketeer 4 to 5: 3 more cards, 150 gold. 7. Mini P.E.K.K.A 5 to 6: 4 more, 400 gold. 8. Cage 5 to 6: 10 cards, 400 gold. Archers 5 to 6 needs 50 cards: ignore. Full table: decks.json `upgrade_costs`.

## Synergies (details and weights in synergies.json)
Strongest: Giant + Mini P.E.K.K.A (0.95: tank plus the same card answers the enemy Giant), Giant + Musketeer (0.9), Fireball + Hog Rider (0.75, for later), Witch/Wizard + Giant (0.7-0.75), Giant + Valkyrie (0.7), Valkyrie + Musketeer (0.6), Cage + Mini P.E.K.K.A defence (0.5). Anti: Giant against an Inferno Tower (build the Giant in the back and bait the building), Archers + Musketeer + Minions stacking one weakness to Arrows/Fireball, overspending on Giant + Cage + Mini P.E.K.K.A in single elixir. Counters: Giant by Inferno Tower/Dragon/Mini P.E.K.K.A/Elite Barbs [V2]; Hog by Cannon/Cage/Tombstone/Mini P.E.K.K.A [V2]; Skeletons by any small spell; Battle Ram by Mini P.E.K.K.A/Prince, not by spell [V2].

## Advisor rule coverage (read-only scan of advise.py)
Full rules: Giant, Mini P.E.K.K.A, Musketeer, Knight, Archers, Minions, Arrows, Spear Goblins, Skeletons, Goblin Cage, Fireball (spell aim table). Partial (enemy-side only): Hog Rider, Bomber, Wizard, Battle Ram, Cannon, Tombstone, Zap, Goblins. None: Valkyrie, Mega Minion, Barbarians, Witch, Skeleton Army, Baby Dragon, Ice Spirit.

## deckbuilder.py (read only): changes suggested
1. ASSUMED_OWNED Valkyrie L3 is fine, but its advisor penalty ("advisor has rules") would never favour it; fine until advise.py gets a rule.
2. Pools with Inferno Tower (arena 4+) win the heuristic because it is a "defensive_building"; the builder cannot tell that an Inferno Tower is a counter to our own Giant's push lane (advise rule 6). Consider penalising a deck with Giant + Inferno Tower less in score only after rule 6 supports own buildings.
3. Exhaustive search over a pool of 22+ cards runs several minutes; add a cap or hill-climb below MAX_COMBOS (currently 400,000).

## Low-confidence items
RT card win rates (identical across arenas, no definitions), RT decks that include higher-arena cards (arena-5 Giant Witch / Hog Cycle), Valkyrie's level, arena 4 Skeleton Dragons vs Skeleton Tower, all arena 6-8 recommendations (my adaptation), arena 10+ unlocks (2023), 2026 upgrade costs beyond level 5, enemy level assumption, every counter marked source K (general knowledge).
