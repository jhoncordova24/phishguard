import { Download, ShieldPlus } from 'lucide-react'
import { useState } from 'react'
import { api, download, query } from '../api'
import { useAuth } from '../auth'
import { DateRange, ErrorBox, Loading, PageTitle } from '../components/ui'
import { ACTION_LABEL, AUDIT_LABEL, dateTime, num, pct } from '../format'
import { useApi } from '../hooks'
import { BRANCHES, type AuditStatus, type EventOut, type EventPage, type Station } from '../types'
import Whitelist from './Whitelist'

const EMPTY = { date_from: '', date_to: '', branch: '', pc_code: '', action: '', audit_status: '' }
const PAGE_SIZE = 25

const ACTION_TONE = { allowed: 'text-sky-300', blocked: 'text-orange-300', whitelisted: 'text-teal-300' }

// Mismas reglas que PATCH /events/{id}/audit: FP solo si se bloqueó; FN solo si se cargó.
const options = (e: EventOut): AuditStatus[] =>
  ['verified_ok', e.action_taken === 'blocked' ? 'confirmed_fp' : 'confirmed_fn', 'pending']
const SHORT: Record<AuditStatus, string> = { verified_ok: 'OK', confirmed_fp: 'FP', confirmed_fn: 'FN', pending: 'Pend.' }

function EventsTable() {
  const { isAdmin } = useAuth()
  const [notice, setNotice] = useState('')
  const [filters, setFilters] = useState(EMPTY)
  const [page, setPage] = useState(1)
  const [source, setSource] = useState('')
  const [actionError, setActionError] = useState('')
  const [busy, setBusy] = useState(false)
  const { data, error, reload } = useApi<EventPage>(`/events${query({ ...filters, page, page_size: PAGE_SIZE })}`)
  const stations = useApi<Station[]>('/stations').data ?? []
  const pages = Math.max(1, Math.ceil((data?.total ?? 0) / PAGE_SIZE))

  const set = (patch: Partial<typeof EMPTY>) => { setFilters((f) => ({ ...f, ...patch })); setPage(1) }

  const run = async (task: () => Promise<unknown>) => {
    setBusy(true)
    setActionError('')
    setNotice('')
    try { await task() } catch (e) { setActionError((e as Error).message) }
    setBusy(false)
  }

  const audit = (e: EventOut, audit_status: AuditStatus) => run(async () => {
    // La API sobrescribe audit_source: se conserva el anterior si no se escribe uno nuevo.
    const audit_source = audit_status === 'pending' ? null : source.trim() || e.audit_source
    await api(`/events/${e.id}/audit`, 'PATCH', { audit_status, audit_source })
    // Si la fila sale del filtro y la página queda vacía, se retrocede.
    if (filters.audit_status && data?.items.length === 1 && page > 1) setPage(page - 1)
    else reload()
  })

  const allow = (e: EventOut) => {
    const warning = e.action_taken === 'blocked' ? '\n\nATENCIÓN: este evento fue BLOQUEADO como phishing.' : ''
    if (!confirm(`¿Agregar "${e.domain}" y todos sus subdominios a la lista blanca? Dejarán de analizarse.${warning}`)) return
    run(async () => {
      await api('/whitelist', 'POST', { domain: e.domain, description: `Agregado desde el evento #${e.id}` })
      setNotice(`${e.domain} se agregó a la lista blanca.`)
    })
  }

  const select = (key: keyof typeof EMPTY, label: string, opts: [string, string][]) => (
    <select className="input" aria-label={label} value={filters[key]}
      onChange={(e) => set(key === 'branch' ? { branch: e.target.value, pc_code: '' } : { [key]: e.target.value })}>
      <option value="">{label}</option>
      {opts.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
    </select>
  )

  return (
    <>
      <div className="card mb-4 flex flex-wrap items-center gap-2">
        <DateRange from={filters.date_from} to={filters.date_to} onChange={(date_from, date_to) => set({ date_from, date_to })} />
        {select('branch', 'Todas las sedes', BRANCHES.map((b) => [b, b]))}
        {select('pc_code', 'Todas las estaciones', stations.filter((s) => !filters.branch || s.branch === filters.branch).map((s) => [s.pc_code, s.pc_code]))}
        {select('action', 'Todas las acciones', Object.entries(ACTION_LABEL))}
        {select('audit_status', 'Toda auditoría', Object.entries(AUDIT_LABEL))}
        <button className="btn" onClick={() => set(EMPTY)}>Limpiar</button>
        <button className="btn btn-primary ml-auto" disabled={busy}
          onClick={() => run(() => download(`/reports/export.csv${query(filters)}`, 'phishguard_eventos.csv'))}>
          <Download size={16} /> Exportar CSV para Tesis / SPSS
        </button>
      </div>

      <div className="mb-3 flex flex-wrap items-center gap-2">
        <input className="input w-full max-w-md" aria-label="Fuente de verificación" maxLength={256} value={source}
          onChange={(e) => setSource(e.target.value)} placeholder="Fuente de verificación para las próximas marcas (ej. VirusTotal)" />
        <span className="text-xs text-slate-400">El CSV usa los filtros activos e incluye todas las páginas.</span>
      </div>

      <ErrorBox message={actionError || error} />
      {notice && <p role="status" className="mb-3 text-sm text-emerald-300">{notice}</p>}
      {!data ? !error && <Loading /> : (
        <section className="card overflow-x-auto">
          <table className="w-full">
            <thead><tr>{['Fecha (Perú)', 'Estación / usuario', 'URL', 'Acción', 'Prob.', 'T_inf / T_total (ms)', 'Auditoría', 'Marcar resultado'].map((h) => <th key={h} className="th">{h}</th>)}</tr></thead>
            <tbody>
              {data.items.map((e) => (
                <tr key={e.id} className="hover:bg-white/5">
                  <td className="td whitespace-nowrap">{dateTime(e.created_at)}</td>
                  <td className="td whitespace-nowrap">
                    <div className="font-mono">{e.pc_code}</div>
                    <div className="text-xs text-slate-400">{e.assigned_user} · {e.branch}</div>
                  </td>
                  {/* Texto plano a propósito: nunca enlazar una URL potencialmente maliciosa. */}
                  <td className="td"><div className="w-64 truncate font-mono text-xs" title={e.url}>{e.url}</div></td>
                  <td className={`td font-medium whitespace-nowrap ${ACTION_TONE[e.action_taken]}`}>{ACTION_LABEL[e.action_taken]}</td>
                  <td className="td whitespace-nowrap">{pct(e.probability)}</td>
                  <td className="td whitespace-nowrap">{num(e.t_inf_ms, 2)} / {num(e.t_total_ms, 1)}</td>
                  <td className="td whitespace-nowrap">
                    {AUDIT_LABEL[e.audit_status]}
                    {e.audit_source && <div className="max-w-40 truncate text-xs text-slate-400" title={e.audit_source}>{e.audit_source}</div>}
                  </td>
                  <td className="td">
                    <div className="flex gap-1">
                      {options(e).map((o) => (
                        <button key={o} className={`btn !px-2 !py-1 !text-xs ${e.audit_status === o ? 'btn-primary' : ''}`}
                          title={AUDIT_LABEL[o]} disabled={busy} onClick={() => audit(e, o)}>{SHORT[o]}</button>
                      ))}
                      {isAdmin && e.action_taken !== 'whitelisted' && (
                        <button className="btn !px-2 !py-1 !text-xs" title="Agregar dominio a la lista blanca"
                          aria-label={`Agregar ${e.domain} a la lista blanca`} disabled={busy} onClick={() => allow(e)}>
                          <ShieldPlus size={14} />
                        </button>
                      )}
                    </div>
                  </td>
                </tr>
              ))}
              {!data.items.length && <tr><td className="td py-8 text-center text-slate-400" colSpan={8}>No hay eventos con esos filtros.</td></tr>}
            </tbody>
          </table>
          <div className="mt-3 flex items-center justify-between text-sm text-slate-400">
            <span>{num(data.total)} eventos</span>
            <div className="flex items-center gap-2">
              <button className="btn" disabled={page <= 1} onClick={() => setPage(page - 1)}>Anterior</button>
              Página {page} de {pages}
              <button className="btn" disabled={page >= pages} onClick={() => setPage(page + 1)}>Siguiente</button>
              <button className="btn" onClick={reload}>Actualizar</button>
            </div>
          </div>
        </section>
      )}
    </>
  )
}

export default function Events() {
  const [tab, setTab] = useState<'events' | 'whitelist'>('events')
  return (
    <>
      <PageTitle title="Eventos, Auditoría y Reportes" subtitle="Auditoría retrospectiva y lista blanca institucional">
        {([['events', 'Registro de eventos'], ['whitelist', 'Lista Blanca']] as const).map(([id, label]) => (
          <button key={id} className={`btn ${tab === id ? 'btn-primary' : ''}`} onClick={() => setTab(id)}>{label}</button>
        ))}
      </PageTitle>
      {tab === 'events' ? <EventsTable /> : <Whitelist />}
    </>
  )
}
