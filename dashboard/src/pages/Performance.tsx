import { useState } from 'react'
import { Bar, BarChart, CartesianGrid, Legend, ReferenceLine, Tooltip, XAxis, YAxis } from 'recharts'
import { query } from '../api'
import { axisProps, ChartCard, legendProps, tooltipProps } from '../components/charts'
import { Compliance, DateRange, ErrorBox, Loading, PageTitle } from '../components/ui'
import { COLORS, num } from '../format'
import { useApi } from '../hooks'
import type { LatencyStats, Performance as Perf, Resources } from '../types'

function LatencyCard({ title, s, over }: { title: string; s: LatencyStats; over: number }) {
  return (
    <div className="card">
      <div className="text-sm font-semibold text-ink">{title}</div>
      <div className="text-xs text-muted">Umbral &lt; {s.threshold_ms} ms · n = {num(s.n)}</div>
      {([['Promedio', s.avg_ms, s.avg_ok], ['El 95 % tarda como máximo (p95)', s.p95_ms, s.p95_ok]] as const).map(([label, v, ok]) => (
        <div key={label} className="mt-3 flex items-end justify-between gap-2">
          <div>
            <div className="text-xs text-muted">{label}</div>
            <div className="text-2xl font-semibold text-ink">{num(v, 2)} <span className="text-sm text-muted">ms</span></div>
          </div>
          <Compliance ok={ok} />
        </div>
      ))}
      <div className="mt-3 text-xs text-muted">
        {s.n ? `${num(s.pct_under_threshold, 1)} % bajo el umbral · máx. ${num(s.max_ms, 2)} ms` : 'Sin mediciones'}
      </div>
      {over > 0 && <div className="mt-1 text-xs text-warn">{over === 1 ? '1 estación supera' : `${over} estaciones superan`} el umbral en su p95</div>}
    </div>
  )
}

type Key = keyof Resources

/** La API da deltas por estación; aquí se promedian las estaciones que ya tienen ambas fases. */
function ResourceCard({ title, unit, k, data }: { title: string; unit: string; k: Key; data: Perf }) {
  const measured = data.stations.map((s) => s[k]).filter((r) => r.delta !== null)
  const server = data.server[k]
  const mean = measured.length ? measured.reduce((a, r) => a + r.delta!, 0) / measured.length : null
  return (
    <div className="card">
      <div className="text-sm font-semibold text-ink">{title}</div>
      <div className="text-xs text-muted">Umbral &lt; {server.threshold} {unit}</div>
      <div className="mt-3 flex items-end justify-between gap-2">
        <div>
          <div className="text-xs text-muted">Media de estaciones</div>
          <div className="text-2xl font-semibold text-ink">{num(mean, 2)} <span className="text-sm text-muted">{unit}</span></div>
        </div>
        <Compliance ok={mean === null ? null : mean < server.threshold} />
      </div>
      <div className="mt-3 text-xs text-muted">
        {measured.filter((r) => r.ok).length} de {measured.length} estaciones medidas cumplen ({data.total_stations} registradas)
      </div>
      <div className="mt-2 flex items-center justify-between gap-2 border-t border-line pt-2 text-xs text-ink">
        Servidor: {num(server.delta, 2)} {unit} <Compliance ok={server.ok} />
      </div>
    </div>
  )
}

/** Estaciones cuyo p95 no cumple, aunque el global sí. */
const overP95 = (data: Perf, k: 't_inf' | 't_total') => data.stations.filter((s) => s[k].p95_ok === false).length

function LatencyChart({ title, k, data }: { title: string; k: 't_inf' | 't_total'; data: Perf }) {
  const rows = data.stations.map((s) => ({ pc: s.pc_code, avg: s[k].avg_ms, p95: s[k].p95_ms }))
  const threshold = data.global_latency[k].threshold_ms
  return (
    <ChartCard title={title} note={`Línea roja: umbral de ${threshold} ms`} empty={!data.global_latency[k].n && 'Sin mediciones de latencia'}>
      <BarChart data={rows} margin={{ left: -5, bottom: 20 }} barGap={1}>
        <CartesianGrid stroke={COLORS.grid} vertical={false} />
        <XAxis dataKey="pc" {...axisProps} interval={0} angle={-60} textAnchor="end" height={50} />
        <YAxis {...axisProps} unit=" ms" domain={[0, (max: number) => Math.ceil(Math.max(max, threshold) * 1.1)]} />
        <Tooltip {...tooltipProps} formatter={(v) => `${num(Number(v), 2)} ms`} />
        <Legend {...legendProps} verticalAlign="top" />
        <ReferenceLine y={threshold} stroke={COLORS.threshold} strokeDasharray="6 4" />
        <Bar dataKey="avg" name="Promedio" fill={COLORS.allowed} radius={[4, 4, 0, 0]} />
        <Bar dataKey="p95" name="p95" fill={COLORS.blocked} radius={[4, 4, 0, 0]} />
      </BarChart>
    </ChartCard>
  )
}

function ResourceChart({ title, unit, k, data }: { title: string; unit: string; k: Key; data: Perf }) {
  const rows = [{ pc_code: 'Servidor', ...data.server }, ...data.stations]
    .filter((s) => s[k].n_basal || s[k].n_operacion)
    .map((s) => ({ pc: s.pc_code, basal: s[k].avg_basal, operacion: s[k].avg_operacion }))
  return (
    <ChartCard title={title} note="Promedios por equipo; solo aparecen los que tienen muestras" empty={!rows.length && 'Pendiente de muestreo'}>
      <BarChart data={rows} margin={{ left: -5 }} barGap={2}>
        <CartesianGrid stroke={COLORS.grid} vertical={false} />
        <XAxis dataKey="pc" {...axisProps} />
        <YAxis {...axisProps} unit={` ${unit}`} width={75} />
        <Tooltip {...tooltipProps} formatter={(v) => `${num(Number(v), 2)} ${unit}`} />
        <Legend {...legendProps} />
        <Bar dataKey="basal" name="Basal" fill={COLORS.allowed} radius={[4, 4, 0, 0]} maxBarSize={28} />
        <Bar dataKey="operacion" name="Operación" fill={COLORS.blocked} radius={[4, 4, 0, 0]} maxBarSize={28} />
      </BarChart>
    </ChartCard>
  )
}

export default function Performance({ view }: { view: 'tiempos' | 'recursos' }) {
  const tiempos = view === 'tiempos'
  const [range, setRange] = useState({ from: '', to: '' })
  const { data, error, stale } = useApi<Perf>(`/dashboard/oe2-performance${query({ date_from: range.from, date_to: range.to })}`, 30_000)

  return (
    <>
      <PageTitle title={tiempos ? 'Tiempos de respuesta' : 'Consumo de recursos'}
        subtitle={tiempos ? 'Cuánto tarda el análisis frente a los límites establecidos.' : 'CPU y memoria que añade PhishGuard frente a los límites establecidos.'}>
        <DateRange from={range.from} to={range.to} onChange={(from, to) => setRange({ from, to })} />
      </PageTitle>
      <ErrorBox message={error} />
      {!data ? !error && <Loading cards={2} cols="sm:grid-cols-2" chart rows={6} /> : (
        <div className={`space-y-4 ${stale ? 'stale' : ''}`} aria-busy={stale}>
          <div className="grid gap-3 sm:grid-cols-2">
            {tiempos ? (<>
            <LatencyCard title="Análisis del modelo (T_inf)" s={data.global_latency.t_inf} over={overP95(data, 't_inf')} />
            <LatencyCard title="Respuesta completa (T_total)" s={data.global_latency.t_total} over={overP95(data, 't_total')} />
            </>) : (<>
            <ResourceCard title="ΔCPU (operación − basal)" unit="%" k="delta_cpu_pct" data={data} />
            <ResourceCard title="ΔRAM (operación − basal)" unit="MB" k="delta_ram_mb" data={data} />
            </>)}
          </div>
          <div className="grid gap-4 xl:grid-cols-2">
            {tiempos ? (<>
            <LatencyChart title="T_inf por estación" k="t_inf" data={data} />
            <LatencyChart title="T_total por estación" k="t_total" data={data} />
            </>) : (<>
            <ResourceChart title="CPU: basal vs. operación" unit="%" k="delta_cpu_pct" data={data} />
            <ResourceChart title="RAM: basal vs. operación" unit="MB" k="delta_ram_mb" data={data} />
            </>)}
          </div>
          <section className="card overflow-x-auto">
            <h2 className="mb-2 text-sm font-semibold text-ink">Detalle por estación</h2>
            <table className="w-full">
              <thead><tr>{['Estación', 'Sede', ...(tiempos ? ['n (T_inf)', 'T_inf prom / p95 (ms)', 'T_total prom / p95 (ms)'] : ['ΔCPU (%)', 'ΔRAM (MB)'])].map((h) => <th key={h} className="th">{h}</th>)}</tr></thead>
              <tbody>
                {data.stations.map((s) => (
                  <tr key={s.pc_code}>
                    <td className="td font-mono">{s.pc_code}</td>
                    <td className="td">{s.branch}</td>
                    {tiempos && <>
                    <td className="td">{s.t_inf.n}</td>
                    <td className="td">{num(s.t_inf.avg_ms, 2)} / {num(s.t_inf.p95_ms, 2)}</td>
                    <td className="td">{num(s.t_total.avg_ms, 2)} / {num(s.t_total.p95_ms, 2)}</td>
                    </>}
                    {!tiempos && [s.delta_cpu_pct, s.delta_ram_mb].map((r, i) => (
                      <td key={i} className="td">{r.delta === null ? <Compliance ok={null} /> : <span className="flex items-center gap-2">{num(r.delta, 2)} <Compliance ok={r.ok} /></span>}</td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </section>
        </div>
      )}
    </>
  )
}
