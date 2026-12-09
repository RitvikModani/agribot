import { useEffect, useMemo, useRef, useState } from 'react'
import { Archive, FlaskConical, Grid3x3, HelpCircle, Map as MapIcon, MapPin, X } from 'lucide-react'
import type { DataSource, FieldInfo, ScanInfo, SeasonInfo } from '../data/types'
import type { RoverModel } from '../hooks/useRover'
import { useAgbm, useFieldMaps, useSeasonMaps } from '../hooks/useFieldMaps'
import type { AgbmCell, AgbmMap } from '../lib/agbm'
import { REASON_TEXT, cellCode, cellHistory, cropName, diseaseName, toLatLng, trendRows, type PinVerdict } from '../lib/fieldGrid'
import { PHOTO_KEEP_DAYS } from '../lib/photos'
import { Label, Panel } from '../components/ui'
import { FieldCanvas, MapLegend, STATUS_TEXT, extentOf } from '../components/fieldCanvas'
import { PinList, PinResolver, when } from '../components/pins'
import { HistoryStrip, Trends, type CompareChoice } from '../components/fieldTrends'
import { FieldSetup, ScanControls } from '../components/fieldSetup'

const REPLAY_NOTE = 'Replay shows a simulated demo field. Connect the rover (turn Replay off) to change fields or run scans.'

const month = (iso: string) =>
  new Date(iso).toLocaleDateString(undefined, {
    month: 'short',
    year: 'numeric',
  })
const dayOf = (iso: string) =>
  new Date(iso).toLocaleDateString(undefined, {
    day: 'numeric',
    month: 'short',
  })
export const seasonLabel = (s: SeasonInfo) =>
  `${cropName(s.crop)} · ${s.endedAt ? `${month(s.startedAt)} – ${month(s.endedAt)}` : `since ${dayOf(s.startedAt)}`}`

/** "#/map/B3" -> the grid to open. */
function cellFromHash(): { row: number; col: number } | null {
  const m = window.location.hash.match(/^#\/map\/([A-Z]+)(\d+)$/)
  if (!m) return null
  const row = [...m[1]].reduce((n, ch) => n * 26 + (ch.charCodeAt(0) - 64), 0) - 1
  return { row, col: Number(m[2]) - 1 }
}

function Select<T extends { id: string }>({
  label,
  items,
  value,
  onChange,
  text,
}: {
  label: string
  items: T[]
  value: string | undefined
  onChange: (id: string) => void
  text: (t: T) => string
}) {
  return (
    <label className="block min-w-0 text-[12px] font-semibold text-bark">
      {label}
      <select
        value={value}
        onChange={(e) => onChange(e.target.value)}
        disabled={items.length < 2}
        className="mt-1 block min-h-11 w-full cursor-pointer rounded-xl bg-card px-3 text-[14px] font-normal text-soil ring-1 ring-line disabled:cursor-default"
      >
        {items.map((t) => (
          <option key={t.id} value={t.id}>
            {text(t)}
          </option>
        ))}
      </select>
    </label>
  )
}

export function FieldMapScreen({ model, source }: { model: RoverModel; source: DataSource }) {
  const { store, index, error, rev } = useFieldMaps(source)
  const [fieldId, setFieldId] = useState<string | null>(null)
  const [seasonId, setSeasonId] = useState<string | null>(null)
  const [scanId, setScanId] = useState<string | null>(null)
  const [selected, setSelected] = useState<{ row: number; col: number } | null>(cellFromHash)
  const [showGrid, setShowGrid] = useState(true)
  const mapRef = useRef<HTMLDivElement>(null)
  const cellRef = useRef<HTMLDivElement>(null)
  const readOnly = source.kind === 'replay' ? REPLAY_NOTE : null

  const field: FieldInfo | null = index?.fields.find((f) => f.id === fieldId) ?? index?.fields[0] ?? null
  const seasons = useMemo(
    () =>
      (index?.seasons ?? [])
        .filter((s) => s.fieldId === field?.id)
        .sort((a, b) => Number(!!a.endedAt) - Number(!!b.endedAt) || b.startedAt.localeCompare(a.startedAt)),
    [index, field?.id],
  )
  const season = seasons.find((s) => s.id === seasonId) ?? seasons[0] ?? null
  const scans = useMemo(() => (index?.scans ?? []).filter((s) => s.seasonId === season?.id).sort((a, b) => a.seq - b.seq), [index, season?.id])
  const mapped = scans.filter((s) => s.mapPath)
  const scan: ScanInfo | null = mapped.find((s) => s.id === scanId) ?? mapped.at(-1) ?? null
  const open = scans.find((s) => !s.finishedAt) ?? null
  const archived = !!season?.endedAt
  const { map, error: mapError, loading } = useAgbm(store, scan, rev)
  const upTo = useMemo(() => mapped.filter((s) => scan && s.seq <= scan.seq), [mapped, scan])
  const seasonMaps = useSeasonMaps(store, upTo, rev)

  // Seasons of the same crop only: trends and comparisons never mix crops.
  const compare = useMemo<CompareChoice[]>(() => {
    if (!index || !season) return []
    return index.seasons
      .filter((s) => s.crop === season.crop && s.id !== season.id)
      .flatMap((s) => {
        const last = index.scans
          .filter((x) => x.seasonId === s.id && x.mapPath)
          .sort((a, b) => a.seq - b.seq)
          .at(-1)
        const f = index.fields.find((x) => x.id === s.fieldId)
        return last
          ? [
              {
                id: s.id,
                label: `${seasonLabel(s)}${f && f.id !== season.fieldId ? ` · ${f.name}` : ''}`,
                load: () => store.load(last),
              },
            ]
          : []
      })
  }, [index, season, store])

  useEffect(() => {
    if (map && selected && (selected.row >= map.rows || selected.col >= map.cols)) setSelected(null)
  }, [map, selected])

  const pick = (row: number, col: number) => {
    setSelected((s) => (s && s.row === row && s.col === col ? null : { row, col }))
    // On a phone the grid's details sit under the map: bring them up so the tap visibly does something.
    if (window.matchMedia('(max-width: 1023px)').matches) {
      requestAnimationFrame(() =>
        cellRef.current?.scrollIntoView({
          behavior: 'smooth',
          block: 'nearest',
        }),
      )
    }
  }
  const showOnMap = (row: number, col: number) => {
    setSelected({ row, col })
    mapRef.current?.scrollIntoView({ behavior: 'smooth', block: 'center' })
  }
  const resolve = async (v: PinVerdict) => {
    if (scan) await store.resolve(scan, v)
  }
  const after = async (p: Promise<unknown>) => {
    await p
    await store.reload()
  }

  const cell = map && selected ? map.cells[selected.row * map.cols + selected.col] : null
  const extent = map ? extentOf(map, field) : null
  const openPins = map ? map.pins.filter((p) => !p.resolution).length : 0
  const counts = map
    ? map.cells.reduce((c, x) => ({ ...c, [x.status]: c[x.status] + 1 }), {
        unscanned: 0,
        healthy: 0,
        diseased: 0,
        unsure: 0,
      } as Record<AgbmCell['status'], number>)
    : null

  return (
    <div className="space-y-6">
      <header className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <Label icon={MapIcon}>Field map</Label>
          <h1 className="display mt-1 text-5xl font-semibold leading-none">
            Where the <span className="accent">disease is</span>
          </h1>
          <p className="mt-2 max-w-prose text-[14px] text-bark">
            The whole field in {map ? `${map.cellM} m` : '2 m'} grids, from the rover’s scans. Photos are deleted {PHOTO_KEEP_DAYS} days after they’re taken:
            this map keeps what they showed.
          </p>
        </div>
        {counts && map && (
          <p className="text-[15px] text-bark">
            {map.rows * map.cols - counts.unscanned} of {map.rows * map.cols} grids scanned ·{' '}
            <span className="font-semibold text-terracotta-ink">{counts.diseased} diseased</span> ·{' '}
            <span className="font-semibold text-ochre-deep">{openPins} unsure</span>
          </p>
        )}
      </header>

      {index?.demo && (
        <div className="flex gap-3 rounded-2xl bg-ochre/20 p-3.5 ring-1 ring-ochre" role="note">
          <FlaskConical className="mt-0.5 size-5 shrink-0 text-ochre-deep" aria-hidden="true" />
          <div className="text-[14px] leading-relaxed text-soil">
            <p className="font-semibold">Simulated demo field, not rover data</p>
            <p>
              A made-up 40 × 24 m plot run through the real pipeline: the coverage path, dead reckoning with row-end re-anchoring, the unsure rules and the
              .agbm map file. Disease patches spread scan to scan; a shaded corner gives dark frames; a stray potato plant gives wrong-crop pins. Turn Replay
              off to see your own field.
            </p>
          </div>
        </div>
      )}

      {error && (
        <p role="alert" className="rounded-2xl bg-terracotta/10 px-4 py-2 text-sm font-semibold text-terracotta-ink ring-1 ring-terracotta/40">
          Couldn’t read the field maps: {error}
        </p>
      )}
      {!index && !error && <p className="display text-xl italic text-bark">Opening the field map…</p>}

      {index && !field && (
        <div className="max-w-2xl space-y-3">
          <p className="accent text-xl text-bark">No field yet. Measure it, then set it up here: the grid follows.</p>
          <FieldSetup field={null} season={null} readOnly={readOnly} onSaveField={(f) => after(source.saveField(f))} onStartSeason={async () => {}} />
        </div>
      )}

      {field && (
        <Panel className="grid grid-cols-1 gap-3 sm:grid-cols-3">
          <Select
            label="Field"
            items={index!.fields}
            value={field.id}
            onChange={(id) => {
              setFieldId(id)
              setSeasonId(null)
              setScanId(null)
              setSelected(null)
            }}
            text={(f) => f.name}
          />
          <Select
            label="Crop (season)"
            items={seasons}
            value={season?.id}
            onChange={(id) => {
              setSeasonId(id)
              setScanId(null)
              setSelected(null)
            }}
            text={(s) => `${seasonLabel(s)}${s.endedAt ? ' · archived' : ' · now'}`}
          />
          <Select
            label="Scan"
            items={[...mapped].reverse()}
            value={scan?.id}
            onChange={(id) => setScanId(id)}
            text={(s) => `Scan ${s.seq + 1} · ${dayOf(s.startedAt)}${s.id === mapped.at(-1)?.id ? ' · latest' : ''}`}
          />
        </Panel>
      )}

      {archived && season && (
        <div className="flex gap-3 rounded-2xl bg-inset p-3.5 ring-1 ring-line" role="note">
          <Archive className="mt-0.5 size-5 shrink-0 text-bark" aria-hidden="true" />
          <p className="text-[14px] text-soil">
            <span className="font-semibold">Past crop, read only.</span> {seasonLabel(season)} is archived: its pins can’t be changed, and it compares only with
            other {cropName(season.crop).toLowerCase()} seasons.
          </p>
        </div>
      )}

      {field && season && !scan && (
        <Panel>
          <p className="accent text-xl text-bark">No finished scan of {cropName(season.crop).toLowerCase()} yet.</p>
          <p className="mt-1 text-[14px] text-bark">Start a scan below and finish it: its map appears here.</p>
        </Panel>
      )}

      {(mapError || (loading && !map)) && scan && (
        <p className={mapError ? 'font-semibold text-terracotta-ink' : 'display text-lg italic text-bark'} role={mapError ? 'alert' : undefined}>
          {mapError ? `Couldn’t open this scan’s map: ${mapError}` : `Fetching scan ${scan.seq + 1}’s map file…`}
        </p>
      )}

      {map && extent && season && scan && (
        // Phone: map, the tapped grid, pins, scan controls. Desktop: map and scan controls left, grid and pins right.
        <div className="flex flex-col gap-4 lg:grid lg:grid-cols-[minmax(0,1.6fr)_minmax(0,1fr)] lg:items-start">
          <div className="contents lg:block lg:space-y-4">
            <div ref={mapRef} className="order-1">
              <Panel className="space-y-4">
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <p className="text-[14px] text-soil">
                    <span className="font-semibold">
                      {cropName(map.crop)} · scan {scan.seq + 1}
                    </span>{' '}
                    · {dayOf(scan.startedAt)} · {extent.lengthM} × {extent.widthM} m · {map.cellM} m grids
                  </p>
                  <button
                    type="button"
                    aria-pressed={showGrid}
                    onClick={() => setShowGrid((g) => !g)}
                    className={`inline-flex min-h-10 cursor-pointer items-center gap-1.5 rounded-full px-3.5 text-[13px] font-semibold transition-colors ${
                      showGrid ? 'bg-loam text-cream' : 'bg-card text-bark ring-1 ring-line hover:text-soil'
                    }`}
                  >
                    <Grid3x3 className="size-4" aria-hidden="true" /> Grid {showGrid ? 'on' : 'off'}
                  </button>
                </div>
                <FieldCanvas
                  map={map}
                  lengthM={extent.lengthM}
                  widthM={extent.widthM}
                  rowSpacingM={field?.rowSpacingM ?? 1}
                  showGrid={showGrid}
                  selected={selected}
                  onSelect={pick}
                />
                <MapLegend />
                <p className="text-[12px] text-bark">
                  Map file: {(scan.mapBytes ?? 0).toLocaleString()} bytes for {map.rows * map.cols} grids, fetched when you opened this tab and kept by version{' '}
                  <span className="font-mono">{scan.mapVersion?.slice(0, 8)}</span>.
                </p>
              </Panel>
            </div>
            {!archived && (
              <div className="order-4">
                <ScanControls
                  season={season}
                  open={open}
                  deviceId={model.rover?.device.id ?? null}
                  readOnly={readOnly}
                  onStart={() => after(source.startScan(season.id, model.rover!.device.id))}
                  onRowEnd={(s) => after(source.markRowEnd(s.id))}
                  onFinish={(s) => after(source.finishScan(s.id))}
                />
              </div>
            )}
          </div>

          <div className="contents lg:block lg:space-y-4">
            <div ref={cellRef} className="order-2 scroll-mt-4">
              {cell ? (
                <CellPanel map={map} cell={cell} seasonMaps={seasonMaps} archived={archived} onResolve={resolve} onClose={() => setSelected(null)} />
              ) : (
                <Panel>
                  <Label icon={MapPin}>A grid</Label>
                  <p className="mt-2 text-[14px] text-bark">Tap any grid on the map for its counts, its disease and how it changed this season.</p>
                </Panel>
              )}
            </div>
            <div className="order-3">
              <Panel>
                <Label icon={HelpCircle}>
                  {archived ? 'Never checked' : 'Needs a person'} · {openPins}
                </Label>
                <p className="mt-1 text-[12px] text-bark">
                  {archived
                    ? 'The AI wasn’t sure here and nobody checked before this crop ended. Archived: these stay as they were.'
                    : 'The AI wasn’t sure here. Walk to each pin, look, and say what you saw: the grid updates.'}
                </p>
                <div className="mt-3">
                  <PinList map={map} readOnly={archived} onResolve={resolve} onShow={(p) => showOnMap(p.row, p.col)} />
                </div>
              </Panel>
            </div>
          </div>
        </div>
      )}

      {field && season && !scan && !archived && (
        <ScanControls
          season={season}
          open={open}
          deviceId={model.rover?.device.id ?? null}
          readOnly={readOnly}
          onStart={() => after(source.startScan(season.id, model.rover!.device.id))}
          onRowEnd={(s) => after(source.markRowEnd(s.id))}
          onFinish={(s) => after(source.finishScan(s.id))}
        />
      )}

      {map && season && <Trends map={map} seasonMaps={seasonMaps} seasonLabel={seasonLabel(season)} compare={compare} onSelect={showOnMap} />}

      {field && (
        <details className="group">
          <summary className="min-h-11 cursor-pointer list-none text-[15px] font-semibold text-soil">
            <span className="inline-flex items-center gap-2 rounded-full bg-card px-4 py-2.5 ring-1 ring-line group-open:bg-inset">
              Field, grid and crop settings
            </span>
          </summary>
          <div className="mt-3 max-w-3xl">
            <FieldSetup
              field={field}
              season={seasons.find((s) => !s.endedAt) ?? null}
              readOnly={readOnly}
              onSaveField={(f) => after(source.saveField(f))}
              onStartSeason={async (crop) => {
                await after(source.startSeason(field.id, crop))
                setSeasonId(null)
                setScanId(null)
              }}
            />
          </div>
        </details>
      )}
    </div>
  )
}

function Spark({ values, color, dashed }: { values: number[]; color: string; dashed?: boolean }) {
  const max = Math.max(0.05, ...values)
  const pts = values.map((v, i) => `${values.length > 1 ? (i / (values.length - 1)) * 100 : 50},${22 - (v / max) * 20}`).join(' ')
  return (
    <svg viewBox="0 0 100 23" preserveAspectRatio="none" className="h-7 w-full" aria-hidden="true">
      <line x1="0" x2="100" y1="22" y2="22" stroke="var(--color-line)" vectorEffect="non-scaling-stroke" />
      <polyline points={pts} fill="none" stroke={color} strokeWidth="2" strokeDasharray={dashed ? '4 3' : undefined} vectorEffect="non-scaling-stroke" />
    </svg>
  )
}

function CellPanel({
  map,
  cell: c,
  seasonMaps,
  archived,
  onResolve,
  onClose,
}: {
  map: AgbmMap
  cell: AgbmCell
  seasonMaps: AgbmMap[] | null
  archived: boolean
  onResolve: (v: PinVerdict) => Promise<void>
  onClose: () => void
}) {
  const code = cellCode(c.row, c.col)
  const pin = map.pins.find((p) => p.row === c.row && p.col === c.col && !p.resolution)
  const x0 = c.col * map.cellM
  const y0 = c.row * map.cellM
  const centre = toLatLng(map, x0 + map.cellM / 2, y0 + map.cellM / 2)
  const rows = trendRows(map)
  const di = c.dominant ? map.diseases.indexOf(c.dominant) : -1
  const tone = c.status === 'diseased' ? 'text-terracotta-ink' : c.status === 'healthy' ? 'text-moss' : c.status === 'unsure' ? 'text-ochre-deep' : 'text-bark'
  const crop = cropName(map.crop)
  return (
    <Panel className="space-y-4">
      <div className="flex items-start justify-between gap-3">
        <div>
          <Label icon={MapPin}>Grid {code}</Label>
          <h2 className={`display mt-1 text-[2rem] font-semibold leading-tight ${tone}`}>
            {STATUS_TEXT[c.status]}
            {c.status === 'diseased' && c.dominant ? `: ${diseaseName(c.dominant)}` : ''}
          </h2>
          <p className="text-[12px] text-bark">
            {x0}–{Math.min(x0 + map.cellM, map.cols * map.cellM)} m along, {y0}–{y0 + map.cellM} m across
            {centre && ` · centre ${centre[0].toFixed(5)}°, ${centre[1].toFixed(5)}°`}
          </p>
        </div>
        <button
          type="button"
          onClick={onClose}
          aria-label="Close the grid"
          className="grid size-10 shrink-0 cursor-pointer place-items-center rounded-full bg-card ring-1 ring-line hover:ring-bark"
        >
          <X className="size-4" aria-hidden="true" />
        </button>
      </div>

      {c.status === 'unscanned' ? (
        <p className="text-[14px] text-bark">The rover didn’t reach this grid on this scan.</p>
      ) : (
        <>
          <dl className="grid grid-cols-4 gap-2 text-center">
            {(
              [
                ['Photos', c.scans],
                ['Healthy', c.healthy],
                ['Diseased', c.diseased],
                ['Unsure', c.unsure],
              ] as const
            ).map(([k, v]) => (
              <div key={k} className="rounded-xl bg-inset px-1 py-2">
                <dt className="text-[11px] font-semibold text-bark">{k}</dt>
                <dd className="display text-[1.4rem] font-semibold tabular-nums leading-tight text-soil">{v === 65535 ? '65k+' : v}</dd>
              </div>
            ))}
          </dl>
          <dl className="grid grid-cols-2 gap-x-3 gap-y-1.5 text-[13px]">
            <dt className="text-bark">Commonest disease</dt>
            <dd className="text-soil">{c.dominant ? diseaseName(c.dominant) : 'None seen'}</dd>
            <dt className="text-bark">Mean confidence</dt>
            <dd className="tabular-nums text-soil">{Math.round(c.meanConf * 100)}%</dd>
            <dt className="text-bark">Last scanned</dt>
            <dd className="text-soil">{c.lastAt ? when(c.lastAt) : '—'}</dd>
            {c.reason && (
              <>
                <dt className="text-bark">Why unsure</dt>
                <dd className="text-soil">{REASON_TEXT[c.reason]}</dd>
              </>
            )}
          </dl>
          {c.resolved && (
            <p className="rounded-xl bg-sprout-tint/60 px-3 py-2 text-[13px] text-loam">Checked by a person: their answer replaces the AI’s here.</p>
          )}
          {pin && !archived && (
            <div className="rounded-2xl bg-ochre/12 p-3 ring-1 ring-ochre/60">
              <p className="mb-2 text-[13px] font-semibold text-soil">You looked at {code}? Say what you saw.</p>
              <PinResolver map={map} pin={pin} onResolve={onResolve} />
            </div>
          )}
        </>
      )}

      <div className="space-y-1.5 border-t border-line pt-3">
        <p className="text-[12px] font-semibold text-bark">{code} through this season</p>
        {seasonMaps ? <HistoryStrip items={cellHistory(seasonMaps, c.row, c.col)} /> : <p className="text-[12px] text-bark">Loading…</p>}
      </div>
      <div className="space-y-1 border-t border-line pt-3">
        <p className="text-[12px] font-semibold text-bark">{crop} this season</p>
        <div className="grid grid-cols-[minmax(0,1fr)_auto] items-center gap-x-3 text-[12px] text-soil">
          <Spark values={rows.map((r) => r.pct)} color="var(--color-loam)" />
          <span className="tabular-nums">{Math.round((rows.at(-1)?.pct ?? 0) * 100)}% of grids diseased</span>
          {di >= 0 && (
            <>
              <Spark values={rows.map((r) => r.byDisease[di])} color="var(--color-terracotta)" dashed />
              <span className="tabular-nums">
                {Math.round((rows.at(-1)?.byDisease[di] ?? 0) * 100)}% {diseaseName(map.diseases[di]).toLowerCase()}
              </span>
            </>
          )}
        </div>
      </div>
    </Panel>
  )
}
