import { useEffect, useState, type ReactNode } from 'react'
import { BookOpen, Check, Map as MapIcon, Radio, ScanLine, Sprout, Volume2, X, type LucideIcon } from 'lucide-react'
import type { DataSource } from '../data/types'
import { LABEL_NAME, type LabelKey } from '../lib/labels'
import { browserSpeech, speak } from '../lib/speak'
import { clockTime, confidenceBlocks, pct, type Tone, type VerdictView } from '../lib/status'

/** Solid tone surfaces (specimen labels, tags). */
export const toneBlock: Record<Tone, string> = {
  healthy: 'bg-sprout-tint text-loam',
  disease: 'bg-terracotta text-cream',
  uncertain: 'bg-ochre text-soil',
  none: 'bg-card text-bark ring-1 ring-line',
}
/** Tone as text on paper. */
export const toneText: Record<Tone, string> = {
  healthy: 'text-moss',
  disease: 'text-terracotta-ink',
  uncertain: 'text-ochre-deep',
  none: 'text-bark',
}
export const toneFill: Record<Tone, string> = {
  healthy: 'bg-sprout',
  disease: 'bg-terracotta',
  uncertain: 'bg-ochre',
  none: 'bg-line',
}

/** A signed URL for a stored photo. New captures keep no photo (null path): the server reads it once and throws it away. */
export function useImageUrl(source: DataSource, path: string | null | undefined): string | undefined {
  const [url, setUrl] = useState<string>()
  useEffect(() => {
    let live = true
    if (!path) {
      setUrl(undefined)
      return
    }
    source.imageUrl(path).then((u) => live && setUrl(u)).catch(() => live && setUrl(undefined))
    return () => {
      live = false
    }
  }, [source, path])
  return url
}

/** Eyebrow above a heading: a small glyph (a sprout unless given) and spaced sentence-case text. */
export function Label({ children, icon: Icon = Sprout, className = '' }: { children: ReactNode; icon?: LucideIcon; className?: string }) {
  return (
    <span className={`inline-flex items-center gap-1.5 text-[12px] font-semibold tracking-[0.08em] text-bark ${className}`}>
      <Icon className="size-3.5" aria-hidden="true" />
      {children}
    </span>
  )
}

export function Panel({ children, className = '' }: { children: ReactNode; className?: string }) {
  return <section className={`paper p-4 sm:p-5 ${className}`}>{children}</section>
}

export function Ticker({ items }: { items: string[] }) {
  const line = items.join('   ·   ')
  return (
    <div className="overflow-hidden whitespace-nowrap bg-loam font-mono text-[11px] tracking-wide text-cream">
      <div className="ticker-track inline-flex">
        <span className="px-4 py-1.5">{line}</span>
        <span className="px-4 py-1.5" aria-hidden="true">
          {line}
        </span>
      </div>
    </div>
  )
}

/** leaveHref: shown as "Leave demo" when there's a real sign-in to go back to. */
export function ReplayBanner({ leaveHref }: { leaveHref?: string }) {
  return (
    <div className="hazard flex items-center justify-center gap-2 py-1.5">
      <span className="rounded-full bg-ochre px-3 font-mono text-[12px] font-bold uppercase tracking-[0.18em] text-soil">
        Replay<span className="hidden sm:inline"> · recorded samples</span> · not live
      </span>
      {leaveHref && (
        <a
          href={leaveHref}
          className="inline-flex min-h-6 items-center rounded-full bg-soil px-3 font-mono text-[12px] font-bold uppercase tracking-[0.18em] text-cream hover:bg-loam"
        >
          Leave demo
        </a>
      )}
    </div>
  )
}

export function StatusChip({ online }: { online: boolean }) {
  return (
    <span
      className={`inline-flex items-center gap-2 rounded-full px-3.5 py-1.5 text-[13px] font-semibold ${
        online ? 'bg-sprout-tint text-loam' : 'text-bark ring-1 ring-bark/40'
      }`}
    >
      <span className={`size-2 rounded-full ${online ? 'pulse-dot bg-moss' : 'bg-bark/60'}`} aria-hidden="true" />
      {online ? 'Online' : 'Offline'}
    </span>
  )
}

/** The camera viewport: the whole frame, soft corners, nothing cropped by decoration. */
export function ScanFrame({ src, alt, scanning, empty = 'No frame yet', children }: { src?: string; alt: string; scanning: boolean; empty?: string; children?: ReactNode }) {
  return (
    <div className="relative aspect-square w-full overflow-hidden rounded-[1.5rem] bg-inset ring-1 ring-line">
      {src ? (
        <img src={src} alt={alt} className="size-full object-cover" />
      ) : (
        <div className="grid size-full place-items-center text-moss">
          <div className="flex flex-col items-center gap-2">
            <Sprout className="size-10" aria-hidden="true" />
            <span className="accent max-w-[16rem] text-center text-xl text-bark">{empty}</span>
          </div>
        </div>
      )}
      {scanning && <div className="scan-sweep" aria-hidden="true" />}
      {children}
    </div>
  )
}

/** Stamp ink per tone, on a card-coloured tag. */
const STAMP_INK: Record<Tone, string> = {
  healthy: 'text-moss',
  disease: 'text-terracotta-ink',
  uncertain: 'text-ochre-deep',
  none: 'text-bark',
}

/** The verdict as a botanical specimen label, stamped onto the photo. */
export function VerdictStamp({ view, id, createdAt }: { view: VerdictView; id: string; createdAt: string }) {
  return (
    <div key={id} className={`specimen inline-block max-w-[92%] rounded-2xl border-[1.5px] border-current bg-card p-1 shadow-[0_3px_0_rgb(58_52_40/0.25)] ${STAMP_INK[view.tone]}`}>
      <div className="specimen-inner px-3 py-1.5">
        <div className="font-mono text-[10px] uppercase tracking-[0.2em]">
          Specimen {id.slice(0, 4)} · {clockTime(createdAt).slice(0, 5)}
        </div>
        <div className="display text-[clamp(1.7rem,7.5vw,3.2rem)] font-semibold leading-[0.98]">{view.headline}</div>
        <div className="mt-1 flex items-center gap-2">
          <div lang="te" className="flex-1 text-[clamp(1rem,4.5vw,1.4rem)] font-semibold leading-snug">
            {view.headlineTe}
          </div>
          <ReadAloud te={view.headlineTe} en={view.headline} />
        </div>
      </div>
    </div>
  )
}

/** Speaker button: Telugu if the phone has a Telugu voice, else English. Hidden where the browser can't speak. */
function ReadAloud({ te, en }: { te: string; en: string }) {
  if (!browserSpeech()) return null
  return (
    <button
      type="button"
      onClick={() => speak(te, 'te') || speak(en, 'en')}
      aria-label="Read aloud / చదివి వినిపించు"
      className="grid h-12 w-12 shrink-0 place-items-center rounded-full border-[1.5px] border-current"
    >
      <Volume2 className="h-6 w-6" aria-hidden />
    </button>
  )
}

/** Confidence as a row of ten seeds. */
export function ConfidenceBlocks({ value }: { value: number }) {
  const filled = confidenceBlocks(value)
  return (
    <div className="flex items-center gap-3">
      <div
        className="flex flex-1 gap-1.5"
        role="meter"
        aria-label="Model confidence"
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={Math.round(value * 100)}
      >
        {Array.from({ length: 10 }, (_, i) => (
          <span key={i} className={`h-3.5 flex-1 rounded-full ${i < filled ? 'bg-moss' : 'bg-inset ring-1 ring-inset ring-line'}`} />
        ))}
      </div>
      <span className="display w-16 text-right text-3xl font-semibold tabular-nums">{pct(value)}</span>
    </div>
  )
}

/** Plant-colour share of the frame; below 0.10 the API says "no leaf". Scaled so 0.6 fills the bar. */
export function LeafMeter({ value }: { value: number }) {
  const width = Math.min(100, (value / 0.6) * 100)
  return (
    <div>
      <div className="flex items-baseline justify-between">
        <Label icon={Sprout}>Leaf in frame</Label>
        <span className="font-mono text-sm tabular-nums text-bark">{value.toFixed(2)}</span>
      </div>
      <div className="relative mt-2 h-2.5 rounded-full bg-inset ring-1 ring-inset ring-line">
        <div className={`h-full rounded-full ${value < 0.1 ? 'bg-bark/50' : 'bg-sprout'}`} style={{ width: `${width}%` }} />
        <span className="absolute -top-1 h-4.5 w-0.5 rounded bg-soil" style={{ left: `${(0.1 / 0.6) * 100}%` }} title="No-leaf threshold" />
      </div>
    </div>
  )
}

export function Top3({ items }: { items: { label: LabelKey; confidence: number }[] }) {
  return (
    <ol className="space-y-2">
      {items.map((t, i) => (
        <li key={t.label} className="grid grid-cols-[1.5rem_1fr_3.5rem] items-center gap-2">
          <span className="display text-lg italic text-bark">{i + 1}</span>
          <div>
            <div className="text-[15px] font-semibold">{LABEL_NAME[t.label]}</div>
            <div className="mt-1 h-1.5 rounded-full bg-inset">
              <div className={`h-full rounded-full ${i === 0 ? 'bg-moss' : 'bg-bark/40'}`} style={{ width: pct(t.confidence) }} />
            </div>
          </div>
          <span className="text-right text-sm font-semibold tabular-nums text-bark">{pct(t.confidence)}</span>
        </li>
      ))}
    </ol>
  )
}

/** A demo leaf's known true label beside a model's call; `who` names the model when Gemini's answer is the headline. */
export function TruthLine({ truth, predicted, who = 'model' }: { truth: LabelKey; predicted: LabelKey; who?: string }) {
  const hit = truth === predicted
  return (
    <p className={`flex items-center gap-1.5 text-[13px] font-semibold ${hit ? 'text-moss' : 'text-terracotta-ink'}`}>
      {hit ? <Check className="size-4" aria-hidden="true" /> : <X className="size-4" aria-hidden="true" />}
      Ground truth: {LABEL_NAME[truth]} · {who} {hit ? 'correct' : 'wrong'}
    </p>
  )
}

export type Tab = 'live' | 'log' | 'map' | 'grow' | 'rover'

const TABS: { id: Tab; label: string; icon: LucideIcon }[] = [
  { id: 'live', label: 'Live', icon: ScanLine },
  { id: 'log', label: 'Field log', icon: BookOpen },
  { id: 'map', label: 'Field map', icon: MapIcon },
  { id: 'grow', label: 'Grow', icon: Sprout },
  { id: 'rover', label: 'Rover', icon: Radio },
]

export function Nav({ tab, onTab, docked }: { tab: Tab; onTab: (t: Tab) => void; docked: boolean }) {
  return (
    <nav
      aria-label="Sections"
      className={
        docked
          ? 'safe-bottom fixed inset-x-0 bottom-0 z-20 grid grid-cols-5 gap-1 border-t border-line bg-paper/95 px-2 pt-2 backdrop-blur'
          : 'flex gap-1.5'
      }
    >
      {TABS.map(({ id, label, icon: Icon }) => {
        const active = tab === id
        return (
          <button
            key={id}
            type="button"
            onClick={() => onTab(id)}
            aria-current={active ? 'page' : undefined}
            className={`flex cursor-pointer items-center justify-center gap-1.5 text-[13px] font-semibold transition-colors duration-150 ${
              docked ? 'mb-2 min-h-13 flex-col rounded-2xl' : 'min-h-10 rounded-full px-4'
            } ${active ? 'bg-sprout-tint text-loam' : 'text-bark hover:bg-inset hover:text-soil'}`}
          >
            <Icon className="size-5" aria-hidden="true" />
            {label}
          </button>
        )
      })}
    </nav>
  )
}
