/* UI redesign — Apple-level rebuild (DESIGN-SPEC.md): static wiring checks,
 * no DOM, no network. Live behaviour (sidebar states, drawer close with the
 * same toggle at 768px, pixel checks at 1920/1440/1280/768/390) is verified
 * against the running preview with Playwright; these tests pin the wiring
 * so a later edit cannot silently drop it. */
import {test} from 'node:test'
import assert from 'node:assert/strict'
import {readFile} from 'node:fs/promises'

async function read(relative) {
  return readFile(new URL(relative, import.meta.url), 'utf8')
}

const app = await read('../src/App.tsx')
const desk = await read('../src/TicketDesk.tsx')
const nav = await read('../src/InboxNavigation.tsx')
const views = await read('../src/TicketViews.tsx')
const topBar = await read('../src/TopBar.tsx')
const operations = await read('../src/Operations.tsx')
const modal = await read('../src/useModalPanel.ts')
const notices = await read('../src/NoticesView.tsx')
const charts = await read('../src/charts.tsx')
const css = await read('../src/ui-redesign.css')
const system = await read('../src/design-system.css')
const kb21 = await read('../src/zoho-inc21.css')
const main = await read('../src/main.tsx')
const liveChat = await read('../src/LiveChatPanel.tsx')
const launcher = await read('../src/AppLauncher.tsx')
const topnavCss = await read('../src/ui-topnav.css')

/* Layout redesign round 2 (Dec 2026): the left vertical rail and its
 * Expanded -> Rail -> Hidden toggle cycle are removed, superseded by
 * the top navigation. These tests pin the removal — no rail element, no
 * sidebar state, no toggle cycle anywhere in the shell — and the new
 * wiring: TopBar carries labelled module links, the ticket-views
 * sidebar is docked (always expanded) at desktop and a drawer below
 * 1100px opened by one obvious button. */
test('§1 (round 2): no product rail and no sidebar toggle cycle survive', () => {
  assert.ok(!app.includes('desk-rail'), 'the product rail survives in App')
  assert.ok(!app.includes('rail-sidebar-toggle'), 'the rail sidebar toggle survives')
  assert.ok(!app.includes('SIDEBAR_STATE_KEY'), 'sidebar state persistence survives')
  assert.ok(!app.includes('cycleSidebar'), 'sidebar cycle survives')
  assert.ok(!app.includes('Collapse ticket views'), 'expanded-state toggle label survives')
  assert.ok(!app.includes('Hide ticket views'), 'rail-state toggle label survives')
  assert.ok(!app.includes('Show ticket views'), 'hidden-state toggle label survives')
  assert.ok(!app.includes("e.key!=='['"), 'Ctrl/Cmd+[ sidebar shortcut survives')
  assert.ok(!desk.includes('Toggle ticket views'), 'a "Toggle ticket views" button survives in TicketDesk')
  assert.ok(!liveChat.includes('Toggle ticket views'), 'a "Toggle ticket views" button survives in LiveChatPanel')
  assert.ok(!desk.includes('sidebarState'), 'TicketDesk still takes a sidebar state')
  assert.ok(!desk.includes('railToggleRef'), 'TicketDesk still takes a rail toggle ref')
})

test('§1 (round 2): the top bar is the product navigation, with labels', () => {
  assert.ok(app.includes('<TopBar user={user} preview={preview} section={section}'), 'App does not pass the section to TopBar')
  assert.ok(topBar.includes('topnav-nav'), 'top navigation row missing')
  assert.ok(topBar.includes('topnav-brand'), 'Priyo brand missing from the top bar')
  for (const label of ['Tickets', 'Customers', 'Knowledge', 'Reports', 'Headquarters', 'Team Feeds', 'Contracts', 'Social', 'Activities', 'Marketplace', 'Setup', 'Operations', 'Action items']) {
    assert.ok(topBar.includes(`label:'${label}'`), `top nav has no labelled link for ${label}`)
  }
  assert.ok(topBar.includes('<span>{item.label}</span>'), 'nav links do not render their label in a span next to the icon')
  assert.ok(topBar.includes("href:'#tickets'") || topBar.includes('href="#tickets"'), 'Tickets link missing')
  assert.ok(topBar.includes("href:'#operations/notifications'") || topBar.includes('href="#operations/notifications"'), 'Action items link missing')
})

test('§1 (round 2): ticket views stay docked at desktop, drawer below 1100px', () => {
  assert.ok(desk.includes('mode="expanded"'), 'ticket views are not always expanded')
  assert.ok(desk.includes('hiddenPane={false}'), 'ticket views can still be hidden')
  assert.ok(desk.includes('inbox-views-open'), 'drawer open control missing from the queue header')
  assert.ok(desk.includes('aria-label="Open ticket views"'), 'drawer open control has no label')
  assert.ok(liveChat.includes('inbox-views-open'), 'drawer open control missing from live chat')
  assert.ok(!desk.includes('inbox-nav-toggle'), 'the old queue Views toggle class survives in TicketDesk')
  assert.ok(!liveChat.includes('inbox-nav-toggle'), 'the old queue Views toggle class survives in LiveChatPanel')
})

test('§1.5: useModalPanel never inerts the owning trigger', () => {
  assert.ok(modal.includes('trigger'), 'useModalPanel takes no trigger')
  assert.ok(modal.includes('containsTrigger'), 'trigger exclusion missing')
  assert.ok(!modal.includes('while(branch.parentElement&&branch.parentElement!==document.body){for(const sibling of Array.from(branch.parentElement.children)){if(sibling!==branch&&sibling instanceof HTMLElement)background.push(sibling)}'),
    'old blanket-inert walk survives')
  assert.ok(desk.includes('useModalPanel(viewsPanel,navigationOpen,onCloseNavigation,viewsTriggers)'), 'views drawer does not pass its triggers')
  assert.ok(desk.includes('useModalPanel(panel,compact&&context&&!!conversation,()=>setContext(false),inspectorToggleRef)'), 'inspector does not pass its trigger')
  assert.ok(desk.includes('aria-label="Open ticket views"'), 'narrow drawer button is not the labelled Views button')
  assert.ok(desk.includes("shortcutLabel('I')"), 'inspector shortcut hint missing (D18 platform label)')
})

/* PR #9 follow-up F1/F2: the 768px drawer opened as an icon-only rail
 * and could not be closed with the same toggle (the fixed drawer
 * covered the queue toggle; the rail toggle was inerted). Round 2: the
 * rail is gone, so the drawer is always expanded — the guard rules in
 * ui-redesign.css stay as a safety net, but nothing can put the pane
 * into rail mode any more. */
test('F1: the narrow views drawer renders expanded, never as an icon rail', () => {
  assert.ok(desk.includes('mode="expanded"'), 'open narrow drawer still inherits a sidebar mode')
  assert.ok(css.includes('.desk-menu-open .desk-views-rail .desk-workspace-name>div,'), 'drawer rail guard does not restore the workspace name')
  assert.ok(css.includes('.desk-menu-open .desk-views.desk-views-rail nav button span{position:static;'), 'drawer rail guard does not restore view label spans')
  assert.ok(css.includes('.desk-menu-open .desk-views-rail .inbox-folder-link{justify-content:flex-start;font-size:13px;'), 'drawer rail guard does not restore channel labels')
  assert.ok(css.includes('.desk-menu-open .desk-views-rail .department-filter{font-size:13px}'), 'drawer rail guard does not restore department labels')
})

test('F2: the open drawer starts below the queue header so its toggle stays clickable', () => {
  assert.ok(desk.includes('--desk-drawer-top'), 'drawer top variable is not measured')
  assert.ok(desk.includes("querySelector('.inbox-queue-header')"), 'drawer top is not measured from the queue header')
  assert.ok(desk.includes('useLayoutEffect'), 'drawer top must be measured before paint, not after')
  assert.ok(system.includes('top:var(--desk-drawer-top,8px)'), 'drawer has no measured top at 761-1100px')
  assert.ok(system.includes('top:var(--desk-drawer-top,0)'), 'drawer has no measured top at <=760px')
})

test('F2: the owning drawer button stays usable while the drawer is open', () => {
  // Round 2: the rail toggle is gone, so there is exactly one owning
  // trigger — the queue-header "Views" button. It must still be passed
  // to useModalPanel so the drawer never inerts it and focus returns
  // to it on close.
  assert.ok(!app.includes('railToggleRef'), 'rail toggle ref survives in App')
  assert.ok(!desk.includes('railToggleRef'), 'TicketDesk still takes a rail toggle ref')
  assert.ok(desk.includes('viewsTriggers=useMemo(()=>[viewsToggleRef]'), 'views drawer does not list its single owning trigger')
  assert.ok(modal.includes('RefObject<HTMLElement|null>[]'), 'useModalPanel does not accept a list of triggers')
  assert.ok(modal.includes('triggers.some'), 'trigger exclusion does not check every trigger')
  assert.ok(modal.includes('liveTriggers'), 'focus trap does not include the owning triggers')
  assert.ok(modal.includes('opener'), 'focus does not return to the trigger that opened the panel')
})

test('F4: opening a ticket starts the timeline at the top', () => {
  assert.ok(desk.includes('timelineTicket'), 'no per-conversation scroll guard')
  assert.ok(desk.includes('messages.current.scrollTop=0'), 'opening a ticket does not reset the timeline to the top')
  assert.ok(desk.includes('messages.current.scrollTop=messages.current.scrollHeight'), 'appended messages no longer jump to the newest')
})

/* PR #9 follow-up F3: at 390px the Knowledge search squeezed the
 * Published/Drafts tabs below their text width, so "Published"
 * overflowed and the Drafts button painted over its final "d". */
test('F3: Knowledge Published/Drafts tabs never shrink below their text', () => {
  assert.ok(kb21.includes('.queue-display-actions.kb21-article-tabs{flex-wrap:wrap;gap:8px}'), 'article tabs row still cannot wrap')
  assert.ok(kb21.includes('.kb21-article-tabs>.desk-secondary{flex-shrink:0;white-space:nowrap}'), 'article tabs can still shrink or wrap mid-word')
  assert.ok(kb21.includes('.kb21-article-tabs>.desk-search{flex:1 1 200px;min-width:0}'), 'knowledge search does not yield its own row at phone widths')
})

test('§2: queue toolbar wraps and never scrolls; sort is a button + direction button', () => {
  assert.ok(!views.includes('<select aria-label="Sort tickets"'), 'truncating sort <select> survives')
  assert.ok(!views.includes('<select aria-label="Sort direction"'), 'sort-direction <select> survives')
  assert.ok(views.includes('aria-haspopup="menu"'), 'sort menu button missing')
  assert.ok(views.includes('role="menuitemradio"'), 'sort options are not menu radio items')
  assert.ok(views.includes('inc16-sort-direction'), 'direction icon button missing')
  assert.ok(views.includes('Sort direction: descending'), 'direction aria-label missing')
  assert.ok(views.includes('More <ChevronDown'), 'overflow More menu missing')
  assert.ok(css.includes('.desk-ticket-list{overflow-y:auto;overflow-x:hidden}'), 'queue list can still scroll horizontally')
  assert.ok(css.includes('.inc16-views-bar{flex-wrap:wrap;overflow-x:hidden}'), 'toolbar can still scroll horizontally')
  assert.ok(css.includes('.inc16-views-bar>*{min-width:0}'), 'toolbar children have no min-width:0')
})

test('§3: detail header uses separate wrapping pills, not the icon row', () => {
  assert.ok(desk.includes('case-title-pills'), 'case-title pills container missing')
  assert.ok(desk.includes('title={ticket!.title}'), 'long title has no tooltip')
  assert.ok(css.includes('.case-title-pills{display:flex;flex-wrap:wrap;gap:8px;'), 'pills do not wrap with an 8px gap')
  assert.ok(css.includes('.conversation-case-title .desk-state{background:var(--cx-color-subtle-surface);'), 'status pill has no background in the header')
  assert.ok(css.includes('-webkit-line-clamp:2'), 'title does not clamp to two lines')
})

test('§4: inspector rows have real gaps and real buttons', () => {
  assert.ok(desk.includes('className="sla-row"'), 'SLA rows are not flex rows')
  assert.ok(desk.includes('className="desk-primary"'), 'Assign to me is not the primary action')
  assert.ok(css.includes('.property-owner{display:grid;gap:4px}'), 'property rows are not labelled grids')
  assert.ok(css.includes('.sla-row{display:flex;align-items:center;gap:6px;'), 'SLA badge/value gap missing')
  assert.ok(css.includes('.conversation-created{display:flex;align-items:center;gap:6px}'), '"Ticket opened" clock gap missing')
  assert.ok(css.includes('.owner-actions button{font-size:12px;padding:6px 8px;'), 'owner actions are still bare 10px text')
})

test('§5: top header collapses in order and never hides bell/avatar', () => {
  assert.ok(topBar.includes('hq-add-label'), 'Add label is not wrappable for icon-only collapse')
  assert.ok(css.includes('.hq-topbar{flex-wrap:wrap;'), 'top bar cannot wrap')
  assert.ok(css.includes('.hq-topbar-actions{flex-shrink:0}'), 'top bar actions can shrink away')
  assert.ok(css.includes('.hq-user-chip{flex-shrink:0}'), 'avatar can shrink away')
  assert.ok(css.includes('.hq-menu{min-width:min(300px,calc(100vw - 32px))}'), 'quick-add menu can overflow a phone')
  assert.ok(css.includes('@media(max-width:1100px){'), 'Add icon-only breakpoint missing')
})

test('§6: chart containment contract', () => {
  assert.ok(css.includes('.chart-card{overflow:hidden}'), 'chart card has no overflow containment')
  assert.ok(css.includes('.chart-bars li>*{min-width:0}'), 'bar rows have no min-width:0')
  assert.ok(css.includes('.chart-legend-list li span{min-width:0;'), 'donut legend has no min-width:0')
  assert.ok(css.includes('.hq-widget{min-width:0}'), 'HQ widgets have no min-width:0')
  assert.ok(css.includes('.chart-bar-value{white-space:normal;'), 'bar values still nowrap')
  assert.ok(charts.includes('Data table'), 'area chart has no text/table equivalent')
})

test('§7: notices open in-app with a way back', () => {
  assert.ok(app.includes("route.split('?')[0]==='#notices'?<NoticesView/>"), '#notices route missing')
  assert.ok(topBar.includes('href="#notices"'), 'account menu has no Source and notices link')
  assert.ok(notices.includes('Download (.txt)'), 'download is not offered inside the page')
  assert.ok(notices.includes('Back'), 'notices view has no Back button')
  assert.ok(notices.includes("fetch('/priyo/workspace/third-party-notices.txt')"), 'notices view does not fetch the file')
  assert.ok(notices.includes("document.querySelector<HTMLElement>('.hq-user-chip')?.focus()"), 'focus does not return to the account entry on close')
})

test('§8: Operations receives the session and never shows a full-screen splash while booting', () => {
  assert.ok(app.includes('<Operations user={user} groups={groups}/>'), 'App does not pass the session to Operations')
  assert.ok(operations.includes('initialUser'), 'Operations takes no session prop')
  assert.ok(operations.includes('ops-booting'), 'Operations has no shell+skeleton booting state')
  assert.ok(operations.includes('if(!user&&booting)'), 'login page is not reserved for the confirmed signed-out case')
  assert.ok(operations.includes('aria-busy="true"'), 'skeleton is not marked busy')
})

test('§9: Cc/Bcc is a disclosure that stacks full-width', () => {
  assert.ok(desk.includes('cc-toggle'), 'Cc/Bcc disclosure toggle missing')
  assert.ok(desk.includes("aria-expanded={ccOpen||!!cc.trim()||!!bcc.trim()}"), 'disclosure does not auto-open when values exist')
  assert.ok(css.includes('.inc16-composer-cc.cc-open{display:grid}'), 'disclosure does not reveal the fields')
  assert.ok(css.includes('.inc16-composer-cc input{min-height:40px;font-size:16px}'), 'Cc/Bcc inputs are not touch-sized')
})

test('placement: no duplicate Hide control, no decorative team-note, no duplicate rail gear', () => {
  // Round 2: the top bar carries all navigation, so it can no longer be
  // hidden — no Hide control anywhere, no hidden-strip persistence.
  assert.ok(!topBar.includes('hq-hide'), 'duplicate Hide gear survives in TopBar')
  assert.ok(!topBar.includes('Hide top bar'), 'Hide top bar survives in TopBar')
  assert.ok(!topBar.includes('Show top bar'), 'Show top bar survives in TopBar')
  assert.ok(!topBar.includes('TOPBAR_HIDDEN_KEY'), 'top-bar hidden persistence survives')
  // The Operations sidebar's motivational note earned no place.
  assert.ok(!operations.includes('team-note'), 'decorative team-note survives in Operations')
  // Round 2: Support widget and Administration live in the account
  // menu and the module grid, not on a rail.
  assert.ok(topBar.includes("href='#widget-admin'") || topBar.includes('href="#widget-admin"'), 'Support widget missing from the account menu')
  assert.ok(launcher.includes("'/#manage'") && launcher.includes("'#setup'"), 'Administration missing from the module grid (Setup on the local core, /#manage on Zammad)')
})

test('redesign CSS is wired in last and uses approved tokens only', () => {
  assert.ok(main.includes("import './ui-redesign.css'"), 'ui-redesign.css not imported by main.tsx')
  assert.ok(!/#[0-9a-fA-F]{3,8}\b/.test(css), 'CSS contains a hex colour literal')
  assert.ok(!/\brgba?\(|\bhsla?\(/.test(css), 'CSS contains an rgb/hsl literal')
  for (const match of css.matchAll(/var\((--[a-z0-9-]+)/g)) {
    assert.ok(match[1].startsWith('--cx-'), `non-token variable ${match[1]}`)
  }
})

test('toolbar menus are fixed popovers anchored to their trigger (not clipped by the bar)', () => {
  // The bar has overflow-x:hidden, so an absolute menu inside it was
  // clipped to the bar's height — only the first item peeked out.
  assert.ok(views.includes('toggleMenu'), 'menus must open through the anchored toggleMenu')
  assert.ok(css.includes('.inc16-views-popover{position:fixed'), 'popover must be position:fixed in ui-redesign.css')
  assert.ok(css.includes('.desk-menu-open .desk-views{position:fixed'), 'phone drawer must be position:fixed')
  assert.ok(css.includes('.desk-customer-panel[aria-modal=true]{position:fixed'), 'inspector drawer must be position:fixed')
})

/* Layout redesign round 2: the 3-state rail cycle is gone. There is no
 * desktop toggle at all — the ticket-views sidebar is docked — and one
 * drawer opener that exists only below 1100px, where the sidebar is a
 * drawer. This test pins both halves in the new stylesheet. */
test('§1 (round 2): the drawer opener is narrow-only and never a desktop toggle', () => {
  assert.ok(topnavCss.includes('.inbox-views-open{display:none}'),
    'drawer opener is not hidden at desktop — a dead toggle would survive')
  assert.ok(topnavCss.includes('@media(max-width:1100px){\n .inbox-views-open{display:inline-flex'),
    'drawer opener has no narrow-width rule — the drawer could not be opened')
  assert.ok(!topnavCss.includes('inbox-nav-toggle'),
    'the old queue Views toggle class survives in the new stylesheet')
  assert.ok(desk.includes('aria-expanded={navigationOpen}'), 'drawer opener has no state-driven aria-expanded')
})

