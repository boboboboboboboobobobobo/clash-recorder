# Pro techniques (2026-11-26)

Data: `data/pro_techniques.json` (machine form: steps with tile, delay, why; source registry). Written by the pro-techniques agent. Nothing here was tested in a match.

## How to read
- Confidence: high = 2+ independent read sources; medium = one read source; low = secondhand, transfer to our cards, or arithmetic; unsourced = no source (listed so nobody invents it).
- Tiles use `tiles.py`: cols 0-17, bridges cols 3/14, centre between cols 8 and 9, own half rows 17-31, `from_river = row - 16`. Rows marked 'ours' are OUR reading of a spoken position ('the middle', '4 tiles from the river').
- Availability: NOW = our 12 cards; SOON = arena 3-6 cards (Mega Minion, Cannon, Wizard, Zap, Hog Rider); LATER = arena 8+ (Ice Spirit 8, Poison 9, Tesla 10, Miner and Log 11, Firecracker and Graveyard 12, Fisherman and Tornado 15, Golden Knight 16, Mighty Miner 17, Monk 18; 2023 arena index). Little Prince costs 3 elixir.

## What was read
- `V_PIXEN20`: 20 Clash Royale Card Placements Everyone Should Know (Pixen Lab, approx 2026-02 (YouTube said 9 months ago)) https://www.youtube.com/watch?v=GffPXrB5D9M
- `V_LEV_FC24`: 24 Firecracker Tips to INSTANTLY Make You Better! (Leviathan CR, approx 2026-04 (7 months ago)) https://www.youtube.com/watch?v=8r260jcDmvw
- `V_LEV_HOGMM`: How To Play HOG EQ Mighty Miner! [Tips and Tricks EXPLAINED] (Leviathan CR, approx 2024-11 (2 years ago); Mighty Miner ability had a cooldown then) https://www.youtube.com/watch?v=5lBKJutlVvk
- `V_MIYAGI`: Cycle Masterclass: Buildings | Clash Royale (MiyagiCR (self-described top 500 cycle player), approx 2026-08 (3 months ago)) https://www.youtube.com/watch?v=NH30po9S-qo
- `V_SWEATY`: The Ultimate Pocket Player... (Sweaty Clash, approx 2026-09 (2 months ago)) https://www.youtube.com/watch?v=7cTCVcjq1w4
- `V_EFBOX`: How to Play Classic Miner Poison in 2026? (Efbox, approx 2026-10 (1 month ago)) https://www.youtube.com/watch?v=gL7pxLxm3_M
- `V_RYLEY26`: How to MASTER 2.6 Hog Cycle in Clash Royale (Ryley, approx 2025-12 (11 months ago)) https://www.youtube.com/watch?v=BAAevNvgGNs
- `V_ABDOD`: Explaining EVERY Tornado King Activation in Clash Royale (Abdod, approx 2024-11 (2 years ago)) https://www.youtube.com/watch?v=fmfrmEZYvsg
- `W_MOBI`: Clash Royale Mighty Miner guide (mobi.gg, page says updated 2026-09-22) https://mobi.gg/en/tips/clash-royale-mighty-miner-guide
- `W_TTP`: Best ways to activate King Tower in Clash Royale (touchtapplay.com, 2022-03-16 (page itself says it may be outdated)) https://www.touchtapplay.com/best-ways-to-activate-king-tower-in-clash-royale/

Not read: fandom (402), Liquipedia (403), Sportskeeda (405); two king-activation videos and the Snax placements video had no transcript; Ryley and Abdod were read through keyword windows only.

## Quick rules for the executor (the high and medium ones usable now)
1. Single-target melee crossing: Skeletons at col 8/9, row 20, not in front of the unit (A1).
2. Building-targeter crossing: Goblin Cage / Cannon at col 8/9, row 20 (3 rows for a small building); never 2 rows from the river (A2).
3. Giant: start from the corner (col 1/16, row 29), not behind the king (A4).
4. Goblin Barrel in the air: Valkyrie directly behind the tower (col 3/14, row 27) (A5).
5. Hog push: Giant next to the Hog at the bridge to escape a Cannon (A8), 9 elixir.
6. Cycle: a played card returns after 4 other plays; cheapest 4 other plays for our deck after the Giant = 11 elixir (E1).
7. Pressure an opponent who has just committed a tank; hold Mini P.E.K.K.A as a reactive card, punish theirs in the back (E4, E5).


## A pull / placement

### A1 Skeleton centre pull vs single-target melee  [high]
- Archetype: all (defence); cards: Skeletons (or Knight, Spear Goblins as the distraction); ours: now
- Trigger: enemy single-target melee (Mini P.E.K.K.A, Prince, Knight, Lumberjack) has crossed the bridge in a lane and is still 4+ rows from our princess tower; we hold Skeletons; the enemy is not known to hold Zap/Arrows/Log for the skeletons
  1. place Skeletons in the middle between both princess towers - Skeletons [tile col 8.5, row 20 (4 below river), centre] (+0.0 s). Why: the unit must walk toward the centre; the moment it turns BOTH princess towers lock on, skeletons distract and chip; Mini P.E.K.K.A one-shots skeletons placed in front of him so do not place in front
- Not when: enemy ranged or splash unit (Wizard, Musketeer, Archers) or an enemy spell already in hand for the skeletons; enemy troop not yet committed to a lane
- Numbers: {"our_cost_elixir": 1, "vs_mini_pekka_cost": 4, "elixir_swing": "+3 if skeletons survive long enough for the towers to kill"}
- Source: V_PIXEN20 0:12-0:52; PLC 

### A2 Building pull at 4 tiles from the river, centre (both towers shoot)  [high]
- Archetype: all (defence); cards: Cannon, or Goblin Cage; ours: soon (arena 3-6, in the list the lead gave); Goblin Cage NOW
- Trigger: enemy building-targeting troop (Hog Rider, Giant, Royal Giant, Golem, Ram, Balloon) has crossed (or is about to jump) the river; our elixir >= building cost
  1. place the building in the centre line, 4 tiles below the river (3 for a small building such as Tesla) - Cannon / Goblin Cage [tile col 8.5, row 20 (4 below river), centre] (+0.0 s). Why: the unit walks to the building in the middle and enters the range of BOTH princess towers, so no tower hit is taken; bigger hitbox pulls from further away
- Not when: tower already low and an enemy spell (Fireball, Lightning, Earthquake) is in their hand: use A3; enemy ranged Royal Giant (building pull is useless); 2 tiles from the river is too close, the second tower does not reach
- Numbers: {"pixen_tiles_from_river": 4, "miyagi_tiles_small_building": 3, "too_close_tiles": 2, "golem_can_be_placed_further": true, "arithmetic_check": "centre col 8.5 row 20 is 7.4 tiles from the centre of a princess tower (col 3 row 25); a tower range of about 7.5 is a K value, UNVERIFIED, so rely on the sourced 3 to 4 tile rule and calibrate in the recorder"}
- Source: V_PIXEN20 0:55-1:40; V_MIYAGI 1:37-1:53, 3:30-4:02

### A3 High building placement to dodge a predicted spell  [medium]
- Archetype: cycle / control; cards: Cannon, or Goblin Cage; ours: soon (arena 3-6, in the list the lead gave)
- Trigger: opponent has shown Fireball / Earthquake / Lightning and predicts the centre tile for the building (they fire before our building lands); our building is the planned answer to their win condition
  1. place the building closer to the river than the standard tile, still in the centre - Cannon / Goblin Cage [tile col 8.5, row 18 (2 below river), centre] (+0.0 s). Why: a spell aimed at the usual tile misses; the building still kites and the princess tower still shoots (Pixen). Late game low placement also lets a building survive when they have no big spell (Miyagi)
- Not when: pulled unit must still walk into BOTH towers' range, so do not go closer than 3 tiles for a Hog if the second tower then does not reach (conflicts with the 1-tile spell tile; sources not reconciled)
- Numbers: {"anti_earthquake_lightning_tile_from_river": 1, "default_tiles_from_river": [3, 4]}
- Source: V_PIXEN20 3:41-4:02; V_MIYAGI 1:37-2:21, 4:10-4:35

### A4 Tank in the corner instead of behind the king  [medium]
- Archetype: beatdown (Giant); cards: Giant; ours: now
- Trigger: we start a Giant push and the opponent has a pulling building / Fisherman / cheap kiter in hand
  1. place the Giant in the back corner of the lane - Giant [tile col 1, row 29 (13 below river), left] (+0.0 s). Why: from behind the king he walks a long way and the enemy has time to put a building 4+ tiles out and drag him into both towers; from the corner there is no room for a far-away building, so the building must be placed closer to the lane
- Not when: less game-changing: the enemy can still distract him; do not use the corner when we need him at the bridge fast (late double elixir finishing)
- Numbers: {"building_pull_distance_for_tank": "further than 4 tiles possible only when the tank starts behind the king"}
- Source: V_PIXEN20 8:30-9:11

### A5 Valkyrie behind the tower vs Goblin Barrel  [medium]
- Archetype: defence; cards: Valkyrie; ours: now (enemy Goblin Barrel is arena 6)
- Trigger: enemy Goblin Barrel is launched at our princess tower (barrel is in the air); we hold Valkyrie and have 4 elixir
  1. place Valkyrie right behind the targeted princess tower as soon as the barrel launches - Valkyrie [tile col 3, row 27 (11 below river), left] (+0.0 s). Why: her 360 degree swing hits all three goblins as they land
- Not when: enemy has Zap/Log on the Valkyrie; barrel aimed at the far lane (we would have to pick the other princess tower)
- Numbers: {"valkyrie_cost": 4, "barrel_cost": 3, "goblins": 3}
- Source: V_PIXEN20 9:11-9:32

### A6 Skeletons placed ON a slow-attack splasher (Executioner / Bowler / Sparky)  [medium]
- Archetype: defence; cards: Skeletons; ours: needs an opponent card we do not use (our side can still execute the defence with our cards)
- Trigger: enemy Executioner, Bowler or Sparky walking toward our tower and we hold Skeletons (1 elixir)
  1. drop the three skeletons directly on top of the unit so they surround it in a triangle - Skeletons (+0.0 s). Why: one skeleton absorbs the splash hit while two attack; the attacker has a reload (Sparky charge, Executioner axe return, Bowler boulder return), so tower and skeletons get damage in
- Not when: skeletons placed in front of them die to one splash; needs perfect timing per source
- Numbers: {"skeletons_cost": 1}
- Source: V_PIXEN20 7:14-8:01

### A7 One ranged card in the middle vs split Wall Breakers  [low]
- Archetype: defence; cards: Wizard / Musketeer (source example: Witch); ours: partial: Musketeer NOW, Wizard SOON; only the Witch is in the source, transfer to our cards is arithmetic
- Trigger: enemy splits Wall Breakers to both lanes at the bridge
  1. place one ranged unit exactly in the middle between the lanes - Musketeer / Wizard [tile col 8.5, row 22 (6 below river), centre] (+0.0 s). Why: it kills the left breaker, then switches to the right one before they arrive; full counter at a small negative trade, leaving a healthy unit for a counter push
- Not when: Musketeer shot speed vs a wall breaker's run speed is unchecked for our cards; enemy Zap/Arrows on the single ranged unit
- Numbers: {"wall_breaker_cost": 2, "witch_cost": 5, "musketeer_cost": 4}
- Source: V_PIXEN20 5:04-5:37; K 

### A8 Hog Rider pushed past a defensive building by a big troop  [medium]
- Archetype: Hog / beatdown; cards: Hog Rider, Giant; ours: soon (arena 3-6, in the list the lead gave)
- Trigger: enemy has a Cannon / Tombstone-type building that would catch our Hog at the bridge and we have no spell for it; elixir >= 9
  1. place the Hog at the bridge - Hog Rider [tile col 3, row 17 (1 below river), left] (+0.0 s). Why: start the jump
  2. place Giant next to the Hog right as the Hog jumps - Giant [tile col 4, row 17 (1 below river), left] (+0.0 s). Why: the heavy troop pushes the Hog further out of the building's capture radius so it goes straight to the tower
- Not when: expensive (9 elixir); timing and placement must be perfect; do not use when Fireball or Zap/Arrows can pick off the Giant
- Numbers: {"total_elixir": 9}
- Source: V_PIXEN20 7:56-8:30

### A9 Two buildings in the cycle plus a distraction card  [medium]
- Archetype: cycle / control; cards: Cannon, Goblin Cage, Skeletons; ours: soon (arena 3-6, in the list the lead gave)
- Trigger: we are in the first 2 minutes, holding a building and Skeletons, enemy shows building-targeting win condition
  1. place the first building at the pull tile (A2) - Cannon [tile col 8.5, row 20 (4 below river), centre] (+0.0 s). Why: locks down the defence
  2. add Skeletons or a cheap distraction next to it - Skeletons [tile col 8.5, row 19 (3 below river), centre] (+0.5 s). Why: distract cards and buildings have the best synergy
  3. if the first building dies (spell, tank), play the second building - Goblin Cage [tile col 8.5, row 20 (4 below river), centre] (+0.0 s). Why: second building covers when the first is killed
- Not when: not for a deck without two buildings; our Goblin Cage is a spawner with low hit points so a spell kills it at lower cost
- Numbers: {"cannon_cost": 3, "cage_cost": 4, "skeletons_cost": 1}
- Source: V_MIYAGI 0:06-0:55

### A10 Building on the board is stored elixir; put it where it survives  [medium]
- Archetype: cycle / control; cards: Cannon, or Tesla later; ours: soon (arena 3-6, in the list the lead gave)
- Trigger: opponent has no big spell in hand (Fireball/Rocket/Lightning/Earthquake used) and we hold a building
  1. place the building high near the river in the centre (also zones out an enemy building in that area) - Cannon [tile col 8.5, row 18 (2 below river), centre] (+0.0 s). Why: a building the enemy cannot kill keeps adding elixir of value over its whole life; high placement helps offence and blocks enemy building placement
- Not when: enemy holds Fireball and we have a lone Cannon; a 3-elixir building that dies to a 4-elixir spell loses 1
- Numbers: {"example": "Miyagi: a Tesla placed high near the river killed a Fire Spirit, Wall Breakers and Bats over its life"}
- Source: V_MIYAGI 4:51-6:09

### A11 Anti-air building placement  [medium]
- Archetype: defence; cards: Tesla / Inferno Tower (air-capable building); ours: later (our Cannon cannot hit air; Tesla arena 10)
- Trigger: enemy Balloon / air card placed far back or on a side
  1. place the building one tile to the side where the air card is, at least 3 tiles below the river; or high near the river if the balloon was placed far back - Tesla [tile col None, row 19 (3 below river), either] (+0.0 s). Why: 2 tiles down means the other tower does not help; 3 tiles drags it into both towers
- Not when: Cannon does not shoot air
- Numbers: {"min_tiles_down": 3, "wrong_tiles_down": 2}
- Source: V_MIYAGI 1:45-3:09


## B king activation

### B1 Firecracker king activation (bait the shot with a troop next to the princess tower)  [medium]
- Archetype: defence; cards: Skeletons / Ice Spirit / Bats; ours: needs an opponent card we do not use (our side can still execute the defence with our cards)
- Trigger: enemy Firecracker is coming down our lane toward the princess tower
  1. place any cheap troop in the middle right next to the princess tower - Skeletons [tile col 6, row 24 (8 below river), either] (+0.0 s). Why: Firecracker targets it and the shrapnel flies onward into the king tower, activating it
- Not when: avoid when the shrapnel line would hit a princess tower instead; exact tile is shown on video only
- Numbers: {"our_cost_elixir": 1}
- Source: V_PIXEN20 2:11-2:28

### B2 Electro Spirit / Electro Dragon chain activation  [medium]
- Archetype: defence; cards: Skeletons / any cheap troop; ours: needs an opponent card we do not use (our side can still execute the defence with our cards)
- Trigger: enemy Electro Spirit about to jump on the princess tower, or Electro Dragon attacking it
  1. place a troop exactly between the king tower and the princess tower just before the Electro Spirit jumps - Skeletons [tile col 6, row 26 (10 below river), either] (+0.0 s). Why: the electric chain goes tower -> troop -> king tower; vs Electro Dragon the window is wider because it attacks several times
- Not when: timing is key; a mistimed placement just loses the unit
- Numbers: {"spirit_chain_range_since_2026_08_04": 3}
- Source: V_PIXEN20 2:28-3:01; DATA 

### B3 Fisherman hook king activation  [medium]
- Archetype: defence / cycle; cards: Fisherman; ours: later (arena 15)
- Trigger: enemy Hog Rider, Ram Rider, Battle Ram or a tank such as Mega Knight on our side
  1. place the Fisherman right in front of the king tower, one tile opposite the enemy troop - Fisherman [tile col 8.5, row 27 (11 below river), centre] (+0.0 s). Why: the hook pulls the troop into the king tower's range, activating it
- Not when: enemy ranged unit; Fisherman 870 hp dies to Fireball
- Numbers: {"fisherman_cost": 3}
- Source: V_PIXEN20 3:01-3:16

### B4 Mega Knight / Bandit king activation with Skeletons + Ice Spirit  [medium]
- Archetype: defence; cards: Skeletons, Ice Spirit; ours: needs an opponent card we do not use (our side can still execute the defence with our cards); Ice Spirit arena 8
- Trigger: enemy Mega Knight or Bandit on our princess tower side
  1. Skeletons first to guide the troop off the princess tower toward the king - Skeletons (+0.0 s). Why: melee target switches
  2. Ice Spirit to hold it in king range - Ice Spirit (+0.5 s). Why: freeze keeps it near the king tower while the king shoots
- Not when: do not do this with a Skeleton Giant: its death bomb plus the pulled position can lose the tower or give a three crown (Pixen calls this 'tower deactivation')
- Source: V_PIXEN20 3:16-3:40

### B5 Tornado king activation  [medium]
- Archetype: defence; cards: Tornado, Ice Spirit (for mini tanks); ours: later (Tornado arena 15)
- Trigger: enemy troop (Balloon, Hog, Executioner, Goblin Barrel goblins, Drill goblins, mini tanks) in our lane; Tornado in hand
  1. Tornado drops so the troop is pulled into king tower range - Tornado. Why: unit attacks the king tower and activates it
  2. vs mini tanks play the Ice Spirit before the unit crosses the bridge then Tornado quickly - Ice Spirit. Why: Ice Spirit timing and position matter more than the Tornado position; one tile off on the Tornado does not break it
- Not when: Balloon: the death bomb can hit the princess tower, so tighter timing (4:06-4:14); mistimed pull gives more tower damage; spawn positions per card are shown only on screen
- Numbers: {"tornado_off_by_one_tile_ok": true}
- Source: V_ABDOD 4:06, 4:45, 11:23, 14:06; W_TTP 

### B6 Firecracker knockback activations (Baby Dragon, Bowler, E-Dragon, Hero Mega Minion, Monk, Goblin Machine, Mega Knight)  [medium]
- Archetype: defence; cards: Firecracker; ours: later (Firecracker arena 12)
- Trigger: enemy Baby Dragon, Bowler, Electro Dragon, Goblin Machine, Mega Knight or a Hero Mega Minion / Monk using ability against our tower
  1. Baby Dragon: Firecracker knockback pulls it into king range - Firecracker. Why: knockback moves the dragon
  2. Bowler: Firecracker knockback kites it to the centre, then another troop activates the king - Firecracker. Why: knockback + troop
  3. Hero Mega Minion / Monk: Firecracker above the king tower in the middle of the arena; their ability then activates the king - Firecracker. Why: ability projectile hits the king
  4. Mega Knight: Firecracker plus Skeletons or Ice Spirit - Firecracker. Why: her range is longer than the Archer Queen
- Not when: placement tiles are on screen only in the source; none are numeric except the ones in F-entries
- Source: V_LEV_FC24 0:38-0:52, 1:44-1:51, 2:38-3:16

### B7 Projectile king activation (Executioner / Bowler) through a unit or building in front of the king  [low]
- Archetype: defence; cards: any building or troop; ours: needs an opponent card we do not use (our side can still execute the defence with our cards)
- Trigger: enemy Executioner or Bowler attacking our lane
  1. place a building or troop in front of the king tower - any [tile col 8.5, row 26 (10 below river), centre]. Why: the projectile aimed at it also hits the tower and activates the king
- Not when: article is from 2022 and flagged as possibly outdated
- Source: W_TTP 

### B8 Avoiding an unwanted king activation / pulling with Hog to the king  [unsourced]
- Archetype: various; cards: n/a; ours: unsourced
- Trigger: UNSOURCED: no read source explains how pros avoid activating the king (for example to keep a Rocket / Ram tower trade clean) or how a Hog is pulled to the king
- Not when: Known facts only: (K, low) the king wakes when it is damaged or when a princess tower falls. Pixen's Fisherman entry says hooked building-targeters such as Hog/Ram are pulled into king range. Nothing gives distances or a rule for staying asleep.
- Source: K 


## C Firecracker

### C1 Firecracker 5-tile kite (Pekka, Mini P.E.K.K.A, Lumberjack, Knight, Valkyrie)  [high]
- Archetype: bridge spam / Hog EQ / cycle; cards: Firecracker; ours: later (Firecracker arena 12; stats data/cards_all.json: range 6.0, hit 3.0 s, hp L11 304)
- Trigger: enemy melee troop (Pekka, Mini P.E.K.K.A, Lumberjack, Knight, Valkyrie, Inferno Dragon) has crossed the bridge in the lane
  1. place Firecracker in the middle of the arena 5 tiles below the bridge - Firecracker [tile col 8.5, row 21 (5 below river), centre] (+0.0 s). Why: the troop walks to the centre and the princess towers shoot it while Firecracker kites it with knockback; she fully counters Lumberjack and Mini P.E.K.K.A
  2. vs Inferno Dragon: kite then change lanes to counter push - Firecracker. Why: the dragon follows her
- Not when: opposing Cannon/Fireball one-shots her (Leviathan 8:00: cannon one-shots firecrackers); Evo Firecracker hp 304 at L11
- Numbers: {"tiles_from_bridge": 5, "hp_l11": 304, "range_tiles_dataset": 6.0, "cycle_cost_elixir": 3}
- Source: V_LEV_FC24 0:17-0:30, 1:00-1:17; V_LEV_HOGMM 8:40; DATA 

### C2 Firecracker snipe from the bridge (buildings 3 tiles or closer)  [medium]
- Archetype: Hog EQ / cycle / bridge spam; cards: Firecracker; ours: later
- Trigger: enemy has a defensive building within 3 tiles of the bridge on their side (for example Tesla, Cannon at the pull tile)
  1. play Firecracker at the bridge on our side so the building is inside her range - Firecracker [tile col 3, row 17 (1 below river), left] (+0.0 s). Why: she out-ranges the building and deals damage without taking any (also: bypass a hidden Tesla on an exact tile, shown on screen)
- Not when: buildings further than 3 tiles from the bridge; cannot be hit without crossing
- Numbers: {"snipe_distance_tiles_from_bridge": 3}
- Source: V_LEV_FC24 0:04-0:17, 1:00-1:08

### C3 Firecracker vs Goblin Barrel, Skeleton Barrel, Wall Breakers, Goblin Drill, Goblin Gang, Graveyard  [medium]
- Archetype: defence; cards: Firecracker, Skeletons; ours: later
- Trigger: enemy bait / swarm win condition
  1. Goblin Barrel: Skeletons first, then Firecracker - Skeletons (+0.0 s). Why: skeletons distract before the splash
  2. Wall Breakers: Firecracker one tile off centre - Firecracker [tile col 8, row 22 (6 below river), centre] (+0.0 s). Why: she hits both runners
  3. Graveyard: Firecracker in front of or behind the king tower - Firecracker [tile col 8.5, row 27 (11 below river), centre]. Why: splash covers the skeleton ring
  4. Goblin Drill: play her quickly - Firecracker (+0.0 s). Why: kills the drill goblins as they spawn
- Not when: when Fireball/Log/Arrows can kill her first (hp 304 at L11)
- Numbers: {"offcentre_tiles_wallbreakers": 1, "offcentre_tiles_cannon_pigs": [1, 2]}
- Source: V_LEV_FC24 0:30-0:38, 1:17-1:35, 2:30-2:38

### C4 Firecracker lane-switch trick (Mighty Miner and Hog EQ)  [low]
- Archetype: Hog EQ Mighty Miner; cards: Firecracker, Mighty Miner, Hog Rider; ours: later
- Trigger: enemy pushes one lane; our Firecracker is already in the other lane
  1. play Firecracker at a placement that makes the enemy troop switch lanes - Firecracker. Why: then she deals with Pekka
  2. play Mighty Miner / Hog in the other lane - Mighty Miner. Why: tank in front
- Not when: placement tile only on screen
- Source: V_LEV_HOGMM 0:43-0:57

### C5 Firecracker vs bridge spam and vs air: exact tiles / recoil distance  [unsourced]
- Archetype: bridge spam; cards: Firecracker; ours: later
- Trigger: UNSOURCED: per-card tile numbers are shown only on screen in the videos read; knockback distance in tiles and recoil timing are not stated; Minion Horde, E-Wizard, Archer Queen placements are 'this placement' in the source
- Not when: see trigger
- Source: V_LEV_FC24 1:44-2:22


## D Miner

### D1 Mighty Miner ability = lane switch after the defence  [medium]
- Archetype: Hog EQ Mighty Miner / Miner decks; cards: Mighty Miner (champion, 4 elixir), 1 elixir for Explosive Escape; ours: later (arena 17)
- Trigger: Mighty Miner has defended (or enemy push has committed in his lane) and the enemy lacks a counter in the other lane
  1. press Explosive Escape: he tunnels to the opposite lane and leaves a bomb at the starting point - Mighty Miner (+0.0 s). Why: surprise second front; the bomb hits the troops left behind (ground and air)
  2. add a support card in the new lane - Hog Rider / Firecracker (+1.0 s). Why: he arrives as a tank
- Not when: his ability is single use per deployment since the 2026-08-04 balance (older guides quote cooldowns); do not use if he has an enemy Zappy/Freeze/Zap about to hit him; keep HP for a counter push if possible
- Numbers: {"mm_elixir": 4, "ability_elixir": 1, "damage_ramp": "base 43 per hit, up to about 1000 dps (air_champions.json, secondhand)", "range_tiles_dataset": 1.6}
- Source: W_MOBI ; V_LEV_HOGMM 0:35-0:43, 6:56, 8:23-8:32; WS_MM 

### D2 Mighty Miner catches a Goblin Drill / Miner and keeps HP for the push  [medium]
- Archetype: Hog EQ Mighty Miner; cards: Mighty Miner; ours: later
- Trigger: enemy plays Goblin Drill in front (top ladder players nearly always do, for guaranteed damage) or Miner on our tower
  1. place Mighty Miner where he catches the unit - Mighty Miner (+0.0 s). Why: tank first, damage ramps
  2. pop the ability when it kills the pups / bats / Miner and he still has HP - Mighty Miner. Why: keeps HP for a counter push (Hog behind him)
- Not when: enemy plays the drill at the side (Leviathan 8:58) so he cannot be caught; his HP is low vs Inferno Dragon
- Source: V_LEV_HOGMM 0:19-0:35, 4:12-4:29, 11:15-11:29

### D3 Mighty Miner at the bridge forces out the enemy Miner / counter  [low]
- Archetype: Hog EQ Mighty Miner; cards: Mighty Miner; ours: later
- Trigger: enemy has no Barbarians (or the card that handles him) in cycle (Leviathan tracks their cycle)
  1. place Mighty Miner at the bridge - Mighty Miner [tile col 3, row 17 (1 below river), left] (+0.0 s). Why: forces their only answer, or he gets damage; then play Hog in the opposite lane
- Not when: enemy holds Barbarians / Zappies / Freeze
- Source: V_LEV_HOGMM 5:02-5:18, 6:40-6:56

### D4 Mighty Miner + Graveyard setup  [low]
- Archetype: Graveyard; cards: Mighty Miner, Graveyard; ours: later
- Trigger: enemy defence committed in one lane
  1. send Graveyard lightly on one side first - Graveyard (+0.0 s). Why: enemy must respond
  2. then Explosive Escape to the other lane - Mighty Miner. Why: switch while they are distracted
- Not when: no other detail
- Source: W_MOBI 

### D5 Mighty Miner bomb: damage, radius, delay, tower and troop interactions  [unsourced]
- Archetype: champion; cards: Mighty Miner; ours: later
- Trigger: UNSOURCED: no read source gives the bomb damage, radius, fuse time, whether it damages towers, or how to use it to pull a troop. Known: ability = Explosive Escape, 1 elixir, bomb hits ground and air units at his starting point (mobi.gg and a search summary). The only usage seen on video: kill bats / pups / Pekka with the bomb, keep his HP for a push.
- Not when: We refuse to invent a pull distance for the bomb.
- Numbers: {"mm_range_dataset": 1.6}
- Source: WS_MM ; V_LEV_HOGMM 6:08, 8:23

### D6 Miner + Poison cycle, aggressive poison on offence  [medium]
- Archetype: Miner Poison; cards: Miner, Poison, Wall Breakers / Bats; ours: later (Miner arena 11, Poison arena 9)
- Trigger: enemy places Ice Wizard, Furnace or Goblin Hut near their tower; Miner/Poison in hand
  1. Miner low on the tower first - Miner (+0.0 s). Why: enemy troop returns for the Miner and stays under the poison
  2. Poison on the building / Ice Wizard immediately - Poison (+1.0 s). Why: worth it; also catches a 3-elixir Mega Minion, tower damage
- Not when: do not poison a Ronin or Mega Minion alone; do not Bomb Tower in the middle when they hold Lightning; use bomb tower late and lock/log afterwards; only 'go aggressive with poison' in double/triple elixir
- Numbers: {"e_giant_plus_lightning_elixir": 13, "poison_on_drill_matchup": "go aggressive with Miner and Bats all the time"}
- Source: V_EFBOX 3:08-3:32, 4:50, 5:46-6:02, 6:32-6:47

### D7 Respond to Goblin Drill: log order depends on where it spawns  [medium]
- Archetype: Miner Poison / any with a log; cards: Log or Zap, ground troops; ours: later (Log arena 11, Goblin Drill late; Zap arena 5 as a stand-in is unsourced)
- Trigger: enemy Goblin Drill placed
  1. wait for the drill to spawn; if it spawns in front of our king tower, log first then troops - The Log. Why: the goblins are in front
  2. if it spawns in the back, troops first, then log - The Log. Why: troops go to the goblins' side
- Not when: only one source
- Source: V_EFBOX 6:16-6:32

### D8 Miner chip on a tower, miner behind the tower, miner vs buildings, miner from the king  [unsourced]
- Archetype: Miner; cards: Miner; ours: later
- Trigger: UNSOURCED: no read source gives Miner's tower-damage reduction, how many hits a tower takes, a behind-the-tower placement, or pulling from the king. Dataset: 3 elixir, 193 damage per hit L11, hit speed 1.2 s, speed 90 (2023). Earlier agents quote about 37 to 40 per hit to towers (low, unverified).
- Not when: n/a
- Numbers: {"miner_cost": 3, "dmg_l11": 193, "hit_speed_s": 1.2}
- Source: DATA 

### D9 Counter an enemy Mighty Miner  [medium]
- Archetype: defence; cards: Musketeer, Zap; ours: now (Musketeer) / SOON (Zap)
- Trigger: enemy Mighty Miner ability available
  1. place Musketeer in the middle of the field to anticipate Explosive Escape - Musketeer [tile col 8.5, row 22 (6 below river), centre] (+0.0 s). Why: she covers both lanes after the tunnel
- Not when: Zappies and Freeze stop him; he cannot hit air
- Source: W_MOBI 


## E cycle

### E1 Cycle count: a played card is back after 4 other plays  [medium]
- Archetype: all; cards: any 8-card deck; ours: now
- Trigger: we need a key card (Giant, Arrows, Fireball, Hog) again; we know the order of the queue
  1. play the cheapest cards until the key card shows as 'next', then it is in hand after the following play - cheapest cards. Why: queue rule: a played card goes to the back of 4 waiting cards
- Not when: if the opponent has a card that makes us skip plays (Mirror) the order changes
- Numbers: {"plays_until_card_returns": 4, "elixir_regen_s_per_elixir": {"single": 2.8, "double": 1.4, "triple": 0.93}, "our_deck_example": "our deck costs: Giant 5, Mini P.E.K.K.A 4, Musketeer 4, Knight 3, Archers 3, Arrows 3, Minions 3, Spear Goblins 2; after playing the Giant the cheapest four other plays cost 2+3+3+3 = 11 elixir = 30.8 s at 2.8 s per elixir (arithmetic)"}
- Source: RULES ; V_RYLEY26 2:35

### E2 Spell-cycle race / out-cycle: cheap card, then win condition  [medium]
- Archetype: 2.6 Hog Cycle / Hog EQ; cards: Log, Hog Rider, Fireball; ours: soon (arena 3-6, in the list the lead gave) for Hog + Fireball; Log later
- Trigger: opponent has a slower cycle (their cheapest 4 cards cost more than ours) and no answer in hand for the win condition
  1. log (or any cheap card) only to cycle - The Log (+0.0 s). Why: advance the queue
  2. play the win condition immediately after the opponent spends - Hog Rider [tile col 3, row 17 (1 below river), left] (+0.0 s). Why: they cannot defend in time
- Not when: if the opponent has a counter in hand; do not overcommit
- Numbers: {"hog_cost": 4}
- Source: V_RYLEY26 7:41-7:52, 8:16-9:33; V_LEV_HOGMM 2:00, 8:15-8:23

### E3 Early Hog (or win condition) to delay the opponent's sniper responses  [low]
- Archetype: Hog EQ; cards: Hog Rider; ours: soon (arena 3-6, in the list the lead gave)
- Trigger: we just placed a ranged card (Firecracker / Musketeer) in the back and the enemy holds bats / spells to snipe it
  1. play a really early Hog - Hog Rider [tile col 3, row 17 (1 below river), left] (+0.0 s). Why: any troop they play to snipe our ranged unit must now be played much later; our Hog gets more damage
- Not when: opponent has a building in cycle that will catch the Hog
- Source: V_LEV_HOGMM 3:40-3:55

### E4 Elixir pressure when the enemy has committed a tank  [medium]
- Archetype: control / bait; cards: any cheap pressure card; ours: now
- Trigger: enemy tank (E-Giant, Giant) crosses the bridge while they are at single elixir
  1. pressure the same or opposite side with a cheap card - any (+0.0 s). Why: they must choose between defending and a spell for our tower; E-Giant (8) plus Lightning (6, source says 13 total) is more than they have
- Not when: if their spell is in hand and our troops are clumped
- Numbers: {"enemy_elixir_example": 13}
- Source: V_EFBOX 0:29-1:26

### E5 Punish a back-placed Pekka / big reactive card  [medium]
- Archetype: control; cards: any pressure; ours: now
- Trigger: enemy places a P.E.K.K.A (or Mini P.E.K.K.A) in the back preemptively
  1. pressure the opposite lane at once - any (+0.0 s). Why: the card sits there as a wasted card while we pressure
- Not when: if it is a bait for a counter-push
- Source: V_EFBOX 10:58-11:14

### E6 Reading the opponent's deck from the first plays  [low]
- Archetype: all; cards: n/a; ours: now
- Trigger: first 1 to 3 enemy plays
  1. Drill placed in front early = they play it for guaranteed damage; Drill at the side = disguised variant; Goblin Hut + Furnace + Ice Wizard = building deck weak to Poison - n/a. Why: adjust: save the Log/Zap for the Drill, do not poison a 3-elixir card
- Not when: a single sample
- Source: V_EFBOX 3:50-4:35, 5:32-6:09; V_LEV_HOGMM 8:58-9:06

### E7 Zap retargets a tower; spell timing as a mini-trick  [low]
- Archetype: all; cards: Zap; ours: soon (arena 3-6, in the list the lead gave) (arena 5)
- Trigger: our tower is about to kill a key troop; enemy holds Zap
  1. expect a last-second Zap that resets the tower's target; play a cheap troop so the tower retargets the right unit - Skeletons (+0.0 s). Why: tower retargets to the cheap troop, the wanted target (Inferno Dragon) then gets shot
- Not when: single source
- Source: V_LEV_HOGMM 4:29-4:45

### E8 Bait order: bait the Log before the Barrel; pre-log vs the high arc  [medium]
- Archetype: bait; cards: Log; ours: later
- Trigger: enemy holds a Log and plays Goblin Barrel; or we play Goblin Barrel against a Log holder
  1. bait the Log with another card first - any. Why: then the barrel lands
  2. or send the barrel behind our own tower / corner (higher arc and slower flight) to fake a pre-log - Goblin Barrel [tile col 3, row 3 (-13 below river), left]. Why: enemy pre-logs and misses
  3. if the enemy barrel has a high slow arc, pre-log it at yourself - The Log. Why: it is going behind the tower
- Not when: n/a
- Source: V_PIXEN20 5:37-6:50

### E9 Opening: hand and elixir reading (hand shuffling at the start)  [unsourced]
- Archetype: all; cards: n/a; ours: unsourced
- Trigger: UNSOURCED: no read source describes hand shuffling at the start of a match. The opening hand is random and cannot be changed (K, low). After 4 to 5 enemy plays their queue is known: track the 4 waiting cards (rule E1).
- Not when: n/a
- Source: K 


## F pocket

### F1 Playing in the pocket (opponent's side after a tower falls): tank in the pocket  [medium]
- Archetype: Royal Giant / Golem / Giant; cards: Royal Giant / Golem (source), our Giant as the nearest card; ours: now for Giant; RG/Golem later
- Trigger: an enemy princess tower is destroyed (or we deliberately trade towers) so the area beside that tower in their half is open to us
  1. place the tank in the opened pocket, then freeze/spells and support - Giant. Why: it starts next to the tower and wins the tower race; the source rates Royal Giant first, Golem second as 'pocket player'
  2. a sneaky Royal Giant at the bridge works about as well - Royal Giant [tile col 3, row 17 (1 below river), left]. Why: Sweaty Clash quote
- Not when: not measured: how many rows beyond the river the pocket reaches (assume it reaches the destroyed tower's row; UNVERIFIED, measure in the recorder)
- Numbers: {"pocket_depth": "UNSOURCED; tiles.py notes the reach has not been measured"}
- Source: V_SWEATY 0:08-0:35, 3:40, 20:04

### F2 Pocket behind / beside our own tower (the 'dead zone')  [low]
- Archetype: defence; cards: Valkyrie, Musketeer, Sparky (source); ours: partial: Valkyrie, Musketeer NOW
- Trigger: we need splash to hit a clump, or a ranged unit that cannot be reached first; the tower is the front
  1. place right behind the tower (rows 27-28 behind cols 2-4 / 13-15) - Valkyrie / Musketeer [tile col 3, row 27 (11 below river), left] (+0.0 s). Why: Valkyrie hits a landing barrel; Sparky behind the tower has a bigger splash radius vs Royal Hogs
  2. a troop in the middle next to the princess tower for king activation (B1/B2) - Skeletons [tile col 6, row 24 (8 below river), either] (+0.0 s). Why: king activation
- Not when: Musketeer/Wizard/Witch 'in the pocket' and tank killer in the pocket are NOT in any read source
- Numbers: {"tower_footprint": "cols 2-4 rows 24-26 (tiles.py)"}
- Source: V_PIXEN20 4:41-5:04, 9:11-9:32

### F3 Tank killer in the pocket / Musketeer-Wizard-Witch pocket placement  [unsourced]
- Archetype: defence; cards: n/a; ours: unsourced
- Trigger: UNSOURCED: no read source supports 'tank killer in the pocket' or that Musketeer/Wizard/Witch are placed in the pocket as a principle
- Not when: n/a
- Source: K 


## Not sourced (do not invent)
- Fireball + Log double-spell value: no read source gives the combination or numbers
- Inferno reset timing (Zap/Log/E-spirit): only the generic words 'reset' appear (Ryley, Leviathan 10:03); no stun length or ramp timing in a read source
- Spell-bait order (which bait first): only the Log-before-Barrel principle (E8)
- Graveyard setup details: only mobi.gg 'send lightly' (D4) and Firecracker placements (C3)
- X-Bow lock: the danroyale Mighty Miner X-Bow video (2026-11, 14 min) had no transcript panel; nothing read
- Lavaloon timing: nothing read
- Split-lane tricks: only 'dual lane pressure' remarks (Efbox 12:00); no numbers
- Overtime tricks, last-second tower finishing: nothing read
- Elixir-trade benchmark (how many elixir positive a pro aims for): only examples: Mini P.E.K.K.A 4 vs Giant 5 = +1; Skeletons 1 vs Mini P.E.K.K.A 4 = +3; no pro-stated target number found
- Bridge-spam timing windows: nothing numeric read
- Miner chip damage on towers, miner behind the tower, miner from the king: see D8
- Mighty Miner bomb numbers and bomb-pulls: see D5
- Tile numbers for Pixen/Leviathan placements shown on screen only: the transcripts say 'this tile'; needs frame reading of the videos or the in-game measurement
- King activation avoidance, Hog pull to the king: see B8
- Pocket reach in tiles after a tower falls: not measured; see F1

## Integration notes for the lead
- A1, A2, A4, A5 are executable today with our cards; the pull tiles (row 20 vs row 19) need one calibration game in the recorder because Pixen (4) and Miyagi (3) differ.
- The pocket after a tower falls is not measured in tiles.py; add a measurement before using F1.
- Everything else needs cards we do not own yet.
