import React, { useState } from 'react'
import { api } from '../../services/api'
import { Badge, Title, useAction, usePoll } from '../../components/ui'

export default function Users() {
  const [users, reload] = usePoll(() => api.users(), [], 0)
  const [q, setQ] = useState('')
  const [pax] = usePoll(() => api.passengers(q), [q], 0)
  const [f, setF] = useState({ username: '', display_name: '', role: 'controller', password: '' })
  const [run, toast] = useAction()
  const create = async e => {
    e.preventDefault()
    const r = await run(api.createUser(f), x => `User ${x.username} created`)
    if (r) { setF({ username: '', display_name: '', role: 'controller', password: '' }); reload() }
  }
  return (
    <div className="space-y-5">
      <Title sub="Staff sign in with a username and password. Passengers sign in with their passenger ID and surname.">Users</Title>
      <div className="grid md:grid-cols-2 gap-5">
        <div className="card !p-0">
          <div className="px-5 py-3 border-b border-slate-100 card-title">Staff accounts</div>
          <table className="tbl"><thead><tr><th className="!pl-5">Username</th><th>Name</th><th>Role</th></tr></thead>
            <tbody>{(users || []).map(u => <tr key={u.id}><td className="!pl-5 font-medium">{u.username}</td><td>{u.display_name}</td><td><Badge s={u.role === 'admin' ? 'OVERRIDDEN' : 'PROPOSED'}>{u.role}</Badge></td></tr>)}</tbody></table>
        </div>
        <form onSubmit={create} className="card space-y-3">
          <div className="card-title">Add a staff account</div>
          <div className="grid grid-cols-2 gap-3">
            <input className="px-3 py-2 text-sm" placeholder="Username" value={f.username} onChange={e => setF({ ...f, username: e.target.value })} />
            <input className="px-3 py-2 text-sm" placeholder="Full name" value={f.display_name} onChange={e => setF({ ...f, display_name: e.target.value })} />
            <select className="px-3 py-2 text-sm" value={f.role} onChange={e => setF({ ...f, role: e.target.value })}><option value="controller">Controller</option><option value="admin">Admin</option></select>
            <input className="px-3 py-2 text-sm" type="password" placeholder="Password (6+ chars)" value={f.password} onChange={e => setF({ ...f, password: e.target.value })} />
          </div>
          <button className="btn-primary">Create account</button>
        </form>
      </div>
      <div className="card !p-0">
        <div className="px-5 py-3 border-b border-slate-100 flex items-center justify-between gap-3"><div className="card-title">Passenger directory (login = ID + surname)</div>
          <input className="px-3 py-1.5 text-sm w-64" placeholder="Search by ID or name" value={q} onChange={e => setQ(e.target.value)} /></div>
        <table className="tbl"><thead><tr><th className="!pl-5">Passenger ID</th><th>Name</th><th>Surname (password)</th><th>Assistance</th><th>Language</th></tr></thead>
          <tbody>{(pax || []).map(p => <tr key={p.id}><td className="!pl-5 font-mono">{p.id}</td><td>{p.name}</td><td>{p.surname}</td><td className="text-xs">{p.priority}</td><td>{p.language}</td></tr>)}</tbody></table>
      </div>
      {toast}
    </div>)
}
