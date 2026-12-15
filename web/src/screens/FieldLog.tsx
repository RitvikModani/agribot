import { useEffect, useMemo, useState } from 'react'
import { ArrowRight, BookOpen, Sprout, Trash2, X } from 'lucide-react'
import type { Capture, DataSource } from '../data/types'
import type { RoverModel } from '../hooks/useRover'
import type { RegionModel } from '../hooks/useRegion'
import { isHealthy, LABEL_NAME, REMEDY, REMEDY_FOOTER } from '../lib/labels'
import { teluguHeadline, verdictView, type Tone } from '../lib/status'
import { ConfidenceBlocks, Label, LeafMeter, Panel, ScanFrame, Top3, TruthLine, VerdictStamp, toneBlock, toneText, useImageUrl } from '../components/ui'
import { Sprig } from '../components/verdeo'
import { AiFindings, AiGuess, AiNote, BoxOverlay, FindingList } from '../components/aiView'
import { FieldReportSection } from '../components/fieldReport'
import { FieldPins } from '../components/pins'
import { AskGeminiPanel, type GeminiAnswer } from '../components/askGeminiPanel'
import { gradeDemo } from '../lib/demoGrade'
import { diagnosisOf, headline, isTomato, reportFacts } from '../lib/diagnosis'
import { analyseLog } from '../lib/fieldReport'
import { missingPhoto, photoKeptUntil } from '../lib/photos'

type Filter = 'all' | Tone

const FILTERS: { id: Filter; label: string }[] = [
  { id: 'all', label: 'All' },
  { id: 'disease', label: 'Disease' },
  { id: 'healthy', label: 'Healthy' },
  { id: 'uncertain', label: 'Unsure' },
  { id: 'none', label: 'No leaf' },
]

/** The report reads the whole log, not just the page the Live screen keeps. */
const WHOLE_LOG = 500
const PAGE = 12

/** Every capture up to WHOLE_LOG, kept fresh by the live list (new photos, Gemini answers) and by deletes here. */
export function useWholeLog(source: DataSource, live: Capture[], rev: number): Capture[] {
  const [stored, setStored] = useState<Capture[]>([])
  const ids = live.map((c) => c.id).join(',')
  useEffect(() => {
    let on = true
    source
      .listCaptures({ limit: WHOLE_LOG })
      .then((rows) => on && setStored(rows))
      .catch(() => {})
    return () => {
      on = false
    }
  }, [source, ids, rev])
  return useMemo(() => {
    const byId = new Map(stored.map((c) => [c.id, c]))
    for (const c of live) byId.set(c.id, c) // the live copy has the latest Gemini status
    return [...byId.values()].sort((a, b) => b.createdAt.localeCompare(a.createdAt))
  }, [stored, live])
}

export function FieldLog({ model, source, region }: { model: RoverModel; source: DataSource; region: RegionModel }) {
  const [filter, setFilter] = useState<Filter>('all')
  const [open, setOpen] = useState<Capture | null>(null)
  const [limit, setLimit] = useState(PAGE)
  const [rev, setRev] = useState(0)
  const logged = useWholeLog(source, model.captures, rev)
  // Gemini's answers to "Ask Gemini", laid over the log as they land (the live list only carries recent rows).
  const [answers, setAnswers] = useState<Map<string, GeminiAnswer>>(() => new Map())
  const all = useMemo(
    () => (answers.size ? logged.map((c) => (answers.has(c.id) ? { ...c, ...answers.get(c.id) } : c)) : logged),
    [logged, answers],
  )
  const report = useMemo(() => analyseLog(all), [all])
  // Replay's leaves come with their true answer, so the demo notice can say how often Gemini and the model are right.
  const demo = useMemo(() => (source.kind === 'replay' ? gradeDemo(all) : null), [all, source.kind])
  const place = region.region?.placeName ?? null

  const counts = useMemo(() => {
    const c: Record<Filter, number> = { all: all.length, disease: 0, healthy: 0, uncertain: 0, none: 0 }
    for (const cap of all) c[headline(cap).tone]++
    return c
  }, [all])
  const filtered = filter === 'all' ? all : all.filter((c) => headline(c).tone === filter)
  const shown = filtered.slice(0, limit)

  return (
    <div className="space-y-6">
      <header className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <Label icon={BookOpen}>Specimen notebook</Label>
          <h1 className="display mt-1 text-5xl font-semibold leading-none">
            Field <span className="accent">log</span>
          </h1>
        </div>
        <p className="text-[15px] text-bark">
          {counts.all} specimens · <span className="font-semibold text-terracotta-ink">{counts.disease} diseased</span> ·{' '}
          <span className="font-semibold text-moss">{counts.healthy} healthy</span>
        </p>
      </header>

      {all.length > 0 && <FieldReportSection report={report} forecast={region.forecast} demo={demo} />}

      <FieldPins source={source} />

      <section aria-labelledby="specimens-title" className="space-y-4">
        <div className="flex flex-wrap items-end justify-between gap-3">
          <h2 id="specimens-title" className="display text-[2.1rem] font-semibold leading-none text-loam">
            Every <span className="accent">specimen</span>
          </h2>
          <div className="flex flex-wrap gap-2" role="group" aria-label="Filter specimens">
            {FILTERS.map((f) => (
              <button
                key={f.id}
                type="button"
                onClick={() => {
                  setFilter(f.id)
                  setLimit(PAGE)
                }}
                aria-pressed={filter === f.id}
                className={`min-h-11 cursor-pointer rounded-full px-4 text-[14px] font-semibold transition-colors duration-150 ${
                  filter === f.id ? 'bg-loam text-cream' : 'bg-card text-bark ring-1 ring-line hover:text-soil'
                }`}
              >
                {f.label} <span className="ml-0.5 tabular-nums opacity-70">{counts[f.id]}</span>
              </button>
            ))}
          </div>
        </div>

        <AskGeminiPanel source={source} onAnswer={(id, a) => setAnswers((m) => new Map(m).set(id, a))} />

        {shown.length === 0 ? (
          <Panel className="flex items-center justify-between gap-4">
            <p className="accent text-xl text-bark">No specimens here yet.</p>
            <Sprig variant="spray" className="h-24 shrink-0" />
          </Panel>
        ) : (
          <ul className="grid grid-cols-[minmax(0,1fr)] gap-3 lg:grid-cols-2">
            {shown.map((c) => (
              <li key={c.id}>
                <Entry capture={c} source={source} onOpen={() => setOpen(c)} />
              </li>
            ))}
          </ul>
        )}

        {filtered.length > limit && (
          <button
            type="button"
            onClick={() => setLimit((n) => n + PAGE)}
            className="clay h-12 w-full cursor-pointer rounded-full bg-inset font-semibold text-soil [--lip:var(--color-line)]"
          >
            Show {Math.min(PAGE, filtered.length - limit)} older specimens
          </button>
        )}
      </section>

      {open && (
        <Detail
          capture={all.find((c) => c.id === open.id) ?? open}
          source={source}
          place={place}
          onClose={() => setOpen(null)}
          onDelete={async () => {
            await model.removeCapture(open)
            setOpen(null)
            setRev((n) => n + 1)
          }}
        />
      )}
    </div>
  )
}

const entryDate = (iso: string) => new Date(iso).toLocaleString([], { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' })

/** One specimen with its whole diagnosis on the card: no tap needed to see what's wrong and what to do. */
function Entry({ capture, source, onOpen }: { capture: Capture; source: DataSource; onOpen: () => void }) {
  const src = useImageUrl(source, capture.imagePath)
  const f = reportFacts(capture)
  return (
    <article className="organic h-full bg-card p-3 ring-1 ring-line sm:p-4">
      <div className="flex gap-3 sm:gap-4">
        <button
          type="button"
          onClick={onOpen}
          aria-label={`Open the full report: ${f.title}`}
          className="group relative size-28 shrink-0 cursor-pointer overflow-hidden rounded-[20px_12px_24px_10px] bg-inset sm:size-36"
        >
          {src ? (
            <img src={src} alt="" loading="lazy" className="size-full object-cover transition-transform duration-300 group-hover:scale-[1.04]" />
          ) : (
            !capture.imagePath && (
              <span className="flex size-full flex-col items-center justify-center gap-1 px-2 text-center text-bark">
                <Sprout className="size-7 text-moss/70" aria-hidden="true" />
                <span className="text-[11px] font-semibold leading-tight">{missingPhoto(capture.createdAt).short}</span>
              </span>
            )
          )}
          {capture.imagePath && <BoxOverlay capture={capture} inset />}
        </button>
        <div className="min-w-0 flex-1">
          <div className="truncate font-mono text-[11px] uppercase tracking-wider text-bark">
            {capture.id.slice(0, 4)} · {entryDate(capture.createdAt)}
            {capture.plantTag ? ` · ${capture.plantTag}` : ''}
          </div>
          <h3 className={`display mt-0.5 text-[1.6rem] font-semibold leading-[1.1] ${toneText[f.tone]}`}>{f.title}</h3>
          {f.plant && (
            <p className="mt-0.5 text-[14px] text-soil">
              {f.plant}
              {f.scientific && <span className="accent text-bark"> {f.scientific}</span>}
            </p>
          )}
          <div className="mt-2 flex flex-wrap gap-1.5">
            <span className={`rounded-full px-2.5 py-0.5 text-[12px] font-bold ${toneBlock[f.tone]}`}>{f.status}</span>
            <span className="max-w-full truncate rounded-full bg-inset px-2.5 py-0.5 font-mono text-[11px] leading-[18px] text-bark">{f.by}</span>
          </div>
        </div>
      </div>

      <div className="mt-3 space-y-2.5">
        {f.summary && <p className="text-[15px] leading-relaxed">{f.summary}</p>}
        {f.source !== 'ai' && <AiNote capture={capture} />}
        <AiGuess capture={capture} />
        {f.findings.length > 0 && <FindingList findings={f.findings} place={null} compact />}
        {f.source === 'model' && <BackupRemedy capture={capture} />}
      </div>

      <button type="button" onClick={onOpen} className="mt-2 inline-flex min-h-11 cursor-pointer items-center gap-1.5 text-[14px] font-semibold text-moss underline-offset-4 hover:underline">
        Full report <ArrowRight className="size-4" aria-hidden="true" />
      </button>
    </article>
  )
}

/** Our own model's treatment: the answer when Gemini had none, a second opinion otherwise. */
function BackupRemedy({ capture }: { capture: Capture }) {
  const view = verdictView(capture)
  if (!view.showRemedy) return null
  const healthy = isHealthy(capture.label)
  return (
    <div className={`rounded-2xl p-3 ${healthy ? 'bg-sprout/20' : 'bg-terracotta/10'}`}>
      <Label className={healthy ? 'text-moss' : 'text-terracotta-ink'}>{healthy ? 'Care' : `Treatment · ${LABEL_NAME[capture.label]}`}</Label>
      <p className="mt-1 text-[14px] leading-relaxed">{REMEDY[capture.label]}</p>
      {!healthy && <p className="mt-1.5 text-[12px] italic text-bark">{REMEDY_FOOTER}</p>}
    </div>
  )
}

function Detail({
  capture,
  source,
  place,
  onClose,
  onDelete,
}: {
  capture: Capture
  source: DataSource
  place: string | null
  onClose: () => void
  onDelete: () => void
}) {
  const src = useImageUrl(source, capture.imagePath)
  const view = verdictView(capture)
  const lead = headline(capture)
  const facts = reportFacts(capture)
  const keptUntil = photoKeptUntil(capture.createdAt)
  const ai = lead.source === 'ai'
  const waiting = lead.source === 'pending'
  // Same rule as Live: backup when Gemini can't answer, second opinion only on tomatoes, hidden while Gemini reads or guesses.
  const showModel = ai ? isTomato(capture) : !waiting && lead.source !== 'guess'
  const [armed, setArmed] = useState(false)
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === 'Escape' && onClose()
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [onClose])

  return (
    <div className="fixed inset-0 z-30 overflow-y-auto bg-soil/60 p-4 backdrop-blur-[2px]" role="dialog" aria-modal="true" aria-label="Specimen report" onClick={onClose}>
      <div className="mx-auto max-w-xl space-y-4 rounded-[2rem] bg-paper p-4 pb-6 shadow-[0_6px_0_rgb(58_52_40/0.25)]" onClick={(e) => e.stopPropagation()}>
        <div className="flex items-center justify-between">
          <Label>
            {new Date(capture.createdAt).toLocaleString()} {capture.plantTag ? `· ${capture.plantTag}` : ''}
            {capture.imagePath && keptUntil && ` · photo kept until ${keptUntil.toLocaleDateString(undefined, { day: 'numeric', month: 'short' })}`}
          </Label>
          <button type="button" onClick={onClose} aria-label="Close" className="grid size-11 cursor-pointer place-items-center rounded-full bg-card ring-1 ring-line hover:ring-bark">
            <X className="size-5" aria-hidden="true" />
          </button>
        </div>
        <ScanFrame src={src} alt={lead.text} scanning={false} empty={capture.imagePath ? undefined : missingPhoto(capture.createdAt).long}>
          {capture.imagePath && <BoxOverlay capture={capture} />}
          <div className="absolute inset-x-0 bottom-0 p-4">
            <VerdictStamp view={{ ...view, tone: lead.tone, headline: lead.text, headlineTe: teluguHeadline(lead.tone, (capture.label as string) === 'Other___unknown_plant' && lead.tone === 'uncertain') }} id={capture.id} createdAt={capture.createdAt} />
          </div>
        </ScanFrame>
        <Panel className="space-y-5">
          <div>
            <div className="flex flex-wrap items-center gap-1.5">
              <span className={`rounded-full px-2.5 py-0.5 text-[12px] font-bold ${toneBlock[facts.tone]}`}>{facts.status}</span>
              <span className="max-w-full truncate rounded-full bg-inset px-2.5 py-0.5 font-mono text-[11px] leading-[18px] text-bark">{facts.by}</span>
            </div>
            {!waiting && <p className="mt-2 text-bark">{ai ? diagnosisOf(capture)?.summary : view.detail}</p>}
            <AiNote capture={capture} />
          </div>
          <AiGuess capture={capture} />
          <AiFindings capture={capture} place={place} />
          {showModel && <Label>{ai ? `Second opinion (tomato model) · ${view.headline}` : 'Backup check · tomato model, tomatoes only'}</Label>}
          {showModel && capture.verdict !== 'no_leaf' && <ConfidenceBlocks value={capture.confidence} />}
          {showModel && <LeafMeter value={capture.leafFraction} />}
          {showModel && capture.verdict !== 'no_leaf' && <Top3 items={capture.top3} />}
          {capture.truth && <TruthLine truth={capture.truth} predicted={capture.label} who={ai ? 'tomato model' : 'model'} />}
          {showModel && <BackupRemedy capture={capture} />}
          {capture.source && <p className="font-mono text-[11px] uppercase tracking-wider text-bark">Source: {capture.source}</p>}
        </Panel>
        <button
          type="button"
          onClick={() => (armed ? onDelete() : setArmed(true))}
          className={`flex h-12 w-full cursor-pointer items-center justify-center gap-2 rounded-full font-semibold transition-colors ${
            armed ? 'bg-terracotta text-cream' : 'bg-card text-bark ring-1 ring-line hover:text-terracotta-ink hover:ring-terracotta'
          }`}
        >
          <Trash2 className="size-4" aria-hidden="true" />
          {armed ? 'Tap again to delete for good' : 'Delete specimen'}
        </button>
      </div>
    </div>
  )
}
