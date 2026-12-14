import type { Capture } from '../data/types'
import { KVK_LINE, safeAdvice } from './advice'
import { verdictView, type Tone } from './status'

/** Whole-plant diagnosis from Gemini vision, saved on the capture row by the API (see api/app/diagnosis.py). */
export type AiStatus = 'pending' | 'done' | 'failed' | 'skipped'
export type Severity = 'mild' | 'moderate' | 'severe'

export interface Finding {
  problem: string
  kind: 'disease' | 'pest' | 'nutrient' | 'other'
  severity: Severity
  /** [ymin, xmin, ymax, xmax] on 0-1000, or null when Gemini gave no usable box. */
  box_2d: number[] | null
  advice: string
}

export interface Diagnosis {
  plant_present: boolean
  common_name: string
  scientific_name: string
  health: 'healthy' | 'diseased' | 'unclear'
  summary: string
  findings: Finding[]
}

export type AiResult = Diagnosis | { reason: string } | null

const RANK: Record<Severity, number> = { mild: 1, moderate: 2, severe: 3 }

export function diagnosisOf(c: { aiStatus?: AiStatus; ai?: AiResult }): Diagnosis | null {
  return c.aiStatus === 'done' && c.ai && 'plant_present' in c.ai ? c.ai : null
}

export function worstFinding(d: Diagnosis): Finding | null {
  return d.findings.reduce<Finding | null>((worst, f) => (!worst || RANK[f.severity] > RANK[worst.severity] ? f : worst), null)
}

export interface Headline {
  text: string
  crop: string | null
  tone: Tone
  /** 'ai': Gemini answered. 'pending': Gemini is still reading. 'model': the backup tomato model (Gemini failed, was skipped or never finished). */
  source: 'ai' | 'pending' | 'model'
  note: string | null
}

/** Gemini gives up after ~32 s (30 s timeout, one quick retry). A row still pending well after that lost its job, e.g. to a server restart. */
export const PENDING_STALE_MS = 60_000

export function aiPending(c: { aiStatus?: AiStatus; createdAt?: string }, now = Date.now()): boolean {
  return c.aiStatus === 'pending' && !(c.createdAt && now - Date.parse(c.createdAt) > PENDING_STALE_MS)
}

const BACKUP = 'Showing the backup tomato check.'
/** Gemini is not a validated source for any crop (docs/SAFETY.md): what it names is an opinion until a person checks. */
export const AI_NOTE = `AI opinion, not checked by a person. ${KVK_LINE.en}`

/** Gemini is the diagnosis; the tomato model only speaks when Gemini can't. */
export function headline(c: Capture, now = Date.now()): Headline {
  const d = diagnosisOf(c)
  if (d) {
    if (!d.plant_present) return { text: 'No plant in frame', crop: null, tone: 'none', source: 'ai', note: null }
    const crop = d.common_name || 'Plant'
    if (d.health === 'healthy') return { text: `${crop} · Healthy`, crop, tone: 'healthy', source: 'ai', note: null }
    if (d.health === 'unclear') return { text: `${crop} · Unclear, retake`, crop, tone: 'uncertain', source: 'ai', note: null }
    const worst = worstFinding(d)
    return { text: `${crop} · ${worst?.problem || 'Needs attention'}`, crop, tone: 'disease', source: 'ai', note: AI_NOTE }
  }
  if (aiPending(c, now)) {
    return { text: 'Reading the plant…', crop: null, tone: 'none', source: 'pending', note: 'Google Gemini is checking the crop, its problems and what to do.' }
  }
  const view = verdictView(c)
  const reason = c.ai && 'reason' in c.ai ? c.ai.reason : ''
  const why =
    c.aiStatus === 'failed'
      ? `Whole-plant check unavailable${reason ? `: ${reason.replace(/\.$/, '')}` : ''}.`
      : c.aiStatus === 'pending'
        ? "Whole-plant check didn't finish."
        : 'No whole-plant check on this photo.'
  return { text: view.headline, crop: null, tone: view.tone, source: 'model', note: `${why} ${BACKUP}` }
}

/** Everything a field-log entry shows about one capture, in words. */
export interface ReportFacts {
  /** The big line: the worst problem, "Healthy", "No plant in frame", or the backup verdict. */
  title: string
  plant: string | null
  scientific: string | null
  status: string
  /** Who made the call: Gemini (and which model) or the backup tomato model with its confidence. */
  by: string
  summary: string | null
  /** In Gemini's order, so the numbers match the boxes on the photo. */
  findings: Finding[]
  tone: Tone
  source: Headline['source']
}

const MODEL_STATUS: Record<Tone, string> = { disease: 'Diseased', healthy: 'Healthy', uncertain: 'Unsure', none: 'No leaf' }

export function reportFacts(c: Capture, now = Date.now()): ReportFacts {
  const lead = headline(c, now)
  const d = diagnosisOf(c)
  if (d) {
    const n = d.findings.length
    const status = !d.plant_present
      ? 'No plant'
      : d.health === 'healthy'
        ? 'Healthy'
        : d.health === 'unclear'
          ? 'Unclear'
          : n
            ? `${n} problem${n === 1 ? '' : 's'} found`
            : 'Needs attention'
    return {
      title: lead.crop ? lead.text.slice(lead.crop.length + 3) : lead.text,
      plant: d.plant_present ? lead.crop : null,
      scientific: d.plant_present && d.scientific_name ? d.scientific_name : null,
      status,
      by: `Google Gemini${c.aiModel ? ` · ${c.aiModel}` : ''}`,
      summary: d.summary ? safeAdvice(d.summary) : null,
      findings: d.findings.map(({ problem, kind, severity, box_2d, advice }) => ({ problem, kind, severity, box_2d, advice: safeAdvice(advice) })),
      tone: lead.tone,
      source: 'ai',
    }
  }
  if (lead.source === 'pending') {
    return { title: lead.text, plant: null, scientific: null, status: 'Reading…', by: 'Google Gemini', summary: null, findings: [], tone: lead.tone, source: 'pending' }
  }
  const view = verdictView(c)
  return {
    title: lead.text,
    plant: null,
    scientific: null,
    status: MODEL_STATUS[view.tone],
    by: c.verdict === 'no_leaf' ? 'Backup tomato model' : `Backup tomato model · ${Math.round(c.confidence * 100)}%`,
    // A confident call's detail is only its confidence, already in `by`; the treatment says the rest.
    summary: c.verdict === 'confident' ? null : view.detail,
    findings: [],
    tone: view.tone,
    source: 'model',
  }
}

const pct = (v: number) => `${Math.max(0, Math.min(1000, v)) / 10}%`

/** A 0-1000 box as CSS percentages over the photo. */
export function boxStyle(box: number[]): { top: string; left: string; width: string; height: string } {
  const [ymin, xmin, ymax, xmax] = box.map((v) => Math.max(0, Math.min(1000, v)))
  return { top: pct(ymin), left: pct(xmin), height: pct(ymax - ymin), width: pct(xmax - xmin) }
}

export function isTomato(c: { aiStatus?: AiStatus; ai?: AiResult }): boolean {
  return /tomato/i.test(diagnosisOf(c)?.common_name ?? '')
}

