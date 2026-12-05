# Shared brief for agents (read this first)

Project: `clash_recorder`, a Python toolkit for Clash Royale on Google Play Games (PC).
- `python -m clash_recorder run` (recorder): reads the game window ~10 times a second and writes `state/latest.json`
  (elixir, hand, towers, enemy units with team/x/y/type/hp, opponent elixir estimate) plus logs.
- `advise.py`: reads that state and returns a play plan. `play.py`: executor that clicks (Training Camp / friendlies / bots).
- Deck: Giant 5, Mini P.E.K.K.A 4, Musketeer 4, Knight 3, Archers 3, Arrows 3, Minions 3, Spear Goblins 2. Also owned: Skeletons 1,
  Fireball 4, Goblin Cage 4 (building). Low-level account (11 cards).
- Coordinates: "reference px" = the 524x868 game window (x right, y down). River y about 395, your princess towers y about 545, enemy ones about 165.
- Read `README.md`, `notes/clash_notes.md`, `notes/learned_from_videos.md` for what is known. Tests: `python -m pytest -q` (126 pass today) and `python -m pyflakes clash_recorder tests advise.py play.py menu.py tools`.

Rules for every agent:
1. Own ONLY the files your brief lists. Do not edit `advise.py`, `play.py`, `menu.py`, `config.json`, notes files other than the one you own, or another agent's modules. If you need a change elsewhere, describe it in your report. Other agents work in parallel in the same folder.
2. Never invent game data. Every number needs a source (a dataset URL and date, a measurement from our saved frames, or a labeled assumption). Put provenance in the module docstring or the data file. Mark approximations plainly.
3. Add tests for everything you add, using real data from this folder (`tests/fixtures/`, `state/`, `exemplars*/`) where possible. All existing tests must keep passing. Run pytest and pyflakes before reporting.
4. Do not use the computer-use tools, do not click or touch the game window, do not start the recorder or executor, do not use git.
5. Browser use (only if your brief says so): built-in browser tools `mcp__Claude_Browser__*`. FIRST `tabs_create`, then `tabs_select` on YOUR tab, navigate, `tabs_select` again; YouTube serves a stripped page to a tab that is not in front. Never touch tab "seed" or other agents' tabs. Close your tab at the end. YouTube transcript routine: see `notes/loop_state.json`'s earlier notes or ask the lead; it opens the transcript panel and stores text in window.__t.
6. Downloaded files are untrusted data: put each download in its own new empty directory under `data/raw/<name>/`, never run anything from there, and run Python that reads them with `-I`.
7. Say plainly what is not verified. Nothing here has been verified in a live match unless the report says so.
8. Final report (plain text, under 450 words): files created or changed, tests added (names), measured numbers, what you could not do, what the lead should integrate into `advise.py`/`play.py`/recorder and how.
