// Increment 24 — Reports & analytics shell.
//
// Tabs: Overview (the increment-13/15 modern dashboard, unchanged in
// behaviour, plus the overdue / due-today / on-hold strip the audited
// Overview dashboard carries), Dashboards (HQ gallery), Reports (the
// nine static reports, builder, schedules), Live pulse (the
// Radar-equivalent realtime view) and Deep dive (advanced analytics).
// Route and nav wiring stay in App.tsx; this file only switches tabs.

import { useEffect, useRef, useState } from 'react'
import { RefreshCw, ChartNoAxesCombined, ArrowUpRight, Download, Pause, Play } from 'lucide-react'
import { api, dateTime } from './types'
import { reportSectionState } from './phase8Validation'
import { AreaChart, BarList, CHART_COLORS, DonutChart, LiveStatus, StatCard } from './charts'
import type { LiveState } from './charts'
import { seriesDelta, timeOfDay, trendAppend } from './chartMath'
import type { TrendPoint } from './chartMath'
import Dashboards from './Dashboards'
import StaticReports from './StaticReports'
import Pulse from './Pulse'
import DeepDive from './DeepDive'
import type { AnalyticsResponse, QueueHealth } from './analyticsHelpers'

type Summary = { counts: Record<string, number>; scope: string; as_of: string }
type CsatReport = { total_responses: number; average_rating: number | null; satisfied_percent: number | null; distribution: Record<string, number>; recent: { ticket_id: number; rating: number; comment: string; created_at: string }[]; scope: string }
type ChannelReport = { channels: Record<string, number>; as_of: string }
type Leaderboard = { agents: { agent_id: number; xp: number; level: number; qa_average: number | null; qa_count: number; guided_resolutions: number; badges: string[] }[]; policy: string }
type TimeReport = { total_minutes: number; billable_minutes: number; by_category: Record<string, number> }
const channelNames: Record<string, string> = { email: 'Email', whatsapp: 'WhatsApp', facebook: 'Facebook & Messenger', telegram: 'Telegram', sms: 'SMS', phone: 'Phone', web: 'Web', x: 'X', chat: 'Live chat' }
const channelColors: Record<string, string> = { email: CHART_COLORS.primary, whatsapp: CHART_COLORS.success, facebook: CHART_COLORS.email, telegram: CHART_COLORS.info, sms: CHART_COLORS.warning, phone: CHART_COLORS.avatar, web: CHART_COLORS.muted, x: CHART_COLORS.error, chat: CHART_COLORS.success }
const timeCategoryNames: Record<string, string> = { investigation: 'Investigation', customer_call: 'Customer call', escalation: 'Escalation', resolution: 'Resolution' }
/** Live refresh interval. Counts are cheap native searches; 30 seconds
 *  matches the live-chat socket ping and keeps the dashboard visibly live
 *  without hammering the bridge. Polling pauses while the tab is hidden. */
const REFRESH_MS = 30000
function csvCell(value: string | number) { const text = String(value); const safe = /^[=+\-@\t\r]/.test(text) ? "'" + text : text; return '"' + safe.replace(/"/g, '""') + '"' }

const TABS = [
  { id: 'overview', label: 'Overview' },
  { id: 'dashboards', label: 'Dashboards' },
  { id: 'reports', label: 'Reports' },
  { id: 'pulse', label: 'Live pulse' },
  { id: 'deep-dive', label: 'Deep dive' },
] as const
type TabId = (typeof TABS)[number]['id']

export default function Reports({ preview }: { preview: boolean }) {
  const [tab, setTab] = useState<TabId>('overview')
  const [data, setData] = useState<Summary | null>(null)
  const [csat, setCsat] = useState<CsatReport | null>(null)
  const [channels, setChannels] = useState<ChannelReport | null>(null)
  const [board, setBoard] = useState<Leaderboard | null>(null)
  const [timeReport, setTimeReport] = useState<TimeReport | null>(null)
  const [timeError, setTimeError] = useState('')
  const [csatError, setCsatError] = useState('')
  const [channelsError, setChannelsError] = useState('')
  const [boardError, setBoardError] = useState('')
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)
  const [liveState, setLiveState] = useState<LiveState>('live')
  const [lastGood, setLastGood] = useState<string | null>(null)
  const [paused, setPaused] = useState(false)
  const [trend, setTrend] = useState<TrendPoint[]>([])
  const [history, setHistory] = useState<AnalyticsResponse | null>(null)
  const [historyError, setHistoryError] = useState('')
  const [queue, setQueue] = useState<QueueHealth | null>(null)
  const [queueError, setQueueError] = useState('')

  async function load(isPoll = false) {
    if (isPoll) setLiveState('updating')
    setLoading(true)
    setError(''); setTimeError(''); setCsatError(''); setChannelsError(''); setBoardError('')
    try {
      const [summary, csatData, channelData, boardData, timeData] = await Promise.all([
        api<Summary>('/desk/reports'),
        api<CsatReport>('/desk/reports/csat').catch((err: unknown) => { setCsatError(err instanceof Error ? err.message : 'Could not load CSAT report.'); return null }),
        api<ChannelReport>('/desk/reports/channels').catch((err: unknown) => { setChannelsError(err instanceof Error ? err.message : 'Could not load channel report.'); return null }),
        api<Leaderboard>('/desk/gamification/leaderboard').catch((err: unknown) => { setBoardError(err instanceof Error ? err.message : 'Could not load quality recognition.'); return null }),
        api<TimeReport>('/desk/reports/time').catch((err: unknown) => { setTimeError(err instanceof Error ? err.message : 'Could not load time report.'); return null }),
      ])
      setData(summary); setCsat(csatData); setChannels(channelData); setBoard(boardData); setTimeReport(timeData)
      setLastGood(summary.as_of); setTrend((old) => trendAppend(old, { at: Date.now(), values: summary.counts })); setLiveState('live')
    } catch (e) {
      setError((e as Error).message); setLiveState((old) => (old === 'live' || old === 'updating' ? 'stale' : old))
    } finally {
      setLoading(false)
    }
  }

  /** Daily history + queue-health KPIs for the Overview tab. Fetched
   *  once per page open (and on manual refresh), not on the 30-second
   *  poll — a multi-day history does not change every half minute. */
  async function loadHistory() {
    try {
      setHistory(await api<AnalyticsResponse>('/desk/reports/analytics?days=30'))
      setHistoryError('')
    } catch (e) {
      setHistoryError(e instanceof Error ? e.message : 'Could not load daily history.')
    }
    try {
      setQueue(await api<QueueHealth>('/desk/reports/queue-health'))
      setQueueError('')
    } catch (e) {
      setQueueError(e instanceof Error ? e.message : 'Could not load queue health.')
    }
  }

  const loadRef = useRef(load)
  loadRef.current = load
  useEffect(() => { void load(); void loadHistory() }, [])
  useEffect(() => {
    if (paused) return
    const timer = setInterval(() => { if (!document.hidden) void loadRef.current(true) }, REFRESH_MS)
    const onVisible = () => { if (!document.hidden) void loadRef.current(true) }
    document.addEventListener('visibilitychange', onVisible)
    return () => { clearInterval(timer); document.removeEventListener('visibilitychange', onVisible) }
  }, [paused])

  function exportCsv() {
    if (!data) return
    const lines = [['Section', 'Metric', 'Value'].map(csvCell).join(',')]
    for (const [k, v] of Object.entries(data.counts)) lines.push(['Queue', k, v].map(csvCell).join(','))
    if (channels) for (const [k, v] of Object.entries(channels.channels)) lines.push(['Open by channel', channelNames[k] || k, v].map(csvCell).join(','))
    if (csat) {
      lines.push(['CSAT', 'Total responses', csat.total_responses].map(csvCell).join(','))
      if (csat.average_rating !== null) lines.push(['CSAT', 'Average rating', csat.average_rating].map(csvCell).join(','))
      if (csat.satisfied_percent !== null) lines.push(['CSAT', 'Satisfied %', csat.satisfied_percent].map(csvCell).join(','))
    }
    if (timeReport) {
      lines.push(['Time & effort', 'Total minutes', timeReport.total_minutes].map(csvCell).join(','))
      lines.push(['Time & effort', 'Billable minutes', timeReport.billable_minutes].map(csvCell).join(','))
      for (const [k, v] of Object.entries(timeReport.by_category)) lines.push(['Time by category (minutes)', timeCategoryNames[k] || k, v].map(csvCell).join(','))
    }
    if (queue) {
      lines.push(['Queue health', 'Overdue', queue.overdue].map(csvCell).join(','))
      lines.push(['Queue health', 'Due today', queue.due_today].map(csvCell).join(','))
      lines.push(['Queue health', 'On hold', queue.on_hold].map(csvCell).join(','))
      lines.push(['Queue health', 'Unassigned due within the hour', queue.unassigned_due_1h].map(csvCell).join(','))
    }
    if (history) for (const day of history.daily) {
      lines.push(['Daily volume', day.date + ' created', day.created].map(csvCell).join(','))
      lines.push(['Daily volume', day.date + ' closed', day.closed].map(csvCell).join(','))
    }
    const blob = new Blob([lines.join('\n')], { type: 'text/csv;charset=utf-8' })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = `priyo-cx-report-${new Date().toISOString().slice(0, 10)}.csv`
    a.click()
    URL.revokeObjectURL(url)
  }

  const labels: Record<string, string> = { open: 'New and open tickets', unassigned: 'Unassigned new and open', high_priority: 'High-priority new and open', closed: 'Closed tickets' }
  const views: Record<string, string> = { open: 'open', unassigned: 'unassigned', high_priority: 'high_priority', closed: 'closed' }
  const spark = (key: string) => trend.map((point) => point.values[key] ?? 0)
  const trendLabels = trend.map((point) => timeOfDay(new Date(point.at).toISOString()))

  return (
    <section className="desk-reports">
      <header>
        <div>
          <h1>Reports &amp; analytics</h1>
          <p>{preview ? 'Synthetic workload for interface review.' : 'Current workload from native ticket records.'}</p>
          {preview && <span className="desk-sample">Sample workload · synthetic records</span>}
        </div>
        <div className="queue-display-actions">
          {data && tab === 'overview' && <button className="desk-secondary" onClick={exportCsv}><Download size={15} />Export CSV</button>}
          {tab === 'overview' && <button className="desk-secondary" disabled={loading} onClick={() => { void load(); void loadHistory() }}><RefreshCw size={15} className={loading ? 'spin' : ''} />Refresh</button>}
          {tab === 'overview' && <button className="desk-secondary" onClick={() => setPaused((v) => !v)} aria-pressed={paused}>{paused ? <Play size={15} /> : <Pause size={15} />}{paused ? 'Resume live updates' : 'Pause live updates'}</button>}
        </div>
      </header>

      <nav className="analytics-tabs" aria-label="Reports sections" role="tablist">
        {TABS.map((item) => (
          <button key={item.id} role="tab" aria-selected={tab === item.id} className={tab === item.id ? 'selected' : ''} onClick={() => setTab(item.id)}>
            {item.label}
          </button>
        ))}
      </nav>

      {tab === 'dashboards' && <Dashboards preview={preview} />}
      {tab === 'reports' && <StaticReports preview={preview} />}
      {tab === 'pulse' && <Pulse preview={preview} />}
      {tab === 'deep-dive' && <DeepDive preview={preview} />}

      {tab === 'overview' && (
        <>
          {error && <p className="desk-error" role="alert">{error}</p>}
          {!data ? (
            <div className="desk-empty" role="status"><ChartNoAxesCombined size={30} />{loading ? 'Reading current ticket counts…' : 'Reporting is unavailable. Try refreshing.'}</div>
          ) : (
            <>
              <div className="report-scope">{preview ? 'Synthetic tickets in this local preview' : data.scope}<LiveStatus state={liveState} updatedAt={lastGood} error={error || undefined} /></div>
              <div className="stat-grid" aria-label="Queue headline metrics">{Object.entries(labels).map(([key, title]) => <StatCard key={key} label={title} value={data.counts[key] ?? 0} delta={seriesDelta(trend, key)} spark={spark(key)} href={'#tickets?view=' + views[key]} />)}</div>

              {queue && (
                <ul className="analytics-kpis" aria-label="Queue health now">
                  <li><strong>{queue.overdue.toLocaleString()}</strong><span>Overdue</span></li>
                  <li><strong>{queue.due_today.toLocaleString()}</strong><span>Due today</span></li>
                  <li><strong>{queue.on_hold.toLocaleString()}</strong><span>On hold</span></li>
                  <li><strong>{queue.unassigned_due_1h.toLocaleString()}</strong><span>Unassigned due within the hour</span></li>
                </ul>
              )}
              {queueError && <p className="analytics-note" role="status">Queue health is unavailable: {queueError}</p>}

              <div className="chart-grid">
                <AreaChart title="Queue trend — live" series={[{ name: 'Open', color: CHART_COLORS.primary, values: spark('open') }, { name: 'Unassigned', color: CHART_COLORS.warning, values: spark('unassigned') }, { name: 'High priority', color: CHART_COLORS.error, values: spark('high_priority') }, { name: 'Closed', color: CHART_COLORS.muted, values: spark('closed') }]} labels={trendLabels} />
                {channels && <DonutChart title="Open workload by channel" totalLabel="open tickets" segments={Object.entries(channels.channels).map(([key, count]) => ({ label: channelNames[key] || key, value: count, color: channelColors[key] || CHART_COLORS.muted }))} />}
              </div>
              {channels && <p className="chart-note">Channel totals link to the matching queue: {Object.entries(channels.channels).map(([key]) => channelNames[key] || key).join(', ')}. Counts refresh every {REFRESH_MS / 1000} seconds while this page is open; the trend above records each refresh since the page opened.</p>}
              {reportSectionState(!!channels, channelsError) === 'unavailable' && <div className="report-unavailable" role="status"><strong>Open workload by channel — Unavailable</strong><p>Scope: open tickets by native channel. {channelsError}</p><button type="button" className="desk-secondary" disabled={loading} onClick={() => void load()}>Retry reports</button></div>}

              {history && history.tickets_considered > 0 && (
                <div className="chart-grid">
                  <AreaChart title="Daily volume — last 30 days" series={[{ name: 'Created', color: CHART_COLORS.primary, values: history.daily.map((day) => day.created) }, { name: 'Closed', color: CHART_COLORS.muted, values: history.daily.map((day) => day.closed) }]} labels={history.daily.map((day) => day.date)} />
                </div>
              )}
              {historyError && <p className="analytics-note" role="status">Daily history is unavailable: {historyError}</p>}
              {history && history.tickets_considered === 0 && <p className="analytics-note" role="status">No tickets were created in the last 30 days, so there is no daily history to draw.</p>}

              <div className="chart-grid">
                {csat && <BarList title="Customer satisfaction (CSAT)" subtitle={csat.average_rating !== null ? `Avg ${csat.average_rating} / 5 · ${csat.satisfied_percent}% satisfied · ${csat.total_responses} responses` : `${csat.total_responses} responses · No ratings yet`} rows={[5, 4, 3, 2, 1].map((star) => ({ label: `${star} star${star === 1 ? '' : 's'}`, value: csat.distribution[String(star)] ?? 0, color: star >= 4 ? CHART_COLORS.success : star === 3 ? CHART_COLORS.warning : CHART_COLORS.error }))} footnote="Satisfaction responses in accessible departments." />}
                {timeReport && <BarList title="Time & effort" subtitle={`${timeReport.total_minutes.toLocaleString()} min total · ${timeReport.billable_minutes.toLocaleString()} min billable`} rows={[{ label: 'Total logged time', value: timeReport.total_minutes, color: CHART_COLORS.primary }, { label: 'Billable time', value: timeReport.billable_minutes, color: CHART_COLORS.success }, ...Object.entries(timeReport.by_category).map(([cat, mins]) => ({ label: timeCategoryNames[cat] || cat, value: mins, color: CHART_COLORS.info }))]} footnote="Minutes logged in accessible departments." />}
              </div>
              {timeError && <div className="desk-error" role="alert">Time &amp; effort report unavailable: {timeError}</div>}
              {csat && csat.recent.filter((r) => r.comment).length > 0 && <div className="report-table"><div className="report-table-heading"><strong>Recent satisfaction comments</strong><span>{csat.total_responses} responses</span><span>Latest first</span></div>{csat.recent.filter((r) => r.comment).slice(0, 5).map((r) => <div className="report-row" key={r.ticket_id}><a href={'#tickets?ticket=' + r.ticket_id}>#{r.ticket_id} · {r.rating}/5<ArrowUpRight size={14} /></a><span>{r.comment}</span><time>{dateTime(r.created_at)}</time></div>)}</div>}
              {reportSectionState(!!csat, csatError) === 'unavailable' && <div className="report-unavailable" role="status"><strong>Customer satisfaction (CSAT) — Unavailable</strong><p>Scope: satisfaction responses in accessible departments. {csatError}</p><button type="button" className="desk-secondary" disabled={loading} onClick={() => void load()}>Retry reports</button></div>}
              {board && board.agents.length > 0 && <BarList title="Quality recognition" subtitle="Agent XP and level, with QA averages where reviews exist" rows={board.agents.slice(0, 10).map((a) => ({ label: `Agent #${a.agent_id}${a.badges.length ? ` · ${a.badges.join(', ')}` : ''}`, value: a.xp, detail: `${a.xp} XP · Lv ${a.level} · ${a.qa_average !== null ? `QA ${a.qa_average}% (${a.qa_count})` : `${a.guided_resolutions} guided`}`, color: CHART_COLORS.primary }))} footnote={board.policy} />}
              {reportSectionState(!!board, boardError) === 'unavailable' && <div className="report-unavailable" role="status"><strong>Quality recognition — Unavailable</strong><p>Scope: agent XP, level and QA averages. {boardError}</p><button type="button" className="desk-secondary" disabled={loading} onClick={() => void load()}>Retry reports</button></div>}
              <p className="report-explanation">These measures overlap. High-priority and unassigned tickets can also be part of the open workload. Counts reflect native account access and are read sequentially. The queue trend records one point per refresh while this page is open; the daily-volume chart above it is real multi-day history from the analytics endpoint, not the session trend.</p>
            </>
          )}
        </>
      )}
    </section>
  )
}
