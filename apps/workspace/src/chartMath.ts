// Increment 13 — pure chart math for the Priyo CX analytics dashboard.
//
// These helpers are pure functions with no DOM or React dependency, so the
// node test suite can assert them without a browser (same pattern as
// deliveryStatusLabel in deskTypes.ts). They never invent data: every value
// they format or scale comes from a bridge endpoint or from rows already
// loaded on the page.

export type TrendPoint = { at: number; values: Record<string, number> }

/** Append one poll result to a session trend, keeping at most `max` points. */
export function trendAppend(
  series: TrendPoint[],
  point: TrendPoint,
  max = 240,
): TrendPoint[] {
  const next = [...series, point]
  return next.length > max ? next.slice(next.length - max) : next
}

/** Change between the first and last point of a series for one metric. */
export function seriesDelta(series: TrendPoint[], key: string): number {
  if (series.length < 2) return 0
  const first = series[0]?.values[key] ?? 0
  const last = series[series.length - 1]?.values[key] ?? 0
  return last - first
}

/** Bar length as a percentage of the largest value (0 when everything is 0). */
export function barPercent(value: number, max: number): number {
  if (!Number.isFinite(value) || !Number.isFinite(max) || max <= 0) return 0
  return Math.max(0, Math.min(100, (value / max) * 100))
}

/** Donut segments as fractions of the whole, for SVG stroke-dasharray. */
export function donutSegments(
  values: number[],
): { value: number; fraction: number; offset: number }[] {
  const total = values.reduce((sum, value) => sum + Math.max(0, value), 0)
  let offset = 0
  return values.map((value) => {
    const safe = Math.max(0, value)
    const fraction = total > 0 ? safe / total : 0
    const segment = { value: safe, fraction, offset }
    offset += fraction
    return segment
  })
}

/** SVG polyline points for a series scaled into a width x height box. */
export function linePoints(
  values: number[],
  width: number,
  height: number,
  max?: number,
): string {
  if (values.length === 0) return ''
  const top = Math.max(max ?? 0, ...values, 1)
  const step = values.length === 1 ? 0 : width / (values.length - 1)
  return values
    .map((value, index) => {
      const x = values.length === 1 ? width / 2 : index * step
      const y = height - (Math.max(0, value) / top) * (height - 4) - 2
      return `${x.toFixed(1)},${y.toFixed(1)}`
    })
    .join(' ')
}

/** Area path for the same series (line points closed along the bottom). */
export function areaPath(
  values: number[],
  width: number,
  height: number,
  max?: number,
): string {
  const points = linePoints(values, width, height, max)
  if (!points) return ''
  const first = points.split(' ')[0]
  const last = points.split(' ').at(-1)
  const firstX = first?.split(',')[0] ?? '0'
  const lastX = last?.split(',')[0] ?? String(width)
  return `M${firstX},${height} L${points.replaceAll(' ', ' L')} L${lastX},${height} Z`
}

/** Human "waiting" duration from milliseconds: "12m", "3h 20m", "2d 4h". */
export function formatWait(milliseconds: number): string {
  if (!Number.isFinite(milliseconds) || milliseconds < 0) return '—'
  const minutes = Math.floor(milliseconds / 60000)
  if (minutes < 1) return 'just now'
  if (minutes < 60) return `${minutes}m`
  const hours = Math.floor(minutes / 60)
  if (hours < 24) {
    const rest = minutes % 60
    return rest ? `${hours}h ${rest}m` : `${hours}h`
  }
  const days = Math.floor(hours / 24)
  const rest = hours % 24
  return rest ? `${days}d ${rest}h` : `${days}d`
}

/**
 * Milliseconds since the oldest still-waiting ticket on the loaded page.
 * Waiting means the native state type is not a closed one. Returns null
 * when no waiting ticket is on the page — callers render "—" for that.
 */
export function oldestWaitingMs(
  tickets: { created_at: string; state_type?: string }[],
  now: number,
): number | null {
  let oldest: number | null = null
  for (const ticket of tickets) {
    if (ticket.state_type === 'closed') continue
    const created = Date.parse(ticket.created_at)
    if (!Number.isFinite(created)) continue
    if (oldest === null || created < oldest) oldest = created
  }
  if (oldest === null) return null
  return Math.max(0, now - oldest)
}

/** Longest-wait level for the queue-health strip: a full-width green state
 * bar reads as "healthy" even with a 48-minute wait, so the bar and its
 * label follow the wait instead. 'attention' at 15 minutes, 'critical'
 * past 45 minutes; null (no waiting ticket) is 'ok'. */
export function waitLevel(oldestWaiting: number | null): 'ok' | 'attention' | 'critical' {
  if (oldestWaiting === null || !Number.isFinite(oldestWaiting)) return 'ok'
  if (oldestWaiting >= 45 * 60000) return 'critical'
  if (oldestWaiting >= 15 * 60000) return 'attention'
  return 'ok'
}

/** Count loaded tickets by native state type (open/pending/closed/...). */
export function countByState(
  tickets: { state_type?: string; state: string }[],
): Record<string, number> {
  const counts: Record<string, number> = {}
  for (const ticket of tickets) {
    const key = ticket.state_type || ticket.state || 'open'
    counts[key] = (counts[key] ?? 0) + 1
  }
  return counts
}

/** Hour and minute of an ISO timestamp, in the visitor's locale. */
export function timeOfDay(iso: string): string {
  const date = new Date(iso)
  if (!Number.isFinite(date.getTime())) return ''
  return new Intl.DateTimeFormat(undefined, {
    hour: 'numeric',
    minute: '2-digit',
  }).format(date)
}
