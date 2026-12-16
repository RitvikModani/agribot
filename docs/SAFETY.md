# AgriBot safety rules

AgriBot's answer can lead a farmer to spray, or not to spray. A wrong spray costs money, can poison the person
spraying, and can leave residue on food. A missed disease can cost the crop. These rules decide what the app is
allowed to say. Change them only with a named agriculture officer's sign-off (see DEPLOYMENT-CHECKLIST.md).

## 1. No chemical names or doses, anywhere a farmer reads

- The app never names a pesticide, fungicide, insecticide, product or dose. Every disease screen shows only
  non-chemical steps taken from an official source (TNAU Agritech, NIPHM, ICAR; `web/src/lib/advice.ts`, each entry
  with its source link), then: "Show this leaf to your KVK or agriculture officer before you use any treatment."
  The same line is shown in Telugu.
- The old "Buy" step and its shop finder are gone. "Ask KVK" finds the nearest Krishi Vigyan Kendra and government
  agriculture offices instead.
- Gemini (the optional second opinion) is told not to name chemicals, and its `active_ingredient` field is gone.
  Because a prompt is not a guarantee, any advice or summary it returns that mentions a chemical, a formulation code
  (EC, WP, SC...), a dose or a percentage is replaced with the KVK line, on the server (`api/app/diagnosis.py`) and
  again in the browser (`safeAdvice`).
- Why not show the official doses with a warning? The sources disagree with each other and with the current banned
  list (see the appendix: phorate, carbofuran, monocrotophos and others still appear in older pages). A KVK officer
  knows the local label, the resistance pattern and the waiting period before harvest. The app does not.

## 2. Disease names only for crops where the model has earned it

The model only names a disease when the photo's crop is on `DISEASE_NAMING_CROPS` (default: Chilli, Cotton,
Groundnut and the 13 crops that passed in round 4 below).
On every other crop a disease answer becomes "Not sure: get it checked" (reason `crop_not_validated`), and on the
field map the spot is pinned for a person to look at. "Healthy" is shown on every crop except those in
`NO_HEALTHY_CROPS` (default: Tea), which get the same "Not sure" and the same pin. Why tea: round 5 below.

**The bar:** on at least 50 test photos of that crop where the model committed to an answer, the lower end of the
95% Wilson interval for "the answer was right" must be at least 0.75. In plain words: even on a bad-luck reading
of the test, at least 3 in 4 committed answers are right.

Numbers for the shipped model (`agribot_multicrop_v1`, threshold 0.6, crop known from the season):

| Crop | Test photos | Committed | Right | Wilson low | Sent to a person | False alarm | Missed disease | Wrong disease | Names diseases? |
|---|---|---|---|---|---|---|---|---|---|
| Cotton | 342 | 337 | 335 | 0.98 | 1.5% | 0.6% | 0.6% | 0% | yes |
| Groundnut | 172 | 170 | 168 | 0.96 | 1.2% | 0% | 0% | 1.8% | yes |
| Chilli | 90 | 68 | 60 | 0.78 | 24% | **11%** | 0% | 8.3% | yes, just |
| Tomato | 69 | 33 | 24 | 0.56 | 52% | 12.5% | 0% | 13% | **no** |
| Maize | 26 | 21 | 10 | 0.28 | 19% | n/a | 0% | **42%** | **no** |
| Potato | 16 | 12 | 6 | 0.25 | 25% | n/a | 0% | **38%** | **no** |

False alarm: healthy leaf called diseased. Missed disease: diseased leaf called healthy. Wrong disease: diseased leaf
given another disease's name. Rates are out of the photos of that kind; "sent to a person" means the model was unsure.

**Worst cases, said plainly:**

- Maize and potato: when the model commits to a disease name it is wrong about half the time, and it is often very
  sure (potato late blight called early blight at 99%). These names are switched off.
- Tomato: wrong disease on 13% of diseased photos; 8 of 100 photos of other plants got a tomato disease name.
  Switched off for farmers.
- Chilli: 2 of 18 healthy leaves (11%) were called diseased, one at 96% (leaf curl). It passes the bar only just.
  Treat chilli names as "probably", and keep the person-checks-every-flag rule in the pilot.
- Other plants (weeds, border crops): on 332 photos of plants no model version was ever trained on (blueberry,
  raspberry, strawberry, PlantDoc), v1 gave a groundnut disease name to 7 (2.1%), a cotton or maize one to 2 each, a
  chilli one to 1. See "Model v2 was trained and not shipped" below.

**Same-source caveat.** The cotton, groundnut and chilli test photos come from the same collections as the training
photos (different images, same cameras, fields and people). Real field photos from a rover will be harder. So the
gate is provisional: it must be re-measured on pilot photos taken by the rover, checked by a person, before it is
trusted. Until then, a person checks every flag (DEPLOYMENT-CHECKLIST.md).

### Model v2 was trained and not shipped

v2 (`multicrop-mnv3-v2`) adds a "not a crop AgriBot knows" class, trained on apple, cherry, grape, orange, peach and
squash photos, plus blur, shadow, glare and colour-cast augmentation. Same test photos, same rules, threshold 0.6:

| | v1 (shipped) | v2 |
|---|---|---|
| Chilli committed answers right (Wilson low) | 60 of 68 (0.785) | 58 of 69 (**0.737**, below the bar) |
| Chilli healthy leaves called diseased | 2 of 18 | 3 of 18 |
| Cotton diseased leaves called healthy | 1 of 164 | **4 of 164** |
| Groundnut wrong or missed disease | 2 of 112 | 2 of 112 |
| Unseen plants given a groundnut disease name | 7 of 332 | 3 of 332 |
| Unseen plants given any chilli or cotton name | 3 of 332 | 0 of 332 |
| Held-out unknown plants recognised as unknown | n/a | 98% |

v2 is clearly better at saying "that is not a crop I know", and worse where it matters most: it would lose chilli
disease names under the bar, and it misses more cotton disease (a miss means the farmer does nothing). The rule was
to ship v2 only if it was at least as safe as v1 on every crop that names diseases. It isn't, so v1 stays. The
differences are a few photos each, so neither model is proven better on chilli; the bar decides. Flip
test-time augmentation (averaging with a mirrored photo) was also measured on both and changed no decision.

Next try: keep v1 for the diagnosis and use v2 only as a weed filter (if v2 says "not a crop", the photo goes to a
person). That costs a second model per photo and needs its own measurement before it ships. Numbers:
`model/multicrop/results/`.

### Round 3: a higher bar for chilli, and why no new model shipped

The goal was a model better than v1 on chilli and cotton that keeps v2's "not a crop I know" gain. Every option was
picked on the validation photos and only then scored on the test photos (threshold 0.6 unless the row says otherwise):

| Option | Chilli right of committed (Wilson low) | Cotton misses / false alarms | Groundnut | Unseen plants given a disease name (chilli, cotton, groundnut, tomato) | Chilli photos sent to a person |
|---|---|---|---|---|---|
| v1 (shipped) | 60 of 68 (0.785) | 1 / 1 | 168 of 170 | 1, 2, 7, 1 | 22 of 90 |
| **v1, chilli bar 0.75** | **55 of 60 (0.819)** | 1 / 1 | 168 of 170 | 1, 2, 7, 1 | 30 of 90 |
| v1 and v2 averaged, mirrored too, chilli 0.75 | 54 of 59 (0.816) | 1 / 1 | 167 of 169 | 0, 0, 4, 1 | 31 of 90 |
| v1 and v2 averaged, no mirror, chilli 0.75 | 55 of 60 (0.819) | 2 / 2 | 168 of 170 | 0, 0, 4, 1 | 30 of 90 |
| v2 retrained 4 more epochs, field photos weighted 6x (best epoch) | 39 of 42, too few committed | 1 / 2 | 171 of 172 | 0, 0, 1, 0 | most |

What this shows:

- **The chilli gain comes from the bar, not from a new model.** v1 with chilli at 0.75 gets the same chilli result
  as every model mix, and changes nothing on cotton or groundnut. It costs 8 more chilli photos in 90 going to a
  person, which is the safe direction. This is what the API now does (`UNSURE_CROP_CONFIDENCE`, default
  `Chilli=0.75`).
- **Nothing beat v1 on cotton.** The best mix only ties it; the retrained model adds a cotton false alarm.
- **The model mix is the only thing that keeps the weed gain** (unseen plants named 11 times in 332 with v1, 5 with
  the mix), but it runs four model passes per photo and needs the 35 MB v2 file on the server. Not built into the
  API yet: a per-crop bar was the change the numbers clearly support.
- Honest caveat: the differences are a handful of photos, and the test photos for the v1/v2 options had been looked
  at before the validation-only rule was fixed. Treat 0.819 as "chilli stays above the bar with margin", not as a
  proven 3-point gain.

### Round 4: every common Indian crop with public data (v4, Dec 2026)

v4 is one model for 24 crops plus "not a crop I know" (148 labels), trained on 29 public leaf-disease sets
(model/multicrop/DATA.md). Each crop was held to the same bar as before: at least 50 named test photos from fields
or the web, and the lower 95% bound of "named disease was right" at least 0.75. The confidence bar for each crop was
fitted on the validation photos only (the lowest of 0.60 to 0.98 that is right 95% of the time there), then scored
once on the test photos. Numbers: model/multicrop/results/safety_v4.json.

**Passed on v4, disease names on:**

| Crop | Right of named (Wilson low) | Crop | Right of named (Wilson low) |
|---|---|---|---|
| Rice (paddy) | 939 of 992 (0.931), bar 0.69 | Cassava | 497 of 524 (0.926), bar 0.84 |
| Wheat (web photos) | 678 of 711 (0.936) | Banana | 260 of 271 (0.929) |
| Sugarcane | 676 of 685 (0.975) | Bean | 187 of 192 (0.940) |
| Brinjal | 581 of 591 (0.969) | Cabbage or cauliflower (web photos) | 179 of 183 (0.945) |
| Snake gourd | 288 of 290 (0.975) | Black gram | 150 of 150 (0.975) |
| Papaya | 201 of 211 (0.915), bar 0.72 | Cucumber | 96 of 99 (0.915), bar 0.71 |
| Soybean | 65 of 65 (0.944) | | |

**Kept on v1:** Chilli, Cotton and Groundnut. On v4 chilli drops to 36 named photos (0.797), under the 50 the bar
needs, and cotton's false alarms rise from 0.6% to 1.7%. So the API routes these three crops to v1 (`CROP_MODELS`):
a chilli season always uses v1 at its 0.75 bar (55 of 60, 0.819), exactly as before, and a photo with no season that
v4 thinks is chilli, cotton or groundnut is judged again by v1. No crop that passed before can get worse.

**Failed, answers "unsure, show a KVK expert":**

| Crop | Why |
|---|---|
| Tomato, Potato, Maize | Too few field photos named confidently (7, 3 and 9). The fitted bars are 0.98, 0.98, 0.97 |
| Mango | 96 field photos, but none cleared the bar; the other 591 are lab photos, which never count |
| Tea | 29 of 29 right, but under 50 and the field set has only healthy leaves |
| Citrus, Guava, Pigeon pea (red gram) | Lab photos only. A lab score says nothing about a field leaf |
| Okra, Onion, Chickpea, Green gram, Pearl millet, Sorghum, Coconut, Pomegranate, Bitter gourd, Bottle gourd | No public labelled leaf-disease photos this project can reach |

Unseen plants (weeds and other crops the model never saw) were given a disease name at most 2 times in 332 for
any crop, better than v1's 7.

Caveats, read before a pilot:

- The test photos come from the same collections as the training photos (different photos, copies removed, but the
  same cameras and fields). Real Telangana fields will score lower. The KVK sign-off in DEPLOYMENT-CHECKLIST.md is
  still what switches a crop on for farmers; this list is the most the data allows, not a field result.
- Wheat and cabbage or cauliflower were tested on web photos, not field photos.
- Many of the sets have no licence and are for research only (DATA.md). Check before any paid use.

Steelman of the two-model choice. The best case against it: two models mean two files to load (16 MB of RAM more,
measured), two versions in the capture rows, and a no-season photo that looks like chilli runs both models (about
10 ms more on one server CPU thread). The load-bearing claim is that v1 is really better on chilli and cotton. It holds on these numbers but by
a handful of photos (cotton: 2 vs 6 misses and false alarms). Verdict: keep it, because the alternative is switching
off chilli disease names, the crop the pilot is for. Drop v1 the day a retrained model passes chilli on its own.

### Round 5: new field photos, and no new crop (Dec 2026)

Ten crops fail the bar. 19 new photo sets were downloaded for seven of them (DATA.md, round 5). For each crop a small
last layer was trained on v4's features and scored with the rules above (`unseen_eval.py`,
`results/unseen_round5.json`).

**One extra test, stricter than the bar.** Round 4's caveat said that test photos from the training collection are
"necessary, not enough". This round shows how far from enough. So each crop also had to pass on a whole collection it
never trained on. The extra test can keep a crop off the list, never put one on.

| Crop | Same collections: right of named (Wilson low) | Collections it never saw | Names on? |
|---|---|---|---|
| Tomato | 406 of 424 (0.934) | 7 of 39; 92 of 235 (0.331); 82 of 263 (0.259) | No |
| Potato | 125 of 129 (0.923) | Java 607 of 1,065 (0.540); CIP 107 of 121 (0.815); Peru 25 of 25, too few; PlantDoc 77 of 114 (0.585) | No |
| Maize | 223 of 231 (0.933) | MahindiNet 115 of 219 (0.459; armyworm not taught in that run); Indian farmers' photos 20 of 30 | No |
| Okra | 576 of 598 (0.945) | Tamil Nadu 194 of 933 (0.183); Bangladesh 64 of 478 (0.106); yellow vein set 1,059 of 1,289 (0.800) | No |
| Onion | 81 of 83 (0.916) | 1 of 411 (two of its three diseases not taught) | No |
| Mango | no openly licensed field set | taught on lab photos: 35 of 60 (0.457) | No |
| Tea | 592 of 617 (0.941) | Bangladesh 993 of 1,235 (0.781); China 1,495 of 1,705 (0.860) | **No, held back (below)** |
| Red gram, chickpea, green gram | no usable photos | | No |

A disease the layer was never taught counts as wrong if it's named, because a farmer's field has those too. Six of seven
pass on their own photos, and five of those six fall apart on somebody else's. A farmer is always somebody else.

**Why tea stays off although it passes.** It's the only crop that passed both tests, so this is a decision and not a
rule. Reasons:

- Both unseen sets are bursts: many shots of one bush. Counted once per burst, the lower bound drops to 0.679 and
  0.675, under 0.75.
- On 303 sick leaves from the Nilgiris, the only Indian tea photos here, it names something on 140 and calls 18 healthy.
  The set doesn't say what the disease is, so none of those names can be checked.
- Blister blight isn't in any of these sets, so it would be named as something else. Red spider is mostly missed.
- "Healthy" was given a disease name on 101 of 650 healthy leaves in the Bangladesh set.

The best case for switching it on: the written bar is met, twice, on other people's photos, and no crop on today's
list has been tested that way. That's true, and it's why this is the first crop to re-test. Fifty named photos from one Indian tea garden
would decide it.

### Round 5 also checked the crops that already name diseases

`shipped_eval.py` runs the server's own code on photos no model version trained on (`results/shipped_round5.json`).

**434 farmers' photos, each with an expert's diagnosis** (DigiGreen, mostly India, season crop set). The app said
"unsure" on 397. It named a disease on 23: **2 right, 11 wrong, and 10 on healthy plants** (of 109 healthy). It called 5
sick plants healthy.

| Crop | Photos | Disease named | Right |
|---|---|---|---|
| Brinjal | 80 | 8 | 0 |
| Banana | 20 | 6 | 1 |
| Cabbage or cauliflower | 33 | 5 | 0 |
| Wheat | 38 | 2 | 1 |
| Papaya, rice | 43, 34 | 1 each, both on healthy plants | 0 |
| Chilli, groundnut, bean, cotton, cucumber | 120, 27, 31, 4, 4 | 0 | |

These are mostly whole plants, which is nearer to what a rover sees than the close-ups the model learned from. 23 is too
few to judge any crop. It's still a warning about brinjal, banana and cabbage or cauliflower, where round 4's 96 to 98%
came from the training collections. `DISEASE_NAMING_CROPS` can drop them until rover photos say otherwise. Nothing was
changed here.

**Sick leaves called healthy.** When this was measured "healthy" was shown on any crop, proven or not, so it was checked
on the new sets:

| Crop | Sick leaves called healthy |
|---|---|
| **Tea, Nilgiris** | **148 of 303** |
| Tea, Bangladesh and China | 69 of 1,850; 27 of 2,577 |
| Tomato, Pakistan and Sri Lanka | 2 of 2,969; 0 of 846 |
| Potato, Java and Peru | 6 of 2,875; 0 of 268 |
| Maize; mango | 0 of 431; 0 of 495 |

Tea is the exception to "the model almost never calls a sick leaf healthy". v4's only photos from that Nilgiris set were
its healthy ones, so it seems to have learned the place and not the leaf. 
**Fixed by switching "healthy" off on tea** (Ritvik's call, 16 Dec 2026): `NO_HEALTHY_CROPS=Tea` is the default, in the
photo answer and on the field map. Rerun on the same photos with the crop
set (`results/shipped_tea_off.json`): 148 of 303 became 0, 69 of 1,850 became 0 and 27 of 2,577 became 0. The 434
farmers' photos gave exactly the same answers as before. The cost is that a healthy tea leaf says "Not sure" too, so AgriBot now
has no answer of its own on tea at all. Gemini's answer there is marked as a guess, and can still read "it may be
healthy".

To switch it back on, tea has to be measured on sick and healthy Indian tea leaves from gardens the model never saw, with
under 5% of the sick ones called healthy (the limit in docs/DEPLOYMENT-CHECKLIST.md).

**Still open: photos taken with no crop set.** Outside a scan the model has to guess the crop too, and then a sick leaf can
come back as another crop's "healthy". Sick maize did on 61 of 431 photos (55 of them as healthy wheat), against 0 with
the crop set. Potato did on 264 of 2,875 and 27 of 268, against 6 and 0. Tea still does on 49 of 4,730. When Gemini
answers, its answer is shown in place of this one. When it doesn't, the farmer sees "Healthy". Start a scan with the
season's crop set before trusting a "healthy".

## 3. Unsure means unsure

- Below the confidence threshold (0.6, chilli 0.75), or when the top two answers are within 0.15, or when the model doesn't
  believe the photo is the season's crop, the answer is "Not sure: get it checked". The app does not show the
  disease name it was leaning towards (reviewers still see the top three answers in the data).
- Confidence is shown as a plain percentage next to every answer.
- A leaf the model doesn't recognise as any of its crops says "Not a crop AgriBot knows".

## 4. Gemini is an opinion, not a diagnosis

Gemini's whole-plant check is labelled "AI opinion, not checked by a person" and carries the KVK line. The
review council recommended hiding it from farmers altogether. It stays for now because the competition demo relies
on it; **for the farmer pilot, turn it off** (leave `GEMINI_API_KEY` unset).

### On a crop AgriBot can't speak for, it is only a guess

When AgriBot is unsure and the plant is one it doesn't know (`not_a_known_crop`) or a crop whose disease names are off
(`crop_not_validated`), Gemini's answer is saved marked `guess` (`app/safety.py` `gemini_only_guesses`) and:

- **The headline stays AgriBot's own "Not sure: get it checked" or "Not a crop AgriBot knows".** Gemini's words appear
  only in a box titled "AI guess, show a KVK expert before you spray": the plant and what it could be. No severity,
  advice or summary, because those read like a diagnosis. A problem name that mentions a chemical is dropped.
- **Nothing else in the app treats it as a diagnosis:** not the problem boxes, the report's top problems, "Treat this"
  or the health mix, where it counts as unsure. The weekly plan says "Get N unsure leaves checked", and it no longer
  says "All clear" while any leaf is unsure.
- **The field map never hears the name.** The spot is pinned "Needs a person". A suspected disease on an unproven crop
  now votes like a diseased frame when a cell is decided, except that when it wins the cell is a pin with no name.
  Before this, those frames didn't vote, so two healthy frames could hide any number of them. One stray flag among
  more healthy frames is still outvoted, as it is on a proven crop: pinning every cell with a single flag would pin
  most of a healthy field, and pins that are usually wrong stop being walked to. Gemini can't take such a pin away.
- **If Gemini is down, limited or off, the answer stays unsure**, exactly as before.

The rule also covers the shakier photos of those same crops (low confidence, close call). Otherwise a tomato photo at
97% would be a guess while one at 50% got Gemini's name as its headline. It does not cover an unsure photo on a crop
whose names are on (a chilli leaf at 70%), or a "healthy" AgriBot is sure of where Gemini sees a disease: there
Gemini's opinion is still the headline, as before.

`DISEASE_NAMING_CROPS` decides all of this, so the demo setting in section 5 also keeps Gemini's tomato names as the
headline on the stall.

**The case against showing a guess at all.** A farmer reads the disease name and not the label above it, buys a spray
for it, and is wrong, on exactly the crops where nothing has been measured. There is no evidence that the label
changes what people do. That holds, and it is why Gemini stays off for the pilot. What this change does is narrower:
until now the same name was the headline on these photos, in red, with advice under it and "Treat" lit up. Verdict:
keep it as a strict reduction of what Gemini could already say. It is not a reason to switch Gemini on for farmers.

**Measuring Gemini.** `model/multicrop/gemini_eval.py` scores it on the same held-out photos, with the same bar. Passing
would be evidence for section 5, not a switch.

## 5. Switching a crop on

1. Collect at least 50 rover photos of that crop, labelled by an agriculture officer.
2. Run `model/multicrop/safety_eval.py` on them and check the bar above.
3. Get a named KVK or agriculture officer to sign the deployment checklist for that crop.
4. Add the crop to `DISEASE_NAMING_CROPS` and record the date, numbers and signer in this file.

**Demo only:** the competition demo uses tomato leaves. For the demo, and never for farmers, set
`DISEASE_NAMING_CROPS=Tomato,Chilli,Cotton,Groundnut` and say on the stall that tomato names are off in the field
version and why.

## Appendix: what the official sources say (for the reviewing officer only)

Collected from official extension pages to help a KVK officer review the advice table. None of this is shown in the
app. Doses are copied as written; several sources are old, and some list chemicals that are now banned or restricted
in India, which are marked. **Confirm every entry with your KVK or agriculture officer before use.**

| Crop | Problem | What the source says to spray (as written) | Excluded, and why | Source |
|---|---|---|---|---|
| Chilli | Bacterial spot | copper oxychloride 2.5 g/l; mancozeb 2 g/l; Bordeaux mixture (seedlings) 1. Per cent; copper oxychloride (seedlings) 0.25% | mercuric chloride (seed treatment): Mercury compound; streptomycin: Ministry of Agriculture draft order (17 Dec 2021) proposed a full ban on streptomycin + tetracycline in agriculture from 1 Jan 2024. The fin… | [TNAU Agritech Portal](https://agritech.tnau.ac.in/crop_protection/chilli_diseases_4.html) |
| Chilli | Cercospora leaf spot | mancozeb 0.25%; chlorothalonil 0.1% | | [TNAU Agritech Portal](https://agritech.tnau.ac.in/crop_protection/chilli_diseases_5.html) |
| Chilli | Leaf curl caused by mites/thrips (murda complex) | imidacloprid 70% WS (seed treatment) 12 g /kg of seed; imidacloprid 17.8 % SL (thrips) 3.0 ml/10 lit.; fipronil 5 % SC (thrips) 1.5 ml/lit.; spinosad 45 % SC (thrips) 3.2 ml/10 lit.; emamectin benzoate 5 % SG (thrips) 4 g/10 lit.; thiacloprid 21.7 % SC (thrips) 6.0 ml/10 lit.; fenazaquin 10 % EC (yellow mite) 2.0 ml/lit.; spiromesifen 22.9 % SC (yellow mite) 5.0 ml/10 lit.; propargite 57 % EC (yellow mite) 2.5 ml/lit.; hexythiazox 5.45 % EC (yellow mite) 8.0 ml/10 lit.; fenpyroximate 5 % EC (yellow mite) 1.0 ml/lit.; milbemectin 1 % EC (yellow mite) 6.5 ml/10 lit.; diafenthiuron 50 % WP (yellow mite) 8.0 g/10 lit.; chlorfenapyr 10 % SC (yellow mite) 1.5 ml/lit. | phorate 10 % G: Phorate is BANNED in India (PIB release 3 Feb 2023, banned list as on 01.10.2022).; carbofuran 3% G: S.O. 4294(E), 29 Sep 2023 restricts carbofuran to the 3% encapsulated granule (CG) only; dimethoate 30 % EC: S.O. 4294(E), 29 Sep 2023 removed dimethoate use on fruits and vegetables consumed raw; oxydemeton-methyl 25 % EC: Not on India's banned list but highly toxic (WHO class Ib); ethion, phosalone, quinalphos, buprofezin: Listed by the source and not found banned | [TNAU Agritech Portal](https://agritech.tnau.ac.in/crop_protection/crop_prot_crop_insect-veg_chillies_pest%26disease.html) |
| Chilli | Nutrient deficiency | zinc sulphate (soil, Zn-deficient areas) 25 kg/acre; calcium chloride or calcium nitrate (foliar, calcium deficiency) (no dose given) | | [AESA based IPM](https://niphm.gov.in/IPMPackages/Chilli.pdf) |
| Chilli | Powdery mildew | wettable sulphur 3 g/l; carbendazim 1 g/l; wettable sulphur 0.25% | dinocap: BANNED in India by the Insecticides (Prohibition) Order 2023, S.O. 4294(E), 29 Sep 2023 (dicofol, dinocap, methomyl). | [TNAU Agritech Portal](https://agritech.tnau.ac.in/crop_protection/chilli_diseases_3.html) |
| Maize | Gray leaf spot (Cercospora) | none given | | no official page found |
| Maize | Common rust | mancozeb 75 WP 2g ... per liter water; hexaconazole 5 EC 1 ml ... per liter of water; azoxystrobin 18.2% + difenoconazole 11.4% 1 ml ... per liter of water | | [ICAR-Indian Institute of Maize Research / AICRP Maize](https://aicrpmaize.icar.gov.in/?p=1172) |
| Maize | Northern (Turcicum) leaf blight | mancozeb 75 WP 2.5g ... per liter of water; hexaconazole 5 EC 1 ml ... per liter of water; azoxystrobin 18.2% + difenoconazole 11.4% 1 ml ... per liter of water | | [ICAR-Indian Institute of Maize Research](https://iimr.icar.gov.in/?p=2134) |
| Groundnut | Alternaria leaf spot | mancozeb 0.3%; copper oxychloride 0.3%; carbendazim 0.1% | | [TNAU Agritech Portal](https://agritech.tnau.ac.in/crop_protection/groundnut_diseases/groundnut_d6.html) |
| Groundnut | Early and late leaf spot (tikka) | carbendazim 0.1%; mancozeb 0.2%; chlorothalonil 0.2% | | [TNAU Agritech Portal](https://agritech.tnau.ac.in/crop_protection/groundnut_diseases/groundnut_d2.html) |
| Groundnut | Rosette | none given | oxydemeton-methyl 25 EC (aphid vector): This is the only chemical named | [TNAU Agritech Portal](https://agritech.tnau.ac.in/govt_schemes_services/aas/groundnut_ex1.html) |
| Groundnut | Rust | mancozeb 1000g /ha; chlorothalonil 1000g /ha; wettable sulphur 2500g /ha | tridemorph: Tridemorph is BANNED in India (PIB release 3 Feb 2023, banned list as on 01.10.2022). | [TNAU Agritech Portal](https://agritech.tnau.ac.in/crop_protection/groundnut_diseases/groundnut_d3.html) |
| Potato | Early blight | mancozeb 2 g/lit; chlorothalonil 2 g/lit | | [TNAU Agritech Portal](https://agritech.tnau.ac.in/horticulture/horti_vegetables_potato.html) |
| Potato | Late blight | mancozeb 2 g/lit; chlorothalonil 2 g/lit | | [TNAU Agritech Portal](https://agritech.tnau.ac.in/horticulture/horti_vegetables_potato.html) |
| Tomato | Bacterial spot | none given | streptocycline (streptomycin sulphate 9% + tetracycline hydrochloride 1%): The only chemical official sources give | [TNAU Agritech Portal](https://agritech.tnau.ac.in/crop_protection/tomato_diseases_11.html) |
| Tomato | Early blight | iprodione 50% WP 600 g/ac; azoxystrobin 23% SC 200 ml/ac; mancozeb 35% SC 1 kg/ac; metiram 70% WG 1.0 kg/ac; pyraclostrobin 20% WG 200 g/ac; zineb 75% WP 800 g/ac; azoxystrobin 18.2% + difenoconazole 11.4% SC 200 ml/ac; metiram 55% + pyraclostrobin 5% WG 600 g/ac; tebuconazole 50% + trifloxystrobin 25% WG 140g/ac | | [TNAU Agritech Portal](https://agritech.tnau.ac.in/crop_protection/tomato_diseases_2.html) |
| Tomato | Late blight | cyazofamid 34.5% SC 80 ml/ac; azoxystrobin 23% SC 200 ml/ac; mancozeb 35% SC 1000 g/ac; zineb 75% WP 800 g/ac; azoxystrobin 18.2% + difenoconazole 11.4% SC 200 ml/ac | | [TNAU Agritech Portal](https://agritech.tnau.ac.in/crop_protection/tomato_diseases_8.html) |
| Tomato | Leaf mold | none given | | no official page found |
| Tomato | Septoria leaf spot | fluxapyroxad 250 g/l + pyraclostrobin 250 g/l SC 200-250 ml/ha | | [TNAU Agritech Portal](https://agritech.tnau.ac.in/crop_protection/tomato_diseases_4.html) |
| Tomato | Two-spotted spider mite | fenazaquin 10% EC 500 ml in 200 l of water/acre; spiromesifen 22.9% SC 250 ml in 200 l of water/acre | | [AESA based IPM](https://www.niphm.gov.in/IPMPackages/Tomato.pdf) |
| Tomato | Target spot | none given | | no official page found |
| Tomato | Yellow leaf curl virus | imidacloprid 17.8 % SL (seedling root dip before transplanting, against whitefly vector) 60-70 ml in 200 l of water/acre | | [AESA based IPM](https://www.niphm.gov.in/IPMPackages/Tomato.pdf) |
| Tomato | Mosaic virus | none given | | [AESA based IPM](https://www.niphm.gov.in/IPMPackages/Tomato.pdf) |
| Cotton | Diseased (generic) | none given | | no official page found |
