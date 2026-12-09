import { useEffect, useMemo, useState } from 'react'
import { AlertTriangle, Binary, Check, Download, Flame, FlaskConical, HelpCircle, Map as MapIcon, MapPin, Navigation } from 'lucide-react'
import type { DataSource } from '../data/types'
import type { RoverModel } from '../hooks/useRover'
import { Label, Panel } from '../components/ui'
import { headline } from '../lib/diagnosis'
import { buildFieldMap, cropSeasons, endOfDay, heatStep, parseCell, readingOf, rowName, type CellStat, type FieldMap, type Reading } from '../lib/fieldMap'
import { decodeMap, encodeMap, READING_BYTES } from '../lib/mapCodec'
import { useWholeLog } from './FieldLog'

type View = 'heat' | 'latest'

/** Sequential, one hue, light to dark: share of a cell's checks that found disease. Text colour per step keeps 4.5:1. */
const HEAT = [
  { bg: '#f6e7d9', ink: '#3a3428', label: '0%' },
  { bg: '#ebc6a8', ink: '#3a3428', label: 'under 25%' },
  { bg: '#d39069', ink: '#3a3428', label: '25–50%' },
  { bg: '#a85a35', ink: '#fbf7ef', label: '50–75%' },
  { bg: '#7a3a1f', ink: '#fbf7ef', label: '75% or more' },
] as const

const LATEST = {
  healthy: { cls: 'bg-sprout-tint text-loam', Icon: Check, label: 'Healthy' },
  disease: { cls: 'bg-terracotta text-cream', Icon: AlertTriangle, label: 'Disease' },
  uncertain: { cls: 'bg-ochre text-soil', Icon: HelpCircle, label: 'Unsure: a person must look' },
} as const

const day = (ms: number) => new Date(ms).toLocaleDateString(undefined, { day: 'numeric', month: 'short' })
const pctText = (x: number) => `${Math.round(x * 100)}%`
const where = (c: { row: number; col: number }) => `bed ${rowName(c.row)}, stretch ${c.col}`

function cellLabel(c: CellStat): string {
  if (!c.latest) return `${c.code}: not checked yet`
  const verdict = c.latest.tone === 'disease' ? (c.latest.problem ?? 'disease') : c.latest.tone === 'uncertain' ? 'unsure, needs a person' : 'healthy'
  return `${c.code}, ${where(c)}: disease in ${c.diseased} of ${c.history.length} checks (${pctText(c.heat ?? 0)}). Latest ${day(c.latest.at)}: ${verdict}.`
}

export function FieldMapScreen({ model, source }: { model: RoverModel; source: DataSource }) {
  const all = useWholeLog(source, model.captures, 0)
  const readings = useMemo(() => all.map((c) => readingOf(c)).filter((r): r is Reading => r !== null), [all])
  const unmapped = useMemo(
    () =>
      all.filter((c) => {
        const h = headline(c)
        return !parseCell(c.plantTag) && h.source !== 'pending' && h.tone !== 'none'
      }).length,
    [all],
  )
  // The map is drawn from the stored bytes, not from the captures: what you see is what the binary keeps.
  const bytes = useMemo(() => encodeMap(readings), [readings])
  const stored = useMemo(() => decodeMap(bytes), [bytes])
  const seasons = useMemo(() => cropSeasons(stored), [stored])

  const [crop, setCrop] = useState<string | null>(null)
  const active = crop && seasons.some((s) => s.name === crop) ? crop : (seasons[0]?.name ?? null)
  const patrols = useMemo(() => (active ? buildFieldMap(stored, active).patrols : []), [stored, active])
  const [step, setStep] = useState<number | null>(null) // null = the latest patrol, and follow new ones
  const idx = step === null || step >= patrols.length ? patrols.length - 1 : step
  const asOf = idx >= 0 ? endOfDay(patrols[idx]) : Infinity
  const map = useMemo(() => (active ? buildFieldMap(stored, active, asOf) : null), [stored, active, asOf])
  const [view, setView] = useState<View>('heat')
  const [selected, setSelected] = useState<string | null>(null)
  useEffect(() => {
    setStep(null)
    setSelected(null)
  }, [active])
  const cell = map?.cells.find((c) => c.code === selected) ?? null

  const download = () => {
    const url = URL.createObjectURL(new Blob([bytes as BlobPart], { type: 'application/octet-stream' }))
    const a = document.createElement('a')
    a.href = url
    a.download = `agribot-field-${new Date().toLocaleDateString('en-CA')}.agbm`
    a.click()
    URL.revokeObjectURL(url)
  }

  return (
    <div className="space-y-6">
      <header className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <Label icon={MapIcon}>Field map</Label>
          <h1 className="display mt-1 text-5xl font-semibold leading-none">
            Where the <span className="accent">disease is</span>
          </h1>
          <p className="mt-2 max-w-prose text-[14px] text-bark">
            Each bed is a row; each stretch of the rover's run is a cell. Drawn from saved diagnoses only, never from photos.
          </p>
        </div>
        {map && (
          <p className="text-[15px] text-bark">
            {map.checks} checks · <span className="font-semibold text-terracotta-ink">{map.counts.disease} cells diseased</span> ·{' '}
            <span className="font-semibold text-ochre-deep">{map.counts.uncertain} unsure</span>
          </p>
        )}
      </header>

      {source.kind === 'replay' && (
        <div className="flex gap-3 rounded-2xl bg-ochre/20 p-3.5 ring-1 ring-ochre" role="note">
          <FlaskConical className="mt-0.5 size-5 shrink-0 text-ochre-deep" aria-hidden="true" />
          <div className="text-[14px] leading-relaxed text-soil">
            <p className="font-semibold">Demo season, not field data</p>
            <p>
              PlantVillage lab photos placed on a scripted 4 × 5 grid over four weeks: late blight starts in B2, spreads through beds B and C, is sprayed
              after the day-10 patrol and eases. Every verdict is the real tomato model's, wrong and unsure calls included. With 20 photos per disease, leaves
              repeat rotated or mirrored. Turn Replay off to see the rover's real map.
            </p>
          </div>
        </div>
      )}

      {!map ? (
        <HowToMap unmapped={unmapped} />
      ) : (
        <div className="grid grid-cols-[minmax(0,1fr)] gap-4 lg:grid-cols-[minmax(0,1.35fr)_minmax(0,1fr)]">
          <div className="space-y-4">
            <Panel className="space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-3">
                {seasons.length > 1 ? (
                  <div className="flex flex-wrap gap-2" role="group" aria-label="Crop">
                    {seasons.map((s) => (
                      <button
                        key={s.name}
                        type="button"
                        onClick={() => setCrop(s.name)}
                        aria-pressed={s.name === active}
                        className={`min-h-11 cursor-pointer rounded-full px-4 text-[14px] font-semibold transition-colors duration-150 ${
                          s.name === active ? 'bg-loam text-cream' : 'bg-card text-bark ring-1 ring-line hover:text-soil'
                        }`}
                      >
                        {s.name} <span className="ml-0.5 tabular-nums opacity-70">{s.checks}</span>
                      </button>
                    ))}
                  </div>
                ) : (
                  <p className="text-[14px] font-semibold text-soil">
                    {active} · {day(seasons[0].first)} – {day(seasons[0].last)}
                  </p>
                )}
                <div className="flex gap-1 rounded-full bg-inset p-1" role="group" aria-label="Map view">
                  {(
                    [
                      ['heat', 'Disease heat', Flame],
                      ['latest', 'Latest check', MapPin],
                    ] as const
                  ).map(([id, text, Icon]) => (
                    <button
                      key={id}
                      type="button"
                      onClick={() => setView(id)}
                      aria-pressed={view === id}
                      className={`flex min-h-10 cursor-pointer items-center gap-1.5 rounded-full px-3.5 text-[13px] font-semibold transition-colors duration-150 ${
                        view === id ? 'bg-card text-soil shadow-[0_1px_0_rgb(51_36_26/0.15)]' : 'text-bark hover:text-soil'
                      }`}
                    >
                      <Icon className="size-4" aria-hidden="true" />
                      {text}
                    </button>
                  ))}
                </div>
              </div>

              <Grid map={map} view={view} selected={selected} onSelect={(code) => setSelected(code === selected ? null : code)} />
              <Legend view={view} />

              {patrols.length > 1 && (
                <label className="block">
                  <span className="flex items-baseline justify-between gap-3 text-[13px]">
                    <span className="font-semibold text-soil">As of {day(endOfDay(patrols[idx]))}</span>
                    <span className="text-bark">
                      Patrol {idx + 1} of {patrols.length}
                    </span>
                  </span>
                  <input
                    type="range"
                    min={0}
                    max={patrols.length - 1}
                    value={idx}
                    onChange={(e) => {
                      const v = Number(e.target.value)
                      setStep(v === patrols.length - 1 ? null : v)
                    }}
                    aria-label="Show the field as of this patrol"
                    className="mt-2 w-full cursor-pointer accent-[var(--color-loam)]"
                  />
                </label>
              )}
            </Panel>
            {unmapped > 0 && (
              <p className="rounded-2xl bg-card px-4 py-3 text-[13px] text-bark ring-1 ring-line">
                {unmapped} {unmapped === 1 ? 'check has' : 'checks have'} no grid cell in its bed tag, so {unmapped === 1 ? "it isn't" : "they aren't"} on the
                map. Set the bed tag on Live to a cell like <span className="font-mono font-semibold text-soil">B3</span> before a run.
              </p>
            )}
          </div>

          <div className="space-y-4">
            {cell ? <CellDetail cell={cell} model={model} onClose={() => setSelected(null)} /> : <Hotspots map={map} onSelect={setSelected} />}
            <NeedsPerson map={map} onSelect={setSelected} />
            <Panel>
              <Label icon={Binary}>Stored as data, not photos</Label>
              <p className="display mt-2 text-[1.7rem] font-semibold leading-tight text-loam">{bytes.length.toLocaleString()} bytes</p>
              <p className="mt-1 text-[14px] text-bark">
                {stored.length} checks at {READING_BYTES} bytes each, in one binary field map (.agbm). A single rover photo is tens of thousands of bytes.
              </p>
              <button
                type="button"
                onClick={download}
                className="mt-3 inline-flex min-h-11 cursor-pointer items-center gap-2 rounded-full bg-card px-4 text-[14px] font-semibold text-soil ring-1 ring-line hover:bg-inset"
              >
                <Download className="size-4" aria-hidden="true" />
                Download the map file
              </button>
            </Panel>
          </div>
        </div>
      )}
    </div>
  )
}

function Grid({ map, view, selected, onSelect }: { map: FieldMap; view: View; selected: string | null; onSelect: (code: string) => void }) {
  const cols = Array.from({ length: map.cols }, (_, i) => i + 1)
  return (
    <div className="overflow-x-auto">
      <table className="w-full border-separate border-spacing-1.5" aria-label={`Field map, ${map.crop}`}>
        <thead>
          <tr>
            <th scope="col" className="w-7">
              <span className="sr-only">Bed</span>
            </th>
            {cols.map((c) => (
              <th key={c} scope="col" className="text-[11px] font-semibold tracking-[0.08em] text-bark">
                {c}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {Array.from({ length: map.rows }, (_, row) => (
            <tr key={row}>
              <th scope="row" className="display text-lg font-semibold text-bark">
                {rowName(row)}
              </th>
              {cols.map((col) => {
                const c = map.cells[row * map.cols + (col - 1)]
                return (
                  <td key={col} className="p-0">
                    <CellButton cell={c} view={view} selected={c.code === selected} onClick={() => onSelect(c.code)} />
                  </td>
                )
              })}
            </tr>
          ))}
        </tbody>
      </table>
      <p className="mt-1 text-right text-[11px] tracking-[0.08em] text-bark">Stretches along each bed →</p>
    </div>
  )
}

function CellButton({ cell: c, view, selected, onClick }: { cell: CellStat; view: View; selected: boolean; onClick: () => void }) {
  const ring = selected ? 'ring-[3px] ring-soil ring-offset-2 ring-offset-card' : ''
  const base = `relative grid aspect-square w-full min-w-11 cursor-pointer place-items-center rounded-xl text-[14px] font-semibold tabular-nums transition-transform duration-150 hover:scale-[1.04] ${ring}`
  if (!c.latest) {
    return (
      <button type="button" onClick={onClick} aria-label={cellLabel(c)} className={`${base} border-[1.5px] border-dashed border-line bg-paper text-bark/60`}>
        —
      </button>
    )
  }
  // On phones the cells are ~60 px, so the pin shrinks into the corner and the number drops a little to clear it.
  const pin = c.latest.tone === 'uncertain' && (
    <span className="absolute right-0.5 top-0.5 grid size-4 place-items-center rounded-full bg-soil text-cream sm:right-1 sm:top-1 sm:size-5" aria-hidden="true">
      <MapPin className="size-2.5 sm:size-3" />
    </span>
  )
  if (view === 'heat') {
    const s = HEAT[heatStep(c.heat ?? 0)]
    return (
      <button type="button" onClick={onClick} aria-label={cellLabel(c)} className={`${base} ${pin ? 'pt-3 sm:pt-0' : ''}`} style={{ background: s.bg, color: s.ink }}>
        {pctText(c.heat ?? 0)}
        {pin}
      </button>
    )
  }
  const L = LATEST[c.latest.tone]
  return (
    <button type="button" onClick={onClick} aria-label={cellLabel(c)} className={`${base} ${L.cls}`}>
      <L.Icon className="size-5" aria-hidden="true" />
    </button>
  )
}

function Legend({ view }: { view: View }) {
  const blank = (
    <li className="flex items-center gap-1.5">
      <span className="size-4 rounded-md border-[1.5px] border-dashed border-line bg-paper" aria-hidden="true" />
      Not checked
    </li>
  )
  const pin = (
    <li className="flex items-center gap-1.5">
      <span className="grid size-4 place-items-center rounded-full bg-soil text-cream" aria-hidden="true">
        <MapPin className="size-2.5" />
      </span>
      Unsure: walk there and look
    </li>
  )
  if (view === 'heat') {
    return (
      <div>
        <p className="text-[12px] font-semibold text-soil">Share of each cell's checks that found disease</p>
        <ul className="mt-1.5 flex flex-wrap gap-x-4 gap-y-1.5 text-[12px] text-bark">
          {HEAT.map((s) => (
            <li key={s.label} className="flex items-center gap-1.5">
              <span className="size-4 rounded-md" style={{ background: s.bg }} aria-hidden="true" />
              {s.label}
            </li>
          ))}
          {blank}
          {pin}
        </ul>
      </div>
    )
  }
  return (
    <ul className="flex flex-wrap gap-x-4 gap-y-1.5 text-[12px] text-bark">
      {(Object.keys(LATEST) as (keyof typeof LATEST)[]).map((k) => {
        const L = LATEST[k]
        return (
          <li key={k} className="flex items-center gap-1.5">
            <span className={`grid size-4 place-items-center rounded-md ${L.cls}`} aria-hidden="true">
              <L.Icon className="size-3" />
            </span>
            {L.label}
          </li>
        )
      })}
      {blank}
    </ul>
  )
}

const TONE_DOT = { healthy: 'bg-sprout', disease: 'bg-terracotta', uncertain: 'bg-ochre' } as const
const TONE_WORD = { healthy: 'healthy', disease: 'disease', uncertain: 'unsure' } as const

function CellDetail({ cell: c, model, onClose }: { cell: CellStat; model: RoverModel; onClose: () => void }) {
  const [sent, setSent] = useState(false)
  useEffect(() => setSent(false), [c.code])
  const tag = model.rover?.state.plantTag ?? null
  const here = parseCell(tag)?.code === c.code
  return (
    <Panel className="space-y-3">
      <div className="flex items-start justify-between gap-3">
        <div>
          <Label icon={MapPin}>Cell {c.code}</Label>
          <h2 className="display mt-1 text-[1.8rem] font-semibold leading-tight text-loam first-letter:uppercase">{where(c)}</h2>
        </div>
        <button type="button" onClick={onClose} className="min-h-10 cursor-pointer rounded-full px-3 text-[13px] font-semibold text-bark hover:bg-inset hover:text-soil">
          All cells
        </button>
      </div>
      {!c.latest ? (
        <p className="text-[14px] text-bark">Not checked yet in this season.</p>
      ) : (
        <>
          <p className="text-[15px] text-soil">
            Disease in{' '}
            <span className="font-semibold">
              {c.diseased} of {c.history.length}
            </span>{' '}
            checks ({pctText(c.heat ?? 0)}). Latest, {day(c.latest.at)}:{' '}
            <span className="font-semibold">{c.latest.tone === 'disease' ? (c.latest.problem ?? 'disease') : TONE_WORD[c.latest.tone]}</span>
            {c.latest.severity ? ` (${c.latest.severity})` : ''}.
          </p>
          <div>
            <p className="text-[12px] font-semibold text-bark">Every check, oldest first</p>
            <ol className="mt-1.5 flex flex-wrap gap-1.5">
              {c.history.map((r, i) => (
                <li key={i} className="flex flex-col items-center gap-0.5">
                  <span className={`size-6 rounded-md ${TONE_DOT[r.tone]}`} title={`${day(r.at)}: ${r.problem ?? TONE_WORD[r.tone]}`} />
                  <span className="text-[10px] tabular-nums text-bark">{day(r.at)}</span>
                  <span className="sr-only">{r.problem ?? TONE_WORD[r.tone]}</span>
                </li>
              ))}
            </ol>
          </div>
          {c.problems.length > 0 && <p className="text-[13px] text-bark">Seen here: {c.problems.join(' · ')}</p>}
          {c.latest.tone === 'uncertain' && (
            <p className="rounded-2xl bg-ochre/20 px-3 py-2 text-[14px] text-soil ring-1 ring-ochre">
              The AI wasn't sure. Walk to {c.code} ({where(c)}) and look at the plants yourself.
            </p>
          )}
        </>
      )}
      {model.rover && (
        <button
          type="button"
          disabled={here}
          onClick={() => {
            void model.updateControls({ plantTag: c.code })
            setSent(true)
          }}
          className="inline-flex min-h-11 cursor-pointer items-center gap-2 rounded-full bg-loam px-4 text-[14px] font-semibold text-cream disabled:cursor-default disabled:bg-inset disabled:text-bark"
        >
          <Navigation className="size-4" aria-hidden="true" />
          {here ? `Rover is tagging ${c.code}` : `Scan ${c.code} next`}
        </button>
      )}
      {sent && !here && <p className="text-[13px] text-bark">Setting the bed tag to {c.code}…</p>}
      {here && <p className="text-[13px] text-bark">Drive to {where(c)}: every capture now lands on {c.code}.</p>}
    </Panel>
  )
}

function Hotspots({ map, onSelect }: { map: FieldMap; onSelect: (code: string) => void }) {
  return (
    <Panel>
      <Label icon={Flame}>Hotspots · {map.crop}</Label>
      {map.hotspots.length === 0 ? (
        <p className="mt-2 text-[14px] text-bark">No disease found on this map yet.</p>
      ) : (
        <ul className="mt-3 space-y-3">
          {map.hotspots.map((c) => (
            <li key={c.code}>
              <button type="button" onClick={() => onSelect(c.code)} className="w-full cursor-pointer text-left">
                <span className="flex items-baseline justify-between gap-3">
                  <span className="text-[14px] font-semibold text-soil">
                    <span className="font-mono">{c.code}</span> <span className="font-normal text-bark">· {where(c)}</span>
                  </span>
                  <span className="shrink-0 text-[13px] text-bark">
                    {c.diseased} of {c.history.length} diseased
                  </span>
                </span>
                <span className="mt-1 block h-1.5 rounded-full bg-inset" aria-hidden="true">
                  <span className="block h-full rounded-full bg-terracotta" style={{ width: pctText(c.heat ?? 0) }} />
                </span>
                {c.problems.length > 0 && <span className="mt-1 block text-[12px] text-bark">{c.problems.join(' · ')}</span>}
              </button>
            </li>
          ))}
        </ul>
      )}
    </Panel>
  )
}

function NeedsPerson({ map, onSelect }: { map: FieldMap; onSelect: (code: string) => void }) {
  return (
    <Panel>
      <Label icon={HelpCircle}>Needs a person</Label>
      {map.unsure.length === 0 ? (
        <p className="mt-2 text-[14px] text-bark">No unsure cells on this patrol. Nothing to walk out and check.</p>
      ) : (
        <>
          <p className="mt-2 text-[14px] text-bark">The AI wasn't sure on its latest check here. Walk to each cell and look.</p>
          <ul className="mt-2 flex flex-wrap gap-2">
            {map.unsure.map((c) => (
              <li key={c.code}>
                <button
                  type="button"
                  onClick={() => onSelect(c.code)}
                  className="inline-flex min-h-11 cursor-pointer items-center gap-1.5 rounded-full bg-ochre/25 px-3.5 text-[14px] font-semibold text-soil ring-1 ring-ochre hover:bg-ochre/40"
                >
                  <MapPin className="size-4 text-ochre-deep" aria-hidden="true" />
                  {c.code} <span className="font-normal text-bark">· {where(c)}</span>
                </button>
              </li>
            ))}
          </ul>
        </>
      )}
    </Panel>
  )
}

function HowToMap({ unmapped }: { unmapped: number }) {
  return (
    <Panel className="space-y-3">
      <p className="accent text-xl text-bark">Nothing on the map yet.</p>
      <ol className="list-decimal space-y-1.5 pl-5 text-[15px] text-soil">
        <li>Give each bed a letter (A, B, C…) and cut the rover's run along it into stretches 1, 2, 3…</li>
        <li>
          On Live, set the bed tag to the cell you're scanning, like <span className="font-mono font-semibold">B3</span>.
        </li>
        <li>Capture or patrol as usual: every check lands in that cell, and the heat map fills in.</li>
      </ol>
      {unmapped > 0 && (
        <p className="text-[13px] text-bark">
          {unmapped} earlier {unmapped === 1 ? 'check has' : 'checks have'} a bed tag with no cell code, so {unmapped === 1 ? 'it stays' : 'they stay'} in the
          field log only.
        </p>
      )}
    </Panel>
  )
}
