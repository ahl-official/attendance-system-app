import React, { useState } from 'react'
import MarkAttendance from '../employee/MarkAttendance'
import AdminStaff from './AdminStaff'
import AdminAttendance from './AdminAttendance'
import AdminReports from './AdminReports'
import AdminPayroll from './AdminPayroll'
import AdminSettings from './AdminSettings'
import AdminDeductions from './AdminDeductions'
import AdminLifecycle from './AdminLifecycle'
import AdminWhatsApp from './AdminWhatsApp'

const TABS = [
  {
    id: 'punch', label: 'Punch',
    icon: (a) => <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
      <circle cx="12" cy="12" r="9"/>
      <path d="M8.5 14.5s1.5 2 3.5 2 3.5-2 3.5-2"/>
      <path d="M9 9h.01M15 9h.01"/>
      {a && <circle cx="12" cy="12" r="3" fill="currentColor" opacity="0.3"/>}
    </svg>
  },
  {
    id: 'staff', label: 'Staff',
    icon: (a) => <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
      <path d="M17 21v-2a4 4 0 0 0-4-4H5a4 4 0 0 0-4 4v2"/>
      <circle cx="9" cy="7" r="4" fill={a ? 'currentColor' : 'none'} fillOpacity={a ? 0.2 : 0}/>
      <path d="M23 21v-2a4 4 0 0 0-3-3.87"/><path d="M16 3.13a4 4 0 0 1 0 7.75"/>
    </svg>
  },
  {
    id: 'attendance', label: 'Team',
    icon: (a) => <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
      <rect x="3" y="4" width="18" height="18" rx="2"/>
      <line x1="16" y1="2" x2="16" y2="6"/><line x1="8" y1="2" x2="8" y2="6"/>
      <line x1="3" y1="10" x2="21" y2="10"/>
      {a && <polyline points="9,15 11,17 15,13"/>}
    </svg>
  },
  {
    id: 'payroll', label: 'Salary',
    icon: (a) => <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
      <line x1="12" y1="1" x2="12" y2="23"/>
      <path d="M17 5H9.5a3.5 3.5 0 0 0 0 7h5a3.5 3.5 0 0 1 0 7H6"/>
      {a && <circle cx="12" cy="12" r="4" fill="currentColor" opacity="0.2"/>}
    </svg>
  },
  {
    id: 'lifecycle', label: 'Life',
    icon: (a) => <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
      <circle cx="12" cy="12" r="9"/>
      <polyline points="12,7 12,12 15,14"/>
      {a && <circle cx="12" cy="12" r="3" fill="currentColor" opacity="0.25"/>}
    </svg>
  },
  {
    id: 'settings', label: 'More',
    icon: (a) => <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
      <circle cx="12" cy="12" r="3" fill={a ? 'currentColor' : 'none'} fillOpacity={a ? 0.3 : 0}/>
      <path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 0 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 0 1-4 0v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 0 1-2.83-2.83l.06-.06A1.65 1.65 0 0 0 4.68 15a1.65 1.65 0 0 0-1.51-1H3a2 2 0 0 1 0-4h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 0 1 2.83-2.83l.06.06A1.65 1.65 0 0 0 9 4.68a1.65 1.65 0 0 0 1-1.51V3a2 2 0 0 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 0 1 2.83 2.83l-.06.06A1.65 1.65 0 0 0 19.4 9a1.65 1.65 0 0 0 1.51 1H21a2 2 0 0 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z"/>
    </svg>
  },
]

export default function AdminApp() {
  const [tab, setTab] = useState('punch')
  const [moreView, setMoreView] = useState('settings') // settings | deductions | reports | whatsapp

  return (
    <div className="app-shell">
      <div className="screen">
        {tab === 'punch' && <MarkAttendance />}
        {tab === 'staff' && <AdminStaff />}
        {tab === 'attendance' && <AdminAttendance />}
        {tab === 'payroll' && <AdminPayroll />}
        {tab === 'lifecycle' && <AdminLifecycle />}
        {tab === 'settings' && (
          <div>
            <div style={{ display: 'flex', gap: 8, padding: '12px 16px 0', flexWrap: 'wrap' }}>
              {[
                { id: 'settings', label: 'Settings' },
                { id: 'deductions', label: 'Deductions' },
                { id: 'whatsapp', label: 'WhatsApp' },
                { id: 'reports', label: 'Reports' },
              ].map(v => (
                <button
                  key={v.id}
                  type="button"
                  onClick={() => setMoreView(v.id)}
                  style={{
                    padding: '6px 12px',
                    borderRadius: 8,
                    fontSize: 12,
                    fontWeight: 600,
                    background: moreView === v.id ? 'var(--accent)' : 'var(--card2)',
                    color: moreView === v.id ? '#fff' : 'var(--text)',
                  }}
                >
                  {v.label}
                </button>
              ))}
            </div>
            {moreView === 'settings' && <AdminSettings />}
            {moreView === 'deductions' && <AdminDeductions />}
            {moreView === 'whatsapp' && <AdminWhatsApp />}
            {moreView === 'reports' && <AdminReports />}
          </div>
        )}
      </div>

      <nav className="bottom-nav">
        {TABS.map(t => (
          <button key={t.id} className={`nav-item ${tab === t.id ? 'active' : ''}`} onClick={() => setTab(t.id)}>
            {t.icon(tab === t.id)}
            <span>{t.label}</span>
          </button>
        ))}
      </nav>
    </div>
  )
}
