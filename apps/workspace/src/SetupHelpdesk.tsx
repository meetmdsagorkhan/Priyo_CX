// Setup › Helpdesk — only when Priyo Helpdesk runs on its own core (no Zammad).
// Staff and departments, email mailboxes and the send log, saved replies,
// helpdesk switches, and the signed-in person's own two-step sign-in.
// Administrators manage everything except two-step sign-in, which every
// signed-in person sets up for themselves. Passwords are never shown back.
import {useCallback,useEffect,useState} from 'react'
import {EmptyState,LoadingState} from './States'
import {Check,KeyRound,ShieldCheck,Trash2,UserPlus} from 'lucide-react'
import {api} from './types'
import {Field,Section,SetupNote,Toggle} from './SetupShared'

type Access='read'|'change'|'full'
type Department={id:number;name:string;active:boolean;email_address:string}
type StaffMember={id:number;email:string;firstname:string;lastname:string;active:boolean;admin:boolean;agent:boolean;lead?:boolean;viewer?:boolean;roles?:{id:number;name:string}[];departments:Record<string,Access>;password_set:boolean;two_step:boolean;locked:boolean}
type Reply={id:number;name:string;keywords:string;content:string;active:boolean;group_ids:number[]}
type Switch={key:string;label:string;value:boolean}

const ACCESS_LABEL:Record<Access,string>={read:'Read only',change:'Can answer',full:'Full'}
// Only the editable fields go back to the server (it refuses unknown ones).

function message(e:unknown){return (e as Error).message||'Something went wrong. Check the saved result before trying again.'}

function DepartmentAccess({departments,value,onChange}:{departments:Department[];value:Record<string,Access>;onChange:(next:Record<string,Access>)=>void}){
 return<fieldset className="cx-setup-columns"><legend>Departments</legend>{departments.map(d=><label key={d.id}><select aria-label={`Access to ${d.name}`} value={value[String(d.id)]||''} onChange={e=>{const next={...value};if(e.target.value)next[String(d.id)]=e.target.value as Access;else delete next[String(d.id)];onChange(next)}}><option value="">No access</option>{(Object.keys(ACCESS_LABEL) as Access[]).map(a=><option key={a} value={a}>{ACCESS_LABEL[a]}</option>)}</select> {d.name}{d.active?'':' (inactive)'}</label>)}</fieldset>
}

function StaffSection({onDepartments}:{onDepartments:(d:Department[])=>void}){
 const [items,setItems]=useState<StaffMember[]|null>(null)
 const [departments,setDepartments]=useState<Department[]>([])
 const [error,setError]=useState('');const [notice,setNotice]=useState('');const [link,setLink]=useState('');const [busy,setBusy]=useState(false)
 const [form,setForm]=useState({email:'',firstname:'',lastname:'',admin:false,agent:true,departments:{} as Record<string,Access>})
 const [editing,setEditing]=useState<number|null>(null);const [edit,setEdit]=useState<Record<string,Access>>({})
 const [newDept,setNewDept]=useState('')
 const load=useCallback(async()=>{try{const r=await api<{items:StaffMember[];departments:Department[]}>('/core/staff');setItems(r.items);setDepartments(r.departments);onDepartments(r.departments);setError('')}catch(e){setError(message(e));setItems([])}},[onDepartments])
 useEffect(()=>{void load()},[load])
 async function run(action:()=>Promise<void>){setBusy(true);setError('');setNotice('');try{await action()}catch(e){setError(message(e))}finally{setBusy(false)}}
 return<Section title="Staff and departments" blurb="Invite agents and administrators, choose which departments they work in, and switch people off when they leave.">
  {error?<p className="cx-setup-error" role="alert">{error}</p>:null}
  {notice?<p className="cx-setup-notice" role="status">{notice}</p>:null}
  {link?<div className="cx-setup-notice" role="status"><p>Send this one-time link to the person (valid 48 hours, works once). It was also queued as an email, which goes out once a mailbox is set up.</p><input readOnly value={link} aria-label="Set-password link" onFocus={e=>e.currentTarget.select()}/><button type="button" className="cx-setup-text-button" onClick={()=>void navigator.clipboard?.writeText(link).then(()=>setNotice('Link copied.'))}>Copy link</button> <button type="button" className="cx-setup-text-button" onClick={()=>setLink('')}>Hide link</button></div>:null}
  {items===null?<LoadingState label="Loading staff…"/>:items.length===0?<EmptyState compact title="No staff yet."/>:<ul className="cx-setup-list">{items.map(s=><li key={s.id}>
   <strong>{[s.firstname,s.lastname].filter(Boolean).join(' ')||s.email}</strong><span>{s.email}</span>
   <span>{(s.roles?.length?s.roles.map(r=>r.name):[s.admin?'Administrator':'',s.agent?'Agent':'',s.lead?'Lead':'',s.viewer?'Viewer':''].filter(Boolean)).join(' · ')}{s.active?'':' · Switched off'}{s.password_set?'':' · Invited, no password yet'}{s.two_step?' · Two-step on':''}{s.locked?' · Locked':''}</span>
   {editing===s.id?<div className="cx-setup-form"><DepartmentAccess departments={departments} value={edit} onChange={setEdit}/><div className="cx-setup-row-actions"><button type="button" disabled={busy} onClick={()=>void run(async()=>{await api(`/core/staff/${s.id}`,'PUT',{departments:edit});setEditing(null);setNotice('Access saved.');await load()})}><Check size={14}/>Save access</button><button type="button" onClick={()=>setEditing(null)}>Cancel</button></div></div>:
   <span className="cx-setup-row-actions">
    <button type="button" disabled={busy||!s.active} onClick={()=>{setEditing(s.id);setEdit(s.departments)}}>Departments</button>
    <button type="button" className={s.admin?'cx-danger-action':undefined} disabled={busy||!s.active} onClick={()=>{if(s.admin&&!window.confirm(`Remove administrator access from ${s.email}? They will no longer be able to manage Setup, staff or departments.`))return;void run(async()=>{await api(`/core/staff/${s.id}`,'PUT',{admin:!s.admin});setNotice(s.admin?'Administrator access removed.':'Administrator access given.');await load()})}}>{s.admin?'Remove admin':'Make admin'}</button>
    <button type="button" disabled={busy||!s.active} onClick={()=>void run(async()=>{const r=await api<{link:string}>(`/core/staff/${s.id}/invite`,'POST',{});setLink(r.link)})}><KeyRound size={14}/>New link</button>
    {s.locked?<button type="button" disabled={busy} onClick={()=>void run(async()=>{await api(`/core/staff/${s.id}/unlock`,'POST',{});setNotice('Unlocked.');await load()})}>Unlock</button>:null}
    <button type="button" className={s.active?'cx-danger-action':undefined} disabled={busy} onClick={()=>{if(s.active&&!window.confirm(`Switch off ${s.email}? They are signed out everywhere and cannot sign in until switched back on.`))return;void run(async()=>{await api(`/core/staff/${s.id}`,'PUT',{active:!s.active});setNotice(s.active?'Switched off.':'Switched on.');await load()})}}>{s.active?'Switch off':'Switch on'}</button>
   </span>}
  </li>)}</ul>}
  <form className="cx-setup-form" onSubmit={e=>{e.preventDefault();void run(async()=>{const r=await api<{link:string}>('/core/staff','POST',form);setLink(r.link);setForm({email:'',firstname:'',lastname:'',admin:false,agent:true,departments:{}});await load()})}}>
   <h4><UserPlus size={15} aria-hidden="true"/> Invite a person</h4>
   <Field label="Work email" required><input type="email" required value={form.email} onChange={e=>setForm({...form,email:e.target.value})}/></Field>
   <Field label="First name" required><input required value={form.firstname} onChange={e=>setForm({...form,firstname:e.target.value})}/></Field>
   <Field label="Last name"><input value={form.lastname} onChange={e=>setForm({...form,lastname:e.target.value})}/></Field>
   <Toggle checked={form.agent} onChange={v=>setForm({...form,agent:v})} label="Agent (answers tickets)"/>
   <Toggle checked={form.admin} onChange={v=>setForm({...form,admin:v})} label="Administrator (manages Setup)"/>
   <DepartmentAccess departments={departments} value={form.departments} onChange={d=>setForm({...form,departments:d})}/>
   <button className="cx-setup-primary" type="submit" disabled={busy||(!form.agent&&!form.admin)}>{busy?'Inviting…':'Invite'}</button>
  </form>
  <form className="cx-setup-inline" onSubmit={e=>{e.preventDefault();void run(async()=>{await api('/core/departments','POST',{name:newDept});setNewDept('');setNotice('Department added. You have full access to it.');await load()})}}>
   <Field label="New department" required><input required maxLength={160} value={newDept} onChange={e=>setNewDept(e.target.value)} placeholder="For example: Cards"/></Field>
   <button className="cx-setup-primary" type="submit" disabled={busy}>Add department</button>
  </form>
 </Section>
}

function RepliesSection({departments}:{departments:Department[]}){
 const [items,setItems]=useState<Reply[]|null>(null);const [error,setError]=useState('');const [busy,setBusy]=useState(false)
 const blank={name:'',keywords:'',content:'',active:true,group_ids:[] as number[]}
 const [form,setForm]=useState<typeof blank&{id?:number}>(blank)
 const load=useCallback(async()=>{try{setItems((await api<{items:Reply[]}>('/core/replies')).items);setError('')}catch(e){setError(message(e));setItems([])}},[])
 useEffect(()=>{void load()},[load])
 async function run(action:()=>Promise<void>){setBusy(true);setError('');try{await action()}catch(e){setError(message(e))}finally{setBusy(false)}}
 return<Section title="Saved replies" blurb="Ready-made answers agents insert into a reply. Limit one to departments, or leave all unticked for every department.">
  {error?<p className="cx-setup-error" role="alert">{error}</p>:null}
  {items===null?<LoadingState label="Loading saved replies…"/>:items.length===0?<EmptyState compact title="No saved replies yet."/>:<ul className="cx-setup-list">{items.map(r=><li key={r.id}>
   <strong>{r.name}</strong><span>{r.keywords||'No keywords'}{r.active?'':' · Off'} · {r.group_ids.length?r.group_ids.map(g=>departments.find(d=>d.id===g)?.name||'a department').join(', '):'All departments'}</span>
   <span className="cx-setup-row-actions"><button type="button" disabled={busy} onClick={()=>setForm({id:r.id,name:r.name,keywords:r.keywords,content:r.content,active:r.active,group_ids:r.group_ids})}>Edit</button><button type="button" className="cx-danger-action" disabled={busy} aria-label={`Delete ${r.name}`} onClick={()=>{if(!window.confirm(`Delete the saved reply “${r.name}”? Agents will no longer be able to insert it.`))return;void run(async()=>{await api(`/core/replies/${r.id}/delete`,'POST',{});await load()})}}><Trash2 size={14}/></button></span>
  </li>)}</ul>}
  <form className="cx-setup-form" onSubmit={e=>{e.preventDefault();const {id,...body}=form;void run(async()=>{await api(id?`/core/replies/${id}`:'/core/replies',id?'PUT':'POST',body);setForm(blank);await load()})}}>
   <h4>{form.id?'Edit saved reply':'New saved reply'}</h4>
   <Field label="Name" required><input required maxLength={250} value={form.name} onChange={e=>setForm({...form,name:e.target.value})}/></Field>
   <Field label="Keywords" hint="Words agents search for"><input maxLength={500} value={form.keywords} onChange={e=>setForm({...form,keywords:e.target.value})}/></Field>
   <Field label="Text" hint="You can use {customer_name}, {customer_first_name}, {agent_name}, {number} (ticket number) and {title}; they are filled in when an agent inserts the reply."><textarea required rows={5} maxLength={20000} value={form.content} onChange={e=>setForm({...form,content:e.target.value})}/></Field>
   <fieldset className="cx-setup-columns"><legend>Departments</legend>{departments.map(d=><label key={d.id}><input type="checkbox" checked={form.group_ids.includes(d.id)} onChange={e=>setForm({...form,group_ids:e.target.checked?[...form.group_ids,d.id]:form.group_ids.filter(g=>g!==d.id)})}/> {d.name}</label>)}</fieldset>
   <Toggle checked={form.active} onChange={v=>setForm({...form,active:v})} label="Available to agents"/>
   <div className="cx-setup-row-actions"><button className="cx-setup-primary" type="submit" disabled={busy}>{busy?'Saving…':form.id?'Save reply':'Add reply'}</button>{form.id?<button type="button" onClick={()=>setForm(blank)}>Cancel</button>:null}</div>
  </form>
 </Section>
}

function SwitchesSection(){
 const [items,setItems]=useState<Switch[]|null>(null);const [error,setError]=useState('');const [busy,setBusy]=useState('')
 useEffect(()=>{api<{items:Switch[]}>('/core/settings').then(r=>setItems(r.items)).catch(e=>{setError(message(e));setItems([])})},[])
 return<Section title="Helpdesk switches">
  {error?<p className="cx-setup-error" role="alert">{error}</p>:null}
  {items===null?<LoadingState label="Loading…"/>:items.map(s=><Toggle key={s.key} checked={s.value} disabled={busy===s.key} label={s.label} onChange={value=>{setBusy(s.key);setError('');api<Switch>(`/core/settings/${s.key}`,'PUT',{value}).then(()=>setItems(list=>list&&list.map(i=>i.key===s.key?{...i,value}:i))).catch(e=>setError(message(e))).finally(()=>setBusy(''))}}/>)}
 </Section>
}

export function TwoStepSection(){
 const [state,setState]=useState<{mfa_enabled:boolean}|null>(null);const [setup,setSetup]=useState<{secret:string;uri:string}|null>(null)
 const [code,setCode]=useState('');const [error,setError]=useState('');const [notice,setNotice]=useState('');const [busy,setBusy]=useState(false);const [recoveryCodes,setRecoveryCodes]=useState<string[]|null>(null)
 const load=useCallback(()=>api<{mfa_enabled:boolean}>('/auth/session').then(setState).catch(e=>{setError(message(e));setState({mfa_enabled:false})}),[])
 useEffect(()=>{void load()},[load])
 async function run(action:()=>Promise<void>){setBusy(true);setError('');setNotice('');try{await action()}catch(e){setError(message(e))}finally{setBusy(false)}}
 return<Section title="Two-step sign-in (your account)" blurb="After your password, sign-in also asks for a 6-digit code from an authenticator app on your phone (Google Authenticator, Microsoft Authenticator, 1Password…).">
  {error?<p className="cx-setup-error" role="alert">{error}</p>:null}
  {notice?<p className="cx-setup-notice" role="status">{notice}</p>:null}
  {recoveryCodes?<div className="cx-setup-notice" role="status"><p><strong>Save these one-time recovery codes somewhere safe now.</strong> Each works once if you lose your authenticator. They are shown only now.</p><ul className="cx-recovery-codes">{recoveryCodes.map(c=><li key={c}><code>{c}</code></li>)}</ul><button type="button" onClick={()=>setRecoveryCodes(null)}>I saved them — hide</button></div>:null}
  {state===null?<LoadingState label="Loading…"/>:state.mfa_enabled?<form className="cx-setup-inline" onSubmit={e=>{e.preventDefault();void run(async()=>{await api('/auth/mfa/disable','POST',{code});setCode('');setNotice('Two-step sign-in is off.');await load()})}}>
   <p><ShieldCheck size={15} aria-hidden="true"/> Two-step sign-in is on.</p>
   <Field label="Current code to turn it off" required><input className="cx-input-xs" inputMode="numeric" autoComplete="one-time-code" pattern="[0-9]{6}" maxLength={6} required value={code} onChange={e=>setCode(e.target.value.replace(/\D/g,''))}/></Field>
   <button type="submit" className="cx-danger-action" disabled={busy} onClick={e=>{if(!window.confirm('Turn off two-step sign-in? Your account will be protected by your password only.'))e.preventDefault()}}>Turn off</button>
  </form>:setup?<form className="cx-setup-form" onSubmit={e=>{e.preventDefault();void run(async()=>{const r=await api<{recovery_codes?:string[]}>('/auth/mfa/confirm','POST',{code});setSetup(null);setCode('');setRecoveryCodes(r.recovery_codes||null);setNotice('Two-step sign-in is on. Keep your phone with the app, and save your recovery codes below.');await load()})}}>
   <p>In your authenticator app choose <em>Enter a setup key</em>, give it the name Priyo Helpdesk, and enter this key (time-based):</p>
   <input readOnly value={setup.secret.replace(/(.{4})/g,'$1 ').trim()} aria-label="Setup key" onFocus={e=>e.currentTarget.select()}/>
   <Field label="The 6-digit code the app shows now" required><input className="cx-input-xs" inputMode="numeric" autoComplete="one-time-code" pattern="[0-9]{6}" maxLength={6} required value={code} onChange={e=>setCode(e.target.value.replace(/\D/g,''))}/></Field>
   <button className="cx-setup-primary" type="submit" disabled={busy}>{busy?'Checking…':'Turn on'}</button>
  </form>:<button className="cx-setup-primary" type="button" disabled={busy} onClick={()=>void run(async()=>setSetup(await api<{secret:string;uri:string}>('/auth/mfa/setup','POST',{})))}>Set up two-step sign-in</button>}
 </Section>
}

export default function SetupHelpdesk(){
 const [departments,setDepartments]=useState<Department[]>([])
 // Administrators can read the switches; everyone else gets 403 and sees only their own two-step sign-in.
 const [admin,setAdmin]=useState<boolean|null>(null)
 useEffect(()=>{api('/core/settings').then(()=>setAdmin(true)).catch(()=>setAdmin(false))},[])
 return<div className="cx-setup-page">
  {admin===null?<LoadingState label="Loading…"/>:admin?<><StaffSection onDepartments={setDepartments}/><RepliesSection departments={departments}/><SwitchesSection/></>:<SetupNote>Staff, saved replies and switches are managed by administrators.</SetupNote>}
  <TwoStepSection/>
 </div>
}
