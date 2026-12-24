// Increment 26 — Setup: Personalisation (my profile, my information,
// workstation defaults).
//
// Seam with inc-17: appearance (theme/font) belongs to the top-bar
// preferences surface. This page owns the agent's own contact
// information and workstation LAYOUT defaults. The Theme field below
// reads and writes the SAME /hq/preferences appearance value the
// top-bar Preferences panel uses (shared getAppearance /
// setAppearance in hqTypes.ts) — one value, no divergence — and
// applies immediately on change. It is not part of the workstation
// record; the client no longer sends `theme` with workstation saves.
import {useCallback,useEffect,useState} from 'react'
import {EmptyState,LoadingState} from './States'
import {api,ApiError} from './types'
import type {Group,User} from './types'
import {Field,GroupPicker,Section,useWritableGroups} from './SetupShared'
import {TICKET_COLUMNS} from './setupValidation'
import MySignature from './MySignature'
import NotificationSettings from './NotificationSettings'
import ApiTokens from './ApiTokens'
import PersonalSecurity from './PersonalSecurity'
import {getAppearance,setAppearance} from './hqTypes'
import type {AppearancePreference} from './hqTypes'

export default function SetupPersonal({user, groups}: {user: User; groups: Group[]}) {
  const {writable} = useWritableGroups(user, groups)
  const [groupId, setGroupId] = useState(writable[0]?.id || 0)
  useEffect(() => { if (!groupId && writable[0]) setGroupId(writable[0].id) }, [groupId, writable])
  const [notice, setNotice] = useState('')
  const [error, setError] = useState('')
  const [profile, setProfile] = useState<{id: number; name: string; manager: boolean; timezone: string; display_name: string; job_title: string; phone: string; location: string; bio: string; avatar_url: string} | null>(null)
  const [info, setInfo] = useState({display_name: '', job_title: '', phone: '', location: '', bio: '', avatar_url: ''})
  const [workstation, setWorkstation] = useState({default_queue: 'my_tickets', default_group_id: 0, list_density: 'comfortable', inspector_default_tab: 'details', ticket_columns: ['number', 'subject', 'customer', 'status', 'priority', 'owner']})
  const [workstationErrors, setWorkstationErrors] = useState<Record<string, string>>({})
  const [appearance, setAppearanceState] = useState<AppearancePreference>('light')
  useEffect(() => { void getAppearance().then(setAppearanceState).catch(() => undefined) }, [])
  async function changeAppearance(value: AppearancePreference) {
    setAppearanceState(value)
    setError('')
    try { setAppearanceState(await setAppearance(value)) }
    catch (e) { setError((e as Error).message); void getAppearance().then(setAppearanceState).catch(() => undefined) }
  }

  const load = useCallback(async () => {
    try {
      const p = await api<{id: number; name: string; manager: boolean; timezone: string; display_name: string; job_title: string; phone: string; location: string; bio: string; avatar_url: string}>('/desk/setup/personal/my-profile')
      setProfile(p)
      setInfo({display_name: p.display_name === p.name ? '' : p.display_name, job_title: p.job_title, phone: p.phone, location: p.location, bio: p.bio, avatar_url: p.avatar_url})
    } catch (e) { setError((e as Error).message) }
  }, [])
  useEffect(() => { void load() }, [load])

  useEffect(() => {
    if (!groupId) return
    api<Record<string, unknown>>(`/desk/setup/personal/workstation?group_id=${groupId}`)
      // Pick only the editable fields: the record also carries server-owned
      // values (agent_id, legacy theme) that must never be sent back — the
      // strict save model rejects extras, which made every save fail (A2-C-2).
      .then(r => setWorkstation(prev => ({
        default_queue: typeof r.default_queue === 'string' ? r.default_queue : prev.default_queue,
        default_group_id: typeof r.default_group_id === 'number' ? r.default_group_id : prev.default_group_id,
        list_density: typeof r.list_density === 'string' ? r.list_density : prev.list_density,
        inspector_default_tab: typeof r.inspector_default_tab === 'string' ? r.inspector_default_tab : prev.inspector_default_tab,
        ticket_columns: Array.isArray(r.ticket_columns) ? r.ticket_columns as string[] : prev.ticket_columns,
      })))
      .catch(() => undefined)
  }, [groupId])

  if (!groupId) return <EmptyState compact title="No support group — a supervisor must grant access first."/>
  return (
    <div className="cx-setup-page">
      <GroupPicker groups={writable} groupId={groupId} onChange={setGroupId} />
      {error ? <p className="cx-setup-error" role="alert">{error}</p> : null}
      {notice ? <p className="cx-setup-notice" role="status">{notice}</p> : null}

      <Section title="My profile" blurb="Your profile as the workspace sees it.">
        {profile ? (
          <dl className="cx-setup-fields">
            <div><dt>Name</dt><dd>{profile.name}</dd></div>
            <div><dt>Display name</dt><dd>{profile.display_name}</dd></div>
            <div><dt>Role</dt><dd>{profile.manager ? 'Supervisor' : 'Agent'}</dd></div>
            <div><dt>Timezone</dt><dd>{profile.timezone}</dd></div>
            <div><dt>Job title</dt><dd>{profile.job_title || '—'}</dd></div>
            <div><dt>Location</dt><dd>{profile.location || '—'}</dd></div>
          </dl>
        ) : <LoadingState label="Loading your profile…"/>}
      </Section>

      <Section title="My information" blurb="Your own contact information.">
        <form className="cx-setup-form" onSubmit={async e => {
          e.preventDefault(); setError(''); setNotice('')
          try { await api('/desk/setup/personal/my-information', 'PUT', info); setNotice('Your information was saved.'); load() }
          catch (err) { setError((err as Error).message) }
        }}>
          <Field label="Display name"><input value={info.display_name} onChange={e => setInfo({...info, display_name: e.target.value})} placeholder={profile?.name || 'Your name'} /></Field>
          <Field label="Job title"><input value={info.job_title} onChange={e => setInfo({...info, job_title: e.target.value})} /></Field>
          <Field label="Phone"><input value={info.phone} onChange={e => setInfo({...info, phone: e.target.value})} /></Field>
          <Field label="Location"><input value={info.location} onChange={e => setInfo({...info, location: e.target.value})} /></Field>
          <Field label="Bio"><textarea rows={3} value={info.bio} onChange={e => setInfo({...info, bio: e.target.value})} /></Field>
          <Field label="Avatar URL" hint="https:// URL or site-relative path"><input value={info.avatar_url} onChange={e => setInfo({...info, avatar_url: e.target.value})} /></Field>
          <button className="cx-setup-primary" type="submit">Save my information</button>
        </form>
      </Section>

      <MySignature name={profile?.name || user.name || ''} />

      <NotificationSettings />

      <ApiTokens />

      <PersonalSecurity />

      <Section title="Workstation" blurb="Your own layout defaults: which queue opens first, how dense the list is, which inspector tab opens, and which ticket columns you see. Theme is shared with Preferences and applies immediately.">
        <form className="cx-setup-form" noValidate onSubmit={async e => {
          e.preventDefault(); setError(''); setNotice(''); setWorkstationErrors({})
          if (!workstation.ticket_columns.length) { setWorkstationErrors({ticket_columns: 'Choose at least one ticket column.'}); return }
          try {
            await api('/desk/setup/personal/workstation', 'PUT', {group_id: groupId, default_queue: workstation.default_queue, default_group_id: workstation.default_group_id, list_density: workstation.list_density, inspector_default_tab: workstation.inspector_default_tab, ticket_columns: workstation.ticket_columns})
            setNotice('Workstation defaults saved.')
          } catch (err) {
            // Field-level errors beside the field that failed, not a raw
            // banner at the top of the page (A2-C-2).
            const fields = err instanceof ApiError ? err.fieldErrors : {}
            if (/ticket column/i.test((err as Error).message)) fields.ticket_columns = (err as Error).message
            if (Object.keys(fields).length) setWorkstationErrors(fields)
            else setWorkstationErrors({form: (err as Error).message})
          }
        }}>
          <Field label="Default queue" error={workstationErrors.default_queue}><select value={workstation.default_queue} onChange={e => setWorkstation({...workstation, default_queue: e.target.value})}>
            <option value="my_tickets">My tickets</option><option value="unassigned">Unassigned</option><option value="all">All tickets</option><option value="mentions">Mentions</option>
          </select></Field>
          <Field label="List density" error={workstationErrors.list_density}><select value={workstation.list_density} onChange={e => setWorkstation({...workstation, list_density: e.target.value})}><option value="comfortable">Comfortable</option><option value="compact">Compact</option></select></Field>
          <Field label="Inspector tab" error={workstationErrors.inspector_default_tab}><select value={workstation.inspector_default_tab} onChange={e => setWorkstation({...workstation, inspector_default_tab: e.target.value})}><option value="details">Details</option><option value="activity">Activity</option><option value="time">Time</option><option value="links">Links</option></select></Field>
          <Field label="Theme preference" hint="Applies immediately across the workspace. You can also change it in Preferences."><select value={appearance} onChange={e => void changeAppearance(e.target.value as AppearancePreference)}><option value="auto">Auto</option><option value="light">Light</option><option value="dark">Dark</option></select></Field>
          <fieldset className="cx-setup-columns" aria-invalid={workstationErrors.ticket_columns ? true : undefined}><legend>Ticket columns</legend>
            {workstationErrors.ticket_columns ? <small className="cx-field-error" role="alert">{workstationErrors.ticket_columns}</small> : null}
            {TICKET_COLUMNS.map(col => (
              <label key={col.key}><input type="checkbox" checked={workstation.ticket_columns.includes(col.key)} onChange={e => setWorkstation({...workstation, ticket_columns: e.target.checked ? [...workstation.ticket_columns, col.key] : workstation.ticket_columns.filter(c => c !== col.key)})} /> {col.label}</label>
            ))}
          </fieldset>
          {workstationErrors.form ? <p className="cx-setup-error" role="alert">{workstationErrors.form}</p> : null}
          <button className="cx-setup-primary" type="submit">Save workstation</button>
        </form>
      </Section>
    </div>
  )
}
