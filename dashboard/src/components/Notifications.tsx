import { Bell, ShieldAlert, WifiOff, X } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { dateTime, pct } from '../format'
import { useApi } from '../hooks'
import type { EventOut, EventPage } from '../types'

const POLL_MS = 5000
const TOAST_MS = 8000

function AlertBody({ e }: { e: EventOut }) {
  return (
    <div className="min-w-0 text-sm">
      <div className="truncate font-mono text-white" title={e.domain}>{e.domain}</div>
      <div className="text-slate-300">{e.assigned_user} · {e.pc_code} · {e.branch}</div>
      <div className="text-xs text-slate-400">Probabilidad {pct(e.probability)} · {dateTime(e.created_at)}</div>
    </div>
  )
}

export default function Notifications() {
  // /events es más liviano que /dashboard/summary para consultar cada 5 s.
  const { data, error } = useApi<EventPage>('/events?action=blocked&page_size=20', POLL_MS)
  const [open, setOpen] = useState(false)
  const [unread, setUnread] = useState(0)
  const [toasts, setToasts] = useState<EventOut[]>([])
  const lastId = useRef<number | null>(null)
  const timers = useRef<number[]>([])

  useEffect(() => () => timers.current.forEach(clearTimeout), [])

  useEffect(() => {
    if (!data) return
    const maxId = Math.max(0, ...data.items.map((e) => e.id))
    // La primera respuesta fija la línea base: no se notifica el historial.
    if (lastId.current === null) { lastId.current = maxId; return }
    const fresh = data.items.filter((e) => e.id > lastId.current!)
    if (!fresh.length) return
    lastId.current = maxId
    setUnread((n) => n + fresh.length)
    setToasts((t) => [...fresh, ...t].slice(0, 4))
    const ids = new Set(fresh.map((e) => e.id))
    timers.current.push(window.setTimeout(() => setToasts((t) => t.filter((e) => !ids.has(e.id))), TOAST_MS))
  }, [data])

  const toggle = () => { setOpen((o) => !o); setUnread(0) }

  return (
    <>
      {error && <span className="flex items-center gap-1 text-xs text-amber-300" title={error}><WifiOff size={14} /> Sin conexión</span>}
      <button className="btn relative !p-2" onClick={toggle} aria-label={`Alertas, ${unread} sin leer`}>
        <Bell size={18} />
        {unread > 0 && (
          <span className="absolute -top-1.5 -right-1.5 min-w-5 rounded-full bg-red-600 px-1 text-xs font-bold text-white">
            {unread > 99 ? '99+' : unread}
          </span>
        )}
      </button>

      {open && (
        <aside className="fixed top-14 right-0 bottom-0 z-30 w-full max-w-sm overflow-y-auto border-l border-white/10 bg-[#0d1524] p-4 shadow-2xl">
          <div className="mb-3 flex items-center justify-between">
            <h2 className="font-semibold text-white">Alertas Recientes de Bloqueo</h2>
            <button className="btn !p-1" onClick={() => setOpen(false)} aria-label="Cerrar panel"><X size={16} /></button>
          </div>
          {data?.items.length === 0 && <p className="text-sm text-slate-400">Sin bloqueos registrados.</p>}
          <ul className="space-y-2">
            {data?.items.map((e) => (
              <li key={e.id} className="flex gap-3 rounded-lg border border-white/10 bg-[#111a2b] p-3">
                <ShieldAlert size={18} className="mt-0.5 shrink-0 text-orange-400" />
                <AlertBody e={e} />
              </li>
            ))}
          </ul>
        </aside>
      )}

      <div aria-live="polite" className="fixed right-4 bottom-4 z-50 w-80 space-y-2">
        {toasts.map((e) => (
          <div key={e.id} className="flex gap-3 rounded-lg border border-orange-500/60 bg-[#1b1a22] p-3 shadow-2xl">
            <ShieldAlert size={20} className="shrink-0 text-orange-400" />
            <div className="min-w-0 flex-1">
              <div className="text-xs font-semibold text-orange-300 uppercase">Phishing bloqueado</div>
              <AlertBody e={e} />
            </div>
            <button className="cursor-pointer self-start text-slate-400" aria-label="Descartar"
              onClick={() => setToasts((t) => t.filter((x) => x.id !== e.id))}><X size={14} /></button>
          </div>
        ))}
      </div>
    </>
  )
}
