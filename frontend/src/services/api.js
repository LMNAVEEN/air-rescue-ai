const BASE = '/api'
const KEY = 'ar-session'

export const session = {
  get: () => { try { return JSON.parse(localStorage.getItem(KEY)) } catch { return null } },
  set: s => localStorage.setItem(KEY, JSON.stringify(s)),
  clear: () => localStorage.removeItem(KEY),
}

async function req(method, path, body) {
  const s = session.get()
  const r = await fetch(BASE + path, {
    method,
    headers: { 'Content-Type': 'application/json', ...(s?.token ? { Authorization: `Bearer ${s.token}` } : {}) },
    body: body ? JSON.stringify(body) : undefined,
  })
  const data = await r.json().catch(() => ({}))
  if (r.status === 401 && path !== '/auth/login') {
    session.clear()
    window.location.href = '/'
  }
  if (!r.ok) {
    const err = new Error(data.message || `Request failed (${r.status})`)
    err.data = data
    err.status = r.status
    throw err
  }
  return data
}
const get = p => req('GET', p)
const post = (p, b) => req('POST', p, b || {})

export const api = {
  // auth
  login: body => post('/auth/login', body),
  demoAccounts: () => get('/auth/demo-accounts'),
  setLanguage: language => post('/auth/language', { language }),
  // controller
  summary: () => get('/dashboard/summary'),
  transports: () => get('/transports'),
  weather: () => get('/weather'),
  weatherHistory: loc => get(`/weather-history/${loc}`),
  dailyRecords: () => get('/daily-records'),
  scenarios: () => get('/scenarios'),
  startScenario: key => post(`/scenarios/${key}/start`),
  disruptions: () => get('/disruptions'),
  disruption: id => get(`/disruptions/${id}`),
  ripple: id => get(`/disruptions/${id}/ripple`),
  offers: id => get(`/disruptions/${id}/offers`),
  impact: id => get(`/impact/${id}`),
  plans: id => get(`/recovery/${id}/plans`),
  approve: id => post(`/recovery/approve/${id}`),
  reject: (id, reason) => post(`/recovery/reject/${id}`, { reason }),
  override: (id, reason, asset_id) => post(`/recovery/override/${id}`, { reason, asset_id }),
  simulateAsset: asset_id => post('/assets/simulate', { asset_id }),
  audit: () => get('/audit'),
  notifications: () => get('/notifications'),
  // admin
  adminStatus: () => get('/admin/status'),
  llmTest: () => post('/admin/llm-test'),
  feedToggle: auto_incidents => post('/admin/feed', { auto_incidents }),
  users: () => get('/admin/users'),
  createUser: body => post('/admin/users', body),
  passengers: q => get(`/admin/passengers?q=${encodeURIComponent(q || '')}`),
  fleet: () => get('/admin/fleet'),
  clearAircraft: id => post(`/admin/fleet/${id}/clear`),
  reset: () => post('/demo/reset'),
  // passenger
  myTrips: () => get('/me/trips'),
  alternatives: (pid, bid, seats) => get(`/passengers/${pid}/alternatives?booking_id=${bid}&seats=${seats || 0}`),
  acceptOffer: id => post(`/offers/${id}/accept`, { confirm: true }),
  rescheduleOffer: (id, target) => post(`/offers/${id}/reschedule`, { target_transport_id: target, confirm: true }),
  cancelOffer: id => post(`/offers/${id}/cancel`, { confirm: true }),
  myNotifications: pid => get(`/notifications/${pid}`),
  chat: message => post('/assistant/chat', { message }),
}
