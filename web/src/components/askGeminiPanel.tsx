import { useEffect, useState } from 'react'
import { Sparkles } from 'lucide-react'
import type { Capture, DataSource } from '../data/types'
import { askAll, type AskAllResult } from '../lib/askGemini'
import { Label, Panel } from './ui'

export type GeminiAnswer = Pick<Capture, 'aiStatus' | 'ai' | 'aiModel'>

const sleep = (ms: number) => new Promise<void>((resolve) => setTimeout(resolve, ms))

/** About how long n asks take: 6 straight away, then one every 10 s, each a few seconds of Gemini. */
const minutesFor = (n: number) => Math.max(1, Math.round((Math.max(0, n - 6) * 10 + n * 3) / 60))

/**
 * Entries only the backup tomato model answered (Gemini wasn't on yet, or didn't answer in time) whose photo is still
 * stored. One button has Gemini read them all; each answer replaces the backup in the log as it lands.
 */
export function AskGeminiPanel({ source, onAnswer }: { source: DataSource; onAnswer: (id: string, answer: GeminiAnswer) => void }) {
  const [ids, setIds] = useState<string[]>([])
  const [progress, setProgress] = useState<{ done: number; total: number } | null>(null)
  const [result, setResult] = useState<AskAllResult | null>(null)

  useEffect(() => {
    let on = true
    source
      .listAskable()
      .then((list) => on && setIds(list))
      .catch(() => {})
    return () => {
      on = false
    }
  }, [source])

  const running = progress !== null && result === null
  if (!ids.length && !result) return null

  async function run() {
    setResult(null)
    setProgress({ done: 0, total: ids.length })
    const r = await askAll(
      ids,
      async (id) => onAnswer(id, await source.askGemini(id)),
      { wait: sleep, onProgress: (done, total) => setProgress({ done, total }) },
    )
    setResult(r)
    try {
      setIds(await source.listAskable())
    } catch {
      // keep the old list: the button still offers what's left
    }
  }

  const n = ids.length
  const reasons = result ? [...new Set(result.failed.map((f) => f.reason))] : []

  return (
    <Panel className="space-y-3">
      <Label icon={Sparkles}>Gemini can still read these</Label>
      {!running && !result && (
        <p className="text-[15px] leading-relaxed">
          {n === 1 ? '1 entry has' : `${n} entries have`} only the backup tomato model’s answer: Gemini wasn’t on yet, or
          didn’t answer in time. {n === 1 ? 'Its photo is' : 'Their photos are'} still stored, so Gemini can read{' '}
          {n === 1 ? 'it' : 'them'} now and {n === 1 ? 'its answer replaces' : 'its answers replace'} the backup.
        </p>
      )}
      {running && progress && (
        <div className="space-y-2" aria-live="polite">
          <p className="text-[15px] font-semibold">
            Asking Gemini · {progress.done} of {progress.total}
          </p>
          <div
            className="h-2.5 overflow-hidden rounded-full bg-inset ring-1 ring-line"
            role="progressbar"
            aria-label="Asking Gemini"
            aria-valuemin={0}
            aria-valuemax={progress.total}
            aria-valuenow={progress.done}
          >
            <div className="h-full rounded-full bg-moss transition-[width] duration-300" style={{ width: `${(100 * progress.done) / Math.max(1, progress.total)}%` }} />
          </div>
          <p className="text-[13px] text-bark">
            Gemini’s pace is 6 a minute, so this takes about {minutesFor(progress.total)} min. Each answer replaces the backup as it lands.
          </p>
        </div>
      )}
      {result && (
        <div className="space-y-1 text-[15px]" aria-live="polite">
          <p className="font-semibold">
            Gemini answered {result.answered} of {progress?.total ?? result.answered + result.failed.length}.
          </p>
          {result.failed.length > 0 && (
            <p className="text-bark">
              {result.failed.length} couldn’t be read: {reasons.slice(0, 2).join(' · ')}
            </p>
          )}
          {result.stopped && <p className="text-terracotta-ink">Stopped: {result.stopped}</p>}
        </div>
      )}
      {n > 0 && !running && (
        <button type="button" onClick={() => void run()} className="clay h-12 cursor-pointer rounded-full bg-moss px-6 font-semibold text-cream">
          {result ? `Ask about the ${n === 1 ? 'last one' : `${n} left`}` : `Ask Gemini about ${n === 1 ? 'it' : `all ${n}`}`}
          {!result && <span className="font-normal opacity-80"> · about {minutesFor(n)} min</span>}
        </button>
      )}
    </Panel>
  )
}
