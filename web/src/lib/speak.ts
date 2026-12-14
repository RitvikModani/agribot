/**
 * Read the verdict aloud, for a farmer who reads slowly or not at all. Uses the phone's own text-to-speech, so it
 * works offline once the phone has the voice. Telugu is read only with a Telugu voice: an English voice reading
 * Telugu script says nothing useful, so the app stays silent instead.
 */

export type VoiceLike = { lang: string; name: string }
export type UtteranceLike = { text: string; lang: string; voice?: VoiceLike }
export type SpeechLike = {
  getVoices: () => VoiceLike[]
  cancel: () => void
  speak: (u: UtteranceLike) => void
}

const LANG = { te: 'te-IN', en: 'en-IN' } as const
export type SpeakLang = keyof typeof LANG

export function pickVoice(voices: VoiceLike[], lang: SpeakLang): VoiceLike | undefined {
  const want = LANG[lang].toLowerCase()
  const norm = (v: VoiceLike) => v.lang.toLowerCase().replace('_', '-')
  return voices.find((v) => norm(v) === want) ?? voices.find((v) => norm(v).startsWith(lang))
}

/** The browser's speech engine, if it has one. */
export function browserSpeech(): SpeechLike | undefined {
  if (typeof window === 'undefined' || !('speechSynthesis' in window)) return undefined
  const s = window.speechSynthesis
  return {
    getVoices: () => s.getVoices(),
    cancel: () => s.cancel(),
    speak: (u) => {
      const utter = new SpeechSynthesisUtterance(u.text)
      utter.lang = u.lang
      if (u.voice) utter.voice = u.voice as SpeechSynthesisVoice
      s.speak(utter)
    },
  }
}

/** Speaks `text`; false when the phone can't (no speech engine, or no voice for that language). */
export function speak(text: string, lang: SpeakLang, synth: SpeechLike | undefined = browserSpeech()): boolean {
  if (!synth || !text) return false
  const voice = pickVoice(synth.getVoices(), lang)
  if (!voice && lang === 'te') return false
  synth.cancel()
  synth.speak({ text, lang: LANG[lang], voice })
  return true
}
