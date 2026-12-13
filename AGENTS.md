# AGENTS.md: read this before touching anything

A Clash Royale bot that plays on the Google Play Games PC client. It reads the screen, decides, and taps. Python plus numpy only, on Windows 11.
These instructions apply to every AI or person working in this repo. State as of 2026-12-12.

## Hard rules (the owner set these)
1. **Never restart Windows, change system settings, or do anything that could crash the PC.**
2. **Don't launch the live bot** (executor, autopilot or farm) unless the owner asks. The owner launches it.
3. **No anti-detection, no memory reading or injection, no attacking or scraping other services**, and no bypassing Cloudflare (RoyaleAPI).
4. **No hardcoded tactics** ("if Hog Rider then Cannon at x,y"). Placement and card choice must be learned or simulated.
5. **Only change what runs live if it is measurably better** (see "How to prove a change" below). Back up a file before you change it,
   under `state/backups/<date>/`.
6. **Never invent numbers.** Report the real benchmark output. A test passing is not proof that the bot plays better.
7. If the bot is running and stuck on a chest or reward screen, tap OK or Continue with `python menu.py tap X Y`. **Never tap a price or
   gem button.**
8. Work on a git branch, not on `main`. Push only when the owner asks.

## How the live bot decides since 2026-12-13 (`config.json` → `"engine": "ai"`)
`engine_hook._ai` → `brain_q.decide`: one trained value network scores WAIT against the best spot of every affordable card and does the
best one. No rules at run time. Candidates come from `brain_policy.rank` (imitation net + simulator lookahead); the chosen card is placed
by `brain_policy.place`. Weights: `data/brain/q.npz` (generation n5, patience `wait_bias` 0.5). Train with `tools/train_q.py` on logs from
`tools/selfplay.py --engines aix@<weights>`; judge with `--engines live,liveai --arch every` (17 decks: 5 base + 12 meta) on fresh seeds.
Measured on 510 fresh matches: full AI 81%, hybrid 73%. To go back: set `"engine": "hybrid"`.

## The previous engine (`"engine": "hybrid"`), kept as fallback
`play.py` (the executor) → `engine_hook.decide` → `engine_hook._hybrid`:
1. `advise.advise` (the hand-written rules) decides **WHEN** to play, or to wait.
2. `brain_policy.big_card_decision`: when a 6+ elixir troop (P.E.K.K.A) is in hand and nothing is attacking, save elixir for it, then
   play it. This alone took the simulated win rate from 64% to about 74%.
3. `brain_policy.pick_forced` decides **WHICH card**. It uses an imitation-learned network plus a 9-second simulator lookahead.
   `THREAT_GUARD` keeps only answers when a push is on our half.
4. `brain_policy.place` decides **WHERE**. The learned placement net (`brain_place2.py`, weights in `data/brain/place2.npz`) proposes
   its top 8 tiles, and the simulator checks each one.
5. If the AI path throws an error, the rules' own play is used.

`brain_policy.py` holds the switches at module level. Each has a comment with the result it was measured at.

| Switch | State | Measured result |
|---|---|---|
| `BIG_SAVE` | on | main gain, 64% → about 74% |
| `SWARM_RULES_CARD` | on | small gain against swarm decks |
| `LEARNED_PLACE` | on | 74% with it, 63% without |
| `THREAT_GUARD` | on | |
| `RERANK` | off | within noise |
| `THREAT_LANE` | off | within noise |
| `DEFEND_OVERRIDE` | off | within noise |
| `SWARM_FULL_RULES` | off | within noise |
| `LANE_FOCUS` | off | worse |
| `BIG_SWARM_SKIP` | off | within noise |

The executor loads code only at start. Restart it between matches (when `state/latest.json` has `in_match: false`) through the
dashboard API: `POST http://127.0.0.1:8765/api/stop_executor`, then `/api/start_executor`.

## How to prove a change (required)
Use the self-play simulator in honest mode with today's deck. It plays 5 opponent archetypes: bot, swarm, beatdown, hogcycle, bait.
```
python tools/selfplay.py --honest --deck today --engines "live,live_MYFLAG=1" --seeds 120 --seed0 1000 --procs 11 --out state/rl/x.jsonl > state/rl/x.log
grep "^| ALL\|^| swarm" state/rl/x.log
```
- `live` is the exact live code path. `live_FLAG=v;FLAG2=v` runs the live path with `brain_policy` switches overridden.
- **Use at least 600 matches per version** (`--seeds 120` × 5 archetypes). With 200 matches the result swings about ±5% between runs.
- Use fresh seeds. Seeds 200–2299 were used for training data.
- Current baseline on seeds 1000–1119 is **74%**: bot 78, swarm 18, beatdown 92, hogcycle 99, bait 80. The rules alone score about 50%.
- The simulator is optimistic. Earlier today the hybrid scored 66% there and 56% over 45 real games.
- Live results: `python tools/match_report.py --since YYYYMMDD-HHMMSS`.
- Unit tests: `python -m pytest -q tests/test_brain_policy.py tests/test_engine_hook.py` (24 pass). The broader suite is in `tests/`.

## Known open problems (where to improve)
- **Swarm archetype is about 18–25%.** It's the only weak matchup. Nothing at the play level moved it: defend override, lane, timing,
  full rules. It's likely the deck: P.E.K.K.A beatdown with Arrows as the only spell. A deck change is the owner's decision.
- Perception: 37% of enemy unit sightings have no type. Most are units still in their deploy animation. Recognizer:
  `tools/train_unit_svm.py`. Labels: `tools/make_label_sheets.py`, `tools/late_name_labels.py`. Crops: `state/unit_crops_wide`.
- The opponent elixir estimate runs high: mean 6.3, and at 9 or more 29% of the time.

## Training tools
| Tool | What it does |
|---|---|
| `brain_rerank.py`, `tools/train_rerank.py` | Outcome-trained card reranker. Each play is rewarded by the tower damage in the next 20 s plus the match result. Generate data with engine `live_RERANK_EPS=0.3;RERANK_LOG=1`. |
| `tools/place2_data.py`, `tools/train_place2.py`, `tools/place2_bench.py` | Placement net |
| `tools/eval_policy.py`, `tools/blunder_check.py`, `tools/defense_bench.py` | Offline checks |
| `tools/policy_cache.py` | Always overwrites `state/brain/policy_cache.pkl`. Back it up first. |

## History
Full experiment log, with every number: `notes/loop_20261208.md`. Self-play reports: `notes/selfplay_1212*.md`.
