import { useEffect, useId, useState, type ReactNode } from 'react'
import { Flag, LocateFixed, Play, Settings2, Square, Sprout } from 'lucide-react'
import type { FieldDraft, FieldInfo, ScanInfo, SeasonInfo } from '../data/types'
import { cellCode, cropName } from '../lib/fieldGrid'
import { Label, Panel } from './ui'

/** The 34 crops of api/app/fieldmap/plantvillage.py CROPS: the Indian crops first (all-India model), then the rest of
 * PlantVillage. A crop here can be scanned; its disease names show only once it is on DISEASE_NAMING_CROPS. */
export const CROPS = [
  'Rice', 'Wheat', 'Corn_(maize)', 'Cotton', 'Chilli', 'Groundnut', 'Sugarcane', 'Pigeon_pea', 'Black_gram', 'Soybean',
  'Bean', 'Tomato', 'Potato', 'Brinjal', 'Cabbage_cauliflower', 'Cucumber', 'Snake_gourd', 'Mango', 'Banana',
  'Citrus', 'Guava', 'Papaya', 'Tea', 'Cassava',
  'Apple', 'Blueberry', 'Cherry_(including_sour)', 'Grape', 'Orange', 'Peach', 'Pepper,_bell',
  'Raspberry', 'Squash', 'Strawberry',
] as const

const DEFAULT_FIELD: FieldDraft = { name: 'My field', lengthM: 20, widthM: 10, cellM: 2, rotationDeg: 0, originLat: null, originLng: null, rowSpacingM: 1 }

const message = (e: unknown) => (e instanceof Error ? e.message : String(e))
const btn = 'inline-flex min-h-11 cursor-pointer items-center justify-center gap-2 rounded-full px-4 text-[14px] font-semibold disabled:cursor-default disabled:opacity-50'

/** Why a field can't be saved, or null. The server checks the same things (grid.py FieldGeometry). */
export function fieldProblem(f: FieldDraft): string | null {
  const sides = [f.lengthM, f.widthM, f.cellM]
  if (!f.name.trim()) return 'Give the field a name.'
  if (sides.some((v) => !Number.isFinite(v) || v <= 0)) return 'Length, width and cell size must be more than 0 m.'
  if (Math.max(f.lengthM, f.widthM) > 1000) return 'A field side can be at most 1000 m.'
  if (f.cellM > Math.max(f.lengthM, f.widthM)) return "A grid cell can't be bigger than the field."
  if (Math.ceil(f.lengthM / f.cellM) * Math.ceil(f.widthM / f.cellM) > 65535) return 'Too many grid cells: use a bigger cell size.'
  if (!(f.rotationDeg >= 0 && f.rotationDeg < 360)) return 'The rows’ bearing is 0 to 359°.'
  if ((f.originLat === null) !== (f.originLng === null)) return 'Set both anchor latitude and longitude, or neither.'
  if (f.originLat !== null && (Math.abs(f.originLat) > 90 || Math.abs(f.originLng!) > 180)) return 'That anchor isn’t a place on Earth.'
  if (!(f.rowSpacingM > 0 && f.rowSpacingM <= 20)) return 'Row spacing is between 0 and 20 m.'
  return null
}

function NumberField({ label, value, onChange, step, unit, disabled, optional }: { label: string; value: number | null; onChange: (v: number | null) => void; step: string; unit?: string; disabled: boolean; optional?: boolean }) {
  const id = useId()
  return (
    <label htmlFor={id} className="block text-[12px] font-semibold text-bark">
      {label}
      <span className="mt-1 flex items-center rounded-xl bg-card ring-1 ring-line focus-within:ring-2 focus-within:ring-loam">
        <input
          id={id}
          type="number"
          inputMode="decimal"
          step={step}
          disabled={disabled}
          value={value ?? ''}
          placeholder={optional ? 'not set' : undefined}
          onChange={(e) => onChange(e.target.value === '' ? null : Number(e.target.value))}
          className="min-h-11 w-full min-w-0 rounded-xl bg-transparent px-3 text-[14px] font-normal tabular-nums text-soil outline-none disabled:text-bark"
        />
        {unit && <span className="pr-3 text-[12px] font-normal text-bark">{unit}</span>}
      </span>
    </label>
  )
}

function FieldForm({ field, readOnly, onSave }: { field: FieldInfo | null; readOnly: boolean; onSave: (f: FieldDraft) => Promise<void> }) {
  const [f, setF] = useState<FieldDraft>(field ?? DEFAULT_FIELD)
  const [state, setState] = useState<{ busy: boolean; note: string | null; error: string | null }>({ busy: false, note: null, error: null })
  useEffect(() => setF(field ?? DEFAULT_FIELD), [field])
  const set = (patch: Partial<FieldDraft>) => setF((v) => ({ ...v, ...patch }))
  const problem = fieldProblem(f)
  const rows = Math.max(1, Math.ceil(f.widthM / f.cellM - 1e-9))
  const cols = Math.max(1, Math.ceil(f.lengthM / f.cellM - 1e-9))
  const locate = () =>
    navigator.geolocation?.getCurrentPosition(
      (p) => set({ originLat: Number(p.coords.latitude.toFixed(6)), originLng: Number(p.coords.longitude.toFixed(6)) }),
      (e) => setState((s) => ({ ...s, error: `Couldn't read your location: ${e.message}` })),
      { enableHighAccuracy: true, timeout: 15_000 },
    )
  return (
    <form
      className="space-y-3"
      onSubmit={async (e) => {
        e.preventDefault()
        if (problem || readOnly) return
        setState({ busy: true, note: null, error: null })
        try {
          await onSave({ ...f, id: field?.id, name: f.name.trim() })
          setState({ busy: false, note: 'Saved. New scans use this grid.', error: null })
        } catch (err) {
          setState({ busy: false, note: null, error: message(err) })
        }
      }}
    >
      <label className="block text-[12px] font-semibold text-bark">
        Field name
        <input
          value={f.name}
          disabled={readOnly}
          maxLength={40}
          onChange={(e) => set({ name: e.target.value })}
          className="mt-1 block min-h-11 w-full rounded-xl bg-card px-3 text-[14px] font-normal text-soil ring-1 ring-line outline-none focus:ring-2 focus:ring-loam disabled:text-bark"
        />
      </label>
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">
        <NumberField label="Length, along the rows" unit="m" step="0.1" value={f.lengthM} onChange={(v) => set({ lengthM: v ?? 0 })} disabled={readOnly} />
        <NumberField label="Width, across the rows" unit="m" step="0.1" value={f.widthM} onChange={(v) => set({ widthM: v ?? 0 })} disabled={readOnly} />
        <NumberField label="Grid cell size" unit="m" step="0.5" value={f.cellM} onChange={(v) => set({ cellM: v ?? 0 })} disabled={readOnly} />
        <NumberField label="Rows run toward (bearing)" unit="°" step="1" value={f.rotationDeg} onChange={(v) => set({ rotationDeg: v ?? 0 })} disabled={readOnly} />
        <NumberField label="Row spacing" unit="m" step="0.1" value={f.rowSpacingM} onChange={(v) => set({ rowSpacingM: v ?? 0 })} disabled={readOnly} />
      </div>
      <fieldset className="rounded-2xl bg-inset/60 p-3">
        <legend className="px-1 text-[12px] font-semibold text-soil">Anchor: the corner where the first row starts (optional, for GPS pins)</legend>
        <div className="grid grid-cols-2 gap-3">
          <NumberField label="Latitude" step="0.000001" value={f.originLat} onChange={(v) => set({ originLat: v })} disabled={readOnly} optional />
          <NumberField label="Longitude" step="0.000001" value={f.originLng} onChange={(v) => set({ originLng: v })} disabled={readOnly} optional />
        </div>
        {!readOnly && (
          <button type="button" onClick={locate} className={`${btn} mt-2 bg-card text-soil ring-1 ring-line hover:bg-paper`}>
            <LocateFixed className="size-4" aria-hidden="true" /> Stand at the corner and use my location
          </button>
        )}
      </fieldset>
      <p className="text-[13px] text-soil">
        {problem ? (
          <span className="font-semibold text-terracotta-ink">{problem}</span>
        ) : (
          <>
            <span className="font-semibold">
              {rows} × {cols} grids
            </span>{' '}
            of {f.cellM} m, {cellCode(0, 0)} to {cellCode(rows - 1, cols - 1)}.
          </>
        )}
      </p>
      {!readOnly && (
        <button type="submit" disabled={!!problem || state.busy} className={`${btn} bg-loam text-cream`}>
          {field ? 'Save the field' : 'Create the field'}
        </button>
      )}
      {state.note && <p className="text-[13px] font-semibold text-moss">{state.note}</p>}
      {state.error && (
        <p role="alert" className="text-[13px] font-semibold text-terracotta-ink">
          {state.error}
        </p>
      )}
    </form>
  )
}

function Action({ children, onRun, className, disabled }: { children: ReactNode; onRun: () => Promise<unknown>; className: string; disabled?: boolean }) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  return (
    <span className="inline-flex flex-col gap-1">
      <button
        type="button"
        disabled={disabled || busy}
        onClick={async () => {
          setBusy(true)
          setError(null)
          try {
            await onRun()
          } catch (e) {
            setError(message(e))
          } finally {
            setBusy(false)
          }
        }}
        className={`${btn} ${className}`}
      >
        {children}
      </button>
      {error && (
        <span role="alert" className="max-w-xs text-[12px] font-semibold text-terracotta-ink">
          {error}
        </span>
      )}
    </span>
  )
}

const clock = (iso: string) => new Date(iso).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })

/** Start a scan, tap Row end at each row end (the position estimate snaps there), Finish to build the map. */
export function ScanControls({
  season,
  open,
  deviceId,
  readOnly,
  onStart,
  onRowEnd,
  onFinish,
}: {
  season: SeasonInfo | null
  open: ScanInfo | null
  deviceId: string | null
  readOnly: string | null
  onStart: () => Promise<unknown>
  onRowEnd: (scan: ScanInfo) => Promise<unknown>
  onFinish: (scan: ScanInfo) => Promise<unknown>
}) {
  const archived = !!season?.endedAt
  return (
    <Panel className="space-y-3">
      <Label icon={Play}>Scan the field</Label>
      {open ? (
        <>
          <p className="text-[14px] text-soil">
            <span className="font-semibold">Scan {open.seq + 1} running</span> since {clock(open.startedAt)} · {open.rowEnds} row {open.rowEnds === 1 ? 'end' : 'ends'} marked.
          </p>
          <div className="flex flex-wrap gap-2">
            <Action onRun={() => onRowEnd(open)} className="bg-ochre text-soil hover:bg-ochre/80">
              <Flag className="size-4" aria-hidden="true" /> Row end
            </Action>
            <Action onRun={() => onFinish(open)} className="bg-loam text-cream">
              <Square className="size-4" aria-hidden="true" /> Finish and build the map
            </Action>
          </div>
          <p className="text-[12px] text-bark">Tap Row end each time the rover reaches the end of a row: its position estimate snaps to it.</p>
        </>
      ) : (
        <>
          <p className="text-[14px] text-bark">
            {season ? `The rover drives the rows of the ${cropName(season.crop).toLowerCase()} field; every frame lands on a grid.` : 'Start a crop season first.'}
          </p>
          <Action onRun={onStart} disabled={!!readOnly || !season || archived || !deviceId} className="bg-loam text-cream">
            <Play className="size-4" aria-hidden="true" /> Start a scan
          </Action>
          {!deviceId && !readOnly && <p className="text-[12px] text-bark">Pair the rover on the Rover tab first.</p>}
          {archived && <p className="text-[12px] text-bark">This season is archived: start scans on the current crop.</p>}
        </>
      )}
      {readOnly && <p className="text-[12px] text-bark">{readOnly}</p>}
    </Panel>
  )
}

/** The field's size and grid, and its crop seasons. */
export function FieldSetup({
  field,
  season,
  readOnly,
  onSaveField,
  onStartSeason,
}: {
  field: FieldInfo | null
  season: SeasonInfo | null
  readOnly: string | null
  onSaveField: (f: FieldDraft) => Promise<void>
  onStartSeason: (crop: string) => Promise<void>
}) {
  const [crop, setCrop] = useState<string>('Tomato')
  const [armed, setArmed] = useState(false)
  const growing = season && !season.endedAt ? season : null
  return (
    <Panel className="space-y-4">
      <div>
        <Label icon={Settings2}>Field and grid</Label>
        {readOnly && <p className="mt-1 text-[12px] text-bark">{readOnly}</p>}
      </div>
      <FieldForm field={field} readOnly={!!readOnly} onSave={onSaveField} />
      {field && (
        <div className="space-y-2 border-t border-line pt-4">
          <Label icon={Sprout}>Crop season</Label>
          <p className="text-[14px] text-soil">
            {growing ? (
              <>
                Now growing <span className="font-semibold">{cropName(growing.crop)}</span>, since {new Date(growing.startedAt).toLocaleDateString()}.
              </>
            ) : (
              'No crop growing yet.'
            )}
          </p>
          {!readOnly && (
            <div className="flex flex-wrap items-end gap-2">
              <label className="text-[12px] font-semibold text-bark">
                New crop
                <select
                  value={crop}
                  onChange={(e) => {
                    setCrop(e.target.value)
                    setArmed(false)
                  }}
                  className="mt-1 block min-h-11 cursor-pointer rounded-xl bg-card px-3 text-[14px] font-normal text-soil ring-1 ring-line"
                >
                  {CROPS.map((c) => (
                    <option key={c} value={c}>
                      {cropName(c)}
                    </option>
                  ))}
                </select>
              </label>
              <Action
                onRun={async () => {
                  if (!armed) {
                    setArmed(true)
                    return
                  }
                  await onStartSeason(crop)
                  setArmed(false)
                }}
                className={armed ? 'bg-terracotta text-cream' : 'bg-card text-soil ring-1 ring-line hover:bg-paper'}
              >
                {armed ? (growing ? `Tap again: archive ${cropName(growing.crop).toLowerCase()}, start ${cropName(crop).toLowerCase()}` : `Tap again to start ${cropName(crop).toLowerCase()}`) : 'Start this crop'}
              </Action>
            </div>
          )}
          <p className="text-[12px] text-bark">Starting a new crop makes the current season a read-only archive. Trends never mix crops.</p>
        </div>
      )}
    </Panel>
  )
}
