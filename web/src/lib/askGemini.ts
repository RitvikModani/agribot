// "Ask Gemini about all N": the Field Log entries Gemini never answered (taken before it was on, or when it was busy,
// down or limited) get Gemini's answer from their stored photo, one at a time at the server's pace (6 a minute).

/** An API refusal, with its HTTP status so a caller can tell "wait" (429) from "skip" (410) from "stop". */
export class ApiError extends Error {
  readonly status: number
  constructor(message: string, status: number) {
    super(message)
    this.name = 'ApiError'
    this.status = status
  }
}

export interface AskAllResult {
  answered: number
  failed: { id: string; reason: string }[]
  /** Why it stopped early, or null when it got through the list. */
  stopped: string | null
}

interface AskAllOptions {
  wait: (ms: number) => Promise<void>
  onProgress?: (done: number, total: number) => void
  /** The server refills one ask every 10 s. */
  retryMs?: number
  /** Waits for one entry before deciding the day's limit is used up. */
  maxWaits?: number
}

const GIVE_UP_AFTER = 3 // failures in a row: Gemini is down, or something is wrong with every photo

export async function askAll(ids: string[], ask: (id: string) => Promise<void>, opts: AskAllOptions): Promise<AskAllResult> {
  const { wait, onProgress, retryMs = 10_000, maxWaits = 6 } = opts
  const result: AskAllResult = { answered: 0, failed: [], stopped: null }
  let streak = 0
  onProgress?.(0, ids.length)
  for (const [i, id] of ids.entries()) {
    for (let waits = 0; ; waits++) {
      try {
        await ask(id)
        result.answered++
        streak = 0
        break
      } catch (e) {
        const status = e instanceof ApiError ? e.status : 0
        const reason = e instanceof Error ? e.message : String(e)
        if (status === 429) {
          if (waits < maxWaits) {
            await wait(retryMs)
            continue
          }
          result.stopped = "Gemini's limit is used up for now (it resets each day). The rest can be asked later."
          return result
        }
        if (status === 409) {
          result.answered++ // Gemini already answered it: nothing left to do
          streak = 0
          break
        }
        result.failed.push({ id, reason })
        if (++streak >= GIVE_UP_AFTER) {
          result.stopped = reason
          return result
        }
        break
      }
    }
    onProgress?.(i + 1, ids.length)
  }
  return result
}
