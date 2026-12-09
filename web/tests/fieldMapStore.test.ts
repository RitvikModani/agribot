import { readFileSync } from 'node:fs'
import { describe, expect, it, vi } from 'vitest'
import { createFieldMapStore } from '../src/lib/fieldMapStore'
import type { DataSource, FieldMapIndex, ScanInfo } from '../src/data/types'

const DEMO = new URL('../public/fieldmaps/', import.meta.url)
const raw = JSON.parse(readFileSync(new URL('index.json', DEMO), 'utf8')) as { sessions: Omit<ScanInfo, 'rowEnds'>[] } & Omit<FieldMapIndex, 'scans'>
const index: FieldMapIndex = { demo: raw.demo, note: raw.note, fields: raw.fields, seasons: raw.seasons, scans: raw.sessions.map((s) => ({ ...s, rowEnds: 0 })) }
const bytes = (s: ScanInfo) => {
  const b = readFileSync(new URL(s.mapPath!, DEMO))
  return b.buffer.slice(b.byteOffset, b.byteOffset + b.byteLength) as ArrayBuffer
}

function fakeSource(kind: DataSource['kind'] = 'replay') {
  const src = {
    kind,
    listFieldMaps: vi.fn(async () => structuredClone(index)),
    getFieldMapFile: vi.fn(async (s: ScanInfo) => bytes(s)),
    resolvePin: vi.fn(async () => {}),
  }
  return src as typeof src & DataSource
}

const last = index.scans[index.scans.length - 1]
const firstPotato = index.scans[0]

describe('the field-map store', () => {
  it('reads the index once, on first use', async () => {
    const src = fakeSource()
    const store = createFieldMapStore(src, null)
    expect(src.listFieldMaps).not.toHaveBeenCalled() // nothing is fetched until the tab opens
    await Promise.all([store.ensure(), store.ensure()])
    expect(src.listFieldMaps).toHaveBeenCalledTimes(1)
    expect(store.index?.scans).toHaveLength(13)
  })

  it('fetches a map file once per version and decodes it', async () => {
    const src = fakeSource()
    const store = createFieldMapStore(src, null)
    const [a, b] = await Promise.all([store.load(last), store.load(last)])
    expect(a.sessionId).toBe(last.id)
    expect(b).toBe(a)
    expect(src.getFieldMapFile).toHaveBeenCalledTimes(1)
    await store.load({ ...last, mapVersion: 'newer' })
    expect(src.getFieldMapFile).toHaveBeenCalledTimes(2) // a new version is a new file
  })

  it('keeps maps in a persistent cache keyed by version', async () => {
    const kept = new Map<string, ArrayBuffer>()
    const cache = { get: async (k: string) => kept.get(k) ?? null, put: async (k: string, v: ArrayBuffer) => void kept.set(k, v) }
    await createFieldMapStore(fakeSource(), cache).load(last)
    expect([...kept.keys()]).toEqual([`${last.id}@${last.mapVersion}`])
    const src = fakeSource()
    const m = await createFieldMapStore(src, cache).load(last) // a reload: straight from the cache
    expect(src.getFieldMapFile).not.toHaveBeenCalled()
    expect(m.sessionId).toBe(last.id)
  })

  it('in replay, a resolved pin updates the cell for everyone reading the store', async () => {
    const src = fakeSource('replay')
    const store = createFieldMapStore(src, null)
    await store.ensure()
    const before = await store.load(last)
    const pin = before.pins.find((p) => !p.resolution)!
    const seen = vi.fn()
    store.subscribe(seen)
    await store.resolve(last, { row: pin.row, col: pin.col, status: 'diseased', label: 'Tomato___Late_blight', at: 1 })
    expect(src.resolvePin).toHaveBeenCalledWith(last.id, expect.objectContaining({ row: pin.row, col: pin.col }))
    expect(seen).toHaveBeenCalled()
    const after = await store.load(last)
    expect(after.cells[pin.row * after.cols + pin.col]).toMatchObject({ status: 'diseased', resolved: true, dominant: 'Tomato___Late_blight' })
    expect(src.getFieldMapFile).toHaveBeenCalledTimes(1) // the overlay, not a refetch
  })

  it('refuses a verdict before telling the server when it names another crop’s disease or an archived season', async () => {
    const src = fakeSource('replay')
    const store = createFieldMapStore(src, null)
    await store.ensure()
    const m = await store.load(last)
    const pin = m.pins.find((p) => !p.resolution)!
    await expect(store.resolve(last, { row: pin.row, col: pin.col, status: 'diseased', label: 'Potato___Late_blight', at: 1 })).rejects.toThrow(/tomato/i)
    const potato = await store.load(firstPotato)
    const pp = potato.pins[0]
    await expect(store.resolve(firstPotato, { row: pp.row, col: pp.col, status: 'healthy', label: null, at: 1 })).rejects.toThrow(/read-only/)
    expect(src.resolvePin).not.toHaveBeenCalled()
  })

  it('live: after the server rebuilds the map, it reads the index again for the new version', async () => {
    const src = fakeSource('supabase')
    const store = createFieldMapStore(src, null)
    await store.ensure()
    const m = await store.load(last)
    const pin = m.pins.find((p) => !p.resolution)!
    await store.resolve(last, { row: pin.row, col: pin.col, status: 'healthy', label: null, at: 1 })
    expect(src.listFieldMaps).toHaveBeenCalledTimes(2)
  })
})
