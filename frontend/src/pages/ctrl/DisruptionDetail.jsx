import React, { useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { api } from '../../services/api'
import { Badge, Kpi, Title, hm, money, useAction, usePoll } from '../../components/ui'
import { Comparison, PlanCard, RejectedList } from '../../components/PlanCard'
import Ripple from '../../components/Ripple'

const STEPS = ['Detected', 'Impact assessed', 'Plans ready', 'Approved & executed', 'Passengers answering']

function Stepper({ d }) {
  const w = d.workflow || {}
  const done = [true, w.impact_done, w.plans_total > 0, w.executed > 0, w.offers?.total > 0 && w.offers.pending === 0]
  const cur = done.findIndex(x => !x)
  return <div className="flex items-center gap-1 flex-wrap">{STEPS.map((s, i) => <React.Fragment key={s}>
    <div className="flex items-center gap-2 px-1"><span className={`w-6 h-6 rounded-full text-[11px] font-semibold flex items-center justify-center ${done[i] ? 'bg-green-600 text-white' : i === cur ? 'bg-blue-600 text-white' : 'bg-slate-100 text-slate-500 ring-1 ring-slate-300'}`}>{done[i] ? '✓' : i + 1}</span>
      <span className={`text-[13px] ${i === cur ? 'font-semibold text-slate-900' : done[i] ? 'text-slate-700' : 'text-slate-400'}`}>{s}</span></div>
    {i < STEPS.length - 1 && <div className={`h-px w-6 ${done[i] ? 'bg-green-500' : 'bg-slate-200'}`} />}</React.Fragment>)}</div>
}

function Impact({ id }) {
  const [rep] = usePoll(() => api.impact(id), [id], 0)
  if (!rep) return null
  return (
    <details className="card !p-0">
      <summary className="px-5 py-3 cursor-pointer text-sm font-medium text-slate-700">Impact details: {rep.affected_transports.length} flights · {rep.impacted_passengers} passengers · {rep.crew_violations.length} crew duty issue(s)</summary>
      <div className="px-5 pb-4 grid md:grid-cols-2 gap-5">
        <table className="tbl"><thead><tr><th>Flight</th><th>Route</th><th>Departs</th><th>Why</th><th>Pax</th></tr></thead>
          <tbody>{rep.affected_transports.map(t => <tr key={t.transport_id}><td className="font-medium">{t.transport_id}</td><td>{t.origin}→{t.destination}</td><td>{hm(t.dep_time)}</td>
            <td>{t.reason === 'ASSET_UNAVAILABLE' ? 'Aircraft grounded' : t.reason === 'CANCELLED' ? 'Cancelled' : `Delayed ${t.delay_min} min`}</td><td>{t.passengers}</td></tr>)}</tbody></table>
        <div>
          <div className="text-xs font-semibold text-slate-500 mb-1">Priority passengers (served first)</div>
          <table className="tbl"><tbody>{rep.passenger_list.filter(p => p.priority !== 'NONE').slice(0, 12).map(p => <tr key={p.booking_id}><td>{p.name}</td><td className="text-xs">{p.priority_label}</td><td>{p.transport_id}</td></tr>)}</tbody></table>
          {rep.crew_violations.map(v => <div key={v.crew_id} className="text-xs text-amber-800 mt-2">Crew: {v.role.replace('_', ' ').toLowerCase()} {v.name} on {v.transport_id} would reach {v.projected_duty_h} h (limit {v.max_duty_h} h)</div>)}
        </div>
      </div>
    </details>)
}

function Responses({ id }) {
  const [data] = usePoll(() => api.offers(id), [id], 4000)
  if (!data || !data.stats.total) return null
  const s = data.stats
  const KIND = { MOVE: 'Seat held on new flight', DELAY: 'Same flight, later', NO_SEAT: 'Must choose a flight' }
  return (
    <div className="card !p-0">
      <div className="px-5 py-3 border-b border-slate-100 flex items-center justify-between flex-wrap gap-2">
        <div><div className="card-title">Passenger responses (live)</div><div className="card-sub">Each passenger was notified in their language and asked to accept, choose another flight or cancel for a refund.</div></div>
        <div className="flex gap-2 text-xs">{[['Pending', s.pending, 'PENDING'], ['Accepted', s.accepted, 'ACCEPTED'], ['Rescheduled', s.rescheduled, 'RESCHEDULED'], ['Cancelled', s.cancelled, 'CANCELLED']].map(([l, v, k]) => <Badge key={l} s={k}>{l}: {v}</Badge>)}</div>
      </div>
      <div className="max-h-72 overflow-y-auto">
        <table className="tbl"><thead><tr><th className="!pl-5">Passenger (login ID)</th><th>Offer</th><th>New flight</th><th>Language</th><th>Answer</th></tr></thead>
          <tbody>{data.offers.map(o => <tr key={o.id}><td className="!pl-5"><div className="font-medium">{o.passenger_name}</div><div className="text-xs text-slate-500">{o.original?.passenger_id} · {o.priority !== 'NONE' ? o.priority.toLowerCase().replace('_', ' ') : 'standard'}{o.group_id ? ' · family' : ''}</div></td>
            <td className="text-xs">{KIND[o.kind]}{o.kind === 'DELAY' ? ` (+${o.delay_min} min)` : ''}</td>
            <td className="text-xs">{o.proposed ? `${o.proposed.transport_id} ${hm(o.proposed.dep_time)}${o.proposed.operator !== 'AIR-RESCUE' ? ' (partner)' : ''}` : '—'}</td>
            <td className="text-xs">{o.language}</td><td><Badge s={o.status} /></td></tr>)}</tbody></table>
      </div>
    </div>)
}

export default function DisruptionDetail() {
  const { id } = useParams()
  const [view] = usePoll(() => api.plans(id), [id], 3000)
  const [rip] = usePoll(() => api.ripple(id), [id], 6000)
  const [run, toast] = useAction()
  if (!view) return <div className="text-sm text-slate-500">Loading…</div>
  const d = view.disruption
  const valid = view.plans.filter(p => p.valid && p.status !== 'REJECTED' && p.status !== 'STALE')
  const executed = view.plans.find(p => p.status === 'EXECUTED')
  const sum = d.summary || {}
  return (
    <div className="space-y-5">
      <Title sub={d.description} right={<Link to="/disruptions" className="btn-ghost">All disruptions</Link>}>#{d.id} · {d.title}</Title>
      <div className="card !py-3 flex items-center justify-between flex-wrap gap-3"><Stepper d={d} /><Badge s={d.status} /></div>
      {d.parent_id && <div className="card !bg-amber-50 !border-amber-200 text-sm text-amber-900">This is a <b>cascading issue</b>: it started because of the plan approved for <Link className="underline" to={`/disruptions/${d.parent_id}`}>disruption #{d.parent_id}</Link>. That decision stands; this new issue is planned separately.</div>}
      <div className="grid grid-cols-2 md:grid-cols-5 gap-4">
        <Kpi label="Passengers affected" value={sum.passengers} sub={`${sum.priority || 0} priority · ${sum.connecting || 0} connecting`} />
        <Kpi label="Flights hit" value={sum.flights} />
        <Kpi label="Delay with AI plan" value={sum.delay_min != null ? `${sum.delay_min.toLocaleString()} min` : '—'} sub="total passenger-minutes" />
        <Kpi label="Cost with AI plan" value={money(sum.cost)} />
        <Kpi label="Confidence of detection" value={`${Math.round(d.confidence * 100)}%`} sub={`${d.evidence.length} signals correlated`} />
      </div>
      {d.status === 'POTENTIAL_DISRUPTION' && <div className="card text-sm text-slate-600">Weather alert only. Passengers on affected flights have been notified. Recovery planning starts automatically if an operational or aircraft signal confirms the disruption.</div>}
      {executed && <div className="card !bg-green-50 !border-green-200 text-sm text-green-900">Approved and executed: <b>{executed.label}</b>. Passengers are confirming their options below. If something else breaks now, it is raised as a new cascading issue.</div>}
      {view.note && !executed && <div className="card !bg-amber-50 !border-amber-200 text-sm text-amber-900">{view.note}</div>}
      <Ripple data={rip} />
      {valid.length > 0 && <div>
        <div className="text-sm font-semibold text-slate-700 mb-3">{executed ? 'Chosen plan' : `Recovery plans (${valid.length}) - ranked by score. Approve one to execute it immediately.`}</div>
        <div className="grid md:grid-cols-2 xl:grid-cols-3 gap-5">{(executed ? [executed] : valid).map(p => <PlanCard key={p.id} p={p} run={run} decided={!!executed} />)}</div>
      </div>}
      {view.comparison && <Comparison view={view} />}
      <Responses id={id} />
      {!executed && <RejectedList plans={view.plans} />}
      <Impact id={id} />
      <details className="card !p-0"><summary className="px-5 py-3 cursor-pointer text-sm font-medium text-slate-700">Evidence ({d.evidence.length} signals)</summary>
        <table className="tbl"><tbody>{d.evidence.map((e, i) => <tr key={i}><td className="!pl-5 text-xs font-mono">{hm(e.ts)}</td><td className="text-xs">{e.source.replace('_', ' ')}</td><td>{e.summary}</td></tr>)}</tbody></table></details>
      {toast}
    </div>)
}
