# Perception audit (round 9, 2026-11-26)

Tools: `tools/audit_perception.py` (recorded-file rates per match), `tools/audit_units.py` (typing vs by-eye labels), `tools/audit_link.py`
(crop -> recorded row), `tools/audit_snap.py` (passive sniffer: copies last_frame.jpg + latest.json pairs to state/audit_snaps/ while a match
runs; start it next to the recorder, it touches nothing), `tools/add_gold_from_labels.py`. Labels: `data/audit/unit_labels_20261126.json`
(426 wide crops, labelled blind, i.e. without the recorder output visible).

## What is proven
* **Which code ran.** The live process of 21:13 is NEW code: latest.json carries `layout` (650x1200@0.560, confidence 1.0), unit `type_src`
  ("model_deck"), `recorder_stdout.log` says "unit track typing: model loaded" for the three newest runs. The first run of the day (20261126-172930)
  has no layout/typing fields in its rows. So the defects below are NOT stale code.
* **Tower HP: a ratchet pinned towers to a misread.** Frame of 211320 m1 at "Time left 1:53": our left tower 851, our right 1890; recorder
  published left = 9 ("digits+bar+held", conf 0.3) from 12.6 s on. Frame at "0:51": our king 3054 (full bar), enemy right 1708; latest.json at 123 s said
  king 0.222 (687 HP) and enemy right 0.648 (1134). Two causes in `TowerTracker`: a digit read below 3 % of the maximum was accepted whatever the bar
  said, and HP could never rise, so every honest later read became "+held". The same values recur in different matches (9: 210146 m2, 211008 m1,
  211320 m1; 15: 203539, 210146 m1, 211320; 687: 210146 m2, 211008 m1, 211320): quantised misreads, not damage.
* **Where the 9 / 15 come from (found with 320 frame+json pairs of the live match, state/audit_snaps).** 0.005 x 1890 = 9 and 0.005 x 3052 = 15: it is the
  old fallback "empty-looking bar with the plate shown" (`hp = 0.005 * max`). The bar fill is NOT found when (a) the fill is small and the printed number covers
  the left end of the bar (145 HP of 1890 read fill 0 of 71 px, 276 HP too) or (b) the fill colour is not matched for a frame; the old code then trusted the
  bar over correct digits (1890 read right, bar frac 0.0 -> published 9) and the ratchet kept it. Fixed in `TowerTracker._candidate` (a number under 25 % of
  the maximum agrees with a bar under 15 %) and by the continuity rule ("digits_continuity", "bar_empty_ignored"). On the same pairs the reader read
  digits correctly on every clean frame (e.g. 1890/931, 1476/669, 145).
* **A game split into two "matches".** In the sniffed run the same game became match 1 and match 2 (t restarted at 3.1 s with towers 1476/669 carried over):
  HUD lost for longer than `match_end_grace_s`. Not fixed (needs the cause: emote/overlay or window cover).
* **The 1.8k-in-one-sample towers were not hits.** 210146 m2 32.0 s: our right tower 1890 -> 9 with no enemy unit within 200 px of it (nearest: Goblins/Bomber
  at y 290-350, our tower y 552). 211008 m1 48.3 s: 1458 -> 9 while one (dying, pink silhouette) Mini P.E.K.K.A + a Giant stood at the tower; the
  opponent deck there (Musketeer, Giant, Mini P.E.K.K.A, Goblins, Skeletons, Archers, Valkyrie) has no spell; a Mini P.E.K.K.A does ~200 per 1.6 s. King
  2926 -> 687 (46 s) and 2636 -> 687 (81 s): same number twice. What I could NOT prove is the exact pixel cause of each misread (no frame was saved for those
  seconds; the m2 / 211008 matches were cut by recorder restarts and never archived). Not a Giant Skeleton / spell: nothing in the crops (Giant, Mini
  P.E.K.K.A, Goblins, Skeletons, Valkyrie, Musketeer) can do it.
* **Ghost units.** Untyped (or wrongly typed "Giant") detections that never move inside an enemy tower sprite: (148..172, 188..208), (156,160), (304,104),
  (402,144). 10 % of all enemy detections in 210146 m2 (mean 5.75 enemy units per row), 16 % in 172930 m7, 6 % in 172930 m9. 172930 m9 charged a
  stationary typed "Giant" at (160,160) as four 5-elixir deployments (elixir charged 114 against at most 86.6 regenerable).
* **Dying units.** The pink/red translucent silhouette with a nearly empty bar (death animation) is read as a live unit for 1-1.5 s (a "Valkyrie" hp 0.0 at
  our king, 45.0-46.3 s in 210146 m2). Colour alone cannot reject them: best threshold recalled 13/16 at 44 false positives (red caps, red trousers, pink
  arena). NOT fixed; advise.py should discount units with hp <= 0.05.
* **Late enemy tracks.** In 211008 m1 the badge of the unit that became the "Mini P.E.K.K.A" was hidden from 38.7 s to 44.8 s (our Giant stood on it, 6 s
  gap) and returned at (410,450) as a new track, age 0. The track builder forgot units after 1.2 s.
* **Hand flicker.** `analyze` named a slot with the exemplar identifier and took the cost from the NAME, so nothing contradicted "Minions" on a 6-cost drop;
  the live self-learning had added 70 `exemplars/*/auto_*.png` (greyed, sheened crops) which makes the exemplar path confusable.
* **Layout.** Crown positions of the four princess plates measured on 72 saved rectified frames (41 matches): std 1-4 ref px, nothing beyond +-10 px, tower
  sprites inside `tiles.TOWER_SPRITES`. No layout mapping error found (latest run: window 650x1200, confidence 1.0, last frame towers where expected).

## Error rates (before = what the live recorder wrote, after = this round's code; 226 labelled real-unit crops from 5 matches)
Single crop, `tools/audit_units.py`:

| | named | right | wrong | precision when named | non-unit crops still named |
|---|---|---|---|---|---|
| recorded type (live, tracks, old library) | 36.7 % | 26.1 % | 10.6 % | 71 % | 15.8 % |
| old model, one crop | 50.9 % | 37.2 % | 13.7 % | 73 % | 13.7 % |
| new library, leave-one-MATCH-out (new decks) | 50.9 % | 37.2 % | 13.7 % | 73 % | 16.4 % |
| new library, leave-one-30 s-group-out (deck seen before) | 53.5 % | 43.8 % | 9.7 % | 82 % | 16.4 % |
| wide-crop model (252 wide crops only), leave-one-match-out | 38.5 % | 17.7 % | 20.8 % | 46 % | 17.8 % |

The new library helps only when the opponent's cards have been labelled before: classes added with real crops: Elixir Golem 13, Barbarians 8, Suspicious Bush 11,
Goblin Giant 10 and Golden Knight 8 (the last two about 75 % sure by eye), plus 77 non-unit crops (towers, king, banners, spells); thinning more crops of the
11 old classes made new decks worse (match-LOO wrong 13.7 -> 19 %), so they were not added. The wide model is clearly worse: not shipped (a second wide model
needs far more than 252 labelled crops). Big units asked for: Giant Skeleton, P.E.K.K.A, Prince, Mega Knight, Golem are in the 111-card candidate set; NO real crop
of them exists in 2627 saved crops (none seen in a match), so they stay art-only (top-5 about 50 %).
Typing rate of fresh enemy detections (recorded): 172930 m9 69 %, 203539 m1 0 %, 210146 m1 2 %, 210146 m2 82 %, 211008 m1 37 %, 211320 m1 30 %. The newest
opponents play decks the library has never seen (Elixir Golem, Suspicious Bush, Golden Knight, Goblin Giant, Barbarians), which is why most deploys are '?'.
Ground truth in the 426 crops: 130 are not units (towers, king, banners, spell, clock only), 16 dying silhouettes, 54 units I could not name.

Components without enough ground truth (honest): hand names 4/4 and elixir 7.08 vs 7 on the one clean live frame; tower digits read correctly on every
clean frame tested (1890, 3054/3096, 1750); everything else only from consistency checks. Deploy over-count (elixir charged / most the opponent can have had):
172930 m9 1.32, 210146 m1 1.30, 211008 m1 1.08, 210146 m2 1.03, 203539 m1 0.99, 211320 m1 0.43 (> 1 is impossible = over-count; < 1 says nothing).
Ranked by damage to decisions: (1) tower HP (ratchet: wrong finish/defence decisions all match), (2) typing coverage (new decks: 70-98 % '?'), (3) ghosts and
dying units (phantom threats, charged elixir), (4) late tracks, (5) hand flicker, (6) layout/elixir (fine).

## Changes (all in recorder-side files; tests in tests/test_towers_round9.py, test_perception_round9.py, test_hand_round9.py)
* `towers.py`: drop plausibility (`DROP_BASE`, `DROP_RATE`, 3 confirming reads), `RAISE_CONFIRM` undoes a held low value, small number needs a near-empty bar,
  max HP = most common full read, `hp_loss_rate` per tower (HP/s over 1 s of believed values), `towers_pending`, `towers_quality`.
* `units.py` `GhostFilter` (stationary 3 s inside an enemy tower box, typed buildings kept), wired in `recorder.py`.
* `unit_types.py`: `UnitTrackBuilder` keeps a track through an occlusion up to 7 s (velocity or "ahead of it" gate).
* `analyze.py`/`handart.py`/`recorder.py`: drop-cost digit read for every slot; a name whose library cost differs is discarded; cost penalty 0.12 -> 0.25;
  a held name is replaced only with the full vote; hand entries carry `name_conf` and the read `cost`.
* latest.json: `perception` {typing_rate, mean_conf, layout_conf, layout_native, stale_frames, stale_units, ghost_filter, tower_pending, tower_corrections,
  enemy_fresh, poor[]}, `hp_loss_rate`, `towers_pending`, `last_spend` / `spends` ({t, wall, drop, before, after}), timeline rows carry `towers_raw`, `towers_src`.
* Library: `data/unit_sprites` + 150 gold crops (provenance in labels.json), features rebuilt (`build_unit_sprites.py build`; params NOT refitted).

## For the improver (advise.py / play.py)
* Use `hp_loss_rate[tower] >= 400` as "unknown big hit"; `towers_pending` non-empty = a drop is being checked (do not react to the number yet).
* Confirm a drag with `last_spend.t` newer than the click and `drop` close to the card cost, not only the slot picture.
* Ignore units with `hp <= 0.05` that are stationary for threats (dying silhouettes); treat `perception.poor` containing `typing_rate<0.3` as "enemy types unknown":
  fall back to `coarse`/`group`.
* Hand: `name_conf` < 0.6 or `cost` that disagrees with the card = do not drag.

## Not verified / remaining
Nothing here was run in a live match. The towers digit misread cause is unproven (no frames); `towers_raw` in the timeline will show it next time. Friendly
ghosts are not filtered. The 7 s occlusion bridge can glue two different units (affects typing/age only, not deploy counting). Dying silhouettes remain.

## Recorder cycle 2 (2026-11-26 23:21-23:5x), backups state/backups/*-recorder2/
Measured, then changed (tests: tests/test_recorder_cycle2.py; old tests updated where the behaviour changed on purpose: test_opponent_cards,
test_opponent_round4 group_cost, test_track_typing schedule + units.jsonl fields).
* **Lag (live, 2 min sampler reading latest.json/fast.json during a match).** Before this cycle's edits: state age when read 75 ms median /
  136 p90, latency 39 / 75, loop 39 / 74, fps 18.5 median. Per stage medians/p90: capture 28/32 (own thread), units 10/28, towers 5/10,
  track 5/8, write 3/4.5, hand 3.7/61. The hand stage was > 20 ms on 37 % of frames (43 ms median then); loop mean 42 ms vs 32 ms without those.
  Why fps ~19 and not 30: a 30 Hz rate needs a loop under ~28 ms plus the wait for a fresh grab (max_frame_age 4 ms, grab every 16.7 ms).
  Fix: `SlotCache(settle=True)` in the live recorder (a card sliding in / fading is identified once it holds still; refresh every 150 reuses).
  Tried and REVERTED: starting the badge detector before the tower read (tower stage 5 -> 34 ms from GIL contention, loop worse).
  Second sample after the first landing (contaminated: my full pytest ran at the same time): hand > 20 ms 37 % -> 22 %.
* **Opponent elixir / deploy counting.** Badge/bar split (live since 23:15): before 20 matches vs after 4: deploys/min 9.1 -> 9.95, over_budget
  share 0.22 -> 0.28, charged/regen 0.97 -> 1.06, enemy detections per row 1.52 -> 2.27. Root cause of the over-count is older: the model is
  fed every frame (~20 Hz) but was tuned at 3-4 Hz; replaying the same 24 matches from units.jsonl (4 Hz) gives over_budget 16 % and
  charged/regen 0.80. Fix: `OPP_FEED_S = 0.25` in recorder.py; `group_cost` charges each card type once per deployment (deck has one copy).
* **'4 x Mini P.E.K.K.A' (220241_m13 24.9 s)**: the recorder published ONE Mini P.E.K.K.A; the 4 is advise.py's lane group count (Goblins,
  untyped, a stale copy) labelled with `tank_of` (for the improver). Same-x pairs 16-19 px apart (5 % of detections) are real skeleton/goblin
  files (checked on frames), not duplicates. Stale entries are 37 % of published enemy units; 1113 were single-row blips between fresh rows.
* **Improver cycle 5 asks**: units.jsonl now keeps compact `coarse` (no p), `group`, `candidates` (top 3), `hp_src`; `stale` only after the
  badge is missing 0.2 s (`units.STALE_AFTER_S`); a unit still detected after 1.5 s of hp <= 0.05 gets its last healthy hp back with
  `hp_src: "held"` (17 tracks tonight had >= 1.5 s of fresh near-zero reads); a named track keeps its name unless a later call names a different
  card with p >= 0.7 (`track_typing._merge_guess`).
* **Typing coverage (lone units)**: on the 226 labelled real crops linked to their rows (match left out of the gold set), the model on the crop
  itself is right 42 / 48 / 46 / 48 % at track age < 0.6 / 0.6-1.5 / 1.5-4 / >= 4 s, but the RECORDED type is right 16 / 57 / 30 / 23 %: old
  tracks keep an early guess (calls at samples 1,3,9,27,81,243 = all in the first 1.35 s at 20 fps, crops only at calls). Fix: calls by age
  (0, 0.4, 1.2, 2.5, 4.5, 7.5, 11, 16 s) + one at the river crossing, a crop every 0.35 s. NOT yet measured live (needs a few matches:
  recorded-right by age bucket, same script). The model still abstains on ~40 % of crops: coverage is also a model/gold-set limit.
* **Spear Goblins vs Goblins**: no gold crop of Spear Goblins exists; the 53 'Goblins' gold crops are all dagger Goblins; by eye I could not
  separate them reliably on 67x61 crops. Not fixed. Best discriminator is behaviour (Spear Goblins stop ~5.5 tiles short, Goblins walk to contact).
* Not done: dying silhouettes.
* **Improver cycle 6 asks** (landed ~23:58): enemy detections on our princess plates with track age <= 0.5 s are dropped
  (`recorder.enemy_ghost_on_our_tower`; tonight's 23:xx data: 13 rows / 7 tracks, while 314 rows of older tracks in that zone are kept);
  within 1.5 s of a king's first read, 3 newest reads that agree (within 12 % of the max) on a value far from the believed one re-seed it
  with its history (`towers.KING_FIRST_*`, src "+first_reseeded"), so a 3056 -> 678 -> 2500 start ends at ~2490 with no fake hp_loss_rate; `towers_max` (learned max HP per team_princess / team_king) is in
  latest.json, fast.json and the match_end event (not in match_start: it is learned from the first reads). Live vs units.jsonl stale mismatch:
  both are written from the same list in recorder.py; the difference is the 0.25 s log sampling. With STALE_AFTER_S the live flag now needs
  0.2 s missing; the plate ghosts are dropped in both.
* Clean live lag sample after the settle rule (23:46, nothing else of mine running): state age 81 / 152 ms, latency 41 / 79, loop 40 / 78,
  fps 18.1; hand > 20 ms on 25 % of frames (was 37 %), units 19 / 33 (machine load varied: units was 10 / 28 in the before sample). fps did NOT
  improve: the loop is still ~40-45 ms. Next: the remaining hand spikes (an unreadable greyed drop digit was re-read on every frame for every
  slot: now read once per picture, landed 23:48, not yet measured live) and the badge detector (3 colour profiles x 4-5 ms, CC + Python loop).

## Recorder cycle 3 (2026-11-27 00:00-00:3x), backups state/backups/20261127-000050-recorder3/
Tests: tests/test_recorder_cycle3.py (8 tests). Full suite: only the known unrelated failures.
* **Live before (00:02, 2 min, 1745 in-match states):** state age 77 / 142 ms (median / p90), loop 38 / 75, fps 18.4, stage medians / p90:
  capture 29.6 / 32.7 (own thread), towers 4.0 / 10.5, hand 2.2 / **56.8**, units **19.1 / 35.9**, track 4.8 / 7.8, write 3.3 / 4.6.
* **Badge detector (units.py `_components`).** cProfile on 120 saved frames: connectedComponentsWithStats was ~50 % of the detector (3 x ~3 ms;
  the stats pass, plain labelling is ~1 ms), the Python loop over all 85-340 components per profile ~1.4 ms. The masks are sparse (2 % of the
  arena): findContours(RETR_CCOMP, top level) gives every component's exact box in ~1 ms, only badge-sized boxes are labelled again inside the box.
  Same components (test against the full labelling on 12 fixtures, incl. components inside holes), same `detect_units` output on **246 of 246**
  saved battle frames (ends/*last_hud + audit_snaps + fixtures, compared field by field: team, x, y, hp, bar). Offline, same machine, live
  recorder running: detect_units 21.1 -> 12.5 ms median single-threaded (pool: 12.3 -> 10.3; the machine was loaded, numbers noisy).
* **Hand spikes (analyze.SlotCache keep=4, live only).** A card flips between its coloured and greyed picture whenever elixir crosses its cost;
  each flip was a cache miss (identify + digit read). The cache now keeps the last 4 other pictures per slot with their result (same picture =
  same identification, so the output is unchanged; only the work is skipped). Not measured live yet.
* **Live after: NOT measured.** The code was live from the 00:18 / 00:21 reloads, but the autopilot sat on the result screen from ~00:20
  ('play_again_failed', tapping result_ok every 4 s) and no match started before the end of my window. Next owner: run a 2-min sample
  (`python tools/live_sample.py 120 out.json` during a match: stage medians/p90 from latest.json `timing_ms`) and compare with the 'before' line above.
* **Spear Goblins by behaviour (track_typing.stop_update).** Per enemy track: moved >= 2 tiles, then held within 0.35 tile for >= 1 s on our
  half with the nearest target (our tower sprite box or a fresh friendly badge) 3.5-7.5 tiles away -> `ranged: True` (sticky; never after a
  contact stop <= 2 tiles). Replay over the archive (units.jsonl): flagged 23 % of Archers tracks (81 % of the Archers that stopped on our
  half) but also 19 of 51 stopped melee tracks (Mini P.E.K.K.A, Giant, Skeleton Army, Skeletons: held by a defender whose badge was missed),
  and 50 of 106 stopped 'Goblins'. Mixture estimate: only a third to a half of the flagged 'Goblins' are Spear Goblins, so the type is NOT
  replaced: published as `ranged` + `type_behaviour: "Spear Goblins"` (latest.json and units.jsonl); `track_typing.RELABEL_BY_BEHAVIOUR = True`
  turns the relabel on (type_src "model+behaviour", `type_model` keeps the model name). Threshold sweeps (3.5-4.5 tiles, 1-2 s) did not
  separate melee from ranged better. Needs labelled Spear Goblins crops to verify.
* **Dying silhouettes: NOT changed (measured unsafe).** Replay (units.jsonl since 20261126): of tracks whose bar fell to <= 0.05 (not 'held')
  while standing still within 1.5 s, 291 of 589 lived on (285 read > 0.3 later). With 'last healthy read <= 0.3' still 97 of 257 lived on.
  Of low-hp tracks that vanished, 498 came back vs 505 ended. Hiding them or ending their echo early would hide live attackers; the recorder
  has no reliable live cue (the advisor's round 9 rule with the tower-loss guard stays the safety). A visual cue (pink/white sprite) is next.
* **Improver cycle 7 asks.** (1) Swarm pieces as separate deploys: on the 10 matches since the cycle-2 fix (>= 23:50), 4 of 40 swarm deploys
  were a follow-on single piece of the same family within 3 s / 130 px (8 elixir over 10 matches): minor. A different over-count is visible:
  one deployment typed Archers + Goblins + Minion Horde (10 elixir, 235921_m1 209.5 s) = mixed typing of one swarm, charged per type.
  (2) Friendly typing: 232030_m1 predates the cycle-2 call schedule; the newest matches type 80-85 % of friendly rows; the rest are stale
  echoes (~45 %), tracks < 0.4 s old (~20 %), and model abstentions (p < 0.5, ~35 %). (3) King activation: two causes found and fixed
  (towers.py): 235921_m2 74 s first read 3096 at bar 0.418 made the king max 7407 (published 7407 then 3056): a king max from a partial bar is
  used only if it agrees with princess max x 1.617 (+-20 %); 235921_m3 27.5-30 s bar 0.222 while digits read 3050/3004/2674 (conf 0.58-0.68):
  on a king, confident digits continuing the believed value now beat the bar, and a bar-only king fast drop is not confirmed while a confident
  number from the last 2 s is far above it. Replay of 43 matches' raw king reads: drops >= 1000 hp in one 0.25 s step 3 -> 2, reads > 4500
  3 -> 0. The 2 left are bar-only 0.222 reads with no digits (231530_m2 164.7 s, 220241_m7 178.2 s); frac 0.222 recurs (58 raw reads, 50
  without digits) and looks like a fixed misread, but 4 had agreeing low digits, so it is not special-cased.
