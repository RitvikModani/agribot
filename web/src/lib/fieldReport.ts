import type { Capture } from '../data/types'
import { diagnosisOf, headline, type Finding, type Severity } from './diagnosis'
import { KVK_LINE, safeAdvice } from './advice'
import { LABEL_NAME, REMEDY } from './labels'
import type { Tone } from './status'

/**
 * The whole field log, summed up so a grower can plan the week. Built only from diagnoses already
 * stored on the captures (Gemini's findings, or the tomato model when Gemini had no answer): no new AI call.
 */

export interface ProblemStat {
  key: string
  name: string
  kind: Finding['kind']
  /** Specimens it was found on (a photo counts once even if Gemini boxed it twice). */
  count: number
  /** Worst severity seen; null when only the backup model reported it (it has no severity). */
  worst: Severity | null
  advice: string
  tags: string[]
  crops: string[]
  lastSeen: string
}

export interface TagStat {
  tag: string
  total: number
  diseased: number
  problems: string[]
}

export interface DayStat {
  day: string // YYYY-MM-DD, local: the day itself, or the Monday that starts the week
  disease: number
  uncertain: number
  healthy: number
  none: number
}

export interface CropStat {
  name: string
  count: number
  disease: number
  uncertain: number
  healthy: number
}

export type PlanKind = 'urgent' | 'treat' | 'ask' | 'check' | 'trend' | 'retake' | 'clear'

export interface PlanItem {
  kind: PlanKind
  title: string
  detail: string
}

export interface FieldReport {
  total: number
  first: string | null
  last: string | null
  counts: Record<Tone, number>
  /** Specimens with a usable verdict: healthy, diseased or unsure (not "no leaf", not still reading). */
  readable: number
  healthyShare: number | null
  /** Unsure leaves a person should look at (not the ones Gemini called too unclear: those need a retake). */
  toCheck: number
  crops: CropStat[]
  problems: ProblemStat[]
  severe: number
  tags: TagStat[]
  /** Columns for the chart: one per day for up to MAX_DAYS, else one per week (last MAX_WEEKS). Empty ones included. */
  days: DayStat[]
  unit: 'day' | 'week'
  /** Share of readable specimens that were diseased: the last 7 days vs the 7 before. Null when either side has under 5. */
  trend: { recent: number; earlier: number } | null
  plan: PlanItem[]
}

const RANK: Record<Severity, number> = { mild: 1, moderate: 2, severe: 3 }
export const MAX_DAYS = 14
export const MAX_WEEKS = 12
const WEEK_MS = 7 * 86_400_000
// Fewer readable leaves than this on either side and a "trend" is noise (3 photos made 0% look like a recovery).
const MIN_TREND = 5
const RETAKE_SHARE = 0.2

export function problemKey(name: string): string {
  return name.toLowerCase().replace(/\(.*?\)/g, ' ').replace(/[^a-z0-9]+/g, ' ').trim()
}

function displayName(name: string): string {
  const s = name.replace(/\(.*?\)/g, '').replace(/\s+/g, ' ').trim()
  return s.charAt(0).toUpperCase() + s.slice(1)
}

export function localDay(iso: string): string {
  return new Date(iso).toLocaleDateString('en-CA')
}

function addDays(day: string, n: number): string {
  const d = new Date(`${day}T12:00:00`)
  d.setDate(d.getDate() + n)
  return d.toLocaleDateString('en-CA')
}

/** The Monday on or before this day. */
export function weekOf(day: string): string {
  return addDays(day, -((new Date(`${day}T12:00:00`).getDay() + 6) % 7))
}

const spanDays = (a: string, b: string) => Math.round((Date.parse(`${b}T12:00:00`) - Date.parse(`${a}T12:00:00`)) / 86_400_000) + 1
const emptyBin = (day: string): DayStat => ({ day, disease: 0, uncertain: 0, healthy: 0, none: 0 })

interface Found {
  name: string
  kind: Finding['kind']
  severity: Severity | null
  advice: string
}

/** Problems on one capture, as the log should count them. */
function problemsOf(c: Capture): Found[] {
  const d = diagnosisOf(c)
  if (d) {
    if (!d.plant_present || d.health === 'healthy') return []
    return d.findings
      .filter((f) => f.problem.trim())
      .map((f) => ({ name: f.problem, kind: f.kind, severity: f.severity, advice: safeAdvice(f.advice) }))
  }
  const lead = headline(c)
  if (lead.source === 'model' && lead.tone === 'disease') {
    return [{ name: LABEL_NAME[c.label], kind: 'disease', severity: null, advice: REMEDY[c.label] }]
  }
  return []
}

const plural = (n: number, word: string) => `${n} ${word}${n === 1 ? '' : 's'}`
const percent = (x: number) => `${Math.round(x * 100)}%`
const list = (items: string[]) => (items.length <= 1 ? items.join('') : `${items.slice(0, -1).join(', ')} and ${items[items.length - 1]}`)

export function analyseLog(captures: Capture[], now = Date.now()): FieldReport {
  const counts: Record<Tone, number> = { healthy: 0, disease: 0, uncertain: 0, none: 0 }
  const crops = new Map<string, CropStat>()
  const problems = new Map<string, ProblemStat>()
  const tags = new Map<string, TagStat>()
  const days = new Map<string, DayStat>()
  let pending = 0
  let toCheck = 0
  let guessed = 0
  let first: string | null = null
  let last: string | null = null
  const window = { recent: { d: 0, n: 0 }, earlier: { d: 0, n: 0 } }

  for (const c of captures) {
    const lead = headline(c, now)
    const judged = lead.source !== 'pending'
    if (judged) counts[lead.tone]++
    else pending++
    if (lead.tone === 'uncertain' && lead.source !== 'ai') toCheck++
    if (lead.source === 'guess') guessed++
    if (!first || c.createdAt < first) first = c.createdAt
    if (!last || c.createdAt > last) last = c.createdAt

    const dayKey = localDay(c.createdAt)
    const day = days.get(dayKey) ?? emptyBin(dayKey)
    if (judged) day[lead.tone]++
    days.set(dayKey, day)

    const d = diagnosisOf(c)
    if (d?.plant_present && d.common_name.trim() && !/^(unknown|unidentified|unclear)\b/i.test(d.common_name.trim())) {
      // Gemini names the same crop with different capitals from photo to photo.
      const key = d.common_name.trim().toLowerCase()
      const crop = crops.get(key) ?? { name: displayName(d.common_name), count: 0, disease: 0, uncertain: 0, healthy: 0 }
      crop.count++
      if (lead.tone !== 'none') crop[lead.tone]++
      crops.set(key, crop)
    }

    const readable = judged && lead.tone !== 'none'
    const age = now - Date.parse(c.createdAt)
    const side = age <= WEEK_MS ? window.recent : age <= 2 * WEEK_MS ? window.earlier : null
    if (readable && side) {
      side.n++
      if (lead.tone === 'disease') side.d++
    }

    const tag = c.plantTag && readable ? (tags.get(c.plantTag) ?? { tag: c.plantTag, total: 0, diseased: 0, problems: [] }) : null
    if (tag) {
      tag.total++
      if (lead.tone === 'disease') tag.diseased++
      tags.set(tag.tag, tag)
    }

    const seen = new Set<string>()
    for (const f of problemsOf(c)) {
      const key = problemKey(f.name)
      if (!key || seen.has(key)) continue
      seen.add(key)
      const p = problems.get(key) ?? {
        key, name: displayName(f.name), kind: f.kind, count: 0, worst: null, advice: '', tags: [], crops: [], lastSeen: c.createdAt,
      }
      p.count++
      const worse = f.severity !== null && (!p.worst || RANK[f.severity] > RANK[p.worst])
      if (worse) p.worst = f.severity
      // Keep the advice from the worst case seen; the backup model's generic remedy only until Gemini gives one.
      if (f.advice && (worse || !p.advice)) p.advice = f.advice
      if (c.plantTag && !p.tags.includes(c.plantTag)) p.tags.push(c.plantTag)
      const crop = d?.common_name.trim() ? crops.get(d.common_name.trim().toLowerCase())?.name : undefined
      if (crop && !p.crops.includes(crop)) p.crops.push(crop)
      if (c.createdAt > p.lastSeen) p.lastSeen = c.createdAt
      problems.set(key, p)
      if (tag && !tag.problems.includes(p.name)) tag.problems.push(p.name)
    }
  }

  const readable = counts.healthy + counts.disease + counts.uncertain
  const sev = (p: ProblemStat) => (p.worst ? RANK[p.worst] : 0)
  const problemList = [...problems.values()].sort((a, b) => b.count - a.count || sev(b) - sev(a) || b.lastSeen.localeCompare(a.lastSeen))
  const tagList = [...tags.values()].sort((a, b) => b.diseased / b.total - a.diseased / a.total || b.diseased - a.diseased || a.tag.localeCompare(b.tag))

  // A continuous run of columns, empty ones included so gaps read as gaps: days for a short log, weeks for a long one.
  const dayList: DayStat[] = []
  let unit: FieldReport['unit'] = 'day'
  if (first && last) {
    const from = localDay(first)
    const end = localDay(last)
    if (spanDays(from, end) <= MAX_DAYS) {
      for (let day = from; day <= end; day = addDays(day, 1)) dayList.push(days.get(day) ?? emptyBin(day))
    } else {
      unit = 'week'
      const weeks = new Map<string, DayStat>()
      for (const d of days.values()) {
        const w = weeks.get(weekOf(d.day)) ?? emptyBin(weekOf(d.day))
        w.disease += d.disease
        w.uncertain += d.uncertain
        w.healthy += d.healthy
        w.none += d.none
        weeks.set(w.day, w)
      }
      const lastWeek = weekOf(end)
      const firstWeek = weekOf(from) < addDays(lastWeek, -7 * (MAX_WEEKS - 1)) ? addDays(lastWeek, -7 * (MAX_WEEKS - 1)) : weekOf(from)
      for (let w = firstWeek; w <= lastWeek; w = addDays(w, 7)) dayList.push(weeks.get(w) ?? emptyBin(w))
    }
  }

  const report: FieldReport = {
    total: captures.length,
    first,
    last,
    counts,
    readable,
    healthyShare: readable ? counts.healthy / readable : null,
    toCheck,
    crops: [...crops.values()].sort((a, b) => b.count - a.count || a.name.localeCompare(b.name)),
    problems: problemList,
    severe: problemList.filter((p) => p.worst === 'severe').length,
    tags: tagList,
    days: dayList,
    unit,
    trend:
      window.recent.n >= MIN_TREND && window.earlier.n >= MIN_TREND
        ? { recent: window.recent.d / window.recent.n, earlier: window.earlier.d / window.earlier.n }
        : null,
    plan: [],
  }
  report.plan = buildPlan(report, pending, guessed)
  return report
}

function where(p: ProblemStat): string {
  if (!p.tags.length) return ''
  const more = p.tags.length > 3 ? ` and ${p.tags.length - 3} more` : ''
  return ` on ${p.tags.length > 3 ? p.tags.slice(0, 3).join(', ') : list(p.tags)}${more}`
}

/** The week's to-do list, most urgent first. Every line comes from the log; nothing is invented. */
export function buildPlan(r: FieldReport, pending = 0, guessed = 0): PlanItem[] {
  const plan: PlanItem[] = []
  const severe = r.problems.filter((p) => p.worst === 'severe').slice(0, 2)
  for (const p of severe) {
    plan.push({ kind: 'urgent', title: `Act today: ${p.name.toLowerCase()}`, detail: `Rated severe${where(p)}. ${p.advice}`.trim() })
  }
  for (const p of r.problems.filter((x) => x.worst !== 'severe').slice(0, 3 - severe.length)) {
    plan.push({ kind: 'treat', title: `Treat ${p.name.toLowerCase()}`, detail: `Seen on ${plural(p.count, 'specimen')}${where(p)}. ${p.advice}`.trim() })
  }
  if (r.problems.length) {
    // What to use is the KVK's call (docs/SAFETY.md); the plan only says who to ask and about what.
    const names = r.problems.slice(0, 2).map((p) => p.name.toLowerCase())
    const extra = r.problems.length - names.length
    const what = extra ? `${names.join(', ')} and ${extra} more` : list(names)
    plan.push({ kind: 'ask', title: 'Get it checked', detail: `Show leaves with ${what} to ${KVK_LINE.en.replace(/^Show this leaf to /, '')}` })
  }

  if (r.toCheck) {
    plan.push({
      kind: 'ask',
      title: `Get ${r.toCheck} unsure ${r.toCheck === 1 ? 'leaf' : 'leaves'} checked`,
      detail: `AgriBot couldn’t say what these are. ${KVK_LINE.en.replace('this leaf', r.toCheck === 1 ? 'the leaf' : 'the leaves')}`,
    })
  }

  for (const t of r.tags.filter((x) => x.diseased > 0).slice(0, 2)) {
    const what = t.problems.length ? `: ${list(t.problems.slice(0, 3).map((n) => n.toLowerCase()))}` : ''
    plan.push({ kind: 'check', title: `Check ${t.tag} first`, detail: `${t.diseased} of ${plural(t.total, 'specimen')} diseased${what}.` })
  }
  if (r.trend && Math.abs(r.trend.recent - r.trend.earlier) >= 0.1) {
    const up = r.trend.recent > r.trend.earlier
    plan.push({
      kind: 'trend',
      title: up ? 'Disease is spreading' : 'Disease is easing',
      detail: up
        ? `${percent(r.trend.recent)} of readable specimens were diseased in the last 7 days, against ${percent(r.trend.earlier)} the week before. Patrol daily until it drops.`
        : r.trend.recent === 0
          ? `No readable specimen was diseased in the last 7 days, against ${percent(r.trend.earlier)} the week before. Keep patrolling to make sure it stays that way.`
          : `${percent(r.trend.recent)} of readable specimens were diseased in the last 7 days, against ${percent(r.trend.earlier)} the week before. Keep treating until it reaches zero.`,
    })
  }
  // A guess is an unknown crop, not a bad photo: framing it closer wouldn't help.
  const unreadable = r.counts.none + r.counts.uncertain - guessed
  const judged = r.total - pending
  if (unreadable >= 2 && judged > 0 && unreadable / judged >= RETAKE_SHARE) {
    plan.push({
      kind: 'retake',
      title: 'Frame closer',
      detail: `${unreadable} of ${judged} photos had no leaf in frame or were too unclear to call. Fill the frame with one leaf, about 20 cm away.`,
    })
  }
  // Only when every readable leaf was called healthy: an unsure one is not "all clear".
  if (!r.problems.length && r.readable > 0 && r.counts.uncertain === 0) {
    plan.push({ kind: 'clear', title: 'All clear', detail: `All ${plural(r.readable, 'readable specimen')} look healthy. Keep patrolling to catch the first spots early.` })
  }
  return plan
}
