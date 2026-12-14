import { adviceFor, KVK_LINE } from './advice'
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

// What to do, without any chemical (src/lib/advice.ts). The KVK line is shown under it as REMEDY_FOOTER.
export const REMEDY: Record<LabelKey, string> = withFallback(
  Object.fromEntries(LABELS.map((k) => [k, remedyText(k)])) as Record<LabelKey, string>,
  remedyText,
)

function remedyText(label: string): string {
  return adviceFor(label).steps.filter((s) => s !== KVK_LINE.en).join(' ')
}

export const REMEDY_FOOTER = KVK_LINE.en
export const REMEDY_FOOTER_TE = KVK_LINE.te

export function isLabel(value: string): value is LabelKey {
  return (LABELS as readonly string[]).includes(value)
}
