// What AgriBot tells a farmer to do. Never a chemical, a product or a dose (docs/SAFETY.md): those come from the
// local KVK or agriculture officer, who can see the field and knows what is registered and allowed this year.
// Steps are the non-chemical parts of official packages of practice (TNAU Agritech, NIPHM/DPPQS IPM packages,
// ICAR-IIMR). Where a source gave no non-chemical step, the steps are general field hygiene and cite nothing.

export interface Advice {
  steps: string[]
  /** The official page the steps come from; '' when they are only general field hygiene. */
  sourceUrl: string
}

export const KVK_LINE = {
  en: 'Show this leaf to your KVK or agriculture officer before you use any treatment, or call the free Kisan Call Centre, 1800-180-1551.',
  te: 'ఏ మందు వాడే ముందైనా ఈ ఆకును మీ దగ్గరి కృషి విజ్ఞాన కేంద్రం (KVK) లేదా వ్యవసాయ అధికారికి చూపించండి, లేదా ఉచిత కిసాన్ కాల్ సెంటర్ 1800-180-1551 కు ఫోన్ చేయండి.',
} as const

const HYGIENE = ['Remove badly affected leaves and destroy them away from the field.', 'Keep the field clean of crop debris and weeds.']
const TNAU = 'https://agritech.tnau.ac.in/crop_protection/'

const TABLE: Record<string, Advice> = {
  Chilli___Bacterial_spot: { steps: ['Keep the field clean.', 'Take seed only from disease-free plants.'], sourceUrl: `${TNAU}chilli_diseases_4.html` },
  Chilli___Cercospora_leaf_spot: { steps: HYGIENE, sourceUrl: '' },
  'Chilli___Leaf_curl_(mites_thrips)': {
    steps: [
      'Grow agathi (Sesbania) as an intercrop for shade; it keeps thrips down.',
      'Do not grow chilli and onion together: thrips attack both.',
      'Protect the predatory mite Amblyseius, which eats the pests.',
    ],
    sourceUrl: `${TNAU}crop_prot_crop_insect-veg_chillies_pest%26disease.html`,
  },
  Chilli___Nutrient_deficiency: {
    steps: ['Get the soil tested before adding fertiliser.', 'Find out which nutrient is short before correcting it.'],
    sourceUrl: 'https://niphm.gov.in/IPMPackages/Chilli.pdf',
  },
  Chilli___Powdery_mildew: { steps: HYGIENE, sourceUrl: '' },
  'Corn_(maize)___Cercospora_leaf_spot Gray_leaf_spot': { steps: HYGIENE, sourceUrl: '' },
  'Corn_(maize)___Common_rust_': {
    steps: ['Sow early, in May or June.', 'Clear crop residue, plough it in, and rotate crops.'],
    sourceUrl: 'https://aicrpmaize.icar.gov.in/?p=1172',
  },
  'Corn_(maize)___Northern_Leaf_Blight': {
    steps: ['Rotate with a crop that does not host it, such as a pulse.', 'Destroy crop debris.', 'Grow resistant or tolerant hybrids next season.'],
    sourceUrl: 'https://iimr.icar.gov.in/?p=2134',
  },
  Cotton___Diseased: {
    steps: ['Do not use any treatment until the problem is identified.', 'Remove badly affected leaves and keep the field clean while you wait.'],
    sourceUrl: '',
  },
  Groundnut___Alternaria_leaf_spot: { steps: HYGIENE, sourceUrl: '' },
  'Groundnut___Leaf_spot_(early_and_late)': {
    steps: [
      'Grow pearl millet or sorghum between the groundnut rows (1 row to 3).',
      'Rotate with a cereal next season.',
      'Bury crop residue deep and pull out volunteer groundnut plants.',
    ],
    sourceUrl: `${TNAU}groundnut_diseases/groundnut_d2.html`,
  },
  Groundnut___Rosette: {
    steps: ['Pull out infected plants as soon as you see them.'],
    sourceUrl: 'https://agritech.tnau.ac.in/govt_schemes_services/aas/groundnut_ex1.html',
  },
  Groundnut___Rust: { steps: ['Rotate with sorghum, pearl millet, rice or maize.'], sourceUrl: `${TNAU}groundnut_diseases/groundnut_d3.html` },
  Potato___Early_blight: { steps: HYGIENE, sourceUrl: '' },
  Potato___Late_blight: {
    steps: ['Remove ground creepers, which carry the infection.', 'Grow a late-blight-resistant variety next season (for example Kufri Jyothi).'],
    sourceUrl: 'https://agritech.tnau.ac.in/horticulture/horti_vegetables_potato.html',
  },
  Tomato___Bacterial_spot: { steps: ['Use disease-free seed.', ...HYGIENE.slice(0, 1)], sourceUrl: `${TNAU}tomato_diseases_11.html` },
  Tomato___Early_blight: { steps: ['Remove and destroy crop debris.', 'Rotate crops.'], sourceUrl: `${TNAU}tomato_diseases_2.html` },
  Tomato___Late_blight: { steps: ['Give the field proper drainage.', 'Rotate crops.'], sourceUrl: `${TNAU}tomato_diseases_8.html` },
  Tomato___Leaf_Mold: { steps: HYGIENE, sourceUrl: '' },
  Tomato___Septoria_leaf_spot: { steps: ['Remove and destroy affected plant parts.'], sourceUrl: `${TNAU}tomato_diseases_4.html` },
  'Tomato___Spider_mites Two-spotted_spider_mite': {
    steps: ['Keep the field clean.', 'Pull out badly affected plants.'],
    sourceUrl: 'https://www.niphm.gov.in/IPMPackages/Tomato.pdf',
  },
  Tomato___Target_Spot: { steps: HYGIENE, sourceUrl: '' },
  Tomato___Tomato_Yellow_Leaf_Curl_Virus: {
    steps: [
      'Raise the nursery under insect-proof net to keep whitefly out.',
      'Put up yellow sticky traps, about 10 an acre.',
      'Keep the field clean and pull out affected plants.',
    ],
    sourceUrl: 'https://www.niphm.gov.in/IPMPackages/Tomato.pdf',
  },
  Tomato___Tomato_mosaic_virus: {
    steps: ['Take seed only from healthy plants.', 'Rotate with crops other than tobacco, potato, chilli, capsicum and brinjal.'],
    sourceUrl: 'https://www.niphm.gov.in/IPMPackages/Tomato.pdf',
  },
}

/** Every disease's advice, the KVK line last. */
export const ADVICE: Record<string, Advice> = Object.fromEntries(
  Object.entries(TABLE).map(([k, a]) => [k, { ...a, steps: [...a.steps, KVK_LINE.en] }]),
)

const TOMATO_KEYS: Record<string, string> = {
  bacterial_spot: 'Tomato___Bacterial_spot', early_blight: 'Tomato___Early_blight', healthy: 'Tomato___healthy',
  late_blight: 'Tomato___Late_blight', leaf_mold: 'Tomato___Leaf_Mold', mosaic_virus: 'Tomato___Tomato_mosaic_virus',
  septoria_leaf_spot: 'Tomato___Septoria_leaf_spot', spider_mites: 'Tomato___Spider_mites Two-spotted_spider_mite',
  target_spot: 'Tomato___Target_Spot', yellow_leaf_curl_virus: 'Tomato___Tomato_Yellow_Leaf_Curl_Virus',
}

const HEALTHY: Advice = { steps: ['Nothing to treat. Keep checking the crop every week.'], sourceUrl: '' }
const UNKNOWN: Advice = {
  steps: ['This looks like a plant that is not a crop AgriBot knows. Retake on a leaf of the crop, or show it to someone who can identify it.'],
  sourceUrl: '',
}

export function adviceFor(label: string): Advice {
  const full = TOMATO_KEYS[label] ?? label
  if (full === 'Other___unknown_plant') return UNKNOWN
  if (full.endsWith('___healthy')) return HEALTHY
  return ADVICE[full] ?? { steps: [...HYGIENE, KVK_LINE.en], sourceUrl: '' }
}

// Mirrors api/app/diagnosis.py _CHEMICAL. Wide on purpose: a false match only costs a generic line.
const CHEMICAL = new RegExp(
  String.raw`\b(spray|sprays|spraying|pesticide|fungicide|insecticide|acaricide|miticide|bactericide|nematicide|herbicide|` +
    String.raw`chemical|systemic|ec|wp|wg|sc|sl|ws|dose|dosage|ppm|` +
    String.raw`copper|sulphur|sulfur|bordeaux|neem|streptocycline|streptomycin|tetracycline|` +
    String.raw`mancozeb|metiram|zineb|chlorothalonil|carbendazim|benomyl|captan|captafol|thiophanate|iprodione|` +
    String.raw`azoxystrobin|pyraclostrobin|trifloxystrobin|fluxapyroxad|cyazofamid|metalaxyl|cymoxanil|dimethomorph|` +
    String.raw`propineb|dinocap|tridemorph|fenarimol|` +
    String.raw`imidacloprid|thiamethoxam|acetamiprid|thiacloprid|clothianidin|fipronil|spinosad|emamectin|chlorfenapyr|` +
    String.raw`diafenthiuron|fenazaquin|fenpyroximate|hexythiazox|propargite|spiromesifen|milbemectin|abamectin|dicofol|` +
    String.raw`ethion|phosalone|quinalphos|buprofezin|profenofos|chlorpyrifos|cypermethrin|deltamethrin|lambda|` +
    String.raw`dimethoate|malathion|carbofuran|phorate|monocrotophos|oxydemeton|acephate|` +
    String.raw`\w+(?:conazole|cide|thrin|strobin|carb|fos|phos))\b` +
    String.raw`|\d\s*(?:ml|g|gm|kg|l)\s*(?:\/|per)|\d+(?:\.\d+)?\s*%`,
  'i',
)

export function mentionsChemical(text: string): boolean {
  return CHEMICAL.test(text ?? '')
}

/** Gemini's advice, or the KVK line when it names a chemical (older rows were saved before the server filtered). */
export function safeAdvice(text: string): string {
  return mentionsChemical(text) ? KVK_LINE.en : text
}

/** A plain Google Maps search for the nearest KVK: works with no key, the fallback for in-app search. */
export function kvkSearchUrl(place: string): string {
  const q = new URLSearchParams({ api: '1', query: `Krishi Vigyan Kendra near ${place}` })
  return `https://www.google.com/maps/search/?${q}`
}
