export type Data = Record<string, any>
export type Kind = 'incidents'|'approvals'|'forms'|'guides'|'reviews'|'shifts'
export type CXRecord = {id:string;kind:string;group_id:number;ticket_id:number|null;author_id:number;data:Data;version:number;created_at:string;updated_at:string}
export type User = {id:number;name:string;manager:boolean;group_ids:number[];timezone:string}
export type Group = {id:number;name:string;can_write?:boolean}
export type Page = {items:CXRecord[];next_offset:number|null}
/** Increment 1: the current server values for a ticket that changed
 *  while an agent was working on it. Keys are the ticket-summary
 *  fields; values are whatever Zammad returned, never invented. */
export type ConflictCurrent = Record<string, unknown>
export type TicketConflict = {
 code:'ticket_conflict'
 message:string
 expected_updated_at:string
 current:ConflictCurrent
 attempted:Record<string, number>
 outcome:'precheck_conflict'|'post_write_mismatch'
 changed_by?:string|null
 changed_by_id?:number|null
 changed_fields?:string[]
 changed_at?:string|null
 changed_at_human?:string
}
export function isTicketConflict(value:unknown):value is TicketConflict{
 return typeof value==='object'&&value!==null&&(value as Record<string, unknown>).code==='ticket_conflict'
}
const FIELD_LABELS:Record<string,string>={email:'Email',group_id:'Department',state_id:'Status',owner_id:'Assignee',priority_id:'Priority',customer_id:'Customer',name:'Name',username:'Username',password:'Password',smtp_password:'SMTP password',imap_host:'Incoming (IMAP) server',smtp_host:'Outgoing (SMTP) server',channel:'Channel',settings:'Settings',secrets:'Secret keys',source:'Channel',title:'Title'}
function plainFieldMessage(field:string,msg:string):string{
 const label=FIELD_LABELS[field]||field.replaceAll('_',' ').replace(/^./,c=>c.toUpperCase())
 if(/field required|missing/i.test(msg))return label+' is required.'
 if(/valid email/i.test(msg))return label+' must be a valid email address.'
 if(/pattern|match/i.test(msg))return label+' is not in the expected format.'
 return label+': '+msg.replace(/^value error,? ?/i,'')
}
/** FastAPI 422 detail array -> {field: plain-language message} (D57). */
export function fieldErrorsFromDetail(detail:unknown):Record<string,string>{
 const out:Record<string,string>={}
 if(!Array.isArray(detail))return out
 for(const item of detail){
  if(!item||typeof item!=='object')continue
  const loc=Array.isArray((item as any).loc)?(item as any).loc:[]
  const field=String(loc.filter((part:unknown)=>part!=='body'&&part!=='query').at(-1)??'')
  const msg=typeof (item as any).msg==='string'?(item as any).msg:'is not valid'
  if(field&&!out[field])out[field]=plainFieldMessage(field,msg)
 }
 return out
}
export function apiErrorMessage(detail:unknown,status:number):string{
 if(typeof detail==='string')return detail
 if(detail&&typeof detail==='object'&&typeof (detail as any).message==='string')return (detail as any).message
 const fields=Object.values(fieldErrorsFromDetail(detail))
 if(fields.length)return fields.join(' ')
 return status===422?'Some information is missing or not valid. Check the highlighted fields and try again.':'Something went wrong. Try again.'
}
export class ApiError extends Error {
 status:number
 fieldErrors:Record<string,string>
 /** Increment 1: the raw `detail` from the bridge, string or structured
  *  object. Callers that need a conflict must read `detail`, not
  *  parse `message`. */
 detail?:unknown
 constructor(message:string,status:number,detail?:unknown){super(message);this.status=status;this.detail=detail;this.fieldErrors=fieldErrorsFromDetail(detail)}
}
export async function api<T>(path:string,method='GET',body?:unknown):Promise<T>{
 const controller=new AbortController()
 const timer=setTimeout(()=>controller.abort(),60000)
 try{
  const response=await fetch('/priyo/cx'+path,{method,credentials:'same-origin',signal:controller.signal,headers:method==='GET'?{}:{'Content-Type':'application/json','X-Priyo-Request':'1'},body:method==='GET'?undefined:JSON.stringify(body??{})})
  let data
  try{data=await response.json()}catch(e){
   if(controller.signal.aborted)throw e
   throw new ApiError('We could not read the server reply. A submitted change may have been saved; check the saved result before trying again.',response.ok?502:response.status)
  }
  if(!response.ok){
   const detail=data?.detail
   throw new ApiError(apiErrorMessage(detail,response.status),response.status,detail)
  }
  return data
 }catch(e){
  if(controller.signal.aborted)throw new Error('The request timed out. A submitted change may have been saved; check its saved result before trying again.')
  throw e
 }finally{clearTimeout(timer)}
}
export const labels:Record<Kind,{title:string;singular:string;description:string}>={incidents:{title:'Incidents',singular:'incident',description:'Coordinate service issues and the cases they affect.'},approvals:{title:'Approvals',singular:'approval request',description:'Keep sensitive decisions accountable and moving.'},forms:{title:'Forms',singular:'form',description:'Collect the information each investigation needs.'},guides:{title:'Guides',singular:'guide',description:'Give every agent a clear path to the next step.'},reviews:{title:'Quality reviews',singular:'review',description:'Make thoughtful, consistent service a team habit.'},shifts:{title:'Coverage',singular:'shift',description:'Plan coverage without losing sight of local time.'}}
export const kinds=Object.keys(labels) as Kind[]
export {setDisplayTimezone,getDisplayTimezone,formatDateTime,formatDate,formatTime} from './datetime'
import {formatDateTimeShort} from './datetime'
/** Short stamp in the display timezone (user's zone, Dhaka by default). */
export const dateTime=(value:string)=>formatDateTimeShort(value)
export function statusLabel(value:string){return value.replaceAll('_',' ').replace(/^./,c=>c.toUpperCase())}
