# Executor round 5 (play.py, clash_recorder/inputs.py)

Nothing here is verified live; all behaviour is covered by unit tests with fakes (tests/test_play_round5.py).

- **Stale elixir (R11)**: the same read for more than `STALE_ELIXIR_S` = 3.2 s, below 9.9, with no batch since, marks the read stale: the tick skips
  ("the elixir read is stale"), logs `stale_elixir` / `stale_elixir_cleared`, counts `stale_skips`. The bar moves in whole steps every 2.8 s (1.4 s in double elixir),
  so 3.2 s is only just above one step: a false positive costs about one tick of play, a miss costs a 24 s freeze.
- **Own spends**: every play is an entry (slot, cost, elixir before, cumulative batch cost). Pending entries are subtracted for 1.8 s, confirmed ones for 4 s,
  both only until the read has dropped by the batch cost. Unconfirmed drags remove their entry.
- **Recovery (R12)**: 2 consecutive unconfirmed drags whose elixir reads differ by < 0.05: re-find the window, forced mouse-up (`release(force=True)`),
  re-focus, drop pending/spends, no plays for 1 s, log `recovery`. (No corner click: not asked for in the task, easy to add.)
- **Focus**: `inputs.force_foreground(api, hwnd)`: SW_SHOW/RESTORE, ALT tap (keybd_event), AttachThreadInput to the foreground and target threads, BringWindowToTop,
  SetForegroundWindow, detach, verify via GetForegroundWindow, up to 4 tries with waits 0.05/0.1/0.2 s. `WinInput.bring_to_front` returns bool and keeps `last_focus`
  ({ok, tries, holder}); `WinInput.foreground_info()` names the window holding the foreground. play.py re-tries every 2 s, doubling to 8 s on failures, logs
  `focus_failed` with the holder. autopilot can call the same two methods.
- **Unnamed card**: when exactly one ready slot has `card` null and exactly one card of the deck (state/deck_applied.json, else cards.json) has never been named in a
  hand this match, the slot is given that name (flag `guessed`) before the advisor sees it.
- **Dead slot fallback (R7)**: advisor holds, match older than 45 s, a named slot unplayed 45 s, cost <= 4, elixir - cost >= 2: play it in the nearest enemy's lane at
  the defensive spot, at most one per 10 s. `fallback_plays` in the summary.
- **Layout**: slots and targets go through `Layout.from_dict(state["layout"]).ref_to_screen` (test with the 650x1200 letterboxed layout).
- **Match summary**: `match_summary` event in exec_log.jsonl (match, plays, confirmed, unconfirmed, confirm_rate, stale_skips, focus_failures, recoveries,
  retries, gave_up, fallback_plays, named_guesses, duration_s), written when in_match has been false for 2 s, when the match id changes, and at stop.
