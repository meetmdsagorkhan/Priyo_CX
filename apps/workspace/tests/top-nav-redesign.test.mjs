/* Layout redesign round 2 (Dec 2026): top navigation, small search, no
 * toggle, decluttered queue toolbar, one settings entry, admin
 * discoverability. Static wiring checks, no DOM, no network. Live
 * behaviour (no overflow at 1280/768/390, drawer open/close, menus,
 * admin pages loading) is verified against the running preview with
 * Playwright; these tests pin the wiring so a later edit cannot
 * silently drop it. */
import {test} from 'node:test'
import assert from 'node:assert/strict'
import {readFile} from 'node:fs/promises'

async function read(relative) {
  return readFile(new URL(relative, import.meta.url), 'utf8')
}

const app = await read('../src/App.tsx')
const desk = await read('../src/TicketDesk.tsx')
const views = await read('../src/TicketViews.tsx')
const topBar = await read('../src/TopBar.tsx')
const setup = await read('../src/SetupHome.tsx')
const setupIndex = await read('../src/setupValidation.ts')
const main = await read('../src/main.tsx')
const css = await read('../src/ui-topnav.css')
const liveChat = await read('../src/LiveChatPanel.tsx')
const people = await read('../src/SetupPeople.tsx')

test('1: top navigation has the brand and every module with a text label', () => {
  assert.ok(topBar.includes('topnav-brand'), 'brand missing from the top bar')
  assert.ok(topBar.includes('>Priyo <b>CX</b><'), 'brand text missing')
  for (const [label, href] of [
    ['Tickets', '#tickets'], ['Customers', '#customers'], ['Knowledge', '#knowledge'],
    ['Reports', '#reports'], ['Headquarters', '#hq'], ['Team Feeds', '#feeds'],
    ['Contracts', '#contracts'], ['Social', '#social'], ['Activities', '#activities'],
    ['Marketplace', '#marketplace'], ['Setup', '#setup'], ['Operations', '#operations/incidents'],
    ['Action items', '#operations/notifications'],
  ]) {
    assert.ok(topBar.includes(`label:'${label}'`), `no nav item for ${label}`)
    assert.ok(topBar.includes(`href:'${href}'`), `no nav href for ${label}`)
  }
  assert.ok(topBar.includes('<span>{item.label}</span>'), 'nav links do not render their label in a span next to the icon')
  assert.ok(topBar.includes("aria-current={isActive(item,section,actionItems)?'page':undefined}"), 'active module is not marked')
})

test('1: the top bar collapses gracefully instead of overflowing', () => {
  assert.ok(css.includes('.topnav-nav{'), 'scrollable nav row missing')
  assert.ok(css.includes('overflow-x:auto'), 'nav row does not scroll when it runs out of room')
  assert.ok(css.includes('@media(max-width:1440px)'), '1440px collapse breakpoint missing')
  assert.ok(css.includes('.topnav-link.topnav-secondary>span:not(.topnav-badge){display:none}'), 'secondary modules do not go icon-only at 1440px')
  assert.ok(css.includes('@media(max-width:1100px)'), '1100px collapse breakpoint missing')
  assert.ok(css.includes('.topnav-link>span:not(.topnav-badge){display:none}'), 'modules do not go icon-only at 1100px')
  assert.ok(topBar.includes('topnav-more-nav'), 'nav More menu missing — secondary modules would be unreachable when icon-only')
  assert.ok(css.includes('@media(min-width:1441px){\n .topnav-more-links{display:none}'), 'secondary links are duplicated in the More menu at desktop widths')
})

test('1: the agent shell is a single column; the customer portal keeps its rail', () => {
  assert.ok(css.includes('.desk-shell:not(.customer-portal){grid-template:minmax(0,1fr)/minmax(0,1fr)'), 'shell is not a single column')
  assert.ok(!app.includes('desk-rail'), 'App still renders a rail')
  assert.ok(css.includes('.desk-shell:not(.customer-portal)>.desk-stage{grid-column:1'), 'stage does not span the single column')
})

test('2: global search is a compact trigger; the / shortcut and palette survive', () => {
  assert.ok(topBar.includes('hq-search-trigger'), 'search trigger missing')
  assert.ok(css.includes('.hq-topbar .hq-search-trigger{flex:0 1 168px;max-width:168px}'), 'search trigger is not compact')
  assert.ok(topBar.includes("if(e.key==='/'){e.preventDefault();setPanel('search');return}"), '/ shortcut missing')
  assert.ok(topBar.includes("<GlobalSearch open onClose={()=>setPanel(null)}/>"), 'search palette is not wired to the trigger')
  assert.ok(topBar.includes('<span>Search</span><kbd>/</kbd>'), 'search trigger has no label and shortcut hint')
})

test('3: the ticket-views toggle is removed; the drawer has one obvious open control', () => {
  assert.ok(!desk.includes('inbox-nav-toggle'), 'old queue Views toggle survives in TicketDesk')
  assert.ok(!topBar.includes('rail-sidebar-toggle'), 'rail toggle survives in TopBar')
  assert.ok(!app.includes('Toggle ticket views'), 'toggle label survives in App')
  assert.ok(desk.includes('className="desk-icon inbox-views-open"'), 'drawer open control missing')
  assert.ok(desk.includes('aria-label="Open ticket views"'), 'drawer open control is not labelled')
  assert.ok(css.includes('.inbox-views-open{display:none}'), 'drawer opener is visible at desktop widths')
  assert.ok(desk.includes('mode="expanded"'), 'ticket views are not always docked at desktop')
  assert.ok(desk.includes("onClose={onCloseNavigation}"), 'drawer has no close path')
})

test('4: queue toolbar is two rows — status tabs, then one compact view/sort row', () => {
  assert.ok(desk.includes('className="inbox-queue-tabs"'), 'status tabs row missing')
  assert.ok(desk.includes('className="inbox-queue-controls"'), 'queue controls wrapper missing')
  // Views and saved filters are one menu, not two.
  assert.ok(views.includes('aria-label="Views and saved filters"'), 'merged Views & filters menu missing')
  assert.ok(views.includes('inc16-views-section'), 'merged menu has no section headings')
  assert.ok(views.includes('>Views<') || views.includes('Views</p>'), 'merged menu has no Views section')
  assert.ok(views.includes('Saved filters'), 'merged menu has no Saved filters section')
  assert.ok(!views.includes('filtersOpen'), 'separate Saved filters menu survives')
  assert.ok(!views.includes('<Bookmark'), 'separate Saved filters button survives')
  // Sort and direction stay; work mode and layout stay behind More.
  assert.ok(views.includes('inc16-sort-button'), 'sort button missing')
  assert.ok(views.includes('inc16-sort-direction'), 'sort direction button missing')
  assert.ok(views.includes('Work mode'), 'work mode missing from More')
  assert.ok(views.includes('Queue layout'), 'queue layout missing from More')
})

test('4: queue-local search is compact and icon-triggered; global search is untouched', () => {
  assert.ok(desk.includes('queue-search-trigger'), 'queue search trigger missing')
  assert.ok(desk.includes('aria-label="Search conversations in this view"'), 'queue search has no label')
  assert.ok(desk.includes('queue-search-field'), 'expanding queue search field missing')
  assert.ok(desk.includes('queueSearchOpen'), 'queue search open state missing')
  assert.ok(views.includes('searchControl'), 'TicketViewsBar has no search-control slot')
  assert.ok(!desk.includes('placeholder="Search conversations…" value={search} onChange={e=>{setCaseId(\'\');setSearch(e.target.value)}}/>'), 'queue search is still a full-width field in the controls row')
  assert.ok(topBar.includes('hq-search-trigger'), 'global search trigger missing')
})

test('4: queue health is a slim strip at the foot of the queue, not a header block', () => {
  assert.ok(desk.includes('queue-health queue-status-strip'), 'health strip missing')
  assert.ok(desk.includes('queue-status-sample'), 'sample note is not in the strip')
  assert.ok(desk.includes('queue-health-wait-'), 'wait-level warning missing from the strip')
  assert.ok(!desk.includes('inbox-preview'), 'standalone sample notice survives in the queue header')
  assert.ok(css.includes('.queue-health.queue-status-strip{position:sticky;bottom:0'), 'strip is not sticky at the foot of the queue')
})

test('5: one settings entry — the avatar; the Preferences gear is gone', () => {
  assert.ok(!topBar.includes('<SlidersHorizontal'), 'Preferences gear survives in TopBar')
  assert.ok(!topBar.includes('hq-topbar-prefs'), 'preferences gear class survives in TopBar')
  assert.ok(topBar.includes('aria-label="Account and preferences"'), 'avatar is not the account entry')
  assert.ok(topBar.includes('hq-account-menu'), 'account menu missing')
  assert.ok(topBar.includes("onClick={()=>setPanel('prefs')}"), 'account menu cannot open Preferences')
  assert.ok(topBar.includes('href="#setup"'), 'account menu has no Setup entry')
  assert.ok(topBar.includes('href="/#manage"'), 'account menu has no Administration entry')
  assert.ok(topBar.includes('href="#notices"'), 'account menu has no Source and notices entry')
  // Bell, Add and the module grid stay.
  assert.ok(topBar.includes('hq-topbar-add'), 'Add missing')
  assert.ok(topBar.includes('hq-topbar-apps'), 'module grid missing')
})

test('6: admin entry points are visible from the top nav and from Setup home', () => {
  for (const [label, href] of [
    ['Team & access', '#setup/people'], ['SLA policies', '#operations/sla'],
    ['Routing rules', '#operations/routing'], ['Macros', '#operations/macros'],
    ['Automation', '#operations/automation'],
  ]) {
    assert.ok(topBar.includes(`label:'${label}'`), `top nav More menu has no ${label} shortcut`)
    assert.ok(topBar.includes(`href:'${href}'`), `top nav More menu has no ${href} link`)
    // D14 — the shortcuts live in the searchable Setup index now, not as
    // hardcoded links in SetupHome; SetupHome renders index entries that
    // carry an href as links, grouped under "Admin shortcuts".
    assert.ok(setupIndex.includes(`href: '${href}'`), `Setup index has no ${label} shortcut`)
    assert.ok(setupIndex.includes(`title: '${label}'`), `Setup index has no ${label} title`)
  }
  assert.ok(setup.includes('entry.href'), 'Setup home does not render index entries with an href as links')
  assert.ok(setup.includes("group.section === 'Admin shortcuts'"), 'Setup home has no Admin shortcuts section')
  // Operations still lists the same subviews, so the links land somewhere.
  assert.ok(app.includes("['sla','SLA policies']"), 'Operations nav has no SLA policies')
  assert.ok(app.includes("['routing','Routing rules']"), 'Operations nav has no Routing rules')
  assert.ok(app.includes("['macros','Macros']"), 'Operations nav has no Macros')
  assert.ok(app.includes("['automation','Automation']"), 'Operations nav has no Automation')
})

test('top-nav CSS is wired in last and uses approved tokens only', () => {
  assert.ok(main.includes("import './ui-topnav.css'"), 'ui-topnav.css not imported by main.tsx')
  const redesignAt = main.indexOf("import './ui-redesign.css'")
  const topnavAt = main.indexOf("import './ui-topnav.css'")
  assert.ok(redesignAt !== -1 && topnavAt > redesignAt, 'ui-topnav.css must be imported after ui-redesign.css')
  assert.ok(!/#[0-9a-fA-F]{3,8}\b/.test(css), 'CSS contains a hex colour literal')
  assert.ok(!/\brgba?\(|\bhsla?\(/.test(css), 'CSS contains an rgb/hsl literal')
  for (const match of css.matchAll(/var\((--[a-z0-9-]+)/g)) {
    assert.ok(match[1].startsWith('--cx-'), `non-token variable ${match[1]}`)
  }
})

test('stage shares its height with the desk, so the health strip is not clipped', () => {
  // The stage was a block box, so .ticket-desk{height:100%} measured the
  // whole stage and the 52px top bar pushed the desk past the viewport
  // bottom — the stage's overflow:hidden clipped the strip and the
  // composer footer. A flex column fixes the split.
  assert.ok(css.includes('.desk-shell:not(.customer-portal)>.desk-stage{display:flex;flex-direction:column;min-height:0}'), 'stage is not a flex column')
  assert.ok(css.includes('.desk-shell:not(.customer-portal)>.desk-stage>.ticket-desk{flex:1 1 auto;min-height:0;height:auto}'), 'ticket desk does not take the remaining stage height')
})

test('crossing into compact widths closes the customer/visitor panel instead of stranding it as a modal', () => {
  // compact flips true on the crossing while context stays true, so the
  // panel opened as a fixed modal overlay and its useModalPanel inerted
  // the whole workspace — including the Views drawer trigger. Both
  // panels that can go modal get the same crossing reset.
  for (const [name, src] of [['TicketDesk', desk], ['LiveChatPanel', liveChat]]) {
    assert.ok(src.includes("if(media.matches)setContext(false)"), `${name} does not close its panel on crossing into compact widths`)
  }
})

test('6: Setup People renders seeded roles without crashing', () => {
  // The bridge returns seeded roles flat ({id, name, ...}) with no data
  // object, while stored records arrive as {id, data: {name, ...}}.
  // Reading item.data.name straight crashed the whole workspace on
  // Setup > People. Every render read must go through the helpers.
  assert.ok(people.includes('const itemName'), 'SetupPeople has no itemName helper')
  assert.ok(people.includes('item.data?.name ?? item.name'), 'itemName does not fall back to the flat shape')
  assert.ok(!people.includes('String(item.data.'), 'SetupPeople still renders item.data.* directly')
  assert.ok(!people.includes('{item.data.'), 'SetupPeople still reads item.data.* in JSX')
})
