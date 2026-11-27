import React, { useState } from 'react'
import { api } from '../services/api'
import { Badge, Bar, money } from './ui'

const FACTORS = [['passenger_impact', 'Passenger impact', '35%'], ['delay_reduction', 'Delay reduction', '25%'], ['cost_efficiency', 'Cost efficiency', '20%'], ['operational_feasibility', 'Operational feasibility', '20%']]
const AI_C = '#2563eb', BASE_C = '#c2611f'   // validated light-mode data palette

export function Comparison({ view }) {
  const c = view.comparison
  if (!c) return null
  const rows = [['stranded', 'Passengers left without a seat'], ['total_delay_min', 'Total delay (passenger-minutes)'], ['missed_connections', 'Missed connections'],
    ['families_split', 'Families split up'], ['cost', 'Recovery cost']]
  return (
    <div className="card">
      <div className="flex items-start justify-between flex-wrap gap-3">
        <div><div className="card-title">AI plan vs. naive rebooking</div>
          <div className="card-sub mt-0.5">Same disruption, same seats. The naive method rebooks people onto the first free seat and ignores priority, families and connections.</div></div>
        <div className="flex gap-4 text-xs text-slate-600">
          <span className="flex items-center gap-1.5"><i className="w-3 h-2.5 rounded-sm inline-block" style={{ background: BASE_C }} />Naive</span>
          <span className="flex items-center gap-1.5"><i className="w-3 h-2.5 rounded-sm inline-block" style={{ background: AI_C }} />AI plan #{c.ai_plan_id}</span></div>
      </div>
      <div className="mt-2 divide-y divide-slate-100">{rows.map(([k, label]) => {
        const b = c[k].baseline || 0, a = c[k].ai || 0, max = Math.max(1, a, b), pct = b ? Math.round((b - a) / b * 100) : 0
        return <div key={k} className="grid grid-cols-[210px_1fr_90px] items-center gap-4 py-2">
          <div className="text-sm text-slate-700">{label}</div>
          <div className="space-y-1">{[['Naive', b, BASE_C], ['AI', a, AI_C]].map(([n, v, col]) => (
            <div key={n} className="flex items-center gap-2" title={`${n}: ${money(v)}`}><div className="h-2.5 rounded-r" style={{ width: `${Math.max(1, v / max * 85)}%`, background: col }} />
              <span className="text-xs text-slate-700 tabular-nums">{money(v)}</span></div>))}</div>
          <div className={`text-right text-sm font-semibold ${a < b ? 'text-green-700' : a > b ? 'text-red-700' : 'text-slate-500'}`}>{a < b ? `${pct}% better` : a > b ? 'Higher' : 'Same'}</div>
        </div>
      })}</div>
    </div>)
}

function Resilience({ r }) {
  if (!r) return null
  const col = r.resilience >= 85 ? '#16a34a' : r.resilience >= 70 ? '#d97706' : '#dc2626'
  return (
    <div className="mt-3 rounded-lg bg-slate-50 p-3">
      <div className="flex items-center justify-between text-xs"><span className="font-semibold text-slate-700">Stress test (what if something else goes wrong?)</span>
        <span className="font-semibold tabular-nums" style={{ color: col }}>{r.resilience}% resilient</span></div>
      <div className="mt-1.5"><Bar value={r.resilience} color={col} h={5} /></div>
      <div className="text-[11px] text-slate-600 mt-1.5">Survived {r.survived} of {r.runs} simulated follow-on failures. Weakest point: <b>{r.weakest_point.toLowerCase()}</b>.</div>
    </div>)
}

export function PlanCard({ p, run, decided }) {
  const [open, setOpen] = useState(false)
  const m = p.metrics
  const canAct = p.status === 'PROPOSED' && p.valid && !decided
  const rec = p.recommended && p.status === 'PROPOSED'
  return (
    <div className={`card flex flex-col ${rec ? '!border-blue-500 ring-1 ring-blue-500' : ''} ${p.status === 'EXECUTED' ? '!border-green-500 ring-1 ring-green-500' : ''}`}>
      <div className="flex items-start justify-between gap-3">
        <div className="text-[15px] font-semibold text-slate-900 leading-snug">{p.label}</div>
        <div className="flex flex-col items-end gap-1 shrink-0">{rec && <span className="text-[11px] font-semibold text-white bg-blue-600 rounded px-2 py-0.5">Recommended</span>}
          {p.status === 'EXECUTED' ? <Badge s="EXECUTED">Approved & executed</Badge> : <Badge s={p.status} />}</div>
      </div>
      <div className="flex items-end gap-6 mt-3">
        <div><div className="text-3xl font-semibold text-slate-900 tabular-nums">{p.score}<span className="text-sm text-slate-400 font-normal"> /100</span></div><div className="text-xs text-slate-500">Score</div></div>
        <div><div className="text-xl font-semibold text-slate-900">{Math.round(p.confidence * 100)}%</div><div className="text-xs text-slate-500">Confidence</div></div>
      </div>
      <dl className="grid grid-cols-2 gap-x-4 gap-y-2 mt-3 text-sm">
        {[['Passengers placed', `${m.recovered} / ${m.impacted}`], ['Total delay', `${(m.total_delay_min || 0).toLocaleString()} min`],
          ['Cost', money(p.cost)], ['Families kept together', m.families_split ? `${m.families_split} split` : 'All']].map(([k, v]) => (
          <div key={k}><dt className="text-xs text-slate-500">{k}</dt><dd className="font-medium text-slate-900 tabular-nums">{v}</dd></div>))}
      </dl>
      <div className="grid grid-cols-2 gap-3 mt-3 text-xs">
        <ul className="space-y-0.5">{p.advantages.map(a => <li key={a} className="text-green-800">+ {a}</li>)}</ul>
        <ul className="space-y-0.5">{p.disadvantages.map(a => <li key={a} className="text-slate-600">− {a}</li>)}</ul>
      </div>
      <Resilience r={p.score_breakdown?.resilience} />
      <p className="text-xs text-slate-700 bg-blue-50/60 rounded-md p-3 mt-3 leading-relaxed">{p.explanation}
        <span className="block text-[10px] text-slate-400 mt-1">Written by {p.score_breakdown?.explanation_source === 'groq' ? 'Groq AI' : p.score_breakdown?.explanation_source === 'gemini' ? 'Gemini AI' : 'template'} from numbers computed by the planning engine</span></p>
      <button className="text-xs text-blue-700 mt-2 text-left hover:underline" onClick={() => setOpen(!open)}>{open ? 'Hide' : 'Show'} details (score breakdown & checks)</button>
      {open && <div className="mt-2 space-y-2">
        {FACTORS.map(([k, label, w]) => <div key={k}><div className="flex justify-between text-xs text-slate-600 mb-0.5"><span>{label} · {w}</span><span>{Math.round(p.score_breakdown?.[k] ?? 0)}</span></div>
          <Bar value={p.score_breakdown?.[k] ?? 0} color={AI_C} h={5} /></div>)}
        <div className="text-xs text-slate-600"><b>Crew:</b> {p.crew_feasibility}</div>
        <div className="text-xs text-slate-600"><b>Aircraft:</b> {p.asset_availability}</div>
        <ul className="text-xs space-y-0.5">{p.validation_report.checks.map(c => <li key={c.constraint}><span className={c.passed ? 'text-green-700' : 'text-red-700'}>{c.passed ? '✓' : '✕'}</span> <b>{c.constraint}</b> <span className="text-slate-500">{c.detail}</span></li>)}</ul>
      </div>}
      {canAct && <div className="flex gap-2 mt-auto pt-4">
        <button className="btn-green" onClick={() => { if (confirm(`Approve "${p.label}"? It will be executed immediately and passengers will be asked to confirm.`)) run(api.approve(p.id), r => `Approved and executed · ${r.offers_created} passengers asked to confirm`) }}>Approve & execute</button>
        <button className="btn-red" onClick={() => { const r = prompt('Why are you rejecting this plan?'); if (r !== null) run(api.reject(p.id, r || 'not suitable'), x => x.message) }}>Reject</button>
      </div>}
    </div>)
}

export function RejectedList({ plans }) {
  const bad = plans.filter(p => !p.valid)
  if (!bad.length) return null
  return (
    <details className="card !p-0">
      <summary className="px-5 py-3 cursor-pointer text-sm font-medium text-slate-700">Options rejected by safety checks ({bad.length}) - never scored or recommended</summary>
      <table className="tbl"><thead><tr><th className="!pl-5">Option</th><th>Failed check</th><th>Reason</th></tr></thead>
        <tbody>{bad.map(p => <tr key={p.id}><td className="!pl-5 font-medium">{p.label}</td>
          <td>{p.validation_report.failed.map(f => <span key={f} className="mr-1"><Badge s="INVALID">{f.replace('_', ' ')}</Badge></span>)}</td>
          <td className="text-xs text-slate-600">{p.validation_report.checks.filter(c => !c.passed).map(c => c.detail).join('; ')}</td></tr>)}</tbody></table>
    </details>)
}
