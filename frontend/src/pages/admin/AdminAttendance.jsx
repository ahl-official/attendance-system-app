import React, { useState, useEffect, useCallback, useMemo } from 'react'
import { api } from '../../utils/api'
import { format, parseISO } from 'date-fns'
import { formatLocalTime, todayIST, getISTParts, parseTimestamp } from '../../utils/datetime'
import { cleanAdminDayRows } from '../../utils/attendanceClean'
import { useToast } from '../../context/ToastContext'

function isoToHm(iso) {
  const p = getISTParts(parseTimestamp(iso))
  if (!p) return ''
  return `${String(p.hour).padStart(2, '0')}:${String(p.minute).padStart(2, '0')}`
}

export default function AdminAttendance() {
  const today = todayIST()
  const [date, setDate] = useState(today)
  const [rows, setRows] = useState([])
  const [loading, setLoading] = useState(true)
  const [deptFilter, setDeptFilter] = useState('')
  const [branchFilter, setBranchFilter] = useState('')
  const [departments, setDepartments] = useState([])
  const [branches, setBranches] = useState([])
  const [showAll, setShowAll] = useState(false)
  const [editRow, setEditRow] = useState(null)
  const [editIn, setEditIn] = useState('')
  const [editOut, setEditOut] = useState('')
  const [saving, setSaving] = useState(false)
  const toast = useToast()

  useEffect(() => {
    api.getDepartments().then(setDepartments).catch(() => {})
    api.getBranches().then(setBranches).catch(() => {})
  }, [])

  const load = useCallback(async () => {
    setLoading(true)
    try {
      const params = {}
      if (deptFilter) params.department = deptFilter
      if (branchFilter) params.branch = branchFilter
      const data = await api.attendanceByDate(date, params)
      setRows(Array.isArray(data) ? data : [])
    } catch (e) {
      toast(e.message || 'Failed to load attendance', 'error')
    }
    setLoading(false)
  }, [date, deptFilter, branchFilter, toast])

  useEffect(() => { load() }, [load])

  // Auto-refresh today's attendance while admin page is open (keep light for Sheets quota)
  useEffect(() => {
    if (date !== today || editRow) return
    const interval = setInterval(load, 15000)
    return () => clearInterval(interval)
  }, [date, today, load, editRow])

  const displayRows = useMemo(() => cleanAdminDayRows(rows, { showAll }), [rows, showAll])
  const present = rows.filter(r => r.status === 'Present').length
  const absent = rows.filter(r => r.status === 'Absent').length
  const notOut = rows.filter(r => r.status === 'Not Punched Out').length
  const weekOff = rows.filter(r => r.status === 'Week Off').length
  const totalOT = rows.reduce((sum, r) => sum + (r.overtime_hours || 0), 0)
  const hiddenCount = rows.length - displayRows.length

  const formatTime = (iso) => formatLocalTime(iso)

  const openEdit = (row) => {
    setEditRow(row)
    setEditIn(isoToHm(row.punch_in))
    setEditOut(isoToHm(row.punch_out))
  }

  const closeEdit = () => {
    if (saving) return
    setEditRow(null)
    setEditIn('')
    setEditOut('')
  }

  const saveEdit = async ({ clearIn = false, clearOut = false } = {}) => {
    if (!editRow) return
    const payload = { emp_id: editRow.id, date }
    const hadIn = Boolean(editRow.punch_in)
    const hadOut = Boolean(editRow.punch_out)

    if (clearIn) {
      payload.clear_in = true
    } else if (editIn) {
      payload.punch_in = editIn
    } else if (hadIn) {
      payload.clear_in = true
    }

    if (clearOut) {
      payload.clear_out = true
    } else if (editOut) {
      payload.punch_out = editOut
    } else if (hadOut) {
      payload.clear_out = true
    }

    if (!payload.clear_in && payload.punch_in == null && !payload.clear_out && payload.punch_out == null) {
      toast('Set an IN or OUT time first', 'error')
      return
    }

    setSaving(true)
    try {
      await api.adminSetDayAttendance(payload)
      toast('Attendance updated', 'success')
      setEditRow(null)
      setEditIn('')
      setEditOut('')
      await load()
    } catch (e) {
      toast(e.message || 'Failed to save', 'error')
    }
    setSaving(false)
  }

  return (
    <div className="screen-content fade-in">
      <div className="page-header">
        <h1 className="page-title">Attendance</h1>
        <p className="page-subtitle">{format(parseISO(date), 'EEEE, d MMMM yyyy')}</p>
      </div>

      {/* Date picker */}
      <input
        type="date"
        className="input-field mb-16"
        value={date}
        max={today}
        onChange={e => setDate(e.target.value)}
        style={{ colorScheme: 'dark' }}
      />

      {/* Filters */}
      <div style={{ display: 'flex', gap: 8, marginBottom: 16 }}>
        <select className="input-field" value={deptFilter} onChange={e => setDeptFilter(e.target.value)} style={{ flex: 1 }}>
          <option value="">All Depts</option>
          {departments.map(d => <option key={d.id} value={d.name}>{d.name}</option>)}
        </select>
        <select className="input-field" value={branchFilter} onChange={e => setBranchFilter(e.target.value)} style={{ flex: 1 }}>
          <option value="">All Branches</option>
          {branches.map(b => <option key={b.id} value={b.name}>{b.name}</option>)}
        </select>
      </div>

      <div className="card mb-16" style={{ padding: 12 }}>
        <p style={{ fontSize: 13, fontWeight: 600, marginBottom: 6 }}>Import AiFace scanner CSV</p>
        <p style={{ fontSize: 11, color: 'var(--text-secondary)', marginBottom: 10 }}>
          From AiFace software: Report → Log Info → Save logs as CSV
        </p>
        <input
          type="file"
          accept=".csv,text/csv"
          onChange={async (e) => {
            const file = e.target.files?.[0]
            if (!file) return
            try {
              const text = await file.text()
              const result = await api.importScannerCsvAdmin(text)
              toast(`Imported ${result.count} scan${result.count === 1 ? '' : 's'} to Google Sheet`, 'success')
              load()
            } catch (err) {
              toast(err.message, 'error')
            }
            e.target.value = ''
          }}
        />
      </div>

      {/* Summary */}
      <div className="summary-strip mb-16">
        <div className="summary-tile">
          <div className="count text-accent">{present}</div>
          <div className="label">Present</div>
        </div>
        <div className="summary-tile">
          <div className="count text-danger">{absent}</div>
          <div className="label">Absent</div>
        </div>
        <div className="summary-tile">
          <div className="count" style={{ color: '#FFA500' }}>{notOut}</div>
          <div className="label">Active</div>
        </div>
        <div className="summary-tile">
          <div className="count">{rows.length}</div>
          <div className="label">Total</div>
        </div>
        {weekOff > 0 && (
          <div className="summary-tile">
            <div className="count" style={{ color: 'var(--text-muted)' }}>{weekOff}</div>
            <div className="label">Week Off</div>
          </div>
        )}
        {totalOT > 0 && (
          <div className="summary-tile">
            <div className="count" style={{ color: '#FFA500' }}>{totalOT.toFixed(1)}</div>
            <div className="label">OT Hrs</div>
          </div>
        )}
      </div>

      {loading ? (
        <div style={{ textAlign: 'center', padding: 40 }}>
          <div className="spinner" style={{ margin: '0 auto' }} />
        </div>
      ) : displayRows.length === 0 ? (
        <div className="empty-state">
          <p>{rows.length ? 'No punches for this date' : 'No data for this date'}</p>
          {hiddenCount > 0 && (
            <button
              type="button"
              onClick={() => setShowAll(true)}
              style={{ marginTop: 12, color: 'var(--accent)', fontSize: 13, fontWeight: 600 }}
            >
              Show {hiddenCount} absent / week-off
            </button>
          )}
        </div>
      ) : (
        <div>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 10 }}>
            <p style={{ fontSize: 12, color: 'var(--text-muted)' }}>
              Showing {displayRows.length} of {rows.length} · first in / last out · tap Edit to change
            </p>
            <button
              type="button"
              onClick={() => setShowAll((v) => !v)}
              style={{ fontSize: 12, fontWeight: 600, color: 'var(--accent)' }}
            >
              {showAll ? 'Hide absent / week-off' : `Show all (${hiddenCount} hidden)`}
            </button>
          </div>
          {displayRows.map(row => {
            const initials = row.name.split(' ').map(w => w[0]).join('').toUpperCase().slice(0, 2)
            const statusColor = row.status === 'Present' ? 'var(--accent)' : row.status === 'Absent' ? 'var(--accent-red)' : row.status === 'Holiday' ? '#6FA8FF' : row.status === 'Week Off' ? 'var(--text-muted)' : '#FFA500'
            return (
              <div key={row.id} className="card" style={{ padding: 14, marginBottom: 8 }}>
                <div style={{ display: 'flex', alignItems: 'center', gap: 12, marginBottom: 8 }}>
                  <div className="avatar avatar-sm">{initials}</div>
                  <div style={{ flex: 1, minWidth: 0 }}>
                    <p style={{ fontWeight: 600, fontSize: 14 }}>{row.name}</p>
                    <p style={{ fontSize: 11, color: 'var(--text-secondary)' }}>
                      {row.designation || '--'} · {row.department_name || '--'}
                      {row.punch_source === 'scanner' && (
                        <span style={{ marginLeft: 6, color: 'var(--accent)', fontWeight: 600 }}>· Scanner</span>
                      )}
                      {row.punch_source === 'admin' && (
                        <span style={{ marginLeft: 6, color: '#6FA8FF', fontWeight: 600 }}>· Manual</span>
                      )}
                    </p>
                  </div>
                  <button
                    type="button"
                    onClick={() => openEdit(row)}
                    style={{
                      fontSize: 12, fontWeight: 700, color: 'var(--accent)',
                      background: 'var(--accent)22', padding: '6px 10px', borderRadius: 6,
                      border: 'none', cursor: 'pointer',
                    }}
                  >
                    Edit
                  </button>
                  <span style={{
                    fontSize: 11, fontWeight: 700, color: statusColor,
                    background: `${statusColor}22`, padding: '3px 8px', borderRadius: 4
                  }}>{row.status}</span>
                </div>

                {(row.punch_in || row.punch_out) && (
                  <div style={{ display: 'flex', gap: 8, paddingTop: 8, borderTop: '1px solid var(--border)' }}>
                    <div style={{ flex: 1, textAlign: 'center' }}>
                      <p style={{ fontSize: 10, color: 'var(--text-secondary)', marginBottom: 2 }}>IN</p>
                      <p style={{ fontSize: 13, fontWeight: 600, color: 'var(--accent)' }}>{formatTime(row.punch_in)}</p>
                    </div>
                    <div style={{ width: 1, background: 'var(--border)' }} />
                    <div style={{ flex: 1, textAlign: 'center' }}>
                      <p style={{ fontSize: 10, color: 'var(--text-secondary)', marginBottom: 2 }}>OUT</p>
                      <p style={{ fontSize: 13, fontWeight: 600, color: 'var(--accent-red)' }}>{formatTime(row.punch_out)}</p>
                    </div>
                    {row.hours_worked != null && (
                      <>
                        <div style={{ width: 1, background: 'var(--border)' }} />
                        <div style={{ flex: 1, textAlign: 'center' }}>
                          <p style={{ fontSize: 10, color: 'var(--text-secondary)', marginBottom: 2 }}>HRS</p>
                          <p style={{ fontSize: 13, fontWeight: 600 }}>{row.hours_worked}h</p>
                        </div>
                      </>
                    )}
                    {row.overtime_hours > 0 && (
                      <>
                        <div style={{ width: 1, background: 'var(--border)' }} />
                        <div style={{ flex: 1, textAlign: 'center' }}>
                          <p style={{ fontSize: 10, color: '#FFA500', marginBottom: 2 }}>OT</p>
                          <p style={{ fontSize: 13, fontWeight: 600, color: '#FFA500' }}>{row.overtime_hours}h</p>
                        </div>
                      </>
                    )}
                    {row.is_late && (
                      <>
                        <div style={{ width: 1, background: 'var(--border)' }} />
                        <div style={{ flex: 1, textAlign: 'center' }}>
                          <p style={{ fontSize: 10, color: row.half_day_deduction ? 'var(--accent-red)' : '#FFA500', marginBottom: 2 }}>LATE</p>
                          <p style={{ fontSize: 13, fontWeight: 600, color: row.half_day_deduction ? 'var(--accent-red)' : '#FFA500' }}>
                            {row.late_minutes}m{row.half_day_deduction ? ' ½' : row.late_forgiven ? '*' : ''}
                          </p>
                        </div>
                      </>
                    )}
                  </div>
                )}
              </div>
            )
          })}
        </div>
      )}

      {editRow && (
        <div className="modal-overlay" onClick={closeEdit}>
          <div className="modal" onClick={(e) => e.stopPropagation()}>
            <div className="modal-handle" />
            <h2 className="modal-title">Edit punches</h2>
            <p style={{ fontSize: 13, color: 'var(--text-secondary)', marginBottom: 16 }}>
              {editRow.name} · {format(parseISO(date), 'd MMM yyyy')}
            </p>
            <p style={{ fontSize: 12, color: 'var(--text-muted)', marginBottom: 14 }}>
              Saving replaces that day’s IN and/or OUT with your times (marked Manual).
            </p>

            <label style={{ display: 'block', fontSize: 12, fontWeight: 600, marginBottom: 6 }}>Punch in</label>
            <div style={{ display: 'flex', gap: 8, marginBottom: 14 }}>
              <input
                type="time"
                className="input-field"
                value={editIn}
                onChange={(e) => setEditIn(e.target.value)}
                style={{ flex: 1, colorScheme: 'dark' }}
              />
              <button
                type="button"
                disabled={saving || !editIn}
                onClick={() => setEditIn('')}
                style={{
                  padding: '0 12px', fontSize: 12, fontWeight: 600,
                  color: 'var(--accent-red)', background: 'transparent',
                  border: '1px solid var(--border)', borderRadius: 8, cursor: 'pointer',
                }}
              >
                Clear
              </button>
            </div>

            <label style={{ display: 'block', fontSize: 12, fontWeight: 600, marginBottom: 6 }}>Punch out</label>
            <div style={{ display: 'flex', gap: 8, marginBottom: 20 }}>
              <input
                type="time"
                className="input-field"
                value={editOut}
                onChange={(e) => setEditOut(e.target.value)}
                style={{ flex: 1, colorScheme: 'dark' }}
              />
              <button
                type="button"
                disabled={saving || !editOut}
                onClick={() => setEditOut('')}
                style={{
                  padding: '0 12px', fontSize: 12, fontWeight: 600,
                  color: 'var(--accent-red)', background: 'transparent',
                  border: '1px solid var(--border)', borderRadius: 8, cursor: 'pointer',
                }}
              >
                Clear
              </button>
            </div>

            <div style={{ display: 'flex', gap: 10 }}>
              <button
                type="button"
                className="btn-secondary"
                onClick={closeEdit}
                disabled={saving}
                style={{ flex: 1 }}
              >
                Cancel
              </button>
              <button
                type="button"
                className="btn-primary"
                onClick={() => saveEdit()}
                disabled={saving}
                style={{ flex: 1 }}
              >
                {saving ? 'Saving…' : 'Save'}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
