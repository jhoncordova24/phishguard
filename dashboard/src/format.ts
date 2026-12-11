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
// Variables CSS (index.css) para que los gráficos sigan el tema claro u oscuro.
export const COLORS = {
  allowed: 'var(--s1)', blocked: 'var(--s2)', whitelisted: 'var(--s3)', incident: 'var(--s4)',
  muted: 'var(--muted)', grid: 'var(--line)', threshold: 'var(--limit)',
}

/** True si algún campo contiene el texto buscado, sin distinguir mayúsculas ni tildes. */
export function matches(query: string, ...fields: (string | null)[]): boolean {
  const plain = (s: string) => s.normalize('NFD').replace(/\p{Diacritic}/gu, '').toLowerCase()
  const q = plain(query.trim())
  return fields.some((f) => plain(f ?? '').includes(q))
}
