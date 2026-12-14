import { describe, expect, it } from 'vitest'
import type { Capture } from '../src/data/types'
import { boxStyle, headline, isTomato, reportFacts, type Diagnosis, type Finding } from '../src/lib/diagnosis'

const finding = (problem: string, severity: Finding['severity']): Finding => ({
  problem, kind: 'disease', severity, box_2d: [100, 200, 600, 900], advice: 'Remove affected leaves.',
})
const dx = (over: Partial<Diagnosis> = {}): Diagnosis => ({
  plant_present: true, common_name: 'Chilli', scientific_name: 'Capsicum annuum', health: 'diseased',
  summary: '', findings: [finding('Leaf spot', 'mild'), finding('Leaf curl virus', 'severe')], ...over,
})
const capture = (over: Partial<Capture> = {}): Capture => ({
  id: 'c1', deviceId: 'd1', createdAt: '2026-10-28T10:00:00Z', imagePath: 'p.jpg', label: 'early_blight',
  confidence: 0.9, verdict: 'confident', leafFraction: 0.5, top3: [], modelVersion: 'tomato-tm-v1', plantTag: null,
  aiStatus: 'skipped', ai: null, aiModel: null, ...over,
})

describe('headline', () => {
  it('names the crop and its worst finding when Gemini is done, as an unchecked AI opinion', () => {
    expect(headline(capture({ aiStatus: 'done', ai: dx() }))).toMatchObject({ text: 'Chilli · Leaf curl virus', tone: 'disease', source: 'ai', crop: 'Chilli' })
    expect(headline(capture({ aiStatus: 'done', ai: dx() })).note).toMatch(/AI opinion, not checked by a person.*KVK/)
  })
  it('never shows chemical advice Gemini gave on older photos', () => {
    const old = { ...finding('Blight', 'severe'), advice: 'Spray mancozeb 2.5 g/l.' }
    const f = reportFacts(capture({ aiStatus: 'done', ai: dx({ findings: [old], summary: 'Use copper fungicide.' }) }))
    expect(JSON.stringify(f)).not.toMatch(/mancozeb|copper/i)
  })
  it('says healthy, unclear and no plant', () => {
    expect(headline(capture({ aiStatus: 'done', ai: dx({ health: 'healthy', findings: [] }) })).text).toBe('Chilli · Healthy')
    expect(headline(capture({ aiStatus: 'done', ai: dx({ health: 'unclear', findings: [] }) })).text).toBe('Chilli · Unclear, retake')
    expect(headline(capture({ aiStatus: 'done', ai: dx({ plant_present: false, findings: [] }) }))).toMatchObject({ text: 'No plant in frame', tone: 'none' })
  })
  const taken = Date.parse('2026-10-28T10:00:00Z')
  it('says Gemini is reading while pending, never the tomato guess', () => {
    expect(headline(capture({ aiStatus: 'pending' }), taken + 5_000)).toMatchObject({ text: 'Reading the plant…', source: 'pending', tone: 'none' })
  })
  it('falls back to the tomato model when a pending check never finishes', () => {
    expect(headline(capture({ aiStatus: 'pending' }), taken + 61_000)).toMatchObject({
      text: 'Early Blight', source: 'model', note: "Whole-plant check didn't finish. Showing the backup tomato check.",
    })
  })
  it('labels the backup and says why Gemini is missing', () => {
    expect(headline(capture({ aiStatus: 'failed', ai: { reason: 'Gemini quota hit.' } }))).toMatchObject({
      text: 'Early Blight', source: 'model', note: 'Whole-plant check unavailable: Gemini quota hit. Showing the backup tomato check.',
    })
    expect(headline(capture({ aiStatus: 'skipped' })).note).toBe('No whole-plant check on this photo. Showing the backup tomato check.')
  })
})

describe('boxStyle', () => {
  it('turns 0-1000 boxes into percentages', () => {
    expect(boxStyle([100, 200, 600, 900])).toEqual({ top: '10%', left: '20%', height: '50%', width: '70%' })
  })
  it('clamps out-of-range values', () => {
    expect(boxStyle([-50, -10, 1200, 1100])).toEqual({ top: '0%', left: '0%', height: '100%', width: '100%' })
  })
})

describe('isTomato and maps', () => {
  it('matches tomato in any case, only once Gemini is done', () => {
    expect(isTomato(capture({ aiStatus: 'done', ai: dx({ common_name: 'Cherry TOMATO' }) }))).toBe(true)
    expect(isTomato(capture({ aiStatus: 'done', ai: dx() }))).toBe(false)
    expect(isTomato(capture({ aiStatus: 'pending' }))).toBe(false)
  })
})

describe('reportFacts', () => {
  const taken = Date.parse('2026-10-28T10:00:00Z')
  it('gives the whole Gemini diagnosis: worst problem, plant, every finding in order', () => {
    const f = reportFacts(capture({ aiStatus: 'done', ai: dx({ summary: 'Two problems on the lower leaves.' }), aiModel: 'gemini-x' }))
    expect(f).toMatchObject({
      title: 'Leaf curl virus', plant: 'Chilli', scientific: 'Capsicum annuum', status: '2 problems found',
      by: 'Google Gemini · gemini-x', summary: 'Two problems on the lower leaves.', tone: 'disease', source: 'ai',
    })
    expect(f.findings.map((x) => x.problem)).toEqual(['Leaf spot', 'Leaf curl virus'])
  })
  it('says healthy, unclear and no plant in words', () => {
    expect(reportFacts(capture({ aiStatus: 'done', ai: dx({ health: 'healthy', findings: [] }) }))).toMatchObject({ title: 'Healthy', status: 'Healthy', findings: [] })
    expect(reportFacts(capture({ aiStatus: 'done', ai: dx({ health: 'unclear', findings: [] }) }))).toMatchObject({ title: 'Unclear, retake', status: 'Unclear' })
    expect(reportFacts(capture({ aiStatus: 'done', ai: dx({ plant_present: false, findings: [] }) }))).toMatchObject({ title: 'No plant in frame', plant: null, status: 'No plant' })
    expect(reportFacts(capture({ aiStatus: 'done', ai: dx({ findings: [finding('Rust', 'mild')] }) })).status).toBe('1 problem found')
  })
  it('says Gemini is still reading', () => {
    expect(reportFacts(capture({ aiStatus: 'pending' }), taken + 5_000)).toMatchObject({ title: 'Reading the plant…', status: 'Reading…', summary: null, findings: [] })
  })
  it('credits the backup tomato model and its confidence when Gemini has no answer', () => {
    expect(reportFacts(capture({ aiStatus: 'failed' }))).toMatchObject({
      title: 'Early Blight', plant: null, status: 'Diseased', by: 'Backup tomato model · 90%', summary: null, source: 'model',
    })
    expect(reportFacts(capture({ verdict: 'no_leaf', leafFraction: 0.07 }))).toMatchObject({
      title: 'No leaf in frame', status: 'No leaf', by: 'Backup tomato model', summary: 'Aim at a single tomato leaf, about 20 cm away.',
    })
    expect(reportFacts(capture({ verdict: 'uncertain', confidence: 0.55 }))).toMatchObject({
      status: 'Unsure',
    })
  })
})
