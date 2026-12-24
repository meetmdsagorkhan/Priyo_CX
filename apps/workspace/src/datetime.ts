// The one timezone path for the whole workspace (audit 2, A2-A-5/B-2/C-8/D-8).
//
// Rules, everywhere:
//  * Instants are stored and sent as UTC ISO strings.
//  * A timestamp with no offset is UTC (SQLite drops the offset; the
//    bridge's naive stamps are UTC) — never the browser's local time.
//  * Wall-clock input (<input type="datetime-local">) is read in the
//    display timezone, and timestamps are shown in that same zone,
//    whatever timezone the browser happens to be in. The display zone
//    is the signed-in user's configured zone, defaulting to Asia/Dhaka
//    (the product promise); App.tsx sets it from /me.
//  * One format: en-GB ("24 Dec 2026, 9:43 am"), with the zone named
//    wherever a stamp stands alone (logs, tokens, audit, insights).
//
// Pure and dependency-free so node tests can exercise it directly.

export const DEFAULT_TIMEZONE = 'Asia/Dhaka'

let displayTimezone = DEFAULT_TIMEZONE

/** A zone name Intl accepts, else the Dhaka default ('' = org default). */
export function validTimezone(value: unknown): string {
  if (typeof value !== 'string' || !value.trim()) return DEFAULT_TIMEZONE
  try {
    new Intl.DateTimeFormat('en-GB', { timeZone: value }).format(0)
    return value
  } catch {
    return DEFAULT_TIMEZONE
  }
}

export function setDisplayTimezone(value: unknown): void {
  displayTimezone = validTimezone(value)
}

export function getDisplayTimezone(): string {
  return displayTimezone
}

/** Parse a stored timestamp as an instant. Naive = UTC, never local. */
export function parseInstant(value: unknown): Date | null {
  if (value instanceof Date) return Number.isNaN(value.getTime()) ? null : value
  if (typeof value !== 'string' || !value.trim()) return null
  const text = value.trim()
  const naive = /^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(:\d{2}(\.\d+)?)?$/.test(text)
  const date = new Date(naive ? text.replace(' ', 'T') + 'Z' : text)
  return Number.isNaN(date.getTime()) ? null : date
}

type FormatOptions = { timeZone?: string; labelled?: boolean; fallback?: string }

function zoneOf(options?: FormatOptions): string {
  return options?.timeZone ? validTimezone(options.timeZone) : displayTimezone
}

/** "24 Dec 2026, 9:43 am" in the display zone; labelled adds "(Asia/Dhaka)". */
export function formatDateTime(value: unknown, options?: FormatOptions): string {
  const date = parseInstant(value)
  if (!date) return options?.fallback ?? '—'
  const timeZone = zoneOf(options)
  const text = new Intl.DateTimeFormat('en-GB', {
    timeZone, day: 'numeric', month: 'short', year: 'numeric',
    hour: 'numeric', minute: '2-digit', hour12: true,
  }).format(date)
  return options?.labelled ? `${text} (${timeZone})` : text
}

/** Short stamp for dense lists: "24 Dec, 9:43 am" (display zone). */
export function formatDateTimeShort(value: unknown, options?: FormatOptions): string {
  const date = parseInstant(value)
  if (!date) return options?.fallback ?? '—'
  const timeZone = zoneOf(options)
  const text = new Intl.DateTimeFormat('en-GB', {
    timeZone, day: 'numeric', month: 'short',
    hour: 'numeric', minute: '2-digit', hour12: true,
  }).format(date)
  return options?.labelled ? `${text} (${timeZone})` : text
}

/** "24 Dec 2026" — the calendar day in the display zone. */
export function formatDate(value: unknown, options?: FormatOptions): string {
  // A bare date (2026-12-24) is a calendar day, not an instant: show it as-is.
  if (typeof value === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(value.trim())) {
    const date = new Date(value.trim() + 'T00:00:00Z')
    if (!Number.isNaN(date.getTime())) {
      return new Intl.DateTimeFormat('en-GB', {
        timeZone: 'UTC', day: 'numeric', month: 'short', year: 'numeric',
      }).format(date)
    }
  }
  const date = parseInstant(value)
  if (!date) return options?.fallback ?? '—'
  return new Intl.DateTimeFormat('en-GB', {
    timeZone: zoneOf(options), day: 'numeric', month: 'short', year: 'numeric',
  }).format(date)
}

/** "9:43 am" in the display zone; labelled adds "(Asia/Dhaka)". */
export function formatTime(value: unknown, options?: FormatOptions): string {
  const date = parseInstant(value)
  if (!date) return options?.fallback ?? '—'
  const timeZone = zoneOf(options)
  const text = new Intl.DateTimeFormat('en-GB', {
    timeZone, hour: 'numeric', minute: '2-digit', hour12: true,
  }).format(date)
  return options?.labelled ? `${text} (${timeZone})` : text
}

const pad = (n: number) => String(n).padStart(2, '0')

/** Wall-clock parts of an instant in a zone. */
export function wallParts(date: Date, timeZone: string = displayTimezone) {
  const parts = new Intl.DateTimeFormat('en-CA', {
    timeZone: validTimezone(timeZone), year: 'numeric', month: '2-digit',
    day: '2-digit', hour: '2-digit', minute: '2-digit', second: '2-digit',
    hourCycle: 'h23',
  }).formatToParts(date)
  const get = (type: string) => Number(parts.find(p => p.type === type)?.value ?? 0)
  return {
    year: get('year'), month: get('month'), day: get('day'),
    hour: get('hour') % 24, minute: get('minute'), second: get('second'),
  }
}

/** Offset (ms) of a zone at an instant: wall-as-UTC minus instant. */
function zoneOffsetMs(date: Date, timeZone: string): number {
  const p = wallParts(date, timeZone)
  return Date.UTC(p.year, p.month - 1, p.day, p.hour, p.minute, p.second)
    - Math.floor(date.getTime() / 1000) * 1000
}

/**
 * The instant of a wall-clock time in a zone, e.g. 09:00 Asia/Dhaka on
 * 25 Dec 2026 = 2026-12-25T03:00:00Z — whatever the browser zone is.
 * Two passes settle DST edges.
 */
export function wallTimeToInstant(
  year: number, month: number, day: number, hour = 0, minute = 0,
  timeZone: string = displayTimezone,
): Date {
  const zone = validTimezone(timeZone)
  const wallAsUtc = Date.UTC(year, month - 1, day, hour, minute)
  let instant = wallAsUtc - zoneOffsetMs(new Date(wallAsUtc), zone)
  instant = wallAsUtc - zoneOffsetMs(new Date(instant), zone)
  return new Date(instant)
}

/**
 * A datetime-local input value ("2026-12-25T09:00") read as wall time in
 * the display zone -> UTC ISO instant for the server. Null if invalid.
 */
export function wallInputToIso(value: string, timeZone: string = displayTimezone): string | null {
  const match = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})(?::(\d{2}))?$/.exec((value || '').trim())
  if (!match) return null
  const [, y, mo, d, h, mi] = match.map(Number) as unknown as number[]
  if (mo < 1 || mo > 12 || d < 1 || d > 31 || h > 23 || mi > 59) return null
  const instant = wallTimeToInstant(y, mo, d, h, mi, timeZone)
  // Reject overflowed dates (31 Feb rolling into March).
  const back = wallParts(instant, timeZone)
  if (back.year !== y || back.month !== mo || back.day !== d || back.hour !== h || back.minute !== mi) return null
  return instant.toISOString()
}

/** Prefill a datetime-local input from a stored instant, in the display zone. */
export function isoToWallInput(value: unknown, timeZone: string = displayTimezone): string {
  const date = parseInstant(value)
  if (!date) return ''
  const p = wallParts(date, timeZone)
  return `${p.year}-${pad(p.month)}-${pad(p.day)}T${pad(p.hour)}:${pad(p.minute)}`
}

/** Calendar date (YYYY-MM-DD) of an instant in the display zone. */
export function zonedDateKey(value: unknown, timeZone: string = displayTimezone): string {
  const date = parseInstant(value)
  if (!date) return ''
  const p = wallParts(date, timeZone)
  return `${p.year}-${pad(p.month)}-${pad(p.day)}`
}

/**
 * 09:00 (or `hour`) in the display zone, `daysAhead` calendar days after
 * `now`'s display-zone day. Snooze "Tomorrow 9:00" means 9:00 Dhaka even
 * from a browser set to UTC.
 */
export function zonedDayAt(now: Date, daysAhead: number, hour = 9, minute = 0,
  timeZone: string = displayTimezone): Date {
  const p = wallParts(now, timeZone)
  const shifted = new Date(Date.UTC(p.year, p.month - 1, p.day + daysAhead))
  return wallTimeToInstant(
    shifted.getUTCFullYear(), shifted.getUTCMonth() + 1, shifted.getUTCDate(),
    hour, minute, timeZone)
}

/** Weekday (0=Sunday) of an instant in the display zone. */
export function zonedWeekday(now: Date, timeZone: string = displayTimezone): number {
  const p = wallParts(now, timeZone)
  return new Date(Date.UTC(p.year, p.month - 1, p.day)).getUTCDay()
}
