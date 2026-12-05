# Beating the low-arena bots / low-level opponents (research, 2026-11-26)

Owner: bots research agent. Data file: `data/bot_exploits.json`. Nothing here is verified in a live match except numbers mined
from our own recordings. Tags: [DATA] our recordings, [Y] YouTube transcript already in notes, [W] web search snippet,
[A] assumption / unverified.

## 0. What we know about "the bots"
- Supercell never confirmed ladder bots. Reports (CyberPost, esports.net, a RoyaleAPI forum thread) say bots exist at low trophies and
  "use similar decks / spam every card" [W]. No source gives bot rules. Honest gap.
- Training Camp ("Royale Bots", since the 23 Oct 2023 update) is a skilled bot that uses the same deck and card levels as the opponent
  picked from the battle log (support page text via a search snippet; the page itself returned 403) [W]. So Training Camp is not an easy
  scripted AI; it is as strong as the deck it copies. No rewards or losses.
- Ian77 (Nov 2026, notes/research_round2.md topic 5) [Y]: weakest in-game AI opens Elite Barbarians at the bridge, ignores everything,
  defends with Arrows, can be three-crowned; medium opens EB too and skips defending some pushes; strongest overspends Fireball,
  overcommits and "knows exact elixir". He guesses the bot reuses the same "optimal" defence (speculation).
- Our recorded opponents (30-230 trophy account): two end screens show named players (188 and 224 trophies), so the pool is a mix of
  low-level humans/bots. Their decks are cheap swarm/cycle decks.

## 1. Our own data: 44 recorded matches (state/matches/*/*: summary.json, events.jsonl, units.jsonl) [DATA]
Results: 22 win, 9 loss, 13 unknown (4 legacy files have no enemy data; 2 more are probably losses per play_analysis.md).
Filed win rate 22/31 = 71 %. The latest session (172930_m1..m9): 4 wins, 4 losses, 1 unknown.
How wins end: 6 by 3 crowns inside 150 s (King tower kills, 15-70 s); 11 by a 1-0 lead with duration 172-200 s (match ended at
regulation time: a one-tower lead held to 3:00 wins, no overtime needed); the rest 1-1 / 2-1 on crowns.
How losses end: 4 of 9 filed losses ended under 150 s (31.8, 67.1, 67.4, 80.7 s): fast collapses where one lane fell while our elixir
was 0-3. Two long 0-1 losses (174 s, 116 s) had us playing 17-31 cards against 7-14 enemy deploys: we lost a tower while passive.
First play of ours: win median 4.9 s, loss 5.1 s (no difference).

Opponent behaviour (recorder `enemy_deploy` events, 1398 in 44 matches):
- First enemy deploy: median 5.75 s in wins, 4.6 s in losses, range 0.9-11.9 s. They do not wait; most open at 4-7 s.
- Gap between consecutive deploys: median 2.0 s in wins, 3.75 s in losses. CAVEAT: the recorder over-counts deploys (play_analysis.md:
  assumed spend is 2.2-5x what regeneration allows). Absolute tempo and any "elixir per second" figure for opponents are invalid.
  Only relative reading is usable. I do NOT claim bots overspend from this data.
- Typed unit counts: Skeletons 382, Goblins 267, Archers 243, Bomber 211, Tombstone 189, Minions 180, Giant 162, Mini P.E.K.K.A 58
  (typing imperfect, Giant includes tower mistypes). That is a Skeleton/Goblin/Archer/Bomber/Minion cycle deck plus Giant and
  Tombstone. Wins show the same mix (Skeletons 232, Goblins 176, Archers 136).
- Lane: 43 % of enemy deploys on the left half in wins, 74 % in losses (n=9, weak). In 104637_m7 and _m9 the left tower fell at
  50-60 s to a one-lane Skeleton/Goblin/Archer cycle while our elixir was 0-3.
- Reaction to our plays: 71 % of our plays in wins had an enemy deploy within 6 s (56 % in losses). With a deploy every ~2 s that is
  near chance, so there is NO evidence they react to specific plays.
- Long silences: in 5 matches the median gap was 4-8 s, and 4 matches had a first deploy after 9 s (saving for a push).
- Not measured: tower focus, bridge reaction, defence of a Giant (no unit-to-tower attribution logged). Unit-level defence of our Giant is not recorded.

## 2. Top exploits (details and sources in data/bot_exploits.json)
1. One-lane cheap cycle: let the tower absorb small groups; Arrows on 3+ clumps; ranged unit behind tower. Do not 1-for-1 with 3-4 elixir (70 % of our spend).
2. Hold a one-tower lead to 3:00 (11 of 22 wins).
3. Do not open at 0 s; play first at 5-6 s with 6+ elixir after seeing their lane.
4. Keep elixir at least 3 before non-urgent plays; every fast loss had 0-3 elixir for a long time.
5. Spells only on 3+ clumps or tower finishes (18 of 52 Arrows, 7 of 10 Fireballs hit nothing).
6. Enemy Giant: Mini P.E.K.K.A + soak + tower, then counter-push with the survivor.
7. Counter-push right after a successful defence; Giant behind a surviving Musketeer/Knight at 7+ elixir.
8. Confirm each play landed (22 % of drags failed, 34 % in losses).
9. After a princess falls, route the Giant toward the open side to reach the King for the 3-crown finish (6 of 22 wins).
10. Long enemy silence (> 8 s) = incoming push; keep the tank killer.

## 3. Game plan versus bots / low-arena opponents (aim 90 %)
Facts: match 3:00, double elixir after 2:00, overtime 2 min (first tower wins), triple elixir late in overtime (sources disagree on exact start) [W].
1. 0-5 s: do nothing. Elixir fills. Read their first deploy (median 5.75 s).
2. First play (5-6 s, 6+ elixir): Archers or Musketeer on the lane they used, behind the bridge in tower range. Keep 3 in reserve. Never open Giant alone into a Tombstone/Skeleton cycle.
3. Defence: Skeleton/Goblin/Archer/Bomber groups: tower plus Arrows if 3+ units, else one ranged card behind the tower; Knight only for melee swarms at the tower. Giant: Mini P.E.K.K.A at the tower with Skeletons/Knight; do not Arrows it.
4. Counter: when a defender survives, play the Giant behind it at 7+ elixir, Musketeer/Archers 3 s later three rows behind. One push at a time.
5. First tower lead: switch to HOLD. No Giant, no spending below 5, spells only on clumps, cheap defence, let towers trade.
6. Last 30 s: if tied, Arrows/Fireball the tower with the lower HP (tiebreak kills the lowest HP tower, equal = draw [W]); spell damage numbers in play_analysis.md.
7. Overtime: first tower wins. If ahead, hold. If behind, two-lane pressure (Spear Goblins/Skeleton bridge + Giant opposite). King tower wakes when a princess falls or it is hit.
8. Alarms: elixir under 2 with a swarm walking at a tower for > 5 s; two failed drags in a row; any 4-plays-in-4-s burst.

## 4. Gaps
- I read no new transcripts: YouTube loaded blank in the shared built-in browser and another agent's tab took focus; I closed my tab. Search for AI videos returned only "AI cheater" videos, not low-arena bot guides.
- Support pages returned 403; the Training Camp detail is from a search snippet. No source gives arena-specific bot decks, first-play timers or "bots tower-focus".
- Our deploy counter over-counts, win/loss lane split is 9 matches, 13 results unknown.
- Elite Barbarians never appear among our typed deploys, so the Ian77 opening has not been seen in our matches.
