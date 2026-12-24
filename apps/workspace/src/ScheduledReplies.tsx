import {getDisplayTimezone,wallInputToIso} from './datetime'
import { useEffect, useState } from 'react'
import {EmptyState,LoadingState} from './States'
import { Clock, Plus } from 'lucide-react'
import { api, dateTime } from './types'
import TicketNo from './TicketNo'

/* Scheduled replies.
 *
 * Sending is OFF by default: a supervisor enables it first, and each
 * reply can be enabled or disabled on its own. Nothing here sends
 * anything — there is no dispatch yet — and the panel says so. A
 * reply whose time arrives stays "scheduled" until a sender exists.
 */

export type ScheduledReply = {
  id: string; ticket_id: number; body: string; mode: 'email' | 'web'
  send_at: string; enabled: boolean; status: string; created_by: number
  created_at: string; dispatch: string
}

export function ScheduledRepliesPanel({ ticketId, canWrite, isManager }: {
  ticketId: number; canWrite: boolean; isManager: boolean
}) {
  const [items, setItems] = useState<ScheduledReply[]>([])
  const [sendingEnabled, setSendingEnabled] = useState(false)
  const [body, setBody] = useState('')
  const [when, setWhen] = useState('')
  const [mode, setMode] = useState<'email' | 'web'>('email')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  function load() {
    void api<{ items: ScheduledReply[]; sending_enabled: boolean }>(`/desk/tickets/${ticketId}/scheduled-replies`)
      .then((d) => { setItems(d.items); setSendingEnabled(d.sending_enabled) })
      .catch((e) => setError((e as Error).message))
  }
  useEffect(load, [ticketId])

  async function toggleSending() {
    if (busy) return
    setBusy(true); setError('')
    try {
      const res = await api<{ enabled: boolean }>('/desk/scheduled-replies/settings', 'PUT', { enabled: !sendingEnabled })
      setSendingEnabled(res.enabled)
    } catch (err) { setError((err as Error).message) } finally { setBusy(false) }
  }

  async function create(e: React.FormEvent) {
    e.preventDefault()
    if (!body.trim() || !when || busy) return
    setBusy(true); setError('')
    try {
      await api(`/desk/tickets/${ticketId}/scheduled-replies`, 'POST', {
        body: body.trim(), mode, send_at: wallInputToIso(when),
      })
      setBody(''); setWhen(''); load()
    } catch (err) { setError((err as Error).message) } finally { setBusy(false) }
  }

  async function act(reply: ScheduledReply, action: 'cancel' | 'enable' | 'disable') {
    if (busy) return
    setBusy(true); setError('')
    try { await api(`/desk/tickets/${ticketId}/scheduled-replies/${reply.id}/${action}`, 'POST', {}); load() }
    catch (err) { setError((err as Error).message) } finally { setBusy(false) }
  }

  const open = items.filter((i) => i.status === 'scheduled')
  return (
    <section className="desk-ticket-properties" aria-label="Scheduled replies">
      <h3><Clock size={13} /> Scheduled replies ({open.length})</h3>
      {error && <p className="desk-error" role="alert">{error}</p>}
      <p className="composer-channel-note">
        {sendingEnabled
          ? 'Scheduled sending is on. Replies are still not sent automatically — no sender exists yet, so a reply whose time arrives stays scheduled.'
          : 'Scheduled sending is off by default. A supervisor must enable it before replies can be scheduled.'}
      </p>
      {isManager && (
        <button type="button" className="desk-secondary" disabled={busy} onClick={() => void toggleSending()}>
          {sendingEnabled ? 'Turn scheduled sending off' : 'Enable scheduled sending'}
        </button>
      )}
      {open.length > 0 && (
        <div className="case-links-list">
          {open.map((r) => (
            <div key={r.id} className="case-link-row">
              <span>{r.mode === 'email' ? 'Email' : 'Web'} · {dateTime(r.send_at)} · {r.enabled ? 'Enabled' : 'Disabled'} — {r.body.slice(0, 60)}{r.body.length > 60 ? '…' : ''}</span>
              {canWrite && (
                <span className="inc16-row-actions">
                  <button type="button" className="desk-icon" aria-label={`${r.enabled ? 'Disable' : 'Enable'} scheduled reply`} title={`${r.enabled ? 'Disable' : 'Enable'} scheduled reply`} disabled={busy} onClick={() => void act(r, r.enabled ? 'disable' : 'enable')}>{r.enabled ? 'Off' : 'On'}</button>
                  <button type="button" className="desk-icon" aria-label="Cancel scheduled reply" title="Cancel scheduled reply" disabled={busy} onClick={() => void act(r, 'cancel')}>×</button>
                </span>
              )}
            </div>
          ))}
        </div>
      )}
      {canWrite && sendingEnabled && (
        <form className="case-links-form" onSubmit={(e) => void create(e)}>
          <label>Send at ({getDisplayTimezone()})<input type="datetime-local" lang="en-GB" value={when} disabled={busy} onChange={(e) => setWhen(e.target.value)} /></label>
          <label>Channel<select value={mode} disabled={busy} onChange={(e) => setMode(e.target.value as 'email' | 'web')}><option value="email">Email</option><option value="web">Web</option></select></label>
          <label>Reply<textarea rows={3} maxLength={40000} value={body} disabled={busy} onChange={(e) => setBody(e.target.value)} placeholder="Write the reply to send later…" /></label>
          <button type="submit" className="desk-secondary" disabled={!when || !body.trim() || busy}>{busy ? 'Scheduling…' : 'Schedule reply'}</button>
        </form>
      )}
    </section>
  )
}

export function ScheduledRepliesView({ onSelectTicket }: { onSelectTicket: (id: number) => void }) {
  const [items, setItems] = useState<ScheduledReply[]>([])
  const [sendingEnabled, setSendingEnabled] = useState(false)
  const [status, setStatus] = useState('scheduled')
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  useEffect(() => {
    setLoading(true); setError('')
    void api<{ items: ScheduledReply[]; sending_enabled: boolean }>(`/desk/scheduled-replies?status=${status}`)
      .then((d) => { setItems(d.items); setSendingEnabled(d.sending_enabled) })
      .catch((e) => setError((e as Error).message))
      .finally(() => setLoading(false))
  }, [status])

  return (
    <div className="inc16-queue-view">
      <h2>Scheduled replies</h2>
      <p className="composer-channel-note">
        {sendingEnabled
          ? 'Scheduled sending is on — but no sender exists yet, so nothing here is actually sent. Replies whose time arrives stay scheduled.'
          : 'Scheduled sending is off. A supervisor can enable it from any ticket’s scheduled-replies panel.'}
      </p>
      <div className="inc16-view-controls">
        <label>Status
          <select value={status} onChange={(e) => setStatus(e.target.value)}>
            <option value="scheduled">Scheduled</option>
            <option value="cancelled">Cancelled</option>
            <option value="sent">Sent</option>
            <option value="all">All</option>
          </select>
        </label>
      </div>
      {error && <div className="desk-error" role="alert">{error}</div>}
      {loading ? <LoadingState label="Loading scheduled replies…"/> : items.length === 0 ? (
        <EmptyState><Clock size={28} /><h2>No scheduled replies yet</h2><p>Schedule a reply from a ticket to see it here.</p><a className="desk-primary" href="#tickets">Set up scheduled replies</a><p><a href="#knowledge">Learn how scheduled replies work</a></p></EmptyState>
      ) : (
        <ul className="inc16-scheduled-list">
          {items.map((r) => (
            <li key={r.id}>
              <button type="button" onClick={() => onSelectTicket(r.ticket_id)}>
                <strong>Ticket #<TicketNo id={r.ticket_id}/></strong>
                <span>{r.mode === 'email' ? 'Email' : 'Web'} · {dateTime(r.send_at)} · {r.enabled ? 'Enabled' : 'Disabled'} · {r.status}</span>
                <span>{r.body.slice(0, 120)}{r.body.length > 120 ? '…' : ''}</span>
              </button>
            </li>
          ))}
        </ul>
      )}
      <p className="composer-channel-note"><Plus size={12} /> New scheduled replies are created from inside a ticket.</p>
    </div>
  )
}
