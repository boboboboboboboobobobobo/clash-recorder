# Air troops, champions, spirits and legendaries: knowledge index

Data: `data/cards_knowledge/air_champions.json` (schema in its `meta`). Generated 2026-11-26. Card pool: PocketGamer season 88 list (2026-11-16) and Pocket Tactics list (2026-08-14).

## Rules that changed in 2026

- Champion ability = single use per deployment since 2026-08-04 (no cooldown); Boss Bandit is the exception (SC0826).
- Fire/Ice/Heal/Electro Spirit: hp 230 -> 215; they no longer connect to Crown Towers on their own; Electro Spirit chain range 4 -> 3 (SC0826).
- Only one champion/hero per deck; ability icon appears after the champion is placed.

## Confidence

- high (0): none
- medium (25): Minions, Minion Horde, Mega Minion, Baby Dragon, Inferno Dragon, Balloon, Lava Hound, Skeleton Dragons, Bats, Electro Dragon, Phoenix, Archer Queen, Little Prince, Boss Bandit, Fire Spirit, Ice Spirit, Electro Spirit, Heal Spirit, Night Witch, Lumberjack, Ice Wizard, Princess, Electro Wizard, Sparky, Bandit
- low (17): Flying Machine, Skeleton Barrel, Golden Knight, Skeleton King, Mighty Miner, Monk, Goblinstein, Terry, Mother Witch, Magic Archer, Miner, Royal Ghost, Ram Rider, Fisherman, Spirit Empress, Goblin Giant, Ice Golem

## Cards

| Card | Type | Cost | Rarity | Targets | HP L11 | Ability | Conf |
|---|---|---|---|---|---|---|---|
| Minions | troop | 3 | common | both | 230 | - | medium |
| Minion Horde | troop | 5 | common | both | 230 | - | medium |
| Mega Minion | troop | 3 | rare | both | 837 | - | medium |
| Baby Dragon | troop | 4 | epic | both | 1152 | - | medium |
| Inferno Dragon | troop | 4 | legendary | both | 1294 | - | medium |
| Balloon | troop | 5 | epic | buildings | 1680 | - | medium |
| Lava Hound | troop | 7 | legendary | buildings | 3581 | - | medium |
| Flying Machine | troop | 4 | rare | both | 614 | - | low |
| Skeleton Dragons | troop | 4 | common | both | 560 | - | medium |
| Bats | troop | 2 | common | both | 81 | - | medium |
| Electro Dragon | troop | 5 | epic | both | 950 | - | medium |
| Phoenix | troop | 4 | legendary | both | 1052 | - | medium |
| Skeleton Barrel | troop | 3 | common | buildings | 532 | - | low |
| Archer Queen | champion | 5 | champion | both | 1000 | Cloaking Cape (1) | medium |
| Golden Knight | champion | 4 | champion | ground | 1800 | Dashing Dash (1) | low |
| Skeleton King | champion | 4 | champion | ground | 2300 | Soul Summoning (2) | low |
| Mighty Miner | champion | 4 | champion | ground | 2250 | Explosive Escape (1) | low |
| Monk | champion | 5 | champion | ground | 2214 | Pensive Protection (1) | low |
| Little Prince | champion | 3 | champion | both | 698 | Royal Rescue (3) | medium |
| Goblinstein | champion | 5 | champion | both | 721 | Lightning Link (2) | low |
| Boss Bandit | champion | 6 | champion | ground | 2624 | Getaway Grenade (1) | medium |
| Terry | champion | 4 | champion | buildings | 2300 | Hoggy Heights (1) | low |
| Fire Spirit | troop | 1 | common | both | 215 | - | medium |
| Ice Spirit | troop | 1 | common | both | 215 | - | medium |
| Electro Spirit | troop | 1 | common | both | 215 | - | medium |
| Heal Spirit | troop | 1 | rare | both | 215 | - | medium |
| Mother Witch | troop | 4 | legendary | both | 529 | - | low |
| Night Witch | troop | 4 | legendary | ground | 907 | - | medium |
| Lumberjack | troop | 4 | legendary | ground | 1282 | - | medium |
| Ice Wizard | troop | 3 | legendary | both | 688 | Freeze (Hero Ice Wizard) (2) | medium |
| Princess | troop | 3 | legendary | both | 261 | - | medium |
| Magic Archer | troop | 4 | legendary | both | 529 | - | low |
| Electro Wizard | troop | 4 | legendary | both | 713 | - | medium |
| Miner | troop | 3 | legendary | ground | 1210 | - | low |
| Sparky | troop | 6 | legendary | ground | 1452 | - | medium |
| Bandit | troop | 3 | legendary | ground | 907 | - | medium |
| Royal Ghost | troop | 3 | legendary | ground | 1210 | - | low |
| Ram Rider | troop | 5 | legendary | buildings | 1697 | - | low |
| Fisherman | troop | 3 | legendary | ground | 871 | - | low |
| Spirit Empress | troop | 3 | legendary | ground | 1318 | - | low |
| Goblin Giant | troop | 6 | epic | buildings | 3233 | - | low |
| Ice Golem | troop | 2 | rare | ground | 1315 | - | low |

## Not covered

- Mega Knight (ground agent)
- Super cards (Super Witch, Super Lava Hound, Super Magic Archer, Santa Hog Rider, Super Ice Golem, Super Mini P.E.K.K.A, Super Archers)
- Hero variants (Hero Magic Archer, Hero Ice Golem, Hero Tombstone, Hero Berserker, Hero Mega Minion, Hero Goblins, Hero Barbarian Barrel)
- Goblin Machine, Royal Chef, Ronin, Goblin Demolisher, Rune Giant, Berserker, Goblin Brawler (ground/other agents; present in the 2026 pool)
- Dagger Duchess, Cannoneer (tower troops)
- Night Witch bats (excluded by brief)
- Lava Pup, Reborn Phoenix as separate entries (sub-units)

## Not done / not verified

- No YouTube transcripts were read this session (browser not used: WebFetch returned 402/403/404/405 for fandom, royaleapi, statsroyale, deckshop, sportskeeda, noff.gg and Supercell support; only Supercell blog, Pocket Tactics, PocketGamer, allthings.how, timesaver.gg, theriagames.com and web search summaries worked).
- All how_to_play/how_to_defend entries are Claude knowledge (source K) plus arithmetic; nothing was tested in a match. Placement rows are interpretations on the tiles.py grid.
- Ability numbers for Golden Knight, Skeleton King, Mighty Miner, Monk, Terry come from search summaries only; exact durations/chain counts are not verified.
- arena_unlock is the RoyaleAPI 2023 arena index and is null for cards released later (Goblinstein, Boss Bandit, Spirit Empress); Little Prince 18 per TS1110.

## Sources

- RA23: RoyaleAPI cr-api-data via data/cards_all.json (hp/damage/speed/range/hit speed by level) (upstream commit 2023-10-18, read from local file 2026-11-26)
- RAcards: RoyaleAPI cr-api-data cards.json 'arena' index (data/raw/cr-api-data/cards.json) (2023-10-18)
- PT0814: Pocket Tactics, All Clash Royale cards (HP at tournament standard level 11, DPS, ability cost shown as (+X)) (page says last updated 2026-08-14; fetched 2026-11-26)
- SC0826: Supercell, Final August balance changes (Aug 4 and Aug 26 2026) (2026-08 (fetched 2026-11-26))
- SC0804: Supercell, August balance changes (work-in-progress version, Aug 2026) (2026-08 (fetched 2026-11-26))
- PG1116: PocketGamer tier list season 88, version 16.635.7 (2026-11-16 (fetched 2026-11-26))
- AT0910: allthings.how, Clash Royale heroes and champions tier list (updated 2026-09-10 (fetched 2026-11-26))
- TS1110: Timesaver, Little Prince guide (published 2026-11-09, updated 2026-11-10 (fetched 2026-11-26))
- TG0402: Theria Games, Boss Bandit guide (2025-04-02 (fetched 2026-11-26))
- WS_CH: Web search summary: champion abilities (Sportsdunia, Sportskeeda, HighGround, Supercell support titles) (searched 2026-11-26)
- WS_SE: Web search summary: Spirit Empress (RoyaleAPI blog 2025-07, MobileMatters, noff.gg, 1v9, ofzenandcomputing) (searched 2026-11-26)
- WS_GS: Web search summary: Goblinstein (RoyaleAPI blog 2024-10, Sportskeeda) (searched 2026-11-26)
- WS_TERRY: Web search summary: Terry (fandom Version History, gamerstones, pocketgamer) (searched 2026-11-26)
- WS_BB: Web search summary: Boss Bandit, Little Prince, champion cost conflicts (fandom, Pocket Tactics, Sportsdunia) (searched 2026-11-26)
- TILES: clash_recorder/tiles.py grid (2026-11)
- K: Claude general game knowledge (card behaviour, matchups, placements) (knowledge to 2025 plus reasoning)
