---
title: AgriBot API
emoji: 🌱
colorFrom: green
colorTo: yellow
sdk: docker
app_port: 7860
pinned: false
---

# AgriBot inference API

Receives JPEGs from the AgriBot ESP32-CAM, runs the 7-crop disease model (ONNX), stores the image and result in Supabase.

| Endpoint | Auth | Purpose |
|---|---|---|
| `GET /healthz` | none | Liveness + model version. Call it to wake the Space. |
| `GET /v1/device/state` | `X-Device-Token` | What the rover should do (capture / patrol), server time. |
| `POST /v1/shops` | `Authorization: Bearer <Supabase session token>`, body `{label, lat, lon}` | Real nearby shops for a disease's remedy via Gemini + Google Maps grounding (cached 24 h, 10/min per user). 503 until `GEMINI_API_KEY` is set. |
| `POST /v1/guide` | `Authorization: Bearer <Supabase session token>`, body `{plant, place, lat, lon}` | Grow guide for the plant in that region, from Gemini structured output grounded on the area's 10-year Open-Meteo climate (cached 30 days, 10/min per user). 503 until `GEMINI_API_KEY` is set. |
| `POST /v1/captures` | `X-Device-Token`, `X-Capture-Id` (UUID), `X-Trigger` (`manual`/`patrol`), optional `X-Capture-Age-Ms` (0 to 86,400,000: how long ago a backlog frame was taken, so the map places it where the rover was), body `image/jpeg` ≤ 2 MB | Classify, store, return `{id, label, confidence, verdict, leaf_fraction, top3}`. |

**Space secrets** (Settings → Variables and secrets): `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY` (secret). Optional variables: `LOW_CONFIDENCE_THRESHOLD` (0.6), `MIN_LEAF_FRACTION` (0.10), `MODEL_PATH` (`model/agribot_multicrop_v1.onnx`; its `.json` sidecar sets labels, scaling and temperature) and `MODEL_VERSION` (`multicrop-mnv3-v1`). Roll back with `MODEL_PATH=model/agribot_tomato_v1.onnx` and `MODEL_VERSION=tomato-tm-v1`. `MODEL_THREADS` caps the model's CPU threads.

**Field map** (needs migration `0006_field_map.sql` applied first). **The 7-crop model needs `0007_multicrop.sql` and `0008_safety_gate.sql` applied before you deploy it**, or the database refuses non-tomato labels and crops, and unsure map pins on crops whose disease names are switched off. `DISEASE_NAMING_CROPS` (Chilli,Cotton,Groundnut) lists the crops allowed to show a disease name; every other crop's diseases come back "unsure" (see docs/SAFETY.md before changing it). Rover photos are kept in the private `captures` bucket for `PHOTO_KEEP_DAYS` (15) days, then deleted; the diagnosis stays. `PHOTO_EXPIRY_FROM` (2026-12-09T14:29:39Z) leaves photos taken before it alone: move it back to delete those too. Deletion runs at most hourly, set off by the rover's polls and uploads and by the daily `photo-cleanup` workflow (`POST /v1/photos/sweep`). Optional variables: `ROVER_SPEED_MPS` (0.3, the rover's measured speed: position is speed x time, snapped at each row end), and the unsure thresholds `UNSURE_MIN_CONFIDENCE` (0.6), `UNSURE_CROP_CONFIDENCE` (`Chilli=0.75`: crops that need a higher bar, for single photos and the map; it can only raise the bar), `UNSURE_MIN_MARGIN` (0.15, top answer minus runner-up), `UNSURE_MIN_SHARPNESS` (60, Laplacian variance at 320 px), `UNSURE_MIN_BRIGHTNESS` (40, mean luma), `UNSURE_MIN_VOTES` (2 decided frames per cell), `UNSURE_MIN_CROP_PROBABILITY` (0.5: below it the model doesn't think the frame is the season's crop, so it is pinned "wrong crop"). Map files go to the private `fieldmaps` bucket; with `AGRIBOT_STORE=memory` they go to `FIELDMAP_DIR` (fieldmaps-local).

## Local

```
C:\Users\Ritvik\.venvs\agribot-api\Scripts\python -m pytest tests -q
set AGRIBOT_STORE=memory
set AGRIBOT_DEV_TOKEN=agb_devdevdevdevdevdevdevdevdevdevdevdevdevdevd
C:\Users\Ritvik\.venvs\agribot-api\Scripts\python -m uvicorn app.main:build_app --factory --port 7860
```
