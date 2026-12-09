import { useEffect, useState, useSyncExternalStore } from 'react'
import type { AgbmMap } from '../lib/agbm'
import { browserMapCache, createFieldMapStore, type FieldMapStore } from '../lib/fieldMapStore'
import type { DataSource, ScanInfo } from '../data/types'

const stores = new WeakMap<DataSource, FieldMapStore>()

/** The field-map store for this source, shared by every screen that reads it. */
export function fieldMapStore(source: DataSource): FieldMapStore {
  let s = stores.get(source)
  if (!s) {
    s = createFieldMapStore(source, browserMapCache())
    stores.set(source, s)
  }
  return s
}

/** The index of fields, seasons and scans; read the first time a screen that shows it opens. */
export function useFieldMaps(source: DataSource) {
  const store = fieldMapStore(source)
  const rev = useSyncExternalStore(store.subscribe, () => store.rev)
  useEffect(() => {
    void store.ensure()
  }, [store])
  return { store, index: store.index, error: store.error, rev }
}

const keyOf = (scans: (ScanInfo | null | undefined)[], rev: number) => `${scans.map((s) => (s ? `${s.id}@${s.mapVersion}` : '-')).join(',')}#${rev}`

/** One scan's decoded map. Null while loading: never another scan's (or another crop's) map in its place. */
export function useAgbm(store: FieldMapStore, scan: ScanInfo | null | undefined, rev: number) {
  const key = keyOf([scan], rev)
  const [state, setState] = useState<{ key: string; map: AgbmMap | null; error: string | null }>({ key: '', map: null, error: null })
  useEffect(() => {
    if (!scan?.mapPath) return
    let live = true
    store.load(scan).then(
      (map) => live && setState({ key, map, error: null }),
      (e: unknown) => live && setState({ key, map: null, error: e instanceof Error ? e.message : String(e) }),
    )
    return () => {
      live = false
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps -- the key covers scan and rev
  }, [store, key])
  const mine = state.key === key
  return { map: mine ? state.map : null, error: mine ? state.error : null, loading: !!scan?.mapPath && !mine }
}

/** Every mapped scan of one season, oldest first (for hotspots and a grid's history). */
export function useSeasonMaps(store: FieldMapStore, scans: ScanInfo[], rev: number): AgbmMap[] | null {
  const mapped = scans.filter((s) => s.mapPath)
  const key = keyOf(mapped, rev)
  const [state, setState] = useState<{ key: string; maps: AgbmMap[] | null }>({ key: '', maps: null })
  useEffect(() => {
    let live = true
    Promise.all(mapped.map((s) => store.load(s))).then(
      (maps) => live && setState({ key, maps }),
      () => live && setState({ key, maps: null }),
    )
    return () => {
      live = false
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps -- the key covers the scans and rev
  }, [store, key])
  return state.key === key ? state.maps : null
}
