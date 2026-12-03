import type { TokenOut } from './types'

const BASE = (import.meta.env.VITE_API_URL || 'http://localhost:8000').replace(/\/$/, '')
const KEY = 'phishguard.session'

export type Session = Omit<TokenOut, 'token_type'>

// sessionStorage: el token se descarta al cerrar la pestaña (equipos compartidos).
export const session = {
  get(): Session | null {
    try { return JSON.parse(sessionStorage.getItem(KEY) ?? 'null') } catch { return null }
  },
  set(s: Session) { sessionStorage.setItem(KEY, JSON.stringify(s)) },
  clear() { sessionStorage.removeItem(KEY) },
}

let onUnauthorized = () => {}
export const setUnauthorizedHandler = (fn: () => void) => { onUnauthorized = fn }

export class ApiError extends Error {
  constructor(public status: number, message: string) { super(message) }
}

type Params = Record<string, string | number | undefined>

export function query(params: Params): string {
  const q = new URLSearchParams()
  for (const [k, v] of Object.entries(params)) if (v !== undefined && v !== '') q.set(k, String(v))
  const s = q.toString()
  return s ? `?${s}` : ''
}

async function send(path: string, init: RequestInit = {}): Promise<Response> {
  const token = session.get()?.access_token
  const headers: Record<string, string> = {}
  if (token) headers.Authorization = `Bearer ${token}`
  if (init.body) headers['Content-Type'] = 'application/json'
  let res: Response
  try {
    res = await fetch(BASE + path, { ...init, headers })
  } catch (e) {
    if ((e as Error).name === 'AbortError') throw e
    throw new ApiError(0, `No se pudo conectar con la API (${BASE})`)
  }
  if (!res.ok) {
    if (res.status === 401 && token) onUnauthorized()
    const body = await res.json().catch(() => null)
    const detail = body?.detail
    // FastAPI devuelve texto (HTTPException) o una lista (errores de validación 422).
    const msg = Array.isArray(detail)
      ? detail.map((d: { msg: string }) => d.msg.replace(/^Value error, /, '')).join('; ')
      : (detail ?? `Error ${res.status}`)
    throw new ApiError(res.status, msg)
  }
  return res
}

export async function api<T>(path: string, method = 'GET', body?: unknown, signal?: AbortSignal): Promise<T> {
  const res = await send(path, { method, signal, body: body === undefined ? undefined : JSON.stringify(body) })
  return (res.status === 204 ? undefined : await res.json()) as T
}

export async function download(path: string, filename: string): Promise<void> {
  const url = URL.createObjectURL(await (await send(path)).blob())
  const a = document.createElement('a')
  a.href = url
  a.download = filename
  a.click()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}
