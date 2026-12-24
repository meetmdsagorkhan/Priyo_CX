import {useEffect,useRef,useState} from 'react'
import {Download,Eye,EyeOff,Paperclip,Trash2} from 'lucide-react'
import {formatFileSize,portalStrings,type PortalLang} from './portalI18n'

type Preview={url:string;kind:'image'|'pdf'|'text';text?:string}

function kindOf(filename:string):Preview['kind']|null {
 if(/\.(png|jpe?g)$/i.test(filename))return 'image'
 if(/\.pdf$/i.test(filename))return 'pdf'
 if(/\.txt$/i.test(filename))return 'text'
 return null
}

/** Download + preview for a stored attachment. The bytes come from the
 *  scan-gated endpoint: the server malware-scans before release and
 *  refuses (no bytes) when scanning is unavailable or the file is
 *  blocked, so a successful fetch is a scanned file. Preview reuses
 *  those same scanned bytes; it never bypasses the gate. */
export default function AttachmentDownload({url,filename,size,lang='en',onRemove,onRemoved,headers}:{url:string;filename:string;size?:number|null;lang?:PortalLang;onRemove?:()=>Promise<void>;onRemoved?:()=>void;headers?:Record<string,string>}) {
 const t=portalStrings[lang]
 const [busy,setBusy]=useState(false)
 const [error,setError]=useState('')
 const [preview,setPreview]=useState<Preview|null>(null)
 const [confirmRemove,setConfirmRemove]=useState(false)
 const objectUrl=useRef('')
 const kind=kindOf(filename)

 useEffect(()=>()=>{if(objectUrl.current)URL.revokeObjectURL(objectUrl.current)},[])

 async function fetchScanned():Promise<{blob:Blob;name:string}> {
  const response=await fetch(url,{credentials:'same-origin',headers})
  if(!response.ok){
   const data=await response.json().catch(()=>null)
   throw new Error(data?.detail||'The attachment could not be downloaded.')
  }
  const filenamePart=response.headers.get('Content-Disposition')?.split("filename*=UTF-8''")[1]
  return {blob:await response.blob(),name:filenamePart?decodeURIComponent(filenamePart):filename}
 }

 async function download() {
  setBusy(true);setError('')
  try{
   const {blob,name}=await fetchScanned()
   const linkUrl=URL.createObjectURL(blob)
   const link=document.createElement('a')
   link.href=linkUrl;link.download=name;link.click()
   setTimeout(()=>URL.revokeObjectURL(linkUrl),1000)
  }catch(e){setError((e as Error).message)}finally{setBusy(false)}
 }

 async function togglePreview() {
  if(preview){
   if(objectUrl.current)URL.revokeObjectURL(objectUrl.current)
   objectUrl.current='';setPreview(null);return
  }
  if(!kind)return
  setBusy(true);setError('')
  try{
   const {blob}=await fetchScanned()
   if(kind==='text'){
    setPreview({url:'',kind,text:(await blob.text()).slice(0,20000)})
   }else{
    const typed=new Blob([blob],{type:kind==='pdf'?'application/pdf':/\.png$/i.test(filename)?'image/png':'image/jpeg'})
    objectUrl.current=URL.createObjectURL(typed)
    setPreview({url:objectUrl.current,kind})
   }
  }catch(e){setError((e as Error).message)}finally{setBusy(false)}
 }

 async function remove() {
  if(!onRemove)return
  setBusy(true);setError('')
  try{await onRemove();setConfirmRemove(false);onRemoved?.()}
  catch(e){setError((e as Error).message)}finally{setBusy(false)}
 }

 const sizeLabel=formatFileSize(size,lang)
 return <div className="attachment-download">
  <span className="attachment-name"><Paperclip size={13}/>{filename}{sizeLabel&&<small> ({sizeLabel})</small>}</span>
  {kind&&<button type="button" disabled={busy} aria-expanded={!!preview} onClick={()=>void togglePreview()}>{preview?<EyeOff size={13}/>:<Eye size={13}/>}{busy?t.checkingFile:preview?t.hidePreview:t.preview}</button>}
  <button type="button" disabled={busy} onClick={()=>void download()}><Download size={13}/>{busy?t.checkingFile:t.download}</button>
  <small className="attachment-scan-note">{t.scanNote}</small>
  {onRemove&&!confirmRemove&&<button type="button" className="cx-danger-action" disabled={busy} onClick={()=>setConfirmRemove(true)}><Trash2 size={13}/>Remove</button>}
  {onRemove&&confirmRemove&&<span role="alert">Remove “{filename}” from this ticket? The file is deleted and this is recorded. <button type="button" className="cx-danger-action" disabled={busy} onClick={()=>void remove()}>{busy?'Removing…':'Yes, remove'}</button> <button type="button" disabled={busy} onClick={()=>setConfirmRemove(false)}>Cancel</button></span>}
  {preview?.kind==='image'&&<img className="attachment-preview" src={preview.url} alt={filename}/>}
  {preview?.kind==='pdf'&&<iframe className="attachment-preview attachment-preview-pdf" src={preview.url} title={filename}/>}
  {preview?.kind==='text'&&<pre className="attachment-preview attachment-preview-text">{preview.text}</pre>}
  {error&&<div className="desk-error" role="alert">{error}</div>}
 </div>
}
