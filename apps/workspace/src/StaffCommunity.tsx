import { useCallback, useEffect, useRef, useState } from 'react'
import {EmptyState,LoadingState} from './States'
import {fileSize} from './chatFiles'
import { AlertTriangle, ArrowLeft, ArrowUpRight, BarChart3, Check, ChevronRight, Eye, Flag, LayoutGrid, List,  MessageSquare, Pin, Recycle, RefreshCw, RotateCcw, Search, Send, Share2, ShieldAlert, ThumbsUp, Trash2, Plus, X, Paperclip, ImagePlus } from 'lucide-react'
import { ApiError, api, dateTime } from './types'
import type { Group, User } from './types'
import { escalateLockKey, isUncertainWriteError } from './adminValidation'
import RichEditor from './RichEditor'
import { encodeFile } from './AttachmentPicker'
import {
 buildNewTopicPayload, emptyNewTopic, renderTopicBody,
 validateFeaturedImage, validateNewTopic, validateTopicFiles,
 TOPIC_CATEGORIES, TOPIC_SORTS, TOPIC_STATUSES, TOPIC_TYPES,
} from './communityTypes'
import {sanitizeRichHtml} from './knowledgeDraft'
import TicketNo from './TicketNo'
import {personName,presentDateTime,text} from './present'
const words=(v:string|null|undefined)=>v?v.replace(/_/g,' ').replace(/^./,c=>c.toUpperCase()):''
import type {
 CommunityDashboard, CommunityForum, CommunityTopic, ModerationQueue, NewTopicInput,
 RecycleBin, TopicSort, TopicStatus, TopicType,
} from './communityTypes'

type Tab = 'topics' | 'forums' | 'dashboard' | 'moderation' | 'recycle'
type DetailTab = 'question' | 'replies' | 'insights'
type Density = 'cards' | 'table'

const viewedKey = (id: string) => `priyo-community-viewed:${id}`

async function copyText(text: string): Promise<boolean> {
 try {
  await navigator.clipboard.writeText(text)
  return true
 } catch {
  try {
   const area = document.createElement('textarea')
   area.value = text
   document.body.appendChild(area)
   area.select()
   document.execCommand('copy')
   document.body.removeChild(area)
   return true
  } catch {
   return false
  }
 }
}

function fileToUpload(file: File) {
 return encodeFile(file)
}

export default function StaffCommunity({ user, groups, initialTopicId }: { user: User; groups: Group[]; initialTopicId?: string | null }) {
 const writableGroups = groups.filter(g => g.can_write !== false)
 const [tab, setTab] = useState<Tab>('topics')
 const [topics, setTopics] = useState<CommunityTopic[]>([])
 const [totalTopics, setTotalTopics] = useState(0)
 const [forums, setForums] = useState<CommunityForum[]>([])
 const [search, setSearch] = useState('')
 const [query, setQuery] = useState('')
 const [typeFilter, setTypeFilter] = useState<TopicType | 'all'>('all')
 const [statusFilter, setStatusFilter] = useState<TopicStatus | 'all'>('all')
 const [forumFilter, setForumFilter] = useState<string | null>(null)
 const [sort, setSort] = useState<TopicSort>('recent')
 const [density, setDensity] = useState<Density>('cards')
 const [showCounts, setShowCounts] = useState(true)
 const [selectedId, setSelectedId] = useState<string | null>(initialTopicId || null)
 const [detail, setDetail] = useState<CommunityTopic | null>(null)
 const [detailTab, setDetailTab] = useState<DetailTab>('question')
 const [detailLoading, setDetailLoading] = useState(false)
 const [loading, setLoading] = useState(true)
 const [error, setError] = useState('')
 const [notice, setNotice] = useState('')

 const [dashboard, setDashboard] = useState<CommunityDashboard | null>(null)
 const [dashboardLoading, setDashboardLoading] = useState(false)
 const [moderation, setModeration] = useState<ModerationQueue | null>(null)
 const [moderationLoading, setModerationLoading] = useState(false)
 const [recycle, setRecycle] = useState<RecycleBin | null>(null)
 const [recycleLoading, setRecycleLoading] = useState(false)

 const [newOpen, setNewOpen] = useState(false)
 useEffect(()=>{const open=()=>{if(window.location.hash.includes('?new=1')){setTab('topics');setNewOpen(true)}};open();window.addEventListener('hashchange',open);return()=>window.removeEventListener('hashchange',open)},[])
 const [form, setForm] = useState<NewTopicInput>(emptyNewTopic())
 const [formFiles, setFormFiles] = useState<File[]>([])
 const [formImage, setFormImage] = useState<File | null>(null)
 const [formError, setFormError] = useState('')
 const [formBusy, setFormBusy] = useState(false)

 const [forumForm, setForumForm] = useState({ name: '', description: '', category: 'General', position: 0 })
 const [forumError, setForumError] = useState('')
 const [forumBusy, setForumBusy] = useState(false)

 const [replyDraft, setReplyDraft] = useState('')
 const [replyFiles, setReplyFiles] = useState<File[]>([])
 const [replyBusy, setReplyBusy] = useState(false)
 const [replyError, setReplyError] = useState('')
 const [replyUncertain, setReplyUncertain] = useState(false)

 const [reportTarget, setReportTarget] = useState<{ kind: 'topic' | 'reply'; id: string } | null>(null)
 const [reportReason, setReportReason] = useState('')
 const [reportBusy, setReportBusy] = useState(false)
 const [resolveAction, setResolveAction] = useState<Record<string, string>>({})
 const [resolveNotes, setResolveNotes] = useState<Record<string, string>>({})
 const [modBusy, setModBusy] = useState(false)

 const [escalateGroupId, setEscalateGroupId] = useState<number>(writableGroups[0]?.id || 0)
 const [escalateBusy, setEscalateBusy] = useState(false)
 const [escalateError, setEscalateError] = useState('')
 const [escalateUncertain, setEscalateUncertain] = useState(false)
 const [shareNote, setShareNote] = useState('')

 const searchInputRef = useRef<HTMLInputElement>(null)
 const activeTopicRef = useRef<string | null>(selectedId)
 activeTopicRef.current = selectedId

 useEffect(() => { if (initialTopicId) setSelectedId(initialTopicId) }, [initialTopicId])
 useEffect(() => { if (!escalateGroupId && writableGroups[0]) setEscalateGroupId(writableGroups[0].id) }, [escalateGroupId, writableGroups])
 useEffect(() => {
  const timer = setTimeout(() => setQuery(search), 250)
  return () => clearTimeout(timer)
 }, [search])

 const loadForums = useCallback(async () => {
  try {
   const res = await api<{ items: CommunityForum[] }>('/desk/community/forums')
   setForums(res.items)
  } catch { /* forums are optional; the topic list still works without them */ }
 }, [])

 const loadTopics = useCallback(async () => {
  setLoading(true); setError('')
  try {
   const params = new URLSearchParams({ q: query, sort })
   if (typeFilter !== 'all') params.set('type', typeFilter)
   if (statusFilter !== 'all') params.set('status', statusFilter)
   if (forumFilter) params.set('forum_id', forumFilter)
   const res = await api<{ items: CommunityTopic[]; total: number }>('/desk/community?' + params.toString())
   setTopics(res.items)
   setTotalTopics(res.total)
   setSelectedId(old => {
    if (old && res.items.some(t => t.id === old)) return old
    if (initialTopicId && res.items.some(t => t.id === initialTopicId)) return initialTopicId
    return window.matchMedia('(min-width: 761px)').matches ? (res.items[0]?.id ?? null) : null
   })
   return res.items
  } catch (e) {
   setError((e as Error).message)
   return null
  } finally {
   setLoading(false)
  }
 }, [query, typeFilter, statusFilter, forumFilter, sort, initialTopicId])

 useEffect(() => { void loadTopics() }, [loadTopics])
 useEffect(() => { void loadForums() }, [loadForums])

 const loadDashboard = useCallback(async () => {
  setDashboardLoading(true)
  try { setDashboard(await api<CommunityDashboard>('/desk/community/dashboard')) }
  catch (e) { setError((e as Error).message) } finally { setDashboardLoading(false) }
 }, [])
 const loadModeration = useCallback(async () => {
  setModerationLoading(true)
  try { setModeration(await api<ModerationQueue>('/desk/community/moderation')) }
  catch (e) { setError((e as Error).message) } finally { setModerationLoading(false) }
 }, [])
 const loadRecycle = useCallback(async () => {
  setRecycleLoading(true)
  try { setRecycle(await api<RecycleBin>('/desk/community/recycle-bin')) }
  catch (e) { setError((e as Error).message) } finally { setRecycleLoading(false) }
 }, [])

 useEffect(() => {
  if (tab === 'dashboard') void loadDashboard()
  if (tab === 'moderation') void loadModeration()
  if (tab === 'recycle') void loadRecycle()
 }, [tab, loadDashboard, loadModeration, loadRecycle])

 const loadDetail = useCallback(async (id: string) => {
  setDetailLoading(true)
  try {
   const topic = await api<CommunityTopic>(`/desk/community/${id}`)
   setDetail(topic)
   try {
    if (!sessionStorage.getItem(viewedKey(id))) {
     sessionStorage.setItem(viewedKey(id), '1')
     void api(`/desk/community/${id}/view`, 'POST', {}).catch(() => {})
    }
   } catch { /* view counting is best-effort */ }
   return topic
  } catch (e) {
   setError((e as Error).message)
   return null
  } finally {
   setDetailLoading(false)
  }
 }, [])

 useEffect(() => {
  setDetail(null); setReplyError(''); setReplyUncertain(false); setEscalateError(''); setDetailTab('question')
  if (!selectedId) { setEscalateUncertain(false); return }
  void loadDetail(selectedId)
  try {
   const raw = sessionStorage.getItem(escalateLockKey(user.id, selectedId))
   setEscalateUncertain(!!raw)
  } catch { setEscalateUncertain(false) }
 }, [selectedId, loadDetail, user.id])

 const visibleTopics = topics // server already filters, sorts (sticky first) and caps the page
 const selected = detail && detail.id === selectedId ? detail : topics.find(t => t.id === selectedId) || null

 async function refreshAll() {
  await loadTopics()
  if (selectedId) await loadDetail(selectedId)
  if (tab === 'dashboard') await loadDashboard()
  if (tab === 'moderation') await loadModeration()
  if (tab === 'recycle') await loadRecycle()
 }

 async function submitTopic(e: React.FormEvent) {
  e.preventDefault()
  const problem = validateNewTopic(form)
  if (problem) { setFormError(problem); return }
  const filesProblem = validateTopicFiles(formFiles)
  if (filesProblem) { setFormError(filesProblem); return }
  if (formImage) {
   const imageProblem = validateFeaturedImage(formImage)
   if (imageProblem) { setFormError(imageProblem); return }
  }
  setFormBusy(true); setFormError(''); setNotice('')
  try {
   const created = await api<{ id: string }>(
    '/desk/community', 'POST',
    { ...buildNewTopicPayload(form), sticky: form.sticky },
   )
   const topicId = created.id
   for (const file of formFiles) {
    await api(`/desk/community/${topicId}/attachments`, 'POST', await fileToUpload(file))
   }
   if (formImage) {
    await api(`/desk/community/${topicId}/featured-image`, 'POST', await fileToUpload(formImage))
   }
   setForm(emptyNewTopic()); setFormFiles([]); setFormImage(null); setNewOpen(false)
   setNotice('Topic published to the community.')
   const items = await loadTopics()
   if (items?.some(t => t.id === topicId)) setSelectedId(topicId)
  } catch (err) {
   setFormError((err as Error).message)
  } finally {
   setFormBusy(false)
  }
 }

 async function postReply(e: React.FormEvent) {
  e.preventDefault()
  if (!selected || replyBusy || replyUncertain) return
  const text = replyDraft.trim()
  if (text.length < 2) { setReplyError('Reply must be at least 2 characters.'); return }
  const filesProblem = validateTopicFiles(replyFiles)
  if (filesProblem) { setReplyError(filesProblem); return }
  const targetId = selected.id
  setReplyBusy(true); setReplyError(''); setNotice('')
  try {
   await api(`/desk/community/${targetId}/replies`, 'POST', {
    body: text,
    attachments: await Promise.all(replyFiles.map(file => fileToUpload(file))),
   })
   setReplyDraft(''); setReplyFiles([])
   setNotice('Public community reply posted.')
   await loadDetail(targetId)
   await loadTopics()
  } catch (err) {
   if (activeTopicRef.current !== targetId) return
   if (isUncertainWriteError(err)) {
    setReplyUncertain(true)
    setReplyError((err as Error).message + ' Refresh this topic before posting again.')
   } else {
    setReplyError((err as Error).message)
   }
  } finally {
   setReplyBusy(false)
  }
 }

 async function escalateTopic() {
  if (!selected || selected.escalated_ticket_id || escalateBusy || escalateUncertain || !escalateGroupId) return
  const targetId = selected.id
  const storageKey = escalateLockKey(user.id, targetId)
  let requestId: string
  try {
   const existing = sessionStorage.getItem(storageKey)
   requestId = existing || crypto.randomUUID()
   sessionStorage.setItem(storageKey, requestId)
  } catch {
   setEscalateError('Recovery storage is unavailable in this browser. Escalation is disabled to prevent duplicates.')
   return
  }
  setEscalateBusy(true); setEscalateError(''); setNotice('')
  try {
   const res = await api<{ ticket_id: number; duplicate: boolean }>(`/desk/community/${targetId}/escalate`, 'POST', { group_id: escalateGroupId, request_id: requestId })
   sessionStorage.removeItem(storageKey)
   setEscalateUncertain(false)
   setNotice(res.duplicate ? `Topic is already linked to Ticket #${res.ticket_id}.` : `Escalated to Ticket #${res.ticket_id}.`)
   await loadDetail(targetId)
   await loadTopics()
  } catch (err) {
   const uncertainOutcome = (err instanceof ApiError && err.status === 409) || isUncertainWriteError(err)
   if (!uncertainOutcome) {
    try { sessionStorage.removeItem(storageKey) } catch {}
    setEscalateUncertain(false)
   } else {
    setEscalateUncertain(true)
   }
   setEscalateError((err as Error).message)
  } finally {
   setEscalateBusy(false)
  }
 }

 async function checkTopicStatus() {
  if (!selected || loading) return
  const targetId = selected.id
  const refreshed = await loadDetail(targetId)
  if (refreshed?.escalated_ticket_id) {
   try { sessionStorage.removeItem(escalateLockKey(user.id, targetId)) } catch {}
   setEscalateUncertain(false); setEscalateError('')
   setNotice(`Confirmed Ticket #${refreshed.escalated_ticket_id} is linked to this topic.`)
  } else {
   setEscalateError('No escalated ticket is recorded on this topic yet. Check the ticket queue before unlocking.')
  }
 }

 async function setStatus(status: TopicStatus) {
  if (!selected) return
  try {
   await api(`/desk/community/${selected.id}/status`, 'POST', { status })
   setNotice(`Topic marked ${status}.`)
   await loadDetail(selected.id)
   await loadTopics()
  } catch (err) { setError((err as Error).message) }
 }

 async function toggleSticky() {
  if (!selected) return
  try {
   const res = await api<{ sticky: boolean }>(`/desk/community/${selected.id}/sticky`, 'POST', { sticky: !selected.sticky })
   setNotice(res.sticky ? 'Topic pinned to the top of the list.' : 'Topic unpinned.')
   await loadDetail(selected.id)
   await loadTopics()
  } catch (err) { setError((err as Error).message) }
 }

 async function toggleFollow() {
  if (!selected) return
  try {
   await api(`/desk/community/${selected.id}/follow`, 'POST', {})
   await loadDetail(selected.id)
   await loadTopics()
  } catch (err) { setError((err as Error).message) }
 }

 async function shareTopic() {
  if (!selected) return
  const url = `${location.origin}${location.pathname}#operations/community`
  const shared = 'share' in navigator && typeof navigator.share === 'function'
   ? await navigator.share({ title: selected.title, text: selected.title, url }).then(() => true).catch(() => false)
   : false
  if (shared) return
  const copied = await copyText(`${selected.title} — Priyo community\n${url}`)
  setShareNote(copied ? 'Link copied. The community is sign-in-only, so the link opens the workspace, not a public page.' : 'Could not copy the link in this browser.')
 }

 async function moderate(kind: 'suppress' | 'restore' | 'delete', target: 'topic' | 'reply', id: string) {
  setModBusy(true); setError('')
  try {
   if (kind === 'delete') {
    await api(`/desk/community/${target === 'topic' ? 'topics' : 'replies'}/${id}/delete`, 'POST', {})
    setNotice('Moved to the recycle bin.')
   } else {
    await api(`/desk/community/${target === 'topic' ? 'topics' : 'replies'}/${id}/${kind}`, 'POST', {})
    setNotice(kind === 'suppress' ? 'Hidden from the customer portal.' : 'Visible in the customer portal again.')
   }
   await refreshAll()
  } catch (err) { setError((err as Error).message) } finally { setModBusy(false) }
 }

 async function submitReport(e: React.FormEvent) {
  e.preventDefault()
  if (!reportTarget || reportReason.trim().length < 5) return
  setReportBusy(true)
  try {
   await api('/desk/community/reports', 'POST', { target: reportTarget.kind, target_id: reportTarget.id, reason: reportReason.trim() })
   setNotice('Report filed for moderation.')
   setReportTarget(null); setReportReason('')
   if (tab === 'moderation') await loadModeration()
  } catch (err) { setError((err as Error).message) } finally { setReportBusy(false) }
 }

 async function resolveReport(reportId: string, target: 'topic' | 'reply') {
  const action = resolveAction[reportId]
  if (!action) { setError('Choose how to resolve this report first.'); return }
  if ((action === 'suppress_topic' && target !== 'topic') || (action === 'suppress_reply' && target !== 'reply')) {
   setError('That action does not match the reported content.'); return
  }
  setModBusy(true); setError('')
  try {
   await api(`/desk/community/reports/${reportId}/resolve`, 'POST', { action, notes: resolveNotes[reportId] || '' })
   setNotice('Report resolved.')
   await loadModeration()
  } catch (err) { setError((err as Error).message) } finally { setModBusy(false) }
 }

 async function recycleAction(kind: 'restore' | 'permanent', target: 'topic' | 'reply', id: string) {
  setModBusy(true); setError('')
  try {
   const path = kind === 'restore' ? 'restore-from-bin' : 'delete-permanently'
   await api(`/desk/community/${target === 'topic' ? 'topics' : 'replies'}/${id}/${path}`, 'POST', {})
   setNotice(kind === 'restore' ? 'Restored from the recycle bin.' : 'Deleted permanently.')
   await loadRecycle()
   await loadTopics()
  } catch (err) { setError((err as Error).message) } finally { setModBusy(false) }
 }

 async function emptyBin() {
  if (!window.confirm('Permanently delete everything in the recycle bin? This cannot be undone.')) return
  setModBusy(true); setError('')
  try {
   const res = await api<{ deleted_topics: number; deleted_replies: number }>('/desk/community/recycle-bin/empty', 'POST', {})
   setNotice(`Recycle bin emptied: ${res.deleted_topics} topics and ${res.deleted_replies} replies deleted permanently.`)
   await loadRecycle()
  } catch (err) { setError((err as Error).message) } finally { setModBusy(false) }
 }

 async function submitForum(e: React.FormEvent) {
  e.preventDefault()
  if (forumForm.name.trim().length < 3) { setForumError('Give the forum a name of at least 3 characters.'); return }
  setForumBusy(true); setForumError('')
  try {
   await api('/desk/community/forums', 'POST', { name: forumForm.name.trim(), description: forumForm.description.trim(), category: forumForm.category.trim() || 'General', position: forumForm.position })
   setForumForm({ name: '', description: '', category: 'General', position: 0 })
   setNotice('Forum created.')
   await loadForums()
  } catch (err) { setForumError((err as Error).message) } finally { setForumBusy(false) }
 }

 async function deleteForum(id: string) {
  if (!window.confirm('Delete this forum? Topics must be moved or deleted first.')) return
  try {
   await api(`/desk/community/forums/${id}`, 'DELETE')
   setNotice('Forum deleted.')
   await loadForums()
  } catch (err) { setError((err as Error).message) }
 }

 function pickFiles(current: File[], picked: File[], onError: (message: string) => void, onChange: (files: File[]) => void) {
  const combined = [...current, ...picked]
  const problem = validateTopicFiles(combined)
  if (problem) { onError(problem); return }
  onChange(combined)
  onError('')
 }

 const forumName = (id: string | null) => forums.find(f => f.id === id)?.name || (id ? 'Unknown forum' : 'No forum')

 return <section className="desk-knowledge" aria-label="Staff community">
  <header>
   <div>
    <h1>Community</h1>
    <p>Forums, customer topics, moderation and the recycle bin — the public side of support, in Priyo's own layout.</p>
   </div>
   <div className="queue-display-actions">
    <button type="button" className="desk-secondary" disabled={loading} onClick={() => void refreshAll()}><RefreshCw size={14} className={loading ? 'spin' : ''} />Refresh</button>
    <button type="button" className="desk-primary" onClick={() => { setNewOpen(v => !v); setTab('topics') }}><Plus size={14} />{newOpen ? 'Close new topic' : 'New topic'}</button>
   </div>
  </header>

  <nav className="cx-community-tabs" aria-label="Community sections">
   {([['topics', 'Topics', MessageSquare], ['forums', 'Forums', LayoutGrid], ['dashboard', 'Dashboard', BarChart3], ['moderation', 'Moderation', ShieldAlert], ['recycle', 'Recycle bin', Recycle]] as [Tab, string, typeof MessageSquare][]).map(([key, label, Icon]) => (
    <button key={key} type="button" className={tab === key ? 'selected' : ''} aria-current={tab === key ? 'page' : undefined} onClick={() => setTab(key)}><Icon size={15} />{label}{key === 'moderation' && dashboard && dashboard.totals.open_reports > 0 ? ` (${dashboard.totals.open_reports})` : ''}</button>
   ))}
  </nav>

  {notice && <p className="library-visibility" role="status">{notice}</p>}
  {shareNote && <p className="library-visibility" role="status">{shareNote}</p>}
  {error && <div className="desk-error" role="alert"><AlertTriangle size={15} /> {error} <button type="button" onClick={() => void refreshAll()}>Retry</button></div>}

  {tab === 'dashboard' && <section aria-label="Community dashboard">
   {dashboardLoading && !dashboard ? <LoadingState><h2>Loading dashboard…</h2></LoadingState> : dashboard ? <>
    <div className="cx-stat-grid">
     {([['Topics', dashboard.totals.topics], ['Open', dashboard.totals.open], ['Answered', dashboard.totals.answered], ['Replies', dashboard.totals.replies], ['Views', dashboard.totals.views], ['Likes', dashboard.totals.votes], ['Ticket requests', dashboard.totals.ticket_requested], ['Open reports', dashboard.totals.open_reports], ['Suppressed', dashboard.totals.suppressed_topics], ['Blocked members', dashboard.totals.active_blocks]] as [string, number][]).map(([label, value]) => (
      <div key={label} className="cx-stat-card"><strong>{value.toLocaleString()}</strong><span>{label}</span></div>
     ))}
    </div>
    <div className="cx-dashboard-columns">
     <section aria-label="Most viewed topics">
      <h2>Most viewed</h2>
      {dashboard.top_topics.length === 0 ? <p className="composer-channel-note">No topics yet.</p> : <ul className="cx-ranked">{dashboard.top_topics.map(t => <li key={t.id}><button type="button" onClick={() => { setSelectedId(t.id); setTab('topics') }}>{t.title}</button><small>{t.views} views · {t.replies} replies</small></li>)}</ul>}
     </section>
     <section aria-label="Most replied topics">
      <h2>Most replied</h2>
      {dashboard.most_replied.length === 0 ? <p className="composer-channel-note">No replies yet.</p> : <ul className="cx-ranked">{dashboard.most_replied.map(t => <li key={t.id}><button type="button" onClick={() => { setSelectedId(t.id); setTab('topics') }}>{t.title}</button><small>{t.replies} replies · {t.views} views</small></li>)}</ul>}
     </section>
     <section aria-label="Forums">
      <h2>Forums</h2>
      {dashboard.forums.length === 0 ? <p className="composer-channel-note">No forums yet — create one from the Forums tab.</p> : <ul className="cx-ranked">{dashboard.forums.map(f => <li key={f.id}><button type="button" onClick={() => { setForumFilter(f.id); setTab('topics') }}>{f.name}</button><small>{f.topics} topics · {f.replies} replies</small></li>)}</ul>}
      <p className="composer-channel-note">{dashboard.totals.unassigned_topics} topics sit outside any forum.</p>
     </section>
     <section aria-label="Ticket requests">
      <h2>Ticket requests</h2>
      <p className="composer-channel-note">Customers who asked for a support ticket when posting. One click on Escalate creates it — duplicates are blocked.</p>
      {dashboard.ticket_requests.length === 0 ? <p className="composer-channel-note">No open ticket requests.</p> : <ul className="cx-ranked">{dashboard.ticket_requests.map(t => <li key={t.id}><button type="button" onClick={() => { setSelectedId(t.id); setTab('topics') }}>{t.title}</button><small>by {t.author_name}</small></li>)}</ul>}
     </section>
    </div>
   </> : <p className="composer-channel-note">Dashboard unavailable.</p>}
  </section>}

  {tab === 'forums' && <section aria-label="Community forums">
   <div className="cx-forum-grid">
    {forums.length === 0 ? <EmptyState><LayoutGrid size={28} /><h2>No forums yet</h2><p>Forums group topics by area — billing, product help, announcements. Create the first one below.</p></EmptyState> : forums.map(f => (
     <article key={f.id} className="cx-forum-card">
      <h2>{f.name}</h2>
      <p>{f.description || 'No description.'}</p>
      <p className="cx-forum-meta">{f.category || 'Not set'} · {f.topics} topics · {f.replies} replies · {f.views} views</p>
      <footer>
       <button type="button" className="desk-secondary" onClick={() => { setForumFilter(f.id); setTab('topics') }}>View topics</button>
       {user.manager && <button type="button" className="desk-secondary cx-danger-action" disabled={modBusy} onClick={() => void deleteForum(f.id)}><Trash2 size={13} />Delete</button>}
      </footer>
     </article>
    ))}
   </div>
   {user.manager ? <form className="new-customer-intake" onSubmit={e => void submitForum(e)} aria-label="Create forum">
    <header><div><h3>New forum</h3><p>Only supervisors create forums.</p></div></header>
    <fieldset disabled={forumBusy}>
     <label>Forum name<input required minLength={3} maxLength={80} value={forumForm.name} onChange={e => setForumForm(old => ({ ...old, name: e.target.value }))} placeholder="e.g. Billing help" /></label>
     <label>Description<textarea rows={2} maxLength={500} value={forumForm.description} onChange={e => setForumForm(old => ({ ...old, description: e.target.value }))} /></label>
     <label>Category<input maxLength={60} value={forumForm.category} onChange={e => setForumForm(old => ({ ...old, category: e.target.value }))} /></label>
    </fieldset>
    {forumError && <p className="desk-error" role="alert">{forumError}</p>}
    <footer><span>Forums appear in the portal topic form immediately.</span><button type="submit" className="desk-primary" disabled={forumBusy}>{forumBusy ? 'Creating…' : 'Create forum'}</button></footer>
   </form> : <p className="composer-channel-note">Only supervisors create or delete forums.</p>}
  </section>}

  {tab === 'moderation' && <section className="cx-moderation" aria-label="Community moderation">
   {!user.manager ? <p className="composer-channel-note" role="status">Moderation is supervisor-only. Ask a supervisor to review reports, suppressions and blocks.</p>
    : moderationLoading && !moderation ? <LoadingState><h2>Loading moderation queue…</h2></LoadingState>
    : moderation ? <>
     <section aria-label="Open reports">
      <h2>Open reports ({moderation.open_reports.length})</h2>
      {moderation.open_reports.length === 0 ? <p className="composer-channel-note">Nothing waiting — reports from customers and staff appear here.</p> : moderation.open_reports.map(report => (
       <article key={report.id} className="new-customer-intake">
        <header><div><h3>{report.target === 'topic' ? 'Topic' : 'Reply'} report</h3><p>{report.reason}</p></div><span>Reported by {personName(report.reporter_name, report.reporter_staff ? 'a staff member' : 'a customer')} · {presentDateTime(report.created_at)}</span></header>
        <fieldset disabled={modBusy}>
         <label>Decision<select aria-label="Moderation decision" value={resolveAction[report.id] || ''} onChange={e => setResolveAction(old => ({ ...old, [report.id]: e.target.value }))}>
          <option value="">Choose…</option>
          <option value="dismiss">Dismiss — no action</option>
          {report.target === 'topic' && <option value="suppress_topic">Hide the topic from the portal</option>}
          {report.target === 'reply' && <option value="suppress_reply">Hide the reply from the portal</option>}
          <option value="block_author">Block the author</option>
         </select></label>
         <label>Notes (optional)<input maxLength={1000} value={resolveNotes[report.id] || ''} onChange={e => setResolveNotes(old => ({ ...old, [report.id]: e.target.value }))} /></label>
        </fieldset>
        <footer><span>{report.target === 'topic' ? 'Topic' : 'Reply'}: {text(report.target_title, 'Title unavailable')}{report.target_author_name ? ` · by ${report.target_author_name}` : ''}</span><button type="button" className="desk-primary" disabled={modBusy || !resolveAction[report.id]} onClick={() => void resolveReport(report.id, report.target)}>Resolve report</button></footer>
       </article>
      ))}
     </section>
     <section aria-label="Suppressed content">
      <h2>Hidden from the portal</h2>
      {moderation.suppressed_topics.length === 0 && moderation.suppressed_replies.length === 0 ? <p className="composer-channel-note">Nothing suppressed.</p> : <>
       {moderation.suppressed_topics.map((row: Record<string, unknown>) => <p key={String(row.id)} className="cx-mod-row">Topic: {text(row.title, 'Untitled topic')}{row.author_name ? ` · by ${String(row.author_name)}` : ''} <button type="button" className="desk-secondary" disabled={modBusy} onClick={() => void moderate('restore', 'topic', String(row.id))}><RotateCcw size={13} />Restore</button></p>)}
       {moderation.suppressed_replies.map((row: Record<string, unknown>) => <p key={String(row.id)} className="cx-mod-row">Reply: {text(row.body, 'Reply text unavailable')}{row.author_name ? ` · by ${String(row.author_name)}` : ''} <button type="button" className="desk-secondary" disabled={modBusy} onClick={() => void moderate('restore', 'reply', String(row.id))}><RotateCcw size={13} />Restore</button></p>)}
      </>}
     </section>
     <section aria-label="Blocked members">
      <h2>Blocked members ({moderation.active_blocks.length})</h2>
      {moderation.active_blocks.length === 0 ? <p className="composer-channel-note">Nobody is blocked.</p> : moderation.active_blocks.map((row: Record<string, unknown>) => (
       <p key={String(row.id)} className="cx-mod-row">{personName(row.user_name, 'A member')} — {text(row.reason, 'No reason recorded')} <button type="button" className="desk-secondary" disabled={modBusy} onClick={async () => { setModBusy(true); try { await api(`/desk/community/users/${String(row.user_id)}/unblock`, 'POST', {}); setNotice('Member unblocked.'); await loadModeration() } catch (err) { setError((err as Error).message) } finally { setModBusy(false) } }}>Unblock</button></p>
      ))}
     </section>
    </> : <p className="composer-channel-note">Moderation queue unavailable.</p>}
  </section>}

  {tab === 'recycle' && <section className="cx-recycle" aria-label="Community recycle bin">
   {!user.manager ? <p className="composer-channel-note" role="status">The recycle bin is supervisor-only.</p>
    : recycleLoading && !recycle ? <LoadingState><h2>Loading recycle bin…</h2></LoadingState>
    : recycle ? <>
     <p className="composer-channel-note">Deleted topics and replies wait here until restored or deleted permanently. Permanent deletion removes a topic together with its replies and cannot be undone.</p>
     <button type="button" className="desk-secondary" disabled={modBusy || (recycle.topics.length === 0 && recycle.replies.length === 0)} onClick={() => void emptyBin()}><Trash2 size={13} />Empty recycle bin</button>
     <h2>Topics ({recycle.topics.length})</h2>
     {recycle.topics.length === 0 ? <p className="composer-channel-note">No deleted topics.</p> : recycle.topics.map(row => (
      <p key={String(row.id)} className="cx-mod-row">{text(row.title, 'Untitled topic')} · {String(row.replies)} replies · deleted {presentDateTime(row.deleted_at, 'date unavailable')}{row.deleted_by_name ? ` by ${String(row.deleted_by_name)}` : ''}
       <span><button type="button" className="desk-secondary" disabled={modBusy} onClick={() => void recycleAction('restore', 'topic', String(row.id))}><RotateCcw size={13} />Restore</button>
       <button type="button" className="desk-secondary cx-danger-action" disabled={modBusy} onClick={() => void recycleAction('permanent', 'topic', String(row.id))}>Delete permanently</button></span></p>
     ))}
     <h2>Replies ({recycle.replies.length})</h2>
     {recycle.replies.length === 0 ? <p className="composer-channel-note">No deleted replies.</p> : recycle.replies.map(row => (
      <p key={String(row.id)} className="cx-mod-row">{text(row.body, 'Reply text unavailable')} · on “{text(row.topic_title, 'Untitled topic')}” · deleted {presentDateTime(row.deleted_at, 'date unavailable')}{row.deleted_by_name ? ` by ${String(row.deleted_by_name)}` : ''}
       <span><button type="button" className="desk-secondary" disabled={modBusy} onClick={() => void recycleAction('restore', 'reply', String(row.id))}><RotateCcw size={13} />Restore</button>
       <button type="button" className="desk-secondary cx-danger-action" disabled={modBusy} onClick={() => void recycleAction('permanent', 'reply', String(row.id))}>Delete permanently</button></span></p>
     ))}
    </> : <p className="composer-channel-note">Recycle bin unavailable.</p>}
  </section>}

  {tab === 'topics' && <>
   <div className="cx-topic-controls" role="search" aria-label="Topic filters">
    <label className="desk-search"><Search size={16} /><input ref={searchInputRef} aria-label="Search community topics" placeholder="Search topics, tags…" value={search} onChange={e => setSearch(e.target.value)} /></label>
    <label>Type<select aria-label="Filter by type" value={typeFilter} onChange={e => setTypeFilter(e.target.value as TopicType | 'all')}><option value="all">Type: All</option>{TOPIC_TYPES.map(t => <option key={t.value} value={t.value}>{t.label}</option>)}</select></label>
    <label>Status<select aria-label="Filter by status" value={statusFilter} onChange={e => setStatusFilter(e.target.value as TopicStatus | 'all')}><option value="all">Status: All</option>{TOPIC_STATUSES.map(s => <option key={s.value} value={s.value}>{s.label}</option>)}</select></label>
    <label>Forum<select aria-label="Filter by forum" value={forumFilter || ''} onChange={e => setForumFilter(e.target.value || null)}><option value="">All forums</option>{forums.map(f => <option key={f.id} value={f.id}>{f.name}</option>)}</select></label>
    <label>Sort<select aria-label="Sort topics" value={sort} onChange={e => setSort(e.target.value as TopicSort)}>{TOPIC_SORTS.map(s => <option key={s.value} value={s.value}>{s.label}</option>)}</select></label>
    <details className="cx-prefs">
     <summary>Display preferences</summary>
     <label><input type="checkbox" checked={showCounts} onChange={e => setShowCounts(e.target.checked)} />Show views, comments and likes</label>
     <div className="cx-density" role="group" aria-label="List layout">
      <button type="button" className={density === 'cards' ? 'selected' : ''} aria-pressed={density === 'cards'} onClick={() => setDensity('cards')}><List size={14} />Cards</button>
      <button type="button" className={density === 'table' ? 'selected' : ''} aria-pressed={density === 'table'} onClick={() => setDensity('table')}><LayoutGrid size={14} />Table</button>
     </div>
    </details>
    {search && <button type="button" className="desk-secondary" onClick={() => { setSearch(''); setQuery('') }}>Clear</button>}
   </div>

   {newOpen && <form className="new-customer-intake" onSubmit={e => void submitTopic(e)} aria-label="New community topic">
    <header><div><h3>New topic</h3><p>Published to the customer portal immediately. Staff announcements and questions both live here.</p></div></header>
    <fieldset disabled={formBusy}>
     <div className="field-pair">
      <label>Type<select value={form.type} onChange={e => setForm(old => ({ ...old, type: e.target.value as TopicType }))}>{TOPIC_TYPES.map(t => <option key={t.value} value={t.value}>{t.label}</option>)}</select></label>
      <label>Forum<select value={form.forum_id || ''} onChange={e => setForm(old => ({ ...old, forum_id: e.target.value || null }))}><option value="">No forum (general)</option>{forums.map(f => <option key={f.id} value={f.id}>{f.name}</option>)}</select></label>
     </div>
     <label>Title<input required minLength={4} maxLength={200} value={form.title} onChange={e => setForm(old => ({ ...old, title: e.target.value }))} placeholder="What is this topic about?" /></label>
     <label>Category<select value={form.category} onChange={e => setForm(old => ({ ...old, category: e.target.value }))}>{TOPIC_CATEGORIES.map(c => <option key={c} value={c}>{c}</option>)}</select></label>
     <span className="cx-field-label">Details</span>
     <RichEditor id="cx-new-topic-body" label="Topic details" value={form.body} onChange={value => setForm(old => ({ ...old, body: value }))} placeholder="Write the question or announcement…" />
     <label>Tags (comma-separated, up to 10)<input maxLength={400} value={form.tags} onChange={e => setForm(old => ({ ...old, tags: e.target.value }))} placeholder="billing, refund" /></label>
     <details className="cx-seo">
      <summary>Search (SEO) — optional</summary>
      <label>Title tag<input maxLength={70} value={form.seoTitle} onChange={e => setForm(old => ({ ...old, seoTitle: e.target.value }))} placeholder="Shown in search results" /></label>
      <label className="portal-question-check"><input type="checkbox" checked={form.seoUseInTitle} onChange={e => setForm(old => ({ ...old, seoUseInTitle: e.target.checked }))} />Use this title in the page &lt;title&gt; tag</label>
      <label>Meta keywords<input maxLength={255} value={form.seoKeywords} onChange={e => setForm(old => ({ ...old, seoKeywords: e.target.value }))} placeholder="billing, refund, help" /></label>
      <label>Meta description<textarea rows={2} maxLength={160} value={form.seoDescription} onChange={e => setForm(old => ({ ...old, seoDescription: e.target.value }))} placeholder="One or two sentences for search results." /></label>
     </details>
     <label>Notify by email (up to 5, comma-separated)<input maxLength={500} value={form.emailTo} onChange={e => setForm(old => ({ ...old, emailTo: e.target.value }))} placeholder="colleague@priyo.com" /></label>
     <p className="composer-channel-note">Email addresses are stored with the topic. People who asked for email updates are emailed when this is published.</p>
     <div className="cx-check-row">
      <label className="portal-question-check"><input type="checkbox" checked={form.follow} onChange={e => setForm(old => ({ ...old, follow: e.target.checked }))} />Follow</label>
      <label className="portal-question-check"><input type="checkbox" checked={form.sticky} onChange={e => setForm(old => ({ ...old, sticky: e.target.checked }))} />Pin this topic (pinned first)</label>
     </div>
     <label>Attachments (up to 3 files, 20 MB each — scanned before saving)<span className="cx-file-row"><Paperclip size={14} /><input type="file" multiple aria-label="Attach files to topic" onChange={e => { pickFiles(formFiles, Array.from(e.target.files ?? []), setFormError, setFormFiles); e.target.value = '' }} /></span></label>
     {formFiles.length > 0 && <ul className="cx-file-list">{formFiles.map((file, i) => <li key={i}>{file.name} <button type="button" className="desk-icon" aria-label={'Remove ' + file.name} title={'Remove ' + file.name} onClick={() => setFormFiles(files => files.filter((_, j) => i !== j))}><X size={14} /></button></li>)}</ul>}
     <label>Featured image (JPEG, PNG or GIF, max 1 MB)<span className="cx-file-row"><ImagePlus size={14} /><input type="file" accept=".jpg,.jpeg,.png,.gif" aria-label="Featured image" onChange={e => { const file = e.target.files?.[0]; if (file) { const problem = validateFeaturedImage(file); if (problem) setFormError(problem); else { setFormImage(file); setFormError('') } } e.target.value = '' }} /></span></label>
     {formImage && <p className="composer-channel-note">Featured image: {formImage.name} <button type="button" className="desk-secondary" onClick={() => setFormImage(null)}>Remove</button></p>}
    </fieldset>
    {formError && <p className="desk-error" role="alert">{formError}</p>}
    <footer>
     <span>Publishing is immediate. Preview the formatted text before publishing.</span>
     <button type="button" className="desk-secondary" onClick={() => { setNewOpen(false); setFormError('') }}>Cancel</button>
     <button type="submit" className="desk-primary" disabled={formBusy}>{formBusy ? 'Publishing…' : 'Publish topic'}</button>
    </footer>
   </form>}

   <p className="composer-channel-note" role="status">{totalTopics} {totalTopics === 1 ? 'topic' : 'topics'}{forumFilter ? ` in ${forumName(forumFilter)}` : ''}. Sticky topics stay first.</p>

   <div className={'knowledge-columns ' + (selected ? 'article-open' : '')}>
    <section className="knowledge-list" aria-label="Community topics" aria-busy={loading}>
     {loading && visibleTopics.length === 0 ? <LoadingState><h2>Loading topics…</h2><p>Checking customer community threads.</p></LoadingState>
      : visibleTopics.length === 0 ? <EmptyState><MessageSquare size={28} />
       <h2>{search || typeFilter !== 'all' || statusFilter !== 'all' || forumFilter ? 'No matching topics' : 'No community topics yet'}</h2>
       <p>{search || typeFilter !== 'all' || statusFilter !== 'all' || forumFilter ? 'Try another keyword or clear your filters.' : 'Customer questions posted in the portal will appear here.'}</p>
       {(search || typeFilter !== 'all' || statusFilter !== 'all' || forumFilter) && <button type="button" className="desk-secondary" onClick={() => { setSearch(''); setQuery(''); setTypeFilter('all'); setStatusFilter('all'); setForumFilter(null) }}>Clear filters</button>}</EmptyState>
      : density === 'table' ? <table className="cx-topic-table">
       <thead><tr><th>Topic</th><th>Type</th><th>Status</th>{showCounts && <><th>Views</th><th>Comments</th><th>Likes</th></>}<th>Updated</th></tr></thead>
       <tbody>{visibleTopics.map(t => <tr key={t.id} className={selected?.id === t.id ? 'selected' : ''} onClick={() => setSelectedId(t.id)}>
        <td><strong>{t.sticky && <Pin size={12} />} {t.title}</strong><small>{t.category || 'Not set'} · {t.author_name}</small></td>
        <td>{words(t.type)}</td><td>{words(t.status)}</td>
        {showCounts && <><td>{t.views}</td><td>{t.comments}</td><td>{t.likes}</td></>}
        <td>{dateTime(t.updated_at)}</td>
       </tr>)}</tbody>
      </table>
      : visibleTopics.map(t => <button type="button" key={t.id} className={selected?.id === t.id ? 'selected' : ''} onClick={() => setSelectedId(t.id)}>
       <MessageSquare size={17} />
       <span>
        <small>{t.sticky && <><Pin size={11} /> Sticky · </>}{t.category || 'Not set'} · {t.type} · {t.status} · {t.author_name}{showCounts && <> · <Eye size={11} /> {t.views} · {t.comments} {t.comments === 1 ? 'comment' : 'comments'} · {t.likes} {t.likes === 1 ? 'like' : 'likes'}</>}</small>
        <strong>{t.title}</strong>
        {(t.accepted_reply_id || t.escalated_ticket_id || t.ticket_requested) && <small>{t.accepted_reply_id ? 'Accepted solution' : ''}{t.accepted_reply_id && (t.escalated_ticket_id || t.ticket_requested) ? ' · ' : ''}{t.escalated_ticket_id ? `Ticket #${t.escalated_ticket_id}` : t.ticket_requested ? 'Ticket requested' : ''}</small>}
       </span>
       <ChevronRight size={15} />
      </button>)}
    </section>

    <article className="knowledge-reader" aria-label="Community topic detail">
     {!selected ? <EmptyState><MessageSquare size={30} /><h2>Select a community topic</h2><p>Review customer replies, post a public support answer, or escalate to a ticket.</p></EmptyState>
      : detailLoading && !detail ? <LoadingState><h2>Loading topic…</h2></LoadingState>
      : <>
       <button type="button" className="knowledge-back" onClick={() => { setSelectedId(null); requestAnimationFrame(() => searchInputRef.current?.focus()) }}><ArrowLeft size={14} />Back to topics</button>
       <div className="knowledge-meta">{selected.category || 'Not set'} · {selected.type} · {selected.status} · {selected.author_name} · {forumName(selected.forum_id)} · <ThumbsUp size={12} /> {selected.votes} · {dateTime(selected.created_at)}</div>
       {selected.sticky && <p className="library-visibility"><Pin size={13} /> Sticky — pinned to the top of the topic list.</p>}
       {selected.moderation === 'suppressed' && <p className="desk-error" role="alert">Suppressed — hidden from the customer portal.</p>}
       {selected.featured_image?.data && <img className="cx-featured-image" alt="" src={`data:${selected.featured_image['mime-type']};base64,${selected.featured_image.data}`} />}
       <h2>{selected.title}</h2>
       {selected.tags.length > 0 && <p className="cx-tags">{selected.tags.map(tag => <span key={tag}>{tag}</span>)}</p>}

       <div className="cx-detail-actions" role="group" aria-label="Topic actions">
        <label>Status<select aria-label="Topic status" value={selected.status} onChange={e => void setStatus(e.target.value as TopicStatus)}>{TOPIC_STATUSES.map(s => <option key={s.value} value={s.value}>{s.label}</option>)}</select></label>
        <button type="button" className="desk-secondary" onClick={() => void toggleSticky()}><Pin size={13} />{selected.sticky ? 'Unpin' : 'Pin'}</button>
        <button type="button" className="desk-secondary" onClick={() => void toggleFollow()}>{selected.following ? 'Following ✓' : 'Follow'} ({selected.followers})</button>
        <button type="button" className="desk-secondary" onClick={() => void shareTopic()}><Share2 size={13} />Share</button>
        {user.manager && <>
         <button type="button" className="desk-secondary" disabled={modBusy} onClick={() => void moderate(selected.moderation === 'suppressed' ? 'restore' : 'suppress', 'topic', selected.id)}><Flag size={13} />{selected.moderation === 'suppressed' ? 'Restore' : 'Suppress'}</button>
         <button type="button" className="desk-secondary cx-danger-action" disabled={modBusy} onClick={() => void moderate('delete', 'topic', selected.id)}><Trash2 size={13} />Delete</button>
        </>}
        <button type="button" className="desk-secondary" onClick={() => { setReportTarget({ kind: 'topic', id: selected.id }); setReportReason('') }}><Flag size={13} />Report</button>
       </div>

       {reportTarget?.kind === 'topic' && reportTarget.id === selected.id && <form className="new-customer-intake" onSubmit={e => void submitReport(e)} aria-label="Report topic">
        <label>Why are you reporting this topic?<textarea required minLength={5} maxLength={1000} rows={2} value={reportReason} onChange={e => setReportReason(e.target.value)} placeholder="Describe the problem…" /></label>
        <footer><button type="button" className="desk-secondary" onClick={() => setReportTarget(null)}>Cancel</button><button type="submit" className="desk-primary" disabled={reportBusy || reportReason.trim().length < 5}>{reportBusy ? 'Filing…' : 'File report'}</button></footer>
       </form>}

       <div className="cx-detail-tabs" role="tablist" aria-label="Topic detail">
        {([['question', 'Question'], ['replies', `Replies (${selected.replies.length})`], ['insights', 'Insights']] as [DetailTab, string][]).map(([key, label]) => (
         <button key={key} type="button" role="tab" aria-selected={detailTab === key} className={detailTab === key ? 'selected' : ''} onClick={() => setDetailTab(key)}>{label}</button>
        ))}
       </div>

       {detailTab === 'question' && <>
        <div className="cx-richtext-preview" dangerouslySetInnerHTML={{ __html: renderTopicBody(selected.body, sanitizeRichHtml) }} />
        {selected.attachments.length > 0 && <section aria-label="Topic attachments">
         <h3>Attachments ({selected.attachments.length})</h3>
         <ul className="cx-file-list">{selected.attachments.map(a => <li key={a.filename}><a href={`/priyo/cx/desk/community/${selected.id}/attachments/${encodeURIComponent(a.filename)}`}><Paperclip size={13} />{a.filename}</a> <small>({fileSize(a.size)}, scanned)</small></li>)}</ul>
        </section>}
        {selected.email_to.length > 0 && <p className="composer-channel-note">Emailed to: {selected.email_to.join(', ')}</p>}
        {selected.seo.title_tag && <p className="composer-channel-note">SEO title: {selected.seo.title_tag}{selected.seo.use_in_title ? ' (used in the page title)' : ''}</p>}
       </>}

       {detailTab === 'replies' && <>
        <section className="new-customer-intake" aria-label="Topic replies">
         <header><div><h3>Replies ({selected.replies.length})</h3><p>Accepted solutions are marked by the topic author.</p></div></header>
         {selected.replies.length === 0 ? <p className="composer-channel-note">No replies yet. Post the first support answer below.</p> : selected.replies.map(r => <div key={r.id} className="new-ticket-customer">
          <strong>{r.author_name}{r.staff ? ' (Support)' : ''}</strong>{selected.accepted_reply_id === r.id && <span> · <Check size={12} /> Accepted solution</span>}{r.moderation === 'suppressed' && <span> · Suppressed</span>} · <small>{dateTime(r.created_at)}</small>
          <div className="cx-richtext-preview" dangerouslySetInnerHTML={{ __html: renderTopicBody(r.body, sanitizeRichHtml) }} />
          {r.attachments.length > 0 && <ul className="cx-file-list">{r.attachments.map(a => <li key={a.filename}><Paperclip size={13} />{a.filename} <small>({fileSize(a.size)}, scanned)</small></li>)}</ul>}
          <p>
           <button type="button" className="desk-secondary" onClick={() => { setReportTarget({ kind: 'reply', id: r.id }); setReportReason('') }}><Flag size={12} />Report</button>
           {user.manager && <>
            <button type="button" className="desk-secondary" disabled={modBusy} onClick={() => void moderate(r.moderation === 'suppressed' ? 'restore' : 'suppress', 'reply', r.id)}>{r.moderation === 'suppressed' ? 'Restore' : 'Suppress'}</button>
            <button type="button" className="desk-secondary cx-danger-action" disabled={modBusy} onClick={() => void moderate('delete', 'reply', r.id)}><Trash2 size={12} />Delete</button>
           </>}
          </p>
          {reportTarget?.kind === 'reply' && reportTarget.id === r.id && <form onSubmit={e => void submitReport(e)} aria-label="Report reply">
           <label>Why are you reporting this reply?<textarea required minLength={5} maxLength={1000} rows={2} value={reportReason} onChange={e => setReportReason(e.target.value)} /></label>
           <footer><button type="button" className="desk-secondary" onClick={() => setReportTarget(null)}>Cancel</button><button type="submit" className="desk-primary" disabled={reportBusy || reportReason.trim().length < 5}>File report</button></footer>
          </form>}
         </div>)}
        </section>

        <form className="new-customer-intake" onSubmit={e => void postReply(e)} aria-label="Post public community reply">
         <header><div><h3>Post support reply</h3><p>Responds directly on this community thread.</p></div></header>
         <p className="library-visibility">Public community reply — visible to all customers in the support portal.</p>
         <fieldset disabled={replyBusy || replyUncertain}>
          <RichEditor id="cx-staff-reply" label="Public reply" value={replyDraft} onChange={setReplyDraft} placeholder="Share a clear answer for the community…" />
          <label>Attachments (up to 3 files, 20 MB each — scanned before saving)<span className="cx-file-row"><Paperclip size={14} /><input type="file" multiple aria-label="Attach files to reply" onChange={e => { pickFiles(replyFiles, Array.from(e.target.files ?? []), setReplyError, setReplyFiles); e.target.value = '' }} /></span></label>
          {replyFiles.length > 0 && <ul className="cx-file-list">{replyFiles.map((file, i) => <li key={i}>{file.name} <button type="button" className="desk-icon" aria-label={'Remove ' + file.name} title={'Remove ' + file.name} onClick={() => setReplyFiles(files => files.filter((_, j) => i !== j))}><X size={14} /></button></li>)}</ul>}
         </fieldset>
         {replyError && <p className="desk-error" role="alert">{replyError}</p>}
         {replyUncertain && <div className="new-ticket-recovery" role="alert">
          <p>This reply did not receive a confirmed response. It will not be retried automatically.</p>
          <button type="button" className="desk-secondary" disabled={loading} onClick={async () => { await loadDetail(selected.id); setReplyUncertain(false); setReplyError('') }}>Refresh topic</button>
          <button type="button" className="new-ticket-restart" onClick={() => { setReplyUncertain(false); setReplyError('') }}>Unlock reply</button>
         </div>}
         <footer>
          <span>Posted as {user.name} (Support)</span>
          <button type="submit" className="desk-primary" disabled={replyBusy || replyUncertain || !replyDraft.trim()}><Send size={13} />{replyBusy ? 'Posting…' : 'Post public reply'}</button>
         </footer>
        </form>
       </>}

       {detailTab === 'insights' && <section className="cx-insights" aria-label="Topic insights">
        <div className="cx-stat-grid">
         {([['Views', selected.views], ['Replies', selected.replies.length], ['Likes', selected.votes], ['Followers', selected.followers]] as [string, number][]).map(([label, value]) => (
          <div key={label} className="cx-stat-card"><strong>{value.toLocaleString()}</strong><span>{label}</span></div>
         ))}
        </div>
        <dl>
         <div><dt>Status</dt><dd>{selected.status}{selected.accepted_reply_id ? ' — solution accepted' : ''}</dd></div>
         <div><dt>First support reply</dt><dd>{selected.insights?.first_staff_reply_at ? dateTime(selected.insights.first_staff_reply_at) : 'No support reply yet'}</dd></div>
         <div><dt>Contributors</dt><dd>{selected.insights?.contributors.length ? selected.insights.contributors.join(', ') : 'None yet'}</dd></div>
         <div><dt>Tags</dt><dd>{selected.tags.length ? selected.tags.join(', ') : 'None'}</dd></div>
         <div><dt>Linked ticket</dt><dd>{selected.escalated_ticket_id ? <a className="cx-link-chip" href={'#tickets?ticket=' + selected.escalated_ticket_id}>Ticket #<TicketNo id={selected.escalated_ticket_id}/></a> : selected.ticket_requested ? 'Ticket requested — escalate below' : 'None'}</dd></div>
        </dl>
       </section>}

       <section className="new-customer-intake" aria-label="Escalate community topic to ticket">
        <header><div><h3>Escalate to support ticket</h3><p>Creates a private internal-first ticket linked to {selected.author_name}.</p></div></header>
        {selected.ticket_requested && !selected.escalated_ticket_id && <p className="library-visibility" role="status">The customer asked for a support ticket when posting this topic.</p>}
        {selected.escalated_ticket_id ? <>
         <p className="library-visibility" role="status">Escalated to Ticket #{selected.escalated_ticket_id}.</p>
         <footer>
          <span>One ticket is allowed per community topic.</span>
          <a className="desk-primary" href={'#tickets?ticket=' + selected.escalated_ticket_id}>Open Ticket #<TicketNo id={selected.escalated_ticket_id}/> <ArrowUpRight size={14} /></a>
         </footer>
        </> : writableGroups.length === 0 ? <p className="composer-channel-note" role="status">Read-only department access: escalating a topic requires a writable support department.</p> : <>
         <fieldset disabled={escalateBusy || escalateUncertain}>
          <label>Target support department<select aria-label="Target support department" value={escalateGroupId} onChange={e => setEscalateGroupId(Number(e.target.value))}>{writableGroups.map(g => <option key={g.id} value={g.id}>{g.name}</option>)}</select></label>
         </fieldset>
         {escalateError && <p className="desk-error" role="alert">{escalateError}</p>}
         {escalateUncertain && <div className="new-ticket-recovery" role="alert">
          <p>Escalation has no confirmed result. It will not be retried automatically.</p>
          <button type="button" className="desk-secondary" disabled={loading} onClick={() => void checkTopicStatus()}>Check topic status</button>
          <button type="button" className="new-ticket-restart" onClick={() => { try { sessionStorage.removeItem(escalateLockKey(user.id, selected.id)) } catch {} setEscalateUncertain(false); setEscalateError('') }}>I checked the ticket queue — unlock</button>
         </div>}
         <footer>
          <span>Uses an atomic topic lock to prevent duplicate tickets.</span>
          <button type="button" className="desk-primary" disabled={escalateBusy || escalateUncertain || !escalateGroupId} onClick={() => void escalateTopic()}>{escalateBusy ? 'Escalating…' : 'Escalate to ticket'}</button>
         </footer>
        </>}
       </section>
      </>}
   </article>
  </div>
 </>}
</section>
}
