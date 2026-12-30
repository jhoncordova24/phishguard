import { useCallback, useEffect, useState } from 'react'
import { api } from './api'

/** GET con recarga opcional cada `intervalMs`. Conserva los datos previos mientras recarga. */
export function useApi<T>(path: string, intervalMs?: number) {
  const [state, setState] = useState<{ path: string; data?: T; error?: string }>({ path })
  const [tick, setTick] = useState(0)
  const reload = useCallback(() => setTick((t) => t + 1), [])

  useEffect(() => {
    const ctrl = new AbortController()
    let timer: number | undefined
    const load = async () => {
      try {
        const data = await api<T>(path, 'GET', undefined, ctrl.signal)
        setState({ path, data })
      } catch (e) {
        if (ctrl.signal.aborted) return
        setState((s) => ({ path, data: s.path === path ? s.data : undefined, error: (e as Error).message }))
      }
      // Se programa al terminar, así nunca hay dos peticiones simultáneas.
      if (intervalMs && !ctrl.signal.aborted) timer = window.setTimeout(load, intervalMs)
    }
    load()
    return () => { ctrl.abort(); clearTimeout(timer) }
  }, [path, intervalMs, tick])

  return { data: state.data, error: state.error, loading: !state.data && !state.error, stale: !!state.data && state.path !== path, reload }
}
