/// <reference types="node" />
import { readFileSync } from 'node:fs'
import { describe, expect, it } from 'vitest'
import { replayDiagnosis, seasonTime } from '../src/data/replaySource'
import { analyseLog } from '../src/lib/fieldReport'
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
    ai?: Capture['ai']; ai_model?: string | null
  }[]
  const captures: Capture[] = season.map((s, i) => ({
    id: `s${i}`, deviceId: 'replay', createdAt: seasonTime(s, NOW), imagePath: s.file, label: s.label, confidence: s.confidence,
    verdict: s.verdict, leafFraction: s.leaf_fraction, top3: [], modelVersion: 'tomato-tm-v1', plantTag: s.bed,
    ...replayDiagnosis(s), truth: s.truth,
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
})

describe("Gemini's recorded answers", () => {
  const LEAF = { plant_present: true, common_name: 'Tomato', scientific_name: 'Solanum lycopersicum', health: 'diseased' as const, summary: 'Late blight.', findings: [] }

  it('a demo leaf with a recorded answer shows it the way a rover photo shows Gemini', () => {
    expect(replayDiagnosis({ ai: LEAF, ai_model: 'gemini-3.5-flash-lite' })).toEqual({ aiStatus: 'done', ai: LEAF, aiModel: 'gemini-3.5-flash-lite' })
  })

  it('a leaf without one keeps the tomato model as its answer', () => {
    expect(replayDiagnosis({})).toEqual({ aiStatus: 'skipped', ai: null, aiModel: null })
    expect(replayDiagnosis({ ai: null, ai_model: null })).toEqual({ aiStatus: 'skipped', ai: null, aiModel: null })
  })

  it('every answer in the demo files is a whole Gemini answer, with its model, date and place', () => {
    for (const name of ['replay.json', 'season/season.json']) {
      const items = JSON.parse(readFileSync(new URL(`../public/replay/${name}`, import.meta.url), 'utf8')) as Record<string, unknown>[]
      for (const item of items.filter((i) => i.ai)) {
        const ai = item.ai as Record<string, unknown>
        expect(typeof ai.plant_present, `${item.file}`).toBe('boolean')
        expect(Array.isArray(ai.findings), `${item.file}`).toBe(true)
        expect(item.ai_model, `${item.file}`).toMatch(/^gemini/)
        expect(item.ai_at, `${item.file}`).toMatch(/^\d{4}-\d{2}-\d{2}$/)
        expect(item.ai_place, `${item.file}`).toBeTruthy()
        expect(item.label, `${item.file}: the tomato model's answer stays`).toBeTruthy()
      }
    }
  })
})
