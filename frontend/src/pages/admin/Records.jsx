import React from 'react'
import { Bar as RBar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { api } from '../../services/api'
import { Title, usePoll } from '../../components/ui'

export default function Records() {
  const [d] = usePoll(() => api.dailyRecords(), [], 10000)
  const data = (d || []).map(r => ({ ...r, day: r.day.slice(5) }))
  return (
    <div className="space-y-5">
      <Title sub="One row per operating day, stored in the database. Today's row updates live.">Daily records</Title>
      <div className="card"><div className="card-title mb-2">Passengers affected per day</div>
        <ResponsiveContainer height={180}><BarChart data={data}><CartesianGrid vertical={false} /><XAxis dataKey="day" fontSize={10} /><YAxis width={32} /><Tooltip />
          <RBar dataKey="passengers_affected" name="Passengers affected" fill="#2563eb" radius={[4, 4, 0, 0]} /></BarChart></ResponsiveContainer></div>
      <div className="card !p-0"><table className="tbl"><thead><tr><th className="!pl-5">Day</th><th>Flights</th><th>On time</th><th>Disruptions</th><th>Passengers affected</th><th>Plans approved</th><th>Weather alerts</th><th>Avg delay</th><th>Feed readings</th></tr></thead>
        <tbody>{[...(d || [])].reverse().map((r, i) => <tr key={r.day} className={i === 0 ? 'bg-blue-50/40' : ''}><td className="!pl-5 font-medium">{r.day}{i === 0 ? ' (today)' : ''}</td><td>{r.flights}</td><td>{r.on_time_pct}%</td>
          <td>{r.disruptions}</td><td>{r.passengers_affected}</td><td>{r.plans_approved}</td><td>{r.weather_alerts}</td><td>{r.avg_delay_min} min</td><td>{r.feed_readings.toLocaleString()}</td></tr>)}</tbody></table></div>
    </div>)
}
