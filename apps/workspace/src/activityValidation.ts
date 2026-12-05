// Activities — pure validation / formatting helpers (Zoho rebuild, inc 20).
// Unit-tested by apps/workspace/tests/inc20-activities.test.mjs.
// No DOM, no fetch: the bridge is the authority for the same rules.

export type TaskStatus = 'not_started' | 'in_progress' | 'waiting' | 'completed' | 'cancelled'
export type TaskPriority = 'low' | 'medium' | 'high'
export type CallDirection = 'inbound' | 'outbound'
export type CallOutcome = 'connected' | 'no_answer' | 'voicemail' | 'callback_requested' | 'wrong_number'

export const TASK_STATUSES: { value: TaskStatus; label: string }[] = [
  { value: 'not_started', label: 'Not started' },
  { value: 'in_progress', label: 'In progress' },
  { value: 'waiting', label: 'Waiting' },
  { value: 'completed', label: 'Completed' },
  { value: 'cancelled', label: 'Cancelled' },
]
export const TASK_PRIORITIES: { value: TaskPriority; label: string }[] = [
  { value: 'low', label: 'Low' },
  { value: 'medium', label: 'Medium' },
  { value: 'high', label: 'High' },
]
export const CALL_OUTCOMES: { value: CallOutcome; label: string }[] = [
  { value: 'connected', label: 'Connected' },
  { value: 'no_answer', label: 'No answer' },
  { value: 'voicemail', label: 'Voicemail' },
  { value: 'callback_requested', label: 'Asked for a callback' },
  { value: 'wrong_number', label: 'Wrong number' },
]

/** HH:MM:SS from a second count (the task timer). Hours grow past 24. */
export function formatTimer(totalSeconds: number): string {
  const total = Math.max(0, Math.floor(totalSeconds))
  const hours = Math.floor(total / 3600)
  const minutes = Math.floor((total % 3600) / 60)
  const seconds = total % 60
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${pad(hours)}:${pad(minutes)}:${pad(seconds)}`
}

/** Short duration line for a logged call, e.g. "4m 30s" / "45s" / "—". */
export function formatDuration(totalSeconds: number): string {
  if (!totalSeconds) return '—'
  const minutes = Math.floor(totalSeconds / 60)
  const seconds = totalSeconds % 60
  return minutes > 0 ? `${minutes}m ${seconds}s` : `${seconds}s`
}

/** Convert a datetime-local input value to an ISO instant (UTC).

 * `new Date('2026-12-10T14:30')` reads the value in the browser's
 * local timezone, so toISOString() is the same moment in UTC — the
 * form the bridge requires (timezone-aware). Returns null for blank
 * or unparseable input. */
export function toIsoWithOffset(localValue: string): string | null {
  if (!localValue.trim()) return null
  const parsed = new Date(localValue)
  return Number.isNaN(parsed.getTime()) ? null : parsed.toISOString()
}

/** Prefill a datetime-local input from a stored UTC ISO instant, shown
 * in the workspace timezone (Asia/Dhaka), as YYYY-MM-DDTHH:mm. */
export function toLocalInput(iso: string | null | undefined, timeZone = 'Asia/Dhaka'): string {
  if (!iso) return ''
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return ''
  const parts = new Intl.DateTimeFormat('en-CA', {
    timeZone, year: 'numeric', month: '2-digit', day: '2-digit',
    hour: '2-digit', minute: '2-digit', hourCycle: 'h23',
  }).formatToParts(date)
  const get = (type: string) => parts.find(p => p.type === type)?.value ?? ''
  return `${get('year')}-${get('month')}-${get('day')}T${get('hour')}:${get('minute')}`
}

/** Calendar-day label for an event group, e.g. "Thu 10 Dec 2026". */
export function dayLabel(day: string): string {
  const date = new Date(day + 'T00:00:00')
  if (Number.isNaN(date.getTime())) return day
  return new Intl.DateTimeFormat(undefined, { weekday: 'short', day: 'numeric', month: 'short', year: 'numeric' }).format(date)
}

/** Due badge wording for a task due_status. */
export function dueLabel(dueStatus: string, dueAt: string | null): string {
  if (dueStatus === 'overdue') return 'Overdue'
  if (dueStatus === 'due_today') return 'Due today'
  if (dueStatus === 'upcoming' && dueAt) {
    const date = new Date(dueAt)
    if (!Number.isNaN(date.getTime())) {
      return 'Due ' + new Intl.DateTimeFormat(undefined, { month: 'short', day: 'numeric' }).format(date)
    }
  }
  return 'No due date'
}

export function dueTone(dueStatus: string): 'error' | 'warning' | 'info' | 'muted' {
  if (dueStatus === 'overdue') return 'error'
  if (dueStatus === 'due_today') return 'warning'
  if (dueStatus === 'upcoming') return 'info'
  return 'muted'
}

export type TaskInput = {
  subject: string
  description: string
  status: TaskStatus
  priority: TaskPriority
  dueAt: string
  setReminder: boolean
  reminderAt: string
}

export function validateTaskInput(input: TaskInput): string | null {
  if (input.subject.trim().length < 3) return 'Give the task a subject of at least 3 characters.'
  if (input.subject.trim().length > 240) return 'Keep the subject under 240 characters.'
  if (input.description.length > 8000) return 'Keep the description under 8,000 characters.'
  if (input.dueAt && !toIsoWithOffset(input.dueAt)) return 'The due date is not a valid date and time.'
  if (input.setReminder && !input.reminderAt) return 'Choose a reminder time when the reminder is switched on.'
  if (input.setReminder && input.reminderAt && !toIsoWithOffset(input.reminderAt)) {
    return 'The reminder time is not a valid date and time.'
  }
  return null
}

export type CallInput = {
  subject: string
  direction: CallDirection
  phoneNumber: string
  calledAt: string
  durationSeconds: number
  outcome: CallOutcome
  notes: string
}

export function validateCallInput(input: CallInput): string | null {
  if (input.subject.trim().length < 3) return 'Give the call a subject of at least 3 characters.'
  if (input.subject.trim().length > 240) return 'Keep the subject under 240 characters.'
  if (input.phoneNumber.length > 40) return 'Keep the phone number under 40 characters.'
  if (input.calledAt && !toIsoWithOffset(input.calledAt)) return 'The call time is not a valid date and time.'
  if (!Number.isInteger(input.durationSeconds) || input.durationSeconds < 0 || input.durationSeconds > 86400) {
    return 'Duration must be between 0 seconds and 24 hours.'
  }
  if (input.notes.length > 8000) return 'Keep the call notes under 8,000 characters.'
  return null
}

export type EventInput = {
  title: string
  startsAt: string
  endsAt: string
  location: string
  description: string
}

export function validateEventInput(input: EventInput): string | null {
  if (input.title.trim().length < 3) return 'Give the event a title of at least 3 characters.'
  if (input.title.trim().length > 240) return 'Keep the title under 240 characters.'
  const starts = input.startsAt ? toIsoWithOffset(input.startsAt) : null
  const ends = input.endsAt ? toIsoWithOffset(input.endsAt) : null
  if (!starts) return 'Choose when the event starts.'
  if (!ends) return 'Choose when the event ends.'
  if (new Date(ends).getTime() <= new Date(starts).getTime()) return 'An event must end after it starts.'
  if (input.location.length > 240) return 'Keep the location under 240 characters.'
  if (input.description.length > 8000) return 'Keep the description under 8,000 characters.'
  return null
}

export type ReminderInput = { note: string; remindAt: string }

export function validateReminderInput(input: ReminderInput): string | null {
  if (input.note.trim().length < 2) return 'Write a reminder note of at least 2 characters.'
  if (input.note.trim().length > 500) return 'Keep the reminder note under 500 characters.'
  if (!input.remindAt || !toIsoWithOffset(input.remindAt)) return 'Choose a valid reminder time.'
  return null
}

/** Group serialised events (each with a `day` key) into day groups. */
export function groupEventsByDay<T extends { day: string }>(events: T[]): { day: string; events: T[] }[] {
  const days: Record<string, T[]> = {}
  for (const event of events) (days[event.day] ??= []).push(event)
  return Object.keys(days).sort().map(day => ({ day, events: days[day] }))
}
