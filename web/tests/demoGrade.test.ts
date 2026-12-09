import { describe, expect, it } from 'vitest'
import type { Capture } from '../src/data/types'
import type { Diagnosis } from '../src/lib/diagnosis'
import { gradeDemo } from '../src/lib/demoGrade'

const gemini = (health: Diagnosis['health'], plant_present = true): Diagnosis => ({
  plant_present, common_name: 'Tomato', scientific_name: 'Solanum lycopersicum', health, summary: '', findings: [],
})

const leaf = (truth: Capture['truth'], label: Capture['label'], ai: Diagnosis | null = null) =>
  ({ truth, label, aiStatus: ai ? 'done' : 'skipped', ai, aiModel: ai ? 'gemini-x' : null }) as Capture

describe('gradeDemo', () => {
  it('grades the tomato model on its exact class, and says Gemini has no answers yet', () => {
    expect(gradeDemo([leaf('late_blight', 'late_blight'), leaf('late_blight', 'early_blight'), leaf('healthy', 'healthy')])).toEqual({
      total: 3, graded: 3, wrong: 1, gemini: null,
    })
  })

  it("grades Gemini on healthy vs sick: its words for a disease needn't match the dataset's class names", () => {
    const r = gradeDemo([
      leaf('healthy', 'healthy', gemini('healthy')), // right
      leaf('late_blight', 'late_blight', gemini('diseased')), // right
      leaf('healthy', 'healthy', gemini('diseased')), // wrong
      leaf('late_blight', 'healthy', gemini('healthy')), // wrong
    ])
    expect(r.gemini).toEqual({ answered: 4, graded: 4, right: 2 })
    expect([r.graded, r.wrong]).toEqual([4, 1])
  })

  it('an unsure Gemini, or one that sees no plant, is not counted right', () => {
    const r = gradeDemo([leaf('late_blight', 'late_blight', gemini('unclear')), leaf('healthy', 'healthy', gemini('healthy', false))])
    expect(r.gemini).toEqual({ answered: 2, graded: 2, right: 0 })
  })

  it('leaves without a known answer are counted as answered but not graded', () => {
    const r = gradeDemo([leaf(null, 'healthy', gemini('healthy')), leaf('healthy', 'healthy'), leaf(undefined, 'healthy')])
    expect(r).toEqual({ total: 3, graded: 1, wrong: 0, gemini: { answered: 1, graded: 0, right: 0 } })
  })
})
