// Increment 26 — Setup: Data administration (sandbox, backup, migration,
// bulk action log, exports, recycle bin).
//
// Honest limits, shown on the page: sandbox is a request record (no
// second environment); migration jobs are preview-only; export jobs are
// manifests, not files; backup verification records an operator-run result.
import {useCallback,useEffect,useState} from 'react'
import {EmptyState,LoadingState} from './States'
import {Plus,RotateCcw,Trash2} from 'lucide-react'
import {api} from './types'
import {label, text, presentDateTime} from './present'
import type {Group,User} from './types'
import {GroupPicker,InlineField,Section,SetupNote,useSetupList,useWritableGroups,setupDelete,ListError} from './SetupShared'

type Named = {id: string; data: Record<string, unknown>}

export default function SetupData({user, groups}: {user: User; groups: Group[]}) {
  const {writable, canManage} = useWritableGroups(user, groups)
  const [groupId, setGroupId] = useState(writable[0]?.id || 0)
  useEffect(() => { if (!groupId && writable[0]) setGroupId(writable[0].id) }, [groupId, writable])
  const [notice, setNotice] = useState('')
  const [error, setError] = useState('')
  const [sandbox, setSandbox] = useState<{status: string; last_refresh: string | null; note: string}>({status: 'not_created', last_refresh: null, note: ''})
  const [drill, setDrill] = useState<{status: string; last_run: string | null; outcome: string}>({status: 'not_run', last_run: null, outcome: 'No restore drill has been completed.'})
  const [bulkLog, setBulkLog] = useState<{id: string; action: string; actor_id: number; created_at: string}[]>([])

  const backups = useSetupList<Named>('/desk/setup/data/backups', groupId)
  const mappings = useSetupList<Named>('/desk/setup/data/migration/mappings', groupId)
  const migJobs = useSetupList<Named>('/desk/setup/data/migration/jobs', groupId)
  const exportsList = useSetupList<Named>('/desk/setup/data/exports', groupId)
  const [binItems, setBinItems] = useState<{id: string; kind: string; name: string}[]>([])
  const [binLoading, setBinLoading] = useState(true)
  const loadBin = useCallback(async () => {
    if (!groupId) return
    setBinLoading(true)
    try {
      const res = await api<{items: {id: string; kind: string; name: string}[]}>(`/desk/setup/data/recycle-bin?group_id=${groupId}`)
      setBinItems(res.items)
    } catch (e) { setError((e as Error).message) } finally { setBinLoading(false) }
  }, [groupId])
  useEffect(() => { void loadBin() }, [loadBin])

  const [backupName, setBackupName] = useState('')
  const [backupKind, setBackupKind] = useState('full')
  const [backupFreq, setBackupFreq] = useState('weekly')
  const [mappingName, setMappingName] = useState('')
  const [mappingSource, setMappingSource] = useState('zendesk')
  const [mappingObject, setMappingObject] = useState('tickets')
  const [jobName, setJobName] = useState('')
  const [jobMappingId, setJobMappingId] = useState('')
  const [exportName, setExportName] = useState('')
  const [exportObject, setExportObject] = useState('tickets')

  const loadSingletons = useCallback(async () => {
    if (!groupId) return
    try {
      const [s, d, b] = await Promise.all([
        api<{status: string; last_refresh: string | null; note: string}>(`/desk/setup/data/sandbox?group_id=${groupId}`),
        api<{status: string; last_run: string | null; outcome: string}>(`/desk/setup/data/backups/restore-drill?group_id=${groupId}`),
        api<{items: {id: string; action: string; actor_id: number; created_at: string}[]}>(`/desk/setup/data/bulk-action-log?group_id=${groupId}`),
      ])
      setSandbox(s); setDrill(d); setBulkLog(b.items)
    } catch (e) { setError((e as Error).message) }
  }, [groupId])
  useEffect(() => { void loadSingletons() }, [loadSingletons])

  async function create(kind: string, body: Record<string, unknown>, reload: () => void, what: string, reset: () => void) {
    if (!canManage) return
    setError(''); setNotice('')
    try { await api(`/desk/setup/data/${kind}`, 'POST', {group_id: groupId, ...body}); reset(); reload(); setNotice(`${what} created.`) }
    catch (err) { setError((err as Error).message) }
  }

  async function remove(kind: string, id: string, reload: () => void, what: string) {
    if (!canManage) return
    setError(''); setNotice('')
    try { await setupDelete(`/desk/setup/data/${kind}/${id}/delete`, groupId); reload(); setNotice(`${what} removed (kept in the recycle bin).`) }
    catch (err) { setError((err as Error).message) }
  }

  if (!groupId) return <EmptyState compact title="No writable support group — a supervisor must grant access first."/>
  return (
    <div className="cx-setup-page">
      <GroupPicker groups={writable} groupId={groupId} onChange={setGroupId} />
      {error ? <p className="cx-setup-error" role="alert">{error}</p> : null}
      {notice ? <p className="cx-setup-notice" role="status">{notice}</p> : null}

      <Section title="Sandbox" preview blurb="A sandbox is a copy of the workspace to try changes in. There is no second environment yet, so this records your request.">
        <SetupNote>{sandbox.note || 'Preview — not live. Your request is recorded here; a sandbox copy is not created automatically.'}</SetupNote>
        <p className="cx-setup-meta">Status: <strong>{label(sandbox.status)}</strong>{sandbox.last_refresh ? ` · last request ${presentDateTime(sandbox.last_refresh)}` : ''}</p>
        <div className="cx-setup-row-actions">
          <button type="button" disabled={!canManage} onClick={async () => { try { await api(`/desk/setup/data/sandbox/refresh?group_id=${groupId}`, 'POST', {}); loadSingletons(); setNotice('Sandbox refresh requested.') } catch (err) { setError((err as Error).message) } }}>Request refresh</button>
          <button type="button" disabled={!canManage} onClick={async () => { try { await api(`/desk/setup/data/sandbox/reset?group_id=${groupId}`, 'POST', {}); loadSingletons(); setNotice('Sandbox reset requested.') } catch (err) { setError((err as Error).message) } }}>Request reset</button>
        </div>
      </Section>

      <Section title="Data backup" blurb="Backup schedules and verification records. Backups run automatically each night; this page records schedules and results.">
        {backups.loading ? <LoadingState>Loading…</LoadingState> : backups.error ? <ListError error={backups.error} onRetry={() => void backups.load()} /> : backups.items.length === 0 ? <EmptyState compact title="No backup schedules yet."/> : (
          <ul className="cx-setup-list">{backups.items.map(item => (
            <li key={item.id}><strong>{text(item.data.name)}</strong><span>{label(item.data.kind)} · {label(item.data.frequency)} · {label(item.data.status)}</span>
              <span className="cx-setup-row-actions">
                <button type="button" disabled={!canManage} onClick={async () => { try { await api(`/desk/setup/data/backups/${item.id}/verify`, 'POST', {group_id: groupId, verified: true, checksum: ''}); backups.load(); setNotice('Verification recorded.') } catch (err) { setError((err as Error).message) } }}>Record verify</button>
                <button type="button" disabled={!canManage} onClick={() => void remove('backups', item.id, backups.load, 'Backup schedule')} aria-label={`Delete ${text(item.data.name)}`}><Trash2 size={14} /></button>
              </span></li>))}
          </ul>)}
        <form className="cx-setup-inline" onSubmit={e => { e.preventDefault(); void create('backups', {name: backupName.trim(), kind: backupKind, frequency: backupFreq}, backups.load, 'Backup schedule', () => setBackupName('')) }}>
          <InlineField label="Backup name" required><input required value={backupName} disabled={!canManage} onChange={e => setBackupName(e.target.value)} /></InlineField>
          <InlineField label="Backup kind"><select value={backupKind} disabled={!canManage} onChange={e => setBackupKind(e.target.value)}><option value="full">Full</option><option value="incremental">Incremental</option></select></InlineField>
          <InlineField label="Frequency"><select value={backupFreq} disabled={!canManage} onChange={e => setBackupFreq(e.target.value)}><option value="daily">Daily</option><option value="weekly">Weekly</option><option value="monthly">Monthly</option></select></InlineField>
          <button className="cx-setup-primary" type="submit" disabled={!canManage}><Plus size={14} /> New backup</button>
        </form>
        <p className="cx-setup-meta">Restore drill: <strong>{label(drill.status)}</strong> — {drill.outcome}{drill.last_run ? ` (${presentDateTime(drill.last_run)})` : ''}</p>
        <div className="cx-setup-row-actions">
          <button type="button" disabled={!canManage} onClick={async () => { try { await api('/desk/setup/data/backups/restore-drill', 'POST', {group_id: groupId, outcome: 'passed', notes: ''}); loadSingletons(); setNotice('Restore drill recorded as passed.') } catch (err) { setError((err as Error).message) } }}>Record drill passed</button>
          <button type="button" disabled={!canManage} onClick={async () => { try { await api('/desk/setup/data/backups/restore-drill', 'POST', {group_id: groupId, outcome: 'failed', notes: ''}); loadSingletons(); setNotice('Restore drill recorded as failed.') } catch (err) { setError((err as Error).message) } }}>Record drill failed</button>
        </div>
      </Section>

      <Section title="Migration" preview blurb="Move data in from another help desk. Mapping profiles translate source fields to Priyo fields; trial jobs check the mapping only — nothing is imported.">
        {mappings.loading ? <LoadingState>Loading…</LoadingState> : mappings.error ? <ListError error={mappings.error} onRetry={() => void mappings.load()} /> : mappings.items.length === 0 ? <EmptyState compact title="No mapping profiles yet."/> : (
          <ul className="cx-setup-list">{mappings.items.map(item => (
            <li key={item.id}><strong>{text(item.data.name)}</strong><span>{label(item.data.source)} → {label(item.data.object)}</span>
              <span className="cx-setup-row-actions"><button type="button" disabled={!canManage} onClick={() => void remove('migration/mappings', item.id, mappings.load, 'Mapping')} aria-label={`Delete ${text(item.data.name)}`}><Trash2 size={14} /></button></span></li>))}
          </ul>)}
        <form className="cx-setup-inline" onSubmit={e => { e.preventDefault(); void create('migration/mappings', {name: mappingName.trim(), source: mappingSource, object: mappingObject, field_map: {}}, mappings.load, 'Mapping profile', () => setMappingName('')) }}>
          <InlineField label="Mapping name" required><input required value={mappingName} disabled={!canManage} onChange={e => setMappingName(e.target.value)} /></InlineField>
          <InlineField label="Source"><select value={mappingSource} disabled={!canManage} onChange={e => setMappingSource(e.target.value)}>{([['zendesk', 'Zendesk'], ['crisp', 'Crisp'], ['csv', 'CSV file'], ['freshdesk', 'Freshdesk'], ['zoho_desk', 'Other helpdesk export']] as const).map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select></InlineField>
          <InlineField label="Object"><select value={mappingObject} disabled={!canManage} onChange={e => setMappingObject(e.target.value)}>{['tickets', 'contacts', 'accounts', 'articles', 'products', 'calls', 'events', 'tasks'].map(s => <option key={s} value={s}>{label(s)}</option>)}</select></InlineField>
          <button className="cx-setup-primary" type="submit" disabled={!canManage}><Plus size={14} /> New mapping</button>
        </form>
        {migJobs.loading ? <LoadingState>Loading jobs…</LoadingState> : migJobs.error ? <ListError error={migJobs.error} onRetry={() => void migJobs.load()} /> : migJobs.items.length === 0 ? <EmptyState compact title="No migration jobs yet."/> : (
          <ul className="cx-setup-list">{migJobs.items.map(item => (
            <li key={item.id}><strong>{text(item.data.name)}</strong><span>{label(item.data.status)} · trial only, nothing imported</span>
              <span className="cx-setup-row-actions"><button type="button" disabled={!canManage} onClick={() => void remove('migration/jobs', item.id, migJobs.load, 'Migration job')} aria-label={`Delete ${text(item.data.name)}`}><Trash2 size={14} /></button></span></li>))}
          </ul>)}
        <form className="cx-setup-inline" onSubmit={e => { e.preventDefault(); void create('migration/jobs', {mapping_id: jobMappingId, name: jobName.trim(), source_rows: 0}, migJobs.load, 'Migration job', () => setJobName('')) }}>
          <InlineField label="Job name" required><input required value={jobName} disabled={!canManage} onChange={e => setJobName(e.target.value)} /></InlineField>
          <InlineField label="Mapping"><select value={jobMappingId} disabled={!canManage} onChange={e => setJobMappingId(e.target.value)}><option value="">Choose a mapping…</option>{mappings.items.map(m => <option key={m.id} value={m.id}>{text(m.data.name)}</option>)}</select></InlineField>
          <button className="cx-setup-primary" type="submit" disabled={!canManage || !jobMappingId}><Plus size={14} /> New preview job</button>
        </form>
      </Section>

      <Section title="Bulk action log" blurb="Every bulk ticket update. Managers only.">
        {bulkLog.length === 0 ? <EmptyState compact title="No bulk actions recorded yet."/> : (
          <ul className="cx-setup-list">{bulkLog.map(entry => (
            <li key={entry.id}><strong>{label(entry.action)}</strong><span>By a team member</span><span>{presentDateTime(entry.created_at)}</span></li>))}
          </ul>)}
      </Section>

      <Section title="Exports" preview blurb="Bulk export jobs. Files are not generated here yet; per-customer export and report downloads already work.">
        {exportsList.loading ? <LoadingState>Loading…</LoadingState> : exportsList.error ? <ListError error={exportsList.error} onRetry={() => void exportsList.load()} /> : exportsList.items.length === 0 ? <EmptyState compact title="No export jobs yet."/> : (
          <ul className="cx-setup-list">{exportsList.items.map(item => (
            <li key={item.id}><strong>{text(item.data.name)}</strong><span>{label(item.data.object)} · {label(item.data.status)} · file not ready yet</span>
              <span className="cx-setup-row-actions"><button type="button" disabled={!canManage} onClick={() => void remove('exports', item.id, exportsList.load, 'Export job')} aria-label={`Delete ${text(item.data.name)}`}><Trash2 size={14} /></button></span></li>))}
          </ul>)}
        <form className="cx-setup-inline" onSubmit={e => { e.preventDefault(); void create('exports', {object: exportObject, name: exportName.trim(), filters: {}}, exportsList.load, 'Export job', () => setExportName('')) }}>
          <InlineField label="Export name" required><input required value={exportName} disabled={!canManage} onChange={e => setExportName(e.target.value)} /></InlineField>
          <InlineField label="Object"><select value={exportObject} disabled={!canManage} onChange={e => setExportObject(e.target.value)}>{['tickets', 'contacts', 'accounts', 'articles', 'customers'].map(s => <option key={s} value={s}>{label(s)}</option>)}</select></InlineField>
          <button className="cx-setup-primary" type="submit" disabled={!canManage}><Plus size={14} /> New export</button>
        </form>
      </Section>

      <Section title="Recycle bin" blurb="Deleted setup records. Restore them, or purge them permanently — purge refuses while audit history references the record.">
        {binLoading ? <LoadingState>Loading…</LoadingState> : binItems.length === 0 ? <EmptyState compact title="The recycle bin is empty."/> : (
          <ul className="cx-setup-list">{binItems.map(item => (
            <li key={item.id}><strong>{item.name}</strong><span>{label(item.kind)}</span>
              <span className="cx-setup-row-actions">
                <button type="button" disabled={!canManage} onClick={async () => { try { await api(`/desk/setup/data/recycle-bin/${item.id}/restore?group_id=${groupId}`, 'POST', {}); loadBin(); setNotice('Record restored.') } catch (err) { setError((err as Error).message) } }}><RotateCcw size={14} /> Restore</button>
                <button type="button" disabled={!canManage} className="cx-danger-action" onClick={async () => { if (!window.confirm(`Permanently remove “${item.name}”? This cannot be undone.`)) return; try { await api(`/desk/setup/data/recycle-bin/${item.id}/purge?group_id=${groupId}`, 'POST', {}); loadBin(); setNotice('Record purged.') } catch (err) { setError((err as Error).message) } }}><Trash2 size={14} /> Purge</button>
              </span></li>))}
          </ul>)}
      </Section>
    </div>
  )
}
