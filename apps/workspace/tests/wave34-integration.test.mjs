import {test} from 'node:test'
import assert from 'node:assert/strict'
import {readFile,readdir} from 'node:fs/promises'
const read=p=>readFile(new URL('../'+p,import.meta.url),'utf8')

test('1 duplicate suggestions panel: preview + one-click Wave 1 merge, mounted in TicketDesk',async()=>{
 const panel=await read('src/DuplicateSuggestions.tsx')
 assert.ok(panel.includes('/duplicates'),'does not read duplicate suggestions')
 assert.ok(panel.includes('merge_preview.effect'),'no merge preview')
 assert.ok(panel.includes('/merge`')&&panel.includes('target_ticket_id'),'no one-click merge')
 assert.ok(panel.includes('Yes, merge'),'no merge confirm')
 const desk=await read('src/TicketDesk.tsx')
 assert.ok(desk.includes('<DuplicateSuggestions'),'not mounted in TicketDesk')
})

test('1 import dry-run + rollback buttons with counts display',async()=>{
 const src=await read('src/SetupImport.tsx')
 assert.ok(src.includes('/dry-run`')&&src.includes('Dry run (preview counts)'))
 assert.ok(src.includes('/rollback`')&&src.includes('Roll back import'))
 for(const label of ['Tickets to create','Tickets to update','Customers to create','Organisations to create','writes:','Tickets removed','Counts reconcile'])
  assert.ok(src.includes(label),'missing counts label '+label)
})

test('2 SetupHome channel blurb is OAuth-primary, no IMAP-first claim',async()=>{
 const home=await read('src/SetupHome.tsx')
 assert.ok(!home.includes('IMAP'),'SetupHome still claims IMAP')
 for(const word of ['Google','Microsoft','OAuth','forwarding','SendGrid','SMTP (Advanced)','WhatsApp','Messenger'])
  assert.ok(home.includes(word),'blurb missing '+word)
 const index=await read('src/setupValidation.ts')
 assert.ok(!index.includes('reads (IMAP)'),'search index still IMAP-first')
})

test('3 roles UI: Lead/Viewer/custom create/edit/assign, built-ins immutable, field errors',async()=>{
 const roles=await read('src/SetupRoles.tsx')
 assert.ok(roles.includes("'/core/roles'")&&roles.includes("'/core/staff'"))
 assert.ok(roles.includes('role_ids'),'no assignment')
 assert.ok(roles.includes('Built-in role — cannot be edited or deleted'))
 assert.ok(roles.includes('Lead')&&roles.includes('Viewer'))
 assert.ok(roles.includes('nameError')&&roles.includes('permissionsError')&&roles.includes('aria-invalid'))
 const people=await read('src/SetupPeople.tsx')
 assert.ok(people.includes('<SetupRoles'),'not mounted in Setup People')
})

test('3 personal: recovery codes TOTP-gated + sessions list/revoke',async()=>{
 const src=await read('src/PersonalSecurity.tsx')
 assert.ok(src.includes('/auth/mfa/recovery/regenerate'))
 assert.ok(src.includes('/auth/sessions')&&src.includes('Revoke')&&src.includes('revoke-others'))
 assert.ok(src.includes('shown only now')&&src.includes('codeError'))
 const personal=await read('src/SetupPersonal.tsx')
 assert.ok(personal.includes('<PersonalSecurity'),'not mounted in Personal')
 const helpdesk=await read('src/SetupHelpdesk.tsx')
 assert.ok(helpdesk.includes('recovery_codes'),'enrolment codes not displayed')
})

test('4 post-send attachment removal UI with confirm; portal removes own sent files only',async()=>{
 const dl=await read('src/AttachmentDownload.tsx')
 assert.ok(dl.includes('onRemove')&&dl.includes('Yes, remove')&&dl.includes('recorded'))
 const desk=await read('src/TicketDesk.tsx')
 assert.ok(desk.includes('/delete`')&&desk.includes('conversation.can_write?async'))
 const portal=await read('src/CustomerPortal.tsx')
 // Fix round 2 (item 2): a portal customer may remove an attachment they
 // sent themselves; agent-sent files get no remove action.
 assert.ok(portal.includes("onRemove={message.sender==='Customer'?async"),'portal remove is gated to the customer\'s own messages')
 assert.ok(portal.includes(":undefined}"),'non-customer portal messages get no remove handler')
})

test('5 D12/D13: no legacy loading/empty call sites remain in any screen',async()=>{
 const legacy=/className="[^"]*\b(desk-empty|cx-setup-empty|analytics-empty|automation-empty|eco-empty|portal-empty|live-chat-empty|hq-palette-empty|cx-empty|customer-merge-empty|empty-state|desk-loading|ticket-skeleton|thread-filter-empty|ticket-preview-empty|cx-chip-empty|stat-spark-empty)(?=[\s"])/
 const files=(await readdir(new URL('../src',import.meta.url))).filter(f=>f.endsWith('.tsx'))
 let migrated=0
 for(const f of files){
  const src=await read('src/'+f)
  const bad=src.split('\n').filter(line=>legacy.test(line)&&!line.includes('cx-empty-state'))
  assert.deepEqual(bad,[],f+' keeps legacy pattern: '+bad[0])
  migrated+=(src.match(/<EmptyState|<LoadingState/g)||[]).length
 }
 assert.ok(migrated>250,'expected 250+ States call sites, got '+migrated)
})

test('6 widget Bangla: en/bn strings, config/picker language, preview reflects it',async()=>{
 const i18n=await read('src/widgetI18n.ts')
 const keys=block=>[...block.matchAll(/^\s{2}(\w+):/gm)].map(m=>m[1])
 const en=i18n.split(' bn:{')[0],bn=i18n.split(' bn:{')[1]
 assert.deepEqual(keys(bn).sort(),keys(en).sort(),'en/bn widget keys differ')
 assert.ok(i18n.includes('initialWidgetLang')&&i18n.includes('knowledge_locale')||i18n.includes('knowledgeLocale'))
 assert.ok(/[\u0980-\u09ff]/.test(bn),'no Bangla strings')
 const widget=await read('src/SupportWidget.tsx')
 assert.ok(widget.includes('widgetStrings[lang]')&&widget.includes('widget-lang-picker'))
 assert.ok(widget.includes('initialWidgetLang(settings.knowledge_locale)'))
 const chat=await read('src/VisitorChat.tsx')
 assert.ok(chat.includes('widgetStrings[lang]'),'chat panel not localised')
 const admin=await read('src/WidgetAdmin.tsx')
 assert.ok(admin.includes('settings.knowledge_locale} settings={previewSettings}')||admin.includes('+settings.knowledge_locale}'),
  'preview does not remount on language change')
 assert.ok(admin.includes('বাংলা (Bangla)'),'admin has no Bangla language choice')
})
