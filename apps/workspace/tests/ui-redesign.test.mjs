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

test('§1: one sidebar toggle with state-aware icon, label and aria-expanded', () => {
  assert.ok(!app.includes('Toggle ticket views'), 'a "Toggle ticket views" button survives')
  assert.ok(!desk.includes('Toggle ticket views'), 'a "Toggle ticket views" button survives in TicketDesk')
  assert.ok(!liveChat.includes('Toggle ticket views'), 'a "Toggle ticket views" button survives in LiveChatPanel')
  assert.ok(app.includes('Collapse ticket views'), 'expanded-state label missing')
  assert.ok(app.includes('Hide ticket views'), 'rail-state label missing')
  assert.ok(app.includes('Show ticket views'), 'hidden-state label missing')
  assert.ok(app.includes('PanelLeftClose'), 'expanded-state icon missing')
  assert.ok(app.includes('PanelLeftOpen'), 'rail/hidden-state icon missing')
  assert.ok(app.includes("aria-expanded={narrow?menu:sidebar==='expanded'}"), 'aria-expanded is not state-driven')
  assert.ok(app.includes('desk-sidebar-'), 'shell does not carry the sidebar state class')
})

test('§1: sidebar state cycles Expanded -> Rail -> Hidden and persists per user', () => {
  assert.ok(app.includes('priyo-cx:sidebar-state:'), 'sidebar persistence key missing')
  assert.ok(app.includes("sidebar==='expanded'?'rail':sidebar==='rail'?'hidden':'expanded'"), 'three-state cycle missing')
  assert.ok(app.includes('localStorage.getItem(SIDEBAR_STATE_KEY'), 'sidebar state is not restored on load')
  assert.ok(app.includes('localStorage.setItem(SIDEBAR_STATE_KEY'), 'sidebar state is not persisted')
  assert.ok(nav.includes("mode?:'expanded'|'rail'|'hidden'"), 'InboxNavigation has no three-state mode')
  assert.ok(nav.includes('desk-views-rail'), 'rail class missing')
  assert.ok(nav.includes('desk-views-hidden'), 'hidden class missing')
  assert.ok(nav.includes('hiddenPane'), 'hidden pane is not made inert')
  assert.ok(css.includes('.desk-shell.desk-sidebar-rail .desk-views{width:64px'), 'rail is not 64px')
  assert.ok(css.includes('.desk-shell.desk-sidebar-hidden .desk-views{display:none}'), 'hidden state does not remove the pane')
})

test('§1: Ctrl/Cmd+[ toggles Expanded <-> Rail only, never hides the pane', () => {
  assert.ok(app.includes("e.key!=='['"), 'Ctrl/Cmd+[ shortcut missing')
  assert.ok(app.includes("sidebar==='expanded'?'rail':sidebar==='rail'?'expanded':'rail'"), 'shortcut must never land on hidden')
})

test('§1.5: useModalPanel never inerts the owning trigger', () => {
  assert.ok(modal.includes('trigger'), 'useModalPanel takes no trigger')
  assert.ok(modal.includes('containsTrigger'), 'trigger exclusion missing')
  assert.ok(!modal.includes('while(branch.parentElement&&branch.parentElement!==document.body){for(const sibling of Array.from(branch.parentElement.children)){if(sibling!==branch&&sibling instanceof HTMLElement)background.push(sibling)}'),
    'old blanket-inert walk survives')
  assert.ok(desk.includes('useModalPanel(viewsPanel,navigationOpen,onCloseNavigation,viewsTriggers)'), 'views drawer does not pass its triggers')
  assert.ok(desk.includes('useModalPanel(panel,compact&&context&&!!conversation,()=>setContext(false),inspectorToggleRef)'), 'inspector does not pass its trigger')
  assert.ok(desk.includes('aria-label="Ticket views"'), 'narrow drawer button is not the labelled Views button')
  assert.ok(desk.includes("⌘I"), 'inspector shortcut hint missing')
})

/* PR #9 follow-up F1/F2: the 768px drawer opened as an icon-only rail
 * and could not be closed with the same toggle (the fixed drawer
 * covered the queue toggle; the rail toggle was inerted). */
test('F1: the narrow views drawer renders expanded, never as an icon rail', () => {
  assert.ok(desk.includes("mode={navigationOpen?'expanded':sidebarState}"), 'open narrow drawer still inherits the rail mode')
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

test('F2: every owning toggle stays usable while the drawer is open', () => {
  assert.ok(app.includes('railToggleRef'), 'rail toggle has no ref to pass to the drawer')
  assert.ok(app.includes('railToggleRef={railToggleRef}'), 'rail toggle ref is not passed to TicketDesk')
  assert.ok(desk.includes('railToggleRef'), 'TicketDesk does not accept the rail toggle ref')
  assert.ok(desk.includes('[viewsToggleRef,railToggleRef]'), 'views drawer does not list both owning toggles')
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
  assert.ok(app.includes('href="#notices"'), 'rail link still navigates to the raw file')
  assert.ok(notices.includes('Download (.txt)'), 'download is not offered inside the page')
  assert.ok(notices.includes('Back'), 'notices view has no Back button')
  assert.ok(notices.includes("fetch('/priyo/workspace/third-party-notices.txt')"), 'notices view does not fetch the file')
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
  // The standalone Hide gear duplicated the More menu's "Hide top bar".
  assert.ok(!topBar.includes('hq-hide'), 'duplicate Hide gear survives in TopBar')
  assert.ok(topBar.includes('>Hide top bar<'), 'Hide top bar must stay in the More menu')
  // The Operations sidebar's motivational note earned no place.
  assert.ok(!operations.includes('team-note'), 'decorative team-note survives in Operations')
  // Rail: Support widget and Administration shared one Settings gear.
  assert.ok(app.includes('LayoutTemplate'), 'Support widget has no distinct rail icon')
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

/* PR #9 follow-up (desktop toggle cycle): the 3-state rail cycle is
 * correct — Expanded -> Rail -> Hidden -> Expanded — but at desktop
 * there were TWO visible toggles. The queue-header "Views" button was
 * meant to be narrow-only (design-system.css:63 display:none), yet the
 * later `.desk-icon{display:inline-grid}` (design-system.css:613, same
 * specificity) kept it visible at >=1101px, where it is a dead control:
 * it only flips `desk-menu-open`, which has no desktop effect, its
 * aria-expanded never changes, and it never touches the sidebar state.
 * A tester clicking it reasonably concludes the toggle is broken. The
 * fix hides it at desktop so the rail toggle is the one desktop toggle,
 * and this test pins both halves: the hide rule, the narrow rule that
 * must survive for the F2 drawer close paths, and the full cycle
 * simulated from the transition written in App.tsx. */
test('§1: desktop has one sidebar toggle and the cycle returns to expanded in three clicks', () => {
  assert.ok(css.includes('@media(min-width:1101px){\n .inbox-queue-header .inbox-nav-toggle{display:none}'),
    'queue Views button is not hidden at desktop — a dead second toggle survives')
  assert.ok(css.includes('.inbox-queue-header .inbox-nav-toggle{display:inline-flex'),
    'narrow drawer toggle rule missing — the F2 close paths need it')
  // Read the transition table out of App.tsx instead of restating it,
  // so a future edit to the cycle fails this test rather than drifting.
  const cycle = app.match(/sidebar==='expanded'\?'(\w+)':sidebar==='rail'\?'(\w+)':'(\w+)'/)
  assert.ok(cycle, 'three-state cycle ternary missing from App.tsx')
  const next = { expanded: cycle[1], rail: cycle[2], hidden: cycle[3] }
  assert.deepEqual(next, { expanded: 'rail', rail: 'hidden', hidden: 'expanded' },
    'cycle must be expanded -> rail -> hidden -> expanded')
  const label = { expanded: 'Collapse ticket views', rail: 'Hide ticket views', hidden: 'Show ticket views' }
  const expanded = { expanded: true, rail: false, hidden: false }
  let state = 'expanded'
  const seen = [state]
  for (let click = 1; click <= 7; click++) {
    state = next[state]
    seen.push(state)
    assert.ok(label[state], `no label for state ${state}`)
    assert.equal(expanded[state], state === 'expanded', `aria-expanded wrong in ${state}`)
  }
  assert.deepEqual(seen,
    ['expanded', 'rail', 'hidden', 'expanded', 'rail', 'hidden', 'expanded', 'rail'],
    'seven clicks from expanded must pass through expanded at clicks 3 and 6')
  assert.equal(seen[3], 'expanded', 'click 3 must return to exactly the starting layout')
  assert.equal(seen[6], 'expanded', 'click 6 must return to exactly the starting layout')
  assert.equal(label[seen[3]], label.expanded, 'label on return to expanded must match the start')
})

