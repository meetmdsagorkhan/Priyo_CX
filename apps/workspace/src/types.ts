export type Data = Record<string, any>
export type Kind = 'incidents'|'approvals'|'forms'|'guides'|'reviews'|'shifts'
export type CXRecord = {id:string;kind:string;group_id:number;ticket_id:number|null;author_id:number;data:Data;version:number;created_at:string;updated_at:string}
export type User = {id:number;name:string;manager:boolean;group_ids:number[];timezone:string}
export type Group = {id:number;name:string;can_write?:boolean}
export type Page = {items:CXRecord[];next_offset:number|null}
export class ApiError extends Error { status:number; constructor(message:string,status:number){super(message);this.status=status} }
export async function api<T>(path:string,method='GET',body?:unknown):Promise<T>{
 const controller=new AbortController()
 const timer=setTimeout(()=>controller.abort(),60000)
 try{
  const response=await fetch('/priyo/cx'+path,{method,credentials:'same-origin',signal:controller.signal,headers:body===undefined?{}:{'Content-Type':'application/json','X-Priyo-Request':'1'},body:body===undefined?undefined:JSON.stringify(body)})
  let data
  try{data=await response.json()}catch(e){
   if(controller.signal.aborted)throw e
   throw new ApiError('The server returned an unreadable result. A submitted change may have been saved; check its saved result before trying again.',response.ok?502:response.status)
  }
  if(!response.ok)throw new ApiError(typeof data?.detail==='string'?data.detail:'Check the information and try again.',response.status)
  return data
 }catch(e){
  if(controller.signal.aborted)throw new Error('The request timed out. A submitted change may have been saved; check its saved result before trying again.')
  throw e
 }finally{clearTimeout(timer)}
}
export const labels:Record<Kind,{title:string;singular:string;description:string}>={incidents:{title:'Incidents',singular:'incident',description:'Coordinate service issues and the cases they affect.'},approvals:{title:'Approvals',singular:'approval request',description:'Keep sensitive decisions accountable and moving.'},forms:{title:'Forms',singular:'form',description:'Collect the information each investigation needs.'},guides:{title:'Guides',singular:'guide',description:'Give every agent a clear path to the next step.'},reviews:{title:'Quality reviews',singular:'review',description:'Make thoughtful, consistent service a team habit.'},shifts:{title:'Coverage',singular:'shift',description:'Plan coverage without losing sight of local time.'}}
export const kinds=Object.keys(labels) as Kind[]
let displayTimezone='Asia/Dhaka'
export const setDisplayTimezone=(value:string)=>{displayTimezone=value}
export const dateTime=(value:string)=>new Intl.DateTimeFormat(undefined,{timeZone:displayTimezone,month:'short',day:'numeric',hour:'numeric',minute:'2-digit'}).format(new Date(value))
export function statusLabel(value:string){return value.replaceAll('_',' ').replace(/^./,c=>c.toUpperCase())}
