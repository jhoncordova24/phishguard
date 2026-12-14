// Consulta el veredicto de una URL antes de que el navegador la cargue.
const t0 = performance.now()
const TIMEOUT_MS = 450

// declarativeNetRequest no puede codificar la URL al redirigir: llega tal cual tras "?target=",
// con sus propios "&" y "#". Por eso se toma el resto completo y no se usa URLSearchParams.
const marker = '?target='
const at = location.href.indexOf(marker)
const target = at < 0 ? '' : location.href.slice(at + marker.length)

const show = (text) => { document.getElementById('status').textContent = text }

/** Crea la excepción temporal y abre el destino. Sin excepción habría un bucle: no se navega. */
async function open(tabId, failOpen, beforeLeaving) {
  const answer = await chrome.runtime.sendMessage({ type: 'allow', url: target, tabId, failOpen })
  if (!answer?.ok) {
    show(`No se pudo abrir la página (${answer?.error ?? 'sin respuesta de la extensión'}).`)
    return
  }
  beforeLeaving?.()
  location.replace(target) // replace: "Atrás" no vuelve a esta pantalla intermedia
}

async function main() {
  // Una web ajena podría incrustar esta página: solo actúa como documento principal y con http(s).
  if (window.top !== window || !/^https?:\/\//i.test(target)) return show('Dirección no válida.')
  document.getElementById('url').textContent = target

  const { apiUrl, pcCode, deviceId } = await chrome.storage.local.get(['apiUrl', 'pcCode', 'deviceId'])
  const tabId = (await chrome.tabs.getCurrent())?.id ?? -1

  let verdict
  let tCom
  try {
    const start = performance.now()
    const response = await fetch(`${apiUrl}/predict`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ url: target, pc_code: pcCode, device_id: deviceId }),
      signal: AbortSignal.timeout(TIMEOUT_MS),
    })
    // 409: este código ya lo usa otro equipo. Se avisa con "!" y el motivo exacto en el popup.
    if (!response.ok) throw new Error(await apiError(response))
    verdict = await response.json()
    if (!['allowed', 'blocked', 'whitelisted'].includes(verdict.action)) throw new Error('respuesta desconocida')
    tCom = performance.now() - start
  } catch (e) {
    // Fail-open: si no hay veredicto no se interrumpe el trabajo, pero queda registrado.
    const reason = e.name === 'TimeoutError' ? `sin respuesta en ${TIMEOUT_MS} ms` : e.message
    chrome.runtime.sendMessage({ type: 'record', outcome: 'failed', error: reason })
    return open(tabId, true)
  }

  const decided = performance.now()
  // keepalive: el reporte se completa aunque la pestaña ya haya navegado.
  const report = () => {
    const now = performance.now()
    fetch(`${apiUrl}/telemetry/events/${verdict.event_id}/client-timing`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ t_com_ms: tCom, t_act_ms: now - decided, t_total_ms: now - t0 }),
      keepalive: true,
    }).catch(() => {})
  }
  const counted = chrome.runtime.sendMessage({ type: 'record', outcome: verdict.action })

  if (verdict.action !== 'blocked') return open(tabId, false, report)

  const detail = new URLSearchParams({
    url: target,
    probability: verdict.probability ?? '',
    pc: pcCode,
  })
  await counted
  report()
  location.replace(`blocked.html?${detail}`)
}

main().catch((e) => show(`Error de PhishGuard: ${e.message}`))
