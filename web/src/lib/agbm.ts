/**
 * Decoder for the .agbm field-map file, version 2 (the encoder is api/app/fieldmap/codec.py; its docstring is the
 * byte-by-byte layout). One file = one field + season + scan session: a grid of per-cell counts, the unsure pins,
 * the season's per-disease trend and the disease names. Little-endian, gzipped. Decoded in the browser, so the
 * server only ever stores and sends these few hundred bytes.
 */

export const AGBM_VERSION = 2
const NONE = 255
const HEADER = 92
const CELL = 16
const PIN = 40

export const STATUSES = ['unscanned', 'healthy', 'diseased', 'unsure'] as const
export type CellStatus = (typeof STATUSES)[number]
/** Stored by number: only ever appended to (api/app/fieldmap/unsure.py REASONS). */
export const REASONS = [
  'low_confidence', 'close_call', 'wrong_crop', 'blurry', 'dark', 'too_few_frames', 'split_votes', 'crop_not_validated',
] as const
export type UnsureReason = (typeof REASONS)[number] | 'unknown'

export interface AgbmCell {
  row: number
  col: number
  scans: number
  healthy: number
  diseased: number
  unsure: number
  /** PlantVillage label of the commonest disease seen here, also on a mostly healthy cell. */
  dominant: string | null
  meanConf: number
  lastAt: number
  status: CellStatus
  reason: UnsureReason | null
  /** A person decided this cell. */
  resolved: boolean
}

export interface AgbmPin {
  row: number
  col: number
  x: number
  y: number
  lat: number | null
  lng: number | null
  at: number
  reason: UnsureReason
  resolution: 'healthy' | 'diseased' | null
  resolvedLabel: string | null
  resolvedAt: number
}

export interface AgbmTrend {
  startedAt: number
  scanned: number
  diseased: number
  /** Cells per disease, in `diseases` order. */
  affected: number[]
}

export interface AgbmMap {
  fieldId: string
  seasonId: string
  sessionId: string
  crop: string
  originLat: number | null
  originLng: number | null
  rotationDeg: number
  rows: number
  cols: number
  cellM: number
  createdAt: number
  sessionStartedAt: number
  sessionIndex: number
  cells: AgbmCell[]
  pins: AgbmPin[]
  trend: AgbmTrend[]
  /** This season's crop's PlantVillage disease labels; disease ids index this list. */
  diseases: string[]
}

export class AgbmError extends Error {
  override name = 'AgbmError'
}

const RESOLUTIONS = [null, 'healthy', 'diseased'] as const
const utf8 = new TextDecoder('utf-8', { fatal: true })

function uuid(b: Uint8Array): string {
  const h = Array.from(b, (x) => x.toString(16).padStart(2, '0')).join('')
  return `${h.slice(0, 8)}-${h.slice(8, 12)}-${h.slice(12, 16)}-${h.slice(16, 20)}-${h.slice(20)}`
}

class Reader {
  at = 0
  private bytes: Uint8Array
  private view: DataView
  constructor(bytes: Uint8Array) {
    this.bytes = bytes
    this.view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength)
  }
  need(n: number) {
    if (this.at + n > this.bytes.length) throw new AgbmError('field map is cut short')
  }
  u8() { this.need(1); return this.view.getUint8(this.at++) }
  u16() { this.need(2); const v = this.view.getUint16(this.at, true); this.at += 2; return v }
  u32() { this.need(4); const v = this.view.getUint32(this.at, true); this.at += 4; return v }
  f32() { this.need(4); const v = this.view.getFloat32(this.at, true); this.at += 4; return v }
  f64() { this.need(8); const v = this.view.getFloat64(this.at, true); this.at += 8; return v }
  raw(n: number) { this.need(n); const v = this.bytes.subarray(this.at, this.at + n); this.at += n; return v }
  text() {
    const n = this.u8()
    const b = this.raw(n)
    try {
      return utf8.decode(b)
    } catch {
      throw new AgbmError('field map is damaged')
    }
  }
}

const opt = (v: number) => (Number.isNaN(v) ? null : v)

/** Parse the bytes inside the gzip. */
export function parseAgbm(raw: Uint8Array): AgbmMap {
  if (raw.length < 4 || String.fromCharCode(raw[0], raw[1], raw[2], raw[3]) !== 'AGBM') {
    throw new AgbmError('not an AgriBot field map')
  }
  if (raw.length > 4 && raw[4] !== AGBM_VERSION) {
    throw new AgbmError(`field map version ${raw[4]} isn't supported (this app reads version ${AGBM_VERSION})`)
  }
  const r = new Reader(raw)
  r.need(HEADER)
  r.at = 5
  const flags = r.u8()
  const fieldId = uuid(r.raw(16))
  const seasonId = uuid(r.raw(16))
  const sessionId = uuid(r.raw(16))
  const lat = r.f64()
  const lng = r.f64()
  const rotationDeg = r.f32()
  const rows = r.u16()
  const cols = r.u16()
  const cellM = r.f32()
  const createdAt = r.u32()
  const sessionStartedAt = r.u32()
  const sessionIndex = r.u16()
  const crop = r.text()

  r.need(rows * cols * CELL)
  const rawCells = Array.from({ length: rows * cols }, () => ({
    scans: r.u16(), healthy: r.u16(), diseased: r.u16(), unsure: r.u16(), dominant: r.u8(), conf: r.u8(),
    lastAt: r.u32(), status: r.u8(), reason: r.u8(),
  }))
  const pinCount = r.u16()
  r.need(pinCount * PIN)
  const rawPins = Array.from({ length: pinCount }, () => {
    const p = {
      row: r.u16(), col: r.u16(), x: r.f32(), y: r.f32(), lat: r.f64(), lng: r.f64(), at: r.u32(), reason: r.u8(),
      resolution: r.u8(), label: r.u8(), resolvedAt: 0,
    }
    r.at += 1 // pad
    p.resolvedAt = r.u32()
    return p
  })
  const sessions = r.u16()
  const diseaseCount = r.u8()
  const trend: AgbmTrend[] = Array.from({ length: sessions }, () => ({
    startedAt: r.u32(), scanned: r.u16(), diseased: r.u16(),
    affected: Array.from({ length: diseaseCount }, () => r.u16()),
  }))
  const nameCount = r.u8()
  const diseases = Array.from({ length: nameCount }, () => r.text())
  if (r.at !== raw.length) throw new AgbmError('field map has extra bytes at the end')
  if (nameCount !== diseaseCount) throw new AgbmError("field map's disease table doesn't match its trend")

  const name = (i: number) => {
    if (i === NONE) return null
    if (i >= diseases.length) throw new AgbmError("field map names a disease it doesn't list")
    return diseases[i]
  }
  const reason = (i: number): UnsureReason | null => (i === NONE ? null : (REASONS[i] ?? 'unknown'))

  const hasAnchor = (flags & 1) === 1
  return {
    fieldId, seasonId, sessionId, crop,
    originLat: hasAnchor ? lat : null,
    originLng: hasAnchor ? lng : null,
    rotationDeg, rows, cols, cellM, createdAt, sessionStartedAt, sessionIndex,
    cells: rawCells.map((c, i) => ({
      row: Math.floor(i / cols), col: i % cols, scans: c.scans, healthy: c.healthy, diseased: c.diseased,
      unsure: c.unsure, dominant: name(c.dominant), meanConf: c.conf / 255, lastAt: c.lastAt,
      status: STATUSES[c.status & 3], reason: reason(c.reason), resolved: (c.status & 0x80) !== 0,
    })),
    pins: rawPins.map((p) => ({
      row: p.row, col: p.col, x: p.x, y: p.y, lat: opt(p.lat), lng: opt(p.lng), at: p.at,
      reason: reason(p.reason) ?? 'too_few_frames', resolution: RESOLUTIONS[p.resolution] ?? null,
      resolvedLabel: name(p.label), resolvedAt: p.resolvedAt,
    })),
    trend, diseases,
  }
}

/** "AGBM": the file is already unzipped (a server that sends .gz with Content-Encoding: gzip gets it unzipped by the browser). */
const isRawAgbm = (b: Uint8Array) => b.length >= 4 && b[0] === 0x41 && b[1] === 0x47 && b[2] === 0x42 && b[3] === 0x4d

async function gunzip(bytes: Uint8Array): Promise<Uint8Array> {
  if (isRawAgbm(bytes)) return bytes
  if (bytes.length < 2 || bytes[0] !== 0x1f || bytes[1] !== 0x8b) throw new AgbmError('not an AgriBot field map')
  try {
    const stream = new Blob([bytes.slice()]).stream().pipeThrough(new DecompressionStream('gzip'))
    return new Uint8Array(await new Response(stream).arrayBuffer())
  } catch {
    throw new AgbmError('field map is damaged')
  }
}

/** Unzip and parse a downloaded .agbm.gz. */
export async function decodeAgbm(data: ArrayBuffer | Uint8Array): Promise<AgbmMap> {
  return parseAgbm(await gunzip(data instanceof Uint8Array ? data : new Uint8Array(data)))
}
