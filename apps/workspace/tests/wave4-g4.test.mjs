import {test} from 'node:test'
import assert from 'node:assert/strict'
import {readFile} from 'node:fs/promises'
const read=p=>readFile(new URL('../'+p,import.meta.url),'utf8')
// Extract pure helpers from deskTypes/agentStatus without a DOM.
async function load(){
 const lines=(await read('src/deskTypes.ts')).split('\n').filter(l=>/^(export const (initials|isMacPlatform|shortcutLabel))/.test(l))
 const src=lines.join('\n').replace(/^export /gm,'').replace(/\(name:string\)/,'(name)').replace(/\(key:string\)/,'(key)')
 return import('data:text/javascript;base64,'+Buffer.from(src+'\nexport{initials,shortcutLabel}').toString('base64'))
}
test('D47 initials strip leading punctuation: [TEST] -> T, never [S or undefined',async()=>{
 const {initials}=await load()
 assert.equal(initials('[TEST]'),'T')
 assert.equal(initials('[TEST] Sagor Khan'),'TS')
 assert.equal(initials('  Md  Sagor  Khan'),'MS')
 assert.equal(initials(''),' ?'.trim())
 assert.equal(initials('— —'),'?')
})
test('D18 one platform shortcut label',async()=>{
 const {shortcutLabel}=await load()
 assert.match(shortcutLabel('K'),/^(⌘K|Ctrl\+K)$/)
 for(const f of ['src/TopBar.tsx','src/Operations.tsx','src/TicketDesk.tsx','src/LiveChatPanel.tsx','src/IMHub.tsx']){
  const src=await read(f);assert.ok(src.includes('shortcutLabel('),f+' does not use the shared label')
  assert.ok(!src.includes('⌘ Enter')&&!src.includes('(⌘I)'),f+' still hard-codes a Mac shortcut')
 }
})
test('D33 Busy and Break have distinct tones',async()=>{
 const src=await read('src/agentStatus.ts')
 assert.ok(src.includes("'break'")&&src.includes("status==='break'?'break':'busy'"))
 const css=await read('src/ui-wave4.css')
 assert.ok(css.includes("[data-tone='break']")&&css.includes("[data-tone='busy']"))
})
test('D32 Sign out is last and separated; D1/D2/D65 CSS guards exist',async()=>{
 const top=await read('src/TopBar.tsx')
 assert.ok(top.indexOf('Source and notices')<top.indexOf('Sign out'),'Sign out is not last')
 assert.ok(top.includes('hq-menu-signout'))
 const css=await read('src/ui-wave4.css')
 for(const needle of ['.inc16-views-bar>.queue-search-field{order:3','.hq-menu{max-height:calc(100dvh - 72px)','min-height:0;height:auto','.kb29-gallery-main{min-width:0}','.kb21-widget .widget-knowledge label{display:grid','prefers-reduced-motion','pointer:coarse','outline-offset:-2px','.cx-file-dropzone','.cx-empty-state','.cx-skeleton'])
  assert.ok(css.includes(needle),'missing '+needle)
})
test('D12/D13 shared states adopted in key modules',async()=>{
 for(const f of ['src/App.tsx','src/TicketDesk.tsx','src/Operations.tsx','src/TeamFeeds.tsx','src/NotificationsCentre.tsx']){
  const src=await read(f);assert.ok(src.includes("from './States'"),f+' not adopted')
 }
})

// --- Gap-fix H2 guards (D-T9..D-T12) ---
import {readdir} from 'node:fs/promises'
async function srcFiles(){
 const names=(await readdir(new URL('../src/',import.meta.url))).filter(n=>n.endsWith('.tsx'))
 return Promise.all(names.map(async n=>[n,await read('src/'+n)]))
}
// End index (the '>') of the JSX opening tag starting at `start`,
// respecting quotes, template literals and {...} nesting.
function tagEnd(t,start){
 let depth=0,q=null
 for(let k=start;k<t.length;k++){
  const c=t[k]
  if(q){if(c===q&&t[k-1]!=='\\')q=null}
  else if(c==='"'||c==="'"||c==='`')q=c
  else if(c==='{')depth++
  else if(c==='}')depth--
  else if(c==='>'&&depth===0)return k
 }
 return -1
}
// Source with every <LoadingState …> element (self-closing or paired)
// removed, so whatever loading text remains is plain-text rendering.
function stripLoadingState(name,src){
 let t=src
 for(;;){
  const j=t.indexOf('<LoadingState');if(j<0)break
  const k=tagEnd(t,j);assert.ok(k>j,name+' unterminated LoadingState')
  if(t[k-1]==='/'){t=t.slice(0,j)+t.slice(k+1);continue}
  const close=t.indexOf('</LoadingState>',k);assert.ok(close>k,name+' unclosed LoadingState')
  t=t.slice(0,j)+t.slice(close+'</LoadingState>'.length)
 }
 return t
}
test('D-T11 no plain-text Loading… loaders outside States.tsx',async()=>{
 let checked=0;const bad=[]
 for(const [name,src] of await srcFiles()){
  if(name==='States.tsx')continue
  const t=stripLoadingState(name,src)
  checked++
  for(const m of t.matchAll(/Loading[^<'"`]{0,60}…/g))bad.push(name+': '+m[0])
 }
 assert.ok(checked>50,'guard scanned too few files: '+checked)
 assert.deepEqual(bad,[],'plain-text loaders remain (use LoadingState):\n'+bad.join('\n'))
})
test('D-T11/R2 no i18n-indirect or role=status plain-text loaders outside LoadingState',async()=>{
 // Loading strings that live in .ts string tables escape a .tsx literal
 // scan (R2: widgetI18n loadingReplies/openingArticle rendered as
 // <p role="status">{t.loadingReplies}</p>). Collect every loading key
 // from the i18n tables — by key name (catches the BN values too) or by
 // an English Loading…/Opening… value — then require each usage to sit
 // inside a LoadingState element. Plain-text Loading…/Opening… inside a
 // role="status" element is likewise a loader, not a status message.
 const loadingKeys=new Set()
 for(const f of ['src/widgetI18n.ts','src/portalI18n.ts']){
  const src=await read(f)
  for(const m of src.matchAll(/([A-Za-z_$][\w$]*)\s*:\s*'([^']*)'/g)){
   if(/^(loading|opening)/i.test(m[1])||/^(Loading|Opening)\b[^']*…$/.test(m[2]))loadingKeys.add(m[1])
  }
 }
 assert.ok(loadingKeys.has('loadingReplies')&&loadingKeys.has('openingArticle'),
  'guard lost the R2 keys: '+[...loadingKeys].join(','))
 const bad=[]
 for(const [name,src] of await srcFiles()){
  if(name==='States.tsx')continue
  const t=stripLoadingState(name,src)
  for(const key of loadingKeys){
   if(new RegExp('\\.'+key+'\\b').test(t)||t.includes("['"+key+"']")||t.includes('["'+key+'"]'))
    bad.push(name+': i18n loader .'+key+' outside LoadingState')
  }
  for(const m of t.matchAll(/role="status"[^>]*>([^<{]{0,80})/g)){
   if(/^\s*(Loading|Opening)\b[^<]*…/.test(m[1]))
    bad.push(name+': role=status plain-text loader "'+m[1].trim()+'"')
  }
  for(const m of t.matchAll(/role="status"[^>]*>\{[^}]*\.(loading\w*|opening\w*)\}/g))
   bad.push(name+': role=status i18n loader .'+m[1])
 }
 assert.deepEqual(bad,[],'plain-text loaders remain (use LoadingState):\n'+bad.join('\n'))
 // Positive control: the widget renders both R2 strings via LoadingState.
 const widget=await read('src/SupportWidget.tsx')
 assert.ok(widget.includes('<LoadingState compact label={t.loadingReplies}/>'),'SupportWidget loadingReplies not in LoadingState')
 assert.ok(widget.includes('<LoadingState compact label={t.openingArticle}/>'),'SupportWidget openingArticle not in LoadingState')
})
test('D-T12 every desk-icon button has title and aria-label',async()=>{
 let total=0;const bad=[]
 for(const [name,src] of await srcFiles()){
  let i=0
  for(;;){
   const j=src.indexOf('<button',i);if(j<0)break
   const k=tagEnd(src,j);assert.ok(k>j,name+' unterminated button')
   const tag=src.slice(j,k+1);i=k+1
   if(!tag.includes('desk-icon'))continue
   total++
   if(!tag.includes('title=')||!tag.includes('aria-label='))
    bad.push(name+':'+src.slice(0,j).split('\n').length+' '+tag.replace(/\s+/g,' ').slice(0,160))
  }
 }
 assert.ok(total>50,'guard found too few desk-icon buttons: '+total)
 assert.deepEqual(bad,[],'desk-icon buttons missing title/aria-label:\n'+bad.join('\n'))
})
test('D-T9/D-T10 overflow + mobile search CSS guards',async()=>{
 const css=await read('src/ui-wave4.css')
 for(const needle of ['.detail-dock-toggle{position:absolute;right:8px',
  '.desk-operation-nav{max-width:100%;min-width:0;overflow-x:auto',
  '.inc16-views-bar>.queue-search-field{position:absolute;left:8px;right:8px;top:8px',
  '.inc16-views-bar:has(>.queue-search-field)>.inc16-views-menu:nth-child(3){margin-right:50px}',
  '.cx-loading-compact{'])
  assert.ok(css.includes(needle),'missing '+needle)
 assert.ok(!css.includes('.queue-search-field{flex:1 1 100%'),'mobile search still wraps to its own row (D-T10)')
})
