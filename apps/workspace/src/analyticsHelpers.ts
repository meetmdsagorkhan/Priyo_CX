// Increment 24 — pure helpers and catalogues for Reports / analytics.
//
// Everything in this file is a pure function or a data catalogue, so the
// node test suite can assert it without a browser (same pattern as
// chartMath.ts). Nothing here invents data: the catalogues describe
// which widgets and reports exist and which live endpoint feeds each
// one; the numbers always come from a bridge endpoint at render time.

/** Minutes as a short human duration: 45 -> "45m", 90 -> "1h 30m". */
export function formatMinutes(minutes: number | null | undefined): string {
  if (minutes === null || minutes === undefined || !Number.isFinite(minutes) || minutes < 0) return '—'
  const whole = Math.round(minutes)
  if (whole < 60) return `${whole}m`
  const hours = Math.floor(whole / 60)
  if (hours < 24) {
    const rest = whole % 60
    return rest ? `${hours}h ${rest}m` : `${hours}h`
  }
  const days = Math.floor(hours / 24)
  const rest = hours % 24
  return rest ? `${days}d ${rest}h` : `${days}d`
}

/** Median / percentile of an already-sorted list; null when empty. */
export function percentile(ordered: number[], pct: number): number | null {
  if (ordered.length === 0) return null
  if (ordered.length === 1) return ordered[0] as number
  const rank = (pct / 100) * (ordered.length - 1)
  const low = Math.floor(rank)
  const high = Math.ceil(rank)
  if (low === high) return ordered[low] as number
  const weight = rank - low
  return Math.round(((ordered[low] as number) * (1 - weight) + (ordered[high] as number) * weight) * 10) / 10
}

export type MinutesSummary = { count: number; average: number | null; median: number | null; p90: number | null }

/** Average / median / p90 of minute values; Nones when nothing recorded. */
export function minutesSummary(values: number[]): MinutesSummary {
  const ordered = [...values].sort((a, b) => a - b)
  if (ordered.length === 0) return { count: 0, average: null, median: null, p90: null }
  return {
    count: ordered.length,
    average: Math.round((ordered.reduce((sum, value) => sum + value, 0) / ordered.length) * 10) / 10,
    median: percentile(ordered, 50),
    p90: percentile(ordered, 90),
  }
}

export type ResponseBucket = 'under_1h' | '1_to_4h' | '4_to_24h' | 'over_24h'

export function responseBucket(minutes: number): ResponseBucket {
  if (minutes < 60) return 'under_1h'
  if (minutes < 240) return '1_to_4h'
  if (minutes < 1440) return '4_to_24h'
  return 'over_24h'
}

export const RESPONSE_BUCKET_LABELS: Record<ResponseBucket, string> = {
  under_1h: 'Under 1 hour',
  '1_to_4h': '1–4 hours',
  '4_to_24h': '4–24 hours',
  over_24h: 'Over 24 hours',
}

/** UTC date strings for the last `days` days, today included. */
export function lastDays(days: number): string[] {
  const out: string[] = []
  const today = new Date()
  for (let back = days - 1; back >= 0; back--) {
    const day = new Date(Date.UTC(today.getUTCFullYear(), today.getUTCMonth(), today.getUTCDate() - back))
    out.push(day.toISOString().slice(0, 10))
  }
  return out
}

/** CSV cell escaping (same rule as Reports.tsx: quote, double quotes, defuse formulas). */
export function csvCell(value: string | number): string {
  const text = String(value)
  const safe = typeof value === 'number' ? text : /^\s*[=+\-@＝＋－＠]/.test(text) ? "'" + text : text
  return '"' + safe.replace(/"/g, '""') + '"'
}

export function toCsv(rows: (string | number)[][]): string {
  return rows.map((row) => row.map(csvCell).join(',')).join('\n')
}

export function downloadCsv(filename: string, rows: (string | number)[][]): void {
  const blob = new Blob([toCsv(rows)], { type: 'text/csv;charset=utf-8' })
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = filename
  a.click()
  URL.revokeObjectURL(url)
}

/** Group sampled ticket rows by one field for the report builder. */
export function groupRows<T extends Record<string, unknown>>(rows: T[], field: string): { key: string; count: number }[] {
  const counts = new Map<string, number>()
  for (const row of rows) {
    const raw = row[field]
    const key = raw === null || raw === undefined || raw === '' ? 'Not set' : String(raw)
    counts.set(key, (counts.get(key) ?? 0) + 1)
  }
  return [...counts.entries()]
    .map(([key, count]) => ({ key, count }))
    .sort((a, b) => b.count - a.count || a.key.localeCompare(b.key))
}

// --- Bridge response shapes ---------------------------------------------

export type Summary = { counts: Record<string, number>; scope: string; as_of: string }
export type CsatReport = { total_responses: number; average_rating: number | null; satisfied_percent: number | null; distribution: Record<string, number>; recent: { ticket_id: number; rating: number; comment: string; created_at: string }[]; scope: string }
export type ChannelReport = { channels: Record<string, number>; as_of: string }
export type Leaderboard = { agents: { agent_id: number; xp: number; level: number; qa_average: number | null; qa_count: number; guided_resolutions: number; badges: string[] }[]; policy: string }
export type TimeReport = { total_minutes: number; billable_minutes: number; by_category: Record<string, number> }
export type GroupItem = { id: number; name: string; can_write: boolean }

export type AnalyticsDay = { date: string; created: number; closed: number }
export type AnalyticsRow = { id: number; number: string; title: string; state: string; group_id: number | null; owner_id: number | null; priority_id: number | null; created_at: string | null; first_response_at: string | null; close_at: string | null }
export type AnalyticsResponse = {
  window_days: number; start_date: string; end_date: string
  tickets_considered: number; sample_capped: boolean
  daily: AnalyticsDay[]
  response: { recorded: number; not_recorded: number; minutes: MinutesSummary; business_minutes: MinutesSummary; buckets: Record<ResponseBucket, number> }
  resolution: { recorded: number; not_recorded: number; minutes: MinutesSummary; business_minutes: MinutesSummary; buckets: Record<ResponseBucket, number> }
  sla: { policies: number; first_response: Record<string, number>; resolution: Record<string, number> }
  stages: Record<string, number>
  reopened: { total: number; tickets: { id: number; number: string; title: string; last_close_at: string }[] }
  by_owner_open: { owner_id: number; open: number }[]
  by_group: Record<string, number>
  by_priority: Record<string, number>
  sla_rows: { id: number; number: string; title: string; policy: string | null; first_response: string; resolution: string }[]
  rows: AnalyticsRow[]
  scope: string; as_of: string; notes: string[]
}

export type QueueHealth = { open_examined: number; sample_capped: boolean; overdue: number; due_today: number; on_hold: number; unassigned_due_1h: number; scope: string; as_of: string }

export type GrowthResponse = { window_days: number; start_date: string; end_date: string; daily: { date: string; customers: number; agents: number; other: number }[]; totals: { customers: number; agents: number; other: number }; sample_capped: boolean; scope: string; as_of: string }

export type KbFeedback = { total_views: number; total_votes: number; helpful: number; not_helpful: number; articles: { id: number; title: string; views: number; helpful: number; not_helpful: number; helpfulness_percent: number | null }[]; first_recorded_at: string | null; knowledge_lookup: string; as_of: string; note: string }

export type ChatDay = { date: string; started: number; closed: number; missed: number }
export type ChatAnalytics = {
  window_days: number; start_date: string; end_date: string; source: string; result_capped: boolean
  totals: { started: number; closed: number; missed: number; waiting_now: number }
  daily: ChatDay[]
  first_response: { recorded: number; not_recorded: number; minutes: MinutesSummary; buckets: Record<ResponseBucket, number> }
  handle: { recorded: number; minutes: MinutesSummary }
  by_agent: { agent_id: number; handled: number; median_first_response: number | null }[]
  ratings: { good: number; okay: number; bad: number; total: number }
  feedback: { rating: string; feedback: string; rated_at: string }[]
  scope: string; as_of: string; notes: string[]
}

export type Workload = { group_id: number; agents: { agent_id: number; open_tickets: number; max_open_tickets: number; overloaded: boolean; on_leave: boolean; available_for_routing: boolean }[] }

export type ReportSchedule = { id: string; kind: string; group_id: number; ticket_id: number | null; author_id: number; data: { report_id: string; name: string; cadence: string; day_of_week: number | null; day_of_month: number | null; recipients: string[]; delivery: string; next_run_at?: string; last_run_at?: string }; version: number; created_at: string; updated_at: string }

// --- Catalogues -----------------------------------------------------------

export type WidgetDef = { id: string; title: string; blurb: string; source: string }

/** The widget library: every widget a dashboard can hold, and the live
 *  endpoint that feeds it. A widget with no data renders its empty
 *  state; none of them shows invented numbers. */
export const WIDGETS: WidgetDef[] = [
  { id: 'stat-cards', title: 'Queue headline', blurb: 'Open, unassigned, high-priority and closed tickets right now.', source: '/desk/reports' },
  { id: 'daily-volume', title: 'Daily volume', blurb: 'Tickets created and closed each day in the chosen window.', source: '/desk/reports/analytics' },
  { id: 'channel-donut', title: 'Workload by channel', blurb: 'Open tickets split by the channel they arrived on.', source: '/desk/reports/channels' },
  { id: 'happiness-donut', title: 'Customer satisfaction', blurb: 'Good, Okay and Bad mapped from five-star satisfaction ratings.', source: '/desk/reports/csat' },
  { id: 'csat-bars', title: 'Satisfaction breakdown', blurb: 'Five-star ratings and the latest comments.', source: '/desk/reports/csat' },
  { id: 'time-bars', title: 'Time & effort', blurb: 'Logged minutes, billable split, by category.', source: '/desk/reports/time' },
  { id: 'leaderboard', title: 'Quality recognition', blurb: 'Agent XP, level and QA averages.', source: '/desk/gamification/leaderboard' },
  { id: 'sla-donut', title: 'SLA standing', blurb: 'First response and resolution against your own policies.', source: '/desk/reports/analytics' },
  { id: 'response-bars', title: 'Response & resolution', blurb: 'Median and slowest first responses and resolutions.', source: '/desk/reports/analytics' },
  { id: 'growth-area', title: 'Customer growth', blurb: 'New customers and agents per day.', source: '/desk/reports/customer-growth' },
  { id: 'kb-bars', title: 'Knowledge feedback', blurb: 'Most-read articles and how helpful agents found them.', source: '/desk/reports/kb-feedback' },
  { id: 'queue-kpis', title: 'Queue health now', blurb: 'Overdue, due today, on hold, unassigned due within the hour.', source: '/desk/reports/queue-health' },
  { id: 'stages-bars', title: 'Ticket stages', blurb: 'Where the sampled tickets sit right now.', source: '/desk/reports/analytics' },
  { id: 'agent-load', title: 'Agent load', blurb: 'Open tickets per owner in the sampled window.', source: '/desk/reports/analytics' },
  { id: 'chat-kpis', title: 'Live chat KPIs', blurb: 'Chat volume, first response, missed chats and visitor ratings, read live from the native sessions.', source: '/desk/reports/chat' },
]

export type DashboardDef = { id: string; title: string; blurb: string; widgets: string[] }

/** The ten prebuilt dashboards. Priyo's own wording and layouts, taking
 *  inspiration from the audited gallery rather than copying it. */
export const DASHBOARDS: DashboardDef[] = [
  { id: 'overview', title: 'Support overview', blurb: 'The queue right now, the volume trend, and how customers feel.', widgets: ['stat-cards', 'daily-volume', 'channel-donut', 'happiness-donut'] },
  { id: 'knowledge', title: 'Knowledge health', blurb: 'Which answers agents actually open, and whether they help.', widgets: ['kb-bars', 'daily-volume', 'stat-cards'] },
  { id: 'agent-performance', title: 'Agent performance', blurb: 'Recognition, response speed and load side by side.', widgets: ['leaderboard', 'response-bars', 'agent-load'] },
  { id: 'all-tickets', title: 'All tickets', blurb: 'Volume, stages and queue health for everything in the window.', widgets: ['daily-volume', 'stages-bars', 'queue-kpis', 'channel-donut'] },
  { id: 'ticket-insights', title: 'Ticket insights', blurb: 'How tickets move: response, resolution, reopened.', widgets: ['response-bars', 'daily-volume', 'stages-bars'] },
  { id: 'ticket-categories', title: 'Ticket categories', blurb: 'Where work comes from and where it sits.', widgets: ['channel-donut', 'stages-bars', 'agent-load'] },
  { id: 'response-time', title: 'Response time', blurb: 'First response in detail: medians, slowest cases, buckets.', widgets: ['response-bars', 'daily-volume', 'sla-donut'] },
  { id: 'agent-load', title: 'Agent load', blurb: 'Who is carrying the open queue, and what is overdue.', widgets: ['agent-load', 'queue-kpis', 'leaderboard'] },
  { id: 'sla', title: 'SLA overview', blurb: 'Standing against your policies, and which tickets are at risk.', widgets: ['sla-donut', 'queue-kpis', 'response-bars'] },
  { id: 'open-now', title: 'Open tickets now', blurb: 'Everything that needs attention in this moment.', widgets: ['queue-kpis', 'stat-cards', 'channel-donut', 'agent-load', 'chat-kpis'] },
]

export type StaticReportDef = { id: string; title: string; blurb: string; source: string }

/** The nine static reports, in the audited order. Each one is a real
 *  view over a bridge endpoint — see StaticReports.tsx. */
export const STATIC_REPORTS: StaticReportDef[] = [
  { id: 'agent-availability', title: 'Agent availability', blurb: 'Who can take work: capacity, leave and current open load per agent.', source: '/desk/workforce/workload' },
  { id: 'agent-performance', title: 'Agent performance', blurb: 'Recognition, QA averages and response speed per agent.', source: '/desk/gamification/leaderboard' },
  { id: 'incoming-threads', title: 'Incoming threads', blurb: 'New tickets per day and the channels they arrived on.', source: '/desk/reports/analytics' },
  { id: 'lifecycle', title: 'Ticket lifecycle', blurb: 'Created and closed per day, and the stages tickets sit in.', source: '/desk/reports/analytics' },
  { id: 'reopened', title: 'Reopened tickets', blurb: 'Tickets that were closed and came back, with their last close.', source: '/desk/reports/analytics' },
  { id: 'resolution-time', title: 'Resolution time', blurb: 'How long tickets take to close: median, slowest, buckets.', source: '/desk/reports/analytics' },
  { id: 'response-time', title: 'Response time', blurb: 'How long the first agent reply takes: median, slowest, buckets.', source: '/desk/reports/analytics' },
  { id: 'sla-tickets', title: 'SLA tickets', blurb: 'Every sampled ticket against its policy, met or breached.', source: '/desk/reports/analytics' },
  { id: 'ticket-stages', title: 'Ticket stages', blurb: 'The queue by stage, from the sampled window.', source: '/desk/reports/analytics' },
]

export const REPORT_SCHEDULE_CADENCES = ['daily', 'weekly', 'monthly'] as const

/** Local-storage key for the custom "My dashboard" layout. The layout
 *  is saved in this browser only; there is no bridge-persisted layout
 *  yet (see README follow-ups). */
export const MY_DASHBOARD_KEY = 'priyo-cx-my-dashboard'

export function loadMyDashboard(): string[] {
  try {
    const raw = localStorage.getItem(MY_DASHBOARD_KEY)
    if (!raw) return ['stat-cards', 'daily-volume', 'queue-kpis']
    const parsed: unknown = JSON.parse(raw)
    if (!Array.isArray(parsed)) return ['stat-cards', 'daily-volume', 'queue-kpis']
    const known = new Set(WIDGETS.map((widget) => widget.id))
    return parsed.filter((id): id is string => typeof id === 'string' && known.has(id))
  } catch {
    return ['stat-cards', 'daily-volume', 'queue-kpis']
  }
}

export function saveMyDashboard(ids: string[]): void {
  try {
    localStorage.setItem(MY_DASHBOARD_KEY, JSON.stringify(ids))
  } catch {
    // A full or blocked store must not break the dashboard.
  }
}
