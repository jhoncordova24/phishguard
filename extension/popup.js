async function render() {
  const { apiUrl, pcCode, stats = {}, lastError, schedule, remotePaused } =
    await chrome.storage.local.get(['apiUrl', 'pcCode', 'stats', 'lastError', 'schedule', 'remotePaused'])
  for (const key of ['analyzed', 'blocked', 'failed']) {
    document.getElementById(key).textContent = stats[key] ?? 0
  }
  document.getElementById('lastError').textContent = lastError ?? ''
  const health = document.getElementById('health')
  if (!apiUrl || !pcCode) {
    health.textContent = '● Sin configurar: la protección está inactiva'
    health.className = 'warn'
    return
  }
  document.getElementById('config').textContent = `Estación ${pcCode} · ${apiUrl}`
  if (schedule && Date.now() >= schedule.pauseFrom && Date.now() < schedule.pauseUntil) {
    const until = new Date(schedule.pauseUntil).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })
    health.textContent = `● En pausa por la medición programada, hasta las ${until}. No requiere acción.`
    health.className = 'muted'
    return
  }
  if (remotePaused) {
    health.textContent = '● En pausa por orden del administrador (panel PhishGuard). Esta PC no está protegida hasta que la reanude.'
    health.className = 'warn'
    return
  }
  await checkHealth(apiUrl, health)
}

document.getElementById('options').addEventListener('click', () => chrome.runtime.openOptionsPage())
render()
