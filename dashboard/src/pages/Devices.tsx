import { Lock, Pause, Play } from 'lucide-react'
import { useState } from 'react'
import { api } from '../api'
import { useAuth } from '../auth'
import { ErrorBox, Loading, PageTitle } from '../components/ui'
import { dateTime, matches } from '../format'
import { useApi } from '../hooks'
import { confirmar } from '../components/confirm'
import { supportsPause } from './Measurement'
import { BRANCHES, type Device, type DeviceExtension } from '../types'

const EXTENSION: Record<DeviceExtension, [string, string, string]> = {
  // [texto, color del punto, explicación]
  activa: ['Activa', 'bg-good', 'Protegiendo: consultó al servidor en los últimos 5 minutos.'],
  pausada: ['Pausada desde el panel', 'bg-bad', 'Sin protección por orden del administrador.'],
  pausa_pendiente: ['Pausando…', 'bg-warn', 'La PC recibirá la orden en su próxima consulta (máx. 2 minutos).'],
  reanudacion_pendiente: ['Reanudando…', 'bg-warn', 'La PC recibirá la orden en su próxima consulta (máx. 2 minutos).'],
  medicion: ['En pausa (medición)', 'bg-muted', 'Pausa automática durante la fase basal de la medición programada.'],
  sin_senal: ['Sin señal', 'bg-muted/40', 'Sin noticias en más de 5 minutos: Chrome cerrado, PC apagada, sin red o extensión desactivada.'],
  no_instalada: ['No instalada', 'bg-muted/20', 'Ninguna extensión eligió este código.'],
}

const Dot = ({ tone }: { tone: string }) => <span className={`mr-2 inline-block size-2 shrink-0 rounded-full ${tone}`} />

function pcCell(d: Device) {
  if (d.pc === 'encendida') return <><Dot tone="bg-good" />Encendida</>
  return (
    <>
      <Dot tone="bg-muted/40" /><span className="text-muted">{d.has_agent ? 'Apagada o sin red' : 'Sin señal (sin agente)'}</span>
      {d.has_agent && d.agent_seen_at && <span className="block text-xs text-muted">desde {dateTime(d.agent_seen_at)}</span>}
    </>
  )
}

export default function Devices() {
  const { isAdmin } = useAuth()
  const { data, error, reload } = useApi<Device[]>('/devices', 15_000)
  const [branch, setBranch] = useState('')
  const [view, setView] = useState('')
  const [query, setQuery] = useState('')
  const [busy, setBusy] = useState<number | null>(null)
  const [actionError, setActionError] = useState('')
  const [notice, setNotice] = useState('')

  const all = data ?? []
  const rows = all.filter((d) => (!branch || d.branch === branch)
    && (!view || (view === 'encendida' ? d.pc === 'encendida' : d.extension === view))
    && matches(query, d.pc_code, d.assigned_user, d.area, d.hostname, d.ip_address))
  const count = (f: (d: Device) => boolean) => all.filter(f).length

  const toggle = async (d: Device) => {
    const pausar = !d.remote_paused
    if (pausar && !await confirmar({
      title: `¿Pausar PhishGuard en ${d.pc_code}?`, action: 'Pausar protección', danger: true,
      message: `La PC de ${d.assigned_user} quedará SIN protección contra phishing hasta que la reanude.\n\nLa orden llega en máx. 2 minutos y queda registrada a su nombre.`,
    })) return
    setBusy(d.id)
    setActionError('')
    setNotice('')
    try {
      await api(`/devices/${d.id}/pause`, 'POST', { paused: pausar })
      setNotice(`${d.pc_code}: ${pausar ? 'pausa' : 'reanudación'} enviada. Se aplicará en la próxima consulta de la PC (máx. 2 minutos).`)
      reload()
    } catch (err) {
      setActionError((err as Error).message)
    }
    setBusy(null)
  }

  const tile = (key: string, label: string, value: number, tone: string) => (
    <button type="button" onClick={() => setView(view === key ? '' : key)}
      className={`card !p-4 text-left transition hover:bg-subtle ${view === key ? 'ring-2 ring-accent' : ''}`}>
      <span className="flex items-center text-sm text-muted"><Dot tone={tone} />{label}</span>
      <span className="mt-1 block text-2xl font-semibold">{value}</span>
    </button>
  )

  return (
    <>
      <PageTitle title="Equipos" subtitle="Estado en vivo de cada PC y de su extensión. Se actualiza cada 15 segundos.">
        {!isAdmin && <span className="flex items-center gap-1 text-xs text-warn"><Lock size={14} /> Solo lectura (auditor)</span>}
        <input type="search" className="input" aria-label="Buscar equipo" placeholder="Buscar PC, trabajador, área o IP…" value={query} onChange={(e) => setQuery(e.target.value)} />
        <select className="input" aria-label="Filtrar por sede" value={branch} onChange={(e) => setBranch(e.target.value)}>
          <option value="">Todas las sedes</option>
          {BRANCHES.map((b) => <option key={b}>{b}</option>)}
        </select>
      </PageTitle>
      <ErrorBox message={error || actionError} />
      {notice && <p role="status" className="mb-3 text-sm text-good">{notice}</p>}
      {!data ? !error && <Loading cards={5} cols="grid-cols-2 md:grid-cols-5" rows={8} /> : (
        <>
          <div className="mb-6 grid grid-cols-2 gap-3 md:grid-cols-5">
            {tile('encendida', 'PC encendidas', count((d) => d.pc === 'encendida'), 'bg-good')}
            {tile('activa', 'Extensión activa', count((d) => d.extension === 'activa'), 'bg-good')}
            {tile('pausada', 'Pausadas desde el panel', count((d) => d.extension === 'pausada' || d.extension === 'pausa_pendiente'), 'bg-bad')}
            {tile('medicion', 'En pausa por medición', count((d) => d.extension === 'medicion'), 'bg-muted')}
            {tile('sin_senal', 'Sin señal', count((d) => d.extension === 'sin_senal'), 'bg-muted/40')}
          </div>
          <section className="card overflow-x-auto">
            {view && <p className="mb-3 text-sm text-muted">Filtrando por un indicador. <button className="underline" onClick={() => setView('')}>Ver todas</button></p>}
            {!rows.length && <p className="text-sm text-muted">Ningún equipo coincide con el filtro.</p>}
            <table className="w-full">
              <thead><tr>{['Código PC', 'Trabajador', 'PC', 'Extensión PhishGuard', 'Última señal de la extensión', ''].map((h, i) => <th key={i} className="th">{h}</th>)}</tr></thead>
              <tbody>
                {rows.map((d) => {
                  const [label, tone, help] = EXTENSION[d.extension]
                  const pausedBy = d.remote_paused && d.remote_paused_by
                    ? `Pausada por ${d.remote_paused_by} el ${dateTime(d.remote_paused_at)}` : ''
                  return (
                    <tr key={d.id} className="hover:bg-subtle">
                      <td className="td font-mono whitespace-nowrap" title={d.hostname ?? undefined}>{d.pc_code}</td>
                      <td className="td whitespace-nowrap">{d.assigned_user}<span className="block text-xs text-muted">{d.area} · {d.branch}</span></td>
                      <td className="td whitespace-nowrap">{pcCell(d)}</td>
                      <td className="td" title={help}>
                        <span className={`inline-flex items-center whitespace-nowrap ${d.extension === 'pausada' ? 'font-medium text-bad' : ''}`}><Dot tone={tone} />{label}</span>
                        {d.extension_version && <span className="block text-xs text-muted">versión {d.extension_version}</span>}
                        {pausedBy && <span className="block text-xs text-muted">{pausedBy}</span>}
                      </td>
                      <td className="td whitespace-nowrap">{dateTime(d.extension_seen_at)}</td>
                      <td className="td">
                        {isAdmin && d.extension !== 'no_instalada' && (
                          <button className="btn btn-sm" disabled={busy === d.id} onClick={() => toggle(d)}
                            title={supportsPause(d.extension_version) ? undefined : 'Requiere la extensión 1.3.0 o superior'}>
                            {d.remote_paused ? <><Play size={14} /> Reanudar</> : <><Pause size={14} /> Pausar</>}
                          </button>
                        )}
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
            <p className="mt-3 text-xs text-muted">
              «PC encendida» se sabe por el agente de medición programada (avisa cada minuto) o porque la extensión consultó al servidor.
              Si la extensión dice «Sin señal» pero la PC está encendida, Chrome está cerrado o la extensión fue desactivada en esa PC.
              Pausar o reanudar requiere la extensión 1.3.0 y llega en máx. 2 minutos.
            </p>
          </section>
        </>
      )}
    </>
  )
}
