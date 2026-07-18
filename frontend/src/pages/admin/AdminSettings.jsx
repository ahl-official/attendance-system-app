import React, { useState, useEffect } from 'react'
import { api } from '../../utils/api'
import { useToast } from '../../context/ToastContext'
import { useAuth } from '../../context/AuthContext'
import { todayIST } from '../../utils/datetime'
import HolidayManager from './HolidayManager'

const DAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun']

function Section({ title, children, defaultOpen = false }) {
  const [open, setOpen] = useState(defaultOpen)
  return (
    <div className="card" style={{ padding: 0, marginBottom: 12 }}>
      <div className="expandable-header" style={{ padding: '14px 16px' }} onClick={() => setOpen(o => !o)}>
        <p style={{ fontWeight: 600, fontSize: 15 }}>{title}</p>
        <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="var(--text-secondary)" strokeWidth="2.5" strokeLinecap="round"
          style={{ transform: open ? 'rotate(180deg)' : 'none', transition: '0.2s' }}>
          <polyline points="6,9 12,15 18,9"/>
        </svg>
      </div>
      {open && (
        <div style={{ padding: '0 16px 16px', borderTop: '1px solid var(--border)' }}>
          {children}
        </div>
      )}
    </div>
  )
}

function CompanySettings() {
  const toast = useToast()
  const [form, setForm] = useState({ company_name: '', address: '', gstin: '' })
  const [loading, setLoading] = useState(false)

  useEffect(() => {
    api.getCompanySettings().then(d => setForm({ company_name: d.company_name || '', address: d.address || '', gstin: d.gstin || '' })).catch(() => {})
  }, [])

  const save = async () => {
    setLoading(true)
    try {
      await api.updateCompanySettings(form)
      toast('Company settings saved', 'success')
    } catch (e) { toast(e.message, 'error') }
    setLoading(false)
  }

  return (
    <div style={{ paddingTop: 16 }}>
      {[{ key: 'company_name', label: 'Company Name' }, { key: 'address', label: 'Address' }, { key: 'gstin', label: 'GSTIN' }].map(f => (
        <div className="input-group" key={f.key}>
          <label className="input-label">{f.label}</label>
          <input className="input-field" value={form[f.key]} onChange={e => setForm(p => ({ ...p, [f.key]: e.target.value }))} />
        </div>
      ))}
      <button className="btn btn-primary" onClick={save} disabled={loading} style={{ marginTop: 4 }}>
        {loading ? <div className="spinner" style={{ borderTopColor: '#000', borderColor: 'rgba(0,0,0,0.2)' }} /> : 'Save'}
      </button>
    </div>
  )
}

function GeofenceSettings() {
  const toast = useToast()
  const [form, setForm] = useState({ office_lat: '', office_lng: '', radius_meters: 100, wifi_ip: '', wifi_lock_enabled: 0 })
  const [loading, setLoading] = useState(false)
  const [locating, setLocating] = useState(false)
  const [detectingIp, setDetectingIp] = useState(false)

  useEffect(() => {
    api.getCompanySettings().then(d => setForm({
      office_lat: d.office_lat || '',
      office_lng: d.office_lng || '',
      radius_meters: d.radius_meters || 100,
      wifi_ip: d.wifi_ip || '',
      wifi_lock_enabled: d.wifi_lock_enabled || 0
    })).catch(() => {})
  }, [])

  const useDetectedIp = async () => {
    setDetectingIp(true)
    try {
      const { ip } = await api.getDetectedIp()
      if (!ip) {
        toast('Could not detect your public IP', 'error')
        return
      }
      setForm(p => ({ ...p, wifi_ip: ip, wifi_lock_enabled: 1 }))
      toast(`Office IP set to ${ip}`, 'success')
    } catch (e) {
      toast(e.message, 'error')
    }
    setDetectingIp(false)
  }

  const useMyLocation = () => {
    if (!navigator.geolocation) {
      toast('Geolocation not supported on this device', 'error')
      return
    }
    setLocating(true)
    navigator.geolocation.getCurrentPosition(
      (pos) => {
        setForm(p => ({
          ...p,
          office_lat: pos.coords.latitude.toFixed(6),
          office_lng: pos.coords.longitude.toFixed(6),
        }))
        toast('Office location set to your current GPS position', 'success')
        setLocating(false)
      },
      () => {
        toast('Could not get your location. Allow location access and try again.', 'error')
        setLocating(false)
      },
      { enableHighAccuracy: true, timeout: 20000, maximumAge: 0 }
    )
  }

  const save = async () => {
    setLoading(true)
    try {
      await api.updateCompanySettings({
        ...form,
        office_lat: parseFloat(form.office_lat),
        office_lng: parseFloat(form.office_lng),
        radius_meters: parseInt(form.radius_meters)
      })
      toast('Geofence settings saved', 'success')
    } catch (e) { toast(e.message, 'error') }
    setLoading(false)
  }

  return (
    <div style={{ paddingTop: 16 }}>
      <p style={{ fontSize: 12, color: 'var(--text-secondary)', marginBottom: 12 }}>
        Company-wide defaults. Branch-specific rules (above) override these for punch and attendance.
      </p>
      <button
        type="button"
        className="btn btn-secondary"
        onClick={useMyLocation}
        disabled={locating}
        style={{ width: '100%', marginBottom: 16 }}
      >
        {locating ? 'Getting GPS location...' : 'Set office to my current location'}
      </button>
      <div style={{ display: 'flex', gap: 8 }}>
        <div className="input-group" style={{ flex: 1 }}>
          <label className="input-label">Latitude</label>
          <input className="input-field" type="number" step="any" value={form.office_lat} onChange={e => setForm(p => ({ ...p, office_lat: e.target.value }))} placeholder="19.0760" />
        </div>
        <div className="input-group" style={{ flex: 1 }}>
          <label className="input-label">Longitude</label>
          <input className="input-field" type="number" step="any" value={form.office_lng} onChange={e => setForm(p => ({ ...p, office_lng: e.target.value }))} placeholder="72.8777" />
        </div>
      </div>
      <div className="input-group">
        <label className="input-label">Radius (meters)</label>
        <input className="input-field" type="number" value={form.radius_meters} onChange={e => setForm(p => ({ ...p, radius_meters: e.target.value }))} />
      </div>
      <div className="divider" />
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 12 }}>
        <div>
          <p style={{ fontSize: 14, fontWeight: 500 }}>WiFi IP Lock</p>
          <p style={{ fontSize: 12, color: 'var(--text-secondary)' }}>Only allow punch from office WiFi</p>
        </div>
        <label className="switch">
          <input type="checkbox" checked={!!form.wifi_lock_enabled} onChange={e => setForm(p => ({ ...p, wifi_lock_enabled: e.target.checked ? 1 : 0 }))} />
          <span className="slider" />
        </label>
      </div>
      {!!form.wifi_lock_enabled && (
        <div className="input-group">
          <label className="input-label">Office public IP or DDNS hostname</label>
          <input
            className="input-field"
            value={form.wifi_ip}
            onChange={e => setForm(p => ({ ...p, wifi_ip: e.target.value }))}
            placeholder="203.0.113.5 or office.ddns.net"
          />
          <p style={{ fontSize: 11, color: 'var(--text-muted)', marginTop: 6 }}>
            Static IP: enter the fixed public IP from your ISP. Dynamic IP: use a DDNS hostname (No-IP, DuckDNS) — it resolves automatically on each punch.
            Multiple IPs: separate with commas.
          </p>
          <button
            type="button"
            className="btn btn-secondary"
            onClick={useDetectedIp}
            disabled={detectingIp}
            style={{ width: '100%', marginTop: 10 }}
          >
            {detectingIp ? 'Detecting IP...' : 'Use my current public IP (at office WiFi)'}
          </button>
        </div>
      )}
      <button className="btn btn-primary" onClick={save} disabled={loading}>
        {loading ? <div className="spinner" style={{ borderTopColor: '#000', borderColor: 'rgba(0,0,0,0.2)' }} /> : 'Save Geofence'}
      </button>
    </div>
  )
}

function WorkingHours() {
  const toast = useToast()
  const [form, setForm] = useState({ shift_start: '09:00', shift_end: '18:00', standard_shift_hours: '9', working_days: ['Mon','Tue','Wed','Thu','Fri','Sat'] })
  const [loading, setLoading] = useState(false)

  useEffect(() => {
    api.getCompanySettings().then(d => setForm({
      shift_start: d.shift_start || '09:00',
      shift_end: d.shift_end || '18:00',
      standard_shift_hours: d.standard_shift_hours || '9',
      working_days: Array.isArray(d.working_days) ? d.working_days : ['Mon','Tue','Wed','Thu','Fri','Sat']
    })).catch(() => {})
  }, [])

  const toggleDay = (day) => {
    setForm(p => ({
      ...p,
      working_days: p.working_days.includes(day)
        ? p.working_days.filter(d => d !== day)
        : [...p.working_days, day]
    }))
  }

  const save = async () => {
    setLoading(true)
    try {
      await api.updateCompanySettings({
        ...form,
        standard_shift_hours: parseFloat(form.standard_shift_hours || 9),
      })
      toast('Working hours saved', 'success')
    } catch (e) { toast(e.message, 'error') }
    setLoading(false)
  }

  return (
    <div style={{ paddingTop: 16 }}>
      <div style={{ display: 'flex', gap: 8 }}>
        <div className="input-group" style={{ flex: 1 }}>
          <label className="input-label">Shift Start</label>
          <input className="input-field" type="time" value={form.shift_start} onChange={e => setForm(p => ({ ...p, shift_start: e.target.value }))} style={{ colorScheme: 'dark' }} />
        </div>
        <div className="input-group" style={{ flex: 1 }}>
          <label className="input-label">Shift End</label>
          <input className="input-field" type="time" value={form.shift_end} onChange={e => setForm(p => ({ ...p, shift_end: e.target.value }))} style={{ colorScheme: 'dark' }} />
        </div>
      </div>
      <div className="input-group">
        <label className="input-label">Working Days</label>
        <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
          {DAYS.map(day => (
            <button
              key={day}
              onClick={() => toggleDay(day)}
              style={{
                padding: '8px 12px', borderRadius: 8, fontSize: 13, fontWeight: 600,
                background: form.working_days.includes(day) ? 'var(--accent-dim)' : 'var(--card2)',
                border: `1px solid ${form.working_days.includes(day) ? 'var(--accent)' : 'var(--border)'}`,
                color: form.working_days.includes(day) ? 'var(--accent)' : 'var(--text-secondary)'
              }}
            >{day}</button>
          ))}
        </div>
      </div>
      <div className="input-group">
        <label className="input-label">Standard Shift Hours</label>
        <input className="input-field" type="number" step="0.5" min="1" max="24" value={form.standard_shift_hours}
          onChange={e => setForm(p => ({ ...p, standard_shift_hours: e.target.value }))} />
        <p style={{ fontSize: 11, color: 'var(--text-muted)', marginTop: 4 }}>Overtime = hours worked above this (default 9h, Mon–Sat)</p>
      </div>
      <button className="btn btn-primary" onClick={save} disabled={loading}>
        {loading ? <div className="spinner" style={{ borderTopColor: '#000', borderColor: 'rgba(0,0,0,0.2)' }} /> : 'Save Working Hours'}
      </button>
    </div>
  )
}

function BranchRulesManager() {
  const toast = useToast()
  const DAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun']
  const [branches, setBranches] = useState([])
  const [expanded, setExpanded] = useState(null)
  const [forms, setForms] = useState({})
  const [loading, setLoading] = useState({})
  const [newName, setNewName] = useState('')

  const load = () => api.getSettingsBranches().then(list => {
    setBranches(list)
    const next = {}
    for (const b of list) {
      next[b.id] = {
        office_lat: b.office_lat || '',
        office_lng: b.office_lng || '',
        radius_meters: b.radius_meters || 100,
        shift_start: b.shift_start || '09:00',
        shift_end: b.shift_end || '18:00',
        standard_shift_hours: b.standard_shift_hours || '9',
        working_days: Array.isArray(b.working_days) ? b.working_days : ['Mon','Tue','Wed','Thu','Fri','Sat'],
        wifi_ip: b.wifi_ip || '',
        wifi_lock_enabled: b.wifi_lock_enabled || 0,
        late_policy_type: b.late_policy_type || (b.name?.toLowerCase() === 'salon' ? 'salon' : 'office'),
        late_grace_minutes: b.late_grace_minutes ?? (b.name?.toLowerCase() === 'salon' ? 0 : 15),
        late_monthly_allowance: b.late_monthly_allowance ?? (b.name?.toLowerCase() === 'salon' ? 0 : 6),
      }
    }
    setForms(next)
  }).catch(() => {})

  useEffect(() => { load() }, [])

  const toggleDay = (branchId, day) => {
    setForms(p => ({
      ...p,
      [branchId]: {
        ...p[branchId],
        working_days: p[branchId].working_days.includes(day)
          ? p[branchId].working_days.filter(d => d !== day)
          : [...p[branchId].working_days, day],
      },
    }))
  }

  const save = async (branchId) => {
    const form = forms[branchId]
    if (!form) return
    setLoading(p => ({ ...p, [branchId]: true }))
    try {
      await api.updateBranchRules(branchId, {
        ...form,
        office_lat: parseFloat(form.office_lat),
        office_lng: parseFloat(form.office_lng),
        radius_meters: parseInt(form.radius_meters, 10),
        standard_shift_hours: parseFloat(form.standard_shift_hours || 9),
        wifi_lock_enabled: form.wifi_lock_enabled ? 1 : 0,
        late_grace_minutes: parseInt(form.late_grace_minutes, 10),
        late_monthly_allowance: parseInt(form.late_monthly_allowance, 10),
      })
      toast('Branch rules saved', 'success')
      load()
    } catch (e) { toast(e.message, 'error') }
    setLoading(p => ({ ...p, [branchId]: false }))
  }

  const handleAdd = async () => {
    if (!newName.trim()) return
    try {
      await api.addBranch(newName.trim())
      setNewName('')
      toast('Branch added', 'success')
      load()
    } catch (e) { toast(e.message, 'error') }
  }

  const handleDelete = async (id) => {
    try {
      await api.deleteBranch(id)
      toast('Branch deleted', 'success')
      load()
    } catch (e) { toast(e.message, 'error') }
  }

  return (
    <div style={{ paddingTop: 16 }}>
      <p style={{ fontSize: 12, color: 'var(--text-secondary)', marginBottom: 12 }}>
        Each branch has its own geofence, shift hours, and working days. Employees use rules from their assigned branch.
      </p>
      {branches.map(b => {
        const form = forms[b.id]
        const open = expanded === b.id
        if (!form) return null
        return (
          <div key={b.id} className="card" style={{ marginBottom: 10, padding: 0 }}>
            <div
              className="expandable-header"
              style={{ padding: '12px 14px' }}
              onClick={() => setExpanded(open ? null : b.id)}
            >
              <div>
                <p style={{ fontWeight: 600, fontSize: 15 }}>{b.name}</p>
                <p style={{ fontSize: 11, color: 'var(--text-muted)', marginTop: 2 }}>
                  {form.shift_start}–{form.shift_end} · {form.working_days?.length || 0} days/week · {form.late_policy_type === 'salon' ? 'Salon late policy' : `Office ${form.late_grace_minutes}m grace`}
                </p>
              </div>
              <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="var(--text-secondary)" strokeWidth="2.5" strokeLinecap="round"
                style={{ transform: open ? 'rotate(180deg)' : 'none', transition: '0.2s' }}>
                <polyline points="6,9 12,15 18,9"/>
              </svg>
            </div>
            {open && (
              <div style={{ padding: '0 14px 14px', borderTop: '1px solid var(--border)' }}>
                <div style={{ display: 'flex', gap: 8, marginTop: 12 }}>
                  <div className="input-group" style={{ flex: 1, marginBottom: 0 }}>
                    <label className="input-label">Latitude</label>
                    <input className="input-field" type="number" step="any" value={form.office_lat}
                      onChange={e => setForms(p => ({ ...p, [b.id]: { ...p[b.id], office_lat: e.target.value } }))} />
                  </div>
                  <div className="input-group" style={{ flex: 1, marginBottom: 0 }}>
                    <label className="input-label">Longitude</label>
                    <input className="input-field" type="number" step="any" value={form.office_lng}
                      onChange={e => setForms(p => ({ ...p, [b.id]: { ...p[b.id], office_lng: e.target.value } }))} />
                  </div>
                </div>
                <div className="input-group">
                  <label className="input-label">Geofence Radius (m)</label>
                  <input className="input-field" type="number" value={form.radius_meters}
                    onChange={e => setForms(p => ({ ...p, [b.id]: { ...p[b.id], radius_meters: e.target.value } }))} />
                </div>
                <div style={{ display: 'flex', gap: 8 }}>
                  <div className="input-group" style={{ flex: 1 }}>
                    <label className="input-label">Shift Start</label>
                    <input className="input-field" type="time" value={form.shift_start} style={{ colorScheme: 'dark' }}
                      onChange={e => setForms(p => ({ ...p, [b.id]: { ...p[b.id], shift_start: e.target.value } }))} />
                  </div>
                  <div className="input-group" style={{ flex: 1 }}>
                    <label className="input-label">Shift End</label>
                    <input className="input-field" type="time" value={form.shift_end} style={{ colorScheme: 'dark' }}
                      onChange={e => setForms(p => ({ ...p, [b.id]: { ...p[b.id], shift_end: e.target.value } }))} />
                  </div>
                </div>
                <div className="input-group">
                  <label className="input-label">Standard Shift Hours</label>
                  <input className="input-field" type="number" step="0.5" min="1" max="24" value={form.standard_shift_hours}
                    onChange={e => setForms(p => ({ ...p, [b.id]: { ...p[b.id], standard_shift_hours: e.target.value } }))} />
                </div>
                <div className="input-group">
                  <label className="input-label">Late Policy</label>
                  <select className="input-field" value={form.late_policy_type}
                    onChange={e => {
                      const type = e.target.value
                      setForms(p => ({
                        ...p,
                        [b.id]: {
                          ...p[b.id],
                          late_policy_type: type,
                          late_grace_minutes: type === 'salon' ? 0 : 15,
                          late_monthly_allowance: type === 'salon' ? 0 : 6,
                        },
                      }))
                    }}>
                    <option value="office">Office — 15min grace, 6/10 late days/month forgiven</option>
                    <option value="salon">Salon — half-day only if over 1 hour late</option>
                  </select>
                </div>
                {form.late_policy_type === 'office' && (
                  <div style={{ display: 'flex', gap: 8 }}>
                    <div className="input-group" style={{ flex: 1 }}>
                      <label className="input-label">Grace (minutes)</label>
                      <input className="input-field" type="number" min="0" value={form.late_grace_minutes}
                        onChange={e => setForms(p => ({ ...p, [b.id]: { ...p[b.id], late_grace_minutes: e.target.value } }))} />
                    </div>
                    <div className="input-group" style={{ flex: 1 }}>
                      <label className="input-label">Monthly allowance</label>
                      <input className="input-field" type="number" min="0" value={form.late_monthly_allowance}
                        onChange={e => setForms(p => ({ ...p, [b.id]: { ...p[b.id], late_monthly_allowance: e.target.value } }))} />
                    </div>
                  </div>
                )}
                <div className="input-group">
                  <label className="input-label">Working Days</label>
                  <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
                    {DAYS.map(day => (
                      <button key={day} type="button" onClick={() => toggleDay(b.id, day)}
                        style={{
                          padding: '6px 10px', borderRadius: 8, fontSize: 12, fontWeight: 600,
                          background: form.working_days.includes(day) ? 'var(--accent-dim)' : 'var(--card2)',
                          border: `1px solid ${form.working_days.includes(day) ? 'var(--accent)' : 'var(--border)'}`,
                          color: form.working_days.includes(day) ? 'var(--accent)' : 'var(--text-secondary)',
                        }}>{day}</button>
                    ))}
                  </div>
                </div>
                <div className="divider" style={{ margin: '12px 0' }} />
                <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 10 }}>
                  <div>
                    <p style={{ fontSize: 13, fontWeight: 500 }}>WiFi IP lock</p>
                    <p style={{ fontSize: 11, color: 'var(--text-secondary)' }}>Only punch from office network</p>
                  </div>
                  <label className="switch">
                    <input
                      type="checkbox"
                      checked={!!form.wifi_lock_enabled}
                      onChange={e => setForms(p => ({ ...p, [b.id]: { ...p[b.id], wifi_lock_enabled: e.target.checked ? 1 : 0 } }))}
                    />
                    <span className="slider" />
                  </label>
                </div>
                {!!form.wifi_lock_enabled && (
                  <div className="input-group">
                    <label className="input-label">Public IP or DDNS hostname</label>
                    <input
                      className="input-field"
                      value={form.wifi_ip}
                      onChange={e => setForms(p => ({ ...p, [b.id]: { ...p[b.id], wifi_ip: e.target.value } }))}
                      placeholder="203.0.113.5 or salon.ddns.net"
                    />
                    <button
                      type="button"
                      className="btn btn-secondary"
                      style={{ width: '100%', marginTop: 8 }}
                      onClick={async () => {
                        try {
                          const { ip } = await api.getDetectedIp()
                          if (!ip) { toast('Could not detect IP', 'error'); return }
                          setForms(p => ({ ...p, [b.id]: { ...p[b.id], wifi_ip: ip, wifi_lock_enabled: 1 } }))
                          toast(`IP ${ip} set for ${b.name}`, 'success')
                        } catch (e) { toast(e.message, 'error') }
                      }}
                    >
                      Use my current public IP
                    </button>
                  </div>
                )}
                <div style={{ display: 'flex', gap: 8, marginTop: 8 }}>
                  <button className="btn btn-primary" style={{ flex: 1 }} onClick={() => save(b.id)} disabled={loading[b.id]}>
                    {loading[b.id] ? 'Saving...' : 'Save Rules'}
                  </button>
                  <button onClick={() => handleDelete(b.id)} style={{ color: 'var(--accent-red)', padding: '0 12px' }} title="Delete branch">
                    <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round">
                      <line x1="18" y1="6" x2="6" y2="18"/><line x1="6" y1="6" x2="18" y2="18"/>
                    </svg>
                  </button>
                </div>
              </div>
            )}
          </div>
        )
      })}
      <div style={{ display: 'flex', gap: 8, marginTop: 8 }}>
        <input className="input-field" value={newName} onChange={e => setNewName(e.target.value)} placeholder="New branch name..." style={{ flex: 1 }}
          onKeyDown={e => e.key === 'Enter' && handleAdd()} />
        <button onClick={handleAdd} disabled={!newName.trim()}
          style={{ padding: '0 16px', background: 'var(--accent)', borderRadius: 8, color: '#000', fontWeight: 700, fontSize: 20, flexShrink: 0, height: 48 }}>
          +
        </button>
      </div>
    </div>
  )
}

function ListManager({ title, getItems, addItem, deleteItem }) {
  const [items, setItems] = useState([])
  const [input, setInput] = useState('')
  const [loading, setLoading] = useState(false)
  const toast = useToast()

  useEffect(() => { getItems().then(setItems).catch(() => {}) }, [])

  const handleAdd = async () => {
    if (!input.trim()) return
    setLoading(true)
    try {
      const newItem = await addItem(input.trim())
      setItems(prev => [...prev, newItem])
      setInput('')
      toast(`${title} added`, 'success')
    } catch (e) { toast(e.message, 'error') }
    setLoading(false)
  }

  const handleDelete = async (id) => {
    try {
      await deleteItem(id)
      setItems(prev => prev.filter(i => i.id !== id))
      toast('Deleted', 'success')
    } catch (e) { toast(e.message, 'error') }
  }

  return (
    <div style={{ paddingTop: 16 }}>
      <div style={{ display: 'flex', gap: 8, marginBottom: 12 }}>
        <input className="input-field" value={input} onChange={e => setInput(e.target.value)} placeholder={`Add ${title.toLowerCase()}...`}
          onKeyDown={e => e.key === 'Enter' && handleAdd()} style={{ flex: 1 }} />
        <button onClick={handleAdd} disabled={loading || !input.trim()}
          style={{ padding: '0 16px', background: 'var(--accent)', borderRadius: 8, color: '#000', fontWeight: 700, fontSize: 20, flexShrink: 0, height: 48 }}>
          +
        </button>
      </div>
      {items.map(item => (
        <div key={item.id} style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', padding: '10px 0', borderBottom: '1px solid var(--border)' }}>
          <span style={{ fontSize: 14 }}>{item.name}</span>
          <button onClick={() => handleDelete(item.id)} style={{ color: 'var(--accent-red)', padding: 4 }}>
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round">
              <line x1="18" y1="6" x2="6" y2="18"/><line x1="6" y1="6" x2="18" y2="18"/>
            </svg>
          </button>
        </div>
      ))}
      {items.length === 0 && <p style={{ fontSize: 13, color: 'var(--text-muted)', textAlign: 'center', padding: '12px 0' }}>No {title.toLowerCase()}s yet</p>}
    </div>
  )
}

function EmployeeManager() {
  const toast = useToast()
  const [employees, setEmployees] = useState([])
  const [branches, setBranches] = useState([])
  const [departments, setDepartments] = useState([])
  const [showForm, setShowForm] = useState(false)
  const [form, setForm] = useState({
    name: '', phone: '', designation: '', role: 'employee', department: '', branch: '',
    monthly_salary: '', joining_date: '', late_monthly_allowance: '6',
  })
  const [loading, setLoading] = useState(false)
  const [search, setSearch] = useState('')
  const [editSalaryId, setEditSalaryId] = useState(null)
  const [editSalaryVal, setEditSalaryVal] = useState('')
  const [editOtH, setEditOtH] = useState('0')
  const [editOtM, setEditOtM] = useState('0')
  const [savingSalary, setSavingSalary] = useState(false)
  const [editPhoneId, setEditPhoneId] = useState(null)
  const [editPhoneVal, setEditPhoneVal] = useState('')
  const [savingPhone, setSavingPhone] = useState(false)
  const [editMetaId, setEditMetaId] = useState(null)
  const [editJoinVal, setEditJoinVal] = useState('')
  const [editLateVal, setEditLateVal] = useState('6')
  const [savingMeta, setSavingMeta] = useState(false)
  const [syncingScanner, setSyncingScanner] = useState(false)

  const previewDaily = (() => {
    const m = parseFloat(form.monthly_salary)
    if (!m || Number.isNaN(m)) return null
    const days = new Date(new Date().getFullYear(), new Date().getMonth() + 1, 0).getDate()
    return m / days
  })()

  const isPendingDetails = (emp) => {
    const phone = String(emp.phone || '')
    const designation = String(emp.designation || '').toLowerCase()
    return phone.toLowerCase().startsWith('pending-') || designation === 'pending details'
  }

  const load = () => Promise.all([
    api.getEmployees().then(setEmployees),
    api.getSettingsBranches().then(setBranches),
    api.getSettingsDepts().then(setDepartments)
  ]).catch(() => {})

  useEffect(() => { load() }, [])

  const syncFromScanner = async () => {
    setSyncingScanner(true)
    try {
      const result = await api.syncEmployeesFromScanner()
      await load()
      const created = result?.created_stubs ?? 0
      const mapped = result?.mapped_existing ?? 0
      toast(
        created
          ? `Scanner sync: ${created} new staff stub(s), ${mapped} linked. Add phone & salary below.`
          : `Scanner sync done — ${mapped} linked, no new stubs.`,
        'success'
      )
    } catch (e) {
      toast(e.message, 'error')
    }
    setSyncingScanner(false)
  }

  const handleAdd = async () => {
    if (!form.name || !form.phone) { toast('Name and phone are required', 'error'); return }
    setLoading(true)
    try {
      const emp = await api.createEmployee({
        ...form,
        department: form.department || null,
        branch: form.branch || null,
        monthly_salary: form.monthly_salary ? parseFloat(form.monthly_salary) : null,
        joining_date: form.joining_date || null,
        late_monthly_allowance: form.late_monthly_allowance !== ''
          ? parseInt(form.late_monthly_allowance, 10)
          : 6,
      })
      setEmployees(prev => [...prev, emp])
      setForm({
        name: '', phone: '', designation: '', role: 'employee', department: '', branch: '',
        monthly_salary: '', joining_date: '', late_monthly_allowance: '6',
      })
      setShowForm(false)
      toast('Employee added', 'success')
    } catch (e) { toast(e.message, 'error') }
    setLoading(false)
  }

  const saveInlineSalary = async (empId) => {
    const val = parseFloat(editSalaryVal)
    if (Number.isNaN(val) || val < 0) {
      toast('Enter a valid monthly salary', 'error')
      return
    }
    const otH = parseInt(editOtH, 10)
    const otM = parseInt(editOtM, 10)
    if (Number.isNaN(otH) || otH < 0 || Number.isNaN(otM) || otM < 0 || otM > 59) {
      toast('OT hours ≥ 0 and minutes 0–59', 'error')
      return
    }
    setSavingSalary(true)
    try {
      await api.setEmployeeSalary(empId, {
        monthly_salary: val,
        prev_ot_hours: otH,
        prev_ot_minutes: otM,
      })
      setEmployees(prev => prev.map(e => e.id === empId ? {
        ...e,
        monthly_salary: val,
        prev_ot_hours: otH,
        prev_ot_minutes: otM,
      } : e))
      setEditSalaryId(null)
      toast('Salary & OT saved', 'success')
    } catch (e) {
      toast(e.message, 'error')
    }
    setSavingSalary(false)
  }

  const saveInlinePhone = async (empId) => {
    const phone = String(editPhoneVal || '').trim()
    if (!/^\d{10}$/.test(phone)) {
      toast('Enter a valid 10-digit mobile number', 'error')
      return
    }
    setSavingPhone(true)
    try {
      const updated = await api.updateEmployee(empId, { phone })
      setEmployees(prev => prev.map(e => e.id === empId ? { ...e, ...updated } : e))
      setEditPhoneId(null)
      toast('Phone saved', 'success')
    } catch (e) {
      toast(e.message, 'error')
    }
    setSavingPhone(false)
  }

  const saveInlineMeta = async (empId) => {
    const late = parseInt(editLateVal, 10)
    if (Number.isNaN(late) || late < 0) {
      toast('Late allowance must be 0 or more', 'error')
      return
    }
    setSavingMeta(true)
    try {
      const updated = await api.updateEmployee(empId, {
        joining_date: editJoinVal || null,
        late_monthly_allowance: late,
      })
      setEmployees(prev => prev.map(e => e.id === empId ? { ...e, ...updated } : e))
      setEditMetaId(null)
      toast('Joining date & late allowance saved', 'success')
    } catch (e) {
      toast(e.message, 'error')
    }
    setSavingMeta(false)
  }

  const handleDelete = async (id) => {
    if (!confirm('Delete this employee?')) return
    try {
      await api.deleteEmployee(id)
      setEmployees(prev => prev.filter(e => e.id !== id))
      toast('Employee deleted', 'success')
    } catch (e) { toast(e.message, 'error') }
  }

  const filtered = employees.filter(e =>
    e.name.toLowerCase().includes(search.toLowerCase()) ||
    e.phone.includes(search)
  )

  return (
    <div style={{ paddingTop: 16 }}>
      <div className="search-bar" style={{ marginBottom: 12 }}>
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round"><circle cx="11" cy="11" r="8"/><line x1="21" y1="21" x2="16.65" y2="16.65"/></svg>
        <input placeholder="Search employees..." value={search} onChange={e => setSearch(e.target.value)} />
      </div>

      <button className="btn btn-secondary" onClick={() => setShowForm(s => !s)} style={{ marginBottom: 12 }}>
        {showForm ? '✕ Cancel' : '+ Add Employee'}
      </button>
      <button
        className="btn btn-secondary"
        onClick={syncFromScanner}
        disabled={syncingScanner}
        style={{ marginBottom: 16, marginLeft: 8 }}
      >
        {syncingScanner ? 'Syncing…' : '↻ Sync from scanner'}
      </button>
      <p style={{ fontSize: 12, color: 'var(--text-secondary)', marginTop: -8, marginBottom: 16 }}>
        Sync imports salon faces from the SA-A120. New people appear as stubs — add phone &amp; salary below.
      </p>

      {showForm && (
        <div className="card fade-in" style={{ marginBottom: 16 }}>
          {[
            { key: 'name', label: 'Full Name', type: 'text', placeholder: 'Employee Name' },
            { key: 'phone', label: 'Mobile Number', type: 'tel', placeholder: '10-digit number' },
            { key: 'designation', label: 'Designation', type: 'text', placeholder: 'e.g. Software Engineer' },
            { key: 'monthly_salary', label: 'Monthly Salary (₹)', type: 'number', placeholder: 'e.g. 25000' },
            { key: 'joining_date', label: 'Joining date', type: 'date', placeholder: '' },
            { key: 'late_monthly_allowance', label: 'Late days / month (office)', type: 'number', placeholder: '6' },
          ].map(f => (
            <div className="input-group" key={f.key}>
              <label className="input-label">{f.label}</label>
              <input className="input-field" type={f.type} placeholder={f.placeholder} value={form[f.key]}
                onChange={e => setForm(p => ({ ...p, [f.key]: e.target.value }))} />
            </div>
          ))}
          {previewDaily != null && (
            <p style={{ fontSize: 12, color: 'var(--accent)', marginTop: -8, marginBottom: 12 }}>
              Daily rate preview ≈ ₹{previewDaily.toLocaleString('en-IN', { maximumFractionDigits: 2 })}/day
              (monthly ÷ days in this month). Attendance deductions adjust from this.
            </p>
          )}
          <div style={{ display: 'flex', gap: 8 }}>
            <div className="input-group" style={{ flex: 1, marginBottom: 0 }}>
              <label className="input-label">Department</label>
              <select className="input-field" value={form.department} onChange={e => setForm(p => ({ ...p, department: e.target.value }))}>
                <option value="">Select</option>
                {departments.map(d => <option key={d.id} value={d.name}>{d.name}</option>)}
              </select>
            </div>
            <div className="input-group" style={{ flex: 1, marginBottom: 0 }}>
              <label className="input-label">Branch</label>
              <select className="input-field" value={form.branch} onChange={e => setForm(p => ({ ...p, branch: e.target.value }))}>
                <option value="">Select</option>
                {branches.map(b => <option key={b.id} value={b.name}>{b.name}</option>)}
              </select>
            </div>
          </div>
          <div className="input-group" style={{ marginTop: 16 }}>
            <label className="input-label">Role</label>
            <select className="input-field" value={form.role} onChange={e => setForm(p => ({ ...p, role: e.target.value }))}>
              <option value="employee">Employee</option>
              <option value="admin">Admin</option>
            </select>
          </div>
          <button className="btn btn-primary" onClick={handleAdd} disabled={loading} style={{ marginTop: 12 }}>
            {loading ? <div className="spinner" style={{ borderTopColor: '#000', borderColor: 'rgba(0,0,0,0.2)' }} /> : 'Add Employee'}
          </button>
        </div>
      )}

      {filtered.map(emp => {
        const initials = emp.name.split(' ').map(w => w[0]).join('').toUpperCase().slice(0, 2)
        const editing = editSalaryId === emp.id
        const editingPhone = editPhoneId === emp.id
        const editingMeta = editMetaId === emp.id
        const pending = isPendingDetails(emp)
        return (
          <div key={emp.id} style={{ padding: '12px 0', borderBottom: '1px solid var(--border)' }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
              <div className="avatar avatar-sm">{initials}</div>
              <div style={{ flex: 1, minWidth: 0 }}>
                <p style={{ fontSize: 14, fontWeight: 600 }}>
                  {emp.name}
                  {pending ? (
                    <span style={{ marginLeft: 8, fontSize: 11, fontWeight: 600, color: 'var(--accent)' }}>
                      Needs details
                    </span>
                  ) : null}
                </p>
                <p style={{ fontSize: 11, color: 'var(--text-secondary)' }}>
                  {emp.phone} · {emp.role === 'admin' ? <span style={{ color: 'var(--accent)' }}>Admin</span> : 'Employee'}
                  {emp.monthly_salary ? ` · ₹${Number(emp.monthly_salary).toLocaleString('en-IN')}/mo` : ' · No salary'}
                  {emp.joining_date ? ` · Joined ${emp.joining_date}` : ''}
                  {emp.late_monthly_allowance != null && emp.late_monthly_allowance !== ''
                    ? ` · Late ${emp.late_monthly_allowance}/mo`
                    : ''}
                </p>
              </div>
              <button
                type="button"
                onClick={() => {
                  setEditPhoneId(editingPhone ? null : emp.id)
                  setEditPhoneVal(String(emp.phone || '').startsWith('pending-') ? '' : String(emp.phone || ''))
                  setEditSalaryId(null)
                  setEditMetaId(null)
                }}
                style={{ color: 'var(--accent)', padding: 6, flexShrink: 0, fontSize: 12, fontWeight: 600 }}
              >
                {editingPhone ? 'Cancel' : 'Phone'}
              </button>
              <button
                type="button"
                onClick={() => {
                  setEditSalaryId(editing ? null : emp.id)
                  setEditSalaryVal(String(emp.monthly_salary || ''))
                  setEditOtH(String(emp.prev_ot_hours ?? 0))
                  setEditOtM(String(emp.prev_ot_minutes ?? 0))
                  setEditPhoneId(null)
                  setEditMetaId(null)
                }}
                style={{ color: 'var(--accent)', padding: 6, flexShrink: 0, fontSize: 12, fontWeight: 600 }}
              >
                {editing ? 'Cancel' : 'Salary'}
              </button>
              <button
                type="button"
                onClick={() => {
                  const open = editMetaId !== emp.id
                  setEditMetaId(open ? emp.id : null)
                  setEditJoinVal(String(emp.joining_date || '').slice(0, 10))
                  setEditLateVal(String(emp.late_monthly_allowance ?? 6))
                  setEditPhoneId(null)
                  setEditSalaryId(null)
                }}
                style={{ color: 'var(--accent)', padding: 6, flexShrink: 0, fontSize: 12, fontWeight: 600 }}
              >
                {editingMeta ? 'Cancel' : 'Join'}
              </button>
              <button onClick={() => handleDelete(emp.id)} style={{ color: 'var(--accent-red)', padding: 6, flexShrink: 0 }}>
                <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round">
                  <polyline points="3,6 5,6 21,6"/><path d="M19,6v14a2,2,0,0,1-2,2H7a2,2,0,0,1-2-2V6m3,0V4a1,1,0,0,1,1-1h4a1,1,0,0,1,1,1v2"/>
                </svg>
              </button>
            </div>
            {editingPhone && (
              <div style={{ display: 'flex', gap: 8, marginTop: 10, alignItems: 'flex-end' }}>
                <div className="input-group" style={{ flex: 1, marginBottom: 0 }}>
                  <label className="input-label">Mobile number</label>
                  <input
                    className="input-field"
                    type="tel"
                    value={editPhoneVal}
                    onChange={e => setEditPhoneVal(e.target.value)}
                    placeholder="10-digit number"
                  />
                </div>
                <button className="btn btn-primary" onClick={() => saveInlinePhone(emp.id)} disabled={savingPhone} style={{ flexShrink: 0 }}>
                  {savingPhone ? '…' : 'Save'}
                </button>
              </div>
            )}
            {editing && (
              <div style={{ marginTop: 10 }}>
                <div style={{ display: 'flex', gap: 8, alignItems: 'flex-end', flexWrap: 'wrap' }}>
                  <div className="input-group" style={{ flex: 1, minWidth: 140, marginBottom: 0 }}>
                    <label className="input-label">Monthly salary (₹)</label>
                    <input
                      className="input-field"
                      type="number"
                      min="0"
                      step="100"
                      value={editSalaryVal}
                      onChange={e => setEditSalaryVal(e.target.value)}
                      placeholder="e.g. 25000"
                    />
                  </div>
                  <div className="input-group" style={{ width: 90, marginBottom: 0 }}>
                    <label className="input-label">OT hrs</label>
                    <input className="input-field" type="number" min="0" value={editOtH} onChange={e => setEditOtH(e.target.value)} />
                  </div>
                  <div className="input-group" style={{ width: 90, marginBottom: 0 }}>
                    <label className="input-label">OT mins</label>
                    <input className="input-field" type="number" min="0" max="59" value={editOtM} onChange={e => setEditOtM(e.target.value)} />
                  </div>
                  <button className="btn btn-primary" onClick={() => saveInlineSalary(emp.id)} disabled={savingSalary} style={{ flexShrink: 0 }}>
                    {savingSalary ? '…' : 'Save'}
                  </button>
                </div>
                <p style={{ fontSize: 11, color: 'var(--text-muted)', marginTop: 6 }}>
                  Carry-forward OT adjusts payroll absents/late cuts (9h = 1 day).
                </p>
              </div>
            )}
            {editingMeta && (
              <div style={{ display: 'flex', gap: 8, marginTop: 10, alignItems: 'flex-end', flexWrap: 'wrap' }}>
                <div className="input-group" style={{ flex: 1, minWidth: 140, marginBottom: 0 }}>
                  <label className="input-label">Joining date</label>
                  <input
                    className="input-field"
                    type="date"
                    value={editJoinVal}
                    onChange={e => setEditJoinVal(e.target.value)}
                  />
                </div>
                <div className="input-group" style={{ flex: 1, minWidth: 120, marginBottom: 0 }}>
                  <label className="input-label">Late days / month</label>
                  <input
                    className="input-field"
                    type="number"
                    min="0"
                    value={editLateVal}
                    onChange={e => setEditLateVal(e.target.value)}
                    placeholder="6 or 10"
                  />
                </div>
                <button className="btn btn-primary" onClick={() => saveInlineMeta(emp.id)} disabled={savingMeta} style={{ flexShrink: 0 }}>
                  {savingMeta ? '…' : 'Save'}
                </button>
              </div>
            )}
          </div>
        )
      })}
    </div>
  )
}

function NotesManager() {
  const toast = useToast()
  const [notes, setNotes] = useState([])
  const [input, setInput] = useState('')
  const [noteDate, setNoteDate] = useState(todayIST())
  const [loading, setLoading] = useState(false)

  useEffect(() => { api.getNotes().then(setNotes).catch(() => {}) }, [])

  const handleAdd = async () => {
    if (!input.trim()) return
    setLoading(true)
    try {
      const note = await api.createNote({ content: input, date: noteDate })
      setNotes(prev => [note, ...prev])
      setInput('')
      toast('Note posted', 'success')
    } catch (e) { toast(e.message, 'error') }
    setLoading(false)
  }

  const handleDelete = async (id) => {
    try {
      await api.deleteNote(id)
      setNotes(prev => prev.filter(n => n.id !== id))
      toast('Note deleted', 'success')
    } catch (e) { toast(e.message, 'error') }
  }

  return (
    <div style={{ paddingTop: 16 }}>
      <div className="input-group">
        <label className="input-label">Date</label>
        <input type="date" className="input-field" value={noteDate} onChange={e => setNoteDate(e.target.value)} style={{ colorScheme: 'dark' }} />
      </div>
      <div className="input-group">
        <label className="input-label">Note for Employees</label>
        <textarea className="input-field" rows={3} value={input} onChange={e => setInput(e.target.value)}
          placeholder="e.g. Office closed on Friday. Work from home today." style={{ resize: 'none', lineHeight: 1.5 }} />
      </div>
      <button className="btn btn-primary" onClick={handleAdd} disabled={loading || !input.trim()}>
        {loading ? <div className="spinner" style={{ borderTopColor: '#000', borderColor: 'rgba(0,0,0,0.2)' }} /> : 'Post Note'}
      </button>
      <div className="divider" />
      <p style={{ fontSize: 11, color: 'var(--text-secondary)', letterSpacing: 0.5, textTransform: 'uppercase', marginBottom: 12 }}>Recent Notes</p>
      {notes.map(n => (
        <div key={n.id} style={{ display: 'flex', gap: 12, marginBottom: 12, alignItems: 'flex-start' }}>
          <div style={{ flex: 1, background: 'var(--card2)', borderRadius: 8, padding: 12 }}>
            <p style={{ fontSize: 13 }}>{n.content}</p>
            <p style={{ fontSize: 11, color: 'var(--text-muted)', marginTop: 4 }}>{n.date}</p>
          </div>
          <button onClick={() => handleDelete(n.id)} style={{ color: 'var(--accent-red)', padding: 4, flexShrink: 0 }}>
            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round">
              <line x1="18" y1="6" x2="6" y2="18"/><line x1="6" y1="6" x2="18" y2="18"/>
            </svg>
          </button>
        </div>
      ))}
    </div>
  )
}

function ScannerAutomation() {
  const [status, setStatus] = useState(null)
  const [loading, setLoading] = useState(true)

  const load = () => {
    setLoading(true)
    api.getScannerStatus()
      .then(setStatus)
      .catch(() => setStatus(null))
      .finally(() => setLoading(false))
  }

  useEffect(() => { load() }, [])

  if (loading) {
    return <div style={{ paddingTop: 16, textAlign: 'center' }}><div className="spinner" style={{ margin: '0 auto' }} /></div>
  }

  if (!status) {
    return <p style={{ paddingTop: 16, fontSize: 13, color: 'var(--text-secondary)' }}>Could not load scanner status.</p>
  }

  const active = Boolean(status.last_sync || status.last_device_event)
  const lastEvent = status.last_device_event

  return (
    <div style={{ paddingTop: 16 }}>
      <div style={{
        padding: 12,
        borderRadius: 10,
        marginBottom: 12,
        background: active ? 'rgba(0,200,150,0.1)' : 'rgba(255,180,0,0.08)',
        border: `1px solid ${active ? 'var(--accent)' : '#e6a800'}`,
      }}>
        <p style={{ fontWeight: 600, fontSize: 14 }}>
          {active ? 'Scanner automation active' : 'Waiting for first scan from device'}
        </p>
        <p style={{ fontSize: 12, color: 'var(--text-secondary)', marginTop: 4 }}>
          Face scans go directly to Google Sheet — no manual CSV upload needed.
        </p>
      </div>

      <p style={{ fontSize: 12, color: 'var(--text-muted)', marginBottom: 8 }}>One-time device setup (AiFace → COMM → Cloud Server):</p>
      <ul style={{ fontSize: 13, paddingLeft: 18, marginBottom: 12, color: 'var(--text-secondary)' }}>
        <li>Server: <strong>{status.device_server}</strong></li>
        <li>Port: <strong>{status.device_port}</strong></li>
        <li>Path: <strong>{status.device_path}</strong> (default)</li>
      </ul>

      <div style={{ fontSize: 12, color: 'var(--text-secondary)', marginBottom: 12 }}>
        <p>Mapped employees: <strong>{status.mapped_employees}</strong></p>
        {status.last_sync && <p>Last punch synced: {new Date(status.last_sync).toLocaleString('en-IN')}</p>}
        {lastEvent && (
          <p>Last device contact: {lastEvent.detail} ({new Date(lastEvent.at).toLocaleString('en-IN')})</p>
        )}
        {status.last_error && (
          <p style={{ color: 'var(--accent-red)', marginTop: 6 }}>
            Recent issue: {typeof status.last_error === 'string' ? status.last_error : JSON.stringify(status.last_error)}
          </p>
        )}
      </div>

      <button type="button" className="btn btn-secondary" style={{ width: '100%' }} onClick={load}>
        Refresh status
      </button>
    </div>
  )
}

function DataConnection() {
  const [health, setHealth] = useState(null)
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    api.getHealth()
      .then(setHealth)
      .catch(() => setHealth({ status: 'error' }))
      .finally(() => setLoading(false))
  }, [])

  if (loading) {
    return <div style={{ paddingTop: 16, textAlign: 'center' }}><div className="spinner" style={{ margin: '0 auto' }} /></div>
  }

  const connected = health?.status === 'ok'
  const sheetUrl = health?.spreadsheet_url

  return (
    <div style={{ paddingTop: 16 }}>
      <div style={{
        padding: 12,
        borderRadius: 10,
        marginBottom: 12,
        background: connected ? 'rgba(0,200,150,0.1)' : 'rgba(255,68,68,0.08)',
        border: `1px solid ${connected ? 'var(--accent)' : 'var(--accent-red)'}`,
      }}>
        <p style={{ fontWeight: 600, fontSize: 14, color: connected ? 'var(--accent)' : 'var(--accent-red)' }}>
          {connected ? 'Connected to Google Sheet' : 'Not connected to Google Sheet'}
        </p>
        <p style={{ fontSize: 12, color: 'var(--text-secondary)', marginTop: 4 }}>
          {connected
            ? 'All attendance, employees, and settings are saved directly to your spreadsheet.'
            : (health?.setup_hint || health?.connection_error || 'Configure Apps Script on Vercel.')}
        </p>
      </div>
      {sheetUrl && (
        <a href={sheetUrl} target="_blank" rel="noopener noreferrer" className="btn btn-secondary" style={{ display: 'block', textAlign: 'center', textDecoration: 'none' }}>
          Open Salary Box Google Sheet
        </a>
      )}
      {health?.spreadsheet_title && (
        <p style={{ fontSize: 12, color: 'var(--text-muted)', marginTop: 10 }}>
          Sheet: {health.spreadsheet_title} · Type: {health.type}
        </p>
      )}
    </div>
  )
}

export default function AdminSettings() {
  const { logout } = useAuth()
  const [showLogout, setShowLogout] = useState(false)

  return (
    <div className="screen-content fade-in">
      <div className="page-header">
        <h1 className="page-title">Settings</h1>
      </div>

      <Section title="Google Sheet Data" defaultOpen>
        <DataConnection />
      </Section>

      <Section title="Salon Face Scanner (Automatic)" defaultOpen>
        <ScannerAutomation />
      </Section>

      <Section title="Company Settings" defaultOpen>
        <CompanySettings />
      </Section>

      <Section title="Branch Rules (Back Office / Salon)" defaultOpen>
        <BranchRulesManager />
      </Section>

      <Section title="Default Geofence & WiFi">
        <GeofenceSettings />
      </Section>

      <Section title="Default Working Hours">
        <WorkingHours />
      </Section>

      <Section title="Holidays (HR)">
        <HolidayManager />
      </Section>

      <Section title="Departments">
        <ListManager
          title="Department"
          getItems={api.getSettingsDepts}
          addItem={(name) => api.addDept(name)}
          deleteItem={(id) => api.deleteDept(id)}
        />
      </Section>

      <Section title="Employee Management">
        <EmployeeManager />
      </Section>

      <Section title="Daily Notes">
        <NotesManager />
      </Section>

      <div style={{ marginTop: 20 }}>
        {!showLogout ? (
          <button className="btn-ghost" onClick={() => setShowLogout(true)} style={{ width: '100%', textAlign: 'center' }}>
            Sign Out
          </button>
        ) : (
          <div className="card" style={{ textAlign: 'center' }}>
            <p style={{ fontSize: 14, marginBottom: 16 }}>Sign out of admin account?</p>
            <div style={{ display: 'flex', gap: 8 }}>
              <button className="btn btn-secondary" style={{ flex: 1 }} onClick={() => setShowLogout(false)}>Cancel</button>
              <button className="btn btn-danger" style={{ flex: 1 }} onClick={logout}>Sign Out</button>
            </div>
          </div>
        )}
      </div>
    </div>
  )
}
