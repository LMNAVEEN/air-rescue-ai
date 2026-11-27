import React, { useEffect, useState } from 'react'
import { useApp } from '../components/ui'
import { LANGS } from '../i18n'
import { api } from '../services/api'

export default function Login({ onLogin, lang, setLang }) {
  const { t } = useApp()
  const [tab, setTab] = useState('passenger')
  const [f, setF] = useState({ username: '', password: '', passenger_id: '', surname: '' })
  const [demo, setDemo] = useState(null)
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)
  useEffect(() => { api.demoAccounts().then(setDemo).catch(() => {}) }, [])
  const submit = async e => {
    e.preventDefault(); setErr(''); setBusy(true)
    try {
      const body = tab === 'passenger' ? { passenger_id: f.passenger_id, surname: f.surname } : { username: f.username, password: f.password }
      onLogin(await api.login(body))
    } catch (x) { setErr(x.message || t('bad_login')) } finally { setBusy(false) }
  }
  return (
    <div className="min-h-screen flex items-center justify-center p-6">
      <div className="w-full max-w-4xl grid md:grid-cols-2 gap-6">
        <div className="flex flex-col justify-center">
          <div className="flex items-center gap-3 mb-4">
            <div className="w-11 h-11 rounded-xl bg-blue-600 flex items-center justify-center"><svg width="24" height="24" viewBox="0 0 24 24" fill="none"><path d="M3 13.5l18-7-6 14-3-5.5z" fill="white" /></svg></div>
            <div><div className="text-2xl font-semibold text-slate-900">AIR-RESCUE AI</div><div className="text-sm text-slate-500">{t('tagline')}</div></div>
          </div>
          <p className="text-slate-600 text-[15px] leading-relaxed">Detects disruptions from a live operations feed, plans validated recoveries with AI, lets a controller approve in one click, and asks every passenger to confirm their new option, in English, Tamil or Hindi.</p>
          <div className="mt-6 flex items-center gap-2 text-sm text-slate-600">{t('language')}:
            {LANGS.map(([k, n]) => <button key={k} onClick={() => setLang(k)} className={`px-2.5 py-1 rounded-md ${lang === k ? 'bg-blue-600 text-white' : 'bg-white ring-1 ring-slate-200'}`}>{n}</button>)}</div>
        </div>
        <div className="card !p-6">
          <div className="grid grid-cols-2 rounded-lg bg-slate-100 p-0.5 text-sm mb-5">
            {[['passenger', t('passenger')], ['staff', t('staff')]].map(([k, l]) => (
              <button key={k} onClick={() => { setTab(k); setErr('') }} className={`py-2 rounded-md font-medium ${tab === k ? 'bg-white shadow-sm text-slate-900' : 'text-slate-500'}`}>{l}</button>))}
          </div>
          <form onSubmit={submit} className="space-y-3">
            {tab === 'passenger' ? <>
              <label className="block text-sm text-slate-700">{t('pid')}<input className="mt-1 w-full px-3 py-2" placeholder="P0001" value={f.passenger_id} onChange={e => setF({ ...f, passenger_id: e.target.value })} /></label>
              <label className="block text-sm text-slate-700">{t('surname')}<input className="mt-1 w-full px-3 py-2" value={f.surname} onChange={e => setF({ ...f, surname: e.target.value })} /></label>
            </> : <>
              <label className="block text-sm text-slate-700">{t('username')}<input className="mt-1 w-full px-3 py-2" value={f.username} onChange={e => setF({ ...f, username: e.target.value })} /></label>
              <label className="block text-sm text-slate-700">{t('password')}<input type="password" className="mt-1 w-full px-3 py-2" value={f.password} onChange={e => setF({ ...f, password: e.target.value })} /></label>
            </>}
            {err && <div className="text-sm text-red-700 bg-red-50 rounded-md px-3 py-2">{err}</div>}
            <button className="btn-primary w-full justify-center !py-2.5" disabled={busy}>{t('signin')}</button>
          </form>
          {demo && <div className="mt-5 pt-4 border-t border-slate-100">
            <div className="text-xs font-semibold text-slate-500 mb-2">{t('demo')} · {t('tap_fill')}</div>
            <div className="flex flex-wrap gap-2">
              {tab === 'staff' ? demo.staff.map(a => (
                <button key={a.username} onClick={() => setF({ ...f, username: a.username, password: a.password })} className="text-xs px-2.5 py-1.5 rounded-md bg-slate-50 ring-1 ring-slate-200 hover:ring-blue-300 text-left">
                  <div className="font-medium text-slate-800">{a.username}</div><div className="text-slate-500">{a.role}</div></button>))
                : demo.passengers.map(p => (
                  <button key={p.id} onClick={() => setF({ ...f, passenger_id: p.id, surname: p.surname })} className="text-xs px-2.5 py-1.5 rounded-md bg-slate-50 ring-1 ring-slate-200 hover:ring-blue-300 text-left">
                    <div className="font-medium text-slate-800">{p.id} · {p.surname}</div><div className="text-slate-500">{p.note}</div></button>))}
            </div>
          </div>}
        </div>
      </div>
    </div>)
}
