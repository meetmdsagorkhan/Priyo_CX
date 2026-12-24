import {useEffect,useState} from 'react'
import {EmptyState,LoadingState} from './States'
import {presentDateTime} from './present'
import {FolderTree,Plus,ArrowUp,ArrowDown} from 'lucide-react'
import {api,type Group} from './types'

export type KbCategory={id:string;group_id:number;name:string;parent_id:string|null;native_category_id:number|null;departments:number[];active:boolean;deleted:boolean;sort_order:number;updated_at:string}
type AccessRule={category_id:string;group_ids:number[];roles:string[];audience:'agents'|'departments'|'public';updated_at:string}

// Manage KB (increment 21): organise categories (create, rename,
// active/inactive, parent, sort order, departments) and decide who
// may use each category. Categories are bridge-side organisation;
// the native category id is what publication uses in Zammad.
export default function KbManage({groups,user}:{groups:Group[];user:{manager:boolean}}){
 const writableGroups=groups.filter(g=>g.can_write!==false)
 const [items,setItems]=useState<KbCategory[]>([])
 const [showInactive,setShowInactive]=useState(false)
 const [error,setError]=useState('');const [loading,setLoading]=useState(true);const [busy,setBusy]=useState(false)
 const [name,setName]=useState(''),[parentId,setParentId]=useState(''),[nativeId,setNativeId]=useState(''),[groupId,setGroupId]=useState(writableGroups[0]?.id||0)
 const [departments,setDepartments]=useState<number[]>([])
 const [renaming,setRenaming]=useState(''),[renameValue,setRenameValue]=useState('')
 const [accessCategory,setAccessCategory]=useState('')
 const [access,setAccess]=useState<AccessRule|null>(null)
 const [accessAudience,setAccessAudience]=useState<'agents'|'departments'|'public'>('agents')
 const [accessGroups,setAccessGroups]=useState<number[]>([]),[accessRoles,setAccessRoles]=useState<string[]>(['agent'])
 const [notice,setNotice]=useState(''),[lastDisabled,setLastDisabled]=useState<KbCategory|null>(null)
 function load(){
  setLoading(true);setError('')
  void api<{items:KbCategory[]}>('/desk/knowledge/categories?include_inactive=true').then(d=>setItems(d.items)).catch(e=>setError((e as Error).message)).finally(()=>setLoading(false))
 }
 useEffect(load,[])
 const shown=items.filter(c=>showInactive||c.active)
 function toggleDepartment(id:number){
  setDepartments(old=>old.includes(id)?old.filter(v=>v!==id):[...old,id])
 }
 async function create(e:React.FormEvent){
  e.preventDefault();if(!name.trim()||!groupId||busy)return
  setBusy(true);setError('')
  try{
   await api('/desk/knowledge/categories','POST',{group_id:groupId,name:name.trim(),parent_id:parentId||null,native_category_id:nativeId.trim()?Number(nativeId):null,departments})
   setName('');setParentId('');setNativeId('');setDepartments([]);load()
  }catch(err){setError((err as Error).message)}finally{setBusy(false)}
 }
 async function setActive(category:KbCategory,active:boolean){
  if(!active&&!window.confirm(`Disable “${category.name}”? The category and its articles will be hidden from the public help centre and public search until you enable it again. Staff can still see and manage them here.`))return
  setBusy(true);setError('');setNotice('')
  try{
   await api(`/desk/knowledge/categories/${category.id}/${active?'enable':'disable'}`,'POST',{})
   if(active){setNotice(`“${category.name}” is enabled again and visible in the help centre.`);setLastDisabled(null)}
   else{setNotice(`“${category.name}” is disabled. It and its articles are now hidden from the public help centre.`);setLastDisabled(category);setShowInactive(true)}
   load()
  }
  catch(err){setError((err as Error).message)}finally{setBusy(false)}
 }
 async function remove(id:string){
  setBusy(true);setError('')
  try{await api(`/desk/knowledge/categories/${id}/delete`,'POST',{});load()}
  catch(err){setError((err as Error).message)}finally{setBusy(false)}
 }
 async function saveRename(id:string){
  if(!renameValue.trim())return
  setBusy(true);setError('')
  try{await api(`/desk/knowledge/categories/${id}`,'PATCH',{name:renameValue.trim()});setRenaming('');load()}
  catch(err){setError((err as Error).message)}finally{setBusy(false)}
 }
 async function move(id:string,direction:-1|1){
  const ordered=shown.map(c=>c.id)
  const index=ordered.indexOf(id)
  const swap=index+direction
  if(index<0||swap<0||swap>=ordered.length)return
  const next=[...ordered];[next[index],next[swap]]=[next[swap],next[index]]
  setBusy(true);setError('')
  try{await api('/desk/knowledge/categories/sort','POST',{ordered_ids:next});load()}
  catch(err){setError((err as Error).message)}finally{setBusy(false)}
 }
 async function loadAccess(categoryId:string){
  setAccessCategory(categoryId);setAccess(null);setError('')
  try{
   const data=await api<{items:AccessRule[]}>('/desk/knowledge/access')
   const rule=data.items.find(r=>r.category_id===categoryId)
   if(rule){setAccess(rule);setAccessAudience(rule.audience);setAccessGroups(rule.group_ids);setAccessRoles(rule.roles)}
   else{setAccess(null);setAccessAudience('agents');setAccessGroups([]);setAccessRoles(['agent'])}
  }catch(err){setError((err as Error).message)}
 }
 async function saveAccess(){
  if(!accessCategory)return
  setBusy(true);setError('')
  try{
   const saved=await api<AccessRule>(`/desk/knowledge/access/${accessCategory}`,'PUT',{group_ids:accessGroups,roles:accessRoles,audience:accessAudience})
   setAccess(saved)
  }catch(err){setError((err as Error).message)}finally{setBusy(false)}
 }
 function toggleAccessGroup(id:number){
  setAccessGroups(old=>old.includes(id)?old.filter(v=>v!==id):[...old,id])
 }
 function toggleAccessRole(role:string){
  setAccessRoles(old=>old.includes(role)?old.filter(v=>v!==role):[...old,role])
 }
 if(loading)return <LoadingState>Loading categories…</LoadingState>
 return <div className="kb21-section">
  <div className="kb21-section-head"><div><h2>Manage knowledge base</h2><p>Organise categories and decide who can use each one.</p></div>
  <div className="queue-display-actions">
   <button className={'desk-secondary'+(!showInactive?' selected':'')} onClick={()=>setShowInactive(false)}>Active</button>
   <button className={'desk-secondary'+(showInactive?' selected':'')} onClick={()=>setShowInactive(true)}>All categories</button>
  </div></div>
  {error&&<p className="desk-error" role="alert">{error}</p>}
  {notice&&<p className="kb21-notice" role="status">{notice}{lastDisabled&&<button disabled={busy} onClick={()=>void setActive(lastDisabled,true)}>Undo — enable again</button>}<button onClick={()=>{setNotice('');setLastDisabled(null)}}>Dismiss</button></p>}
  <h3>Organise categories</h3>
  {writableGroups.length>0&&<form className="new-customer-intake" onSubmit={e=>void create(e)}><fieldset disabled={busy}>
   <label>Department<select required aria-label="Category department" value={groupId} onChange={e=>setGroupId(Number(e.target.value))}>{writableGroups.map(g=><option key={g.id} value={g.id}>{g.name}</option>)}</select></label>
   <label>Category name<input required minLength={1} maxLength={120} value={name} onChange={e=>setName(e.target.value)} placeholder="Payments"/></label>
   <label>Parent category<select value={parentId} onChange={e=>setParentId(e.target.value)}><option value="">Top level</option>{items.map(c=><option key={c.id} value={c.id}>{c.name}</option>)}</select></label>
   <label>Category id (for publishing)<input inputMode="numeric" value={nativeId} onChange={e=>setNativeId(e.target.value.replace(/[^0-9]/g,''))} placeholder="e.g. 20"/></label>
   <fieldset><legend>Departments</legend>{groups.map(g=><label key={g.id} className="kb21-check"><input type="checkbox" checked={departments.includes(g.id)} onChange={()=>toggleDepartment(g.id)}/>{g.name}</label>)}</fieldset>
  </fieldset><footer><button type="submit" className="desk-primary" disabled={busy}><Plus size={15}/>Create category</button></footer></form>}
  {!shown.length?<EmptyState><FolderTree size={28}/><h2>No categories yet</h2><p>Create a category to organise articles by topic.</p></EmptyState>
  :<div className="knowledge-list kb21-cards">{shown.map((c,index)=><div key={c.id} className="new-customer-intake">
   {renaming===c.id
    ?<span className="kb21-row"><input aria-label="Category name" value={renameValue} onChange={e=>setRenameValue(e.target.value)}/><button className="desk-primary" disabled={busy} onClick={()=>void saveRename(c.id)}>Save</button><button className="desk-secondary" onClick={()=>setRenaming('')}>Cancel</button></span>
    :<><strong>{c.name}</strong><p>{c.active?'Active — visible in the help centre':'Inactive — hidden from the public help centre'}{c.native_category_id!==null&&c.native_category_id!==undefined?` · Category ${c.native_category_id}`:' · No category yet'}{c.parent_id?` · Subcategory`:''}</p></>}
   <div className="kb21-row">
    <button className="desk-secondary" disabled={busy||index===0} aria-label="Move category up" title="Move category up" onClick={()=>void move(c.id,-1)}><ArrowUp size={14}/></button>
    <button className="desk-secondary" disabled={busy||index===shown.length-1} aria-label="Move category down" title="Move category down" onClick={()=>void move(c.id,1)}><ArrowDown size={14}/></button>
    {user.manager&&<button className="desk-secondary" disabled={busy} onClick={()=>{setRenaming(c.id);setRenameValue(c.name)}}>Rename</button>}
    {user.manager&&<button className="desk-secondary" disabled={busy} onClick={()=>void setActive(c,!c.active)}>{c.active?'Disable':'Enable'}</button>}
    {user.manager&&<button className="desk-secondary cx-danger-action" disabled={busy} onClick={()=>{if(window.confirm('Move this category to the recycle bin?'))void remove(c.id)}}>Delete</button>}
    <button className="desk-secondary" onClick={()=>void loadAccess(c.id)}>Access</button>
   </div>
  </div>)}</div>}
  {accessCategory&&<section className="new-customer-intake"><h3>Who can use “{items.find(c=>c.id===accessCategory)?.name}”?</h3>
   <label>Audience<select value={accessAudience} onChange={e=>setAccessAudience(e.target.value as 'agents'|'departments'|'public')}>
    <option value="agents">All agents</option><option value="departments">Named departments</option><option value="public">Everyone (help center)</option>
   </select></label>
   {accessAudience==='departments'&&<fieldset><legend>Departments</legend>{groups.map(g=><label key={g.id} className="kb21-check"><input type="checkbox" checked={accessGroups.includes(g.id)} onChange={()=>toggleAccessGroup(g.id)}/>{g.name}</label>)}</fieldset>}
   <fieldset><legend>Roles</legend>{['agent','manager'].map(role=><label key={role} className="kb21-check"><input type="checkbox" checked={accessRoles.includes(role)} onChange={()=>toggleAccessRole(role)}/>{role}</label>)}</fieldset>
   {access&&<p className="kb21-hint">Last saved {presentDateTime(access.updated_at)}.</p>}
   {items.find(c=>c.id===accessCategory)?.active===false&&<p className="kb21-hint">This category is disabled, so it and its articles are hidden from the public help centre until it is enabled again.</p>}
   <footer><button className="desk-primary" disabled={busy||!user.manager} onClick={()=>void saveAccess()}>Save access</button><button className="desk-secondary" onClick={()=>setAccessCategory('')}>Close</button></footer>
   <p className="kb21-hint">Access decides who works on an article. Whether it is public or internal is still decided by its audience when it is published.</p>
  </section>}
 </div>
}
