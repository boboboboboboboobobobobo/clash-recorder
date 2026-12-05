# Spells and buildings: expert knowledge index

Generated 2026-11-26 from `data/cards_knowledge/spells_buildings.json` (source of truth). Nothing verified in a live match.

Roster checked 2026-11-26: RoyaleAPI card list plus 2026 patch trackers (no Fandom/RoyaleAPI page access). Levels: Supercell notes use level 11; DERIVED values flagged in the JSON.

## 2025-2026 changes that matter

- 1 Jun 2026: blanket crown-tower damage cut (Arrows 75, Fireball 172 -> 159 in Sep, Rocket 342, Zap 48, Log 35, Snowball 45, Freeze 37, Poison 168, Earthquake 159->147, Lightning 265, Vines 70, Rage 45). Earlier: Arrows radius 3.5 (Mar 2025), Log CT 44 (Mar 2025).
- Void reworked 4 Aug 2026 to 5 elixir (696 / 294-307 / 153 per hit). Freeze 3.5 s (Sep 2026), 148 dmg (Dec 2025). Royal Delivery 384. Barbarian Barrel 215 (Oct 2026). Graveyard 12 skeletons.
- Buildings: Tesla 25 s life and 1182 hp, Furnace range 5.5, Cannon 202 dmg, Mortar 4.7 s, X-Bow 0.4 s / 61 dmg, Elixir Collector 110 s / 15 s, Goblin Drill tower-spawn damage 20.
- New cards since the 2023 dataset: Goblin Curse (2024), Vines (Sep 2025), Void; Ronin (Jul 2026) is a troop.

## Evolutions and heroes (spells and buildings only)

- Zap: Evolution (listed)
- Giant Snowball: Evolution: roll range 4 tiles (Aug 2026), slowdown 3 s (May 2026)
- Goblin Barrel: Evolution: decoy goblin damage 66 (Aug 2026)
- Cannon: Evolution: barrage damage 261 (Oct 2026)
- Mortar: Evolution: hit speed 4.7 s, goblin deploy 0.5 s
- Tesla: Evolution: pulse damage 148 (May 2026)
- Furnace: Evolution: hot spawn speed 2.4 s (Sep 2025)
- Goblin Cage: Evolution: 2 cycles, dps 366, capture cooldown 0.3 s (Aug 2026)
- Goblin Drill: Evolution: resurface goblins (1 on second since May 2026)
- Tombstone (hero): Hero (Jun 2026): Regal Revival (5 elixir) summons Tomb Queen
- Barbarian Barrel (hero): Hero (Mar 2026): reroll range 3 tiles (May 2026)

No evolution found: Arrows, Fireball, The Log, Rocket, Lightning, Poison, Freeze, Rage, Tornado, Earthquake, Graveyard, Clone, Royal Delivery, Inferno Tower, Bomb Tower, X-Bow, Tombstone (hero only), Goblin Hut, Barbarian Hut, Elixir Collector, Vines, Void, Goblin Curse, Mirror (Evo Mirror reported, unverified)

## Cards

| Card | Type | Cost | Rarity | Key number | Confidence |
|---|---|---|---|---|---|
| Arrows | spell | 3 | common | 366 | medium-high (numbers) / medium (placement) |
| Fireball | spell | 4 | rare | 689 | medium-high |
| Zap | spell | 2 | common | 192 | medium-high |
| The Log | spell | 2 | legendary | 290 | medium (damage derived) |
| Rocket | spell | 6 | rare | 1484 | medium-high |
| Lightning | spell | 6 | epic | 1056 | medium |
| Poison | spell | 4 | epic | - | medium-low (dps derived; cross-check range given) |
| Freeze | spell | 4 | epic | 148 | medium-high (numbers) / medium (use) |
| Rage | spell | 2 | epic | - | medium |
| Tornado | spell | 3 | epic | - | medium |
| Earthquake | spell | 3 | rare | - | medium |
| Graveyard | spell | 5 | legendary | - | medium |
| Barbarian Barrel | spell | 2 | epic | 215 | medium-low |
| Goblin Curse | spell | 2 | epic | - | low-medium (several numbers from search summaries) |
| Vines | spell | 3 | epic | 306 | medium-low (mixed levels in sources) |
| Clone | spell | 3 | epic | - | low-medium |
| Giant Snowball | spell | 2 | common | 192 | medium |
| Royal Delivery | spell | 3 | common | 384 | low-medium |
| Void | spell | 5 | epic | 696 | low-medium (radius unverified) |
| Mirror | spell | 1 | epic | - | low |
| Goblin Barrel | spell | 3 | epic | - | medium-low |
| Party Rocket | spell | 5 | legendary | - | very low (stub) |
| Cannon | building | 3 | common | 202 | medium-high |
| Goblin Hut | building | 5 | rare | 1180 | low-medium |
| Mortar | building | 4 | common | 266 | medium |
| Inferno Tower | building | 5 | rare | 1749 | medium |
| Bomb Tower | building | 4 | rare | 222 | medium |
| Barbarian Hut | building | 6 | rare | 1166 | low |
| Tesla | building | 4 | common | 230 | medium |
| Elixir Collector | building | 6 | rare | - | low-medium |
| X-Bow | building | 6 | epic | 61 | medium |
| Tombstone | building | 3 | rare | 530 | medium-low |
| Furnace | building | 4 | rare | 848 | low-medium |
| Goblin Cage | building | 4 | rare | 742 | medium |
| Goblin Drill | building | 4 | epic | 1440 | low-medium |
| Party Hut | building | 5 | legendary | 131 | very low (stub) |

## Per card

### Arrows (spell, 3 elixir, common) - confidence: medium-high (numbers) / medium (placement)

- Targets: air and ground, area; role: swarm eraser, anti-air splash, cheap chip on towers (minor), cycle spell
- Numbers: dmg_l11 366; 122 per volley x 3 volleys (L11, cards_all.json; 3-volley mechanic is K, consistent with CT 111 = 30% of 366 before the 2024 nerf). A fast unit can leave before volleys 2 and 3.
- Radius: 3.5 (3.5 since Supercell Mar 2025 (4.0 before; PLC card_playbooks cites it). The 1.4 in cards_all.json is the radius of ONE arrow volley, not the spell footprint.); tower damage: 75 (111 (2023) -> 93 (Aug 2024) -> 75 (1 Jun 2026))
- One-shots at level 1 (dmg 144): Archers, Goblins, Minions, Skeletons, Bomber, Spear Goblins, Minion Horde, Ice Spirit, Fire Spirit, Goblin Gang, Bats, Firecracker, Electro Spirit
- One-shots at level 2 (dmg 156): Archers, Goblins, Minions, Skeletons, Bomber, Spear Goblins, Minion Horde, Ice Spirit, Fire Spirit, Goblin Gang, Bats, Firecracker, Electro Spirit
- One-shots at level 3 (dmg 174): Archers, Goblins, Minions, Skeletons, Bomber, Spear Goblins, Minion Horde, Ice Spirit, Fire Spirit, Dart Goblin, Goblin Gang, Bats, Firecracker, Electro Spirit
- One-shots at level 4 (dmg 189): Archers, Goblins, Minions, Skeletons, Bomber, Spear Goblins, Minion Horde, Ice Spirit, Fire Spirit, Dart Goblin, Goblin Gang, Bats, Firecracker, Electro Spirit
- One-shots at level 5 (dmg 210): Archers, Goblins, Minions, Skeletons, Bomber, Spear Goblins, Minion Horde, Ice Spirit, Fire Spirit, Dart Goblin, Goblin Gang, Bats, Firecracker, Electro Spirit
- One-shots at level 11 vs level 11 (dmg 366): Archers, Goblins, Minions, Skeletons, Skeleton Army, Bomber, Spear Goblins, Minion Horde, Princess, Ice Spirit, Fire Spirit, Dart Goblin, Goblin Gang, Bats, Wall Breakers, Firecracker, Electro Spirit
- Play: Skeleton Army / Goblin Gang / Minion Horde / Bats / Spear Goblins clustered and approaching a tower or your Musketeer-type | tile col dynamic row dynamic (either) | Fire as the group commits to the tower or support (do not wait to see all of them), lead 1 tile ahead of a moving group | 3 vs Skeleton Army (3) is even, vs Goblin Gang (3) even, vs Minion Horde (5) +2, vs Bats (2) -1 (use Zap)
- Play: Finish a princess tower | tile col 3 row 6 (left or right) | Only when the last volley kills (tower under about 75 CT damage at L11) | 3 elixir for a tower finish is acceptable only in overtime
- Play: Kill a clump behind a tank in your push (Wizard/Witch/Executioner support) | tile col dynamic row dynamic (either) | Right after the tank is dealt with or while the support walks, so the support dies before it attacks | Fine at 3 vs 5+ of support value
- Beaten by: Spread units / never clump 3+ squishy units within 3.5 tiles (Arrows only kills what is inside the footprint and low in HP (Skeletons, Goblins L1-5, Minions L1-5, Archers at low levels)); trade +1 to +2 when they waste it on 1-2 units
- Beaten by: High-HP support (Knight, Valkyrie, Mini P.E.K.K.A, Giant) (Arrows barely scratches them (366 total at L11)); trade -
- Hard counters: tanky units (Giant, Golem, Knight, Mega Knight, P.E.K.K.A), spreading cheap cards one at a time; soft: Fire Spirit / Ice Spirit (fast, volley 1 may miss), units that arrive after volley 3
- Counters: Skeleton Army, Goblin Gang / Goblins / Spear Goblins, Minion Horde / Minions, Bats, Archers (low level), Barbarians at very low level; synergies: Giant (kill the swarm that lands on Giant), Musketeer / Archers behind a tank, Fireball (2-spell cycle), Mini P.E.K.K.A (cover vs Skeleton Army)
- Weaknesses: no tower pressure (CT 75), 3 volleys miss fast movers, does nothing to tanks; bait: Bait it with Skeleton Army / Goblin Gang / Minion Horde; bots that keep Arrows for swarms will fire at the first cluster, so play your swarm card first, then the real threat.; bot note: The account's own deck has Arrows (level 1: 48 x3 = 144 total). At level 1 it kills only the weakest units; see one_shots_by_level for the computed list. Keep it for swarms that hit your Musketeer/Archers.
- Sources: S_DATASET, S_SC_JUN26, S_ELIXD_UPD, S_SRCH_ARROWS, PLC, V_BDWC, TC_BEAT, K

### Fireball (spell, 4 elixir, rare) - confidence: medium-high

- Targets: air and ground, area, knockback; role: medium spell, kills mid-HP ranged support, mini-tower damage
- Numbers: dmg_l11 689; 689 at L11 (cards_all.json); knockback 1.0 tile
- Radius: 2.5 (2.5 (cards_all.json; PLC)); tower damage: 159 (207 (2023-Jun 2026) -> 172 (1 Jun 2026) -> 159 (8/23 Sep 2026))
- One-shots at level 3 (dmg 325): Archers, Goblins, Minions, Barbarians, Skeletons, Bomber, Spear Goblins, Minion Horde, Ice Spirit, Fire Spirit, Dart Goblin, Goblin Gang, Bats, Zappies, Skeleton Barrel, Flying Machine, Firecracker, Skeleton Dragons, Electro Spirit
- One-shots at level 4 (dmg 357): Archers, Goblins, Minions, Barbarians, Skeletons, Bomber, Spear Goblins, Minion Horde, Ice Spirit, Fire Spirit, Dart Goblin, Goblin Gang, Bats, Zappies, Skeleton Barrel, Flying Machine, Firecracker, Skeleton Dragons, Electro Spirit
- One-shots at level 5 (dmg 393): Archers, Goblins, Minions, Barbarians, Skeletons, Bomber, Spear Goblins, Minion Horde, Ice Spirit, Fire Spirit, Dart Goblin, Goblin Gang, Bats, Zappies, Skeleton Barrel, Flying Machine, Firecracker, Skeleton Dragons, Electro Spirit
- One-shots at level 11 vs level 11 (dmg 689): Archers, Goblins, Minions, Barbarians, Skeletons, Skeleton Army, Bomber, Spear Goblins, Minion Horde, Ice Wizard, Princess, Ice Spirit, Fire Spirit, Dart Goblin, Goblin Gang, Bats, Zappies, Skeleton Barrel, Flying Machine, Wall Breakers, Magic Archer, Firecracker, Skeleton Dragons, Electro Spirit
- Play: Enemy Wizard / Witch / Musketeer / Executioner / Archers / Minions clump supporting a tank or defending | tile col dynamic row dynamic (either) | Hit when units stop to attack (not on first sight); lead 1 tile if they are walking | 4 vs Wizard (5) +1, vs Musketeer (4) 0, vs Executioner (5) +1, vs Minions (3) -1, vs Bomber/Skeleton cluster usually bad
- Play: Finish a princess tower or chip king-tower activation range | tile col 3 row 6 (left) | Last 159 hp (tower at L11) or overtime; never first | Value only when it kills a tower
- Play: Protect your Giant push by killing defenders (Archers/Bomber/Wizard stack) | tile col dynamic row dynamic (lane of push) | As the defenders target your tank, not before | Good when it hits 2+ cards
- Beaten by: Do not stack ranged units at the same tile; keep a tank 2.5+ tiles in front (Fireball kills Wizard/Witch/Musketeer only if L is high; one Fireball taking two cards is the failure case); trade -
- Beaten by: Bait with a Skeleton Army / Goblin Barrel first (bots keep Fireball for clumps); trade +1 to +2
- Hard counters: tanks (Giant, Golem, Lava Hound, Knight), spread ranged units 3+ tiles apart; soft: Valkyrie (survives, clears swarm), units that Fireball cannot reach (it is long range, so only spread helps)
- Counters: Wizard (L11), Witch, Archers, Musketeer (only at level parity or higher), Minions / Minion Horde (L11), Goblin Gang, Bomber, Barbarians (at low level), building at 25-40 percent HP; synergies: Giant / Golem beatdown (clears support), Log (2 spell cycle), Hog Rider cycle (tower chip on a 2 + 4 finish), Poison
- Weaknesses: does not kill tanks, CT damage low after 2026 nerfs (159), 4 elixir for 1 card is a loss; bait: Bait with Goblin Barrel/Skeleton Army then play Wizard/Witch; or put two ranged units apart so Fireball can only hit one.; bot note: Owned at account level (L3 325 dmg, L4 357, L5 393). Kills Archers/Minions/Goblins/Spear Goblins/Barbarians/Bomber at equal level; not Musketeer, Wizard, Witch or Valkyrie (see one_shots_by_level). An enemy 1-2 levels higher can survive.
- Sources: S_DATASET, S_SC_JUN26, S_SEEMETA, S_ELIXD_UPD, PLC, V_BD13, V_BD100, TC_BEAT, K

### Zap (spell, 2 elixir, common) - confidence: medium-high

- Targets: air and ground, stuns and resets attack; role: reset, small swarm kill, cycle, kill-the-last-HP
- Numbers: dmg_l11 192; 192 at L11; stun 0.5 s (buff_time 500 ms in raw spell data); instant
- Radius: 2.5 (2.5 (cards_all.json)); tower damage: 48 (58 (until 1 Jun 2026) -> 48)
- One-shots at level 1 (dmg 75): Skeletons, Spear Goblins, Bats
- One-shots at level 2 (dmg 82): Skeletons, Spear Goblins, Bats
- One-shots at level 3 (dmg 90): Skeletons, Spear Goblins, Bats
- One-shots at level 4 (dmg 99): Skeletons, Spear Goblins, Bats
- One-shots at level 5 (dmg 109): Skeletons, Spear Goblins, Bats
- One-shots at level 11 vs level 11 (dmg 192): Skeletons, Skeleton Army, Spear Goblins, Bats
- Play: Reset an Inferno Tower / Inferno Dragon / Sparky / Electro Wizard charge or a Hog Rider's tower attack | tile col dynamic row dynamic (either) | Before the Inferno reaches full ramp (about 4 s) or just when Sparky starts charging | 2 for a 5-6 elixir threat is +3 to +4
- Play: Kill Bats / Spear Goblins / Skeletons / Goblins (L1-5) and stun a Mini P.E.K.K.A or Prince for a free tower hit | tile col dynamic row dynamic (either) | As soon as the group enters range | 2 vs 2-3 even to +1
- Play: Finish a tower with the last 48 CT hp | tile col 3 row 6 (left) | Only for the last hp | -
- Beaten by: Do not rely on a single Bats/Skeleton Army/Goblin Barrel; keep at least 1 cheap card behind (Zap kills the 1-2 hp swarm and resets Inferno); trade -1 to +1
- Beaten by: Use troops with more than 192 hp each (Zap only kills low-HP units); trade -
- Hard counters: anything with more than ~200 hp per unit; soft: Skeleton Army (31+ units still needs Arrows), Goblin Gang at high level
- Counters: Bats, Skeletons, Spear Goblins, Goblins (low level), Fire Spirit, Ice Spirit, Electro Spirit, Inferno Tower/Dragon charge, Sparky charge, Dart Goblin (low level); synergies: Log, Tornado, Fireball, Hog Rider / Battle Ram cycle, Evolution (Evo Zap)
- Weaknesses: no killing power for >192 hp, no tower value (48); bait: Cheap and always in cycle, so it is rarely baited; bait Zap with Bats / Goblin Barrel (Zap on the barrel is the usual loss for them).; bot note: Not owned (not in deck list). Common, so easy to get. L1 = 75 dmg, L5 = 115.
- Sources: S_DATASET, S_RAWSPELL, S_SC_JUN26, S_ELIXD_UPD, TC_BEAT, K

### The Log (spell, 2 elixir, legendary) - confidence: medium (damage derived)

- Targets: ground only; knocks back, can hit towers/buildings only by rolling into them; role: swarm clear (ground), knockback / reset, Princess/Dart Goblin answer, cycle
- Numbers: dmg_l11 290; DERIVED: rolling log damage 240 at L9 (cards_stats_projectile LogProjectileRolling, base = first level 9) x (L11/L9 multiplier 1.208) = 290; knockback 0.7 tiles. CT 58 -> 44 (Mar 2025) -> 41 -> 35 (Jun 2026).
- Radius: 1.95 (1.95 tile wide rolling projectile (cards_all radius); length: rolls about 11 tiles from your bank (K, not in dataset); ground only); tower damage: 35 (58 (2023) -> 44 (Mar 2025) -> 41 -> 35 (1 Jun 2026))
- One-shots at level 9 (dmg 240): Goblins, Minions, Skeletons, Skeleton Army, Spear Goblins, Minion Horde, Princess, Ice Spirit, Fire Spirit, Dart Goblin, Goblin Gang, Bats, Electro Spirit
- One-shots at level 11 vs level 11 (dmg 290): Goblins, Minions, Skeletons, Skeleton Army, Spear Goblins, Minion Horde, Princess, Ice Spirit, Fire Spirit, Dart Goblin, Goblin Gang, Bats, Electro Spirit
- Play: Skeleton Army / Goblin Gang / Barbarians / Goblin Barrel landing on your tower, Princess or Dart Goblin sniping | tile col dynamic row dynamic (either) | Place the log so it rolls through the group; cast from behind your princess tower so it reaches the group at the bridge | 2 for 3 is +1; Log on Goblin Barrel is +1
- Play: Knock back a Hog / Ram / Prince / Mini P.E.K.K.A just before it hits the tower | tile col 8.5 row 21 (centre line) | As the target is about to attack, to waste its attack time | Tempo gain only
- Play: Reset Sparky / Inferno charge and push troops back | tile col dynamic row dynamic (either) | Mid-charge | Strong
- Beaten by: Use air troops (Minions, Bats, Baby Dragon) (Log cannot hit air); trade +1
- Beaten by: Use troops with more than ~290 hp each or have a splitting unit (Log only kills what it rolls through and leaves tanks); trade -
- Hard counters: flying units (Minions, Bats, Baby Dragon, Balloon), tanks (Giant, Golem); soft: Knight and other high hp melee
- Counters: Skeleton Army, Goblin Gang / Goblins / Spear Goblins, Barbarians (low level), Princess, Dart Goblin, Goblin Barrel; synergies: Fireball (2-spell cycle), Hog Rider cycle, Miner poison, Giant / Golem beatdown (for swarms landing on the tank)
- Weaknesses: ground only, CT 35 so no pressure, can miss moving targets; bait: Players keep Log for Princess/Goblin Barrel. Bait it with Goblin Barrel, then play Princess; or use air swarm (Minion Horde) which Log cannot hit.; bot note: Legendary, L9 minimum; will not be seen against the account's low-level opponents, if ever.
- Sources: S_DATASET, S_RAWSPELL, S_SRCH_TOWER, S_SC_JUN26, S_SPORTSKEEDA, K

### Rocket (spell, 6 elixir, rare) - confidence: medium-high

- Targets: air and ground, small area, large damage; role: tower finisher, kills one high-value or building, combo with Hog/Miner
- Numbers: dmg_l11 1484; 1484 at L11 (cards_all.json); slow projectile 5.83 tiles/s so mobile units can step out
- Radius: 2.0 (2.0, knockback 1.8 (cards_all.json)); tower damage: 342 (371 (2023 - May 2026) -> 342 (1 Jun 2026))
- One-shots at level 3 (dmg 700): Archers, Goblins, Minions, Barbarians, Skeletons, Bomber, Musketeer, Wizard, Mini P.E.K.K.A, Spear Goblins, Minion Horde, Three Musketeers, Ice Spirit, Fire Spirit, Battle Ram, Ice Golem, Mega Minion, Dart Goblin, Goblin Gang, Elite Barbarians, Bats, Zappies, Skeleton Barrel, Flying Machine, Royal Hogs, Firecracker, Skeleton Dragons, Electro Spirit
- One-shots at level 4 (dmg 770): Archers, Goblins, Minions, Barbarians, Skeletons, Bomber, Musketeer, Wizard, Mini P.E.K.K.A, Spear Goblins, Minion Horde, Three Musketeers, Ice Spirit, Fire Spirit, Battle Ram, Ice Golem, Mega Minion, Dart Goblin, Goblin Gang, Elite Barbarians, Bats, Zappies, Skeleton Barrel, Flying Machine, Royal Hogs, Firecracker, Skeleton Dragons, Electro Spirit
- One-shots at level 5 (dmg 847): Archers, Goblins, Minions, Barbarians, Skeletons, Bomber, Musketeer, Wizard, Mini P.E.K.K.A, Spear Goblins, Minion Horde, Three Musketeers, Ice Spirit, Fire Spirit, Battle Ram, Ice Golem, Mega Minion, Dart Goblin, Goblin Gang, Elite Barbarians, Bats, Zappies, Skeleton Barrel, Flying Machine, Royal Hogs, Firecracker, Skeleton Dragons, Electro Spirit
- One-shots at level 11 vs level 11 (dmg 1484): Archers, Goblins, Minions, Witch, Barbarians, Skeletons, Skeleton Army, Bomber, Musketeer, Baby Dragon, Wizard, Mini P.E.K.K.A, Spear Goblins, Minion Horde, Ice Wizard, Princess, Three Musketeers, Ice Spirit, Fire Spirit, Miner, Sparky, Lumberjack, Battle Ram, Inferno Dragon, Ice Golem, Mega Minion, Dart Goblin, Goblin Gang, Electro Wizard, Elite Barbarians, Hunter, Executioner, Bandit, Night Witch, Bats, Royal Ghost, Zappies, Cannon Cart, Skeleton Barrel, Flying Machine, Wall Breakers, Royal Hogs, Fisherman, Magic Archer, Electro Dragon, Firecracker, Skeleton Dragons, Electro Spirit
- Play: Kill an X-Bow, Mortar, Inferno or Sparky, or a Wizard/Executioner/Witch cluster | tile col dynamic row dynamic (either) | Place on the target; for a building ahead of its second hit since it cannot move | 6 vs X-Bow 6 even; vs Tesla etc negative
- Play: Tower finish after Hog/Giant chip (last 342 CT hp at L11) | tile col 3 row 6 (left) | When the tower hp <= 342 and a tank will keep attacking | Only good when it ends the tower
- Play: Punish a Princess / Wizard sniper stack | tile col dynamic row dynamic (either) | When elixir lead >= 3 for you | Often even
- Beaten by: Keep units moving / do not stack 2+ high-value units in 2 tiles (Rocket is slow and small; units walking can leave); trade -
- Beaten by: Put a decoy building (Tombstone/Cannon) in the Rocket's path so it hits the cheap target (Bots often Rocket first target); trade +2 to +3
- Hard counters: moving units, cheap decoys; soft: units with 1500+ hp (Golem at higher levels)
- Counters: X-Bow, Mortar, Inferno Tower, Sparky, Wizard, Witch, Executioner, Elixir Collector (one-shot), Goblin Hut, Princess; synergies: Miner/Hog/Ram chip (tower finish), Tornado + Rocket (pull then hit), Poison cycle
- Weaknesses: 6 elixir, slow flight, small area, CT 342; bait: Players with Rocket often fire it at your first expensive building; place a Tombstone first, then your real X-Bow.; bot note: Rare; L3 min. Level 3 Rocket does 700.
- Sources: S_DATASET, S_SC_JUN26, S_ELIXD_UPD, K

### Lightning (spell, 6 elixir, epic) - confidence: medium

- Targets: air and ground, highest HP x3; role: 3-target heavy hit, kills Inferno Tower/Sparky/Executioner/Witch clusters, reset
- Numbers: dmg_l11 1056; 1056 per target at L11 (cards_all), 3 targets, each stunned 0.5 s (K)
- Radius: 3.5 (3.5 area; hits the 3 highest-HP targets (troops, buildings, towers) inside; 3 bolts over 1.5 s); tower damage: 265 (286 -> 265 (1 Jun 2026))
- One-shots at level 6 (dmg 660): Archers, Goblins, Minions, Witch, Barbarians, Skeletons, Skeleton Army, Bomber, Musketeer, Wizard, Spear Goblins, Minion Horde, Three Musketeers, Ice Spirit, Fire Spirit, Battle Ram, Mega Minion, Dart Goblin, Goblin Gang, Hunter, Bats, Zappies, Cannon Cart, Skeleton Barrel, Flying Machine, Wall Breakers, Royal Hogs, Electro Dragon, Firecracker, Skeleton Dragons, Electro Spirit
- One-shots at level 11 vs level 11 (dmg 1056): Archers, Goblins, Minions, Witch, Barbarians, Skeletons, Skeleton Army, Bomber, Musketeer, Wizard, Spear Goblins, Minion Horde, Ice Wizard, Princess, Three Musketeers, Ice Spirit, Fire Spirit, Battle Ram, Mega Minion, Dart Goblin, Goblin Gang, Electro Wizard, Hunter, Bandit, Night Witch, Bats, Zappies, Cannon Cart, Skeleton Barrel, Flying Machine, Wall Breakers, Royal Hogs, Fisherman, Magic Archer, Electro Dragon, Firecracker, Skeleton Dragons, Electro Spirit
- Play: Enemy has 3 valuable cards in a 3.5-tile circle (Wizard + Witch + tank, Sparky + Inferno pair) | tile col dynamic row dynamic (either) | Cast only for 4+ elixir targets (TrophyCoach); aim to cover all three at once | 6 for 10+ elixir is +4
- Play: Tower finish plus trailing support | tile col 3 row 6 (left) | Cast on a tower with troops around so the three highest-HP are tower + 2 troops | -
- Beaten by: Spread valuable cards, keep only 2 expensive cards per circle, add a cheap decoy troop (Skeleton) which Lightning ignores because it targets the highest HP (Lightning picks the three highest-HP targets, not the cheapest); trade +2
- Hard counters: spreading, cheap decoys do not help (it ignores them); soft: Inferno Tower with 1749 hp (not one-shot, 1056 only)
- Counters: Executioner, Wizard, Witch, Musketeer, Mother Witch, Sparky, X-Bow (1600 hp at L11 survives), any 3 of 4-5 elixir ranged; synergies: Golem/Lava beatdown, Royal Giant + support (Lightning on defenders)
- Weaknesses: 6 elixir, cannot one-shot Inferno Tower (1056 vs 1749), CT 265; bait: Lightning bot behaviour: it holds until 3 units cluster; keep cards 3.5+ tiles apart.; bot note: Epic L6 min; unlikely in the opponent decks at arenas the account sees.
- Sources: S_DATASET, S_SC_JUN26, TC_BEAT, K

### Poison (spell, 4 elixir, epic) - confidence: medium-low (dps derived; cross-check range given)

- Targets: air and ground, ticking, slows; role: area denial, kills swarms/support over time, tower chip over 8 s
- Numbers: dmg_l11 None; Damage over time: 8 s, tick 0.25 s in raw data. dps base 57 at first level (buff data, base L6, unverified) -> DERIVED L11 about 91/s = about 728 total; CT history (184 total at L11 pre-2026) implies dps about 77 at 30%. Treat 560-728 total as a range. Also slows -15%. CT 184 -> 168 (1 Jun 2026); Aug 2026 bug fix 'correct tower damage'.
- Radius: 3.5 (3.5 (cards_all/raw)); tower damage: 168 (184 -> 168 (1 Jun 2026) plus bug fix 4 Aug 2026)
- Play: Enemy counter-push with Wizard / Witch / Musketeer / Archers behind a tank, or Barbarians / Goblin Gang defending | tile col dynamic row dynamic (either) | Cast as they cross your half so they walk through it (the slow keeps them inside) | 4 for 8 elixir is +4 if all stay
- Play: Towers: cast so the tower and defenders stand inside the circle (Miner / Hog cycle) | tile col 3 row 6 (left) | On the tower after defenders deploy | Good cycle tool
- Play: Defend vs Graveyard or Skeleton Army: place on the Graveyard area | tile col dynamic row dynamic (either) | As skeletons rise | Better than Arrows on Graveyard
- Beaten by: Do not leave troops in the circle: step the unit out, or use fast/high-HP troops that leave quickly (Poison slow is only -15%; high HP units survive 8 s); trade -
- Beaten by: Counter with a tank to eat the ticks (The ticks land on whatever stays); trade +1
- Hard counters: tanks, high HP units that walk out; soft: units with 600+ hp
- Counters: Skeleton Army, Goblin Gang, Minion Horde (partially), Witch + Skeletons, Barbarians, Archers, Wizard, Graveyard, Princess, Dart Goblin, Night Witch bats; synergies: Miner, Hog Rider, Giant/Golem beatdown, Tornado (gather then poison)
- Weaknesses: slow burst, 8 s covers only one position unless units stay, low pressure on towers (168 total); bait: Poison players wait for a tank or Witch: bait with Skeleton Army to force Poison early.; bot note: Epic. Not expected.
- Sources: S_DATASET, S_RAWSPELL, S_RAWBUFF, S_SC_JUN26, S_SC_AUG26, K

### Freeze (spell, 4 elixir, epic) - confidence: medium-high (numbers) / medium (use)

- Targets: air and ground, towers too; role: push amplifier, defense stall, tower damage window
- Numbers: dmg_l11 148; 148 at L11 after the Dec 2025 buff (115 before, cards_all gives 115 at L11); duration 3.5 s since Sep 2026 (4.0 before); freezes troops and buildings
- Radius: 3.0 (3.0 (cards_all/raw)); tower damage: 37 (45 -> 37 (1 Jun 2026); duration 4 -> 3.5 s (Sep 2026))
- One-shots at level 6 (dmg 93): Skeletons, Skeleton Army, Spear Goblins, Bats
- One-shots at level 11 vs level 11 (dmg 148): Skeletons, Skeleton Army, Spear Goblins, Bats
- Play: With a push at the bridge: freeze the defending tower and units to kill the tower / big units | tile col 3 row 6 (left) | When your tank/Hog is at the tower and the defender is about to react | 4 to remove a defence worth 6+
- Play: Defense: freeze the attacking tank/clump near your tower | tile col dynamic row dynamic (either) | When it is at your tower so the tower plus ranged units can kill it | Marginal
- Beaten by: Vary threat order: bait Freeze with a smaller push (bots/players freeze the first big push); trade +2
- Hard counters: no hard counter; it is a utility; soft: spreading units across both lanes
- Counters: Inferno Tower/Inferno Dragon (stall), Sparky, defenders of a Hog/Giant push, Elixir Golem, Royal Ghost; synergies: Hog Rider (Freeze Hog), Balloon, Lava Hound, P.E.K.K.A, Giant/Golem beatdown
- Weaknesses: 3.5 s window is short, it does not kill by itself, freeze affects only the circle; bait: Players hold Freeze for the finishing push; bait with a smaller push to make them spend it early.; bot note: Epic L6 min; not owned.
- Sources: S_DATASET, S_RAWSPELL, S_SC_JUN26, S_SEEMETA, S_ELIXD_UPD, K

### Rage (spell, 2 elixir, epic) - confidence: medium

- Targets: own troops (buff); enemies take the small hit; role: push amplifier, tower killer for Hog/Balloon, defensive speed-up (rare)
- Numbers: dmg_l11 None; Buff: +35 percent speed and attack speed (hit_speed_multiplier 135 in raw buff data). Also a tiny damage hit (RageDamage 120 at base L6 -> about 192 at L11, DERIVED); CT 54 -> 45 (1 Jun 2026) so it hits enemies.
- Radius: 3.0 (3.0, duration 6 s (raw spell)); tower damage: 45 (54 -> 45 (1 Jun 2026))
- Play: Boost your push at the bridge so all troops get 35 percent speed/attack for 6 s | tile col 8.5 row 14 (centre) | Cast as the push crosses the river / reaches defenders | 2 for +35% on 8+ elixir is good only when the push connects
- Play: Defence: cast on defenders near your tower when enemy has a big tank | tile col 3 row 22 (left) | As the tank crosses your bridge | Rarely better than a normal defence
- Beaten by: Kill the rage-buffed troops while they are in the circle: Fireball / Poison / Log (Rage only lasts 6 s); trade +2
- Beaten by: Stall with cheap cards for 6 s (rage runs out); trade +1
- Hard counters: time (it wears off), swarm clear spells; soft: tanky defenders
- Counters: not a counter; synergies: Balloon, Lava Hound, Giant+Skeletons, Barbarians, Hog Rider
- Weaknesses: no effect on its own, costs tempo if the push fails, circle small; bait: Rage players save it for the big push; respond when they cast it.; bot note: Epic, arena 14 in 2023 numbering; unlikely.
- Sources: S_DATASET, S_RAWSPELL, S_RAWBUFF, S_SC_JUN26, K

### Tornado (spell, 3 elixir, epic) - confidence: medium

- Targets: air and ground, pulls; role: clump creator, resets Inferno and king activation, moves tanks
- Numbers: dmg_l11 None; Pulls all troops toward the centre; dps 106 at base L6 -> about 169 per second at L11 (DERIVED) so about 177 total; CT -83 percent in buff data
- Radius: 5.5 (5.5, duration 1.05 s (raw spell)); tower damage: not published in the 2026 notes (Tornado not in Jun 2026 tower-nerf list) (unchanged in 2026 notes)
- Play: Pull a defender off a Hog/Giant so it hits the tower; or pull the enemy's Executioner/Wizard together for Poison/Fireball | tile col dynamic row dynamic (either) | Cast on the defender cluster just before your tank is attacked; for Inferno reset, cast before it reaches full ramp | 3 for a swing is usually +1
- Play: Defence: pull enemy units into range of Inferno Tower/Cannon | tile col 8.5 row 21 (centre) | As they enter your tower range | Even
- Beaten by: Spread units, do not stack 2+ expensive ranged (Tornado makes clumps for Fireball/Poison); trade -
- Beaten by: Keep your own tank/king-tower activation in mind: Tornado can drag units onto the king tower and wake it (a pulled unit near the king activates it (K)); trade -
- Hard counters: spacing; soft: flying tanks
- Counters: not a counter; synergies: Executioner, Fireball, Poison, Hog Rider, Miner, Inferno
- Weaknesses: low damage, short; bait: Use Tornado on your own tank to pull it out of Inferno range.; bot note: Epic.
- Sources: S_DATASET, S_RAWSPELL, S_RAWBUFF, TC_BEAT, K

### Earthquake (spell, 3 elixir, rare) - confidence: medium

- Targets: ground only, buildings take 4.5x; role: building killer, slow, tower chip
- Numbers: dmg_l11 None; Pulsing damage: dps 39 at base L3 -> about 83 per second at L11 (DERIVED) x 3 s = about 248 total; building damage +350 percent (about 1100 to buildings), slows -50 percent. CT 159 -> 147 (1 Jun 2026)
- Radius: 3.5 (3.5; ground only; 3 s); tower damage: 147 (159 -> 147 (1 Jun 2026))
- Play: Kill or severely damage Cannon/Tesla/Inferno/X-Bow/Furnace/Goblin Hut near the tower | tile col 3 row 8 (left) | Hit the building so your Hog/Giant survives | 3 vs 3-4 even
- Play: Hit the tower and a defending group together for 147 CT plus slow | tile col 3 row 6 (left) | With your push | Good chip
- Beaten by: Place buildings together with a troop; or use air units which Earthquake cannot hit (Earthquake is ground only); trade +1
- Hard counters: flying units (Balloon, Minions); soft: spread buildings
- Counters: Cannon, Tesla (hides then pops), Inferno Tower, X-Bow, Mortar, Goblin Cage, Furnace, Tombstone; synergies: Giant/Golem, Royal Giant, Hog Rider
- Weaknesses: ground only, low unit damage; bait: Players use Earthquake on a Cannon/Tombstone; place one cheap building first.; bot note: Rare; L3 min.
- Sources: S_DATASET, S_RAWSPELL, S_RAWBUFF, S_SC_JUN26, K

### Graveyard (spell, 5 elixir, legendary) - confidence: medium

- Targets: spawns ground Skeletons (they target towers/troops); role: win condition, tower killer with tank support, split push
- Numbers: dmg_l11 None; Spawns Skeletons over time: 12 since 1 Jun 2026 (13 before; Jan 2026 notes mention 14, sources conflict) - official Supercell June note says 13 -> 12. Skeleton dmg/HP per card level.
- Radius: 4.0 (4.0; lasts 9.5 s; first skeleton after 2.2 s then every 0.4 s (raw spawn_time 400, initial delay 2.2)); tower damage: n/a (skeletons attack) (skeleton count 13 -> 12 (1 Jun 2026))
- Play: Place on a tower with a tank (Knight/Valkyrie/Bandit/Giant) in front to protect the skeletons | tile col 3 row 6 (left or right) | Cast when their defenders are busy or elixir is low; tank placed first | 5 for a tower is great only if defenders are removed
- Play: Cast behind the king tower to threaten the king with 9.5 s | tile col 8.5 row 3 (centre) | When they have no splash/Arrows | -
- Beaten by: Arrows / Zap / Log / Valkyrie / Wizard / Bomb Tower / Poison (Skeletons die to any splash; Poison on the spawn area hits all); trade +2 to +3
- Beaten by: Spells at the right time: Arrows after the first 6 skeletons spawn (Spawn takes 2.2-9.5 s); trade +1
- Hard counters: Log/Arrows/Poison/Valkyrie/Bomb Tower/Wizard; soft: Fireball, Zap
- Counters: Giant/Golem (skeletons chew), Inferno Tower (many targets), P.E.K.K.A (not good); synergies: Tornado, Freeze, Poison, Bowler, Knight, Baby Dragon/Valkyrie, Miner
- Weaknesses: 5 elixir, splash kills it; bait: Graveyard players bait Arrows/Log first; keep one splash after they play it.; bot note: Legendary, L9 min.
- Sources: S_DATASET, S_RAWSPELL, S_SC_JUN26, S_ELIXD_UPD, K

### Barbarian Barrel (spell, 2 elixir, epic) - confidence: medium-low

- Targets: ground only, knockback, then a Barbarian appears; role: cheap swarm kill, chip, knockback, cycle
- Numbers: dmg_l11 215; 215 at L11 since 6 Oct 2026 (232 before; 240->230 Dec 2025; BarbLogProjectileRolling base 151 at L6 = about 241 L11 derived); Barbarian deploy 1 s since Dec 2025
- Radius: 1.3 (1.3 (rolling barrel, cards_all raw); ground only; rolls then a Barbarian spawns); tower damage: not stated in notes (damage 240 -> 230 -> 232 -> 215)
- One-shots at level 6 (dmg 134): Goblins, Skeletons, Skeleton Army, Spear Goblins, Goblin Gang, Bats
- One-shots at level 11 vs level 11 (dmg 215): Goblins, Skeletons, Skeleton Army, Spear Goblins, Goblin Gang, Bats
- Play: Kill Goblins/Spear Goblins/Skeleton Army fragments on your tower | tile col dynamic row dynamic (either) | Roll through the group; the Barbarian then tanks for a moment | 2 for 2-3 is +1
- Play: Offensive: Barbarian lands at the tower as a mini-push | tile col 3 row 8 (left) | When their defence is empty | Cheap cycle
- Beaten by: Use air units (Cannot hit air); trade +1
- Beaten by: Fireball (kills the Barbarian); trade -
- Hard counters: air units; soft: bigger units
- Counters: Skeleton Army, Goblin Gang, Spear Goblins, Princess, Dart Goblin; synergies: Hog, Miner, Log (2 cheap spells)
- Weaknesses: ground only, small radius 1.3; bait: Bait it with Skeleton Army.; bot note: Epic.
- Sources: S_SEEMETA, S_ELIXD_UPD, S_RAWSPELL, K

### Goblin Curse (spell, 2 elixir, epic) - confidence: low-medium (several numbers from search summaries)

- Targets: enemy troops (not buildings); role: swarm creator, defensive value, chip
- Numbers: dmg_l11 None; Current (Aug 2026): damage amplification 0 percent (20 percent before Sep 2025), slowdown 15 percent, DPS 35 (was 30), CT DPS 10 (was 6); enemy troops that die inside become your Goblins. 2 elixir (Sportskeeda, RoyaleAPI at launch).
- Radius: 3.0 (3.0 since July 2024 (4.0 launch); lasts 6 s); tower damage: 10 per second x 6 s = about 60 (assumed L11) (CT DPS 6 -> 10 (Sep 2025))
- Play: Cast on a high-HP group you plan to kill (Knight, Valkyrie, Giant escorts) so the dead turn into Goblins | tile col dynamic row dynamic (either) | Cast on defenders then support with troops or tower | 2 for 2-4 Goblins is positive
- Play: Offence: curse the defenders before a Hog/Giant hits | tile col 3 row 6 (left) | When the defence arrives | Cheap
- Beaten by: Do not engage while cursed; kill with spells (Zap/Arrows) the Goblins (Goblins are weak); trade +1
- Hard counters: Arrows/Log on the resulting Goblins; soft: tank units
- Counters: not a counter; synergies: Goblin Barrel decks, Hog Rider, Goblin Giant
- Weaknesses: low dps, needs kills to give value; bait: -; bot note: Not expected at low levels.
- Sources: S_ELIXD_UPD, S_SRCH_CURSE, S_SC_AUG26, K

### Vines (spell, 3 elixir, epic) - confidence: medium-low (mixed levels in sources)

- Targets: 3 highest-HP troops/buildings, air grounded; role: anti-tank lockdown, counter to Firecracker/Balloon-style air, defense tool
- Numbers: dmg_l11 306; Total about 306 over 2 s (Oct 2025 notes, DPS 134 after Sep 2025 nerf from 162; duration 2.5 -> 2 s); deploy delay 0.9 s since Mar 2026; roots the 3 highest-HP targets (troops or buildings) and grounds air troops; CT 76 -> 70 (1 Jun 2026)
- Radius: 2.5 (2.5 (MobileMatters L15 listing; 2025 launch)); tower damage: 70 (76 -> 70 (1 Jun 2026))
- Play: Root the tank and its two top supports while your tower/troops hit them | tile col dynamic row dynamic (either) | Place right after the targets are inside the circle (0.9 s delay) | 3 for pulling 3 targets 8+ elixir is good
- Play: Offence: root the defending tower's defenders so Hog/Giant connects | tile col 3 row 6 (left) | When the defender arrives | OK
- Beaten by: Do not send 3 buildings/troops into a cluster; keep one cheap high-HP decoy (Vines picks highest HP); trade -
- Hard counters: swarms, spacing; soft: air units still need the root
- Counters: Firecracker, Balloon, Giant, Golem, Inferno Dragon; synergies: Hog Rider, Giant, Graveyard
- Weaknesses: short root 2 s, low CT; bait: Players aim Vines at tanks; play cheap swarm to make them miss.; bot note: Epic; recent card.
- Sources: S_SC_VINES, S_SC_DROOL, S_MM_VINES, S_SC_JUN26, S_ELIXD_UPD, K

### Clone (spell, 3 elixir, epic) - confidence: low-medium

- Targets: own troops; role: push amplifier, counter-push tool
- Numbers: dmg_l11 None; No damage. Duplicates friendly troops (not buildings); clones have 1 hp (K, not verified here). Clones do not pay elixir.
- Radius: 3.0 (3.0, instant (raw)); tower damage: 0 (-)
- Play: Clone a Giant + Witch/Musketeer, or Skeletons / Ice Spirit group | tile col dynamic row dynamic (own half) | Cast on your own pushing group, on a lane | 3 for doubling a 5+ push
- Beaten by: Splash spell (Arrows/Log/Fireball) on the clones (clones die in one hit); trade +1
- Hard counters: splash; soft: tower
- Counters: not a counter; synergies: Giant Skeleton, Skeleton Army, Royal Hogs, Goblin Barrel
- Weaknesses: clones are fragile, needs tank in front; bait: -; bot note: Epic, arena 15 in 2023 numbering; not seen early.
- Sources: S_DATASET, S_RAWSPELL, K

### Giant Snowball (spell, 2 elixir, common) - confidence: medium

- Targets: air and ground, slow, knockback; role: cheap swarm kill, knockback/slow, cycle, tower chip
- Numbers: dmg_l11 192; 192 at L11 (same as Zap); slow about -35 percent for 2.5 s (K, not in dataset); Evolution: roll range 4 tiles, slow 3 s (Aug/May 2026)
- Radius: 2.5 (2.5, knockback 1.8 (cards_all)); tower damage: 45 (54 -> 45 (1 Jun 2026))
- One-shots at level 1 (dmg 75): Skeletons, Spear Goblins, Bats
- One-shots at level 2 (dmg 82): Skeletons, Spear Goblins, Bats
- One-shots at level 3 (dmg 90): Skeletons, Spear Goblins, Bats
- One-shots at level 4 (dmg 99): Skeletons, Spear Goblins, Bats
- One-shots at level 5 (dmg 109): Skeletons, Spear Goblins, Bats
- One-shots at level 11 vs level 11 (dmg 192): Skeletons, Skeleton Army, Spear Goblins, Bats
- Play: Knock back a Hog/Battle Ram/Prince just before it attacks, kill Goblins/Spear Goblins/Bats | tile col dynamic row dynamic (either) | Cast right as the target is about to hit | 2 vs 2-4 is +1
- Beaten by: Do not rely on 1 low-HP unit; use units with >192 hp (Snowball only kills small units); trade -
- Hard counters: tanky units; soft: air with 200+ hp
- Counters: Bats, Spear Goblins, Goblins (L1-5), Skeletons, Fire Spirit, Ice Spirit; synergies: Hog Rider, Miner, Log
- Weaknesses: low damage; bait: -; bot note: Common, starts L1.
- Sources: S_DATASET, S_SC_JUN26, S_SC_AUG26, S_SEEMETA, K

### Royal Delivery (spell, 3 elixir, common) - confidence: low-medium

- Targets: air and ground troops only; role: defence spell, cheap area damage plus a recruit
- Numbers: dmg_l11 384; 384 at L11 since 4 Aug 2026 (437 before); L1 171 in 2023 dataset -> about 150 if the same -12 percent applies (assumption)
- Radius: 3.0 (3.0; lands after 2 s then a Royal Recruit spawns; hits air and ground troops, ignores buildings/towers); tower damage: 0 (raw RoyalDeliveryArea ignore_buildings true)
- One-shots at level 1 (dmg 150): Archers, Goblins, Minions, Skeletons, Bomber, Spear Goblins, Minion Horde, Ice Spirit, Fire Spirit, Goblin Gang, Bats, Firecracker, Electro Spirit
- One-shots at level 2 (dmg 165): Archers, Goblins, Minions, Skeletons, Bomber, Spear Goblins, Minion Horde, Ice Spirit, Fire Spirit, Goblin Gang, Bats, Firecracker, Electro Spirit
- One-shots at level 3 (dmg 181): Archers, Goblins, Minions, Skeletons, Bomber, Spear Goblins, Minion Horde, Ice Spirit, Fire Spirit, Dart Goblin, Goblin Gang, Bats, Firecracker, Electro Spirit
- One-shots at level 4 (dmg 199): Archers, Goblins, Minions, Skeletons, Bomber, Spear Goblins, Minion Horde, Ice Spirit, Fire Spirit, Dart Goblin, Goblin Gang, Bats, Firecracker, Electro Spirit
- One-shots at level 5 (dmg 219): Archers, Goblins, Minions, Skeletons, Bomber, Spear Goblins, Minion Horde, Ice Spirit, Fire Spirit, Dart Goblin, Goblin Gang, Bats, Firecracker, Electro Spirit
- One-shots at level 11 vs level 11 (dmg 384): Archers, Goblins, Minions, Skeletons, Skeleton Army, Bomber, Spear Goblins, Minion Horde, Princess, Ice Spirit, Fire Spirit, Dart Goblin, Goblin Gang, Bats, Wall Breakers, Firecracker, Electro Spirit
- Play: Defend a swarm / ranged clump near your tower | tile col 8.5 row 22 (centre) | Drop 2 s ahead of where the target will stand (delay) | 3 for troops plus a recruit is good
- Beaten by: Do not stand still on the marker (2 s delay can be dodged); trade -
- Hard counters: moving units; soft: tanks
- Counters: Minion Horde, Goblin Gang, Skeleton Army, Wizard (low level); synergies: Giant defence
- Weaknesses: delay, no tower damage; bait: -; bot note: Common.
- Sources: S_DATASET, S_RAWSPELL, S_SC_AUG26, K

### Void (spell, 5 elixir, epic) - confidence: low-medium (radius unverified)

- Targets: air and ground, falls with number of targets; role: answer to ranged tanks, single-target burst
- Numbers: dmg_l11 696; Aug 2026 rework: 5 elixir (was 3); hits once per second; damage per hit 696 (1 target), 294 -> 307 (2-4 targets, buff 19 Oct 2026), 153 (5+ targets); CT 97 / 51 / 35 per hit. Meant to kill tanky ranged units (Bowler, Executioner, Hunter).
- Radius: None (radius and duration NOT verified (no source retrieved)); tower damage: 97 (1 target) per hit (48 -> 97 (4 Aug 2026))
- One-shots at level 6 (dmg 435): Archers, Goblins, Minions, Barbarians, Skeletons, Skeleton Army, Bomber, Spear Goblins, Minion Horde, Ice Spirit, Fire Spirit, Dart Goblin, Goblin Gang, Bats, Zappies, Skeleton Barrel, Flying Machine, Wall Breakers, Firecracker, Skeleton Dragons, Electro Spirit
- One-shots at level 11 vs level 11 (dmg 696): Archers, Goblins, Minions, Barbarians, Skeletons, Skeleton Army, Bomber, Spear Goblins, Minion Horde, Ice Wizard, Princess, Ice Spirit, Fire Spirit, Dart Goblin, Goblin Gang, Bats, Zappies, Skeleton Barrel, Flying Machine, Wall Breakers, Magic Archer, Firecracker, Skeleton Dragons, Electro Spirit
- Play: Cast on a lone high-HP ranged unit (Executioner, Bowler, Hunter, Sparky) | tile col dynamic row dynamic (either) | Cast when the unit is alone, 696 per hit | 5 vs 5-6 elixir is even
- Beaten by: Spread out so a big group does not benefit; but damage per target falls with groups (With 5+ targets only 153 each); trade -
- Hard counters: groups (damage per target falls); soft: -
- Counters: Executioner, Bowler, Hunter, Sparky, Dart Goblin; synergies: -
- Weaknesses: 5 elixir, damage depends on number of targets; bait: -; bot note: Very new, not expected.
- Sources: S_SC_AUG26, S_SC_AUG26W, S_SEEMETA

### Mirror (spell, 1 elixir, epic) - confidence: low

- Targets: copies your last card; role: double a push, double a defence
- Numbers: dmg_l11 None; Replays the last card you played at +1 elixir (displayed cost 1 is the base; real cost = last card cost + 1) (K). An Evolution of Mirror is reported for Season 89 (search summary, unverified).
- Radius: None (no area); tower damage: 0 (-)
- Play: Mirror a Giant or P.E.K.K.A. after the first copy survives the first defence | tile col dynamic row dynamic (own half) | Right after the first card deploys and the opponent has committed | Total cost = card + (card + 1)
- Beaten by: Counter the mirrored card the same way (same card); trade -
- Hard counters: -; soft: -
- Counters: -; synergies: Giant, Golem, Balloon
- Weaknesses: costs 1 more, needs a card to copy; bait: -; bot note: Epic; arena 15 (2023).
- Sources: S_DATASET, S_SRCH_EVO, K

### Goblin Barrel (spell, 3 elixir, epic) - confidence: medium-low

- Targets: spawns ground Goblins; role: win condition, bait, cycle
- Numbers: dmg_l11 None; No area damage; spawns 3 Goblins (3 Goblins at card level)
- Radius: 1.5 (landing radius 1.5 (raw GoblinBarrelSpell); drops 3 Goblins anywhere on the map; first hit 0.4 -> 0.3 s (6 Oct 2026)); tower damage: 0 (-)
- Play: Throw it on the tower when the opponent lacks Log/Arrows/Zap/Barbarian Barrel in cycle | tile col 3 row 6 (left or right) | When their small spells are in the cycle (just used) | 3 for ~6-9 hp worth; +2 if they spend 2+
- Beaten by: Log/Arrows/Zap/Snowball/Barbarian Barrel or Valkyrie (Goblins die to any splash); trade +1 to +2
- Hard counters: Log, Arrows, Barbarian Barrel, Valkyrie; soft: Fireball
- Counters: not a counter; synergies: Goblin Gang, Princess, Giant Snowball (Evo), Goblin Curse
- Weaknesses: dies to 1 splash; bait: Bait their small spells then play Barrel.; bot note: Epic arena 6 (2023).
- Sources: S_DATASET, S_RAWSPELL, S_SEEMETA, K

### Party Rocket (spell, 5 elixir, legendary) - confidence: very low (stub)

- Targets: unknown; role: event card
- Numbers: dmg_l11 None; A party/event card; no stats and not verified in the live game (the dataset lists it with missing stats)
- Radius: None (no stats in dataset); tower damage: None (-)
- Play: Not covered: no source | tile col n/a row n/a (n/a) | n/a | n/a
- Hard counters: -; soft: -
- Counters: -; synergies: -
- Weaknesses: -; bait: -; bot note: Not expected in ladder.
- Sources: S_DATASET

### Cannon (building, 3 elixir, common) - confidence: medium-high

- Targets: ground only; role: defensive building, tank/Hog/Ram puller, cheap DPS
- Numbers: dmg_l11 202; Apr 2026: 212 -> 202 per hit at L11 (cards_all L11 = 212); hit speed 0.9 s; range 5.5; ground only
- hp_l11 824; lifetime 30.0 s; range 5.5
- Pull placements: 4-3 col 7/10 row 20; in line col 3/14 row 20; centre cols 8/9 row 20 (inherited, unverified)
- Play: Enemy Hog Rider / Battle Ram / Ram Rider crossing the bridge | tile col 7 row 20 (left (mirror col 10 on the right)) | Place when the Hog reaches the river so the Hog is already in range and still targets the Cannon | 3 vs Hog (4) = +1; 3 vs Giant (5) = +2
- Play: Hog edge: Cannon one tile to the inside to catch the Hog before the tower | tile col 6 row 20 (left (mirror col 11)) | As above | Same
- Play: Vs Giant / Golem / Royal Giant push | tile col 8.5 row 20 (centre (cols 8/9)) | Place to pull the tank out of the tower line | +2
- Beaten by: Minions / Baby Dragon / any air (Cannon cannot hit air); trade +1 to +2
- Beaten by: Musketeer, Wizard, Archers, Mortar, Fireball (Range 5.5 is outranged by Musketeer 6 and every siege/ranged card; a spell hits the 824 hp); trade +1
- Beaten by: Spell + tank to take the Cannon down in 30 s (expires after 30 s); trade -
- Hard counters: air units, ranged units with range > 5.5, Fireball plus a tank; soft: Lightning, Earthquake (x4.5 to buildings)
- Counters: Hog Rider, Battle Ram, Ram Rider, Giant, Golem, Royal Giant (not vs range 5), Prince/Bandit pulls, Barbarians, Knight, Valkyrie; synergies: Skeletons / Ice Spirit, Knight, Wizard behind, Musketeer behind, Evo Cannon (Barrage dmg 261 since Oct 2026)
- Weaknesses: no air, short life 30 s, dies to a spell + tank; bait: Place early: a Cannon draws their Fireball/Rocket; follow with the Wizard.; bot note: Common; start L1; starter-arena opponents may play it as a Hog/Giant counter. The account does not own it (own cards 11).
- Sources: S_DATASET, S_ELIXD_UPD, PLC, V_Hypo22, V_BD100, TC_BEAT

### Goblin Hut (building, 5 elixir, rare) - confidence: low-medium

- Targets: spawns ground+air Spear Goblins; role: spawner, pressure/siege, tank distraction (4 s)
- Numbers: dmg_l11 None; Spawner. Dataset (2023): 3 Spear Goblins per 10 s burst and 1 on death; current: spawn speed 2.2 s (Apr 2026, one at a time), so the 2023 pattern is STALE. Spear Goblin: 32 dmg per hit L1, range 5.5, 2 spawn per death? unverified.
- hp_l11 1180; lifetime 29.0 s; range None
- Pull placements: 4-3 col 7/10 row 20; in line col 3/14 row 20; centre cols 8/9 row 20 (inherited, unverified)
- Play: Counter-push or siege at the bridge to trade for the enemy tower | tile col 7 row 20 (own lane) | With your push | 5 for continuous 1 Spear Goblin per 2.2 s over 29 s
- Play: Defend with the 4-3 pull and DPS while spawning | tile col 8.5 row 21 (centre) | When a tank arrives | Even
- Beaten by: Fireball/Log/Arrows on the Spear Goblins (Spear Goblins are 32 hp each (L1)); trade +2
- Beaten by: Fire at the Hut with a tank (Hut has about 1180 hp); trade +1
- Hard counters: Earthquake, Rocket, Fireball + tank; soft: Arrows (kills the goblins)
- Counters: not a defensive counter; synergies: Rage, Giant
- Weaknesses: slow ROI, Spear Goblins squishy; bait: -; bot note: Arena 1 card; likely at low levels.
- Sources: S_DATASET, S_RAWBLD, S_ELIXD_UPD, K

### Mortar (building, 4 elixir, common) - confidence: medium

- Targets: ground only, range 11.5, splash 2.0; role: siege, tower pressure from your side, defence vs slow tanks
- Numbers: dmg_l11 266; 266 at L11 (cards_all), splash 2.0, hit speed 4.7 s since 4 Aug 2026 (5.0 before), min range 3.5 (K)
- hp_l11 1369; lifetime 30.0 s; range 11.5
- Play: Siege: place so the tower is in range (needs about 3-4 rows from the river on your side) | tile col 8.5 row 18 (centre-left) | When the opponent is out of elixir or has no air/spell | 4 vs counters 3-4 even
- Play: Defence vs Golem/Giant: place and shoot | tile col 8.5 row 21 (centre) | As the tank crosses | Even
- Beaten by: Spell (Rocket/Fireball + tank), Miner/Hog/Balloon to ignore it, or Earthquake (Mortar cannot hit air and is slow); trade +1
- Beaten by: Fast cheap units in its blind range (min range 3.5); trade +1
- Hard counters: Balloon / air, Hog Rider cycle, Earthquake, Rocket; soft: Giant, Golem at high level
- Counters: Giant, Golem, Royal Giant, Barbarian Hut; synergies: Knight, Tesla
- Weaknesses: very slow, min range, ground only; bait: -; bot note: Common.
- Sources: S_DATASET, S_SC_AUG26, S_SC_JUN26, K

### Inferno Tower (building, 5 elixir, rare) - confidence: medium

- Targets: air and ground, single target ramp; role: tank killer, air killer, lock defence
- Numbers: dmg_l11 None; Ramping beam; cards_all L11 = 42 per 0.4 s at stage 1 (about 105 dps), grows over 4 s to full; range 6; hits air and ground; 1749 hp at L11 (TrophyCoach 1748)
- hp_l11 1749; lifetime 30.0 s; range 6.0
- Pull placements: 4-3 col 7/10 row 20; in line col 3/14 row 20; centre cols 8/9 row 20 (inherited, unverified)
- Play: Defend vs Giant/Golem/Lava Hound/P.E.K.K.A/Balloon | tile col 8.5 row 21 (centre (4-3 or centre)) | Place before the tank crosses the bridge so it locks for 4 s | 5 vs 5-8 elixir is +1 to +3
- Beaten by: Zap/Tornado/Freeze to reset ramp (before 4 s); Skeleton run next to it (Reset restarts the ramp); trade +2
- Beaten by: Swarm (Skeleton Army, Goblins) (Inferno has one target); trade +1
- Hard counters: swarms, Zap/Tornado reset, Earthquake; soft: Lightning (1056 vs 1749)
- Counters: Giant, Golem, Lava Hound, P.E.K.K.A, Balloon, Mega Knight, Royal Giant; synergies: Fireball support, Skeleton Barrel
- Weaknesses: swarms, resets; bait: Play small swarm; it wastes lock.; bot note: Rare arena 4.
- Sources: S_DATASET, TC_BEAT, K

### Bomb Tower (building, 4 elixir, rare) - confidence: medium

- Targets: ground only, splash; role: anti-swarm building, ground defence
- Numbers: dmg_l11 222; 222 splash radius 1.5 per bomb, hit speed 1.6 s, range 6, ground only; death bomb (cards_all)
- hp_l11 1356; lifetime 30.0 s; range 6.0
- Pull placements: 4-3 col 7/10 row 20; in line col 3/14 row 20; centre cols 8/9 row 20 (inherited, unverified)
- Play: Defend vs Skeleton Army, Goblin Gang, Barbarians, Hog escorts | tile col 8.5 row 21 (centre) | Place before the swarm crosses; death bomb at end | 4 vs 3-5 swarm +0 to +2
- Beaten by: Air units, Fireball + tank (No air hit); trade +1
- Hard counters: air, Rocket; soft: Balloon
- Counters: Skeleton Army, Goblin Gang, Barbarians, Hog (partial), Valkyrie; synergies: Knight, Giant
- Weaknesses: no air, slow; bait: -; bot note: Rare arena 4.
- Sources: S_DATASET, K

### Barbarian Hut (building, 6 elixir, rare) - confidence: low

- Targets: spawns ground Barbarians; role: spawner, pressure
- Numbers: dmg_l11 None; Spawner. 2023 data: 3 Barbarians per 14 s burst, plus 1 on death (stale). hp 1166
- hp_l11 1166; lifetime 30.0 s; range None
- Pull placements: 4-3 col 7/10 row 20; in line col 3/14 row 20; centre cols 8/9 row 20 (inherited, unverified)
- Play: Siege or defence for beatdown | tile col 8.5 row 21 (centre) | With a tank | 6 for multiple Barbarians
- Beaten by: Fireball/Arrows/Log on Barbarians (Barbarians at low HP); trade +1
- Hard counters: Earthquake, Rocket; soft: Poison
- Counters: not a defensive counter; synergies: Rage
- Weaknesses: 6 elixir slow ROI; bait: -; bot note: Arena 9 (2023).
- Sources: S_DATASET, S_RAWBLD, K

### Tesla (building, 4 elixir, common) - confidence: medium

- Targets: air and ground; role: all-round defence, air defence, ambusher
- Numbers: dmg_l11 230; 230 per 1.1 s, range 5.5, hits air and ground; hides underground until enemies are in range (K); 1182 hp since 1 Jun 2026 (1152 before, matches cards_all); lifetime 25 s since 1 Jun 2026 (30 s before); Evo pulse dmg 148 (May 2026)
- hp_l11 1182; lifetime 25.0 s; range 5.5
- Pull placements: 4-3 col 7/10 row 20; in line col 3/14 row 20; centre cols 8/9 row 20 (inherited, unverified)
- Play: Defend vs Balloon/Minions/Hog; place near the king tower line | tile col 8.5 row 21 (centre) | Before the threat arrives (it pops when something enters range) | 4 vs 4-5 even to +1
- Play: Tesla pull for Hog: in line | tile col 3 row 20 (left (mirror col 14)) | At the river | -
- Beaten by: Out-range it with Mortar/X-Bow/Musketeer/Archers; Earthquake/Rocket; Zap resets (Range 5.5 and 25 s lifetime); trade +1
- Hard counters: Earthquake, Rocket, Mortar siege; soft: swarms
- Counters: Balloon, Minions, Baby Dragon, Hog Rider, Ram Rider, Giant; synergies: Knight, Mortar, Fireball
- Weaknesses: short life 25 s, range 5.5; bait: -; bot note: Common arena 10.
- Sources: S_DATASET, S_SC_JUN26, S_SEEMETA, K

### Elixir Collector (building, 6 elixir, rare) - confidence: low-medium

- Targets: none; role: economy, bait
- Numbers: dmg_l11 None; No attack. Since 6 Oct 2026: lifetime 110 s and 1 Elixir every 15 s (before 93 s and 13 s); about 7 elixir over its life, plus 1 on death (K)
- hp_l11 None; lifetime 110.0 s; range None
- Play: Play when ahead on elixir and the opponent has no immediate threat | tile col 8.5 row 28 (behind towers) | First 10 s of double elixir or when opponent is out | 6 for 7 elixir over 110 s: positive only if it survives 90+ s
- Beaten by: Pressure while they spend 6 and are behind (They spent 6 elixir with no tempo); trade +2
- Hard counters: Rocket (one-shot at low levels), Tempo; soft: -
- Counters: -; synergies: Golem/Giant
- Weaknesses: 6 elixir; bait: -; bot note: Arena 15 (2023).
- Sources: S_DATASET, S_SEEMETA, S_ELIXD_UPD, K

### X-Bow (building, 6 elixir, epic) - confidence: medium

- Targets: ground troops, buildings, towers; role: siege, tower killer, cycle building
- Numbers: dmg_l11 61; Oct 2026: 61 per hit (58 Aug 2026; cards_all 41), hit speed 0.4 s since 4 Aug 2026 (0.3 before), range 11.5, deploy 3.5 s, ground only; 1600 hp at L11
- hp_l11 1600; lifetime 30.0 s; range 11.5
- Play: Siege the princess tower from your bridge-bank side (range 11.5 reaches the tower from row ~19-20) | tile col 3 row 19 (left or right (opposite to their strong lane)) | When the opponent is low on elixir or has just spent; cheap defenders ready | 6 elixir; wins if it deals 2 shots of tower damage before dying
- Beaten by: Rocket/Lightning/Earthquake; or a fast cheap troop (Hog/Miner) forcing the X-Bow to retarget (X-Bow locks first target; deploy 3.5 s is vulnerable); trade +2
- Beaten by: Mini P.E.K.K.A/Hog Rider to attack its buildings (ground units must reach it in 3.5 s); trade +1
- Hard counters: Rocket, Earthquake, Lightning (partial); soft: Hog Rider
- Counters: Giant (slow kill), Golem, Royal Giant; synergies: Tesla, Archers, Skeletons, Ice Spirit
- Weaknesses: 3.5 s deploy, ground only, squishy early; bait: Bait Rocket with another card.; bot note: Epic arena 10; X-Bow decks are rare at low levels.
- Sources: S_DATASET, S_RAWBLD, S_SC_AUG26, S_SEEMETA, K

### Tombstone (building, 3 elixir, rare) - confidence: medium-low

- Targets: spawns Skeletons; role: cheap defender, pull building, bait
- Numbers: dmg_l11 None; Spawner: 2023 data 2 Skeletons per 3.5 s plus 4 on death (stale), hp 530 L11; Hero Tombstone (Jun 2026): Regal Revival ability raises Tomb Queen (building-targeting attacker), cost 5 elixir (Jul 2026), hp 4224, damage 422, sight range 7 (Aug 2026)
- hp_l11 530; lifetime 30.0 s; range None
- Pull placements: 4-3 col 7/10 row 20; in line col 3/14 row 20; centre cols 8/9 row 20 (inherited, unverified)
- Play: Defence for the other lane while your push is running | tile col 8.5 row 21 (centre) | When they attack the opposite lane | 3 vs tank 4-5 is +1 to +2
- Play: Hog pull: in line | tile col 3 row 20 (left (mirror 14)) | At the river | +1
- Beaten by: Arrows/Log on the skeleton pack; Fireball on the Tombstone; Earthquake (Skeletons squishy); trade +1
- Hard counters: Earthquake, Arrows; soft: -
- Counters: Hog, Giant, Ram; synergies: Knight, Cannon
- Weaknesses: low hp, skeletons die to splash; bait: Tombstone baits Rocket/Earthquake.; bot note: Arena 2; likely seen at low level.
- Sources: S_DATASET, S_RAWBLD, S_SC_JUNUPD, S_SEEMETA, S_ELIXD_UPD, TC_BEAT

### Furnace (building, 4 elixir, rare) - confidence: low-medium

- Targets: spawns Fire Spirits (ground+air); role: spawner, siege, pressure
- Numbers: dmg_l11 None; Spawns Fire Spirits (area suicide), 2023 data one pair per 6 s, lifetime 28 s; now range 5.5 (1 Jun 2026, 6 before), hit speed 1.7 s (Jan 2026); speed Medium (Oct 2025). hp 848 L11 in cards_all
- hp_l11 848; lifetime 28.0 s; range 5.5
- Pull placements: 4-3 col 7/10 row 20; in line col 3/14 row 20; centre cols 8/9 row 20 (inherited, unverified)
- Play: Counter-push with a tank to break the tower | tile col 7 row 20 (lane) | Behind the tank | 4
- Beaten by: Arrows/Log kill the spirits; Fireball + tank on Furnace (Fire Spirits die to anything); trade +1
- Hard counters: Arrows, Log, Zap; soft: Fireball
- Counters: not a defensive counter; synergies: Giant, Knight
- Weaknesses: spirits die to splash; bait: -; bot note: Arena 10.
- Sources: S_DATASET, S_RAWBLD, S_SC_JUN26, S_ELIXD_UPD

### Goblin Cage (building, 4 elixir, rare) - confidence: medium

- Targets: none; pulls; role: tank puller, counter-pusher, pull building
- Numbers: dmg_l11 None; Does not attack; releases a Goblin Brawler when destroyed or expired (lifetime 20 s); Brawler hp 1121 since Sep 2026 (1080 before). Cage hp 742 at L11 (cards_all). Evo: 2 cycles, DPS 366, capture cooldown 0.3 s (Aug 2026).
- hp_l11 742; lifetime 20.0 s; range 5.0
- Pull placements: 4-3 col 7/10 row 20; in line col 3/14 row 20; centre cols 8/9 row 20 (inherited, unverified)
- Play: Vs Hog Rider/Battle Ram: in line with the princess tower | tile col 3 row 20 (left (mirror col 14)) | As the Hog reaches the river | 4 vs Hog 4 even but the Brawler is free
- Play: Vs Giant/Golem: 4-3 | tile col 7 row 20 (left (mirror col 10)) | As the tank enters the tower line | Pulls it through both towers
- Beaten by: Spell or ranged to kill the Brawler; swarms ignore it (Brawler is a 3 elixir equivalent); trade +1
- Hard counters: swarms, ranged tanks; soft: Fireball
- Counters: Hog, Giant, Ram, Golem, Mega Knight (pull); synergies: Skeletons
- Weaknesses: no damage until the Brawler; bait: -; bot note: Owned by the account (arena 1 card, level 3-5). Playbook entries exist in data/card_playbooks.json.
- Sources: S_DATASET, S_SC_AUG26, S_SEEMETA, PLC, V_Hypo22, V_BD100

### Goblin Drill (building, 4 elixir, epic) - confidence: low-medium

- Targets: spawns Goblins; role: win condition, split pressure, cycle
- Numbers: dmg_l11 None; Spawns Goblins at intervals for 9 s (1.1 s spawn in cards_all); since Oct 2026 spawn hits the tower for 20 (removed Aug 2026); Goblins +4% dmg (Aug 2026); first spawn 1 s (Oct 2025). hp 1440 at L11; placed anywhere (K)
- hp_l11 1440; lifetime 9.0 s; range 2.0
- Play: Place at the tower on the lane the opponent cannot answer | tile col 3 row 8 (left or right) | When their small spell is out of cycle | 4
- Beaten by: Log/Arrows/Barbarian Barrel/Valkyrie (Goblins die to splash); trade +1 to +2
- Hard counters: Log, Arrows, Barbarian Barrel; soft: Fireball
- Counters: not a counter; synergies: Goblin Gang, Tornado
- Weaknesses: short 9 s, splash; bait: -; bot note: Arena 14.
- Sources: S_DATASET, S_RAWBLD, S_SC_AUG26, S_SEEMETA, S_ELIXD_UPD, K

### Party Hut (building, 5 elixir, legendary) - confidence: very low (stub)

- Targets: air and ground; role: event card
- Numbers: dmg_l11 131; Event card; 131 per 0.7 s, range 11 (cards_all). Not verified in the live game 2026
- hp_l11 851; lifetime 20.0 s; range 11.0
- Play: Not covered: no verified source | tile col n/a row n/a (n/a) | n/a | n/a
- Hard counters: -; soft: -
- Counters: -; synergies: -
- Weaknesses: -; bait: -; bot note: Not expected
- Sources: S_DATASET

## Source registry

- S_DATASET: RoyaleAPI cr-api-data via data/cards_all.json (stats, arena, rarity) (last upstream commit 2023-10-18; local file fetched 2026-11-25; docs/json/cards.json arena table re-fetched 2026-11-26; dataset (STALE for 2024-2026 balance)) https://github.com/RoyaleAPI/cr-api-data
- S_RAWSPELL: data/raw/crapi_micro cards_stats_spell/projectile.json (same repo) (2023-10-18; dataset) https://github.com/RoyaleAPI/cr-api-data
- S_RAWBUFF: cards_stats_character_buff.json (Poison, Tornado, Earthquake, Rage buffs) downloaded to data/raw/buffs_dl/ and read with python -I (fetched 2026-11-26; dataset (base-level values, 2023)) https://raw.githubusercontent.com/RoyaleAPI/cr-api-data/master/docs/json/cards_stats_character_buff.json
- S_RAWBLD: cards_stats_building.json (spawn intervals, 2023) (2023-10-18; dataset) https://github.com/RoyaleAPI/cr-api-data
- S_SC_JUN26: Supercell, Balance Update June 1st 2026 (2026-06-01; fetched 2026-11-26; official patch notes) https://supercell.com/en/games/clashroyale/blog/release-notes/june-balance-changes-2026
- S_SC_JUNUPD: Supercell, June Update 2026 release notes (Princess Evolution, Hero Tombstone) (2026-05-21; fetched 2026-11-26; official) https://supercell.com/en/games/clashroyale/blog/release-notes/june-update-2026/
- S_SC_AUG26: Supercell, Final August balance changes 8/26 (Void, Royal Delivery, X-Bow, Mortar, Goblin Cage evo, Hero Tombstone) (2026-08-26; fetched 2026-11-26; official patch notes) https://supercell.com/en/games/clashroyale/blog/news/final-august-balance-changes-826/
- S_SC_AUG26W: Supercell, August balance changes 26 (work in progress incl. Void rework rationale) (2026-08; fetched 2026-11-26; official) https://supercell.com/en/games/clashroyale/blog/news/august-balance-changes-26/
- S_SC_VINES: Supercell, Vines and Goblin Giant evolution nerfs (Vines DPS 162 -> 134) (2025-09-05; fetched 2026-11-26; official) https://supercell.com/en/games/clashroyale/blog/release-notes/vines-and-goblin-giant-evolution-nerfs/
- S_SC_DROOL: Supercell, New season Back to Drool (Vines description) (2025-09; fetched 2026-11-26; official) https://supercell.com/en/games/clashroyale/blog/release-notes/new-season-back-to-drool
- S_SEEMETA: SeeMeta balance changes page (May-Oct 2026 entries) (updated 2026-11-26; fetched 2026-11-26; third-party tracker) https://seemeta.com/en/clash-royale/balance-changes
- S_ELIXD_UPD: ElixirDeck, spell and building changes Sept 2025 - Nov 2026 (internally inconsistent in places: Void hit speed, Graveyard count) (fetched 2026-11-26; third-party tracker) https://www.elixirdeck.org/en/updates/
- S_ELIXD_EVO: ElixirDeck evolutions and heroes list (44 evolutions, 18 heroes) (page dated 2026-11-02; fetched 2026-11-26; third-party list) https://www.elixirdeck.org/en/cards/evolutions-and-heroes.html
- S_MM_VINES: MobileMatters Vines stats (Level 15 values) (2025-2026; fetched 2026-11-26; article) https://mobilematters.gg/guides/clash-royale/vines-spell-abilities-stats
- S_SRCH_TOWER: Web search summary: Arrows radius 4 -> 3.5 and Log CT 58 -> 44 (Mar 2025), Arrows CT 111 -> 93 (Aug 2024), 2020 tower-damage nerf (search 2026-11-26; search summary (unfetched pages)) search results citing Supercell release notes (march-balance-changes etc.)
- S_SRCH_ARROWS: Web search summary: Arrows nerfs Aug 2024, Mar 2025, Jun 2026 (DeckShop page) (fetched 2026-11-26; article) https://www.deckshop.pro/card/detail/arrows
- S_SRCH_CURSE: Web search summaries: Goblin Curse stats (Sportskeeda, RoyaleAPI blog), 2 elixir epic (2024-2026 mixed; search summary) https://royaleapi.com/blog/goblin-curse-new-card-2024-summer-update
- S_SRCH_EVO: Web search summaries on Evo Mirror (Season 89) and evolution rosters (2026-11-26; search summary (unverified)) search results
- S_SPORTSKEEDA: Sportskeeda/PocketGamer spell guides (search summaries only; pages 405) (2016-2026 mixed; search summary) https://www.sportskeeda.com/esports/all-spell-cards-clash-royale-everything-must-know
- TC_BEAT: TrophyCoach, How to play beatdown decks (2026; fetched 2026-11-26; article) https://trophycoach.com/guides/how-to-play-beatdown-decks
- PLC: data/placements.json and data/card_playbooks.json (earlier agents; placement registry) (2026-11-26; internal) local
- V_Hypo22: Hypo Gaming, How to PROPERLY Counter All 22 Win Conditions (transcript, secondhand via earlier agent) (about 2026-11; transcript secondhand) notes/research_round2.md
- V_BD100: BrainDead, 100 Clash Royale Tips (secondhand) (about 2025-10; transcript secondhand) notes/research_round2.md
- V_BD13: BrainDead, 13 Things You're Doing Wrong (secondhand) (2024-08-30; transcript secondhand) notes/learned_from_videos.md
- V_BDWC: BrainDead, How to Properly Use Every Win Condition (secondhand) (about 2026-01; transcript secondhand) notes/research_round2.md
- K: Author game knowledge (unverified in this session): placements, timing, matchup judgments, mechanics not in a dataset (e.g. Log length, Clone 1 hp, Snowball slow, Tesla hiding) (2026-11-26; unverified expertise) n/a

## Gaps

- Fandom, RoyaleAPI and StatsRoyale pages were not readable (HTTP 402/403): no wiki cross-check and no live 2026 stat tables; Void radius/duration, Goblin Curse arena and Party Rocket/Party Hut are unverified.
- YouTube transcripts were not read in this run; video-derived placements are inherited from earlier agents (V_* ids) or are author knowledge (K).
- Poison, Tornado, Earthquake, Rage numbers are DERIVED from 2023 base-level buff data; Goblin Hut, Barbarian Hut, Tombstone, Furnace spawn rates are 2023 and stale.
