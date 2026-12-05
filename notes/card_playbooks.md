# Card playbooks (2026-11-26)

Data file: `data/card_playbooks.json` (per card: `use_when`, `never_when`, `counters`, `countered_by`, `synergy`, `trade`, `tower_king`, `mistakes`, `vs` for 19 arena 1-3 opponent cards). This note is generated from it.
Grid: `clash_recorder/tiles.py` (18 cols, bridges cols 3 and 14, centre line between cols 8 and 9, own half rows 17..31). The brief says river rows 16-17, tiles.py assumes 15-16; every tile also gives rows-below-river so it is robust to a one-row shift.
Nothing here was tested in a match.

## What this is based on, and what is NOT done
- No YouTube transcript was freshly read this session: the built-in browser pane was hidden and shared with other agents, the transcript panel never rendered, and an attempt to fetch the transcript through YouTube's internal API from the page was blocked by the permission classifier (not worked around). Transcript-derived items are SECONDHAND from earlier agents.
- No fresh RoyaleAPI/StatsRoyale/fandom page was read (royaleapi.com returned a Cloudflare 403 in the shared browser, Sportskeeda returned HTTP 405, TrophyCoach card-specific URLs returned 404).
- Matchup tables (vs) are mostly Claude mechanics + arithmetic on 2023 stats: confidence 'low' unless a source id is given in the note's card section.
- Tests were not added: this task owned only data/card_playbooks.json and notes/card_playbooks.md. The validation done here is the build script's asserts (all 17 cards, 19 matchups each, source ids resolve).
- Source ids (`V_*` = YouTube transcript read by an earlier agent, `TC_*` etc. = web page fetched, `API` = 2023 stats dataset, `K` = Claude knowledge, low confidence): see the `sources` block in the JSON. Confidence: high = 2+ independent sources, medium = one source, low = Claude knowledge/arithmetic.

## Cross-card rules
- First ~30 to 45 s: play nothing or one 1 to 2-elixir card to read their first card; no Giant. (V_Sweep; V_OJSweep; V_Innvader; high)
- When they spend 4+ elixir in one lane (estimate <= 4), send Giant (with 8+ elixir) or a cheap card in the OPPOSITE lane at once. (V_NS; V_Sweep; V_Vlakx; V_Ian; TC_GIANT; high)
- Answer with the cheapest sufficient card: Skeletons (Mini P.E.K.K.A/Musketeer/Wizard, no spell seen) < Knight (melee single target, in the middle) < Musketeer/Archers (air) < Arrows (swarm) < Mini P.E.K.K.A (tank) < Valkyrie (ground swarm). (V_ARCTO; V_Pixen; V_NS; V_Abdod; high)
- Keep Mini P.E.K.K.A for a tank (Giant, Hog, Ram, Prince); do not use her on swarms or air. (V_NS; V_Innvader; V_Abdod; high)
- Keep Arrows in hand while the Giant pushes; fire the moment a swarm lands on the push. (V_BDWC; TC_BEAT; medium)
- Melee single-target attackers are pulled by a cheap troop in the middle (cols 8/9, row 20) so both princess towers shoot; ranged units and building-targeters are not pulled by troops. (V_Pixen; V_Sleepy; V_Hypo22; high)
- Giant: Cage at 4-3 (col 7/10, row 20). Hog: Cage in line (col 3/14, row 20). Never a building pull on a ranged Royal Giant. (PLC; V_Hypo22; V_BD100; medium)
- Fireball/Arrows: wait for the second unit to step into the radius; never on one cheap unit; never on the king tower. (V_BD13; V_BD100; GPM; high)
- Do not place two fragile ranged cards within 2.5 tiles (Fireball radius) or Archers within 3.5 (Arrows) of each other when they have shown a spell. (PLC; V_NS; medium)
- This account is level 1 to 5 on most cards (Arrows 1, Skeletons 1, Fireball 3, Minions 3, Giant 3): spell kill checks must use the real levels (cards_all.json), not guide numbers for level 11. Enemy level is assumed 4. (API; data/account_levels.json; medium)

## Which of our cards beats which arena 1-3 card (from the `vs` tables)

Giant and Hog Rider are excluded from the 'win' column (they are win conditions, not answers).

| Opponent card | Cards that win (confidence) | Even / needs tower or support (owned) | Owned cards that do poorly or cannot interact |
|---|---|---|---|
| barbarians | Minions (m), Valkyrie (m), Mega Minion* (l), Wizard* (l) | Fireball | Giant, Mini P.E.K.K.A, Musketeer, Archers, Spear Goblins, Goblin Cage, Skeletons, Arrows, Knight |
| elite barbarians | Minions (l), Mega Minion* (l) | Valkyrie | Giant, Mini P.E.K.K.A, Musketeer, Archers, Spear Goblins, Goblin Cage, Skeletons, Arrows, Knight, Fireball |
| goblins | Fireball (m), Minions (m), Valkyrie (m), Wizard* (m), Knight (l), Mega Minion* (l) | Archers, Skeletons, Arrows | Mini P.E.K.K.A, Musketeer, Spear Goblins, Goblin Cage |
| skeleton army | Arrows (h), Valkyrie (h), Fireball (m), Minions (m), Wizard* (m), Zap* (m), Mega Minion* (l) |  | Giant, Mini P.E.K.K.A, Musketeer, Archers, Spear Goblins, Goblin Cage, Skeletons, Knight |
| minions | Fireball (m), Wizard* (m) | Musketeer, Archers, Spear Goblins, Arrows, Minions | Mini P.E.K.K.A, Goblin Cage, Skeletons, Knight, Valkyrie |
| knight | Mini P.E.K.K.A (m), Minions (m), Cannon* (l), Mega Minion* (l) | Musketeer, Archers, Spear Goblins, Skeletons, Knight, Valkyrie | Goblin Cage, Arrows, Fireball |
| archers | Fireball (m), Skeletons (m), Valkyrie (l), Wizard* (l) | Mini P.E.K.K.A, Musketeer, Archers, Spear Goblins, Knight | Goblin Cage, Arrows, Minions |
| giant | Goblin Cage (h), Mini P.E.K.K.A (h), Cannon* (h), Minions (m), Archers (l), Musketeer (l), Mega Minion* (l) | Spear Goblins, Valkyrie | Skeletons, Arrows, Knight, Fireball |
| bomber | Fireball (m), Minions (m), Musketeer (m), Archers (l), Knight (l), Valkyrie (l), Mega Minion* (l) | Mini P.E.K.K.A, Arrows | Spear Goblins, Goblin Cage, Skeletons |
| cannon | Minions (h), Mega Minion* (m) | Mini P.E.K.K.A, Fireball, Valkyrie | Giant, Musketeer, Archers, Spear Goblins, Goblin Cage, Skeletons, Arrows, Knight |
| tombstone | Knight (l), Minions (l), Valkyrie (l), Mega Minion* (l) | Mini P.E.K.K.A, Musketeer, Archers, Spear Goblins, Fireball | Giant, Goblin Cage, Skeletons, Arrows |
| baby dragon | none | Musketeer, Archers, Fireball | Mini P.E.K.K.A, Spear Goblins, Goblin Cage, Skeletons, Arrows, Knight, Valkyrie, Minions |
| valkyrie | Minions (h), Mega Minion* (m), Mini P.E.K.K.A (l) | Musketeer, Knight, Valkyrie | Archers, Spear Goblins, Goblin Cage, Skeletons, Arrows, Fireball |
| mini pekka | Minions (h), Skeletons (h), Mega Minion* (m) | Mini P.E.K.K.A, Musketeer, Archers, Spear Goblins, Knight | Giant, Goblin Cage, Arrows, Fireball, Valkyrie |
| musketeer | Skeletons (m), Knight (l), Mini P.E.K.K.A (l), Valkyrie (l) | Musketeer, Fireball | Archers, Spear Goblins, Goblin Cage, Arrows, Minions |
| wizard | Skeletons (m), Mini P.E.K.K.A (l), Musketeer (l) | Knight, Fireball, Valkyrie | Archers, Spear Goblins, Goblin Cage, Arrows, Minions |
| hog rider | Goblin Cage (h), Cannon* (h), Mini P.E.K.K.A (m), Minions (m), Mega Minion* (l) | Musketeer, Archers, Spear Goblins, Valkyrie | Giant, Skeletons, Arrows, Knight, Fireball |
| prince | Knight (m), Minions (m), Skeletons (m), Mini P.E.K.K.A (l), Mega Minion* (l) | Musketeer, Archers, Spear Goblins, Valkyrie | Goblin Cage, Arrows, Fireball |
| witch | Valkyrie (m) | Musketeer, Arrows, Fireball | Mini P.E.K.K.A, Archers, Spear Goblins, Goblin Cage, Skeletons, Knight, Minions |

`*` = card not yet unlocked. (h/m/l) = confidence.

## Giant (5 elixir) - owned
Role: tank / win condition (beatdown). Targets: buildings only (ignores troops, cannot hit air). Level on account: 3.
Stats: speed=slow (45 in dataset; Musketeer 60), hit_speed_s=1.5, range_tiles=1.2, hp_L3=1930, hp_L5=2335, dmg_L3=120 (API).

Soaks tower fire so the troops behind him kill the defenders. Alone he costs 5 and is answered by 4 (Mini P.E.K.K.A) or 3 (Cannon), so the value is only in the push behind him and in punishing an over-spend. He cannot defend.

Level 3 on this account: his HP/damage are low, so he dies faster than guides based on level 11. TrophyCoach numbers (level 11: 3,968 HP, 253 dmg) are for max tournament level, not this account.

**Use when**
- If Opponent just placed 4+ elixir (estimated now 4 or less), no counter in their lane seen alive, own elixir >= 9 (>= 8 after 2:00), Musketeer or Mini P.E.K.K.A in hand: Giant at the bridge in the lane OPPOSITE their last play, then Mini P.E.K.K.A or Musketeer 2 rows behind within 1 to 2 s (keep >= 3 elixir for support). [tile col 3, row 17 (1 rows below river), mirror col 14] Why: Undefended he lands 3 to 4 hits (about 1,000 tower damage at level 11) before a counter arrives; eight sources say punish a big spend at once (TC_GIANT; V_Sweep; V_Vlakx; V_Ian; V_NS; V_BDWC; high)
- If Single elixir (before 2:00), own elixir 10 and nothing on the board, opponent has shown >= 2 plays and no overspend to punish: Giant in the back corner of the lane away from their last strong defence (tile col 1 or 16, row 29, not behind the king tower), then follow with Musketeer / Mini P.E.K.K.A once he passes the river. [tile col 1, row 29 (13 rows below river), mirror col 16] Why: TrophyCoach: 'never start Giant at the bridge'; Sweep: number-one mistake is a bridge Giant after every defence. A corner start also stops the opponent kiting him with a far building (TC_BEAT; V_Sweep; V_Pixen; medium)
- If Own defender survived near the bridge (hp > 50 %), opponent estimate <= 4, own elixir >= 8: Support card (Musketeer, Mini P.E.K.K.A or Archers) directly behind the survivor first; add the Giant behind or in front only if elixir after it is still >= 3. [tile: survivor's column, 2 rows behind it] Why: 3-elixir defence becomes a 6-elixir attack; Ian77: counter-push first, tank after. Giant in front only when they cannot pressure back (V_NS; V_Ian; V_Sweep; V_OJSweep; medium)
- If Double elixir (from 2:00), own elixir >= 8, enemy side clear of buildings: Commit Giant + Musketeer (+ Mini P.E.K.K.A when at 10) in one lane; Arrows held for a swarm; do not split the push. [tile col 3, row 17 (1 rows below river), mirror col 14] Why: TrophyCoach beatdown: 2:00 to 3:00 build, 3:00+ commit; one double-elixir push can win a game behind on tower HP (TC_BEAT; V_NS; medium)
- If Giant has been placed and crossed (or is about to cross) the river: Slower or equal-speed support goes directly behind in the SAME column; Musketeer (faster than the Giant) is placed 2 to 3 s after him, not at the same time, or she overtakes him. [tile: giant column, 2 rows behind] Why: BrainDead: a faster troop must be lined up exactly or it passes the tank; dataset speeds Giant 45 vs Musketeer 60 vs Mini P.E.K.K.A 90 (V_BD13; V_BD100; API; medium)

**Never when**
- Holding the Giant to defend an enemy push: He only attacks buildings, deals no defensive damage to troops (TC_GIANT; high)
- Their lane has a live Cannon/Tombstone/Inferno, or Mini P.E.K.K.A is believed in their hand: A building kites him to the middle and wastes HP; one 4-elixir tank killer ends the push. Play the other lane or cycle (V_BDWC; V_Abdod; V_Hypo22; TC_GIANT; high)
- Opening (first ~45 s) with the Giant when the opponent has shown nothing: First minute is for information; a Giant at 10 elixir with no information is a free opposite-lane punish (advise.py already waits 45 s) (V_Sweep; V_OJSweep; V_Innvader; high)
- Stacking 8+ elixir of troops behind one Giant against a Fireball/Arrows deck: One Fireball erases the support; cap early support near 3 to 4 elixir until he crosses the bridge (TC_GIANT; medium)
- Opponent holds a swarm (Skeleton Army, Goblins, Barbarians) and our Arrows or Valkyrie/Knight are not in hand: Swarms shred a Giant that ignores them; keep Arrows ready while he pushes (V_BDWC; V_Hypo22; medium)
- Lone Giant at the bridge in single elixir against a player who just defended cheaply: Only acceptable at low arenas / vs passive bots; competent players answer for 4 elixir (V_BDWC; TC_BEAT; medium)
- Their last defence of the Giant lane cost them little: Do not follow with more troops into a lane they just defended cheaply; switch lanes (V_Sweep; V_NSover; medium)

**Counters**: Archers / Musketeer / Wizard / Bomber / Cannon-less ranged units (They cannot stop him alone; he walks to the tower while the tower and support kill them; medium); any tower-only defence (nothing in hand) (3 to 4 tower hits for 5 elixir; high)

**Countered by**: Inferno Tower / Inferno Dragon (melts him in about 4 s; reset with Zap (when we own it); high); Mini P.E.K.K.A / P.E.K.K.A / Elite Barbarians (high single-target DPS kills him and the survivor counter-pushes; high); Cannon / Tombstone / any building (pulls him to the middle; the skeletons or tower finish; high); Skeleton Army / Goblins / Barbarians (swarm DPS while he ignores them; medium); Minions / Baby Dragon (air DPS he cannot answer; our Musketeer/Archers must; medium)

**Synergy**: Mini P.E.K.K.A [0.95] behind him 2 rows (3,19 with Giant at 3,17); kills defenders; same card answers their Giant (high); Musketeer [0.9] range 6 shoots over him, hits air; placed after he crosses (high); Spear Goblins / Knight [0.5] cheap second card right behind him at the bridge; Knight absorbs melee (low); Arrows (held) [0.6] answer to Skeleton Army / Goblins that jump the Giant (medium); Valkyrie / Wizard (unlock soon) [0.6] splash answer behind him vs swarms (TrophyCoach: Giant needs a splash answer + a single-target ranged card) (medium)

**Elixir trade**: Giant 5 vs their answer: Mini P.E.K.K.A 4 (we are -1 and survive nothing), Cannon 3 plus Skeletons (we lose ~3). Positive only when their answer costs >= 7 or when the push behind him finishes the tower. Giant + Musketeer = 9 elixir. Defending a push for less than they spent is the hidden win, the Giant is never that. (TC_GIANT; V_NS; medium)

**Tower / king**: He attacks the first building in his lane (princess tower), then the king tower once a princess falls. Once an enemy princess is down the king tower can shoot him if he walks into its range. Giant does not activate our own king tower; our king activates only when our towers/king take damage. Never use the Giant to 'activate' anything. (K; low)

**Beginner mistakes**: (1) Throwing him at the bridge after every defence (Sweep, number-one mistake). (2) Sending Giant plus Musketeer plus Mini P.E.K.K.A in one clump into a Fireball deck. (3) Playing support at the same time as the Giant so the faster Musketeer walks past him. (4) Dropping everything into one lane and leaving no elixir for the other lane counter-push. (5) Ignoring an Inferno Tower or Cannon already placed in that lane. (6) Using the Giant to 'defend': he does not attack troops.

**Versus arena 1-3 opponents** (W wins / E even or needs support / L loses / X cannot interact; h/m/l confidence)

| Opponent | Result | Note |
|---|---|---|
| barbarians | L (l) | four to five melee bodies kill him; he ignores them. Needs Valkyrie/Arrows-class cleanup |
| elite barbarians | L (m) | two very fast hard hitters delete him; do not push into them |
| goblins | E (l) | three fast chippers; Musketeer/Archers/Arrows behind him clear them |
| skeleton army | L (m) | 15 skeletons chew him; hold Arrows (or Knight) to clear |
| minions | E (m) | air DPS on him; Musketeer/Archers must be behind him |
| knight | E (l) | Knight hits him but is killed by support; cheap for them, tank-killer only with Mini P.E.K.K.A |
| archers | W (l) | cannot stop him; kill them with support or tower after |
| giant | E (m) | ignores each other, race of tower damage; defend theirs with Mini P.E.K.K.A first |
| bomber | E (l) | splash on him and support; Musketeer/Archers outrange it (4.5) |
| cannon | L (h) | kites him to the middle; pick the other lane |
| tombstone | L (m) | pulls him; four skeletons chew; other lane |
| baby dragon | E (l) | splash air DPS; Musketeer is the answer, tower helps |
| valkyrie | E (l) | she hits him for decent damage; support kills her; do not stack |
| mini pekka | L (h) | the cheapest reliable answer to a Giant (4 elixir) |
| musketeer | W (l) | low DPS on a tanky Giant; support kills her |
| wizard | E (l) | splash on the whole push; Fireball/Arrows or stagger troops |
| hog rider | X (l) | ignores each other; race, defend the Hog separately |
| prince | E (l) | charge hits him for double damage; Mini P.E.K.K.A kills the Prince |
| witch | E (l) | skeleton chip plus splash on support; kill her first |

## Mini P.E.K.K.A (4 elixir) - owned
Role: single-target tank killer / counter-push. Targets: ground only (cannot hit air). Level on account: 5.
Stats: speed=fast (90), hit_speed_s=1.6, range_tiles=0.8, hp_L5=776, dmg_L5=411 (API).

Highest damage per hit in the deck and the named answer to the enemy Giant, Hog, Royal Giant, Battle Ram. Fully countered by swarms (one target at a time) and air (cannot target it). Keep her for tanks; do not spend her on swarms.

**Use when**
- If Enemy Giant (or Golem, Prince, Knight, Hog-class single heavy) has crossed the river or is at the bridge: Mini P.E.K.K.A in that lane 2 to 3 tiles in front of our princess tower, between tower and centre (col 4, row 21 on the left; mirror col 13), so the tank is inside both the tower's and her reach. [tile col 4, row 21 (5 rows below river), mirror col 13] Why: Six or more sources name her as the Giant answer; she kills a Giant in ~4 hits while the tower also shoots it, and the survivor counter-pushes (TC_GIANT; V_Hypo22; V_NS; V_Abdod; V_Innvader; PG16; PLC; high)
- If Enemy Hog Rider or Battle Ram approaching our lane, no Cage/Cannon available: Mini P.E.K.K.A in the Hog's lane 4 rows from the river (col 3, row 20) the moment it reaches the river; must land 'quick enough' for two hits. [tile col 3, row 20 (4 rows below river), mirror col 14] Why: Hypo: if placed late the Hog connects first; spelling a Ram is wasteful, she kills the ram and its Barbarians (V_Hypo22; V_Hypo2; PLC; medium)
- If After a defence with the opponent drained (estimate <= 3) or they just lost a big card, own elixir >= 6: Send a surviving Mini P.E.K.K.A across alone as the tank, or add Giant/Musketeer behind if elixir >= 8. [tile: survivor lane; bridge column] Why: OneChilledGamer: use as the tank for a counterattack once they are low; Sweep/Ian77: surviving defender is free pressure (OCG_MP; V_Sweep; V_Ian; medium)
- If Our Giant has crossed the river in column c: Mini P.E.K.K.A in column c two rows behind him (col 3, row 19 when the Giant is at row 17); she then rushes past to kill defenders. [tile col 3, row 19 (3 rows below river), mirror col 14] Why: Giant + Mini P.E.K.K.A is the headline low-arena beatdown pair (RoyaleTracker arenas 1,2,3,5) (SYN; PLC; V_Sweep; high)
- If Hand has Mini P.E.K.K.A and the opponent has not yet shown a tank/win condition: Keep her as the single tank killer; answer swarms and small units with Knight, Archers, Arrows, Skeletons instead. Why: Not Satoshi: keep the single tank-killer for the tank; Abdod: she is 'fully screwed by swarms' (V_NS; V_Abdod; V_Innvader; high)

**Never when**
- Enemy has Skeleton Army, Goblins, Barbarians, Elite Barbarians, Witch, Minions in the lane: She hits one unit per 1.6 s; a swarm kills her first. Use Arrows/Valkyrie/Knight/Archers (OCG_MP; PG16; V_Abdod; V_ARCTO; high)
- Enemy Minions or Baby Dragon: She cannot target air at all; Musketeer/Archers/Arrows are the answer (OCG_MP; K; high)
- Sending her alone across when the opponent holds a swarm/Valkyrie/Fireball answer: Cheap card (Skeletons, Goblins) answers her; trade is -3 for us (V_ARCTO; V_BD100; V_Hypo2; medium)
- Placing her right next to the enemy tank at the river: Place her on our side, inside tower range, so the tank walks into her; late placement lets the tank hit the tower first (V_Hypo22; V_Pixen; medium)
- First play of the match: Her value is reactive; nothing to kill yet (K; low)

**Counters**: Giant / Golem / Royal Giant / Hog / Battle Ram / Prince / Knight / Valkyrie (kill the big single target in 3 to 5 hits and keep most of her HP; high); Musketeer / Wizard / Archers (if she reaches) (one-two hits kill them; she must survive the walk; low)

**Countered by**: Skeleton Army, Goblins, Bats, Barbarians, Witch (swarm: she only kills one at a time; high); Minions / Baby Dragon (air: she cannot hit them; high); Skeletons (they have 1-elixir cards) (fully counter her unless she is Zapped/Logged; high)

**Synergy**: Giant [0.95] behind him (high); Valkyrie / Arrows / Zap [0.6] splash or small spell clears swarms that would kill her (OneChilledGamer lists Valkyrie/Baby Dragon splash and Zap) (medium); Musketeer / Archers [0.5] ranged support kills the air she cannot hit (low)

**Elixir trade**: 4 for a 5-elixir Giant, 5-6 for a Golem/Royal Giant: positive and she usually survives. 4 for a 3-elixir Skeleton Army or 2-elixir Goblins: negative. Her damage is lost in a swarm. (OCG_MP; K; medium)

**Tower / king**: Pulling a Mini P.E.K.K.A (she targets the nearest troop/building) with a 1-elixir decoy in the middle (col 8/9, row 20) makes both princess towers shoot her; she hits a tower for ~411 per swing if unopposed. (V_Pixen; V_BD13; OCG_MP; medium)

**Beginner mistakes**: (1) Using her on the first Barbarians/Goblins that appear. (2) Dropping her adjacent to the enemy tank so it hits first. (3) Putting her on the enemy lane with no Giant to tank (she dies to a Skeleton drop). (4) Forgetting she cannot hit Minions.

**Versus arena 1-3 opponents** (W wins / E even or needs support / L loses / X cannot interact; h/m/l confidence)

| Opponent | Result | Note |
|---|---|---|
| barbarians | L (m) | four/five bodies surround and kill her; use Valkyrie/Arrows/Knight+tower |
| elite barbarians | L (l) | two fast heavy hitters beat her 1v2; Knight in the middle + tower instead |
| goblins | L (m) | one target at a time vs three fast bodies |
| skeleton army | L (h) | full counter to her |
| minions | X (h) | cannot hit air; Musketeer/Archers/Arrows |
| knight | W (m) | kills it in ~3 hits, ends with most HP; add tower |
| archers | E (l) | wins only if she reaches them; they kite to the tower |
| giant | W (h) | the named answer, 4 elixir kills a 5-elixir tank |
| bomber | E (l) | one hit kills it but splash hurts; fast speed closes quickly |
| cannon | E (l) | walks into it and it hits her; pick Knight/Cage tank instead |
| tombstone | E (l) | kills it; skeleton spawn pops on her; poor value |
| baby dragon | X (h) | air, she cannot hit it |
| valkyrie | W (l) | three hits kill her; she ends below half HP |
| mini pekka | E (m) | mirror; whoever attacks first wins; use a 1-elixir decoy and tower |
| musketeer | W (l) | if she reaches her; decoy first to bait the shots |
| wizard | W (l) | reaches and one-two hits; keep away from Fireball cover |
| hog rider | W (m) | must land quickly to get two hits |
| prince | W (l) | kills Prince in ~3 hits with the tower; his charge hits first, keep her in the middle |
| witch | L (l) | skeletons swarm her; kill the Witch with ranged or a spell instead |

## Musketeer (4 elixir) - owned
Role: ranged support / main damage dealer / anti-air. Targets: air and ground, single target. Level on account: 4.
Stats: speed=medium (60), hit_speed_s=1.0, range_tiles=6.0, hp_L4=374, dmg_L4=113 (API).

The deck's main DPS and its anti-air. Fragile (374 HP at L4): she fights from behind, so her value is entirely in placement and in not being the first card forward.

**Use when**
- If Our Giant has crossed the river in column c (or is at the bridge): Musketeer 2 to 3 rows behind him in column c (col 3, row 19), placed 2 to 3 s after the Giant. [tile col 3, row 19 (3 rows below river), mirror col 14] Why: Range 6 lets her shoot defenders over the Giant; Giant+Musketeer is the main synergy of the deck (SYN; V_BDWC; TC_GIANT; V_Sweep; high)
- If Enemy push (air or ground) crossing to our side; used as a reactive defender: Musketeer low next to our princess tower, on the tower's inner side or just behind it (col 3 or 4, row 25 to 27; mirror 14/13) so the tower shoots with her. [tile col 4, row 26 (10 rows below river), mirror col 13] Why: A Musketeer played high is hit before she fights; she is a reactive defender next to the tower (V_Innvader; V_Abdod; PLC; medium)
- If Enemy Minions, Baby Dragon, Balloon (any air unit) approaching: Musketeer near the tower (col 3/4, rows 24 to 27) so the tower helps; air units cannot be answered by Giant/Mini P.E.K.K.A/Knight. [tile col 4, row 25 (9 rows below river), mirror col 13] Why: She and Archers are our only reliable anti-air besides Minions/Arrows (V_Hypo22; V_BDWC; SKD; medium)
- If A friendly Knight/Mini P.E.K.K.A/Giant survived near the bridge and opponent estimate <= 4: Musketeer directly behind the survivor. [tile: survivor column, 2 rows behind] Why: Surviving defender plus support is the standard counter-push (V_NS; V_Ian; medium)
- If A lone enemy Musketeer/Archers at the bridge, our tower healthy: Do not answer; use the elixir for the opposite lane. Why: Ian77: an opponent Musketeer at the bridge is a free spell target, not an emergency (V_Ian; V_NS; medium)

**Never when**
- Placing her ahead of the tank or at the river as a lone attacker: She dies to any melee/air that reaches her; 4 elixir for ~110 damage per second then nothing (V_Innvader; K; high)
- Skeleton Army, Goblins, Barbarians, Minions at her: Skeletons hard-counter her (+3 elixir); use Arrows/Valkyrie/Knight and tower (V_ARCTO; PG16; SKD; high)
- Against a Valkyrie/Knight already at ~30 % health: Take the tower damage; a late card is wasted (V_Innvader; medium)
- Within 2.5 tiles of Archers/Spear Goblins (Fireball radius 2.5) when they have shown Fireball/Arrows: One spell kills both; stagger >= 5 tiles apart (PLC; V_Pixen; medium)
- Behind a Giant at the same moment he is placed: She is faster than the Giant and overtakes; place 2 to 3 s later (API; V_BD13; low)

**Counters**: Minions, Baby Dragon, Balloon, Bats (air DPS from range, with tower; medium); Giant support (Archers, Wizard, Bomber), Hog Rider with tower (outranges Wizard (5.5) and Bomber (4.5); kills Hog with tower if it is delayed; low)

**Countered by**: Skeleton Army, Goblins, Barbarians (swarm reaches her; high); Fireball / Valkyrie / Prince / Hog charge (burst or melee reach; medium); Minions (3 of them) (she loses 1v3 without tower help; low)

**Synergy**: Giant [0.9] behind him (high); Knight / Valkyrie / Spear Goblins [0.6] melee shield in front; Valkyrie protects her from swarms (the Hog/Musketeer/Valkyrie trifecta) (medium); Arrows [0.5] Arrows clear the swarm that threatens her (medium)

**Elixir trade**: 4 vs 3-elixir air (Minions) is -1 to even; vs Skeleton Army she loses 4 for 3; behind a Giant she gives the most damage per elixir of any card here. (K; low)

**Tower / king**: Range 6 reaches over the river from tile row 20 into the enemy bridge zone but not their tower; low next to our tower she and the tower focus the same target. (API; K; low)

**Beginner mistakes**: (1) Playing her at the bridge in front of everything. (2) Placing her within one Fireball of Archers. (3) Using her against a swarm without Arrows backup. (4) Playing her at the same instant as the Giant.

**Versus arena 1-3 opponents** (W wins / E even or needs support / L loses / X cannot interact; h/m/l confidence)

| Opponent | Result | Note |
|---|---|---|
| barbarians | L (m) | they reach her fast; Knight/Valkyrie first, she shoots from behind |
| elite barbarians | L (l) | fast; she gets 2 to 3 shots only; decoy Knight in the middle |
| goblins | L (m) | fast melee swarm; Arrows or Knight |
| skeleton army | L (h) | hard counter; Arrows |
| minions | E (m) | loses alone, wins with tower; kill them with Archers+tower too |
| knight | E (l) | decoy it with a cheap troop in the middle, then shoot |
| archers | E (l) | outranges them by 1 tile; target them before they spread |
| giant | W (l) | she shoots the supports; he ignores her; Mini P.E.K.K.A kills him |
| bomber | W (m) | range 6 vs 4.5, kills it before it throws |
| cannon | X (l) | not her job; Giant/Cage/Knight absorb it, ignore it |
| tombstone | E (l) | she shoots it from behind the tank; low value |
| baby dragon | E (m) | she and tower kill it; splash hits clumped troops |
| valkyrie | E (m) | Valkyrie reaches her quickly; Minions/Skeletons-class distraction first |
| mini pekka | E (m) | kite with a 1-elixir decoy, shoot while it chases |
| musketeer | E (m) | mirror; whoever shoots first/has tower support |
| wizard | W (l) | outranges (6 vs 5.5), kills it with tower, avoid Fireball cover |
| hog rider | E (l) | can kill it only with tower and a delay (building); do not rely on her |
| prince | E (l) | decoy then shoot; Prince reaches her quickly |
| witch | E (l) | outranges (6 vs 5.5); kill Witch before skeletons accumulate |

## Archers (3 elixir) - owned
Role: ranged support / anti-air / split defence. Targets: air and ground. Level on account: 5.
Stats: speed=medium (60), hit_speed_s=0.9, range_tiles=5.0, units=2, hp_L5_each=173, dmg_L5_each=61 (API).

Two 5-range bodies for 3: good with the tower against air (Minions, Baby Dragon) and lone ground attackers; very weak to Arrows/Fireball/Valkyrie/Skeleton Army if clumped. Split them.

**Use when**
- If Defending vs a push or placing as a quiet threat, no Arrows/Log seen recently: Archers split: one at (col 2/3, row 25) and one at (col 6, row 25), or back-middle; never both on one tile. [tile col 3, row 25 (9 rows below river), mirror col 14] Why: BrainDead (2024 and 2025): split Archers so one Arrows/Log cannot kill both; forces answers in two lanes (V_BD13; V_BD100; high)
- If Enemy Minions or Baby Dragon on our side: Archers next to our tower so the tower and Archers focus the air unit. [tile col 4, row 25 (9 rows below river), mirror col 13] Why: Minions are 'air archers' with the same counters; Archers + tower is the cheap answer (V_Abdod; SKD; medium)
- If Giant already at/over the river and elixir is the limit (Musketeer not in hand): Archers 2 rows behind the Giant. [tile col 3, row 19 (3 rows below river), mirror col 14] Why: Cheaper ranged support; target the defenders from over the tank (V_BDWC; K; low)
- If Enemy melee single-target (Knight, Mini P.E.K.K.A, Prince) heading to the tower: First a 1-elixir decoy in the middle, then Archers behind the tower. [tile col 3, row 25 (9 rows below river), mirror col 14] Why: Archers do the damage while the melee unit chases the decoy (V_Pixen; V_Miyagi; medium)
- If Opponent drained (estimate <= 3) and no spell seen: Archers at the bridge opposite lane as cheap pressure, split if possible. [tile col 14, row 18 (2 rows below river), mirror col 3] Why: Cheap pressure forces a split without dumping elixir (V_NS; V_Vlakx; medium)

**Never when**
- Opponent has shown Arrows/Fireball and Archers would be placed within 3.5 tiles of another troop: One Arrows kills both (Arrows 3.5 tile radius) (PLC; V_BD13; high)
- Enemy Valkyrie, Knight or Prince reaches them with no distraction: Valkyrie splash kills both; melee reach (SKD; K; medium)
- Placing them at the river as the only unit: Easy prey for any unit; 3 elixir for little (V_Innvader; medium)
- Skeleton Army/Goblins arriving: Use Arrows/Valkyrie/Knight; Archers die (PG16; V_ARCTO; high)

**Counters**: Minions, Baby Dragon, Balloon (with tower) (5-range air hits; medium); Goblins at range (kite with decoy; low)

**Countered by**: Arrows / Fireball (both bodies die; high); Valkyrie / Knight / Prince / Skeleton Army / Barbarians (reach; medium)

**Synergy**: Knight / Valkyrie [0.6] melee shield, Archers behind the tower (low); Giant [0.5] cheaper ranged support behind him (low); Skeletons / Spear Goblins [0.5] decoy plus ranged DPS (low)

**Elixir trade**: 3 for 3 Minions (even, tower makes it positive); 3 for Balloon (positive); lose 3 for 3 to Arrows if clumped. (K; low)

**Tower / king**: Range 5 from the tower area reaches over about 5 tiles; staying beside the princess tower puts them in the tower's cover. (API; K; low)

**Beginner mistakes**: (1) Both Archers on the same tile. (2) Playing them against Valkyrie without a decoy. (3) Putting them ahead of the Giant.

**Versus arena 1-3 opponents** (W wins / E even or needs support / L loses / X cannot interact; h/m/l confidence)

| Opponent | Result | Note |
|---|---|---|
| barbarians | L (l) | reach fast; Knight/Valkyrie first |
| elite barbarians | L (l) | too fast; do not use |
| goblins | E (l) | decoy first then they shoot; Arrows better |
| skeleton army | L (m) | swarm kills both |
| minions | E (m) | with tower wins; alone loses |
| knight | E (l) | need decoy; tower helps |
| archers | E (l) | mirror; place first with tower in range |
| giant | W (l) | shoot the supports; do not target him |
| bomber | W (l) | outrange 5 vs 4.5 |
| cannon | L (l) | Cannon (range 5.5) outranges them; avoid |
| tombstone | E (l) | poor use; ignore |
| baby dragon | E (l) | with tower; air splash hits both Archers |
| valkyrie | L (m) | splash kills both |
| mini pekka | E (m) | decoy then Archers |
| musketeer | L (l) | she outranges (6 vs 5) and out-DPSes |
| wizard | L (l) | splash kills both |
| hog rider | E (l) | only with a delay and tower |
| prince | E (l) | decoy then Archers |
| witch | L (l) | splash and skeletons |

## Spear Goblins (2 elixir) - owned
Role: cheap ranged cycle / decoy / opposite-lane pressure. Targets: air and ground. Level on account: 4.
Stats: speed=very fast (120), hit_speed_s=1.7, range_tiles=5.5, units=3, hp_L4_each=69, dmg_L4_each=42 (API).

Three fragile ranged bodies for 2. Their job is to cycle, to be the cheap second card right behind the Giant, and to chip or distract. They die to any splash, Arrows, Zap.

**Use when**
- If Opponent just spent 4+ in one lane (estimate <= 4): Spear Goblins at the bridge in the OPPOSITE lane (col 14 or 3, row 17 to 18) to force a response without dumping elixir. [tile col 14, row 18 (2 rows below river), mirror col 3] Why: Pressure is not spending everything; one cheap card in the other lane forces a split (V_NS; V_Miyagi; V_Vlakx; high)
- If Giant placed at the bridge, elixir limited: Spear Goblins directly behind the Giant in the same column (col 3, row 18). [tile col 3, row 18 (2 rows below river), mirror col 14] Why: A cheap faster card right behind the tank; one tile sideways and it passes the tank (V_BD13; V_BD100; medium)
- If Enemy tower alone, no defenders: Spear Goblins 'bypass' near the bridge off to the side so the second goblin gets a second hit. [tile col 2, row 17 (1 rows below river), mirror col 15] Why: BrainDead: bypass placement for extra tower hits (V_BD100; low)
- If Enemy unit at <= 20 % health at/near the tower: Spear Goblins from behind the tower to finish it. [tile col 3, row 26 (10 rows below river), mirror col 14] Why: Range 5.5 reaches from our half (K; low)
- If Own elixir at 10, nothing on board, nothing to react to: Cheapest play to cycle (Spear Goblins or Skeletons). Why: Never sit at 10; cycle a cheap card (Not Satoshi) unless waiting for info in the first 30 s (V_NS; V_BD100; medium)

**Never when**
- Enemy Valkyrie, Wizard, Bomber, Baby Dragon, Skeleton Army, Witch, or Arrows/Zap/Fireball seen: Three 69-HP bodies die at once (K; V_Abdod; high)
- Enemy Giant with a tower hit expected: They can chip the Giant but the Mini P.E.K.K.A is the answer (V_Abdod; medium)
- Enemy Goblins / Miner on the outer tile: Spear Goblins are one-shot by melee; Goblins fully counter them (V_Hypo22; low)

**Counters**: Minions / Balloon (with tower) (cheap air chip; low)

**Countered by**: Arrows, Zap, Fireball, Valkyrie, Bomber, Wizard, Skeleton Army, Goblins (area or melee reach; high)

**Synergy**: Giant [0.5] second card behind tank (medium); Skeletons [0.5] ARCTO: let one spear hit the tower then drop Skeletons on top (that is the enemy's use; ours reversed) (low)

**Elixir trade**: 2 for 3 bodies is cheap enough to bait a spell (a 2-elixir spell for a 2-elixir card is even; Fireball/Arrows on them is a win for us). (K; low)

**Tower / king**: Spear Goblins at the bridge can draw tower fire away from a Giant for a moment (tower retargets nearest troop first). (K; low)

**Beginner mistakes**: (1) Clumping them with Musketeer/Archers. (2) Using them as the only answer to a Giant/Hog. (3) Dropping them on top of Skeletons-wielding opponents.

**Versus arena 1-3 opponents** (W wins / E even or needs support / L loses / X cannot interact; h/m/l confidence)

| Opponent | Result | Note |
|---|---|---|
| barbarians | L (l) | reach and kill all three |
| elite barbarians | L (l) | same |
| goblins | L (m) | fast melee kills them |
| skeleton army | L (l) | swarm kills them |
| minions | E (l) | 3 vs 3, air hits back; add tower |
| knight | E (l) | kite with tower; one-two volleys then they die |
| archers | E (l) | equal trade; place first |
| giant | E (l) | chip only; he ignores them, 2-elixir chip for free |
| bomber | L (m) | splash kills three |
| cannon | L (l) | equal range 5.5, Cannon shoots first |
| tombstone | E (l) | useful cheap damage on a building |
| baby dragon | L (l) | splash |
| valkyrie | L (m) | splash |
| mini pekka | E (m) | decoy: she kills them but towers shoot her |
| musketeer | L (l) | she outranges and out-DPSes |
| wizard | L (l) | splash |
| hog rider | E (l) | chip while Hog hits tower; poor answer |
| prince | E (l) | decoy plus tower |
| witch | L (l) | splash |

## Goblin Cage (4 elixir) - owned
Role: building: tank puller / defender that counter-pushes. Targets: does not attack; releases a Goblin Brawler when destroyed or expired (lifetime about 20 s in the 2023 dataset). Level on account: 5.
Stats: hp_L5=423, lifetime_s=20, death_spawn=Goblin Brawler (API).

Pulls building-targeters (Giant, Hog, Ram) off the tower for free tower DPS, then the Brawler comes out and can counter-push. Spawner buildings go IN the Hog's path; a pure pull goes in the centre. Useless against swarms and ranged tanks.

**Use when**
- If Enemy Hog Rider (or Ram) reaches the river in lane L, Cage in hand: Cage directly in the Hog's path / in line with the princess tower, 4 rows below the river (col 3, row 20 on the left; mirror col 14), placed as the Hog reaches the river. [tile col 3, row 20 (4 rows below river), mirror col 14] Why: Hypo and BrainDead (two independent sources): a centre Cage lets the Hog outrun the Brawler and hit the tower; in line the Brawler gets hits (V_Hypo22; V_BD100; PLC; medium)
- If Enemy Giant walks toward our tower and no Mini P.E.K.K.A in hand: Cage at 4-3 (col 7, row 20 left; col 10 right) so the Giant walks through both towers' range while shooting the Cage. [tile col 7, row 20 (4 rows below river), mirror col 10] Why: Five web sources agree on 4-3 for building-targeters; only a building pulls a Giant (troops cannot) (PLC; V_Hypo22; medium)
- If Brawler survives, opponent estimate <= 4, own elixir >= 6: Add Musketeer/Knight behind the Brawler and push the lane. [tile: Brawler column] Why: Abdod: the Goblin Cage is the one building that counter-pushes in a beatdown deck (V_Abdod; K; medium)
- If Enemy Mega Knight (arena 5+): Cage in the lane OPPOSITE the Mega Knight, 2 rows from the river (col 12, row 18). [tile col 12, row 18 (2 rows below river), mirror col 5] Why: Sleepy: placed high and in the other lane the MK does not jump on the Brawler then the tower (V_Sleepy; low)

**Never when**
- Enemy Hog, Cage placed in the centre (col 8/9): The Hog outruns the Brawler and hits the tower (V_BD100; V_Hypo22; PLC; high)
- Enemy Royal Giant, Executioner, Wizard-as-win: Ranged units shoot the tower from range; no pull possible (V_Pixen; V_Hypo2; medium)
- Enemy Skeleton Army, Goblins, Barbarians, Minions: A building does nothing against troop-targeters; Brawler dies (K; V_Abdod; high)
- Enemy Minions, Baby Dragon: Air hits the building; no value (K; medium)
- Enemy tank has a support troop standing between it and the Cage: A pull works only if the target is within ~2 tiles of the building (PLC; low)

**Counters**: Hog Rider / Giant / Ram / Golem / Balloon (building-targeters walk into it; high)

**Countered by**: Skeleton Army/ranged splash/Fireball on the Brawler (kill the Brawler; low); Royal Giant, ranged tanks (ignore it; medium)

**Synergy**: Musketeer / Arrows [0.5] the Brawler plus a ranged card kill the pulled tank (low); Mini P.E.K.K.A (kept for tanks) [0.6] Cage handles Hog so Mini P.E.K.K.A is free for the Giant (low)

**Elixir trade**: 4 for a 4-elixir Hog is even on elixir but the Hog deals ~0 damage and the tower deals damage; usually positive. Defending a Giant with a Cage is -1 but the tower takes zero. (K; low)

**Tower / king**: Placing it 4 rows below the river makes the pulled unit walk inside both princess towers' reach. (PLC; medium)

**Beginner mistakes**: (1) Centre Cage versus Hog. (2) Cage against Royal Giant. (3) Cage against swarms.

**Versus arena 1-3 opponents** (W wins / E even or needs support / L loses / X cannot interact; h/m/l confidence)

| Opponent | Result | Note |
|---|---|---|
| barbarians | L (m) | they just kill it; the Brawler dies to the group |
| elite barbarians | L (l) | they kill it quickly |
| goblins | L (l) | they kill it; no counter-damage |
| skeleton army | L (m) | they kill it for 3 elixir |
| minions | L (m) | air attack the building |
| knight | L (l) | kills it slowly; low value |
| archers | L (l) | they hit the building |
| giant | W (h) | pull at 4-3; he locks on the Cage |
| bomber | L (l) | splash on the building |
| cannon | X (l) | a building cannot fight a building |
| tombstone | X (l) | no interaction |
| baby dragon | L (l) | hits the building |
| valkyrie | L (l) | she hits the building freely; it does not counter her |
| mini pekka | L (l) | kills it fast; Brawler dies |
| musketeer | L (l) | shoots it from range |
| wizard | L (l) | splash |
| hog rider | W (h) | in the Hog's path, 4 rows from the river |
| prince | L (l) | charges into it; weak |
| witch | L (l) | kills it from range |

## Skeletons (1 elixir) - owned
Role: 1-elixir decoy / cycle / swarm. Targets: ground only (cannot hit air). Level on account: 1.
Stats: speed=fast (90), hit_speed_s=1.0, range_tiles=0.5, units=3, hp_L1_each=32, dmg_L1_each=32 (API).

Three skeletons for 1 elixir at level 1: a decoy that pulls single-target melee units (Mini P.E.K.K.A, Prince, Knight) into the centre between both towers. Dies to any spell/splash. Miyagi: 3 skeletons out-DPS a Musketeer if the opponent has no small spell.

**Use when**
- If Enemy lone Mini P.E.K.K.A (or Prince) crosses, no Zap/Log/Arrows seen in the last 4 plays: Skeletons in the middle between the princess towers, 4 rows from the river (col 8 left / col 9 right, row 20). [tile col 8, row 20 (4 rows below river), mirror col 9] Why: Pixen: do not decoy in front of it; middle so both towers shoot. ARCTO/BrainDead/Hypo: Skeletons fully counter Mini P.E.K.K.A when no spell (V_Pixen; V_ARCTO; V_BD100; V_Hypo2; high)
- If Enemy Musketeer, Wizard, Archers, Spear Goblins at the bridge/our side: Skeletons on top of the shooter once it has fired (let one Spear hit first). [tile: on the target's tile] Why: ARCTO: hard-counter Musketeer (+3 elixir), Wizard (+4 when perfectly placed) (V_ARCTO; medium)
- If First play, or cycling at 10: Skeletons first card in the match (1 elixir) to see their answer. [tile col 8, row 20 (4 rows below river), mirror col 9] Why: 1-elixir safe opener (V_Miyagi; V_NS; medium)
- If Enemy Mini P.E.K.K.A/Mega Knight/Prince heading to a tower and they hold the spell: Skeletons split 2+1 or squeezed against the river on the far side so the target walks a longer path. [tile col 7, row 19 (3 rows below river), mirror col 10] Why: Miyagi: make the target walk the longest path under both towers (V_Miyagi; medium)
- If Enemy slow-hitting units (Prince, Mini P.E.K.K.A, Mega Minion class): Skeletons without needing exact placement. [tile col 8, row 20 (4 rows below river), mirror col 9] Why: ARCTO: slow hitters are countered with no placement skill (V_ARCTO; medium)

**Never when**
- Opponent used Zap/Log/Arrows/Fireball in the last 3 plays or it is likely back in cycle (4 others played): A 1-elixir card dies to their 2-3-elixir spell for nothing, but it is just -1 or -2 (V_Ian; V_BD100; V_ARCTO; medium)
- Enemy Valkyrie, Wizard, Bomber, Witch, Baby Dragon: Splash kills all three; skeletons are better against single-target (V_Miyagi; high)
- Enemy Minions, Baby Dragon: Cannot hit air (may still decoy a Baby Dragon per ARCTO, low) (K; V_ARCTO; medium)
- Placing on top of the attacking Mini P.E.K.K.A: Place in the middle; the Mini P.E.K.K.A reaches the tower otherwise (V_Pixen; high)

**Counters**: Mini P.E.K.K.A, Prince, Musketeer, Wizard, Spear Goblins, Archers, Knight (with tower) (decoy / swarm DPS; medium); Hog Rider / Giant (no pull; they ignore troops; high)

**Countered by**: Zap, Arrows, Fireball, Valkyrie, Bomber, Wizard, Witch, Baby Dragon (splash; high)

**Synergy**: Musketeer / Archers [0.5] decoy then ranged DPS (low); Cycle (Spear Goblins, Arrows) [0.4] cheap cycle back to Giant (medium)

**Elixir trade**: 1 for 4 (Mini P.E.K.K.A) = +3 elixir; 1 for Musketeer (+3); 1 vs a Zap (2) = -1. At level 1 the skeletons have only 32 HP each, so any splash or level-4 enemy kills them faster than the table assumes. (V_ARCTO; API; medium)

**Tower / king**: In the middle (col 8/9) both princess towers shoot the pulled unit. (V_Pixen; medium)

**Beginner mistakes**: (1) On top of the attacker. (2) Against a deck that just showed Zap. (3) In front of a Valkyrie.

**Versus arena 1-3 opponents** (W wins / E even or needs support / L loses / X cannot interact; h/m/l confidence)

| Opponent | Result | Note |
|---|---|---|
| barbarians | L (l) | they split and kill skeletons; avoid |
| elite barbarians | L (l) | two hits kill; low-value |
| goblins | E (l) | melee on melee; Arrows better |
| skeleton army | L (l) | outnumbered; Arrows |
| minions | X (h) | cannot hit air |
| knight | E (l) | tower plus decoy; 1 for 3 is fine |
| archers | W (m) | surround; swarm reaches them |
| giant | X (h) | ignores troops |
| bomber | L (l) | splash |
| cannon | X (l) | the Cannon shoots them; do not |
| tombstone | X (l) | no |
| baby dragon | X (l) | cannot hit; may decoy |
| valkyrie | L (h) | splash kills all |
| mini pekka | W (h) | full counter if no spell |
| musketeer | W (m) | hard counter +3 |
| wizard | W (m) | +4 if perfectly placed but splash risk |
| hog rider | X (h) | ignores troops |
| prince | W (m) | needs three hits at once to kill the decoys; keep in the middle |
| witch | L (l) | splash |

## Arrows (3 elixir) - owned
Role: small spell: swarm eraser. Targets: air and ground, area (radius 3.5 tiles since Mar 2025; 4.0 before), 70 % less tower damage. Level on account: 1.
Stats: radius_tiles_current=3.5, radius_source=PLC S10 (Supercell Mar 2025 changes, via summary), dmg_L1=48, crown_tower_damage_percent=-70, note=2023 dataset gives 48 per hit at level 1; whether the card does two waves is not verified here (API).

Best answer to small swarms (Skeleton Army, Goblins, Spear Goblins, Minion Horde) and to a clump around a Musketeer. At level 1 it kills only the weakest things (Skeletons, Spear Goblins); do not assume it clears level-4 Goblins or Minions.

**Use when**
- If Skeleton Army/Goblins/Spear Goblins/Minions clustered (>= 3 units within 3 tiles) and approaching a tower or our ranged unit: Cast at the centroid of the cluster immediately (do not wait for them to reach the tower). [tile: centroid of the cluster, led slightly ahead of movement] Why: Abdod: best answer to skeletons because it is fast; BrainDead: Arrows on a swarm come promptly (V_Abdod; V_BDWC; V_BD13; high)
- If Our Giant push has Musketeer/Mini P.E.K.K.A behind and the opponent drops Skeleton Army/Goblins on it: Arrows at once on the swarm; hold the card while the Giant pushes. [tile: swarm centroid] Why: BrainDead: if Skeleton Army or Goblin Gang lands on the Giant, Zap/Log/Arrows must be ready (V_BDWC; TC_BEAT; medium)
- If Enemy princess tower <= 8 % health and the spell is the only card available: Arrows on the tower as the finisher. [tile: enemy tower] Why: A spell can be the win condition on a low tower (24 PROVEN Rules #21); tower damage is reduced 70 %, so only at very low HP (V_NS; API; medium)
- If Three or more Minions/Bats attacking our tower: Arrows after they commit (stationary while attacking). [tile: cluster] Why: Positive trade vs Minion Horde (BrainDead); vs 3 Minions at level 4 (119 HP) level-1 Arrows may not kill, so only if Archers/Musketeer already hit them (V_BD100; API; low)

**Never when**
- A single troop or a Giant/Knight/Mini P.E.K.K.A: Waste; 3 elixir (GPM; K; high)
- To chip a tower early or to activate the enemy king tower: Tower damage -70 %; waking the king tower makes defence harder (GPM; API; high)
- Casting at nothing (Vlakx: half of arena 1-3 opponents throw Arrows at nothing): Pure elixir leak (V_Vlakx; high)
- Assuming a clean kill vs level-4 Goblins, Minions or Archers at our level-1 Arrows: 48 damage per hit vs 105 HP (Goblin L4), 119 (Minion L4), 158 (Archer L4): the dataset says no kill (API; low)

**Counters**: Skeleton Army, Skeletons, Spear Goblins, Goblins (weak levels), Bats, Minion Horde (area kill; high)

**Countered by**: n/a (spell). Played badly = wasted vs units that spread out or sit beyond 3.5 tiles (-; low)

**Synergy**: Giant / Musketeer [0.6] protects the push from swarms (medium); Knight / Valkyrie [0.4] spell plus tank cleans the lane (low)

**Elixir trade**: 3 elixir for a 3-elixir Skeleton Army = even; against Goblins (2) it is -1 but protects the push; vs Skeletons (1) it is -2. Positive only if it also saves tower HP or kills >= 4 bodies. (K; low)

**Tower / king**: Do not cast on the enemy king tower: it activates it. (GPM; medium)

**Beginner mistakes**: (1) Casting too late (swarm already on the tower). (2) Casting at a single Knight. (3) Chipping a tower early.

**Versus arena 1-3 opponents** (W wins / E even or needs support / L loses / X cannot interact; h/m/l confidence)

| Opponent | Result | Note |
|---|---|---|
| barbarians | L (l) | damage too low; ignore |
| elite barbarians | L (l) | damage too low |
| goblins | E (l) | level-dependent; check kill with the API numbers |
| skeleton army | W (h) | kills them if the level allows; best use |
| minions | E (l) | only a Minion Horde at similar level; level-4 Minions 119 HP survive L1 Arrows |
| knight | L (l) | no |
| archers | L (l) | 158 HP, no kill |
| giant | L (l) | no |
| bomber | E (l) | 172 HP; no kill |
| cannon | L (l) | no |
| tombstone | L (l) | no |
| baby dragon | L (l) | no |
| valkyrie | L (l) | no |
| mini pekka | L (l) | no |
| musketeer | L (l) | no |
| wizard | L (l) | no |
| hog rider | L (l) | no |
| prince | L (l) | no |
| witch | E (l) | only clears her skeletons |

## Knight (3 elixir) - owned
Role: mini tank / melee decoy / cheap defence. Targets: ground only. Level on account: 4.
Stats: speed=medium (60), hit_speed_s=1.2, range_tiles=1.2, hp_L4=917, dmg_L4=105 (API).

Dependable 3-elixir body. In the middle between the princess towers it pulls Mini P.E.K.K.A, Prince, Mega Knight, Elite Barbarians so both towers shoot them. Not a swarm answer.

**Use when**
- If Enemy single-target melee (Mini P.E.K.K.A, Prince, P.E.K.K.A, Mega Knight, Elite Barbarians' lead) heading to a tower: Knight in the middle (col 8 left lane / col 9 right lane, row 20). [tile col 8, row 20 (4 rows below river), mirror col 9] Why: Pixen, Sleepy, Not Satoshi, Abdod agree: a mini tank in the middle makes both towers hit; Not Satoshi: Knight pulls P.E.K.K.A/MK/E-Barbs (V_Pixen; V_Sleepy; V_NSover; V_Abdod; high)
- If A lone Goblin/Barbarian/Musketeer-class melee threat on our side and tower has HP: Knight low near the tower (col 3 or 4, row 23 to 25). [tile col 3, row 23 (7 rows below river), mirror col 14] Why: Cheapest sufficient answer, tower finishes (V_NS; V_Vlakx; medium)
- If Knight survived with > 50 % HP near the bridge, opponent estimate <= 4: Musketeer/Mini P.E.K.K.A behind it, Giant behind both only at 8+ elixir. [tile: survivor column] Why: Surviving defender plus support is a cheap push (V_NS; V_Sweep; medium)
- If First seconds of the match: Knight as a probing opener only after a first-card read; do not open with the Giant. [tile col 8, row 20 (4 rows below river), mirror col 9] Why: First minute is for information (V_Sweep; V_Innvader; low)
- If Enemy Cannon/Tombstone/Mortar on their side, our Giant needs to be protected: Knight forward in the lane as the first target. [tile: lane] Why: Vlakx: a Giant or Knight absorbs the building while pressure goes elsewhere (V_Vlakx; low)

**Never when**
- Skeleton Army, Goblins, Barbarians (4-5), Elite Barbarians x2 as a lone answer: Single-target; loses to numbers (K; V_Abdod; high)
- Minions, Baby Dragon: Cannot hit air (API; high)
- Right on top of the attacker at the river: Use the middle; tower coverage matters (V_Pixen; medium)
- Hog crossing and no Cage/tower help: Hog ignores the Knight; Mini P.E.K.K.A/Cage are the answers (V_Hypo22; medium)

**Counters**: Goblins, Prince (with tower), Hog (with tower, slowly), Valkyrie (with tower) (melee tank; low)

**Countered by**: Mini P.E.K.K.A, Skeleton Army, Barbarians, Elite Barbarians, Minions (burst / swarm / air; medium)

**Synergy**: Musketeer / Archers [0.6] melee shield in front (low); Giant [0.5] second tank to bait the first hit (low)

**Elixir trade**: 3 vs Prince (5) / Mini P.E.K.K.A (4) with tower support is usually +1 to +2; vs swarms -1. (K; low)

**Tower / king**: Middle placement makes both princess towers shoot the pulled unit. (V_Pixen; medium)

**Beginner mistakes**: (1) Placing it far forward alone. (2) Using it against a swarm. (3) Using it against air.

**Versus arena 1-3 opponents** (W wins / E even or needs support / L loses / X cannot interact; h/m/l confidence)

| Opponent | Result | Note |
|---|---|---|
| barbarians | L (m) | four/five bodies outdamage it; Valkyrie/Arrows instead |
| elite barbarians | L (m) | loses 1v2; only as a middle decoy |
| goblins | W (l) | good with tower |
| skeleton army | L (m) | swarm |
| minions | X (h) | cannot hit air |
| knight | E (l) | mirror; tower decides |
| archers | E (l) | reach them after kiting; place from the tower side |
| giant | X (l) | ignores the Knight; Mini P.E.K.K.A kills him |
| bomber | W (l) | bomber is slow and fragile |
| cannon | X (l) | cannon shoots it; other lane |
| tombstone | W (l) | kills tombstone slowly; cheap |
| baby dragon | X (h) | cannot hit air |
| valkyrie | E (l) | she wins 1v1; with tower roughly even |
| mini pekka | E (m) | decoy in the middle; Mini wins the 1v1 |
| musketeer | W (l) | decoy in the middle then reach her |
| wizard | E (l) | reach her; splash hurts |
| hog rider | X (l) | ignores the Knight |
| prince | W (m) | with both towers the Knight is fine |
| witch | L (l) | skeletons plus splash |

## Fireball (4 elixir) - owned
Role: medium spell: value on clumped ranged troops. Targets: air and ground, radius 2.5 tiles, small knockback, 70 % less crown tower damage. Level on account: 3.
Stats: radius_tiles=2.5, radius_source=PLC S11 (2016, not re-confirmed), dmg_L3=325, dmg_L4=357, crown_tower_damage_percent=-70 (API).

Save for clumps and for fragile ranged units that are in the tower's or our push's way. At level 3 (325 damage) it kills Archers, Minions, Goblins, Bomber, Spear Goblins, Skeletons at enemy level 4 but NOT Musketeer or Wizard (374 HP at L4) or Barbarians (348).

**Use when**
- If Enemy Archers/Spear Goblins/Minions/Goblins/Bomber/Witch+skeletons clustered (>= 2 units within 2.5 tiles) and about to hit a tower or our push: Fireball on the centroid just before they leave the tower-plus-troop radius (a second troop often steps in). [tile: centroid of the cluster] Why: BrainDead x2: do not fire at the first value; wait; TrophyCoach: save for Wizard/Musketeer/Executioner support (V_BD13; V_BD100; TC_BEAT; high)
- If Enemy ranged support behind their tank or defenders stacked in front of our Giant push: Fireball on the defender cluster to let the Giant/Mini P.E.K.K.A through. [tile: defender cluster] Why: Spells used on offence for the support, not for the first troop that appears (V_Sweep; TC_GIANT; medium)
- If Enemy princess tower low (a Fireball L3 does about 98 to a tower at -70 %) in the last seconds or overtime: Fireball on the tower only when it kills. [tile: enemy tower] Why: A spell can be the win condition on a low tower; never chip a healthy tower (V_NS; GPM; API; low)

**Never when**
- A single cheap unit (Knight, Goblin, Skeleton): -3 or more elixir (V_NS; high)
- Target already dying (tower and defender are finishing it): Do not spend a spell on a unit that is already dying (Ian77) (V_Ian; medium)
- First unit of a possible stack arrives: Wait for the second unit to step into the radius (V_BD13; V_BD100; medium)
- On the enemy king tower, or on a full-health princess tower: Wakes the king; -70 % damage is a bad trade (GPM; API; high)
- Assuming it kills an enemy Musketeer/Wizard at similar level: 325 < 374 at L4 per the 2023 dataset; they survive with ~49 HP (unverified for current patch) (API; low)

**Counters**: Archers, Minions, Goblins, Spear Goblins, Bomber, Skeletons, Witch and her skeletons (area kill; medium)

**Countered by**: n/a spell; wasted on spread or fast units (-; low)

**Synergy**: Giant push [0.5] removes defenders (medium); Arrows (small spell) [0.4] bait: bring one card that draws their spell (low)

**Elixir trade**: 4 for Archers (3) or Minions (3) is +/-1; 4 for Wizard/Musketeer + support (>= 8 elixir) is a big win; Fireball-on-tower ~100 damage is not worth 4. (K; API; low)

**Tower / king**: Does not hurt your own troops. Fireball on a tower deals 70 % less. Fireball aimed at (3,9) reaches the enemy princess tower edge and troops in rows 6.5 to 11.5 (earlier agent geometry, assumption). (PLC; API; low)

**Beginner mistakes**: (1) Using it at the first value. (2) Using it on a lone unit. (3) Hitting the king tower.

**Versus arena 1-3 opponents** (W wins / E even or needs support / L loses / X cannot interact; h/m/l confidence)

| Opponent | Result | Note |
|---|---|---|
| barbarians | E (l) | 348 HP at L4 vs 325 damage: survivors; only with tower |
| elite barbarians | L (l) | 696 HP each; no kill |
| goblins | W (m) | kills them |
| skeleton army | W (m) | kills them |
| minions | W (m) | kills three |
| knight | L (l) | no kill |
| archers | W (m) | kills both |
| giant | L (l) | no |
| bomber | W (m) | kills |
| cannon | E (l) | 428 HP; no kill |
| tombstone | E (l) | kills it (325 > 275 at L4) but its skeletons spawn; poor value |
| baby dragon | E (l) | check HP; poor value |
| valkyrie | L (l) | no |
| mini pekka | L (l) | 706 HP; no |
| musketeer | E (l) | 325 vs 374, survives with 49 HP |
| wizard | E (l) | same |
| hog rider | L (l) | no |
| prince | L (l) | no |
| witch | E (l) | damages her and kills skeletons |

## Valkyrie (4 elixir) - listed by the lead as owned; owned_level unknown (not in data/account_levels.json)
Role: mini tank, ground splash (radius about 2 tiles around her). Targets: ground only (cannot hit air). Level on account: None.
Stats: speed=medium (60), hit_speed_s=1.5, range_tiles=1.2, splash_radius_tiles=2.0, hp_L4=990, dmg_L4=138 (API).

The ground swarm answer: Skeleton Army, Goblins, Barbarians, Witch skeletons. Air is her weakness (Minions, Baby Dragon).

**Use when**
- If Enemy ground swarm (Skeleton Army, Goblins, Barbarians) or Witch's skeletons attacking in our lane: Valkyrie on or just beside the centre of the swarm, tower side (col 3/4, row 21 to 23). [tile col 4, row 22 (6 rows below river), mirror col 13] Why: Sources: splash is her strength; Skeleton-style swarms are poor into her (SKD; PG16; K; medium)
- If Giant push needs a swarm answer or a mini tank in front of Musketeer: Valkyrie beside/behind the Giant. [tile col 3, row 18 (2 rows below river), mirror col 14] Why: Hog/Musketeer/Valkyrie trifecta: Valkyrie protects from swarms (SKD; TC_GIANT; medium)
- If She survived at > 50 % HP: Counter-push with Musketeer behind. [tile: survivor column] Why: Surviving defender plus support (V_NS; low)

**Never when**
- Minions, Baby Dragon: Cannot hit air; air kills her from safety (SKD; PG16; high)
- Lone Mini P.E.K.K.A: Mini P.E.K.K.A kills her in ~3 hits (API; low)
- Late card on a swarm already at the tower: Take the damage (V_Innvader; low)

**Counters**: Skeleton Army, Goblins, Barbarians, Witch skeletons, Archers/Musketeer when reached (splash and HP; medium)

**Countered by**: Minions, Baby Dragon, Mini P.E.K.K.A, Inferno, Skeletons kiting (air / burst; medium)

**Synergy**: Musketeer / Hog / Giant [0.7] swarm cover and mini tank (medium)

**Elixir trade**: 4 vs Skeleton Army (3) is slightly negative on elixir but positive on tower HP; vs Barbarians (5) positive. (K; low)

**Tower / king**: Same middle logic as Knight if she must pull; but her splash makes tower-side placement better against swarms. (K; low)

**Beginner mistakes**: (1) Against air. (2) Spreading Archers next to her. (3) Placing her on a lone Mini P.E.K.K.A.

**Versus arena 1-3 opponents** (W wins / E even or needs support / L loses / X cannot interact; h/m/l confidence)

| Opponent | Result | Note |
|---|---|---|
| barbarians | W (m) | splash; good with tower |
| elite barbarians | E (l) | fast; ok with tower |
| goblins | W (m) | splash |
| skeleton army | W (h) | splash |
| minions | X (h) | cannot hit air |
| knight | E (l) | 1v1 she wins; fine with tower |
| archers | W (l) | if reached |
| giant | E (l) | she tanks, he ignores her |
| bomber | W (l) | kills |
| cannon | E (l) | tanks shots; do not |
| tombstone | W (l) | kills skeletons around |
| baby dragon | X (h) | air |
| valkyrie | E (l) | mirror |
| mini pekka | L (m) | loses |
| musketeer | W (l) | reach |
| wizard | E (l) | splash both ways |
| hog rider | E (l) | can kill with tower |
| prince | E (l) | Prince hits her first with charge |
| witch | W (m) | kills skeletons, then Witch |

## Minions (3 elixir) - owned
Role: air DPS: kills tanks over their heads, beats melee that cannot hit air. Targets: air and ground, flying. Level on account: 3.
Stats: speed=fast (90), hit_speed_s=1.0, range_tiles=1.6, units=3, hp_L3_each=108, dmg_L3_each=55 (API).

Three flying 108-HP bodies at level 3. Strong against ground melee that cannot hit air (Giant, Hog, Mini P.E.K.K.A, Knight, Valkyrie, Goblins, Skeleton Army, Barbarians). Dies to Arrows, Archers, Musketeer, Wizard, Baby Dragon.

**Use when**
- If Enemy Mini P.E.K.K.A, Valkyrie, Knight, Prince, Barbarians or Goblins attacking and they have no anti-air shown: Minions behind our tower (col 3/4, row 24 to 26). [tile col 4, row 25 (9 rows below river), mirror col 13] Why: Minions can bring Valkyrie down from safety; Mini P.E.K.K.A cannot hit air (SKD; PG16; K; medium)
- If Enemy Giant/Hog heading to the tower: Minions in front of the tower so they reach the tank before the tower is hit. [tile col 3, row 21 (5 rows below river), mirror col 14] Why: They deal damage to a tank that ignores them (K; low)
- If Opponent drained, no Arrows/Zap/Archers seen: Minions at the bridge opposite lane. [tile col 14, row 18 (2 rows below river), mirror col 3] Why: Fast flyers; cheap pressure (V_NS; low)

**Never when**
- Opponent has Archers, Musketeer, Wizard, Baby Dragon or Spear Goblins on the board: They kill Minions (SKD; V_Abdod; high)
- Arrows/Zap/Fireball recently seen (4 plays): One spell kills all three (V_Abdod; K; high)
- Goblin Barrel/Skeleton Barrel: 'Never use air cards on a barrel' per Hypo (for ground swarm tanking) (V_Hypo22; medium)

**Counters**: Giant, Hog, Mini P.E.K.K.A, Knight, Valkyrie, Barbarians, Goblins, Skeleton Army, Cannon, Bomber (air DPS they cannot return; medium)

**Countered by**: Arrows, Zap, Fireball, Archers, Musketeer, Wizard, Baby Dragon, Spear Goblins (anti-air / area; high)

**Synergy**: Giant [0.4] air DPS behind (BenTimm Minion Giant deck title only) (low)

**Elixir trade**: 3 vs Mini P.E.K.K.A (4) = +1 and she cannot hit back; 3 vs Valkyrie (4) = +1; 3 vs Arrows (3) even. (K; low)

**Tower / king**: Behind the tower so the tower shoots targets too. (K; low)

**Beginner mistakes**: (1) Into Archers. (2) Into Arrows. (3) Leaving them as a lone attacker.

**Versus arena 1-3 opponents** (W wins / E even or needs support / L loses / X cannot interact; h/m/l confidence)

| Opponent | Result | Note |
|---|---|---|
| barbarians | W (m) | cannot hit air |
| elite barbarians | W (l) | cannot hit air; 696 HP each, takes a while |
| goblins | W (m) | melee cannot hit air |
| skeleton army | W (m) | cannot hit air; slow kill |
| minions | E (l) | mirror |
| knight | W (m) | cannot hit air |
| archers | L (h) | they shoot air |
| giant | W (m) | free DPS on a Giant |
| bomber | W (m) | ground-only |
| cannon | W (h) | ground-only |
| tombstone | W (l) | can hit building skeleton spawn ground-only |
| baby dragon | L (h) | splash air |
| valkyrie | W (h) | cannot hit air |
| mini pekka | W (h) | cannot hit air |
| musketeer | L (h) | she shoots air |
| wizard | L (h) | splash air |
| hog rider | W (m) | chase and kill with tower |
| prince | W (m) | cannot hit air |
| witch | L (m) | she shoots air with splash |

## Hog Rider (4 elixir) - unlocks soon
Role: win condition: fast building-targeter. Targets: buildings only; jumps the river. Level on account: None.
Stats: speed=very fast (120), hit_speed_s=1.6, range_tiles=0.8, hp_L4=880, dmg_L4=165 (API).

Cheap fast win condition. Does not need support; cycles. Answered by buildings, Mini P.E.K.K.A, Cannon and anything that pulls. Use from the bridge, punish an empty hand.

**Use when**
- If Opponent estimate <= 3 (or key counter out of cycle): Hog at the bridge, the lane with the weaker enemy tower; Spear Goblins/Knight behind only if elixir >= 8. [tile col 3, row 17 (1 rows below river), mirror col 14] Why: Ian77: play the Hog the moment they are at 3 or less; Vlakx: punish an over-commit (V_Ian; V_Vlakx; medium)
- If Own elixir high, no punish: Hog + cheap card cycling, alternating lanes. [tile col 3, row 17 (1 rows below river), mirror col 14] Why: TrophyCoach/Hog cycle: cycle cheap cards to return quickly (an earlier agent read; PLC) (PLC; low)
- If Enemy buildings (Cannon, Tombstone) possibly in the lane: Hog at the extreme outer tile of the bridge so a building placed too far to the middle misses. [tile col 2, row 17 (1 rows below river), mirror col 15] Why: BrainDead: place at the very edge to bypass buildings (V_BDWC; low)

**Never when**
- Cannon, Tombstone, Cage, Inferno seen alive in the lane: He is pulled and killed (V_BDWC; V_Hypo22; high)
- Mini P.E.K.K.A in their hand: Mini P.E.K.K.A lands two hits quickly (V_Hypo22; medium)
- Opponent at 10 elixir: A cheap card answers him (V_BDWC; medium)

**Counters**: Archers, Musketeer, Wizard (backline) (ignores troops, hits tower; low)

**Countered by**: Cannon, Tombstone, Goblin Cage, Mini P.E.K.K.A, Inferno, Skeleton swarm+tower, Barbarians, Elite Barbarians (buildings pull; DPS kill; high)

**Synergy**: Musketeer / Valkyrie [0.7] the trifecta: Musketeer anti-air, Valkyrie swarm cover (medium); Cage / Skeletons / Fireball [0.4] defend while cycling (low)

**Elixir trade**: 4 for a 3-elixir Cannon = -1 for us; but if the opponent is at <= 3 the Hog deals about 2 hits. (K; low)

**Tower / king**: No effect on kings. (K; low)

**Beginner mistakes**: (1) Into a live building. (2) Playing every cycle regardless of their counters.

**Versus arena 1-3 opponents** (W wins / E even or needs support / L loses / X cannot interact; h/m/l confidence)

| Opponent | Result | Note |
|---|---|---|
| barbarians | L (m) | kill him |
| elite barbarians | L (m) | kill him |
| goblins | L (m) | swarm kills him with tower |
| skeleton army | L (m) | kills him |
| minions | L (h) | air DPS; he cannot hit |
| knight | L (l) | Knight kills him with tower help |
| archers | E (l) | they chip him |
| giant | X (l) | no interaction |
| bomber | E (l) | bomber damage |
| cannon | L (h) | pulled and killed |
| tombstone | L (h) | pulled |
| baby dragon | L (m) | air |
| valkyrie | L (m) | kills him |
| mini pekka | L (h) | kills him |
| musketeer | E (l) | she shoots him but he reaches the tower |
| wizard | E (l) | splash |
| hog rider | X (l) | race |
| prince | E (l) | ignore each other |
| witch | E (l) | skeletons chase |

## Zap (2 elixir) - unlocks soon
Role: small spell: stun / reset / swarm. Targets: air and ground, radius 2.5 tiles, brief stun. Level on account: None.
Stats: radius_tiles=2.5, radius_source=PLC S11 (2016), dmg_L4=99 (API).

Resets Inferno charge and Giant/Prince charges, stuns 0.5 s and kills Skeletons, Spear Goblins, Bats. 2 elixir; Zap for value, not reflex.

**Use when**
- If Skeleton Army/Goblins on our Giant push: Zap on the swarm after they commit. [tile: swarm centroid] Why: Zap/Log/Arrows ready against swarms (V_BDWC; medium)
- If Enemy Inferno Tower/Dragon charging on our Giant: Zap to reset the lock. [tile: enemy inferno] Why: Keep a Zap/Lightning to reset Inferno (V_BDWC; TC_GIANT; medium)
- If Skeletons/Spear Goblins/Bats clumped: Zap kills them at 2 elixir. [tile: cluster] Why: Cheap swarm answer (K; low)

**Never when**
- A single big unit: - (K; high)
- Tower chip: 70 % reduction (API; medium)

**Counters**: Skeletons, Spear Goblins, Bats, Goblins (weak) (area; low)

**Countered by**: n/a (-; low)

**Synergy**: Giant / Mini P.E.K.K.A [0.5] protects from swarms (medium)

**Elixir trade**: 2 vs Skeletons (1) -1; 2 vs Spear Goblins (2) even; 2 vs an Inferno charge saves the Giant. (K; low)

**Tower / king**: Do not activate the enemy king. (GPM; low)

**Beginner mistakes**: (1) Zap at a single Knight.

**Versus arena 1-3 opponents** (W wins / E even or needs support / L loses / X cannot interact; h/m/l confidence)

| Opponent | Result | Note |
|---|---|---|
| barbarians | L (l) | no |
| elite barbarians | L (l) | no |
| goblins | E (l) | 202 vs 105 at L4, kills level-4 Goblins |
| skeleton army | W (m) | kills |
| minions | E (l) | 99 vs 119 L4: no kill |
| knight | L (l) | stun only |
| archers | L (l) | 158 HP |
| giant | L (l) | resets |
| bomber | E (l) | 172 HP; no kill |
| cannon | L (l) | no |
| tombstone | L (l) | no |
| baby dragon | L (l) | no |
| valkyrie | L (l) | no |
| mini pekka | E (l) | stun only |
| musketeer | L (l) | no |
| wizard | L (l) | no |
| hog rider | E (l) | stun to delay |
| prince | E (l) | resets charge |
| witch | E (l) | clears skeletons |

## Mega Minion (3 elixir) - unlocks soon
Role: air tank killer / support. Targets: air and ground, flying. Level on account: None.
Stats: speed=medium (60), hit_speed_s=1.5, range_tiles=1.6, hp_L4=434, dmg_L4=161 (API).

Heavy single-target air unit for 3; good support behind the Giant (TrophyCoach lists Mega Minion as single-target ranged threat). Loses to Archers/Musketeer.

**Use when**
- If Giant at the bridge: Mega Minion behind. [tile col 3, row 19 (3 rows below river), mirror col 14] Why: TrophyCoach: Giant needs a single-target ranged threat (Musketeer, Electro Wizard, Mega Minion) (TC_GIANT; medium)
- If Enemy Knight, Valkyrie, Mini P.E.K.K.A, Hog: Mega Minion behind the tower. [tile col 4, row 25 (9 rows below river), mirror col 13] Why: Ground melee cannot hit it (K; low)

**Never when**
- Archers, Musketeer, Wizard, Baby Dragon, Minions on board: dies (K; high)

**Counters**: Mini P.E.K.K.A, Knight, Valkyrie, Giant (air single-target DPS; low)

**Countered by**: Archers, Musketeer, Wizard, Minions, Baby Dragon, Arrows (anti-air; medium)

**Synergy**: Giant [0.6] single target support (medium)

**Elixir trade**: 3 vs 4-elixir ground melee is positive. (K; low)

**Tower / king**: no special tower or king interaction known (not researched) (K; low)

**Beginner mistakes**: (1) Into Archers.

**Versus arena 1-3 opponents** (W wins / E even or needs support / L loses / X cannot interact; h/m/l confidence)

| Opponent | Result | Note |
|---|---|---|
| barbarians | W (l) | cannot hit air; slow to kill |
| elite barbarians | W (l) | cannot hit air |
| goblins | W (l) | cannot hit air |
| skeleton army | W (l) | cannot hit air; slow |
| minions | L (l) | three minions kill |
| knight | W (l) | cannot hit air |
| archers | L (m) | shoot it |
| giant | W (l) | free DPS |
| bomber | W (l) | ground-only |
| cannon | W (m) | ground-only |
| tombstone | W (l) | ground-only skeletons |
| baby dragon | E (l) | splash |
| valkyrie | W (m) | cannot hit air |
| mini pekka | W (m) | cannot hit air |
| musketeer | L (m) | shoots air |
| wizard | L (m) | shoots air |
| hog rider | W (l) | chase with tower |
| prince | W (l) | cannot hit air |
| witch | L (l) | shoots air |

## Cannon (3 elixir) - unlocks soon
Role: defensive building: ground-only, pulls tanks. Targets: ground only, range 5.5, lifetime about 30 s (2023 dataset). Level on account: None.
Stats: range_tiles=5.5, hit_speed_s=0.9, lifetime_s=30, hp_L4=428, dmg_L4=110 (API).

Pulls Hog/Giant/Ram and shoots ground. Place 4 rows below the river and 3 in from the princess tower ('4-3'), as the Hog reaches the river. No effect on air.

**Use when**
- If Enemy Hog/Giant/Ram at the river: Cannon at 4-3 (col 7, row 20; mirror col 10) when it reaches the river. [tile col 7, row 20 (4 rows below river), mirror col 10] Why: ClashDecks, RoyaleMeta, TrophyCoach (S1, S2, S5): standard plant is 4-3; Hog edge 4-2 (PLC; medium)
- If Enemy Battle Ram/Ram Rider edge approach: Cannon 4 rows, 2 tiles in (col 6, row 20). [tile col 6, row 20 (4 rows below river), mirror col 11] Why: Theria: Hog/Ram edge placement 4/2 (PLC; low)
- If Opponent has a ground-heavy push: Cannon forward-middle behind the tower. [tile col 8, row 22 (6 rows below river), mirror col 9] Why: ground-only 5.5 range (K; low)

**Never when**
- Minions, Baby Dragon: Cannon cannot hit air (API; high)
- Royal Giant/Wizard: ranged units outrange or ignore the pull (V_Pixen; medium)

**Counters**: Hog, Giant, Ram, Knight, Valkyrie, Barbarians (ground DPS + pull; medium)

**Countered by**: Minions, Baby Dragon, Wizard, Musketeer (range 6 outranges 5.5), Fireball (air / range / spell; medium)

**Synergy**: Skeletons / Knight [0.5] distract the pulled unit (low)

**Elixir trade**: 3 vs Hog (4) is +1; vs Giant (5) +2. (K; low)

**Tower / king**: Tanks the Hog away from the tower. (PLC; medium)

**Beginner mistakes**: (1) Behind the king tower. (2) Too close to the river.

**Versus arena 1-3 opponents** (W wins / E even or needs support / L loses / X cannot interact; h/m/l confidence)

| Opponent | Result | Note |
|---|---|---|
| barbarians | E (l) | kills slowly; with tower |
| elite barbarians | L (l) | fast |
| goblins | E (l) | swarm |
| skeleton army | L (l) | swarm; Arrows |
| minions | X (h) | cannot hit air |
| knight | W (l) | ok |
| archers | L (l) | kills the building |
| giant | W (h) | pull |
| bomber | L (l) | splash |
| cannon | E (l) | mirror |
| tombstone | X (l) | - |
| baby dragon | X (h) | air |
| valkyrie | E (l) | splash kills building eventually |
| mini pekka | E (l) | tanks her |
| musketeer | L (l) | outranged 6 vs 5.5 |
| wizard | L (l) | outranged and splash |
| hog rider | W (h) | pull |
| prince | E (l) | pulls |
| witch | L (l) | splash and skeletons |

## Wizard (5 elixir) - unlocks soon
Role: ranged splash support. Targets: air and ground, splash radius about 1.5. Level on account: None.
Stats: speed=medium (60), hit_speed_s=1.4, range_tiles=5.5, splash_radius_tiles=1.5, hp_L4=374, dmg_L4=146 (API).

Splash support behind the Giant; kills swarms. Fragile.

**Use when**
- If Giant at bridge: Wizard 2 rows behind. [tile col 3, row 19 (3 rows below river), mirror col 14] Why: TrophyCoach: Giant needs a splash answer (Baby Dragon, Dark Prince, Poison) (TC_GIANT; medium)
- If Skeleton Army/Goblins/Barbarians approaching: Wizard low beside the tower. [tile col 4, row 26 (10 rows below river), mirror col 13] Why: splash kills swarms (K; low)

**Never when**
- Cluster with Archers vs Fireball: Spell kills all (V_Pixen; medium)
- In front of tank: dies (K; high)

**Counters**: Skeleton Army, Goblins, Barbarians, Minions (splash; medium)

**Countered by**: Fireball, Mini P.E.K.K.A, Musketeer (outrange 6 vs 5.5), Hog (reach / burst; low)

**Synergy**: Giant [0.6] splash behind (medium)

**Elixir trade**: 5 vs Skeleton Army (3) is positive if it survives. (K; low)

**Tower / king**: no special tower or king interaction known (not researched) (K; low)

**Beginner mistakes**: (1) Wizard as the first card forward. (2) Feeding all troops into the same splash is the enemy mistake (Vlakx arena 4)

**Versus arena 1-3 opponents** (W wins / E even or needs support / L loses / X cannot interact; h/m/l confidence)

| Opponent | Result | Note |
|---|---|---|
| barbarians | W (l) | splash with tower |
| elite barbarians | E (l) | fast |
| goblins | W (m) | splash |
| skeleton army | W (m) | splash |
| minions | W (m) | splash air |
| knight | E (l) | needs a decoy |
| archers | W (l) | splash kills both |
| giant | E (l) | ignores him |
| bomber | E (l) | outranges 5.5 vs 4.5 |
| cannon | E (l) | equal range 5.5; the building also hits him |
| tombstone | E (l) | ok |
| baby dragon | E (l) | ok |
| valkyrie | L (m) | she reaches him |
| mini pekka | L (m) | reaches him |
| musketeer | L (l) | outranged |
| wizard | E (l) | mirror |
| hog rider | L (l) | hog ignores |
| prince | L (l) | reaches |
| witch | E (l) | skeleton chip |
