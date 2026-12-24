// Increment 13 — shared chart primitives for the Priyo CX analytics pages.
//
// Hand-rolled SVG on approved DESIGN.md tokens only; the workspace has no
// charting dependency and adding one (for example Recharts) would pull a
// large new dependency into an internal tool for charts a few dozen lines
// of SVG already cover. Colours come from the token palette below — never
// a literal hex — so the production token check cannot drift. Every chart
// carries a text summary (role="img" + aria-label) so the numbers are
// available without reading the picture, and no chart ever shows invented
// data: each one is fed by a bridge endpoint or by rows already loaded.

import { areaPath, barPercent, donutSegments, linePoints, timeOfDay } from './chartMath'
import {EmptyState} from './States'
import { statDeltaText } from './hqTypes'
import type { CSSProperties } from 'react'

/**
 * Per-series colour, carried as a CSS variable so the colour itself is
 * applied by design-system.css, never by an inline style override (the
 * UI contract forbids inline style={...} colour overrides). The value
 * is always a DESIGN.md token from CHART_COLORS.
 */
function chartColorStyle(color: string): CSSProperties {
  return { '--chart-color': color } as CSSProperties
}

/** Bar fill: proportional width plus the series colour variable. */
function barFillStyle(value: number, max: number, color?: string): CSSProperties {
  return {
    width: `${barPercent(value, max)}%`,
    '--chart-color': color ?? 'var(--cx-color-primary)',
  } as CSSProperties
}

/** Series colours, all DESIGN.md tokens. Keys are stable across charts. */
export const CHART_COLORS: Record<string, string> = {
  primary: 'var(--cx-color-primary)',
  success: 'var(--cx-color-success-text)',
  info: 'var(--cx-color-info-text)',
  warning: 'var(--cx-color-warning-text)',
  error: 'var(--cx-color-error-text)',
  email: 'var(--cx-color-email-text)',
  avatar: 'var(--cx-color-avatar-text)',
  muted: 'var(--cx-color-muted)',
}

export type LiveState = 'live' | 'updating' | 'stale'

/**
 * Live indicator. "Live" means the last poll succeeded; "Updating" a poll
 * is in flight; "Stale" means a poll failed and the page is showing its
 * last good data. The text — never the dot colour alone — carries the
 * state (DESIGN.md: do not infer state from green alone).
 */
export function LiveStatus({
  state,
  updatedAt,
  error,
}: {
  state: LiveState
  updatedAt: string | null
  error?: string
}) {
  const label =
    state === 'live'
      ? 'Live'
      : state === 'updating'
        ? 'Updating…'
        : 'Stale — showing last good data'
  return (
    <span
      className={'live-pill live-' + state}
      role="status"
      aria-label={
        label + (updatedAt ? ' · Updated ' + timeOfDay(updatedAt) : '')
      }
    >
      <span className="live-dot" aria-hidden="true" />
      {label}
      {updatedAt && state !== 'updating' && (
        <span className="live-updated">Updated {timeOfDay(updatedAt)}</span>
      )}
      {state === 'stale' && error && (
        <span className="live-error">{error}</span>
      )}
    </span>
  )
}

/** One headline metric with a session sparkline and a change since opening.
 *  `delta`/`spark` are optional: a point-in-time count (for example queue
 *  health) has no session history, so it passes `note` instead — a plain
 *  line such as when the count was taken — and renders the same card
 *  shape (label, value, note, link) as the live cards. The delta line
 *  only appears when the session actually recorded a comparison: a zero
 *  change with no poll history shows no delta line at all, never an
 *  invented comparison. A sparkline of all zeros is not a trend — it
 *  reads "No activity yet". */
export function StatCard({
  label,
  value,
  delta,
  spark,
  href,
  note,
  suffix,
  empty,
}: {
  label: string
  value: number
  /** Change since the first poll of this session; 0 renders as "No change since you opened this page" — but only when the session recorded a comparison (see below). */
  delta?: number
  /** Per-poll values for this metric since the page opened. */
  spark?: number[]
  href?: string
  /** Plain line shown in place of a delta when there is no session history to compare against. */
  note?: string
  /** Shown after the number, e.g. "%". */
  suffix?: string
  /** Shown instead of the number when there is nothing to count yet, e.g. "—". */
  empty?: string
}) {
  // The delta line only appears when the session actually recorded a
  // comparison: a non-zero change, or a zero change with more than one
  // poll behind it. A zero delta with no history shows nothing — the
  // card never invents a comparison.
  const hasHistory = (spark?.length ?? 0) > 1
  const deltaText = note ?? (delta === undefined || delta === 0 ? '' : statDeltaText(delta))
  const points = linePoints(spark ?? [], 96, 28)
  const noActivity = hasHistory && (spark ?? []).every((v) => v === 0)
  // UI polish round: a flat line is not a trend. When every poll had the
  // same (non-zero) value the card shows only the number — no grey band
  // and no "No change" line repeated on every card. The sparkline and
  // delta appear as soon as the value actually moves.
  const flat = hasHistory && !noActivity && (spark ?? []).every((v) => v === spark![0])
  return (
    <div className="stat-card">
      <span className="stat-label">{label}</span>
      <strong className="stat-value cx-display">{empty ?? <>{value.toLocaleString()}{suffix && <small className="stat-suffix">{suffix}</small>}</>}</strong>
      {deltaText && <span className="stat-delta">{deltaText}</span>}
      {noActivity ? (
        <EmptyState compact>No activity yet</EmptyState>
      ) : spark && spark.length > 1 && !flat && (
        <svg
          className="stat-spark"
          viewBox="0 0 96 28"
          aria-hidden="true"
          focusable="false"
        >
          <path
            d={areaPath(spark, 96, 28)}
            fill="var(--cx-color-primary)"
            fillOpacity="0.12"
          />
          <polyline
            points={points}
            fill="none"
            stroke="var(--cx-color-primary)"
            strokeWidth="1.5"
            vectorEffect="non-scaling-stroke"
          />
        </svg>
      )}
      {href && (
        <a className="stat-link" href={href}>
          View tickets
        </a>
      )}
    </div>
  )
}

/** Multi-series area chart over the session trend. Values are raw counts. */
export function AreaChart({
  title,
  series,
  labels,
  height = 180,
}: {
  title: string
  series: { name: string; color: string; values: number[] }[]
  /** One label per point (for example the poll times); shown as first/last. */
  labels: string[]
  height?: number
}) {
  const width = 640
  const max = Math.max(1, ...series.flatMap((row) => row.values))
  const summary = series
    .map(
      (row) =>
        `${row.name} ${row.values.length ? row.values[row.values.length - 1] : 0}`,
    )
    .join(', ')
  return (
    <figure className="chart-card">
      <figcaption>
        <strong>{title}</strong>
        <span>
          {labels.length > 1
            ? dayRange(labels[0], labels[labels.length - 1])
            : 'Collecting live points…'}
        </span>
      </figcaption>
      <div
        className="chart-area"
        role="img"
        aria-label={`${title}. Latest: ${summary}.`}
      >
        <svg
          viewBox={`0 0 ${width} ${height}`}
          preserveAspectRatio="none"
          aria-hidden="true"
          focusable="false"
        >
          {[0.25, 0.5, 0.75].map((fraction) => (
            <line
              key={fraction}
              x1="0"
              x2={width}
              y1={height * fraction}
              y2={height * fraction}
              stroke="var(--cx-color-divider)"
              strokeWidth="1"
            />
          ))}
          {series.map((row) => (
            <g key={row.name}>
              <path
                d={areaPath(row.values, width, height, max)}
                fill={row.color}
                fillOpacity="0.1"
              />
              <polyline
                points={linePoints(row.values, width, height, max)}
                fill="none"
                stroke={row.color}
                strokeWidth="2"
                strokeLinejoin="round"
                strokeLinecap="round"
                vectorEffect="non-scaling-stroke"
              />
            </g>
          ))}
        </svg>
      </div>
      <div className="chart-legend">
        {series.map((row) => (
          <span key={row.name}>
            <i style={chartColorStyle(row.color)} aria-hidden="true" />
            {row.name}
          </span>
        ))}
      </div>
      {/* Text equivalent of the chart (spec §6): same values as a table,
          disclosed so screen-reader and keyboard users get the data
          without reading the SVG. */}
      <details className="chart-data">
        <summary>Data table</summary>
        <table>
          <caption>{title} — values by point</caption>
          <thead>
            <tr><th scope="col">Point</th>{series.map((row) => <th scope="col" key={row.name}>{row.name}</th>)}</tr>
          </thead>
          <tbody>
            {labels.map((label, i) => (
              <tr key={label + i}><th scope="row">{label}</th>{series.map((row) => <td key={row.name}>{row.values[i] ?? 0}</td>)}</tr>
            ))}
          </tbody>
        </table>
      </details>
    </figure>
  )
}

/** Donut chart with a centre total and a legend. */
export function DonutChart({
  title,
  segments,
  totalLabel,
}: {
  title: string
  segments: { label: string; value: number; color: string }[]
  totalLabel: string
}) {
  const total = segments.reduce((sum, row) => sum + row.value, 0)
  const fractions = donutSegments(segments.map((row) => row.value))
  const radius = 80
  const circumference = 2 * Math.PI * radius
  const summary = segments
    .map((row) => `${row.label} ${row.value}`)
    .join(', ')
  return (
    <figure className="chart-card">
      <figcaption>
        <strong>{title}</strong>
        <span>
          {total} {total===1?totalLabel.replace(/tickets$/,'ticket'):totalLabel}
        </span>
      </figcaption>
      <div className="chart-donut-wrap">
        <svg
          className="chart-donut"
          viewBox="0 0 200 200"
          role="img"
          aria-label={`${title}. ${summary}.`}
        >
          <circle cx="100" cy="100" r={radius} fill="none" stroke="var(--cx-color-subtle-surface)" strokeWidth="26" />
          {segments.map((row, index) => {
            const segment = fractions[index]
            if (!segment || segment.fraction <= 0) return null
            return (
              <circle
                key={row.label}
                cx="100"
                cy="100"
                r={radius}
                fill="none"
                stroke={row.color}
                strokeWidth="26"
                strokeDasharray={`${segment.fraction * circumference} ${circumference}`}
                strokeDashoffset={-segment.offset * circumference}
                transform="rotate(-90 100 100)"
              />
            )
          })}
          <text x="100" y="96" textAnchor="middle" className="chart-donut-total">
            {total}
          </text>
          <text x="100" y="118" textAnchor="middle" className="chart-donut-label">
            {totalLabel}
          </text>
        </svg>
        <ul className="chart-legend chart-legend-list">
          {segments.map((row) => (
            <li key={row.label}>
              <i style={chartColorStyle(row.color)} aria-hidden="true" />
              <span>{row.label}</span>
              <strong>{row.value.toLocaleString()}</strong>
            </li>
          ))}
        </ul>
      </div>
    </figure>
  )
}

/** Labelled horizontal bars, optionally linking each row somewhere. */
export function BarList({
  title,
  subtitle,
  rows,
  footnote,
}: {
  title: string
  subtitle?: string
  rows: {
    id?: string
    label: string
    value: number
    detail?: string
    href?: string
    color?: string
  }[]
  footnote?: string
}) {
  const max = Math.max(1, ...rows.map((row) => row.value))
  const summary = rows.map((row) => `${row.label} ${row.value}`).join(', ')
  return (
    <figure className="chart-card">
      <figcaption>
        <strong>{title}</strong>
        {subtitle && <span>{subtitle}</span>}
      </figcaption>
      <ul
        className="chart-bars"
        role="img"
        aria-label={`${title}. ${summary}.`}
      >
        {/* D14 — rows are keyed by a stable id when the caller has one,
            else label + position: labels are NOT unique (two agents with
            unloaded names both render "Agent (name unavailable)"), and
            keying by label alone made React drop a row. */}
        {rows.map((row, index) => (
          <li key={row.id ?? `${row.label}:${index}`}>
            <span className="chart-bar-label">
              {row.href ? (
                <a href={row.href}>{row.label}</a>
              ) : (
                row.label
              )}
            </span>
            <span className="chart-bar-track">
              <span
                className="chart-bar-fill"
                style={barFillStyle(row.value, max, row.color)}
              />
            </span>
            <strong className="chart-bar-value">
              {row.detail ?? row.value.toLocaleString()}
            </strong>
          </li>
        ))}
      </ul>
      {footnote && <p className="chart-footnote">{footnote}</p>}
    </figure>
  )
}

/** "23 Nov – 22 Dec 2026" for ISO day labels; other labels are shown as given. */
export function dayRange(first: string, last: string): string {
  const iso = /^\d{4}-\d{2}-\d{2}$/
  if (!iso.test(first) || !iso.test(last)) return `${first} – ${last}`
  const day = (v: string) => new Date(v + 'T00:00:00')
  const a = day(first), b = day(last)
  const short = (d: Date) => d.toLocaleDateString('en-GB', { day: 'numeric', month: 'short' })
  return a.getFullYear() === b.getFullYear()
    ? `${short(a)} – ${short(b)} ${b.getFullYear()}`
    : `${short(a)} ${a.getFullYear()} – ${short(b)} ${b.getFullYear()}`
}
