/** Increment 22 — Contracts + support plans: pure input validation.
 *
 * Mirrors the bridge's `parse_contract_date` formats exactly, so the
 * form and the server accept the same typed dates. Zoho's contract
 * form rejected typed dates (audit §11); Priyo accepts what agents
 * actually type — YYYY-MM-DD, DD MMM YYYY, DD/MM/YYYY (day-first,
 * Dhaka convention) — and names the accepted formats in the error.
 */
const MONTHS: Record<string, number> = {
  jan: 1, january: 1, feb: 2, february: 2, mar: 3, march: 3,
  apr: 4, april: 4, may: 5, jun: 6, june: 6, jul: 7, july: 7,
  aug: 8, august: 8, sep: 9, sept: 9, september: 9, oct: 10,
  october: 10, nov: 11, november: 11, dec: 12, december: 12,
}

export const DATE_FORMATS_HELP = 'Use YYYY-MM-DD, DD MMM YYYY (for example 31 Dec 2026), or DD/MM/YYYY.'

export type DateParse = { ok: true; iso: string } | { ok: false; error: string }

function calendarDate(year: number, month: number, day: number): DateParse {
  if (month < 1 || month > 12 || day < 1 || day > 31) {
    return { ok: false, error: 'That date does not exist on the calendar. ' + DATE_FORMATS_HELP }
  }
  const built = new Date(Date.UTC(year, month - 1, day))
  if (
    built.getUTCFullYear() !== year ||
    built.getUTCMonth() !== month - 1 ||
    built.getUTCDate() !== day
  ) {
    return { ok: false, error: 'That date does not exist on the calendar. ' + DATE_FORMATS_HELP }
  }
  return { ok: true, iso: built.toISOString().slice(0, 10) }
}

/** Parse a typed date the way the bridge does. Empty input is not an
 *  error here — required-ness is the caller's job. */
export function parseTypedDate(input: string): DateParse {
  const text = input.trim()
  if (!text) return { ok: false, error: 'Enter a date. ' + DATE_FORMATS_HELP }
  const iso = /^(\d{4})[-/](\d{1,2})[-/](\d{1,2})$/.exec(text)
  if (iso) return calendarDate(Number(iso[1]), Number(iso[2]), Number(iso[3]))
  const dmy = /^(\d{1,2})\/(\d{1,2})\/(\d{4})$/.exec(text)
  if (dmy) return calendarDate(Number(dmy[3]), Number(dmy[2]), Number(dmy[1]))
  const named = /^(\d{1,2})\s+([A-Za-z]+)\s+(\d{4})$/.exec(text)
  if (named) {
    const month = MONTHS[named[2].toLowerCase()]
    if (!month) return { ok: false, error: 'Unknown month name. ' + DATE_FORMATS_HELP }
    return calendarDate(Number(named[3]), month, Number(named[1]))
  }
  return { ok: false, error: 'Enter a date. ' + DATE_FORMATS_HELP }
}

export interface ContractInput {
  name: string
  number: string
  account_id: number
  product: string
  start_date: string
  end_date: string
  support_plan_id: string
  description: string
  notify_agent_ids: number[]
  ticket_id: string
}

export function validateContractInput(input: ContractInput): string | null {
  if (input.name.trim().length < 2) return 'Give the contract a name (at least 2 characters).'
  if (input.name.trim().length > 120) return 'Contract names are at most 120 characters.'
  if (!input.account_id || input.account_id <= 0) return 'Choose the account this contract covers.'
  if (input.product.trim().length > 120) return 'Product names are at most 120 characters.'
  const start = parseTypedDate(input.start_date)
  if (!start.ok) return 'Start date: ' + start.error
  if (input.end_date.trim()) {
    const end = parseTypedDate(input.end_date)
    if (!end.ok) return 'End date: ' + end.error
    if (end.ok && start.ok && end.iso < start.iso) {
      return 'The contract end date must be on or after the start date.'
    }
  }
  if (!input.support_plan_id) return 'Choose a support plan for this contract.'
  if (input.notify_agent_ids.length > 8) return 'Choose at most 8 agents to notify about expiry.'
  if (new Set(input.notify_agent_ids).size !== input.notify_agent_ids.length) {
    return 'Each notify agent can only be listed once.'
  }
  if (input.ticket_id.trim() && !/^\d+$/.test(input.ticket_id.trim())) {
    return 'The linked ticket must be a ticket ID number.'
  }
  if (input.description.trim().length > 8000) return 'Descriptions are at most 8000 characters.'
  return null
}

export interface SupportPlanInput {
  name: string
  kind: 'ticket_based' | 'unlimited'
  sla_policy_id: string
  ticket_allowance: string
  description: string
}

export function validateSupportPlanInput(input: SupportPlanInput): string | null {
  if (input.name.trim().length < 2) return 'Give the support plan a name (at least 2 characters).'
  if (input.name.trim().length > 120) return 'Support plan names are at most 120 characters.'
  if (!input.sla_policy_id) return 'Choose the SLA policy this plan follows.'
  if (input.kind === 'ticket_based') {
    if (!input.ticket_allowance.trim()) {
      return 'Ticket-based plans need a ticket allowance (how many tickets the plan covers).'
    }
    const allowance = Number(input.ticket_allowance)
    if (!Number.isInteger(allowance) || allowance <= 0) {
      return 'The ticket allowance must be a whole number above zero.'
    }
  }
  if (input.description.trim().length > 4000) return 'Descriptions are at most 4000 characters.'
  return null
}

/** Human expiry line for a contract row, from the server's status. */
export function expiryLine(status: string, daysLeft: number | null): string {
  if (status === 'no_expiry') return 'No end date'
  if (daysLeft === null) return status
  if (status === 'expired') return `Expired ${Math.abs(daysLeft)} day${Math.abs(daysLeft) === 1 ? '' : 's'} ago`
  if (daysLeft === 0) return 'Expires today'
  if (daysLeft === 1) return 'Expires tomorrow'
  return `Expires in ${daysLeft} days`
}

export function expiryTone(status: string): 'ok' | 'warn' | 'danger' | 'muted' {
  if (status === 'expired') return 'danger'
  if (status === 'expiring_soon') return 'warn'
  if (status === 'active') return 'ok'
  return 'muted'
}
