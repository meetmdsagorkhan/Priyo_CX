import {test} from 'node:test'
import assert from 'node:assert/strict'
import {readFile} from 'node:fs/promises'
import ts from 'typescript'

const validationSrc=await readFile(new URL('../src/adminValidation.ts',import.meta.url),'utf8')
const validationJs=ts.transpileModule(validationSrc,{compilerOptions:{module:ts.ModuleKind.ESNext,target:ts.ScriptTarget.ES2022}}).outputText
const {
 isUncertainWriteError,
 slaStatusMeta,
 worstSlaStatus,
 validateSlaPolicyInput,
 buildSlaPolicyPayload,
 validateRoutingRuleInput,
 buildRoutingRulePayload,
 validateMacroInput,
 buildMacroPayload,
 escalateLockKey,
 filterCommunityTopics,
}=await import('data:text/javascript;base64,'+Buffer.from(validationJs).toString('base64'))

import {inlineDatetime} from './load-module.mjs'
const typesSrc=await inlineDatetime(await readFile(new URL('../src/types.ts',import.meta.url),'utf8'))
const typesJs=ts.transpileModule(typesSrc,{compilerOptions:{module:ts.ModuleKind.ESNext,target:ts.ScriptTarget.ES2022}}).outputText
const {api,ApiError}=await import('data:text/javascript;base64,'+Buffer.from(typesJs).toString('base64'))

function mockFetchEnv(t,handler){
 let fire;let calls=0
 t.mock.method(globalThis,'setTimeout',(fn)=>{fire=fn;return 23})
 t.mock.method(globalThis,'clearTimeout',()=>{})
 t.mock.method(globalThis,'fetch',(url,options)=>{calls++;return handler(url,options,()=>fire())})
 return ()=>calls
}

test('SLA policy validation rejects invalid windows and builds trimmed strict payload',()=>{
 assert.match(validateSlaPolicyInput({group_id:0,name:'Standard',priority_id:null,first_response_minutes:30,resolution_minutes:240,warn_percent:80,update_minutes:null,update_mode:'between_agent_updates',business_start_hour:9,business_end_hour:18}),/department/)
 assert.match(validateSlaPolicyInput({group_id:1,name:'A',priority_id:null,first_response_minutes:30,resolution_minutes:240,warn_percent:80,update_minutes:null,update_mode:'between_agent_updates',business_start_hour:9,business_end_hour:18}),/2 and 120/)
 assert.match(validateSlaPolicyInput({group_id:1,name:'Too fast',priority_id:null,first_response_minutes:4,resolution_minutes:60,warn_percent:80,update_minutes:null,update_mode:'between_agent_updates',business_start_hour:9,business_end_hour:18}),/5 and 10,080/)
 assert.match(validateSlaPolicyInput({group_id:1,name:'Inverted',priority_id:null,first_response_minutes:60,resolution_minutes:30,warn_percent:80,update_minutes:null,update_mode:'between_agent_updates',business_start_hour:9,business_end_hour:18}),/at least as long/)
 assert.match(validateSlaPolicyInput({group_id:1,name:'Warn out of range',priority_id:null,first_response_minutes:15,resolution_minutes:60,warn_percent:40,update_minutes:null,update_mode:'between_agent_updates',business_start_hour:9,business_end_hour:18}),/50% and 99%/)
 const valid={group_id:1,name:'  Standard SLA  ',priority_id:3,first_response_minutes:15,resolution_minutes:90,warn_percent:80,update_minutes:60,update_mode:'between_agent_updates',business_start_hour:9,business_end_hour:18}
 assert.equal(validateSlaPolicyInput(valid),null)
 assert.deepEqual(buildSlaPolicyPayload(valid),{group_id:1,name:'Standard SLA',priority_id:3,first_response_minutes:15,resolution_minutes:90,warn_percent:80,update_minutes:60,update_mode:'between_agent_updates',business_start_hour:9,business_end_hour:18})
})

test('Routing rule validation requires assignee or priority change and accepts unassign (owner 1)',()=>{
 assert.match(validateRoutingRuleInput({group_id:1,name:'Empty actions',keyword:'pay',priority_id:null,target_owner_id:null,set_priority_id:null,active:true,mode:'direct',required_skills:[],fallback_owner_id:null}),/Specify a target assignee or priority/)
 const unassignRule={group_id:1,name:'  Unassign triage  ',keyword:'  refund  ',priority_id:null,target_owner_id:1,set_priority_id:null,active:true,mode:'direct',required_skills:[],fallback_owner_id:null}
 assert.equal(validateRoutingRuleInput(unassignRule),null)
 assert.deepEqual(buildRoutingRulePayload(unassignRule),{group_id:1,name:'Unassign triage',keyword:'refund',priority_id:null,target_owner_id:1,set_priority_id:null,active:true,mode:'direct',required_skills:[],fallback_owner_id:null})
})

test('Macro validation rejects empty macro and builds trimmed strict payload',()=>{
 assert.match(validateMacroInput({group_id:1,title:'Empty',state_id:null,priority_id:null,note_body:'   '}),/at least one ticket change or private note/)
 const noteOnly={group_id:1,title:'  Note macro  ',state_id:null,priority_id:null,note_body:'  Private follow-up  '}
 assert.equal(validateMacroInput(noteOnly),null)
 assert.deepEqual(buildMacroPayload(noteOnly),{group_id:1,title:'Note macro',state_id:null,priority_id:null,note_body:'Private follow-up'})
})

test('uncertain-write error classifier separates 4xx rejections from 5xx/timeouts and SLA status meta maps all states',()=>{
 assert.equal(isUncertainWriteError(new ApiError('Invalid',422)),false)
 assert.equal(isUncertainWriteError(new ApiError('Forbidden',403)),false)
 assert.equal(isUncertainWriteError(new ApiError('Conflict',409)),false)
 assert.equal(isUncertainWriteError(new ApiError('Truncated',502)),true)
 assert.equal(isUncertainWriteError(new ApiError('Unavailable',503)),true)
 assert.equal(isUncertainWriteError(new Error('The request timed out.')),true)

 assert.equal(slaStatusMeta('on_track').label,'On track')
 assert.equal(slaStatusMeta('near_breach').label,'Near breach')
 assert.equal(slaStatusMeta('breached').label,'Breached')
 assert.equal(slaStatusMeta('met').label,'Met')
 assert.equal(worstSlaStatus('met','near_breach'),'near_breach')
 assert.equal(worstSlaStatus('breached','on_track'),'breached')
})

test('community filtering and escalation storage key isolate per user and topic',()=>{
 const topics=[
  {id:'t1',title:'Invoice PDF missing',body:'Cannot find download button',category:'Billing'},
  {id:'t2',title:'OTP delayed',body:'SMS took 10 minutes',category:'Account'},
 ]
 assert.deepEqual(filterCommunityTopics(topics,'invoice').map(t=>t.id),['t1'])
 assert.deepEqual(filterCommunityTopics(topics,'account').map(t=>t.id),['t2'])
 assert.equal(filterCommunityTopics(topics,'').length,2)
 assert.notEqual(escalateLockKey(3,'t1'),escalateLockKey(7,'t1'))
 assert.notEqual(escalateLockKey(3,'t1'),escalateLockKey(3,'t2'))
})

test('M1A API endpoints use same-origin credentials, CSRF headers, and never auto-retry on 502 or timeout',async t=>{
 const seen=[]
 const calls=mockFetchEnv(t,async(url,options,expire)=>{
  seen.push({url,method:options.method,headers:options.headers,credentials:options.credentials,body:options.body?JSON.parse(options.body):undefined})
  if(url.endsWith('/desk/community/t1/escalate')){
   return new Promise((_,reject)=>{options.signal.addEventListener('abort',()=>reject(new DOMException('Aborted','AbortError')));expire()})
  }
  if(url.endsWith('/desk/sla-policies')&&options.method==='POST'){
   return new Response('{"id":')
  }
  return new Response(JSON.stringify({ok:true}))
 })

 await api('/desk/notifications')
 await api('/desk/tickets/101/sla')
 await api('/desk/reports/time')
 await api('/desk/customers/30/consent','PUT',{email_updates:true,whatsapp_updates:false,sms_updates:false,proactive_campaigns:false,suppression_reason:''})
 await api('/desk/routing-rules','POST',{group_id:1,name:'Rule',keyword:'pay',priority_id:null,target_owner_id:7,set_priority_id:null,active:true})
 await api('/desk/macros','POST',{group_id:1,title:'Macro',state_id:3,priority_id:null,note_body:'Note'})
 await api('/desk/tickets/101/macros/m1','POST',{request_id:'11111111-1111-4111-8111-111111111111'})

 await assert.rejects(api('/desk/sla-policies','POST',{group_id:1,name:'SLA',priority_id:null,first_response_minutes:30,resolution_minutes:240,warn_percent:80}),e=>e instanceof ApiError&&e.status===502&&isUncertainWriteError(e))
 await assert.rejects(api('/desk/community/t1/escalate','POST',{group_id:1,request_id:'22222222-2222-4222-8222-222222222222'}),e=>isUncertainWriteError(e))

 assert.equal(calls(),9)
 assert.equal(seen.length,9)
 for(const req of seen){
  assert.equal(req.credentials,'same-origin')
  if(req.method!=='GET')assert.equal(req.headers['X-Priyo-Request'],'1')
 }
})
