import type { Severity } from './diagnosis'
import type { MapTone, Reading } from './fieldMap'

/**
 * The field map as a small binary document (.agbm), so a season of checks costs bytes, not photos.
 *
 *   header   "AGBM", u8 version (1)
 *            u8 crop count, then each crop: u8 byte length + UTF-8 name
 *            u8 problem count (max 15), then each: u8 byte length + UTF-8 name
 *            u32 reading count
 *   reading  8 bytes, little-endian:
 *            u32 minutes since 1970 · u8 row · u8 stretch · u8 crop index
 *            u8 packed: tone (bits 6-7) · severity (bits 4-5) · problem index (bits 0-3, 0 = none)
 *
 * The map screen draws from the decoded bytes, so what you see is exactly what would be stored.
 */

export const MAGIC = 'AGBM'
export const VERSION = 1
export const READING_BYTES = 8
const MAX_PROBLEMS = 15
const OTHER = 'Other problems'

const TONES: MapTone[] = ['healthy', 'disease', 'uncertain']
const SEVERITIES: (Severity | null)[] = [null, 'mild', 'moderate', 'severe']

const enc = new TextEncoder()
const dec = new TextDecoder()

/** Names as length-prefixed UTF-8, each cut to 255 bytes on a character boundary. */
function nameBytes(name: string): Uint8Array {
  let b = enc.encode(name)
  while (b.length > 255) b = enc.encode((name = name.slice(0, -1)))
  return b
}

export function encodeMap(readings: Reading[]): Uint8Array {
  const crops = [...new Set(readings.map((r) => r.crop))]
  // The 14 most common problems get their own index; the rest share "Other problems".
  const freq = new Map<string, number>()
  for (const r of readings) if (r.problem) freq.set(r.problem, (freq.get(r.problem) ?? 0) + 1)
  let problems = [...freq.entries()].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0])).map(([p]) => p)
  if (problems.length > MAX_PROBLEMS) problems = [...problems.slice(0, MAX_PROBLEMS - 1), OTHER]

  const names = [...crops, ...problems].map(nameBytes)
  const headerLen = 4 + 1 + 1 + 1 + names.reduce((n, b) => n + 1 + b.length, 0) + 4
  const out = new Uint8Array(headerLen + readings.length * READING_BYTES)
  const view = new DataView(out.buffer)
  let o = 0
  out.set(enc.encode(MAGIC), o)
  o += 4
  out[o++] = VERSION
  const writeNames = (list: Uint8Array[]) => {
    out[o++] = list.length
    for (const b of list) {
      out[o++] = b.length
      out.set(b, o)
      o += b.length
    }
  }
  writeNames(names.slice(0, crops.length))
  writeNames(names.slice(crops.length))
  view.setUint32(o, readings.length, true)
  o += 4

  const cropIdx = new Map(crops.map((c, i) => [c, i]))
  const probIdx = new Map(problems.map((p, i) => [p, i + 1]))
  for (const r of readings) {
    view.setUint32(o, Math.round(r.at / 60_000), true)
    out[o + 4] = r.row
    out[o + 5] = r.col
    out[o + 6] = cropIdx.get(r.crop)!
    const p = r.problem ? (probIdx.get(r.problem) ?? probIdx.get(OTHER) ?? 0) : 0
    out[o + 7] = (TONES.indexOf(r.tone) << 6) | (SEVERITIES.indexOf(r.severity) << 4) | p
    o += READING_BYTES
  }
  return out
}

export function decodeMap(bytes: Uint8Array): Reading[] {
  const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength)
  if (bytes.length < 11 || dec.decode(bytes.subarray(0, 4)) !== MAGIC) throw new Error('Not an AgriBot field map')
  let o = 4
  const version = bytes[o++]
  if (version !== VERSION) throw new Error(`Field map version ${version} is newer than this app`)
  const readNames = () => {
    const n = bytes[o++]
    const list: string[] = []
    for (let i = 0; i < n; i++) {
      const len = bytes[o++]
      list.push(dec.decode(bytes.subarray(o, o + len)))
      o += len
    }
    return list
  }
  const crops = readNames()
  const problems = readNames()
  const count = view.getUint32(o, true)
  o += 4
  if (bytes.length !== o + count * READING_BYTES) throw new Error('Field map is cut short or padded')
  const readings: Reading[] = []
  for (let i = 0; i < count; i++, o += READING_BYTES) {
    const packed = bytes[o + 7]
    const p = packed & 0x0f
    readings.push({
      at: view.getUint32(o, true) * 60_000,
      row: bytes[o + 4],
      col: bytes[o + 5],
      crop: crops[bytes[o + 6]],
      tone: TONES[packed >> 6],
      severity: SEVERITIES[(packed >> 4) & 0x03],
      problem: p ? problems[p - 1] : null,
    })
  }
  return readings
}
