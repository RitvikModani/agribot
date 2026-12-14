import { describe, expect, it } from 'vitest'
import { LABELS, LABEL_NAME, REMEDY } from '../src/lib/labels'
import { captureRequestStatus, confidenceBlocks, isOnline, relativeTime, teluguHeadline, verdictView } from '../src/lib/status'

const NOW = Date.parse('2026-11-01T09:00:00Z')
const ago = (s: number) => new Date(NOW - s * 1000).toISOString()

describe('isOnline', () => {
  // 30 s: check-ins are recorded every 5 s at best and stop while a photo uploads (10-20 s on a hotspot).
  it('is online when seen within 30 s', () => {
    expect(isOnline(ago(29), NOW)).toBe(true)
    expect(isOnline(ago(30), NOW)).toBe(false)
    expect(isOnline(null, NOW)).toBe(false)
  })
})

describe('captureRequestStatus', () => {
  it('goes idle → pending → stalled at 15 s', () => {
    expect(captureRequestStatus(null, NOW)).toBe('idle')
    expect(captureRequestStatus(ago(14), NOW)).toBe('pending')
    expect(captureRequestStatus(ago(15), NOW)).toBe('stalled')
  })
})

describe('verdictView', () => {
  it('never shows a disease or remedy for a frame with no leaf', () => {
    const v = verdictView({ verdict: 'no_leaf', label: 'late_blight', confidence: 0.97 })
    expect(v.tone).toBe('none')
    expect(v.headline).toBe('No leaf in frame')
    expect(v.showRemedy).toBe(false)
    expect(v.detail).not.toContain('Late Blight')
  })

  it('sends an unsure photo to a person without naming a disease', () => {
    const v = verdictView({ verdict: 'uncertain', label: 'early_blight', confidence: 0.41 })
    expect(v.tone).toBe('uncertain')
    expect(v.showRemedy).toBe(false)
    expect(v.headline).toBe('Not sure: get it checked')
    expect(v.detail).not.toContain('Early Blight') // a name the model hasn't earned would be acted on
    expect(v.detail).toContain('KVK')
  })

  it('says plainly when the plant is not a crop it knows', () => {
    const v = verdictView({ verdict: 'uncertain', label: 'Other___unknown_plant' as never, confidence: 0.8 })
    expect(v.headline).toBe('Not a crop AgriBot knows')
  })

  it('treats healthy and disease differently', () => {
    expect(verdictView({ verdict: 'confident', label: 'healthy', confidence: 0.99 }).tone).toBe('healthy')
    const d = verdictView({ verdict: 'confident', label: 'target_spot', confidence: 0.9 })
    expect(d).toMatchObject({ tone: 'disease', headline: 'Target Spot', showRemedy: true })
  })
})

describe('verdictView in Telugu', () => {
  const te = (verdict: 'confident' | 'uncertain' | 'no_leaf', label: string) =>
    verdictView({ verdict, label: label as never, confidence: 0.9 }).headlineTe

  it('gives every verdict a Telugu line, and every disease one sends the farmer to the KVK', () => {
    expect(te('confident', 'healthy')).toBe('ఆరోగ్యంగా కనిపిస్తోంది')
    expect(te('confident', 'early_blight')).toBe('జబ్బు ఉండవచ్చు: ఆకును KVKకి చూపించండి')
    expect(te('uncertain', 'early_blight')).toBe('ఖచ్చితంగా తెలియదు: ఆకును KVKకి చూపించండి')
    expect(te('uncertain', 'Other___unknown_plant')).toBe('ఈ మొక్క అగ్రిబాట్‌కు తెలియదు')
    expect(te('no_leaf', 'healthy')).toBe('ఫోటోలో ఆకు లేదు')
  })

  it('follows the tone a screen settles on, so the AI view and the Telugu line agree', () => {
    expect(teluguHeadline('disease')).toBe(te('confident', 'early_blight'))
    expect(teluguHeadline('healthy')).toBe(te('confident', 'healthy'))
    expect(teluguHeadline('uncertain')).toBe(te('uncertain', 'early_blight'))
  })
})

describe('confidenceBlocks', () => {
  it('rounds to 10 blocks and clamps', () => {
    expect(confidenceBlocks(0.86)).toBe(9)
    expect(confidenceBlocks(0.04)).toBe(0)
    expect(confidenceBlocks(1.2)).toBe(10)
  })
})

describe('relativeTime', () => {
  it('formats short spans', () => {
    expect(relativeTime(null, NOW)).toBe('never')
    expect(relativeTime(ago(2), NOW)).toBe('just now')
    expect(relativeTime(ago(42), NOW)).toBe('42s ago')
    expect(relativeTime(ago(150), NOW)).toBe('2m ago')
    expect(relativeTime(ago(7300), NOW)).toBe('2h ago')
  })
})

describe('labels', () => {
  it('has a name and a remedy for every model label', () => {
    expect(LABELS).toHaveLength(10)
    for (const key of LABELS) {
      expect(LABEL_NAME[key]).toBeTruthy()
      expect(REMEDY[key].length).toBeGreaterThan(20)
      expect(REMEDY[key]).not.toMatch(/mancozeb|chlorothalonil|copper|neem|fungicide|miticide/i)
    }
  })
})
