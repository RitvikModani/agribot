import { useEffect, useMemo, useState } from 'react'
import { Flame, GitCompare, Minus, TrendingDown, TrendingUp } from 'lucide-react'
import type { AgbmMap, CellStatus } from '../lib/agbm'
import { HEAT_STOPS, cellHistory, compareSeasons, cropName, diseaseName, hotspots, spread, topDiseases, trendRows, type TrendRow } from '../lib/fieldGrid'
import { Label, Panel } from './ui'

/** Disease identity: the dataviz reference palette's first four slots, always in this order; the rest fold into Other. */
const CAT = ['#257de0', '#f47230', '#00b894', '#f2a600']
const OTHER = '#8c8471'

const day = (unix: number) => new Date(unix * 1000).toLocaleDateString(undefined, { day: 'numeric', month: 'short' })
const pct = (x: number) => `${Math.round(x * 100)}%`
const signed = (x: number, digits = 1) => `${x > 0 ? '+' : x < 0 ? '−' : '±'}${Math.abs(x).toFixed(digits)}`

interface Series {
  key: string
  name: string
  color: string
  idx: number[]
}

function seriesOf(map: AgbmMap): Series[] {
  const { top, other } = topDiseases(map)
  const named = top.map((i, k) => ({ key: map.diseases[i], name: diseaseName(map.diseases[i]), color: CAT[k], idx: [i] }))
  return other.length ? [...named, { key: 'other', name: `Other (${other.length})`, color: OTHER, idx: other }] : named
}
const sumOf = (values: number[], idx: number[]) => idx.reduce((s, i) => s + values[i], 0)

export const STATUS_SWATCH: Record<CellStatus, string> = {
  healthy: HEAT_STOPS[0].hex,
  diseased: HEAT_STOPS[2].hex,
  unsure: '#f2b01e',
  unscanned: 'transparent',
}

export function HistoryStrip({ items }: { items: { at: number; status: CellStatus; dominant: string | null }[] }) {
  return (
    <ol className="flex flex-wrap gap-1">
      {items.map((h, i) => (
        <li key={i} className="flex flex-col items-center gap-0.5">
          <span
            className={`block size-5 rounded-[5px] ring-1 ring-soil/20 ${h.status === 'unscanned' ? 'hatch' : ''}`}
            style={h.status === 'unscanned' ? undefined : { background: STATUS_SWATCH[h.status] }}
            title={`${day(h.at)}: ${h.status}${h.dominant && h.status === 'diseased' ? `, ${diseaseName(h.dominant)}` : ''}`}
            aria-hidden="true"
          />
          <span className="text-[9px] tabular-nums text-bark">{day(h.at)}</span>
          <span className="sr-only">
            {day(h.at)}: {h.status}
            {h.dominant && h.status === 'diseased' ? `, ${diseaseName(h.dominant)}` : ''}
          </span>
        </li>
      ))}
    </ol>
  )
}

function SeriesKey({ series }: { series: Series[] }) {
  return (
    <ul className="flex flex-wrap gap-x-3 gap-y-1 text-[12px] text-soil">
      {series.map((s) => (
        <li key={s.key} className="flex items-center gap-1.5">
          <span className="size-3 rounded-[3px]" style={{ background: s.color }} aria-hidden="true" />
          {s.name}
        </li>
      ))}
    </ul>
  )
}

/** 100% columns, one per scan: which diseases the diseased grids had. */
function ShareChart({ rows, series }: { rows: TrendRow[]; series: Series[] }) {
  const [hover, setHover] = useState<number | null>(null)
  const h = hover !== null ? rows[hover] : null
  return (
    <div>
      <p className="text-[13px] font-semibold text-soil">Which diseases, as a share of the diseased grids</p>
      <div className="relative mt-3">
        <div className="flex h-40 items-stretch gap-2" role="img" aria-label="Share of diseased grids by disease, per scan. The table below has the numbers.">
          {rows.map((r, i) => (
            <div
              key={r.at}
              className="flex min-w-0 flex-1 cursor-default flex-col"
              onMouseEnter={() => setHover(i)}
              onMouseLeave={() => setHover(null)}
            >
              <span className="mb-1 text-center text-[10px] tabular-nums text-bark">{r.diseased}</span>
              {r.diseased === 0 ? (
                <div className="flex-1 rounded-[4px] border-[1.5px] border-dashed border-line" />
              ) : (
                <div className={`flex flex-1 flex-col-reverse gap-[2px] rounded-[4px] ${hover === i ? 'ring-2 ring-soil ring-offset-1 ring-offset-card' : ''}`}>
                  {series.map((s) => {
                    const v = sumOf(r.share, s.idx)
                    return v > 0 ? <div key={s.key} className="min-h-[3px] rounded-[3px]" style={{ flexGrow: v, flexBasis: 0, background: s.color }} /> : null
                  })}
                </div>
              )}
              <span className="mt-1 text-center text-[10px] tabular-nums text-bark">{day(r.at)}</span>
            </div>
          ))}
        </div>
        {h && (
          <div role="tooltip" className="pointer-events-none absolute left-1/2 top-0 z-10 w-max -translate-x-1/2 rounded-xl bg-card px-3 py-2 text-[12px] text-soil shadow-[0_3px_0_rgb(58_52_40/0.25)] ring-1 ring-line">
            <p className="font-semibold">
              {day(h.at)} · {h.diseased} diseased of {h.scanned} grids
            </p>
            {series.map((s) => {
              const v = sumOf(h.share, s.idx)
              return v > 0 ? (
                <p key={s.key} className="flex items-center gap-1.5 tabular-nums">
                  <span className="size-2.5 rounded-[2px]" style={{ background: s.color }} aria-hidden="true" />
                  {s.name}: {pct(v)}
                </p>
              ) : null
            })}
          </div>
        )}
      </div>
      <p className="mt-1 text-[11px] text-bark">Number above each column: diseased grids that scan.</p>
    </div>
  )
}

/** One small line per disease, on a shared scale: the share of scanned grids it affects, scan by scan. */
function AffectedChart({ rows, series }: { rows: TrendRow[]; series: Series[] }) {
  const max = Math.max(0.05, ...rows.flatMap((r) => series.map((s) => sumOf(r.byDisease, s.idx))))
  const x = (i: number) => (rows.length > 1 ? (i / (rows.length - 1)) * 100 : 50)
  return (
    <div>
      <p className="text-[13px] font-semibold text-soil">Grids affected, per disease (% of scanned grids)</p>
      <ul className="mt-2 space-y-2.5">
        {series.map((s) => {
          const vals = rows.map((r) => sumOf(r.byDisease, s.idx))
          const last = vals[vals.length - 1]
          const delta = vals.length > 1 ? (last - vals[vals.length - 2]) * 100 : 0
          const pts = vals.map((v, i) => `${x(i)},${30 - (v / max) * 28}`).join(' ')
          return (
            <li key={s.key} className="grid grid-cols-[7.5rem_minmax(0,1fr)_4.5rem] items-center gap-2 sm:grid-cols-[9rem_minmax(0,1fr)_5rem]">
              <span className="flex min-w-0 items-center gap-1.5 text-[12px] text-soil">
                <span className="size-2.5 shrink-0 rounded-full" style={{ background: s.color }} aria-hidden="true" />
                <span className="truncate">{s.name}</span>
              </span>
              <svg viewBox="0 0 100 31" preserveAspectRatio="none" className="h-8 w-full overflow-visible" aria-hidden="true">
                <line x1="0" x2="100" y1="30" y2="30" stroke="var(--color-line)" strokeWidth="1" vectorEffect="non-scaling-stroke" />
                <polygon points={`0,30 ${pts} 100,30`} fill={s.color} opacity="0.14" />
                <polyline points={pts} fill="none" stroke={s.color} strokeWidth="2" strokeLinejoin="round" vectorEffect="non-scaling-stroke" />
              </svg>
              <span className="text-right text-[12px] tabular-nums leading-tight text-soil">
                <span className="font-semibold">{pct(last)}</span>
                <span className="block text-[11px] text-bark">{signed(delta)} pts</span>
              </span>
            </li>
          )
        })}
      </ul>
      <p className="mt-1.5 text-[11px] text-bark">All lines share one scale, 0 to {pct(max)}. Change is since the scan before.</p>
    </div>
  )
}

function SpreadPanel({ map }: { map: AgbmMap }) {
  const s = spread(map)
  if (!s) return <p className="text-[14px] text-bark">Spread needs two scans of this crop. This is the first.</p>
  const Arrow = ({ v }: { v: number }) =>
    v > 0 ? <TrendingUp className="size-4 text-terracotta-ink" aria-hidden="true" /> : v < 0 ? <TrendingDown className="size-4 text-moss" aria-hidden="true" /> : <Minus className="size-4 text-bark" aria-hidden="true" />
  return (
    <div className="space-y-3">
      <div>
        <p className="display text-[1.9rem] font-semibold leading-none text-loam">
          {signed(s.overall.deltaCells, 0)} <span className="text-[1.1rem]">diseased grids</span>
        </p>
        <p className="mt-1 text-[13px] text-bark">
          In {Math.round(s.days)} days since the scan before: {signed(s.overall.deltaPts)} percentage points
          {s.overall.ptsPerWeek !== null && `, ${signed(s.overall.ptsPerWeek)} a week`}.
        </p>
      </div>
      <ul className="space-y-1.5">
        {s.diseases.slice(0, 6).map((d) => (
          <li key={d.label} className="flex items-center gap-2 text-[13px]">
            <Arrow v={d.deltaCells} />
            <span className="min-w-0 flex-1 truncate text-soil">{diseaseName(d.label)}</span>
            <span className="tabular-nums text-soil">
              {d.from} → <span className="font-semibold">{d.to}</span>
            </span>
            <span className="w-24 text-right tabular-nums text-bark">{d.ptsPerWeek === null ? '' : `${signed(d.ptsPerWeek)} pts/wk`}</span>
          </li>
        ))}
      </ul>
    </div>
  )
}

function Hotspots({ maps, onSelect }: { maps: AgbmMap[] | null; onSelect: (row: number, col: number) => void }) {
  const spots = useMemo(() => (maps ? hotspots(maps, 6) : []), [maps])
  if (!maps) return <p className="text-[14px] text-bark">Reading this season’s scans…</p>
  if (!spots.length) return <p className="text-[14px] text-bark">No grid has been diseased yet this season.</p>
  return (
    <ul className="space-y-3">
      {spots.map((h) => (
        <li key={h.code}>
          <button type="button" onClick={() => onSelect(h.row, h.col)} className="w-full cursor-pointer rounded-xl p-1 text-left hover:bg-inset">
            <span className="flex items-baseline justify-between gap-2">
              <span className="text-[14px] font-semibold text-soil">
                <span className="font-mono">{h.code}</span>
                {h.dominant && <span className="font-normal text-bark"> · {diseaseName(h.dominant)}</span>}
              </span>
              <span className="shrink-0 text-[12px] tabular-nums text-bark">
                diseased {h.diseasedScans} of {h.scans} scans
              </span>
            </span>
            <span className="mt-1 block">
              <HistoryStrip items={cellHistory(maps, h.row, h.col)} />
            </span>
          </button>
        </li>
      ))}
    </ul>
  )
}

function CompareChart({ mine, other, mineLabel, otherLabel }: { mine: AgbmMap; other: AgbmMap; mineLabel: string; otherLabel: string }) {
  const pts = compareSeasons(mine, other)
  const max = Math.max(0.05, ...pts.flatMap((p) => [p.mine ?? 0, p.other ?? 0]))
  const x = (i: number) => (pts.length > 1 ? (i / (pts.length - 1)) * 100 : 50)
  const y = (v: number) => 58 - (v / max) * 54
  const line = (k: 'mine' | 'other') =>
    pts
      .map((p, i) => (p[k] === null ? null : `${x(i)},${y(p[k]!)}`))
      .filter(Boolean)
      .join(' ')
  return (
    <div>
      <ul className="flex flex-wrap gap-x-4 gap-y-1 text-[12px] text-soil">
        <li className="flex items-center gap-1.5">
          <span className="block h-0.5 w-5 bg-loam" aria-hidden="true" />
          {mineLabel}
        </li>
        <li className="flex items-center gap-1.5">
          <span className="block h-0 w-5 border-t-2 border-dashed border-bark" aria-hidden="true" />
          {otherLabel}
        </li>
      </ul>
      <div className="mt-2 grid grid-cols-[2.25rem_minmax(0,1fr)] gap-1">
        <div className="flex h-36 flex-col justify-between text-right text-[10px] tabular-nums text-bark">
          <span>{pct(max)}</span>
          <span>0%</span>
        </div>
        <svg viewBox="0 0 100 60" preserveAspectRatio="none" className="h-36 w-full overflow-visible" role="img" aria-label="Diseased share of grids, scan by scan, for both seasons">
          <line x1="0" x2="100" y1="58" y2="58" stroke="var(--color-line)" vectorEffect="non-scaling-stroke" />
          <line x1="0" x2="100" y1="4" y2="4" stroke="var(--color-line)" strokeDasharray="2 3" vectorEffect="non-scaling-stroke" />
          <polyline points={line('other')} fill="none" stroke="var(--color-bark)" strokeWidth="2" strokeDasharray="5 4" vectorEffect="non-scaling-stroke" />
          <polyline points={line('mine')} fill="none" stroke="var(--color-loam)" strokeWidth="2.5" strokeLinejoin="round" vectorEffect="non-scaling-stroke" />
        </svg>
        <span />
        <div className="flex justify-between text-[10px] tabular-nums text-bark">
          {pts.map((p) => (
            <span key={p.scan}>{p.scan}</span>
          ))}
        </div>
      </div>
      <p className="mt-1 text-[11px] text-bark">Diseased share of scanned grids, by scan number within each season.</p>
    </div>
  )
}

export interface CompareChoice {
  id: string
  label: string
  load: () => Promise<AgbmMap>
}

function Compare({ map, mineLabel, choices }: { map: AgbmMap; mineLabel: string; choices: CompareChoice[] }) {
  const [pick, setPick] = useState(choices[0]?.id ?? '')
  const [other, setOther] = useState<{ id: string; map: AgbmMap } | null>(null)
  const choice = choices.find((c) => c.id === pick) ?? choices[0]
  const id = choice?.id
  useEffect(() => {
    if (!choice) return
    let live = true
    choice.load().then(
      (m) => live && setOther({ id: choice.id, map: m }),
      () => live && setOther(null),
    )
    return () => {
      live = false
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps -- reload only when the chosen season changes
  }, [id])
  if (!choices.length) {
    return <p className="text-[14px] text-bark">No other {cropName(map.crop).toLowerCase()} season on this field yet. Seasons only compare with the same crop.</p>
  }
  return (
    <div className="space-y-3">
      <label className="block text-[12px] font-semibold text-bark">
        Compare with another {cropName(map.crop).toLowerCase()} season
        <select value={choice?.id} onChange={(e) => setPick(e.target.value)} className="mt-1 block min-h-11 w-full cursor-pointer rounded-xl bg-card px-3 text-[14px] font-normal text-soil ring-1 ring-line">
          {choices.map((c) => (
            <option key={c.id} value={c.id}>
              {c.label}
            </option>
          ))}
        </select>
      </label>
      {other && other.id === choice?.id ? <CompareChart mine={map} other={other.map} mineLabel={mineLabel} otherLabel={choice.label} /> : <p className="text-[13px] text-bark">Loading…</p>}
    </div>
  )
}

function TrendTable({ map, rows }: { map: AgbmMap; rows: TrendRow[] }) {
  const seen = map.diseases.map((d, i) => ({ d, i })).filter(({ i }) => rows.some((r) => r.byDisease[i] > 0))
  return (
    <details>
      <summary className="min-h-10 cursor-pointer text-[13px] font-semibold text-bark">The numbers as a table</summary>
      <div className="mt-2 overflow-x-auto">
        <table className="w-full text-left text-[12px] tabular-nums">
          <thead className="text-bark">
            <tr>
              <th scope="col" className="py-1 pr-3 font-semibold">
                Scan
              </th>
              <th scope="col" className="py-1 pr-3 font-semibold">
                Grids scanned
              </th>
              <th scope="col" className="py-1 pr-3 font-semibold">
                Diseased
              </th>
              {seen.map(({ d }) => (
                <th key={d} scope="col" className="py-1 pr-3 font-semibold">
                  {diseaseName(d)}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map((r, k) => (
              <tr key={r.at} className="border-t border-line text-soil">
                <th scope="row" className="py-1 pr-3 font-normal">
                  {k + 1} · {day(r.at)}
                </th>
                <td className="py-1 pr-3">{r.scanned}</td>
                <td className="py-1 pr-3">
                  {r.diseased} ({pct(r.pct)})
                </td>
                {seen.map(({ d, i }) => (
                  <td key={d} className="py-1 pr-3">
                    {map.trend[k].affected[i]} ({pct(r.byDisease[i])})
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </details>
  )
}

/** Everything here is one crop's season, read from this scan's map file. */
export function Trends({
  map,
  seasonMaps,
  seasonLabel,
  compare,
  onSelect,
}: {
  map: AgbmMap
  seasonMaps: AgbmMap[] | null
  seasonLabel: string
  compare: CompareChoice[]
  onSelect: (row: number, col: number) => void
}) {
  const rows = useMemo(() => trendRows(map), [map])
  const series = useMemo(() => seriesOf(map), [map])
  const crop = cropName(map.crop)
  return (
    <section aria-labelledby="trends-title" className="space-y-4">
      <div>
        <Label icon={TrendingUp}>{crop} only · never mixed with other crops</Label>
        <h2 id="trends-title" className="display mt-1 text-[2.1rem] font-semibold leading-none text-loam">
          How the disease <span className="accent">moved</span>
        </h2>
        <p className="mt-1.5 text-[13px] text-bark">
          {rows.length} {rows.length === 1 ? 'scan' : 'scans'} of {seasonLabel}, up to the one on the map.
        </p>
      </div>
      {series.length === 0 ? (
        <Panel>
          <p className="text-[14px] text-bark">No disease found on this crop yet this season.</p>
        </Panel>
      ) : (
        <div className="grid grid-cols-[minmax(0,1fr)] gap-4 lg:grid-cols-2">
          <Panel className="space-y-3">
            <SeriesKey series={series} />
            <ShareChart rows={rows} series={series} />
          </Panel>
          <Panel>
            <AffectedChart rows={rows} series={series} />
          </Panel>
        </div>
      )}
      <div className="grid grid-cols-[minmax(0,1fr)] gap-4 lg:grid-cols-3">
        <Panel>
          <Label icon={TrendingUp}>Spread since the last scan</Label>
          <div className="mt-2">
            <SpreadPanel map={map} />
          </div>
        </Panel>
        <Panel>
          <Label icon={Flame}>Hotspot grids</Label>
          <p className="mt-1 text-[12px] text-bark">Diseased in the most scans this season. Tap one to find it on the map.</p>
          <div className="mt-2">
            <Hotspots maps={seasonMaps} onSelect={onSelect} />
          </div>
        </Panel>
        <Panel>
          <Label icon={GitCompare}>Same crop, other seasons</Label>
          <div className="mt-2">
            <Compare map={map} mineLabel={seasonLabel} choices={compare} />
          </div>
        </Panel>
      </div>
      <TrendTable map={map} rows={rows} />
    </section>
  )
}
