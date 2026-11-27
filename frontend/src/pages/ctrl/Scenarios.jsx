import React, { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { api } from '../../services/api'
import { Badge, Title, useAction, usePoll } from '../../components/ui'

export default function Scenarios() {
  const [list, reload] = usePoll(() => api.scenarios(), [], 5000)
  const [run, toast] = useAction()
  const [busy, setBusy] = useState(null)
  const nav = useNavigate()
  const startIt = async s => {
    setBusy(s.key)
    const r = await run(api.startScenario(s.key))
    setBusy(null)
    if (r) nav(`/disruptions/${r.id}`)
    else reload()
  }
  return (
    <div>
      <Title sub="Pick a disruption to inject into the live network. The agents detect it, assess the impact and prepare at least three validated recovery plans for you to choose from. Scenarios can run at the same time.">Scenarios</Title>
      <div className="grid md:grid-cols-2 xl:grid-cols-3 gap-5">
        {(list || []).map((s, i) => (
          <div key={s.key} className="card flex flex-col">
            <div className="flex items-start justify-between gap-2">
              <div className="text-xs font-semibold text-blue-700">Scenario {i + 1}</div>
              {s.state === 'active' ? <Badge s="CONFIRMED_DISRUPTION">Running</Badge> : s.state === 'done' ? <Badge s="RESOLVED">Recovered</Badge> : <Badge s="SCHEDULED">Ready</Badge>}
            </div>
            <div className="text-base font-semibold text-slate-900 mt-1">{s.title}</div>
            <p className="text-sm text-slate-600 mt-1.5 flex-1">{s.description}</p>
            <div className="mt-4">
              {s.state === 'available'
                ? <button className="btn-primary" disabled={!!busy} onClick={() => startIt(s)}>{busy === s.key ? 'Agents working…' : 'Start scenario'}</button>
                : <button className="btn-ghost" onClick={() => nav(`/disruptions/${s.disruption_id}`)}>{s.state === 'active' ? 'Open and decide' : 'View result'}</button>}
            </div>
          </div>))}
      </div>
      <p className="text-xs text-slate-500 mt-5">To replay a finished scenario, an administrator can reset the data from the System page.</p>
      {toast}
    </div>)
}
