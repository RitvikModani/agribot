/**
 * One store per data source, shared by the Field Map tab and the Field Log: the index of fields, seasons and scans
 * (read on first use, not at start-up), each scan's decoded map (fetched once per version, kept across reloads in
 * the browser's Cache Storage), and pins a person resolved.
 */
import { decodeAgbm, type AgbmMap } from './agbm'
import { applyResolution, type PinVerdict } from './fieldGrid'
import type { DataSource, FieldMapIndex, ScanInfo } from '../data/types'

/** Somewhere to keep map files between visits, keyed by "scanId@version". */
export interface MapCache {
  get(key: string): Promise<ArrayBuffer | null>
  put(key: string, bytes: ArrayBuffer): Promise<void>
}

export interface FieldMapStore {
  readonly index: FieldMapIndex | null
  readonly error: string | null
  /** Bumps whenever the index or a resolution changes: re-read maps then. */
  readonly rev: number
  ensure(): Promise<void>
  reload(): Promise<void>
  load(scan: ScanInfo): Promise<AgbmMap>
  resolve(scan: ScanInfo, verdict: PinVerdict): Promise<void>
  subscribe(listener: () => void): () => void
}

const message = (e: unknown) => (e instanceof Error ? e.message : String(e))

/** The browser's Cache Storage, when there is one. */
export function browserMapCache(): MapCache | null {
  if (typeof caches === 'undefined') return null
  const url = (key: string) => `${location.origin}/__agribot-fieldmaps/${encodeURIComponent(key)}`
  return {
    async get(key) {
      const hit = await (await caches.open('agribot-fieldmaps')).match(url(key))
      return hit ? hit.arrayBuffer() : null
    },
    async put(key, bytes) {
      await (await caches.open('agribot-fieldmaps')).put(url(key), new Response(bytes.slice(0)))
    },
  }
}

export function createFieldMapStore(source: DataSource, cache: MapCache | null): FieldMapStore {
  let index: FieldMapIndex | null = null
  let error: string | null = null
  let rev = 0
  let first: Promise<void> | null = null
  const files = new Map<string, Promise<AgbmMap>>()
  const verdicts = new Map<string, PinVerdict[]>() // per scan, oldest first
  const listeners = new Set<() => void>()
  const emit = () => {
    rev++
    listeners.forEach((l) => l())
  }

  async function reload() {
    try {
      index = await source.listFieldMaps()
      error = null
    } catch (e) {
      error = message(e)
    }
    emit()
  }

  async function bytesOf(scan: ScanInfo, key: string): Promise<ArrayBuffer> {
    const kept = await cache?.get(key).catch(() => null)
    if (kept) return kept
    const fresh = await source.getFieldMapFile(scan)
    await cache?.put(key, fresh).catch(() => {}) // a full or blocked cache only costs a refetch next time
    return fresh
  }

  function base(scan: ScanInfo): Promise<AgbmMap> {
    const key = `${scan.id}@${scan.mapVersion ?? ''}`
    let p = files.get(key)
    if (!p) {
      p = bytesOf(scan, key).then(decodeAgbm)
      files.set(key, p)
      p.catch(() => files.delete(key)) // a failed fetch is retried next time
    }
    return p
  }

  const memo = new Map<string, { from: AgbmMap; n: number; out: AgbmMap }>()
  async function load(scan: ScanInfo): Promise<AgbmMap> {
    const m = await base(scan)
    const mine = verdicts.get(scan.id) ?? []
    if (!mine.length) return m
    const hit = memo.get(scan.id)
    if (hit && hit.from === m && hit.n === mine.length) return hit.out
    let out = m
    for (const v of mine) {
      try {
        out = applyResolution(out, v)
      } catch {
        /* a newer map from the server no longer has this pin: its own answer stands */
      }
    }
    memo.set(scan.id, { from: m, n: mine.length, out })
    return out
  }

  async function resolve(scan: ScanInfo, v: PinVerdict) {
    const season = index?.seasons.find((s) => s.id === scan.seasonId)
    if (season?.endedAt) throw new Error('That season is over: past crops are read-only.')
    applyResolution(await load(scan), v) // throws on another crop's disease or a cell with no pin
    await source.resolvePin(scan.id, v)
    verdicts.set(scan.id, [...(verdicts.get(scan.id) ?? []), v])
    if (source.kind === 'supabase') await reload() // the server rebuilt the map: a new version to fetch
    else emit()
  }

  return {
    get index() {
      return index
    },
    get error() {
      return error
    },
    get rev() {
      return rev
    },
    ensure() {
      first ??= reload()
      return first
    },
    reload,
    load,
    resolve,
    subscribe(l) {
      listeners.add(l)
      return () => listeners.delete(l)
    },
  }
}
