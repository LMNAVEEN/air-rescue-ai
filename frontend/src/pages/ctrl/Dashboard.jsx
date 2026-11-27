import React, { useState } from 'react'
import { Link } from 'react-router-dom'
import { Bar as RBar, BarChart, CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { api } from '../../services/api'
import { Badge, Kpi, Title, usePoll } from '../../components/ui'
import NetworkMap from '../../components/NetworkMap'

export function DecisionQueue({ list }) {
  const open = (list || []).filter(d => d.status !== 'RESOLVED')
  return (
    <div className="card !p-0">
      <div className="px-5 py-3 border-b border-slate-100 flex items-center justify-between">
        <div><div className="card-title">Needs your decision</div><div className="card-sub">{open.filter(d => d.workflow?.awaiting).length} disruption(s) with recovery plans waiting for approval</div></div>
        <Link to="/scenarios" className="btn-ghost">Start a scenario</Link>
      </div>
      {open.length ? <table className="tbl"><thead><tr><th className="!pl-5">Disruption</th><th>Passengers</th><th>Status</th><th className="text-right !pr-5" /></tr></thead>
        <tbody>{open.map(d => <tr key={d.id}>
          <td className="!pl-5 py-2.5"><div className="font-medium text-slate-900">#{d.id} · {d.title}</div>
            <div className="text-xs text-slate-500">{d.parent_id ? `Cascading issue from #${d.parent_id} · ` : ''}{d.location} · detected {d.detected_at.slice(11, 16)}</div></td>
          <td>{d.summary?.passengers || '—'}</td>
          <td><Badge s={d.status} /></td>
          <td className="text-right !pr-5"><Link to={`/disruptions/${d.id}`} className={d.workflow?.awaiting ? 'btn-primary' : 'btn-ghost'}>{d.workflow?.awaiting ? `Review ${d.workflow.awaiting} plans` : 'Open'}</Link></td>
        </tr>)}</tbody></table> : <div className="px-5 py-6 text-sm text-slate-500">No open disruptions. The live feed is monitoring all airports and aircraft.</div>}
    </div>)
}

function LiveWeather() {
  const [w] = usePoll(() => api.weather(), [], 5000)
  const [sel, setSel] = useState('MAA')
  const [hist] = usePoll(() => api.weatherHistory(sel), [sel], 10000)
  return (
    <div className="card !p-0">
      <div className="px-5 py-3 border-b border-slate-100 flex items-center justify-between"><div className="card-title">Live weather (from the ops feed)</div>
        <span className="flex items-center gap-1.5 text-xs text-slate-500"><span className="live-dot" />updates every 10 s</span></div>
      <div className="grid grid-cols-5 gap-px bg-slate-100">
        {(w || []).map(x => <button key={x.location} onClick={() => setSel(x.location)} className={`bg-white p-2.5 text-left ${sel === x.location ? 'ring-2 ring-inset ring-blue-500' : ''}`}>
          <div className="flex items-center justify-between"><span className="text-sm font-semibold">{x.location}</span>{x.alert && <span className="text-[10px] font-semibold text-white bg-red-600 rounded px-1">ALERT</span>}</div>
          <div className="text-[11px] text-slate-600 mt-0.5">{x.rainfall_mm_h} mm/h · {x.wind_gust_kmh} km/h</div>
          <div className="text-[11px] text-slate-500">vis {x.visibility_km} km</div></button>)}
      </div>
      <div className="px-5 py-3">
        <div className="text-xs text-slate-500 mb-1">Rainfall at {sel}, last {hist?.length || 0} readings (alert at 15 mm/h)</div>
        <ResponsiveContainer height={110}><LineChart data={hist || []}><CartesianGrid vertical={false} /><XAxis dataKey="n" hide /><YAxis width={28} />
          <Tooltip formatter={v => `${v} mm/h`} labelFormatter={() => ''} /><Line dataKey="rainfall_mm_h" stroke="#2563eb" strokeWidth={2} dot={false} isAnimationActive={false} /></LineChart></ResponsiveContainer>
      </div>
    </div>)
}

function Trends() {
  const [d] = usePoll(() => api.dailyRecords(), [], 15000)
  const data = (d || []).map(r => ({ ...r, day: r.day.slice(5) }))
  return (
    <div className="grid md:grid-cols-2 gap-5">
      <div className="card"><div className="card-title mb-2">Disruptions per day (daily records)</div>
        <ResponsiveContainer height={160}><BarChart data={data}><CartesianGrid vertical={false} /><XAxis dataKey="day" fontSize={10} /><YAxis allowDecimals={false} width={24} />
          <Tooltip /><RBar dataKey="disruptions" name="Disruptions" fill="#2563eb" radius={[4, 4, 0, 0]} /></BarChart></ResponsiveContainer></div>
      <div className="card"><div className="card-title mb-2">On-time performance % (daily records)</div>
        <ResponsiveContainer height={160}><LineChart data={data}><CartesianGrid vertical={false} /><XAxis dataKey="day" fontSize={10} /><YAxis domain={[60, 100]} width={28} />
          <Tooltip /><Line dataKey="on_time_pct" name="On time %" stroke="#2563eb" strokeWidth={2} dot={{ r: 3 }} /></LineChart></ResponsiveContainer></div>
    </div>)
}

export default function Dashboard() {
  const [s] = usePoll(() => api.summary(), [], 3000)
  const [list] = usePoll(() => api.disruptions(), [], 3000)
  const [ts] = usePoll(() => api.transports(), [], 5000)
  return (
    <div className="space-y-5">
      <Title sub="Live status of the network. Disruptions are detected automatically from the ops feed; you decide how to recover.">Operations dashboard</Title>
      <div className="grid grid-cols-2 md:grid-cols-3 xl:grid-cols-6 gap-4">
        <Kpi label="Flights today" value={s?.total_transports} sub={`${s?.by_status?.DELAYED || 0} delayed · ${s?.by_status?.CANCELLED || 0} cancelled`} />
        <Kpi label="Open disruptions" value={s?.active_disruptions} tone={s?.active_disruptions ? 'text-red-700' : 'text-slate-900'} />
        <Kpi label="Passengers affected" value={s?.affected_passengers} />
        <Kpi label="Plans awaiting approval" value={s?.plans_awaiting_approval} tone={s?.plans_awaiting_approval ? 'text-blue-700' : 'text-slate-900'} />
        <Kpi label="Aircraft available" value={s ? `${s.available_assets}/${s.total_assets}` : null} sub={s?.unavailable_assets?.length ? `Grounded: ${s.unavailable_assets.join(', ')}` : 'None grounded'} />
        <Kpi label="Passenger replies" value={s ? `${s.offers.total - s.offers.pending}/${s.offers.total}` : null} sub={s ? `${s.offers.pending} still to answer` : ''} />
      </div>
      <DecisionQueue list={list} />
      <div className="grid xl:grid-cols-3 gap-5">
        <div className="xl:col-span-2"><NetworkMap mode="AIR" transports={ts || []} summary={s} height={430} /></div>
        <LiveWeather />
      </div>
      <Trends />
    </div>)
}
