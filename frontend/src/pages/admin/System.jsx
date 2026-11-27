import React, { useState } from 'react'
import { api } from '../../services/api'
import { Kpi, Title, useAction, usePoll } from '../../components/ui'

export default function System() {
  const [s, reload] = usePoll(() => api.adminStatus(), [], 3000)
  const [run, toast] = useAction()
  const [test, setTest] = useState(null)
  const f = s?.feed
  return (
    <div className="space-y-5">
      <Title sub="Connections, live data and demo controls.">System</Title>
      <div className="grid md:grid-cols-3 gap-5">
        <div className="card">
          <div className="card-title">AI model (explanations & passenger assistant)</div>
          <div className="text-2xl font-semibold mt-2">{s?.llm === 'groq' ? 'Groq' : s?.llm === 'gemini' ? 'Gemini' : 'Templates'}</div>
          <div className="text-xs text-slate-500">{s?.llm_model || 'No API key in .env - built-in templates are used'}</div>
          <button className="btn-ghost mt-3" onClick={async () => setTest(await run(api.llmTest()))}>Test connection</button>
          {test && <div className={`mt-2 text-xs rounded px-2 py-1 ${test.source === 'template' ? 'bg-amber-50 text-amber-800' : 'bg-green-50 text-green-800'}`}>{test.source}: {test.reply}</div>}
        </div>
        <div className="card">
          <div className="card-title">Live ops feed (API key)</div>
          <div className="flex items-center gap-2 mt-2"><span className={`live-dot ${f?.ok ? '' : '!bg-red-500'}`} /><span className="text-lg font-semibold">{f?.ok ? 'Connected' : 'Not connected'}</span></div>
          <div className="text-xs text-slate-500">{f?.provider || f?.url} · every {f?.poll_seconds}s · last {f?.last_poll || '—'}</div>
          {f?.error && <div className="text-xs text-red-700 mt-1">{f.error}</div>}
          <div className="text-xs text-slate-600 mt-2">{f?.polls || 0} polls · {(f?.readings || 0).toLocaleString()} readings stored</div>
        </div>
        <div className="card">
          <div className="card-title">Automatic incidents from the feed</div>
          <p className="text-xs text-slate-600 mt-1">Weather alerts are always live. When on, persistent aircraft sensor anomalies and large flight delays from the feed also open disruptions automatically.</p>
          <button className={f?.auto_incidents ? 'btn-green mt-3' : 'btn-ghost mt-3'} onClick={() => run(api.feedToggle(!f?.auto_incidents), r => `Automatic incidents ${r.auto_incidents ? 'on' : 'off'}`).then(reload)}>
            {f?.auto_incidents ? 'On - click to turn off' : 'Off - click to turn on'}</button>
          {f?.anomalies?.length > 0 && <div className="text-xs text-amber-800 mt-2">Sensor anomalies seen: {f.anomalies.join(', ')}</div>}
        </div>
      </div>
      <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
        <Kpi label="Active weather alerts" value={s?.weather_alerts?.length ?? 0} sub={s?.weather_alerts?.join(', ') || 'none'} />
        <Kpi label="Incidents raised by feed" value={f?.incidents_raised ?? 0} />
        <Kpi label="Simulation clock" value={s?.sim_time?.slice(11, 16)} sub="fixed for repeatable demos" />
        <Kpi label="Feed polls" value={f?.polls ?? 0} />
      </div>
      <div className="card flex items-center justify-between flex-wrap gap-3">
        <div><div className="card-title">Reset demo data</div><div className="card-sub">Rebuilds flights, passengers and bookings, and clears every disruption so the five scenarios can be replayed.</div></div>
        <button className="btn-red" onClick={() => { if (confirm('Reset all data?')) run(api.reset(), 'Data reset - all scenarios are available again') }}>Reset data</button>
      </div>
      {toast}
    </div>)
}
