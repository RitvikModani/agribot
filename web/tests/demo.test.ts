import { describe, expect, it } from 'vitest'
import { demoUrl, exitDemoUrl } from '../src/lib/demo'

const SITE = 'https://ritvikmodani.github.io/agribot/'

describe('demoUrl: the sign-in screen’s "See the demo" link', () => {
  it('opens the demo on the Live tab', () => {
    expect(demoUrl(SITE)).toBe(`${SITE}?replay#/live`)
  })

  it('keeps the page someone was linked to', () => {
    expect(demoUrl(`${SITE}#/map/B3`)).toBe(`${SITE}?replay#/map/B3`)
  })

  it('keeps other query parameters and never doubles replay', () => {
    expect(demoUrl(`${SITE}?ref=deck`)).toBe(`${SITE}?ref=deck&replay#/live`)
    expect(demoUrl(`${SITE}?replay#/log`)).toBe(`${SITE}?replay#/log`)
  })

  it('stays on the site’s own path', () => {
    expect(demoUrl('http://localhost:5173/agribot/')).toBe('http://localhost:5173/agribot/?replay#/live')
  })
})

describe('exitDemoUrl: "Leave demo" goes back to sign-in', () => {
  it('drops replay and keeps the tab', () => {
    expect(exitDemoUrl(`${SITE}?replay#/map`)).toBe(`${SITE}#/map`)
  })

  it('keeps other query parameters', () => {
    expect(exitDemoUrl(`${SITE}?ref=deck&replay#/live`)).toBe(`${SITE}?ref=deck#/live`)
  })

  it('round-trips with demoUrl', () => {
    expect(exitDemoUrl(demoUrl(`${SITE}#/grow`))).toBe(`${SITE}#/grow`)
  })
})
