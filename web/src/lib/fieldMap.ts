import type { Capture } from '../data/types'
import { diagnosisOf, headline, worstFinding, type Severity } from './diagnosis'
import { LABEL_NAME } from './labels'

/**
 * The field as a grid. A bed is a row (A, B, C…) and the rover's run along it is cut into numbered stretches
 * (1, 2, 3…), so "B3" is the third stretch of bed B. A capture lands on the map when its bed tag is a cell code:
 * set the tag on Live before the run and every check carries it. Only the diagnosis is used, never the photo.
 */

export interface Cell {
  /** 0 = row A. */
  row: number
  /** 1 = the first stretch. */
  col: number
  code: string
}

export type MapTone = 'healthy' | 'disease' | 'uncertain'

/** One check, reduced to what the map keeps: where, when, which crop, and the verdict. */
export interface Reading {
  at: number // ms since epoch (the binary keeps minutes)
  row: number
  col: number
  crop: string
  tone: MapTone
  severity: Severity | null
  problem: string | null
}

export const MAX_ROWS = 26
export const MAX_COLS = 60

const CELL = /^(?:(?:bed|cell|grid|plot)[\s_:-]*)?([a-z])[\s_:-]?(\d{1,2})$/i

export const rowName = (row: number) => String.fromCharCode(65 + row)
export const cellCode = (row: number, col: number) => `${rowName(row)}${col}`

/** "B3", "b 3", "Bed B3", "cell c-12" → a cell. "bed-3", "row-4", "plant-12" → null (no row letter). */
export function parseCell(tag: string | null | undefined): Cell | null {
  const m = tag?.trim().match(CELL)
  if (!m) return null
  const row = m[1].toUpperCase().charCodeAt(0) - 65
  const col = Number(m[2])
  if (col < 1 || col > MAX_COLS) return null
  return { row, col, code: cellCode(row, col) }
}

/** Gemini names the same thing with different capitals and Latin in brackets from photo to photo. */
function tidyName(name: string): string {
  const s = name.replace(/\(.*?\)/g, '').replace(/\s+/g, ' ').trim()
  return s.charAt(0).toUpperCase() + s.slice(1).toLowerCase()
}

function cropName(name: string): string {
  const s = tidyName(name)
  return !s || /^(unknown|unidentified|unclear)\b/i.test(s) ? 'Unknown crop' : s
}

/** A capture as a map reading, or null: no cell in its tag, Gemini still reading, or no leaf to judge. */
export function readingOf(c: Capture, now = Date.now()): Reading | null {
  const cell = parseCell(c.plantTag)
  if (!cell) return null
  const lead = headline(c, now)
  if (lead.source === 'pending' || lead.tone === 'none') return null
  const d = diagnosisOf(c)
  const worst = d && lead.tone === 'disease' ? worstFinding(d) : null
  return {
    at: Date.parse(c.createdAt),
    row: cell.row,
    col: cell.col,
    // The backup model only knows tomato leaves, so a verdict from it is a tomato verdict.
    crop: d ? cropName(d.common_name) : 'Tomato',
    tone: lead.tone,
    severity: worst?.severity ?? null,
    problem: lead.tone !== 'disease' ? null : worst ? tidyName(worst.problem) : lead.source === 'model' ? tidyName(LABEL_NAME[c.label]) : null,
  }
}

export interface CropSeason {
  name: string
  checks: number
  first: number
  last: number
}

/** Crops get rotated, so each crop keeps its own map and trend. Newest season first. */
export function cropSeasons(readings: Reading[]): CropSeason[] {
  const by = new Map<string, CropSeason>()
  for (const r of readings) {
    const s = by.get(r.crop) ?? { name: r.crop, checks: 0, first: r.at, last: r.at }
    s.checks++
    s.first = Math.min(s.first, r.at)
    s.last = Math.max(s.last, r.at)
    by.set(r.crop, s)
  }
  return [...by.values()].sort((a, b) => b.last - a.last)
}

export interface CellStat {
  row: number
  col: number
  code: string
  /** Every reading of this cell up to the map's date, oldest first. */
  history: Reading[]
  latest: Reading | null
  diseased: number
  /** Share of this cell's checks that found disease (the heat), or null when it was never checked. */
  heat: number | null
  problems: string[]
}

export interface FieldMap {
  crop: string
  rows: number
  cols: number
  /** Row-major: cells[row * cols + (col - 1)]. */
  cells: CellStat[]
  asOf: number
  /** Local days with at least one check of this crop: the patrols the slider steps through. */
  patrols: string[]
  checks: number
  counts: Record<MapTone, number>
  /** Cells whose latest check was unsure: a person has to walk there and look. */
  unsure: CellStat[]
  /** The worst cells by heat (at least one diseased check), hottest first. */
  hotspots: CellStat[]
}

const localDay = (ms: number) => new Date(ms).toLocaleDateString('en-CA')

/** The map of one crop as it stood at `asOf` (end of that moment). The grid size comes from every reading of the crop, so it doesn't jump around. */
export function buildFieldMap(readings: Reading[], crop: string, asOf = Infinity): FieldMap {
  const mine = readings.filter((r) => r.crop === crop).sort((a, b) => a.at - b.at)
  const rows = Math.min(MAX_ROWS, Math.max(1, ...mine.map((r) => r.row + 1)))
  const cols = Math.min(MAX_COLS, Math.max(1, ...mine.map((r) => r.col)))
  const cells: CellStat[] = []
  for (let row = 0; row < rows; row++) {
    for (let col = 1; col <= cols; col++) {
      cells.push({ row, col, code: cellCode(row, col), history: [], latest: null, diseased: 0, heat: null, problems: [] })
    }
  }
  const upTo = mine.filter((r) => r.at <= asOf)
  for (const r of upTo) {
    if (r.row >= rows || r.col > cols) continue
    const cell = cells[r.row * cols + (r.col - 1)]
    cell.history.push(r)
    cell.latest = r
    if (r.tone === 'disease') cell.diseased++
    if (r.problem && !cell.problems.includes(r.problem)) cell.problems.push(r.problem)
  }
  const counts: Record<MapTone, number> = { healthy: 0, disease: 0, uncertain: 0 }
  for (const cell of cells) {
    if (!cell.latest) continue
    cell.heat = cell.diseased / cell.history.length
    counts[cell.latest.tone]++
  }
  const byCode = (a: CellStat, b: CellStat) => a.row - b.row || a.col - b.col
  return {
    crop,
    rows,
    cols,
    cells,
    asOf: upTo.length ? upTo[upTo.length - 1].at : asOf,
    patrols: [...new Set(mine.map((r) => localDay(r.at)))],
    checks: upTo.length,
    counts,
    unsure: cells.filter((c) => c.latest?.tone === 'uncertain').sort(byCode),
    hotspots: cells
      .filter((c) => c.diseased > 0)
      .sort((a, b) => (b.heat ?? 0) - (a.heat ?? 0) || b.diseased - a.diseased || byCode(a, b))
      .slice(0, 5),
  }
}

/** Heat on a 0-4 scale for the colour ramp: none, under a quarter, under half, under three quarters, more. */
export function heatStep(heat: number): 0 | 1 | 2 | 3 | 4 {
  if (heat <= 0) return 0
  if (heat < 0.25) return 1
  if (heat < 0.5) return 2
  if (heat < 0.75) return 3
  return 4
}

/** The end of a local day, for the "as of" slider. */
export function endOfDay(day: string): number {
  return new Date(`${day}T23:59:59.999`).getTime()
}
