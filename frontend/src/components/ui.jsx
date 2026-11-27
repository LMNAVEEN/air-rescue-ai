import React, { createContext, useContext, useEffect, useState, useCallback } from 'react'
import { translate } from '../i18n'

export const AppCtx = createContext({ user: null, lang: 'EN', t: k => k, tick: 0, bump: () => {} })
export const useApp = () => useContext(AppCtx)

export function usePoll(fn, deps = [], ms = 4000) {
  const [data, setData] = useState(null)
  const [error, setError] = useState(null)
  const { tick } = useApp()
  const load = useCallback(() => fn().then(d => { setData(d); setError(null) }).catch(e => setError(e.message)), deps)
  useEffect(() => { load(); if (!ms) return; const t = setInterval(load, ms); return () => clearInterval(t) }, [load, tick])
  return [data, load, error]
}

const COLORS = {
  PROPOSED: 'bg-blue-50 text-blue-700 ring-blue-200', EXECUTED: 'bg-green-600 text-white ring-green-600', APPROVED: 'bg-green-50 text-green-700 ring-green-200',
  REJECTED: 'bg-slate-100 text-slate-600 ring-slate-200', INVALID: 'bg-red-50 text-red-700 ring-red-200', STALE: 'bg-amber-50 text-amber-800 ring-amber-300',
  OVERRIDDEN: 'bg-violet-50 text-violet-700 ring-violet-200', CONFIRMED_DISRUPTION: 'bg-red-50 text-red-700 ring-red-200',
  POTENTIAL_DISRUPTION: 'bg-amber-50 text-amber-800 ring-amber-200', RESOLVED: 'bg-green-50 text-green-700 ring-green-200',
  SCHEDULED: 'bg-slate-100 text-slate-600 ring-slate-200', DELAYED: 'bg-amber-50 text-amber-800 ring-amber-200', CANCELLED: 'bg-red-50 text-red-700 ring-red-200',
  AVAILABLE: 'bg-green-50 text-green-700 ring-green-200', UNAVAILABLE: 'bg-red-50 text-red-700 ring-red-200', CRITICAL: 'bg-red-600 text-white ring-red-600',
  HIGH: 'bg-red-50 text-red-700 ring-red-200', MEDIUM: 'bg-amber-50 text-amber-800 ring-amber-200', LOW: 'bg-slate-100 text-slate-600 ring-slate-200',
  PENDING: 'bg-amber-50 text-amber-800 ring-amber-200', ACCEPTED: 'bg-green-50 text-green-700 ring-green-200', RESCHEDULED: 'bg-blue-50 text-blue-700 ring-blue-200',
  CONFIRMED: 'bg-green-50 text-green-700 ring-green-200', REBOOKED: 'bg-slate-100 text-slate-500 ring-slate-200',
}
const LABEL = { CONFIRMED_DISRUPTION: 'Confirmed', POTENTIAL_DISRUPTION: 'Potential (weather)', RESOLVED: 'Recovered', PROPOSED: 'Awaiting decision', INVALID: 'Rejected by validation', STALE: 'Out of date' }
export const Badge = ({ s, children }) => (
  <span className={`inline-flex items-center px-2 py-0.5 rounded-md text-[11px] font-medium ring-1 ring-inset whitespace-nowrap ${COLORS[s] || 'bg-slate-100 text-slate-600 ring-slate-200'}`}>
    {children || LABEL[s] || String(s).replace(/_/g, ' ').toLowerCase().replace(/^\w/, c => c.toUpperCase())}</span>
)
export const Kpi = ({ label, value, sub, tone = 'text-slate-900' }) => (
  <div className="card !py-4">
    <div className="text-xs font-medium text-slate-500">{label}</div>
    <div className={`text-2xl font-semibold mt-1 tabular-nums ${tone}`}>{value ?? '—'}</div>
    {sub && <div className="text-xs text-slate-500 mt-1">{sub}</div>}
  </div>
)
export const Title = ({ children, right, sub }) => (
  <div className="flex items-end justify-between mb-5 gap-4 flex-wrap">
    <div><h1 className="text-xl font-semibold text-slate-900">{children}</h1>{sub && <p className="text-sm text-slate-500 mt-0.5 max-w-3xl">{sub}</p>}</div>
    <div className="flex gap-2 items-center flex-wrap">{right}</div>
  </div>
)
export const hm = iso => iso ? iso.slice(11, 16) : '—'
export const money = v => v == null ? '—' : Math.round(v).toLocaleString()
export function Bar({ value, max = 100, color = '#2563eb', h = 6 }) {
  return <div className="w-full rounded-full bg-slate-100 overflow-hidden" style={{ height: h }}>
    <div className="h-full rounded-full transition-all duration-700" style={{ width: `${Math.max(0, Math.min(100, value / max * 100))}%`, background: color }} /></div>
}
export const Empty = ({ children, action }) => <div className="card text-center py-10"><div className="text-sm text-slate-500">{children}</div>{action && <div className="mt-3">{action}</div>}</div>

export function Toast({ msg, onClose }) {
  useEffect(() => { if (msg) { const t = setTimeout(onClose, 5000); return () => clearTimeout(t) } }, [msg])
  if (!msg) return null
  return <div className={`fixed bottom-5 right-5 z-[70] max-w-md rounded-lg px-4 py-3 text-sm shadow-lg ring-1 animate-rise bg-white ${msg.err ? 'ring-red-200 text-red-800' : 'ring-slate-200 text-slate-800'}`}>
    <div className="font-medium">{msg.text}</div>
    {msg.details && <pre className="mt-1 text-xs whitespace-pre-wrap text-slate-600 font-mono">{msg.details}</pre>}</div>
}

export function useAction() {
  const [msg, setMsg] = useState(null)
  const { bump } = useApp()
  const run = async (p, ok) => {
    try { const r = await p; if (ok) setMsg({ text: typeof ok === 'function' ? ok(r) : ok }); bump(); return r }
    catch (e) {
      const d = e.data?.details
      setMsg({ err: true, text: e.message, details: d ? (d.reasons || d.failed || d.errors || []).join('\n') : null })
    }
  }
  return [run, <Toast msg={msg} onClose={() => setMsg(null)} />]
}
