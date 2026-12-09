/** Rover photos are deleted this many days after they're taken; the diagnosis stays. Matches the API's PHOTO_KEEP_DAYS. */
export const PHOTO_KEEP_DAYS = 15
/** Photos taken before this were made before the rule and are left alone (the API's PHOTO_EXPIRY_FROM). */
const RULE_FROM = Date.parse('2026-12-09T14:29:39Z')
const DAY = 86_400_000

/** What to say where a capture has no photo: deleted by the 15-day rule, or never kept (a few captures on 9 Dec). */
export function missingPhoto(createdAt: string, now = Date.now()): { short: string; long: string } {
  return now - Date.parse(createdAt) > PHOTO_KEEP_DAYS * DAY
    ? { short: `Photo deleted after ${PHOTO_KEEP_DAYS} days`, long: `Photo deleted ${PHOTO_KEEP_DAYS} days after it was taken: the diagnosis stays` }
    : { short: 'Photo not kept', long: 'Photo not kept: only the diagnosis is saved' }
}

/** The moment a photo will be deleted, or null for photos from before the rule (they stay). */
export function photoKeptUntil(createdAt: string): Date | null {
  const t = Date.parse(createdAt)
  return t >= RULE_FROM ? new Date(t + PHOTO_KEEP_DAYS * DAY) : null
}
