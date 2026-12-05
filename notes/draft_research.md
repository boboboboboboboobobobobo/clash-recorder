# Triple Draft / Mega Draft / Draft Challenge research

Researched 2026-11-26 (today's date in this project). Method: web search + page fetches (trophycoach.com, lootbar.gg,
highgroundgaming.com, royaletracker.gg, sportskeeda, gamezebo) and four YouTube auto-transcripts read in the built-in browser
(Ian77, Ryley, MOLT, Sweaty Clash). Wiki/fandom, RoyaleAPI blog, Supercell pages, Namu wiki and sportskeeda returned 402/403/405 and could
not be read; Orange Juice, Mohamed Light, Jack, Sweep, Hypo, Tilt were not found in the search results for this topic and were NOT read.
Nothing here was tested in a live draft. Confidence: H = two or more independent sources agree, M = one decent source, L = one weak/conflicting source or my own inference.

## 1. Rules

| # | Finding | Source (date) | Conf |
|---|---|---|---|
| R1 | Triple Draft: you build the 8-card deck with 8 sequential picks; each pick shows 3 cards, you take 1. (24 cards seen in total.) | trophycoach league guide (Apr 2026), trophycoach mode page (Aug 2026), lootbar (2026-05-04), sportskeeda, gamezebo (Oct 2019) | H |
| R2 | Picks are final: no rerolls, no swaps. Each match starts with a fresh draft; decks do not carry over. | trophycoach league guide | M |
| R3 | You can SEE the 3 cards your opponent is choosing from; only their actual pick is hidden. | gamezebo (Oct 2019), trophycoach league guide, Ryley ("I know what they could possibly have, but I know what they can't have"), Ian77 ("I'll take the pump because he's not going to have Earthquake") | M |
| R4 | Offers are INDEPENDENT per player (different 3 cards each). CONFLICT: lootbar (2026-05-04) claims 12 shared cards with alternating picks and a best-of-3 with the same 8 cards. That description matches Mega Draft/older Draft, not Triple Draft, and contradicts the other four sources. | trophycoach mode page says "different options"; lootbar contradicts | M for independent, L for shared |
| R5 | Never offered in Triple Draft: Mirror, Clone, Three Musketeers, Giant Skeleton, all Champions. | trophycoach league guide (Apr 2026) | M |
| R6 | Each draft guarantees at least 2 air-targeting cards. | trophycoach league guide | M |
| R7 | The game labels some cards as win conditions (Ian77: Mega Knight counts as one, Miner counts only as a "secondary" win condition, so picking Miner can force a "dual win condition" deck). Used by the game's offer generator, probably to guarantee a win condition shows up. | Ian77 transcript (about Apr 2026) | L |
| R8 | Levels: draft cards are "scaled to a tournament standard" so both players are equal; levels do not matter in the pick. Exact level (tournament standard is normally 11 in the tournament mode; Mega Draft caps at 11) not confirmed for Triple Draft. | trophycoach league guide, trophycoach modes page (Mega Draft capped 11) | M that levels are equal, L for the number |
| R9 | Elixir: normal rules (10 max, 1 per 2.8 s, double/triple in the usual last minutes). No source says anything different. | no source, assumption | L |
| R10 | Mega Draft (global tournament, Aug 24-29 2026): 36-card shared pool, 10 second pick timer, Tower Troops/Evolutions/Heroes excluded, levels capped at 11. Alternating picks from the shared pool. Draft Challenge (old, pick 1-of-4 alternating): not covered by any page I could read. Chaos Mega Draft stats are on royaletracker. | trophycoach modes page; highgroundgaming Mega Draft (2024); royaletracker (2026-09-28) | M |
| R11 | Hero forms exist in Triple Draft; evolution slots exist in the League version (post Apr 27 2026 nerfs mentioned for Wall Breakers/Royal Ghost evolutions). | trophycoach league guide | L |
| R12 | Triple Draft League: Apr 17-26 2026 with a global leaderboard (top-100 about 80-120 matches in 10 days, estimate). A C.H.A.O.S Triple Draft variant: Aug 17-Sep 7 2026. Old Triple Draft challenge reward example: 4000 gold first win, 80 banner tokens second win (old event, not current). Current reward tiers: not found. | trophycoach, playnews, sportskeeda | L-M |
| R13 | How it ends: normal 1v1 match, 3 minutes + 1 minute overtime, then sudden death/tiebreaker rules as usual; no source contradicts this. Challenge format (Mega Draft): 12 wins max, elimination after 3 losses, 50 gems entry (a guide, 2024-25). | highgroundgaming Mega Draft (2024) | L |

Practical reading for a bot: assume independent offers, equal levels, 8 picks, opponent offers visible, opponent picks hidden. `draft.choose_pick(shared_offers=...)` supports the shared-pool variant if the screen shows it.

## 2. Winning heuristics (each with source and confidence)

1. Take a win condition early: picks 1-2. Tier A: Hog Rider, Royal Giant, Goblin Drill, X-Bow, Mortar, Miner; B: Giant, Electro Giant, Balloon, Lava Hound, Battle Ram, Graveyard; C: Goblin Barrel, Wall Breakers, Royal Hogs, Skeleton Barrel. (trophycoach Apr 2026; lootbar May 2026 agrees "lock in a win condition, do not open with support"). Threats first, build around them (highgroundgaming 2025-05). M-H.
2. Order after that: pick 3-4 a mini tank (Knight, Valkyrie, Mini PEKKA, Ice Golem, Mega Minion) and a small spell (Log, Arrows, Fireball, Zap); 5-6 defence building (unless the win condition is one) plus a support troop; 7-8 gap filling: air defence, swarm clear, cycle. (trophycoach). M.
3. Do not duplicate roles: two mini tanks, two buildings, two small spells. (trophycoach). M.
4. Do not judge each pick in isolation; coherent decks beat the "three best individual cards" (lootbar). L-M.
5. Elixir: track the average; finish at or below about 4.0; above 4.2 loses to cycle before pressure builds; if above 4.0 by pick 4 take cheaper cards (lootbar 2026-05, generic, L-M). A card that needs a setup is effectively dearer.
6. Always have 2+ ways to hit air and one spell; confirm air defence before pick 5 closes (lootbar, trophycoach R6). M.
7. Prefer Fireball over Arrows (lootbar). Chaos Mega Draft data (2026-09-28): Fireball S, 57.1% wr, 24.3% pick rate; Arrows A, 51.0%. M.
8. Read the opponent: you see their offers, so you know what they can NOT have (Ryley, Ian77). Use it: take Earthquake/building cards only if their offer hides the counter. Counter what they already hold: Inferno Tower/Mini PEKKA vs tanks, Skeleton Army/Log vs swarms, air defence vs Balloon/Lava, buildings vs Hog. M.
9. No win condition in the offers: do not panic; take a fallback that wins through defence (Magic Archer, big spell, poison) and outplay (Ryley). L.
10. Cheap spawners/buildings are strong: "always take Furnace when you can" (Sweaty Clash Aug 2026, Ryley); spawners counter Electro Giant (MOLT). Void is underrated and Firecracker solid (Ryley, about Apr 2026). L-M.

### Win condition vs defence first
Both lootbar and trophycoach say win condition first; support later. The late picks are fillers so defence cards tend to come around again, win conditions do not. Exception: if a high-tier answer (Inferno Tower vs a heavy-tank opponent) is on offer late, take it. M.

### Synergies recorded (draft.json "pairs")
Lumberjack+Hog (Ian77), Balloon+Freeze (lootbar A-tier), Miner+Poison, X-Bow+Tesla, Goblin Giant+Sparky (lootbar S-tier), Golem+Cannon Cart/Bomber (Ian77), Graveyard+Poison/Tornado, Lava+Balloon, Hog+Fireball/Earthquake/Ice Golem. Entries sourced "JUDGE" are my guess.

### Overrated / underrated (all L-M, creator opinion)
Underrated: Furnace, Void, Magic Archer (fallback), Fireball, Skeleton Army (S-tier, 58% wr), Goblin Demolisher (58.9% wr), Skeleton Dragons (S after 2026-04-27 buff). Overrated/avoid: Witch (47.4% wr), Firecracker (48.1% wr in Chaos Mega Draft, but Ryley calls it solid in Triple), Battle Healer (Ian77), Three Musketeers, Sparky alone (trophycoach "worst archetypes"), Mega Knight (49.9% wr). Sparky: sources conflict.

### Meta 2026 (as far as sources say)
Season 82/83 (Apr-May 2026): Hog Rider fast cycle default (lootbar), Goblin Giant+Sparky S-tier (lootbar, unverified elsewhere). April 27 2026 balance patch: Skeleton Dragons up (splash +88%), Firecracker faster projectiles, Hero Wizard / Hero Barbarian Barrel up; Wall Breakers evo, Royal Ghost evo, Hero Magic Archer, Hero Knight, Hero Ice Golem down (trophycoach). Sept 2026 Chaos Mega Draft: Demolisher, Skeleton Army, Goblin Barrel, Fireball top (royaletracker). Electro Giant decks are strong in ladder (Ian77 Nov 2026 streak, see learned_from_videos.md).

### Tier numbers in data/draft.json
They are my compilation of the above onto a 0-10 scale: not measured, not validated. 'JUDGE' source = my guess.

## 3. Screen sequence (NOT observed by me)

I could not look at the game (no computer-use allowed), so this is only what sources imply:
1. Party/Friendly/event button -> mode selection (Triple Draft is under the Party button or a friendly battle option; the League had its own event card).
2. Matchmaking, then the draft screen: 3 card cards in a row in the middle of the screen, a countdown timer (Mega Draft 10 s per pick; Triple Draft timer value not found), a counter of picks made (x/8), our picked cards shown in a row, and the 3 cards the opponent is currently choosing from visible (R3).
3. Tap one card to pick; a new set of 3 appears; repeat 8 times.
4. After the 8th pick a short "deck ready" moment, then the battle starts with the normal hand of 4 from our 8.
Needed for autopilot.py when it is written: card-name recognition for 3 offered cards (the existing identify code reads hand cards; the offer cards are larger and probably a different layout, so new templates are needed), a screen detector for the draft screen, tap positions of the 3 offers, timer location, and where opponent offers appear. Save frames from the first real draft to `data/screens/` before coding.

## 4. Caveats
- Independent vs shared offers is unresolved (R4). Confirm in the first real draft; it changes whether "denial" matters (weight `deny` is 0 by default).
- The card dataset is from 2023-10; newer cards (e.g. Goblin Demolisher, Void) are not in it. Their costs in draft.json `extra_cards` are from memory and flagged assumed. Cards unknown to both files get default tier 5 and cost 4.
- Our account's real card pool is irrelevant in draft (any card can appear), so `data/cards.json` is not used.
- Chaos Mega Draft win rates are not Triple Draft win rates.
