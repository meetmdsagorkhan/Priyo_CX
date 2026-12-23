// Increment 24 — Advanced analytics ("Deep dive").
//
// The five aggregates increment-13 could not fake, now built on real
// bridge endpoints: daily volume, first response, resolution, SLA
// standing, article feedback and customer growth — plus the live-chat
// KPIs from the supplement (volume, first response, missed chats and
// visitor ratings read live from the native sessions, with no sync
// lag). Each chart carries its coverage note in plain text — how many
// tickets the number rests on, and what is not recorded — so a thin
// sample is never presented as a complete picture.

import { useEffect, useState } from 'react'
import { RefreshCw } from 'lucide-react'
import { api, dateTime } from './types'
import { AreaChart, BarList, CHART_COLORS, DonutChart } from './charts'
import TicketNo from './TicketNo'
import {
  RESPONSE_BUCKET_LABELS, formatMinutes,
} from './analyticsHelpers'
import type {
  AnalyticsResponse, ChatAnalytics, CsatReport, GrowthResponse, KbFeedback, ResponseBucket,
} from './analyticsHelpers'

const DAY_OPTIONS = [7, 14, 30, 90]

export default function DeepDive({ preview }: { preview: boolean }) {
  const [days, setDays] = useState(30)
  const [analytics, setAnalytics] = useState<AnalyticsResponse | null>(null)
  const [growth, setGrowth] = useState<GrowthResponse | null>(null)
  const [kb, setKb] = useState<KbFeedback | null>(null)
  const [csat, setCsat] = useState<CsatReport | null>(null)
  const [chat, setChat] = useState<ChatAnalytics | null>(null)
  const [errors, setErrors] = useState<Record<string, string>>({})
  const [loading, setLoading] = useState(true)

  async function load() {
    setLoading(true)
    const nextErrors: Record<string, string> = {}
    const [analyticsData, growthData, kbData, csatData, chatData] = await Promise.all([
      api<AnalyticsResponse>(`/desk/reports/analytics?days=${days}&include_rows=false`).catch((e: unknown) => { nextErrors['analytics'] = e instanceof Error ? e.message : 'Could not load ticket analytics.'; return null }),
      api<GrowthResponse>(`/desk/reports/customer-growth?days=${days}`).catch((e: unknown) => { nextErrors['growth'] = e instanceof Error ? e.message : 'Could not load customer growth.'; return null }),
      api<KbFeedback>('/desk/reports/kb-feedback').catch((e: unknown) => { nextErrors['kb'] = e instanceof Error ? e.message : 'Could not load knowledge feedback.'; return null }),
      api<CsatReport>('/desk/reports/csat').catch((e: unknown) => { nextErrors['csat'] = e instanceof Error ? e.message : 'Could not load satisfaction.'; return null }),
      api<ChatAnalytics>(`/desk/reports/chat?days=${days}`).catch((e: unknown) => { nextErrors['chat'] = e instanceof Error ? e.message : 'Could not load live chat.'; return null }),
    ])
    setAnalytics(analyticsData)
    setGrowth(growthData)
    setKb(kbData)
    setCsat(csatData)
    setChat(chatData)
    setErrors(nextErrors)
    setLoading(false)
  }

  useEffect(() => { void load() }, [days])

  const responseBuckets: { label: string; value: number; color: string }[] = analytics
    ? (Object.entries(analytics.response.buckets) as [ResponseBucket, number][]).map(([key, value]) => ({
        label: RESPONSE_BUCKET_LABELS[key],
        value,
        color: key === 'under_1h' ? CHART_COLORS.success : key === '1_to_4h' ? CHART_COLORS.primary : key === '4_to_24h' ? CHART_COLORS.warning : CHART_COLORS.error,
      }))
    : []
  const resolutionBuckets: { label: string; value: number; color: string }[] = analytics
    ? (Object.entries(analytics.resolution.buckets) as [ResponseBucket, number][]).map(([key, value]) => ({
        label: RESPONSE_BUCKET_LABELS[key],
        value,
        color: key === 'under_1h' ? CHART_COLORS.success : key === '1_to_4h' ? CHART_COLORS.primary : key === '4_to_24h' ? CHART_COLORS.warning : CHART_COLORS.error,
      }))
    : []

  return (
    <div className="analytics-page">
      <header className="analytics-head">
        <div>
          <h2>Deep dive</h2>
          <p>{preview ? 'Synthetic workload for interface review.' : 'Volume, response, resolution, SLA, knowledge, growth and live chat over real support data.'}</p>
        </div>
        <div className="queue-display-actions">
          <label className="analytics-range">
            Window
            <select aria-label="Analytics window in days" value={days} onChange={(e) => setDays(Number(e.target.value))}>
              {DAY_OPTIONS.map((option) => (
                <option key={option} value={option}>Last {option} days</option>
              ))}
            </select>
          </label>
          <button className="desk-secondary" disabled={loading} onClick={() => void load()}>
            <RefreshCw size={15} className={loading ? 'spin' : ''} /> Refresh
          </button>
        </div>
      </header>

      {loading && !analytics && !growth && !kb ? (
        <div className="desk-empty" role="status">Reading analytics…</div>
      ) : (
        <>
          {errors['analytics'] && (
            <div className="report-unavailable" role="status">
              <strong>Ticket analytics — Unavailable</strong>
              <p>{errors['analytics']}</p>
              <p>Daily volume, response, resolution and SLA charts all need this endpoint. The server reports it unavailable instead of guessing; if it keeps failing, an administrator should check the server log.</p>
            </div>
          )}

          {analytics && (
            <>
              <div className="chart-grid">
                <AreaChart
                  title="Daily volume"
                  series={[
                    { name: 'Created', color: CHART_COLORS.primary, values: analytics.daily.map((day) => day.created) },
                    { name: 'Closed', color: CHART_COLORS.muted, values: analytics.daily.map((day) => day.closed) },
                  ]}
                  labels={analytics.daily.map((day) => day.date)}
                />
                <DonutChart
                  title="SLA standing — first response"
                  totalLabel="tickets"
                  segments={[
                    { label: 'Met', value: analytics.sla.first_response['met'] ?? 0, color: CHART_COLORS.success },
                    { label: 'Breached', value: analytics.sla.first_response['breached'] ?? 0, color: CHART_COLORS.error },
                    { label: 'Waiting', value: analytics.sla.first_response['waiting'] ?? 0, color: CHART_COLORS.warning },
                    { label: 'No policy', value: analytics.sla.first_response['no_policy'] ?? 0, color: CHART_COLORS.muted },
                  ]}
                />
              </div>
              <p className="analytics-note">
                {analytics.tickets_considered} tickets created in the last {analytics.window_days} days
                {analytics.sample_capped ? ' (first 1,000 — the window holds more)' : ''} · {analytics.sla.policies} SLA {analytics.sla.policies === 1 ? 'policy' : 'policies'} in the sampled departments.
                Resolution met {analytics.sla.resolution['met'] ?? 0}, breached {analytics.sla.resolution['breached'] ?? 0}, still within target {analytics.sla.resolution['within'] ?? 0}
                {analytics.sla.resolution['not_recorded'] ? `, ${analytics.sla.resolution['not_recorded']} closed without a recorded close time` : ''}.
              </p>

              <div className="chart-grid">
                <BarList
                  title="First response"
                  subtitle={`Recorded for ${analytics.response.recorded} of ${analytics.tickets_considered} tickets · Median ${formatMinutes(analytics.response.minutes.median)} · Slowest 10% ${formatMinutes(analytics.response.minutes.p90)}`}
                  rows={responseBuckets}
                  footnote={analytics.response.business_minutes.count > 0 ? `Business-hours minutes: median ${formatMinutes(analytics.response.business_minutes.median)} across ${analytics.response.business_minutes.count} tickets.` : 'No business-hours figures for these tickets; clock minutes are shown instead.'}
                />
                <BarList
                  title="Resolution"
                  subtitle={`Recorded for ${analytics.resolution.recorded} of ${analytics.tickets_considered} tickets · Median ${formatMinutes(analytics.resolution.minutes.median)} · Slowest 10% ${formatMinutes(analytics.resolution.minutes.p90)}`}
                  rows={resolutionBuckets}
                  footnote={analytics.resolution.business_minutes.count > 0 ? `Business-hours minutes: median ${formatMinutes(analytics.resolution.business_minutes.median)} across ${analytics.resolution.business_minutes.count} tickets.` : 'No business-hours figures for these tickets; clock minutes are shown instead.'}
                />
              </div>
              <p className="analytics-note">{analytics.notes.join(' ')}</p>
            </>
          )}

          {errors['chat'] && (
            <div className="report-unavailable" role="status"><strong>Live chat — Unavailable</strong><p>{errors['chat']}</p></div>
          )}
          {chat && (
            <>
              <h3 className="analytics-section-title">Live chat</h3>
              <div className="chart-grid">
                {chat.totals.started === 0 ? (
                  <p className="analytics-empty">No live chats started in the last {chat.window_days} days.</p>
                ) : (
                  <>
                    <AreaChart
                      title="Chat volume"
                      series={[
                        { name: 'Started', color: CHART_COLORS.primary, values: chat.daily.map((day) => day.started) },
                        { name: 'Closed', color: CHART_COLORS.muted, values: chat.daily.map((day) => day.closed) },
                        { name: 'Missed', color: CHART_COLORS.error, values: chat.daily.map((day) => day.missed) },
                      ]}
                      labels={chat.daily.map((day) => day.date)}
                    />
                    {chat.ratings.total === 0 ? (
                      <p className="analytics-empty">No visitor ratings yet — ratings arrive when a visitor rates a closed chat. The helpdesk has no built-in visitor rating, so Priyo Helpdesk records its own.</p>
                    ) : (
                      <DonutChart
                        title="Visitor ratings"
                        totalLabel="ratings"
                        segments={[
                          { label: 'Good', value: chat.ratings.good, color: CHART_COLORS.success },
                          { label: 'Okay', value: chat.ratings.okay, color: CHART_COLORS.warning },
                          { label: 'Bad', value: chat.ratings.bad, color: CHART_COLORS.error },
                        ]}
                      />
                    )}
                  </>
                )}
              </div>
              <p className="analytics-note">
                {chat.totals.started} chats started, {chat.totals.closed} closed, {chat.totals.missed} missed in the last {chat.window_days} days · {chat.totals.waiting_now} waiting now · First response recorded for {chat.first_response.recorded} of {chat.totals.started} chats (median {formatMinutes(chat.first_response.minutes.median)})
                {chat.result_capped ? ' · Search returned the 100-row cap; the window holds more sessions.' : ''} · {chat.notes[0]}
              </p>
              {chat.feedback.length > 0 && (
                <div className="report-table">
                  <div className="report-table-heading"><strong>Recent chat feedback</strong><span>{chat.ratings.total} ratings</span><span>Latest first</span></div>
                  {chat.feedback.map((item, index) => (
                    <div className="report-row" key={index}>
                      <span>{item.rating}</span>
                      <span>{item.feedback}</span>
                      <time>{dateTime(item.rated_at)}</time>
                    </div>
                  ))}
                </div>
              )}
            </>
          )}

          {errors['growth'] && (
            <div className="report-unavailable" role="status"><strong>Customer growth — Unavailable</strong><p>{errors['growth']}</p></div>
          )}
          {growth && (
            <div className="chart-grid">
              {growth.totals.customers + growth.totals.agents + growth.totals.other === 0 ? (
                <p className="analytics-empty">No new customers or agents in the last {growth.window_days} days.</p>
              ) : (
                <AreaChart
                  title="Customer growth"
                  series={[
                    { name: 'New customers', color: CHART_COLORS.success, values: growth.daily.map((day) => day.customers) },
                    { name: 'New agents', color: CHART_COLORS.info, values: growth.daily.map((day) => day.agents) },
                  ]}
                  labels={growth.daily.map((day) => day.date)}
                />
              )}
            </div>
          )}
          {growth && growth.sample_capped && <p className="analytics-note">Growth is drawn from the first 1,000 users created in the window; the window holds more.</p>}

          {errors['kb'] && (
            <div className="report-unavailable" role="status"><strong>Knowledge feedback — Unavailable</strong><p>{errors['kb']}</p></div>
          )}
          {kb && (
            <div className="chart-grid">
              {kb.articles.length === 0 ? (
                <p className="analytics-empty">No article views recorded yet. {kb.note}</p>
              ) : (
                <BarList
                  title="Most-read articles"
                  subtitle={`${kb.total_views} views · ${kb.total_votes} votes (${kb.helpful} helpful, ${kb.not_helpful} not helpful)`}
                  rows={kb.articles.slice(0, 8).map((article) => ({ label: article.title, value: article.views, detail: article.helpfulness_percent !== null ? `${article.views} views · ${article.helpfulness_percent}% helpful` : `${article.views} views · No votes yet`, color: CHART_COLORS.primary }))}
                  footnote={`${kb.note}${kb.first_recorded_at ? ` First recorded ${dateTime(kb.first_recorded_at)}.` : ''}`}
                />
              )}
            </div>
          )}

          {csat && csat.recent.filter((r) => r.comment).length > 0 && (
            <div className="report-table">
              <div className="report-table-heading"><strong>Recent satisfaction comments</strong><span>{csat.total_responses} responses</span><span>Latest first</span></div>
              {csat.recent.filter((r) => r.comment).slice(0, 5).map((r) => (
                <div className="report-row" key={r.ticket_id}>
                  <a href={'#tickets?ticket=' + r.ticket_id}>#<TicketNo id={r.ticket_id}/> · {r.rating}/5</a>
                  <span>{r.comment}</span>
                  <time>{dateTime(r.created_at)}</time>
                </div>
              ))}
            </div>
          )}
          {errors['csat'] && (
            <div className="report-unavailable" role="status"><strong>Satisfaction comments — Unavailable</strong><p>{errors['csat']}</p></div>
          )}
        </>
      )}
    </div>
  )
}
