import { createElement } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { describe, expect, it } from 'vitest'
import { AiFindings, AiGuess, AiNote, BoxOverlay } from '../src/components/aiView'
import type { Capture } from '../src/data/types'
import { diagnosisOf, GUESS_LABEL, guessOf, headline, isTomato, reportFacts, type Diagnosis, type Finding } from '../src/lib/diagnosis'
import { REASON_TEXT } from '../src/lib/fieldGrid'
import { analyseLog } from '../src/lib/fieldReport'
import { captureSteps } from '../src/lib/steps'

// Gemini's answer on a crop AgriBot can't speak for: the server marks it `guess` (api/app/safety.py).
const finding = (problem: string, advice = 'Remove affected plants.'): Finding => ({
  problem, kind: 'disease', severity: 'severe', box_2d: [100, 200, 600, 900], advice,
})
const guess = (over: Partial<Diagnosis> = {}): Diagnosis => ({
  plant_present: true, common_name: 'Okra', scientific_name: 'Abelmoschus esculentus', health: 'diseased',
  summary: 'This okra has yellow vein mosaic.', findings: [finding('Yellow vein mosaic')], guess: true, ...over,
})
const T = '2026-12-15T10:00:00Z'
const capture = (over: Partial<Capture> = {}): Capture => ({
  id: 'c1', deviceId: 'd1', createdAt: T, imagePath: 'p.jpg', label: 'Other___unknown_plant' as Capture['label'],
  confidence: 0.9, verdict: 'uncertain', leafFraction: 0.5, top3: [], modelVersion: 'multicrop-mnv3-v4', plantTag: null,
  aiStatus: 'done', ai: guess(), aiModel: 'gemini-x', ...over,
})
const unproven = (over: Partial<Capture> = {}) => capture({ label: 'late_blight', ai: guess({ common_name: 'Tomato', findings: [finding('Late blight')] }), ...over })
const now = Date.parse(T) + 120_000

describe('a Gemini guess is never a diagnosis', () => {
  it('keeps AgriBot’s own "unsure" as the headline', () => {
    expect(headline(capture(), now)).toMatchObject({ text: 'Not a crop AgriBot knows', tone: 'uncertain', source: 'guess', crop: null })
    expect(headline(unproven(), now)).toMatchObject({ text: 'Not sure: get it checked', tone: 'uncertain', source: 'guess' })
  })
  it('is invisible to everything that reads a diagnosis', () => {
    expect(diagnosisOf(capture())).toBeNull()
    expect(isTomato(unproven())).toBe(false)
    expect(guessOf(capture())?.common_name).toBe('Okra')
    expect(guessOf(capture({ ai: guess({ guess: undefined }) }))).toBeNull()
  })
  it('leaves the disease name out of the field log card’s title, status, summary and findings', () => {
    const f = reportFacts(unproven(), now)
    expect(f).toMatchObject({ title: 'Not sure: get it checked', status: 'Unsure', plant: null, findings: [], source: 'guess' })
    expect(JSON.stringify(f)).not.toMatch(/late blight/i)
  })
  it('sends the farmer to the KVK, not to a treatment', () => {
    const steps = captureSteps('idle', capture(), now)
    expect(steps.find((s) => s.label === 'Treat')).toMatchObject({ state: 'muted', note: 'Not sure yet' })
    expect(steps.find((s) => s.label === 'Ask KVK')?.state).toBe('active')
  })
})

describe('the AI guess card', () => {
  const html = (c: Capture) => renderToStaticMarkup(createElement(AiGuess, { capture: c }))
  it('says the exact words, then the guess', () => {
    expect(GUESS_LABEL).toBe('AI guess, show a KVK expert before you spray')
    expect(html(capture())).toContain(GUESS_LABEL)
    expect(html(capture())).toMatch(/Okra/)
    expect(html(capture())).toContain('Okra: it could be yellow vein mosaic.')
  })
  it('gives no advice, severity or summary: those read like a diagnosis', () => {
    expect(html(capture())).not.toMatch(/Remove affected plants|severe|This okra has/)
  })
  it('never names a chemical or a dose', () => {
    const sprayed = guess({ common_name: 'Okra', findings: [finding('Mancozeb burn', 'Spray 2 g/l'), finding('Leaf spot')] })
    expect(html(capture({ ai: sprayed }))).toMatch(/leaf spot/i)
    expect(html(capture({ ai: sprayed }))).not.toMatch(/mancozeb|2 g/i)
  })
  it('says healthy or unclear as a guess too, and shows nothing when Gemini saw no plant', () => {
    expect(html(capture({ ai: guess({ health: 'healthy', findings: [] }) }))).toMatch(/may be healthy/i)
    expect(html(capture({ ai: guess({ health: 'unclear', findings: [] }) }))).toMatch(/can(’|&#x27;|')t tell/i)
    expect(html(capture({ ai: guess({ plant_present: false, findings: [] }) }))).toBe('')
  })
  it('draws no problem boxes and no findings list', () => {
    expect(renderToStaticMarkup(createElement(BoxOverlay, { capture: capture() }))).toBe('')
    expect(renderToStaticMarkup(createElement(AiFindings, { capture: capture(), place: null }))).toBe('')
    expect(renderToStaticMarkup(createElement(AiNote, { capture: capture() }))).toBe('')
  })
})

describe('the field map', () => {
  it('asks for a person on an unproven crop and names no disease', () => {
    expect(REASON_TEXT.crop_not_validated).toBe('Needs a person: AgriBot isn’t proven on this crop')
  })
})

describe('without a Gemini answer nothing changes', () => {
  it.each([
    ['failed', { reason: 'Gemini quota or rate limit hit (HTTP 429).' }],
    ['failed', { reason: "Couldn't reach Gemini (ConnectError)." }],
    ['skipped', null],
  ] as const)('%s: stays unsure with no guess', (aiStatus, ai) => {
    const c = unproven({ aiStatus, ai })
    expect(headline(c, now)).toMatchObject({ text: 'Not sure: get it checked', tone: 'uncertain', source: 'model' })
    expect(renderToStaticMarkup(createElement(AiGuess, { capture: c }))).toBe('')
  })
})

describe('the weekly plan', () => {
  const at = Date.parse(T) + 3_600_000
  const days = (c: Capture, n: number) => Array.from({ length: n }, (_, i) => ({ ...c, id: `c${i}` }))
  it('never tells the farmer to treat or act on a guess', () => {
    const r = analyseLog(days(unproven(), 3), at)
    expect(r.problems).toEqual([])
    expect(r.counts).toMatchObject({ uncertain: 3, disease: 0 })
    expect(r.plan.map((p) => p.kind)).toEqual(['ask'])
    expect(JSON.stringify(r.plan)).not.toMatch(/blight/i)
  })
  it('never says "all clear" while leaves are unsure; it sends them to a person', () => {
    const r = analyseLog([...days(unproven(), 3), { ...unproven(), id: 'h', verdict: 'confident', label: 'healthy', aiStatus: 'skipped', ai: null }], at)
    expect(r.plan.map((p) => p.kind)).not.toContain('clear')
    expect(r.plan[0]).toMatchObject({ kind: 'ask', title: 'Get 3 unsure leaves checked' })
    expect(r.plan[0].detail).toMatch(/KVK/)
  })
})
