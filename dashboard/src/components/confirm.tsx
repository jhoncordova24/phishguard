import { useCallback, useEffect, useState } from 'react'
import { Modal } from './ui'

interface Options { title: string; message: string; action: string; danger?: boolean }
type Request = Options & { resolve: (ok: boolean) => void }

let show: ((r: Request) => void) | null = null

/** Sustituye a window.confirm con un modal del panel: `if (!await confirmar({...})) return`. */
export const confirmar = (options: Options) =>
  new Promise<boolean>((resolve) => (show ? show({ ...options, resolve }) : resolve(false)))

export function ConfirmHost() {
  const [request, setRequest] = useState<Request | null>(null)
  useEffect(() => {
    show = setRequest
    return () => { show = null }
  }, [])
  const answer = useCallback((ok: boolean) => {
    request?.resolve(ok)
    setRequest(null)
  }, [request])
  const cancel = useCallback(() => answer(false), [answer])
  if (!request) return null
  return (
    <Modal title={request.title} onClose={cancel}>
      <p className="text-sm whitespace-pre-line text-ink">{request.message}</p>
      <div className="mt-5 flex justify-end gap-2">
        {/* El foco empieza en Cancelar: un Enter de más no ejecuta la acción. */}
        <button type="button" className="btn" onClick={cancel} autoFocus>Cancelar</button>
        <button type="button" className={`btn ${request.danger ? 'btn-danger' : 'btn-primary'}`} onClick={() => answer(true)}>{request.action}</button>
      </div>
    </Modal>
  )
}
