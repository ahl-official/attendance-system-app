import React, { useEffect, useState } from 'react'
import { api } from '../../utils/api'
import { useToast } from '../../context/ToastContext'

export default function AdminLifecycle() {
  const toast = useToast()
  const [milestones, setMilestones] = useState([])
  const [notifications, setNotifications] = useState([])
  const [loading, setLoading] = useState(true)
  const [notifying, setNotifying] = useState(false)

  const load = async () => {
    setLoading(true)
    try {
      const [m, n] = await Promise.all([
        api.getLifecycleMilestones(),
        api.getLifecycleNotifications(),
      ])
      setMilestones(m?.milestones || [])
      setNotifications(Array.isArray(n) ? n : [])
    } catch (e) {
      toast(e.message, 'error')
    }
    setLoading(false)
  }

  useEffect(() => { load() }, [])

  const notifyDue = async () => {
    setNotifying(true)
    try {
      const res = await api.notifyLifecycleDue()
      toast(`Created ${res.created || 0} notification(s) · checked ${res.checked}`, 'success')
      await load()
    } catch (e) {
      toast(e.message, 'error')
    }
    setNotifying(false)
  }

  const statusColor = (s) => {
    if (s === 'due') return 'var(--accent)'
    if (s === 'overdue') return 'var(--accent-red)'
    return 'var(--text-secondary)'
  }

  return (
    <div className="screen-content fade-in">
      <h2 style={{ fontSize: 20, fontWeight: 700, marginBottom: 4 }}>Employee lifecycle</h2>
      <p style={{ fontSize: 13, color: 'var(--text-secondary)', marginBottom: 16 }}>
        Milestones from joining date: 15 days → 1 month → 3 months → 6 months → 1 year (then cycles).
      </p>

      <button className="btn btn-secondary" onClick={notifyDue} disabled={notifying} style={{ marginBottom: 16 }}>
        {notifying ? 'Sending…' : 'Notify due milestones'}
      </button>

      <h3 style={{ fontSize: 15, fontWeight: 700, marginBottom: 8 }}>Upcoming / due</h3>
      {loading ? <div className="spinner" /> : milestones.map((m, i) => (
        <div key={`${m.emp_id}-${m.milestone}-${m.due_date}-${i}`}
          style={{ padding: '12px 0', borderBottom: '1px solid var(--border)' }}>
          <p style={{ fontSize: 14, fontWeight: 600 }}>{m.emp_name}</p>
          <p style={{ fontSize: 12, color: statusColor(m.status) }}>
            {m.label} · {m.due_date} · {m.status}
            {m.days_until > 0 ? ` · in ${m.days_until}d` : m.days_until < 0 ? ` · ${Math.abs(m.days_until)}d ago` : ' · today'}
          </p>
          <p style={{ fontSize: 11, color: 'var(--text-muted)' }}>
            Joined {m.joining_date} · {m.branch || '—'}
          </p>
        </div>
      ))}
      {!loading && !milestones.length && (
        <p style={{ color: 'var(--text-muted)', fontSize: 13, marginBottom: 20 }}>
          No milestones in the next window. Set joining dates on employees in Settings.
        </p>
      )}

      <h3 style={{ fontSize: 15, fontWeight: 700, margin: '20px 0 8px' }}>Notifications</h3>
      {notifications.slice(0, 30).map(n => (
        <div key={n.id} style={{ padding: '10px 0', borderBottom: '1px solid var(--border)' }}>
          <p style={{ fontSize: 13, fontWeight: 600 }}>{n.title}</p>
          <p style={{ fontSize: 12, color: 'var(--text-secondary)' }}>{n.body}</p>
        </div>
      ))}
      {!notifications.length && (
        <p style={{ color: 'var(--text-muted)', fontSize: 13 }}>No notifications yet.</p>
      )}
    </div>
  )
}
