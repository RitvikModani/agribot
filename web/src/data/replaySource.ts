import type { AiResult } from '../lib/diagnosis'
import type { LabelKey } from '../lib/labels'
import type { Verdict } from '../lib/status'
import type { Capture, DataSource, Device, DeviceState, FieldInfo, ScanInfo, SeasonInfo, Subscription } from './types'

/** Precomputed by web/scripts/build_replay.py with the real ONNX model and API preprocessing. */
interface ReplayItem {
  file: string
  label: LabelKey
  confidence: number
  verdict: Verdict
  leaf_fraction: number
  top3: { label: LabelKey; confidence: number }[]
  truth: LabelKey | null
  source: string
  /** Gemini's real answer about this photo, asked once ahead of time by api/scripts/demo_gemini.py. */
  ai?: AiResult
  ai_model?: string | null
  ai_at?: string
  ai_place?: string
}

/** A demo leaf shows Gemini's recorded answer the way a rover photo shows Gemini's; without one, the tomato model's. */
export function replayDiagnosis(item: { ai?: AiResult; ai_model?: string | null }): Pick<Capture, 'aiStatus' | 'ai' | 'aiModel'> {
  return item.ai ? { aiStatus: 'done', ai: item.ai, aiModel: item.ai_model ?? null } : { aiStatus: 'skipped', ai: null, aiModel: null }
}

/** A demo-season leaf (web/scripts/build_season.py): `day` days ago, in grid cell `bed` ("B3"). Verdicts are the real model's. */
interface SeasonItem extends ReplayItem {
  day: number
  bed: string
}

/** web/public/fieldmaps/index.json, written by api/scripts/simulate_field.py. */
interface ReplayFieldIndex {
  demo: boolean
  note?: string
  fields: FieldInfo[]
  seasons: SeasonInfo[]
  sessions: (Omit<ScanInfo, 'rowEnds'> & { rowEnds?: number })[]
}

const REPLAY_READ_ONLY = 'Replay shows a simulated demo field. Connect the rover (turn Replay off) to change fields or run scans.'

const CAPTURE_DELAY_MS = 1400
const MODEL_VERSION = 'tomato-tm-v1'
const SEASON_STRETCHES = 5

/**
 * When a demo-season leaf was "taken": `day` days before now, on the 7:30 patrol. A grid cell ("B3") is one minute
 * after the one before it, bed by bed (A1…A5, B1…); an old "bed-3" tag is six minutes per bed.
 */
export function seasonTime(item: { day: number; bed: string }, now: number): string {
  const d = new Date(now)
  d.setDate(d.getDate() - item.day)
  const cell = item.bed.match(/^([A-Z])(\d+)$/)
  const minute = cell
    ? (cell[1].charCodeAt(0) - 65) * SEASON_STRETCHES + Number(cell[2]) - 1
    : ((Number(item.bed.replace(/\D/g, '')) || 1) - 1) * 6
  d.setHours(7, 30 + minute, 0, 0)
  return d.toISOString()
}

/**
 * Offline stand-in for the backend: a simulated rover that "captures" recorded
 * samples. Used for local development and as the on-stage fallback when the
 * network dies. The UI always shows a REPLAY banner while this is active.
 */
export function createReplaySource(base: string): DataSource {
  const iso = (msAgo = 0) => new Date(Date.now() - msAgo).toISOString()
  const device: Device = { id: 'replay-rover', name: 'AgriBot · replay', createdAt: iso(86_400_000), lastSeenAt: iso(), revokedAt: null, localIp: null }
  let state: DeviceState = {
    deviceId: device.id,
    patrolOn: false,
    patrolIntervalS: 10,
    captureRequestedAt: null,
    plantTag: 'demo-bed',
    camExposure: 0,
    camHmirror: false,
    camVflip: false,
  }
  const captures: Capture[] = []
  const listeners = new Set<Subscription>()
  let items: ReplayItem[] = []
  let cursor = 0
  let loading: Promise<void> | null = null
  let patrolTimer: ReturnType<typeof setInterval> | undefined

  const emitState = () => listeners.forEach((l) => l.onState({ ...state }))

  const toCapture = (item: ReplayItem, createdAt: string, plantTag: string | null = state.plantTag): Capture => ({
    id: crypto.randomUUID(),
    deviceId: device.id,
    createdAt,
    imagePath: item.file,
    label: item.label,
    confidence: item.confidence,
    verdict: item.verdict,
    leafFraction: item.leaf_fraction,
    top3: item.top3,
    modelVersion: MODEL_VERSION,
    plantTag,
    ...replayDiagnosis(item),
    truth: item.truth,
    source: item.source,
  })

  function load(): Promise<void> {
    loading ??= Promise.all([
      fetch(`${base}replay/replay.json`).then((r) => r.json() as Promise<ReplayItem[]>),
      fetch(`${base}replay/season/season.json`)
        .then((r) => (r.ok ? (r.json() as Promise<SeasonItem[]>) : []))
        .catch(() => [] as SeasonItem[]),
    ]).then(([data, season]) => {
      items = data
      if (season.length) {
        // The demo season gives the field report four weeks to read. Newest first, matching listCaptures order.
        const now = Date.now()
        const seeded = season.map((s) => toCapture(s, seasonTime(s, now), s.bed))
        captures.push(...seeded.sort((a, b) => b.createdAt.localeCompare(a.createdAt)))
        return
      }
      // Without the season, seed a little history so the field log isn't empty on first open.
      const seed = Math.min(6, items.length)
      for (let i = 0; i < seed; i++) captures.push(toCapture(items[i], iso((i + 1) * 95_000)))
      cursor = seed
    })
    return loading
  }

  function captureNext(manual: boolean) {
    setTimeout(() => {
      if (!items.length) return
      const c = toCapture(items[cursor++ % items.length], iso())
      captures.unshift(c)
      listeners.forEach((l) => l.onCapture(c))
      if (manual) {
        state = { ...state, captureRequestedAt: null }
        emitState()
      }
    }, CAPTURE_DELAY_MS)
  }

  function schedulePatrol() {
    clearInterval(patrolTimer)
    if (state.patrolOn) patrolTimer = setInterval(() => captureNext(false), state.patrolIntervalS * 1000)
  }

  return {
    kind: 'replay',
    async getSession() {
      return { email: 'replay@agribot.local' }
    },
    onAuthChange() {
      return () => {}
    },
    async signIn() {},
    async signOut() {},

    async getRover() {
      await load()
      return { device: { ...device, lastSeenAt: iso() }, state: { ...state } }
    },
    async createDevice() {
      return 'agb_REPLAY-not-a-real-token-connect-supabase-first'
    },
    async rotateToken() {
      return 'agb_REPLAY-not-a-real-token-connect-supabase-first'
    },
    async revoke() {},

    async requestCapture() {
      state = { ...state, captureRequestedAt: iso() }
      emitState()
      captureNext(true)
    },

    async updateControls(_id, patch) {
      state = { ...state, ...patch }
      emitState()
      schedulePatrol()
    },

    async listCaptures({ limit, before }) {
      await load()
      return captures.filter((c) => !before || c.createdAt < before).slice(0, limit)
    },

    async deleteCapture(c) {
      const i = captures.findIndex((x) => x.id === c.id)
      if (i >= 0) captures.splice(i, 1)
    },

    // The demo's photos carry Gemini's recorded answers (api/scripts/demo_gemini.py): nothing to ask here.
    async listAskable() {
      return []
    },
    async askGemini() {
      throw new Error("Replay can't ask Gemini: its answers were recorded once, ahead of time.")
    },

    async imageUrl(path) {
      return `${base}replay/${path}`
    },

    // No backend in replay: shop search can't run, and fake shops would be made-up data.
    async findShops() {
      return null
    },
    async getGuide() {
      return null
    },

    // The field map in replay is the simulated demo field (api/scripts/simulate_field.py), labelled as demo data.
    async listFieldMaps() {
      const res = await fetch(`${base}fieldmaps/index.json`)
      if (!res.ok) throw new Error('The demo field map is missing from this build.')
      const raw = (await res.json()) as ReplayFieldIndex
      return {
        demo: raw.demo,
        note: raw.note ?? null,
        fields: raw.fields,
        seasons: raw.seasons,
        scans: raw.sessions.map((s) => ({ ...s, rowEnds: s.rowEnds ?? 0 })),
      }
    },
    async getFieldMapFile(scan) {
      if (!scan.mapPath) throw new Error('That scan has no map yet.')
      const res = await fetch(`${base}fieldmaps/${scan.mapPath}`)
      if (!res.ok) throw new Error(`Couldn't load the map for scan ${scan.seq + 1}.`)
      return res.arrayBuffer()
    },
    // A pin resolved in replay lives in this tab only (the field-map store keeps it): there is no server to tell.
    async resolvePin() {},
    async saveField() {
      throw new Error(REPLAY_READ_ONLY)
    },
    async startSeason() {
      throw new Error(REPLAY_READ_ONLY)
    },
    async startScan() {
      throw new Error(REPLAY_READ_ONLY)
    },
    async markRowEnd() {
      throw new Error(REPLAY_READ_ONLY)
    },
    async finishScan() {
      throw new Error(REPLAY_READ_ONLY)
    },

    // Replay keeps the region in this browser only.
    async getRegion() {
      try {
        const raw = localStorage.getItem('agribot.region')
        return raw ? JSON.parse(raw) : null
      } catch {
        return null
      }
    },
    async saveRegion(r) {
      try {
        localStorage.setItem('agribot.region', JSON.stringify(r))
      } catch {
        /* storage unavailable: the region lasts for this session only */
      }
    },

    subscribe(s) {
      listeners.add(s)
      const heartbeat = setInterval(() => s.onDevice({ ...device, lastSeenAt: iso() }), 2000)
      return () => {
        clearInterval(heartbeat)
        listeners.delete(s)
      }
    },
  }
}
