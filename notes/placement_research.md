# Placement and kiting research (2026-11-26)

Data: `data/placements.json` (116 rules, 46 medium, 70 low, 0 high; validated by `tests/test_placements_data.py`). Grid: `clash_recorder/tiles.py`
(18 cols, bridges at cols 3 and 14, centre line between cols 8 and 9, own half rows 17..31, river rows 15-16). Nothing here was tested in a match.

## How the sources were gathered
Web pages fetched on 2026-11-26 (TrophyCoach arena simulator, Hog-cycle, Graveyard, X-Bow and Miner guides; Theria Games Cannon and X-Bow
articles; ClashDecks defence tips; RoyaleMeta; PocketGamer spell guide 2016; TouchTapPlay and SimpleGameGuide on the king tower) plus the
transcript findings already in `notes/research_round2.md` and `notes/learned_from_videos.md` (Hypo, Sleepy, Miyagi, BrainDead, Not Satoshi,
Sweep, ARCTO, Pixen Lab). I did NOT re-read YouTube transcripts this session. Blocked or unreadable: the fandom wiki (HTTP 402; its Cannon
numbers came via a search summary and match Theria), ddocs.royaleapi.com (403), Sportskeeda (405). The Supercell patch note was read only
through a search summary. Videos show most placements on screen, so tile numbers in videos are mostly absent; many tiles below are my
interpretation of a sourced rule (marked S17 in the JSON).

## Conventions (the part most likely to be misread)
* Community notation "X-Y": X = tiles from the river, Y = tiles in from your princess tower toward the centre. Sources: TrophyCoach FAQ, Theria,
  ClashDecks, RoyaleMeta, all the same convention (Metagamenation reverses it; ignored). I map: row = 16 + X; left col = 4 + Y, right col = 13 - Y.
  So the classic "4-3 plant" is tile (7, 20) on the left and (10, 20) on the right. The +-1 tile ambiguity of Y is kept in `alt_tiles`.
* Row 20 spans y 458..476 (4th row below the river). **advise.py uses y 499 as "four tiles"; tiles.py says y 499 is 5.3 tiles (row 22).** If the
  intent is "4 tiles", the y is 476 (use `tiles.tile_to_ref(col, 20)[1]` = 467 for the tile centre).
* Spells on the enemy half are tagged zone "any" (not a deploy tile).

## Coverage matrix: enemy win condition x our cards (M = medium, L = low confidence)
| Enemy | Goblin Cage | Mini P.E.K.K.A | Knight | Skeletons | Musketeer / Archers | Minions | Arrows / Fireball |
|---|---|---|---|---|---|---|---|
| Giant | pull 4-3 (7,20) M | (4,21) M | - | no pull (troops cannot) | - | - | - |
| Hog Rider | in path (3,20) M; centre AVOID M | (3,20) L | - | none (Hog ignores troops) | - | - | - |
| Ram Rider / Battle Ram | fallback (3,20) L | (3,20) M / L | - | - | - | - | no spell on ram (M) |
| Balloon | edge 4-1 (5,20) L | - | - | - | Musk (5,21) L | (3,19) L | - |
| Golem | 4-3 L (inner tile only) | - | - | - | - | - | - |
| Royal Giant | AVOID (ranged) M | (3,18) L | - | - | - | - | - |
| Mega Knight | opposite lane (12,18) L | middle (8,20) L | middle (8,20) M | middle then king (8,25) L | - | - | - |
| P.E.K.K.A | - | - | middle (8,20) M | kite far from river L | - | - | - |
| Miner | - | - | (2,22) L | (2,22) L | - | - | - |
| Goblin Barrel | - | - | (3,23) L | (3,23) L | - | - | Arrows centroid M |
| Wall Breakers | - | - | - | middle (8,20) M | Musk (8,19) L | - | Arrows M |
| Skeleton Army | - | - | - | - | - | - | Arrows M |
| Graveyard | - | - | (3,22) L | - | - | - | Arrows on centre L |
| X-Bow / Mortar | - | - | lane at river (3,17) L | - | - | - | Giant opposite bridge (14,17) L |
| Lava Hound | (6,20) L | - | - | - | - | - | - |
| Cannon Cart | - | (4,21) L | - | - | - | (3,19) L | - |
| Skeleton Barrel | - | - | - | - | Archers (5,21) L | - | Arrows when it pops M |
Empty cells: no source and no defensible derivation; I did not fill them.

## Top 15 placements (left-lane tile shown; mirror col 17 - c for the right)
1. **Goblin Cage vs Giant: (7,20)**, 4-3 pull. Medium: five web sources agree on 4-3 for building-targeters; Hypo says only a building can pull a Giant.
2. **Goblin Cage vs Hog Rider: in the Hog's path, (3,20)** (alt (6,20)). Medium: Hypo, BrainDead, TrophyCoach (place as the Hog reaches the river).
3. **Never: Cage in the centre (8,20) vs Hog, and no building pull on Royal Giant** (ranged). Medium.
4. **Mini P.E.K.K.A vs Giant: (4,21)** card choice medium (6+ sources), tile mine.
5. **Mini P.E.K.K.A vs Battle Ram: (3,20)**; Hypo says spelling the ram is wasteful.
6. **Mini P.E.K.K.A vs Royal Giant: (3,18)**, down before the RG crosses (L: range-5 geometry).
7. **Knight in the middle vs Mega Knight / P.E.K.K.A: (8,20)** (right lane (9,20)). Medium: Pixen, Sleepy, Not Satoshi, Abdod agree.
8. **Skeletons in the middle vs lone Mini P.E.K.K.A: (8,20)**, only when no Zap/Log/Arrows seen. Medium.
9. **Skeletons or Musketeer in the middle vs split Wall Breakers: (8,20) / (8,19)**; Arrows any time. Medium/Low.
10. **Knight or Skeletons on the barrel spot vs Goblin Barrel: (3,23)**, never Minions. Low.
11. **Giant at the bridge (3,17) with Musketeer / Mini P.E.K.K.A directly behind (3,19)** in the same column; Giant only after an opponent overspend. Medium.
12. **Giant build in the back corner (1,29)**, not behind the king tower. Low (Pixen comment, Sweep).
13. **Cheap card at the opposite-lane bridge (14,17)** when their heavy tank is in the back on the left. Medium (8+ sources, tile mine).
14. **Spell spacing: Fireball/Zap radius 2.5 so supports >= 5 tiles apart, Arrows 3.5 so > 7 apart or split lanes, Log 3.9 wide so > 4 columns apart.** Medium: advise.py's 35 px offset is 1.6 tiles, too small to matter.
15. **Cage vs Mega Knight: opposite lane, 2 rows from river, (12,18)**. Low (Sleepy only).

## Spell reach for our Fireball and Arrows (all ASSUMPTION S17: a building is hit if the circle touches its footprint)
Enemy princess tower front edge is row 7.5. Fireball (2.5) at (3,9) reaches the tower edge (1.5) and troops rows 6.5..11.5; Arrows (3.5) at (3,10)
reaches rows 6.5..13.5. A ranged unit behind the tower (rows 4-6) needs a cast at row 8 or higher. Arrows' tower damage was cut in March 2025, so
Arrows is for the troops. Lightning/Poison/Log radii are old (2016) or low confidence; our deck has none of them.

## Kiting: what the sources do and do not support
* Troops cannot pull building-targeters (Giant, Hog, Golem, Balloon, Ram): they ignore troops. ClashDecks claims otherwise; Hypo contradicts. I
  sided with Hypo (rule `avoid_troop_pull_giant`).
* Skeleton/Knight kites work on troop-targeters (Mini P.E.K.K.A, Mega Knight, P.E.K.K.A, Elite Barbarians): centre tile 3-4 rows from the river;
  keep the kiter at least 2 rows back or a blind spot opens (Pixen comments). Miyagi: hug the river on the far side for groups.
* Not found anywhere: Skeleton kite tile numbers for Cannon Cart, Ram Rider, Battle Ram; a Mini P.E.K.K.A kite rule; Ice Spirit (not owned).

## King tower activation
Sources only describe Tornado (centred 1-2 tiles in front of the king tower), Fisherman, and blocking Executioner/Bowler shots. Our deck has none of
these, so `king_*` rules are low-confidence ideas and not an activator.

## Conflicts
* X-Bow range 11.5 (TrophyCoach) vs 6.5 (Theria); Royal Giant range 5 vs 7 in the same Theria page. Theria looks wrong on both.
* Cage position vs Hog: in line (Hypo, BrainDead, TrophyCoach) vs centre pure pull (Pixen, ClashDecks); resolved: spawner buildings in line, pure pull in the centre.
* Tombstone vs Hog "3 tiles centred" (TrophyCoach graveyard guide) vs 4-3 everywhere else.

## What is only low confidence
70 of 116 rules: every tile that I derived from geometry (S17), all Miner, Goblin Barrel, Graveyard, Skeleton Barrel, Cannon Cart, Lava Hound,
Golem, Balloon, X-Bow/Mortar placements, the Mega Knight Cage, king-tower ideas and both spell-reach tiles.

## Integration hint
Load the JSON, filter by `situation.enemy`, `situation.lane` (enemy's lane) and `card` in hand, prefer higher confidence, skip `kind == "avoid"` tiles
(they say where NOT to place), convert with `tiles.tile_to_ref(col, row)`, and treat `{"dynamic": ...}` tiles as "use the live enemy position".
