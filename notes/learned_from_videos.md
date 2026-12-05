# What I learned from the videos (2026-11-25)

How this was gathered: I cannot hear audio. I read each video's transcript from YouTube's own transcript panel
(auto-generated English captions), plus the page text and comments. I also tried playing a video and sampling
frames; that worked but was too coarse to read cards, so the transcripts are the source. Nothing below was
verified in a match of ours; where a source is doubtful it says so.

## The five links
| Video | Date | Used? |
|---|---|---|
| Makarious is BACK (Clash Royale Pro Gameplay) | Dec 2018 | No. Seven years old, no captions, a different game. Frames show both players' hands and elixir, which is how a spectator view looks, but the meta is long gone. |
| 20 Clash Royale Card Placements Everyone Should Know (Pixen Lab) | Feb 6 2026 | Yes, the most useful one for placement. Caveat: top comments say several on-screen examples do not match the narration. |
| 13 Clash Royale Things You're Doing Wrong (BrainDead) | Aug 30 2024 | Yes for general principles; card references are 2024 era. |
| 30 Minutes of the Most PERFECT 2.6 Hog Cycle Gameplay (Ian77) | Nov 17 2026 | Partly. Live commentary on a Hog cycle deck, which we do not play; the general habits transfer. |
| Ian77 channel (602K subs, 2.8K videos) | current | Listed only. Titles are about top-ladder meta decks, none about starter-deck basics. |

## Placement rules (Pixen Lab, Feb 2026) that apply to our deck
- **Single-target melee (Mini P.E.K.K.A, Prince, Knight):** do not drop a decoy in front of it. Put a cheap unit in the
  middle between the two princess towers; the unit walks to the centre and both towers shoot it. Implemented in
  `advise.py` for a lone enemy Mini P.E.K.K.A (cheapest of Spear Goblins, Knight, Minions at x 262, y 499).
- **Building-pull placement:** four tiles from the river, centred between lanes, so a pulled Hog/Giant walks through
  both towers' range. We have no building in the deck; recorded for later. (The pinned comment says it does not work on
  Royal Giant, which is ranged.)
- **Kiting with a tank:** place the kiter at least two tiles back from the river, not on it, or a blind spot opens
  where no tower reaches (two top comments).
- **Ranged unit in the middle versus split wall breakers:** one ranged card centred kills both. Our Musketeer/Archers can do it.
- **Tank placement:** a tank in the corner rather than behind the king stops the opponent from kiting it with a far building.
- **King tower activation:** a decoy next to a princess tower makes a Firecracker's shrapnel hit the king tower; a
  Fisherman can pull a tank onto it. Not in our deck.
- Splash units (Royal Ghost, Mega Knight) kill a swarm placed around them: place the swarm far from them, not on them.

## Principles (BrainDead, 2024)
- Split Archers (back middle, or one each side near the bridge) so Arrows or Log cannot kill both; the opponent then has
  to answer two lanes.
- Skeletons fully counter a Mini P.E.K.K.A (cost 1). We do not have Skeletons; Spear Goblins are the nearest decoy.
- A slow tank can be pushed to the tower faster by placing a faster troop right behind it at the bridge; the faster
  troop must be lined up exactly or it passes the tank.
- Count the opponent's elixir roughly: a Golem placed at the back means they have at most about 2 left; push the
  opposite lane with a high-pressure card so they cannot defend and counter-push at once. Implemented: a drained opponent
  is pushed on the lane opposite their last play.
- Do not play Fireball or a big spell at the first value; wait until the troop is about to leave range, because a second
  troop often steps into the same radius.
- Bait: every spell has cards it counters badly; bring one or two cards that draw the opponent's spell first.

## Habits (Ian77, commentary on his Hog cycle play)
- Outcycle the opponent's key card; being a little aggressive early gave him a strong start.
- Count when the opponent is about to get their evolved card; it changes what is safe to play.
- Set up ranged units on the side opposite the opponent's push; do not over-spend elixir on one answer.
- Predict with spells only when sure; he takes a pre-Fireball on a spot he expects them to use.

## What this changed in the code
`advise.py`: centre-kite placement for a lone Mini P.E.K.K.A; opposite-lane push when the opponent looks drained.
`opponent.py`: reports the x of the opponent's last play. Both have tests.

## Not done, and why
- Frame-by-frame study of pro gameplay: the video is 640x360 and the board is small, so cards were unreadable at the
  sampling I could afford. A 1080p video, or exact timestamps to study, would make it worth doing.
- No tip here has been tested in a match of ours.


## Loop round 1 (2026-11-25, started 21:48): "24 PROVEN Rules" (Not Satoshi, Sep 26 2026, 16 min, read in full from the transcript)
Applies to our Giant beatdown deck and to what the first executor match got wrong:
1. **Do not defend everything.** A beatdown deck can let the tower take chip damage; spending 3 to 4 elixir to stop ~200 damage is a leak.
   -> advisor: a lone small unit is left to a princess tower at 70 percent or more.
2. **Never over-defend** (rule 15): check the unit's remaining health; the first card is often enough. -> support is added only against a Giant, a Mini P.E.K.K.A or a group of 3+.
3. **Punish a big spend** (rule 3): a slow reply to your play means they are low; the opposite lane is solid. -> already: opposite lane of their last play when drained.
4. **Pressure is not spending everything** (rule 14): one cheap card in the opposite lane forces a split; dumping 7 elixir does not. -> advisor: cheap card (Spear Goblins, Knight or Minions) in the other lane while their Giant builds up.
5. **Stagger units against spells** (rule 7): even a 2-3 tile difference changes spell value. -> supports are placed 35 px off the answer's column.
6. **A spell can be the win condition on a low tower** (rule 21). -> Arrows on an enemy princess tower at 8 percent or lower.
7. **Doing nothing is sometimes best, especially at the start** (rule 9) and **play the speed your deck wants** (rule 13): a beatdown deck should not match a cycle deck's pace.
8. Not coded yet: count the opponent's cycle (four cards) (rule 4); a surviving defender is free pressure, in double elixir (rule 6); the lowest tower is not always the best lane (rule 10); do not force the king-tower activation (rule 17); double elixir may change the plan (rule 18).


## Loop round 1b: "Why 97% of Players Get 1x Elixir Wrong" (MiyagiCR, Oct 9 2026, 6:52, top-500 cycle player; read in full)
He plays cycle, so the examples are cycle decks; the macro decisions transfer.
1. **Cycling 1-elixir cards is fine only while the opponent places nothing.** The moment they place a card, stop cycling and play
   something worthwhile (a response or pressure), because cheap cards just walk up and die. (0:00 to 1:34)
2. **Know what it costs to defend what they play in the back** (a clean defense, or a defense that leaves a counter-push). If you can
   respond cheaply, pressure the opposite lane; if not, defend normally and play safe. (2:06 to 3:35)
3. **Pressure that forces a choice:** two threats in two lanes, so they cannot afford to answer both. (2:38 to 3:03)
4. **Track their key defensive card** (he uses a Zap example): when it is out of cycle, you can break through. (3:35 to 4:31)
5. **When ahead in damage, improve your position and let the tower tank** rather than spend troops, to keep elixir value. (5:03 to 5:36)
6. Low-pressure cards in the back (Phoenix, Inferno Dragon, Mini P.E.K.K.A) can be defended cheaply, so going in on the other lane right then is good. (1:34, 5:03)
Applies to us: rule 1 argues against our executor spending the cheapest card at the cap while the opponent is active; rules 2 and 3 are
the double-lane and opposite-lane pressure already added; rule 4 needs opponent card tracking (not built).

## Process note (2026-11-25, loop)
Parallel agents each opened their own browser tab, and in those tabs YouTube served a stripped page (no description, no transcript
button), so two of the five agents returned nothing. The single tab I drive myself ("seed") renders fine. Videos are therefore read
one after another in that tab; agents are not used for browser reading.


## Loop round 2: six more videos (agents and the main tab)
**Not Satoshi, "The ONLY Clash Royale Video YOU NEED in 2026!" (Dec 10 2025)**: against a tank in the back, attack the opposite lane at once (a Golem leaves them
about 2 elixir, Lava Hound or E-Giant about 3); keep the single tank-killer (our Mini P.E.K.K.A) for the tank, not for swarms; defend low and centred so both towers
engage; after a defence, send the surviving troop across; against cycle decks defend with the cheapest cards (Knight, Spear Goblins); against bait keep the small spell for
the real win condition (version-dependent).
**Not Satoshi, "21 Unwritten Rules" (Dec 28 2025)**: ask "did I spend more or less than they did?" after every interaction; a defence that costs less than their push is a win; a
lone small attacker doing about 150 damage is not worth 4 elixir (beatdown especially); do not mirror their tempo, waiting is a play; state the reason before placing a card, and wait if
there is none; behind on tower HP, one double-elixir push can win a beatdown game.
**Vlakx, "How to COUNTER Every Deck Strategy" (Apr 14 2026)**, playing against: beatdown, punish the tank on the opposite lane, be aggressive in single elixir, keep a high-DPS tank killer;
cycle, defend cheap and counter-push survivors; bait, use troops not the small spell and save the spell for the barrel; siege, a Giant or Knight absorbs the building, pressure the other lane while
they set up; bridge spam, air troops (Minions) help, defend cheap and punish an over-commit in the other lane. Its "avoid the lane their defence is in" advice for control conflicts with a stable Giant
lane, so it is treated as unsure.
**Bowler Explains, "Defend Against Every Win Condition" (Jan 18 2026)**: Mini P.E.K.K.A is named as the counter to the big single targets (Royal Giant, Electro Giant), not swarms; kill the support behind a lone Giant and ignore the tank with cheap units (the agent's inference);
a small spell on a barrel or swarm must come promptly (this is exactly our "Arrows too late"); against bridge spam be patient, defend, take a small elixir lead, then push.
**Abdod, "How IMPORTANT Are THESE Card's Placement?" (Feb 14 2025)**: almost entirely attack placements for cards we do not have; the only transferable point is that the centre tile in front of the river draws both towers' fire.
**Abdod, "How to Counter EVERY Card" (about 2026, 37 min, relevant lines only)**: Minions are "air archers" with the same counters; Arrows are the best answer to small swarms (skeletons) because they are fast and cover area; Mini P.E.K.K.A
"gets fully screwed by swarms" and is the card named for Royal Giant; against a Hog Rider a middle building makes both towers target it; Musketeer is the main damage source and is played reactively on defence; the Giant's hardest counter is an Inferno Tower.
Not read: the other half of Abdod's counter table and the Hypo "50 tips" video (the first agent could not load the page; the Ian77 beatdown agent was still running).

## What changed in advise.py because of round 2
Melee answers are placed low and toward the middle (between the lane column and the centre, four tiles from the river) so both princess towers engage; that is the one placement rule every source agrees on.


## Loop round 3: Ian77, "I Won 44 Games in a Row with this BROKEN Electro Giant Deck" (Nov 21 2026, 27:46; read by an agent, auto-transcript, no exact elixir numbers)
A high-skill cycle-beatdown deck (Electro Giant, Bowler, Mother Witch, Evo Baby Dragon, Goblin Hut, Tornado, Lightning, Barbarian Barrel); the habits transfer, the cards mostly do not.
1. Be reactive in single elixir and wait for double unless the opponent never commits. (0:00)
2. Push the tank right after the opponent spends on a big card (mortar, cannon cart), asking whether they have enough left to answer. (0:00, 3:00)
3. Counter-push first, then add the tank in front; he rarely plays the tank alone or at the back. (5:05, 6:03)
4. Punish overspending at once ("he overspent"). (10:05, 11:00)
5. Alternate lanes: the next push goes in the opposite lane from the last. (14:02, 25:01)
6. Defend first so the opponent gets no counter-push; he fears giving a counter-push more than he wants to break through. (17:05)
7. Let weak plays go: an opponent Musketeer at the bridge is a free spell, not an emergency. (18:07)
8. Spells are cast for value, not reflex; he plays support low so one spell cannot catch everything. (14:02, 17:05)

## What changed in advise.py in round 3 (all with tests)
- A defence may cost up to what the opponent spent on its last play plus 2 (the first answer is always allowed; extra support is what is capped).
- No support is added when the attackers are already at half health or less (the tower and the first card finish them).
- A surviving friendly unit near the bridge triggers a Giant counter-push in that lane (needs 6 elixir).
- Pushes alternate lanes when the enemy towers are within 15 points of each other; an uneven pair overrides it. The executor keeps the last lane between calls.
- A drained opponent with no Giant in hand is punished with a cheap push (Knight, Minions, Musketeer, Archers or Spear Goblins) plus one support, in the lane opposite their last play.
Still not coded: tracking the opponent's cycle by card (needs recognising their cards), double-elixir plan changes, king-tower activation, waiting at the very start for a beatdown deck.


## Loop round 4a: Abdod, "Why Does EVERYONE Use Buildings Wrong?" (Sep 19 2026, 10 min; read by an agent)
No tile numbers in it: it is a strategy essay, so Pixen Lab's "four tiles from the river, centred" stays the only placement source for buildings.
- A building cannot be chased or sniped like a troop. (1:35)
- A building in the middle plus a cheap troop to keep Mini P.E.K.K.A off it defends for free. (1:02)
- Kiting: regular troops have a shorter sight range than win conditions; pulling a tank sideways also frees the other lane. (2:01 to 7:01)
- A misplaced building can be rescued by dropping a cheap troop that nudges the tank. (2:37)
- Do not try to cover every Hog with a building in a heavy deck: take one hit and counter-push. (8:05)
- For a beatdown deck a building adds little, EXCEPT the Goblin Cage, which he calls a building that can counter-push. (9:38)
Applied: the advisor uses the Goblin Cage only against a Giant or Hog Rider, never against swarms, and keeps Mini P.E.K.K.A for the counter-push.

## What else changed in advise.py (round 3b)
- Skeletons (1 elixir) are the first-choice decoy against a lone Mini P.E.K.K.A; Goblin Cage pulls a Giant to the middle; Giant pushes start at 8 elixir after 1:58 (double elixir) instead of 9.


## Loop round 4b (agents): Hypo, Innvader, Vlakx x2
**Innvader, "8 MUST KNOW Tips To STOP MAKING MISTAKES" (Oct 4 2025).** Save your counter card for their win condition: Arrows for swarms, Mini P.E.K.K.A for tanks (1:01 to 2:08). Do not spend a card just to do something (2:08). Take extra damage to keep your elixir lead; do not commit a late card to a unit that already hit the tower, for example a Musketeer sent at a 30 percent Valkyrie (3:35 to 4:37). Check what is in their hand before you play the win condition (4:37). Play support troops low and next to your tower, because a Musketeer played high is hit before she fights (7:07). Time the Giant when they cannot pressure back, so all your elixir goes into the push (8:32). If you cannot defend their push, ignoring it and pushing yourself is an option (0:00).
**Hypo Gaming, "50 Clash Royale Tips" (Sep 8 2026).** Melee defenders go central, not into the middle of a swarm (0:31); Skeletons split in the middle beat split Wall Breakers (0:31, 1:01) and kill an Inferno Dragon for no damage when placed behind it (3:32); play Mini P.E.K.K.A off-centre against a Miner (unsure which card the transcript means); upgrade the win condition card first (10:00); a building across from a Mortar tanks its shots (10:32).
**Vlakx, "5 PRO Tips for Every Deck Strategy" (Sep 27 2025).** Cycle your key counters first so they return sooner (4:03). When they play a 3+ elixir card in the back at about 10 elixir, send a cheap card down the opposite lane (5:01). Switch lanes even when ahead (5:31). Beatdown: play the tank when they waste 3+ elixir (7:38), defend a punish lightly with one cheap card (8:34), do not play the win condition if you cannot support it (9:32), and avoid a same-lane push against a heavier beatdown (9:03).
**Vlakx, "How to Build Your OWN Deck in 2026" (Jan 14 2026).** Template of eight slots: one tower destroyer, one tower defender (a building or a strong defensive troop, one building at most), one mini tank, one cheap distraction unit (Skeletons), two anti-air cards, two spells (one big, one small), average elixir 2.3 to 4.4 with Giant beatdown an accepted exception. Applied to the 11 cards the user owns, the template gives: Giant, Mini P.E.K.K.A (or Goblin Cage), Knight, Skeletons, Musketeer, Archers, Arrows, Fireball, about 3.4 elixir on average. That is the agent's application of his method, not his words.

## What changed in advise.py in round 4 (all with tests; 123 pass)
- Ranged and support cards go low next to the tower (y 535 and 525 in reference px), not forward.
- Mini P.E.K.K.A is kept for a typed tank: an unknown single unit now gets Knight, Musketeer or Archers first.
- A group of attackers that are all under 30 percent health is left to the tower (late cards are wasted) unless the tower is already hurt.
- After the opponent spends 4+ elixir in one lane, a cheap card goes down the other lane within 4 seconds, unless a Giant push or the drained rule applies.
## Deck recommendation (not applied: the user put menu work on hold)
Swap Minions for Fireball and Spear Goblins for Skeletons; keep the Goblin Cage out unless a building slot is wanted. 27 elixir over 8 cards, 3.4 average, the same as now. Needs the user's go-ahead and new card pictures for the recorder.


## Loop round 5 (agents): Ian77 defensive deck, Not Satoshi "Secret to never lose", Innvader "Beat any player"
Most of what these three say repeats earlier videos, which is itself a sign the useful ground is covered. New or sharper points:
- **Ian77, "Most DEFENSIVE Deck" (Nov 23 2026):** block the lane with a tanky unit first, then clear the push behind it (5:05); concede a bad trade on purpose and push the other lane (3:03 to 4:03); do not spend a spell on a unit that is already dying (3:03, 17:03); count the opponent's elixir after each defence and push when they are down (23:05); with a heavy hand, cycle a cheap card and wait for double elixir (22:00 to 23:05). His deck is Giant Skeleton / Graveyard, so only the principles transfer.
- **Not Satoshi, "Secret to never lose" (Oct 17 2025):** never sit at 10 elixir, cycle a cheap card instead (1:35); in overtime alternate lanes with small pushes (2:31); track only the key counters, then attack right after they use one (3:33); after a cheap defence put a support card behind the survivor, a 3-elixir defence becoming a 6-elixir attack (6:03); if they play slow, speed up with opposite-lane pressure, if they cycle fast, slow down and build one strong push (9:00).
- **Innvader, "8 tips to beat any player" (May 30 2025):** the first minute is for information, not pushing (1:30); ask after every defence whether you spent less than they did (3:06); rough elixir tracking is enough (3:33); change the push after two failures (7:32); a defender that survives beats Arrows against a Minion Horde when the tower is not threatened (4:36; partly in conflict with "Arrows early on clumps", so Arrows stay for clumps that threaten the tower).

## What changed in advise.py in round 5
- No Giant push in the first 45 s until the opponent has shown two plays; cheap cards at the cap instead.
- Without a Giant, a survivor at the bridge gets a Musketeer, Mini P.E.K.K.A, Archers or Knight behind it.
Not coded: change the push after two failures; overtime lane-jabbing; tracking the opponent's cards (needs card recognition for them).

## Replay of the won match (tools/replay.py)
The new advisor, given that match's recorded enemy positions, elixir and hand, would have played 23 cards (4.9 per minute) against the 65 plays (13.8 per minute) the old rules made.
Caveat: the replay cannot simulate saved-up elixir, so the real numbers will differ (elixir stays low in the log because the old executor spent it). It shows fewer, more targeted plays, not a result.
