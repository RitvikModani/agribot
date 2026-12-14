# AgriBot

A low-cost rover that photographs plants in the field; Google Gemini diagnoses disease from the cloud, with our own 7-crop model (chilli, cotton, groundnut, maize, potato, soybean, tomato) as the instant backup and the judge of which plants a person should check. Control it and read results from any phone or laptop.

```
ESP32-CAM ──HTTPS, raw JPEG + device token──▶ Inference API (FastAPI + ONNX + Gemini, on Render)
     ▲                                             │  verdict: confident / uncertain / no_leaf
     └──── polls "capture? patrol?" every 2 s ─────┤
                                                   ▼
                                Supabase: Postgres + row-level security, private storage, realtime
                                                   ▲
                Dashboard PWA (GitHub Pages) ──────┘  login · live capture · field log · device tokens

Arduino Uno + HC-05 ◀── phone Bluetooth (drive), stops on disconnect
```

| Folder | What | Status |
|---|---|---|
| `model/` | Multicrop model (MobileNetV3, 31 labels, 7 crops): data, training, calibration, export · old tomato model kept for rollback | ✅ tomato field photos 24.6% → 60.9% correct ([multicrop/EVAL.md](model/multicrop/EVAL.md), [DATA.md](model/multicrop/DATA.md)) |
| `api/` | Inference service: Gemini diagnosis started as the photo lands, one retry, multicrop-model backup, crop-aware unsure pins, late uploads placed where they were taken | ✅ 304 tests |
| `supabase/` | Schema, row-level security, device-token functions | ✅ written · ⏳ apply to a project, run `rls_check.py` |
| `firmware/` | ESP32-CAM camera (keeps scanning without signal, uploads the backlog later), Uno drive with failsafe | ✅ drive compiles; backlog queue host-tested · ⏳ camera sketch not compiled since the offline backlog: compile, flash, bench test |
| `web/` | Dashboard ("field instrument" design, [DESIGN.md](web/DESIGN.md)) | ✅ 73 tests, browser-checked at phone and laptop sizes in REPLAY mode · ⏳ against the live backend · ⏳ tests not re-run after the chilli/cotton/groundnut names |

**STEMpreneur Grand Finale 2026:** business plan, pitch deck, script and videos in [stempreneur-2026/](stempreneur-2026/) · **Setting it up:** [docs/SETUP.md](docs/SETUP.md) · **Field day:** [docs/FIELD-READY.md](docs/FIELD-READY.md) · **Demo day:** [docs/demo-runbook.md](docs/demo-runbook.md) · **Design spec:** [docs/superpowers/specs/](docs/superpowers/specs/2026-10-25-agribot-core-loop-design.md)

## Honest limits

- Google Gemini makes the diagnosis: about 90% correct in our own field checks (50 field notes). That's our check, not a lab-certified figure, and the advice says to confirm with the KVK before spraying.
- Our own model (7 crops, 31 labels) runs on every photo in about 13 ms of server CPU as the instant backup for when Gemini is busy, down or over the daily limit. On real field photos it names the disease right about 2 times in 3, and gets healthy vs diseased right about 98% of the time when it commits; the rest become unsure pins. Cotton is healthy/diseased only, red gram isn't covered, and the groundnut data is research-only ([DATA.md](model/multicrop/DATA.md)).
- The "no leaf" check is a colour heuristic: it rejects most non-plant frames, not all.
- v1's 151 recorded captures were indoor bench tests, not plants. See `model/EVAL.md`.

## Credits

PlantVillage dataset (Hughes & Salathé; Mohanty, Hughes & Salathé 2016) · Google Teachable Machine · drive sketch adapted from a robotics-course Bluetooth car exercise.
