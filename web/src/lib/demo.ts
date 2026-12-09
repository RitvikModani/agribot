// The demo is the replay mode (a simulated field, labelled as one) opened with ?replay. These build the links in and
// out of it. Both are full page loads: data/index.ts picks the data source once, when the page loads.

const REPLAY = 'replay'

function withoutReplay(url: URL): string {
  const q = new URLSearchParams(url.search)
  q.delete(REPLAY)
  return q.toString()
}

/** The same page in demo mode: "?replay", keeping other parameters and the tab (Live if none). */
export function demoUrl(href: string): string {
  const url = new URL(href)
  const rest = withoutReplay(url)
  url.search = rest ? `?${rest}&${REPLAY}` : `?${REPLAY}`
  if (!url.hash || url.hash === '#') url.hash = '#/live'
  return url.toString()
}

/** The same page with demo mode off, which lands on sign-in. */
export function exitDemoUrl(href: string): string {
  const url = new URL(href)
  url.search = withoutReplay(url)
  return url.toString()
}
