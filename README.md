# clash_recorder

Read-only watcher for the Clash Royale window (Google Play Games on PC). It never sends input.
It reads your elixir and your four-card hand from the window many times a second and keeps
text files up to date, so Claude can read `state/latest.json` instead of taking screenshots.

## Install and run

```powershell
cd clash_recorder
python -m pip install -r requirements.txt
python -m pytest -q                       # 124 tests: saved frames, a fake-window run of the live loop, and a fake-mouse run of the executor
python -m clash_recorder snapshot         # one capture + ROI overlay; checks window lookup
python -m clash_recorder run --hz 10      # start recording; Ctrl+C to stop
python -m clash_recorder summarize        # per-match plays, elixir spent, time at full elixir
python overlay.py                         # boxes over the game window showing what the recorder sees (click-through, hidden from the recorder's capture); `--demo --title Notepad` tries it without the game
```

The Clash Royale window must be visible and not covered by another window (including the
Claude app). If it is covered, `latest.json` says `"status": "occluded"` and nothing is read.

## Files it writes (state/)

| File | Content |
|---|---|
| `latest.json` | current status, match number, seconds since match start, elixir, hand (4 slots) |
| `events.jsonl` | `match_start`, `card_played`, `card_drawn`, `card_replaced`, `match_end` with elixir before/after |
| `timeline.jsonl` | elixir sampled every 0.25 s during a match |
| `last_frame.jpg` | the game window, refreshed about once a second, for when an image is needed |
| `units.jsonl` | every 0.25 s: team (enemy/friendly), position (reference-window px) and side of the river for each detected troop |
| `ends/<run>_m<N>_{last_hud,after_first,after_2s,after_grace}.jpg` | the last battle frame, the first frame without the HUD, one 2 s later, and one at the match end (5 s), saved at every match end; crowns are read on all post-HUD frames; the `match_end` event also carries `towers_at_end` |
| `unit_crops/*.png` | a few crops of enemy troops, to be named by eye |
| `slot_debug.jsonl` | for any slot that stays unnamed over 1.5 s: the top 3 candidate cards and their scores, every 0.5 s |
| `unknown_cards/<hash>.png` | crops of hand cards the identifier could not name, to be added to `exemplars/<Card>/` by eye |

Card names come from `exemplars/<Card name>/*.png`: labeled slot crops, matched by normalized
correlation. A card you cannot afford is drawn greyed out with a sweeping sheen, so each card
needs a few examples (colored and grey). The library has about 98 crops for 9 cards (Arrows, Fireball,
Knight, Archers, Mini P.E.K.K.A, Minions, Giant, Musketeer, Spear Goblins) plus chat-message overlays. To add a card, drop its crop into
a new folder; unrecognized crops are saved to `state/unknown_cards/` for this.

A real play is an elixir drop. Picking a card up and putting it back, or the card sliding in,
is ignored by `summarize`. Rapid plays inside 0.7 s merge into one drop (the size shows it).

## Troop detection (units.py)

Every troop carries a level badge: red square for the opponent, blue for you. The detector
finds those squares (right size, white digit inside) and reports team and position. Verified on
saved frames: 7 of 7 and 4 of 4 enemy badges counted correctly, 0 on an empty field, and the
red banner on an enemy tower is excluded. Not verified: friendly badges (seen only on damaged
units), the right-hand tower banner exclusion, other skins, evolved or hero units.
Known misses: a unit's first ~second shows a round deploy timer instead of the badge; units
hidden behind a tower or other sprites. It does not say what a unit IS; that needs labeled
sprite examples built from `unit_crops/`.

## Tower health (towers.py)

Each princess tower has a bar beside its crown icon: a coloured fill then a dark remainder. The
reader reports the fill as a fraction (0 to 1) in `latest.json` and in every `timeline.jsonl`
row, and `summarize` lists when each tower was first hit and when it was destroyed. Verified on
4 saved frames, within about 0.02 of the printed numbers (107 of 420, 1281 of 1400); a destroyed
tower reads null in a single frame. The raw bar flickers (the crown animation or hit effects cover it for a sample or two, and an overlapping sprite can shift the reading by ~0.1), so `summarize` median-filters the series, forbids health from rising, and calls a tower destroyed only when its bar stays gone for about 1.25 s. Regression-tested on a real recording where one blank sample had been misread as a destroyed tower. Not read: the printed number itself, king towers, towers in other arenas.

## King tower and result

The enemy King Tower has a wider, gold-framed bar at the top of the arena that only appears once it is hit;
`enemy_king` reads null until then. It is found by its gold frame (the plate sits at different heights in
different matches) and a visible frame with no fill reads near 0, because a king with a few HP left has a
sub-pixel fill. Verified on three saved frames (109 HP, 28 HP, and another match's nearly dead king). Your
own king tower is not read. At match end the recorder reads the crown banner ("You" with three
crown slots) and writes `you_crowns` and, for 3, `result_hint: three_crown_win` into the
`match_end` event; verified on two 3-crown wins, unverified for 0-2 crowns and losses. A king
tower kill ends the match immediately with three crowns, so a short match with a princess tower
still standing is normal.

Card names stay attached to a slot: once a card is named, later greyed or half-slid views of the
same occupied slot keep that name until the slot empties.

## Robustness (added after a review of the live loop)

An exception on one frame is logged to `state/errors.log` and the loop carries on. The state file is
replaced with retries because Windows refuses to replace a file that a reader has open. The window
finder needs a title that starts with "Clash Royale" and a portrait shape, so a browser tab with
that name is ignored. The covered-window check samples nine points, three of them on the bottom edge where an auto-hide taskbar pops up. If the taskbar still hides the elixir icon, three readable princess tower bars keep the battle on (elixir and hand read as unknown for those frames). `latest.json` carries
`loop_ms` and the window rectangle. The match-end grace is 5 s so the emote panel (which covers the
elixir icon) does not split a match. `summarize` skips a half-written last line. `tests/test_recorder_loop.py`
runs the real loop against a fake window and clock fed from saved frames.

## Knowledge and advice layer

- `cards.json`: 48 cards with cost, what they hit, roles and generally effective answers. Written from
  Claude's memory; nine costs were read off the in-game badge and are marked `observed`. Qualitative,
  not current-meta data. The elixir regeneration rate (2.87 s per elixir, 38 segments) was measured from
  this account's own timelines; double and triple elixir timings are unverified.
- Troop health: a damaged troop shows a small bar beside its badge; `units.jsonl` and `latest.json` carry `hp`
  (1.0 when no bar is shown). Verified on one damaged friendly unit; enemy bar colours are assumed.
- Static filter: badge-like detections in the first 1.5 s of a battle (tower art) are ignored for that match.
- `opponent` in `latest.json`: an estimate of the opponent's elixir from when their troops appear, with a
  low/high band. Each deploy is charged an assumed cost (4 for one unit, 3 for a group) because the recorder
  does not yet know troop types. `enemy_deploy` events are logged.
- `python advise.py`: one call (about 0.3 s) that reads `state/latest.json` and prints the single best play
  with screenshot-frame click coordinates. It never clicks. Rules are heuristics, untested against real defense.

## Fixes and additions from the first real ladder games (2026-11-25)

- **Names stuck on None (root cause of most unnamed plays):** the hand tracker committed a slot before the card's
  name had settled and never updated it, so `latest.json` showed `card: null` for a whole stay and `card_played`
  events carried no name. A name that settles later is now adopted (regression-tested).
- **Enemy badges in dark arenas:** the sand-coloured Builder's Workshop arena draws darker crimson badges that the
  first colour profile almost never saw (1 of about 12). A second, looser profile is now unioned with the first
  (8 and 9 of about 12 on two real frames). Orange sand reaches hue 5-8, so the loose profile's hue bound stays at 3.
- **Flicker:** a unit's badge disappears for a frame or two; `UnitSmoother` keeps a unit for 0.8 s (marked `stale`)
  so one troop is not counted as several arrivals.
- **Troop types:** `exemplars_units/` holds 61 hand-labeled crops (Giant, Mini P.E.K.K.A, Minions, Goblins, Skeletons,
  Bomber, Tombstone). `unit_types.py` names an enemy unit from the colours of its body (leave-one-out: 50 right,
  1 wrong, 10 left unnamed). Colour only, so units that look alike are not told apart, and any troop outside those
  seven stays unnamed. `latest.json` and `units.jsonl` carry `type` and `stale` per unit.
- **Opponent elixir:** typed deploys are charged the real card cost (Giant 5, Mini P.E.K.K.A 4, Minions 3, Goblins 2,
  Skeletons 1 or 3 for an army, Bomber 2, Tombstone 3); untyped ones still assume 4 for one unit and 3 for a group.
- **Advisor:** `python advise.py` now prints a plan of up to three plays that fit the elixir and uses the enemy's
  type with `cards.json` (a Giant gets a listed answer, Minions are not answered with the ground-only Knight,
  a skeleton swarm gets Arrows) and puts ranged support behind a melee answer.
- Card library: 119 crops for 9 cards; leave-one-out 105 right, 0 wrong, 14 left unnamed.

## Fast executor (play.py), for Training Camp and friendly battles

```powershell
python -m clash_recorder run --hz 10          # terminal 1
python play.py --mode training --dry-run      # terminal 2: decides and logs, never clicks
python play.py --mode friendly                # the same, with real mouse drags
python play.py --mode bots                    # low-trophy matches you know are against matchmaking bots
```

It reads `state/latest.json`, runs `advise.py`'s plan in-process (a fraction of a millisecond), and drags the
cards itself with Win32 SendInput, only inside the game window's rectangle. The only human-speed step left is you
starting it. Estimated reaction from a troop appearing to the first drag: roughly 0.3 to 0.4 s (recorder frame
about 0.1 s plus detection 0.06 s plus a 0.05 s poll plus a 0.11 s drag). That is an estimate: it has not been timed
in a live match. Every action is logged with its latency to `state/exec_log.jsonl`.

Safeguards: `--mode training|friendly|bots` is required and is your statement, not a check (the screen does not reliably
show the battle type, and nothing here can tell a matchmaking bot from a person; the trophy icon is not a discriminator, measured). F9 stops it; Ctrl+C stops it and releases
the mouse button; it pauses while the game window is not in front or the recorder is not `ok`; states older than
0.6 s are ignored; a 1.0 s batch cooldown and a 2.0 s per-slot lockout stop it re-playing a card before the elixir
bar catches up; targets outside the window are refused.

## Advisor rules (advise.py), summarised

Each rule has a source in `notes/learned_from_videos.md` and a test in `tests/test_advise.py`. In order: Arrows on a clump of 3 or more
before it reaches the tower; a lone small unit is left to a healthy princess tower; a swarm is never answered with Mini P.E.K.K.A (slow hit);
melee answers go low and toward the middle so both towers shoot, ranged and support cards low next to the tower and staggered; a lone Mini P.E.K.K.A is kited
with a cheap decoy (Skeletons first); a Giant is pulled through both towers by a Goblin Cage when one is in hand; a defence may cost up to what
the opponent just spent plus 2; no support for a weakened attacker; nearly dead attackers are left to the tower; a nearly dead enemy tower is finished with Arrows;
cheap pressure on the other lane after the opponent spends 4+ or builds a Giant; counter-push with the Giant behind a survivor; pushes alternate lanes
when the enemy towers are even; a drained opponent is punished by the Giant, or by a cheap push when there is no Giant; Giant pushes start at 8 elixir
after 1:58 instead of 9; at the cap with nothing to answer, one cheap card in each lane.

`python tools/replay.py` replays a recorded match through the advisor (it cannot simulate saved-up elixir, so it only shows the decisions).
`python menu.py ...` drives the menus (screenshot, tap, scroll, tabs) through the same mouse code as the executor; it has no purchase command.

## Verified vs not

Verified on saved frames (window 524x868, captured 2026-11-25): elixir read within 0.06 of the
on-screen number on 8 frames; empty hand slots vs card faces; the menu and cards screens are
not mistaken for a battle; the same card gives the same hash across slots; different cards differ.
The window lookup, DPI scaling (physical 730x1200 here) and the occlusion check ran live.
One live match (69 s) recorded: start, card draws/plays, elixir timeline, end. The recording
exposed two problems that are fixed since (identity by examples instead of a hash; plays taken
from elixir drops); the fixed code has not yet been run live.

Not verified: the fixed identifier and tracker on a live match; other window
sizes (ROIs scale linearly, untested); any game or Google Play Games update that moves the HUD.

## Not implemented

Troop TYPE, the printed tower HP number, king tower HP, the match timer, crowns, card elixir cost
(inferred only from elixir before/after), and opponent elixir. Each needs its own detector.

ROI numbers and their provenance are in `config.json`.
