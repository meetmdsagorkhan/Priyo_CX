import { useEffect, useRef, useState } from 'react'
import { Users, UserRound, Tags, Pencil, Trash2 } from 'lucide-react'
import { api } from './types'
import { DUE_BUCKETS, DUE_BUCKET_LABELS, countdownLabel, stateLabel } from './ticketCore'
import type { DueBucket } from './ticketCore'
import { agentDisplayName, splitBuckets, teamLoadRows } from './hqTypes'
import type { WorkloadAgent } from './hqTypes'
import { formatWait } from './chartMath'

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
  owner_id: number; owner: string; customer: string; updated_at: string; created_at: string
  due_date: string | null; tags: string[]
}

type Buckets = Record<DueBucket, QueueTicket[]>

/**
 * Due-date columns. With `hideEmpty`, empty buckets collapse into one
 * summary line instead of a row of boxes that mostly say "Nothing
 * here" (D11) — the team queue passes it; the single-agent queue keeps
 * all five buckets, because for one person the empty ones are the
 * answer ("nothing overdue").
 */
function BucketColumns({ buckets, hideEmpty }: { buckets: Buckets; hideEmpty?: boolean }) {
  const { shown, empty } = splitBuckets(buckets)
  const list = hideEmpty ? shown as DueBucket[] : DUE_BUCKETS
  return (
    <div>
      <div className="inc16-queue-buckets">
        {list.map((bucket) => (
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
                      <small>{t.customer} · {stateLabel(t.state)}{t.due_date ? ` · ${countdownLabel(t.due_date)}` : ''}</small>
                    </a>
                  </li>
                ))}
              </ul>
            )}
          </section>
        ))}
      </div>
      {hideEmpty && empty.length > 0 && (
        <p className="composer-channel-note">Empty: {empty.map((bucket) => DUE_BUCKET_LABELS[bucket as DueBucket]).join(' · ')} — no tickets sit in those buckets right now.</p>
      )}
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
                  <small>{t.customer} · {stateLabel(t.state)} · {t.due_date ? countdownLabel(t.due_date) : 'No due date'}</small>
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
  // Real agent names (D11). The queue endpoint already carries the
  // owner's name on every ticket (`owner`); names for any owner id
  // the loaded tickets do not cover are resolved via GET /people/:id,
  // exactly like the rest of the workspace. Anything still unknown
  // renders as "Agent (name unavailable)" — never a raw "Agent #N".
  const [names, setNames] = useState<Record<number, string>>({})
  const namesFetched = useRef(new Set<number>())
  // Capacity profiles (cap / leave / overload) when the workforce
  // endpoint has any for this department. The seeded preview has
  // none, so the load table works from queue data alone and says so.
  const [workload, setWorkload] = useState<WorkloadAgent[] | null>(null)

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
    void api<{ agents: WorkloadAgent[] }>(`/desk/workforce/workload?group_id=${groupId}`)
      .then((d) => setWorkload(d.agents))
      .catch(() => setWorkload(null))
  }, [groupId, mode])

  const allTickets = buckets ? Object.values(buckets).flat() : []
  const knownFromTickets = new Set(allTickets.filter((t) => t.owner).map((t) => t.owner_id))
  useEffect(() => {
    let cancelled = false
    for (const key of Object.keys(byAgent)) {
      const id = Number(key)
      if (id === 1 || knownFromTickets.has(id) || namesFetched.current.has(id)) continue
      namesFetched.current.add(id)
      void api<{ name: string }>('/people/' + id)
        .then((person) => { if (!cancelled) setNames((old) => ({ ...old, [id]: person.name })) })
        .catch(() => {})
    }
    return () => { cancelled = true }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [byAgent, buckets])

  // Who is loaded, who is free, what is stuck — from the loaded
  // tickets, not from the due-date buckets.
  const loadRows = teamLoadRows(byAgent, allTickets, names, workload)
  const stuck = buckets ? [...buckets.overdue, ...buckets.due_within_1h] : []
  const oldest = allTickets.length
    ? allTickets.reduce((a, b) => (Date.parse(a.created_at) <= Date.parse(b.created_at) ? a : b))
    : null
  const capsAvailable = workload !== null && workload.length > 0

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
      {loading ? <p role="status">Loading the team queue…</p> : buckets && (
        <>
          <section className="team-load" aria-label="Who is carrying the queue">
            <h3>Who is carrying the queue</h3>
            {loadRows.length === 0 ? (
              <p className="composer-channel-note">No open tickets in this department — nobody is carrying anything right now.</p>
            ) : (
              <table className="team-load-table">
                <thead><tr><th>Agent</th><th>Open tickets</th><th>Oldest waiting</th><th>Status</th></tr></thead>
                <tbody>
                  {loadRows.map((row) => (
                    <tr key={row.agentId} className={row.agentId === 1 ? 'team-load-unassigned' : ''}>
                      <td>{row.name}</td>
                      <td><strong>{row.open}</strong>{total > 0 && <span> · {Math.round((row.open / total) * 100)}% of the queue</span>}</td>
                      <td>{row.oldestWaitingMs === null ? '—' : formatWait(row.oldestWaitingMs)}</td>
                      <td>{row.status}{row.cap !== null ? ` · cap ${row.cap}` : ''}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
            <p className="composer-channel-note">Only agents carrying open tickets are listed — the queue data does not name agents with nothing open.{!capsAvailable && ' No capacity profiles are set for this department, so caps are not shown.'}</p>
          </section>
          <section className="team-stuck" aria-label="What is stuck">
            <h3>What is stuck</h3>
            {stuck.length === 0 ? (
              <p className="composer-channel-note">Nothing is overdue or due within the hour.{oldest ? ` Oldest waiting ticket is #${oldest.number} (${oldest.title}), waiting ${formatWait(Date.now() - Date.parse(oldest.created_at))}.` : ''}</p>
            ) : (
              <ul className="inc16-queue-list">
                {stuck.map((t) => (
                  <li key={t.id}>
                    <a href={`#tickets?ticket=${t.id}`}>
                      <strong>#{t.number}</strong> {t.title}
                      <small>{t.customer} · {stateLabel(t.state)} · {t.due_date ? countdownLabel(t.due_date) : 'No due date'} · {t.owner || agentDisplayName(t.owner_id, names)}</small>
                    </a>
                  </li>
                ))}
              </ul>
            )}
          </section>
          <h3 className="team-buckets-heading">By due date</h3>
          <BucketColumns buckets={buckets} hideEmpty />
        </>
      )}
    </div>
  )
}

type TagRow = { tag: string; count: number; customers?: number; color?: LabelColor | null; description?: string }
export type LabelColor = 'grey' | 'blue' | 'green' | 'amber' | 'red'
export const LABEL_COLORS: { key: LabelColor; name: string }[] = [
  { key: 'grey', name: 'Grey' }, { key: 'blue', name: 'Blue' }, { key: 'green', name: 'Green' }, { key: 'amber', name: 'Amber' }, { key: 'red', name: 'Red' },
]
export const labelColorClass = (color?: string | null) => (color && LABEL_COLORS.some((c) => c.key === color) ? ` cx-label-${color}` : '')

export function TagsView({ onSelectTicket }: { onSelectTicket: (id: number) => void }) {
  const [tags, setTags] = useState<TagRow[]>([])
  const [selected, setSelected] = useState<string | null>(null)
  const [items, setItems] = useState<QueueTicket[]>([])
  const [rename, setRename] = useState('')
  const [color, setColor] = useState<LabelColor | ''>('')
  const [description, setDescription] = useState('')
  const [styleNotice, setStyleNotice] = useState('')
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
    const row = tags.find((t) => t.tag === tag)
    setSelected(tag); setRename(tag); setColor(row?.color || ''); setDescription(row?.description || ''); setStyleNotice(''); load(tag)
  }

  async function saveStyle() {
    if (!selected || busy) return
    setBusy(true); setError(''); setStyleNotice('')
    try {
      const saved = await api<{ color: LabelColor | null; description: string }>(`/desk/tags/${encodeURIComponent(selected)}/style`, 'PUT', { color: color || null, description: description.trim() })
      setTags((old) => old.map((t) => (t.tag === selected ? { ...t, color: saved.color, description: saved.description } : t)))
      setDescription(saved.description); setStyleNotice('Saved.')
    } catch (err) { setError((err as Error).message) } finally { setBusy(false) }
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
    if (!window.confirm(`Remove the label "${selected}" from every ticket and customer that has it?`)) return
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
            <button key={t.tag} type="button" className={(selected === t.tag ? 'active' : '') + labelColorClass(t.color)} title={t.description || undefined} aria-pressed={selected === t.tag} onClick={() => select(t.tag)}>
              {t.tag} <span>({t.count}{t.customers ? ` · ${t.customers} customer${t.customers === 1 ? '' : 's'}` : ''})</span>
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
          <fieldset className="cx-label-style" disabled={busy}>
            <legend>Colour and description</legend>
            <div className="cx-label-swatches" role="radiogroup" aria-label="Label colour">
              <label><input type="radio" name="label-color" checked={color === ''} onChange={() => setColor('')} /> None</label>
              {LABEL_COLORS.map((c) => <label key={c.key} className={'cx-label-swatch' + labelColorClass(c.key)}><input type="radio" name="label-color" checked={color === c.key} onChange={() => setColor(c.key)} /> {c.name}</label>)}
            </div>
            <label>Description<input value={description} maxLength={200} placeholder="When to use this label" onChange={(e) => setDescription(e.target.value)} /></label>
            <button type="button" className="desk-secondary" onClick={() => void saveStyle()}>Save colour and description</button>
            {styleNotice && <span role="status">{styleNotice}</span>}
          </fieldset>
          <ul className="inc16-queue-list">
            {items.map((t) => (
              <li key={t.id}>
                <button type="button" onClick={() => onSelectTicket(t.id)}>
                  <strong>#{t.number}</strong> {t.title}
                  <small>{t.customer} · {stateLabel(t.state)}</small>
                </button>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  )
}
