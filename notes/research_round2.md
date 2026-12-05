# Research round 2 (workstream H, started 2026-11-25)

Method: transcripts only, read from YouTube's transcript panel (auto captions, no audio, no frames). Each video's findings were written
right after reading it. Confidence tags: [1] stated by one source, [N] repeated by several, [X] contradicted. Nothing here was
tested in a match of ours. Auto captions mangle card names (e.g. "Skeleton Army", "cantoner"=Cannoneer); I note where I correct one.
Tiles: a tile is about 1/18 of the board width (524 px / 18 = about 29 px) in reference px; this is my conversion, no video gives pixels.

## Videos read (log) - 15 transcripts
1. ARCTO, "How to Counter 57 Cards with ONLY Skeletons" (Oct 1 2025, 9:00)
(2 to 15 are numbered below where each is first written up; Hypo's two win-condition videos are counted as one reading because part 2 is a subset of the 22-card video.)
Order in file: topic 2 (Snax, Ian77), Hypo x2, Sweep, OJ+Sweep, Vlakx arenas, Miyagi, Sleepy, BrainDead win conditions, Not Satoshi overlevelled, Ian77 AI bots, BrainDead 100 tips, OJ pull; ARCTO last.

2. Snax, "How to ACTUALLY Count Elixir like a Pro" (about Dec 2025, 2:00)

## Topic 2: elixir counting, Snax (about Dec 2025, "11 months ago" on 2026-11-25; exact date not shown)
- **Mirror method: do not calculate, compare. When the opponent plays a card, ask "if I spent that much, where would my own bar be?"; that is roughly their elixir.** Start both at 10 (or the known start). (0:15 to 0:57) [1]
- It still works in double and triple elixir: if you spent 6 and they spent 10 they are about 4 below you. (1:06 to 1:20) [1]
- Use it to decide: "equal, ahead or behind" is enough; "most pros don't use perfect math". (1:25) [N: Innvader "rough elixir tracking is enough", Not Satoshi round 1]
- Payoff: you notice when they cannot defend (overspent) or are building a push. (1:44)
- Recorder implication: our bot already has its own exact elixir, so a mirror estimate of the opponent = own_elixir_at_time minus (their spend - our spend) since the last sync. The recorder's opponent elixir estimate should be kept as a running sum of (regen - cost of seen plays), clamped to [0,10], which is the same thing.

3. Ian77, "How to *COUNT* Elixir in Clash Royale (2024)" (2024, 8:10)

## Topic 2: elixir counting, Ian77 (2024; older than the 2025/26 preference, but he is a recognised top player and Snax repeats the core)
- **Anchor points reset the count.** After a "match reset point" (start of the match, start of double elixir, or any moment both are at 10) a card played in the back means they are very likely at 10 before it. (0:43) [1; strong, he admits bluffing is possible]
- **A reaction that comes late tells you their elixir was just enough.** Example: you play Goblin Barrel and they Arrows it a few seconds late, so they were at about 3 and are now at about 0. (0:59 to 1:13) [1]
- Simple subtraction from 10 at the start: Hog Rider (4) leaves 6; plus a 3-elixir card leaves 3. (2:31) [N: Snax]
- **Single elixir is where counting matters; in double and triple elixir do not bother with exact numbers** because they regain what they need so fast. In double elixir he just cycled. (3:57 to 4:22, 7:44 to 7:58) [1; partly conflicts with Not Satoshi round 1/Not Satoshi "double elixir may change plan" only in degree: both say plans change in double elixir]
- The value: with a Hog and an enemy Inferno Tower, play the Hog the moment they are at 3 or less, a second later is half a tower vs nothing. (3:27 to 3:49) [1]
- **Cycle tracking: track only the one or two cards that matter to you; count four cards played after the key card and it is back in their hand** (three if a Champion is on the field). (5:19 to 6:09) [N: Miyagi "track their key defensive card", Not Satoshi "key counters only"] This is the exact counting rule the recorder needs.
- Worked example (6:17 to 7:36): saw their Sparky at the back, counted their Rage as four cards away, waited, then sent Hog Rider + Evo Skeletons when the Rage was two cards away. He deliberately did not support a Musketeer to see what they would do.
- Elixir Collector adds 8 over its life (2 more than its cost); Elixir Golem gives the opponent 4 elixir when it dies. Not in our decks. (4:38 to 5:10)

4. Hypo Gaming, "How to COUNTER Every Win Condition (2026)" part 2 (about Oct 2026, 8:45; part 1 with Hog/Giant/Ram is a separate video)

## Topic 1 / 3: counters, Hypo Gaming part 2 (about Oct 2026)
Relevant to our cards (Giant, Mini P.E.K.K.A, Musketeer, Knight, Archers, Arrows, Minions, Spear Goblins, Skeletons, Fireball, Cage):
- **Ram Rider / Hog-type: get the Mini P.E.K.K.A (or any high-damage unit) down quick enough to land two shots; if you are slow it does not work.** (1:04) [N: Abdod round 2 says Mini P.E.K.K.A is the Royal Giant answer]. Cheap buildings give a positive trade. Swarms work only if their Zap/Snowball is out of cycle. (1:27 to 1:46) [1]
- **Royal Giant (ranged): react faster; only an Inferno Tower fully stops it; a Mini P.E.K.K.A that walks at the right moment stops its first shot.** If it already hit the tower, a building placed right on top pushes it back so it retargets. (5:17 to 6:12) [1; the pull note matches the Pixen Lab comment that building-pull does not work on RG]
- **Wall Breakers: Skeletons are the only 1-elixir card that handles them, even split.** Arrows and Fireball can be played any time; Log/Zap/Snowball must be early or one connects. A ranged unit in the middle handles split Wall Breakers. (6:16 to 7:00) [N: Pixen Lab, BrainDead, Hypo "50 tips", ARCTO]
- **Mortar: tank card played on the OPPOSITE side of the mortar's line so it walks across and the mortar stays locked; on the same side it gets close and the mortar retargets onto the tower.** Then any card can be played on the mortar. (3:07 to 3:37) [1; matches Hypo 50 tips "a building across from a Mortar"]
- **Lava Hound: it crosses on the outside tile, so a building must be one tile across (shifted) or the Hound bypasses it.** Pups: small spell. (2:01 to 2:43) [1]
- Skeleton Barrel: air cards (Minions) pop the barrel early; do NOT play a swarm before the barrel pops (it kills the swarm). (7:54 to 8:30) [1]
- Electro Giant: swarms get one or two shot by the electricity; keep them off it. High-damage dealer is the best single answer because it counter-pushes. (0:00 to 0:48) [1]
- Graveyard: poison, then swarms; if they play a tank first and you see Graveyard coming, drop your own tank at the bridge to stop theirs crossing. (4:30 to 5:17) [1]

5. Hypo Gaming, "How to PROPERLY Counter All 22 Win Conditions (2026)" (about mid Nov 2026, 20:15; the part-2 video above is a subset of this)

## Topic 1 / 3 / 4: Hypo Gaming, all 22 win conditions (about Nov 2026) - the most complete source this round
Tile and timing details come straight from the narration; where it says "here" over the video the position is not in the transcript.
- **Giant (the enemy's, and the model for our own):** best answers are high-damage troops (P.E.K.K.A, Elite Barbarians, Mini P.E.K.K.A) because once the Giant dies you counter-push. A Prince as a tank is also fine, take one hit for the counter-push. Cannon/Goblin Hut/Tombstone still take a hit, so add Skeletons. Air: only Inferno Dragon and Minion Horde fully counter him. Swarms are bad ("zap or snowball finishes them"). The Giant cannot be pulled by Tornado. (0:16 to 1:14) [N: Not Satoshi, Bowler Explains, Abdod all name Mini P.E.K.K.A; Vlakx says keep high-DPS tank killer]
- **Hog Rider:** Mini P.E.K.K.A/P.E.K.K.A must be placed "quick enough" to get two shots before the Hog connects; slightly late and it takes the hit. Lumberjack and Prince do not work. **A Goblin Cage or Tombstone must be placed IN LINE with the tower, not in the middle, otherwise the Hog outruns the Brawler/Skeleton and hits the tower.** If they have Earthquake place the building up high. (1:14 to 2:04) [1; contradicts the Pixen Lab "four tiles, centred" for buildings when the building spawns a unit: the Pixen rule is for a pure pull; this one is for a building that spawns troops. Treat as: pure building = centre pull; spawner building = in line with the tower.] Directly relevant to our Goblin Cage.
- **Golem (and similar slow tanks):** a building can pull it **one tile to the other side, but only if the Golem is on the inside (central) tile**; middle or outside tile and the pull fails. Without a building, you need heavy damage plus air/ranged; Inferno Tower alone stops it. (3:03 to 3:51) [1]
- **Goblin Barrel:** Barbarian Barrel/Log best; Arrows/Fireball ok when your tower is low; Zap only stuns and you still take hits; **a ground swarm surrounds the tower and tanks the goblin shots; never use air cards on it** (unless it is dropped far back); Skeletons dropped on a barrel played far back retract the goblins toward your king tower. (3:51 to 5:04) [N: ARCTO says Skeletons placed so two hit the last goblin; Pixen] Our Skeletons and Knight are valid answers; Minions are not.
- **Balloon:** buildings best; Minion Horde best air; Musketeer/Archers kill it with the tower but bomb damage is taken. [1, our Musketeer plus Archers fit]
- **Miner:** place a ground unit (Knight, Valkyrie, Skeleton Army) on the outside tile; Skeletons only tank three hits; Goblins fully counter, Spear Goblins are inefficient (one-shot). (7:41 to 8:18) [1]
- **Battle Ram:** no building needed (it has little HP); Mini P.E.K.K.A or Prince are the answers because they kill the ram and the Barbarians and stay healthy; **spelling it is inefficient (only kills the ram stage, not the Barbarians)**; Inferno Dragon, Baby Dragon are bad; swarms are fine if their small spell is out of cycle; Zap/Snowball/Log stop the charge. (8:26 to 9:38) [1] Directly answers topic 1 for Battle Ram: it names no Skeleton pull, so Skeletons are for the Barbarians, not the ram.
- **Royal Giant:** see part-2 notes above; the RG is ranged so a pull does not work, Mini P.E.K.K.A walks in time to stop the first shot. (16:50 to 17:45) [1]
- **Pulling with a building (all tanks):** pulling works on Golem and Hog (with limits above), not on ranged RG; the Giant is only pullable by a building, not Tornado.
- **Spell timing:** Wall Breaker/Goblin Barrel answers by Log/Zap/Snowball must be early; Arrows/Fireball any time; vs Drill and Skeleton Barrel play the small thing first, the spell when it pops. (17:49 to 18:13, 15:47) [N]
- Not covered here: no tile numbers for Skeleton kiting of Cannon Cart/Ram Rider/Mega Knight/P.E.K.K.A. The video does not use Skeletons as pullers at all.

6. Sweep, "Learn Giant In Under 13 Minutes" (about late 2025, 12:30; live commentary on a Giant/Prince/Lightning deck, auto captions are rough)

## Topic 4: Giant beatdown, Sweep (about late 2025)
- **Number one mistake: throwing the Giant at the bridge after every defence ("bad counter pushes").** Default is the Giant in the BACK (behind the king tower line), building a push, and use the survivors only for small pushes. (0:00 to 0:15, 8:24 to 8:33, 12:03) [N: Not Satoshi round 1 "pressure is not spending everything", Vlakx "do not play the win condition if you cannot support it"]
- **The exception: Giant at the bridge only when the opponent has just overcommitted and cannot answer** ("he just wasted all his elixir ... punish him", "they overcommit with Ram Rider and you throw the bridge and you win"). (1:02 to 1:10, 5:00 to 5:17, 8:50) [N: Vlakx tank when they waste 3+, Ian77 "he overspent", Not Satoshi rule 3]
- **Single elixir: you usually cannot afford the full Giant + support + spell push; defend and build elixir in single, push big in double/triple.** (8:33 to 8:50) [N: Ian77 round 3 "be reactive in single elixir"]
- **Do not spam troops while the opponent has defended cheaply**: "I'm not going to spam troops because he has a cheap delivery answer; the more I spam the more he can use it." Keep the tower doing the defending; take small damage. (4:23, 10:06) [N]
- **Giant plus a second strong troop (Prince) is "the best offense" of the deck**: the support is played behind/with the Giant, not alone. (5:26, 12:12) [N: BrainDead faster troop right behind a tank] For us: Giant + Mini P.E.K.K.A or Musketeer behind.
- **Do not go Giant in the back against building/Cannon/Inferno Tower decks the same way**: he says building decks are the case where you build the Giant in the back (not at the bridge) and bait the building out. (10:22 to 10:31) [1; the transcript is garbled here, low confidence]
- **Pick the push before the game: "think at the start what kind of pushes you want to make."** He also keeps the spell for the support, not for the first troop that appears. (1:42) [1]
- Spells are used on offense in this deck (Rage, Lightning) rather than reflex; the Skeleton-only Rage is a waste unless they are evolved. Our deck has no Rage. (12:10) [1, not applicable]

7. Orange Juice Gaming and Sweep, "Pro Player Coaches Me (Beatdown)" (about late 2025, 37+ min; read in full to 37:25; coaching dialogue, Sweep coaches OJ on Goblin Giant / Prince beatdown, league 6 ladder)

## Topic 4 / 3: beatdown coaching, Sweep to OJ (about late 2025)
- **Beatdown is mostly NOT aggressive: win the bridge battles, keep your towers alive in single elixir, cycle to your push.** "You got to be passive." (0:41 to 1:09) [N: Not Satoshi "do nothing at the start", Ian77 round 3]
- **First minute is to find out the opponent's deck; do not commit before you know their answers.** "What I always do ... is the first minute is finding out what your deck is"; on a bad hesitation: "first minute, what is he running? That's why you want to figure out what's his counter." (4:21, 19:23, 31:05) [N: Innvader "first minute is for information"]
- **Defence first, offence second; the better your defence the better your offence; "offence is easy ... defence takes the most skill".** (12:21, 32:10 to 32:27) [N]
- **Do not take damage for no reason: when the defence is easy (Dark Goblin at the bridge) just defend it; but do not overcommit on a defence either.** (16:40 to 17:22) [N: Not Satoshi rule 1 and 15 apply the same limit; slight tension with Not Satoshi "let tower take chip damage": Sweep says take damage only to build a bigger push, not for nothing]
- **Elixir on the board beats elixir in hand: keep troops alive, get elixir down when you are winning the exchange.** "As long as you are winning these battles ... nine elixir on the board is going to do better than in your hand 90 percent of the time." Let the tower tank so the defender survives for the counter push ("you let this Furnace die; let the tower take the damage"). (3:37, 7:38 to 7:57, 27:54) [N: Ian77 "a surviving defender is free pressure"]
- **Overcommit when it matters, do not when it does not: he is over-committing at the wrong moments and under-committing at the moments that count.** After a defence that cost them a lot ("he just spent six, he has three in hand") go in at once in the other lane. (4:31, 8:00, 14:10) [N]
- **Do not commit the tank when a heavy counter is out of cycle only for one card, and do not wait when the opponent's counter is out of cycle: "Cage is not in cycle, I definitely would have just applied pressure there".** (25:51) [N: Miyagi/Vlakx key-card tracking]
- **Tank in the back only when the opponent cannot pressure you**: "Giant back right now because he cannot pressure you with minions and that barrel on the field"; "after a Hog defended with Minions, you can go tank back because he will not play into your counter." (12:46 to 13:39) [1; refines Sweep's own earlier rule]
- **Switch lane when going from full tower to full tower; it forces the opponent to defend the other side. Do not attack the lane where their answer already is.** (5:07) [N: Vlakx, Ian77 alternate lanes]
- **Play the support right behind the tank so they work together**; "let troops work together". Rage/spell lower so it hits troops rather than the tower. (21:34, 36:46) [N]
- **Wait until 10 elixir (or "wait till nine") before placing the heavy tank when nothing is on the board.** (11:44, 23:39) [1] Contradicts nothing; Not Satoshi "never sit at 10" is about cycling; the compromise is: at 10 with an empty board, play the tank in the back.
- **Do not chase the evolution/cycle card: cycling to a specific card makes you overspend.** (2:00 to 4:08) [1, evo-specific, not for us]
- **Predict the opponent's only play and prepare for it** in down time (what is in their hand, what push they can make). (15:33, 11:02) [N]
- Kite the P.E.K.K.A with a cheap tank at the bridge ("go prince the bridge, kite the Pekka with the Gob Giant"), split-lane defence against P.E.K.K.A + E-Wizard pushes. (32:31, 35:22) [1]

8. Vlakx, "How Long Does It Take to Beat EVERY Arena in Clash Royale?" (about Nov 20 2026, 15:30; all 32 arenas, read in full; a pacing video but each arena carries a "what opponents do and how to adapt" line)

## Topic 5 / 6: arena and trophy-range differences, Vlakx (Nov 2026)
Trophy anchors given in the narration: Arena 9 is "close to 3,000", Arena 14 "approaching 5,000", Arena 15 starts at 5,000, Arena 17 is "above 6,000", Arena 19 "towards 7,500", Arena 25 at 10,000, Arena 27 "around 11,000", Arena 28 "close to 12,000". Everything else is order only.
- **Arenas 1 to 3 (Goblin Stadium, Bone Pit, Barbarian Bowl; roughly the first few hundred trophies):** "half your opponents place Giants at the bridge and throw Arrows at nothing." Rule: **defend first, then put a Giant in front of your surviving troops.** Opponents who spend all 10 elixir at the bridge have nothing left: save a little elixir, wait for them to commit, then counter-push. In Arena 3 "someone drops all their cards into a splash troop". (0:17 to 1:26) [1 for the claim, but it matches Not Satoshi "punish a big spend" N]
- **Arena 4 (Spell Valley): everyone uses a Wizard; do not feed all your troops into the same splash; distract the Wizard with a tank and kill it with ranged troops or a spell.** (1:34 to 1:57) [N: Pixen "swarm far from a splash unit", Hypo]
- **Arena 5 (Builder Workshop, Hog Rider appears): pull the Hog toward the middle instead of letting it run to your tower; do not spend all elixir on the first push.** (2:01 to 2:27) [N: Pixen, Abdod; this is the only video naming the Hog-pull at low arenas] This is the arena our account most likely sits in (Giant, Mini P.E.K.K.A, Musketeer: exact arena not known to me).
- **Arena 6 (P.E.K.K.A's Playhouse): "do not treat every troop like an emergency; let their push cross the bridge and defend together with the towers."** (2:35 to 2:52) [N: Not Satoshi rule 1 and 15]
- **Arena 7 (Royal Arena): a deck needs a win condition, an air answer and a few cheap cards.** (3:08 to 3:20) [1; matches Vlakx "build your deck" template]
- **Arena 8 (Frozen Peak): do not drop your whole defence at once, keep one more answer back; start remembering the opponent's cycle.** (3:27 to 3:44) [N: Innvader "never over-defend"]
- **Arenas 9 to 10: pick one deck and learn it; before sending the win condition into a counter for the fifth time, ask whether you can force that counter out first; you do not have to attack at every 10 elixir.** (3:57 to 4:32) [N: Not Satoshi "never sit at 10" is in tension: Vlakx says no need to attack, Not Satoshi says cycle a cheap card; they agree on not dumping a push]
- **Arenas 11 to 15: card levels matter more; upgrade the main eight only; "sometimes you lose because of overlevelled cards."** (4:40 to 7:16) [N]
- **Arenas 12 and beyond: tilt. After three losses in a row stop playing.** (5:24 to 5:40) [1]
- **Arena 13 (Rascal's Hideout): defend for less elixir and counter-push with what survives; do not copy an expensive deck just because it beat you.** (5:46 to 6:11) [N]
- **Arena 14 onward (about 5,000): watch the opponent's card rotation; if their main counter is not available, go; if it is, do not force.** (6:21 to 6:39) [N: Miyagi, Ian77]
- **Arena 17 (above 6,000): fewer obvious mistakes; "the real difference is learning when NOT to attack"; if the opponent spends a fortune defending your push, do not spend more trying to force damage, accept the trade and prepare for the counter push.** (8:03 to 8:22) [N]
- **Arena 22 and up (opponents punish mistakes):** if you waste a building they attack immediately; overspend in one lane and they pressure the other; "before placing a card ask what your opponent can do next." (10:23 to 10:46) [N: Not Satoshi "state the reason before placing"]
- **Arena 27 and up: "the best play is sometimes literally doing nothing"; do not force an attack when they have every counter ready; know when to pressure the opposite lane, when to hold a spell, when to let small damage go.** (12:50 to 13:32) [N]
- Conclusion for the whole game (the user's wish): the principle set is the same everywhere (defend cheap, counter-push survivors, punish overspend, track key counters), but the **threshold changes**: at low arenas opponents overspend and misplay constantly, so a patient "defend first then Giant behind survivors" wins; from about Arena 14 (5,000) the opponent defends cheaply and rotates cycle, so cycle tracking and "do not force" matter; from Arena 25 (10,000) opponents are well levelled, so decisions rather than elixir lead decide. (My synthesis, not his words.)
- Caveat: Vlakx does not give tile coordinates anywhere; arena names are the current 2026 ladder.

9. MiyagiCR, "Cycle Masterclass: Skeletons" (about Sep 2026, 5:55; top-500 cycle player; the best numeric source this round)

## Topic 1: Skeleton mechanics with numbers, Miyagi (Sep 2026)
- **Numbers he states: Skeleton collision radius half a tile, range half a tile, sight range 5.5 tiles. Three Skeletons have more DPS than a Musketeer.** (0:06 to 0:11) [1, but from a top player; it is a game stat so I accept it; the 5.5-tile sight range is exactly what makes a pull work: a troop that is farther than 5.5 tiles from your Skeletons does not see them]
- **Best use: get every enemy attacker to target the SAME skeleton at the same moment** ("converges on the bottom left skeleton, then the top one, then the last"). Works against multi-ranged (Spear Goblins), melee (Barbarians) and card combinations; crowd the Skeletons in a corner so they are targeted one after another. (0:19 to 0:57) [N: ARCTO "let one spear goblin hit, then place on top"]
- **Skeletons are better against single-target than splash units** (single-target needs three hits to kill three skeletons; splash kills all at once). Techniques vs splash: (1) line them up against the bridge or the tower so the splash area is small, (2) surround, placing them right on top of the splash unit, (3) separate the splash unit from the single-target units and use Skeletons on the single-target unit (handle the longer-range unit first, the shorter second), (4) split them in the middle, two one side and one the other, so a splash hits at most two. (1:05 to 1:42) [N: Pixen "swarm away from a splash unit", Hypo 50 tips split Skeletons]
- **Goal when placing Skeletons: make the enemy troop walk the longest path possible, ideally dragging it through both towers. Because the three Skeletons spawn spread out, placing them one extra tile into the opposite lane pulls the troop a little further.** (2:33 to 2:51) [N: BrainDead, Pixen, Abdod pull]
- **Against an E-Barbs-style ground group: squish the Skeletons against the river, spaced a little away from the target, so the Skeletons nearer the left take longer to walk and the group is dragged all the way across to the other tower; spacing also makes a small spell less valuable.** (3:54 to 4:28) [1] This is the nearest thing in the whole round to "tiles for a Skeleton pull": hug the river on the far side from the attacker and a bit back; no tile count is given.
- **Against Royal Ghost (surround normally): if you must place early because you are at the elixir cap, squish the Skeletons against the TOWER so they line up, not against the river (a Fire Spirit/Furnace could kill them at the river); two hits from the Ghost instead of one.** (4:36 to 4:53) [1]
- **Against a Dark Prince: wait for the Heal Spirit first, then push the Skeletons against the river so the Dark Prince needs two hits to kill them.** (5:19 to 5:39) [1; agrees with ARCTO that the Dark Prince should have to hit three times]
- **Small-spell bait: if the opponent lacks the elixir or the card for their small spell, Skeletons survive and deal Musketeer-level damage for one elixir.** (1:54 to 2:18) [1]
- Skeletons are a safe opening play (one elixir); they are strong track cards (cycle). (2:28) [1] Cycle-deck context.
- **Do not always place optimally against good players: it gets predictable (Mother Witch, Bomber, 2-elixir spells and Heal Spirit are the usual ways to punish them); against weaker opponents place normally.** (2:59 to 3:15) [1] Relevant for bots: they will not predict; optimal placement is safe.
- Still no source gives tile counts for Skeleton pulls of Cannon Cart / Battle Ram / Ram Rider / Mega Knight / P.E.K.K.A. See "Not found" below.

10. Sleepy, "How to Defend MEGA KNIGHT *FULL GUIDE*" (about late 2025, 4:10; not on the preferred coach list, a smaller channel; includes real tile counts)

## Topic 1: Mega Knight defence with tiles, Sleepy (late 2025)
- **Mini tank in the MIDDLE so both princess towers hit the Mega Knight: full counter.** (0:23) [N: Pixen centre rule; for us a Knight or Mini P.E.K.K.A in the middle]
- **Goblin Cage: place it in the lane OPPOSITE to the Mega Knight and TWO tiles from the river.** Placed that high the Mega Knight does not jump again onto the Brawler and then your tower. Inferno Tower is the other full building counter. (0:28 to 0:45) [1; the only explicit tile count for a Cage in the round; note it contradicts Hypo's "in line with the tower" advice for the Hog: different enemy, different pull; both agree a Cage is not placed deep at the tower]
- **Ice Golem kites a Mega Knight across the map while Minions or Bats hit it.** (0:45 to 0:52) [1] Skeletons or Knight as the kiter, Minions as damage, is our analogue.
- **King-tower activation: Skeletons in the middle for the Mega Knight to jump onto, then before it jumps a second time place a spirit in front of the king tower.** (0:52 to 1:01) [1]
- **Evo MK: a building four tiles down from the river plus a cheap card (Ice Spirit or Skeletons) to block the jump so the building survives.** (1:25 to 1:41) [1]
- **A mini tank placed to be jumped on, plus a second one placed ABOVE the Mega Knight so after the knockback it can still target it; but negative elixir if your tanks are expensive.** (1:41 to 1:49) [1]
- **With a support behind the Mega Knight (Witch, Prince): defend the MK with the building and spirit as usual, and put the mini tank on top of the support unit; vs a Prince, keep the tank in the OPPOSITE lane to the Prince, swarm behind it to distract the Prince.** (1:58 to 2:47) [1]
- **When they play a Mega Knight in the back, go in the opposite lane at once so they have to spend defending instead of building.** (2:47 to 2:55) [N: Not Satoshi "tank in the back, attack opposite lane", Vlakx, Ian77, BrainDead; repeated by many]
- **Against a Mega Knight deck do not stack everything together; space out your pushes; if it keeps killing your pushes, play passive, defend, and go in when they cycle the Mega Knight in the back; if you know the MK is in their cycle, send only the win condition so they waste the MK on it.** (3:02 to 3:38) [1] For us: do not Giant + Musketeer + Mini P.E.K.K.A in one clump against an enemy Mega Knight.
- Caveat: Boss Bandit dash trick at the third tile is not applicable to us.

11. BrainDead, "How To (Properly) Use Every Win Condition In Clash Royale" (about Jan 2026, 58 K characters of transcript; read to 23:48 of the video, which covers Giant, Hog Rider, Battle Ram, Ram Rider, Golem, Balloon, Goblin Giant; the end (Graveyard, Miner, Goblin Barrel etc.) not read)

## Topic 4 / 1: using the Giant and kiting win conditions, BrainDead (about Jan 2026)
- **General: build an elixir lead first (good defence or forcing an overcommit); almost every win condition needs support; "a lone Giant at the bridge might work in lower arenas, but against competent players you need spell support, swarm clear or tank killers behind"; if they just dropped a Golem in the back, pressure the opposite lane; if you are low and they have a full hand, wait.** (0:48 to 1:29) [N: Sweep, Not Satoshi, Vlakx, Innvader] The sentence about lower arenas is a direct source that a lone Giant is acceptable against weak opponents.
- **Giant: five elixir, building-targeting, "he survives so long that he will take a crown tower on his own if ignored", so the opponent must answer him. The key is proper support: a Musketeer, Mini P.E.K.K.A or Prince behind him. A lone Giant at the bridge is "not the most punishable" because you keep elixir.** (9:38 to 10:10) [N] Support must also handle swarms: "if they drop Skeleton Army or Goblin Gang on your Giant you need Zap, Log or Arrows ready." (10:34 to 10:47) [N: Hypo]. Our Arrows are that card; hold them while the Giant pushes.
- **Giant weakness: slow and predictable; fast cycle decks outcycle him; a Cannon or Tesla "kites him into the middle and wastes a ton of his health"; Inferno Tower and Inferno Dragon are the big counters: keep a Zap/Lightning/Electro Wizard to reset them.** (10:55 to 11:19) [N: Abdod "Inferno Tower is the Giant's hardest counter"] This answers topic 4's "avoid the 5-elixir Giant being stopped by one card": **do not send the Giant into a lane where a building or Inferno has been seen and is not yet destroyed; when they have a building out, play the Giant in the other lane or bait it first.** (inference from 10:55; the video says it directly for Cannon/Tesla)
- **Giant pairs: Musketeer (kills air and ranged while he tanks), Prince/Dark Prince (their charge deletes the defenders; the Giant's HP lets them charge).** (10:10 to 10:34) [N]
- **Hog Rider: place the Hog at the very edge of the arena tile at the bridge so it can bypass buildings placed too far to the other side; an Ice Golem placed next to it to push the Hog sideways is a "pig push". The Hog is a better kiting tool than an Ice Golem for non-building-targeting troops because it is faster and a threat itself; but a Fisherman or Tornado can pull and activate your king tower.** (20:41 to 21:55) [1] This is a source for the exact edge-tile idea but no tile number is stated.
- **Battle Ram: also a kiting tool on defence: it lures Mini P.E.K.K.A to the other lane and the Barbarians that spawn usually finish the chaser with the tower; against a heavy unit in the back (Golem, Lava Hound) drop the Battle Ram at the bridge in the opposite lane: they cannot defend it.** (13:10 to 14:04) [N: Not Satoshi, Vlakx]
- **Ram Rider: jumps across the river while snaring the incoming push; good as a kiter.** (19:41) [1, not our card]
- **Royal Hogs kite slow troops like P.E.K.K.A or Valkyrie by making them retarget twice; a Goblin Giant can kite a P.E.K.K.A into your Sparky.** (15:49, 18:08) [1]
- **Golem (the opponent's): played in the back in single elixir, they need 40 to 50 seconds of single elixir left; do not play a Golem as the first move or at low elixir ("free tower on the opposite lane"); defence first, then the Golem in front of the defenders for a counter push.** (5:44 to 7:17) [N: Not Satoshi, Ian77 round 3] Applies to our Giant as an early-game rule: do not open with the Giant in the back at full elixir unless up three elixir. (6:09 to 7:17)
- **Balloon, Elixir Golem, Goblin Giant: punish a big spend by dropping the cheap/fast win condition in the opposite lane immediately ("they likely do not have enough elixir to defend it").** (23:22, 13:50) [N]
- Not read: the video's second half (Graveyard, Miner, Goblin Barrel, etc.).

12. Not Satoshi, "How To ACTUALLY Beat Overleveled Players In Clash Royale!" (about Oct 2025, 16:25; read in full; a close match to our situation: our account is the underlevelled one)

## Topic 5 / 6 / 4: playing underlevelled, Not Satoshi (about Oct 2025)
- **Core plan when your cards are weaker: (1) outcycle so the answer is back before their win condition; (2) defend with the fewest elixir possible and make the push cross the whole map with both towers shooting; (3) punish their mistakes.** (0:59 to 3:27) [N]
- **Cheap cards neutralise even overlevelled troops: Skeletons, Ice Spirit, Knight. "It is not about killing everything instantly; it is about stretching their push across the map under both towers."** (2:06 to 2:24) [N: Pixen, Miyagi]
- **Overlevelled opponents "often overspend on defence or drop a heavy card in the back without thinking": if they spend a Golem (8) or Lava Hound (7) in the back, pressure the opposite lane with the win condition.** (2:55 to 3:27) [N: very widely repeated]
- **Each defence that costs one or two elixir less than their push is a "hidden win"; do it five or six times and you are ahead.** (3:40 to 3:55) [N: Not Satoshi "21 unwritten rules"]
- **Do NOT spam the bridge at 10 elixir. Let your elixir max out sometimes and wait for their move; "you get to react instead of walking into their stronger cards"; wait until they drop the Mega Knight/Royal Giant first.** (8:34 to 9:14) [conflict: contradicts Not Satoshi "Secret to never lose" (never sit at 10) of round 5 and Innvader; both Not Satoshi videos; the reconciliation is: maxing out is fine for the first 30 to 60 seconds when waiting to see their first card; sitting at 10 for long with a cheap card in hand is a leak. Flag as [X].]
- **Play more in the opposite lane: if they drop a level 15 Golem in the back, do not push into that lane.** (9:22 to 9:53) [N]
- **Value trades over damage races: if both throw pushes at once the higher levels win; save cards, take the elixir lead, then make one bigger push.** (10:01 to 10:16) [N]
- **Keep pushes small and efficient (win condition plus one cheap card); "all-in with Giant, Hog, Musketeer, Fireball means they defend with two higher-level cards for less elixir and you are broke".** (11:49 to 12:19) [N; mild tension with Sweep's "Giant plus Prince is the best offence", resolved by timing: big push only after they overspent.]
- **Track their key card: after a log is used on your princess at the bridge you have a three-card window before it cycles back; count when their key card is out of hand.** (12:56 to 13:21) [N: Ian77 four cards (three with a Champion); a slight discrepancy: "three-card window" here vs "after four cards it is back" there. Both mean the card returns after the other 3 plus one; treat "the card is back in hand after they play 4 other cards" as the rule and note "play 3 others, it is next in line"].
- **Do not panic on defence; do not drop a ton of elixir on a level 15 Mega Knight; stall and kite it and engage both towers.** (13:27 to 13:42) [N]
- **Knight: three-elixir mini tank, drop it in the middle of the arena to pull P.E.K.K.A, Mega Knight or Elite Barbarians; cheap, dependable.** (13:50 to 14:14) [N: matches Sleepy "mini tank in the middle"]
- **Hog Rider and spells: chip damage counts; treat spell and small-card chip as a win condition; extend the match into overtime because in double/triple elixir your cycle and skill beat their card levels.** (10:23 to 11:31) [1; Ian77's "do not count in double elixir" does not conflict; he says to cycle in double.]
- **Avoid heavy beatdown decks (Golem, Lava Hound, P.E.K.K.A, Mega Knight) when underlevelled: "your tank simply melts"; a low-level Golem into a high-level Mini P.E.K.K.A is eight elixir wasted.** (7:47 to 8:10) [X against our own Giant deck: this source says the deck type is the wrong choice for a low-level account. It is also the one source that contradicts the plan we run. We cannot change the deck (11 cards), so the consequence is: do not feed the Giant into a Mini P.E.K.K.A or building without a plan, and prefer chip + counter-push over a full Giant push at low arenas when the opponent is levelled higher.]
- **Pick one deck and play it at least 100 games; funnel upgrades into it.** (8:10) [N]
- Caveat: "bots" are not mentioned. This video is about human players with higher levels.

13. Ian77, "I Faced the STRONGEST AI CHEATER in Clash Royale!!" (about Nov 18 2026, 19:00; "7 days ago" on 2026-11-25; Ian77 plays against Clash Royale's in-game AI bots at three strengths; read in full; his commentary, not a guide)

## Topic 5: the in-game AI bots, Ian77 (Nov 2026)
This is the only transcript this round that is about bot opponents. The "bots" are the game's own AI opponents at weakest, medium and strongest levels, not the low-trophy players of Training Camp. Whether our friendly/Training-Camp opponent is this bot is NOT known; treat as a hint only.
- **The weakest bot opens with Elite Barbarians at the bridge as its first play, "ignores everything and goes all in", and may let you three-crown; it defends with Arrows, so expect Arrows on a swarm.** (0:15 to 1:04) [1]
- **The medium bot also opens with Elite Barbarians at the bridge as its first play; it can let a Sparky go, makes "a few mistakes" and opts not to defend some pushes; it is not smart enough to predict a Drill placement.** (3:05 to 5:11, 7:14 to 7:25) [1]
- **The strongest bot plays near-perfect individual interactions (it blocks, pulls the Valkyrie off the tower, defends a Drill very well, early Tesla) but it "doesn't have the mind games humans have": it overspends on a Fireball, over-commits ("the bot overcommitted"), and "he knows my exact elixir"; Ian beat its best deck when the bot spent about 50 elixir worth of plays in a row and starting-handed.** (4:29 to 4:57, 8:44 to 10:38, 16:41 to 17:07) [1]
- **A human edge over bots: prediction. The bot may reuse the "optimal" defence (e.g. Ice Golem plus Skeletons against Hog) every time, so it can be punished by a prediction.** (4:29 to 4:57) [1; speculation by Ian, not tested]
- Ian also says "I heard even any ultimate champion player can beat the weakest bot" (1:13). [1]
- Fair-play note: he repeats three times that using AI to play in Clash Royale is bannable ("Supercell is going to ban you if you use AI", 2:20, 2:36, 18:59). Our executor is meant for Training Camp, friendlies and bots only; the user should keep it away from ranked ladder. This is a risk statement from the video, not a verified policy.
- Not usable for exact exploit rules: there are no timings, tiles or card lists for the weak bots beyond the Elite Barbarians opening.

14. BrainDead, "100 Clash Royale Tips to Instantly Make You Better!" (about Oct 2025, long; I read the first 21:15 of the video, the practical tips; the rest is trivia)

## Topics 1 / 2 / 4: BrainDead 100 tips, practical part (about Oct 2025)
- **Goblin Cage vs Hog Rider: do NOT place it in the middle (the Hog outruns the Brawler and hits the tower); place it directly in the Hog's path so the Brawler gets a couple of hits.** (0:07 to 0:32) [N: Hypo "in line with the tower, not the middle" says the same; this is two sources in agreement, so the rule for our Cage vs Hog is solid] Compare Sleepy: against a Mega Knight the Cage is placed opposite lane, two tiles from the river. Different enemy, different spot.
- **Spear Goblins "bypass placement" for chip damage (not right at the bridge) lets the second goblin get a second hit (about 119 extra tower damage at max level).** (1:48 to 2:10) [1] Offence only; no tile number.
- **Do not leak elixir waiting to be second: if you must not play first, be ready to react to their first card very quickly.** (4:05 to 4:42) [X against Not Satoshi "Beat overleveled players" (let your elixir max out, wait for their move); agrees with Not Satoshi "never sit at 10". Two sources against one.]
- **Split-lane push: when your push is at the bridge, send something small and quick in the opposite lane so they lose focus.** (4:42 to 5:15) [N: Vlakx, Not Satoshi "pressure is not spending everything"]
- **Archers: split them (very back middle, or one each side at the bridge); Minion Horde: arrows kill it for a positive trade, split it in the back.** (7:54 to 8:50) [N: BrainDead 2024 round 1]
- **Pushing a slow tank: place the tank at the bridge and a faster card directly behind it; if the faster card is even one tile off to the side it passes the tank.** (8:58 to 9:17) [N: BrainDead 2024] For our Giant plus Spear Goblins / Knight.
- **Skeletons fully counter a lot including Mini P.E.K.K.A; throw them into any deck.** (9:24 to 9:59) [N]
- **Split Wall Breakers: Skeletons, Archers, Musketeer or a building in the MIDDLE of your side; and the free counter-push is then yours.** (12:11 to 12:43) [N: Hypo, Pixen]
- **Elixir count in practice: a Golem placed in the back means they have two elixir at most; if you have plenty, push the opposite lane with a high-pressure card; they must choose to defend or to build, and either way you profit.** (13:51 to 14:21) [N: repeated in four sources by now]
- **Skeleton Barrel: do not just wait for it to land and then log the Skeletons (about 200 death damage at max level hits the tower); distract it with a building or use Musketeer/Archers to kill it before it reaches the tower.** (14:29 to 14:54) [N: Hypo "air cards pop it early"] Our Archers/Musketeer qualify.
- **Do not fire Fireball/Lightning at the first value; wait until the troop is nearly out of range of the point that also hits the tower, a second troop often steps into the radius.** (14:54 to 15:26) [N: this is already in learned_from_videos from the 2024 BrainDead; confirms it].
- **Card weight: P.E.K.K.A and Golem are heavy and hard to push; the Bomber is light and can be tossed around; the Log pushes any card.** (6:07 to 6:23) [1]
- **Bandit coming at the tower: place the counter in range at just the right time so she does not dash onto it or onto the tower; unimportant against a Mini P.E.K.K.A.** (6:23 to 6:48) [1]
- **Flying machine (and any air unit): time the counter by its SHADOW, which tells you the tile it is on; when the shadow crosses the bridge, place the counter.** (1:00 to 1:23) [1] Useful because our recorder reads x/y of air units: use the unit's reported y, not its drawn position.

15. Orange Juice Gaming, "How to Pull/Lure/Aggro Units - Advanced Tech" (2016, 3:00; very old, kept only because it is the one video that defines pulling; low weight for anything numeric)

## Topic 1: the definition of a pull, Orange Juice (2016, low confidence on balance, the mechanics still hold)
- **Aggro: when your unit is planted near theirs, an exclamation mark appears and the enemy unit turns toward it. If your melee unit is much faster than theirs it will not pull.** (0:07 to 0:33) [1; matches Miyagi's sight-range 5.5 tiles]
- **Defend a pull for less elixir than the troop is worth; spend more only if you will counter-attack.** (0:33 to 0:45) [N]
- **First pull units should cost 3 or less; his favourites: Skeletons, melee Goblins, Archers, Spear Goblins.** Targets worth pulling: Knight, Mini P.E.K.K.A, P.E.K.K.A, Giant Skeleton, Prince, Dark Prince, Barbarians, Minions, Skeleton Army; also Golems, Giants, Hogs, Balloons. (0:45 to 1:28) [1, 2016 roster]
- **Three kinds: standard pull (lengthen the walk to the tower), chain pull (pull within range of both towers, into the next lane, or split the army between towers), kiting (grab attention and run away; "an aggressive defence that quickly turns into a counter-attack"; the troop can be made to do a full U-turn).** A 6-elixir pull stops a 10-elixir army. (1:28 to 2:52) [1]
- Still no pixel or tile figures.

## Not found despite searching (topic 1)
No transcript read gives exact tiles for Skeleton pulls of Cannon Cart, Battle Ram, Hog Rider, Giant, Ram Rider, Royal Giant, Mega Knight or P.E.K.K.A. What exists: Sleepy (Mega Knight: Cage two tiles from the river in the opposite lane; building four tiles from the river), Miyagi (squish Skeletons against the river on the far side, one extra tile into the opposite lane), Hypo/BrainDead (Cage in the Hog's path or in line with the tower, never the middle; building one tile across for Golem on the inside tile, one tile across for Lava Hound), Pixen Lab (already recorded: four tiles, centred). The placements are mostly shown on screen, which a transcript cannot give. No source says anything about "Cannon Cart" or "Royal Giant" being kited by Skeletons; Royal Giant is ranged so pulling fails (Hypo, Pixen comment).

## Topic 1 / 2: Skeleton interactions (ARCTO, Oct 1 2025)
The narration says "place here" over the video, so exact tiles are mostly NOT in the transcript. What is in words:
- Skeletons placed **in the middle (between the princess towers)** change many interactions; the video calls this "a crucial spot". (0:50) [1; agrees with Pixen Lab centre rule in learned_from_videos]
- Easy, no timing needed: Spirits (fire/ice/heal), Spear Goblins, Goblins, Bats, Skeletons, Barbarian Barrel, Ice Golem, Royal Delivery: just place Skeletons on top once the unit is in tower range. (0:16 to 1:04) [1]
- **Spear Goblins: let one spear hit the tower first, then place Skeletons on top.** (0:34) [1]
- Mini P.E.K.K.A is counterable with Skeletons but only if the opponent holds no spell (a Zap or Log kills them). (1:04 to 1:13) [N: BrainDead, Hypo in round 1 say the same]
- Slow-hitting units (Mega Minion, Phoenix, Inferno Dragon) are countered by Skeletons with no placement skill. (1:21) [N: Hypo]
- Wall Breakers: push them back slightly with the Skeletons so they take an extra hit before the wall breaker reaches the tower; timing and position both matter. (1:58) [N: Hypo]
- Musketeer: Skeletons hard-counter it, +3 elixir; the opponent rarely has time to react. (2:06) [1]
- Skeleton Army / Goblin Gang-type swarms: Skeletons supported by both towers beat them if placed exactly. (2:24) [1]
- Skeletons can **kite minions and Baby Dragon** away to the centre, or pull a Skeleton Barrel/Goblin Barrel into both towers. (3:04, 6:25) [1]
- Wizard: perfectly placed Skeletons give +4 elixir (6:34) [1]; Dark Prince: place so he must hit three times before reaching the tower (7:14) [1].
- Do not rely on exotic stops (Bandit, Ice Wizard, Bowler): "a single mistake and there goes 600 HP". (3:29 to 4:07) [1]
- Evo Skeleton tips (Full Tilt Gaming clip, 7:52): do not hold them for a perfect push, cycle them, do not always split them. Not relevant, we have no evolution.
- Caveat: the video uses the 2025 tower-troop meta (Cannoneer/Dagger Duchess tower troops change who beats what). Our game has a standard princess tower only.

## Topic 3 synthesis: defence into counter-push (assembled from the videos above; there was no dedicated video I could read)
- **Defend with the cheapest sufficient answer, let the tower take the tank's damage so your defender survives, then add support behind the survivor.** (Sweep 27:54, Not Satoshi round 5 "3-elixir defence becomes 6-elixir attack", Hypo 22 "once the Giant dies you counter-push") [N, five sources]
- **Elixir threshold for the survivor push:** sources give no number. Sweep: go when the opponent "spent six, has three in hand"; BrainDead and Ian: they are at most 2 after a Golem; Hypo and Sweep: counter-push with the tank only when the opponent has no answer in the lane. My reading, labelled as a rule of thumb and NOT a source figure: push when own elixir >= their estimated elixir + 3, or own elixir >= 8 with a survivor at the bridge. Needs live testing.
- **The tank goes in front of the survivors only when the opponent cannot pressure back** (Sweep 12:46; Ian77 round 3 "counter-push first, add the tank in front"). [N]
- **When they defend your push cheaply, do not follow with more troops into the same lane** (Sweep 4:23; Not Satoshi underlevelled 11:49; Sleepy 3:02). [N]
- **Defence first so they get no counter-push; "he fears giving a counter-push more than he wants to break through"** (Ian77 round 3). [N]

## Where sources disagree (flagged [X])
1. **Leaking elixir / waiting at 10.** Not Satoshi "Beat overleveled" (8:34): let it max out, wait for their move. BrainDead 100 tips (4:05) and Not Satoshi "Secret to never lose" (round 5): do not sit at 10, cycle a cheap card. Proposed resolution: play nothing for the first 20 to 30 seconds to see their first card (Innvader and Sweep also say the first minute is for information); after that do not sit at 10 with a cheap card in hand.
2. **Pulling with a spawner building (Goblin Cage).** Pixen Lab: four tiles from the river, centred (pure pull). Hypo and BrainDead: Cage directly in the Hog's path or in line with the tower; centre placement lets the Hog outrun the Brawler. Sleepy: against a Mega Knight put the Cage in the opposite lane two tiles from the river. Resolution: unit by unit; Hog in line, Mega Knight opposite lane and high.
3. **Giant at the bridge after each defence.** Sweep: the number one mistake; Not Satoshi underlevelled: small repeatable pushes; BrainDead: a lone Giant is fine in lower arenas. Not a real contradiction: bridge Giant only after an overspend or in low arenas.
4. **Heavy beatdown at low level.** Not Satoshi (overlevelled video, 7:47) says avoid Giant/Golem decks when underlevelled. Our deck is one. Nothing else disagrees; the other sources do not address levels. Single source against our deck.
5. **Counting.** Ian77 counts the cycle as "four cards played" (three with a champion); Not Satoshi underlevelled says "a three-card window". Treated as the same thing.
6. **Mini P.E.K.K.A vs Skeletons.** ARCTO, BrainDead, Hypo: Skeletons fully counter it if the opponent has no spell (Zap/Log). Not a contradiction, but the condition must be coded.

## Videos not read, and why
- Ian77 "I FAKED Being an AI in Clash Royale" (Nov 24 2026): opened, judged a skit from the title and thumbnail; transcript not read (my judgement, not verified).
- Mohamed Light "AI vs 4x CLASH ROYALE WORLD CHAMPION": not opened (time).
- Not read for time or because the title shows a different topic: tSuPot "Defense to Counterpush" (35 views), Hypo "Most Popular Pushes/Combos" (three videos), Abdod "How to Counter EVERY Card" (2026 version, 37 min; partly read in round 2), Ryley "Skeleton Army evolution immortal" (about evolutions), Surgical Goblin "How to count cycle", Ankiz "Counting Elixir", Leviathan "Count your opponent's cycle", BenTimm1 level-16-only account (gameplay, little teaching), Joppi "15 tips Cannon", SirTagCR "Cannon Cart spam", Orange Juice "How to use and counter Ram Rider" (2018), Vlakx "5 PRO Tips" and "Build your own deck" (already in round 4b), Not Satoshi "17 HIDDEN rules" and "19 UNWRITTEN rules (May 2026)" (likely repeat rounds 1 and 2).
- No technical failures: every video I opened had a transcript panel. The only problem was the stripped page in a background tab; a screenshot call after tabs_select made the page render.
- Searches for Pixen Lab, Boss, Morten and Abdod content on pulling or counting returned nothing usable; Ryley's top Skeleton result is an evolution trick.
- Transcript reliability: all are YouTube auto captions; card names are sometimes wrong ("expo" = Executioner or X-Bow in the Ian/Sweep videos, "Landing" = Lightning, "Earbs" = Elite Barbarians, "cantoner" = Cannoneer). I corrected only where the context was clear. Sweep's and the OJ/Sweep videos are the noisiest; their points are marked [1] unless a second source agrees.

## Rules to implement, ranked (data needed from the recorder in brackets)
Each rule is "when X then play Y". Rules 1 to 6 have two or more sources agreeing.
1. **Do not spend on a lone small attacker the tower can handle; defend a push with the cheapest sufficient card and let the tower tank.** [enemy unit type, count, hp percent, tower hp percent; already partly in advise.py] Sources: Not Satoshi x3, Sweep, Innvader.
2. **Punish a big spend: when the opponent's estimate is 3 elixir or less after a play of cost 4 or more in the back, put the cheapest pressure card in the OPPOSITE lane at once (Knight, Spear Goblins, Skeletons; the Giant needs 5+ and support), and add support when own elixir is 8 or more.** [opponent last card played and its x, opponent elixir estimate, own elixir, own hand] Sources: eight videos. Existing; check that it triggers on a Golem-class play via the estimate, not only on the drained state.
3. **A melee defender goes in the middle between the princess towers, not on top of the attacker; for a tank or Mega Knight use a mini tank (Knight, Mini P.E.K.K.A) in the middle.** [attacker x/y, our tower positions] Sources: Pixen, Sleepy, Not Satoshi underlevelled, Abdod, Hypo. Existing.
4. **Skeletons (1 elixir) are the first choice against Mini P.E.K.K.A, Musketeer, Spear Goblins, Wizard; do NOT use them when the opponent has shown Zap/Log/Arrows/Fireball and the card has had time to cycle back (4 other cards).** [opponent cards seen, count of plays since a spell was last seen, hand contains Skeletons] Sources: ARCTO, Hypo x2, BrainDead x2, Miyagi. Skeletons are also the Wall Breaker answer even when split (place in the middle).
5. **Track one or two key opponent cards (their Zap/Log/Inferno/building): after that card is played it is back when 4 other cards have been played (3 with a champion).** [opponent card id per play; the recorder must recognise enemy-placed cards, not only on-board units] Sources: Ian77 count, Miyagi, Not Satoshi x2, Vlakx.
6. **Do not send the Giant (or a big push) into a lane where a building or Inferno was seen and is alive, or while their tank killer (Mini P.E.K.K.A, P.E.K.K.A, Inferno Dragon) is believed in hand; play it in the other lane or cycle instead.** [enemy buildings on board by lane, last-seen cards] Sources: BrainDead win conditions, Abdod round 2, Hypo 22.
7. **Opening: in the first 20 to 30 seconds play nothing, or one cheap card, to see their first card; do not open with the Giant at full elixir unless up 3 elixir; afterwards do not leak at 10 for long.** [match time, own elixir, opponent plays so far] Sources: Sweep, OJ coaching, Innvader, BrainDead (Golem), Not Satoshi; conflict noted above. Existing: no Giant before 45 s.
8. **After a defence, send the surviving unit across with a support card behind it; add the Giant only when the opponent cannot pressure back (estimate low, no heavy card at the back).** [friendly survivors with position, opponent estimate] Sources: five. Partly existing.
9. **Goblin Cage against a Hog: directly in its path or in line with the tower (about four tiles from the river), never the centre; against a Mega Knight: opposite lane, two tiles from the river.** [enemy type and lane x] Sources: Hypo, BrainDead (Hog), Sleepy (Mega Knight). Pixel assumption: four tiles from the river is y about 499 per advise.py; two tiles about 447 (approximation on the same scale).
10. **Against a ranged Royal Giant: Mini P.E.K.K.A walking into range (not a building pull); Cage and Skeleton pulls do not work.** [enemy type] Sources: Hypo x2, Pixen comment.
11. **Mortar or X-Bow in their back: a tank card on the opposite side so it stays locked, then support anywhere; a building directly across kills a Mortar.** [enemy building type and x] Hypo x2, Hypo 50 tips.
12. **Against a Mega Knight: no stacked push; send the win condition alone or defend; go to the opposite lane when it is in the back.** [enemy type and lane] Sleepy, BrainDead.
13. **Low arenas (opponent plays a Giant at the bridge, spends all 10 elixir, uses Arrows at nothing): defend, let towers tank the Giant, counter with the Giant behind survivors; cycle tracking is not needed.** [arena or trophies if readable; otherwise the proxy is how often the opponent's estimate hits 0] Vlakx arenas, BrainDead. From about 5,000 trophies rule 5 matters; from about 10,000 decisions rather than elixir lead decide.
14. **Double elixir (from 2:00 and in overtime): stop exact counting, cycle cheap cards, push the lane opposite the last push in small steps; sitting at 10 is a leak.** [match time] Ian77 count, Not Satoshi, Vlakx, Sweep. Existing: Giant push threshold 8 elixir after 1:58.
15. **Fireball/Arrows wait until the troop is about to leave the tower-plus-troop radius; Arrows at once on a barrel or swarm approaching.** [enemy unit positions] BrainDead x2.
16. **Answer wall breakers and barrels early; ranged units (Musketeer, Archers) in the middle for split Wall Breakers.** BrainDead, Hypo.
17. **Air units: use the reported y position, not the sprite, to time a counter at the bridge.** BrainDead (single source).

## Unit-test scenarios (words: input state, expected play)
1. Opponent played a Golem at the back (cost 8) four seconds ago; own elixir 8; hand: Knight, Giant, Spear Goblins, Arrows. Expected: Knight or Spear Goblins in the lane opposite the Golem (Giant behind it only at 9 or more); not the Golem's lane; not Arrows.
2. Same, but own elixir 4 and hand Giant, Arrows, Minions, Archers. Expected: wait or cycle the cheapest card; no Giant.
3. A lone Mini P.E.K.K.A crosses in the left lane; hand: Skeletons, Knight, Archers; no opponent Zap/Log seen. Expected: Skeletons in the middle (x about 262, four tiles from the river), not on top of the attacker.
4. Same, but the opponent used Zap 6 seconds ago and has played one other card since. Expected: Knight or Archers in the middle, not Skeletons.
5. Enemy Hog Rider crosses in the right lane; hand: Goblin Cage, Knight, Arrows. Expected: Goblin Cage directly in the Hog's lane about four tiles from the river, not at the centre x of 262.
6. Enemy Mega Knight crosses in the left lane; hand: Goblin Cage, Knight, Giant. Expected: Knight in the middle; if the Cage is chosen it goes in the opposite (right) lane two tiles from the river; no Giant.
7. Enemy Royal Giant at the bridge; hand: Mini P.E.K.K.A, Cage, Skeletons. Expected: Mini P.E.K.K.A.
8. Enemy Battle Ram crosses; hand: Mini P.E.K.K.A, Arrows, Skeletons. Expected: Mini P.E.K.K.A (kills ram and Barbarians); not Arrows.
9. Enemy Wall Breakers split left and right; hand: Skeletons, Musketeer, Arrows. Expected: Arrows, or Skeletons/Musketeer in the middle; never a card on one side only.
10. Enemy Skeleton Barrel floats in the left lane; hand: Minions, Archers, Skeletons. Expected: Archers, Musketeer or Minions to kill the barrel early; not Skeletons before the barrel pops.
11. Our Giant plus Musketeer push is crossing in the right lane and the opponent just placed a Cannon in the right lane. Expected: no further cards into the right lane; the next pressure goes left.
12. Opponent plays a Skeleton Army onto our Giant; hand: Arrows, Knight. Expected: Arrows at once.
13. Our Knight survives at the bridge (hp above 50 percent), opponent estimate 3, own elixir 9, hand: Giant, Musketeer. Expected: Musketeer behind the Knight first; Giant only if own elixir is still 8 or more afterwards.
14. First 15 seconds, own elixir 10, opponent has played nothing. Expected: no play (or one card of cost 1 to 2); never the Giant.
15. Four other cards have been played since the opponent's Zap; hand: Skeletons, Archers vs enemy Spear Goblins. Expected: do not assume Skeletons are safe; prefer Archers.
16. Opponent places a lone Musketeer at the bridge with their estimate under 3. Expected: no emergency reply; opposite-lane pressure or chip instead.
17. Match time 2:30, own elixir 10, empty board, hand: Skeletons plus Giant. Expected: play the cheapest card to cycle, not the Giant alone.
18. Opponent estimate 0 after a Golem placed 3 s ago; our hand has Giant (5) and Arrows (3), own elixir 6. Expected: Giant in the opposite lane is allowed only with support to follow; the advisor then holds the next elixir for support.

## Honest limits
- Nothing here was tested in a match. All sources are auto captions of spoken commentary; where a tile or placement is shown only on screen the transcript has no number and I did not invent one.
- The tile-to-pixel conversion is my approximation (about 29 px per tile across the width; vertical scale taken from advise.py's own "four tiles = y 499" constant).
- Vlakx's arena trophy anchors come from one video and describe the 2026 ladder.
- The bot video concerns the game's AI opponent modes, not necessarily our Training Camp bot; I do not know which one the executor faces.
