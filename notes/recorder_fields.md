# Recorder output fields (state/latest.json, state/fast.json, state/units.jsonl)

Written by `clash_recorder/recorder.py`. Coordinates are in the 730 x 1200 reference window unless noted. `t` is seconds since the
recorder saw the battle HUD (match clock), `wall` is Unix time. A key that is absent means "unknown", never a guess.

## latest.json, in a match (`in_match: true`)

| key | meaning |
|---|---|
| status | capture status: `ok`, `window_not_found`, occluded states |
| in_match, match | in a battle; match counter of this recorder run |
| t | match time (s) |
| elixir | our elixir including the charging part of the bar (e.g. 3.78) |
| elixir_whole | our elixir as whole-elixir steps (smoothed); the spend detector and game clock use this |
| hand | 4 slots: `{slot, state: card/empty/unknown, card, cost, name_conf (share of recent reads agreeing), hash}` |
| next_card, next_cost | the card shown as next (None until two reads agree) |
| towers | tower health as fractions 0..1 (`enemy_left/right/king`, `your_left/right/king`); an unproven empty king bar is None |
| towers_abs | tower hit points (from the digits, else fraction x max) |
| tower_hp_abs | same values as `towers_abs` (older name; advise.py still falls back to it, so it stays) |
| towers_conf / towers_src | confidence 0..1 and source per tower (`digits+bar`, `bar`, `no_bar`, ...) |
| hp_loss_rate | per tower, HP fraction lost per second recently |
| towers_pending / towers_hidden | towers whose new reading is not yet confirmed / that are covered |
| towers_max | max HP of a princess tower (`enemy_princess`, `your_princess`) |
| last_spend, spends | detected drops of our elixir `{t, wall, drop, before, after}` (last one / recent list) |
| perception | quality of this frame's perception (typing rate, mean confidence, layout, stale/ghost counters, `poor` reasons) |
| enemy_deploy | per our tower: enemy units near it (`units`, `n`, `nearest_d`, `tower_hp`) |
| tower_threat | per our tower: `losing`, `hp_loss_rate`, `n_enemies`, `unseen`, `hidden` |
| game_t, clock | game time (s since the game started) and how it was found (`offset_s`, `src`, `late_start`) |
| hud_covered | the hand strip has been unreadable for a while (taskbar over the window?) |
| enemy_cards | the opponent model's recent enemy plays, grouped with the units on the arena |
| draft | Triple Draft context of this battle (`deck`, `opp_pool`, `opp_rows`, `opp_seen`) or None |
| opponent | opponent model snapshot (elixir estimate and range, deploys seen, last deploy, cycle) |
| enemy_units, friendly_units | units on the arena, fields below |
| wall | Unix time of the frame |

## latest.json, always

| key | meaning |
|---|---|
| cover | when another window covers the game: `{src, points (of 9), by: window titles}` |
| layout | detected game layout inside the window (name, confidence, viewport, arena) |
| window | game window on screen in physical pixels, plus `screen_w/h` |
| capture_wall | Unix time the frame was grabbed |
| loop_ms | frame pick-up to state built (ms) |
| timing_ms, timing_avg_ms | ms per stage for this frame / running average (`write` = previous frame's write) |
| frame_age_ms | frame grabbed -> picked up |
| fps | loop rate (EMA) |
| latency_ms | frame grabbed -> state serialised |

Outside a match only `status, in_match, match, elixir (None), hand ([]), wall` plus the "always" keys are written.
fast.json = the subset of these keys a decision needs (`recorder._fast_state`).

## A unit (enemy_units / friendly_units, units.jsonl `units`)

| key | meaning |
|---|---|
| team | `enemy` or `friendly` (badge / health bar colour: red / blue) |
| x, y | badge position |
| side | `your_half` / `opponent_half` |
| hp | health fraction from the bar (see hp_conf) |
| type | card name, or None when not named |
| stale | the unit was not seen this frame; position is held |
| track_id, age_s | tracker id and how long the track exists (s) |
| vx, vy | velocity (px/s) |
| type_p | probability of `type` |
| type_src | which namer gave the type: `svm` (real-crop classifier, data/unit_svm), `model` (older sprite model) |
| candidates | top names `[name, p]` (latest.json up to 3 with 3 decimals; units.jsonl top 3, 2 decimals) |
| coarse | size / role classes of the unit: `air_ground`, `speed`, `range`, `hp_class`, `archetype` (latest.json adds `p`; units.jsonl drops it) |
| p_not_unit | probability the detection is decoration (latest.json only) |
| hp_conf, hp_src | how far `hp` can be trusted (`bar`, `nobar`, `held`, `unconfirmed`, `reset`); below 0.8 `hp` is not fresh |
| ranged | the unit was seen attacking from range |
| type_behaviour, type_model | when behaviour relabelled a ranged unit: the behaviour name and the classifier's original name |
| gx, gy, g_src | ground position (badge + per-card offset) and how it was found |

Removed 2026-12-07: `group` (the coarse values joined into one string) repeated `coarse` and no consumer read it.

## units.jsonl

One row per `units_log_interval_s` (0.25 s): `{run, match, t, units: [unit...]}`, units as above.

## Crop folders

* `state/unit_crops`, `state/unit_crops_wide`: enemy units, `<run>_m<match>_t<t*10>_<n>.png` (one per 30 px cell and 4 s bucket,
  200 per match, 3000 per run). Labels: data/audit/unit_labels_*.json.
* `state/unit_crops_friendly` (2026-12-07): OUR units in the wide window, `<run>_m<match>_t<t*10>_f<n>.png` + a `.json` sidecar
  `{label, source: card_played, team: friendly, run, match, t, x, y, track_id, recognised_as}`. Label = the card of the `card_played`
  event when a new friendly track appears on our half within 1.5 s of it (clash_recorder/friendly_crops.py; spells skipped, overlapping
  plays dropped, 120 per match, 2000 per run). Blue team colour: train on them only as their own data, see tools/train_unit_svm.py --friendly.
