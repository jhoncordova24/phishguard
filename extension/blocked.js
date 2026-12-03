const params = new URLSearchParams(location.search)
const url = params.get('url') ?? ''
const probability = parseFloat(params.get('probability'))

// textContent y nunca un enlace: la URL es maliciosa.
const set = (id, text) => { document.getElementById(id).textContent = text }
set('url', url)
set('domain', URL.canParse(url) ? new URL(url).hostname : '—')
set('probability', Number.isFinite(probability) ? `${(probability * 100).toFixed(1)} %` : '—')
set('pc', params.get('pc') || '—')

document.getElementById('back').addEventListener('click', () => {
  if (history.length > 1) history.back()
  else chrome.tabs.update({ url: 'chrome://newtab/' }) // el enlace se abrió en una pestaña nueva
})
