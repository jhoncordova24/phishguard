import { Check, Copy, Download, ShieldPlus } from 'lucide-react'
import { useCallback, useRef, useState } from 'react'
import { api, download, query } from '../api'
import { useAuth } from '../auth'
import { DateRange, ErrorBox, Loading, Modal, PageTitle } from '../components/ui'
import { ACTION_LABEL, AUDIT_LABEL, dateTime, num, pct } from '../format'
import { useApi } from '../hooks'
import { confirmar } from '../components/confirm'
import { BRANCHES, type AuditStatus, type EventOut, type EventPage, type Station } from '../types'

const EMPTY = { date_from: '', date_to: '', branch: '', pc_code: '', action: '', audit_status: '' }
const PAGE_SIZE = 25

const ACTION_TONE = { allowed: 'text-s1', blocked: 'text-s2', whitelisted: 'text-s3' }

// Mismas reglas que PATCH /events/{id}/audit: FP solo si se bloqueó; FN solo si se cargó.
const options = (e: EventOut): AuditStatus[] =>
  ['verified_ok', e.action_taken === 'blocked' ? 'confirmed_fp' : 'confirmed_fn', 'pending']
const SHORT: Record<AuditStatus, string> = { verified_ok: 'Correcto', confirmed_fp: 'Falso +', confirmed_fn: 'Falso −', pending: 'Pendiente' }

function EventDetail({ event: e, onClose }: { event: EventOut; onClose: () => void }) {
  const url = useRef<HTMLParagraphElement>(null)
  const [copied, setCopied] = useState(false)

  // navigator.clipboard no existe por http en la red local; copiar la selección funciona siempre.
  const copy = () => {
    window.getSelection()!.selectAllChildren(url.current!)
    setCopied(document.execCommand('copy'))
  }

  const rows: [string, string][] = [
    ['Fecha (Perú)', dateTime(e.created_at)],
    ['Estación', `${e.pc_code} · ${e.assigned_user} · ${e.branch}`],
    ['Dominio', e.domain],
    ['Acción', ACTION_LABEL[e.action_taken] + (e.probability != null ? ` · ${pct(e.probability)} de riesgo` : '')],
    ['T_inf / T_total', `${num(e.t_inf_ms, 2)} / ${num(e.t_total_ms, 1)} ms`],
    ['Auditoría', AUDIT_LABEL[e.audit_status] + (e.audit_source ? ` · ${e.audit_source}` : '')],
  ]

  return (
    <Modal title={`Evento #${e.id}`} onClose={onClose}>
      {/* Texto plano: se puede copiar, pero nunca abrir con un clic. */}
      <p ref={url} className="rounded-md bg-subtle p-3 font-mono text-xs break-all">{e.url}</p>
      <div className="mt-2 flex items-center justify-between gap-3">
        <span className="text-xs text-warn">No abra esta dirección fuera de un entorno aislado.</span>
        <button type="button" className="btn btn-sm" onClick={copy} autoFocus>
          {copied ? <><Check size={14} /> Copiada</> : <><Copy size={14} /> Copiar URL</>}
        </button>
      </div>
      <dl className="mt-4">
        {rows.map(([label, value]) => (
          <div key={label} className="flex justify-between gap-4 border-b border-line py-2 text-sm last:border-b-0">
            <dt className="shrink-0 text-muted">{label}</dt>
            <dd className="text-right break-all">{value}</dd>
          </div>
        ))}
      </dl>
    </Modal>
  )
}

function EventsTable({ fixed }: { fixed?: Partial<typeof EMPTY> }) {
  const { isAdmin } = useAuth()
  const [notice, setNotice] = useState('')
  const initial = { ...EMPTY, ...fixed }
  const [filters, setFilters] = useState(initial)
  const [page, setPage] = useState(1)
  const [actionError, setActionError] = useState('')
  const [busy, setBusy] = useState(false)
  const [detail, setDetail] = useState<EventOut | null>(null)
  const closeDetail = useCallback(() => setDetail(null), [])
  const { data, error, stale, reload } = useApi<EventPage>(`/events${query({ ...filters, page, page_size: PAGE_SIZE })}`)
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
    // La API sobrescribe audit_source: se reenvía el que ya tenía el evento.
    const audit_source = audit_status === 'pending' ? null : e.audit_source
    await api(`/events/${e.id}/audit`, 'PATCH', { audit_status, audit_source })
    // Si la fila sale del filtro y la página queda vacía, se retrocede.
    if (filters.audit_status && data?.items.length === 1 && page > 1) setPage(page - 1)
    else reload()
  })

  const allow = async (e: EventOut) => {
    const warning = e.action_taken === 'blocked' ? '\n\nATENCIÓN: este evento fue BLOQUEADO como phishing.' : ''
    if (!await confirmar({
      title: '¿Agregar a la lista blanca?', action: 'Agregar dominio', danger: e.action_taken === 'blocked',
      message: `"${e.domain}" y todos sus subdominios dejarán de analizarse.${warning}`,
    })) return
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
        {!fixed?.action && select('action', 'Todas las acciones', Object.entries(ACTION_LABEL))}
        {select('audit_status', 'Toda auditoría', Object.entries(AUDIT_LABEL))}
        <button className="btn" onClick={() => set(initial)}>Limpiar</button>
      </div>

      <div className="mb-3 flex justify-end">
        <button className="btn btn-primary ml-auto whitespace-nowrap" disabled={busy}
          onClick={() => run(() => download(`/reports/export.csv${query(filters)}`, 'phishguard_eventos.csv'))}>
          <Download size={16} /> Exportar CSV
        </button>
      </div>

      <ErrorBox message={actionError || error} />
      {notice && <p role="status" className="mb-3 text-sm text-good">{notice}</p>}
      {!data ? !error && <Loading rows={8} /> : (
        <section className={`card overflow-x-auto ${stale ? 'stale' : ''}`} aria-busy={stale}>
          <table className="w-full">
            <thead><tr>{['Fecha (Perú)', 'Estación / usuario', 'URL', 'Acción / riesgo', 'T_inf / T_total (ms)', 'Resultado de la auditoría'].map((h) => <th key={h} className="th">{h}</th>)}</tr></thead>
            <tbody>
              {data.items.map((e) => (
                <tr key={e.id} className="hover:bg-subtle">
                  <td className="td w-28">{dateTime(e.created_at)}</td>
                  <td className="td whitespace-nowrap">
                    <div className="font-mono">{e.pc_code}</div>
                    <div className="text-xs text-muted">{e.assigned_user} · {e.branch}</div>
                  </td>
                  {/* Texto plano a propósito: nunca enlazar una URL potencialmente maliciosa. */}
                  <td className="td">
                    <button type="button" className="block w-52 cursor-pointer truncate text-left font-mono text-xs hover:text-accent hover:underline"
                      title="Ver la URL completa" onClick={() => setDetail(e)}>{e.url}</button>
                  </td>
                  <td className={`td font-medium whitespace-nowrap ${ACTION_TONE[e.action_taken]}`}>{ACTION_LABEL[e.action_taken]}
                    {e.probability != null && <div className="text-xs font-normal text-muted">{pct(e.probability)} de riesgo</div>}
                  </td>
                  <td className="td whitespace-nowrap">{num(e.t_inf_ms, 2)} / {num(e.t_total_ms, 1)}</td>
                  <td className="td">
                    <div>{AUDIT_LABEL[e.audit_status]}</div>
                    {e.audit_source && <div className="w-56 truncate text-xs text-muted" title={e.audit_source}>{e.audit_source}</div>}
                    <div className="mt-1 flex gap-1">
                      {options(e).map((o) => (
                        <button key={o} className={`btn btn-sm ${e.audit_status === o ? 'btn-selected' : ''}`}
                          title={AUDIT_LABEL[o]} disabled={busy} onClick={() => audit(e, o)}>{SHORT[o]}</button>
                      ))}
                      {isAdmin && e.action_taken !== 'whitelisted' && (
                        <button className="btn btn-sm" title="Agregar dominio a la lista blanca"
                          aria-label={`Agregar ${e.domain} a la lista blanca`} disabled={busy} onClick={() => allow(e)}>
                          <ShieldPlus size={14} />
                        </button>
                      )}
                    </div>
                  </td>
                </tr>
              ))}
              {!data.items.length && <tr><td className="td py-8 text-center text-muted" colSpan={6}>No hay eventos con esos filtros.</td></tr>}
            </tbody>
          </table>
          <div className="mt-3 flex items-center justify-between text-sm text-muted">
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
      {detail && <EventDetail event={detail} onClose={closeDetail} />}
    </>
  )
}

export default function Events() {
  return (
    <>
      <PageTitle title="Auditoría" subtitle="Revisión de todos los eventos registrados." />
      <EventsTable />
    </>
  )
}

export function Blocked() {
  return (
    <>
      <PageTitle title="Bloqueos" subtitle="Páginas que PhishGuard detuvo por parecer phishing." />
      <EventsTable fixed={{ action: 'blocked' }} />
    </>
  )
}
