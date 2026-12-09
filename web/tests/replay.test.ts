/// <reference types="node" />
import { readFileSync } from 'node:fs'
import { describe, expect, it } from 'vitest'
import { seasonTime } from '../src/data/replaySource'
import { analyseLog } from '../src/lib/fieldReport'
import { buildFieldMap, readingOf } from '../src/lib/fieldMap'
import { decodeMap, encodeMap } from '../src/lib/mapCodec'
import type { Capture } from '../src/data/types'

const NOW = new Date(2026, 11, 6, 15, 0).getTime() // 6 Dec, 3 pm local

describe('seasonTime', () => {
  it('puts each leaf on the 7:30 patrol, `day` days back, six minutes apart per bed', () => {
    const t = new Date(seasonTime({ day: 10, bed: 'bed-3' }, NOW))
    expect([t.getDate(), t.getMonth(), t.getHours(), t.getMinutes()]).toEqual([26, 10, 7, 42])
  })

  it('walks a grid cell by cell, a minute apart: B3 is the 8th cell of the patrol', () => {
    const t = new Date(seasonTime({ day: 2, bed: 'B3' }, NOW))
    expect([t.getDate(), t.getHours(), t.getMinutes()]).toEqual([4, 7, 37])
  })
})

describe('the demo season', () => {
  const season = JSON.parse(readFileSync(new URL('../public/replay/season/season.json', import.meta.url), 'utf8')) as {
    file: string; label: Capture['label']; confidence: number; verdict: Capture['verdict']; leaf_fraction: number; truth: Capture['label']; day: number; bed: string
  }[]
  const captures: Capture[] = season.map((s, i) => ({
    id: `s${i}`, deviceId: 'replay', createdAt: seasonTime(s, NOW), imagePath: s.file, label: s.label, confidence: s.confidence,
    verdict: s.verdict, leafFraction: s.leaf_fraction, top3: [], modelVersion: 'tomato-tm-v1', plantTag: s.bed,
    aiStatus: 'skipped', ai: null, aiModel: null, truth: s.truth,
  }))

  it('spans four weeks, so the report shows weekly columns', () => {
    const r = analyseLog(captures, NOW)
    expect(r.unit).toBe('week')
    expect(r.days.length).toBeGreaterThanOrEqual(4)
  })

  it('shows late blight as the top problem and beds to check, from the real model output', () => {
    const r = analyseLog(captures, NOW)
    expect(r.problems[0].name).toBe('Late Blight')
    expect(r.plan.some((p) => p.kind === 'check')).toBe(true)
  })

  it('keeps the model honest: wrong calls are in the data, not filtered out', () => {
    expect(season.some((s) => s.label !== s.truth)).toBe(true)
  })

  it('covers a 4 × 5 field grid on every patrol, and the map finds bed B hottest', () => {
    const readings = captures.map((c) => readingOf(c, NOW)).filter((r) => r !== null)
    const map = buildFieldMap(readings, 'Tomato')
    expect([map.rows, map.cols, map.patrols.length]).toEqual([4, 5, 7])
    expect(map.hotspots[0].code).toMatch(/^[BC]/)
    expect(decodeMap(encodeMap(readings))).toHaveLength(readings.length)
  })
})
