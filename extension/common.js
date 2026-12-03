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
    element.textContent = '● Sin conexión con el microservicio'
    element.className = 'warn'
    return false
  }
}
