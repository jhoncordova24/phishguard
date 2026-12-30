import { AlertTriangle, CheckCircle2, Clock, X, XCircle } from 'lucide-react'
import { useEffect, useLayoutEffect, useRef, type ReactNode } from 'react'

export function PageTitle({ title, subtitle, children }: { title: string; subtitle: string; children?: ReactNode }) {
  return (
    <div className="mb-6 flex flex-wrap items-end justify-between gap-3">
      <div>
        <h1 className="text-2xl font-semibold">{title}</h1>
        <p className="text-sm text-muted">{subtitle}</p>
      </div>
      <div className="flex flex-wrap items-center gap-2">{children}</div>
    </div>
  )
}

export function ErrorBox({ message }: { message?: string }) {
  if (!message) return null
  return (
    <div role="alert" className="mb-4 flex items-center gap-2 rounded-lg border border-bad/40 bg-bad/10 px-3 py-2 text-sm text-bad">
      <AlertTriangle size={16} className="shrink-0" /> {message}
    </div>
  )
}

const Bone = ({ className }: { className: string }) => <div className={`rounded-md bg-subtle ${className}`} />

/** Esqueleto con la forma de lo que se está cargando: tarjetas, gráfico y/o filas de tabla. */
export function Loading({ cards = 0, chart = false, rows = 0, cols = 'sm:grid-cols-4' }: {
  cards?: number; chart?: boolean; rows?: number; cols?: string
}) {
  return (
    <div role="status" className="space-y-4 motion-safe:animate-pulse">
      <span className="sr-only">Cargando…</span>
      {cards > 0 && (
        <div className={`grid gap-3 ${cols}`}>
          {Array.from({ length: cards }, (_, i) => (
            <div key={i} className="card space-y-3"><Bone className="h-3 w-2/3" /><Bone className="h-8 w-1/2" /><Bone className="h-3 w-full" /></div>
          ))}
        </div>
      )}
      {chart && <div className="card space-y-3"><Bone className="h-4 w-48" /><Bone className="h-64 w-full" /></div>}
      {rows > 0 && (
        <div className="card">
          {Array.from({ length: rows }, (_, i) => (
            <div key={i} className="flex gap-6 border-b border-line py-3.5 last:border-b-0">
              <Bone className="h-4 w-24" /><Bone className="h-4 w-40" /><Bone className="h-4 flex-1" /><Bone className="h-4 w-20" />
            </div>
          ))}
        </div>
      )}
    </div>
  )
}

export function Compliance({ ok }: { ok: boolean | null }) {
  const [Icon, label, tone] = ok === null
    ? [Clock, 'Pendiente de muestreo', 'bg-subtle text-muted']
    : ok
      ? [CheckCircle2, 'Cumple', 'bg-good/10 text-good']
      : [XCircle, 'No cumple', 'bg-bad/10 text-bad']
  return (
    <span className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-xs font-medium whitespace-nowrap ${tone}`}>
      <Icon size={12} /> {label}
    </span>
  )
}

export function DateRange({ from, to, onChange }: { from: string; to: string; onChange: (from: string, to: string) => void }) {
  return (
    <>
      <label className="flex items-center gap-2 text-xs text-muted">
        Desde <input type="date" className="input" value={from} max={to || undefined} onChange={(e) => onChange(e.target.value, to)} />
      </label>
      <label className="flex items-center gap-2 text-xs text-muted">
        Hasta <input type="date" className="input" value={to} min={from || undefined} onChange={(e) => onChange(from, e.target.value)} />
      </label>
    </>
  )
}

export function Modal({ title, onClose, children }: { title: string; onClose: () => void; children: ReactNode }) {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === 'Escape' && onClose()
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [onClose])

  // Cierre suave: quien usa el modal lo desmonta de golpe, así que se anima una copia inerte que se quita sola.
  const overlay = useRef<HTMLDivElement>(null)
  useLayoutEffect(() => {
    const node = overlay.current!
    return () => {
      const ghost = node.cloneNode(true) as HTMLDivElement
      const scroll = node.firstElementChild!.scrollTop
      queueMicrotask(() => {
        if (node.isConnected) return // StrictMode repite el efecto sin cerrar el modal
        ghost.classList.add('modal-closing')
        ghost.inert = true
        document.body.append(ghost)
        ghost.firstElementChild!.scrollTop = scroll
        setTimeout(() => ghost.remove(), 160)
      })
    }
  }, [])

  return (
    <div ref={overlay} className="modal-overlay fixed inset-0 z-40 flex items-center justify-center bg-black/70 p-4">
      <div role="dialog" aria-modal="true" aria-label={title} className="card max-h-full w-full max-w-lg overflow-y-auto">
        <div className="mb-4 flex items-center justify-between">
          <h2 className="font-semibold text-ink">{title}</h2>
          <button className="btn !p-1" onClick={onClose} aria-label="Cerrar"><X size={16} /></button>
        </div>
        {children}
      </div>
    </div>
  )
}
