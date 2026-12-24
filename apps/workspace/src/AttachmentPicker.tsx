import {useEffect,useState} from 'react'
import {Paperclip,X} from 'lucide-react'
import {formatFileSize,portalStrings,type PortalLang} from './portalI18n'

const maxFileBytes=5*1024*1024
const maxTotalFileBytes=8*1024*1024
const accepted=/\.(pdf|png|jpe?g|txt)$/i

export function encodeFile(file:File):Promise<{filename:string;data:string}> {
 return new Promise((resolve,reject)=>{
  const reader=new FileReader()
  reader.onerror=()=>reject(new Error('A selected file could not be read.'))
  reader.onload=()=>resolve({filename:file.name,data:String(reader.result).split(',',2)[1]})
  reader.readAsDataURL(file)
 })
}

/** Client-side mirror of the server gate; the server re-checks type,
 *  size and malware-scans every file before accepting it. */
export function attachmentProblem(files:File[]):string {
 if(files.length>3)return 'Choose up to 3 files.'
 const badType=files.find(file=>!accepted.test(file.name))
 if(badType)return `"${badType.name}" is not an accepted type. Use PDF, PNG, JPEG or text.`
 if(files.some(file=>file.size===0))return 'Choose nonempty files.'
 if(files.some(file=>file.size>maxFileBytes))return 'Each file must be at most 5 MiB.'
 if(files.reduce((size,file)=>size+file.size,0)>maxTotalFileBytes)return 'Files must be at most 8 MiB combined.'
 return ''
}

export default function AttachmentPicker({files,disabled,onChange,onError,visibilityHint='Remove attachments to change message visibility.',lang='en'}:{visibilityHint?:string;files:File[];disabled:boolean;onChange:(files:File[])=>void;onError:(message:string)=>void;lang?:PortalLang}) {
 const t=portalStrings[lang]
 const [previews,setPreviews]=useState<string[]>([])
 useEffect(()=>{
  const urls=files.map(file=>/\.(png|jpe?g)$/i.test(file.name)?URL.createObjectURL(file):'')
  setPreviews(urls)
  return()=>urls.forEach(url=>{if(url)URL.revokeObjectURL(url)})
 },[files])
 function addFiles(picked:File[]) {
  if(!picked.length)return
  const combined=[...files,...picked]
  const problem=attachmentProblem(combined)
  if(problem){onError(problem);return}
  onChange(combined)
  onError('')
 }

 return <div className="composer-files">
  <label><Paperclip size={14}/>{t.attachFiles}<input type="file" aria-label={t.attachFiles} accept=".pdf,.png,.jpg,.jpeg,.txt" multiple disabled={disabled} onChange={e=>{addFiles(Array.from(e.target.files??[]));e.target.value=''}}/></label>
  <small>{t.attachHint}</small>
  {files.length>0&&<><small>{visibilityHint}</small><ul>{files.map((file,i)=><li key={i}>{previews[i]&&<img className="attachment-thumb" src={previews[i]} alt=""/>}<span>{file.name} <small>({formatFileSize(file.size,lang)})</small></span><button type="button" className="desk-icon" aria-label={t.removeFile+' '+file.name} title={t.removeFile+' '+file.name} disabled={disabled} onClick={()=>onChange(files.filter((_,j)=>i!==j))}><X size={14}/></button></li>)}</ul></>}
 </div>
}
