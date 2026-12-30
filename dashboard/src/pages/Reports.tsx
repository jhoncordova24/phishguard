import { Download } from 'lucide-react'
import { useState } from 'react'
import { download, query } from '../api'
import { DateRange, ErrorBox, Loading, PageTitle } from '../components/ui'
import { dateTime } from '../format'
import { useApi } from '../hooks'
import { BRANCHES, type Measurement } from '../types'

export default function Reports() {
  const [filters, setFilters] = useState({ date_from: '', date_to: '', branch: '' })
  const [error, setError] = useState('')
  const measurements = useApi<Measurement[]>('/measurements').data
  const save = (path: string, file: string) => {
    setError('')
    download(path, file).catch((e) => setError((e as Error).message))
  }

  return (
    <>
      <PageTitle title="Reportes" subtitle="Descarga de datos en formato CSV (se abre en Excel)." />
      <ErrorBox message={error} />
      <section className="card mb-4">
        <h2 className="mb-3 text-base font-semibold">Eventos de navegación</h2>
        <div className="flex flex-wrap items-center gap-2">
          <DateRange from={filters.date_from} to={filters.date_to} onChange={(date_from, date_to) => setFilters({ ...filters, date_from, date_to })} />
          <select className="input" aria-label="Sede" value={filters.branch} onChange={(e) => setFilters({ ...filters, branch: e.target.value })}>
            <option value="">Todas las sedes</option>
            {BRANCHES.map((b) => <option key={b}>{b}</option>)}
          </select>
          <button className="btn btn-primary" onClick={() => save(`/reports/export.csv${query(filters)}`, 'phishguard_eventos.csv')}>
            <Download size={16} /> Descargar eventos
          </button>
        </div>
      </section>
      <section className="card">
        <h2 className="mb-2 text-base font-semibold">Mediciones de CPU y RAM</h2>
        {!measurements && <Loading rows={3} />}
        {measurements?.length === 0 && <p className="text-sm text-muted">No hay mediciones registradas.</p>}
        <ul>
          {measurements?.map((m) => (
            <li key={m.id} className="flex flex-wrap items-center gap-2 border-b border-line py-2.5 text-sm last:border-b-0">
              <span className="mr-auto">Medición #{m.id} · {dateTime(m.start_at)} · {m.stations ? 'Prueba' : 'Todas las PC'}</span>
              {(['resumen', 'muestras'] as const).map((tipo) => (
                <button key={tipo} className="btn btn-sm" onClick={() => save(`/measurements/${m.id}/export.csv?tipo=${tipo}`, `phishguard_medicion${m.id}_${tipo}.csv`)}>
                  <Download size={14} /> {tipo === 'resumen' ? 'Resumen' : 'Muestras'}
                </button>
              ))}
            </li>
          ))}
        </ul>
      </section>
    </>
  )
}
