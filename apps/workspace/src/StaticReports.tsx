import {formatDateTime} from './datetime'
// Increment 24 — Static reports, report builder, scheduled reports.
//
// The nine static reports from the audit, each a real view over a
// bridge endpoint (see analyticsHelpers.STATIC_REPORTS), plus a report
// builder (pick a module, fields, filters and groupings) and stored
// report schedules. Scheduled reports fire in the background tick
// (Wave 3): the CSV is stored under Exports and emailed when a mailbox
// can send; any schedule can also be run now as a
// CSV download.

import { useEffect, useState } from 'react'
import {EmptyState,LoadingState} from './States'
import { ArrowLeft, CalendarClock, Download, FileText, Plus, Trash2 } from 'lucide-react'
import { api, dateTime } from './types'
import { AreaChart, BarList, CHART_COLORS, DonutChart } from './charts'
import {
  STATIC_REPORTS, downloadCsv, formatMinutes, groupRows, minutesSummary,
} from './analyticsHelpers'
import type {
  AnalyticsResponse, ChannelReport, CsatReport, GroupItem, GrowthResponse,
  KbFeedback, Leaderboard, QueueHealth, ReportSchedule, TimeReport, Workload,
} from './analyticsHelpers'

const channelNames: Record<string, string> = { email: 'Email', whatsapp: 'WhatsApp', facebook: 'Facebook', messenger: 'Messenger', instagram: 'Instagram', telegram: 'Telegram', sms: 'SMS', phone: 'Phone', web: 'Web', x: 'X', chat: 'Live chat', api: 'API channel', widget: 'Support widget', team: 'Created by team', other: 'Other' }
const channelColors: Record<string, string> = { email: CHART_COLORS.primary, whatsapp: CHART_COLORS.success, facebook: CHART_COLORS.email, telegram: CHART_COLORS.info, sms: CHART_COLORS.warning, phone: CHART_COLORS.avatar, web: CHART_COLORS.muted, x: CHART_COLORS.error, chat: CHART_COLORS.success }
const timeCategoryNames: Record<string, string> = { investigation: 'Investigation', customer_call: 'Customer call', escalation: 'Escalation', resolution: 'Resolution' }

type Bundle = {
  analytics: AnalyticsResponse | null
  queue: QueueHealth | null
  csat: CsatReport | null
  board: Leaderboard | null
  time: TimeReport | null
  channels: ChannelReport | null
  kb: KbFeedback | null
  growth: GrowthResponse | null
  groups: GroupItem[]
}

const emptyBundle: Bundle = { analytics: null, queue: null, csat: null, board: null, time: null, channels: null, kb: null, growth: null, groups: [] }

function SlaStatus({ value }: { value: string }) {
  return <span className={'analytics-status analytics-status-' + value}>{value.replace('_', ' ')}</span>
}

function Availability({ groups }: { groups: GroupItem[] }) {
  const [groupId, setGroupId] = useState<number>(groups[0]?.id ?? 0)
  const [workload, setWorkload] = useState<Workload | null>(null)
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)
  useEffect(() => {
    if (!groupId) return
    let cancelled = false
    setLoading(true)
    setError('')
    api<Workload>(`/desk/workforce/workload?group_id=${groupId}`)
      .then((data) => { if (!cancelled) setWorkload(data) })
      .catch((e: unknown) => { if (!cancelled) setError(e instanceof Error ? e.message : 'Could not load availability.') })
      .finally(() => { if (!cancelled) setLoading(false) })
    return () => { cancelled = true }
  }, [groupId])
  if (groups.length === 0) return <EmptyState compact>No support department is visible to your account.</EmptyState>
  return (
    <div>
      <label className="analytics-range">
        Department
        <select aria-label="Department" value={groupId} onChange={(e) => setGroupId(Number(e.target.value))}>
          {groups.map((group) => <option key={group.id} value={group.id}>{group.name}</option>)}
        </select>
      </label>
      {loading && <LoadingState>Reading availability…</LoadingState>}
      {error && <p className="desk-error" role="alert">{error}</p>}
      {workload && workload.agents.length === 0 && <EmptyState compact>No capacity profiles exist for this department yet — availability is set under Operations → Coverage.</EmptyState>}
      {workload && workload.agents.length > 0 && (
        <table className="analytics-table">
          <thead><tr><th>Agent</th><th>Open tickets</th><th>Cap</th><th>On leave</th><th>Available</th></tr></thead>
          <tbody>
            {workload.agents.map((agent) => (
              <tr key={agent.agent_id}>
                <td>Team member</td>
                <td>{agent.open_tickets}</td>
                <td>{agent.max_open_tickets}</td>
                <td>{agent.on_leave ? 'Yes' : 'No'}</td>
                <td>{agent.available_for_routing ? 'Yes' : 'No'}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      <p className="analytics-note">Availability combines the agent capacity profile, current leave and the open load counted from their tickets. An agent at or over their cap, or on leave, is not available for routing.</p>
    </div>
  )
}

function ReportBody({ id, bundle }: { id: string; bundle: Bundle }) {
  const { analytics, csat, board, time, channels, kb, growth, groups } = bundle
  if (id === 'agent-availability') return <Availability groups={groups} />
  if (id === 'agent-performance') {
    if (!board && !analytics) return <EmptyState compact>Agent performance is unavailable right now.</EmptyState>
    const perAgent: { label: string; value: number; detail: string }[] = []
    if (analytics) {
      const byOwner = new Map<number, number[]>()
      for (const row of analytics.rows) {
        if (row.owner_id === null || row.first_response_at === null || row.created_at === null) continue
        const minutes = (Date.parse(row.first_response_at) - Date.parse(row.created_at)) / 60000
        if (Number.isFinite(minutes) && minutes >= 0) {
          const list = byOwner.get(row.owner_id) ?? []
          list.push(minutes)
          byOwner.set(row.owner_id, list)
        }
      }
      for (const [, values] of [...byOwner.entries()].sort((a, b) => b[1].length - a[1].length).slice(0, 10)) {
        const summary = minutesSummary(values)
        perAgent.push({ label: 'Team member', value: summary.median ?? 0, detail: `Median first response ${formatMinutes(summary.median)} · ${values.length} tickets` })
      }
    }
    return (
      <div className="chart-grid">
        {board && board.agents.length > 0 && (
          <BarList title="Quality recognition" subtitle="Agent XP and level, with QA averages where reviews exist" rows={board.agents.slice(0, 10).map((a) => ({ label: 'Team member', value: a.xp, detail: `${a.xp} XP · Lv ${a.level} · ${a.qa_average !== null ? `QA ${a.qa_average}% (${a.qa_count})` : `${a.guided_resolutions} guided`}`, color: CHART_COLORS.primary }))} footnote={board.policy} />
        )}
        {perAgent.length > 0 && (
          <BarList title="Median first response per agent" subtitle="From the sampled window; lower is faster" rows={perAgent.map((row) => ({ ...row, color: CHART_COLORS.info }))} footnote="Only tickets with a recorded first response are counted." />
        )}
        {perAgent.length === 0 && <EmptyState compact>No sampled ticket has a recorded first response yet.</EmptyState>}
      </div>
    )
  }
  if (id === 'incoming-threads') {
    if (!analytics) return <EmptyState compact>Incoming threads is unavailable right now.</EmptyState>
    return (
      <div className="chart-grid">
        <AreaChart title="New tickets per day" series={[{ name: 'Created', color: CHART_COLORS.primary, values: analytics.daily.map((day) => day.created) }]} labels={analytics.daily.map((day) => day.date)} />
        {channels && <DonutChart title="Open workload by channel" totalLabel="open or pending tickets" segments={Object.entries(channels.channels).map(([key, count]) => ({ label: channelNames[key] || key, value: count, color: channelColors[key] || CHART_COLORS.muted }))} />}
      </div>
    )
  }
  if (id === 'lifecycle') {
    if (!analytics) return <EmptyState compact>Lifecycle is unavailable right now.</EmptyState>
    return (
      <div className="chart-grid">
        <AreaChart title="Created and closed per day" series={[{ name: 'Created', color: CHART_COLORS.primary, values: analytics.daily.map((day) => day.created) }, { name: 'Closed', color: CHART_COLORS.muted, values: analytics.daily.map((day) => day.closed) }]} labels={analytics.daily.map((day) => day.date)} />
        <BarList title="Ticket stages" subtitle={`${analytics.tickets_considered} tickets in the window`} rows={Object.entries(analytics.stages).map(([stage, count]) => ({ label: stage, value: count, color: stage === 'closed' ? CHART_COLORS.muted : CHART_COLORS.primary }))} footnote="Stages of the sampled tickets." />
      </div>
    )
  }
  if (id === 'reopened') {
    if (!analytics) return <EmptyState compact>Reopened tickets is unavailable right now.</EmptyState>
    if (analytics.reopened.total === 0) return <EmptyState compact>No sampled ticket was closed and reopened in this window.</EmptyState>
    return (
      <div>
        <p className="analytics-note">{analytics.reopened.total} reopened ticket{analytics.reopened.total === 1 ? '' : 's'} in the sampled window — open now, with a recorded last close.</p>
        <table className="analytics-table">
          <thead><tr><th>Ticket</th><th>Title</th><th>Last closed</th></tr></thead>
          <tbody>
            {analytics.reopened.tickets.map((ticket) => (
              <tr key={ticket.id}>
                <td><a href={'#tickets?ticket=' + ticket.id}>#{ticket.number}</a></td>
                <td>{ticket.title}</td>
                <td>{dateTime(ticket.last_close_at)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    )
  }
  if (id === 'resolution-time' || id === 'response-time') {
    if (!analytics) return <EmptyState compact>This report is unavailable right now.</EmptyState>
    const block = id === 'response-time' ? analytics.response : analytics.resolution
    const title = id === 'response-time' ? 'First response' : 'Resolution'
    const buckets = Object.entries(block.buckets).map(([key, value]) => ({
      label: key === 'under_1h' ? 'Under 1 hour' : key === '1_to_4h' ? '1–4 hours' : key === '4_to_24h' ? '4–24 hours' : 'Over 24 hours',
      value,
      color: key === 'under_1h' ? CHART_COLORS.success : key === '1_to_4h' ? CHART_COLORS.primary : key === '4_to_24h' ? CHART_COLORS.warning : CHART_COLORS.error,
    }))
    return (
      <div>
        <BarList
          title={title}
          subtitle={`Recorded for ${block.recorded} of ${analytics.tickets_considered} tickets · Median ${formatMinutes(block.minutes.median)} · Average ${formatMinutes(block.minutes.average)} · Slowest 10% ${formatMinutes(block.minutes.p90)}`}
          rows={buckets}
          footnote={block.business_minutes.count > 0 ? `Business-hours minutes: median ${formatMinutes(block.business_minutes.median)} across ${block.business_minutes.count} tickets.` : 'No business-hours figures for these tickets; clock minutes are shown instead.'}
        />
        <p className="analytics-note">{block.not_recorded} ticket{block.not_recorded === 1 ? '' : 's'} in the window have no recorded {id === 'response-time' ? 'first response' : 'close'} time and are not in these numbers.</p>
      </div>
    )
  }
  if (id === 'sla-tickets') {
    if (!analytics) return <EmptyState compact>SLA tickets is unavailable right now.</EmptyState>
    if (analytics.sla.policies === 0) return <EmptyState compact>No SLA policy exists for the sampled departments yet — create one under Operations → SLA policies and this report fills in.</EmptyState>
    return (
      <div>
        <p className="analytics-note">
          First response — met {analytics.sla.first_response['met'] ?? 0}, breached {analytics.sla.first_response['breached'] ?? 0}, waiting {analytics.sla.first_response['waiting'] ?? 0}, no policy {analytics.sla.first_response['no_policy'] ?? 0}.
          Resolution — met {analytics.sla.resolution['met'] ?? 0}, breached {analytics.sla.resolution['breached'] ?? 0}, within target {analytics.sla.resolution['within'] ?? 0}.
        </p>
        {analytics.sla_rows.length === 0 ? (
          <EmptyState compact>No sampled tickets to list.</EmptyState>
        ) : (
          <table className="analytics-table">
            <thead><tr><th>Ticket</th><th>Title</th><th>Policy</th><th>First response</th><th>Resolution</th></tr></thead>
            <tbody>
              {analytics.sla_rows.map((row) => (
                <tr key={row.id}>
                  <td><a href={'#tickets?ticket=' + row.id}>#{row.number}</a></td>
                  <td>{row.title}</td>
                  <td>{row.policy ?? '—'}</td>
                  <td><SlaStatus value={row.first_response} /></td>
                  <td><SlaStatus value={row.resolution} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    )
  }
  if (id === 'ticket-stages') {
    if (!analytics) return <EmptyState compact>Ticket stages is unavailable right now.</EmptyState>
    return (
      <BarList title="Tickets by stage" subtitle={`${analytics.tickets_considered} tickets created in the last ${analytics.window_days} days`} rows={Object.entries(analytics.stages).map(([stage, count]) => ({ label: stage, value: count, color: stage === 'closed' ? CHART_COLORS.muted : CHART_COLORS.primary }))} footnote="Stages of the sampled tickets, not the whole queue." />
    )
  }
  void csat; void time; void kb; void growth
  return <EmptyState compact>Unknown report.</EmptyState>
}

type BuilderModule = 'tickets' | 'satisfaction' | 'time' | 'knowledge' | 'customers'
const BUILDER_MODULES: { id: BuilderModule; label: string }[] = [
  { id: 'tickets', label: 'Tickets' },
  { id: 'satisfaction', label: 'Satisfaction' },
  { id: 'time', label: 'Time & effort' },
  { id: 'knowledge', label: 'Knowledge feedback' },
  { id: 'customers', label: 'Customer growth' },
]
const TICKET_FIELDS = ['number', 'title', 'state', 'group_id', 'owner_id', 'priority_id', 'created_at', 'first_response_minutes', 'resolution_minutes'] as const
const TICKET_FIELD_LABELS: Record<string, string> = { number: 'Number', title: 'Title', state: 'Stage', group_id: 'Department', owner_id: 'Owner', priority_id: 'Priority', created_at: 'Created', first_response_minutes: 'First response (min)', resolution_minutes: 'Resolution (min)' }
const TICKET_GROUPINGS = ['none', 'state', 'group_id', 'priority_id', 'owner_id', 'day'] as const

function Builder({ bundle }: { bundle: Bundle }) {
  const [moduleId, setModuleId] = useState<BuilderModule>('tickets')
  const [fields, setFields] = useState<string[]>([...TICKET_FIELDS])
  const [grouping, setGrouping] = useState<string>('none')
  const [ran, setRan] = useState(false)
  const analytics = bundle.analytics

  function rowsForExport(): (string | number)[][] {
    if (moduleId === 'tickets' && analytics) {
      const header = fields.map((field) => TICKET_FIELD_LABELS[field] ?? field)
      const body = analytics.rows.map((row) => fields.map((field) => {
        if (field === 'first_response_minutes') return row.first_response_at && row.created_at ? Math.round((Date.parse(row.first_response_at) - Date.parse(row.created_at)) / 60000) : ''
        if (field === 'resolution_minutes') return row.close_at && row.created_at ? Math.round((Date.parse(row.close_at) - Date.parse(row.created_at)) / 60000) : ''
        if (field === 'created_at') return row.created_at ?? ''
        const value = row[field as keyof typeof row]
        return value === null || value === undefined ? '' : String(value)
      }))
      return [header, ...body]
    }
    if (moduleId === 'satisfaction' && bundle.csat) {
      return [['Stars', 'Responses'], ...[5, 4, 3, 2, 1].map((star) => [String(star), bundle.csat?.distribution[String(star)] ?? 0])]
    }
    if (moduleId === 'time' && bundle.time) {
      return [['Category', 'Minutes'], ...Object.entries(bundle.time.by_category).map(([cat, mins]) => [timeCategoryNames[cat] || cat, mins])]
    }
    if (moduleId === 'knowledge' && bundle.kb) {
      return [['Article', 'Views', 'Helpful', 'Not helpful'], ...bundle.kb.articles.map((a) => [a.title, a.views, a.helpful, a.not_helpful])]
    }
    if (moduleId === 'customers' && bundle.growth) {
      return [['Date', 'New customers', 'New agents'], ...bundle.growth.daily.map((day) => [day.date, day.customers, day.agents])]
    }
    return []
  }

  function grouped() {
    if (moduleId !== 'tickets' || !analytics || grouping === 'none') return null
    if (grouping === 'day') {
      return analytics.daily.map((day) => ({ key: day.date, count: day.created }))
    }
    return groupRows(analytics.rows, grouping)
  }

  const exportRows = rowsForExport()
  const groupedRows = grouped()

  return (
    <div className="report-builder">
      <p>Pick a module, the fields to include, and a grouping. The builder runs over live data — for tickets, a recent sample of tickets.</p>
      <div className="builder-form">
        <label>
          Module
          <select value={moduleId} onChange={(e) => { setModuleId(e.target.value as BuilderModule); setRan(false) }}>
            {BUILDER_MODULES.map((m) => <option key={m.id} value={m.id}>{m.label}</option>)}
          </select>
        </label>
        {moduleId === 'tickets' && (
          <>
            <fieldset>
              <legend>Fields</legend>
              {TICKET_FIELDS.map((field) => (
                <label key={field} className="builder-check">
                  <input type="checkbox" checked={fields.includes(field)} onChange={() => setFields((current) => current.includes(field) ? current.filter((item) => item !== field) : [...current, field])} />
                  {TICKET_FIELD_LABELS[field]}
                </label>
              ))}
            </fieldset>
            <label>
              Group by
              <select value={grouping} onChange={(e) => setGrouping(e.target.value)}>
                {TICKET_GROUPINGS.map((value) => (
                  <option key={value} value={value}>{value === 'none' ? 'No grouping' : value === 'day' ? 'Day created' : TICKET_FIELD_LABELS[value] ?? value}</option>
                ))}
              </select>
            </label>
          </>
        )}
        <button className="desk-primary" onClick={() => setRan(true)}>Run report</button>
      </div>

      {ran && exportRows.length === 0 && <EmptyState compact>Nothing to show for this module yet — the underlying report is empty or unavailable.</EmptyState>}
      {ran && groupedRows && (
        <div>
          <h3>Grouped by {grouping === 'day' ? 'day created' : grouping}</h3>
          <table className="analytics-table">
            <thead><tr><th>{grouping === 'day' ? 'Day' : grouping}</th><th>Tickets</th></tr></thead>
            <tbody>
              {groupedRows.map((row) => <tr key={row.key}><td>{row.key}</td><td>{row.count}</td></tr>)}
            </tbody>
          </table>
        </div>
      )}
      {ran && exportRows.length > 0 && (
        <div>
          <div className="analytics-actions">
            <button className="desk-secondary" onClick={() => downloadCsv(`priyo-cx-${moduleId}-report.csv`, exportRows)}>
              <Download size={15} /> Export CSV
            </button>
            <span>{exportRows.length - 1} rows{moduleId === 'tickets' && analytics?.sample_capped ? ' (first 1,000 of the window)' : ''}</span>
          </div>
          <table className="analytics-table">
            <thead><tr>{exportRows[0]?.map((cell) => <th key={String(cell)}>{cell}</th>)}</tr></thead>
            <tbody>
              {exportRows.slice(1, 51).map((row, index) => (
                <tr key={index}>{row.map((cell, cellIndex) => <td key={cellIndex}>{cell}</td>)}</tr>
              ))}
            </tbody>
          </table>
          {exportRows.length > 51 && <p className="analytics-note">Showing the first 50 rows; the CSV holds all {exportRows.length - 1}.</p>}
        </div>
      )}
    </div>
  )
}

function Schedules({ initialReportId }: { initialReportId?: string }) {
  const [schedules, setSchedules] = useState<ReportSchedule[]>([])
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(true)
  const [reportId, setReportId] = useState(initialReportId ?? 'sla-tickets')
  const [name, setName] = useState('')
  const [cadence, setCadence] = useState<'daily' | 'weekly' | 'monthly'>('weekly')
  const [dayOfWeek, setDayOfWeek] = useState(0)
  const [dayOfMonth, setDayOfMonth] = useState(1)
  const [recipients, setRecipients] = useState('')
  const [allowExternal, setAllowExternal] = useState(false)
  const [formError, setFormError] = useState('')
  const [busy, setBusy] = useState(false)
  const [exportsList, setExportsList] = useState<Array<{ id: string; filename: string; rows: number; delivery: string; generated_at: string }>>([])

  async function refresh() {
    setLoading(true)
    try {
      const data = await api<{ items: ReportSchedule[] }>('/desk/reports/schedules')
      setSchedules(data.items)
      const exportsData = await api<{ items: typeof exportsList }>('/desk/reports/exports')
      setExportsList(exportsData.items)
      setError('')
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not load scheduled reports.')
    } finally {
      setLoading(false)
    }
  }
  useEffect(() => { void refresh() }, [])

  async function create() {
    setFormError('')
    setBusy(true)
    try {
      const body = {
        report_id: reportId,
        name: name.trim(),
        cadence,
        day_of_week: cadence === 'weekly' ? dayOfWeek : null,
        day_of_month: cadence === 'monthly' ? dayOfMonth : null,
        recipients: recipients.split(',').map((address) => address.trim()).filter(Boolean),
        allow_external_recipients: allowExternal,
      }
      await api('/desk/reports/schedules', 'POST', body)
      setName('')
      setRecipients('')
      setAllowExternal(false)
      await refresh()
    } catch (e) {
      setFormError(e instanceof Error ? e.message : 'Could not save the schedule.')
    } finally {
      setBusy(false)
    }
  }

  async function runNow(id: string) {
    setBusy(true)
    try {
      await api(`/desk/reports/schedules/${id}/run-now`, 'POST', {})
      await refresh()
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not run the schedule.')
    } finally {
      setBusy(false)
    }
  }

  async function remove(id: string) {
    setBusy(true)
    try {
      await api(`/desk/reports/schedules/${id}/delete`, 'POST', {})
      await refresh()
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not delete the schedule.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <div>
      <p className="analytics-note">
        <CalendarClock size={14} /> Scheduled reports run on their cadence at 09:00 (Dhaka).
        Each run stores a CSV export below and emails the recipients when a sending mailbox is connected.
      </p>
      {loading && <LoadingState>Reading schedules…</LoadingState>}
      {error && <p className="desk-error" role="alert">{error}</p>}
      {schedules.length > 0 && (
        <table className="analytics-table">
          <thead><tr><th>Name</th><th>Report</th><th>Cadence</th><th>Next run</th><th>Recipients</th><th></th></tr></thead>
          <tbody>
            {schedules.map((schedule) => (
              <tr key={schedule.id}>
                <td>{schedule.data.name}</td>
                <td>{STATIC_REPORTS.find((r) => r.id === schedule.data.report_id)?.title ?? schedule.data.report_id}</td>
                <td>{schedule.data.cadence}{schedule.data.cadence === 'weekly' ? ` (day ${schedule.data.day_of_week})` : schedule.data.cadence === 'monthly' ? ` (day ${schedule.data.day_of_month})` : ''}</td>
                <td>{schedule.data.next_run_at ? formatDateTime(schedule.data.next_run_at,{labelled:true}) : '—'}</td>
                <td>{schedule.data.recipients.join(', ')}</td>
                <td><button className="desk-secondary" disabled={busy} onClick={() => void runNow(schedule.id)}>Run now</button>{' '}
                <button className="desk-secondary" disabled={busy} onClick={() => void remove(schedule.id)} aria-label={'Delete ' + schedule.data.name}><Trash2 size={14} /></button></td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {schedules.length === 0 && !loading && <EmptyState compact>No scheduled reports yet.</EmptyState>}
      {exportsList.length > 0 && (
        <>
          <h3>Exports</h3>
          <table className="analytics-table">
            <thead><tr><th>File</th><th>Rows</th><th>Delivery</th><th>Generated</th><th></th></tr></thead>
            <tbody>
              {exportsList.map((item) => (
                <tr key={item.id}>
                  <td>{item.filename}</td><td>{item.rows}</td><td>{item.delivery}</td>
                  <td>{formatDateTime(item.generated_at,{labelled:true})}</td>
                  <td><a className="desk-secondary" href={`/priyo/cx/desk/reports/exports/${item.id}.csv`}>Download CSV</a></td>
                </tr>
              ))}
            </tbody>
          </table>
        </>
      )}

      <form className="analytics-form" onSubmit={(e) => { e.preventDefault(); void create() }}>
        <h3>New scheduled report</h3>
        <fieldset disabled={busy}>
          <label>Report
            <select value={reportId} onChange={(e) => setReportId(e.target.value)}>
              {STATIC_REPORTS.map((report) => <option key={report.id} value={report.id}>{report.title}</option>)}
            </select>
          </label>
          <label>Name<input required minLength={1} maxLength={120} value={name} onChange={(e) => setName(e.target.value)} placeholder="Weekly SLA digest" /></label>
          <label>Cadence
            <select value={cadence} onChange={(e) => setCadence(e.target.value as 'daily' | 'weekly' | 'monthly')}>
              <option value="daily">Daily</option>
              <option value="weekly">Weekly</option>
              <option value="monthly">Monthly</option>
            </select>
          </label>
          {cadence === 'weekly' && (
            <label>Day of week
              <select value={dayOfWeek} onChange={(e) => setDayOfWeek(Number(e.target.value))}>
                {['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday'].map((day, index) => <option key={day} value={index}>{day}</option>)}
              </select>
            </label>
          )}
          {cadence === 'monthly' && (
            <label>Day of month<input type="number" min={1} max={28} value={dayOfMonth} onChange={(e) => setDayOfMonth(Number(e.target.value))} /></label>
          )}
          <label>Recipients (comma-separated staff email addresses)<input required value={recipients} onChange={(e) => setRecipients(e.target.value)} placeholder="lead@priyo.com" /></label>
          <label className="analytics-check"><input type="checkbox" checked={allowExternal} onChange={(e) => setAllowExternal(e.target.checked)} /> I approve sending this report to recipients who are not staff (recorded in the audit log)</label>
        </fieldset>
        {formError && <p className="desk-error" role="alert">{formError}</p>}
        <button type="submit" className="desk-primary" disabled={busy}><Plus size={15} /> {busy ? 'Saving…' : 'Save schedule'}</button>
      </form>
    </div>
  )
}

export default function StaticReports({ preview }: { preview: boolean }) {
  const [bundle, setBundle] = useState<Bundle>(emptyBundle)
  const [errors, setErrors] = useState<Record<string, string>>({})
  const [loading, setLoading] = useState(true)
  const [view, setView] = useState<string>('list')
  /* Last run per report, recorded in this session when a report is
     opened or run now. A report never opened here reads "Never run" —
     never a dash, never a fabricated date. */
  const [lastRun, setLastRun] = useState<Record<string, string>>({})
  const [scheduleFor, setScheduleFor] = useState<string | null>(null)
  function openReport(id: string) { setLastRun(old => ({ ...old, [id]: new Date().toISOString() })); setView(id) }

  useEffect(() => {
    let cancelled = false
    async function load() {
      setLoading(true)
      const next: Bundle = { ...emptyBundle }
      const nextErrors: Record<string, string> = {}
      const fetch = async <T,>(key: keyof Bundle, path: string) => {
        try {
          const value = await api<T>(path)
          if (key === 'groups') {
            next.groups = value as unknown as GroupItem[]
          } else {
            (next as Record<string, unknown>)[key] = value
          }
        } catch (e) {
          nextErrors[key] = e instanceof Error ? e.message : 'Could not load this section.'
        }
      }
      await Promise.all([
        fetch<AnalyticsResponse>('analytics', '/desk/reports/analytics?days=30&include_rows=true'),
        fetch<QueueHealth>('queue', '/desk/reports/queue-health'),
        fetch<CsatReport>('csat', '/desk/reports/csat'),
        fetch<Leaderboard>('board', '/desk/gamification/leaderboard'),
        fetch<TimeReport>('time', '/desk/reports/time'),
        fetch<ChannelReport>('channels', '/desk/reports/channels'),
        fetch<KbFeedback>('kb', '/desk/reports/kb-feedback'),
        fetch<GrowthResponse>('growth', '/desk/reports/customer-growth?days=30'),
        fetch<GroupItem[]>('groups', '/groups'),
      ])
      if (cancelled) return
      setBundle(next)
      setErrors(nextErrors)
      setLoading(false)
    }
    void load()
    return () => { cancelled = true }
  }, [])

  const report = STATIC_REPORTS.find((item) => item.id === view)
  const exportCurrent = () => {
    if (!report || !bundle.analytics) return
    if (report.id === 'reopened') {
      downloadCsv('priyo-cx-reopened-tickets.csv', [['Ticket', 'Title', 'Last closed'], ...bundle.analytics.reopened.tickets.map((t) => [t.number, t.title, t.last_close_at])])
    } else if (report.id === 'sla-tickets') {
      downloadCsv('priyo-cx-sla-tickets.csv', [['Ticket', 'Title', 'Policy', 'First response', 'Resolution'], ...bundle.analytics.sla_rows.map((r) => [r.number, r.title, r.policy ?? '', r.first_response, r.resolution])])
    } else {
      downloadCsv(`priyo-cx-${report.id}.csv`, [['Date', 'Created', 'Closed'], ...bundle.analytics.daily.map((d) => [d.date, d.created, d.closed])])
    }
  }

  return (
    <div className="analytics-page">
      <header className="analytics-head">
        <div>
          <h2>Reports</h2>
          <p>{preview ? 'Synthetic workload for interface review.' : 'Nine standing reports, a builder for your own, and scheduled sends.'}</p>
        </div>
        <div className="queue-display-actions">
          {report && bundle.analytics && (
            <button className="desk-secondary" onClick={exportCurrent}><Download size={15} /> Export CSV</button>
          )}
          <button className="desk-primary" onClick={() => setView('builder')}><FileText size={15} /> Create new report</button>
          <button className="desk-secondary" onClick={() => setView('schedules')}><CalendarClock size={15} /> Scheduled reports</button>
        </div>
      </header>

      {loading ? (
        <LoadingState>Reading reports…</LoadingState>
      ) : view === 'builder' ? (
        <section aria-label="Report builder">
          <button className="desk-secondary" onClick={() => setView('list')}><ArrowLeft size={14} /> Back to reports</button>
          <h3 className="analytics-section-title">Create new report</h3>
          <Builder bundle={bundle} />
        </section>
      ) : view === 'schedules' ? (
        <section aria-label="Scheduled reports">
          <button className="desk-secondary" onClick={() => setView('list')}><ArrowLeft size={14} /> Back to reports</button>
          <h3 className="analytics-section-title">Scheduled reports</h3>
          <Schedules initialReportId={scheduleFor ?? undefined} />
        </section>
      ) : report ? (
        <section aria-label={report.title}>
          <button className="desk-secondary" onClick={() => setView('list')}><ArrowLeft size={14} /> All reports</button>
          <h3 className="analytics-section-title">{report.title}</h3>
          <p className="analytics-blurb">{report.blurb}</p>
          {errors['analytics'] && report.source === '/desk/reports/analytics' && (
            <div className="report-unavailable" role="status"><strong>{report.title} — Unavailable</strong><p>{errors['analytics']}</p></div>
          )}
          <ReportBody id={report.id} bundle={bundle} />
          {bundle.analytics?.sample_capped && <p className="analytics-note">This report is drawn from the first 1,000 tickets in the last 30 days; older tickets in the window are not counted.</p>}
        </section>
      ) : (
        <section aria-label="All reports">
          <h3 className="analytics-section-title">Report library</h3>
          <table className="analytics-table">
            <thead><tr><th>Report</th><th>Description</th><th>Last run</th><th>Data as of</th><th><span className="sr-only">Actions</span></th></tr></thead>
            <tbody>
              {STATIC_REPORTS.map((item) => (
                <tr key={item.id}>
                  <td><button type="button" className="text-button" onClick={() => openReport(item.id)}>{item.title}</button></td>
                  <td>{item.blurb}</td>
                  <td>{lastRun[item.id] ? dateTime(lastRun[item.id]) : 'Never run'}</td>
                  <td>{bundle.analytics ? dateTime(bundle.analytics.as_of) : 'Not loaded yet'}</td>
                  <td><div className="queue-display-actions"><button type="button" className="desk-secondary" onClick={() => openReport(item.id)}>Run now</button><button type="button" className="desk-secondary" onClick={() => { setScheduleFor(item.id); setView('schedules') }}>Schedule…</button></div></td>
                </tr>
              ))}
            </tbody>
          </table>
          {errors['analytics'] && (
            <div className="report-unavailable" role="status"><strong>Ticket analytics — Unavailable</strong><p>{errors['analytics']}</p><p>Most of these reports need the report data service. Try again later; if it keeps failing, an administrator should check the server log.</p></div>
          )}
          <p className="analytics-note">Each report covers the last 30 days unless it says otherwise, and every CSV export downloads the rows shown — nothing is sampled silently.</p>
        </section>
      )}
    </div>
  )
}
