import {test} from 'node:test'
import assert from 'node:assert/strict'
import {readFile} from 'node:fs/promises'

async function read(relative) {
  return readFile(new URL(relative, import.meta.url), 'utf8')
}

const css = await read('../src/design-system.css')
const widgetCss = await read('../src/widget.css')
const app = await read('../src/App.tsx')
const nav = await read('../src/InboxNavigation.tsx')
const customers = await read('../src/Customers.tsx')
const operations = await read('../src/Operations.tsx')

test('rail links keep their rail colour: the shell link rule must not paint them ink', () => {
  assert.ok(css.includes('.desk-stage a{text-decoration:none;color:inherit}'))
  assert.ok(!css.includes('.desk-shell a{text-decoration:none;color:inherit}'))
})

test('the workspace fills the stage: main and conversation grow, inspector sits flush right', () => {
  assert.ok(css.includes('.desk-main{display:flex;flex-direction:column;flex:1;min-width:0}'))
  assert.ok(css.includes('.desk-conversation{display:flex;flex-direction:column;flex:1;min-width:0}'))
})

test('conversation header actions are one flex row, not a wrapped block that clips', () => {
  assert.ok(css.includes('.conversation-head-actions{display:flex;align-items:center;'))
})

test('inspector label/value pairs have a gap through the shared pattern', () => {
  // UI redesign (spec §4): .property-owner is now a grid with a 4px gap and
  // each SLA window is an .sla-row flex line with a 6px gap, so the old
  // margin-right spacing is superseded — the gap lives in ui-redesign.css.
  assert.ok(!css.includes('.chat-panel .property-owner>span'))
})

test('inspector owner actions wrap instead of crushing button labels', () => {
  assert.ok(css.includes('.owner-actions{display:flex;flex-wrap:wrap;gap:8px;'))
  assert.ok(css.includes('.owner-actions button{white-space:nowrap}'))
})

test('the folder-nav close button is hidden on desktop and only shows when the nav is disclosed', () => {
  assert.ok(css.includes('.desk-views .desk-views-close{display:none;'))
  assert.ok(css.includes('.desk-menu-open .desk-views .desk-views-close{display:grid}'))
})

test('761-1100px folders are disclosed from the queue header as a drawer, not always visible', () => {
  assert.ok(css.includes('@media(min-width:761px) and (max-width:1100px){'))
  assert.ok(css.includes('.desk-menu-open .desk-views{display:flex;position:fixed;left:52px;'))
  // UI redesign (spec §1): desktop visibility is owned by the sidebar state
  // (.desk-sidebar-hidden in ui-redesign.css), not by .desk-menu-open —
  // the old rule that hid the in-flow sidebar at >=1101px is deleted.
  assert.ok(!css.includes('@media(min-width:1101px){.desk-menu-open .desk-views{display:none}}'))
  assert.ok(!css.includes('@media(min-width:761px){.desk-menu-open .desk-views{display:none}}'))
  assert.ok(app.includes("matchMedia('(max-width:1100px)')"))
  assert.ok(!app.includes("max-width:760px"))
})

test('queue heading is one row with a truncating label and actions pinned right', () => {
  assert.ok(css.includes('.ticket-list-heading{display:flex;align-items:center;justify-content:space-between;'))
  assert.ok(css.includes('.ticket-list-heading>span{min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}'))
})

test('reports header wraps at phone widths and its buttons do not split their labels', () => {
  assert.ok(css.includes('.desk-reports>header{flex-wrap:wrap}'))
  assert.ok(css.includes('.desk-reports>header .desk-secondary{white-space:nowrap}'))
})

test('operations nav wraps at phone widths instead of scrolling its last items off-screen', () => {
  assert.ok(css.includes('.desk-operation-nav{padding-left:15px;padding-right:15px;flex-wrap:wrap}'))
})

test('knowledge tab selection is visible and intake checkboxes sit beside their labels', () => {
  assert.ok(css.includes('.desk-secondary.selected{background:var(--cx-selected);'))
  assert.ok(css.includes('.new-customer-intake label.checkbox{display:flex;flex-direction:row;align-items:center;gap:8px}'))
})

test('new-ticket customer search has a single border', () => {
  assert.ok(css.includes('.desk-new-ticket .new-ticket-customer .desk-search input{border:0}'))
})

test('widget preview header title uses the on-accent colour and colour inputs show a swatch', () => {
  assert.ok(widgetCss.includes('.widget-panel>header h1{color:var(--widget-on-accent)}'))
  assert.ok(widgetCss.includes('.widget-config input[type=color]{height:40px;padding:2px}'))
  assert.ok(!widgetCss.includes('var(--cx-color-text)'))
})

test('the active channel is scrolled into view in the folder nav', () => {
  // UI fix D4: block:'center' scrolled the whole .desk-stage (its
  // scrollTop went to 54) and slid the top bar off-screen. 'nearest'
  // scrolls only the views panel, and only when the link is not
  // already visible — the channel is still brought into view.
  assert.ok(nav.includes("document.querySelector('#ticket-views .inbox-folder-link.active')?.scrollIntoView({block:'nearest'})"))
  assert.ok(!nav.includes("scrollIntoView({block:'center'})"))
})

test('customer no-results state is a structured empty state with a way out', () => {
  assert.ok(customers.includes('<h2>No customers match this search</h2>'))
  assert.ok(customers.includes('Clear search'))
})

test('operations action-item count uses proper pluralisation', () => {
  assert.ok(operations.includes("action {actionCount===1?'item':'items'} awaiting you"))
  assert.ok(!operations.includes('action item(s)'))
})
