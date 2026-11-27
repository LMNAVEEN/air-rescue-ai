import React, { useRef, useState } from 'react'
import { api } from '../../services/api'
import { useApp } from '../../components/ui'

export default function Assistant() {
  const { t } = useApp()
  const [msgs, setMsgs] = useState([{ who: 'ai', text: t('assistant_intro') }])
  const [q, setQ] = useState('')
  const [busy, setBusy] = useState(false)
  const end = useRef(null)
  const send = async e => {
    e.preventDefault()
    if (!q.trim() || busy) return
    const text = q.trim()
    setMsgs(m => [...m, { who: 'me', text }]); setQ(''); setBusy(true)
    try {
      const r = await api.chat(text)
      setMsgs(m => [...m, { who: 'ai', text: r.reply, src: r.source }])
    } catch (x) { setMsgs(m => [...m, { who: 'ai', text: x.message }]) }
    setBusy(false)
    setTimeout(() => end.current?.scrollIntoView({ behavior: 'smooth' }), 50)
  }
  return (
    <div className="max-w-2xl">
      <h1 className="text-xl font-semibold text-slate-900 mb-5">{t('nav_assistant')}</h1>
      <div className="card !p-0 flex flex-col" style={{ height: '65vh' }}>
        <div className="flex-1 overflow-y-auto p-4 space-y-3">
          {msgs.map((m, i) => <div key={i} className={`flex ${m.who === 'me' ? 'justify-end' : ''}`}>
            <div className={`max-w-[80%] rounded-2xl px-4 py-2.5 text-sm ${m.who === 'me' ? 'bg-blue-600 text-white' : 'bg-slate-100 text-slate-800'}`}>{m.text}
              {m.src && <div className="text-[10px] opacity-60 mt-1">{m.src === 'groq' ? 'Groq AI' : m.src === 'gemini' ? 'Gemini AI' : 'AIR-RESCUE'}</div>}</div></div>)}
          {busy && <div className="text-xs text-slate-400">…</div>}
          <div ref={end} />
        </div>
        <form onSubmit={send} className="border-t border-slate-200 p-3 flex gap-2">
          <input className="flex-1 px-3 py-2 text-sm" placeholder={t('ask')} value={q} onChange={e => setQ(e.target.value)} />
          <button className="btn-primary" disabled={busy}>{t('send')}</button>
        </form>
      </div>
    </div>)
}
