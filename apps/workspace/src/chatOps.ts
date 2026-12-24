import {zonedDateKey} from './datetime'
// Increment 29 — pure chat-operations helpers.
// Mirrors the backend helpers in services/bridge/priyo_bridge/chat_ops.py;
// keep the two in step. No DOM, no network — unit-tested directly.

export type AudienceRule = {field: string; operator: string; value: string} | null | undefined
export type AudienceContext = {page_title?: string; referrer?: string; page_url?: string; country?: string}
export type AgentLoad = {agent_id: number; active_chats: number; available_since?: string}
export type CannedReply = {id: string; title: string; body: string; tags?: string[]; enabled?: boolean; visibility?: string}
export type ChatMessage = {sender: string; body: string; created_at?: string}

const AUDIENCE_FIELDS = ['page_title', 'referrer', 'page_url', 'country']
const AUDIENCE_OPERATORS = ['is', 'is_not', 'contains', 'starts_with']

export function matchAudience(audience: AudienceRule, context: AudienceContext): boolean {
  if (!audience) return true
  const {field, operator, value} = audience
  if (!AUDIENCE_FIELDS.includes(field) || !AUDIENCE_OPERATORS.includes(operator)) return false
  const actual = String((context as Record<string, unknown>)[field] ?? '')
  if (operator === 'is') return actual === value
  if (operator === 'is_not') return actual !== value
  if (operator === 'contains') return actual.includes(value)
  return actual.startsWith(value)
}

export function orderAgents(agents: AgentLoad[], routingType: string, lastRoutedId?: number | null): AgentLoad[] {
  if (routingType === 'least_loaded') {
    return [...agents].sort((a, b) => (a.active_chats - b.active_chats) || (a.agent_id - b.agent_id))
  }
  if (routingType === 'one_by_one' && lastRoutedId != null) {
    const ids = agents.map(a => a.agent_id)
    const index = ids.indexOf(lastRoutedId)
    if (index >= 0) return [...agents.slice(index + 1), ...agents.slice(0, index + 1)]
    return [...agents]
  }
  return [...agents]
}

export function triggerFires(trigger: {enabled?: boolean; audience?: AudienceRule; delay_seconds?: number}, context: AudienceContext, secondsOnPage: number): boolean {
  if (trigger.enabled === false) return false
  if (!matchAudience(trigger.audience, context)) return false
  return secondsOnPage >= (trigger.delay_seconds ?? 0)
}

export function pickCanned(replies: CannedReply[], query: string): CannedReply[] {
  const needle = query.trim().toLowerCase()
  const enabled = replies.filter(r => r.enabled !== false)
  if (!needle) return enabled
  return enabled.filter(r => r.title.toLowerCase().includes(needle) || (r.tags ?? []).some(t => t.toLowerCase().includes(needle)))
}

/** The text after the last "/" in a composer draft, or null when the
 *  draft is not asking for a canned reply. */
export function slashQuery(draft: string): string | null {
  const match = /(?:^|\s)\/([^\s]*)$/.exec(draft)
  return match ? match[1] : null
}

/** Replace the trailing "/query" with the chosen reply body. */
export function insertCannedReply(draft: string, body: string): string {
  return draft.replace(/(?:^|\s)\/[^\s]*$/, match => (match.startsWith(' ') ? ' ' : '') + body)
}

export function formatTranscript(session: {id?: string; visitor_id?: string; created_at?: string; closed_at?: string; state?: string; messages?: ChatMessage[]}, visitorName?: string): string {
  const lines = [
    'Live chat transcript',
    `Visitor: ${visitorName || session.visitor_id || 'Website visitor'}`,
    `Chat id: ${session.id ?? ''}`,
    `Started: ${session.created_at ?? ''}`,
    '',
  ]
  for (const message of session.messages ?? []) {
    lines.push(`[${message.created_at ?? ''}] ${message.sender === 'visitor' ? 'Visitor' : 'Agent'}: ${message.body}`)
  }
  if (session.state === 'closed') {
    lines.push('')
    lines.push(`Chat closed: ${session.closed_at ?? ''}`)
  }
  return lines.join('\n')
}

export function presenceLabel(status: string): string {
  return {available: 'Available for chat', busy: 'Busy', break: 'On a break', offline: 'Offline'}[status] ?? 'Offline'
}

export function isAvailable(status: string): boolean {
  return status === 'available'
}

/** Daily view buckets for a date range (inclusive), from view events. */
export function bucketViews(events: {created_at: string; audience?: string}[], fromIso: string, toIso: string): {date: string; all: number; registered: number; anonymous: number}[] {
  const start = new Date(fromIso)
  const end = new Date(toIso)
  const days: {date: string; all: number; registered: number; anonymous: number}[] = []
  const cursor = new Date(Date.UTC(start.getUTCFullYear(), start.getUTCMonth(), start.getUTCDate()))
  const last = new Date(Date.UTC(end.getUTCFullYear(), end.getUTCMonth(), end.getUTCDate()))
  while (cursor <= last) {
    days.push({date: cursor.toISOString().slice(0, 10), all: 0, registered: 0, anonymous: 0})
    cursor.setUTCDate(cursor.getUTCDate() + 1)
  }
  const byDate = new Map(days.map(d => [d.date, d]))
  for (const event of events) {
    const bucket = byDate.get(zonedDateKey(event.created_at))
    if (!bucket) continue
    bucket.all += 1
    if (event.audience === 'anonymous') bucket.anonymous += 1
    else bucket.registered += 1
  }
  return days
}

/** A whole percent, or null when there is nothing to divide by —
 *  never NaN, never undefined. */
export function pct(part: number, whole: number): number | null {
  if (!whole) return null
  return Math.round((100 * part) / whole)
}

/** Gallery tab for a file name / mime pair. */
export function galleryTabFor(mime: string): 'image' | 'pdf' | 'audio' | 'video' | null {
  if (mime.startsWith('image/')) return 'image'
  if (mime === 'application/pdf') return 'pdf'
  if (mime.startsWith('audio/')) return 'audio'
  if (mime.startsWith('video/')) return 'video'
  return null
}

export function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`
}
