import type { LabelKey } from '../lib/labels'
import type { Verdict } from '../lib/status'
import type { Region } from '../lib/weather'
import type { GuideResult } from '../lib/guide'
import type { AiResult, AiStatus } from '../lib/diagnosis'
import type { PinVerdict } from '../lib/fieldGrid'

export type { PinVerdict }

export interface Capture {
  id: string
  deviceId: string
  createdAt: string
  /** The rover's photo, until the server deletes it 15 days after it was taken (then null; the diagnosis stays). */
  imagePath: string | null
  label: LabelKey
  confidence: number
  verdict: Verdict
  leafFraction: number
  top3: { label: LabelKey; confidence: number }[]
  modelVersion: string
  plantTag: string | null
  /** Whole-plant diagnosis (Gemini vision), filled in a few seconds after the capture. */
  aiStatus: AiStatus
  ai: AiResult
  aiModel: string | null
  /** Ground truth, only known for replay samples. */
  truth?: LabelKey | null
  source?: string
}

export interface Device {
  id: string
  name: string
  createdAt: string
  lastSeenAt: string | null
  revokedAt: string | null
  localIp: string | null // the camera's address on the hotspot, for its live video
}

export interface DeviceState {
  deviceId: string
  patrolOn: boolean
  patrolIntervalS: number
  captureRequestedAt: string | null
  plantTag: string | null
  camExposure: number // -2 (darker) .. +2 (brighter)
  camHmirror: boolean
  camVflip: boolean
}

export interface Rover {
  device: Device
  state: DeviceState
}

export interface Session {
  email: string
}

export type ControlPatch = Partial<
  Pick<DeviceState, 'patrolOn' | 'patrolIntervalS' | 'plantTag' | 'camExposure' | 'camHmirror' | 'camVflip'>
>

export interface CaptureQuery {
  limit: number
  before?: string
}

export interface Subscription {
  onCapture(c: Capture): void
  onDevice(d: Device): void
  onState(s: DeviceState): void
  /** The live connection came back after a gap (or the tab woke up): refetch what may have been missed. */
  onResync?(): void
}

/** Everything the UI needs. Implemented by Supabase (live) and Replay (offline/demo fallback). */
export interface DataSource {
  kind: 'supabase' | 'replay'
  getSession(): Promise<Session | null>
  onAuthChange(cb: (s: Session | null) => void): () => void
  signIn(email: string, password: string): Promise<void>
  signOut(): Promise<void>
  getRover(): Promise<Rover | null>
  createDevice(name: string): Promise<string>
  rotateToken(deviceId: string): Promise<string>
  revoke(deviceId: string): Promise<void>
  requestCapture(deviceId: string): Promise<void>
  updateControls(deviceId: string, patch: ControlPatch): Promise<void>
  listCaptures(q: CaptureQuery): Promise<Capture[]>
  deleteCapture(c: Capture): Promise<void>
  /** Entries Gemini never answered whose photo is still stored, oldest first; [] when this source can't ask (Replay). */
  listAskable(): Promise<string[]>
  /** Gemini reads one of those stored photos and its answer is saved on the entry. Throws ApiError when refused. */
  askGemini(captureId: string): Promise<Pick<Capture, 'aiStatus' | 'ai' | 'aiModel'>>
  imageUrl(path: string): Promise<string>
  subscribe(s: Subscription): () => void
  getRegion(): Promise<Region | null>
  saveRegion(r: Region): Promise<void>
  /** Real nearby shops for a disease's remedy; null when this source can't search (Replay). */
  findShops(label: LabelKey, region: Region): Promise<ShopResult | null>
  /** A grow guide for this plant in this region; null when this source can't ask (Replay). */
  getGuide(plant: string, region: Region): Promise<GuideResult | null>

  // Field map: fields, their crop seasons and scans. Each finished scan has one .agbm.gz map file.
  listFieldMaps(): Promise<FieldMapIndex>
  /** The gzipped map file of a finished scan. Fetched only when the map is opened; cached by its version. */
  getFieldMapFile(scan: ScanInfo): Promise<ArrayBuffer>
  /** A person looked at an unsure pin. The server rebuilds the scan's map; Replay keeps it in this tab. */
  resolvePin(scanId: string, verdict: PinVerdict): Promise<void>
  /** Create or change a field (size, rotation, anchor corner, cell size). Returns its id. */
  saveField(field: FieldDraft): Promise<string>
  /** A new crop on a field: the current season becomes a read-only archive. */
  startSeason(fieldId: string, crop: string): Promise<void>
  /** The rover starts covering the field. Returns the scan id. */
  startScan(seasonId: string, deviceId: string): Promise<string>
  /** The rover is at a row end now: re-anchors its position estimate. */
  markRowEnd(scanId: string): Promise<void>
  /** Build the scan's map file and upload it. */
  finishScan(scanId: string): Promise<void>
}

export interface FieldInfo {
  id: string
  name: string
  lengthM: number // along the crop rows
  widthM: number // across them
  cellM: number
  rotationDeg: number // compass bearing of the rows
  originLat: number | null // the corner the first row starts at
  originLng: number | null
  rowSpacingM: number
}

export type FieldDraft = Omit<FieldInfo, 'id'> & { id?: string }

export interface SeasonInfo {
  id: string
  fieldId: string
  /** PlantVillage crop key, e.g. "Tomato". */
  crop: string
  startedAt: string
  /** Set once another crop follows: the season is a read-only archive. */
  endedAt: string | null
}

export interface ScanInfo {
  id: string
  fieldId: string
  seasonId: string
  seq: number
  startedAt: string
  finishedAt: string | null
  mapPath: string | null
  /** Hash of the map file's bytes: the cache key. */
  mapVersion: string | null
  mapBytes: number | null
  cellsScanned: number | null
  unsureCount: number | null
  rowEnds: number
}

export interface ShopResult {
  shops: { name: string; url: string }[]
  summary: string
  ingredients: string[]
  cached: boolean
}

export interface FieldMapIndex {
  /** Simulated data, not readings from the rover. */
  demo: boolean
  note: string | null
  fields: FieldInfo[]
  seasons: SeasonInfo[]
  scans: ScanInfo[]
}
