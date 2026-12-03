/* Phase 8 — UI/UX state vocabulary helpers (pure, unit-tested).
   Bulk failures: the bridge reports each failed ticket with a code
   and a server-supplied detail string; these helpers only label and
   order that evidence, never invent a reason. */

export type BulkFailure = {
  ticket_id: number
  code?: string
  detail?: string
  approval_id?: string
}

export type BulkFailureRow = {
  ticket_id: number
  ticket_number: string | null
  code: string
  reason: string
}

/** Plain-language reason for one failed bulk ticket. The server's
    detail string is the reason whenever it carries one; the code only
    supplies the short label when no detail arrived. */
export function bulkFailureReason(failure: BulkFailure): string {
  if (failure.code === 'ticket_conflict') {
    return (
      failure.detail ||
      'This ticket changed while you were working. Refresh before saving your changes.'
    )
  }
  if (failure.code === 'approval_required') {
    return (
      failure.detail ||
      'This transition requires an approved approval.'
    )
  }
  if (failure.detail) return failure.detail
  return 'The ticket could not be updated.'
}

/** One row per failed ticket, in queue order where the ticket is
    known, unknown tickets last with no number. The selection is kept
    when any ticket fails, so the agent can refresh and retry. */
export function formatBulkFailures(
  failures: BulkFailure[],
  tickets: { id: number; number: string }[],
): BulkFailureRow[] {
  const numbers = new Map(tickets.map((t) => [t.id, t.number]))
  const known = failures.filter((f) => numbers.has(f.ticket_id))
  const unknown = failures.filter((f) => !numbers.has(f.ticket_id))
  const ordered = [
    ...known.sort(
      (a, b) =>
        tickets.findIndex((t) => t.id === a.ticket_id) -
        tickets.findIndex((t) => t.id === b.ticket_id),
    ),
    ...unknown,
  ]
  return ordered.map((f) => ({
    ticket_id: f.ticket_id,
    ticket_number: numbers.get(f.ticket_id) ?? null,
    code: f.code ?? 'failed',
    reason: bulkFailureReason(f),
  }))
}

export type ReportSectionState = 'ready' | 'unavailable' | 'loading'

/** A secondary report section must never degrade silently: when its
    fetch failed it is "Unavailable" with its scope, not absent. */
export function reportSectionState(
  present: boolean,
  error: string,
): ReportSectionState {
  if (present) return 'ready'
  if (error) return 'unavailable'
  return 'loading'
}

/** IDs the composer textarea points at with aria-describedby, in
    reading order: the error first, then the note that explains the
    current mode. Empty string when nothing applies. */
export function composerDescribedBy(options: {
  hasError: boolean
  hasInternalNote: boolean
  hasChannelNote: boolean
  hasWebNote: boolean
  hasPrivateDraftNote: boolean
}): string {
  const ids: string[] = []
  if (options.hasError) ids.push('composer-error')
  if (options.hasInternalNote) ids.push('composer-internal-note')
  else if (options.hasChannelNote) ids.push('composer-channel-note')
  else if (options.hasWebNote) ids.push('composer-web-note')
  else if (options.hasPrivateDraftNote) ids.push('composer-private-note')
  return ids.join(' ')
}
