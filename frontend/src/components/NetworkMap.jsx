import React, { useEffect, useMemo, useRef, useState } from 'react'

const NODES = {
  AIR: { MAA: [80.17, 12.99], DEL: [77.10, 28.56], BOM: [72.87, 19.09], BLR: [77.70, 13.20], HYD: [78.43, 17.24], CCU: [88.45, 22.65],
         COK: [76.39, 10.15], AMD: [72.63, 23.07], PNQ: [73.92, 18.58], GOI: [73.83, 15.38] },
  RAIL: { MAS: [80.27, 13.08], SBC: [77.57, 12.98], HYB: [78.47, 17.38], CBE: [76.96, 11.0], MDU: [78.12, 9.92], TPJ: [78.69, 10.8],
          ERS: [76.29, 9.97], BZA: [80.65, 16.5], VSKP: [83.3, 17.7] },
}
const NAMES = { MAA: 'Chennai', DEL: 'Delhi', BOM: 'Mumbai', BLR: 'Bengaluru', HYD: 'Hyderabad', CCU: 'Kolkata', COK: 'Kochi', AMD: 'Ahmedabad',
  PNQ: 'Pune', GOI: 'Goa', MAS: 'Chennai Central', SBC: 'Bengaluru City', HYB: 'Hyderabad', CBE: 'Coimbatore', MDU: 'Madurai', TPJ: 'Tiruchirappalli',
  ERS: 'Ernakulam', BZA: 'Vijayawada', VSKP: 'Visakhapatnam' }
const PROJ = { AIR: { k: 30, lon0: 66.5, lat0: 36.5, vb: '150 130 720 700' }, RAIL: { k: 90, lon0: 75.2, lat0: 19.2, vb: '60 170 560 720' } }
const INDIA = [[68.2,23.7],[70.0,20.8],[72.8,19.0],[73.4,16.0],[74.8,12.8],[76.3,9.5],[77.5,8.1],[78.2,8.9],[79.3,10.3],[79.9,12.0],[80.3,13.5],
  [80.1,15.6],[81.2,16.4],[82.3,17.0],[84.2,18.3],[85.8,19.8],[86.9,20.8],[87.3,21.6],[88.6,21.7],[89.0,22.0],[88.9,26.3],[89.8,26.4],[92.0,26.8],
  [95.0,27.8],[97.0,28.2],[96.0,29.4],[94.5,29.2],[91.6,27.8],[88.8,27.3],[88.1,27.9],[86.0,27.9],[84.1,28.6],[81.1,30.2],[79.0,31.0],[78.8,32.5],
  [79.5,34.0],[77.8,35.5],[76.0,35.8],[74.5,34.5],[73.8,33.0],[74.6,31.0],[73.3,29.0],[71.0,27.6],[69.6,26.5],[70.4,25.6],[68.8,24.3]]
// status colours, always paired with the legend and tooltip text
const C = { ok: '#2563eb', late: '#d97706', bad: '#dc2626' }
const LABEL = { ok: 'On time', late: 'Delayed', bad: 'Disrupted' }
const DAY0 = 6 * 60

const toMin = iso => { const d = new Date(iso); return d.getHours() * 60 + d.getMinutes() + (d.getDate() - 15) * 1440 }
const fmt = m => `${String(Math.floor((m / 60) % 24)).padStart(2, '0')}:${String(Math.floor(m % 60)).padStart(2, '0')}`
const curve = (p0, p1, b) => { const dx = p1[0] - p0[0], dy = p1[1] - p0[1]; return [(p0[0] + p1[0]) / 2 - dy * b, (p0[1] + p1[1]) / 2 + dx * b] }
const bez = (p0, c, p1, f) => { const u = 1 - f; return [u * u * p0[0] + 2 * u * f * c[0] + f * f * p1[0], u * u * p0[1] + 2 * u * f * c[1] + f * f * p1[1]] }
const ang = (p0, c, p1, f) => Math.atan2(2 * (1 - f) * (c[1] - p0[1]) + 2 * f * (p1[1] - c[1]), 2 * (1 - f) * (c[0] - p0[0]) + 2 * f * (p1[0] - c[0])) * 180 / Math.PI

export default function NetworkMap({ mode, transports = [], summary, height = 460 }) {
  const P = PROJ[mode]
  const proj = ([lon, lat]) => [(lon - P.lon0) * P.k, (P.lat0 - lat) * P.k]
  const simNow = summary ? toMin(summary.sim_time) : DAY0 + 90
  const [t, setT] = useState(simNow)
  const [speed, setSpeed] = useState(8)
  const [playing, setPlaying] = useState(true)
  const [hover, setHover] = useState(null)
  const [sel, setSel] = useState(null)
  const wrap = useRef(null)
  const bend = mode === 'AIR' ? 0.16 : 0.07
  const sc = mode === 'AIR' ? 1.55 : 1.9

  useEffect(() => { setSel(null); setHover(null) }, [mode])
  useEffect(() => {
    if (!playing) return
    let raf, last = performance.now()
    const step = now => { const dt = (now - last) / 1000; last = now; setT(x => (x + dt * speed > DAY0 + 1080 ? DAY0 : x + dt * speed)); raf = requestAnimationFrame(step) }
    raf = requestAnimationFrame(step)
    return () => cancelAnimationFrame(raf)
  }, [playing, speed])

  const unavailable = new Set(summary?.unavailable_assets || [])
  const badCorr = new Set((summary?.disruption_locations || []).map(d => d.location))
  const pts = useMemo(() => Object.fromEntries(Object.entries(NODES[mode]).map(([k, v]) => [k, proj(v)])), [mode])
  const legs = useMemo(() => transports.filter(x => pts[x.origin] && pts[x.destination]).map(x => {
    const p0 = pts[x.origin], p1 = pts[x.destination]
    const grounded = unavailable.has(x.assigned_asset_id)
    const state = x.status === 'CANCELLED' || grounded || (mode === 'RAIL' && badCorr.has(x.corridor) && x.delay_minutes >= 30) ? 'bad' : x.delay_minutes >= 15 ? 'late' : 'ok'
    return { ...x, p0, p1, c: curve(p0, p1, bend), dep: toMin(x.dep_time) + x.delay_minutes, arr: toMin(x.arr_time) + x.delay_minutes, grounded, state }
  }), [transports, pts, summary])
  const routes = useMemo(() => {
    const m = {}, rank = { ok: 0, late: 1, bad: 2 }
    legs.forEach(l => { const k = [l.origin, l.destination].sort().join('-'); if (!m[k] || rank[l.state] > rank[m[k].state]) m[k] = l })
    return Object.values(m)
  }, [legs])
  const moving = legs.filter(l => l.status !== 'CANCELLED' && !l.grounded && t >= l.dep && t <= l.arr)
  const hub = mode === 'AIR' ? 'MAA' : 'MAS'
  const counts = { moving: moving.length, late: legs.filter(l => l.state === 'late').length, bad: legs.filter(l => l.state === 'bad').length }
  const upcoming = sel ? legs.filter(l => (l.origin === sel || l.destination === sel) && l.dep >= t).sort((a, b) => a.dep - b.dep).slice(0, 6) : []
  const onMove = (e, l) => { const r = wrap.current.getBoundingClientRect(); setHover({ l, x: e.clientX - r.left, y: e.clientY - r.top }) }
  const outline = INDIA.map(p => proj(p).join(',')).join(' ')

  return (
    <div className="card !p-0" ref={wrap}>
      <div className="flex items-center justify-between px-5 py-3 border-b border-slate-100 flex-wrap gap-2">
        <div>
          <div className="card-title">Network status</div>
          <div className="card-sub">{counts.moving} {mode === 'AIR' ? 'flights airborne' : 'trains running'} · {counts.late} delayed · {counts.bad} disrupted · click a {mode === 'AIR' ? 'airport' : 'station'} for details</div>
        </div>
        <div className="flex items-center gap-4 text-xs text-slate-600">
          {Object.keys(C).map(k => <span key={k} className="flex items-center gap-1.5"><i className="w-2.5 h-2.5 rounded-full inline-block" style={{ background: C[k] }} />{LABEL[k]}</span>)}
        </div>
      </div>
      <div className="relative bg-slate-50/60">
        <svg viewBox={P.vb} className="w-full" style={{ height }} onMouseLeave={() => setHover(null)}>
          <polygon points={outline} fill="#eef2f7" stroke="#cbd5e1" strokeWidth={1.2 * sc} />
          {summary?.weather_alert && pts[hub] && <g transform={`translate(${pts[hub]})`}>
            <circle r={60 * sc} fill="rgba(109,40,217,.08)" stroke="rgba(109,40,217,.35)" strokeDasharray="4 4" />
            <text y={-64 * sc} textAnchor="middle" fontSize={11 * sc} fill="#6d28d9">Weather alert</text>
          </g>}
          {routes.map(r => {
            const dim = sel && !(r.origin === sel || r.destination === sel)
            return <path key={r.id} d={`M${r.p0} Q${r.c} ${r.p1}`} fill="none" stroke={r.state === 'ok' ? '#b8c4d6' : C[r.state]}
              strokeWidth={(r.state === 'ok' ? 1.2 : 2) * sc} strokeDasharray={r.state === 'bad' ? `${5 * sc} ${4 * sc}` : 'none'} opacity={dim ? 0.15 : 1} />
          })}
          {mode === 'RAIL' && routes.filter(r => badCorr.has(r.corridor)).map(r => {
            const m = bez(r.p0, r.c, r.p1, 0.5)
            return <g key={'s' + r.id} transform={`translate(${m})`}><rect x="-50" y="-30" width="100" height="20" rx="4" fill="#fff" stroke="#fecaca" />
              <text y="-16" textAnchor="middle" fontSize="12" fill="#b91c1c" fontWeight="600">Signal failure</text></g>
          })}
          {Object.entries(pts).map(([code, p]) => {
            const isHub = code === hub, active = sel === code
            return <g key={code} transform={`translate(${p})`} className="cursor-pointer" onClick={() => setSel(active ? null : code)}>
              <circle r={(isHub ? 7 : 4.5) * sc} fill={active ? '#2563eb' : '#fff'} stroke={isHub || active ? '#2563eb' : '#64748b'} strokeWidth={2 * sc} />
              <text x={9 * sc} y={-6 * sc} fontSize={12 * sc} fontWeight="600" fill="#0f172a">{code}</text>
              <text x={9 * sc} y={7 * sc} fontSize={9 * sc} fill="#64748b">{NAMES[code]}</text>
            </g>
          })}
          {[...unavailable].map((a, i) => pts[hub] && <g key={a} transform={`translate(${pts[hub][0] - 6}, ${pts[hub][1] + (22 + i * 16) * sc})`}>
            <rect x="0" y={-9 * sc} width={92 * sc} height={14 * sc} rx="3" fill="#fef2f2" stroke="#fecaca" />
            <text x={5 * sc} y={1 * sc} fontSize={10 * sc} fill="#b91c1c" fontWeight="600">{a} grounded</text></g>)}
          {moving.map(l => {
            const f = (t - l.dep) / Math.max(1, l.arr - l.dep), [x, y] = bez(l.p0, l.c, l.p1, f)
            const dim = sel && !(l.origin === sel || l.destination === sel)
            return <g key={l.id} transform={`translate(${x},${y}) rotate(${ang(l.p0, l.c, l.p1, f) + 90}) scale(${sc})`} opacity={dim ? 0.2 : 1}
              onMouseMove={e => onMove(e, l)} onMouseLeave={() => setHover(null)} className="cursor-pointer">
              <circle r="10" fill="transparent" />
              {mode === 'AIR'
                ? <path d="M0,-7 L1.6,-2 L7,1 L7,2.6 L1.6,1.4 L1.2,5.2 L3,6.8 L-3,6.8 L-1.2,5.2 L-1.6,1.4 L-7,2.6 L-7,1 L-1.6,-2 Z" fill={C[l.state]} stroke="#fff" strokeWidth=".6" />
                : <rect x="-3" y="-8" width="6" height="16" rx="2" fill={C[l.state]} stroke="#fff" strokeWidth=".6" />}
            </g>
          })}
        </svg>
        {hover && <div className="absolute z-30 pointer-events-none bg-white rounded-lg shadow-lg ring-1 ring-slate-200 px-3 py-2 text-xs" style={{ left: hover.x + 14, top: hover.y + 10 }}>
          <div className="font-semibold text-slate-900">{hover.l.id} · {hover.l.origin} → {hover.l.destination}</div>
          <div className="text-slate-600">Dep {fmt(hover.l.dep)} · Arr {fmt(hover.l.arr)}</div>
          <div className="text-slate-600">{hover.l.assigned_asset_id} · {hover.l.capacity - hover.l.seats_available}/{hover.l.capacity} passengers</div>
          <div className="font-medium" style={{ color: C[hover.l.state] }}>{hover.l.state === 'late' ? `Delayed +${hover.l.delay_minutes} min` : LABEL[hover.l.state]}</div>
        </div>}
        {sel && <div className="absolute top-3 right-3 w-60 bg-white rounded-lg shadow-lg ring-1 ring-slate-200 p-3 text-xs animate-rise">
          <div className="flex justify-between items-center mb-1"><span className="font-semibold text-slate-900">{sel} · {NAMES[sel]}</span>
            <button className="text-slate-400 hover:text-slate-700" onClick={() => setSel(null)}>×</button></div>
          <div className="text-slate-500 mb-1">Next departures and arrivals</div>
          {upcoming.map(l => <div key={l.id} className="flex justify-between py-0.5"><span className="text-slate-700">{l.id} {l.origin}→{l.destination}</span>
            <span className="font-mono" style={{ color: C[l.state] }}>{fmt(l.dep)}</span></div>)}
          {!upcoming.length && <div className="text-slate-500">No further movements today</div>}
        </div>}
      </div>
      <div className="flex items-center gap-3 px-5 py-2.5 border-t border-slate-100 text-xs text-slate-600">
        <button className="btn-ghost !px-2.5 !py-1" onClick={() => setPlaying(!playing)}>{playing ? 'Pause' : 'Play'}</button>
        <span className="font-mono w-11">{fmt(t)}</span>
        <input type="range" min={DAY0} max={DAY0 + 1080} value={t} onChange={e => { setT(Number(e.target.value)); setPlaying(false) }} className="flex-1 accent-blue-600 !border-0 !shadow-none" />
        <button className="btn-ghost !px-2.5 !py-1" onClick={() => setT(simNow)}>Now</button>
        <select value={speed} onChange={e => setSpeed(Number(e.target.value))} className="px-1.5 py-1 text-xs">
          {[2, 8, 20].map(s => <option key={s} value={s}>{s * 60}× speed</option>)}
        </select>
      </div>
    </div>)
}
