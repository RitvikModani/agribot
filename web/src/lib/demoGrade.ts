import type { Capture } from '../data/types'
import { diagnosisOf } from './diagnosis'

/** In the demo: how its answers compare with each leaf's known true label (the replay photos come labelled). */
export interface DemoInfo {
  total: number
  /** The tomato model, graded on its exact class. */
  graded: number
  wrong: number
  /**
   * Gemini's recorded answers, graded on healthy vs sick only: its words for a disease needn't match the dataset's
   * class names, so grading the name would be unfair either way. Null when no answers were recorded.
   */
  gemini: { answered: number; graded: number; right: number } | null
}

export function gradeDemo(captures: Capture[]): DemoInfo {
  let graded = 0
  let wrong = 0
  let answered = 0
  let geminiGraded = 0
  let right = 0
  for (const c of captures) {
    const d = diagnosisOf(c)
    if (d) answered++
    if (!c.truth) continue
    graded++
    if (c.label !== c.truth) wrong++
    if (!d) continue
    geminiGraded++
    if (d.plant_present && d.health === (c.truth === 'healthy' ? 'healthy' : 'diseased')) right++
  }
  return { total: captures.length, graded, wrong, gemini: answered ? { answered, graded: geminiGraded, right } : null }
}
