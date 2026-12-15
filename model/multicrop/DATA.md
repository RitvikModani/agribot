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

- **Red gram (pigeon pea):** the only open set (below) is leaves on a sheet, so the model knows the crop but can never prove it is safe in a field. Its disease names stay off.
- **Cotton labels are coarse:** the data only says diseased or healthy. Pink bollworm lives inside the boll and doesn't show on leaves, so the rover can't see it. Don't claim it.
- **Chilli has only 532 field photos.** It is the crop that matters most in Warangal and Khammam, and it has the least data.
  - Next step: collect 300 to 500 chilli phone photos labelled by a KVK scientist.
  - Split them by what the farmer would do: thrips curl (leaves curl upward), mite curl ("murda", curls downward), virus, anthracnose.
- **PlantVillage accuracy is not field accuracy.** Lab leaves on a table score in the 90s, while real field photos score far lower. Every number in EVAL.md says which kind of photo it was measured on.

## All-India crops (v4, Dec 2026)

`india_sets.py` lists 29 more open sets for 17 more crops; `build_india.py` adds them to the same cache and manifest
(61,828 photos after the copy rules). Every set was found on GitHub: Kaggle, Mendeley, Hugging Face and Zenodo were
out of reach from where the model was trained, so some well-known sets are missing (PlantVillage-style sets for okra,
onion and chickpea exist there, and should be added when someone can download them).

**Kind** decides what a set can prove. Field and web photos are scored for a crop's safety bar; lab photos (picked
leaves on a sheet) only teach. A crop whose test photos are all lab photos never gets disease names.

| Crop | Set (GitHub owner/repo) | Kind | Licence | What is wrong with it |
|---|---|---|---|---|
| Rice | ai-agriculture-circuits-and-systems/paddy_disease_classification (Paddy Doctor, Tamil Nadu) | field | CC BY 4.0 | Clean. 10 classes, phone photos from real paddies |
| Wheat | aman-kumar29/Wheat-Disease-Detection-Dataset | web | none (research only) | Scraped; the same photo appears in several splits (hash grouping keeps copies together) |
| Sugarcane | Rhea0427/Crop-Defect-Detection-V1 (Maharashtra field set) | field | none (research only) | |
| Sugarcane | Shabinaja/sugarcane-disease-true-dataset (smut and ring spot only) | field | none (research only) | Only two classes kept |
| Soybean | Ishu2224/Soybean-AI-Research-Project | field | none (research only) | |
| Mango | DeepshikhaKeshri/MangoLeaf_Disease_Detection_CNN (MangoLeafBD) | lab | none (research only) | Burst shots of the same leaf (grouped by picture hash) |
| Mango | poorvan26/Leaf-Disease-Dataset (Maharashtra) | field | none (research only) | Test only: too small to train on |
| Banana | srinivas028/banana-leaf-disease-; AIBananaVision/Banana-Vision-Resnet152 (Tanzania); adityamathur456/banana-disease-classificator | field | none / Apache 2.0 / none | The first set's validation folder is augmented copies: only its Training originals are used |
| Citrus | ai-agriculture-circuits-and-systems/orange_leaf_disease_classification and citrus_leaves (Sargodha) | lab | CC BY 4.0 | Melanose dropped (13 photos) |
| Guava | MHR12/BU_Guava_Leaf-BUGL2018 | lab | none (research only) | |
| Papaya | ai-agriculture-circuits-and-systems/papaya_leaf_disease_classification | field | CC BY 4.0 | 224 photos filed under two diseases: dropped |
| Brinjal | freelancerreduan/Brinjal-Dataset-; KanishkaDhodduraj/Brinjal-Disease-Scanner | field | none (research only) | The second set's test folder copies its train folder, so it is not used |
| Cabbage, cauliflower | Jayaninadeera99/... (Sri Lanka, originals only); Samitha-Chowdari/AI-Based-CauliflowerDiseaseDetectionSystem | web | none (research only) | One crop for both (same species, same diseases) |
| Cucumber | JohnnyKoshev/cucumber-disease-classification | field | MIT | |
| Cucumber | RaghuNova/cucumber_disease | lab | Apache 2.0 (README) | Augmented: train only |
| Snake gourd | Reyad02/snake-gourd-leaf-disease-prediction | field | none (research only) | |
| Black gram | ai-agriculture-circuits-and-systems/blackgram_plant_leaf_disease_classification (India) | field | CC BY 4.0 | |
| Bean | ai-agriculture-circuits-and-systems/bean_disease_uganda | field | CC BY 4.0 | Uganda, not India |
| Pigeon pea | Santoshparagond81/Pigeon-pea-leaf-detection | lab | none (research only) | Augmented copies (grouped) |
| Tea | ai-agriculture-circuits-and-systems/tea_leaf_disease_classification; XaingHui/Tea-Leaf-Disease | lab | CC BY 4.0 / none | |
| Tea | Balasubramaniam077/Tea_Leaf_Disease_Dataset (Nilgiris) | field | none (research only) | Healthy only |
| Cassava | ai-agriculture-circuits-and-systems/cassava (Uganda) | field | CC BY 4.0 | Uganda, not India |
| Potato | 231230059/potato-disease-leaf-datasetpld | lab | none (research only) | |

**Copy rules (build_india.py):** a photo filed under two different labels is dropped; an exact copy under one label is
kept once; copies that are turned, flipped, resized or re-exported (same picture hash in any of the 8 orientations, same
file, or the same Roboflow export stem) always land in the same split, so the test set never holds a copy of a training
photo. Train is capped at 800 photos per set and label.

**No data, so not in the model:** coconut (no healthy photos), pomegranate (fruit only), okra, onion, chickpea, green
gram, pearl millet, sorghum, bitter gourd, bottle gourd. Maize keeps PlantVillage and PlantDoc only: the one new maize set
had labels I couldn't check.

**Every test photo comes from the same collection as the training photos** (same farms, cameras and season). Passing
the bar on them is necessary, not enough: the rover's own photos, checked by a KVK officer, are the real test
(docs/SAFETY.md section 5). Sets marked "research only" publish no licence: ask the authors before any commercial use.

## Round 5: field photos for the ten crops that fail the bar (Dec 2026)

Searched: Mendeley, Hugging Face, Kaggle, GitHub, DataCite, papers with released data, and ICAR, KVK, agricultural
university and government portals. Every page below was opened. "Downloaded" means the photos were opened and looked at,
which is how several sets called "field" turned out to be picked leaves on paper. No photo is in this repo.

**Mendeley shows its pages but blocks automated downloads with a bot check, which was not bypassed. A person can click
Download.** Zenodo refused every request, so nothing from it is listed.

### Downloaded and looked at

| Crop | Set | Photos | What it really is | Licence |
|---|---|---|---|---|
| Tomato | [plantcity](https://huggingface.co/datasets/Project-AgML/plantcity_leaf_disease_classification) (Khyber Pakhtunkhwa, Pakistan) | 3,369 tomato, 465 maize | Field, very good. Fusarium folder dropped: picked leaves on cloth | CC BY 4.0 |
| Tomato | [SLIF](https://www.kaggle.com/datasets/romiyalgeorge/slif-tomato-dataset) (Sri Lanka) | 890 originals | Field; many whole plants | CC BY 4.0 |
| Tomato | [Tomato-Village](https://huggingface.co/datasets/InriaXagriscienceFM/tomato_village_kaggle_detection) (Rajasthan) | 4,525 | **Lab**, not used: picked leaves on paper, with turned copies | CC BY 4.0 on this copy; the original names none |
| Tomato | [Real Image Tomato](https://www.kaggle.com/datasets/vidyawaykule/real-image-tomato-leaf-disease-dataset) | 4,061 files | Not used: every file is an altered copy, part on paper | CC BY 4.0 |
| Potato | [Java](https://huggingface.co/datasets/Project-AgML/potato_leaf_disease_classification) (Indonesia) | 3,076 | Field; labels name the cause (fungi, virus), not the disease | CC BY 4.0 |
| Potato | [CIP late blight](https://huggingface.co/datasets/InriaXagriscienceFM/photos_of_potato_leaves_with_phytophthor_classification) (Peru, Africa) | 560 | Field, good | CC BY 4.0 |
| Potato | [Peru RGB](https://huggingface.co/datasets/InriaXagriscienceFM/field_rgb_of_potato_leaves_classification) | 484 | Field; healthy and sick leaves are framed differently | CC BY 4.0 |
| Maize | [MahindiNet](https://huggingface.co/datasets/InriaXagriscienceFM/maize_corn_mahindinet_maize_leaf_pest_and_disease_d_classifi) | 1,429 | Field; only fall armyworm and healthy | CC0 |
| Mango | [MangoLeafDS2025](https://www.kaggle.com/datasets/pankajsthakre/mangoleafds2025) (Maharashtra) | 6,640 (1,080 fetched) | **Lab:** picked leaves on white cloth | CC BY-SA 4.0 |
| Mango | [kruthishetty](https://www.kaggle.com/datasets/kruthishetty/mango-plant-leaves-diseases) | 1,280 | Half field, half paper. Test only | Unknown |
| Tea | [Bangladesh field](https://huggingface.co/datasets/Project-AgML/tea_leaf_disease_classification_bangladesh_2) | 2,500 | Field, good | CC BY 4.0 |
| Tea | [China field](https://huggingface.co/datasets/Project-AgML/tea_leaf_disease_pest_detection) | 2,715 originals in 9,591 files | Field, good. Few healthy leaves (136) | CC BY 4.0 |
| Tea | [teaLeafBD](https://huggingface.co/datasets/Project-AgML/teaLeafBD_disease_classification) | 5,278 | **Lab:** leaves on paper | CC BY 4.0 |
| Tea | [Nilgiris](https://github.com/Balasubramaniam077/Tea_Leaf_Disease_Dataset) (Tamil Nadu) | 528 originals | Field, but the disease isn't named. v4 trained on most of the healthy ones | None |
| Okra | [Bangladesh](https://huggingface.co/datasets/InriaXagriscienceFM/diverse_field_of_okra_plan_classification) | 4,267 | Field, good | CC BY 4.0 |
| Okra | [OkraDiseaseNet](https://huggingface.co/datasets/Project-AgML/OkraDiseaseNet_disease_classification) (Tamil Nadu) | 1,495 | Field; many bursts, and some "diseased" leaves look healthy | CC BY 4.0 |
| Okra | [Yellow vein mosaic](https://www.kaggle.com/datasets/manojgadde/yellow-vein-mosaic-disease) | 1,949 | Field, good. Test only | "Original authors" |
| Onion | [COLD](https://huggingface.co/datasets/Project-AgML/COLD_onion_leaf_disease_classification) | 815 | Field; only 18 purple blotch | CC BY 4.0 |
| Onion | [onion-diseases](https://www.kaggle.com/datasets/tejasbargujepatil/onion-diseases) | 13,229 files | Hundreds of its files are COLD again, others are turned web pictures. 1,434 new ones used as a test | ODbL |
| Several | [DigiGreen](https://huggingface.co/datasets/DigiGreen/Crop_Disease_Images) (mostly India) | 989 | Farmers' own photos with an expert's diagnosis, mostly whole plants. Test only | CC BY 4.0 |

### Worth a click by a person (Mendeley, CC BY 4.0, not downloaded)

| Crop | Set | Photos, as the page says |
|---|---|---|
| **Chilli** (the pilot crop) | [Krishna river basin, Andhra Pradesh and Karnataka](https://data.mendeley.com/datasets/ymt8k9bjkn) | 1,856 field originals, six classes |
| Chilli, groundnut, banana, cauliflower | [Multi-crop, three Tamil Nadu districts](https://data.mendeley.com/datasets/6243z8r6t6) | over 23,000, field, boxes |
| **Red gram** | [Karnataka](https://data.mendeley.com/datasets/bd553pdtny) | about 1,000 at 256 px: Cercospora, sterility mosaic, webber, healthy |
| Potato | [Uttar Pradesh](https://data.mendeley.com/datasets/3j4nfkvp2n); [West Bengal](https://data.mendeley.com/datasets/mwbwbdzz7z) | 15,519; 12,000 |
| Tomato, chilli, papaya | [TriCrop-Field, Rajasthan](https://data.mendeley.com/datasets/m4m6j2tjfj) | not stated here; check the page |
| Tomato | [Pakistan field](https://data.mendeley.com/datasets/3mbnb82mxd) | 7,200 |
| Mango | [Chittagong](https://data.mendeley.com/datasets/94srbmydkw) | 7,609 |
| Maize | [zkgh9tddf6](https://data.mendeley.com/datasets/zkgh9tddf6); [sb4wwjs8bz](https://data.mendeley.com/datasets/sb4wwjs8bz) | Kandahar; about 5,763 |
| Green gram | [hgshn2zg3t](https://data.mendeley.com/datasets/hgshn2zg3t) | 135, mostly on white |

### Nothing usable

- **Red gram, chickpea, green gram:** no field set with an open licence that a script can download. Kaggle's
  [red gram](https://www.kaggle.com/datasets/tanishgupta112/red-gram-symptom-new) is 291 photos of one pest, its
  [chickpea wilt](https://www.kaggle.com/datasets/tejus0017/chickpeas-diseases) is 48 photos, and a "green gram" set there holds no green gram.
  The [Dharwad mungbean paper](https://doi.org/10.3389/frai.2026.1848787) (5,617 photos) gives its data only on request.
- **ICAR, KVKs, TNAU, PJTSAU, ANGRAU:** no downloadable leaf photo set found. The government's
  [national pest surveillance photos](https://aikosh.indiaai.gov.in/home/datasets/details/npss_pest_surveillance.html)
  are listed on AIKosh as "Visibility: Restricted" with licence "NA". Worth a letter from a school or a KVK.

`field_sets.py` says which folder of each set means what; `unseen_eval.py` is the test. Results: docs/SAFETY.md, round 5.

## Credits

- PlantVillage: Hughes & Salathé 2015; Mohanty, Hughes & Salathé 2016.
- PlantDoc: Singh et al. 2020.
- The authors of the chilli, cotton and groundnut sets above, of every all-India set in the table, and of the round 5
  sets. DigiGreen photos: Digital Green, Crop_Disease_Images, CC BY 4.0.
