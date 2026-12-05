# Cycle research (2026-11-26)

Method and limits: web search summaries plus the earlier transcript notes in `notes/research_round2.md` (Ian77, Snax, Sweep/OJ, Not Satoshi,
Vlakx, Miyagi). No new YouTube transcripts were read this round. Most RoyaleAPI/Fandom/Supercell pages returned HTTP 402/403/405 to direct fetch, so
those sources are search summaries only. Nothing was tested in a live match. Numbers: `data/cycle_rules.json` (tags src/assume/game).

## Rotation rule
- 8 cards: `[hand x4, next, q1, q2, q3]`. Playing a hand card: the old next joins the hand, the played card goes to the back. A card is in hand
  0 plays after it is in hand, 1 if next, 2/3/4 if q1/q2/q3. A played card is back in hand after 4 more plays and playable on play 5.
  Source: RoyaleAPI "4-Card Cycle" (summary), Ian77. Identical to the opponent model.
- Multi-unit cards (Skeleton Army, Goblin Gang, Minions) take one slot. Game knowledge, no fetched source.
- Start of match: hand, next and queue order random. Only hand and next are visible, so q1..q3 stay unknown until each card is played once.

## Exceptions
- Champions: older rule 3-card champion cycle (off the rotation while alive) and a 2-card cooldown after death (RoyaleAPI champions v2).
  A third-party guide (pipspuzzle, Oct 2025) says the rework made champions cycle normally (back after 4 plays). Sources disagree; not modelled, we have no champion.
- Mirror: copies the last played card for +1 elixir; cannot copy a Champion (wiki; sportskeeda says it copies the card before). Mirror is one slot.
  Rotation position after use not sourced.
- Clone, Rascals: normal single slots (game knowledge). Not modelled.

## Cycle cost
- "4-card cycle" = sum of the four cheapest cards (RoyaleAPI); cycle decks have it <= 7.0 (RoyaleAPI filter). Average elixir < 3.5 is a looser third-party
  definition. Eight 3-costs: average 3.0, cycle 12.
- Our deck: costs 5,4,4,3,3,3,3,2 = average 3.375, 4-card cycle 11. Not a cycle deck. Cycling back to the Giant from a fresh hand costs the plays
  between: 0 if in hand; from next 1 play (cheapest hand card, 3); from the queue 2 to 4 plays (about 6 to 11 elixir, see `cycle_cost_to`).

## Elixir pacing
- Start 5, cap 10. x1 for the first 2 min (2.8 s/elixir), x2 in the 3rd minute (1.4 s), overtime 2 minutes: x2 then x3 (0.9333 s). Supercell support/release
  notes via summary. An older page lists 1.4 and 0.7 (outdated). Matches `OpponentElixir.DEFAULT_PHASES`.
- Leak: at 10 each second wastes 1/2.8 = 0.36 elixir (0.71 in double). Sources conflict on waiting at 10 (see round2 [X] 1). Used: hold only the first
  20 to 30 s (information), then cycle; act at 9.5.
- Single elixir: be reactive, build elixir, big push in double (Sweep, Ian77). Double/triple: stop exact counting, cycle (Ian77, Not Satoshi).
- Experts count by comparison: Snax mirror method (what would my bar be if I spent what they spent, start both at 10); Ian77 anchors at start,
  start of double elixir, or both at 10; a late reaction means they were just able to afford it; payoff: punish an overspend. Rough counting is enough.

## Tracking the opponent
- Key card back after 4 other plays (Ian77); Not Satoshi "three-card window" is the same idea. Track only 1 or 2 cards (their Zap/Log/Inferno).
  Implemented in `opponent_deck.py`; cycle.py reads its snapshot.

## Bait and spell windows
- Bait cards pull out the opponent's spell; the target then goes when it is out. The spell is out of hand for 4 opponent plays after it was cast, so the window is
  4 - m plays (m = plays since). Bait costing no more than the spell is a positive trade (Arrows 3 vs Spear Goblins 2/Skeletons 1; Fireball 4 vs Archers/Minions 3).
  Sources: Miyagi (small-spell bait), Hypo/BrainDead, Not Satoshi. Which of our cards a spell hits is an assumption table (`spell_hits`).
- Our Giant and Mini P.E.K.K.A are not spell targets, so the useful bait protects support (Musketeer, Archers, Minions, Spear Goblins, Skeletons).

## Openings and first seconds
- First 20 to 30 s: nothing or one 1-2 cost card to see their first card; no Giant at full elixir unless up 3 (round2 rule 7). Per deck type (beatdown/cycle/bait) is my synthesis.

## Not found
Official rotation page; Mirror/Clone position rules; any expert quote for "average cycle cost to win condition"; bluff-vs-info numbers beyond Ian77.
