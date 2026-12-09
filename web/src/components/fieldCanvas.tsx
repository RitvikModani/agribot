import { useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react'
import { Check, MapPin } from 'lucide-react'
import type { AgbmCell, AgbmMap, AgbmPin, CellStatus } from '../lib/agbm'
import { HEAT_STOPS, REASON_TEXT, cellCode, diseaseName, heatColor, heatGrid, heatLut, northAngle, sampleHeat, scaleBarM, type HeatGrid } from '../lib/fieldGrid'

export const STATUS_TEXT: Record<CellStatus, string> = {
  unscanned: 'Not scanned',
  healthy: 'Healthy',
  diseased: 'Diseased',
  unsure: 'Unsure',
}

/** The field's drawn size: the field's own sides when they match this map's grid, the grid's otherwise. */
export function extentOf(map: AgbmMap, field?: { lengthM: number; widthM: number } | null): { lengthM: number; widthM: number } {
  const fits = (side: number, n: number) => Math.max(1, Math.ceil(side / map.cellM - 1e-9)) === n
  return {
    lengthM: field && fits(field.lengthM, map.cols) ? field.lengthM : map.cols * map.cellM,
    widthM: field && fits(field.widthM, map.rows) ? field.widthM : map.rows * map.cellM,
  }
}

function cellText(c: AgbmCell): string {
  const what = c.status === 'diseased' && c.dominant ? `diseased, ${diseaseName(c.dominant)}` : STATUS_TEXT[c.status].toLowerCase()
  if (c.status === 'unscanned') return `${cellCode(c.row, c.col)}: not scanned`
  return `${cellCode(c.row, c.col)}: ${what}${c.resolved ? ', checked by a person' : ''}. ${c.healthy} healthy, ${c.diseased} diseased, ${c.unsure} unsure photos.`
}

const HATCH_ON = [214, 209, 199, 205]
const HATCH_OFF = [132, 127, 118, 175]

function paint(cv: HTMLCanvasElement, w: number, h: number, grid: HeatGrid, lut: Uint8ClampedArray, L: number, Wd: number, rowSpacing: number, showGrid: boolean) {
  const dpr = Math.min(window.devicePixelRatio || 1, 2)
  const W = Math.max(1, Math.round(w * dpr))
  const H = Math.max(1, Math.round(h * dpr))
  cv.width = W
  cv.height = H
  const ctx = cv.getContext('2d')
  if (!ctx) return
  const img = ctx.createImageData(W, H)
  const d = img.data
  const sx = L / W
  const sy = Wd / H
  const stripe = Math.round(7 * dpr)
  const line = Math.round(2 * dpr)
  for (let py = 0; py < H; py++) {
    const y = (py + 0.5) * sy
    for (let px = 0; px < W; px++) {
      const s = sampleHeat(grid, (px + 0.5) * sx, y)
      const o = (py * W + px) * 4
      if (!s.scanned) {
        const c = (px + py) % stripe < line ? HATCH_ON : HATCH_OFF // grey hatch: the rover didn't get here
        d[o] = c[0]
        d[o + 1] = c[1]
        d[o + 2] = c[2]
        d[o + 3] = c[3]
      } else if (s.value !== null) {
        const i = Math.round(s.value * 255) * 3
        d[o] = lut[i]
        d[o + 1] = lut[i + 1]
        d[o + 2] = lut[i + 2]
        d[o + 3] = 224 // a little soil shows through
      }
    }
  }
  ctx.putImageData(img, 0, 0)

  // Faint crop rows, drawn as rows of plants along the rover's direction.
  if ((rowSpacing / Wd) * h >= 4) {
    ctx.save()
    ctx.strokeStyle = 'rgba(38, 27, 15, 0.3)'
    ctx.lineWidth = 1.4 * dpr
    ctx.lineCap = 'round'
    ctx.setLineDash([0.1, 4.5 * dpr])
    for (let y = rowSpacing / 2; y < Wd; y += rowSpacing) {
      const py = (y / Wd) * H
      ctx.beginPath()
      ctx.moveTo(2 * dpr, py)
      ctx.lineTo(W, py)
      ctx.stroke()
    }
    ctx.restore()
  }

  if (showGrid) {
    ctx.save()
    ctx.strokeStyle = 'rgba(30, 22, 14, 0.5)'
    ctx.lineWidth = Math.max(1, dpr)
    ctx.beginPath()
    for (let c = 1; c < grid.cols; c++) {
      const px = Math.round(((c * grid.cellM) / L) * W) + 0.5
      ctx.moveTo(px, 0)
      ctx.lineTo(px, H)
    }
    for (let r = 1; r < grid.rows; r++) {
      const py = Math.round(((r * grid.cellM) / Wd) * H) + 0.5
      ctx.moveTo(0, py)
      ctx.lineTo(W, py)
    }
    ctx.stroke()
    ctx.restore()
  }
}

export function FieldCanvas({
  map,
  lengthM,
  widthM,
  rowSpacingM,
  showGrid,
  selected,
  onSelect,
}: {
  map: AgbmMap
  lengthM: number
  widthM: number
  rowSpacingM: number
  showGrid: boolean
  selected: { row: number; col: number } | null
  onSelect: (row: number, col: number) => void
}) {
  const box = useRef<HTMLDivElement>(null)
  const canvas = useRef<HTMLCanvasElement>(null)
  const [size, setSize] = useState({ w: 0, h: 0 })
  const [hover, setHover] = useState<number | null>(null)
  const grid = useMemo(() => heatGrid(map), [map])
  const lut = useMemo(heatLut, [])

  useLayoutEffect(() => {
    const el = box.current
    if (!el) return
    const ro = new ResizeObserver(([e]) => setSize({ w: e.contentRect.width, h: e.contentRect.height }))
    ro.observe(el)
    return () => ro.disconnect()
  }, [])
  useEffect(() => {
    if (canvas.current && size.w > 0) paint(canvas.current, size.w, size.h, grid, lut, lengthM, widthM, rowSpacingM, showGrid)
  }, [grid, lut, size, lengthM, widthM, rowSpacingM, showGrid])

  const pct = (m: number, side: number) => `${(Math.min(m, side) / side) * 100}%`
  const cellW = (map.cellM / lengthM) * size.w
  const cellH = (map.cellM / widthM) * size.h
  const everyCol = Math.max(1, Math.ceil(22 / Math.max(cellW, 1)))
  const everyRow = Math.max(1, Math.ceil(16 / Math.max(cellH, 1)))
  const scale = scaleBarM(lengthM)
  const buttons = map.rows * map.cols <= 2500
  const hovered = hover !== null ? map.cells[hover] : null

  return (
    <div className="soil relative rounded-[1.5rem] pb-12 pl-8 pr-4 pt-7 shadow-[inset_0_2px_10px_rgb(0_0_0/0.35)]">
      <div ref={box} className="relative w-full ring-2 ring-[#2a1f14]" style={{ aspectRatio: `${lengthM} / ${widthM}` }}>
        <canvas ref={canvas} className="absolute inset-0 size-full" aria-hidden="true" />

        {/* Row letters and column numbers, outside the boundary */}
        {Array.from({ length: map.rows }, (_, r) =>
          r % everyRow === 0 ? (
            <span key={`r${r}`} aria-hidden="true" className="absolute right-full mr-2 -translate-y-1/2 font-mono text-[10px] font-semibold text-cream/85" style={{ top: pct((r + 0.5) * map.cellM, widthM) }}>
              {cellCode(r, 0).replace(/\d+$/, '')}
            </span>
          ) : null,
        )}
        {Array.from({ length: map.cols }, (_, c) =>
          c % everyCol === 0 ? (
            <span key={`c${c}`} aria-hidden="true" className="absolute bottom-full mb-1 -translate-x-1/2 font-mono text-[10px] font-semibold text-cream/85" style={{ left: pct((c + 0.5) * map.cellM, lengthM) }}>
              {c + 1}
            </span>
          ) : null,
        )}

        {/* One focusable button per grid, so the map works by keyboard and screen reader as well as by tap */}
        {buttons && (
          <div role="group" aria-label={`Field map, ${map.rows} rows by ${map.cols} columns of ${map.cellM} m grids`} className="absolute inset-0">
            {map.cells.map((c, i) => {
              const x0 = c.col * map.cellM
              const y0 = c.row * map.cellM
              return (
                <button
                  key={i}
                  type="button"
                  aria-label={cellText(c)}
                  onClick={() => onSelect(c.row, c.col)}
                  onMouseEnter={() => setHover(i)}
                  onMouseLeave={() => setHover((h) => (h === i ? null : h))}
                  onFocus={() => setHover(i)}
                  onBlur={() => setHover((h) => (h === i ? null : h))}
                  className="absolute cursor-pointer outline-offset-[-2px] hover:bg-cream/15 focus-visible:outline-2 focus-visible:outline-cream"
                  style={{ left: pct(x0, lengthM), top: pct(y0, widthM), width: pct(Math.min(map.cellM, lengthM - x0), lengthM), height: pct(Math.min(map.cellM, widthM - y0), widthM) }}
                />
              )
            })}
          </div>
        )}

        {selected && (
          <div
            aria-hidden="true"
            className="pointer-events-none absolute rounded-[3px] outline-2 outline-cream shadow-[0_0_0_4px_rgb(42_31_20/0.75)]"
            style={{
              left: pct(selected.col * map.cellM, lengthM),
              top: pct(selected.row * map.cellM, widthM),
              width: pct(Math.min(map.cellM, lengthM - selected.col * map.cellM), lengthM),
              height: pct(Math.min(map.cellM, widthM - selected.row * map.cellM), widthM),
            }}
          />
        )}

        {map.pins.map((p) => (
          <Pin key={`${p.row}-${p.col}`} pin={p} left={pct(p.x, lengthM)} top={pct(p.y, widthM)} onClick={() => onSelect(p.row, p.col)} />
        ))}

        {hovered && <CellTip cell={hovered} left={((hovered.col + 0.5) * map.cellM) / lengthM} top={(hovered.row * map.cellM) / widthM} />}

        {/* Scale bar and north arrow, below the field */}
        <div className="absolute left-0 top-full mt-4 flex items-end gap-2 text-cream" role="img" aria-label={`Scale bar: ${scale} metres`}>
          <span className="block h-2 border-x-2 border-b-2 border-cream" style={{ width: `${(scale / lengthM) * size.w}px` }} />
          <span className="font-mono text-[11px] font-semibold leading-none">{scale} m</span>
        </div>
        <div
          className="absolute right-0 top-full mt-2.5 flex items-center gap-1.5 text-cream"
          role="img"
          aria-label={`The rows run at a compass bearing of ${Math.round(map.rotationDeg)} degrees; the arrow points north`}
        >
          <span className="font-mono text-[10px] text-cream/80">rows {Math.round(map.rotationDeg)}°</span>
          <svg viewBox="-12 -12 24 24" className="size-7">
            <circle r="11" fill="rgb(42 31 20 / 0.55)" stroke="currentColor" strokeWidth="1.2" />
            <path d="M0 -8 L4 4 L0 1.5 L-4 4 Z" fill="currentColor" transform={`rotate(${northAngle(map.rotationDeg)})`} />
          </svg>
          <span className="text-[11px] font-bold">N</span>
        </div>
      </div>
    </div>
  )
}

function Pin({ pin: p, left, top, onClick }: { pin: AgbmPin; left: string; top: string; onClick: () => void }) {
  const code = cellCode(p.row, p.col)
  if (p.resolution) {
    return (
      <button
        type="button"
        onClick={onClick}
        aria-label={`${code}: checked by a person, ${p.resolution === 'diseased' && p.resolvedLabel ? diseaseName(p.resolvedLabel) : 'healthy'}`}
        className="absolute z-10 grid size-6 -translate-x-1/2 -translate-y-1/2 cursor-pointer place-items-center rounded-full bg-soil text-cream ring-2 ring-cream"
        style={{ left, top }}
      >
        <Check className="size-3.5" aria-hidden="true" />
      </button>
    )
  }
  return (
    <button
      type="button"
      onClick={onClick}
      aria-label={`${code}: unsure, a person must look. ${REASON_TEXT[p.reason]}.`}
      className="absolute z-10 -translate-x-1/2 -translate-y-full cursor-pointer"
      style={{ left, top }}
    >
      <span className="pin-pulse absolute bottom-0 left-1/2 size-3 -translate-x-1/2 translate-y-1/2 rounded-full" aria-hidden="true" />
      <MapPin className="relative size-7 fill-[#f2b01e] stroke-[2.25] text-soil drop-shadow-[0_1px_1px_rgb(0_0_0/0.45)]" aria-hidden="true" />
    </button>
  )
}

function CellTip({ cell: c, left, top }: { cell: AgbmCell; left: number; top: number }) {
  const align = left < 0.18 ? 'translate-x-0' : left > 0.82 ? '-translate-x-full' : '-translate-x-1/2'
  return (
    <div
      role="tooltip"
      className={`pointer-events-none absolute z-20 w-max max-w-56 -translate-y-full rounded-xl bg-card px-3 py-2 text-[12px] leading-snug text-soil shadow-[0_3px_0_rgb(58_52_40/0.25)] ring-1 ring-line ${align}`}
      style={{ left: `${left * 100}%`, top: `calc(${top * 100}% - 6px)` }}
    >
      <p className="font-semibold">
        <span className="font-mono">{cellCode(c.row, c.col)}</span> · {STATUS_TEXT[c.status]}
        {c.resolved ? ' (checked)' : ''}
      </p>
      {c.status !== 'unscanned' && (
        <>
          {c.dominant && <p>{diseaseName(c.dominant)}</p>}
          <p className="tabular-nums text-bark">
            {c.healthy} healthy · {c.diseased} diseased · {c.unsure} unsure
          </p>
        </>
      )}
    </div>
  )
}

const ramp = `linear-gradient(90deg, ${Array.from({ length: 11 }, (_, i) => `rgb(${heatColor(i / 10).join(' ')}) ${i * 10}%`).join(', ')})`

export function MapLegend() {
  return (
    <div className="space-y-2.5 text-[12px] text-bark">
      <div>
        <p className="font-semibold text-soil">Share of a grid’s photos that showed disease, blended between grid centres</p>
        <div className="mt-1.5 h-3 max-w-md rounded-full ring-1 ring-line" style={{ background: ramp }} aria-hidden="true" />
        <div className="mt-1 flex max-w-md justify-between">
          {HEAT_STOPS.map((s) => (
            <span key={s.label}>{s.label}</span>
          ))}
        </div>
      </div>
      <ul className="flex flex-wrap gap-x-4 gap-y-1.5">
        <li className="flex items-center gap-1.5">
          <span className="hatch size-4 rounded-[4px]" aria-hidden="true" />
          Not scanned
        </li>
        <li className="flex items-center gap-1.5">
          <MapPin className="size-4 fill-[#f2b01e] text-soil" aria-hidden="true" />
          Unsure: a person must look
        </li>
        <li className="flex items-center gap-1.5">
          <span className="grid size-4 place-items-center rounded-full bg-soil text-cream" aria-hidden="true">
            <Check className="size-2.5" />
          </span>
          Checked by a person
        </li>
      </ul>
    </div>
  )
}
