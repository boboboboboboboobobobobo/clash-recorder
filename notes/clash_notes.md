# Clash Royale notes (read this first in every new session)

Goal: learn from the user's games (recorded by `clash_recorder`) and use it to play better.
These notes are my only memory across sessions. Update them after every review.
Last updated: 2026-11-25.

## Files
- notes/learned_from_videos.md: placement and strategy rules read from the five videos the user sent (transcripts), with doubts noted.
- cards.json: card costs, roles and answers (from Claude's memory; 9 costs observed). advise.py: one-call move advisor.
- notes/playbook.md: v0 rules for Claude's own turn at the game, and how to place cards.

## How a session starts
1. Read this file.
2. `python -m clash_recorder summarize` for the matches recorded since the last review.
3. Check `state/latest.json` (status must be `ok`; `occluded` means the game window is covered).
4. Add anything learned below, with its source and date.

## Verified from the game itself
- Deck cards seen (cost from the badge): Knight 3, Archers 3, Arrows 3, Minions 3, Fireball 4,
  Musketeer 4, Mini P.E.K.K.A 4, Giant 5, Spear Goblins 2 (the grey cost-2 card was Spear Goblins, confirmed by comparing the greyed and colored art on 2026-11-25).
- Elixir cap is 10 (on-screen text "Max: 10"). The recorded bar reads 9.93 when full.
- Cards you cannot afford are drawn greyed out. A played card leaves an empty slot for a moment.
- Tutorial text from the game: Mini P.E.K.K.A is a good counter to Giant; Fireball is direct damage and does not hurt your own troops.
- The right-hand enemy tower falling opens that side of the arena for placing troops.
- Account state: starter deck, 30 trophies on 2026-11-25. Not the user's 10k account.

## How the user plays (recorded 2026-11-25, 2 matches, starter deck)
- First play at 3.4 to 4.5 s, not at 0 s.
- Most plays cost 3 or 4 elixir; median gap between plays about 7.5 s; longest pause about 15 s.
- Almost never sits at full elixir (0.6 s and 0 s per match). Spends about 25 to 28 elixir per minute.
- Earlier match vs SinisterKirby (11 trophies): committed to one lane, took a crown by 2:22, and finished three crowns in about 70 s.
- Only 2 matches so far. Treat all of this as a hint, not a style.

## Sources, dated
- PocketGamer tier list, Nov 16 2026, season 88, version 16.635.7. S-tier spells: Vines, Goblin Curse, Earthquake, Party Rocket, Fireball, Poison, The Log, Tornado. S-tier troops include Balloon, Royal Giant, Mega Knight, Hog Rider. The page lists some cards in two categories.
- Best For Android deck guide, May 2026 data. Outdated: its text says the August 2026 update would shift the meta.
- Counter guide (positioniseverything, Oct 19 2026): Hog Rider with a building or pull troop placed early; Evolved Mega Knight with a durable tank killer; spread defenders against Witch and spells; use small spells or splash against Goblin Barrel and Goblin Gang.

## What the recorder sees (as of 2026-11-25)
Your elixir and hand, your plays, and now the position and team of troops on the field via level badges (`units.jsonl`).
Tower health as a fraction for the 4 princess towers (`towers` in latest.json and timeline.jsonl).
Not yet: what type each troop is, the printed HP numbers, king tower HP, the match timer, crowns, opponent elixir.
Badge and tower-bar detection are verified only on saved frames; not yet run live.

## Limits on my play
I read state in turns of a few seconds, not live. An elixir tick is about 2.8 s. I can plan, count elixir, and give advice. I cannot react at match speed.

## Live recording log
- 2026-11-25 run 20261125-180623: two more matches, 33 s and 34 s, both 3-crown wins via the King Tower; first plays at 3.7 s (Giant first in match 1); one push down the right lane each time.
- 2026-11-25 run 20261125-175634: two short matches (31 s and 38 s by the recorder). Plays at 4.3-4.6 s first, then every 2-5 s early. Card names mostly unknown because the library lacked Spear Goblins and grey states; added 24 exemplars afterward. Towers and troops logged live for the first time; only checked for plausibility, not against a reference.

- Reading of those two matches from the logs (and the user's own account): the opponent barely defended. Enemy troops were visible only ~4 s of 31 s and ~4 s of 38 s, max 1-2 at once, and never on the user's half. Against a defender this passive, a single big push took the enemy right tower at 20 s and 17 s.
- Correction: the "your right tower destroyed at 19.8 s" in match 2 was a bug, not a missed troop: one blank sample while the crown animation covered the bars. Fixed with smoothing; the enemy right tower really fell at ~19.8 s (earlier "destroyed" times were flicker). Both of those matches ended in 3-crown wins by killing the enemy King Tower (confirmed from the saved end frames: "You" with three crowns, opponents tsutsu1000 at 188 trophies and HobbiT at 224), which is why a princess tower was still standing. A king tower kill ends the match at once.

- 2026-11-25 run 20261125-181453, first live check of the fixes: one 138 s match, a 3-crown win (recorder read `you_crowns` 3 correctly). Enemy right tower hit at 16 s and gone at 25 s; the match was decided by killing the enemy King Tower (28 HP left in the last frame). First play at 2.7 s with the Giant. Up to 3 enemy troops visible at once, enemy visible for 26 s of 138 s. The King Tower reader returned nothing live that match because its bar fill was under a pixel (fixed afterward by reading the gold frame); 16 of 23 played cards stayed unnamed (greyed or half-slid states), so library grown to 94 crops.

- 2026-11-25 run 20261125-182209: one 66 s match, 3-crown win. King tower read live for the first time (95 samples, 0.021 at the end). Right tower hit at 17.5 s, gone at 24.8 s; king hit around 36 s; first play 3.4 s. Played cards named 5 of 8 (was 7 of 23 before the library growth). Up to 2 enemy troops visible, for 5.8 s of 66 s.

- 2026-11-25, Claude's own try at a ladder match (vs a 314-trophy opponent, Builder's Workshop sand arena): too slow. The recorder measured a 36 s gap between my read of the state (t 8.9 s) and my plays landing (t 44.5 s and 46.4 s); my left tower fell before I acted. Bugs it exposed and that are now fixed: the Windows taskbar covering the elixir icon ended the match falsely; the sand floor read as three gold crowns.

- 2026-11-25 first ladder match played by Claude with the advisor (vs a 365-trophy opponent, sand arena), lost 15 trophies. Read-to-play gaps were 25 to 44 s. Findings: the recorder named almost none of the hand because the tracker never adopted names (fixed); enemy badges in the sand arena were mostly missed (fixed with a second colour profile); the Giant that crossed the bridge was not in `enemy_units` (probably the same cause). Troop typing, a multi-play advisor and the fixes are all new and untested in a live match.

## Open questions
- What the user's real deck is at 10k, if they play on another account.
- Whether card identification holds up in a live match after the 2026-11-25 fixes.

## Loop 2 summary (2026-11-25 night)
- advise.py geometry now from clash_recorder/tiles.py (river y 386, centre x 290.7, centre pull y 476.2). lane_of uses the centre line.
- Research round 2 rules in advise.py: Cage vs Hog/Mega Knight, Battle Ram/Royal Giant, building-aware Giant lane, Skeleton pulls for Cannon Cart, Wall Breakers, Mortar/X-Bow, Mega Knight. See notes/research_round2.md.
- Recorder: deploy clocks (clash_recorder/deploy.py, config "deploy"), 92 troop exemplars, OpponentTracker feeds opponent.deck/cycle into latest.json; advisor waits +1 elixir before a Giant push when verdict is risky.
- Review fixes: stale units ignored, rule 1c once per Giant and not in the first 45 s, no double-lane cap spend early, executor drops plan when the answer slot is locked, subtracts spent elixir for 1.8 s, catches advisor errors.
- Known open (strict xfail in tests/test_scenarios.py): survivor+Giant order at 9 elixir, lone Musketeer when opponent drained, double elixir Giant alone vs Skeletons first.
- NOT verified in a live match. Restart recorder.py and play.py before testing (they run old code). Sim estimates in notes/sim_results.md.
