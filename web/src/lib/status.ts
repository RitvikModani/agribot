import { KVK_LINE } from './advice'
import { isHealthy, LABEL_NAME, type LabelKey } from './labels'

// Check-ins are recorded every 5 s at best and pause while a photo uploads, so 10 s flapped to "offline".
export const ONLINE_WINDOW_MS = 30_000
export const REQUEST_STALL_MS = 15_000
export const LOW_CONFIDENCE = 0.6

export type Verdict = 'confident' | 'uncertain' | 'no_leaf'
export type Tone = 'healthy' | 'disease' | 'uncertain' | 'none'
export type RequestStatus = 'idle' | 'pending' | 'stalled'

export function isOnline(lastSeenAt: string | null, now: number): boolean {
  if (!lastSeenAt) return false
  return now - Date.parse(lastSeenAt) < ONLINE_WINDOW_MS
}

export function captureRequestStatus(requestedAt: string | null, now: number): RequestStatus {
  if (!requestedAt) return 'idle'
  return now - Date.parse(requestedAt) < REQUEST_STALL_MS ? 'pending' : 'stalled'
}

export function pct(confidence: number): string {
  return `${Math.round(confidence * 100)}%`
}

export function confidenceBlocks(confidence: number, total = 10): number {
  return Math.max(0, Math.min(total, Math.round(confidence * total)))
}

export interface VerdictView {
  tone: Tone
  headline: string
  /** The same verdict in Telugu, shown under the headline. Never a disease name: those aren't checked in Telugu yet. */
  headlineTe: string
  detail: string
  showRemedy: boolean
}

const TE = {
  none: 'ఫోటోలో ఆకు లేదు',
  other: 'ఈ మొక్క అగ్రిబాట్‌కు తెలియదు',
  uncertain: 'ఖచ్చితంగా తెలియదు: ఆకును KVKకి చూపించండి',
  healthy: 'ఆరోగ్యంగా కనిపిస్తోంది',
  disease: 'జబ్బు ఉండవచ్చు: ఆకును KVKకి చూపించండి',
} as const

/** The Telugu line for a tone. Screens that let the AI's view set the tone use this so the two never disagree. */
export function teluguHeadline(tone: Tone, notACrop = false): string {
  if (notACrop) return TE.other
  return tone === 'none' ? TE.none : TE[tone]
}

export function verdictView(c: { verdict: Verdict; label: LabelKey; confidence: number }): VerdictView {
  const name = LABEL_NAME[c.label]
  if (c.verdict === 'no_leaf') {
    return { tone: 'none', headline: 'No leaf in frame', headlineTe: TE.none, detail: 'Aim at a single leaf, about 20 cm away.', showRemedy: false }
  }
  if (c.verdict === 'uncertain') {
    // No disease name: on an unsure photo, or a crop whose names aren't proven yet (docs/SAFETY.md), a name
    // would be acted on. A person who looks at the photo decides.
    if ((c.label as string) === 'Other___unknown_plant') {
      return { tone: 'uncertain', headline: 'Not a crop AgriBot knows', headlineTe: TE.other, detail: 'Retake on a leaf of the crop from about 20 cm.', showRemedy: false }
    }
    return {
      tone: 'uncertain',
      headline: 'Not sure: get it checked',
      headlineTe: TE.uncertain,
      detail: `AgriBot is not sure enough to name this (${pct(c.confidence)}). Retake from about 20 cm, or ${KVK_LINE.en.charAt(0).toLowerCase()}${KVK_LINE.en.slice(1)}`,
      showRemedy: false,
    }
  }
  if (isHealthy(c.label)) {
    return { tone: 'healthy', headline: 'Healthy', headlineTe: TE.healthy, detail: `${pct(c.confidence)} confidence`, showRemedy: true }
  }
  return { tone: 'disease', headline: name, headlineTe: TE.disease, detail: `${pct(c.confidence)} confidence`, showRemedy: true }
}

export function relativeTime(iso: string | null, now: number): string {
  if (!iso) return 'never'
  const s = Math.max(0, Math.round((now - Date.parse(iso)) / 1000))
  if (s < 5) return 'just now'
  if (s < 60) return `${s}s ago`
  if (s < 3600) return `${Math.floor(s / 60)}m ago`
  if (s < 86_400) return `${Math.floor(s / 3600)}h ago`
  return `${Math.floor(s / 86_400)}d ago`
}

export function clockTime(iso: string): string {
  return new Date(iso).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' })
}
