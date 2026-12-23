// Increment 19 — Customers full: pure helpers for the directory,
// A–Z jump, stats display and data-admin filenames. Unit-tested by
// tests/inc19-customers.test.mjs (transpiled, no DOM needed).

export const AZ_LETTERS = [...'ABCDEFGHIJKLMNOPQRSTUVWXYZ', '#']

export type DirectoryView = 'all' | 'mine' | 'favorites' | 'recent' | 'spam'
export type DirectorySort = 'name' | 'recent'

export const VIEW_LABELS: Record<DirectoryView, string> = {
  all: 'All contacts',
  mine: 'My contacts',
  favorites: 'Favourites',
  recent: 'Recently updated',
  spam: 'Flagged as spam',
}

export const SORT_LABELS: Record<DirectorySort, string> = {
  name: 'Name A–Z',
  recent: 'Recently updated',
}

export function isDirectoryView(value: string): value is DirectoryView {
  return (Object.keys(VIEW_LABELS) as string[]).includes(value)
}

export function isDirectorySort(value: string): value is DirectorySort {
  return (Object.keys(SORT_LABELS) as string[]).includes(value)
}

/** First jump letter for a name: A–Z, or '#' for digits/blank/other. */
export function initialOf(name: string): string {
  for (const char of (name || '').trim()) {
    if (/\p{L}/u.test(char)) return char.toUpperCase()
    if (/[0-9]/.test(char)) return '#'
  }
  return '#'
}

/** Minutes as a short human label: null/negative -> '—'. */
export function formatMinutes(minutes: number | null | undefined): string {
  if (minutes === null || minutes === undefined || !Number.isFinite(minutes) || minutes < 0) return '—'
  const total = Math.round(minutes)
  if (total < 60) return `${total}m`
  const hours = Math.floor(total / 60)
  const rest = total % 60
  if (hours < 24) return rest ? `${hours}h ${rest}m` : `${hours}h`
  const days = Math.floor(hours / 24)
  const hoursLeft = hours % 24
  return hoursLeft ? `${days}d ${hoursLeft}h` : `${days}d`
}

/** Happiness wording for an average 1–5 rating; null when unrated. */
export function happinessLabel(average: number | null | undefined): string {
  if (average === null || average === undefined || !Number.isFinite(average)) return 'No ratings yet'
  if (average >= 4.5) return 'Delighted'
  if (average >= 4) return 'Happy'
  if (average >= 3) return 'Mixed'
  if (average >= 2) return 'Unhappy'
  return 'Very unhappy'
}

/** Tone class for a happiness average (token-backed CSS, never colour alone). */
export function happinessTone(average: number | null | undefined): 'good' | 'okay' | 'bad' | 'none' {
  if (average === null || average === undefined || !Number.isFinite(average)) return 'none'
  if (average >= 4) return 'good'
  if (average >= 3) return 'okay'
  return 'bad'
}

export const CHANNEL_LABELS: Record<string, string> = {
  email: 'Email',
  phone: 'Phone',
  web: 'Web form',
  chat: 'Live chat',
  whatsapp: 'WhatsApp',
  facebook: 'Facebook',
  telegram: 'Telegram',
  sms: 'SMS',
  x: 'X',
  other: 'Other',
}

export function channelLabel(channel: string): string {
  return CHANNEL_LABELS[channel] || 'Other'
}

/** Export filename for today (UTC date, matching the bridge). */
export function exportFileName(today = new Date()): string {
  return `priyo-customers-${today.toISOString().slice(0, 10)}.csv`
}

/** Directory query string for the browse endpoint. */
export function directoryQuery(params: {
  q?: string
  initial?: string
  view?: DirectoryView
  sort?: DirectorySort
  page?: number
  label?: string
}): string {
  const search = new URLSearchParams()
  if (params.q?.trim()) search.set('q', params.q.trim())
  if (params.initial) search.set('initial', params.initial)
  if (params.view && params.view !== 'all') search.set('view', params.view)
  if (params.sort && params.sort !== 'name') search.set('sort', params.sort)
  if (params.page && params.page > 1) search.set('page', String(params.page))
  if (params.label?.trim()) search.set('label', params.label.trim())
  const text = search.toString()
  return text ? `?${text}` : ''
}

/** Validate the header of an import CSV before it is uploaded. */
export function importHeaderErrors(header: string[]): string[] {
  const lower = header.map((name) => name.trim().toLowerCase())
  const errors: string[] = []
  if (!lower.includes('firstname')) errors.push('The CSV needs a firstname column.')
  if (!lower.includes('email')) errors.push('The CSV needs an email column.')
  return errors
}
