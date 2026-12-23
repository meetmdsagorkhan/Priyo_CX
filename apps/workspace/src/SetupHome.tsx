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
import SetupHelpdesk from './SetupHelpdesk'
import SetupChannels from './SetupChannels'
import SetupImport from './SetupImport'

const PAGES: {id: SetupPageId; title: string; blurb: string}[] = [
  {id: 'organisation', title: 'Organisation', blurb: 'Company, branding, business hours, holidays, products, happiness and the quality board.'},
  {id: 'people', title: 'People & access', blurb: 'Agents, teams, roles, profiles and data sharing.'},
  {id: 'custom', title: 'Customisation', blurb: 'Modules, layouts & fields, general settings, notifications, languages, skills, time tracking and templates.'},
  {id: 'data', title: 'Data', blurb: 'Sandbox, backups, migration, bulk action log, exports and the recycle bin.'},
  {id: 'dev', title: 'Developer', blurb: 'Connections, functions, webhooks, mobile and extensions.'},
  {id: 'privacy', title: 'Privacy & security', blurb: 'Data subject requests, read receipts, audit log, attachments, trusted domains, recipients, anonymization and allow/block lists.'},
  {id: 'personal', title: 'Personal', blurb: 'Your profile, your information and your workstation defaults.'},
]

// Only when Priyo Helpdesk runs on its own core (no Zammad): staff, email, saved replies, switches, two-step sign-in.
const HELPDESK_PAGE = {id: 'helpdesk' as SetupPageId, title: 'Helpdesk', blurb: 'Staff and departments, saved replies, helpdesk switches and your two-step sign-in.'}
const IMPORT_PAGE = {id: 'import' as SetupPageId, title: 'Import', blurb: 'Copy your history in from Zendesk: customers, organisations, tickets, conversations and files. Zendesk is only read, and no customer is contacted.'}
const CHANNELS_PAGE = {id: 'channels' as SetupPageId, title: 'Channels', blurb: 'Email (IMAP and SMTP), WhatsApp, Messenger, Instagram, Telegram, website chat, the send log, and advanced settings.'}

const ELSEWHERE = [
  {title: 'Automation', note: 'Workflows, assignment rules, processes, SLA, supervisor rules, support plans and schedules are under Operations › Automation.'},
  {title: 'Channels', note: 'Email, WhatsApp, Messenger, Instagram, Telegram, website chat and the API channel are set up in Setup › Channels; the help widget has its own settings page.'},
  {title: 'Integrations', note: 'The marketplace and third-party integrations are under Marketplace.'},
  {title: 'Security admin', note: 'Two-step sign-in is set up per person in Setup › Helpdesk; staff accounts and roles are in Setup › Helpdesk › Staff.'},
  {title: 'Assistant', note: 'AI assistance is not switched on yet. Its quality checks run in the AI evaluation programme.'},
]

export default function SetupHome({user, groups, localCore = false}: {user: User; groups: Group[]; localCore?: boolean}) {
  const pages = localCore ? [HELPDESK_PAGE, CHANNELS_PAGE, IMPORT_PAGE, ...PAGES] : PAGES
  const [query, setQuery] = useState('')
  const [page, setPage] = useState<SetupPageId | null>(null)

  useEffect(() => {
    // Follow the address: links to #setup/<page> (top bar, notifications) and Back work while Setup is open.
    const sync = () => {
      if (!window.location.hash.startsWith('#setup')) return
      const hash = window.location.hash.replace(/^#setup\/?/, '').split('?')[0]
      setPage(hash && pages.some(p => p.id === hash) ? hash as SetupPageId : null)
    }
    sync()
    window.addEventListener('hashchange', sync)
    return () => window.removeEventListener('hashchange', sync)
  }, [localCore])

  const results = useMemo(() => searchSetupIndex(query).filter(entry => localCore || (entry.page !== 'helpdesk' && entry.page !== 'channels' && entry.page !== 'import')), [query, localCore])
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
    const current = pages.find(p => p.id === page)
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
        {page === 'helpdesk' && localCore ? <SetupHelpdesk /> : null}
        {page === 'channels' && localCore ? <SetupChannels /> : null}
        {page === 'import' && localCore ? <SetupImport /> : null}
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
                    if (entry.href!.startsWith('#setup/') && pages.some(p => p.id === setupPage)) {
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
        <section className="cx-setup-index-group" aria-label="What's new in Priyo Helpdesk">
          <h3>What&apos;s new in Priyo Helpdesk</h3>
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
