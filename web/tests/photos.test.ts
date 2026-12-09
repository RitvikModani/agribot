import { describe, expect, it } from 'vitest'
import { missingPhoto, PHOTO_KEEP_DAYS, photoKeptUntil } from '../src/lib/photos'

const NOW = Date.parse('2027-01-20T12:00:00Z')
const daysAgo = (d: number) => new Date(NOW - d * 86_400_000).toISOString()

describe('rover photos kept for 15 days', () => {
  it('keeps them 15 days, like the API', () => {
    expect(PHOTO_KEEP_DAYS).toBe(15)
  })

  it('says a photo older than 15 days was deleted, and a younger missing one was never kept', () => {
    expect(missingPhoto(daysAgo(16), NOW).short).toBe('Photo deleted after 15 days')
    expect(missingPhoto(daysAgo(16), NOW).long).toMatch(/diagnosis stays/)
    expect(missingPhoto(daysAgo(2), NOW).short).toBe('Photo not kept')
  })

  it('knows the day a photo taken under the rule goes', () => {
    expect(photoKeptUntil('2026-12-10T08:00:00Z')?.toISOString()).toBe('2026-12-25T08:00:00.000Z')
  })

  it('has no end date for photos from before the rule: they stay', () => {
    expect(photoKeptUntil('2026-11-20T08:00:00Z')).toBeNull()
  })
})
