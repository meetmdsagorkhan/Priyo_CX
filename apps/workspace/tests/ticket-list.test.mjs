/* Ticket list round (22 Dec 2026): column choice, priority tone, customer waiting time, and the list wiring. */
import {test} from 'node:test'
import assert from 'node:assert/strict'
import {readFile} from 'node:fs/promises'
import ts from 'typescript'

const read=relative=>readFile(new URL(relative,import.meta.url),'utf8')
async function columns(){
 const source=await read('../src/ticketListColumns.ts')
 const js=ts.transpileModule(source,{compilerOptions:{module:ts.ModuleKind.ESNext,target:ts.ScriptTarget.ES2022}}).outputText
 return import('data:text/javascript;base64,'+Buffer.from(js).toString('base64'))
}
const memory=initial=>{const data={...initial};return {getItem:k=>data[k]??null,setItem:(k,v)=>{data[k]=v},data}}

test('column choice: defaults, saved order, unknown or damaged values ignored', async()=>{
 const c=await columns()
 assert.deepEqual(c.loadTicketColumns(memory({})),c.DEFAULT_TICKET_COLUMNS)
 assert.deepEqual(c.loadTicketColumns(memory({'priyo.ticketTable.columns':'["created","bogus","owner","owner"]'})),['created','owner'])
 assert.deepEqual(c.loadTicketColumns(memory({'priyo.ticketTable.columns':'not json'})),c.DEFAULT_TICKET_COLUMNS)
 assert.deepEqual(c.loadTicketColumns(memory({'priyo.ticketTable.columns':'[]'})),c.DEFAULT_TICKET_COLUMNS)
 const store=memory({});c.saveTicketColumns(['tags','status'],store)
 assert.deepEqual(c.loadTicketColumns(store),['tags','status'])
})

test('column toggle keeps catalogue order for new columns and never removes the last one', async()=>{
 const c=await columns()
 assert.deepEqual(c.toggleTicketColumn(['customer','updated'],'status'),['customer','status','updated'])
 assert.deepEqual(c.toggleTicketColumn(['customer','status'],'status'),['customer'])
 assert.deepEqual(c.toggleTicketColumn(['customer'],'customer'),['customer'])
 assert.deepEqual(c.moveTicketColumn(['a','b','c'],'c',-1),['a','c','b'])
 assert.deepEqual(c.moveTicketColumn(['a','b','c'],'a',-1),['a','b','c'])
})

test('priority tone reads native names', async()=>{
 const c=await columns()
 assert.equal(c.priorityTone('3 high'),'high')
 assert.equal(c.priorityTone('1 low'),'low')
 assert.equal(c.priorityTone('2 normal'),'normal')
 assert.equal(c.priorityTone(null),'normal')
})

test('customer waiting: only when the customer spoke last on an open ticket', async()=>{
 const c=await columns()
 const now=Date.parse('2026-12-22T12:00:00Z')
 assert.equal(c.customerWaitingMs({state:'open',last_contact_customer_at:'2026-12-22T11:00:00Z'},now),3600000)
 assert.equal(c.customerWaitingMs({state:'open',last_contact_customer_at:'2026-12-22T11:00:00Z',last_contact_agent_at:'2026-12-22T11:30:00Z'},now),null)
 assert.equal(c.customerWaitingMs({state:'open',last_contact_customer_at:'2026-12-22T11:40:00Z',last_contact_agent_at:'2026-12-22T11:30:00Z'},now),20*60000)
 assert.equal(c.customerWaitingMs({state:'closed',last_contact_customer_at:'2026-12-22T11:00:00Z'},now),null)
 assert.equal(c.customerWaitingMs({state:'pending reminder',last_contact_customer_at:'2026-12-22T11:00:00Z'},now),null)
 assert.equal(c.customerWaitingMs({state:'new',last_contact_customer_at:null},now),null)
})

test('ticket list wiring: card checkboxes, shared bulk bar, chosen columns, readable labels', async()=>{
 const desk=await read('../src/TicketDesk.tsx')
 assert.match(desk,/className="ticket-card-check" aria-label=\{`Select ticket #\$\{t\.number\}`\}/)
 assert.match(desk,/\{bulkControls\(false\)\}<div className=\"ticket-table-scroll\"/)
 assert.match(desk,/\{bulkControls\(true\)\}/)
 assert.match(desk,/tableColumns\.map\(key=><td key=\{key\}>\{tableCell\(t,key\)\}<\/td>\)/)
 assert.match(desk,/aria-label="Choose table columns"/)
 assert.match(desk,/aria-sort=/)
 assert.match(desk,/\{priorityLabel\(p\.name\)\}<\/option>/)
 assert.match(desk,/\{stateLabel\(s\.name\)\}<\/option>/)
 assert.doesNotMatch(desk,/<td>\{t\.priority\}<\/td>/)
 const css=await read('../src/zoho-inc26.css')
 assert.match(css,/@media \(hover:none\)\{\.ticket-card-check\{opacity:1\}/)
})

test('quick preview: read only, labelled dialog, private notes marked, loading and error states', async()=>{
 const preview=await read('../src/TicketPreview.tsx')
 assert.match(preview,/role="dialog" aria-modal="true" aria-labelledby="ticket-preview-title"/)
 assert.match(preview,/useModalPanel\(panel,true,onClose\)/)
 assert.doesNotMatch(preview,/\/read'/)  // previewing must not mark the ticket read
 assert.doesNotMatch(preview,/'POST'|'PUT'|'DELETE'/)  // and changes nothing
 assert.match(preview,/Private note/)
 assert.match(preview,/<LoadingState label="Loading ticket…"\//)
 assert.match(preview,/could not be loaded[\s\S]*Try again/)
 const desk=await read('../src/TicketDesk.tsx')
 assert.match(desk,/aria-label=\{`Preview ticket #\$\{t\.number\}`\}/)
 assert.match(desk,/\{previewId!==null&&<TicketPreview /)
})

test('view counts: fetched with the list, unknown counts show nothing, screen readers hear the count', async()=>{
 const desk=await read('../src/TicketDesk.tsx')
 assert.match(desk,/'\/desk\/tickets\/counts\?'/)
 assert.match(desk,/\.catch\(\(\)=>\{if\(current\)setViewCounts\(\{\}\)\}\)/)
 const nav=await read('../src/InboxNavigation.tsx')
 assert.match(nav,/if\(typeof count!=='number'\)return null/)
 assert.match(nav,/className="sr-only">, \{count\} ticket/)
})

test('ticket detail: conversation and history tabs, message filter, list stepper, other tickets', async()=>{
 const desk=await read('../src/TicketDesk.tsx')
 assert.match(desk,/role="tablist" aria-label="Ticket sections"/)
 assert.match(desk,/id="thread-tab-history" aria-selected=\{threadTab==='history'\} aria-controls="thread-panel"/)
 assert.match(desk,/role="tabpanel" aria-labelledby=\{'thread-tab-'\+threadTab\}/)
 assert.match(desk,/aria-label="Show messages"/)
 assert.match(desk,/aria-pressed=\{threadFilter===key\}/)
 assert.match(desk,/No private notes on this ticket\./)
 assert.match(desk,/useEffect\(\(\)=>\{setThreadTab\('conversation'\);setThreadFilter\('all'\)\},\[selected\]\)/)  // a new ticket starts on its conversation
 assert.match(desk,/aria-label="Move through the ticket list"/)
 assert.match(desk,/Previous ticket in the list: #/)
 assert.match(desk,/<CustomerOtherTickets customerId=\{conversation\.customer\.id\}/)
 const history=await read('../src/TicketHistory.tsx')
 assert.match(history,/'\/desk\/tickets\/'\+ticketId\+'\/history'/)
 assert.match(history,/<LoadingState compact label="Loading history…"\//)
 assert.match(history,/No changes recorded for this ticket yet\./)
 assert.match(history,/could not be loaded[\s\S]*Try again/)
 assert.doesNotMatch(history,/'POST'|'PUT'|'DELETE'/)
 const others=await read('../src/CustomerOtherTickets.tsx')
 assert.match(others,/view=all&customer_id='\+customerId/)
 assert.match(others,/filter\(t=>t\.id!==ticketId\)/)
 assert.match(others,/No other tickets\./)
})
