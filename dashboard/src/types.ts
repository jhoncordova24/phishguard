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

export type MeasurementStatus = 'programada' | 'basal' | 'operacion' | 'terminada' | 'cancelada'
export interface Measurement {
  id: number
  start_at: string
  basal_end: string
  end_at: string
  basal_minutes: number
  operacion_minutes: number
  created_by: string
  created_at: string
  cancelled_at: string | null
  /** Solo estas PC (prueba); null = todas. */
  stations: string[] | null
  status: MeasurementStatus
}
export interface MeasurementStation {
  pc_code: string
  branch: Branch
  hostname: string | null
  /** Versión de la extensión que consultó la programación (la pausa automática requiere 1.3.0). */
  extension_version: string | null
  schedule_received: boolean
  agent_ready: boolean
  agent_seen_at: string | null
  basal_samples: number
  operacion_samples: number
  /** Páginas analizadas durante la basal: si hay, la extensión de esa PC no se pausó. */
  events_in_basal: number
}
/** Promedios por fase y Δ = operación − basal en el horario exacto de la medición. pc_code null = servidor. */
export interface MeasurementResult {
  pc_code: string | null
  basal_samples: number
  operacion_samples: number
  cpu_basal: number | null
  cpu_operacion: number | null
  delta_cpu: number | null
  cpu_ok: boolean | null
  ram_basal: number | null
  ram_operacion: number | null
  delta_ram: number | null
  ram_ok: boolean | null
}
export interface MeasurementProgress {
  run: Measurement
  results: MeasurementResult[]
  /** false en una prueba con algunas PC: las demás siguen consultando y la basal del servidor no es limpia. */
  server_result_valid: boolean
  server: { agent_ready: boolean; agent_seen_at: string | null; basal_samples: number; operacion_samples: number }
  stations: MeasurementStation[]
}

export type DevicePc = 'encendida' | 'sin_senal'
export type DeviceExtension =
  | 'activa' | 'pausada' | 'pausa_pendiente' | 'reanudacion_pendiente' | 'medicion' | 'sin_senal' | 'no_instalada'
export interface Device {
  id: number
  pc_code: string
  assigned_user: string
  area: string
  branch: Branch
  hostname: string | null
  ip_address: string | null
  pc: DevicePc
  /** La PC tiene instalado el agente de medición programada (avisa cada minuto). */
  has_agent: boolean
  agent_seen_at: string | null
  extension: DeviceExtension
  extension_seen_at: string | null
  extension_version: string | null
  remote_paused: boolean
  remote_paused_at: string | null
  remote_paused_by: string | null
}
