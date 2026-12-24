// Increment 24 — HQ dashboard gallery, widget library, custom dashboard.
//
// Ten prebuilt dashboards (see analyticsHelpers.DASHBOARDS) plus a
// "My dashboard" the agent composes from the widget library. Every
// widget is fed by a live bridge endpoint; a widget with no data shows
// its empty or unavailable state, never an invented number. The custom
// layout is saved in this browser only (localStorage, see
// analyticsHelpers.MY_DASHBOARD_KEY).

import { useEffect, useState } from 'react'
import {EmptyState,LoadingState} from './States'
import { LayoutDashboard, Plus } from 'lucide-react'
import { api } from './types'
import { reportSectionState } from './phase8Validation'
import { AreaChart, BarList, CHART_COLORS, DonutChart } from './charts'
import {
  DASHBOARDS, WIDGETS, loadMyDashboard, saveMyDashboard,
  formatMinutes,
} from './analyticsHelpers'
import type {
  AnalyticsResponse, ChannelReport, ChatAnalytics, CsatReport, GroupItem, GrowthResponse,
  KbFeedback, Leaderboard, QueueHealth, Summary, TimeReport,
} from './analyticsHelpers'

const channelNames: Record<string, string> = { email: 'Email', whatsapp: 'WhatsApp', facebook: 'Facebook', messenger: 'Messenger', instagram: 'Instagram', telegram: 'Telegram', sms: 'SMS', phone: 'Phone', web: 'Web', x: 'X', chat: 'Live chat', api: 'API channel', widget: 'Support widget', team: 'Created by team', other: 'Other' }
const channelColors: Record<string, string> = { email: CHART_COLORS.primary, whatsapp: CHART_COLORS.success, facebook: CHART_COLORS.email, telegram: CHART_COLORS.info, sms: CHART_COLORS.warning, phone: CHART_COLORS.avatar, web: CHART_COLORS.muted, x: CHART_COLORS.error, chat: CHART_COLORS.success }
const timeCategoryNames: Record<string, string> = { investigation: 'Investigation', customer_call: 'Customer call', escalation: 'Escalation', resolution: 'Resolution' }

type Bundle = {
  summary: Summary | null
  channels: ChannelReport | null
  csat: CsatReport | null
  board: Leaderboard | null
  time: TimeReport | null
  analytics: AnalyticsResponse | null
  queue: QueueHealth | null
  kb: KbFeedback | null
  growth: GrowthResponse | null
  groups: GroupItem[] | null
  chat: ChatAnalytics | null
}

const emptyBundle: Bundle = { summary: null, channels: null, csat: null, board: null, time: null, analytics: null, queue: null, kb: null, growth: null, groups: null, chat: null }

function happinessSegments(csat: CsatReport): { label: string; value: number; color: string }[] {
  const dist = csat.distribution
  const good = (dist['5'] ?? 0) + (dist['4'] ?? 0)
  const okay = dist['3'] ?? 0
  const bad = (dist['2'] ?? 0) + (dist['1'] ?? 0)
  return [
    { label: 'Good (4–5 stars)', value: good, color: CHART_COLORS.success },
    { label: 'Okay (3 stars)', value: okay, color: CHART_COLORS.warning },
    { label: 'Bad (1–2 stars)', value: bad, color: CHART_COLORS.error },
  ]
}

function Widget({ id, bundle }: { id: string; bundle: Bundle }) {
  const { summary, channels, csat, board, time, analytics, queue, kb, growth, chat } = bundle
  if (id === 'stat-cards') {
    if (!summary) return <EmptyState compact>Queue headline is unavailable right now.</EmptyState>
    // Plain headline cards, not the session StatCard: a dashboard has no
    // session trend, so a "since opened" delta would be a made-up number.
    const labels: Record<string, string> = { open: 'New and open tickets', unassigned: 'Unassigned new and open', high_priority: 'High-priority new and open', closed: 'Closed tickets' }
    return (
      <div className="stat-grid" aria-label="Queue headline metrics">
        {Object.entries(labels).map(([key, title]) => (
          <div className="stat-card" key={key}>
            <span className="stat-label">{title}</span>
            <strong className="stat-value">{(summary.counts[key] ?? 0).toLocaleString()}</strong>
          </div>
        ))}
      </div>
    )
  }
  if (id === 'daily-volume') {
    if (!analytics) return <EmptyState compact>Daily volume is unavailable right now.</EmptyState>
    if (analytics.tickets_considered === 0) return <EmptyState compact>No tickets were created in the last {analytics.window_days} days.</EmptyState>
    return (
      <AreaChart
        title="Daily volume"
        series={[
          { name: 'Created', color: CHART_COLORS.primary, values: analytics.daily.map((day) => day.created) },
          { name: 'Closed', color: CHART_COLORS.muted, values: analytics.daily.map((day) => day.closed) },
        ]}
        labels={analytics.daily.map((day) => day.date)}
      />
    )
  }
  if (id === 'channel-donut') {
    if (!channels) return <EmptyState compact>Workload by channel is unavailable right now.</EmptyState>
    return <DonutChart title="Open workload by channel" totalLabel="open or pending tickets" segments={Object.entries(channels.channels).map(([key, count]) => ({ label: channelNames[key] || key, value: count, color: channelColors[key] || CHART_COLORS.muted }))} />
  }
  if (id === 'happiness-donut') {
    if (!csat) return <EmptyState compact>Customer satisfaction is unavailable right now.</EmptyState>
    if (csat.total_responses === 0) return <EmptyState compact>No satisfaction responses yet — the happiness rate appears once customers rate a resolved request.</EmptyState>
    return <DonutChart title="Customer satisfaction" totalLabel="responses" segments={happinessSegments(csat)} />
  }
  if (id === 'csat-bars') {
    if (!csat) return <EmptyState compact>Satisfaction breakdown is unavailable right now.</EmptyState>
    return (
      <BarList
        title="Customer satisfaction (CSAT)"
        subtitle={csat.average_rating !== null ? `Avg ${csat.average_rating} / 5 · ${csat.satisfied_percent}% satisfied · ${csat.total_responses} responses` : `${csat.total_responses} responses · No ratings yet`}
        rows={[5, 4, 3, 2, 1].map((star) => ({ label: `${star} star${star === 1 ? '' : 's'}`, value: csat.distribution[String(star)] ?? 0, color: star >= 4 ? CHART_COLORS.success : star === 3 ? CHART_COLORS.warning : CHART_COLORS.error }))}
        footnote="Satisfaction responses in accessible departments."
      />
    )
  }
  if (id === 'time-bars') {
    if (!time) return <EmptyState compact>Time & effort is unavailable right now.</EmptyState>
    return (
      <BarList
        title="Time & effort"
        subtitle={`${time.total_minutes.toLocaleString()} min total · ${time.billable_minutes.toLocaleString()} min billable`}
        rows={[
          { label: 'Total logged time', value: time.total_minutes, color: CHART_COLORS.primary },
          { label: 'Billable time', value: time.billable_minutes, color: CHART_COLORS.success },
          ...Object.entries(time.by_category).map(([cat, mins]) => ({ label: timeCategoryNames[cat] || cat, value: mins, color: CHART_COLORS.info })),
        ]}
        footnote="Minutes logged in accessible departments."
      />
    )
  }
  if (id === 'leaderboard') {
    if (!board) return <EmptyState compact>Quality recognition is unavailable right now.</EmptyState>
    if (board.agents.length === 0) return <EmptyState compact>No agent recognition yet.</EmptyState>
    return (
      <BarList
        title="Quality recognition"
        subtitle="Agent XP and level, with QA averages where reviews exist"
        rows={board.agents.slice(0, 10).map((a) => ({ label: `Team member${a.badges.length ? ` · ${a.badges.join(', ')}` : ''}`, value: a.xp, detail: `${a.xp} XP · Lv ${a.level} · ${a.qa_average !== null ? `QA ${a.qa_average}% (${a.qa_count})` : `${a.guided_resolutions} guided`}`, color: CHART_COLORS.primary }))}
        footnote={board.policy}
      />
    )
  }
  if (id === 'sla-donut') {
    if (!analytics) return <EmptyState compact>SLA standing is unavailable right now.</EmptyState>
    if (analytics.sla.policies === 0) return <EmptyState compact>No SLA policy exists for the sampled departments yet — create one under Operations → SLA policies and the standing appears here.</EmptyState>
    const fr = analytics.sla.first_response
    return (
      <DonutChart
        title="SLA standing — first response"
        totalLabel="tickets"
        segments={[
          { label: 'Met', value: fr['met'] ?? 0, color: CHART_COLORS.success },
          { label: 'Breached', value: fr['breached'] ?? 0, color: CHART_COLORS.error },
          { label: 'Waiting', value: fr['waiting'] ?? 0, color: CHART_COLORS.warning },
          { label: 'No policy', value: fr['no_policy'] ?? 0, color: CHART_COLORS.muted },
        ]}
      />
    )
  }
  if (id === 'response-bars') {
    if (!analytics) return <EmptyState compact>Response & resolution is unavailable right now.</EmptyState>
    const response = analytics.response.minutes
    const resolution = analytics.resolution.minutes
    return (
      <BarList
        title="Response & resolution"
        subtitle={`First response recorded for ${analytics.response.recorded} of ${analytics.tickets_considered} tickets · Resolution recorded for ${analytics.resolution.recorded}`}
        rows={[
          { label: 'First response — median', value: response.median ?? 0, detail: formatMinutes(response.median), color: CHART_COLORS.primary },
          { label: 'First response — slowest 10%', value: response.p90 ?? 0, detail: formatMinutes(response.p90), color: CHART_COLORS.warning },
          { label: 'Resolution — median', value: resolution.median ?? 0, detail: formatMinutes(resolution.median), color: CHART_COLORS.info },
          { label: 'Resolution — slowest 10%', value: resolution.p90 ?? 0, detail: formatMinutes(resolution.p90), color: CHART_COLORS.error },
        ]}
        footnote="Wall-clock minutes from the native first-response and close timestamps."
      />
    )
  }
  if (id === 'growth-area') {
    if (!growth) return <EmptyState compact>Customer growth is unavailable right now.</EmptyState>
    if (growth.totals.customers + growth.totals.agents === 0) return <EmptyState compact>No new customers or agents in the last {growth.window_days} days.</EmptyState>
    return (
      <AreaChart
        title="Customer growth"
        series={[
          { name: 'New customers', color: CHART_COLORS.success, values: growth.daily.map((day) => day.customers) },
          { name: 'New agents', color: CHART_COLORS.info, values: growth.daily.map((day) => day.agents) },
        ]}
        labels={growth.daily.map((day) => day.date)}
      />
    )
  }
  if (id === 'kb-bars') {
    if (!kb) return <EmptyState compact>Knowledge feedback is unavailable right now.</EmptyState>
    if (kb.articles.length === 0) return <EmptyState compact>No article views recorded yet. Views are counted from the day this release is deployed; open an article and its reads start accumulating here.</EmptyState>
    return (
      <BarList
        title="Most-read articles"
        subtitle={`${kb.total_views} views · ${kb.total_votes} helpfulness votes (${kb.helpful} helpful, ${kb.not_helpful} not helpful)`}
        rows={kb.articles.slice(0, 8).map((article) => ({ label: article.title, value: article.views, detail: article.helpfulness_percent !== null ? `${article.views} views · ${article.helpfulness_percent}% helpful` : `${article.views} views · No votes yet`, color: CHART_COLORS.primary }))}
        footnote={kb.note}
      />
    )
  }
  if (id === 'queue-kpis') {
    if (!queue) return <EmptyState compact>Queue health is unavailable right now.</EmptyState>
    const items: [string, number][] = [
      ['Overdue', queue.overdue],
      ['Due today', queue.due_today],
      ['On hold', queue.on_hold],
      ['Unassigned due within the hour', queue.unassigned_due_1h],
    ]
    return (
      <figure className="chart-card">
        <figcaption><strong>Queue health now</strong><span>{queue.open_examined} open tickets examined{queue.sample_capped ? ' (capped at 500)' : ''}</span></figcaption>
        <ul className="analytics-kpis">
          {items.map(([label, value]) => (
            <li key={label}><strong>{value.toLocaleString()}</strong><span>{label}</span></li>
          ))}
        </ul>
      </figure>
    )
  }
  if (id === 'stages-bars') {
    if (!analytics) return <EmptyState compact>Ticket stages is unavailable right now.</EmptyState>
    const rows = Object.entries(analytics.stages).map(([stage, count]) => ({ label: stage, value: count, color: stage === 'closed' ? CHART_COLORS.muted : CHART_COLORS.primary }))
    if (rows.length === 0) return <EmptyState compact>No tickets in the sampled window.</EmptyState>
    return <BarList title="Ticket stages" subtitle={`${analytics.tickets_considered} tickets created in the last ${analytics.window_days} days`} rows={rows} footnote="Stages of the sampled tickets, not the whole queue." />
  }
  if (id === 'agent-load') {
    if (!analytics) return <EmptyState compact>Agent load is unavailable right now.</EmptyState>
    if (analytics.by_owner_open.length === 0) return <EmptyState compact>No open tickets with an owner in the sampled window.</EmptyState>
    return (
      <BarList
        title="Agent load"
        subtitle="Open tickets per owner in the sampled window"
        rows={analytics.by_owner_open.map((row) => ({ label: 'Team member', value: row.open, color: CHART_COLORS.primary }))}
        footnote="Unassigned tickets have no owner and are not shown here; see Queue health now."
      />
    )
  }
  if (id === 'chat-kpis') {
    if (!chat) return <EmptyState compact>Live chat KPIs are unavailable right now.</EmptyState>
    if (chat.totals.started === 0) return <EmptyState compact>No live chats started in the last {chat.window_days} days.</EmptyState>
    const items: [string, string][] = [
      ['Chats started', chat.totals.started.toLocaleString()],
      ['Chats closed', chat.totals.closed.toLocaleString()],
      ['Missed chats', chat.totals.missed.toLocaleString()],
      ['Waiting now', chat.totals.waiting_now.toLocaleString()],
      ['Median first response', formatMinutes(chat.first_response.minutes.median)],
      ['Visitor ratings', chat.ratings.total === 0 ? 'None yet' : `${chat.ratings.good} good · ${chat.ratings.okay} okay · ${chat.ratings.bad} bad`],
    ]
    return (
      <figure className="chart-card">
        <figcaption><strong>Live chat KPIs</strong><span>Last {chat.window_days} days · read live from the native sessions{chat.result_capped ? ' · capped at 100 sessions' : ''}</span></figcaption>
        <ul className="analytics-kpis">
          {items.map(([label, value]) => (
            <li key={label}><strong>{value}</strong><span>{label}</span></li>
          ))}
        </ul>
      </figure>
    )
  }
  return <EmptyState compact>Unknown widget.</EmptyState>
}

export default function Dashboards({ preview }: { preview: boolean }) {
  const [bundle, setBundle] = useState<Bundle>(emptyBundle)
  const [errors, setErrors] = useState<Record<string, string>>({})
  const [loading, setLoading] = useState(true)
  const [selected, setSelected] = useState<string>('overview')
  const [custom, setCustom] = useState<string[]>(() => loadMyDashboard())
  const [libraryOpen, setLibraryOpen] = useState(false)

  useEffect(() => {
    let cancelled = false
    async function load() {
      setLoading(true)
      const next: Bundle = { ...emptyBundle }
      const nextErrors: Record<string, string> = {}
      const fetch = async <K extends keyof Bundle>(key: K, path: string) => {
        try {
          next[key] = await api<Bundle[K]>(path)
        } catch (e) {
          nextErrors[key] = e instanceof Error ? e.message : 'Could not load this section.'
        }
      }
      await Promise.all([
        fetch('summary', '/desk/reports'),
        fetch('channels', '/desk/reports/channels'),
        fetch('csat', '/desk/reports/csat'),
        fetch('board', '/desk/gamification/leaderboard'),
        fetch('time', '/desk/reports/time'),
        fetch('analytics', '/desk/reports/analytics?days=30'),
        fetch('queue', '/desk/reports/queue-health'),
        fetch('kb', '/desk/reports/kb-feedback'),
        fetch('growth', '/desk/reports/customer-growth?days=30'),
        fetch('chat', '/desk/reports/chat?days=30'),
        fetch('groups', '/groups'),
      ])
      if (cancelled) return
      setBundle(next)
      setErrors(nextErrors)
      setLoading(false)
    }
    void load()
    return () => { cancelled = true }
  }, [])

  const dashboard = DASHBOARDS.find((item) => item.id === selected) ?? DASHBOARDS[0]
  const toggleWidget = (id: string) => {
    setCustom((current) => {
      const next = current.includes(id) ? current.filter((item) => item !== id) : [...current, id]
      saveMyDashboard(next)
      return next
    })
  }

  return (
    <div className="analytics-page">
      <header className="analytics-head">
        <div>
          <h2>Dashboards</h2>
          <p>{preview ? 'Synthetic workload for interface review.' : 'Ten ready-made views over live support data, plus one of your own.'}</p>
        </div>
        <button className="desk-secondary" disabled={loading} onClick={() => setLibraryOpen((v) => !v)}>
          <Plus size={15} /> {libraryOpen ? 'Close widget library' : 'Widget library'}
        </button>
      </header>

      {libraryOpen && (
        <section className="analytics-library" aria-label="Widget library">
          <h3>Widget library</h3>
          <p>Tick a widget to add it to your dashboard below. Your layout is saved in this browser only.</p>
          <ul>
            {WIDGETS.map((widget) => (
              <li key={widget.id}>
                <label>
                  <input type="checkbox" checked={custom.includes(widget.id)} onChange={() => toggleWidget(widget.id)} />
                  <span><strong>{widget.title}</strong> — {widget.blurb}</span>
                </label>
              </li>
            ))}
          </ul>
        </section>
      )}

      <nav className="dash-gallery" aria-label="Prebuilt dashboards">
        {DASHBOARDS.map((item) => (
          <button key={item.id} className={selected === item.id && !libraryOpen ? 'selected' : ''} onClick={() => { setSelected(item.id); setLibraryOpen(false) }} aria-pressed={selected === item.id}>
            <LayoutDashboard size={18} />
            <span><strong>{item.title}</strong><small>{item.blurb}</small></span>
          </button>
        ))}
        <button className={libraryOpen ? 'selected' : ''} onClick={() => setLibraryOpen(true)} aria-pressed={libraryOpen}>
          <LayoutDashboard size={18} />
          <span><strong>My dashboard</strong><small>Your own pick of widgets, saved in this browser.</small></span>
        </button>
      </nav>

      {loading ? (
        <LoadingState>Reading dashboard data…</LoadingState>
      ) : libraryOpen ? (
        <section aria-label="My dashboard">
          <h3 className="analytics-section-title">My dashboard</h3>
          {custom.length === 0 ? (
            <EmptyState><LayoutDashboard size={28} /><h2>No widgets yet</h2><p>Tick widgets in the library above to build your dashboard.</p></EmptyState>
          ) : (
            <div className="chart-grid">
              {custom.map((id) => (
                <Widget key={id} id={id} bundle={bundle} />
              ))}
            </div>
          )}
        </section>
      ) : (
        <section aria-label={dashboard?.title}>
          <h3 className="analytics-section-title">{dashboard?.title}</h3>
          <p className="analytics-blurb">{dashboard?.blurb}</p>
          {dashboard?.id === 'overview' && bundle.summary === null && reportSectionState(false, errors['summary'] ?? '') === 'unavailable' && (
            <div className="report-unavailable" role="status"><strong>Queue headline — Unavailable</strong><p>{errors['summary']}</p></div>
          )}
          <div className="chart-grid">
            {(dashboard?.widgets ?? []).map((id) => (
              <Widget key={id} id={id} bundle={bundle} />
            ))}
          </div>
          {dashboard?.widgets.includes('daily-volume') && bundle.analytics?.sample_capped && (
            <p className="analytics-note">The volume chart is drawn from the first 1,000 tickets in the window; older tickets in the window are not counted.</p>
          )}
        </section>
      )}
    </div>
  )
}
