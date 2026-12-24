import {formatDate, formatDateTime} from './datetime'

// Presentation layer (audit D22/D6): every stored enum, id, timestamp or
// possibly-missing value passes through here before it reaches the screen,
// so raw codes (not_created, snake_case), raw ids and the word "undefined"
// never render. Pure and dependency-free so node tests can exercise it.

const LABELS: Record<string, string> = {
  not_created: 'Not created yet', not_run: 'Not run yet', not_connected: 'Not connected',
  connected_test: 'Connected (test mode)', test_fake: 'Test mode', live: 'Live',
  in_review: 'In review', pending: 'Pending', approved: 'Approved', rejected: 'Rejected',
  executed: 'Completed', completed: 'Completed', failed: 'Failed', passed: 'Passed',
  active: 'Active', inactive: 'Inactive', enabled: 'Enabled', disabled: 'Disabled',
  full: 'Full', incremental: 'Incremental', daily: 'Daily', weekly: 'Weekly', monthly: 'Monthly',
  zoho_desk: 'Other helpdesk export', zendesk: 'Zendesk', crisp: 'Crisp', csv: 'CSV file',
  freshdesk: 'Freshdesk', tickets: 'Tickets', contacts: 'Contacts', accounts: 'Accounts',
  articles: 'Articles', products: 'Products', calls: 'Calls', events: 'Events', tasks: 'Tasks',
  customers: 'Customers', manual: 'Manual', ticket_created: 'Ticket created',
  ticket_updated: 'Ticket updated', scheduled: 'Scheduled', oauth2: 'OAuth 2.0',
  api_key: 'API key', basic: 'Basic sign-in', access: 'Access', correction: 'Correction',
  portability: 'Portability', erasure: 'Erasure', rectification: 'Correction',
  allow: 'Allow', block: 'Block', email: 'Email', domain: 'Domain', ip: 'IP address', user: 'User',
  group_only: 'This group only', all_groups: 'All groups', read_write: 'Read & write',
  read_only: 'Read only', no_access: 'No access', dont_show: "Don't show",
  text: 'Text', textarea: 'Long text', integer: 'Whole number', decimal: 'Decimal number',
  boolean: 'Yes / no', date: 'Date', datetime: 'Date and time', picklist: 'Choice list',
  multiselect: 'Multiple choice', coloured_picklist: 'Coloured choice list',
  coloured_multiselect: 'Coloured multiple choice', formula: 'Formula', encrypted: 'Encrypted',
  url: 'Link', phone: 'Phone', currency: 'Currency', percent: 'Percentage',
  agent: 'Agent', agents: 'Agents', contact: 'Contact', team: 'Team', customer: 'Customer',
  preview: 'Preview', queued: 'Queued', running: 'Running', cancelled: 'Cancelled',
  draft: 'Draft', published: 'Published', archived: 'Archived', deleted: 'Deleted',
  restored: 'Restored', purged: 'Removed permanently', verified: 'Verified',
  unverified: 'Not verified', healthy: 'Healthy', unhealthy: 'Needs attention',
  unknown: 'Unknown', none: 'None', required: 'Required', optional: 'Optional',
}

/** Human label for a stored code. Unknown codes are de-snaked, never raw. */
export function label(value: unknown, fallback = 'Not set'): string {
  if (value === null || value === undefined || value === '') return fallback
  const raw = String(value).trim()
  if (!raw || raw === 'undefined' || raw === 'null') return fallback
  const known = LABELS[raw.toLowerCase()]
  if (known) return known
  const words = raw.replace(/[_-]+/g, ' ').replace(/\s+/g, ' ').trim()
  return words.charAt(0).toUpperCase() + words.slice(1)
}

/** Safe text for a possibly-missing stored value; never "undefined". */
export function text(value: unknown, fallback = 'Not set'): string {
  if (value === null || value === undefined) return fallback
  const raw = String(value).trim()
  if (!raw || raw === 'undefined' || raw === 'null') return fallback
  return raw
}

/** Display name for a person reference; never a raw numeric id. */
export function personName(name: unknown, fallback = 'Name unavailable'): string {
  return text(name, fallback)
}

/** Readable date/time for an ISO value; empty/invalid gives the fallback. */
export function presentDateTime(value: unknown, fallback = ''): string {
  if (value === null || value === undefined || value === '') return fallback
  return formatDateTime(String(value), {fallback, labelled: true})
}

export function presentDate(value: unknown, fallback = ''): string {
  if (value === null || value === undefined || value === '') return fallback
  return formatDate(String(value), {fallback})
}

/** Join presentable parts with a separator, dropping empty ones. */
export function joinParts(parts: unknown[], separator = ' · '): string {
  return parts.map(p => (p === null || p === undefined ? '' : String(p).trim()))
    .filter(p => p && p !== 'undefined' && p !== 'null').join(separator)
}

/** Slug used for Setup section anchors; Section and the index share it. */
export function sectionAnchor(title: string): string {
  return 'setup-section-' + title.toLowerCase().replace(/&/g, 'and')
    .replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '')
}
