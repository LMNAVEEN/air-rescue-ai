import React from 'react'
import { api } from '../../services/api'
import { Badge, Title, useAction, usePoll } from '../../components/ui'

export default function Fleet() {
  const [list] = usePoll(() => api.fleet(), [], 4000)
  const [run, toast] = useAction()
  const grounded = (list || []).filter(a => a.status === 'UNAVAILABLE')
  return (
    <div className="space-y-5">
      <Title sub="Aircraft grounded by the maintenance agent stay out of service until an authorised engineer signs them off. The AI can never return an aircraft to service.">Fleet</Title>
      {grounded.length > 0 && <div className="card !p-0">
        <div className="px-5 py-3 border-b border-slate-100 card-title">Grounded aircraft ({grounded.length})</div>
        <table className="tbl"><thead><tr><th className="!pl-5">Aircraft</th><th>Fault</th><th>Repair estimate</th><th>Work order</th><th /></tr></thead>
          <tbody>{grounded.map(a => <tr key={a.id}><td className="!pl-5 font-medium">{a.id} <span className="text-xs text-slate-500">{a.type}</span></td>
            <td className="text-xs">{a.work_order?.fault?.replace('_', ' ').toLowerCase()} · {a.work_order?.component}</td>
            <td className="text-xs">{a.work_order ? `${a.work_order.estimated_repair_hours[0]}–${a.work_order.estimated_repair_hours[1]} h` : '—'}</td>
            <td className="text-xs">#{a.work_order?.id} {a.work_order?.status?.replace('_', ' ').toLowerCase()}</td>
            <td className="!pr-5 text-right"><button className="btn-green" onClick={() => { if (confirm(`Sign off maintenance for ${a.id} and return it to service?`)) run(api.clearAircraft(a.id), `${a.id} returned to service`) }}>Sign off & return to service</button></td></tr>)}</tbody></table>
      </div>}
      <div className="card !p-0">
        <div className="px-5 py-3 border-b border-slate-100 card-title">All aircraft</div>
        <table className="tbl"><thead><tr><th className="!pl-5">Aircraft</th><th>Type</th><th>Seats</th><th>Role</th><th>Maintenance</th><th>Status</th></tr></thead>
          <tbody>{(list || []).map(a => <tr key={a.id}><td className="!pl-5 font-medium">{a.id}</td><td>{a.type}</td><td>{a.capacity}</td><td>{a.spare ? 'Spare' : 'In rotation'}</td>
            <td className="text-xs">{a.maintenance_status === 'OK' ? 'OK' : 'Inspection due'}</td><td><Badge s={a.status} /></td></tr>)}</tbody></table>
      </div>
      {toast}
    </div>)
}
