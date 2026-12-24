// Increment 26 — Setup: People (agents read-only from native Zammad,
// teams, roles catalogue, profiles, data sharing).
import {useEffect,useState} from 'react'
import {EmptyState,LoadingState} from './States'
import {Plus,Search,Trash2,Users} from 'lucide-react'
import {api} from './types'
import type {Group,User} from './types'
import {Field,GroupPicker,InlineField,Section,Toggle,useSetupList,useWritableGroups,setupDelete,ListError} from './SetupShared'
import {label, text} from './present'
import TeamMembers from './TeamMembers'
import SetupRoles from './SetupRoles'

type Named = {id: string; data?: Record<string, unknown>; name?: string; description?: string; rule?: string; active?: boolean}

/* Stored records arrive as {id, data: {name, ...}}; the seeded roles
   arrive flat as {id, name, ...} with no data object. Reading
   item.data.name straight crashed the whole workspace on Setup ›
   People (the seeded CEO/Manager/Agent roles have no data). These
   helpers read either shape. */
const itemName = (item: Named) => text(item.data?.name ?? item.name, 'Unnamed')
const itemDesc = (item: Named) => text(item.data?.description ?? item.description, '')
const itemRule = (item: Named) => label(item.data?.rule ?? item.rule, 'No rule set')
const itemActive = (item: Named) => Boolean(item.data?.active ?? item.active ?? false)
type Agent = {id: number; name: string; email: string; active: boolean; roles: string[]}

export default function SetupPeople({user, groups}: {user: User; groups: Group[]}) {
  const {writable, canManage} = useWritableGroups(user, groups)
  const [groupId, setGroupId] = useState(writable[0]?.id || 0)
  useEffect(() => { if (!groupId && writable[0]) setGroupId(writable[0].id) }, [groupId, writable])
  const [notice, setNotice] = useState('')
  const [error, setError] = useState('')
  const [teamAssign, setTeamAssign] = useState(true)

  const teams = useSetupList<Named>('/desk/setup/people/teams', groupId)
  const profiles = useSetupList<Named>('/desk/setup/people/profiles', groupId)
  const sharing = useSetupList<Named>('/desk/setup/people/data-sharing', groupId)

  const [agentQuery, setAgentQuery] = useState('')
  const [agents, setAgents] = useState<Agent[]>([])
  const [agentsLoading, setAgentsLoading] = useState(false)
  const [teamName, setTeamName] = useState('')
  const [teamDesc, setTeamDesc] = useState('')
  const [profileName, setProfileName] = useState('')
  const [shareName, setShareName] = useState('')
  const [shareRule, setShareRule] = useState('group_only')

  useEffect(() => {
    if (!groupId) return
    api<{enabled: boolean}>(`/desk/setup/people/team-assignment?group_id=${groupId}`)
      .then(r => setTeamAssign(r.enabled)).catch(() => undefined)
  }, [groupId])

  async function searchAgents(e: React.FormEvent) {
    e.preventDefault()
    if (agentQuery.trim().length < 2) { setError('Type at least 2 characters to search agents.'); return }
    setAgentsLoading(true); setError('')
    try {
      const res = await api<{items: Agent[]}>(`/desk/setup/people/agents?q=${encodeURIComponent(agentQuery.trim())}`)
      setAgents(res.items)
    } catch (err) { setError((err as Error).message) } finally { setAgentsLoading(false) }
  }

  async function create(kind: string, body: Record<string, unknown>, reload: () => void, what: string, reset: () => void) {
    if (!canManage) return
    setError(''); setNotice('')
    try {
      await api(`/desk/setup/people/${kind}`, 'POST', {group_id: groupId, ...body})
      reset(); reload(); setNotice(`${what} created.`)
    } catch (err) { setError((err as Error).message) }
  }

  async function remove(kind: string, id: string, reload: () => void, what: string) {
    if (!canManage) return
    setError(''); setNotice('')
    try { await setupDelete(`/desk/setup/people/${kind}/${id}/delete`, groupId); reload(); setNotice(`${what} removed (kept in the recycle bin).`) }
    catch (err) { setError((err as Error).message) }
  }

  if (!groupId) return <EmptyState compact title="No writable support group — a supervisor must grant access first."/>
  return (
    <div className="cx-setup-page">
      <GroupPicker groups={writable} groupId={groupId} onChange={setGroupId} />
      {error ? <p className="cx-setup-error" role="alert">{error}</p> : null}
      {notice ? <p className="cx-setup-notice" role="status">{notice}</p> : null}

      <Section title="Agents" blurb="Your Priyo Helpdesk agent directory. To add, change or switch off an agent, use Staff and departments.">
        <form className="cx-setup-inline" onSubmit={searchAgents}>
          <InlineField label="Search agents"><input value={agentQuery} onChange={e => setAgentQuery(e.target.value)} placeholder="Name" /></InlineField>
          <button className="cx-setup-primary" type="submit"><Search size={14} /> Search</button>
        </form>
        {agentsLoading ? <LoadingState>Searching…</LoadingState> : agents.length === 0 ? <EmptyState compact title="Search above to list agents."/> : (
          <ul className="cx-setup-list">{agents.map(a => (
            <li key={a.id}><strong>{a.name}</strong><span>{a.email || 'No email'} · {a.roles.map(r => label(r)).join(', ') || 'Agent'}</span><span>{a.active ? 'Active' : 'Inactive'}</span></li>))}
          </ul>)}
      </Section>

      <Section title="Teams" blurb="A ticket can be given to a team from the conversation. It moves to this department and goes to a member in turn, or waits unassigned for the team. Team assignment can be switched off for the whole department.">
        <Toggle checked={teamAssign} disabled={!canManage} onChange={async v => {
          setError('')
          try { await api('/desk/setup/people/team-assignment', 'PUT', {group_id: groupId, enabled: v}); setTeamAssign(v); setNotice(`Team assignment ${v ? 'enabled' : 'disabled'}.`) }
          catch (err) { setError((err as Error).message) }
        }} label="Team assignment" />
        {teams.loading ? <LoadingState>Loading…</LoadingState> : teams.error ? <ListError error={teams.error} onRetry={() => void teams.load()} /> : teams.items.length === 0 ? <EmptyState compact title="No teams yet."/> : (
          <ul className="cx-setup-list">{teams.items.map(item => (
            <li key={item.id} className="cx-team-row"><strong>{itemName(item)}</strong><span>{itemDesc(item)}</span>
              <span className="cx-setup-row-actions"><button type="button" disabled={!canManage} onClick={() => void remove('teams', item.id, teams.load, 'Team')} aria-label={`Delete ${itemName(item)}`}><Trash2 size={14} /></button></span>
              <TeamMembers team={item} groupId={groupId} canManage={canManage} onSaved={m => { setError(''); setNotice(m); teams.load() }} onError={m => { setNotice(''); setError(m) }} /></li>))}
          </ul>)}
        <form className="cx-setup-form" onSubmit={e => { e.preventDefault(); void create('teams', {name: teamName.trim(), description: teamDesc.trim(), sources: [], member_ids: []}, teams.load, 'Team', () => { setTeamName(''); setTeamDesc('') }) }}>
          <Field label="Team name" required><input value={teamName} disabled={!canManage} onChange={e => setTeamName(e.target.value)} /></Field>
          <Field label="Description"><input value={teamDesc} disabled={!canManage} onChange={e => setTeamDesc(e.target.value)} /></Field>
          <button className="cx-setup-primary" type="submit" disabled={!canManage}><Users size={14} /> New team</button>
        </form>
      </Section>

      <SetupRoles />

      <Section title="Profiles" blurb="Permission profiles set which modules each profile can read or change. Roles still decide the underlying access.">
        {profiles.loading ? <LoadingState>Loading…</LoadingState> : profiles.error ? <ListError error={profiles.error} onRetry={() => void profiles.load()} /> : profiles.items.length === 0 ? <EmptyState compact title="No profiles yet."/> : (
          <ul className="cx-setup-list">{profiles.items.map(item => (
            <li key={item.id}><strong>{itemName(item)}</strong><span>{itemDesc(item)}</span>
              <span className="cx-setup-row-actions"><button type="button" disabled={!canManage} onClick={() => void remove('profiles', item.id, profiles.load, 'Profile')} aria-label={`Delete ${itemName(item)}`}><Trash2 size={14} /></button></span></li>))}
          </ul>)}
        <form className="cx-setup-inline" onSubmit={e => { e.preventDefault(); void create('profiles', {name: profileName.trim(), description: '', based_on_role: '', permissions: {}}, profiles.load, 'Profile', () => setProfileName('')) }}>
          <InlineField label="Profile name" required><input required value={profileName} disabled={!canManage} onChange={e => setProfileName(e.target.value)} /></InlineField>
          <button className="cx-setup-primary" type="submit" disabled={!canManage}><Plus size={14} /> New profile</button>
        </form>
      </Section>

      <Section title="Data sharing" preview blurb="Who can see which group’s tickets. Preview — rules are recorded here; department access still decides what each person sees.">
        {sharing.loading ? <LoadingState>Loading…</LoadingState> : sharing.error ? <ListError error={sharing.error} onRetry={() => void sharing.load()} /> : sharing.items.length === 0 ? <EmptyState compact title="No data-sharing rules yet — each group sees only its own tickets."/> : (
          <ul className="cx-setup-list">{sharing.items.map(item => (
            <li key={item.id}><strong>{itemName(item)}</strong><span>{itemRule(item)} · {itemActive(item) ? 'Active' : 'Inactive'}</span>
              <span className="cx-setup-row-actions"><button type="button" disabled={!canManage} onClick={() => void remove('data-sharing', item.id, sharing.load, 'Rule')} aria-label={`Delete ${itemName(item)}`}><Trash2 size={14} /></button></span></li>))}
          </ul>)}
        <form className="cx-setup-inline" onSubmit={e => { e.preventDefault(); void create('data-sharing', {name: shareName.trim(), rule: shareRule, applies_to: [], active: true}, sharing.load, 'Data-sharing rule', () => setShareName('')) }}>
          <InlineField label="Rule name" required><input required value={shareName} disabled={!canManage} onChange={e => setShareName(e.target.value)} /></InlineField>
          <InlineField label="Sharing rule"><select value={shareRule} disabled={!canManage} onChange={e => setShareRule(e.target.value)}>
            <option value="group_only">This group only</option><option value="all_groups">All groups</option><option value="team_only">Team only</option>
          </select></InlineField>
          <button className="cx-setup-primary" type="submit" disabled={!canManage}><Plus size={14} /> New rule</button>
        </form>
      </Section>
    </div>
  )
}
