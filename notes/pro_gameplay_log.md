# Pro gameplay log (2026-11-26)

Companion to `data/pro_gameplay_rules.json` (31 rules, video registry, micro tricks). IDs V01-V27 match the JSON.

## How this was read, and limits
- Source: YouTube auto-generated English transcripts, opened through the built-in browser's transcript panel. I cannot hear or see the
  video. Names and card names are garbled by the captions (Mohamed Light appears as Mohamd, Morten as Morton, Mugi as Mooi).
- Decks are inferred from what the commentators say, not from on-screen cards. Elixir numbers are almost never spoken; where they are, they are
  commentators reading the spectator display. "Their elixir estimate" in the brief could therefore only be filled in a few places.
- Videos V01-V12 were read in full. V13-V26 (and V27) were read as the lines that contain decision words (elixir, cycle, king, lane, bait,
  predict, spell names and similar), capped near 7-12k characters, so they are partial; coverage is given per video. V23, V24 and V25 are
  long streams of which I read only the first 14, 26 and 22 percent.
- 26 independent videos were read. V27 is a re-upload of V02's broadcast and is not counted. X01 (Sandbox vs Midnight) had no transcript control.
- Pro decks use evolutions, heroes and champions we do not own. Each rule in the JSON says whether it applies at arena 1-3 and how to adapt.
- Nothing here was tested in a match of ours.

Format per entry: situation, play, timing, reason, result. "t" is the video timestamp.

---

## Official CRL 2026 World Finals (Shanghai, Nov 6-9 2026) and CRL monthly finals

### V01 Mohamed Light vs SK Morten, upper semifinal (Nov 9 2026, 8:44), full
https://www.youtube.com/watch?v=85ivLqef_D0. Decks as described by the commentators: Mohamed Light Minion Giant, Evo Ice Wizard, Fireball, a Ronin-type champion;
Morten bridge spam (Evo Battle Ram, Hero Barbarian Barrel, Furnace, Lumberjack), Evo Archers and Minion Giant plus Mega Knight in game 2.
- Game 1, t 2:06-3:08: Morten spends Arrows early on an evolved Minion Horde and eats a lot of damage. Commentators call it the first big mistake; the better play was to hold
  Arrows and let the rage and defenders do it. Result: the lead swings to Mohamed Light.
- t 3:50-4:13: Ice Wizard ability used on a big push at 3 to 4 elixir; "a push that looked massive got stopped". Reason: a precise ability beats a spell cast too early.
- t 4:30-5:18: final 45 s. Morten throws Fireball then Arrows on the tower; Mohamed Light wins by 29 HP. Reason: spell on tower is the tiebreaker in the last minute.
- Game 2, t 7:05-7:26: Mega Knight held; Morten's ability does not go off; Mohamed Light's Miner goes inside and takes a tower about 2 minutes in. Set 2-0 Mohamed Light.

### V02 Mohamed Light vs CAL Pedro, Grand Final (Nov 9 2026, 47 min), full
https://www.youtube.com/watch?v=h3xKF0jhaXg. The video holds the end of the first set (Pedro beats Mohamed Light, forcing a bracket reset) and the whole reset set; Mohamed Light wins
the last game and becomes four-time world champion (46:03). Which game is which is hard to follow from the captions; the times are what matter.
Decks named: Pedro Skeleton Barrel/Dark Prince/Cannon/Valkyrie bait, bridge spam, Monk deck, Drill and Golem/E-Barbs; Mohamed Light Minion Giant, Little Prince Miner, Royal Hogs, Golden Knight.
- t 5:46: "It all started with baiting out that Delivery at the bridge", then Pedro's back-to-back hero Valkyrie abilities (Pedro wins that game).
- t 14:13-14:37: commentators: against a rocket-cycle opponent, stay aggressive so he cannot freely cycle. t 15:00: Pedro ignores a Miner because of the Valkyrie ability;
  dropping Skeletons earlier would let the Valkyrie through.
- t 17:45-19:51 (a Royal Hogs game): Pedro splits his Hogs; commentators: if you do not split them when the Mega Knight and Golden Knight are in cycle you get the same
  problem as at the start. t 20:37: Hogs in the opposite lane after Pedro invested elsewhere. t 20:56: "nice king tower activation, you got to get a bomb tower down".
  Result: Pedro wins that game (late Lumberjack) and forces the reset.
- Reset set, game 1, t 22:46-24:10: Pedro plays Golem with E-Barbs; Mohamed Light answers with Lightning plus Delivery while ahead three elixir; commentators say Pedro should
  sack the tower and trade. Mohamed Light wins.
- Game 2, t 29:45: "tower HP is a resource": Pedro lets one tower take the damage and wins by the skin of his teeth (29:18).
- Game 3, t 33:20-35:21: Mohamed Light switches lane because he dislikes the macro matchup; Pedro is off offense for about a minute; commentators: "what a switch by Mo". Mohamed Light wins.
- Game 4, t 36:02-36:22: Pedro's Log is out of cycle, so Mohamed Light goes aggressive at the bridge. Pedro wins this game (2-2).
- Game 5, t 41:09-45:53: Pedro opens Hog EQ-style bait; an Earthquake, Evo Cannon and Princess appear (who plays which is unclear in the captions) and Mohamed Light pulls away in the last minute. Mohamed Light wins.

### V03 Mohamed Light vs Vitor75, round 2 (Nov 6 2026, 10:45), full
https://www.youtube.com/watch?v=qTTnHV0TfBw. Decks named: Mohamed Light Royal Hogs/Ice Wizard (hero)/Lightning, then Miner and Hero Valkyrie; Vitor75 Goblin Stein, Evo Tesla, Royal Ghost, Evo Archers, Mortar.
- t 1:03-1:17: Royal Hogs split at the bridge then Ice Wizard up top. Commentators: he plays Royal Hogs in game 1 in 26 percent of his matches.
- t 3:08-3:46: Lightning plus one Spear Goblin at the tower; commentators: Vitor misplaces the Tesla by one or two tiles, which is enough against Mohamed Light.
- t 5:55-6:31: Mohamed Light patient: one Cannon, Miner at the back of the tower; Vitor lets that go.
- t 9:30: Miner gets chip on the tower while the opponent thought it would go on the Mortar. t 10:13: Mohamed Light "just has to not make a mistake" for the last 20 s.
- Result 2-0.

### V04 CAL Sub vs Mugi, lower bracket (Nov 7 2026, 13:22), full
https://www.youtube.com/watch?v=Hp4ar0mOvDE. Decks: Sub Phoenix Royal Giant/Evo Mortar/Cannon Cart and Rune Giant Miner; Mugi Minion Horde/Valkyrie/Inferno.
- Game 1, t 1:57-2:47: Mugi misses Arrows and wakes his own king ("second spell missed today"). Commentators: having the enemy king active is a blessing; Sub
  immediately attacks.
- t 6:02-6:22: Delivery plus Poison make the Minion Horde almost useless; Mugi has to split it over the middle.
- t 7:49-8:02: Sub's predictive Cannon, "tracking the cycle". t 13:22: seventh card out is Drill because he is locked into the matchup.
- t 11:24-12:25: Fire Spirit kites the Inferno Dragon; t 12:35 early cycled Tesla because Mugi is committed to one lane with little time left.
- Result: Sub wins 2-1 in a best of 3 (Mugi mistakes).

### V10 Clown vs SK Morten, round 1 (Nov 6 2026, 13:05), full
https://www.youtube.com/watch?v=jBUbwKIPWdY. Decks: Clown Minion Giant, Evo Bats; Morten Miner Rune Giant, then Graveyard, then Golem E-Barbs.
- Game 1, t 1:04-1:20: "kind of a poor cycle for Morten at the very beginning". t 2:46: opposite-lane set-up. t 3:04-3:11: pros swap between playing behind the
  crown tower and in front of it for the same card.
- t 4:21-4:39: Miner catches by Clown are on point because the Miner has to land near the Rune Giant; final minute all-in with Bats, Knight and Minion
  Giant. Result: Morten steals it by 180 HP.
- Game 3, t 10:48-12:46: Morten opens Golem plus three Musketeers; commentators note it is the bridge-spam variant. Result: Morten wins.

### V11 SK Morten vs CAL Sub, round 2 (Nov 6 2026, 14:32), read to 14:27
https://www.youtube.com/watch?v=dfL_6JOOCDw. Decks named: Sub Phoenix, Royal Giant, Little Prince, Miner Rune Giant; Morten Evo Inferno Dragon, Goblin Cage, then Bait with Mega Knight in game 2, Miner Rune Giant in game 3.
- Game 2, t 6:26-6:47: Morten places Log a bit higher than usual with a Berserker behind to protect the tower. t 8:34-9:15: Mega Knight tanks for the Minion Giant ("turn the Minion Giant from a tank
  win condition into one that is being tanked for"). Morten wins.
- Game 3, t 12:05: "sometimes you are not even looking for troops to hit the tower, just weird interactions". t 13:41: Sub keeps catching Miners because the Miner lands in the same
  spot. t 14:08: Lightning cycle directly on tower, 5 s left, not enough time. Morten wins the set (Sub won game 1).

### V12 Mugi vs Hermit, round 1 (Nov 6 2026, 13:03), full
https://www.youtube.com/watch?v=PuHR-ouAO0Q. Decks named: Royal Hogs, Royal Ghost, Hero Berserker, Minion Giant Miner, Mega Knight, Golden Knight, Mother Witch (both sides); Golem, Monk, Night Witch (Hermit, game 3).
- Game 1, t 3:14-4:46: Royal Ghost placed up high in the corner so the Furnace stays alive; Hermit spends elixir in the wrong lane. Mugi wins.
- Game 2, t 6:57-7:19: Mugi defends a Mega Knight plus Golden Knight push at the bridge with no elixir left; commentators call it "otherworldly". t 9:29-9:47: the Mother Witch gets the last laugh and
  Hermit wins by about 500 HP.
- Game 3, t 10:49-12:48: Hermit opens Golem, then Monk and Night Witch; Mugi cannot defend (Night Witch undefended 12:26); Hermit predicts the Goblins with the Bomber (12:10). Hermit wins the set.

### V16 Mohamed Light vs JorZ, round 1 (Nov 6 2026, 13:52), filtered to 13:28
https://www.youtube.com/watch?v=P_bzf5hydrI. Decks named: Mohamed Light Minion Giant, Little Prince, Miner, Inferno, Cannon, Royal Hogs; JorZ Evo Battle Ram, Heal Spirit, Lightning.
- Game 1, t 1:09-3:12: Mohamed Light's Rune Giant on tower; JorZ has three elixir and nothing to answer (1:19). Mohamed Light wins quickly.
- Game 2, t 4:31: commentators: Mohamed Light should have waited for Delivery because JorZ held Log; t 5:24: pre-Log on the ability moment; JorZ evens the set.
- Game 3, t 10:31-13:13: Mohamed Light puts four Royal Hogs in one lane against a Wizard, which the commentators accept because it is Mo; later he splits them and sets up pressure in several lanes.
  Mohamed Light wins (sigh of relief, 13:28).

### V17 Midnight vs Mugi, lower bracket (Nov 7 2026, 15:36), filtered to 15:01
https://www.youtube.com/watch?v=Zwo2ZqgGLeY. Cards named: Battle Ram, Bowler, Zappies, Mother Witch, Royal Hogs, Minion Giant, Mega Knight, Ronin, Archer Queen, Giant Skeleton. Winner not stated in the lines I read.
- t 1:16: Battle Ram kites the Bowler. t 10:23: Mugi controls that game, "never getting ahead of himself". t 13:01-13:09: Mugi changes lane to split Midnight's elixir when already ahead.
  t 13:49: commentator: play the Ronin whenever it is in hand.

### V18 Woo vs Adriel, lower bracket (Nov 7 2026, 15:44), filtered to 14:24
https://www.youtube.com/watch?v=VjM2vJdfMF4. Decks named: Adriel Phoenix/Electro Wizard/Royal Giant and Royal Hogs; Woo bait with Mortar. The set went to a third game where Adriel is dominating at 14:24.
- t 1:29: had Woo's Miner been 2 s later, Adriel would have had the elixir for the ability. t 2:16: Woo down about 1.5 elixir; Adriel takes the chip.
- t 4:42: Woo, the lower tower, just defends until a good opportunity. t 5:01: Adriel plays Lumberjack first to bait the ability, then Electro Wizard.
- t 7:41-7:59: commentator: hover the Delivery at the bridge, one tile down for a margin. t 8:42: Adriel does not overspend dropping his Hut. t 11:50: placing a whole tile off the tower line is "too tricky".
- t 14:16: pile-up at the bridge baits out the Log, then the Barrel goes in.

### V19 Mugi vs Dominik, August Grand Final (Aug 23 2026, 21:56), filtered to 18:43
https://www.youtube.com/watch?v=Q-qQCMSuXl0. Decks named: Golem/Night Witch/Hero Valkyrie, Monk/Royal Giant/Fisherman, Hog Rider/Mighty Miner, Giant Skeleton Graveyard with Mother Witch, bridge spam with Battle Ram/Zappies.
- t 1:22-1:37: a tower trade in opposite lanes is called possibly the best play ("single-tower situation"). t 2:29: "Golem or Valkyrie in the pocket" after a tower falls.
- t 3:05, 7:04: Fisherman pull at the bridge. t 5:01: opponent has 10 elixir in the tank to defend. t 5:31: Fireball only after the Wizard has connected.
- t 14:34-14:47: with a heavy deck the goal is to reach double elixir without losing a tower. t 15:13: placement closer to the Giant Skeleton so the Mortar splashes.

### V20 JorZ vs Ryley, lower bracket (Nov 7 2026, 10:28), filtered to 10:19
https://www.youtube.com/watch?v=y4nuSD7Z1RI. Decks named: JorZ Minion Giant, Goblin Stein, Ice Wizard, Bomb Tower; Ryley Royal Ghost, Berserker, Fireball, Evo Drill, Evo Snowball.
- t 4:23-4:42: JorZ defends and takes Fireball value where he can. t 7:20: Evo Drill on the outside tile instead of the usual front tile. t 8:26: Ryley has to overspend (Skeletons, Berserker, Log).
  t 9:44: bridge Bomb Tower stops the push; at 9:52 Ryley is still looking for his first game win.

### V21 Mohamed Light vs Sandbox, April monthly final (Apr 26 2026, 23:12), filtered to 19:22
https://www.youtube.com/watch?v=VWnvGXW563U. Decks named: Mohamed Light Giant Skeleton/Balloon, then Hog hyperbait; Sandbox Graveyard and Royal Giant. Set result not stated in the lines read.
- t 2:43: once the king tower is active it is much harder for a Graveyard to do damage. t 6:14-6:37: wall-breaker placement called "next level". t 6:54: a second Bomb Tower decides a pressure
  situation. t 7:38: baiting out the Lightning.

### V22 Ryley vs Mugi, May monthly final (May 24 2026, 10:40), filtered to 10:30
https://www.youtube.com/watch?v=fGHQv1LNTFo. Game 1: Mugi Furnace/Graveyard/Poison/Miner vs Ryley Evo Mega Knight/Tesla/Magic Archer. Game 2: Ryley Three Musketeers vs Mugi Rocket cycle. Mugi controls the pace (title).
- t 2:21: Tesla behind for the graveyard defence. t 7:49-8:20: Mugi rockets the two Musketeers every time; "the proper way". t 9:04-9:18: Ryley moves the 3M higher, which changes the elixir timing.

### V26 CAL Pedro vs Woo, round 1 (Nov 6 2026, 11:51), filtered to 11:43
https://www.youtube.com/watch?v=CSpNlVJ_WV8. Decks named: Pedro Miner, Little Prince, Evo Cannon, Bats, Drill, Evo Dragon; Woo Goblin Barrel, Evo Snowball, Rascals, Dark Prince bridge spam.
- t 1:37-1:46: pros control the pace; underdogs try to. t 2:31: Woo tries "if I cannot defend I at least take your tower"; Pedro wins that game (1-0 at 3:10).
- t 3:10: "you can give up damage as long as you take the opponent's tower". t 5:13: Miner on the inside tile was a mistake; the outside tile is better.
- t 9:41: never always activate the ability no matter what. t 11:04: Pedro gets a "huge gash" in game 3; the set winner is not stated in the lines read.

---

## Top-ladder creators and pro-vs-pro sets

### V05 Ian77, "I Got Ultimate Champion with a 95% WIN Rate" (Nov 9 2026, 28:23), full
https://www.youtube.com/watch?v=gUiSduny_6w. Deck: Hog Earthquake (Hog Rider, Earthquake, Mighty Miner, Evo Firecracker, Evo Tesla, Barbarian Barrel, Electro Spirit).
- t 1:30-1:38, 3:04-3:27: placement. He places Firecracker up high so it gets one hit before a Fireball, which was "the difference between defending and not".
- t 1:03-1:10: Earthquake instead of Evo Firecracker on half-health Zappies. t 2:03-2:10: not Hogging a lane where it would feed Evo E-Barbs; goes opposite lane.
- t 5:18-5:27: opponent's cycle is "cooked", so Hog plus Firecracker. t 7:04: patience is the key of the match.
- t 10:35: up in damage, lets the Skeleton Barrel go. t 13:39-16:33: king activation in the bad Goblin Drill/Tornado matchup helps. t 22:39: no Goblin Gang in cycle, Hog hits.
- t 12:56-14:05: Tesla up high as a bridge block that Tornado cannot move. Result: at least five wins shown (one narrow, 36 HP); the last game is unfinished at 28:14.

### V06 Specter, "HOW I WIN HARD MATCHUPS on TOP LADDER with GOLEM!" (May 26 2026, 22:24), full
https://www.youtube.com/watch?v=yPSIzFwraBs. Deck: Golem Night Witch Hero Mega Minion. Rambling captions; limited use.
- t 0:28-0:44: Golem in the lane opposite the opponent's Drill because the Bomber can defend the other lane. t 11:21-11:36: a tower trade against a Royal Giant is acceptable.
  t 16:17: Golem in the pocket.

### V07 Surgical Goblin vs Mohamed Light, best of 5 (Sep 16 2026, 17:08), full
https://www.youtube.com/watch?v=oa4HleEXfI4. Mohamed Light changes deck each game (Minion Giant/Baby Dragon/Ice Wizard, a Mighty Miner Hog EQ deck, 2.6 Hog Cycle, a Musketeer Giant Skeleton Zappies deck); Surgical Goblin Royal Giant, then Mortar.
- t 3:09-3:16: Mohamed Light's counter-push after a cheap defence is too strong to hold. t 3:45: Surgical Goblin says a Royal Giant deck copied from a Lucas stream was the wrong pick.
- t 9:25-9:34: Mohamed Light knew he would play Phoenix and sniped it; he predicts Skeletons from a Bandit with Zap. t 13:04-13:11: Mohamed Light used Minion Giant in 3 of 4 games.
  Result: 0-3 in the set, then a bonus game won by Surgical Goblin (16:40).

### V08 Tyler, "2.6 Hog Cycle Gameplay Chill Enough to Watch All Day" (Nov 19 2026, 13:19), full
https://www.youtube.com/watch?v=tL52EYppR3o. Deck: 2.6 Hog Cycle, plays against Balloon and other decks. Mostly banter.
- t 1:16: kite the Lumberjack. t 3:39: Cannon pulls the Balloon back, then Hog. t 6:47: cycling spells. Result: 3-0. Low value.

### V09 B-rad, "How one burpy stud got me Top 20 in the world" (Sep 13 2026, 14:55), full
https://www.youtube.com/watch?v=Kw5qiXwBqL4. Deck: Void/Musketeer. Only exclamations; no usable reasoning. Read, not used for any rule.

### V13 Morten, "The #1 Deck in Clash Royale is DESTROYING Everyone!" (Nov 1 2026, 24:31), filtered to 19:05
https://www.youtube.com/watch?v=tljlvFV1MMY. Deck: Graveyard, Poison, Evo Furnace, Knight, Skeletons and a hero (the name is garbled by the captions).
- t 1:41: do not underestimate chip in single elixir; early king activation is important. t 2:11: Graveyard on the Evo Tesla to bait it out.
- t 3:40-3:49: opponent overspends, so the next Furnace goes down at once. t 3:58: opponent has no Baron Barrel, so he answers low. t 4:22-4:30: if you are only 300-400
  damage behind in single elixir you are winning in triple.
- t 15:03: the sentry between Ice, the Hut and the Skeletons is zap bait. t 18:03: switching lanes.

### V14 Surgical Goblin, "MY NEW MAIN DECK BEATS THE BEST PLAYERS IN CLASH ROYALE!" (Nov 24 2026, 27:12), filtered to 13:29
https://www.youtube.com/watch?v=b8s227zydNI. Deck: Mortar, Mother Witch, Minion Horde, Miner, Bowler, Arrows.
- t 1:24, 8:25: Minion Horde is hard to answer for a deck with no big spell; Arrows. t 4:42: "beautiful counter push" after a Goblin Gang defence.
- t 10:03: 71 HP game. t 10:24: a hero Valkyrie ability kills the double Mother Witch.

### V15 Ian77 vs Mugi, best of 9 practice (Oct 3 2025, 31:04), filtered to 18:03
https://www.youtube.com/watch?v=DC7M9pHeY0E. Decks: Miner Rocket, Goblin Drill, Golem Evo Witch etc.
- t 1:11: Miner Rocket in single elixir after the opponent spent a lot. t 12:53: Log at the right moment skips the first Hog hit while the king activates. t 13:33: a
  Fisherman saved a lost defence.

### V23 Ian77, "1 Hour of the Most GOATED Hog EQ Gameplay" (Nov 22 2026, 60:04), filtered to 8:41 (14 percent)
https://www.youtube.com/watch?v=7Qrqzwrcnq4. Deck: Hog Earthquake with Log, Tesla.
- t 0:25-0:41: why Log: kills Hero Ice Wizard abilities low, resets Evo Battle Ram, counters log bait. t 0:47-1:03: Hog in the other lane forces Zappies to wake the king.
  t 2:07: careful with Hogs in single elixir; easy to overspend. t 3:02: get the Firecracker down early so it shoots the Recruits before a Fireball.
- t 8:08: opponent's NATO is not back in cycle.

### V24 Ian77 vs Mohamed Light, "GRUDGE Match" (Oct 12 2025, 37:25), filtered to 9:50 (26 percent)
https://www.youtube.com/watch?v=V0dYv-dAJbE. Decks: Ian77 Goblin Drill/Furnace, then Log Bait with Cannon and Mortar, then Golem Lightning; Mohamed Light Skeleton King/Lava Hound/Mortar.
- t 0:30: first minute: see what he runs before committing. t 6:09-7:51: Rocket the Mortar rather than take chances. t 7:33: Ice Spirit resets the Mortar.
- t 8:56: Golem Lightning played passive until double elixir. t 9:42: E-Wizard resets Golden Knight's dash. t 13:41: same lane in that matchup.

### V25 Orange Juice with Sweep, "Pro Player Coaches Me (Beatdown)" (Sep 23 2025, 49:37), filtered to 10:42 (22 percent)
https://www.youtube.com/watch?v=6y4pySWFhZQ. Deck: Goblin Giant/Furnace/Prince beatdown.
- t 1:02: be passive, do not leak. t 2:27: Minions bait the Arrows. t 3:37-3:44: keep troops alive, elixir on the board. t 4:21: the first minute is for learning what the
  opponent plays. t 5:07: switch lanes to go from full health to full health. t 7:13: Prince beats Machine against Goblin Giant; "great counter punch".
  t 7:38: elixir on the board beats elixir in hand. t 9:13: up a tower, defend.

### V27 Mohamed Light, "I BECAME 4X WORLD CHAMPION OF CLASH ROYALE" (Nov 8 2026)
Re-upload of the V02 broadcast; read as filtered lines only. Not counted as independent.

### X01 Sandbox vs Midnight (Nov 6 2026): no transcript control appeared on the page, not read.

---

## What is not covered
- Candidates seen in search but not opened: more CRL matches (Ryley vs Vitor75, Midnight vs Sandbox, Viiper vs Sub, Hermit vs Viiper, the full day broadcasts of 5 to 7 hours),
  Boss CR and Sweep ladder streams (2 to 4 hour streams), Mohamed Light ladder videos, Surgical Goblin ladder videos, Morten's other deck videos.
- No audio or on-screen cards, so no card-by-card play-by-play with tile coordinates exists for any video.
