# Game modes: what works, what was added, what still needs changes (2026-12-06)

Scope: offline reading of the code and the 461 archived matches in state/matches (all 1v1: ladder, bots, 3 Triple Draft).
No 2v2, double/triple-elixir event, mega deck or sudden-death match has ever been recorded, so everything said about those
modes below is from the code, not from a replay.

## Added (new files + one local autopilot change)

- `clash_recorder/modes.py` (tests: `tests/test_modes.py`):
  - `elixir_multiplier(samples)`: measures our bar's whole-step rises by game-clock phase. Archive: first phase 2.79 s/elixir
    (per-match medians 2.74-2.83), 120-240 s 1.40 s, >= 240 s 0.88 s. ~1.4 s in phase 0 = double-elixir event, ~0.93 s = triple.
    Only trusted when the battle was seen from its start (`tower_layout(...)["fresh_start"]`): the 3 archived late starts read
    0.88-1.5 s "in phase 0" because their game clock was wrong.
  - `tower_layout(first_state)`: princess HP at the start; `level_capped` when all four read 3052 (tournament standard: the
    archived draft matches; ladder starts at 1890-2534).
  - `teammate_evidence(unit_rows, play_times)`: friendly units that appear on our half with no play of ours. 1v1 archive: max 5
    such appearances per match and max 0.5 per play; "2v2" needs >= 6 and >= 0.4 per play. UNVERIFIED on a real 2v2 match.
  - `ModeTracker` (live, latest.json states), `detect_match(dir)` (archive), `ModeInfo.sec_per_elixir(game_t)`,
    `screen_mode(img)` ("draft_pick"). `python -m clash_recorder.modes` scans the archive: 431 ladder_1v1, 2 level_capped,
    33 unknown (too short / late starts), no false event mode, no false 2v2.
  - Mega deck: > 8 distinct names among our cards (archive never > 8) - weak, see recorder below. Sudden death: only a
    post-hoc tag `sudden_death?` (early end on one crown); 11 archived 1v1 matches match it too, so it never sets the mode.
- `autopilot.py` (backup: state/backups/20261208-m/autopilot.py): a frame `screens.classify` calls unknown that
  `modes.screen_mode` recognises as the Triple Draft pick screen is now the wait screen `draft_pick` (no tap, stop after 180 s).
  Before: the 109 saved pick-screen frames were all "unknown", so a hand draft without tools/draft_mode.py stopped the
  autopilot after 20 s (180 s in farm mode). No taps were added anywhere; no mode-selection menu handling was added.

## Per mode

### Ladder 1v1 - works (baseline everything was tuned on).

### Triple Draft / Mega Draft (level-capped)
- Works: draft pick loop (tools/draft_mode.py, draftflow.DraftRunner), drafted deck to the advisor (advise.draft_inputs /
  load_draft_deck), recorder hand prior + opponent pool (draftctx). Autopilot now waits on the pick screen.
- Breaks / needs:
  - `advise.load_draft_deck`: a partial deck (< 4 picks, e.g. state/draft_deck.json of 2026-12-06: 2 cards, "battle started
    after only 2 picks") returns None, so the advisor plays the ladder deck rules with unknown cards. Fall back to hand names.
  - Mega Draft layout (different offer count) is not supported by draftflow.find_offers (3 fixed REAL_OFFER_BOXES); mode
    tag `level_capped` without a draft_context tells the advisor its deck is unknown.
  - Card levels: tower HP and unit HP tables assume ladder levels; level-capped modes (towers 3052) should use tournament-level
    stats (advise/opponent card HP consumers, recorder towers_max).

### 2v2 (teammate on our side)
- Detection: `modes.teammate_evidence` / `ModeTracker.info().team`.
- Breaks today (all owners other than this task):
  - recorder.py: friendly tracks are typed against OUR deck prior (`type_src: "model_deck"`), so teammate units get our card
    names; `friendly_units` mixes ours and the teammate's. Needs an `owner` field per friendly track ("self" when born within
    [-4, +1] s of one of our spends near the drop, else "mate") - same rule as modes.teammate_evidence.
  - advise.py consumers that treat every friendly unit as ours: `_advise` (line ~2172 `friendly`, push/support logic),
    `round13_overlay` (~3352), the friendly loop at ~4596, ~5503 (`mine`); adv_attack.py (196, 313), adv_defense.py (231),
    adv_place.py (367, 402), adv_synergy.py (252, 347, 386), brain_defense.py (302). Teammate units can count as support/
    defence but must not be counted in our elixir trade, our cycle, or "our push already committed" checks.
  - opponent.py `OpponentModel`: one elixir pool for two opponents; `_gain` / `_advance` should double the regeneration (two
    players) and the card-cycle `CardCycle` (DECK_SIZE 8) is wrong (two decks, 16 cards). `over_budget` will fire constantly.
  - advise.regen_total / opponent_estimate_trusted (~577-592): same single-opponent assumption.
  - Tower HP: shared towers have different HP; towers_max / tower damage thresholds unverified.
  - play.py spend confirmation (CONFIRM_ELIXIR_SLACK) is per our bar: fine, our hand is still our own 4 cards.

### Double / triple elixir events
- Detection: `elixir_multiplier` -> `ModeInfo.elixir_mult` (2 or 3), `ModeInfo.sec_per_elixir(game_t)`.
- Breaks today:
  - advise.py `DOUBLE_ELIXIR_S = 118` and every `now_t >= DOUBLE_ELIXIR_S` check (counter_state ~532, `_advise` ~1712/2171,
    round13_overlay ~3358, draft_overlay ~3777, round18_overlay ~4296 `regen = 2.0/2.8 ...`, r19_building_answer ~4489
    `regen = 1.4 if ... else 2.8`, r21_reserve_gate ~5071, r23_support_gate ~5174): assume 2.8 s before 118 s. Replace the
    literals with `ModeInfo.sec_per_elixir(now_t)` and treat mult >= 2 as "double" from the start.
  - advise.regen_total (~577): hard-coded 2.8 / 1.4.
  - opponent.py `OpponentModel._gain` uses `cards.regen_seconds_per_elixir(kb, g)` (cards.json phases): needs to divide by the
    mode multiplier. `GameClock.update` uses `SEC_PER_ELIXIR0 = 2.8` to place t = 0 on the game clock: in a double/triple mode
    game_t is off, so the 120 s phase edge lands wrongly; it should use the measured rate.
  - recorder.py ~779: the clock offset `(elixir - start) * regen_seconds_per_elixir(kb, 0)`: same.
  - play.py `STALE_ELIXIR_S` / `STALE_ELIXIR_DOUBLE_S` and line ~814 (`double = t >= advise.DOUBLE_ELIXIR_S`): frozen-read
    detection assumes 2.8 s ticks; in triple elixir the bar moves every 0.93 s, so a frozen read is detected late (not unsafe).

### Mega deck (18 cards)
- Breaks: `clash_recorder/cycle.py` (DECK_SIZE 8, raises on a non-8 deck), opponent.py `CardCycle` (DECK_SIZE 8, QUEUE 4),
  recorder hand prior (names forced into our 8-card deck: an 18-card deck is invisible, which is also why modes' mega-deck
  signal is weak), advise deck models (deck_model / cycle-based "card back in hand" predictions).
- Needs: a deck source for the 18 cards (no screen read of it exists) and cycle code parametrised by deck size.

### Sudden death / overtime-only events
- No live signal. advise `OVERTIME_S = 180` and phase logic assume a 3:00 regulation. First crown wins: the advisor's tower-trade
  and "ahead -> defend" logic (`crowns_us > crowns_them` in `_advise`) is irrelevant; every princess hit ends the game.
  Needs a pre-battle screen read (event banner) that no saved frame shows yet.

## Not done (on purpose)
- No menu navigation or taps for entering modes; the autopilot only recognises the draft pick screen.
- No screen for the 2v2 VS page / event banners: no saved frame. Save one (autopilot saves unknown frames to
  state/autopilot_unknown/) and add it to modes.screen_mode with a test.
