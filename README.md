# AgriBot

A low-cost rover that photographs plants in the field; Google Gemini diagnoses disease from the cloud, with our own tomato model as the backup. Control it and read results from any phone or laptop.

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
| `model/` | Teachable Machine model converted to ONNX; parity test; evaluation | ✅ parity ≤ 1e-4; 78.5% on a PlantVillage lab sample ([EVAL.md](model/EVAL.md)) |
| `api/` | Inference service: Gemini diagnosis started as the photo lands, one retry, tomato-model backup | ✅ 110 tests |
| `supabase/` | Schema, row-level security, device-token functions | ✅ written · ⏳ apply to a project, run `rls_check.py` |
| `firmware/` | ESP32-CAM camera v2, Uno drive with failsafe | ✅ both compile · ⏳ flash + bench test |
| `web/` | Dashboard ("field instrument" design, [DESIGN.md](web/DESIGN.md)) | ✅ 73 tests, browser-checked at phone and laptop sizes in REPLAY mode · ⏳ against the live backend |

**STEMpreneur Grand Finale 2026:** business plan, pitch deck, script and videos in [stempreneur-2026/](stempreneur-2026/) · **Setting it up:** [docs/SETUP.md](docs/SETUP.md) · **Demo day:** [docs/demo-runbook.md](docs/demo-runbook.md) · **Design spec:** [docs/superpowers/specs/](docs/superpowers/specs/2026-10-25-agribot-core-loop-design.md)

## Honest limits

- Google Gemini makes the diagnosis: about 90% correct in our own field checks (50 field notes). That's our check, not a lab-certified figure, and the advice says to confirm with the KVK before spraying.
- Our own tomato model (10 classes, 78.5% on lab photos) runs on every photo in ~0.2 s as the instant backup for when Gemini is busy, down or over the daily limit. It only knows tomatoes.
- The "no leaf" check is a colour heuristic: it rejects most non-plant frames, not all.
- v1's 151 recorded captures were indoor bench tests, not plants. See `model/EVAL.md`.

## Credits

PlantVillage dataset (Hughes & Salathé; Mohanty, Hughes & Salathé 2016) · Google Teachable Machine · drive sketch adapted from a robotics-course Bluetooth car exercise.
