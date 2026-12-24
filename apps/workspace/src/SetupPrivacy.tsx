// Increment 26 — Setup: Privacy & security (data subject requests, read
// receipts, audit log, attachments control, trusted domains, email
// recipients, PII anonymization, allowlist/blocklist).
//
// Already built elsewhere and linked, not rebuilt: masking & redaction,
// SSO / MFA / session policy (admin_security.py) and erasure execution
// (privacy.py). A DSR of type erasure links to that erasure request.
import {useEffect,useState} from 'react'
import {EmptyState,LoadingState} from './States'
import {Plus, Trash2} from 'lucide-react'
import {api} from './types'
import {label, text, presentDateTime} from './present'
import type {Group,User} from './types'
import OutboundGuardTerms from './OutboundGuardTerms'
import {Field,GroupPicker,InlineField,Section,SetupNote,Toggle,useSetupList,useWritableGroups,setupDelete,ListError} from './SetupShared'

type Named = {id: string; data: Record<string, unknown>}

const DSR_STATUSES = ['received', 'in_review', 'approved', 'executed', 'rejected']

export default function SetupPrivacy({user, groups}: {user: User; groups: Group[]}) {
  const {writable, canManage} = useWritableGroups(user, groups)
  const [groupId, setGroupId] = useState(writable[0]?.id || 0)
  useEffect(() => { if (!groupId && writable[0]) setGroupId(writable[0].id) }, [groupId, writable])
  const [notice, setNotice] = useState('')
  const [error, setError] = useState('')
  const [readReceipts, setReadReceipts] = useState({email: true, whatsapp: true, messenger: false, sms: false, show_in_timeline: true})
  const [attachments, setAttachments] = useState({max_size_mb: 10, allowed_extensions: [] as string[], blocked_extensions: ['exe', 'bat', 'scr'], scan_required: true, quarantine_on_fail: true})
  const [auditLog, setAuditLog] = useState<{id: string; action: string; label?: string; category?: string; actor_id: number; created_at: string}[]>([])
  const [auditFilter, setAuditFilter] = useState<'changes'|'presence'|'all'>('changes')
  const [auditLoading, setAuditLoading] = useState(true)

  const dsr = useSetupList<Named>('/desk/setup/privacy/dsr', groupId)
  const trusted = useSetupList<Named>('/desk/setup/privacy/trusted-domains', groupId)
  const recipients = useSetupList<Named>('/desk/setup/privacy/email-recipients', groupId)
  const allowBlock = useSetupList<Named>('/desk/setup/privacy/allow-block', groupId)

  const [dsrType, setDsrType] = useState('access')
  const [dsrCustomerId, setDsrCustomerId] = useState('')
  const [dsrRequestedBy, setDsrRequestedBy] = useState('')
  const [dsrReason, setDsrReason] = useState('')
  const [domain, setDomain] = useState('')
  const [recipientPattern, setRecipientPattern] = useState('')
  const [recipientList, setRecipientList] = useState('allow')
  const [allowValue, setAllowValue] = useState('')
  const [allowKind, setAllowKind] = useState('email')
  const [allowType, setAllowType] = useState('block')
  const [anonCustomerIds, setAnonCustomerIds] = useState('')
  const [anonJobs, setAnonJobs] = useState<Named[]>([])

  useEffect(() => {
    if (!groupId) return
    api<Record<string, unknown>>(`/desk/setup/privacy/read-receipts?group_id=${groupId}`)
      .then(r => setReadReceipts(prev => ({...prev, ...(r as typeof readReceipts)}))).catch(() => undefined)
    api<Record<string, unknown>>(`/desk/setup/privacy/attachments-control?group_id=${groupId}`)
      .then(r => setAttachments(prev => ({...prev, ...(r as typeof attachments), allowed_extensions: (r.allowed_extensions as string[]) || [], blocked_extensions: (r.blocked_extensions as string[]) || []}))).catch(() => undefined)
    setAuditLoading(true)
    api<{items: {id: string; action: string; label?: string; category?: string; actor_id: number; created_at: string}[]}>(`/desk/setup/privacy/audit-log?group_id=${groupId}&include_presence=true&limit=100`)
      .then(r => setAuditLog(r.items)).catch(err => setError((err as Error).message)).finally(() => setAuditLoading(false))
    api<{jobs: Named[]}>(`/desk/setup/privacy/anonymization?group_id=${groupId}`)
      .then(r => setAnonJobs(r.jobs)).catch(() => undefined)
  }, [groupId])

  async function create(kind: string, body: Record<string, unknown>, reload: () => void, what: string, reset: () => void) {
    if (!canManage) return
    setError(''); setNotice('')
    try { await api(`/desk/setup/privacy/${kind}`, 'POST', {group_id: groupId, ...body}); reset(); reload(); setNotice(`${what} created.`) }
    catch (err) { setError((err as Error).message) }
  }

  async function remove(kind: string, id: string, reload: () => void, what: string) {
    if (!canManage) return
    setError(''); setNotice('')
    try { await setupDelete(`/desk/setup/privacy/${kind}/${id}/delete`, groupId); reload(); setNotice(`${what} removed (kept in the recycle bin).`) }
    catch (err) { setError((err as Error).message) }
  }

  if (!groupId) return <EmptyState compact title="No writable support group — a supervisor must grant access first."/>
  return (
    <div className="cx-setup-page">
      <GroupPicker groups={writable} groupId={groupId} onChange={setGroupId} />
      {error ? <p className="cx-setup-error" role="alert">{error}</p> : null}
      {notice ? <p className="cx-setup-notice" role="status">{notice}</p> : null}
      <SetupNote>Masking and redaction, single sign-on, two-step sign-in and session rules are managed in their own admin pages. An erasure request here links to the erasure carried out for that customer.</SetupNote>

      <Section title="Data subject requests" blurb="Access, correction, portability and erasure requests. Due 30 days after receipt.">
        {dsr.loading ? <LoadingState>Loading…</LoadingState> : dsr.error ? <ListError error={dsr.error} onRetry={() => void dsr.load()} /> : dsr.items.length === 0 ? <EmptyState compact title="No data subject requests yet."/> : (
          <ul className="cx-setup-list">{dsr.items.map(item => (
            <li key={item.id}><strong>{label(item.data.type)} request</strong><span>{label(item.data.status)}{item.data.days_left !== undefined && item.data.days_left !== null ? ` · ${Number(item.data.days_left)} ${Number(item.data.days_left) === 1 ? 'day' : 'days'} left` : ''}</span>
              <span className="cx-setup-row-actions">
                <select disabled={!canManage} value={String(item.data.status)} aria-label={`Move ${label(item.data.type)} request to a new status`} onChange={async e => {
                  setError('')
                  try { await api(`/desk/setup/privacy/dsr/${item.id}/transition`, 'POST', {group_id: groupId, status: e.target.value, note: ''}); dsr.load(); setNotice('Request moved.') }
                  catch (err) { setError((err as Error).message) }
                }}>{DSR_STATUSES.map(s => <option key={s} value={s}>{label(s)}</option>)}</select>
                <button type="button" disabled={!canManage} onClick={() => void remove('dsr', item.id, dsr.load, 'Request')} aria-label="Delete request"><Trash2 size={14} /></button>
              </span></li>))}
          </ul>)}
        <form className="cx-setup-form" onSubmit={e => { e.preventDefault(); void create('dsr', {type: dsrType, customer_id: Number(dsrCustomerId), requested_by: dsrRequestedBy.trim(), reason: dsrReason.trim(), linked_erasure_request_id: ''}, dsr.load, 'Data subject request', () => { setDsrCustomerId(''); setDsrRequestedBy(''); setDsrReason('') }) }}>
          <Field label="Type" required><select value={dsrType} disabled={!canManage} onChange={e => setDsrType(e.target.value)}><option value="access">Access</option><option value="rectification">Correction</option><option value="portability">Portability</option><option value="erasure">Erasure</option></select></Field>
          <Field label="Customer number" required hint="The customer number shown on their profile"><input type="number" min={1} value={dsrCustomerId} disabled={!canManage} onChange={e => setDsrCustomerId(e.target.value)} /></Field>
          <Field label="Requested by" required><input value={dsrRequestedBy} disabled={!canManage} onChange={e => setDsrRequestedBy(e.target.value)} placeholder="Customer name or email" /></Field>
          <Field label="Reason"><textarea rows={2} value={dsrReason} disabled={!canManage} onChange={e => setDsrReason(e.target.value)} /></Field>
          <button className="cx-setup-primary" type="submit" disabled={!canManage}><Plus size={14} /> New request</button>
        </form>
      </Section>

      <OutboundGuardTerms canManage={user.manager} />

      <Section title="Read receipts" blurb="Which channels report delivery and reads. Status is reconciled per message and shown in the ticket timeline.">
        <form className="cx-setup-form" onSubmit={async e => {
          e.preventDefault(); setError(''); setNotice('')
          try { await api('/desk/setup/privacy/read-receipts', 'PUT', {group_id: groupId, ...readReceipts}); setNotice('Read receipts saved.') }
          catch (err) { setError((err as Error).message) }
        }}>
          <Toggle checked={readReceipts.email} disabled={!canManage} onChange={v => setReadReceipts({...readReceipts, email: v})} label="Email" />
          <Toggle checked={readReceipts.whatsapp} disabled={!canManage} onChange={v => setReadReceipts({...readReceipts, whatsapp: v})} label="WhatsApp" />
          <Toggle checked={readReceipts.messenger} disabled={!canManage} onChange={v => setReadReceipts({...readReceipts, messenger: v})} label="Messenger" />
          <Toggle checked={readReceipts.sms} disabled={!canManage} onChange={v => setReadReceipts({...readReceipts, sms: v})} label="SMS" />
          <Toggle checked={readReceipts.show_in_timeline} disabled={!canManage} onChange={v => setReadReceipts({...readReceipts, show_in_timeline: v})} label="Show in the ticket timeline" />
          <button className="cx-setup-primary" type="submit" disabled={!canManage}>Save read receipts</button>
        </form>
      </Section>

      <Section title="Audit log" blurb="Who did what, and when. Presence changes are grouped separately so they do not bury real changes.">
        <div className="cx-setup-row-actions" role="group" aria-label="Audit log filter">
          {([['changes','Changes'],['presence','Presence'],['all','All']] as const).map(([key,text]) => (
            <button key={key} type="button" className={auditFilter===key?'cx-setup-primary':''} aria-pressed={auditFilter===key} onClick={() => setAuditFilter(key)}>{text}</button>))}
        </div>
        {auditLoading ? <LoadingState>Loading…</LoadingState> : (() => {
          const shown = auditLog.filter(e => auditFilter==='all' || (auditFilter==='presence') === (e.category==='presence'))
          const presenceCount = auditLog.filter(e => e.category==='presence').length
          return shown.length === 0 ? <EmptyState compact title={auditFilter==='presence' ? 'No presence changes recorded.' : 'No audit entries yet.'}/> : (<>
          {auditFilter==='changes' && presenceCount > 0 ? <EmptyState compact>{presenceCount} presence change{presenceCount===1?'':'s'} grouped under Presence.</EmptyState> : null}
          <ul className="cx-setup-list">{shown.slice(0, 20).map(entry => (
            <li key={entry.id}><strong>{entry.label || label(entry.action)}</strong><span>By a team member</span><span>{presentDateTime(entry.created_at)}</span></li>))}
          </ul></>)
        })()}
      </Section>

      <Section title="Attachments control" preview blurb="Size limits and allowed or blocked file types. Preview — saving here records the policy; attachment scanning does not use it yet.">
        <form className="cx-setup-form" onSubmit={async e => {
          e.preventDefault(); setError(''); setNotice('')
          try { await api('/desk/setup/privacy/attachments-control', 'PUT', {group_id: groupId, ...attachments}); setNotice('Attachments control saved.') }
          catch (err) { setError((err as Error).message) }
        }}>
          <Field label="Max size (MB)"><input type="number" min={1} max={100} value={attachments.max_size_mb} disabled={!canManage} onChange={e => setAttachments({...attachments, max_size_mb: Number(e.target.value)})} /></Field>
          <Field label="Blocked extensions" hint="Comma-separated, e.g. exe, bat, scr"><input value={attachments.blocked_extensions.join(', ')} disabled={!canManage} onChange={e => setAttachments({...attachments, blocked_extensions: e.target.value.split(',').map(s => s.trim()).filter(Boolean)})} /></Field>
          <Toggle checked={attachments.scan_required} disabled={!canManage} onChange={v => setAttachments({...attachments, scan_required: v})} label="Scan every attachment before release" />
          <Toggle checked={attachments.quarantine_on_fail} disabled={!canManage} onChange={v => setAttachments({...attachments, quarantine_on_fail: v})} label="Quarantine files that fail the scan" />
          <button className="cx-setup-primary" type="submit" disabled={!canManage}>Save attachments control</button>
        </form>
      </Section>

      <Section title="Trusted domains" blurb="Domains the widget, portal and API may be embedded on.">
        {trusted.loading ? <LoadingState>Loading…</LoadingState> : trusted.error ? <ListError error={trusted.error} onRetry={() => void trusted.load()} /> : trusted.items.length === 0 ? <EmptyState compact title="No trusted domains yet."/> : (
          <ul className="cx-setup-list">{trusted.items.map(item => (
            <li key={item.id}><strong>{text(item.data.domain)}</strong><span>{label(item.data.purpose)}</span>
              <span className="cx-setup-row-actions"><button type="button" disabled={!canManage} onClick={() => void remove('trusted-domains', item.id, trusted.load, 'Domain')} aria-label={`Delete ${text(item.data.domain)}`}><Trash2 size={14} /></button></span></li>))}
          </ul>)}
        <form className="cx-setup-inline" onSubmit={e => { e.preventDefault(); void create('trusted-domains', {domain: domain.trim(), purpose: 'widget', active: true}, trusted.load, 'Trusted domain', () => setDomain('')) }}>
          <InlineField label="Domain" required><input required value={domain} disabled={!canManage} onChange={e => setDomain(e.target.value)} placeholder="e.g. support.example.com" /></InlineField>
          <button className="cx-setup-primary" type="submit" disabled={!canManage}><Plus size={14} /> Trust domain</button>
        </form>
      </Section>

      <Section title="Email recipients" blurb="Which addresses and domains outbound mail may go to. Use an address, an @domain, or a bare domain.">
        {recipients.loading ? <LoadingState>Loading…</LoadingState> : recipients.error ? <ListError error={recipients.error} onRetry={() => void recipients.load()} /> : recipients.items.length === 0 ? <EmptyState compact title="No email recipient rules yet."/> : (
          <ul className="cx-setup-list">{recipients.items.map(item => (
            <li key={item.id}><strong>{text(item.data.pattern)}</strong><span>{label(item.data.list)} · {label(item.data.scope)}</span>
              <span className="cx-setup-row-actions"><button type="button" disabled={!canManage} onClick={() => void remove('email-recipients', item.id, recipients.load, 'Recipient rule')} aria-label={`Delete ${text(item.data.pattern)}`}><Trash2 size={14} /></button></span></li>))}
          </ul>)}
        <form className="cx-setup-inline" onSubmit={e => { e.preventDefault(); void create('email-recipients', {pattern: recipientPattern.trim(), list: recipientList, scope: 'outbound', reason: '', active: true}, recipients.load, 'Recipient rule', () => setRecipientPattern('')) }}>
          <InlineField label="Email address or domain" required><input required value={recipientPattern} disabled={!canManage} onChange={e => setRecipientPattern(e.target.value)} placeholder="name@example.com or @example.com" /></InlineField>
          <InlineField label="List"><select value={recipientList} disabled={!canManage} onChange={e => setRecipientList(e.target.value)}><option value="allow">Allow</option><option value="block">Block</option></select></InlineField>
          <button className="cx-setup-primary" type="submit" disabled={!canManage}><Plus size={14} /> New rule</button>
        </form>
      </Section>

      <Section title="PII anonymization" blurb="Anonymization policy and bulk jobs for stored customer data. Each customer is anonymized through the erasure process.">
        {anonJobs.length === 0 ? <EmptyState compact title="No anonymization jobs yet."/> : (
          <ul className="cx-setup-list">{anonJobs.map(item => (
            <li key={item.id}><strong>Anonymize {((item.data.customer_ids as number[]) || []).length} {((item.data.customer_ids as number[]) || []).length === 1 ? 'customer' : 'customers'}</strong><span>{label(item.data.status)}</span></li>))}
          </ul>)}
        <form className="cx-setup-inline" onSubmit={async e => {
          e.preventDefault(); setError(''); setNotice('')
          const ids = anonCustomerIds.split(',').map(s => Number(s.trim())).filter(n => Number.isInteger(n) && n > 0)
          if (!ids.length) { setError('Enter at least one customer number, separated by commas.'); return }
          try { await api('/desk/setup/privacy/anonymization/jobs', 'POST', {group_id: groupId, customer_ids: ids}); setAnonCustomerIds(''); setNotice('Anonymization job recorded.'); } catch (err) { setError((err as Error).message) }
        }}>
          <InlineField label="Customer numbers" required><input required value={anonCustomerIds} disabled={!canManage} onChange={e => setAnonCustomerIds(e.target.value)} placeholder="e.g. 12, 34" /></InlineField>
          <button className="cx-setup-primary" type="submit" disabled={!canManage}><Plus size={14} /> New job</button>
        </form>
      </Section>

      <Section title="Allowlist & blocklist" blurb="Global allow and block entries for email addresses, domains, IPs and users.">
        {allowBlock.loading ? <LoadingState>Loading…</LoadingState> : allowBlock.error ? <ListError error={allowBlock.error} onRetry={() => void allowBlock.load()} /> : allowBlock.items.length === 0 ? <EmptyState compact title="No allowlist or blocklist entries yet."/> : (
          <ul className="cx-setup-list">{allowBlock.items.map(item => (
            <li key={item.id}><strong>{text(item.data.value)}</strong><span>{label(item.data.type)} · {label(item.data.kind)}</span>
              <span className="cx-setup-row-actions"><button type="button" disabled={!canManage} onClick={() => void remove('allow-block', item.id, allowBlock.load, 'Entry')} aria-label={`Delete ${text(item.data.value)}`}><Trash2 size={14} /></button></span></li>))}
          </ul>)}
        <form className="cx-setup-inline" onSubmit={e => { e.preventDefault(); void create('allow-block', {type: allowType, kind: allowKind, value: allowValue.trim(), reason: '', active: true}, allowBlock.load, 'Entry', () => setAllowValue('')) }}>
          <InlineField label="Value" required><input required value={allowValue} disabled={!canManage} onChange={e => setAllowValue(e.target.value)} placeholder="Email, domain, IP address or user" /></InlineField>
          <InlineField label="Kind"><select value={allowKind} disabled={!canManage} onChange={e => setAllowKind(e.target.value)}><option value="email">Email</option><option value="domain">Domain</option><option value="ip">IP address</option><option value="user">User</option></select></InlineField>
          <InlineField label="Allow or block"><select value={allowType} disabled={!canManage} onChange={e => setAllowType(e.target.value)}><option value="block">Block</option><option value="allow">Allow</option></select></InlineField>
          <button className="cx-setup-primary" type="submit" disabled={!canManage}><Plus size={14} /> New entry</button>
        </form>
      </Section>
    </div>
  )
}
