# Unit recognition (all troops and buildings)

Code: `clash_recorder/unit_types.py` (model, tracks, `UnitTyper`), `clash_recorder/unit_sprites.py` (catalogue, coarse classes,
card-art signatures, hand-labelled library), `tools/build_unit_sprites.py` (build + validation + fit),
data in `data/unit_sprites/` (`labels.json` hand labels with provenance, `gold/<label>/*.png` 511 real crops,
`catalog.json`, `gold_features.npz` cache, `model.json` fitted parameters + the full validation report).
Tests: `tests/test_unit_sprites.py` (13), `tests/test_unit_types.py` (old typer, untouched, still passing).
Rebuild: `python tools/build_unit_sprites.py` (about 4 min, reads state/ for tracks).

## What it does
`UnitTyper.classify(crop, exclude_disk=...)` is unchanged (8 colour classes, what recorder.py calls today).
New: `classify_track(track)` / `classify_crop(crop)` / `candidates(track)` return

    {"type": "Valkyrie" | "Goblins" | None,   # store this in d["type"]: card if p>=0.5, else sprite family if family_p>=0.5, else None
     "type_p": 0.93, "best": ..., "p": ..., "top1": ..., "family": "Goblins", "family_p": 0.9,
     "candidates": [("Valkyrie", 0.93), ("Prince", 0.02), ...],       # top 8, sorted, probabilities (sum to 1 over all cards)
     "coarse": {"air": {"ground": .99, "air": .01}, "speed": {...}, "range": {...}, "hp": {...}, "count": {...},
                "archetype": {"melee_tank": .8, ...}},                # marginals over the candidates: robust when the card is not
     "group": "medium ground melee heavy melee_tank", "group_p": 0.9, "p_not_unit": 0.01, "evidence": {...}}

Candidate pool: 101 troop/building cards from data/cards_all.json (2023) plus 10 newer troops from the card-art manifest
(Berserker, Boss Bandit, Goblin Demolisher, Goblin Machine, Goblinstein, Little Prince, Rune Giant, Spirit Empress, Suspicious
Bush, Ronin: name and elixir only, no stats; they receive the average motion/count evidence, never a free pass). Spells are not
candidates (Goblin Barrel / Graveyard units show up as Goblins / Skeletons). `allowed=[names]` restricts the pool (e.g. cards
unlocked at the opponent's arena, `data/unlocks.json`).

## Evidence (naive Bayes, log-linear, numpy only; scikit-learn is not installed)
1. Appearance: colour histogram (floor-subtracted HSV, as before) + HOG (own numpy implementation; cv2.HOGDescriptor is missing in the
   headless build), nearest hand-labelled real crop per class, `p ~ exp(40 * score)`. Cards with no real crop use their card-art colour
   signature as a weak score (capped to +-0.1 around an "unseen" level). Sprite families share crops: Skeleton Army uses Skeletons' crops,
   Minion Horde uses Minions', Goblin Gang / Spear Goblins use the (mixed) Goblins crops.
2. Speed (tiles/s, 75th percentile of 1 s windows over the track) against catalogue speed x 1.17 (measured bias, sigma 0.25 in ln),
   stationary share 0.10 for troops, buildings 97 % stationary.
3. Flying vs ground: where the track crosses the river. Off-bridge crossing (more than 2 tiles from a bridge column): measured 5/23 for
   Minions, 0/42 for ground units, so 0.24 vs 0.023.
4. Group size: units within 70 px in the first 2 s (`UnitTrackBuilder`), P(n | card has k units) = binomial detection (q 0.6) plus
   geometric strangers (0.4); both fitted by maximum likelihood on 282 labelled tracks.
5. Elixir context (optional inputs, NOT validated): `deploy_cost` (Gaussian around card cost, sigma 1) and `max_cost` (opponent elixir
   ceiling: a card costing more than ceiling+1 is down-weighted x0.1). No saved data has an observed cost (the opponent elixir bar
   is not on screen; the recorder's estimate is built from typed costs, so using it to type the same unit would be circular).
6. Prior: 0.5 uniform over cards + 0.5 class frequencies of the labelled crops (this account's opponents). Pass `uniform_prior=True`
   for an opponent pool like a tournament.

## How recorder.py should call it (for the integrating agent)
```python
from clash_recorder.unit_types import UnitTyper, UnitTrackBuilder
typer = UnitTyper(exemplars_dir.parent / "exemplars_units")        # as now; typer.model loads data/unit_sprites lazily (~2 s once)
tb = UnitTrackBuilder()                                             # one per match, reset at match start
...
# per frame, after reading.units is built and BEFORE smoother.update (smoother echoes are ignored anyway):
tb.update(t, reading.units)                                         # adds d["track_id"] to enemy detections
for d in reading.units:
    if d["team"] != "enemy" or d.get("stale"): continue
    tid = d["track_id"]; tr = tb.track(tid)
    n = len(tr["points"])
    if n in (1, 4, 10, 20) or n % 40 == 0:                         # a few times per unit life: one call is ~40 ms
        tb.add_crop(tid, unit_crop(img, d, cfg), disk)               # disk from clock_disk_in_crop as today
        g = typer.classify_track(tr, deploy_cost=..., max_cost=opponent_elixir_hi)   # both optional
        tr["guess"] = g
    d["type"] = (tr.get("guess") or {}).get("type") or typer.classify(crop, exclude_disk=disk)[0]   # old typer as fallback
    d["type_p"], d["candidates"], d["coarse"] = ...                 # tr["guess"]["type_p"], ["candidates"][:4], ["coarse"]
```
Write `type`, `type_p`, top candidates and `coarse` into `enemy_units` in latest.json so advise.py can use groups
(`coarse["speed"]["very fast"]`, `coarse["archetype"]["building_hunter"]`, `group`) when `type` is None. Cost estimate for a
deployment: the opponent model's elixir before the deploy minus after is NOT observable; pass only `max_cost`.
Keys other code may rely on: `type` is a card name from `data/cards_all.json` or a family name that is also a card name.

## Validation (honest numbers)
Labelled set: 511 real enemy-unit crops from 12 recorder runs (2026-11-25/26), labelled BY EYE from 67x61 px crops: 86 curated
exemplars, a 320-crop audit of the old typer's output (40 per class, I corrected ~25 percent of them), and 105 previously unnamed
crops. 345 are real cards (11 classes), 67 are static decoration/tower art ("not_a_unit"), 99 are ambiguous (clock only, spell cloud).
Labels can be wrong (small crops). Protocol: leave-one-group-out (same run, match, 30 s excluded from examples and prior). It is
NOT an independent test set: same runs, arenas and opponents, and the hyper-parameters were tuned on the same crops.

| evidence | top-1 | top-3 | named precision (type_p>=0.5) | abstained | ECE |
|---|---|---|---|---|---|
| one crop | 82.9 % | 91.3 % | 93.6 % | 18.3 % | 0.07 |
| + count and speed up to the crop time | 83.2 % | 90.4 % | 93.9 % | 19.7 % | 0.05 |
| + whole track (after the fact) | 84.3 % | 90.7 % | 94.9 % | 19.7 % | 0.07 |
| whole track, uniform prior | 78.6 % | 82.6 % | 97.0 % | 33.0 % | 0.13 |

Old colour typer on the same 345 crops: 232 right, 23 wrong, 90 unnamed (67 / 7 / 26 percent) and it cannot name Valkyrie/Musketeer.
Per class, top-1 (whole track): Archers 52/56, Bomber 23/29, Giant 32/47, Goblins 44/53 (family level, see below),
Mini P.E.K.K.A 25/27, Minions 51/53, Musketeer 28/31, Skeletons 23/34, Tombstone 4/4, Valkyrie 9/11.
Main confusions: Goblins->Archers 6, Giant->Archers 5 (Giant crops are cut off by the fixed crop window), Skeletons->Archers 3.
Coverage/precision curve (floor on type_p): 0.5 -> 81 % named at 95.0 % precision; 0.8 -> 66 % at 98.2 %; 0.9 -> 59 % at 99.5 %.
Static decoration and tower art that triggered a badge: 67/67 rejected (`p_not_unit`; these were the same kinds of images used as the
class examples, so it is optimistic). Ambiguous crops: abstained on 54/99, so 45 % of unreadable crops still get a name.

Speed measured on tracks containing a labelled crop (cruise tiles/s / catalogue): Skeletons 1.73/1.5, Minions 1.73/1.5, Mini P.E.K.K.A
1.79/1.5, Archers 1.15/1.0, Musketeer 1.18/1.0, Valkyrie 1.19/1.0, Giant 0.90/0.75, Bomber 1.2/1.0, Goblins 1.73/2.0 (mixed
goblin types): ratio about 1.17 for almost every class, which is why speed separates fast from slow classes well but is only
one extra voice among near classes. Group size at birth is noisy (Skeletons usually counted 1-2, not 3; Giants often 2+
because other units stand nearby), so count evidence is deliberately weak.

## Coverage and what is NOT verified
* Real crops exist for only 11 classes (Archers, Bomber, Giant, Goblins, Mini P.E.K.K.A, Minions, Musketeer, Skeletons, Tombstone,
  Valkyrie; plus the not-a-unit class). All other 100 cards rely on card art (+ speed / flying / count / cost). Measured art-only
  skill (hide one class, classify its crops among all 111 cards, uniform prior): top-1 11 %, top-5 52 %, top-10 68 % (chance top-1
  0.9 %), mean probability on the true card 2.7 %. So an unseen card appears among the top 5-10 candidates at best and is rarely
  named; use `coarse` / `group`. Speed, flying and cost evidence were validated only on the 11 seen classes.
* Not measured: Hog Rider, Wizard, Baby Dragon, Cannon, Knight etc. were never seen in a saved crop. The "Musketeer" label is by
  eye (purple hair, grey helmet, long gun); the Tombstone class has 4 crops (the old typer's "Tombstone" label was mostly Valkyrie
  in the saved data: only 4 of 39 sampled were real).
* Size from the crop was tried and dropped: the fixed 48x44 px window cuts large units, bounding-box features did not separate
  Giant from Skeleton. If size is wanted, units.py would need a larger crop (not changed, not mine).
* Friendly units: no labelled crops; the model is for enemy units. Evolutions, heroes, level/skins not modelled.
* Elixir-context evidence and the whole `UnitTrackBuilder` online loop were tested on synthetic data and on replayed
  units.jsonl only, not in a live match. Runtime: one classification ~40 ms (plus a one-off ~2 s model load).
* Wiki "in-game" renders were checked (fandom MediaWiki API, 2026-11-26) and not used: no uniform naming, 3/4-view renders rather than
  the top-down arena sprite. Card art (data/card_art, from the draft-art agent, not edited) is the fallback.
* tests/test_deploy.py::test_no_false_clocks_on_battle_frames_without_clocks fails today on a recorded frame
  (`20261126-104637_m4_last_hud.jpg`); unrelated to these files (deploy.py).
