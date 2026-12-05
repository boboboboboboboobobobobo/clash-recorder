# Pro techniques, pass 2 (2026-11-26)

Data: `data/pro_techniques_pass2.json` (22 entries, schema as pass 1, plus a source registry). Work list = the 'unsourced' items of pass 1. Nothing here was tested in a match. Pass-1 files untouched.

Confidence: high = 2+ sources with a number or rule; medium = one source with a timestamp, or two vague ones; low = one vague/ambiguous source; unsourced = nothing usable. Result: 3 high, 8 medium, 4 low, 7 unsourced.

## What was read
- Official (WebFetch): Supercell Aug 2026 final notes and the 2026-07-22 preview post, July 6 2026 notes, June 1 2026 notes (May 4 and Sept 2025 notes checked: nothing relevant).
- mobi.gg Mighty Miner guide (page time 2026-09-22): nothing numeric on the bomb.
- YouTube transcripts: Zenco Firecracker playbook (about 2026-10), SupremeP 20 Fisherman interactions (2026-08-28), Ryley Mighty Miner Log Bait (2026-06-30, keyword windows), Delttie Miner placement (2026-08-23), Efbox Miner Magic Archer guide (2026-06-30, keyword windows), Boss CR Mighty Miner (2025-09-17, first 7:45), Ian77 King Tower DEACTIVATION (2023, first 11:12).
- No transcript or unavailable: 6Ee6X29zyrk (king activations easy to impossible), M-PdzH_gc5Y, Lzx8NuCx1EU, Mortian CR MM ladder (GTn5MsSxZ3I, gameplay only).
- Blocked, not bypassed: royaleapi.com (403), discuss.royaleapi (403), liquipedia (403). Two numbers reached us only as web-search snippets (Liquipedia, Sportskeeda bomb claims); they are in the JSON flagged 'unverified' and must not be used.
- No frame measured: videos are zoomed close-ups, our pane was about 614x502 and every tile is 'this tile' on screen.

## Now sourced
1. Abilities are single use since 2026-08-04 (all except Boss Bandit): Supercell, two pages. [high] Caveat: the fetch summary said the line does not name Mighty Miner; the section is 'Heroes & Champions'. Also Mighty Miner base damage 40 -> 43, kills Skeletons in two hits. Little Prince: 3 elixir, hit speed conservation 0 -> 0.3 s, Guardienne 217 -> 232, charge damage 256 -> 320 (Aug 26).
2. Miner crown-tower damage 49 -> 39 per hit (-16%), Supercell 2026-07-06. [high] Hit speed 1.2 s is from the 2023 dataset (so about 32 per s on a tower; arithmetic). Zap 58 -> 48 and Log 41 -> 35 on crown towers (2026-06-01). Level of these numbers is not stated. The old 'about 37-40' quote is superseded.
3. Firecracker 5-tile rule: Zenco 1:35-1:56 plus Leviathan (pass 1): middle, 5 tiles from the bridge, mini tanks and big tanks (Skeleton Giant, Pekka). [high]
4. Firecracker snipe: building 3 tiles or closer to the bridge is sniped; at 4 tiles the shot activates THEIR king (Zenco 3:41-3:56). This is the one sourced 'avoid unwanted activation' fact. [medium]
5. Swarms: Firecracker head-on, not in the middle (Zenco 2:22-3:07). Goblin Barrel: Skeletons first, Firecracker behind alone lets one goblin hit. Graveyard: in front of or behind the king tower (second source). [medium]
6. Mighty Miner usage (Ryley 2026-06-30, Boss CR 2025, mobi.gg 2026-09-22): hold the ability until it kills the support (Magic Archer, goblins, bats), switch lanes after the enemy commits or fires a spell at him. [medium] Videos pre-date single use.
7. Fisherman king activations (SupremeP): tower damage taken before the pull: Hog 317, Ram Rider 501, Mega Knight 537, Lumberjack 256, Giant 253, Giant Skeleton 276, Electro Giant 97; levels not stated. Tiles on screen only. [medium]
8. Monk and Goblin Machine Firecracker activations: second source (Zenco 6:31, 6:01), no tiles. [medium]

## Still unsourced
- Mighty Miner bomb damage, radius, fuse, tower damage, bomb-pull, bomb vs Hog, bomb on bridge spam.
- Miner behind the tower, from the king, vs buildings, poison/bomb timing in seconds, hits to kill a tower (tower HP not looked up).
- Exact tiles for every activation (Tornado, Fisherman, Ram, Monk, Golden Knight; Golden Knight not found at all), Hog pull avoidance rule.
- Firecracker knockback distance, recoil timing, bridge-spam and air tile tables, 'hug the tower' (term not found; closest: Zenco 4:17, standing close to our king tower makes enemy spells wake it).
- Fireball + Log, spell-bait order, Inferno reset and Zap/Log reset windows (a 0.5 s Zap stun appears only in an unopened Short's search snippet: unverified).
- Pocket reach in tiles (no frame or video gives it). Hand shuffling, opening plays by archetype, a pro elixir-trade target (only per-play examples +1 to +5 from SupremeP). Overtime and last-second finishing.

## Pocket (item 6) as far as it goes
Own princess footprint is cols 2-4 / 13-15, rows 24-26 (tiles.py). The enemy one is the assumed mirror: rows 5-7. The pocket is the strip of their half beside a fallen footprint; its depth is unmeasured. Only Delttie 9:15 ('Barbarian Hut in the pocket') and Sweaty (pass 1) mention it. Do not execute pocket plays from tile numbers until the recorder measures it.

## For the lead
- Replace the old Miner tower number with 39 (official, 2026-07-06) wherever a model uses it; state 'level unknown'.
- Add to advise.py, once Firecracker is owned: the 5-tile centre kite, swarms head-on, building snipe only within 3 tiles of the bridge.
- Mighty Miner logic must treat the ability as single use.
- All tiles from videos need one calibration game; none were measured here.
