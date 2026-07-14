import { localDateKey, hoursBetween } from './datetime'
import { overtimeHours } from './shift'

/** Sort punches by timestamp ascending. */
export function sortPunches(punches = []) {
  return [...punches].sort((a, b) =>
    String(a?.timestamp || '').localeCompare(String(b?.timestamp || ''))
  )
}

/**
 * Collapse a day's punches to first IN and last OUT.
 * Intermediate scanner cycles are ignored for display.
 */
export function firstInLastOut(dayPunches = []) {
  const ordered = sortPunches(dayPunches)
  const ins = ordered.filter((p) => String(p?.punch_type || '').toLowerCase() === 'in')
  const outs = ordered.filter((p) => String(p?.punch_type || '').toLowerCase() === 'out')
  return {
    punchIn: ins[0] || null,
    punchOut: outs.length ? outs[outs.length - 1] : null,
    scanCount: ordered.length,
  }
}

/** Group punches by local IST date key. */
export function groupPunchesByDay(punches = []) {
  const map = {}
  for (const p of punches) {
    const d = localDateKey(p?.timestamp)
    if (!d) continue
    if (!map[d]) map[d] = []
    map[d].push(p)
  }
  return map
}

/**
 * Clean month punch list → one summary per day (first in / last out).
 * Returns { [dateKey]: { in, out, hours, overtime, scanCount } }
 */
export function cleanedDayMap(punches = [], settings = null) {
  const byDay = groupPunchesByDay(punches)
  const out = {}
  for (const [day, list] of Object.entries(byDay)) {
    const { punchIn, punchOut, scanCount } = firstInLastOut(list)
    const inTs = punchIn?.timestamp || null
    const outTs = punchOut?.timestamp || null
    let hours = null
    let ot = 0
    if (inTs && outTs) {
      hours = hoursBetween(inTs, outTs)
      if (hours != null && settings) ot = overtimeHours(hours, settings)
    }
    out[day] = {
      in: inTs,
      out: outTs,
      hours,
      overtime: ot,
      scanCount,
      punchIn,
      punchOut,
    }
  }
  return out
}

/** Sum cleaned day hours / OT for a month. */
export function sumCleanedHours(punches = [], settings = null) {
  const map = cleanedDayMap(punches, settings)
  let totalHours = 0
  let totalOT = 0
  for (const day of Object.values(map)) {
    if (day.hours != null) {
      totalHours += day.hours
      totalOT += day.overtime || 0
    }
  }
  return { totalHours, totalOT }
}

/**
 * Admin day list: prioritize real activity; hide quiet Absent/Week Off unless showAll.
 */
export function cleanAdminDayRows(rows = [], { showAll = false } = {}) {
  const cleaned = rows.map((r) => ({
    ...r,
    // Ensure display fields are present even if API omitted
    punch_in: r.punch_in || null,
    punch_out: r.punch_out || null,
  }))

  const rank = (status) => {
    switch (status) {
      case 'Present': return 0
      case 'Not Punched Out': return 1
      case 'Holiday': return 2
      case 'Week Off': return 3
      case 'Absent': return 4
      default: return 5
    }
  }

  cleaned.sort((a, b) => {
    const rd = rank(a.status) - rank(b.status)
    if (rd !== 0) return rd
    return String(a.name || '').localeCompare(String(b.name || ''))
  })

  if (showAll) return cleaned

  return cleaned.filter((r) => {
    if (r.punch_in || r.punch_out) return true
    if (r.status === 'Present' || r.status === 'Not Punched Out' || r.status === 'Holiday') return true
    return false
  })
}
