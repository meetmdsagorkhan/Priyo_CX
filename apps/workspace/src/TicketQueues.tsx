import { useEffect, useState } from 'react'
import { Users, UserRound, Tags, Pencil, Trash2 } from 'lucide-react'
import { api } from './types'
import { DUE_BUCKETS, DUE_BUCKET_LABELS, countdownLabel } from './ticketCore'
import type { DueBucket } from './ticketCore'

/* Agent Queue, Team Queue and Tags views.
 *
 * Agent Queue groups one agent's open tickets by due date; Team Queue
 * does the same per department (Priyo has no Teams entity — departments
 * are the teams). The Tags view lists every tag with its count and
 * filters to the tickets carrying it. All three read the bridge queue
 * endpoints; nothing here is computed from invented data.
 */

type QueueTicket = {
  id: number; number: string; title: string; state: string; priority: string
  owner_id: number; customer: string; updated_at: string; created_at: string
  due_date: string | null; tags: string[]
}

type Buckets = Record<DueBucket, QueueTicket[]>

function BucketColumns({ buckets }: { buckets: Buckets }) {
  return (
    <div className="inc16-queue-buckets">
      {DUE_BUCKETS.map((bucket) => (
        <section key={bucket} aria-label={DUE_BUCKET_LABELS[bucket]}>
          <h3>{DUE_BUCKET_LABELS[bucket]} ({buckets[bucket].length})</h3>
          {buckets[bucket].length === 0 ? (
            <p className="composer-channel-note">Nothing here.</p>
          ) : (
            <ul>
              {buckets[bucket].map((t) => (
                <li key={t.id}>
                  <a href={`#tickets?ticket=${t.id}`}>
                    <strong>#{t.number}</strong> {t.title}
                    <small>{t.customer} · {t.state}{t.due_date ? ` · ${countdownLabel(t.due_date)}` : ''}</small>
                  </a>
                </li>
              ))}
            </ul>
          )}
        </section>
      ))}
    </div>
  )
}

export function AgentQueueView({ agentId }: { agentId: number }) {
  const [mode, setMode] = useState<'countdown' | 'due_date'>('countdown')
  const [buckets, setBuckets] = useState<Buckets | null>(null)
  const [ordered, setOrdered] = useState<QueueTicket[]>([])
  const [total, setTotal] = useState(0)
  const [scope, setScope] = useState('')
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  useEffect(() => {
    setLoading(true); setError('')
    void api<{ buckets: Buckets; ordered?: QueueTicket[]; total: number; scope: string }>(
      `/desk/queues/agent?mode=${mode}&agent_id=${agentId}`,
    )
      .then((d) => { setBuckets(d.buckets); setOrdered(d.ordered ?? []); setTotal(d.total); setScope(d.scope) })
      .catch((e) => setError((e as Error).message))
      .finally(() => setLoading(false))
  }, [mode, agentId])

  return (
    <div className="inc16-queue-view">
      <h2><UserRound size={18} /> Agent queue</h2>
      <div className="inc16-view-controls">
        <label>Grouping
          <select value={mode} onChange={(e) => setMode(e.target.value as 'countdown' | 'due_date')}>
            <option value="countdown">Countdown</option>
            <option value="due_date">Due date order</option>
          </select>
        </label>
        <span className="composer-channel-note">{total} open tickets · {scope}</span>
      </div>
      {error && <div className="desk-error" role="alert">{error}</div>}
      {loading ? <p role="status">Loading your queue…</p> : buckets && (
        mode === 'countdown' ? <BucketColumns buckets={buckets} /> : (
          <ul className="inc16-queue-list">
            {ordered.map((t) => (
              <li key={t.id}>
                <a href={`#tickets?ticket=${t.id}`}>
                  <strong>#{t.number}</strong> {t.title}
                  <small>{t.customer} · {t.state} · {t.due_date ? countdownLabel(t.due_date) : 'No due date'}</small>
                </a>
              </li>
            ))}
          </ul>
        )
      )}
    </div>
  )
}

export function TeamQueueView({ groups }: { groups: { id: number; name: string }[] }) {
  const [groupId, setGroupId] = useState(groups[0]?.id ?? 0)
  const [mode, setMode] = useState<'countdown' | 'due_date'>('countdown')
  const [buckets, setBuckets] = useState<Buckets | null>(null)
  const [total, setTotal] = useState(0)
  const [byAgent, setByAgent] = useState<Record<number, number>>({})
  const [teams, setTeams] = useState<{ group_id: number; open_count: number }[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  useEffect(() => {
    void api<{ teams: { group_id: number; open_count: number }[] }>('/desk/queues/teams')
      .then((d) => setTeams(d.teams))
      .catch((e) => setError((e as Error).message))
  }, [])

  useEffect(() => {
    if (!groupId) return
    setLoading(true); setError('')
    void api<{ buckets: Buckets; total: number; by_agent: Record<number, number> }>(
      `/desk/queues/team?group_id=${groupId}&mode=${mode}`,
    )
      .then((d) => { setBuckets(d.buckets); setTotal(d.total); setByAgent(d.by_agent) })
      .catch((e) => setError((e as Error).message))
      .finally(() => setLoading(false))
  }, [groupId, mode])

  return (
    <div className="inc16-queue-view">
      <h2><Users size={18} /> Team queue</h2>
      <p className="composer-channel-note">Teams are departments — Priyo has no separate Teams entity yet, so each department is shown as a team.</p>
      <div className="inc16-view-controls">
        <label>Department
          <select value={groupId} onChange={(e) => setGroupId(Number(e.target.value))}>
            {groups.map((g) => (
              <option key={g.id} value={g.id}>{g.name} ({teams.find((t) => t.group_id === g.id)?.open_count ?? '…' } open)</option>
            ))}
          </select>
        </label>
        <label>Grouping
          <select value={mode} onChange={(e) => setMode(e.target.value as 'countdown' | 'due_date')}>
            <option value="countdown">Countdown</option>
            <option value="due_date">Due date order</option>
          </select>
        </label>
        <span className="composer-channel-note">{total} open tickets on this page</span>
      </div>
      {error && <div className="desk-error" role="alert">{error}</div>}
      {loading ? <p role="status">Loading the team queue…</p> : buckets && <BucketColumns buckets={buckets} />}
      {Object.keys(byAgent).length > 0 && (
        <p className="composer-channel-note">
          Open by agent: {Object.entries(byAgent).map(([agent, count]) => `${agent === '1' ? 'Unassigned' : `Agent #${agent}`} (${count})`).join(' · ')}
        </p>
      )}
    </div>
  )
}

type TagRow = { tag: string; count: number }

export function TagsView({ onSelectTicket }: { onSelectTicket: (id: number) => void }) {
  const [tags, setTags] = useState<TagRow[]>([])
  const [selected, setSelected] = useState<string | null>(null)
  const [items, setItems] = useState<QueueTicket[]>([])
  const [rename, setRename] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(true)

  function load(tag?: string | null) {
    setLoading(true); setError('')
    const query = tag ? `?tag=${encodeURIComponent(tag)}` : ''
    void api<{ tags: TagRow[]; items: QueueTicket[] }>(`/desk/queues/tags${query}`)
      .then((d) => { setTags(d.tags); setItems(d.items) })
      .catch((e) => setError((e as Error).message))
      .finally(() => setLoading(false))
  }
  useEffect(() => { load(null) }, [])

  function select(tag: string) {
    setSelected(tag); setRename(tag); load(tag)
  }

  async function doRename() {
    if (!selected || !rename.trim() || busy) return
    setBusy(true); setError('')
    try {
      await api(`/desk/tags/${encodeURIComponent(selected)}/rename`, 'POST', { new_tag: rename.trim() })
      setSelected(rename.trim().toLowerCase()); load(rename.trim().toLowerCase())
    } catch (err) { setError((err as Error).message) } finally { setBusy(false) }
  }

  async function doDelete() {
    if (!selected || busy) return
    if (!window.confirm(`Remove the tag "${selected}" from every ticket that has it?`)) return
    setBusy(true); setError('')
    try {
      await api(`/desk/tags/${encodeURIComponent(selected)}/delete`, 'POST', {})
      setSelected(null); load(null)
    } catch (err) { setError((err as Error).message) } finally { setBusy(false) }
  }

  return (
    <div className="inc16-queue-view">
      <h2><Tags size={18} /> Tags</h2>
      {error && <div className="desk-error" role="alert">{error}</div>}
      {loading ? <p role="status">Loading tags…</p> : tags.length === 0 ? (
        <div className="desk-empty"><Tags size={28} /><h2>No tags yet</h2><p>Add tags to a ticket from its details panel.</p></div>
      ) : (
        <div className="inc16-tag-cloud">
          {tags.map((t) => (
            <button key={t.tag} type="button" className={selected === t.tag ? 'active' : ''} aria-pressed={selected === t.tag} onClick={() => select(t.tag)}>
              {t.tag} <span>({t.count})</span>
            </button>
          ))}
        </div>
      )}
      {selected && (
        <div className="inc16-tag-detail">
          <h3>Tickets tagged “{selected}” ({items.length})</h3>
          <div className="inc16-view-controls">
            <label>Rename tag<input value={rename} maxLength={40} disabled={busy} onChange={(e) => setRename(e.target.value)} /></label>
            <button type="button" className="desk-secondary" disabled={!rename.trim() || rename.trim().toLowerCase() === selected || busy} onClick={() => void doRename()}><Pencil size={13} /> Rename</button>
            <button type="button" className="desk-secondary" disabled={busy} onClick={() => void doDelete()}><Trash2 size={13} /> Delete tag</button>
          </div>
          <ul className="inc16-queue-list">
            {items.map((t) => (
              <li key={t.id}>
                <button type="button" onClick={() => onSelectTicket(t.id)}>
                  <strong>#{t.number}</strong> {t.title}
                  <small>{t.customer} · {t.state}</small>
                </button>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  )
}
