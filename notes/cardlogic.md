# cardlogic: playing ANY card (round 6, 2026-11-26)

Owner: advisor agent. Code: `cardlogic.py` (new, stdlib only), hooks in `advise.py` (search `cl.` / "round 6"), tests `tests/test_cardlogic.py` (150 tests),
regression tool `tools/sim_round6.py` (numbers `notes/sim_round6.md`), before-image `advise_round5_baseline.py` (advise.py as it was at the start of the round).
Nothing here was run in a live match.

## Problem and cause
`advise.py` only had rules for twelve cards. Worse, a card missing from `cards.json` had **cost None**, so it was never "available": Witch, Wizard, Hog Rider, Zap,
Cannon ... were invisible to every rule (and the dead-slot / cap rules could not touch them either). Fixed at the root (cost from the data) and by a generic engine.

## What cardlogic derives for any card name (`profile(name, kb)`)
Order of sources: `cards.json` observed cost > `data/cards_knowledge/*.json` (125 cards: role, targets, speed, range, hp, counters, `how_to_play_it`,
`how_to_defend_it`, `pull_placements`, spell radius / kill tables / 2026 tower damage, champion ability) > `cards_all.json` (cost, hp, flying, splash; 8 more cards) > generic troop
(assumed cost 4, ground only, safe tile behind the tower). `confidence` of the data file travels with the profile; a 'low' card scores 0.3 lower.
Roles: champion, win_condition (fast / heavy / tunnel), tank, tank_killer, splash, air_splash, swarm, air, ranged_dps, mini_tank, melee_dps, support; spells small /
area (damage over time) / big / utility; buildings defensive / spawner / siege / eco. Coverage: 133 names, 92 in hand-written tables (SPELL_KIND 22, BUILDING_KIND 14,
UNIT_KIND ~45, champions 9, the old twelve), 41 generic (role from data only: Witch, Wizard, Bomber, Princess, Sparky, Electro Wizard, Executioner, Night Witch ...).

## How advise.py uses it
| situation | behaviour | where |
|---|---|---|
| costs | a card with no `cards.json` cost takes the data cost (else 4, flagged `cost_source: assumed`). Mirror (variable cost) stays unplayable | slots in `advise()` |
| old rules vs new | a hand of only the old twelve cards against enemies the old tables know never touches cardlogic (checked: 400 random states identical, 25 recorded matches 0 differing batches) | `foreign_hand`, `cl_on` |
| DEFENCE, unit / building | `rank_defenders`: reach (air / ground, buildings-only cannot defend), listed hard / soft counters (+4 / +2), enemy `how_to_defend_it` entry (+3, trade elixir), `what_it_counters` (+2.5), enemy counters us (-3 / -1.2), splash vs swarm (+3), building vs tank / building-targeter (+2.5), tank killer vs tank (+2), TTK from cardstats, cost (-0.35 per elixir, hard stop above value + 2.5, R13 value + 1 stays in advise), keep the win condition, keep the only anti-air. The old pick stays unless the generic best is >= 1.0 better or the old pick is not an answer by the data | `rank_defenders`, merge in `handle_lane` |
| placement | 1. `placements.json` rule (via `place_card`), 2. the enemy card's `how_to_defend_it` tile for this counter, 3. building `pull_placements` ('in line' for Hog / Ram / Prince / Bandit class, '4-3' for Giant / Golem class, else centre), 4. the card's own defence `how_to_play_it` tile, 5. role defaults (ranged and air behind the tower row 27, melee toward the middle, surround next to the tower, cheap decoys in the centre). Tiles are mirrored for the right lane (17 - col), moved into our zone and off our own tower footprints | `_defence_tile`, `clear_tile`, `safe_target` |
| DEFENCE, spells | Zap (>= 2 killed, value >= cost; stun reset of a charger only within 4 tiles of our tower), Log / Barbarian Barrel (ground only), Poison / Earthquake (>= 2 killed, value >= cost, fast units count 60 %), Rocket (value >= cost + 1.5, or a group worth cost + 2 at the tower), Lightning (3 highest-hp targets, value >= cost + 1), Freeze (group worth >= 8 at the tower), Tornado (only as set-up: a ranged unit in a group worth >= 6 and an affordable follow-up spell; a direct spell always wins). Aimed with the same cover search as Arrows / Fireball, travel time per spell (assumption table `TRAVEL_S`), kills from the data's one-shot tables | `defence_spell`, `plan_spell` |
| OFFENCE | fast win condition (Hog, Ram, Balloon ...): punish a >= 4-elixir spend (< 5 s) in the OTHER lane (2 spare), drained opponent (1 spare), counter-push in a survivor's lane, at the cap (>= 9), or cycle pressure every 12 s with 4 spare; never in the first 45 s below the cap; lane away from enemy buildings. Heavy tank (Golem, Royal Giant, Electro Giant ...): the Giant gate (R4: estimate >= max(8, min(9.5, cost + 1.5)), no enemy tank in our half 25 s, lane quiet 20 s), back of the lane (3 / 14, 27). Tunnel cards (Miner, Goblin Drill): in front of their tower (row 8). Support behind a crossed tank by synergy list, then ranged / splash / support roles; survivors get the same list; bridge-pressure list extended with cheap fast cards. Rage on >= 2 own units worth >= 6, Freeze on defenders while our units are at their tower, Graveyard behind our tank at their tower, Goblin Barrel on the weaker tower only when drained / no small spell / at the cap, damaging spells on a clump on their half (value >= cost + 1) | `offence_play`, `offence_spell`, block "2a)" |
| BUILDINGS | defensive: pulls (above). Spawner (Tombstone, Hut, Furnace): 4-3 tile when ahead / drained / at the cap with 3 spare. Siege (Mortar, X-Bow): data tile, safe board, 3 spare. Elixir Collector: only when nothing is on our half, ahead (crowns, elixir lead >= 2, or drained opponent), 15 s <= t <= 130 s and 3 spare; tile moved to the king's side (data tile 8.5,28 is inside the king footprint on tiles.py). The same building is not stacked while it stands (lifetime) | `offence_building` |
| CHAMPIONS | deployed as support / defender / proactively (elixir >= 7, 2 spare). The plan entry carries `ability` (name, cost, effect, `needs_executor_action`); play.py does not tap abilities yet | see "Executor needs" |
| DEAD SLOT (R7, 45 s) | unit: where the opponent attacks (ranged / air / unknown behind the tower); win condition at the bridge; building at the central tile; damaging spell at the best clump else the weaker tower; utility spell (Rage, Freeze, Tornado, Royal Delivery ...) after 90 s at the weaker tower or in front of ours; Clone / Mirror never | `dead_slot_play` |
| TOWER FINISH | the override and rules 1b / 2b use every spell with a 2026 crown-tower value (below). The override first looks for a spell that finishes alone (cheapest), then for one inside the 1.5 x margin (the STRONGEST, it has the best chance) | `_tower_spell_names`, block "0)" |
| DECK | `DeckModel` in `memory['cl_deck']`: `state['deck']` when given, else every card seen in the hand (8 cards = complete). Used to keep the only anti-air card and win condition; `sync_our_cycle` costs an arbitrary deck from the data | `DeckModel` |

## Tower damage reconciliation (spells_buildings.json, level 11, after the 1 Jun 2026 patch)
Arrows 75, Fireball 159 (Sep 2026; 172 before), Zap 48, Log 35, Poison 168, Rocket 342, Lightning 265, Freeze 37. `advise.tower_spell_damage` returns these and falls back to the old
dataset path only for a card with no value. The old numbers were Arrows 43 and Fireball 98 (2023 table at our levels x 30 %). The override margin stays x1.5; the reason text prints
`spells_buildings.json <card> crown_tower_dmg_l11=<n> (2026 patch notes, level 11); finish margin x1.5`. **Level caveat:** these are level 11 values and the account's Arrows are level 1
(account_levels.json), so the real hit is smaller; the margin and the "strongest spell inside the margin" rule are why this is acceptable, not a measurement. Tests changed on purpose:
`test_tower_damage_of_the_spells...`, `test_a_spell_finishes_a_tower_only_when_its_damage_is_enough`, `test_chip_needs_a_drained_opponent...` (round 3, new numbers) and
`test_low_but_unknown_bar_is_chipped_with_a_spell` (round 5: 201 hp is now inside the Fireball margin, label "finish", same cast).

## A bug fixed on the way
Rule 1e put support at `lead unit y + 3 rows`; with a lead unit past the bridge that is a tile on THEIR side (seen in the replay of a remapped deck, y 351). Now clamped to our first row.

## Executor needs (play.py is not mine)
1. **Champion ability** (`plan[i]['ability']`): a tap on the ability button after the champion is down. Not supported: the champion is only deployed.
2. `_fallback_plan` reads costs from `cards.json` only: for a card outside it (cost None) it never fires; use `cardlogic.cost_of(name, kb)`.
3. Cards that go anywhere (Miner, Goblin Drill, Goblin Barrel, Graveyard) and spells land on their half: `to_ref` y is small. The executor already accepts that for Arrows / Fireball.
4. Nothing else: no new plan fields are required, only the optional `ability` and `rule` keys.

## Verification
- `pytest -q tests/test_cardlogic.py`: 150 tests: profiles, tower values, defence rankings, named hands (Witch, Wizard, Hog Rider + Cannon + Zap, Baby Dragon + Tornado + Poison) x 6 groups x 3
  elixir levels, spells, offence, buildings, champions, dead slot, deck model, the full matrix (every one of 133 card names x 10 situations + dead slot at 45 s and 100 s: no crash, no
  unaffordable play, no unit / building on their side or on our tower, a stated reason), and a 400-state regression against `advise_round5_baseline.py`.
- Whole suite: 927 passed, 10 failed, 2 xfailed. The 10 failures (test_collection x7, test_deploy, test_opponent_round4, test_screens) are the same ones as before this round (recorder / vision code). One timing test (test_recorder_speed) failed once while a second pytest ran in parallel and passes alone.
- `tools/sim_round6.py` (round-5 advisor vs now, same recorded matches and snapshots): 631 -> 631 plays, 1930 -> 1930 elixir, 0 differing play batches in 25 matches.
- A scratch replay of the 25 recorded matches with the hand renamed to three foreign decks (Hog cycle, beatdown, draft pile): 533 / 447 / 482 plays, 0 illegal placements, 0 unaffordable plays.

## Unverified / known limits
- Everything is data-driven from files whose cards are mostly 'low' / 'medium' confidence (56 cards low, 48 medium). The tiles are interpretations of the grid, not measured in a match.
- Enemy typing: the advisor can only answer what `unit_types` names. An untyped group falls to the old generic rules plus cardlogic's untyped swarm / single logic (it then assumes ground).
- Spell travel times, the Poison total (600), the default radius (2.5) for Void / Party Rocket, and level 11 equal-level kill tables are assumptions.
- Not done: spells against enemy buildings (Rocket on an Inferno Tower), Mirror / Clone, the pocket (placing on their half after a tower falls), king-tower activation tricks, Tornado on our own tank,
  champion ability timing (no executor action), bait cycles for foreign decks (cycle.OurCycle only runs once 8 cards are known).
- Cards in the "generic" list have no hand-written role and rely on the data's role words; a mistyped role word there is the likeliest source of an odd pick.
