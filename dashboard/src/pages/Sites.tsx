import { useState } from 'react'
import { query } from '../api'
import { DateRange, ErrorBox, Loading, PageTitle } from '../components/ui'
import { num } from '../format'
import { useApi } from '../hooks'
import { BRANCHES, type Kpis, type Summary } from '../types'

const ROWS: [string, (k: Kpis) => string][] = [
  ['Enlaces analizados', (k) => num(k.total_urls)],
  ['Páginas bloqueadas', (k) => num(k.blocked_count)],
  ['Falsos positivos', (k) => num(k.confirmed_fp_count)],
  ['Phishing no detectado', (k) => num(k.ip_count)],
  ['Pendientes de auditoría', (k) => num(k.pending_audit_count)],
  ['Respuesta promedio', (k) => `${num(k.avg_t_total_ms, 2)} ms`],
]

export default function Sites() {
  const [range, setRange] = useState({ from: '', to: '' })
  const { data, error, stale } = useApi<Summary>(`/dashboard/summary${query({ date_from: range.from, date_to: range.to })}`, 15_000)
  return (
    <>
      <PageTitle title="Sedes" subtitle="Comparación de la actividad de cada local.">
        <DateRange from={range.from} to={range.to} onChange={(from, to) => setRange({ from, to })} />
      </PageTitle>
      <ErrorBox message={error} />
      {!data ? !error && <Loading cards={3} cols="md:grid-cols-3" /> : (
        <div className={`grid gap-4 md:grid-cols-3 ${stale ? 'stale' : ''}`} aria-busy={stale}>
          {BRANCHES.map((b) => (
            <section key={b} className="card">
              <h2 className="mb-2 text-base font-semibold">{b}</h2>
              <dl>
                {ROWS.map(([label, value]) => (
                  <div key={label} className="flex justify-between gap-3 border-b border-line py-2 text-sm last:border-b-0">
                    <dt className="text-muted">{label}</dt>
                    <dd className="font-semibold">{value(data.by_branch[b])}</dd>
                  </div>
                ))}
              </dl>
            </section>
          ))}
        </div>
      )}
    </>
  )
}
