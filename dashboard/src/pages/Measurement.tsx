import { AlertTriangle, CalendarClock, CheckCircle2, Download, Lock, Server, Trash2, XCircle } from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { api, download } from '../api'
import { useAuth } from '../auth'
import { Compliance, ErrorBox, Loading, PageTitle } from '../components/ui'
import { dateTime, num } from '../format'
import { useApi } from '../hooks'
import { confirmar } from '../components/confirm'
import type { Device, Measurement, MeasurementProgress, MeasurementResult, MeasurementStation, MeasurementStatus } from '../types'

const MIN_VERSION = [1, 3, 0] // primera versión de la extensión que se pausa sola

const STATUS: Record<MeasurementStatus, [string, string]> = {
  programada: ['Programada', 'bg-subtle text-ink'],
  basal: ['Fase basal en curso', 'bg-warn/15 text-warn'],
  operacion: ['Fase de operación en curso', 'bg-good/10 text-good'],
  terminada: ['Terminada', 'bg-subtle text-muted'],
  cancelada: ['Cancelada', 'bg-bad/10 text-bad'],
}
const LIVE: MeasurementStatus[] = ['programada', 'basal', 'operacion']

export function supportsPause(version: string | null): boolean {
  if (!version) return false
  const parts = version.split('.').map(Number)
  for (let i = 0; i < MIN_VERSION.length; i++) {
    if ((parts[i] ?? 0) !== MIN_VERSION[i]) return (parts[i] ?? 0) > MIN_VERSION[i]
  }
  return true
}

/** Lista para medir: extensión que se pausa sola, ya recibió la programación y agente encendido. */
const ready = (s: MeasurementStation) => supportsPause(s.extension_version) && s.schedule_received && s.agent_ready

/** Valor para <input type="datetime-local"> en la hora de este navegador. */
function localInput(d: Date): string {
  const p = (n: number) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}T${p(d.getHours())}:${p(d.getMinutes())}`
}

function Badge({ status }: { status: MeasurementStatus }) {
  const [label, tone] = STATUS[status]
  return <span className={`inline-flex rounded-full px-2 py-0.5 text-xs font-medium whitespace-nowrap ${tone}`}>{label}</span>
}

const Yes = ({ ok, yes, no }: { ok: boolean; yes: string; no: string }) => ok
  ? <span className="inline-flex items-center gap-1 text-good"><CheckCircle2 size={14} /> {yes}</span>
  : <span className="inline-flex items-center gap-1 text-warn"><XCircle size={14} /> {no}</span>

function signed(v: number | null, digits: number) {
  if (v == null) return '—'
  const r = Number(v.toFixed(digits)) // sin "-0.000"
  return `${r > 0 ? '+' : ''}${num(r === 0 ? 0 : r, digits)}`
}

function Results({ progress }: { progress: MeasurementProgress }) {
  const { run, results, server_result_valid } = progress
  const [error, setError] = useState('')
  const exportar = (tipo: 'resumen' | 'muestras') => {
    setError('')
    download(`/measurements/${run.id}/export.csv?tipo=${tipo}`, `phishguard_medicion${run.id}_${tipo}.csv`)
      .catch((e) => setError((e as Error).message))
  }
  const row = (r: MeasurementResult) => {
    const servidor = r.pc_code === null
    const dudoso = servidor && !server_result_valid
    return (
      <tr key={r.pc_code ?? 'servidor'} className="hover:bg-subtle">
        <td className="td whitespace-nowrap font-mono">{servidor ? <span className="inline-flex items-center gap-1 font-sans font-medium"><Server size={14} /> Servidor</span> : r.pc_code}</td>
        <td className="td text-right font-mono">{num(r.basal_samples)} / {num(r.operacion_samples)}</td>
        <td className="td text-right font-mono">{num(r.cpu_basal, 3)}</td>
        <td className="td text-right font-mono">{num(r.cpu_operacion, 3)}</td>
        <td className="td text-right font-mono font-semibold">{signed(r.delta_cpu, 3)}</td>
        <td className="td">{dudoso ? <span className="text-xs text-muted">No válido en prueba</span> : <Compliance ok={r.cpu_ok} />}</td>
        <td className="td text-right font-mono">{num(r.ram_basal, 1)}</td>
        <td className="td text-right font-mono">{num(r.ram_operacion, 1)}</td>
        <td className="td text-right font-mono font-semibold">{signed(r.delta_ram, 1)}</td>
        <td className="td">{dudoso ? <span className="text-xs text-muted">No válido en prueba</span> : <Compliance ok={r.ram_ok} />}</td>
      </tr>
    )
  }
  return (
    <div className="mt-6 border-t border-line pt-4">
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <h3 className="font-semibold">Resultados de la medición #{run.id}</h3>
        <span className="text-xs text-muted">Promedios en su horario exacto · Δ = operación − basal · umbrales: ΔCPU &lt; 5 %, ΔRAM &lt; 150 MB</span>
        <div className="ml-auto flex gap-2">
          <button className="btn btn-sm" onClick={() => exportar('resumen')}><Download size={14} /> Exportar resumen (CSV)</button>
          <button className="btn btn-sm" onClick={() => exportar('muestras')}><Download size={14} /> Exportar muestras (CSV)</button>
        </div>
      </div>
      <ErrorBox message={error} />
      {!results.length ? <p className="text-sm text-muted">Aún no hay muestras en el horario de esta medición.</p> : (
        <table className="w-full">
          <thead><tr>{['Equipo', 'Muestras basal / operación', 'CPU basal %', 'CPU operación %', 'ΔCPU %', '', 'RAM basal MB', 'RAM operación MB', 'ΔRAM MB', ''].map((h, i) => <th key={i} className="th">{h}</th>)}</tr></thead>
          <tbody>{results.map(row)}</tbody>
        </table>
      )}
      {!server_result_valid && results.some((r) => r.pc_code === null) && (
        <p className="mt-2 text-xs text-muted">Prueba con algunas PC: las demás siguieron consultando al servidor durante la basal, así que el resultado del servidor no es válido. Lo será en una medición con todas las PC.</p>
      )}
    </div>
  )
}

function ScheduleForm({ onCreated }: { onCreated: (m: Measurement) => void }) {
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [scope, setScope] = useState<'todas' | 'algunas'>('todas')
  const [picked, setPicked] = useState<string[]>([])
  const { data: devices } = useApi<Device[]>('/devices')
  const codes = devices?.filter((d) => d.extension !== 'no_instalada').map((d) => d.pc_code) ?? []
  const suggested = new Date(Date.now() + 35 * 60_000)
  suggested.setMinutes(Math.ceil(suggested.getMinutes() / 5) * 5, 0, 0)

  const submit = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault()
    const f = new FormData(e.currentTarget)
    const start = new Date(String(f.get('start')))
    const basal = Number(f.get('basal'))
    const operacion = Number(f.get('operacion'))
    const until = new Date(start.getTime() + (basal + operacion) * 60_000)
    if (scope === 'algunas' && !picked.length) { setError('Elija al menos una PC.'); return }
    const quienes = scope === 'todas' ? 'todas las PCs' : picked.join(', ')
    if (!await confirmar({
      title: '¿Programar la medición?', action: 'Programar',
      message: `PCs: ${quienes}\nBasal: ${dateTime(start.toISOString())} (${basal} min)\nTermina: ${dateTime(until.toISOString())}\n\nDurante la basal PhishGuard se pausa solo en ${quienes}. Avise a los usuarios que tengan Chrome abierto sin navegar.`,
    })) return
    setBusy(true)
    setError('')
    try {
      onCreated(await api<Measurement>('/measurements', 'POST', {
        start_at: start.toISOString(), basal_minutes: basal, operacion_minutes: operacion,
        stations: scope === 'todas' ? null : picked,
      }))
    } catch (err) {
      setError((err as Error).message)
    }
    setBusy(false)
  }

  return (
    <section className="card mb-6">
      <h2 className="mb-3 flex items-center gap-2 font-semibold"><CalendarClock size={18} /> Programar una medición</h2>
      <ErrorBox message={error} />
      <form onSubmit={submit} className="flex flex-wrap items-end gap-3">
        <label className="text-sm text-ink">Inicio de la basal
          <input name="start" type="datetime-local" required className="input mt-1 block" defaultValue={localInput(suggested)} />
        </label>
        <label className="text-sm text-ink">Basal (min)
          <input name="basal" type="number" min={1} max={60} required className="input mt-1 block w-24" defaultValue={30} />
        </label>
        <label className="text-sm text-ink">Operación (min)
          <input name="operacion" type="number" min={1} max={180} required className="input mt-1 block w-24" defaultValue={60} />
        </label>
        <label className="text-sm text-ink">PCs
          <select className="input mt-1 block" value={scope} onChange={(e) => setScope(e.target.value as 'todas' | 'algunas')}>
            <option value="todas">Todas (medición real)</option>
            <option value="algunas">Solo algunas (prueba)</option>
          </select>
        </label>
        <button className="btn btn-primary" disabled={busy}>Programar</button>
        {scope === 'algunas' && (
          <fieldset className="w-full">
            <legend className="mb-1 text-sm text-ink">Elija las PCs de la prueba (las demás siguen protegidas y sus muestras no se guardan):</legend>
            <div className="flex flex-wrap gap-x-4 gap-y-1">
              {codes.map((c) => (
                <label key={c} className="flex items-center gap-1 font-mono text-sm">
                  <input type="checkbox" checked={picked.includes(c)}
                    onChange={(e) => setPicked(e.target.checked ? [...picked, c] : picked.filter((x) => x !== c))} /> {c}
                </label>
              ))}
            </div>
          </fieldset>
        )}
      </form>
      <p className="mt-3 text-xs text-muted">
        Prográmela con al menos 10 minutos de anticipación: cada extensión consulta el servidor cada 2 minutos.
        En la basal la extensión se pausa sola (ícono «II» gris) y vuelve sola en la operación; el agente de monitoreo
        mide en ambas fases sin que nadie toque la PC. Durante la basal, Chrome debe quedar abierto <b>sin navegar</b>.
      </p>
    </section>
  )
}

function Progress({ runId, isAdmin, onChanged, onDeleted }: { runId: number; isAdmin: boolean; onChanged: () => void; onDeleted: (msg: string) => void }) {
  const { data, error, reload } = useApi<MeasurementProgress>(`/measurements/${runId}/status`, 15_000)
  const [actionError, setActionError] = useState('')
  if (!data) return error ? <ErrorBox message={error} /> : <div className="mb-6"><Loading rows={8} /></div>
  const { run, server, stations } = data
  const listas = stations.filter(ready).length
  const contaminadas = stations.filter((s) => s.events_in_basal > 0)
  const enCurso = LIVE.includes(run.status) // el estado del agente solo importa antes de terminar

  const cancel = async () => {
    if (!await confirmar({
      title: `¿Cancelar la medición #${run.id}?`, action: 'Cancelar medición', danger: true,
      message: 'Los agentes dejan de medir en 1 minuto. Las extensiones que aún no se pausaron ya no lo harán; las que ya están en pausa vuelven solas al terminar la basal programada.',
    })) return
    try {
      await api(`/measurements/${run.id}/cancel`, 'POST')
      reload()
      onChanged()
    } catch (err) {
      setActionError((err as Error).message)
    }
  }

  const remove = async () => {
    if (!await confirmar({
      title: `¿Eliminar la medición #${run.id}?`, action: 'Eliminar', danger: true,
      message: `Se borrarán TODAS las muestras de CPU y RAM tomadas entre ${dateTime(run.start_at)} y ${dateTime(run.end_at)}.\n\nÚselo solo para pruebas: no se puede deshacer. No borra eventos, latencias ni estaciones.`,
    })) return
    try {
      const r = await api<{ deleted_samples: number }>(`/measurements/${run.id}`, 'DELETE')
      onDeleted(`Medición #${run.id} eliminada junto con ${r.deleted_samples} muestras.`)
    } catch (err) {
      setActionError((err as Error).message)
    }
  }

  return (
    <section className="card mb-6 overflow-x-auto">
      <div className="mb-3 flex flex-wrap items-center gap-3">
        <h2 className="font-semibold">Medición #{run.id}</h2>
        <Badge status={run.status} />
        {run.stations && <span className="rounded-full bg-warn/15 px-2 py-0.5 text-xs font-medium text-warn">Prueba: {run.stations.join(', ')}</span>}
        <span className="text-sm text-muted">
          Basal {dateTime(run.start_at)} → {dateTime(run.basal_end)} · Operación hasta {dateTime(run.end_at)}
        </span>
        {isAdmin && LIVE.includes(run.status) && <button className="btn btn-sm ml-auto" onClick={cancel}>Cancelar medición</button>}
      </div>
      <ErrorBox message={actionError} />
      {LIVE.includes(run.status) && (
        <p className="mb-3 text-sm">
          <b>{listas} de {stations.length}</b> estaciones listas (extensión 1.3.0 o superior, programación recibida y agente encendido).
          {run.status === 'programada' && listas < stations.length && ' Las que no estén listas no se pausarán o no medirán: revíselas antes del inicio.'}
        </p>
      )}
      {contaminadas.length > 0 && (
        <p className="mb-3 flex items-center gap-2 text-sm text-bad">
          <AlertTriangle size={16} className="shrink-0" />
          Hubo análisis de páginas durante la basal en {contaminadas.map((s) => s.pc_code).join(', ')}: su extensión no se pausó y esa basal no sirve como control.
        </p>
      )}
      <table className="w-full">
        <thead><tr>{['Equipo', 'Sede', 'Extensión', 'Programación', ...(enCurso ? ['Agente de monitoreo'] : []), 'Muestras basal', 'Muestras operación', 'Páginas en basal'].map((h) => <th key={h} className="th">{h}</th>)}</tr></thead>
        <tbody>
          <tr className="hover:bg-subtle">
            <td className="td whitespace-nowrap"><span className="inline-flex items-center gap-1 font-medium"><Server size={14} /> Servidor</span></td>
            <td className="td text-muted">—</td>
            <td className="td text-muted">—</td>
            <td className="td text-muted">—</td>
            {enCurso && <td className="td whitespace-nowrap"><Yes ok={server.agent_ready} yes="Listo" no={server.agent_seen_at ? `Sin señal desde ${dateTime(server.agent_seen_at)}` : 'Sin señal'} /></td>}
            <td className="td text-right font-mono">{num(server.basal_samples)}</td>
            <td className="td text-right font-mono">{num(server.operacion_samples)}</td>
            <td className="td text-muted">—</td>
          </tr>
          {stations.map((s) => (
            <tr key={s.pc_code} className="hover:bg-subtle">
              <td className="td whitespace-nowrap font-mono" title={s.hostname ?? undefined}>{s.pc_code}</td>
              <td className="td">{s.branch}</td>
              <td className="td whitespace-nowrap">
                {supportsPause(s.extension_version)
                  ? <span className="text-good">{s.extension_version}</span>
                  : <span className="text-warn" title="Actualice la extensión a 1.3.0 y pulse Recargar">{s.extension_version ?? 'Sin dato'} · actualizar</span>}
              </td>
              <td className="td whitespace-nowrap"><Yes ok={s.schedule_received} yes="Recibida" no="Pendiente" /></td>
              {enCurso && <td className="td whitespace-nowrap"><Yes ok={s.agent_ready} yes="Listo" no={s.agent_seen_at ? `Sin señal desde ${dateTime(s.agent_seen_at)}` : 'No instalado'} /></td>}
              <td className="td text-right font-mono">{num(s.basal_samples)}</td>
              <td className="td text-right font-mono">{num(s.operacion_samples)}</td>
              <td className={`td text-right font-mono ${s.events_in_basal ? 'text-bad font-semibold' : ''}`}>{num(s.events_in_basal)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="mt-3 text-xs text-muted">
        Se listan las estaciones activas con extensión vinculada. «Programación: Pendiente» se corrige sola en máx. 2 min si
        Chrome está abierto.{enCurso && <> «Agente: No instalado» requiere ejecutar una vez <span className="font-mono">analysis\instalar_medicion_programada.bat</span> en esa PC.</>}
      </p>
      <Results progress={data} />
      {isAdmin && !enCurso && (
        <button className="btn btn-sm mt-4 text-bad" onClick={remove}>
          <Trash2 size={12} /> Eliminar medición y sus muestras
        </button>
      )}
    </section>
  )
}

export default function MeasurementPage() {
  const { isAdmin } = useAuth()
  const { data, error, reload } = useApi<Measurement[]>('/measurements', 30_000)
  const [selected, setSelected] = useState<number | null>(null)
  const [notice, setNotice] = useState('')
  const current = data?.find((m) => LIVE.includes(m.status)) ?? data?.[0]
  const shown = selected ?? current?.id

  return (
    <>
      <PageTitle title="Medición programada" subtitle="Basal y operación a la misma hora en todas las estaciones, sin tocar cada PC">
        {!isAdmin && <span className="flex items-center gap-1 text-xs text-warn"><Lock size={14} /> Solo lectura (auditor)</span>}
      </PageTitle>
      <ErrorBox message={error} />
      {notice && <p role="status" className="mb-3 text-sm text-good">{notice}</p>}
      {isAdmin && <ScheduleForm onCreated={(m) => { setSelected(m.id); setNotice(''); reload() }} />}
      {!data ? !error && <Loading rows={4} /> : (
        <>
          {shown != null && <Progress key={shown} runId={shown} isAdmin={isAdmin} onChanged={reload}
            onDeleted={(msg) => { setNotice(msg); setSelected(null); reload() }} />}
          <section className="card overflow-x-auto">
            <h2 className="mb-3 font-semibold">Historial</h2>
            {!data.length && <p className="text-sm text-muted">Aún no se ha programado ninguna medición.</p>}
            {data.length > 0 && (
              <table className="w-full">
                <thead><tr>{['#', 'Inicio basal', 'Basal', 'Operación', 'Fin', 'PCs', 'Estado', 'Programada por', ''].map((h, i) => <th key={i} className="th">{h}</th>)}</tr></thead>
                <tbody>
                  {data.map((m) => (
                    <tr key={m.id} className={`hover:bg-subtle ${m.id === shown ? 'bg-subtle' : ''}`}>
                      <td className="td font-mono">{m.id}</td>
                      <td className="td whitespace-nowrap">{dateTime(m.start_at)}</td>
                      <td className="td">{m.basal_minutes} min</td>
                      <td className="td">{m.operacion_minutes} min</td>
                      <td className="td whitespace-nowrap">{dateTime(m.end_at)}</td>
                      <td className="td">{m.stations ? <span className="text-warn">Prueba: {m.stations.join(', ')}</span> : 'Todas'}</td>
                      <td className="td"><Badge status={m.status} /></td>
                      <td className="td">{m.created_by}</td>
                      <td className="td">{m.id !== shown && <button className="btn btn-sm" onClick={() => setSelected(m.id)}>Ver avance</button>}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
            <p className="mt-3 text-xs text-muted">
              Para analizar una medición en «Consumo de recursos», filtre por la fecha de su inicio: así no se mezclan pruebas anteriores.
            </p>
          </section>
        </>
      )}
    </>
  )
}
