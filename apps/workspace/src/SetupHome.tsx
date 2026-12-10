// Increment 26 — Setup home: the searchable Setup index plus the page
// switcher. Zoho's Setup home is a list of pages behind a search box;
// Priyo's version is the same shape with Priyo's own wording, sections
// and pages — and it says plainly where a page lives elsewhere
// (Automation → inc-25, Integrations → inc-27, Security admin → the
// existing admin_security pages) instead of linking to a blank page.
import {useEffect,useMemo,useState} from 'react'
import {ArrowLeft,Search,Settings} from 'lucide-react'
import type {Group,User} from './types'
import {searchSetupIndex} from './setupValidation'
import type {SetupPageId} from './setupValidation'
import SetupOrg from './SetupOrg'
import SetupPeople from './SetupPeople'
import SetupCustom from './SetupCustom'
import SetupData from './SetupData'
import SetupDev from './SetupDev'
import SetupPrivacy from './SetupPrivacy'
import SetupPersonal from './SetupPersonal'

const PAGES: {id: SetupPageId; title: string; blurb: string}[] = [
  {id: 'organisation', title: 'Organisation', blurb: 'Company, branding, business hours, holidays, products, happiness and the quality board.'},
  {id: 'people', title: 'People & access', blurb: 'Agents, teams, roles, profiles and data sharing.'},
  {id: 'custom', title: 'Customisation', blurb: 'Modules, layouts & fields, general settings, notifications, languages, skills, time tracking and templates.'},
  {id: 'data', title: 'Data', blurb: 'Sandbox, backups, migration, bulk action log, exports and the recycle bin.'},
  {id: 'dev', title: 'Developer', blurb: 'Connections, functions, webhooks, mobile and extensions.'},
  {id: 'privacy', title: 'Privacy & security', blurb: 'Data subject requests, read receipts, audit log, attachments, trusted domains, recipients, anonymization and allow/block lists.'},
  {id: 'personal', title: 'Personal', blurb: 'Your profile, your information and your workstation defaults.'},
]

const ELSEWHERE = [
  {title: 'Automation', note: 'Workflows, assignment rules, processes, SLA, supervisor rules, support plans and schedules live in the Automation build (inc-25).'},
  {title: 'Channels', note: 'Email, phone, chat, help centre, instant messaging, social, web forms and community setup live with their channel owners — email is native Zammad, chat and widget settings already exist.'},
  {title: 'Integrations', note: 'The marketplace and third-party integrations live in the Ecosystem build (inc-27).'},
  {title: 'Security admin', note: 'SSO, MFA, session policy and masking already have admin pages (admin_security) — Priyo is ahead of Zoho here, so they are not rebuilt.'},
  {title: 'Assistant', note: 'AI features live behind the provider interface with no live provider chosen yet — see the AI evaluation programme, not a Setup page.'},
]

export default function SetupHome({user, groups}: {user: User; groups: Group[]}) {
  const [query, setQuery] = useState('')
  const [page, setPage] = useState<SetupPageId | null>(null)

  useEffect(() => {
    const hash = window.location.hash.replace(/^#setup\/?/, '')
    if (hash && PAGES.some(p => p.id === hash)) setPage(hash as SetupPageId)
  }, [])

  const results = useMemo(() => searchSetupIndex(query), [query])
  const grouped = useMemo(() => {
    const out: {section: string; entries: ReturnType<typeof searchSetupIndex>}[] = []
    for (const entry of results) {
      const group = out.find(g => g.section === entry.section)
      if (group) group.entries.push(entry)
      else out.push({section: entry.section, entries: [entry]})
    }
    return out
  }, [results])

  if (page) {
    const current = PAGES.find(p => p.id === page)
    return (
      <div className="cx-setup-home">
        <button className="cx-setup-back" type="button" onClick={() => { setPage(null); window.location.hash = '#setup' }}><ArrowLeft size={14} /> Back to Setup</button>
        <h2>{current?.title}</h2>
        <p className="cx-setup-subtitle">{current?.blurb}</p>
        {page === 'organisation' ? <SetupOrg user={user} groups={groups} /> : null}
        {page === 'people' ? <SetupPeople user={user} groups={groups} /> : null}
        {page === 'custom' ? <SetupCustom user={user} groups={groups} /> : null}
        {page === 'data' ? <SetupData user={user} groups={groups} /> : null}
        {page === 'dev' ? <SetupDev user={user} groups={groups} /> : null}
        {page === 'privacy' ? <SetupPrivacy user={user} groups={groups} /> : null}
        {page === 'personal' ? <SetupPersonal user={user} groups={groups} /> : null}
      </div>
    )
  }

  return (
    <div className="cx-setup-home">
      <header className="cx-setup-header">
        <h2><Settings size={20} aria-hidden="true" /> Setup</h2>
        <p>Every setting for this workspace, in one place. Search below, or pick a section.</p>
      </header>
      <label className="cx-setup-search">
        <Search size={16} aria-hidden="true" />
        <input value={query} onChange={e => setQuery(e.target.value)} placeholder="Search in Setup — try “holiday”, “webhook” or “erasure”" aria-label="Search in Setup" />
      </label>
      {query && results.length === 0 ? <p className="cx-setup-empty">Nothing in Setup matches “{query}”.</p> : null}
      {grouped.map(group => (
        <section key={group.section} className="cx-setup-index-group">
          <h3>{group.section}</h3>
          {group.section === 'Admin shortcuts' ? <p className="cx-setup-subtitle">Team, access and automation live outside Setup — these go straight there.</p> : null}
          <ul className="cx-setup-index">
            {group.entries.map(entry => (
              <li key={entry.id}>
                {entry.href ? (
                  <a href={entry.href} onClick={e => {
                    // A shortcut back into Setup (Team & access) opens the
                    // page in place, as the old hardcoded shortcut did —
                    // SetupHome only reads the hash on mount, so a plain
                    // hash navigation would leave the home view showing.
                    const setupPage = entry.href!.replace(/^#setup\//, '')
                    if (entry.href!.startsWith('#setup/') && PAGES.some(p => p.id === setupPage)) {
                      e.preventDefault()
                      setPage(setupPage as SetupPageId)
                      window.location.hash = entry.href!
                    }
                  }}><strong>{entry.title}</strong><span>{entry.blurb}</span></a>
                ) : (
                  <button type="button" onClick={() => { setPage(entry.page!); window.location.hash = `#setup/${entry.page}` }}>
                    <strong>{entry.title}</strong><span>{entry.blurb}</span>
                  </button>
                )}
              </li>))}
          </ul>
        </section>
      ))}
      {!query ? (
        <section className="cx-setup-index-group">
          <h3>Lives elsewhere</h3>
          <ul className="cx-setup-index cx-setup-elsewhere">
            {ELSEWHERE.map(item => <li key={item.title}><strong>{item.title}</strong><span>{item.note}</span></li>)}
          </ul>
        </section>
      ) : null}
      {!query ? (
        <section className="cx-setup-index-group" aria-label="What's new in Priyo CX">
          <h3>What&apos;s new in Priyo CX</h3>
          <ul className="cx-setup-index">
            <li><strong>10 Dec 2026</strong><span>Top navigation with labels, replacing the icon-only rail.</span></li>
            <li><strong>10 Dec 2026</strong><span>Unread tickets now show a green dot in the queue.</span></li>
            <li><strong>10 Dec 2026</strong><span>SLA policies can be deleted from Operations › SLA policies.</span></li>
          </ul>
          <p className="cx-setup-subtitle"><a href="#knowledge">Documentation</a></p>
        </section>
      ) : null}
    </div>
  )
}
