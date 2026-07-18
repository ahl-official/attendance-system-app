import React, { useEffect, useMemo, useState } from 'react'
import { api } from '../../utils/api'
import { useToast } from '../../context/ToastContext'
import { format } from 'date-fns'

export default function AdminDeductions() {
  const toast = useToast()
  const now = new Date()
  const [month, setMonth] = useState(format(now, 'yyyy-MM'))
  const [employees, setEmployees] = useState([])
  const [rows, setRows] = useState([])
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [form, setForm] = useState({ emp_id: '', amount: '', reason: '', date: format(now, 'yyyy-MM-dd') })

  const load = async () => {
    setLoading(true)
    try {
      const [emps, list] = await Promise.all([
        api.getEmployees(),
        api.listDeductions({ month }),
      ])
      setEmployees(Array.isArray(emps) ? emps : [])
      setRows(Array.isArray(list) ? list : [])
    } catch (e) {
      toast(e.message, 'error')
    }
    setLoading(false)
  }

  useEffect(() => { load() }, [month])

  const total = useMemo(
    () => rows.reduce((s, r) => s + (Number(r.amount) || 0), 0),
    [rows]
  )

  const submit = async () => {
    if (!form.emp_id || !form.amount || !form.reason.trim()) {
      toast('Employee, amount, and reason are required', 'error')
      return
    }
    setSaving(true)
    try {
      await api.createDeduction({
        emp_id: Number(form.emp_id),
        amount: Number(form.amount),
        reason: form.reason.trim(),
        date: form.date,
      })
      toast('Deduction saved', 'success')
      setForm(f => ({ ...f, amount: '', reason: '' }))
      await load()
    } catch (e) {
      toast(e.message, 'error')
    }
    setSaving(false)
  }

  const remove = async (id) => {
    if (!confirm('Delete this deduction?')) return
    try {
      await api.deleteDeduction(id)
      toast('Deleted', 'success')
      await load()
    } catch (e) {
      toast(e.message, 'error')
    }
  }

  return (
    <div className="screen-content fade-in">
      <h2 style={{ fontSize: 20, fontWeight: 700, marginBottom: 4 }}>Salary deductions</h2>
      <p style={{ fontSize: 13, color: 'var(--text-secondary)', marginBottom: 16 }}>
        Log one-off deductions with a reason. They subtract from the month&apos;s net salary.
      </p>

      <div className="input-group" style={{ marginBottom: 12 }}>
        <label className="input-label">Month</label>
        <input className="input-field" type="month" value={month} onChange={e => setMonth(e.target.value)} />
      </div>

      <div className="card" style={{ marginBottom: 16 }}>
        <div className="input-group">
          <label className="input-label">Employee</label>
          <select className="input-field" value={form.emp_id} onChange={e => setForm(f => ({ ...f, emp_id: e.target.value }))}>
            <option value="">Select</option>
            {employees.map(e => (
              <option key={e.id} value={e.id}>{e.name} · {e.phone}</option>
            ))}
          </select>
        </div>
        <div style={{ display: 'flex', gap: 8 }}>
          <div className="input-group" style={{ flex: 1 }}>
            <label className="input-label">Amount (₹)</label>
            <input className="input-field" type="number" min="1" step="1" value={form.amount}
              onChange={e => setForm(f => ({ ...f, amount: e.target.value }))} />
          </div>
          <div className="input-group" style={{ flex: 1 }}>
            <label className="input-label">Date</label>
            <input className="input-field" type="date" value={form.date}
              onChange={e => setForm(f => ({ ...f, date: e.target.value }))} />
          </div>
        </div>
        <div className="input-group">
          <label className="input-label">Reason</label>
          <input className="input-field" placeholder="e.g. Uniform damage, advance recovery"
            value={form.reason} onChange={e => setForm(f => ({ ...f, reason: e.target.value }))} />
        </div>
        <button className="btn btn-primary" onClick={submit} disabled={saving}>
          {saving ? 'Saving…' : 'Add deduction'}
        </button>
      </div>

      <p style={{ fontSize: 13, fontWeight: 600, marginBottom: 8 }}>
        {month} · {rows.length} entries · ₹{total.toLocaleString('en-IN')}
      </p>
      {loading ? <div className="spinner" /> : rows.map(r => (
        <div key={r.id} style={{ padding: '12px 0', borderBottom: '1px solid var(--border)', display: 'flex', gap: 10 }}>
          <div style={{ flex: 1 }}>
            <p style={{ fontSize: 14, fontWeight: 600 }}>{r.emp_name}</p>
            <p style={{ fontSize: 12, color: 'var(--text-secondary)' }}>{r.date} · {r.reason}</p>
            <p style={{ fontSize: 11, color: 'var(--text-muted)' }}>by {r.created_by}</p>
          </div>
          <div style={{ textAlign: 'right' }}>
            <p style={{ fontWeight: 700, color: 'var(--accent-red)' }}>−₹{Number(r.amount).toLocaleString('en-IN')}</p>
            <button onClick={() => remove(r.id)} style={{ color: 'var(--accent-red)', fontSize: 12, marginTop: 6 }}>Delete</button>
          </div>
        </div>
      ))}
      {!loading && !rows.length && (
        <p style={{ color: 'var(--text-muted)', fontSize: 13 }}>No deductions this month.</p>
      )}
    </div>
  )
}
