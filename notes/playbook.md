# Playbook v0 (for Claude's own turn at the game)

Written 2026-11-25 from the user's recorded games. It is a starting point, not a tested strategy:
every game so far was a win against a weak opponent (188 to 224 trophies) who barely defended, so
nothing here has been tested against real defense. Revise it after each game.

## Deck (inferred from the last games, not read from the deck screen)
Giant 5, Mini P.E.K.K.A 4, Musketeer 4, Knight 3, Archers 3, Arrows 3, Minions 3, Spear Goblins 2.
(Fireball 4 appeared earlier in the Training Camp; it was not seen in recent hands.)

## What the user did that won (observed)
- First play at 2.7 to 3.7 s, not at 0 s. First card was the Giant when it was in hand.
- Support lands 1.5 to 3 s after the tank: Spear Goblins (2), Archers or Musketeer, so the Giant is protected.
- One lane only (the right one each time). The right princess tower fell at about 20 to 25 s, then the king tower.
- Almost never idle at full elixir (0 to 0.6 s per match); spends about 25 to 28 elixir per minute.
- Arrows used on enemy swarms (Spear Goblins, goblin groups), not on towers.

## Rules to follow (v0)
1. Read `state/latest.json` before every move: elixir, hand names, `enemy_units`, `towers`.
2. Open with the Giant if it is in hand and elixir is at least 5, in the lane whose enemy tower is higher on health;
   otherwise open with a 3 to 4 elixir card behind the bridge.
3. Follow the Giant with a 2 to 4 elixir support within 3 s. Do not send the support first.
4. Defend a Giant with Mini P.E.K.K.A (the game's own tutorial says so), placed in the Giant's lane just behind the tower.
5. Use Arrows only on 3 or more small units; do not spend them on a single unit.
6. Never sit at 10 elixir. At 9 or more, play the cheapest useful card.
7. After the first princess tower falls, put the next push down the same lane to reach the king tower
   (a king tower kill ends the match with 3 crowns).

## Fast executor (play.py)
For Training Camp and friendly battles `python play.py --mode training|friendly` plays by itself from the advisor's plan (see README). Claude's role then is to edit the advisor's rules between matches and read `state/exec_log.jsonl` afterwards, not to click.

## How Claude plays a turn (fast path, v1)
1. Run `python advise.py` in the project folder. It prints one JSON line. `plan` holds up to three plays
   (`slot`, `card`, `from_frame`, `to_frame`, `why`) that together fit the elixir; the top-level fields are the first.
   `hold` means do nothing; `wait` means the recorder is not ready (the `why` says what).
2. Send the whole plan as ONE `computer_batch` of `left_click_drag` actions with no waits and no screenshot, then run
   `advise.py` again at once. A screenshot only when the advisor and the board disagree.
3. Keep the Clash window in front: `open_application("Client")` followed at once by a click on the game's title bar.
   Never click outside the game window. Stop when the user says pause.
4. `advise.py` takes coordinates from the `window` rectangle in `latest.json`, so they stay right if the window moves.
5. Do not deliberate between plans. The thinking is in the advisor's rules; edit the rules between matches, not during one.

## What the advisor knows and does not
- It sees: your elixir and named hand cards, enemy troop positions, recognised types (Giant, Mini P.E.K.K.A, Minions,
  Goblins, Skeletons, Bomber, Tombstone) and an estimate of the opponent's elixir.
- It does not see: troop types outside those seven, spells, or the opponent's cards.
- On an unknown type it answers by class (a swarm gets Arrows; one unit gets the cheapest sensible answer).

## Rules from the videos (see notes/learned_from_videos.md)
- A lone Mini P.E.K.K.A: drop a cheap unit in the middle between the towers, not in front of it.
- A drained opponent: push the lane opposite their last play.
- Split Archers; keep Arrows for 3 or more small units; wait for value before a big spell.
- None of these has been tested in a match of ours.

## Known limits
- Turns take a few seconds; a 2.8 s elixir tick will pass between reads. Expect to play slowly.
- The recorder does not name enemy troop types yet, so counters are class-level (swarm vs single unit), and the
  opponent's elixir is an estimate with assumed costs.
- Card names are sometimes missing (greyed or half-slid cards); use the slot position and elixir cost.
