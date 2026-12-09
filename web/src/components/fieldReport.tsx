import { useState, type ReactNode } from 'react'
import type { DemoInfo } from '../lib/demoGrade'
import {
  CircleCheck,
  ClipboardList,
  FlaskConical,
  Focus,
  Leaf,
  MapPin,
  ShoppingBasket,
  Siren,
  SprayCan,
  Sprout,
  TrendingDown,
  TrendingUp,
  type LucideIcon,
} from 'lucide-react'
import type { CropStat, DayStat, FieldReport, PlanKind } from '../lib/fieldReport'
import type { Forecast } from '../lib/weather'
import { Label, Panel } from './ui'
import { WaveBand } from './verdeo'
import { SprayWindow } from './weather'
import { SeverityPill } from './aiView'

/*
 * Health colours, validated together for colour-blind separation (dataviz validate_palette.js):
 * fern / ochre / terracotta, with ochre always between the other two. Ochre is under 3:1 on card,
 * so every chart carries visible labels and a table view.
 */
type Series = 'disease' | 'uncertain' | 'healthy'
const SERIES: { key: Series; label: string; fill: string }[] = [
  { key: 'disease', label: 'Diseased', fill: 'bg-terracotta' },
  { key: 'uncertain', label: 'Unsure', fill: 'bg-ochre' },
  { key: 'healthy', label: 'Healthy', fill: 'bg-fern' },
]

const PLAN_ICON: Record<PlanKind, LucideIcon> = {
  urgent: Siren,
  treat: SprayCan,
  buy: ShoppingBasket,
  check: MapPin,
  trend: TrendingUp,
  retake: Focus,
  clear: CircleCheck,
}

const dayLabel = (day: string, opts: Intl.DateTimeFormatOptions) => new Date(`${day}T12:00:00`).toLocaleDateString([], opts)
const shortDate = (iso: string) => new Date(iso).toLocaleDateString([], { day: 'numeric', month: 'short' })
const pct = (x: number) => `${Math.round(x * 100)}%`


/** Who gave the demo's verdicts, and how often they match each leaf's known true label: true however many Gemini answered. */
function demoVerdicts(demo: DemoInfo): string {
  const tomato = demo.graded ? `the tomato model gets ${demo.wrong} of ${demo.graded} leaves wrong here` : ''
  const g = demo.gemini
  if (!g) return `Every verdict is the real tomato model's, wrong calls included${tomato ? ` (${tomato})` : ''}.`
  const who = g.answered >= demo.total ? "Every verdict is Gemini's real answer" : `${g.answered} of ${demo.total} verdicts are Gemini's real answers (the rest are the tomato model's)`
  const score = g.graded ? ` Gemini calls healthy vs sick right on ${g.right} of ${g.graded} leaves${tomato ? `; ${tomato}` : ''}.` : ''
  return `${who}, asked once ahead of time about these photos, with the tomato model's answer kept as the backup.${score}`
}

export function FieldReportSection({ report, forecast, demo = null }: { report: FieldReport; forecast: Forecast | null; demo?: DemoInfo | null }) {
  const r = report
  const range = r.first && r.last ? (shortDate(r.first) === shortDate(r.last) ? shortDate(r.last) : `${shortDate(r.first)} – ${shortDate(r.last)}`) : ''
  return (
    <section aria-labelledby="report-title" className="space-y-4">
      <div>
        <Label icon={ClipboardList}>Field report{range ? ` · ${range}` : ''}</Label>
        <h2 id="report-title" className="display mt-1 text-[2.1rem] font-semibold leading-[1.05] text-loam">
          What the log <span className="accent">is telling you</span>
        </h2>
        <p className="mt-1 max-w-prose text-[14px] text-bark">
          Read from all {r.total} specimens and the diagnoses already saved on them. Nothing here is a fresh guess.
        </p>
      </div>

      {demo && (
        <div className="flex gap-3 rounded-2xl bg-ochre/20 p-3.5 ring-1 ring-ochre" role="note">
          <FlaskConical className="mt-0.5 size-5 shrink-0 text-ochre-deep" aria-hidden="true" />
          <div className="text-[14px] leading-relaxed text-soil">
            <p className="font-semibold">Demo season, not field data</p>
            <p>
              PlantVillage lab photos placed on a scripted four-week, 4 × 5 field grid: late blight appears in B2, spreads through beds B and C, is sprayed after the
              day-10 patrol, and eases. {demoVerdicts(demo)} Turn Replay off to see the rover's real log.
            </p>
          </div>
        </div>
      )}

      <div className="grid grid-cols-[minmax(0,1fr)] gap-4 lg:grid-cols-[minmax(0,1.1fr)_minmax(0,1fr)]">
        <div className="space-y-4">
          <Panel className="space-y-5">
            <Figures report={r} />
            <HealthMix report={r} />
          </Panel>
          <Panel>
            <DailyChart days={r.days} unit={r.unit} />
          </Panel>
          {r.crops.length > 0 && (
            <Panel>
              <Crops crops={r.crops} />
            </Panel>
          )}
        </div>
        <div className="space-y-4">
          <Panel>
            <TopProblems report={r} />
          </Panel>
          {r.tags.length > 0 && (
            <Panel>
              <WhereToLook report={r} />
            </Panel>
          )}
        </div>
      </div>

      {r.plan.length > 0 && <Plan report={r} />}
      {r.problems.length > 0 && <SprayWindow forecast={forecast} />}
    </section>
  )
}

function Figure({ value, label, note }: { value: ReactNode; label: string; note: string }) {
  return (
    <div className="min-w-0">
      <div className="display text-[2.6rem] font-semibold leading-none text-soil">{value}</div>
      <div className="mt-1.5 text-[13px] font-semibold text-soil">{label}</div>
      <div className="truncate text-[12px] text-bark">{note}</div>
    </div>
  )
}

function Figures({ report: r }: { report: FieldReport }) {
  return (
    <div className="grid grid-cols-2 gap-x-4 gap-y-5 sm:grid-cols-4">
      <Figure value={r.total} label="Specimens" note={`${r.readable} readable`} />
      <Figure
        value={r.healthyShare === null ? '–' : pct(r.healthyShare)}
        label="Healthy"
        note={r.readable ? `${r.counts.healthy} of ${r.readable} readable` : 'nothing readable yet'}
      />
      <Figure value={r.problems.length} label={r.problems.length === 1 ? 'Problem' : 'Problems'} note={r.severe ? `${r.severe} rated severe` : 'none rated severe'} />
      {r.crops.length > 0 || r.tags.length === 0 ? (
        <Figure value={r.crops.length} label={r.crops.length === 1 ? 'Crop' : 'Crops'} note={r.crops.map((c) => c.name).join(', ') || 'none named yet'} />
      ) : (
        <Figure value={r.tags.length} label={r.tags.length === 1 ? 'Bed' : 'Beds'} note={r.tags.map((t) => t.tag).join(', ')} />
      )}
    </div>
  )
}

/** One whole (the readable specimens) split into diseased, unsure and healthy. */
function HealthMix({ report: r }: { report: FieldReport }) {
  if (!r.readable) {
    return <p className="text-[14px] text-bark">No readable specimens yet. Capture a leaf to start the report.</p>
  }
  const parts = SERIES.map((s) => ({ ...s, n: r.counts[s.key] })).filter((s) => s.n > 0)
  return (
    <div>
      <Label icon={Sprout}>Health mix</Label>
      <div className="mt-2.5 flex h-3.5 gap-[2px]" role="img" aria-label={parts.map((p) => `${p.label} ${p.n}`).join(', ')}>
        {parts.map((p, i) => (
          <div
            key={p.key}
            className={`${p.fill} ${i === 0 ? 'rounded-l-[4px]' : ''} ${i === parts.length - 1 ? 'rounded-r-[4px]' : ''}`}
            style={{ flexGrow: p.n, flexBasis: 0, minWidth: 6 }}
          />
        ))}
      </div>
      <ul className="mt-2.5 flex flex-wrap gap-x-5 gap-y-1.5">
        {SERIES.map((s) => (
          <li key={s.key} className="flex items-center gap-1.5 text-[13px]">
            <span className={`size-2.5 rounded-[3px] ${s.fill}`} aria-hidden="true" />
            <span className="font-semibold text-soil">{s.label}</span>
            <span className="text-bark">
              {r.counts[s.key]} · {pct(r.counts[s.key] / r.readable)}
            </span>
          </li>
        ))}
      </ul>
      {r.counts.none > 0 && (
        <p className="mt-2 flex items-center gap-1.5 text-[13px] text-bark">
          <Focus className="size-4 shrink-0" aria-hidden="true" />
          Plus {r.counts.none} {r.counts.none === 1 ? 'photo' : 'photos'} with no leaf in frame, left out of the mix.
        </p>
      )}
    </div>
  )
}

const niceMax = (v: number) => (v <= 4 ? Math.max(1, v) : v <= 10 ? Math.ceil(v / 2) * 2 : Math.ceil(v / 5) * 5)

/** Stacked columns per day (or week): diseased on the baseline, then unsure, then healthy. */
function DailyChart({ days, unit }: { days: DayStat[]; unit: FieldReport['unit'] }) {
  const [hover, setHover] = useState<number | null>(null)
  const title = unit === 'week' ? 'Week by week' : 'Day by day'
  const when = (day: string, long = false) =>
    unit === 'week'
      ? `Week of ${dayLabel(day, { day: 'numeric', month: 'short' })}`
      : dayLabel(day, long ? { weekday: 'long', day: 'numeric', month: 'short' } : { weekday: 'short', day: 'numeric', month: 'short' })
  if (days.length < 2) {
    return (
      <div>
        <Label icon={TrendingUp}>{title}</Label>
        <p className="mt-2 text-[14px] text-bark">The day-by-day chart appears once the log covers two days. Keep patrolling.</p>
      </div>
    )
  }
  const totals = days.map((d) => d.disease + d.uncertain + d.healthy)
  const max = niceMax(Math.max(...totals))
  const every = days.length > 8 ? 2 : 1
  const shown = hover === null ? null : days[hover]
  return (
    <div>
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <Label icon={TrendingUp}>{title}</Label>
        <ul className="flex gap-3" aria-label="Legend">
          {SERIES.map((s) => (
            <li key={s.key} className="flex items-center gap-1.5 text-[12px] text-soil">
              <span className={`size-2.5 rounded-[3px] ${s.fill}`} aria-hidden="true" />
              {s.label}
            </li>
          ))}
        </ul>
      </div>

      <div className="relative mt-3 pl-7">
        {/* recessive grid: top and middle */}
        {[1, 0.5].map((f) => (
          <div key={f} className="pointer-events-none absolute inset-x-0 left-7 border-t border-line" style={{ bottom: `calc(1.5rem + ${f} * 9rem)` }}>
            <span className="absolute -left-7 -translate-y-1/2 text-[11px] text-bark">{Math.round(max * f)}</span>
          </div>
        ))}
        <div className="flex h-[10.5rem] items-stretch" onMouseLeave={() => setHover(null)}>
          {days.map((d, i) => {
            const total = totals[i]
            const label = `${when(d.day)}: ${d.disease} diseased, ${d.uncertain} unsure, ${d.healthy} healthy${d.none ? `, ${d.none} no leaf` : ''}`
            return (
              <button
                key={d.day}
                type="button"
                aria-label={label}
                onMouseEnter={() => setHover(i)}
                onFocus={() => setHover(i)}
                onBlur={() => setHover(null)}
                className={`group flex min-w-0 flex-1 cursor-default flex-col items-center rounded-lg ${hover === i ? 'bg-inset/70' : ''}`}
              >
                <div className="flex h-36 w-full items-end justify-center border-b border-bark/40">
                  <div className="flex w-[min(60%,1.75rem)] flex-col-reverse gap-[2px]" style={{ height: `${(total / max) * 100}%` }}>
                    {SERIES.map((s, k) => {
                      const v = d[s.key]
                      if (!v) return null
                      const top = SERIES.slice(k + 1).every((t) => !d[t.key])
                      return <div key={s.key} className={`${s.fill} ${top ? 'rounded-t-[4px]' : ''}`} style={{ flexGrow: v, flexBasis: 0, minHeight: 3 }} />
                    })}
                  </div>
                </div>
                <span className={`mt-1 h-5 whitespace-nowrap text-[11px] leading-5 text-bark ${i % every && i !== days.length - 1 ? 'invisible' : ''}`}>
                  {dayLabel(d.day, { day: 'numeric' })}
                  {unit === 'week' || i === 0 || d.day.endsWith('-01') ? ` ${dayLabel(d.day, { month: 'short' })}` : ''}
                </span>
              </button>
            )
          })}
        </div>
        {shown && (
          <div className="pointer-events-none absolute -top-2 right-0 z-10 rounded-xl bg-soil px-3 py-2 text-[12px] text-cream shadow-lg" role="status">
            <div className="font-semibold">{when(shown.day, true)}</div>
            <div>
              {shown.disease} diseased · {shown.uncertain} unsure · {shown.healthy} healthy
            </div>
            {shown.none > 0 && <div>{shown.none} with no leaf</div>}
          </div>
        )}
      </div>

      <details className="mt-3 text-[13px]">
        <summary className="min-h-11 cursor-pointer content-center font-semibold text-moss">Show as a table</summary>
        <table className="mt-1 w-full text-left">
          <thead className="text-bark">
            <tr>
              <th className="py-1 font-semibold">{unit === 'week' ? 'Week' : 'Day'}</th>
              <th className="py-1 text-right font-semibold">Diseased</th>
              <th className="py-1 text-right font-semibold">Unsure</th>
              <th className="py-1 text-right font-semibold">Healthy</th>
              <th className="py-1 text-right font-semibold">No leaf</th>
            </tr>
          </thead>
          <tbody className="tabular-nums">
            {days.map((d) => (
              <tr key={d.day} className="border-t border-line">
                <td className="py-1">{when(d.day)}</td>
                <td className="py-1 text-right">{d.disease}</td>
                <td className="py-1 text-right">{d.uncertain}</td>
                <td className="py-1 text-right">{d.healthy}</td>
                <td className="py-1 text-right">{d.none}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </details>
    </div>
  )
}

/** Each crop's health, as a thin segmented bar on a shared scale so bigger crops read as bigger. */
function Crops({ crops }: { crops: CropStat[] }) {
  const most = crops[0].count
  const shown = crops.slice(0, 6)
  return (
    <div>
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <Label icon={Leaf}>Crops checked</Label>
        <span className="text-[12px] text-bark">as named by Gemini</span>
      </div>
      <ul className="mt-3 space-y-3">
        {shown.map((c) => (
          <li key={c.name}>
            <div className="flex items-baseline justify-between gap-3 text-[14px]">
              <span className="truncate font-semibold text-soil">{c.name}</span>
              <span className="shrink-0 text-[12px] text-bark">
                {c.count} · {c.disease} diseased · {c.healthy} healthy
              </span>
            </div>
            <div className="mt-1 flex h-2 gap-[2px]" style={{ width: `${Math.max(8, (c.count / most) * 100)}%` }} aria-hidden="true">
              {SERIES.map((s) =>
                c[s.key] ? <div key={s.key} className={`${s.fill} first:rounded-l-[4px] last:rounded-r-[4px]`} style={{ flexGrow: c[s.key], flexBasis: 0 }} /> : null,
              )}
              {c.count - c.disease - c.uncertain - c.healthy > 0 && (
                <div className="rounded-r-[4px] bg-inset" style={{ flexGrow: c.count - c.disease - c.uncertain - c.healthy, flexBasis: 0 }} />
              )}
            </div>
          </li>
        ))}
      </ul>
      {crops.length > shown.length && <p className="mt-3 text-[13px] text-bark">Plus {crops.length - shown.length} more crops seen once or twice.</p>}
    </div>
  )
}

const TOP = 5

function TopProblems({ report: r }: { report: FieldReport }) {
  if (!r.problems.length) {
    return (
      <div>
        <Label icon={SprayCan}>Top problems</Label>
        <p className="accent mt-2 text-xl text-moss">{r.readable ? 'Nothing wrong found yet.' : 'Waiting for readable leaves.'}</p>
      </div>
    )
  }
  const most = r.problems[0].count
  return (
    <div>
      <Label icon={SprayCan}>Top problems</Label>
      <ol className="mt-3 space-y-4">
        {r.problems.slice(0, TOP).map((p, i) => (
          <li key={p.key} className="grid grid-cols-[1.5rem_minmax(0,1fr)] gap-x-2">
            <span className="display text-xl italic leading-6 text-bark">{i + 1}</span>
            <div className="min-w-0">
              <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
                <span className="text-[16px] font-semibold leading-6">{p.name}</span>
                <SeverityPill severity={p.worst} />
                <span className="ml-auto text-[13px] font-semibold text-soil">
                  {p.count} {p.count === 1 ? 'specimen' : 'specimens'}
                </span>
              </div>
              <div className="mt-1.5 h-1.5 rounded-full bg-inset" aria-hidden="true">
                <div className="h-full rounded-full bg-terracotta" style={{ width: `${Math.max(6, (p.count / most) * 100)}%` }} />
              </div>
              <p className="mt-1.5 text-[12px] capitalize text-bark">
                {[p.kind, ...p.crops].join(' · ')}
                {p.tags.length ? <span className="normal-case"> · {p.tags.join(', ')}</span> : null}
              </p>
              {p.advice && <p className="mt-1 text-[14px] leading-relaxed">{p.advice}</p>}
              {p.ingredient && (
                <span className="mt-1.5 inline-flex items-center gap-1.5 rounded-full bg-sprout-tint px-2.5 py-0.5 text-[12px] font-semibold text-loam">
                  <SprayCan className="size-3.5" aria-hidden="true" /> {p.ingredient}
                </span>
              )}
            </div>
          </li>
        ))}
      </ol>
      {r.problems.length > TOP && <p className="mt-3 text-[13px] text-bark">Plus {r.problems.length - TOP} rarer problems in the specimens below.</p>}
    </div>
  )
}

function WhereToLook({ report: r }: { report: FieldReport }) {
  return (
    <div>
      <Label icon={MapPin}>Where to look</Label>
      <ul className="mt-3 space-y-3">
        {r.tags.slice(0, 6).map((t) => (
          <li key={t.tag}>
            <div className="flex items-baseline justify-between gap-3">
              <span className="truncate font-mono text-[13px] font-semibold text-soil">{t.tag}</span>
              <span className="shrink-0 text-[13px] text-bark">
                {t.diseased} of {t.total} diseased
              </span>
            </div>
            <div className="mt-1 h-1.5 rounded-full bg-inset" aria-hidden="true">
              {t.diseased > 0 && <div className="h-full rounded-full bg-terracotta" style={{ width: `${(t.diseased / t.total) * 100}%` }} />}
            </div>
            {t.problems.length > 0 && <p className="mt-1 text-[12px] text-bark">{t.problems.join(' · ')}</p>}
          </li>
        ))}
      </ul>
    </div>
  )
}

function Plan({ report: r }: { report: FieldReport }) {
  return (
    <WaveBand>
      <div className="py-2">
        <Label icon={ClipboardList} className="text-cream">
          This week's plan
        </Label>
        <h3 className="display mt-1 text-[1.9rem] font-semibold leading-tight">
          Do this, <span className="accent">in this order</span>
        </h3>
        <ol className="mt-4 grid gap-3 md:grid-cols-2">
          {r.plan.map((item, i) => {
            const Icon = item.kind === 'trend' && item.title.includes('easing') ? TrendingDown : PLAN_ICON[item.kind]
            return (
              <li key={i} className={`flex gap-3 rounded-2xl p-3 ${item.kind === 'urgent' ? 'bg-terracotta' : 'bg-moss-deep/60'}`}>
                <span className="grid size-10 shrink-0 place-items-center rounded-full bg-cream/15">
                  <Icon className="size-5" aria-hidden="true" />
                </span>
                <div className="min-w-0">
                  <div className="font-mono text-[11px] uppercase tracking-[0.16em]">Step {String(i + 1).padStart(2, '0')}</div>
                  <div className="text-[16px] font-semibold leading-snug">{item.title}</div>
                  <p className="mt-0.5 text-[14px] leading-relaxed">{item.detail}</p>
                </div>
              </li>
            )
          })}
        </ol>
        <p className="mt-3 text-[12px] italic">Written from this log's saved diagnoses. Check with your local agriculture office (KVK) before you spray.</p>
      </div>
    </WaveBand>
  )
}
