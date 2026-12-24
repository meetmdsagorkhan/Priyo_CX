// Ticket recycle bin (D51): soft-deleted tickets, restore, and hard
// delete (purge) only from here, only after an explicit confirm.
// Mount this where the coordinator chooses (e.g. Operations or Setup);
// it is self-contained against /desk/ticket-recycle-bin.
import { useEffect, useState } from 'react'
import {LoadingState} from './States'
import { RotateCcw, Trash2 } from 'lucide-react'
import { api, dateTime } from './types'

type BinnedTicket = {
  id: number; number: string; title: string; state: string
  deleted_at: string | null; deleted_by: string | null
}

export default function TicketRecycleBin({ onRestored }: { onRestored?: (id: number) => void }) {
  const [items, setItems] = useState<BinnedTicket[] | null>(null)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [busy, setBusy] = useState(false)
  const [confirming, setConfirming] = useState<BinnedTicket | null>(null)

  async function load() {
    try {
      const data = await api<{ items: BinnedTicket[] }>('/desk/ticket-recycle-bin')
      setItems(data.items); setError('')
    } catch (e) { setError((e as Error).message) }
  }
  useEffect(() => { void load() }, [])

  async function restore(ticket: BinnedTicket) {
    setBusy(true); setError(''); setNotice('')
    try {
      await api(`/desk/tickets/${ticket.id}/restore`, 'POST', {})
      setNotice(`Ticket #${ticket.number} restored to its queue.`)
      await load(); onRestored?.(ticket.id)
    } catch (e) { setError((e as Error).message) } finally { setBusy(false) }
  }

  async function purge(ticket: BinnedTicket) {
    setBusy(true); setError(''); setNotice('')
    try {
      await api(`/desk/tickets/${ticket.id}/purge`, 'POST', { confirm: true })
      setConfirming(null)
      setNotice(`Ticket #${ticket.number} deleted for good.`)
      await load()
    } catch (e) { setError((e as Error).message) } finally { setBusy(false) }
  }

  return (
    <section aria-label="Ticket recycle bin">
      <h3>Ticket recycle bin</h3>
      <p>Deleted tickets wait here. Restore puts a ticket back in its queue;
        deleting for good is only possible from this bin.</p>
      {error ? <p className="desk-error" role="alert">{error}</p> : null}
      {notice ? <p role="status">{notice}</p> : null}
      {confirming ? (
        <div role="alertdialog" aria-label={`Delete ticket ${confirming.number} for good`}>
          <p>Delete ticket #{confirming.number} (“{confirming.title}”) for good?
            Its conversation and history are destroyed. This cannot be undone.</p>
          <button type="button" className="desk-primary" disabled={busy}
            onClick={() => void purge(confirming)}>
            {busy ? 'Deleting…' : 'Yes, delete for good'}
          </button>
          <button type="button" className="desk-secondary" disabled={busy}
            onClick={() => setConfirming(null)}>Keep in bin</button>
        </div>
      ) : null}
      {items === null && !error ? <LoadingState label="Loading the recycle bin…"/> : null}
      {items !== null && items.length === 0 ? <p>The recycle bin is empty.</p> : null}
      {items?.map(ticket => (
        <div key={ticket.id} className="case-link-row">
          <span>
            #{ticket.number} · {ticket.title}
            {ticket.deleted_at ? ` · binned ${dateTime(ticket.deleted_at)}` : ''}
            {ticket.deleted_by ? ` by ${ticket.deleted_by}` : ''}
          </span>
          <button type="button" className="desk-secondary" disabled={busy}
            onClick={() => void restore(ticket)}>
            <RotateCcw size={13} /> Restore
          </button>
          <button type="button" className="desk-secondary" disabled={busy}
            onClick={() => setConfirming(ticket)}>
            <Trash2 size={13} /> Delete for good…
          </button>
        </div>
      ))}
    </section>
  )
}
