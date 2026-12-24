import {useEffect,useState} from 'react'
import {EmptyState,LoadingState} from './States'
import {BookOpen,Plus,FileText} from 'lucide-react'
import {api,type Group} from './types'
import RichEditor from './RichEditor'
import {parseTags,seoWarnings} from './knowledgeDraft'

export type KbTemplate={id:string;group_id:number;title:string;body:string;locale:string;category_id:string|null;native_category_id:number|null;tags:string[];seo_title:string|null;seo_keywords:string|null;seo_description:string|null;status:'draft'|'published';updated_at:string}
type KbCategory={id:string;name:string;native_category_id:number|null;active:boolean}

// Article templates (increment 21): reusable article starters with a
// Published / Draft tab, like the audit's Templates page — in Priyo's
// own layout. "Use template" fills the Knowledge draft form; the
// template itself is never published as an article.
export default function KbTemplates({groups,user,onUse}:{groups:Group[];user:{manager:boolean};onUse:(template:KbTemplate)=>void}){
 const writableGroups=groups.filter(g=>g.can_write!==false)
 const [tab,setTab]=useState<'published'|'draft'>('published')
 const [items,setItems]=useState<KbTemplate[]>([])
 const [categories,setCategories]=useState<KbCategory[]>([])
 const [error,setError]=useState('');const [loading,setLoading]=useState(true);const [busy,setBusy]=useState(false)
 const [creating,setCreating]=useState(false)
 const [title,setTitle]=useState(''),[body,setBody]=useState(''),[groupId,setGroupId]=useState(writableGroups[0]?.id||0)
 const [categoryId,setCategoryId]=useState(''),[tags,setTags]=useState(''),[seoTitle,setSeoTitle]=useState(''),[seoKeywords,setSeoKeywords]=useState(''),[seoDescription,setSeoDescription]=useState('')
 function load(){
  setLoading(true);setError('')
  void api<{items:KbTemplate[]}>('/desk/knowledge/templates').then(d=>setItems(d.items)).catch(e=>setError((e as Error).message)).finally(()=>setLoading(false))
  void api<{items:KbCategory[]}>('/desk/knowledge/categories').then(d=>setCategories(d.items)).catch(()=>setCategories([]))
 }
 useEffect(load,[])
 const shown=items.filter(t=>t.status===(tab==='published'?'published':'draft'))
 async function save(e:React.FormEvent){
  e.preventDefault();if(!title.trim()||!body.trim()||!groupId||busy)return
  setBusy(true);setError('')
  try{
   const category=categories.find(c=>c.id===categoryId)
   await api('/desk/knowledge/templates','POST',{group_id:groupId,title:title.trim(),body,locale:'en-us',category_id:categoryId||null,native_category_id:category?.native_category_id||null,tags:parseTags(tags),seo_title:seoTitle.trim()||null,seo_keywords:seoKeywords.trim()||null,seo_description:seoDescription.trim()||null})
   setTitle('');setBody('');setCategoryId('');setTags('');setSeoTitle('');setSeoKeywords('');setSeoDescription('');setCreating(false);load()
  }catch(err){setError((err as Error).message)}finally{setBusy(false)}
 }
 async function act(id:string,action:'publish'|'unpublish'|'delete'){
  setBusy(true);setError('')
  try{
   if(action==='delete')await api(`/desk/knowledge/templates/${id}/delete`,'POST',{})
   else await api(`/desk/knowledge/templates/${id}/${action}`,'POST',{})
   load()
  }catch(err){setError((err as Error).message)}finally{setBusy(false)}
 }
 return <div className="kb21-section">
  <div className="kb21-section-head"><div><h2>Article templates</h2><p>Start new articles from a shared structure instead of a blank page.</p></div>
  <div className="queue-display-actions">
   <button className={'desk-secondary'+(tab==='published'?' selected':'')} onClick={()=>setTab('published')}>Published templates</button>
   <button className={'desk-secondary'+(tab==='draft'?' selected':'')} onClick={()=>setTab('draft')}>Draft templates</button>
   {writableGroups.length>0&&<button className="desk-primary" onClick={()=>setCreating(v=>!v)}><Plus size={15}/>New template</button>}
  </div></div>
  {error&&<p className="desk-error" role="alert">{error}</p>}
  {creating&&<form className="new-customer-intake" onSubmit={e=>void save(e)}><fieldset disabled={busy}>
   <label>Department<select required aria-label="Template department" value={groupId} onChange={e=>setGroupId(Number(e.target.value))}>{writableGroups.map(g=><option key={g.id} value={g.id}>{g.name}</option>)}</select></label>
   <label>Template title<input required minLength={3} maxLength={240} value={title} onChange={e=>setTitle(e.target.value)}/></label>
   <RichEditor label="Template content" value={body} onChange={setBody} disabled={busy}/>
   <label>Category<select value={categoryId} onChange={e=>setCategoryId(e.target.value)}><option value="">No category</option>{categories.map(c=><option key={c.id} value={c.id}>{c.name}</option>)}</select></label>
   <label>Tags (comma separated)<input value={tags} onChange={e=>setTags(e.target.value)} placeholder="billing, refund"/></label>
   <label>Title tag (SEO)<input maxLength={70} value={seoTitle} onChange={e=>setSeoTitle(e.target.value)} placeholder="Shown in search results"/></label>
   <label>Meta keywords<input maxLength={255} value={seoKeywords} onChange={e=>setSeoKeywords(e.target.value)} placeholder="billing, refund, payment"/></label>
   <label>Meta description<textarea rows={2} maxLength={160} value={seoDescription} onChange={e=>setSeoDescription(e.target.value)} placeholder="One or two sentences for search results"/></label>
   {seoWarnings({seo_title:seoTitle,seo_keywords:seoKeywords,seo_description:seoDescription}).map(w=><p key={w} className="kb21-hint">{w}</p>)}
  </fieldset><footer><button type="button" className="desk-secondary" onClick={()=>setCreating(false)}>Cancel</button><button type="submit" className="desk-primary" disabled={busy}>{busy?'Saving…':'Save template'}</button></footer></form>}
  {loading?<LoadingState>Loading templates…</LoadingState>:!shown.length?<EmptyState><FileText size={28}/><h2>{tab==='published'?'No published templates yet':'No draft templates yet'}</h2><p>Create a template to give every article the same structure.</p></EmptyState>
  :<div className="knowledge-list kb21-cards">{shown.map(t=><div key={t.id} className="new-customer-intake"><strong>{t.title}</strong><p>{t.status==='published'?'Published template':'Draft template'} · {t.tags.join(', ')||'No tags'}</p>{t.seo_description&&<p>{t.seo_description}</p>}<div className="kb21-row">
   <button className="desk-primary" onClick={()=>onUse(t)}>Use template</button>
   {user.manager&&t.status==='draft'&&<button className="desk-secondary" disabled={busy} onClick={()=>void act(t.id,'publish')}>Publish</button>}
   {user.manager&&t.status==='published'&&<button className="desk-secondary" disabled={busy} onClick={()=>void act(t.id,'unpublish')}>Unpublish</button>}
   {user.manager&&<button className="desk-secondary cx-danger-action" disabled={busy} onClick={()=>{if(window.confirm('Delete this template permanently?'))void act(t.id,'delete')}}>Delete</button>}
  </div></div>)}</div>}
  <p className="kb21-hint"><BookOpen size={13}/> Templates are starters, not articles — using one fills the draft form, and the draft still goes through approval before anything is published.</p>
 </div>
}
