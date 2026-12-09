import { describe, expect, it } from 'vitest'
import type { Capture } from '../src/data/types'
import type { Diagnosis, Finding } from '../src/lib/diagnosis'
import { buildFieldMap, cropSeasons, heatStep, parseCell, readingOf, type Reading } from '../src/lib/fieldMap'
import { decodeMap, encodeMap, READING_BYTES } from '../src/lib/mapCodec'

const NOW = Date.parse('2026-12-06T12:00:00Z')
const DAY = 86_400_000
const at = (daysAgo: number) => new Date(NOW - daysAgo * DAY).toISOString()
const finding = (problem: string, severity: Finding['severity']): Finding => ({
  problem, kind: 'disease', severity, box_2d: null, advice: '', active_ingredient: '',
})
const dx = (over: Partial<Diagnosis> = {}): Diagnosis => ({
  plant_present: true, common_name: 'Tomato', scientific_name: '', health: 'diseased', summary: '', findings: [], ...over,
})
let n = 0
const cap = (over: Partial<Capture> = {}): Capture => ({
  id: `c${n++}`, deviceId: 'd1', createdAt: at(0), imagePath: 'p.jpg', label: 'healthy', confidence: 0.9, verdict: 'confident',
  leafFraction: 0.5, top3: [], modelVersion: 'tomato-tm-v1', plantTag: 'B3', aiStatus: 'skipped', ai: null, aiModel: null, ...over,
})
const read = (over: Partial<Reading>): Reading => ({ at: NOW, row: 0, col: 1, crop: 'Tomato', tone: 'healthy', severity: null, problem: null, ...over })

describe('parseCell', () => {
  it('reads a row letter and a stretch number, however it is typed', () => {
    expect(parseCell('B3')).toEqual({ row: 1, col: 3, code: 'B3' })
    expect(parseCell(' b 3 ')?.code).toBe('B3')
    expect(parseCell('Bed C12')?.code).toBe('C12')
    expect(parseCell('cell-a-1')?.code).toBe('A1')
  })

  it('leaves tags without a row letter off the map', () => {
    for (const t of ['bed-3', 'row-4', 'plant-12', 'demo-bed', '', null, 'B0', 'AB3']) expect(parseCell(t)).toBeNull()
  })
})

describe('readingOf', () => {
  it('keeps where, when, crop and verdict from a Gemini diagnosis, never the photo', () => {
    const r = readingOf(cap({ aiStatus: 'done', ai: dx({ common_name: 'tomato (Solanum)', findings: [finding('Late Blight (Phytophthora)', 'severe'), finding('Leaf spot', 'mild')] }) }), NOW)
    expect(r).toEqual({ at: NOW, row: 1, col: 3, crop: 'Tomato', tone: 'disease', severity: 'severe', problem: 'Late blight' })
    expect(Object.keys(r!)).not.toContain('imagePath')
  })

  it('treats a backup-model verdict as tomato, the only crop that model knows', () => {
    expect(readingOf(cap({ label: 'early_blight', aiStatus: 'failed' }), NOW)).toMatchObject({ crop: 'Tomato', tone: 'disease', severity: null, problem: 'Early blight' })
    expect(readingOf(cap({ verdict: 'uncertain', confidence: 0.4, label: 'leaf_mold' }), NOW)).toMatchObject({ tone: 'uncertain', problem: null })
  })

  it('skips checks with no cell, no leaf, or Gemini still reading', () => {
    expect(readingOf(cap({ plantTag: 'row-4' }), NOW)).toBeNull()
    expect(readingOf(cap({ verdict: 'no_leaf' }), NOW)).toBeNull()
    expect(readingOf(cap({ aiStatus: 'pending' }), NOW)).toBeNull()
    expect(readingOf(cap({ aiStatus: 'done', ai: dx({ plant_present: false }) }), NOW)).toBeNull()
  })
})

describe('cropSeasons', () => {
  it('keeps each crop apart, newest season first, for rotated fields', () => {
    const s = cropSeasons([read({ crop: 'Chilli', at: NOW - 60 * DAY }), read({ crop: 'Tomato', at: NOW - 5 * DAY }), read({ crop: 'Chilli', at: NOW - 40 * DAY })])
    expect(s.map((c) => [c.name, c.checks])).toEqual([['Tomato', 1], ['Chilli', 2]])
  })
})

describe('buildFieldMap', () => {
  const readings = [
    read({ row: 1, col: 2, tone: 'healthy', at: NOW - 9 * DAY }),
    read({ row: 1, col: 2, tone: 'disease', problem: 'Late blight', at: NOW - 6 * DAY }),
    read({ row: 1, col: 2, tone: 'disease', problem: 'Late blight', at: NOW - 3 * DAY }),
    read({ row: 0, col: 4, tone: 'uncertain', at: NOW - 3 * DAY }),
    read({ row: 2, col: 1, tone: 'healthy', at: NOW - 3 * DAY }),
    read({ row: 3, col: 5, crop: 'Chilli', tone: 'disease', at: NOW - 1 * DAY }),
  ]

  it('sizes the grid from that crop alone and puts each check in its cell', () => {
    const m = buildFieldMap(readings, 'Tomato')
    expect([m.rows, m.cols, m.cells.length, m.checks]).toEqual([3, 4, 12, 5])
    const b2 = m.cells[1 * 4 + 1]
    expect(b2).toMatchObject({ code: 'B2', diseased: 2, problems: ['Late blight'] })
    expect(b2.heat).toBeCloseTo(2 / 3)
    expect(b2.latest?.tone).toBe('disease')
    expect(m.cells[0].heat).toBeNull() // A1 was never checked
  })

  it('pins unsure cells for a person and ranks hotspots by heat', () => {
    const m = buildFieldMap(readings, 'Tomato')
    expect(m.unsure.map((c) => c.code)).toEqual(['A4'])
    expect(m.hotspots.map((c) => c.code)).toEqual(['B2'])
    expect(m.counts).toEqual({ healthy: 1, disease: 1, uncertain: 1 })
  })

  it('replays the field as it stood on an earlier patrol', () => {
    const m = buildFieldMap(readings, 'Tomato', NOW - 8 * DAY)
    expect(m.checks).toBe(1)
    expect([m.rows, m.cols]).toEqual([3, 4]) // the grid keeps its size
    expect(m.cells[1 * 4 + 1].latest?.tone).toBe('healthy')
    expect(m.patrols.length).toBe(3)
  })

  it('steps heat onto a five-step ramp', () => {
    expect([0, 0.1, 0.25, 0.6, 1].map(heatStep)).toEqual([0, 1, 2, 3, 4])
  })
})

describe('mapCodec', () => {
  const readings = [
    read({ at: Date.parse('2026-12-01T07:30:00Z'), row: 1, col: 3, tone: 'disease', severity: 'severe', problem: 'Late blight' }),
    read({ at: Date.parse('2026-12-01T07:31:00Z'), row: 25, col: 60, crop: 'Chilli', tone: 'uncertain' }),
    read({ at: Date.parse('2026-12-01T07:32:00Z'), row: 0, col: 1, tone: 'healthy' }),
  ]

  it('round-trips every reading', () => {
    expect(decodeMap(encodeMap(readings))).toEqual(readings)
  })

  it('costs 8 bytes a check after a small header', () => {
    const one = encodeMap(readings).length
    const two = encodeMap([...readings, ...readings]).length
    expect(two - one).toBe(readings.length * READING_BYTES)
    // "AGBM" + version + 2 crops (1+6, 1+6) + 1 problem (1+11) + count = 37-byte header, then 3 × 8
    expect(one).toBe(37 + 3 * READING_BYTES)
  })

  it('folds problems past the 15th into "Other problems"', () => {
    const many = Array.from({ length: 20 }, (_, i) => read({ tone: 'disease', problem: `Problem ${i}`, at: NOW + i * 60_000 }))
    const back = decodeMap(encodeMap(many))
    expect(new Set(back.map((r) => r.problem)).size).toBe(15)
    expect(back.filter((r) => r.problem === 'Other problems').length).toBe(6)
  })

  it('refuses bytes that are not a field map', () => {
    expect(() => decodeMap(new TextEncoder().encode('not a map at all'))).toThrow(/Not an AgriBot field map/)
    expect(() => decodeMap(encodeMap(readings).slice(0, -1))).toThrow(/cut short/)
  })
})
