// Setup › People & access — real roles (Wave 3 G2 backend /cx/core/roles):
// built-ins (Admin, Agent, Customer, Lead, Viewer) are immutable and shown
// as such; custom roles can be created, edited and deleted (delete is
// refused while assigned). Lead/Viewer/custom roles are assigned to staff
// here via role_ids; Admin/Agent stay on the Staff screen.
import {useCallback,useEffect,useState} from 'react'
import {Plus,Trash2} from 'lucide-react'
import {api,ApiError} from './types'
import {Field,Section,SetupNote,Toggle} from './SetupShared'
import {EmptyState,LoadingState} from './States'

type Role={id:number;name:string;permissions:string[];active:boolean;builtin:boolean;members:number}
type StaffMember={id:number;email:string;firstname:string;lastname:string;active:boolean;admin:boolean;agent:boolean;
 lead:boolean;viewer:boolean;roles:{id:number;name:string}[]}
const PERMISSION_LABEL:Record<string,string>={'ticket.agent':'Answer tickets','ticket.viewer':'Read tickets only (viewer)',
 'chat.agent':'Live chat','admin.role':'Manage roles (lead)','admin.user':'Manage people (lead)','report':'Reports',
 'knowledge_base.reader':'Read knowledge base','knowledge_base.editor':'Edit knowledge base','user_preferences':'Own preferences'}

export default function SetupRoles(){
 const [roles,setRoles]=useState<Role[]|null>(null)
 const [staff,setStaff]=useState<StaffMember[]>([])
 const [customPermissions,setCustomPermissions]=useState<string[]>([])
 const [unavailable,setUnavailable]=useState('')
 const [error,setError]=useState('');const [notice,setNotice]=useState('');const [busy,setBusy]=useState(false)
 const [editing,setEditing]=useState<Role|null>(null)
 const [name,setName]=useState('');const [permissions,setPermissions]=useState<string[]>(['ticket.agent'])
 const [active,setActive]=useState(true)
 const [nameError,setNameError]=useState('');const [permissionsError,setPermissionsError]=useState('')
 const [assigning,setAssigning]=useState<number|null>(null);const [assignIds,setAssignIds]=useState<number[]>([])

 const load=useCallback(async()=>{
  try{
   const r=await api<{items:Role[];custom_permissions:string[]}>('/core/roles')
   setRoles(r.items);setCustomPermissions(r.custom_permissions);setUnavailable('')
   const s=await api<{items:StaffMember[]}>('/core/staff');setStaff(s.items)
  }catch(e){
   setRoles([])
   setUnavailable(e instanceof ApiError&&e.status===403
    ?'Roles are managed by administrators. Ask an administrator to change roles or assignments.'
    :'Roles need the Priyo core and an administrator account, so they cannot be shown here.')
  }
 },[])
 useEffect(()=>{void load()},[load])

 async function run(action:()=>Promise<void>){
  setBusy(true);setError('');setNotice('')
  try{await action()}catch(e){
   const err=e as ApiError
   if(err.fieldErrors?.name)setNameError(err.fieldErrors.name)
   if(err.fieldErrors?.permissions)setPermissionsError(err.fieldErrors.permissions)
   setError(err.message)
  }finally{setBusy(false)}
 }
 function startEdit(role:Role|null){
  setEditing(role);setName(role?.name||'');setPermissions(role?.permissions||['ticket.agent'])
  setActive(role?.active??true);setNameError('');setPermissionsError('')
 }
 function save(e:React.FormEvent){
  e.preventDefault()
  const clean=name.trim()
  setNameError(clean.length<2?'Give the role a name of at least 2 characters.':'')
  setPermissionsError(permissions.length===0?'Choose at least one permission.':'')
  if(clean.length<2||permissions.length===0)return
  void run(async()=>{
   if(editing)await api(`/core/roles/${editing.id}`,'PUT',{name:clean,permissions,active})
   else await api('/core/roles','POST',{name:clean,permissions,active})
   setNotice(editing?`Role “${clean}” saved.`:`Role “${clean}” created. Assign it to staff below.`)
   startEdit(null);await load()
  })
 }
 const assignable=(roles||[]).filter(r=>r.name!=='Customer'&&r.name!=='Admin'&&r.name!=='Agent')
 return <Section title="Roles" blurb="Built-in roles (Admin, Agent, Customer, Lead, Viewer) cannot be edited or deleted. Lead can supervise (exports, audit, reliability) without full administration; Viewer can read but never write. Permissions are enforced by Priyo Helpdesk. Custom roles carry only the permissions you choose — full administration always stays with the Admin role.">
  {error?<p className="cx-setup-error" role="alert">{error}</p>:null}
  {notice?<p className="cx-setup-notice" role="status">{notice}</p>:null}
  {roles===null?<LoadingState label="Loading roles…"/>
   :unavailable?<SetupNote>{unavailable}</SetupNote>
   :roles.length===0?<EmptyState title="No roles yet">Built-in roles appear here once the workspace is set up.</EmptyState>
   :<ul className="cx-setup-list">{roles.map(role=><li key={role.id}>
      <strong>{role.name}</strong>
      <span>{role.permissions.map(p=>PERMISSION_LABEL[p]||p).join(', ')||'No permissions'} · {role.members} member{role.members===1?'':'s'}{role.active?'':' · Inactive'}</span>
      {role.builtin?<span>Built-in role — cannot be edited or deleted</span>
       :<span className="cx-setup-row-actions">
         <button type="button" disabled={busy} onClick={()=>startEdit(role)}>Edit</button>
         <button type="button" className="cx-danger-action" disabled={busy} aria-label={`Delete ${role.name}`}
          onClick={()=>{if(!window.confirm(`Delete the role “${role.name}”? This is refused while anyone still has it.`))return
           void run(async()=>{await api(`/core/roles/${role.id}/delete`,'POST',{});setNotice(`Role “${role.name}” deleted.`);await load()})}}>
          <Trash2 size={14}/></button></span>}
     </li>)}</ul>}
  {!unavailable&&roles!==null&&<>
   <form className="cx-setup-form" onSubmit={save} noValidate>
    <h4>{editing?`Edit role “${editing.name}”`:'New custom role'}</h4>
    <Field label="Role name" required error={nameError||undefined}>
     <input required maxLength={80} value={name} aria-invalid={!!nameError}
      onChange={e=>{setName(e.target.value);setNameError('')}} placeholder="For example: Cards supervisor"/></Field>
    <fieldset className="cx-setup-columns" aria-invalid={!!permissionsError}>
     <legend>Permissions{permissionsError?<small className="cx-field-error" role="alert"> {permissionsError}</small>:null}</legend>
     {customPermissions.map(p=><label key={p}><input type="checkbox" checked={permissions.includes(p)}
       onChange={e=>{setPermissions(e.target.checked?[...permissions,p]:permissions.filter(x=>x!==p));setPermissionsError('')}}/>
       {PERMISSION_LABEL[p]||p}</label>)}
    </fieldset>
    <Toggle checked={active} onChange={setActive} label="Role is active"/>
    <div className="cx-setup-row-actions">
     <button className="cx-setup-primary" type="submit" disabled={busy}><Plus size={14}/>{editing?'Save role':'Create role'}</button>
     {editing?<button type="button" disabled={busy} onClick={()=>startEdit(null)}>Cancel</button>:null}
    </div>
   </form>
   <h4>Assign Lead, Viewer and custom roles</h4>
   <p>Admin and Agent are set on the Staff screen. Viewer is read-only even with department access.</p>
   {staff.length===0?<EmptyState compact title="No staff yet. Invite people on the Staff screen first."/>
    :<ul className="cx-setup-list">{staff.map(member=><li key={member.id}>
      <strong>{[member.firstname,member.lastname].filter(Boolean).join(' ')||member.email}</strong>
      <span>{member.email} · {member.roles.map(r=>r.name).join(', ')||'No roles'}{member.active?'':' · Switched off'}</span>
      {assigning===member.id?<div className="cx-setup-form">
        <fieldset className="cx-setup-columns"><legend>Lead, Viewer and custom roles for {member.email}</legend>
         {assignable.map(role=><label key={role.id}><input type="checkbox" checked={assignIds.includes(role.id)}
           onChange={e=>setAssignIds(e.target.checked?[...assignIds,role.id]:assignIds.filter(id=>id!==role.id))}/>
           {role.name}{role.builtin?' (built-in)':''}</label>)}
        </fieldset>
        <div className="cx-setup-row-actions">
         <button type="button" className="cx-setup-primary" disabled={busy} onClick={()=>void run(async()=>{
           await api(`/core/staff/${member.id}`,'PUT',{role_ids:assignIds})
           setAssigning(null);setNotice(`Roles saved for ${member.email}.`);await load()})}>Save roles</button>
         <button type="button" disabled={busy} onClick={()=>setAssigning(null)}>Cancel</button>
        </div></div>
       :<span className="cx-setup-row-actions"><button type="button" disabled={busy||!member.active}
         onClick={()=>{setAssigning(member.id);setAssignIds(member.roles.map(r=>r.id).filter(id=>assignable.some(r=>r.id===id)))}}>
         Assign roles</button></span>}
     </li>)}</ul>}
  </>}
 </Section>
}
