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
  assert.ok(desk.includes('useModalPanel(viewsPanel,navigationOpen,onCloseNavigation,viewsToggleRef)'), 'views drawer does not pass its trigger')
  assert.ok(desk.includes('useModalPanel(panel,compact&&context&&!!conversation,()=>setContext(false),inspectorToggleRef)'), 'inspector does not pass its trigger')
  assert.ok(desk.includes('aria-label="Ticket views"'), 'narrow drawer button is not the labelled Views button')
  assert.ok(desk.includes("⌘I"), 'inspector shortcut hint missing')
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
