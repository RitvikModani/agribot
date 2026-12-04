# How to set up AgriBot

The short version. Full detail: [docs/SETUP.md](../docs/SETUP.md) (first-time setup), [docs/demo-runbook.md](../docs/demo-runbook.md) (every day and demo day), [docs/wiring.md](../docs/wiring.md) and [docs/firmware.md](../docs/firmware.md).

## 1. What you need

| Part | About |
|---|---|
| ESP32-CAM (AI Thinker) + USB-serial (CH340) adapter | ₹1,000 |
| Arduino Uno | ₹1,000 |
| HC-05 Bluetooth module | ₹200 |
| Motor driver board | ₹100 |
| 2 BO motors | ₹200 |
| Chassis, wheels, battery and wires | ₹500 |
| Power bank for the camera, a phone with a 2.4 GHz hotspot | (yours) |

**Total: about ₹3,000.** Wiring is in [docs/wiring.md](../docs/wiring.md).

## 2. Accounts (free tiers work)

- **Supabase** (database, login, photo storage), region Mumbai.
- **Render** (the API server).
- **Google AI Studio** (a Gemini API key).
- **GitHub** (code, and GitHub Pages for the dashboard).

Secrets (the Supabase service key and the Gemini key) go **only** into Render's environment settings. Never commit them.

## 3. Set it up, in order

1. **Database:** create the Supabase project, run the SQL files in `supabase/migrations/` in order, turn off public sign-ups, and add your user.
2. **API:** Render → New Web Service → this repo → Root Directory `api` → Docker. Add `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`, `ALLOWED_ORIGINS`, `GEMINI_API_KEY` (and `MAPS_GROUNDING=off` on a free key). Check `/healthz`.
3. **Dashboard:** in the repo's Actions variables set `VITE_SUPABASE_URL`, `VITE_SUPABASE_ANON_KEY` and `VITE_API_URL`; enable GitHub Pages (source: GitHub Actions). It appears at `https://<you>.github.io/agribot/`.
4. **Camera:** Dashboard → Rover → Create rover → copy the token. Flash `firmware/camera/agribot_camera/agribot_camera.ino` (board: AI Thinker ESP32-CAM), then use its setup portal (Wi-Fi **AgriBot-Setup** → 192.168.4.1) to enter your hotspot, the API URL and the token.
5. **Car:** flash the drive sketch to the Uno (board: Arduino Uno). Your phone's Bluetooth app sends `1` forward, `2` back, `3` right, `4` left, `0` stop.

## 4. Every time you use it

1. Phone hotspot **on** (2.4 GHz, mobile data on).
2. Power the camera; car battery switch **on**.
3. Open the dashboard; it shows **Online** within about 10 seconds.
4. Point the camera at a whole plant, 60–100 cm away, in daylight, and press **Capture**. A quick verdict appears in about 5 s, then Gemini's whole-plant diagnosis with advice.

## 5. If something goes wrong

| Problem | Fix |
|---|---|
| Dashboard says Offline | Hotspot on and 2.4 GHz? Restart the camera. Render may be asleep: Rover → **Wake API**. |
| Car doesn't move | Battery switch first, then a flat battery. On USB the Uno looks alive while the motors get nothing. |
| "Whole-plant check unavailable" | Gemini's free tier is busy: capture again in a minute. |
| New Wi-Fi network | Press the camera's RST twice within 3 s and use the AgriBot-Setup portal. |