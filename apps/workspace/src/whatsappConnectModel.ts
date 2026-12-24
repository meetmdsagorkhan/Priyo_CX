// Pure helpers for WhatsAppConnect.tsx (Embedded Signup). Kept free of
// React/DOM so node tests can load them directly.

export type WhatsAppCard = {
  id: number
  name: string
  group_id: number
  connection_kind: 'embedded_signup' | 'manual_advanced'
  status: 'not_live' | 'live' | 'error' | 'disconnected'
  active: boolean
  health: 'ok' | 'degraded' | 'down' | 'unknown'
  health_reason: string
  identity: {
    display_phone_number: string | null
    verified_name: string | null
    phone_number_id: string | null
    waba_id: string | null
    coexistence: boolean
  }
  coexistence_note: string | null
  quality_rating: string | null
  quality_words: string | null
  messaging_limit_tier: string | null
  messaging_limit_words: string | null
  last_event_at: string | null
  last_error: string
  tests: { inbound: boolean; outbound: boolean }
  can_activate: boolean
  templates: { name: string; status: string; category: string; language: string }[]
  templates_synced_at: string | null
  secrets_set: { access_token: boolean }
  webhook_url: string
}

export type WhatsAppConfig = {
  configured: boolean
  missing: string[]
  app_id: string | null
  config_id: string | null
  graph_version: string
  webhook_url: string
  coexistence_supported: boolean
  secret_key_configured: boolean
}

export function statusLabel(card: Pick<WhatsAppCard, 'status' | 'active'>): string {
  if (card.status === 'live' && card.active) return 'Live'
  if (card.status === 'disconnected') return 'Disconnected'
  if (card.status === 'error') return 'Needs attention'
  return 'Not live yet'
}

export function nextSteps(card: WhatsAppCard): string[] {
  if (card.status === 'disconnected') return ['Reconnect WhatsApp to use this number again.']
  if (card.status === 'live' && card.active) return []
  const steps: string[] = []
  if (!card.tests.inbound)
    steps.push('Inbound test: send a WhatsApp message to this number from your own phone.')
  if (!card.tests.outbound)
    steps.push('Outbound test: send the test template to a number you control.')
  if (card.tests.inbound && card.tests.outbound)
    steps.push('Both tests passed. Switch it on to go live.')
  return steps
}

/** "23h 12m left to reply" / "Reply window closed — send a template". */
export function windowCountdownText(secondsRemaining: number): string {
  if (!Number.isFinite(secondsRemaining) || secondsRemaining <= 0)
    return 'Reply window closed — send an approved template'
  const totalMinutes = Math.floor(secondsRemaining / 60)
  const hours = Math.floor(totalMinutes / 60)
  const minutes = totalMinutes % 60
  if (hours >= 1) return `${hours}h ${minutes}m left in the 24-hour reply window`
  if (minutes >= 1) return `${minutes}m left in the 24-hour reply window`
  return 'Less than a minute left in the 24-hour reply window'
}

export function templateStatusLabel(status: string): string {
  const known: Record<string, string> = {
    APPROVED: 'Approved',
    PENDING: 'Waiting for Meta approval',
    REJECTED: 'Rejected by Meta',
    PAUSED: 'Paused by Meta',
    DISABLED: 'Disabled by Meta',
    IN_APPEAL: 'In appeal',
    PENDING_DELETION: 'Being deleted',
  }
  return known[status] ?? status.replaceAll('_', ' ').toLowerCase()
}

/** FB.login options for Meta Embedded Signup. No IDs are typed by the admin:
 *  the configuration id comes from the server, session info comes back from
 *  Meta's popup, and the one-time code is exchanged on the server. */
export function embeddedSignupLoginOptions(configId: string, coexistence: boolean) {
  return {
    config_id: configId,
    response_type: 'code',
    override_default_response_type: true,
    extras: {
      setup: {},
      featureType: coexistence ? 'whatsapp_business_app_onboarding' : '',
      sessionInfoVersion: '3',
    },
  }
}

export type SessionInfo = { waba_id: string | null; phone_number_id: string | null }

/** Parse the WA_EMBEDDED_SIGNUP window message Meta's popup posts back. */
export function parseSessionInfo(data: unknown): SessionInfo | null {
  let value: unknown = data
  if (typeof value === 'string') {
    try {
      value = JSON.parse(value)
    } catch {
      return null
    }
  }
  if (!value || typeof value !== 'object') return null
  const record = value as Record<string, unknown>
  if (record.type !== 'WA_EMBEDDED_SIGNUP') return null
  const info = (record.data ?? {}) as Record<string, unknown>
  const id = (v: unknown) => (typeof v === 'string' && /^[0-9]{3,40}$/.test(v) ? v : null)
  return { waba_id: id(info.waba_id), phone_number_id: id(info.phone_number_id) }
}

/** Plain-language error from an API failure body, with its fix action. */
export function plainApiError(error: unknown): string {
  const detail = (error as { detail?: unknown })?.detail
  if (detail && typeof detail === 'object') {
    const record = detail as Record<string, unknown>
    if (typeof record.message === 'string')
      return record.fix ? `${record.message} ${record.fix}` : record.message
  }
  return (error as Error)?.message || 'Something went wrong. Check the saved result before trying again.'
}

export function fieldErrorsOf(error: unknown): Record<string, string> {
  const detail = (error as { detail?: unknown })?.detail
  if (detail && typeof detail === 'object') {
    const errors = (detail as Record<string, unknown>).field_errors
    if (errors && typeof errors === 'object') return errors as Record<string, string>
  }
  return (error as { fieldErrors?: Record<string, string> })?.fieldErrors ?? {}
}

/** Session-info messages are accepted only from Meta's own origins.
 * Exact host allowlist: facebook.com or a real subdomain of it, over
 * https. Suffix spoofs (evilfacebook.com, facebook.com.evil.com) fail. */
export function isFacebookOrigin(origin: unknown): boolean {
  if (typeof origin !== 'string' || !origin) return false
  let url: URL
  try {
    url = new URL(origin)
  } catch {
    return false
  }
  if (url.protocol !== 'https:') return false
  return url.hostname === 'facebook.com' || url.hostname.endsWith('.facebook.com')
}

/** One card/entry per WhatsApp number, even if older duplicate rows exist. */
export function dedupeWhatsAppCards<T extends { id: number; identity: { phone_number_id: string | null } }>(
  cards: T[],
): T[] {
  const seen = new Set<string>()
  return cards.filter((card) => {
    const key = card.identity.phone_number_id ? 'phone:' + card.identity.phone_number_id : 'id:' + card.id
    if (seen.has(key)) return false
    seen.add(key)
    return true
  })
}
