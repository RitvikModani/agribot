import { readFileSync } from 'node:fs'
import { gunzipSync, gzipSync } from 'node:zlib'
import { describe, expect, it } from 'vitest'
import { AgbmError, decodeAgbm, parseAgbm, REASONS } from '../src/lib/agbm'
import { REASON_TEXT } from '../src/lib/fieldGrid'

// Written by the Python encoder (api/tests/agbm_sample.py); the Python tests check it still matches.
const gz = new Uint8Array(readFileSync(new URL('./fixtures/agbm-sample.agbm.gz', import.meta.url)))
const expected = JSON.parse(readFileSync(new URL('./fixtures/agbm-sample.json', import.meta.url), 'utf8'))
const raw = new Uint8Array(gunzipSync(gz))

describe('.agbm v2 decoder', () => {
  it('reads the file the Python encoder wrote, number for number', async () => {
    expect(await decodeAgbm(gz)).toEqual(expected)
  })

  it('takes an ArrayBuffer straight from fetch', async () => {
    const buffer = gz.buffer.slice(gz.byteOffset, gz.byteOffset + gz.byteLength)
    const map = await decodeAgbm(buffer)
    expect([map.rows, map.cols, map.crop, map.cells.length]).toEqual([3, 4, 'Tomato', 12])
  })

  it('reads a map the server sent with Content-Encoding: gzip (the browser already unzipped it)', async () => {
    const inflated = new Uint8Array(gunzipSync(gz))
    expect(await decodeAgbm(inflated)).toEqual(expected)
    expect(await decodeAgbm(inflated.buffer.slice(inflated.byteOffset, inflated.byteOffset + inflated.byteLength))).toEqual(expected)
  })

  it('keeps the human-resolved flag and the unsure reasons', async () => {
    const map = await decodeAgbm(gz)
    const resolved = map.cells.find((c) => c.resolved)
    expect(resolved).toMatchObject({ row: 1, col: 2, status: 'diseased', dominant: 'Tomato___Late_blight' })
    expect(map.cells.filter((c) => c.status === 'unsure').map((c) => c.reason)).toEqual([
      'blurry', 'too_few_frames', 'wrong_crop',
    ])
    expect(map.pins[1]).toMatchObject({ resolution: 'diseased', resolvedLabel: 'Tomato___Late_blight' })
  })

  it('refuses things that are not field maps', async () => {
    await expect(decodeAgbm(new Uint8Array([1, 2, 3]))).rejects.toThrow(/not an AgriBot field map/)
    await expect(decodeAgbm(gz.slice(0, 40))).rejects.toThrow(/damaged/)
    expect(() => parseAgbm(new TextEncoder().encode('NOPE'))).toThrow(AgbmError)
  })

  it('names the version it cannot read, including the old v1 readings file', () => {
    const v1 = raw.slice()
    v1[4] = 1
    expect(() => parseAgbm(v1)).toThrow(/version 1/)
  })

  it('refuses a file cut short or with bytes left over', () => {
    expect(() => parseAgbm(raw.slice(0, 150))).toThrow(/cut short/)
    const longer = new Uint8Array(raw.length + 1)
    longer.set(raw)
    expect(() => parseAgbm(longer)).toThrow(/extra bytes/)
  })

  it('reads a field with no GPS anchor as null lat/lng', async () => {
    const noAnchor = raw.slice()
    noAnchor[5] = 0
    const map = await decodeAgbm(new Uint8Array(gzipSync(noAnchor)))
    expect([map.originLat, map.originLng]).toEqual([null, null])
  })
})

describe('unsure reasons', () => {
  it('matches the server list, in the same order, so stored numbers decode right', () => {
    expect([...REASONS]).toEqual([
      'low_confidence', 'close_call', 'wrong_crop', 'blurry', 'dark', 'too_few_frames', 'split_votes', 'crop_not_validated',
    ])
  })

  it('explains a disease the app is not yet allowed to name', () => {
    expect(REASON_TEXT.crop_not_validated).toBe('Needs a person: AgriBot isn’t proven on this crop')
  })
})
