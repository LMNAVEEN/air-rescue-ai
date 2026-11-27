import React, { useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../../services/api'
import { Title, useAction } from '../../components/ui'

/* A manual, step-by-step guide through the main story. Nothing runs by itself: you press each button. */
export default function Walkthrough() {
  const [i, setI] = useState(0)
  const [ctx, setCtx] = useState({})
  const [out, setOut] = useState({})
  const [run, toast] = useAction()

  const findStorm = async () => {
    const s = (await api.scenarios()).find(x => x.key === 'maa-storm')
    return s?.disruption_id
  }
  const steps = [
    { title: 'What you will see', body: 'A storm at Chennai combines with an engine fault on aircraft AC101. You will watch the agents detect it, assess it and propose recovery plans; you approve one; passengers confirm their new options; then a cascading failure shows how a new issue is handled.' },
    { title: 'Start the Chennai storm scenario', body: 'Three signals arrive: heavy rain (weather feed), FL101 delayed 45 minutes (flight feed) and engine vibration on AC101 for three readings in a row (aircraft sensor). The detection agent correlates them into one confirmed disruption.',
      action: 'Start scenario', act: async () => {
        let id = await findStorm()
        if (!id) { const d = await run(api.startScenario('maa-storm')); id = d?.id }
        if (!id) return
        const d = await api.disruption(id)
        setCtx(c => ({ ...c, id }))
        return `Disruption #${d.id} created: ${d.title}. ${d.evidence.length} signals correlated, confidence ${Math.round(d.confidence * 100)}%. AC101 is grounded and a maintenance work order was opened automatically.`
      } },
    { title: 'Read the impact', body: 'The impact agent finds every flight AC101 was due to fly today, every passenger on them, priority passengers (disability, medical, seniors, VIP), families travelling together, connections at risk and crew duty limits.',
      action: 'Show impact', act: async () => {
        const id = ctx.id || await findStorm(); if (!id) return 'Start the scenario first.'
        const r = await api.impact(id)
        return `${r.affected_transports.length} flights hit, ${r.impacted_passengers} passengers, ${r.priority_passengers} priority passengers, ${r.connecting_passengers} with connections, ${r.crew_violations.length} crew duty warning(s).`
      } },
    { title: 'Compare the recovery plans', body: 'The recovery agent built every option it could, rejected unsafe ones (wrong aircraft type, too few seats, maintenance due), scored the rest and stress-tested each against 60 random follow-on failures.',
      action: 'Show plans', act: async () => {
        const id = ctx.id || await findStorm(); if (!id) return 'Start the scenario first.'
        const v = await api.plans(id)
        const valid = v.plans.filter(p => p.valid && p.status === 'PROPOSED')
        setCtx(c => ({ ...c, id, rec: valid.find(p => p.recommended) }))
        return valid.map(p => `${p.recommended ? '★ ' : ''}${p.label}: score ${p.score}, resilience ${p.score_breakdown.resilience?.resilience}%`).join('\n') +
          `\n${v.plans.filter(p => !p.valid).length} option(s) were rejected by safety checks.` || 'Plans already decided.'
      } },
    { title: 'Approve the recommended plan', body: 'Approval executes the plan at once: the replacement aircraft is assigned, standby crew is swapped in if needed, seats are held, and every affected passenger is notified in English, Tamil or Hindi.',
      action: 'Approve & execute', act: async () => {
        const id = ctx.id || await findStorm(); if (!id) return 'Start the scenario first.'
        const v = await api.plans(id)
        const done = v.plans.find(p => p.status === 'EXECUTED')
        if (done) return `Already approved: ${done.label}.`
        const rec = v.plans.find(p => p.recommended && p.status === 'PROPOSED')
        const r = await run(api.approve(rec.id))
        return r ? `Executed "${rec.label}". ${r.offers_created} passengers were asked to confirm; ${r.notifications_sent} messages sent.` : undefined
      } },
    { title: 'A passenger answers', body: 'Passengers sign in with their passenger ID and surname. They see the seat held for them and choose: accept, pick another flight, or cancel for a full refund. Families answer once for the whole party.',
      action: 'Show a passenger login', act: async () => {
        const id = ctx.id || await findStorm(); if (!id) return 'Start the scenario first.'
        const o = (await api.offers(id)).offers.find(x => x.status === 'PENDING')
        if (!o) return 'No pending offers yet - approve a plan first.'
        return `Sign out, then sign in as a passenger with ID ${o.original.passenger_id} and surname ${o.passenger_name.split(' ').slice(-1)[0]} (${o.passenger_name}, language ${o.language}).`
      } },
    { title: 'A cascading failure', body: 'Now the replacement aircraft itself develops a fault. The approved decision is not re-opened; the agents raise a new, linked disruption and plan it, excluding the failed aircraft.',
      action: 'Fail the replacement aircraft', act: async () => {
        const id = ctx.id || await findStorm(); if (!id) return 'Start the scenario first.'
        const v = await api.plans(id)
        const ex = v.plans.find(p => p.status === 'EXECUTED')
        const spare = ex?.actions_summary?.asset_swaps?.[0]?.to_asset
        if (!spare) return 'The approved plan did not use a replacement aircraft, so there is nothing to fail. Try approving the aircraft reassignment plan next time.'
        const r = await run(api.simulateAsset(spare))
        const nd = r?.disruptions?.find(d => d.parent_id === id)
        if (nd) setCtx(c => ({ ...c, cascade: nd.id }))
        return nd ? `${spare} failed. New cascading disruption #${nd.id} was raised and planned automatically.` : `${spare} reading sent.`
      } },
    { title: 'Done', body: 'Every step is in the audit log. The dashboard keeps updating from the live feed: weather alerts and aircraft anomalies appear on their own.' },
  ]
  const st = steps[i]
  const doIt = async () => { const r = await st.act(); if (r) setOut(o => ({ ...o, [i]: r })) }
  return (
    <div className="max-w-3xl">
      <Title sub="A guided tour you control. Press each button when you are ready; nothing happens automatically.">Walkthrough</Title>
      <div className="flex gap-1 mb-4">{steps.map((_, k) => <div key={k} className={`h-1.5 flex-1 rounded ${k <= i ? 'bg-blue-600' : 'bg-slate-200'}`} />)}</div>
      <div className="card !p-6">
        <div className="text-xs font-semibold text-blue-700">Step {i + 1} of {steps.length}</div>
        <div className="text-lg font-semibold text-slate-900 mt-1">{st.title}</div>
        <p className="text-sm text-slate-600 mt-2 leading-relaxed">{st.body}</p>
        {st.action && <button className="btn-primary mt-4" onClick={doIt}>{st.action}</button>}
        {out[i] && <pre className="mt-4 text-sm bg-slate-50 rounded-lg p-3 whitespace-pre-wrap font-sans text-slate-800">{out[i]}</pre>}
        {(ctx.id && i >= 1) && <div className="mt-3 text-sm"><Link className="text-blue-700 hover:underline" to={`/disruptions/${ctx.id}`}>Open disruption #{ctx.id} →</Link>
          {ctx.cascade && <Link className="text-blue-700 hover:underline ml-4" to={`/disruptions/${ctx.cascade}`}>Open cascading issue #{ctx.cascade} →</Link>}</div>}
        <div className="flex justify-between mt-6">
          <button className="btn-ghost" disabled={i === 0} onClick={() => setI(i - 1)}>Back</button>
          <button className="btn-primary" disabled={i === steps.length - 1} onClick={() => setI(i + 1)}>Next step</button>
        </div>
      </div>
      {toast}
    </div>)
}
