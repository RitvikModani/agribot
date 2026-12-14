# Multicrop model: where the training data comes from

No images are committed. `build_dataset.py` reads these sources from disk and writes two things:
- a resized cache;
- `manifest.csv`, with columns path, label, source and split.

| Source | What it is | Used for | Licence | Split |
|---|---|---|---|---|
| PlantVillage `raw/color` (github.com/spMohanty/PlantVillage-Dataset) | Lab photos: one leaf on a plain table | Tomato, potato, maize and soybean. Bell pepper photos train the Chilli bacterial spot and healthy labels | CC BY-SA 3.0 (the repo's dataset card) | Hash split 85/15. Train is capped at 700 photos per class, because more lab leaves add lab bias, not knowledge |
| PlantDoc (github.com/pratikkayal/PlantDoc-Dataset) | Web photos of real plants in fields and gardens | The same crops, as field examples | CC BY 4.0 | Its own test split is the **field benchmark**. 15% of its train split becomes val |
| Chilli leaf classification (Mendeley Data tf9dtfz9m6, GitHub mirror by ai-agriculture-circuits-and-systems) | 532 field photos of chilli leaves | Chilli: Cercospora, leaf curl (mites/thrips), nutrient deficiency, powdery mildew, healthy | CC BY 4.0 | 70/15/15 |
| Cotton disease prediction (github.com/auchinto-c/Cotton-Disease-Prediction) | Phone photos of cotton leaves and plants | Cotton: diseased or healthy only | MIT | Train, with 15% moved to val. Its val and test splits are our test |
| Groundnut leaf diseases (github.com/doussou1999) | 1,720 phone photos | Groundnut: Alternaria, early/late leaf spot, rosette, rust, healthy | **No licence published, so research use only.** Ask the author before any commercial use, or replace these photos with KVK ones | Its own splits |

Bell pepper and chilli are the same species (Capsicum annuum). Bacterial spot is caused by the same Xanthomonas on both.

## Gaps to say out loud

- **Red gram (pigeon pea):** I couldn't find any open image set (Dec 2026), so the model has no red gram labels. The unsure rules judge a red gram field as "wrong crop", and the map pins it for a person to check.
- **Cotton labels are coarse:** the data only says diseased or healthy. Pink bollworm lives inside the boll and doesn't show on leaves, so the rover can't see it. Don't claim it.
- **Chilli has only 532 field photos.** It is the crop that matters most in Warangal and Khammam, and it has the least data.
  - Next step: collect 300 to 500 chilli phone photos labelled by a KVK scientist.
  - Split them by what the farmer would do: thrips curl (leaves curl upward), mite curl ("murda", curls downward), virus, anthracnose.
- **PlantVillage accuracy is not field accuracy.** Lab leaves on a table score in the 90s, while real field photos score far lower. Every number in EVAL.md says which kind of photo it was measured on.

## Credits

- PlantVillage: Hughes & Salathé 2015; Mohanty, Hughes & Salathé 2016.
- PlantDoc: Singh et al. 2020.
- The authors of the chilli, cotton and groundnut sets above.
