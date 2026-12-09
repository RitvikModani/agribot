import { describe, expect, it } from 'vitest'
import { ApiError, askAll } from '../src/lib/askGemini'
import { mergeCapture } from '../src/lib/captureList'
import type { Capture } from '../src/data/types'

const noWait = async () => {}

describe('askAll: "Ask Gemini about all N" in the Field Log', () => {
  it('asks about each entry in turn and reports progress', async () => {
    const asked: string[] = []
    const progress: [number, number][] = []
    const r = await askAll(['a', 'b', 'c'], async (id) => void asked.push(id), { wait: noWait, onProgress: (d, t) => progress.push([d, t]) })
    expect(asked).toEqual(['a', 'b', 'c'])
    expect(progress).toEqual([[0, 3], [1, 3], [2, 3], [3, 3]])
    expect(r).toEqual({ answered: 3, failed: [], stopped: null })
  })

  it('waits out Gemini’s pace (429) and asks the same entry again', async () => {
    const waits: number[] = []
    let calls = 0
    const r = await askAll(['a', 'b'], async (id) => {
      calls++
      if (id === 'b' && calls === 2) throw new ApiError('6 a minute', 429)
    }, { wait: async (ms) => void waits.push(ms) })
    expect(waits).toEqual([10_000])
    expect(r.answered).toBe(2)
  })

  it('skips an entry whose photo is gone and carries on', async () => {
    const r = await askAll(['a', 'b', 'c'], async (id) => {
      if (id === 'b') throw new ApiError('the photo is gone', 410)
    }, { wait: noWait })
    expect(r).toEqual({ answered: 2, failed: [{ id: 'b', reason: 'the photo is gone' }], stopped: null })
  })

  it('treats "already answered" as done, not as a failure', async () => {
    const r = await askAll(['a'], async () => { throw new ApiError('Gemini already answered this one', 409) }, { wait: noWait })
    expect(r).toEqual({ answered: 1, failed: [], stopped: null })
  })

  it('stops after three failures in a row and says why', async () => {
    const asked: string[] = []
    const r = await askAll(['a', 'b', 'c', 'd'], async (id) => {
      asked.push(id)
      throw new ApiError("Gemini didn't answer within 30 s.", 502)
    }, { wait: noWait })
    expect(asked).toEqual(['a', 'b', 'c'])
    expect(r.stopped).toBe("Gemini didn't answer within 30 s.")
  })

  it('stops when Gemini’s limit stays shut (the day’s quota is used up)', async () => {
    let calls = 0
    const r = await askAll(['a', 'b'], async () => {
      calls++
      throw new ApiError('6 a minute', 429)
    }, { wait: noWait })
    expect(calls).toBe(7) // the first try and 6 waits
    expect(r.answered).toBe(0)
    expect(r.stopped).toMatch(/limit/i)
  })
})

const cap = (id: string, createdAt: string, extra: Partial<Capture> = {}): Capture => ({
  id, deviceId: 'd', createdAt, imagePath: null, label: 'healthy', confidence: 1, verdict: 'confident', leafFraction: 0.3,
  top3: [], modelVersion: 'tomato-tm-v1', plantTag: null, aiStatus: 'skipped', ai: null, aiModel: null, ...extra,
})

describe('mergeCapture: a live insert or update reaching the Field Log', () => {
  const list = [cap('new', '2026-12-06T10:00:00Z'), cap('mid', '2026-11-01T10:00:00Z'), cap('old', '2026-10-28T10:00:00Z')]

  it('replaces an entry that is already shown, in place', () => {
    const next = mergeCapture(list, cap('mid', '2026-11-01T10:00:00Z', { aiStatus: 'done' }))
    expect(next.map((c) => c.id)).toEqual(['new', 'mid', 'old'])
    expect(next[1].aiStatus).toBe('done')
  })

  it('puts a new capture on top', () => {
    expect(mergeCapture(list, cap('newest', '2026-12-09T10:00:00Z')).map((c) => c.id)).toEqual(['newest', 'new', 'mid', 'old'])
  })

  it('ignores an update to an older entry that isn’t loaded yet (it shows in its place when you scroll)', () => {
    expect(mergeCapture(list, cap('oct', '2026-10-27T10:00:00Z', { aiStatus: 'done' }))).toBe(list)
  })

  it('slots an entry inside the loaded range into its place by time', () => {
    expect(mergeCapture(list, cap('nov', '2026-11-15T10:00:00Z')).map((c) => c.id)).toEqual(['new', 'nov', 'mid', 'old'])
  })

  it('takes the first capture into an empty log', () => {
    expect(mergeCapture([], cap('first', '2026-12-09T10:00:00Z')).map((c) => c.id)).toEqual(['first'])
  })
})
