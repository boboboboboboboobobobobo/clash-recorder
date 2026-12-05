# Opponent hand and elixir model (`clash_recorder/opponent_deck.py`)

Pure Python, standard library only. Tests: `tests/test_opponent_deck.py` (19 tests).

## Cycle rule (derived, tested by simulation)
Order the deck as `[hand x4, next, q1, q2, q3]`. Playing a hand card removes it and appends it at the back, so the
new hand is the other three plus the old "next". Consequences:
- Once 4 plays have happened, the 4 cards NOT in hand are exactly the last four plays (untyped plays count).
- A card played m plays ago (m = 0 latest) is out of hand iff m <= 3; it is back in hand after 4 - m more plays;
  it can be played again at the earliest on play a + 5.
- So "certainly out" does NOT need the whole deck to be known. With a fully typed window of 4, the hand is exactly
  the other 4 cards (`certainly_in_hand`, needs `cycle_known()` to name all four).
- Before 4 plays: P(an unplayed card is in hand) = 4 / (8 - p).
Sources for the rule text: RoyaleAPI "4-Card Cycle" (royaleapi.com/blog/four-card-cycle) and the west-games cycle
calculator (west-games.com/?p=31829), found by web search 2026-11-25; both are third-party pages. Not checked
against a live match here. Champions/heroes/Mirror may cycle differently; not modeled.

## Probabilities when the deck is only partly known
`p_in_hand(card) = 0` if in the last-4 window, else `4 / (8 - t)`, t = distinct typed cards in the window.
ASSUMPTION: the 8 - t non-window cards (unseen ones and the cards behind untyped plays) are exchangeable, so the
hand is a uniform draw. Probabilities over the 8 slots sum to 4 (tested). Calibration before 4 plays is tested
statistically (8000 simulated games). One untyped play in the window turns certainty 1.0 into 4/5, two into 4/6, etc.
`confidence()` = named-certain hand cards / 4: it drops by 0.25 per untyped play in the last 4 plays.
Untyped plays never make "certainly out" wrong. Only a play that was never detected (spells, hidden placements)
does: pass `slack=n` (suspected missed plays) to shrink the window to 4 - n.

## Elixir
`OpponentElixir`: start 5, cap 10, phases `(0, 2.8), (120, 1.4), (240, 0.9333)` s/elixir, all constructor params.
Known card: true cost from cards.json in lo/mid/hi. Unknown play: mid = `cost` hint (recorder's assumed_cost) else
ASSUMED_COST = 4 (assumption); lo spends at least 5, hi at most 2 (same idea as `opponent.py`), so lo <= mid <= hi.
`leaking()` = mid at cap; `certainly_leaking()` = low at cap; `wasted_mid` = elixir lost to the cap.
`can_afford(card)` returns "yes" (low covers it), "no" (even high does not), "maybe".
`elixir_when_card_returns(card, plays_until, other_cost)`: if they play the cards ahead of it as soon as affordable,
seconds (lo/mid/hi, from the last `advance`) until they can first PLAY the card; None = unreachable under the cap.
This is a what-if with an assumed cost for the intervening cards, not a prediction.

## Key counters
`key_counter_tracker(deck, "Giant")` uses cards.json `answered_by` (qualitative list, includes buildings the recorder
never types). Verdict: "safe" (all seen counters certainly out AND all 8 cards seen), "risky" (a seen counter is
certainly in hand, or P(any counter in hand) >= 0.75, `RISKY_P`), else "unknown". With unseen slots the prior that
an unseen card is a counter is (counters unseen) / (cards in cards.json unseen), about 0.17 early: a prior over our
49-card table, not the real card pool. P(any) treats slots as independent (approximation).

## What our logs verify, and what they do not
Verified on logs: first-phase regen (2.87 s measured, model uses 2.8; same as cards.json). Real-match replay
(`state/events.jsonl`, 4 matches, 238 deploys): invariants hold (hand <= 4, band 0..10 and ordered, probabilities
sum to 4). Only 2 matches have typed deploys; the typed ones show Minions, Mini P.E.K.K.A, Skeletons, Tombstone,
Goblins, Giant, Bomber, Skeleton Army.
**Measured problem:** replaying raw typed deploys, 11 of 28 and 79 of 190 plays contradict the cycle rule (same
card again within 4 plays: mostly Goblins, Skeletons, Minions). So `enemy_deploy` over-counts plays (re-detection of
the same troops, Tombstone/Goblin spawn, Skeletons splitting). Consequences: the 190-play match is ~1 play per 1.5 s,
impossible on 2.8 s elixir; mid elixir pins to 0 with many "overdrafts" (46 even after filtering). The hand model is
only as good as the deploy stream. Mitigation: `OpponentTracker` defaults to `reject_violations=True`, dropping
a typed play of a card still in the last 4 plays (heuristic; cuts 190 plays to 119, elixir still pessimistic).
NOT verified at all: double/triple elixir rates in play (no logged match was checked at 120 s+ against truth; the
1.4 s double rate is from a third-party page, 0.9333 triple is from memory), that "Goblins" means the 2-cost Goblins
card, any live-match behavior, Champion/hero/Mirror exceptions.

## Interface for the advisor
```python
from clash_recorder.opponent_deck import OpponentTracker
tr = OpponentTracker(kb, win_condition="Giant")      # new one per match; kb = cards.load(); optional clock_offset_s=
# for every recorder enemy_deploy event (fields t, types, units, assumed_cost):
tr.observe_deploy(t, types, units, assumed_cost)     # or tr.observe_play(card_or_None, t, cost=None)
tr.advance(now_t)                                    # call each tick so elixir regenerates
tr.deck.snapshot()      # seen, certainly_out, certainly_in_hand, p_in_hand, confidence, cycle_known, anomalies
tr.deck.next_return(k)  # typed cards back in hand within k plays
tr.elixir.band()        # (low, mid, high); tr.elixir.leaking(); tr.elixir.can_afford("Fireball")
tr.counters()           # key_counter_tracker: verdict safe/risky/unknown, p_any_counter_in_hand
tr.elixir_when_card_returns("Knight")
tr.snapshot()           # all of the above as one dict
```
Suggested use: push the Giant when `counters()["verdict"] == "safe"` or the counters are certainly out and
`elixir.band()[2]` is low. Treat "unknown" as "do not rely on it". Replace `opponent.py`'s estimate only after the
deploy over-counting above is fixed in the recorder (de-duplicate by type and position over about 3 s, ignore
skeleton/goblin spawns near a Tombstone or Goblin Cage); `opponent.py` itself was not edited.
