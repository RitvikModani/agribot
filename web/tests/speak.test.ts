import { describe, expect, it } from 'vitest'
import { pickVoice, speak, type SpeechLike } from '../src/lib/speak'

const voices = [
  { lang: 'en-US', name: 'English US' },
  { lang: 'hi-IN', name: 'Hindi' },
  { lang: 'te-IN', name: 'Telugu India' },
]

function fakeSynth(list = voices) {
  const spoken: { text: string; lang: string; voice?: string }[] = []
  const synth: SpeechLike = {
    getVoices: () => list,
    cancel: () => {},
    speak: (u) => spoken.push({ text: u.text, lang: u.lang, voice: u.voice?.name }),
  }
  return { synth, spoken }
}

describe('read aloud', () => {
  it('picks a Telugu voice for Telugu text', () => {
    expect(pickVoice(voices, 'te')?.name).toBe('Telugu India')
  })

  it('finds no Telugu voice on a phone without one', () => {
    expect(pickVoice(voices.slice(0, 2), 'te')).toBeUndefined()
  })

  it('reads the Telugu line with the Telugu voice', () => {
    const { synth, spoken } = fakeSynth()
    expect(speak('ఆకు ఆరోగ్యంగా ఉంది', 'te', synth)).toBe(true)
    expect(spoken).toEqual([{ text: 'ఆకు ఆరోగ్యంగా ఉంది', lang: 'te-IN', voice: 'Telugu India' }])
  })

  it('stays silent rather than read Telugu with an English voice', () => {
    const { synth, spoken } = fakeSynth(voices.slice(0, 1))
    expect(speak('ఆకు', 'te', synth)).toBe(false)
    expect(spoken).toEqual([])
  })

  it('stays silent when the browser cannot speak', () => {
    expect(speak('Healthy', 'en', undefined)).toBe(false)
  })
})
