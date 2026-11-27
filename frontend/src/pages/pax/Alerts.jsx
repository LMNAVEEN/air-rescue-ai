import React from 'react'
import { api } from '../../services/api'
import { useApp, usePoll } from '../../components/ui'

const TONE = { WEATHER_ALERT: 'bg-amber-500', ACTION_REQUIRED: 'bg-blue-600', CONFIRMED: 'bg-green-600', REFUND: 'bg-slate-500' }

export default function Alerts() {
  const { t, user } = useApp()
  const [list] = usePoll(() => api.myNotifications(user.passenger_id), [], 5000)
  return (
    <div className="max-w-3xl">
      <h1 className="text-xl font-semibold text-slate-900 mb-5">{t('alerts_title')}</h1>
      {list && !list.length && <div className="card text-sm text-slate-500">{t('no_alerts')}</div>}
      <div className="space-y-3">{(list || []).map(n => (
        <div key={n.id} className="card flex gap-3 !py-3">
          <div className={`w-1 rounded ${TONE[n.kind] || 'bg-slate-400'}`} />
          <div><div className="text-xs text-slate-500">{n.created_at.slice(11, 16)}</div><div className="text-sm text-slate-800 mt-0.5">{n.message}</div></div>
        </div>))}</div>
    </div>)
}
