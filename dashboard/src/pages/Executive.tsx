import { useState } from 'react'
import { Area, AreaChart, Bar, BarChart, CartesianGrid, Cell, LabelList, Legend, Tooltip, XAxis, YAxis } from 'recharts'
import { query } from '../api'
import { axisProps, ChartCard, legendProps, tooltipProps } from '../components/charts'
import { DateRange, ErrorBox, Loading, PageTitle } from '../components/ui'
import { ACTION_LABEL, COLORS, num } from '../format'
import { useApi } from '../hooks'
import { BRANCHES, type Summary } from '../types'

function Kpi({ label, value, detail }: { label: string; value: string; detail: string }) {
  return (
    <div className="bg-surface p-5">
      <div className="text-sm text-muted">{label}</div>
      <div className="mt-2 font-display text-3xl font-semibold tracking-tight">{value}</div>
      <div className="mt-1 text-xs text-muted">{detail}</div>
    </div>
  )
}

/** «2026-12-03» → «03/12». */
const shortDate = (iso: string) => iso.slice(5).split('-').reverse().join('/')

/** La API solo devuelve días con eventos: se rellenan los huecos con ceros. */
function dailyData(series: Summary['daily_series']) {
  if (!series.length) return []
  const byDate = new Map(series.map((d) => [d.date, d]))
  const out = []
  const end = Date.parse(series[series.length - 1].date)
  for (let t = Date.parse(series[0].date); t <= end; t += 86_400_000) {
    const date = new Date(t).toISOString().slice(0, 10)
    const d = byDate.get(date)
    out.push({ date, legit: d ? d.total_urls - d.blocked_count : 0, blocked: d?.blocked_count ?? 0 })
  }
  return out
}

export default function Executive() {
  const [range, setRange] = useState({ from: '', to: '' })
  const { data, error, stale } = useApi<Summary>(`/dashboard/summary${query({ date_from: range.from, date_to: range.to })}`, 15_000)

  const g = data?.global
  const daily = data ? dailyData(data.daily_series) : []
  const branches = data ? BRANCHES.map((b) => ({ branch: b, blocked: data.by_branch[b].blocked_count, incidents: data.by_branch[b].ip_count })) : []
  const actions = g ? ([
    ['allowed', g.total_urls - g.blocked_count - g.whitelisted_count],
    ['blocked', g.blocked_count],
    ['whitelisted', g.whitelisted_count],
  ] as const).map(([k, count]) => ({
    key: k, name: ACTION_LABEL[k], count,
    label: `${num(count)} (${num(g.total_urls ? (count / g.total_urls) * 100 : 0, 1)} %)`,
  })) : []
  const noData = !g?.total_urls && 'Sin eventos en el periodo'

  return (
    <>
      <PageTitle title="Resumen" subtitle="Actividad de las estaciones. Se actualiza cada 15 segundos.">
        <DateRange from={range.from} to={range.to} onChange={(from, to) => setRange({ from, to })} />
      </PageTitle>
      <ErrorBox message={error} />
      {!g ? !error && <Loading cards={5} cols="sm:grid-cols-2 lg:grid-cols-5" chart /> : (
        <div className={`space-y-4 ${stale ? 'stale' : ''}`} aria-busy={stale}>
          <div className="grid gap-px overflow-hidden rounded-lg border border-line bg-line sm:grid-cols-2 lg:grid-cols-5 sm:max-lg:[&>*:last-child]:col-span-2">
            <Kpi label="Enlaces analizados" value={num(g.total_urls)} detail={`${num(g.pending_audit_count)} pendientes de auditoría`} />
            <Kpi label="Páginas bloqueadas" value={num(g.blocked_count)} detail={`${num(g.confirmed_fp_count)} eran legítimas (falsos positivos)`} />
            <Kpi label="Phishing no detectado" value={num(g.ip_count)} detail="Incidentes consumados (IP)" />
            <Kpi label="Tasa de incidentes" value={`${num(g.tip_pct, 2)} %`}
              detail={`No detectado sobre ${num(g.tiw_count)} intentos. Sin falsos positivos: ${num(g.tip_pct_excluding_fp, 2)} %`} />
            <Kpi label="Tiempo de análisis" value={`${num(g.avg_t_inf_ms, 2)} ms`} detail={`Total en el navegador: ${num(g.avg_t_total_ms, 2)} ms`} />
          </div>

          <ChartCard title="Evolución diaria" note="Enlaces permitidos (incluye lista blanca) frente a intentos de phishing bloqueados" empty={noData}>
            <AreaChart data={daily} margin={{ left: -10, right: 10 }}>
              <CartesianGrid stroke={COLORS.grid} vertical={false} />
              <XAxis dataKey="date" {...axisProps} tickFormatter={shortDate} />
              <YAxis allowDecimals={false} {...axisProps} />
              <Tooltip {...tooltipProps} labelFormatter={(d) => shortDate(String(d))} />
              <Legend {...legendProps} />
              <Area dataKey="legit" name="No bloqueadas" stroke={COLORS.allowed} fill={COLORS.allowed} fillOpacity={0.15} strokeWidth={2} dot={daily.length === 1} />
              <Area dataKey="blocked" name="Phishing bloqueado" stroke={COLORS.blocked} fill={COLORS.blocked} fillOpacity={0.2} strokeWidth={2} dot={daily.length === 1} />
            </AreaChart>
          </ChartCard>

          <div className="grid gap-4 lg:grid-cols-2">
            <ChartCard title="Bloqueos y phishing no detectado por sede" empty={noData}>
              <BarChart data={branches} margin={{ left: -10 }} barGap={2}>
                <CartesianGrid stroke={COLORS.grid} vertical={false} />
                <XAxis dataKey="branch" {...axisProps} />
                <YAxis allowDecimals={false} {...axisProps} />
                <Tooltip {...tooltipProps} />
                <Legend {...legendProps} />
                <Bar dataKey="blocked" name="Bloqueos" fill={COLORS.blocked} radius={[4, 4, 0, 0]} maxBarSize={36} />
                <Bar dataKey="incidents" name="Phishing no detectado" fill={COLORS.incident} radius={[4, 4, 0, 0]} maxBarSize={36} />
              </BarChart>
            </ChartCard>
            <ChartCard title="Distribución de acciones" empty={noData}>
              <BarChart data={actions} layout="vertical" margin={{ left: 10, right: 90 }}>
                <XAxis type="number" hide />
                <YAxis type="category" dataKey="name" width={90} {...axisProps} />
                <Tooltip {...tooltipProps} />
                <Bar dataKey="count" name="URLs" radius={[0, 4, 4, 0]} maxBarSize={32}>
                  {actions.map((a) => <Cell key={a.key} fill={COLORS[a.key]} />)}
                  <LabelList dataKey="label" position="right" fill="var(--ink)" fontSize={12} />
                </Bar>
              </BarChart>
            </ChartCard>
          </div>

          {daily.length > 0 && (
            <details className="card text-sm">
              <summary className="cursor-pointer text-ink">Ver tabla de la evolución diaria</summary>
              <table className="mt-2 w-full max-w-md">
                <thead><tr><th className="th">Fecha</th><th className="th">No bloqueadas</th><th className="th">Bloqueadas</th></tr></thead>
                <tbody>{daily.map((d) => <tr key={d.date}><td className="td">{shortDate(d.date)}</td><td className="td">{d.legit}</td><td className="td">{d.blocked}</td></tr>)}</tbody>
              </table>
            </details>
          )}
        </div>
      )}
    </>
  )
}
