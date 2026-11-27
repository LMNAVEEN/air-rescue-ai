import React, { useState } from 'react'
import { api } from '../../services/api'
import { Badge, useAction, useApp, usePoll } from '../../components/ui'

const hm = iso => iso ? iso.slice(11, 16) : '—'

function Offer({ o, pid, onDone }) {
  const { t } = useApp()
  const [run, toast] = useAction()
  const [mode, setMode] = useState(null)      // 'accept' | 'cancel' | 'pick'
  const [alts, setAlts] = useState(null)
  const [target, setTarget] = useState(null)
  const [done, setDone] = useState(null)
  const flight = o.original
  const openPick = async () => { setMode('pick'); setAlts((await api.alternatives(pid, o.booking_id, o.party_size)).alternatives.filter(a => a.feasible && a.transport_id !== o.proposed?.transport_id)) }
  const confirmIt = async () => {
    let r
    if (mode === 'accept') r = await run(api.acceptOffer(o.id))
    if (mode === 'cancel') r = await run(api.cancelOffer(o.id))
    if (mode === 'pick' && target) r = await run(api.rescheduleOffer(o.id, target.transport_id))
    if (r) { setDone(mode === 'accept' ? t('done_accept') : mode === 'cancel' ? t('done_cancel') : t('done_change', { f: target.transport_id })); onDone() }
  }
  if (o.status !== 'PENDING') return null
  return (
    <div className="card !border-amber-300 ring-1 ring-amber-200">
      <div className="text-xs font-semibold text-amber-800">{t('action_needed')}</div>
      <div className="text-base font-semibold text-slate-900 mt-1">{t('your_flight')} {flight.transport_id} · {flight.origin} → {flight.destination}</div>
      <p className="text-sm text-slate-700 mt-1">{o.kind === 'MOVE' ? t('offer_move') : o.kind === 'DELAY' ? t('offer_delay') : t('offer_noseat')}</p>
      {o.kind === 'MOVE' && o.proposed && <div className="mt-3 rounded-lg bg-blue-50 px-4 py-3 text-sm">
        <div className="text-xs text-slate-500">{t('held_on')}</div>
        <div className="font-semibold text-slate-900">{o.proposed.transport_id}{o.proposed.operator !== 'AIR-RESCUE' ? ` (${t('partner')})` : ''} · {t('departs')} {hm(o.proposed.dep_time)} · {t('arrives')} {hm(o.proposed.arr_time)}</div></div>}
      {o.kind === 'DELAY' && <div className="mt-3 rounded-lg bg-blue-50 px-4 py-3 text-sm"><div className="text-xs text-slate-500">{t('new_time')}</div>
        <div className="font-semibold text-slate-900">{hm(flight.dep_time)} ({t('late_by')} {o.delay_min} {t('min')})</div></div>}
      {o.party_size > 1 && <div className="text-xs text-slate-600 mt-2">{t('party', { n: o.party_size })}</div>}
      {done ? <div className="mt-3 text-sm text-green-800 bg-green-50 rounded-md px-3 py-2">{done}</div> : !mode ? (
        <div className="flex flex-wrap gap-2 mt-4">
          {o.kind !== 'NO_SEAT' && <button className="btn-green" onClick={() => setMode('accept')}>{o.kind === 'DELAY' ? t('keep') : t('accept')}</button>}
          <button className="btn-ghost" onClick={openPick}>{t('choose_other')}</button>
          <button className="btn-red" onClick={() => setMode('cancel')}>{t('cancel_ticket')}</button>
        </div>) : (
        <div className="mt-4 rounded-lg bg-slate-50 p-3">
          {mode === 'pick' && <>
            <div className="text-sm font-medium text-slate-800 mb-2">{t('pick_flight')}</div>
            {alts === null ? <div className="text-sm text-slate-500">{t('loading')}</div> : alts.length === 0 ? <div className="text-sm text-slate-500">{t('no_alts')}</div> :
              <div className="space-y-1.5">{alts.map(a => <label key={a.transport_id} className={`flex items-center gap-3 rounded-md px-3 py-2 bg-white ring-1 cursor-pointer ${target?.transport_id === a.transport_id ? 'ring-blue-500' : 'ring-slate-200'}`}>
                <input type="radio" name={`t${o.id}`} onChange={() => setTarget(a)} checked={target?.transport_id === a.transport_id} />
                <span className="text-sm font-medium">{a.transport_id}{a.operator !== 'AIR-RESCUE' ? ` (${t('partner')})` : ''}</span>
                <span className="text-sm text-slate-600">{t('departs')} {hm(a.dep_time)} · {t('arrives')} {hm(a.arr_time)}</span>
                <span className="text-xs text-slate-500 ml-auto">{a.seats_available} {t('seats')}</span></label>)}</div>}
          </>}
          <div className="text-sm text-slate-800 mt-2">{mode === 'accept' ? t('sure_accept') : mode === 'cancel' ? t('sure_cancel') : target ? t('sure_change', { f: target.transport_id }) : ''}</div>
          <div className="flex gap-2 mt-3">
            <button className={mode === 'cancel' ? 'btn-red' : 'btn-primary'} disabled={mode === 'pick' && !target} onClick={confirmIt}>{t('yes')}</button>
            <button className="btn-ghost" onClick={() => { setMode(null); setTarget(null) }}>{t('no')}</button>
          </div>
        </div>)}
      {toast}
    </div>)
}

export default function Trips() {
  const { t, user } = useApp()
  const [data, reload] = usePoll(() => api.myTrips(), [], 5000)
  if (!data) return <div className="text-sm text-slate-500">{t('loading')}</div>
  const p = data.passenger
  const pending = data.offers.filter(o => o.status === 'PENDING')
  const answered = data.offers.filter(o => o.status !== 'PENDING')
  const STATUS = { CONFIRMED: t('confirmed'), REBOOKED: t('rebooked'), CANCELLED: t('cancelled') }
  return (
    <div className="max-w-3xl space-y-5">
      <div><h1 className="text-xl font-semibold text-slate-900">{t('hello')}, {p.name}</h1>
        <div className="text-sm text-slate-500">{user.passenger_id}{p.priority !== 'NONE' ? ` · ${t('priority')}: ${p.priority_label}` : ''}{p.family.length ? ` · ${t('family')}: ${p.family.join(', ')}` : ''}</div></div>
      {pending.map(o => <Offer key={o.id} o={o} pid={p.id} onDone={reload} />)}
      <div className="card !p-0">
        <div className="px-5 py-3 border-b border-slate-100 card-title">{t('your_trips')}</div>
        {data.bookings.length === 0 ? <div className="px-5 py-6 text-sm text-slate-500">{t('no_trips')}</div> :
          <table className="tbl"><tbody>{data.bookings.map(b => <tr key={b.booking_id} className={b.status !== 'CONFIRMED' ? 'opacity-50' : ''}>
            <td className="!pl-5 py-3"><div className="font-medium text-slate-900">{b.transport_id} · {b.origin} → {b.destination}</div><div className="text-xs text-slate-500">{b.booking_id}{b.operator !== 'AIR-RESCUE' ? ` · ${t('partner')}` : ''}</div></td>
            <td className="text-sm">{t('departs')} {hm(b.dep_time)}</td><td className="text-sm">{t('arrives')} {hm(b.arr_time)}</td>
            <td>{b.status !== 'CONFIRMED' ? <Badge s={b.status}>{STATUS[b.status]}</Badge> : b.transport_status === 'CANCELLED' ? <Badge s="CANCELLED">{t('cancelled')}</Badge> : b.delay_minutes >= 15 ? <Badge s="DELAYED">{t('delayed')} +{b.delay_minutes}</Badge> : <Badge s="CONFIRMED">{t('on_time')}</Badge>}</td>
          </tr>)}</tbody></table>}
      </div>
      {answered.length > 0 && <div className="text-xs text-slate-500">{t('answered')}: {answered.map(o => `${o.original?.transport_id} → ${o.status.toLowerCase()}`).join(' · ')}</div>}
    </div>)
}
