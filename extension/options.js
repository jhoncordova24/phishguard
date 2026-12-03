const field = (id) => document.getElementById(id)

function say(text, tone) {
  field('message').textContent = text
  field('message').className = tone
}

chrome.storage.local.get(['apiUrl', 'pcCode']).then(({ apiUrl, pcCode }) => {
  field('apiUrl').value = apiUrl ?? ''
  field('pcCode').value = pcCode ?? ''
  if (apiUrl) checkHealth(apiUrl, field('health'))
})

field('form').addEventListener('submit', async (event) => {
  event.preventDefault()
  say('Comprobando…', 'muted')
  const url = new URL(field('apiUrl').value.trim())
  if (!/^https?:$/.test(url.protocol)) return say('La URL debe empezar con http:// o https://', 'warn')
  const apiUrl = url.origin
  const pcCode = field('pcCode').value

  const online = await checkHealth(apiUrl, field('health'))
  if (online) {
    // Un código no registrado haría fallar cada análisis y dejaría la estación sin protección.
    const r = await fetch(`${apiUrl}/telemetry/stations/${encodeURIComponent(pcCode)}`)
    if (!r.ok) return say(`La estación ${pcCode} no está registrada en el servidor. No se guardó.`, 'warn')
  }
  await chrome.storage.local.set({ apiUrl, pcCode, lastError: null })
  await chrome.action.setBadgeText({ text: '' })
  say(online
    ? 'Configuración guardada. La protección está activa.'
    : 'Guardado sin poder verificar: revise la URL y que el servidor esté encendido.', online ? 'ok' : 'warn')
})
