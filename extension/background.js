// Service worker: mantiene la regla de interceptación, las excepciones temporales y los contadores.
importScripts('common.js') // ensureDeviceId

const REDIRECT_RULE = 1
const EXCLUDE_RULE = 2
const INTRANET_RULE = 3
const MAX_ALLOW_RULES = 200
const ALLOW_TTL_MS = 5 * 60 * 1000
const FAIL_OPEN_TTL_MS = 60 * 1000

// Todas las escrituras pasan por una cola: dos pestañas a la vez no chocan en ids ni contadores.
let queue = Promise.resolve()
const serial = (task) => {
  const result = queue.then(task)
  queue = result.catch(() => {})
  return result
}

// IPv4 privadas (10/8, 172.16/12, 192.168/16): intranet, no navegación web externa.
// Exige los cuatro octetos y el fin del host, así "10.0.0.1.evil.com" sí se intercepta.
const PRIVATE_IP_REGEX = '^https?://(10\.[0-9]+|172\.(1[6-9]|2[0-9]|3[01])|192\.168)'
  + '\.[0-9]+\.[0-9]+(:[0-9]+)?([/?#]|$)'

const escapeRegex = (s) => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')

// --- Medición programada y pausa desde el panel -------------------------------
// Durante la fase basal PhishGuard se pausa solo: quita su regla de interceptación y no vuelve a
// despertarse hasta que termina la basal. Así la línea base se mide sin la extensión funcionando,
// igual que con el interruptor apagado, sin que nadie tenga que tocar cada PC.
// La misma consulta informa al panel (página Equipos) que la extensión sigue viva y en qué estado,
// y trae la pausa que el administrador puede ordenar para esta PC.
const SCHEDULE_ALARM = 'programacion'
const CHECK_MS = 2 * 60 * 1000        // cada cuánto consulta al servidor (una petición pequeña)
const PAUSE_LEAD_MS = 2 * 60 * 1000   // se pausa 2 min antes: al iniciar la basal ya está dormida

const isPaused = (schedule, now = Date.now()) =>
  Boolean(schedule) && now >= schedule.pauseFrom && now < schedule.pauseUntil

async function fetchSchedule(again = true) {
  const { apiUrl, deviceId, remotePaused = false } =
    await chrome.storage.local.get(['apiUrl', 'deviceId', 'remotePaused'])
  if (!apiUrl) return
  try {
    const params = new URLSearchParams({
      version: chrome.runtime.getManifest().version, state: remotePaused ? 'pausada' : 'activa',
    })
    if (deviceId) params.set('device_id', deviceId)
    const r = await fetch(`${apiUrl}/telemetry/schedule?${params}`, { signal: AbortSignal.timeout(5000) })
    if (!r.ok) return
    const { server_time: serverTime, run, paused = false } = await r.json()
    // Las horas vienen del reloj del servidor; se corrigen con la diferencia del reloj de esta PC.
    const offset = Date.parse(serverTime) - Date.now()
    const schedule = run ? {
      id: run.id,
      pauseFrom: Date.parse(run.start_at) - offset - PAUSE_LEAD_MS,
      pauseUntil: Date.parse(run.basal_end) - offset,
    } : null
    await chrome.storage.local.set({ schedule, remotePaused: paused })
    // Si el administrador cambió la pausa, se confirma enseguida el nuevo estado al panel.
    if (paused !== remotePaused && again) {
      await applyPause(paused)
      await fetchSchedule(false)
    }
  } catch {
    // Sin red se conserva la última programación conocida.
  }
}

/** Aplica o quita la pausa y programa el próximo despertar, que nunca cae dentro de la pausa. */
async function planSchedule() {
  const { schedule } = await chrome.storage.local.get('schedule')
  const now = Date.now()
  await syncInterception()
  let when = now + CHECK_MS
  if (schedule && now < schedule.pauseFrom) when = Math.min(when, schedule.pauseFrom)
  else if (isPaused(schedule, now)) when = schedule.pauseUntil
  await chrome.alarms.create(SCHEDULE_ALARM, { when })
}

async function checkSchedule() {
  const { schedule } = await chrome.storage.local.get('schedule')
  if (!isPaused(schedule)) await fetchSchedule()  // en pausa no se usa la red
  await planSchedule()
}

async function applyPause(remotePaused) {
  await chrome.storage.local.set({ remotePaused })
  await syncInterception()
}

async function syncInterception() {
  const { apiUrl, pcCode, schedule, remotePaused } =
    await chrome.storage.local.get(['apiUrl', 'pcCode', 'schedule', 'remotePaused'])
  const paused = isPaused(schedule) || Boolean(remotePaused)
  await showPause(paused)
  const addRules = []
  // Sin configuración, o en pausa (medición o panel), no se intercepta nada.
  if (apiUrl && pcCode && !paused) {
    const hosts = ['localhost', '127.0.0.1', '[::1]', new URL(apiUrl).hostname].map(escapeRegex)
    addRules.push({
      id: REDIRECT_RULE,
      priority: 1,
      action: {
        type: 'redirect',
        redirect: { regexSubstitution: chrome.runtime.getURL('intercept.html') + '?target=\\0' },
      },
      // Solo GET: redirigir un envío de formulario (POST) perdería sus datos.
      condition: { regexFilter: '^https?://.+', resourceTypes: ['main_frame'], requestMethods: ['get'] },
    }, {
      id: EXCLUDE_RULE,
      priority: 2,
      action: { type: 'allow' },
      condition: {
        regexFilter: `^https?://(${[...new Set(hosts)].join('|')})(:[0-9]+)?([/?#]|$)`,
        resourceTypes: ['main_frame'],
      },
    }, {
      id: INTRANET_RULE,
      priority: 2,
      action: { type: 'allow' },
      condition: { regexFilter: PRIVATE_IP_REGEX, resourceTypes: ['main_frame'] },
    })
  }
  await chrome.declarativeNetRequest.updateDynamicRules({
    removeRuleIds: [REDIRECT_RULE, EXCLUDE_RULE, INTRANET_RULE], addRules,
  })
}

/** Excepción temporal para una URL exacta en una pestaña. Purga las vencidas y las más antiguas. */
async function allowUrl({ url, tabId, failOpen }) {
  const { allowRules = {}, nextRuleId = 1 } = await chrome.storage.session.get(['allowRules', 'nextRuleId'])
  const now = Date.now()
  const live = (await chrome.declarativeNetRequest.getSessionRules())
    .map((r) => r.id)
    .sort((a, b) => a - b)
  const expired = live.filter((id) => !(allowRules[id]?.expires > now))
  const kept = live.filter((id) => !expired.includes(id))
  const removeRuleIds = [...expired, ...kept.slice(0, Math.max(0, kept.length - MAX_ALLOW_RULES + 1))]

  // La URL completa, CON fragmento: Chromium lo incluye al comparar la regla.
  // Cortacircuitos: si esta URL vuelve a interceptarse con su excepción recién creada, la regla no
  // está coincidiendo; se autoriza el host en esta pestaña para no entrar en un bucle.
  const looping = kept.some((id) => allowRules[id].tabId === tabId && allowRules[id].url === url
    && now - allowRules[id].created < 5000)
  const condition = { resourceTypes: ['main_frame'] }
  if (looping) condition.requestDomains = [new URL(url).hostname]
  else Object.assign(condition, { urlFilter: `|${url}|`, isUrlFilterCaseSensitive: true })
  if (tabId >= 0) condition.tabIds = [tabId]
  await chrome.declarativeNetRequest.updateSessionRules({
    removeRuleIds,
    addRules: [{ id: nextRuleId, priority: 100, action: { type: 'allow' }, condition }],
  })

  for (const id of removeRuleIds) delete allowRules[id]
  allowRules[nextRuleId] = { tabId, url, created: now, expires: now + (failOpen ? FAIL_OPEN_TTL_MS : ALLOW_TTL_MS) }
  await chrome.storage.session.set({ allowRules, nextRuleId: nextRuleId + 1 })
}

async function forgetTab(tabId) {
  const { allowRules = {} } = await chrome.storage.session.get('allowRules')
  const removeRuleIds = Object.keys(allowRules).filter((id) => allowRules[id].tabId === tabId).map(Number)
  if (!removeRuleIds.length) return
  await chrome.declarativeNetRequest.updateSessionRules({ removeRuleIds })
  for (const id of removeRuleIds) delete allowRules[id]
  await chrome.storage.session.set({ allowRules })
}

/** "II" en gris mientras dura la pausa (por medición o desde el panel). */
async function showPause(paused) {
  if (paused) {
    await chrome.action.setBadgeBackgroundColor({ color: '#6b7280' })
    await chrome.action.setBadgeText({ text: 'II' })
  } else if (await chrome.action.getBadgeText({}) === 'II') {
    await chrome.action.setBadgeText({ text: '' })
  }
}

/** Contadores locales. Un fallo se muestra con "!" para que la desprotección no pase inadvertida. */
async function record({ outcome, error }) {
  const { stats = { analyzed: 0, blocked: 0, failed: 0 } } = await chrome.storage.local.get('stats')
  if (outcome === 'failed') stats.failed++
  else {
    stats.analyzed++
    if (outcome === 'blocked') stats.blocked++
  }
  await chrome.storage.local.set({ stats, lastError: error ? `${new Date().toLocaleString()}: ${error}` : null })
  await chrome.action.setBadgeBackgroundColor({ color: '#d97706' })
  await chrome.action.setBadgeText({ text: error ? '!' : '' })
}

chrome.runtime.onInstalled.addListener(async ({ reason }) => {
  // También al actualizar desde 1.0: el equipo queda identificado y su código se vincula solo.
  await serial(ensureDeviceId)
  await serial(checkSchedule)
  if (reason === 'install') chrome.runtime.openOptionsPage()
})
chrome.runtime.onStartup.addListener(() => serial(checkSchedule))
chrome.storage.onChanged.addListener((changes, area) => {
  if (area === 'local' && (changes.apiUrl || changes.pcCode)) serial(checkSchedule)
})
chrome.alarms.onAlarm.addListener(({ name }) => {
  if (name === SCHEDULE_ALARM) serial(checkSchedule)
})
// Chrome puede perder las alarmas (reinicio, extensión reactivada): se recrea sin usar la red,
// fuera de la cola, para no demorar el análisis de la página que despertó a la extensión.
chrome.alarms.get(SCHEDULE_ALARM).then(async (alarm) => {
  if (alarm) return
  const { schedule } = await chrome.storage.local.get('schedule')
  chrome.alarms.create(SCHEDULE_ALARM, { when: isPaused(schedule) ? schedule.pauseUntil : Date.now() + 60_000 })
})
chrome.tabs.onRemoved.addListener((tabId) => serial(() => forgetTab(tabId)))

chrome.runtime.onMessage.addListener((message, sender, reply) => {
  if (sender.id !== chrome.runtime.id) return
  const task = { allow: allowUrl, record }[message.type]
  if (!task) return
  serial(() => task(message)).then(
    () => reply({ ok: true }),
    (e) => reply({ ok: false, error: e.message }),
  )
  return true // respuesta asíncrona
})
