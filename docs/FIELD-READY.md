# Field-ready guide (2 people)

This guide is for the day you take AgriBot into a real field. Person A runs the rover. Person B runs the phone, the dashboard and the notes. Read "Not tested yet" before you trust anything here.

## What changed in the multicrop upgrade

| Before | Now |
|---|---|
| The model knew tomato only (10 labels) | One model covers 7 crops and 31 labels: chilli, cotton, groundnut, maize, potato, soybean and tomato ([EVAL.md](../model/multicrop/EVAL.md)) |
| Its confidence was the raw model output | Confidence is calibrated on held-out field photos, so "70% sure" means roughly 70% |
| A chilli leaf in a tomato field got a tomato answer | The model is told the season's crop. It judges only that crop's diseases, and pins any frame it thinks is another crop as "wrong crop" |
| Every frame was decoded at full size | The JPEG is decoded at reduced scale (VGA becomes 320 × 240) before anything else ([bench_pipeline.py](../api/scripts/bench_pipeline.py)) |
| No signal meant no scan, and frames were lost | The camera keeps scanning for up to 15 minutes and holds up to 64 frames (2.5 MB, less on boards whose camera needs more PSRAM; the boot log says how much) in PSRAM. It uploads them when signal returns, and the server places each frame where the rover was when it took it |

## The day before

**Person A (rover)**
1. Charge the drive battery and the camera's power bank. One charge covers roughly one acre at full coverage.
2. Bench-test the camera with the new firmware (see "Not tested yet").
   - Open Serial Monitor at 115200 and turn patrol on.
   - Unplug the hotspot and check that `[backlog]` lines appear.
   - Plug the hotspot back in and check that the backlog drains.
3. Pack spares: a second ESP32-CAM already flashed, jumper wires, tape and a spare HC-05.

**Person B (phone and dashboard)**
0. Once only, before the new API goes live: in Supabase's SQL Editor, run `supabase/migrations/0007_multicrop.sql`, then `0008_safety_gate.sql`, then `0009_india_crops.sql` (after 0006). Without 0007 the database refuses every chilli, cotton or groundnut answer and the new crops in Field setup; without 0008 it refuses the field map's "not yet proven on this crop" pins. `bash supabase/tests/migrations/run.sh` applies every migration to a throwaway local Postgres and checks the rows the API writes.
1. Wake the API by opening `/healthz`. It should show `"model_version": "multicrop-mnv3-v4"`.
2. In the dashboard's Field setup, pick **this season's crop**. The crop decides which diseases the model looks for. If it's wrong, every frame gets pinned as "wrong crop".
3. Get the farmer's written permission, in Telugu, for photos and their location. Say on it that the photos also go to Google (Gemini) for a second opinion.

## In the field

- **An adult is with you on every visit.** Don't walk into a plot that was sprayed within the re-entry interval printed on the pesticide label. Ask the farmer what was sprayed and when.
- Person A drives the rows. Person B watches the Field Map.
  - Grey "unsure" pins mark the plants a person has to look at.
  - Walk to each pin and look at the leaf, top and underside (thrips hide underneath).
  - Resolve the pin in the app.
- **Losing signal is fine.** The camera keeps taking frames and holds the ones it can't send. When the hotspot is back and the API answers, it sends one held frame every 0.3 s. If an upload fails it waits 4 s, then 8 s, up to a minute, and drops a frame after 8 failed tries so one bad frame can't hold back the rest. After 16 minutes with no Wi-Fi it reboots anyway and the held frames are lost. Don't power off the camera until the backlog is empty: PSRAM is wiped when the power goes.
- If the rover stops (flat battery, stuck wheel), Person B notes the row and the time. The map lines its position up again at the next row end.

## Settings (API environment variables)

| Variable | Default | What it does |
|---|---|---|
| `MODEL_PATH` | `model/agribot_multicrop_v4.onnx` | The all-India model (24 crops). A `.json` file beside it gives the labels, scaling and temperature |
| `CROP_MODELS` | `Chilli,Cotton,Groundnut=model/agribot_multicrop_v1.onnx@multicrop-mnv3-v1` | Crops that keep an older model because it is safer on them (docs/SAFETY.md, round 4). Empty means one model for every crop |
| `WEED_VETO` | off | `0.5` lets the all-India model send a photo to a person when a crop in `CROP_MODELS` is really a plant it doesn't know. Off, or 0.5 to 1 ([SAFETY.md](SAFETY.md), "The weed veto") |
| `MODEL_VERSION` | `multicrop-mnv3-v4` | Shown on `/healthz`; each capture stores the version of the model that judged it |
| `MODEL_THREADS` | ONNX Runtime's default | CPU threads for the model. Set it to 1 on a shared free server |
| `UNSURE_MIN_CONFIDENCE` | 0.6 | Frames below this are pinned "low confidence". [EVAL.md](../model/multicrop/EVAL.md) shows how often confident calls are right at each setting |
| `UNSURE_CROP_CONFIDENCE` | `Chilli=0.75,Cassava=0.84,Cucumber=0.71,Papaya=0.72,Rice=0.69` | Crops that need a higher bar than `UNSURE_MIN_CONFIDENCE`, each picked on validation photos (docs/SAFETY.md) |
| `UNSURE_MIN_MARGIN` | 0.15 | The top answer must beat the runner-up by at least this much |
| `UNSURE_MIN_CROP_PROBABILITY` | 0.5 | Below this, the model doesn't think the frame shows the season's crop, so it's pinned "wrong crop" |
| `UNSURE_MIN_SHARPNESS`, `UNSURE_MIN_BRIGHTNESS`, `UNSURE_MIN_VOTES` | 60, 40, 2 | Blur, darkness and frames needed per map cell, as before |

The rover sends `X-Capture-Age-Ms` with each held frame: how long ago it was taken. The API accepts 0 to 24 hours and refuses anything else with a 422 error.

## Rolling back

If the all-India model misbehaves, go back to the 7-crop model: set `MODEL_PATH=model/agribot_multicrop_v1.onnx`, `MODEL_VERSION=multicrop-mnv3-v1`, `CROP_MODELS=` (empty) and `DISEASE_NAMING_CROPS=Chilli,Cotton,Groundnut`, then redeploy. Do not skip `DISEASE_NAMING_CROPS`: the new default includes Soybean, which passed on v4 but not on v1. To go all the way back to tomato only, set `MODEL_PATH=model/agribot_tomato_v1.onnx` and `MODEL_VERSION=tomato-tm-v1`. The old model has no `.json` file beside it, so the API treats it exactly as before. Old firmware keeps working with the new API, because the age header is optional.

## Not tested yet

- **The camera firmware has not been compiled.** The build machine had no ESP32 toolchain. The backlog queue has its own test, which passes on a PC with memory checks on (`firmware/camera/tests`). The sketch around it still needs one compile and a bench test before a field day.
- **The web tests were not run** for the chilli, cotton and groundnut names. I only checked the fallback names by hand in Node.
- **Accuracy on real Telangana fields is unknown.** The field numbers in EVAL.md come from PlantDoc web photos and small single-source sets. The pilot's job is to measure the model against a KVK scout's counts.
