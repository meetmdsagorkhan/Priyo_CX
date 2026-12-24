import {formatDate,formatDateTime} from './datetime'
import { useEffect, useState } from 'react'
import {LoadingState} from './States'
import {fileSize} from './chatFiles'
import { FileText, Clock, Paperclip, CloudOff, ChevronUp, ChevronDown } from 'lucide-react'
import { ApiError, api } from './types'
import TimeEntries from './TimeEntries'
import AttachmentPicker, { encodeFile } from './AttachmentPicker'
import AttachmentDownload from './AttachmentDownload'

/* Ticket detail sub-tabs: Resolution, Time Entry, Attachments.
 * Zoho puts these at the bottom of the ticket detail; Priyo puts them
 * under the conversation, in the same pane, so the thread stays in
 * view. Time Entry reuses the existing TimeEntries section.
 */

type ResolutionItem = {
  id: string; body: string; notify_contact: boolean; notify: string
  article_draft_id: string | null; author_id: number; created_at: string
}

type AttachmentItem = {
  id: number; article_id: number; filename: string; size: number
  created_at: string; download_url: string; visibility?: 'private' | 'public'
}
type ScannerState = { configured: boolean; detail: string }

function ResolutionTab({ ticketId, canWrite, onSaved, onLatest }: {
  ticketId: number; canWrite: boolean; onSaved: (message: string) => void
  onLatest?: (text: string | null) => void
}) {
  const [items, setItems] = useState<ResolutionItem[]>([])
  const [body, setBody] = useState('')
  const [notify, setNotify] = useState(true)
  const [addArticle, setAddArticle] = useState(false)
  const [articleTitle, setArticleTitle] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(true)

  function load() {
    setLoading(true)
    void api<{ items: ResolutionItem[] }>(`/desk/tickets/${ticketId}/resolutions`)
      .then((d) => setItems(d.items))
      .catch((e) => setError((e as Error).message))
      .finally(() => setLoading(false))
  }
  useEffect(load, [ticketId])
  // The collapsed dock bar shows the latest resolution as a one-line
  // summary; the parent keeps it so the bar stays useful while closed.
  useEffect(() => { onLatest?.(items[0]?.body ?? null) }, [items])

  async function save() {
    if (!body.trim() || busy) return
    setBusy(true); setError('')
    try {
      const res = await api<{ notify: string; article_draft_id: string | null }>(
        `/desk/tickets/${ticketId}/resolutions`, 'POST',
        {
          request_id: crypto.randomUUID(), body: body.trim(),
          notify_contact: notify, save_and_add_article: addArticle,
          article_title: addArticle ? articleTitle.trim() || undefined : undefined,
        },
      )
      setBody(''); setArticleTitle(''); setAddArticle(false)
      load()
      const notifyNote = res.notify === 'sent'
        ? ' The customer was emailed the resolution.'
        : res.notify === 'skipped_no_email'
          ? ' The customer could not be emailed (no email conversation).'
          : res.notify === 'failed'
            ? ' Emailing the customer failed — the resolution is still saved.'
            : ''
      onSaved(`Resolution saved.${res.article_draft_id ? ' A knowledge draft was created for review.' : ''}${notifyNote}`)
    } catch (e) { setError((e as Error).message) } finally { setBusy(false) }
  }

  const latest = items[0]
  return (
    <div className="inc16-subtab">
      <h4>Resolution</h4>
      {loading ? <LoadingState label="Loading resolutions…"/> : latest ? (
        <div className="inc16-resolution-latest">
          <p>{latest.body}</p>
          <small>Saved {formatDateTime(latest.created_at,{labelled:true})} · {latest.notify === 'sent' ? 'Customer emailed' : latest.notify === 'skipped_no_email' ? 'Customer not emailed (no email conversation)' : latest.notify === 'failed' ? 'Email to customer failed' : 'Customer not notified'}{latest.article_draft_id ? ' · Knowledge draft created' : ''}</small>
        </div>
      ) : <p className="composer-channel-note">No resolution written yet. Write what was done and what the customer should do next.</p>}
      {items.length > 1 && <p className="composer-channel-note">{items.length} resolutions saved — the latest is shown above.</p>}
      {canWrite && (
        <>
          <label>Resolution<textarea rows={5} maxLength={20000} value={body} disabled={busy} onChange={(e) => setBody(e.target.value)} placeholder="What was done, and what should the customer do next?" /></label>
          <label className="inc16-check"><input type="checkbox" checked={notify} disabled={busy} onChange={(e) => setNotify(e.target.checked)} /> Notify contact by email</label>
          <label className="inc16-check"><input type="checkbox" checked={addArticle} disabled={busy} onChange={(e) => setAddArticle(e.target.checked)} /> Save and add as a knowledge article (draft for review)</label>
          {addArticle && <label>Article title<input maxLength={240} value={articleTitle} disabled={busy} onChange={(e) => setArticleTitle(e.target.value)} placeholder="Title for the knowledge draft" /></label>}
          {error && <p className="desk-error" role="alert">{error}</p>}
          <div className="inc16-subtab-actions">
            <button type="button" className="desk-primary" disabled={!body.trim() || busy} onClick={() => void save()}>{busy ? 'Saving…' : addArticle ? 'Save and add article' : 'Save resolution'}</button>
          </div>
        </>
      )}
    </div>
  )
}

function AttachmentsTab({ ticketId, canWrite, onSaved }: {
  ticketId: number; canWrite: boolean; onSaved: (message: string) => void
}) {
  const [items, setItems] = useState<AttachmentItem[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [files, setFiles] = useState<File[]>([])
  const [busy, setBusy] = useState(false)
  const [cloudNote, setCloudNote] = useState('')
  const [scanner, setScanner] = useState<ScannerState | null>(null)

  function load() {
    setLoading(true)
    void api<{ items: AttachmentItem[]; cloud_note: string; attachment_scanner?: ScannerState }>(`/desk/tickets/${ticketId}/attachments`)
      .then((d) => { setItems(d.items); setCloudNote(d.cloud_note); setScanner(d.attachment_scanner ?? null) })
      .catch((e) => setError((e as Error).message))
      .finally(() => setLoading(false))
  }
  useEffect(load, [ticketId])

  async function attach() {
    if (!files.length || busy) return
    setBusy(true); setError('')
    try {
      const attachments = await Promise.all(files.map(encodeFile))
      await api(`/desk/tickets/${ticketId}/messages`, 'POST', {
        request_id: crypto.randomUUID(), mode: 'note',
        body: `Files attached: ${files.map((f) => f.name).join(', ')}`,
        attachments,
      })
      setFiles([])
      load()
      onSaved('Files attached to the ticket as a private note.')
    } catch (e) {
      if (e instanceof ApiError) setError(e.message)
      else setError((e as Error).message)
    } finally { setBusy(false) }
  }

  return (
    <div className="inc16-subtab">
      <h4>Attachments ({items.length})</h4>
      {loading ? <LoadingState label="Loading attachments…"/> : items.length === 0 ? (
        <p className="composer-channel-note">This ticket has no attachments yet. Attach files from your computer, or from cloud storage once it is connected.</p>
      ) : (
        <ul className="inc16-attachment-list">
          {items.map((a) => (
            <li key={`${a.article_id}:${a.id}`}>
              <AttachmentDownload url={a.download_url} filename={a.filename} size={a.size}
                onRemove={canWrite ? async () => { await api(`/desk/tickets/${ticketId}/articles/${a.article_id}/attachments/${a.id}/delete`, 'POST', {}) } : undefined}
                onRemoved={() => { load(); onSaved(`Removed ${a.filename} from the ticket.`) }} />
              <small>{a.size != null ? `${fileSize(a.size)}` : ''} · {formatDate(a.created_at)} · {a.visibility === 'public' ? 'Customer can see this file' : 'Private — staff only'}</small>
            </li>
          ))}
        </ul>
      )}
      {error && <p className="desk-error" role="alert">{error}</p>}
      {canWrite && scanner && !scanner.configured && (
        <p className="desk-error" role="alert">Attachments cannot be added right now. {scanner.detail} Files already on the ticket stay listed above; downloading one also needs scanning.</p>
      )}
      {canWrite && (!scanner || scanner.configured) && (
        <>
          <AttachmentPicker files={files} disabled={busy} onChange={setFiles} onError={setError} visibilityHint="Choose files, then save them here. They are saved as a private note — the customer will not see them, and they are not sent with a reply or note from the composer above." />
          <div className="inc16-subtab-actions">
            <button type="button" className="desk-primary" disabled={!files.length || busy} onClick={() => void attach()}>{busy ? 'Saving…' : files.length ? `Save ${files.length} file${files.length === 1 ? '' : 's'} as private note` : 'Save attachments as private note'}</button>
            <button type="button" className="desk-secondary" disabled title={cloudNote} aria-disabled="true"><CloudOff size={14} /> Attach from cloud — not connected</button>
          </div>
          <p className="composer-channel-note">{cloudNote}</p>
        </>
      )}
    </div>
  )
}

export default function TicketDetailTabs({ ticketId, canWrite, onSaved, open, onToggle }: {
  ticketId: number; canWrite: boolean; onSaved: (message: string) => void
  open: boolean; onToggle: (open: boolean) => void
}) {
  const [tab, setTab] = useState<'resolution' | 'time' | 'attachments'>('resolution')
  const [latestResolution, setLatestResolution] = useState<string | null>(null)
  // A tab click while the dock is collapsed must show its content: selecting
  // a tab that stays hidden reads as an empty tab. The collapsed bar shows
  // only the latest resolution (never the tab names again — the tabs already
  // say Resolution / Time entry / Attachments).
  function chooseTab(next: 'resolution' | 'time' | 'attachments') {
    setTab(next)
    if (!open) onToggle(true)
  }
  return (
    <section className={'inc16-detail-tabs' + (open ? '' : ' detail-dock-collapsed')} aria-label="Ticket detail">
      <div className="inc16-tab-bar" role="tablist" aria-label="Ticket detail sections">
        <button role="tab" aria-selected={tab === 'resolution'} className={tab === 'resolution' ? 'active' : ''} onClick={() => chooseTab('resolution')}><FileText size={14} /> Resolution</button>
        <button role="tab" aria-selected={tab === 'time'} className={tab === 'time' ? 'active' : ''} onClick={() => chooseTab('time')}><Clock size={14} /> Time entry</button>
        <button role="tab" aria-selected={tab === 'attachments'} className={tab === 'attachments' ? 'active' : ''} onClick={() => chooseTab('attachments')}><Paperclip size={14} /> Attachments</button>
        {!open && latestResolution && <span className="detail-dock-summary">{`Resolution: ${latestResolution.slice(0, 80)}${latestResolution.length > 80 ? '…' : ''}`}</span>}
        <button type="button" className="desk-icon detail-dock-toggle" aria-label={open ? 'Collapse ticket details' : 'Expand ticket details'} title={open ? 'Collapse ticket details' : 'Expand ticket details'} aria-expanded={open} onClick={() => onToggle(!open)}>{open ? <ChevronDown size={16} /> : <ChevronUp size={16} />}</button>
      </div>
      <div className="inc16-detail-panel">
      {tab === 'resolution' && <ResolutionTab ticketId={ticketId} canWrite={canWrite} onSaved={onSaved} onLatest={setLatestResolution} />}
      {tab === 'time' && (
        <div className="inc16-subtab">
          <TimeEntries ticketId={ticketId} canWrite={canWrite} />
          <p className="composer-channel-note">Costs are in BDT. Hourly charges are minutes ÷ 60 × rate; a fixed charge counts its rate once.</p>
        </div>
      )}
      {tab === 'attachments' && <AttachmentsTab ticketId={ticketId} canWrite={canWrite} onSaved={onSaved} />}
      </div>
    </section>
  )
}
