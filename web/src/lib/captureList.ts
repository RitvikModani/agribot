import type { Capture } from '../data/types'

/**
 * A capture arriving live (a new photo, or an update such as Gemini's answer) merged into the loaded log, newest first.
 * An update to an entry older than everything loaded is dropped: it shows in its place when "Show older" reaches it,
 * instead of jumping to the top as if it were new.
 */
export function mergeCapture(list: Capture[], c: Capture): Capture[] {
  if (list.some((p) => p.id === c.id)) return list.map((p) => (p.id === c.id ? c : p))
  if (!list.length) return [c]
  const t = Date.parse(c.createdAt)
  if (t < Date.parse(list[list.length - 1].createdAt)) return list
  const at = list.findIndex((p) => Date.parse(p.createdAt) <= t)
  return at === -1 ? [...list, c] : [...list.slice(0, at), c, ...list.slice(at)]
}
