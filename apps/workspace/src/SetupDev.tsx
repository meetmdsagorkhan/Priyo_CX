// Increment 26 — Setup: Developer space (generic connections, functions,
// webhooks, mobile, extensions).
//
// Boundaries, shown on the page: functions are definitions only and are
// never executed; live connections are refused until qualified; webhook
// tests are dry-run validations, never live pings; the marketplace is
// a separate build — this page lists installed extensions only.
import {useEffect,useState} from 'react'
import {Plus,Trash2} from 'lucide-react'
import {api} from './types'
import type {Group,User} from './types'
import {Empty,Field,GroupPicker,Section,SetupNote,useSetupList,useWritableGroups,setupDelete} from './SetupShared'

type Named = {id: string; data: Record<string, unknown>}

export default function SetupDev({user, groups}: {user: User; groups: Group[]}) {
  const {writable, canManage} = useWritableGroups(user, groups)
  const [groupId, setGroupId] = useState(writable[0]?.id || 0)
  useEffect(() => { if (!groupId && writable[0]) setGroupId(writable[0].id) }, [groupId, writable])
  const [notice, setNotice] = useState('')
  const [error, setError] = useState('')
  const [mobile, setMobile] = useState({app_name: 'Priyo CX', deep_link_scheme: 'priyo', push_provider: 'none', android_package: '', ios_bundle_id: '', enabled: false})
  const [inbound, setInbound] = useState<{channel: string; endpoint: string; verification: string}[]>([])
  const [extensions, setExtensions] = useState<{id: string; data: Record<string, unknown>}[]>([])

  const connections = useSetupList<Named>('/desk/setup/dev/connections', groupId)
  const functions = useSetupList<Named>('/desk/setup/dev/functions', groupId)
  const webhooks = useSetupList<Named>('/desk/setup/dev/webhooks/subscriptions', groupId)

  const [connName, setConnName] = useState('')
  const [connProvider, setConnProvider] = useState('')
  const [connSecretRef, setConnSecretRef] = useState('')
  const [fnName, setFnName] = useState('')
  const [fnTrigger, setFnTrigger] = useState('manual')
  const [hookName, setHookName] = useState('')
  const [hookUrl, setHookUrl] = useState('')
  const [hookTest, setHookTest] = useState('')

  useEffect(() => {
    if (!groupId) return
    api<{app_name: string; deep_link_scheme: string; push_provider: string; android_package: string; ios_bundle_id: string; enabled: boolean}>(`/desk/setup/dev/mobile?group_id=${groupId}`)
      .then(setMobile).catch(() => undefined)
    api<{receivers: {channel: string; endpoint: string; verification: string}[]; recent_events: unknown[]}>(`/desk/setup/dev/webhooks/inbound?group_id=${groupId}`)
      .then(r => setInbound(r.receivers)).catch(() => undefined)
    api<{items: {id: string; data: Record<string, unknown>}[]}>(`/desk/setup/dev/extensions?group_id=${groupId}`)
      .then(r => setExtensions(r.items)).catch(() => undefined)
  }, [groupId])

  async function create(kind: string, body: Record<string, unknown>, reload: () => void, what: string, reset: () => void) {
    if (!canManage) return
    setError(''); setNotice('')
    try { await api(`/desk/setup/dev/${kind}`, 'POST', {group_id: groupId, ...body}); reset(); reload(); setNotice(`${what} created.`) }
    catch (err) { setError((err as Error).message) }
  }

  async function remove(kind: string, id: string, reload: () => void, what: string) {
    if (!canManage) return
    setError(''); setNotice('')
    try { await setupDelete(`/desk/setup/dev/${kind}/${id}/delete`, groupId); reload(); setNotice(`${what} removed (kept in the recycle bin).`) }
    catch (err) { setError((err as Error).message) }
  }

  if (!groupId) return <Empty message="No writable support group — a supervisor must grant access first." />
  return (
    <div className="cx-setup-page">
      <GroupPicker groups={writable} groupId={groupId} onChange={setGroupId} />
      {error ? <p className="cx-setup-error" role="alert">{error}</p> : null}
      {notice ? <p className="cx-setup-notice" role="status">{notice}</p> : null}

      <Section title="Connections" blurb="Generic third-party API connections. Channel connections live under Connections in the main app (inc-12) — this store is for other APIs. Secrets are named, never pasted.">
        {connections.loading ? <p className="cx-setup-empty">Loading…</p> : connections.items.length === 0 ? <Empty message="No generic connections yet." /> : (
          <ul className="cx-setup-list">{connections.items.map(item => (
            <li key={item.id}><strong>{String(item.data.name)}</strong><span>{String(item.data.provider)} · {String(item.data.auth_type)} · {String(item.data.status)}</span>
              <span className="cx-setup-row-actions">
                <button type="button" disabled={!canManage} onClick={async () => { try { await api(`/desk/setup/dev/connections/${item.id}/connect`, 'POST', {group_id: groupId, mode: 'test'}); connections.load(); setNotice('Connected on the test transport.') } catch (err) { setError((err as Error).message) } }}>Connect (test)</button>
                <button type="button" disabled={!canManage} onClick={() => void remove('connections', item.id, connections.load, 'Connection')} aria-label={`Delete ${String(item.data.name)}`}><Trash2 size={14} /></button>
              </span></li>))}
          </ul>)}
        <form className="cx-setup-form" onSubmit={e => { e.preventDefault(); void create('connections', {name: connName.trim(), provider: connProvider.trim(), auth_type: 'oauth2', base_url: '', scopes: [], secret_ref: connSecretRef.trim()}, connections.load, 'Connection', () => { setConnName(''); setConnProvider(''); setConnSecretRef('') }) }}>
          <Field label="Connection name"><input value={connName} disabled={!canManage} onChange={e => setConnName(e.target.value)} /></Field>
          <Field label="Provider"><input value={connProvider} disabled={!canManage} onChange={e => setConnProvider(e.target.value)} placeholder="e.g. Example CRM" /></Field>
          <Field label="Secret name" hint="Name in the operator secret store, e.g. EXAMPLE_API_KEY — never paste a secret value"><input value={connSecretRef} disabled={!canManage} onChange={e => setConnSecretRef(e.target.value)} /></Field>
          <button className="cx-setup-primary" type="submit" disabled={!canManage}><Plus size={14} /> New connection</button>
        </form>
      </Section>

      <Section title="Functions" blurb="Custom function definitions. Code is stored as text and never executed by the bridge — there is no function runtime, and test runs are refused.">
        {functions.loading ? <p className="cx-setup-empty">Loading…</p> : functions.items.length === 0 ? <Empty message="No functions yet." /> : (
          <ul className="cx-setup-list">{functions.items.map(item => (
            <li key={item.id}><strong>{String(item.data.name)}</strong><span>{String(item.data.trigger)} · v{Number(item.data.version || 1)} · {item.data.active ? 'active' : 'inactive'}</span>
              <span className="cx-setup-row-actions">
                <button type="button" disabled={!canManage} onClick={async () => { try { await api(`/desk/setup/dev/functions/${item.id}/test-run`, 'POST', {group_id: groupId}) } catch (err) { setError((err as Error).message) } }}>Test run</button>
                <button type="button" disabled={!canManage} onClick={() => void remove('functions', item.id, functions.load, 'Function')} aria-label={`Delete ${String(item.data.name)}`}><Trash2 size={14} /></button>
              </span></li>))}
          </ul>)}
        <form className="cx-setup-inline" onSubmit={e => { e.preventDefault(); void create('functions', {name: fnName.trim(), trigger: fnTrigger, description: '', code: '', active: true}, functions.load, 'Function', () => setFnName('')) }}>
          <input value={fnName} disabled={!canManage} onChange={e => setFnName(e.target.value)} placeholder="Function name" aria-label="Function name" />
          <select value={fnTrigger} disabled={!canManage} onChange={e => setFnTrigger(e.target.value)} aria-label="Trigger"><option value="manual">Manual</option><option value="ticket_created">Ticket created</option><option value="ticket_updated">Ticket updated</option><option value="scheduled">Scheduled</option></select>
          <button className="cx-setup-primary" type="submit" disabled={!canManage}><Plus size={14} /> New function</button>
        </form>
      </Section>

      <Section title="Webhooks" blurb="Outbound subscriptions and HMAC-verified inbound receivers. Tests are dry-run validations — no live ping is ever sent from here.">
        {webhooks.loading ? <p className="cx-setup-empty">Loading…</p> : webhooks.items.length === 0 ? <Empty message="No outbound subscriptions yet." /> : (
          <ul className="cx-setup-list">{webhooks.items.map(item => (
            <li key={item.id}><strong>{String(item.data.name)}</strong><span>{String(item.data.url)}</span>
              <span className="cx-setup-row-actions">
                <button type="button" disabled={!canManage} onClick={async () => { try { const res = await api<{test: string; note: string}>(`/desk/setup/dev/webhooks/subscriptions/${item.id}/test`, 'POST', {group_id: groupId}); setHookTest(`${String(item.data.name)}: ${res.test} — ${res.note}`) } catch (err) { setError((err as Error).message) } }}>Test</button>
                <button type="button" disabled={!canManage} onClick={() => void remove('webhooks/subscriptions', item.id, webhooks.load, 'Subscription')} aria-label={`Delete ${String(item.data.name)}`}><Trash2 size={14} /></button>
              </span></li>))}
          </ul>)}
        {hookTest ? <p className="cx-setup-notice" role="status">{hookTest}</p> : null}
        <form className="cx-setup-form" onSubmit={e => { e.preventDefault(); void create('webhooks/subscriptions', {name: hookName.trim(), url: hookUrl.trim(), events: ['ticket.created'], secret_ref: '', active: true}, webhooks.load, 'Webhook subscription', () => { setHookName(''); setHookUrl('') }) }}>
          <Field label="Subscription name"><input value={hookName} disabled={!canManage} onChange={e => setHookName(e.target.value)} /></Field>
          <Field label="URL" hint="https:// only"><input value={hookUrl} disabled={!canManage} onChange={e => setHookUrl(e.target.value)} placeholder="https://example.com/priyo-webhook" /></Field>
          <button className="cx-setup-primary" type="submit" disabled={!canManage}><Plus size={14} /> New subscription</button>
        </form>
        <p className="cx-setup-meta">Inbound receivers (HMAC-verified):</p>
        <ul className="cx-setup-list">{inbound.map(r => <li key={r.channel}><strong>{r.channel}</strong><span>{r.endpoint}</span><span>{r.verification}</span></li>)}</ul>
      </Section>

      <Section title="Mobile" blurb="Mobile app configuration. There is no Priyo mobile app yet — this records the config a future app would use.">
        <form className="cx-setup-form" onSubmit={async e => {
          e.preventDefault(); setError(''); setNotice('')
          try { await api('/desk/setup/dev/mobile', 'PUT', {group_id: groupId, ...mobile}); setNotice('Mobile config saved.') }
          catch (err) { setError((err as Error).message) }
        }}>
          <Field label="App name"><input value={mobile.app_name} disabled={!canManage} onChange={e => setMobile({...mobile, app_name: e.target.value})} /></Field>
          <Field label="Deep-link scheme"><input value={mobile.deep_link_scheme} disabled={!canManage} onChange={e => setMobile({...mobile, deep_link_scheme: e.target.value})} /></Field>
          <Field label="Push provider"><select value={mobile.push_provider} disabled={!canManage} onChange={e => setMobile({...mobile, push_provider: e.target.value})}><option value="none">None</option><option value="fcm">FCM (Android)</option><option value="apns">APNs (iOS)</option></select></Field>
          <Field label="Android package"><input value={mobile.android_package} disabled={!canManage} onChange={e => setMobile({...mobile, android_package: e.target.value})} /></Field>
          <Field label="iOS bundle id"><input value={mobile.ios_bundle_id} disabled={!canManage} onChange={e => setMobile({...mobile, ios_bundle_id: e.target.value})} /></Field>
          <button className="cx-setup-primary" type="submit" disabled={!canManage}>Save mobile config</button>
        </form>
        <SetupNote>Enabling the app requires a push provider first; the bridge cannot send pushes until one is configured.</SetupNote>
      </Section>

      <Section title="Extensions" blurb="Extensions already installed (the register/toggle store). Browsing and installing new extensions is the marketplace build.">
        {extensions.length === 0 ? <Empty message="No extensions installed." /> : (
          <ul className="cx-setup-list">{extensions.map(item => (
            <li key={item.id}><strong>{String((item.data as Record<string, unknown>).name || item.id)}</strong><span>{String((item.data as Record<string, unknown>).enabled ? 'enabled' : 'disabled')}</span></li>))}
          </ul>)}
      </Section>
    </div>
  )
}
