import { useCallback, useEffect, useState } from 'react'
import {LoadingState} from './States'
import {fileSize} from './chatFiles'
import { Check, Eye, Flag, ImagePlus, MessageSquare, Paperclip, Pin, Plus, Search, Share2, ThumbsUp, X } from 'lucide-react'
import { api, dateTime } from './types'
import RichEditor from './RichEditor'
import { encodeFile } from './AttachmentPicker'
import {
 buildNewTopicPayload, emptyNewTopic, renderTopicBody,
 validateFeaturedImage, validateNewTopic, validateTopicFiles,
 TOPIC_CATEGORIES, TOPIC_SORTS, TOPIC_STATUSES, TOPIC_TYPES,
} from './communityTypes'
import {sanitizeRichHtml} from './knowledgeDraft'
import type {
 CommunityForum, CommunityTopic, NewTopicInput, TopicSort, TopicStatus, TopicType,
} from './communityTypes'

type Consent = { email_updates: boolean; whatsapp_updates: boolean; sms_updates: boolean; proactive_campaigns: boolean; suppression_reason: string }
type DetailTab = 'question' | 'replies' | 'insights'

const viewedKey = (id: string) => `priyo-community-viewed:${id}`

async function copyText(text: string): Promise<boolean> {
 try {
  await navigator.clipboard.writeText(text)
  return true
 } catch {
  return false
 }
}

export default function PortalCommunity({ userId }: { userId: number }) {
 const [topics, setTopics] = useState<CommunityTopic[]>([])
 const [total, setTotal] = useState(0)
 const [forums, setForums] = useState<CommunityForum[]>([])
 const [q, setQ] = useState('')
 const [typeFilter, setTypeFilter] = useState<TopicType | 'all'>('all')
 const [statusFilter, setStatusFilter] = useState<TopicStatus | 'all'>('all')
 const [forumFilter, setForumFilter] = useState<string | null>(null)
 const [sort, setSort] = useState<TopicSort>('recent')
 const [loading, setLoading] = useState(true)
 const [error, setError] = useState('')
 const [notice, setNotice] = useState('')

 const [selectedId, setSelectedId] = useState<string | null>(null)
 const [detail, setDetail] = useState<CommunityTopic | null>(null)
 const [detailTab, setDetailTab] = useState<DetailTab>('question')
 const [detailLoading, setDetailLoading] = useState(false)

 const [formOpen, setFormOpen] = useState(false)
 const [form, setForm] = useState<NewTopicInput>(emptyNewTopic())
 const [formFiles, setFormFiles] = useState<File[]>([])
 const [formImage, setFormImage] = useState<File | null>(null)
 const [formError, setFormError] = useState('')
 const [posting, setPosting] = useState(false)

 const [replyText, setReplyText] = useState<Record<string, string>>({})
 const [replyFiles, setReplyFiles] = useState<File[]>([])
 const [replyBusy, setReplyBusy] = useState(false)
 const [reportTarget, setReportTarget] = useState<{ kind: 'topic' | 'reply'; id: string } | null>(null)
 const [reportReason, setReportReason] = useState('')
 const [reportBusy, setReportBusy] = useState(false)

 const [consent, setConsent] = useState<Consent | null>(null)
 const [savingConsent, setSavingConsent] = useState(false)
 const [consentNotice, setConsentNotice] = useState('')

 const loadForums = useCallback(async () => {
  try {
   const res = await api<{ items: CommunityForum[] }>('/portal/community/forums')
   setForums(res.items)
  } catch { /* forums are optional */ }
 }, [])

 const load = useCallback(async () => {
  setLoading(true); setError('')
  try {
   const params = new URLSearchParams({ q, sort })
   if (typeFilter !== 'all') params.set('type', typeFilter)
   if (statusFilter !== 'all') params.set('status', statusFilter)
   if (forumFilter) params.set('forum_id', forumFilter)
   const res = await api<{ items: CommunityTopic[]; total: number }>('/portal/community?' + params.toString())
   setTopics(res.items)
   setTotal(res.total)
  } catch (e) {
   setError((e as Error).message)
  } finally {
   setLoading(false)
  }
 }, [q, typeFilter, statusFilter, forumFilter, sort])

 useEffect(() => { void load() }, [load])
 useEffect(() => { void loadForums() }, [loadForums])
 useEffect(() => { void api<Consent>('/portal/consent').then(setConsent).catch(() => {}) }, [])

 const loadDetail = useCallback(async (id: string) => {
  setDetailLoading(true)
  try {
   const topic = await api<CommunityTopic>(`/portal/community/${id}`)
   setDetail(topic)
   try {
    if (!sessionStorage.getItem(viewedKey(id))) {
     sessionStorage.setItem(viewedKey(id), '1')
     void api(`/portal/community/${id}/view`, 'POST', {}).catch(() => {})
    }
   } catch { /* view counting is best-effort */ }
  } catch (e) {
   setError((e as Error).message)
  } finally {
   setDetailLoading(false)
  }
 }, [])

 useEffect(() => {
  setDetail(null); setDetailTab('question')
  if (selectedId) void loadDetail(selectedId)
 }, [selectedId, loadDetail])

 const selected = detail && detail.id === selectedId ? detail : topics.find(t => t.id === selectedId) || null
 const forumName = (id: string | null) => forums.find(f => f.id === id)?.name || (id ? 'Unknown forum' : 'No forum')

 async function ask(e: React.FormEvent) {
  e.preventDefault()
  const problem = validateNewTopic({ ...form, sticky: false })
  if (problem) { setFormError(problem); return }
  const filesProblem = validateTopicFiles(formFiles)
  if (filesProblem) { setFormError(filesProblem); return }
  if (formImage) {
   const imageProblem = validateFeaturedImage(formImage)
   if (imageProblem) { setFormError(imageProblem); return }
  }
  setPosting(true); setFormError(''); setNotice('')
  try {
   // The portal payload has no sticky field (staff-only; extra fields are
   // forbidden server-side), so strip it before posting.
   const { sticky: _portalSticky, ...payload } = buildNewTopicPayload(form)
   const created = await api<{ id: string; ticket_requested: boolean }>('/portal/community', 'POST', payload)
   for (const file of formFiles) {
    await api(`/portal/community/${created.id}/attachments`, 'POST', await encodeFile(file))
   }
   if (formImage) {
    await api(`/portal/community/${created.id}/featured-image`, 'POST', await encodeFile(formImage))
   }
   setForm(emptyNewTopic()); setFormFiles([]); setFormImage(null); setFormOpen(false)
   setNotice(created.ticket_requested
    ? 'Your question was posted. You asked for a support ticket — our team will create one from it and link it here.'
    : 'Your question was posted to the community.')
   await load()
   setSelectedId(created.id)
  } catch (err) {
   setFormError((err as Error).message)
  } finally {
   setPosting(false)
  }
 }

 async function reply(topicId: string) {
  const text = (replyText[topicId] || '').trim()
  if (text.length < 2 || replyBusy) return
  const filesProblem = validateTopicFiles(replyFiles)
  if (filesProblem) { setError(filesProblem); return }
  setReplyBusy(true); setError('')
  try {
   await api(`/portal/community/${topicId}/replies`, 'POST', {
    body: text,
    attachments: await Promise.all(replyFiles.map(file => encodeFile(file))),
   })
   setReplyText(old => ({ ...old, [topicId]: '' })); setReplyFiles([])
   await loadDetail(topicId)
   await load()
  } catch (err) {
   setError((err as Error).message)
  } finally {
   setReplyBusy(false)
  }
 }

 async function vote(topicId: string) {
  try {
   await api(`/portal/community/${topicId}/vote`, 'POST', {})
   await loadDetail(topicId)
   await load()
  } catch (err) { setError((err as Error).message) }
 }

 async function accept(topicId: string, replyId: string) {
  try {
   await api(`/portal/community/${topicId}/accept/${replyId}`, 'POST', {})
   await loadDetail(topicId)
   await load()
  } catch (err) { setError((err as Error).message) }
 }

 async function follow(topicId: string) {
  try {
   await api(`/portal/community/${topicId}/follow`, 'POST', {})
   await loadDetail(topicId)
   await load()
  } catch (err) { setError((err as Error).message) }
 }

 async function shareTopic(topic: CommunityTopic) {
  const url = `${location.origin}${location.pathname}#portal?tab=community`
  const shared = 'share' in navigator && typeof navigator.share === 'function'
   ? await navigator.share({ title: topic.title, text: topic.title, url }).then(() => true).catch(() => false)
   : false
  if (shared) return
  const copied = await copyText(`${topic.title} — Priyo community\n${url}`)
  setNotice(copied ? 'Link copied.' : 'Could not copy the link in this browser.')
 }

 async function submitReport(e: React.FormEvent) {
  e.preventDefault()
  if (!reportTarget || reportReason.trim().length < 5) return
  setReportBusy(true)
  try {
   await api('/portal/community/reports', 'POST', { target: reportTarget.kind, target_id: reportTarget.id, reason: reportReason.trim() })
   setNotice('Thanks — your report was sent to our moderators.')
   setReportTarget(null); setReportReason('')
  } catch (err) { setError((err as Error).message) } finally { setReportBusy(false) }
 }

 function pickFiles(picked: File[]) {
  const combined = [...replyFiles, ...picked]
  const problem = validateTopicFiles(combined)
  if (problem) { setError(problem); return }
  setReplyFiles(combined)
  setError('')
 }

 async function saveConsent(next: Consent) {
  if (savingConsent) return
  setSavingConsent(true); setConsentNotice('')
  try {
   setConsent(await api<Consent>('/portal/consent', 'PUT', next))
   setConsentNotice('Communication preferences saved.')
  } catch (err) {
   setError((err as Error).message)
  } finally {
   setSavingConsent(false)
  }
 }

 return <section className="portal-intake cx-portal-community" aria-label="Community Q&A and preferences">
  <h2><MessageSquare size={18} /> Community Q&amp;A</h2>
  <p>Ask questions, share solutions, and manage your communication preferences.</p>
  {notice && <p className="portal-notice" role="status">{notice}</p>}
  {error && <p className="desk-error" role="alert">{error}</p>}

  {consent && <section className="new-customer-intake" aria-label="Communication preferences">
   <h3>Communication preferences</h3>
   <fieldset className="portal-intake-fields" disabled={savingConsent}>
    <label className="portal-question-check"><input type="checkbox" checked={consent.email_updates} onChange={e => void saveConsent({ ...consent, email_updates: e.target.checked })} />Email case updates</label>
    <label className="portal-question-check"><input type="checkbox" checked={consent.whatsapp_updates} onChange={e => void saveConsent({ ...consent, whatsapp_updates: e.target.checked })} />WhatsApp updates</label>
    <label className="portal-question-check"><input type="checkbox" checked={consent.sms_updates} onChange={e => void saveConsent({ ...consent, sms_updates: e.target.checked })} />SMS updates</label>
    <label className="portal-question-check"><input type="checkbox" checked={consent.proactive_campaigns} onChange={e => void saveConsent({ ...consent, proactive_campaigns: e.target.checked })} />Proactive service announcements</label>
   </fieldset>
   {consentNotice && <p className="portal-notice" role="status">{consentNotice}</p>}
  </section>}

  <button type="button" className="desk-primary" onClick={() => setFormOpen(v => !v)}><Plus size={14} />{formOpen ? 'Close new question' : 'Ask the community'}</button>

  {formOpen && <form className="new-customer-intake" onSubmit={e => void ask(e)} aria-label="Ask the community">
   <h3>Ask the community</h3>
   <fieldset className="portal-intake-fields" disabled={posting}>
    <div className="field-pair">
     <label>Type<select value={form.type} onChange={e => setForm(old => ({ ...old, type: e.target.value as TopicType }))}>{TOPIC_TYPES.map(t => <option key={t.value} value={t.value}>{t.label}</option>)}</select></label>
     <label>Forum<select value={form.forum_id || ''} onChange={e => setForm(old => ({ ...old, forum_id: e.target.value || null }))}><option value="">No forum (general)</option>{forums.map(f => <option key={f.id} value={f.id}>{f.name}</option>)}</select></label>
    </div>
    <label>Question title<input required minLength={4} maxLength={200} value={form.title} onChange={e => setForm(old => ({ ...old, title: e.target.value }))} /></label>
    <label>Category<select value={form.category} onChange={e => setForm(old => ({ ...old, category: e.target.value }))}>{TOPIC_CATEGORIES.map(c => <option key={c} value={c}>{c}</option>)}</select></label>
    <span className="cx-field-label">Details</span>
    <RichEditor id="cx-portal-topic-body" label="Question details" value={form.body} onChange={value => setForm(old => ({ ...old, body: value }))} placeholder="Describe your question…" />
    <label>Tags (comma-separated, up to 10)<input maxLength={400} value={form.tags} onChange={e => setForm(old => ({ ...old, tags: e.target.value }))} placeholder="billing, refund" /></label>
    <details className="cx-seo">
     <summary>Search (SEO) — optional</summary>
     <label>Title tag<input maxLength={70} value={form.seoTitle} onChange={e => setForm(old => ({ ...old, seoTitle: e.target.value }))} /></label>
     <label className="portal-question-check"><input type="checkbox" checked={form.seoUseInTitle} onChange={e => setForm(old => ({ ...old, seoUseInTitle: e.target.checked }))} />Use this title in the page &lt;title&gt; tag</label>
     <label>Meta keywords<input maxLength={255} value={form.seoKeywords} onChange={e => setForm(old => ({ ...old, seoKeywords: e.target.value }))} /></label>
     <label>Meta description<textarea rows={2} maxLength={160} value={form.seoDescription} onChange={e => setForm(old => ({ ...old, seoDescription: e.target.value }))} /></label>
    </details>
    <label>Notify by email (up to 5, comma-separated)<input maxLength={500} value={form.emailTo} onChange={e => setForm(old => ({ ...old, emailTo: e.target.value }))} placeholder="colleague@example.com" /></label>
    <label className="portal-question-check"><input type="checkbox" checked={form.follow} onChange={e => setForm(old => ({ ...old, follow: e.target.checked }))} />Follow — notify me about replies</label>
    <label className="portal-question-check"><input type="checkbox" checked={form.wantsTicket} onChange={e => setForm(old => ({ ...old, wantsTicket: e.target.checked }))} />Also raise a support ticket for this question</label>
    <label>Attachments (up to 3 files, 20 MB each — scanned before saving)<span className="cx-file-row"><Paperclip size={14} /><input type="file" multiple aria-label="Attach files to question" onChange={e => { const picked = Array.from(e.target.files ?? []); const combined = [...formFiles, ...picked]; const problem = validateTopicFiles(combined); if (problem) setFormError(problem); else { setFormFiles(combined); setFormError('') } e.target.value = '' }} /></span></label>
    {formFiles.length > 0 && <ul className="cx-file-list">{formFiles.map((file, i) => <li key={i}>{file.name} <button type="button" className="desk-icon" aria-label={'Remove ' + file.name} title={'Remove ' + file.name} onClick={() => setFormFiles(files => files.filter((_, j) => i !== j))}><X size={14} /></button></li>)}</ul>}
    <label>Featured image (JPEG, PNG or GIF, max 1 MB)<span className="cx-file-row"><ImagePlus size={14} /><input type="file" accept=".jpg,.jpeg,.png,.gif" aria-label="Featured image" onChange={e => { const file = e.target.files?.[0]; if (file) { const problem = validateFeaturedImage(file); if (problem) setFormError(problem); else { setFormImage(file); setFormError('') } } e.target.value = '' }} /></span></label>
    {formImage && <p className="portal-notice">Featured image: {formImage.name} <button type="button" className="desk-secondary" onClick={() => setFormImage(null)}>Remove</button></p>}
    <button type="submit" className="desk-primary" disabled={posting}>{posting ? 'Posting…' : 'Post question'}</button>
   </fieldset>
   {formError && <p className="desk-error" role="alert">{formError}</p>}
  </form>}

  <div className="cx-topic-controls" role="search" aria-label="Topic filters">
   <label className="desk-search"><Search size={16} /><input aria-label="Search community topics" placeholder="Search community Q&A…" value={q} onChange={e => setQ(e.target.value)} /></label>
   <label>Type<select aria-label="Filter by type" value={typeFilter} onChange={e => setTypeFilter(e.target.value as TopicType | 'all')}><option value="all">Type: All</option>{TOPIC_TYPES.map(t => <option key={t.value} value={t.value}>{t.label}</option>)}</select></label>
   <label>Status<select aria-label="Filter by status" value={statusFilter} onChange={e => setStatusFilter(e.target.value as TopicStatus | 'all')}><option value="all">Status: All</option>{TOPIC_STATUSES.map(s => <option key={s.value} value={s.value}>{s.label}</option>)}</select></label>
   <label>Forum<select aria-label="Filter by forum" value={forumFilter || ''} onChange={e => setForumFilter(e.target.value || null)}><option value="">All forums</option>{forums.map(f => <option key={f.id} value={f.id}>{f.name}</option>)}</select></label>
   <label>Sort<select aria-label="Sort topics" value={sort} onChange={e => setSort(e.target.value as TopicSort)}>{TOPIC_SORTS.map(s => <option key={s.value} value={s.value}>{s.label}</option>)}</select></label>
  </div>
  <p className="composer-channel-note" role="status">{total} {total === 1 ? 'topic' : 'topics'}. Sticky topics stay first.</p>

  {loading ? <LoadingState label="Loading community topics…"/> : !topics.length ? <p>No community questions yet.</p> : topics.map(t => (
   <article key={t.id} className="new-customer-intake">
    <header>
     <div><h3>{t.sticky && <><Pin size={13} /> </>}{t.title}</h3><p>{t.category || 'Not set'} · {t.type} · {t.status} · {t.author_name} · {forumName(t.forum_id)} · <Eye size={12} /> {t.views} · {t.comments} {t.comments === 1 ? 'comment' : 'comments'} · {t.likes} {t.likes === 1 ? 'like' : 'likes'} · {dateTime(t.created_at)}</p></div>
     <button type="button" className="desk-secondary" onClick={() => void vote(t.id)}><ThumbsUp size={13} /> {t.votes}</button>
    </header>
    {selected?.id === t.id ? <>
     {detailLoading && !detail ? <LoadingState label="Loading topic…"/> : <>
      {selected.featured_image?.data && <img className="cx-featured-image" alt="" src={`data:${selected.featured_image['mime-type']};base64,${selected.featured_image.data}`} />}
      <div className="cx-detail-tabs" role="tablist" aria-label="Topic detail">
       {([['question', 'Question'], ['replies', `Replies (${selected.replies.length})`], ['insights', 'Insights']] as [DetailTab, string][]).map(([key, label]) => (
        <button key={key} type="button" role="tab" aria-selected={detailTab === key} className={detailTab === key ? 'selected' : ''} onClick={() => setDetailTab(key)}>{label}</button>
       ))}
      </div>
      {detailTab === 'question' && <>
       <div className="cx-richtext-preview" dangerouslySetInnerHTML={{ __html: renderTopicBody(selected.body, sanitizeRichHtml) }} />
       {selected.tags.length > 0 && <p className="cx-tags">{selected.tags.map(tag => <span key={tag}>{tag}</span>)}</p>}
       {selected.attachments.length > 0 && <ul className="cx-file-list">{selected.attachments.map(a => <li key={a.filename}><a href={`/priyo/cx/portal/community/${selected.id}/attachments/${encodeURIComponent(a.filename)}`}><Paperclip size={13} />{a.filename}</a> <small>({fileSize(a.size)}, scanned)</small></li>)}</ul>}
       {selected.escalated_ticket_id && <p className="portal-notice">Our team turned this question into a support ticket — you can follow it in Your requests.</p>}
       {selected.ticket_requested && !selected.escalated_ticket_id && <p className="portal-notice">You asked for a support ticket for this question. Our team will create one and link it here.</p>}
      </>}
      {detailTab === 'replies' && <>
       {selected.replies.map(r => <div key={r.id} className="portal-file-note">
        <strong>{r.author_name}{r.staff ? ' (Support)' : ''}</strong>{selected.accepted_reply_id === r.id && <span> · <Check size={12} /> Accepted solution</span>}
        <div className="cx-richtext-preview" dangerouslySetInnerHTML={{ __html: renderTopicBody(r.body, sanitizeRichHtml) }} />
        {r.attachments.length > 0 && <ul className="cx-file-list">{r.attachments.map(a => <li key={a.filename}><Paperclip size={13} />{a.filename} <small>({fileSize(a.size)}, scanned)</small></li>)}</ul>}
        {selected.author_id === userId && selected.accepted_reply_id !== r.id && <button type="button" className="desk-secondary" onClick={() => void accept(selected.id, r.id)}>Mark accepted</button>}
        <button type="button" className="desk-secondary" onClick={() => { setReportTarget({ kind: 'reply', id: r.id }); setReportReason('') }}><Flag size={12} />Report</button>
       </div>)}
       <div className="portal-search">
        <RichEditor id={`cx-portal-reply-${selected.id}`} label="Write a reply" value={replyText[selected.id] || ''} onChange={value => setReplyText(old => ({ ...old, [selected.id]: value }))} placeholder="Write a reply…" />
       </div>
       <label>Attachments (up to 3 files, 20 MB each — scanned before saving)<span className="cx-file-row"><Paperclip size={14} /><input type="file" multiple aria-label="Attach files to reply" onChange={e => { pickFiles(Array.from(e.target.files ?? [])); e.target.value = '' }} /></span></label>
       {replyFiles.length > 0 && <ul className="cx-file-list">{replyFiles.map((file, i) => <li key={i}>{file.name} <button type="button" className="desk-icon" aria-label={'Remove ' + file.name} title={'Remove ' + file.name} onClick={() => setReplyFiles(files => files.filter((_, j) => i !== j))}><X size={14} /></button></li>)}</ul>}
       <button type="button" className="desk-primary" disabled={replyBusy || !(replyText[selected.id] || '').trim()} onClick={() => void reply(selected.id)}>{replyBusy ? 'Posting…' : 'Reply'}</button>
      </>}
      {detailTab === 'insights' && <div className="cx-stat-grid">
       {([['Views', selected.views], ['Replies', selected.replies.length], ['Likes', selected.votes], ['Followers', selected.followers]] as [string, number][]).map(([label, value]) => (
        <div key={label} className="cx-stat-card"><strong>{value.toLocaleString()}</strong><span>{label}</span></div>
       ))}
      </div>}
      <footer>
       <button type="button" className="desk-secondary" onClick={() => void follow(selected.id)}>{selected.following ? 'Following ✓' : 'Follow'} ({selected.followers})</button>
       <button type="button" className="desk-secondary" onClick={() => void shareTopic(selected)}><Share2 size={13} />Share</button>
       <button type="button" className="desk-secondary" onClick={() => { setReportTarget({ kind: 'topic', id: selected.id }); setReportReason('') }}><Flag size={13} />Report</button>
       <button type="button" className="desk-secondary" onClick={() => { setSelectedId(null) }}>Close</button>
      </footer>
      {reportTarget && <form className="new-customer-intake" onSubmit={e => void submitReport(e)} aria-label="Report content">
       <label>Why are you reporting this?<textarea required minLength={5} maxLength={1000} rows={2} value={reportReason} onChange={e => setReportReason(e.target.value)} /></label>
       <footer><button type="button" className="desk-secondary" onClick={() => setReportTarget(null)}>Cancel</button><button type="submit" className="desk-primary" disabled={reportBusy || reportReason.trim().length < 5}>File report</button></footer>
      </form>}
     </>}
    </> : <>
     <div className="cx-richtext-preview" dangerouslySetInnerHTML={{ __html: renderTopicBody(t.body, sanitizeRichHtml) }} />
     <footer>
      <button type="button" className="desk-secondary" onClick={() => setSelectedId(t.id)}>View replies ({t.replies.length})</button>
      <button type="button" className="desk-secondary" onClick={() => void vote(t.id)}><ThumbsUp size={13} /> {t.votes}</button>
     </footer>
    </>}
   </article>
  ))}
 </section>
}
