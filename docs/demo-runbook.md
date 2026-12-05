# Running AgriBot on your own

Everything you need without help. Phone-friendly copy: github.com/RitvikModani/agribot/blob/main/docs/demo-runbook.md

## How it fits together

```
Camera (ESP32-CAM + power bank) ──Wi-Fi──► your phone hotspot ──mobile data──► API on Render ──► Supabase (photos + results)
                                                                                     │                    │
                                                                        Gemini (whole-plant check)        ▼
                                                                                                Dashboard (any phone/laptop)
Car: your own Bluetooth car, driven from your phone app. Completely separate from the camera.
```

| Thing | Where | Log in with |
|---|---|---|
| Dashboard | https://ritvikmodani.github.io/agribot/ | your dashboard email + password |
| API (server) | dashboard.render.com → **agribot-api** | **Gmail** (`12ritviksantoshmodani12@…`), not the school account |
| Database | supabase.com → **agribot** project | your Supabase login |
| Code | github.com/RitvikModani/agribot | GitHub |

Secrets (Supabase service key, Gemini key) live **only** in Render → agribot-api → Environment. Never paste them anywhere else.

## Every time you use it

1. Phone hotspot **on**: name `Ritvik`, **2.4 GHz** (iPhone: Maximize Compatibility on), **mobile data on**.
2. Power the camera from its power bank. Red LED flickers while it joins Wi-Fi, then goes off.
   Car: **battery switch ON**. On USB the Uno looks alive (LEDs, Bluetooth, self-test) while the motors get nothing, so a dead car is first the switch, then a flat battery.
3. Open the dashboard → it shows **Online** within ~10 s.
4. Point the camera at a whole plant, **60–100 cm away, in daylight**. Stop the car before capturing.
5. **Capture leaf** (or turn on Patrol). In ~5 s the photo appears with **"Reading the plant…"**; a few seconds later Google Gemini's **whole-plant check** lands: crop, problems, numbered boxes on the sick leaves, advice and a "find it near you" link. If Gemini is busy or down, the card shows the **backup tomato check** instead and says why.

## Things you'll need to change yourself

| Task | How |
|---|---|
| **Different Wi-Fi / second hotspot** | Press the camera's **RST twice within 3 s** → join Wi-Fi **AgriBot-Setup** → 192.168.4.1 → Configure WiFi → pick the network, type its password → leave **token blank** (kept) → Save. |
| **New device token** | Dashboard → Rover → **Issue new token** (tap twice) → copy → camera portal as above → paste into Device token. Never paste the token in chat. |
| **Your region** | Dashboard → Rover → Your region → Change. Weather, disease pressure and the whole-plant check use it. |
| **Photos too bright / dark, mirrored, upside down** | Dashboard → Rover → **Camera**: Exposure −2 (darker) to +2 (brighter), Mirror, Flip. The camera picks it up within a few seconds; capture again to check. Washed out in sunlight: −1 or −2. (+2 barely brightens indoors: the camera is already at its limit there.) |
| **Gemini model / daily limit** | Render → agribot-api → Environment: `GEMINI_MODEL` (now `gemini-3.5-flash-lite`), `AI_DAILY_LIMIT` (default 200) → Save, rebuild and deploy. |
| **Code changes** | Push to `main`. Changes in `api/` deploy to Render by themselves (~1–2 min); changes in `web/` rebuild the dashboard (~1 min, GitHub Actions). A device picks up a new dashboard on its next page load; check Rover → Signed in, which shows the build ("Build 10 · 6ae518e"). |
| **Car code** | Sketch `agribot_bt_car` in your Arduino sketchbook (OneDrive\Documents\Arduino). Board **Arduino Uno**, its own port → Upload. Phone app buttons send `1` forward, `2` back, `3` right, `4` left, `0` stop on release. **Stops on disconnect:** the Bluetooth module's STATE pin is wired to D2, so turning off the phone's Bluetooth stops the car at once. Hold a button to drive, let go to stop. If motor noise garbles the stop signal, the line ending your app sends after it still stops the car (backup stop). **Emergency stop: turn off the phone's Bluetooth**, for when the car keeps going after you let go (for example, out of range). The old 1 s dead-man stop is off (`HOLD_LIMIT_MS = 0` in the sketch; 3000 = a 3 s cap per press). **Flat car cells** give weak or dead wheels and Uno restarts: charge them the night before. Motors already run at 100% (no speed control in the code); more push = charged cells or a lower-loss driver. Serial Monitor 9600: `t` spins each wheel (left fwd, left back, right fwd, right back). A wheel the wrong way: swap its two numbers in `RIGHT_FWD/RIGHT_REV` or `LEFT_FWD/LEFT_REV`. The version from before the STATE wire is sketch `agribot_bt_car_backup_1s`. |
| **Flash the camera** | Arduino IDE → open `firmware/camera/agribot_camera/agribot_camera.ino` → Board **AI Thinker ESP32-CAM** → the **USB-SERIAL CH340** port (unplug other CH340 boards first) → Upload. Serial Monitor 115200: `p` prints config, `c` captures (the log shows size, timings and `luma`, the photo's brightness 0–255), `v` logs every check-in's time. |

## Free-tier things that bite

- **Render sleeps after 15 min** with no traffic and takes ~1 min to wake. A powered camera keeps it awake. Otherwise: Rover → **Wake API** first.
- **Supabase pauses** a free project after **7 days** of no use. Sign in to the dashboard the day before any demo.
- **Gemini free tier** has unpublished rate limits. If Google says it's overloaded, the API retries once by itself; still busy, the card shows the backup tomato check and says "Whole-plant check unavailable"; capture again in a minute.

## The day before the event

- [ ] Sign in to the dashboard (wakes Supabase). Rover → Wake API → HTTP 200.
- [ ] Full dry run on **your hotspot**: 10 captures in a row, including one on a real diseased plant.
- [ ] Second hotspot on a **different carrier** saved in the camera (portal, above).
- [ ] Record a 60-second backup video of one full capture landing.
- [ ] Charge: power bank, car battery, phone, laptop.
- [ ] Bring 2–3 potted plants (one tomato, one with visible spots or curl).

## On site, 30 minutes before

- [ ] Hotspot on (2.4 GHz, data on) → camera on → dashboard **Online**.
- [ ] Rover → **Wake API** → HTTP 200.
- [ ] Two test captures on your plants. Patrol off.
- [ ] Dashboard open on the laptop for the judges, phone for you.

## The 90-second demo

1. "Farmers spot disease late because scouting is slow. AgriBot goes and looks."
2. Drive the car to a plant, stop, press **Capture**: scan line → "Reading the plant…" → seconds later the **whole-plant check** with boxes on the sick leaves.
3. Read one finding out: problem, severity, advice, "find it near you".
4. Point the camera at the table → **"No plant in frame"**. "It refuses to diagnose what isn't a plant. Our first version called the ceiling blight."
5. **Disease pressure** band: "It also warns you from the local weather which diseases are coming."
6. **Field log**: every capture saved, from any phone. **Grow**: a growing guide for any crop in your region.

## When things go wrong

| Problem | Do this |
|---|---|
| Rover **offline** | "Offline" means no check-in for 30 s. Hotspot on, 2.4 GHz, data on? Camera powered? It reconnects by itself and reboots after 60 s without Wi-Fi. |
| **Live video** | Live → **Live video** (shown while the rover is online). Opens the camera's own page: ~1.5 frames a second at 320×180, only on devices joined to your hotspot, one viewer at a time. It freezes ~7 s during a capture, then carries on. Close the tab when done: while it's open the camera runs warmer and check-ins slow down. |
| **Live** shows an old photo | The Live photo is the newest capture. The page re-fetches when you come back to it (phone unlocked, tab reopened); if it still looks stuck, refresh. |
| Capture says **"Not received"** | Press again. Still failing: Wake API, then check mobile signal; switch to the second hotspot. |
| **"Whole-plant check unavailable"** | Gemini was slow or rate-limited (the API already retried once). The card shows the backup tomato check; capture again in a minute. |
| Camera LED **2 slow blinks** | Token rejected → new token → portal (above). |
| Camera LED **solid on** | Setup portal is open (double reset or no settings). Join AgriBot-Setup and save, or wait 5 min for it to restart. |
| Camera **hot to the touch** | Normal for an ESP32-CAM up to "warm but holdable" (its radio never sleeps: sleeping made uploads 2–3× slower). Keep it out of closed boxes and direct sun. Too hot to hold for 5 s, or a smell: unplug and check the wiring. |
| Mobile data dead everywhere | Dashboard with `?replay` (`…/agribot/?replay#/live`) shows recorded samples, **say it's recorded**; or play the backup video. Open that link once **the day before, while online** (or Add to Home Screen) so the page is cached. |

## Honest answers for Q&A

- **What does the diagnosis?** Google's Gemini vision model reads the whole plant and makes the diagnosis. Our own tomato model runs on every photo in ~0.2 s as the backup when Gemini is busy or down, and as a second opinion on tomatoes.
- **Accuracy?** Gemini: about 90% correct in our own field checks (50 field notes). That's our check, not a lab-certified figure. Our tomato model: 78.5% on 200 lab photos (may overlap its training data). Never compare the two numbers: they were measured on different photos.
- **Isn't that just a Gemini wrapper?** The model is a part we rent. What we built is the rover that gets the photo from inside the crop, the field log per bed, the backup when the cloud fails, and the FPO model that makes it affordable.
- **Without internet?** No: it needs mobile data. That's the trade-off for any phone being able to see results and every capture being stored.
- **Cost?** Free tiers: Render, Supabase, GitHub Pages, Gemini.
- **Security?** Hashed per-device tokens, row-level security, private photo storage, verified HTTPS on the camera, no passwords in the code.
