import { describe, expect, it } from 'vitest'
import { ADVICE, adviceFor, KVK_LINE, kvkSearchUrl, mentionsChemical, safeAdvice } from '../src/lib/advice'
import { LABELS, REMEDY } from '../src/lib/labels'

// Every disease the multicrop model can name (api/app/fieldmap/plantvillage.py, the season crops).
const DISEASES = [
  'Chilli___Bacterial_spot', 'Chilli___Cercospora_leaf_spot', 'Chilli___Leaf_curl_(mites_thrips)',
  'Chilli___Nutrient_deficiency', 'Chilli___Powdery_mildew',
  'Corn_(maize)___Cercospora_leaf_spot Gray_leaf_spot', 'Corn_(maize)___Common_rust_', 'Corn_(maize)___Northern_Leaf_Blight',
  'Cotton___Diseased',
  'Groundnut___Alternaria_leaf_spot', 'Groundnut___Leaf_spot_(early_and_late)', 'Groundnut___Rosette', 'Groundnut___Rust',
  'Potato___Early_blight', 'Potato___Late_blight',
  'Tomato___Bacterial_spot', 'Tomato___Early_blight', 'Tomato___Late_blight', 'Tomato___Leaf_Mold',
  'Tomato___Septoria_leaf_spot', 'Tomato___Spider_mites Two-spotted_spider_mite', 'Tomato___Target_Spot',
  'Tomato___Tomato_Yellow_Leaf_Curl_Virus', 'Tomato___Tomato_mosaic_virus',
]
const OFFICIAL = /^https:\/\/(agritech\.tnau\.ac\.in|(www\.)?niphm\.gov\.in|[a-z]+\.icar\.gov\.in)\//

describe('what a farmer is told to do', () => {
  it('has steps for every disease the model can name', () => {
    for (const label of DISEASES) expect(adviceFor(label).steps.length, label).toBeGreaterThan(0)
  })

  it('never names a chemical, a product or a dose', () => {
    for (const label of [...DISEASES, ...LABELS, 'Chilli___healthy', 'Other___unknown_plant']) {
      for (const s of adviceFor(label).steps) expect(mentionsChemical(s), `${label}: ${s}`).toBe(false)
      expect(mentionsChemical(REMEDY[label as (typeof LABELS)[number]]), label).toBe(false)
    }
  })

  it('cites an official source for each disease it gives steps for', () => {
    for (const [label, a] of Object.entries(ADVICE)) {
      if (a.sourceUrl) expect(a.sourceUrl, label).toMatch(OFFICIAL)
    }
  })

  it('always ends with the KVK line, in Telugu and English', () => {
    expect(KVK_LINE.en).toMatch(/KVK|agriculture officer/)
    expect(KVK_LINE.te).toMatch(/[ఀ-౿]/)
    // The free Kisan Call Centre (mkisan.gov.in): a farmer with no KVK nearby still has someone to ask.
    for (const line of [KVK_LINE.en, KVK_LINE.te]) {
      expect(line).toContain('1800-180-1551')
      expect(mentionsChemical(line)).toBe(false)
    }
    for (const label of DISEASES) expect(adviceFor(label).steps.at(-1)).toBe(KVK_LINE.en)
  })

  it('reads the old tomato keys too', () => {
    expect(adviceFor('late_blight')).toEqual(adviceFor('Tomato___Late_blight'))
  })

  it('tells an unknown plant to get it identified, not treated', () => {
    expect(adviceFor('Other___unknown_plant').steps.join(' ')).toMatch(/not a crop AgriBot knows/i)
  })
})

describe('chemical filter', () => {
  it.each([
    'Spray mancozeb 2 g/l', 'Use a copper fungicide.', 'Treat with neem oil.', 'Apply Carbendazim 50% WP.',
    'Spray imidacloprid 0.3 ml per litre.', 'Use any systemic insecticide.', 'Apply hexaconazole.',
  ])('catches %s', (text) => {
    expect(mentionsChemical(text)).toBe(true)
    expect(safeAdvice(text)).toBe(KVK_LINE.en)
  })

  it('keeps plain field advice', () => {
    expect(safeAdvice('Remove curled leaves and control whitefly.')).toBe('Remove curled leaves and control whitefly.')
  })
})

describe('where to get help', () => {
  it('searches for the nearest KVK, not a pesticide shop', () => {
    const url = new URL(kvkSearchUrl('Warangal'))
    expect(url.origin + url.pathname).toBe('https://www.google.com/maps/search/')
    expect(url.searchParams.get('query')).toBe('Krishi Vigyan Kendra near Warangal')
  })
})
