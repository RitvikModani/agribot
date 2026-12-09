import { useId, useState } from 'react'
import { Check, Clock, Crosshair, HelpCircle, MapPin } from 'lucide-react'
import type { DataSource, FieldInfo, ScanInfo } from '../data/types'
import type { AgbmMap, AgbmPin } from '../lib/agbm'
import { REASON_TEXT, cellCode, cropName, diseaseName, placeOf, type PinVerdict } from '../lib/fieldGrid'
import { useAgbm, useFieldMaps } from '../hooks/useFieldMaps'
import { Label, Panel } from './ui'

export const when = (unix: number) =>
  new Date(unix * 1000).toLocaleString(undefined, { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' })

/** Healthy, or diseased with which of this crop's diseases. Nothing else can be saved. */
export function PinResolver({ map, pin, onResolve }: { map: AgbmMap; pin: AgbmPin; onResolve: (v: PinVerdict) => Promise<void> }) {
  const [mode, setMode] = useState<'ask' | 'diseased'>('ask')
  const [label, setLabel] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const id = useId()
  const save = async (status: 'healthy' | 'diseased') => {
    setBusy(true)
    setError(null)
    try {
      await onResolve({ row: pin.row, col: pin.col, status, label: status === 'diseased' ? label : null, at: Math.floor(Date.now() / 1000) })
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e))
    } finally {
      setBusy(false)
    }
  }
  const button = 'inline-flex min-h-11 cursor-pointer items-center gap-1.5 rounded-full px-4 text-[14px] font-semibold disabled:cursor-default disabled:opacity-60'
  return (
    <div className="space-y-2">
      {mode === 'ask' ? (
        <div className="flex flex-wrap gap-2">
          <button type="button" disabled={busy} onClick={() => void save('healthy')} className={`${button} bg-sprout-tint text-loam ring-1 ring-sprout/50 hover:bg-sprout/30`}>
            <Check className="size-4" aria-hidden="true" /> It’s healthy
          </button>
          <button type="button" disabled={busy} onClick={() => setMode('diseased')} className={`${button} bg-terracotta text-cream hover:bg-terracotta-ink`}>
            It’s diseased…
          </button>
        </div>
      ) : (
        <div className="flex flex-wrap items-end gap-2">
          <label htmlFor={id} className="min-w-0 flex-1 text-[12px] font-semibold text-bark">
            Which {cropName(map.crop).toLowerCase()} disease?
            <select
              id={id}
              value={label}
              onChange={(e) => setLabel(e.target.value)}
              className="mt-1 block min-h-11 w-full cursor-pointer rounded-xl bg-card px-3 text-[14px] font-normal text-soil ring-1 ring-line"
            >
              <option value="">Choose…</option>
              {map.diseases.map((d) => (
                <option key={d} value={d}>
                  {diseaseName(d)}
                </option>
              ))}
            </select>
          </label>
          <button type="button" disabled={busy || !label} onClick={() => void save('diseased')} className={`${button} bg-terracotta text-cream hover:bg-terracotta-ink`}>
            Save
          </button>
          <button type="button" disabled={busy} onClick={() => setMode('ask')} className={`${button} text-bark hover:bg-inset`}>
            Back
          </button>
        </div>
      )}
      {error && (
        <p role="alert" className="text-[13px] font-semibold text-terracotta-ink">
          {error}
        </p>
      )}
    </div>
  )
}

/** The scan's unsure pins: where to walk, why the AI wasn't sure, and a person's answer. */
export function PinList({
  map,
  readOnly,
  onResolve,
  onShow,
  showLabel = 'Show on map',
}: {
  map: AgbmMap
  readOnly: boolean
  onResolve: (v: PinVerdict) => Promise<void>
  onShow?: (pin: AgbmPin) => void
  showLabel?: string
}) {
  const open = map.pins.filter((p) => !p.resolution)
  const done = map.pins.filter((p) => p.resolution)
  return (
    <div className="space-y-3">
      {open.length === 0 ? (
        <p className="text-[14px] text-bark">No unsure grids on this scan. Nothing to walk out and check.</p>
      ) : (
        <ul className="space-y-3">
          {open.map((p) => (
            <li key={`${p.row}-${p.col}`} className="rounded-2xl bg-ochre/12 p-3 ring-1 ring-ochre/60">
              <div className="flex items-start gap-2.5">
                <MapPin className="mt-0.5 size-6 shrink-0 fill-[#f2b01e] text-soil" aria-hidden="true" />
                <div className="min-w-0 flex-1">
                  <p className="text-[15px] font-semibold text-soil">
                    Grid <span className="font-mono">{cellCode(p.row, p.col)}</span> · {REASON_TEXT[p.reason]}
                  </p>
                  <p className="mt-0.5 flex flex-wrap gap-x-3 text-[12px] text-bark">
                    <span className="inline-flex items-center gap-1">
                      <Crosshair className="size-3.5" aria-hidden="true" />
                      {placeOf(p)}
                    </span>
                    <span className="inline-flex items-center gap-1">
                      <Clock className="size-3.5" aria-hidden="true" />
                      {when(p.at)}
                    </span>
                    {onShow && (
                      <button
                        type="button"
                        onClick={() => onShow(p)}
                        className="inline-flex min-h-6 cursor-pointer items-center gap-1 font-semibold text-moss underline-offset-2 hover:underline"
                      >
                        <MapPin className="size-3.5" aria-hidden="true" />
                        {showLabel}
                      </button>
                    )}
                  </p>
                </div>
              </div>
              {!readOnly && (
                <div className="mt-2.5 pl-8">
                  <PinResolver map={map} pin={p} onResolve={onResolve} />
                </div>
              )}
            </li>
          ))}
        </ul>
      )}
      {done.length > 0 && (
        <details className="group">
          <summary className="min-h-10 cursor-pointer text-[13px] font-semibold text-bark">Checked by a person · {done.length}</summary>
          <ul className="mt-1 space-y-1.5">
            {done.map((p) => (
              <li key={`${p.row}-${p.col}`} className="flex items-center gap-2 text-[13px] text-soil">
                <span className="grid size-5 shrink-0 place-items-center rounded-full bg-soil text-cream" aria-hidden="true">
                  <Check className="size-3" />
                </span>
                <span className="font-mono font-semibold">{cellCode(p.row, p.col)}</span>
                {p.resolution === 'diseased' && p.resolvedLabel ? diseaseName(p.resolvedLabel) : 'Healthy'}
                <span className="text-bark">· was “{REASON_TEXT[p.reason].toLowerCase()}” · {when(p.resolvedAt)}</span>
              </li>
            ))}
          </ul>
        </details>
      )}
    </div>
  )
}

/** One field's growing season: the open pins on its latest finished scan. */
function SeasonPins({ source, field, scan, crop, many }: { source: DataSource; field: FieldInfo; scan: ScanInfo; crop: string; many: boolean }) {
  const { store, rev } = useFieldMaps(source)
  const { map, error } = useAgbm(store, scan, rev)
  if (error) return <p className="text-[13px] font-semibold text-terracotta-ink">Couldn’t read {field.name}’s map: {error}</p>
  if (!map) return <p className="text-[13px] text-bark">Reading {field.name}’s latest scan…</p>
  return (
    <div className="space-y-2">
      {many && (
        <p className="text-[13px] font-semibold text-soil">
          {field.name} · {cropName(crop)}
        </p>
      )}
      <PinList
        map={map}
        readOnly={false}
        onResolve={(v) => store.resolve(scan, v)}
        onShow={(p) => {
          window.location.hash = `#/map/${cellCode(p.row, p.col)}`
        }}
        showLabel="Find on map"
      />
    </div>
  )
}

/** The Field Log's list of grids the AI couldn't call: walk there, look, answer. */
export function FieldPins({ source }: { source: DataSource }) {
  const { index } = useFieldMaps(source)
  if (!index) return null
  const growing = index.seasons
    .filter((s) => !s.endedAt)
    .flatMap((s) => {
      const field = index.fields.find((f) => f.id === s.fieldId)
      const scan = index.scans.filter((x) => x.seasonId === s.id && x.mapPath).sort((a, b) => a.seq - b.seq).at(-1)
      return field && scan ? [{ season: s, field, scan }] : []
    })
  if (!growing.length) return null
  return (
    <section aria-labelledby="pins-title" className="space-y-3">
      <div>
        <Label icon={HelpCircle}>From the latest field scan{index.demo ? ' · simulated demo field' : ''}</Label>
        <h2 id="pins-title" className="display mt-1 text-[2.1rem] font-semibold leading-none text-loam">
          Needs a <span className="accent">person</span>
        </h2>
        <p className="mt-1.5 max-w-prose text-[13px] text-bark">
          Grids where the AI wouldn’t guess: the photo was too dark or blurry, two diseases were too close to call, or the plant wasn’t this
          season’s crop. Each pin has its grid, where it is and when. Look, then answer: the field map updates.
        </p>
      </div>
      <Panel className="space-y-5">
        {growing.map((g) => (
          <SeasonPins key={g.season.id} source={source} field={g.field} scan={g.scan} crop={g.season.crop} many={growing.length > 1} />
        ))}
      </Panel>
    </section>
  )
}
