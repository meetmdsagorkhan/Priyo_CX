import {useState} from 'react'
import {Paperclip} from 'lucide-react'

export default function AttachmentDownload({url, filename}:{url:string; filename:string}) {
 const [busy,setBusy]=useState(false)
 const [error,setError]=useState('')

 async function download() {
  setBusy(true)
  setError('')
  try {
   const response=await fetch(url,{credentials:'same-origin'})
   if (!response.ok) {
    const data=await response.json().catch(()=>null)
    throw new Error(data?.detail || 'The attachment could not be downloaded.')
   }
   const filenamePart=response.headers.get('Content-Disposition')?.split("filename*=UTF-8''")[1]
   const objectUrl=URL.createObjectURL(await response.blob())
   const link=document.createElement('a')
   link.href=objectUrl
   link.download=filenamePart ? decodeURIComponent(filenamePart) : 'attachment'
   link.click()
   setTimeout(()=>URL.revokeObjectURL(objectUrl),1000)
  } catch(e) {
   setError((e as Error).message)
  } finally {
   setBusy(false)
  }
 }

 return <div><button type="button" disabled={busy} onClick={()=>void download()}><Paperclip size={13}/>{busy?'Checking file…':filename}</button>{error&&<div className="desk-error" role="alert">{error}</div>}</div>
}
