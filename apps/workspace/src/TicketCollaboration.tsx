import { useEffect, useState } from 'react'
import { MessagesSquare, UserPlus, Wrench, X, Send } from 'lucide-react'
import { api } from './types'

/* Side chats, Followers and Skills on the ticket (inspector).
 *
 * Side-chat messages are recorded in Priyo and are NOT sent to the
 * collaborator — the panel says so next to every message. Following a
 * ticket records interest; it does not promise a notification yet.
 * Skills come from the bridge's known-skill list (capacity profiles
 * and routing rules) but a new skill can be typed in.
 */

type SideChat = {
  id: string; contact_name: string; contact_email: string; subject: string
  status: string; message_count: number; created_by: number; created_at: string
}
type SideChatMessage = { id: string; author_id: number; body: string; created_at: string }
type Follower = { ticket_id: number; agent_id: number; added_by: number; added_at: string }
type TicketSkill = { skill: string; added_by: number; added_at: string }

function SideChats({ ticketId, canWrite }: { ticketId: number; canWrite: boolean }) {
  const [chats, setChats] = useState<SideChat[]>([])
  const [openId, setOpenId] = useState<string | null>(null)
  const [messages, setMessages] = useState<SideChatMessage[]>([])
  const [name, setName] = useState('')
  const [email, setEmail] = useState('')
  const [subject, setSubject] = useState('')
  const [draft, setDraft] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  function load() {
    void api<{ items: SideChat[] }>(`/desk/tickets/${ticketId}/side-chats`)
      .then((d) => setChats(d.items))
      .catch((e) => setError((e as Error).message))
  }
  useEffect(load, [ticketId])

  async function openChat(id: string) {
    setOpenId(id); setMessages([])
    try {
      const d = await api<{ messages: SideChatMessage[] }>(`/desk/tickets/${ticketId}/side-chats/${id}`)
      setMessages(d.messages)
    } catch (e) { setError((e as Error).message) }
  }

  async function create(e: React.FormEvent) {
    e.preventDefault()
    if (!name.trim() || !email.trim() || !subject.trim() || busy) return
    setBusy(true); setError('')
    try {
      await api(`/desk/tickets/${ticketId}/side-chats`, 'POST', { contact_name: name.trim(), contact_email: email.trim(), subject: subject.trim() })
      setName(''); setEmail(''); setSubject(''); load()
    } catch (err) { setError((err as Error).message) } finally { setBusy(false) }
  }

  async function sendMessage() {
    if (!openId || !draft.trim() || busy) return
    setBusy(true); setError('')
    try {
      const m = await api<SideChatMessage>(`/desk/tickets/${ticketId}/side-chats/${openId}/messages`, 'POST', { body: draft.trim() })
      setMessages((old) => [...old, m]); setDraft(''); load()
    } catch (err) { setError((err as Error).message) } finally { setBusy(false) }
  }

  async function closeChat(id: string) {
    if (busy) return
    setBusy(true); setError('')
    try { await api(`/desk/tickets/${ticketId}/side-chats/${id}/close`, 'POST', {}); setOpenId(null); load() }
    catch (err) { setError((err as Error).message) } finally { setBusy(false) }
  }

  return (
    <section className="desk-ticket-properties" aria-label="Side chats">
      <h3><MessagesSquare size={13} /> Side chats ({chats.length})</h3>
      {error && <p className="desk-error" role="alert">{error}</p>}
      {chats.length === 0 && <p className="composer-channel-note">No side chats yet. A side chat is a conversation with an outside collaborator about this ticket — not the customer.</p>}
      {chats.map((c) => (
        <div key={c.id} className="inc16-side-chat">
          <button type="button" className="text-button" onClick={() => void openChat(c.id)}>{c.subject} · {c.contact_name} · {c.status}</button>
          {openId === c.id && (
            <div className="inc16-side-chat-thread">
              <p className="composer-channel-note">Messages are recorded in Priyo only — they are not sent to {c.contact_email} yet.</p>
              {messages.map((m) => <p key={m.id} className="inc16-side-chat-message">{m.body}</p>)}
              {c.status === 'open' && canWrite && (
                <>
                  <textarea rows={3} maxLength={40000} aria-label="Side chat message" value={draft} disabled={busy} onChange={(e) => setDraft(e.target.value)} placeholder="Record a message for the collaborator…" />
                  <div className="inc16-subtab-actions">
                    <button type="button" className="desk-secondary" disabled={!draft.trim() || busy} onClick={() => void sendMessage()}><Send size={13} /> Record message</button>
                    <button type="button" className="desk-secondary" disabled={busy} onClick={() => void closeChat(c.id)}>Close chat</button>
                  </div>
                </>
              )}
            </div>
          )}
        </div>
      ))}
      {canWrite && (
        <form className="case-links-form" onSubmit={(e) => void create(e)}>
          <label>Collaborator name<input value={name} maxLength={120} disabled={busy} onChange={(e) => setName(e.target.value)} placeholder="Outside collaborator" /></label>
          <label>Collaborator email<input type="email" value={email} maxLength={200} disabled={busy} onChange={(e) => setEmail(e.target.value)} placeholder="collaborator@example.com" /></label>
          <label>Subject<input value={subject} maxLength={200} disabled={busy} onChange={(e) => setSubject(e.target.value)} placeholder="What is this side chat about?" /></label>
          <button type="submit" className="desk-secondary" disabled={!name.trim() || !email.trim() || !subject.trim() || busy}>{busy ? 'Adding…' : 'Add side chat'}</button>
        </form>
      )}
    </section>
  )
}

function Followers({ ticketId, canWrite, userId }: { ticketId: number; canWrite: boolean; userId: number }) {
  const [items, setItems] = useState<Follower[]>([])
  const [following, setFollowing] = useState(false)
  const [agentId, setAgentId] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  function load() {
    void api<{ items: Follower[]; following: boolean }>(`/desk/tickets/${ticketId}/followers`)
      .then((d) => { setItems(d.items); setFollowing(d.following) })
      .catch((e) => setError((e as Error).message))
  }
  useEffect(load, [ticketId])

  async function toggleFollow() {
    if (busy) return
    setBusy(true); setError('')
    try { await api(`/desk/tickets/${ticketId}/${following ? 'unfollow' : 'follow'}`, 'POST', {}); load() }
    catch (err) { setError((err as Error).message) } finally { setBusy(false) }
  }

  async function add(e: React.FormEvent) {
    e.preventDefault()
    const id = Number(agentId)
    if (!id || busy) return
    setBusy(true); setError('')
    try { await api(`/desk/tickets/${ticketId}/followers`, 'POST', { agent_id: id }); setAgentId(''); load() }
    catch (err) { setError((err as Error).message) } finally { setBusy(false) }
  }

  async function remove(id: number) {
    if (busy) return
    setBusy(true); setError('')
    try { await api(`/desk/tickets/${ticketId}/followers/${id}/remove`, 'POST', {}); load() }
    catch (err) { setError((err as Error).message) } finally { setBusy(false) }
  }

  return (
    <section className="desk-ticket-properties" aria-label="Followers">
      <h3><UserPlus size={13} /> Followers ({items.length})</h3>
      {error && <p className="desk-error" role="alert">{error}</p>}
      {items.length === 0 && <p className="composer-channel-note">No followers yet. Following records interest in this ticket.</p>}
      {items.length > 0 && (
        <div className="case-links-list">
          {items.map((f) => (
            <div key={f.agent_id} className="case-link-row">
              <span>{f.agent_id === userId ? 'You' : 'Team member'}</span>
              {canWrite && <button type="button" className="desk-icon" aria-label={`Remove follower ${f.agent_id}`} title={`Remove follower ${f.agent_id}`} disabled={busy} onClick={() => void remove(f.agent_id)}><X size={13} /></button>}
            </div>
          ))}
        </div>
      )}
      {canWrite && (
        <>
          <button type="button" className="desk-secondary" disabled={busy} onClick={() => void toggleFollow()}>{following ? 'Unfollow this ticket' : 'Follow this ticket'}</button>
          <form className="case-links-form" onSubmit={(e) => void add(e)}>
            <label>Add follower (agent ID)<input type="number" min={1} value={agentId} disabled={busy} onChange={(e) => setAgentId(e.target.value)} placeholder="e.g. 7" /></label>
            <button type="submit" className="desk-secondary" disabled={!agentId || busy}>{busy ? 'Adding…' : 'Add follower'}</button>
          </form>
        </>
      )}
    </section>
  )
}

function TicketSkills({ ticketId, canWrite }: { ticketId: number; canWrite: boolean }) {
  const [items, setItems] = useState<TicketSkill[]>([])
  const [known, setKnown] = useState<string[]>([])
  const [skill, setSkill] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  function load() {
    void api<{ items: TicketSkill[]; known_skills: string[] }>(`/desk/tickets/${ticketId}/skills`)
      .then((d) => { setItems(d.items); setKnown(d.known_skills) })
      .catch((e) => setError((e as Error).message))
  }
  useEffect(load, [ticketId])

  async function add(value: string) {
    const cleaned = value.trim().toLowerCase()
    if (!cleaned || busy) return
    setBusy(true); setError('')
    try { await api(`/desk/tickets/${ticketId}/skills`, 'POST', { skill: cleaned }); setSkill(''); load() }
    catch (err) { setError((err as Error).message) } finally { setBusy(false) }
  }

  async function remove(value: string) {
    if (busy) return
    setBusy(true); setError('')
    try { await api(`/desk/tickets/${ticketId}/skills/${encodeURIComponent(value)}/remove`, 'POST', {}); load() }
    catch (err) { setError((err as Error).message) } finally { setBusy(false) }
  }

  return (
    <section className="desk-ticket-properties" aria-label="Skills">
      <h3><Wrench size={13} /> Skills ({items.length})</h3>
      {error && <p className="desk-error" role="alert">{error}</p>}
      {items.length === 0 && <p className="composer-channel-note">No skills set for this ticket. Skills help routing find the right agent.</p>}
      {items.length > 0 && (
        <div className="inc16-tag-list">
          {items.map((s) => (
            <span key={s.skill} className="inc16-tag">{s.skill}
              {canWrite && <button type="button" aria-label={`Remove skill ${s.skill}`} disabled={busy} onClick={() => void remove(s.skill)}>×</button>}
            </span>
          ))}
        </div>
      )}
      {canWrite && (
        <form className="case-links-form" onSubmit={(e) => { e.preventDefault(); void add(skill) }}>
          <label>Add skill<input list={`inc16-skills-${ticketId}`} value={skill} maxLength={40} disabled={busy} onChange={(e) => setSkill(e.target.value)} placeholder="e.g. billing" /></label>
          <datalist id={`inc16-skills-${ticketId}`}>{known.map((k) => <option key={k} value={k} />)}</datalist>
          <button type="submit" className="desk-secondary" disabled={!skill.trim() || busy}>{busy ? 'Adding…' : 'Add skill'}</button>
        </form>
      )}
    </section>
  )
}

export default function TicketCollaboration({ ticketId, canWrite, userId }: {
  ticketId: number; canWrite: boolean; userId: number
}) {
  return (
    <>
      <SideChats ticketId={ticketId} canWrite={canWrite} />
      <Followers ticketId={ticketId} canWrite={canWrite} userId={userId} />
      <TicketSkills ticketId={ticketId} canWrite={canWrite} />
    </>
  )
}
