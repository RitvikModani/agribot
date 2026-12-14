import { cropName, diseaseName } from './fieldGrid'

// Model output keys, in index order. Must match model/labels.json.
// The multicrop model (model/multicrop) also returns full labels for other crops ("Chilli___Powdery_mildew");
// the tables below answer those through withFallback, so a non-tomato capture never shows "undefined".
export const LABELS = [
  'bacterial_spot',
  'early_blight',
  'healthy',
  'late_blight',
  'leaf_mold',
  'mosaic_virus',
  'septoria_leaf_spot',
  'spider_mites',
  'target_spot',
  'yellow_leaf_curl_virus',
] as const

export type LabelKey = (typeof LABELS)[number]

/** A tomato table that also answers any other crop's full label, with `fallback`. */
function withFallback<T>(table: Record<LabelKey, T>, fallback: (label: string) => T): Record<LabelKey, T> {
  return new Proxy(table, {
    get: (target, key) => (typeof key === 'string' && !(key in target) ? fallback(key) : Reflect.get(target, key)),
  })
}

/** "Chilli___Powdery_mildew" -> "Chilli: Powdery mildew". */
/** Tomato stores 'healthy'; every other crop stores 'Crop___healthy'. */
export function isHealthy(label: string): boolean {
  return label === 'healthy' || label.endsWith('___healthy')
}

export function otherCropName(label: string): string {
  const [crop] = label.split('___')
  return label.includes('___') ? `${cropName(crop)}: ${diseaseName(label)}` : label
}

export const LABEL_NAME: Record<LabelKey, string> = withFallback({
  bacterial_spot: 'Bacterial Spot',
  early_blight: 'Early Blight',
  healthy: 'Healthy',
  late_blight: 'Late Blight',
  leaf_mold: 'Leaf Mold',
  mosaic_virus: 'Mosaic Virus',
  septoria_leaf_spot: 'Septoria Leaf Spot',
  spider_mites: 'Spider Mites',
  target_spot: 'Target Spot',
  yellow_leaf_curl_virus: 'Yellow Leaf Curl Virus',
}, otherCropName)

// Carried over from v1's REMEDY_MAP (tomato).
export const REMEDY: Record<LabelKey, string> = withFallback({
  bacterial_spot: 'Apply copper-based bactericides. Remove infected leaves. Avoid overhead watering. Rotate crops.',
  early_blight: 'Apply fungicides containing chlorothalonil or mancozeb. Remove lower infected leaves. Mulch soil to prevent splash.',
  healthy: 'No treatment needed. Keep up regular care and monitoring.',
  late_blight: 'Apply fungicides with chlorothalonil, mancozeb, or copper. Remove infected plants immediately. Improve air circulation.',
  leaf_mold: 'Improve air circulation and reduce humidity. Apply fungicides if severe. Remove infected leaves.',
  mosaic_virus: 'No cure. Remove and destroy infected plants. Control aphids, use resistant varieties, sanitise tools.',
  septoria_leaf_spot: 'Apply fungicides containing chlorothalonil or copper. Remove infected leaves. Mulch to prevent soil splash.',
  spider_mites: 'Spray insecticidal soap or neem oil. Increase humidity. Use miticides if the infestation is severe.',
  target_spot: 'Apply fungicides containing chlorothalonil or mancozeb. Improve air circulation. Remove infected debris.',
  yellow_leaf_curl_virus: 'No cure. Remove infected plants. Control whiteflies. Use resistant varieties.',
}, (label) => (label.endsWith('___healthy')
  ? 'No treatment needed. Keep up regular care and monitoring.'
  : 'Ask Gemini on this photo for treatment, and check with your KVK or agriculture officer before spraying.'))

export const REMEDY_FOOTER =
  'Confirm with a local agricultural extension officer before applying any chemical treatment.'

// Active ingredients behind each remedy. Mirrors api/app/shops.py INGREDIENTS.
export const ACTIVE_INGREDIENTS: Record<LabelKey, string[]> = withFallback({
  bacterial_spot: ['copper oxychloride', 'copper hydroxide'],
  early_blight: ['mancozeb', 'chlorothalonil'],
  healthy: [],
  late_blight: ['mancozeb', 'chlorothalonil', 'copper oxychloride'],
  leaf_mold: ['chlorothalonil', 'copper fungicide'],
  mosaic_virus: ['neem oil', 'insecticidal soap'],
  septoria_leaf_spot: ['chlorothalonil', 'copper oxychloride'],
  spider_mites: ['neem oil', 'insecticidal soap'],
  target_spot: ['chlorothalonil', 'mancozeb'],
  yellow_leaf_curl_virus: ['yellow sticky traps', 'neem oil'],
}, () => [])

/** Plain Google Maps search: always works, no key, the fallback for in-app shop search. */
export function mapsSearchUrl(label: LabelKey, place: string): string {
  const q = new URLSearchParams({ api: '1', query: `${ACTIVE_INGREDIENTS[label][0]} pesticide shop near ${place}` })
  return `https://www.google.com/maps/search/?${q}`
}

export function isLabel(value: string): value is LabelKey {
  return (LABELS as readonly string[]).includes(value)
}
