import React, { useEffect, useRef, useState } from 'react'
import { Navigate, NavLink, Route, Routes, useLocation } from 'react-router-dom'
import { AppCtx, useApp } from './components/ui'
import { LANGS, translate } from './i18n'
import { api, session } from './services/api'
import Login from './pages/Login'
import Dashboard from './pages/ctrl/Dashboard'
import Scenarios from './pages/ctrl/Scenarios'
import Disruptions from './pages/ctrl/Disruptions'
import DisruptionDetail from './pages/ctrl/DisruptionDetail'
import Walkthrough from './pages/ctrl/Walkthrough'
import Audit from './pages/ctrl/Audit'
import System from './pages/admin/System'
import Users from './pages/admin/Users'
import Fleet from './pages/admin/Fleet'
import Records from './pages/admin/Records'
import Trips from './pages/pax/Trips'
import Alerts from './pages/pax/Alerts'
import Assistant from './pages/pax/Assistant'

const NAV = {
  controller: [['/', 'nav_dashboard'], ['/scenarios', 'nav_scenarios'], ['/disruptions', 'nav_disruptions'], ['/walkthrough', 'nav_walkthrough'], ['/audit', 'nav_audit']],
  admin: [['/', 'nav_admin'], ['/users', 'nav_users'], ['/fleet', 'nav_fleet'], ['/records', 'nav_records'], ['/dashboard', 'nav_dashboard'],
          ['/scenarios', 'nav_scenarios'], ['/disruptions', 'nav_disruptions'], ['/audit', 'nav_audit']],
  passenger: [['/', 'nav_trips'], ['/alerts', 'nav_alerts'], ['/assistant', 'nav_assistant']],
}
const ROLE_LABEL = { controller: 'Operations controller', admin: 'Administrator', passenger: 'Passenger' }

function Logo() {
  return <div className="flex items-center gap-2.5">
    <div className="w-8 h-8 rounded-lg bg-blue-600 flex items-center justify-center">
      <svg width="18" height="18" viewBox="0 0 24 24" fill="none"><path d="M3 13.5l18-7-6 14-3-5.5z" fill="white" /></svg></div>
    <div><div className="text-[15px] font-semibold text-slate-900 leading-tight">AIR-RESCUE AI</div><div className="text-[11px] text-slate-500">Disruption recovery</div></div>
  </div>
}

/* Staff: real-time event cards (new disruption, weather alert, plan executed). */
function LiveEvents() {
  const { tick } = useApp()
  const prev = useRef(null)
  const [events, setEvents] = useState([])
  useEffect(() => {
    let alive = true
    const load = () => api.summary().then(s => {
      if (!alive) return
      const p = prev.current
      const push = (tone, title, sub) => setEvents(e => [{ id: Math.random(), tone, title, sub }, ...e].slice(0, 3))
      if (p) {
        s.weather_alerts.filter(a => !p.weather_alerts.includes(a)).forEach(a => push('amber', `Weather alert at ${a}`, 'Live feed reading above threshold. Passengers on affected flights notified.'))
        if (s.active_disruptions > p.active_disruptions) push('red', 'New disruption detected', `${s.disruption_locations.map(d => d.location).join(', ')}`)
        if (s.plans_executed > p.plans_executed) push('green', 'Recovery plan executed', 'Passengers have been asked to confirm their new options.')
        if (s.offers.accepted + s.offers.rescheduled + s.offers.cancelled > p.offers.accepted + p.offers.rescheduled + p.offers.cancelled) push('blue', 'Passenger responded', `${s.offers.pending} offer(s) still pending`)
      }
      prev.current = s
    }).catch(() => {})
    load(); const t = setInterval(load, 3000)
    return () => { alive = false; clearInterval(t) }
  }, [tick])
  useEffect(() => { if (events.length) { const t = setTimeout(() => setEvents(e => e.slice(0, -1)), 6000); return () => clearTimeout(t) } }, [events])
  const BAR = { red: 'bg-red-600', amber: 'bg-amber-500', green: 'bg-green-600', blue: 'bg-blue-600' }
  return <div className="fixed top-16 right-5 z-[70] space-y-2 w-80">{events.map(e => (
    <div key={e.id} className="bg-white rounded-lg shadow-lg ring-1 ring-slate-200 overflow-hidden flex animate-rise">
      <div className={`w-1 ${BAR[e.tone]}`} /><div className="px-3 py-2.5"><div className="text-sm font-semibold text-slate-900">{e.title}</div><div className="text-xs text-slate-600 mt-0.5">{e.sub}</div></div>
    </div>))}</div>
}

function LangPicker({ lang, setLang }) {
  return <select value={lang} onChange={e => setLang(e.target.value)} className="px-2 py-1 text-sm">
    {LANGS.map(([k, n]) => <option key={k} value={k}>{n}</option>)}</select>
}

function Shell({ user, logout, lang, setLang }) {
  const { t } = useApp()
  const loc = useLocation()
  const [health, setHealth] = useState(null)
  useEffect(() => { const f = () => fetch('/api/health').then(r => r.json()).then(setHealth).catch(() => setHealth(null)); f(); const i = setInterval(f, 8000); return () => clearInterval(i) }, [])
  const staff = user.role !== 'passenger'
  return (
    <div className="flex min-h-screen">
      <aside className="w-60 shrink-0 sticky top-0 h-screen flex flex-col bg-white border-r border-slate-200">
        <div className="px-5 h-14 flex items-center border-b border-slate-200"><Logo /></div>
        <div className="px-5 py-4 border-b border-slate-100">
          <div className="text-sm font-medium text-slate-900 truncate">{user.name}</div>
          <div className="text-xs text-slate-500">{ROLE_LABEL[user.role]}</div>
        </div>
        <nav className="flex-1 px-3 py-3 overflow-y-auto">
          {NAV[user.role].map(([to, key]) => (
            <NavLink key={to} to={to} end={to === '/'} className={({ isActive }) => `block px-3 py-2 rounded-md text-[13.5px] mb-0.5 ${isActive ? 'bg-blue-50 text-blue-700 font-medium' : 'text-slate-600 hover:bg-slate-50 hover:text-slate-900'}`}>{t(key)}</NavLink>))}
        </nav>
        <div className="px-5 py-4 border-t border-slate-200 space-y-2">
          <div className="flex items-center justify-between text-xs text-slate-500">{t('language')} <LangPicker lang={lang} setLang={setLang} /></div>
          <button className="btn-ghost w-full justify-center" onClick={logout}>{t('signout')}</button>
        </div>
      </aside>
      <div className="flex-1 min-w-0">
        {staff && <header className="h-14 bg-white border-b border-slate-200 px-6 flex items-center gap-5 text-[13px] text-slate-600">
          <span className="flex items-center gap-2"><span className={`live-dot ${health ? '' : '!bg-red-500'}`} />{health ? 'System online' : 'Backend offline'}</span>
          <span className="text-slate-300">|</span>
          <span className="flex items-center gap-2"><span className={`live-dot ${health?.feed?.ok ? '' : '!bg-amber-500'}`} />Live feed {health?.feed?.ok ? `connected · last update ${health.feed.last_poll}` : 'offline'}</span>
        </header>}
        <main key={loc.pathname} className="p-6 max-w-[1500px] animate-rise">
          <Routes>
            {user.role === 'controller' && <>
              <Route path="/" element={<Dashboard />} /><Route path="/scenarios" element={<Scenarios />} />
              <Route path="/disruptions" element={<Disruptions />} /><Route path="/disruptions/:id" element={<DisruptionDetail />} />
              <Route path="/walkthrough" element={<Walkthrough />} /><Route path="/audit" element={<Audit />} />
            </>}
            {user.role === 'admin' && <>
              <Route path="/" element={<System />} /><Route path="/users" element={<Users />} /><Route path="/fleet" element={<Fleet />} />
              <Route path="/records" element={<Records />} /><Route path="/dashboard" element={<Dashboard />} /><Route path="/scenarios" element={<Scenarios />} />
              <Route path="/disruptions" element={<Disruptions />} /><Route path="/disruptions/:id" element={<DisruptionDetail />} /><Route path="/audit" element={<Audit />} />
            </>}
            {user.role === 'passenger' && <>
              <Route path="/" element={<Trips />} /><Route path="/alerts" element={<Alerts />} /><Route path="/assistant" element={<Assistant />} />
            </>}
            <Route path="*" element={<Navigate to="/" />} />
          </Routes>
        </main>
      </div>
      {staff && <LiveEvents />}
    </div>)
}

export default function App() {
  const [user, setUser] = useState(session.get())
  const [lang, setLangState] = useState(session.get()?.language || localStorage.getItem('ar-lang') || 'EN')
  const [tick, setTick] = useState(0)
  const t = (k, v) => translate(lang, k, v)
  const setLang = l => {
    setLangState(l); localStorage.setItem('ar-lang', l)
    const s = session.get(); if (s) { session.set({ ...s, language: l }); api.setLanguage(l).catch(() => {}) }
  }
  const onLogin = s => { session.set(s); setUser(s); if (s.language) setLangState(s.language) }
  const logout = () => { session.clear(); setUser(null); window.history.pushState({}, '', '/') }
  return (
    <AppCtx.Provider value={{ user, lang, t, tick, bump: () => setTick(x => x + 1) }}>
      {user ? <Shell user={user} logout={logout} lang={lang} setLang={setLang} /> : <Login onLogin={onLogin} lang={lang} setLang={setLang} />}
    </AppCtx.Provider>)
}
