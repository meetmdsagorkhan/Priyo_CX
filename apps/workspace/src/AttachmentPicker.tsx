import {Paperclip,X} from 'lucide-react'

const maxFileBytes=5*1024*1024
const maxTotalFileBytes=8*1024*1024

export function encodeFile(file:File):Promise<{filename:string;data:string}> {
 return new Promise((resolve,reject)=>{
  const reader=new FileReader()
  reader.onerror=()=>reject(new Error('A selected file could not be read.'))
  reader.onload=()=>resolve({filename:file.name,data:String(reader.result).split(',',2)[1]})
  reader.readAsDataURL(file)
 })
}

export default function AttachmentPicker({files,disabled,onChange,onError,visibilityHint='Remove attachments to change message visibility.'}:{visibilityHint?:string;files:File[];disabled:boolean;onChange:(files:File[])=>void;onError:(message:string)=>void}) {
 function addFiles(picked:File[]) {
  if(!picked.length)return
  const combined=[...files,...picked]
  if(combined.length>3||combined.some(file=>file.size===0||file.size>maxFileBytes)||combined.reduce((size,file)=>size+file.size,0)>maxTotalFileBytes){
   onError('Choose up to 3 nonempty files, 5 MiB each and 8 MiB combined.');return
  }
  onChange(combined)
  onError('')
 }

 return <div className="composer-files">
  <label><Paperclip size={14}/>Attach files<input type="file" aria-label="Attach files" accept=".pdf,.png,.jpg,.jpeg,.txt" multiple disabled={disabled} onChange={e=>{addFiles(Array.from(e.target.files??[]));e.target.value=''}}/></label>
  {files.length>0&&<><small>{visibilityHint}</small><ul>{files.map((file,i)=><li key={i}>{file.name}<button type="button" className="desk-icon" aria-label={'Remove '+file.name} disabled={disabled} onClick={()=>onChange(files.filter((_,j)=>i!==j))}><X size={14}/></button></li>)}</ul></>}
 </div>
}
