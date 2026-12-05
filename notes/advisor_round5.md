# Advisor round 5 (advise.py), 2026-11-26

Owner: advisor agent. Code: `advise.py` (new section "round 5", helpers `r5_*`), tests `tests/test_advise_round5.py` (25 tests), tool `tools/sim_round5.py`,
numbers `notes/sim_round5.md`. Baseline for before/after: `advise_round4_baseline.py` (advise.py as it was before this round). Nothing here was run in a live match.

## What each rule does now
| rule | behaviour | where |
|---|---|---|
| override (coordinator, 172930_m6: enemy tower at 13 HP, Arrows in hand, never cast) | First thing in `advise()`: a spell in hand and affordable is cast at an enemy princess tower when its hit points are <= spell tower damage x 1.5 (Arrows 43, Fireball 98 at our levels, `tower_spell_damage`; plus one bar pixel of slack when only the fraction is known). HP comes from `state['towers_abs']` / `['tower_hp_abs']` (keys `enemy_left` or `left`) when the recorder supplies it, else fraction x 1750 (assumed). A bar < 12 % with unknown HP is chipped with a spell (Fireball first) while 1 elixir stays. Ahead of threats, the 2.5 s group cooldown, reserve, counter rules. A low reading is remembered 5 s (missing bar or a bar reading higher is ignored; towers never heal). Same tower not targeted again for 3.5 s. | `tower_low_reads`, block "0)" |
| R1 reserve | Non-urgent plays keep 3 elixir (4 while an enemy tank is on the board, was seen in the last 20 s or was deployed in the last 20 s). Urgent = tank in the group, or a group within 8 tiles of our tower worth > 2 elixir / the tower unknown or < 50 %. Applies to defence cards, Arrows, support, pressure, survivor and counter-rule pushes. The tower tanks cheap groups (value <= 2.5, tower > 50 %, 4 s patience; was 75 %). A lone Tombstone is left alone. | handle_lane, `reserve` |
| R2 lane read | >= 80 % of >= 3 enemy deploys of the last 40 s in one lane (history rebuilt from `opponent.last_deploy_*` between calls): Giant in the OTHER lane, minimum 7 (estimate) instead of 8. | `r5_lane_read`, push section |
| R4 Giant gate | Giant (push, counter rule, chase) only with elixir read + 0.5 >= 8, no enemy tank in OUR half in the last 25 s, no enemy deploy in the chosen lane in 20 s; the other lane is tried when the chosen one fails. Verified-drained opponent no longer lowers the minimum to 6 (deliberate, 4 tests changed). Drained "bridge spam" is off while a Giant is in hand (the elixir is banked for it). | `r5_giant_gate` |
| R5 known deck | The 8 types are preloaded; the deck counts as known after 2 of them are seen (<= 1 outsider). Planned answers: Minions -> Spear Goblins/Archers/Musketeer (air), Bomber -> ranged/Knight, Goblins/Skeletons -> Valkyrie/Knight (ground surround), Archers -> Knight/Skeletons, Mini P.E.K.K.A -> Skeletons/Spear Goblins pull (never a 4-elixir card), Giant -> Cage/Mini P.E.K.K.A (existing rules). Arrows only if the group's elixir value is >= the spell cost - 0.5 while the (known) tower is above 40 %. | `DECK_PREFS` |
| R7 dead slot | A hand card unplayed 45 s (clock restarts when it leaves the hand) is played when sensible (not a spell, not Giant, not a building) and 3 elixir stay, in the lane the opponent attacks. Goblin Cage waits for a Giant (existing rule) or a Mini P.E.K.K.A (new: after 45 s dead, 4-3 plant tile). Skipped while Giant + >= 7 elixir. | block "2c)" |
| R8 | Support behind our Giant only within 6 s of the Giant crossing the river (first friendly unit in the lane at the river); a Giant never seen crossing: cancel after 14 s. `tank['cancelled']` stops further support. | block 1e |
| R13 | A defence may cost at most the group's elixir value + 1 (not against a tank); a cheaper sensible card is chosen, else the tower answers while it is above 50 %. | handle_lane |
| R14 | Crowns are counted from princess tower bars that were seen and missing > 3 s. Ahead: `lead` mode, defend only (no Giant, pressure, survivor pushes, counter rules, double-lane spend). Behind from 100 s (or overtime): `chase`: reserve 8, Giant at estimate >= 9 at the lowest-HP read tower, then support (up to 3 cards, no 1-elixir floor). Overtime, equal crowns, from 270 s: Fireball/Arrows chip at the lowest-HP tower. | `mode` |

Tower damage source for the spell rules: micro_research.md row 11 (2026 wiki fractions; the 2023 -70 % is outdated): princess towers ~30 % of a normal hit (Arrows, Fireball),
king ~20-24 %. `tower_spell_damage` uses 30 % (princess), the override multiplies it by 1.5. Spell flight (Fireball 10 t/s, Arrows 18.3 t/s, launched from the king, unverified) only
matters for moving targets; `SPELLS[...]['travel_s']` is still the old assumption.

## Tests changed on purpose (each has a comment in the test)
`test_a_nearly_dead_enemy_tower_is_finished_with_arrows` (5 % bar is now chipped), `test_ranged_and_support_cards_go_low...` and `test_a_melee_answer_is_not_followed_by_support...`
(R13 picks the 2-elixir card), `test_s10` / `test_arrows_on_a_clump_before_it_crosses_the_bridge` / round-3 Arrows trade test (R1 reserve: one more elixir),
four drained-Giant tests (R4: 8 elixir). Counter-rule and cycle tests untouched and green.

## Sim before / after (tools/sim_round5.py, 25 bot matches, approximation, see its docstring)
| | before | after |
|---|---|---|
| plays | 648 | 631 |
| elixir spent | 1980 | 1930 |
| time under 4 elixir | 65 % of match time | 37 % |
| mean share of elixir in one lane | 72 % | 73 % (unchanged: the replayed enemy still only attacks one lane) |
| Giants / of them below 7.5 elixir read | 39 / 13 | 30 / 5 (the 5 are lane-read Giants at 7.0-7.4 by design) |
| spells at nothing / casts at an enemy tower | 4 of 88 / 0 | 7 of 81 / 2 |
Per match rows in `notes/sim_round5.md`. Examples: 172930_m6 loss 49 % -> 27 % under 4 elixir and no Giant dumped at 115/137 s; m4 loss 81 % -> 40 %; Giant timing in m3 and m2 moves from 9 s / 151 s to 20 s (lane read) and later.

## Unverified / remaining
- Spells at nothing rose 4 -> 7 in the sim; the sim counts a spell "on nothing" when no logged unit is in the radius 0.8 s later, not a real miss, and the plays shift in time, so this is noise-level but not proven harmless.
- The sim cannot show whether Giants live: enemy, towers and our units are replayed. Share of elixir in one lane did not fall; only the Giants (R2) go to the other lane.
- `towers_abs` does not exist yet in `state/latest.json`; the recorder agent must publish it. Until then the override works on the fraction (< ~4 % finishes, < 12 % chips). Enemy tower fractions in the recordings are frozen, so the sim hardly exercises it (2 casts).
- Crowns come from bars missing 3 s; a recorder that reports a dead tower as 0.0 works too (counted), a flickering None for 3 s would flip lead/chase falsely.
- R10 "track age < 3 s" is not implemented (no track age in the state); R9 (opening Giant) and R6 (dead tower: king-line defence) were not in the brief and are not done; R11's 4-s subtraction of confirmed-but-unseen drags belongs to play.py.
- The deck-known path trusts unit typing; a mistyped Giant sets `tank_half_t` and blocks Giants for 25 s.
- Cage vs Mini P.E.K.K.A is a judgment call (a Mini P.E.K.K.A is not a building-targeter, so the pull is partial).
- 10 failing tests in the full suite are outside advise.py (test_collection x7, test_deploy, test_opponent_round4, test_screens): test_collection failed before my first edit; the others touch recorder code another agent owns.
