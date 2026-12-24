// Increment 24 — "Live pulse": the realtime-insights view.
//
// The counterpart to the audited Radar screen (real-time mobile
// insights: live data, agent leaderboard, push-style freshness). It
// uses the same live behaviour as the Reports overview: a 30-second
// auto-refresh, a Live / Updating / Stale pill whose text — never the
// dot colour alone — carries the state, and polling that pauses while
// the tab is hidden. There is no separate mobile app; the layout is a
// single column that fits a phone screen.

import { useEffect, useRef, useState } from 'react'
import {EmptyState} from './States'
import { Activity, Pause, Play, RefreshCw } from 'lucide-react'
import { api, dateTime } from './types'
import { BarList, CHART_COLORS, DonutChart, LiveStatus } from './charts'
import type { LiveState } from './charts'
import { agentDisplayName } from './hqTypes'
import AgentBoard from './AgentBoard'
import { formatWait, timeOfDay } from './chartMath'
import type {
  ChannelReport, ChatAnalytics, Leaderboard, QueueHealth, Summary,
} from './analyticsHelpers'

const REFRESH_MS = 30000

const channelNames: Record<string, string> = { email: 'Email', whatsapp: 'WhatsApp', facebook: 'Facebook', messenger: 'Messenger', instagram: 'Instagram', telegram: 'Telegram', sms: 'SMS', phone: 'Phone', web: 'Web', x: 'X', chat: 'Live chat', api: 'API channel', widget: 'Support widget', team: 'Created by team', other: 'Other' }
const channelColors: Record<string, string> = { email: CHART_COLORS.primary, whatsapp: CHART_COLORS.success, facebook: CHART_COLORS.email, telegram: CHART_COLORS.info, sms: CHART_COLORS.warning, phone: CHART_COLORS.avatar, web: CHART_COLORS.muted, x: CHART_COLORS.error, chat: CHART_COLORS.success, api: CHART_COLORS.muted }

type OpenTicket = { id: number; number: string; title: string; state: string; created_at: string; owner: string | null }

export default function Pulse({ preview }: { preview: boolean }) {
  const [summary, setSummary] = useState<Summary | null>(null)
  const [queue, setQueue] = useState<QueueHealth | null>(null)
  const [board, setBoard] = useState<Leaderboard | null>(null)
  const [channels, setChannels] = useState<ChannelReport | null>(null)
  const [chat, setChat] = useState<ChatAnalytics | null>(null)
  const [waiting, setWaiting] = useState<OpenTicket[]>([])
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)
  const [liveState, setLiveState] = useState<LiveState>('live')
  const [lastGood, setLastGood] = useState<string | null>(null)
  const [paused, setPaused] = useState(false)
  // Real agent names for the leaderboard (D11), resolved via
  // GET /people/:id like the rest of the workspace — never a raw
  // "Agent #N".
  const [agentNames, setAgentNames] = useState<Record<number, string>>({})
  const namesFetched = useRef(new Set<number>())

  async function load(isPoll = false) {
    if (isPoll) setLiveState('updating')
    setLoading(true)
    setError('')
    try {
      const [summaryData, queueData, boardData, channelData, chatData, ticketsData] = await Promise.all([
        api<Summary>('/desk/reports'),
        api<QueueHealth>('/desk/reports/queue-health'),
        api<Leaderboard>('/desk/gamification/leaderboard').catch(() => null),
        api<ChannelReport>('/desk/reports/channels').catch(() => null),
        api<ChatAnalytics>('/desk/reports/chat?days=1').catch(() => null),
        api<{ items: OpenTicket[] }>('/desk/tickets?view=open&page=1').catch(() => ({ items: [] })),
      ])
      setSummary(summaryData)
      setQueue(queueData)
      setBoard(boardData)
      setChannels(channelData)
      setChat(chatData)
      const sorted = [...ticketsData.items]
        .filter((ticket) => ticket.state !== 'closed')
        .sort((a, b) => Date.parse(a.created_at) - Date.parse(b.created_at))
        .slice(0, 5)
      setWaiting(sorted)
      setLastGood(summaryData.as_of)
      setLiveState('live')
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Live pulse is unavailable.')
      setLiveState((old) => (old === 'live' || old === 'updating' ? 'stale' : old))
    } finally {
      setLoading(false)
    }
  }

  const loadRef = useRef(load)
  loadRef.current = load
  useEffect(() => { void load() }, [])
  useEffect(() => {
    if (!board) return
    let cancelled = false
    for (const agent of board.agents) {
      if (namesFetched.current.has(agent.agent_id)) continue
      namesFetched.current.add(agent.agent_id)
      void api<{ name: string }>('/people/' + agent.agent_id)
        .then((person) => { if (!cancelled) setAgentNames((old) => ({ ...old, [agent.agent_id]: person.name })) })
        .catch(() => {})
    }
    return () => { cancelled = true }
  }, [board])
  useEffect(() => {
    if (paused) return
    const timer = setInterval(() => { if (!document.hidden) void loadRef.current(true) }, REFRESH_MS)
    const onVisible = () => { if (!document.hidden) void loadRef.current(true) }
    document.addEventListener('visibilitychange', onVisible)
    return () => { clearInterval(timer); document.removeEventListener('visibilitychange', onVisible) }
  }, [paused])

  const kpis: [string, number][] = queue
    ? [
        ['Open now', summary?.counts['open'] ?? 0],
        ['Overdue', queue.overdue],
        ['Due today', queue.due_today],
        ['On hold', queue.on_hold],
        ['Unassigned', summary?.counts['unassigned'] ?? 0],
        ['Unassigned due within the hour', queue.unassigned_due_1h],
        ...(chat ? [['Chats waiting now', chat.totals.waiting_now], ['Chats missed today', chat.totals.missed]] as [string, number][] : []),
      ]
    : []

  return (
    <div className="analytics-page pulse-page">
      <header className="analytics-head">
        <div>
          <h2>Live pulse</h2>
          <p>{preview ? 'Synthetic workload for interface review.' : 'What needs attention right now, refreshed every 30 seconds.'}</p>
        </div>
        <div className="queue-display-actions">
          <LiveStatus state={liveState} updatedAt={lastGood} error={error || undefined} />
          <button className="desk-secondary" disabled={loading} onClick={() => void load()}>
            <RefreshCw size={15} className={loading ? 'spin' : ''} /> Refresh
          </button>
          <button className="desk-secondary" onClick={() => setPaused((v) => !v)} aria-pressed={paused}>
            {paused ? <Play size={15} /> : <Pause size={15} />}{paused ? 'Resume live updates' : 'Pause live updates'}
          </button>
        </div>
      </header>

      {error && <p className="desk-error" role="alert">{error}</p>}

      {!queue && !summary ? (
        <EmptyState><Activity size={30} />{loading ? 'Reading the live queue…' : 'Live pulse is unavailable. Try refreshing.'}</EmptyState>
      ) : (
        <>
          <div className="report-scope">
            {preview ? 'Synthetic tickets in this local preview' : (summary?.scope ?? 'Tickets visible to your account')}
            <span>Updated {lastGood ? timeOfDay(lastGood) : '—'} · Refreshes every {REFRESH_MS / 1000} seconds while this page is open</span>
          </div>

          <ul className="analytics-kpis pulse-kpis" aria-label="Live queue numbers">
            {kpis.map(([label, value]) => (
              <li key={label}><strong>{value.toLocaleString()}</strong><span>{label}</span></li>
            ))}
          </ul>

          {!preview && <AgentBoard refreshKey={lastGood} />}

          <div className="chart-grid">
            {channels && <DonutChart title="Open workload by channel" totalLabel="open or pending tickets" segments={Object.entries(channels.channels).map(([key, count]) => ({ label: channelNames[key] || key, value: count, color: channelColors[key] || CHART_COLORS.muted }))} />}
            {board && board.agents.length > 0 && (
              <BarList
                title="Agent leaderboard"
                subtitle="Agent XP and level, with QA averages where reviews exist"
                rows={board.agents.slice(0, 5).map((a) => ({ id: `agent-${a.agent_id}`, label: agentDisplayName(a.agent_id, agentNames), value: a.xp, detail: `${a.xp} XP · Lv ${a.level}`, color: CHART_COLORS.primary }))}
                footnote={board.policy}
              />
            )}
          </div>

          <section className="pulse-waiting" aria-label="Waiting longest">
            <h3>Waiting longest</h3>
            {waiting.length === 0 ? (
              <EmptyState compact>Nothing is waiting right now.</EmptyState>
            ) : (
              <ul>
                {waiting.map((ticket) => (
                  <li key={ticket.id}>
                    <a href={'#tickets?ticket=' + ticket.id}>#{ticket.number} · {ticket.title}</a>
                    <span>Waiting {formatWait(Date.now() - Date.parse(ticket.created_at))}</span>
                    <time>{dateTime(ticket.created_at)}</time>
                  </li>
                ))}
              </ul>
            )}
            <p className="analytics-note">Oldest first, from the first page of the open queue. A ticket that is not on that page is not shown here.</p>
          </section>
        </>
      )}
    </div>
  )
}
