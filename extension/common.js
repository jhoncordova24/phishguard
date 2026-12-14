// Compartido por popup y opciones.
async function checkHealth(apiUrl, element) {
  try {
    const r = await fetch(`${apiUrl}/health`, { signal: AbortSignal.timeout(2000) })
    const data = await r.json()
    if (!r.ok || data.status !== 'ok') throw new Error()
    element.textContent = `● Conectado (${data.model_version})`
    element.className = 'ok'
    return true
  } catch {
    element.textContent = '● Sin conexión con el servidor'
    element.className = 'warn'
    return false
  }
}

// Identificador aleatorio de este navegador. El servidor lo usa como candado: un código, un equipo.
// No contiene datos del equipo ni del usuario; se pierde solo si se desinstala la extensión.
async function ensureDeviceId() {
  const { deviceId } = await chrome.storage.local.get('deviceId')
  if (deviceId) return deviceId
  const nuevo = crypto.randomUUID()
  await chrome.storage.local.set({ deviceId: nuevo })
  return nuevo
}

// El texto de error que manda la API ("detail"), o uno genérico con el código HTTP.
async function apiError(response) {
  try {
    const { detail } = await response.json()
    if (typeof detail === 'string') return detail
  } catch {}
  return `la API respondió ${response.status}`
}
