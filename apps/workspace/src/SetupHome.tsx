// Increment 26 — Setup home: the searchable Setup index plus the page
// switcher. Zoho's Setup home is a list of pages behind a search box;
// Priyo's version is the same shape with Priyo's own wording, sections
// and pages — and it says plainly where a page lives elsewhere
// (Automation → inc-25, Integrations → inc-27, Security admin → the
// existing admin_security pages) instead of linking to a blank page.
import {useEffect,useMemo,useRef,useState} from 'react'
import {EmptyState} from './States'
import {ArrowLeft,Search,Settings} from 'lucide-react'
import type {Group,User} from './types'
import {searchSetupIndex, SETUP_INDEX} from './setupValidation'
import {PreviewBadge} from './SetupShared'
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
const CHANNELS_PAGE = {id: 'channels' as SetupPageId, title: 'Channels', blurb: 'Connect email with Google or Microsoft (OAuth), a forwarding address, SendGrid, or SMTP (Advanced); plus WhatsApp, Messenger, Instagram, Telegram, website chat and the send log.'}

const ELSEWHERE = [
  {title: 'Automation', note: 'Workflows, assignment rules, processes, SLA, supervisor rules, support plans and schedules.', href: '#operations/automation'},
  {title: 'Channels', note: 'Email (Google/Microsoft OAuth, forwarding, SendGrid, SMTP Advanced), WhatsApp, Messenger, Instagram, Telegram and website chat.', href: '#setup/channels/email'},
  {title: 'Marketplace', note: 'Preview — not live. Extensions and integrations you can look at; nothing connects to a live service yet.', href: '#marketplace'},
  {title: 'Staff and departments', note: 'Invite staff, set department access and switch people off.', href: '#setup/helpdesk/staff-and-departments'},
  {title: 'Assistant', note: 'Preview — not live. AI assistance is not switched on yet.', href: '#marketplace/assistant'},
]

export default function SetupHome({user, groups, localCore = false}: {user: User; groups: Group[]; localCore?: boolean}) {
  const pages = localCore ? [HELPDESK_PAGE, CHANNELS_PAGE, IMPORT_PAGE, ...PAGES] : PAGES
  const [query, setQuery] = useState('')
  const [page, setPage] = useState<SetupPageId | null>(null)
  const [anchor, setAnchor] = useState<string | null>(null)
  const containerRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    // Follow the address: #setup/<page>/<section> deep-links land on the
    // named section (D20); #setup/<page> and Back keep working.
    const sync = () => {
      if (!window.location.hash.startsWith('#setup')) return
      const parts = window.location.hash.replace(/^#setup\/?/, '').split('?')[0].split('/').filter(Boolean)
      const nextPage = parts[0] && pages.some(p => p.id === parts[0]) ? parts[0] as SetupPageId : null
      setPage(nextPage)
      setAnchor(nextPage && parts[1] ? parts[1] : null)
    }
    sync()
    window.addEventListener('hashchange', sync)
    return () => window.removeEventListener('hashchange', sync)
  }, [localCore])

  // D46 + D20 / A2-C-1: a route change starts at the top, except an anchor
  // landing which scrolls its section into view and highlights it.
  // Deterministic landing: sections render before their data arrives, so
  // content above the target keeps growing after the first scroll and a
  // one-shot scrollIntoView lands wherever the layout happened to be
  // (Send log / Advanced never landed; Helpdesk/Channels ~half the time).
  // Keep re-aligning the target to the top of the Setup scroller — only
  // that scroller, never the document, so the top nav stays put — until
  // its position and the page height are stable, the user takes over, or
  // a bounded settle window passes.
  // Two residues the first version missed (retest item 8):
  //  - Email / Telegram live inside a closed <details> ("Advanced
  //    legacy"). A closed details still reports phantom geometry for its
  //    children, so aligning to the rect "landed" on paper while the
  //    user saw Inbox settings / Website chat and the Email section
  //    stayed hidden. Open every ancestor <details> before measuring.
  //  - A 350ms quiet window is not "loading finished": one slow section
  //    fetch (website chat, inbox settings) can land after the others
  //    settle and push Advanced / Send log thousands of px down. Require
  //    a longer quiet window AND a minimum dwell before giving up, and
  //    cancel on pointerdown too, so a user who starts working in the
  //    section is never yanked by a late correction.
  useEffect(() => {
    const container = containerRef.current
    if (!container) return
    if (!anchor) { container.scrollTo({top: 0}); return }
    let raf = 0
    let highlightTimer = 0
    let userMoved = false
    const cancel = () => { userMoved = true }
    container.addEventListener('wheel', cancel, {passive: true})
    container.addEventListener('touchstart', cancel, {passive: true})
    container.addEventListener('pointerdown', cancel, {passive: true})
    container.addEventListener('keydown', cancel)
    const started = performance.now()
    let stableSince = 0
    let lastTop = Number.NaN
    let lastHeight = -1
    const tick = () => {
      if (userMoved) return
      const target = container.querySelector<HTMLElement>(`#setup-section-${anchor}`)
      if (target) {
        // Reveal a target folded inside a closed <details> (Email /
        // Telegram under "Advanced legacy") before measuring it.
        for (let node: HTMLElement | null = target; node && node !== container; node = node.parentElement) {
          if (node instanceof HTMLDetailsElement && !node.open) node.open = true
        }
        const offset = target.getBoundingClientRect().top - container.getBoundingClientRect().top
        const max = Math.max(0, container.scrollHeight - container.clientHeight)
        const desired = Math.max(0, Math.min(container.scrollTop + offset - 12, max))
        if (Math.abs(container.scrollTop - desired) > 2) container.scrollTo({top: desired})
        if (!target.classList.contains('cx-setup-section-highlight')) {
          target.classList.add('cx-setup-section-highlight')
          highlightTimer = window.setTimeout(() => target.classList.remove('cx-setup-section-highlight'), 2400)
        }
        const settledTop = Math.round(target.getBoundingClientRect().top - container.getBoundingClientRect().top)
        if (settledTop === lastTop && container.scrollHeight === lastHeight) {
          if (!stableSince) stableSince = performance.now()
          // Quiet for 2s and at least 7s since landing: slow section
          // fetches arrive in steps seconds apart (measured gaps of
          // 1.6–1.8s with delayed channel endpoints), and any shorter
          // window ends the watch mid-loading. The watch only ever
          // corrects drift of the landed section, and any wheel, touch,
          // pointer or key input cancels it at once, so a user who has
          // taken over is never yanked.
          if (performance.now() - stableSince > 2000 && performance.now() - started > 7000) return
        } else {
          stableSince = 0
          lastTop = settledTop
          lastHeight = container.scrollHeight
        }
      }
      if (performance.now() - started < 20000) raf = window.requestAnimationFrame(tick)
    }
    raf = window.requestAnimationFrame(tick)
    return () => {
      window.cancelAnimationFrame(raf)
      window.clearTimeout(highlightTimer)
      container.querySelectorAll('.cx-setup-section-highlight').forEach(el => el.classList.remove('cx-setup-section-highlight'))
      container.removeEventListener('wheel', cancel)
      container.removeEventListener('touchstart', cancel)
      container.removeEventListener('pointerdown', cancel)
      container.removeEventListener('keydown', cancel)
    }
  }, [page, anchor])

  const openEntry = (entryPage: SetupPageId, entryAnchor?: string) => {
    setPage(entryPage)
    setAnchor(entryAnchor ?? null)
    window.location.hash = entryAnchor ? `#setup/${entryPage}/${entryAnchor}` : `#setup/${entryPage}`
  }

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
    const card = anchor ? SETUP_INDEX.find(e => e.page === page && e.anchor === anchor) : undefined
    return (
      <div className="cx-setup-home" ref={containerRef}>
        <button className="cx-setup-back" type="button" onClick={() => { setPage(null); setAnchor(null); window.location.hash = '#setup' }}><ArrowLeft size={14} /> Back to Setup</button>
        <p className="cx-setup-breadcrumb">Setup › {current?.title}</p>
        <h2>{card ? card.title : current?.title}{card?.preview ? <> <PreviewBadge /></> : null}</h2>
        <p className="cx-setup-subtitle">{card ? card.blurb : current?.blurb}</p>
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
    <div className="cx-setup-home" ref={containerRef}>
      <header className="cx-setup-header">
        <h2><Settings size={20} aria-hidden="true" /> Setup</h2>
        <p>Every setting for this workspace, in one place. Search below, or pick a section.</p>
      </header>
      <label className="cx-setup-search">
        <Search size={16} aria-hidden="true" />
        <input value={query} onChange={e => setQuery(e.target.value)} placeholder="Search in Setup — try “holiday”, “webhook” or “erasure”" aria-label="Search in Setup" />
      </label>
      {query && results.length === 0 ? <EmptyState compact>Nothing in Setup matches “{query}”.</EmptyState> : null}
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
                    const parts = entry.href!.replace(/^#setup\//, '').split('/')
                    if (entry.href!.startsWith('#setup/') && pages.some(p => p.id === parts[0])) {
                      e.preventDefault()
                      openEntry(parts[0] as SetupPageId, parts[1])
                    }
                  }}><strong>{entry.title}{entry.preview ? <> <PreviewBadge /></> : null}</strong><span>{entry.blurb}</span></a>
                ) : (
                  <button type="button" onClick={() => openEntry(entry.page!, entry.anchor)}>
                    <strong>{entry.title}{entry.preview ? <> <PreviewBadge /></> : null}</strong><span>{entry.blurb}</span>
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
            {ELSEWHERE.map(item => <li key={item.title}><a href={item.href}><strong>{item.title}</strong><span>{item.note}</span></a></li>)}
          </ul>
        </section>
      ) : null}
    </div>
  )
}
