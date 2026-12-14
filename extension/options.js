const field = (id) => document.getElementById(id)

function say(text, tone) {
  field('message').textContent = text
  field('message').className = tone
}

/** La dirección del servidor tal como la escribió el usuario, o null si no es válida. */
function serverUrl() {
  try {
    const url = new URL(field('apiUrl').value.trim())
    return /^https?:$/.test(url.protocol) ? url.origin : null
  } catch {
    return null
  }
}

function placeholder(select, text) {
  select.replaceChildren(new Option(text, ''))
  select.disabled = true
  field('hint').textContent = HINT
}

const HINT = 'La lista viene del panel. Las estaciones que ya usa otro equipo aparecen como «en uso».'
let stationsById = new Map()

/**
 * Llena la lista con las estaciones activas del panel, agrupadas por sede.
 * Las que usa otro equipo salen deshabilitadas; la de este equipo, marcada y elegida.
 */
async function loadStations(preferred) {
  const select = field('pcCode')
  const apiUrl = serverUrl()
  if (!apiUrl) return placeholder(select, 'Escriba primero la dirección del servidor…')
  if (!await checkHealth(apiUrl, field('health'))) {
    return placeholder(select, 'No se pudo cargar la lista: revise la dirección del servidor')
  }
  const deviceId = await ensureDeviceId()
  let stations
  try {
    const r = await fetch(`${apiUrl}/telemetry/stations?device_id=${encodeURIComponent(deviceId)}`,
      { signal: AbortSignal.timeout(4000) })
    if (!r.ok) throw new Error(await apiError(r))
    stations = await r.json()
  } catch (e) {
    return placeholder(select, `No se pudo cargar la lista (${e.message})`)
  }

  const groups = new Map()
  for (const s of stations) {
    if (!groups.has(s.branch)) groups.set(s.branch, document.createElement('optgroup'))
    const option = new Option(s.pc_code, s.pc_code)
    if (s.mine) option.textContent += ' (este equipo)'
    else if (s.occupied) {
      option.textContent += ' (en uso)'
      option.disabled = true
    }
    groups.get(s.branch).append(option)
  }
  for (const [branch, group] of groups) group.label = branch
  stationsById = new Map(stations.map((s) => [s.pc_code, s]))

  const free = stations.filter((s) => s.mine || !s.occupied).length
  select.replaceChildren(
    new Option(free ? 'Seleccione la estación…' : 'No hay estaciones libres: pida al administrador que libere una', ''),
    ...groups.values(),
  )
  const mine = stations.find((s) => s.mine)?.pc_code
  // Un equipo vinculado no cambia de código desde aquí: sus datos ya están a ese nombre.
  select.disabled = Boolean(mine)
  field('hint').textContent = mine
    ? `Este equipo está vinculado a ${mine}. Para cambiarle el código, el administrador debe pulsar «Liberar» en el panel.`
    : HINT
  const wanted = mine ?? preferred
  if (wanted && stations.some((s) => s.pc_code === wanted && (s.mine || !s.occupied))) select.value = wanted
}

chrome.storage.local.get(['apiUrl', 'pcCode']).then(({ apiUrl, pcCode }) => {
  field('apiUrl').value = apiUrl ?? ''
  if (apiUrl) loadStations(pcCode)
})
field('apiUrl').addEventListener('change', () => loadStations(field('pcCode').value))

field('form').addEventListener('submit', async (event) => {
  event.preventDefault()
  const apiUrl = serverUrl()
  if (!apiUrl) return say('La URL debe empezar con http:// o https://', 'warn')
  const pcCode = field('pcCode').value
  if (!pcCode) return say('Seleccione la estación de este equipo.', 'warn')
  const chosen = stationsById.get(pcCode)
  // Un código que ya envió datos es de una PC concreta: elegirlo en otra mezclaría sus datos.
  if (chosen?.has_history && !chosen.mine && !confirm(
    `${pcCode} ya tiene datos registrados de una PC.\n\n`
    + `Elíjala SOLO si este equipo ES ${pcCode} (por ejemplo, se reinstaló la extensión). `
    + 'Si no está seguro, pulse Cancelar y revise la etiqueta de la PC.')) {
    return say('No se guardó. Revise el código de este equipo.', 'warn')
  }
  say('Comprobando…', 'muted')

  // El servidor reserva el código para este equipo; si otro ya lo tiene, responde 409.
  try {
    const r = await fetch(`${apiUrl}/telemetry/stations/${encodeURIComponent(pcCode)}/claim`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ device_id: await ensureDeviceId() }),
      signal: AbortSignal.timeout(4000),
    })
    if (!r.ok) {
      say(`${await apiError(r)} No se guardó.`, 'warn')
      return loadStations()
    }
  } catch {
    return say('Sin conexión con el servidor: revise la dirección y que esté encendido. No se guardó.', 'warn')
  }

  await chrome.storage.local.set({ apiUrl, pcCode, lastError: null })
  await chrome.action.setBadgeText({ text: '' })
  say(`Configuración guardada: este equipo es ${pcCode}. La protección está activa.`, 'ok')
  loadStations(pcCode)
})
