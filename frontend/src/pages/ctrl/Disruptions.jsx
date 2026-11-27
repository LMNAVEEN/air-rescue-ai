import React from 'react'
import { Link } from 'react-router-dom'
import { api } from '../../services/api'
import { Badge, Empty, Title, money, usePoll } from '../../components/ui'

export default function Disruptions() {
  const [list] = usePoll(() => api.disruptions(), [], 3000)
  return (
    <div>
      <Title sub="Every disruption the agents detected, from the live feed or a scenario. Weather alone is shown as potential; it becomes confirmed when an operational or aircraft signal backs it up.">Disruptions</Title>
      {list && !list.length && <Empty action={<Link className="btn-primary" to="/scenarios">Start a scenario</Link>}>No disruptions yet.</Empty>}
      {list && list.length > 0 && <div className="card !p-0">
        <table className="tbl"><thead><tr><th className="!pl-5">Disruption</th><th>Status</th><th>Passengers</th><th>Flights</th><th>Delay (AI plan)</th><th>Cost (AI plan)</th><th>Passenger replies</th><th /></tr></thead>
          <tbody>{list.map(d => {
            const o = d.workflow?.offers
            return <tr key={d.id}>
              <td className="!pl-5 py-2.5"><div className="font-medium text-slate-900">#{d.id} · {d.title}</div>
                <div className="text-xs text-slate-500">{d.parent_id ? <span className="text-amber-700 font-medium">Cascading from #{d.parent_id} · </span> : ''}{d.location} · {d.type.replace(/\+/g, ', ').replace(/_/g, ' ').toLowerCase()}</div></td>
              <td><Badge s={d.status} /></td>
              <td>{d.summary?.passengers || '—'}</td>
              <td>{d.summary?.flights || '—'}</td>
              <td>{d.summary?.delay_min != null ? `${d.summary.delay_min.toLocaleString()} min` : '—'}</td>
              <td>{money(d.summary?.cost)}</td>
              <td>{o?.total ? `${o.total - o.pending}/${o.total}` : '—'}</td>
              <td className="!pr-5 text-right"><Link className={d.workflow?.awaiting ? 'btn-primary' : 'btn-ghost'} to={`/disruptions/${d.id}`}>{d.workflow?.awaiting ? 'Decide' : 'Open'}</Link></td>
            </tr>
          })}</tbody></table></div>}
    </div>)
}
