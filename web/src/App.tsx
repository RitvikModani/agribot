import { useEffect, useState } from 'react'
import { Sprout } from 'lucide-react'
import { canLeaveDemo, source } from './data'
import { exitDemoUrl } from './lib/demo'
import type { Session } from './data/types'
import { useNow, useRover } from './hooks/useRover'
import { useRegion } from './hooks/useRegion'
import { headline } from './lib/diagnosis'
import { isOnline, relativeTime } from './lib/status'
import { Nav, ReplayBanner, StatusChip, Ticker, type Tab } from './components/ui'
import { FieldLog } from './screens/FieldLog'
import { Live } from './screens/Live'
import { Login } from './screens/Login'
import { RoverScreen } from './screens/Rover'
import { Grow } from './screens/Grow'
import { FieldMapScreen } from './screens/FieldMap'

const TAB_HASH: Record<Tab, string> = { live: '#/live', log: '#/log', map: '#/map', grow: '#/grow', rover: '#/rover' }
const tabFromHash = (): Tab => {
  const h = window.location.hash
  return h === '#/log' ? 'log' : h.startsWith('#/map') ? 'map' : h === '#/rover' ? 'rover' : h.startsWith('#/grow') ? 'grow' : 'live'
}
/** "#/grow/okra" → "okra" */
const plantFromHash = (): string | null => {
  const m = window.location.hash.match(/^#\/grow\/(.+)$/)
  return m ? decodeURIComponent(m[1]) : null
}

export default function App() {
  const [session, setSession] = useState<Session | null | undefined>(undefined)

  useEffect(() => {
    source.getSession().then(setSession, () => setSession(null))
    return source.onAuthChange(setSession)
  }, [])

  if (session === undefined) return <p className="display p-6 text-xl italic text-bark">Waking the rover…</p>
  if (!session) return <Login onSignIn={(e, p) => source.signIn(e, p)} />
  return <Console session={session} />
}

function Wordmark() {
  return (
    <span className="flex items-center gap-2.5">
      <span className="grid size-10 place-items-center rounded-full text-moss ring-1 ring-moss/50">
        <Sprout className="size-5" aria-hidden="true" />
      </span>
      <span className="leading-none">
        <span className="display block text-[1.75rem] font-semibold text-soil">AgriBot</span>
        <span className="mt-0.5 block text-[11px] tracking-[0.08em] text-bark">Field companion</span>
      </span>
    </span>
  )
}

function Console({ session }: { session: Session }) {
  const model = useRover(source)
  const region = useRegion(source)
  const now = useNow(1000)
  const [tab, setTab] = useState<Tab>(tabFromHash)
  const [plant, setPlant] = useState<string | null>(plantFromHash)

  useEffect(() => {
    const onHash = () => {
      setTab(tabFromHash())
      setPlant(plantFromHash())
      window.scrollTo({ top: 0 })
    }
    window.addEventListener('hashchange', onHash)
    return () => window.removeEventListener('hashchange', onHash)
  }, [])
  const go = (t: Tab) => {
    window.location.hash = TAB_HASH[t]
    setTab(t)
    window.scrollTo({ top: 0 })
  }

  const rover = model.rover
  const online = rover ? isOnline(rover.device.lastSeenAt, now) : false
  const latest = model.captures[0]
  const weather = region.forecast?.now
  const ticker = [
    ...(region.region && weather ? [`${region.region.placeName} ${Math.round(weather.temp)}°C · ${Math.round(weather.rh)}% humidity`] : []),
    `Rover ${online ? 'online' : 'offline'}`,
    `Seen ${relativeTime(rover?.device.lastSeenAt ?? null, now)}`,
    `Patrol ${rover?.state.patrolOn ? `on · ${rover.state.patrolIntervalS}s` : 'off'}`,
    `Bed ${rover?.state.plantTag ?? '—'}`,
    `${model.captures.length} specimens logged`,
    `Last: ${latest ? headline(latest, now).text : '—'}`,
    'Diagnosis by Google Gemini · backup: tomato model',
  ]

  return (
    <div className="min-h-dvh pb-24 lg:pb-10">
      {source.kind === 'replay' && <ReplayBanner leaveHref={canLeaveDemo ? exitDemoUrl(window.location.href) : undefined} />}
      <Ticker items={ticker} />
      <header className="mx-auto flex max-w-6xl items-center justify-between gap-3 px-4 pt-4">
        <a href="#/live" onClick={() => go('live')} aria-label="AgriBot home">
          <Wordmark />
        </a>
        <div className="hidden lg:block">
          <Nav tab={tab} onTab={go} docked={false} />
        </div>
        {rover && <StatusChip online={online} />}
      </header>
      {model.error && (
        <p role="alert" className="mx-auto mt-4 max-w-6xl rounded-2xl bg-terracotta/10 px-4 py-2 text-sm font-semibold text-terracotta-ink ring-1 ring-terracotta/40">
          {model.error}
        </p>
      )}
      <main className="mx-auto mt-5 max-w-6xl px-4">
        {tab === 'live' && <Live model={model} source={source} region={region} onOpenRover={() => go('rover')} />}
        {tab === 'log' && <FieldLog model={model} source={source} region={region} />}
        {tab === 'map' && <FieldMapScreen model={model} source={source} />}
        {tab === 'grow' && <Grow key={plant ?? ''} source={source} region={region} initialPlant={plant} />}
        {tab === 'rover' && <RoverScreen model={model} source={source} session={session} region={region} />}
      </main>
      <div className="lg:hidden">
        <Nav tab={tab} onTab={go} docked />
      </div>
    </div>
  )
}
