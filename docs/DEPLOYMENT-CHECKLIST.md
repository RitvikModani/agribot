# Before AgriBot goes to a farmer

Every box is ticked, with a name and a date, before a rover runs on a field whose owner will act on what it says.
The competition demo does not need this list; a farmer pilot does. Read docs/SAFETY.md first.

## 1. People

- [ ] A named KVK or state agriculture officer has agreed to review AgriBot's flags for the pilot.
      Name, office, phone: ______________________
- [ ] That officer has read docs/SAFETY.md, including the appendix, and the advice table in `web/src/lib/advice.ts`,
      and signed below for each crop that will show disease names.
- [ ] A named person (not the farmer) checks every disease flag and every "unsure" pin within 48 hours of the scan,
      using the photo, and records whether it was right. Name: ______________________
- [ ] The farmer has been told, in Telugu, in person: AgriBot can be wrong; it never tells you what to spray; show
      the leaf to the KVK before you spray anything. The Kisan Call Centre (1800-180-1551, free, 6 am to 10 pm every
      day, mkisan.gov.in) is there if the KVK can't be reached.
- [ ] The farmer has the one-page guide (docs/FIELD-GUIDE-TE.md), printed, and a Telugu speaker has checked its
      wording and the Telugu line in the app.

## 2. Accuracy, per crop

For each crop that will show disease names (`DISEASE_NAMING_CROPS`):

| Crop | Rover photos checked by a person (≥ 50 committed) | Wilson low (≥ 0.75) | False alarm rate | Missed disease rate | Officer sign-off (name, date) |
|---|---|---|---|---|---|
| | | | | | |
| | | | | | |

- [ ] Measured on photos taken by the rover's own camera in this district, not the training collections.
- [ ] Missed disease (diseased called healthy) is below 5% for each crop, or the crop's "healthy" answer is also
      sent to a person (add it to `NO_HEALTHY_CROPS`). Tea is on that list already; leave it there.
- [ ] Every crop not in the table stays off `DISEASE_NAMING_CROPS`.

## 3. Software

- [ ] Migrations 0001 to 0009 applied; `bash supabase/tests/migrations/run.sh` passes.
- [ ] `pytest` in `api/` passes; web tests pass with the project's own `npm test` (they were last run through a
      stand-in runner, not vitest itself); `make -C firmware/camera/tests` passes.
- [ ] Both firmware sketches compile in the Arduino IDE and pass the bench checklist in docs/firmware.md, including
      the brownout and camera-unplug checks.
- [ ] `GEMINI_API_KEY` is unset for the pilot (docs/SAFETY.md section 4).
- [ ] `DISEASE_NAMING_CROPS` matches the signed table above. Tomato is not on it.
- [ ] Every disease screen shows non-chemical steps and the KVK line; no screen names a chemical or a dose.

## 4. In the field

- [ ] The rover's battery and motor wiring don't cause brownouts (no `[boot] started by BROWNOUT` in a 30-minute run).
- [ ] The camera recovers when its ribbon is reseated, without a reboot.
- [ ] Offline: a scan in a dead spot uploads its frames later; a spot that was never scanned shows as unscanned,
      never as healthy.
- [ ] A stop button or switch cuts the motors, and someone is beside the rover whenever it moves.

## 5. After each week of the pilot

- [ ] Count right, wrong and unsure per crop from the person's checks. If any crop drops below the bar, take it off
      `DISEASE_NAMING_CROPS` that day.
- [ ] Record any time a farmer acted on AgriBot without the KVK step, and why.

Signed (officer): ______________________   Date: __________

Signed (project lead): ______________________   Date: __________
