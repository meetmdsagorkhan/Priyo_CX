import {useEffect,useRef,useState} from 'react'
import {LoadingState} from './States'
import {ArrowLeft,Send} from 'lucide-react'
import AttachmentPicker,{encodeFile} from './AttachmentPicker'
import {api,ApiError} from './types'
import {portalStrings,type PortalLang} from './portalI18n'

type Answer=string|number|boolean
type Question={key:string;label:string;type:'text'|'textarea'|'email'|'number'|'select'|'checkbox'|'date';required:boolean;options:string[];visible_if:{field:string;equals:Answer}|null}
type RequestForm={id:string;version:number;group_id:number;title:string;description:string;fields:Question[]}
type FormDraft={id:string;version:number;values:Record<string,Answer>}
type Options={groups:{id:number;name:string}[];attachment_uploads:boolean;attachment_scanner?:{configured:boolean;state:string;detail:string};forms:RequestForm[]}

function readFormDraft(key:string):FormDraft|null {
 try{return JSON.parse(sessionStorage.getItem(key)||'null')}
 catch{return null}
}
type Receipt={status:string;ticket:{id:number;number:string}|null}

export default function NewPortalRequest({userId,onBack,onSaved,onExpired,embedded=false,lang='en'}:{
 embedded?:boolean;lang?:PortalLang;userId:number;onBack:()=>void;onSaved:(id:number,message:string)=>void;onExpired:(message:string)=>void
}){
 const t=portalStrings[lang]
 const key='priyo-portal-new:'+userId+':'
 const [title,setTitle]=useState(()=>sessionStorage.getItem(key+'title')||'')
 const [body,setBody]=useState(()=>sessionStorage.getItem(key+'body')||'')
 const [group,setGroup]=useState(()=>Number(sessionStorage.getItem(key+'group'))||0)
 const [formDraft,setFormDraft]=useState(()=>readFormDraft(key+'form'))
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
 const availableForms=options?.forms?.filter(row=>row.group_id===group)??[]
 const selectedForm=availableForms.find(row=>row.id===formDraft?.id&&row.version===formDraft.version)
 const visibleQuestions:Question[]=[]
 const answers:Record<string,Answer>={}
 if(selectedForm&&formDraft){
  for(const question of selectedForm.fields){
   if(question.visible_if&&answers[question.visible_if.field]!==question.visible_if.equals)continue
   visibleQuestions.push(question)
   const value=formDraft.values[question.key]
   if(value!==undefined&&value!=='')answers[question.key]=typeof value==='string'?value.trim():value
  }
 }
 const canSubmit=validGroup&&(!formDraft||selectedForm)&&title.trim()&&body.trim()&&!lostFiles&&(!files.length||options?.attachment_uploads)

 function store(field:string,value:string){
  if(value)sessionStorage.setItem(key+field,value)
  else sessionStorage.removeItem(key+field)
 }

 function updateForm(draft:FormDraft|null){
  setFormDraft(draft)
  store('form',draft?JSON.stringify(draft):'')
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
  for(const field of ['title','body','group','form','files','request'])store(field,'')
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
   const result=await api<Receipt>('/portal/tickets','POST',{
    request_id:requestId,title:title.trim(),body:body.trim(),group_id:group,attachments,
    ...(selectedForm&&{form:{id:selectedForm.id,version:selectedForm.version,values:answers}})
   })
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
   {!embedded&&<button className="desk-icon" aria-label={t.backToRequests} title="Back to your requests" disabled={!!busy} onClick={onBack}><ArrowLeft size={18}/></button>}
   <div><h2 id="portal-new-title" ref={heading} tabIndex={-1}>{t.newSupportRequest}</h2></div>
  </header>
  <div className="portal-intake">
   {loading&&<LoadingState label="Loading support departments…"/>}
   {options&&!options.groups.length&&<p>New requests are currently unavailable. You can still view your existing requests.</p>}
   {error&&<p className="desk-error" role="alert">{error}</p>}
   {options&&options.groups.length>0&&<form onSubmit={e=>{e.preventDefault();void submit()}}>
    <fieldset disabled={!!busy||!!receipt} className="portal-intake-fields">
     <label>{t.department}<select required value={validGroup?group:''} onChange={e=>{setGroup(Number(e.target.value));store('group',e.target.value)}}>
      <option value="" disabled>{t.chooseDepartment}</option>
      {options.groups.map(row=><option key={row.id} value={row.id}>{row.name}</option>)}
     </select></label>
     {(availableForms.length>0||formDraft)&&<label>Issue type<select value={selectedForm?.id??(formDraft?'unavailable':'')} onChange={e=>{
      const form=availableForms.find(row=>row.id===e.target.value)
      updateForm(form?{id:form.id,version:form.version,values:{}}:null)
     }}>
      {formDraft&&!selectedForm&&<option value="unavailable" disabled>Previous form unavailable</option>}
      <option value="">General request</option>
      {availableForms.map(row=><option key={row.id} value={row.id}>{row.title}</option>)}
     </select></label>}
     {formDraft&&!selectedForm&&<p role="status">This form changed or is unavailable for this department. Choose a current issue type or a general request.</p>}
     {selectedForm?.description&&<p>{selectedForm.description}</p>}
     {formDraft&&visibleQuestions.map(question=><RequestQuestion key={question.key} question={question} value={formDraft.values[question.key]} onChange={value=>updateForm({...formDraft,values:{...formDraft.values,[question.key]:value}})}/>)}
     <label>{t.subject}<input required maxLength={200} value={title} onChange={e=>{setTitle(e.target.value);store('title',e.target.value)}}/></label>
     <label>{t.whatHelp}<textarea required maxLength={40000} rows={7} value={body} onChange={e=>{setBody(e.target.value);store('body',e.target.value)}}/></label>
     {options.attachment_uploads?<AttachmentPicker files={files} lang={lang} disabled={!!busy||!!receipt} onChange={updateFiles} onError={setError} visibilityHint="Files appear in your request history."/>:<p>{options.attachment_scanner?.detail||t.uploadsUnavailable}</p>}
     {lostFiles&&<p role="status">Reattach the files you selected before leaving this form, or <button type="button" className="desk-secondary" onClick={()=>updateFiles([])}>Continue without files</button></p>}
     {!options.attachment_uploads&&files.length>0&&<button type="button" className="desk-secondary" onClick={()=>updateFiles([])}>Remove selected files</button>}
     <button className="desk-primary" disabled={!canSubmit||loading}><Send size={15}/>{busy==='submit'?t.submitting:t.submitRequest}</button>
    </fieldset>
   </form>}
   {error&&formDraft&&!receipt&&!busy&&<button className="desk-secondary" onClick={()=>void loadOptions()}>Refresh form options</button>}
   {!loading&&(!options||!options.groups.length)&&<button className="desk-secondary" disabled={!!busy} onClick={()=>void loadOptions()}>Refresh departments</button>}
   {receipt&&busy!=='submit'&&<div className="desk-error" role="status">
    <p>Your request may already be saved. Check its result before submitting again.</p>
    <button disabled={!!busy} onClick={()=>void check()}>{busy==='check'?'Checking…':'Check saved result'}</button>
    {!embedded&&<button disabled={!!busy} onClick={onBack}>Review your requests</button>}
    <button disabled={!!busy} onClick={()=>{store('request','');setReceipt('');setError('')}}>I checked my requests. Start another submission</button>
   </div>}
  </div>
 </section>
}

function RequestQuestion({question,value,onChange}:{question:Question;value:Answer|undefined;onChange:(value:Answer)=>void}){
 const {label,type,required,options}=question
 if(type==='checkbox')return <label className="portal-question-check"><input type="checkbox" checked={value===true} required={required} onChange={e=>onChange(e.target.checked)}/>{label}</label>
 return <label>{label}
  {type==='textarea'?<textarea rows={3} maxLength={10000} required={required} value={String(value??'')} onChange={e=>onChange(e.target.value)}/>
  :type==='select'?<select required={required} value={String(value??'')} onChange={e=>onChange(e.target.value)}><option value="">Choose an answer</option>{options.map(option=><option key={option}>{option}</option>)}</select>
  :<input type={type} required={required} step={type==='number'?'any':undefined} maxLength={type==='email'?254:10000} value={String(value??'')} onChange={e=>onChange(type==='number'&&e.target.value!==''?e.target.valueAsNumber:e.target.value)}/>}
 </label>
}
