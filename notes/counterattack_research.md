# Counter-attack and offence-timing research (2026-11-26)

Machine-readable result: `data/counterattacks.json` (40 rules, source registry, constants). Loader/validator/reference matcher and
23 tests: `tests/test_counterattacks_data.py`. Nothing here was tested in a live match. Sources: the earlier notes (research_round2.md,
learned_from_videos.md, playbook.md, about 30 videos) plus, new this session, transcripts of Fuego "Master ELIXIR Counting in 2026"
(first 17 min), Abdod "How to BEAT Hard Counters" (first 11:40), Bailey OP "How To Effectively Punish" (about 2018, concept only),
Hypo "Most Popular Pushes (2026)", Ian77 "Wins in SINGLE Elixir" (keyword-filtered, not read in full), and web pages TrophyCoach
(beatdown, X-Bow, glossary), Gaming ProMax (Aug 2 2026). Sportskeeda returned HTTP 405 and Supercell support 403, so only search
snippets of those were seen (low weight). No Mohamed Light, Jack, Tilt or Orange Juice counter-push video was read: no dedicated
"defence to counter-push" transcript exists in the results I could reach; the topic is assembled from many partial statements.

## 1. Elixir maths (arithmetic is mine, inputs are sourced)
- Regen: 2.8 s per elixir single (our recordings: 2.87, n=38), 1.4 s double, 0.933 s triple (Gaming ProMax; double/triple not
  measured by us). Phases per the Supercell snippet: x1 to 2:00, x2 from 2:00, overtime 3:00 to 4:00 x2, 4:00 to 5:00 x3.
  Our match starts at 5 elixir (cards.json), so the "both at 10" reset point comes about 14 s in.
- Advantage of a defence = their cost - our cost (Knight 3 vs Wizard 5 = +2; Skeletons 1 vs Prince 5 = +4, TrophyCoach glossary).
  Counter-push budget = our elixir now + board value of survivors (a surviving 3-cost Knight is "3 on the board"). One +2 trade a
  minute for three minutes is about +6 (TrophyCoach).
- Opponent elixir after a big play from a count of 10: Golem 8 -> <=2, Lava Hound / Electro Giant -> <=3, X-Bow 6 -> <=4,
  Giant 5 -> <=5 (a trade, not a punish). They regain 3 elixir in 8.4 s (single) or 4.2 s (double). So a punish must be placed
  within about 4 s of their play; after a Golem the window is about 8 to 12 s before they can defend a 4-cost card.
- Lead needed to push: sources say "up 2 to 3 elixir" (Fuego: the push that started up two or three won the game; up one changes
  nothing). Rule used: our_elixir - opp_est >= 2 minimum, >= 3 comfortable (3 is partly my assumption).
- Defence budget: do not spend more than their push cost + 2 (repo constant); every defence 1 to 2 under their cost is a "hidden
  win" (Not Satoshi); defending a 15-elixir Golem push for 8 leaves you 7 ahead, for 14 leaves no counter-push (TrophyCoach).

## 2. Reading their elixir after a defence
1. Mirror method (Snax, Fuego): compare what each side spent since a reset point; no exact numbers needed.
2. Reset points: start of match, both at 10, start of double. Whoever plays first after both hit 10 shows the lead (waiting 4 s
   after you played = you are about 4 up).
3. Late reaction = they had just enough; instant reaction = spare elixir (Ian77).
4. If they stop playing they are accumulating, NOT low (Fuego 6:18). Gaming ProMax says the opposite; I reject it.
5. Track one or two key cards; back in hand after 4 other plays (3 with a champion) (Ian77, Not Satoshi "three-card window").
6. Exact counting stops mattering in double/triple (Ian77, Fuego); single elixir is where it pays.

## 3. Decision tree (after one of our defences, or when idle)
```
A. match_time < 45 s or they have shown < 2 plays   -> HOLD / one cheap card. No Giant.          [giant_not_before_info]
B. our_elixir <= 3                                  -> defend only.                              [no_push_low_own_elixir]
C. Did they just play (<= 4 s ago) a card in the back costing >= 4 and est <= 3?
     cost >= 7 (Golem, Lava, MK, PEKKA) and own >= 9 and Giant in hand and no building in that lane
          -> Giant, opposite lane, bridge; support 2 s later                                     [punish_golem_class_giant_opposite]
     else -> cheapest of Knight / Spear Goblins / Minions, opposite lane, own >= 5               [punish_big_back_cheap_opposite]
     cost 5 to 6 (Giant class) -> cheap chip only, own >= 6                                      [punish_giant_class_cheap_only]
D. Do we have a surviving unit near the bridge?
     hp <= 30 percent                         -> leave it                                        [survivor_weak_ignore]
     opp_est >= 6                             -> leave it, add nothing                           [survivor_but_opp_has_elixir_hold]
     enemy building alive in its lane         -> cheap card in the OTHER lane                    [survivor_building_in_lane_switch]
     their tank killer/building likely in hand-> HOLD / cycle                                    [no_push_when_key_counter_in_cycle]
     Knight                                   -> Musketeer behind (offset ~1.6 tiles)            [survivor_knight_add_musketeer]
     Mini P.E.K.K.A                           -> Musketeer/Archers/Knight behind                 [survivor_minipekka_add_ranged]
     Musketeer/Archers (behind tower)         -> Giant in front, own >= 8, opp <= 4              [survivor_ranged_add_giant]
     Knight/Mini + own >= 8, opp <= 3, Giant  -> Giant directly behind, then ranged support +2 s [survivor_melee_giant_behind]
E. Nothing survived and they are not low:  opp_est >= 7 -> cycle, no push                         [no_push_opp_full_no_survivor]
   nothing survived, cheap defence (>= 2 under their push), opp <= 4 -> cheap card opposite lane [punish_after_cheap_defence_swap_lane]
F. Push already running: support 1.5 to 3 s after the tank, behind it; keep Arrows + 3 elixir for a swarm; Arrows at once on a swarm
   dropped on the tank; Fireball on the defender cluster when a second troop steps in; one small fast card in the other lane
   (split) when the tank reaches the bridge; Arrows finish a tower <= 8 percent.
G. Lane: survivor's lane > opposite of defence when nothing survived > alternate after a completed push (if towers within 15 points)
   > lower enemy tower. Two failed pushes in a lane -> other lane.
H. Phase: double (from 2:00) Giant push at own >= 8 (9 in single); never sit at >= 9.5 in double; overtime alternate lanes in small
   pushes and keep a small spell for the tower finish.
```

## 4. Top 15 rules (by support)
1. Punish a 4+ elixir play in the back (est <= 3) with ONE cheap card in the opposite lane within about 4 s. 10 sources. High.
2. Defend with the cheapest sufficient card and let the tower tank so the defender survives. 8 sources. High.
3. Survivor + one support card behind it (3-elixir defence becomes a 6-elixir push). 6 sources. High.
4. Golem/Lava class in the back (opp <= 2): all-in opposite lane is allowed (Giant + support), 6 sources. Medium (small-push camp disagrees).
5. Do not send the Giant while their tank killer/building is in cycle; go inside the 4-play window after it is used. 6 sources. High.
6. No Giant in the first 45 s / before two enemy plays. 5 sources. High.
7. Switch lane after a completed push; never attack where their answer is. 5 sources. High.
8. Keep Arrows (and 3 elixir) while the Giant pushes; Arrows at once on a swarm dropped on it. 4 sources. High.
9. Support lands 1.5 to 3 s after the tank, directly behind. Own recordings + 3. Medium.
10. Do not add cards into a lane they just defended cheaply. 5 sources. Medium.
11. Opposite lane when nothing survived. 4 sources. High.
12. Single elixir: build/defend, big push in double; Giant threshold 9 single, 8 double. 5 sources. Medium.
13. Double elixir: never sit at >= 9.5; pressure both lanes. 4 sources. High.
14. Small fast card in the other lane when the push reaches the bridge (split). 5 sources. Medium.
15. Spell on the defenders protecting the tower, not on the first troop; small spell finishes a tower at <= 8 percent. 4 sources. Medium.

## 5. Thresholds with the most support
- opp_est <= 3 after a 4+ play = punish window: 8+ sources.
- Lead >= 2 to 3 elixir before a real push: Fuego, Bailey (7 to 9 into the other lane at 2 to 3), repo rule. 3 sources.
- Counter returns after 4 other plays (3 with champion): Ian77, Not Satoshi, Fuego, Miyagi. 4 sources.
- 30 percent / 50 percent survivor health: Innvader (30), Not Satoshi (half). Only 2 sources, thresholds are repo constants.
- Giant push own elixir 9 single / 8 double: repo constants backed by Not Satoshi rule 18, Gaming ProMax, Vlakx. Medium.

## 6. Conflicts between sources
1. Leaking at 10: Not Satoshi "Beat overleveled" (wait, let it max) vs BrainDead, Not Satoshi "Secret to never lose", Gaming ProMax (never sit at 10). Resolved: wait only in the first 30 to 60 s, then cycle.
2. Idle opponent: Fuego says not playing = accumulating (high); Gaming ProMax says assume low. I follow Fuego.
3. Big push vs small push: Bailey (7 to 9 elixir all-in), Sweep (Giant + Prince is the best offence) vs Not Satoshi underlevelled and Sweep "small pushes" and Vlakx. Resolved by condition: all-in only when opp <= 2 and a Golem-class card was just played.
4. Single elixir: Ian77/Sweep say stay reactive; Ian77's single-elixir video says single is the best time to punish. Both kept: neutral board = wait, overspend = punish.
5. Overtime: Gaming ProMax says it ends on first tower DAMAGE and triple starts at 3:00; Supercell snippet says x2 until 4:00 and common knowledge says first tower DESTROYED. I follow Supercell and treat ProMax as unreliable (it is also internally inconsistent on double elixir).
6. Avoid the lane where their defence is (Vlakx control advice) vs a stable lane: kept as "alternate lanes when towers are even".
7. Cycle window "four cards" (Ian77) vs "three-card window" (Not Satoshi): the same thing.
8. Support timing: no source says "after the tank crosses the river". Sources say behind the tank (BrainDead), our wins show 1.5 to 3 s. Sportskeeda snippet says rush the opposite lane when the tank is placed, not after it crosses.
9. Heavy beatdown at low level (Not Satoshi): our deck is one; only a single source, kept as a low-confidence "prefer chip" rule.

## 7. Low-confidence items
`no_stack_into_mega_knight` (single small source), `underlevelled_prefer_chip_over_full_push` (single source), `behind_on_tower_one_double_push`
(single source), `lane_lower_tower_when_even_state` (heuristic; Not Satoshi says the lowest tower is not always best), Hog/X-Bow rules (not
our deck), the Bailey video (about 8 years old), the 0.08 Arrows tower finish (repo constant; no source for the Fireball threshold), the
"+3 lead" figure, all tile numbers (tiles_below_river 1 / 2 / 4 / 11 are my reading of the tile grid, not sourced), any claim from Sportskeeda snippets.

## 8. What was not found
No source gives (a) a tile or second count for "support after the tank crosses the river", (b) Fireball damage vs tower threshold,
(c) spell timing seconds on defenders, (d) a numeric opponent-elixir cutoff for a Giant push (7 to 9 elixir all-in at opp 2 to 3 is the only figure), (e) anything about the in-game AI bots'
elixir handling beyond Ian77's "he knows my exact elixir".

## 9. Integration hints (for the lead; I did not touch advise.py)
Copy `load_rules`, `rule_matches`, `best_rule` from the test file (stdlib only). Build a flat state dict with the key names used in `when`; missing
inputs make a clause FAIL, so the advisor must supply opp_counter_in_cycle (or leave it None: the veto then does not fire, so treat unknown tank-killer
risk as True for Giant pushes). Priorities: vetoes (hold/cycle at 89 to 99) outrank pushes (80 to 93). `lane` tokens resolve with tiles.py; `tiles_below_river` = rows
below the lower bank (1 = bridge exit, 4 = centre pull, 11 = back).
