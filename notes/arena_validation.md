# Arena validation against logged pushes (2026-11-27 15:44)

88 matches, 1423 windows, horizon 6.0 s, start every 3.0 s, dt 0.1; run time 7 s.

| side | subset | sim | baseline zero | baseline hp_loss_rate x horizon |
|---|---|---|---|---|
| our towers (enemy pushes) | all windows | n=893 MAE 263 hp, bias +35, r 0.51 | n=893 MAE 281 hp, bias -281, r nan | n=893 MAE 268 hp, bias -147, r 0.28 |
| our towers (enemy pushes) | no spell of ours in window | n=727 MAE 244 hp, bias +45, r 0.61 | n=727 MAE 266 hp, bias -266, r nan | n=727 MAE 256 hp, bias -125, r 0.29 |
| our towers (enemy pushes) | push (>=150 logged or predicted), no spell | n=391 MAE 428 hp, bias +89, r 0.46 | n=391 MAE 475 hp, bias -475, r nan | n=391 MAE 431 hp, bias -246, r 0.18 |
| enemy towers (our pushes) | all windows | n=530 MAE 200 hp, bias +21, r 0.42 | n=530 MAE 215 hp, bias -215, r nan | n=530 MAE 293 hp, bias -25, r 0.07 |
| enemy towers (our pushes) | no spell of ours in window | n=431 MAE 174 hp, bias +54, r 0.45 | n=431 MAE 176 hp, bias -176, r nan | n=431 MAE 222 hp, bias -33, r 0.16 |
| enemy towers (our pushes) | push (>=150 logged or predicted), no spell | n=238 MAE 302 hp, bias +98, r 0.15 | n=238 MAE 307 hp, bias -307, r nan | n=238 MAE 350 hp, bias -96, r 0.06 |

Largest errors (no spell of ours in the window):

| match | t0 | side | sim | logged |
|---|---|---|---|---|
| 20261127-115906_m1 | 17 | ours | 721 | 3643 |
| 20261126-224313_m1 | 83 | ours | 440 | 2433 |
| 20261127-112603_m1 | 110 | ours | 1858 | 0 |
| 20261127-120013_m1 | 35 | ours | 550 | 2347 |
| 20261126-224313_m2 | 143 | ours | 385 | 2173 |
| 20261127-112603_m1 | 62 | ours | 2262 | 565 |
| 20261126-220241_m1 | 143 | ours | 440 | 2088 |
| 20261126-234249_m2 | 107 | ours | 2000 | 430 |
| 20261126-235921_m3 | 38 | ours | 1727 | 186 |
| 20261126-235921_m2 | 161 | ours | 1590 | 119 |
| 20261127-115906_m1 | 11 | ours | 1676 | 265 |
| 20261127-112603_m1 | 80 | ours | 1500 | 129 |

Calibration (no spell): logged loss by predicted-loss bucket

| predicted | n | mean logged | mean predicted |
|---|---|---|---|
| 0-1 | 514 | 74 | 0 |
| 1-150 | 120 | 136 | 94 |
| 150-400 | 226 | 244 | 279 |
| 400-800 | 182 | 385 | 548 |
| 800-inf | 116 | 769 | 1300 |
