async function render() {
  const { apiUrl, pcCode, stats = {}, lastError } =
    await chrome.storage.local.get(['apiUrl', 'pcCode', 'stats', 'lastError'])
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
  await checkHealth(apiUrl, health)
}

document.getElementById('options').addEventListener('click', () => chrome.runtime.openOptionsPage())
render()
