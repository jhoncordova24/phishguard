import type { Action, AuditStatus } from './types'

const TZ = 'America/Lima' // la misma hora que usa la API para filtrar por día

const fechaHora = new Intl.DateTimeFormat('es-PE', {
  timeZone: TZ, day: '2-digit', month: '2-digit', year: 'numeric',
  hour: '2-digit', minute: '2-digit', second: '2-digit', hour12: false,
})
export const dateTime = (iso: string | null) => (iso ? fechaHora.format(new Date(iso)) : '—')

export const num = (v: number | null | undefined, digits = 0) =>
  v == null ? '—' : v.toLocaleString('es-PE', { minimumFractionDigits: digits, maximumFractionDigits: digits })

export const pct = (p: number | null) => (p == null ? '—' : `${num(p * 100, 1)} %`)

export const ACTION_LABEL: Record<Action, string> = {
  allowed: 'Permitida', blocked: 'Bloqueada', whitelisted: 'Lista blanca',
}
export const AUDIT_LABEL: Record<AuditStatus, string> = {
  pending: 'Pendiente', verified_ok: 'Verificado OK',
  confirmed_fn: 'Falso negativo', confirmed_fp: 'Falso positivo',
}
// Colores categóricos validados (dataviz) sobre la superficie #111a2b.
export const COLORS = {
  allowed: '#338ced', blocked: '#e76624', whitelisted: '#00a888', incident: '#9887ef',
  muted: '#9c9c9c', grid: '#26334a', threshold: '#dc3c3d',
}
