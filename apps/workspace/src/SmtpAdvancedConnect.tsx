import {formatDateTime} from './datetime'
// Setup › Channels › Email › Custom SMTP (Advanced) (Wave 2 E2, option 5).
// Advanced only — Google/Microsoft/forwarding/SendGrid come first.
// Test connection runs BEFORE save (the server also refuses to save
// settings that fail the handshake). Password masked, vault-only.
import {useCallback, useEffect, useState} from 'react'
import {EmptyState,LoadingState} from './States'
import {Mail, Plus, RefreshCw, RotateCcw, Send, Trash2} from 'lucide-react'
import {api, ApiError} from './types'
import { Field, Section, SetupNote} from './SetupShared'
import {deliveryLabel, healthLabel, smtpFieldErrors, statusLabel, type EmailConnection} from './emailConnectLogic'

type Department = {id: number; name: string}

function when(value?: string | null) {
  if (!value) return '—'
  const d = new Date(value)
  return Number.isNaN(d.getTime()) ? '—' : formatDateTime(d,{labelled:true})
}

const EMPTY = {sender_email: '', sender_name: '', group_id: 0, host: '', port: 587, security: 'starttls', username: '', password: ''}

export default function SmtpAdvancedConnect({departments}: {departments: Department[]}) {
  const [items, setItems] = useState<EmailConnection[] | null>(null)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [busy, setBusy] = useState(false)
  const [form, setForm] = useState<typeof EMPTY | null>(null)
  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({})
  const [tested, setTested] = useState(false)
  const [testTo, setTestTo] = useState<Record<string, string>>({})
  const [rotatePw, setRotatePw] = useState<Record<string, string>>({})

  const load = useCallback(async () => {
    const r = await api<{items: EmailConnection[]}>('/core/email/smtp-advanced')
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

  const set = (patch: Partial<typeof EMPTY>) => { if (form) { setForm({...form, ...patch}); setTested(false) } }
  const payload = () => form && {...form, group_id: form.group_id || departments[0]?.id, password: form.password || null}

  function testBeforeSave() {
    if (!form) return
    const errors = smtpFieldErrors(form)
    setFieldErrors(errors)
    if (Object.keys(errors).length) { setError('Fix the highlighted fields, then test again.'); return }
    void run(async () => {
      const r = await api<{ok: boolean; message: string; field_errors: Record<string, string>}>('/core/email/smtp-advanced/check', 'POST', payload())
      setFieldErrors(r.field_errors); setTested(r.ok)
      if (r.ok) setNotice(r.message + ' You can save now.')
      else setError(r.message)
    })
  }

  function create() {
    void run(async () => {
      await api('/core/email/smtp-advanced', 'POST', payload())
      setForm(null); setTested(false); setFieldErrors({})
      setNotice('Custom SMTP connection saved. It is not live yet: send a test email from its card.')
      await load()
    })
  }

  return <Section title="Custom SMTP (Advanced)" blurb="Advanced: send through your own SMTP server. Prefer Connect with Google/Microsoft, a forwarding address, or SendGrid — use this only when none of those fit. The connection is tested before anything is saved.">
    {error ? <p className="cx-setup-error" role="alert">{error}</p> : null}
    {notice ? <p className="cx-setup-notice" role="status">{notice}</p> : null}
    {items === null ? <LoadingState label="Loading custom SMTP connections…"/>
      : items.length === 0 ? <EmptyState compact title="No custom SMTP connection. That is fine for most setups."/>
      : <ul className="cx-setup-list">{items.map(c => <li key={c.id}>
        <strong><Mail size={14} aria-hidden="true" /> {c.identity} <small>Custom SMTP (Advanced)</small></strong>
        <span>{String(c.settings.host)}:{String(c.settings.port)} · {String(c.settings.security).toUpperCase()} · {statusLabel(c)} · {healthLabel(c)}</span>
        <span>Password: {c.has_secret ? `stored ${c.secret_hint || '••••'}` : 'not stored'} · Last event: {c.last_event ? `${c.last_event.kind.replaceAll('_', ' ')} ${when(c.last_event.at)}` : 'none yet'}
          {c.retry.count ? ` · Failed ${c.retry.count}×, retry after ${when(c.retry.next_retry_at)}` : ''}</span>
        {c.last_error ? <span role="alert">{c.last_error}</span> : null}
        <span className="cx-setup-row-actions">
          <button type="button" disabled={busy} onClick={() => void run(async () => {
            const r = await api<{ok: boolean; message: string}>(`/core/email/smtp-advanced/${c.id}/check`, 'POST', {})
            if (r.ok) setNotice(r.message); else setError(r.message)
            await load()
          })}><RefreshCw size={14} />Test connection</button>
          <input type="email" aria-label="Test email recipient" placeholder="you@example.com" value={testTo[c.id] || ''} onChange={e => setTestTo({...testTo, [c.id]: e.target.value})} />
          <button type="button" disabled={busy || !testTo[c.id] || c.status === 'disconnected'} title={c.status === 'disconnected' ? 'Disconnected: reconnect first, then send a test email' : ''} onClick={() => void run(async () => {
            const r = await api<{delivery: {state: string; detail: string}}>(`/core/email/smtp-advanced/${c.id}/test-send`, 'POST', {to: testTo[c.id]})
            setNotice(`Test email: ${deliveryLabel(r.delivery.state)}. ${r.delivery.detail}`); await load()
          })}><Send size={14} />Send test email</button>
          {c.retry.count ? <button type="button" disabled={busy || !testTo[c.id]} onClick={() => void run(async () => {
            const r = await api<{delivery: {state: string; detail: string}}>(`/core/email/smtp-advanced/${c.id}/retry-test`, 'POST', {to: testTo[c.id]})
            setNotice(`Retry: ${deliveryLabel(r.delivery.state)}. ${r.delivery.detail}`); await load()
          })}><RotateCcw size={14} />Retry</button> : null}
          {c.status === 'disconnected'
            ? <button type="button" disabled={busy} onClick={() => void run(async () => { await api(`/core/email/smtp-advanced/${c.id}/reconnect`, 'POST', {}); setNotice('Reconnect started. Test the connection and send a test email to go live again.'); await load() })}><RefreshCw size={14} />Reconnect</button>
            : <button type="button" disabled={busy} onClick={() => { if (window.confirm('Disconnect this SMTP server? Sending through it stops until you reconnect and pass a new test.')) void run(async () => { await api(`/core/email/smtp-advanced/${c.id}/disconnect`, 'POST', {}); await load() }) }}>Disconnect</button>}
        </span>
        {c.deliveries.length ? <details><summary>Delivery log ({c.deliveries.length})</summary>
          <ul className="cx-setup-list">{[...c.deliveries].reverse().map(d => <li key={d.id}>
            <strong>{d.to}</strong><span>{d.subject} · {deliveryLabel(d.state)} · {when(d.at)}{d.detail ? ` · ${d.detail}` : ''}</span>
          </li>)}</ul></details> : null}
        <details><summary>Password: rotate or revoke</summary>
          <Field label="New SMTP password" hint="Masked. Stored securely; never shown again. The new password is tested against the server before anything is saved; a wrong password changes nothing. Rotating returns the connection to not-live until a test send passes, and never un-disconnects a disconnected connection.">
            <input type="password" autoComplete="new-password" value={rotatePw[c.id] || ''} onChange={e => setRotatePw({...rotatePw, [c.id]: e.target.value})} />
          </Field>
          <span className="cx-setup-row-actions">
            <button type="button" disabled={busy || !rotatePw[c.id]} onClick={() => void run(async () => {
              await api(`/core/email/smtp-advanced/${c.id}/rotate`, 'POST', {password: rotatePw[c.id]})
              setRotatePw({...rotatePw, [c.id]: ''}); setNotice(c.status === 'disconnected' ? 'Password tested and rotated. This connection stays disconnected until you reconnect and send a test email.' : 'Password tested and rotated. Send a test email to go live again.'); await load()
            })}>Rotate password</button>
            <button type="button" className="cx-danger-action" disabled={busy || !c.has_secret} onClick={() => { if (window.confirm('Revoke the stored password? Sending stops until a new password is rotated in and tested.')) void run(async () => { await api(`/core/email/smtp-advanced/${c.id}/revoke`, 'POST', {}); await load() }) }}><Trash2 size={14} />Revoke password</button>
          </span>
        </details>
      </li>)}</ul>}
    {form ? <form className="cx-setup-form" onSubmit={e => { e.preventDefault(); create() }}>
      <h4>Add custom SMTP (Advanced)</h4>
      <SetupNote>Test the connection first — nothing is saved until the server accepts the sign-in. The password is stored securely and never shown again.</SetupNote>
      <Field label="Sender email" required hint="The From address customers see" error={fieldErrors.sender_email}>
        <input type="email" required value={form.sender_email} onChange={e => set({sender_email: e.target.value})} /></Field>
      <Field label="Sender name"><input maxLength={120} value={form.sender_name} onChange={e => set({sender_name: e.target.value})} /></Field>
      <Field label="Department" required>
        <select value={form.group_id || departments[0]?.id || 0} onChange={e => set({group_id: Number(e.target.value)})}>
          {departments.map(d => <option key={d.id} value={d.id}>{d.name}</option>)}</select></Field>
      <Field label="SMTP host" required hint="For example smtp.example.com" error={fieldErrors.host}>
        <input required value={form.host} onChange={e => set({host: e.target.value})} /></Field>
      <Field label="Port" required hint="587 for STARTTLS, 465 for SSL/TLS" error={fieldErrors.port}>
        <input type="number" min={1} max={65535} required value={form.port} onChange={e => set({port: Number(e.target.value)})} /></Field>
      <Field label="Encryption" required error={fieldErrors.security}>
        <select value={form.security} onChange={e => set({security: e.target.value})}>
          <option value="starttls">STARTTLS (usually port 587)</option>
          <option value="ssl">SSL/TLS (usually port 465)</option>
          <option value="none">No encryption (local test server only)</option>
        </select></Field>
      <Field label="Username" hint="Empty only for a server that needs no sign-in" error={fieldErrors.username}>
        <input value={form.username} onChange={e => set({username: e.target.value})} /></Field>
      <Field label="Password" hint="Masked. Some providers need an app password." error={fieldErrors.password}>
        <input type="password" autoComplete="new-password" value={form.password} onChange={e => set({password: e.target.value})} /></Field>
      <div className="cx-setup-row-actions">
        <button type="button" disabled={busy} onClick={testBeforeSave}>Test connection</button>
        <button className="cx-setup-primary" type="submit" disabled={busy || !departments.length || !tested}
          title={tested ? '' : 'Test the connection first'}>{busy ? 'Saving…' : 'Save connection (not live yet)'}</button>
        <button type="button" onClick={() => setForm(null)}>Cancel</button>
      </div>
      {!tested ? <SetupNote>“Save” unlocks after a successful test connection with these exact settings. Changing any field means testing again.</SetupNote> : null}
    </form> : <div className="cx-setup-row-actions">
      <button type="button" disabled={busy || !departments.length} onClick={() => setForm({...EMPTY, group_id: departments[0]?.id || 0})}><Plus size={14} />Add custom SMTP (Advanced)</button>
    </div>}
  </Section>
}
