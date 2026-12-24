// Wave 2 E2 — pure helpers for the SendGrid / Custom SMTP (Advanced)
// connection cards. Kept separate from the .tsx so node tests can load it.

export type EmailConnection = {
  id: string
  kind: 'sendgrid' | 'smtp'
  status: 'connected' | 'degraded' | 'not_live' | 'disconnected'
  identity: string
  group_id: number
  settings: Record<string, unknown>
  secret_hint: string | null
  has_secret: boolean
  last_event: {kind: string; at?: string; email?: string} | null
  last_error: string
  health: 'ok' | 'degraded' | 'down' | 'unknown'
  tests: {outbound_passed_at?: string; inbound_passed_at?: string}
  suppressions: {email: string; reason: string; detail?: string; at?: string}[]
  deliveries: {id: string; to: string; subject: string; state: string; detail?: string; at?: string}[]
  retry: {count: number; next_retry_at: string | null}
  event_webhook_url?: string
  inbound_webhook_url?: string
}

/** Honest card status: never "Live" until the required tests passed. */
export function statusLabel(c: EmailConnection): string {
  if (c.status === 'connected') return 'Live'
  if (c.status === 'degraded') return 'Live — recent error, check the card'
  if (c.status === 'disconnected') return 'Disconnected'
  if (!c.has_secret) return 'Not live — no key/password stored'
  if (!c.tests.outbound_passed_at) return 'Not live — send a test email first'
  if (c.settings.inbound_enabled && !c.tests.inbound_passed_at)
    return 'Not live — waiting for an inbound test email'
  return 'Not live'
}

export function healthLabel(c: EmailConnection): string {
  return {ok: 'Healthy', degraded: 'Working, with a recent error', down: 'Not working', unknown: 'Not checked yet'}[c.health]
}

export function isSendGridKey(value: string): boolean {
  return /^SG\.[A-Za-z0-9_-]{16,}\.[A-Za-z0-9_-]{16,}$/.test(value.trim())
}

export const SENDGRID_KEY_GUIDANCE =
  'In SendGrid: Settings → API Keys → Create API Key → Restricted Access. Give Mail Send “Full Access” and leave everything else off. The key is stored securely and never shown again — only a masked hint (••••1234).'

export type SmtpForm = {host: string; port: number; security: string; username: string; password: string}

/** Mirror of the server field rules, for instant plain-language errors. */
export function smtpFieldErrors(f: SmtpForm): Record<string, string> {
  const errors: Record<string, string> = {}
  if (!f.host.trim()) errors.host = 'Enter the SMTP server host name, for example smtp.example.com.'
  if (!f.port || f.port < 1 || f.port > 65535) errors.port = 'Enter a port between 1 and 65535 (587 for STARTTLS, 465 for SSL/TLS).'
  if (f.security === 'none' && f.username && !['localhost', '127.0.0.1'].includes(f.host.trim().toLowerCase()))
    errors.security = 'Choose STARTTLS or SSL/TLS: with “No encryption” the password would travel in plain text.'
  if (f.username && !f.password) errors.password = 'Enter the SMTP password for this username.'
  if (f.password && !f.username) errors.username = 'Enter the username this password belongs to, or clear the password.'
  if (f.security === 'ssl' && f.port === 587) errors.port = 'Port 587 usually uses STARTTLS. For SSL/TLS the port is usually 465.'
  if (f.security === 'starttls' && f.port === 465) errors.port = 'Port 465 usually uses SSL/TLS. For STARTTLS the port is usually 587.'
  return errors
}

export function deliveryLabel(state: string): string {
  return {
    transport_accepted: 'Accepted by provider (not yet confirmed delivered)',
    delivered: 'Delivered', failed: 'Failed', suppressed: 'Not sent — suppressed address',
    unknown: 'Outcome unknown — check before sending again', deferred: 'Deferred by provider',
    disconnected: 'Not sent — connection disconnected',
  }[state] || state
}
