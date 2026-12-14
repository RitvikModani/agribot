import { describe, expect, it } from 'vitest'
import type { Capture } from '../src/data/types'
import type { Diagnosis, Finding } from '../src/lib/diagnosis'
import { analyseLog, problemKey } from '../src/lib/fieldReport'

const NOW = Date.parse('2026-12-06T12:00:00Z')
const at = (daysAgo: number) => new Date(NOW - daysAgo * 86_400_000).toISOString()
const finding = (problem: string, severity: Finding['severity'], over: Partial<Finding> = {}): Finding => ({
  problem, kind: 'disease', severity, box_2d: null, advice: `Treat ${problem}.`, ...over,
})
const dx = (over: Partial<Diagnosis> = {}): Diagnosis => ({
  plant_present: true, common_name: 'Tomato', scientific_name: 'Solanum lycopersicum', health: 'diseased', summary: '', findings: [], ...over,
})
let n = 0
const cap = (over: Partial<Capture> = {}): Capture => ({
  id: `c${n++}`, deviceId: 'd1', createdAt: at(0), imagePath: 'p.jpg', label: 'healthy', confidence: 0.9, verdict: 'confident',
  leafFraction: 0.5, top3: [], modelVersion: 'tomato-tm-v1', plantTag: null, aiStatus: 'skipped', ai: null, aiModel: null, ...over,
})
const ai = (d: Diagnosis, over: Partial<Capture> = {}) => cap({ aiStatus: 'done', ai: d, ...over })

describe('problemKey', () => {
  it('merges the same problem written differently', () => {
    expect(problemKey('Late Blight (Phytophthora infestans)')).toBe(problemKey('late blight'))
    expect(problemKey('Leaf-curl virus')).toBe('leaf curl virus')
  })
})

describe('analyseLog', () => {
  it('is empty and plan-free for an empty log', () => {
    const r = analyseLog([], NOW)
    expect(r).toMatchObject({ total: 0, readable: 0, healthyShare: null, problems: [], days: [], plan: [] })
  })

  it('counts verdicts, crops and problems across Gemini and the backup model', () => {
    const r = analyseLog(
      [
        ai(dx({ findings: [finding('Late blight', 'severe'), finding('Late Blight (Phytophthora)', 'mild')] }), { plantTag: 'row-1' }),
        ai(dx({ findings: [finding('Late blight', 'moderate', { advice: 'Milder advice.' })] }), { plantTag: 'row-2' }),
        ai(dx({ health: 'healthy' }), { plantTag: 'row-2' }),
        ai(dx({ common_name: 'Chilli', findings: [finding('Aphids', 'mild', { kind: 'pest' })] })),
        cap({ label: 'early_blight', aiStatus: 'failed', plantTag: 'row-1' }), // backup model call
        cap({ verdict: 'no_leaf', label: 'late_blight', leafFraction: 0.07 }), // never counted as a problem
      ],
      NOW,
    )
    expect(r.counts).toEqual({ disease: 4, healthy: 1, uncertain: 0, none: 1 })
    expect(r.readable).toBe(5)
    expect(r.healthyShare).toBeCloseTo(0.2)
    expect(r.crops).toEqual([
      { name: 'Tomato', count: 3, disease: 2, uncertain: 0, healthy: 1 },
      { name: 'Chilli', count: 1, disease: 1, uncertain: 0, healthy: 0 },
    ])
    expect(r.problems.map((p) => [p.name, p.count, p.worst])).toEqual([
      ['Late blight', 2, 'severe'],
      ['Aphids', 1, 'mild'],
      ['Early Blight', 1, null],
    ])
    // The worst case's advice wins; tags are collected.
    expect(r.problems[0]).toMatchObject({ advice: 'Treat Late blight.', tags: ['row-1', 'row-2'], crops: ['Tomato'] })
    expect(r.severe).toBe(1)
    expect(r.tags.map((t) => [t.tag, t.diseased, t.total])).toEqual([['row-1', 2, 2], ['row-2', 1, 2]])
    expect('ingredients' in r).toBe(false) // no shopping list: what to use is the KVK's call
  })

  it('writes a plan from the log: act today, treat, get it checked, check, frame closer', () => {
    const r = analyseLog(
      [
        ai(dx({ findings: [finding('Late blight', 'severe')] }), { plantTag: 'row-1' }),
        ai(dx({ findings: [finding('Leaf mold', 'mild')] }), { plantTag: 'row-3' }),
        cap({ verdict: 'no_leaf' }),
        cap({ verdict: 'no_leaf' }),
      ],
      NOW,
    )
    expect(r.plan.map((p) => p.kind)).toEqual(['urgent', 'treat', 'ask', 'check', 'check', 'retake'])
    expect(r.plan[0]).toMatchObject({ title: 'Act today: late blight', detail: 'Rated severe on row-1. Treat Late blight.' })
    expect(r.plan[2]).toMatchObject({ title: 'Get it checked', detail: 'Show leaves with late blight and leaf mold to your KVK or agriculture officer before you use any treatment, or call the free Kisan Call Centre, 1800-180-1551.' })
    expect(r.plan[5].detail).toMatch(/^2 of 4 photos had no leaf/)
  })

  it('says all clear when every readable specimen is healthy', () => {
    const r = analyseLog([ai(dx({ health: 'healthy' })), ai(dx({ health: 'healthy' }))], NOW)
    expect(r.plan).toEqual([expect.objectContaining({ kind: 'clear', title: 'All clear' })])
  })

  it('compares this week with last week, only with at least 5 readable leaves on each side', () => {
    const sick = (d: number) => ai(dx({ findings: [finding('Rust', 'mild')] }), { createdAt: at(d) })
    const well = (d: number) => ai(dx({ health: 'healthy' }), { createdAt: at(d) })
    const r = analyseLog([sick(0), sick(1), sick(2), sick(3), sick(4), well(8), well(9), well(10), sick(11), well(12), sick(30)], NOW)
    expect(r.trend?.recent).toBe(1)
    expect(r.trend?.earlier).toBeCloseTo(1 / 5) // day 30 is older than two weeks: left out
    expect(r.plan.find((p) => p.kind === 'trend')?.title).toBe('Disease is spreading')
    expect(analyseLog([sick(0), sick(1), sick(2), well(8), well(9), well(10)], NOW).trend).toBeNull()
  })

  it('lays out a continuous run of days for a short log, gaps included', () => {
    const r = analyseLog([cap({ createdAt: at(0) }), cap({ createdAt: at(3) })], NOW)
    expect(r.unit).toBe('day')
    expect(r.days).toHaveLength(4)
    expect(r.days.map((d) => d.healthy)).toEqual([1, 0, 0, 1])
  })

  it('switches to Monday-start weeks once the log spans more than 14 days, so old data still shows', () => {
    // NOW is Sunday 6 Dec 2026; 40 days back is Tue 27 Oct.
    const r = analyseLog([cap({ createdAt: at(0) }), cap({ createdAt: at(1) }), cap({ createdAt: at(40) })], NOW)
    expect(r.unit).toBe('week')
    expect(r.days[0].day).toBe('2026-10-26')
    expect(r.days[r.days.length - 1].day).toBe('2026-11-30')
    expect(r.days).toHaveLength(6)
    expect(r.days.map((d) => d.healthy)).toEqual([1, 0, 0, 0, 0, 2])
  })

  it('merges crop names that differ only in capitals', () => {
    const r = analyseLog([ai(dx({ common_name: 'Curry Tree', health: 'healthy' })), ai(dx({ common_name: 'curry tree', health: 'healthy' }))], NOW)
    expect(r.crops).toEqual([{ name: 'Curry Tree', count: 2, disease: 0, uncertain: 0, healthy: 2 }])
  })

  it("doesn't count Gemini's 'Unknown' as a crop", () => {
    expect(analyseLog([ai(dx({ common_name: 'Unknown plant', health: 'healthy' }))], NOW).crops).toEqual([])
  })

  it('never tells you to keep treating when disease is already at zero', () => {
    const sick = (d: number) => ai(dx({ findings: [finding('Rust', 'mild')] }), { createdAt: at(d) })
    const well = (d: number) => ai(dx({ health: 'healthy' }), { createdAt: at(d) })
    const r = analyseLog([well(0), well(1), well(2), well(3), well(4), sick(8), sick(9), sick(10), sick(11), sick(12)], NOW)
    expect(r.plan.find((p) => p.kind === 'trend')?.detail).toMatch(/^No readable specimen was diseased in the last 7 days, against 100% the week before/)
  })

  it('keeps the get-it-checked line short', () => {
    const r = analyseLog([ai(dx({ findings: ['Rust', 'Blight', 'Mildew'].map((x) => finding(x, 'mild')) }))], NOW)
    expect(r.plan.find((p) => p.kind === 'ask')?.detail).toBe('Show leaves with rust, blight and 1 more to your KVK or agriculture officer before you use any treatment, or call the free Kisan Call Centre, 1800-180-1551.')
  })

  it('never passes on a chemical from an older Gemini answer', () => {
    const old = { ...finding('Late blight', 'severe', { advice: 'Spray mancozeb 2.5 g/l.' }), active_ingredient: 'mancozeb' } as Finding
    const r = analyseLog([ai(dx({ findings: [old] }))], NOW)
    expect(JSON.stringify(r)).not.toMatch(/mancozeb/i)
    expect(r.plan[0].detail).toMatch(/KVK/)
  })

  it('leaves pending photos out of the verdict counts', () => {
    const r = analyseLog([cap({ aiStatus: 'pending', createdAt: new Date(NOW - 5_000).toISOString() })], NOW)
    expect(r.counts).toEqual({ disease: 0, healthy: 0, uncertain: 0, none: 0 })
    expect(r.total).toBe(1)
  })
})
