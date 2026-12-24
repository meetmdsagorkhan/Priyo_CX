import {test} from 'node:test'
import assert from 'node:assert/strict'
import {readFile} from 'node:fs/promises'
import ts from 'typescript'

import {inlineDatetime} from './load-module.mjs'
const source=await inlineDatetime(await readFile(new URL('../src/types.ts',import.meta.url),'utf8'))
const js=ts.transpileModule(source,{compilerOptions:{module:ts.ModuleKind.ESNext,target:ts.ScriptTarget.ES2022}}).outputText
const {api,ApiError,isTicketConflict}=await import('data:text/javascript;base64,'+Buffer.from(js).toString('base64'))

function environment(t,fetch){
 let fire;let cleared=false;let calls=0
 t.mock.method(globalThis,'setTimeout',(fn,ms)=>{assert.equal(ms,60000);fire=fn;return 17})
 t.mock.method(globalThis,'clearTimeout',id=>{assert.equal(id,17);cleared=true})
 t.mock.method(globalThis,'fetch',(...args)=>{calls++;return fetch(...args,()=>fire())})
 return ()=>({calls,cleared})
}

test('successful native change sends once with session and CSRF marker',async t=>{
 const state=environment(t,async(url,options)=>{assert.equal(url,'/priyo/cx/desk/tickets');assert.equal(options.credentials,'same-origin');assert.equal(options.headers['X-Priyo-Request'],'1');assert.equal(options.method,'POST');return new Response('{"ticket":{"id":107}}')})
 assert.equal((await api('/desk/tickets','POST',{request_id:'example'})).ticket.id,107)
 assert.deepEqual(state(),{calls:1,cleared:true})
})

test('timeout waiting for headers never retries a native write',async t=>{
 const state=environment(t,async(_url,options,expire)=>new Promise((_,reject)=>{options.signal.addEventListener('abort',()=>reject(new DOMException('Aborted','AbortError')));expire()}))
 await assert.rejects(api('/desk/tickets','POST',{}),/may have been saved; check its saved result/)
 assert.deepEqual(state(),{calls:1,cleared:true})
})

test('timeout also covers a stalled response body',async t=>{
 const state=environment(t,async(_url,options,expire)=>({ok:true,status:200,json:()=>new Promise((_,reject)=>{options.signal.addEventListener('abort',()=>reject(new DOMException('Aborted','AbortError')));expire()})}))
 await assert.rejects(api('/desk/tickets','POST',{}),/request timed out/)
 assert.deepEqual(state(),{calls:1,cleared:true})
})

test('truncated success cannot be mistaken for a saved native result',async t=>{
 const state=environment(t,async()=>new Response('{"ticket":'))
 await assert.rejects(api('/desk/tickets','POST',{}),e=>e instanceof ApiError&&e.status===502&&/may have been saved/.test(e.message))
 assert.deepEqual(state(),{calls:1,cleared:true})
})

test('pre-write validation preserves the status used to clear reservation state',async t=>{
 const state=environment(t,async()=>new Response('{"detail":"Scanner unavailable"}',{status:424}))
 await assert.rejects(api('/desk/tickets','POST',{}),e=>e instanceof ApiError&&e.status===424&&e.message==='Scanner unavailable')
 assert.deepEqual(state(),{calls:1,cleared:true})
})

test('a structured ticket conflict keeps its detail for the workspace',async t=>{
 const state=environment(t,async()=>new Response(JSON.stringify({detail:{code:'ticket_conflict',message:'This ticket changed while you were working. Refresh before saving your changes.',expected_updated_at:'old',current:{id:101,priority_id:3,updated_at:'2026-11-25T14:00:01Z'},attempted:{priority_id:2},outcome:'precheck_conflict'}}),{status:409}))
 await assert.rejects(api('/desk/tickets/101','PUT',{updated_at:'old',priority_id:2}),e=>e instanceof ApiError&&e.status===409&&isTicketConflict(e.detail)&&e.detail.current.priority_id===3&&e.detail.outcome==='precheck_conflict')
 assert.deepEqual(state(),{calls:1,cleared:true})
})
