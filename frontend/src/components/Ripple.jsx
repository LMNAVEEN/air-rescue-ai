import React, { useState } from 'react'

/* Ripple map: how one failure spreads through the network, and how much of it the plan contains. */
export default function Ripple({ data }) {
  const [view, setView] = useState('without')
  if (!data?.available) return null
  const W = 560, H = 360, cx = W / 2, cy = H / 2
  const rings = data.rings
  const radii = [0, 70, 125, 170]
  const c = data.containment
  const cur = view === 'without' ? c.without_plan : view === 'naive' ? c.naive : c.with_plan
  const contained = view === 'with' && c.with_plan
  const place = (items, r, offset = 0) => items.map((it, i) => {
    const a = (i / Math.max(1, items.length)) * Math.PI * 2 - Math.PI / 2 + offset
    return { ...it, x: cx + r * Math.cos(a), y: cy + r * Math.sin(a) }
  })
  const r1 = place(rings[1].items.slice(0, 10), radii[1], 0.3)
  const r2 = place(rings[2].items.slice(0, 16), radii[2], 0.1)
  const color = it => {
    if (it.kind === 'feeder' || it.kind === 'onward') {
      if (contained) return c.with_plan.missed_connections === 0 ? '#16a34a' : '#d97706'
      return it.at_risk ? '#dc2626' : '#d97706'
    }
    return contained ? '#16a34a' : '#dc2626'
  }
  return (
    <div className="card">
      <div className="flex items-start justify-between flex-wrap gap-3">
        <div><div className="card-title">Ripple map</div>
          <div className="card-sub mt-0.5">How the failure spreads: grounded aircraft → flights hit → connecting flights → people. Switch views to see how much each approach contains.</div></div>
        <div className="grid grid-cols-3 rounded-lg bg-slate-100 p-0.5 text-xs">
          {[['without', 'No action'], ['naive', 'Naive rebooking'], ['with', c.plan_status === 'EXECUTED' ? 'Approved plan' : 'AI plan']].map(([k, l]) => (
            <button key={k} disabled={k === 'with' && !c.with_plan} onClick={() => setView(k)} className={`px-3 py-1.5 rounded-md font-medium ${view === k ? 'bg-white shadow-sm text-slate-900' : 'text-slate-500'}`}>{l}</button>))}
        </div>
      </div>
      <div className="grid md:grid-cols-[1fr_220px] gap-4 mt-2 items-center">
        <svg viewBox={`0 0 ${W} ${H}`} className="w-full" style={{ maxHeight: 360 }}>
          {[1, 2, 3].map(i => <circle key={i} cx={cx} cy={cy} r={radii[i]} fill="none" stroke="#e2e8f0" strokeDasharray="3 4" />)}
          {!contained && [0, 1].map(i => <circle key={'p' + i} cx={cx} cy={cy} r="20" fill="none" stroke="#dc2626" strokeOpacity=".5">
            <animate attributeName="r" values={`20;${radii[3]}`} dur="3s" begin={`${i * 1.5}s`} repeatCount="indefinite" />
            <animate attributeName="stroke-opacity" values=".5;0" dur="3s" begin={`${i * 1.5}s`} repeatCount="indefinite" /></circle>)}
          {r1.map(n => <line key={'l' + n.id} x1={cx} y1={cy} x2={n.x} y2={n.y} stroke="#cbd5e1" />)}
          {r2.map((n, i) => { const p = r1[i % Math.max(1, r1.length)]; return p ? <line key={'m' + n.id} x1={p.x} y1={p.y} x2={n.x} y2={n.y} stroke="#e2e8f0" /> : null })}
          <circle cx={cx} cy={cy} r="26" fill={contained ? '#16a34a' : '#dc2626'} />
          <text x={cx} y={cy - 2} textAnchor="middle" fontSize="10" fill="white" fontWeight="600">{(data.origin.assets[0] || data.origin.location)}</text>
          <text x={cx} y={cy + 10} textAnchor="middle" fontSize="8" fill="white">{data.origin.location}</text>
          {r1.map(n => <g key={n.id}><circle cx={n.x} cy={n.y} r="17" fill="white" stroke={color(n)} strokeWidth="2.5" />
            <text x={n.x} y={n.y + 3} textAnchor="middle" fontSize="9" fontWeight="600" fill="#0f172a">{n.id}</text>
            <title>{`${n.id} ${n.label || ''} · ${n.passengers || 0} passengers`}</title></g>)}
          {r2.map(n => <g key={n.id}><circle cx={n.x} cy={n.y} r="12" fill={color(n)} fillOpacity=".15" stroke={color(n)} strokeWidth="1.5" />
            <text x={n.x} y={n.y + 3} textAnchor="middle" fontSize="7.5" fill="#0f172a">{n.id}</text>
            <title>{`${n.id} · ${n.kind === 'feeder' ? 'feeds passengers into the disrupted flights' : 'onward connection'} · ${n.passengers} passengers`}</title></g>)}
          <text x={cx} y={H - 6} textAnchor="middle" fontSize="10" fill="#64748b">{rings[1].items.length} flights hit · {rings[2].items.length} connecting flights · {data.people.passengers} people</text>
        </svg>
        <div className="space-y-2">
          {[['Left without a seat', cur?.stranded], ['Missed connections', cur?.missed_connections], ['Families split', cur?.families_split]].map(([l, v]) => v !== undefined && (
            <div key={l} className={`rounded-lg px-3 py-2 ring-1 ${!v ? 'bg-green-50 ring-green-200' : 'bg-red-50 ring-red-200'}`}>
              <div className="text-xs text-slate-600">{l}</div><div className={`text-xl font-semibold ${!v ? 'text-green-700' : 'text-red-700'}`}>{v ?? 0}</div></div>))}
          <div className="text-xs text-slate-500">{data.people.priority} priority passengers · {data.people.families} families · {data.people.connecting} connecting</div>
        </div>
      </div>
    </div>)
}
