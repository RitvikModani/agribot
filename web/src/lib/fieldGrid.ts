/**
 * Field-map maths on decoded .agbm files: cell names, the smooth heat surface, a person's pin resolution, and the
 * per-crop trends. Everything here reads one season at a time; crops are never mixed.
 */
import type { AgbmCell, AgbmMap, AgbmPin, UnsureReason } from './agbm'

/** 0-based (row, col) -> "A1", "B3", "AA1": the same as api/app/fieldmap/grid.py cell_code. */
export function cellCode(row: number, col: number): string {
  let letters = ''
  let n = row + 1
  while (n > 0) {
    const rem = (n - 1) % 26
    letters = String.fromCharCode(65 + rem) + letters
    n = Math.floor((n - 1) / 26)
  }
  return `${letters}${col + 1}`
}

const DISPLAY: Record<string, string> = {
  'Spider_mites Two-spotted_spider_mite': 'Spider mites (two-spotted)',
  'Cercospora_leaf_spot Gray_leaf_spot': 'Cercospora (gray) leaf spot',
  'Haunglongbing_(Citrus_greening)': 'Huanglongbing (citrus greening)',
}

/** "Tomato___Tomato_Yellow_Leaf_Curl_Virus" -> "Yellow leaf curl virus" (api/app/fieldmap/plantvillage.py display). */
export function diseaseName(label: string): string {
  const [crop, part = ''] = label.split('___')
  if (DISPLAY[part]) return DISPLAY[part]
  let words = part.replaceAll('_', ' ').trim()
  const first = crop.split('_')[0].split(',')[0]
  if (words.toLowerCase().startsWith(`${first.toLowerCase()} `)) words = words.slice(first.length + 1)
  return words.slice(0, 1).toUpperCase() + words.slice(1).toLowerCase()
}

/** Mirrors api/app/fieldmap/plantvillage.py _CROP_DISPLAY. */
const CROP_NAME: Record<string, string> = {
  'Pepper,_bell': 'Bell pepper', 'Corn_(maize)': 'Maize (corn)', 'Cherry_(including_sour)': 'Cherry',
  Rice: 'Rice (paddy)', Pigeon_pea: 'Pigeon pea (red gram)', Black_gram: 'Black gram', Snake_gourd: 'Snake gourd',
  Cabbage_cauliflower: 'Cabbage or cauliflower',
}

export function cropName(crop: string): string {
  return CROP_NAME[crop] ?? crop
}

export const REASON_TEXT: Record<UnsureReason, string> = {
  low_confidence: 'The model wasn’t confident',
  close_call: 'Two answers were too close to call',
  wrong_crop: 'Looks like a different crop',
  blurry: 'Photos too blurry',
  dark: 'Too dark to see',
  too_few_frames: 'Too few clear photos',
  split_votes: 'Photos disagreed',
  crop_not_validated: 'Needs a person: AgriBot isn’t proven on this crop',
  unknown: 'Needs a look',
}

// ---------------------------------------------------------------- heat

/**
 * Healthy green, early/mild yellow-orange, diseased red. Lightness falls at every step, so the ramp reads for
 * colour-blind eyes too (checked with the dataviz validator: worst deutan ΔE 10.7, normal-vision 17.4).
 */
export const HEAT_STOPS = [
  { at: 0, hex: '#a8d982', rgb: [168, 217, 130] as [number, number, number], label: 'Healthy' },
  { at: 0.5, hex: '#e0952f', rgb: [224, 149, 47] as [number, number, number], label: 'Early / mild' },
  { at: 1, hex: '#9e2a2b', rgb: [158, 42, 43] as [number, number, number], label: 'Diseased' },
] as const

/** Share of a cell's decided frames that found disease; a person's verdict when resolved; null when there's nothing to say. */
export function heatValue(c: AgbmCell): number | null {
  if (c.status === 'unscanned') return null
  if (c.resolved) return c.status === 'diseased' ? 1 : 0
  if (c.status === 'unsure') return null // the pin says it; a colour would claim an answer nobody has
  const decided = c.healthy + c.diseased
  return decided ? c.diseased / decided : null
}

export interface HeatGrid {
  rows: number
  cols: number
  cellM: number
  values: (number | null)[]
  scanned: boolean[]
}

/** The cells' heat values; a scanned cell with no value borrows its neighbours' mean, so the surface has no holes. */
export function heatGrid(m: AgbmMap): HeatGrid {
  const raw = m.cells.map(heatValue)
  const scanned = m.cells.map((c) => c.status !== 'unscanned')
  const values = raw.map((v, i) => {
    if (v !== null || !scanned[i]) return v
    const r = Math.floor(i / m.cols)
    const c = i % m.cols
    let sum = 0
    let n = 0
    for (let dr = -1; dr <= 1; dr++) {
      for (let dc = -1; dc <= 1; dc++) {
        const rr = r + dr
        const cc = c + dc
        if ((dr || dc) && rr >= 0 && rr < m.rows && cc >= 0 && cc < m.cols) {
          const nv = raw[rr * m.cols + cc]
          if (nv !== null) {
            sum += nv
            n++
          }
        }
      }
    }
    return n ? sum / n : null
  })
  return { rows: m.rows, cols: m.cols, cellM: m.cellM, values, scanned }
}

const clamp = (v: number, lo: number, hi: number) => Math.min(hi, Math.max(lo, v))

/** Bilinear between cell centres (x along the rows, y across, in metres), weighting only cells that have a value. */
export function sampleHeat(g: HeatGrid, x: number, y: number): { value: number | null; scanned: boolean } {
  const fc = x / g.cellM - 0.5
  const fr = y / g.cellM - 0.5
  const c0 = Math.floor(fc)
  const r0 = Math.floor(fr)
  const tx = fc - c0
  const ty = fr - r0
  let sum = 0
  let w = 0
  const add = (r: number, c: number, wt: number) => {
    if (wt <= 0) return
    const v = g.values[clamp(r, 0, g.rows - 1) * g.cols + clamp(c, 0, g.cols - 1)]
    if (v === null) return
    sum += v * wt
    w += wt
  }
  add(r0, c0, (1 - tx) * (1 - ty))
  add(r0, c0 + 1, tx * (1 - ty))
  add(r0 + 1, c0, (1 - tx) * ty)
  add(r0 + 1, c0 + 1, tx * ty)
  const row = clamp(Math.floor(y / g.cellM), 0, g.rows - 1)
  const col = clamp(Math.floor(x / g.cellM), 0, g.cols - 1)
  return { value: w > 0 ? sum / w : null, scanned: g.scanned[row * g.cols + col] }
}

// sRGB <-> OKLab, so the ramp blends evenly instead of going muddy between stops.
const toLin = (c: number) => {
  const s = c / 255
  return s <= 0.04045 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4
}
const fromLin = (l: number) => 255 * (l <= 0.0031308 ? 12.92 * l : 1.055 * l ** (1 / 2.4) - 0.055)
function oklab([r8, g8, b8]: readonly number[]): [number, number, number] {
  const [r, g, b] = [toLin(r8), toLin(g8), toLin(b8)]
  const l = Math.cbrt(0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b)
  const m = Math.cbrt(0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b)
  const s = Math.cbrt(0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b)
  return [
    0.2104542553 * l + 0.793617785 * m - 0.0040720468 * s,
    1.9779984951 * l - 2.428592205 * m + 0.4505937099 * s,
    0.0259040371 * l + 0.7827717662 * m - 0.808675766 * s,
  ]
}
function srgb([L, a, b]: readonly number[]): [number, number, number] {
  const l = (L + 0.3963377774 * a + 0.2158037573 * b) ** 3
  const m = (L - 0.1055613458 * a - 0.0638541728 * b) ** 3
  const s = (L - 0.0894841775 * a - 1.291485548 * b) ** 3
  return [
    4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s,
    -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s,
    -0.0041960863 * l - 0.7034186147 * m + 1.707614701 * s,
  ].map((v) => Math.round(clamp(fromLin(v), 0, 255))) as [number, number, number]
}
const STOP_LAB = HEAT_STOPS.map((s) => oklab(s.rgb))

/** The heat colour of a value in [0, 1]. */
export function heatColor(v: number): [number, number, number] {
  const x = clamp(Number.isFinite(v) ? v : 0, 0, 1)
  const hit = HEAT_STOPS.find((s) => s.at === x)
  if (hit) return [...hit.rgb]
  const i = x < HEAT_STOPS[1].at ? 0 : 1
  const t = (x - HEAT_STOPS[i].at) / (HEAT_STOPS[i + 1].at - HEAT_STOPS[i].at)
  const a = STOP_LAB[i]
  const b = STOP_LAB[i + 1]
  return srgb([a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t])
}

/** 256 heat colours, RGB, for painting a canvas fast. */
export function heatLut(): Uint8ClampedArray {
  const lut = new Uint8ClampedArray(256 * 3)
  for (let i = 0; i < 256; i++) lut.set(heatColor(i / 255), i * 3)
  return lut
}

// ---------------------------------------------------------------- a person's verdict

export interface PinVerdict {
  row: number
  col: number
  status: 'healthy' | 'diseased'
  /** The PlantVillage disease, when diseased. */
  label: string | null
  at: number
}

/** A person's verdict wins over the model's, on the cell, its pin and this scan's trend point (aggregate.py apply_resolutions). */
export function applyResolution(m: AgbmMap, v: PinVerdict): AgbmMap {
  if (v.status === 'diseased' && (!v.label || !m.diseases.includes(v.label))) {
    throw new Error(`Name one of the ${cropName(m.crop).toLowerCase()} diseases.`)
  }
  if (!m.pins.some((p) => p.row === v.row && p.col === v.col)) throw new Error('There is no unsure pin in that cell.')
  const label = v.status === 'diseased' ? v.label : null
  const cells = m.cells.map((c) =>
    c.row === v.row && c.col === v.col ? { ...c, status: v.status, dominant: label, reason: null, resolved: true } : c,
  )
  const pins: AgbmPin[] = m.pins.map((p) =>
    p.row === v.row && p.col === v.col ? { ...p, resolution: v.status, resolvedLabel: label, resolvedAt: v.at } : p,
  )
  let at = m.trend.findIndex((t) => t.startedAt === m.sessionStartedAt)
  if (at < 0) at = m.trend.length - 1
  const sick = cells.filter((c) => c.status === 'diseased')
  const trend = m.trend.map((t, i) =>
    i === at
      ? {
          startedAt: t.startedAt,
          scanned: cells.filter((c) => c.status !== 'unscanned').length,
          diseased: sick.length,
          affected: m.diseases.map((d) => sick.filter((c) => c.dominant === d).length),
        }
      : t,
  )
  return { ...m, cells, pins, trend }
}

// ---------------------------------------------------------------- trends (one crop, one season)

export interface TrendRow {
  at: number
  scanned: number
  diseased: number
  /** Diseased share of the scanned grids. */
  pct: number
  /** Per disease: share of the scanned grids it affects. */
  byDisease: number[]
  /** Per disease: share of the diseased grids. */
  share: number[]
}

export function trendRows(m: AgbmMap): TrendRow[] {
  return m.trend.map((t) => ({
    at: t.startedAt,
    scanned: t.scanned,
    diseased: t.diseased,
    pct: t.scanned ? t.diseased / t.scanned : 0,
    byDisease: t.affected.map((a) => (t.scanned ? a / t.scanned : 0)),
    share: t.affected.map((a) => (t.diseased ? a / t.diseased : 0)),
  }))
}

/** The diseases that ever showed up this season, biggest first: four to chart by name, the rest as Other. */
export function topDiseases(m: AgbmMap, n = 4): { top: number[]; other: number[] } {
  const seen = m.diseases
    .map((label, i) => ({ i, label, peak: Math.max(0, ...m.trend.map((t) => t.affected[i])), last: m.trend.at(-1)?.affected[i] ?? 0 }))
    .filter((d) => d.peak > 0)
    .sort((a, b) => b.peak - a.peak || b.last - a.last || a.label.localeCompare(b.label))
    .map((d) => d.i)
  return { top: seen.slice(0, n), other: seen.slice(n) }
}

export interface SpreadLine {
  index: number
  label: string
  from: number
  to: number
  deltaCells: number
  /** Change in the share of scanned grids, percentage points. */
  deltaPts: number
  ptsPerWeek: number | null
}

/** How fast each disease moved between the last two scans. */
export function spread(m: AgbmMap): { days: number; overall: Omit<SpreadLine, 'index' | 'label'>; diseases: SpreadLine[] } | null {
  if (m.trend.length < 2) return null
  const prev = m.trend[m.trend.length - 2]
  const last = m.trend[m.trend.length - 1]
  const days = (last.startedAt - prev.startedAt) / 86_400
  const line = (from: number, to: number) => {
    const deltaPts = 100 * ((last.scanned ? to / last.scanned : 0) - (prev.scanned ? from / prev.scanned : 0))
    return { from, to, deltaCells: to - from, deltaPts, ptsPerWeek: days > 0 ? (deltaPts * 7) / days : null }
  }
  const diseases = m.diseases
    .map((label, index) => ({ index, label, ...line(prev.affected[index], last.affected[index]) }))
    .filter((d) => d.from > 0 || d.to > 0)
    .sort((a, b) => b.deltaCells - a.deltaCells || b.to - a.to)
  return { days, overall: line(prev.diseased, last.diseased), diseases }
}

const oneSeason = (maps: AgbmMap[]) => {
  if (new Set(maps.map((m) => m.seasonId)).size > 1) throw new Error('Trends read one season at a time: crops are never mixed.')
  const sorted = [...maps].sort((a, b) => a.sessionIndex - b.sessionIndex)
  const last = sorted.at(-1)
  // A field resized mid-season: only scans on the current grid line up cell for cell.
  return last ? sorted.filter((m) => m.rows === last.rows && m.cols === last.cols) : []
}

export interface CellScan {
  at: number
  seq: number
  status: AgbmCell['status']
  dominant: string | null
  resolved: boolean
}

/** One cell through the season's scans, oldest first. */
export function cellHistory(maps: AgbmMap[], row: number, col: number): CellScan[] {
  return oneSeason(maps).map((m) => {
    const c = row < m.rows && col < m.cols ? m.cells[row * m.cols + col] : undefined
    return { at: m.sessionStartedAt, seq: m.sessionIndex, status: c?.status ?? 'unscanned', dominant: c?.dominant ?? null, resolved: c?.resolved ?? false }
  })
}

export interface Hotspot {
  row: number
  col: number
  code: string
  diseasedScans: number
  scans: number
  dominant: string | null
  latest: AgbmCell['status']
}

/** The grids that came back diseased the most often this season. */
export function hotspots(maps: AgbmMap[], n = 6): Hotspot[] {
  const season = oneSeason(maps)
  const last = season.at(-1)
  if (!last) return []
  const out: Hotspot[] = last.cells.map((c) => {
    const counts = new Map<string, number>()
    let diseasedScans = 0
    let scans = 0
    for (const m of season) {
      const s = m.cells[c.row * m.cols + c.col]
      if (s.status !== 'unscanned') scans++
      if (s.status === 'diseased') {
        diseasedScans++
        if (s.dominant) counts.set(s.dominant, (counts.get(s.dominant) ?? 0) + 1)
      }
    }
    const dominant = [...counts].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]))[0]?.[0] ?? null
    return { row: c.row, col: c.col, code: cellCode(c.row, c.col), diseasedScans, scans, dominant, latest: c.status }
  })
  return out
    .filter((h) => h.diseasedScans > 0)
    .sort((a, b) => b.diseasedScans - a.diseasedScans || Number(b.latest === 'diseased') - Number(a.latest === 'diseased') || a.row - b.row || a.col - b.col)
    .slice(0, n)
}

/** Two seasons of the same crop, scan by scan: the diseased share of the scanned grids. */
export function compareSeasons(mine: AgbmMap, other: AgbmMap): { scan: number; mine: number | null; other: number | null }[] {
  if (mine.crop !== other.crop) throw new Error(`Seasons compare only with the same crop (${mine.crop} vs ${other.crop}).`)
  const a = trendRows(mine)
  const b = trendRows(other)
  return Array.from({ length: Math.max(a.length, b.length) }, (_, i) => ({ scan: i + 1, mine: a[i]?.pct ?? null, other: b[i]?.pct ?? null }))
}

// ---------------------------------------------------------------- map furniture

/** A round scale-bar length, about a quarter of the field's length. */
export function scaleBarM(lengthM: number): number {
  const steps = [0.1, 0.2, 0.5, 1, 2, 5, 10, 20, 50, 100, 200, 500]
  return [...steps].reverse().find((s) => s <= lengthM / 4) ?? steps[0]
}

/** Where north points on a map drawn with the rows left to right: degrees clockwise from straight up. */
export function northAngle(rotationDeg: number): number {
  return (((90 - rotationDeg) % 360) + 360) % 360
}

const EARTH_RADIUS_M = 6_371_008.8

/** Field metres -> lat/lng, local flat-earth like grid.py to_latlng; null when the field has no anchor. */
export function toLatLng(m: Pick<AgbmMap, 'originLat' | 'originLng' | 'rotationDeg'>, x: number, y: number): [number, number] | null {
  if (m.originLat === null || m.originLng === null) return null
  const b = (m.rotationDeg * Math.PI) / 180
  const east = x * Math.sin(b) + y * Math.cos(b)
  const north = x * Math.cos(b) - y * Math.sin(b)
  const lat = m.originLat + ((north / EARTH_RADIUS_M) * 180) / Math.PI
  const lng = m.originLng + ((east / (EARTH_RADIUS_M * Math.cos((m.originLat * Math.PI) / 180))) * 180) / Math.PI
  return [lat, lng]
}

/** A pin's place: GPS when the field has an anchor, field metres otherwise. */
export function placeOf(p: { lat: number | null; lng: number | null; x: number; y: number }): string {
  if (p.lat !== null && p.lng !== null) {
    return `${Math.abs(p.lat).toFixed(5)}° ${p.lat >= 0 ? 'N' : 'S'}, ${Math.abs(p.lng).toFixed(5)}° ${p.lng >= 0 ? 'E' : 'W'}`
  }
  return `${p.x.toFixed(1)} m along, ${p.y.toFixed(1)} m across`
}
