import React, { useState } from 'react'
import { api } from '../../services/api'
import { Title, usePoll } from '../../components/ui'

const nice = a => a.replace(/_/g, ' ').toLowerCase().replace(/^\w/, c => c.toUpperCase())

export default function Audit() {
  const [rows] = usePoll(() => api.audit(), [], 4000)
  const [f, setF] = useState('')
  const list = (rows || []).filter(r => !f || `${r.action} ${r.actor} ${r.entity_type} ${r.entity_id}`.toLowerCase().includes(f.toLowerCase()))
  return (
    <div>
      <Title sub="Every detection, plan, approval, booking change, work order and clearance is recorded here." right={<input className="px-3 py-1.5 text-sm" placeholder="Filter…" value={f} onChange={e => setF(e.target.value)} />}>Audit log</Title>
      <div className="card !p-0"><table className="tbl"><thead><tr><th className="!pl-5">Time</th><th>Who</th><th>What</th><th>Item</th><th>Details</th></tr></thead>
        <tbody>{list.map(r => <tr key={r.id}><td className="!pl-5 font-mono text-xs">{r.ts.slice(11, 19)}</td><td className="text-xs">{r.actor}</td>
          <td className="font-medium">{nice(r.action)}</td><td className="text-xs">{r.entity_type} {r.entity_id}</td>
          <td className="text-xs text-slate-500 max-w-md truncate" title={JSON.stringify(r.details)}>{Object.entries(r.details || {}).slice(0, 4).map(([k, v]) => `${k}: ${Array.isArray(v) ? v.join(', ') : typeof v === 'object' && v ? '…' : v}`).join(' · ')}</td></tr>)}</tbody></table></div>
    </div>)
}
