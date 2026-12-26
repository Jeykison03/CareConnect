import { useState } from 'react'
import { Area, AreaChart, Bar, BarChart, CartesianGrid, Line, LineChart, ReferenceArea, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { dateTime, shortDate } from '@/lib/format'
import type { Series } from '@/lib/types'
import { Empty } from './ui'

const AXIS = { tick: { fontSize: 12, fill: '#4c666d' }, tickLine: false, axisLine: false } as const
const GRID = <CartesianGrid vertical={false} stroke="#e3ebea" />
const TIP = { contentStyle: { borderRadius: 12, border: '1px solid #d5e0de', fontSize: 13, boxShadow: '0 8px 24px -12px rgb(14 59 67 / .4)' }, labelStyle: { fontWeight: 600, color: '#12343b' }, itemStyle: { color: '#12343b' } }

export function Sparkline({ values, label }: { values: number[]; label: string }) {
  if (values.length < 2) return <span className="text-sm text-muted">Too few readings</span>
  const width = 92, height = 28, step = (width - 8) / (values.length - 1)
  const y = (v: number) => height - 4 - (v / 10) * (height - 8)
  const points = values.map((v, i) => `${4 + i * step},${y(v)}`).join(' ')
  return (
    <span className="inline-flex items-center gap-2.5">
      <svg width={width} height={height} role="img" aria-label={`${label}: ${values.join(', ')}`}>
        <polyline points={points} fill="none" stroke="#009488" strokeWidth="2" strokeLinejoin="round" strokeLinecap="round" />
        <circle cx={4 + (values.length - 1) * step} cy={y(values.at(-1)!)} r="3.5" fill="#009488" stroke="#fff" strokeWidth="1.5" />
      </svg>
      <span className="w-5 text-sm font-semibold tabular-nums">{values.at(-1)}</span>
    </span>
  )
}

/** Even, round axis steps that cover every value. */
export function niceTicks(low: number, high: number): number[] {
  const span = Math.max(high - low, 1)
  const step = [0.5, 1, 2, 5, 10, 20, 50].find((s) => span / s <= 4) ?? 100
  const first = Math.floor(low / step), last = Math.max(Math.ceil(high / step), first + 1)
  return Array.from({ length: last - first + 1 }, (_, i) => (first + i) * step)
}
/** A true time axis, so a missed day shows as a gap. Labels sit on days that have readings. */
function timeAxis(times: number[]) {
  const every = Math.max(1, Math.ceil(times.length / 5))
  return { type: 'number', scale: 'time', domain: ['dataMin', 'dataMax'], ticks: times.filter((_, i) => i % every === 0), tickFormatter: (t: number) => shortDate(new Date(t)), padding: { left: 8, right: 8 } } as const
}
const stamp = <T extends { at: string | number }>(rows: T[]) => rows.map((row) => ({ ...row, t: new Date(row.at).getTime() }))

interface Panel { title: string; unit: string; lines: { key: string; name: string; color: string }[]; rows: Record<string, number | string>[]; low: number | null; high: number | null }

function toPanels(series: Series[]): Panel[] {
  const find = (metric: string) => series.find((s) => s.metric === metric)
  const single = (s: Series): Panel => ({
    title: s.label, unit: s.unit, low: s.low, high: s.high,
    lines: [{ key: 'value', name: s.label, color: 'var(--color-chart-1)' }],
    rows: s.points.map((p) => ({ at: p.at, value: p.value })),
  })
  const panels: Panel[] = []
  for (const metric of ['pain', 'temperature']) { const s = find(metric); if (s) panels.push(single(s)) }
  const systolic = find('systolic'), diastolic = find('diastolic')
  if (systolic && diastolic) {
    const lower = new Map(diastolic.points.map((p) => [p.at, p.value]))
    panels.push({
      title: 'Blood pressure', unit: 'mmHg', low: null, high: null,
      lines: [{ key: 'systolic', name: 'Systolic', color: 'var(--color-chart-1)' }, { key: 'diastolic', name: 'Diastolic', color: 'var(--color-chart-2)' }],
      rows: systolic.points.flatMap((p) => (lower.has(p.at) ? [{ at: p.at, systolic: p.value, diastolic: lower.get(p.at)! }] : [])),
    })
  }
  for (const metric of ['heart_rate', 'oxygen_saturation']) { const s = find(metric); if (s) panels.push(single(s)) }
  return panels
}

export function VitalsCharts({ series }: { series: Series[] }) {
  const [table, setTable] = useState(false)
  const panels = toPanels(series)
  if (!panels.length) return <Empty title="No measurements yet">Readings appear here after the first check-in.</Empty>
  return (
    <div>
      <button type="button" onClick={() => setTable(!table)} aria-pressed={table} className="mb-3 text-sm font-semibold text-teal-dark underline underline-offset-4">
        {table ? 'Show charts' : 'Show as table'}
      </button>
      <div className="grid gap-x-8 gap-y-7 lg:grid-cols-2">
        {panels.map((panel) => <VitalPanel key={panel.title} panel={panel} table={table} />)}
      </div>
    </div>
  )
}

function VitalPanel({ panel, table }: { panel: Panel; table: boolean }) {
  const pain = panel.unit === '/10'
  const values = panel.rows.flatMap((row) => panel.lines.map((line) => Number(row[line.key])))
  const limits = [panel.low, panel.high].filter((v): v is number => v !== null)
  const ticks = pain ? [0, 2, 4, 6, 8, 10] : niceTicks(Math.min(...values, ...limits), Math.max(...values, ...limits))
  const min = ticks[0], max = ticks.at(-1)!, rows = stamp(panel.rows as { at: string }[])
  return (
    <figure>
      <figcaption className="mb-2 flex flex-wrap items-baseline justify-between gap-x-4">
        <span className="font-semibold">{panel.title} <span className="font-normal text-muted">{pain ? '0 to 10' : panel.unit}</span></span>
        {panel.lines.length > 1
          ? <span className="flex gap-3 text-[13px] text-muted">{panel.lines.map((l) => <span key={l.key} className="flex items-center gap-1.5"><span className="h-0.5 w-4 rounded" style={{ background: l.color }} />{l.name}</span>)}</span>
          : limits.length > 0 && <span className="flex items-center gap-1.5 text-[13px] text-muted"><span className="size-3 rounded-sm bg-[#f9dfb3]" />Outside limits ({panel.low !== null && panel.high !== null ? `${panel.low} to ${panel.high}` : panel.high !== null ? `up to ${panel.high}` : `from ${panel.low}`})</span>}
      </figcaption>
      {table ? (
        <div className="max-h-52 overflow-auto rounded-xl border border-line">
          <table className="w-full text-sm">
            <thead className="sticky top-0 bg-mist text-left"><tr><th className="px-3 py-2">When</th>{panel.lines.map((l) => <th key={l.key} className="px-3 py-2">{l.name}</th>)}</tr></thead>
            <tbody>{panel.rows.toReversed().map((row) => <tr key={String(row.at)} className="border-t border-line"><td className="px-3 py-1.5">{dateTime(String(row.at))}</td>{panel.lines.map((l) => <td key={l.key} className="px-3 py-1.5 tabular-nums">{row[l.key]}</td>)}</tr>)}</tbody>
          </table>
        </div>
      ) : (
        <div className="h-48">
          <ResponsiveContainer width="100%" height="100%">
            <LineChart data={rows} margin={{ top: 6, right: 10, left: -14, bottom: 0 }}>
              {GRID}
              {panel.high !== null && panel.high < max && <ReferenceArea y1={panel.high} y2={max} fill="#f9dfb3" fillOpacity={0.55} ifOverflow="hidden" />}
              {panel.low !== null && panel.low > min && <ReferenceArea y1={min} y2={panel.low} fill="#f9dfb3" fillOpacity={0.55} ifOverflow="hidden" />}
              <XAxis dataKey="t" {...timeAxis(rows.map((r) => r.t))} {...AXIS} />
              <YAxis domain={[min, max]} ticks={ticks} interval={0} width={48} {...AXIS} />
              <Tooltip {...TIP} labelFormatter={(t) => dateTime(new Date(Number(t)))} />
              {panel.lines.map((l) => <Line key={l.key} dataKey={l.key} name={l.name} stroke={l.color} strokeWidth={2} dot={{ r: 4, fill: l.color, stroke: '#fff', strokeWidth: 2 }} activeDot={{ r: 6 }} animationDuration={700} />)}
            </LineChart>
          </ResponsiveContainer>
        </div>
      )}
    </figure>
  )
}

export function PainArea({ points }: { points: { at: string; value: number }[] }) {
  const rows = stamp(points)
  return (
    <div className="h-44" role="img" aria-label={`Pain over time: ${points.map((p) => p.value).join(', ')}`}>
      <ResponsiveContainer width="100%" height="100%">
        <AreaChart data={rows} margin={{ top: 6, right: 10, left: -22, bottom: 0 }}>
          {GRID}
          <XAxis dataKey="t" {...timeAxis(rows.map((r) => r.t))} {...AXIS} /><YAxis domain={[0, 10]} ticks={[0, 5, 10]} {...AXIS} />
          <Tooltip {...TIP} labelFormatter={(t) => dateTime(new Date(Number(t)))} />
          <Area dataKey="value" name="Pain" stroke="#009488" strokeWidth={2} fill="#009488" fillOpacity={0.12} dot={{ r: 4, fill: '#009488', fillOpacity: 1, stroke: '#fff', strokeWidth: 2 }} />
        </AreaChart>
      </ResponsiveContainer>
    </div>
  )
}

export function CountBars({ data, name, height = 160 }: { data: { label: string; count: number }[]; name: string; height?: number }) {
  return (
    <div style={{ height }} role="img" aria-label={`${name}: ${data.map((d) => `${d.label} ${d.count}`).join(', ')}`}>
      <ResponsiveContainer width="100%" height="100%">
        <BarChart data={data} margin={{ top: 6, right: 4, left: -26, bottom: 0 }}>
          {GRID}
          <XAxis dataKey="label" minTickGap={20} {...AXIS} /><YAxis allowDecimals={false} {...AXIS} />
          <Tooltip {...TIP} cursor={{ fill: '#eef3f2' }} />
          <Bar dataKey="count" name={name} fill="#009488" radius={[4, 4, 0, 0]} maxBarSize={26} />
        </BarChart>
      </ResponsiveContainer>
    </div>
  )
}
