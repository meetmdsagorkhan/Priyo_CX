import {parseInstant} from './datetime'
// Dashboard widgets drawn from the 30-day ticket analytics the dashboard already reads
// (/desk/reports/analytics?days=30). Pure functions, no imports, so tests can run them directly.

type Row = { state: string; created_at: string | null }

// "Today" is the Asia/Dhaka calendar day, whatever timezone the browser
// is in (D40) — the same bucketing the analytics endpoint uses.
const dhakaParts = new Intl.DateTimeFormat('en-GB', {
  timeZone: 'Asia/Dhaka', year: 'numeric', month: '2-digit', day: '2-digit',
  hour: '2-digit', hourCycle: 'h23',
})
function dhakaDayHour(d: Date): { day: string; hour: number } {
  const parts: Record<string, string> = {}
  for (const part of dhakaParts.formatToParts(d)) parts[part.type] = part.value
  return { day: `${parts.year}-${parts.month}-${parts.day}`, hour: Number(parts.hour) % 24 }
}

const STATE_ORDER = ['new', 'open', 'pending', 'pending reminder', 'pending close', 'closed', 'merged']
const label = (name: string) => (name ? name[0].toUpperCase() + name.slice(1) : name)

/** True when the ISO time falls on the same local calendar day as `now`. */
export function sameDay(iso: string | null, now: Date): boolean {
  if (!iso) return false
  const at=parseInstant(iso);return !!at&&dhakaDayHour(at).day === dhakaDayHour(now).day
}

/** Tickets created today, counted by their current status, in workflow order. */
export function todayByStatus(rows: Row[], now: Date): { label: string; value: number; key: string }[] {
  const counts: Record<string, number> = {}
  for (const r of rows) if (sameDay(r.created_at, now)) counts[r.state] = (counts[r.state] || 0) + 1
  const keys = Object.keys(counts).sort((a, b) => {
    const ia = STATE_ORDER.indexOf(a), ib = STATE_ORDER.indexOf(b)
    return (ia < 0 ? 99 : ia) - (ib < 0 ? 99 : ib) || a.localeCompare(b)
  })
  return keys.map(k => ({ key: k, label: label(k), value: counts[k] }))
}

/** Tickets created today per hour, from midnight to the current hour. */
export function todayByHour(rows: Row[], now: Date): { labels: string[]; values: number[] } {
  const hours = dhakaDayHour(now).hour + 1
  const values = Array.from({ length: hours }, () => 0)
  for (const r of rows) if (sameDay(r.created_at, now)) values[dhakaDayHour(parseInstant(r.created_at as string)!).hour]++
  const labels = values.map((_, h) => `${String(h).padStart(2, '0')}:00`)
  return { labels, values }
}

/** "45 min", "3 h 20 min", "2 d 4 h"; "—" when nothing was recorded. */
export function duration(minutes: number | null | undefined): string {
  if (minutes === null || minutes === undefined || !Number.isFinite(minutes)) return '—'
  const m = Math.round(minutes)
  if (m < 60) return `${m} min`
  if (m < 1440) return m % 60 ? `${Math.floor(m / 60)} h ${m % 60} min` : `${m / 60} h`
  const h = Math.round(m / 60)
  return h % 24 ? `${Math.floor(h / 24)} d ${h % 24} h` : `${h / 24} d`
}

/** Met share of decided SLA clocks (met + breached), or null when none were decided. */
export function metPercent(counts: Record<string, number> | undefined): number | null {
  const met = counts?.met || 0, breached = counts?.breached || 0
  return met + breached ? Math.round((met / (met + breached)) * 100) : null
}
