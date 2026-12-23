// Round 2.5 — a file in a chat message: a picture preview or a download link.
import {FileText} from 'lucide-react'
import {chatFileHref,fileSize,isPicture} from './chatFiles'
import type {ChatFile} from './chatFiles'

export default function ChatFileLink({file}:{file:ChatFile}){
 const href=chatFileHref(file.path)
 if(!href)return<span>{file.name}</span>
 return<a className="chat-file" href={href} target="_blank" rel="noopener noreferrer" download={isPicture(file.type)?undefined:file.name}>
  {isPicture(file.type)?<img src={href} alt={file.name} loading="lazy"/>:<FileText size={16} aria-hidden="true"/>}
  <span><strong>{file.name}</strong><small>{fileSize(file.size)}</small></span>
 </a>
}
