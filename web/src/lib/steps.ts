import { aiPending, diagnosisOf, type AiResult, type AiStatus } from './diagnosis'
import type { LabelKey } from './labels'
import { verdictView, type RequestStatus, type Verdict } from './status'

export type StepState = 'done' | 'active' | 'todo' | 'muted'
export interface Step {
  n: string
  label: 'Capture' | 'Diagnose' | 'Treat' | 'Ask KVK'
  state: StepState
  note?: string
}

const step = (n: string, label: Step['label'], state: StepState, note?: string): Step => ({ n, label, state, note })

/** Where the latest capture is in Capture → Diagnose → Treat → Ask KVK. What to use on a disease is the KVK's call. */
export function captureSteps(
  request: RequestStatus,
  capture?: { verdict: Verdict; label: LabelKey; confidence: number; aiStatus?: AiStatus; ai?: AiResult; createdAt?: string },
  now = Date.now(),
): Step[] {
  // Diagnosing until Gemini answers: the photo is in, but there's nothing to treat yet.
  if (request === 'pending' || (capture && aiPending(capture, now))) {
    return [step('01', 'Capture', 'done'), step('02', 'Diagnose', 'active'), step('03', 'Treat', 'todo'), step('04', 'Ask KVK', 'todo')]
  }
  if (!capture) return [step('01', 'Capture', 'todo'), step('02', 'Diagnose', 'todo'), step('03', 'Treat', 'todo'), step('04', 'Ask KVK', 'todo')]
  const seen = [step('01', 'Capture', 'done'), step('02', 'Diagnose', 'done')]
  const dx = diagnosisOf(capture)
  if (dx) {
    // The whole-plant diagnosis, once in, decides what there is to treat and buy.
    if (!dx.plant_present) return [...seen, step('03', 'Treat', 'muted', 'Retake'), step('04', 'Ask KVK', 'muted', 'Retake')]
    const treatable = dx.findings.filter((f) => f.advice)
    if (!treatable.length) return [...seen, step('03', 'Treat', 'muted', 'Nothing to treat'), step('04', 'Ask KVK', 'muted', 'Nothing to treat')]
    return [...seen, step('03', 'Treat', 'active'), step('04', 'Ask KVK', 'active')]
  }
  const tone = verdictView(capture).tone
  if (tone === 'disease') return [...seen, step('03', 'Treat', 'active'), step('04', 'Ask KVK', 'active')]
  // Unsure: a person should look before anyone treats anything.
  if (tone === 'uncertain') return [...seen, step('03', 'Treat', 'muted', 'Not sure yet'), step('04', 'Ask KVK', 'active')]
  const note = tone === 'healthy' ? 'Nothing to treat' : 'Retake'
  return [...seen, step('03', 'Treat', 'muted', note), step('04', 'Ask KVK', 'muted', note)]
}
