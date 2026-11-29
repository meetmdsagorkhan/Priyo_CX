import {useEffect,useRef,useState} from 'react'
import {ArrowLeft,Send} from 'lucide-react'
import AttachmentPicker,{encodeFile} from './AttachmentPicker'
import {api,ApiError} from './types'

type Options={groups:{id:number;name:string}[];attachment_uploads:boolean}
type Receipt={status:string;ticket:{id:number;number:string}|null}

export default function NewPortalRequest({userId,onBack,onSaved,onExpired}:{
 userId:number;onBack:()=>void;onSaved:(id:number,message:string)=>void;onExpired:(message:string)=>void
}){
 const key='priyo-portal-new:'+userId+':'
 const [title,setTitle]=useState(()=>sessionStorage.getItem(key+'title')||'')
 const [body,setBody]=useState(()=>sessionStorage.getItem(key+'body')||'')
 const [group,setGroup]=useState(()=>Number(sessionStorage.getItem(key+'group'))||0)
 const [files,setFiles]=useState<File[]>([])
 const [lostFiles,setLostFiles]=useState(()=>sessionStorage.getItem(key+'files')==='1')
 const [receipt,setReceipt]=useState(()=>sessionStorage.getItem(key+'request')||'')
 const [options,setOptions]=useState<Options|null>(null)
 const [loading,setLoading]=useState(true)
 const [busy,setBusy]=useState<'submit'|'check'|null>(null)
 const [error,setError]=useState('')
 const heading=useRef<HTMLHeadingElement>(null)
 const mounted=useRef(false)
 const validGroup=!!options?.groups.some(row=>row.id===group)
 const canSubmit=validGroup&&title.trim()&&body.trim()&&!lostFiles&&(!files.length||options?.attachment_uploads)

 function store(field:string,value:string){
  if(value)sessionStorage.setItem(key+field,value)
  else sessionStorage.removeItem(key+field)
 }

 async function loadOptions(){
  setLoading(true)
  setError('')
  try{
   const data=await api<Options>('/portal/request-options')
   if(!mounted.current)return
   setOptions(data)
   setGroup(current=>data.groups.some(row=>row.id===current)?current:data.groups.length===1?data.groups[0].id:0)
  }catch(e){
   if(!mounted.current)return
   if(e instanceof ApiError&&e.status===401)onExpired(e.message)
   setError((e as Error).message)
  }finally{
   if(mounted.current)setLoading(false)
  }
 }

 useEffect(()=>{
  mounted.current=true
  const frame=requestAnimationFrame(()=>heading.current?.focus())
  void loadOptions()
  return()=>{mounted.current=false;cancelAnimationFrame(frame)}
 },[])

 function updateFiles(value:File[]){
  setFiles(value)
  setLostFiles(false)
  store('files',value.length?'1':'')
 }

 function confirm(result:Receipt,recovered:boolean){
  if(result.status!=='posted'||!result.ticket?.id)return false
  for(const field of ['title','body','group','files','request'])store(field,'')
  if(mounted.current)onSaved(result.ticket.id,'Request #'+result.ticket.number+(recovered?' recovered without resending.':' submitted.'))
  return true
 }

 async function submit(){
  if(!canSubmit||busy||loading||receipt)return
  setBusy('submit')
  setError('')
  try{
   const attachments=await Promise.all(files.map(encodeFile))
   if(!mounted.current)return
   const requestId=crypto.randomUUID()
   store('request',requestId)
   setReceipt(requestId)
   const result=await api<Receipt>('/portal/tickets','POST',{request_id:requestId,title:title.trim(),body:body.trim(),group_id:group,attachments})
   if(!confirm(result,false))throw new Error('There is no confirmed saved result for this request.')
  }catch(e){
   if(e instanceof ApiError&&[413,415,422,424].includes(e.status)){
    store('request','')
    if(mounted.current)setReceipt('')
   }
   if(mounted.current){
    if(e instanceof ApiError&&e.status===401)onExpired(e.message)
    setError((e as Error).message)
   }
  }finally{
   if(mounted.current)setBusy(null)
  }
 }

 async function check(){
  if(!receipt||busy)return
  setBusy('check')
  setError('')
  try{
   const result=await api<Receipt>('/portal/ticket-requests/'+receipt)
   if(!confirm(result,true)&&mounted.current){
    setError(result.status==='rejected'?'The support service rejected this request. Review your request list before starting another.':'Saving is still unconfirmed. Review your request list before starting another.')
   }
  }catch(e){
   if(mounted.current){
    if(e instanceof ApiError&&e.status===401)onExpired(e.message)
    setError((e as Error).message)
   }
  }finally{
   if(mounted.current)setBusy(null)
  }
 }

 return <section className="portal-thread" aria-labelledby="portal-new-title">
  <header className="portal-thread-header">
   <button className="desk-icon" aria-label="Back to your requests" disabled={!!busy} onClick={onBack}><ArrowLeft size={18}/></button>
   <div><h2 id="portal-new-title" ref={heading} tabIndex={-1}>New support request</h2></div>
  </header>
  <div className="portal-intake">
   {loading&&<p role="status">Loading support departments…</p>}
   {options&&!options.groups.length&&<p>New requests are currently unavailable. You can still view your existing requests.</p>}
   {options&&options.groups.length>0&&<form onSubmit={e=>{e.preventDefault();void submit()}}>
    <fieldset disabled={!!busy||!!receipt} className="portal-intake-fields">
     <label>Support department<select required value={validGroup?group:''} onChange={e=>{setGroup(Number(e.target.value));store('group',e.target.value)}}>
      <option value="" disabled>Choose a department</option>
      {options.groups.map(row=><option key={row.id} value={row.id}>{row.name}</option>)}
     </select></label>
     <label>Subject<input required maxLength={200} value={title} onChange={e=>{setTitle(e.target.value);store('title',e.target.value)}}/></label>
     <label>What do you need help with?<textarea required maxLength={40000} rows={7} value={body} onChange={e=>{setBody(e.target.value);store('body',e.target.value)}}/></label>
     {options.attachment_uploads?<AttachmentPicker files={files} disabled={!!busy||!!receipt} onChange={updateFiles} onError={setError} visibilityHint="Files appear in your request history."/>:<p>File uploads are currently unavailable.</p>}
     {lostFiles&&<p role="status">Reattach the files you selected before leaving this form, or <button type="button" className="desk-secondary" onClick={()=>updateFiles([])}>Continue without files</button></p>}
     {!options.attachment_uploads&&files.length>0&&<button type="button" className="desk-secondary" onClick={()=>updateFiles([])}>Remove selected files</button>}
     <button className="desk-primary" disabled={!canSubmit||loading}><Send size={15}/>{busy==='submit'?'Submitting…':'Submit request'}</button>
    </fieldset>
   </form>}
   {error&&<p className="desk-error" role="alert">{error}</p>}
   {!loading&&(!options||!options.groups.length)&&<button className="desk-secondary" disabled={!!busy} onClick={()=>void loadOptions()}>Refresh departments</button>}
   {receipt&&busy!=='submit'&&<div className="desk-error" role="status">
    <p>Your request may already be saved. Check its result before submitting again.</p>
    <button disabled={!!busy} onClick={()=>void check()}>{busy==='check'?'Checking…':'Check saved result'}</button>
    <button disabled={!!busy} onClick={onBack}>Review your requests</button>
    <button disabled={!!busy} onClick={()=>{store('request','');setReceipt('');setError('')}}>I checked my requests. Start another submission</button>
   </div>}
  </div>
 </section>
}
