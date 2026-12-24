// Increment 26 — Setup: Developer space (generic connections, functions,
// webhooks, mobile, extensions).
//
// Boundaries, shown on the page: functions are definitions only and are
// never executed; live connections are refused until qualified; outgoing
// webhooks are sent by the worker when switched on (round 2.9); the marketplace is
// a separate build — this page lists installed extensions only.
import {useEffect,useState} from 'react'
import {EmptyState,LoadingState} from './States'
import {Plus,Trash2} from 'lucide-react'
import {api} from './types'
import {label, text} from './present'
import type {Group,User} from './types'
import WebhooksAdmin from './WebhooksAdmin'
import {Field,GroupPicker,InlineField,Section,SetupNote,useSetupList,useWritableGroups,setupDelete,ListError} from './SetupShared'

type Named = {id: string; data: Record<string, unknown>}

export default function SetupDev({user, groups}: {user: User; groups: Group[]}) {
  const {writable, canManage} = useWritableGroups(user, groups)
  const [groupId, setGroupId] = useState(writable[0]?.id || 0)
  useEffect(() => { if (!groupId && writable[0]) setGroupId(writable[0].id) }, [groupId, writable])
  const [notice, setNotice] = useState('')
  const [error, setError] = useState('')
  const [mobile, setMobile] = useState({app_name: 'Priyo Helpdesk', deep_link_scheme: 'priyo', push_provider: 'none', android_package: '', ios_bundle_id: '', enabled: false})
  const [inbound, setInbound] = useState<{channel: string; endpoint: string; verification: string}[]>([])
  const [extensions, setExtensions] = useState<{id: string; data: Record<string, unknown>}[]>([])

  const connections = useSetupList<Named>('/desk/setup/dev/connections', groupId)
  const functions = useSetupList<Named>('/desk/setup/dev/functions', groupId)

  const [connName, setConnName] = useState('')
  const [connProvider, setConnProvider] = useState('')
  const [connSecretRef, setConnSecretRef] = useState('')
  const [fnName, setFnName] = useState('')
  const [fnTrigger, setFnTrigger] = useState('manual')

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

  if (!groupId) return <EmptyState compact title="No writable support group — a supervisor must grant access first."/>
  return (
    <div className="cx-setup-page">
      <GroupPicker groups={writable} groupId={groupId} onChange={setGroupId} />
      {error ? <p className="cx-setup-error" role="alert">{error}</p> : null}
      {notice ? <p className="cx-setup-notice" role="status">{notice}</p> : null}

      <Section title="Connections" preview blurb="Third-party API connections in test mode. Channel connections are in Setup › Channels; this list is for other services. Secrets are referenced by name, never pasted here.">
        {connections.loading ? <LoadingState>Loading…</LoadingState> : connections.error ? <ListError error={connections.error} onRetry={() => void connections.load()} /> : connections.items.length === 0 ? <EmptyState compact title="No generic connections yet."/> : (
          <ul className="cx-setup-list">{connections.items.map(item => (
            <li key={item.id}><strong>{text(item.data.name)}</strong><span>{text(item.data.provider)} · {label(item.data.auth_type)} · {label(item.data.status)}</span>
              <span className="cx-setup-row-actions">
                <button type="button" disabled={!canManage} onClick={async () => { try { await api(`/desk/setup/dev/connections/${item.id}/connect`, 'POST', {group_id: groupId, mode: 'test'}); connections.load(); setNotice('Connected in test mode.') } catch (err) { setError((err as Error).message) } }}>Connect (test)</button>
                <button type="button" disabled={!canManage} onClick={() => void remove('connections', item.id, connections.load, 'Connection')} aria-label={`Delete ${text(item.data.name)}`}><Trash2 size={14} /></button>
              </span></li>))}
          </ul>)}
        <form className="cx-setup-form" onSubmit={e => { e.preventDefault(); void create('connections', {name: connName.trim(), provider: connProvider.trim(), auth_type: 'oauth2', base_url: '', scopes: [], secret_ref: connSecretRef.trim()}, connections.load, 'Connection', () => { setConnName(''); setConnProvider(''); setConnSecretRef('') }) }}>
          <Field label="Connection name" required><input value={connName} disabled={!canManage} onChange={e => setConnName(e.target.value)} /></Field>
          <Field label="Provider" required><input value={connProvider} disabled={!canManage} onChange={e => setConnProvider(e.target.value)} placeholder="e.g. Example CRM" /></Field>
          <Field label="Secret name" hint="The name of the stored secret — never paste the secret value itself"><input value={connSecretRef} disabled={!canManage} onChange={e => setConnSecretRef(e.target.value)} /></Field>
          <button className="cx-setup-primary" type="submit" disabled={!canManage}><Plus size={14} /> New connection</button>
        </form>
      </Section>

      <Section title="Functions" preview blurb="Custom function definitions. They are stored only and do not run yet.">
        {functions.loading ? <LoadingState>Loading…</LoadingState> : functions.error ? <ListError error={functions.error} onRetry={() => void functions.load()} /> : functions.items.length === 0 ? <EmptyState compact title="No functions yet."/> : (
          <ul className="cx-setup-list">{functions.items.map(item => (
            <li key={item.id}><strong>{text(item.data.name)}</strong><span>{label(item.data.trigger)} · version {Number(item.data.version || 1)} · {item.data.active ? 'Active' : 'Inactive'}</span>
              <span className="cx-setup-row-actions">
                <button type="button" disabled={!canManage} onClick={() => void remove('functions', item.id, functions.load, 'Function')} aria-label={`Delete ${text(item.data.name)}`}><Trash2 size={14} /></button>
              </span></li>))}
          </ul>)}
        <form className="cx-setup-inline" onSubmit={e => { e.preventDefault(); void create('functions', {name: fnName.trim(), trigger: fnTrigger, description: '', code: '', active: true}, functions.load, 'Function', () => setFnName('')) }}>
          <InlineField label="Function name" required><input required value={fnName} disabled={!canManage} onChange={e => setFnName(e.target.value)} /></InlineField>
          <InlineField label="Runs when"><select value={fnTrigger} disabled={!canManage} onChange={e => setFnTrigger(e.target.value)}><option value="manual">Manual</option><option value="ticket_created">Ticket created</option><option value="ticket_updated">Ticket updated</option><option value="scheduled">Scheduled</option></select></InlineField>
          <button className="cx-setup-primary" type="submit" disabled={!canManage}><Plus size={14} /> New function</button>
        </form>
      </Section>

      <Section title="Webhooks" blurb="Outgoing: Priyo sends ticket, customer, service-level and knowledge events to your systems. Incoming: messenger receivers.">
        <WebhooksAdmin groupId={groupId} canManage={canManage} />
        <p className="cx-setup-meta">Incoming receivers:</p>
        <ul className="cx-setup-list">{inbound.map(r => <li key={r.channel}><strong>{label(r.channel)}</strong><span>{label(r.verification, 'Verification not set')}</span></li>)}</ul>
      </Section>

      <Section title="Mobile" preview blurb="Mobile app configuration. There is no Priyo mobile app yet — this records the settings a future app would use.">
        <form className="cx-setup-form" onSubmit={async e => {
          e.preventDefault(); setError(''); setNotice('')
          try { await api('/desk/setup/dev/mobile', 'PUT', {group_id: groupId, ...mobile}); setNotice('Mobile config saved.') }
          catch (err) { setError((err as Error).message) }
        }}>
          <Field label="App name" required><input value={mobile.app_name} disabled={!canManage} onChange={e => setMobile({...mobile, app_name: e.target.value})} /></Field>
          <Field label="Deep-link scheme"><input value={mobile.deep_link_scheme} disabled={!canManage} onChange={e => setMobile({...mobile, deep_link_scheme: e.target.value})} /></Field>
          <Field label="Push provider"><select value={mobile.push_provider} disabled={!canManage} onChange={e => setMobile({...mobile, push_provider: e.target.value})}><option value="none">None</option><option value="fcm">FCM (Android)</option><option value="apns">APNs (iOS)</option></select></Field>
          <Field label="Android package"><input value={mobile.android_package} disabled={!canManage} onChange={e => setMobile({...mobile, android_package: e.target.value})} /></Field>
          <Field label="iOS bundle identifier"><input value={mobile.ios_bundle_id} disabled={!canManage} onChange={e => setMobile({...mobile, ios_bundle_id: e.target.value})} /></Field>
          <button className="cx-setup-primary" type="submit" disabled={!canManage}>Save mobile config</button>
        </form>
        <SetupNote>Set up a push notification provider first; the helpdesk cannot send push notifications until one is configured.</SetupNote>
      </Section>

      <Section title="Extensions" preview blurb="Extensions you have chosen in the Marketplace. Nothing is connected to a live service yet.">
        {extensions.length === 0 ? <EmptyState compact title="No extensions installed."/> : (
          <ul className="cx-setup-list">{extensions.map(item => (
            <li key={item.id}><strong>{text((item.data as Record<string, unknown>).name, 'Extension')}</strong><span>{(item.data as Record<string, unknown>).enabled ? 'On' : 'Off'}</span></li>))}
          </ul>)}
      </Section>
    </div>
  )
}
