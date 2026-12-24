import {useEffect,useRef,useState} from 'react'
import {EmptyState,LoadingState} from './States'
import {Download,Folder,Grid,List,Search,Star,Trash2,Upload} from 'lucide-react'
import {api} from './types'
import {formatBytes} from './chatOps'
import './zoho-inc29.css'

// KB Gallery (increment 29): folders, All / Images / PDF / Audio /
// Videos tabs, New menu (Folder / Upload Files / Upload Folder),
// List / Grid view, upload, search. Media bytes are held by the
// bridge as base64 (test-fake storage, capped at 10 MB per file) —
// the gallery never claims a public file URL exists.
type FolderRow={id:string;name:string;parent_id:string|null;favorite:boolean}
type ItemRow={id:string;folder_id:string|null;name:string;media_type:string;mime:string;size_bytes:number;favorite:boolean}
type Tab='all'|'images'|'pdf'|'audio'|'videos'
const TABS:{id:Tab;label:string}[]=[{id:'all',label:'All'},{id:'images',label:'Images'},{id:'pdf',label:'PDF'},{id:'audio',label:'Audio'},{id:'videos',label:'Videos'}]

export default function KbGallery({groupId}:{groupId:number}){
 const [folders,setFolders]=useState<FolderRow[]>([])
 const [items,setItems]=useState<ItemRow[]>([])
 const [folderId,setFolderId]=useState<string|null>(null)
 const [tab,setTab]=useState<Tab>('all')
 const [view,setView]=useState<'list'|'grid'>('grid')
 const [query,setQuery]=useState('')
 const [favorites,setFavorites]=useState(false)
 const [error,setError]=useState('');const [loading,setLoading]=useState(true)
 const [newMenu,setNewMenu]=useState(false);const [folderName,setFolderName]=useState('')
 const [uploading,setUploading]=useState(false);const [notice,setNotice]=useState('')
 const [scanner,setScanner]=useState<{configured:boolean;detail:string}|null>(null)
 const filesRef=useRef<HTMLInputElement>(null);const folderFilesRef=useRef<HTMLInputElement>(null)
 async function load(){
  setLoading(true);setError('')
  try{
   const [f,i]=await Promise.all([
    api<{items:FolderRow[]}>('/desk/knowledge/gallery/folders'),
    api<{items:ItemRow[];attachment_scanner?:{configured:boolean;detail:string}}>(`/desk/knowledge/gallery/items?tab=${tab}&q=${encodeURIComponent(query)}${folderId?`&folder_id=${folderId}`:''}${favorites?'&favorites=true':''}`)])
   setFolders(f.items);setItems(i.items);setScanner(i.attachment_scanner??null)
  }catch(e){setError((e as Error).message)}finally{setLoading(false)}
 }
 useEffect(()=>{void load()},[tab,folderId,favorites]) // eslint-disable-line react-hooks/exhaustive-deps
 async function createFolder(){
  if(!folderName.trim())return
  try{await api('/desk/knowledge/gallery/folders','POST',{group_id:groupId,name:folderName.trim(),parent_id:folderId});setFolderName('');setNewMenu(false);setNotice('Folder created.');void load()}catch(e){setError((e as Error).message)}
 }
 async function uploadFiles(list:FileList|null, folder: string|null){
  // Snapshot first (A2-D-15): the input clears its live FileList as
  // soon as this returns, which used to make the success count read 0.
  const files=list?Array.from(list):[]
  if(!files.length)return
  setUploading(true);setError('');setNotice('')
  let uploaded=0;const failures:string[]=[]
  for(const file of files){
   if(file.size>10*1024*1024){failures.push(`“${file.name}” is over the 10 MB gallery limit.`);continue}
   try{
    const content=await new Promise<string>((resolve,reject)=>{const r=new FileReader();r.onload=()=>resolve(String(r.result).split(',')[1]||'');r.onerror=()=>reject(new Error('Could not read the file.'));r.readAsDataURL(file)})
    await api('/desk/knowledge/gallery/items','POST',{group_id:groupId,folder_id:folder,name:file.name,mime:file.type||'application/octet-stream',content_b64:content})
    uploaded++
   }catch(e){failures.push(`“${file.name}” was not uploaded: ${(e as Error).message}`)}
  }
  setUploading(false)
  if(uploaded)setNotice(`${uploaded} file${uploaded===1?'':'s'} uploaded to the gallery.`)
  if(failures.length)setError(failures.join(' '))
  if(uploaded)void load()
 }
 async function downloadItem(item:ItemRow){
  setError('')
  try{
   const full=await api<{content_b64:string;mime:string}>(`/desk/knowledge/gallery/items/${item.id}`)
   const bytes=Uint8Array.from(atob(full.content_b64),c=>c.charCodeAt(0))
   const url=URL.createObjectURL(new Blob([bytes],{type:full.mime||'application/octet-stream'}))
   const link=document.createElement('a');link.href=url;link.download=item.name;link.click()
   setTimeout(()=>URL.revokeObjectURL(url),1000)
  }catch(e){setError((e as Error).message)}
 }
 async function removeItem(item:ItemRow){
  if(!window.confirm(`Remove “${item.name}” from the gallery? The file is deleted.`))return
  try{await api(`/desk/knowledge/gallery/items/${item.id}/delete`,'POST',{});setNotice(`Removed ${item.name} from the gallery.`);void load()}catch(e){setError((e as Error).message)}
 }
 async function toggleFavorite(item:ItemRow){
  try{await api(`/desk/knowledge/gallery/items/${item.id}/favorite`,'POST',{});void load()}catch(e){setError((e as Error).message)}
 }
 if(loading)return <LoadingState>Loading gallery…</LoadingState>
 return <div className="kb29-section">
  <div className="kb29-section-head"><div><h2>Media gallery</h2><p>Images, PDFs, audio and video for help articles — kept in folders, searchable, and reusable.</p></div>
   <div className="kb29-actions">
    <button className="desk-secondary" aria-label="List view" title="List view" aria-pressed={view==='list'} onClick={()=>setView('list')}><List size={15}/></button>
    <button className="desk-secondary" aria-label="Grid view" title="Grid view" aria-pressed={view==='grid'} onClick={()=>setView('grid')}><Grid size={15}/></button>
    <div className="kb29-menu-wrap"><button className="desk-primary" onClick={()=>setNewMenu(v=>!v)} aria-expanded={newMenu}>New</button>
     {newMenu&&<div className="kb29-menu" role="menu">
      <label>New folder<input value={folderName} onChange={e=>setFolderName(e.target.value)} placeholder="Folder name" onKeyDown={e=>{if(e.key==='Enter')void createFolder()}}/><button className="desk-primary" onClick={()=>void createFolder()}>Create folder</button></label>
      <button role="menuitem" onClick={()=>{setNewMenu(false);filesRef.current?.click()}}>Upload files</button>
      <button role="menuitem" onClick={()=>{setNewMenu(false);folderFilesRef.current?.click()}}>Upload files from a folder</button>
     </div>}
    </div>
   </div>
  </div>
  {scanner&&!scanner.configured&&<p className="desk-error" role="alert">Gallery uploads cannot be added right now. {scanner.detail}</p>}
  {error&&<p className="desk-error" role="alert">{error}</p>}
  {notice&&<p className="kb29-notice" role="status">{notice}</p>}
  <input ref={filesRef} type="file" multiple hidden onChange={e=>{void uploadFiles(e.target.files,folderId);e.target.value=''}}/>
  <input ref={folderFilesRef} type="file" multiple hidden onChange={e=>{void uploadFiles(e.target.files,folderId);e.target.value=''}}/>
  <div className="kb29-gallery">
   <aside className="kb29-folders" aria-label="Folders">
    <button className={!folderId?'selected':''} onClick={()=>setFolderId(null)}><Folder size={15}/> All files</button>
    <button className={favorites?'selected':''} onClick={()=>setFavorites(v=>!v)}><Star size={15}/> Favorites</button>
    {folders.map(f=><button key={f.id} className={folderId===f.id?'selected':''} onClick={()=>setFolderId(f.id)}><Folder size={15}/> {f.name}{f.favorite?' ★':''}</button>)}
    {!folders.length&&<p className="kb29-hint">No folders yet. Create one from the New menu.</p>}
   </aside>
   <div className="kb29-gallery-main">
    <div className="kb29-toolbar" role="tablist" aria-label="Media type">
     {TABS.map(t=><button key={t.id} role="tab" aria-selected={tab===t.id} className={tab===t.id?'selected':''} onClick={()=>setTab(t.id)}>{t.label}</button>)}
     <label className="kb29-search"><Search size={14}/><input aria-label="Search gallery" value={query} onChange={e=>setQuery(e.target.value)} onKeyDown={e=>{if(e.key==='Enter')void load()}} placeholder="Search files…"/></label>
     <button className="desk-secondary" onClick={()=>void load()}>Search</button>
    </div>
    {uploading&&<LoadingState>Uploading…</LoadingState>}
    {!items.length?<EmptyState><Upload size={28}/><h2>No files yet</h2><p>{query?'Nothing matches that search.':'Upload files from the New menu to fill this gallery.'}</p></EmptyState>
    :<div className={view==='grid'?'kb29-grid':'kb29-list'}>
     {items.map(item=><div key={item.id} className="kb29-media">
      <span className="kb29-media-kind">{item.media_type}</span>
      <strong>{item.name}</strong><small>{formatBytes(item.size_bytes)} · {item.mime}</small>
      <div className="kb29-media-actions"><button onClick={()=>void toggleFavorite(item)} aria-label={item.favorite?'Remove from favorites':'Add to favorites'}><Star size={14} fill={item.favorite?'currentColor':'none'}/></button><button onClick={()=>void downloadItem(item)} aria-label={`Download ${item.name}`} title="Download (scanned before release)"><Download size={14}/></button><button className="cx-danger-action" onClick={()=>void removeItem(item)} aria-label={`Remove ${item.name}`} title="Remove from gallery"><Trash2 size={14}/></button></div>
     </div>)}
    </div>}
    <p className="kb29-hint">Files up to 10 MB each are stored with the helpdesk.</p>
   </div>
  </div>
 </div>
}
