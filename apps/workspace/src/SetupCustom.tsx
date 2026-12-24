// Increment 26 — Setup: Customisation (modules & tabs, layouts & fields
// builder, general settings, notifications, languages, skills,
// time tracking, email templates, ticket templates).
//
// Honest limit: layouts and fields defined here are the admin model.
// The live ticket form still uses its single fixed layout until the
// form wiring lands — this page never claims otherwise.
import {useCallback,useEffect,useState} from 'react'
import {EmptyState,LoadingState} from './States'
import {Plus,Trash2} from 'lucide-react'
import {api} from './types'
import {label, text} from './present'
import type {Group,User} from './types'
import {Field,GroupPicker,InlineField,Section,SetupNote,Toggle,useSetupList,useWritableGroups,setupDelete,ListError} from './SetupShared'
import {unknownTemplateVariables} from './setupValidation'

type Named = {id: string; data: Record<string, unknown>}

export default function SetupCustom({user, groups}: {user: User; groups: Group[]}) {
  const {writable, canManage} = useWritableGroups(user, groups)
  const [groupId, setGroupId] = useState(writable[0]?.id || 0)
  useEffect(() => { if (!groupId && writable[0]) setGroupId(writable[0].id) }, [groupId, writable])
  const [notice, setNotice] = useState('')
  const [error, setError] = useState('')

  const layouts = useSetupList<Named>('/desk/setup/custom/layouts', groupId)
  const fields = useSetupList<Named>('/desk/setup/custom/fields', groupId)
  const layoutRules = useSetupList<Named>('/desk/setup/custom/layout-rules', groupId)
  const validationRules = useSetupList<Named>('/desk/setup/custom/validation-rules', groupId)
  const dependencies = useSetupList<Named>('/desk/setup/custom/field-dependencies', groupId)
  const notificationRules = useSetupList<Named>('/desk/setup/custom/notification-rules', groupId)
  const skills = useSetupList<Named>('/desk/setup/custom/skills', groupId)
  const emailTemplates = useSetupList<Named>('/desk/setup/custom/email-templates', groupId)
  const ticketTemplates = useSetupList<Named>('/desk/setup/custom/ticket-templates', groupId)

  const [modules, setModules] = useState<{key: string; label: string; enabled: boolean}[]>([])
  const [general, setGeneral] = useState({timezone: 'Asia/Dhaka', date_format: 'DD MMM YYYY', time_format: '12h', default_language: 'en', ticket_number_prefix: 'PRIYO', default_group_id: 0, week_start: 'sun', auto_close_days: 0})
  const [languages, setLanguages] = useState({enabled: ['en', 'bn'], default: 'en'})
  const [timeTracking, setTimeTracking] = useState({billable_default: false, rounding_minutes: 15})

  const [layoutName, setLayoutName] = useState('')
  const [fieldName, setFieldName] = useState('')
  const [fieldLabel, setFieldLabel] = useState('')
  const [fieldType, setFieldType] = useState('text')
  const [fieldOptions, setFieldOptions] = useState('')
  const [ruleName, setRuleName] = useState('')
  const [ruleLayoutId, setRuleLayoutId] = useState('')
  const [ruleConditionField, setRuleConditionField] = useState('')
  const [ruleConditionValue, setRuleConditionValue] = useState('')
  const [ruleTargetField, setRuleTargetField] = useState('')
  const [skillName, setSkillName] = useState('')
  const [templateName, setTemplateName] = useState('')
  const [templateAudience, setTemplateAudience] = useState('contact')
  const [templateSubject, setTemplateSubject] = useState('')
  const [templateBody, setTemplateBody] = useState('')
  const [ticketTemplateName, setTicketTemplateName] = useState('')
  const [templateErrors, setTemplateErrors] = useState<{name?: string; subject?: string; body?: string}>({})
  const [skillError, setSkillError] = useState('')
  const [ticketTemplateError, setTicketTemplateError] = useState('')
  const [fieldSearch, setFieldSearch] = useState('')
  const [fieldTypeFilter, setFieldTypeFilter] = useState('')
  const [limits, setLimits] = useState<{bucket: string; limit: number; used: number; left: number}[]>([])
  const [layoutDetail, setLayoutDetail] = useState<{id: string; data: Record<string, unknown>; unused_fields: {id: string; label: string; field_type: string}[]} | null>(null)
  const [layoutDetailLoading, setLayoutDetailLoading] = useState(false)
  const [dragField, setDragField] = useState('')
  const [ruleAction, setRuleAction] = useState('show_fields')
  const [ruleApplyHelpCenter, setRuleApplyHelpCenter] = useState(false)
  const [ruleSecondaryField, setRuleSecondaryField] = useState('')
  const [ruleSecondaryValue, setRuleSecondaryValue] = useState('')
  const [depControlling, setDepControlling] = useState('')
  const [depControlled, setDepControlled] = useState('')
  const [permProfile, setPermProfile] = useState('')
  const [permProfiles, setPermProfiles] = useState<{id: string; data: Record<string, unknown>}[]>([])
  const [permLevels, setPermLevels] = useState<Record<string, string>>({})
  const [searchMode, setSearchMode] = useState('all')
  const [searchSelected, setSearchSelected] = useState<string[]>([])
  const [searchAllCount, setSearchAllCount] = useState(0)
  const [ticketStatuses, setTicketStatuses] = useState<{label: string; native_state: string; state_group: string; default: boolean}[]>([])
  const [ticketFallback, setTicketFallback] = useState('')
  const [newStatusLabel, setNewStatusLabel] = useState('')
  const [newStatusGroup, setNewStatusGroup] = useState('OPEN')

  const loadSingletons = useCallback(async () => {
    if (!groupId) return
    try {
      const [m, g, l, t] = await Promise.all([
        api<{items: {key: string; label: string; enabled: boolean}[]}> (`/desk/setup/custom/modules?group_id=${groupId}`),
        api<Record<string, unknown>>(`/desk/setup/custom/general?group_id=${groupId}`),
        api<{languages: {code: string; enabled: boolean}[]; default: string}>(`/desk/setup/custom/languages?group_id=${groupId}`),
        api<Record<string, unknown>>(`/desk/setup/custom/time-tracking?group_id=${groupId}`),
      ])
      setModules(m.items)
      setGeneral(prev => ({...prev, ...(g as typeof general)}))
      setLanguages({enabled: l.languages.filter(x => x.enabled).map(x => x.code), default: l.default})
      setTimeTracking(prev => ({...prev, ...(t as typeof timeTracking)}))
      const lim = await api<{limits: {bucket: string; limit: number; used: number; left: number}[]}>(`/desk/setup/custom/fields/limits?group_id=${groupId}&module=ticket`).catch(() => ({limits: []}))
      setLimits(lim.limits)
      const prof = await api<{items: {id: string; data: Record<string, unknown>}[]}>(`/desk/setup/people/profiles?group_id=${groupId}`).catch(() => ({items: []}))
      setPermProfiles(prof.items)
      if (prof.items[0]) setPermProfile(String(prof.items[0].data.name))
      const sf = await api<{mode: string; fields: Record<string, string[]>; all_fields_count: number}>(`/desk/setup/custom/search-fields?group_id=${groupId}`).catch(() => ({mode: 'all', fields: {}, all_fields_count: 0}))
      setSearchMode(sf.mode || 'all')
      setSearchSelected((sf.fields as Record<string, string[]>).ticket || [])
      setSearchAllCount(sf.all_fields_count || 0)
      const ts = await api<{statuses: {label: string; native_state: string; state_group: string; default: boolean}[]; fallback_note: string}>(`/desk/setup/custom/ticket-status?group_id=${groupId}`).catch(() => ({statuses: [], fallback_note: ''}))
      setTicketStatuses(ts.statuses || [])
      setTicketFallback(ts.fallback_note || '')
    } catch (e) { setError((e as Error).message) }
  }, [groupId])
  useEffect(() => { void loadSingletons() }, [loadSingletons])

  async function saveSingleton(path: string, body: Record<string, unknown>, what: string) {
    if (!canManage) return
    setError(''); setNotice('')
    try { await api(path, 'PUT', {group_id: groupId, ...body}); setNotice(`${what} saved.`) }
    catch (e) { setError((e as Error).message) }
  }

  async function create(kind: string, body: Record<string, unknown>, reload: () => void, what: string, reset: () => void) {
    if (!canManage) return
    setError(''); setNotice('')
    try { await api(`/desk/setup/custom/${kind}`, 'POST', {group_id: groupId, ...body}); reset(); reload(); setNotice(`${what} created.`) }
    catch (err) { setError((err as Error).message) }
  }

  async function remove(kind: string, id: string, reload: () => void, what: string) {
    if (!canManage) return
    setError(''); setNotice('')
    try { await setupDelete(`/desk/setup/custom/${kind}/${id}/delete`, groupId); reload(); setNotice(`${what} removed (kept in the recycle bin).`) }
    catch (err) { setError((err as Error).message) }
  }

  const filteredFields = fields.items.filter(item => {
    const data = item.data
    if (fieldTypeFilter && data.field_type !== fieldTypeFilter) return false
    if (!fieldSearch.trim()) return true
    const needle = fieldSearch.trim().toLowerCase()
    return String(data.name).toLowerCase().includes(needle) || String(data.label).toLowerCase().includes(needle) || String(data.api_name || '').toLowerCase().includes(needle)
  })
  const picklistFields = fields.items.filter(item => ['dropdown', 'multiselect', 'coloured_picklist', 'coloured_multiselect'].includes(String(item.data.field_type)))
  const resolveFieldLabel = (id: unknown) => text(fields.items.find(f => f.id === id)?.data.label, 'a field')

  async function loadLayoutDetail(id: string) {
    setLayoutDetailLoading(true); setError('')
    try {
      const res = await api<{id: string; data: Record<string, unknown>; unused_fields: {id: string; label: string; field_type: string}[]}>(`/desk/setup/custom/layouts/${id}?group_id=${groupId}`)
      setLayoutDetail(res)
    } catch (e) { setError((e as Error).message) } finally { setLayoutDetailLoading(false) }
  }

  async function addFieldToLayout(sectionIndex: number, fieldId: string) {
    if (!layoutDetail || !canManage) return
    const data = layoutDetail.data as {name: string; module: string; description: string; profiles: string[]; show_in_help_center: boolean; active: boolean; sections: {title: string; field_ids: string[]}[]}
    const sections = (data.sections || []).map((section, i) => i === sectionIndex
      ? {...section, field_ids: [...(section.field_ids || []), fieldId]}
      : section)
    setError(''); setNotice('')
    try {
      await api(`/desk/setup/custom/layouts/${layoutDetail.id}`, 'PUT', {group_id: groupId, name: data.name, module: data.module, description: data.description || '', sections, profiles: data.profiles || [], show_in_help_center: data.show_in_help_center || false, active: data.active !== false})
      setNotice('Field added to the layout. Click adds a field — dragging works too.')
      loadLayoutDetail(layoutDetail.id)
    } catch (e) { setError((e as Error).message) }
  }

  function listBlock(title: string, items: Named[], list: {loading: boolean; error: string; load: () => Promise<void>}, empty: string, onDelete: (id: string, name: string) => void, extra?: (item: Named) => React.ReactNode) {
    return (
      <div>
        {list.loading ? <LoadingState>Loading {title.toLowerCase()}…</LoadingState> : list.error ? <ListError error={list.error} onRetry={() => void list.load()} /> : items.length === 0 ? <EmptyState compact title={empty}/> : (
          <ul className="cx-setup-list">{items.map(item => (
            <li key={item.id}><strong>{text(item.data.name)}</strong>
              {extra ? extra(item) : <span>{label(item.data.module || item.data.field_type || item.data.event || item.data.audience, '')}</span>}
              <span className="cx-setup-row-actions"><button type="button" disabled={!canManage} onClick={() => onDelete(item.id, text(item.data.name))} aria-label={`Delete ${text(item.data.name)}`}><Trash2 size={14} /></button></span></li>))}
          </ul>)}
      </div>
    )
  }

  if (!groupId) return <EmptyState compact title="No writable support group — a supervisor must grant access first."/>
  return (
    <div className="cx-setup-page">
      <GroupPicker groups={writable} groupId={groupId} onChange={setGroupId} />
      {error ? <p className="cx-setup-error" role="alert">{error}</p> : null}
      {notice ? <p className="cx-setup-notice" role="status">{notice}</p> : null}
      <SetupNote>Preview — not live. Layouts and fields saved here do not change the live ticket form yet; it still uses its fixed layout.</SetupNote>

      <Section title="Modules & tabs" blurb="Show or hide modules for this group. Tickets is the core module and cannot be hidden.">
        <ul className="cx-setup-list">{modules.map(m => (
          <li key={m.key}><strong>{m.label}</strong><span>{m.enabled ? 'Shown' : 'Hidden'}</span>
            <span className="cx-setup-row-actions"><button type="button" disabled={!canManage || m.key === 'tickets'} onClick={async () => {
              setError('')
              try { await api(`/desk/setup/custom/modules/${m.key}`, 'PUT', {group_id: groupId, enabled: !m.enabled}); loadSingletons() }
              catch (err) { setError((err as Error).message) }
            }}>{m.enabled ? 'Hide' : 'Show'}</button></span></li>))}
        </ul>
      </Section>

      <Section title="Layouts" preview blurb="Named layouts per module, each with sections of fields. The default layout comes with Ticket Information and Additional Information sections. Fields are added by clicking — or by dragging them into a section. Saved layouts do not change the live ticket form yet.">
        {listBlock('layouts', layouts.items, layouts, 'No layouts yet.', (id, _name) => void remove('layouts', id, layouts.load, 'Layout'),
          item => <span>{label(item.data.module)} · {(item.data.profiles as string[] || []).join(', ') || 'no profiles'}{item.data.show_in_help_center ? ' · in help centre' : ''}</span>)}
        {layouts.items.map(item => (
          <div key={`detail-${item.id}`} className="cx-setup-layout-detail">
            <button type="button" className="cx-setup-text-button" onClick={() => { if (layoutDetail?.id === item.id) setLayoutDetail(null); else void loadLayoutDetail(item.id) }}>
              {layoutDetail?.id === item.id ? 'Hide editor' : `Edit “${text(item.data.name)}”`}
            </button>
            {layoutDetail?.id === item.id ? (
              <div>
                {layoutDetailLoading ? <LoadingState>Loading layout…</LoadingState> : (
                  <>
                    {((layoutDetail.data.sections as {title: string; field_ids: string[]}[]) || []).map((section, i) => (
                      <div key={section.title} className="cx-setup-dropzone"
                        onDragOver={e => e.preventDefault()}
                        onDrop={e => { e.preventDefault(); if (dragField) void addFieldToLayout(i, dragField) }}>
                        <strong>{section.title}</strong>
                        <span>{(section.field_ids || []).length} {(section.field_ids || []).length === 1 ? 'field' : 'fields'} — drop a field here, or add from unused fields below</span>
                      </div>
                    ))}
                    <p className="cx-setup-meta">Unused fields ({layoutDetail.unused_fields.length}) — click to add to the first section, or drag into a section:</p>
                    <ul className="cx-setup-list">{layoutDetail.unused_fields.map(f => (
                      <li key={f.id} draggable onDragStart={() => setDragField(f.id)}>
                        <strong>{f.label}</strong><span>{label(f.field_type)}</span>
                        <span className="cx-setup-row-actions">
                          <button type="button" disabled={!canManage} onClick={() => void addFieldToLayout(0, f.id)}>Add to first section</button>
                        </span>
                      </li>))}
                    </ul>
                  </>
                )}
              </div>
            ) : null}
          </div>
        ))}
        <form className="cx-setup-inline" onSubmit={e => { e.preventDefault(); void create('layouts', {name: layoutName.trim(), module: 'ticket', description: '', sections: [], active: true}, layouts.load, 'Layout', () => setLayoutName('')) }}>
          <InlineField label="Layout name" required><input required value={layoutName} disabled={!canManage} onChange={e => setLayoutName(e.target.value)} /></InlineField>
          <button className="cx-setup-primary" type="submit" disabled={!canManage}><Plus size={14} /> New layout</button>
        </form>
      </Section>

      <Section title="Fields" preview blurb="Custom fields for tickets, contacts, accounts, tasks and articles. Choice fields need options. Saved fields do not change the live ticket form yet.">
        <p className="cx-setup-meta">Custom fields left — {limits.length === 0 ? 'loading…' : limits.filter(l => l.limit <= 30).map(l => `${label(l.bucket)}: ${l.left} left`).join(' · ')}</p>
        <div className="cx-setup-inline">
          <InlineField label="Search fields"><input value={fieldSearch} onChange={e => setFieldSearch(e.target.value)} placeholder="Name or type" /></InlineField>
          <InlineField label="Filter by type"><select value={fieldTypeFilter} onChange={e => setFieldTypeFilter(e.target.value)}>
            <option value="">All types</option>
            {['text', 'textarea', 'integer', 'percent', 'decimal', 'currency', 'date', 'datetime', 'email', 'phone', 'dropdown', 'multiselect', 'url', 'checkbox', 'lookup', 'coloured_picklist', 'coloured_multiselect', 'formula', 'encrypted'].map(t => <option key={t} value={t}>{label(t)}</option>)}
          </select></InlineField>
        </div>
        {listBlock('fields', filteredFields, fields, 'No fields match.', (id, _name) => void remove('fields', id, fields.load, 'Field'),
          item => <span>{label(item.data.field_type)} · {text(item.data.department, 'Support')}{item.data.required ? ' · required' : ''}</span>)}
        <form className="cx-setup-form" onSubmit={e => {
          e.preventDefault()
          const options = fieldOptions.split(',').map(s => s.trim()).filter(Boolean)
          if (['dropdown', 'multiselect', 'coloured_picklist', 'coloured_multiselect'].includes(fieldType) && options.length === 0) { setError('Choice fields need at least one option (comma-separated).'); return }
          void create('fields', {module: 'ticket', name: fieldName.trim(), label: fieldLabel.trim() || fieldName.trim(), field_type: fieldType, required: false, options, default_value: '', active: true}, fields.load, 'Field', () => { setFieldName(''); setFieldLabel(''); setFieldOptions('') })
        }}>
          <Field label="Field name (no spaces)" required><input value={fieldName} disabled={!canManage} onChange={e => setFieldName(e.target.value)} /></Field>
          <Field label="Label" required><input value={fieldLabel} disabled={!canManage} onChange={e => setFieldLabel(e.target.value)} /></Field>
          <Field label="Type" required><select value={fieldType} disabled={!canManage} onChange={e => setFieldType(e.target.value)}>
            {['text', 'textarea', 'integer', 'percent', 'decimal', 'currency', 'date', 'datetime', 'email', 'phone', 'dropdown', 'multiselect', 'url', 'checkbox', 'lookup', 'coloured_picklist', 'coloured_multiselect', 'formula', 'encrypted'].map(t => <option key={t} value={t}>{label(t)}</option>)}
          </select></Field>
          <Field label="Options" hint="Comma-separated, for pick-list and multi-select types only"><input value={fieldOptions} disabled={!canManage} onChange={e => setFieldOptions(e.target.value)} placeholder="Option A, Option B" /></Field>
          <button className="cx-setup-primary" type="submit" disabled={!canManage}><Plus size={14} /> Create field</button>
        </form>
      </Section>

      <Section title="Layout rules" preview blurb="Show, hide, require or set a field when another field has a value. A rule needs the layout and both fields to exist first.">
        {listBlock('layout rules', layoutRules.items, layoutRules, 'No layout rules yet.', (id, _name) => void remove('layout-rules', id, layoutRules.load, 'Layout rule'),
          item => <span>When {resolveFieldLabel(item.data.condition_field)} {label(item.data.condition_operator, 'equals').toLowerCase()} “{text(item.data.condition_value, '—')}” → {label(item.data.action)} {resolveFieldLabel(item.data.target_field)}{item.data.apply_to_help_center ? ' · in help centre' : ''}{item.data.active === false ? ' · off' : ''}</span>)}
        <form className="cx-setup-form" onSubmit={e => {
          e.preventDefault()
          if (!ruleLayoutId || !ruleConditionField || !ruleTargetField || !ruleName.trim()) { setError('Pick a layout, a condition field and a target field, and name the rule.'); return }
          void create('layout-rules', {layout_id: ruleLayoutId, name: ruleName.trim(), condition_field: ruleConditionField, condition_operator: 'equals', condition_value: ruleConditionValue, secondary_condition: ruleSecondaryField ? {field: ruleSecondaryField, operator: 'equals', value: ruleSecondaryValue} : {}, action: ruleAction, target_field: ruleTargetField, action_value: '', apply_to_help_center: ruleApplyHelpCenter, active: true}, layoutRules.load, 'Layout rule', () => { setRuleName(''); setRuleConditionValue(''); setRuleSecondaryField(''); setRuleSecondaryValue('') })
        }}>
          <Field label="Rule name" required><input value={ruleName} disabled={!canManage} onChange={e => setRuleName(e.target.value)} /></Field>
          <Field label="Layout" required><select value={ruleLayoutId} disabled={!canManage} onChange={e => setRuleLayoutId(e.target.value)}><option value="">Choose a layout…</option>{layouts.items.map(l => <option key={l.id} value={l.id}>{text(l.data.name)}</option>)}</select></Field>
          <Field label="When this field" required><select value={ruleConditionField} disabled={!canManage} onChange={e => setRuleConditionField(e.target.value)}><option value="">Choose a field…</option>{fields.items.map(f => <option key={f.id} value={f.id}>{text(f.data.label)}</option>)}</select></Field>
          <Field label="Equals" required><input value={ruleConditionValue} disabled={!canManage} onChange={e => setRuleConditionValue(e.target.value)} placeholder="Value to match" /></Field>
          <Field label="Secondary condition (optional)"><select value={ruleSecondaryField} disabled={!canManage} onChange={e => setRuleSecondaryField(e.target.value)}><option value="">No secondary condition</option>{fields.items.map(f => <option key={f.id} value={f.id}>{text(f.data.label)}</option>)}</select></Field>
          {ruleSecondaryField ? <Field label="Secondary condition equals"><input value={ruleSecondaryValue} disabled={!canManage} onChange={e => setRuleSecondaryValue(e.target.value)} placeholder="Value to match" /></Field> : null}
          <Field label="Then" required><select value={ruleAction} disabled={!canManage} onChange={e => setRuleAction(e.target.value)}><option value="show_fields">Show fields</option><option value="show_sections">Show sections</option><option value="set_mandatory">Make fields required</option></select></Field>
          <Field label="Target field" required><select value={ruleTargetField} disabled={!canManage} onChange={e => setRuleTargetField(e.target.value)}><option value="">Choose a field…</option>{fields.items.map(f => <option key={f.id} value={f.id}>{text(f.data.label)}</option>)}</select></Field>
          <Toggle checked={ruleApplyHelpCenter} disabled={!canManage} onChange={setRuleApplyHelpCenter} label="Apply to help centre" />
          <button className="cx-setup-primary" type="submit" disabled={!canManage}><Plus size={14} /> New rule</button>
        </form>
      </Section>

      <Section title="Validation rules & field dependencies" preview blurb="Validation rules and field dependencies (one field’s value controls another’s options).">
        {listBlock('validation rules', validationRules.items, validationRules, 'No validation rules yet.', (id, _name) => void remove('validation-rules', id, validationRules.load, 'Validation rule'),
          item => <span>Field: {text((item as unknown as {field_name?: string}).field_name, resolveFieldLabel(item.data.field_id))} · {label(item.data.rule_type)} — “{text(item.data.message, 'No message set')}”</span>)}
        {listBlock('field dependencies', dependencies.items, dependencies, 'No field dependencies yet.', (id, _name) => void remove('field-dependencies', id, dependencies.load, 'Dependency'),
          item => <span>{resolveFieldLabel(item.data.controlling_field_id)} → {resolveFieldLabel(item.data.controlled_field_id)}</span>)}
        <SetupNote>Parent and child pickers only offer pick-list fields — for example Category → Sub Category, or Priority → Classifications with a per-value mapping.</SetupNote>
        <form className="cx-setup-inline" onSubmit={e => {
          e.preventDefault()
          if (!depControlling || !depControlled || depControlling === depControlled) { setError('Pick two different pick-list fields.'); return }
          void create('field-dependencies', {controlling_field_id: depControlling, controlled_field_id: depControlled, mapping: {}, active: true}, dependencies.load, 'Dependency', () => { setDepControlling(''); setDepControlled('') })
        }}>
          <InlineField label="Controlling field" required><select required value={depControlling} disabled={!canManage} onChange={e => setDepControlling(e.target.value)}><option value="">Choose a field…</option>{picklistFields.map(f => <option key={f.id} value={f.id}>{text(f.data.label)}</option>)}</select></InlineField>
          <InlineField label="Controlled field" required><select required value={depControlled} disabled={!canManage} onChange={e => setDepControlled(e.target.value)}><option value="">Choose a field…</option>{picklistFields.map(f => <option key={f.id} value={f.id}>{text(f.data.label)}</option>)}</select></InlineField>
          <button className="cx-setup-primary" type="submit" disabled={!canManage}><Plus size={14} /> New dependency</button>
        </form>
      </Section>

      <Section title="Field permissions" preview blurb="Who can change a field, who can only read it, and who never sees it, for each profile.">
        {permProfiles.length === 0 ? <EmptyState compact title="No profiles yet — create one under People → Profiles first."/> : (
          <>
            <Field label="Profile"><select value={permProfile} disabled={!canManage} onChange={e => setPermProfile(e.target.value)}>{permProfiles.map(p => <option key={p.id} value={String(p.data.name)}>{text(p.data.name)}</option>)}</select></Field>
            <ul className="cx-setup-list">{filteredFields.slice(0, 30).map(item => (
              <li key={item.id}><strong>{text(item.data.label)}</strong><span>{label(item.data.field_type)}</span>
                <span className="cx-setup-row-actions">
                  <select value={permLevels[item.id] || 'read_write'} disabled={!canManage} aria-label={`Permission for ${text(item.data.label)}`} onChange={e => setPermLevels({...permLevels, [item.id]: e.target.value})}>
                    <option value="read_write">Read and write</option><option value="read_only">Read only</option><option value="hidden">Don’t show</option>
                  </select>
                </span></li>))}
            </ul>
            <button className="cx-setup-primary" type="button" disabled={!canManage} onClick={async () => {
              setError(''); setNotice('')
              const permissions: Record<string, Record<string, string>> = {}
              for (const [fieldId, level] of Object.entries(permLevels)) permissions[fieldId] = {[permProfile]: level}
              try { await api('/desk/setup/custom/field-permissions', 'PUT', {group_id: groupId, permissions}); setNotice('Field permissions saved.') }
              catch (err) { setError((err as Error).message) }
            }}>Save permissions</button>
          </>
        )}
      </Section>

      <Section title="Search fields" preview blurb="Which fields ticket search looks in. “All fields” searches everything; “Specific fields” searches only the ones you tick.">
        <Toggle checked={searchMode === 'all'} disabled={!canManage} onChange={v => setSearchMode(v ? 'all' : 'specific')} label={`All fields (${searchAllCount} fields)`} />
        {searchMode === 'specific' ? (
          <fieldset className="cx-setup-columns"><legend>Specific fields</legend>
            {fields.items.map(item => (
              <label key={item.id}><input type="checkbox" checked={searchSelected.includes(item.id)} disabled={!canManage} onChange={e => setSearchSelected(e.target.checked ? [...searchSelected, item.id] : searchSelected.filter(id => id !== item.id))} /> {text(item.data.label)}</label>
            ))}
          </fieldset>
        ) : null}
        <button className="cx-setup-primary" type="button" disabled={!canManage} onClick={async () => {
          setError(''); setNotice('')
          try { await api('/desk/setup/custom/search-fields', 'PUT', {group_id: groupId, mode: searchMode, fields: {ticket: searchMode === 'all' ? [] : searchSelected}}); setNotice('Search fields saved.') }
          catch (err) { setError((err as Error).message) }
        }}>Save search fields</button>
      </Section>

      <Section title="Ticket status" blurb="Ticket statuses and their groups. When a customer replies, the ticket returns to the default status.">
        {ticketStatuses.length === 0 ? <LoadingState label="Loading statuses…"/> : (
          <ul className="cx-setup-list">{ticketStatuses.map(status => (
            <li key={status.label}><strong>{status.label}</strong><span>{label(status.state_group)}{status.default ? ' · default' : ''}</span></li>))}
          </ul>)}
        {ticketFallback ? <p className="cx-setup-meta">{ticketFallback}</p> : null}
        <form className="cx-setup-inline" onSubmit={async e => {
          e.preventDefault(); setError(''); setNotice('')
          if (!newStatusLabel.trim()) return
          const next = [...ticketStatuses, {label: newStatusLabel.trim(), native_state: 'open', state_group: newStatusGroup, default: false}]
          try { await api('/desk/setup/custom/ticket-status', 'PUT', {group_id: groupId, statuses: next}); setTicketStatuses(next); setNewStatusLabel(''); setNotice('Ticket status added.') }
          catch (err) { setError((err as Error).message) }
        }}>
          <InlineField label="Status label" required><input required value={newStatusLabel} disabled={!canManage} onChange={e => setNewStatusLabel(e.target.value)} /></InlineField>
          <InlineField label="Status group"><select value={newStatusGroup} disabled={!canManage} onChange={e => setNewStatusGroup(e.target.value)}><option value="OPEN">Open</option><option value="ON HOLD">On hold</option><option value="CLOSED">Closed</option></select></InlineField>
          <button className="cx-setup-primary" type="submit" disabled={!canManage}><Plus size={14} /> Add status</button>
        </form>
      </Section>

      <Section title="General settings" blurb="Timezone, date and time format, default language and ticket numbering.">
        <form className="cx-setup-form" onSubmit={e => { e.preventDefault(); void saveSingleton('/desk/setup/custom/general', general as unknown as Record<string, unknown>, 'General settings') }}>
          <Field label="Timezone" required><input value={general.timezone} disabled={!canManage} onChange={e => setGeneral({...general, timezone: e.target.value})} /></Field>
          <Field label="Date format"><select value={general.date_format} disabled={!canManage} onChange={e => setGeneral({...general, date_format: e.target.value})}><option value="DD MMM YYYY">31 Dec 2026</option><option value="YYYY-MM-DD">2026-12-31</option><option value="DD/MM/YYYY">31/12/2026</option></select></Field>
          <Field label="Time format"><select value={general.time_format} disabled={!canManage} onChange={e => setGeneral({...general, time_format: e.target.value})}><option value="12h">12-hour</option><option value="24h">24-hour</option></select></Field>
          <Field label="Ticket number prefix" required><input value={general.ticket_number_prefix} disabled={!canManage} onChange={e => setGeneral({...general, ticket_number_prefix: e.target.value.toUpperCase()})} /></Field>
          <Field label="Auto-close resolved tickets after (days, 0 = never)"><input type="number" min={0} max={90} value={general.auto_close_days} disabled={!canManage} onChange={e => setGeneral({...general, auto_close_days: Number(e.target.value)})} /></Field>
          <button className="cx-setup-primary" type="submit" disabled={!canManage}>Save general settings</button>
        </form>
      </Section>

      <Section title="Notification rules" blurb="Who is told about which ticket event. The template must be an email template saved below.">
        {listBlock('notification rules', notificationRules.items, notificationRules, 'No notification rules yet.', (id, _name) => void remove('notification-rules', id, notificationRules.load, 'Notification rule'),
          item => <span>{label(item.data.event)} → {label(item.data.recipients)} ({label(item.data.channel)})</span>)}
      </Section>

      <Section title="Languages" blurb="Portal and widget languages. English and Bengali are available.">
        <form className="cx-setup-form" onSubmit={e => { e.preventDefault(); void saveSingleton('/desk/setup/custom/languages', languages as unknown as Record<string, unknown>, 'Languages') }}>
          <Toggle checked={languages.enabled.includes('en')} disabled={!canManage} onChange={v => setLanguages({...languages, enabled: v ? [...languages.enabled, 'en'] : languages.enabled.filter(c => c !== 'en')})} label="English" />
          <Toggle checked={languages.enabled.includes('bn')} disabled={!canManage} onChange={v => setLanguages({...languages, enabled: v ? [...languages.enabled, 'bn'] : languages.enabled.filter(c => c !== 'bn')})} label="Bengali (বাংলা)" />
          <Field label="Default language"><select value={languages.default} disabled={!canManage} onChange={e => setLanguages({...languages, default: e.target.value})}><option value="en">English</option><option value="bn">Bengali</option></select></Field>
          <button className="cx-setup-primary" type="submit" disabled={!canManage}>Save languages</button>
        </form>
      </Section>

      <Section title="Skills" blurb="Skills agents can hold. Routing uses them to match tickets to agents.">
        {listBlock('skills', skills.items, skills, 'No skills yet.', (id, _name) => void remove('skills', id, skills.load, 'Skill'),
          item => <span>{text(item.data.category, 'No category')} · {((item.data.agent_ids as number[]) || []).length} {((item.data.agent_ids as number[]) || []).length === 1 ? 'agent' : 'agents'}</span>)}
        <form className="cx-setup-inline" noValidate onSubmit={e => { e.preventDefault(); if (!skillName.trim()) { setSkillError('Skill name is required.'); e.currentTarget.querySelector<HTMLInputElement>('input[name="skill-name"]')?.focus(); return } setSkillError(''); void create('skills', {name: skillName.trim(), category: '', description: ''}, skills.load, 'Skill', () => setSkillName('')) }}>
          <InlineField label="Skill name" required error={skillError}><input name="skill-name" required aria-invalid={Boolean(skillError)} value={skillName} disabled={!canManage} onChange={e => { setSkillName(e.target.value); if (skillError) setSkillError('') }} /></InlineField>
          <button className="cx-setup-primary" type="submit" disabled={!canManage}><Plus size={14} /> New skill</button>
        </form>
      </Section>

      <Section title="Time tracking" blurb="Billable defaults and rounding for time entries.">
        <form className="cx-setup-form" onSubmit={e => { e.preventDefault(); void saveSingleton('/desk/setup/custom/time-tracking', {...timeTracking, cost_rates: []} as unknown as Record<string, unknown>, 'Time tracking') }}>
          <Toggle checked={timeTracking.billable_default} disabled={!canManage} onChange={v => setTimeTracking({...timeTracking, billable_default: v})} label="Time entries are billable by default" />
          <Field label="Round entries to"><select value={timeTracking.rounding_minutes} disabled={!canManage} onChange={e => setTimeTracking({...timeTracking, rounding_minutes: Number(e.target.value)})}>{[1, 5, 15, 30, 60].map(m => <option key={m} value={m}>{m} {m === 1 ? 'minute' : 'minutes'}</option>)}</select></Field>
          <button className="cx-setup-primary" type="submit" disabled={!canManage}>Save time tracking</button>
        </form>
      </Section>

      <Section title="Email templates" blurb="Notification templates for agents, contacts, teams and secondary contacts. Use {{ticket_number}}, {{customer_name}} and the other listed variables — unknown variables are rejected.">
        {listBlock('email templates', emailTemplates.items, emailTemplates, 'No email templates yet.', (id, _name) => void remove('email-templates', id, emailTemplates.load, 'Email template'),
          item => <span>{label(item.data.audience)} · {text(item.data.subject)}</span>)}
        <form className="cx-setup-form" noValidate onSubmit={e => {
          e.preventDefault()
          const errors: {name?: string; subject?: string; body?: string} = {}
          if (!templateName.trim()) errors.name = 'Template name is required.'
          if (!templateSubject.trim()) errors.subject = 'Subject is required.'
          if (!templateBody.trim()) errors.body = 'Body is required.'
          const unknownSubject = unknownTemplateVariables(templateSubject)
          const unknownBody = unknownTemplateVariables(templateBody)
          if (unknownSubject.length) errors.subject = `Unknown variable in the subject: ${unknownSubject.map(v => `{{${v}}}`).join(', ')}. Use one of the listed variables.`
          if (unknownBody.length) errors.body = `Unknown variable in the body: ${unknownBody.map(v => `{{${v}}}`).join(', ')}. Use one of the listed variables.`
          setTemplateErrors(errors)
          if (Object.keys(errors).length) {
            const first = (['name', 'subject', 'body'] as const).find(field => errors[field])
            if (first) e.currentTarget.querySelector<HTMLElement>(`[name="template-${first}"]`)?.focus()
            return
          }
          void create('email-templates', {name: templateName.trim(), audience: templateAudience, subject: templateSubject, body: templateBody, active: true}, emailTemplates.load, 'Email template', () => { setTemplateName(''); setTemplateSubject(''); setTemplateBody(''); setTemplateErrors({}) })
        }}>
          <Field label="Template name" required error={templateErrors.name}><input name="template-name" required aria-invalid={Boolean(templateErrors.name)} value={templateName} disabled={!canManage} onChange={e => setTemplateName(e.target.value)} /></Field>
          <Field label="Audience" required><select value={templateAudience} disabled={!canManage} onChange={e => setTemplateAudience(e.target.value)}><option value="agent">Agent</option><option value="contact">Contact</option><option value="team">Team</option><option value="secondary">Secondary contact</option></select></Field>
          <Field label="Subject" required error={templateErrors.subject}><input name="template-subject" required aria-invalid={Boolean(templateErrors.subject)} value={templateSubject} disabled={!canManage} onChange={e => setTemplateSubject(e.target.value)} placeholder="Ticket {{ticket_number}} — {{ticket_subject}}" /></Field>
          <Field label="Body" required error={templateErrors.body}><textarea name="template-body" required aria-invalid={Boolean(templateErrors.body)} rows={4} value={templateBody} disabled={!canManage} onChange={e => setTemplateBody(e.target.value)} placeholder={'Hello {{customer_name}},'} /></Field>
          <button className="cx-setup-primary" type="submit" disabled={!canManage}><Plus size={14} /> New email template</button>
        </form>
      </Section>

      <Section title="Ticket templates" blurb="Prefilled new-ticket forms. Optionally shown to contacts in the help centre.">
        {listBlock('ticket templates', ticketTemplates.items, ticketTemplates, 'No ticket templates yet.', (id, _name) => void remove('ticket-templates', id, ticketTemplates.load, 'Ticket template'),
          item => <span>{item.data.show_to_contact ? 'Shown to contacts' : 'Agents only'}</span>)}
        <form className="cx-setup-inline" noValidate onSubmit={e => { e.preventDefault(); if (!ticketTemplateName.trim()) { setTicketTemplateError('Ticket template name is required.'); e.currentTarget.querySelector<HTMLInputElement>('input[name="ticket-template-name"]')?.focus(); return } setTicketTemplateError(''); void create('ticket-templates', {name: ticketTemplateName.trim(), prefilled: {}, show_to_contact: false, active: true}, ticketTemplates.load, 'Ticket template', () => setTicketTemplateName('')) }}>
          <InlineField label="Ticket template name" required error={ticketTemplateError}><input name="ticket-template-name" required aria-invalid={Boolean(ticketTemplateError)} value={ticketTemplateName} disabled={!canManage} onChange={e => { setTicketTemplateName(e.target.value); if (ticketTemplateError) setTicketTemplateError('') }} /></InlineField>
          <button className="cx-setup-primary" type="submit" disabled={!canManage}><Plus size={14} /> New ticket template</button>
        </form>
      </Section>
    </div>
  )
}
