// Channel platform contract (Wave 2, E1) — shared by Setup › Channels and
// the per-provider connect panels (E2 SendGrid/SMTP, E3 WhatsApp,
// E4 Messenger/Instagram). One card per connection; a connection is not
// live until its inbound and outbound tests pass. Secrets are never in
// these types: the server stores them encrypted and never returns them.
import type {ComponentType} from 'react'

export type ChannelKind = 'google'|'microsoft'|'forwarding'|'sendgrid'|'smtp'|'whatsapp'|'messenger'|'instagram'
export type ChannelStatus = 'connected'|'degraded'|'disconnected'|'not_live'
export type ChannelHealth = 'ok'|'degraded'|'down'|'unknown'

export type ChannelConnection = {
  id: string
  kind: ChannelKind
  status: ChannelStatus
  identity: string // account / Page / number the admin recognises
  group_id: number
  connected_by: number|null
  connected_at: string|null
  last_event_at: string|null
  last_error: {code: string; message: string; fix: string}|null // plain language + fix action
  health: ChannelHealth
  test: {inbound: boolean; outbound: boolean; inbound_at: string|null; outbound_at: string|null}
  meta: Record<string, unknown> // non-secret provider facts (forwarding address, last sync, watch expiry…)
  live: boolean
}

export type ChannelDepartment = {id: number; name: string; active: boolean; email_address: string}

/** What every provider connect panel receives. Panels own their connect
 * flow (OAuth popup, Embedded Signup, API-key form…); the platform owns
 * the cards, Test / Reconnect / Disconnect, and honest live status.
 * Call onChanged() after connecting so the cards reload. */
export type ChannelConnectPanelProps = {
  departments: ChannelDepartment[]
  onChanged: () => void
}

export type ChannelConnectPanel = {
  kind: ChannelKind
  label: string
  blurb: string
  component: ComponentType<ChannelConnectPanelProps>
}

export const STATUS_LABEL: Record<ChannelStatus, string> = {
  connected: 'Live',
  degraded: 'Live, with a problem',
  disconnected: 'Disconnected',
  not_live: 'Not live yet',
}

export function statusHint(c: ChannelConnection): string {
  if (c.status === 'connected') return 'Inbound and outbound tests passed.'
  if (c.status === 'degraded') return c.last_error?.fix || 'Use Reconnect, then send a test message.'
  if (c.status === 'disconnected') return 'Tokens revoked and webhooks unsubscribed. Reconnect to use it again.'
  if (c.meta?.watch_status === 'not_configured')
    return 'Not live: new-mail alerts are not switched on yet, so new mail will not arrive by itself. An administrator sets BRIDGE_GOOGLE_PUBSUB_TOPIC, then use Reconnect.'
  const missing = [!c.test.outbound && 'send a test message', !c.test.inbound && 'receive a test reply'].filter(Boolean)
  return 'To go live: ' + missing.join(' and ') + '.'
}
