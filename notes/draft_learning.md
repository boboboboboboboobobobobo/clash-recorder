# Draft learning (round 7, 2026-11-26)

Owner: draft agent. Code: `clash_recorder/draft.py` (scorer), `clash_recorder/draftflow.py` (pick screen, opponent row, blind
fallback), `data/draft.json` (new sections `bot_playability`, `expensive_wc`, `wc_kind_bonus`, new weights), tests
`tests/test_draft_round7.py` (15 tests on the logged offers and real frames). Nothing here was run in a live draft after the change.

## What really happened in tonight's two drafts (state/draft_log.jsonl + saved frames)
**The bot made only 4 of the 8 picks.** After each pick the game shows the 'Choose Your Card' title over an empty arena for ~2 s.
The runner took that as a pick screen with 3 unnamed cards and tapped the middle; the tap landed on the next round's middle card
as it slid in. So rounds 2, 4, 6 and 8 were picked blind:

| draft | bot picks (from 3 offers) | blind middle taps | deck avg | match |
|---|---|---|---|---|
| 20:35 | Mega Minion, Electro Wizard, Mother Witch, Prince | Arrows, Skeletons, Spear Goblins, **Rocket (6)** | 3.9 (game) | 203539_m1, 0-3, 35 s, 3 cards played |
| 21:01 | Valkyrie, **Goblin Giant (6)**, Ice Spirit, Mini P.E.K.K.A | Electro Wizard, Arrows, Mega Minion, **Lightning (6)** | 3.9 (game) | 210146_m1, 0-3; Goblin Giant never played |

In 210146_m1 Goblin Giant sat in slot 3 the whole game and the hand reader flickered it between "Giant", "Minions" and
"Lightning" (events.jsonl card_replaced): partly a hand-recognition problem (not draft code), partly the heavy-push gate (8+ elixir)
the advisor needs for a 6-elixir tank. Lightning (6) was never played either.

## Review of the 8 real decisions
Old picks were reasonable by tier; the scorer ignored what the bot can play and the cost of the win condition.
- Mega Minion over Firecracker / Spear Goblins: good (air + tank killer, bot has a table entry).
- Electro Wizard over Hunter / Minion Horde: fine by tier; the advisor plays E-Wiz from data only.
- Mother Witch over Cannon Cart / Collector: weak offer; Collector is a poor bot card (only when ahead).
- Prince over Royal Ghost / Rascals: the deck's only win condition, but the advisor has no push rule for Prince (pressure card).
- Valkyrie over Knight / Royal Ghost: good (base card, splash).
- **Goblin Giant over Graveyard / Lava Hound: wrong for this bot** (6 elixir with a 4.0-avg deck so far, never deployed).
- Ice Spirit over Fire Spirit / Heal Spirit: good.  Mini P.E.K.K.A over Bomb Tower / Goblin Hut: good (opponent was offered Giant / Royal Giant).

## Before / after on the logged offers (same real deck state each round)
7 of 8 unchanged. Round 3 of 21:01: Goblin Giant 11.5 -> 11.2 (expensive_wc -1.6, wc_heavy -0.3, elixir -0.8) and Graveyard
11.0 -> 15.2 (Valkyrie now counts as its tank partner, spawn-at-tower win condition with a cardlogic rule, cheaper). The big change
is not the scorer: it is that rounds 2/4/6/8 now get scored at all instead of a blind middle tap.

## Scorer changes (draft.py, all terms in `breakdown`)
- `playability`: base (old advise.py cards + synergies.json advisor_rule_coverage has_card_rule) +2, cardlogic table entry +1,
  cards_knowledge only 0, nothing -1.5; `weak` list for narrow advisor rules (Mirror/Clone -3, Tornado/Rage/Collector -1.5,
  Freeze/Vines/Heal Spirit/X-Bow/Mortar -1, Royal Delivery -0.5). Tables imported from cardlogic.py at run time (JSON fallback).
- win condition: first one x0.55 when the advisor has no push rule (Prince, Sparky, Mega Knight...); a second one is now -1.5
  (was +0.6 late); `wc_kind`: fast +1.0, anywhere +0.3, spawn-at-tower -0.5, heavy -0.3.
- `expensive_wc`: -1.6 per elixir from 6, times 0.3..1 by the average cost already drafted (cheap deck = small penalty).
- `coherence`: needs = 1 win condition, 2 air targets, a spell, a tank killer or building. +0.8 per need filled (more late);
  -3 per need that no longer fits in the picks left.
- elixir target 3.0-3.8 (was 3.3-4.0), hard cap 4.0.
- `meta_synergy`: +0.4 per meta_decks.json list containing both cards, + synergies.json pair/triple/anti weights, capped +-1.5.
- opponent: `choose_pick(..., opponent_offered=[[3 names], ...])`; each offered card counts 1/3 of a known pick in the threat-tag,
  hard-counter (draft.json + synergies.json counters) and countered-win-condition terms.
- Graveyard partners now include tanks / mini tanks (cardlogic casts it behind our tank).

## draftflow changes (pick logic and naming only)
- `find_offers` on the real screen requires the elixir drop in all three card boxes (empty transition screen -> None).
- `opponent_boxes` + matcher read the 'Opponent Chooses From' row; verified on the frames (Dark Prince / Battle Healer / Prince,
  Giant / Mortar / Royal Giant). Rows accumulate in `runner.opp_offers` and go to the picker.
- No card named: `blind_choice` reads the drop digits (cardart) and takes the card that keeps the deck nearest 3.4 avg, ties to the
  cheaper; middle only when no cost is read. 1-2 named: choose among the named by score (unchanged).

## Unverified / next
- Not run live. The 2 s transition timing and the drop check were checked on 4 saved frames only.
- Graveyard "air_target" comes from cardstats; Void is 5 in draft_extra.json (card-art build) but 3 in draft.json (I believe 3).
- The scorer still has no measured win rates; record outcomes with `python tools/draft_mode.py outcome win|loss`.
- Hand recognition of drafted cards (Goblin Giant read as Giant/Minions/Lightning) belongs to the recorder owner.
