import React, { useState, useEffect, useCallback } from 'react'
import { api } from '../../utils/api'
import { useToast } from '../../context/ToastContext'
import { format, parseISO } from 'date-fns'
import { monthIST } from '../../utils/datetime'

function formatINR(n) {
  if (n == null || Number.isNaN(n)) return '—'
  return `₹${Number(n).toLocaleString('en-IN', { minimumFractionDigits: 0, maximumFractionDigits: 0 })}`
}

function formatOT(obj) {
  if (!obj) return '0h 0m'
  return `${obj.hours || 0}h ${obj.minutes || 0}m`
}

function formatShortDate(dateStr) {
  try {
    return format(parseISO(dateStr), 'd MMM')
  } catch {
    return dateStr
  }
}

function StatBox({ label, value, color }) {
  return (
    <div style={{ textAlign: 'center', padding: 10, background: 'var(--card2)', borderRadius: 8 }}>
      <div style={{ fontSize: 18, fontWeight: 700, color: color || 'var(--text)' }}>{value}</div>
      <div style={{ fontSize: 10, color: 'var(--text-muted)', marginTop: 2 }}>{label}</div>
    </div>
  )
}

function HighlightChip({ color, children }) {
  return (
    <span style={{
      display: 'inline-block',
      padding: '3px 8px',
      borderRadius: 6,
      fontSize: 11,
      fontWeight: 600,
      background: `${color}22`,
      color,
      border: `1px solid ${color}44`,
      marginRight: 6,
      marginBottom: 4,
    }}>
      {children}
    </span>
  )
}

function PayrollEmployeeCard({ row, year, month, onSaved }) {
  const toast = useToast()
  const [open, setOpen] = useState(false)
  const [editing, setEditing] = useState(false)
  const [salaryInput, setSalaryInput] = useState(String(row.monthly_salary || ''))
  const [otH, setOtH] = useState(String(row.prev_ot_hours || 0))
  const [otM, setOtM] = useState(String(row.prev_ot_minutes || 0))
  const [saving, setSaving] = useState(false)
  const [applying, setApplying] = useState(false)

  const att = row.attendance_summary || {}
  const ot = row.overtime_details || {}
  const h = row.highlights || {}

  const saveSalary = async () => {
    const val = parseFloat(salaryInput)
    if (Number.isNaN(val) || val < 0) {
      toast('Enter a valid salary amount', 'error')
      return
    }
    setSaving(true)
    try {
      await api.setEmployeeSalary(row.emp_id, {
        monthly_salary: val,
        prev_ot_hours: parseInt(otH, 10) || 0,
        prev_ot_minutes: parseInt(otM, 10) || 0,
      })
      toast('Salary & previous OT updated', 'success')
      setEditing(false)
      onSaved()
    } catch (e) {
      toast(e.message, 'error')
    }
    setSaving(false)
  }

  const applyBalance = async () => {
    setApplying(true)
    try {
      const res = await api.applyBalanceOt(row.emp_id, year, month)
      toast(res.message || 'Balance OT saved for next month', 'success')
      onSaved()
    } catch (e) {
      toast(e.message, 'error')
    }
    setApplying(false)
  }

  return (
    <div className="card" style={{ marginBottom: 10, padding: 0, overflow: 'hidden' }}>
      <div style={{ padding: '14px 16px', cursor: 'pointer' }} onClick={() => setOpen(o => !o)}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', gap: 12 }}>
          <div style={{ flex: 1, minWidth: 0 }}>
            <p style={{ fontWeight: 600, fontSize: 15, marginBottom: 2 }}>{row.emp_name}</p>
            <p style={{ fontSize: 12, color: 'var(--text-secondary)' }}>
              {row.designation || 'Employee'} · {row.branch}
            </p>
            <div style={{ marginTop: 8, display: 'flex', flexWrap: 'wrap' }}>
              {att.holiday_days > 0 && <HighlightChip color="#6FA8FF">{att.holiday_days} holiday</HighlightChip>}
              {att.absent_days > 0 && <HighlightChip color="#FF4444">{att.absent_days} absent</HighlightChip>}
              {att.half_days > 0 && <HighlightChip color="#FFA500">{att.half_days} half-day</HighlightChip>}
              {att.late_days > 0 && <HighlightChip color="#FF8C00">{att.late_days} late</HighlightChip>}
              {ot.total_ot?.total_minutes > 0 && (
                <HighlightChip color="#00C896">OT {formatOT(ot.total_ot)}</HighlightChip>
              )}
              {att.deduction_days > 0 && (
                <HighlightChip color="#FF4444">−{att.deduction_days}d cut</HighlightChip>
              )}
            </div>
          </div>
          <div style={{ textAlign: 'right', flexShrink: 0 }}>
            {row.has_salary ? (
              <>
                <p style={{ fontSize: 18, fontWeight: 700, color: 'var(--accent)' }}>
                  {formatINR(row.final_salary ?? row.net_salary)}
                </p>
                <p style={{ fontSize: 11, color: 'var(--text-muted)' }}>final salary</p>
              </>
            ) : (
              <p style={{ fontSize: 12, color: 'var(--accent-red)' }}>No salary set</p>
            )}
          </div>
        </div>
      </div>

      {open && (
        <div style={{ padding: '0 16px 16px', borderTop: '1px solid var(--border)' }}>
          {/* Salary + previous OT edit */}
          <div style={{ paddingTop: 14, marginBottom: 14 }}>
            <label className="input-label">Monthly salary & previous OT</label>
            {editing ? (
              <>
                <div style={{ display: 'flex', gap: 8, marginBottom: 8 }}>
                  <input
                    className="input-field"
                    type="number"
                    min="0"
                    step="100"
                    value={salaryInput}
                    onChange={e => setSalaryInput(e.target.value)}
                    placeholder="Monthly ₹"
                    style={{ flex: 1 }}
                  />
                </div>
                <div style={{ display: 'flex', gap: 8, marginBottom: 8 }}>
                  <input className="input-field" type="number" min="0" value={otH} onChange={e => setOtH(e.target.value)} placeholder="Prev OT hours" style={{ flex: 1 }} />
                  <input className="input-field" type="number" min="0" max="59" value={otM} onChange={e => setOtM(e.target.value)} placeholder="Prev OT mins" style={{ flex: 1 }} />
                </div>
                <div style={{ display: 'flex', gap: 8 }}>
                  <button className="btn btn-primary" onClick={saveSalary} disabled={saving}>{saving ? '…' : 'Save'}</button>
                  <button className="btn btn-secondary" onClick={() => setEditing(false)}>Cancel</button>
                </div>
              </>
            ) : (
              <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8 }}>
                <div>
                  <span style={{ fontSize: 16, fontWeight: 600 }}>{formatINR(row.monthly_salary)}</span>
                  <span style={{ fontSize: 12, color: 'var(--text-muted)', marginLeft: 8 }}>
                    · Prev OT {row.prev_ot_hours || 0}h {row.prev_ot_minutes || 0}m
                  </span>
                </div>
                <button
                  className="btn btn-secondary"
                  style={{ padding: '6px 12px', fontSize: 12 }}
                  onClick={() => {
                    setSalaryInput(String(row.monthly_salary || ''))
                    setOtH(String(row.prev_ot_hours || 0))
                    setOtM(String(row.prev_ot_minutes || 0))
                    setEditing(true)
                  }}
                >
                  Edit
                </button>
              </div>
            )}
          </div>

          {/* 1. Attendance Summary */}
          <p style={{ fontSize: 11, fontWeight: 700, color: 'var(--text-muted)', marginBottom: 8, letterSpacing: 0.4 }}>ATTENDANCE SUMMARY</p>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(3, 1fr)', gap: 8, marginBottom: 14 }}>
            <StatBox label="Present" value={att.present_days ?? 0} color="var(--accent)" />
            <StatBox label="Absent" value={att.absent_days ?? 0} color="#FF4444" />
            <StatBox label="Half Day" value={att.half_days ?? 0} color="#FFA500" />
            <StatBox label="Late (>6m)" value={att.late_days ?? 0} color={att.late_days > 6 ? '#FF4444' : '#00C896'} />
            <StatBox label="Holidays" value={att.holiday_days ?? 0} color="#6FA8FF" />
            <StatBox label="Deduction days" value={att.deduction_days ?? 0} color={att.deduction_days > 0 ? '#FF4444' : '#00C896'} />
          </div>

          {/* 2. Overtime Details */}
          <p style={{ fontSize: 11, fontWeight: 700, color: 'var(--text-muted)', marginBottom: 8, letterSpacing: 0.4 }}>OVERTIME DETAILS</p>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(2, 1fr)', gap: 8, marginBottom: 14 }}>
            <StatBox label="Previous OT" value={formatOT(ot.previous_month_ot)} />
            <StatBox label="Current OT" value={formatOT(ot.current_month_ot)} color="#00C896" />
            <StatBox label="Total OT" value={`${formatOT(ot.total_ot)} (${ot.total_ot?.days || 0}d)`} />
            <StatBox label="Week-off OT" value={formatOT(ot.used_week_off_ot)} />
            <StatBox label="Adjustment OT used" value={`${formatOT(ot.adjustment_ot)} (${ot.adjustment_ot?.days || 0}d)`} color="#FFA500" />
            <StatBox label="Balance OT (carry)" value={formatOT(ot.balance_ot)} color="#6FA8FF" />
          </div>

          {/* Pay breakdown */}
          {row.has_salary && (
            <div className="card" style={{ padding: 12, marginBottom: 14, background: 'var(--card2)' }}>
              <p style={{ fontSize: 12, fontWeight: 600, marginBottom: 10, color: 'var(--text-secondary)' }}>PAY BREAKDOWN</p>
              <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 6, fontSize: 13 }}>
                <span>Base salary ({row.days_in_month} calendar days)</span>
                <span>{formatINR(row.gross_salary)}</span>
              </div>
              <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 6, fontSize: 13 }}>
                <span>Daily rate</span>
                <span>{formatINR(row.daily_salary)}</span>
              </div>
              {att.deduction_days > 0 && (
                <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 6, fontSize: 13, color: '#FF4444' }}>
                  <span>Deduction ({att.deduction_days} days after OT adjust)</span>
                  <span>− {formatINR(row.deduction_amount)}</span>
                </div>
              )}
              {ot.adjustment_ot?.days > 0 && (
                <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 6, fontSize: 13, color: '#00C896' }}>
                  <span>OT covered</span>
                  <span>{ot.adjustment_ot.days} day(s)</span>
                </div>
              )}
              <div style={{ borderTop: '1px solid var(--border)', marginTop: 8, paddingTop: 8, display: 'flex', justifyContent: 'space-between', fontWeight: 700, fontSize: 15 }}>
                <span>Final salary</span>
                <span style={{ color: 'var(--accent)' }}>{formatINR(row.final_salary)}</span>
              </div>
            </div>
          )}

          {/* Transparency */}
          {row.transparency_details && (
            <div style={{ marginBottom: 14, padding: 12, borderRadius: 8, background: 'rgba(255, 193, 7, 0.08)', border: '1px solid rgba(255, 193, 7, 0.25)' }}>
              <p style={{ fontSize: 12, fontWeight: 600, color: '#c9a227', marginBottom: 8 }}>Calculation transparency</p>
              {Object.values(row.transparency_details).map((line, i) => (
                <p key={i} style={{ fontSize: 11, color: 'var(--text-secondary)', marginBottom: 4, lineHeight: 1.4 }}>{line}</p>
              ))}
            </div>
          )}

          {/* Highlights */}
          {(h.holidays?.length > 0 || h.absent_dates?.length > 0 || h.late_events?.length > 0) && (
            <div style={{ marginBottom: 12 }}>
              <p style={{ fontSize: 11, fontWeight: 700, color: 'var(--text-muted)', marginBottom: 8 }}>HIGHLIGHTS</p>
              {h.holidays?.length > 0 && (
                <div style={{ marginBottom: 8, padding: 10, borderRadius: 8, background: 'rgba(111,168,255,0.08)', border: '1px solid rgba(111,168,255,0.25)' }}>
                  <p style={{ fontSize: 12, fontWeight: 600, color: '#6FA8FF', marginBottom: 4 }}>Paid holidays</p>
                  {h.holidays.map((hol, i) => (
                    <p key={i} style={{ fontSize: 12, color: 'var(--text-secondary)' }}>{formatShortDate(hol.date)} — {hol.name}</p>
                  ))}
                </div>
              )}
              {h.absent_dates?.length > 0 && (
                <div style={{ marginBottom: 8, padding: 10, borderRadius: 8, background: 'rgba(255,68,68,0.08)', border: '1px solid rgba(255,68,68,0.25)' }}>
                  <p style={{ fontSize: 12, fontWeight: 600, color: '#FF4444', marginBottom: 4 }}>Absent</p>
                  <p style={{ fontSize: 12, color: 'var(--text-secondary)' }}>{h.absent_dates.map(formatShortDate).join(' · ')}</p>
                </div>
              )}
              {h.late_events?.length > 0 && (
                <div style={{ marginBottom: 8, padding: 10, borderRadius: 8, background: 'rgba(255,165,0,0.08)', border: '1px solid rgba(255,165,0,0.25)' }}>
                  <p style={{ fontSize: 12, fontWeight: 600, color: '#FFA500', marginBottom: 4 }}>Late arrivals</p>
                  {h.late_events.map((ev, i) => (
                    <p key={i} style={{ fontSize: 12, color: 'var(--text-secondary)' }}>
                      {formatShortDate(ev.date)} — {ev.late_minutes}m {ev.buffered ? '(within 6m buffer)' : ''}
                    </p>
                  ))}
                </div>
              )}
            </div>
          )}

          {row.data_quality_issues?.length > 0 && (
            <div style={{ marginBottom: 12, padding: 10, borderRadius: 8, background: 'rgba(255,68,68,0.06)', border: '1px solid rgba(255,68,68,0.2)' }}>
              <p style={{ fontSize: 12, fontWeight: 600, color: '#FF4444', marginBottom: 4 }}>
                Data notes ({row.data_quality_score}% score)
              </p>
              {row.data_quality_issues.slice(0, 6).map((issue, i) => (
                <p key={i} style={{ fontSize: 11, color: 'var(--text-secondary)', marginBottom: 2 }}>• {issue}</p>
              ))}
            </div>
          )}

          {row.policy_applied && (
            <div style={{ marginBottom: 12, padding: 10, borderRadius: 8, background: 'var(--card2)', fontSize: 11, color: 'var(--text-secondary)' }}>
              <p style={{ fontWeight: 600, marginBottom: 4 }}>Policy v{row.policy_applied.version}</p>
              <p>{row.policy_applied.late_policy}</p>
              <p>{row.policy_applied.ot_policy}</p>
              <p>{row.policy_applied.daily_rate_policy}</p>
            </div>
          )}

          {row.has_salary && (
            <button
              className="btn btn-secondary"
              style={{ width: '100%', fontSize: 13 }}
              onClick={applyBalance}
              disabled={applying}
            >
              {applying ? 'Saving…' : `Save balance OT (${formatOT(ot.balance_ot)}) for next month`}
            </button>
          )}
        </div>
      )}
    </div>
  )
}

export default function AdminPayroll() {
  const toast = useToast()
  const [month, setMonth] = useState(monthIST())
  const [branch, setBranch] = useState('All')
  const [branches, setBranches] = useState([])
  const [data, setData] = useState(null)
  const [settings, setSettings] = useState({ late_buffer_minutes: 6, late_free_allowance: 6 })
  const [loading, setLoading] = useState(false)
  const [showSettings, setShowSettings] = useState(false)
  const [lateBuffer, setLateBuffer] = useState('6')
  const [lateFree, setLateFree] = useState('6')

  const [year, monthNum] = month.split('-').map(Number)

  const load = useCallback(async () => {
    setLoading(true)
    try {
      const [payroll, payrollSettings] = await Promise.all([
        api.getMonthlyPayroll(year, monthNum, {
          branch: branch !== 'All' ? branch : undefined,
        }),
        api.getPayrollSettings(),
      ])
      setData(payroll)
      setSettings(payrollSettings)
      setLateBuffer(String(payrollSettings.late_buffer_minutes ?? 6))
      setLateFree(String(payrollSettings.late_free_allowance ?? 6))
    } catch (e) {
      toast(e.message, 'error')
      setData(null)
    }
    setLoading(false)
  }, [year, monthNum, branch, toast])

  useEffect(() => {
    api.getSettingsBranches().then(d => setBranches([{ id: 0, name: 'All' }, ...d])).catch(() => {})
  }, [])

  useEffect(() => { load() }, [load])

  const saveSettings = async () => {
    try {
      await api.updatePayrollSettings({
        late_buffer_minutes: parseInt(lateBuffer, 10) || 6,
        late_free_allowance: parseInt(lateFree, 10) || 6,
      })
      toast('Payroll policy saved', 'success')
      setShowSettings(false)
      load()
    } catch (e) {
      toast(e.message, 'error')
    }
  }

  const summary = data?.summary
  const employees = data?.employees || []

  return (
    <div className="page">
      <div className="page-header">
        <h1 className="page-title">Salary Calculator</h1>
        <p className="page-subtitle">v3.0 · 6-min late buffer · OT offsets absences</p>
      </div>

      <div style={{ display: 'flex', gap: 8, marginBottom: 12 }}>
        <div className="input-group" style={{ flex: 1, marginBottom: 0 }}>
          <label className="input-label">Month</label>
          <input type="month" className="input-field" value={month} onChange={e => setMonth(e.target.value)} style={{ colorScheme: 'dark' }} />
        </div>
        <div className="input-group" style={{ flex: 1, marginBottom: 0 }}>
          <label className="input-label">Branch</label>
          <select className="input-field" value={branch} onChange={e => setBranch(e.target.value)}>
            {branches.map(b => <option key={b.id} value={b.name}>{b.name}</option>)}
          </select>
        </div>
      </div>

      <button
        type="button"
        className="btn btn-secondary"
        style={{ width: '100%', marginBottom: 16, fontSize: 13 }}
        onClick={() => setShowSettings(s => !s)}
      >
        {showSettings ? 'Hide' : 'Show'} policy (buffer {settings.late_buffer_minutes}m · {settings.late_free_allowance} late free)
      </button>

      {showSettings && (
        <div className="card" style={{ marginBottom: 16 }}>
          <div style={{ display: 'flex', gap: 8 }}>
            <div className="input-group" style={{ flex: 1 }}>
              <label className="input-label">Late buffer (minutes)</label>
              <input className="input-field" type="number" min="0" value={lateBuffer} onChange={e => setLateBuffer(e.target.value)} />
            </div>
            <div className="input-group" style={{ flex: 1 }}>
              <label className="input-label">Free late days / month</label>
              <input className="input-field" type="number" min="0" value={lateFree} onChange={e => setLateFree(e.target.value)} />
            </div>
          </div>
          <p style={{ fontSize: 11, color: 'var(--text-muted)', marginBottom: 12 }}>
            Daily rate = monthly ÷ calendar days. OT: 9h = 1 day, used to offset absences / late / half-days. Balance OT carries to next month.
          </p>
          <button className="btn btn-primary" onClick={saveSettings}>Save policy</button>
        </div>
      )}

      {loading && (
        <div style={{ textAlign: 'center', padding: 40 }}>
          <div className="spinner" style={{ margin: '0 auto' }} />
          <p style={{ fontSize: 13, color: 'var(--text-muted)', marginTop: 12 }}>Calculating salaries…</p>
        </div>
      )}

      {!loading && summary && (
        <>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(2, 1fr)', gap: 8, marginBottom: 16 }}>
            <div className="card" style={{ padding: 14, textAlign: 'center' }}>
              <div style={{ fontSize: 22, fontWeight: 700, color: 'var(--accent)' }}>{formatINR(summary.total_net_pay)}</div>
              <div style={{ fontSize: 11, color: 'var(--text-muted)', marginTop: 4 }}>Total final payroll</div>
            </div>
            <div className="card" style={{ padding: 14, textAlign: 'center' }}>
              <div style={{ fontSize: 22, fontWeight: 700 }}>{summary.with_salary_count}/{summary.employee_count}</div>
              <div style={{ fontSize: 11, color: 'var(--text-muted)', marginTop: 4 }}>Salaries configured</div>
            </div>
            <div className="card" style={{ padding: 14, textAlign: 'center', gridColumn: '1 / -1' }}>
              <div style={{ fontSize: 18, fontWeight: 600, color: '#FF4444' }}>− {formatINR(summary.total_deductions)}</div>
              <div style={{ fontSize: 11, color: 'var(--text-muted)', marginTop: 4 }}>Total deductions (after OT adjust)</div>
            </div>
          </div>

          {employees.map(row => (
            <PayrollEmployeeCard
              key={row.emp_id}
              row={row}
              year={year}
              month={monthNum}
              onSaved={load}
            />
          ))}
        </>
      )}
    </div>
  )
}
