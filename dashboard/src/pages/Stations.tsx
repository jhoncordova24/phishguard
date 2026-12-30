import { Link2, Lock, Pencil, Unlink } from 'lucide-react'
import { useCallback, useState, type FormEvent } from 'react'
import { api } from '../api'
import { useAuth } from '../auth'
import { ErrorBox, Loading, Modal, PageTitle } from '../components/ui'
import { dateTime, matches } from '../format'
import { useApi } from '../hooks'
import { confirmar } from '../components/confirm'
import { BRANCHES, type Branch, type Station, type StationIn } from '../types'

// last_seen_at solo se actualiza cuando la estación envía una URL a /predict.
const ONLINE_MS = 5 * 60_000

function status(s: Station): [string, string] {
  if (!s.is_active) return ['Desactivada', 'bg-muted/60']
  if (!s.last_seen_at) return ['Sin conexión aún', 'bg-muted/40']
  return Date.now() - Date.parse(s.last_seen_at) <= ONLINE_MS ? ['En línea', 'bg-good'] : ['Sin actividad', 'bg-warn']
}

function EditForm({ station, onClose, onSaved }: { station: Station; onClose: () => void; onSaved: () => void }) {
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  const submit = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault()
    const f = new FormData(e.currentTarget)
    const text = (name: string) => String(f.get(name) ?? '').trim()
    // PUT reemplaza el registro completo: se envían todos los campos de StationIn.
    const body: StationIn = {
      pc_code: text('pc_code'),
      assigned_user: text('assigned_user') || 'Sin asignar',
      area: text('area') || 'Por definir',
      branch: text('branch') as Branch,
      ip_address: text('ip_address') || null,
      hostname: text('hostname') || null,
      is_active: f.get('is_active') === 'on',
    }
    setBusy(true)
    try {
      await api(`/stations/${station.id}`, 'PUT', body)
      onSaved()
      onClose()
    } catch (err) {
      setError((err as Error).message)
      setBusy(false)
    }
  }

  const field = (name: keyof StationIn, label: string, max: number, extra: object = {}) => (
    <label className="block text-sm text-ink">
      {label}
      <input name={name} className="input mt-1 w-full" maxLength={max} defaultValue={String(station[name] ?? '')} {...extra} />
    </label>
  )

  return (
    <Modal title={`Editar ${station.pc_code}`} onClose={onClose}>
      <ErrorBox message={error} />
      <form onSubmit={submit} className="grid gap-3 sm:grid-cols-2">
        <div className="sm:col-span-2">{field('assigned_user', 'Nombre del trabajador', 128)}</div>
        {field('area', 'Área', 64)}
        <label className="block text-sm text-ink">
          Sede
          <select name="branch" className="input mt-1 w-full" defaultValue={station.branch}>
            {BRANCHES.map((b) => <option key={b}>{b}</option>)}
          </select>
        </label>
        {field('pc_code', 'Código PC', 32, { required: true, pattern: '[A-Za-z0-9_\\-]{1,32}' })}
        {field('ip_address', 'Dirección IP', 45)}
        {field('hostname', 'Nombre de equipo (hostname)', 128)}
        <label className="flex items-center gap-2 self-end pb-2 text-sm text-ink">
          <input type="checkbox" name="is_active" defaultChecked={station.is_active} /> Estación activa
        </label>
        {/* La extensión se identifica por pc_code. */}
        <p className="text-xs text-warn sm:col-span-2">Si cambia el Código PC, vuelva a elegir la estación en la extensión de ese equipo. La IP la toma el servidor sola cuando el equipo se conecta.</p>
        <div className="flex justify-end gap-2 sm:col-span-2">
          <button type="button" className="btn" onClick={onClose}>Cancelar</button>
          <button className="btn btn-primary" disabled={busy}>Guardar cambios</button>
        </div>
      </form>
    </Modal>
  )
}

export default function Stations() {
  const { isAdmin } = useAuth()
  const [showAll, setShowAll] = useState(false)
  const { data, error, stale, reload } = useApi<Station[]>(showAll ? '/stations' : '/stations?connected=true', 15_000)
  const [branch, setBranch] = useState('')
  const [editing, setEditing] = useState<Station | null>(null)
  const close = useCallback(() => setEditing(null), [])
  const [query, setQuery] = useState('')
  const rows = data?.filter((s) => (!branch || s.branch === branch)
    && matches(query, s.pc_code, s.assigned_user, s.area, s.ip_address, s.hostname)) ?? []
  const online = rows.filter((s) => status(s)[0] === 'En línea').length
  const [notice, setNotice] = useState('')
  const [actionError, setActionError] = useState('')

  // Libera el código para que otro equipo pueda elegirlo (equipo cambiado, formateado o mal configurado).
  const unlink = async (s: Station) => {
    if (!await confirmar({
      title: `¿Liberar ${s.pc_code}?`, action: 'Liberar', danger: true,
      message: 'Hágalo solo si la PC se cambió, se formateó o se configuró con un código equivocado. Su extensión y su agente de monitoreo dejarán de enviar datos hasta que se vuelvan a configurar.',
    })) return
    setNotice('')
    setActionError('')
    try {
      await api(`/stations/${s.id}/release`, 'POST')
      setNotice(`${s.pc_code} quedó libre: ya puede elegirse desde la extensión de otro equipo.`)
      reload()
    } catch (err) {
      setActionError((err as Error).message)
    }
  }

  return (
    <>
      <PageTitle title="Estaciones y Usuarios" subtitle={`${rows.length} estaciones · ${online} en línea (actividad en los últimos 5 min)`}>
        {!isAdmin && <span className="flex items-center gap-1 text-xs text-warn"><Lock size={14} /> Solo lectura (auditor)</span>}
        <label className="flex items-center gap-2 text-sm text-ink">
          <input type="checkbox" checked={showAll} onChange={(e) => setShowAll(e.target.checked)} /> Incluir las que nunca se conectaron
        </label>
        <input type="search" className="input" aria-label="Buscar estación" placeholder="Buscar PC, trabajador, área o IP…" value={query} onChange={(e) => setQuery(e.target.value)} />
        <select className="input" aria-label="Filtrar por sede" value={branch} onChange={(e) => setBranch(e.target.value)}>
          <option value="">Todas las sedes</option>
          {BRANCHES.map((b) => <option key={b}>{b}</option>)}
        </select>
      </PageTitle>
      <ErrorBox message={error || actionError} />
      {notice && <p role="status" className="mb-3 text-sm text-good">{notice}</p>}
      {!data ? !error && <Loading rows={8} /> : (
        <section className={`card overflow-x-auto ${stale ? 'stale' : ''}`} aria-busy={stale}>
          {!rows.length && <p className="text-sm text-muted">{query ? 'Ninguna estación coincide con la búsqueda. Si nunca se conectó, marque «Incluir las que nunca se conectaron».' : 'No hay estaciones conectadas para mostrar.'}</p>}
          <table className="w-full">
            <thead><tr>{['Estado', 'Código PC', 'Extensión', 'Trabajador', 'Equipo (nombre e IP)', 'Última actividad', ''].map((h, i) => <th key={i} className="th">{h}</th>)}</tr></thead>
            <tbody>
              {rows.map((s) => {
                const [label, dot] = status(s)
                return (
                  <tr key={s.id} className="hover:bg-subtle">
                    <td className="td whitespace-nowrap"><span className={`mr-2 inline-block size-2 rounded-full ${dot}`} />{label}</td>
                    <td className="td font-mono whitespace-nowrap">{s.pc_code}</td>
                    <td className="td whitespace-nowrap" title={s.claimed_at ? `Extensión vinculada el ${dateTime(s.claimed_at)}` : 'Ninguna extensión usa este código'}>
                      {s.device_linked || s.agent_linked
                        ? <span className="inline-flex items-center gap-1 text-good"><Link2 size={14} /> Vinculada</span>
                        : <span className="text-muted">Libre</span>}
                      {s.agent_linked && <span className="block text-xs text-muted">{s.device_linked ? 'extensión + monitor' : 'solo monitor'}</span>}
                    </td>
                    <td className="td">{s.assigned_user}<span className="block text-xs text-muted">{s.area} · {s.branch}</span></td>
                    <td className="td">{s.hostname ?? '—'}<span className="block font-mono text-xs text-muted">{s.ip_address ?? '—'}</span></td>
                    <td className="td whitespace-nowrap">{dateTime(s.last_seen_at)}</td>
                    <td className="td">
                      {isAdmin && (
                        <div className="flex w-22 flex-col gap-1">
                          <button className="btn btn-sm" onClick={() => setEditing(s)}><Pencil size={14} /> Editar</button>
                          {(s.device_linked || s.agent_linked) && <button className="btn btn-sm" onClick={() => unlink(s)}><Unlink size={14} /> Liberar</button>}
                        </div>
                      )}
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </section>
      )}
      {editing && <EditForm station={editing} onClose={close} onSaved={reload} />}
    </>
  )
}
