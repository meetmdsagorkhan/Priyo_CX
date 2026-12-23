/* Tickets core — pure helpers and shared types (unit-tested).
   Everything here is computable without a DOM or a network call:
   due-date buckets, tag normalisation, queue sorting/grouping, and the
   ticket field-overlay shape the bridge returns. No Zoho wording is
   copied: labels are Priyo's own. */

export type Classification = 'question' | 'problem' | 'feature' | 'others'
export type TicketLanguage = 'en' | 'bn'
export type TicketChannelKey =
  | 'email' | 'whatsapp' | 'facebook' | 'messenger' | 'telegram'
  | 'sms' | 'phone' | 'web' | 'chat' | 'x' | 'api'

export type TicketFields = {
  due_date: string | null
  classification: Classification | null
  product: string | null
  language: TicketLanguage | null
  tags: string[]
  channel: TicketChannelKey | null
}

export const emptyTicketFields = (): TicketFields => ({
  due_date: null,
  classification: null,
  product: null,
  language: null,
  tags: [],
  channel: null,
})

/* Native state/priority names arrive raw from Zammad ("open",
 * "2 normal"). Display labels are Priyo's own: capitalised, and the
 * priority's leading rank number is not shown — "Normal", not
 * "2 normal". */
export function stateLabel(name: string): string {
  return name ? name[0].toUpperCase() + name.slice(1) : name
}
export function priorityLabel(name: string): string {
  return stateLabel(name.replace(/^\d+\s*/, ''))
}

export const CLASSIFICATIONS: { key: Classification; label: string }[] = [
  { key: 'question', label: 'Question' },
  { key: 'problem', label: 'Problem' },
  { key: 'feature', label: 'Feature request' },
  { key: 'others', label: 'Other' },
]

export const LANGUAGES: { key: TicketLanguage; label: string }[] = [
  { key: 'en', label: 'English' },
  { key: 'bn', label: 'Bengali' },
]

export const TICKET_CHANNELS: { key: TicketChannelKey; label: string }[] = [
  { key: 'web', label: 'Web' },
  { key: 'email', label: 'Email' },
  { key: 'phone', label: 'Phone' },
  { key: 'chat', label: 'Live chat' },
  { key: 'whatsapp', label: 'WhatsApp' },
  { key: 'messenger', label: 'Messenger' },
  { key: 'facebook', label: 'Facebook' },
  { key: 'telegram', label: 'Telegram' },
  { key: 'sms', label: 'SMS' },
  { key: 'x', label: 'X' },
  { key: 'api', label: 'API channel' },
]

export const MAX_TAGS = 20
export const MAX_TAG_LENGTH = 40

/** One tag, normalised the same way the bridge normalises it:
    trimmed, lower-cased, single spaces. Returns null when the tag
    cannot be stored. */
export function normalizeTag(value: unknown): string | null {
  if (typeof value !== 'string') return null
  const tag = value.trim().toLowerCase().split(/\s+/).join(' ')
  if (!tag || tag.length > MAX_TAG_LENGTH || /[,\x00-\x1f\x7f]/.test(tag)) return null
  return tag
}

/** A whole tag list: normalised, de-duplicated, capped at 20.
    Returns null when any entry is invalid or the list is too long. */
export function normalizeTags(values: unknown): string[] | null {
  if (!Array.isArray(values) || values.length > MAX_TAGS) return null
  const seen: string[] = []
  for (const value of values) {
    const tag = normalizeTag(value)
    if (tag === null) return null
    if (!seen.includes(tag)) seen.push(tag)
  }
  return seen
}

export type DueBucket =
  | 'overdue' | 'due_within_1h' | 'due_within_6h' | 'due_later' | 'no_due_date'

export const DUE_BUCKET_LABELS: Record<DueBucket, string> = {
  overdue: 'Overdue',
  due_within_1h: 'Due in 1 hour',
  due_within_6h: 'Due in 1–6 hours',
  due_later: 'Due later',
  no_due_date: 'No due date',
}

export const DUE_BUCKETS: DueBucket[] = [
  'overdue', 'due_within_1h', 'due_within_6h', 'due_later', 'no_due_date',
]

/** Which due-date bucket a ticket falls in, from its overlay due
    date (ISO string or null) and a "now" that tests can fix. */
export function dueBucket(dueDate: string | null | undefined, now = new Date()): DueBucket {
  if (!dueDate) return 'no_due_date'
  const due = new Date(dueDate)
  if (Number.isNaN(due.getTime())) return 'no_due_date'
  const seconds = (due.getTime() - now.getTime()) / 1000
  if (seconds < 0) return 'overdue'
  if (seconds <= 3600) return 'due_within_1h'
  if (seconds <= 6 * 3600) return 'due_within_6h'
  return 'due_later'
}

/** Short countdown label for a due date, e.g. "2h 15m left", "overdue 3h", "tomorrow". */
export function countdownLabel(dueDate: string | null | undefined, now = new Date()): string {
  if (!dueDate) return 'No due date'
  const due = new Date(dueDate)
  if (Number.isNaN(due.getTime())) return 'No due date'
  const diffMs = due.getTime() - now.getTime()
  const absMinutes = Math.floor(Math.abs(diffMs) / 60000)
  const hours = Math.floor(absMinutes / 60)
  const minutes = absMinutes % 60
  const span = hours > 0 ? `${hours}h${minutes > 0 ? ` ${minutes}m` : ''}` : `${minutes}m`
  return diffMs < 0 ? `Overdue ${span}` : `${span} left`
}

export type SortKey = 'updated' | 'created' | 'due_date' | 'waiting'
export type SortDir = 'asc' | 'desc'

/** Page-local sort for tickets that already carry their overlay
    fields. `updated` / `created` are normally server-side; this is
    only used for `due_date` (undated tickets always sort last), for
    `waiting` (closed tickets always sort last, waiting time is measured
    from creation — see chartMath.oldestWaitingMs) and for re-sorting a
    loaded page. */
export function sortTickets<T extends {
  updated_at: string; created_at: string; state_type?: string; fields?: TicketFields | null
}>(tickets: T[], sort: SortKey, dir: SortDir): T[] {
  const factor = dir === 'asc' ? 1 : -1
  const copy = [...tickets]
  if (sort === 'due_date') {
    return copy.sort((a, b) => {
      const da = a.fields?.due_date ?? null
      const db = b.fields?.due_date ?? null
      if (da === null && db === null) return 0
      if (da === null) return 1
      if (db === null) return -1
      return (new Date(da).getTime() - new Date(db).getTime()) * factor
    })
  }
  if (sort === 'waiting') {
    const waiting = (t: T) => (t.state_type ?? '').toLowerCase() !== 'closed'
    return copy.sort((a, b) => {
      const wa = waiting(a)
      const wb = waiting(b)
      if (wa !== wb) return wa ? -1 : 1
      return (new Date(a.created_at).getTime() - new Date(b.created_at).getTime()) * factor
    })
  }
  const key = sort === 'created' ? 'created_at' : 'updated_at'
  return copy.sort((a, b) => (new Date(a[key]).getTime() - new Date(b[key]).getTime()) * factor)
}

export type WorkMode = 'status' | 'handshake' | 'countdown' | 'priority'

export const WORK_MODES: { key: WorkMode; label: string; hint: string }[] = [
  { key: 'status', label: 'By status', hint: 'Group the queue by ticket status.' },
  { key: 'handshake', label: 'Awaiting pick-up', hint: 'New and unassigned tickets first — work waiting for an agent to pick it up.' },
  { key: 'countdown', label: 'By due date', hint: 'Group the queue by when tickets are due.' },
  { key: 'priority', label: 'By priority', hint: 'Highest priority first.' },
]

/** Group a loaded page of tickets for one work mode. Returns
    [group label, tickets] pairs in display order. `handshake` is
    Priyo's reading of Zoho's Handshake mode — tickets waiting for an
    agent to pick them up — because the audit did not verify Zoho's
    exact Handshake semantics. */
export function groupTicketsByWorkMode<T extends {
  state?: string; owner_id: number; priority_id: number; fields?: TicketFields | null
}>(tickets: T[], mode: WorkMode, now = new Date()): [string, T[]][] {
  if (mode === 'countdown') {
    const groups = new Map<DueBucket, T[]>()
    for (const ticket of tickets) {
      const bucket = dueBucket(ticket.fields?.due_date, now)
      groups.set(bucket, [...(groups.get(bucket) ?? []), ticket])
    }
    return DUE_BUCKETS.filter((b) => groups.has(b))
      .map((b) => [DUE_BUCKET_LABELS[b], groups.get(b)!])
  }
  if (mode === 'priority') {
    const order = [3, 2, 1]
    const labels: Record<number, string> = { 3: 'High priority', 2: 'Normal priority', 1: 'Low priority' }
    return order
      .map((p) => [labels[p] ?? `Priority ${p}`, tickets.filter((t) => t.priority_id === p)] as [string, T[]])
      .filter(([, list]) => list.length > 0)
  }
  if (mode === 'handshake') {
    const waiting = tickets.filter((t) => t.owner_id === 1 || (t.state ?? '').toLowerCase() === 'new')
    const rest = tickets.filter((t) => !(t.owner_id === 1 || (t.state ?? '').toLowerCase() === 'new'))
    const out: [string, T[]][] = []
    if (waiting.length) out.push(['Waiting for pick-up', waiting])
    if (rest.length) out.push(['Already with an agent', rest])
    return out
  }
  const groups = new Map<string, T[]>()
  for (const ticket of tickets) {
    const label = (ticket.state ?? 'open').replaceAll('_', ' ')
      .replace(/^./, (c) => c.toUpperCase())
    groups.set(label, [...(groups.get(label) ?? []), ticket])
  }
  return [...groups.entries()]
}

/** Cost of one time entry in BDT, mirroring the bridge's entry_cost:
    hourly at minutes/60 x rate, fixed counts its rate once. */
export function timeEntryCost(entry: {
  minutes: number; cost_per_hour?: number; charge_type?: string
}): number {
  const rate = entry.cost_per_hour ?? 0
  if (entry.charge_type === 'hourly') return Math.round((entry.minutes / 60) * rate * 100) / 100
  if (entry.charge_type === 'fixed') return Math.round(rate * 100) / 100
  return 0
}

/** "1h 15m" from minutes. */
export function formatMinutes(minutes: number): string {
  const hours = Math.floor(minutes / 60)
  const rest = minutes % 60
  if (hours === 0) return `${rest}m`
  return rest === 0 ? `${hours}h` : `${hours}h ${rest}m`
}

/** Strip rich-text HTML back to plain text for the plain-text
    fallback. Runs in the browser with a template element; never
    inserts the HTML into the document. */
export function htmlToPlainText(html: string): string {
  const template = document.createElement('template')
  template.innerHTML = html
  return (template.content.textContent ?? '').replace(/\n{3,}/g, '\n\n').trim()
}

export type DueBand = 'overdue' | 'due_today' | 'due_in_2_days' | 'due_this_week' | 'due_this_month'

export const DUE_BANDS: { key: DueBand; label: string }[] = [
  { key: 'overdue', label: 'Overdue' },
  { key: 'due_today', label: 'Due today' },
  { key: 'due_in_2_days', label: 'Due in 2 days' },
  { key: 'due_this_week', label: 'Due this week' },
  { key: 'due_this_month', label: 'Due this month' },
]

/** Page-local due-band filter for saved views: due dates live in
    the overlay, not native search, so a band is applied to a loaded
    page and labelled as such. "This week" means within 7 days,
    "this month" means within 30 days. "Today" is the calendar day in
    the agent's Zammad profile timezone (`timeZone`, an IANA name from
    /me), not the browser's: an agent whose laptop clock is set
    elsewhere still sees Priyo's day. Without a valid zone it falls
    back to the browser's local day. */
export function dueBandMatch(dueDate: string | null | undefined, band: DueBand, now = new Date(), timeZone?: string): boolean {
  if (!dueDate) return false
  const due = new Date(dueDate)
  if (Number.isNaN(due.getTime())) return false
  const diffMs = due.getTime() - now.getTime()
  if (band === 'overdue') return diffMs < 0
  if (diffMs < 0) return false
  if (band === 'due_today') return calendarDay(due, timeZone) === calendarDay(now, timeZone)
  if (band === 'due_in_2_days') return diffMs <= 2 * 24 * 3600 * 1000
  if (band === 'due_this_week') return diffMs <= 7 * 24 * 3600 * 1000
  return diffMs <= 30 * 24 * 3600 * 1000
}

/** YYYY-MM-DD of a moment in an IANA timezone; browser-local day when
    the zone is missing or not recognised by Intl. */
export function calendarDay(moment: Date, timeZone?: string): string {
  if (timeZone) {
    try {
      // en-CA formats dates as YYYY-MM-DD.
      return new Intl.DateTimeFormat('en-CA', { timeZone, year: 'numeric', month: '2-digit', day: '2-digit' }).format(moment)
    } catch {
      // RangeError: unknown zone — fall through to the browser's day.
    }
  }
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${moment.getFullYear()}-${pad(moment.getMonth() + 1)}-${pad(moment.getDate())}`
}
