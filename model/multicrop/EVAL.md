# Multicrop model v1 (`multicrop-mnv3-v1`): evaluation

Measured on 14 Dec 2026 with `finalize.py`. Every frame went through the API's own path: `to_tensor`, then the sidecar's 0..255 scaling and temperature. Raw numbers are in [eval.json](eval.json), and the training curve is in [train_log.json](train_log.json).

**Model:** MobileNetV3-Large with ImageNet weights, fine-tuned on 17,206 photos for 31 labels across 7 crops.
- Size: 12.1 MB fp32 ONNX.
- Temperature: 1.53. Calibration error on val fell from 0.050 to 0.025.

## Headline: the same tomato field photos as before

This is the PlantDoc tomato test set: 69 real photos of tomato plants, none used in training.

| | Old tomato model (`tomato-tm-v1`) | New multicrop model |
|---|---|---|
| Disease named correctly (top answer) | **24.6%** | **60.9%** |
| Frames it commits to (default rules: 0.6 confidence, 0.15 margin) | 86% | 48% |
| Of those, disease named correctly | 25% | 73% |
| Of those, healthy vs diseased correct (what the field map shows) | 90% | 97% |

The old model was confidently wrong. It committed on 86% of field frames but named the disease right only 1 time in 4. The new model commits less often and is right far more often when it does. The frames it holds back on become unsure pins, for a person or Gemini to check.

## Every test set

All figures assume the season's crop is known. "Commits" and "precision" use the default unsure rules.

| Test set | Photos | Kind | Disease correct | Commits | Precision when committed | Healthy vs diseased correct when committed |
|---|---|---|---|---|---|---|
| PlantDoc (all crops) | 136 | Web photos of real plants | 64.0% | 60% | 66.7% | 98.8% |
| Chilli (Mendeley) | 73 | Field leaves, one source | 78.1% | 79% | 87.9% | 96.6% |
| Cotton | 342 | Phone photos, one source, **2 coarse labels** | 99.1% | 99% | 99.4% | 99.4% |
| Groundnut | 172 | Phone photos, one source, **research-only licence** | 98.3% | 99% | 98.8% | 100% |
| PlantVillage held out | 2,199 | Lab leaves on a table | 97.0% | 97% | 98.0% | 99.9% |

How to read this honestly:
- **PlantDoc is the closest thing here to a real field.** About 2 in 3 disease names are right, and the healthy-vs-diseased call is right about 99% of the time when the model commits.
- **Cotton and groundnut look near-perfect because their test photos come from the same source as their training photos** (same phones, same fields, same people). Expect much lower scores in a Telangana field.
- **PlantVillage numbers are lab numbers.** Never quote them as field accuracy.
- The test sets are small. The 95% interval is roughly ±8 points on PlantDoc and ±10 on chilli.

## Choosing the confidence threshold (`UNSURE_MIN_CONFIDENCE`)

The default stays at 0.6. Raise it when a wrong disease name costs more than extra pins.

| Threshold | PlantDoc test: commits / precision | Chilli test: commits / precision |
|---|---|---|
| 0.4 | 71% / 64% | 88% / 86% |
| 0.6 (default) | 60% / 67% | 79% / 88% |
| 0.7 | 45% / 75% | 75% / 91% |
| 0.8 | 35% / 85% | 64% / 94% |
| 0.9 | 29% / 90% | 53% / 95% |

## int8 was tried and not shipped

- Full static int8 quantisation broke MobileNetV3: it lost 25 to 35 points on a val sample.
- Keeping the first conv and the 15 depthwise convs in float fixed most of that. The loss fell to 2.2 points on PlantDoc, within noise, and the file shrank to 3.6 MB.
- On this x86 CPU, int8 was *slower*: 11.6 ms against 10.1 ms on 1 thread.
- The rule set before the run was to ship int8 only if it lost 2 points or less on PlantDoc, so fp32 shipped. Revisit this for an ARM board, where int8 kernels are faster.

## Speed per frame (server CPU, 1 thread, median of 300)

Measured with `api/scripts/bench_pipeline.py`.

| | Before (main) | After |
|---|---|---|
| Preprocessing, VGA frame (decode, resize, leaf check, frame quality) | 8.4 ms | 3.0 ms |
| Preprocessing, HD frame | 15.5 ms | 5.5 ms |
| Model | 1.9 ms (10-label tomato) | 10.1 ms (31 labels, 7 crops); 6.1 ms on 4 threads |
| **Whole frame, VGA** | 10.3 ms | 13.4 ms |
| **Whole frame, HD** | 17.3 ms | 16.0 ms |

Preprocessing got 2.8x faster. That paid for most of a model that is 5x bigger and far more accurate. One core now handles about 75 frames a second, and the rover sends one every few seconds, so server CPU is not the bottleneck. Upload time and Gemini are.

## What would move these numbers most

- 300 to 500 chilli field photos labelled by the KVK. More architecture won't help as much (see [DATA.md](DATA.md)).
- A red gram image set. There are no red gram labels yet.
- Splitting chilli leaf curl into thrips (leaves curl upward) and mites (leaves curl downward), because farmers spray differently for each.

## v2 (Other class) was trained and not shipped

`multicrop-mnv3-v2` recognises 98% of held-out unknown plants as unknown and cuts disease names on never-seen plants
by more than half, but its chilli precision falls below the naming bar (Wilson low 0.737) and it misses 4 of 164
diseased cotton leaves against v1's 1. v1 stays. Full comparison: `docs/SAFETY.md`; raw numbers:
`model/multicrop/results/` (`safety_eval.py` with and without `--tta`, and `finalize.py --name agribot_multicrop_v2`).

## Round 3: per-crop bar (shipped), v1+v2 mix and v2 retrain (not shipped)

`train.py --resume run2/best.keras --field-weight 6 --lr 5e-5 --tune-epochs 4` gave val accuracy 0.875, 0.875,
0.874, 0.876 by epoch. Epoch 1 was best on validation errors but committed only 42 chilli test answers (under the
50 the bar needs) and added a cotton false alarm; epoch 4 was worse on cotton. Averaging v1 and v2 (with v2's
"Other" probability as a veto) ties v1 on cotton and cuts weed names from 11 to 5 of 332, at four passes per photo.
Raising chilli's bar to 0.75 on v1 alone gives chilli 55/60 right (Wilson low 0.819, was 0.785) with no change
elsewhere, so that is what ships. Full table: docs/SAFETY.md; numbers: `results/round3.json`.

## Round 4: the all-India model, v4 (shipped next to v1)

`train.py --init run2/best.keras --head-epochs 2 --tune-epochs 6` on the v3 data plus 61,828 photos from 29 Indian
sets (DATA.md). The head is new (148 labels); the body starts from run 2. Val accuracy by epoch: head 0.786, 0.807;
fine-tune 0.849, 0.873, 0.882, 0.895, 0.908, 0.909 (epoch 6 kept). About 20 minutes an epoch on 4 CPU cores.
Exported fp32, 12.6 MB, temperature 1.133, same 10 ms a frame as v1 on one server CPU thread.

Field test sets, top answer's crop right: PlantDoc 0.654, chilli 0.795, cotton 0.982, groundnut 0.994; "not a crop I
know" picked for 95.2% of unseen plants. Per crop against the bar (`safety_eval.py --fit-target 0.95`): 15 crops
pass, including 13 new ones; chilli falls under 50 committed answers, so chilli, cotton and groundnut stay on v1 and
the API routes by crop (`CROP_MODELS`). Full table and reasons: docs/SAFETY.md, round 4. Numbers:
`results/safety_v4.json`, `results/safety_v1_fit.json` (v1 under the same fitting), `results/finalize_v4.json`.
