import {formatDateTime} from './datetime'
// Setup › Channels › WhatsApp (Wave 2, E3). Primary path is Meta Embedded
// Signup: "Connect WhatsApp" opens Meta's popup, the admin types zero IDs
// and zero tokens, and the server exchanges the one-time code, stores the
// token in the encrypted vault, registers the number (skipped for
// coexistence) and subscribes to webhooks. The manual ID/token form is
// demoted to Advanced only, masked and test-first.
//
// A connection is honestly "Not live yet" until an inbound test message and
// an outbound test template have both passed; only then can it switch on.
// Integration: E1's SetupChannels shell renders <WhatsAppConnect
// departments={...}/> in place of the generic WhatsApp manual form, and
// <WhatsAppWindowBanner ticketId={...}/> above the thread composer.
import { useCallback, useEffect, useRef, useState } from 'react'
import {EmptyState,LoadingState} from './States'
import { MessageCircle, Plus, RefreshCw, Send, Unplug } from 'lucide-react'
import { api } from './types'
import {  Field, Section, SetupNote } from './SetupShared'
import {
  dedupeWhatsAppCards,
  embeddedSignupLoginOptions,
  fieldErrorsOf,
  isFacebookOrigin,
  nextSteps,
  parseSessionInfo,
  plainApiError,
  statusLabel,
  templateStatusLabel,
  windowCountdownText,
  type SessionInfo,
  type WhatsAppCard,
  type WhatsAppConfig,
} from './whatsappConnectModel'

type Department = { id: number; name: string }
type Step = { step: string; ok: boolean; detail: string }

declare global {
  interface Window {
    FB?: {
      init: (options: Record<string, unknown>) => void
      login: (
        callback: (response: { authResponse?: { code?: string } | null; status?: string }) => void,
        options: Record<string, unknown>,
      ) => void
    }
    fbAsyncInit?: () => void
  }
}

let sdkPromise: Promise<void> | null = null
function loadFacebookSdk(appId: string, version: string): Promise<void> {
  if (window.FB) return Promise.resolve()
  if (!sdkPromise) {
    sdkPromise = new Promise((resolve, reject) => {
      window.fbAsyncInit = () => {
        window.FB?.init({ appId, autoLogAppEvents: true, xfbml: true, version })
        resolve()
      }
      const script = document.createElement('script')
      script.src = 'https://connect.facebook.net/en_US/sdk.js'
      script.async = true
      script.defer = true
      script.crossOrigin = 'anonymous'
      script.onerror = () => {
        sdkPromise = null
        reject(new Error('Meta sign-up could not load. Check the internet connection and any ad blocker, then try again.'))
      }
      document.body.appendChild(script)
    })
  }
  return sdkPromise
}

function when(value: string | null) {
  if (!value) return '—'
  const d = new Date(value)
  return Number.isNaN(d.getTime()) ? '—' : formatDateTime(d,{labelled:true})
}

function Steps({ steps }: { steps: Step[] }) {
  if (!steps.length) return null
  return (
    <ul className="cx-setup-steps">
      {steps.map((s) => (
        <li key={s.step} className={s.ok ? 'ok' : 'failed'}>
          {s.ok ? '✓' : '✗'} {s.step}
          {s.detail ? ' — ' + s.detail : ''}
        </li>
      ))}
    </ul>
  )
}

function ConnectionCard({
  card,
  busy,
  onAction,
}: {
  card: WhatsAppCard
  busy: boolean
  onAction: (action: string, card: WhatsAppCard, extra?: Record<string, unknown>) => void
}) {
  const [testTo, setTestTo] = useState('')
  const [confirmDisconnect, setConfirmDisconnect] = useState(false)
  const [showTemplates, setShowTemplates] = useState(false)
  const steps = nextSteps(card)
  return (
    <li>
      <strong>
        <MessageCircle size={14} aria-hidden="true" /> {card.name}{' '}
        <small>
          {statusLabel(card)}
          {card.connection_kind === 'manual_advanced' ? ' · Advanced (manual) connection' : ''}
          {card.identity.coexistence ? ' · Coexistence' : ''}
        </small>
      </strong>
      <span>
        {card.identity.display_phone_number || 'Number not reported yet'}
        {card.identity.verified_name ? ' · ' + card.identity.verified_name : ''} · last message{' '}
        {when(card.last_event_at)}
      </span>
      <span role="status">{card.health_reason}</span>
      {card.quality_words ? <span>Quality: {card.quality_words}</span> : null}
      {card.messaging_limit_words ? <span>Messaging limit: {card.messaging_limit_words}</span> : null}
      {card.coexistence_note ? <span>{card.coexistence_note}</span> : null}
      {card.last_error ? <span role="alert">{card.last_error}</span> : null}
      {steps.length ? (
        <ol className="cx-setup-steps">
          {steps.map((s) => (
            <li key={s}>{s}</li>
          ))}
        </ol>
      ) : null}
      {!card.tests.outbound && card.status !== 'disconnected' ? (
        <Field
          label="Outbound test — send the test template to"
          hint="A WhatsApp number you control, with country code. This is the only number you type."
        >
          <span className="cx-setup-copy">
            <input
              inputMode="tel"
              placeholder="+8801…"
              value={testTo}
              onChange={(e) => setTestTo(e.target.value)}
            />
            <button
              type="button"
              disabled={busy || !testTo.trim()}
              onClick={() => onAction('test-outbound', card, { to: testTo.trim() })}
            >
              <Send size={14} /> Send test
            </button>
          </span>
        </Field>
      ) : null}
      {showTemplates ? (
        card.templates.length ? (
          <ul className="cx-setup-list">
            {card.templates.map((t) => (
              <li key={t.name + t.language}>
                <strong>{t.name}</strong>
                <span>
                  {templateStatusLabel(t.status)} · {t.category?.toLowerCase()} · {t.language}
                </span>
              </li>
            ))}
          </ul>
        ) : (
          <EmptyState compact title="No templates synced yet. Use Test connection to sync them from Meta."/>
        )
      ) : null}
      <span className="cx-setup-row-actions">
        <button type="button" disabled={busy} onClick={() => onAction('test-connection', card)}>
          <RefreshCw size={14} /> Test connection
        </button>
        <button type="button" disabled={busy} onClick={() => setShowTemplates((v) => !v)}>
          {showTemplates ? 'Hide templates' : `Templates (${card.templates.length})`}
        </button>
        {card.status !== 'live' && card.status !== 'disconnected' ? (
          <button
            type="button"
            className="cx-setup-primary"
            disabled={busy || !card.can_activate}
            title={card.can_activate ? undefined : 'Finish the inbound and outbound tests first'}
            onClick={() => onAction('activate', card)}
          >
            Switch on (go live)
          </button>
        ) : null}
        {card.status === 'disconnected' ? (
          <button type="button" disabled={busy} onClick={() => onAction('reconnect', card)}>
            Reconnect WhatsApp
          </button>
        ) : confirmDisconnect ? (
          <>
            <span role="alert">
              Disconnect {card.name}? Webhooks unsubscribe, the saved token is removed here, and messages stop
              flowing. History stays.
            </span>
            <button
              type="button"
              className="cx-danger-action"
              disabled={busy}
              onClick={() => onAction('disconnect', card)}
            >
              Yes, disconnect
            </button>
            <button type="button" disabled={busy} onClick={() => setConfirmDisconnect(false)}>
              Keep connected
            </button>
          </>
        ) : (
          <button
            type="button"
            className="cx-danger-action"
            disabled={busy}
            onClick={() => setConfirmDisconnect(true)}
          >
            <Unplug size={14} /> Disconnect
          </button>
        )}
      </span>
    </li>
  )
}

function AdvancedForm({
  departments,
  busy,
  onDone,
}: {
  departments: Department[]
  busy: boolean
  onDone: () => void
}) {
  const [form, setForm] = useState({
    name: '',
    group_id: departments[0]?.id ?? 0,
    phone_number_id: '',
    business_account_id: '',
    access_token: '',
    app_secret: '',
  })
  const [errors, setErrors] = useState<Record<string, string>>({})
  const [notice, setNotice] = useState('')
  const [error, setError] = useState('')
  const set = (patch: Partial<typeof form>) => setForm({ ...form, ...patch })

  async function call(path: string) {
    setError('')
    setNotice('')
    setErrors({})
    try {
      const result = await api<{ ok?: boolean; detail?: string; field_errors?: Record<string, string> }>(
        path,
        'POST',
        form,
      )
      if (result.field_errors && Object.keys(result.field_errors).length) {
        setErrors(result.field_errors)
        setError('Fix the highlighted fields.')
        return
      }
      if (path.endsWith('/test')) {
        setNotice(result.ok ? 'Test connection worked: ' + result.detail : 'Test connection failed: ' + result.detail)
      } else {
        setForm({ ...form, access_token: '', app_secret: '' })
        onDone()
      }
    } catch (e) {
      setErrors(fieldErrorsOf(e))
      setError(plainApiError(e))
    }
  }

  return (
    <form
      className="cx-setup-form"
      onSubmit={(e) => {
        e.preventDefault()
        void call('/core/whatsapp/advanced/connect')
      }}
    >
      <SetupNote>
        Advanced only: for a number already set up by hand in Meta. Prefer “Connect WhatsApp” above —
        it needs no IDs or tokens. Secrets are stored encrypted and never shown again.
      </SetupNote>
      {error ? (
        <p className="cx-setup-error" role="alert">
          {error}
        </p>
      ) : null}
      {notice ? (
        <p className="cx-setup-notice" role="status">
          {notice}
        </p>
      ) : null}
      <Field label="Name" hint="Shown to agents">
        <input maxLength={120} value={form.name} onChange={(e) => set({ name: e.target.value })} />
      </Field>
      <Field label="Department" required hint="New conversations go here">
        <select value={form.group_id} onChange={(e) => set({ group_id: Number(e.target.value) })}>
          {departments.map((d) => (
            <option key={d.id} value={d.id}>
              {d.name}
            </option>
          ))}
        </select>
      </Field>
      <Field label="Phone number ID" required error={errors.phone_number_id}>
        <input
          inputMode="numeric"
          value={form.phone_number_id}
          onChange={(e) => set({ phone_number_id: e.target.value })}
        />
      </Field>
      <Field label="WhatsApp Business Account ID" required error={errors.business_account_id}>
        <input
          inputMode="numeric"
          value={form.business_account_id}
          onChange={(e) => set({ business_account_id: e.target.value })}
        />
      </Field>
      <Field label="Access token" required error={errors.access_token} hint="Stored securely; never shown again.">
        <input
          type="password"
          autoComplete="new-password"
          value={form.access_token}
          onChange={(e) => set({ access_token: e.target.value })}
        />
      </Field>
      <Field label="App secret" error={errors.app_secret} hint="Proves webhooks come from Meta. Stored securely; never shown again.">
        <input
          type="password"
          autoComplete="new-password"
          value={form.app_secret}
          onChange={(e) => set({ app_secret: e.target.value })}
        />
      </Field>
      <div className="cx-setup-row-actions">
        <button type="button" disabled={busy || !form.group_id} onClick={() => void call('/core/whatsapp/advanced/test')}>
          Test connection
        </button>
        <button className="cx-setup-primary" type="submit" disabled={busy || !form.group_id}>
          Save advanced connection (not live yet)
        </button>
      </div>
    </form>
  )
}

export default function WhatsAppConnect({ departments }: { departments: Department[] }) {
  const [config, setConfig] = useState<WhatsAppConfig | null>(null)
  const [cards, setCards] = useState<WhatsAppCard[] | null>(null)
  const [groupId, setGroupId] = useState(0)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [steps, setSteps] = useState<Step[]>([])
  const sessionInfo = useRef<SessionInfo | null>(null)

  const load = useCallback(async () => {
    const [cfg, list] = await Promise.all([
      api<WhatsAppConfig>('/core/whatsapp/config'),
      api<{ items: WhatsAppCard[] }>('/core/whatsapp/connections'),
    ])
    setConfig(cfg)
    setCards(dedupeWhatsAppCards(list.items))
  }, [])

  useEffect(() => {
    load().catch((e) => setError(plainApiError(e)))
  }, [load])
  useEffect(() => {
    if (!groupId && departments[0]) setGroupId(departments[0].id)
  }, [departments, groupId])

  // Meta's popup posts session info (WABA / phone number ids) to this window.
  useEffect(() => {
    const listener = (event: MessageEvent) => {
      if (!isFacebookOrigin(event.origin)) return
      const info = parseSessionInfo(event.data)
      if (info) sessionInfo.current = info
    }
    window.addEventListener('message', listener)
    return () => window.removeEventListener('message', listener)
  }, [])

  const run = useCallback(
    async (action: () => Promise<void>) => {
      setBusy(true)
      setError('')
      setNotice('')
      try {
        await action()
      } catch (e) {
        setError(plainApiError(e))
      } finally {
        setBusy(false)
      }
    },
    [],
  )

  const connect = useCallback(
    (coexistence: boolean, reconnectCard?: WhatsAppCard) =>
      run(async () => {
        if (!config?.configured || !config.app_id || !config.config_id)
          throw new Error('WhatsApp sign-up is not set up on this server yet.')
        if (!groupId && !reconnectCard) throw new Error('Add a department first: new WhatsApp conversations go there.')
        setSteps([])
        sessionInfo.current = null
        await loadFacebookSdk(config.app_id, config.graph_version)
        const code = await new Promise<string>((resolve, reject) => {
          window.FB?.login(
            (response) => {
              const value = response.authResponse?.code
              if (value) resolve(value)
              else
                reject(
                  new Error(
                    'Meta sign-up was closed before finishing. Nothing was connected; try again when ready.',
                  ),
                )
            },
            embeddedSignupLoginOptions(config.config_id as string, coexistence),
          )
        })
        const result = await api<{ connection: WhatsAppCard; steps: Step[]; next: string }>(
          '/core/whatsapp/embedded-signup',
          'POST',
          {
            code,
            group_id: reconnectCard?.group_id ?? groupId,
            account_id: reconnectCard?.id ?? null,
            waba_id: (sessionInfo.current as SessionInfo | null)?.waba_id ?? null,
            phone_number_id: (sessionInfo.current as SessionInfo | null)?.phone_number_id ?? null,
            coexistence,
          },
        )
        setSteps(result.steps)
        setNotice(result.next)
        await load()
      }),
    [config, groupId, load, run],
  )

  const onAction = useCallback(
    (action: string, card: WhatsAppCard, extra?: Record<string, unknown>) => {
      if (action === 'reconnect') {
        void connect(card.identity.coexistence, card)
        return
      }
      void run(async () => {
        const result = await api<{ steps?: Step[]; detail?: string }>(
          `/core/whatsapp/${card.id}/${action}`,
          'POST',
          extra ?? {},
        )
        if (result.steps) setSteps(result.steps)
        if (result.detail) setNotice(result.detail)
        await load()
      })
    },
    [connect, load, run],
  )

  return (
    <Section
      title="WhatsApp"
      blurb="Connect a WhatsApp number with Meta sign-up — no IDs or tokens to type. A number goes live only after an inbound and an outbound test pass."
    >
      {error ? (
        <p className="cx-setup-error" role="alert">
          {error}
        </p>
      ) : null}
      {notice ? (
        <p className="cx-setup-notice" role="status">
          {notice}
        </p>
      ) : null}
      <Steps steps={steps} />
      {config === null || cards === null ? (
        <LoadingState label="Loading WhatsApp…"/>
      ) : (
        <>
          {!config.configured ? (
            <SetupNote>
              WhatsApp sign-up is not set up on this server yet, so “Connect WhatsApp” cannot run. An
              administrator must create Priyo's Meta app and set {config.missing.join(', ')} on the
              server (see .env.example). The Advanced manual form below still works for a number set
              up by hand.
            </SetupNote>
          ) : null}
          {!config.secret_key_configured ? (
            <SetupNote>
              Secret storage is not switched on for this workspace yet, so the WhatsApp token cannot be
              saved. Ask an administrator to switch it on.
            </SetupNote>
          ) : null}
          {cards.length ? (
            <ul className="cx-setup-list">
              {cards.map((card) => (
                <ConnectionCard key={card.id} card={card} busy={busy} onAction={onAction} />
              ))}
            </ul>
          ) : (
            <EmptyState compact title="No WhatsApp number connected yet."/>
          )}
          <Field label="Department for new conversations" required>
            <select value={groupId} onChange={(e) => setGroupId(Number(e.target.value))}>
              {departments.map((d) => (
                <option key={d.id} value={d.id}>
                  {d.name}
                </option>
              ))}
            </select>
          </Field>
          <div className="cx-setup-row-actions">
            <button
              type="button"
              className="cx-setup-primary"
              disabled={busy || !config.configured || !groupId}
              onClick={() => void connect(false)}
            >
              <Plus size={14} /> Connect WhatsApp
            </button>
            <button
              type="button"
              disabled={busy || !config.configured || !groupId}
              onClick={() => void connect(true)}
            >
              Connect an existing WhatsApp Business app number
            </button>
          </div>
          <SetupNote>
            The second option is coexistence: the number keeps working in the WhatsApp Business app and
            messages appear here too. Meta may ask for business verification and App Review advanced
            access before real customer numbers can connect — that approval is Meta's, not something
            this screen can grant.
          </SetupNote>
          <details>
            <summary>Advanced: connect with IDs and a token by hand</summary>
            <AdvancedForm departments={departments} busy={busy} onDone={() => void load()} />
          </details>
        </>
      )}
    </Section>
  )
}

/** Thread banner: 24h window countdown, or the template path when closed. */
export function WhatsAppWindowBanner({ ticketId }: { ticketId: number }) {
  const [state, setState] = useState<{
    open: boolean
    seconds_remaining: number
    approved_templates: { name: string; language: string }[]
  } | null>(null)
  useEffect(() => {
    let cancelled = false
    const load = () =>
      api<typeof state>(`/core/whatsapp/conversations/${ticketId}/window`)
        .then((r) => {
          if (!cancelled) setState(r)
        })
        .catch(() => undefined)
    void load()
    const timer = setInterval(load, 60_000)
    return () => {
      cancelled = true
      clearInterval(timer)
    }
  }, [ticketId])
  if (!state) return null
  return (
    <p className="cx-setup-note" role="status">
      <MessageCircle size={14} aria-hidden="true" />{' '}
      <span>
        {windowCountdownText(state.seconds_remaining)}
        {!state.open && state.approved_templates.length
          ? ` Approved templates: ${state.approved_templates.map((t) => t.name).join(', ')}.`
          : ''}
        {!state.open && !state.approved_templates.length
          ? ' No approved template is synced yet — sync templates on the WhatsApp connection card.'
          : ''}
      </span>
    </p>
  )
}

/** Template picker for the thread: shown when the 24h window is closed
 * (the only way to write first). Queued is not delivered — receipts land
 * in the thread. */
export function WhatsAppTemplatePicker({ ticketId, onSent }: { ticketId: number; onSent?: () => void }) {
  const [state, setState] = useState<{
    open: boolean
    approved_templates: { name: string; language: string }[]
  } | null>(null)
  const [choice, setChoice] = useState('')
  const [parameters, setParameters] = useState('')
  const [busy, setBusy] = useState(false)
  const [notice, setNotice] = useState('')
  const [error, setError] = useState('')
  useEffect(() => {
    let cancelled = false
    api<typeof state>(`/core/whatsapp/conversations/${ticketId}/window`)
      .then((r) => {
        if (!cancelled) {
          setState(r)
          if (r && r.approved_templates.length) setChoice(r.approved_templates[0].name)
        }
      })
      .catch(() => undefined)
    return () => {
      cancelled = true
    }
  }, [ticketId])
  if (!state || state.open) return null
  const template = state.approved_templates.find((t) => t.name === choice)
  return (
    <div className="cx-setup-note" role="group" aria-label="Send a WhatsApp template">
      <span>
        Outside the 24-hour window, WhatsApp only allows an approved template message.
      </span>
      {state.approved_templates.length ? (
        <>
          <label>
            Template{' '}
            <select value={choice} onChange={(e) => setChoice(e.target.value)} disabled={busy}>
              {state.approved_templates.map((t) => (
                <option key={t.name + ':' + t.language} value={t.name}>
                  {t.name} ({t.language})
                </option>
              ))}
            </select>
          </label>
          <label>
            Values for {'{{1}}'}, {'{{2}}'}… (comma separated, if the template needs them){' '}
            <input value={parameters} onChange={(e) => setParameters(e.target.value)} disabled={busy} />
          </label>
          <button
            type="button"
            className="desk-secondary"
            disabled={busy || !template}
            onClick={() => {
              if (!template) return
              setBusy(true)
              setError('')
              setNotice('')
              void api<{ detail: string }>('/core/whatsapp/send-template', 'POST', {
                ticket_id: ticketId,
                template_name: template.name,
                language: template.language,
                parameters: parameters.split(',').map((v) => v.trim()).filter(Boolean),
              })
                .then((r) => {
                  setNotice(r.detail)
                  onSent?.()
                })
                .catch((e) => setError(plainApiError(e)))
                .finally(() => setBusy(false))
            }}
          >
            <Send size={14} /> {busy ? 'Queueing…' : 'Send template'}
          </button>
        </>
      ) : (
        <span>No approved template is synced yet — sync templates on the WhatsApp connection card in Setup › Channels.</span>
      )}
      {notice ? <span role="status">{notice}</span> : null}
      {error ? <span role="alert">{error}</span> : null}
    </div>
  )
}
