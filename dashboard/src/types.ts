// Espejo de api/schemas.py y de los diccionarios de api/metrics.py y api/routers/dashboard.py.
export const BRANCHES = ['Oficinas LYB', 'Tienda Piura', 'Tienda Grau'] as const
export type Branch = (typeof BRANCHES)[number]
export type Action = 'allowed' | 'blocked' | 'whitelisted'
export type AuditStatus = 'pending' | 'verified_ok' | 'confirmed_fn' | 'confirmed_fp'
export type Role = 'admin_dti' | 'auditor'

export interface TokenOut { access_token: string; token_type: string; role: Role; full_name: string }

export interface EventOut {
  id: number
  pc_code: string
  assigned_user: string
  branch: string
  url: string
  domain: string
  prediction: number
  probability: number | null
  action_taken: Action
  model_version: string
  t_ext_ms: number | null
  t_com_ms: number | null
  t_inf_ms: number | null
  t_act_ms: number | null
  t_total_ms: number | null
  audit_status: AuditStatus
  audit_source: string | null
  created_at: string
}

export interface EventPage { total: number; page: number; page_size: number; items: EventOut[] }

export interface Kpis {
  total_urls: number
  blocked_count: number
  ip_count: number
  tiw_count: number
  tip_pct: number
  confirmed_fp_count: number
  tip_pct_excluding_fp: number
  whitelisted_count: number
  pending_audit_count: number
  avg_t_inf_ms: number | null
  avg_t_total_ms: number | null
}

export interface Summary {
  global: Kpis
  by_branch: Record<Branch, Kpis>
  daily_series: (Kpis & { date: string })[]
  recent_alerts: EventOut[]
}

export interface LatencyStats {
  n: number
  avg_ms: number | null
  p95_ms: number | null
  max_ms: number | null
  threshold_ms: number
  pct_under_threshold: number | null
  avg_ok: boolean | null
  p95_ok: boolean | null
}

export interface ResourceDelta {
  n_basal: number
  n_operacion: number
  avg_basal: number | null
  avg_operacion: number | null
  p95_operacion: number | null
  delta: number | null
  threshold: number
  ok: boolean | null
}

export interface Latencies { t_inf: LatencyStats; t_total: LatencyStats }
export interface Resources { delta_cpu_pct: ResourceDelta; delta_ram_mb: ResourceDelta }
export type StationPerf = Latencies & Resources & { pc_code: string; assigned_user: string; branch: Branch }
export interface Performance { total_stations: number; global_latency: Latencies; stations: StationPerf[]; server: Resources }

export interface StationIn {
  pc_code: string
  assigned_user: string
  branch: Branch
  area: string
  ip_address: string | null
  hostname: string | null
  is_active: boolean
}
export interface Station extends StationIn {
  id: number
  last_seen_at: string | null
  /** Una extensión ya tomó este código; otro equipo no puede usarlo hasta liberarlo. */
  device_linked: boolean
  claimed_at: string | null
  /** El agente de monitoreo de un equipo (identificado por su nombre de Windows) ya usa este código. */
  agent_linked: boolean
}

export interface WhitelistItem { id: number; domain: string; description: string; added_by: string; created_at: string }
