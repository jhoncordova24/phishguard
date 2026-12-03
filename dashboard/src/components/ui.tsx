import { AlertTriangle, CheckCircle2, Clock, Loader2, X, XCircle } from 'lucide-react'
import { useEffect, type ReactNode } from 'react'

export function PageTitle({ title, subtitle, children }: { title: string; subtitle: string; children?: ReactNode }) {
  return (
    <div className="mb-4 flex flex-wrap items-end justify-between gap-3">
      <div>
        <h1 className="text-xl font-semibold text-white">{title}</h1>
        <p className="text-sm text-slate-400">{subtitle}</p>
      </div>
      <div className="flex flex-wrap items-center gap-2">{children}</div>
    </div>
  )
}

export function ErrorBox({ message }: { message?: string }) {
  if (!message) return null
  return (
    <div role="alert" className="mb-4 flex items-center gap-2 rounded-lg border border-red-500/40 bg-red-500/10 px-3 py-2 text-sm text-red-300">
      <AlertTriangle size={16} className="shrink-0" /> {message}
    </div>
  )
}

export const Loading = () => (
  <div className="flex items-center gap-2 py-10 text-sm text-slate-400">
    <Loader2 size={18} className="animate-spin" /> Cargando…
  </div>
)

export function Compliance({ ok }: { ok: boolean | null }) {
  const [Icon, label, tone] = ok === null
    ? [Clock, 'Pendiente de muestreo', 'bg-slate-500/15 text-slate-300']
    : ok
      ? [CheckCircle2, 'Cumple', 'bg-emerald-500/15 text-emerald-300']
      : [XCircle, 'No cumple', 'bg-red-500/15 text-red-300']
  return (
    <span className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-xs font-medium whitespace-nowrap ${tone}`}>
      <Icon size={12} /> {label}
    </span>
  )
}

export function DateRange({ from, to, onChange }: { from: string; to: string; onChange: (from: string, to: string) => void }) {
  return (
    <>
      <label className="flex items-center gap-2 text-xs text-slate-400">
        Desde <input type="date" className="input" value={from} max={to || undefined} onChange={(e) => onChange(e.target.value, to)} />
      </label>
      <label className="flex items-center gap-2 text-xs text-slate-400">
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
  return (
    <div className="fixed inset-0 z-40 flex items-center justify-center bg-black/70 p-4">
      <div role="dialog" aria-modal="true" aria-label={title} className="card max-h-full w-full max-w-lg overflow-y-auto">
        <div className="mb-4 flex items-center justify-between">
          <h2 className="font-semibold text-white">{title}</h2>
          <button className="btn !p-1" onClick={onClose} aria-label="Cerrar"><X size={16} /></button>
        </div>
        {children}
      </div>
    </div>
  )
}
