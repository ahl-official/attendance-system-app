import React, { useEffect, useState } from 'react'
import { api } from '../../utils/api'
import { useToast } from '../../context/ToastContext'

export default function AdminWhatsApp() {
  const toast = useToast()
  const [status, setStatus] = useState(null)
  const [rows, setRows] = useState([])
  const [loading, setLoading] = useState(true)
  const [sample, setSample] = useState(
`16/07/2026
Name: gauri
Department: Ahl
Type: half day
Reason: Body pain
Approved By: Daisy maam
Handover Done With: none`
  )
  const [testing, setTesting] = useState(false)

  const load = async () => {
    setLoading(true)
    try {
      const [s, list] = await Promise.all([
        api.getWhatsAppStatus(),
        api.listWhatsAppApprovals(),
      ])
      setStatus(s)
      setRows(Array.isArray(list) ? list : [])
    } catch (e) {
      toast(e.message, 'error')
    }
    setLoading(false)
  }

  useEffect(() => { load() }, [])

  const runTest = async () => {
    setTesting(true)
    try {
      const res = await api.testWhatsAppParse(sample)
      if (res.handled) {
        toast(
          res.match_status === 'matched'
            ? `Matched ${res.approval?.emp_name} · ${res.approval?.type} · ${res.approval?.date}`
            : 'Parsed but employee not matched — check name',
          res.match_status === 'matched' ? 'success' : 'error'
        )
        await load()
      } else {
        toast('Message did not match approval pattern', 'error')
      }
    } catch (e) {
      toast(e.message, 'error')
    }
    setTesting(false)
  }

  return (
    <div className="screen-content fade-in">
      <h2 style={{ fontSize: 20, fontWeight: 700, marginBottom: 4 }}>WhatsApp approvals</h2>
      <p style={{ fontSize: 13, color: 'var(--text-secondary)', marginBottom: 16 }}>
        Always listening on the attendance group. Group approval messages are mapped to the employee
        (approved leave + payroll). Rules apply to <strong>Salon</strong> only for the 2-day cut.
      </p>

      {status && (
        <div className="card" style={{ marginBottom: 16 }}>
          <p style={{ fontSize: 13 }}>
            Mode: <strong>{status.mode}</strong>
            {' · '}Session: {status.session}
            {' · '}WAHA: {status.base_url_set ? 'configured' : 'missing'}
          </p>
          <p style={{ fontSize: 12, color: 'var(--text-muted)', marginTop: 6 }}>
            Group: {status.live_group_name} · Unapproved penalty: {status.unapproved_penalty_days} day(s)
          </p>
        </div>
      )}

      <div className="card" style={{ marginBottom: 16 }}>
        <p style={{ fontWeight: 600, marginBottom: 8 }}>Dry-run parse</p>
        <textarea
          className="input-field"
          rows={8}
          value={sample}
          onChange={e => setSample(e.target.value)}
          style={{ fontFamily: 'monospace', fontSize: 12, resize: 'vertical' }}
        />
        <button className="btn btn-primary" onClick={runTest} disabled={testing} style={{ marginTop: 8 }}>
          {testing ? 'Testing…' : 'Test parse & save'}
        </button>
      </div>

      <h3 style={{ fontSize: 15, fontWeight: 700, marginBottom: 8 }}>Recent approvals</h3>
      {loading ? <div className="spinner" /> : rows.slice(0, 40).map(r => (
        <div key={r.id} style={{ padding: '10px 0', borderBottom: '1px solid var(--border)' }}>
          <p style={{ fontSize: 14, fontWeight: 600 }}>
            {r.emp_name || '—'} · {r.date} · {r.type}
          </p>
          <p style={{ fontSize: 12, color: 'var(--text-secondary)' }}>
            {r.match_status} · {r.approved_by || '—'} · {r.reason || 'no reason'}
          </p>
        </div>
      ))}
      {!loading && !rows.length && (
        <p style={{ color: 'var(--text-muted)', fontSize: 13 }}>No approvals yet.</p>
      )}
    </div>
  )
}
