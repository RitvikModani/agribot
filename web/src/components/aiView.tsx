import { Landmark, Leaf, Sparkles } from 'lucide-react'
import type { Capture } from '../data/types'
import { KVK_LINE, safeAdvice } from '../lib/advice'
import { AI_NOTE, boxStyle, diagnosisOf, GUESS_LABEL, guessOf, guessText, headline, type Finding, type Severity } from '../lib/diagnosis'
import { Label } from './ui'

const SEVERITY_PILL: Record<Severity, string> = {
  mild: 'bg-ochre text-soil',
  moderate: 'bg-terracotta text-cream',
  severe: 'bg-terracotta-ink text-cream',
}

export function SeverityPill({ severity }: { severity: Severity | null }) {
  if (!severity) return <span className="rounded-full bg-inset px-2 py-0.5 text-[11px] font-bold text-bark">backup model</span>
  return <span className={`rounded-full px-2 py-0.5 text-[11px] font-bold capitalize ${SEVERITY_PILL[severity]}`}>{severity}</span>
}

/** Gemini's problems, numbered to match the boxes on the photo. Advice is non-chemical; anything naming a chemical is replaced by the KVK line. */
export function FindingList({ findings, compact = false }: { findings: Finding[]; place?: string | null; compact?: boolean }) {
  return (
    <ol className={compact ? 'space-y-1.5' : 'space-y-2'} aria-label="Problems found">
      {findings.map((f, i) => (
        <li key={i} className={`flex items-start gap-2.5 rounded-2xl bg-terracotta/10 ${compact ? 'p-2.5' : 'p-3'}`}>
          <span className="grid size-6 shrink-0 place-items-center rounded-full bg-terracotta text-[12px] font-bold text-cream">{i + 1}</span>
          <div className="min-w-0 flex-1">
            <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
              <span className="font-semibold">{f.problem}</span>
              <SeverityPill severity={f.severity} />
              <span className="text-[12px] capitalize text-bark">{f.kind}</span>
            </div>
            {f.advice && <p className={`mt-1 leading-relaxed ${compact ? 'text-[13.5px]' : 'text-[14px]'}`}>{safeAdvice(f.advice)}</p>}
          </div>
        </li>
      ))}
    </ol>
  )
}

/** Numbered outlines over the photo around each problem Gemini found. The photo itself is never cropped. */
export function BoxOverlay({ capture, inset = false }: { capture: Capture; inset?: boolean }) {
  const d = diagnosisOf(capture)
  if (!d) return null
  return (
    <div className="pointer-events-none absolute inset-0" aria-hidden="true">
      {d.findings.map((f, i) =>
        f.box_2d ? (
          <div key={i} className="absolute rounded-lg border-2 border-terracotta shadow-[0_0_0_1px_rgb(251_247_239/0.75)]" style={boxStyle(f.box_2d)}>
            <span
              className={`absolute grid place-items-center rounded-full bg-terracotta font-bold text-cream ${inset ? 'left-0.5 top-0.5 size-5 text-[11px]' : '-left-2 -top-3 size-6 text-[12px]'}`}
            >
              {i + 1}
            </span>
          </div>
        ) : null,
      )}
    </div>
  )
}

/** The whole-plant findings, numbered to match the boxes. */
export function AiFindings({ capture, place }: { capture: Capture; place: string | null }) {
  const d = diagnosisOf(capture)
  if (!d || !d.plant_present) return null
  return (
    <div id="treatment" className="scroll-mt-4 space-y-3">
      <Label icon={Leaf}>
        Whole-plant check · {d.common_name}
        {d.scientific_name ? <span className="accent font-normal"> {d.scientific_name}</span> : null}
      </Label>
      {d.findings.length > 0 && <FindingList findings={d.findings} place={place} />}
      <p className="text-[12px] italic text-bark">
        Written by Google Gemini from this photo. {AI_NOTE}
      </p>
    </div>
  )
}

/** Gemini's answer on a crop AgriBot can't speak for: a lead for the person who checks the leaf, never a diagnosis. */
export function AiGuess({ capture }: { capture: Capture }) {
  const d = guessOf(capture)
  const text = d && guessText(d)
  if (!text) return null
  return (
    <div className="rounded-2xl bg-ochre/12 p-3.5 ring-1 ring-ochre/60">
      <p className="flex items-start gap-2 text-[15px] font-bold text-soil">
        <Landmark className="mt-0.5 size-5 shrink-0" aria-hidden="true" />
        {GUESS_LABEL}
      </p>
      <p className="mt-1.5 text-[15px] leading-relaxed text-soil">{text}</p>
      <p className="mt-1.5 text-[13px] text-bark" lang="te">
        {KVK_LINE.te}
      </p>
      <p className="mt-1.5 text-[12px] italic text-bark">Guessed by Google Gemini from this photo. AgriBot’s own check isn’t proven on this plant.</p>
    </div>
  )
}

/** "Reading the whole plant…" while Gemini works; the reason when it couldn't. */
export function AiNote({ capture }: { capture: Capture }) {
  const lead = headline(capture)
  const note = lead.note
  if (!note) return null
  const pending = lead.source === 'pending'
  return (
    <p className="mt-2 flex items-center gap-1.5 text-[13px] text-bark" role="status">
      <Sparkles className={`size-4 shrink-0 ${pending ? 'pulse-dot text-moss' : 'text-bark'}`} aria-hidden="true" />
      {note}
    </p>
  )
}
