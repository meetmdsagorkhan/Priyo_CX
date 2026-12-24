import { useEffect, useRef, useState } from 'react'
import { MoreHorizontal, Eye, EyeOff, Flag, Trash2, Copy, MessageSquareHeart, Zap, Check, GitMerge, Scissors, Link2 } from 'lucide-react'
import { api } from './types'

/* Ticket actions menu (conversation header): Follow, Mark as Unread,
 * Mark Spam, Delete, Clone, Send Feedback, Merge / Split / Link (which
 * open the inspector's Linked cases section — the merge/split/link
 * forms live there). Apply Macro stays in the inspector's Quick Macros
 * section — this menu does not duplicate it.
 * Every action reports what it actually did; Delete asks first, and
 * Spam closes the ticket through the normal approval gate.
 */

export default function TicketActions({ ticketId, ticketNumber, canWrite, isManager, isSpam, onRefresh, onNotice, onSelectTicket, isClosed, onCloseTicket, onReopenTicket, onOpenLinkedCases, onDeleted }: {
  ticketId: number
  ticketNumber: string
  canWrite: boolean
  isManager: boolean
  isSpam: boolean
  onRefresh: () => void
  onNotice: (message: string) => void
  onSelectTicket: (id: number) => void
  isClosed?: boolean
  onCloseTicket?: () => void
  onReopenTicket?: () => void
  /** Opens the inspector at the Linked cases section (merge/split/link forms). */
  onOpenLinkedCases?: () => void
  /** Selection-clearing contract (D51): called at once after a delete/recycle
   * so the desk clears the selected ticket and conversation instead of
   * reloading the deleted id. The server also returns clear_selection. */
  onDeleted?: (ticketId: number) => void
}) {
  const [open, setOpen] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [confirmDelete, setConfirmDelete] = useState(false)
  const [following, setFollowing] = useState(false)
  const wrap = useRef<HTMLDivElement>(null)
  const button = useRef<HTMLButtonElement>(null)

  useEffect(() => {
    void api<{ following: boolean }>(`/desk/tickets/${ticketId}/followers`)
      .then((d) => setFollowing(d.following))
      .catch(() => setFollowing(false))
  }, [ticketId])

  useEffect(() => {
    if (!open) return
    const close = (e: MouseEvent) => { if (wrap.current && !wrap.current.contains(e.target as Node)) setOpen(false) }
    const keys = (e: KeyboardEvent) => { if (e.key === 'Escape') { e.preventDefault(); setOpen(false); button.current?.focus() } }
    document.addEventListener('mousedown', close)
    document.addEventListener('keydown', keys)
    return () => { document.removeEventListener('mousedown', close); document.removeEventListener('keydown', keys) }
  }, [open ])

  function keyDown(e: React.KeyboardEvent) {
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault()
      const items = Array.from(wrap.current?.querySelectorAll<HTMLElement>('button[role="menuitem"]') ?? [])
      if (!items.length) return
      const index = items.indexOf(document.activeElement as HTMLElement)
      const next = e.key === 'ArrowDown' ? (index + 1) % items.length : (index - 1 + items.length) % items.length
      items[next]?.focus()
    }
  }

  async function run(label: string, path: string, body: unknown = {}) {
    if (busy || !canWrite) return
    setBusy(true); setError('')
    try {
      const res = await api<Record<string, unknown>>(path, 'POST', body)
      setOpen(false)
      return res
    } catch (e) {
      setError(`${label} failed: ${(e as Error).message}`)
      return null
    } finally { setBusy(false) }
  }

  async function follow() {
    const res = await run(following ? 'Unfollow' : 'Follow', `/desk/tickets/${ticketId}/${following ? 'unfollow' : 'follow'}`)
    if (res) { setFollowing(!following); onNotice(following ? 'You stopped following this ticket.' : 'You are now following this ticket.'); onRefresh() }
  }

  async function markUnread() {
    const res = await run('Mark as unread', `/desk/tickets/${ticketId}/unread`)
    if (res) { onNotice('Marked as unread. It will show as unread in the queue.'); onRefresh() }
  }

  async function spam() {
    const path = isSpam ? `/desk/tickets/${ticketId}/unspam` : `/desk/tickets/${ticketId}/spam`
    const res = await run(isSpam ? 'Remove spam mark' : 'Mark as spam', path)
    if (res) { onNotice(isSpam ? 'Spam mark removed. The ticket was reopened to its previous state.' : 'Marked as spam and closed.'); onRefresh() }
  }

  async function clone() {
    const res = await run('Clone', `/desk/tickets/${ticketId}/clone`, { request_id: crypto.randomUUID() })
    if (res && typeof res.ticket === 'object' && res.ticket !== null) {
      const ticket = res.ticket as { id: number; number: string }
      onNotice(`Cloned as ticket #${ticket.number}.`)
      onSelectTicket(ticket.id)
    }
  }

  async function feedback() {
    const res = await run('Send feedback', `/desk/tickets/${ticketId}/feedback`, {})
    if (res) {
      onNotice(res.status === 'invited'
        ? 'Feedback request recorded and a survey invitation was created. No delivery provider is configured, so nothing was sent yet.'
        : 'Feedback requested. No delivery provider is configured, so nothing was sent yet.')
      onRefresh()
    }
  }

  async function remove() {
    const res = await run('Delete', `/desk/tickets/${ticketId}/delete`)
    if (res) {
      onNotice(res.status === 'recycled'
        ? `Ticket #${ticketNumber} was moved to the recycle bin. It can be restored from there.`
        : `Ticket #${ticketNumber} was deleted.`)
      if (onDeleted) onDeleted(ticketId); else onRefresh()
    }
    setConfirmDelete(false)
  }

  if (!canWrite) return null
  return (
    <div className="thread-tools" ref={wrap}>
      <button ref={button} type="button" aria-label="Ticket actions" title="Ticket actions" aria-haspopup="menu" aria-expanded={open} disabled={busy} onClick={() => setOpen((v) => !v)}>
        <MoreHorizontal size={19} />
      </button>
      {open && (
        <nav role="menu" aria-label="Ticket actions" onKeyDown={keyDown} className="inc16-actions-menu">
          <button type="button" role="menuitem" disabled={busy} onClick={() => void follow()}>
            {following ? <EyeOff size={14} /> : <Eye size={14} />} {following ? 'Unfollow' : 'Follow'}
          </button>
          <button type="button" role="menuitem" disabled={busy} onClick={() => void markUnread()}>
            <Eye size={14} /> Mark as unread
          </button>
          <button type="button" role="menuitem" disabled={busy} onClick={() => void spam()}>
            <Flag size={14} /> {isSpam ? 'Remove spam mark' : 'Mark as spam'}
          </button>
          <button type="button" role="menuitem" disabled={busy} onClick={() => void clone()}>
            <Copy size={14} /> Clone ticket
          </button>
          {onOpenLinkedCases && (
            <>
              <button type="button" role="menuitem" disabled={busy} onClick={() => { setOpen(false); onOpenLinkedCases() }}>
                <GitMerge size={14} /> Merge tickets
              </button>
              <button type="button" role="menuitem" disabled={busy} onClick={() => { setOpen(false); onOpenLinkedCases() }}>
                <Scissors size={14} /> Split ticket
              </button>
              <button type="button" role="menuitem" disabled={busy} onClick={() => { setOpen(false); onOpenLinkedCases() }}>
                <Link2 size={14} /> Link a ticket
              </button>
            </>
          )}
          <button type="button" role="menuitem" disabled={busy} onClick={() => void feedback()}>
            <MessageSquareHeart size={14} /> Send feedback
          </button>
          {(onCloseTicket || onReopenTicket) && (
            <button type="button" role="menuitem" disabled={busy} onClick={() => { setOpen(false); if (isClosed) onReopenTicket?.(); else onCloseTicket?.() }}>
              <Check size={14} /> {isClosed ? 'Reopen ticket' : 'Close ticket'}
            </button>
          )}
          <button type="button" role="menuitem" disabled={busy} onClick={() => { setConfirmDelete(true) }}>
            <Trash2 size={14} /> Delete ticket
          </button>
          <p className="composer-channel-note"><Zap size={12} /> Apply a macro from the Quick macros section in the side panel.</p>
          {error && <p className="desk-error" role="alert">{error}</p>}
          {confirmDelete && (
            <div className="inc16-confirm-delete" role="alert">
              <p>Move ticket #{ticketNumber} to the recycle bin? It leaves every queue and count, and can be restored from the bin. Deleting for good is only possible from the bin.</p>
              <button type="button" className="desk-primary" disabled={busy} onClick={() => void remove()}>Move to recycle bin</button>
              <button type="button" className="desk-secondary" disabled={busy} onClick={() => setConfirmDelete(false)}>Keep ticket</button>
            </div>
          )}
          {isManager && <p className="composer-channel-note">You are a supervisor: feedback requests also create a survey invitation when a manual survey exists.</p>}
        </nav>
      )}
    </div>
  )
}
