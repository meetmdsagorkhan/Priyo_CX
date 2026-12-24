import {test} from 'node:test'
import assert from 'node:assert/strict'
import {readFile} from 'node:fs/promises'
import ts from 'typescript'
import {inlineDatetime} from './load-module.mjs'

async function load(name){
 const source=await inlineDatetime(await readFile(new URL('../src/'+name,import.meta.url),'utf8'))
 const js=ts.transpileModule(source.replace(/^import[^\n]*\n/gm,''),{compilerOptions:{module:ts.ModuleKind.ESNext,target:ts.ScriptTarget.ES2022}}).outputText
 return {source,mod:await import('data:text/javascript;base64,'+Buffer.from(js).toString('base64'))}
}
const src=async name=>readFile(new URL('../src/'+name,import.meta.url),'utf8')

test('D40 HQ requests rows and buckets today in Asia/Dhaka',async()=>{
 const hq=await src('HqDashboard.tsx')
 assert.match(hq,/analytics\?days=30&include_rows=true/)
 const {mod}=await load('hqToday.ts')
 // 2026-12-23 01:30 Dhaka = 2026-12-22 19:30 UTC. A ticket at
 // 2026-12-22 19:00 UTC is 01:00 Dhaka on the 23rd: today in Dhaka.
 const now=new Date('2026-12-22T19:30:00Z')
 const rows=[{state:'new',created_at:'2026-12-22T19:00:00Z'},{state:'open',created_at:'2026-12-22T17:00:00Z'}]
 assert.deepEqual(mod.todayByStatus(rows,now).map(r=>[r.label,r.value]),[['New',1]])
 const hourly=mod.todayByHour(rows,now)
 assert.equal(hourly.labels.length,2) // Dhaka hour 01
 assert.equal(hourly.values[1],1)
 assert.match(hq,/Created by team/)
})

test('D37/D58/D26 strip uses server counts; view clicks reset source/group',async()=>{
 const desk=await src('TicketDesk.tsx')
 assert.ok(!desk.includes("tickets.filter(t=>t.owner_id===1).length"),'no page-local unassigned recount')
 assert.ok(!desk.includes("tickets.filter(t=>t.priority_id===3).length"),'no page-local high recount')
 assert.match(desk,/viewCounts\.unassigned/)
 assert.match(desk,/viewCounts\.high_priority/)
 assert.ok(!desk.includes("if(source)params.set('source',source)"),'chooseView must not preserve source')
 assert.ok(!desk.includes("if(group)params.set('group',String(group))"),'chooseView must not preserve group')
 // counts are global (not re-based by the selected channel)
 assert.ok(!/tickets\/counts[^\n]*source/.test(desk)&&desk.includes("'/desk/tickets/counts?'+args"))
})

test('D42 no sending channel is stated plainly',async()=>{
 const desk=await src('TicketDesk.tsx')
 assert.ok(desk.includes('Internal notes only — no sending channel connected'))
})

test('D49 unavailable channels are honest, never filter links',async()=>{
 const {mod}=await load('ticketSources.ts')
 for(const key of ['line','wechat','wecom','discord']){
  const entry=mod.ticketSources.find(s=>s.key===key)
  assert.equal(entry.available,false,key)
  assert.equal(mod.ticketSource(key),undefined,key+' deep link must not set a filter')
 }
 assert.equal(mod.ticketSource('instagram'),'instagram')
 const nav=await src('InboxNavigation.tsx')
 assert.ok(nav.includes('Not available yet'))
 const desk=await src('TicketDesk.tsx')
 assert.ok(!desk.includes("'line','wechat'"),'IM hub must not claim unavailable channels')
 const market=await src('Marketplace.tsx')
 assert.ok(!/\{i\.status\}/.test(market)&&!/\{selectedInt\.status\}/.test(market),'no raw status text')
})

test('D57 422 detail becomes field-level plain language',async()=>{
 const {mod}=await load('types.ts')
 const detail=[{loc:['body','email'],msg:'value is not a valid email address',type:'value_error'},
               {loc:['body','group_id'],msg:'Field required',type:'missing'}]
 const fields=mod.fieldErrorsFromDetail(detail)
 assert.match(fields.email,/valid email/)
 assert.match(fields.group_id,/required/i)
 assert.match(mod.apiErrorMessage(detail,422),/Email/)
 assert.ok(!mod.apiErrorMessage(detail,422).includes('Check the information'))
})

test('attachment sizes use fileSize at every render site (108 B, not 0 KB)',async()=>{
 const {mod}=await load('chatFiles.ts')
 assert.equal(mod.fileSize(108),'108 B')
 for(const file of ['TicketDetailTabs.tsx','Activities.tsx','Knowledge.tsx','StaffCommunity.tsx','PortalCommunity.tsx']){
  const text=await src(file)
  assert.ok(!/Math\.round\([^)]*\/\s*1024\)\} KB/.test(text),file)
  assert.ok(!/toFixed\(0\)\} KB/.test(text),file)
  // Knowledge delegates rendering to AttachmentDownload (size prop ->
  // formatFileSize, same B/KB units); the rest call fileSize directly.
  if(file==='Knowledge.tsx') assert.ok(text.includes('<AttachmentDownload')&&text.includes('size={a.size}'),file)
  else assert.ok(text.includes('fileSize('),file)
 }
 const dl=await src('AttachmentDownload.tsx')
 assert.ok(dl.includes('formatFileSize(size,lang)'),'AttachmentDownload formats sizes via formatFileSize')
})

test('D39 snooze preset fills Until and feedback names the time with undo',async()=>{
 const control=await src('SnoozeControl.tsx')
 assert.match(control,/setCustom\(/)
 assert.match(control,/aria-pressed/)
 const desk=await src('TicketDesk.tsx')
 assert.match(desk,/Snoozed until/)
 assert.match(desk,/Undo/)
})

test('D41 notifications centre tab selected state + email failures tab live',async()=>{
 const centre=await src('NotificationsCentre.tsx')
 assert.match(centre,/'hq-tab '\+/)
 const {mod}=await load('hqTypes.ts')
 const delivery=mod.CENTRE_TABS.find(t=>t.key==='delivery')
 assert.equal(delivery.disabled,undefined)
 const items=[{kind:'email_failed'},{kind:'assigned'},{kind:'status_changed'}]
 assert.deepEqual(mod.centreTabItems(items,'delivery').map(i=>i.kind),['email_failed'])
 assert.equal(mod.centreKindLabel('email_failed'),'Email failed')
 assert.equal(mod.centreKindLabel('status_changed'),'Status changed')
})

test('D59 mailbox/connection save read-back and pre-save test in the form',async()=>{
 const setup=await src('SetupChannels.tsx')
 assert.ok(setup.includes('Test connection'),'pre-save test button')
 assert.match(setup,/accounts\/check|channels\/check/)
 const types=await src('types.ts')
 assert.ok(!types.includes('unreadable result'))
})
