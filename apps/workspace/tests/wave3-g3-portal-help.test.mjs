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

test('G3 i18n: Bangla strings, Dhaka DD MMM YYYY, numbers, file sizes',async()=>{
 const {mod}=await load('portalI18n.ts')
 assert.equal(mod.portalStrings.bn.yourRequestsShort,'আপনার অনুরোধ')
 assert.equal(mod.portalStrings.bn.helpCenter,'সহায়তা কেন্দ্র')
 assert.ok(mod.portalStrings.bn.uploadsUnavailable.includes('স্ক্যান'))
 // 2026-12-23T20:30Z is 24 Dec 2026 in Asia/Dhaka.
 assert.match(mod.dhakaDate('2026-12-23T20:30:00Z','en'),/24 Dec 2026/)
 assert.match(mod.dhakaDateTime('2026-12-23T20:30:00Z','en'),/24 Dec 2026/)
 assert.equal(mod.formatFileSize(108),'108 B')
 assert.equal(mod.formatFileSize(1536),'1.5 KB')
 assert.equal(mod.formatFileSize(5*1024*1024),'5 MB')
 assert.notEqual(mod.formatFileSize(108),'0 KB')
 assert.match(mod.formatNumber(1234,'bn'),/[০-৯]/)
})

test('G3 D27 portal gate: error above form, public help + customer/staff paths, picker',async()=>{
 const portal=await src('CustomerPortal.tsx')
 const gate=portal.slice(portal.indexOf('portal-gate"'))
 assert.ok(gate.indexOf('role="alert"')<gate.indexOf('portal-gate-actions'),'error banner above the form')
 for(const marker of ['portal-gate-paths','Help articles — no sign-in needed','Priyo staff','portal-lang-picker','বাংলা','<a href="/help">Help center</a>','<a href="#tickets">Staff sign-in</a>'])
  assert.ok(portal.includes(marker),marker)
 assert.ok(portal.includes('dhakaDateTime'),'Dhaka dates in portal')
 assert.ok(portal.includes('size={file.size}'),'attachment size passed through')
 const css=await src('portal.css')
 assert.match(css,/@media\(max-width:760px\)/)
 assert.match(css,/\.portal-gate-paths/)
})

test('G3 attachments: picker validates + sizes + remove; download previews scanned bytes',async()=>{
 const picker=await src('AttachmentPicker.tsx')
 for(const marker of ['attachmentProblem','formatFileSize','attachment-thumb','5 MiB','malware-scanned'])
  assert.ok(picker.includes(marker)||(await src('portalI18n.ts')).includes(marker),marker)
 assert.ok(picker.includes('Remove')||picker.includes('removeFile'))
 const download=await src('AttachmentDownload.tsx')
 for(const marker of ['Preview','scanNote','attachment-preview','formatFileSize','credentials'])
  assert.ok(download.includes(marker)||(await src('portalI18n.ts')).includes(marker),marker)
 const {mod}=await load('chatFiles.ts')
 assert.equal(mod.fileSize(108),'108 B')
 assert.equal(mod.fileSize(1536),'1.5 KB')
})

test('G3 onboarding checklist is mounted and server-driven',async()=>{
 const checklist=await src('OnboardingChecklist.tsx')
 assert.ok(checklist.includes("api<Checklist>('/desk/onboarding')"))
 assert.ok(checklist.includes('data.complete'))
 const hq=await src('HqDashboard.tsx')
 assert.ok(hq.includes('<OnboardingChecklist/>'))
})

test('G3 new request: error above form, scanner detail, Bangla labels',async()=>{
 const form=await src('NewPortalRequest.tsx')
 assert.ok(form.indexOf('role="alert"')<form.indexOf('<form onSubmit'),'error above form')
 assert.ok(form.includes('attachment_scanner'))
 assert.ok(form.includes('t.newSupportRequest'))
 for(const file of ['PortalRegister.tsx','PortalRecovery.tsx','LocalSignIn.tsx']){
  const text=await src(file)
  assert.ok(text.indexOf('desk-error')<text.indexOf('<label')||text.indexOf('desk-error')<text.indexOf('local-signin-field'),file+' error above fields')
 }
})
