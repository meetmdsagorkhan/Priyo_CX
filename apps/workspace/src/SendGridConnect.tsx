import {formatDateTime} from './datetime'
// Setup › Channels › Email › SendGrid API (Wave 2 E2, option 4).
// Mounted by the E1 SetupChannels shell; this file owns only the
// SendGrid card + connect form. API key: masked input, vault-only,
// rotate/revoke. Not live until the test send (and inbound test, when
// enabled) passes — status comes from the server, never assumed here.
import {useCallback, useEffect, useState} from 'react'
import {EmptyState,LoadingState} from './States'
import {Copy, Mail, Plus, RefreshCw, Send, ShieldCheck, Trash2} from 'lucide-react'
import {api, ApiError} from './types'
import { Field, Section, SetupNote, Toggle} from './SetupShared'
import {deliveryLabel, healthLabel, isSendGridKey, SENDGRID_KEY_GUIDANCE, statusLabel, type EmailConnection} from './emailConnectLogic'

type Department = {id: number; name: string}
type DomainCheck = {name: string; status: string; detail: string; fix: string}

function when(value?: string | null) {
  if (!value) return '—'
  const d = new Date(value)
  return Number.isNaN(d.getTime()) ? '—' : formatDateTime(d,{labelled:true})
}

export default function SendGridConnect({departments}: {departments: Department[]}) {
  const [items, setItems] = useState<EmailConnection[] | null>(null)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [busy, setBusy] = useState(false)
  const [showForm, setShowForm] = useState(false)
  const [form, setForm] = useState({sender_email: '', sender_name: '', group_id: 0, api_key: '', domain: '', webhook_public_key: '', inbound_enabled: false})
  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({})
  const [testTo, setTestTo] = useState<Record<string, string>>({})
  const [rotateKey, setRotateKey] = useState<Record<string, string>>({})
  const [domainChecks, setDomainChecks] = useState<Record<string, DomainCheck[]>>({})

  const load = useCallback(async () => {
    const r = await api<{items: EmailConnection[]}>('/core/email/sendgrid')
    setItems(r.items)
  }, [])
  useEffect(() => { void load().catch(e => setError((e as Error).message)) }, [load])

  async function run(action: () => Promise<void>) {
    setBusy(true); setError(''); setNotice('')
    try { await action() } catch (e) {
      setError((e as Error).message)
      if (e instanceof ApiError) setFieldErrors(e.fieldErrors)
    } finally { setBusy(false) }
  }

  const set = (patch: Partial<typeof form>) => setForm({...form, ...patch})

  function create() {
    if (!isSendGridKey(form.api_key)) {
      setFieldErrors({api_key: 'That does not look like a SendGrid API key (it starts with “SG.”). ' + SENDGRID_KEY_GUIDANCE})
      return
    }
    void run(async () => {
      await api('/core/email/sendgrid', 'POST', {...form, group_id: form.group_id || departments[0]?.id})
      setForm({...form, api_key: ''}); setShowForm(false); setFieldErrors({})
      setNotice('SendGrid connection saved. It is not live yet: send a test email from its card.')
      await load()
    })
  }

  return <Section title="SendGrid API" blurb="Send email through SendGrid with an API key. Delivery, bounce and spam events come back through the event webhook; bounced, blocked and spam-report addresses are suppressed automatically.">
    {error ? <p className="cx-setup-error" role="alert">{error}</p> : null}
    {notice ? <p className="cx-setup-notice" role="status">{notice}</p> : null}
    {items === null ? <LoadingState label="Loading SendGrid connections…"/>
      : items.length === 0 ? <EmptyState compact title="No SendGrid connection yet."/>
      : <ul className="cx-setup-list">{items.map(c => <li key={c.id}>
        <strong><Mail size={14} aria-hidden="true" /> {c.identity} <small>SendGrid</small></strong>
        <span>{departments.find(d => d.id === c.group_id)?.name || 'Department not set'} · {statusLabel(c)} · {healthLabel(c)}</span>
        <span>API key: {c.has_secret ? `stored ${c.secret_hint || '••••'}` : 'not stored'} · Last event: {c.last_event ? `${c.last_event.kind.replaceAll('_', ' ')} ${when(c.last_event.at)}` : 'none yet'}</span>
        {c.last_error ? <span role="alert">{c.last_error}</span> : null}
        <details><summary>Webhook addresses (paste into SendGrid)</summary>
          <Field label="Event Webhook URL" hint="SendGrid: Settings → Mail Settings → Event Webhook. Turn on Signed Event Webhook and paste its public key when connecting; signature checking is always on here.">
            <span className="cx-setup-copy"><input readOnly value={c.event_webhook_url || ''} onFocus={e => e.target.select()} />
            <button type="button" onClick={() => void navigator.clipboard?.writeText(c.event_webhook_url || '')}><Copy size={14} />Copy</button></span>
          </Field>
          {c.inbound_webhook_url ? <Field label="Inbound Parse URL" hint="SendGrid: Settings → Inbound Parse → Add Host & URL. Mail sent to your parse host becomes a ticket.">
            <span className="cx-setup-copy"><input readOnly value={c.inbound_webhook_url} onFocus={e => e.target.select()} />
            <button type="button" onClick={() => void navigator.clipboard?.writeText(c.inbound_webhook_url || '')}><Copy size={14} />Copy</button></span>
          </Field> : null}
        </details>
        <span className="cx-setup-row-actions">
          <input type="email" aria-label="Test email recipient" placeholder="you@example.com" value={testTo[c.id] || ''} onChange={e => setTestTo({...testTo, [c.id]: e.target.value})} />
          <button type="button" disabled={busy || !testTo[c.id] || c.status === 'disconnected'} title={c.status === 'disconnected' ? 'Disconnected: reconnect first, then send a test email' : ''} onClick={() => void run(async () => {
            const r = await api<{delivery: {state: string; detail: string}}>(`/core/email/sendgrid/${c.id}/test-send`, 'POST', {to: testTo[c.id]})
            setNotice(`Test email: ${deliveryLabel(r.delivery.state)}. ${r.delivery.detail}`); await load()
          })}><Send size={14} />Send test email</button>
          <button type="button" disabled={busy} onClick={() => void run(async () => {
            const r = await api<{checks: DomainCheck[]}>(`/core/email/sendgrid/${c.id}/domain-auth`)
            setDomainChecks({...domainChecks, [c.id]: r.checks})
          })}><ShieldCheck size={14} />Check domain (SPF/DKIM)</button>
          {c.status === 'disconnected'
            ? <button type="button" disabled={busy} onClick={() => void run(async () => { await api(`/core/email/sendgrid/${c.id}/reconnect`, 'POST', {}); setNotice('Reconnect started. Send a test email to go live again.'); await load() })}><RefreshCw size={14} />Reconnect</button>
            : <button type="button" disabled={busy} onClick={() => { if (window.confirm('Disconnect SendGrid? Sending through it stops until you reconnect and pass a new test.')) void run(async () => { await api(`/core/email/sendgrid/${c.id}/disconnect`, 'POST', {}); await load() }) }}>Disconnect</button>}
        </span>
        {domainChecks[c.id] ? <ul className="cx-setup-steps">{domainChecks[c.id].map(check => <li key={check.name} className={check.status === 'pass' ? 'ok' : 'failed'}>
          {check.status === 'pass' ? '✓' : '✗'} {check.name}: {check.detail}{check.fix ? ` Fix: ${check.fix}` : ''}</li>)}</ul> : null}
        {c.suppressions.length ? <details open><summary>Suppressed addresses ({c.suppressions.length}) — never sent to</summary>
          <ul className="cx-setup-list">{c.suppressions.map(s => <li key={s.email}><strong>{s.email}</strong>
            <span>{s.reason.replaceAll('_', ' ')}{s.detail ? ` — ${s.detail}` : ''} · {when(s.at)}</span>
            <button type="button" disabled={busy} onClick={() => void run(async () => { await api(`/core/email/sendgrid/${c.id}/suppressions/${encodeURIComponent(s.email)}/unsuppress`, 'POST', {}); setNotice(`${s.email} can receive mail again.`); await load() })}>Unsuppress</button>
          </li>)}</ul></details> : null}
        {c.deliveries.length ? <details><summary>Delivery log ({c.deliveries.length})</summary>
          <ul className="cx-setup-list">{[...c.deliveries].reverse().map(d => <li key={d.id}>
            <strong>{d.to}</strong><span>{d.subject} · {deliveryLabel(d.state)} · {when(d.at)}{d.detail ? ` · ${d.detail}` : ''}</span>
          </li>)}</ul></details> : null}
        <details><summary>API key: rotate or revoke</summary>
          <Field label="New API key" hint={SENDGRID_KEY_GUIDANCE}>
            <input type="password" autoComplete="new-password" value={rotateKey[c.id] || ''} onChange={e => setRotateKey({...rotateKey, [c.id]: e.target.value})} />
          </Field>
          <span className="cx-setup-row-actions">
            <button type="button" disabled={busy || !rotateKey[c.id]} onClick={() => void run(async () => {
              await api(`/core/email/sendgrid/${c.id}/rotate`, 'POST', {api_key: rotateKey[c.id]})
              setRotateKey({...rotateKey, [c.id]: ''}); setNotice(c.status === 'disconnected' ? 'Key rotated. This connection stays disconnected until you reconnect and send a test email.' : 'Key rotated. Send a test email to go live again.'); await load()
            })}>Rotate key</button>
            <button type="button" className="cx-danger-action" disabled={busy || !c.has_secret} onClick={() => { if (window.confirm('Revoke the stored API key? Sending stops until a new key is rotated in and tested.')) void run(async () => { await api(`/core/email/sendgrid/${c.id}/revoke`, 'POST', {}); await load() }) }}><Trash2 size={14} />Revoke key</button>
          </span>
        </details>
      </li>)}</ul>}
    {showForm ? <form className="cx-setup-form" onSubmit={e => { e.preventDefault(); create() }}>
      <h4>Connect SendGrid</h4>
      <SetupNote>{SENDGRID_KEY_GUIDANCE}</SetupNote>
      <Field label="Sender email" required hint="Must be a verified sender identity or on an authenticated domain in SendGrid" error={fieldErrors.sender_email}>
        <input type="email" required value={form.sender_email} onChange={e => set({sender_email: e.target.value})} /></Field>
      <Field label="Sender name" hint="Customers see this name">
        <input maxLength={120} value={form.sender_name} onChange={e => set({sender_name: e.target.value})} /></Field>
      <Field label="Department" required hint="New tickets from inbound mail go here">
        <select value={form.group_id || departments[0]?.id || 0} onChange={e => set({group_id: Number(e.target.value)})}>
          {departments.map(d => <option key={d.id} value={d.id}>{d.name}</option>)}</select></Field>
      <Field label="SendGrid API key" required hint="Masked. Stored securely; never shown again." error={fieldErrors.api_key}>
        <input type="password" autoComplete="new-password" required value={form.api_key} onChange={e => set({api_key: e.target.value})} /></Field>
      <Field label="Sending domain" hint="For SPF/DKIM checks. Empty: the sender email domain">
        <input value={form.domain} onChange={e => set({domain: e.target.value})} placeholder="example.com" /></Field>
      <Field label="Event Webhook public key" hint="From SendGrid's Signed Event Webhook settings. Without it, delivery/bounce events are refused.">
        <input value={form.webhook_public_key} onChange={e => set({webhook_public_key: e.target.value})} /></Field>
      <Toggle checked={form.inbound_enabled} onChange={v => set({inbound_enabled: v})}
        label="Receive mail with Inbound Parse (incoming email becomes a ticket; an inbound test is then required before going live)" />
      <div className="cx-setup-row-actions">
        <button className="cx-setup-primary" type="submit" disabled={busy || !departments.length}>{busy ? 'Saving…' : 'Save connection (not live yet)'}</button>
        <button type="button" onClick={() => setShowForm(false)}>Cancel</button>
      </div>
    </form> : <div className="cx-setup-row-actions">
      <button type="button" disabled={busy || !departments.length} onClick={() => setShowForm(true)}><Plus size={14} />Connect SendGrid</button>
    </div>}
  </Section>
}
